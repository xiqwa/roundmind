"""Tick-sampled replay data, stored one round per compressed archive member."""
import gzip
import json
import logging
import math
import os
import tempfile
import threading
from collections import OrderedDict, defaultdict
from itertools import groupby
from pathlib import Path
from zipfile import BadZipFile, ZipFile

import numpy as np
from demoparser2 import DemoParser

from .demo import GUNS, SIDES, _number, player_id

try:
    import pydantic_core as _pydantic_core
except ImportError:  # pragma: no cover
    _pydantic_core = None

SAMPLE_STEP = 8
TICK_RATE = 64
# v2 adds the crouch amount, so the reconstructed view sits at the real eye height (64 standing, 46 crouched).
REPLAY_VERSION = 2
STATE_FIELDS = ('id', 'side', 'alive', 'x', 'y', 'z', 'yaw', 'pitch', 'hp', 'weapon', 'duck')
TICK_FIELDS = ['team_num', 'is_alive', 'X', 'Y', 'Z', 'yaw', 'pitch', 'health', 'active_weapon_name', 'duck_amount']

_MAX_ROUND_CACHE = 192
_MAX_ARCHIVE_META_CACHE = 64
_CACHE_LOCK = threading.Lock()
_ROUND_FRAME_CACHE: OrderedDict[tuple[str, int, int, int], dict[int, list]] = OrderedDict()
_REPLAY_ROUNDS_CACHE: OrderedDict[tuple[str, int, int], tuple[int, ...]] = OrderedDict()


def _dumps_bytes(data) -> bytes:
    if _pydantic_core is not None:
        return _pydantic_core.to_json(data)
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode('utf-8')


def _loads_bytes(raw: bytes):
    if _pydantic_core is not None:
        return _pydantic_core.from_json(raw)
    return json.loads(raw)


def clear_replay_caches() -> None:
    with _CACHE_LOCK:
        _ROUND_FRAME_CACHE.clear()
        _REPLAY_ROUNDS_CACHE.clear()


def _crouch(value):
    value = _number(value)
    return None if value is None else round(min(1.0, max(0.0, value)), 3)


def replay_path(cache, digest):
    return Path(cache) / f'replay-v{REPLAY_VERSION}-{digest}.zip'


def _archive_sig(path) -> tuple[str, int, int] | None:
    p = Path(path)
    try:
        st = p.stat()
        return (str(p.resolve()), st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def replay_rounds(path):
    sig = _archive_sig(path)
    if sig is None:
        return None
    with _CACHE_LOCK:
        cached = _REPLAY_ROUNDS_CACHE.get(sig)
        if cached is not None:
            _REPLAY_ROUNDS_CACHE.move_to_end(sig)
            return list(cached)
    try:
        with ZipFile(path) as archive:
            rounds = tuple(sorted(int(Path(name).stem.removesuffix('.json')) for name in archive.namelist()))
    except (FileNotFoundError, BadZipFile, ValueError, OSError):
        return None
    with _CACHE_LOCK:
        _REPLAY_ROUNDS_CACHE[sig] = rounds
        _REPLAY_ROUNDS_CACHE.move_to_end(sig)
        while len(_REPLAY_ROUNDS_CACHE) > _MAX_ARCHIVE_META_CACHE:
            _REPLAY_ROUNDS_CACHE.popitem(last=False)
    return list(rounds)


def _store_round_cache(sig: tuple[str, int, int], number: int, frame_map: dict[int, list]) -> None:
    key = (*sig, number)
    with _CACHE_LOCK:
        _ROUND_FRAME_CACHE[key] = frame_map
        _ROUND_FRAME_CACHE.move_to_end(key)
        while len(_ROUND_FRAME_CACHE) > _MAX_ROUND_CACHE:
            _ROUND_FRAME_CACHE.popitem(last=False)


def read_frames(path, wanted):
    """Read just the requested tick samples from each requested round, with coherent in-memory LRU caching."""
    if not wanted:
        return {}
    sig = _archive_sig(path)
    if sig is None:
        return {}
    frames = {}
    missing_rounds = []
    with _CACHE_LOCK:
        for number, ticks in wanted.items():
            key = (*sig, number)
            cached = _ROUND_FRAME_CACHE.get(key)
            if cached is not None:
                _ROUND_FRAME_CACHE.move_to_end(key)
                if ticks is None:
                    frames[number] = dict(cached)
                else:
                    frames[number] = {t: cached[t] for t in ticks if t in cached}
            else:
                missing_rounds.append(number)

    if missing_rounds:
        loaded = {}
        try:
            with ZipFile(path) as archive:
                for number in missing_rounds:
                    try:
                        raw = archive.read(f'{number}.json.gz')
                        replay = _loads_bytes(gzip.decompress(raw))
                        loaded[number] = {tick: states for tick, states in replay['frames']}
                    except (KeyError, OSError, ValueError, EOFError, BadZipFile):
                        continue
        except (OSError, BadZipFile):
            pass
        for number, round_map in loaded.items():
            _store_round_cache(sig, number, round_map)
            ticks = wanted[number]
            if ticks is None:
                frames[number] = dict(round_map)
            else:
                frames[number] = {t: round_map[t] for t in ticks if t in round_map}
    return frames


def _clean_float_list(series, indices):
    if series.dtype.kind in ('f', 'i', 'u'):
        arr = series.to_numpy(dtype=np.float64, copy=False)[indices]
        if bool(np.all(np.isfinite(arr))):
            return arr.tolist()
        return [v if math.isfinite(v) else None for v in arr.tolist()]
    return [_number(v) for v in series.iloc[indices].tolist()]


def _clean_duck_list(series, indices):
    if series.dtype.kind in ('f', 'i', 'u'):
        arr = series.to_numpy(dtype=np.float64, copy=False)[indices]
        finite = np.isfinite(arr)
        clipped = np.round(np.clip(np.where(finite, arr, 0.0), 0.0, 1.0), 3)
        if bool(np.all(finite)):
            return clipped.tolist()
        return [v if ok else None for v, ok in zip(clipped.tolist(), finite.tolist())]
    return [_crouch(v) for v in series.iloc[indices].tolist()]


def _clean_hp_list(series, indices):
    if series.dtype.kind in ('i', 'u'):
        return series.to_numpy(dtype=np.int64, copy=False)[indices].tolist()
    if series.dtype.kind == 'f':
        arr = series.to_numpy(dtype=np.float64, copy=False)[indices]
        if bool(np.all(np.isfinite(arr))):
            return arr.astype(np.int64).tolist()
        return [int(v) if math.isfinite(v) else None for v in arr.tolist()]
    out = []
    for v in series.iloc[indices].tolist():
        nv = _number(v)
        out.append(int(nv) if nv is not None else None)
    return out


def _round_payloads(path, match):
    rounds = {rnd['number']: rnd for rnd in match['rounds']}
    names = {p['id']: p['name'] for p in match['players']}
    moments = defaultdict(list)
    ticks = {}
    for number, rnd in rounds.items():
        live, end = rnd['live_tick'], rnd['end_tick']
        ticks.update((tick, number) for tick in range(live, end + 1, SAMPLE_STEP))
        ticks[end] = number
    for kind in ('kills', 'damage', 'utility'):
        for event in match[kind]:
            moments[event['round']].append({**event, 'kind': kind})
            ticks[event['tick']] = event['round']
    # Preserve actual weapon_fire timing without forcing an additional position sample per shot.
    for event in match.get('shots', ()):
        if event.get('weapon') in GUNS:
            moments[event['round']].append({**event, 'kind': 'shots'})
    for event in match.get('c4', []):
        ticks[event['tick']] = event['round']

    frame = DemoParser(str(path)).parse_ticks(TICK_FIELDS, ticks=sorted(ticks))
    if frame.empty:
        return

    tick_mask = frame['tick'].isin(ticks).to_numpy(dtype=bool, na_value=False)
    team_mask = frame['team_num'].isin((2, 3)).to_numpy(dtype=bool, na_value=False)
    mask = tick_mask & team_mask
    if not np.any(mask):
        return

    indices = np.flatnonzero(mask)
    sub_ticks = frame['tick'].to_numpy(dtype=np.int64, copy=False)[indices]
    if len(sub_ticks) > 1 and not bool(np.all(sub_ticks[:-1] <= sub_ticks[1:])):
        order = np.argsort(sub_ticks, kind='stable')
        indices = indices[order]
        sub_ticks = sub_ticks[order]

    # Map unique steamids once (~10 players instead of 200k string conversions)
    sid_map = {}
    for raw in frame['steamid'].unique().tolist():
        if isinstance(raw, int) and not isinstance(raw, bool):
            sid_map[raw] = player_id(str(raw))
        else:
            sid_map[raw] = None

    # Find contiguous round segments in sub_ticks so only one round's Python lists live at a time
    round_nums_np = np.fromiter((ticks[int(t)] for t in sub_ticks), dtype=np.int64, count=len(sub_ticks))
    change_pts = np.flatnonzero(round_nums_np[1:] != round_nums_np[:-1]) + 1
    seg_starts = [0, *change_pts.tolist()]
    seg_stops = [*change_pts.tolist(), len(sub_ticks)]

    for seg_start, seg_stop in zip(seg_starts, seg_stops):
        seg_idx = indices[seg_start:seg_stop]
        number = int(round_nums_np[seg_start])
        ticks_list = sub_ticks[seg_start:seg_stop].tolist()
        sids_list = [sid_map.get(v) for v in frame['steamid'].iloc[seg_idx].tolist()]
        names_list = frame['name'].iloc[seg_idx].tolist()
        sides_list = [SIDES.get(t) for t in frame['team_num'].iloc[seg_idx].tolist()]
        alive_list = [bool(a) for a in frame['is_alive'].iloc[seg_idx].tolist()]
        xs_list = _clean_float_list(frame['X'], seg_idx)
        ys_list = _clean_float_list(frame['Y'], seg_idx)
        zs_list = _clean_float_list(frame['Z'], seg_idx)
        yaws_list = _clean_float_list(frame['yaw'], seg_idx)
        pitches_list = _clean_float_list(frame['pitch'], seg_idx)
        hps_list = _clean_hp_list(frame['health'], seg_idx)
        weapons_list = frame['active_weapon_name'].iloc[seg_idx].tolist()
        ducks_list = _clean_duck_list(frame['duck_amount'], seg_idx)

        frames = []
        players = {}
        for tick, tick_idxs in groupby(range(len(ticks_list)), key=lambda idx: ticks_list[idx]):
            states = {}
            for idx in tick_idxs:
                steamid = sids_list[idx]
                side = sides_list[idx]
                if steamid is None or side is None:
                    continue
                known_name = names.get(steamid)
                if known_name:
                    players[steamid] = known_name
                else:
                    raw_name = names_list[idx]
                    players[steamid] = raw_name if isinstance(raw_name, str) else steamid
                alive = alive_list[idx]
                if alive:
                    w = weapons_list[idx]
                    states[steamid] = [
                        steamid, side, True,
                        xs_list[idx], ys_list[idx], zs_list[idx],
                        yaws_list[idx], pitches_list[idx],
                        hps_list[idx],
                        w if isinstance(w, str) else None,
                        ducks_list[idx],
                    ]
                else:
                    states[steamid] = [
                        steamid, side, False,
                        None, None, None,
                        None, None,
                        hps_list[idx],
                        None,
                        None,
                    ]
            if states:
                frames.append([tick, list(states.values())])
        if frames:
            rnd = rounds[number]
            yield {'round': number, 'live_tick': rnd['live_tick'], 'end_tick': rnd['end_tick'],
                   'tick_rate': TICK_RATE, 'sample_step': SAMPLE_STEP, 'state_fields': STATE_FIELDS,
                   'players': players, 'frames': frames,
                   'moments': sorted(moments[number], key=lambda event: event['tick'])}


def build_replay(path, match, destination):
    """Preserve working match statistics even when optional sampling fails."""
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=destination.parent, suffix='.tmp', delete=False) as stream:
        temporary = Path(stream.name)
    built_frames = []
    try:
        with ZipFile(temporary, 'w') as archive:
            for data in _round_payloads(path, match):
                r_num = data['round']
                payload = _dumps_bytes(data)
                archive.writestr(f'{r_num}.json.gz', gzip.compress(payload, compresslevel=4))
                built_frames.append(r_num)
        os.replace(temporary, destination)
        sig = _archive_sig(destination)
        if sig is not None:
            with _CACHE_LOCK:
                _REPLAY_ROUNDS_CACHE[sig] = tuple(sorted(built_frames))
                _REPLAY_ROUNDS_CACHE.move_to_end(sig)
                while len(_REPLAY_ROUNDS_CACHE) > _MAX_ARCHIVE_META_CACHE:
                    _REPLAY_ROUNDS_CACHE.popitem(last=False)
    except BaseException as exc:
        # demoparser2 exposes some Rust failures outside Exception.
        panic = type(exc).__module__ == 'pyo3_runtime' and type(exc).__name__ == 'PanicException'
        if not isinstance(exc, Exception) and not panic:
            raise
        logging.getLogger(__name__).warning('Could not build player replay', exc_info=True)
    finally:
        temporary.unlink(missing_ok=True)
