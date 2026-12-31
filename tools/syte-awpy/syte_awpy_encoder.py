#!/usr/bin/env python3
"""Feed a CS2 .dem to Syte-80M through awpy (RoundMind).

Pipeline:
  .dem --awpy--> per-tick player state --honest view--> Syte observations
  --Syte-80M--> predicted move / aim / buttons / buy / enemy belief

Honest view rules (from Frisson Labs' Syte write-up):
  * An enemy is visible only with a clear sightline from the focal player's
    eyes to the enemy head/chest (walls and smoke block). awpy's
    VisibilityChecker covers static map geometry; smoke/flash occlusion
    comes from RoundMind's POV engine and is applied on top.
  * A teammate holding sight on an enemy for 24 consecutive ticks gives a
    coarse radar position (no stance / aim / weapon).
  * After an enemy disappears, only the last seen position and its age are
    remembered, for up to 10 seconds.
  * Enemy health / armor are never exposed.
  * Footsteps give rough direction and distance only, no identity.

Status: encoder skeleton. Tensor shapes match the published Syte-80M
input contract (self_num 197, other_num 9x44, game_num 20, 251-tick
context). Exact per-feature normalization, place/weapon ID tables and
audio/utility track encoding still have to be aligned with the constants
in the model repo (syte_native.py) and validated by comparing predicted
actions against the pro player's actual actions on a held-out demo.
Do not trust model output until that validation passes.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

CONTEXT_TICKS = 251          # ~3.92 s at 64 Hz
RADAR_DELAY_TICKS = 24       # teammate sight needed for radar position
MEMORY_SECONDS = 10.0        # last-seen enemy memory
TICK_RATE = 64

SELF_NUM = 197
OTHER_PLAYERS = 9
OTHER_NUM = 44
GAME_NUM = 20


@dataclass
class PlayerTick:
    """One player's state at one tick, as extracted by awpy."""
    steamid: str
    team: int                # 2 = T, 3 = CT
    x: float
    y: float
    z: float
    yaw: float = 0.0
    pitch: float = 0.0
    health: int = 100
    armor: int = 0
    money: int = 0
    weapon: str = ""
    alive: bool = True
    ducking: bool = False


@dataclass
class EnemyMemory:
    """What the focal player may legitimately know about one enemy."""
    last_seen_tick: int = -10 ** 9
    last_pos: tuple = (0.0, 0.0, 0.0)
    radar_since_tick: int = -1   # first tick a teammate held sight
    visible_now: bool = False
    on_radar: bool = False


def eye_pos(p: PlayerTick) -> tuple:
    """Eye position above feet (standing 64u, crouched 46u)."""
    return (p.x, p.y, p.z + (46.0 if p.ducking else 64.0))


def head_chest_points(p: PlayerTick) -> list:
    return [(p.x, p.y, p.z + 64.0), (p.x, p.y, p.z + 46.0)]


class HonestView:
    """Tracks, per enemy, what the focal player can know at each tick.

    `is_visible(a, b)` is injected: awpy VisibilityChecker for map
    geometry, optionally wrapped with RoundMind smoke/flash occlusion.
    """

    def __init__(self, focal_steamid: str, is_visible):
        self.focal = focal_steamid
        self.is_visible = is_visible
        self.memory: dict[str, EnemyMemory] = {}
        self._teammate_sight_streak: dict[str, int] = {}

    def update(self, tick: int, players: list[PlayerTick]) -> dict:
        focal = next(p for p in players if p.steamid == self.focal)
        teammates = [p for p in players
                     if p.team == focal.team and p.steamid != self.focal
                     and p.alive]
        enemies = [p for p in players if p.team != focal.team]
        view = {}
        for enemy in enemies:
            mem = self.memory.setdefault(enemy.steamid, EnemyMemory())
            seen = bool(enemy.alive and focal.alive and any(
                self.is_visible(eye_pos(focal), pt)
                for pt in head_chest_points(enemy)))
            if seen:
                mem.last_seen_tick = tick
                mem.last_pos = (enemy.x, enemy.y, enemy.z)
            # Radar: any teammate holding sight for 24 consecutive ticks.
            teammate_sees = bool(enemy.alive and any(
                self.is_visible(eye_pos(tm), pt)
                for tm in teammates for pt in head_chest_points(enemy)))
            streak = (self._teammate_sight_streak.get(enemy.steamid, 0) + 1
                      if teammate_sees else 0)
            self._teammate_sight_streak[enemy.steamid] = streak
            mem.visible_now = seen
            mem.on_radar = streak >= RADAR_DELAY_TICKS
            if mem.on_radar:
                mem.last_seen_tick = tick
                mem.last_pos = (enemy.x, enemy.y, enemy.z)
            age = (tick - mem.last_seen_tick) / TICK_RATE
            known = seen or mem.on_radar or age <= MEMORY_SECONDS
            view[enemy.steamid] = {
                "visible": seen,
                "on_radar": mem.on_radar,
                "known": known,
                # Position is exposed only under the rules above; enemy
                # health/armor are never exposed.
                "pos": mem.last_pos if known else None,
                "age_seconds": age if known else None,
                "alive": enemy.alive,
            }
        return view


def load_demo_ticks(dem_path: str, every: int = 1):
    """Parse a .dem with awpy into {tick: [PlayerTick, ...]}.

    awpy API surface varies by version; this uses Demo.snapshots when
    available and falls back to the ticks table. Verify column names
    against the installed awpy version before relying on output.
    """
    from awpy import Demo  # imported lazily; awpy is an optional dep

    demo = Demo(dem_path)
    demo.parse()
    ticks = demo.ticks  # Polars DataFrame, one row per player per tick
    by_tick: dict[int, list[PlayerTick]] = {}
    for row in ticks.iter_rows(named=True):
        tick = int(row["tick"])
        if tick % every:
            continue
        by_tick.setdefault(tick, []).append(PlayerTick(
            steamid=str(row.get("steamid", "")),
            team=int(row.get("team_num", 0)),
            x=float(row.get("X", 0.0)), y=float(row.get("Y", 0.0)),
            z=float(row.get("Z", 0.0)),
            yaw=float(row.get("yaw", 0.0) or 0.0),
            pitch=float(row.get("pitch", 0.0) or 0.0),
            health=int(row.get("health", 0) or 0),
            armor=int(row.get("armor", 0) or 0),
            money=int(row.get("balance", 0) or 0),
            weapon=str(row.get("active_weapon_name", "") or ""),
            alive=bool(row.get("is_alive", True)),
            ducking=bool(row.get("is_ducking", False)),
        ))
    return by_tick


def visibility_checker(map_name: str):
    """awpy static-geometry sightline check: (a, b) -> bool."""
    from awpy import VisibilityChecker

    checker = VisibilityChecker(map_name)
    return lambda a, b: bool(checker.is_visible(a, b))


def build_context(by_tick: dict, focal_steamid: str, end_tick: int,
                  is_visible) -> dict:
    """Build the 251-tick honest-view context ending at `end_tick`.

    Returns per-tick focal state plus the honest enemy view. Turning
    this into Syte's exact numeric tensors (self_num/other_num/game_num
    normalization and ID tables) is the next step; see README.
    """
    view = HonestView(focal_steamid, is_visible)
    rows = []
    start = end_tick - CONTEXT_TICKS + 1
    for tick in range(start, end_tick + 1):
        players = by_tick.get(tick, [])
        if not players:
            rows.append({"tick": tick, "present": False})
            continue
        focal = next((p for p in players if p.steamid == focal_steamid),
                     None)
        rows.append({
            "tick": tick,
            "present": focal is not None,
            "focal": focal,
            "enemies": view.update(tick, players) if focal else {},
        })
    return {"focal": focal_steamid, "end_tick": end_tick, "rows": rows}


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("dem", help="path to .dem file")
    ap.add_argument("--map", required=True, help="e.g. de_inferno")
    ap.add_argument("--steamid", required=True, help="focal player")
    ap.add_argument("--tick", type=int, required=True, help="end tick")
    args = ap.parse_args()

    by_tick = load_demo_ticks(args.dem)
    ctx = build_context(by_tick, args.steamid, args.tick,
                        visibility_checker(args.map))
    last = ctx["rows"][-1]
    print(f"context rows: {len(ctx['rows'])}")
    print(f"enemies at tick {args.tick}: {last.get('enemies')}")
