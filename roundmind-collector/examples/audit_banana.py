"""Audit generated Banana scene files against registered demo timelines."""
import argparse
from collections import Counter
import json
from pathlib import Path

from retrieve_banana import retrieve, rows


def audit(samples, source):
    starts = source["freeze_end_ticks"]
    seen = set()
    errors = Counter()
    counts = Counter()
    for row in samples:
        rnd, tick = row["round"], row["tick"]
        key = rnd, tick, row["player"]
        if key in seen:
            errors["duplicate_scene"] += 1
        seen.add(key)
        counts[rnd] += 1
        if not 1 <= rnd <= len(starts):
            errors["invalid_round"] += 1
            continue
        start = starts[rnd - 1]
        if not start <= tick < source["round_end_ticks"][str(rnd)] or tick - start != row["ticks_since_freeze"]:
            errors["round_boundary"] += 1
        if (row["map"], row["side"], row["area"]) != ("de_inferno", "CT", "Banana"):
            errors["scene_scope"] += 1
        if not (1 <= row["ct_alive"] <= 5 and 0 <= row["t_alive"] <= 5 and 1 <= row["hp"] <= 100):
            errors["player_state"] += 1
        for event in row["personal_events"]:
            if not start <= event["first_available_tick"] < tick:
                errors["event_time"] += 1
            allowed = {"weapon_fire": "own_weapon", "player_hurt": "own_health_after_hit"}
            if set(event) != {"source", "first_available_tick", allowed.get(event["source"])}:
                errors["event_fields"] += 1
    return {"snapshots": len(samples), "samples_per_round": dict(sorted(counts.items())),
            "registered_rounds_without_samples": sorted(set(range(1, len(starts) + 1)) - counts.keys()),
            "violations": dict(errors)}


def coverage(query, reference):
    missing = Counter()
    depths = Counter()
    for row in query:
        result = retrieve(row, reference, 3)
        depth = min(3, result["distinct_rounds"])
        depths[depth] += 1
        if not depth:
            missing[f'{row["ct_alive"]} CT / {row["t_alive"]} T'] += 1
    return {"reference_rounds_per_query_capped_at_3": dict(sorted(depths.items())),
            "unmatched_snapshots_by_alive_counts": dict(missing.most_common())}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("registry", type=Path)
    cli.add_argument("first", type=Path)
    cli.add_argument("second", type=Path)
    args = cli.parse_args()
    registry = {s["sha256"]: s for s in json.loads(args.registry.read_text(encoding="utf-8"))}
    datasets = []
    report = {}
    for path in (args.first, args.second):
        samples = list(rows(path))
        matches = {s["match"] for s in samples}
        if len(matches) != 1 or not matches <= registry.keys():
            cli.error(f"{path} must contain exactly one registered match")
        match = matches.pop()
        if match in report:
            cli.error("coverage comparison requires distinct matches")
        report[match] = audit(samples, registry[match])
        datasets.append((match, samples))
    for index, (match, samples) in enumerate(datasets):
        report[match]["cross_match_coverage"] = coverage(samples, datasets[1-index][1])
    print(json.dumps(report, indent=2))
    return int(any(item["violations"] for item in report.values()))


if __name__ == "__main__":
    raise SystemExit(main())

