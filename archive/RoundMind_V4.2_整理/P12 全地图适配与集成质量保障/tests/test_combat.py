import gzip
import json
from zipfile import ZipFile

import pytest

pytest.importorskip('demoparser2')

from collector.combat import combat_report


def test_combat_evidence_keeps_teams_across_swap_and_deduplicates_retaliation(tmp_path):
    a = [f'a{i}' for i in range(1, 6)]
    b = [f'b{i}' for i in range(1, 6)]
    first = dict.fromkeys(a, 'T') | dict.fromkeys(b, 'CT')
    swapped = {pid: 'CT' if side == 'T' else 'T' for pid, side in first.items()}
    conflicted = first | {'a5': 'CT', 'b5': 'T'}
    rounds = [
        dict(number=1, players=first, winner_side='T', end_tick=500, opening_kill=1),
        dict(number=2, players=swapped, winner_side='CT', end_tick=900, opening_kill=None),
        dict(number=3, players=conflicted, winner_side='CT', end_tick=1200, opening_kill=None),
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
