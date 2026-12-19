# RoundMind · 从一个回合开始

**师生合作，充满智慧与爱的作品**

作品署名　**启豪**　　定理作者　**Yunchao Ma**

队友倒下的那半秒，你看得到对手吗？有烟挡着吗？要是早一步，能不能赶上？

RoundMind 让你从一条比赛记录回到当时的站位。先挑一次自己打得漂亮的配合，再挑一个想改的细节。把画面停在开枪前，师生各说一次自己的判断，然后一起往后看。

[![观看 50 秒战术短片](promo/studio/poster.jpg)](promo/studio/RoundMind.mp4)

[观看或下载短片](promo/studio/RoundMind.mp4) · [十二个旧项目导览](docs/archive.md) · [教练报告口径](roundmind-collector/COACH.md) · [九图战术手册](roundmind-collector/TACTICS.md) · [桌面端开发说明](roundmind-collector/README.md)

## 第一次使用

1. **打开比赛中心**　Windows 便携包请先完整解压到可写目录，再双击里面的 `RoundMind.exe`。保留相邻的 `_internal` 和 `portable.flag`。源码用户见下面的运行命令。仓库旧目录里的 exe 对应历史版本。
2. **放入录像**　拖入一份或多份 CS2 的 `.dem`。选取原始录像，单个文件上限 1 GiB。解析在本机进行，等待比赛卡片出现后点「打开复盘」。仓库自带的 [Mirage 样本](RoundMind_V4.2_整理/P02%20Demo解析与统一数据底座/demos/test_demo.dem) 有 9 个回合。便携包不带比赛数据。
3. **先选人，再选事**　在比赛数据里打开一位选手的位置诊断。看清 T、CT 分别打了多少回合，再点一条带有回合号和 tick 的证据。tick 是录像里的时间刻度。
4. **回到现场**　在 2D 雷达上找队友和对手，在 3D 跟随视角看转角、掩体和路线。把握不准时先写下另一种可能。缺采样时回到记录表，或重新导入原始录像。
5. **留下一个练习**　例如下次和同伴过同一个拐角，先约好谁看近点、谁看远点。下场在类似地点再看一次，比较同伴首次接敌到自己跟进的时间。

## 这次做了什么

| 在哪里看 | 你能检查什么 | 需要留意什么 |
| --- | --- | --- |
| 比赛中心 | 批量导入、搜索、地图与日期筛选、缓存复用 | 旧缓存可能缺少开枪或库存数据，重新导入源文件可补齐受支持的字段 |
| 位置与短板 | 整场倾向、分阵营职责、首战、补枪、残局、KAST、每回合平均伤害、有效闪光与证据 | 临时补防、队友换位、样本少都会影响判断。缺职业基线时单独标出 |
| 地图战术 | 逐图检索站位、默认控图、夹击、爆弹、假打、回防和经济安排。带入本场后核对路径与道具 | 地图状态参照手册记录的赛季快照。战术名称是规则推断，见替代解释 |
| 回放室 | 2D、3D 自由观察、跟随与第一视角。显示持枪、蹲站、移动、倒地和轨迹对照 | 骨骼动作依据坐标、朝向、武器与事件重建。对称轨迹是几何示意，倒放读取旧采样，不能据此断言换位后的胜负 |
| 个人与团队、枪法、道具 | 查交火次序、开枪时刻、伤害、投掷与队友同步情况 | 缺失记录与实际数值 0 分开处理。静态视线受网格版本限制 |
| 原有职业对比、意识训练 | 同类局面的后续窗口、先答后看、职业片段索引 | 原有答题信息边界保留。旧版命令行和独立查看器的入口见[历史导览](docs/archive.md) |

九张地图共整理 **242 个点位、113 条常规道具、27 套防守站位、41 套进攻配合**，另有 21 套默认控图和 21 套假打。资产层包含 24 张地图的碰撞网格和 16 张地图的雷达。地图有网格、有战术说明、有实战验证记录，这三件事分别统计。

## 怎样读一条分析

- **录像记录**　击杀、伤害、装备、投掷、下包、时间和位置采样有明确来源。先追到具体回合和 tick。
- **空间估计**　墙体、雷达、区域边界、烟区和角色姿态受补丁与采样间隔影响。选手屏幕实际看见了什么，还需结合更多画面。
- **战术解释**　「像是假打」或「可能是断后」需要交代证据和其他可能。队内语音与真实意图保留为未知。

例如，首位队友阵亡后 5 秒内没有完成补枪。先找下一名队友当时的位置，再看他从何时有机会接触同一名敌人。距离很近也可能隔着一堵墙。只有把这一层看清楚，才适合讨论下一次应当怎样跟进。

## 怎样运行源码

建议使用 Windows x64、Python 3.13、Git LFS 和 WebView2。以下命令在仓库根目录的 PowerShell 中执行。首次安装依赖需要网络。

```powershell
git lfs pull
Set-Location roundmind-collector
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-desktop.txt
.\.venv\Scripts\python.exe prepare_assets.py
.\.venv\Scripts\python.exe -m collector.desktop
```

下次可从仓库根目录运行 `Open-RoundMind.cmd --dev`。资源准备脚本从 P07 与 P02 归档补齐缺项，保留本机已有文件。桌面端在 127.0.0.1 的临时端口启动。便携包默认把分析缓存、日志和 WebView 配置存入同级 `local-data`。源码版默认使用本机应用数据目录，可用 `ROUNDMIND_HOME` 和 `ROUNDMIND_CACHE` 指定目录。请勿转发带有个人缓存的目录。

若要用浏览器开发，在上述子目录运行下行命令，访问 [本机工作台](http://127.0.0.1:8766/)。保留回环监听。核心分析、回放、地图和教练规则都可在本机运行。另行配置的外部 AI 与服务器脚本具有独立的数据去向。

```powershell
.\.venv\Scripts\python.exe -m uvicorn collector.analysis_web:app --host 127.0.0.1 --port 8766
```

## 开发者可以从哪里接入

| 目标 | 入口 |
| --- | --- |
| 导入、缓存、接口及回环检查 | [analysis_web.py](roundmind-collector/collector/analysis_web.py) · [desktop.py](roundmind-collector/collector/desktop.py) |
| 录像解析、逐回合采样与开枪事件 | [demo.py](roundmind-collector/collector/demo.py) · [replay.py](roundmind-collector/collector/replay.py) |
| 单场报告、选手卡片、位置证据 | [教练路由](roundmind-collector/collector/coach/api.py) · [角色计算](roundmind-collector/collector/coach/roles.py) |
| 地图知识库、回合战术与区域查询 | [战术路由](roundmind-collector/collector/tactics/api.py) · [区域查询](roundmind-collector/collector/tactics/zones.py) · [字段约定](roundmind-collector/collector/tactics/maps/SCHEMA.md) |
| 复盘交互、三维相机、原创人物 | [面板](roundmind-collector/collector/coach_tactics.js) · [时间轴](roundmind-collector/collector/replay.js) · [场景](roundmind-collector/collector/replay3d.mjs) |

先从 `GET /api/matches` 取得本机比赛 ID。完整报告使用 `GET /api/analysis/{id}/coach`，只看某人阵亡证据用 `GET /api/analysis/{id}/coach/cards?player={player_id}`。回合筛选示例见 [TACTICS.md](roundmind-collector/TACTICS.md)。同一份录像的解析会复用内容摘要，回放按回合读取。区域匹配先用空间网格缩小候选范围，再做边界判断。重复位置的查询结果有容量上限。

## 本轮验收记录

本机用 6 份录像重新解析 110 个回合、677 次击杀。Mirage、Inferno、Dust2 的 6 场录像各有 10 名选手，比赛概览、教练报告和战术接口共 18 次请求均返回 200。该结果覆盖这批样本，无法代表全部版本的录像或职业级判断准确率。

| 环节 | 可复核结果 |
| --- | --- |
| 战术时间轴，Mirage 9 回合 | 三次中位数由 3.6702 秒降至 0.4971 秒 |
| 战术时间轴，Inferno 23 回合 | 三次中位数由 16.3708 秒降至 1.9252 秒 |
| 内容一致性 | 6 场录像优化前后的同一口径战术结果逐场比对一致 |
| 浏览器流程 | 390 像素窄屏检查、打开比赛、选手诊断、证据定位、3D 跟随、轨迹对照、九图列表 |
| Windows 便携版 | 解压后启动原生 WebView，Mirage 9 回合、10 名选手，9 个回合均可读回放 |

计时从读取已有回放压缩包开始，包含生成完整战术时间轴，排除首次解析和最终 JSON 序列化。硬件、数据量及缓存状态会影响耗时。随仓库 P02 自带的历史验收清单只有两条，应用的地图资源页按本机清单显示，与本轮 6 场开发验证分开计算。

本轮 Python 测试 103 项通过，缺少科隆决赛三张原始录像，跳过对应的 3 项。Node.js 人物与视角效果测试 21 项通过。

在 `roundmind-collector` 目录运行以下检查。职业录像由测试者本地提供，缺少时相关用例会跳过。界面测试需本机有 Chrome、已启动 8766 服务，且导入过上面的 9 回合样本。

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q -rs
node --test tests/avatar.test.mjs ../RoundMind-Inferno/tests/pov-effects.test.mjs
node tests/studio-smoke.mjs 8766
```

## 仓库沿革与署名

本次桌面版的作品署名为启豪，独立研究的定理作者为 Yunchao Ma。公开项目仅交付可独立运行的复盘功能。原有作者、引用资料和第三方组件各自保留原有署名及许可。完整产品请从 [opt/integrated](https://github.com/xiqwa/roundmind/tree/opt/integrated) 获取。

[历史导览](docs/archive.md) 按 P01 至 P12 整理了旧代码、数据、训练、职业对照、查看器和验收记录。下面保留早期 README 作为历史资料。版本、入口和已验证范围以本页上半部分为准。

---

## 早期项目说明


**上传你的 Demo，对上职业选手的同类时刻，看差异在哪。**

RoundMind 读 CS2 的 `.dem` 录像，找出回合里最要命的时刻：首位队友阵亡、下包、只剩自己。把你自己的录像和职业比赛的录像一起交给它，它会给你的每个时刻配上最相似的职业局面，并排摆出两边之后 6 秒各做了什么、当时画面有没有受闪或被烟挡住。然后一条一条核对：哪些是录像里的记录，哪些是 3D 近似，哪些只是推断。

想自己先判断再看答案，也可以切到训练模式：只给你那名选手当时有理由知道的事，你先选，再揭晓。

[![RoundMind 宣传片](promo/poster.jpg)](promo/RoundMind-promo.mp4)

宣传片 56 秒：[promo/RoundMind-promo.mp4](promo/RoundMind-promo.mp4)。画面用 Blender 渲染，配音是 Kokoro 开源模型的合成声音，配乐由 [promo/music.py](promo/music.py) 用代码合成。

它不替选手编内心戏，不猜队内语音，也不拿回合输赢给决定打分。

```text
 .dem 录像 ──▶ 回合与事件解析 ──▶ 暂停时刻（首位队友阵亡 / 下包 / 只剩自己）
                                     │
            ┌────────────────────────┼─────────────────────────┐
            ▼                        ▼                         ▼
      题面（只含本人与          答后复盘（队友各自的        3D 查看器
      己方雷达可知信息）        受闪、烟雾遮挡、后续路线）   （同一 tick 的第一人称）
```

## 三样东西

| | 是什么 | 入口 |
| --- | --- | --- |
| **对比与训练** | 单文件离线 HTML。我的时刻对上职业时刻，另有战术库和先答后看的训练题。电脑和手机都能用 | `roundmind-collector/awareness.py` |
| **3D Demo 查看器** | Inferno 的三维回放：第一人称、体积烟雾、闪光、燃烧、枪火。训练题答完可以一键跳到同一 tick | `RoundMind-Inferno/Open-Inferno.cmd` |
| **桌面分析** | 个人数据、道具实验室、2D 复盘、枪法与对枪 | `Open-RoundMind.cmd` |

## 和职业对比

```powershell
python -u roundmind-collector/awareness.py --mine 我的比赛.dem 职业1.dem 职业2.dem -o RoundMind-Compare.html
```

`--mine` 后面是你自己的录像，可以给多份。其余录像当职业参照。`--player 名字` 只保留你自己那名选手。

- **怎么配对**：必须同地图、同阵营、同触发条件。再按所在区域、双方人数、回合时间、队友分布和血量打分，每个时刻最多配 3 个职业时刻，并列出相同点和不同点。分数不够就如实写没有足够相似的职业局面。
- **并排看什么**：两边的站位、队友分布、之后 6 秒逐秒去了哪、移动了多少、暂停时有没有受闪、画面有没有被烟挡住。
- **我的画像**：按地图、阵营、触发条件汇总，你和配上的职业时刻各自留守了几次、6 秒移动的中位数、有队友同区的次数、受闪的次数。每组都标样本数。
- **不评对错**：样本很少，只描述这几份录像，不代表职业的普遍做法。页面只写“你留在原地，三个相似的职业时刻里有两个换了区域”这类记录。

实测：一份 9 回合的路人 Mirage 录像，对两份职业 Mirage（B8 × Vitality、9z × PARIVISION），110 个时刻里 108 个配上了职业局面。

## 视角影响与训练：这一版新做的

**个人视角影响。** 同一时刻、同一个地名里的两名队员，画面可以完全不同。现在每张视角卡在答后都会给出：

- **受闪记录**：本人前后 3 秒，以及己方每名队员在暂停那一刻的受闪区间。重叠取最大不相加，区间左闭右开，同 tick 的事件标明排不出先后。
- **烟雾遮挡**：复用查看器的烟雾扩散、地图碰撞和相机，对每名选手的视锥做 135 条视线采样。区分五层：烟存在、烟在视野方向、烟在场景表面之前（不是墙后烟）、画面受影响、以及我们不下结论的那一层，决策是否受影响。
- **缺数据就说缺**：没有碰撞网格的地图写“无法核实场景遮挡”，没有受闪来源写“无可用记录”，不会悄悄填成 0。

**信息边界写在代码里。** 题面由 `prompt_card` 和 `pov.prompt_map` 生成，只读本人与己方在暂停及之前的信息。队友的私人受闪状态、烟雾结束时刻、后续路线、对手坐标都在另一个结构里，揭晓后才写进页面。测试会改掉对手轨迹和未来帧，断言题面逐字不变。

**先做透的两道题**（9z × PARIVISION，Inferno）：

| 回合与 tick | 你是谁 | 这道题在问什么 | 记录显示 |
| --- | --- | --- | --- |
| R9 · 83545 | Jame | 雷达上队友还在香蕉道，我能不能依赖他的信息 | Jame 本回合无受闪记录。xiELO 的受闪区间还剩约 1.06 秒。Jame 视野方向有一颗烟，3D 估算它在墙后 |
| R14 · 142978 | Jame / xiELO | 同区四人，同一颗闪，我能默认队友看到的和我一样吗 | 下包与 6 条受闪记录同 tick。己方四人时长约 3.42、0.98、0.94、0.79 秒。xiELO 的中心视线同时被烟遮住，Jame 的没有 |

这两道题各带三个可信选择，每个都写了成立条件、代价、缺少的信息和什么迹象会让它改判。

### 生成报告

```powershell
python -m pip install -r roundmind-collector/requirements-analysis.txt
```

```powershell
python -u roundmind-collector/awareness.py demos/9z-vs-parivision-m2-inferno.dem -o RoundMind-Tactics.html
```

- 需要 Python 3.12 或更新、`demoparser2==0.42.1`。烟雾遮挡另需 Node 22 或更新，没有 Node 时该项显示为无法核实。
- `--no-pov` 跳过视角影响。`--viewer <SHA256前缀>=<录像名>` 给这场 Inferno 的每道题加答后 3D 入口。
- 精选题按录像的 SHA-256 精确匹配，只有交接时核对过的那几份文件会带人工批注。
- 录像本身不入库。从获准使用的来源取得后放到本地即可。

### 怎么验证

```powershell
node --test RoundMind-Inferno/tests/pov-effects.test.mjs
```

```powershell
python -m pytest roundmind-collector/tests/test_pov.py
```

第一条跑 16 项引擎测试：眼前烟、墙后烟、视野外、临近消散四种情况可区分，缺地图返回未知，受闪的四种边界。第二条跑信息边界和受闪口径；设置环境变量 `ROUNDMIND_INFERNO_DEM` 指向那份 Inferno 录像后，会再用真实数据复核下表。

| 回合与 tick | 真实录像里的记录 |
| --- | --- |
| R9 · 83545 | xiELO 自 83358 起 3.976 秒，区间到 83613，尚余约 1.06 秒 |
| R14 · 142978 | 6 条记录与暂停同 tick |
| R20 · 206659 | zweih 同时处于 206528–206736 与 206557–206803，取最大 |
| R3 · 22845 | dgt 的区间恰好结束，HUASOPEEK 尚余约 0.59 秒 |

这份 Inferno 录像共 291 条受闪事件（其中 290 条落在计分回合内）。295 张视角卡里有 25 张暂停时处于受闪区间，涉及 17 个暂停 tick，另有 7 张在此前一秒内刚结束。

### 证据分三层

| 层 | 例子 | 可信到什么程度 |
| --- | --- | --- |
| Demo 记录 | 位置、朝向、阵亡、下包、受闪时长、烟雾起止 | 录像里写着，可回到 tick 核对 |
| 3D 近似 | 烟是否在画面里、中心视线透射率、受影响的采样方向占比 | 用碰撞网格和烟雾模型估的，不是逐像素还原 |
| 战术推断 | 夹 B、回收转点、他可能在等队友 | 一种可能的解释，总会配一个替代解释 |

### 已知的边界

- **受闪事件不是每份录像都有。** B8 × Vitality 的 Mirage 录像有 89 次闪光爆开，却没有任何 `player_blind` 事件，这是录制差异，不是解析遗漏。此时改读逐帧属性 `flash_duration`。在同时带事件的 Inferno 录像上，这样推出的 291 条与事件逐条一致。报告里会标明来源。
- **烟雾遮挡和雷达底图支持 Inferno、Mirage、Dust2、Nuke。** 碰撞网格在 `RoundMind-Inferno/assets/de_*.mesh`。其他地图没有网格，显示无法核实。Nuke 只接了上层雷达图。
- **消散期偏保守。** 离线估算用平均噪声代替查看器里的动态噪声，烟快散的时候会算得比画面更不透明。看阶段和受影响占比，别只看中心透射率。
- **没计入** HE 炸洞、子弹穿烟、开镜视场。遮挡用碰撞网格，栏杆和薄物件上可能与渲染画面不同。
- **RED Canids × 9z（Nuke）和 MOUZ NXT × Ursa（Mirage）** 两份录像没有取到（HLTV 的人机验证需要本人操作），原来四份样本合计的 82 回合、276 个暂停、930 张卡尚未整体复核。这一轮实际跑过的是五份职业录像：9z × PARIVISION 的 Mirage、Inferno、Dust2，B8 × Vitality 的 Mirage、Dust2。
- **官方贴图包不入库。** `RoundMind-Inferno/assets/Inferno.rmin`（约 300 MB）要单独取，放好后在查看器地址后加 `official=1`。没有它时查看器显示碰撞网格预览。
- **精选题从 13 道变成 15 道。** 新增 R14 的 Jame 和 xiELO 两道。R9 Jame 那道换了问法。

---

## 桌面应用 · 历史验收版

历史构建使用过 `roundmind-collector/dist-verified/RoundMind.exe`。选择自己的 CS2 `.dem`，点击「开始分析」。桌面版默认在 `%LOCALAPPDATA%\RoundMind` 保存分析缓存、复盘笔记和训练状态。

服务器解析是独立入口。把 Demo 拖到 `Send-RoundMind-Server.cmd`，通过配置好的 SSH 通道解析，并把分析与回放缓存取回项目的 `data/analysis`。需要查看这份缓存时，按项目说明启动本地开发预览，再打开命令窗口显示的结果链接。

1. 选一名玩家，查看击杀、死亡、K/D、ADR、爆头率、首杀和首死。
2. 按武器、T/CT 和回合筛选，展开「武器击杀、伤害与命中部位」。开枪平均速度显示有记录的样本。
3. 点「查看回合时间轴」，或直接点首杀、首死、武器击杀数字，核对原始回合、tick、伤害和可用的事件坐标。
4. 在「道具实验室」选烟、闪、火、雷或诱饵，查看投掷次数、伤害和受闪。点「查看道具时间轴」，展开事件，再点「查看轨迹」查看录像采样的俯视路径。
5. 点「打开 2D 复盘」播放回合，也可以在击杀、伤害和道具事件里直接跳到对应 tick。查看最近的存活队友及高差，或核对队友回击和受闪记录。
6. 点「个人与队伍分析」查看 KAST、首杀转化、阵亡后回击和闪光配合。可按队伍、玩家、阵营和回合筛选，也可将阵亡按队友距离排序并跳回复盘。
7. 点「枪法与对枪复盘」看分枪型的开枪与伤害配对、分段首枪的移动速度、对敌伤害部位与交火先后。展开交火或首枪证据可跳到 2D 复盘。
8. 从一条敌方枪械击杀跳进复盘，点「分析静态遮挡」。查看队友到击杀者、其他敌人到阵亡者的静态射线和朝向夹角。
9. 在「道具实验室」点「多人道具配合」，展开闪后交火、双闪、烟火或双雷的证据。2D 复盘可切换道具图层，查看有记录的烟火生效区间和受闪玩家。
10. 在复盘的「画面」中切换 3D 自由观察、3D 跟随或重建玩家视角。跟随和玩家视角使用「关注玩家」的选择，沿用同一条时间轴。
11. 在敌方枪械击杀复盘中点「查找职业片段」。已授权的职业录像入库后，可按相似位置、枪械和回合条件打开对应的职业击杀。当前本机职业库为空，页面会显示状态。

双闪验证可用另一场本机 Inferno 缓存。该录像有 24 回合，包含四组满足当前规则的双闪，既有时段重叠也有空档。[打开双闪样例](http://127.0.0.1:8766/?match=b7d556564daf6086e117b00ba858ed2d7af5114928469080d06e9b6260da3d71)

| 位置 | 用途 |
| --- | --- |
| `Open-RoundMind.cmd` | 启动 Windows 桌面应用 |
| `Send-RoundMind-Server.cmd` | 把拖入的 Demo 交给私人服务器解析并取回缓存 |
| [roundmind-collector](roundmind-collector/README.md) | 当前项目、指标口径和测试说明；保留原有下载队列与 Windows 下载器 |
| `RoundMind_V4.2_整理/P02 Demo解析与统一数据底座/demos/test_demo.dem` | 真实 Mirage 样本，可用来试手动导入 |
| [RoundMind-Inferno](RoundMind-Inferno/README.md) | Inferno 三维回放：官方第一人称动画、体积烟雾、燃烧/闪光/HE/诱饵/C4 与枪火效果 |
| [reference/cs-lens](reference/cs-lens/README.md) | 旧原型、原报告样本、开源调研与 HLTV 取样记录 |

当前验证了 Inferno 和 Mirage。小镇样例有 307 次记录的道具投掷和 305 条带坐标的轨迹，23 回合均可 2D 复盘。阵亡复盘可分开核对静态遮挡与参考烟区。职业片段索引已接入，综合职业对标、精细道具效果、完整团队战术和 AI 教练仍在后续计划中。

长期沿用同一数据底座支持个人、五人团队、道具智能、3D/POV、职业数据及 AI 教练。地图适配和指标计算分开，先验证 Inferno，再扩展。职业对比和训练建议要能回到 Demo 的事件与 tick，并区分观测和推断。
