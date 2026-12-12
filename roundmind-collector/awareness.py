"""RoundMind · 战术与选手视角复盘 (离线，64 tick CS2 5v5)

在 roundmind-collector 下安装 requirements-analysis.txt 后运行
    python awareness.py
可选中多份 Demo，也可运行 python awareness.py match.dem -o my-review.html
使用 RoundMind 的回合解析器。该入口不改写桌面版缓存，无需联网或模型密钥。
复盘文件只供本地使用，含选手昵称和不同视角的独立题目，请勿当作反作弊隔离。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

import pov
from collector.demo import parse_demo
from collector.replay import TICK_RATE as HZ
from demoparser2 import DemoParser


def scored_rounds(match):
    """A server restore can cause two complete copies of one game round."""
    result = []
    for rnd in match["rounds"]:
        if result and rnd["game_round"] == result[-1]["game_round"]:
            result.pop()
        result.append(rnd)
    return result


def checkpoints(match):
    # Filter the global feed down to public notices before generating any prompts.
    feed = defaultdict(list)
    for k in match["kills"]:
        feed[k["round"]].append((k["tick"], "out", k["victim_id"]))
    for event in match.get("c4", ()):
        if event["action"] == "bomb_planted":
            feed[event["round"]].append((event["tick"], "plant", None))

    for rnd in scored_rounds(match):
        initial = rnd["players"]
        if Counter(initial.values()) != {"CT": 5, "T": 5}:
            continue
        alive = set(initial)
        history = []
        groups = defaultdict(list)
        for tick, kind, pid in feed[rnd["number"]]:
            groups[tick].append((kind, pid))
        for tick in sorted(groups):
            if tick < rnd["live_tick"]:
                continue
            prev = Counter(initial[p] for p in alive)
            planted = False
            for kind, pid in groups[tick]:
                if kind == "plant":
                    planted = True
                    history.append((tick, "plant", None))
                elif pid in alive:
                    alive.remove(pid)
                    history.append((tick, "out", pid))
                else:
                    # An unidentified player makes the public count unreliable.
                    alive.clear()
                    break
            left = Counter(initial[p] for p in alive)
            if not left["T"] or not left["CT"]:
                break
            for side, other in (("T", "CT"), ("CT", "T")):
                own = sorted(p for p in alive if initial[p] == side)
                if planted:
                    cue = "已下包"
                elif prev[side] == 5 and left[side] < 5:
                    cue = "首位队友阵亡"
                elif prev[side] > 1 and left[side] == 1:
                    cue = "只剩自己"
                else:
                    continue
                yield {
                    "round": rnd["game_round"],
                    "start": rnd["live_tick"],
                    "end": rnd["end_tick"],
                    "tick": tick,
                    "side": side,
                    "own": own,
                    "pop": [left[side], left[other]],
                    "cue": cue,
                    "notices": [
                        (
                            t,
                            "plant" if k == "plant" else "mate" if initial[p] == side else "other",
                            p if k != "plant" and initial[p] == side else None,
                        )
                        for t, k, p in history
                    ],
                }


def sample(path, points):
    wanted = set()
    for pt in points:
        t = pt["tick"]
        wanted.add(max(pt["start"], t - HZ // 2))
        wanted.update(t + HZ * i for i in [-6, -3] if t + HZ * i >= pt["start"])
        wanted.update(range(t, min(t + 6 * HZ, pt["end"]) + 1, HZ // 4))
    if not wanted:
        return {}
    cols = ["team_num", "is_alive", "X", "Y", "health", "last_place_name", "game_time"]
    data = DemoParser(str(path)).parse_ticks(cols, ticks=sorted(wanted))
    rows = defaultdict(dict)
    for tick, pid, team, alive, x, y, hp, loc, clock in data[["tick", "steamid", *cols]].itertuples(
        index=False, name=None
    ):
        if not alive or not hp or not math.isfinite(hp) or hp <= 0 or team not in (2, 3):
            continue
        if not all(isinstance(v, (float, int)) and math.isfinite(v) for v in (x, y, clock)):
            continue
        rows[tick][str(pid)] = (
            "T" if team == 2 else "CT",
            x,
            y,
            int(hp),
            loc if isinstance(loc, str) and loc else "?",
            clock,
        )
    return dict(rows)


AREAS = {
    "?": "区域未知",
    "BombsiteA": "A 点",
    "BombsiteB": "B 点",
    "CTSpawn": "CT 出生区",
    "TSpawn": "T 出生区",
    "Middle": "中路",
    "TopofMid": "中路上段",
    "LowerMid": "中路下段",
    "SecondMid": "侧道",
    "Banana": "香蕉道",
    "Arch": "拱门",
    "Apartments": "公寓",
    "Balcony": "阳台",
    "Pit": "大坑",
    "Ruins": "遗迹",
    "Library": "书房",
    "Underpass": "下水道",
    "BackAlley": "后巷",
    "Jungle": "丛林",
    "SideAlley": "侧巷",
    "Stairs": "楼梯",
    "Truck": "货车",
    "Shop": "超市",
    "SnipersNest": "中窗",
    "Scaffolding": "脚手架",
    "PalaceInterior": "宫殿内",
    "PalaceAlley": "宫殿小巷",
    "Ladder": "梯子间",
    "Connector": "连接",
    "House": "房屋",
    "TRamp": "T 坡",
    "Outside": "外场",
    "Rafters": "横梁",
    "Control": "控制室",
    "Decon": "消毒间",
    "LockerRoom": "更衣室",
    "Vents": "通风管",
    "Crane": "吊车",
    "Heaven": "高台",
    "Tunnels": "通道",
    "Admin": "办公室",
    "Roof": "屋顶",
    "HutRoof": "小屋顶",
    "Hut": "小屋",
    "Garage": "车库",
    "Observation": "观察室",
    "Trophy": "奖杯室",
    "Vending": "售货机",
    "Silo": "筒仓",
    "Lobby": "大厅",
    "Squeaky": "铁门",
    "Ramp": "斜坡",
    "Mini": "正门",
    "Hell": "高台下",
    "Secret": "外场楼梯",
}


def area(loc, map_id):
    if loc == "Catwalk":
        return "B 小道" if map_id == "de_mirage" else "走廊"
    return AREAS.get(loc, loc)


def dist(a, b):
    return math.hypot(b[1] - a[1], b[2] - a[2])


def prompt_card(point, pid, names, rows, map_id):
    """Allowlist for the prompt. Do not read an opponent row, an outcome or a later frame."""
    t, side = point["tick"], point["side"]
    if pid not in point["own"]:
        return None

    def known(at, player):
        if not (point["start"] <= at <= t):
            return None
        s = rows.get(at, {}).get(player)
        return s if s and s[0] == side else None

    me = known(t, pid)
    if me is None:
        return None
    past = []
    for offset in (-6, -3, 0):
        s = known(t + offset * HZ, pid)
        past.append([offset, area(s[4], map_id) if s else "无采样"])
    mates = []
    for ally in point["own"]:
        if ally == pid:
            continue
        s, prev = known(t, ally), known(t - 3 * HZ, ally)
        place = area(s[4], map_id) if s else "无采样"
        if prev and s and prev[4] != s[4]:
            place = area(prev[4], map_id) + " → " + place
        mates.append([names.get(ally, "队友"), place])
    notices = []
    plant = None
    for tick, k, who in point["notices"]:
        if tick > t:
            continue
        if k == "plant":
            msg = "已下包，未标注地点"
            plant = tick
        elif k == "mate":
            msg = names.get(who, "队友") + " 阵亡"
            previous = known(tick - HZ // 2, who) if tick == t else None
            if previous:
                msg += "（半秒前 · " + area(previous[4], map_id) + "）"
        else:
            msg = "对方少一人"
        notices.append([round((tick - t) / HZ, 2), msg])
    feed = notices[-4:]
    if plant is not None and not any("下包" in v for _, v in feed):
        feed.insert(0, [round((plant - t) / HZ, 2), "已下包，未标注地点"])
    a, b = point["pop"]
    if a == 1:
        ask = "现在只剩我了。哪些消息已经过时？我需要什么新信息才会改主意？"
    elif point["cue"] == "已下包":
        ask = "提示刚响。看看我和队友各在哪儿，下一步有必要改变原来的路线吗？"
    elif a > b:
        ask = "人数还占优。要继续原来的动作吗？哪条信息会让我重新判断？"
    elif a == b:
        ask = "人数刚回到均势。我现在离开这里，队友能接上吗？"
    else:
        ask = "少了队友，我手上有多少信息？现在有理由改变原计划吗？"
    prior = known(t - HZ // 2, pid)
    movement = round(dist(prior, me)) if prior else None
    return {
        "move": movement,
        "r": point["round"],
        "tick": t,
        "sec": round((t - point["start"]) / HZ, 2),
        "name": names[pid],
        "side": side,
        "hp": me[3],
        "place": area(me[4], map_id),
        "pop": point["pop"],
        "mates": mates,
        "past": past,
        "events": feed,
        "cue": point["cue"],
        "ask": ask,
    }


def continuation(point, pid, rows, map_id):
    """Only the subject's own motion is compared, never the round result."""
    t = point["tick"]
    start = rows[t][pid]
    last = start
    after = []
    for sec in range(1, 7):
        tick = t + HZ * sec
        if tick > point["end"]:
            break
        s = rows.get(tick, {}).get(pid)
        if not s or s[0] != start[0] or abs(s[5] - start[5] - sec) > 0.05:
            break
        after.append([sec, area(s[4], map_id), round(dist(last, s))])
        last = s
    if not after:
        return [], "没有连续一秒的本人采样，无法据此评价行动。"
    route = [area(start[4], map_id)]
    for _, loc, _ in after:
        if loc != route[-1]:
            route.append(loc)
    signal = " → ".join(route) if len(route) > 1 else f"各整秒都在{route[0]}附近"
    return (
        after,
        f"{len(after)} 秒内，{signal}。首尾水平净位移约 {round(dist(start, last))} 个游戏单位。",
    )


# Source identifiers for the four manually reviewed demos. Only exact files get annotations.
MATCHES = {
    "054d633e5ec0610d08cbbe25c9ecc7737bae3da80bba8711c5b70419b97cf913": (
        "9z × PARIVISION",
        "matches/2395492/9z-vs-parivision-xse-pro-league-guangzhou-2026",
    ),
    "321cfe8bd30501f9040a9ae0cfaca900b6db1cc6cc6ab026f56b86a5b3e20ddc": (
        "B8 × Vitality",
        "matches/2394170/b8-vs-vitality-iem-atlanta-2026",
    ),
    "bd006dbdbc90a077cb5cf059bb39b51b25b8e35751fa14fab468a5619e4dd299": (
        "MOUZ NXT × Ursa",
        "stats/matches/mapstatsid/226753/ursa-vs-mouz-nxt",
    ),
    "99741c692a26e146f5b861205c7a1843a1ae8a1541f172a90fd7fa5210a0b34e": (
        "RED Canids × 9z",
        "stats/matches/mapstatsid/221001/9z-vs-red-canids",
    ),
}

FOCUS = {
    ("9z × PARIVISION", 22922, "Jame"): (
        "HObbit 刚倒下，人数回到 4 对 4。我现在离开 A 点，谁能接上？",
        "我身边还有一名队友，公寓也有人。另一边刚少了 HObbit，xiELO 还在 B 点。可以考虑往回走，但还缺对方人数的消息。注意，Jame 在通知前半秒已经移动了约 65 个单位，不能说是这条通知让他起步的。",
    ),
    ("9z × PARIVISION", 83545, "Jame"): (
        "我从雷达上看到 xiELO 还在香蕉道。如果接下来几秒没有新消息，我要继续按原来的节奏走，还是先确认他能不能接上？哪一条新信息会让我改变选择？",
        "从你当时看到的雷达，只能确认 xiELO 还在香蕉道。切到他的记录，这一刻他的受闪区间估计还剩约 1.06 秒（tick 83358 起，记录时长 3.976 秒）。他能不能看清、有没有开口，都不能从这条记录确定。Jame 本回合到这一刻没有受闪记录。记录显示，之后六个整秒采样 Jame 都在 A 点，首尾相差约 119 个单位；xiELO 约在 +3.13 秒回到 B。可能的解释是 Jame 在等香蕉道那一侧的新消息。替代解释是他刚完成上一轮换位，本来就该守在 A。现有数据没有语音，分不出是哪一种。这是复盘推演，不是 Jame 的原话。",
    ),
    ("MOUZ NXT × Ursa", 106432, "ay0k"): (
        "刚才和我同在公寓的队友倒了。我们还剩四人，我要马上接着走吗？",
        "人数优势是全队的，眼前未必有人跟得上我。逐 tick 核对后，ay0k 前 1.5 秒水平净移约 178 个单位，接下来的 4.5 秒水平位置几乎没变。这可以是等人、听信息，或原计划的一部分。录像没法替他选出原因。",
    ),
    ("B8 × Vitality", 77434, "apEX"): (
        "我刚从 CT 出生区来到丛林。flameZ 在 A 点附近倒下，我要改掉原来的路线吗？",
        "先把时间分开。暂停前 apEX 已在移动。暂停后约 0.47 秒和 0.97 秒，对方又分别少了一人。到第 3 秒他在 A 点。最初的 4 对 5 和一秒后的 4 对 3，值得分开判断，别拿后来的信息替之前的选择找理由。",
    ),
    ("B8 × Vitality", 83623, "apEX"): (
        "又是 4 对 5。两名队友在宫殿，一名在公寓。我现在最想问队友哪一句？",
        "可以先问「下水道刚才确认了几个人？消息有多新？」队友刚才的位置只能说明他在哪里。六次整秒采样里 apEX 一直在 CT 出生区，仍有小范围移动。不能从停留推断他在犹豫。",
    ),
    ("RED Canids × 9z", 31961, "dgtgod"): (
        "我只剩 9 HP，刚从通风管一带走到消毒间。队友在外场附近倒下，我要马上改变路线吗？",
        "我知道自己的血量，也能看到队友分布，但“外场少一人”还不能回答哪里更急。第一秒后他有一段水平移动很小的时间，到第 6 秒出现在 B 点区域。多层地图上，同一个平面距离也未必对应相同的到达时间。",
    ),
    ("9z × PARIVISION", 64052, "Jame"): (
        "提示响了，我在 B 点，只剩 18 HP。两名队友分别在哪儿，我需要先确认什么？",
        "我可以先确认队友还要多久才能靠近。Jame 前一秒移动较多，之后每秒净位移变小。这里没用下包者的坐标，也没有把提示音当成精准报点。也可以换到同一时刻的 zweih，看看他能得到什么信息。",
    ),
    ("9z × PARIVISION", 64052, "zweih"): (
        "换到同一时刻的 zweih。我人在 A 点。现在队友能告诉我、而我自己还没确认的是什么？",
        "同一个提示，两个人手上的信息不同。zweih 从 A 点经书房到了 CT 出生区。看到两人的路线可以讨论配合，但队内究竟怎么沟通、由谁发起，仍需要语音或本人复述。",
    ),
}


MASK = "CCSPlayerPawn.m_bSpottedByMask"


def context_samples(path, match, points):
    times = set()
    for rnd in scored_rounds(match):
        times.update(range(rnd["live_tick"], rnd["end_tick"] + 1, HZ // 4))
    for pt in points:
        t = pt["tick"]
        times.update(range(t, max(pt["start"] - 1, t - 6 * HZ - 1), -8))
        times.update(range(t, min(pt["end"], t + 6 * HZ) + 1, 8))
        times.update(t - s * HZ for s in [12, 18] if t - s * HZ >= pt["start"])
    if not times:
        return {}
    fields = ["team_num", "is_alive", "last_place_name", MASK]
    parser = DemoParser(str(path))
    data = parser.parse_ticks(fields, ticks=sorted(times))
    if MASK not in data.columns:
        data[MASK] = None
    table = defaultdict(dict)
    for t, uid, team, alive, place, seen in data[["tick", "steamid", *fields]].itertuples(
        index=False, name=None
    ):
        if team not in (2, 3) or not alive:
            continue
        who = (
            tuple(str(x) for x in seen)
            if hasattr(seen, "__iter__") and not isinstance(seen, str)
            else None
        )
        table[t][str(uid)] = (
            "T" if team == 2 else "CT",
            place if isinstance(place, str) and place else "?",
            who,
        )
    return dict(table)


def route_signal(table, rnd, names, map_id):
    """Post-round Mirage candidates only. Use T-side paths, never opponent positions."""
    if map_id != "de_mirage":
        return ""
    opened = rnd["live_tick"]
    directions = {
        "BombsiteB": ({"Catwalk"}, {"Apartments", "Truck"}),
        "BombsiteA": ({"Connector", "Stairs", "Jungle"}, {"PalaceInterior", "Scaffolding", "TRamp"}),
    }
    arrivals = defaultdict(list)
    for who, side in rnd["players"].items():
        if side != "T":
            continue
        previous = None
        sites = set()
        for tick in range(opened, rnd["end_tick"] + 1, HZ // 4):
            state = table.get(tick, {}).get(who)
            if not state or state[0] != "T":
                previous = None
                continue
            loc = state[1]
            if loc in directions and loc not in sites:
                sites.add(loc)
                for branch in directions[loc]:
                    if previous in branch:
                        arrivals[loc].append((tick, who, previous))
            previous = loc
    out = []
    for site, entries in arrivals.items():
        a, b = directions[site]
        pairs = [
            (abs(t - u), t, u, k, z, x, y)
            for t, k, x in entries
            for u, z, y in entries
            if x in a and y in b and k != z
        ]
        if pairs:
            gap, t, u, k, z, x, y = min(pairs)
            if gap <= 4 * HZ:
                data = sorted([(t, k, x), (u, z, y)])
                note = "、".join(
                    f"{names[pid]} 从{area(place, map_id)}在 {(event - opened) / HZ:g} 秒"
                    for event, pid, place in data
                )
                out.append(f"疑似夹 {site[-1]}。{note}进入同一区域。")
        elif (
            site == "BombsiteB"
            and len(entries) >= 3
            and all(item[2] in b for item in entries)
            and max(e[0] for e in entries) - opened <= 35 * HZ
        ):
            out.append(
                f"单路快 B 候选。解冻后 35 秒内，有 {len(entries)} 名队员从公寓或货车一侧进入 B。"
            )
    return " ".join(out)


# These functions produce the debrief only. The prompt never reads team routes,
# smoke intervals, field-level observer lists or the later part of a round.
def smoke_window(events, r, side, t, names):
    opened = {}
    missing = 0
    for e in sorted(events, key=lambda x: x["tick"]):
        if e["round"] != r or e["side"] != side or e["type"] != "smokegrenade" or e["tick"] > t:
            continue
        key = (e.get("actor_id"), e.get("entity_id"))
        if None in key:
            if e["action"] == "start":
                missing += 1
        elif e["action"] == "start":
            opened[key] = e["tick"]
        elif e["action"] == "end":
            opened.pop(key, None)
    result = []
    for (pid, _), start in sorted(opened.items(), key=lambda x: -x[1]):
        result.append([names.get(pid, "队员"), round((t - start) / HZ, 2), start])
    return result, missing


def team_markers(table, side, subject, t, first, last, names):
    """Anonymize in memory. A shared game marker is not proof of sight or attention."""
    overlap = defaultdict(list)
    has_data = False
    for at in range(t - ((t - first) // 8) * 8, last + 1, 8):
        states = table.get(at, {})
        team = {k for k, row in states.items() if row[0] == side}
        if subject not in team:
            continue
        sample = set()
        for opponent in states.values():
            if opponent[0] == side or opponent[2] is None:
                continue
            has_data = True
            peers = team.intersection(opponent[2])
            if subject in peers:
                sample.update(peers - {subject})
        for peer in sorted(sample):
            overlap[peer].append(at)
    if not has_data:
        return None
    out = []
    for k, hits in overlap.items():
        for is_past in (True, False):
            group = [at for at in hits if (at <= t) == is_past]
            if group:
                out.append(
                    [
                        names.get(k, "队友"),
                        round((group[0] - t) / HZ, 2),
                        round((group[-1] - t) / HZ, 2),
                        len(group),
                    ]
                )
    return out


def shape_description(history, side):
    # Use only recorded labels. Distinct regions can be adjacent or on different floors.
    if not history:
        return "缺少区域采样", "现有记录无法辨认当时的团队分布。"
    _sec, counts = history[-1]
    total = sum(counts.values())
    top = max(counts, key=counts.get)
    num = counts[top]
    if total == 1:
        return "单人阶段", "最后一人只能沿用先前的信息。要先分清哪些消息仍有队友可以更新。"
    if total >= 3 and num >= 3 and num * 4 >= total * 3:
        return (
            "多人集中" if side == "T" else "多人集中防守"
        ), f"暂停时，{total} 人中有 {num} 人在{top}。队伍有明显重心，其他区域的消息更新可能更慢。"
    if counts.get("A 点", 0) and counts.get("B 点", 0):
        return (
            "两区同时有人",
            "A、B 两区都还有队友。看两边由谁继续提供消息，不能把区域人数直接当成能同时配合的人数。",
        )
    if num == 1:
        return (
            "队员分处不同区域",
            f"{total} 名队员分布在 {total} 个不同的区域标签里。信息来源分散，各自的到达时间可能不一致。",
        )
    return (
        "局部结伴，其余分散",
        f"至少 {num} 人在{top}。相同的地名可能包含不同高度和遮挡，仍要核对两人的动作有没有重合。",
    )


def debrief(pt, pid, names, map_id, table, match, rnd):
    t, side = pt["tick"], pt["side"]
    start, end = pt["start"], pt["end"]

    def own(at):
        return {
            k: area(state[1], map_id)
            for k, state in table.get(at, {}).items()
            if state[0] == side and state[1] != "?"
        }

    def picture(at):
        return dict(Counter(own(at).values()).most_common())

    # A record every two seconds is used for the opening and mid-round.
    early = [start + s * HZ for s in (8, 20, 40, 60, 80, 100) if start + s * HZ < t - 6 * HZ]
    times = early + [at for at in (t - 6 * HZ, t) if at >= start]
    hist = [[round((at - start) / HZ, 2), picture(at)] for at in times if picture(at)]
    if not hist or hist[-1][0] != round((t - start) / HZ, 2):
        hist = []
    title, read = shape_description(hist, side)
    route = []
    now = own(t)
    for k in [pid] + [q for q in pt["own"] if q != pid]:
        before = own(t - 3 * HZ).get(k) if t - 3 * HZ >= start else None
        route.append(
            [
                names.get(k, "队友"),
                before,
                now.get(k),
                *[own(t + s * HZ).get(k) if t + s * HZ <= end else None for s in (3, 6)],
            ]
        )
    # Only the team as a whole is summarized in the optional end-of-round view.
    # No opponent routes, identities, scores or outcomes are sent to the page.
    later = []
    for sec in range(8, 1 + (end - start) // HZ, 8):
        at = start + sec * HZ
        if at > t + HZ * 6:
            later.append([sec, picture(at)])
    if later:
        later = [later[i] for i in sorted({0, len(later) // 2, len(later) - 1})]
    after = [[round((t - start) / HZ + s, 2), picture(t + s * HZ)] for s in (3, 6) if t + s * HZ <= end]
    smoke, unpaired = smoke_window(match.get("utility", []), rnd["number"], side, t, names)
    marks = team_markers(table, side, pid, t, max(start, t - HZ * 6), min(end, t + HZ * 6), names)
    at_home = [names.get(k, "队友") for k in now if k != pid and now[k] == now.get(pid)]
    if at_home:
        relation = (
            "、".join(at_home)
            + " 和你在同一区域。你们的信息可能重复，也可能各自都只能看到一部分。先核对时间，再判断是否真的能相互照应。"
        )
    elif len(pt["own"]) == 1:
        relation = "你已没有在场队友。最后一条队友消息距今多久？情况还有没有可能已经变了？"
    elif len(now) != len(pt["own"]):
        relation = "当前缺少部分队友的区域采样，无法判断谁能及时接上。"
    else:
        relation = "没有在场队友和你标在同一区域。不同区域也可能相邻，先问清谁已经到、谁还在路上。"
    return {
        "label": title,
        "interpret": read,
        "history": hist,
        "tail": after + later,
        "team": route,
        "relation": relation,
        "marks": marks,
        "smoke": smoke,
        "unpaired": unpaired,
    }


# Human review notes are selected by exact file digest via MATCHES and by player and tick.
# Each includes an alternative explanation or a way to challenge the initial interpretation.
LESSONS = {
    ("9z × PARIVISION", 22922, "Jame"): (
        "分区防守，随后多人换位",
        "我在 A，slaxejezzz 也在，zweih 还在公寓。刚参与交锋的 xiELO 仍在 B。我要想的第一件事，是我一走，A 这边有没有人接得上。",
        "zweih 在 +2.80 秒进入 A，Jame 在 +3.55 秒到 CT 出生区，slaxejezzz 在 +4.19 秒到书房。三个人的动作接在了一起。Jame 提前就在移动，也可能是原计划恰好在此时展开。",
        "如果另一边的观察被烟打断，xiELO 之前的信息就需要更新。烟刚生效，也不代表 Jame 已知道它挡了哪一侧。",
    ),
    ("9z × PARIVISION", 83545, "Jame"): (
        "一侧回收，其他区域保持",
        "我刚从公寓回来，zweih 转去大坑，另一个队友在中路上段。刚参与交锋的是 HObbit，他已经退场了。现在能更新那边情况的是谁？",
        "xiELO 在 +3.13 秒回到 B。另三人接下来 6 秒都没换区域。与第 3 局相比，A 的人员分布和先前参与交锋的人都不同。也可能是 Jame 才刚完成上一轮换位。",
        "这条烟雾记录已有 18.11 秒。录像后来在 +3.95 秒记录其结束，但暂停那一刻不能把这个精确时间当成已知条件。",
    ),
    ("B8 × Vitality", 77434, "apEX"): (
        "一人先动，队友随后换区",
        "我已经走到丛林，ZywOo 在 A。另一侧还有两个人。眼下要判断的是，刚才的消息会不会马上被下一条消息推翻。",
        "ropz 约在 +0.36 秒到了 CT 出生区。此后不到一秒，人数已从 4 对 5 变成 4 对 3。apEX 约在 +2.73 秒到 A。后面的决定可能是在回应新消息，不能拿第 3 秒的形势解释第 0 秒。",
        "即使两个人稍后有共同标记，也不能据此反推暂停时他们视野相通。若其中一人的画面被遮住，原本的同步判断就需要重做。",
    ),
    ("B8 × Vitality", 83623, "apEX"): (
        "多人分布在两侧，中间保留机动",
        "我在 CT 出生区。宫殿里有两名队友，但他俩是一起动，还是一个在走，一个在等？这会影响我对他们还能提供多少信息的判断。",
        "暂停前五个一秒窗口，flameZ 每秒净移约 91 至 111 单位，ropz 只有约 2 至 8。两人同处宫殿，动作节奏却很不同。apEX 可能在等进一步消息，也可能本来就负责留在中间。",
        "假如一人的画面受烟影响，另一人的描述就更重要。即使队友都说“没看到”，也要区分看过和看不到。",
    ),
    ("MOUZ NXT × Ursa", 106432, "ay0k"): (
        "人数占优，局部节奏放慢",
        "我方还有四人，但刚和我同处公寓的人已离场。其他三名队友分处不同区域。此刻我更想知道的是谁能及时给我新的消息。",
        "ay0k 移动约 1.5 秒后，水平位置在随后 4.5 秒几乎没变。xelex 在第 5 秒采样时到了 B。等待配合是一种解释，重新听取信息也是一种解释。",
        "如果公寓一带的观察中断，几秒前的消息就有可能过时。同一条消息从两个人口中重复一次，也不等于获得了两次独立确认。",
    ),
    ("RED Canids × 9z", 31961, "dgtgod"): (
        "分层站位，队员不同步",
        "我只剩 9 HP，刚从通风管来到消毒间。队友的区域标记看起来不远，但他们跟我在同一层吗？",
        "这段的第 1 秒到第 4 秒水平位置变化很小，第 6 秒出现在 B 点区域。可能在等同步，也可能在确认路径。Nuke 存在上下层，地名不能换算成准确的到达时间。",
        "两条己方烟雾的时间不同。若一层画面受遮挡，不能直接推断另一层也看不见。",
    ),
    ("9z × PARIVISION", 64052, "Jame"): (
        "队伍分散，等待重新汇合",
        "我在 B，只有 18 HP。一个队友在 A，另一个刚到 CT 出生区。他们现在能确认我这边的情况吗？",
        "两名队友随后经过 CT 出生区，Jame 仍在 B 区域。可以讨论他是否在等队友，也要保留血量和当前信息限制了选择的可能。",
        "假如隔着烟，队友已经到了附近也未必能复核我看到的情况。先把“到了”和“看到了”分开。",
    ),
    ("9z × PARIVISION", 64052, "zweih"): (
        "同一回合，远端队员赶来汇合",
        "我在 A，另两人分处 B 和 CT 出生区。队友知道的情况我不一定知道。我需要问清什么是刚确认的，什么只是几秒前的信息。",
        "第 1 秒在书房，第 3 秒在 CT 出生区。Jame 在同一时间仍在 B。两人的不同选择与所在区域相符，也可能来自事前约定。",
        "假如有人说“没看见”，需要先问他是否真的有观察条件。这场景不额外假定哪儿有烟。",
    ),
    ("9z × PARIVISION", 30634, "dgt"): (
        "先分散，再集中到 B 区",
        "开局我和大部队不在一起。后来五个人都到过香蕉道，现在四个队友都在 B，只有我还留在香蕉道。我跟过去之后，谁还知道这边的变化？",
        "第 8 秒 dgt 在侧道，第 20 秒在下水道，第 30 秒五人都在香蕉道。下包时四人在 B。仅凭早期分开，不能断言这是刻意假打。也可能只是到达时间不同。",
        "本方有多条烟雾记录。如果队友之间的画面被分隔，“大家都在附近”就不足以证明彼此能看到相同的情况。",
    ),
    ("B8 × Vitality", 112772, "apEX"): (
        "开局集中，随后分批进入 B 区",
        "我们四个人都在公寓。刚才几个人可能在关注同一件事。现在谁还有更新的信息？我会先弄清是不是所有人都只在重复同一条消息。",
        "第 8 秒五人都在房屋，暂停前 12 秒都在后巷，暂停时四人在公寓。3 秒后有三人在 B，mezii 还在公寓。队伍走同一路，时间上仍有先后。",
        "这个片段既有烟雾记录，也有多人共同标记。两者可以同时存在，不足以说明所有人都有同一片无遮挡的视野。",
    ),
}

MIR = "B8 × Vitality"
INF = "9z × PARIVISION"
NEW = {
    (MIR, 50735, "npl"): (
        "我还在公寓，队友已经到了 B。此刻哪些人在等我，哪些人还在路上？",
        "分批夹 B · 两条路线在后半段汇合",
        "我要把第一批人的时间和自己的时间分开。已经有人到了 B，s1zzi 还在下水道。我和他在不同区域，谁能先确认自己到哪了？",
        "解冻后 62.14 秒有四人在 B 小道，npl 在公寓。首批三人先到 B。npl 后来经货车在 83.77 秒入 B，s1zzi 从 B 小道在 83.98 秒入 B，两人只差 14 tick。这个时间差只描述第二批，不能说五人同时到。",
        "假设公寓这边被烟隔开，队友先前看到的情况可能已经变化。两路都有人，不代表两路都能及时更新信息。",
    ),
    (MIR, 119722, "ropz"): (
        "我在宫殿，三名队友都在中路上段。现在能不能认定这局一定会打 A？",
        "开局分路，后段形成夹 A",
        "现在只知道我和队友分开了。中路这批人接下来去哪还没确定，单看这一秒，夹 A 只是一个可能。",
        "到解冻后 44.86 秒，mezii 经连接进入 A。ropz 从宫殿经脚手架在 45.03 秒进入 A。两次区域变化仅差 11 tick，后面的轨迹让“夹 A”这个判断更有依据。不能把它提前三十多秒当作已知计划。",
        "如果其中一路的观察中断，两个地名之间的配合只能暂时记作待确认。",
    ),
    (MIR, 139823, "apEX"): (
        "开局大家分在不同区域，随后又回到了同一侧。哪一步才说明队伍真的换了方向？",
        "默认展开后回收，重心转到 A",
        "我早些时候在下水道。后来四个人都回到出生区，ropz 还在宫殿。队友回收的先后，比“有人曾经去过另一边”更能说明重心在变。",
        "第 24 秒两人在下水道。第 56 秒四人在出生区，ropz 仍在宫殿。第 80 秒已有三人在 A。可以确认回收转 A，但不能断言先前故意制造了假象。",
        "即使早些时候另一边有烟雾，也可能只是原来的安排。要认定假打还需要沟通或更多配合证据。",
    ),
    (INF, 212959, "Jame"): (
        "现在我离大部队较远。回想一下，这一局起初单独行动的也是我吗？",
        "四加一，单独行动的人发生了变化",
        "第 20 秒四人在香蕉道，单独在公寓的是 zweih。现在我在公寓，他和其他人一起。我要重新确认的是当前分工，不能只记开局时的角色。",
        "第 42 秒 zweih 已到香蕉道，Jame 在楼上。第 48 秒依然是四人香蕉道、一人公寓，但单人已经变成 Jame。不能把这个阵型直接等同于夹 B。",
        "一端出现烟雾后，单人一侧仍可能提供信息。能否及时传到队里，需要语音或选手说明。",
    ),
    (INF, 30634, "Jame"): (
        "我们现在集中在 A 一带。只凭刚出现的提示，我能断定大家是什么时候决定换区的吗？",
        "重防方向改变，早于下包提示",
        "还没出现提示时，大家就从 B 一侧往回走了。我要先分清，哪些变化我亲眼经历过，哪些原因只是我的猜测。",
        "解冻后第 22 秒，三人在 B、一人在香蕉道。第 32 秒四人回到 CT 出生区，第 42 秒四人在 A。下包提示到第 52.95 秒才出现。一次集体移动可能来自原计划，也可能来自其他信息。",
        "当时未见己方未结束的烟雾记录，仍然无法推出每个人的画面都清晰。",
    ),
}
NEW.update(
    {
        (INF, 142978, "Jame"): (
            "包刚下，我们四个人都标在 B 点，几乎同一刻我的画面白了一下。接下来几秒，我能默认队友看到的和我一样吗？",
            "同区四人，同一颗闪，受影响程度不同",
            "四个人在同一个地名里，听起来互相都能照应。可同一区域不等于同一个画面。我先想弄清谁现在看得清，谁能替我盯住我看不到的方向。",
            "记录显示，下包提示和 6 条受闪记录落在同一个 tick（142978），其中己方四条的记录时长约为 xiELO 3.42 秒、Jame 0.98 秒、zweih 0.94 秒、slaxejezzz 0.79 秒。同一 tick 排不出先后，不能说谁因为这颗闪做了什么。之后 Jame 前 3 秒在 B 点，第 4 秒起在香蕉道，zweih 第 5 秒起在香蕉道，xiELO 和 slaxejezzz 六秒都在 B 点。可能的解释是两人回香蕉道接正面。替代解释是这本来就是下包后的站位分工。没有语音，现有数据证明不了哪一种。",
            "按 3D 近似，这一刻 xiELO 的中心视线被烟遮住，Jame 的中心视线基本不受烟影响。两个人站在同一个地名里，画面可以完全不同。这是用碰撞网格和烟雾模型估的，不是逐像素还原。",
        ),
        (INF, 142978, "xiELO"): (
            "换到同一时刻的 xiELO。包刚下，我的画面正受闪光影响。此刻我能替队友确认什么，又有什么是我确认不了的？",
            "同一时刻换人，受影响最重的一个",
            "我离队友很近，但这一两秒我给不出新的画面信息。我要先让队友知道我现在看不清，别把我的位置当成这个方向有人在看。",
            "记录显示，xiELO 这条受闪记录约 3.42 秒，是己方四人里最长的，起点与下包提示同 tick。按 3D 近似，暂停前 1 秒到暂停后 1 秒，他的中心视线都被烟遮住，到第 2 秒中心方向才基本不受影响。之后六个整秒采样他都在 B 点，首尾相差约 91 个单位。可能的解释是他在等画面恢复。替代解释是他的任务就是守包点。数据里没有他的语音，也看不到他实际看见了什么。",
            "把闪和烟分开看。受闪记录是录像里的事件，烟雾遮挡是 3D 近似。两个都只说明画面受影响，不说明他知不知道队友的情况。",
        ),
    }
)

# Two or three credible choices for the first curated scenes. Each is
# (label, holds when, cost, missing information, sign that would flip it).
OPTIONS = {
    (INF, 83545, "Jame"): [
        (
            "留在 A，等香蕉道的下一条消息",
            "香蕉道还有队友，而且他现在给得出新的消息。",
            "如果他这几秒看不清，我等到的只是几秒前的旧情况。",
            "他此刻的画面清不清楚，有没有开口。",
            "几秒过去没有新消息，或者 B 方向出现新的公开提示。",
        ),
        (
            "先问一句，再决定走不走",
            "队里有人能马上回答香蕉道那边是否还看得住。",
            "多花一两秒，位置上不占便宜。",
            "对方在香蕉道还剩几个人，消息有多新。",
            "回答是看不清，或者没人回答。",
        ),
        (
            "现在就往 B 方向靠",
            "我判断香蕉道那一路已经接不上，需要人补过去。",
            "zweih 刚去大坑，我一走，A 点附近就更空。",
            "对方的重心到底在哪一侧。",
            "A 一侧出现新的接触，或者香蕉道队友报平安。",
        ),
    ],
    (INF, 142978, "Jame"): [
        (
            "默认队友都看得清，按原站位守",
            "这颗闪对几个人的影响都很短。",
            "只要有一个人其实还没恢复，他负责的方向就没人在看。",
            "每个队友各自受影响多久。",
            "有人报自己看不清，或者某个方向迟迟没有消息。",
        ),
        (
            "先报自己的状态，再问谁看得清",
            "队友能在一两秒内回答。",
            "下包后的头几秒花在沟通上。",
            "谁的画面已经恢复，谁眼前还有烟。",
            "所有人都报清楚了，就回到原站位。",
        ),
        (
            "往香蕉道方向补一步，自己去看",
            "我的画面恢复得快，而且正面需要有人接。",
            "离开包点，包点附近少一个人。",
            "对方会从哪一侧回防。",
            "包点一侧先出现接触。",
        ),
    ],
    (INF, 142978, "xiELO"): [
        (
            "原地不动，等画面恢复",
            "身边的队友看得清，能先替我盯着。",
            "这一两秒我提供不了新信息。",
            "队友是不是也受了影响。",
            "队友也报看不清。",
        ),
        (
            "先告诉队友我看不清",
            "队友正把我的位置当成这个方向有人在看。",
            "占用一句语音的时间。",
            "队友原本指望我看哪个方向。",
            "画面恢复后马上更新一句。",
        ),
        (
            "换到有掩体的位置再说",
            "附近有不用穿过开阔地就能到的掩体。",
            "看不清的时候移动，容易走进别人的枪线。",
            "对方离我多远。",
            "听到近处的脚步或枪声。",
        ),
    ],
}

for _key, _lesson in NEW.items():
    FOCUS[_key] = (_lesson[0], _lesson[3])
    LESSONS[_key] = _lesson[1:]

# Cases point to independently verifiable scenes rather than generic examples.
# Tuples: family, label, English shortcut, read, boundary, scene, team-only timeline.
BOOK = [
    (
        "进攻",
        "夹 B",
        "B split",
        "从两个不同方向接近 B，时间上有一段能相互配合。Mirage 常见的两路是 B 小道和公寓。",
        "同到 B 不一定是夹 B。先看路线是否不同，再看哪两个人真的在同一段时间到场。",
        (MIR, 50735, "npl"),
        [
            ("62.14 秒", "四人在 B 小道，npl 在公寓"),
            ("68.56–71.02 秒", "小道方向的三名队员先后进入 B"),
            ("83.77 秒", "npl 从公寓经货车进入 B"),
            ("83.98 秒", "s1zzi 从小道进入 B，第二批两人仅差 0.22 秒"),
        ],
    ),
    (
        "进攻",
        "单路快 B",
        "Fast B",
        "开局不久，大部队沿同一方向集中到 B。这里的“快”描述节奏，“单路”描述路线。",
        "如果五人进的是同一个入口，即使时间很接近，也没有第二路夹击的证据。",
        (MIR, 112772, "apEX"),
        [
            ("第 8 秒", "五人在房屋"),
            ("第 10–14 秒", "五人集中在后巷"),
            ("23.38–27.80 秒", "五人先后从公寓进入 B，首尾相差约 4.42 秒"),
        ],
    ),
    (
        "进攻",
        "夹 A",
        "A split",
        "队伍分路接近 A，在后段形成配合。Mirage 可以从中路方向与宫殿方向的进场时间识别。",
        "有人在宫殿、有人在中路，只能说明分路。两侧随后确实向 A 汇合，判断才更有把握。",
        (MIR, 119722, "ropz"),
        [
            ("10.80 秒", "ropz 在宫殿，另三名存活队友在中路上段"),
            ("44.86 秒", "mezii 经连接进入 A"),
            ("45.03 秒", "ropz 经脚手架进入 A，两人只差 0.17 秒"),
        ],
    ),
    (
        "阵型",
        "默认展开",
        "Default",
        "队员在不同区域分工，保留不止一个后续选择。等消息更新后，队伍可能集中，也可能继续分散。",
        "分散的开局可以有严密安排。单看一张截图，很难区分默认展开和预先安排的分路。",
        (MIR, 139823, "apEX"),
        [
            ("第 24 秒", "两人在下水道，其余三人分处侧巷、房屋和宫殿"),
            ("第 56 秒", "四人已回到出生区，只有 ropz 仍在宫殿"),
        ],
    ),
    (
        "阵型",
        "四加一",
        "4 + 1",
        "四个人形成主要群体，一个人单独活动。这个标签只描述人员分配，单独行动的人也可能中途改变。",
        "有一路单人并不自动构成夹击。也不能单凭距离就断定该选手在断后或埋伏。",
        (INF, 212959, "Jame"),
        [
            ("第 20 秒", "四人在香蕉道，zweih 在公寓"),
            ("第 42 秒", "zweih 回到香蕉道，Jame 在楼上"),
            ("第 48 秒", "又是四人在香蕉道，公寓里换成了 Jame"),
        ],
    ),
    (
        "阵型",
        "中路展开",
        "Mid presence",
        "多人先在中路一带活动，后续可从不同方向离开中路。判断重点是这批人最后去了哪里。",
        "到过中路不能证明已经控制了中路。仅看己方录像，尤其要留出这个不确定性。",
        (MIR, 50735, "npl"),
        [
            ("第 20 秒", "三人在中路上段，一人在宫殿，一人在下水道"),
            ("第 64 秒", "四人转到 B 小道，一人在公寓"),
        ],
    ),
    (
        "转变",
        "回收转点",
        "Regroup & rotate",
        "已经散开的队员重新聚拢，团队重心转到另一侧。比较连续几个时点，判断方向什么时候发生改变。",
        "转点说的是发生过的变化。是否从一开始就计划这样打，通常要结合沟通判断。",
        (MIR, 139823, "apEX"),
        [
            ("第 24 秒", "人员仍然分散"),
            ("第 56 秒", "四人回到出生区"),
            ("第 68 秒", "四人在宫殿小巷，一人在宫殿内"),
            ("第 80 秒", "三人已到 A"),
        ],
    ),
    (
        "转变",
        "假打转点",
        "Fake",
        "先有意让另一侧形成错误预期，再把真正的重心放到别处。这里的关键是有意制造误判。",
        "另一边出现过人或烟，只能证明发生过活动。第 17 回合是“能确认转点、无法确认假打”的对照例。",
        (MIR, 139823, "apEX"),
        [
            ("对照例", "第 56 秒回收，第 80 秒重心已到 A"),
            ("仍缺证据", "没有队内沟通，无法把这一局认定为预谋假打"),
        ],
    ),
    (
        "进攻",
        "集中执行",
        "Execute",
        "队伍围绕同一目标，在较短的时间段完成预先分配的多项动作。节奏有快有慢，也可以结合分路。",
        "多人聚集只是线索。投掷记录、进场时间与分工是否配合，决定是否有理由标为协同执行。",
        (INF, 30634, "dgt"),
        [
            ("第 30 秒", "五人在香蕉道"),
            ("第 46.95 秒", "三人到 B，另两人仍在香蕉道"),
            ("第 52.95 秒", "四人在 B，dgt 在香蕉道。此前有多条己方烟雾记录"),
        ],
    ),
    (
        "进攻",
        "慢摸后提速",
        "Contact play",
        "前段移动谨慎，接触发生后，多人节奏明显变化。复盘时要找由慢转快的时点。",
        "只看晚到或静止无法确认慢摸。需要结合移动、可听事件和队内约定。当前样本不强行贴这个标签。",
        None,
        [],
    ),
    (
        "防守",
        "分区防守",
        "Spread defense",
        "队友分处不同区域，分别提供消息。出现人员变化后，再看原来区域的职责有没有人接续。",
        "各区人数看起来相同，提供信息的人、消息新旧和接续时间都可能不同。",
        (INF, 22922, "Jame"),
        [
            ("暂停前 6 秒", "A 和公寓方向三人，B 和遗迹方向两人"),
            ("暂停时", "Jame 在 A，xiELO 在 B"),
            ("约 +2.80 秒", "zweih 进入 A，Jame 已向外移动"),
        ],
    ),
    (
        "防守",
        "重防一侧",
        "Stack",
        "防守人员明显向一侧集中，另一侧的人更少。队伍可能中途改变重心。",
        "录像有时只能证明重防，不能证明为什么重防。仅凭移动结果，不能断言这是赌点。",
        (INF, 30634, "Jame"),
        [
            ("第 22 秒", "三人在 B，一人在香蕉道"),
            ("第 32 秒", "四人在 CT 出生区"),
            ("第 42 秒", "四人在 A，另一个人在公寓"),
            ("第 52.95 秒", "下包提示晚于人员换区"),
        ],
    ),
    (
        "防守",
        "补位与换防",
        "Rotation",
        "一人离开、另一人接续，或多名队员重新分配区域。看变化的先后，判断队友站位带来的影响。",
        "赶到附近和能看见同一片画面是两件事。短暂的区域重叠也不足以确认完整交接。",
        (MIR, 77434, "apEX"),
        [
            ("暂停前 0.13 秒", "apEX 已从 CT 出生区进入丛林"),
            ("约 +0.36 秒", "ropz 进入 CT 出生区"),
            ("约 +2.73 秒", "apEX 到 A"),
            ("约 +3.61 秒", "mezii 从 B 到超市"),
        ],
    ),
    (
        "防守",
        "回防",
        "Retake",
        "目标点已被对方占用后，分散的队员重新汇合，试图夺回目标。复盘关注的是谁先到、谁还没到。",
        "提前补位和下包后回防需要分开记录。仅有下包提示，不能证明所有人都准备回防。",
        (INF, 64052, "zweih"),
        [
            ("提示出现", "Jame 在 B，zweih 在 A，另一人在 CT 出生区"),
            ("约 +3 秒", "两人在 CT 出生区，Jame 仍在 B"),
            ("约 +6 秒", "一人来到遗迹，另一人还在 CT 出生区"),
        ],
    ),
]


def guide(deck):
    result = []
    for family, label, short, meaning, limit, key, trace in BOOK:
        example = None
        if key:
            example = next(
                (
                    i
                    for i, c in enumerate(deck["cards"])
                    if (deck["games"][c["g"]]["title"], c["tick"], c["name"]) == key
                ),
                None,
            )
        result.append(
            [family, label, short, meaning, limit, example, trace if example is not None else []]
        )
    return result


def build_game(idx, match, rows, points, digest, table, effects=None, viewer=None):
    title, slug = MATCHES.get(digest, (f"本地比赛 {idx + 1}", ""))
    map_id = match.get("map") or "?"
    game = {
        "title": title,
        "map": map_id.removeprefix("de_").capitalize(),
        "rounds": len(scored_rounds(match)),
        "url": "https://www.hltv.org/" + slug if slug else "",
    }
    names = {p["id"]: p["name"] for p in match["players"]}
    cards = []
    rounds = {r["live_tick"]: r for r in scored_rounds(match)}
    candidates = {s: route_signal(table, r, names, map_id) for s, r in rounds.items()}
    for pt in points:
        rnd = rounds[pt["start"]]
        public = defaultdict(list)
        for event in match["kills"]:
            if (
                event["round"] == rnd["number"]
                and event["tick"] <= pt["tick"]
                and event["side"] == pt["side"]
                and event["enemy"]
            ):
                public[round((event["tick"] - pt["tick"]) / HZ, 2)].append(
                    names.get(event["actor_id"], "队友")
                )
        for pid in pt["own"]:
            prompt = prompt_card(pt, pid, names, rows, map_id)
            if not prompt:
                continue
            key = (title, pt["tick"], names[pid])
            prompt["ask"], note = FOCUS.get(key, (prompt["ask"], ""))
            if key in OPTIONS:
                prompt["options"] = [
                    dict(zip(("label", "when", "cost", "missing", "flip"), option))
                    for option in OPTIONS[key]
                ]
            if effects is not None:
                # Prompt side: own radar only. Review side: built separately, shown after the answer.
                chart = pov.prompt_map(effects, pt, pid, names)
                if chart:
                    prompt["map"] = chart
            published = {d: list(v) for d, v in public.items()}
            for event in prompt["events"]:
                if event[1] == "对方少一人" and published.get(event[0]):
                    event[1] = published[event[0]].pop(0) + " 参与交锋，对方少一人"
            detail = debrief(pt, pid, names, map_id, table, match, rnd)
            detail["pattern"] = candidates[pt["start"]] if pt["side"] == "T" else ""
            if effects is not None:
                detail["pov"] = pov.review_pov(effects, pt, pid, names)
            lesson = LESSONS.get(key)
            if lesson:
                detail["label"], detail["thought"], detail["interpret"], detail["ifsmoke"] = lesson
            after, summary = continuation(pt, pid, rows, map_id)
            cards.append(
                dict(
                    g=idx,
                    order=list(FOCUS).index(key) if note else 99,
                    **prompt,
                    note=note,
                    review=detail,
                    after=after,
                    summary=summary,
                    **(
                        {"viewer": pov.viewer_link(viewer, pt["tick"], names[pid])}
                        if viewer and map_id == "de_inferno"
                        else {}
                    ),
                )
            )
    return game, cards


def _after_path(card):
    return sum(step[2] for step in card["after"])


def _stayed(card):
    return bool(card["after"]) and all(step[1] == card["place"] for step in card["after"])


def _mate_places(card):
    return Counter(place.split(" → ")[-1] for _name, place in card["mates"])


def similar(mine, pro):
    """How alike two pause moments are, using only what both prompts already show."""
    same, differ = [], []

    def mark(ok, yes, no):
        (same if ok else differ).append(yes if ok else no)
        return ok

    score = 0.0
    score += 3 * mark(mine["place"] == pro["place"], "所在区域相同 · " + mine["place"], f"区域不同 · 你在{mine['place']}，他在{pro['place']}")
    score += 2 * mark(mine["pop"] == pro["pop"], f"人数相同 · {mine['pop'][0]} 对 {mine['pop'][1]}", f"人数不同 · 你 {mine['pop'][0]} 对 {mine['pop'][1]}，他 {pro['pop'][0]} 对 {pro['pop'][1]}")
    gap = abs(mine["sec"] - pro["sec"])
    score += 1 * mark(gap <= 15, "回合时间相近", f"回合时间差约 {round(gap)} 秒")
    shared = sum((_mate_places(mine) & _mate_places(pro)).values())
    if shared:
        same.append(f"有 {shared} 名队友的区域对得上")
        score += shared
    elif mine["mates"] or pro["mates"]:
        differ.append("队友分布不同")
    if (mine["hp"] <= 40) != (pro["hp"] <= 40):
        differ.append(f"血量差别大 · 你 {mine['hp']}，他 {pro['hp']}")
    else:
        score += 0.5
    return round(score, 1), same, differ


def build_compare(deck, top=3):
    """Pair each of the player's moments with the most similar professional moments.

    Same map, same side and same trigger are required. Nothing here ranks a choice as right or wrong.
    """
    mine_games = {i for i, g in enumerate(deck["games"]) if g.get("mine")}
    pros = defaultdict(list)
    for index, card in enumerate(deck["cards"]):
        if card["g"] not in mine_games:
            pros[(deck["games"][card["g"]]["map"], card["side"], card["cue"])].append(index)
    pairs = {}
    for index, card in enumerate(deck["cards"]):
        if card["g"] not in mine_games:
            continue
        ranked = []
        for other in pros[(deck["games"][card["g"]]["map"], card["side"], card["cue"])]:
            score, same, differ = similar(card, deck["cards"][other])
            if score >= 3:
                ranked.append([other, score, same, differ])
        ranked.sort(key=lambda row: -row[1])
        pairs[index] = ranked[:top]
    return pairs


def build_profile(deck, pairs):
    """Per player and trigger: what the player did next, beside the matched professional moments.

    Small samples. These are descriptions of the reviewed demos, not professional norms.
    """

    def describe(cards):
        if not cards:
            return None
        paths = sorted(_after_path(c) for c in cards if c["after"])
        blind = [c["review"]["pov"]["self"]["blind"] for c in cards if c["review"].get("pov")]
        known = [b for b in blind if b != "nodata"]
        return {
            "n": len(cards),
            "stay": sum(_stayed(c) for c in cards),
            "path": paths[len(paths) // 2] if paths else None,
            "withMate": sum(any(p.split(" → ")[-1] == c["place"] for _n, p in c["mates"]) for c in cards),
            "blind": sum(isinstance(b, dict) and "remain" in b for b in known) if known else None,
            "blindKnown": len(known),
        }

    groups = defaultdict(lambda: ([], set()))
    for index, matches in pairs.items():
        card = deck["cards"][index]
        mine, pro = groups[(card["name"], deck["games"][card["g"]]["map"], card["side"], card["cue"])]
        mine.append(card)
        pro.update(row[0] for row in matches)
    return [
        {
            "name": name, "map": map_name, "side": side, "cue": cue,
            "mine": describe(mine), "pro": describe([deck["cards"][i] for i in sorted(pro)]),
        }
        for (name, map_name, side, cue), (mine, pro) in sorted(groups.items())
    ]


def render(deck):
    data = json.dumps(
        {**deck, "guide": guide(deck)}, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    )
    return TEMPLATE.replace("__DECK_JSON__", data.replace("<", r"\u003c"))


def main():
    parser = argparse.ArgumentParser(description="RoundMind · 战术与选手视角复盘")
    parser.add_argument("demos", nargs="*", type=Path)
    parser.add_argument("-o", "--output", type=Path)
    parser.add_argument(
        "--mine",
        action="append",
        default=[],
        type=Path,
        metavar="我的.dem",
        help="玩家自己的录像。其余录像作为职业参照，报告会把每个暂停时刻配上最相似的职业局面",
    )
    parser.add_argument("--player", help="只保留我的录像里名字包含这段文字的选手")
    parser.add_argument(
        "--no-pov", action="store_true", help="跳过个人视角影响（受闪记录与烟雾遮挡估算）"
    )
    parser.add_argument(
        "--viewer",
        action="append",
        default=[],
        metavar="SHA256前缀=录像名",
        help="答后给这场 Inferno 加 3D 查看器入口，录像名对应 RoundMind-Inferno/assets/replays/<录像名>.json.gz",
    )
    args = parser.parse_args()
    use_picker = not args.demos and not args.mine
    if not use_picker and (args.output or Path("RoundMind-Team.html")).exists():
        parser.error("该文件已存在，请用 -o 指定新的文件名")
    own_files = {path.resolve() for path in args.mine}
    args.demos = [*args.demos, *args.mine]
    if use_picker:
        from tkinter import Tk, filedialog

        root = Tk()
        root.withdraw()
        args.demos = [
            Path(p)
            for p in filedialog.askopenfilenames(
                title="选择 CS2 比赛录像", filetypes=[("CS2 Demo", "*.dem")]
            )
        ]
        if not args.demos:
            return
        if args.output is None:
            filename = filedialog.asksaveasfilename(
                title="保存离线复盘",
                defaultextension=".html",
                filetypes=[("离线复盘", "*.html")],
                initialfile="RoundMind-Team.html",
            )
            if not filename:
                return
            args.output = Path(filename)
        root.destroy()
    dest = args.output or Path("RoundMind-Team.html")
    if dest.suffix.lower() != ".html":
        parser.error("请使用 .html 输出路径")
    deck = {"games": [], "cards": []}
    seen = set()
    for path in args.demos:
        print(f"正在读取 {path.name}", flush=True)
        if path.suffix.lower() != ".dem" or not path.is_file():
            parser.error(f"不是有效的 .dem 路径 {path}")
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest in seen:
            continue
        seen.add(digest)
        match = parse_demo(path)
        points = list(checkpoints(match))
        effects = None
        if not args.no_pov:
            print("  正在核对受闪记录与烟雾遮挡", flush=True)
            effects = pov.collect(path, match, points)
            if effects["reason"]:
                print("  " + effects["reason"], flush=True)
        slug = next((v.split("=", 1)[1] for v in args.viewer if digest.startswith(v.split("=", 1)[0])), None)
        game, cards = build_game(
            len(deck["games"]),
            match,
            sample(path, points),
            points,
            digest,
            context_samples(path, match, points),
            effects,
            slug,
        )
        if path.resolve() in own_files:
            game["mine"] = True
            game["title"] = "我的比赛 · " + path.stem if not game["url"] else game["title"]
            if args.player:
                cards = [c for c in cards if args.player.casefold() in c["name"].casefold()]
        deck["games"].append(game)
        deck["cards"].extend(cards)
        print(f"{game['map']} · {game['rounds']} 回合 · {len(cards)} 个选手视角")
    if not deck["cards"]:
        sys.exit("未取得可用的选手视角，请检查录像是否包含完整的 5v5 回合及玩家采样。")
    if own_files:
        deck["compare"] = build_compare(deck)
        deck["profile"] = build_profile(deck, deck["compare"])
        paired = sum(1 for rows in deck["compare"].values() if rows)
        print(f"对比 · 我的 {len(deck['compare'])} 个时刻，其中 {paired} 个找到相似的职业局面")
    if not use_picker and dest.exists():
        parser.error("该文件已存在，请用 -o 指定新的文件名")
    doc = render(deck)
    with dest.open("w" if use_picker else "x", encoding="utf-8") as f:
        f.write(doc)
    print("已保存", dest.resolve())


TEMPLATE = Path(__file__).with_name("awareness_template.html").read_text(encoding="utf-8")

if __name__ == "__main__":
    main()
