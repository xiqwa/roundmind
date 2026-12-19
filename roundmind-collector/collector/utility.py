"""Utility event definitions, projectile observations and observed totals."""
import logging
import math
from collections import defaultdict

import numpy as np


UTILITY_TYPES = ('smokegrenade', 'flashbang', 'fire', 'hegrenade', 'decoy')
UTILITY_WEAPONS = {name: name for name in UTILITY_TYPES if name != 'fire'}
UTILITY_WEAPONS.update(molotov='fire', incgrenade='fire', inferno='fire')
UTILITY_EVENTS = {
    'smokegrenade_detonate': ('smokegrenade', 'start'),
    'smokegrenade_expired': ('smokegrenade', 'end'),
    'flashbang_detonate': ('flashbang', 'detonate'),
    'player_blind': ('flashbang', 'blind'),
    'hegrenade_detonate': ('hegrenade', 'detonate'),
    'inferno_startburn': ('fire', 'start'),
    'inferno_expire': ('fire', 'end'),
    'inferno_extinguish': ('fire', 'end'),
    'decoy_started': ('decoy', 'start'),
    'decoy_detonate': ('decoy', 'end'),
}
PROJECTILE_TYPES = {
    'CSmokeGrenadeProjectile': 'smokegrenade',
    'CFlashbangProjectile': 'flashbang',
    'CMolotovProjectile': 'fire',
    'CIncendiaryGrenadeProjectile': 'fire',
    'CHEGrenadeProjectile': 'hegrenade',
    'CDecoyProjectile': 'decoy',
}


def _float_array(series):
    if series.dtype.kind in ('f', 'i', 'u'):
        return series.to_numpy(dtype=np.float64, copy=False)
    out = np.full(len(series), np.nan, dtype=np.float64)
    for idx, val in enumerate(series.tolist()):
        if isinstance(val, (int, float)):
            out[idx] = float(val)
    return out


def read_projectiles(parser, round_at, rounds=None):
    try:
        # The default also returns inventory entities for every tick.
        frame = parser.parse_grenades(grenades=False)
    except Exception:
        logging.getLogger(__name__).warning('Could not read projectile samples', exc_info=True)
        return {'status': 'unavailable', 'tracks': []}
    tracks = []
    active = {}
    if not frame.empty:
        type_mask = frame['grenade_type'].isin(PROJECTILE_TYPES).to_numpy(dtype=bool, na_value=False)
        x_np = _float_array(frame['x'])
        y_np = _float_array(frame['y'])
        z_np = _float_array(frame['z'])
        finite_mask = np.isfinite(x_np) & np.isfinite(y_np) & np.isfinite(z_np)
        tick_np = frame['tick'].to_numpy(dtype=np.int64, copy=False)

        if rounds:
            live_arr = np.array([r['live_tick'] for r in rounds], dtype=np.int64)
            end_arr = np.array([r['end_tick'] for r in rounds], dtype=np.int64)
            ridx_np = np.searchsorted(live_arr, tick_np, side='right') - 1
            in_round = (ridx_np >= 0) & (tick_np <= end_arr[np.maximum(ridx_np, 0)])
            mask = type_mask & finite_mask & in_round
        else:
            ridx_np = None
            mask = type_mask & finite_mask

        if np.any(mask):
            indices = np.flatnonzero(mask)
            sub_ticks = tick_np[indices]
            if len(sub_ticks) > 1 and not bool(np.all(sub_ticks[:-1] <= sub_ticks[1:])):
                order = np.argsort(sub_ticks, kind='stable')
                indices = indices[order]
                sub_ticks = sub_ticks[order]

            sub_entities = frame['grenade_entity_id'].to_numpy(dtype=np.int64, copy=False)[indices]
            sub_x = x_np[indices]
            sub_y = y_np[indices]
            sub_z = z_np[indices]
            sub_ridx = ridx_np[indices] if ridx_np is not None else None
            types_col = frame['grenade_type'].iloc[indices]
            sids_col = frame['steamid'].iloc[indices]
            del frame, x_np, y_np, z_np, tick_np, type_mask, finite_mask, mask

            # Stream in chunks of 4096 rows to keep peak Python list memory tiny
            actor_cache = {0: None, None: None}
            projectiles_get = PROJECTILE_TYPES.get
            total_n = len(sub_ticks)
            chunk_size = 4096
            for start in range(0, total_n, chunk_size):
                stop = min(total_n, start + chunk_size)
                ticks_list = sub_ticks[start:stop].tolist()
                types_list = types_col.iloc[start:stop].tolist()
                entities_list = sub_entities[start:stop].tolist()
                steamids_list = sids_col.iloc[start:stop].tolist()
                xs_list = sub_x[start:stop].tolist()
                ys_list = sub_y[start:stop].tolist()
                zs_list = sub_z[start:stop].tolist()
                ridx_list = sub_ridx[start:stop].tolist() if sub_ridx is not None else None

                for i, tick in enumerate(ticks_list):
                    kind = projectiles_get(types_list[i])
                    if not kind:
                        continue
                    rnd = rounds[ridx_list[i]] if ridx_list is not None else round_at(tick)
                    if rnd is None:
                        continue
                    sid = steamids_list[i]
                    if sid in actor_cache:
                        actor = actor_cache[sid]
                    else:
                        actor = str(sid) if sid else None
                        actor_cache[sid] = actor
                    entity = entities_list[i]
                    key = (rnd['number'], kind, entity, actor)
                    track = active.get(key)
                    samples = track['samples'] if track is not None else None
                    if samples is None or tick > samples[-1][0] + 1:
                        samples = []
                        track = {'id': len(tracks) + 1, 'round': rnd['number'], 'type': kind,
                                 'entity_id': entity, 'actor_id': actor, 'side': rnd['players'].get(actor),
                                 'samples': samples}
                        tracks.append(track)
                        active[key] = track
                    sample = (tick, xs_list[i], ys_list[i], zs_list[i])
                    if not samples or sample != samples[-1]:
                        samples.append(sample)
    return {'status': 'parsed', 'tracks': tracks}


def link_projectiles(events, tracks):
    """Link entity evidence directly and label inferred launch matches."""
    by_entity = defaultdict(list)
    launches = defaultdict(list)
    launch_candidates = defaultdict(list)
    track_candidates = defaultdict(list)

    def group(item):
        return (item['round'], item['type'], item['actor_id'])

    for track in tracks:
        if track['actor_id']:
            by_entity[(*group(track), track['entity_id'])].append(track)
    for event in events:
        if not event['actor_id']:
            continue
        if event['action'] == 'throw':
            launches[group(event)].append(event)
        elif event['type'] != 'fire' and event['entity_id'] is not None:
            candidates = [
                track for track in by_entity[(*group(event), event['entity_id'])]
                if track['samples'][0][0] <= event['tick'] <= track['samples'][-1][0] + 1
            ]
            if len(candidates) == 1:
                event.update(projectile_id=candidates[0]['id'], projectile_link='entity')

    for track in tracks:
        if not track['actor_id']:
            continue
        for launch in launches[group(track)]:
            # weapon_fire precedes the first projectile sample. Keep ambiguous
            # matches unlinked, including when the same slot is reused.
            if 0 <= track['samples'][0][0] - launch['tick'] <= 16:
                launch_candidates[launch['id']].append(track)
                track_candidates[track['id']].append(launch)
    for launch_list in launches.values():
        for launch in launch_list:
            candidates = launch_candidates[launch['id']]
            if len(candidates) == 1 and len(track_candidates[candidates[0]['id']]) == 1:
                launch.update(projectile_id=candidates[0]['id'], projectile_link='launch_window')


def summarize_utility(match, player=None, side=None, round_number=None, utility_type=None):
    totals = {kind: dict(type=kind, throws=0, effects=0, enemy_hp=0, friendly_hp=0,
                         enemy_blinds=0, team_blinds=0, self_blinds=0, enemy_blind_seconds=0.0,
                         enemy_blind_duration_samples=0)
              for kind in UTILITY_TYPES if utility_type is None or utility_type == kind}

    for event in match.get('utility', []):
        row = totals.get(event['type'])
        if row is None:
            continue
        if ((player is not None and event['actor_id'] != player)
                or (side is not None and event['side'] != side)
                or (round_number is not None and event['round'] != round_number)):
            continue
        action = event['action']
        if action == 'throw':
            row['throws'] += 1
        elif action in ('start', 'detonate'):
            row['effects'] += 1
        elif action == 'blind':
            relationship = event['relationship']
            if relationship in ('enemy', 'team', 'self'):
                row[f'{relationship}_blinds'] += 1
            if relationship == 'enemy' and event['blind_seconds'] is not None:
                row['enemy_blind_seconds'] += event['blind_seconds']
                row['enemy_blind_duration_samples'] += 1
    weapons_get = UTILITY_WEAPONS.get
    for event in match['damage']:
        row = totals.get(weapons_get(event['weapon']))
        if row is None:
            continue
        if ((player is not None and event['actor_id'] != player)
                or (side is not None and event['side'] != side)
                or (round_number is not None and event['round'] != round_number)):
            continue
        if event['enemy']:
            row['enemy_hp'] += event['hp']
        elif event['side'] and event['side'] == event['victim_side']:
            row['friendly_hp'] += event['hp']
    return list(totals.values())
