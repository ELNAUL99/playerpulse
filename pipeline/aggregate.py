"""
pipeline/aggregate.py  —  GOLD LAYER
---------------------------------------
Builds analytics-ready, aggregated Gold tables from Silver.

Gold tables:
  gold.daily_kpis        — DAU, revenue, session stats per day
  gold.player_ltv        — per-player lifetime value metrics
  gold.player_segments   — Whale / Engaged / Casual / Churned classification
  gold.retention_cohorts — D1 / D7 / D30 retention by registration week
"""

from pipeline.db import get_connection


def build_daily_kpis(con) -> None:
    con.execute("CREATE SCHEMA IF NOT EXISTS gold")
    con.execute("DROP TABLE IF EXISTS gold.daily_kpis")
    con.execute("""
        CREATE TABLE gold.daily_kpis AS
        SELECT
            session_date                           AS date,
            COUNT(DISTINCT player_id)              AS dau,
            COUNT(DISTINCT session_id)             AS total_sessions,
            ROUND(AVG(duration_seconds), 1)        AS avg_session_s,
            PERCENTILE_CONT(0.50) WITHIN GROUP
                (ORDER BY duration_seconds)        AS p50_session_s,
            PERCENTILE_CONT(0.90) WITHIN GROUP
                (ORDER BY duration_seconds)        AS p90_session_s,
            ROUND(SUM(session_revenue_usd), 2)     AS daily_revenue_usd,
            COUNT(DISTINCT CASE WHEN purchases > 0
                           THEN player_id END)     AS paying_users
        FROM silver.sessions
        GROUP BY session_date
        ORDER BY date
    """)
    n = con.execute("SELECT COUNT(*) FROM gold.daily_kpis").fetchone()[0]
    print(f"  ✓ gold.daily_kpis — {n:,} days")


def build_player_ltv(con) -> None:
    con.execute("DROP TABLE IF EXISTS gold.player_ltv")
    con.execute("""
        CREATE TABLE gold.player_ltv AS
        SELECT
            s.player_id,
            p.country,
            p.registered_at,
            MIN(s.session_date)                    AS first_seen,
            MAX(s.session_date)                    AS last_seen,
            COUNT(DISTINCT s.session_date)         AS active_days,
            COUNT(DISTINCT s.session_id)           AS total_sessions,
            ROUND(SUM(s.session_revenue_usd), 2)   AS lifetime_revenue_usd,
            ROUND(SUM(s.duration_seconds) / 3600.0, 2) AS total_hours_played,
            SUM(s.levels_completed)                AS total_levels_completed
        FROM silver.sessions s
        JOIN silver.players p USING (player_id)
        GROUP BY s.player_id, p.country, p.registered_at
    """)
    n = con.execute("SELECT COUNT(*) FROM gold.player_ltv").fetchone()[0]
    print(f"  ✓ gold.player_ltv — {n:,} players")


def build_player_segments(con) -> None:
    """
    Rule-based segmentation (easily replaceable with an ML model):
      Whale         — spent >= $5
      Engaged Free  — active >= 7 days, no spend
      Casual        — active 2–6 days
      Churned       — last seen > 14 days ago
    """
    con.execute("DROP TABLE IF EXISTS gold.player_segments")
    con.execute("""
        CREATE TABLE gold.player_segments AS
        SELECT
            player_id,
            lifetime_revenue_usd,
            active_days,
            last_seen,
            CASE
                WHEN lifetime_revenue_usd  >= 5                        THEN 'whale'
                WHEN active_days           >= 7
                 AND lifetime_revenue_usd   = 0                        THEN 'engaged_free'
                WHEN current_date - last_seen > 14                     THEN 'churned'
                ELSE                                                         'casual'
            END AS segment
        FROM gold.player_ltv
    """)
    n = con.execute("SELECT COUNT(*) FROM gold.player_segments").fetchone()[0]
    dist = con.execute("""
        SELECT segment, COUNT(*) AS n
        FROM gold.player_segments
        GROUP BY segment ORDER BY n DESC
    """).fetchall()
    print(f"  ✓ gold.player_segments — {n:,} players")
    for seg, cnt in dist:
        print(f"     {seg:<15} {cnt:>5} players")


def build_retention_cohorts(con) -> None:
    """
    D1 / D7 / D30 retention by weekly registration cohort.
    Retention = % of cohort who played on exactly day N after registration.
    """
    con.execute("DROP TABLE IF EXISTS gold.retention_cohorts")
    con.execute("""
        CREATE TABLE gold.retention_cohorts AS
        WITH cohorts AS (
            SELECT
                player_id,
                DATE_TRUNC('week', registered_at)  AS cohort_week
            FROM silver.players
        ),
        activity AS (
            SELECT DISTINCT player_id, session_date AS active_date
            FROM silver.sessions
        ),
        day_diff AS (
            SELECT
                c.cohort_week,
                c.player_id,
                (a.active_date - CAST(c.cohort_week AS DATE)) AS days_since_reg
            FROM cohorts c
            JOIN activity a USING (player_id)
        )
        SELECT
            cohort_week,
            COUNT(DISTINCT player_id)                                          AS cohort_size,
            ROUND(100.0 * COUNT(DISTINCT CASE WHEN days_since_reg = 1
                               THEN player_id END) / COUNT(DISTINCT player_id), 1) AS d1_retention,
            ROUND(100.0 * COUNT(DISTINCT CASE WHEN days_since_reg = 7
                               THEN player_id END) / COUNT(DISTINCT player_id), 1) AS d7_retention,
            ROUND(100.0 * COUNT(DISTINCT CASE WHEN days_since_reg = 30
                               THEN player_id END) / COUNT(DISTINCT player_id), 1) AS d30_retention
        FROM day_diff
        GROUP BY cohort_week
        ORDER BY cohort_week
    """)
    n = con.execute("SELECT COUNT(*) FROM gold.retention_cohorts").fetchone()[0]
    print(f"  ✓ gold.retention_cohorts — {n:,} weekly cohorts")


def run() -> None:
    print("── GOLD AGGREGATION ─────────────────────────────")
    with get_connection() as con:
        build_daily_kpis(con)
        build_player_ltv(con)
        build_player_segments(con)
        build_retention_cohorts(con)
    print()


if __name__ == "__main__":
    run()
