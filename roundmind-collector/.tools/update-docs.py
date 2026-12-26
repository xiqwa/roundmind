import pathlib, re

# 1) 修测试：PRO_BASELINE 已改名为 FALLBACK_BASELINE
t = pathlib.Path('tests/test_profile.py')
s = t.read_text(encoding='utf-8')
s = s.replace('profile.PRO_BASELINE', 'profile.FALLBACK_BASELINE')
t.write_text(s, encoding='utf-8')
print('test fixed')

# 2) 替换 README 里过时的评分小节
r = pathlib.Path('README.md')
doc = r.read_text(encoding='utf-8')
start = doc.index('### 职业相似度评分')
end = doc.index('### 校准：这些推断有没有用')
section = '''### 职业相似度评分（"八成相似"的可测版本）

目标里说的"和职业选手八成相似"，需要一个数字而不是感觉。`collector/profile.py` 用六个行为维度对照**按地图**的职业基线：

| 维度 | 含义 | 方向 | 权重 |
|---|---|---|---|
| 平均最近队友距离 | 互换阵型的贴身程度 | 越近越像 | 1.0 |
| 贴身队友占比（≤400） | 能立刻补枪的比例 | 越高越像 | 1.0 |
| 孤立且敌人近 | 被单独抓到的频率 | 越低越像 | 1.0 |
| 5 秒内阵亡 | 站位造成的暴露 | 越低越像 | 1.0 |
| 残血存活 | 残血时还能留在场上的比例 | 越高越像 | **0.4** |
| 人数劣势时间 | 主动制造或承受的劣势 | 越低越像 | 1.0 |

每维按 `1 - |实际值 - 职业基线| / 基线` 打 0–100 后加权平均。基线存放在 `collector/pro_baselines.json`，由 `.tools/build-baselines.py` 从本机职业 demo 重建：

| 地图 | 比赛数 | 采样时刻 | 平均贴身距离 | 贴身占比 | 孤立且敌人近 | 5 秒阵亡 |
|---|---|---|---|---|---|---|
| Inferno | 2 | 17,766 | 578 | 45.0% | 2.6% | 4.2% |
| Dust2 | 1 | 11,318 | 625 | 38.3% | 2.8% | 4.5% |
| Mirage | 1 | 8,023 | 676 | 37.3% | 4.9% | 4.6% |

**必须按地图分基线**：职业 Mirage 的平均贴身距离 676，比 Inferno 的 578 松近 17%，混用会得出错误结论。

当前读数：

| 比赛 | 职业相似度 |
|---|---|
| 职业 Inferno（在基线内，偏高） | 94.8 |
| 普通 Inferno | 63.0 |
| 普通 Mirage | 70.4 |

"八成分"因此落在有意义的位置：明显高于普通局（63–70），接近但低于职业基线。

**两个过程中发现的问题**（都会影响读数的可信度）：

1. **采样口径错误已修**：最初按 `tick % 128 == 0` 取样，但回放帧从回合起点按固定步长采，起点不一定是 128 的倍数——某些比赛只命中 1/6 的帧，Mirage 基线曾因此只有 456 个时刻。改成按帧序号取样后，四份基线样本从几百升到 8000–11000。
2. **「残血存活」方向不稳定**：Inferno 上职业（6.0%）高于普通（4.7%），Mirage 上却反过来（职业 3.2% vs 普通 7.0%）。方向不一致说明它可能反映的是对局风格而不是水平，已降到 0.4 权重并标注。

局限：基线只有 4 场职业比赛（Inferno 2 场、其余各 1 场），Dust2 和 Mirage 还没有交叉验证；评的是**行为统计**，不是推理过程，所以这个分数不能等同于"想得像职业"。`GET /api/analysis/{id}/profile` 可直接取分。

'''
doc = doc[:start] + section + doc[end:]
r.write_text(doc, encoding='utf-8')
print('README section replaced,', len(doc.splitlines()), 'lines')
