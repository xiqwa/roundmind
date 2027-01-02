# RoundMind Studio · Demo 精研版

本版本在现有 Collector 和 RoundMind-Inferno 上实现，沿用主项目的离线地图和读取器。导入录像后先看一局怎样发生，再从场次、事件和选手追查证据。目录名及 DTO 中的 training 沿用项目内部命名。

## 逐局复盘

1. 「回合」从首杀、补枪、存活人数、下包或残局串到结局。点片段回到原时刻，也能连看。打开双方视角，比较交火前两人的同一帧。点击一人的信息，会退出双屏、保留时刻并隐藏另一方。角色的步态、蹲姿、持枪、开火和投掷为历史位姿与事件重建的示意。
2. 「信息」先隐藏对手。样例定位选区域估计，R1 Volt 3953 可核对 B 小与下水道一带的枪声。按 650 u 格汇总脚步、枪声和出手代理。未观测到的区域人数未知。另行离开观测，才显示同刻实录、命中和漏估。估计未跨场校准，不进入本人原始记录。
3. 「道具」区分出手、飞行、作用位置与人员影响。R2 11620 的双屏对应 Sage 和 Iris，受闪 3.34 秒来自录像。烟、雷、闪按实体关联，起火与轨迹按时空近邻推定。爆点与弹跳不推人数。无受影响对手证据时，保留当前时刻。
4. 「枪法」按交火、射击和情境查看。R5 Pulse 首轮交火后，Kite 在 29528 越线，可追查推进距离。夹角候选同时检查几何、朝向及烟闪。角色雷达保留证据和样本量，未验证的战术意图不打分。

## 桌面版

保留整个 RoundMind 目录，运行 RoundMind.exe。默认只在 127.0.0.1 上服务，优先使用 17319 端口。可从命令行传入 --no-browser、--port 及 --idle。用 Chrome 或 Edge 查看。当前服务保留两份内置样例和最近一次导入的观测索引。切换外部录像会替换旧索引，重启后重新导入。

## 源码版

在主库根目录执行以下 PowerShell 命令。使用 64 位 Python 3.13，测试使用 Node 和 Chrome。原仓库须包含 demos/test_demo.dem、RoundMind-Inferno/assets/demo-sample.json.gz、碰撞网格和 vendor 下的依赖。若用 Git LFS 管理大文件，请确保已取回原始文件。

```powershell
py -3.13 -m venv .studio-env
$python = (Resolve-Path ./.studio-env/Scripts/python.exe).Path
& $python -m pip install -r roundmind-collector/requirements-analysis.txt
& $python -B roundmind-collector/studio_build.py
& $python -B roundmind-collector/studio_server.py
```

独立服务启动后自动打开默认浏览器。已在本机 FastAPI 分支共享读取和过滤逻辑。样例构建会在 assets 下生成 studio.json.gz 和 pro.json.gz，未纳入补丁。

## 精研版入口

启动后默认进入片头，另开本机地址时可在地址末尾加 `#reel`。轻点左上角品牌图标可返回。首页片头与宣传片均采用 Valve 官方 CS2 实机镜头独立剪辑，沙盘与数字来自 Demo。内置素材仅用于本项目，保留公开出处。对局分析以同一时刻的回放、记录与估算为准。

- 同一颗闪，三个人。R1 的 4213 查看三份时长、朝向、遮挡和后续记录。受闪时长与亮度上限均不能恢复实际白屏。
- 受闪前后的 13 枪。R4 Nova 的第 7 枪在 24004，回查 24003 可核对此前已经发生的受闪。
- 看清每一步走位。载入内置 RM-16 或单套蒙皮骨架的 GLB 2.0 文件。上限 48 MiB，使用 T 或 A 字形，内嵌几何。支持一部分 Valve、ValveBiped 与 Mixamo 关节命名。未验证官方模型，不能直接导入 VPK 或 VMDL。手动检视为演示。可用选手本机 MP4 或 WebM 手动同步。
- 墙后有几个人。R1 的 3953 冻结本人当时的观测，点开后续三秒再看实际动作。进入[意识研究](STUDIO-GAMESENSE.md)查看数据边界与对照研究计划。当前没有职业路径检索或决策总分。

## 打包与复测

先完成源码版样例生成。在仓库根目录的 PowerShell 中，继续使用前文的 Python 环境。第一行生成内含匿名 Mirage 9 局的离线 HTML。导入其他录像需服务器或 Windows 目录版。后两步 Windows 构建和实导验证会更新 `tools/studio/dist/RoundMind`。

```powershell
& $python -B tools/studio/offline.py
& $python -B tools/studio/test_server.py
& $python -m pip install pyinstaller
& ./tools/studio/build.ps1 -Python $python
& $python -B tools/studio/test_server.py --frozen
```

## 检验路径

1. 在 Mirage 样例打开全场事件索引。首杀方拿下 8 / 9 个有效回合。点首条进入 R1 tick 3086，枪法对位可回到受伤前快照。点回放片段从前三秒播放至后两秒。G 定位，左右键单步，空格播放，F 展开。
2. 样例定位选择烟雾，R1 的 Atlas 在 3325 tick 的中央视线透射率约 0.84%。信息里点查证据，输入“这颗烟挡住视野了吗”，点原始采样跳回。G 输入 3326，位置采样仍应是 3325。导出 JSON 的 record 和 [本机接口](STUDIO-API.md) 可对照。
3. 查看受闪样例，R1 tick 4214 剩余约 3.66 秒。查看补枪样例，R6 两条阵亡相差 238 tick。切换到 Inferno 时缺少的枪法明细和投掷保留缺失。
4. 导入未压缩的 CS2 .dem 文件，最大 2 GiB。当前地图为 Mirage、Inferno、Dust II、Nuke。导出 HTML 报告，无需保留页面连接。用户导入录像的报告可能包含原昵称。

## 数据边界

- studio_build.py 负责转换、匿名样例别名和两个位置编码的解码。Studio 以 64 tick/s 处理当前 CS2 原始样例。studio-core.mjs 查找不晚于请求时刻的最后一份快照，显示插值不回写。
- studio-summary.mjs 生成整场、回合和事件统计。studio_training.py、studio-mechanics.mjs、training.mjs 处理对位、补枪、狙击、残局、突破、交叉火力与角色的赛后上下文。补枪按同回合 5 秒，反杀 tick 必须在阵亡后，且间隔不大于 320 tick。旧版角色总评分停用。
- 信息页隐藏敌方人物、事件和未来标记。本机 POST /api/observation 仅返回本人历史、己方近期投掷和本人受闪等 L1 原始数据，不承担 L2 空间计算。浏览器负责本地几何、烟、声音和时效估算。主回放本身含完整赛后数据，不能把整个页面当作外部模型的权限边界。
- studio-intent.mjs 内含 BAAI/bge-small-zh-v1.5 的预计算短语表及许可。根据 184 个领域短语与 20 个参考问句的相关性和关键词分流，studio-evidence.mjs 组织当前证据及回跳。未提供在线问答、实时完整模型、战术预测或实时对局接入。

## 测试

```powershell
node --test RoundMind-Inferno/tests/*.test.mjs
Push-Location roundmind-collector
& $python -B -m pytest -q --ignore=tests/test_analyzer_worker.py --ignore=tests/test_remote_analysis.py
Pop-Location
```

上述两份旧测试依赖基线中缺失的 client 模块，未计入通过数。增量包的接入说明另列独立审计、数据样本和打包步骤。录像、几何、程序和宣传片均为本机验收用途。
