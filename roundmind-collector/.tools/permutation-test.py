"""Permutation test: do professional rounds differ from ordinary rounds?

The score's confidence interval was too wide to separate the two, but that was about
the *aggregate score*. This asks a sharper question per dimension: given 41
professional rounds and 23 ordinary rounds, is the difference in means larger than
what label-shuffling produces? If a dimension passes, the signal is real and only
the sample size is missing — and the effect size tells us how many rounds would be
needed for the score itself to become decisive.
"""
import gzip
import json
import random
import sys
from pathlib import Path
from statistics import mean, pstdev
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from collector import profile  # noqa: E402
from collector.replay import readable_replay_path  # noqa: E402

CACHE = ROOT / 'data' / 'analysis'
PRO = ['9da916c73bb5ff938c63eeb592aac05fa3a61e56c025d672ab6a50c86117d6db',
       '374b2f600880e2f8b0437314924b3745c2b0d32e63d53abbedd8bfd52ab8b0b8']
ORDINARY = ['d38abdf7595cb5714a8a2dea42df9d07ea81cf16f64e39c2e7a65f314d01eb1a']
KEYS = [key for key, _title, _dir in profile.DIMENSIONS]
SHUFFLES = 4000
random.seed(20261219)


def load(digest):
    path = next(CACHE.glob(f'v*-{digest}.json.gz'))
    return json.loads(gzip.decompress(path.read_bytes()).decode('utf-8'))


def frames_of(digest):
    out = {}
    with ZipFile(readable_replay_path(CACHE, digest)) as archive:
        for entry in archive.namelist():
            if entry.endswith('.json.gz'):
                out[int(entry.split('.')[0])] = json.loads(
                    gzip.decompress(archive.read(entry)))['frames']
    return out


def rounds_of(digests):
    rows = {key: [] for key in KEYS}
    count = 0
    for digest in digests:
        match = load(digest)
        for row in profile.per_round_metrics(match, frames_of(digest)):
            count += 1
            for key in KEYS:
                rows[key].append(row[key])
    return rows, count


def main():
    pro, pro_n = rounds_of(PRO)
    ordinary, ord_n = rounds_of(ORDINARY)
    print(f'职业 {pro_n} 回合 vs 普通 {ord_n} 回合，置换 {SHUFFLES} 次\n')
    print(f'{"维度":<24}{"职业":>8}{"普通":>8}{"差距":>8}{"Cohen d":>9}{"p":>8}{"结论":>10}')

    for key in KEYS:
        a, b = pro[key], ordinary[key]
        diff = mean(a) - mean(b)
        pooled = ((pstdev(a) ** 2 + pstdev(b) ** 2) / 2) ** 0.5
        d = abs(diff) / pooled if pooled else 0.0
        combined = a + b
        observed = abs(diff)
        hits = 0
        for _ in range(SHUFFLES):
            random.shuffle(combined)
            shuffled = abs(mean(combined[:len(a)]) - mean(combined[len(a):]))
            if shuffled >= observed:
                hits += 1
        p = (hits + 1) / (SHUFFLES + 1)
        verdict = '显著' if p < 0.05 else ('边缘' if p < 0.10 else '不显著')
        print(f'{key:<24}{mean(a):>8.1f}{mean(b):>8.1f}{diff:>+8.1f}{d:>9.2f}{p:>8.3f}{verdict:>10}')

    print('\n要把整体分数也区分开，需要的回合数（80% 功效，粗略 n≈16/d²）：')
    for key in KEYS:
        a, b = pro[key], ordinary[key]
        pooled = ((pstdev(a) ** 2 + pstdev(b) ** 2) / 2) ** 0.5
        d = abs(mean(a) - mean(b)) / pooled if pooled else 0.0
        if d <= 0:
            continue
        need = round(16 / (d * d))
        print(f'  {key:<24} d={d:.2f}  每组约需 {need} 回合（≈{max(1, round(need / 20))} 场比赛）')


if __name__ == '__main__':
    main()
