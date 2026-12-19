"""Normalize CS2 round-based demos for statistics and future replay consumers."""
import math
from bisect import bisect_right
from collections import defaultdict
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import numpy as np
from demoparser2 import DemoParser

from .utility import UTILITY_EVENTS, UTILITY_WEAPONS, link_projectiles, read_projectiles

SCHEMA_VERSION = 4
COACH_EXTENSION_VERSION = 1
C4_EVENTS = ('bomb_pickup', 'bomb_dropped', 'bomb_planted', 'bomb_defused', 'bomb_exploded')
SIDES = {2: 'T', 3: 'CT'}
GUNS = set('ak47 aug awp bizon cz75a deagle elite famas fiveseven g3sg1 galilar glock '
           'hkp2000 m249 m4a1 m4a1_silencer mac10 mag7 mp5sd mp7 mp9 negev nova p250 '
           'p90 revolver sawedoff scar20 sg556 ssg08 tec9 ump45 usp_silencer xm1014'.split())
ALIASES = {'m4a1_silencer_off': 'm4a1_silencer', 'usp_silencer_off': 'usp_silencer'}

_EVENT_COLUMNS = {
    'round_start': ('tick', 'is_warmup_period'),
    'round_freeze_end': ('tick', 'total_rounds_played', 'is_warmup_period'),
    'round_end': ('tick', 'winner', 'reason', 'message', 'is_warmup_period'),
    'player_death': (
        'tick', 'is_warmup_period', 'weapon', 'headshot', 'hitgroup',
        'attacker_steamid', 'attacker_name', 'attacker_team_num', 'attacker_X', 'attacker_Y', 'attacker_Z',
        'user_steamid', 'user_name', 'user_team_num', 'user_X', 'user_Y', 'user_Z',
        'assister_steamid', 'assister_name', 'assister_team_num', 'assistedflash',
        'attacker_last_place_name', 'user_last_place_name', 'user_inventory', 'user_armor_value',
        'user_has_helmet', 'user_has_defuser', 'user_current_equip_value', 'attackerblind',
        'thrusmoke', 'noscope', 'penetrated',
    ),
    'player_hurt': (
        'tick', 'is_warmup_period', 'weapon', 'hitgroup', 'dmg_health', 'dmg_armor', 'health',
        'attacker_steamid', 'attacker_name', 'attacker_team_num', 'attacker_X', 'attacker_Y', 'attacker_Z',
        'user_steamid', 'user_name', 'user_team_num', 'user_X', 'user_Y', 'user_Z',
    ),
    'weapon_fire': (
        'tick', 'is_warmup_period', 'weapon',
        'user_steamid', 'user_name', 'user_team_num', 'user_X', 'user_Y', 'user_Z',
        'user_velocity_X', 'user_velocity_Y',
    ),
    'item_purchase': (
        'tick', 'is_warmup_period', 'steamid', 'user_team_num', 'item_name', 'name', 'cost', 'was_sold',
    ),
}
_UTILITY_COLUMNS = (
    'tick', 'is_warmup_period', 'entityid', 'x', 'y', 'z', 'blind_duration',
    'user_steamid', 'user_team_num', 'user_X', 'user_Y', 'user_Z',
    'attacker_steamid', 'attacker_team_num', 'attacker_X', 'attacker_Y', 'attacker_Z',
)
_C4_COLUMNS = (
    'tick', 'is_warmup_period', 'user_steamid', 'user_team_num', 'site', 'user_last_place_name', 'user_X', 'user_Y', 'user_Z',
)


def parser_version():
    try:
        return version('demoparser2')
    except PackageNotFoundError:
        return None


def weapon_id(value):
    weapon = value.removeprefix('weapon_') if isinstance(value, str) else ''
    return ALIASES.get(weapon, weapon) or 'unknown'


def player_id(value):
    # demoparser2 emits strings for events. Never recover an ID from a float.
    return value if isinstance(value, str) and value.isascii() and value.isdigit() and int(value) else None


def _number(value):
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else None


def _bool(value):
    return bool(value) if isinstance(value, bool) else None


def _place(value):
    return value.strip() if isinstance(value, str) and value.strip() else None


def _inventory(value):
    if isinstance(value, np.ndarray):
        value = value.tolist()
    if not isinstance(value, (list, tuple)):
        return None
    return [item for item in value if isinstance(item, str) and item]


def _bombsite(place):
    return 'A' if place == 'BombsiteA' else 'B' if place == 'BombsiteB' else None


def _position(row, prefix=None):
    keys = (f'{prefix}_X', f'{prefix}_Y', f'{prefix}_Z') if prefix else ('x', 'y', 'z')
    x = _number(row.get(keys[0]))
    if x is None:
        return None
    y = _number(row.get(keys[1]))
    if y is None:
        return None
    z = _number(row.get(keys[2]))
    return [x, y, z] if z is not None else None


def _position_xyz(x, y, z):
    fx = _number(x)
    if fx is None:
        return None
    fy = _number(y)
    if fy is None:
        return None
    fz = _number(z)
    return [fx, fy, fz] if fz is not None else None


def _extract_table(frame, wanted_columns, *, drop_warmup=True, sort_by_tick=False):
    """Convert only needed columns of a DataFrame into row dicts, filtering warmup in C."""
    if frame is None or frame.empty:
        return []
    if drop_warmup and 'is_warmup_period' in frame.columns:
        warmup = frame['is_warmup_period'].to_numpy(dtype=bool, na_value=False)
        if np.all(warmup):
            return []
        if np.any(warmup):
            frame = frame.loc[~warmup]
    if sort_by_tick and 'tick' in frame.columns and len(frame) > 1:
        ticks = frame['tick'].to_numpy(copy=False)
        if not bool(np.all(ticks[:-1] <= ticks[1:])):
            frame = frame.sort_values('tick', kind='stable')
    cols = [col for col in wanted_columns if col in frame.columns]
    if not cols:
        return []
    col_lists = [frame[col].tolist() for col in cols]
    col_names = tuple(cols)
    return [dict(zip(col_names, values)) for values in zip(*col_lists)]


def _utility_events(tables, shots, round_at):
    events = [
        {**shot, 'type': UTILITY_WEAPONS[shot['weapon']], 'action': 'throw',
         'source_event': 'weapon_fire', 'shot_id': shot['id'], 'entity_id': None}
        for shot in shots if shot['weapon'] in UTILITY_WEAPONS
    ]
    pid_cache = {}

    def fast_pid(val):
        if val in pid_cache:
            return pid_cache[val]
        res = player_id(val)
        if isinstance(val, (str, type(None))):
            pid_cache[val] = res
        return res

    for source, (kind, action) in UTILITY_EVENTS.items():
        for row in tables.get(source, ()):
            tick = row['tick']
            rnd = round_at(tick)
            if rnd is None or row.get('is_warmup_period'):
                continue
            prefix = 'attacker' if action == 'blind' else 'user'
            actor = fast_pid(row.get(f'{prefix}_steamid'))
            side = SIDES.get(row.get(f'{prefix}_team_num')) or rnd['players'].get(actor)
            entity = _number(row.get('entityid'))
            event = {'round': rnd['number'], 'tick': tick, 'actor_id': actor, 'side': side,
                     'type': kind, 'weapon': kind, 'action': action, 'source_event': source,
                     'entity_id': int(entity) if entity is not None else None,
                     'position': _position(row, prefix) if action == 'blind' else _position(row)}
            if action == 'blind':
                victim = fast_pid(row.get('user_steamid'))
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


def validate_demo_header(prefix: bytes) -> None:
    if not prefix:
        raise ValueError('Demo 文件为空，请选择有效的 CS2 .dem 文件')
    if len(prefix) < 16:
        raise ValueError('Demo 文件不完整或已截断，请选择有效的 CS2 .dem 文件')
    if prefix[:8] == b'HL2DEMO\0':
        raise ValueError('检测到旧版 CS:GO 录像（HL2DEMO），请选择 CS2 .dem 文件')
    if prefix[:8] != b'PBDEMS2\0':
        raise ValueError('请选择有效的 CS2 .dem 文件')


def parse_demo(path):
    path = Path(path)
    with path.open('rb') as stream:
        validate_demo_header(stream.read(16))
    parser = DemoParser(str(path))
    header = parser.parse_header()
    event_names = ['round_start', 'round_freeze_end', 'round_end', 'player_death', 'player_hurt',
                   'weapon_fire', 'item_purchase', *C4_EVENTS, *UTILITY_EVENTS]
    tables = {}
    for name, frame in parser.parse_events(
        event_names, player=['team_num', 'X', 'Y', 'Z', 'velocity_X', 'velocity_Y',
                             'last_place_name', 'inventory', 'armor_value',
                             'has_helmet', 'has_defuser', 'current_equip_value'],
        other=['is_warmup_period', 'total_rounds_played'],
    ):
        if name in _EVENT_COLUMNS:
            wanted = _EVENT_COLUMNS[name]
            sort_tick = name in ('round_end', 'player_death', 'player_hurt', 'weapon_fire', 'item_purchase')
        elif name in C4_EVENTS:
            wanted = _C4_COLUMNS
            sort_tick = False
        else:
            wanted = _UTILITY_COLUMNS
            sort_tick = False
        tables[name] = _extract_table(frame, wanted, drop_warmup=True, sort_by_tick=sort_tick)
        del frame

    starts = sorted(row['tick'] for row in tables.get('round_start', ()))
    freezes = sorted((row['tick'], row['total_rounds_played'])
                     for row in tables.get('round_freeze_end', ()))
    freeze_ticks = [tick for tick, _ in freezes]
    rounds = []
    previous_end = -1
    for row in tables.get('round_end', ()):
        end = row['tick']
        winner = row['winner'] if row['winner'] in SIDES.values() else SIDES.get(row['winner'])
        if winner is None:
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
                       'end_reason': row['reason'],
                       'end_message': row['message'] if isinstance(row.get('message'), str) else None,
                       'players': {}, 'opening_kill': None})
    if not rounds:
        raise ValueError('Demo 中没有同时记录冻结结束和胜负的回合')
    live_ticks = [r['live_tick'] for r in rounds]
    starts_by_tick = defaultdict(list)
    lives_by_tick = defaultdict(list)
    ends_by_tick = defaultdict(list)
    for r in rounds:
        if r['start_tick'] is not None:
            starts_by_tick[r['start_tick']].append(r)
        lives_by_tick[r['live_tick']].append(r)
        ends_by_tick[r['end_tick']].append(r)
    players = {}
    pid_cache = {}
    wid_cache = {}

    def fast_pid(val):
        if isinstance(val, str):
            res = pid_cache.get(val, False)
            if res is False:
                res = player_id(val)
                pid_cache[val] = res
            return res
        return None

    def fast_wid(val):
        if isinstance(val, str):
            res = wid_cache.get(val)
            if res is None:
                res = weapon_id(val)
                wid_cache[val] = res
            return res
        return 'unknown'

    def round_at(tick):
        index = bisect_right(live_ticks, tick) - 1
        return rounds[index] if index >= 0 and tick <= rounds[index]['end_tick'] else None

    def register(steamid, name, side, rnd):
        if steamid and side:
            players[steamid] = {'id': steamid, 'name': name if isinstance(name, str) and name else steamid}
            rnd['players'][steamid] = side

    remaining_hp = {}
    sample_ticks = sorted({*starts_by_tick, *lives_by_tick, *ends_by_tick})
    roster = parser.parse_ticks([
        'team_num', 'is_alive', 'health', 'balance', 'current_equip_value',
        'cash_spent_this_round', 'armor_value', 'has_helmet', 'has_defuser',
        'inventory', 'active_weapon_name', 'last_place_name',
    ], ticks=sample_ticks)
    economy = {str(r['number']): {} for r in rounds}
    start_snapshots = {}
    end_snapshots = {}
    for row in roster.to_dict('records'):
        # parse_ticks returns uint64, event rows return a decimal string.
        steamid = row.get('steamid')
        if isinstance(steamid, int):
            steamid = str(steamid)
        steamid = player_id(steamid)
        tick = row['tick']
        side = SIDES.get(row['team_num'])
        for rnd in starts_by_tick.get(tick, ()):
            if steamid and side:
                start_snapshots[rnd['number'], steamid] = (
                    _number(row.get('balance')), _number(row.get('current_equip_value')),
                )
        for rnd in lives_by_tick.get(tick, ()):
            register(steamid, row.get('name'), side, rnd)
            if steamid and _number(row.get('health')) is not None:
                remaining_hp[rnd['number'], steamid] = int(row['health'])
            if steamid and side:
                armor = _number(row.get('armor_value'))
                active_weapon = row.get('active_weapon_name')
                economy[str(rnd['number'])][steamid] = {
                    'balance': _number(row.get('balance')),
                    'equipment': _number(row.get('current_equip_value')),
                    'cash_spent': _number(row.get('cash_spent_this_round')),
                    'armor': int(armor) if armor is not None else None,
                    'has_helmet': _bool(row.get('has_helmet')),
                    'has_defuser': _bool(row.get('has_defuser')),
                    'freeze_inventory': _inventory(row.get('inventory')),
                    'active_weapon': active_weapon if isinstance(active_weapon, str) and active_weapon else None,
                    'freeze_place': _place(row.get('last_place_name')),
                }
        for rnd in ends_by_tick.get(tick, ()):
            if steamid:
                alive = _bool(row.get('is_alive'))
                end_armor = _number(row.get('armor_value'))
                end_snapshots[rnd['number'], steamid] = {
                    'end_alive': alive,
                    'end_balance': _number(row.get('balance')),
                    'end_armor': 0 if alive is False else int(end_armor) if alive and end_armor is not None else None,
                    'end_has_helmet': _bool(row.get('has_helmet')) if alive else (False if alive is False else None),
                    'end_has_defuser': _bool(row.get('has_defuser')) if alive else (False if alive is False else None),
                    'end_inventory': _inventory(row.get('inventory')) if alive else ([] if alive is False else None),
                }
    for r in rounds:
        number = r['number']
        for steamid, wallet in economy[str(number)].items():
            start_bal, start_eq = start_snapshots.get((number, steamid), (None, None))
            if start_bal is None and wallet['balance'] is not None and wallet['cash_spent'] is not None:
                start_bal = wallet['balance'] + wallet['cash_spent']
            wallet['start_balance'] = start_bal
            wallet['start_equipment'] = start_eq
            wallet.update(end_snapshots.get((number, steamid), {
                'end_alive': None, 'end_balance': None, 'end_armor': None,
                'end_has_helmet': None, 'end_has_defuser': None, 'end_inventory': None,
            }))

    events = {'kills': [], 'damage': [], 'shots': []}
    for source, destination in [('player_death', 'kills'), ('player_hurt', 'damage'), ('weapon_fire', 'shots')]:
        dest_list = events[destination]
        is_shots = destination == 'shots'
        is_kills = destination == 'kills'
        attacker_prefix = 'user' if is_shots else 'attacker'
        sid_key = f'{attacker_prefix}_steamid'
        name_key = f'{attacker_prefix}_name'
        team_key = f'{attacker_prefix}_team_num'
        x_key, y_key, z_key = f'{attacker_prefix}_X', f'{attacker_prefix}_Y', f'{attacker_prefix}_Z'
        for row in tables.get(source, ()):
            tick = row['tick']
            rnd = round_at(tick)
            if rnd is None:
                continue
            actor = fast_pid(row.get(sid_key))
            side = SIDES.get(row.get(team_key))
            register(actor, row.get(name_key), side, rnd)
            event = {'id': len(dest_list) + 1, 'round': rnd['number'], 'tick': tick,
                     'actor_id': actor, 'side': side, 'weapon': fast_wid(row.get('weapon')),
                     'position': _position_xyz(row.get(x_key), row.get(y_key), row.get(z_key))}
            if is_shots:
                vx = _number(row.get('user_velocity_X'))
                vy = _number(row.get('user_velocity_Y'))
                event['speed'] = math.hypot(vx, vy) if vx is not None and vy is not None else None
            else:
                victim = fast_pid(row.get('user_steamid'))
                victim_side = SIDES.get(row.get('user_team_num'))
                register(victim, row.get('user_name'), victim_side, rnd)
                hg = row.get('hitgroup')
                event.update(
                    victim_id=victim, victim_side=victim_side,
                    victim_position=_position_xyz(row.get('user_X'), row.get('user_Y'), row.get('user_Z')),
                    enemy=bool(side and victim_side and side != victim_side),
                    hitgroup=hg if isinstance(hg, str) else None,
                )
                if is_kills:
                    event['headshot'] = bool(row['headshot'])
                    victim_armor = _number(row.get('user_armor_value'))
                    penetrated = _number(row.get('penetrated'))
                    event.update(
                        attacker_place=_place(row.get('attacker_last_place_name')),
                        victim_place=_place(row.get('user_last_place_name')),
                        victim_inventory=_inventory(row.get('user_inventory')),
                        victim_armor=int(victim_armor) if victim_armor is not None else None,
                        victim_has_helmet=_bool(row.get('user_has_helmet')),
                        victim_has_defuser=_bool(row.get('user_has_defuser')),
                        victim_equip_value=_number(row.get('user_current_equip_value')),
                        attacker_blind=_bool(row.get('attackerblind')),
                        thrusmoke=_bool(row.get('thrusmoke')),
                        noscope=_bool(row.get('noscope')),
                        penetrated=int(penetrated) if penetrated is not None else None,
                    )
                    if 'assister_steamid' in row:
                        assister = fast_pid(row['assister_steamid'])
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
            dest_list.append(event)

    utility = _utility_events(tables, events['shots'], round_at)

    c4 = []
    site_by_entity = {}
    for event, row in sorted(((event, row) for event in C4_EVENTS for row in tables.get(event, [])),
                             key=lambda item: item[1]['tick']):
        rnd = round_at(row['tick'])
        if rnd is not None and not row.get('is_warmup_period'):
            site_entity = _number(row.get('site'))
            place = _place(row.get('user_last_place_name'))
            direct_site = _bombsite(place) if event in ('bomb_planted', 'bomb_defused') else None
            if direct_site and site_entity is not None:
                site_by_entity[site_entity] = direct_site
            c4.append({'id': len(c4) + 1, 'kind': 'c4', 'action': event, 'round': rnd['number'],
                       'tick': row['tick'], 'actor_id': player_id(row.get('user_steamid')),
                       'side': SIDES.get(row.get('user_team_num')), 'site_entity': site_entity,
                       'place': place, 'site': direct_site, 'position': _position(row, 'user')})
    for entry in c4:
        if entry['site'] is None and entry['action'] in ('bomb_planted', 'bomb_defused', 'bomb_exploded'):
            entry['site'] = site_by_entity.get(entry['site_entity'])
    purchases = []
    starts_at = [rnd['start_tick'] if rnd['start_tick'] is not None else rnd['live_tick'] for rnd in rounds]
    for row in tables.get('item_purchase', ()):
        index = bisect_right(starts_at, row['tick']) - 1
        if index < 0 or row['tick'] > rounds[index]['end_tick']:
            continue
        pid = row.get('steamid')
        sold = row.get('was_sold')
        purchases.append({'id': len(purchases) + 1, 'round': rounds[index]['number'], 'tick': row['tick'],
                          'actor_id': fast_pid(str(pid)) if isinstance(pid, (int, str)) and not isinstance(pid, bool) else None,
                          'side': SIDES.get(row.get('user_team_num')), 'item': row.get('item_name') or row.get('name'),
                          'cost': _number(row.get('cost')), 'was_sold': sold if isinstance(sold, bool) else None})
    del tables, roster, remaining_hp

    trajectories = read_projectiles(parser, round_at, rounds)
    link_projectiles(utility, trajectories['tracks'])

    return {'schema_version': SCHEMA_VERSION, 'coach_extension_version': COACH_EXTENSION_VERSION,
            'parser_version': parser_version(),
            'source': 'demo', 'map': header.get('map_name'),
            'header': header, 'players': list(players.values()), 'rounds': rounds,
            'utility': utility, 'trajectories': trajectories, 'c4': c4, 'purchases': purchases,
            'economy': economy, **events}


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

    def weapon_totals(stats, w_name):
        weapons = stats['weapons']
        entry = weapons.get(w_name)
        if entry is None:
            entry = {'kills': 0, 'hp': 0, 'shots': 0}
            weapons[w_name] = entry
        return entry

    guns = GUNS
    out_get = output.get
    sel_get = selected.get

    for event in match['kills']:
        rnd = sel_get(event['round'])
        if rnd is None or (weapon and event['weapon'] != weapon):
            continue
        actor = out_get(event['actor_id']) if not side or event['side'] == side else None
        victim = out_get(event['victim_id']) if not side or event['victim_side'] == side else None
        opening = rnd['opening_kill'] == event['id']
        if victim is not None:
            victim['deaths'] += 1
            if opening:
                victim['opening_deaths'] += 1
        if actor is not None and event['enemy']:
            actor['kills'] += 1
            if event['headshot']:
                actor['headshots'] += 1
            if opening:
                actor['opening_kills'] += 1
            weapon_totals(actor, event['weapon'])['kills'] += 1

    for event in match['damage']:
        if sel_get(event['round']) is None or (weapon and event['weapon'] != weapon):
            continue
        if not event['enemy'] or (side and event['side'] != side):
            continue
        actor = out_get(event['actor_id'])
        if actor is not None:
            hp = event['hp']
            actor['hp'] += hp
            weapon_totals(actor, event['weapon'])['hp'] += hp
            group = event['hitgroup'] or 'unknown'
            hitgroups = actor['hitgroups']
            hitgroups[group] = hitgroups.get(group, 0) + 1

    for event in match['shots']:
        if sel_get(event['round']) is None:
            continue
        w_name = event['weapon']
        if (weapon and w_name != weapon) or w_name not in guns or (side and event['side'] != side):
            continue
        actor = out_get(event['actor_id'])
        if actor is not None:
            actor['shots'] += 1
            weapon_totals(actor, w_name)['shots'] += 1
            spd = event['speed']
            if spd is not None:
                actor['speed_samples'] += 1
                actor['speed_sum'] += spd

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
