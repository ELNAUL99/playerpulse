"""
pipeline/ingest.py  —  BRONZE LAYER
-------------------------------------
Loads raw JSONL files into DuckDB append-only bronze tables.
No transformation — bronze is a faithful copy of the source.

Bronze tables:
  bronze.raw_events   — one row per telemetry event
  bronze.raw_players  — player registry (includes PII)
"""

from pathlib import Path
from pipeline.db import get_connection


RAW_DIR = Path("data/raw")


def ingest_players(con) -> int:
    players_file = RAW_DIR / "players.jsonl"
    if not players_file.exists():
        raise FileNotFoundError(f"Run generate_events.py first — {players_file} not found.")

    con.execute("CREATE SCHEMA IF NOT EXISTS bronze")
    con.execute("""
        CREATE TABLE IF NOT EXISTS bronze.raw_players (
            player_id    VARCHAR,
            username     VARCHAR,
            email        VARCHAR,   -- PII: masked in Silver
            country      VARCHAR,
            archetype    VARCHAR,
            registered_at VARCHAR,
            _ingested_at  TIMESTAMP DEFAULT current_timestamp
        )
    """)

    # Idempotent: skip if already loaded
    existing = con.execute("SELECT COUNT(*) FROM bronze.raw_players").fetchone()[0]
    if existing > 0:
        print(f"  bronze.raw_players already has {existing:,} rows — skipping.")
        return existing

    con.execute(f"""
        INSERT INTO bronze.raw_players
        SELECT
            player_id, username, email, country, archetype, registered_at,
            current_timestamp
        FROM read_json_auto('{players_file}')
    """)
    count = con.execute("SELECT COUNT(*) FROM bronze.raw_players").fetchone()[0]
    print(f"  ✓ bronze.raw_players — {count:,} rows loaded")
    return count


def ingest_events(con) -> int:
    event_files = sorted(RAW_DIR.glob("events_*.jsonl"))
    if not event_files:
        raise FileNotFoundError("No event files found. Run generate_events.py first.")

    con.execute("CREATE SCHEMA IF NOT EXISTS bronze")
    con.execute("""
        CREATE TABLE IF NOT EXISTS bronze.raw_events (
            event_id    VARCHAR,
            event_type  VARCHAR,
            player_id   VARCHAR,
            session_id  VARCHAR,
            ts          VARCHAR,
            properties  JSON,
            _source_file VARCHAR,
            _ingested_at TIMESTAMP DEFAULT current_timestamp
        )
    """)

    already_loaded = set(
        row[0]
        for row in con.execute(
            "SELECT DISTINCT _source_file FROM bronze.raw_events"
        ).fetchall()
    )

    loaded_files = 0
    for f in event_files:
        if f.name in already_loaded:
            continue
        con.execute(f"""
            INSERT INTO bronze.raw_events
            SELECT
                event_id, event_type, player_id, session_id, ts,
                properties::JSON,
                '{f.name}',
                current_timestamp
            FROM read_json_auto('{f}')
        """)
        loaded_files += 1

    total = con.execute("SELECT COUNT(*) FROM bronze.raw_events").fetchone()[0]
    print(f"  ✓ bronze.raw_events — {total:,} rows total ({loaded_files} new file(s))")
    return total


def run() -> None:
    print("── BRONZE INGESTION ─────────────────────────────")
    with get_connection() as con:
        ingest_players(con)
        ingest_events(con)
    print()


if __name__ == "__main__":
    run()
