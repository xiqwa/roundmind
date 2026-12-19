# 科隆 Major 2026 决赛回归

样本来自用户提供的 RAR。解包后的录像保存在工作区的 `demos/cologne-major-2026-final`，录像补丁为 14165。Mirage、Anubis、Inferno 每张图均解析到 10 名选手、21 个完成回合及完整回放，比分总数为 13:8，与 [比赛记录](https://www.hltv.org/matches/2395002/furia-vs-falcons-iem-cologne-major-2026) 一致。

| 地图 | 敌方击杀 | 道具投掷 | C4 事件 | 第 12 回合抽样 tick |
|---|---:|---:|---:|---:|
| Mirage | 133 | 453 | 84 | 82583 |
| Anubis | 137 | 471 | 76 | 93414 |
| Inferno | 131 | 530 | 93 | 102606 |

每行抽样 tick 均有十人状态。击杀总数按 RoundMind 的敌方击杀口径，C4 包含拾取、掉落、安装、拆除和爆炸。

旧解析逻辑对部分 SourceTV 回合结束事件使用了已递增的计数，导致 Mirage 找不到可配对的回合。现在以非热身的原始 tick 配对回合开始、冻结结束与回合结束，回合编号取冻结结束时的计数。

Windows 回归运行了 55 项测试，全部通过。**2026-11-22 复跑**：全套 67 项通过、0 跳过（`python -m pytest -q`，用时约 56 秒）。

复现不再需要手工设环境变量：`tests/conftest.py` 会自动发现 `demos/cologne-major-2026-final` 与 `demos/inferno-d38abdf7595c.dem`，样本存在就运行、不存在才跳过，显式设置 `ROUNDMIND_TEST_COLOGNE`、`ROUNDMIND_TEST_INFERNO` 时以显式值为准。

上表的每图数字已固化进 `tests/cologne-baseline.json`（击杀、投掷、C4 数量与第 12 回合抽样 tick，另含 sha256、回合数与比分）。数字变化会让测试失败，避免回归悄悄失效；人工确认新数字后，用 `ROUNDMIND_BASELINE_WRITE=1 python -m pytest tests/test_cologne_final.py` 重写基线。

打包后的 Windows EXE 也分别解析了三张图，每张图均生成 21 个回合的回放。二进制校验值见 [BASELINE.md](BASELINE.md)。本次用途是本地回归，职业对标目录未登记这批录像。

## 界面与地图覆盖

用 Chromium 验证了桌面内嵌界面所使用的比赛中心。从三个独立的比赛卡片进入第 12 回合的击杀时间轴，点击回放后，依次切换 3D 轨道视角、重建 POV 和 2D。每次切换后，事件 ID、原始 tick、选手 SteamID 与实际采样 tick 均保持一致。

| 地图 | 击杀 ID | 原始 tick | 选手 SteamID |
|---|---:|---:|---|
| Mirage | 73 | 82583 | 76561198134401925 |
| Anubis | 74 | 93414 | 76561198134401925 |
| Inferno | 75 | 102606 | 76561198134401925 |

有三图缓存的本地服务可用 `node tests/p01-ui-smoke.mjs <调试端口> --cologne` 复现。接口 `/api/maps` 的验证记录累计覆盖三张地图、五份录像、95 回合。地图资源版本仍单列。

从三张图的 C4 时间轴点击安装事件，播放器分别在 Mirage 39930、Anubis 5622 和 Inferno 6167 找到同 tick 的位置状态。最新 EXE 已验证内嵌地图覆盖表与工作区清单一致。
