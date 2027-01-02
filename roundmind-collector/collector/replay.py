"""Tick-sampled replay data, stored one round per compressed archive member."""
import gzip
import json
import logging
import os
import tempfile
from collections import defaultdict
from itertools import groupby
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from demoparser2 import DemoParser

from .demo import SCHEMA_VERSION, SIDES, _number, player_id

SAMPLE_STEP = 8
TICK_RATE = 64
# v2 adds the crouch amount, so the reconstructed view sits at the real eye height (64 standing, 46 crouched).
REPLAY_VERSION = 2
STATE_FIELDS = ('id', 'side', 'alive', 'x', 'y', 'z', 'yaw', 'pitch', 'hp', 'weapon', 'duck')
TICK_FIELDS = ['team_num', 'is_alive', 'X', 'Y', 'Z', 'yaw', 'pitch', 'health', 'active_weapon_name', 'duck_amount']


def _crouch(value):
    value = _number(value)
    return None if value is None else round(min(1.0, max(0.0, value)), 3)


def replay_path(cache, digest):
    return cache / f'replay-v{REPLAY_VERSION}-{digest}.zip'


def readable_replay_path(cache, digest):
    current = replay_path(cache, digest)
    if current.is_file() or (cache / f'v{SCHEMA_VERSION}-{digest}.json.gz').is_file():
        return current
    for version in range(REPLAY_VERSION - 1, 0, -1):
        legacy = cache / f'replay-v{version}-{digest}.zip'
        if legacy.is_file():
            return legacy
    return current


def replay_rounds(path):
    try:
        with ZipFile(path) as archive:
            return sorted(int(Path(name).stem.removesuffix('.json')) for name in archive.namelist())
    except (FileNotFoundError, BadZipFile, ValueError):
        return None


def read_frames(path, wanted):
    """Read just the requested tick samples from each requested round."""
    frames = {}
    try:
        with ZipFile(path) as archive:
            for number, ticks in wanted.items():
                try:
                    raw = archive.read(f'{number}.json.gz')
                    replay = json.loads(gzip.decompress(raw))
                    frames[number] = {tick: states for tick, states in replay['frames']
                                      if ticks is None or tick in ticks}
                except (KeyError, OSError, ValueError, EOFError, BadZipFile):
                    continue
    except (OSError, BadZipFile):
        pass
    return frames


def _round_payloads(path, match, *, include_shots=False):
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
    for event in match.get('c4', []):
        ticks[event['tick']] = event['round']
    for event in match.get('footsteps', []):
        ticks[event['tick']] = event['round']
    if include_shots:
        for event in match.get('shots', []):
            ticks[event['tick']] = event['round']

    frame = DemoParser(str(path)).parse_ticks(TICK_FIELDS, ticks=sorted(ticks))
    if frame.empty:
        return
    frame = frame.sort_values('tick', kind='stable')
    records = frame[['tick', 'steamid', 'name', *TICK_FIELDS]].itertuples(index=False, name=None)
    records = (row for row in records if row[0] in ticks)
    for number, round_rows in groupby(records, key=lambda row: ticks[row[0]]):
        frames = []
        players = {}
        for tick, rows in groupby(round_rows, key=lambda row: row[0]):
            states = {}
            for _, steamid, name, team, alive, x, y, z, yaw, pitch, hp, weapon, duck in rows:
                steamid = player_id(str(steamid)) if isinstance(steamid, int) else None
                side = SIDES.get(team)
                if steamid is None or side is None:
                    continue
                players[steamid] = names.get(steamid) or (name if isinstance(name, str) else steamid)
                position = [_number(value) for value in (x, y, z)] if alive else [None, None, None]
                health = _number(hp)
                states[steamid] = [steamid, side, bool(alive), *position,
                                   _number(yaw) if alive else None, _number(pitch) if alive else None,
                                   int(health) if health is not None else None,
                                   weapon if alive and isinstance(weapon, str) else None,
                                   _crouch(duck) if alive else None]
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
    with tempfile.NamedTemporaryFile(dir=destination.parent, suffix='.tmp', delete=False) as stream:
        temporary = Path(stream.name)
    try:
        with ZipFile(temporary, 'w') as archive:
            for data in _round_payloads(path, match):
                payload = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
                archive.writestr(f'{data["round"]}.json.gz', gzip.compress(payload.encode('utf-8'), compresslevel=4))
        os.replace(temporary, destination)
    except BaseException as exc:
        # demoparser2 exposes some Rust failures outside Exception.
        panic = type(exc).__module__ == 'pyo3_runtime' and type(exc).__name__ == 'PanicException'
        if not isinstance(exc, Exception) and not panic:
            raise
        logging.getLogger(__name__).warning('Could not build player replay', exc_info=True)
    finally:
        temporary.unlink(missing_ok=True)
