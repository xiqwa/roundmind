import hashlib
import json
import sys
from copy import deepcopy

import pytest

from collector import analysis_web, professional, replay


ROSTER = [str(76561198000000000 + index) for index in range(10)]


def test_scene_flash_intervals_and_missing_duration():
    _, match = sample('1')
    kill = match['kills'][0]
    assert professional.scene_flashes(match, kill)['actor'] == 'unknown'
    match['utility'] = [{'id': 1, 'round': 1, 'tick': 1290, 'type': 'flashbang',
                         'action': 'blind', 'victim_id': kill['actor_id'], 'blind_seconds': 1}]
    assert professional.scene_flashes(match, kill) == {'actor': 'active', 'victim': 'no_overlap'}
    assert professional.scene_flashes(match, {**kill, 'tick': 1354})['actor'] == 'no_overlap'
    match['utility'][0]['blind_seconds'] = None
    assert professional.scene_flashes(match, kill)['actor'] == 'unknown'
    match['utility'][0]['round'] = 2
    assert professional.scene_flashes(match, kill)['actor'] == 'no_overlap'


def test_scene_population_requires_complete_exact_tick(tmp_path, monkeypatch):
    states = [[pid, 'T' if index < 5 else 'CT', index != 0] for index, pid in enumerate(ROSTER)]
    monkeypatch.setattr(professional, 'read_frames', lambda path, wanted: {1: {100: states}})
    assert professional.scene_population(tmp_path, '1' * 64, 1, 100) == {'T': 4, 'CT': 5}
    assert professional.scene_population(tmp_path, '1' * 64, 1, 101) is None
    states.pop()
    assert professional.scene_population(tmp_path, '1' * 64, 1, 100) is None


def test_population_batch_reads_round_once(tmp_path, monkeypatch):
    states = [[pid, 'T' if index < 5 else 'CT', index != 0] for index, pid in enumerate(ROSTER)]
    calls = []
    def read(path, wanted):
        calls.append(wanted)
        return {1: {100: states, 200: states}}
    monkeypatch.setattr(professional, 'read_frames', read)
    result = professional.scene_populations(tmp_path, '1' * 64, 1, {100, 200, 300})
    assert calls == [{1: {100, 200, 300}}]
    assert result == {100: {'T': 4, 'CT': 5}, 200: {'T': 4, 'CT': 5}}


def sample(key, actor=0, shift=0, patch='14141'):
    players = {pid: 'T' if index < 5 else 'CT' for index, pid in enumerate(ROSTER)}
    swapped = {pid: 'CT' if side == 'T' else 'T' for pid, side in players.items()}
    match = {
        'map': 'de_inferno', 'header': {'patch_version': patch},
        'players': [{'id': pid, 'name': f'player{index}'} for index, pid in enumerate(ROSTER)],
        'rounds': [{'number': 1, 'players': players, 'winner_side': 'T', 'opening_kill': 1},
                   {'number': 2, 'players': swapped, 'winner_side': 'CT', 'opening_kill': None}],
        'kills': [{'id': 1, 'round': 1, 'tick': 1300, 'side': 'T', 'enemy': True, 'weapon': 'ak47',
                   'actor_id': ROSTER[actor], 'victim_id': ROSTER[5],
                   'position': [shift, 0, 0], 'victim_position': [shift, 300, 0]}],
    }
    manifest = {
        'source_match_id': str(int(key, 16)), 'sha256': key * 64,
        'match_url': f'https://www.hltv.org/matches/{int(key, 16)}/test-match',
        'map': match['map'], 'played_on': '2026-10-11', 'team_rank_on': '2026-10-05',
        'team_rank_url': 'https://www.hltv.org/ranking/teams/2026/october/5/8947',
        'demo_source_url': 'https://example.com/test.dem',
        'rights': {'scope': 'local_analysis', 'evidence_url': 'https://example.com/rights',
                   'attestation': 'Fictional evidence for unit tests only'},
        'teams': [{'name': 'A', 'rank': 2, 'score': 2, 'players': ROSTER[:5]},
                  {'name': 'B', 'rank': 3, 'score': 0, 'players': ROSTER[5:]}],
    }
    return manifest, match


def test_register_rejects_bad_evidence_and_match(tmp_path):
    db = tmp_path / 'professional.sqlite3'
    manifest, match = sample('1')
    invalid = deepcopy(manifest)
    invalid['team_rank_on'] = '2026-10-12'
    with pytest.raises(ValueError, match='排名'):
        professional.register(db, invalid, match, [1, 2])
    invalid = deepcopy(manifest)
    invalid['teams'][0]['rank'] = 21
    with pytest.raises(ValueError, match='前 20'):
        professional.register(db, invalid, match, [1, 2])
    invalid = deepcopy(manifest)
    invalid['rights']['attestation'] = ''
    with pytest.raises(ValueError, match='授权'):
        professional.register(db, invalid, match, [1, 2])
    wrong_match = deepcopy(match)
    wrong_match['rounds'][1]['winner_side'] = 'T'
    with pytest.raises(ValueError, match='比分'):
        professional.register(db, manifest, wrong_match, [1, 2])
    with pytest.raises(ValueError, match='回放采样'):
        professional.register(db, manifest, match, [1])
    assert not db.exists()
    assert professional.register(db, manifest, match, [1, 2]) == 1
    assert professional.register(db, manifest, match, [1, 2]) == 1
    with pytest.raises(ValueError, match='占用'):
        professional.register(db, {**manifest, 'sha256': '2' * 64}, match, [1, 2])
    with pytest.raises(ValueError, match='占用'):
        professional.register(db, {**manifest, 'source_match_id': '9',
                                   'match_url': 'https://www.hltv.org/matches/9/other'}, match, [1, 2])


def test_match_context_rank_version_and_removal(tmp_path):
    db = tmp_path / 'professional.sqlite3'
    _, query = sample('0')
    kill = query['kills'][0]
    available = lambda key: [1] if key != '6' * 64 else []
    assert professional.compare(db, '0' * 64, query, kill, available=available)['status'] == 'no_catalog'
    for key, actor, shift, patch in [('1', 0, 100, '14141'), ('2', 1, 150, '14141'),
                                     ('3', 1, 180, '14141'), ('4', 2, 510, '14141'),
                                     ('5', 3, 5, '14200'), ('6', 4, 2, '14141')]:
        manifest, match = sample(key, actor, shift, patch)
        if key in ('2', '3'):
            manifest['player_ranks'] = {ROSTER[actor]: {'rank': 1, 'year': 2025,
                                                       'url': 'https://www.hltv.org/news/1/test'}}
        professional.register(db, manifest, match, [1, 2])
    result = professional.compare(db, '0' * 64, query, kill, available=available)
    assert [scene['digest'][0] for scene in result['scenes']] == ['2', '1', '5']
    assert result['scenes'][0]['player_rank']['rank'] == 1
    assert result['scenes'][0]['player_id'] == ROSTER[1]
    assert [result['scenes'][0][key] for key in ('team_rank', 'opponent_rank')] == [2, 3]
    assert result['scenes'][0]['target_gap'] == 150
    assert result['scenes'][-1]['version'] == 'different'
    assert professional.compare(db, '2' * 64, query, kill, available=available)['scenes'][0]['digest'] == '3' * 64
    assert professional.compare(db, '0' * 64, query, {**kill, 'weapon': 'awp'},
                                available=available)['status'] == 'no_similar_scenes'
    assert professional.compare(db, '0' * 64, query, {**kill, 'victim_position': None},
                                available=available)['status'] == 'unsupported_scene'
    assert professional.remove(db, '2' * 64)
    assert not professional.remove(db, '2' * 64)
    assert professional.compare(db, '0' * 64, query, kill, available=available)['scenes'][0]['digest'] == '3' * 64
    assert professional.compare(db, '0' * 64, {**query, 'map': 'de_mirage'}, kill,
                                available=available)['status'] == 'no_map_samples'


@pytest.mark.parametrize('position', [None, [0, None, 1], [0, float('nan'), 1],
                                     [0, float('inf'), 1], [0, '1', 2], [False, 1, 2], [1, 2]])
def test_incomplete_coordinates_are_excluded(tmp_path, position):
    manifest, match = sample('1')
    valid = deepcopy(match['kills'][0])
    valid['id'] = 2
    match['kills'][0]['victim_position'] = position
    match['kills'].append(valid)
    db = tmp_path / 'professional.sqlite3'
    assert professional.register(db, manifest, match, [1, 2]) == 1
    result = professional.compare(db, '0' * 64, match, match['kills'][0], available=lambda key: [1, 2])
    assert result == {'status': 'unsupported_scene', 'scenes': []}
    result = professional.compare(db, '0' * 64, match, valid, available=lambda key: [1, 2])
    assert result['status'] == 'ok'
    assert result['scenes'][0]['kill_id'] == 2


def test_patch_filter_excludes_unknown_and_different_versions(tmp_path):
    db = tmp_path / 'professional.sqlite3'
    _, query = sample('0')
    for key, patch in [('1', '14141'), ('2', '14200'), ('3', None)]:
        manifest, match = sample(key, actor=int(key), patch=patch)
        professional.register(db, manifest, match, [1, 2])
    result = professional.compare(db, '0' * 64, query, query['kills'][0],
                                  available=lambda key: [1, 2], same_patch=True)
    assert [scene['digest'] for scene in result['scenes']] == ['1' * 64]
    query['header'] = {}
    result = professional.compare(db, '0' * 64, query, query['kills'][0],
                                  available=lambda key: [1, 2], same_patch=True)
    assert result['status'] == 'missing_patch'


def test_population_filter_runs_before_selection(tmp_path):
    db = tmp_path / 'professional.sqlite3'
    _, query = sample('0')
    for key, shift in [('1', 0), ('2', 100)]:
        manifest, match = sample(key, shift=shift)
        professional.register(db, manifest, match, [1, 2])
    def population(key, number, tick):
        return {'T': 3 if key == '1' * 64 else 4, 'CT': 5}
    result = professional.compare(db, '0' * 64, query, query['kills'][0],
                                  available=lambda key: [1, 2], population_at=population, limit=1)
    assert result['scenes'][0]['digest'] == '2' * 64
    result = professional.compare(db, '0' * 64, query, query['kills'][0],
                                  available=lambda key: [1, 2], population_at=lambda *args: None)
    assert result['status'] == 'missing_population'


def test_conflicting_player_rank_rolls_back_import(tmp_path):
    db = tmp_path / 'professional.sqlite3'
    first, match = sample('1')
    first['player_ranks'] = {ROSTER[0]: {'year': 2025, 'rank': 1,
                                        'url': 'https://www.hltv.org/news/1/test'}}
    professional.register(db, first, match, [1, 2])
    second, _ = sample('2')
    second['player_ranks'] = deepcopy(first['player_ranks'])
    second['player_ranks'][ROSTER[0]]['rank'] = 20
    with pytest.raises(ValueError, match='排名.*冲突'):
        professional.register(db, second, match, [1, 2])
    assert not professional.remove(db, second['sha256'])
    result = professional.compare(db, '0' * 64, match, match['kills'][0], available=lambda key: [1, 2])
    assert result['scenes'][0]['player_rank']['rank'] == 1
    second['player_ranks'][ROSTER[0]]['year'] = 2024
    assert professional.register(db, second, match, [1, 2]) == 1


def test_cli_parses_the_verified_file_snapshot(tmp_path, monkeypatch):
    manifest, match = sample('1')
    demo = tmp_path / 'test.dem'
    manifest_path = tmp_path / 'test.json'
    data = b'fixture for the importer; parser tested separately'
    demo.write_bytes(data)
    manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
    cache = tmp_path / 'analysis'
    monkeypatch.setattr(analysis_web, 'CACHE', cache)
    monkeypatch.setattr(replay, 'replay_rounds', lambda path: [1, 2])
    monkeypatch.setattr(sys, 'argv', ['professional', 'import', str(demo), str(manifest_path)])
    calls = []

    def analyze(staged, digest):
        demo.write_bytes(b'replaced after hashing')
        assert staged.read_bytes() == data
        assert digest == manifest['sha256']
        calls.append(staged)
        return match, False

    monkeypatch.setattr(analysis_web, 'analyze', analyze)
    with pytest.raises(SystemExit) as error:
        professional.main()
    assert error.value.code == 2
    assert not calls and not list(cache.glob('*.dem'))
    assert not (tmp_path / 'professional.sqlite3').exists()
    manifest['sha256'] = hashlib.sha256(data).hexdigest()
    manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
    professional.main()
    assert len(calls) == 1 and not calls[0].exists()
    assert (tmp_path / 'professional.sqlite3').is_file()
