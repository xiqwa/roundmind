"""Normalize CS2 round-based demos for statistics and future replay consumers."""
import math
from bisect import bisect_right
from importlib.metadata import PackageNotFoundError, version

from demoparser2 import DemoParser

from .utility import UTILITY_EVENTS, UTILITY_WEAPONS, link_projectiles, read_projectiles

SCHEMA_VERSION = 5
C4_EVENTS = ('bomb_pickup', 'bomb_dropped', 'bomb_planted', 'bomb_defused', 'bomb_exploded')
SIDES = {2: 'T', 3: 'CT'}
GUNS = set('ak47 aug awp bizon cz75a deagle elite famas fiveseven g3sg1 galilar glock '
           'hkp2000 m249 m4a1 m4a1_silencer mac10 mag7 mp5sd mp7 mp9 negev nova p250 '
           'p90 revolver sawedoff scar20 sg556 ssg08 tec9 ump45 usp_silencer xm1014'.split())
ALIASES = {'m4a1_silencer_off': 'm4a1_silencer', 'usp_silencer_off': 'usp_silencer'}


def parser_version():
    try:
        return version('demoparser2')
    except PackageNotFoundError:
        return None


def weapon_id(value):
    weapon = value.removeprefix('weapon_') if isinstance(value, str) else ''
    # Some recordings append a recording-only suffix (for example `mp9_vip`);
    # it is the same gun, so drop it before the alias lookup.
    weapon = weapon.lower().removesuffix('_vip')
    return ALIASES.get(weapon, weapon) or 'unknown'


def player_id(value):
    # demoparser2 emits strings for events. Never recover an ID from a float.
    return value if isinstance(value, str) and value.isascii() and value.isdigit() and int(value) else None


def _number(value):
    return float(value) if isinstance(value, (int, float)) and math.isfinite(value) else None


def _position(row, prefix=None):
    keys = [f'{prefix}_{axis}' for axis in 'XYZ'] if prefix else ['x', 'y', 'z']
    xyz = [_number(row.get(key)) for key in keys]
    return xyz if all(value is not None for value in xyz) else None


def _utility_events(tables, shots, round_at):
    events = [
        {**shot, 'type': UTILITY_WEAPONS[shot['weapon']], 'action': 'throw',
         'source_event': 'weapon_fire', 'shot_id': shot['id'], 'entity_id': None}
        for shot in shots if shot['weapon'] in UTILITY_WEAPONS
    ]
    for source, (kind, action) in UTILITY_EVENTS.items():
        for row in tables.get(source, []):
            tick = row['tick']
            rnd = round_at(tick)
            if rnd is None or row['is_warmup_period']:
                continue
            prefix = 'attacker' if action == 'blind' else 'user'
            actor = player_id(row.get(f'{prefix}_steamid'))
            side = SIDES.get(row.get(f'{prefix}_team_num')) or rnd['players'].get(actor)
            entity = _number(row.get('entityid'))
            event = {'round': rnd['number'], 'tick': tick, 'actor_id': actor, 'side': side,
                     'type': kind, 'weapon': kind, 'action': action, 'source_event': source,
                     'entity_id': int(entity) if entity is not None else None,
                     'position': _position(row, prefix) if action == 'blind' else _position(row)}
            if action == 'blind':
                victim = player_id(row.get('user_steamid'))
                victim_side = SIDES.get(row.get('user_team_num')) or rnd['players'].get(victim)
                relationship = 'unknown'
                if actor and actor == victim:
                    relationship = 'self'
                elif side and victim_side:
                    if side != victim_side:
                        relationship = 'enemy'
                    elif actor and victim:
                        relationship = 'team'
                event.update(victim_id=victim, victim_side=victim_side, victim_position=_position(row, 'user'),
                             relationship=relationship, blind_seconds=_number(row.get('blind_duration')))
            events.append(event)

    order = {'throw': 0, 'start': 1, 'detonate': 1, 'blind': 2, 'end': 3}
    events.sort(key=lambda event: (event['tick'], order[event['action']]))
    active_effects = {}
    for event_id, event in enumerate(events, 1):
        event['id'] = event_id
        if event['entity_id'] is None or not event['actor_id']:
            continue
        key = (event['round'], event['type'], event['entity_id'], event['actor_id'])
        if event['action'] == 'start':
            active_effects[key] = event
        elif event['action'] == 'end':
            start = active_effects.pop(key, None)
            if start is not None:
                start['duration_ticks'] = event['tick'] - start['tick']
                start['end_event_id'] = event_id
                event['start_event_id'] = start['id']
    return events


def parse_demo(path):
    with path.open('rb') as stream:
        prefix = stream.read(16)
        if len(prefix) < 16 or prefix[:8] != b'PBDEMS2\0':
            raise ValueError('请选择有效的 CS2 .dem 文件')
    parser = DemoParser(str(path))
    header = parser.parse_header()
    event_names = ['round_start', 'round_freeze_end', 'round_end', 'player_death', 'player_hurt',
                   'weapon_fire', 'item_purchase', 'player_footstep', *C4_EVENTS, *UTILITY_EVENTS]
    tables = {name: frame.to_dict('records') for name, frame in parser.parse_events(
        event_names, player=['team_num', 'X', 'Y', 'Z', 'velocity_X', 'velocity_Y', 'is_walking'],
        other=['is_warmup_period', 'total_rounds_played'])}
    starts = sorted(row['tick'] for row in tables.get('round_start', []) if not row['is_warmup_period'])
    freezes = sorted((row['tick'], row['total_rounds_played'])
                     for row in tables.get('round_freeze_end', []) if not row['is_warmup_period'])
    freeze_ticks = [tick for tick, _ in freezes]
    rounds = []
    previous_end = -1
    for row in sorted(tables.get('round_end', []), key=lambda r: r['tick']):
        end = row['tick']
        winner = row['winner'] if row['winner'] in SIDES.values() else SIDES.get(row['winner'])
        if row['is_warmup_period'] or winner is None:
            continue
        # SourceTV can increment both counters before round_end. Pair by recorded
        # boundaries and take the round number from the freeze-end snapshot.
        start_index = bisect_right(starts, end) - 1
        start = starts[start_index] if start_index >= 0 and starts[start_index] > previous_end else None
        freeze_index = bisect_right(freeze_ticks, end) - 1
        earliest = max(previous_end + 1, start if start is not None else 0)
        previous_end = end
        if freeze_index < 0 or freeze_ticks[freeze_index] < earliest:
            continue
        live, index = freezes[freeze_index]
        rounds.append({'number': len(rounds) + 1, 'game_round': index + 1, 'start_tick': start,
                       'live_tick': live, 'end_tick': end, 'winner_side': winner,
                       'end_reason': row['reason'], 'players': {}, 'opening_kill': None})
    if not rounds:
        raise ValueError('Demo 中没有同时记录冻结结束和胜负的回合')
    live_ticks = [r['live_tick'] for r in rounds]
    round_by_tick = {r['live_tick']: r for r in rounds}
    players = {}

    def round_at(tick):
        index = bisect_right(live_ticks, tick) - 1
        return rounds[index] if index >= 0 and tick <= rounds[index]['end_tick'] else None

    def register(steamid, name, side, rnd):
        if steamid and side:
            players[steamid] = {'id': steamid, 'name': name if isinstance(name, str) and name else steamid}
            rnd['players'][steamid] = side

    remaining_hp = {}
    roster = parser.parse_ticks(['team_num', 'health', 'balance', 'current_equip_value'], ticks=live_ticks)
    economy = {str(r['number']): {} for r in rounds}
    for row in roster.to_dict('records'):
        # parse_ticks returns uint64, event rows return a decimal string.
        steamid = row.get('steamid')
        if isinstance(steamid, int):
            steamid = str(steamid)
        steamid = player_id(steamid)
        rnd = round_by_tick[row['tick']]
        register(steamid, row.get('name'), SIDES.get(row['team_num']), rnd)
        if steamid and _number(row.get('health')) is not None:
            remaining_hp[rnd['number'], steamid] = int(row['health'])
        if steamid and SIDES.get(row['team_num']):
            economy[str(rnd['number'])][steamid] = {
                'balance': _number(row.get('balance')), 'equipment': _number(row.get('current_equip_value')),
            }

    events = {'kills': [], 'damage': [], 'shots': []}
    for source, destination in [('player_death', 'kills'), ('player_hurt', 'damage'), ('weapon_fire', 'shots')]:
        for row in sorted(tables.get(source, []), key=lambda r: r['tick']):
            tick = row['tick']
            rnd = round_at(tick)
            if rnd is None or row['is_warmup_period']:
                continue
            attacker_prefix = 'user' if destination == 'shots' else 'attacker'
            actor = player_id(row.get(f'{attacker_prefix}_steamid'))
            side = SIDES.get(row.get(f'{attacker_prefix}_team_num'))
            register(actor, row.get(f'{attacker_prefix}_name'), side, rnd)
            event = {'id': len(events[destination]) + 1, 'round': rnd['number'], 'tick': tick,
                     'actor_id': actor, 'side': side, 'weapon': weapon_id(row.get('weapon')),
                     'position': _position(row, attacker_prefix)}
            if destination == 'shots':
                x, y = (_number(row.get(f'user_velocity_{axis}')) for axis in 'XY')
                event['speed'] = math.hypot(x, y) if x is not None and y is not None else None
            else:
                victim = player_id(row.get('user_steamid'))
                victim_side = SIDES.get(row.get('user_team_num'))
                register(victim, row.get('user_name'), victim_side, rnd)
                event.update(victim_id=victim, victim_side=victim_side, victim_position=_position(row, 'user'),
                             enemy=bool(side and victim_side and side != victim_side),
                             hitgroup=row['hitgroup'] if isinstance(row.get('hitgroup'), str) else None)
                if destination == 'kills':
                    event['headshot'] = bool(row['headshot'])
                    if 'assister_steamid' in row:
                        assister = player_id(row['assister_steamid'])
                        assister_side = SIDES.get(row.get('assister_team_num')) or rnd['players'].get(assister)
                        register(assister, row.get('assister_name'), assister_side, rnd)
                        flash_assist = row.get('assistedflash')
                        event.update(assister_id=assister, assister_side=assister_side,
                                     flash_assist=flash_assist if isinstance(flash_assist, bool) else None)
                    if event['enemy'] and rnd['opening_kill'] is None:
                        rnd['opening_kill'] = event['id']
                else:
                    raw_hp = max(0, row['dmg_health'])
                    health_after = row['health']
                    health_key = (rnd['number'], victim)
                    before = remaining_hp.get(health_key) if victim else None
                    event['reported_hp'] = raw_hp
                    event['hp'] = min(raw_hp, before) if health_after == 0 and before is not None else raw_hp
                    if victim:
                        remaining_hp[health_key] = max(0, health_after)
                    event['armor'] = max(0, row['dmg_armor'])
            events[destination].append(event)
    utility = _utility_events(tables, events['shots'], round_at)
    trajectories = read_projectiles(parser, round_at)
    link_projectiles(utility, trajectories['tracks'])
    c4 = []
    for event, row in sorted(((event, row) for event in C4_EVENTS for row in tables.get(event, [])),
                             key=lambda item: item[1]['tick']):
        rnd = round_at(row['tick'])
        if rnd is not None and not row.get('is_warmup_period'):
            c4.append({'id': len(c4) + 1, 'kind': 'c4', 'action': event, 'round': rnd['number'],
                       'tick': row['tick'], 'actor_id': player_id(row.get('user_steamid')),
                       'side': SIDES.get(row.get('user_team_num')), 'site_entity': _number(row.get('site')),
                       'position': _position(row, 'user')})
    purchases = []
    starts_at = [rnd['start_tick'] if rnd['start_tick'] is not None else rnd['live_tick'] for rnd in rounds]
    for row in sorted(tables.get('item_purchase', []), key=lambda row: row['tick']):
        index = bisect_right(starts_at, row['tick']) - 1
        if index < 0 or row.get('is_warmup_period') or row['tick'] > rounds[index]['end_tick']:
            continue
        pid = row.get('steamid')
        sold = row.get('was_sold')
        purchases.append({'id': len(purchases) + 1, 'round': rounds[index]['number'], 'tick': row['tick'],
                          'actor_id': player_id(str(pid)) if isinstance(pid, (int, str)) else None,
                          'side': SIDES.get(row.get('user_team_num')), 'item': row.get('item_name') or row.get('name'),
                          'cost': _number(row.get('cost')), 'was_sold': sold if isinstance(sold, bool) else None})
    footsteps = []
    for row in sorted(tables.get('player_footstep', []), key=lambda row: row['tick']):
        rnd = round_at(row['tick'])
        actor = player_id(row.get('user_steamid'))
        side = SIDES.get(row.get('user_team_num'))
        if rnd is None or row.get('is_warmup_period') or not actor or not side:
            continue
        walking = row.get('user_is_walking')
        footsteps.append({'id': len(footsteps) + 1, 'kind': 'footstep', 'round': rnd['number'],
                          'tick': row['tick'], 'actor_id': actor, 'side': side,
                          'position': _position(row, 'user'),
                          'walking': walking if isinstance(walking, bool) else None})
    return {'schema_version': SCHEMA_VERSION, 'parser_version': parser_version(),
            'source': 'demo', 'map': header.get('map_name'),
            'flash_channel_available': 'player_blind' in tables,
            'header': header, 'players': list(players.values()), 'rounds': rounds,
            'utility': utility, 'trajectories': trajectories, 'c4': c4, 'purchases': purchases,
            'economy': economy, 'footsteps': footsteps, **events}


def summarize(match, player=None, weapon=None, side=None, round_number=None):
    rounds = [r for r in match['rounds'] if round_number is None or r['number'] == round_number]
    selected = {r['number']: r for r in rounds}
    output = {p['id']: {**p, 'rounds': 0, 'kills': 0, 'deaths': 0, 'hp': 0, 'headshots': 0,
                       'opening_kills': 0, 'opening_deaths': 0, 'weapons': {}, 'hitgroups': {},
                       'shots': 0, 'speed_samples': 0, 'speed_sum': 0.0}
              for p in match['players'] if not player or p['id'] == player}
    for rnd in rounds:
        for steamid, player_side in rnd['players'].items():
            if steamid in output and (not side or player_side == side):
                output[steamid]['rounds'] += 1

    def weapon_totals(stats, event):
        return stats['weapons'].setdefault(event['weapon'], {'kills': 0, 'hp': 0, 'shots': 0})

    for kind in ('kills', 'damage', 'shots'):
        for event in match[kind]:
            rnd = selected.get(event['round'])
            if rnd is None or (weapon and event['weapon'] != weapon):
                continue
            actor = output.get(event['actor_id']) if not side or event['side'] == side else None
            if kind == 'kills':
                victim = output.get(event['victim_id']) if not side or event['victim_side'] == side else None
                opening = rnd['opening_kill'] == event['id']
                if victim is not None:
                    victim['deaths'] += 1
                    victim['opening_deaths'] += int(opening)
                if actor is not None and event['enemy']:
                    actor['kills'] += 1
                    actor['headshots'] += int(event['headshot'])
                    actor['opening_kills'] += int(opening)
                    weapon_totals(actor, event)['kills'] += 1
            elif kind == 'damage' and actor is not None and event['enemy']:
                actor['hp'] += event['hp']
                weapon_totals(actor, event)['hp'] += event['hp']
                group = event['hitgroup'] or 'unknown'
                actor['hitgroups'][group] = actor['hitgroups'].get(group, 0) + 1
            elif kind == 'shots' and actor is not None and event['weapon'] in GUNS:
                actor['shots'] += 1
                weapon_totals(actor, event)['shots'] += 1
                if event['speed'] is not None:
                    actor['speed_samples'] += 1
                    actor['speed_sum'] += event['speed']
    result = []
    for stats in output.values():
        if not stats['rounds']:
            continue
        stats['kd'] = stats['kills'] / stats['deaths'] if stats['deaths'] else None
        stats['adr'] = stats['hp'] / stats['rounds']
        stats['hs_pct'] = 100 * stats['headshots'] / stats['kills'] if stats['kills'] else None
        speed = stats.pop('speed_sum')
        stats['avg_shot_speed'] = speed / stats['speed_samples'] if stats['speed_samples'] else None
        result.append(stats)
    return sorted(result, key=lambda p: (-p['kills'], p['name']))
