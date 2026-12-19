# RoundMind 历史导览

这份导览按 `main` 的 `77ab32c` 整理。从一次阵亡出发，可以一路查到录像证据、计算方法和旧版的验收范围。下文的数据来自当时的文件和记录。安装、启动和新增功能请看[当前首页](../README.md)。

## 从一场比赛开始

第一次做复盘，可以先挑一条首死，试着回答「队友当时能赶上补枪吗？」

1. 在比赛中心选一场录像，按玩家、阵营和回合筛选，点首死进入时间轴。记下比赛、回合和原始 tick。tick 是录像里的时间刻度，页面的回合计时可能从冻结结束算起。
2. 在 2D 看最近的存活队友、两人高差和之后的回击记录。队友的直线距离很近，也可能隔着墙或隔了一层楼。
3. 切到同一 tick 的跟随镜头，核对朝向、静态遮挡、烟雾和受闪。先看当时能获得什么信息，再看随后几秒发生了什么。
4. 写下一条可检验的建议，例如「下一次进点前先和队友确认闪光时机」。同时记下一种其他可能，例如队友当时在守另一条入口。下一场找相似局面再比较。

想试导入，可从 [P02 的 demos 目录](../RoundMind_V4.2_整理/P02%20Demo解析与统一数据底座/demos)找到 Mirage 样本 `test_demo.dem`。这是该提交中唯一的原始 `.dem` 路径。旧说明中出现的根目录 `demos/`、本机比赛库和已打包程序，需要另行准备。

## 十二个子项目分别留下了什么

[V4.2 归档说明](../RoundMind_V4.2_整理/归档说明.md)按用途保存过同一文件的多个副本。表中编号通往这些历史快照。开发时从 [roundmind-collector](../roundmind-collector/README.md) 和 [RoundMind-Inferno](../RoundMind-Inferno/README.md) 找实际运行的代码。下表把快照与同一基线里的后续交付记录放在一起读。

| 快照 | 当时可以查到的内容 | 读结果时要留意 |
|---|---|---|
| [P01 前端与交互](../RoundMind_V4.2_整理/P01%20前端与交互设计/P01交付.md) | 拖入录像，按地图、文件名或选手找比赛，展开统计，再跳回事件。桌面 WebView 和本地 API 共用分析页面。 | 上传进度按已传输字节计。解析阶段单独显示等待。早期导航中的 AI 仍在规划。 |
| [P02 Demo 解析](../RoundMind_V4.2_整理/P02%20Demo解析与统一数据底座) | 逐份导入，按 SHA-256 去重。单份失败可继续处理后面的文件。覆盖报告列出解析器版本、事件字段和可回放回合。 | 同一视频的多个缓存版本只算一场。旧缓存缺字段时要查覆盖报告，必要时从原片重新解析。 |
| [P03 枪法](../RoundMind_V4.2_整理/P03%20枪法分析实验室) | 按武器、阵营、回合查看开枪、伤害、命中部位和交火先后。按首次伤害时双方三维坐标估算交火距离，分界为 500 和 1000 游戏单位。 | 缺坐标单列。首次伤害的位置和双方第一次互相看见的位置可能有差距。 |
| [P04 个人与角色](../RoundMind_V4.2_整理/P04%20个人深度分析与角色画像) | 查阵亡前三秒的开枪和移动、队友距离、视角夹角，以及只剩一人对多名敌人时的血量、武器和结局。 | 残局起点取首次满足条件的采样。一次孤立阵亡不足以推断长期分工。 |
| [P05 团队协同](../RoundMind_V4.2_整理/P05%20五人团队与战术协同分析) | 看开局阵型、首杀转化、补枪、分队轨迹和 C4 事件。五人跨度取十对队友中最大的三维直线距离。 | 换边后同一支队伍的 T／CT 身份会变。先查阵型覆盖人数，跨层或断档的轨迹分段读。 |
| [P06 道具](../RoundMind_V4.2_整理/P06%20道具实验室与默认道具库) | 烟、闪、火、雷、诱饵有投掷事件、关联质量和可用轨迹。可看双闪、烟火与双雷的时间关系，为 Inferno 的实际投掷添加 A/B 标签并跨场检索。 | 投掷次数和有坐标的轨迹数可能不同。验收标签只验证保存和跳转，教学瞄点与战术用途还需人工核对。 |
| [P07 三维复盘](../RoundMind_V4.2_整理/P07%203D%20Demo查看器) | 2D、3D、跟随和玩家视角共用回放时间轴。可前后移动一个 tick 检查关键事件。 | 调整一个 tick 未必产生新的位置采样。还原视角依赖地图版本、模型和录像字段。 |
| [P08 职业来源与 POV](../RoundMind_V4.2_整理/P08%20职业比赛数据与%20POV%20研究) | 职业目录记录来源、日期与赛前排名，登记时校验授权证据与文件摘要。POV 指选手第一人称视角。 | 有回放缓存不代表已经取得职业样本使用许可。选手视角和独立原始录屏的精确对齐仍需验证。 |
| [P09 职业对标](../RoundMind_V4.2_整理/P09%20职业对标与战术决策树) | 从敌方枪械击杀找位置、武器与回合条件接近的职业片段，查看匹配理由、权重和缺失信息。 | 结果取决于已登记的样本。完整五人战术卡、带反例的决策树仍待整理。 |
| [P10 教练与训练](../RoundMind_V4.2_整理/P10%20AI教练与训练闭环) | 早期训练建议优先选首死，每位玩家最多五条阵亡片段，分列事实、建议和未知项，支持训练笔记。 | 这些卡片由规则选取。模型问答、持续训练后的效果复验仍在计划中。 |
| [P11 服务器与数据中心](../RoundMind_V4.2_整理/P11%20云服务器与职业数据中心) | 保留下载队列、远程解析客户端、后台任务和服务部署配置。任务租约到期且重试耗尽后可记录失败原因。 | 本地队列测试与历史回传记录各有范围。线上整库恢复和增量同步仍需单独验收。 |
| [P12 集成与质量保障](../RoundMind_V4.2_整理/P12%20全地图适配与集成质量保障) | 保存打包规范、测试、诊断记录和回放样本。地图能力接口区分实际加载的资源与真实 Demo 验证覆盖。 | 全地图仍需逐图验证补丁、坐标、地标、多层雷达和性能。 |

原始交付清单见 [P02–P05](../roundmind-collector/P02-P05.md) 与 [P06–P12](../roundmind-collector/P06-P12.md)。前者列出计算口径与接口，后者记录了哪些操作在真实比赛上试过。

## 数据从哪里来

- **原片、统计与回放分开存。** [解析代码](../roundmind-collector/collector/demo.py)将录像整理为回合与事件，[回放代码](../roundmind-collector/collector/replay.py)处理位置采样。历史 Windows 验收采用分析模型 v4 和回放缓存 v1。v4 增补炸弹拾取、掉落、安装、拆除、爆炸及经济数据。两类版本号各自演进。
- **查旧格式时先按摘要去重。** [P02 分析缓存](../RoundMind_V4.2_整理/P02%20Demo解析与统一数据底座/analysis)保留 5 份 v1 至 v3 的压缩 JSON 和 3 份 v1 回放 ZIP，对应 3 个不同摘要。[P08](../RoundMind_V4.2_整理/P08%20职业比赛数据与%20POV%20研究/analysis)也收录了这些文件。同名副本不能增加样本量。
- **先查缺失，再算比例。** `GET /api/analysis/{id}/quality` 可查字段和回合覆盖。`/timeline?tick_from=…&tick_to=…` 在同一比赛下按原始 tick 闭区间查事件。比如一条投掷记录缺少轨迹，仍能计入投掷次数，无法用于判断落点。
- **找计算依据。** [枪法](../roundmind-collector/collector/aim.py)、[交火](../roundmind-collector/collector/combat.py)、[站位](../roundmind-collector/collector/position.py)、[团队](../roundmind-collector/collector/coordination.py)、[投掷](../roundmind-collector/collector/utility.py)和[道具效果](../roundmind-collector/collector/effects.py)各有独立代码。接口由 [analysis_web.py](../roundmind-collector/collector/analysis_web.py) 组织，页面在 [analysis.html](../roundmind-collector/collector/analysis.html)。

## 三维查看器和地图资源

桌面分析内的 [replay3d.mjs](../roundmind-collector/collector/replay3d.mjs) 接收选中的回合和时间。旧 P07 归档中，版本 `2000939` 的[几何目录](../RoundMind_V4.2_整理/P07%203D%20Demo查看器/geometry-assets/2000939/geometry)有 24 个网格文件，[雷达目录](../RoundMind_V4.2_整理/P07%203D%20Demo查看器/map-assets/2000939/radars)有 20 张图，包含下层图和地图变体。文件数无法直接换算成验收地图数。

独立的 [Inferno 查看器](../RoundMind-Inferno/README.md) 可从 [Open-Inferno.cmd](../RoundMind-Inferno/Open-Inferno.cmd) 启动本地服务，浏览样例、跟随选手或自由观察。[Inferno.html](../RoundMind-Inferno/Inferno.html) 保留离线浏览入口。导入原始 Demo 需要本地解析服务和相应依赖。

[独立资源目录](../RoundMind-Inferno/assets)中有 Inferno、Mirage、Dust2、Nuke 四份碰撞网格，另有样例回放、Inferno 雷达图和出生点。官方地图贴图包 `Inferno.rmin` 未随该提交提供。源码保留了[地图打包](../RoundMind-Inferno/pack-map.py)、[武器打包](../RoundMind-Inferno/pack-weapons.py)和[第一人称模型导出](../RoundMind-Inferno/export-viewmodels.py)工具，重建还需要对应的外部资源。

[受闪与烟雾分析](../roundmind-collector/pov.py)和[视角效果](../RoundMind-Inferno/pov-effects.mjs)可以用来核查受闪时段和烟雾对视野的影响。某些录像缺少 `player_blind` 事件，需参考逐帧 `flash_duration`。烟雾遮挡依赖几何与采样估计，消散期、细栏杆、开镜视野和爆炸扰动都会影响判断。把「记录到闪光爆开」「本人有受闪记录」「当时没看清」分开写，三者需要的证据不同。

## 职业对比与先答后看

桌面端的[职业索引](../roundmind-collector/collector/professional.py)从一次击杀出发。另一条路径由 [awareness.py](../roundmind-collector/awareness.py) 和 [HTML 模板](../roundmind-collector/awareness_template.html) 生成离线对比与训练报告，出发点是选手准备做决定的瞬间。

1. 用 `--mine` 指定自己的比赛，另给有权使用的参照录像。可以用 `--player` 限定选手。触发点有首位队友阵亡、下包和己方只剩一人。
2. 先限定同地图、同阵营、同触发条件，再比较区域、人数、时间、血量与队友分布。每个时刻最多列出三个参照。相似度不足时保留空结果。
3. 训练时先读本人和己方雷达当时能提供的信息，作答后再看两边随后六秒的移动、队友受闪与烟雾估计。复盘时记下影响选择的差异，例如己方少一人或剩余时间更短。
4. 回到同一 tick 检查判断。职业选手在一场比赛中的选择只提供一个实例，录像通常无法确认队内语音和真实意图。

## 怎样读历史验收记录

| 原始记录 | 当时验证的内容 | 复现需要注意 |
|---|---|---|
| [Windows 验收基线](../roundmind-collector/BASELINE.md) | 2026 年 11 月 15 日记录了 Mirage 9 回合、Inferno 23 回合，各 10 人且各回合有回放。另测过缓存复用、中断保留和单场恢复。 | 有解析器、资源版本和程序摘要可核对。该提交没有 Windows EXE，也没有原始 Inferno 录像。 |
| [Inferno 点位库](../roundmind-collector/P06-P12.md) | 两场比赛的手工标签分别跳回第 1 回合 tick 2015 和 2598，并加载原投掷者与轨迹。 | 两个 tick 分属不同比赛。复现要保留比赛标识、原缓存和相应标注。 |
| [科隆决赛回归](../roundmind-collector/COLOGNE-2026.md) | Mirage、Anubis、Inferno 各解析出 21 个完成回合。修正了部分 SourceTV 录像提前递增回合计数的问题，改用事件时间配对。 | 原片需另备。这批比赛用于回归测试，未由该次验收登记到职业对标目录。 |

开发者可对照 [Python 与界面测试](../roundmind-collector/tests)、[科隆专项测试](../roundmind-collector/tests/test_cologne_final.py)和[视角效果测试](../RoundMind-Inferno/tests/pov-effects.test.mjs)。不同阶段的测试有重叠，历史通过数不能相加。复测时单列当前版本、所用样本、跳过项和原因。

## 仓库里还有什么

- [CS Lens 原型](../reference/cs-lens/README.md)保存早期个人诊断、职业加权中位数、报告生成器和测试。[职业样本笔记](../reference/cs-lens/PRO_SAMPLES.md)和[开源调研](../reference/cs-lens/GITHUB_RESEARCH.md)保留选型背景。早期排名权重是项目自行选取的参数。
- [采集与解析服务](../roundmind-collector/README.md)保留 FastAPI、SQLite 队列、授权清单导入及 [Windows 客户端](../roundmind-collector/client)。[服务器脚本](../Send-RoundMind-Server.cmd)会把录像交给配置的远端。只做本地分析时可直接使用本地入口，无需发送录像。
- [外接 AI](../外接AI/README-客户端.md)是独立客户端，另有[接入指南](../外接AI/README-接入指南.md)。本地复盘和规则训练可以独立使用。外接服务的密钥与比赛录像应留在各自获准使用的环境中。
- [宣传片](../promo/RoundMind-promo.mp4)、[封面](../promo/poster.jpg)和[配乐脚本](../promo/music.py)记录了当时的展示方式。仓库根目录的 [启动脚本](../Open-RoundMind.cmd) 与 [打包配置](../roundmind-collector/RoundMind.spec) 可供核对旧发行流程。历史文件布局还可对照 [V4.2 保存的首页](../RoundMind_V4.2_整理/README-root.md)。
