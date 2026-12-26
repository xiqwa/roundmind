"""Measure how much of a pro's information checklist the insight layer fills.

For every recorded kill in a cached match we explain that moment and count which
checklist items could be answered with a recorded fact. This is the only honest
proxy we have for "thinking like a pro": we cannot compare to a pro's head, but
we can measure whether the information a pro would want is actually there.
"""
import gzip
import json
import sys
from pathlib import Path
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from collector import insight, tactics  # noqa: E402
from collector.replay import readable_replay_path  # noqa: E402

CACHE = Path(__file__).resolve().parents[1] / 'data' / 'analysis'
SAMPLE = Path(__file__).resolve().parents[2] / 'demos' / 'test_demo.dem'


def load(digest=None):
    files = sorted(CACHE.glob('v*-*.json.gz'))
    if digest:
        files = [f for f in files if digest in f.name]
    if not files:
        raise SystemExit('没有找到分析缓存，先导入一份 Demo')
    path = files[-1]
    match = json.loads(gzip.decompress(path.read_bytes()).decode('utf-8'))
    return path.name.split('-')[1][:64], match


def main():
    digest, match = load(sys.argv[1] if len(sys.argv) > 1 else None)
    rounds = {r['number']: r for r in match['rounds']}
    names = {p['id']: p['name'] for p in match['players']}
    kills = [k for k in match['kills'] if k.get('enemy')]
    tactic_report = tactics.analyze(SAMPLE, match) if SAMPLE.is_file() else {}
    tactic_rounds = {r['number']: r for r in tactic_report.get('rounds', ())}

    keys = ['position', 'hp_weapon', 'teammates', 'enemy_presence', 'utility',
            'recent_contact', 'objective', 'vision', 'economy', 'tactics']
    hits = {k: 0 for k in keys}
    applicable = {k: 0 for k in keys}
    sampled = 0
    reads_total = 0
    facts_total = 0
    per_round = {}

    with ZipFile(readable_replay_path(CACHE, digest)) as archive:
        for number in sorted({k['round'] for k in kills}):
            try:
                replay = json.loads(gzip.decompress(archive.read(f'{number}.json.gz')))
            except KeyError:
                continue
            live = replay.get('live_tick') or 0
            for kill in (k for k in kills if k['round'] == number):
                # 教练看的是决策时刻，不是倒下之后：取阵亡前 2 秒。
                moment = max(live, kill['tick'] - 2 * 64)
                out = insight.explain_from_match(
                    match, replay, moment, kill.get('victim_id') or kill.get('actor_id'),
                    names=names, tactics_round=tactic_rounds.get(number))
                if not out['checklist'].get('sampled'):
                    continue
                sampled += 1
                reads_total += len(out['reads'])
                facts_total += len(out['knowns'])
                for key in keys:
                    value = out['checklist'].get(key)
                    if value is None:
                        continue            # 这一刻没有可回答的内容，不计入分母
                    applicable[key] += 1
                    if value:
                        hits[key] += 1
                per_round.setdefault(number, []).append(out)

    if not sampled:
        raise SystemExit('没有可评估的时刻')

    print(f'比赛 {digest[:12]}  回合 {len(per_round)}  可评估时刻 {sampled}')
    print('信息清单覆盖率（只在"这一刻该有答案"的样本上统计）:')
    for key in keys:
        total = applicable[key]
        rate = hits[key] / total * 100 if total else 0.0
        print(f'  {key:<16} {rate:5.1f}%  ({hits[key]}/{total})')
    overall = sum(hits.values()) / max(1, sum(applicable.values())) * 100
    print(f'  {"合计":<16} {overall:5.1f}%')
    print(f'\n平均每时刻: {facts_total / sampled:.1f} 条可核对事实, {reads_total / sampled:.1f} 条推断')

    sample = per_round[sorted(per_round)[0]][0]
    print('\n=== 样例 ===')
    print('情境:', sample['situation'])
    for fact in sample['knowns'][:4]:
        print('  事实:', fact['fact'])
    for read in sample['reads'][:2]:
        print('  推断:', read['claim'], '｜依据:', read['why'], '｜另一种可能:', read['alternative'])


if __name__ == '__main__':
    main()
