-- sql/gold_aggregate.sql
-- ------------------------
-- Gold layer KPI queries.  These are the "reporting layer" queries —
-- fast, pre-aggregated, safe for BI tools and dashboards.
--
-- Compatible with: DuckDB, Snowflake, BigQuery (minor dialect tweaks).


-- ── Daily KPIs ───────────────────────────────────────────────────────────────
CREATE OR REPLACE TABLE gold.daily_kpis AS
SELECT
    session_date                                    AS date,
    COUNT(DISTINCT player_id)                       AS dau,
    COUNT(DISTINCT session_id)                      AS total_sessions,
    ROUND(AVG(duration_seconds), 1)                 AS avg_session_s,
    PERCENTILE_CONT(0.50) WITHIN GROUP
        (ORDER BY duration_seconds)                 AS p50_session_s,
    PERCENTILE_CONT(0.90) WITHIN GROUP
        (ORDER BY duration_seconds)                 AS p90_session_s,
    ROUND(SUM(session_revenue_usd), 2)              AS daily_revenue_usd,
    COUNT(DISTINCT CASE WHEN purchases > 0
                   THEN player_id END)              AS paying_users,
    ROUND(
        100.0 * COUNT(DISTINCT CASE WHEN purchases > 0
                                THEN player_id END)
        / NULLIF(COUNT(DISTINCT player_id), 0), 2
    )                                               AS conversion_rate_pct
FROM silver.sessions
GROUP BY session_date
ORDER BY date;


-- ── Player Lifetime Value ────────────────────────────────────────────────────
CREATE OR REPLACE TABLE gold.player_ltv AS
SELECT
    s.player_id,
    p.country,
    p.registered_at,
    MIN(s.session_date)                             AS first_seen,
    MAX(s.session_date)                             AS last_seen,
    COUNT(DISTINCT s.session_date)                  AS active_days,
    COUNT(DISTINCT s.session_id)                    AS total_sessions,
    ROUND(SUM(s.session_revenue_usd), 2)            AS lifetime_revenue_usd,
    ROUND(SUM(s.duration_seconds) / 3600.0, 2)     AS total_hours_played,
    SUM(s.levels_completed)                         AS total_levels_completed
FROM silver.sessions s
JOIN silver.players p USING (player_id)
GROUP BY s.player_id, p.country, p.registered_at;


-- ── Player Segments ──────────────────────────────────────────────────────────
-- Rule-based segmentation, easy to replace with ML model output.
CREATE OR REPLACE TABLE gold.player_segments AS
SELECT
    player_id,
    lifetime_revenue_usd,
    active_days,
    last_seen,
    CASE
        WHEN lifetime_revenue_usd >= 5                   THEN 'whale'
        WHEN active_days          >= 7
         AND lifetime_revenue_usd  = 0                   THEN 'engaged_free'
        WHEN CURRENT_DATE - last_seen > 14               THEN 'churned'
        ELSE                                                  'casual'
    END AS segment
FROM gold.player_ltv;


-- ── Segment Summary (convenience view) ──────────────────────────────────────
CREATE OR REPLACE VIEW gold.segment_summary AS
SELECT
    segment,
    COUNT(*)                                                        AS player_count,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 1)             AS pct_of_total,
    ROUND(AVG(lifetime_revenue_usd), 2)                            AS avg_ltv_usd,
    ROUND(SUM(lifetime_revenue_usd), 2)                            AS total_revenue_usd,
    ROUND(AVG(active_days), 1)                                     AS avg_active_days
FROM gold.player_segments
GROUP BY segment
ORDER BY total_revenue_usd DESC;


-- ── D1 / D7 / D30 Retention Cohorts ─────────────────────────────────────────
CREATE OR REPLACE TABLE gold.retention_cohorts AS
WITH cohorts AS (
    SELECT
        player_id,
        DATE_TRUNC('week', registered_at)               AS cohort_week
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
        DATEDIFF('day', CAST(c.cohort_week AS DATE), a.active_date) AS days_since_reg
    FROM cohorts c
    JOIN activity a USING (player_id)
)
SELECT
    cohort_week,
    COUNT(DISTINCT player_id)                                            AS cohort_size,
    ROUND(100.0 * COUNT(DISTINCT CASE WHEN days_since_reg = 1
                         THEN player_id END)
          / COUNT(DISTINCT player_id), 1)                               AS d1_retention_pct,
    ROUND(100.0 * COUNT(DISTINCT CASE WHEN days_since_reg = 7
                         THEN player_id END)
          / COUNT(DISTINCT player_id), 1)                               AS d7_retention_pct,
    ROUND(100.0 * COUNT(DISTINCT CASE WHEN days_since_reg = 30
                         THEN player_id END)
          / COUNT(DISTINCT player_id), 1)                               AS d30_retention_pct
FROM day_diff
GROUP BY cohort_week
ORDER BY cohort_week;
