# Inferno 本地场景

要用游戏原本的 HUD、枪模、音效、道具和观战操作，双击 `Open-CS2-Demo.cmd` 选择 `.dem`。入口将文件交给本机 Steam 的 CS2 播放。如果 CS2 已经运行，入口会复制 `playdemo` 命令。回到游戏主菜单后，再打开开发者控制台粘贴命令。

双击 `Open-Inferno.cmd`，在浏览器里等地图加载。如果浏览器无法访问本机地址，直接用 Chrome 或 Edge 打开 `Inferno.html`，在「导入官方地图包」中选择 `assets/Inferno.rmin`。两种方式都可离线使用。渲染需要 WebGL 2。

- 点击画面锁定鼠标，WASD 移动，Esc 释放鼠标。也可以拖动鼠标转向。「鼠标速度」默认为上一版灵敏度的 50%。
- 行走时空格跳跃。切到飞行时用 E / Q 升降。Shift 加速。
- 地图碰撞默认开启，行走和飞行都受墙面与地面阻挡。关闭碰撞后可以飞出去查看地图外围。
- 点击 T 或 CT 出生点查看该阵营的五个静止人物。
- 用右侧的「光照」和「饱和度」滑块调整观感。默认亮度 104%，饱和度 100%。

从 `Open-Inferno.cmd` 启动后，可以点击「载入职业样例」打开 FURIA vs Falcons 的 Inferno，或点「导入 .dem」解析本机的 CS2 Inferno 录像。底部可切回合、拖时间轴、播放暂停和变速。左右方向键回退或前进 5 秒。

- 空格依次切换第一人称、跟随和自由镜头。观察选手时，左键下一人，右键上一人。按 1–0 或点选手名直接换人。用 WASD 进入自由镜头，还可以用 E / Q 升降。
- 第一人称使用记录的朝向、俯仰、蹲伏量和开镜状态。选手阵亡时，锁定镜头停在同回合最后有记录的存活视角。
- 按住 Tab 查看战绩，也可用底部「战绩」按钮保持打开。H 隐藏或恢复 HUD。「镜头与设置」内有完整操作说明。
- 官方小地图显示存活选手的位置和朝向。点击小地图箭头可切换选手。
- 「道具落点」列出本回合烟雾、闪光、手雷、燃烧和诱饵的实际生效点。小地图和 3D 使用相同的事件坐标，3D 保留起爆高度。标记保留三秒，点击列表或小地图上的落点可暂停并定位到事件 Tick。旧职业样例缺少落点记录，可导入原始 Inferno 录像查看。
- 在「道具落点」中开启「显示投掷轨迹」，即可在 3D 和小地图查看当前 Tick 之前有记录的飞行路径。
- 「声音」可播放与射击事件同步的重建枪声，或单独打开脚步和枪声图层。点位来自录像，圆圈为估计传播范围。暂停和跳转时停止播放枪声。
- 击杀播报显示当前 Tick 前约 6 秒的事件，点击一条可回到击杀 Tick。
- 用「X 光」或 X 开关穿墙人物轮廓，颜色对应 T / CT。
- 网页回放默认第一人称。底部时间轴覆盖整场，可点回合、击杀或安包标记。相近的事件合为带数字的标记，点开可选择单个事件并跳到原始 Tick。回合和安包倒计时使用标准竞技时长。

解析器按 SteamID 绑定人物。常规每 4 tick 采样，击杀、开镜、开枪和换弹等事件使用额外采样。连续样本之间对位置、朝向和蹲伏量插值。Phoenix 和 SAS 使用原版骨架和 Steam CS2 动作片段。回放按记录的位移、速度、运动方向、蹲伏量和离地状态混合走、跑、侧移、蹲行和跳跃姿态，步态相位随路程累计，反复跳到同一个 Tick 可复现姿态。阵亡片段按击杀 Tick 播放。武器按事件触发后坐与换弹动作，有换弹结束状态时与对应录像区间同步。录像和地图补丁有差异时会在比赛标题下提示。

原始 `.dem` 仅在本机解析，浏览器通过 `127.0.0.1` 把文件交给解析器。程序优先使用当前项目的 `.venv`，也可使用同一工作区里已有的 Python 3.11 解析环境。独立部署时在 Python 环境安装 `demoparser2==0.42.1`。没有官方地图包时，启动器可用内置预览地图和完整碰撞网格回放。直接打开 `Inferno.html` 后，可用「导入回放缓存」打开 `parse-demo.py` 生成的 `.json.gz`，也可读取解压后的 `.json`。导入原始录像需要运行启动器。

官方地图包来自 Steam 上 CS2 构建 2000948（补丁 1.42.0.0）的 `game/csgo/maps/de_inferno.vpk`。仓库通过 Git LFS 保存 `assets/Inferno.rmin`。用 Git 检出后可运行 `git lfs pull --include="RoundMind-Inferno/assets/Inferno.rmin"` 取得完整地图包。查看器使用竞技 5v5 布局，打包时依据同版本的地图实体数据排除搭档模式特有的可见路障和封路碰撞。官方 Phoenix 和 SAS 模型及贴图随查看器提供，在预览地图上也可使用。

地图几何按区域和材质合批，贴图随视角加载，渲染分辨率根据帧时间调整。行走时采用较近的绘制距离，飞行时扩大视野。颜色贴图保留最长边 1024 像素，法线贴图最长边 512 像素。太阳方向和颜色取自 Inferno 的 `light_environment`，第一人称枪模的受光方向随镜头变化。环境光和脚下软阴影由查看器近似渲染，门和道具保持导出时的静态状态。Source 2 Viewer 的 glTF 导出没有包含原生烘焙灯光和 3D 天空盒。

使用 Python 3 运行 `build-offline.py` 可重建 `Inferno.html`。使用装有 NumPy、Pillow 的 Python 运行 `pack-map.py assets/official .tools/entities.txt assets/Inferno.rmin` 可根据本机的 Source 2 Viewer 导出重建地图包。Three.js 许可见 `vendor/LICENSE`。原版游戏资产保存在本机，用于本机试用。

用 `python pack-map.py --agents-only --motion-exports <动作导出目录> assets/official assets/Inferno-agents.rmin` 重建内置角色包。动作来自 Steam CS2 构建 2000948 的 `animation/anims/world/`。使用 Source 2 Viewer 将 `.vnmclip_c` 及对应 `.vnmskel_c` 导出为 glTF，保留 `world/` 下的目录结构。查看器重建了动作混合和部分武器的握持位置。

预览网格只用于绘制。重建时安装 `meshoptimizer@1.0.1` 并运行 `node pack-preview.mjs`，再重建离线 HTML。回放坐标和行走碰撞仍使用完整的 `de_inferno.mesh`。

## 武器素材

启动器从 `assets/weapons` 读取 66 个官方武器和装备模型及一套官方手臂和手套。几何及默认贴图从 Steam 上的 CS2 VPK 导出，武器名称来自 Valve 的物品定义。回放中的皮肤涂装暂无重建。

`pack-weapons.py` 可用 Source 2 Viewer 的 glTF 导出重建模型包。按游戏内的相对路径整理 glTF 文件后，运行 `python pack-weapons.py --exports <导出目录> --items <items_game.txt>`。第一人称按模型尺寸确定持握位置，第三人称将武器挂到角色骨架的装备节点。

## 验收存档

- 道具落点使用 9z vs PARIVISION 的 Inferno 原始录像验证。23 回合、10 名选手的 577 个落点逐条对照了事件 Tick 和三维坐标。Linux Chromium 下验证了原始录像导入、旧职业缓存加载、落点定位及图层开关。 [验收录像](https://github.com/pnxenopoulos/awpy-fixtures/releases/tag/hltv-de_inferno-2395492)
- 同一录像通过了鼠标换人、三种镜头切换、Tab 战绩和 HUD 显隐检查。第一人称在 Tick 36075 显示 Jame 的 AWP 开镜，战绩与录像快照一致。
- 原始录像读出 2,974 次枪械射击、1,467 次脚步、68 次换弹。浏览器验证了步态、阵亡、首发射击反馈、换弹动作和跳转静音。
- 原始录像导入得到 586 条采样轨迹。浏览器核对了轨迹高度、时间裁剪、图层开关、压缩缓存导入及错误恢复。连续跨回合播放约 62 秒，回放时钟与实际时长一致。
- Linux Chromium 软件 WebGL 在 960 × 600 下的 30 次随机跳转中位时间由 1,076 ms 降至 229 ms，回放帧时间中位数由 633 ms 降至 300 ms。职业缓存加载由 4.55 秒降至 1.30 秒，测得 JS 堆内存由 81 MB 增至 98 MB。可用 `.tools/bench-replay.py` 在同样的查看器入口复测。
- 职业样例仍使用现有 FURIA vs Falcons 缓存。取得同场原始录像后可重新生成样例。与游戏引擎的同视角光照对照和 Windows 帧率待实机验证。
