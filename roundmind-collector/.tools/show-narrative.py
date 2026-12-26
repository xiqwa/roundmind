"""Print round narratives from a cached match, so the text can be judged as writing."""
import gzip
import json
import sys
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from collector import economy as economy_module  # noqa: E402
from collector import narrative  # noqa: E402
from collector.replay import readable_replay_path  # noqa: E402

CACHE = ROOT / 'data' / 'analysis'


def load(digest):
    for path in CACHE.glob(f'v*-{digest}.json.gz'):
        return json.loads(gzip.decompress(path.read_bytes()).decode('utf-8'))
    raise SystemExit('缓存缺失')


def main():
    digest = sys.argv[1]
    match = load(digest)
    tactics = match.get('tactics') or {}
    tactics_rounds = {r['number']: r for r in tactics.get('rounds', ())}
    wanted = [int(x) for x in sys.argv[2:]] or [1, 5, 10]

    with ZipFile(readable_replay_path(CACHE, digest)) as archive:
        for number in wanted:
            try:
                replay = json.loads(gzip.decompress(archive.read(f'{number}.json.gz')))
            except KeyError:
                print(f'第 {number} 回合没有回放')
                continue
            round_info = next((r for r in match['rounds'] if r['number'] == number), {})
            try:
                eco = economy_module.round_economy(match, round_info)
            except Exception:
                eco = {}
            result = narrative.analyze_round(match, number, replay.get('frames') or [],
                                             tactics_round=tactics_rounds.get(number), economy=eco)
            print(f"\n=== 第 {result['round']} 回合 · {result['winner_side']} 胜 · "
                  f"{result['end_reason'] or '正常结束'} ===")
            print('  ' + result['story'])
            for point in result['turning_points']:
                print(f"    · {point['title']}：{point['evidence']}")
            for lesson in result['lessons']:
                print(f"    → {lesson}")


if __name__ == '__main__':
    main()
