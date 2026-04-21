"""
pipeline/transform.py  —  SILVER LAYER
-----------------------------------------
Cleans and conforms Bronze data into typed, deduplicated Silver tables.

Silver tables:
  silver.players   — cleaned player registry, PII masked
  silver.events    — typed, deduplicated events with parsed properties
  silver.sessions  — one row per session with aggregated stats
"""

from pipeline.db import get_connection


def build_silver_players(con) -> None:
    con.execute("CREATE SCHEMA IF NOT EXISTS silver")
    con.execute("DROP TABLE IF EXISTS silver.players")
    con.execute("""
        CREATE TABLE silver.players AS
        SELECT
            player_id,
            lower(trim(username))                          AS username,
            -- PII masking: replace email with a deterministic hash token
            md5(lower(trim(email)))                        AS email_hash,
            upper(trim(country))                           AS country,
            archetype,
            CAST(registered_at AS TIMESTAMP)               AS registered_at
        FROM bronze.raw_players
        -- Deduplicate: keep first occurrence of each player_id
        QUALIFY ROW_NUMBER() OVER (PARTITION BY player_id ORDER BY _ingested_at) = 1
    """)
    n = con.execute("SELECT COUNT(*) FROM silver.players").fetchone()[0]
    print(f"  ✓ silver.players — {n:,} rows")


def build_silver_events(con) -> None:
    con.execute("""
        CREATE TABLE IF NOT EXISTS silver.events AS
        SELECT
            event_id,
            event_type,
            player_id,
            session_id,
            CAST(ts AS TIMESTAMP)                                  AS event_ts,
            -- Extract common property fields from the JSON blob
            TRY_CAST(properties->>'price_usd'  AS DOUBLE)         AS revenue_usd,
            TRY_CAST(properties->>'duration_seconds' AS INTEGER)  AS session_duration_s,
            TRY_CAST(properties->>'score'      AS INTEGER)        AS level_score,
            TRY_CAST(properties->>'level'      AS INTEGER)        AS level_number,
            TRY_CAST(properties->>'stars'      AS INTEGER)        AS level_stars,
            properties->>'item_id'                                 AS item_id,
            properties->>'achievement_id'                         AS achievement_id,
            properties->>'platform'                               AS platform,
            properties                                             AS raw_properties
        FROM bronze.raw_events
        WHERE event_id IS NOT NULL
          AND player_id IS NOT NULL
          AND ts IS NOT NULL
        QUALIFY ROW_NUMBER() OVER (PARTITION BY event_id ORDER BY _ingested_at) = 1
        LIMIT 0  -- create empty table first so we can insert incrementally
    """)

    # Incremental load: only insert event_ids not already in silver
    con.execute("""
        INSERT INTO silver.events
        SELECT
            event_id,
            event_type,
            player_id,
            session_id,
            CAST(ts AS TIMESTAMP),
            TRY_CAST(properties->>'price_usd'  AS DOUBLE),
            TRY_CAST(properties->>'duration_seconds' AS INTEGER),
            TRY_CAST(properties->>'score'      AS INTEGER),
            TRY_CAST(properties->>'level'      AS INTEGER),
            TRY_CAST(properties->>'stars'      AS INTEGER),
            properties->>'item_id',
            properties->>'achievement_id',
            properties->>'platform',
            properties::JSON
        FROM bronze.raw_events
        WHERE event_id NOT IN (SELECT event_id FROM silver.events)
          AND event_id IS NOT NULL
          AND player_id IS NOT NULL
          AND ts IS NOT NULL
    """)
    n = con.execute("SELECT COUNT(*) FROM silver.events").fetchone()[0]
    print(f"  ✓ silver.events — {n:,} rows")


def build_silver_sessions(con) -> None:
    con.execute("DROP TABLE IF EXISTS silver.sessions")
    con.execute("""
        CREATE TABLE silver.sessions AS
        WITH session_bounds AS (
            SELECT
                session_id,
                player_id,
                MIN(event_ts)                            AS started_at,
                MAX(event_ts)                            AS ended_at,
                COUNT(*)                                 AS event_count,
                COALESCE(
                    SUM(CASE WHEN event_type = 'session_end'
                             THEN session_duration_s END),
                    EPOCH(MAX(event_ts) - MIN(event_ts))
                )                                        AS duration_seconds,
                SUM(COALESCE(revenue_usd, 0))            AS session_revenue_usd,
                COUNT(CASE WHEN event_type = 'level_complete' THEN 1 END) AS levels_completed,
                COUNT(CASE WHEN event_type = 'item_purchased' THEN 1 END) AS purchases,
                MAX(platform)                            AS platform
            FROM silver.events
            GROUP BY session_id, player_id
        )
        SELECT
            session_id,
            player_id,
            started_at,
            ended_at,
            CAST(started_at AS DATE)         AS session_date,
            duration_seconds,
            event_count,
            session_revenue_usd,
            levels_completed,
            purchases,
            platform
        FROM session_bounds
        WHERE started_at IS NOT NULL
    """)
    n = con.execute("SELECT COUNT(*) FROM silver.sessions").fetchone()[0]
    print(f"  ✓ silver.sessions — {n:,} rows")


def run() -> None:
    print("── SILVER TRANSFORMATION ────────────────────────")
    with get_connection() as con:
        build_silver_players(con)
        build_silver_events(con)
        build_silver_sessions(con)
    print()


if __name__ == "__main__":
    run()
