import gzip
import json
from zipfile import ZipFile

import pytest

pytest.importorskip('demoparser2')

from collector.combat import combat_report, _first_contact_sample


def test_first_contact_keeps_survivors_and_separates_incomplete_windows():
    roster = {str(i): 'T' for i in range(5)}
    rnd = dict(players=roster, live_tick=0, end_tick=500)
    states = [[pid, 'T', True, int(pid)*501, 0, 0] for pid in roster]
    hits = [dict(tick=99, weapon='hegrenade'), dict(tick=100, weapon='ak47')]
    sample = _first_contact_sample('0', rnd, hits, {92: states}, [])
    assert (sample['support'], sample['distance'], sample['outcome']) == ('far', 501, 'survived')
    states[1][3] = 500
    assert _first_contact_sample('0', rnd, hits, {99: states}, [{'tick': 420, 'victim_id': '0'}])['outcome'] == 'died'
    assert _first_contact_sample('0', rnd, hits, {99: states}, [])['support'] == 'near'
    sample = _first_contact_sample('0', {**rnd, 'end_tick': 419}, hits, {99: states[:-1]}, [])
    assert sample['support'] == sample['outcome'] == 'unknown'
    assert _first_contact_sample('0', rnd, hits[:1], {}, []) is None


def test_death_information_separates_prior_recordings_from_death_tick(tmp_path):
    roster = {f't{i}': 'T' for i in range(5)} | {f'ct{i}': 'CT' for i in range(5)}
    rnd = dict(number=1, live_tick=100, end_tick=900, players=roster, winner_side='T', opening_kill=1)
    kill = dict(id=1, tick=700, round=1, enemy=True, weapon='ak47', actor_id='t0',
                side='T', victim_id='ct0', victim_side='CT', victim_position=[0, 0, 0])
    damage = [
        {**kill, 'id': 1, 'tick': 379, 'hp': 10, 'armor': 0},
        {**kill, 'id': 2, 'tick': 380, 'hp': 10, 'armor': 0},
        {**kill, 'id': 3, 'tick': 500, 'hp': 0, 'armor': 10,
         'actor_id': 'ct0', 'side': 'CT', 'victim_id': 't1', 'victim_side': 'T'},
        {**kill, 'id': 4, 'hp': 90, 'armor': 0},
    ]

    def flash(event_id, tick, duration):
        return dict(id=event_id, round=1, tick=tick, action='blind', relationship='enemy',
                    actor_id='t0', side='T', victim_id='ct0', blind_seconds=duration)

    def step(event_id, tick, side, position):
        return dict(id=event_id, round=1, tick=tick, kind='footstep', actor_id='t1',
                    side=side, walking=False, position=position)

    snapshots = [[pid, side, pid != 'ct1', 0, 0, 0, 0, 0, 100, 'ak47']
                 for pid, side in roster.items()]
    archive = tmp_path / 'replay.zip'
    with ZipFile(archive, 'w') as stream:
        payload = dict(frames=[[380, snapshots], [692, snapshots], [699, snapshots[:-1]]])
        stream.writestr('1.json.gz', gzip.compress(json.dumps(payload).encode()))
    match = dict(players=[{'id': pid, 'name': pid} for pid in roster], rounds=[rnd],
                 kills=[kill], damage=damage, shots=[], utility=[flash(1, 600, 2), flash(2, 699, 1 / 64),
                 flash(3, 700, 2), {**flash(4, 690, 1), 'relationship': 'team', 'side': 'CT', 'actor_id': 'ct1'},
                 {**flash(5, 692, 1), 'relationship': 'self', 'side': 'CT', 'actor_id': 'ct0'}],
                 footsteps=[step(1, 380, 'T', [3, 4, 12]), step(2, 381, 'T', [0, 5, 0]),
                 step(3, 380, 'CT', [0, 0, 0]), step(4, 700, 'T', [0, 0, 0])])

    evidence, = combat_report(match, archive, context=True, player='ct0')['evidence']
    information = evidence['death_context']['information']
    assert information['window_start_tick'] == 380
    assert information['population'] == {'tick': 692, 'allies': 4, 'opponents': 5}
    assert information['first_damage_received']['id'] == 2
    assert information['first_damage_dealt']['id'] == 3
    assert information['active_enemy_flash']['id'] == 1
    assert {event['id'] for event in information['active_flashes']} == {1, 4, 5}
    assert information['footsteps']['recorded'] == 2 and information['footsteps']['with_distance'] == 1
    assert information['footsteps']['closest'][0]['distance'] == 13
    del match['footsteps']
    evidence, = combat_report(match, archive, context=True, player='ct0')['evidence']
    assert evidence['death_context']['information']['footsteps'] is None


def test_combat_evidence_keeps_teams_across_swap_and_deduplicates_retaliation(tmp_path):
    a = [f'a{i}' for i in range(1, 6)]
    b = [f'b{i}' for i in range(1, 6)]
    first = dict.fromkeys(a, 'T') | dict.fromkeys(b, 'CT')
    swapped = {pid: 'CT' if side == 'T' else 'T' for pid, side in first.items()}
    conflicted = first | {'a5': 'CT', 'b5': 'T'}
    rounds = [
        dict(number=1, players=first, winner_side='T', live_tick=80, end_tick=500, opening_kill=1),
        dict(number=2, players=swapped, winner_side='CT', live_tick=600, end_tick=900, opening_kill=None),
        dict(number=3, players=conflicted, winner_side='CT', live_tick=1000, end_tick=1200, opening_kill=None),
    ]

    def kill(event_id, tick, actor, victim, assister=None):
        return dict(id=event_id, tick=tick, round=1, enemy=True, weapon='ak47', actor_id=actor, side=first[actor],
                    victim_id=victim, victim_side=first[victim], victim_position=[0, 0, 0],
                    assister_id=assister, assister_side=first.get(assister), flash_assist=bool(assister))

    def blind(event_id, tick, actor, seconds):
        return dict(id=event_id, tick=tick, round=1, action='blind', relationship='enemy',
                    actor_id=actor, side='T', victim_id='b1', blind_seconds=seconds)

    kills = [kill(1, 100, 'b1', 'a1'), kill(2, 120, 'b1', 'a2'), kill(3, 420, 'a3', 'b1', 'a4')]
    flashes = [blind(1, 300, 'a2', 1), blind(2, 419, 'a4', 1), blind(3, 420, 'a3', 1)]
    match = {'players': [{'id': pid, 'name': pid} for pid in a + b], 'rounds': rounds,
             'kills': kills, 'utility': flashes}
    observed = [['a3', 'T', True, 3, 4, 12], ['a4', 'T', True, 100, 0, 0]]
    only_dead = [[pid, 'CT', False, None, None, None] for pid in b]
    end = [[pid, first[pid], pid in {'a3', 'a4'}, None, None, None] for pid in a + b]
    archive = tmp_path / 'replay.zip'
    with ZipFile(archive, 'w') as stream:
        payload = dict(frames=[[100, observed], [420, only_dead], [500, end]])
        stream.writestr('1.json.gz', gzip.compress(json.dumps(payload).encode()))

    report = combat_report(match, archive)
    assert report['team_identity']['mapped_rounds'] == 2
    assert report['rounds'][1]['winner_team'] == 'A'  # The original T team is now CT.
    assert report['rounds'][2]['winner_team'] is None
    team_a, team_b = report['teams']
    assert (team_a['wins'], team_a['rounds'], team_b['wins']) == (2, 2, 0)
    assert (team_a['eligible_deaths'], team_a['avenged_deaths'], team_a['trade_kills']) == (2, 2, 1)
    first_death, second_death, retaliating = report['evidence']
    assert first_death['position'] == {'status': 'sampled', 'player_id': 'a3', 'distance': 13, 'height': 12}
    assert first_death['trade']['tick'] == 420  # The five-second bound is inclusive.
    assert second_death['position'] == {'status': 'unknown'}
    assert retaliating['position'] == {'status': 'none_alive'}
    assert retaliating['flash']['id'] == 2  # Excludes the shooter's flash and the expired one.
    assert (team_a['flash_assists'], team_a['flash_followup_kills']) == (1, 1)

    filtered = combat_report(match, archive, player='a1', side='T', team='A', round_number=1)
    player, = filtered['players']
    assert (player['opening_deaths'], player['avenged_deaths'], player['kast_pct']) == (1, 1, 100)
    assert filtered['teams'][0]['eligible_deaths'] == 2  # Team row retains the full roster.
    assert filtered['evidence'] == [first_death]
    player, = combat_report(match, archive, player='a5', round_number=1)['players']
    assert player['kast_pct'] == 0
    player, = combat_report(match, archive, player='a5')['players']
    assert player['kast_pct'] is None
