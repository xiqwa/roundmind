# 用服务器跑 RoundMind 职业 demo 下载

把 HLTV 全自动下载脚本放到云服务器上 24 小时跑，不占自己电脑。
以阿里云 ECS（Ubuntu）为例，其他云厂商步骤基本一样。

## 先说清三件事

1. **带宽**：一场职业 demo 压缩包约 300MB–1.3GB。3Mbps 带宽下 770MB
   大概要 35 分钟；想快就把带宽升到 10Mbps 以上（阿里云可临时升带宽，
   按小时计费，用完降回去）。
2. **内存**：下载脚本用 Playwright 开真浏览器过 HLTV 的 Cloudflare 检查，
   2GB 内存能跑但紧，建议加 2GB swap（安装脚本会自动加）。
3. **地区**：国内服务器访问 HLTV 可能慢或被拦。先跑 `--recent 1` 验证
   一场，通了再挂定时任务；不通就换香港/新加坡等境外地域的机器。

## 一、准备服务器

- 系统：Ubuntu 22.04 / 24.04 / 26.04，2 核 2GB 起步
- 安全组：放行 22 端口（SSH），来源建议只填你自己的 IP
- 登录：阿里云控制台 → ECS → 实例 → 远程连接（Workbench），
  或本地 `ssh root@<公网IP>`

## 二、一键安装

把本目录的 `install.sh` 传到服务器后执行：

```bash
bash install.sh
```

它会做：装 Python3 / pip / p7zip（解 RAR）/ git，加 swap，
装 Playwright 和 Chromium，把下载脚本放到 `~/roundmind/tools/hltv-demo-downloader/`，
demo 默认下到 `~/roundmind/demos/`。

如果仓库是私有的，脚本文件需要你手动传上去（scp 或 Workbench 上传），
或者在服务器上用 GitHub 令牌 clone 私有仓库。令牌不要写进任何文件提交回仓库。

## 三、先验证一场

```bash
cd ~/roundmind/tools/hltv-demo-downloader
python3 hltv_demo_downloader.py --recent 1
```

看到 `~/roundmind/demos/` 里出现 `.dem` 文件，就是通了。
只下指定地图、队伍、赛事的用法看下载脚本自己的 README。

## 四、挂定时任务（每天自动下）

```bash
crontab -e
```

加一行（每天凌晨 3 点下最近 5 场，日志写到文件）：

```
0 3 * * * cd ~/roundmind/tools/hltv-demo-downloader && python3 hltv_demo_downloader.py --recent 5 >> ~/roundmind/download.log 2>&1
```

脚本会跳过已下过的文件，不会重复下。

## 五、把 demo 拿回本地分析

```bash
scp root@<公网IP>:~/roundmind/demos/*.dem ./
```

或者直接在服务器上跑 RoundMind 分析，只把报告拿回来。

## 常见问题

- **HLTV 打不开 / 一直转圈**：多半是地区或 IP 被 Cloudflare 拦。
  换境外地域机器，或降低频率（脚本默认单并发、间隔 3 秒，别改快）。
- **RAR 解不开**：确认装了 p7zip-full（`7z` 命令可用）。
- **磁盘满了**：demo 很占地方，定期清理 `~/roundmind/demos/` 里
  分析完的原始包，只留 `.dem` 或分析结果。
- **别把服务器密码 / 令牌发到聊天或提交进仓库。**
