# GitHub 同类项目核对（2026-11-01）

后续开发原则：先核对同类项目的现有能力、实际源码与许可证，再决定直接调用、借鉴或自行补充。以下是仓库首页及 README 层面的核对，未宣称已经集成其源码。

| 项目 | 已核实能力 | 本项目的使用决定 |
|---|---|---|
| [pnxenopoulos/awpy](https://github.com/pnxenopoulos/awpy) | Python CS2 解析、分析、可视化；MIT | 保持为现有解析依赖。指标与地图处理优先检查库内已有接口和示例，避免重复解析 |
| [LaihoE/demoparser](https://github.com/LaihoE/demoparser) | Rust 解析核心，Python/JS 查询接口，事件、tick、连接状态、队伍等字段；MIT | 作为需要补充底层字段时的候选，不为已有可用流程整体换解析器 |
| [akiver/cs-demo-manager](https://github.com/akiver/cs-demo-manager) | Counter-Strike demo 管理桌面应用；MIT | 后续下载、比赛管理与复盘交互优先核对其源码和开发文档；当前不引入完整桌面应用依赖 |
| [mano1233/cs2-analyzer](https://github.com/mano1233/cs2-analyzer) | README 描述 aim、utility、role 的持续统计与报告流程 | 与本项目方向接近，列为源码对照候选；尚未核实许可证，不直接复制代码 |

搜索出现的 `benginN/csfreezetime` 本次打开返回 404，不能以搜索摘要视为已可用依赖。此前误试的 `awpy/awpy` 并非安装包元数据指向的仓库；正确来源是 `pnxenopoulos/awpy`。

当前实现已直接依赖 awpy；新建的报告是本地中文单文件输出适配。下一阶段优先对照现有仓库校准首杀、补枪、KAST 的定义与回合过滤，随后再研究职业 demo 下载与二维回放。任何源码移植都记录来源、版本与许可证。
