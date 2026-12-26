"""M1 trade-quality facts: who could have traded, who tried, who actually did.

This module does NOT assign intent labels such as "bait" or "stat padding".  It
records observable facts around each enemy kill:
  * which living teammates were within the trade radius at the victim's death tick;
  * which teammates damaged the enemy killer inside the trade window;
  * whether (and by whom) the killer was actually avenged.

`unknown` is preserved when the replay frame is missing.  The original M1
`coordinated_trade` / `late_or_bait_trade` labels remain heuristic summaries;
the facts here are the material for replacing them with human-reviewed labels.
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict

from .combat import TRADE_SECONDS
from .m1_micro import COORDINATED_TRADE_DIST, COORDINATED_TRADE_SEC, _facing_error_deg
from .replay import TICK_RATE, read_frames

TRADE_QUALITY_VERSION = 'trade-quality-v1'


def _player_state(states, pid):
    if states is None or pid is None:
        return None
    return next((st for st in states if st[0] == pid), None)


def _state_hp(st) -> float | None:
    if st is None or len(st) < 9 or st[8] is None:
        return None
    return st[8]


def _state_weapon(st) -> str | None:
    if st is None or len(st) < 10:
        return None
    return st[9]


def trade_quality_report(match, archive=None, *, player=None, side=None, round_number=None) -> dict:
    """Return observable trade-quality facts for enemy kills in scope.

    Scope:
      * round_number: exactly that round.
      * side: the side of the victim (the side that would need to trade).
      * player: keep only events involving the player (victim/killer/avenger,
        an in-range teammate, or a teammate who damaged the killer).
    """
    names = {p['id']: p.get('name', p['id']) for p in match.get('players', [])}
    rounds = [r for r in match.get('rounds', [])
              if round_number is None or r['number'] == round_number]
    round_numbers = {r['number'] for r in rounds}
    enemy_kills = [k for k in match.get('kills', [])
                   if k.get('enemy') and k.get('round') in round_numbers]
    kills_by_round = defaultdict(list)
    for k in sorted(enemy_kills, key=lambda x: (x['tick'], x['id'])):
        kills_by_round[k['round']].append(k)

    wanted = {rnum: {k['tick'] for k in ks} for rnum, ks in kills_by_round.items() if ks}
    frames = read_frames(archive, wanted) if archive is not None and wanted else {}

    damage_by_round = defaultdict(list)
    for d in match.get('damage', []):
        if d.get('enemy') and d.get('actor_id') and d.get('victim_id'):
            damage_by_round[d['round']].append(d)

    events = []
    for rnd in rounds:
        rnum = rnd['number']
        ks = kills_by_round[rnum]
        r_frames = frames.get(rnum, {})
        r_damage = damage_by_round[rnum]
        for idx, k in enumerate(ks):
            tick = k['tick']
            killer, victim = k.get('actor_id'), k.get('victim_id')
            killer_side, victim_side = k.get('side'), k.get('victim_side')
            if side is not None and victim_side != side:
                continue
            window_end = tick + TRADE_SECONDS * TICK_RATE
            st = r_frames.get(tick)

            in_range = []
            in_range_ids = set()
            if st is not None and k.get('victim_position'):
                for s in st:
                    if (s[0] == victim or s[1] != victim_side or not s[2]
                            or None in s[3:6]):
                        continue
                    distance = math.dist(k['victim_position'], s[3:6])
                    if distance <= COORDINATED_TRADE_DIST:
                        in_range_ids.add(s[0])
                        in_range.append({
                            'player_id': s[0], 'name': names.get(s[0], s[0]),
                            'distance': round(distance, 1),
                            'hp': _state_hp(s),
                            'facing_error_deg': round(_facing_error_deg(s, k.get('position')), 1)
                            if _facing_error_deg(s, k.get('position')) is not None else None,
                        })
                in_range.sort(key=lambda x: (x['distance'], x['name']))

            # First enemy kill that kills the enemy killer within the trade window.
            trade = None
            for x in ks[idx + 1:]:
                if x['tick'] > window_end:
                    break
                if (x.get('victim_id') == killer and x.get('side') == victim_side
                        and x.get('actor_id') not in (None, victim)):
                    trade = x
                    break

            # Teammate damage on the enemy killer inside the window (attempts).
            damage_by_actor = {}
            for d in r_damage:
                if (d.get('victim_id') == killer and d.get('actor_id') not in (None, victim)
                        and d.get('side') == victim_side and tick < d['tick'] <= window_end):
                    row = damage_by_actor.setdefault(d['actor_id'], {
                        'player_id': d['actor_id'], 'name': names.get(d['actor_id'], d['actor_id']),
                        'damage': 0.0, 'hits': 0, 'first_tick': d['tick'], 'last_tick': d['tick'],
                        'in_range_at_death': (d['actor_id'] in in_range_ids) if st is not None else None,
                    })
                    row['damage'] += d.get('hp') or 0
                    row['hits'] += 1
                    row['first_tick'] = min(row['first_tick'], d['tick'])
                    row['last_tick'] = max(row['last_tick'], d['tick'])
            for row in damage_by_actor.values():
                row['damage'] = round(row['damage'], 1)
                row['first_delay_sec'] = round((row['first_tick'] - tick) / TICK_RATE, 2)
            damage_rows = sorted(damage_by_actor.values(), key=lambda r: (r['first_tick'], r['player_id']))

            avenged_by = None
            if trade is not None:
                avenger = trade.get('actor_id')
                avs = _player_state(st, avenger)
                av_distance = None
                av_facing = None
                if avs is not None and avs[2] and None not in avs[3:6] and k.get('victim_position'):
                    av_distance = round(math.dist(k['victim_position'], avs[3:6]), 1)
                    av_facing = round(_facing_error_deg(avs, k.get('position')), 1) if _facing_error_deg(avs, k.get('position')) is not None else None
                avenged_by = {
                    'player_id': avenger,
                    'name': names.get(avenger, avenger),
                    'kill_id': trade.get('id'),
                    'tick': trade['tick'],
                    'delay_sec': round((trade['tick'] - tick) / TICK_RATE, 2),
                    'in_range_at_death': (avenger in in_range_ids) if st is not None else None,
                    'alive_at_death': bool(avs[2]) if avs is not None else None,
                    'distance_at_death': av_distance,
                    'facing_error_deg': av_facing,
                    'hp_at_death': _state_hp(avs),
                    'weapon_at_death': _state_weapon(avs),
                }

            if st is None:
                opportunity = 'unknown'
            elif in_range:
                opportunity = 'in_range'
            else:
                opportunity = 'none'

            if trade is not None:
                response = 'traded'
            elif damage_rows:
                response = 'damage_no_kill'
            elif st is None:
                response = 'unknown'
            elif in_range:
                response = 'no_damage_in_range'
            else:
                response = 'no_teammate_in_range'

            ev = {
                'round': rnum, 'tick': tick, 'kill_id': k.get('id'),
                'map': match.get('map'),
                'killer_id': killer, 'killer_name': names.get(killer, killer),
                'victim_id': victim, 'victim_name': names.get(victim, victim),
                'victim_side': victim_side, 'killer_side': killer_side,
                'weapon': k.get('weapon'), 'opening': k.get('id') == rnd.get('opening_kill'),
                'frame_available': st is not None,
                'opportunity': opportunity,
                'in_range_teammates': in_range,
                'damage_to_killer': damage_rows,
                'avenged_by': avenged_by,
                'response': response,
                'window_end_tick': window_end,
            }
            if player is not None:
                involved = (player in (victim, killer, (avenged_by or {}).get('player_id'))
                            or player in in_range_ids
                            or player in damage_by_actor)
                if not involved:
                    continue
            events.append(ev)

    # Per-player descriptive counts, derived from the same events after scope filters.
    by_player = defaultdict(Counter)
    for ev in events:
        victim = ev['victim_id']
        av = ev.get('avenged_by') or {}
        for mate in ev['in_range_teammates']:
            pid = mate['player_id']
            by_player[pid]['in_range_teammate_deaths'] += 1
            if av.get('player_id') == pid:
                by_player[pid]['trade_kills_from_range'] += 1
            elif any(d['player_id'] == pid for d in ev['damage_to_killer']):
                by_player[pid]['damage_no_kill'] += 1
            else:
                by_player[pid]['no_action_in_range'] += 1
        for d in ev['damage_to_killer']:
            pid = d['player_id']
            if pid != av.get('player_id'):
                by_player[pid]['damage_attempts_without_kill'] += 1
        if av.get('player_id') is not None:
            by_player[av['player_id']]['trade_kills'] += 1
            if av.get('in_range_at_death') is False:
                by_player[av['player_id']]['trade_kills_outside_radius'] += 1
        by_player[victim]['deaths_avenged'] += int(av.get('player_id') is not None)
        by_player[victim]['deaths'] += 1

    by_player_out = {}
    for pid, row in by_player.items():
        if player is not None and pid != player:
            continue
        by_player_out[pid] = {'name': names.get(pid, pid), **dict(row)}

    counts = Counter(ev['response'] for ev in events)
    trade_kill_ids = {(e['round'], e['avenged_by']['kill_id']) for e in events if e.get('avenged_by')}
    summary = {
        'enemy_kills': len(events),
        'frame_available': sum(1 for e in events if e['frame_available']),
        'unknown_opportunity': sum(1 for e in events if e['opportunity'] == 'unknown'),
        'in_range_deaths': sum(1 for e in events if e['opportunity'] == 'in_range'),
        'traded_deaths': sum(1 for e in events if e['response'] == 'traded'),
        'unique_trade_kills': len(trade_kill_ids),
        'damage_no_kill': counts.get('damage_no_kill', 0),
        'no_damage_in_range': counts.get('no_damage_in_range', 0),
        'no_teammate_in_range': counts.get('no_teammate_in_range', 0),
        'avenger_alive_at_death': sum(1 for e in events if (e.get('avenged_by') or {}).get('alive_at_death') is True),
        'response_counts': dict(counts),
    }

    return {
        'module': 'M1-trade-quality',
        'definition_version': TRADE_QUALITY_VERSION,
        'definition': {
            'window_sec': TRADE_SECONDS,
            'window_ticks': TRADE_SECONDS * TICK_RATE,
            'radius': COORDINATED_TRADE_DIST,
            'coordinated_max_sec': COORDINATED_TRADE_SEC,
            'note': ('候选补枪者=受害方、在阵亡 tick 存活且距受害者≤950u。in_range 不是“必须补枪”，'
                     '也不证明有视线；unknown=没有回放帧。response 是事实分类，不是好坏判断。'),
        },
        'summary': summary,
        'by_player': by_player_out,
        'events': events,
    }
