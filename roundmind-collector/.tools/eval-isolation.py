"""Tune the isolation rule by testing variants against the death outcome.

The first calibration showed "nearest teammate >1200" only lifts the 5-second death
rate by 1.16x — far too weak for a read that was weighted as high impact. This
script tests narrower definitions to find one that actually predicts.
"""
import gzip
import json
import sys
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from collector.replay import readable_replay_path  # noqa: E402

CACHE = Path(__file__).resolve().parents[1] / 'data' / 'analysis'
STEP = 128
WINDOW = 320


def dist(a, b):
    return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2) ** 0.5


VARIANTS = [
    ('队友 >1200', lambda m, e: m is not None and m > 1200),
    ('队友 >1000', lambda m, e: m is not None and m > 1000),
    ('队友 >800', lambda m, e: m is not None and m > 800),
    ('队友 >600', lambda m, e: m is not None and m > 600),
    ('队友 >1200 且有敌人 <900', lambda m, e: m is not None and m > 1200 and e is not None and e < 900),
    ('队友 >800 且有敌人 <900', lambda m, e: m is not None and m > 800 and e is not None and e < 900),
    ('队友 >600 且有敌人 <600', lambda m, e: m is not None and m > 600 and e is not None and e < 600),
    ('敌人比队友近 >600', lambda m, e: m is not None and e is not None and m - e > 600),
]


def main():
    files = sorted(CACHE.glob('v*-*.json.gz'))
    digest = files[-1].name.split('-')[1][:64]
    match = json.loads(gzip.decompress(files[-1].read_bytes()).decode('utf-8'))
    deaths = defaultdict(list)
    for kill in match.get('kills', ()):
        if kill.get('victim_id'):
            deaths[(kill['round'], kill['victim_id'])].append(kill['tick'])

    stats = {name: [0, 0] for name, _ in VARIANTS}
    base = [0, 0]

    with ZipFile(readable_replay_path(CACHE, digest)) as archive:
        for rnd in match['rounds']:
            try:
                replay = json.loads(gzip.decompress(archive.read(f"{rnd['number']}.json.gz")))
            except KeyError:
                continue
            for tick, rows in replay.get('frames') or ():
                if tick % STEP:
                    continue
                alive = [r for r in rows if r[2]]
                if len(alive) < 2:
                    continue
                sides = defaultdict(list)
                for r in alive:
                    sides[r[1]].append(r)
                for row in alive:
                    pid, side = row[0], row[1]
                    pos = (row[3], row[4], row[5])
                    if None in pos:
                        continue
                    mates = [m for m in sides[side] if m[0] != pid]
                    enemies = sides['CT' if side == 'T' else 'T']
                    near_mate = min((dist(pos, (m[3], m[4], m[5])) for m in mates
                                     if None not in (m[3], m[4], m[5])), default=None)
                    near_enemy = min((dist(pos, (x[3], x[4], x[5])) for x in enemies
                                      if None not in (x[3], x[4], x[5])), default=None)
                    died = any(tick < t <= tick + WINDOW for t in deaths[(rnd['number'], pid)])
                    base[0] += 1
                    base[1] += int(died)
                    for name, rule in VARIANTS:
                        try:
                            if rule(near_mate, near_enemy):
                                stats[name][0] += 1
                                stats[name][1] += int(died)
                        except TypeError:
                            continue

    rate = base[1] / base[0]
    print(f'基准死亡率 {rate * 100:.1f}%（样本 {base[0]}）\n')
    print(f'{"变体":<24}{"样本":>7}{"死亡率":>9}{"倍数":>8}')
    ranked = []
    for name, (n, d) in stats.items():
        if n < 20:
            continue
        r = d / n
        ranked.append((r / rate, name, n, r))
    for lift, name, n, r in sorted(ranked, reverse=True):
        print(f'{name:<24}{n:>7}{r * 100:>8.1f}%{lift:>7.2f}x')


if __name__ == '__main__':
    main()
