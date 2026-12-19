# RoundMind 教练级对局复盘与职业位置诊断口径说明 (`collector/coach/`)

本模块面向单场 CS2 `.dem` 录像提供**与地图无关（Map-Agnostic）的教练级赛后复盘分析**，覆盖经济周期、首杀与补枪交换、道具纪律、回合宏观漏斗、**职业体系位置倾向识别**与**分位置专属短板对标诊断**。

---

## 怎样和学生一起看一条判断

选一名队员，先看他在进攻方和防守方各打了多少回合。打开一条证据，回到对应回合和 tick，先看队友的距离、掩体、烟火和交火顺序，再讨论下一次可以试什么。例如，队友阵亡后 5 秒内没有补枪，录像能确认的是这次交换没有发生。两人之间隔着烟、架点对手已经退回掩体，都可能让直接跟进的风险更高。

- `t_role` 和 `ct_role` 分开计算持枪、首战、补枪和道具。某侧没有回合或最高分低于 0.20 时返回 `null`。防守位置不使用冻结期出生点。两侧综合最高分低于 0.20 时，`primary_tendency.role` 为 `Unknown`。分数是规则权重，不表示概率。
- 每侧样本不足 6 回合，或该侧位置支持证据覆盖不足 2 个回合时，侧别置信度标为低。请结合 `supporting_evidence` 看记录。多次击杀可能来自同一回合，不能当成多局独立证据。
- `/coach` 的 `side` 过滤阵亡卡片、经济、对枪、道具和宏观统计。位置与教练报告保留换边信息。`team` 按阵容追踪 A/B 队。补枪窗口 `trade_window` 默认 5 秒，范围 0.5–15 秒，同步作用于统计、角色和短板。
- 训练阈值使用 `role_expectation.basis = training_heuristic` 标识，由本项目设定。没有同口径的职业样本时，不能据此声称达到或低于某个职业百分位。

## 一、证据分层、诚实原则与旧缓存降级

1. **三层证据严格分离**：
   - **Demo 记录 (`demo_record`)**：引擎原始事件与 tick 快照（如余额、购买、冻结结束/回合末背包、击杀/伤害/受闪时长、C4 实体与 `last_place_name`）。
   - **3D / 坐标近似 (`3d_coord_approximation`)**：旧缓存缺少 `last_place_name` 时按世界坐标中心匹配 A/B 包点。
   - **战术推断 (`tactical_inference`)**：CT 下包后回防/保枪归类、职业体系位置倾向识别、分位置短板归因。**每条推断均强制附带替代战术解释（`alternative_explanation`）**，绝不编造选手心理活动或猜测队内语音沟通，也不单凭回合胜负倒推决策对错。
2. **旧缓存向后兼容与不静默代 0**：
   - 新解析的 Demo（`schema_version=4` + `coach_extension_version=1`）提取回合初余额、冻结结束与回合末背包/护甲/头盔/拆包钳、阵亡瞬间遗留道具（`victim_inventory`）与 A/B 包点标记。
   - 旧版缓存缺少经济或扩展快照时，明确返回 `"无经济记录/旧缓存未采样"`；缺少助攻或存活采样时，`kast_pct` 与近似综合评分返回 `None`，绝不静默代 `0`。
3. **职业基线对照边界**：
   - 仅当本机 `professional.sqlite3` 已登记授权职业录像且对应缓存可读时，计算同口径职业基线；否则明确标注 `"本机职业基线未加载，仅做队内/对局自身对照"`。

---

## 二、经济系统口径表 (`economy.py`)

| 指标 | 计算口径 |
|---|---|
| 回合初余额 / 冻结余额 / 花费 | `start_balance` 取 `round_start` 快照（缺失时由冻结余额 + `cash_spent_this_round` 精确还原）；`freeze_balance` 与 `equipment_value` 取 `round_freeze_end` 五人合计；`spend` 优先取引擎 `cash_spent_this_round`，旧缓存回退至未退货 `item_purchase` 合计。 |
| `pistol`（手枪局） | 常规半场开局（`game_round == 1` 或换边且全员起始资金 `$800`）。加时赛换边（起始资金 `≥$8000` 或 `game_round ≥ 25`）识别为加时重置而非手枪局。 |
| `full_eco`（纯 Eco） | 非手枪局，全队冻结结束装备总值 `< $5,000`。 |
| `semi_eco`（半 Eco） | 非手枪局，`5,000 ≤ 装备总值 < 10,000` 且全队冻结后留存余额 `≥ $5,000`（配枪/少量道具控钱）。若留存余额 `< $5,000` 归为 `force_buy`。 |
| `half_buy`（半起控钱局） | 非手枪局，`10,000 ≤ 装备总值 < 全起阈值` 且全队留存余额 `≥ $7,500`（控钱保证下回合长枪）。 |
| `force_buy`（强起局） | 非手枪局，`10,000 ≤ 装备总值 < 全起阈值` 且全队留存余额 `< $7,500`（掏空银行强行争夺当回合）。 |
| `full_buy`（长枪全起局） | 非手枪局，装备总值达到阵营阈值（T `≥ $20,000`、CT `≥ $22,500`），或至少 4 人持步枪/AWP 且至少 4 人有甲、装备总值达 T `$18,500` / CT `$21,000`。 |
| 连续战败奖励阶梯 (`1400→3400`) | 严格遵循 CS2 竞技规则（`mp_starting_losses=1`）：阶梯计数器 $c \in \{0,1,2,3,4\}$，手枪局重置 $c=1$；若当回合落败，发放战败奖励 $1400 + 500c$（即手枪局落败拿 `$1900`，连胜中断首败 $c=0$ 拿 `$1400`，封顶 `$3400`）；胜一局 $c \leftarrow \max(0, c-1)$，败一局 $c \leftarrow \min(4, c+1)$。T 方下包落败另标 `+$800` 下包补偿。 |
| 败局保枪与 T 超时零收入 | 统计落败方在 `end_tick` 存活的选手及其实际背包重置价值（主武器 + 副武器 + 留存道具 + 护甲/头盔/钳子）。当 T 方因时间耗尽（`reason=12` / `Target_Saved`）存活落败时，专门标记 `t_time_save_zero_income=true`。 |
| 经济重置 / 经济崩盘 / Anti-Eco 失利 | **经济重置 (`economy_reset`)**：战败前 $c=0$（连胜后无缓冲）落败跌回 `$1400` 档且余额不足以支撑下局全起；**经济崩盘 (`economy_break`)**：全起局失利导致下一常规回合被迫降级为 Eco/半起/强起；**Anti-Eco 失利 (`anti_eco_loss`)**：己方 `full_buy` 输给敌方 `full_eco` 或 `semi_eco`。 |

---

## 三、首杀、补枪、残局、KAST 与近似综合评分口径表 (`duels.py`)

| 指标 | 计算口径 |
|---|---|
| 首杀矩阵 (`opening_duels`) | 每回合首个敌方击杀（`opening_kill`），记录对位选手、阵营、武器、爆头、交火地名（`zone`）、三维距离、是否在窗口内被补枪，以及首杀方最终回合胜率（`opening_conversion_pct`）。 |
| 补枪击杀与被补阵亡 (`trades`) | 默认时间窗 `5.0s`（`320 ticks`，接口支持 `0.5–15.0s` 配置）。受害者 $V$ 在 $t_0$ 被凶手 $K$ 击杀后，若 $(t_0, t_0 + W]$ 内 $V$ 的队友 $M \neq V$ 击杀 $K$，则计 $V$ 一次被补阵亡（`traded_death`）、计 $M$ 一次补枪击杀（按击杀事件去重）。`refrag_distance` 为补枪者开火点至受害者阵亡点的三维距离。 |
| 未补枪与补枪尝试失败分类 | 对所有未在窗口内换掉凶手的敌方阵亡，按客观证据分为四类：1) **`trade_attempt_failed`（补枪尝试失败）**：窗口内有队友对凶手造成伤害、在 1000 单位内开火或追击反被凶手连杀；2) **`nearby_no_trade`（近距未补枪）**：阵亡同帧 650 单位内有存活队友但未出枪换人；3) **`isolated_untraded`（脱节孤立阵亡）**：最近存活队友 `>650` 单位；4) **`last_alive_death`（回合末一人阵亡）**。 |
| 多杀 (`2K–5K`) 与残局 (`1v1..1v5`) | 多杀统计单回合对敌击杀数 `≥2` 的片段；残局在完整 5v5 回合中按精确阵亡事件流定位某阵营存活人数首次降至 `1` 且敌方存活 `1..5` 人的精确 `entered_tick`、对手名单、残局内击杀数与胜负结局。 |
| 逐回合 KAST 证明 (`kast_ledger`) | 每名选手每个参赛回合给出精确 tick 凭证：`K`（首杀敌 tick）、`A`（同队助攻 tick）、`S`（回合末 `end_tick` 存活凭证来源）、`T`（阵亡 tick 与队友补枪 tick）。任一满足即 `satisfied=true`。 |
| `[近似指标 / 公开回归公式]` Impact 与综合评分 | 明确标注为公开线性回归近似公式（非 HLTV 闭源内部权重）：<br>$\text{Impact}_{\text{approx}} = 2.13 \times \text{KPR} + 0.42 \times \text{APR} - 0.41$<br>$\text{Rating}_{\text{approx}} = 0.0073 \times \text{KAST}_{\%} + 0.3591 \times \text{KPR} - 0.5329 \times \text{DPR} + 0.2372 \times \text{Impact}_{\text{approx}} + 0.0032 \times \text{ADR} + 0.1587$ |

---

## 四、道具效率与纪律口径表 (`utility_coach.py`)

| 指标 | 计算口径 |
|---|---|
| 闪光效率与有效致盲 | 按 `flashbang` 投掷统计：单颗闪敌均值、**有效致盲**（默认 `blind_seconds > 1.0s`）人次及单颗有效闪敌率、闪光窗口内直接转化击杀数（区分自闪跟进与替队友闪杀）、误白队友次数与有效误白时长（`>1.0s` 单列事件证据）。 |
| 手雷 / 燃烧道具杀伤与封路时长 | 统计单颗 HE 对敌 HP 伤害（单次爆破 `≥40 HP` 高价值雷单列）、单颗火瓶/燃烧弹对敌伤害，以及配对 `inferno_startburn → expire/extinguish` 的实际燃烧封路秒数和被烟提前扑灭次数。 |
| 遗留未投道具阵亡台账 (`unused_utility_deaths`) | 直接读取 `player_death` 事件记录的阵亡前瞬间背包（`victim_inventory`），精确清点遗留的烟（`$300`）、闪（`$200`/颗，双闪计两颗）、雷（`$300`）、T 火瓶（`$400`）、CT 燃烧弹（按本场购买价 `$500` 或 `$600`）、诱饵弹（`$50`）。重点高亮**携带 ≥3 颗（或 ≥$800）未投道具的首死（满道具首死）**。旧缓存无背包快照时回退至当回合购买减已投掷下界并显式标注。 |
| 烟雾时机分布 (`smoke_timing`) | 按距冻结结束秒数分为：`0–15s`（开局默认/抢点烟）、`15–35s`（前中期控图烟）、`35–70s`（中期爆弹执行烟）、`≥70s`（残局尾段烟），并独立统计下包前与下包后封烟数。 |

---

## 五、回合节奏与宏观态势口径表 (`macro.py`)

| 指标 | 计算口径 |
|---|---|
| 人数优势转化漏斗 (`man_advantage_funnel`) | 完整 5v5 回合逐 tick 追踪存活人数，统计经历 `5v4`、`4v5`、`5v3`、`3v5`、`4v4`..`1v1` 的回合胜率；单列首杀取得 `5v4` 后推进至 `5v3` 的比例，以及 **8 秒内迅速掉人退回 `4v4` 的优势送回率（Immediate Giveback）** 与被翻盘回合证据。 |
| A/B 下包后胜率与回防胜率 | 按 C4 事件的 `BombsiteA / BombsiteB`（及同局 `site_entity` 映射）拆分 A/B 包点下包次数、T 守包胜率、CT 总体胜率与 **CT 实际投入回防回合的回防成功率**。 |
| 首接火耗时与下包耗时 | `time_to_first_contact` 为冻结结束至全回合首个对敌伤害或敌方击杀的秒数；`time_to_plant` 为冻结结束至 `bomb_planted` 的秒数（含 A/B 分包点中位数）。 |
| CT 下包后回防 vs 保枪台账 (`ct_decision_ledger`) | 对下包瞬间仍有 CT 存活的回合，仅按可观测行为归为三类：1) `full_retake`（成功拆包或全员战死）；2) `retake_then_save`（下包后有 CT 阵亡、剩余 CT 存活保枪）；3) `direct_save`（下包后无 CT 阵亡、存活保枪）。每条均附保下装备估值与替代解释。 |

---

## 六、职业体系位置倾向判定口径表 (`roles.py`)

> **诚实声明**：所有位置结果均标记为 **`由本场行为轨迹归纳的位置倾向，非队内固定编制`**（`evidence_layer: tactical_inference`），同时输出样本回合数 `sample_rounds_n`、置信度（`high / medium / low`）与替代战术解释。

### 1. T 侧职业体系位置（5 类）

| 职业位置 | 核心量化识别特征 |
|---|---|
| **突破步枪手（`Entry Rifler`）** | 高 T 侧首杀/首死参与率（`t_opening_engagement_rate`）、高团队首接火占比（`t_first_team_contact_rate`）、高步枪开火/击杀占比，且行进与交火与大部队保持协同而非远端孤立。 |
| **二线补枪步枪手（`Trade / Pack Rifler`）** | 步枪主力，行进阶段与队友保持紧凑距离（`t_pack_cohesion_rate` ≤600 单位占比高），高频在第一突破手接火后 `5.5s` 内第二身位跟进接火（`t_second_pack_contact_rate`）并完成 `5.0s` 补枪击杀（`t_trade_kill_rate`）。 |
| **自由人 / 单摸断后位（`Lurker`）** | T 侧行进与交火时刻距队友质心三维距离显著偏高（`t_movement_centroid_distance_median`、`t_contact_centroid_distance_median`）、远端单人接火率高（`t_solo_contact_rate`）、首次接火时间偏中后段。 |
| **辅助道具步枪手（`Support Rifler`）** | 高闪光/烟雾/总道具回合投掷密度（`flashes_and_smokes_per_round`）、高闪光助攻与闪光窗口掩护率（`flash_assists_and_setups_per_round`）、承担 C4 安装（`t_bomb_plant_rate`）。 |
| **主狙（`AWPer`）** | 高 AWP 持枪回合占比（`t_awp_round_share` / `awp_round_share`）、高 AWP 击杀与开火占比（`awp_kill_share` / `awp_shot_share`）。 |

### 2. CT 侧职业体系位置（3 类）

| 职业位置 | 核心量化识别特征 |
|---|---|
| **主点死守位（`Site Anchor`）** | 非主狙，**开局约 15 秒常驻防区扇区香农熵低**（`ct_early_20s_zone_entropy_bits` 低，固定驻守同一包点防区）、接战前水平位移小（`ct_early_mid_displacement_median` ≤360 单位）、较少主动前顶拼首杀。 |
| **游走协防步枪手（`Rotator / Star Rifler`）** | 非主狙，开局防区分布香农熵高、接战前水平位移大（单次 ≥700 单位时附移动证据）、CT 前中期接火参与度高。 |
| **防守狙（`CT AWPer`）** | CT 侧高 AWP 持枪回合占比（`ct_awp_round_share`）与 CT 狙击击杀占比。 |

---

## 七、分位置专属短板对标诊断口径表 (`player_diagnosis.py` & `report.py`)

**不同位置使用不同的复盘问题。** 系统根据每名选手在 T 侧和 CT 侧识别出的位置，结合位置的训练参考线筛选值得回看的片段（`weaknesses` / `position_weaknesses`），每条输出量化指标 `metric_value`、练习目标 `role_expectation`、精确 `[回合 R# · tick T]` 证据列表、改进训练建议 `actionable_drill_zh` 与替代解释。

| 适用位置 | 短板诊断项 (`category`) | 判定触发口径 | 练习参考 (`role_expectation`) |
|---|---|---|---|
| **突破步枪手 (`Entry Rifler`)** | `entry_untraded_opening_death`<br>脱节首死无法被补 | T 侧首死后 `5.0s` 内队友未换掉凶手占比 `>30%` | 允许第一枪位牺牲，但要求 T 首死被补率 `≥70%`（未补首死率 `≤30%`） |
| **突破步枪手 (`Entry Rifler`)** | `entry_dry_peek_without_flash`<br>无闪光铺垫干拉首死 | T 侧首死前 `3.5s` 内无任何己方闪光弹爆开占比 `≥50%` | 冲击直架枪线时应绑定辅助瞬爆闪或烟火掩护（无闪干拉首死 `<50%`） |
| **二线补枪步枪手 (`Trade / Pack Rifler`)** | `pack_rifler_missed_refrag`<br>队友阵亡 5s 内漏补枪 | 身处阵亡队友 `≤650` 单位或窗口内已出枪反击，但补枪兑现率 `<60%` | 二线步枪手核心职责为即时换人，近距/已接火补枪兑现率应 `≥60%` |
| 自由人 | `lurker_opening_pickoff` | T 方发生首死且补枪窗内无己方交换 | 回看首战前队友是否有跟进角度，距离本身不能证明失误 |
| 自由人 | `lurker_desync_from_pack` | 进攻方第四名队友阵亡前，自己仍存活且 0 击杀、对敌伤害 <30，胜负均统计 | 复查主队接敌时机与牵制效果 |
| **辅助步枪手 (`Support Rifler`)** | `support_flash_yield_or_teamflash`<br>有效闪敌率低或误白队友 | 投闪 `≥3` 颗且有效敌闪（`>1s`）`<0.30/颗`，或误白队友 `>1.0s` | 单颗闪光有效敌闪应 `≥0.35 人次/颗`，且严重误白队友（`>1.0s`）趋近 `0 次` |
| **辅助步枪手 (`Support Rifler`)** | `support_early_death_with_utility`<br>下包前满道具早死 | 下包前阵亡且口袋遗留 `≥2` 颗未投道具 | 交完爆弹核心烟闪前应居二三身位保护存活，`0 次` 满道具早死 |
| 主狙 / 防守狙 | `awp_miss_hold_punished` | AWP 开火同 tick 未记录对敌伤害或击杀，6 秒内阵亡且开枪与阵亡两点水平距离 ≤260，缺坐标跳过 | 核对掩体、退路、同 tick 以外的命中记录。两点距离不代表中途没有移动 |
| 主狙 / 防守狙 | `awp_zero_impact_loss` | 持狙或开火回合内 0 击杀阵亡占比 >25% | 查看伤害、队友回收及保枪情况。仅凭阵亡不能推断经济损失 |
| 主点位 | `anchor_zero_kill_collapse` | CT 阵亡回合中 0 击杀的比例 >45% | 复查延阻时间、烟火与接应角度 |
| **主点死守位 (`Site Anchor`)** | `anchor_died_holding_stop_utility`<br>口袋留存烟/火未投即阵亡 | CT 阵亡时背包仍持有未投掷的烟雾弹或燃烧弹/火瓶 | 敌方进点前兆出现时优先交烟火封门拖延 15–25s，留烟火阵亡应为 `0 次` |
| 协防位 | `rotator_untraded_opening_aggression` | CT 侧首死后没有队友补枪 | 复核防区与协防线路 |
| **游走协防位 (`Rotator / Star Rifler`)** | `rotator_missed_ct_refrag`<br>协防/回防交叉火力漏补枪 | CT 侧近距（`≤650` 单位）或已接火补枪窗口未能换掉凶手 | 支援与回防到位后应与队友同步双拉形成交叉火力 |
| **通用枪法基本功** | `mechanics_counter_strafe_speed`<br>步枪/沙鹰移动开火偏多 | 步枪/沙鹰样本 `≥8` 发且水平移速 `>75 u/s` 开火占比超位置阈值（突破手 `>25%`，其余位置 `>20%`） | 以此速度作复核线，练习时稳定开火率参考 `≥75%–80%` |

---

## 八、FastAPI 接口一览 (`api.py`)

所有接口均挂载在 `collector.analysis_web:app` 下，复用既有解析缓存与回放归档：

- `GET /api/analysis/{id}/coach`：完整教练总览（同时保留既有前端兼容的 `mode="local_rules"`、`sample_n` 与 `cards` 字段）。
- `GET /api/analysis/{id}/coach/economy`：经济周期、购买分类、战败奖励阶梯、保枪估值、经济重置与购买对位胜率。
- `GET /api/analysis/{id}/coach/duels`：首杀矩阵、可配置补枪与失败分类、多杀、1vX 残局、逐回合 KAST tick 证明与近似 Rating。
- `GET /api/analysis/{id}/coach/utility`：闪光效率、HE/燃烧伤害与封路时长、阵亡遗留道具台账、烟雾时机分布。
- `GET /api/analysis/{id}/coach/macro`：人数优势漏斗、A/B 下包后与回防胜率、首接火/下包时间、CT 回防 vs 保枪台账。
- `GET /api/analysis/{id}/coach/roles`：全员 T/CT/综合职业体系位置倾向画像、行为特征明细与分位置短板列表。
- `GET /api/analysis/{id}/coach/report`：按严重度排序的队伍与个人亮点、短板、证据链接与本机职业基线状态。
- `GET /api/analysis/{id}/coach/players/{steam_id}`：**单人深度教练档案**（T/CT 职业位置识别 + 分位置对标短板诊断 + 对枪/KAST/道具完整台账）。

## 先看卡片，再按需加载完整报告

在比赛列表或首次打开复盘页时请求以下接口。响应包含 `mode`、`definition_version`、`match_id`、`map`、`filters`、`sample_n` 和 `cards`。在相同筛选下，后两项与 `/coach` 对应字段一致。

```http
GET /api/analysis/{digest}/coach/cards?player={steam_id}&team=A&side=T&trade_window=5
```

- 四个筛选参数均可省略。`player` 是阵亡者的 SteamID 字符串。A、B 按队伍身份追踪换边，T、CT 按当前回合阵营筛选。没有符合条件的阵亡时返回空列表和样本数 0。
- `sample_n` 统计符合条件的全部对敌阵亡。优先展示首死，其余按 tick 与事件编号排序，最多返回 5 张。查看回放请用 `evidence.round` 和 `evidence.tick`。
- 补枪时间窗左开右闭，同 tick 记录不判断先后。筛选个人只限制阵亡记录，查找补枪时仍保留当回合其他队员的事件。
- `unused_grenades_source` 为 `demo_record` 时取阵亡背包快照，`round_purchases_lower_bound` 为旧缓存购买与投掷估算，`missing` 表示缺记录。后一种情况下空列表不能当作零库存。
- 卡片读取已解析的比赛数据，只为入选回合查找补枪，复用全量接口的背包估值与补枪判定。该请求不读取回放、地图或职业库，也不生成经济、角色、宏观与完整报告。需要全面复盘时再请求 `/coach` 或 `/coach/players/{steam_id}`。
- 完整报告的职业对照按录像逐一汇总，内存中最多缓存 128 份统计摘要。缓存键包含文件路径、修改时间、长度和补枪窗口，避免更改时间窗后继续显示旧的对照结果。

## 运行验证

在仓库根目录执行 `py -3.13 -m pytest roundmind-collector/tests/test_coach.py -q -rs`。真实录像默认从 `demos/` 读取，也可将 `ROUNDMIND_DEMOS` 指向包含 `mine/test_demo.dem` 和 `9z-pari/9z-vs-parivision-m3-dust2.dem` 的本地目录。缺少文件时对应测试跳过，合成边界测试仍可执行。
