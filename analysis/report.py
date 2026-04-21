"""
analysis/report.py
-------------------
Prints a formatted KPI summary from Gold layer tables.
Run after  python pipeline/run_pipeline.py

Usage:
    python analysis/report.py
"""

from pipeline.db import get_connection


def hr(char="─", width=52):
    print(char * width)


def main() -> None:
    with get_connection() as con:
        # ── Summary stats ─────────────────────────────────────────────────
        totals = con.execute("""
            SELECT
                (SELECT COUNT(*) FROM gold.player_ltv) AS total_players,
                ROUND(SUM(daily_revenue_usd), 2)       AS total_revenue,
                ROUND(AVG(dau), 0)                     AS avg_dau,
                ROUND(AVG(avg_session_s / 60.0), 1)    AS avg_session_min
            FROM gold.daily_kpis
        """).fetchone()

        print()
        hr("═")
        print("  PlayerPulse  —  Gold Layer KPI Report")
        hr("═")
        print(f"  Total players          {int(totals[0]):>10,}")
        print(f"  Total revenue          ${totals[1]:>10,.2f}")
        print(f"  Avg DAU                {int(totals[2]):>10,}")
        print(f"  Avg session length     {totals[3]:>9.1f} min")
        hr()

        # ── Segment breakdown ──────────────────────────────────────────────
        print("  Player Segments")
        hr()
        segs = con.execute("""
            SELECT
                segment,
                COUNT(*)                                                     AS player_count,
                ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 1)          AS pct_of_total,
                ROUND(AVG(lifetime_revenue_usd), 2)                         AS avg_ltv_usd,
                ROUND(SUM(lifetime_revenue_usd), 2)                         AS total_revenue_usd
            FROM gold.player_segments
            GROUP BY segment
            ORDER BY total_revenue_usd DESC
        """).fetchall()
        print(f"  {'Segment':<15} {'Count':>7}  {'%':>5}  {'Avg LTV':>8}  {'Revenue':>10}")
        hr()
        for seg, cnt, pct, avg_ltv, rev in segs:
            print(
                f"  {seg:<15} {cnt:>7,}  {pct:>4.1f}%  "
                f"${avg_ltv:>7.2f}  ${rev:>9.2f}"
            )
        hr()

        # ── Last 7 days of KPIs ────────────────────────────────────────────
        print("  Last 7 Days")
        hr()
        recent = con.execute("""
            SELECT date, dau, daily_revenue_usd,
                   ROUND(100.0 * paying_users / NULLIF(dau, 0), 1) AS conv_pct,
                   ROUND(p50_session_s / 60.0, 1) AS p50_min
            FROM gold.daily_kpis
            ORDER BY date DESC
            LIMIT 7
        """).fetchall()
        print(f"  {'Date':<12} {'DAU':>6}  {'Revenue':>9}  {'Conv%':>6}  {'p50 min':>8}")
        hr()
        for date, dau, rev, conv, p50 in recent:
            print(
                f"  {str(date):<12} {dau:>6,}  ${rev:>8.2f}  "
                f"{conv:>5.1f}%  {p50:>7.1f}"
            )
        hr()

        # ── Retention cohorts ──────────────────────────────────────────────
        print("  Retention Cohorts (most recent 4 weeks)")
        hr()
        cohorts = con.execute("""
            SELECT cohort_week, cohort_size,
                   d1_retention, d7_retention, d30_retention
            FROM gold.retention_cohorts
            ORDER BY cohort_week DESC
            LIMIT 4
        """).fetchall()
        print(f"  {'Week':<12} {'Size':>6}  {'D1%':>6}  {'D7%':>6}  {'D30%':>6}")
        hr()
        for wk, sz, d1, d7, d30 in cohorts:
            print(
                f"  {str(wk)[:10]:<12} {sz:>6,}  "
                f"{d1:>5.1f}%  {d7:>5.1f}%  {d30:>5.1f}%"
            )
        hr("═")
        print()


if __name__ == "__main__":
    main()
