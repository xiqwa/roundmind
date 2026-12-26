"""Print per-player awareness reports for a cached match."""
import gzip
import json
import sys
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from collector import player_awareness  # noqa: E402
from collector.replay import readable_replay_path  # noqa: E402

CACHE = ROOT / 'data' / 'analysis'


def main():
    digest = sys.argv[1] if len(sys.argv) > 1 else '374b2f600880e2f8b0437314924b3745c2b0d32e63d53abbedd8bfd52ab8b0b8'
    match = next(json.loads(gzip.decompress(p.read_bytes()).decode('utf-8'))
                 for p in CACHE.glob(f'v*-{digest}.json.gz'))
    frames = {}
    with ZipFile(readable_replay_path(CACHE, digest)) as archive:
        for entry in archive.namelist():
            if entry.endswith('.json.gz'):
                frames[int(entry.split('.')[0])] = json.loads(gzip.decompress(archive.read(entry)))['frames']

    print(f'比赛 {digest[:12]} · {match.get("map")} · {len(match["rounds"])} 回合\n')
    reports = [player_awareness.player_report(match, frames, p['id']) for p in match['players']]
    reports.sort(key=lambda r: -(r['death_rate_pct'] or 0))
    for report in reports:
        print(f"=== {report['player']['name']} （{report['moments']} 个时刻）===")
        print(f"  五秒内阵亡率 {report['death_rate_pct']}%  队伍 {report['team_death_rate_pct']}%"
              f"  平均贴身距离 {report['mate_distance_avg']}")
        for item in report['situations'][:3]:
            if item['moments']:
                print(f"    {item['kind']:<12} {item['moments']:>4} 次  占 {item['share_pct']}%"
                      f"  其中阵亡 {item['deaths']}（{item['death_rate_pct']}%）")
        print(f"  → {report['verdict']}")
        print()


if __name__ == '__main__':
    main()
