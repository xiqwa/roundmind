# HLTV 职业 demo 全自动下载

两边都自动，不用手动复制链接：

1. **找比赛自动**
   - `--recent N [--team 队名] [--event 赛事关键词]`：真实浏览器（Playwright，优先系统 Chrome）打开 HLTV 结果页，翻页收集比赛链接并按队名/赛事过滤。
   - `--liquipedia "EXTREMESLAND/2026"`：Liquipedia 公开 API 读赛事页，自动提取每场的 HLTV 比赛 ID（不需要浏览器）。
2. **下载自动**：同一浏览器打开比赛页，等正常 Cloudflare 浏览器检查通过，点击 Demo download 保存压缩包；然后自动解压、按地图过滤（默认 inferno/mirage/dust2/nuke）、跳过已下载、3 秒间隔、单并发。RAR 需要系统装 7-Zip/unrar，zip/gz 原生。

没有验证码破解、代理池、指纹伪装；就是正常浏览器访问，礼貌限速。

## 安装（自己电脑上一次）

```bash
pip install playwright
playwright install chromium   # 已装 Chrome 可跳过，脚本优先用系统 Chrome
```

## 用法

```bash
python3 hltv_demo_downloader.py --recent 5
python3 hltv_demo_downloader.py --recent 10 --team TYLOO
python3 hltv_demo_downloader.py --liquipedia "EXTREMESLAND/2026" --limit 3
python3 hltv_demo_downloader.py
```

.dem 落在同目录 `demos/`。旧模式（比赛 URL / --demo-url / --links-file / --html-file）仍可用。

## 验证状态（2026-12-30）

- Liquipedia 自动发现实测通：EXTREMESLAND/2026 自动列出比赛（2401357、2401358、2401361…），决赛 TYLOO vs BC.Game（2401379）比赛页确认有 Demo download（Inferno+Cache）。
- 单元测试全过（链接抽取、队名/赛事过滤、地图过滤、zip 解压、Cloudflare 识别）。
- 浏览器下载段在云端沙箱无法实测：沙箱 Chromium 无外网（ERR_INTERNET_DISCONNECTED），且禁止下载自带 Chromium；脚本直连 HLTV 为 403 Cloudflare。在自己电脑跑 Playwright + 真实 Chrome 属正常浏览器访问，预期可通，但尚未在真实电脑验证下载成功。首次建议 --recent 1 有头浏览器先验一场，通了再加 --headless。
