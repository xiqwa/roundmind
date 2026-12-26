# 协作规范

## 访问模式（三选一，见 README 的讨论）

| 模式 | 谁能看到源码 | 适用 |
|---|---|---|
| A. 直接加协作者 | 对方看到全部 | 完全信任的搭档 |
| B. 拆分仓库 | 对方只看到 UI/解析层，核心算法在私有子模块 | 外包 / 试用期 / 不完全信任 |
| C. 只给产物 | 对方只拿打包好的程序 | 测试、演示、客户 |

当前建议：**B 或 A**。免费账户的私有仓库**不支持 GitHub 分支保护**（平台返回 403），所以"必须 PR 审核"只能靠约定。

## 分支与提交（模式 A/B 通用）

```bash
git switch -c feat/你的功能名        # 不要在 main 上直接开发
# ... 改动 ...
git add -A && git commit -m "feat: 说明改了什么"
git push -u origin feat/你的功能名
```

然后在 GitHub 上发起 PR 给 `main`，由仓库所有者合并。`main` 只接受 PR，不接受直接 push（约定，非平台强制）。

## 提交前必须通过

```bash
.venv-desktop/Scripts/python.exe -m pytest -q          # 后端 211 项
node tests/tactics-ui.test.cjs                         # 页面测试
```

新增功能必须带测试。涉及分析结论的改动，要附上**可复现的测量**（例如 `.tools/` 下的评估脚本输出），不接受"感觉更准了"。

## 禁止入库

- `config.json` / `.env` / 任何密钥（`.gitignore` 已覆盖，别用 `git add -f` 绕过）
- `data/analysis/` 缓存、`demos/*.dem` 录像（体积大，且录像版权不属于本项目）
- `collector/_build_stamp.py`（构建水印，每次构建生成）
- `build/`、`dist/`、`pyarmor.bug.log`

## 发版

```bash
python tools/stamp_build.py --build --pyarmor
```

产物的 `build_id` 会写进 `dist/`，通过 `/api/version` 可读。**给不同人发不同 build_id 的包**，一旦外流可定位来源。开发调试时用 `--stamp-only`，不要发 `dev-local` 的包给外部。

## 代码约定

- 中文注释与文档；面向未来的自己，解释"为什么"，不是"是什么"
- 分析类代码遵守项目三条硬规则：只有记录到的事实、推断必须带替代解释、缺数据写"无法核实"而不填默认值
- 不因回合输赢给选手打分；反事实只作提示；不推断视野、意图、语音
- 改动 `collector/profile.py`、`insight.py`、`vision.py` 前先看 `docs/SOURCE_PROTECTION.md`——这些是加密保护的核心模块
