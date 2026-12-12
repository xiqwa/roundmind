"""个人视角影响的边界测试。

前半部分不需要录像。后半部分用真实录像复核交接文档里的四个受闪案例，
需要设置环境变量 ROUNDMIND_INFERNO_DEM 指向 9z × PARIVISION 的 Inferno 录像
（SHA-256 054d633e…f913），没有设置时自动跳过。
"""

import copy
import hashlib
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import awareness
import pov

HZ = 64
INFERNO_SHA = "054d633e5ec0610d08cbbe25c9ecc7737bae3da80bba8711c5b70419b97cf913"


# ---- 受闪口径 ---------------------------------------------------------------------------------

def test_blind_interval_is_half_open():
    events = {"p": [(1000, 0.576)]}  # ceil(64 × 0.576) = 37 → [1000, 1037)
    assert pov.blind_state(events, "p", 1000)["sameTick"] is True
    assert pov.blind_state(events, "p", 1036)["remain"] == round(1 / HZ, 2)
    assert pov.blind_state(events, "p", 1037) == {"ended": 0.0}
    assert pov.blind_state(events, "p", 1037 + HZ) == "none"


def test_overlap_takes_the_longest_and_never_adds():
    events = {"p": [(206528, 3.239), (206557, 3.83)]}
    state = pov.blind_state(events, "p", 206659)
    assert state["overlap"] == 2
    assert state["remain"] == 2.25  # 206803 − 206659 = 144 tick，不是两段相加
    assert state["start"] == 206557


def test_remaining_never_exceeds_recorded_duration():
    state = pov.blind_state({"p": [(100, 3.423)]}, "p", 100)
    assert state["remain"] <= state["duration"]


def test_missing_source_is_not_zero():
    assert pov.blind_state(None, "p", 100) == "nodata"
    assert pov.blind_state({}, "p", 100) == "none"
    assert pov.smoke_state(None)["status"] == "unknown"
    dead = {"view": {"status": "unknown", "reason": "no_map_mesh"}}
    assert pov.smoke_state(dead)["status"] == "unknown"


def test_players_are_counted_separately():
    events = {"dgt": [(22808, 0.576)], "HUASOPEEK": [(22808, 1.167)]}
    assert pov.blind_state(events, "dgt", 22845) == {"ended": 0.0}
    assert pov.blind_state(events, "HUASOPEEK", 22845)["remain"] == 0.59


# ---- 信息边界 ---------------------------------------------------------------------------------

def _scene():
    pt = {"tick": 4960, "start": 4000, "end": 9000, "side": "CT", "own": ["me", "mate"]}
    poses = {}
    for tick in range(4000, 9001, 32):
        poses[tick] = {
            "me": ("CT", True, 100.0 + tick / 100, 200.0, 10.0, 90.0, 0.0, 0.0),
            "mate": ("CT", True, 300.0, 400.0 + tick / 100, 10.0, 0.0, 0.0, 0.0),
            "foe": ("T", True, -500.0 + tick / 50, -600.0, 10.0, 45.0, 0.0, 0.0),
        }
    effects = {
        "map": "de_inferno",
        "blinds": {"mate": [(4950, 2.0)], "foe": [(4950, 3.0)]},
        "blindSource": "event",
        "smokes": [],
        "poses": poses,
        "views": {},
        "reason": None,
    }
    return effects, pt, {"me": "我", "mate": "队友甲", "foe": "敌方甲"}


def test_prompt_map_ignores_opponents_future_and_private_state():
    effects, pt, names = _scene()
    base = pov.prompt_map(effects, pt, "me", names)
    changed = copy.deepcopy(effects)
    for tick, row in changed["poses"].items():
        row["foe"] = ("T", True, 9999.0, 9999.0, 0.0, 0.0, 0.0, 0.0)  # 对手轨迹
        if tick > pt["tick"]:
            row["me"] = ("CT", True, -1.0, -1.0, 0.0, 0.0, 0.0, 0.0)  # 未来路线
            row["mate"] = ("CT", False, -1.0, -1.0, 0.0, 0.0, 0.0, 0.0)  # 队友之后阵亡
    changed["blinds"] = {"mate": [(4950, 0.1)], "foe": []}  # 队友的私人受闪状态
    changed["smokes"] = [{"center": {"x": 0, "y": 0, "z": 0}, "startTick": 4500, "endTick": 5100, "endMeasured": True}]
    assert pov.prompt_map(changed, pt, "me", names) == base
    text = repr(base)
    assert "敌方甲" not in text and "blind" not in text and "smoke" not in text
    assert {m["name"] for m in base["mates"]} == {"队友甲"}


def test_review_holds_what_the_prompt_must_not():
    effects, pt, names = _scene()
    review = pov.review_pov(effects, pt, "me", names)
    assert review["mates"][0]["blind"]["remain"] > 0  # 队友受闪只在答后出现
    assert review["after"] and "敌方甲" not in repr(review)


def test_prompt_card_unchanged_by_hidden_rows():
    """固定本人和己方可知信息，改对手轨迹和未来帧，题面不变。"""
    point = {
        "tick": 4992, "start": 4000, "end": 9000, "side": "CT", "own": ["me", "mate"],
        "round": 3, "pop": [2, 3], "cue": "首位队友阵亡", "notices": [(4992, "mate", "gone")],
    }

    def rows(foe_x, future_x):
        table = {}
        for tick in range(4000, 9001, 16):
            me_x = 100.0 if tick <= 4992 else future_x
            table[tick] = {
                "me": ("CT", me_x, 200.0, 100, "BombsiteA", tick / HZ),
                "mate": ("CT", 300.0, 400.0, 80, "Banana", tick / HZ),
                "foe": ("T", foe_x, 0.0, 100, "Apartments", tick / HZ),
            }
        return table

    names = {"me": "我", "mate": "队友甲", "gone": "队友乙", "foe": "敌方甲"}
    first = awareness.prompt_card(point, "me", names, rows(0.0, 100.0), "de_inferno")
    second = awareness.prompt_card(point, "me", names, rows(7777.0, -4321.0), "de_inferno")
    assert first == second and first is not None


def test_curated_scenes_have_two_or_three_choices():
    for key, options in awareness.OPTIONS.items():
        assert key in awareness.FOCUS
        assert 2 <= len(options) <= 3
        assert all(len(option) == 5 and all(option) for option in options)


# ---- 真实录像复核（可选）----------------------------------------------------------------------

@pytest.fixture(scope="module")
def inferno():
    path = os.environ.get("ROUNDMIND_INFERNO_DEM")
    if not path or not Path(path).is_file():
        pytest.skip("未设置 ROUNDMIND_INFERNO_DEM")
    with open(path, "rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != INFERNO_SHA:
            pytest.skip("不是交接文档里的那份 Inferno 录像")
    from demoparser2 import DemoParser

    match = awareness.parse_demo(Path(path))
    names = {p["name"]: p["id"] for p in match["players"]}
    blinds, source = pov.read_blinds(DemoParser(path))
    return path, match, names, blinds, source


def test_handoff_blind_cases(inferno):
    _path, _match, ids, blinds, source = inferno
    assert source == "event" and sum(len(v) for v in blinds.values()) == 291

    def at(name, tick):
        return pov.blind_state(blinds, ids[name], tick)

    # R9 · 83545：Jame 本回合无记录，xiELO 还剩约 1.06 秒
    assert at("Jame", 83545) == "none"
    assert at("xiELO", 83545)["start"] == 83358 and at("xiELO", 83545)["remain"] == 1.06
    # R14 · 142978：同 tick，四人时长各不相同
    got = {n: at(n, 142978) for n in ("xiELO", "Jame", "zweih", "slaxejezzz")}
    assert all(v["sameTick"] for v in got.values())
    assert [got[n]["duration"] for n in got] == [3.423, 0.982, 0.937, 0.789]
    # R20 · 206659：zweih 两段重叠，取最大不相加
    assert at("zweih", 206659)["overlap"] == 2 and at("zweih", 206659)["remain"] == 2.25
    # R3 · 22845：dgt 恰好结束，HUASOPEEK 仍余约 0.59 秒
    assert at("dgt", 22845) == {"ended": 0.0}
    assert at("HUASOPEEK", 22845)["remain"] == 0.59


def test_derived_blinds_match_events(inferno):
    from demoparser2 import DemoParser

    path, _match, _ids, blinds, _source = inferno
    assert pov.derive_blinds(DemoParser(path)) == blinds


def test_inferno_card_counts(inferno):
    path, match, _ids, _blinds, _source = inferno
    points = list(awareness.checkpoints(match))
    effects = pov.collect(Path(path), match, points)
    names = {p["id"]: p["name"] for p in match["players"]}
    states = [
        pov.review_pov(effects, pt, pid, names)["self"]["blind"]
        for pt in points
        for pid in pt["own"]
        if pov.prompt_map(effects, pt, pid, names)
    ]
    active = [s for s in states if isinstance(s, dict) and "remain" in s]
    assert len(states) == 295 and len(active) == 25
    assert sum(1 for s in states if isinstance(s, dict) and "ended" in s) == 7
