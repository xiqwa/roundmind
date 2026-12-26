# RoundMind Data Collector V0.1

本地分析服务启动后（`python -m uvicorn collector.analysis_web:app --host 127.0.0.1 --port 8766`）有四个入口：`/` 比赛工作台、`/tactics` 战术识别、`/awareness?match=<比赛 ID>` 意识回放、`/practice` 训练提示原型。前三者共用同一份解析缓存和同一套指标口径，下文按模块分别说明。

工作台侧栏的「分析入口」会带着当前比赛 ID 跳到对应页面；`/tactics` 和 `/awareness` 也都能反向跳回工作台。导入一次 Demo 之后，三个页面打开的是同一场比赛，不需要重复上传。

## P01 · 桌面比赛中心

双击工作区根目录的 `Open-RoundMind.cmd` 可启动 Windows 应用。开发环境也可在本目录运行 `python -m collector.desktop`。桌面端使用本地 WebView 和回环 API，导入及浏览本机缓存无需外网。首次导入可选择工作区的 `demos/test_demo.dem`（Mirage）。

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

真实录像回归不再需要手工设环境变量：`tests/conftest.py` 会按工作区默认位置发现样本——`demos/cologne-major-2026-final`（科隆三图）和 `demos/inferno-d38abdf7595c.dem`（Inferno 基线）。存在就跑，不存在才跳过，显式设置的环境变量仍然优先。

科隆三图的期望值已固化在 `tests/cologne-baseline.json`：21 回合、8:13、10 名选手、逐回合回放，以及每图击杀／投掷／C4 数量和第 12 回合抽样 tick。数字变化会使测试失败；人工确认新数字后再用 `ROUNDMIND_BASELINE_WRITE=1 python -m pytest tests/test_cologne_final.py` 更新基线。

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

## 战术识别

打开 `http://127.0.0.1:8766/tactics`，把一份 `.dem` 拖进左侧区域，页面会直接给出每回合的战术判定，不需要点选答题。命令行等价入口：

```powershell
curl -X POST http://127.0.0.1:8766/api/tactics -H "Content-Type: application/octet-stream" --data-binary "@match.dem"
```

`POST /api/tactics` 接收原始 `.dem`（同 `/api/analysis` 的流式接收和 1 GiB 上限），**一次上传同时生成三样东西**：比赛解析缓存、逐回合回放缓存、战术报告。之后工作台（`/`）和意识回放（`/awareness`）可以直接打开同一场比赛，不必再传一次。可选的 `X-RoundMind-Filename` 记录文件名。

```powershell
curl "http://127.0.0.1:8766/api/analysis/<摘要>/tactics"
```

`GET` 版本读取缓存里的同一份报告，返回结构一致并带 `cached: true`。返回体是 `{version, map, rounds[], players[], book[], unclaimed[], summary, replay_rounds, viewer_available}`：`book` 是那 14 条战术目录本身，`unclaimed` 是录像判不了的条目（附原因），每回合的 `patterns` / `signals` / `economy` 分别见下文。

若这场是旧缓存生成、没有战术字段，返回 409 并提示重新导入同一份 Demo，不会拿别的数据凑。战术规则带版本号（当前 `TACTICS_VERSION = 4`）：旧版本规则生成的报告同样返回 409，重新导入同一份文件时会自动按当前规则重算并写回缓存，不需要清缓存。`replay_rounds` 是可跳转的回合列表，`viewer_available` 表示能否跳到 3D 查看器。

### 用的是项目自带的战术库

判定命名不另起一套，直接用 `awareness.py` 里 `BOOK` 那 14 条战术（"战术库 · 图鉴"）。`collector/tactic_book.py` 保存这份目录，`tests/test_tactic_book.py` 逐字段比对 `BOOK`，任一侧改动而另一侧没跟上就会失败——措辞仍然只在 `awareness.py` 里维护。

| 家族 | 条目 |
|---|---|
| 进攻 | 夹 B · 单路快 B · 夹 A · 集中执行 · 慢摸后提速 |
| 阵型 | 默认展开 · 四加一 · 中路展开 |
| 转变 | 回收转点 · 假打转点 |
| 防守 | 分区防守 · 重防一侧 · 补位与换防 · 回防 |

每回合新增 `patterns`，按 tick 升序给出命中的条目：`{label, family, short, tick, evidence, players, baseline}`，`evidence` 写清触发依据（第几秒、几个人、哪条路线）。`primary` 是这一回合最有代表性的那条，`summary.patterns` / `summary.distinctive_patterns` 统计整场命中次数。

三条口径值得说明：

- **背景特征另算。** 职业局几乎每回合都是默认展开、CT 也每回合分区防守，这类在 ≥70% 回合都成立的条目记 `baseline: true`，和真正区分回合的判定分开统计，避免"每场都是默认展开"淹没信息。
- **判不了就写判不了。** 假打转点要求"刻意制造误判"，录像只有移动记录，因此它只出现在 `unclaimed` 里，附目录自己的局限说明，不会被写成结论。
- **证据分层。** 进攻/阵型/转变三类只用 T 方的区域与时间，防守四类才读 CT 位置。测试会把对手位置改掉，断言 T 方判定逐字不变。

本机实测（规则 v4）：科隆 Inferno 21 回合里，区分度判定为集中执行 8、夹 A 5、单路快 B 2、四加一 2、重防一侧 5、回防 6、中路展开 1；默认展开、分区防守、补位与换防被判为背景特征。Mirage 路人局 9 回合里集中执行 2、夹 A 2、单路快 B 1、回收转点 1、回防 1。

### 经济维度

同一个战术在经济局和满装里不是一回事："默认展开、82 秒才进点"在满装时是耐心的控图，在经济局里往往是没有别的选择。只看战术标签会把两种情形读成同一种，所以每回合都附带经济状态。

`collector/economy.py` 从录像的 `current_equip_value`（冻结结束时的装备价值）、`balance` 和 `item_purchase` 事件读取，判定双方是**手枪局 / 经济局 / 强起 / 满装**。阈值是项目自己的：人均装备 ≥ $4000 记满装，$2000–4000 记强起，低于 $2000 记经济局；每个半场的第一回合按手枪局处理（CS2 竞技为 MR12，即第 1、13 回合）。阈值写在一个文件顶部，觉得不合适直接改。

每回合返回：

```json
{"T": {"kind": "force", "label": "强起", "equipment_average": 2970, "balance_average": 800, "spend": 16250},
 "CT": {"kind": "eco", "label": "经济局", "equipment_average": 740, "spend": 4850},
 "note": "T 强起（每人装备约 $2970） · CT 经济局（每人装备约 $740） · T 方装备领先约 $2230"}
```

`note` 是给页面直接用的整句，同一句也会附在回合的 `notes` 里。数据缺失时 `kind` 是 `unknown`、数值为 `null`，不会写成 0。人均余额高但本回合几乎没有购买时，`note` 会如实写出这两项，不替选手解释这是不是保枪决定。

整场汇总多了两份：`summary.economy` 是经济分布，`summary.economy_by_pattern` 是**经济 × 战术**的交叉表——这才是这一维度的用处，例如"满装时的默认展开 2 次、强起时的默认展开 2 次"能直接看出哪些回合是装备受限的打法。实测 Mirage 9 回合：满装 6、强起 2、手枪局 1。

判定只读录像自身的 `last_place_name` 区域流与经济字段，不推断队内语音，也不判断意图。

### 补充信号（不在战术库里）

战术库是固定的 14 条，但实战里有两类行为很常见、库里却没有对应条目。它们不走 `patterns`，而是单独放在 `signals` 里，并标 `kind: "out_of_book"`，这样战术库保持原样，页面也能说明"这不是目录里的条目"：

| 信号 | 判定 | 说明 |
|---|---|---|
| **前压** | 接触发生前，≥2 名 CT 出现在 T 侧区域 | 防守方主动顶出去；用 T 方包点锚点划分半区，出生区不算 |
| **快速进点** | 单路 ≥3 人、进场 ≤25 秒、且目标不是 B 点 | 库里只有「单路快 B」，A 向的快节奏没有对应条目，所以记成信号 |

每回合的 `signals` 形如：

```json
[{"label": "前压", "kind": "out_of_book", "tick": 1591,
  "evidence": "第 5 秒 2 名 CT 出现在 T 侧（Ruins），接触尚未发生", "players": ["…"]}]
```

`summary.signals` 给整场计数。缺帧、缺包点锚点或地名不可用时返回空数组，不做猜测。

实测：Mirage 9 回合里「前压」1 次；科隆 Inferno 21 回合里「前压」18 次——频率很高，说明职业队开局主动顶出是常态，真要看差异得结合具体哪一侧、几个人。「快速进点」在两份样本里都没有命中（A 向落地多为多路或进点较晚），所以这条目前只有合成测试覆盖。

### 时刻解释（教练式推断）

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

**准星与危险方向。** 录像记录了 yaw，所以"他在看哪"是事实；"那个方向有没有威胁"是几何估计。`insight.aim_context()` 把两者放在一起算夹角，粗分成三档：≤25° 正面架着、25–90° 侧向过渡、>90° 背对，并给出半秒内的转速。

三类推断直接对应职业教练常说的话：

- **背对着最近的威胁**（距离 ≤900 才提）：「他正看着的方向没有威胁，最近的敌人却在身后不远处」
- **架对方向但线不通**：「准星架的方向是对的，但这条线此时此刻并不通」——这是烟和墙造成的，不是判断错
- **架对方向且线通**：「准星正架着威胁来的方向，这一步的站位是有准备的」

实测（Mirage 62 个阵亡前 2 秒的时刻）：正面朝向 48.4%、侧向 38.7%、背对 12.9%；其中 45.2% 是"架对方向但视线被挡"，19.4% 在半秒内转身超过 60°。

交叉校验：同一批样本里，**53.2% 的受害者朝向凶手方向**，但只有 **9.7% 视线通畅**——说明接近过程中被墙或烟挡着，到交火瞬间才通。这两个数一起看才自洽；如果前者也接近 10%，反而说明朝向算错了。

### 死亡回看

教练复盘时最先问的不是"死了几次"，而是"这一枪怎么死的"。`collector/death_review.py` 对每次阵亡给出四个维度的记录事实 + 一句人话，位置取**中弹前 0.25 秒**（中弹那一帧本人坐标已为空）。

实测输出：

> 第 70.5 秒，NiKo 被 molodoy 用 glock 爆头击杀。他当时正对着凶手（偏 3.1°），这是一次正面对枪。交火距离 701 单位。最近的队友在 2306 单位外，这一枪没人能替他挡。五秒内没有人替他反杀凶手。
>
> · 距离 701 单位 ｜ · 朝向 正对着凶手（偏 3.1°）｜ · 血量 95
> · 支援 2306 单位 · 孤立（无队友在 1200 内）｜ · 补枪 五秒内没有人替他反杀凶手

**一个必须处理的矛盾**：几何视线判断有时会说"视线被挡"，但人被子弹打死说明线一定是通的。这种情况不再当成事实输出，而是明确标注「几何估计显示视线受阻，但子弹确实命中，这条估计不可靠（可能是网格版本或采样问题）」。

`GET /api/analysis/{id}/deaths?round_number=` 返回该回合全部阵亡的回看。

意识回放页（`/awareness?match=`）右侧已经接了这块：选中任意一次击杀，教练视角下方会显示「这一枪怎么死的」——一句人话叙述加六个维度，几何不可靠的那条用橙色标出。实测渲染（m0NESY 在 Inferno 第 1 回合）：

> 第 45.7 秒，m0NESY 被 KSCERATO 用 glock 爆头击杀。他当时正对着凶手（偏 1.5°），这是一次正面对枪。交火距离 392 单位。五秒内没有人替他反杀凶手。
>
> 距离 392 单位 ｜ 朝向 正对着凶手（偏 1.5°）｜ 血量 100
> 支援 761 单位 · 有队友但不在身边 ｜ 补枪 五秒内没有人替他反杀凶手
> 视线（橙色）几何估计显示视线受阻，但子弹确实命中，这条估计不可靠

### 个人意识画像

把验证过的风险信号按人汇总，回答教练真正会问的问题：**这名选手在本场这类局面里出现了多少次、死了几次，比别人多还是少。**

`collector/player_awareness.py` 对每名选手统计四类局面的出现次数与对应阵亡率，并把这个人的整体阵亡率和队伍对比。"最值得练"只从两个**真实风险**里选（孤立且敌人近、人数劣势且敌人近），按"超出个人基线的多余阵亡"排序——队友贴身、残血这类不算同类问题，不参与选择。

实测（FURIA vs Falcons Inferno）：

| 选手 | 五秒内阵亡率 | 队伍 | 最值得练的局面 |
|---|---|---|---|
| YEKINDAR | 7.0% | 4.1% | 人数劣势且敌人近：104 次，42 次阵亡（40.4%） |
| kyousuke | 5.3% | 4.1% | 同上：162 次，27 次阵亡（16.7%） |
| FalleN | 5.0% | 4.1% | 同上：181 次，36 次阵亡（19.9%） |
| karrigan | 4.5% | 4.1% | — |
| KSCERATO | 3.8% | 4.1% | 优于队伍平均，没有明显集中项 |

`GET /api/analysis/{id}/player-awareness?player=<id>` 返回单人结构；**省略 `player` 参数则返回全部选手**并按"风险局面里的阵亡率"排序——同一类局面里谁更容易死，才是可操作的差异。

战术识别页右侧选手栏顶部已经接了这块「个人风险画像」，用一次请求拿全员数据，按风险阵亡率置顶排列。实测渲染结果（FURIA vs Falcons Inferno）：

| 选手 | 整体五秒阵亡率 | 队伍 | 最该练的局面 |
|---|---|---|---|
| YEKINDAR | 7.0% | 4.1% | 人数劣势且敌人近 104 次 · **40.4%** 阵亡 |
| FalleN | 5.0% | 4.1% | 同上 181 次 · 19.9% |
| kyousuke | 5.3% | 4.1% | 同上 162 次 · 16.7% |
| karrigan | 4.5% | 4.1% | 同上 123 次 · 15.4% |

### 回合叙事（把碎片讲成一段话）

`collector/narrative.py` 把一个回合写成教练会讲的那段话：开局、转折点、以及一句"回看时先看哪里"。转折点只认记录到的事件——首杀、人数优势易手、下包、战术库里的执行/转点、第一次进入残局，每条都带 tick。

实测输出（FURIA vs Falcons Inferno 第 5 回合）：

> 第 5 回合，T 方满装开局，打法为默认展开。第 81.0 秒，首杀——NiKo 用 m4a1 击杀 molodoy。紧接着，集中执行——4 人集中在 B 点，第 82.0 秒进场，路线 香蕉道。又过了 12 秒，下包——安放 C4，站位 B。
>
> → 回看时最值得先看第 82.0 秒的集中执行，它决定了后面还剩多少可用的人和空间。
> → 第 81.0 秒到 82.0 秒之间只隔 1.0 秒，两件事要一起看。

句子之间用时间差连接（"紧接着" / "又过了 N 秒"），不是流水账。`GET /api/analysis/{id}/narrative?round_number=` 直接返回。

### 职业相似度评分（"八成相似"的可测版本）

目标里的"和职业选手八成相似"需要一个数字。`collector/profile.py` 用行为维度对照**按地图**的职业基线，基线在 `collector/pro_baselines.json`，由 6 份职业 demo 重建。

**哪些维度算数，由置换检验决定。** 把职业 41 个回合和普通 23 个回合的每回合指标拿来，做 4000 次标签置换：

| 维度 | 职业 | 普通 | 差距 | Cohen d | p | 权重 |
|---|---|---|---|---|---|---|
| 5 秒内阵亡 | 4.8% | 8.2% | -3.4 | **1.18** | <0.001 | 1.0 |
| 人数劣势时间 | 13.3% | 22.6% | -9.3 | **1.03** | <0.001 | 1.0 |
| 孤立且敌人近 | 2.7% | 4.0% | -1.3 | 0.42 | 0.106 | 0.5 |
| 残血存活 | 6.1% | 4.4% | +1.7 | 0.28 | 0.298 | 0 |
| 平均最近队友距离 | 572 | 605 | -33 | 0.27 | 0.338 | 0 |
| 贴身队友占比 | 45.8% | 47.1% | -1.3 | 0.12 | 0.653 | 0 |

**六条里只有两条真正站得住。** 之前凭"看起来合理"给贴身距离 0.5 权重是错的——置换检验显示它的效应量 d=0.27，和噪音分不开。

当前读数（95% 区间由回合重采样得到）：

| 比赛 | 职业相似度 | 95% 区间 | 回合 |
|---|---|---|---|
| 职业 Inferno #1 | 92.8 | **74.4 – 96.6** | 20 |
| 职业 Inferno #2 | 93.1 | **75.2 – 96.6** | 21 |
| 普通 Inferno | 37.7 | **17.5 – 56.7** | 23 |
| 普通 Mirage | 69.5 | 51.3 – 79.8 | 9 |

**在 Inferno 上，职业与普通的区间已经不重叠了**（普通上限 56.7 < 职业下限 74.4）——这说明只用两条真正显著的维度，分数就足以区分职业局和普通局。

Mirage 还不行：区间 51.3–79.8 与职业区间重叠。原因很具体——Mirage 只有 1 场职业基线、普通局只有 9 个可评估回合，样本量不够。

需要多少样本？按 Cohen d 估算（80% 功效，每组 n≈16/d²）：最强的"5 秒阵亡"（d=1.18）每组约需 12 个回合，"人数劣势"（d=1.03）约 15 个回合。两条维度都只需要 1 场 20+ 回合的比赛就够——**真正的瓶颈不是回合数，而是"每张地图要有职业基线"**。

### 校准：这些推断有没有用

没有人工标注的录像可比，所以用**预测效度**做校准——职业选手的判断应该能预判接下来几秒发生什么。取 560 个时刻（每回合每 2 秒、每名存活玩家），看"之后 5 秒内是否阵亡"：

| 处境 | 样本 | 5 秒内死亡率 | 相对基准 |
|---|---|---|---|
| 基准（全部时刻） | 560 | 7.1% | 1.00x |
| 没有存活队友采样 | 12 | 41.7% | 5.83x |
| 人数劣势 | 76 | 22.4% | 3.13x |
| 血量 < 40 | 51 | 17.6% | 2.47x |
| **孤立且附近有敌人** | 54 | **14.8%** | **2.07x** |
| 人数优势 | 122 | 10.7% | 1.49x |
| 孤立（只看队友距离） | 121 | 8.3% | **1.16x** |
| 贴身（≤400） | 134 | 4.5% | 0.63x |

这张表直接改掉了一条规则。最初"最近队友 >1200 就算孤立"给的是 35 分高影响，实测只有 **1.16x**，等于噪音；加上"**且最近的敌人 <900**"之后跳到 **2.07x**。语义上也更对：没人的时候独自一人不要紧，身边有人才是问题。所以现在：

- 孤立 + 敌人近 → 高影响，「他离队友很远，而最近的敌人已经贴到近处」
- 孤立 + 敌人远 → 低影响，「他离队友很远，不过附近也没有敌人，暂时不算危险」

这张表证明的是"推断不是装饰"，**不是**"和职业选手八成相似"——后者仍缺人工标注样本。

**接口与界面。** `GET /api/analysis/{id}/insight?round_number=&tick=&player=` 返回上面的完整结构。意识回放页（`/awareness?match=`）右侧已经接了这块：选中一个击杀时刻，会显示「教练视角 · 阵亡前 2 秒」——故事、排序后的推断（带影响分与替代解释）、一句追问、以及明确列出的未知项，并标出分析的 tick 和雷达当前 tick，避免两边数字对不上。

**复合判断的预测力实测。** 五条复合规则不是拍脑袋加的，用无偏采样（每 2 秒、每名存活玩家，9702 个时刻，基线 3.99% 五秒内阵亡）测过：

| 复合判断 | 命中 | 五秒内阵亡率 | 相对基线 |
|---|---|---|---|
| 刚少一人 + 敌人近 | 525 | 28.95% | **7.26x** |
| 队友刚倒下 + 孤立 | 223 | 8.97% | **2.25x** |
| 刚拿到人头 + 人数占优 | 840 | 7.14% | 1.79x |
| 包已下 + CT | 316 | 5.06% | 1.27x |
| 受闪 + 敌人近 | 0 | — | 本机录像无 `player_blind` 事件，无法验证 |

权重直接按这张表设定：最强那条 55 分，偏弱的"包已下"降到 20。**"受闪"这条没验证过**——这份职业 demo 的 1309 条道具事件只有投掷、爆开、结束，没有致盲记录。规则保留（换一份记录受闪的录像就能验证），但它的置信度确实低于其它四条。

**复合判断。** 单条推断只说一件事（"他孤立"），教练的话往往是两件事连起来（"队友刚倒下，而他是这条线唯一还在看的人"）。所以推断层增加了五类复合判断，每类都必须同时满足两个记录到的事实：

| 复合判断 | 两个条件 |
|---|---|
| 队友刚倒下，这条线只剩他 | 10 秒内有己方阵亡 + 最近队友 >1200 |
| 刚少一个人，敌人已经压上来 | 10 秒内有己方阵亡 + 近期敌人 ≤900 |
| 刚拿到人头，选择比平时多 | 10 秒内有己方击杀 + 人数占优 |
| 画面白着，近处已经有人 | 本人在受闪 + 敌人 ≤600 |
| 包已下，进入回防时间窗 | C4 已安放 + 本人是 CT |

实测（职业 Inferno 132 个阵亡前 2 秒的时刻）：复合判断有 **42% 排在最关键一条**，平均每时刻 0.5 条。样本里最典型的一段：

> 第 51.5 秒，YEKINDAR 还活着，5 对 3……**节奏在你们这边**：刚拿到人头，人数占优，这一下的选择比平时多，依据是最近 10 秒内有己方击杀、当前 5 对 3。换个角度看，优势也可能让人放松，站位是否收好要看后续几秒。

同时修掉了一个**语义重复**：以前"他正在看的方向被截断"和"准星架的方向是对的但线不通"会同时出现，其实是同一件事说两遍；现在只保留信息量更大的那句，避免自相矛盾。

**排序与成文。** 每条推断带一个 0–100 的 `impact`（按"会不会改变这一次的判断"打分，不是按好不好算）。高影响的是受闪、孤立、人数劣势、视野里真有敌人；"身边有烟"这类属于背景。返回里：

- `focus`：影响最高的 3 条，`other` 是其余
- `story`：两三句话的人话叙述，不同处境用不同起句（"先看队友在哪：……" / "画面里有人了：……" / "血量决定了他还能做什么：……"），不是同一段模板
- `question`：一句追问，把判断交回选手，不给"应该怎么做"

比上一版"平铺 8 条观察"的差别是实测出来的：最初"被挡住"这一条占了 55% 的时刻，因为地图上随便一堵墙都满足。收紧成"距离 ≤900 且正在看那个方向"之后，分布变成视野内有敌人 16.7%、孤立 15.0%、人数劣势 6.7%、血量 5.0%，才算真的在区分时刻。

## 显示命名与地图池

**武器名。** 事件里的武器标识并不统一，同把枪可能是 `mp9`、`weapon_mp9` 或 `mp9_vip`。统计仍用原始标识，凡是给人看的名称都经过 `collector/weapon_names.py` 的 `label()`：去掉 `weapon_` 前缀和 `_vip` 这类录制后缀，再查显式映射表，显示成 `MP9`、`USP-S`、`M4A1-S`。映射表里没有的名字会清理成可读形式（`some new gun`），不会假装认识。注意 `usp_silencer`、`m4a1_silencer` 里的 `_silencer` 是武器本身的一部分，不会被去掉。

接口侧：`GET /api/analysis/{id}/overview` 的 `weapons` 仍是原始标识（供筛选使用），新增 `weapon_labels` 给出标识到显示名的映射；工作台的武器下拉、意识回放的击杀列表、战术页都按显示名渲染，同一显示名的多个标识（例如各种刀）在下拉里合并为一项。

**地图池。** 资源包里带着军备竞赛、人质图和工坊图，界面不该把它们都列出来。`collector/maps_pool.py` 用两个元组维护**服役地图**和**预备服役**，并带 `POOL_UPDATED` 日期；Valve 轮换后只改这一个文件即可，其他代码都从这里派生分组：

```python
ACTIVE_DUTY = ('de_ancient', 'de_anubis', 'de_dust2', 'de_inferno',
               'de_mirage', 'de_nuke', 'de_train')
RESERVE = ('de_cache', 'de_overpass', 'de_vertigo', 'cs_italy', 'cs_office')
```

`GET /api/maps` 默认只返回池内地图，每行带 `pool`（`active`/`reserve`）与 `pool_label`，响应带 `pool_updated`、`hidden_maps` 和汇总计数；`GET /api/maps?all=1` 可以看全部资源。池内地图按服役优先排序。本机实测：24 张资源里保留 12 张（7 服役 + 5 预备），隐藏 12 张非竞技图。

## 训练提示原型（本地只读）

打开 `http://127.0.0.1:8766/practice`。这是「外接大脑」方向的第一个切片，刻意做得很小：

- 只在用户点击后，通过浏览器的 `getDisplayMedia({video:true,audio:false})` 取得用户主动分享的那个窗口，或读取用户自己选择的本地视频。程序不采集未分享的桌面，不读游戏进程，不注入输入，不发任何网络请求。
- 用户在画面上拖框选出**计时区域**，只有这块矩形被采样。识别流程是灰度化 → Otsu 阈值 → 按 `MM:SS` 版式切数字 → 与现画的 0–9 模板（6 种字体）比对，并给出置信度。
- 支持的样式：深底亮字的「分:秒」倒计时（CS2 回合剩余时间 HUD 的常见形态），数字高度建议 ≥20px（约 28px 字号以上最稳）；也兼容浅底深字的反色。不支持七段数码管、艺术描边字、强模糊。
- 置信度不足、画面突变、时钟跳变时显示「未确认」，不覆盖上一次结果，也不发提示；阶段提醒需要连续 3 帧一致才切换，同一阶段只提醒一次。
- 「停止并释放」和页面卸载都会停掉采集轨道并释放文件。选区和识别结果不落盘。

原型不判断敌人位置、站位或武器，只根据屏幕上可见的计时给出阶段性自我提醒。要接真实实时指挥，还需要把这份只读管线换成游戏官方的只读数据源，并另行评估合规与稳定性。

| 字段 | 口径 |
|---|---|
| `opening` | 只由解冻后前 25 秒内发生的事判定，出生区不计入控图。`default` 需要至少 3 个非包点区域被实际控制、且有道具投入（或在该区域停留 ≥2 秒）；`fast` 为 25 秒内 ≥3 人进点；`stack` 为只在 2 个区域内活动；`contact` 为只有 1–2 人进点；`no_site` 为全程未进点；`no_data` 为缺少帧或区域名。 |
| `execute` | 同一包点在 10 秒窗口内进满 3 人，或 3 人同时站在包点上，才算形成执行。`tick` 取这次集中进点的首个时刻，另给 `commit_tick` 与 `source`（`entry_cluster` / `simultaneous`）。1–2 人只记为 `contact` 阶段，不计执行。 |
| `split_gap` | 同一包点出现两条以上进场路线时，最早与最晚进场的时间差（秒）。这是路线同步度的代理指标，不等于战术意图。 |
| `transition` | 两种记录到的情况才算转点：同一名选手在两个包点都有进入记录（即使第二点只有 1–2 人），或 3 人以上成批深移。列出参与人数、与首轮重叠人数和 `reason`。开局阶段内的移动和夹击时序中的换侧不算。 |
| `phases` | 按 tick 升序的分期证据：`opening` / `execute` / `transition` / `contact`，每项带标题、证据文字与参与选手，可直接跳到对应 tick。 |
| `players[]` | 每名选手的进点次数、首发次数（相对首人 ≤0.5 秒）、迟到次数（≥4 秒）、平均滞后、常用路线与包点分布。 |
| `player_evidence[]` | 单回合里可核对的个人行为（首次进点、迟到、单人接触、道具使用），带 tick，不推断意图。 |

本机两份样本的实测（2026-12-13，规则 v2）：

- 科隆决赛 Inferno，21 回合：全部判为默认展开；15 回合形成执行（A 6 / B 9），5 回合两路夹击，进点中位 82.5 秒，转点 0 次（该场没有同一选手在两个点都进点，也没有 3 人成批深度换侧）。
- Mirage 路人局，9 回合：默认展开 9，5 回合执行（A 4 / B 1），2 回合夹击（进场相差中位 11.5 秒），2 次转点，进点中位 35.0 秒。

规则 v1 曾把 5–6 个回合判成“零星接触、无任何区域或进点记录”，v2 在这些回合里给出了实际的分期、进点和 C4 证据，空回合为 0。

局限：区域名由游戏记录，不同地图的命名不统一，页面按已知地名标注，未知地名保留原文；`opening_zones` 不含出生区；转点要求同一选手跨点或 3 人成批深移，因此 2 人跨点且未进点的情况明确不判；只分析 T 方推进，CT 方布防仍由「个人与队伍分析」覆盖。

## 意识回放

打开 `http://127.0.0.1:8766/awareness?match=<比赛 ID>`，左侧列出这场的击杀时刻（首死、受闪有标记），中间是一个精简查看器：雷达底图、十人位置与朝向、生效烟雾、受闪环和击杀点，支持播放、拖动、回合切换与键盘控制。右侧给出这一帧能核对的信息：最近队友距离、生效烟雾数、是否正在受闪、是否首死、补枪间隔和补枪人。

支持按任意时刻深链：`?match=<摘要>&round=5&tick=28092&steamid=<选手>` 会直接定位到该 tick，即使那里没有击杀事件也能打开，此时右侧改为显示「当前时刻」的回合、tick、回放时间、生效烟雾与受闪条数。实测 28092 落在第 5 回合第 4.7 秒，与请求一致；回合号、tick 与选手都取自同一份回合数据，不会串回合。`?match=` 缺省时页面提示从比赛中心选一场。

页面底部「在 3D 查看器中打开这一刻」会带上 `match`、`round`、`tick`、`steamid` 跳到同源的 `/viewer/Inferno.html`，用高精度 3D 场景核对同一时刻。`/viewer/{asset}` 同时提供查看器需要的 `Inferno.html` 与 `assets/...`；查看器内的相对资源请求会落到 `/assets/...`，由同一路由按白名单转发，不再出现 404。

3D 深链接已实测精确到 tick：`/viewer/Inferno.html?official=1&map=mirage&analysis=1&match=<摘要>&round=5&tick=28092&steamid=<选手>` 落在 `replay_clock 28092`，回合与选手均一致，误差 0。查看器的 `locate()` 会拒绝超出该回合回放范围的 tick 并停在回合边界，所以页面必须先把 tick 夹到本回合的 `live_tick`–`end_tick` 之内再拼链接，否则表现为“深链没生效”。本机真实数据核对过：167 条击杀全部落在自己声明的回合区间内，回合号与 tick 不存在错位。

`overview` 额外返回 `viewer_available`：只有查看器外壳与该地图的官方地图包都存在时才为 `true`，页面据此决定是否显示 3D 入口，不做跨地图回退。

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

### 本地分析接口（`127.0.0.1:8766`，只监听回环，无令牌）

- `GET /` 比赛工作台
- `GET /tactics` 战术识别页面；`POST /api/tactics` 上传 Demo（一次导入，同时写入比赛缓存、逐回合回放与战术报告）
- `GET /api/analysis/{id}/tactics` 读取缓存的战术报告；旧规则生成的报告返回 409
- `GET /awareness?match=<id>` 意识回放页面
- `GET /practice` 训练提示原型（本地只读屏幕计时）
- `GET /viewer/Inferno.html` 高精度 3D 查看器，供分析报告同源嵌入
- `GET /api/analysis/{id}/...` 统计、枪法、道具、回放与复盘笔记，口径见上文各节
- `POST /api/analysis` 上传 Demo 生成或命中缓存

本地接口只接受本机访问，`TrustedHostMiddleware` 限定 `127.0.0.1`、`localhost`、`[::1]`；写操作额外要求 `Content-Type` 为 `application/json`，浏览器跨站表单无法在不触发预检的情况下发出。

### 下载队列接口（对外服务，需 Bearer 令牌）

- `GET /health` (public)
- `POST /api/jobs` (authorized job submission)
- `GET /api/jobs?status=pending` (list)
- `POST /api/jobs/claim` with `{ "worker": "my-pc" }`
- `POST /api/jobs/{id}/complete` with lease token, SHA-256 and byte count
- `POST /api/jobs/{id}/fail` with lease token and error

下列 `/api/jobs` 路由要求 `Authorization: Bearer <token>`；本地分析接口不要求令牌。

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
### 桌面分析验收

| 模块 | 检查方法与通过条件 |
| --- | --- |
| P01 导入 | 导入独立的 Mirage 和 Inferno .dem，核对地图、参赛人和回合。重复导入同一文件命中缓存。 |
| P05 时间轴与报告 | 从报告打开“首杀与 C4 关键节点”，逐回合与原始击杀、下包、拆包、爆炸事件核对。回合号、事件 ID、tick 和数量均须匹配。 |
| P02 枪法 | 选定玩家和武器，零伤害但在交火起止 tick 内开火的玩家也能查到该段。仅在窗口外开火的武器不计入。 |
| P03 选位 | 核对交火 tick 精确快照、队友位置和地图资源版本。缺少几何资源时报告明确说明缺失。 |
| P04 道具与意识 | 同时存在敌闪、队友闪和自闪时，阵亡卡分别列出来源和 tick。到期或与阵亡同 tick 的受闪不列入阵亡前证据。 |
| 人工审核 | 展开时读取笔记。保存后重开应用仍可读取，向不存在的击杀写入笔记返回 404。 |
| 个人历史 | 报告最多取当前及另外 19 场比赛。同一玩家按地图、已选阵营和枪械计算基准，排除当前比赛，跨场累计分子和分母。样本为空时显示缺失。 |
| 同角色玩家 | 在“同选手跨场枪法”选择玩家与单一阵营后保存角色。对标范围为列表中的同地图其他比赛、同阵营、同人工标签的其他玩家；显示场数、人数与玩家回合数，支持清除错误标签。 |
| 职业库 | 检查样本的来源、授权、赛前排名和阵容。人工角色标签独立于职业资格。 |
| 服务与安全 | 验证本地分析可离线使用，服务器任务接口拒绝未授权请求、过期租约不能完成任务。多用户账户及跨用户隔离需单独验收。 |
