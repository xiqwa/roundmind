"""Name a round's phases with the project's own tactic book.

The catalogue (`collector/tactic_book.py`, mirroring `BOOK` in awareness.py) is
the vocabulary the coaching pages already use: 夹 B, 单路快 B, 默认展开, 回收转点
and so on. This module does not invent new tactics; it decides which catalogue
entries the recording actually supports, and which ones the recording cannot
settle.

Every claim comes with the tick and the measured numbers behind it. Entries that
need intent (假打转点) are reported as unclaimed together with the catalogue's own
limitation text instead of being guessed.
"""
from __future__ import annotations

import math
from collections import Counter

from . import tactic_book

HZ = 64
SPAWN_ZONES = {"TSpawn", "CTSpawn"}
MID_ZONES = {"Middle", "TopofMid", "LowerMid", "SecondMid", "Mid", "SideAlley"}
SITE_ZONES = {"BombsiteA": "A", "BombsiteB": "B"}

# Tactics the recording can support, most specific first. Used to pick the label
# that best describes a round when several patterns fire.
PRIORITY = (
    "夹 A", "夹 B", "单路快 B", "集中执行", "回收转点", "慢摸后提速",
    "中路展开", "四加一", "默认展开",
    "回防", "重防一侧", "补位与换防", "分区防守",
)

# These need something the demo does not record.
UNCLAIMABLE = {"假打转点": "录像只能看到队员移动，无法据此认定一方是否刻意制造误判，因此不把它写成结论。"}


def _entry(label, tick, evidence, players=None):
    row = tactic_book.entry(label) or {}
    return {"label": label, "family": row.get("family"), "short": row.get("short"),
            "tick": int(tick) if tick is not None else None,
            "evidence": evidence, "players": sorted(players or [])}


def _usable(place):
    return isinstance(place, str) and place not in ("", "?") and place not in SPAWN_ZONES \
        and "Spawn" not in place


def _zones_at(frame, side):
    return Counter(st[4] for st in (frame or {}).values()
                   if st[0] == side and _usable(st[4]))


def _side_players(frame, side):
    return {pid: st for pid, st in (frame or {}).items() if st[0] == side}


def _seconds(tick, live):
    return round((tick - live) / HZ, 1)


# --- T side ---------------------------------------------------------------
def _opening_patterns(facts, ticks, order, live, opening_end):
    """默认展开 / 中路展开 / 四加一 from the opening window only."""
    out = []
    window = [t for t in order if t <= opening_end]
    if not window:
        return out

    mid_hits, mid_players = 0, set()
    for tick in window:
        for pid, st in _side_players(ticks[tick], "T").items():
            if st[4] in MID_ZONES:
                mid_hits += 1
                mid_players.add(pid)
    zones = Counter()
    for tick in window:
        zones.update(_zones_at(ticks[tick], "T"))

    # Average of 3.5+ players inside mid across the opening window.
    if len(mid_players) >= 4 and mid_hits >= 3.0 * len(window):
        later = [st[4] for tick in order if opening_end < tick <= opening_end + 30 * HZ
                 for pid, st in _side_players(ticks[tick], "T").items()
                 if pid in mid_players and _usable(st[4]) and st[4] not in MID_ZONES]
        exits = sorted(set(later))
        # Leaving mid in one direction only is a route, not "mid presence".
        if len(exits) >= 2:
            out.append(_entry("中路展开", window[0],
                              f"开局 {len(mid_players)} 人先在中路一带，之后分散到 "
                              f"{'、'.join(exits[:3])}", mid_players))

    # The book describes 默认展开 as "分处不同区域、保留不止一个后续选择", which the
    # recording shows as several areas held before the team commits. A later entry
    # does not undo that, so site contact is not a condition here.
    if len([z for z, n in zones.items() if n >= 3]) >= 3:
        held = [z for z, n in zones.most_common() if n >= 3][:4]
        out.append(_entry("默认展开", window[0],
                          f"前 25 秒没有进点，队伍分散在 {len(held)} 个区域：{'、'.join(held)}"))

    # 4 + 1 at the end of the opening: one group of four, one player apart.
    tail = [t for t in window if t >= opening_end - 5 * HZ] or window
    for tick in reversed(tail):
        frame = _side_players(ticks[tick], "T")
        if len(frame) < 5:
            continue
        groups = Counter(st[4] for st in frame.values() if _usable(st[4]))
        if not groups:
            continue
        main_zone, main_n = groups.most_common(1)[0]
        if main_n >= 4 and len(frame) - main_n <= 1 and len(groups) >= 2:
            solo = [pid for pid, st in frame.items() if st[4] != main_zone]
            if solo:
                out.append(_entry("四加一", tick,
                                  f"第 {_seconds(tick, live)} 秒 4 人在 {main_zone}，"
                                  f"1 人在 {frame[solo[0]][4]}", solo))
                break
    return out


def _execute_patterns(facts, live):
    """夹 A/夹 B, 单路快 B, 集中执行 from the recorded site entry."""
    execute = facts.get("execute")
    if not execute:
        return []
    site = execute.get("site")
    lanes = [lane for lane in (execute.get("lanes") or {})
             if lane and lane != "?" and lane not in SPAWN_ZONES
             and not str(lane).endswith("Spawn")]
    players = execute.get("players") or []
    tick = execute.get("tick")
    count = execute.get("count") or len(players)
    seconds = facts.get("entry_seconds")
    out = []

    if len(lanes) >= 2:
        label = f"夹 {site}" if f"夹 {site}" in tactic_book.BY_LABEL else "集中执行"
        out.append(_entry(label, tick,
                          f"{count} 人分两路进 {site} 点（{'、'.join(lanes)}），"
                          f"第 {seconds} 秒首次进场", players))
    elif site == "B" and seconds is not None and seconds <= 35:
        out.append(_entry("单路快 B", tick,
                          f"第 {seconds} 秒起 {count} 人沿 {lanes[0] if lanes else '单一路线'} 进入 B 点",
                          players))
    else:
        out.append(_entry("集中执行", tick,
                          f"{count} 人集中在 {site} 点，第 {seconds} 秒进场"
                          + (f"，路线 {lanes[0]}" if lanes else ""), players))
    return out


def _regroup(facts, live):
    """回收转点: the team regrouped and then shifted to the other side."""
    transition = facts.get("transition")
    if not transition:
        return []
    players = transition.get("players") or []
    if len(players) < 3:
        return []
    return [_entry("回收转点", transition.get("tick"),
                   f"第 {_seconds(transition['tick'], live)} 秒全队重心从 {transition['from']} 侧"
                   f"转到 {transition['to']} 侧，{len(players)} 人参与", players)]


def _speed_shift(ticks, order, live, first_contact):
    """慢摸后提速: measured horizontal speed before and after first contact."""
    if first_contact is None:
        return []
    before = [t for t in order if t < first_contact]
    after = [t for t in order if t >= first_contact]
    if len(before) < 4 or len(after) < 4:
        return []

    def speeds(window):
        totals = []
        for pid in _side_players(ticks[window[0]], "T"):
            moved = 0.0
            for a, b in zip(window, window[1:]):
                sa, sb = ticks[a].get(pid), ticks[b].get(pid)
                if not sa or not sb:
                    continue
                moved += ((sb[1] - sa[1]) ** 2 + (sb[2] - sa[2]) ** 2) ** 0.5
            totals.append(moved / max(1, len(window) - 1))
        return sum(totals) / len(totals) if totals else 0.0

    slow, fast = speeds(before), speeds(after)
    if slow <= 0 or fast < slow * 1.5 or fast - slow < 30:
        return []
    return [_entry("慢摸后提速", first_contact,
                   f"接触前每采样位移约 {slow:.0f} 单位，接触后约 {fast:.0f} 单位")]


# --- CT side --------------------------------------------------------------
def _ct_patterns(ticks, order, live, opening_end, plant, anchors):
    out = []
    window = [t for t in order if t <= opening_end]
    if window:
        zones = Counter()
        for tick in window:
            zones.update(_zones_at(ticks[tick], "CT"))
        held = [z for z, n in zones.most_common() if n >= 6][:5]
        if len(held) >= 4:
            out.append(_entry("分区防守", window[0],
                              f"开局 25 秒内 CT 分布在不同区域：{'、'.join(held)}"))

    # 重防一侧: three or more CT inside one half, counted only once they have left
    # spawn — at spawn every defender is "near" one site, which means nothing.
    if anchors:
        runs = []
        for tick in order:
            players = _side_players(ticks[tick], "CT")
            sides = Counter()
            for st in players.values():
                if not _usable(st[4]):
                    continue
                side = _half(st[1], st[2], anchors)
                if side:
                    sides[side] += 1
            if sides:
                side, n = sides.most_common(1)[0]
                if n >= 4:
                    runs.append((tick, side, n))
        if len(runs) >= 4:
            tick, side, n = runs[0]
            out.append(_entry("重防一侧", tick,
                              f"第 {_seconds(tick, live)} 秒起 {n} 名 CT 集中在 {side} 侧"))

    # 补位与换防: a bombsite loses its holder and another defender takes it over.
    # Restricting it to the sites keeps this out of the constant background churn
    # of approach areas, which would fire on every round.
    per_tick = {tick: {pid: st[4] for pid, st in _side_players(ticks[tick], "CT").items()}
                for tick in order}
    handled = set()
    ticks_list = list(order)
    for i, tick in enumerate(ticks_list):
        if i + 1 >= len(ticks_list):
            break
        later_index = min(i + 30, len(ticks_list) - 1)      # 15 s after this sample
        now, later = per_tick[tick], per_tick[ticks_list[later_index]]
        for pid, place in now.items():
            if place not in SITE_ZONES or place in handled:
                continue
            if later.get(pid) == place:
                continue                                    # still holding it
            heir = next((other for other, spot in later.items()
                         if other != pid and spot == place), None)
            if heir is None:
                continue
            # The newcomer has to actually arrive after the holder left.
            arrived = any(per_tick[ticks_list[j]].get(heir) == place
                          for j in range(i + 1, later_index + 1))
            if not arrived:
                continue
            handled.add(place)
            out.append(_entry("补位与换防", ticks_list[later_index],
                              f"{SITE_ZONES[place]} 点由另一名 CT 接续，原占位者已离开"))
            break

    # 回防: after the plant, defenders converge on the planted site.
    if plant and plant.get("site"):
        zone = f"Bombsite{plant['site']}"
        after = [t for t in order if t > plant["tick"]]
        arrived = []
        for tick in after:
            inside = [pid for pid, st in _side_players(ticks[tick], "CT").items() if st[4] == zone]
            if len(inside) >= 2:
                arrived = inside
                break
        if arrived:
            out.append(_entry("回防", plant["tick"],
                              f"C4 安放后 {len(arrived)} 名 CT 进入 {plant['site']} 点", arrived))
    return out


def _half(x, y, anchors):
    """Which bombsite half a coordinate sits in, using recorded T positions."""
    if not anchors:
        return None
    try:
        (ax, ay), (bx, by) = anchors["A"], anchors["B"]
    except (KeyError, TypeError):
        return None
    da = (x - ax) ** 2 + (y - ay) ** 2
    db = (x - bx) ** 2 + (y - by) ** 2
    return "A" if da <= db else "B"


def patterns_for(facts, ticks, order, live, opening_end, anchors=None, plant=None):
    """Every catalogue tactic this round supports, plus the ones it cannot settle."""
    patterns = []
    patterns += _execute_patterns(facts, live)
    patterns += _regroup(facts, live)
    patterns += _opening_patterns(facts, ticks, order, live, opening_end)
    patterns += _speed_shift(ticks, order, live, facts.get("first_contact"))
    patterns += _ct_patterns(ticks, order, live, opening_end, plant, anchors)

    # One entry per label: keep the earliest, which is where the tactic starts.
    seen = {}
    for item in patterns:
        label = item["label"]
        if label not in seen or (item["tick"] or 0) < (seen[label]["tick"] or 0):
            seen[label] = item
    ordered = sorted(seen.values(), key=lambda p: (p["tick"] if p["tick"] is not None else 0))
    return ordered


def primary(patterns):
    """The single label that best describes the round."""
    if not patterns:
        return None
    labels = {p["label"] for p in patterns}
    for label in PRIORITY:
        if label in labels:
            return next(p for p in patterns if p["label"] == label)
    return patterns[0]


def unclaimed():
    """Catalogue tactics the recording cannot decide, with the catalogue's own note."""
    out = []
    for label, why in UNCLAIMABLE.items():
        row = tactic_book.entry(label) or {}
        out.append({"label": label, "family": row.get("family"), "short": row.get("short"),
                    "reason": why, "limit": row.get("limit")})
    return out


# --- out-of-book signals --------------------------------------------------
# Observations the project's own tactic book has no entry for. They stay out of
# `patterns_for` so the catalogue is exactly what the project shipped: the book
# keeps 14 entries, while the recording can still say "the defenders pushed
# out" or "the A hit was fast and single lane". Each row is a measurement with
# a tick and the players involved, never an intention.
SIGNAL_KIND = "out_of_book"
SIGNAL_LABELS = ("前压", "快速进点")
FAST_ENTRY_MIN_PLAYERS = 3
FAST_ENTRY_MAX_SECONDS = 25
CT_PUSH_MIN_PLAYERS = 2
CT_PUSH_SITE_CLEARANCE = 900      # standing around the defended site is not pushing
SPAWN_SAMPLE_WINDOW = 3 * HZ      # samples used to find the spawn-side centroid


def _is_point(state):
    """A sample usable for geometry: (side, x, y, hp, place) with finite x/y."""
    return (isinstance(state, (tuple, list)) and len(state) >= 5
            and isinstance(state[1], (int, float)) and not isinstance(state[1], bool)
            and isinstance(state[2], (int, float)) and not isinstance(state[2], bool)
            and math.isfinite(state[1]) and math.isfinite(state[2]))


def _seconds_text(seconds):
    """22.0 -> '22', 21.5 -> '21.5'."""
    return f"{round(float(seconds), 1):g}"


def _signal(label, tick, evidence, players=None):
    return {"label": label, "kind": SIGNAL_KIND,
            "tick": int(tick) if isinstance(tick, (int, float)) and math.isfinite(tick) else None,
            "evidence": evidence, "players": sorted(str(pid) for pid in (players or ()))}


def _spawn_point(ticks, order, live, side):
    """Mean recorded position of one side during the first seconds of the round.

    Used only to decide which half of the map is the spawn side. When the sample
    starts after the players already left spawn the earliest recorded positions
    stand in for it; when the side is not recorded at all, there is no point.
    """
    samples = []
    for tick in order:
        if tick > live + SPAWN_SAMPLE_WINDOW:
            break
        for state in _side_players(ticks.get(tick), side).values():
            place = state[4] if _is_point(state) else None
            if isinstance(place, str) and "Spawn" in place:
                samples.append((state[1], state[2]))
    if not samples:
        for tick in order:
            points = [(state[1], state[2]) for state in _side_players(ticks.get(tick), side).values()
                      if _is_point(state)]
            if points:
                samples = points
                break
    if not samples:
        return None
    return (sum(point[0] for point in samples) / len(samples),
            sum(point[1] for point in samples) / len(samples))


def _ct_push_signal(facts, ticks, order, live, opening_end, anchors):
    """前压: two or more CT players recorded on the T side before any T contact."""
    if not anchors or not ticks or not order:
        return []
    spawn = _spawn_point(ticks, order, live, "T")
    if spawn is None:
        return []
    t_half = _half(spawn[0], spawn[1], anchors)
    if not t_half:
        return []
    site_anchor = anchors.get(t_half)
    if not site_anchor:
        return []

    contact = facts.get("first_contact")
    contact_tick = (int(contact) if isinstance(contact, (int, float))
                    and not isinstance(contact, bool) and math.isfinite(contact) else None)
    limit = contact_tick if contact_tick is not None else opening_end
    if not isinstance(limit, (int, float)) or not math.isfinite(limit):
        limit = order[-1]

    for tick in order:
        if tick >= limit:
            break
        pushed, zones = [], Counter()
        for pid, state in _side_players(ticks.get(tick), "CT").items():
            if not _is_point(state) or not _usable(state[4]) or state[4] in SITE_ZONES:
                continue
            if _half(state[1], state[2], anchors) != t_half:
                continue
            if math.dist((state[1], state[2]), site_anchor) < CT_PUSH_SITE_CLEARANCE:
                continue
            pushed.append(pid)
            zones[state[4]] += 1
        if len(pushed) >= CT_PUSH_MIN_PLAYERS:
            where = "、".join(zone for zone, _n in sorted(zones.items(),
                                                          key=lambda kv: (-kv[1], kv[0]))[:3])
            evidence = (f"第 {_seconds_text(_seconds(tick, live))} 秒 {len(pushed)} 名 CT "
                        f"出现在 T 侧（{where}），接触尚未发生")
            return [_signal("前压", tick, evidence, pushed)]
    return []


def _fast_entry_signal(facts, live):
    """快速进点: a single recorded lane, three players, fast entry, site A only.

    B is left to the book's 单路快 B entry, so this never duplicates it.
    """
    execute = facts.get("execute")
    if not isinstance(execute, dict):
        return []
    site = execute.get("site")
    if site != "A":
        return []
    lanes = [lane for lane in (execute.get("lanes") or {}) if _usable(lane)]
    if len(lanes) != 1:
        return []
    players = [str(pid) for pid in (execute.get("players") or ())]
    count = execute.get("count")
    if not isinstance(count, int) or isinstance(count, bool):
        count = len(players)
    if count < FAST_ENTRY_MIN_PLAYERS:
        return []
    tick = execute.get("tick")
    seconds = facts.get("entry_seconds")
    if not isinstance(seconds, (int, float)) or isinstance(seconds, bool) \
            or not math.isfinite(seconds):
        if not isinstance(tick, (int, float)) or isinstance(tick, bool) or not math.isfinite(tick):
            return []
        seconds = (tick - live) / HZ
    if seconds > FAST_ENTRY_MAX_SECONDS:
        return []
    evidence = (f"第 {_seconds_text(seconds)} 秒 {count} 人沿 {lanes[0]} 进入 {site} 点，"
                "单路快节奏")
    return [_signal("快速进点", tick, evidence, players)]


def signals_for(facts, ticks, order, live, opening_end, anchors=None, plant=None):
    """Recording-only observations the tactic book has no entry for.

    Contract: returns ``[{"label", "kind", "tick", "evidence", "players"}]``
    sorted by tick. ``kind`` is always ``"out_of_book"``; labels are ``"前压"``
    (two or more CT players recorded on the T side before any T site contact)
    and ``"快速进点"`` (single lane, three players, entry inside 25 s, site A).

    ``plant`` is accepted for call-site parity with :func:`patterns_for`; these
    two signals do not need it. Missing anchors, frames or place names produce
    an empty list instead of a guess.
    """
    facts = facts if isinstance(facts, dict) else {}
    ticks = ticks if isinstance(ticks, dict) else {}
    order = sorted(tick for tick in (order or ())
                   if isinstance(tick, int) and not isinstance(tick, bool))
    live = int(live) if isinstance(live, (int, float)) and not isinstance(live, bool) \
        and math.isfinite(live) else None
    if live is None or not order:
        return []
    signals = _fast_entry_signal(facts, live)
    signals += _ct_push_signal(facts, ticks, order, live, opening_end, anchors)
    signals.sort(key=lambda item: (item["tick"] if item["tick"] is not None else 0, item["label"]))
    return signals
