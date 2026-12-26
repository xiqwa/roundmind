"""Integration tests for the shared import cache and the report pages.

The point of these tests is the seam between the tactic report, the analysis
cache and the viewer bridge: one upload must produce everything the other pages
need, and an older cache must say so instead of inventing data.
"""
import gzip
import json
import re
from pathlib import Path
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

pytest.importorskip('demoparser2')

from collector import analysis_web

DIGEST = 'a' * 64


def sample_match(tactics=True):
    player, opponent = '76561198265366770', '76561198324843075'
    match = {
        'schema_version': 5,
        'map': 'de_mirage',
        'players': [{'id': player, 'name': 'Player'}, {'id': opponent, 'name': 'Opponent'}],
        'header': {'patch_version': '14197'},
        'rounds': [{'number': 1, 'players': {player: 'T', opponent: 'CT'}, 'opening_kill': 1,
                    'live_tick': 1000, 'end_tick': 4000, 'winner_side': 'T',
                    'start_tick': 0, 'end_reason': 'bomb_exploded'}],
        'kills': [dict(id=1, round=1, tick=2000, actor_id=player, side='T', victim_id=opponent,
                       victim_side='CT', enemy=True, weapon='ak47', headshot=True,
                       position=[1.0, 2.0, 3.0], victim_position=[4.0, 5.0, 6.0])],
        'damage': [], 'shots': [], 'utility': [], 'c4': [],
    }
    if tactics:
        match['tactics'] = {
            'version': analysis_web.TACTICS_VERSION,
            'map': 'de_mirage',
            'rounds': [{'number': 1, 'label': '默认展开 → 公寓 打 A · 46.5s 进点 · 3 人',
                        'opening': 'default', 'entry_seconds': 46.5}],
            'players': [{'id': player, 'name': 'Player', 'entries': 3, 'first_in': 1, 'late': 0,
                         'delay_median': 0.5, 'lanes': {'公寓': 3}, 'sites': {'A': 3}}],
            'summary': {'rounds': 1, 'executed_rounds': 1, 'split_rounds': 0,
                        'split_gap_median': None, 'rotations': 0, 'entry_seconds_median': 46.5,
                        'site_mix': {'A': 1}, 'opening': {'默认展开': 1}},
        }
    return match


@pytest.fixture()
def temp_cache(tmp_path, monkeypatch):
    """Point the app at an empty cache directory."""
    monkeypatch.setattr(analysis_web, 'CACHE', tmp_path)
    return tmp_path


def write_cache(cache, match, digest=DIGEST):
    with gzip.open(cache / f'v{match["schema_version"]}-{digest}.json.gz', 'wt', encoding='utf-8') as stream:
        json.dump(match, stream, ensure_ascii=False, separators=(',', ':'))


def test_cached_tactics_served_without_reupload(temp_cache):
    write_cache(temp_cache, sample_match())
    client = TestClient(analysis_web.app, base_url='http://localhost')

    response = client.get(f'/api/analysis/{DIGEST}/tactics')

    assert response.status_code == 200
    body = response.json()
    assert body['cached'] is True
    assert body['id'] == DIGEST
    assert body['map'] == 'de_mirage'
    assert body['summary']['executed_rounds'] == 1
    assert body['rounds'][0]['label'].startswith('默认展开')
    assert body['players'][0]['sites'] == {'A': 3}
    assert isinstance(body['replay_rounds'], list)
    assert isinstance(body['viewer_available'], bool)


def test_old_cache_without_tactics_returns_409(temp_cache):
    write_cache(temp_cache, sample_match(tactics=False))
    client = TestClient(analysis_web.app, base_url='http://localhost')

    response = client.get(f'/api/analysis/{DIGEST}/tactics')

    assert response.status_code == 409
    assert '重新导入' in response.json()['detail']


def test_tactics_route_rejects_bad_digest(temp_cache):
    client = TestClient(analysis_web.app, base_url='http://localhost')
    assert client.get('/api/analysis/not-a-digest/tactics').status_code == 404


def test_overview_reports_viewer_availability(temp_cache):
    write_cache(temp_cache, sample_match())
    client = TestClient(analysis_web.app, base_url='http://localhost')

    overview = client.get(f'/api/analysis/{DIGEST}/overview').json()

    assert 'viewer_available' in overview
    assert isinstance(overview['viewer_available'], bool)
    # The flag has to agree with the bundle actually present on this machine.
    pack = analysis_web.VIEWER_PACKS.get(overview['map'])
    if pack:
        expected = ((analysis_web.viewer_bridge.ROOT / 'Inferno.html').is_file()
                    and (analysis_web.viewer_bridge.ROOT / 'assets' / f'{pack}.rmin').is_file())
        assert overview['viewer_available'] is expected


def test_tactics_from_older_engine_is_rejected(temp_cache):
    """A report produced by an older rule set must not be served as current."""
    stale = sample_match()
    stale['tactics']['version'] = analysis_web.TACTICS_VERSION - 1
    write_cache(temp_cache, stale)
    client = TestClient(analysis_web.app, base_url='http://localhost')

    response = client.get(f'/api/analysis/{DIGEST}/tactics')

    assert response.status_code == 409
    assert '旧版' in response.json()['detail']


def test_reimport_upgrades_stale_tactics(tmp_path, monkeypatch):
    """Importing the same demo again recomputes the report and rewrites the cache."""
    monkeypatch.setattr(analysis_web, 'CACHE', tmp_path)
    stale = sample_match()
    stale['tactics']['version'] = analysis_web.TACTICS_VERSION - 1
    write_cache(tmp_path, stale)
    monkeypatch.setattr(analysis_web, 'parser_version', lambda: 'test-parser')
    monkeypatch.setattr(analysis_web, 'replay_rounds', lambda path: [1])
    called = {}

    def upgrade(path, data):
        called['path'] = str(path)
        return {'version': analysis_web.TACTICS_VERSION, 'rounds': [], 'players': [], 'summary': {}}

    monkeypatch.setattr(analysis_web, 'analyze_tactics', upgrade)

    parsed, cached = analysis_web.analyze(tmp_path / 'demo.dem', DIGEST)

    assert cached is True
    assert called['path'].endswith('demo.dem')
    assert parsed['tactics']['version'] == analysis_web.TACTICS_VERSION
    stored = json.loads(gzip.decompress((tmp_path / f'v5-{DIGEST}.json.gz').read_bytes()).decode('utf-8'))
    assert stored['tactics']['version'] == analysis_web.TACTICS_VERSION


def test_import_computes_tactics_and_seeds_shared_cache(tmp_path, monkeypatch):
    """One upload must leave the match, the replay and the tactic report behind."""
    monkeypatch.setattr(analysis_web, 'CACHE', tmp_path)
    match = sample_match(tactics=False)
    seen = {}

    def fake_parse(path):
        seen['parsed'] = str(path)
        return json.loads(json.dumps(match))

    monkeypatch.setattr(analysis_web, 'parse_demo', fake_parse)
    monkeypatch.setattr(analysis_web, 'build_replay', lambda path, data, replay: seen.setdefault('replay', True))
    monkeypatch.setattr(analysis_web, 'parser_version', lambda: 'test-parser')
    monkeypatch.setattr(analysis_web, 'analyze_tactics',
                        lambda path, data: {'version': 2, 'rounds': [], 'players': [], 'summary': {}})

    parsed, cached = analysis_web.analyze(tmp_path / 'demo.dem', DIGEST)

    assert cached is False
    assert seen['parsed'].endswith('demo.dem')
    assert seen.get('replay') is True
    assert parsed['tactics']['version'] == 2
    stored = json.loads(gzip.decompress((tmp_path / f'v5-{DIGEST}.json.gz').read_bytes()).decode('utf-8'))
    assert stored['tactics']['version'] == 2


def test_tactic_failure_never_blocks_import(tmp_path, monkeypatch):
    """A broken tactic engine must not cost the user their import."""
    monkeypatch.setattr(analysis_web, 'CACHE', tmp_path)
    match = sample_match(tactics=False)
    monkeypatch.setattr(analysis_web, 'parse_demo', lambda path: json.loads(json.dumps(match)))
    monkeypatch.setattr(analysis_web, 'build_replay', lambda path, data, replay: None)
    monkeypatch.setattr(analysis_web, 'parser_version', lambda: 'test-parser')

    def explode(path, data):
        raise ValueError('engine failed')

    monkeypatch.setattr(analysis_web, 'analyze_tactics', explode)

    parsed, cached = analysis_web.analyze(tmp_path / 'demo.dem', DIGEST)

    assert cached is False
    assert 'tactics' not in parsed
    assert (tmp_path / f'v5-{DIGEST}.json.gz').is_file()


def test_filename_header_is_remembered_without_leaking_paths(temp_cache):
    client = TestClient(analysis_web.app, base_url='http://localhost')
    supplied = quote(r'C:\Users\someone\Desktop\my match.dem')

    analysis_web.remember_filename(DIGEST, supplied)

    assert analysis_web.imported_name(DIGEST) == 'my match.dem'
    assert not re.search(r'[\\/]', analysis_web.imported_name(DIGEST))

def test_insight_route_is_wired_and_validates_input(temp_cache):
    write_cache(temp_cache, sample_match())
    client = TestClient(analysis_web.app, base_url='http://localhost')

    # 缺少参数 -> 422，说明路由已挂载
    assert client.get(f'/api/analysis/{DIGEST}/insight').status_code == 422
    # 未知玩家或没有回放缓存 -> 404，不得 500
    for query in ('round_number=1&tick=1500&player=nobody',
                  'round_number=9&tick=1500&player=x'):
        response = client.get(f'/api/analysis/{DIGEST}/insight?{query}')
        assert response.status_code in (404,), response.text
