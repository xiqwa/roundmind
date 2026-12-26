"""Show what the coach-style output actually reads like on real moments."""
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
    names = {p['id']: p['name'] for p in match['players']}
    kills = [k for k in match['kills'] if k.get('enemy')]

    categories = Counter()
    stories = []
    impacts = []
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
            out = insight.explain_from_match(match, replay, tick, kill.get('victim_id'), names=names)
            if not out['focus']:
                continue
            top = out['focus'][0]
            claim = top['claim']
            for key in ('受闪', '孤立', '人数处于劣势', '视野里有敌人', '拿不到', '血量', '身边有烟'):
                if key in claim:
                    categories[key] += 1
                    break
            else:
                categories['其它'] += 1
            impacts.append(top['impact'])
            stories.append(out)

    print(f'样本 {len(stories)} 个时刻，最关键一条的类别分布:')
    for name, count in categories.most_common():
        print(f'  {name:<10} {count:>3}  ({count / len(stories) * 100:4.1f}%)')
    print(f'\n首条影响分: 中位数 {sorted(impacts)[len(impacts)//2]}，最高 {max(impacts)}，最低 {min(impacts)}')

    print('\n=== 三个真实片段 ===')
    for out in stories[:3]:
        print('\n【' + f"第 {out['moment']['round']} 回合 · {out['moment']['name']} · tick {out['moment']['tick']}" + '】')
        print('  ' + out['story'])
        print('  追问：' + out['question'])
        print('  不知道：' + out['unknowns'][0])


if __name__ == '__main__':
    main()
