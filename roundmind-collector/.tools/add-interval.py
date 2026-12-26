"""Add interval tests, expose the interval through the API, and document it."""
import pathlib

root = pathlib.Path(__file__).resolve().parents[1]

# --- tests -----------------------------------------------------------------
t = root / 'tests' / 'test_profile.py'
s = t.read_text(encoding='utf-8')
s = s.rstrip() + '''

# --- score interval -----------------------------------------------------------

def _frames_for(rounds):
    out = {}
    for number in rounds:
        rows = [[('t1', 'T', True, 0, 0, 0, 100),
                 ('t2', 'T', True, 100, 0, 0, 100),
                 ('c1', 'CT', True, 900, 0, 0, 100),
                 ('c2', 'CT', True, 950, 0, 0, 100)]]
        out[number] = [frame(1000 + i * 8, rows[0]) for i in range(20)]
    return out


def test_interval_brackets_the_point_estimate():
    frames = _frames_for(range(1, 11))
    result = profile.score_interval(match_with(), frames, iterations=200)
    assert result['score'] is not None
    assert result['low'] <= result['score'] <= result['high']
    assert result['rounds'] == 10
    assert result['method'] == 'bootstrap over rounds'


def test_interval_is_none_without_rounds():
    result = profile.score_interval(match_with(), {})
    assert result['score'] is None
    assert result['rounds'] == 0


def test_interval_is_deterministic_for_a_fixed_seed():
    frames = _frames_for(range(1, 6))
    first = profile.score_interval(match_with(), frames, iterations=100)
    second = profile.score_interval(match_with(), frames, iterations=100)
    assert first == second


def test_per_round_metrics_skip_empty_rounds():
    frames = _frames_for(range(1, 4))
    frames[9] = []
    rows = profile.per_round_metrics(match_with(), frames)
    assert len(rows) == 3
    assert all(row['moments'] > 0 for row in rows)
'''
t.write_text(s, encoding='utf-8')
print('interval tests appended')

# --- API -------------------------------------------------------------------
p = root / 'collector' / 'analysis_web.py'
u = p.read_text(encoding='utf-8')
old = """    from .profile import moment_metrics, similarity, verdict
    metrics = moment_metrics(match, frames)
    result = similarity(metrics, map_name=match.get('map'))
    return {**result, 'metrics': metrics, 'verdict': verdict(result['score'])}"""
new = """    from .profile import (aggregate_metrics, moment_metrics, per_round_metrics,
                          score_interval, similarity, verdict)
    metrics = moment_metrics(match, frames)
    result = similarity(metrics, map_name=match.get('map'))
    interval = score_interval(match, frames, map_name=match.get('map'))
    return {**result, 'metrics': metrics, 'interval': interval,
            'verdict': verdict(result['score'])}"""
assert u.count(old) == 1
u = u.replace(old, new)
p.write_text(u, encoding='utf-8')
print('API now returns the interval')

# --- README ----------------------------------------------------------------
r = root / 'README.md'
doc = r.read_text(encoding='utf-8')
anchor = '''当前读数：

| 比赛 | 职业相似度 |
|---|---|
| 职业 Inferno（在基线内，偏高） | 93.5 |
| 普通 Mirage | 69.2 |
| 普通 Inferno | 46.6 |

**这两份普通局差了 22 分**，说明分数目前只能当方向看，不能当精确刻度：基线中 4 张图各只有 1 场职业比赛，单场样本的波动足以造成这个量级的差异。'''
new = '''当前读数（分数后面是**回合重采样得到的 95% 区间**）：

| 比赛 | 职业相似度 | 95% 区间 | 回合数 |
|---|---|---|---|
| 职业 Inferno（在基线内，偏高） | 93.5 | — | 20 |
| 普通 Mirage | 69.2 | **54.7 – 79.9** | 9 |
| 普通 Inferno | 46.6 | **27.6 – 65.4** | 23 |

这张表最重要的信息是**区间有多宽**：普通 Inferno 的 95% 区间横跨 27.6 到 65.4，普通 Mirage 是 54.7 到 79.9，两个区间**大面积重叠**。也就是说，之前看到的"两份普通局差 22 分"**完全落在抽样误差之内**，不能据此说哪份打得更好。

所以这个分数目前的正确用法是：看是否明显高于或低于基线，不要比较相差十几分的两场。要让区间收窄，只能增加每张图的职业基线场次。

`score_interval()` 把每回合当作独立样本做 bootstrap（默认 400 次），与基线同理：单场分数的不确定性主要来自回合之间的差异，而不是采样点数。'''
assert doc.count(anchor) == 1
doc = doc.replace(anchor, new)
r.write_text(doc, encoding='utf-8')
print('README updated')
