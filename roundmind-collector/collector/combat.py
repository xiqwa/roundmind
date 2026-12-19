"""Observed combat evidence and match, team, and player summaries."""
import math
from itertools import combinations
from collections import defaultdict
from statistics import median

from .demo import GUNS
from .replay import SAMPLE_STEP, TICK_RATE, read_frames

TRADE_SECONDS = 5
DEATH_REVIEW_SECONDS = 5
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


def round_context(rnd, snapshots, team_by_side, side=None, team=None, player=None):
    """Build sampled opening shapes and first observed 1vX per side."""
    roster = rnd['players']
    shapes, clutches = [], []
    for faction in TEAM_SIDES:
        if (side and side != faction) or (team and team_by_side.get(faction) != team):
            continue
        own = {pid for pid, current in roster.items() if current == faction}
        opening = {state[0]: state[3:6] for state in snapshots.get(rnd['live_tick'], [])
                   if state[1] == faction and state[2] and None not in state[3:6]}
        distances = [math.dist(a, b) for a, b in combinations(opening.values(), 2)]
        shapes.append({'round': rnd['number'], 'tick': rnd['live_tick'], 'side': faction,
                       'players': opening, 'expected': len(own),
                       'spread': max(distances) if len(own) == 5 and opening.keys() == own else None})
        # A complete matching roster is required to distinguish a dead player from a missing sample.
        if len(roster) != 10 or len(own) != 5:
            continue
        for tick, states in sorted(snapshots.items()):
            if {state[0]: state[1] for state in states} != roster:
                continue
            living = [state for state in states if state[2]]
            allies = [state for state in living if state[1] == faction]
            opponents = [state[0] for state in living if state[1] != faction]
            if len(allies) == 1 and opponents:
                lone = allies[0]
                if player is None or player == lone[0]:
                    clutches.append({'round': rnd['number'], 'tick': tick, 'player': lone[0],
                                     'side': faction, 'opponents': opponents, 'hp': lone[8],
                                     'position': lone[3:6], 'weapon': lone[9],
                                     'won': rnd['winner_side'] == faction})
                break
    return shapes, clutches


def _kill_evidence(kill, enemy_kills, blinds, states, rnd):
    trade = None
    end = kill['tick'] + TRADE_SECONDS * TICK_RATE
    identities_known = bool(kill['actor_id'] and kill['victim_id'])
    if identities_known:
        trade = next((event for event in enemy_kills if kill['tick'] < event['tick'] <= end
                      and event['victim_id'] == kill['actor_id'] and event['side'] == kill['victim_side']
                      and event['actor_id'] and event['actor_id'] != kill['victim_id']), None)
    flash = None
    if kill['weapon'] in GUNS and kill['actor_id'] and kill['victim_id']:
        flash = next((event for event in reversed(blinds.get(kill['victim_id'], []))
                      if event['relationship'] == 'enemy' and event['actor_id'] and event['actor_id'] != kill['actor_id']
                      and event['side'] == kill['side'] and event['blind_seconds'] is not None
                      and 0 <= (kill['tick'] - event['tick']) / TICK_RATE < event['blind_seconds']), None)
    return {
        'kill': {**kill, 'kind': 'kills'},
        'opening': kill['id'] == rnd['opening_kill'],
        'trade': {**trade, 'kind': 'kills'} if trade else None,
        'trade_observable': identities_known and end <= rnd['end_tick'],
        'flash': {**flash, 'kind': 'utility'} if flash else None,
        'position': _position_evidence(kill, states, rnd['players']),
    }


def _death_information(kill, rnd, snapshots, damage, blinds):
    """Collect pre-death observations, independent of what the player perceived."""
    tick = kill['tick']
    start = max(rnd['live_tick'], tick - DEATH_REVIEW_SECONDS * TICK_RATE)
    victim = kill['victim_id']
    side = kill['victim_side']
    contacts = [event for event in damage if start <= event['tick'] < tick]
    dealt = next((event for event in contacts if event['actor_id'] == victim), None)
    received = next((event for event in contacts if event['victim_id'] == victim), None)
    active_flashes = [{**event, 'kind': 'utility'} for event in blinds
                      if event['tick'] < tick and event['blind_seconds'] is not None
                      and (tick - event['tick']) / TICK_RATE < event['blind_seconds']]

    population = None
    roster = rnd['players']
    if victim in roster and sum(value == 'T' for value in roster.values()) == 5 and len(roster) == 10:
        for prior_tick in range(tick - 1, max(rnd['live_tick'], tick - SAMPLE_STEP) - 1, -1):
            states = snapshots.get(prior_tick, [])
            if len(states) != len(roster) or {state[0]: state[1] for state in states} != roster:
                continue
            alive = {state[0] for state in states if state[2] is True}
            if victim in alive and all(type(state[2]) is bool for state in states):
                allies = sum(roster[pid] == side for pid in alive)
                population = {'tick': prior_tick, 'allies': allies, 'opponents': len(alive) - allies}
                break

    return {'window_start_tick': start, 'population': population,
            'first_damage_dealt': {**dealt, 'kind': 'damage'} if dealt else None,
            'first_damage_received': {**received, 'kind': 'damage'} if received else None,
            'active_flashes': active_flashes,
            'active_enemy_flash': next((event for event in reversed(active_flashes)
                                       if event['relationship'] == 'enemy'), None)}


def _nearby_footsteps(kill, start, snapshots, footsteps):
    candidates = sorted((event for event in footsteps
                         if start <= event['tick'] < kill['tick'] and event['side'] != kill['victim_side']),
                        key=lambda event: (event['tick'], event['id']))
    measured = []
    for event in candidates:
        if event['position'] is None:
            continue
        listener = next((state for state in snapshots.get(event['tick'], [])
                         if state[0] == kill['victim_id'] and state[2] and None not in state[3:6]), None)
        if listener is not None:
            measured.append({**event, 'distance': math.dist(listener[3:6], event['position'])})
    measured.sort(key=lambda event: (event['distance'], event['tick'], event['id']))
    return {'recorded': len(candidates), 'with_distance': len(measured), 'closest': measured[:3]}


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


def _first_contact_sample(player, rnd, hits, snapshots, deaths):
    hit = next((event for event in hits if event['weapon'] in GUNS), None)
    if hit is None:
        return None
    tick = hit['tick']
    sample = {'event': {**hit, 'kind': 'damage'}, 'position_tick': None, 'distance': None,
              'support': 'unknown', 'outcome': 'unknown'}
    end = tick + 5 * TICK_RATE
    if any(tick <= death['tick'] <= end and death['victim_id'] == player for death in deaths):
        sample['outcome'] = 'died'
    elif end <= rnd['end_tick']:
        sample['outcome'] = 'survived'
    allies = {pid for pid, faction in rnd['players'].items() if faction == rnd['players'][player]}
    if len(allies) != 5:
        return sample
    for prior in range(tick - 1, max(rnd['live_tick'], tick - SAMPLE_STEP) - 1, -1):
        states = {s[0]: s for s in snapshots.get(prior, []) if s[0] in allies and s[1] == rnd['players'][player]}
        if states.keys() != allies or not states[player][2]:
            continue
        living = [s for s in states.values() if s[2]]
        if any(type(s[2]) is not bool for s in states.values()) or any(None in s[3:6] for s in living):
            continue
        sample['position_tick'] = prior
        distances = [math.dist(states[player][3:6], s[3:6]) for s in living if s[0] != player]
        sample['distance'] = min(distances, default=None)
        sample['support'] = ('alone' if not distances else
                             'near' if sample['distance'] <= 500 else 'far')
        break
    return sample


def combat_report(match, archive, *, player=None, team=None, side=None, round_number=None, context=False):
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
        if event['action'] == 'blind':
            blinds[event['round']][event['victim_id']].append(event)
    assists_available = any('assister_id' in kill for kill in match['kills'])
    selected_kills = [kill for rnd in rounds for kill in enemies[rnd['number']]]
    flash_assists_available = assists_available and all(k.get('flash_assist') is not None for k in selected_kills)
    wanted = {rnd['number']: None if context else
              {rnd['end_tick'], *(k['tick'] for k in enemies[rnd['number']])} for rnd in rounds}
    frames = read_frames(archive, wanted)
    evidence = []
    round_summary = []
    formations, clutches = [], []
    economy_rounds = []
    contacts = []
    deaths_by_round = defaultdict(list)
    if context and player:
        for death in match['kills']:
            if death['victim_id'] == player:
                deaths_by_round[death['round']].append(death)
    shots_by_player = defaultdict(list)
    damage_by_player = defaultdict(list)
    footsteps_by_round = defaultdict(list)
    purchases = defaultdict(list)
    objectives = defaultdict(list)
    if context:
        for event in match.get('footsteps', []):
            footsteps_by_round[event['round']].append(event)
        for shot in match['shots']:
            shots_by_player[shot['round'], shot['actor_id']].append(shot)
        for event in sorted(match.get('damage', []), key=lambda hit: (hit['tick'], hit['id'])):
            if event['enemy'] and (event['hp'] > 0 or event['armor'] > 0):
                for pid in (event['actor_id'], event['victim_id']):
                    if pid:
                        damage_by_player[event['round'], pid].append(event)
        for purchase in match.get('purchases', []):
            purchases[purchase['round']].append(purchase)
        for event in match.get('c4', []):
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
            for faction in TEAM_SIDES:
                if (side and side != faction) or (team and team_by_side.get(faction) != team):
                    continue
                roster = {pid: wallets.get(pid, {}) for pid, value in rnd['players'].items() if value == faction}
                complete = len(roster) == 5 and all(wallet.get('equipment') is not None for wallet in roster.values())
                plants = [event for event in objectives[number] if event['action'] == 'bomb_planted']
                economy_rounds.append({
                    'round': number, 'tick': rnd['live_tick'], 'side': faction, 'team': team_by_side.get(faction),
                    'won': rnd['winner_side'] == faction, 'players': roster,
                    'equipment': sum(wallet['equipment'] for wallet in roster.values()) if complete else None,
                    'purchases': [entry for entry in purchases[number] if entry['side'] == faction],
                    'plant_tick': plants[0]['tick'] if len(plants) == 1 else None,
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
        if context and player in rnd['players'] and matches_role(player, rnd['players'][player]):
            contact = _first_contact_sample(player, rnd, damage_by_player[number, player], snapshots,
                                            deaths_by_round[number])
            if contact:
                contacts.append(contact)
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
                row['eligible_deaths'] += int(trade is not None or item['trade_observable'])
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
                    information = _death_information(
                        kill, rnd, snapshots, damage_by_player[number, victim], blinds[number].get(victim, []))
                    information['footsteps'] = None if 'footsteps' not in match else _nearby_footsteps(
                        kill, information['window_start_tick'], snapshots, footsteps_by_round[number])
                    item['death_context']['information'] = information
                item['opening_death_in_scope'] = bool(item['opening'] and matches_role(victim, victim_side))
                if item['opening_death_in_scope']:
                    item['review_tick'] = max(rnd['live_tick'], kill['tick'] - DEATH_REVIEW_SECONDS * TICK_RATE)
                    item['trade_observable'] = bool(killer and victim and
                        kill['tick'] + TRADE_SECONDS * TICK_RATE <= rnd['end_tick'])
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
            'rounds': round_summary, 'evidence': evidence, 'trade_seconds': TRADE_SECONDS, 'tick_rate': TICK_RATE,
            'formations': formations, 'clutches': clutches, 'economy_rounds': economy_rounds,
            'first_contacts': contacts,
            'replay_rounds': sorted(frames), 'assists_available': assists_available}
