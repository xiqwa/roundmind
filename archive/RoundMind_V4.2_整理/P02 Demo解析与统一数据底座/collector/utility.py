"""Utility event definitions, projectile observations and observed totals."""
import logging
import math
from collections import defaultdict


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


def read_projectiles(parser, round_at):
    try:
        # The default also returns inventory entities for every tick.
        frame = parser.parse_grenades(grenades=False)
    except Exception:
        logging.getLogger(__name__).warning('Could not read projectile samples', exc_info=True)
        return {'status': 'unavailable', 'tracks': []}
    tracks = []
    active = {}
    if not frame.empty:
        columns = ['tick', 'grenade_type', 'grenade_entity_id', 'steamid', 'x', 'y', 'z']
        for tick, raw_type, entity, steamid, x, y, z in (
            frame[columns].sort_values('tick', kind='stable').itertuples(index=False, name=None)
        ):
            kind = PROJECTILE_TYPES.get(raw_type)
            rnd = round_at(tick)
            if not kind or rnd is None or not all(v is not None and math.isfinite(v) for v in (x, y, z)):
                continue
            actor = str(steamid) if steamid else None  # The column is uint64.
            key = (rnd['number'], kind, entity, actor)
            track = active.get(key)
            if track is None or tick > track['samples'][-1][0] + 1:
                track = {'id': len(tracks) + 1, 'round': rnd['number'], 'type': kind,
                         'entity_id': entity, 'actor_id': actor, 'side': rnd['players'].get(actor),
                         'samples': []}
                tracks.append(track)
                active[key] = track
            sample = (tick, x, y, z)
            if not track['samples'] or sample != track['samples'][-1]:
                track['samples'].append(sample)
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

    def selected(event):
        return ((player is None or event['actor_id'] == player)
                and (side is None or event['side'] == side)
                and (round_number is None or event['round'] == round_number))

    for event in match.get('utility', []):
        row = totals.get(event['type'])
        if row is None or not selected(event):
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
    for event in match['damage']:
        row = totals.get(UTILITY_WEAPONS.get(event['weapon']))
        if row is None or not selected(event):
            continue
        if event['enemy']:
            row['enemy_hp'] += event['hp']
        elif event['side'] and event['side'] == event['victim_side']:
            row['friendly_hp'] += event['hp']
    return list(totals.values())
