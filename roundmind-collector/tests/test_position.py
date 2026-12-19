import gzip
import json
import struct
from pathlib import Path
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

pytest.importorskip('demoparser2')

from collector.position import find_geometry, position_report
from collector.radar import radar_for
from collector import analysis_web


def write_mesh(path, bottom, top):
    vertices = [(50, -60, bottom), (50, 60, bottom), (50, 60, top), (50, -60, top)]
    path.write_bytes(struct.pack('<4sIII', b'AWMH', 1, 4, 2)
                     + b''.join(struct.pack('<3f', *point) for point in vertices)
                     + struct.pack('<6I', 0, 1, 2, 0, 2, 3))


BUNDLED = Path(__file__).resolve().parents[1] / 'data'
# The release map assets and demo validation live in the local, untracked data folder.
needs_bundled_assets = pytest.mark.skipif(
    not (BUNDLED / 'geometry-assets' / '2000939' / 'manifest.json').is_file()
    or not (BUNDLED / 'validation' / 'demo-validation.json').is_file(),
    reason='bundled map assets / demo validation are not present in this checkout')


@needs_bundled_assets
def test_bundled_map_assets_match_the_release_manifest(monkeypatch):
    monkeypatch.delenv('ROUNDMIND_GEOMETRY', raising=False)
    monkeypatch.delenv('ROUNDMIND_MAPS', raising=False)
    root = Path(__file__).resolve().parents[1] / 'data' / 'geometry-assets' / '2000939'
    expected = set(json.loads((root / 'manifest.json').read_text(encoding='utf-8'))['maps'])
    actual = {path.stem for path in (root / 'geometry').glob('*.mesh')}
    assert actual == expected and len(actual) == 24
    assert all(find_geometry(name, None) is not None for name in expected)
    map_root = Path(__file__).resolve().parents[1] / 'data' / 'map-assets' / '2000939'
    radar_maps = set(json.loads((map_root / 'map_data.json').read_text(encoding='utf-8')))
    assert len(radar_maps) == 17
    available = {name for name in radar_maps if radar_for(name)[0] is not None}
    assert radar_maps - available == {'rush_001'}


@needs_bundled_assets
def test_map_capabilities_separate_assets_from_demo_validation(monkeypatch):
    for name, folder in [('ROUNDMIND_MAPS', 'map-assets'), ('ROUNDMIND_GEOMETRY', 'geometry-assets')]:
        monkeypatch.setenv(name, str(analysis_web.PROJECT / 'data' / folder / '2000939'))
    report = analysis_web.map_capabilities(include_all=True)
    assert report['summary']['geometry'] == 24
    assert report['summary']['radar'] == 16
    assert report['summary']['validated_maps'] == 3
    assert report['summary']['validated_demos'] == 5
    maps = {item['map']: item for item in report['maps']}
    assert maps['de_inferno']['validated_rounds'] == 44
    assert maps['de_mirage']['validated_rounds'] == 30
    assert maps['de_anubis']['validated_rounds'] == 21
    assert maps['de_dust2']['validated_demos'] == 0
    assert maps['rush_001']['geometry'] and not maps['rush_001']['radar']


@needs_bundled_assets
def test_map_capabilities_default_view_is_the_competitive_pool(monkeypatch):
    for name, folder in [('ROUNDMIND_MAPS', 'map-assets'), ('ROUNDMIND_GEOMETRY', 'geometry-assets')]:
        monkeypatch.setenv(name, str(analysis_web.PROJECT / 'data' / folder / '2000939'))
    report = analysis_web.map_capabilities()
    names = [item['map'] for item in report['maps']]
    assert all(analysis_web.maps_pool.in_pool(name) for name in names)
    assert 'ar_baggage' not in names
    assert report['hidden_maps'], 'non-competitive maps should be reported, not silently dropped'
    assert report['summary']['active'] >= 1 and report['summary']['reserve'] >= 1


@needs_bundled_assets
def test_map_capabilities_discover_configured_maps(monkeypatch, tmp_path):
    monkeypatch.setenv('ROUNDMIND_MAPS', str(tmp_path))
    monkeypatch.setenv('ROUNDMIND_GEOMETRY', str(tmp_path))
    (tmp_path / 'radars').mkdir()
    (tmp_path / 'radars' / 'de_custom.png').write_bytes(b'png')
    (tmp_path / 'de_custom.mesh').write_bytes(b'mesh')
    (tmp_path / 'map_data.json').write_text(
        json.dumps({'de_custom': {'pos_x': 0, 'pos_y': 0, 'scale': 1}}), encoding='utf-8')
    # A newly configured map is still discovered; it simply is not part of the
    # competitive pool, so the default view hides it until it is added there.
    maps = {item['map']: item for item in analysis_web.map_capabilities(include_all=True)['maps']}
    assert maps['de_custom']['geometry'] and maps['de_custom']['radar']
    assert maps['de_custom']['validated_demos'] == 0
    assert 'de_custom' not in {item['map'] for item in analysis_web.map_capabilities()['maps']}
    assert not maps['de_inferno']['geometry'] and not maps['de_inferno']['radar']


def test_geometry_prefers_the_demo_patch_over_a_newer_release(tmp_path, monkeypatch):
    monkeypatch.setenv('ROUNDMIND_GEOMETRY', str(tmp_path))
    for release, patch in [('100', '1.41.4.1'), ('200', '1.41.9.4')]:
        root = tmp_path / release
        (root / 'geometry').mkdir(parents=True)
        (root / 'manifest.json').write_text(json.dumps({'client_version': release, 'patch_version': patch}))
        write_mesh(root / 'geometry' / 'de_inferno.mesh', -10, 120)
    exact = find_geometry('de_inferno', '14141')
    assert exact.release == '100'
    assert exact.describe('14141')['version_status'] == 'same'
    fallback = find_geometry('de_inferno', '14178')
    assert fallback.release == '200'
    assert fallback.describe('14178')['version_status'] == 'different'
    assert find_geometry('../de_inferno', '14141') is None
    monkeypatch.setattr(analysis_web, 'CACHE', tmp_path)
    digest = 'e' * 64
    with gzip.open(analysis_web.cache_path(digest), 'wt', encoding='utf-8') as stream:
        json.dump({'map': 'de_inferno', 'header': {'patch_version': '14141'}}, stream)
    with TestClient(analysis_web.app, base_url='http://localhost') as client:
        response = client.get(f'/api/analysis/{digest}/mesh')
        assert response.headers['content-type'] == 'application/octet-stream'
        assert response.content == exact.path.read_bytes()
        assert client.get('/vendor/three/LICENSE').status_code == 404


def test_static_rays_report_coverage_and_use_only_the_exact_tick(tmp_path, monkeypatch):
    pytest.importorskip('awpy', minversion='3.1.1')
    monkeypatch.setenv('ROUNDMIND_GEOMETRY', str(tmp_path))
    write_mesh(tmp_path / 'de_inferno.mesh', 50, 60)
    archive = tmp_path / 'replay.zip'
    match = {'map': 'de_inferno', 'header': {'patch_version': '14141'}, 'utility': [
        {'id': 7, 'round': 1, 'tick': 95, 'type': 'smokegrenade', 'action': 'start',
         'duration_ticks': 6, 'position': [50, 0, 0], 'actor_id': 'ally', 'side': 'CT'}
    ]}
    kill = dict(id=1, round=1, tick=100, enemy=True, weapon='ak47', actor_id='attacker',
                victim_id='victim', side='T', victim_side='CT', position=[0, 0, 0],
                victim_position=[100, 0, 0])
    states = [['attacker', 'T', True, 0, 0, 0, 0], ['victim', 'CT', False, None, None, None, None],
              ['ally', 'CT', True, -100, 0, 0, 90], ['dead', 'CT', False, 0, 50, 0, 0],
              ['other', 'T', True, 0, 80, 0, 0]]
    with ZipFile(archive, 'w') as stream:
        payload = {'frames': [[99, [['stale', 'CT', True, 0, 0, 0, 0]]], [100, states]]}
        stream.writestr('1.json.gz', gzip.compress(json.dumps(payload).encode()))
    report = position_report(match, kill, archive)
    assert report['status'] == 'ready' and report['snapshot_available']
    assert report['asset']['version_status'] == 'unknown'
    duel, exposure, support = report['lines']
    assert (duel['state'], duel['clear_rays'], duel['tested_rays']) == ('mixed', 2, 4)
    assert duel['smoke_overlaps'] == [{'id': 7, 'rays': 4}]
    assert (exposure['source_id'], exposure['target_id']) == ('other', 'victim')
    assert (support['source_id'], support['target_id'], support['state']) == ('ally', 'attacker', 'clear')
    assert support['distance'] == 100 and support['yaw_gap'] == 90
    missing = position_report(match, {**kill, 'tick': 101}, archive)
    assert not missing['snapshot_available']
    assert [line['kind'] for line in missing['lines']] == ['duel']
    assert missing['lines'][0]['smoke_overlaps'] == []
