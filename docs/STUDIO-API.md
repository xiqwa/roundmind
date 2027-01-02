# RoundMind 本机选手观测接口

桌面版和本机 FastAPI 服务共用 `POST /api/observation`。该接口只读，按当前请求绑定一位选手。默认回放仍能读取完整赛后数据。若把观测接给模型，应只开放这个接口，完整回放和赛后分析不在该接口的输出中。

## 请求

使用同源 POST，正文为 UTF-8 JSON，最多 4096 字节。只接受下面五个字段。比赛和选手标识取自当前录像的 `match_id` 和 `names` 的键。换录像后重新读取标识。

```js
const response = await fetch('/api/observation', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({
    match_id: 'rm-84a1a4191302bdd2a3bb',
    round_number: 1,
    requested_tick: 4214,
    observer_id: 'p3',
    observation_mode: 'player_observation'
  })
})
const result = await response.json()
if (!response.ok) throw new Error(result.error)
console.log(result.record, result.provenance)
```

上例取自 Mirage 匿名样例。位置落在 tick 4213，受闪事件也记录在 4213。以 64 tick/s 计算，记录时长为 3.671875 秒，请求时刻还剩 3.65625 秒。投掷记录包括 tick 4101 的己方闪光弹。两项记录本身无法说明是哪名选手造成了这次受闪。

## 返回内容

| 字段 | 口径 |
|---|---|
| `record` | RBDS 1.0.0 的 L1 数据。浏览器导出时可逐字段核对此对象。 |
| `record.requested_tick`、`record.source_tick` | 分别为请求时刻和不晚于请求的最后一帧。通过二分查找读取实际采样，显示插值不进入结果。 |
| `record.player` | 仅本人。包括稳定 ID、本回合阵营、存活、位置、朝向、血量、武器和蹲姿。未保留的原始槽位、几何版本返回 null。位置单位 u，Z 向上。 |
| `record.blind` | 本人受闪。时长由起始事件记录的持续秒数换算到 tick 精度。重叠时保留覆盖当前时刻且剩余最长的一条。没有记录时为 `no_record`，附原因，时长为 null。 |
| `record.throws` | 最近 3 秒内已发生、可确认投掷者是当前队友或本人的投掷。无此通道为 null，通道有记录能力但窗口内无投掷为 []。 |
| `provenance` | 含方法版本、缺失项和证据引用。事件引用由比赛、回合、采样时刻、选手、事件类型和同类可见事件顺序组成。 |
| `estimates` | 此接口不重算 L2。眼位、掩体、烟雾、视线、声学和投掷恢复均标为 `unknown`，原因为 `not_computed_on_server`。浏览器可附带独立的估算方法和结果。 |

未采集历史帧或当前帧缺少所选选手，返回 HTTP 200 与 `record.status = "unknown"`，原因分别为 `no_history` 和 `missing_observer`，没有替代帧或其他选手数据。输入标识和数值须合法，回合从 1 起，tick 从 0 起。

返回中不含隐藏对手的位置、人数、身份，亦不含投掷物坐标、未来结束 tick、未来帧、击杀结果或胜负标签。专业录像摘录缺少受闪和投掷通道，服务端保留这一缺失。

## 数据生命周期与错误

内置样例按需读取。每个服务实例只在本机内存保留最近一次成功导入的观测索引。解析中使用的临时原始文件会在导入结束时清除。新导入失败时，原有成功记录仍可查询。新录像成功替换后，旧本机索引失效。重启后需要重新导入本机录像。

错误正文为 `{"error":"说明"}`。400 为字段、编码或类型不符合约定，403 为非同源或不允许的模式，404 为录像未载入或无此回合，413 为正文过大，415 为非 JSON，422 为已超出回合结束时刻。桌面服务缺少请求大小返回 411，内置资产暂时不可用时返回 503。

## 验证

在 `roundmind-collector` 目录执行以下命令。浏览器对照测试需要 Node。

```powershell
py -3.13 -B -m pytest -p no:cacheprovider -q tests/test_studio_observe.py tests/test_studio_routes.py
```

本机运行通过 25 项测试，另有一条 Starlette 测试客户端依赖的弃用提示。两张地图、30 回合的 93 个基础请求，加上按击杀、投掷和受闪时间采集的 3790 个请求，共 3883 条浏览器与服务端 L1 记录逐字段相同。另核对 Inferno 第 15 回合原始旧版槽位与转换后的生命值、蹲姿和存活状态。独立实测通过桌面 HTTP 接口导入 60,601,900 字节的 test_demo.dem，再查询上述 Mirage 片段成功。
