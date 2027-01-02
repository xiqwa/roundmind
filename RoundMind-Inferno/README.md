# RoundMind-Inferno · Studio 与 POV 引擎

本机工作分支的新版入口为 `studio.html`，通过 [本地程序](../docs/STUDIO.md) 启动。以下记录是旧版的移除历史。

2026-12-27：按「除 6 号对比与训练页外所有前端页删除」的决定，3D 查看器（`Inferno.html`、`index.html`、`style.css`、场景/角色/武器/地图包、启动脚本与构建工具）已移除。

这里保留的只是 `roundmind-collector/awareness.py`（对比与训练离线报告）在生成「视角影响」时需要的烟雾/受闪引擎：

- `pov-cli.mjs`、`pov-effects.mjs`、`collision.mjs`、`smoke.mjs`
- `vendor/three.module.min.js`、`vendor/three.core.min.js`、`vendor/LICENSE`
- `assets/de_inferno.mesh`、`assets/de_mirage.mesh`、`assets/de_nuke.mesh`、`assets/de_dust2.mesh`
- `assets/demo-sample.json.gz`（POV 测试夹具）
- `tests/pov-effects.test.mjs`、`tests/fixtures/blind-handoff.mjs`、`tests/out/smoke-contrast.json`

`roundmind-collector/pov.py` 通过 `node pov-cli.mjs` 调用它（`ROUNDMIND_INFERNO_DEM` 指向真实 Inferno 录像时 `test_pov.py` 还会跑真实数据复核）。验证：

```powershell
cd RoundMind-Inferno
node --test tests/pov-effects.test.mjs
```
