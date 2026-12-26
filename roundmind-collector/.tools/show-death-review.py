"""Print death reviews from a cached match."""
import gzip
import json
import sys
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from collector import death_review  # noqa: E402
from collector.replay import readable_replay_path  # noqa: E402

CACHE = ROOT / 'data' / 'analysis'


def main():
    digest = sys.argv[1] if len(sys.argv) > 1 else '374b2f600880e2f8b0437314924b3745c2b0d32e63d53abbedd8bfd52ab8b0b8'
    match = next(json.loads(gzip.decompress(p.read_bytes()).decode('utf-8'))
                 for p in CACHE.glob(f'v*-{digest}.json.gz'))
    names = {p['id']: p['name'] for p in match['players']}
    kills = [k for k in match['kills'] if k.get('enemy')][:4]

    with ZipFile(readable_replay_path(CACHE, digest)) as archive:
        cache = {}
        for kill in kills:
            number = kill['round']
            if number not in cache:
                cache[number] = json.loads(gzip.decompress(archive.read(f'{number}.json.gz')))
            review = death_review.review_death(match, cache[number], kill, names=names)
            print(f"\n=== 第 {review['round']} 回合 · {review['victim']['name']} ===")
            print('  ' + review['story'])
            for factor in review['factors']:
                print(f"    · {factor['factor']:<4} {factor['value']}")


if __name__ == '__main__':
    main()
