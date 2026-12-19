"""Multi-player utility sequences backed by events and explicit matching windows."""
import math
from collections import defaultdict
from itertools import combinations

from .aim import link_gun_damage
from .combat import identify_teams
from .demo import GUNS
from .effects import flash_end, valid_point, volume_end
from .replay import TICK_RATE

FLASH_PAIR_TICKS = 96
SMOKE_FIRE_TICKS = 192
SMOKE_FIRE_DISTANCE = 300
HE_PAIR_TICKS = 64
HE_PAIR_DISTANCE = 350


def _ensure_sorted(events):
    if len(events) <= 1:
        return events
    for i in range(len(events) - 1):
        a, b = events[i], events[i + 1]
        if (a['tick'], a['id']) > (b['tick'], b['id']):
            return sorted(events, key=lambda item: (item['tick'], item['id']))
    return events


def _evidence(role, event, kind='utility'):
    return {'role': role, 'event': {**event, 'kind': kind}}


def _result(kind, event, actors, evidence, **detail):
    return {'kind': kind, 'round': event['round'], 'tick': event['tick'], 'side': event['side'],
            'actors': list(dict.fromkeys(actors)), 'evidence': evidence, **detail}


def _teammates(left, right):
    return (left['actor_id'] and right['actor_id'] and left['actor_id'] != right['actor_id']
            and left['side'] in ('T', 'CT') and left['side'] == right['side'])


def _flash_evidence(blind, projectiles, blind_role='blind'):
    entries = []
    track = blind.get('projectile_id')
    if track is not None:
        for action, role in [('throw', 'flash_throw'), ('detonate', 'flash_detonate')]:
            candidates = [event for event in projectiles.get((track, action), ())
                          if event['actor_id'] == blind['actor_id'] and event['tick'] <= blind['tick']]
            if len(candidates) == 1:
                entries.append(_evidence(role, candidates[0]))
        entries.extend(_evidence('team_blind', event) for event in projectiles.get((track, 'blind'), ())
                       if event['relationship'] == 'team' and event['actor_id'] == blind['actor_id'])
    return [*entries, _evidence(blind_role, blind)]


def _flash_sequences(blinds, effects, damage, kills, shot_links):
    projectiles = defaultdict(list)
    for event in effects:
        track = event.get('projectile_id')
        if event['type'] == 'flashbang' and track is not None:
            projectiles[track, event['action']].append(event)

    def latest_blind(event):
        return next((blind for blind, end in reversed(blinds.get(event['victim_id'], ()))
                     if _teammates(blind, event) and blind['tick'] <= event['tick'] < end), None)

    chains = {}
    for hit in damage:
        if hit['weapon'] not in GUNS or not hit['enemy'] or not (hit['hp'] or hit['armor']):
            continue
        blind = latest_blind(hit)
        if blind is None:
            continue
        if blind['id'] not in chains:
            chains[blind['id']] = (blind, {})
        followups = chains[blind['id']][1]
        if hit['actor_id'] not in followups:
            followups[hit['actor_id']] = {'first_hit': hit, 'hp': 0, 'kill': None}
        followups[hit['actor_id']]['hp'] += hit['hp']

    for kill in kills:
        if not kill['enemy'] or kill['weapon'] not in GUNS:
            continue
        blind = latest_blind(kill)
        if blind and blind['id'] in chains:
            entry = chains[blind['id']][1].get(kill['actor_id'])
            if entry and entry['first_hit']['tick'] <= kill['tick'] and entry['kill'] is None:
                entry['kill'] = kill

    for blind, followups in chains.values():
        evidence = _flash_evidence(blind, projectiles)
        participants = []
        for actor, entry in followups.items():
            hit = entry['first_hit']
            status, shot = shot_links[hit['id']]
            if shot:
                evidence.append(_evidence('followup_shot', {**shot, 'association': status}, 'shots'))
            evidence.append(_evidence('followup_damage', hit, 'damage'))
            if entry['kill']:
                evidence.append(_evidence('followup_kill', entry['kill'], 'kills'))
            participants.append({'id': actor, 'delay_ticks': hit['tick'] - blind['tick'],
                                 'hp': entry['hp'], 'killed': entry['kill'] is not None})
        participants.sort(key=lambda row: (row['delay_ticks'], row['id']))
        yield _result('flash_contact', blind, [blind['actor_id'], *followups], evidence,
                      target_id=blind['victim_id'], followups=participants)

    for target, intervals in blinds.items():
        for (first, end), (second, second_end) in combinations(intervals, 2):
            gap = second['tick'] - first['tick']
            if gap > FLASH_PAIR_TICKS or not _teammates(first, second):
                continue
            track = first.get('projectile_id')
            if track is not None and track == second.get('projectile_id'):
                continue
            yield _result('double_flash', first, [first['actor_id'], second['actor_id']],
                          [*_flash_evidence(first, projectiles, 'first_blind'),
                           *_flash_evidence(second, projectiles, 'second_blind')],
                          target_id=target, delta_ticks=gap, overlap_ticks=max(0, min(end, second_end) - second['tick']),
                          gap_ticks=max(0, second['tick'] - end))


def _area_sequences(effects, he_hits):
    launches = defaultdict(list)
    for event in effects:
        if event['action'] == 'throw' and event.get('projectile_id') is not None:
            launches[event['projectile_id']].append(event)

    def launch(event):
        candidates = [item for item in launches.get(event.get('projectile_id'), ())
                      if item['actor_id'] == event['actor_id'] and item['tick'] <= event['tick']]
        return [_evidence('utility_throw', candidates[0])] if len(candidates) == 1 else []

    zones = [(event, volume_end(event)) for event in effects
             if event['action'] == 'start' and event['type'] in ('smokegrenade', 'fire')
             and valid_point(event.get('position'))]
    for (first, end), (second, second_end) in combinations(zones, 2):
        gap = second['tick'] - first['tick']
        if not end or not second_end or gap > SMOKE_FIRE_TICKS or not _teammates(first, second):
            continue
        if first['type'] == second['type']:
            continue
        overlap = min(end, second_end) - second['tick']
        distance = math.dist(first['position'], second['position'])
        if overlap > 0 and distance <= SMOKE_FIRE_DISTANCE:
            yield _result('smoke_fire', first, [first['actor_id'], second['actor_id']],
                          [*launch(first), _evidence('effect_start', first),
                           *launch(second), _evidence('effect_start', second)],
                          delta_ticks=gap, distance=distance, overlap_ticks=overlap)

    grenades = [event for event in effects if event['type'] == 'hegrenade' and event['action'] == 'detonate'
                and valid_point(event.get('position'))]
    for first, second in combinations(grenades, 2):
        gap = second['tick'] - first['tick']
        if gap > HE_PAIR_TICKS or not _teammates(first, second):
            continue
        distance = math.dist(first['position'], second['position'])
        if distance > HE_PAIR_DISTANCE:
            continue
        first_hits = he_hits.get(first['id'], ())
        second_hits = he_hits.get(second['id'], ())
        victims = {hit['victim_id'] for hit in first_hits} & {hit['victim_id'] for hit in second_hits}
        yield _result('double_he', first, [first['actor_id'], second['actor_id']],
                      [*launch(first), _evidence('he_detonate', first), *launch(second), _evidence('he_detonate', second),
                       *(_evidence('he_damage', hit, 'damage') for hit in [*first_hits, *second_hits])],
                      delta_ticks=gap, distance=distance, linked_hp=sum(hit['hp'] for hit in [*first_hits, *second_hits]),
                      shared_targets=sorted(pid for pid in victims if pid))


def coordination_report(match, *, player=None, side=None, round_number=None, team=None):
    by_round = defaultdict(list)
    detonations = defaultdict(list)
    raw_util = match.get('utility', ())
    if round_number is not None:
        raw_util = [e for e in raw_util if e['round'] == round_number]
    for event in _ensure_sorted(raw_util):
        by_round[event['round']].append(event)
        if event['type'] == 'hegrenade' and event['action'] == 'detonate' and event['actor_id']:
            detonations[event['round'], event['tick'], event['actor_id'], event['side']].append(event)

    _, _, identities = identify_teams(match['rounds']) if team is not None else (None, {}, {})

    def in_scope(event):
        return ((side is None or side == event['side'])
                and (team is None or identities.get(event['round'], {}).get(event['side']) == team))

    damage_by_round = defaultdict(list)
    kills_by_round = defaultdict(list)
    he_hits = defaultdict(list)
    he_coverage = {'damage': 0, 'linked': 0}
    raw_damage = [h for h in match['damage'] if h['round'] in by_round]
    for hit in _ensure_sorted(raw_damage):
        if hit['weapon'] == 'hegrenade' and hit['enemy'] and (hit['hp'] or hit['armor']):
            candidates = detonations.get((hit['round'], hit['tick'], hit['actor_id'], hit['side']), ())
            if in_scope(hit) and (player is None or hit['actor_id'] == player):
                he_coverage['damage'] += 1
                he_coverage['linked'] += int(len(candidates) == 1)
            if len(candidates) == 1:
                he_hits[candidates[0]['id']].append(hit)
        elif hit['actor_id'] and hit['weapon'] in GUNS:
            damage_by_round[hit['round']].append(hit)

    raw_kills = [k for k in match['kills'] if k['round'] in by_round]
    for kill in _ensure_sorted(raw_kills):
        kills_by_round[kill['round']].append(kill)

    active_rounds = set(damage_by_round)
    _, shot_links = link_gun_damage(
        (shot for shot in match['shots'] if shot['round'] in active_rounds and shot['actor_id'] and shot['weapon'] in GUNS),
        (hit for hits in damage_by_round.values() for hit in hits),
    )
    results = []
    for number, effects in by_round.items():
        blinds = defaultdict(list)
        for event in effects:
            if event['action'] == 'blind' and event['relationship'] == 'enemy' and event['victim_id']:
                end = flash_end(event)
                if end is not None:
                    blinds[event['victim_id']].append((event, end))
        results.extend(_flash_sequences(blinds, effects, damage_by_round[number], kills_by_round[number], shot_links))
        results.extend(_area_sequences(effects, he_hits))
    results = [row for row in results if in_scope(row) and (player is None or player in row['actors'])]
    results.sort(key=lambda row: (row['round'], row['tick'], row['kind']))
    return {'available': 'utility' in match, 'tick_rate': TICK_RATE, 'he_coverage': he_coverage,
            'sequences': results}
