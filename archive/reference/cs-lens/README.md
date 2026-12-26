# CS Lens

这是旧原型，保留作参考。最新版验收入口见 [RoundMind](../../README.md)。以下命令从本目录运行；真实 Mirage 样本与 RoundMind 共用。

职业样本来源队列见 [PRO_SAMPLES.md](PRO_SAMPLES.md)。职业参考已改为按 `cslens/pro_weights.json` 中的 2025 年度榜加权中位数：前3名2.0、4–10名1.5、11–20名1.2、其他1.0。同一选手的多个样本分摊总权重；报告与 coach.json 显示贡献者、权重和来源。此权重是项目设计，不是 HLTV 官方公式。旧文中的“中位数”现指加权中位数。

## 个人综合诊断与职业对比

报告新增站位、选位、对枪、道具四个维度的个人诊断，并导出完整 `coach.json`。包括脱节时间、队友距离、孤立阵亡、阵亡被补枪率、预瞄偏差、伤害到击杀时间、首杀对决、闪光效率、队闪与道具伤害。

先用 `analyze` 解析自己已下载的职业比赛 demo，再把其 JSON 导入：

```powershell
python -m cslens analyze ../../demos/pro_match.dem --out out/pro_match
python -m cslens report out/test_demo/analysis.json --player "123" --pro-analysis out/pro_match/analysis.json
```

`--pro-analysis` 可多次指定；请确认导入的确为职业比赛。只比较同地图、同规则推测角色，显示每项的有效选手场次样本数、中位数与差值。不会将当前比赛与自身比较。不匹配或缺失数据时不生成职业差距。当前参考尚未按攻防侧、武器和装备匹配，少量样本仅用于提示复查，不提供职业能力评分。距离也无法证明视线、掩体或暴露角度是否合理。

没有真实样本时仍可查看自己的指标、首个接触事件、区域分布和通用训练；报告明确区分通用建议与职业差值提示。

输入 CS2 `.dem`，输出中文离线复盘报告与可追溯的分析 JSON。当前提供规则分析、热力图、回合时间线、队伍与选手筛选、职业录像学习入口。AI 接口仍按交接要求暂停。

## 安装与运行

建议 Python 3.11，在项目目录运行：

```powershell
python -m pip install -r requirements.txt
python -m cslens analyze ../../demos/test_demo.dem
python -m cslens analyze ../../demos/test_demo.dem --team A --player "123" --out out/selected
python -m cslens report out/test_demo/analysis.json
```

默认输出到 `out/<demo 文件名>/`：`analysis.json`、`report.html`、`heatmaps/*.png`。HTML 内嵌所有图片，复制单个 HTML 即可离线阅读。外部选手资料与 POV 搜索需要联网。`report` 子命令无需导入解析依赖；它从 JSON 所在目录的 `heatmaps` 文件夹读取已有图片。

`--team` 接受 A/B 或完整队名，`--player` 接受完整选手名。筛选影响选手、概览、热力图和问题展示；队伍对比和回合时间线保留全场上下文。JSON 始终保留完整比赛。

## 获取自己的 demo

在 CS2 的观看比赛 / 我的比赛记录中选择可下载的比赛录像，下载后在 Steam 游戏目录的 `game/csgo/replays` 中查找 `.dem` 文件。游戏界面入口可能随版本变化；若官方记录未提供下载，可从对战平台的比赛记录下载录像。压缩文件应先解压得到 `.dem`，再把路径传给命令行。

## 验证

```powershell
python tools/smoke_test.py
python -m unittest discover -s tests
```

本次已验证 Mirage 测试 demo：10 名选手、10 回合、8:2，生成 12 张热力图。职业 RAR 下载不完整，尚未验证职业长局与断线重连。

若受限进程里 `platform.machine()` 返回空字符串，Polars 可能报 `unknown feature flag: 'sse3'`。本机为 x64 Windows，在该进程执行 `$env:PROCESSOR_ARCHITECTURE='AMD64'` 后可正常运行；一般 Windows 终端不需要此设置。不要直接跳过 CPU 能力检查。

## 指标限制

伤害事件命中率为伤害事件数 / 开枪数，不等于弹道命中率。预瞄、区域和角色为近似估计。缺失数据与 0 区分展示；阈值为经验值，尚未经过职业样本校准。部分 finding 只提供回合定位，需要回看事件确认。多层地图雷达高度尚未处理。SteamID 使用精确整数转换，不经过浮点型 `to_pandas()`。

职业学习示例与官方资料来源见报告，不作为本场判断或职业统计基准。
