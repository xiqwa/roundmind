"""RBDS 1.0.0 L1 projection of a normalized Studio DTO, shared by both servers.

All requests are keyed by a match, a round, a tick and one observer. This
module never accepts world state from the request. The two replay encodings
are normalized by studio_build before they reach this boundary.
"""
from __future__ import annotations

import gzip
import base64
import struct
import json
import math
import re
import threading
from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass
from types import MappingProxyType

MAX_QUERY = 4096
FIELDS = {'match_id', 'round_number', 'requested_tick', 'observer_id', 'observation_mode'}
MODE = 'player_observation'


class ObservationError(ValueError):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError('duplicate field')
    return obj


def decode_query(raw):
    if len(raw) > MAX_QUERY:
        raise ObservationError(413, '观测请求过大。')
    try:
        q = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique)
    except (ValueError, RecursionError) as exc:
        raise ObservationError(400, '需要 UTF-8 JSON 对象。') from exc
    if not isinstance(q, dict) or q.keys() != FIELDS:
        raise ObservationError(400, '请仅提供比赛、回合、时刻、观察者和观测模式。')
    if q['observation_mode'] != MODE:
        raise ObservationError(403, '仅支持选手观测。')
    for key, pattern in [('match_id', r'[A-Za-z0-9_-]{1,100}'), ('observer_id', r'p[1-9][0-9]{0,5}')]:
        if not isinstance(q[key], str) or not re.fullmatch(pattern, q[key]):
            raise ObservationError(400, '比赛或观察者标识不正确。')
    for key, lower in [('round_number', 1), ('requested_tick', 0)]:
        if type(q[key]) is not int or not lower <= q[key] <= 2**53 - 1:
            raise ObservationError(400, '回合和 tick 需要有效整数。')
    return q


def _number(x):
    return x if type(x) in (int, float) and math.isfinite(x) else None


@dataclass(frozen=True, slots=True)
class RoundIndex:
    ticks: tuple
    frames: tuple
    end: int
    flashes: tuple | None
    throws: tuple | None
    camera: tuple | None = None

    @classmethod
    def build(cls, replay, events):
        # No positions from the next frame, result fields, kills, channels,
        # names, winner, minimum/maximum enemy counts or grenade coordinates.
        frames = replay['frames']
        ticks = tuple(t for t, _ in frames)
        if any(a > b for a, b in zip(ticks, ticks[1:])):
            raise ValueError('unsorted replay')
        rows = tuple(tuple(tuple(p[:11]) for p in players) for _, players in frames)
        flashes = events.get('flashes') if events.get('flashCoverage') is not False else None
        throws = events.get('throws')
        cam = replay.get('camera') or {}
        camera = None
        if cam.get('v') == 1:
            tracks = {pid: base64.b64decode(encoded) for pid, encoded in cam['actors'].items()}
            camera = (replay['start'], tuple(cam['guns']), MappingProxyType(tracks))
        return cls(ticks, rows, replay['end'],
                   tuple(tuple(e[:4]) for e in flashes) if isinstance(flashes, list) else None,
                   tuple(tuple(e[:4]) for e in throws) if isinstance(throws, list) else None, camera)


@dataclass(frozen=True, slots=True)
class ReplayIndex:
    match_id: str
    map_id: str | None
    rate: float | None
    rounds: MappingProxyType

    @classmethod
    def build(cls, data):
        events = (data.get('training') or {}).get('rounds') or {}
        # Before JSON serialization build_data uses integer keys.
        rounds = {r['n']: RoundIndex.build(r, events.get(str(r['n']), events.get(r['n'])) or {})
                  for r in data['rounds']}
        rate = _number(data.get('rate'))
        return cls(data['match_id'], data.get('map'), rate if rate and rate > 0 else None,
                   MappingProxyType(rounds))


def _blind(rows, observer, tick, rate):
    def missing(reason, at=None):
        return dict(status='no_record', reason=reason, duration_s=None,
                    remaining_s=None, source_tick=at)
    if not rate:
        return {**missing('missing_tick_rate'), 'status': 'unknown'}
    if rows is None:
        return missing('missing_player_blind')
    active = incomplete = None
    for row in rows:
        if len(row) < 2 or row[0] != observer or _number(row[1]) is None or row[1] > tick:
            continue
        start = row[1]
        # New sources retain the original seconds. Only fall back to the
        # tick-rounded interval when reading a legacy three-cell record.
        end = _number(row[2]) if len(row) > 2 else None
        duration = (_number(row[3]) if len(row) > 3 else
                    (end - start) / rate if end is not None else None)
        if duration is None or duration < 0:
            incomplete = start if incomplete is None else max(start, incomplete)
            continue
        remaining = duration - (tick - start) / rate
        if remaining >= 0 and (active is None or remaining > active[2]):
            active = start, duration, remaining
    if active is None:
        if incomplete is not None:
            return missing('missing_duration', incomplete)
        return missing('no_current_player_blind')
    start, duration, remaining = active
    return dict(status='recorded', source_tick=start, duration_s=duration, remaining_s=remaining)


def _player(row):
    # Normalized replay slots 2 / 8 denote alive / HP. They must not be
    # decoded as the legacy HP / duck slots, or inferred from array order.
    pid, side, live, x, y, z, yaw, pitch, hp, weapon, duck = (*row, *([None] * (11-len(row))))
    xyz = list(map(_number, (x, y, z)))
    return dict(player_id=pid, slot=None, side=side, alive=bool(live) if live in (0, 1) else None,
                position=xyz if None not in xyz else None, yaw_deg=_number(yaw),
                pitch_deg=_number(pitch), health=_number(hp),
                weapon_id=weapon if isinstance(weapon, str) else None, duck=_number(duck))


def _exact_player(replay, me, tick):
    if not replay.camera:
        return None
    start, guns, tracks = replay.camera
    raw = tracks.get(me[0], b'')
    if len(raw) % 26:
        return None
    lo, hi = 0, len(raw) // 26
    while lo < hi:
        mid = (lo + hi) // 2
        dt, = struct.unpack_from('<H', raw, 26 * mid)
        if dt < tick - start:
            lo = mid + 1
        elif dt > tick - start:
            hi = mid
        else:
            x,y,z,yaw,pitch,duck,hp,gun = struct.unpack_from('<iiihhBBB', raw, 26 * mid + 2)
            return _player((me[0],me[1],1,x/32,y/32,z/32,yaw/128,pitch/128,
                            None if hp == 255 else hp,guns[gun] if gun < len(guns) else None,duck/255))
    return None


def _project(match, round_number, requested_tick, observer_id):
    replay = match.rounds.get(round_number)
    if replay is None:
        raise ObservationError(404, '没有这条回合记录。')
    if requested_tick > replay.end:
        raise ObservationError(422, '请求时刻在本回合结束之后。')
    round_id = f'{match.match_id}:{round_number}'
    rate = match.rate
    record = dict(schema_version='1.0.0', match_id=match.match_id, round_id=round_id,
                  round_number=round_number, map_id=match.map_id, map_asset_version=None,
                  requested_tick=requested_tick, source_tick=None, tick_rate=rate,
                  observation_mode=MODE, observer_id=observer_id, player=None, blind=None, throws=None)
    refs, missing = [], ['map_asset_version']
    if not match.map_id:
        missing.append('map_id')
    if not rate:
        missing.append('tick_rate')
    provenance = dict(source='round_dto', method_version='rbds-server-1.0.0',
                      evidence_refs=refs, unknowns=missing)
    ordinal = Counter()

    def evidence(kind, at, pid):
        key = (kind, at, pid)
        refs.append(dict(kind=kind, source_tick=at, player_id=pid,
                         event_id=f'{round_id}:{at}:{pid}:{kind}:{ordinal[key]}'))
        ordinal[key] += 1

    i = bisect_right(replay.ticks, requested_tick) - 1
    rows = replay.frames[i] if i >= 0 else ()
    me = next((r for r in rows if len(r) >= 2 and r[0] == observer_id and r[1] in ('T', 'CT')), None)
    if me is None:
        record.update(status='unknown', reason='no_history' if i < 0 else 'missing_observer')
        return dict(record=record, provenance=provenance, estimates=None)
    exact = _exact_player(replay, me, requested_tick)
    actual = requested_tick if exact else replay.ticks[i]
    player = exact or _player(me)
    missing.extend('player.'+k for k, v in player.items() if v is None)
    record.update(player=player, source_tick=actual, status='recorded')
    evidence('frame', actual, observer_id)
    blind = record['blind'] = _blind(replay.flashes, observer_id, requested_tick, rate)
    if blind['source_tick'] is not None:
        evidence('player_blind', blind['source_tick'], observer_id)
    if blind['status'] != 'recorded':
        missing.append('blind.duration_s')
    if replay.throws is None or not rate:
        missing.append('throws')
    else:
        friends = {r[0] for r in rows if len(r) >= 2 and r[1] == me[1]}
        allowed = [e for e in replay.throws if len(e) == 4 and _number(e[0]) is not None
                   and requested_tick-3*rate <= e[0] <= requested_tick
                   and e[1] == me[1] and e[3] in friends]
        record['throws'] = []
        for at, _, kind, pid in sorted(allowed, key=lambda e: e[0], reverse=True):
            record['throws'].append(dict(source_tick=at, player_id=pid,
                                         kind=kind if isinstance(kind, str) else None))
            evidence('throw', at, pid)
    estimates = {k: dict(status='unknown', reason='not_computed_on_server')
                 for k in ('eye', 'cover', 'smoke', 'sight', 'sounds', 'recovery')}
    missing.extend(estimates)
    return dict(record=record, provenance=provenance, estimates=estimates)


class ObservationStore:
    """Per-server index. The only local replay retained is the latest success."""
    def __init__(self, files):
        self._lock = threading.Lock()
        self._local = None
        self._bundled = {}
        self._pending = [files[k] for k in ('/assets/studio.json.gz', '/assets/pro.json.gz') if k in files]

    def remember(self, data):
        index = ReplayIndex.build(data)
        with self._lock:
            self._local = index

    def _find(self, match_id):
        # Asset paths always come from the hosting server's manifest.
        with self._lock:
            if self._local is not None and self._local.match_id == match_id:
                return self._local
            while match_id not in self._bundled and self._pending:
                try:
                    with gzip.open(self._pending[0], 'rt', encoding='utf-8') as f:
                        index = ReplayIndex.build(json.load(f))
                except (OSError, ValueError, EOFError, TypeError, KeyError) as exc:
                    raise ObservationError(503, '内置观测数据暂不可用。') from exc
                self._pending.pop(0)
                self._bundled[index.match_id] = index
            if match_id not in self._bundled:
                raise ObservationError(404, '本场录像未载入或已被新导入的录像替换。')
            return self._bundled[match_id]

    def query(self, raw):
        q = decode_query(raw)
        match = self._find(q['match_id'])
        return _project(match, q['round_number'], q['requested_tick'], q['observer_id'])
