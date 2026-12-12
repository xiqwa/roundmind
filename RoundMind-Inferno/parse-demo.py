"""Convert a CS2 Inferno demo to the viewer's sampled replay format.

Version 3 adds what the viewer needs to reproduce in-game effects:
per-shot ticks (recoil, muzzle flash, tracers), grenade flight paths, smoke / fire / flash / HE / decoy
lifetimes, flash blindness, jumps, scope level and the aim punch the game adds to the eye angles.
"""

import argparse
from bisect import bisect_right
import gzip
from itertools import groupby
import json
import math
import os
from pathlib import Path


FIELDS = ["team_num", "is_alive", "X", "Y", "Z", "yaw", "pitch", "health", "duck_amount"]
HUD_FIELDS = ["active_weapon_name", "active_weapon_ammo", "balance"]
VIEW_FIELDS = ["zoom_lvl", "aim_punch_angle"]
EVENTS = ["round_start", "round_freeze_end", "round_end", "player_death", "bomb_planted"]
EFFECT_EVENTS = [
    "weapon_fire", "player_blind", "smokegrenade_detonate", "smokegrenade_expired", "inferno_startburn",
    "inferno_expire", "flashbang_detonate", "hegrenade_detonate", "decoy_started", "decoy_detonate",
    "player_jump", "weapon_reload", "weapon_zoom", "item_equip", "bomb_beginplant", "bomb_begindefuse",
]
# Viewmodel actions: event -> action kind. They drive the first-person animation on the exact tick.
ACTIONS = {
    "weapon_reload": "reload", "weapon_zoom": "zoom", "item_equip": "equip",
    "bomb_beginplant": "plant", "bomb_begindefuse": "defuse",
}
PROJECTILES = {
    "CSmokeGrenadeProjectile": "smoke", "CFlashbangProjectile": "flash", "CHEGrenadeProjectile": "he",
    "CMolotovProjectile": "molotov", "CDecoyProjectile": "decoy",
}
# Pairs of (start event, end event) that bound a lasting effect. Values are the viewer's effect kinds.
LASTING = {
    "smoke": ("smokegrenade_detonate", "smokegrenade_expired", 22.0),
    "fire": ("inferno_startburn", "inferno_expire", 7.03),
    "decoy": ("decoy_started", "decoy_detonate", 15.0),
}
INSTANT = {"flashbang_detonate": "flash", "hegrenade_detonate": "he"}
TICK_RATE = 64
SAMPLE_STEP = 4
PATH_STEP = 2


def finite(*values):
    try:
        return all(value is not None and math.isfinite(float(value)) for value in values)
    except (TypeError, ValueError):
        return False


def whole(value, default=0):
    return int(value) if finite(value) else default


WINNERS = {"T": "T", "CT": "CT", 2: "T", 3: "CT", "2": "T", "3": "CT"}


def round_number(row, played_offset):
    """Newer demos carry `round`; older ones only `total_rounds_played` (rounds finished before the event)."""
    if finite(row.get("round")):
        return int(row["round"])
    if finite(row.get("total_rounds_played")):
        return int(row["total_rounds_played"]) + played_offset
    return None


def make_rounds(tables):
    for row in tables["round_end"]:
        row["winner"] = WINNERS.get(row.get("winner"), row.get("winner"))
        row["round"] = round_number(row, 1)
    starts = sorted(
        (int(row["tick"]), number)
        for row in tables["round_start"]
        if not row["is_warmup_period"] and (number := round_number(row, 1)) is not None and number >= 1
    )
    ends = [
        row for row in tables["round_end"]
        if not row["is_warmup_period"] and row["winner"] in ("T", "CT") and row["round"] is not None
    ]
    # Some demos number `round_end` one ahead of the matching `round_start` (the counter has already
    # advanced). Trust tick order: an end belongs to the latest start before it.
    for end in ends:
        before = [number for tick, number in starts if tick < end["tick"]]
        if before:
            end["round"] = before[-1]
    # Older demos flag the first round's start as warmup. Start such a round at its freeze period instead.
    known = {number for _, number in starts}
    for end in ends:
        if end["round"] not in known:
            freeze = [int(row["tick"]) for row in tables["round_freeze_end"]
                      if not row["is_warmup_period"] and row["tick"] < end["tick"]
                      and round_number(row, 1) == end["round"]]
            if freeze:
                starts.append((max(0, min(freeze) - 15 * TICK_RATE), end["round"]))
                known.add(end["round"])
    starts.sort()
    rounds = []
    for index, (start, number) in enumerate(starts):
        next_start = starts[index + 1][0] if index + 1 < len(starts) else float("inf")
        end = next((row for row in ends if row["round"] == number and start < row["tick"] <= next_start), None)
        if end is None:
            continue
        freeze = next((
            int(row["tick"]) for row in tables["round_freeze_end"]
            if start <= row["tick"] < end["tick"] and not row["is_warmup_period"]
        ), start)
        rounds.append({
            "number": number, "start": start, "live": freeze, "end": int(end["tick"]),
            "winner": end["winner"], "frames": [], "kills": [],
            "shots": [], "nades": [], "effects": [], "blinds": [], "jumps": [], "actions": [],
        })
    return rounds


def read_events(parser, names, **options):
    """Parse each event on its own so one missing event type never hides the others."""
    tables = {}
    for name in names:
        try:
            frame = parser.parse_event(name, **options)
        except Exception:  # demoparser2 raises plain Exceptions for unknown events.
            frame = None
        tables[name] = frame.to_dict("records") if hasattr(frame, "to_dict") else []
    return tables


def short_weapon(name):
    return str(name or "").removeprefix("weapon_")


def grenade_paths(parser, round_at, slot_of):
    """Return each thrown grenade's flight as (round index, entry) pairs.

    Projectile entities are reused, and some demos report a stale position before the throw, so the
    flight is the run of ticks from the first movement to the last movement, plus one resting sample.
    """
    try:
        table = parser.parse_grenades()
    except Exception:
        return []
    table = table[table["grenade_type"].isin(PROJECTILES) & table["x"].notna()]
    table = table.sort_values(["grenade_entity_id", "tick"], kind="stable")
    result = []
    for (_, kind), rows in table.groupby(["grenade_entity_id", "grenade_type"], sort=False):
        ticks = rows["tick"].to_numpy()
        xs, ys, zs = rows["x"].to_numpy(), rows["y"].to_numpy(), rows["z"].to_numpy()
        owners = rows["steamid"].to_numpy()
        start = 0
        for stop in range(1, len(ticks) + 1):
            if stop < len(ticks) and ticks[stop] - ticks[stop - 1] <= 2:
                continue
            flight = slice(start, stop)
            start = stop
            span_t, span_x, span_y, span_z = ticks[flight], xs[flight], ys[flight], zs[flight]
            moving = [
                i for i in range(1, len(span_t))
                if abs(span_x[i] - span_x[i - 1]) + abs(span_y[i] - span_y[i - 1]) + abs(span_z[i] - span_z[i - 1]) > .2
            ]
            if len(moving) < 3:
                continue
            first, last = moving[0] - 1, min(len(span_t) - 1, moving[-1] + 1)
            index = round_at(int(span_t[first]))
            if index is None:
                continue
            path = []
            for i in range(first, last + 1):
                if (span_t[i] - span_t[first]) % PATH_STEP and i != last:
                    continue
                path.extend((round(float(span_x[i]), 1), round(float(span_y[i]), 1), round(float(span_z[i]), 1)))
            owner = slot_of(owners[flight][first])
            result.append((index, [PROJECTILES[kind], owner, int(span_t[first]), int(span_t[last]), PATH_STEP, path]))
    return result


def parse(input_path, name, any_map=False):
    if os.name == "nt":
        # Polars' Windows probe rejects the installed runtime's SSE3 feature name.
        os.environ.setdefault("POLARS_SKIP_CPU_CHECK", "1")
    from demoparser2 import DemoParser

    parser = DemoParser(str(input_path))
    header = parser.parse_header()
    map_name = header.get("map_name")
    if map_name != "de_inferno" and not any_map:
        raise ValueError(f'当前查看器只支持 Inferno，此录像地图为 {map_name or "未知"}')
    tables = {
        event: frame.to_dict("records")
        for event, frame in parser.parse_events(EVENTS, other=["is_warmup_period", "total_rounds_played"])
    }
    rounds = make_rounds(tables)
    if not rounds:
        raise ValueError("录像里没有可回放的完整回合")
    boundaries = [round_data["start"] for round_data in rounds]

    def round_at(tick):
        index = bisect_right(boundaries, tick) - 1
        return index if index >= 0 and tick <= rounds[index]["end"] else None

    ticks = set()
    for row in tables.get("bomb_planted", ()):
        tick = int(row["tick"])
        index = round_at(tick)
        if index is not None and not row["is_warmup_period"]:
            rounds[index]["plant"] = tick
    for row in tables["player_death"]:
        tick = int(row["tick"])
        index = round_at(tick)
        if index is None or row["is_warmup_period"]:
            continue
        rounds[index]["kills"].append([
            tick, str(row["attacker_steamid"]), str(row["user_steamid"]), str(row["weapon"]),
            int(bool(row.get("headshot"))), whole(row.get("penetrated")),
            int(bool(row.get("thrusmoke"))), int(bool(row.get("noscope"))), int(bool(row.get("attackerblind"))),
        ])
        ticks.add(tick)
        if tick < rounds[index]["end"]:
            ticks.add(tick + 1)
    for round_data in rounds:
        ticks.update(range(round_data["start"], round_data["end"] + 1, SAMPLE_STEP))
        ticks.update((round_data["live"], round_data["end"]))
        round_data["kills"].sort(key=lambda event: event[0])

    # Effects reference players by slot, which the tick table assigns, so read them after the ticks.
    effects = read_events(parser, EFFECT_EVENTS, player=["X", "Y", "Z"])
    for row in effects["weapon_fire"]:
        ticks.add(int(row["tick"]))

    data = parser.parse_ticks(FIELDS + HUD_FIELDS + VIEW_FIELDS, ticks=sorted(ticks)).sort_values("tick", kind="stable")
    columns = ["tick", "steamid", "name", *FIELDS, *HUD_FIELDS, *VIEW_FIELDS]
    data = data.reindex(columns=columns)
    players = []
    slots = {}
    index = 0
    for tick, rows in groupby(data.itertuples(index=False, name=None), key=lambda row: row[0]):
        while index + 1 < len(rounds) and tick >= rounds[index + 1]["start"]:
            index += 1
        if tick < rounds[index]["start"] or tick > rounds[index]["end"]:
            continue
        frame = {}
        for _, steamid, player_name, team, alive, x, y, z, yaw, pitch, hp, duck, weapon, ammo, balance, zoom, punch in rows:
            if not steamid or team not in (2, 3):
                continue
            player_id = str(steamid)
            if player_id not in slots:
                slots[player_id] = len(players)
                players.append({"id": player_id, "name": str(player_name)})
            slot = slots[player_id]
            active = bool(alive and hp > 0 and all(math.isfinite(value) for value in (x, y, z)))
            pose = [
                round(float(value), digits) if math.isfinite(value) else 0
                for value, digits in zip((x, y, z, yaw, pitch), (2, 2, 2, 1, 1))
            ] if active else [0, 0, 0, 0, 0]
            crouch = round(min(1, max(0, float(duck))), 3) if active and duck is not None and math.isfinite(duck) else 0
            punch_pitch = punch_yaw = 0
            if active and punch is not None and hasattr(punch, "__len__") and len(punch) >= 2 and finite(punch[0], punch[1]):
                punch_pitch, punch_yaw = round(float(punch[0]), 2), round(float(punch[1]), 2)
            frame[slot] = [
                slot, int(team), int(hp) if active else 0, *pose, crouch,
                weapon if active and isinstance(weapon, str) else "",
                int(ammo) if active and ammo is not None and math.isfinite(ammo) and ammo >= 0 else None,
                int(balance) if balance is not None and math.isfinite(balance) else None,
                int(zoom) if active and finite(zoom) else 0, punch_pitch, punch_yaw,
            ]
        if frame:
            rounds[index]["frames"].append([int(tick), list(frame.values())])

    slot_of = lambda steamid: slots.get(str(steamid), -1)  # noqa: E731
    for row in effects["weapon_fire"]:
        tick = int(row["tick"])
        index = round_at(tick)
        slot = slot_of(row.get("user_steamid"))
        if index is not None and slot >= 0:
            rounds[index]["shots"].append([tick, slot, short_weapon(row.get("weapon")), int(bool(row.get("silenced")))])
    for row in effects["player_jump"]:
        tick = int(row["tick"])
        index = round_at(tick)
        slot = slot_of(row.get("user_steamid"))
        if index is not None and slot >= 0:
            rounds[index]["jumps"].append([tick, slot])
    for event, kind in ACTIONS.items():
        for row in effects[event]:
            tick = int(row["tick"])
            index = round_at(tick)
            slot = slot_of(row.get("user_steamid"))
            if index is None or slot < 0:
                continue
            detail = None
            if kind == "equip":
                detail = short_weapon(row.get("item"))
                if row.get("issilenced"):
                    detail += ":silenced"
            elif kind == "defuse":
                detail = "kit" if row.get("haskit") else None
            rounds[index]["actions"].append([tick, slot, kind, detail])
    for row in effects["player_blind"]:
        tick = int(row["tick"])
        index = round_at(tick)
        slot = slot_of(row.get("user_steamid"))
        duration = row.get("blind_duration")
        if index is not None and slot >= 0 and finite(duration) and duration > 0:
            rounds[index]["blinds"].append([tick, slot, round(float(duration), 3), slot_of(row.get("attacker_steamid"))])

    def point(row):
        coordinates = [row.get(key) for key in ("x", "y", "z")]
        if not finite(*coordinates):
            coordinates = [row.get(key) for key in ("user_X", "user_Y", "user_Z")]
        return [round(float(value), 1) for value in coordinates] if finite(*coordinates) else None

    for kind, (start_event, end_event, default_seconds) in LASTING.items():
        endings = {}
        for row in effects[end_event]:
            endings.setdefault(row.get("entityid"), []).append(int(row["tick"]))
        for row in effects[start_event]:
            tick = int(row["tick"])
            index = round_at(tick)
            where = point(row)
            if index is None or where is None:
                continue
            later = [end for end in endings.get(row.get("entityid"), ()) if end > tick]
            end = min(later) if later else tick + round(default_seconds * TICK_RATE)
            rounds[index]["effects"].append([kind, tick, min(end, rounds[index]["end"] + 8 * TICK_RATE),
                                             *where, slot_of(row.get("user_steamid")), row.get("entityid")])
    for event, kind in INSTANT.items():
        for row in effects[event]:
            tick = int(row["tick"])
            index = round_at(tick)
            where = point(row)
            if index is not None and where is not None:
                rounds[index]["effects"].append([kind, tick, tick, *where, slot_of(row.get("user_steamid")),
                                                 row.get("entityid")])
    for index, entry in grenade_paths(parser, round_at, slot_of):
        rounds[index]["nades"].append(entry)
    for round_data in rounds:
        for key in ("shots", "jumps", "blinds", "effects", "actions"):
            round_data[key].sort(key=lambda event: event[1] if key == "effects" else event[0])
        round_data["nades"].sort(key=lambda entry: entry[2])
        for entry in round_data["effects"]:
            entry[-1] = whole(entry[-1], None)

    rounds = [round_data for round_data in rounds if len(round_data["frames"]) >= 2]
    if not rounds:
        raise ValueError("未读取到有效的玩家轨迹")
    return {
        "version": 3, "map": map_name, "patch": str(header.get("patch_version") or ""),
        "name": name, "tickRate": TICK_RATE, "sampleStep": SAMPLE_STEP, "players": players, "rounds": rounds,
    }


if __name__ == "__main__":
    arguments = argparse.ArgumentParser()
    arguments.add_argument("input", type=Path)
    arguments.add_argument("output", type=Path)
    arguments.add_argument("--name")
    arguments.add_argument("--any-map", action="store_true", help="解析非 Inferno 录像（仅供测试解析器）")
    args = arguments.parse_args()
    replay = parse(args.input, args.name or args.input.stem, args.any_map)
    with gzip.open(args.output, "wt", encoding="utf-8", compresslevel=3) as output:
        json.dump(replay, output, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    counts = {key: sum(len(round_data[key]) for round_data in replay["rounds"])
              for key in ("shots", "nades", "effects", "blinds", "actions")}
    print(f'{len(replay["rounds"])} rounds, {len(replay["players"])} players, {counts}', flush=True)
