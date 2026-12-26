import pathlib
p = pathlib.Path('collector/profile.py')
s = p.read_text(encoding='utf-8')

anchor = "def similarity(profile, map_name=None, baseline=None):"
add = '''def per_round_metrics(match, frames_by_round):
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


''' + anchor
assert s.count(anchor) == 1
s = s.replace(anchor, add)
p.write_text(s, encoding='utf-8')
print('score_interval added')
