"""Shot association and opponent exchanges from recorded combat events."""
import math
from bisect import bisect_left
from collections import Counter, defaultdict
from statistics import median

from .demo import GUNS
from .replay import TICK_RATE

FIRST_SHOT_GAP = TICK_RATE // 4
EXCHANGE_GAP = 3 * TICK_RATE
# Some recordings report the base weapon for damage while retaining the actual
# item in weapon_fire. Keep the original damage name in the evidence.
DAMAGE_ALIASES = {'m4a1': 'm4a1_silencer', 'hkp2000': 'usp_silencer', 'p250': 'cz75a'}
SPEED_BANDS = (('under_10', 10), ('10_to_99', 100))
SPEED_BAND_KEYS = (*(label for label, _ in SPEED_BANDS), '100_plus', 'unknown')


def _shot_key(event):
    return event['round'], event['actor_id'], event['side'], event['weapon'], event['tick']


def _enemy_gun_damage(event):
    return event['enemy'] and event['weapon'] in GUNS and (event['hp'] > 0 or event['armor'] > 0)


def link_gun_damage(shots, damage):
    by_key = defaultdict(list)
    damage_by_shot = defaultdict(list)
    damage_links = {}
    for shot in shots:
        by_key[_shot_key(shot)].append(shot)
    for hit in damage:
        rnd, actor, side, weapon, tick = _shot_key(hit)
        candidates = list(by_key.get((rnd, actor, side, weapon, tick), ()))
        if weapon in DAMAGE_ALIASES:
            candidates.extend(by_key.get((rnd, actor, side, DAMAGE_ALIASES[weapon], tick), ()))
        if len(candidates) == 1:
            shot = candidates[0]
            damage_links[hit['id']] = ('exact' if shot['weapon'] == weapon else 'alias', shot)
            damage_by_shot[shot['id']].append(hit)
        else:
            damage_links[hit['id']] = ('ambiguous' if candidates else 'unlinked', None)
    return damage_by_shot, damage_links


def _first_shots(shots):
    """Find the first unambiguous shot of each observed same-weapon sequence."""
    streams = defaultdict(lambda: defaultdict(list))
    for shot in shots:
        streams[shot['round'], shot['actor_id'], shot['weapon']][shot['tick']].append(shot)
    first = set()
    for stream in streams.values():
        previous = None
        for tick, events in sorted(stream.items()):
            if len(events) == 1 and (previous is None or tick - previous >= FIRST_SHOT_GAP):
                first.add(events[0]['id'])
            previous = tick
    return first


def _pair(event):
    actor, victim = event['actor_id'], event['victim_id']
    if event['enemy'] and actor and victim and actor != victim:
        return tuple(sorted((actor, victim)))
    return None


def _round_exchanges(damage, kills, links):
    hits_by_tick = defaultdict(list)
    deaths_by_tick = defaultdict(list)
    for hit in damage:
        if _pair(hit):
            hits_by_tick[hit['tick']].append(hit)
    for death in kills:
        if death['victim_id']:
            deaths_by_tick[death['tick']].append(death)

    active = {}
    completed = []
    for tick in sorted(hits_by_tick.keys() | deaths_by_tick.keys()):
        for pair, exchange in list(active.items()):
            if tick - exchange['last_tick'] > EXCHANGE_GAP:
                completed.append(active.pop(pair))

        def contact(event, pair, weapon):
            if pair not in active:
                active[pair] = {'round': event['round'], 'start_tick': tick, 'last_tick': tick, 'pair': pair,
                                'sides': {event['actor_id']: event['side'], event['victim_id']: event['victim_side']},
                                'weapons': defaultdict(set), 'damage': [], 'deaths': []}
            exchange = active[pair]
            exchange['last_tick'] = tick
            exchange['weapons'][event['actor_id']].add(weapon)
            return exchange

        observed_weapons = {}
        for hit in hits_by_tick[tick]:
            weapon = _effective_weapon(hit, links)
            observed_weapons[hit['actor_id'], hit['victim_id'], hit['weapon']] = weapon
            contact(hit, _pair(hit), weapon)['damage'].append(hit)
        deaths = deaths_by_tick[tick]
        for death in deaths:
            pair = _pair(death)
            if pair and death['weapon'] in GUNS:
                key = death['actor_id'], death['victim_id'], death['weapon']
                contact(death, pair, observed_weapons.get(key, death['weapon']))
        if deaths:
            for pair, exchange in list(active.items()):
                endings = [death for death in deaths if death['victim_id'] in pair]
                if endings:
                    exchange['deaths'] = endings
                    exchange['last_tick'] = tick
                    completed.append(active.pop(pair))
    completed.extend(active.values())
    return completed


def _exchange_roles(exchange):
    damage = exchange['damage']
    first = [hit for hit in damage if hit['tick'] == damage[0]['tick']] if damage else []
    first_actors = {hit['actor_id'] for hit in first}
    direct_deaths = {death['victim_id'] for death in exchange['deaths'] if _pair(death) == exchange['pair']}
    for pid in exchange['pair']:
        if len(direct_deaths) == 2:
            result = 'mutual'
        elif pid in direct_deaths:
            result = 'lost'
        elif direct_deaths:
            result = 'won'
        elif exchange['deaths']:
            result = 'interrupted'
        else:
            result = 'damage_only'
        if not first:
            opening = 'unobserved'
        elif len(first_actors) == 2:
            opening = 'same_tick'
        else:
            opening = 'first_dealt' if pid in first_actors else 'first_received'
        yield {'id': pid, 'side': exchange['sides'][pid], 'result': result, 'opening': opening}


def _effective_weapon(hit, links):
    shot = links[hit['id']][1]
    return shot['weapon'] if shot else hit['weapon']


def _speed_band(speed):
    if speed is None or not math.isfinite(speed) or speed < 0:
        return 'unknown'
    return next((label for label, limit in SPEED_BANDS if speed < limit), '100_plus')


def _speed_breakdown(shots, damage_by_shot):
    counts = {key: {'band': key, 'shots': 0, 'linked_shots': 0} for key in SPEED_BAND_KEYS}
    for shot in shots:
        row = counts[_speed_band(shot.get('speed'))]
        row['shots'] += 1
        row['linked_shots'] += shot['id'] in damage_by_shot
    return list(counts.values())


def _weapon_rows(shots, damage, first, damage_by_shot, links):
    groups = defaultdict(list)
    hits = defaultdict(list)
    for shot in shots:
        groups[shot['weapon']].append(shot)
    for hit in damage:
        hits[_effective_weapon(hit, links)].append(hit)

    def summarize(weapon, fire, impacts):
        first_fire = [shot for shot in fire if shot['id'] in first]
        first_speeds = [shot['speed'] for shot in first_fire if shot['speed'] is not None]
        head = Counter(hit.get('hitgroup') or 'unknown' for hit in impacts)
        statuses = Counter(links[hit['id']][0] for hit in impacts)
        return {'weapon': weapon, 'shots': len(fire),
                'linked_shots': sum(shot['id'] in damage_by_shot for shot in fire),
                'damage_events': len(impacts), 'linked_damage': statuses['exact'] + statuses['alias'],
                'alias_damage': statuses['alias'],
                'ambiguous_damage': statuses['ambiguous'], 'unlinked_damage': statuses['unlinked'],
                'first_shots': len(first_fire),
                'linked_first_shots': sum(shot['id'] in damage_by_shot for shot in first_fire),
                'first_speed_samples': len(first_speeds),
                'first_speed_median': median(first_speeds) if first_speeds else None,
                'hitgroups': dict(head)}

    rows = [summarize(None, shots, damage)]
    rows.extend(summarize(weapon, groups[weapon], hits[weapon]) for weapon in sorted(groups.keys() | hits.keys()))
    return rows


def aim_report(match, *, player=None, weapon=None, side=None, round_number=None,
               shot_offset=0, shot_limit=50, shot_status=None, shot_speed=None):
    shots = [shot for shot in match['shots'] if shot['actor_id'] and shot['weapon'] in GUNS]
    damage = [hit for hit in match['damage'] if _enemy_gun_damage(hit) and hit['actor_id']]
    damage_by_shot, links = link_gun_damage(shots, damage)
    first = _first_shots(shots)

    def selected(event, observed_weapon):
        return ((player is None or player == event['actor_id']) and (weapon is None or weapon == observed_weapon)
                and (side is None or side == event['side'])
                and (round_number is None or round_number == event['round']))

    selected_shots = [shot for shot in shots if selected(shot, shot['weapon'])]
    selected_hits = [hit for hit in damage if selected(hit, _effective_weapon(hit, links))]
    weapons = _weapon_rows(selected_shots, selected_hits, first, damage_by_shot, links)
    first_selected = [shot for shot in selected_shots if shot['id'] in first]
    speed_breakdown = _speed_breakdown(first_selected, damage_by_shot)
    if shot_speed is not None:
        first_selected = [shot for shot in first_selected if _speed_band(shot.get('speed')) == shot_speed]
    if shot_status is not None:
        first_selected = [shot for shot in first_selected
                          if (shot['id'] in damage_by_shot) == (shot_status == 'linked')]
    first_selected.sort(key=lambda shot: (shot['round'], shot['tick'], shot['id']))
    first_page = []
    for shot in first_selected[shot_offset:shot_offset + shot_limit]:
        hits = damage_by_shot.get(shot['id'], [])
        first_page.append({'shot': {**shot, 'kind': 'shots'},
                           'damage': [{**hit, 'kind': 'damage', 'association': links[hit['id']][0]} for hit in hits]})

    damage_by_round = defaultdict(list)
    kills_by_round = defaultdict(list)
    for hit in damage:
        damage_by_round[hit['round']].append(hit)
    for death in match['kills']:
        kills_by_round[death['round']].append(death)
    exchanges = []
    summary = defaultdict(Counter)
    fire_ticks = defaultdict(list)
    if weapon is not None:
        for shot in selected_shots:
            fire_ticks[shot['round'], shot['actor_id'], shot['side']].append(shot['tick'])
        for ticks in fire_ticks.values():
            ticks.sort()

    def weapon_observed(role, exchange):
        if weapon is None or weapon in exchange['weapons'].get(role['id'], ()):
            return True
        ticks = fire_ticks.get((exchange['round'], role['id'], role['side']), ())
        index = bisect_left(ticks, exchange['start_tick'])
        return index < len(ticks) and ticks[index] <= exchange['last_tick']

    for rnd in match['rounds']:
        number = rnd['number']
        if round_number is not None and number != round_number:
            continue
        for exchange in _round_exchanges(damage_by_round[number], kills_by_round[number], links):
            roles = [role for role in _exchange_roles(exchange)
                     if (player is None or player == role['id']) and (side is None or side == role['side'])
                     and weapon_observed(role, exchange)]
            if not roles:
                continue
            for role in roles:
                row = summary[role['id']]
                row['exchanges'] += 1
                row[role['result']] += 1
                row[role['opening']] += 1
            hits = exchange['damage']
            first_hits = []
            distance = None
            for hit in hits:
                if hit['tick'] != hits[0]['tick']:
                    break
                status, shot = links[hit['id']]
                first_hits.append({'hit': {**hit, 'kind': 'damage'}, 'association': status,
                                   'shot': {**shot, 'kind': 'shots'} if shot else None})
                if distance is None and hit['position'] and hit['victim_position']:
                    distance = math.dist(hit['position'], hit['victim_position'])
            exchanges.append({'round': number, 'start_tick': exchange['start_tick'], 'end_tick': exchange['last_tick'],
                              'players': exchange['pair'], 'roles': roles, 'distance': distance,
                              'damage_by_player': {pid: sum(hit['hp'] for hit in hits if hit['actor_id'] == pid)
                                                   for pid in exchange['pair']},
                              'first_hits': first_hits,
                              'last_hit': {**hits[-1], 'kind': 'damage'} if hits else None,
                              'deaths': [{**death, 'kind': 'kills'} for death in exchange['deaths']]})

    exchanges.sort(key=lambda exchange: (exchange['round'], exchange['start_tick'], exchange['players']))
    bands = {'under_500': 0, '500_to_999': 0, '1000_plus': 0, 'unknown': 0}
    for exchange in exchanges:
        distance = exchange['distance']
        bucket = ('unknown' if distance is None else 'under_500' if distance < 500 else
                  '500_to_999' if distance < 1000 else '1000_plus')
        exchange['distance_band'] = bucket
        bands[bucket] += 1
    return {'tick_rate': TICK_RATE, 'first_shot_gap_ticks': FIRST_SHOT_GAP, 'exchange_gap_ticks': EXCHANGE_GAP,
            'definition_version': 'aim-v2', 'distance_bands': bands, 'first_shot_speed': speed_breakdown,
            'weapons': weapons, 'first_shots': first_page, 'first_shot_total': len(first_selected),
            'exchanges': exchanges, 'players': [{'id': pid, **row} for pid, row in summary.items()]}
