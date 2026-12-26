"""How often do compound reads fire, and do they lead the narrative?

A compound read is worth adding only if it shows up and ranks high; otherwise it is
dead code. This script samples pre-death moments and reports which kind of read
ends up first, plus the actual text.
"""
import gzip
import json
import sys
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from collector import insight  # noqa: E402
from collector.replay import readable_replay_path  # noqa: E402

CACHE = ROOT / 'data' / 'analysis'
COMPOUND = ('队友刚倒下', '刚少一个人', '刚拿到人头', '画面还白着', '包已经下了')


def load(digest):
    for path in CACHE.glob(f'v*-{digest}.json.gz'):
        return json.loads(gzip.decompress(path.read_bytes()).decode('utf-8'))
    raise SystemExit('缓存缺失')


def main():
    digest = sys.argv[1] if len(sys.argv) > 1 else '374b2f600880e2f8b0437314924b3745c2b0d32e63d53abbedd8bfd52ab8b0b8'
    match = load(digest)
    names = {p['id']: p['name'] for p in match['players']}
    kills = [k for k in match['kills'] if k.get('enemy')]
    tops = Counter()
    compound_total = 0
    stories = []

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
            tick = max(replay.get('live_tick') or 0, kill['tick'] - 2 * 64)
            out = insight.explain_from_match(match, replay, tick, kill.get('victim_id'), names=names)
            if not out['focus']:
                continue
            compound_total += sum(1 for r in out['reads']
                                  if any(key in r['claim'] for key in COMPOUND))
            top = out['focus'][0]['claim']
            label = next((key for key in COMPOUND if key in top), None)
            if label is None:
                for key in ('受闪', '孤立', '人数处于劣势', '视野里有敌人', '正在看的方向', '血量', '身边有烟', '准星'):
                    if key in top:
                        label = key
                        break
            tops[label or '其它'] += 1
            if len(stories) < 3 and label:
                stories.append(out)

    total = sum(tops.values())
    print(f'样本 {total} 个时刻，复合判断共出现 {compound_total} 次'
          f'（平均每时刻 {compound_total / max(1, total):.2f} 条）\n')
    print('最关键的推断属于哪一类：')
    for name, count in tops.most_common():
        mark = ' [复合]' if name in COMPOUND else ''
        print(f'  {name:<14} {count:>4}  ({count / total * 100:4.1f}%){mark}')

    print('\n=== 三个以复合判断开头的片段 ===')
    for out in stories:
        print('\n【' + f"第 {out['moment']['round']} 回合 · {out['moment']['name']}" + '】')
        print('  ' + out['story'])
        print('  追问：' + out['question'])


if __name__ == '__main__':
    main()
