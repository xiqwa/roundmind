"""Keep sampled projectile flight paths within the viewer's round timeline."""

from bisect import bisect_left, bisect_right
from collections import defaultdict
import math
import sys


PROJECTILE_KINDS = {
    "CSmokeGrenadeProjectile": "smoke",
    "CFlashbangProjectile": "flash",
    "CHEGrenadeProjectile": "he",
    "CMolotovProjectile": "fire",
    "CIncendiaryGrenadeProjectile": "fire",
    "CDecoyProjectile": "decoy",
}
FLIGHT_STEP = 4


def add_tracks(rounds, boundaries, samples, detonation_ticks):
    for round_data in rounds:
        round_data["tracks"] = []
    active = {}
    flights = []
    for tick, raw_type, entity, steamid, x, y, z in samples:
        kind = PROJECTILE_KINDS.get(raw_type)
        index = bisect_right(boundaries, tick) - 1
        if (not kind or index < 0 or tick > rounds[index]["end"]
                or not all(value is not None and math.isfinite(value) for value in (x, y, z))):
            continue
        key = (index, kind, entity, steamid)
        track = active.get(key)
        point = [int(tick), float(x), float(y), float(z)]
        if track is None or tick > track["last_tick"] + 1:
            stops = detonation_ticks.get((index, kind, entity), ())
            stop_index = bisect_left(stops, tick)
            cutoff = stops[stop_index] if stop_index < len(stops) else math.inf
            track = {"kind": kind, "round": index, "cutoff": cutoff,
                     "last_tick": tick, "endpoint": point, "points": [point]}
            active[key] = track
            flights.append(track)
        track["last_tick"] = tick
        if tick > track["cutoff"]:
            continue
        track["endpoint"] = point
        points = track["points"]
        if tick - points[-1][0] >= FLIGHT_STEP and point[1:] != points[-1][1:]:
            points.append(point)

    for track in flights:
        points = track["points"]
        endpoint = track["endpoint"]
        if endpoint[0] > points[-1][0]:
            points.append(endpoint)
        if len(points) > 1 and any(point[1:] != points[0][1:] for point in points[1:]):
            rounds[track["round"]]["tracks"].append([track["kind"], points])


def read_tracks(parser, rounds, boundaries, tables, landing_events):
    try:
        projectiles = parser.parse_grenades(grenades=False)
    except BaseException as error:
        if not isinstance(error, Exception) and type(error).__module__ != "pyo3_runtime":
            raise
        print(f"未能读取道具投掷采样：{error}", file=sys.stderr)
        return

    detonations = defaultdict(list)
    for source, kind in landing_events.items():
        # The fire area and the thrown bottle use different entities.
        if kind == "fire":
            continue
        for row in tables.get(source, ()):
            tick = row["tick"]
            entity = row.get("entityid")
            index = bisect_right(boundaries, tick) - 1
            if index >= 0 and tick <= rounds[index]["end"] and entity is not None and not row["is_warmup_period"]:
                detonations[(index, kind, entity)].append(tick)
    for ticks in detonations.values():
        ticks.sort()

    columns = ["tick", "grenade_type", "grenade_entity_id", "steamid", "x", "y", "z"]
    if not projectiles.empty and not set(columns).issubset(projectiles.columns):
        return
    samples = () if projectiles.empty else (
        projectiles[columns].sort_values("tick", kind="stable").itertuples(index=False, name=None)
    )
    add_tracks(rounds, boundaries, samples, detonations)
