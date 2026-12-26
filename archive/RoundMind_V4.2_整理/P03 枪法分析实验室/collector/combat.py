"""Observed combat evidence and match, team, and player summaries."""
import math
from collections import defaultdict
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
    teammates = {state[0]: state for state in states
                 if state[1] == kill['victim_side'] and state[0] != kill['victim_id']}
    candidates = [
        (math.dist(position, state[3:6]), pid, state[5] - position[2])
        for pid, state in teammates.items() if state[2] and None not in state[3:6]
    ]
    if candidates:
        distance, pid, height = min(candidates)
        return {'status': 'sampled', 'player_id': pid, 'distance': distance, 'height': height}
    expected = {pid for pid, side in roster.items() if side == kill['victim_side'] and pid != kill['victim_id']}
    if len(expected) >= 4 and expected <= teammates.keys() and all(not state[2] for state in teammates.values()):
        return {'status': 'none_alive'}
    return {'status': 'unknown'}


def _kill_evidence(kill, enemy_kills, blinds, states, rnd):
    trade = None
    if kill['actor_id'] and kill['victim_id']:
        end = kill['tick'] + TRADE_SECONDS * TICK_RATE
        trade = next((event for event in enemy_kills if kill['tick'] < event['tick'] <= end
                      and event['victim_id'] == kill['actor_id'] and event['side'] == kill['victim_side']
                      and event['actor_id'] and event['actor_id'] != kill['victim_id']), None)
    flash = None
    if kill['weapon'] in GUNS and kill['actor_id'] and kill['victim_id']:
        flash = next((event for event in reversed(blinds.get(kill['victim_id'], []))
                      if event['actor_id'] and event['actor_id'] != kill['actor_id']
                      and event['side'] == kill['side'] and event['blind_seconds'] is not None
                      and 0 <= (kill['tick'] - event['tick']) / TICK_RATE < event['blind_seconds']), None)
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


def combat_report(match, archive, *, player=None, team=None, side=None, round_number=None):
    anchor, lineups, identities = identify_teams(match['rounds'])
    rounds = [rnd for rnd in match['rounds'] if round_number is None or rnd['number'] == round_number]
    names = {entry['id']: entry['name'] for entry in match['players']}
    participants = {}
    teams = {tid: _row(tid, f'队伍 {tid}') for tid in lineups if team is None or team == tid}
    enemies = defaultdict(list)
    for kill in sorted(match['kills'], key=lambda event: (event['tick'], event['id'])):
        if kill['enemy']:
            enemies[kill['round']].append(kill)
    blinds = defaultdict(lambda: defaultdict(list))
    for event in sorted(match.get('utility', []), key=lambda item: item['tick']):
        if event['action'] == 'blind' and event['relationship'] == 'enemy':
            blinds[event['round']][event['victim_id']].append(event)
    assists_available = any('assister_id' in kill for kill in match['kills'])
    selected_kills = [kill for rnd in rounds for kill in enemies[rnd['number']]]
    flash_assists_available = assists_available and all(k.get('flash_assist') is not None for k in selected_kills)
    wanted = {rnd['number']: {rnd['end_tick'], *(k['tick'] for k in enemies[rnd['number']])} for rnd in rounds}
    frames = read_frames(archive, wanted)
    evidence = []
    round_summary = []

    for rnd in rounds:
        number = rnd['number']
        team_by_side = identities.get(number, {})
        kills = enemies[number]
        snapshots = frames.get(number, {})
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
        for kill in kills:
            item = _kill_evidence(kill, kills, blinds[number], snapshots.get(kill['tick']), rnd)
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
            'replay_rounds': sorted(frames), 'assists_available': assists_available}
