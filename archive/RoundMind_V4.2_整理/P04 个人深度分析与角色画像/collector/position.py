"""Static map geometry evidence at the recorded tick of a firearm death."""
import json
import logging
import math
import os
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .demo import GUNS
from .effects import active_smokes, smoke_intersects, valid_point
from .replay import read_frames

HEIGHTS = (46, 64)


def _patch(value):
    if isinstance(value, str) and re.fullmatch(r'[0-9]+(?:\.[0-9]+)*', value):
        return value.replace('.', '')
    return None


@dataclass(frozen=True)
class GeometryAsset:
    path: Path
    release: str | None
    patch: str | None

    def describe(self, demo_patch):
        demo = _patch(demo_patch)
        asset = _patch(self.patch)
        status = 'unknown' if not demo or not asset else 'same' if demo == asset else 'different'
        return {'release': self.release, 'patch': self.patch, 'demo_patch': demo_patch, 'version_status': status}


def _geometry_roots():
    configured = os.getenv('ROUNDMIND_GEOMETRY')
    awpy_root = Path(os.getenv('AWPY_DATA_DIR') or Path.home() / '.awpy')
    bases = [Path(configured)] if configured else [Path('data/geometry-assets'), awpy_root]
    for root in bases:
        if not root.is_dir():
            continue
        yield root
        yield from (path for path in root.iterdir() if path.name.isascii() and path.name.isdigit())


def geometry_map_names():
    return {path.stem for root in _geometry_roots() for folder in (root, root / 'geometry')
            for path in folder.glob('*.mesh') if path.is_file() and re.fullmatch(r'[a-z0-9_]{1,64}', path.stem)}


def find_geometry(map_name, demo_patch):
    if not isinstance(map_name, str) or not re.fullmatch(r'[a-z0-9_]{1,64}', map_name):
        return None
    candidates = []
    for root in _geometry_roots():
        path = root / 'geometry' / f'{map_name}.mesh'
        if not path.is_file():
            path = root / f'{map_name}.mesh'
        if not path.is_file():
            continue
        try:
            manifest = json.loads((root / 'manifest.json').read_text(encoding='utf-8'))
            release = manifest.get('client_version', root.name)
            patch = manifest.get('patch_version')
        except (OSError, ValueError, AttributeError):
            release, patch = root.name, None
        release = str(release)
        if not re.fullmatch(r'[0-9]{1,16}', release):
            release = None
        candidates.append(GeometryAsset(path.resolve(), release, patch if _patch(patch) else None))
    return max(candidates, default=None, key=lambda asset: (
        asset.describe(demo_patch)['version_status'] == 'same', int(asset.release or 0)))


@lru_cache(maxsize=2)
def _checker(path, modified_ns, size):
    from awpy import VisibilityChecker

    # An explicit file path keeps this call offline.
    return VisibilityChecker(path)


def _trace(checker, source, target, smokes):
    if math.dist(source, target) < 1:
        return {'state': 'unknown', 'clear_rays': 0, 'tested_rays': 0, 'smoke_overlaps': []}
    clear = 0
    overlaps = Counter()
    for start in HEIGHTS:
        for end in HEIGHTS:
            a = (source[0], source[1], source[2] + start)
            b = (target[0], target[1], target[2] + end)
            clear += int(checker.is_visible(a, b))
            overlaps.update(smoke['id'] for smoke in smokes if smoke_intersects(a, b, smoke))
    total = len(HEIGHTS) ** 2
    state = 'clear' if clear == total else 'blocked' if not clear else 'mixed'
    return {'state': state, 'clear_rays': clear, 'tested_rays': total,
            'smoke_overlaps': [{'id': smoke_id, 'rays': count} for smoke_id, count in sorted(overlaps.items())]}


def _line(checker, kind, source_id, target_id, source, target, smokes, yaw=None):
    direction = None
    dx, dy = target[0] - source[0], target[1] - source[1]
    if isinstance(yaw, (int, float)) and math.isfinite(yaw) and (dx or dy):
        bearing = math.degrees(math.atan2(dy, dx))
        direction = abs((bearing - yaw + 180) % 360 - 180)
    return {'kind': kind, 'source_id': source_id, 'target_id': target_id, 'source': source, 'target': target,
            'distance': math.dist(source, target), 'yaw_gap': direction, **_trace(checker, source, target, smokes)}


def position_report(match, kill, archive):
    number, tick = kill['round'], kill['tick']
    report = {'round': number, 'tick': tick, 'lines': [], 'heights': HEIGHTS}
    if not kill['enemy'] or kill['weapon'] not in GUNS:
        return {**report, 'status': 'unsupported_kill'}
    attacker, victim = kill['actor_id'], kill['victim_id']
    origin, destination = kill.get('position'), kill.get('victim_position')
    if not attacker or not victim or not valid_point(origin) or not valid_point(destination):
        return {**report, 'status': 'missing_positions'}
    patch = match.get('header', {}).get('patch_version')
    asset = find_geometry(match.get('map'), patch)
    if asset is None:
        return {**report, 'status': 'missing_geometry'}
    report['asset'] = asset.describe(patch)
    try:
        stat = asset.path.stat()
        checker = _checker(asset.path, stat.st_mtime_ns, stat.st_size)
    except (ImportError, OSError, RuntimeError, ValueError):
        logging.getLogger(__name__).warning('Could not load visibility checker', exc_info=True)
        return {**report, 'status': 'geometry_unavailable'}

    frames = read_frames(archive, {number: {tick}})
    exact = frames.get(number, {}).get(tick)
    states = {state[0]: state for state in exact or ()}
    smokes = active_smokes(match, number, tick)
    attacker_state = states.get(attacker)
    report['lines'].append(_line(checker, 'duel', attacker, victim, origin, destination, smokes,
                                 attacker_state[6] if attacker_state else None))
    for pid, player_side, alive, x, y, z, yaw, *_ in states.values():
        point = (x, y, z)
        if not alive or pid in (attacker, victim) or not valid_point(point):
            continue
        if player_side == kill['victim_side']:
            report['lines'].append(_line(checker, 'support', pid, attacker, point, origin, smokes, yaw))
        elif player_side == kill['side']:
            report['lines'].append(_line(checker, 'exposure', pid, victim, point, destination, smokes, yaw))
    report['lines'].sort(key=lambda line: (line['kind'], line['distance'], line['source_id']))
    return {**report, 'status': 'ready', 'snapshot_available': exact is not None, 'smokes': smokes}
