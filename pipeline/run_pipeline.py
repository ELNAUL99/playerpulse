"""
pipeline/run_pipeline.py
-------------------------
Runs all pipeline stages in order:
    generate → ingest → transform → aggregate → quality checks

Usage:
    python pipeline/run_pipeline.py
    python pipeline/run_pipeline.py --skip-generate   # if data already exists
"""

import argparse
import time

from pipeline import generate_events, ingest, transform, aggregate, quality


def main(skip_generate: bool = False, days: int = 30, players: int = 500) -> None:
    start = time.time()
    print("\n╔══════════════════════════════════════════════╗")
    print("║         PlayerPulse  Pipeline  Runner        ║")
    print("╚══════════════════════════════════════════════╝\n")

    if not skip_generate:
        generate_events.main(days=days, n_players=players)
        print()

    ingest.run()
    transform.run()
    aggregate.run()
    all_passed = quality.run()

    elapsed = time.time() - start
    status = "SUCCESS" if all_passed else "COMPLETED WITH FAILURES"
    print(f"Pipeline {status} in {elapsed:.1f}s")
    print("Run  python analysis/report.py  to view KPIs\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-generate", action="store_true")
    parser.add_argument("--days",    type=int, default=30)
    parser.add_argument("--players", type=int, default=500)
    args = parser.parse_args()
    main(args.skip_generate, args.days, args.players)
