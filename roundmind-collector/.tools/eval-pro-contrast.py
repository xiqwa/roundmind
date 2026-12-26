"""Compare moment-level behaviour between two matches.

The point is discrimination: if the awareness metrics look identical in a
professional match and an ordinary one, they do not measure anything a pro does
differently, and "80% similar to a pro" would be meaningless.

Geometry-free on purpose, so this runs fast on any cached match.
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


def load(digest):
    for path in CACHE.glob(f'v*-{digest}.json.gz'):
        return json.loads(gzip.decompress(path.read_bytes()).decode('utf-8'))
    raise SystemExit(f'缓存里没有 {digest[:12]}')


def sample(match, digest):
    deaths = defaultdict(list)
    for kill in match.get('kills', ()):
        if kill.get('victim_id'):
            deaths[(kill['round'], kill['victim_id'])].append(kill['tick'])

    stats = defaultdict(float)
    n = 0
    with ZipFile(readable_replay_path(CACHE, digest)) as archive:
        for rnd in match['rounds']:
            try:
                replay = json.loads(gzip.decompress(archive.read(f"{rnd['number']}.json.gz")))
            except KeyError:
                continue
            frames = replay.get('frames') or []
            step_ticks = (frames[1][0] - frames[0][0]) if len(frames) > 1 else 8
            stride = max(1, round(STEP / step_ticks)) if step_ticks else 16
            for index, (tick, rows) in enumerate(frames):
                if index % stride:
                    continue
                alive = [r for r in rows if r[2]]
                if len(alive) < 4:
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
                    n += 1
                    if near_mate is not None:
                        stats['mate_sum'] += near_mate
                        if near_mate <= 400:
                            stats['close_mate'] += 1
                        if near_mate > 1200 and near_enemy is not None and near_enemy <= 900:
                            stats['isolated_threat'] += 1
                    if near_enemy is not None:
                        stats['enemy_sum'] += near_enemy
                        if near_enemy <= 600:
                            stats['enemy_close'] += 1
                    if any(tick < t <= tick + WINDOW for t in deaths[(rnd['number'], pid)]):
                        stats['died'] += 1
                    if row[8] is not None and row[8] < 40:
                        stats['low_hp'] += 1
                    if len(sides[side]) < len(enemies):
                        stats['outnumbered'] += 1

    return {
        'moments': n,
        'mate_avg': stats['mate_sum'] / n if n else 0,
        'enemy_avg': stats['enemy_sum'] / n if n else 0,
        'close_mate_pct': stats['close_mate'] / n * 100 if n else 0,
        'isolated_threat_pct': stats['isolated_threat'] / n * 100 if n else 0,
        'enemy_close_pct': stats['enemy_close'] / n * 100 if n else 0,
        'died_pct': stats['died'] / n * 100 if n else 0,
        'low_hp_pct': stats['low_hp'] / n * 100 if n else 0,
        'outnumbered_pct': stats['outnumbered'] / n * 100 if n else 0,
    }


def main():
    if len(sys.argv) < 3:
        raise SystemExit('用法: eval-pro-contrast.py <digestA> <digestB> [A标签] [B标签]')
    a, b = sys.argv[1], sys.argv[2]
    label_a = sys.argv[3] if len(sys.argv) > 3 else a[:8]
    label_b = sys.argv[4] if len(sys.argv) > 4 else b[:8]
    ra = sample(load(a), a)
    rb = sample(load(b), b)

    rows = [
        ('时刻数', 'moments', '{:.0f}'),
        ('平均最近队友距离', 'mate_avg', '{:.0f}'),
        ('平均最近敌人距离', 'enemy_avg', '{:.0f}'),
        ('贴身队友占比 %', 'close_mate_pct', '{:.1f}'),
        ('孤立且敌人近 %', 'isolated_threat_pct', '{:.1f}'),
        ('敌人 600 内 %', 'enemy_close_pct', '{:.1f}'),
        ('5 秒内阵亡 %', 'died_pct', '{:.1f}'),
        ('残血占比 %', 'low_hp_pct', '{:.1f}'),
        ('人数劣势占比 %', 'outnumbered_pct', '{:.1f}'),
    ]
    print(f'{"指标":<18}{label_a:>12}{label_b:>12}{"差异":>10}')
    for title, key, fmt in rows:
        va, vb = ra[key], rb[key]
        diff = (va - vb) / vb * 100 if vb else 0
        if key == 'moments':
            print(f'{title:<18}{fmt.format(va):>12}{fmt.format(vb):>12}{"":>10}')
        else:
            print(f'{title:<18}{fmt.format(va):>12}{fmt.format(vb):>12}{diff:>+9.0f}%')


if __name__ == '__main__':
    main()
