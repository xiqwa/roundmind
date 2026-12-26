# CS Lens 交接文档

> 历史记录。原型已归档到本目录，真实测试 Demo 仍在工作区根目录下的 `demos`；未下完的职业压缩包和旧生成报告已清理。当前版本请看 [RoundMind](../../README.md)。

## 接手进度补充（2026-11-01）

- 已实现 `report.py`、`pro.py`、`cli.py`、`__main__.py`，补充 README、requirements 与报告测试。
- `python -m cslens analyze demos/test_demo.dem` 已验证通过，输出离线中文 HTML、JSON、12 张热力图；支持 `--team` / `--player` / `--out`。
- `python -m cslens report out/test_demo/analysis.json` 可独立生成报告。
- 修复核心队伍统计中距离矩阵覆盖死亡数的错误、热力图颜色表缺少 alpha 的错误、下包位置字典键判断、首杀转化率分母。
- smoke_test、2 项报告测试、筛选与非法队伍输入已验证；Chrome 无头模式渲染并检查首页中文与布局，预览 `out/test_demo/report-preview.png`。
- 当前受限进程缺少架构环境变量，运行解析前设置 `$env:PROCESSOR_ARCHITECTURE='AMD64'` 可解决 Polars 导入检测失败，未跳过 CPU 检查。
- AI 接口继续暂停，未提供 `--ai` / `--config`；职业 demo 仍未完成下载。下方原始交接状态表保留作历史记录，以上补充为准。

---

> 用途：把当前进度完整交给 ChatGPT / 另一位开发者继续。
> 更新时间：2026-10-31
> 当前状态：**分析引擎可用，报告层与 AI 层未完成。**

---

## 1. 项目目标

输入一场 CS2 比赛 demo（.dem），输出一份中文复盘，回答：

- 单个选手：枪法、选位、道具、经济、配合上的不足是什么？
- 整支队伍：战术、默认、进点、回防、补枪、经济管理的问题是什么？
- 每个问题都要有**回合/事件证据**，而不是空泛评价。
- 结合职业选手思路 / POV，给出可执行的学习与训练建议。

最终形态设想：

```powershell
python -m cslens analyze demos/xxx.dem --team "Vitality" --player "ZywOo" --ai
# 输出 out/xxx/report.html + analysis.json
```

---

## 2. 当前状态（TL;DR）

| 模块 | 文件 | 状态 |
|---|---|---|
| demo 解析与指标 | `cslens/core.py` | ✅ 可用 |
| 证据化 findings | `cslens/core.py` | ✅ 可用（规则版） |
| 热力图 | `cslens/core.py::render_heatmaps` | ✅ 已实现，未接入报告 |
| 中文 HTML 报告 | `cslens/report.py` | ❌ 未写 |
| AI 教练层 | `cslens/ai.py` | ❌ 未写（按要求暂停） |
| 职业 POV 库 | `cslens/pro.py` | ❌ 未写 |
| CLI | `cslens/cli.py` | ❌ 未写 |
| README / requirements | 根目录 | ❌ 未写 |
| 测试 demo | `demos/test_demo.dem` | ✅ 已下载并跑通 |
| 职业 demo | `demos/pro_vitality_mouz.rar` | ⚠️ 只下载了 28 MB，未完成 |

测试结果（`demos/test_demo.dem`，Mirage，10 回合，8:2）：

- 10 名选手全部解析
- 开枪 1590 发，伤害事件命中 204 发（注意：这是“伤害事件命中率”，不是真实弹道命中率）
- 生成 18 条 findings
- 比分、回合侧、半场切换正确
- `analysis.json` 已生成：`out/test_demo/analysis.json`

---

## 3. 目录结构

```text
C:\csdemo分析\
├─ cslens\
│  ├─ __init__.py
│  └─ core.py              # 解析 + 指标 + findings + 热力图
├─ tools\
│  └─ smoke_test.py        # 跑通脚本
├─ demos\
│  ├─ test_demo.dem        # 57.8 MB，Mirage 路人局
│  └─ pro_vitality_mouz.rar# 未完成下载，可删除或续传
├─ out\
│  └─ test_demo\
│     └─ analysis.json     # 当前输出
└─ HANDOFF.md
```

---

## 4. 已实现能力

### 4.1 基础结构

- 地图、tickrate、回合数、比分
- 队伍识别：按第 1 回合 freeze 时的 T/CT 分边
- 每回合攻防侧、半场/加时换边
- 选手 → 队伍映射
- 回合内时间轴（freeze end 为 0 秒）
- 首杀、下包、人数优势、回合结果

### 4.2 选手指标

- 基础：K/D/A、KAST、ADR、HS%、首杀/首死、补枪、残局、多杀
- 分侧数据：T/CT 的 K/D/ADR
- 枪法：
  - 开枪数、伤害事件命中数、命中率
  - 爆头率
  - 预瞄偏差角（击杀前最后一枪方向 vs 目标方向）
  - 甩枪幅度（连续开枪之间的角度变化）
  - TTK（首次伤害到击杀）
  - 每击杀耗弹
  - 步枪/狙击/手枪分类命中率
- 选位：
  - 与最近队友距离中位数
  - 脱节时间占比（>1200 单位）
  - 离队伍质心距离
  - 区域分布
  - 死亡时孤身比例
- 道具：
  - 烟/闪/火/雷数量
  - 闪光效率（每颗闪闪到几个敌人）
  - 闪队友/闪自己次数
  - 道具伤害、每回合道具伤害
  - 带道具阵亡次数
  - 后期无效道具次数
- 经济：
  - 装备均值
  - 开局金钱均值
  - 死亡时剩余金钱

### 4.3 队伍指标

- 分侧胜率、比分
- 首杀胜率、首杀转化率
- 团队补枪率
- 各购买类型（手枪/ eco / 半起 / 强起 / 全起）的回合数与胜率
- 道具总量、闪光效率、每回合道具数
- CT 3 人以上同区率
- 下包时 CT 平均回防距离
- T 下包时队形平均间距
- 下包后守包失败率
- 5v4 被翻盘次数、4v5 翻盘次数
- 经济：装备均值、强起胜率、eco 胜率

### 4.4 Findings

每条 finding 结构：

```json
{
  "scope": "player:名字 / team:队名",
  "category": "战术|枪法|选位|道具|经济|配合",
  "severity": 1,
  "title": "问题标题",
  "detail": "解释",
  "evidence": [{"round": 3, "text": "第 3 回合"}],
  "advice": "怎么改",
  "drill": "怎么练",
  "pro_ref": "aim|trade|utility|position|opening|flash|economy|..."
}
```

阈值在 `_player_findings()` / `_findings()` 里，集中改这两个函数即可。

---

## 5. 关键实现细节（不要踩回去）

### 5.1 SteamID 精度（最重要）

17 位 SteamID 如果走 `polars.DataFrame.to_pandas()`，遇到 nullable 列会变成 `float64`，最后两位被四舍五入，所有 join 全错。

正确做法：

```python
pd.DataFrame(df.to_dicts())
```

并且用 `_records_df()` 把 steamid 列显式转成 `Int64`：

```python
df[col] = pd.array([None if r.get(col) is None else int(r[col]) for r in records], dtype="Int64")
```

`core.py` 已处理。**不要改回 `to_pandas()`。**

### 5.2 awpy 3.1.1 API

```python
from awpy import Demo
d = Demo(path)
d.load("rounds", "kills", "damages", "shots", "stats", "players",
       "round_economy", "bomb", "grenades", "blinds", "smokes", "fires",
       "item_events")
```

注意：

- 没有 `ticks` dataset；位置用 `d.snapshots(seconds=1)`。
- `d.events["smokegrenade_detonate"]` 等事件用 `userid`（槽位），通过 `slot_to_steamid` 映射到选手。
- `d.bomb` 的 `finish_plant` 行带 `bombsite`（A/B）和坐标，可直接用。
- `shots` 有 yaw/pitch/坐标，可算预瞄角。
- 地图变换：

```python
rx = (x - pos_x) / scale
ry = (pos_y - y) / scale
```

雷达图：`awpy.data.radar_path(map_name)`，当前是 1024×1024。

### 5.3 未完成回合

demo 可能在一回合中间结束，`freeze_end_tick` / `official_end_tick` 为 NaN。`core.py` 已用 start_tick + 15 秒、end_tick 兜底。

### 5.4 槽位映射

`demo.players` 的顺序与事件里的 `userid` 槽位一致（0-9，末尾可能有 DemoRecorder）。当前用列表下标映射，测试 demo 验证通过。职业 demo 如有断线重连，需要再校验。

---

## 6. 下一步（建议顺序）

### 6.1 `cslens/report.py`（优先）

输入：`analysis.json` + `render_heatmaps()` 返回的路径。
输出：单文件 HTML（内嵌 CSS、base64 图片），中文。

建议结构：

1. 头部：地图、比分、队伍、回合数
2. 总览卡片：首杀胜率、补枪率、道具/回合、平均选位间距
3. 队伍对比表
4. 选手卡片（含小热力图）：K/D/A、ADR、KAST、HS%、首杀、补枪、脱节、道具
5. 队伍热力图：A/T、A/CT、B/T、B/CT
6. 回合时间线：购买、首杀、下包、结果、备注
7. 问题清单：按严重度排序，带证据/建议/训练/职业参考
8. 职业学习：角色 → 选手 → POV 搜索链接
9. 方法论与数据来源脚注

热力图调用示例：

```python
paths = analyzer.render_heatmaps(os.path.join(out_dir, "heatmaps"))
```

### 6.2 `cslens/ai.py`

建议做成 OpenAI 兼容：

```json
{
  "ai": {
    "enabled": false,
    "base_url": "https://api.deepseek.com/v1",
    "model": "deepseek-chat",
    "api_key_env": "DEEPSEEK_API_KEY"
  }
}
```

要求：

- 只发送聚合后的 `analysis.json`（别发原始 tick 表，太大）
- Prompt 明确：不得编造数据、必须引用回合号、输出固定章节
- 没有 key 时不要报错，输出一段可复制给 ChatGPT 的 prompt 到 `out/<demo>/ai_prompt.md`
- ChatGPT 网页版没有可调用的 API；要么用 API key，要么手动粘贴 `analysis.json` + prompt

建议输出章节：

1. 一句话结论
2. 团队层面（3 条）
3. 个人层面（每人 2-3 条）
4. 关键回合复盘（3-5 个）
5. 职业对照（角色/选手/可看 POV）
6. 7 天训练计划

### 6.3 `cslens/pro.py`

不要硬编码可能失效的视频链接。建议：

- 角色原型：突破、狙击、辅助、自由人、IGL、补枪位
- 每个角色给 2-3 名代表选手 + HLTV 主页
- POV 用 YouTube 搜索链接（如 `https://www.youtube.com/results?search_query=ZywOo+POV+CS2`）
- 每条 finding 的 `pro_ref` 映射到“该看什么、看的时候注意什么”

### 6.4 `cslens/cli.py`

```powershell
python -m cslens analyze <demo> [--player NAME] [--team NAME] [--out DIR] [--ai] [--config config.json]
```

### 6.5 职业 demo

当前 `demos/pro_vitality_mouz.rar` 只有 28 MB，是不完整下载。两种方案：

1. 续传：带 `Referer: https://www.hltv.org/matches/...`，用 Range 续传；需要 unrar/7z 解压。
2. 换源：找直接提供 `.dem` / `.dem.gz` 的公开源，避免 RAR。

拿到后先跑：

```powershell
python tools/smoke_test.py "demos/xxx.dem" "out/xxx"
```

重点验证：

- 队伍名是否来自 `team_clan_name`
- 30 回合 + 换边是否正确
- 选手槽位是否稳定
- 性能（snapshots 每秒采样，30 回合约 2-3 万行）

---

## 7. 已知问题 / 待校准

1. **命中率语义**：当前是“伤害事件命中 / 开枪数”，不是真实弹道命中。数值会偏低，报告里要写清楚，或改为按武器/距离校准。
2. **预瞄偏差角**：用击杀前最后一枪算，连发/穿墙会污染；建议过滤 >45°、距离过近、非枪械。
3. **区域名**：只有 `A包点/B包点/中路/出生点`，没有 Palace/Jungle/Connector 等报点名。可加 `zones.json` 自定义多边形。
4. **Nuke/Vertigo 下层**：目前只用默认雷达，下层位置会偏。
5. **队伍名**：路人局 `team_clan_name` 为空，回退成“T方(开局)/CT方(开局)”。
6. **阈值**：当前是经验值，需要用职业/高分 demo 校准。
7. **findings 证据**：目前部分证据只写“第 N 回合”，应补具体事件（谁、什么时间、什么位置）。

---

## 8. 运行方法

```powershell
cd C:\csdemo分析
$env:PYTHONIOENCODING='utf-8'
python tools\smoke_test.py
```

或手动：

```python
import json
from cslens.core import DemoAnalyzer

a = DemoAnalyzer(r"C:\csdemo分析\demos\test_demo.dem")
data = a.analyze()
with open(r"C:\csdemo分析\out\test_demo\analysis.json", "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, indent=2, default=str)

paths = a.render_heatmaps(r"C:\csdemo分析\out\test_demo\heatmaps")
```

依赖：

```text
awpy==3.1.1
pandas
polars
numpy
pyarrow
Pillow
requests
curl_cffi   # 仅下载 HLTV demo 用
```

---

## 9. 可直接给 ChatGPT 的接手提示词

```text
你在接手一个 CS2 demo AI 复盘项目，目录 C:\csdemo分析。

已有：
- cslens/core.py：基于 awpy 3.1.1 的解析、指标、findings、热力图
- tools/smoke_test.py：跑通脚本
- demos/test_demo.dem：10 回合 Mirage 测试 demo
- out/test_demo/analysis.json：已生成的输出

请继续完成：
1. cslens/report.py：读取 analysis.json，生成中文单文件 HTML 报告，包含概览、队伍对比、选手卡片、热力图、回合时间线、问题清单、职业学习建议。
2. cslens/ai.py：OpenAI 兼容接口，生成教练报告；无 key 时导出可粘贴给 ChatGPT 的 prompt。
3. cslens/pro.py：角色/职业选手/POV 链接库。
4. cslens/cli.py：python -m cslens analyze <demo> --player ... --team ... --ai。

关键约束：
- 不要用 polars.to_pandas() 直接转 SteamID，必须用 to_dicts()/Int64，否则 17 位 ID 会被四舍五入。
- 不要编造数据；所有结论必须能追溯到 analysis.json 里的回合/指标。
- 先保证 test_demo 跑通，再考虑职业 demo。
- 输出中文，报告要能离线打开。
```

---

## 10. 验收清单

- [ ] `python tools/smoke_test.py` 无报错
- [ ] `analysis.json` 里 10 名选手、比分、回合侧正确
- [ ] HTML 报告能离线打开，中文不乱码
- [ ] 热力图叠加位置正确（Mirage 的 A/B 点位置合理）
- [ ] 每条 finding 有证据、建议、训练、职业参考
- [ ] 无 AI key 时也能出报告，并生成 prompt
- [ ] 职业 demo 跑通 30 回合 + 换边
- [ ] README 写清楚“如何导出自己的 demo”
