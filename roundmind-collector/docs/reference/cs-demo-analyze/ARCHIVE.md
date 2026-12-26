# cs-demo-analyze 归档

原目录：`C:\csdemo分析\cs-demo-analyze`（独立 git 仓库，2026-12-19 归档后删除）
原仓库：https://github.com/xiqwa/cs-demo-analyze（已转为私有）

**为什么不合并代码**：该工程的 README 明确写着"独立参考工程，不是交付主线"，
它自己实现了一套 Demo 解析与枪法统计（`apps/api/roundmind/parser.py`、`aim.py`），
与主线 `roundmind-collector` 的 `collector/demo.py`、`aim.py` 重复。
两套实现并存会导致"哪套是验收依据"不清，所以这里只保留**设计文档与接口契约**，
代码不并入主线。

保留内容：
- `*.md`：INF-01/INF-02、PAR-04、aim-alpha 的契约与交付文档
- `*.json`：健康检查响应 schema
- `README-原工程说明.md`：原工程自述

如需查看原代码，见备份 `.tools/archive-20261219-233957.zip`。
