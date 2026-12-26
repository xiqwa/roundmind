"""Local analysis app. Run separately from the metadata collector."""
import gzip
import hashlib
import json
import logging
import os
import re
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import unquote
from zipfile import BadZipFile, ZipFile

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import viewer_bridge
from . import maps_pool
from .weapon_names import labels_for as weapon_labels
from .aim import aim_report
from .combat import combat_report, identify_teams
from .coordination import coordination_report
from .m1_micro import m1_report
from .m2_info import m2_report
from .m3_tactics import m3_report
from .demo import SCHEMA_VERSION, parse_demo, parser_version, summarize
from .tactics import TACTICS_VERSION, analyze as analyze_tactics
from .effects import round_effects
from .position import find_geometry, geometry_map_names, position_report
from .professional import catalog, compare, scene_populations, scene_flashes
from .radar import radar_for, radar_map_names
from .replay import build_replay, readable_replay_path, replay_path, replay_rounds
from .utility import UTILITY_TYPES, UTILITY_WEAPONS, summarize_utility

CACHE = Path(os.getenv('ROUNDMIND_CACHE', './data/analysis'))
PROJECT = Path(__file__).resolve().parents[1]
MAX_BYTES = 1024**3
UTILITY_FILTER = '^(' + '|'.join(UTILITY_TYPES) + ')$'
app = FastAPI(title='RoundMind Demo Analysis', docs_url=None, redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1', 'localhost', '[::1]'])


def media_type(request):
    """Content-Type without parameters. Clients and proxies append `; charset=...`,
    which an exact string comparison would reject with 415."""
    return request.headers.get('content-type', '').split(';', 1)[0].strip().lower()


def remember_filename(key, supplied):
    """Record the name the user uploaded with, replacing any earlier one.

    The create-only write this replaced meant re-importing the same bytes under a
    different filename kept showing the first name forever.
    """
    if not supplied:
        return
    label = unquote(supplied).replace(chr(92), '/').rsplit('/', 1)[-1]
    label = ''.join(char for char in label[:255] if char.isprintable())
    if not label.lower().endswith('.dem'):
        return
    try:
        with (CACHE / f'filename-{key}.txt').open('w', encoding='utf-8') as metadata:
            metadata.write(label)
    except OSError:
        pass


def cache_path(digest):
    return CACHE / f'v{SCHEMA_VERSION}-{digest}.json.gz'


def validate_digest(digest):
    if not re.fullmatch(r'[a-f0-9]{64}', digest):
        raise HTTPException(404, '未找到该分析')


def load_match(digest, *, allow_legacy=True):
    validate_digest(digest)
    path = cache_path(digest)
    if allow_legacy and not path.is_file():
        for version in range(SCHEMA_VERSION - 1, 0, -1):
            path = CACHE / f'v{version}-{digest}.json.gz'
            if path.is_file():
                break
    try:
        with gzip.open(path, 'rt', encoding='utf-8') as stream:
            return json.load(stream)
    except FileNotFoundError as exc:
        raise HTTPException(404, '未找到该分析') from exc


def write_match(match, digest):
    """Write the analysed match back to the cache atomically."""
    with tempfile.NamedTemporaryFile(dir=CACHE, suffix='.tmp', delete=False) as stream:
        temporary = Path(stream.name)
    try:
        with gzip.open(temporary, 'wt', encoding='utf-8') as stream:
            json.dump(match, stream, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
        os.replace(temporary, cache_path(digest))
    finally:
        temporary.unlink(missing_ok=True)


def tactics_stale(match):
    """True when the cached tactic report predates the current engine."""
    report = match.get('tactics') or {}
    return report.get('version') != TACTICS_VERSION


def analyze(path, digest):
    replay = replay_path(CACHE, digest)
    if cache_path(digest).is_file():
        try:
            match = load_match(digest, allow_legacy=False)
        except (OSError, ValueError, EOFError):
            match = None
        else:
            recorded = match.get('parser_version')
            installed = parser_version()
            if recorded and installed and recorded != installed:
                match = None
        if match is not None:
            if replay_rounds(replay) is None:
                build_replay(path, match, replay)
            # Re-importing the same bytes is the natural moment to upgrade a report
            # produced by an older tactic engine: the demo is on disk again.
            if tactics_stale(match):
                try:
                    match['tactics'] = analyze_tactics(path, match)
                except Exception:
                    logging.getLogger(__name__).warning(
                        'tactic re-analysis failed for %s', digest, exc_info=True)
                else:
                    try:
                        write_match(match, digest)
                    except OSError:
                        logging.getLogger(__name__).warning('could not update cache for %s', digest)
            return match, True
    try:
        match = parse_demo(path)
    except Exception as exc:
        raise HTTPException(422, f'Demo 解析失败：{exc}') from exc
    except BaseException as exc:
        # PyO3 reports a Rust parser panic outside the Exception hierarchy.
        logging.getLogger(__name__).exception('Demo parser raised a non-standard exception')
        if type(exc).__module__ == 'pyo3_runtime' and type(exc).__name__ == 'PanicException':
            raise HTTPException(422, 'Demo 文件损坏或解析器不支持该录像') from exc
        raise
    # Tactic labels are read from the same demo, so compute them while the file is
    # still on disk and cache them with the match. Failure here must never block an
    # import: the other reports stay usable and the page reports the gap instead.
    try:
        match['tactics'] = analyze_tactics(path, match)
    except Exception:
        logging.getLogger(__name__).warning('tactic analysis failed for %s', digest, exc_info=True)
    replay.unlink(missing_ok=True)
    write_match(match, digest)
    build_replay(path, match, replay)
    return match, False


def match_card(match, digest, path):
    rounds = match['rounds']
    _, _, identities = identify_teams(rounds)
    winners = [identities.get(r['number'], {}).get(r.get('winner_side')) for r in rounds]
    return {
        'id': digest, 'map': match['map'], 'players': match['players'],
        'round_count': len(rounds),
        'score': [winners.count('A'), winners.count('B')] if winners and all(winners) else None,
        'source': match.get('source'),
        'schema_version': match.get('schema_version'),
        'patch': match.get('header', {}).get('patch_version'),
        'content_sha256': digest,
        'cache_date': datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).isoformat(),
    }


def imported_name(digest):
    try:
        return (CACHE / f'filename-{digest}.txt').read_text(encoding='utf-8')
    except (OSError, UnicodeError):
        return None


@lru_cache(maxsize=256)
def read_match_card(path, digest, modified, size):
    with gzip.open(path, 'rt', encoding='utf-8') as stream:
        return match_card(json.load(stream), digest, path)


@app.get('/api/matches')
def match_library():
    matches = {}
    unreadable = set()
    for version in range(SCHEMA_VERSION, 0, -1):
        for path in CACHE.glob(f'v{version}-*.json.gz'):
            digest = path.name.removeprefix(f'v{version}-').removesuffix('.json.gz')
            if digest in matches or not re.fullmatch(r'[a-f0-9]{64}', digest):
                continue
            try:
                stat = path.stat()
                card = read_match_card(path, digest, stat.st_mtime_ns, stat.st_size)
                matches[digest] = {**card, 'filename': imported_name(digest)}
            except (OSError, ValueError, EOFError, KeyError, TypeError):
                unreadable.add(digest)
    return {'matches': sorted(matches.values(), key=lambda card: (card['cache_date'], card['id']), reverse=True),
            'unreadable': len(unreadable - matches.keys())}


VIEWER_PACKS = {'de_inferno': 'Inferno', 'de_mirage': 'Mirage', 'de_dust2': 'Dust2'}


def viewer_available(map_name):
    """True only when the viewer shell and the official package for this map exist.

    The report must not offer a deep link that lands on a grey placeholder, and it
    must not silently fall back to another map.
    """
    pack = VIEWER_PACKS.get(map_name)
    if not pack:
        return False
    root = viewer_bridge.ROOT
    return (root / 'Inferno.html').is_file() and (root / 'assets' / f'{pack}.rmin').is_file()


def overview(match, digest):
    radar, _ = radar_for(match['map'])
    patch = match.get('header', {}).get('patch_version')
    mesh = find_geometry(match['map'], patch)
    weapons = sorted({event['weapon'] for kind in ('kills', 'damage', 'shots') for event in match[kind]})
    return {'map': match['map'], 'players': match['players'], 'filename': imported_name(digest),
            'viewer_exact': (viewer_bridge.ROOT / 'assets' / viewer_bridge.SAMPLES.get(digest, '')).is_file(),
            'viewer_available': viewer_available(match['map']),
            'schema_version': match.get('schema_version'), 'patch': patch,
            'rounds': [{k: v for k, v in rnd.items() if k != 'players'} for rnd in match['rounds']],
            'weapons': weapons, 'weapon_labels': weapon_labels(weapons),
            'stats': summarize(match), 'utility': utility_report(match),
            'replay_rounds': replay_rounds(readable_replay_path(CACHE, digest)) or [], 'radar': radar,
            'geometry': mesh.describe(patch) if mesh else None}


def utility_report(match, player=None, side=None, round_number=None, utility_type=None):
    available = 'utility' in match
    return {'available': available, 'trajectory_status': match.get('trajectories', {}).get('status'),
            'stats': summarize_utility(match, player, side, round_number, utility_type) if available else []}


@app.get('/api/professional/catalog')
def professional_catalog(map_name: str | None = None):
    return {'matches': catalog(CACHE.parent / 'professional.sqlite3', map_name)}


@app.get('/api/analysis/{digest}/coach')
def coach_summary(digest: str, player: str | None = None):
    match = load_match(digest)
    rows = [kill for kill in match['kills'] if kill['enemy'] and (player is None or player == kill['victim_id'])]
    rounds = {rnd['number']: rnd for rnd in match['rounds']}
    ranked = sorted(rows, key=lambda kill: (rounds[kill['round']]['opening_kill'] != kill['id'], kill['tick']))
    return {'mode': 'local_rules', 'sample_n': len(rows), 'cards': [{
        'evidence': {**kill, 'kind': 'kills'}, 'opening': kill['id'] == rounds[kill['round']]['opening_kill'],
        'suggestion': '复看交火前的移动、掩体和队友位置，记录一个可在下场验证的调整。',
        'unknowns': '录像无法确认语音、玩家意图或反事实结果。',
    } for kill in ranked[:5]]}


def map_capabilities(include_all=False):
    """Describe currently available map assets separately from real-Demo validation."""
    geometry_root = PROJECT / 'data' / 'geometry-assets' / '2000939'
    radar_root = PROJECT / 'data' / 'map-assets' / '2000939'
    validation_path = PROJECT / 'data' / 'validation' / 'demo-validation.json'
    try:
        manifest = json.loads((geometry_root / 'manifest.json').read_text(encoding='utf-8'))
    except (OSError, ValueError, AttributeError):
        manifest = {}
    try:
        radar_data = json.loads((radar_root / 'map_data.json').read_text(encoding='utf-8'))
    except (OSError, ValueError, AttributeError):
        radar_data = {}
    try:
        validations = json.loads(validation_path.read_text(encoding='utf-8')).get('demos', [])
    except (OSError, ValueError, AttributeError):
        validations = []
    by_map = {}
    for item in validations:
        name = item.get('map')
        if isinstance(name, str):
            by_map.setdefault(name, []).append(item)
    names = sorted(set(manifest.get('maps', ())) | set(radar_data) | set(by_map)
                   | geometry_map_names() | radar_map_names())
    # Only the competitive pool is useful in the interface: the asset bundle also
    # ships arms-race, hostage and workshop maps that nobody analyses.
    hidden = [name for name in names if not maps_pool.in_pool(name)]
    if not include_all:
        names = [name for name in names if maps_pool.in_pool(name)]
    names.sort(key=maps_pool.order)
    maps = []
    for name in names:
        radar, _ = radar_for(name)
        demos = by_map.get(name, [])
        mesh = find_geometry(name, None)
        maps.append({'map': name,
                     'pool': maps_pool.pool_of(name),
                     'pool_label': maps_pool.POOL_LABELS.get(maps_pool.pool_of(name)),
                     'geometry': mesh is not None,
                     'radar': radar is not None,
                     'geometry_manifest': mesh.describe(None) if mesh else None,
                     'radar_asset_version': radar.get('asset_version') if radar else None,
                     'validated_demos': len(demos),
                     'validated_rounds': sum(int(item.get('rounds', 0)) for item in demos)})
    return {'release': manifest.get('client_version'), 'patch': manifest.get('patch_version'),
            'pool_updated': maps_pool.POOL_UPDATED,
            'maps': maps,
            'hidden_maps': hidden,
            'summary': {'maps': len(maps),
                        'active': sum(item['pool'] == 'active' for item in maps),
                        'reserve': sum(item['pool'] == 'reserve' for item in maps),
                        'hidden': len(hidden),
                        'geometry': sum(item['geometry'] for item in maps),
                        'radar': sum(item['radar'] for item in maps),
                        'validated_maps': sum(bool(item['validated_demos']) for item in maps),
                        'validated_demos': sum(item['validated_demos'] for item in maps)}}


@app.get('/')
def index():
    return FileResponse(Path(__file__).with_name('analysis.html'), media_type='text/html; charset=utf-8')


@app.get('/assets/{name:path}')
def asset(name: str):
    if name == 'roundmind-icon.png':
        return FileResponse(Path(__file__).with_name('assets') / name, media_type='image/png')
    # The HTML viewer is mounted at /viewer/, so its relative "assets/..." requests
    # arrive here as /assets/...; serve those from the viewer bundle when allowed.
    relative = f'assets/{name}'
    if viewer_bridge.ASSETS.fullmatch(relative):
        path = viewer_bridge.ROOT / relative
        if path.is_file():
            return FileResponse(path)
    raise HTTPException(404)


@app.get('/api/maps')
def maps(all: int = Query(0, ge=0, le=1)):
    """Competitive map pool by default; `all=1` also lists non-pool assets."""
    return map_capabilities(include_all=bool(all))


class ReviewNote(BaseModel):
    note: str = Field(max_length=2000)
    stage: Literal['review', 'planned', 'practiced', 'checked']


class InfernoLineup(BaseModel):
    site: Literal['A', 'B']
    label: str = Field(min_length=1, max_length=100)


@app.get('/api/inferno-lineups')
def inferno_lineup_library():
    database = CACHE.parent / 'review-notes.sqlite3'
    if not database.is_file():
        return {'cards': [], 'unavailable': 0}
    with closing(sqlite3.connect(database)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'inferno_lineups'").fetchone():
            return {'cards': [], 'unavailable': 0}
        saved = db.execute('SELECT digest, event_id, site, label FROM inferno_lineups '
                           'ORDER BY site, label COLLATE NOCASE, digest, event_id').fetchall()
    sources = {}
    cards = []
    for digest, event_id, site, label in saved:
        if digest not in sources:
            try:
                match = load_match(digest)
            except (HTTPException, OSError, ValueError, EOFError):
                sources[digest] = None
            else:
                sources[digest] = None if match['map'] != 'de_inferno' else {
                    'throws': {e['id']: e for e in match.get('utility', [])
                               if e['action'] == 'throw' and e.get('projectile_id')},
                    'players': {player['id']: player['name'] for player in match['players']},
                    'patch': match.get('header', {}).get('patch_version'),
                    'filename': imported_name(digest),
                    'replay_rounds': set(replay_rounds(readable_replay_path(CACHE, digest)) or []),
                }
        source = sources[digest]
        event = source['throws'].get(event_id) if source else None
        if event is not None:
            cards.append({'match_id': digest, 'filename': source['filename'], 'patch': source['patch'],
                          'player': source['players'].get(event['actor_id']), 'site': site, 'label': label,
                          'event': {**event, 'kind': 'utility'},
                          'replay_available': event['round'] in source['replay_rounds']})
    return {'cards': cards, 'unavailable': len(saved) - len(cards)}


@app.get('/api/analysis/{digest}/inferno-lineups')
def list_inferno_lineups(digest: str):
    validate_digest(digest)
    if not (CACHE.parent / 'review-notes.sqlite3').is_file():
        return []
    with closing(review_db(digest)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'inferno_lineups'").fetchone():
            return []
        rows = db.execute('SELECT event_id, site, label FROM inferno_lineups WHERE digest = ? ORDER BY site, event_id',
                          (digest,)).fetchall()
    match = load_match(digest)
    events = {event['id']: event for event in match.get('utility', []) if event['action'] == 'throw'}
    return [{'event': {**events[event_id], 'kind': 'utility'}, 'site': site, 'label': label,
             'patch': match.get('header', {}).get('patch_version')}
            for event_id, site, label in rows if event_id in events]


@app.put('/api/analysis/{digest}/inferno-lineups/{event_id}')
def save_inferno_lineup(digest: str, event_id: int, record: InfernoLineup, request: Request):
    if media_type(request) != 'application/json':
        raise HTTPException(415)
    match = load_match(digest)
    if match['map'] != 'de_inferno' or not any(
        event['id'] == event_id and event['action'] == 'throw' and event.get('projectile_id')
        for event in match.get('utility', [])
    ):
        raise HTTPException(422, '需要带轨迹的 Inferno 投掷事件')
    if not record.label.strip():
        raise HTTPException(422, '请输入点位名称')
    with closing(review_db(digest)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS inferno_lineups (digest TEXT, event_id INTEGER, site TEXT, '
                   'label TEXT, PRIMARY KEY (digest, event_id))')
        db.execute('INSERT INTO inferno_lineups VALUES (?, ?, ?, ?) ON CONFLICT (digest, event_id) '
                   'DO UPDATE SET site=excluded.site, label=excluded.label',
                   (digest, event_id, record.site, record.label.strip()))
    return record


def review_db(digest):
    validate_digest(digest)
    CACHE.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(CACHE.parent / 'review-notes.sqlite3')


@app.get('/api/analysis/{digest}/review')
def list_reviews(digest: str):
    validate_digest(digest)
    if not (CACHE.parent / 'review-notes.sqlite3').is_file():
        return []
    with closing(review_db(digest)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'reviews'").fetchone():
            return []
        rows = db.execute('SELECT kill_id, note, stage FROM reviews WHERE digest = ?', (digest,)).fetchall()
    if not rows:
        return []
    kills = {kill['id']: kill for kill in load_match(digest)['kills']}
    reviews = [{'kill': kills[kill_id], 'note': note, 'stage': stage}
               for kill_id, note, stage in rows if kill_id in kills]
    priority = {'practiced': 0, 'planned': 1, 'review': 2, 'checked': 3}
    return sorted(reviews, key=lambda row: (priority[row['stage']], row['kill']['id']))


@app.get('/api/analysis/{digest}/review/{kill_id}')
def read_review(digest: str, kill_id: int):
    with closing(review_db(digest)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'reviews'").fetchone():
            return None
        row = db.execute('SELECT note, stage FROM reviews WHERE digest = ? AND kill_id = ?',
                         (digest, kill_id)).fetchone()
    return {'note': row[0], 'stage': row[1]} if row else None


@app.put('/api/analysis/{digest}/review/{kill_id}')
def save_review(digest: str, kill_id: int, record: ReviewNote, request: Request):
    if media_type(request) != 'application/json':
        raise HTTPException(415)
    if not any(kill['id'] == kill_id for kill in load_match(digest)['kills']):
        raise HTTPException(404, '这场比赛中没有对应的击杀记录')
    with closing(review_db(digest)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS reviews (digest TEXT, kill_id INTEGER, '
                   'note TEXT, stage TEXT, PRIMARY KEY (digest, kill_id))')
        db.execute('INSERT INTO reviews VALUES (?, ?, ?, ?) ON CONFLICT (digest, kill_id) '
                   'DO UPDATE SET note = excluded.note, stage = excluded.stage',
                   (digest, kill_id, record.note, record.stage))
    return record


@app.get('/replay.js')
def replay_script():
    return FileResponse(Path(__file__).with_name('replay.js'), media_type='application/javascript; charset=utf-8')


@app.get('/workspace.css')
def workspace_styles():
    return FileResponse(Path(__file__).with_name('workspace.css'), media_type='text/css; charset=utf-8')


@app.get('/replay3d.mjs')
def replay3d_script():
    return FileResponse(Path(__file__).with_name('replay3d.mjs'), media_type='application/javascript; charset=utf-8')


@app.get('/vendor/three/{name}')
def three_module(name: str):
    if name not in {'three.module.min.js', 'three.core.min.js', 'OrbitControls.js'}:
        raise HTTPException(404)
    path = Path(__file__).with_name('vendor') / 'three' / name
    if not path.is_file():
        raise HTTPException(404)
    return FileResponse(path, media_type='application/javascript; charset=utf-8')


@app.get('/api/analysis/{digest}/mesh')
def collision_mesh(digest: str):
    match = load_match(digest)
    asset = find_geometry(match.get('map'), match.get('header', {}).get('patch_version'))
    if asset is None:
        raise HTTPException(404, '本机没有此地图的碰撞网格')
    return FileResponse(asset.path, media_type='application/octet-stream')


@app.get('/combat.js')
def combat_script():
    return FileResponse(Path(__file__).with_name('combat.js'), media_type='application/javascript; charset=utf-8')


@app.get('/aim.js')
def aim_script():
    return FileResponse(Path(__file__).with_name('aim.js'), media_type='application/javascript; charset=utf-8')


@app.get('/coordination.js')
def coordination_script():
    return FileResponse(Path(__file__).with_name('coordination.js'), media_type='application/javascript; charset=utf-8')


@app.get('/agent.js')
def agent_script():
    return FileResponse(Path(__file__).with_name('agent.js'), media_type='application/javascript; charset=utf-8')


@app.get('/api/maps/{map_name}/radar/{layer}')
def radar_image(map_name: str, layer: str):
    _, images = radar_for(map_name)
    if layer not in images:
        raise HTTPException(404, '本机没有此雷达底图')
    return FileResponse(images[layer], media_type='image/png')


def tactics_payload(match, digest, cached=False):
    """Shape the cached tactic report for the front end."""
    tactics = match.get('tactics')
    if not tactics:
        raise HTTPException(409, '这场比赛的缓存里没有战术报告，请重新导入同一份 Demo 以计算战术分期。')
    if tactics.get('version') != TACTICS_VERSION:
        raise HTTPException(409, '这场比赛的战术报告由旧版规则生成，请重新导入同一份 Demo 以按当前规则重算。')
    replay = replay_rounds(readable_replay_path(CACHE, digest)) or []
    return {'id': digest, 'filename': imported_name(digest), 'cached': cached,
            'replay_rounds': replay, 'viewer_available': viewer_available(match['map']),
            'viewer_exact': (viewer_bridge.ROOT / 'assets' / viewer_bridge.SAMPLES.get(digest, '')).is_file(),
            **tactics}


@app.get('/api/analysis/{digest}/tactics')
def cached_tactics(digest: str):
    return tactics_payload(load_match(digest), digest, cached=True)


@app.post('/api/tactics')
async def tactics_report(request: Request):
    """Import one demo once; the tactic report is cached with the match.

    Uploading here also seeds the analysis cache and the per-round replay, so the
    workbench and the awareness page can open the same match without a second
    upload.
    """
    if media_type(request) != 'application/octet-stream':
        raise HTTPException(415, '请选择 .dem 文件')
    CACHE.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=CACHE, suffix='.dem', delete=False) as stream:
        path = Path(stream.name)
    try:
        digest = hashlib.sha256()
        size = 0
        with path.open('wb') as sink:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_BYTES:
                    raise HTTPException(413, 'Demo 超过 1 GiB')
                digest.update(chunk)
                await run_in_threadpool(sink.write, chunk)
        key = digest.hexdigest()
        remember_filename(key, request.headers.get('x-roundmind-filename'))
        match, cached = await run_in_threadpool(analyze, path, key)
        return tactics_payload(match, key, cached=cached)
    finally:
        path.unlink(missing_ok=True)


@app.post('/api/analysis')
async def upload(request: Request):
    # A cross-site form cannot send this content type without a CORS preflight.
    if media_type(request) != 'application/octet-stream':
        raise HTTPException(415, '请选择 .dem 文件')
    CACHE.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    size = 0
    with tempfile.NamedTemporaryFile(dir=CACHE, suffix='.dem', delete=False) as stream:
        path = Path(stream.name)
    try:
        with path.open('wb') as stream:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_BYTES:
                    raise HTTPException(413, 'Demo 超过 1 GiB')
                digest.update(chunk)
                await run_in_threadpool(stream.write, chunk)
        key = digest.hexdigest()
        match, cached = await run_in_threadpool(analyze, path, key)
        remember_filename(key, request.headers.get('x-roundmind-filename', ''))
        return {'id': key, 'cached': cached, **overview(match, key)}
    finally:
        path.unlink(missing_ok=True)


@app.get('/api/analysis/{digest}/stats')
def stats(digest: str, player: str | None = None, weapon: str | None = None,
          side: str | None = Query(None, pattern='^(T|CT)$'), round_number: int | None = Query(None, ge=1)):
    return summarize(load_match(digest), player, weapon, side, round_number)


@app.get('/api/player-history')
def player_history(player: str = Query(pattern=r'^\d{17}$'),
                   match_id: list[str] = Query(min_length=1, max_length=20),
                   current_match: str | None = Query(None, pattern=r'^[0-9a-f]{64}$'),
                   side: str | None = Query(None, pattern='^(T|CT)$'), weapon: str | None = None):
    rows, skipped = [], []
    for digest in dict.fromkeys(match_id):
        match = load_match(digest)
        stats = summarize(match, player, weapon, side)
        if not stats:
            skipped.append(digest)
            continue
        row, = stats
        rows.append({'match_id': digest, 'filename': imported_name(digest), 'map': match['map'],
                     'patch': match.get('header', {}).get('patch_version'), 'stats': row})
    current = next((row for row in rows if row['match_id'] == current_match), None)
    peers = [row['stats'] for row in rows if current and row['match_id'] != current_match
             and row['map'] == current['map']]
    return {'definition_version': 'basic-v1', 'matches': rows, 'no_participation': skipped,
            'personal_baseline': pooled_stats(peers)}


def pooled_stats(peers):
    rounds = sum(row['rounds'] for row in peers)
    kills = sum(row['kills'] for row in peers)
    deaths = sum(row['deaths'] for row in peers)
    return {'matches': len(peers), 'rounds': rounds,
                'adr': sum(row['hp'] for row in peers) / rounds if rounds else None,
                'kd': kills / deaths if deaths else None,
                'hs_pct': 100 * sum(row['headshots'] for row in peers) / kills if kills else None}


class PlayerRole(BaseModel):
    side: Literal['T', 'CT']
    role: Literal['awp', 'entry', 'support', 'lurker', 'anchor', 'rotator'] | None


@app.put('/api/analysis/{digest}/roles/{player}')
def set_player_role(digest: str, player: str, record: PlayerRole, request: Request):
    if media_type(request) != 'application/json':
        raise HTTPException(415)
    if not any(rnd['players'].get(player) == record.side for rnd in load_match(digest)['rounds']):
        raise HTTPException(404, '该玩家在本场没有对应阵营的参赛记录')
    with closing(review_db(digest)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS player_roles (digest TEXT, player TEXT, side TEXT, role TEXT, '
                   'PRIMARY KEY (digest, player, side))')
        if record.role is None:
            db.execute('DELETE FROM player_roles WHERE digest=? AND player=? AND side=?', (digest, player, record.side))
        else:
            db.execute('INSERT INTO player_roles VALUES (?,?,?,?) ON CONFLICT(digest,player,side) '
                       'DO UPDATE SET role=excluded.role', (digest, player, record.side, record.role))
    return record


@app.get('/api/analysis/{digest}/role-baseline')
def role_baseline(digest: str, player: str, side: Literal['T', 'CT'],
                  match_id: list[str] = Query(min_length=1, max_length=20), weapon: str | None = None):
    current = load_match(digest)
    empty = {'role': None, 'source': None, 'players': 0, 'samples': 0, **pooled_stats([])}
    with closing(review_db(digest)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='player_roles'").fetchone():
            return empty
        role = db.execute('SELECT role FROM player_roles WHERE digest=? AND player=? AND side=?',
                          (digest, player, side)).fetchone()
        if not role:
            return empty
        samples, players, matches = [], set(), set()
        for key in dict.fromkeys(match_id):
            if key == digest:
                continue
            labels = {row[0] for row in db.execute('SELECT player FROM player_roles WHERE digest=? AND side=? '
                                                   'AND role=? AND player<>?', (key, side, role[0], player))}
            if not labels:
                continue
            match = load_match(key)
            if match['map'] != current['map']:
                continue
            for row in summarize(match, weapon=weapon, side=side):
                if row['id'] in labels:
                    samples.append(row)
                    players.add(row['id'])
                    matches.add(key)
    return {**pooled_stats(samples), 'matches': len(matches), 'samples': len(samples),
            'players': len(players), 'role': role[0], 'source': 'manual'}


@app.get('/api/analysis/{digest}/events')
def events(digest: str):
    return load_match(digest)


@app.get('/api/analysis/{digest}/quality')
def data_quality(digest: str):
    match = load_match(digest)
    replay = replay_rounds(readable_replay_path(CACHE, digest))
    fields = {}
    for group, field in [('kills', 'position'), ('kills', 'victim_position'),
                         ('damage', 'hitgroup'), ('shots', 'speed'), ('kills', 'assister_id')]:
        rows = match[group]
        known = sum(field in row if field == 'assister_id' else row.get(field) is not None for row in rows)
        fields[f'{group}.{field}'] = {
            'observed': known, 'total': len(rows),
            'missing_reason': 'not_recorded_or_unavailable' if known < len(rows) else None,
        }
    recorded = match.get('parser_version')
    installed = parser_version()
    return {'match_id': digest, 'schema_version': match.get('schema_version'),
            'parser_version': recorded, 'installed_parser_version': installed,
            'parser_status': ('unknown' if not recorded or not installed else
                              'current' if recorded == installed else 'outdated'),
            'demo_header': match.get('header', {}), 'fields': fields,
            'objective_and_economy_available': all(key in match for key in ('c4', 'purchases', 'economy')),
            'footstep_events': len(match['footsteps']) if 'footsteps' in match else None,
            'replay_rounds': replay, 'total_rounds': len(match['rounds']),
            'missing_replay_reason': 'not_sampled_or_unavailable' if not replay or
            len(replay) < len(match['rounds']) else None}


@app.get('/api/analysis/{digest}/overview')
def cached_overview(digest: str):
    return {'id': digest, **overview(load_match(digest), digest)}


@app.get('/api/analysis/{digest}/replay/{round_number}')
def replay_round(digest: str, round_number: int):
    validate_digest(digest)
    if round_number < 1:
        raise HTTPException(404, '没有此回合的复盘采样')
    try:
        with ZipFile(readable_replay_path(CACHE, digest)) as archive:
            body = archive.read(f'{round_number}.json.gz')
    except (FileNotFoundError, KeyError, BadZipFile) as exc:
        raise HTTPException(404, '没有此回合的复盘采样，请重新导入原 Demo') from exc
    return Response(body, media_type='application/json', headers={'Content-Encoding': 'gzip'})


@app.get('/api/analysis/{digest}/combat')
def combat(digest: str, player: str | None = None,
           team: str | None = Query(None, pattern='^(A|B)$'),
           side: str | None = Query(None, pattern='^(T|CT)$'),
           round_number: int | None = Query(None, ge=1), context: bool = False):
    return combat_report(load_match(digest), readable_replay_path(CACHE, digest), player=player,
                         team=team, side=side, round_number=round_number, context=context)


@app.get('/api/analysis/{digest}/position/{kill_id}')
def position(digest: str, kill_id: int):
    match = load_match(digest)
    kill = next((event for event in match['kills'] if event['id'] == kill_id), None)
    if kill is None:
        raise HTTPException(404, '没有这条击杀记录')
    return position_report(match, kill, readable_replay_path(CACHE, digest))


@app.get('/api/analysis/{digest}/professional/{kill_id}')
def professional_scenes(digest: str, kill_id: int, same_population: bool = False, same_patch: bool = False):
    match = load_match(digest)
    kill = next((event for event in match['kills'] if event['id'] == kill_id), None)
    if kill is None:
        raise HTTPException(404, '没有这条击杀记录')

    def available(key):
        try:
            load_match(key)
        except (HTTPException, OSError, ValueError, EOFError):
            return None
        return replay_rounds(readable_replay_path(CACHE, key))

    populations = {}

    def population_at(key, number, tick):
        address = (key, number)
        if address not in populations:
            source = match if key == digest else load_match(key)
            ticks = {event['tick'] for event in source['kills'] if event['round'] == number}
            populations[address] = scene_populations(CACHE, key, number, ticks)
        return populations[address].get(tick)

    result = compare(CACHE.parent / 'professional.sqlite3', digest, match, kill, available=available,
                     population_at=population_at if same_population else None, same_patch=same_patch)
    result['population'] = population_at(digest, kill['round'], kill['tick'])
    result['flashes'] = scene_flashes(match, kill)
    source_matches = {}
    for scene in result['scenes']:
        scene['population'] = population_at(scene['digest'], scene['round'], scene['tick'])
        key = scene['digest']
        if key not in source_matches:
            source_matches[key] = load_match(key)
        source = source_matches[key]
        event = next((event for event in source['kills'] if event['id'] == scene['kill_id']), None)
        scene['flashes'] = scene_flashes(source, event) if event else {'actor': 'unknown', 'victim': 'unknown'}
    return result


@app.get('/api/analysis/{digest}/aim')
def aim(digest: str, player: str | None = None, weapon: str | None = None,
        side: str | None = Query(None, pattern='^(T|CT)$'),
        round_number: int | None = Query(None, ge=1),
        shot_offset: int = Query(0, ge=0), shot_limit: int = Query(50, ge=1, le=100),
        shot_status: str | None = Query(None, pattern='^(linked|unlinked)$'),
        shot_speed: str | None = Query(None, pattern='^(under_10|10_to_99|100_plus|unknown)$')):
    return aim_report(load_match(digest), player=player, weapon=weapon, side=side, round_number=round_number,
                      shot_offset=shot_offset, shot_limit=shot_limit, shot_status=shot_status, shot_speed=shot_speed)


@app.get('/api/analysis/{digest}/utility')
def utility(digest: str, player: str | None = None,
            side: str | None = Query(None, pattern='^(T|CT)$'), round_number: int | None = Query(None, ge=1),
            utility_type: str | None = Query(None, pattern=UTILITY_FILTER)):
    return utility_report(load_match(digest), player, side, round_number, utility_type)


@app.get('/api/analysis/{digest}/utility/trajectories/{projectile_id}')
def trajectory(digest: str, projectile_id: int):
    tracks = load_match(digest).get('trajectories', {}).get('tracks', [])
    if 1 <= projectile_id <= len(tracks):
        return tracks[projectile_id - 1]
    raise HTTPException(404, '这次投掷没有可用轨迹')


@app.get('/api/analysis/{digest}/utility/throws')
def throw_cards(digest: str, player: str | None = None, side: str | None = Query(None, pattern='^(T|CT)$'),
                round_number: int | None = Query(None, ge=1),
                utility_type: str | None = Query(None, pattern=UTILITY_FILTER),
                offset: int = Query(0, ge=0), limit: int = Query(40, ge=1, le=100)):
    match = load_match(digest)
    tracks = {item['id']: item for item in match.get('trajectories', {}).get('tracks', [])}
    events = match.get('utility', [])
    effects = {item['projectile_id']: item for item in events if item.get('projectile_id') is not None
               and item['action'] in ('start', 'detonate')}
    throws = [e for e in events if e['action'] == 'throw'
              and (player is None or e['actor_id'] == player)
              and (side is None or e['side'] == side)
              and (round_number is None or e['round'] == round_number)
              and (utility_type is None or e['type'] == utility_type)]
    rows = []
    for event in throws[offset:offset + limit]:
        key = event.get('projectile_id')
        impact = effects.get(key)
        rows.append({'throw': {**event, 'kind': 'utility'}, 'impact': {**impact, 'kind': 'utility'} if impact else None,
                     'trajectory_samples': len(tracks.get(key, {}).get('samples', [])),
                     'link_quality': 'inferred' if event.get('projectile_link') == 'launch_window'
                     else event.get('projectile_link')})
    return {'available': 'utility' in match, 'match_id': digest, 'map': match['map'],
            'patch': match.get('header', {}).get('patch_version'), 'total': len(throws), 'rows': rows}

@app.get('/api/analysis/{digest}/effects/{round_number}')
def effects(digest: str, round_number: int):
    match = load_match(digest)
    if not any(rnd['number'] == round_number for rnd in match['rounds']):
        raise HTTPException(404, '没有此回合的道具记录')
    return {'available': 'utility' in match, 'round': round_number, 'effects': round_effects(match, round_number)}


@app.get('/api/analysis/{digest}/coordination')
def coordination(digest: str, player: str | None = None,
                 team: str | None = Query(None, pattern='^(A|B)$'),
                 side: str | None = Query(None, pattern='^(T|CT)$'),
                 round_number: int | None = Query(None, ge=1)):
    return coordination_report(load_match(digest), player=player, team=team, side=side, round_number=round_number)


def _m1_m2_m3_validate_round(match, round_number):
    if round_number is not None and not any(r['number'] == round_number for r in match.get('rounds', [])):
        raise HTTPException(404, '没有此回合的记录')


def _m1_m2_m3_validate_player(match, player, round_number=None):
    if player is None:
        return
    known = {p['id'] for p in match.get('players', [])}
    if player not in known:
        raise HTTPException(404, '没有此玩家的记录')
    rounds = [r for r in match.get('rounds', [])
              if round_number is None or r['number'] == round_number]
    if rounds and not any(player in r.get('players', {}) for r in rounds):
        raise HTTPException(404, '该玩家没有此回合的记录')


@app.get('/api/analysis/{digest}/m1')
def m1_endpoint(digest: str, player: str | None = None,
                side: str | None = Query(None, pattern='^(T|CT)$'),
                round_number: int | None = Query(None, ge=1)):
    match = load_match(digest)
    _m1_m2_m3_validate_round(match, round_number)
    _m1_m2_m3_validate_player(match, player, round_number)
    archive = readable_replay_path(CACHE, digest)
    report = m1_report(match, archive if archive.is_file() else None,
                       player=player, side=side, round_number=round_number)
    if report.get('status') in ('unknown_round', 'unknown_player', 'no_rounds_for_filter'):
        raise HTTPException(404, '该筛选条件下没有可用的 M1 记录')
    return report


@app.get('/api/analysis/{digest}/m2')
def m2_endpoint(digest: str, round_number: int | None = Query(None, ge=1),
                tick: int | None = Query(None, ge=0),
                player: str | None = None,
                economy_tier: str | None = Query(None, pattern='^(pistol|eco|half_buy|force|full_buy|unknown)$')):
    match = load_match(digest)
    _m1_m2_m3_validate_round(match, round_number)
    _m1_m2_m3_validate_player(match, player, round_number)
    archive = readable_replay_path(CACHE, digest)
    report = m2_report(match, archive if archive.is_file() else None,
                       round_number=round_number, tick=tick, player=player, economy_tier=economy_tier)
    if report.get('status') in ('unknown_round', 'unknown_player'):
        raise HTTPException(404, '该筛选条件下没有可用的 M2 记录')
    return report


@app.get('/api/analysis/{digest}/m3')
def m3_endpoint(digest: str, player: str | None = None,
                difficulty: str = Query('all', pattern='^(all|solo_easy|team_medium|pro_hard)$')):
    match = load_match(digest)
    _m1_m2_m3_validate_player(match, player)
    archive = readable_replay_path(CACHE, digest)
    return m3_report(match, archive=archive if archive.is_file() else None,
                     player=player, difficulty=difficulty)


@app.get('/api/analysis/{digest}/timeline')
def timeline(digest: str, player: str | None = None, weapon: str | None = None,
             side: str | None = Query(None, pattern='^(T|CT)$'),
             round_number: int | None = Query(None, ge=1),
             focus: str = Query('all', pattern='^(all|key|kills|opening_kills|opening_deaths|utility|c4)$'),
             utility_type: str | None = Query(None, pattern=UTILITY_FILTER),
             tick_from: int | None = Query(None, ge=0), tick_to: int | None = Query(None, ge=0)):
    if tick_from is not None and tick_to is not None and tick_from > tick_to:
        raise HTTPException(422, '起始 tick 不能晚于结束 tick')
    match = load_match(digest)
    rounds = {rnd['number']: {**rnd, 'events': []} for rnd in match['rounds']
              if round_number is None or rnd['number'] == round_number}
    if focus == 'all':
        kinds = ('shots', 'utility', 'damage', 'kills', 'c4')
    elif focus == 'key':
        kinds = ('kills', 'c4')
    elif focus == 'utility':
        kinds = ('utility', 'damage')
    elif focus == 'c4':
        kinds = ('c4',)
    else:
        kinds = ('kills',)
    utility_shots = {event['shot_id'] for event in match.get('utility', []) if 'shot_id' in event}

    def matches_role(steamid, event_side):
        return (not player or player == steamid) and (not side or side == event_side)

    for kind in kinds:
        for event in match.get(kind, []):
            rnd = rounds.get(event['round'])
            if rnd is None or (weapon and weapon != event.get('weapon')):
                continue
            if (tick_from is not None and event['tick'] < tick_from or
                    tick_to is not None and event['tick'] > tick_to):
                continue
            if kind == 'shots' and event['id'] in utility_shots:
                continue
            if focus == 'utility':
                event_type = UTILITY_WEAPONS.get(event['weapon']) if kind == 'damage' else event['type']
                if not event_type or (utility_type and event_type != utility_type):
                    continue
            actor = matches_role(event['actor_id'], event['side'])
            victim = 'victim_id' in event and matches_role(event['victim_id'], event['victim_side'])
            opening = kind == 'kills' and event['id'] == rnd['opening_kill']
            if focus == 'key':
                include = (actor or victim) and (opening or event.get('action') in
                                                 ('bomb_planted', 'bomb_defused', 'bomb_exploded'))
            elif focus == 'opening_deaths':
                include = opening and victim
            elif focus == 'opening_kills':
                include = opening and actor
            elif focus == 'kills':
                include = event['enemy'] and actor
            else:
                include = actor or victim
            if include:
                rnd['events'].append({**event, 'kind': kind, 'opening': opening,
                                      'offset_ticks': event['tick'] - rnd['live_tick']})
    order = {'shots': 0, 'utility': 1, 'damage': 2, 'kills': 3, 'c4': 4}
    for rnd in rounds.values():
        rnd['events'].sort(key=lambda e: (e['tick'], order[e['kind']], e['id']))
    return {'players': match['players'], 'rounds': list(rounds.values())}

@app.get('/tactics')
def tactics_page():
    """Drop a demo here to get the per-round tactic timeline."""
    return FileResponse(Path(__file__).with_name('tactics.html'), media_type='text/html; charset=utf-8')


@app.get('/api/analysis/{digest}/player-awareness')
def player_awareness_report(digest: str, player: str | None = Query(None, min_length=1)):
    """Per-player risk profile. Omit `player` to get every player at once."""
    match = load_match(digest)
    names = {p['id']: p['name'] for p in match.get('players', ())}
    if player is not None and player not in names:
        raise HTTPException(404, '这场没有该玩家')
    frames = {}
    try:
        with ZipFile(readable_replay_path(CACHE, digest)) as archive:
            for entry in archive.namelist():
                if entry.endswith('.json.gz'):
                    frames[int(entry.split('.')[0])] = json.loads(
                        gzip.decompress(archive.read(entry)))['frames']
    except (FileNotFoundError, BadZipFile) as exc:
        raise HTTPException(404, '没有回放缓存，请重新导入原 Demo') from exc
    from .player_awareness import player_report
    if player is not None:
        return player_report(match, frames, player)
    reports = [player_report(match, frames, pid) for pid in names]
    # 按"风险局面里的阵亡率"排序：同一类局面里谁更容易死，才是可操作的差异。
    reports.sort(key=lambda item: -((item.get('focus') or {}).get('death_rate_pct') or 0))
    return {'map': match.get('map'), 'players': reports}


@app.get('/api/analysis/{digest}/deaths')
def death_reviews(digest: str, round_number: int = Query(..., ge=1)):
    """Causal review of every death in one round."""
    match = load_match(digest)
    if not any(rnd.get('number') == round_number for rnd in match.get('rounds', ())):
        raise HTTPException(404, '没有这个回合')
    try:
        with ZipFile(readable_replay_path(CACHE, digest)) as archive:
            replay = json.loads(gzip.decompress(archive.read(f'{round_number}.json.gz')))
    except (FileNotFoundError, KeyError, BadZipFile) as exc:
        raise HTTPException(404, '没有该回合的回放缓存，请重新导入原 Demo') from exc
    names = {p['id']: p['name'] for p in match.get('players', ())}
    from .death_review import review_death
    reviews = [review_death(match, replay, kill, names=names)
               for kill in match.get('kills', ())
               if kill.get('round') == round_number and kill.get('enemy')]
    reviews.sort(key=lambda item: item['tick'])
    return {'round': round_number, 'deaths': reviews}


@app.get('/api/analysis/{digest}/narrative')
def round_narrative(digest: str, round_number: int = Query(..., ge=1)):
    """The round as a coach would summarise it: phases, turning points, story."""
    match = load_match(digest)
    if not any(rnd.get('number') == round_number for rnd in match.get('rounds', ())):
        raise HTTPException(404, '没有这个回合')
    try:
        with ZipFile(readable_replay_path(CACHE, digest)) as archive:
            replay = json.loads(gzip.decompress(archive.read(f'{round_number}.json.gz')))
    except (FileNotFoundError, KeyError, BadZipFile) as exc:
        raise HTTPException(404, '没有该回合的回放缓存，请重新导入原 Demo') from exc
    tactics_report = match.get('tactics') or {}
    tactics_round = next((r for r in tactics_report.get('rounds', ()) if r.get('number') == round_number), None)
    round_info = next(r for r in match['rounds'] if r['number'] == round_number)
    from . import economy as economy_module
    from .narrative import analyze_round
    try:
        economy = economy_module.round_economy(match, round_info)
    except Exception:
        economy = {}
    return analyze_round(match, round_number, replay.get('frames') or [],
                         tactics_round=tactics_round, economy=economy)


@app.get('/api/analysis/{digest}/profile')
def pro_similarity(digest: str):
    """Behaviour profile for one match, scored against the pro baseline."""
    match = load_match(digest)
    frames = {}
    try:
        with ZipFile(readable_replay_path(CACHE, digest)) as archive:
            for entry in archive.namelist():
                if entry.endswith('.json.gz'):
                    frames[int(entry.split('.')[0])] = json.loads(
                        gzip.decompress(archive.read(entry)))['frames']
    except (FileNotFoundError, BadZipFile) as exc:
        raise HTTPException(404, '没有回放缓存，请重新导入原 Demo') from exc
    from .profile import (aggregate_metrics, moment_metrics, per_round_metrics,
                          score_interval, similarity, verdict)
    metrics = moment_metrics(match, frames)
    result = similarity(metrics, map_name=match.get('map'))
    interval = score_interval(match, frames, map_name=match.get('map'))
    return {**result, 'metrics': metrics, 'interval': interval,
            'verdict': verdict(result['score'])}


@app.get('/api/analysis/{digest}/insight')
def insight_report(digest: str, round_number: int = Query(..., ge=1), tick: int = Query(..., ge=0),
                   player: str = Query(..., min_length=1)):
    """Coach-style read for one player at one tick: facts, ranked reads, gaps."""
    match = load_match(digest)
    if not any(rnd.get('number') == round_number for rnd in match.get('rounds', ())):
        raise HTTPException(404, '没有这个回合')
    try:
        with ZipFile(readable_replay_path(CACHE, digest)) as archive:
            replay = json.loads(gzip.decompress(archive.read(f'{round_number}.json.gz')))
    except (FileNotFoundError, KeyError, BadZipFile) as exc:
        raise HTTPException(404, '没有该回合的回放缓存，请重新导入原 Demo') from exc
    tactics_report = match.get('tactics') or {}
    tactics_round = next((r for r in tactics_report.get('rounds', ()) if r.get('number') == round_number), None)
    from .insight import explain_from_match
    names = {p['id']: p['name'] for p in match.get('players', ())}
    if player not in names:
        raise HTTPException(404, '这场没有该玩家')
    return explain_from_match(match, replay, tick, player, names=names, tactics_round=tactics_round)


@app.get('/api/version')
def version_info():
    """Build identity and source fingerprint, for tracing a leaked build."""
    from .build_info import info
    return info()


@app.get('/awareness')
def awareness_page():
    """Focused awareness review: compressed radar viewer plus evidence panel."""
    return FileResponse(Path(__file__).with_name('awareness.html'), media_type='text/html; charset=utf-8')


def optional_page(name, media='text/html; charset=utf-8'):
    """Serve an optional page, with a clear 404 while it is not built yet."""
    path = Path(__file__).with_name(name)
    if not path.is_file():
        raise HTTPException(404, '该页面还没有生成')
    return FileResponse(path, media_type=media)


@app.get('/practice')
def practice_page():
    """Opt-in, browser-only practice timer assistant (read-only screen slice)."""
    return optional_page('practice.html')


@app.get('/practice.js')
def practice_script():
    return optional_page('practice.js', 'application/javascript; charset=utf-8')


@app.get('/viewer/{asset:path}')
def official_viewer_asset(asset: str):
    if not viewer_bridge.ASSETS.fullmatch(asset):
        raise HTTPException(404, '未找到地图资源')
    path = viewer_bridge.ROOT / asset
    if not path.is_file():
        raise HTTPException(404, '本机缺少查看器资源')
    return FileResponse(path)


@app.get('/api/analysis/{digest}/viewer/{number}')
def report_viewer_round(digest: str, number: int):
    match = load_match(digest)
    if match['map'] not in viewer_bridge.MAPS or not any(r['number']==number for r in match['rounds']):
        raise HTTPException(404, '没有对应的地图或回合')
    sample = viewer_bridge.SAMPLES.get(digest)
    if sample and (viewer_bridge.ROOT / 'assets' / sample).is_file():
        return FileResponse(viewer_bridge.ROOT / 'assets' / sample, media_type='application/json',headers={'Content-Encoding':'gzip'})
    try:
        return viewer_bridge.from_cache(CACHE,digest,number,match)
    except (FileNotFoundError, KeyError, BadZipFile) as exc:
        raise HTTPException(404,'该回合没有可读取的复盘缓存') from exc
