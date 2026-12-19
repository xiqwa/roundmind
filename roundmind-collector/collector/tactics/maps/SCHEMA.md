# 地图战术知识库 JSON 结构（maps/<map>.json）

每张图一个文件，文件名用 Valve 地图 ID：`de_mirage.json`、`de_inferno.json` …
所有面向用户的文字用简体中文，写法平实、具体，像 README 那样。英文 callout 名保留在 `en` 字段。

几何（区域多边形/锚点、道具落点坐标）不在这里，放在 `<map>.geometry.json`。包括录像推估和雷达估计，参见每个文件的 basis 与 basis_note。
知识文件里只用 **区域 ID** 引用位置。区域 ID 优先用 Valve 导航网格的地点名（demoparser2 `last_place_name` 的值，
如 `BombsiteA`、`TopofMid`、`Jungle`、`CTSpawn`、`Banana`）；导航网格里没有的细分点位（如 Mirage 的 `Tetris`、
`Firebox`）可以自造 PascalCase ID，并在 `callouts` 里写 `parent`（它属于哪个导航地点）。

```jsonc
{
  "map": "de_mirage",
  "name_zh": "荒漠迷城",
  "name_en": "Mirage",
  "pool_status": "active_duty",          // active_duty | reserve（近期退出现役）
  "pool_note": "2026-07 Premier S5 快照：…",
  "last_reviewed": "2026-12-19",
  "sources": [
    {"id": "s1", "title": "…", "publisher": "Liquipedia", "url": "https://…",
     "covers": ["callouts", "ct_setups"]}   // 这条来源支撑了哪些部分
  ],
  "callouts": [
    {"id": "Jungle", "zh": "丛林", "en": "Jungle", "area": "A",   // area: A | B | mid | T | CT | connector
     "nav_place": true,                      // true = Valve 导航地点名；false = 自造细分点位
     "parent": null, "aliases": ["Jungle"], "note": "A 区防守常驻位，连接中路与 A"}
  ],
  "ct_setups": [
    {"id": "2-1-2", "name_zh": "2-1-2 标准站位", "counts": {"A": 2, "mid": 1, "B": 2},
     "positions": [{"zone": "Jungle", "role": "A 区与中路之间的转点"}, …],
     "when": "全起长枪局最常见", "notes": "…", "confidence": "high", "sources": ["s1"]}
  ],
  "t_defaults": [
    {"id": "default_map_control", "name_zh": "标准默认控图", "description": "…",
     "early_zones": ["TopofMid", "Underpass", "TRamp"],     // 前 20~30 秒常见占位
     "utility": ["mirage_window_smoke"],                       // 引用 standard_utility 的 id
     "confidence": "high", "sources": ["s1"]}
  ],
  "executes": [
    {"id": "A_split_standard", "site": "A", "name_zh": "A 区三路夹击", "kind": "execute",  // execute | rush | split
     "entry_zones": ["TRamp", "PalaceInterior", "Connector"],
     "utility": ["mirage_ct_smoke", "mirage_jungle_smoke", "mirage_stairs_smoke"],
     "flashes_mollies_text": "…", "typical_time_s": [40, 70],   // 冻结结束后第几秒常见
     "description": "…", "counter": "CT 常见应对", "confidence": "high", "sources": ["s1"]}
  ],
  "fakes": [ {"id": "…", "name_zh": "…", "fake_site": "B", "real_site": "A", "signals": "…", "sources": []} ],
  "mid_round": [ {"id": "…", "name_zh": "…", "trigger": "…", "description": "…", "sources": []} ],
  "retakes": [ {"id": "…", "site": "A", "name_zh": "…", "entry_zones": [], "utility_text": "…", "sources": []} ],
  "post_plant": [ {"id": "…", "site": "A", "name_zh": "…", "positions": ["…"], "utility_text": "…", "sources": []} ],
  "timings": [
    {"id": "t_rush_b", "side": "T", "from": "TSpawn", "to": "BombsiteB", "seconds": 13.0,
     "basis": "source"|"measured", "note": "持刀跑；拿步枪会慢约 x 秒", "sources": []}
  ],
  "economy": [ {"id": "…", "name_zh": "…", "description": "…", "sources": []} ],
  "standard_utility": [
    {"id": "mirage_ct_smoke", "type": "smokegrenade",          // smokegrenade | flashbang | fire | hegrenade
     "side": "T", "site": "A", "name_zh": "CT 烟", "en": "CT smoke",
     "target_zone": "CTSpawn",                                  // 落点所在区域 ID（必填）
     "landing_hint": "A 点与 CT 出生区之间的通道口",
     "thrown_from_zones": ["TSpawn", "TRamp"],
     "purpose": "切断 CT 出生区回防与看包视线", "phase": "execute",   // default | execute | retake | post_plant | ct_setup
     "confidence": "high", "sources": ["s1"]}
  ]
}
```

规则：
- 每个条目都要有 `sources`（引用顶部 `sources` 的 id），说不清来源的写 `"confidence": "low"` 并在 `note` 里说明。
- 不要把版本已改动的旧打法写成现行打法；有地图改动（如 Ancient、Nuke、Train 的 CS2 改版）要写在 `pool_note` 或条目 `note` 里。
- 时间（秒）一律指“冻结时间结束后的秒数”，除非另有说明。
- 不得绕过 HLTV 等站点的人机验证；只用 search_web 结果和能正常打开的页面。

## 来源范围

last_reviewed 表示项目条目复核日期。每张地图的 sources 对应报点、道具、战术背景与 S5 轮换四类资料。source_scope 为 background_only 时只说明背景来源，具体站位和战术组合由项目归纳。未有可复核样本的时间、经济建议与假打示例不标成外部资料结论。
