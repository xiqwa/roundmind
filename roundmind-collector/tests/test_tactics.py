"""Boundary tests for round-level tactic recognition.

The engine reads a dense tick table, so the synthetic tables below describe
players by seconds and the fake parser rebuilds ticks from them. Nothing here
needs a Demo file: the real-recording regression is gated on the same sample
path the rest of the suite uses (tests/conftest.py) and skips when absent.
"""
import json
import os
from collections import defaultdict
from pathlib import Path

import pytest

from collector import tactics

HZ = tactics.HZ
STEP = tactics.STEP
LIVE = 1000
END = LIVE + 50 * HZ

# Site anchors and deep halves are built from these coordinates.
COORDS = {
    "TSpawn": (0, -2500),
    "Jungle": (-1500, 0),
    "BombsiteA": (-2000, 0),
    "Middle": (0, 0),
    "Catwalk": (1500, 0),
    "BombsiteB": (2000, 0),
    "Banana": (1200, 300),
}


def _place(segments, seconds):
    """Place for one player at `seconds`, from ordered (from, to, place) segments."""
    last = segments[-1][2]
    for start, stop, place in segments:
        if seconds >= start and (stop is None or seconds < stop):
            return place
    return last


class Table:
    """Synthetic per-round tick tables plus the match dictionary around them."""

    def __init__(self, map_name="de_mirage"):
        self.map_name = map_name
        self.rounds = []
        self.utility = []

    def add(self, number, attackers, defenders=None, live=LIVE, end=END):
        self.rounds.append({"number": number, "live": live, "end": end,
                            "attackers": attackers, "defenders": defenders or {}})
        return self

    def match(self):
        players = sorted({pid for rnd in self.rounds
                          for group in (rnd["attackers"], rnd["defenders"]) for pid in group})
        return {"map": self.map_name,
                "rounds": [{"number": rnd["number"], "live_tick": rnd["live"],
                            "end_tick": rnd["end"], "winner_side": "T"} for rnd in self.rounds],
                "players": [{"id": pid, "name": pid.upper()} for pid in players],
                "utility": list(self.utility)}

    def parse(self, _path, wanted):
        rows = defaultdict(dict)
        for rnd in self.rounds:
            for tick in range(rnd["live"], rnd["end"] + 1, STEP):
                if tick not in wanted:
                    continue
                seconds = (tick - rnd["live"]) / HZ
                frame = rows[tick]
                for pid, segments in rnd["attackers"].items():
                    place = _place(segments, seconds)
                    x, y = COORDS.get(place, (0, -3000))
                    frame[pid] = ("T", float(x), float(y), 100, place)
                for pid, segments in rnd["defenders"].items():
                    place = _place(segments, seconds)
                    x, y = COORDS.get(place, (0, 400))
                    frame[pid] = ("CT", float(x), float(y), 100, place)
        return rows


def run(table, monkeypatch, effects=None):
    monkeypatch.setattr(tactics, "_parse", table.parse)
    return tactics.analyze("synthetic.dem", table.match(), effects)


def round_of(report, number=1):
    return next(rnd for rnd in report["rounds"] if rnd["number"] == number)


def spread(*segments):
    return list(segments)


# --- classification boundaries ------------------------------------------------

def test_fast_opening_commits_through_one_lane(monkeypatch):
    table = Table()
    table.add(1, {
        "p1": spread((0, 3, "TSpawn"), (3, None, "BombsiteB")),
        "p2": spread((0, 3, "TSpawn"), (3, 10, "Banana"), (10, None, "BombsiteB")),
        "p3": spread((0, 3, "TSpawn"), (3, 10, "Banana"), (10, None, "BombsiteB")),
        "p4": spread((0, 12, "TSpawn"), (12, None, "Catwalk")),
        "p5": spread((0, 12, "TSpawn"), (12, None, "Catwalk")),
    })
    rnd = round_of(run(table, monkeypatch))
    assert rnd["opening"] == "fast"
    assert rnd["execute"]["site"] == "B"
    assert rnd["execute"]["count"] == 3
    assert rnd["entry_seconds"] == pytest.approx(3.0)
    assert rnd["primary"] == "单路快 B"
    assert "单路快 B" in rnd["label"]
    assert "TSpawn" not in rnd["opening_zones"]
    assert "T 出生区" not in rnd["opening_zones_cn"]
    assert len(rnd["opening_zones"]) == len(rnd["opening_zones_cn"])
    titles = [phase["title"] for phase in rnd["phases"]]
    assert any("执行 B" in title for title in titles)


def test_default_spread_needs_areas_outside_spawn(monkeypatch):
    table = Table()
    table.add(1, {
        "p1": spread((0, 20, "Jungle"), (20, None, "BombsiteA")),
        "p2": spread((0, 20, "Jungle"), (20, None, "BombsiteA")),
        "p3": spread((0, 20, "Catwalk"), (20, None, "BombsiteA")),
        "p4": spread((0, 20, "Middle"), (20, None, "BombsiteA")),
        "p5": spread((0, 20, "Middle"), (20, None, "BombsiteA")),
    })
    rnd = round_of(run(table, monkeypatch))
    assert rnd["opening"] == "default"
    assert {"Jungle", "Catwalk", "Middle"} <= set(rnd["opening_zones"])
    assert "TSpawn" not in rnd["opening_zones"]
    assert "丛林" in rnd["opening_zones_cn"]
    assert rnd["execute"]["site"] == "A"
    assert rnd["execute"]["count"] == 5
    assert rnd["opening"] == "default"
    assert rnd["opening_label"] == "默认展开"


def test_spawn_waiting_alone_is_not_a_default(monkeypatch):
    table = Table()
    table.add(1, {
        "p1": spread((0, 30, "TSpawn"), (30, None, "BombsiteA")),
        "p2": spread((0, 30, "TSpawn"), (30, None, "BombsiteA")),
        "p3": spread((0, 30, "TSpawn"), (30, None, "BombsiteA")),
        "p4": spread((0, 30, "TSpawn"), (30, None, "BombsiteA")),
        "p5": spread((0, 30, "TSpawn"), (30, None, "BombsiteA")),
    })
    rnd = round_of(run(table, monkeypatch))
    # Spawn occupancy is not map control: three "zones" would need a real area.
    assert rnd["opening"] != "default"
    assert rnd["opening"] == "no_site"
    assert rnd["opening_zones"] == []
    assert rnd["execute"]["site"] == "A"
    assert rnd["entry_seconds"] == pytest.approx(30.0)


def test_spawn_plus_two_areas_is_not_a_default(monkeypatch):
    table = Table()
    table.add(1, {
        "p1": spread((0, 25, "TSpawn"), (25, None, "BombsiteB")),
        "p2": spread((0, 25, "TSpawn"), (25, None, "BombsiteB")),
        "p3": spread((0, 25, "TSpawn"), (25, None, "BombsiteB")),
        "p4": spread((0, 25, "Middle"), (25, None, "BombsiteB")),
        "p5": spread((0, 25, "Jungle"), (25, None, "BombsiteB")),
    })
    rnd = round_of(run(table, monkeypatch))
    assert rnd["opening"] != "default"
    assert "TSpawn" not in rnd["opening_zones"]


def test_single_contact_is_contact_not_execute(monkeypatch):
    table = Table()
    table.add(1, {
        "p1": spread((0, 5, "Jungle"), (5, 9, "BombsiteA"), (9, None, "Jungle")),
        "p2": spread((0, None, "Middle")),
        "p3": spread((0, None, "Catwalk")),
        "p4": spread((0, None, "Jungle")),
        "p5": spread((0, None, "Banana")),
    })
    rnd = round_of(run(table, monkeypatch))
    assert rnd["execute"] is None
    assert rnd["opening"] != "fast"
    assert rnd["contacts"] == [{"site": "A", "tick": LIVE + 5 * HZ, "count": 1, "players": ["p1"]}]
    assert [phase["kind"] for phase in rnd["phases"]].count("contact") == 1
    assert any(item["title"] == "单独接触" for item in rnd["player_evidence"])
    # A lone contact may coexist with 默认展开, but nothing here is an execute.
    assert all(p["family"] != "进攻" for p in rnd["patterns"])
    assert "集中执行" not in [p["label"] for p in rnd["patterns"]]


def test_two_contacts_do_not_become_an_execute(monkeypatch):
    table = Table()
    table.add(1, {
        "p1": spread((0, 5, "Jungle"), (5, None, "BombsiteA")),
        "p2": spread((0, 7, "Jungle"), (7, None, "BombsiteA")),
        "p3": spread((0, None, "Middle")),
        "p4": spread((0, None, "Catwalk")),
        "p5": spread((0, None, "Banana")),
    })
    rnd = round_of(run(table, monkeypatch))
    assert rnd["execute"] is None
    assert rnd["contacts"][0]["count"] == 2
    assert rnd["opening"] != "fast"


def test_three_entries_inside_the_execute_span_commit(monkeypatch):
    table = Table()
    table.add(1, {
        "p1": spread((0, 8, "Jungle"), (8, None, "BombsiteA")),
        "p2": spread((0, 10, "Jungle"), (10, None, "BombsiteA")),
        "p3": spread((0, 12, "Middle"), (12, None, "BombsiteA")),
        "p4": spread((0, None, "Catwalk")),
        "p5": spread((0, None, "Banana")),
    })
    rnd = round_of(run(table, monkeypatch))
    assert rnd["execute"]["site"] == "A"
    assert rnd["execute"]["count"] == 3
    assert rnd["execute"]["source"] == "entry_cluster"
    assert [entry["delay"] for entry in rnd["execute"]["entries"]] == [0.0, 2.0, 4.0]


def test_three_players_on_site_at_once_commit_across_late_entries(monkeypatch):
    table = Table()
    table.add(1, {
        "p1": spread((0, 5, "Jungle"), (5, None, "BombsiteA")),
        "p2": spread((0, 20, "Jungle"), (20, None, "BombsiteA")),
        "p3": spread((0, 32, "Middle"), (32, None, "BombsiteA")),
        "p4": spread((0, None, "Catwalk")),
        "p5": spread((0, None, "Banana")),
    })
    rnd = round_of(run(table, monkeypatch))
    assert rnd["execute"]["source"] == "simultaneous"
    assert rnd["execute"]["count"] == 3
    assert rnd["execute"]["commit_tick"] == LIVE + 32 * HZ
    assert rnd["entry_seconds"] == pytest.approx(5.0)
    delays = [entry["delay"] for entry in rnd["execute"]["entries"]]
    assert delays == sorted(delays) and all(delay >= 0 for delay in delays)


def test_opening_ignores_later_commit_timing(monkeypatch):
    table = Table()
    table.add(1, {
        "p1": spread((0, None, "Banana")),
        "p2": spread((0, None, "Banana")),
        "p3": spread((0, 40, "Banana"), (40, None, "BombsiteB")),
        "p4": spread((0, 40, "Banana"), (40, None, "BombsiteB")),
        "p5": spread((0, 40, "Banana"), (40, None, "BombsiteB")),
    })
    rnd = round_of(run(table, monkeypatch))
    # One lane during the opening window stays a stack even though the later
    # commit happens at second 40 and enters from a single direction.
    assert rnd["opening"] == "stack"
    assert rnd["execute"]["site"] == "B"
    assert rnd["entry_seconds"] == pytest.approx(40.0)


# --- rotation -----------------------------------------------------------------

def test_one_player_reaching_the_second_site_is_a_rotation(monkeypatch):
    table = Table()
    table.add(1, {
        "p1": spread((0, 10, "Jungle"), (10, 32, "BombsiteA"), (32, None, "BombsiteB")),
        "p2": spread((0, 10, "Jungle"), (10, None, "BombsiteA")),
        "p3": spread((0, 10, "Middle"), (10, None, "BombsiteA")),
        "p4": spread((0, None, "Catwalk")),
        "p5": spread((0, None, "Banana")),
    })
    rnd = round_of(run(table, monkeypatch))
    transition = rnd["transition"]
    assert transition["reason"] == "second_site"
    assert (transition["from"], transition["to"]) == ("A", "B")
    assert transition["tick"] == LIVE + 32 * HZ
    assert transition["players"] == ["p1"]
    assert transition["shared"] == 1
    execute_phase = next(phase for phase in rnd["phases"] if phase["kind"] == "execute")
    assert execute_phase["tick"] <= transition["tick"]
    titles = [phase["title"] for phase in rnd["phases"]]
    assert "转 B 点" in titles
    assert all(phase["kind"] in {"opening", "contact", "transition", "execute"}
               for phase in rnd["phases"])
    ticks = [phase["tick"] for phase in rnd["phases"]]
    assert ticks == sorted(ticks)
    assert all(rnd["live_tick"] <= tick <= rnd["end_tick"] for tick in ticks)


def test_side_crossing_without_entering_the_second_site(monkeypatch):
    table = Table()
    # Round 1 only exists to give the engine both bombsite anchors.
    table.add(1, {
        "p1": spread((0, None, "BombsiteA")),
        "p2": spread((0, 5, "BombsiteA"), (5, None, "BombsiteB")),
        "p3": spread((0, None, "BombsiteB")),
    }, live=LIVE, end=LIVE + 10 * HZ)
    second_live = LIVE + 5 * HZ
    table.add(2, {
        "p1": spread((0, 26, "Jungle"), (26, None, "Catwalk")),
        "p2": spread((0, 26, "Jungle"), (26, None, "Catwalk")),
        "p3": spread((0, 26, "Jungle"), (26, None, "Catwalk")),
        "p4": spread((0, None, "Middle")),
        "p5": spread((0, None, "Middle")),
    }, live=second_live, end=second_live + 50 * HZ)
    report = run(table, monkeypatch)
    rnd = round_of(report, 2)
    assert rnd["execute"] is None
    transition = rnd["transition"]
    assert transition["reason"] == "side_crossing"
    assert (transition["from"], transition["to"]) == ("A", "B")
    assert transition["players"] == ["p1", "p2", "p3"]
    assert transition["tick"] == second_live + 26 * HZ
    assert "回收转点" in rnd["label"]


def test_walking_out_of_the_opening_is_not_a_rotation(monkeypatch):
    table = Table()
    table.add(1, {
        "p1": spread((0, 5, "Jungle"), (5, None, "Catwalk")),
        "p2": spread((0, 5, "Jungle"), (5, None, "Catwalk")),
        "p3": spread((0, None, "Middle")),
        "p4": spread((0, None, "Middle")),
        "p5": spread((0, None, "Middle")),
    })
    rnd = round_of(run(table, monkeypatch))
    assert rnd["transition"] is None


# --- opponent independence and determinism ------------------------------------

BANNED = ("意图", "计划", "沟通", "知道", "应该", "失误", "不该", "故意", "判断错")


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def test_wording_never_claims_intent_comms_or_blame(monkeypatch):
    table = Table()
    table.add(1, {
        "p1": spread((0, 10, "Jungle"), (10, 32, "BombsiteA"), (32, None, "BombsiteB")),
        "p2": spread((0, 5, "Jungle"), (5, None, "BombsiteA")),
        "p3": spread((0, 7, "Middle"), (7, None, "BombsiteA")),
        "p4": spread((0, None, "Catwalk")),
        "p5": spread((0, None, "Banana")),
    })
    report = run(table, monkeypatch)
    claims = {"rounds": report["rounds"], "summary": report["summary"],
              "players": report["players"]}
    for text in _strings(claims):
        for word in BANNED:
            assert word not in text, f"unexpected wording {word!r} in {text!r}"
    # Anything the recording cannot settle is published as unclaimed, not as a claim.
    for item in report["unclaimed"]:
        assert item["reason"]
        assert item["label"] not in [p["label"] for rnd in report["rounds"]
                                     for p in rnd["patterns"]]


def test_opponent_positions_never_change_t_side_labels(monkeypatch):
    attackers = {
        "p1": spread((0, 10, "Jungle"), (10, None, "BombsiteA")),
        "p2": spread((0, 10, "Jungle"), (10, None, "BombsiteA")),
        "p3": spread((0, 10, "Middle"), (10, None, "BombsiteA")),
        "p4": spread((0, None, "Catwalk")),
        "p5": spread((0, None, "Banana")),
    }
    plain = Table()
    plain.add(1, attackers)
    watched = Table()
    watched.add(1, attackers, defenders={
        "c1": spread((0, None, "BombsiteB")),
        "c2": spread((0, None, "BombsiteB")),
        "c3": spread((0, 20, "BombsiteA"), (20, None, "BombsiteB")),
        "c4": spread((0, None, "Middle")),
        "c5": spread((0, 30, "Jungle"), (30, None, "Catwalk")),
    })
    first = round_of(run(plain, monkeypatch))
    second = round_of(run(watched, monkeypatch))

    # Defensive-shape entries (分区防守, 重防一侧, 补位与换防, 回防) read the CT side on
    # purpose, so only the attacking families have to be independent of it.
    attacking = {"进攻", "阵型", "转变"}

    def t_side(rnd):
        return {key: value for key, value in rnd.items()
                if key not in ("patterns", "label", "primary", "opening_label")},                [p for p in rnd["patterns"] if p["family"] in attacking]

    assert t_side(first) == t_side(second)
    assert [p["label"] for p in first["patterns"] if p["family"] in attacking] ==            [p["label"] for p in second["patterns"] if p["family"] in attacking]


def test_repeated_runs_are_identical(monkeypatch):
    table = Table()
    table.add(1, {
        "p1": spread((0, 10, "Jungle"), (10, 32, "BombsiteA"), (32, None, "BombsiteB")),
        "p2": spread((0, 10, "Jungle"), (10, None, "BombsiteA")),
        "p3": spread((0, 10, "Middle"), (10, None, "BombsiteA")),
        "p4": spread((0, None, "Catwalk")),
        "p5": spread((0, None, "Banana")),
    })
    monkeypatch.setattr(tactics, "_parse", table.parse)
    first = tactics.analyze("synthetic.dem", table.match())
    second = tactics.analyze("synthetic.dem", table.match())
    assert first == second


# --- missing and empty data ---------------------------------------------------

def test_zero_round_demo_returns_an_empty_report(monkeypatch):
    def explode(*_args, **_kwargs):
        raise AssertionError("no ticks should be parsed for an empty match")

    monkeypatch.setattr(tactics, "_parse", explode)
    report = tactics.analyze("empty.dem", {"map": "de_inferno", "rounds": [], "players": []})
    assert report["version"] == tactics.TACTICS_VERSION
    assert report["version"] >= 4      # economy arrived with version 4
    assert report["map"] == "de_inferno"
    assert report["rounds"] == [] and report["players"] == []
    assert report["summary"]["rounds"] == 0
    assert report["summary"]["executed_rounds"] == 0
    assert report["summary"]["entry_seconds_median"] is None


def test_round_without_live_tick_is_counted_not_crashed(monkeypatch):
    def explode(*_args, **_kwargs):
        raise AssertionError("a round without a live tick has no ticks to parse")

    monkeypatch.setattr(tactics, "_parse", explode)
    match = {"map": "de_mirage", "rounds": [{"number": 1, "live_tick": None, "end_tick": 5000},
                                            {"number": 2, "live_tick": 6000, "end_tick": 6000}],
             "players": []}
    report = tactics.analyze("missing.dem", match)
    assert report["rounds"] == []
    assert report["summary"]["unrecorded_rounds"] == 2


def test_round_without_frames_is_reported_as_no_data(monkeypatch):
    table = Table()
    table.add(1, {})
    rnd = round_of(run(table, monkeypatch))
    assert rnd["opening"] == "no_data"
    assert rnd["opening_label"]
    assert rnd["review"]
    assert rnd["execute"] is None and rnd["entry_seconds"] is None
    assert rnd["phases"] == []


def test_missing_place_names_are_reported_as_no_data(monkeypatch):
    table = Table()
    table.add(1, {"p1": spread((0, None, "?")), "p2": spread((0, None, "?"))})
    rnd = round_of(run(table, monkeypatch))
    assert rnd["opening"] == "no_data"
    assert rnd["patterns"] == []
    assert rnd["opening_label"] == "未判定"
    assert rnd["opening_zones_cn"] == []
    assert rnd["phases"][0]["kind"] == "opening"


def test_utility_sources_are_accepted_in_every_shape(monkeypatch):
    attackers = {
        "p1": spread((0, 20, "Jungle"), (20, None, "BombsiteA")),
        "p2": spread((0, 20, "Catwalk"), (20, None, "BombsiteA")),
        "p3": spread((0, 20, "Middle"), (20, None, "BombsiteA")),
        "p4": spread((0, None, "Middle")),
        "p5": spread((0, None, "Catwalk")),
    }
    event = {"round": 1, "tick": LIVE + 5 * HZ, "side": "T", "type": "smokegrenade",
             "action": "throw", "actor_id": "p1"}
    shapes = [
        None,
        lambda number: [event] if number == 1 else [],
        {1: [event]},
        [event],
        [],
    ]
    titles = []
    for shape in shapes:
        table = Table()
        table.add(1, attackers)
        report = run(table, monkeypatch, effects=shape)
        rnd = round_of(report)
        titles.append([item["title"] for item in rnd["player_evidence"]])
        assert rnd["opening"] == "default"
    assert titles[0] == titles[4]          # "no data" and "no events" behave alike
    assert all("使用道具" in titles[index] for index in (1, 2, 3))


# --- backward compatible shape ------------------------------------------------

def test_round_payload_keeps_version_one_fields(monkeypatch):
    table = Table()
    table.add(1, {
        "p1": spread((0, 8, "Jungle"), (8, None, "BombsiteA")),
        "p2": spread((0, 20, "Middle"), (20, None, "BombsiteA")),
        "p3": spread((0, 21, "Middle"), (21, None, "BombsiteA")),
        "p4": spread((0, None, "Catwalk")),
        "p5": spread((0, None, "Banana")),
    })
    report = run(table, monkeypatch)
    assert set(report) >= {"map", "rounds", "players", "summary", "version"}
    rnd = report["rounds"][0]
    assert set(rnd) >= {"number", "live_tick", "end_tick", "winner_side", "opening", "opening_zones",
                        "opening_label", "opening_zones_cn", "execute", "entries", "notes",
                        "split_gap", "transition", "entry_seconds", "label", "review",
                        "phases", "player_evidence"}
    execute = rnd["execute"]
    assert set(execute) >= {"site", "tick", "players", "count", "lanes", "entries"}
    assert set(execute["entries"][0]) == {"pid", "tick", "lane", "delay"}
    assert set(report["summary"]) >= {"opening", "rounds", "executed_rounds", "split_rounds",
                                      "split_gap_median", "rotations", "entry_seconds_median",
                                      "site_mix"}


# --- real recording -----------------------------------------------------------

def _cologne_demo():
    root = os.getenv("ROUNDMIND_TEST_COLOGNE")
    if not root:
        return None
    demo = Path(root) / "furia-vs-falcons-m3-inferno.dem"
    return demo if demo.is_file() else None


@pytest.mark.skipif(_cologne_demo() is None, reason="Cologne sample demo is not available")
def test_real_inferno_demo_report_is_structured_and_deterministic():
    from collector.demo import parse_demo

    demo = _cologne_demo()
    match = parse_demo(demo)
    first = tactics.analyze(demo, match)
    second = tactics.analyze(demo, match)
    assert first == second
    assert first["version"] == tactics.TACTICS_VERSION
    assert first["map"] == "de_inferno"
    assert len(first["rounds"]) == len(match["rounds"])

    for rnd in first["rounds"]:
        assert rnd["opening"] in tactics.OPENING_CN
        assert rnd["opening_label"] and rnd["review"]
        assert len(rnd["opening_zones"]) == len(rnd["opening_zones_cn"])
        assert not any(place.endswith("Spawn") for place in rnd["opening_zones"])
        previous = None
        for phase in rnd["phases"]:
            assert phase["kind"] in {"opening", "contact", "transition", "execute"}
            assert rnd["live_tick"] <= phase["tick"] <= rnd["end_tick"]
            assert phase["title"] and phase["evidence"]
            if previous is not None:
                assert phase["tick"] >= previous
            previous = phase["tick"]
        if rnd["execute"]:
            assert rnd["execute"]["count"] >= 3
            assert rnd["execute"]["site"] in {"A", "B"}
            for entry in rnd["execute"]["entries"]:
                assert entry["delay"] >= 0
                assert rnd["live_tick"] <= entry["tick"] <= rnd["end_tick"]
        if rnd["transition"]:
            assert rnd["transition"]["players"]
            assert rnd["live_tick"] <= rnd["transition"]["tick"] <= rnd["end_tick"]
        assert len(rnd["player_evidence"]) <= tactics.MAX_EVIDENCE
        for item in rnd["player_evidence"]:
            assert item["pid"] in {str(p["id"]) for p in match["players"]}
            assert rnd["live_tick"] <= item["tick"] <= rnd["end_tick"]
