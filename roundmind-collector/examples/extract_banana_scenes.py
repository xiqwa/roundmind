"""Export observable CT Banana samples for local double annotation."""
import argparse
import hashlib
import json
from bisect import bisect_right
from pathlib import Path

from demoparser2 import DemoParser


def extract(path, stride):
    with path.open("rb") as stream:
        match = hashlib.file_digest(stream, "sha256").hexdigest()
    parser = DemoParser(str(path.resolve()))
    if parser.parse_header()["map_name"] != "de_inferno":
        raise ValueError("Expected de_inferno")
    starts = sorted(set(parser.parse_event("round_freeze_end")["tick"]))
    rounds = parser.parse_event("round_end")
    fields = ["last_place_name", "team_num", "is_alive", "X", "Y", "Z",
              "yaw", "health", "active_weapon_name", "total_rounds_played", "inventory", "balance", "armor_value", "current_equip_value"]
    schedule = {}
    for end in rounds.itertuples():
        index = bisect_right(starts, end.tick) - 1
        if index >= 0:
            for tick in range(starts[index], end.tick, stride):
                schedule[tick] = end.round
    personal_events = {}
    for event_name in ("weapon_fire", "player_hurt"):
        for event in parser.parse_event(event_name).itertuples():
            evidence = {"source": event_name, "first_available_tick": int(event.tick)}
            if event_name == "weapon_fire":
                evidence["own_weapon"] = event.weapon
            else:
                evidence["own_health_after_hit"] = int(event.health)
            personal_events.setdefault(str(event.user_steamid), []).append(evidence)
    for events in personal_events.values():
        events.sort(key=lambda event: event["first_available_tick"])
    frames = parser.parse_ticks(fields, ticks=sorted(schedule))
    for tick, group in frames.groupby("tick"):
        allies = group[(group.team_num == 3) & (group.is_alive == True)]
        for actor in allies[allies.last_place_name == "Banana"].itertuples():
            if actor.total_rounds_played + 1 != schedule[tick]:
                continue
            key = f"{match}/{actor.steamid}".encode()
            peers = allies[allies.steamid != actor.steamid]
            distances = sum((peers[k] - getattr(actor, k)) ** 2 for k in ("X", "Y", "Z"))
            # Strictly earlier ticks avoid assuming ordering within a tick.
            start = starts[bisect_right(starts, tick) - 1]
            history = [e for e in personal_events.get(str(actor.steamid), [])
                       if max(start, tick - stride) <= e["first_available_tick"] < tick]
            yield {"personal_events": history, "match": match, "round": int(schedule[tick]), "tick": int(tick),
                   "player": hashlib.sha256(key).hexdigest()[:16],
                   "area_source": "last_place_name", "area": "Banana",
                   "xyz": [actor.X, actor.Y, actor.Z], "yaw": actor.yaw,
                   "map": "de_inferno", "side": "CT", "ticks_since_freeze": int(tick - starts[bisect_right(starts, tick) - 1]),
                   "ct_alive": len(allies), "t_alive": int(((group.team_num == 2) & group.is_alive).sum()),
                   "inventory": list(actor.inventory) if actor.inventory is not None else None,
                   "balance": int(actor.balance), "armor": int(actor.armor_value),
                   "equipment_value": int(actor.current_equip_value), "hp": int(actor.health), "weapon": actor.active_weapon_name,
                   "nearest_alive_teammate_units": float(distances.min() ** 0.5) if len(peers) else None}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("demo", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--stride", type=int, default=64)
    args = cli.parse_args()
    if args.stride < 1:
        cli.error("stride must be positive")
    rows = list(extract(args.demo, args.stride))
    args.output.write_text("".join(json.dumps(row, allow_nan=False) + "\n" for row in rows), encoding="utf-8")
    print(len(rows), "samples;", len({r["round"] for r in rows}), "rounds")


