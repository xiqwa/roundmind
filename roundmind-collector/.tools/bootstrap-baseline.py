"""Bootstrap each pro baseline to see how much of it is noise.

Four of the five maps have exactly one professional match. A single mean hides how
much rounds disagree with each other, so this script treats rounds as the sampling
unit: recompute each dimension per round, resample rounds with replacement, and
report a 95% interval. A dimension whose interval is as wide as the gap between
professional and ordinary play cannot support a score, however good its mean looks.
"""
import gzip
import json
import random
import sys
from numbers import Number
from pathlib import Path
from statistics import mean
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from collector import profile  # noqa: E402
from collector.replay import readable_replay_path  # noqa: E402

CACHE = ROOT / 'data' / 'analysis'
DIGESTS = ROOT / '.tools' / 'pro-digests.json'
KEYS = [key for key, _title, _dir in profile.DIMENSIONS]
ROUNDS = 800
random.seed(20261219)


def load(digest):
    for path in CACHE.glob(f'v*-{digest}.json.gz'):
        return json.loads(gzip.decompress(path.read_bytes()).decode('utf-8'))
    return None


def frames_of(digest):
    out = {}
    with ZipFile(readable_replay_path(CACHE, digest)) as archive:
        for entry in archive.namelist():
            if entry.endswith('.json.gz'):
                out[int(entry.split('.')[0])] = json.loads(gzip.decompress(archive.read(entry)))['frames']
    return out


def percentile(values, q):
    ordered = sorted(values)
    if not ordered:
        return None
    index = (len(ordered) - 1) * q
    low, high = int(index), min(int(index) + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (index - low)


def per_round_values(match, frames):
    values = {key: [] for key in KEYS}
    for number, frame_set in frames.items():
        metrics = profile.moment_metrics(match, {number: frame_set})
        if metrics.get('moments', 0) < 20:      # 太短的回合不参与
            continue
        for key in KEYS:
            value = metrics.get(key)
            if isinstance(value, Number):
                values[key].append(float(value))
    return values


def main():
    entries = json.loads(DIGESTS.read_text(encoding='utf-8'))
    by_map = {}
    for entry in entries:
        match = load(entry['digest'])
        if match is None:
            continue
        frames = frames_of(entry['digest'])
        values = per_round_values(match, frames)
        rounds = len(values[KEYS[0]])
        if not rounds:
            continue
        by_map.setdefault(entry['map'], []).append({'name': entry['name'], 'rounds': rounds, 'values': values})

    print(f'{"地图":<12}{"维度":<22}{"均值":>9}{"95% 区间":>20}{"半宽":>8}')
    for map_name, runs in sorted(by_map.items()):
        merged = {key: [] for key in KEYS}
        for run in runs:
            for key in KEYS:
                merged[key].extend(run['values'][key])
        rounds = sum(run['rounds'] for run in runs)
        print(f'--- {map_name}（{len(runs)} 场 / {rounds} 回合）---')
        for key in KEYS:
            population = merged[key]
            if not population:
                continue
            means = []
            for _ in range(ROUNDS):
                sample = [population[random.randrange(len(population))] for _ in population]
                means.append(mean(sample))
            lo, hi = percentile(means, 0.025), percentile(means, 0.975)
            avg = mean(population)
            print(f'{"":<12}{key:<22}{avg:>9.1f}{f"{lo:.1f} – {hi:.1f}":>20}{(hi - lo) / 2:>8.1f}')


if __name__ == '__main__':
    main()
