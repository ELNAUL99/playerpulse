"""
pipeline/quality.py
--------------------
Lightweight data quality checks that run after each pipeline stage.
Each check returns (check_name, passed: bool, detail: str).

Inspired by dbt tests — can be extended with Great Expectations or Soda Core.
"""

from dataclasses import dataclass
from typing import Callable
from pipeline.db import get_connection


@dataclass
class QualityResult:
    name: str
    passed: bool
    detail: str


CheckFn = Callable[[], QualityResult]


# ── Bronze checks ─────────────────────────────────────────────────────────────

def check_bronze_no_nulls_player_id() -> QualityResult:
    with get_connection() as con:
        n = con.execute(
            "SELECT COUNT(*) FROM bronze.raw_events WHERE player_id IS NULL"
        ).fetchone()[0]
    return QualityResult(
        "bronze.raw_events: no null player_id",
        n == 0,
        f"{n} null player_ids found",
    )


def check_bronze_event_types() -> QualityResult:
    allowed = {"session_start", "session_end", "level_complete",
               "item_purchased", "achievement_unlocked"}
    with get_connection() as con:
        found = {r[0] for r in con.execute(
            "SELECT DISTINCT event_type FROM bronze.raw_events"
        ).fetchall()}
    unexpected = found - allowed
    return QualityResult(
        "bronze.raw_events: only known event types",
        len(unexpected) == 0,
        f"unexpected types: {unexpected}" if unexpected else "all types valid",
    )


# ── Silver checks ─────────────────────────────────────────────────────────────

def check_silver_no_duplicate_events() -> QualityResult:
    with get_connection() as con:
        n = con.execute("""
            SELECT COUNT(*) FROM (
                SELECT event_id, COUNT(*) AS c
                FROM silver.events
                GROUP BY event_id
                HAVING c > 1
            )
        """).fetchone()[0]
    return QualityResult(
        "silver.events: no duplicate event_ids",
        n == 0,
        f"{n} duplicate event_ids found",
    )


def check_silver_revenue_non_negative() -> QualityResult:
    with get_connection() as con:
        n = con.execute("""
            SELECT COUNT(*) FROM silver.events
            WHERE event_type = 'item_purchased' AND revenue_usd < 0
        """).fetchone()[0]
    return QualityResult(
        "silver.events: revenue >= 0",
        n == 0,
        f"{n} negative revenue rows",
    )


def check_silver_session_duration_positive() -> QualityResult:
    with get_connection() as con:
        n = con.execute("""
            SELECT COUNT(*) FROM silver.sessions
            WHERE duration_seconds <= 0
        """).fetchone()[0]
    return QualityResult(
        "silver.sessions: duration > 0",
        n == 0,
        f"{n} sessions with zero/negative duration",
    )


def check_silver_pii_masked() -> QualityResult:
    """Ensure no raw email addresses remain in silver.players."""
    with get_connection() as con:
        n = con.execute("""
            SELECT COUNT(*) FROM silver.players
            WHERE email_hash LIKE '%@%'
        """).fetchone()[0]
    return QualityResult(
        "silver.players: PII masked (no @ in email_hash)",
        n == 0,
        f"{n} rows with unmasked emails",
    )


# ── Gold checks ───────────────────────────────────────────────────────────────

def check_gold_segments_complete() -> QualityResult:
    """Every player in player_ltv should have a segment."""
    with get_connection() as con:
        ltv_count = con.execute("SELECT COUNT(*) FROM gold.player_ltv").fetchone()[0]
        seg_count = con.execute("SELECT COUNT(*) FROM gold.player_segments").fetchone()[0]
    return QualityResult(
        "gold.player_segments: coverage matches player_ltv",
        ltv_count == seg_count,
        f"ltv={ltv_count}, segments={seg_count}",
    )


def check_gold_daily_kpis_no_future() -> QualityResult:
    with get_connection() as con:
        n = con.execute("""
            SELECT COUNT(*) FROM gold.daily_kpis WHERE date > current_date
        """).fetchone()[0]
    return QualityResult(
        "gold.daily_kpis: no future dates",
        n == 0,
        f"{n} rows with future dates",
    )


# ── Runner ────────────────────────────────────────────────────────────────────

ALL_CHECKS: list[CheckFn] = [
    check_bronze_no_nulls_player_id,
    check_bronze_event_types,
    check_silver_no_duplicate_events,
    check_silver_revenue_non_negative,
    check_silver_session_duration_positive,
    check_silver_pii_masked,
    check_gold_segments_complete,
    check_gold_daily_kpis_no_future,
]


def run() -> bool:
    print("── DATA QUALITY CHECKS ──────────────────────────")
    results = [check() for check in ALL_CHECKS]
    passed = sum(r.passed for r in results)
    for r in results:
        icon = "✓" if r.passed else "✗"
        print(f"  {icon} {r.name}")
        if not r.passed:
            print(f"      ↳ {r.detail}")
    print(f"\n  {passed}/{len(results)} checks passed\n")
    return passed == len(results)


if __name__ == "__main__":
    all_passed = run()
    raise SystemExit(0 if all_passed else 1)
