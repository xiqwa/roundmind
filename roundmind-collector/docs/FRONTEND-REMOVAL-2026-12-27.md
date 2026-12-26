# 前端收口：只留 6 号「对比与训练」（2026-12-27）

决定：用户确认「除 6 号外所有前端页都删」。保留离线单文件「对比与训练」
（`awareness_template.html` + `awareness.py`）。

## 删除的页面

| 原编号 | 页面 | 删掉的源头 |
|---|---|---|
| 1 | 比赛工作台（`/`） | `collector/analysis.html`、`workspace.css`、`replay.js`、`replay3d.mjs`、`combat.js`、`aim.js`、`coordination.js`、`agent.js`、`collector/vendor/three/` |
| 2 | 战术识别（`/tactics`） | `collector/tactics.html` |
| 3 | 意识回放（`/awareness`） | `collector/awareness.html` |
| 4 | 训练提示（`/practice`） | `collector/practice.html`、`collector/practice.js` |
| 5 | 3D 查看器 | 本机 `RoundMind-Inferno` 的页面、贴图/模型/地图包/构建（不进本 git 库） |
| — | 旧孤儿页与孤儿资源 | `RoundMind.html`、`RoundMind-Inferno/tactic-b-rush.html`、`collector/docs/UI-THEME-2026-12-26.md` |

删除的 UI-only 测试：`tests/p01-ui-smoke.mjs`、`tests/practice.test.cjs`、`tests/tactics-ui.test.cjs`、`tests/test_ui_theme.py`。

## 保留 / 改动

- **6 号**：`awareness_template.html`、`awareness.py`、`pov.py` 不动（页面与生成逻辑均保留）。
- `roundmind-collector/collector/analysis_web.py`：移除页面路由 `/`、`/assets/{name:path}`、`/replay.js`、`/workspace.css`、`/replay3d.mjs`、`/vendor/three/{name}`、`/combat.js`、`/aim.js`、`/coordination.js`、`/agent.js`、`/tactics`、`/awareness`、`/practice`、`/practice.js`、`/viewer/{asset:path}`、`/api/analysis/{digest}/viewer/{number}`。分析、回放、战术、道具、M1–M3 等 **JSON API 全部保留**；`/api/analysis/{digest}/mesh` 保留（几何测试还在用）。
- `roundmind-collector/README.md` 与根 `README.md`：根 README 重写为「对比与训练」单入口；collector README 保留 API/指标文档。
- 本机 `RoundMind-Inferno`：只保留 6 号烟雾遮挡/受闪引擎所需文件：`pov-cli.mjs`、`pov-effects.mjs`、`collision.mjs`、`smoke.mjs`、`vendor/three.module.min.js`、`vendor/three.core.min.js`、`vendor/LICENSE`、`assets/de_{inferno,mirage,nuke,dust2}.mesh`、`assets/demo-sample.json.gz`、`tests/pov-effects.test.mjs`、`tests/fixtures/blind-handoff.mjs`、`tests/out/smoke-contrast.json`。其余约 8.7 GB 的页面/查看器/构建/贴图包已删。`smoke.mjs` 用 `backups/before-controls-fix-20261121/RoundMind-Inferno/smoke.mjs` 恢复（当前被删版本已不可得；此版本使 16 项 POV 引擎测试全过）。
- 重建 3D 查看器的 `Inferno.html`、`index.html`、`tactic-b-rush.html` 已删。

## 验证

- `pytest -q`：**217 passed, 13 skipped**（在删除页面路由与 UI-only 测试后的 public worktree 上）。
- `node --test RoundMind-Inferno/tests/pov-effects.test.mjs`：16/16 通过（保留的 POV 引擎自足）。
- 原 `test_position.py` 的 mesh API 断言：保留 mesh 接口后通过。
- 页面/静态文件路由查询：`/`、`/tactics`、`/awareness`、`/practice`、`/replay.js`、`/workspace.css` 等全部 404（由 Starlette 默认行为）。

## 未做 / 注意

- 分析 API 的 `viewer_available` / `viewer_exact` 字段、`collector/viewer_bridge.py` 未删（纯 JSON 字段，始终 false）。
- `awareness.py --viewer` 选项仍存在，但指向已删除的查看器（保留兼容解析；生成 `viewer: null` 时页面不会显示入口）。
- `collector/desktop.py` / `browser.py`、`Open-RoundMind.cmd` 等启动脚本未删，启动后 `/` 已 404。
- 3D 查看器不在 GitHub 仓库里（仅本机），删除只影响本机；上面「保留」的 POV 引擎同样只在本机。
