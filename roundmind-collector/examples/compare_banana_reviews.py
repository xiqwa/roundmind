"""Compare two AI-R02 review sheets without treating empty labels as agreement."""
import argparse
import csv
import json
from collections import Counter
from pathlib import Path

KEY = ("比赛哈希", "回合", "锚点Tick", "玩家代号")
FIELDS = ("动作", "起始Tick", "结束Tick")


def load(path):
    records = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        missing = set(KEY + FIELDS).difference(reader.fieldnames or [])
        if missing:
            raise ValueError(f"{path} 缺少列 {sorted(missing)}")
        for row in reader:
            key = tuple((row[k] or "").strip() for k in KEY)
            if not all(key) or key in records:
                raise ValueError(f"{path}:{reader.line_num} 定位字段缺失或重复")
            action, start, end = ((row[k] or "").strip() for k in FIELDS)
            interval = None
            if start or end:
                try:
                    interval = int(start), int(end)
                except ValueError as exc:
                    raise ValueError(f"{path}:{reader.line_num} 时间边界需填两个整数") from exc
                if not 0 <= interval[0] <= interval[1]:
                    raise ValueError(f"{path}:{reader.line_num} 时间区间无效")
            records[key] = action, interval
    return records


def compare(a, b):
    if a.keys() != b.keys():
        raise ValueError("两表片段集合不同，请核对比赛、回合、Tick 和玩家代号")
    pairs = Counter()
    gaps = []
    ious = []
    differences = []
    for key, (left, first) in a.items():
        right, second = b[key]
        if not left or not right:
            gaps.append([*key, bool(left), bool(right)])
            continue
        pairs[left, right] += 1
        if left != right or first != second:
            differences.append([*key, left, right, first, second])
        if left == right and first and second:
            overlap = max(0, min(first[1], second[1]) - max(first[0], second[0]) + 1)
            union = sum(end - start + 1 for start, end in (first, second)) - overlap
            ious.append(overlap / union)
    n = sum(pairs.values())
    counts_a, counts_b = Counter(), Counter()
    for (left, right), count in pairs.items():
        counts_a[left] += count
        counts_b[right] += count
    correct = sum(count for (left, right), count in pairs.items() if left == right)
    expected = sum(count * counts_b[label] for label, count in counts_a.items())
    denominator = n * n - expected
    return {"片段数": len(a), "双方已填动作": n, "待补动作数": len(gaps),
            "待补清单_定位及AB已填状态": gaps, "动作一致率": correct / n if n else None,
            "动作CohenKappa": (correct * n - expected) / denominator if denominator else None,
            "同动作可比区间数": len(ious), "同动作平均边界IoU": sum(ious) / len(ious) if ious else None,
            "动作混淆_AB及数量": [[*pair, count] for pair, count in sorted(pairs.items())],
            "待复核差异_定位及AB动作区间": differences}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("sheet_a", type=Path)
    cli.add_argument("sheet_b", type=Path)
    args = cli.parse_args()
    try:
        print(json.dumps(compare(load(args.sheet_a), load(args.sheet_b)), ensure_ascii=False, indent=2))
    except (OSError, ValueError) as exc:
        cli.exit(2, f"{exc}\n")
