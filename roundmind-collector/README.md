# RoundMind 本地分析端

[返回公开版首页](../README.md) · [角色与报告](COACH.md) · [战术口径](TACTICS.md) · [历史导览](../docs/archive.md)

`opt/share` 用于公开分享，`opt/integrated` 用于集成。桌面外壳和浏览器使用 [analysis_web.py](collector/analysis_web.py) 与 [analysis.html](collector/analysis.html)。本地复盘无需部署下载队列或远程解析服务。

## 安装与启动

在仓库根目录执行 `git lfs pull`，再进入 `roundmind-collector`。以下 PowerShell 命令使用 Python 3.13，桌面版还需要 WebView2。

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-desktop.txt
.\.venv\Scripts\python.exe prepare_assets.py
.\.venv\Scripts\python.exe -m collector.desktop
```

[prepare_assets.py](prepare_assets.py) 从 P07 读取同版本雷达、碰撞网格和清单，从 P02 读取验证记录，只补缺失文件。若提示缺少资源，先确认归档完整且 LFS 文件已拉取。源码版可用 `ROUNDMIND_HOME` 和 `ROUNDMIND_CACHE` 指定本地目录。便携模式将本地数据保存在 `local-data`，请将其排除在发布包之外。

开发页面可单独启动，随后浏览 [本机工作台](http://127.0.0.1:8766/)。

```powershell
.\.venv\Scripts\python.exe -m uvicorn collector.analysis_web:app --host 127.0.0.1 --port 8766
```

## 操作与排查

| 操作 | 预期行为与边界 |
| --- | --- |
| 比赛库 → 看回放 | 取最近一场的首个可回放回合。有首个击杀者采样时，跳到击杀前约 0.4 秒，最早到回合开始。网格可用时切换为 3D 跟随。无可用回合时进入数据页。 |
| 我的比赛 → 打开复盘 | 支持地图、选手、文件搜索和录入日期筛选。先进入数据页，再查选手报告、枪法、交火、道具和队伍协同。点击证据按回合与原始 tick 定位。 |
| 2D 雷达 → 3D 自由 | 对照队形与空间遮挡。拖动旋转、滚轮缩放，可在画面设置中重置镜头和水平剖切。 |
| 3D 跟随 → 画面设置 → 跟随距离 | 肩后、中景、远景对应近、中、远三档。镜头根据网格缩短距离或调整角度。短暂丢失采样、阵亡和无可用位置分别提示，必要时退回全景。 |
| 第一视角（POV） | 读取位置、眼高及俯仰、朝向。缺必要采样时该视角不可用。水平剖切禁用。镜面与倒放用于比较已有轨迹，无法预测另一条路线的结果。 |
| 战术 → 战术库 / 本场回合 | 九图知识库独立可查。选择比赛后按回合检查进攻分路、道具波次、下包、CT 站位与转点。结合阵营职责、置信度和替代解释阅读。 |

## 数据流与接口

[demo.py](collector/demo.py) 解析原始事件，[replay.py](collector/replay.py) 按回合提供位置采样。[replay.js](collector/replay.js) 管理播放进度、选手和证据跳转，[replay3d.mjs](collector/replay3d.mjs) 负责场景和相机，[coach_tactics.js](collector/coach_tactics.js) 组织报告和地图面板。

先通过 `GET /api/matches` 获取比赛摘要标识。下表的 `{id}` 为该标识，缩写 `…` 代表 `/api/analysis/{id}`。

| 请求 | 用途 |
| --- | --- |
| `POST /api/analysis` | 发送原始 Demo 字节，类型为 `application/octet-stream`，单文件上限 1 GiB。按内容摘要复用缓存。 |
| `GET …/overview`、`GET …/quality` | 核对比赛概览、解析字段及可回放回合。旧缓存缺字段时从源文件重新解析。 |
| `GET …/replay/{round_number}`、`GET …/mesh` | 按回合读取采样，按地图加载网格。 |
| `GET …/coach`、`GET …/coach/cards?player={player_id}` | 整场报告、单人阵亡与改进证据。 |
| `GET /api/tactics/maps`、`GET /api/tactics/maps/{map_name}` | 查询地图清单和具体战术条目。区域约定见[地图字段](collector/tactics/maps/SCHEMA.md)。 |
| `GET …/tactics`、`GET …/tactics/rounds/{round_number}`、`GET …/tactics/players` | 查看整场、单回合时间线及位置职责。 |
| `GET …/combat`、`GET …/aim`、`GET …/utility`、`GET …/coordination` | 核对交火、枪法、道具和团队协同。 |

## 测试

在本目录运行。Node.js 测试使用仓库随附的 Three.js 模块。

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q -rs
node --test tests/avatar.test.mjs tests/follow.test.mjs ../RoundMind-Inferno/tests/pov-effects.test.mjs
```

Python 用例覆盖解析、接口、缓存、分析规则和桌面启动逻辑。部分职业录像需自行取得授权后提供，查看 pytest 的跳过原因。跟随相机测试以合成网格检查墙面、门口抖动、角度跨界、暂停、倒放、跳转、切人、阵亡及切换回自由视角。渲染效果仍需在实际地图上检查。

浏览器检查需要 Chrome、上述本机服务以及已导入的九回合 Mirage 测试样本。在另一个 PowerShell 窗口进入本目录执行。

```powershell
npm install --prefix ../.tools playwright-core
node tests/studio-smoke.mjs 8766
```

脚本检查窄屏、比赛数据、选手证据定位、跟随镜头、镜面对照及九图列表。截图默认写入 `tests/out/studio`，可能含本地比赛内容。另请手动检查首页直达、三档跟随距离和 POV 切换。地图资源页把网格、雷达、实际录像验证分别列出。可加载网格无法证明所有补丁、楼层和遮挡精确，重建画面与原游戏可能有差异。

## 旧项目与可选功能

[P02–P05](P02-P05.md) 记录解析和个人、团队分析。[P06–P12](P06-P12.md) 记录道具、查看器、职业对照、训练、服务器和测试。独立[意识训练](awareness.py)与 [POV 工具](pov.py)保留各自入口。职业目录只应登记有权限使用的样本。旧下载队列、远程解析和外部 AI 属于独立功能，启用前请核对传输内容与目的地。

## 素材

首页背景是 Blender Cycles 静态渲染。回放使用自研 Three.js 场景，在地图碰撞网格上生成材质，配合原创人物和姿态动画。贴图来自 Poly Haven，按 CC0 提供。

[rough_plaster_brick_02](https://polyhaven.com/a/rough_plaster_brick_02) · [cobblestone_floor_05](https://polyhaven.com/a/cobblestone_floor_05) · [clay_roof_tiles_02](https://polyhaven.com/a/clay_roof_tiles_02) · [old_stone_wall](https://polyhaven.com/a/old_stone_wall) · [yellow_plaster_02](https://polyhaven.com/a/yellow_plaster_02)

标题字体 [Instrument Sans](https://github.com/Instrument/instrument-sans) 使用 [SIL Open Font License 1.1](collector/assets/OFL.txt)。再分发字体时请保留许可文件。其他组件与地图资料各自适用原有许可。

### 可选的远程解析

默认在本机解析比赛。使用仓库根目录的远程脚本前，先将环境变量 *ROUNDMIND_SSH_HOST* 设为自己管理的 SSH 目标。脚本沿用本机的密钥文件和已核对的主机指纹。未设置目标时会直接退出，不会把录像传到预设服务器。
