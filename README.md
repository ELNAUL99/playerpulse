# 🎮 PlayerPulse — Game Analytics Data Pipeline

A self-contained data engineering portfolio project demonstrating a production-style
**Medallion Architecture** pipeline for processing game telemetry events.

---

## What This Project Demonstrates

| Skill | Where |
|---|---|
| Python & SQL | `pipeline/`, `sql/` |
| ETL / ELT design | Bronze → Silver → Gold layers |
| Data warehousing concepts | DuckDB (local Snowflake/BigQuery stand-in) |
| Data quality & testing | `pipeline/quality.py`, `tests/` |
| AI-enabled workflows | `analysis/ai_segments.py` (LLM-assisted churn commentary) |
| Data governance | Schema enforcement, PII masking in Silver layer |

---

## Architecture

```
Raw JSON events
      │
      ▼
┌──────────────┐
│    BRONZE    │  Raw ingestion — append-only, no transformation
│  (DuckDB)    │  Tables: raw_events, raw_sessions
└──────┬───────┘
       │
       ▼
┌──────────────┐
│    SILVER    │  Cleaned, typed, deduplicated, PII-masked
│  (DuckDB)    │  Tables: events, sessions, players
└──────┬───────┘
       │
       ▼
┌──────────────┐
│     GOLD     │  Aggregated business metrics, ready for dashboards
│  (DuckDB)    │  Tables: daily_kpis, player_segments, retention_cohorts
└──────────────┘
       │
       ▼
   analysis/     AI-assisted player segment narrative + churn risk scoring
```

---

## Quick Start

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Generate synthetic game event data
python pipeline/generate_events.py --days 30 --players 500

# 3. Run the full pipeline
python pipeline/run_pipeline.py

# 4. View gold-layer KPIs
python analysis/report.py

# 5. (Optional) AI segment commentary — requires ANTHROPIC_API_KEY
python analysis/ai_segments.py
```

---

## Project Layout

```
playerpulse/
├── pipeline/
│   ├── generate_events.py     # Synthetic data generator
│   ├── ingest.py              # Bronze layer loader
│   ├── transform.py           # Silver layer cleaner
│   ├── aggregate.py           # Gold layer aggregator
│   ├── quality.py             # Data quality checks
│   └── run_pipeline.py        # Orchestrator (runs all stages)
├── sql/
│   ├── silver_transform.sql   # Silver CTEs and cleaning logic
│   └── gold_aggregate.sql     # Gold KPI + cohort queries
├── analysis/
│   ├── report.py              # Prints gold KPI summary to terminal
│   └── ai_segments.py         # LLM-powered player segment insights
├── tests/
│   ├── test_ingest.py
│   ├── test_transform.py
│   └── test_quality.py
├── data/                      # Auto-created by pipeline
│   ├── raw/                   # JSON event files
│   ├── bronze/, silver/, gold/
├── requirements.txt
└── README.md
```

---

## Data Model — Key Events

| Event Type | Description |
|---|---|
| `session_start` | Player opens the game |
| `session_end` | Player closes the game (with duration) |
| `level_complete` | Player finishes a level with score |
| `item_purchased` | In-game purchase event |
| `achievement_unlocked` | Player unlocked an achievement |

---

## Gold Layer Metrics

- **DAU / WAU / MAU** — Daily/Weekly/Monthly Active Users
- **ARPU** — Average Revenue Per User
- **Session Length Distribution** — p50, p90, p99
- **D1 / D7 / D30 Retention** — Cohort-based retention curves
- **Player Segments** — Whales, Engaged Free, Casual, Churned

---

## Extending This Project

Swap DuckDB for the real thing by changing the connection string in `pipeline/db.py`:

```python
# Local (default)
con = duckdb.connect("data/warehouse.duckdb")

# Snowflake
import snowflake.connector
con = snowflake.connector.connect(...)

# BigQuery
from google.cloud import bigquery
client = bigquery.Client()
```

The SQL in `sql/` is standard and runs unchanged on Snowflake / BigQuery / Databricks.
