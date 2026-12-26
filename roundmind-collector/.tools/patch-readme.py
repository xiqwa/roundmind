import pathlib
p = pathlib.Path('README.md')
s = p.read_text(encoding='utf-8')
anchor = '## 显示命名与地图池'
section = '''### 时刻解释（教练式推断）

`collector/insight.py` 把一个时刻拆成教练实际会说的三段：**能核对的事实 → 推断 → 不知道的部分**。每个时刻返回：

```json
{"situation": "第 18.7 秒，miu miu 还活着，5 对 5，最近队友约 1146 单位",
 "knowns": [{"fact": "...", "tick": 2958, "source": "demo"}],
 "reads":  [{"claim": "...", "why": "...", "alternative": "...", "confidence": "medium"}],
 "unknowns": ["他当时实际看到了什么", "队内语音与指挥内容", "他原本想做什么"]}
```

三条硬规则：**每条事实都带 tick**（能跳回复放核对）；**每条推断都带另一种可能**；**缺数据就写进 unknowns**，不填默认值。

推断不只看位置。`collector/vision.py` 用碰撞网格 + 烟体做四射线可见性判断（两端各两个眼睛高度），再叠上 55° 半视场和 3000 单位射程，回答"这一刻他能不能看见那个敌人"：

- 视线通畅且在视野方向 → 记"视野内可能有"
- 被墙挡住 / 穿烟 / 不在视野方向 → 分别写清原因
- 本机没有该地图网格 → 写"无法核实"，不猜

真实比赛（Mirage 9 回合、62 个阵亡前 2 秒的时刻）实测：平均每时刻 **10.4 条可核对事实、2.8 条推断**，信息清单各项都能给出答案。

几何结果的合理性校验（同一样本）：

| 检查 | 结果 |
|---|---|
| 阵亡前 2 秒，受害者几何可见凶手 | 6/62 = **9.7%**（多数阵亡来自视线外，偏高反而说明射线算错） |
| 可见敌人数 | 0 人 52 次、1 人 10 次 |
| 有烟穿过至少一条视线 | 24/62 = 38.7% |

局限：几何用的是本机网格版本，和录像补丁不一致时 README 上方已经说明；烟按模型估算；**几何可见不等于画面里真的出现**，所以措辞一律用"按几何判断"。

'''
assert s.count(anchor) == 1
s = s.replace(anchor, section + anchor)
p.write_text(s, encoding='utf-8')
print('README: 时刻解释 section added,', len(s.splitlines()), 'lines total')
