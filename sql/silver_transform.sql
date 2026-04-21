-- sql/silver_transform.sql
-- --------------------------
-- Equivalent SQL for the Silver layer transformations.
-- This file is the "documentation source of truth" for analysts.
-- The Python in pipeline/transform.py executes the same logic.
--
-- Compatible with: DuckDB, Snowflake, BigQuery (minor dialect tweaks needed).


-- ── silver.players ──────────────────────────────────────────────────────────
CREATE OR REPLACE TABLE silver.players AS
SELECT
    player_id,
    LOWER(TRIM(username))                AS username,
    MD5(LOWER(TRIM(email)))              AS email_hash,   -- PII masked
    UPPER(TRIM(country))                 AS country,
    archetype,
    CAST(registered_at AS TIMESTAMP)     AS registered_at
FROM bronze.raw_players
QUALIFY ROW_NUMBER() OVER (
    PARTITION BY player_id ORDER BY _ingested_at
) = 1;


-- ── silver.events ───────────────────────────────────────────────────────────
CREATE OR REPLACE TABLE silver.events AS
SELECT
    event_id,
    event_type,
    player_id,
    session_id,
    CAST(ts AS TIMESTAMP)                               AS event_ts,
    TRY_CAST(properties->>'price_usd'  AS DOUBLE)      AS revenue_usd,
    TRY_CAST(properties->>'duration_seconds' AS INT)   AS session_duration_s,
    TRY_CAST(properties->>'score'      AS INT)         AS level_score,
    TRY_CAST(properties->>'level'      AS INT)         AS level_number,
    TRY_CAST(properties->>'stars'      AS INT)         AS level_stars,
    properties->>'item_id'                             AS item_id,
    properties->>'achievement_id'                      AS achievement_id,
    properties->>'platform'                            AS platform,
    properties                                         AS raw_properties
FROM bronze.raw_events
WHERE
    event_id   IS NOT NULL
    AND player_id IS NOT NULL
    AND ts        IS NOT NULL
QUALIFY ROW_NUMBER() OVER (
    PARTITION BY event_id ORDER BY _ingested_at
) = 1;


-- ── silver.sessions ─────────────────────────────────────────────────────────
-- One row per session, aggregated from individual events.
CREATE OR REPLACE TABLE silver.sessions AS
WITH session_agg AS (
    SELECT
        session_id,
        player_id,
        MIN(event_ts)                                             AS started_at,
        MAX(event_ts)                                             AS ended_at,
        COUNT(*)                                                  AS event_count,
        COALESCE(
            SUM(CASE WHEN event_type = 'session_end'
                     THEN session_duration_s END),
            DATEDIFF('second', MIN(event_ts), MAX(event_ts))
        )                                                         AS duration_seconds,
        SUM(COALESCE(revenue_usd, 0))                            AS session_revenue_usd,
        COUNT(CASE WHEN event_type = 'level_complete' THEN 1 END) AS levels_completed,
        COUNT(CASE WHEN event_type = 'item_purchased' THEN 1 END) AS purchases,
        MAX(platform)                                             AS platform
    FROM silver.events
    GROUP BY session_id, player_id
)
SELECT
    session_id,
    player_id,
    started_at,
    ended_at,
    CAST(started_at AS DATE)  AS session_date,
    duration_seconds,
    event_count,
    session_revenue_usd,
    levels_completed,
    purchases,
    platform
FROM session_agg
WHERE started_at IS NOT NULL;
