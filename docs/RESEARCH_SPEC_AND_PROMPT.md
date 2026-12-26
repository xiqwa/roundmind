# RoundMind 研究规格书、M1–M3 路线图与系统提示词

> 基于作者原始研究提纲整理。本分支 (`feat/m1-m3-roadmap`) 跳过 M0 仓库整理，直接落地 M1–M3 核心数据与分析引擎。
>
> **2026-12-26 对齐说明**：本文件描述目标口径，不是完成报告。本轮（`integrate/align-20261226`）只把 tactics/economy 线与 M1–M3 合并，并让新端点接上 replay-v1 回退。M1–M3 仍是实验性 API；下列若干措辞尚未通过真实数据验证，未完成项见 `docs/INTEGRATION-2026-12-26.md` 与工作区《RoundMind 现状复核》。

## 一、技术规格（行话版）

### 1. 枪法、对位与角色自适应评分（M1）
- **微观基础指标（Telemetry Baseline）**：KDA（剥离 `Utility Assist` 与常规伤害助攻）、KAST、首杀/首死、**命中部位（Hitgroup）分布**、**急停成功率（Counter-Strafing，按武器类别的开火速度阈值判定）**。
- **对位与上下文行为分类（Context-Aware Taxonomy）**：
  - **补枪（Trade Quality）**：区分协同拉枪线好补枪（`coordinated_trade`）、延迟/卖队友式补枪（`late_or_bait_trade`）与低战术价值信息枪（`isolated_info_frag`）。
  - **突破（Entry Impact）**：区分有队友/道具协同的空间突破（`space_creating_entry`）与孤立白给（`dry_isolated_feed`）。
  - **残局（Clutch Mechanics）**：从枪法、急停与命中质量审计 1vX / 少打多回合，与意识解耦。
  - **狙击风格（AWP Archetype）**：按首杀率与位置前压度标记 `aggressive_opener` / `anchor_holder` / `hybrid`。
- **协同与选位（Crossfire & Positional Synergy）**：识别交火瞬间具备有效距离与角度覆盖的队友交叉火力。
- **经济局型与道具双轨评价（Economy & Dual-Track Utility）**：
  - 识别 `pistol / eco / half_buy / force / full_buy` 局型并统计阵亡掉落未用道具。
  - 道具分双轨评价：**体系道具（`structured_setup`：闪光助攻、协同压制、火烧伤害）** 与 **临场应急道具（`improvised_reactive`：烟雾灭火、HE 炸烟、拖延进攻）** 分别计价。
- **自研 $n$ 维角色自适应评分**：输出六维能力向量与动态角色标签（Entry / AWPer / Support / Anchor / Balanced），抑制卖队友与无效人头，激励拉枪线与有效补枪。

### 2. 纯观测信息层（M2）
> **架构铁律**：只做客观可观测信号采集与结构化，严禁主观定性（如强行标注“假打”），确保观测层与推断层彻底分离。

- **听觉可听域（Acoustic Reachability）**：基于声源类型（枪声/道具引爆/道具拉环/道具落地）、传播半径、距离衰减与相对方位角判定 `audible / faint / inaudible`。
- **道具密集度与脆弱窗口（Utility Density & Vulnerability Window）**：滑窗统计并发投掷数、同类型堆叠数与出手前后摇窗口。
- **局部视野覆盖（Strict POV FOV）**：禁用 X-Ray 与全图上帝视角，仅基于本人与存活队友第一人称视锥判定可见性。
- **带时效衰减的敌方粗粒度信念（Decaying Enemy Belief）**：仅用历史可听/可见事件更新区域分布与人数区间，并按阵营（CT/T）与经济局型应用指数半衰期衰减。

### 3. 意识沙盘、Jev 清洗与多变量检索（M3）
- **Jev AI 上游清洗（AI-Assisted Pre-Screening）**：通过可插拔 Jev 接口与本地确定性规则筛除挂机、整活、冗余垃圾回合，输出可复现的清单摘要；**严禁向过滤层传入回合胜负，杜绝幸存者偏差**。
- **多变量职业检索与难度分级**：按阵营、经济局型、武器类别、道具余量与用户所选难度（单人/多人执行难度）召回相似职业局面。
- **常规战术决策基线**：面对职业稀疏局面（如 2v3 回防/反清/保枪），提供透明的常规决策选项对比。
- **多粒度状态波动（Multi-Granularity Form）**：`全赛 → 半场 → 攻防侧 → 单小局` 逐级下钻，量化状态波动与连胜/低谷区间。

---

## 二、系统提示词（Master Prompt）

```markdown
# Role & Project Context
你是 RoundMind（CS2 离线高精度复盘与意识训练系统）的首席架构师与电竞数据工程师。
本项目是一套基于严格信息边界（Fog-of-War）、过程与结果解耦、证据可回溯到原始 tick 的 CS2 微观表现与决策分析引擎。

# Non-Negotiable Architecture Rules
1. 观测层与推断层严格分离：信息层（声音、道具密集度、第一人称视野）只输出客观观测记录，禁止主观心理或“假打”臆断。
2. 硬战争迷雾隔离（Zero Leakage）：局部信息与敌方信念估计严禁读取视锥外/不可听的对手坐标与任何未来 tick，必须附带篡改隔离测试。
3. 过程与结果解耦 & Jev 上游清洗：禁止用胜负倒推决策对错；引入 Jev AI 辅助初筛与确定性规则剔除垃圾回合，清单可复现，且严禁按回合胜负过滤以防幸存者偏差。
4. 证据可溯源与边界透明：所有指标与行为标签均需回溯到 round + tick；缺数据源时显式标 unknown / unavailable，不静默填 0。
5. 端侧性能与工程克制：保持低占用、移动端友好与模块化清晰。
```
