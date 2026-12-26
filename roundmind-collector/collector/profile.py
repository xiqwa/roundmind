"""How close is a match's behaviour to the professional baseline?

The 80% target needs a number, not a feeling. We cannot compare reasoning to a
coach's head, but we can compare the situations a player creates and survives:

- how close he stays to teammates (trading discipline)
- how rarely he is isolated with an enemy nearby (positional discipline)
- how often he dies within 5 seconds of a sampled moment
- how often he is alive but wounded (pros preserve lives; weaker players die)

Baselines are per map, because "close to a teammate" means different distances on
Mirage and on Inferno. They live in ``pro_baselines.json`` next to this file and are
rebuilt by ``.tools/build-baselines.py`` from the professional demos on this
machine; the module falls back to the Inferno numbers if a map has no entry yet.
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

STEP = 128          # 2s
WINDOW = 320        # 5s look-ahead
CLOSE_TEAMMATE = 400.0
ISOLATED = 1200.0
THREAT = 900.0
LOW_HP = 40

BASELINE_PATH = Path(__file__).with_name('pro_baselines.json')

# 没有该地图基线时的兜底：职业 Inferno 实测（20 回合 / 634 个时刻）
FALLBACK_BASELINE = {
    'mate_avg': 489.0,
    'close_mate_pct': 51.3,
    'isolated_threat_pct': 3.2,
    'died_pct': 6.2,
    'low_hp_pct': 8.0,
    'outnumbered_pct': 18.8,
}

DIMENSIONS = (
    ('mate_avg', '平均最近队友距离', 'closer'),
    ('close_mate_pct', '贴身队友占比', 'higher'),
    ('isolated_threat_pct', '孤立且敌人近', 'lower'),
    ('died_pct', '5 秒内阵亡', 'lower'),
    ('low_hp_pct', '残血存活', 'higher'),
    ('outnumbered_pct', '人数劣势时间', 'lower'),
)

# 权重来自判别效度实测：同一维度在 Inferno 与 Mirage 上方向一致才给满权。
# 「残血存活」在 Inferno 上职业更高、在 Mirage 上却更低，方向不稳定，降为 0.4。
# 权重来自置换检验（职业 41 回合 vs 普通 23 回合，4000 次标签置换）：
#   died_pct          d=1.18  p<0.001  -> 1.0
#   outnumbered_pct   d=1.03  p<0.001  -> 1.0
#   isolated_threat   d=0.42  p=0.106  -> 0.5（方向对，样本还不够）
#   low_hp_pct        d=0.28  p=0.298  -> 0（不显著）
#   mate_avg          d=0.27  p=0.338  -> 0（不显著）
#   close_mate_pct    d=0.12  p=0.653  -> 0（不显著）
# 也就是：目前只有两条信号真正站得住，评分就由它们主导。
WEIGHTS = {
    'mate_avg': 0.0,
    'close_mate_pct': 0.0,
    'isolated_threat_pct': 0.5,
    'died_pct': 1.0,
    'low_hp_pct': 0.0,
    'outnumbered_pct': 1.0,
}

CONFIDENCE_NOTES = {
    'close_mate_pct': '置换检验不显著（d=0.12），不计入评分',
    'low_hp_pct': '置换检验不显著（d=0.28），不计入评分',
    'mate_avg': '置换检验不显著（d=0.27），不计入评分',
    'isolated_threat_pct': '边缘显著（d=0.42, p=0.106），降权计入',
}


def load_baselines():
    """Per-map baselines from disk, or an empty dict when the file is missing."""
    try:
        data = json.loads(BASELINE_PATH.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    maps = data.get('maps') if isinstance(data, dict) else None
    return maps if isinstance(maps, dict) else {}


def baseline_for(map_name, baselines=None):
    baselines = load_baselines() if baselines is None else baselines
    entry = baselines.get(map_name)
    if isinstance(entry, dict) and entry.get('metrics'):
        return entry['metrics']
    return FALLBACK_BASELINE


def _dist(a, b):
    return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2) ** 0.5


def moment_metrics(match, frames_by_round):
    """Behaviour profile of a match. ``frames_by_round`` maps round number to frames."""
    deaths = defaultdict(list)
    for kill in match.get('kills', ()):
        if kill.get('victim_id'):
            deaths[(kill['round'], kill['victim_id'])].append(kill['tick'])

    stats = defaultdict(float)
    moments = 0
    for number, frames in (frames_by_round or {}).items():
        frames = frames or []
        # 回放从回合起点按固定步长采样，起点不一定是 STEP 的倍数；按帧序号取样，
        # 否则不同比赛的命中率会差很多（实测某张图只剩 1/6 的样本）。
        step_ticks = (frames[1][0] - frames[0][0]) if len(frames) > 1 else 8
        stride = max(1, round(STEP / step_ticks)) if step_ticks else 16
        for index, (tick, rows) in enumerate(frames):
            if index % stride:
                continue
            alive = [r for r in rows if r[2]]
            if len(alive) < 4:
                continue
            sides = defaultdict(list)
            for row in alive:
                sides[row[1]].append(row)
            for row in alive:
                pid, side = row[0], row[1]
                pos = (row[3], row[4], row[5])
                if None in pos:
                    continue
                mates = [m for m in sides[side] if m[0] != pid]
                enemies = sides['CT' if side == 'T' else 'T']
                near_mate = min((_dist(pos, (m[3], m[4], m[5])) for m in mates
                                 if None not in (m[3], m[4], m[5])), default=None)
                near_enemy = min((_dist(pos, (x[3], x[4], x[5])) for x in enemies
                                  if None not in (x[3], x[4], x[5])), default=None)
                moments += 1
                if near_mate is not None:
                    stats['mate_sum'] += near_mate
                    if near_mate <= CLOSE_TEAMMATE:
                        stats['close_mate'] += 1
                    if near_mate > ISOLATED and near_enemy is not None and near_enemy <= THREAT:
                        stats['isolated_threat'] += 1
                if any(tick < t <= tick + WINDOW for t in deaths[(number, pid)]):
                    stats['died'] += 1
                if row[8] is not None and row[8] < LOW_HP:
                    stats['low_hp'] += 1
                if len(sides[side]) < len(enemies):
                    stats['outnumbered'] += 1

    if not moments:
        return {'moments': 0}
    return {
        'moments': moments,
        'mate_avg': stats['mate_sum'] / moments,
        'close_mate_pct': stats['close_mate'] / moments * 100,
        'isolated_threat_pct': stats['isolated_threat'] / moments * 100,
        'died_pct': stats['died'] / moments * 100,
        'low_hp_pct': stats['low_hp'] / moments * 100,
        'outnumbered_pct': stats['outnumbered'] / moments * 100,
    }


def per_round_metrics(match, frames_by_round):
    """Per-round metric rows, so the score can carry an honest interval."""
    rows = []
    for number, frames in (frames_by_round or {}).items():
        metrics = moment_metrics(match, {number: frames})
        if metrics.get('moments'):
            rows.append(metrics)
    return rows


def aggregate_metrics(rows):
    """Moment-weighted average of per-round rows."""
    if not rows:
        return {'moments': 0}
    total = sum(row['moments'] for row in rows)
    keys = [key for key, _title, _dir in DIMENSIONS]
    out = {'moments': total}
    for key in keys:
        out[key] = sum(row.get(key, 0.0) * row['moments'] for row in rows) / total
    return out


def score_interval(match, frames_by_round, map_name=None, iterations=400, seed=20261219):
    """Score plus a 95% interval from resampling rounds.

    A single number hides how much rounds disagree; the interval is what tells a
    reader whether a 4-point difference means anything.
    """
    import random
    from statistics import mean

    rows = per_round_metrics(match, frames_by_round)
    if not rows:
        return {'score': None, 'low': None, 'high': None, 'rounds': 0, 'method': 'none'}
    baseline = baseline_for(map_name)
    point = similarity(aggregate_metrics(rows), baseline=baseline)
    rng = random.Random(seed)
    samples = []
    for _ in range(iterations):
        picked = [rows[rng.randrange(len(rows))] for _ in rows]
        score = similarity(aggregate_metrics(picked), baseline=baseline)['score']
        if score is not None:
            samples.append(score)
    samples.sort()
    if not samples:
        return {'score': point['score'], 'low': None, 'high': None, 'rounds': len(rows), 'method': 'bootstrap'}

    def pct(q):
        index = (len(samples) - 1) * q
        low, high = int(index), min(int(index) + 1, len(samples) - 1)
        return samples[low] + (samples[high] - samples[low]) * (index - low)

    return {
        'score': point['score'],
        'low': round(pct(0.025), 1),
        'high': round(pct(0.975), 1),
        'rounds': len(rows),
        'iterations': iterations,
        'method': 'bootstrap over rounds',
    }


def similarity(profile, map_name=None, baseline=None):
    """0-100 similarity to the professional baseline, with per-dimension detail."""
    if baseline is None:
        baseline = baseline_for(map_name) if map_name else FALLBACK_BASELINE
    if not profile or not profile.get('moments'):
        return {'score': None, 'dimensions': [], 'moments': 0, 'baseline_source': None}
    dimensions = []
    for key, title, direction in DIMENSIONS:
        base = baseline.get(key)
        value = profile.get(key)
        if base is None or value is None:
            continue
        gap = abs(value - base) / base if base else 0.0
        score = max(0.0, min(1.0, 1.0 - gap))
        dimensions.append({'key': key, 'title': title, 'direction': direction,
                           'baseline': round(base, 1), 'value': round(value, 1),
                           'score': round(score * 100, 1),
                           'weight': WEIGHTS.get(key, 1.0)})
    for item in dimensions:
        item['used_in_score'] = (item.get('weight') or 0) > 0
        item['note'] = CONFIDENCE_NOTES.get(item['key'], '')
    scored = [item for item in dimensions if item['used_in_score']]
    weights = [item['weight'] for item in scored]
    total = (sum(item['score'] * item['weight'] for item in scored) / sum(weights)
             if weights else None)
    return {'score': round(total, 1) if total is not None else None,
            'dimensions': dimensions, 'moments': profile['moments'],
            'baseline_source': map_name or 'fallback'}


def verdict(score):
    """One sentence a coach would accept for a number like this."""
    if score is None:
        return '样本不足，无法比较。'
    if score >= 80:
        return '这几项行为已经接近职业基线。'
    if score >= 65:
        return '整体结构像职业，但有个别维度明显偏离。'
    if score >= 50:
        return '能看到职业框架，但执行层面差得比较多。'
    return '和职业基线差距明显，先把贴身协同与阵亡前的站位改起来。'
