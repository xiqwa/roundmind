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
def test_map_capabilities_match_installed_archive(monkeypatch):
    """Some installs add new validation receipts after restoring P02."""
    for name, folder in [('ROUNDMIND_MAPS', 'map-assets'), ('ROUNDMIND_GEOMETRY', 'geometry-assets')]:
        monkeypatch.setenv(name, str(BUNDLED / folder / '2000939'))
    validations = json.loads((BUNDLED / 'validation/demo-validation.json').read_text('utf8'))['demos']
    report = analysis_web.map_capabilities()
    assert len(validations) >= 2
    assert report['summary'] == {'maps': 24, 'geometry': 24, 'radar': 16,
                                 'validated_maps': len({v['map'] for v in validations}),
                                 'validated_demos': len(validations)}
    for item in report['maps']:
        matches = [v for v in validations if v['map'] == item['map']]
        assert item['validated_rounds'] == sum(v['rounds'] for v in matches)
        assert item['validated_demos'] == len(matches)


@needs_bundled_assets
def test_map_capabilities_separate_assets_from_demo_validation(monkeypatch, tmp_path):
    for name, folder in [('ROUNDMIND_MAPS', 'map-assets'), ('ROUNDMIND_GEOMETRY', 'geometry-assets')]:
        monkeypatch.setenv(name, str(analysis_web.PROJECT / 'data' / folder / '2000939'))
    # Exercise the five-record case independently of the two-record P02 archive.
    records = [('inferno', 23), ('mirage', 9), ('mirage', 21), ('anubis', 21), ('inferno', 21)]
    validation = tmp_path / 'data/validation/demo-validation.json'
    validation.parent.mkdir(parents=True)
    validation.write_text(json.dumps({'demos': [{'map': 'de_' + name, 'rounds': n}
                                                for name, n in records]}), 'utf8')
    monkeypatch.setattr(analysis_web, 'PROJECT', tmp_path)
    report = analysis_web.map_capabilities()
    assert report['summary'] == {'maps': 24, 'geometry': 24, 'radar': 16,
                                 'validated_maps': 3, 'validated_demos': 5}
    maps = {item['map']: item for item in report['maps']}
    assert maps['de_inferno']['validated_rounds'] == 44
    assert maps['de_mirage']['validated_rounds'] == 30
    assert maps['de_anubis']['validated_rounds'] == 21
    assert maps['de_dust2']['validated_demos'] == 0
    assert maps['rush_001']['geometry'] and not maps['rush_001']['radar']


@needs_bundled_assets
def test_map_capabilities_discover_configured_maps(monkeypatch, tmp_path):
    monkeypatch.setenv('ROUNDMIND_MAPS', str(tmp_path))
    monkeypatch.setenv('ROUNDMIND_GEOMETRY', str(tmp_path))
    (tmp_path / 'radars').mkdir()
    (tmp_path / 'radars' / 'de_custom.png').write_bytes(b'png')
    (tmp_path / 'de_custom.mesh').write_bytes(b'mesh')
    (tmp_path / 'map_data.json').write_text(
        json.dumps({'de_custom': {'pos_x': 0, 'pos_y': 0, 'scale': 1}}), encoding='utf-8')
    maps = {item['map']: item for item in analysis_web.map_capabilities()['maps']}
    assert maps['de_custom']['geometry'] and maps['de_custom']['radar']
    assert maps['de_custom']['validated_demos'] == 0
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
