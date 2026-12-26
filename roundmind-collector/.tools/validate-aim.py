"""Sanity check for the crosshair block: where was the victim facing before dying?

Expected shape, if the geometry and angles are right:
- most deaths come from an angle the victim was NOT holding (facing away or angled)
- some deaths happen while he holds the right line but it is blocked (wall/smoke)
- a small number are duels he was actually facing

If almost everyone is "facing toward", the bearing maths is probably inverted.
"""
import gzip
import json
import sys
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from collector import insight  # noqa: E402
from collector.replay import readable_replay_path  # noqa: E402

CACHE = Path(__file__).resolve().parents[1] / 'data' / 'analysis'


def main():
    files = sorted(CACHE.glob('v*-*.json.gz'))
    digest = files[-1].name.split('-')[1][:64]
    match = json.loads(gzip.decompress(files[-1].read_bytes()).decode('utf-8'))
    kills = [k for k in match['kills'] if k.get('enemy')]

    facing = Counter()
    blocked_when_facing = 0
    turning = 0
    total = 0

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
            if not pid:
                continue
            frames = replay.get('frames') or []
            rows = insight._rows(insight._frame_at(frames, tick))
            me = rows.get(pid)
            if not me:
                continue
            try:
                from collector.vision import enemies as vision_enemies
                vis = vision_enemies(match, number, tick, pid, rows)
            except Exception:
                vis = None
            aim = insight.aim_context(frames, tick, pid, me, vis)
            if not aim or not aim.get('facing'):
                continue
            total += 1
            facing[aim['facing']] += 1
            if aim['facing'] == 'toward' and aim.get('line_clear') is False:
                blocked_when_facing += 1
            if aim.get('turn_deg_s') and aim['turn_deg_s'] >= 60:
                turning += 1

    if not total:
        raise SystemExit('没有可评估的样本')
    print(f'样本 {total} 个（阵亡前 2 秒）')
    for key, count in facing.most_common():
        print(f'  朝向 {key:<7} {count:>3}  ({count / total * 100:4.1f}%)')
    print(f'  架对方向但视线被挡: {blocked_when_facing} ({blocked_when_facing / total * 100:.1f}%)')
    print(f'  半秒内转身 ≥60°: {turning} ({turning / total * 100:.1f}%)')


if __name__ == '__main__':
    main()
