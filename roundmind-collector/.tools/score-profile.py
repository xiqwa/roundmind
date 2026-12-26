"""Print the pro-similarity score for cached matches."""
import gzip
import json
import sys
from pathlib import Path
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from collector import profile  # noqa: E402
from collector.replay import readable_replay_path  # noqa: E402

CACHE = Path(__file__).resolve().parents[1] / 'data' / 'analysis'


def load(digest):
    for path in CACHE.glob(f'v*-{digest}.json.gz'):
        return json.loads(gzip.decompress(path.read_bytes()).decode('utf-8'))
    raise SystemExit(f'缓存里没有 {digest[:12]}')


def frames_of(digest):
    out = {}
    with ZipFile(readable_replay_path(CACHE, digest)) as archive:
        for entry in archive.namelist():
            if not entry.endswith('.json.gz'):
                continue
            number = int(entry.split('.')[0])
            out[number] = json.loads(gzip.decompress(archive.read(entry)))['frames']
    return out


def main():
    targets = [
        ('9da916c73bb5ff938c63eeb592aac05fa3a61e56c025d672ab6a50c86117d6db', '职业 Inferno'),
        ('d38abdf7595cb5714a8a2dea42df9d07ea81cf16f64e39c2e7a65f314d01eb1a', '普通 Inferno'),
        ('84a1a4191302bdd2a3bbb5a727842093744b1fb1a228aeec630369e44b622cb2', '普通 Mirage'),
    ]
    for digest, label in targets:
        try:
            match = load(digest)
            frames = frames_of(digest)
        except (SystemExit, FileNotFoundError, KeyError):
            print(f'{label}: 缓存缺失，跳过')
            continue
        result = profile.score_interval(match, frames, map_name=match.get('map'))
        result['dimensions'] = profile.similarity(
            profile.aggregate_metrics(profile.per_round_metrics(match, frames)),
            map_name=match.get('map'))['dimensions']
        print(f"\n=== {label}（{match.get('map')} · {result['rounds']} 个回合）===")
        span = ''
        if result.get('low') is not None:
            span = f"（95% 区间 {result['low']}–{result['high']}，{result['rounds']} 回合重采样）"
        print(f"  职业相似度: {result['score']} / 100{span} — {profile.verdict(result['score'])}")
        for dim in result['dimensions']:
            arrow = '↑' if dim['value'] > dim['baseline'] else '↓'
            print(f"    {dim['title']:<12} {dim['value']:>7} vs {dim['baseline']:>7}  {arrow}  得分 {dim['score']}")


if __name__ == '__main__':
    main()
