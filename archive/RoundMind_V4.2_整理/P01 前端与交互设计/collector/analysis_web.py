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
from pathlib import Path
from typing import Literal
from zipfile import BadZipFile, ZipFile

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .aim import aim_report
from .combat import combat_report
from .coordination import coordination_report
from .demo import SCHEMA_VERSION, parse_demo, summarize
from .effects import round_effects
from .position import find_geometry, geometry_map_names, position_report
from .professional import compare, scene_populations, scene_flashes
from .radar import radar_for, radar_map_names
from .replay import build_replay, replay_path, replay_rounds
from .utility import UTILITY_TYPES, UTILITY_WEAPONS, summarize_utility

CACHE = Path(os.getenv('ROUNDMIND_CACHE', './data/analysis'))
PROJECT = Path(__file__).resolve().parents[1]
MAX_BYTES = 1024**3
UTILITY_FILTER = '^(' + '|'.join(UTILITY_TYPES) + ')$'
app = FastAPI(title='RoundMind Demo Analysis', docs_url=None, redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1', 'localhost', '[::1]'])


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


def analyze(path, digest):
    replay = replay_path(CACHE, digest)
    if cache_path(digest).is_file():
        try:
            match = load_match(digest, allow_legacy=False)
        except (OSError, ValueError, EOFError):
            pass  # Rebuild an unreadable cache from the supplied demo.
        else:
            if replay_rounds(replay) is None:
                build_replay(path, match, replay)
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
    with tempfile.NamedTemporaryFile(dir=CACHE, suffix='.tmp', delete=False) as stream:
        temporary = Path(stream.name)
    try:
        with gzip.open(temporary, 'wt', encoding='utf-8') as stream:
            json.dump(match, stream, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
        os.replace(temporary, cache_path(digest))
    finally:
        temporary.unlink(missing_ok=True)
    if replay_rounds(replay) is None:
        build_replay(path, match, replay)
    return match, False


def overview(match, digest):
    radar, _ = radar_for(match['map'])
    patch = match.get('header', {}).get('patch_version')
    mesh = find_geometry(match['map'], patch)
    return {'map': match['map'], 'players': match['players'],
            'rounds': [{k: v for k, v in rnd.items() if k != 'players'} for rnd in match['rounds']],
            'weapons': sorted({event['weapon'] for kind in ('kills', 'damage', 'shots') for event in match[kind]}),
            'stats': summarize(match), 'utility': utility_report(match),
            'replay_rounds': replay_rounds(replay_path(CACHE, digest)) or [], 'radar': radar,
            'geometry': mesh.describe(patch) if mesh else None}


def utility_report(match, player=None, side=None, round_number=None, utility_type=None):
    available = 'utility' in match
    return {'available': available, 'trajectory_status': match.get('trajectories', {}).get('status'),
            'stats': summarize_utility(match, player, side, round_number, utility_type) if available else []}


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
        maps.append({'map': name,
                     'geometry': find_geometry(name, None) is not None,
                     'radar': radar is not None,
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
    if name != 'roundmind-icon.png':
        raise HTTPException(404)
    return FileResponse(Path(__file__).with_name('assets') / name, media_type='image/png')


@app.get('/api/maps')
def maps():
    return map_capabilities()


class ReviewNote(BaseModel):
    note: str = Field(max_length=2000)
    stage: Literal['review', 'planned', 'practiced', 'checked']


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
    if request.headers.get('content-type') != 'application/json':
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


@app.get('/api/maps/{map_name}/radar/{layer}')
def radar_image(map_name: str, layer: str):
    _, images = radar_for(map_name)
    if layer not in images:
        raise HTTPException(404, '本机没有此雷达底图')
    return FileResponse(images[layer], media_type='image/png')


@app.post('/api/analysis')
async def upload(request: Request):
    # A cross-site form cannot send this content type without a CORS preflight.
    if request.headers.get('content-type') != 'application/octet-stream':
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
        return {'id': key, 'cached': cached, **overview(match, key)}
    finally:
        path.unlink(missing_ok=True)


@app.get('/api/analysis/{digest}/stats')
def stats(digest: str, player: str | None = None, weapon: str | None = None,
          side: str | None = Query(None, pattern='^(T|CT)$'), round_number: int | None = Query(None, ge=1)):
    return summarize(load_match(digest), player, weapon, side, round_number)


@app.get('/api/analysis/{digest}/events')
def events(digest: str):
    return load_match(digest)


@app.get('/api/analysis/{digest}/overview')
def cached_overview(digest: str):
    return {'id': digest, **overview(load_match(digest), digest)}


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
           round_number: int | None = Query(None, ge=1)):
    return combat_report(load_match(digest), replay_path(CACHE, digest), player=player,
                         team=team, side=side, round_number=round_number)


@app.get('/api/analysis/{digest}/position/{kill_id}')
def position(digest: str, kill_id: int):
    match = load_match(digest)
    kill = next((event for event in match['kills'] if event['id'] == kill_id), None)
    if kill is None:
        raise HTTPException(404, '没有这条击杀记录')
    return position_report(match, kill, replay_path(CACHE, digest))


@app.get('/api/analysis/{digest}/professional/{kill_id}')
def professional_scenes(digest: str, kill_id: int, same_population: bool = False, same_patch: bool = False):
    match = load_match(digest)
    kill = next((event for event in match['kills'] if event['id'] == kill_id), None)
    if kill is None:
        raise HTTPException(404, '没有这条击杀记录')

    def available(key):
        return replay_rounds(replay_path(CACHE, key)) if cache_path(key).is_file() else None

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
    return aim_report(load_match(digest), player=player, weapon=weapon, side=side, round_number=round_number,
                      shot_offset=shot_offset, shot_limit=shot_limit, shot_status=shot_status)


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


@app.get('/api/analysis/{digest}/timeline')
def timeline(digest: str, player: str | None = None, weapon: str | None = None,
             side: str | None = Query(None, pattern='^(T|CT)$'),
             round_number: int | None = Query(None, ge=1),
             focus: str = Query('all', pattern='^(all|kills|opening_kills|opening_deaths|utility)$'),
             utility_type: str | None = Query(None, pattern=UTILITY_FILTER)):
    match = load_match(digest)
    rounds = {rnd['number']: {**rnd, 'events': []} for rnd in match['rounds']
              if round_number is None or rnd['number'] == round_number}
    if focus == 'all':
        kinds = ('shots', 'utility', 'damage', 'kills')
    elif focus == 'utility':
        kinds = ('utility', 'damage')
    else:
        kinds = ('kills',)
    utility_shots = {event['shot_id'] for event in match.get('utility', []) if 'shot_id' in event}

    def matches_role(steamid, event_side):
        return (not player or player == steamid) and (not side or side == event_side)

    for kind in kinds:
        for event in match.get(kind, []):
            rnd = rounds.get(event['round'])
            if rnd is None or (weapon and weapon != event['weapon']):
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
                                      'offset_ticks': event['tick'] - rnd['live_tick']})
    order = {'shots': 0, 'utility': 1, 'damage': 2, 'kills': 3}
    for rnd in rounds.values():
        rnd['events'].sort(key=lambda e: (e['tick'], order[e['kind']], e['id']))
    return {'players': match['players'], 'rounds': list(rounds.values())}
