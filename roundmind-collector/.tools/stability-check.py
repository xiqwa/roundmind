"""How stable is a baseline built from one or two matches?

A single professional match gives a number, but a number is not a baseline. This
script measures, per map, how far apart the individual matches sit on each
dimension, and compares that spread with the gap between professional and ordinary
play. A dimension whose match-to-match spread is as large as the pro/ordinary gap
cannot separate players reliably, no matter how good the average looks.
"""
import gzip
import json
import sys
from pathlib import Path
from statistics import mean, pstdev
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from collector import profile  # noqa: E402
from collector.replay import readable_replay_path  # noqa: E402

CACHE = ROOT / 'data' / 'analysis'
DIGESTS = ROOT / '.tools' / 'pro-digests.json'
DIGESTS2 = ROOT / '.tools' / 'pro-digests-2.json'
ORDINARY = [
    {'digest': 'd38abdf7595cb5714a8a2dea42df9d07ea81cf16f64e39c2e7a65f314d01eb1a',
     'map': 'de_inferno', 'name': '普通 Inferno'},
    {'digest': '84a1a4191302bdd2a3bbb5a727842093744b1fb1a228aeec630369e44b622cb2',
     'map': 'de_mirage', 'name': '普通 Mirage'},
]
KEYS = [key for key, _title, _dir in profile.DIMENSIONS]


def load(digest):
    for path in CACHE.glob(f'v*-{digest}.json.gz'):
        return json.loads(gzip.decompress(path.read_bytes()).decode('utf-8'))
    return None


def frames_of(digest):
    out = {}
    with ZipFile(readable_replay_path(CACHE, digest)) as archive:
        for entry in archive.namelist():
            if entry.endswith('.json.gz'):
                out[int(entry.split('.')[0])] = json.loads(
                    gzip.decompress(archive.read(entry)))['frames']
    return out


def collect(entries):
    out = []
    seen = set()
    for entry in entries:
        if entry['digest'] in seen:
            continue
        seen.add(entry['digest'])
        match = load(entry['digest'])
        if match is None:
            continue
        metrics = profile.moment_metrics(match, frames_of(entry['digest']))
        if metrics.get('moments'):
            out.append({**entry, 'metrics': metrics})
    return out


def read_list(path):
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding='utf-8'))
    return data if isinstance(data, list) else [data]


def main():
    pro = collect(read_list(DIGESTS) + read_list(DIGESTS2))
    ordinary = collect(ORDINARY)
    by_map = {}
    for item in pro:
        by_map.setdefault(item['map'], []).append(item)

    print('每个维度的"比赛间波动" vs "职业/普通差距"\n')
    for map_name, items in sorted(by_map.items()):
        ords = [o for o in ordinary if o['map'] == map_name]
        print(f'=== {map_name}（{len(items)} 场职业）===')
        for key in KEYS:
            values = [item['metrics'][key] for item in items]
            avg = mean(values)
            line = f'  {key:<22} 职业均值 {avg:8.1f}'
            if len(values) >= 2:
                spread = max(values) - min(values)
                line += f'  比赛间极差 {spread:7.1f}'
                if ords:
                    gap = abs(avg - mean(o['metrics'][key] for o in ords))
                    line += f'  与普通差 {gap:7.1f}  ' + ('[!] 波动≥差距' if spread >= gap else '  可分辨')
            else:
                line += '  单场，波动无法评估'
                if ords:
                    line += f'  与普通差 {abs(avg - mean(o["metrics"][key] for o in ords)):7.1f}'
            print(line)
        print()

    print('=== 跨地图差异（说明为什么必须按图分基线）===')
    for key in KEYS:
        vals = [mean(item['metrics'][key] for item in items) for items in by_map.values()]
        print(f'  {key:<22} 最低 {min(vals):7.1f}  最高 {max(vals):7.1f}  跨度 {max(vals)-min(vals):7.1f}')


if __name__ == '__main__':
    main()
