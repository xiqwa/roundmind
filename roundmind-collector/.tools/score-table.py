"""Print pro/ordinary scores with 95% intervals after the permutation-based reweighting."""
import gzip
import json
import sys
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from collector import profile  # noqa: E402
from collector.replay import readable_replay_path  # noqa: E402

CACHE = ROOT / 'data' / 'analysis'
TARGETS = [
    ('9da916c73bb5ff938c63eeb592aac05fa3a61e56c025d672ab6a50c86117d6db', '职业 Inferno'),
    ('374b2f600880e2f8b0437314924b3745c2b0d32e63d53abbedd8bfd52ab8b0b8', '职业 Inferno #2'),
    ('d38abdf7595cb5714a8a2dea42df9d07ea81cf16f64e39c2e7a65f314d01eb1a', '普通 Inferno'),
    ('84a1a4191302bdd2a3bbb5a727842093744b1fb1a228aeec630369e44b622cb2', '普通 Mirage'),
]


def main():
    for digest, label in TARGETS:
        match = json.loads(gzip.decompress(
            next(CACHE.glob(f'v*-{digest}.json.gz')).read_bytes()).decode('utf-8'))
        frames = {}
        with ZipFile(readable_replay_path(CACHE, digest)) as archive:
            for entry in archive.namelist():
                if entry.endswith('.json.gz'):
                    frames[int(entry.split('.')[0])] = json.loads(
                        gzip.decompress(archive.read(entry)))['frames']
        result = profile.score_interval(match, frames, map_name=match.get('map'))
        print(f"{label:<14}{match.get('map'):<12}分数 {result['score']:>5}"
              f"   95% 区间 {result['low']:>5} - {result['high']:>5}"
              f"   {result['rounds']} 回合")


if __name__ == '__main__':
    main()
