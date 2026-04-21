"""
analysis/ai_segments.py
------------------------
Uses the Anthropic API to generate a plain-English narrative analysis of each
player segment — turning raw numbers into actionable product insights.

This demonstrates "AI-enabled data workflows" from the job description.

Usage:
    export ANTHROPIC_API_KEY=sk-ant-...
    python analysis/ai_segments.py
"""

import json
import os
import anthropic
from pipeline.db import get_connection


def gather_segment_stats(con) -> dict:
    """Pull Gold-layer segment stats for the LLM prompt."""
    segs = con.execute("""
        SELECT segment, player_count, pct_of_total,
               avg_ltv_usd, total_revenue_usd, avg_active_days
        FROM gold.segment_summary
    """).fetchall()

    totals = con.execute("""
        SELECT
            ROUND(SUM(daily_revenue_usd), 2)      AS total_rev,
            ROUND(AVG(dau), 0)                    AS avg_dau,
            ROUND(AVG(avg_session_s / 60.0), 1)   AS avg_session_min
        FROM gold.daily_kpis
    """).fetchone()

    retention = con.execute("""
        SELECT ROUND(AVG(d1_retention_pct), 1),
               ROUND(AVG(d7_retention_pct), 1),
               ROUND(AVG(d30_retention_pct), 1)
        FROM gold.retention_cohorts
    """).fetchone()

    return {
        "segments": [
            {
                "segment": s[0],
                "player_count": s[1],
                "pct_of_total": s[2],
                "avg_ltv_usd": s[3],
                "total_revenue_usd": s[4],
                "avg_active_days": s[5],
            }
            for s in segs
        ],
        "overall": {
            "total_revenue_usd": totals[0],
            "avg_dau": int(totals[1]),
            "avg_session_min": totals[2],
            "d1_retention_pct": retention[0],
            "d7_retention_pct": retention[1],
            "d30_retention_pct": retention[2],
        },
    }


def build_prompt(stats: dict) -> str:
    return f"""You are a senior data analyst at a mobile games company.
Below is a JSON summary of our player base metrics from the last 30 days.

{json.dumps(stats, indent=2)}

Please provide:
1. A 2-sentence executive summary of overall game health.
2. For EACH segment (whale, engaged_free, casual, churned), one specific,
   data-driven recommendation the product team could act on this sprint.
3. The single highest-leverage opportunity you see in the data.

Be concise and specific. Reference actual numbers from the data.
"""


def main() -> None:
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        print("⚠  ANTHROPIC_API_KEY not set — skipping AI analysis.")
        print("   Set it and re-run: export ANTHROPIC_API_KEY=sk-ant-...")
        return

    print("\n── AI SEGMENT ANALYSIS ──────────────────────────")
    print("  Gathering Gold layer stats…")

    with get_connection() as con:
        stats = gather_segment_stats(con)

    print("  Calling Anthropic API…\n")
    client = anthropic.Anthropic(api_key=api_key)
    message = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=1024,
        messages=[{"role": "user", "content": build_prompt(stats)}],
    )

    print(message.content[0].text)
    print()


if __name__ == "__main__":
    main()
