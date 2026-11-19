"""Convert a CS2 Inferno demo to the viewer's sampled replay format."""

import argparse
from bisect import bisect_right
import gzip
from itertools import groupby
import json
import math
import os
from pathlib import Path

from projectiles import read_tracks


FIELDS = ["team_num", "is_alive", "X", "Y", "Z", "yaw", "pitch", "health", "duck_amount"]
HUD_FIELDS = ["active_weapon_name", "active_weapon_ammo", "balance", "armor_value",
              "kills_total", "deaths_total", "assists_total"]
POV_FIELDS = ["is_scoped", "zoom_lvl", "is_airborne", "is_in_reload"]
LANDING_EVENTS = {
    "smokegrenade_detonate": "smoke",
    "flashbang_detonate": "flash",
    "hegrenade_detonate": "he",
    "inferno_startburn": "fire",
    "decoy_started": "decoy",
}
ACTION_EVENTS = {"weapon_fire": "fire", "weapon_reload": "reload", "player_footstep": "step"}
FIREARMS = frozenset(
    "ak47 aug awp bizon cz75a deagle elite famas fiveseven g3sg1 galilar glock hkp2000 m249 "
    "m4a1 m4a1_silencer m4a1_silencer_off mac10 mag7 mp5sd mp7 mp9 negev nova p250 p90 "
    "revolver sawedoff scar20 sg556 ssg08 tec9 ump45 usp_silencer usp_silencer_off xm1014".split()
)
EVENTS = ["round_start", "round_freeze_end", "round_end", "player_death", "bomb_planted",
          "weapon_zoom", *ACTION_EVENTS, *LANDING_EVENTS]
TICK_RATE = 64
SAMPLE_STEP = 4


def make_rounds(tables):
    starts = sorted(
        (int(row["tick"]), int(row["round"]))
        for row in tables["round_start"]
        if not row["is_warmup_period"] and float(row["round"]) >= 1
    )
    ends = sorted(
        (int(row["tick"]), row["winner"]) for row in tables["round_end"]
        if not row["is_warmup_period"] and row["winner"] in ("T", "CT")
    )
    end_ticks = [tick for tick, _ in ends]
    rounds = []
    for index, (start, number) in enumerate(starts):
        next_start = starts[index + 1][0] if index + 1 < len(starts) else float("inf")
        # SourceTV can advance its round counter before it emits round_end.
        end_index = bisect_right(end_ticks, start)
        if end_index == len(ends) or end_ticks[end_index] > next_start:
            continue
        end, winner = ends[end_index]
        freeze = next((
            int(row["tick"]) for row in tables["round_freeze_end"]
            if start <= row["tick"] < end and not row["is_warmup_period"]
        ), start)
        rounds.append({
            "number": number, "start": start, "live": freeze, "end": end,
            "winner": winner, "frames": [], "kills": [], "landings": [], "stats": [], "actions": [],
        })
    return rounds


def add_landings(rounds, boundaries, tables):
    for source, kind in LANDING_EVENTS.items():
        for row in tables.get(source, ()):
            tick = int(row["tick"])
            index = bisect_right(boundaries, tick) - 1
            if index < 0 or tick > rounds[index]["end"] or row["is_warmup_period"]:
                continue
            position = coordinates(row, "xyz")
            if position is not None:
                rounds[index]["landings"].append({"tick": tick, "kind": kind, "position": position})

    for round_data in rounds:
        round_data["landings"].sort(key=lambda event: event["tick"])


def nonnegative_int(value):
    return int(value) if isinstance(value, (int, float)) and math.isfinite(value) and value >= 0 else None


def coordinates(row, keys):
    values = [row.get(key) for key in keys]
    return values if all(isinstance(value, (int, float)) and math.isfinite(value) for value in values) else None


def action_ticks(rounds, boundaries, tables):
    actions = {}
    for event, kind in ACTION_EVENTS.items():
        for row in tables.get(event, ()):
            tick = int(row["tick"])
            index = bisect_right(boundaries, tick) - 1
            if index < 0 or tick > rounds[index]["end"] or row["is_warmup_period"]:
                continue
            weapon = row.get("weapon")
            if isinstance(weapon, str):
                weapon = weapon.removeprefix("weapon_")
            if kind == "fire" and weapon not in FIREARMS:
                continue
            player = row.get("user_steamid")
            if not player:
                continue
            position = coordinates(row, ("user_X", "user_Y", "user_Z"))
            actions.setdefault(tick, []).append((index, player, kind, weapon, position))
    return actions


def parse(input_path, name):
    if os.name == "nt":
        # Polars' Windows probe rejects the installed runtime's SSE3 feature name.
        os.environ.setdefault("POLARS_SKIP_CPU_CHECK", "1")
    from demoparser2 import DemoParser

    parser = DemoParser(str(input_path))
    header = parser.parse_header()
    if header.get("map_name") != "de_inferno":
        raise ValueError(f'当前查看器只支持 Inferno，此录像地图为 {header.get("map_name") or "未知"}')
    tables = {
        event: frame.to_dict("records")
        for event, frame in parser.parse_events(EVENTS, player=["X", "Y", "Z"], other=["is_warmup_period"])
    }
    rounds = make_rounds(tables)
    if not rounds:
        raise ValueError("录像里没有可回放的完整回合")
    boundaries = [round_data["start"] for round_data in rounds]
    add_landings(rounds, boundaries, tables)
    actions = action_ticks(rounds, boundaries, tables)
    ticks = set(actions)
    for row in tables.get("bomb_planted", ()):
        tick = int(row["tick"])
        index = bisect_right(boundaries, tick) - 1
        if index >= 0 and tick <= rounds[index]["end"] and not row["is_warmup_period"]:
            rounds[index]["plant"] = tick
    for row in tables["player_death"]:
        tick = int(row["tick"])
        index = bisect_right(boundaries, tick) - 1
        if index < 0 or tick > rounds[index]["end"] or row["is_warmup_period"]:
            continue
        rounds[index]["kills"].append([tick, str(row["attacker_steamid"]), str(row["user_steamid"]), str(row["weapon"])])
        ticks.add(tick)
        if tick < rounds[index]["end"]:
            ticks.add(tick + 1)
    for event in ("weapon_zoom", "weapon_fire"):
        for row in tables.get(event, ()):
            tick = int(row["tick"])
            index = bisect_right(boundaries, tick) - 1
            if index >= 0 and tick <= rounds[index]["end"] and not row["is_warmup_period"]:
                ticks.update((tick, min(tick + 1, rounds[index]["end"])))
    for round_data in rounds:
        ticks.update(range(round_data["start"], round_data["end"] + 1, SAMPLE_STEP))
        ticks.update((round_data["live"], round_data["end"]))
        round_data["kills"].sort(key=lambda event: event[0])

    data = parser.parse_ticks(FIELDS + HUD_FIELDS + POV_FIELDS, ticks=sorted(ticks)).sort_values("tick", kind="stable")
    columns = ["tick", "steamid", "name", *FIELDS, *HUD_FIELDS, *POV_FIELDS]
    data = data.reindex(columns=columns)
    players = []
    slots = {}
    last_stats = {}
    active_reloads = {}
    reload_intervals = {}
    index = 0
    for tick, rows in groupby(data.itertuples(index=False, name=None), key=lambda row: row[0]):
        while index + 1 < len(rounds) and tick >= rounds[index + 1]["start"]:
            index += 1
            last_stats.clear()
            active_reloads.clear()
        if tick < rounds[index]["start"] or tick > rounds[index]["end"]:
            continue
        frame = {}
        for row in rows:
            (_, steamid, player_name, team, alive, x, y, z, yaw, pitch, hp, duck,
             weapon, ammo, balance, armor, kills, deaths, assists, scoped, zoom, airborne, reloading) = row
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
            zoom_level = (nonnegative_int(zoom) or 1) if active and scoped is True else 0
            frame[slot] = [
                slot, int(team), int(hp) if active else 0, *pose, crouch,
                weapon if active and isinstance(weapon, str) else "",
                nonnegative_int(ammo) if active else None, nonnegative_int(balance),
                min(zoom_level, 2), nonnegative_int(armor), active and airborne is True,
            ]
            stats = tuple(nonnegative_int(value) for value in (kills, deaths, assists))
            if stats != last_stats.get(slot):
                rounds[index]["stats"].append([int(tick), slot, *stats])
                last_stats[slot] = stats
            pending = active_reloads.get(slot)
            if pending and (not active or reloading is False or pending[1] != weapon):
                reload_intervals.setdefault((index, slot), []).append((*pending, int(tick)))
                active_reloads.pop(slot)
            if active and reloading is True and slot not in active_reloads:
                active_reloads[slot] = (int(tick), weapon)
        if frame:
            rounds[index]["frames"].append([int(tick), list(frame.values())])

    sampled_weapons = {
        tick: {row[0]: row[9] for row in rows}
        for round_data in rounds for tick, rows in round_data["frames"] if tick in actions
    }
    for tick, events in sorted(actions.items()):
        weapons = sampled_weapons.get(tick, {})
        for index, player, kind, weapon, position in events:
            slot = slots.get(player)
            if slot is not None:
                held_weapon = weapons.get(slot)
                action = [tick, slot, kind, weapon, position, held_weapon]
                if kind == "reload":
                    interval = next((end for start, name, end in reload_intervals.get((index, slot), ())
                                     if -SAMPLE_STEP <= start - tick <= SAMPLE_STEP and name == held_weapon), None)
                    action.append(interval)
                rounds[index]["actions"].append(action)

    rounds = [round_data for round_data in rounds if len(round_data["frames"]) >= 2]
    if not rounds:
        raise ValueError("未读取到有效的玩家轨迹")
    del data, sampled_weapons
    read_tracks(parser, rounds, [round_data["start"] for round_data in rounds], tables, LANDING_EVENTS)
    return {
        "version": 2, "map": "de_inferno", "patch": str(header.get("patch_version") or ""),
        "name": name, "tickRate": TICK_RATE, "sampleStep": SAMPLE_STEP, "players": players, "rounds": rounds,
    }


if __name__ == "__main__":
    arguments = argparse.ArgumentParser()
    arguments.add_argument("input", type=Path)
    arguments.add_argument("output", type=Path)
    arguments.add_argument("--name")
    args = arguments.parse_args()
    replay = parse(args.input, args.name or args.input.stem)
    with gzip.open(args.output, "wt", encoding="utf-8", compresslevel=3) as output:
        json.dump(replay, output, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    print(f'{len(replay["rounds"])} rounds, {len(replay["players"])} players', flush=True)
