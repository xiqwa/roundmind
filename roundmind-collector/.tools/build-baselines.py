"""Rebuild per-map professional baselines from the imported pro demos.

Reads `.tools/pro-digests.json` (written by the import step), samples every marked
match the same way `collector/profile.py` does, and writes
`collector/pro_baselines.json`. One match per map is enough to run, but the file
records how many matches and rounds went in so the number is never presented as
more than it is.
"""
import gzip
import json
import sys
from pathlib import Path
from statistics import mean
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from collector import profile  # noqa: E402
from collector.replay import readable_replay_path  # noqa: E402

CACHE = ROOT / 'data' / 'analysis'
DIGESTS = ROOT / '.tools' / 'pro-digests.json'
OUTPUT = ROOT / 'collector' / 'pro_baselines.json'

# 已经导入过的职业局（m2 inferno 早于本脚本）
EXTRA = [{'digest': '9da916c73bb5ff938c63eeb592aac05fa3a61e56c025d672ab6a50c86117d6db',
          'map': 'de_inferno', 'name': 'vitality-vs-mouz-m2-inferno.dem', 'rounds': 20}]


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


def main():
    entries = EXTRA[:]
    if DIGESTS.is_file():
        loaded = json.loads(DIGESTS.read_text(encoding='utf-8'))
        entries += [e for e in loaded if e not in EXTRA]

    per_map = {}
    for entry in entries:
        digest = entry['digest']
        match = load(digest)
        if match is None:
            print(f"  跳过（无缓存）: {entry.get('name')}")
            continue
        metrics = profile.moment_metrics(match, frames_of(digest))
        if not metrics.get('moments'):
            print(f"  跳过（无样本）: {entry.get('name')}")
            continue
        per_map.setdefault(entry['map'], []).append({'name': entry.get('name'), 'metrics': metrics})
        print(f"  {entry['map']:<12} {metrics['moments']:>5} 时刻  {entry.get('name')}")

    maps = {}
    for map_name, runs in per_map.items():
        keys = [k for k, _t, _d in profile.DIMENSIONS]
        averaged = {key: round(mean(run['metrics'][key] for run in runs), 1) for key in keys}
        maps[map_name] = {
            'metrics': averaged,
            'matches': len(runs),
            'rounds': sum(1 for _ in runs),
            'sources': [run['name'] for run in runs],
        }

    payload = {'version': 1, 'maps': maps}
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'\n已写入 {OUTPUT}')
    for map_name, data in maps.items():
        print(f"  {map_name}: {data['matches']} 场比赛 · 各项 {data['metrics']}")


if __name__ == '__main__':
    main()
