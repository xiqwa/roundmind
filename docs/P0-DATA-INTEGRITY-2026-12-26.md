# P0 数据可信性修复（2026-12-26）

分支 `fix/p0-data-integrity-20261226`（基于 main `554b33c`）。范围：把 M1 的筛选、缺失值、已确认 bug 与 API 输入校验修到能作为后续评分讨论的前提。**不是评分口径重做，也不是 M3 完成。**

## M1（`collector/m1_micro.py`）

- **范围一致**：`round_number` / `side` / `player` 现在作用于 players、context 统计、utility dual-track、economy、evidence。`side` 按每个回合的真实阵营判断（不是只看全赛归属）。不再出现「profiles 是 CT，context 是全量」或「round=1，但 economy 有 42 行」。
- **缺失不再是事实**：没有 replay frame 时，entry / trade / crossfire 记 `unknown`（`context_counts` 中保留 unknown 计数），不进入评分维度；entry/trade/synergy/clutch/aim 无证据时是 `None`；没有 utility 数据时 utility 是 `None`。没有默认 44.2 / 45 / 50 / 60 分，`role_rating` 在六维不齐时是 `None`。`archive_status` 显式输出 `ok|missing|no_frames`。
- **alive 计数**：alive/dead_ids/survivors 从**所有**死亡事件扣（teamkill、suicide、planted_c4），不再只看 `enemy` 击杀。真实 de_inferno 的假 clutch（karrigan 在 R12 已死后仍被生成）消失；R5 TeSeS 的 opponents 从 3 修正为 2。
- **不拿结果贴标签**：`isolated_info_frag` 不再要求 `winner_side != kside`；只按击杀时的 1vX 人数状态。
- **道具**：
  - 烟 start 不再无条件记 0.6 分（删掉 260/527 条软掩护噪声）；只对实际灭火的烟、破烟的 HE 记 reactive。
  - v4 没有 `player_blind`（blind=0）时，用 `kills.flash_assist` 作为带 `kill_id` 来源的 `flash_assist` 结构化项（两场 8+6=14 条）；有 blind 事件的旧数据不重复计。
  - 只有 `hegrenade` 才记 HE 伤害；非火道具的 1hp 异常伤害不再算 HE。
  - `_effect_covers` 要求 `end_tick` 已记录；`end_tick is None` 不再当成“永不过期”。
  - `unused_on_death`：将 `Smoke Grenade` / `Flashbang` 等展示名归一化为内部 key，排除 `was_sold`；两场真实数据 `by_player` 非空（10 人都有值）。
- **证据**：去掉 80/40 的静默截断；新增 `evidence_totals`；每条 evidence 带 `kill_id`（clutch 带 `start_kill_id`）。两场 entries 从 40 恢复为完整 42。
- **零点**：`hs_hit_rate` 为 0 时不再被 `or 0.25` 替换（同时暴露 `mechanics.head_hit_share`）；无 shot/hitgroup 样本时 aim 是 None。

## API（`collector/analysis_web.py`）

- `/m1` `/m2` `/m3` 对未知 player、未知 round、无该 side 回合的筛选返回 404，不再静默首玩家/首回合。
- `/m1` 的 report 带 `archive_status`；m1/m2 端点使用 `readable_replay_path`（v1 回退）。
- `/m2` 的 `economy_tier` 默认不再写死 `full_buy`，从该回合 listener 方的真实装备推导（测试中的 pistol 局现在返回 `pistol`）。
- `m2_report` 对未知 round / player 返回 `unknown_round` / `unknown_player`，不再 `rounds[0]` / 第一玩家兜底。

## 验证

- 全量 pytest：**212 passed, 13 skipped, 1 warning**（`test_m1_m2_m3.py` 11 个测试）。
- 真实 `build/cologne-final`（v4 缓存 + replay-v1，TestClient，`ROUNDMIND_CACHE`）：
  - 374b：m1 200，archive_status=ok，evidence crossfires=66，entries=42，utility structured={fire:97, flash_assist:8, he:57}；m2 200 economy_tier=pistol；m3 200。
  - 8990：m1 200，crossfires=74，entries=42，structured={fire:67, flash_assist:6, he:34}；m2 200；m3 200。
  - 负例：m1 ghost/999/错 side、m2 ghost/999、m3 ghost 全部 404。
- 与修复前对比（374b）：utility=100 从 9/10 → 3/10；crossfire evidence 66→66（端点的 v1 回退已在 PR #5 接好）；entries 40→42；unused_on_death 空→10 人有值。

## 本轮没做（下一批）

- **economy 两套口径仍未统一**：`economy.py` 人均 2000/4000 与 `m1_micro.classify_economy_tier` 队总 6500/13500/19500 并存。
- M1 的评分公式/阈值没重新标定；utility 维仍会有人 100（3/10），`role_rating` 仍只是历史公式的输出，**不应直接对外当作评价**。
- M3：Jev 只是本地规则（42/42 全保留）、默认「职业检索」仍是同场自检索、`pro_hard` 不可达、weapon_class other=64%。
- M2：belief 仍混在 `observation_only` 对象里；声学只看距离，视野只有 yaw 锥（未接 POV 引擎）。
- KDA/KAST 未并入 M1（已有 combat.py 的 KAST 尚未复用）；M1–M3 仍无 HTML 入口。
