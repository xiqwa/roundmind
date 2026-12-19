"""Observed combat evidence and match, team, and player summaries."""
import math
from collections import defaultdict
from itertools import combinations
from statistics import median

from .demo import GUNS
from .replay import TICK_RATE, read_frames

TRADE_SECONDS = 5
TEAM_SIDES = ('T', 'CT')


def identify_teams(rounds):
    """Track roster identity across swaps; omit rounds with conflicting rosters."""
    sides_by_round = {
        rnd['number']: {side: {pid for pid, actual in rnd['players'].items() if actual == side}
                       for side in TEAM_SIDES}
        for rnd in rounds
    }
    anchor = next((number for number, rosters in sides_by_round.items()
                   if all(len(rosters[side]) == 5 for side in TEAM_SIDES)), None)
    if anchor is None:
        return None, {}, {}
    lineups = {team: sides_by_round[anchor][side] for team, side in zip(('A', 'B'), TEAM_SIDES)}
    identities = {}
    for number, rosters in sides_by_round.items():
        mapped = {}
        for side, players in rosters.items():
            for team, baseline in lineups.items():
                other = lineups['B' if team == 'A' else 'A']
                if len(players & baseline) >= 3 and not players & other:
                    mapped[side] = team
        if set(mapped.values()) == set(lineups):
            identities[number] = mapped
    return anchor, lineups, identities


def _position_evidence(kill, states, roster):
    position = kill.get('victim_position')
    if states is None or not position:
        return {'status': 'unknown'}
    v_side = kill['victim_side']
    v_id = kill['victim_id']
    teammates = {state[0]: state for state in states
                 if state[1] == v_side and state[0] != v_id}
    candidates = [
        (math.dist(position, state[3:6]), pid, state[5] - position[2])
        for pid, state in teammates.items() if state[2] and None not in state[3:6]
    ]
    if candidates:
        distance, pid, height = min(candidates)
        return {'status': 'sampled', 'player_id': pid, 'distance': distance, 'height': height}
    expected = {pid for pid, side in roster.items() if side == v_side and pid != v_id}
    if len(expected) >= 4 and expected <= teammates.keys() and all(not state[2] for state in teammates.values()):
        return {'status': 'none_alive'}
    return {'status': 'unknown'}


def round_context(rnd, snapshots, team_by_side, side=None, team=None, player=None):
    """Build sampled opening shapes and first observed 1vX per side."""
    roster = rnd['players']
    shapes, clutches = [], []
    live_states = snapshots.get(rnd['live_tick'], ())
    pending_clutch_factions = []

    for faction in TEAM_SIDES:
        if (side and side != faction) or (team and team_by_side.get(faction) != team):
            continue
        own = {pid for pid, current in roster.items() if current == faction}
        opening = {state[0]: state[3:6] for state in live_states
                   if state[1] == faction and state[2] and None not in state[3:6]}
        distances = [math.dist(a, b) for a, b in combinations(opening.values(), 2)]
        shapes.append({'round': rnd['number'], 'tick': rnd['live_tick'], 'side': faction,
                       'players': opening, 'expected': len(own),
                       'spread': max(distances) if len(own) == 5 and opening.keys() == own else None})
        # A complete matching roster is required to distinguish a dead player from a missing sample.
        if len(roster) == 10 and len(own) == 5:
            pending_clutch_factions.append(faction)

    if pending_clutch_factions and snapshots:
        ordered_snapshots = sorted(snapshots.items())
        found_by_faction = {}
        remaining = set(pending_clutch_factions)
        for tick, states in ordered_snapshots:
            if len(states) < 10:
                continue
            # Quick alive count precheck avoids allocating dict/lists on 95%+ of ticks
            t_alive = 0
            ct_alive = 0
            for s in states:
                if s[2]:
                    if s[1] == 'T':
                        t_alive += 1
                    elif s[1] == 'CT':
                        ct_alive += 1
            if not (('T' in remaining and t_alive == 1 and ct_alive > 0)
                    or ('CT' in remaining and ct_alive == 1 and t_alive > 0)):
                continue
            if {state[0]: state[1] for state in states} != roster:
                continue
            living = [state for state in states if state[2]]
            for faction in list(remaining):
                allies = [state for state in living if state[1] == faction]
                opponents = [state[0] for state in living if state[1] != faction]
                if len(allies) == 1 and opponents:
                    lone = allies[0]
                    if player is None or player == lone[0]:
                        found_by_faction[faction] = {
                            'round': rnd['number'], 'tick': tick, 'player': lone[0],
                            'side': faction, 'opponents': opponents, 'hp': lone[8],
                            'position': lone[3:6], 'weapon': lone[9],
                            'won': rnd['winner_side'] == faction,
                        }
                    remaining.discard(faction)
            if not remaining:
                break
        for faction in pending_clutch_factions:
            if faction in found_by_faction:
                clutches.append(found_by_faction[faction])

    return shapes, clutches


def _kill_evidence(kill, kill_index, enemy_kills, blinds, states, rnd):
    trade = None
    k_actor = kill['actor_id']
    k_victim = kill['victim_id']
    k_tick = kill['tick']
    if k_actor and k_victim:
        end = k_tick + TRADE_SECONDS * TICK_RATE
        v_side = kill['victim_side']
        for idx in range(kill_index + 1, len(enemy_kills)):
            event = enemy_kills[idx]
            e_tick = event['tick']
            if e_tick <= k_tick:
                continue
            if e_tick > end:
                break
            if (event['victim_id'] == k_actor and event['side'] == v_side
                    and event['actor_id'] and event['actor_id'] != k_victim):
                trade = event
                break
    flash = None
    if kill['weapon'] in GUNS and k_actor and k_victim:
        k_side = kill['side']
        victim_blinds = blinds.get(k_victim)
        if victim_blinds:
            for event in reversed(victim_blinds):
                if (event['actor_id'] and event['actor_id'] != k_actor
                        and event['side'] == k_side and event['blind_seconds'] is not None
                        and 0 <= (k_tick - event['tick']) / TICK_RATE < event['blind_seconds']):
                    flash = event
                    break
    return {
        'kill': {**kill, 'kind': 'kills'},
        'opening': kill['id'] == rnd['opening_kill'],
        'trade': {**trade, 'kind': 'kills'} if trade else None,
        'flash': {**flash, 'kind': 'utility'} if flash else None,
        'position': _position_evidence(kill, states, rnd['players']),
    }


def _row(pid, name):
    return {'id': pid, 'name': name, 'rounds': 0, 'wins': 0, 'kills': 0, 'enemy_deaths': 0,
            'assists': 0, 'flash_assists': 0, 'opening_kills': 0, 'opening_deaths': 0, 'opening_wins': 0,
            'eligible_deaths': 0, 'avenged_deaths': 0, 'trade_kills': set(), 'nearby_distances': [],
            'no_living_teammates': 0, 'flash_setup_kills': 0, 'flash_followup_kills': 0,
            'kast_known_rounds': 0, 'kast_rounds': 0}


def _finish(row, assists_available, flash_assists_available, utility_available):
    distances = row.pop('nearby_distances')
    row['position_samples'] = len(distances)
    row['nearest_teammate_median'] = median(distances) if distances else None
    row['trade_kills'] = len(row['trade_kills'])
    if not assists_available:
        row['assists'] = None
    if not flash_assists_available:
        row['flash_assists'] = None
    if not utility_available:
        row['flash_followup_kills'] = row['flash_setup_kills'] = None
    count = row['kast_known_rounds']
    row['kast_pct'] = 100 * row['kast_rounds'] / count if count and count == row['rounds'] else None
    return row


def combat_report(match, archive, *, player=None, team=None, side=None, round_number=None, context=False):
    anchor, lineups, identities = identify_teams(match['rounds'])
    rounds = [rnd for rnd in match['rounds'] if round_number is None or rnd['number'] == round_number]
    names = {entry['id']: entry['name'] for entry in match['players']}
    participants = {}
    teams = {tid: _row(tid, f'队伍 {tid}') for tid in lineups if team is None or team == tid}
    enemies = defaultdict(list)
    raw_kills = match['kills']
    kills_sorted = raw_kills
    if len(raw_kills) > 1 and any(
        (raw_kills[i]['tick'], raw_kills[i]['id']) > (raw_kills[i + 1]['tick'], raw_kills[i + 1]['id'])
        for i in range(len(raw_kills) - 1)
    ):
        kills_sorted = sorted(raw_kills, key=lambda event: (event['tick'], event['id']))
    for kill in kills_sorted:
        if kill['enemy']:
            enemies[kill['round']].append(kill)
    blinds = defaultdict(lambda: defaultdict(list))
    raw_utility = match.get('utility', [])
    util_sorted = raw_utility
    if len(raw_utility) > 1 and any(
        raw_utility[i]['tick'] > raw_utility[i + 1]['tick'] for i in range(len(raw_utility) - 1)
    ):
        util_sorted = sorted(raw_utility, key=lambda item: item['tick'])
    for event in util_sorted:
        if event['action'] == 'blind' and event['relationship'] == 'enemy':
            blinds[event['round']][event['victim_id']].append(event)
    assists_available = any('assister_id' in kill for kill in raw_kills)
    selected_kills = [kill for rnd in rounds for kill in enemies[rnd['number']]]
    flash_assists_available = assists_available and all(k.get('flash_assist') is not None for k in selected_kills)
    wanted = {rnd['number']: None if context else
              {rnd['end_tick'], *(k['tick'] for k in enemies[rnd['number']])} for rnd in rounds}
    frames = read_frames(archive, wanted)
    evidence = []
    round_summary = []
    formations, clutches = [], []
    economy_rounds = []
    shots_by_player = defaultdict(list)
    purchases = defaultdict(list)
    objectives = defaultdict(list)
    if context:
        selected_round_nums = {r['number'] for r in rounds}
        for shot in match['shots']:
            if shot['round'] in selected_round_nums:
                shots_by_player[shot['round'], shot['actor_id']].append(shot)
        for purchase in match.get('purchases', []):
            if purchase['round'] in selected_round_nums:
                purchases[purchase['round']].append(purchase)
        for event in match.get('c4', []):
            if event['round'] in selected_round_nums:
                objectives[event['round']].append(event)

    for rnd in rounds:
        number = rnd['number']
        team_by_side = identities.get(number, {})
        kills = enemies[number]
        snapshots = frames.get(number, {})
        if context:
            shapes, episodes = round_context(rnd, snapshots, team_by_side, side, team, player)
            formations.extend(shapes)
            clutches.extend(episodes)
            wallets = match.get('economy', {}).get(str(number), {})
            plants = [event for event in objectives[number] if event['action'] == 'bomb_planted']
            plant_tick = plants[0]['tick'] if len(plants) == 1 else None
            for faction in TEAM_SIDES:
                if (side and side != faction) or (team and team_by_side.get(faction) != team):
                    continue
                roster = {pid: wallets.get(pid, {}) for pid, value in rnd['players'].items() if value == faction}
                complete = len(roster) == 5 and all(wallet.get('equipment') is not None for wallet in roster.values())
                economy_rounds.append({
                    'round': number, 'tick': rnd['live_tick'], 'side': faction, 'team': team_by_side.get(faction),
                    'won': rnd['winner_side'] == faction, 'players': roster,
                    'equipment': sum(wallet['equipment'] for wallet in roster.values()) if complete else None,
                    'purchases': [entry for entry in purchases[number] if entry['side'] == faction],
                    'plant_tick': plant_tick,
                    'c4': [entry for entry in objectives[number]
                           if entry['side'] == faction or entry['action'] == 'bomb_exploded'],
                    'available': 'economy' in match,
                })
        round_assists_known = assists_available and all('assister_id' in kill for kill in kills)
        alive_at_end = {state[0]: state[2] for state in snapshots.get(rnd['end_tick'], [])}
        contribution = {pid for pid, alive in alive_at_end.items() if alive}

        def matches_role(pid, player_side):
            return ((player is None or pid == player) and (side is None or player_side == side)
                    and (team is None or team_by_side.get(player_side) == team))

        player_rows = {}
        for pid, player_side in rnd['players'].items():
            if matches_role(pid, player_side):
                if pid not in participants:
                    participants[pid] = _row(pid, names.get(pid, pid))
                player_rows[pid] = participants[pid]
                player_rows[pid]['rounds'] += 1
                player_rows[pid]['wins'] += int(player_side == rnd['winner_side'])

        team_rows = {key: teams[value] for key, value in team_by_side.items()
                     if value in teams and (side is None or key == side)}
        for key, row in team_rows.items():
            row['rounds'] += 1
            row['wins'] += int(key == rnd['winner_side'])

        def rows_for(pid, player_side):
            if pid in player_rows and rnd['players'][pid] == player_side:
                yield player_rows[pid]
            if player_side in team_rows:
                yield team_rows[player_side]

        opening = next((event for event in kills if event['id'] == rnd['opening_kill']), None)
        if player_rows or team_rows:
            round_summary.append({'number': number, 'winner_side': rnd['winner_side'],
                                  'winner_team': team_by_side.get(rnd['winner_side']),
                                  'opening_side': opening['side'] if opening else None,
                                  'opening_team': team_by_side.get(opening['side']) if opening else None,
                                  'team_by_side': team_by_side})
        round_blinds = blinds[number]
        for kill_idx, kill in enumerate(kills):
            item = _kill_evidence(kill, kill_idx, kills, round_blinds, snapshots.get(kill['tick']), rnd)
            killer, killer_side = kill['actor_id'], kill['side']
            victim, victim_side = kill['victim_id'], kill['victim_side']
            assister, assister_side = kill.get('assister_id'), kill.get('assister_side')
            trade, flash, position = item['trade'], item['flash'], item['position']
            contribution.add(killer)
            for row in rows_for(killer, killer_side):
                row['kills'] += 1
                row['opening_kills'] += int(item['opening'])
                row['opening_wins'] += int(item['opening'] and killer_side == rnd['winner_side'])
                row['flash_followup_kills'] += int(flash is not None)
            for row in rows_for(victim, victim_side):
                row['enemy_deaths'] += 1
                row['opening_deaths'] += int(item['opening'])
                row['eligible_deaths'] += int(bool(killer and victim))
                row['avenged_deaths'] += int(trade is not None)
                if position['status'] == 'sampled':
                    row['nearby_distances'].append(position['distance'])
                row['no_living_teammates'] += int(position['status'] == 'none_alive')
            roles = [(killer, killer_side), (victim, victim_side)]
            if assister and assister != killer and assister_side == killer_side:
                contribution.add(assister)
                roles.append((assister, assister_side))
                for row in rows_for(assister, assister_side):
                    row['assists'] += 1
                    row['flash_assists'] += int(kill['flash_assist'] is True)
            if trade:
                contribution.add(victim)
                roles.append((trade['actor_id'], trade['side']))
                for row in rows_for(trade['actor_id'], trade['side']):
                    row['trade_kills'].add(trade['id'])
            if flash:
                roles.append((flash['actor_id'], flash['side']))
                for row in rows_for(flash['actor_id'], flash['side']):
                    row['flash_setup_kills'] += 1
            if any(matches_role(pid, actual) for pid, actual in roles):
                if context:
                    samples = snapshots.get(kill['tick'], [])
                    victim_frame = next((state for state in samples if state[0] == victim), None)
                    view_tick = kill['tick']
                    if victim_frame is None or victim_frame[6] is None or victim_frame[7] is None:
                        for tick in range(kill['tick'] - 1, kill['tick'] - 9, -1):
                            prior = next((state for state in snapshots.get(tick, []) if
                                          state[0] == victim and state[2] and None not in state[6:8]), None)
                            if prior:
                                victim_frame, view_tick = prior, tick
                                break
                    recent = [shot for shot in shots_by_player[number, victim] if shot['weapon'] in GUNS
                              and shot['side'] == victim_side and 0 < kill['tick'] - shot['tick'] <= 3 * TICK_RATE]
                    last = max(recent, key=lambda shot: (shot['tick'], shot['id']), default=None)
                    item['death_context'] = {'last_shot': {**last, 'kind': 'shots'} if last else None,
                                             'view_tick': view_tick if victim_frame and
                                             None not in victim_frame[6:8] else None,
                                             'yaw': victim_frame[6] if victim_frame else None,
                                             'pitch': victim_frame[7] if victim_frame else None}
                evidence.append(item)

        for pid, row in player_rows.items():
            positive = pid in contribution
            if positive or (round_assists_known and alive_at_end.get(pid) is False):
                row['kast_known_rounds'] += 1
                row['kast_rounds'] += int(positive)

    def finish(row):
        return _finish(row, assists_available, flash_assists_available, 'utility' in match)

    return {'teams': [finish(row) for row in teams.values() if row['rounds']],
            'team_identity': {'anchor_round': anchor, 'mapped_rounds': len(identities),
                              'total_rounds': len(match['rounds']),
                              'lineups': {tid: sorted(ids) for tid, ids in lineups.items()}},
            'players': [finish(row) for row in participants.values()],
            'rounds': round_summary, 'evidence': evidence, 'trade_seconds': TRADE_SECONDS,
            'formations': formations, 'clutches': clutches, 'economy_rounds': economy_rounds,
            'replay_rounds': sorted(frames), 'assists_available': assists_available}
