import gzip
import hashlib
import json
import os
import sqlite3
from pathlib import Path
from urllib.parse import quote
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

pytest.importorskip('demoparser2')

from collector import analysis_web
from collector.demo import GUNS, summarize
from collector.utility import link_projectiles, summarize_utility

MIRAGE = Path(__file__).resolve().parents[2] / 'demos' / 'test_demo.dem'


def test_metrics_keep_round_denominator_and_opening_identity():
    player = '76561198265366770'
    opponent = '76561198324843075'
    match = {
        'players': [{'id': player, 'name': 'Player'}, {'id': opponent, 'name': 'Opponent'}],
        'rounds': [{'number': 1, 'players': {player: 'T', opponent: 'CT'}, 'opening_kill': 1},
                   {'number': 2, 'players': {player: 'CT', opponent: 'T'}, 'opening_kill': 3}],
        'kills': [
            dict(id=1, round=1, actor_id=player, side='T', victim_id=opponent, victim_side='CT',
                 enemy=True, weapon='ak47', headshot=True),
            dict(id=2, round=1, actor_id=player, side='T', victim_id=opponent, victim_side='CT',
                 enemy=True, weapon='awp', headshot=False),
            dict(id=3, round=2, actor_id=opponent, side='T', victim_id=player, victim_side='CT',
                 enemy=True, weapon='ak47', headshot=False),
        ],
        'damage': [dict(round=1, actor_id=player, side='T', enemy=True, weapon='ak47', hp=80, hitgroup='head'),
                   dict(round=1, actor_id=player, side='T', enemy=False, weapon='ak47', hp=20, hitgroup='chest')],
        'shots': [dict(round=1, actor_id=player, side='T', weapon='ak47', speed=10),
                  dict(round=1, actor_id=player, side='T', weapon='ak47', speed=None)],
    }
    row, = summarize(match, player)
    assert (row['kd'], row['adr'], row['hs_pct']) == (2, 40, 50)
    assert (row['opening_kills'], row['opening_deaths']) == (1, 1)
    assert (row['shots'], row['speed_samples'], row['avg_shot_speed']) == (2, 1, 10)
    assert row['hitgroups'] == {'head': 1}
    row, = summarize(match, player, 'awp', 'T', 1)
    assert (row['rounds'], row['kills'], row['deaths'], row['opening_kills']) == (1, 1, 0, 0)
    assert row['kd'] is None


def test_projectile_link_uses_lifetime_and_leaves_ambiguous_launches_unlinked():
    actor = '76561198265366770'
    flash = dict(round=1, type='flashbang', actor_id=actor, entity_id=123)
    fire = {**flash, 'type': 'fire'}
    tracks = [{**flash, 'id': 1, 'samples': [[105, 1, 2, 3], [106, 1, 2, 4]]},
              {**flash, 'id': 2, 'samples': [[205, 1, 2, 3], [206, 1, 2, 4]]},
              {**fire, 'id': 3, 'samples': [[205, 1, 2, 3], [206, 1, 2, 4]]}]
    events = [
        {**flash, 'id': 1, 'tick': 100, 'action': 'throw'},
        {**flash, 'id': 2, 'tick': 101, 'action': 'throw'},
        {**flash, 'id': 3, 'tick': 207, 'action': 'detonate'},
        {**fire, 'id': 4, 'tick': 207, 'action': 'start'},
    ]
    link_projectiles(events, tracks)
    assert [event.get('projectile_id') for event in events] == [None, None, 2, None]
    assert events[2]['projectile_link'] == 'entity'


def test_personal_baseline_excludes_current_and_other_maps_and_pools_counts(monkeypatch):
    digests = [char * 64 for char in 'abcd']
    samples = dict(zip(digests, [('de_inferno', 10), ('de_inferno', 1),
                                 ('de_inferno', 3), ('de_mirage', 9)]))
    monkeypatch.setattr(analysis_web, 'load_match', lambda digest: dict(zip(('map', 'size'), samples[digest])))
    monkeypatch.setattr(analysis_web, 'imported_name', lambda digest: digest)
    monkeypatch.setattr(analysis_web, 'summarize', lambda m, *args: [
        dict(rounds=m['size'], hp=100, kills=m['size'], deaths=1, headshots=1)])
    result = analysis_web.player_history('7' * 17, digests + [digests[1]], digests[0])
    assert result['personal_baseline'] == dict(matches=2, rounds=4, adr=50, kd=2, hs_pct=50)


def test_review_notes_survive_client_restart(monkeypatch, tmp_path):
    monkeypatch.setattr(analysis_web, 'CACHE', tmp_path / 'analysis')
    path = f"/api/analysis/{'a' * 64}/review/12"
    record = {'note': '练习急停后复查', 'stage': 'planned'}
    kill = {'id': 12, 'round': 1, 'tick': 100, 'weapon': 'ak47'}
    monkeypatch.setattr(analysis_web, 'load_match', lambda digest: {'kills': [kill]})
    with TestClient(analysis_web.app, base_url='http://localhost') as client:
        assert client.get(path).json() is None
        assert client.put(path, json=record).json() == record
        assert client.put(path.replace('/12', '/13'), json=record).status_code == 404
        assert client.put(path, json={**record, 'stage': 'invalid'}).status_code == 422
    with TestClient(analysis_web.app, base_url='http://localhost') as client:
        assert client.get(path).json() == record
        assert client.get(path.replace('/12', '/13')).json() is None
        assert client.get(path.rsplit('/', 1)[0]).json() == [{'kill': kill, **record}]


def test_role_baseline_uses_only_reviewed_other_players_on_same_side_and_map(monkeypatch, tmp_path):
    monkeypatch.setattr(analysis_web, 'CACHE', tmp_path / 'analysis')
    a, b, c = (letter * 64 for letter in 'abc')
    roster = {'me': 'T', 'other': 'T', 'third': 'CT'}
    monkeypatch.setattr(analysis_web, 'load_match', lambda key: {
        'map': 'mirage' if key == c else 'inferno', 'rounds': [{'players': roster}]})
    monkeypatch.setattr(analysis_web, 'summarize', lambda match, weapon, side: [
        dict(id=pid, hp=120, rounds=2, headshots=1, kills=2, deaths=1) for pid in roster])
    with TestClient(analysis_web.app, base_url='http://localhost') as client:
        for key, pid in [(a, 'me'), (a, 'other'), (b, 'me'), (b, 'other'), (c, 'other')]:
            assert client.put(f'/api/analysis/{key}/roles/{pid}', json={'role': 'awp', 'side': 'T'}).is_success
        url = f'/api/analysis/{a}/role-baseline'
        params = {'player': 'me', 'side': 'T', 'match_id': [a, b, b, c]}
        assert client.get(url, params=params).json() == dict(role='awp', source='manual', samples=1,
            players=1, matches=1, rounds=2, kd=2, adr=60, hs_pct=50)
        assert client.put(f'/api/analysis/{b}/roles/third', json={'role': 'awp', 'side': 'T'}).status_code == 404
        assert client.put(f'/api/analysis/{a}/roles/me', json={'role': None, 'side': 'T'}).is_success
        assert client.get(url, params=params).json()['role'] is None


def test_legacy_cache_still_opens_without_implying_zero_utility(monkeypatch, tmp_path):
    monkeypatch.setattr(analysis_web, 'CACHE', tmp_path)
    digest = 'a' * 64
    with gzip.open(tmp_path / f'v1-{digest}.json.gz', 'wt', encoding='utf-8') as stream:
        json.dump(dict(schema_version=1, map='de_inferno', players=[],
                       rounds=[dict(number=1, live_tick=100, end_tick=150, players={}, opening_kill=1)],
                       kills=[dict(id=1, round=1, tick=123, weapon='ak47', actor_id='a', victim_id='b',
                                  side='T', victim_side='CT', enemy=True)], damage=[], shots=[]),
                  stream)
    with TestClient(analysis_web.app, base_url='http://localhost') as client:
        base = f'/api/analysis/{digest}'
        overview = client.get(f'{base}/overview').json()
        assert overview['map'] == 'de_inferno'
        assert overview['replay_rounds'] == []
        assert client.get(f'{base}/replay/1').status_code == 404
        assert client.get(f'{base}/utility').json() == {'available': False, 'trajectory_status': None, 'stats': []}
        assert client.get(f'{base}/utility/trajectories/1').status_code == 404
        payload = {'round': 1, 'frames': [[123, []]]}
        with ZipFile(tmp_path / f'replay-v1-{digest}.zip', 'w') as archive:
            archive.writestr('1.json.gz', gzip.compress(json.dumps(payload).encode()))
        assert client.get(f'{base}/overview').json()['replay_rounds'] == [1]
        event, = client.get(f'{base}/timeline', params={'focus': 'key'}).json()['rounds'][0]['events']
        frame, = client.get(f'{base}/replay/{event["round"]}').json()['frames']
        assert event['opening'] and frame[0] == event['tick'] == 123


def test_new_analysis_cannot_reuse_old_frames_after_failed_sampling(monkeypatch, tmp_path):
    monkeypatch.setattr(analysis_web, 'CACHE', tmp_path)
    digest = 'b' * 64
    old = analysis_web.replay_path(tmp_path, digest)
    old.write_bytes(b'previous generation')
    (tmp_path / f'replay-v1-{digest}.zip').touch()
    monkeypatch.setattr(analysis_web, 'parse_demo', lambda path: {'parser_version': 'test'})
    monkeypatch.setattr(analysis_web, 'build_replay', lambda *args: None)
    match, cached = analysis_web.analyze(tmp_path / 'example.dem', digest)
    assert not cached and analysis_web.load_match(digest) == match
    assert not analysis_web.readable_replay_path(tmp_path, digest).exists()


@pytest.mark.parametrize('payload', [b'not a demo', b'PBDEMS2\0', b'PBDEMS2\0' + b'\xff' * 20])
def test_upload_rejects_invalid_demo_without_cache(monkeypatch, tmp_path, payload):
    monkeypatch.setattr(analysis_web, 'CACHE', tmp_path)
    with TestClient(analysis_web.app, base_url='http://localhost') as client:
        response = client.post('/api/analysis', content=payload,
                               headers={'Content-Type': 'application/octet-stream'})
        assert response.status_code == 422
    assert list(tmp_path.iterdir()) == []


def test_content_type_parameters_reach_the_parser_instead_of_415(monkeypatch, tmp_path):
    monkeypatch.setattr(analysis_web, 'CACHE', tmp_path)
    with TestClient(analysis_web.app, base_url='http://localhost') as client:
        assert client.post('/api/analysis', content=b'nope',
                           headers={'Content-Type': 'text/plain'}).status_code == 415
        # Same media type with parameters must pass the guard and be parsed (and fail as a demo).
        assert client.post('/api/analysis', content=b'nope',
                           headers={'Content-Type': 'application/octet-stream; charset=binary'}
                           ).status_code == 422
        digest = 'd' * 64
        assert client.put(f'/api/analysis/{digest}/roles/76561198265366770',
                          headers={'Content-Type': 'application/json; charset=utf-8'},
                          json={'side': 'T', 'role': None}).status_code == 404


def test_upload_filename_can_be_corrected(monkeypatch, tmp_path):
    monkeypatch.setattr(analysis_web, 'CACHE', tmp_path)
    key = 'c' * 64
    analysis_web.remember_filename(key, quote('第一次.dem'))
    assert analysis_web.imported_name(key) == '第一次.dem'
    # Re-importing the same bytes under another name must win, and keep no path parts.
    analysis_web.remember_filename(key, quote('..\\..\\第二次.dem'))
    assert analysis_web.imported_name(key) == '第二次.dem'
    analysis_web.remember_filename(key, quote('not-a-demo.txt'))
    assert analysis_web.imported_name(key) == '第二次.dem'


@pytest.mark.skipif(not MIRAGE.is_file(), reason='local Mirage demo unavailable')
def test_real_mirage_upload_and_cache(monkeypatch, tmp_path):
    monkeypatch.setattr(analysis_web, 'CACHE', tmp_path)
    with TestClient(analysis_web.app, base_url='http://localhost') as client:
        assert client.get('/').status_code == 200
        def upload():
            with MIRAGE.open('rb') as file:
                return client.post('/api/analysis', content=iter(lambda: file.read(1024 * 1024), b''),
                                   headers={'Content-Type': 'application/octet-stream',
                                            'X-RoundMind-Filename': quote('回放样例.dem')})
        response = upload()
        assert response.status_code == 200, response.text
        result = response.json()
        assert result['map'] == 'de_mirage'
        assert result['filename'] == '回放样例.dem'
        assert len(result['rounds']) == 9  # The tenth round has no freeze-end event.
        assert len(result['players']) == 10
        assert not result['cached']
        assert result['replay_rounds'] == list(range(1, 10))
        archive = analysis_web.replay_path(tmp_path, result['id'])
        archive.unlink()
        rebuilt = upload().json()
        assert rebuilt['cached'] and rebuilt['replay_rounds'] == result['replay_rounds']
        legacy = tmp_path / f"v1-{result['id']}.json.gz"
        legacy.write_bytes(analysis_web.cache_path(result['id']).read_bytes())
        corrupt = tmp_path / f"v1-{'f' * 64}.json.gz"
        corrupt.write_bytes(b'corrupt')
        library = client.get('/api/matches').json()
        card, = library['matches']
        assert library['unreadable'] == 1
        assert (card['id'], card['filename'], card['round_count']) == (result['id'], '回放样例.dem', 9)
        assert card['schema_version'] == result['schema_version']
        assert len(card['players']) == 10
        base = f'/api/analysis/{result["id"]}'
        quality = client.get(f'{base}/quality').json()
        assert quality['parser_status'] == 'current'
        assert quality['schema_version'] == 5 and quality['objective_and_economy_available']
        assert quality['footstep_events'] > 0
        assert quality['replay_rounds'] == list(range(1, 10))
        assert quality['fields']['kills.assister_id']['total'] == 62
        match = client.get(f'{base}/events').json()
        assert len(match['economy']['1']) == 10
        throws = client.get(f'{base}/utility/throws', params={'limit': 2}).json()
        assert throws['total'] > len(throws['rows']) == 2
        assert all(row['throw']['action'] == 'throw' for row in throws['rows'])
        coach = client.get(f'{base}/coach', params={'player': '76561198265366770'}).json()
        assert coach['mode'] == 'local_rules' and coach['cards']
        assert all(row['evidence']['victim_id'] == '76561198265366770' for row in coach['cards'])
        assert client.get('/api/professional/catalog').json() == {'matches': []}
        assert any(event['action'] == 'bomb_planted' for event in match['c4'])
        assert match['purchases'] and all(isinstance(event['actor_id'], str) for event in match['purchases'])
        objectives = client.get(f'{base}/timeline', params={'focus': 'c4'}).json()['rounds']
        assert sum(len(rnd['events']) for rnd in objectives) == len(match['c4'])
        key_rounds = client.get(f'{base}/timeline', params={'focus': 'key'}).json()['rounds']
        for rnd in key_rounds:
            expected = {(e['tick'], e['id'], 'c4') for e in match['c4']
                        if e['round'] == rnd['number'] and e['action'] in
                        ('bomb_planted', 'bomb_defused', 'bomb_exploded')}
            expected.update((e['tick'], e['id'], 'kills') for e in match['kills']
                            if e['round'] == rnd['number'] and e['id'] == rnd['opening_kill'])
            assert [(e['tick'], e['id'], e['kind']) for e in rnd['events']] == sorted(
                expected, key=lambda item: (item[0], item[2] == 'c4', item[1]))
        history = client.get('/api/player-history', params=[
            ('player', '76561198265366770'), ('match_id', result['id']), ('match_id', result['id'])
        ]).json()
        assert len(history['matches']) == 1 and history['matches'][0]['stats']['rounds'] == 9
        assert len(match['kills']) == 62
        assert '76561198265366770' in match['rounds'][0]['players']
        rows = client.get(f'{base}/stats', params={'player': '76561198265366770', 'side': 'T',
                                                 'round_number': 1, 'weapon': 'ak47'}).json()
        assert len(rows) == 1 and rows[0]['rounds'] == 1
        timeline = client.get(f'{base}/timeline', params={'round_number': 1}).json()['rounds']
        assert len(timeline) == 1
        events = timeline[0]['events']
        assert {'shots', 'damage', 'kills', 'utility'} <= {e['kind'] for e in events}
        assert [e for e in events if e['kind'] == 'c4'] == objectives[0]['events']
        assert [e['tick'] for e in events] == sorted(e['tick'] for e in events)
        opening = next(e for e in events if e['opening'])
        exact_tick = client.get(f'{base}/timeline', params={'round_number': 1,
                                'tick_from': opening['tick'], 'tick_to': opening['tick']}).json()['rounds'][0]['events']
        assert opening in exact_tick and {e['tick'] for e in exact_tick} == {opening['tick']}
        replay = client.get(f'{base}/replay/1')
        assert replay.headers['content-encoding'] == 'gzip'
        replay = replay.json()
        frames = dict(replay['frames'])
        assert list(frames) == sorted(frames)
        assert set(frames) <= set(range(replay['live_tick'], replay['end_tick'] + 1))
        assert len(frames[replay['live_tick']]) == 10
        assert all(state[0] in replay['players'] for state in frames[replay['live_tick']])
        assert opening['tick'] in frames
        assert any(e['id'] == opening['id'] and e['tick'] == opening['tick'] and e['kind'] == 'kills'
                   for e in replay['moments'])
        monkeypatch.setenv('ROUNDMIND_GEOMETRY', str(tmp_path / 'no-geometry'))
        geometry = client.get(f'{base}/position/{opening["id"]}').json()
        assert geometry['tick'] == opening['tick']
        assert geometry['status'] == 'missing_geometry'
        assert geometry['lines'] == []
        assert client.get(f'{base}/mesh').status_code == 404
        combat = client.get(f'{base}/combat', params={'round_number': 1}).json()
        assert combat['assists_available'] and combat['replay_rounds'] == [1]
        assert len(combat['teams']) == 2 and len(combat['players']) == 10
        assert sum(row['opening_kills'] for row in combat['teams']) == 1
        assert any(item['opening'] and item['kill']['tick'] == opening['tick'] for item in combat['evidence'])
        aim = client.get(f'{base}/aim', params={'shot_limit': 1}).json()
        gunplay = aim['weapons'][0]
        assert (gunplay['shots'], gunplay['damage_events'], gunplay['linked_damage'], gunplay['alias_damage']) == (1162, 197, 197, 41)
        assert aim['first_shot_total'] > len(aim['first_shots']) == 1
        assert aim['first_shots'][0]['shot']['kind'] == 'shots'
        assert len(aim['exchanges']) == 84
        assert sum(aim['distance_bands'].values()) == len(aim['exchanges'])
        assert all(exchange['distance_band'] == 'unknown' for exchange in aim['exchanges']
                   if exchange['distance'] is None)
        context = client.get(f'{base}/combat', params={'context': 'true', 'side': 'T'}).json()
        assert len(context['formations']) == 9
        assert all(shape['side'] == 'T' and shape['spread'] > 0 for shape in context['formations'])
        assert context['clutches']
        assert len(context['economy_rounds']) == 9
        assert all(entry['equipment'] == sum(wallet['equipment'] for wallet in entry['players'].values())
                   for entry in context['economy_rounds'])
        assert any(item['death_context']['last_shot'] for item in context['evidence'])
        assert all(1 <= len(episode['opponents']) <= 5 and episode['side'] == 'T'
                   for episode in context['clutches'])
        effects = client.get(f'{base}/effects/1').json()
        assert effects['available'] and effects['round'] == 1
        assert all(row['round'] == 1 for row in effects['effects'])
        assert client.get(f'{base}/effects/10').status_code == 404
        sequences = client.get(f'{base}/coordination').json()
        assert sequences['available']
        assert len(sequences['sequences']) == 4
        assert all(len(row['actors']) > 1 and row['evidence'] for row in sequences['sequences'])
        assert client.get(f'{base}/replay/10').status_code == 404
        for focus, player, side in [('opening_kills', opening['actor_id'], opening['side']),
                                    ('opening_deaths', opening['victim_id'], opening['victim_side'])]:
            params = {'round_number': 1, 'player': player, 'side': side, 'weapon': opening['weapon'], 'focus': focus}
            filtered = client.get(f'{base}/timeline', params=params).json()['rounds'][0]['events']
            assert filtered == [opening]
        flashes = client.get(f'{base}/utility', params={'utility_type': 'flashbang'}).json()
        row, = flashes['stats']
        assert flashes['available'] and flashes['trajectory_status'] == 'parsed'
        assert (row['throws'], row['effects'], row['enemy_blinds'], row['team_blinds'], row['self_blinds']) == (48, 48, 30, 24, 18)
        assert row['enemy_blind_duration_samples'] == 30
        timeline = client.get(f'{base}/timeline', params={'focus': 'utility', 'utility_type': 'flashbang'}).json()
        flashes = [e for rnd in timeline['rounds'] for e in rnd['events']]
        assert {e['action'] for e in flashes} == {'throw', 'detonate', 'blind'}
        blind = next(e for e in flashes if e.get('relationship') == 'enemy')
        detonation = next(e for e in flashes if e['action'] == 'detonate' and e['tick'] == blind['tick']
                          and e['entity_id'] == blind['entity_id'])
        assert blind['projectile_link'] == 'entity'
        assert blind['projectile_id'] == detonation['projectile_id']
        track = client.get(f'{base}/utility/trajectories/{blind["projectile_id"]}').json()
        assert track['actor_id'] == blind['actor_id'] and track['round'] == blind['round']
        assert track['samples'][0][0] < track['samples'][-1][0] < blind['tick']
        assert track['samples'] == sorted(track['samples'], key=lambda sample: sample[0])
        assert client.get(f'{base}/overview').json()['map'] == 'de_mirage'
        assert set(tmp_path.iterdir()) == {
            archive, analysis_web.cache_path(result['id']), legacy, corrupt,
            tmp_path / f"filename-{result['id']}.txt",
        }


def test_radar_only_serves_configured_layers(tmp_path, monkeypatch):
    monkeypatch.setenv('ROUNDMIND_MAPS', str(tmp_path))
    images = tmp_path / 'radars'
    images.mkdir()
    (images / 'de_test.png').write_bytes(b'upper')
    (images / 'de_test_lower.png').write_bytes(b'lower')
    metadata = {'de_test': {'pos_x': -1000, 'pos_y': 1000, 'scale': 2.5, 'verticalsections': {
        'default': {'AltitudeMin': '-495'}, 'lower': {'AltitudeMax': '-495'}}}}
    (tmp_path / 'map_data.json').write_text(json.dumps(metadata), encoding='utf-8')
    config, _ = analysis_web.radar_for('de_test')
    assert (config['pos_x'], config['pos_y'], config['scale']) == (-1000, 1000, 2.5)
    assert config['layers'][0]['z_min'] == config['layers'][1]['z_max'] == -495
    with TestClient(analysis_web.app, base_url='http://localhost') as client:
        assert client.get(config['layers'][1]['url']).content == b'lower'
        assert client.get('/api/maps/de_test/radar/unknown').status_code == 404


@pytest.mark.skipif(not os.getenv('ROUNDMIND_TEST_INFERNO'), reason='set path to local Inferno demo')
def test_real_inferno_rounds_and_metrics(monkeypatch, tmp_path):
    monkeypatch.setattr(analysis_web, 'CACHE', tmp_path / 'analysis')
    analysis_web.CACHE.mkdir()
    demo = Path(os.environ['ROUNDMIND_TEST_INFERNO'])
    with demo.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    match, cached = analysis_web.analyze(demo, digest)
    assert not cached
    assert match['map'] == 'de_inferno'
    assert len(match['players']) == 10
    assert len(match['rounds']) >= 13
    assert any(len(set(r['players'].get(p['id']) for r in match['rounds']) - {None}) == 2 for p in match['players'])
    stats = summarize(match)
    assert sum(p['kills'] for p in stats) == sum(k['enemy'] and k['actor_id'] is not None for k in match['kills'])
    assert sum(p['hp'] for p in stats) == sum(e['hp'] for e in match['damage'] if e['enemy'] and e['actor_id'])
    assert sum(p['speed_samples'] for p in stats) > 0
    assert match['trajectories']['status'] == 'parsed'
    assert match['trajectories']['tracks']
    assert sum(row['throws'] for row in summarize_utility(match)) > 0
    kill = next(k for k in match['kills'] if k['enemy'] and k['weapon'] in GUNS)
    base = f'/api/analysis/{digest}'
    with TestClient(analysis_web.app, base_url='http://localhost') as client:
        overview = client.get(f'{base}/overview').json()
        assert overview['replay_rounds'] == [rnd['number'] for rnd in match['rounds']]
        assert len(match['rounds']) == 23 and match['schema_version'] == 5
        aim = client.get(f'{base}/aim', params={'shot_speed': '100_plus', 'shot_limit': 5}).json()
        assert aim['first_shots'] and len(aim['first_shots']) <= 5
        assert all(row['shot']['speed'] >= 100 for row in aim['first_shots'])
        response = client.get(f'{base}/combat', params={'context': 'true'})
        assert response.status_code == 200, response.text
        combat = response.json()
        assert (combat['trade_seconds'], combat['tick_rate']) == (5, 64)
        openings = {item['kill']['round']: item for item in combat['evidence'] if item['opening_death_in_scope']}
        expected_openings = {rnd['number']: rnd['opening_kill'] for rnd in match['rounds']
                             if rnd['opening_kill'] is not None}
        assert expected_openings
        assert {number: item['kill']['id'] for number, item in openings.items()} == expected_openings
        raw_kills = {event['id']: event for event in match['kills']}
        rounds = {rnd['number']: rnd for rnd in match['rounds']}
        for number, item in openings.items():
            rnd = rounds[number]
            death = raw_kills[expected_openings[number]]
            assert item['kill']['tick'] == death['tick']
            assert item['review_tick'] == max(rnd['live_tick'], death['tick'] - 320)
            known = bool(death['actor_id'] and death['victim_id'])
            assert item['trade_observable'] is (known and rnd['end_tick'] - death['tick'] >= 320)
            candidates = [event for event in match['kills'] if known and event['enemy'] and
                          event['round'] == number and 0 < event['tick'] - death['tick'] <= 320 and
                          event['victim_id'] == death['actor_id'] and event['side'] == death['victim_side'] and
                          event['actor_id'] and event['actor_id'] != death['victim_id']]
            expected_trade = min(candidates, key=lambda event: (event['tick'], event['id']), default=None)
            assert item['trade'] == ({**expected_trade, 'kind': 'kills'} if expected_trade else None)
        information = [item['death_context']['information'] for item in combat['evidence']]
        assert any(info['footsteps']['closest'] for info in information)
        assert any(info['population'] for info in information)
        assert any(event['action'] == 'bomb_planted' for event in match['c4'])
        throws = client.get(f'{base}/utility/throws', params={'limit': 100}).json()['rows']
        eligible = [entry['throw'] for entry in throws if entry['trajectory_samples']]
        assert len(eligible) >= 2
        for event, site in zip(eligible, ('A', 'B')):
            assert client.put(f'{base}/inferno-lineups/{event["id"]}',
                              json={'site': site, 'label': f'{site} 验收标注'}).status_code == 200
        cards = client.get(f'{base}/inferno-lineups').json()
        assert {card['site'] for card in cards} == {'A', 'B'}
        assert all(client.get(f'{base}/utility/trajectories/{card["event"]["projectile_id"]}').json()['samples']
                   for card in cards)
        library = client.get('/api/inferno-lineups').json()
        assert library['unavailable'] == 0
        assert {card['site'] for card in library['cards']} == {'A', 'B'}
        assert all(card['match_id'] == digest and card['replay_available'] for card in library['cards'])
        with sqlite3.connect(analysis_web.CACHE.parent / 'review-notes.sqlite3') as db:
            db.execute('INSERT INTO inferno_lineups VALUES (?, ?, ?, ?)', ('e' * 64, 1, 'A', '缺少缓存'))
        assert client.get('/api/inferno-lineups').json()['unavailable'] == 1
        record = {'note': '复查交火前是否有队友补枪', 'stage': 'practiced'}
        assert client.put(f'{base}/review/{kill["id"]}', json=record).status_code == 200
    with TestClient(analysis_web.app, base_url='http://localhost') as client:
        saved, = client.get(f'{base}/review').json()
        assert saved == {'kill': kill, **record}
        replay = client.get(f'{base}/replay/{saved["kill"]["round"]}').json()
        assert any(event['kind'] == 'kills' and event['id'] == kill['id'] and event['tick'] == kill['tick']
                   for event in replay['moments'])
