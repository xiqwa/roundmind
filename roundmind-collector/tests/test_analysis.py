import gzip
import hashlib
import json
import os
import sqlite3
from pathlib import Path
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

pytest.importorskip('demoparser2')

from collector import analysis_web
from collector.demo import GUNS, summarize
from collector.utility import link_projectiles, summarize_utility

MIRAGE = Path(__file__).resolve().parents[2] / 'demos' / 'test_demo.dem'
if not MIRAGE.is_file():
    MIRAGE = (Path(__file__).resolve().parents[2] / 'RoundMind_V4.2_整理'
              / 'P02 Demo解析与统一数据底座' / 'demos' / 'test_demo.dem')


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


def test_review_notes_survive_client_restart(monkeypatch, tmp_path):
    monkeypatch.setattr(analysis_web, 'CACHE', tmp_path / 'analysis')
    path = f"/api/analysis/{'a' * 64}/review/12"
    record = {'note': '练习急停后复查', 'stage': 'planned'}
    kill = {'id': 12, 'round': 1, 'tick': 100, 'weapon': 'ak47'}
    monkeypatch.setattr(analysis_web, 'load_match', lambda digest: {'kills': [kill]})
    with TestClient(analysis_web.app, base_url='http://localhost') as client:
        assert client.get(path).json() is None
        assert client.put(path, json=record).json() == record
        assert client.put(path, json={**record, 'stage': 'invalid'}).status_code == 422
    with TestClient(analysis_web.app, base_url='http://localhost') as client:
        assert client.get(path).json() == record
        assert client.get(path.replace('/12', '/13')).json() is None
        assert client.get(path.rsplit('/', 1)[0]).json() == [{'kill': kill, **record}]


def test_legacy_cache_still_opens_without_implying_zero_utility(monkeypatch, tmp_path):
    monkeypatch.setattr(analysis_web, 'CACHE', tmp_path)
    digest = 'a' * 64
    with gzip.open(tmp_path / f'v1-{digest}.json.gz', 'wt', encoding='utf-8') as stream:
        json.dump(dict(schema_version=1, map='de_inferno', players=[], rounds=[], kills=[], damage=[], shots=[]),
                  stream)
    with TestClient(analysis_web.app, base_url='http://localhost') as client:
        base = f'/api/analysis/{digest}'
        overview = client.get(f'{base}/overview').json()
        assert overview['map'] == 'de_inferno'
        assert overview['replay_rounds'] == []
        assert client.get(f'{base}/replay/1').status_code == 404
        assert client.get(f'{base}/utility').json() == {'available': False, 'trajectory_status': None, 'stats': []}
        assert client.get(f'{base}/utility/trajectories/1').status_code == 404


@pytest.mark.parametrize('payload', [b'not a demo', b'PBDEMS2\0', b'PBDEMS2\0' + b'\xff' * 20])
def test_upload_rejects_invalid_demo_without_cache(monkeypatch, tmp_path, payload):
    monkeypatch.setattr(analysis_web, 'CACHE', tmp_path)
    with TestClient(analysis_web.app, base_url='http://localhost') as client:
        response = client.post('/api/analysis', content=payload,
                               headers={'Content-Type': 'application/octet-stream'})
        assert response.status_code == 422
    assert list(tmp_path.iterdir()) == []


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
        assert quality['schema_version'] == 4 and quality['objective_and_economy_available']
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
        assert {e['kind'] for e in events} == {'shots', 'damage', 'kills', 'utility'}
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
        assert len(match['rounds']) == 23 and match['schema_version'] == 4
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
