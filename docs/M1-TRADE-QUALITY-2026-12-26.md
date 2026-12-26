# M1 补枪质量事实层（trade-quality-v1，2026-12-26）

`GET /api/analysis/{digest}/m1/trade-quality?player=&side=&round_number=`

回答的是：**队友阵亡时，谁在补枪半径内、谁打了敌人杀手、谁真的把杀手杀了**。不直接给“卖队友”判词。

## 一次阵亡的事实（每个敌方击杀一条）

- `in_range_teammates`：阵亡 tick 存活、同阵营、距阵亡位置 ≤950u 的队友；带 `distance`、`hp`、`facing_error_deg`（该队友 yaw 到敌人杀手的误差）。
- `damage_to_killer`：阵亡后 5 秒内，对敌人杀手造成过的队友伤害；按 actor 聚合 `damage/hits/first_tick/last_tick/first_delay_sec/in_range_at_death`。
- `avenged_by`：若敌人在 5 秒内被阵亡方队友击杀，记录 `player_id`（补枪者）、`kill_id`、`delay_sec`、`in_range_at_death`、`alive_at_death`、`distance_at_death`、`facing_error_deg`、`hp_at_death`、`weapon_at_death`。
- `response`：
  - `traded`：5 秒内杀死敌人杀手（补枪实际发生）。
  - `damage_no_kill`：有人伤害了杀手但没杀死（失败尝试/助攻级）。
  - `no_damage_in_range`：阵亡时有队友在半径内，但 5 秒内没人伤害杀手。
  - `no_teammate_in_range`：阵亡时没有存活队友在 950u 内。
  - `unknown`：没有回放帧，无法判断候选者（若击杀事件本身能判定 traded，仍记 traded，`opportunity=unknown`）。
- `opportunity`：`in_range` / `none` / `unknown`；**候选者存在不等于必须补枪，也不证明有视线**。
- `opening`、`weapon`、`victim_side`、`killer_id/victim_id` 供筛选/回查。

过滤：`round_number` 精确回合；`side` 按受害方阵营；`player` 保留该玩家涉及的事件（阵亡/被杀/补枪/候选/伤到杀手）。未知 player/round → 404。

## 六张职业 v5 图的结果（同 scope 合计）

| 项 | 值 |
| --- | ---: |
| 敌方击杀（阵亡事件） | 825 |
| 有回放帧 | 825 |
| 阵亡时 950u 内有候选队友 | 545 |
| 被队友补掉（deaths） | 195 |
| 唯一补枪击杀（unique_trade_kills） | 171 |
| 伤到杀手但没杀死 | 76 |
| 范围内无人伤到杀手 | 292 |
| 范围内无候选 | 262 |
| `avenged_by.alive_at_death=true` | 195 / 195 |

逐图：Mirage `traded 27 / damage_no_kill 21 / in_range 无伤 39 / 无候选 46`；Inferno 374b `40 / 9 / 45 / 37`；Dust2 `36 / 15 / 64 / 58`；Anubis `36 / 9 / 49 / 43`；Inferno 9da9 `30 / 10 / 43 / 36`；Cache `26 / 12 / 52 / 42`。

## 同步修正的 M1 交易标签

- `coordinated_trade` 不再看“阵亡时最近的队友”，而看**真正杀死敌人杀手的那个补枪者**在阵亡时离多远、是否存活；`distance_at_death`/`facing_error_deg`/`hp_at_death` 写进 evidence。
- 排除**死后道具击杀**（例如 9da9 Inferno R5：flameZ 杀 xelex 后 1.23 秒 xelex 的燃烧弹反杀，不是“队友补枪”）。修正后为 coordinated 133 / late_or_bait 38 / isolated_info 21（六图）；都是启发式，**仍不是人工验证标签**。
- KDA 是全部死亡（含 teamkill/C4）；交易只算 enemy kill。

## 下一步需要人工

已生成 `54` 条分层抽样人工复核包（30 traded、12 damage_no_kill、12 no_damage_in_range；每张图 9 条；seed `20261226`），见工作区 `07_补枪质量_待人工复核_54条.csv`。还输出全部 825 条事件 `07_trade_quality_all_events.jsonl`。

**在人工标注完成前不把任何自动 response 当“好补枪/卖队友”，也不把它接到评分权重。**
