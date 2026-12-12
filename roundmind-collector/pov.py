"""RoundMind · 个人视角影响（受闪记录 + 烟雾遮挡估算）

把 3D 查看器的烟雾扩散、地图碰撞、相机和受闪口径接到意识训练里。
烟雾遮挡由 RoundMind-Inferno/pov-cli.mjs 计算（Node），这里只负责：
  1. 从录像里读本人与己方队员的姿态、受闪事件、烟雾起止；
  2. 组织查询，不向引擎传任何对手坐标；
  3. 把结果拆成「题面可用」和「答后才看」两个独立结构。

信息边界：
  prompt_map()  只含本人与己方雷达信息（位置、朝向、近 3 秒轨迹），可在作答前展示。
  review_pov()  含队友的私人受闪状态、烟雾结束时刻、本人后续路线，只能答后展示。
缺地图网格、缺姿态、缺受闪事件时一律写明未知或无记录，不填 0。
"""

from __future__ import annotations

import json
import math
import shutil
from urllib.parse import quote
import subprocess
from collections import defaultdict
from pathlib import Path

HZ = 64
OFFSETS = (-3, -1, 0, 1, 2, 3)  # 秒，相对暂停时刻
TRAIL = tuple(range(-6, 1))  # 半秒一格，近 3 秒
AFTER = tuple(range(1, 7))  # 答后：本人之后 6 秒的整秒位置
ENGINE = Path(__file__).resolve().parent.parent / "RoundMind-Inferno" / "pov-cli.mjs"
RADARS = {"de_inferno": "inferno", "de_mirage": "mirage", "de_nuke": "nuke", "de_dust2": "dust2"}
FIELDS = ["team_num", "is_alive", "X", "Y", "Z", "yaw", "pitch", "duck_amount"]


def _finite(*values):
    try:
        return all(v is not None and math.isfinite(float(v)) for v in values)
    except (TypeError, ValueError):
        return False


def _events(parser, name):
    """None 表示这份录像读不到该事件表（没有记录来源），[] 表示读到了但没有事件。"""
    try:
        frame = parser.parse_event(name)
    except Exception:  # demoparser2 对未知事件抛普通 Exception
        return None
    return frame.to_dict("records") if hasattr(frame, "to_dict") else None


def blind_interval(start, seconds):
    """分析口径：start ≤ t < start + ceil(64 × blind_seconds)。不是完全失明的时长。"""
    return start, start + math.ceil(HZ * seconds)


def derive_blinds(parser):
    """部分赛事录像不写 player_blind 事件。此时读逐帧属性 flash_duration 在闪光爆开 tick 的变化。

    在同时带事件的 9z × PARIVISION Inferno 录像上，这样推得的 291 条与事件逐条一致（时长误差 0）。
    """
    bursts = _events(parser, "flashbang_detonate")
    if not bursts:
        return None
    ticks = sorted({int(row["tick"]) for row in bursts if _finite(row.get("tick"))})
    try:
        data = parser.parse_ticks(["flash_duration"], ticks=sorted({t + d for t in ticks for d in (-1, 0)}))
    except Exception:
        return None
    if "flash_duration" not in data.columns:
        return None
    value = {
        (int(t), str(pid)): float(v)
        for t, pid, v in data[["tick", "steamid", "flash_duration"]].itertuples(index=False, name=None)
        if _finite(v)
    }
    out = defaultdict(list)
    for (tick, pid), seconds in value.items():
        if tick in ticks and seconds > 0:
            before = value.get((tick - 1, pid))
            if before is None or abs(before - seconds) > 1e-4:
                out[pid].append((tick, round(seconds, 3)))
    for events in out.values():
        events.sort()
    return dict(out)


def read_blinds(parser):
    """返回 (记录, 来源)。来源为 event、derived 或 None（两种来源都没有）。"""
    rows = _events(parser, "player_blind")
    if rows is None:
        derived = derive_blinds(parser)
        return derived, ("derived" if derived is not None else None)
    return _blind_rows(rows), "event"


def _blind_rows(rows):
    out = defaultdict(list)
    for row in rows:
        pid, seconds = row.get("user_steamid"), row.get("blind_duration")
        if pid is None or not _finite(seconds, row.get("tick")) or float(seconds) <= 0:
            continue
        out[str(pid)].append((int(row["tick"]), round(float(seconds), 3)))
    for events in out.values():
        events.sort()
    return dict(out)


def read_smokes(parser):
    starts = _events(parser, "smokegrenade_detonate")
    if starts is None:
        return None
    endings = defaultdict(list)
    for row in _events(parser, "smokegrenade_expired") or ():
        if _finite(row.get("tick")):
            endings[row.get("entityid")].append(int(row["tick"]))
    out = []
    for row in starts:
        if not _finite(row.get("tick"), row.get("x"), row.get("y"), row.get("z")):
            continue
        tick = int(row["tick"])
        later = [e for e in endings.get(row.get("entityid"), ()) if e > tick]
        out.append(
            {
                "id": row.get("entityid"),
                "center": {k: round(float(row[k]), 1) for k in ("x", "y", "z")},
                "startTick": tick,
                "endTick": min(later) if later else None,
                "endMeasured": bool(later),
            }
        )
    return sorted(out, key=lambda s: s["startTick"])


def read_poses(parser, points):
    wanted = set()
    for pt in points:
        t = pt["tick"]
        for half in TRAIL:
            wanted.add(t + half * HZ // 2)
        for sec in (*OFFSETS, *AFTER):
            wanted.add(t + sec * HZ)
    wanted = sorted(x for x in wanted if x >= 0)
    if not wanted:
        return {}
    data = parser.parse_ticks(FIELDS, ticks=wanted)
    poses = defaultdict(dict)
    for tick, pid, team, alive, x, y, z, yaw, pitch, duck in data[
        ["tick", "steamid", *FIELDS]
    ].itertuples(index=False, name=None):
        if team not in (2, 3) or not _finite(x, y, z):
            continue
        poses[int(tick)][str(pid)] = (
            "T" if team == 2 else "CT",
            bool(alive),
            float(x),
            float(y),
            float(z),
            float(yaw) if _finite(yaw) else None,
            float(pitch) if _finite(pitch) else None,
            min(1.0, max(0.0, float(duck))) if _finite(duck) else 0.0,
        )
    return dict(poses)


def run_engine(map_id, queries):
    """返回 {id: result}；引擎不可用时返回 (None, 原因)。"""
    node = shutil.which("node")
    if not queries:
        return {}, None
    if node is None:
        return None, "本机没有 Node，无法运行烟雾遮挡估算"
    if not ENGINE.is_file():
        return None, "缺少 RoundMind-Inferno/pov-cli.mjs"
    request = json.dumps({"map": map_id, "tickRate": HZ, "queries": queries})
    try:
        done = subprocess.run(
            [node, str(ENGINE)],
            input=request.encode("utf-8"),
            capture_output=True,
            timeout=1800,
            check=False,
        )
        reply = json.loads(done.stdout.decode("utf-8"))
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        return None, f"烟雾遮挡引擎运行失败：{error}"
    if not reply.get("ok"):
        return None, f"烟雾遮挡引擎报错：{reply.get('error')}"
    return {r["id"]: r for r in reply["results"]}, None


def blind_state(blinds, pid, tick):
    """题面与复盘共用的受闪口径。重叠取最大剩余，不相加。"""
    if blinds is None:
        return "nodata"
    active = []
    for start, seconds in blinds.get(pid, ()):
        begin, end = blind_interval(start, seconds)
        if begin <= tick < end:
            active.append((end - tick, start, seconds))
    if not active:
        ended = [
            tick - blind_interval(s, sec)[1]
            for s, sec in blinds.get(pid, ())
            if 0 <= tick - blind_interval(s, sec)[1] < HZ
        ]
        if ended:
            return {"ended": round(min(ended) / HZ, 2)}
        return "none"
    left, start, seconds = max(active)
    remain = min(left / HZ, seconds)  # ceil 取整不应让剩余超过记录时长
    return {
        "remain": round(remain, 2),
        "duration": seconds,
        "start": start,
        "intensity": round(min(1.0, max(0.0, remain / 2.5)), 2),
        "sameTick": start == tick,
        "overlap": len(active),
    }


def smoke_state(result, reason=None):
    if result is None:
        return {"status": "unknown", "note": reason or "无法核实场景遮挡"}
    view = result.get("view") or {}
    if view.get("status") != "ok":
        labels = {
            "no_map_mesh": "这张地图没有碰撞网格，无法核实场景遮挡",
            "player_dead": "此刻已阵亡，没有本人视角",
            "no_pose": "缺少姿态采样，无法核实",
        }
        return {"status": "unknown", "note": labels.get(view.get("reason"), "无法核实场景遮挡")}
    combined = view["combined"]
    smokes = [s for s in view["smokes"] if s.get("exists")]
    seen = [s for s in smokes if s.get("inFov") and s.get("beforeSurface")]
    return {
        "status": "ok",
        "level": combined["summary"],
        "center": combined["center"]["level"],
        "centerT": combined["center"]["transmittance"],
        "fraction": combined["periphery"]["affectedFraction"],
        "samples": combined["periphery"]["samples"],
        "exists": len(smokes),
        "inFov": sum(1 for s in smokes if s.get("inFov")),
        "inFront": len(seen),
        "behindWall": sum(1 for s in smokes if s.get("inFov") and not s.get("beforeSurface")),
        "phase": sorted({s["phaseLabel"] for s in seen}),
        "estimatedEnd": any(s.get("endKind") != "measured" for s in seen),
    }


def collect(path, match, points):
    """读取一份录像里所有暂停点的个人视角影响。返回 build_game 使用的查表结构。"""
    from demoparser2 import DemoParser

    map_id = match.get("map") or "?"
    parser = DemoParser(str(path))
    blinds, blind_source = read_blinds(parser)
    smokes = read_smokes(parser)
    poses = read_poses(parser, points)
    queries, index = [], {}
    for pt in points:
        live = [
            s for s in smokes or () if pt["start"] - 20 * HZ <= s["startTick"] <= pt["end"]
        ]
        for pid in pt["own"]:
            for sec in OFFSETS:
                tick = pt["tick"] + sec * HZ
                if not (pt["start"] <= tick <= pt["end"]):
                    continue
                key = f"{tick}:{pid}"
                if key in index:
                    continue
                pose = poses.get(tick, {}).get(pid)
                if pose is None or pose[0] != pt["side"]:
                    continue
                index[key] = len(queries)
                queries.append(
                    {
                        "id": key,
                        "tick": tick,
                        "eye": {"x": pose[2], "y": pose[3], "z": pose[4]},
                        "yaw": pose[5],
                        "pitch": pose[6],
                        "duck": pose[7],
                        "alive": pose[1],
                        "smokes": [s for s in live if s["startTick"] <= tick],
                        "blindEvents": None,
                    }
                )
    results, reason = (None, "这份录像读不到烟雾事件") if smokes is None else run_engine(map_id, queries)
    return {
        "map": map_id,
        "blinds": blinds,
        "blindSource": blind_source,
        "smokes": smokes,
        "poses": poses,
        "views": results,
        "reason": reason,
    }


def _own(effects, tick, pid, side):
    pose = effects["poses"].get(tick, {}).get(pid)
    return pose if pose and pose[0] == side and pose[1] else None


def prompt_map(effects, pt, pid, names):
    """题面白名单：只读本人与己方在暂停及之前的雷达信息。不读对手、不读之后的帧。"""
    t, side = pt["tick"], pt["side"]
    me = _own(effects, t, pid, side)
    if me is None:
        return None

    def trail(who):
        out = []
        for half in TRAIL:
            at = t + half * HZ // 2
            pose = _own(effects, at, who, side) if at >= pt["start"] else None
            if pose:
                out.append([round(pose[2]), round(pose[3])])
        return out

    def mark(who, pose):
        return {
            "name": names.get(who, "队友"),
            "x": round(pose[2]),
            "y": round(pose[3]),
            "z": round(pose[4]),
            "yaw": None if pose[5] is None else round(pose[5], 1),
            "trail": trail(who),
        }

    mates = []
    for ally in pt["own"]:
        pose = _own(effects, t, ally, side) if ally != pid else None
        if pose:
            mates.append(mark(ally, pose))
    return {"radar": RADARS.get(effects["map"]), "self": mark(pid, me), "mates": mates}


def review_pov(effects, pt, pid, names):
    """答后结构：本人前后几秒的画面影响、己方队员同一时刻各自的记录、本人后续路线。"""
    t, side = pt["tick"], pt["side"]
    views, reason = effects["views"], effects["reason"]

    def smoke(tick, who):
        if views is None:
            return smoke_state(None, reason)
        return smoke_state(views.get(f"{tick}:{who}"), "此刻没有本人姿态采样")

    series = []
    for sec in OFFSETS:
        tick = t + sec * HZ
        if not (pt["start"] <= tick <= pt["end"]):
            continue
        series.append(
            {"sec": sec, "blind": blind_state(effects["blinds"], pid, tick), "smoke": smoke(tick, pid)}
        )
    blinds = effects["blinds"]
    earlier = (
        None
        if blinds is None
        else sum(1 for start, _ in blinds.get(pid, ()) if pt["start"] <= start <= t)
    )
    mates = [
        {
            "name": names.get(ally, "队友"),
            "blind": blind_state(blinds, ally, t),
            "smoke": smoke(t, ally),
        }
        for ally in pt["own"]
        if ally != pid
    ]
    after = []
    for sec in AFTER:
        pose = _own(effects, t + sec * HZ, pid, side) if t + sec * HZ <= pt["end"] else None
        if pose is None:
            break
        after.append([round(pose[2]), round(pose[3])])
    live = [
        {
            "x": round(s["center"]["x"]),
            "y": round(s["center"]["y"]),
            "age": round((t - s["startTick"]) / HZ, 1),
            "measured": s["endMeasured"],
        }
        for s in effects["smokes"] or ()
        if pt["start"] - 20 * HZ <= s["startTick"] <= t
        and t < (s["endTick"] if s["endTick"] is not None else s["startTick"] + 22 * HZ)
    ]
    return {
        "self": {
            "blind": blind_state(blinds, pid, t),
            "smoke": smoke(t, pid),
            "roundBlinds": earlier,
            "series": series,
        },
        "mates": mates,
        "blindSource": effects.get("blindSource"),
        "after": after,
        "smokes": live,
        "note": (
            (
                "这份录像没有 player_blind 事件，受闪记录取自逐帧属性 flash_duration 在闪光爆开 tick 的变化。"
                if effects.get("blindSource") == "derived"
                else ""
            )
            + "受闪区间按 start ≤ t < start + ceil(64 × 记录时长) 计算，是分析口径，不等于完全看不见的时长。"
            "烟雾遮挡是用地图碰撞和查看器烟雾模型做的 3D 近似，数字是采样方向占比，不是看见对手的概率。"
            "这些记录都不能说明选手为什么这样走。"
        ),
    }


VIEWER = "http://127.0.0.1:8777/"


def viewer_link(slug, tick, name):
    """答后入口。查看器会显示全场信息，所以不能出现在题面里。"""
    return {
        "href": f"{VIEWER}?replay={quote(slug)}&tick={tick}&player={quote(name)}&view=pov&paused=1",
        "label": "在 3D 查看器里看这一刻",
        "hint": "需要先双击 RoundMind-Inferno/Open-Inferno.cmd 启动本机查看器",
    }
