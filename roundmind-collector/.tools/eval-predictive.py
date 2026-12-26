"""Does the read actually predict what happens next?

This is the only calibration available without human-annotated demos: a pro's read
should say something about the next few seconds. If "isolated" moments die at the
same rate as everything else, that read is decoration, not analysis.

Sampling: every 2 seconds of every round, every alive player. Outcome: died within
the next 5 seconds. No geometry is used here, so this measures the cheap reads
(isolation, HP, numbers, utility) independently of the visibility layer.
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
STEP = 128          # 2s
WINDOW = 320        # 5s look-ahead
ISOLATED = 1200.0
NEAR = 400.0


def dist(a, b):
    return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2) ** 0.5


def main():
    files = sorted(CACHE.glob('v*-*.json.gz'))
    digest = files[-1].name.split('-')[1][:64]
    match = json.loads(gzip.decompress(files[-1].read_bytes()).decode('utf-8'))

    deaths = defaultdict(list)
    for kill in match.get('kills', ()):
        victim = kill.get('victim_id')
        if victim:
            deaths[(kill['round'], victim)].append(kill['tick'])

    buckets = defaultdict(lambda: [0, 0])   # name -> [moments, deaths]
    base = [0, 0]

    with ZipFile(readable_replay_path(CACHE, digest)) as archive:
        rounds = {r['number']: r for r in match['rounds']}
        for number, rnd in rounds.items():
            try:
                replay = json.loads(gzip.decompress(archive.read(f'{number}.json.gz')))
            except KeyError:
                continue
            frames = replay.get('frames') or {}
            if not frames:
                continue
            end = replay.get('end_tick') or rnd.get('end_tick')
            for frame in frames:
                tick, rows = frame[0], frame[1]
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
                    nearest = min((dist(pos, (m[3], m[4], m[5])) for m in mates
                                   if None not in (m[3], m[4], m[5])), default=None)
                    died = any(tick < t <= tick + WINDOW for t in deaths[(number, pid)])
                    base[0] += 1
                    base[1] += int(died)

                    def note(name, hit):
                        if not hit:
                            return
                        buckets[name][0] += 1
                        buckets[name][1] += int(died)

                    note('孤立（最近队友 >1200）', nearest is not None and nearest > ISOLATED)
                    note('贴身（≤400）', nearest is not None and nearest <= NEAR)
                    note('血量 <40', row[8] is not None and row[8] < 40)
                    note('人数劣势', len(sides[side]) < len(enemies))
                    note('人数优势', len(sides[side]) > len(enemies))
                    if nearest is None:
                        note('没有存活队友采样', True)

    if not base[0]:
        raise SystemExit('没有采样到任何时刻')
    rate = base[1] / base[0]
    print(f'样本 {base[0]} 个时刻，基准死亡率（5 秒内）= {rate * 100:.1f}%')
    print()
    print(f'{"处境":<22}{"样本":>7}{"死亡率":>9}{"相对基准":>10}')
    for name, (n, d) in sorted(buckets.items(), key=lambda kv: -(kv[1][1] / max(1, kv[1][0]))):
        r = d / n
        print(f'{name:<22}{n:>7}{r * 100:>8.1f}%{r / rate:>9.2f}x')


if __name__ == '__main__':
    main()
