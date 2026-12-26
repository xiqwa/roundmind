# HLTV 职业样本队列（2026-11-01）

入库目标：双方均为比赛时 HLTV Top20 的完整比赛 demo；按地图与角色对比，保留胜负双方，避免只取明星高光。队伍排名与年度选手排名分开记录。

| 比赛 | 日期 | 已核实地图 | Top20 核验 | demo 状态 |
|---|---|---|---|---|
| [Vitality vs MOUZ，EPL S24 决赛](https://www.hltv.org/matches/2398757/vitality-vs-mouz-esl-pro-league-season-24) | 2026-10-11 | Cache / Inferno / Dust2；Mirage 未打，不能用于 Mirage 对比 | HLTV 比赛页搜索记录显示 Vitality #2、MOUZ #3 | 页面有 Demo download；本机直连请求 403，未下载 |
| [MOUZ vs Vitality，BLAST Open Porto 半决赛](https://www.hltv.org/matches/2396950/mouz-vs-vitality-blast-open-porto-2026) | 2026-09-05 | Mirage / Dust2 | 待补比赛时的双方排名，未准入 | 比赛页已找到；未下载 |
| [Spirit vs Falcons，IEM Cologne Major](https://www.hltv.org/matches/2395001/spirit-vs-falcons-iem-cologne-major-2026) | 2026-06-20 | Dust2 / Mirage / Anubis | 待补比赛时的双方排名，未准入 | 比赛页已找到；未下载 |
| [Spirit vs Falcons，BLAST Open Porto 半决赛](https://www.hltv.org/matches/2396949/spirit-vs-falcons-blast-open-porto-2026) | 2026-09-05 | Nuke / Ancient | 待补双方排名，未准入 | 页面有 Demo download；未下载 |

首批优先 Mirage（现有测试地图），其次 Inferno / Dust2 / Ancient。Nuke 因多层雷达问题暂不作为站位标杆。当前目录中的残缺 RAR 无法核实与上述比赛的对应关系，不作为已入库数据。

## 明星权重

来源：[HLTV 2025 年度完整榜单](https://www.hltv.org/news/43492/top-20-players-of-2025-final-list)。截至本次核查，使用这一已公布年度榜，不冒充 2026 年终榜。具体名单保存在 `cslens/pro_weights.json`。

项目自定义权重：年度前 3 名为 2.0，4–10 名为 1.5，11–20 名为 1.2，其他职业选手为 1.0。它只改变职业参考值的计算，不修改玩家本场指标。每个选手在同地图、同角色的多场样本平分其总权重，避免多下载某个选手就无限提高影响。

报告显示实际贡献者、年度名次、权重和样本数。按同地图与规则推测角色匹配；尚不能按攻防、装备、精确职责对齐，因此不输出职业能力评分。

## 访问限制与下一步

网页检索能读取比赛信息，但本机 HTTP 请求返回 403；检索结果中的 Demo download 为无 URL 的文本，不能据此编造下载地址。尚未取得完整文件，不能计算职业站位、瞄准或道具的基准。已实现的 JSON 导入与加权可在完整 demo 到位并解析后直接使用。下一步需要可访问的 HLTV 下载入口或赛事官方镜像，再校验归档完整性、解析与比分。
