"""Sanity checks for the geometry visibility layer.

If the rays were wrong we would see nonsense, so this script asks three questions
whose answers a coach would find plausible:

1. At 2 seconds before a death, how often could the victim geometrically see the
   killer? (Low is expected: most deaths are to someone not yet in view.)
2. How many enemies are typically visible at a moment?
3. How often is smoke actually crossing a line?
"""
import gzip
import json
import sys
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from collector import insight, vision  # noqa: E402
from collector.replay import readable_replay_path  # noqa: E402

CACHE = Path(__file__).resolve().parents[1] / 'data' / 'analysis'


def main():
    files = sorted(CACHE.glob('v*-*.json.gz'))
    if not files:
        raise SystemExit('没有分析缓存')
    digest = files[-1].name.split('-')[1][:64]
    match = json.loads(gzip.decompress(files[-1].read_bytes()).decode('utf-8'))
    kills = [k for k in match['kills'] if k.get('enemy')]

    victim_saw_killer = 0
    victim_total = 0
    visible_counts = Counter()
    smoke_lines = 0
    moments = 0

    with ZipFile(readable_replay_path(CACHE, digest)) as archive:
        cache = {}
        for kill in kills:
            number = kill['round']
            if number not in cache:
                try:
                    cache[number] = json.loads(gzip.decompress(archive.read(f'{number}.json.gz')))
                except KeyError:
                    cache[number] = None
            replay = cache[number]
            if not replay:
                continue
            live = replay.get('live_tick') or 0
            tick = max(live, kill['tick'] - 2 * 64)
            pid = kill.get('victim_id')
            killer = kill.get('actor_id')
            if not pid or not killer:
                continue
            frames = replay.get('frames') or []
            frame = insight._frame_at(frames, tick)
            rows = insight._rows(frame)
            vis = vision.enemies(match, number, tick, pid, rows)
            if not vis:
                continue
            moments += 1
            visible_counts[len([e for e in vis['enemies'] if e['visible']])] += 1
            smoke_lines += int(any(e['smoke_on_line'] for e in vis['enemies']))
            victim_total += 1
            killer_entry = next((e for e in vis['enemies'] if e['id'] == killer), None)
            if killer_entry and killer_entry['visible']:
                victim_saw_killer += 1

    print(f'评估时刻 {moments} 个')
    print(f'1) 阵亡前 2 秒，受害者几何可见凶手: {victim_saw_killer}/{victim_total}'
          f' = {victim_saw_killer / max(1, victim_total) * 100:.1f}%')
    print('2) 可见敌人数分布:', dict(sorted(visible_counts.items())))
    print(f'3) 有烟穿过至少一条视线的时刻: {smoke_lines}/{moments}'
          f' = {smoke_lines / max(1, moments) * 100:.1f}%')


if __name__ == '__main__':
    main()
