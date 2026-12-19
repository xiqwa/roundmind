import concurrent.futures
import gzip
import json
import threading
import time
from pathlib import Path
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

pytest.importorskip('demoparser2')

from collector import analysis_web, desktop, replay
from collector.demo import SCHEMA_VERSION, validate_demo_header


def _synthetic_match(map_name='de_mirage', extra_shots=120):
    p1 = '76561198265366770'
    p2 = '76561198324843075'
    shots = [
        {
            'id': idx + 1, 'round': 1, 'tick': 1000 + idx * 4,
            'actor_id': p1, 'side': 'T', 'weapon': 'ak47',
            'position': [10.0, 20.0, 0.0], 'speed': 12.5,
        }
        for idx in range(extra_shots)
    ]
    return {
        'schema_version': SCHEMA_VERSION,
        'coach_extension_version': getattr(analysis_web, 'COACH_EXTENSION_VERSION', None),
        'parser_version': analysis_web.parser_version(),
        'source': 'demo',
        'map': map_name,
        'header': {'map_name': map_name, 'patch_version': '1.41.9.4'},
        'players': [{'id': p1, 'name': 'Alpha'}, {'id': p2, 'name': 'Bravo'}],
        'rounds': [{
            'number': 1, 'game_round': 1, 'start_tick': 900,
            'live_tick': 1000, 'end_tick': 2000, 'winner_side': 'T',
            'end_reason': 7, 'players': {p1: 'T', p2: 'CT'}, 'opening_kill': 1,
        }],
        'kills': [{
            'id': 1, 'round': 1, 'tick': 1200, 'actor_id': p1, 'side': 'T',
            'victim_id': p2, 'victim_side': 'CT', 'enemy': True,
            'weapon': 'ak47', 'headshot': True, 'hitgroup': 'head',
            'position': [0.0, 0.0, 0.0], 'victim_position': [300.0, 400.0, 0.0],
            'assister_id': None, 'assister_side': None, 'flash_assist': False,
        }],
        'damage': [{
            'id': 1, 'round': 1, 'tick': 1200, 'actor_id': p1, 'side': 'T',
            'victim_id': p2, 'victim_side': 'CT', 'enemy': True,
            'weapon': 'ak47', 'hp': 100, 'reported_hp': 111, 'armor': 14,
            'hitgroup': 'head', 'position': [0.0, 0.0, 0.0], 'victim_position': [300.0, 400.0, 0.0],
        }],
        'shots': shots,
        'utility': [],
        'trajectories': {'status': 'parsed', 'tracks': []},
        'c4': [],
        'purchases': [],
        'economy': {'1': {p1: {'balance': 800.0, 'equipment': 2700.0}, p2: {'balance': 800.0, 'equipment': 2900.0}}},
    }


def test_validate_demo_header_distinguishes_empty_truncated_csgo_and_invalid():
    with pytest.raises(ValueError, match='为空'):
        validate_demo_header(b'')
    with pytest.raises(ValueError, match='不完整|截断'):
        validate_demo_header(b'PBDEMS2\0short')
    with pytest.raises(ValueError, match='CS:GO'):
        validate_demo_header(b'HL2DEMO\0' + b'\x00' * 16)
    with pytest.raises(ValueError, match='CS2'):
        validate_demo_header(b'NOTADEMO' + b'\x00' * 16)
    validate_demo_header(b'PBDEMS2\0' + b'\x00' * 8)


def test_upload_enforces_size_limit_and_cleans_temp_files(monkeypatch, tmp_path):
    monkeypatch.setattr(analysis_web, 'CACHE', tmp_path)
    monkeypatch.setattr(analysis_web, 'MAX_BYTES', 128)
    valid_prefix = b'PBDEMS2\0' + b'\x00' * 16

    with TestClient(analysis_web.app, base_url='http://127.0.0.1:8766') as client:
        # 1. Early Content-Length rejection before writing to disk
        r1 = client.post(
            '/api/analysis',
            content=valid_prefix,
            headers={'Content-Type': 'application/octet-stream', 'Content-Length': '500'},
        )
        assert r1.status_code == 413
        assert '1 GiB' in r1.json()['detail']

        # 2. Streaming chunked rejection exceeding MAX_BYTES after valid magic header
        def oversized_chunks():
            yield valid_prefix
            yield b'x' * 200

        r2 = client.post(
            '/api/analysis',
            content=oversized_chunks(),
            headers={'Content-Type': 'application/octet-stream'},
        )
        assert r2.status_code == 413

        # 3. Empty upload and CS:GO header rejected cleanly with Chinese diagnostics
        r3 = client.post('/api/analysis', content=b'', headers={'Content-Type': 'application/octet-stream'})
        assert r3.status_code == 422 and '为空' in r3.json()['detail']

        r4 = client.post(
            '/api/analysis',
            content=b'HL2DEMO\0' + b'\x00' * 32,
            headers={'Content-Type': 'application/octet-stream'},
        )
        assert r4.status_code == 422 and 'CS:GO' in r4.json()['detail']

    assert list(tmp_path.iterdir()) == []


def test_concurrent_same_demo_upload_parses_only_once(monkeypatch, tmp_path):
    monkeypatch.setattr(analysis_web, 'CACHE', tmp_path)
    analysis_web.clear_match_caches()
    digest = 'c' * 64
    demo_file = tmp_path / 'sample.dem'
    demo_file.write_bytes(b'PBDEMS2\0' + b'\x00' * 32)

    parse_calls = 0
    call_lock = threading.Lock()
    entered = threading.Event()

    def slow_parse(path):
        nonlocal parse_calls
        with call_lock:
            parse_calls += 1
        entered.set()
        time.sleep(0.12)
        return _synthetic_match()

    def fake_build_replay(path, match, destination):
        with ZipFile(destination, 'w') as zf:
            payload = {'round': 1, 'live_tick': 1000, 'end_tick': 2000, 'frames': [[1000, []]], 'moments': [], 'players': {}}
            zf.writestr('1.json.gz', gzip.compress(json.dumps(payload).encode('utf-8')))

    monkeypatch.setattr(analysis_web, 'parse_demo', slow_parse)
    monkeypatch.setattr(analysis_web, 'build_replay', fake_build_replay)

    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        f1 = pool.submit(analysis_web.analyze, demo_file, digest)
        entered.wait(timeout=2)
        f2 = pool.submit(analysis_web.analyze, demo_file, digest)
        f3 = pool.submit(analysis_web.analyze, demo_file, digest)
        results = [f1.result(), f2.result(), f3.result()]

    assert parse_calls == 1
    cached_flags = sorted(flag for _, flag in results)
    assert cached_flags == [False, True, True]


def test_loopback_csrf_guards_mutating_endpoints(monkeypatch, tmp_path):
    monkeypatch.setattr(analysis_web, 'CACHE', tmp_path)
    digest = 'b' * 64
    analysis_web.write_match_cache(_synthetic_match(), digest)

    with TestClient(analysis_web.app, base_url='http://127.0.0.1:8766') as client:
        for bad_headers in [
            {'Origin': 'https://evil.example'},
            {'Origin': 'http://attacker.local:8766'},
            {'Origin': 'null'},
            {'Referer': 'https://evil.example/drive-by.html'},
            {'Sec-Fetch-Site': 'cross-site'},
        ]:
            resp_post = client.post(
                '/api/analysis',
                content=b'PBDEMS2\0' + b'\x00' * 16,
                headers={'Content-Type': 'application/octet-stream', **bad_headers},
            )
            assert resp_post.status_code == 403, bad_headers

            resp_put = client.put(
                f'/api/analysis/{digest}/review/1',
                json={'note': 'csrf', 'stage': 'review'},
                headers=bad_headers,
            )
            assert resp_put.status_code == 403, bad_headers

        # Same-origin loopback requests succeed
        for good_origin in ['http://127.0.0.1:8766', 'http://localhost:8766']:
            ok = client.put(
                f'/api/analysis/{digest}/review/1',
                json={'note': '本地合法保存', 'stage': 'planned'},
                headers={'Origin': good_origin},
            )
            assert ok.status_code == 200


@pytest.mark.parametrize('bad_digest', [
    'A' * 64,
    'a' * 63,
    'a' * 65,
    'g' * 64,
    '٠' * 64,
    '..%2f' + 'a' * 59,
])
def test_strict_digest_and_parameter_validation(monkeypatch, tmp_path, bad_digest):
    monkeypatch.setattr(analysis_web, 'CACHE', tmp_path)
    with TestClient(analysis_web.app, base_url='http://127.0.0.1:8766') as client:
        assert client.get(f'/api/analysis/{bad_digest}/overview').status_code == 404
        assert client.get(f'/api/analysis/{bad_digest}/replay/1').status_code == 404
        # Unicode 17-digit SteamID must be rejected by strict ASCII ^[0-9]{17}$
        assert client.get('/api/player-history', params={'player': '٠' * 17, 'match_id': 'a' * 64}).status_code == 422
        assert client.get('/api/maps/..%2fsecret/radar/default').status_code == 404


def test_in_memory_lru_caches_and_mtime_invalidation(monkeypatch, tmp_path):
    monkeypatch.setattr(analysis_web, 'CACHE', tmp_path)
    analysis_web.clear_match_caches()
    digest = 'd' * 64
    analysis_web.write_match_cache(_synthetic_match('de_mirage'), digest)

    # Prime and verify cached object identity on repeated load_match calls
    first = analysis_web.load_match(digest)
    second = analysis_web.load_match(digest)
    assert first is second
    assert first['map'] == 'de_mirage'

    # Overwrite cache file with different payload -> stat(mtime_ns, size) invalidates LRU immediately
    updated = _synthetic_match('de_dust2', extra_shots=5)
    target = analysis_web.cache_path(digest)
    target.write_bytes(gzip.compress(json.dumps(updated).encode('utf-8')))
    third = analysis_web.load_match(digest)
    assert third['map'] == 'de_dust2'

    # Verify replay read_frames LRU cache & automatic invalidation
    archive = replay.replay_path(tmp_path, digest)
    with ZipFile(archive, 'w') as zf:
        p1 = {'frames': [[1000, [['p1', 'T', True, 1.0, 2.0, 3.0]]], [1008, [['p1', 'T', True, 4.0, 5.0, 6.0]]]]}
        zf.writestr('1.json.gz', gzip.compress(json.dumps(p1).encode('utf-8')))
    assert replay.replay_rounds(archive) == [1]
    sub = replay.read_frames(archive, {1: {1008}})
    assert list(sub[1].keys()) == [1008]
    archive.unlink()
    assert replay.replay_rounds(archive) is None
    assert replay.read_frames(archive, {1: None}) == {}


def test_etag_304_gzip_and_no_double_compression(monkeypatch, tmp_path):
    monkeypatch.setattr(analysis_web, 'CACHE', tmp_path)
    analysis_web.clear_match_caches()
    digest = 'e' * 64
    analysis_web.write_match_cache(_synthetic_match(extra_shots=150), digest)

    archive = replay.replay_path(tmp_path, digest)
    raw_round = {'round': 1, 'live_tick': 1000, 'end_tick': 2000, 'frames': [[1000, []]], 'moments': [], 'players': {}}
    with ZipFile(archive, 'w') as zf:
        zf.writestr('1.json.gz', gzip.compress(json.dumps(raw_round).encode('utf-8')))

    with TestClient(analysis_web.app, base_url='http://127.0.0.1:8766') as client:
        r1 = client.get(f'/api/analysis/{digest}/timeline', headers={'Accept-Encoding': 'gzip'})
        assert r1.status_code == 200
        assert r1.headers.get('content-encoding') == 'gzip'
        assert r1.headers.get('x-content-type-options') == 'nosniff'
        assert r1.headers.get('x-frame-options') == 'DENY'
        etag = r1.headers.get('etag')
        assert etag and etag.startswith('W/"')

        # Revalidation with If-None-Match returns 304 Not Modified with empty body
        r2 = client.get(f'/api/analysis/{digest}/timeline', headers={'If-None-Match': etag, 'Accept-Encoding': 'gzip'})
        assert r2.status_code == 304
        assert r2.content == b''

        # Pre-compressed replay endpoint is NOT double-gzipped
        rep = client.get(f'/api/analysis/{digest}/replay/1', headers={'Accept-Encoding': 'gzip'})
        assert rep.status_code == 200
        assert rep.headers.get('content-encoding') == 'gzip'
        assert rep.json()['round'] == 1


def test_desktop_loopback_health_and_frontend_bundle_completeness():
    port, server, thread = desktop.start_loopback_server(analysis_web.app, timeout=10)
    try:
        assert 0 < port < 65536
        assert thread.is_alive()
        desktop.wait_until_ready(port, timeout=3, thread=thread, check_http=True)
    finally:
        desktop.stop_loopback_server(server, thread, timeout=5)
    assert not thread.is_alive()

    # Verify RoundMind.spec bundles every frontend JS/HTML asset served by analysis_web.py
    root = Path(__file__).resolve().parents[1]
    spec_text = (root / 'RoundMind.spec').read_text(encoding='utf-8')
    for asset_rel in (
        'collector/analysis.html',
        'collector/agent.js',
        'collector/coach_tactics.js',
        'collector/aim.js',
        'collector/combat.js',
        'collector/coordination.js',
        'collector/replay.js',
        'collector/replay3d.mjs',
    ):
        assert (root / asset_rel).is_file(), f'Missing asset {asset_rel}'
        assert asset_rel in spec_text, f'{asset_rel} missing from RoundMind.spec'

    with TestClient(analysis_web.app, base_url='http://127.0.0.1:8766') as client:
        assert client.get('/api/health').json()['status'] == 'ok'
        html = client.get('/').text
        assert '教练报告' in html
        assert '选手位置定位与短板诊断' in html
        assert '地图战术' in html
        assert client.get('/coach_tactics.js').status_code == 200
