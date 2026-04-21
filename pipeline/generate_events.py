"""
pipeline/generate_events.py
----------------------------
Generates synthetic game telemetry events and writes them as newline-delimited
JSON into data/raw/.  Simulates 'days' days of activity for 'players' players.

Usage:
    python pipeline/generate_events.py --days 30 --players 500
"""

import argparse
import json
import random
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from faker import Faker

fake = Faker()
random.seed(42)

RAW_DIR = Path("data/raw")

# ── Player archetypes ────────────────────────────────────────────────────────
ARCHETYPES = {
    "whale":        {"weight": 0.05, "daily_sessions": (2, 5),  "purchase_prob": 0.40, "churn_after": 90},
    "engaged_free": {"weight": 0.25, "daily_sessions": (1, 3),  "purchase_prob": 0.05, "churn_after": 30},
    "casual":       {"weight": 0.50, "daily_sessions": (0, 2),  "purchase_prob": 0.01, "churn_after": 14},
    "churned":      {"weight": 0.20, "daily_sessions": (0, 1),  "purchase_prob": 0.00, "churn_after": 3},
}

ITEMS = [
    {"id": "skin_dragon",   "price": 9.99},
    {"id": "coin_pack_100", "price": 0.99},
    {"id": "coin_pack_500", "price": 3.99},
    {"id": "boost_xp",      "price": 1.99},
    {"id": "season_pass",   "price": 14.99},
]

ACHIEVEMENTS = [
    "first_kill", "level_10", "level_50", "collector",
    "speed_runner", "no_damage_run", "social_butterfly",
]


def make_player(player_index: int) -> dict:
    archetype = random.choices(
        list(ARCHETYPES.keys()),
        weights=[a["weight"] for a in ARCHETYPES.values()],
    )[0]
    return {
        "player_id": str(uuid.uuid4()),
        "username": fake.user_name() + str(player_index),
        # PII — will be masked in Silver layer
        "email": fake.email(),
        "country": fake.country_code(),
        "archetype": archetype,
        "registered_at": fake.date_time_between(
            start_date="-120d", end_date="-30d"
        ).isoformat(),
    }


def generate_day(players: list[dict], date: datetime) -> list[dict]:
    events = []
    for player in players:
        arch = ARCHETYPES[player["archetype"]]
        days_since_reg = (date - datetime.fromisoformat(player["registered_at"])).days

        # Churn logic: player stops playing after their churn window
        if days_since_reg > arch["churn_after"] and random.random() > 0.1:
            continue

        n_sessions = random.randint(*arch["daily_sessions"])
        for _ in range(n_sessions):
            session_id = str(uuid.uuid4())
            session_start = date + timedelta(
                hours=random.randint(6, 23),
                minutes=random.randint(0, 59),
            )
            session_duration_s = random.randint(120, 5400)  # 2 min – 1.5 h
            session_end = session_start + timedelta(seconds=session_duration_s)

            # session_start
            events.append({
                "event_id": str(uuid.uuid4()),
                "event_type": "session_start",
                "player_id": player["player_id"],
                "session_id": session_id,
                "ts": session_start.isoformat(),
                "properties": {"platform": random.choice(["ios", "android", "pc"])},
            })

            # level_complete events during session
            levels_played = random.randint(1, 8)
            for lvl in range(levels_played):
                events.append({
                    "event_id": str(uuid.uuid4()),
                    "event_type": "level_complete",
                    "player_id": player["player_id"],
                    "session_id": session_id,
                    "ts": (session_start + timedelta(
                        seconds=random.randint(30, session_duration_s - 30)
                    )).isoformat(),
                    "properties": {
                        "level": random.randint(1, 100),
                        "score": random.randint(500, 50000),
                        "stars": random.choices([1, 2, 3], weights=[0.3, 0.4, 0.3])[0],
                    },
                })

            # Possible purchase
            if random.random() < arch["purchase_prob"]:
                item = random.choice(ITEMS)
                events.append({
                    "event_id": str(uuid.uuid4()),
                    "event_type": "item_purchased",
                    "player_id": player["player_id"],
                    "session_id": session_id,
                    "ts": (session_start + timedelta(
                        seconds=random.randint(30, session_duration_s - 10)
                    )).isoformat(),
                    "properties": {
                        "item_id": item["id"],
                        "price_usd": item["price"],
                        "currency": "USD",
                    },
                })

            # Possible achievement
            if random.random() < 0.08:
                events.append({
                    "event_id": str(uuid.uuid4()),
                    "event_type": "achievement_unlocked",
                    "player_id": player["player_id"],
                    "session_id": session_id,
                    "ts": (session_start + timedelta(
                        seconds=random.randint(10, session_duration_s)
                    )).isoformat(),
                    "properties": {
                        "achievement_id": random.choice(ACHIEVEMENTS),
                    },
                })

            # session_end
            events.append({
                "event_id": str(uuid.uuid4()),
                "event_type": "session_end",
                "player_id": player["player_id"],
                "session_id": session_id,
                "ts": session_end.isoformat(),
                "properties": {"duration_seconds": session_duration_s},
            })

    return events


def main(days: int = 30, n_players: int = 500) -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    print(f"Generating {n_players} players over {days} days…")
    players = [make_player(i) for i in range(n_players)]

    # Write player registry
    with open(RAW_DIR / "players.jsonl", "w") as f:
        for p in players:
            f.write(json.dumps(p) + "\n")

    # Write one events file per day
    base_date = datetime.utcnow() - timedelta(days=days)
    total_events = 0
    for d in range(days):
        date = base_date + timedelta(days=d)
        events = generate_day(players, date)
        total_events += len(events)
        fname = RAW_DIR / f"events_{date.strftime('%Y-%m-%d')}.jsonl"
        with open(fname, "w") as f:
            for e in events:
                f.write(json.dumps(e) + "\n")

    print(f"✓ {total_events:,} events written to {RAW_DIR}/")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--days",    type=int, default=30)
    parser.add_argument("--players", type=int, default=500)
    args = parser.parse_args()
    main(args.days, args.players)
