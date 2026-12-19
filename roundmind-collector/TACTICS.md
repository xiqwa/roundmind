# CS2 地图战术知识库与自动识别说明

本文档由 `collector/tactics/maps/<map>.json` 与 `<map>.geometry.json` 汇总生成，配合 `collector/tactics/` 自动策略识别与选手地图位置诊断模块使用。所有时间均指**冻结时间结束后的秒数**。

## 1. 地图池快照（2026 年 7 月 Premier S5）

地图轮换采用 [HLTV 报道的 S5 七图名单](https://www.hltv.org/news/44984/cache-replaces-overpass-in-active-duty-pool)。这里的 active_duty 与 reserve 只标示当时是否入选，供旧录像找图，不自动跟随赛事轮换。几何列描述项目文件的标注，未随库提供逐点测量日志。雷达估计不能用来判定视线或精确投掷角度。

| 地图 ID | 中文名 | 英文名 | 当季状态 | 几何标定依据 | 关键点位数 | 标准道具数 | 来源数 |
|---|---|---|---|---|---:|---:|---:|
| `de_mirage` | 荒漠迷城 | Mirage | 现役 (Active Duty) | 录像与网格近似 | 30 | 15 | 4 |
| `de_inferno` | 炼狱小镇 | Inferno | 现役 (Active Duty) | 录像与网格近似 | 33 | 14 | 4 |
| `de_dust2` | 炙热沙城 II | Dust2 | 现役 (Active Duty) | 录像与网格近似 | 30 | 14 | 4 |
| `de_nuke` | 核子危机 | Nuke | 现役 (Active Duty) | 网格与雷达近似 | 30 | 12 | 4 |
| `de_ancient` | 远古遗迹 | Ancient | 现役 (Active Duty) | radar_estimate | 24 | 11 | 4 |
| `de_anubis` | 阿努比斯 | Anubis | 现役 (Active Duty) | radar_estimate | 24 | 11 | 4 |
| `de_cache` | 死城之谜 | Cache | 现役 (Active Duty) | 雷达近似 | 24 | 12 | 4 |
| `de_overpass` | 死亡游乐园 | Overpass | 储备池 (Reserve) | 雷达近似 | 24 | 12 | 4 |
| `de_train` | 列车停放站 | Train | 储备池 (Reserve) | 雷达近似 | 23 | 12 | 4 |

## 2. 自动战术识别、选手地图职责与三层证据口径

### 三层证据与缺失诚实原则

| 证据层 | 代码字段 | 内容范围 | 边界与缺失处理 |
|---|---|---|---|
| 1. Demo 原始记录 | `evidence.demo_record` | tick、SteamID、世界坐标 `(x, y, z)`、`last_place_name`、道具起爆事件、受闪时长、C4 事件、冻结结束装备价值 | 缺坐标或旧缓存无道具表时显式标注 `缺采样/无法核实`，不静默填 `0` |
| 2. 3D/区域几何近似 | `evidence.geometry_approximation` | 坐标落入的导航多边形、高低层 Z 轴区间（如 Nuke `z = -495` 分层）、距标准道具落点锚点的平面/高度差 | 碰撞网格与多边形只能表达空间落位，不代表视线已清角 |
| 3. 战术推断 | `evidence.tactical_inference` | T 方进攻原型、CT 初始站位阵型、常规道具描点匹配、回防/保枪判定、选手地图位置与路线失误 | **每条推断均附 `confidence` 与 `alternative_hypothesis`（替代解释）**；不猜测语音指令，不以回合胜负倒推决策对错 |

### 回合战术分类口径

- **T 方七类策略原型（`t_strategy.archetype`）**：
  - `default`（默认控图）：前 10–32 秒多路分散控图、架枪拿首杀或交换默认道具，未形成单点集中爆弹即结束或由局部破点决定走向。
  - `rush`（快攻提速）：冻结结束后 22 秒内 3 名以上 T 快速突入同一包点（或 28 秒内完成下包），其他路线无展开。
  - `execute`（道具爆弹）：15 秒窗口内向目标包点投掷 ≥2 颗封锁烟/火/闪（优先匹配知识库 `standard_utility`），随后多人正面进点或下包。
  - `split`（多路夹击）：18 秒窗口内同时从正面主道与中路/连接（`mid_connector` / `ct_flank`）至少两条宏路线汇合攻入同一包点。
  - `fake`（假打转点）：先在非主攻包点投出 ≥2 颗进攻道具（且至多 1 人露面骚扰），至少间隔 4 秒后主力在另一包点进点/下包。
  - `contact_late`（晚点静摸/干拉接触）：44 秒后才在少烟（≤1 颗包点烟）条件下发起首次包点突破或深度交火。
  - `save`（T 保枪）：未下包、减员后存活队员撤离或远离包点直至回合时间耗尽。
- **CT 方防区与转点识别（`ct_setup`）**：读取冻结结束后 `+12s` 与 `+20s` 存活坐标汇总 `A-mid-B` 阵型（如 `2-1-2`、`3-1-1`），检测单点 ≥3 人重防堆叠（`stack`）、前 20 秒越过默认线的激进前压（`early_pushes`），以及对手包点爆弹/交火/下包触发后异区 CT 的启动延迟（`departure_latency_s`）与到位延迟（`arrival_latency_s`）。

### 选手地图位置职责与路线短板诊断（`player_roles`）

系统结合选手在当前地图的实际驻守防区、前 25 秒进攻路线、武器偏好、单摸距离与标准道具投掷记录，双侧归纳**职业角色**与**具体地图位置名称**：

| 阵营 | 职业角色分类 (`pro_role`) | 具体地图位置示例 |
|---|---|---|
| CT | `site_anchor`（死守主点人）、`star_rotator`（协防转点步枪手）、`awp_rotator`（主狙机动协防位）、`aggressive_space_taker`（前顶空间争抢手） | Mirage `中窗/中路架点位`、`拱门/连接协防转点人`、`B 区二楼/超市死守主点人`；Inferno `香蕉道争夺/反清手`、`大坑/包点死守主点人`；Dust2 `A 大道抢点手`、`B 区死守主点人` |
| T | `entry_rifler`（突破步枪手）、`lurker`（自由人/摸排断后位）、`pack_trader_rifler`（跟进补枪步枪手）、`support_utility_rifler`（道具辅助步枪手）、`awper`（进攻狙击手） | Mirage `A 坡/宫殿正面突破手`、`下水道/B 二楼自由人单摸`、`中路控图与夹击手`；Inferno `香蕉道正面争夺突破手`、`侧道/A 二楼摸排破点手` |

同时按 `[第 R 回合 · tick T (+Xs)]` 定位六类与地图路线直接相关的待核对现象（每条均附战术替代解释）：

| 诊断代码 | 中文名称 | 触发条件（可观测记录） | 默认附带的替代解释方向 |
|---|---|---|---|
| `ct_overpush_untraded_death` | CT 前压阵亡，5 秒内未见补枪 | 开局 24s 内越过防区前压至中前场/T 控区阵亡，且 5s 内无队友补枪交换 | 可能是预设双人反清战术但搭档闪光/对枪失利，非个人擅自前顶 |
| `t_dry_peek_without_utility` | 阵亡前未见对应烟闪记录 | 非纯 Eco 局在包点/咽喉口阵亡且未补枪，该区无在场 T 烟且前 3.5s 内无己方闪光掩护 | 可能是默认阶段静音慢摸偷抓 Timing，或道具已在此前争夺耗尽 |
| `lurker_late_desync_on_execute` | 自由人摸排与主力爆弹进点窗口脱节 | 主力在目标包点发起爆弹/快攻/夹击并阵亡 ≥2 人期间，远端单摸队员（距队友 ≥850 单位）进点前 3 秒至后 10 秒内无对敌伤害或击杀记录 | 可能是按指挥要求卡断后防绕后，或被敌方单人烟火拖住路线 |
| `t_isolated_untraded_death` | 队友距离较远 | 附近有道具记录，但阵亡时至少两名队友存活，最近者平面距离 ≥780 单位，5 秒内未被补枪 | 可能在另一侧牵制回防，距离不能证明无法接应 |
| `ct_slow_rotation_trigger` | CT 异区协防/回防启动偏慢 | 另一包点出现明确爆弹波次或下包且非保枪局时，异区存活 CT 超过 9s 才离开原防区 | 可能是防对手假打而按主点纪律留守卡断后，或等待队友汇合同步回防 |
| `team_flash_without_enemy_blind` | 队友受闪但未匹配到长时间敌方受闪 | 单颗闪光造成队友受闪 ≥1.2s，同时无任何敌方 ≥0.8s 受闪记录 | 可能是队友临时提前拉出撞上闪光，或敌方背身躲闪让出枪位 |

---

## 3. 如何核对位置倾向

先选阵营，再查 `t_role` / `ct_role` 的 `supporting_rounds` 和 `evidence.demo_record.events`。里边有回合、tick 与类型。几何区划与最近队友距离另存在 `geometry_approximation.samples`。一个回合也能触发候选标签，单回合会标记 `single_round`。`confidence` 是规则支持度，每多一个不同的支持回合增加 0.1，起点 0.25，上限 0.85。它未经过概率校准。没有证据时为 null。短板提示的固定分值只表示规则提示，不能用来给选手排名。

- 进攻路线取开局约 14、22 秒的位置，防守看约 12、20 秒。只有本人有可用的区域记录才计入采样。路线按常去区域优先匹配。
- T 侧按顺序判断主狙、自由人、突破、道具辅助、跟进补枪。主狙要求至少三枪且 AWP 占比不低于 38%。距其他人至少 850 单位且不同区的分离回合达到采样回合的 30% 才考虑自由人。首战或早期关键区阵亡每回合最多计一次。一次反击即使换回两名队友也只算一次补枪。
- 没找到补枪或职责信号时显示证据不足。同一场的武器样本只使用筛选内的回合。远端路线提醒与回合输赢无关。

## 4. 九图复盘练习

各图开头列出一条可回到录像核对的问题。文末按用途列出报点、道具与打法资料。表中的阵型组合、战术意图、经济取舍和时间窗是本项目的练习假设，不能当作职业队使用频率、逐条引文或硬性标准。时间从冻结结束算起，出生位、武器和路线都会改变实际用时。原始数据见 [地图目录](collector/tactics/maps)。

### 荒漠迷城 `de_mirage`（Mirage）

**复盘问题**　封中窗后，第一名队员何时越过中路上段？再看第二名队员走连接还是小道，能否同时接触包点。

[查看地图数据](collector/tactics/maps/de_mirage.json) · [区域与道具坐标](collector/tactics/maps/de_mirage.geometry.json)

#### 防守分工练习

| 阵型 | 各区人数 | 关键站位 |
|---|---|---|
| 2-1-2 标准均衡站位 | A 2 · mid 1 · B 2 | Ticket、Stairs、SnipersNest、Catwalk、BombsiteB |
| 1-3-1 中路重兵控图阵型 | A 1 · mid 3 · B 1 | Ticket、SnipersNest、Connector、Catwalk、BombsiteB |
| 3-1-1 A 区前压拿信息阵型 | A 3 · mid 1 · B 1 | TRamp、PalaceInterior、Jungle、SnipersNest、Shop |

#### 进攻路线与配套道具

| 类型 | 目标 | 路线 | 道具 |
|---|---|---|---|
| 1-3-1 标准中路压制默认 | 控图 | TopofMid、Underpass、Middle、TRamp、Apartments | VIP 狙击窗烟、中路过路保护烟、连接烟 |
| 2-1-2 两翼架枪慢摸默认 | 控图 | PalaceInterior、PalaceAlley、SideAlley、BackAlley、Apartments | VIP 狙击窗烟 |
| A 区经典三烟一线爆弹 | A | TRamp、PalaceInterior、Scaffolding | A 点警家/售票亭烟、A 楼梯烟、A 丛林/拱门烟、A 默认包位燃烧弹 |
| 中路转连接夹击 A 区 (Mid-to-A Split) | A | Connector、Middle、TRamp、PalaceInterior | VIP 狙击窗烟、B 小道封口烟、A 点警家/售票亭烟 |
| A 斜坡协同二楼提速快攻 | A | TRamp、PalaceInterior | A 点警家/售票亭烟 |
| B 公寓标准封超市/拱门爆弹 | B | Apartments、Truck | B 超市窗口烟、B 超市门烟、B 小拱门烟、B 长椅清角火 |
| B 小道协同公寓双路夹击 (Cat-to-B Split) | B | Catwalk、Ladder、Apartments | VIP 狙击窗烟、连接烟、B 超市窗口烟 |
| B 公寓五人Rush提速 | B | BackAlley、Apartments、Truck | B 长椅清角火 |

#### 道具落区参考

| 阵营 | 道具 | 出手区域 | 目标区域 |
|---|---|---|---|
| T | VIP 狙击窗烟 | TSpawn、SideAlley、BackAlley、TopofMid | SnipersNest |
| T | 中路过路保护烟 | TSpawn、SideAlley | TopofMid |
| T | 连接烟 | TSpawn、TopofMid、Underpass、SideAlley | Connector |
| T | B 小道封口烟 | TopofMid、Middle、TSpawn | Catwalk |
| T | A 点警家/售票亭烟 | TSpawn、PalaceAlley、TRamp | Ticket |
| T | A 楼梯烟 | TRamp、PalaceAlley、TSpawn、Middle | Stairs |
| T | A 丛林/拱门烟 | TRamp、PalaceAlley、TSpawn、TopofMid | Jungle |
| T | A 默认包位燃烧弹 | TRamp、Scaffolding、CTSpawn、Jungle | DefaultA |
| CT | CT 防守封 A 二楼口烟 | CTSpawn、Ticket、BombsiteA、Stairs、Jungle | PalaceInterior |
| CT | CT 防守封 A 斜坡烟 | CTSpawn、Ticket、BombsiteA、Stairs | TRamp |
| CT | CT 防守封 B 公寓深烟 | BombsiteB、Shop、Catwalk、Truck | Apartments |
| T | B 超市窗口烟 | BackAlley、Apartments | Shop |
| T | B 超市门烟 | BackAlley、Apartments | Shop |
| T | B 小拱门烟 | BackAlley、Apartments、TopofMid | BombsiteB |
| T | B 长椅清角火 | Apartments、Truck、BombsiteB | Bench |

#### 路线计时练习

| 参考路线 | 阵营 | 参考秒数 |
|---|---|---:|
| CTSpawn → SnipersNest | CT | ≈ 6.17 |
| TSpawn → TopofMid | T | ≈ 6.25 |
| TSpawn → BombsiteA | T | ≈ 14.66 |
| TSpawn → BombsiteB | T | ≈ 16.48 |
| CTSpawn → Underpass | CT | ≈ 7.5 |
| BombsiteB → BombsiteA | CT | ≈ 11.5 |

- **假打与转点练习**　A 区远点三烟假打转攻 B 公寓、B 公寓逼道具假打转连接/A 斜坡
- **参考资料**　[报点 · Total CS](https://totalcsgo.com/callouts/mirage) · [道具 · CSNADES](https://csnades.gg/mirage) · [打法 · MetaBot](https://metabot.gg/en/cs2/guides/cs2-mirage-guide)

### 炼狱小镇 `de_inferno`（Inferno）

**复盘问题**　看香蕉道交完第一轮烟火后，哪名 CT 留守、哪名转去 A。用第一次转身和到达时间核对队友能否等到支援。

[查看地图数据](collector/tactics/maps/de_inferno.json) · [区域与道具坐标](collector/tactics/maps/de_inferno.geometry.json)

#### 防守分工练习

| 阵型 | 各区人数 | 关键站位 |
|---|---|---|
| 2B-3A 开局双人抢香蕉道转标准防守 | A 2 · mid 1 · B 2 | Car、BombsiteB、TopofMid、Quad、Pit |
| 3B 开局三人重夺香蕉道控制权 | A 2 · mid 0 · B 3 | Banana、Ruins、BombsiteA、Pit |
| 4A-1B 放香蕉道重防 A 区铁桶阵 | A 3 · mid 1 · B 1 | Coffins、Arch、TopofMid、Balcony、Pit |

#### 进攻路线与配套道具

| 类型 | 目标 | 路线 | 道具 |
|---|---|---|---|
| 3+2 香蕉道反清控图默认 | 控图 | TRamp、Banana、Car、SecondMid、Apartments | 香蕉道车位/木桶反清火、香蕉道沙袋火 |
| 侧道—二楼—锅炉房慢蚕食默认 | 控图 | SecondMid、BackAlley、Apartments、Boiler、Middle | A 长/拱门口封锁烟 |
| B 区标准警家+棺材双烟爆弹 | B | Banana、Car、Sandbags | B 点警家/教堂口烟、B 点棺材烟、B 点三箱燃烧弹 |
| B 区开局灭火硬冲香蕉道快攻 | B | TRamp、Banana、Car | 香蕉道车位/木桶反清火、B 点警家/教堂口烟 |
| 拱门穿警家夹击 B 区 (Arch-to-B Wrap) | B | Arch、CTSpawn、Ruins、Banana | A 点摩托/书房外烟、B 点棺材烟 |
| A 短马棚协同二楼阳台双路夹击 | A | TopofMid、Quad、Apartments、Balcony | A 长/拱门口封锁烟、A 点摩托/书房外烟、A 大坑清角燃烧弹 |
| A 区封摩托+隔断大坑爆弹下包 | A | TopofMid、Quad、Apartments | A 点摩托/书房外烟、A 大坑清角燃烧弹 |
| 二楼协同锅炉房中路闪提速冲 A | A | Middle、Boiler、Apartments、Balcony | A 点摩托/书房外烟 |

#### 道具落区参考

| 阵营 | 道具 | 出手区域 | 目标区域 |
|---|---|---|---|
| T | 香蕉道车位/木桶反清火 | Banana、TRamp、LowerMid | Car |
| T | 香蕉道沙袋火 | Banana、Car | Sandbags |
| T | B 点警家/教堂口烟 | Banana、Car、TRamp、Middle | Ruins |
| T | B 点棺材烟 | Banana、Car、TRamp | Coffins |
| T | B 点三箱燃烧弹 | Banana、Car、Sandbags | Newbox |
| CT | CT 防守石板/B 入口封口烟 | BombsiteB、Coffins、Ruins、CTSpawn | BombsiteB |
| CT | CT 香蕉道底深烟 | CTSpawn、Ruins、BombsiteB、Banana | Banana |
| CT | CT 香蕉道中下段开局拦路火 | Banana、Car、BombsiteB、Ruins | Banana |
| CT | CT 香蕉道过墙反清瞬爆闪 | BombsiteB、Ruins、Car | Banana |
| CT | CT 中路顶封口烟 | BombsiteA、Arch、Quad、TopofMid | TopofMid |
| T | A 长/拱门口封锁烟 | Middle、SecondMid、TopofMid | TopofMid |
| T | A 点摩托/书房外烟 | Middle、SecondMid、TopofMid | Moto |
| CT | CT 二楼阳台口防守烟 | Pit、Graveyard、BombsiteA、Quad | Balcony |
| T | A 大坑清角燃烧弹 | TopofMid、Quad、Apartments、Balcony | Pit |

#### 路线计时练习

| 参考路线 | 阵营 | 参考秒数 |
|---|---|---:|
| TSpawn → Banana | T | ≈ 8.48 |
| CTSpawn → TopofMid | CT | ≈ 5.75 |
| CTSpawn → Balcony | CT | ≈ 11.25 |
| Arch → BombsiteB | CT | ≈ 6.5 |

- **假打与转点练习**　香蕉道逼出警家+棺材双烟假打转攻 A 区、中路封拱门/摩托烟假打转攻香蕉道
- **参考资料**　[报点 · Total CS](https://totalcsgo.com/callouts/inferno) · [道具 · CSNADES](https://csnades.gg/inferno) · [打法 · Bo3.gg](https://bo3.gg/articles/cs2-inferno-map-guide)

### 炙热沙城 II `de_dust2`（Dust 2）

**复盘问题**　分别标记 A 大、中路、B 洞首次接触。若 B 洞提速，核对洞口烟闪的起爆与第一人出洞的先后。

[查看地图数据](collector/tactics/maps/de_dust2.json) · [区域与道具坐标](collector/tactics/maps/de_dust2.geometry.json)

#### 防守分工练习

| 阵型 | 各区人数 | 关键站位 |
|---|---|---|
| 3-1-1 开局重兵抢 A 大道标准阵型 | A 3 · mid 1 · B 1 | LongA、CarA、ShortStairs、MidDoors、BombsiteB |
| 2-1-2 放 A 大稳守平台与小道均衡阵型 | A 2 · mid 1 · B 2 | BombsiteA、ShortStairs、MidDoors、Hole、BombsiteB |
| 1-2-2 小道前顶配合中门双人锁中阵型 | A 1 · mid 2 · B 2 | BombsiteA、Catwalk、MidDoors、LowerTunnel、BombsiteB |

#### 进攻路线与配套道具

| 类型 | 目标 | 路线 | 道具 |
|---|---|---|---|
| 2-2-1 抢 A 大协同中路 Xbox 控图默认 | 控图 | OutsideLong、LongDoors、Blue、LowerTunnel、Catwalk、OutsideTunnel | 中路 Xbox 过点烟、A 大拐角封锁烟 |
| 1-3-1 暗道控中压迫中门默认 | 控图 | OutsideLong、UpperTunnel、TunnelStairs、LowerTunnel、Middle | 中路 Xbox 过点烟、中门封锁烟 |
| A 大道协同 A 小道经典双路夹击 | A | LongA、UnderA、ARamp、Catwalk、ShortStairs、ExtendedA | 中路 Xbox 过点烟、A 大过点烟、A 车清角燃烧弹 |
| A 小道单路爆弹上平台 | A | Catwalk、ShortStairs、ExtendedA | 中路 Xbox 过点烟、A 大过点烟 |
| 按最佳出生身位全员抢 A 大快攻 | A | OutsideLong、LongDoors、Blue、LongA | A 大拐角封锁烟、A 大过点烟 |
| 中路出中门夹击 B 区 (Mid-to-B Split) | B | Middle、MidDoors、BDoors、Hole、UpperTunnel | 中路 Xbox 过点烟、中路夹 B 封警家桥洞烟、出中门瞬爆反清闪 |
| B 一层封门窗标准爆弹 | B | UpperTunnel | B 门封锁烟、B 狗洞/窗口烟 |
| B 一层通道五人极限快攻 | B | TRamp、OutsideTunnel、UpperTunnel | B 门封锁烟 |

#### 道具落区参考

| 阵营 | 道具 | 出手区域 | 目标区域 |
|---|---|---|---|
| T | 中路 Xbox 过点烟 | TSpawn、TopofMid、OutsideLong、LowerTunnel | Xbox |
| T | 中门封锁烟 | TopofMid、Middle、LowerTunnel、Catwalk | MidDoors |
| T | 中路夹 B 封警家桥洞烟 | Middle、Xbox、LowerTunnel、MidDoors | CTSpawn |
| CT | CT 防守封 A 门深烟 | LongA、CarA、UnderA、CTSpawn | LongDoors |
| T | A 大拐角封锁烟 | OutsideLong、TSpawn、LongDoors | LongA |
| CT | CT A 门/蓝箱前拦路火 | LongA、OutsideLong、LongDoors | LongDoors |
| T | 出中门瞬爆反清闪 | LowerTunnel、Middle、Catwalk | MidDoors |
| T | A 大过点烟 | LongA、Pit、Blue | UnderA |
| T | A 车清角燃烧弹 | LongA、Catwalk、ShortStairs | CarA |
| CT | CT A 小道楼梯封口烟 | BombsiteA、ExtendedA、UnderA、Catwalk | ShortStairs |
| CT | CT A 小道拦路燃烧弹 | BombsiteA、ExtendedA、UnderA、CTSpawn | ShortStairs |
| CT | CT 防守封 B 一层洞口烟 | BombsiteB、BDoors、MidDoors | UpperTunnel |
| T | B 门封锁烟 | UpperTunnel、OutsideTunnel、MidDoors | BDoors |
| T | B 狗洞/窗口烟 | UpperTunnel、OutsideTunnel、TSpawn | Hole |

#### 路线计时练习

| 参考路线 | 阵营 | 参考秒数 |
|---|---|---:|
| TSpawn → LongDoors | T | ≈ 6.0 |
| TSpawn → BombsiteB | T | ≈ 13.75 |
| CTSpawn → Catwalk | CT | ≈ 8.25 |
| BombsiteA → BombsiteB | CT | ≈ 9.5 |

- **假打与转点练习**　封警家烟佯装中路夹 B 实转小道上 A、A 大过点烟假打牵制转 B 洞提速
- **参考资料**　[报点 · Total CS](https://totalcsgo.com/callouts/dust2) · [道具 · CSNADES](https://csnades.gg/dust2) · [打法 · Bo3.gg](https://bo3.gg/articles/dust2-guide)

### 核子危机 `de_nuke`（Nuke）

**复盘问题**　从外场 CT 的第一颗火开始看。T 下 Secret 后，再切回防守队员确认上下层与补防路径，平面重合不代表能互相看见。

[查看地图数据](collector/tactics/maps/de_nuke.json) · [区域与道具坐标](collector/tactics/maps/de_nuke.geometry.json)

#### 防守分工练习

| 阵型 | 各区人数 | 关键站位 |
|---|---|---|
| 2A-1外场-1斜坡-1高台机动（职业标准 2-1-2 变形） | A 2 · mid 1 · B 1 · CT 1 | HutRoof、Heaven、Garage、Ramp、Mini |
| 双外场重防（车库狙 + 正门/红箱步枪联动） | A 2 · mid 2 · B 1 | Garage、RedBox、Heaven、BombsiteA、Ramp |
| 开局反清大厅/炸铁门前压阵型 | A 3 · mid 1 · B 1 | Squeaky、Hut、Heaven、Garage、Ramp |

#### 进攻路线与配套道具

| 类型 | 目标 | 路线 | 道具 |
|---|---|---|---|
| 外场一线烟控图默认 | 控图 | Outside、Silo、Secret、Lobby、Control | 外场一线烟（近点烟）、外场一线烟（远点 K1 过点烟）、外场车库烟 |
| 大厅+控制室慢摸压迫斜坡默认 | 控图 | Lobby、Trophy、Control、Roof | 天窗烧小屋顶火 |
| 屋顶天窗控温 + 内外场双线默认 | 控图 | Roof、Silo、Lobby、Control | 外场车库烟、屋顶天窗爆弹高闪 |
| A 区大厅+铁门+屋顶天窗同步爆弹 | A | Hut、Squeaky、Roof | A 区高台烟（三楼烟）、A 区正门烟、天窗烧小屋顶火、A 包点罐顶/包后火、屋顶天窗爆弹高闪 |
| 外场一线烟快下 K1（Secret）提速打 B | B | Outside、Secret、Tunnels、Decon | 外场一线烟（近点烟）、外场一线烟（远点 K1 过点烟）、地下消毒间/活门烟、B 点死角（黑角）燃烧弹 |
| 铁门提速跳通风管（Vent Dive）奇袭 B 区 | B | Lobby、Squeaky、Vents | 屋顶天窗爆弹高闪、B 点死角（黑角）燃烧弹 |
| 斜坡+地下通道双路夹击 B 区 | B | Control、Ramp、Tunnels、Decon | 外场车库烟、地下消毒间/活门烟、B 点死角（黑角）燃烧弹 |

#### 道具落区参考

| 阵营 | 道具 | 出手区域 | 目标区域 |
|---|---|---|---|
| T | 外场一线烟（近点烟） | TSpawn、Outside | Outside |
| T | 外场一线烟（远点 K1 过点烟） | TSpawn、Outside | Outside |
| T | 外场车库烟 | TSpawn、Outside | Garage |
| T | A 区高台烟（三楼烟） | Roof、Silo、Outside | Heaven |
| T | A 区正门烟 | Roof、Outside | Mini |
| T | 天窗烧小屋顶火 | Roof | HutRoof |
| T | A 包点罐顶/包后火 | Roof、Squeaky、Hut | BombsiteA |
| T | 屋顶天窗爆弹高闪 | Roof | BombsiteA |
| T | 地下消毒间/活门烟 | Tunnels、Secret | Decon |
| T | B 点死角（黑角）燃烧弹 | Ramp、Observation、Decon | Dark |
| CT | CT 外场开局阻断火 | Garage、Mini、Outside | Outside |
| CT | CT 开局炸铁门高爆手雷 | Heaven、BombsiteA、Mini | Squeaky |

#### 路线计时练习

| 参考路线 | 阵营 | 参考秒数 |
|---|---|---:|
| TSpawn → Outside | T | ≈ 5.0 |
| TSpawn → Ramp | T | ≈ 5.0 |
| TSpawn → Hut | T | ≈ 9.0 |
| TSpawn → Vents | T | ≈ 9.5 |
| TSpawn → Secret | T | ≈ 13.0 |

- **假打与转点练习**　外场一线烟假下 K1 转大厅爆弹打 A、A 区爆弹假打实则借烟跳管道下 B、控制室佯攻斜坡转外场夹正门/高台下
- **参考资料**　[报点 · Total CS](https://totalcsgo.com/callouts/nuke) · [道具 · CSNADES](https://csnades.gg/nuke) · [打法 · Refrag](https://refrag.gg/blog/cs2-101-how-to-play-outside-on-nuke-ct-side/)

### 远古遗迹 `de_ancient`（Ancient）

**复盘问题**　对比中路、甜甜圈与 A 厅三条时间线。中路突破若比正面早到，先查队友有没有被烟火拖住。

[查看地图数据](collector/tactics/maps/de_ancient.json) · [区域与道具坐标](collector/tactics/maps/de_ancient.geometry.json)

#### 防守分工练习

| 阵型 | 各区人数 | 关键站位 |
|---|---|---|
| 1A-2中路-2B 开局抢中路标准职业阵型 | A 1 · mid 2 · B 2 | BombsiteA、SideHall、RedRoom、SideEntrance、BombsiteB |
| 2A-1甜甜圈-2B 放中路稳守交叉阵型 | A 2 · mid 1 · B 2 | APlat、Temple、SideHall、SideEntrance、BLong |
| 1A-1中路-3B 开局重抢 B 小道/斜坡套餐 | A 1 · mid 1 · B 3 | BLane、Ramp、BombsiteB、SideHall、Alley |

#### 进攻路线与配套道具

| 类型 | 目标 | 路线 | 道具 |
|---|---|---|---|
| 出生瞬爆红房+甜甜圈烟抢中路默认 | 控图 | Elbow、Middle、Outside、Ruins | T 出生瞬爆中路红房烟、中路甜甜圈（Donut）封口烟 |
| B 遗迹+小道+黑屋道具消耗默认 | 控图 | Water、Ruins、Tunnel、BLane | B 黑屋（Cave）清点燃烧弹、中路封 B 黑屋口（Cheetah/Jaguar）烟 |
| 慢卡防前顶抓激进 CT 默认 | 控图 | Outside、Elbow、Water | T 出生瞬爆中路红房烟 |
| A 区三烟标准爆弹（神庙+CT 巷+甜甜圈） | A | Outside、MainHall | A 区神庙烟、A 区 CT 巷（警家路）烟、A 区甜甜圈内口爆弹烟 |
| 中路甜甜圈 + A 厅双路夹击 A 区 | A | Middle、SideHall、MainHall | T 出生瞬爆中路红房烟、中路封 B 黑屋口（Cheetah/Jaguar）烟、A 区神庙烟、A 区 CT 巷（警家路）烟 |
| B 区一道+二道双烟夹击（斜坡+小道/黑屋） | B | Ruins、Ramp、BLane、SideEntrance | B 区一道（远道）烟、B 区二道（近道）烟、B 黑屋（Cave）清点燃烧弹 |
| 开局提速硬冲 B 斜坡（Fast B Rush） | B | Water、Ruins、Ramp | B 区二道（近道）烟、B 黑屋（Cave）清点燃烧弹 |

#### 道具落区参考

| 阵营 | 道具 | 出手区域 | 目标区域 |
|---|---|---|---|
| T | T 出生瞬爆中路红房烟 | TSpawn | RedRoom |
| T | 中路甜甜圈（Donut）封口烟 | TSpawn、Elbow、Middle | SideHall |
| T | 中路封 B 黑屋口（Cheetah/Jaguar）烟 | TSpawn、Middle | SideEntrance |
| T | A 区神庙烟 | Outside、MainHall | Temple |
| T | A 区 CT 巷（警家路）烟 | Outside、MainHall | Alley |
| T | A 区甜甜圈内口爆弹烟 | Outside、MainHall | SideHall |
| T | B 区一道（远道）烟 | Ruins、Water | BLong |
| T | B 区二道（近道）烟 | Ruins、Water | BShort |
| T | B 黑屋（Cave）清点燃烧弹 | Ruins、Tunnel、BLane | SideEntrance |
| CT | CT 出生瞬爆中路拐角（Elbow）阻断烟 | CTSpawn | Elbow |
| CT | CT 开局 B 斜坡/二道门防提速火 | BombsiteB、SideEntrance、BLane | Ramp |

#### 路线计时练习

| 参考路线 | 阵营 | 参考秒数 |
|---|---|---:|
| TSpawn → RedRoom | T | ≈ 5.5 |
| TSpawn → MainHall | T | ≈ 5.0 |
| TSpawn → Ruins | T | ≈ 5.0 |
| TSpawn → Middle | T | ≈ 9.5 |
| CTSpawn → BombsiteB | CT | ≈ 7.5 |

- **假打与转点练习**　A 区外侧给满三烟假打转水池快攻 B 区、B 遗迹给一道/二道烟佯攻转中路甜甜圈打 A、开局双中路瞬爆烟吸引注意力实则四人rush B
- **参考资料**　[报点 · Total CS](https://totalcsgo.com/callouts/ancient) · [道具 · CSNADES](https://csnades.gg/ancient) · [打法 · MetaBot](https://metabot.gg/en/cs2/guides/cs2-ancient-guide)

### 阿努比斯 `de_anubis`（Anubis）

**复盘问题**　先定位水下与中桥的首次接触，再看 B 外队员是否在同一窗口进点。两条路线走过同一块区域不等于完成夹击。

[查看地图数据](collector/tactics/maps/de_anubis.json) · [区域与道具坐标](collector/tactics/maps/de_anubis.geometry.json)

#### 防守分工练习

| 阵型 | 各区人数 | 关键站位 |
|---|---|---|
| 2A-1中路-2B 均衡控图标准阵型 | A 2 · mid 1 · B 2 | Walkway、Heaven、MidDoors、Connector、BPillar |
| 1A-2中水-2B 开局利用新双门落水抢河道阵型 | A 1 · mid 2 · B 2 | Heaven、Canal、SnipersNest、Connector、BombsiteB |
| 1A-1中窗-3B 重防 B 区与 E-Box 天窗联动阵型 | A 1 · mid 1 · B 3 | OutsideLong、BackofB、Connector、SnipersNest、APillar |

#### 进攻路线与配套道具

| 类型 | 目标 | 路线 | 道具 |
|---|---|---|---|
| 出生瞬爆封连接+中窗烟抢占水下河道默认 | 控图 | Middle、Canal、Water、Ruins | T 出生瞬爆 B 水下连接（E-Box）封口烟、T 出生瞬爆中窗（House）烟、水下河道反清过顶闪 |
| 石桥强控中门压迫中窗/相机房默认 | 控图 | Middle、Bridge、Water | T 出生瞬爆中窗（House）烟、水下河道反清过顶闪 |
| 1-3-1 慢控防抢水与防前顶默认 | 控图 | Middle、Alley、Ruins、Water | T 出生瞬爆中窗（House）烟 |
| B 大道 + 水下连接（E-Box）双路夹击 B 区 | B | OutsideLong、Canal、Connector | B 区神庙（侧殿 Temple）烟、B 区警家路（CT Street）烟、E-Box 顶部天窗烧 B 后点死角火 |
| A 厅标准双烟爆弹（高台烟+相机房烟+烧新平台） | A | Water、Main | A 区高台（二楼）烟、A 连接（相机房 Camera）烟、A 平台新箱位/脚手架主柱清点燃烧弹 |
| 中路/水下破相机房 + A 厅双路夹击 A 区 | A | Bridge、Canal、AConnector、Main | T 出生瞬爆中窗（House）烟、A 区高台（二楼）烟、A 平台新箱位/脚手架主柱清点燃烧弹 |
| 开局提速强冲 B 大道（Fast B Main Rush） | B | Alley、Ruins、OutsideLong | B 区警家路（CT Street）烟、T 出生瞬爆 B 水下连接（E-Box）封口烟 |

#### 道具落区参考

| 阵营 | 道具 | 出手区域 | 目标区域 |
|---|---|---|---|
| T | T 出生瞬爆中窗（House）烟 | TSpawn、Middle | SnipersNest |
| T | T 出生瞬爆 B 水下连接（E-Box）封口烟 | TSpawn、Canal | Connector |
| T | 水下河道反清过顶闪 | Middle、Bridge、Water | Canal |
| T | A 区高台（二楼）烟 | Water、Main | Heaven |
| T | A 连接（相机房 Camera）烟 | Water、Main | AConnector |
| T | A 平台新箱位/脚手架主柱清点燃烧弹 | Main、Water | Walkway |
| T | B 区神庙（侧殿 Temple）烟 | Ruins、OutsideLong | PalaceInterior |
| T | B 区警家路（CT Street）烟 | Ruins、OutsideLong | Street |
| T | E-Box 顶部天窗烧 B 后点死角火 | Connector、OutsideLong | BackofB |
| CT | CT 出生瞬爆 A 外水路楼梯烟 | CTSpawn | Water |
| CT | CT 石桥/中路前庭阻断燃烧弹 | MidDoors、SnipersNest | Bridge |

#### 路线计时练习

| 参考路线 | 阵营 | 参考秒数 |
|---|---|---:|
| TSpawn → Water | T | ≈ 5.5 |
| TSpawn → OutsideLong | T | ≈ 5.5 |
| TSpawn → Bridge | T | ≈ 9.0 |
| CTSpawn → BombsiteB | CT | ≈ 5.0 |
| CTSpawn → Walkway | CT | ≈ 10.0 |

- **假打与转点练习**　B 遗迹爆神庙+警家烟假打转水下快攻 A 区、A 外水路给高台+相机烟佯攻转 E-Box 夹 B、石桥双门猛烈交道具假夹 A 实则转遗迹爆弹打 B
- **参考资料**　[报点 · Total CS](https://totalcsgo.com/callouts/anubis) · [道具 · CSNADES](https://csnades.gg/anubis) · [打法 · MetaBot](https://metabot.gg/en/cs2/guides/cs2-anubis-guide)

### 死城之谜 `de_cache`（Cache）

**复盘问题**　T 从车库控制中路后，核对走高速上 A 或通风管去 B 的时点，再看正面是否已经进点。

[查看地图数据](collector/tactics/maps/de_cache.json) · [区域与道具坐标](collector/tactics/maps/de_cache.geometry.json)

#### 防守分工练习

| 阵型 | 各区人数 | 关键站位 |
|---|---|---|
| 2-1-2 标准均衡站位 | A 2 · mid 1 · B 2 | Forklift、Highway、ZConnector、Checkers、BombsiteB |
| 1-3-1 强争中路站位 | A 1 · mid 3 · B 1 | Quad、WhiteBox、Highway、ZConnector、BHeaven |
| 3-1-1 A 厅反清套餐 | A 3 · mid 1 · B 1 | AMain、Squeaky、ZConnector、BombsiteB |

#### 进攻路线与配套道具

| 类型 | 目标 | 路线 | 道具 |
|---|---|---|---|
| 1-3-1 中路主控默认 | 控图 | Garage、Boost、AMain、BHalls | Z 连接烟、白箱燃烧弹、中路出车库高空闪 |
| 2-1-2 控图抓前顶默认 | 控图 | ALong、Squeaky、Garage、BHalls、Sunroom | A 小道封烟、B 包点死角燃烧弹 |
| 中路转小道夹 A | A | Highway、AMain、Squeaky | Z 连接烟、A 卡车过点烟、叉车燃烧弹、四联箱/NBK 燃烧弹 |
| A 厅蓝门正面爆弹 | A | AMain、Squeaky | A 卡车过点烟、A 小道封烟、叉车燃烧弹、四联箱/NBK 燃烧弹 |
| 通风管西洋棋室夹 B | B | Vent、BMain | Z 连接烟、B 二楼高台烟、B 一楼树房烟、B 包点死角燃烧弹 |
| B 区阳光房快爆 | B | BMain | B 二楼高台烟、B 一楼树房烟、B 包点死角燃烧弹 |

#### 道具落区参考

| 阵营 | 道具 | 出手区域 | 目标区域 |
|---|---|---|---|
| T | Z 连接烟 | TSpawn、Garage | ZConnector |
| CT | CT 车库防冲烟 | CTSpawn、ZConnector | Garage |
| T | 白箱燃烧弹 | Garage、Boost | WhiteBox |
| T | 中路出车库高空闪 | Garage、TSpawn | Middle |
| T | A 卡车过点烟 | ALong、AMain、Highway | Truck |
| T | A 小道封烟 | ALong、AMain | Highway |
| T | 叉车燃烧弹 | Squeaky、AMain、Highway | Forklift |
| T | 四联箱/NBK 燃烧弹 | Squeaky、AMain、Highway | Quad |
| T | B 二楼高台烟 | Sunroom、BHalls | BHeaven |
| T | B 一楼树房烟 | Sunroom、BMain | TreeRoom |
| T | B 包点死角燃烧弹 | Sunroom、BMain | BombsiteB |
| CT | CT 炸蓝门高爆手雷 | BombsiteA、Forklift、Highway | Squeaky |

#### 路线计时练习

| 参考路线 | 阵营 | 参考秒数 |
|---|---|---:|
| CTSpawn → Garage | CT | ≈ 6.5 |
| TSpawn → Garage | T | ≈ 8.0 |
| TSpawn → BMain | T | ≈ 13.5 |
| TSpawn → Squeaky | T | ≈ 16.5 |
| BombsiteA → BombsiteB | CT | ≈ 13.0 |

- **假打与转点练习**　阳光房全套道具假打 B 转 A、A 外场爆烟开蓝门假打转通风管 B
- **参考资料**　[报点 · Total CS](https://totalcsgo.com/callouts/cache) · [道具 · CSNADES](https://csnades.gg/cache) · [打法 · Prosbind](https://prosbind.com/blog/cs2-cache-callouts-guide)

### 死亡游乐园 `de_overpass`（Overpass）

**复盘问题**　从怪兽管、A 大和连接三个视角找第一波压力。打 B 时检查小桥、二楼烟何时覆盖到达出口的队友。

[查看地图数据](collector/tactics/maps/de_overpass.json) · [区域与道具坐标](collector/tactics/maps/de_overpass.geometry.json)

#### 防守分工练习

| 阵型 | 各区人数 | 关键站位 |
|---|---|---|
| 3A-2B 强控厕所与喷泉前压站位 | A 3 · B 2 | LongA、Restroom、Party、Monster、Construction |
| 2A-1连接-2B 稳健中枢站位 | A 2 · connector 1 · B 2 | AShort、Bank、Connector、Construction、Barrels |
| 1A-1连接-3B 放 A 赌 B 重防阵型 | A 1 · connector 1 · B 3 | Truck、Connector、Construction、Heaven、BombsiteB |

#### 进攻路线与配套道具

| 类型 | 目标 | 路线 | 道具 |
|---|---|---|---|
| 下水道+连接中枢默认控图 | 控图 | Water、Connector、Playground、Alley | 工地水泥管/沙袋反前顶火、前厕所封锁烟 |
| 喷泉+前厕所上层渐进默认 | 控图 | Playground、Fountain、Party、Restroom、Water | 前厕所封锁烟、工地水泥管/沙袋反前顶火 |
| 怪兽+工地双路标准爆弹夹 B | B | Monster、Construction | B 二楼狙击位烟、B 小桥回防烟、B 油桶死角燃烧弹、B 包点过墙高空闪 |
| 厕所+A 大道正面双烟爆 A | A | Restroom、LongA | A 银行烟、A 警家楼梯/垃圾箱烟、A 卡车燃烧弹 |
| 中路连接+A 大道提速夹 A | A | Connector、Restroom、LongA | 前厕所封锁烟、A 银行烟、A 卡车燃烧弹 |
| 开局反清烟火怪兽提速 Rush B | B | Monster、Construction | B 二楼狙击位烟、B 油桶死角燃烧弹、B 包点过墙高空闪 |

#### 道具落区参考

| 阵营 | 道具 | 出手区域 | 目标区域 |
|---|---|---|---|
| CT | CT 警家瞬爆怪兽烟 | CTSpawn | Monster |
| CT | CT 怪兽防冲燃烧弹 | BombsiteB、Barrels、Heaven | Monster |
| T | 工地水泥管/沙袋反前顶火 | TSpawn、TStairs、Water | Construction |
| T | 前厕所封锁烟 | TSpawn、TStairs、Playground | Restroom |
| T | B 二楼狙击位烟 | Alley、Water | Heaven |
| T | B 小桥回防烟 | Water、Alley | Bridge |
| T | B 油桶死角燃烧弹 | Water、Construction、Alley | Barrels |
| T | B 包点过墙高空闪 | Water、Alley | BombsiteB |
| T | A 银行烟 | LongA、Restroom、Party | Bank |
| T | A 警家楼梯/垃圾箱烟 | LongA、Restroom | CTSpawn |
| T | A 卡车燃烧弹 | LongA、Restroom、AShort | Truck |
| CT | CT 怪兽口防冲高爆手雷 | BombsiteB、Heaven、Barrels | Monster |

#### 路线计时练习

| 参考路线 | 阵营 | 参考秒数 |
|---|---|---:|
| CTSpawn → Monster | CT | ≈ 7.0 |
| TSpawn → Water | T | ≈ 12.0 |
| TSpawn → Monster | T | ≈ 15.0 |
| TSpawn → Fountain | T | ≈ 14.5 |
| Water → BombsiteA | T | ≈ 11.5 |

- **假打与转点练习**　下水道投全套 B 爆弹烟闪、主力钻连接秒转 A、A 大道单人投银行烟制造爆 A 假象、四人下层静音吃 B
- **参考资料**　[报点 · Total CS](https://totalcsgo.com/callouts/overpass) · [道具 · CSNADES](https://csnades.gg/overpass) · [打法 · MetaBot](https://metabot.gg/en/cs2/guides/cs2-overpass-guide)

### 列车停放站 `de_train`（Train）

**复盘问题**　沿绿通、A 外场和 B 二楼三条路线标记最早接触。判断夹击前先确认两条进攻路线都有人抵达。

[查看地图数据](collector/tactics/maps/de_train.json) · [区域与道具坐标](collector/tactics/maps/de_train.geometry.json)

#### 防守分工练习

| 阵型 | 各区人数 | 关键站位 |
|---|---|---|
| 3A-1Z-1B 参考默认（CS2 版） | A 3 · connector 1 · B 1 | Ivy、Sandwich、Hell、ZConnector、UpperBHut |
| 2A-1Longdog-2B 前顶控棕厅站位 | A 2 · connector 1 · B 2 | OldBomb、BombsiteA、Popdog、UpperBHut、BackB |
| 双狙锁死外场与内场长线站位 | A 3 · B 2 | Ivy、Hell、EBox、BCatwalk、BackB |

#### 进攻路线与配套道具

| 类型 | 目标 | 路线 | 道具 |
|---|---|---|---|
| 棕厅+绿通两翼挤压默认 | 控图 | BrownHalls、Popdog、Alley、Ivy、TMain | A 夹缝出生位瞬爆烟、绿通右贴推进烟、Longdog 斜坡清角火 |
| 抢占 Longdog 威慑 Z 连接默认 | 控图 | TStairs、BrownHalls、Popdog | Z 连接封锁烟、Longdog 斜坡清角火 |
| A 区三烟墙正面+Longdog 同步爆弹 | A | TMain、Popdog | A 夹缝出生位瞬爆烟、Z 连接封锁烟、绿通新口断后烟、奥拉夫位燃烧弹、A 外场越车高空闪 |
| 绿通新口+匪口夹击 A 点 | A | Ivy、TMain | Z 连接封锁烟、A 后场封烟、奥拉夫位燃烧弹、A 外场越车高空闪 |
| B 二楼+一楼斜坡双层爆弹 | B | UpperB、LowerB | B 斜坡过点烟、B 深处连接/后车烟、B 二楼木屋燃烧弹 |

#### 道具落区参考

| 阵营 | 道具 | 出手区域 | 目标区域 |
|---|---|---|---|
| T | A 夹缝出生位瞬爆烟 | TSpawn | Sandwich |
| T | Z 连接封锁烟 | TSpawn、TMain、BrownHalls | ZConnector |
| T | 绿通新口断后烟 | TSpawn、Alley、TMain | OldBomb |
| T | 绿通右贴推进烟 | Alley | Ivy |
| T | A 后场封烟 | TMain、Ivy | Hell |
| T | 奥拉夫位燃烧弹 | TMain | Olof |
| T | Longdog 斜坡清角火 | BrownHalls | Popdog |
| T | A 外场越车高空闪 | TMain、TSpawn | BombsiteA |
| T | B 斜坡过点烟 | BrownHalls、LowerB | Oil |
| T | B 深处连接/后车烟 | UpperB、LowerB | BackB |
| T | B 二楼木屋燃烧弹 | UpperB | UpperBHut |
| CT | CT Longdog 消耗手雷 | EBox、BombsiteA、ZConnector | Popdog |

#### 路线计时练习

| 参考路线 | 阵营 | 参考秒数 |
|---|---|---:|
| TSpawn → Sandwich | T | ≈ 6.5 |
| TSpawn → TMain | T | ≈ 8.5 |
| TSpawn → Popdog | T | ≈ 14.5 |
| TSpawn → LowerB | T | ≈ 15.0 |
| TSpawn → Ivy | T | ≈ 17.5 |

- **假打与转点练习**　T 出生位投 A 夹缝+Z 烟假打转 B 快攻、B 斜坡爆烟火骗 Z 连接转身、实走 Longdog 吃 A
- **参考资料**　[报点 · Total CS](https://totalcsgo.com/callouts/train) · [道具 · CSNADES](https://csnades.gg/train) · [打法 · MetaBot](https://metabot.gg/en/cs2/guides/cs2-train-guide)

## 从 API 检查一轮攻防

- `GET /api/tactics/maps` 列出地图。用 `GET /api/tactics/maps/de_mirage?include_geometry=true` 读取标注与边界。
- `GET /api/analysis/{id}/tactics` 返回整场摘要。加 `?team=A&side=T` 只挑选 A 队进攻的回合，每个入选回合仍保留两方信息。换边后同一批人可能变成防守方。只传 side 而不传 team 时接口返回 422。
- `GET /api/analysis/{id}/tactics/rounds/1` 查第一回合，`GET /api/analysis/{id}/tactics/players` 查选手。整场接口另支持 `include_timeline=true`，明细体积会增大。
