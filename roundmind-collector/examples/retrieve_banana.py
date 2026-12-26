"""Offline scene retrieval for AI-R02. Supply explicit query and reference snapshots."""
import argparse
import json
import math
from pathlib import Path

HARD = ("map", "area", "side", "ct_alive", "t_alive")
# Experimental distance scales, in the units of each recorded feature.
SCALES = {"ticks_since_freeze": 640, "hp": 25, "armor": 50, "equipment_value": 2000}


def rows(path):
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            yield json.loads(line)


def retrieve(query, candidates, limit):
    rounds = {}
    eligible = 0
    for row in candidates:
        if row["match"] == query["match"] or any(row[k] != query[k] for k in HARD):
            continue
        support = row["nearest_alive_teammate_units"]
        target = query["nearest_alive_teammate_units"]
        if (support is None) != (target is None):
            continue
        eligible += 1
        delta = {k: row[k] - query[k] for k in SCALES}
        units = [abs(delta[k]) / scale for k, scale in SCALES.items()]
        distance = math.dist(row["xyz"], query["xyz"])
        angle = abs((row["yaw"] - query["yaw"] + 180) % 360 - 180)
        teammate = support - target if target is not None else None
        units.extend([distance / 256, angle / 90, float(row["weapon"] != query["weapon"])])
        if teammate is not None:
            units.append(abs(teammate) / 512)
        score = sum(units) / len(units)
        key = row["match"], row["round"]
        rank = score, row["tick"], row["player"]
        if key in rounds and rounds[key][0] <= rank:
            continue
        rounds[key] = rank, {"scene": row, "distance": score, "differences": {
            **delta, "position_units": distance, "angle_degrees": angle, "teammate_units": teammate}}
    hits = sorted(rounds.values(), key=lambda item: item[0])
    return {"query": query, "eligible_snapshots": eligible, "distinct_rounds": len(hits),
            "distinct_matches": len({key[0] for key in rounds}),
            "neighbors": [hit for _, hit in hits[:limit]]}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("query_file", type=Path)
    cli.add_argument("reference_file", type=Path)
    cli.add_argument("tick", type=int)
    cli.add_argument("player")
    cli.add_argument("--limit", type=int, default=3)
    args = cli.parse_args()
    if args.limit < 1:
        cli.error("limit must be positive")
    queries = [r for r in rows(args.query_file) if (r["tick"], r["player"]) == (args.tick, args.player)]
    if len(queries) != 1:
        cli.error("expected one matching player and tick")
    print(json.dumps(retrieve(queries[0], rows(args.reference_file), args.limit), indent=2))
