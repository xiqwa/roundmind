"""Local analysis app. Run separately from the metadata collector."""
import gzip
import hashlib
import json
import logging
import os
import re
import sqlite3
import tempfile
import threading
import weakref
from collections import OrderedDict
from contextlib import closing
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal
from urllib.parse import unquote, urlparse
from zipfile import BadZipFile, ZipFile

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers, MutableHeaders
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .aim import aim_report
from .coach import coach_router
from .combat import combat_report, identify_teams
from .coordination import coordination_report
from .demo import COACH_EXTENSION_VERSION, SCHEMA_VERSION, parse_demo, parser_version, summarize, validate_demo_header
from .effects import round_effects
from .position import find_geometry, geometry_map_names, position_report
from .professional import catalog, compare, scene_flashes, scene_populations
from .radar import radar_for, radar_map_names
from .tactics.api import router as tactics_router
from .replay import build_replay, clear_replay_caches, replay_path, replay_rounds
from .utility import UTILITY_TYPES, UTILITY_WEAPONS, summarize_utility

try:
    import pydantic_core as _pydantic_core
except ImportError:  # pragma: no cover
    _pydantic_core = None

CACHE = Path(os.getenv('ROUNDMIND_CACHE', './data/analysis'))
PROJECT = Path(__file__).resolve().parents[1]
MAX_BYTES = 1024**3
UTILITY_FILTER = '^(' + '|'.join(UTILITY_TYPES) + ')$'
LOOPBACK_HOSTS = frozenset({'127.0.0.1', 'localhost', '::1', '[::1]'})
MUTATING_METHODS = frozenset({'POST', 'PUT', 'PATCH', 'DELETE'})

_MAX_MATCH_MEM_CACHE = 16
_MATCH_CACHE_LOCK = threading.Lock()
_MATCH_CACHE: OrderedDict[tuple[str, int, int], dict[str, Any]] = OrderedDict()


class _KeyedLock:
    __slots__ = ('lock', '__weakref__')

    def __init__(self) -> None:
        self.lock = threading.Lock()


_DIGEST_LOCKS_GUARD = threading.Lock()
_DIGEST_LOCKS: weakref.WeakValueDictionary[str, _KeyedLock] = weakref.WeakValueDictionary()


def _digest_lock(digest: str) -> _KeyedLock:
    with _DIGEST_LOCKS_GUARD:
        entry = _DIGEST_LOCKS.get(digest)
        if entry is None:
            entry = _KeyedLock()
            _DIGEST_LOCKS[digest] = entry
        return entry


def _dumps_bytes(data: Any) -> bytes:
    if _pydantic_core is not None:
        return _pydantic_core.to_json(data)
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode('utf-8')


def _loads_bytes(raw: bytes) -> Any:
    if _pydantic_core is not None:
        return _pydantic_core.from_json(raw)
    return json.loads(raw)


class FastJSONResponse(Response):
    media_type = 'application/json'

    def render(self, content: Any) -> bytes:
        if content is None:
            return b'null'
        return _dumps_bytes(content)


def _is_loopback_url(url_value: str) -> bool:
    if not url_value or url_value.strip().lower() == 'null':
        return False
    try:
        parsed = urlparse(url_value)
    except ValueError:
        return False
    if parsed.scheme not in ('http', 'https'):
        return False
    host = (parsed.hostname or '').lower()
    return host in LOOPBACK_HOSTS


class LoopbackSecurityAndETagMiddleware:
    """Pure-ASGI loopback CSRF protection, security headers, and weak ETag revalidation."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            await self.app(scope, receive, send)
            return

        method = scope.get('method', 'GET').upper()
        req_headers = Headers(scope=scope)

        if method in MUTATING_METHODS:
            sec_site = req_headers.get('sec-fetch-site', '').strip().lower()
            if sec_site == 'cross-site':
                resp = FastJSONResponse({'detail': '拒绝跨站浏览器修改请求'}, status_code=403)
                await resp(scope, receive, send)
                return
            origin = req_headers.get('origin')
            if origin is not None:
                if not _is_loopback_url(origin):
                    resp = FastJSONResponse({'detail': '拒绝非本机回环来源（Origin）的修改请求'}, status_code=403)
                    await resp(scope, receive, send)
                    return
            else:
                referer = req_headers.get('referer')
                if referer is not None and not _is_loopback_url(referer):
                    resp = FastJSONResponse({'detail': '拒绝非本机回环来源（Referer）的修改请求'}, status_code=403)
                    await resp(scope, receive, send)
                    return

        path = scope.get('path', '')
        is_api_get = method == 'GET' and path.startswith('/api/')
        if_none_match = req_headers.get('if-none-match') if is_api_get else None
        pending_start = None

        async def wrapped_send(message):
            nonlocal pending_start
            msg_type = message['type']
            if msg_type == 'http.response.start':
                headers = MutableHeaders(raw=message.setdefault('headers', []))
                headers.setdefault('x-content-type-options', 'nosniff')
                headers.setdefault('x-frame-options', 'DENY')
                headers.setdefault('referrer-policy', 'same-origin')
                if is_api_get and message.get('status') == 200:
                    pending_start = message
                    return
                await send(message)
                return

            if msg_type == 'http.response.body' and pending_start is not None:
                start_msg = pending_start
                pending_start = None
                more_body = message.get('more_body', False)
                body = message.get('body', b'')
                if not more_body:
                    headers = MutableHeaders(raw=start_msg['headers'])
                    etag = headers.get('etag')
                    if not etag:
                        digest = hashlib.blake2b(body, digest_size=8).hexdigest()
                        etag = f'W/"{digest}"'
                        headers['etag'] = etag
                    headers.setdefault('cache-control', 'private, no-cache')
                    if if_none_match:
                        candidates = [token.strip() for token in if_none_match.split(',')]
                        if '*' in candidates or etag in candidates:
                            start_msg['status'] = 304
                            for drop in ('content-length', 'content-encoding', 'content-type'):
                                if drop in headers:
                                    del headers[drop]
                            await send(start_msg)
                            await send({'type': 'http.response.body', 'body': b'', 'more_body': False})
                            return
                await send(start_msg)
                await send(message)
                return

            await send(message)

        await self.app(scope, receive, wrapped_send)


app = FastAPI(
    title='RoundMind Demo Analysis',
    docs_url=None,
    redoc_url=None,
    default_response_class=FastJSONResponse,
)
app.add_middleware(LoopbackSecurityAndETagMiddleware)
app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=5)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1', 'localhost', '[::1]', '::1'])


app.include_router(coach_router)
app.include_router(tactics_router)


def clear_match_caches() -> None:
    with _MATCH_CACHE_LOCK:
        _MATCH_CACHE.clear()
    read_match_card.cache_clear()
    clear_replay_caches()


def cache_path(digest):
    validate_digest(digest)
    return CACHE / f'v{SCHEMA_VERSION}-{digest}.json.gz'


def validate_digest(digest):
    if not isinstance(digest, str) or not digest.isascii() or not re.fullmatch(r'[a-f0-9]{64}', digest):
        raise HTTPException(404, '未找到该分析')


def _store_match_mem_cache(sig: tuple[str, int, int], match: dict[str, Any]) -> None:
    with _MATCH_CACHE_LOCK:
        _MATCH_CACHE[sig] = match
        _MATCH_CACHE.move_to_end(sig)
        while len(_MATCH_CACHE) > _MAX_MATCH_MEM_CACHE:
            _MATCH_CACHE.popitem(last=False)


def _load_match_from_path(path: Path) -> dict[str, Any]:
    stat = path.stat()
    sig = (str(path.resolve()), stat.st_mtime_ns, stat.st_size)
    with _MATCH_CACHE_LOCK:
        cached = _MATCH_CACHE.get(sig)
        if cached is not None:
            _MATCH_CACHE.move_to_end(sig)
            return cached
    raw = gzip.decompress(path.read_bytes())
    match = _loads_bytes(raw)
    if not isinstance(match, dict):
        raise ValueError('Invalid match cache payload')
    _store_match_mem_cache(sig, match)
    return match


def write_match_cache(match: dict[str, Any], digest: str) -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    target = cache_path(digest)
    payload = _dumps_bytes(match)
    compressed = gzip.compress(payload, compresslevel=6)
    with tempfile.NamedTemporaryFile(dir=CACHE, suffix='.tmp', delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(compressed)
    try:
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    try:
        stat = target.stat()
        _store_match_mem_cache((str(target.resolve()), stat.st_mtime_ns, stat.st_size), match)
    except OSError:
        pass
    return target


def load_match(digest, *, allow_legacy=True):
    validate_digest(digest)
    path = CACHE / f'v{SCHEMA_VERSION}-{digest}.json.gz'
    if allow_legacy and not path.is_file():
        for version in range(SCHEMA_VERSION - 1, 0, -1):
            candidate = CACHE / f'v{version}-{digest}.json.gz'
            if candidate.is_file():
                path = candidate
                break
    try:
        return _load_match_from_path(path)
    except FileNotFoundError as exc:
        raise HTTPException(404, '未找到该分析') from exc


def analyze(path, digest):
    validate_digest(digest)
    key_lock = _digest_lock(digest)
    with key_lock.lock:
        replay = replay_path(CACHE, digest)
        target = cache_path(digest)
        if target.is_file():
            try:
                match = load_match(digest, allow_legacy=False)
            except (OSError, ValueError, EOFError):
                match = None
            else:
                recorded = match.get('parser_version')
                installed = parser_version()
                if (recorded and installed and recorded != installed) or (
                    match.get('source') == 'demo' and match.get('coach_extension_version') != COACH_EXTENSION_VERSION
                ):
                    match = None
            if match is not None:
                if replay_rounds(replay) is None:
                    build_replay(path, match, replay)
                return match, True
        try:
            match = parse_demo(path)
        except ValueError as exc:
            raise HTTPException(422, f'Demo 解析失败：{exc}') from exc
        except Exception as exc:
            msg = str(exc).lower()
            if any(token in msg for token in ('eof', 'truncat', 'unexpected end', 'out of bounds', 'protobuf')):
                raise HTTPException(422, 'Demo 文件不完整或已截断，请确认录像已完整保存') from exc
            raise HTTPException(422, f'Demo 解析失败：{exc}') from exc
        except BaseException as exc:
            # PyO3 reports a Rust parser panic outside the Exception hierarchy.
            logging.getLogger(__name__).exception('Demo parser raised a non-standard exception')
            if type(exc).__module__ == 'pyo3_runtime' and type(exc).__name__ == 'PanicException':
                raise HTTPException(422, 'Demo 文件损坏、已截断或解析器不支持该录像') from exc
            raise
        write_match_cache(match, digest)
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
    validate_digest(digest)
    try:
        return (CACHE / f'filename-{digest}.txt').read_text(encoding='utf-8')
    except (OSError, UnicodeError):
        return None


@lru_cache(maxsize=256)
def read_match_card(path, digest, modified, size):
    return match_card(_load_match_from_path(Path(path)), digest, Path(path))


@app.get('/api/health')
def health():
    return {'status': 'ok', 'service': 'roundmind-analysis', 'schema_version': SCHEMA_VERSION}


@app.get('/api/matches')
def match_library():
    matches = {}
    unreadable = set()
    for version in range(SCHEMA_VERSION, 0, -1):
        for path in CACHE.glob(f'v{version}-*.json.gz'):
            digest = path.name.removeprefix(f'v{version}-').removesuffix('.json.gz')
            if digest in matches or not digest.isascii() or not re.fullmatch(r'[a-f0-9]{64}', digest):
                continue
            try:
                stat = path.stat()
                card = read_match_card(path, digest, stat.st_mtime_ns, stat.st_size)
                matches[digest] = {**card, 'filename': imported_name(digest)}
            except (OSError, ValueError, EOFError, KeyError, TypeError):
                unreadable.add(digest)
    return FastJSONResponse({
        'matches': sorted(matches.values(), key=lambda card: (card['cache_date'], card['id']), reverse=True),
        'unreadable': len(unreadable - matches.keys()),
    })


def overview(match, digest):
    radar, _ = radar_for(match['map'])
    patch = match.get('header', {}).get('patch_version')
    mesh = find_geometry(match['map'], patch)
    return {'map': match['map'], 'players': match['players'], 'filename': imported_name(digest),
            'schema_version': match.get('schema_version'), 'patch': patch,
            'rounds': [{k: v for k, v in rnd.items() if k != 'players'} for rnd in match['rounds']],
            'weapons': sorted({event['weapon'] for kind in ('kills', 'damage', 'shots') for event in match[kind]}),
            'stats': summarize(match), 'utility': utility_report(match),
            'replay_rounds': replay_rounds(replay_path(CACHE, digest)) or [], 'radar': radar,
            'geometry': mesh.describe(patch) if mesh else None}


def utility_report(match, player=None, side=None, round_number=None, utility_type=None):
    available = 'utility' in match
    return {'available': available, 'trajectory_status': match.get('trajectories', {}).get('status'),
            'stats': summarize_utility(match, player, side, round_number, utility_type) if available else []}


@app.get('/api/professional/catalog')
def professional_catalog(map_name: str | None = None):
    return {'matches': catalog(CACHE.parent / 'professional.sqlite3', map_name)}


def map_capabilities():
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
    maps = []
    for name in names:
        radar, _ = radar_for(name)
        demos = by_map.get(name, [])
        mesh = find_geometry(name, None)
        maps.append({'map': name,
                     'geometry': mesh is not None,
                     'radar': radar is not None,
                     'geometry_manifest': mesh.describe(None) if mesh else None,
                     'radar_asset_version': radar.get('asset_version') if radar else None,
                     'validated_demos': len(demos),
                     'validated_rounds': sum(int(item.get('rounds', 0)) for item in demos)})
    return {'release': manifest.get('client_version'), 'patch': manifest.get('patch_version'),
            'maps': maps,
            'summary': {'maps': len(maps),
                        'geometry': sum(item['geometry'] for item in maps),
                        'radar': sum(item['radar'] for item in maps),
                        'validated_maps': sum(bool(item['validated_demos']) for item in maps),
                        'validated_demos': sum(item['validated_demos'] for item in maps)}}


@app.get('/')
def index():
    return FileResponse(Path(__file__).with_name('analysis.html'), media_type='text/html; charset=utf-8')


@app.get('/assets/{name}')
def asset(name: str):
    surface = re.fullmatch(r'stone(?:[0-2]-(?:Diffuse|nor_gl|arm)|[34]-Diffuse)\.jpg', name)
    if not surface and name not in {'roundmind-icon.png', 'board.jpg', 'court.png', 'studio.css', 'font.css'}:
        raise HTTPException(404)
    return FileResponse(
        Path(__file__).with_name('assets') / name,
        media_type='image/jpeg' if name.endswith('.jpg') else { 'studio.css':'text/css', 'font.css':'text/css'}.get(name,'image/png'),
        headers={'Cache-Control': 'private, max-age=3600'},
    )


@app.get('/api/maps')
def maps():
    return map_capabilities()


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
                    'replay_rounds': set(replay_rounds(replay_path(CACHE, digest)) or []),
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
    content_type = request.headers.get('content-type', '').partition(';')[0].strip().lower()
    if content_type != 'application/json':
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
    return sorted(reviews, key=lambda row: (priority.get(row['stage'], 9), row['kill']['id']))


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
    content_type = request.headers.get('content-type', '').partition(';')[0].strip().lower()
    if content_type != 'application/json':
        raise HTTPException(415)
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


@app.get('/replay3d.mjs')
def replay3d_script():
    return FileResponse(Path(__file__).with_name('replay3d.mjs'), media_type='application/javascript; charset=utf-8')


@app.get('/mirror.mjs')
def mirror_script():
    return FileResponse(Path(__file__).with_name('mirror.mjs'), media_type='application/javascript; charset=utf-8')


@app.get('/vendor/three/{name}')
def three_module(name: str):
    if name not in {'three.module.min.js', 'three.core.min.js', 'OrbitControls.js'}:
        raise HTTPException(404)
    path = Path(__file__).with_name('vendor') / 'three' / name
    if not path.is_file():
        raise HTTPException(404)
    return FileResponse(
        path,
        media_type='application/javascript; charset=utf-8',
        headers={'Cache-Control': 'private, max-age=3600'},
    )


@app.get('/api/analysis/{digest}/mesh')
def collision_mesh(digest: str):
    match = load_match(digest)
    asset_obj = find_geometry(match.get('map'), match.get('header', {}).get('patch_version'))
    if asset_obj is None:
        raise HTTPException(404, '本机没有此地图的碰撞网格')
    return FileResponse(asset_obj.path, media_type='application/octet-stream')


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


@app.get('/coach_tactics.js')
def coach_tactics_script():
    return FileResponse(Path(__file__).with_name('coach_tactics.js'), media_type='application/javascript; charset=utf-8')


@app.get('/api/maps/{map_name}/radar/{layer}')
def radar_image(map_name: str, layer: str):
    if not (map_name.isascii() and re.fullmatch(r'[a-z0-9_]{1,64}', map_name)
            and layer.isascii() and re.fullmatch(r'[a-z0-9_]{1,32}', layer)):
        raise HTTPException(404, '本机没有此雷达底图')
    _, images = radar_for(map_name)
    if layer not in images:
        raise HTTPException(404, '本机没有此雷达底图')
    return FileResponse(
        images[layer],
        media_type='image/png',
        headers={'Cache-Control': 'private, max-age=3600'},
    )


@app.post('/api/analysis')
async def upload(request: Request):
    # A cross-site form cannot send this content type without a CORS preflight.
    content_type = request.headers.get('content-type', '').partition(';')[0].strip().lower()
    if content_type != 'application/octet-stream':
        raise HTTPException(415, '请选择 .dem 文件')
    raw_len = request.headers.get('content-length')
    if raw_len is not None:
        try:
            declared = int(raw_len)
        except ValueError as exc:
            raise HTTPException(400, '无效的 Content-Length 请求头') from exc
        if declared < 0:
            raise HTTPException(400, '无效的 Content-Length 请求头')
        if declared > MAX_BYTES:
            raise HTTPException(413, 'Demo 超过 1 GiB')

    CACHE.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    size = 0
    header_buf = bytearray()
    header_checked = False
    path: Path | None = None
    stream_handle = None

    try:
        async for chunk in request.stream():
            if not chunk:
                continue
            size += len(chunk)
            if size > MAX_BYTES:
                raise HTTPException(413, 'Demo 超过 1 GiB')
            digest.update(chunk)
            if not header_checked:
                header_buf.extend(chunk)
                if len(header_buf) >= 16:
                    try:
                        validate_demo_header(bytes(header_buf[:16]))
                    except ValueError as exc:
                        raise HTTPException(422, f'Demo 解析失败：{exc}') from exc
                    header_checked = True
                    tmp = tempfile.NamedTemporaryFile(dir=CACHE, suffix='.dem', delete=False)
                    path = Path(tmp.name)
                    stream_handle = tmp
                    await run_in_threadpool(stream_handle.write, bytes(header_buf))
                    header_buf.clear()
            else:
                await run_in_threadpool(stream_handle.write, chunk)

        if not header_checked:
            try:
                validate_demo_header(bytes(header_buf))
            except ValueError as exc:
                raise HTTPException(422, f'Demo 解析失败：{exc}') from exc

        if stream_handle is not None:
            await run_in_threadpool(stream_handle.close)
            stream_handle = None

        key = digest.hexdigest()
        match, cached = await run_in_threadpool(analyze, path, key)
        supplied = request.headers.get('x-roundmind-filename', '')
        if supplied:
            label = unquote(supplied).replace(chr(92), '/').rsplit('/', 1)[-1]
            label = ''.join(char for char in label[:255] if char.isprintable())
            if label.lower().endswith('.dem'):
                name_lock = _digest_lock(key)
                with name_lock.lock:
                    try:
                        with (CACHE / f'filename-{key}.txt').open('x', encoding='utf-8') as metadata:
                            metadata.write(label)
                    except FileExistsError:
                        pass
        return FastJSONResponse({'id': key, 'cached': cached, **overview(match, key)})
    finally:
        if stream_handle is not None:
            try:
                stream_handle.close()
            except OSError:
                pass
        if path is not None:
            path.unlink(missing_ok=True)


@app.get('/api/analysis/{digest}/stats')
def stats(digest: str, player: str | None = None, weapon: str | None = None,
          side: str | None = Query(None, pattern='^(T|CT)$'), round_number: int | None = Query(None, ge=1)):
    return FastJSONResponse(summarize(load_match(digest), player, weapon, side, round_number))


@app.get('/api/player-history')
def player_history(player: str = Query(pattern=r'^[0-9]{17}$'),
                   match_id: list[str] = Query(min_length=1, max_length=20),
                   side: str | None = Query(None, pattern='^(T|CT)$'), weapon: str | None = None):
    rows, skipped = [], []
    for digest in dict.fromkeys(match_id):
        match = load_match(digest)
        player_stats = summarize(match, player, weapon, side)
        if not player_stats:
            skipped.append(digest)
            continue
        row, = player_stats
        rows.append({'match_id': digest, 'filename': imported_name(digest), 'map': match['map'],
                     'patch': match.get('header', {}).get('patch_version'), 'stats': row})
    return FastJSONResponse({'definition_version': 'basic-v1', 'matches': rows, 'no_participation': skipped})


@app.get('/api/analysis/{digest}/events')
def events(digest: str):
    return FastJSONResponse(load_match(digest))


@app.get('/api/analysis/{digest}/quality')
def data_quality(digest: str):
    match = load_match(digest)
    replay = replay_rounds(replay_path(CACHE, digest))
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
    return FastJSONResponse({'match_id': digest, 'schema_version': match.get('schema_version'),
            'parser_version': recorded, 'installed_parser_version': installed,
            'parser_status': ('unknown' if not recorded or not installed else
                              'current' if recorded == installed else 'outdated'),
            'demo_header': match.get('header', {}), 'fields': fields,
            'objective_and_economy_available': all(key in match for key in ('c4', 'purchases', 'economy')),
            'replay_rounds': replay, 'total_rounds': len(match['rounds']),
            'missing_replay_reason': 'not_sampled_or_unavailable' if not replay or
            len(replay) < len(match['rounds']) else None})


@app.get('/api/analysis/{digest}/overview')
def cached_overview(digest: str):
    return FastJSONResponse({'id': digest, **overview(load_match(digest), digest)})


@app.get('/api/analysis/{digest}/replay/{round_number}')
def replay_round(digest: str, round_number: int):
    validate_digest(digest)
    if round_number < 1:
        raise HTTPException(404, '没有此回合的复盘采样')
    try:
        with ZipFile(replay_path(CACHE, digest)) as archive:
            body = archive.read(f'{round_number}.json.gz')
    except (FileNotFoundError, KeyError, BadZipFile) as exc:
        raise HTTPException(404, '没有此回合的复盘采样，请重新导入原 Demo') from exc
    return Response(body, media_type='application/json', headers={'Content-Encoding': 'gzip'})


@app.get('/api/analysis/{digest}/combat')
def combat(digest: str, player: str | None = None,
           team: str | None = Query(None, pattern='^(A|B)$'),
           side: str | None = Query(None, pattern='^(T|CT)$'),
           round_number: int | None = Query(None, ge=1), context: bool = False):
    return FastJSONResponse(combat_report(load_match(digest), replay_path(CACHE, digest), player=player,
                            team=team, side=side, round_number=round_number, context=context))


@app.get('/api/analysis/{digest}/position/{kill_id}')
def position(digest: str, kill_id: int):
    match = load_match(digest)
    kill = next((event for event in match['kills'] if event['id'] == kill_id), None)
    if kill is None:
        raise HTTPException(404, '没有这条击杀记录')
    return FastJSONResponse(position_report(match, kill, replay_path(CACHE, digest)))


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
        return replay_rounds(replay_path(CACHE, key))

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
        shot_status: str | None = Query(None, pattern='^(linked|unlinked)$')):
    return FastJSONResponse(aim_report(load_match(digest), player=player, weapon=weapon, side=side,
                            round_number=round_number, shot_offset=shot_offset, shot_limit=shot_limit,
                            shot_status=shot_status))


@app.get('/api/analysis/{digest}/utility')
def utility(digest: str, player: str | None = None,
            side: str | None = Query(None, pattern='^(T|CT)$'), round_number: int | None = Query(None, ge=1),
            utility_type: str | None = Query(None, pattern=UTILITY_FILTER)):
    return FastJSONResponse(utility_report(load_match(digest), player, side, round_number, utility_type))


@app.get('/api/analysis/{digest}/utility/trajectories/{projectile_id}')
def trajectory(digest: str, projectile_id: int):
    tracks = load_match(digest).get('trajectories', {}).get('tracks', [])
    if 1 <= projectile_id <= len(tracks):
        return FastJSONResponse(tracks[projectile_id - 1])
    raise HTTPException(404, '这次投掷没有可用轨迹')


@app.get('/api/analysis/{digest}/utility/throws')
def throw_cards(digest: str, player: str | None = None, side: str | None = Query(None, pattern='^(T|CT)$'),
                round_number: int | None = Query(None, ge=1),
                utility_type: str | None = Query(None, pattern=UTILITY_FILTER),
                offset: int = Query(0, ge=0), limit: int = Query(40, ge=1, le=100)):
    match = load_match(digest)
    tracks = {item['id']: item for item in match.get('trajectories', {}).get('tracks', [])}
    util_events = match.get('utility', [])
    effect_map = {item['projectile_id']: item for item in util_events if item.get('projectile_id') is not None
                  and item['action'] in ('start', 'detonate')}
    throws = [e for e in util_events if e['action'] == 'throw'
              and (player is None or e['actor_id'] == player)
              and (side is None or e['side'] == side)
              and (round_number is None or e['round'] == round_number)
              and (utility_type is None or e['type'] == utility_type)]
    rows = []
    for event in throws[offset:offset + limit]:
        key = event.get('projectile_id')
        impact = effect_map.get(key)
        rows.append({'throw': {**event, 'kind': 'utility'}, 'impact': {**impact, 'kind': 'utility'} if impact else None,
                     'trajectory_samples': len(tracks.get(key, {}).get('samples', [])),
                     'link_quality': 'inferred' if event.get('projectile_link') == 'launch_window'
                     else event.get('projectile_link')})
    return FastJSONResponse({'available': 'utility' in match, 'match_id': digest, 'map': match['map'],
            'patch': match.get('header', {}).get('patch_version'), 'total': len(throws), 'rows': rows})


@app.get('/api/analysis/{digest}/effects/{round_number}')
def effects(digest: str, round_number: int):
    match = load_match(digest)
    if not any(rnd['number'] == round_number for rnd in match['rounds']):
        raise HTTPException(404, '没有此回合的道具记录')
    return FastJSONResponse({'available': 'utility' in match, 'round': round_number,
                             'effects': round_effects(match, round_number)})


@app.get('/api/analysis/{digest}/coordination')
def coordination(digest: str, player: str | None = None,
                 team: str | None = Query(None, pattern='^(A|B)$'),
                 side: str | None = Query(None, pattern='^(T|CT)$'),
                 round_number: int | None = Query(None, ge=1)):
    return FastJSONResponse(coordination_report(load_match(digest), player=player, team=team,
                            side=side, round_number=round_number))


@app.get('/api/analysis/{digest}/timeline')
def timeline(digest: str, player: str | None = None, weapon: str | None = None,
             side: str | None = Query(None, pattern='^(T|CT)$'),
             round_number: int | None = Query(None, ge=1),
             focus: str = Query('all', pattern='^(all|kills|opening_kills|opening_deaths|utility|c4)$'),
             utility_type: str | None = Query(None, pattern=UTILITY_FILTER),
             tick_from: int | None = Query(None, ge=0), tick_to: int | None = Query(None, ge=0)):
    if tick_from is not None and tick_to is not None and tick_from > tick_to:
        raise HTTPException(422, '起始 tick 不能晚于结束 tick')
    match = load_match(digest)
    rounds = {rnd['number']: {**rnd, 'events': []} for rnd in match['rounds']
              if round_number is None or rnd['number'] == round_number}
    if focus == 'all':
        kinds = ('shots', 'utility', 'damage', 'kills')
    elif focus == 'utility':
        kinds = ('utility', 'damage')
    elif focus == 'c4':
        kinds = ('c4',)
    else:
        kinds = ('kills',)
    utility_shots = {event['shot_id'] for event in match.get('utility', []) if 'shot_id' in event} if 'shots' in kinds else set()

    for kind in kinds:
        is_shots = kind == 'shots'
        is_kills = kind == 'kills'
        is_damage = kind == 'damage'
        for event in match.get(kind, []):
            rnd = rounds.get(event['round'])
            if rnd is None or (weapon and weapon != event.get('weapon')):
                continue
            e_tick = event['tick']
            if (tick_from is not None and e_tick < tick_from) or (tick_to is not None and e_tick > tick_to):
                continue
            if is_shots and event['id'] in utility_shots:
                continue
            if focus == 'utility':
                event_type = UTILITY_WEAPONS.get(event['weapon']) if is_damage else event['type']
                if not event_type or (utility_type and event_type != utility_type):
                    continue
            actor = (not player or player == event['actor_id']) and (not side or side == event['side'])
            victim = ('victim_id' in event
                      and (not player or player == event['victim_id'])
                      and (not side or side == event['victim_side']))
            opening = is_kills and event['id'] == rnd['opening_kill']
            if focus == 'opening_deaths':
                include = opening and victim
            elif focus == 'opening_kills':
                include = opening and actor
            elif focus == 'kills':
                include = event['enemy'] and actor
            else:
                include = actor or victim
            if include:
                rnd['events'].append({**event, 'kind': kind, 'opening': opening,
                                      'offset_ticks': e_tick - rnd['live_tick']})
    order = {'shots': 0, 'utility': 1, 'damage': 2, 'kills': 3, 'c4': 4}
    for rnd in rounds.values():
        rnd['events'].sort(key=lambda e: (e['tick'], order[e['kind']], e['id']))
    return FastJSONResponse({'players': match['players'], 'rounds': list(rounds.values())})
