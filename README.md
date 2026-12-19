# RoundMind · CS2 录像复盘

队友在拐角倒下时，你离他只有几步。你当时看得到对手吗？把录像停在开枪前，用雷达看距离，用跟随镜头看路线，再切到第一视角查墙角和烟雾。

公开分享分支 `opt/share`，集成分支 `opt/integrated`。当前桌面端和浏览器共用一套本地分析页面。

[运行与开发](roundmind-collector/README.md) · [选手分析](roundmind-collector/COACH.md) · [九图战术手册](roundmind-collector/TACTICS.md) · [历史项目导览](docs/archive.md)

## 从比赛库直接看回放

1. 在「比赛库」选择或拖入一份或多份 CS2 原始 `.dem`，每份最多 1 GiB。解析在本机进行，相同内容可复用缓存。
2. **看最近一场**，点首页「看回放」。程序进入第一个可回放的回合，能找到首个击杀及击杀者时，会选中该选手并定位到交火前约 0.4 秒。有地图网格时自动进入 3D 跟随。
3. **查指定比赛**，在「我的比赛」搜索地图、选手或文件，按地图和录入日期筛选。点「打开复盘」先看数据，再从「选手」进入位置诊断。点带回合和 tick 的证据，可跳到对应时刻。tick 是录像的时间刻度。
4. 在「回放」选择回合、选手和画面。拖动进度条，或用 0.5×、1×、2× 回看。没有回放采样时先查比赛数据和事件。

## 同一时刻，四种看法

| 画面 | 建议操作 |
| --- | --- |
| 2D 雷达 | 暂停在首死前，看双方分布、队友间距和可能的补枪路线。 |
| 3D 自由 | 拖动旋转、滚轮缩放。打开「画面设置」调整水平剖切高度，移开挡住视线的上层结构。迷路时点「重置镜头」。 |
| 3D 跟随 | 选中一名选手，打开「画面设置 → 跟随距离」。近档「肩后」看出角，中档「中景」看走位，远档「远景」看队形。相机会随遮挡调整，缺采样或阵亡时留意提示。 |
| 第一视角（POV） | 按选手位置、眼高与视角重建朝向。此模式关闭水平剖切。缺少必要采样时无法提供有效视角。 |

「画面设置」还可开启「镜面 3D」，对照原轨迹和几何镜像。倒放沿已有采样返回，无法模拟换位后对手的反应。

## 从数据追到地图

- **选手**按 T、CT 分开看首战、补枪、残局、每回合平均伤害和有效闪光。打开具体阵亡证据，再看最近队友何时获得回击机会。
- **战术 → 战术库**可独立浏览 Mirage、Inferno、Dust2、Nuke、Ancient、Anubis、Cache、Overpass 和 Train。九图共收录 242 个点位和 113 条常规道具，可按类别查默认控图、爆弹、夹击、假打、防守与回防。
- **战术 → 本场回合**需要先打开比赛。对照路线、道具波次、下包事件和防守站位，检查推断与替代解释。地图池沿用手册记录的赛季快照。
- **更多**可进入个人与团队、枪法与对枪、道具分析、Inferno 点位库和职业比赛目录。职业相似场景依赖已登记的授权样本。外部 AI 助手需单独配置，提问内容会发往所选服务。

## 在 Windows 上运行

已有便携包时，完整解压到可写目录，保留相邻的 `_internal` 和 `portable.flag`，运行 `RoundMind.exe`。分享前排除 `local-data` 中的缓存、日志和浏览器配置。

源码运行建议使用 Python 3.13、Git LFS 和 WebView2。在仓库根目录打开 PowerShell。

```powershell
git lfs pull
Set-Location roundmind-collector
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-desktop.txt
.\.venv\Scripts\python.exe prepare_assets.py
.\.venv\Scripts\python.exe -m collector.desktop
```

之后可在仓库根目录运行 `Open-RoundMind.cmd --dev`。资源准备脚本从 P07、P02 归档补齐地图与验证清单，保留已有文件。

## 验证范围与局限

[开发说明](roundmind-collector/README.md)列出 Python、Node.js 与浏览器检查步骤。测试覆盖解析和缓存、角色与战术规则、人物动作、跟随避障与切换、证据跳转及镜面对照。需要额外录像的用例可能跳过。可在「更多 → 地图资源」分别查看网格、雷达和真实录像验证情况。

击杀和伤害来自录像。视线、姿态、烟区和距离依赖地图补丁与位置采样。3D 重建不保证与游戏画面一致，POV 也无法代替原始录屏。战术标签只提供可核对的解释，无法还原队内沟通。旧缓存缺开枪、库存或经济字段时，可重新导入原始录像。

## 仓库沿革

[P01–P05](roundmind-collector/P02-P05.md)阶段打通了导入、事件时间轴、枪法、个人与团队分析。[P06–P12](roundmind-collector/P06-P12.md)继续覆盖道具、三维查看器、职业索引与对照、训练、远程解析和集成检查。当前入口在 [roundmind-collector](roundmind-collector/README.md)。独立的 [Inferno 查看器](RoundMind-Inferno/README.md)和 [V4.2 历史归档](docs/archive.md)保留以往实现与验收记录。

## 画面与许可

首页背景是 Blender Cycles 静态渲染。回放使用自研 Three.js 场景，在地图碰撞网格上生成材质，配合原创人物和姿态动画。贴图来自 Poly Haven，按 CC0 提供。

[rough_plaster_brick_02](https://polyhaven.com/a/rough_plaster_brick_02) · [cobblestone_floor_05](https://polyhaven.com/a/cobblestone_floor_05) · [clay_roof_tiles_02](https://polyhaven.com/a/clay_roof_tiles_02) · [old_stone_wall](https://polyhaven.com/a/old_stone_wall) · [yellow_plaster_02](https://polyhaven.com/a/yellow_plaster_02)

标题字体 [Instrument Sans](https://github.com/Instrument/instrument-sans) 使用 [SIL Open Font License 1.1](roundmind-collector/collector/assets/OFL.txt)。再分发字体时请保留许可文件。其他组件与地图资料各自适用原有许可。
