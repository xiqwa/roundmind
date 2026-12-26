# 2026-12-26 对齐与融合记录

分支：`integrate/align-20261226`。本轮只做「把三条线放到同一棵树 + 让新 API 接上本机已有数据路径」，**不包含评分口径/缺陷修复**。

## 合并了什么

- 基线：GitHub main `b0e713b`（PR #4）。
- 合入 `feat/tactics-and-economy` `c16c169`（合并提交 `556ac63`）。
- 再按本机 `roundmind-collector` 内层仓库 `dbf31f7` 的 tracked files 覆盖：225 个文件，其中相对合并 state 有 6 个真实内容差异、128 个新增文件（含 12-20 的作者协作/源码保护/意识分析等提交）。
- 顶层 `README.md` / `.gitignore` / `Open-RoundMind.cmd` 采用本机最新版本。
- 合并后保留：M1–M3 模块与测试、`docs/RESEARCH_SPEC_AND_PROMPT.md`、tactics / economy / practice / awareness 等功能，以及 12-20 本机新增的 `build_info` / `death_review` / `insight` / `narrative` / `player_awareness` / `profile` / `vision` 等。

## 必要适配

- `analysis_web.py` 的 m1/m2 端点改用 `readable_replay_path(CACHE, digest)`（而不是只认 replay-v2 的 `replay_path`），与本机其他读 replay 的端点一致。
- 对 `build/cologne-final/analysis` 的 v4 缓存 + replay-v1：
  - `/m1` 的 crossfire evidence 从 0 恢复为 66（374b）/ 74（899）；
  - `/m2` 从 `listener_not_sampled` 恢复为 `status=ok`。
- **未改**任何评分权重、阈值或标签定义；也**未修**上一轮复核中的 P0 缺陷。

## 验证

- 全量 `pytest -q --disable-warnings`：**206 passed, 13 skipped, 1 warning in 8.13s**（集成 worktree）。
- 真实 API smoke（TestClient，`ROUNDMIND_CACHE` 指到 `build/cologne-final/analysis`）：
  - `374b2f60…`：overview 200；m1 200（10 players，crossfire evidence 66）；m2 200（status ok）；m3 200。
  - `89907025…`：overview 200；m1 200（10 players，crossfire evidence 74）；m2 200（status ok）；m3 200。

## 仍未对齐（下一步）

- **economy 两套口径仍然并存**：`economy.py` 按人均装备（2000/4000，`full/force/eco/pistol`）；`m1_micro.classify_economy_tier` 按队总装备（6500/13500/19500，`half_buy/full_buy/...`）。本轮没有强行统一（会改现有页面与评分口径）。
- 上一轮复核的 P0 缺陷仍在：M1 的 teamkill alive、过滤不一致、无数据默认分/unknown、`unused_on_death` 恒空、`flash_assist` 未入 utility、角色只有 3 类；M2 的默认 economy、belief 混层；M3 的 Jev/自检索/`pro_hard` 死分支。
- 新端点没有 UI 入口，README 暂未补 M1–M3 说明。
- `docs/RESEARCH_SPEC_AND_PROMPT.md` 已加「目标口径，不是完成报告」的提示。

下一步按复核报告 P0：先修口径与数据可信性，再谈评分和检索。
