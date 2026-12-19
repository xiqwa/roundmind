"""Round-level tactic recognition from recorded place names.

Reads the same `last_place_name` stream the awareness deck uses, so every label
describes only what the recording reports: who was where, when a site was
entered, and whether entries came from different directions.

A round is described in separate phases instead of one blended verdict:

* ``opening``    - what the five players did inside the first ``OPENING_END``
                   ticks. Only ticks up to the moment the team committed are
                   counted, and waiting in the spawn area never counts as map
                   control, so spawn occupancy alone is not a "default spread".
* ``transition`` - a later move of recorded players to the other side. This
                   includes the case where only one or two players reach the
                   second site, which the first version dropped as "nothing
                   happened".
* ``execute``    - the first commit of three players onto one site, measured
                   from entry timings *and* simultaneous occupancy. A single
                   early contact never becomes an execute.
* ``contact``    - individual site touches that never formed a group.

``opening`` takes one of ``fast``, ``default``, ``stack``, ``mixed``, ``contact``,
``no_site`` or ``no_data``; ``transition.reason`` is ``second_site`` when a
recorded player reached both sites, or ``side_crossing`` when three or more
players stayed on the other half of the A <-> B axis.

Every threshold is applied to recorded ticks only. Nothing here infers voice
comms, intent, knowledge or blame: notes and reviews describe the recording and
say what to look at next.

``analyze`` keeps the version-1 keys (``map``, ``rounds``, ``players``,
``summary`` and the per-round ``execute``/``entries``/``notes``/``split_gap``/
``transition``/``entry_seconds``/``opening_zones``) and adds the version-2
fields: ``opening_label``, ``opening_zones_cn``, ``review``, ``phases``,
``player_evidence`` and the module-level ``TACTICS_VERSION``.
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict

from . import tactic_patterns
from . import economy as economy_module

TACTICS_VERSION = 4

HZ = 64
STEP = HZ // 2                       # sampling resolution: 0.5 s
SITES = {"A": "BombsiteA", "B": "BombsiteB"}
SITE_OF_PLACE = {zone: site for site, zone in SITES.items()}
OPENING_END = 25 * HZ                # opening window
EXECUTE_SPAN = 10 * HZ               # >=3 entries inside this span = commit
ROTATE_GAP = 10 * HZ                 # a second-site arrival this much later is a rotation
CROSS_SPAN = 30 * HZ                 # a side crossing has to happen inside this span
CROSS_LOW, CROSS_HIGH = 0.30, 0.70   # deep halves of the A <-> B axis
LATE_DELAY = 4.0                     # seconds after the first entry (descriptive only)
MAX_EVIDENCE = 14
SPAWN_ZONES = {"TSpawn", "CTSpawn"}
UTILITY_CN = {"smokegrenade": "烟雾弹", "flashbang": "闪光弹", "fire": "燃烧弹",
              "hegrenade": "高爆手雷", "decoy": "诱饵弹"}


def _parse(path, wanted):
    """Dense per-tick sample of every live player, limited to the wanted ticks."""
    from demoparser2 import DemoParser

    columns = ["team_num", "is_alive", "X", "Y", "health", "last_place_name", "game_time"]
    data = DemoParser(str(path)).parse_ticks(columns, ticks=sorted(wanted))
    rows = defaultdict(dict)
    for tick, pid, team, alive, x, y, hp, place, clock in data[
        ["tick", "steamid", *columns]
    ].itertuples(index=False, name=None):
        if not alive or not hp or not math.isfinite(hp) or hp <= 0 or team not in (2, 3):
            continue
        if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in (x, y, clock)):
            continue
        rows[int(tick)][str(pid)] = ("T" if team == 2 else "CT", float(x), float(y),
                                     int(hp), place if isinstance(place, str) else "?")
    return rows


def _lane(place, site, map_id):
    """Coarse approach lane: which side of the map a player came from."""
    if not place:
        return "?"
    table = {
        "de_inferno": {
            "A": {"Apartments": "公寓", "Balcony": "阳台", "Pit": "大坑",
                  "Arch": "拱门", "Middle": "中路", "TopofMid": "中路上段", "SecondMid": "侧道"},
            "B": {"Banana": "香蕉道", "Ruins": "遗迹", "Library": "书房",
                  "Underpass": "下水道", "Middle": "中路"},
        },
        "de_mirage": {
            "A": {"PalaceInterior": "宫殿", "PalaceAlley": "宫殿小巷", "Scaffolding": "脚手架",
                  "TRamp": "T 坡", "Connector": "连接", "Stairs": "楼梯", "Jungle": "丛林"},
            "B": {"Apartments": "公寓", "Truck": "货车", "Catwalk": "B 小道"},
        },
        "de_dust2": {
            "A": {"LongDoors": "A 门", "LongCorridor": "长道", "Short": "小道", "Catwalk": "A 小"},
            "B": {"TunnelEntrance": "B 通道", "UpperTunnels": "上层通道", "BWindow": "B 窗"},
        },
    }.get(map_id, {})
    return table.get(site, {}).get(place, place)


def _side_at(frame, side):
    return {pid: st for pid, st in (frame or {}).items() if st[0] == side}


def _tick_int(value):
    """Tick values arrive from JSON; keep only finite numbers."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return int(value) if math.isfinite(value) else None


def _usable(place):
    return isinstance(place, str) and place not in ("", "?")


def _is_spawn(place):
    return not _usable(place) or place in SPAWN_ZONES or "Spawn" in place


def _is_site(place):
    return place in SITE_OF_PLACE


def _arrivals(team_frames, order, zone):
    """First tick each T player stands on the site."""
    first = {}
    for tick in order:
        for pid, st in team_frames[tick].items():
            if pid not in first and st[4] == zone:
                first[pid] = tick
    return first


def _first_full_site(team_frames, order, zone, need=3):
    """First tick with `need` T players inside the site at the same time."""
    for tick in order:
        inside = sorted(pid for pid, st in team_frames[tick].items() if st[4] == zone)
        if len(inside) >= need:
            return tick, inside
    return None, []


def _clump(arrivals, span):
    """Largest group of arrivals inside `span` ticks."""
    if not arrivals:
        return []
    ordered = sorted(arrivals.items(), key=lambda kv: (kv[1], kv[0]))
    best = []
    for _pid, tick in ordered:
        group = [(p, t) for p, t in ordered if tick <= t <= tick + span]
        if len(group) > len(best):
            best = group
    return best


def _site_anchors(rows):
    """Average recorded T position per bombsite, used to split the map in halves.

    Only the attacking side is sampled, so opposing positions can never move a
    T-side boundary. Both sites are required; otherwise the geometric fallback
    is reported as unavailable instead of guessing.
    """
    total = {site: [0.0, 0.0, 0] for site in SITES}
    for frame in rows.values():
        for st in frame.values():
            if st[0] != "T":
                continue
            site = SITE_OF_PLACE.get(st[4])
            if site:
                total[site][0] += st[1]
                total[site][1] += st[2]
                total[site][2] += 1
    if any(count < 4 for _x, _y, count in total.values()):
        return None
    anchors = {site: (x / count, y / count) for site, (x, y, count) in total.items()}
    if math.dist(anchors["A"], anchors["B"]) < 500:
        return None
    return anchors


def _axis(x, y, anchors):
    """Projection on the A -> B axis: 0 at A, 1 at B."""
    ax, ay = anchors["A"]
    bx, by = anchors["B"]
    dx, dy = bx - ax, by - ay
    length = dx * dx + dy * dy
    if not length:
        return 0.5
    return ((x - ax) * dx + (y - ay) * dy) / length


def _lane_before(team_frames, order, pid, zone, tick):
    """Last non-site place this player stood in shortly before arriving."""
    start = tick - 6 * HZ
    for moment in reversed([t for t in order if start <= t <= tick]):
        st = team_frames[moment].get(pid)
        if st and _usable(st[4]) and st[4] != zone:
            return st[4]
    return None


def _effects_for(effects_for_round, match, number):
    """Utility events for one round, or None when the source is unavailable."""
    if effects_for_round is None:
        utility = match.get("utility")
        if utility is None:
            return None
        return [e for e in utility if isinstance(e, dict) and e.get("round") == number]
    if callable(effects_for_round):
        return list(effects_for_round(number) or ())
    if isinstance(effects_for_round, dict):
        return list(effects_for_round.get(number) or effects_for_round.get(str(number)) or ())
    return [e for e in effects_for_round
            if isinstance(e, dict) and e.get("round") in (number, str(number))]


def _t_utility(effects, start, end):
    """Recorded T-side utility events inside the window, ordered by tick."""
    if not effects:
        return []
    out = []
    for event in effects:
        if not isinstance(event, dict) or event.get("side") != "T":
            continue
        tick = _tick_int(event.get("tick"))
        if tick is None or not start <= tick < end:
            continue
        out.append(event)
    out.sort(key=lambda e: (_tick_int(e.get("tick")) or 0, str(e.get("type"))))
    return out


def _place_at(team_frames, order, pid, tick):
    """Recorded place of one player near a tick (utility evidence only)."""
    best, best_place = None, None
    for moment in order:
        if abs(moment - tick) > HZ:
            if moment > tick + HZ:
                break
            continue
        st = team_frames.get(moment, {}).get(pid)
        if not st or not _usable(st[4]):
            continue
        if best is None or abs(moment - tick) < abs(best - tick):
            best, best_place = moment, st[4]
    return best_place


def _side_crossing(team_frames, order, anchors, live):
    """A group recorded on one deep half of the A <-> B axis, then on the other.

    Only a sustained change after the opening window counts: walking out of the
    opening spread towards a side is the approach the ``opening`` phase already
    describes, not a rotation. Three players have to move and they have to stay
    on the new half, otherwise a short visit around mid is enough to look like a
    crossing.
    """
    if not anchors:
        return None
    seen = defaultdict(lambda: {"A": [None, None], "B": [None, None]})
    for tick in order:
        for pid, st in team_frames[tick].items():
            if _is_spawn(st[4]) or _is_site(st[4]):
                continue
            score = _axis(st[1], st[2], anchors)
            side = "A" if score <= CROSS_LOW else "B" if score >= CROSS_HIGH else None
            if not side:
                continue
            bounds = seen[pid][side]
            if bounds[0] is None:
                bounds[0] = tick
            bounds[1] = tick
    moves = defaultdict(list)
    for pid, halves in seen.items():
        first_a, last_a = halves["A"]
        first_b, last_b = halves["B"]
        if first_a is None or first_b is None:
            continue
        span = first_b - first_a
        if abs(span) < 10 * HZ or abs(span) > CROSS_SPAN:
            continue
        source, target = ("A", "B") if span > 0 else ("B", "A")
        crossing = first_b if span > 0 else first_a
        first_target, last_target = halves[target]
        if crossing <= live + OPENING_END or last_target - first_target < 5 * HZ:
            continue
        moves[(source, target)].append((pid, crossing))
    if not moves:
        return None
    (source, target), movers = max(moves.items(),
                                   key=lambda kv: (len(kv[1]), sorted(p for p, _t in kv[1])))
    if len(movers) < 3:
        return None
    movers.sort(key=lambda item: (item[1], item[0]))
    return {"from": source, "to": target, "tick": min(t for _p, t in movers),
            "players": [p for p, _t in movers], "shared": len(movers)}


def _round_facts(ticks, live, end, map_id, effects, anchors, plant):
    """Features for one round, computed from T-side movement only."""
    order = sorted(ticks)
    team = {tick: _side_at(ticks[tick], "T") for tick in order}
    out = {"lanes": {}, "entries": [], "first_contact": None, "execute": None, "opening": None,
           "transition": None, "notes": [], "contacts": [],
           "opening_zones": [], "opening_zones_cn": [], "opening_label": "",
           "review": "", "phases": [], "player_evidence": [],
           "split_gap": None, "entry_seconds": None}

    window = [tick for tick in order if live <= tick <= live + OPENING_END]
    present = sorted({pid for tick in order for pid in team[tick]})
    if not order or not present or not window:
        out["opening"] = "no_data"
        out["opening_label"] = "无位置记录"
        out["notes"].append("这一回合没有可用的位置记录")
        out["review"] = "这一回合没有位置记录，建议重新导入同一份 Demo 后再看。"
        return out
    named = [st[4] for tick in window for st in team[tick].values() if _usable(st[4])]
    if not named:
        out["opening"] = "no_data"
        out["opening_label"] = "位置名称缺失"
        out["notes"].append("这一回合的位置名称全部缺失，无法判断开局形态")
        out["review"] = "这一回合缺少位置名称，建议确认录像完整后再看。"
        out["phases"] = [{"kind": "opening", "tick": live, "title": "位置名称缺失",
                          "evidence": "窗口内的位置名称全部缺失", "players": present}]
        return out

    arrivals = {site: _arrivals(team, order, zone) for site, zone in SITES.items()}
    full_site = {site: _first_full_site(team, order, zone) for site, zone in SITES.items()}

    # --- execute: entry cluster or three players on the site at once ----------
    # The commit tick is the first moment three players are grouped on a site:
    # either three entries inside EXECUTE_SPAN or three players inside the site
    # at the same time. The execute tick reported to callers stays the first
    # entry of that group, so delays are never negative.
    commits = {}
    sources = {}
    for site in SITES:
        group = _clump(arrivals[site], EXECUTE_SPAN)
        cluster_start = min((tick for _pid, tick in group), default=None) if len(group) >= 3 else None
        full_tick = full_site[site][0]
        candidates = [tick for tick in (cluster_start, full_tick) if tick is not None]
        if candidates:
            commits[site] = min(candidates)
            sources[site] = ("entry_cluster" if cluster_start is not None
                             and commits[site] == cluster_start else "simultaneous")
    execute_site = min(commits, key=lambda s: (commits[s], s)) if commits else None
    execute_tick = None
    if execute_site:
        zone = SITES[execute_site]
        group = _clump(arrivals[execute_site], EXECUTE_SPAN)
        members = {pid for pid, _tick in group} if len(group) >= 3 else set()
        full_tick, inside = full_site[execute_site]
        if full_tick is not None and full_tick <= commits[execute_site] + EXECUTE_SPAN:
            members.update(inside)
        members = {pid for pid in members if pid in arrivals[execute_site]}
        execute_tick = min((arrivals[execute_site][pid] for pid in members), default=None)
        entries = []
        lanes = {}
        for pid in sorted(members, key=lambda p: (arrivals[execute_site][p], p)):
            tick = arrivals[execute_site][pid]
            place = _lane_before(team, order, pid, zone, tick)
            lane = _lane(place, execute_site, map_id) if place else "?"
            lanes.setdefault(lane, []).append(pid)
            entries.append({"pid": pid, "tick": tick, "lane": lane,
                            "delay": round((tick - execute_tick) / HZ, 1)})
        if len(entries) >= 3:
            out["execute"] = {"site": execute_site, "tick": execute_tick,
                              "commit_tick": commits[execute_site],
                              "players": [e["pid"] for e in entries], "count": len(entries),
                              "lanes": lanes, "entries": entries,
                              "source": sources.get(execute_site, "entry_cluster")}
            out["lanes"] = lanes
            out["entries"] = entries
            out["first_contact"] = execute_tick
            out["entry_seconds"] = round((execute_tick - live) / HZ, 1)
            lanes_named = [lane for lane in lanes if lane not in ("?", None)]
            if len(lanes_named) >= 2:
                stamps = [min(arrivals[execute_site][pid] for pid in lanes[lane])
                          for lane in lanes_named]
                gap = round((max(stamps) - min(stamps)) / HZ, 1)
                out["split_gap"] = gap
                if gap <= 4:
                    out["notes"].append(f"两路进点相差 {gap:.1f} 秒（{'、'.join(lanes_named)}）")
                else:
                    out["notes"].append(f"两路进点相差 {gap:.1f} 秒（{'、'.join(lanes_named)}），"
                                        "进场时间不在同一批")

    # --- individual site touches ---------------------------------------------
    for site in SITES:
        if not arrivals[site] or site == execute_site:
            continue
        first = min(arrivals[site].values())
        if out["first_contact"] is None or first < out["first_contact"]:
            out["first_contact"] = first
        out["contacts"].append({"site": site, "tick": first, "count": len(arrivals[site]),
                                "players": sorted(arrivals[site], key=lambda p: (arrivals[site][p], p))})

    # --- transition: recorded players moving to the other side ----------------
    # Two independent triggers. The stronger one is a player recorded on both
    # sites: that is a rotation even when fewer than three players reached the
    # second site. The weaker one is a sustained deep move across the A <-> B
    # axis for three or more players, used when no site pair can prove the same
    # people moved.
    site_first = {site: min(arrivals[site].values()) for site in SITES if arrivals[site]}
    if len(site_first) == 2:
        first_site = min(site_first, key=lambda s: (site_first[s], s))
        second_site = "B" if first_site == "A" else "A"
        if site_first[second_site] - site_first[first_site] >= ROTATE_GAP:
            shared = set(arrivals[first_site]) & set(arrivals[second_site])
            if shared:
                tick = min(arrivals[second_site][pid] for pid in shared)
                movers = sorted(shared, key=lambda p: (arrivals[second_site][p], p))
                out["transition"] = {"from": first_site, "to": second_site, "tick": tick,
                                     "players": movers, "shared": len(movers),
                                     "reason": "second_site"}
    if out["transition"] is None:
        crossing = _side_crossing(team, order, anchors, live)
        # A crossing that happens together with the commit is the approach of a
        # split attack, not a change of plan, so it is left out.
        if crossing and (not out["execute"]
                         or abs(crossing["tick"] - out["execute"]["tick"]) > ROTATE_GAP):
            crossing["reason"] = "side_crossing"
            out["transition"] = crossing
    if out["transition"]:
        tr = out["transition"]
        seconds = round((tr["tick"] - live) / HZ, 1)
        if tr["reason"] == "second_site":
            # The rotation already names the players and the tick; the same
            # arrival should not also be listed as a loose site contact.
            out["contacts"] = [c for c in out["contacts"] if c["site"] != tr["to"]]
            out["notes"].append(f"第 {seconds:.0f} 秒 {len(tr['players'])} 人出现在 {tr['to']} 点，"
                                f"其中 {tr['shared']} 人在 {tr['from']} 点也有进入记录")
        else:
            out["notes"].append(f"第 {seconds:.0f} 秒前后 {len(tr['players'])} 人从 {tr['from']} 侧"
                                f"移动到 {tr['to']} 侧，没有进入 {tr['to']} 点")

    # --- opening: only ticks before the commit decide the shape ---------------
    commit_in_window = execute_tick is not None and execute_tick <= live + OPENING_END
    pre_end = min(execute_tick, live + OPENING_END) if execute_tick is not None else live + OPENING_END
    pre = [tick for tick in order if live <= tick < pre_end] or window
    held = Counter()
    for tick in pre:
        for place in {st[4] for st in team[tick].values()
                      if _usable(st[4]) and not _is_spawn(st[4]) and not _is_site(st[4])}:
            held[place] += 1
    covered = sorted((place for place, count in held.items() if count >= 2),
                     key=lambda p: (-held[p], p))
    space_evidence = max(held.values(), default=0) >= 4
    window_utility = _t_utility(effects, live, pre_end)
    utility_known = effects is not None
    window_throws = [event for event in window_utility if event.get("action") == "throw"]
    utility_evidence = bool(window_throws or window_utility)
    utility_count = len(window_throws) if window_throws else len(window_utility)

    site_window = {site: min(arrivals[site].values()) for site in SITES
                   if arrivals[site] and min(arrivals[site].values()) <= live + OPENING_END}
    entrants = (sum(1 for tick in arrivals.get(execute_site, {}).values()
                    if tick <= live + OPENING_END) if commit_in_window and execute_site else 0)
    spawned = sorted({pid for tick in window for pid in team[tick]})
    outside = set()
    for pid in spawned:
        for tick in window:
            state = team[tick].get(pid)
            if state and not _is_spawn(state[4]):
                outside.add(pid)
                break
    if commit_in_window and len(covered) <= 2:
        out["opening"] = "fast"
    elif len(covered) >= 3 and (space_evidence or utility_evidence):
        out["opening"] = "default"
    elif commit_in_window:
        out["opening"] = "default"
    elif site_window and len(covered) <= 2:
        out["opening"] = "contact"
    elif covered:
        out["opening"] = "stack" if len(covered) <= 2 else "mixed"
    elif outside:
        out["opening"] = "mixed"
    else:
        out["opening"] = "no_site"

    # Zones actually occupied during the opening window, spawn areas excluded.
    display = Counter()
    for tick in window:
        for place in {st[4] for st in team[tick].values()
                      if _usable(st[4]) and not _is_spawn(st[4])}:
            display[place] += 1
    zones = [place for place, count in sorted(display.items(), key=lambda kv: (-kv[1], kv[0]))
             if count >= 2][:5]
    if not zones:
        zones = [place for place, _count in sorted(display.items(), key=lambda kv: (-kv[1], kv[0]))[:3]]
    out["opening_zones"] = zones
    out["opening_zones_cn"] = [ZONE_CN.get(place, place) for place in zones]

    # --- readable label, evidence phases and per-player evidence -------------
    zones_cn = [ZONE_CN.get(place, place) for place in covered[:4]]
    if out["opening"] == "fast" and execute_site:
        label = f"快攻 · {out['entry_seconds']:.0f}s 进 {execute_site}"
        opening_evidence = (f"第 {out['entry_seconds']:.0f} 秒 {entrants} 人进入 {execute_site} 点，"
                            f"此前占据 {'、'.join(zones_cn) or '出生区'}")
    elif out["opening"] == "default":
        extra = f"，记录到 {utility_count} 次道具" if utility_evidence else ""
        label = f"默认展开 · {len(covered)} 区"
        opening_evidence = (f"第 {(pre_end - live) / HZ:.0f} 秒前有 {len(covered)} 个区域的站位记录"
                            f"（{'、'.join(zones_cn)}）{extra}")
    elif out["opening"] == "contact":
        where = "、".join(f"{site} 点" for site in sorted(site_window))
        label = f"零星接触 · {where}"
        opening_evidence = f"开局窗口内只有少量人员进入 {where}，没有成规模的进点记录"
    elif out["opening"] == "stack":
        label = f"堆点 · {len(covered)} 区"
        opening_evidence = f"开局窗口内只记录到 {'、'.join(zones_cn) or '一条路线'}"
    elif out["opening"] == "no_site":
        label = "未进点 · 仅出生区"
        opening_evidence = "前 25 秒没有离开出生区的记录"
    else:
        label = "混合" + (f" · {len(covered)} 区" if covered else "")
        opening_evidence = f"开局窗口内记录到 {'、'.join(zones_cn) or '少量位置变化'}，没有稳定的区域控制"
    if utility_known and not utility_evidence and out["opening"] == "default":
        opening_evidence += "；窗口内没有 T 方道具投掷记录"
    out["opening_label"] = label

    phases = [{"kind": "opening", "tick": live, "title": label, "evidence": opening_evidence,
               "players": spawned}]
    for contact in sorted(out["contacts"], key=lambda c: (c["tick"], c["site"])):
        seconds = round((contact["tick"] - live) / HZ, 1)
        many = contact["count"] >= 3
        phases.append({"kind": "contact",
                       "tick": contact["tick"],
                       "title": (f"先后进入 {contact['site']} 点" if many
                                 else f"{'单独接触' if contact['count'] == 1 else '零星接触'} {contact['site']} 点"),
                       "evidence": (f"第 {seconds:.1f} 秒起 {contact['count']} 人进入 {contact['site']} 点，"
                                    + ("进入时间分散，没有 3 人在 10 秒内成组" if many
                                       else "没有达到 3 人成组")),
                       "players": contact["players"]})
    if out["transition"]:
        tr = out["transition"]
        seconds = round((tr["tick"] - live) / HZ, 1)
        if tr["reason"] == "second_site":
            note = f"第 {seconds:.1f} 秒 {len(tr['players'])} 人出现在 {tr['to']} 点"
        else:
            note = (f"第 {seconds:.1f} 秒前后 {len(tr['players'])} 人从 {tr['from']} 侧移动到 "
                    f"{tr['to']} 侧，{tr['to']} 点本身没有进入记录")
        phases.append({"kind": "transition", "tick": tr["tick"],
                       "title": f"转 {tr['to']} {'点' if tr['reason'] == 'second_site' else '侧'}",
                       "evidence": note, "players": sorted(set(tr["players"]))})
    if out["execute"]:
        ex = out["execute"]
        seconds = round((ex["tick"] - live) / HZ, 1)
        commit_seconds = round((ex["commit_tick"] - live) / HZ, 1)
        group_span = round((max(entry["tick"] for entry in ex["entries"]) - ex["tick"]) / HZ, 1)
        lanes_named = [lane for lane in ex["lanes"] if lane not in ("?", None)]
        if ex.get("source") == "simultaneous":
            grouping = f"第 {commit_seconds:.1f} 秒有 3 人同时在点"
        else:
            grouping = f"{group_span:.1f} 秒内成组"
        phases.append({"kind": "execute", "tick": ex["tick"],
                       "title": f"执行 {ex['site']} 点",
                       "evidence": (f"第 {seconds:.1f} 秒起 {ex['count']} 人进入 {ex['site']} 点，"
                                    f"{grouping}，路线 {'、'.join(lanes_named) or '未记录'}"),
                       "players": list(ex["players"])})
    order_key = {"opening": 0, "contact": 1, "transition": 2, "execute": 3}
    phases.sort(key=lambda p: (p["tick"], order_key.get(p["kind"], 9)))
    out["phases"] = phases

    evidence = []
    if out["execute"]:
        ex = out["execute"]
        first = ex["entries"][0]
        place = _lane_before(team, order, first["pid"], SITES[ex["site"]], first["tick"])
        evidence.append({"pid": first["pid"], "tick": first["tick"], "title": "首个进点",
                         "evidence": (f"第 {(first['tick'] - live) / HZ:.1f} 秒从 "
                                      f"{_lane(place, ex['site'], map_id) if place else '未记录区域'} "
                                      f"进入 {ex['site']} 点")})
        for entry in ex["entries"]:
            if entry["delay"] >= LATE_DELAY:
                evidence.append({"pid": entry["pid"], "tick": entry["tick"], "title": "后到进点",
                                 "evidence": (f"第 {(entry['tick'] - live) / HZ:.1f} 秒进入 {ex['site']} 点，"
                                              f"比首个进点晚 {entry['delay']:.1f} 秒")})
    for contact in out["contacts"]:
        pid = contact["players"][0]
        if contact["count"] == 1:
            evidence.append({"pid": pid, "tick": contact["tick"], "title": "单独接触",
                             "evidence": (f"第 {(contact['tick'] - live) / HZ:.1f} 秒进入 {contact['site']} 点，"
                                          "本回合该点只有 1 人进入记录")})
        else:
            evidence.append({"pid": pid, "tick": contact["tick"], "title": "接触进点",
                             "evidence": (f"第 {(contact['tick'] - live) / HZ:.1f} 秒进入 {contact['site']} 点，"
                                          f"本回合该点共 {contact['count']} 人进入")})
    if out["transition"]:
        tr = out["transition"]
        for pid in tr["players"][:3]:
            if tr["reason"] == "second_site":
                where = f"第 {(tr['tick'] - live) / HZ:.1f} 秒出现在 {tr['to']} 点，本次进点前在 {tr['from']} 点有记录"
            else:
                where = (f"第 {(tr['tick'] - live) / HZ:.1f} 秒出现在 {tr['to']} 侧，"
                         f"之前记录在 {tr['from']} 侧")
            evidence.append({"pid": pid, "tick": tr["tick"], "title": "转点移动",
                             "evidence": where})
    throws = window_throws or [event for event in window_utility
                               if event.get("action") in ("detonate", "start")]
    for event in throws[:4]:
        tick = _tick_int(event.get("tick"))
        pid = event.get("actor_id")
        if tick is None or not pid:
            continue
        place = _place_at(team, order, pid, tick)
        where = f"在 {ZONE_CN.get(place, place)} " if place else ""
        verb = "投掷" if event.get("action") == "throw" else "使用"
        evidence.append({"pid": pid, "tick": tick, "title": "使用道具",
                         "evidence": f"第 {(tick - live) / HZ:.1f} 秒{where}{verb} "
                                     f"{UTILITY_CN.get(event.get('type'), event.get('type') or '道具')}"})
    evidence.sort(key=lambda item: (item["tick"], str(item["pid"])))
    out["player_evidence"] = evidence[:MAX_EVIDENCE]

    # --- notes and the single review sentence --------------------------------
    if out["contacts"]:
        for contact in out["contacts"]:
            seconds = round((contact["tick"] - live) / HZ, 1)
            out["notes"].append(f"{contact['site']} 点共 {contact['count']} 人先后进入，"
                                f"第一次在第 {seconds:.0f} 秒")
    if out["execute"]:
        out["notes"].append(f"第 {out['entry_seconds']:.0f} 秒 {out['execute']['count']} 人进入 "
                            f"{out['execute']['site']} 点")
    if not out["execute"] and not out["contacts"]:
        out["notes"].append("整回合没有进入包点的记录")
    planted = None
    if plant and live <= plant["tick"] <= end:
        planted = plant
        seconds = round((plant["tick"] - live) / HZ, 1)
        where = f"在 {plant['site']} 点" if plant.get("site") else "位置未记录"
        out["notes"].append(f"第 {seconds:.0f} 秒{where}安放 C4")
        out["plant"] = {"tick": plant["tick"], "site": plant.get("site")}

    if out["opening"] == "no_site":
        out["notes"].append("前 25 秒全队仍在出生区")
    if out["transition"]:
        tr = out["transition"]
        if tr["reason"] == "second_site":
            review = (f"可以对照录像看第 {round((tr['tick'] - live) / HZ):.0f} 秒前后的人员位置，"
                      f"确认换侧之后队伍在 {tr['to']} 点停留了多久。")
        else:
            review = (f"可以对照录像看第 {round((tr['tick'] - live) / HZ):.0f} 秒前后的人员位置，"
                      f"确认转向之后有没有继续靠近 {tr['to']} 点。")
    elif out["execute"] and planted and planted.get("site") == out["execute"]["site"]:
        review = (f"可以对照录像看第 {out['entry_seconds']:.0f} 秒的进点顺序，"
                  f"以及第 {round((planted['tick'] - live) / HZ):.0f} 秒的 C4 安放是否接得上。")
    elif out["execute"]:
        review = (f"可以对照录像看第 {out['entry_seconds']:.0f} 秒 {out['execute']['site']} 点的进点顺序，"
                  f"确认 {out['execute']['count']} 人的进场路线。")
    elif planted:
        where = f"{planted['site']} 点" if planted.get("site") else "记录位置"
        review = (f"可以对照录像看第 {round((planted['tick'] - live) / HZ):.0f} 秒 C4 安放前后的站位，"
                  f"核对 {where} 的进点人数与安放时间。")
    elif out["contacts"]:
        contact = min(out["contacts"], key=lambda c: c["tick"])
        review = (f"可以对照录像看第 {round((contact['tick'] - live) / HZ):.0f} 秒 {contact['site']} 点"
                  "第一次出现人之后，队伍有没有继续进入。")
    else:
        review = (f"可以对照录像看第 {round((window[-1] - live) / HZ) if window else 25} 秒前各区域的人员分布，"
                  "确认这一回合的位置记录是否完整。")
    out["review"] = review
    return out


ZONE_CN = {
    "BombsiteA": "A 点", "BombsiteB": "B 点", "Middle": "中路", "TopofMid": "中路上段",
    "LowerMid": "中路下段", "SecondMid": "侧道", "Banana": "香蕉道", "Arch": "拱门",
    "Apartments": "公寓", "Balcony": "阳台", "Pit": "大坑", "Ruins": "遗迹", "Library": "书房",
    "Underpass": "下水道", "BackAlley": "后巷", "Jungle": "丛林", "Stairs": "楼梯",
    "Connector": "连接", "Truck": "货车", "Catwalk": "B 小道", "PalaceInterior": "宫殿",
    "PalaceAlley": "宫殿小巷", "Scaffolding": "脚手架", "TRamp": "T 坡", "TSpawn": "T 出生区",
    "CTSpawn": "CT 出生区", "LongDoors": "A 门", "LongCorridor": "长道", "Short": "小道",
    "TunnelEntrance": "B 通道", "UpperTunnels": "上层通道", "BWindow": "B 窗",
    "SideAlley": "侧巷", "House": "小屋", "Shop": "商店", "SnipersNest": "狙击位",
    "Ladder": "梯子", "Bridge": "桥", "Upstairs": "楼上", "Deck": "平台", "Kitchen": "厨房",
    "Quad": "四箱区", "Graveyard": "墓地", "DeckStairs": "平台上沿", "RuinsRoof": "遗迹屋顶",
}
OPENING_CN = {"fast": "快攻", "default": "默认展开", "stack": "单路堆点",
              "mixed": "混合", "no_site": "未进点", "contact": "零星接触",
              "no_data": "无录像数据"}


def _opening_label(f):
    """The tactic-book entry that describes the opening, when one fired."""
    opening_terms = ("默认展开", "中路展开", "四加一", "单路快 B")
    for pattern in f.get("patterns") or ():
        if pattern.get("label") in opening_terms:
            return pattern["label"]
    return f.get("primary") or "未判定"


def _label(f):
    """One readable line for the round list, built from tactic-book entries."""
    patterns = f.get("patterns") or []
    if not patterns:
        return "未判定 · 本回合没有可用的区域记录"
    lead = f.get("primary") or patterns[0]["label"]
    others = [pattern["label"] for pattern in patterns if pattern["label"] != lead][:2]
    parts = [" ｜ ".join([lead, *others])]
    execute = f.get("execute")
    if execute:
        lanes = [lane for lane in execute.get("lanes", {}) if lane not in ("?", None)]
        route = f"（{'＋'.join(lanes)}）" if lanes else ""
        parts.append(f"{execute['count']} 人进 {execute['site']} 点{route}")
        if f.get("entry_seconds") is not None:
            parts.append(f"{f['entry_seconds']:.0f}s")
    elif f.get("contacts"):
        parts.append("、".join(f"{c['count']} 人进 {c['site']} 点" for c in f["contacts"]))
    if f.get("split_gap") is not None:
        parts.append(f"两路相差 {f['split_gap']:.1f}s")
    return " · ".join(parts)


def _plants_by_round(match, anchors):
    """Recorded C4 plants per round, with the site derived from the plant position."""
    out = {}
    for event in match.get("c4") or ():
        if not isinstance(event, dict) or event.get("action") != "bomb_planted":
            continue
        number = event.get("round")
        if number in out:
            continue
        tick = _tick_int(event.get("tick"))
        if tick is None:
            continue
        site = None
        position = event.get("position")
        if anchors and isinstance(position, (list, tuple)) and len(position) >= 2 \
                and all(isinstance(v, (int, float)) and math.isfinite(v) for v in position[:2]):
            da = math.dist(position[:2], anchors["A"])
            db = math.dist(position[:2], anchors["B"])
            if min(da, db) <= max(da, db) * 0.75:
                site = "A" if da < db else "B"
        out[number] = {"tick": tick, "site": site}
    return out


def analyze(path, match, effects_for_round=None):
    """Return per-round tactics plus a match summary.

    ``effects_for_round`` accepts a callable(number), a ``{round: events}``
    mapping or a flat event list. When omitted the utility events already stored
    on ``match['utility']`` are used, so the public call is unchanged.
    """
    path = str(path)
    match = match if isinstance(match, dict) else {}
    source_rounds = [rnd for rnd in match.get("rounds") or () if isinstance(rnd, dict)]
    wanted = set()
    windows = []
    unrecorded = 0
    for rnd in source_rounds:
        live, end = _tick_int(rnd.get("live_tick")), _tick_int(rnd.get("end_tick"))
        if live is None or end is None or end <= live:
            unrecorded += 1
            continue
        wanted.update(range(live, end + 1, STEP))
        windows.append((rnd, live, end))
    rows = _parse(path, wanted) if wanted else {}
    anchors = _site_anchors(rows)
    plants = _plants_by_round(match, anchors)

    rounds = []
    for rnd, live, end in windows:
        ticks = {tick: rows[tick] for tick in range(live, end + 1, STEP) if rows.get(tick)}
        effects = _effects_for(effects_for_round, match, rnd.get("number"))
        facts = _round_facts(ticks, live, end, match.get("map"), effects, anchors,
                             plants.get(rnd.get("number")))
        facts.update(number=rnd.get("number"), live_tick=live, end_tick=end,
                     winner_side=rnd.get("winner_side"))
        # Name the round with the shipped tactic book instead of ad-hoc labels.
        order = sorted(ticks)
        plant = plants.get(rnd.get("number"))
        facts["patterns"] = tactic_patterns.patterns_for(
            facts, ticks, order, live, live + OPENING_END, anchors, plant)
        lead = tactic_patterns.primary(facts["patterns"])
        facts["primary"] = lead["label"] if lead else None
        facts["opening_label"] = _opening_label(facts)
        # Economy decides how the tactic should be read: the same "默认展开" is a
        # choice on a full buy and close to the only option on an eco.
        facts["economy"] = economy_module.round_economy(match, rnd)
        if facts["economy"].get("note"):
            facts["notes"].append(facts["economy"]["note"])
        # Observations the tactic book has no entry for (CT pushing out, a fast
        # single-lane hit on a site other than B). Kept separate from `patterns`
        # so the catalogue stays exactly what the project shipped.
        try:
            facts["signals"] = tactic_patterns.signals_for(
                facts, ticks, order, live, live + OPENING_END, anchors, plant)
        except AttributeError:
            facts["signals"] = []
        facts["label"] = _label(facts)
        rounds.append(facts)

    # Per-player execution profile: who opens, who trails, which lanes they take.
    names = {p.get("id"): p.get("name") for p in (match.get("players") or ()) if isinstance(p, dict)}
    profiles = defaultdict(lambda: {"entries": 0, "first": 0, "late": 0, "delays": [],
                                    "lanes": Counter(), "sites": Counter()})
    for rnd in rounds:
        execute = rnd.get("execute")
        if not execute:
            continue
        for item in execute.get("entries", []):
            bucket = profiles[item["pid"]]
            bucket["entries"] += 1
            bucket["sites"][execute["site"]] += 1
            bucket["delays"].append(item["delay"])
            if item["delay"] <= 0.5:
                bucket["first"] += 1
            elif item["delay"] >= LATE_DELAY:
                bucket["late"] += 1
            if item.get("lane"):
                bucket["lanes"][ZONE_CN.get(item["lane"], item["lane"])] += 1

    players = []
    for pid, bucket in profiles.items():
        delays = sorted(bucket["delays"])
        players.append({
            "id": pid, "name": names.get(pid) or pid,
            "entries": bucket["entries"], "first_in": bucket["first"], "late": bucket["late"],
            "delay_median": delays[len(delays) // 2] if delays else None,
            "lanes": dict(bucket["lanes"].most_common(3)),
            "sites": dict(bucket["sites"]),
        })
    players.sort(key=lambda p: (-p["entries"], p["delay_median"] if p["delay_median"] is not None else 99))

    counts = Counter(r["opening"] for r in rounds)
    summary = {OPENING_CN.get(k, k): v for k, v in counts.items()}
    # Tactic-book coverage: which catalogue entries this match actually showed.
    pattern_counts = Counter(p["label"] for r in rounds for p in (r.get("patterns") or ()))
    # Some catalogue entries hold in nearly every round (pro defaults, CTs spread
    # across the map). They are true, but they do not tell rounds apart, so they
    # are reported as baseline instead of as findings.
    baseline = {label for label, count in pattern_counts.items()
                if rounds and count >= 0.7 * len(rounds)}
    for rnd in rounds:
        for pattern in rnd.get("patterns") or ():
            pattern["baseline"] = pattern["label"] in baseline
    family_counts = Counter(p["family"] for r in rounds for p in (r.get("patterns") or ())
                            if p.get("family"))
    primary_counts = Counter(r["primary"] for r in rounds if r.get("primary"))
    # Which tactic shows up in which economy: the reason this dimension is worth
    # carrying at all. "默认展开" on an eco and on a full buy are not the same fact.
    economy_counts = Counter()
    economy_by_pattern = defaultdict(Counter)
    for rnd in rounds:
        kind = ((rnd.get("economy") or {}).get("T") or {}).get("kind")
        if not kind:
            continue
        economy_counts[kind] += 1
        if rnd.get("primary"):
            economy_by_pattern[kind][rnd["primary"]] += 1
    splits = [r for r in rounds if r.get("split_gap") is not None]
    rotations = [r for r in rounds if r.get("transition")]
    executed = [r for r in rounds if r.get("execute")]
    entry_seconds = sorted(r["entry_seconds"] for r in executed if r.get("entry_seconds") is not None)
    return {
        "map": match.get("map"),
        "version": TACTICS_VERSION,
        "rounds": rounds,
        "players": players,
        "book": tactic_patterns.tactic_book.BOOK,
        "unclaimed": tactic_patterns.unclaimed(),
        "summary": {
            "opening": summary,
            "patterns": dict(pattern_counts.most_common()),
            "baseline_patterns": sorted(baseline),
            "distinctive_patterns": {k: v for k, v in pattern_counts.most_common()
                                     if k not in baseline},
            "pattern_families": dict(family_counts.most_common()),
            "primary_patterns": dict(primary_counts.most_common()),
            "economy": {economy_module.KIND_LABELS.get(kind, kind): count
                        for kind, count in economy_counts.most_common()},
            "economy_by_pattern": {
                economy_module.KIND_LABELS.get(kind, kind): dict(counter.most_common())
                for kind, counter in economy_by_pattern.items()},
            "signals": dict(Counter(sig["label"] for r in rounds
                                    for sig in (r.get("signals") or ())).most_common()),
            "rounds": len(rounds),
            "unrecorded_rounds": unrecorded,
            "no_data_rounds": sum(1 for r in rounds if r.get("opening") == "no_data"),
            "executed_rounds": len(executed),
            "contact_rounds": sum(1 for r in rounds if r.get("contacts")),
            "split_rounds": len(splits),
            "split_gap_median": (sorted(r["split_gap"] for r in splits)[len(splits) // 2]
                                 if splits else None),
            "rotations": len(rotations),
            "rotations_without_three": sum(1 for r in rotations
                                           if r["transition"].get("reason") == "second_site"
                                           and len(r["transition"].get("players") or ()) < 3),
            "entry_seconds_median": (entry_seconds[len(entry_seconds) // 2]
                                     if entry_seconds else None),
            "site_mix": dict(Counter(r["execute"]["site"] for r in executed)),
        },
    }
