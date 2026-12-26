# 枪法部分：M1 第一刀（2026-12-26）

接在 P0（#6）、P1（#7）之后，先把「枪法」底座的事实与错误口径处理掉。**没有重做评分公式，也没有对外宣称枪法排行榜。**

## 做了什么

### 1. 每个 M1 玩家档案现在有 KDA / KAST / 开局对枪事实

- `kda`: `kills`, `deaths`, `assists`, `utility_assists`（本数据里即 `flash_assist`）, `other_assists`, `ratio=(K+A)/max(1,D)`。
  - 道具助攻与其它助攻分开，不再混成一桶。
- `kast`: `pct`, `rounds`, `known_rounds`。语义与已有 `combat.py` 一致：K=有敌方击杀；A=助攻；S=回合结束存活；T=阵亡且击杀者在 `TRADE_SECONDS=5s` 内被队友击杀。两场真实数据 20 名玩家与 `combat_report` 的 KAST 逐项一致（四舍五入后）。
- `opening`: `kills`, `deaths`, `wins`（取得首杀且该侧获胜）, `duel_win_pct`（首杀/(首杀+首死)）。
- `mechanics` 补充 `headshot_kills`，并增加 `sniper_kills`、`awp_kills`、`awp_share`、`awp_opening`，让 AWP 结论可对账。

修正：助攻计数与 `combat.py` 对齐，要求 assister 不等于 killer 且 `assister_side == killer side`（修掉 3 名玩家各多 1 次助攻的差异）。

### 2. 交叉火力要求队友「看着敌人」

- 旧：同阵营、存活、与击杀者 ≤1100u、在敌人处张角 25–155° 就算 crossfire（不知道人在看哪）。
- 新：还必须队友 yaw 到敌人方向的误差 ≤60°（`CROSSFIRE_MAX_FACING_DEG`），返回 `facing_deg`。
- 真实两场 supported 从 66/74 → **55/55**（约 42%/40% 的击杀），不能通过朝向检查的不再冒充交叉火力。
- 仍然**没有 LOS/遮挡**；这是几何近似，下一步接地图碰撞才能叫「有射界」。

### 3. AWP 分类只数 AWP

- 旧：`awp_kills` 把 `ssg08/g3sg1/scar20` 都算进来；2 杀就 `hybrid_awp`（不论占比）。
- 新：`awp_kills` 只含 `awp`；`sniper_kills` 单列。首杀率/前压度仍不做（无数据口径）。
- `hybrid_awp` 至少 2 次 AWP 击杀且 share ≥15%；`aggressive_opener` / `anchor_holder` 至少 3 杀且 share ≥30%。不达标签门槛的为 `non_awp`/`unknown`。
- 真实两场：374b 非AWP 8、hybrid 1（molodoy 5/21=23.8%）、aggressive_opener 1；8990 非AWP 8、anchor_holder 2。FalleN 2/18=11.1% 不再被称为 hybrid。

### 4. 保留的事实（前两轮）

- 过滤（round/side/player）一致、`unknown` 三态、无 replay 不造标签、teamkill 计入 alive。
- 证据无截断（`evidence_totals` + `kill_id`）、utility 双轨修复。
- 经济阈值统一；M3 非自检索/pro_hard 已由 P1 处理。

## 验证

- 全量 pytest：**216 passed, 13 skipped, 1 warning**（`test_m1_m2_m3.py` 15 个测试）。
- 真实 `cologne-final` 两场：KAST 逐人对比 `combat_report`：0 差异；杀害/助攻/首杀/首死 0 差异。
- 真实两场 crossfire supported：66→55、74→55；仍返回 `facing_deg` 可人工核。
- 真实 KDA 示例（374b NiKo）：18K / 11D / 9A（utility 2 + other 7），KAST 85.7%（18/21），首杀 4 / 首死 2 / 胜 3。
- 测试覆盖：KDA 分项、KAST 66.7%/100% 的合成校验、首杀统计、`_crossfire_check` 朝向正反例。

## 还没做（枪法的下一层）

- **补枪质量**仍是旧启发式（22–27% 的击杀带标签）：只有「上一名队友击杀者被立刻反杀」这一路；`late_or_bait_trade` 只看延迟/距离；未做机会数、定位/视线核实、盲评。
- **突破**只有 opening kill/death 粗分类，victim 的 `space_creating_entry_death` 条件仍宽松。
- **残局**仍只列 1vX episode（胜负/击杀计数），没有从枪法角度审急停/命中/清点顺序。
- **对位**没有地点、双方血量/武器状态、道具干扰条件（本轮没有新增这层）。
- **评分**未重新标定：6 维公式仍是旧启发式，`role_rating` 仍不建议对外当评价。
- 以上都属于「枪法 v2」的下一批；先把事实表和朝向口径立住，再逐项替换。

## 补记：ADR 与六图 v5 全量核验

- `kda` 增补：`kd_ratio`、`kpr`、`apr`、`damage_dealt`、`adr`；`mechanics` 增补 `headshot_kill_pct`（缺 `headshot` 字段时是 None，不是 0）。
- `adr = 对敌 damage.hp 合计 / 参赛回合`（含道具伤害；`reported_hp` 不是伤害值，不使用）。
- 在 `data/analysis` 的 **六张职业 v5 缓存**上全量复跑成功（132 回合、825 个敌方击杀、18,548 次开枪、60 个「选手×图」档案）：平均 KAST 73.9%、平均 ADR 68.7、爆头击杀 50.7%、枪械命中事件头部位 21.8%、带朝向交叉火力 supported 326/825（39.5%）、AWP 击杀 93（11.3%）、开局对枪赢方 96/132（72.7%）。
- 说明：六图是两组三图系列赛的样本，**不是排名**；`_hitgroup` 只用 GUNS（排除 generic 道具伤害）。逐图/逐选手表见工作区 `06_枪法数据盘点_六张职业图.md`。
- 实测：全量 pytest 216 passed、13 skipped；六图 m1_report 全部 archive_status=ok、status=ok。
