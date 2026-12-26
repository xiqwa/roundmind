"""Do the compound reads predict anything?

Five compound rules were added last round. Like every other rule in this project,
they have to earn their place: if moments matching a rule are not more dangerous
than average, the rule is decoration and should be removed or reweighted.

Sampling is unbiased here — every 2 seconds, every alive player — not the
pre-death moments used for writing samples, so the lift numbers mean something.
"""
import gzip
import json
import sys
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from collector.replay import readable_replay_path  # noqa: E402

CACHE = ROOT / 'data' / 'analysis'
STEP = 128
WINDOW = 320
ISOLATED = 1200.0
THREAT = 900.0
CLOSE = 600.0


def dist(a, b):
    return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2) ** 0.5


def main():
    digest = sys.argv[1] if len(sys.argv) > 1 else '374b2f600880e2f8b0437314924b3745c2b0d32e63d53abbedd8bfd52ab8b0b8'
    match = next(json.loads(gzip.decompress(p.read_bytes()).decode('utf-8'))
                 for p in CACHE.glob(f'v*-{digest}.json.gz'))

    kills = [k for k in match.get('kills', ()) if k.get('enemy')]
    deaths = defaultdict(list)
    for kill in kills:
        if kill.get('victim_id'):
            deaths[(kill['round'], kill['victim_id'])].append(kill['tick'])

    # 受闪窗口：[start, end)
    blinds = defaultdict(list)
    for event in match.get('utility', ()):
        if event.get('type') == 'flashbang' and event.get('action') == 'blind' and event.get('victim_id'):
            start, end = event.get('tick'), event.get('end_tick')
            if start is not None and end is not None:
                blinds[(event.get('round'), event['victim_id'])].append((start, end))

    plant_tick = {}
    for event in match.get('c4', ()):
        if event.get('action') == 'bomb_planted':
            plant_tick[event.get('round')] = event.get('tick')

    rules = {
        '队友刚倒下 + 孤立': 0,
        '刚少一人 + 敌人近': 0,
        '刚拿到人头 + 人数占优': 0,
        '受闪 + 敌人近': 0,
        '包已下 + CT': 0,
        '基线（全部时刻）': 0,
    }
    totals = {key: [0, 0] for key in rules}

    with ZipFile(readable_replay_path(CACHE, digest)) as archive:
        for rnd in match['rounds']:
            number = rnd['number']
            try:
                replay = json.loads(gzip.decompress(archive.read(f'{number}.json.gz')))
            except KeyError:
                continue
            frames = replay.get('frames') or []
            if len(frames) < 2:
                continue
            step_ticks = frames[1][0] - frames[0][0] or 8
            stride = max(1, round(STEP / step_ticks))
            for index, (tick, rows) in enumerate(frames):
                if index % stride:
                    continue
                alive = [r for r in rows if r[2]]
                if len(alive) < 4:
                    continue
                sides = defaultdict(list)
                for r in alive:
                    sides[r[1]].append(r)

                recent = [k for k in kills
                          if k['round'] == number and tick - 10 * 64 <= k['tick'] <= tick]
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
                    died = any(tick < t <= tick + WINDOW for t in deaths[(number, pid)])
                    totals['基线（全部时刻）'][0] += 1
                    totals['基线（全部时刻）'][1] += int(died)

                    mate_down = any(k.get('victim_side') == side and k.get('victim_id') != pid
                                    for k in recent)
                    we_killed = any(k.get('side') == side for k in recent)
                    blind = any(start <= tick < end for start, end in blinds.get((number, pid), ()))
                    planted = plant_tick.get(number) is not None and plant_tick[number] <= tick

                    checks = {
                        '队友刚倒下 + 孤立': mate_down and near_mate is not None and near_mate > ISOLATED,
                        '刚少一人 + 敌人近': mate_down and near_enemy is not None and near_enemy <= THREAT,
                        '刚拿到人头 + 人数占优': we_killed and len(sides[side]) > len(enemies),
                        '受闪 + 敌人近': blind and near_enemy is not None and near_enemy <= CLOSE,
                        '包已下 + CT': planted and side == 'CT',
                    }
                    for name, hit in checks.items():
                        if hit:
                            totals[name][0] += 1
                            totals[name][1] += int(died)

    base_n, base_d = totals['基线（全部时刻）']
    base_rate = base_d / base_n if base_n else 0
    print(f'基线：{base_n} 个时刻，5 秒内阵亡 {base_rate * 100:.2f}%\n')
    print(f'{"复合判断":<24}{"命中":>8}{"阵亡率":>9}{"倍数":>8}{"判定":>10}')
    for name in rules:
        n, d = totals[name]
        if name == '基线（全部时刻）' or n < 30:
            if name != '基线（全部时刻）':
                print(f'{name:<24}{n:>8}{"—":>9}{"—":>8}{"样本不足":>10}')
            continue
        rate = d / n
        lift = rate / base_rate if base_rate else 0
        verdict = '有效' if lift >= 1.5 else ('偏弱' if lift >= 1.15 else '无用')
        print(f'{name:<24}{n:>8}{rate * 100:>8.2f}%{lift:>7.2f}x{verdict:>10}')


if __name__ == '__main__':
    main()
