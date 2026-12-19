# RoundMind Data Collector V0.1

**师生合作，充满智慧与爱的作品**　作品署名　启豪　｜　定理作者　Yunchao Ma

首次运行请按[仓库首页](../README.md)安装依赖，在这里执行 `python prepare_assets.py`，再从根目录运行 `Open-RoundMind.cmd --dev`。请在多份旧可执行文件并存时显式使用这个参数。新功能的入口见[位置与短板](COACH.md)、[战术资料](TACTICS.md)和[旧模块导览](../docs/archive.md)。

### 构建与验收

在此目录激活装好 `requirements-desktop.txt` 的虚拟环境。PowerShell 中运行以下命令生成便携目录。WebView2 需要可用。原生窗口检查会创建一个隐藏窗口，实际读取主页脚本并解析样本。测试输出放在发行目录之外，避免把录像数据分发出去。

```powershell
$env:ROUNDMIND_ONEDIR = "1"
python -m PyInstaller --noconfirm RoundMind.spec
New-Item -ItemType File -Path dist/RoundMind/portable.flag -Force
$sample = (Get-Item "../RoundMind_V4.2_整理/P02 */demos/test_demo.dem").FullName
.\dist\RoundMind\RoundMind.exe --smoke-demo "$sample" --smoke-output "$PWD\tests\out\verify.json" --smoke-webview
```

## P01 · 桌面比赛中心

双击工作区根目录的 `Open-RoundMind.cmd` 可启动 Windows 应用。开发环境也可在本目录运行 `python -m collector.desktop`。桌面端使用本地 WebView 和回环 API，导入及浏览本机缓存无需外网。首次导入可选择工作区的 `RoundMind_V4.2_整理/P02 Demo解析与统一数据底座/demos/test_demo.dem`（Mirage）。

首页支持拖放和选取 Demo，上传阶段显示实际字节进度，解析阶段显示等待状态。比赛中心按文件名、地图或选手搜索，按地图和缓存日期筛选。比分为可确认的队伍 A/B 在有效回合中的获胜数。旧缓存没有导入文件名时用地图名展示。枪法报告保留选手、武器、阵营和回合筛选，回合事件分批显示，可从有采样的事件跳到复盘 tick。

P01 接口映射：`GET /api/matches` 返回 `matches` 和损坏缓存数 `unreadable`，同一内容哈希仅列一次。比赛详情沿用 `GET /api/analysis/{id}/overview`，枪法沿用 `/stats`、`/aim`，事件和回放沿用 `/timeline` 与 `/replay/{round_number}`。导入 `POST /api/analysis` 仍接收原始文件流，可选的 `X-RoundMind-Filename` 携带 URL 编码的文件名。文件名作为本机元数据保存，Demo 缓存模型版本沿用现有版本。

## 验收入口

双击工作区根目录的 `Open-RoundMind.cmd`，默认打开已缓存的一场真实 Inferno 录像（23 回合、10 名玩家）。页面也支持导入自己的 `.dem`。点「查看回合时间轴」，或点玩家的首杀、首死和武器击杀数字，可定位到匹配的回合与事件。回合时间轴沿用枪法筛选，展开事件可核对 tick、坐标、命中部位和伤害。时间轴目前以冻结结束为零点显示 tick。

`GET /api/analysis/{id}/timeline` 返回分回合排序的事件。支持与统计相同的筛选，以及 `focus=all|kills|opening_kills|opening_deaths|utility`。首杀和首死沿用原始回合的首杀事件，武器击杀沿用统计表的敌方击杀定义。旧缓存仍可用于原有分析，重新导入原 Demo 即可升级道具数据。

## 第一阶段 · 本地 Demo 分析

原版 ZIP 已提供 FastAPI、SQLite 下载队列、授权清单导入和 Windows 下载器。清单示例的 URL 是占位符。原版没有分析页面、Demo 解析或模拟比赛结果。现在可以在同一份源码中独立启动本地分析入口，原下载 API 和 worker 的启动方式沿用下文。

```powershell
python -m pip install -r requirements-analysis.txt
python -m uvicorn collector.analysis_web:app --host 127.0.0.1 --port 8766
```

打开 `http://127.0.0.1:8766`，选择 `.dem`。分析入口用于本机运行。它验证 CS2 文件头，按流接收最多 1 GiB，以内容 SHA-256 和模型版本为键压缩缓存解析结果，临时上传在请求结束后清除。可用 `ROUNDMIND_CACHE` 修改默认缓存目录 `data/analysis/`。

解析复用 [demoparser2](https://github.com/LaihoE/demoparser)。`GET /api/analysis/{id}/events` 提供地图、原始头、SteamID 字符串、阵营随回合变化的玩家名单、回合边界、击杀、伤害、开枪、道具事件与轨迹。事件含回合号、tick、参与者及可用的坐标。此格式给回合时间轴、回放及职业数据导入留有接口。

| 指标 | 口径 |
|---|---|
| 参赛回合 | 有冻结结束与胜方的回合，从冻结结束到回合结束（含边界）。玩家出现在冻结结束快照或有效事件即记参赛，排除热身和没有冻结结束的尾局。 |
| K / D / K/D | 敌方击杀 / 全部阵亡（含环境、自杀、队杀）/ 两者相除。死亡为 0 时比值为空。无法识别身份的机器人保留事件但不列为独立玩家。 |
| ADR | 对敌生命伤害除以筛选后的参赛回合。含道具，排除护甲伤害。致死时如果已知受害者此前血量，将伤害限制在该血量内。原始报告值在 `reported_hp`。 |
| 爆头率 | 爆头敌方击杀 / 敌方击杀 × 100%。零击杀显示为空。 |
| 首杀 / 首死 | 整回合首个敌方击杀的击杀者 / 受害者。武器筛选不会重选首杀。 |
| 武器 / 命中部位 | 按事件武器统计敌方击杀、对敌 HP 伤害和枪械开火次数。命中部位统计对敌伤害事件次数，非弹丸次数。武器筛选时阵亡按致死武器，ADR 分母仍是参赛回合。 |
| 开枪平均速度 | 取可用枪械开火事件的 `sqrt(vx² + vy²)` 后求均值（单位/秒），显示有效样本数。 |

精确单发命中率需要验证弹丸与伤害事件关联，当前页面只展示开火次数。位置保留为游戏世界坐标，未绑定任何特定地图的雷达图。当前验证 Inferno 和 Mirage，其他地图还需实际录像测试。

本机可用 `$env:ROUNDMIND_TEST_INFERNO='你的Inferno录像路径.dem'` 运行可选 Inferno 测试，然后执行 `python -m pytest -q`。仓库原有队列测试也在同一命令下运行。

## 道具实验室 V1

- 投掷按道具类 `weapon_fire` 计数。爆开 / 生效按烟雾、闪光、HE、燃烧区和诱饵的实际事件计数，两者独立统计。火瓶和燃烧弹归为同一类。
- 受闪按 `player_blind` 事件计数，以阵营及 SteamID 区分敌方、队友和自己。敌闪时长合计只加有时长记录的敌闪事件，重叠时长未去重。道具伤害复用对局 HP 伤害，按该伤害事件中的武器归类。
- 统计窗口与枪法一致，从冻结结束到回合结束。烟雾、燃烧区及诱饵只有在同一回合配对到生效和结束事件时才显示持续 tick。
- 轨迹保存解析器实际返回的 `[tick, x, y, z]` 采样。按回合、道具类型、实体编号、投掷者和连续 tick 分段。实体、投掷者和时段均匹配时关联生效事件。投掷时刻没有实体编号时，仅保留同人同回合、同类型、相差 0–16 tick 的唯一双向匹配，页面标记为推断。燃烧区实体独立记录。
- `GET /api/analysis/{id}/utility` 按 `player`、`side`、`round_number` 和 `utility_type` 汇总。道具时间轴用 `focus=utility`，支持相同的道具分类。单条轨迹由 `GET /api/analysis/{id}/utility/trajectories/{projectile_id}` 返回。
- 投掷、效果与轨迹分开记录。现版支持无底图的世界坐标俯视，遮挡、控图价值、配合效果和职业对标留待地图和队友行动数据接入后验证。

轨迹使用 demoparser2 的 [Python 接口](https://github.com/LaihoE/demoparser/blob/main/documentation/python/README.md)，事件分类参考 [Awpy 的开源实现](https://github.com/pnxenopoulos/awpy/blob/main/awpy/parsers/grenades.py)。

## 2D 回合复盘

- 从冻结结束到回合结束每 8 tick 请求一次玩家快照，并额外请求击杀、伤害与道具事件所在的 tick。以 CS2 的 64 tick/s 播放，显示原始 tick 和实际采样 tick。缺帧时只展示距目标不足 8 tick 的最近历史快照。
- `GET /api/analysis/{id}/replay/{round_number}` 返回单回合的快照和可定位事件。快照保留 SteamID 字符串、阵营、存活、坐标、朝向、血量及有记录的持枪。复盘缓存按回合独立压缩，打开枪法和道具统计时无需读取玩家轨迹。已有缓存的比赛可重新导入同一 Demo，补生成位置采样。
- 默认读取本机 `.awpy` 已安装的地图资源。也可把 `ROUNDMIND_MAPS` 指向包含 `map_data.json` 与 `radars/` 的目录。雷达按地图坐标原点和比例对齐，有楼层元数据时可切换楼层。缺少雷达时仍可用世界坐标俯视。底图显示资源版本，精确重建旧版地图需使用对应版本的资产。
- 击杀和伤害事件默认以受击者为参照，使用事件记录的坐标。可以手动改为关注其他玩家。最近队友按可观测存活位置与参照位置的三维直线距离排序，另列高差。墙体遮挡、视野和能否支援需要其他证据。
- 交火证据显示阵亡后 5 秒内且同回合里，原击杀者是否被阵亡者的队友击杀。只匹配双方 SteamID 与阵营可确认且 tick 晚于阵亡的敌方击杀。受闪证据比较交火 tick 与录像报告的受闪时长，显示估算的时间重叠。

底图使用本机 [Awpy 数据资源](https://github.com/pnxenopoulos/awpy-data)。播放时钟采用 [Valve 说明的 CS2 tick 频率](https://help.steampowered.com/en/faqs/view/5E6F-5B36-5485-F6B9)。

## 个人与队伍分析

每条交火证据的「复盘与训练」按首杀、队友回击、残局和闪光跟进提供复看提示。可通过同一行的交火、回击和受闪按钮定位原始事件。保存笔记和自记训练状态后，展开比赛标题下的「本场训练清单」即可回到对应的击杀。已练习、待比赛验证的片段排在最前。记录保存在分析缓存目录旁的 `review-notes.sqlite3`，重启后仍可读取。训练进度由玩家记录，程序尚未自动评价训练效果。

- `GET /api/analysis/{id}/combat` 提供按队伍 A/B、SteamID、阵营和回合筛选的汇总及原始击杀证据。队伍 A/B 以首个完整 5 对 5 回合的 T/CT 阵容为锚点。换边后仍按原阵容识别，每边至少需要三名原阵容玩家且没有对方锚点成员。冲突或证据不足的回合保留个人统计。
- KAST 采用游戏记录的敌方击杀、同队助攻、回合结束存活快照，以及五秒内同回合的回击。每个参赛回合满足任一项即计一次。未发现贡献时，只有助攻数据和回合末存活状态均已知才计为已确认无贡献。覆盖不全时显示已确认回合数。补枪时间窗参考 [Awpy 的计算实现](https://github.com/pnxenopoulos/awpy/blob/main/awpy/stats/kast.py)。
- 首杀后胜率为首杀方最终获胜的回合除以该方首杀回合。回击以原击杀者被阵亡者队友击杀为准，排除同 tick 和跨回合事件。一场回击可以对应多次阵亡，回击击杀按事件去重。
- 最近队友距离只使用阵亡同 tick 的存活坐标和死亡事件中的坐标。中位数仅以有距离的样本计算，缺少坐标和已采样队友均阵亡分开显示。
- 闪光窗口枪杀仅使用枪械敌方击杀。找到击杀前或同 tick、由击杀者队友造成且报告时长仍覆盖该 tick 的敌方受闪，多个候选取最近一条。游戏记录的闪光助攻单独统计。闪光窗口只显示时间重叠，后续可结合地图视线验证实际效果。
- v1/v2 缓存可继续打开，助攻字段需重新导入原 Demo 升级至 v3。已有位置复盘仍可使用。

## 枪法与对枪复盘

- `GET /api/analysis/{id}/aim` 沿用 `player`、`weapon`、`side`、`round_number`。首枪证据支持 `shot_offset`、`shot_limit` 和 `shot_status=linked|unlinked`。
- 枪械伤害按有生命或护甲损失的敌方事件计。配对需要同回合、同 tick、同玩家和阵营的唯一枪型记录。两份真实录像显示伤害字段可能折叠枪型，现支持 `m4a1 → m4a1_silencer`、`hkp2000 → usp_silencer`、`p250 → cz75a` 三组单向候选，且保留原始武器名。当原枪型和别名均有开枪时，伤害标记为有歧义。
- 开枪关联伤害占比为至少配到一条伤害的唯一开枪记录数除以枪械开枪数。一枪关联多条伤害仍只计一次。伤害配对覆盖率为配到开枪的伤害事件数除以对敌枪械伤害事件数。未配对事件可用于检查覆盖，不能由此判定打空或得到逐弹丸命中率。
- 同回合、同玩家、同枪型在距离上次开枪至少 16 tick 时开始新的一段。该 tick 只有一条开枪记录时才计为首枪。首枪速度中位数仅使用有水平速度的开枪样本。
- 对枪段以同一对敌方玩家的枪械伤害或直接枪械击杀为锚点，间隔超过 192 tick 或其中一人阵亡则拆段。最早一条伤害判定先后，双方同 tick 单列。伤害起手缺失时保留击杀证据。结尾区分双方直接胜负、互相击杀、其他阵亡打断和仅有伤害。武器筛选以参战角色在该段记录的枪械为准。
- 起手距离为第一批有位置的伤害事件中双方世界坐标的三维直线距离。首枪、起手伤害和阵亡可跳到 2D 复盘核对。不同录像的逐发事件字段和视角可用性也可参考 [CS2Analyzer 的实测记录](https://github.com/HEDBS/cs2-analyzer#已知限制实测结论)。

## 阵亡站位与静态遮挡

- 从一条敌方枪械击杀打开复盘，点击「分析静态遮挡」。`GET /api/analysis/{id}/position/{kill_id}` 返回击杀者到阵亡者、同 tick 存活队友到击杀者、同 tick 其他存活敌人到阵亡者的射线。缺少该 tick 的玩家快照时只计算击杀双方。
- 以游戏坐标为基准，射线起点和终点分别取高出 46 与 64 单位的组合，共四条。四条均通畅显示通畅，部分通畅单列。朝向差为源玩家同 tick 的朝向与连线的水平夹角。距离仍使用原始坐标。静态网格与参考高度只能提供几何证据，现场烟雾、动态门、玩家姿态和可见范围需另行核对。
- 使用 [Awpy VisibilityChecker](https://awpy.readthedocs.io/en/stable/visibility.html)。需要 Python 环境安装 `awpy==3.1.1`。可使用 `python -m awpy get <版本>` 获取 [Awpy 数据发布](https://github.com/pnxenopoulos/awpy-data/releases)，或在 `data/geometry-assets/<版本>/geometry/` 放入 `<地图名>.mesh`，在版本目录保留 `manifest.json`。也可用 `ROUNDMIND_GEOMETRY` 指定本机资源目录。程序按 Demo 补丁优先选网格，打开页面时不会自动下载。
- 小镇样例的录像补丁为 1.41.4.1，本机网格参考为 1.41.9.4。页面显示不同版本的提示。旧地图还原需要对应补丁的地图资产。

## 道具生效图层与多人配合

- `GET /api/analysis/{id}/effects/{round_number}` 返回当回合的烟、火、受闪和爆点。烟火区间使用配对到的生效与结束 tick，终点不包含。缺少结束事件时只标出生效起点。受闪按录像时长换算到 tick。HE 与闪光爆点在图上短暂保留 16 tick 以便播放时查看。
- 图层范围参考 [Awpy 地图控制参数](https://awpy.readthedocs.io/en/latest/map_control.html#set-awpy-map-control-parameters)。烟雾以落点上方 60 单位、半径 144 单位的球体为参考，火圈使用 150 单位的示意半径。阵亡射线单列与烟球相交的数量，静态遮挡结果保留独立。实际烟体、火焰覆盖和视野强度仍需录像验证。
- `GET /api/analysis/{id}/coordination` 支持 `player`、`team`、`side` 和 `round_number`。闪后交火要求被闪目标在报告的受闪时段内受到同队另一人的枪械伤害。一个伤害事件只归给最近一条符合条件的受闪记录。同一闪光下的多个跟进玩家分列，包含可配对的开枪、实际伤害和同窗口的击杀。
- 双闪要求同队不同投掷者在 96 tick 内闪到同一对手，列出受闪时段重叠或空档。烟火要求同队不同投掷者在 192 tick 内产生两个相距不超过 300 单位的生效点，且都有结束记录并实际重叠。双雷要求两名队友的爆点相隔最多 64 tick、相距最多 350 单位。HE 伤害仅在同回合、同 tick、同投掷者和阵营存在唯一爆点时关联，报告列出覆盖率。
- 组合可追溯至原始投掷、生效、受闪、伤害和击杀，保留按时间关联的标签。多人组合是基于阈值的候选证据，可用来回看推进和跟枪时机。

## 3D 与重建玩家视角

- 复用 2D 回合、tick、玩家与事件选择。3D 自由观察支持拖动、缩放、平移和水平剖切。跟随模式从侧上方观察所选玩家。玩家视角按录像中的 yaw、pitch 和坐标重建，采用固定的 64 单位相机高度和 60° 垂直视场，缺少有效位置或朝向时显示缺采样。
- `GET /api/analysis/{id}/mesh` 提供本机所选版本的 Awpy 碰撞网格。视图显示该网格、示意角色、时间轴道具图层和选中的事件。碰撞网格不含游戏贴图、动画、真实 HUD 或引擎画面，跟随镜头可能穿入几何。补丁不一致时继续显示版本差异。
- 3D 只在选择后加载。渲染依赖 [Three.js r184](https://github.com/mrdoob/three.js/releases/tag/r184) 和其 `OrbitControls`，模块及许可证位于 `collector/vendor/three/`，运行时从本机加载。缺少网格或 WebGL 2 时保留 2D 画面。
- **镜面 3D**　在桌面回放室中选择 3D 视图，叠加几何反射轨迹，比较左右探头、攻防站位与地图中轴。倒放使用录像已有位置采样，镜像仅作示意。

## 职业片段对照

“仅看相同补丁的录像”要求双方录像头中的补丁版本一致，排除不同或未知版本。API 参数为 `same_patch=true`。相同补丁仍需结合现场道具和经济比较。

对照结果同时显示当前事件与职业片段在击杀 tick 的 T/CT 存活人数。只使用同 tick 且两边各五名身份完整的快照，缺采样时显示人数不完整。人数可能已反映该 tick 的阵亡。勾选相同人数后，会在片段排序和选手去重前筛选 T/CT 人数完全相同的场景，缺采样的片段排除。API 参数为 `same_population=true`。

在敌方枪械击杀的复盘里点「查找职业片段」。结果会链接到比赛来源，以及原 Demo 的同一回合和击杀 tick。API 为 `GET /api/analysis/{id}/professional/{kill_id}`。初始职业库为空，页面会区分未入库、当前地图无样本、有样本但无相似片段。

- 同地图、击杀方同阵营、相同记录枪型、同为首杀或同为非首杀。击杀者、受击者各自距离查询场景的对应位置最多 500 游戏单位，双方交火距离相差最多 250 单位。均使用三维直线距离。
- 同补丁优先。其余按 `[(击杀者位置差 + 受击者位置差) / 500 + 交火距离差 / 250] / 选手权重` 从小到大排序。用赛前已经公布的 HLTV 年度榜，前 3 权重 2.0、第 4 至 10 权重 1.5、第 11 至 20 权重 1.2，其余 1.0。同一选手只保留最相近的一条，最多 8 条。这是 RoundMind 的排序规则。地图补丁、经济、道具、人数等条件仍需结合录像比较。
- 已核实的取样候选包括 2026-10-11 ESL Pro League S24 决赛 Inferno，Vitality 13:8 MOUZ。赛前 2026-10-05 的 HLTV 世界排名为第 2 和第 3。当前缺少可用于本项目的录像授权及已核对的原始文件，因此尚未入库。[比赛与比分](https://www.hltv.org/matches/2398757/vitality-vs-mouz-esl-pro-league-season-24) · [赛前排名](https://www.hltv.org/ranking/teams/2026/october/5/8947)

有允许本地分析和对照使用的真实录像后，保存单张地图的 JSON 清单。程序核对摘要、地图、SteamID 阵容、比分和回放覆盖情况。授权和 HLTV 网页证据由录入者核实，导入命令仅读取本机文件。SQLite 索引位于分析缓存目录的上一级 `professional.sqlite3`。同一场比赛同一地图只能登记一份录像。

首批 Inferno 候选为 2026-10-11 的 ESL Pro League S24 决赛。第二张地图由 Vitality 以 13–7 击败 MOUZ。10 月 5 日赛前榜为 Vitality 第 2、MOUZ 第 3。已核对地图、比分和排名，待取得可用于本地分析的完整录像后再核对 SteamID 和回放覆盖。该候选目前不计入职业库样本。[比赛与地图比分](https://www.hltv.org/matches/2398757/vitality-vs-mouz-esl-pro-league-season-24) · [赛前世界排名](https://www.hltv.org/ranking/teams/2026/october/5)

| 清单字段 | 内容 |
|---|---|
| `source_match_id`, `match_url` | HLTV 比赛编号（字符串）及对应的比赛页 HTTPS 链接 |
| `map`, `played_on` | 录像地图名（如 `de_inferno`）及比赛日期 `YYYY-MM-DD` |
| `team_rank_on`, `team_rank_url` | 比赛当天或之前七天内的 HLTV 世界排名日期和历史存档链接 |
| `demo_source_url`, `sha256` | 录像来源 HTTPS 链接及小写 SHA-256 |
| `rights` | 对象，包含 `scope: "local_analysis"`、`evidence_url`（HTTPS）、`attestation`（录入者确认及授权范围说明） |
| `teams` | 两个对象，每个包含 `name`、`rank`（1–20）、`score`（该图最终比分）和 `players`（五个字符串 SteamID64） |
| `player_ranks` | 可选对象，以 SteamID64 为键，值为 `year`、`rank` 和 HLTV 年榜 `url`。年度须早于比赛年份。 |

```powershell
python -m collector.professional import match.dem match.json
python -m collector.professional remove <sha256>
```

移除命令撤下职业索引条目，普通的本机分析缓存仍可打开。职业场景对照用于找可以回看的案例，综合评价需要更多对照条件、足够的真实职业样本和验证。

## 地图战术知识库与自动策略识别

`collector/tactics/` 按手册中的赛季快照收录 7 图（Mirage、Inferno、Dust2、Nuke、Ancient、Anubis、Cache）与 2 张储备图（Train、Overpass）的结构化战术库（`maps/<map>.json`）与区域几何（`maps/<map>.geometry.json`），并直接从 `demo.py` 与 `replay.py` 的解析缓存识别每回合攻防战术、道具描点、区域控图及选手地图位置职责。详细分图表格与识别口径见 [TACTICS.md](TACTICS.md)。

- **三层证据分离**：Demo 原始记录（tick、SteamID、坐标、道具爆点、C4、冻结结束装备价值）、3D/区域几何近似（世界坐标投射到导航网格多边形、高低层 Z 轴区间与常规道具落点半径）和战术推断分层返回。每条推断附带置信度与 `alternative_hypothesis` 替代解释；缺少位置采样或落点坐标时返回 `缺采样/无法核实`，不静默填 0。
- **回合战术与道具识别**：T 方按每回合走位、道具波次与下包记录归为 `default`（默认控图）、`rush`（提速快攻）、`execute`（A/B 道具爆弹，关联知识库常规烟火闪）、`split`（多路夹击）、`fake`（假打转点）、`contact_late`（晚点干拉/静摸接触）和 `save`（保枪）；CT 方读取冻结结束后 +12s / +20s 站位阵型（如 2-1-2、3-1-1）、单点 3+ 人重防堆叠、前 20 秒前压以及异区触发后的启动/到位转点延迟。
- **选手地图位置与路线短板诊断**：按具体地图防区与进攻路线归纳每位选手在 CT/T 两侧的实际职责（如 Mirage 中窗主狙、拱门连接协防人、B 区死守主点人、下水道/B 二楼自由人摸排、A 坡突破步枪手；Inferno 香蕉道争夺手、大坑主点人等），并筛查可验证的路线失误（CT 前压过深未补枪阵亡、T 方无烟闪掩护干拉阵亡、自由人与主力爆弹窗口脱节、CT 异区回防启动偏慢、闪光白队友无敌闪），逐条附 `[第 R 回合 · tick T]` 证据与替代解释。
- **API 接口**：`GET /api/tactics/maps`、`GET /api/tactics/maps/{map_name}`、`GET /api/tactics/maps/{map_name}/lookup` 提供地图知识库与坐标查区；`GET /api/analysis/{id}/tactics`、`GET /api/analysis/{id}/tactics/rounds/{round_number}`、`GET /api/analysis/{id}/tactics/players` 返回整场、单回合控图时间线及选手地图角色诊断。

A small **authorized-data-only** metadata index, leased job queue, and Windows downloader for a 2 vCPU / 2 GB Ubuntu server. This release **does not scrape HLTV, bypass access restrictions, or train models**. Data source adapters are implemented as a normalized JSON manifest importer; official/authorized source-specific adapters can be added later.

## Architecture

- Ubuntu API: FastAPI + SQLite WAL, single Uvicorn worker, ~lightweight memory footprint.
- Windows client: claims one job, downloads a file, checks SHA-256, reports completion/failure.
- Download storage: Windows disk. Server stores metadata only.
- HTTPS: Caddy reverse proxy. Bearer token authentication.
- Duplicate prevention: unique `(source, source_id)` and file hashes on download.
- Retry: max three attempts, expired leases re-claimable.

## Ubuntu 24.04 install

Run as a sudo-capable user after copying this project to `/opt/roundmind-collector`:

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip caddy
sudo useradd --system --home /var/lib/roundmind-collector --shell /usr/sbin/nologin roundmind || true
sudo mkdir -p /opt/roundmind-collector /var/lib/roundmind-collector
sudo chown roundmind:roundmind /var/lib/roundmind-collector
cd /opt/roundmind-collector
sudo python3 -m venv .venv
sudo .venv/bin/pip install -r requirements.txt
sudo cp .env.example /etc/roundmind-collector.env
sudo chmod 600 /etc/roundmind-collector.env
sudo nano /etc/roundmind-collector.env
# Replace TOKEN with a secure random value; set actual approved download hosts.
sudo cp deploy/roundmind-collector.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now roundmind-collector
sudo systemctl status roundmind-collector
```

## 服务器单任务解析

2 核 2 GB 服务器使用独立的按需解析服务。把 `.dem` 放进
`/var/lib/roundmind-analyzer/inbox/` 后，`roundmind-analyzer.path` 自动启动一次任务。
服务每次只处理一个文件，完成后退出并释放内存。

Windows 可把 Demo 拖到工作区根目录的 `Send-RoundMind-Server.cmd`。客户端先校验 CS2 文件头、大小和 SHA-256，使用固定服务器指纹与专用密钥上传，等待结果后再校验分析版本及全部回放回合，最后原子写入本机 `data/analysis/`。重复提交同一摘要会直接取回服务器已有结果。

- 成功的原 Demo 保存在 `archive/`，压缩分析和逐回合回放写入 `cache/`，结果摘要写入 `state/`。
- 解析失败的原文件移到 `failed/`，旁边保留错误文本。工作进程异常退出后，`working/` 中的文件会在下一次启动时优先恢复。
- 文件摘要、有效地图、回合数和全部回放回合均验证后才标记成功。分析缓存按 Demo SHA-256 命名。
- `roundmind-analyzer.service` 限制为 1 GiB 内存。路径监听常驻，解析进程只在有任务时存在。

安装依赖和服务文件后启用路径监听：

```bash
python3 -m venv /opt/roundmind-analyzer-venv
/opt/roundmind-analyzer-venv/bin/pip install -r /opt/roundmind-collector/requirements-analyzer.txt
sudo install -d -o roundmind -g roundmind -m 750 \
  /var/lib/roundmind-analyzer/{inbox,working,archive,failed,cache,state}
sudo install -m 644 deploy/roundmind-analyzer.service deploy/roundmind-analyzer.path \
  /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now roundmind-analyzer.path
```

Set a DNS A/AAAA record for your domain. Replace `collector.example.com` in `deploy/Caddyfile` with that domain. Then:

```bash
sudo cp deploy/Caddyfile /etc/caddy/Caddyfile
sudo systemctl reload caddy
curl https://YOUR_DOMAIN/health
```

Open inbound TCP ports 80 and 443 in the provider firewall, **not 8765**. Caddy requires a publicly reachable domain for automatic certificates. Prefer a VPN/private tunnel if you do not own a domain. Never expose the API over unencrypted public HTTP.

### Security notes

Use one strong random bearer token for V0.1; rotate it if exposed. Download hosts must be explicitly approved and public HTTPS. The client rejects redirects and limits file size. DNS checks are defense-in-depth, not a complete DNS-rebinding defense; only use trusted hosts. The API returns preapproved URLs to the trusted Windows worker. Do not submit arbitrary user-supplied URLs. Keep Caddy and dependencies patched. Metadata includes URLs, so avoid embedding expiring access tokens in them when possible.

## Windows worker

Install Python 3.11+ and unzip the project. In PowerShell:

```powershell
cd C:\roundmind-collector
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:COLLECTOR_TOKEN="YOUR_SAME_SECRET"
$env:ALLOWED_DOWNLOAD_HOSTS="downloads.your-approved-source.org"
.\.venv\Scripts\python.exe client\worker.py --server https://YOUR_DOMAIN --output D:\RoundMindDemos --once
```

Omit `--once` for polling every 30 seconds. Ensure the lease duration exceeds expected download time; V0.1 has no heartbeat or resume. Interrupted downloads retry from scratch. Windows antivirus and disk space may affect large downloads.

## Import an approved manifest

Edit `examples/manifest.json` with **real permitted** HTTPS URLs, exact filenames, and source IDs. The included example URL is intentionally nonfunctional. Import from a machine with network access:

```bash
export COLLECTOR_TOKEN='YOUR_SAME_SECRET'
python -m collector.import_manifest examples/manifest.json --server https://YOUR_DOMAIN
```

## API

- `GET /health` (public)
- `POST /api/jobs` (authorized job submission)
- `GET /api/jobs?status=pending` (list)
- `POST /api/jobs/claim` with `{ "worker": "my-pc" }`
- `POST /api/jobs/{id}/complete` with lease token, SHA-256 and byte count
- `POST /api/jobs/{id}/fail` with lease token and error

All `/api` routes require `Authorization: Bearer <token>`.

## Tests

```bash
python -m pip install -r requirements.txt
python -m pytest -q
```

## Known V0.1 limitations and V0.2 backlog

1. No automated scraping or direct source-specific API integrations; manifests must come from permitted sources.
2. No resumable download, heartbeat or upload of parsed data.
3. No actual DEM format verification (only size and hash); next stage: validate via demoparser2 on Windows.
4. A lease expiring during a long download may cause a late completion to fail; set `LEASE_SECONDS` appropriately.
5. No per-worker credentials or dashboard; single operator trusted setup only.
6. Signed URLs may expire before the worker claims the job; source adapter must refresh them.
7. No built-in license enforcement; operator must track usage rights and source terms.
8. Production hardening should add audit logs, backups, metrics, token rotation, and DNS-pinned downloads.
