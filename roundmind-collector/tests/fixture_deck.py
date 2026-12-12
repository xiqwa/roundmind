"""生成 RoundMind 离线报告的预览夹具。

用法：  py -3.13 roundmind-collector/tests/fixture_deck.py [-o 输出.html]
默认输出 roundmind-collector/tests/out/RoundMind-preview.html。

这里的比赛、选手、tick、坐标全部是编出来的示例数据，不是比赛记录。
字段结构照 awareness.py 的 prompt_card / debrief / continuation / build_game / guide，
c.map 与 c.review.pov 照 pov.py 的真实输出（见 real_shape），另含可选的 c.options / c.viewer / deck.portraits。
本脚本不 import awareness（它依赖 demoparser2），只读模板文件做占位符替换；
战术库条目的文字用 ast 从 awareness.py 的 BOOK 里读出来，保持和正式报告一致。
"""

from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
COLLECTOR = HERE.parent
TAG = "示例数据，非比赛记录"


def world(px, py):
    """Inferno 雷达像素 → 游戏坐标（pos_x=-2087, pos_y=3870, scale=4.9）。"""
    return [round(px * 4.9 - 2087, 1), round(3870 - py * 4.9, 1)]


def path(*pixels):
    return [world(*p) for p in pixels]


def book_entries():
    """只取 BOOK 每项的前五个纯文字字段，案例和时间线由夹具另填。"""
    tree = ast.parse((COLLECTOR / "awareness.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "BOOK" for t in node.targets):
            return [[ast.literal_eval(e) for e in item.elts[:5]] for item in node.value.elts]
    raise SystemExit("awareness.py 里找不到 BOOK")


def card(g, r, tick, sec, name, side, place, pop, mates, past, events, cue, ask, review, after, summary, **extra):
    base = dict(
        g=g, order=99, move=extra.pop("move", 42), r=r, tick=tick, sec=sec, name=name, side=side,
        hp=extra.pop("hp", 100), place=place, pop=pop, mates=mates, past=past, events=events,
        cue=cue, ask=ask, note="", review=review, after=after, summary=summary,
    )
    base.update(extra)
    return base


def review(label, interpret, history, tail, team, relation, marks, smoke=(), unpaired=0, pattern="", **extra):
    out = dict(label=label, interpret=interpret, history=history, tail=tail, team=team, relation=relation,
               marks=marks, smoke=list(smoke), unpaired=unpaired, pattern=pattern)
    out.update(extra)
    return out


UNKNOWN = {"status": "unknown", "note": "这张地图没有碰撞网格，无法核实场景遮挡。"}


def _blind(b, tick):
    if not isinstance(b, dict):
        return b if b in ("none", "nodata") else "nodata"
    if not b.get("remain"):
        return {"ended": 0.42}
    return {"remain": b["remain"], "duration": b["duration"], "start": b.get("start", tick - 60),
            "intensity": b.get("intensity", 0.3), "sameTick": b.get("sameTick", False), "overlap": b.get("overlap", 1)}


def _smoke(s):
    if not isinstance(s, dict):
        return dict(UNKNOWN)
    t = s.get("centerT", 1)
    out = {"status": "ok", "level": s["level"], "center": "blocked" if t < 0.1 else "affected" if t < 0.7 else "clear",
           "centerT": t, "fraction": s.get("fraction", 0), "samples": 134, "exists": s.get("exists", 1),
           "inFov": s.get("inFov", 1), "inFront": s.get("inFront", 0 if t >= 1 else 1),
           "behindWall": s.get("behindWall", 1 if t >= 1 else 0), "phase": [] if t >= 1 else ["稳定"],
           "estimatedEnd": s.get("estimatedEnd", False)}
    return out


def real_shape(c):
    """把上面手写的简写整理成 pov.py 的真实结构：
    c.map = {radar, self:{name,x,y,z,yaw,trail}, mates:[同结构]}，题面可用，不含烟和后续；
    c.review.pov = {self:{blind,smoke,roundBlinds,series}, mates:[{name,blind,smoke}], after, smokes, note}，答后才渲染。"""
    m = c.get("map")
    after, smokes = [], []
    if m:
        smokes = [{"x": s["x"], "y": s["y"], "age": 18.1 - 6.3 * i, "measured": i == 0} for i, s in enumerate(m.pop("smokes", []))]
        extra = m.pop("review", {})
        after = extra.get("after", [])
        smokes += [{"x": s["x"], "y": s["y"], "age": 3.4, "measured": False} for s in extra.get("smokes", [])]
        if m["radar"] != "inferno":
            m["radar"] = None
        for who in [m["self"], *m["mates"]]:
            who.setdefault("z", 136)
            who.setdefault("yaw", 0.0)
            who["trail"] = [*who.get("trail", []), [who["x"], who["y"]]]
    pov = c["review"].get("pov")
    if pov:
        me = pov.get("self", {})
        now = {"blind": _blind(me.get("blind"), c["tick"]), "smoke": _smoke(me.get("smoke"))}
        before = {"blind": "none" if now["blind"] != "nodata" else "nodata", "smoke": now["smoke"]}
        later = {"blind": {"ended": 0.3} if isinstance(now["blind"], dict) and "remain" in now["blind"] else before["blind"],
                 "smoke": now["smoke"]}
        pov["self"] = {**now, "roundBlinds": None if now["blind"] == "nodata" else int(isinstance(now["blind"], dict)),
                       "series": [{"sec": -3, **before}, {"sec": -1, **before}, {"sec": 0, **now},
                                  {"sec": 1, **later}, {"sec": 2, **before}, {"sec": 3, **before}]}
        pov["mates"] = [{"name": x["name"], "blind": _blind(x.get("blind"), c["tick"]), "smoke": _smoke(x.get("smoke"))}
                        for x in pov.get("mates", [])]
        pov["after"], pov["smokes"] = after, smokes
        pov.setdefault("note", f"【{TAG}】受闪区间是分析口径，烟雾遮挡是 3D 近似，数字是采样方向占比。")
    return c


OPTIONS = [
    {"label": "按原节奏留在 A，等 Moss 更新香蕉道", "when": "Moss 还能看清并且会开口", "cost": "这几秒 A 点的信息不再更新",
     "missing": "他此刻的画面是否受影响", "flip": "3 秒内没有任何新消息"},
    {"label": "先问一句，确认他能不能接上", "when": "队内沟通通畅，问话不耽误站位", "cost": "多花一两秒",
     "missing": "对方剩余人数的最新消息", "flip": "听到 B 一侧有新的交火"},
    {"label": "直接往 CT 出生区收", "when": "我认为香蕉道的消息已经过时", "cost": "A 点只剩远端队友照看",
     "missing": "公寓和大坑的队友能否补上", "flip": "雷达上 Moss 仍停在原地不动"},
]


def build():
    games = [
        {"title": f"示例队 Alpha × 示例队 Bravo（{TAG}）", "map": "Inferno", "rounds": 23, "url": ""},
        {"title": f"示例队 Cobalt × 示例队 Dune（{TAG}）", "map": "Mirage", "rounds": 18,
         "url": "https://example.org/roundmind-fixture"},
    ]
    cards = []

    # 0 · Inferno R9 CT · 精选 · 有 map、有 pov（本人无受闪记录，队友受闪尚余约 1 秒）
    cards.append(card(
        0, 9, 83545, 41.27, "Kestrel", "CT", "A 点", [4, 4],
        [["Moss", "香蕉道"], ["Vireo", "公寓 → 大坑"], ["Tarn", "中路上段"]],
        [[-6, "公寓"], [-3, "A 点"], [0, "A 点"]],
        [[-7.5, "Vireo 参与交锋，对方少一人"], [0, "Heron 阵亡（半秒前 · B 点）"]],
        "队友阵亡",
        "【示例】我从雷达上看到队友还在香蕉道。接下来几秒没有新消息的话，我是按原来的节奏走，还是先确认他能不能接上？",
        review(
            "一侧回收，其他区域保持",
            "【示例】Moss 在 +3.13 秒回到 B。另三人接下来 6 秒都没换区域。也可能是 Kestrel 才刚完成上一轮换位。",
            [[8, {"A 点": 2, "B 点": 2, "公寓": 1}], [20, {"A 点": 1, "公寓": 1, "香蕉道": 2, "B 点": 1}],
             [35.27, {"公寓": 2, "香蕉道": 1, "B 点": 1, "中路上段": 1}],
             [41.27, {"A 点": 1, "香蕉道": 1, "大坑": 1, "中路上段": 1}]],
            [[44.27, {"A 点": 1, "B 点": 1, "大坑": 1, "中路上段": 1}],
             [47.27, {"A 点": 1, "B 点": 1, "大坑": 1, "中路上段": 1}], [56, {"A 点": 2, "B 点": 1}]],
            [["Kestrel", "A 点", "A 点", "A 点", "A 点"], ["Moss", "香蕉道", "香蕉道", "B 点", "B 点"],
             ["Vireo", "公寓", "大坑", "大坑", "大坑"], ["Tarn", "中路上段", "中路上段", "中路上段", None]],
            "没有在场队友和你标在同一区域。不同区域也可能相邻，先问清谁已经到、谁还在路上。",
            [["Vireo", -5.25, -4.5, 6]],
            smoke=[["Moss", 18.11, 82386]],
            thought="【示例】我刚从公寓回来，Vireo 转去大坑，另一个队友在中路上段。现在能更新香蕉道情况的是谁？",
            ifsmoke="【示例】这条烟雾记录已有 18.11 秒。暂停那一刻不能把它的精确结束时间当成已知条件。",
            pov={
                "self": {"blind": "none",
                         "smoke": {"level": "中心方向基本通透，右侧周边受影响", "centerT": 0.86, "fraction": 0.18,
                                   "note": "示例值：36 条采样视线，积分到首个场景表面为止。"}},
                "mates": [
                    {"name": "Moss", "blind": {"remain": 1.05, "duration": 3.98, "intensity": 0.42}, "smoke": "unknown"},
                    {"name": "Vireo", "blind": "none",
                     "smoke": {"level": "烟在墙后，未进入可见场景", "centerT": 1.0, "fraction": 0.0}},
                    {"name": "Tarn", "blind": "nodata"},
                ],
                "note": f"【{TAG}】",
            },
        ),
        [[1, "A 点", 34], [2, "A 点", 21], [3, "A 点", 8], [4, "A 点", 12], [5, "A 点", 30], [6, "A 点", 44]],
        "6 秒内，各整秒都在A 点附近。首尾水平净位移约 119 个游戏单位。",
        hp=100, move=17, order=0,
        viewer={"href": "../../../RoundMind-Inferno/Inferno.html", "label": "在 3D 查看器里看第 9 回合这一刻"},
        options=OPTIONS,
        note=f"【{TAG}】这次 Moss 还在香蕉道，另两名队友分处大坑和中路上段。从雷达只能确认他还在那里；切到他的记录，这一刻受闪区间估计还剩约一秒。他能不能看清、有没有开口，都不能从这条记录确定。",
        map={
            "radar": "inferno",
            "self": {"name": "Kestrel", "x": world(826, 716)[0], "y": world(826, 716)[1], "yaw": 150,
                     "trail": path((770, 800), (790, 770), (812, 738))},
            "mates": [
                {"name": "Moss", **dict(zip("xy", world(470, 400))), "yaw": 250, "trail": path((476, 372), (473, 386))},
                {"name": "Vireo", **dict(zip("xy", world(925, 815))), "yaw": 200, "trail": path((800, 850), (860, 840))},
                {"name": "Tarn", **dict(zip("xy", world(452, 610))), "yaw": 180},
            ],
            "smokes": [{"x": world(455, 520)[0], "y": world(455, 520)[1]}],
            "review": {
                "after": path((822, 708), (818, 702), (816, 700), (820, 696), (828, 690), (838, 684)),
                "mates": [{"name": "Moss", "blind": True,
                           "after": path((474, 360), (480, 320), (488, 280), (492, 262), (495, 250), (496, 244))}],
            },
        },
    ))

    # 1 · 同一暂停点换到 Moss · 非精选 · 有 map、无 pov
    cards.append(card(
        0, 9, 83545, 41.27, "Moss", "CT", "香蕉道", [4, 4],
        [["Kestrel", "A 点"], ["Vireo", "公寓 → 大坑"], ["Tarn", "中路上段"]],
        [[-6, "B 点"], [-3, "香蕉道"], [0, "香蕉道"]],
        [[0, "Heron 阵亡（半秒前 · B 点）"]],
        "队友阵亡", "人数刚回到均势。我现在离开这里，队友能接上吗？",
        review(
            "队员分处不同区域", "4 名队员分布在 4 个不同的区域标签里。信息来源分散，各自的到达时间可能不一致。",
            [[35.27, {"公寓": 2, "香蕉道": 1, "B 点": 1, "中路上段": 1}],
             [41.27, {"A 点": 1, "香蕉道": 1, "大坑": 1, "中路上段": 1}]],
            [[44.27, {"A 点": 1, "B 点": 1, "大坑": 1, "中路上段": 1}]],
            [["Moss", "香蕉道", "香蕉道", "B 点", "B 点"], ["Kestrel", "A 点", "A 点", "A 点", "A 点"],
             ["Vireo", "公寓", "大坑", "大坑", "大坑"], ["Tarn", "中路上段", "中路上段", "中路上段", None]],
            "没有在场队友和你标在同一区域。不同区域也可能相邻，先问清谁已经到、谁还在路上。",
            [], smoke=[["Moss", 18.11, 82386]], unpaired=1,
        ),
        [[1, "香蕉道", 160], [2, "香蕉道", 210], [3, "B 点", 205], [4, "B 点", 90], [5, "B 点", 61], [6, "B 点", 30]],
        "6 秒内，香蕉道 → B 点。首尾水平净位移约 742 个游戏单位。",
        hp=63, move=4,
        map={
            "radar": "inferno",
            "self": {"name": "Moss", **dict(zip("xy", world(470, 400))), "yaw": 250,
                     "trail": path((476, 372), (473, 386))},
            "mates": [{"name": "Kestrel", **dict(zip("xy", world(826, 716))), "yaw": 150},
                      {"name": "Vireo", **dict(zip("xy", world(925, 815)))},
                      {"name": "Tarn", **dict(zip("xy", world(452, 610))), "yaw": 180}],
            "smokes": [{"x": world(455, 520)[0], "y": world(455, 520)[1]}],
            "review": {"after": path((474, 360), (480, 320), (488, 280), (492, 262), (495, 250), (496, 244))},
        },
    ))

    # 2 · Inferno R3 CT · 精选 · 有 map + 两团烟 · pov：本人在受闪区间内，遮挡无法核实
    cards.append(card(
        0, 3, 22922, 27.5, "Kestrel", "CT", "A 点", [4, 4],
        [["Vireo", "A 点"], ["Tarn", "公寓"], ["Moss", "B 点"]],
        [[-6, "A 点"], [-3, "A 点"], [0, "A 点"]],
        [[-11.2, "对方少一人"], [0, "Heron 阵亡（半秒前 · 香蕉道）"]],
        "队友阵亡", "【示例】Heron 刚倒下，人数回到 4 对 4。我现在离开 A 点，谁能接上？",
        review(
            "分区防守，随后多人换位",
            "【示例】Tarn 在 +2.80 秒进入 A，Kestrel 在 +3.55 秒到 CT 出生区。Kestrel 提前就在移动，也可能是原计划恰好在此时展开。",
            [[8, {"A 点": 2, "B 点": 2, "公寓": 1}], [21.5, {"A 点": 2, "公寓": 1, "B 点": 1, "遗迹": 1}],
             [27.5, {"A 点": 2, "公寓": 1, "B 点": 1}]],
            [[30.5, {"A 点": 2, "书房": 1, "B 点": 1}], [33.5, {"A 点": 1, "CT 出生区": 1, "书房": 1, "B 点": 1}]],
            [["Kestrel", "A 点", "A 点", "书房", "CT 出生区"], ["Vireo", "A 点", "A 点", "A 点", "书房"],
             ["Tarn", "公寓", "公寓", "A 点", "A 点"], ["Moss", "B 点", "B 点", "B 点", "B 点"]],
            "Vireo 和你在同一区域。你们的信息可能重复，也可能各自都只能看到一部分。先核对时间，再判断是否真的能相互照应。",
            [["Vireo", -3.0, 0, 9], ["Vireo", 0.125, 1.5, 5]],
            smoke=[["Tarn", 4.2, 22653], ["Kestrel", 9.75, 22298]],
            thought="【示例】我在 A，Vireo 也在，Tarn 还在公寓。我一走，A 这边有没有人接得上？",
            ifsmoke="【示例】如果另一边的观察被烟打断，Moss 之前的信息就需要更新。",
            pov={"self": {"blind": {"remain": 0.59, "duration": 1.9, "intensity": 0.24}, "smoke": "unknown"},
                 "mates": [{"name": "Vireo", "blind": {"remain": 0, "duration": 0.98}, "smoke": "unknown"}]},
        ),
        [[1, "A 点", 190], [2, "A 点", 221], [3, "书房", 240], [4, "CT 出生区", 236], [5, "CT 出生区", 180]],
        "5 秒内，A 点 → 书房 → CT 出生区。首尾水平净位移约 930 个游戏单位。",
        move=65, order=1,
        note=f"【{TAG}】我身边还有一名队友，公寓也有人。注意，Kestrel 在通知前半秒已经移动了约 65 个单位，不能说是这条通知让他起步的。",
        map={
            "radar": "inferno",
            "self": {"name": "Kestrel", **dict(zip("xy", world(850, 690))), "yaw": 95,
                     "trail": path((838, 722), (842, 708), (846, 698))},
            "mates": [{"name": "Vireo", **dict(zip("xy", world(812, 742))), "yaw": 200},
                      {"name": "Tarn", **dict(zip("xy", world(700, 860))), "yaw": 20},
                      {"name": "Moss", **dict(zip("xy", world(500, 230))), "yaw": 265}],
            "smokes": [{"x": world(740, 700)[0], "y": world(740, 700)[1]}, {"x": world(850, 830)[0], "y": world(850, 830)[1], "r": 120}],
            "review": {"after": path((852, 650), (846, 606), (822, 560), (806, 510), (812, 470))},
        },
    ))

    # 3 · Inferno R14 T · 精选 · 有 map · pov：同一时刻四个人的记录时长各不相同
    cards.append(card(
        0, 14, 142978, 52.95, "Ibis", "T", "香蕉道", [5, 4],
        [["Wren", "B 点"], ["Dace", "B 点"], ["Lark", "香蕉道 → B 点"], ["Pike", "B 点"]],
        [[-6, "香蕉道"], [-3, "香蕉道"], [0, "香蕉道"]],
        [[-6.0, "Wren 参与交锋，对方少一人"], [0, "已下包，未标注地点"]],
        "已下包", "【示例】四个队友都在 B，只有我还留在香蕉道。我跟过去之后，谁还知道这边的变化？",
        review(
            "先分散，再集中到 B 区",
            "【示例】第 30 秒五人都在香蕉道，下包时四人在 B。仅凭早期分开，不能断言这是刻意假打，也可能只是到达时间不同。",
            [[8, {"侧道": 1, "T 出生区": 2, "中路": 2}], [20, {"下水道": 1, "香蕉道": 3, "中路": 1}],
             [46.95, {"B 点": 3, "香蕉道": 2}], [52.95, {"B 点": 4, "香蕉道": 1}]],
            [[55.95, {"B 点": 4, "香蕉道": 1}], [58.95, {"B 点": 5}]],
            [["Ibis", "香蕉道", "香蕉道", "香蕉道", "B 点"], ["Wren", "B 点", "B 点", "B 点", "B 点"],
             ["Dace", "B 点", "B 点", "B 点", "B 点"], ["Lark", "香蕉道", "B 点", "B 点", "B 点"],
             ["Pike", "B 点", "B 点", "B 点", "B 点"]],
            "没有在场队友和你标在同一区域。不同区域也可能相邻，先问清谁已经到、谁还在路上。",
            None, smoke=[["Dace", 6.4, 142568], ["Pike", 11.0, 142274], ["Ibis", 15.5, 141986]],
            thought="【示例】开局我和大部队不在一起。现在四个队友都在 B，只有我还留在香蕉道。",
            pov={
                "self": {"blind": {"remain": 0.94, "duration": 0.94, "intensity": 0.38, "start": 142978, "sameTick": True},
                         "smoke": {"level": "中心方向受影响，周边仍有部分视野", "centerT": 0.22, "fraction": 0.47}},
                "mates": [
                    {"name": "Wren", "blind": {"remain": 3.42, "duration": 3.42, "intensity": 1.0, "start": 142978, "sameTick": True},
                     "smoke": {"level": "眼前被烟遮住", "centerT": 0.03, "fraction": 0.91}},
                    {"name": "Dace", "blind": {"remain": 0.98, "duration": 0.98, "intensity": 0.39}, "smoke": "unknown"},
                    {"name": "Pike", "blind": {"remain": 0.79, "duration": 0.79, "intensity": 0.32}},
                    {"name": "Lark", "blind": "none",
                     "smoke": {"level": "烟临近消散，影响很弱", "centerT": 0.81, "fraction": 0.12}},
                ],
                "note": f"【{TAG}】暂停与这几条受闪记录同 tick，不能把同帧出现的效果解释为此前动作的原因。",
            },
        ),
        [[1, "香蕉道", 55], [2, "香蕉道", 140], [3, "香蕉道", 180], [4, "B 点", 170], [5, "B 点", 96], [6, "B 点", 40]],
        "6 秒内，香蕉道 → B 点。首尾水平净位移约 655 个游戏单位。",
        hp=74, move=12, order=2,
        note=f"【{TAG}】本方有多条烟雾记录。如果队友之间的画面被分隔，“大家都在附近”就不足以证明彼此能看到相同的情况。",
        map={
            "radar": "inferno",
            "self": {"name": "Ibis", **dict(zip("xy", world(476, 440))), "yaw": 82,
                     "trail": path((450, 500), (462, 470), (470, 452))},
            "mates": [{"name": "Wren", **dict(zip("xy", world(470, 215))), "yaw": 10},
                      {"name": "Dace", **dict(zip("xy", world(520, 250))), "yaw": 300},
                      {"name": "Lark", **dict(zip("xy", world(498, 305))), "yaw": 85, "trail": path((486, 372), (492, 340))},
                      {"name": "Pike", **dict(zip("xy", world(452, 262))), "yaw": 40}],
            "smokes": [{"x": world(560, 190)[0], "y": world(560, 190)[1]}, {"x": world(575, 300)[0], "y": world(575, 300)[1]}],
            "review": {"after": path((480, 420), (484, 392), (490, 356), (496, 322), (500, 302), (498, 294)),
                       "smokes": [{"x": world(430, 190)[0], "y": world(430, 190)[1], "label": "答后核对 · 另一条烟"}]},
        },
    ))

    # 4 · Inferno R6 T · 非精选 · 没有 map（Inferno 也要能退化成区域示意）· 没有 pov · 9 HP
    cards.append(card(
        0, 6, 61200, 33.0, "Ibis", "T", "中路上段", [3, 4],
        [["Wren", "侧道 → 中路上段"], ["Dace", "无采样"]],
        [[-6, "T 出生区"], [-3, "中路"], [0, "中路上段"]],
        [[-4.5, "Lark 阵亡"], [-1.25, "Pike 阵亡"]],
        "队友阵亡", "少了队友，我手上有多少信息？现在有理由改变原计划吗？",
        review(
            "局部结伴，其余分散", "至少 2 人在中路上段。相同的地名可能包含不同高度和遮挡，仍要核对两人的动作有没有重合。",
            [[8, {"T 出生区": 5}], [20, {"中路": 3, "侧道": 2}], [27, {"中路": 2, "侧道": 1, "香蕉道": 1}],
             [33.0, {"中路上段": 2}]],
            [[36.0, {"中路上段": 1, "拱门": 1}]],
            [["Ibis", "中路", "中路上段", "拱门", "拱门"], ["Wren", "侧道", "中路上段", "中路上段", None],
             ["Dace", None, None, None, None]],
            "当前缺少部分队友的区域采样，无法判断谁能及时接上。", None,
        ),
        [[1, "中路上段", 12], [2, "中路上段", 6], [3, "拱门", 244], [4, "拱门", 250]],
        "4 秒内，中路上段 → 拱门。首尾水平净位移约 498 个游戏单位。",
        hp=9, move=140,
    ))

    # 5 · Mirage R5 T · 精选 · map 指向没有内嵌雷达图的地图 → 区域示意 · pov 两项都是“未知/无数据”
    cards.append(card(
        1, 5, 50735, 62.14, "Quill", "T", "公寓", [5, 5],
        [["Sable", "B 小道"], ["Onyx", "B 小道"], ["Rune", "中路上段 → B 小道"], ["Flint", "下水道 → B 小道"]],
        [[-6, "后巷"], [-3, "公寓"], [0, "公寓"]],
        [], "阵型变化", "【示例】我还在公寓，队友已经到了 B 小道。此刻哪些人在等我，哪些人还在路上？",
        review(
            "分批夹 B · 两条路线在后半段汇合",
            "【示例】首批三人先到 B。Quill 后来经货车在 83.77 秒入 B，Flint 从 B 小道在 83.98 秒入 B。这个时间差只描述第二批，不能说五人同时到。",
            [[8, {"T 出生区": 3, "房屋": 2}], [20, {"中路上段": 3, "宫殿内": 1, "下水道": 1}],
             [56.14, {"B 小道": 2, "中路上段": 1, "下水道": 1, "后巷": 1}], [62.14, {"B 小道": 4, "公寓": 1}]],
            [[65.14, {"B 小道": 4, "公寓": 1}], [68.14, {"B 小道": 3, "B 点": 1, "公寓": 1}], [80, {"B 点": 3, "货车": 1, "B 小道": 1}]],
            [["Quill", "公寓", "公寓", "公寓", "公寓"], ["Sable", "B 小道", "B 小道", "B 小道", "B 点"],
             ["Onyx", "B 小道", "B 小道", "B 小道", "B 小道"], ["Rune", "中路上段", "B 小道", "B 小道", "B 小道"],
             ["Flint", "下水道", "B 小道", "B 小道", "B 小道"]],
            "没有在场队友和你标在同一区域。不同区域也可能相邻，先问清谁已经到、谁还在路上。",
            [], pattern="疑似夹 B。Sable 从B 小道在 68.56 秒、Quill 从货车在 83.77 秒进入同一区域。",
            thought="【示例】我要把第一批人的时间和自己的时间分开。",
            ifsmoke="【示例】假设公寓这边被烟隔开，队友先前看到的情况可能已经变化。",
            pov={"self": {"blind": "nodata", "smoke": "unknown"}, "mates": [{"name": "Sable", "blind": "nodata", "smoke": "unknown"}],
                 "note": f"【{TAG}】这张地图没有碰撞网格，解析结果里也没有直接受闪记录。"},
        ),
        [[1, "公寓", 3], [2, "公寓", 2], [3, "公寓", 0], [4, "公寓", 5], [5, "公寓", 1], [6, "公寓", 4]],
        "6 秒内，各整秒都在公寓附近。首尾水平净位移约 9 个游戏单位。",
        move=2, order=3,
        note=f"【{TAG}】已经有人到了 B，Flint 还在下水道一侧。我和他在不同区域，谁能先确认自己到哪了？",
        map={"radar": "mirage", "self": {"name": "Quill", "x": -1800, "y": 600, "yaw": 0},
             "mates": [{"name": "Sable", "x": -900, "y": 200}]},
    ))

    # 6 · Mirage R12 CT · 精选 · 只剩一人（没有队友，第三个情境禁用）· 没有 map / pov
    cards.append(card(
        1, 12, 98112, 88.4, "Rook", "CT", "丛林", [1, 2],
        [], [[-6, "连接"], [-3, "丛林"], [0, "丛林"]],
        [[-9.0, "已下包，未标注地点"], [-2.0, "Garnet 阵亡"], [0, "Jasper 阵亡（半秒前 · A 点）"]],
        "队友阵亡", "【示例】现在只剩我了。哪些消息已经过时？我需要什么新信息才会改主意？",
        review(
            "单人阶段", "最后一人只能沿用先前的信息。要先分清哪些消息仍有队友可以更新。",
            [[80, {"A 点": 1, "丛林": 1, "连接": 1}], [82.4, {"A 点": 1, "丛林": 1, "连接": 1}], [88.4, {"丛林": 1}]],
            [[91.4, {"丛林": 1}], [94.4, {"CT 出生区": 1}]],
            [["Rook", "丛林", "丛林", "丛林", "CT 出生区"]],
            "你已没有在场队友。最后一条队友消息距今多久？情况还有没有可能已经变了？",
            [],
        ),
        [[1, "丛林", 4], [2, "丛林", 2], [3, "丛林", 110], [4, "CT 出生区", 230], [5, "CT 出生区", 228], [6, "CT 出生区", 190]],
        "6 秒内，丛林 → CT 出生区。首尾水平净位移约 706 个游戏单位。",
        hp=18, move=1, order=4,
        note=f"【{TAG}】前两秒几乎没动，之后离开丛林。这可以是等信息，也可以是原计划的一部分，录像没法替他选出原因。",
    ))

    # 7 · Mirage R17 T · 非精选 · 有 pattern 无 thought · marks=None
    cards.append(card(
        1, 17, 139823, 56.0, "Quill", "T", "T 出生区", [5, 5],
        [["Sable", "T 出生区"], ["Onyx", "T 出生区"], ["Rune", "侧巷 → T 出生区"], ["Flint", "宫殿内"]],
        [[-6, "后巷"], [-3, "房屋"], [0, "T 出生区"]],
        [], "阵型变化", "人数还占优。要继续原来的动作吗？哪条信息会让我重新判断？",
        review(
            "多人集中", "暂停时，5 人中有 4 人在T 出生区。队伍有明显重心，其他区域的消息更新可能更慢。",
            [[24, {"下水道": 2, "侧巷": 1, "房屋": 1, "宫殿内": 1}], [50, {"T 出生区": 2, "房屋": 1, "侧巷": 1, "宫殿内": 1}],
             [56.0, {"T 出生区": 4, "宫殿内": 1}]],
            [[59.0, {"T 出生区": 3, "T 坡": 1, "宫殿内": 1}], [62.0, {"T 坡": 3, "宫殿小巷": 1, "宫殿内": 1}], [80, {"A 点": 3, "宫殿内": 1, "T 坡": 1}]],
            [["Quill", "房屋", "T 出生区", "T 出生区", "T 坡"], ["Sable", "T 出生区", "T 出生区", "T 坡", "T 坡"],
             ["Onyx", "T 出生区", "T 出生区", "T 出生区", "T 坡"], ["Rune", "侧巷", "T 出生区", "T 出生区", "宫殿小巷"],
             ["Flint", "宫殿内", "宫殿内", "宫殿内", "宫殿内"]],
            "Sable、Onyx、Rune 和你在同一区域。你们的信息可能重复，也可能各自都只能看到一部分。先核对时间，再判断是否真的能相互照应。",
            None, pattern="疑似夹 A。Onyx 从连接在 44.86 秒、Flint 从脚手架在 45.03 秒进入同一区域。",
        ),
        [[1, "T 出生区", 120], [2, "T 出生区", 180], [3, "T 出生区", 200], [4, "T 坡", 215], [5, "T 坡", 220], [6, "T 坡", 198]],
        "6 秒内，T 出生区 → T 坡。首尾水平净位移约 1090 个游戏单位。",
        move=88,
    ))

    # 8 · 同一暂停点换到 Flint · 非精选 · 没有后续采样 · marks=[]
    cards.append(card(
        1, 17, 139823, 56.0, "Flint", "T", "宫殿内", [5, 5],
        [["Quill", "房屋 → T 出生区"], ["Sable", "T 出生区"], ["Onyx", "T 出生区"], ["Rune", "侧巷 → T 出生区"]],
        [[-6, "宫殿内"], [-3, "无采样"], [0, "宫殿内"]],
        [], "阵型变化", "人数还占优。要继续原来的动作吗？哪条信息会让我重新判断？",
        review(
            "多人集中", "暂停时，5 人中有 4 人在T 出生区。队伍有明显重心，其他区域的消息更新可能更慢。",
            [[56.0, {"T 出生区": 4, "宫殿内": 1}]], [],
            [["Flint", "宫殿内", "宫殿内", "宫殿内", "宫殿内"], ["Quill", "房屋", "T 出生区", "T 出生区", "T 坡"],
             ["Sable", "T 出生区", "T 出生区", "T 坡", "T 坡"], ["Onyx", "T 出生区", "T 出生区", "T 出生区", "T 坡"],
             ["Rune", "侧巷", "T 出生区", "T 出生区", "宫殿小巷"]],
            "没有在场队友和你标在同一区域。不同区域也可能相邻，先问清谁已经到、谁还在路上。", [],
        ),
        [], "没有连续一秒的本人采样，无法据此评价行动。", hp=None, move=None,
    ))

    # 9 · Inferno R20 CT · 非精选 · 有 map（坐标带拖尾、无朝向）· pov 只有 self，两段受闪重叠取最大值
    cards.append(card(
        0, 20, 206659, 19.9, "Moss", "CT", "B 点", [5, 5],
        [["Kestrel", "A 点"], ["Vireo", "大坑"], ["Tarn", "拱门 → CT 出生区"], ["Heron", "B 点"]],
        [[-6, "CT 出生区"], [-3, "B 点"], [0, "B 点"]],
        [], "阵型变化", "人数刚回到均势。我现在离开这里，队友能接上吗？",
        review(
            "两区同时有人", "A、B 两区都还有队友。看两边由谁继续提供消息，不能把区域人数直接当成能同时配合的人数。",
            [[8, {"CT 出生区": 3, "A 点": 1, "拱门": 1}], [13.9, {"B 点": 1, "CT 出生区": 2, "A 点": 1, "拱门": 1}],
             [19.9, {"B 点": 2, "A 点": 1, "大坑": 1, "CT 出生区": 1}]],
            [[22.9, {"B 点": 2, "A 点": 1, "大坑": 1, "CT 出生区": 1}]],
            [["Moss", "B 点", "B 点", "B 点", "B 点"], ["Kestrel", "A 点", "A 点", "A 点", "A 点"], ["Vireo", "大坑", "大坑", "大坑", "大坑"],
             ["Tarn", "拱门", "CT 出生区", "CT 出生区", "B 点"], ["Heron", "B 点", "B 点", "B 点", "B 点"]],
            "Heron 和你在同一区域。你们的信息可能重复，也可能各自都只能看到一部分。先核对时间，再判断是否真的能相互照应。",
            [["Heron", -1.5, 0, 4]],
            pov={"self": {"blind": {"remain": 2.25, "duration": 3.84, "intensity": 0.9, "overlap": 2},
                          "smoke": {"level": "视野方向没有烟", "centerT": 1.0, "fraction": 0.0}},
                 "note": f"【{TAG}】两段受闪记录重叠，这里取较大的一段，不相加。"},
        ),
        [[1, "B 点", 20], [2, "B 点", 15], [3, "B 点", 4]],
        "3 秒内，各整秒都在B 点附近。首尾水平净位移约 31 个游戏单位。",
        hp=41, move=9,
        map={"radar": "inferno",
             "self": {"name": "Moss", **dict(zip("xy", world(505, 215))), "trail": path((560, 150), (540, 180), (520, 205))},
             "mates": [{"name": "Heron", **dict(zip("xy", world(470, 250))), "yaw": 270},
                       {"name": "Tarn", **dict(zip("xy", world(880, 330))), "trail": path((800, 470), (840, 400))},
                       {"name": "Kestrel", **dict(zip("xy", world(830, 700)))},
                       {"name": "Vireo", **dict(zip("xy", world(930, 820)))}],
             "review": {"after": path((503, 218), (500, 220), (500, 221))}},
    ))

    # 战术库：文字来自 awareness.py 的 BOOK；案例与时间线是夹具自己编的
    cases = {0: 5, 2: 7, 4: 3, 7: 7, 8: 3, 10: 2, 12: 0, 13: 6}
    guide = []
    for i, entry in enumerate(book_entries()):
        k = cases.get(i)
        trace = [] if k is None else [
            ["示例 · 第 20 秒", f"（{TAG}）多数人在同一路线，一人单独活动"],
            ["示例 · 暂停时", f"{cards[k]['name']} 在{cards[k]['place']}，己方存活 {cards[k]['pop'][0]} 人"],
            ["示例 · 约 +3 秒", "区域分布出现变化，先后顺序以逐秒数据为准"],
        ]
        guide.append([*entry, k, trace])
    cards = [real_shape(c) for c in cards]
    # 定妆照（可选）：一张能加载的内嵌图，一张必然失败的地址，用来验证回退到原创造型
    ok = "data:image/svg+xml," + "%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 8 9'%3E%3Crect width='8' height='9' fill='%23324'/%3E%3Ccircle cx='4' cy='3.4' r='2' fill='%23cba'/%3E%3Cpath d='M0 9Q4 4 8 9Z' fill='%23579'/%3E%3C/svg%3E"
    portraits = {"Ibis": ok, "Kestrel": "data:image/png;base64,AAAA"}
    return {"games": games, "cards": cards, "guide": guide, "portraits": portraits}


def render(deck):
    template = (COLLECTOR / "awareness_template.html").read_text(encoding="utf-8")
    assert template.count("__DECK_JSON__") == 1, "模板里的数据占位符必须恰好出现一次"
    data = json.dumps(deck, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return template.replace("__DECK_JSON__", data.replace("<", r"<"))


def main():
    parser = argparse.ArgumentParser(description="RoundMind 预览夹具（示例数据，非比赛记录）")
    parser.add_argument("-o", "--output", type=Path, default=HERE / "out" / "RoundMind-preview.html")
    args = parser.parse_args()
    deck = build()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(render(deck), encoding="utf-8", newline="\n")
    print(f"已写出 {args.output.resolve()} · {len(deck['games'])} 场 · {len(deck['cards'])} 张卡 · {len(deck['guide'])} 个战术条目")


if __name__ == "__main__":
    main()
