# 源码保护说明

最后更新：2026-12-20

## 现状

| 层 | 措施 | 状态 |
|---|---|---|
| 仓库 | `xiqwa/roundmind-collector` 私有 | ✅ |
| 仓库 | `xiqwa/cs-demo-analyze` 转私有（原为公开） | ✅ 2026-12-19 |
| 许可 | 根目录 `LICENSE`，All rights reserved | ✅ |
| 密钥 | `.gitignore` 屏蔽 `config.json` / `.env` / `*.key` / `*.pem` | ✅ |
| 密钥 | 已删除的 `外接AI` 内含两份真实 key，**需在服务商后台轮换** | ⚠️ 待办 |
| 水印 | 每次构建生成唯一 `build_id`，`/api/version` 可读 | ✅ 已验证 |
| 字节码加密 | PyArmor 9.3.2（试用版）加密 6 个核心分析模块 | ✅ 已验证可运行、源码不可读 |
| 打包 | `RoundMind.spec` + PyInstaller（产物只含字节码） | ✅ 可用 |

## 构建水印

```bash
python tools/stamp_build.py --stamp-only   # 只打戳
python tools/stamp_build.py --build        # 打戳 + PyInstaller 打包到 dist/
python tools/stamp_build.py --clean        # 清除水印，回到 dev-local
```

水印由 `collector/_build_stamp.py` 承载（**不入库**），`collector/build_info.py` 读取后通过 `/api/version` 暴露：

```json
{"build_id": "20261220-074012-b93211", "built_at": "2026-12-20T07:40:12+08:00",
 "fingerprint": "32b2291987e40a22", "python": "3.11.9", "platform": "Windows"}
```

`fingerprint` 是源码内容哈希，与构建号独立：版本号被删也能比对出属于哪一版。给不同客户发不同 `build_id`，外流即可定位来源。

## 字节码加密（PyArmor，已验证）

```bash
python tools/stamp_build.py --build --pyarmor
```

**实测结论**（2026-12-20）：

| 项 | 结果 |
|---|---|
| 加密前 `collector/profile.py` | 11,125 字节，明文源码 |
| 加密后同文件 | 57,800 字节，`# Pyarmor 9.3.2 (trial)` 头 + `b'PY000000…'` 二进制块 |
| 加密包能否运行 | ✅ 导入成功，权重与分数计算正常（`similarity` 返回 100.0） |
| 源码是否可读 | ✅ `inspect.getsource()` 抛 `OSError`，无法取得函数体 |
| 覆盖范围 | 只加密 6 个核心模块：`profile`/`insight`/`vision`/`death_review`/`narrative`/`player_awareness` |

**试用版限制**：对整个 `collector` 包加密会报 `out of license`（并生成 `pyarmor.bug.log`）。所以脚本默认只加密真正值钱的分析模块；其余 UI/解析模块靠 PyInstaller 只发字节码。

**环境坑**：PyArmor 默认写 `~/.pyarmor`，在受限环境下会 `WinError 5 拒绝访问`。`tools/stamp_build.py` 已自动把 `PYARMOR_HOME` 指到仓库内 `build/.pyarmor`。

## 各方案强度与代价

| 方案 | 强度 | 现在能否用 | 说明 |
|---|---|---|---|
| 私有仓库 + 许可 | ★ | ✅ 已做 | 只防"公开抄" |
| PyInstaller 打包 | ★★ | ✅ 已具备 | 只发 `.pyc`，反编译需额外工具 |
| 构建水印 | — | ✅ 已做 | 不防复制，只做溯源 |
| PyArmor 加密核心模块 | ★★★ | ✅ 已验证可用 | 试用版额度只够核心模块；完整覆盖需买授权 |
| Nuitka 编译成二进制 | ★★★★ | ❌ 缺 C 编译器 | 本机无 MSVC / gcc |
| 核心逻辑服务端化 | ★★★★★ | 需架构改造 | 客户端只传录像、拿结果，源码不下发 |

## 为什么"私有仓库"不够

Python 和前端代码在分发形态上可读：`.pyc` 能反编译，HTML/JS 直接可见。程序离开你的机器就该假设对方能读到逻辑。真正有效只有两条：**不下发**（服务端化）或**加密/编译**（PyArmor / Nuitka）。

## 待办

- [ ] 轮换 `外接AI` 用过的两个 key（OpenAI `sk-p****`、代理 `HQ/w****`）
- [ ] 若要完整加密：买 PyArmor 授权，把 `CORE_MODULES` 换成整个 `collector`
- [ ] 若要对外分发：装 VS Build Tools 后用 Nuitka
- [ ] 若要做 SaaS：把 `profile.py`、`insight.py`、`vision.py` 移到服务端
