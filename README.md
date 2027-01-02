# RoundMind

**RoundMind Studio · 回到枪响之前**　[启动与构建](docs/STUDIO.md) · [信息与枪法如何衔接意识](docs/STUDIO-GAMESENSE.md) · [本机观测接口](docs/STUDIO-API.md)

[![这一枪之前，发生了什么？](promo/studio-v4/cover.jpg)](promo/studio-v4/RoundMind.mp4)

[观看 48 秒宣传片](promo/studio-v4/RoundMind.mp4) · [简体中文字幕](promo/studio-v4/RoundMind.zh-Hans.srt) · [画面与实战样本](promo/studio-v4/README.md)

从 Mirage 首页的四个真实片段开始，比较同一颗闪的三份受闪记录、逐枪回看 13 次开火、检视动作骨架，或隐藏对手后重建选手当时的线索。首页片头与宣传片均采用 Valve 官方 CS2 实机镜头独立剪辑，交互沙盘由 Demo 数据驱动。Windows 目录版完整解压后启动 `RoundMind.exe`。

打开 CS2 的 `.dem` 录像后，程序自动汇总全场。点回合、选手或事件即可定位到三维沙盘。信息页核对选手当时可用的记录及几何估算，枪法页查看实际交火和站位条件。可导出独立 HTML 分析报告和单一时刻的 JSON 证据。下文保留原项目入口说明。

**原版说明**　离线单文件「对比与训练」由 `awareness.py` 和 `roundmind-collector/awareness_template.html` 生成。旧查看器在 2026-12-27 移除，本机分支使用独立的 Studio 页面。

## 生成报告

```powershell
python -m pip install -r roundmind-collector/requirements-analysis.txt
python -u roundmind-collector/awareness.py demos/9z-vs-parivision-m2-inferno.dem -o RoundMind-Tactics.html
```

把自己的录像和职业参照并排放：

```powershell
python -u roundmind-collector/awareness.py --mine 我的比赛.dem 职业1.dem 职业2.dem -o RoundMind-Compare.html
```

- `--mine` 后面是你自己的录像（可多份）；其余录像当职业参照；`--player 名字` 只保留你自己的那名选手。
- `--no-pov` 跳过视角影响（受闪记录与烟雾遮挡估算）。
- 需要 Python 3.12 或更新、`demoparser2==0.42.1`。烟雾遮挡另需 Node 22 或更新，没有 Node 时该项显示为无法核实。
- 精选题按录像的 SHA-256 精确匹配，只有交接时核对过的那几份文件会带人工批注。录像本身不入库。

## 报告里有什么

- **对比**：同地图、同阵营、同触发条件的时刻并排；两侧之后 6 秒逐秒路线、移动量、受闪与烟雾遮挡。按地图/阵营/触发条件汇总「我的画像」，每组标样本数。**不评对错**——只描述这几份录像，不代表职业普遍做法。
- **训练**：每个视角先只显示本人、己方位置与公开播报，先选；作答后才看队友走势、受闪区间、烟雾遮挡和其他可能解释。
- **战术库**：14 条战术与阵型的可核对案例，区分 Demo 记录 / 3D 近似 / 战术推断，并为「假打转点」这类无法确认的条目保留「无法判定」。
- 单文件离线 HTML，可手机打开；数据都在本地。

## 视角影响与训练

- **受闪记录**：本人前后 3 秒，以及己方每名队员在暂停那一刻的受闪区间。重叠取最大不相加，区间左闭右开，同 tick 的事件标明排不出先后。
- **烟雾遮挡**：用碰撞网格和烟雾模型，对每名选手的视锥做 135 条视线采样。区分五层：烟存在、烟在视野方向、烟在场景表面之前（不是墙后烟）、画面受影响、以及不下结论的那一层。
- **缺数据就说缺**：没有碰撞网格的地图写「无法核实场景遮挡」，没有受闪来源写「无可用记录」，不悄悄填 0。
- **信息边界**：题面由 `prompt_card` 和 `pov.prompt_map` 生成，只读本人与己方在暂停及之前的信息；队友的私人受闪状态、烟雾结束时刻、后续路线、对手坐标都在另一个结构里，揭晓后才写进页面。测试会改掉对手轨迹和未来帧，断言题面逐字不变。

## 怎么验证

```powershell
node --test RoundMind-Inferno/tests/pov-effects.test.mjs
python -m pytest roundmind-collector/tests/test_pov.py
```

第一条跑 16 项引擎测试（眼前烟、墙后烟、视野外、临近消散、受闪边界）；第二条跑信息边界和受闪口径（设置 `ROUNDMIND_INFERNO_DEM` 指向真实 Inferno 录像可再用真实数据复核）。

## 证据分三层

| 层 | 例子 | 可信到什么程度 |
| --- | --- | --- |
| Demo 记录 | 位置、朝向、阵亡、下包、受闪时长、烟雾起止 | 录像里写着，可回到 tick 核对 |
| 3D 近似 | 烟是否在画面里、中心视线透射率、受影响的采样方向占比 | 用碰撞网格和烟雾模型估的，不是逐像素还原 |
| 战术推断 | 夹 B、回收转点、他可能在等队友 | 一种可能的解释，总会配一个替代解释 |

## 已知的边界

- **受闪事件不是每份录像都有**：B8 × Vitality 的 Mirage 没有 `player_blind` 事件，是录制差异；此时改读逐帧 `flash_duration`，报告标明来源。
- **烟雾遮挡和雷达底图支持 Inferno、Mirage、Dust2、Nuke**。碰撞网格在 `RoundMind-Inferno/assets/de_*.mesh`；其他地图没有网格，显示无法核实。
- **消散期偏保守**：离线估算用平均噪声代替动态噪声；没计入 HE 炸洞、子弹穿烟、开镜视场；栏杆和薄物件可能与渲染画面不同。
- RED Canids × 9z（Nuke）与 MOUZ NXT × Ursa（Mirage）两份录像未取得，未整体复核。
- 2026-12-27 删除其他前端后，`RoundMind-Inferno` 只保留 POV 烟雾/受闪引擎（`pov-cli.mjs`、`pov-effects.mjs`、`collision.mjs`、`smoke.mjs`、`three` 与四张碰撞网格）；3D 查看器、演示页面、地图贴图包及相关构建均已移除。

## 其他

- [roundmind-collector/README.md](roundmind-collector/README.md)：接口、指标口径、测试说明（部分旧页面的链接可能在清理后失效）。
- `roundmind-collector/tests/fixture_deck.py`：生成无数据演示页的夹具，用法见文件头。
- `reference/cs-lens`：旧原型、原报告样本、开源调研与 HLTV 取样记录。
