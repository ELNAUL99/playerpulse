"""
tests/test_pipeline.py
-----------------------
Runs the full pipeline against a tiny synthetic dataset and asserts
correctness of each layer.

Usage:
    pytest tests/ -v
"""

import json
import tempfile
from pathlib import Path
import pytest
import duckdb


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def tmp_db(tmp_path, monkeypatch):
    """Provide an isolated in-memory-like DuckDB for each test."""
    db_file = tmp_path / "test.duckdb"
    import pipeline.db as db_module
    monkeypatch.setattr(db_module, "DB_PATH", db_file)
    return duckdb.connect(str(db_file))


@pytest.fixture
def raw_dir(tmp_path, monkeypatch):
    """Point the pipeline at a temp raw data directory."""
    raw = tmp_path / "raw"
    raw.mkdir()
    import pipeline.ingest as ingest_module
    monkeypatch.setattr(ingest_module, "RAW_DIR", raw)
    import pipeline.generate_events as gen_module
    monkeypatch.setattr(gen_module, "RAW_DIR", raw)
    return raw


# ── Test: data generator ──────────────────────────────────────────────────────

def test_generate_creates_files(raw_dir, monkeypatch):
    import pipeline.generate_events as gen
    monkeypatch.setattr(gen, "RAW_DIR", raw_dir)
    gen.main(days=3, n_players=10)

    assert (raw_dir / "players.jsonl").exists()
    event_files = list(raw_dir.glob("events_*.jsonl"))
    assert len(event_files) == 3


def test_generated_events_have_required_fields(raw_dir, monkeypatch):
    import pipeline.generate_events as gen
    monkeypatch.setattr(gen, "RAW_DIR", raw_dir)
    gen.main(days=2, n_players=20)

    event_file = sorted(raw_dir.glob("events_*.jsonl"))[0]
    with open(event_file) as f:
        events = [json.loads(line) for line in f]

    required = {"event_id", "event_type", "player_id", "session_id", "ts", "properties"}
    for event in events:
        assert required <= set(event.keys()), f"Missing fields in {event}"


# ── Test: Bronze ingest ────────────────────────────────────────────────────────

def test_bronze_ingest(tmp_db, raw_dir, monkeypatch):
    import pipeline.generate_events as gen
    import pipeline.ingest as ingest

    monkeypatch.setattr(gen, "RAW_DIR", raw_dir)
    monkeypatch.setattr(ingest, "RAW_DIR", raw_dir)

    gen.main(days=3, n_players=50)

    ingest.ingest_players(tmp_db)
    ingest.ingest_events(tmp_db)

    n_players = tmp_db.execute("SELECT COUNT(*) FROM bronze.raw_players").fetchone()[0]
    n_events  = tmp_db.execute("SELECT COUNT(*) FROM bronze.raw_events").fetchone()[0]

    assert n_players == 50
    assert n_events  > 0


def test_bronze_ingest_idempotent(tmp_db, raw_dir, monkeypatch):
    """Running ingest twice should not double-load players."""
    import pipeline.generate_events as gen
    import pipeline.ingest as ingest

    monkeypatch.setattr(gen, "RAW_DIR", raw_dir)
    monkeypatch.setattr(ingest, "RAW_DIR", raw_dir)

    gen.main(days=2, n_players=30)
    ingest.ingest_players(tmp_db)
    first_count = tmp_db.execute("SELECT COUNT(*) FROM bronze.raw_players").fetchone()[0]

    ingest.ingest_players(tmp_db)
    second_count = tmp_db.execute("SELECT COUNT(*) FROM bronze.raw_players").fetchone()[0]

    assert first_count == second_count == 30


# ── Test: Silver transform ─────────────────────────────────────────────────────

def test_silver_pii_masking(tmp_db, raw_dir, monkeypatch):
    import pipeline.generate_events as gen
    import pipeline.ingest as ingest
    import pipeline.transform as transform

    monkeypatch.setattr(gen, "RAW_DIR", raw_dir)
    monkeypatch.setattr(ingest, "RAW_DIR", raw_dir)

    gen.main(days=2, n_players=20)
    ingest.ingest_players(tmp_db)
    ingest.ingest_events(tmp_db)
    transform.build_silver_players(tmp_db)

    # No email addresses should survive into silver
    n_with_email = tmp_db.execute("""
        SELECT COUNT(*) FROM silver.players WHERE email_hash LIKE '%@%'
    """).fetchone()[0]
    assert n_with_email == 0


def test_silver_no_duplicate_events(tmp_db, raw_dir, monkeypatch):
    import pipeline.generate_events as gen
    import pipeline.ingest as ingest
    import pipeline.transform as transform

    monkeypatch.setattr(gen, "RAW_DIR", raw_dir)
    monkeypatch.setattr(ingest, "RAW_DIR", raw_dir)

    gen.main(days=3, n_players=50)
    ingest.ingest_players(tmp_db)
    ingest.ingest_events(tmp_db)
    transform.build_silver_players(tmp_db)
    transform.build_silver_events(tmp_db)

    n_dupes = tmp_db.execute("""
        SELECT COUNT(*) FROM (
            SELECT event_id, COUNT(*) c FROM silver.events
            GROUP BY event_id HAVING c > 1
        )
    """).fetchone()[0]
    assert n_dupes == 0


# ── Test: Data quality checks ─────────────────────────────────────────────────

def test_quality_checks_pass_on_clean_data(tmp_db, raw_dir, monkeypatch):
    import pipeline.generate_events as gen
    import pipeline.ingest as ingest
    import pipeline.transform as transform
    import pipeline.aggregate as aggregate
    import pipeline.quality as quality

    for mod in [gen, ingest, transform]:
        if hasattr(mod, "RAW_DIR"):
            monkeypatch.setattr(mod, "RAW_DIR", raw_dir)

    import pipeline.db as db_module
    monkeypatch.setattr(db_module, "DB_PATH", tmp_db.database)

    gen.main(days=5, n_players=100)
    ingest.ingest_players(tmp_db)
    ingest.ingest_events(tmp_db)
    transform.build_silver_players(tmp_db)
    transform.build_silver_events(tmp_db)
    transform.build_silver_sessions(tmp_db)
    aggregate.build_daily_kpis(tmp_db)
    aggregate.build_player_ltv(tmp_db)
    aggregate.build_player_segments(tmp_db)

    result = quality.check_silver_pii_masked()
    assert result.passed, result.detail

    result = quality.check_silver_no_duplicate_events()
    assert result.passed, result.detail
