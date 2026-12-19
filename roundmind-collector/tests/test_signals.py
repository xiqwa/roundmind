"""Standalone tests for the out-of-book signals in `collector/tactic_patterns.py`.

The signals are recording-only observations the project's 14-entry tactic book
has no row for. They are exercised here without tactics.py, the service or any
Demo file: the tests build a small tick table, call `signals_for` directly and
check the exact payload contract the report page consumes.
"""
import pytest

from collector import tactic_patterns

HZ = 64
STEP = HZ // 2
LIVE = 1000
END = LIVE + 40 * HZ
OPENING_END = LIVE + 25 * HZ

# Two bombsite anchors split the map in halves; T spawn sits clearly in the A
# half, Jungle is deep in T territory, Connector is a defensive spot next to A.
ANCHORS = {"A": (-2500.0, 0.0), "B": (2500.0, 0.0)}
COORDS = {
    "TSpawn": (-1600, -2600),
    "Jungle": (-1800, -2200),
    "Connector": (-2000, -700),
    "BombsiteA": (-2500, 0),
    "Middle": (0, 0),
    "Catwalk": (1800, 0),
    "Banana": (1200, 800),
    "BombsiteB": (2500, 0),
    "CTSpawn": (2000, 2500),
}

T_PLAYERS = {
    "p1": [(0, None, "TSpawn")],
    "p2": [(0, None, "TSpawn")],
    "p3": [(0, None, "TSpawn")],
    "p4": [(0, None, "TSpawn")],
    "p5": [(0, None, "TSpawn")],
}


def _place(segments, seconds):
    last = segments[-1][2]
    for start, stop, place in segments:
        if seconds >= start and (stop is None or seconds < stop):
            return place
    return last


def build(attackers=None, defenders=None, live=LIVE, end=END):
    """Tick table in the same shape tactics.py passes to `signals_for`."""
    ticks, order = {}, []
    for tick in range(live, end + 1, STEP):
        seconds = (tick - live) / HZ
        frame = {}
        for pid, segments in (T_PLAYERS if attackers is None else attackers).items():
            place = _place(segments, seconds)
            x, y = COORDS[place]
            frame[pid] = ("T", float(x), float(y), 100, place)
        for pid, segments in (defenders or {}).items():
            place = _place(segments, seconds)
            x, y = COORDS.get(place, (0, 400))
            frame[pid] = ("CT", float(x), float(y), 100, place)
        ticks[tick] = frame
        order.append(tick)
    return ticks, order


def execute(site="A", seconds=22.0, lanes=None, count=None, players=None, tick=None):
    lanes = {"连接": ["p1", "p2", "p3"]} if lanes is None else lanes
    players = [pid for pids in lanes.values() for pid in pids] if players is None else players
    count = len(players) if count is None else count
    tick = LIVE + int(round(seconds * HZ)) if tick is None else tick
    return {"site": site, "tick": tick, "count": count, "lanes": lanes,
            "players": players, "source": "entry_cluster"}


def facts(entry=None, first_contact=None, entry_seconds=None):
    return {"execute": entry, "first_contact": first_contact,
            "entry_seconds": entry_seconds}


def run(entry=None, first_contact=None, entry_seconds=None, attackers=None,
        defenders=None, anchors=ANCHORS, opening_end=OPENING_END):
    ticks, order = build(attackers, defenders)
    return tactic_patterns.signals_for(
        facts(entry, first_contact, entry_seconds), ticks, order, LIVE, opening_end, anchors, None)


# --- 快速进点 ----------------------------------------------------------------

def test_fast_single_lane_a_emits_the_fast_fact():
    signals = run(entry=execute(site="A", seconds=22.0), first_contact=LIVE + 22 * HZ,
                  entry_seconds=22.0)
    assert [signal["label"] for signal in signals] == ["快速进点"]
    signal = signals[0]
    assert signal["kind"] == "out_of_book"
    assert signal["tick"] == LIVE + 22 * HZ
    assert signal["players"] == ["p1", "p2", "p3"]
    assert signal["evidence"] == "第 22 秒 3 人沿 连接 进入 A 点，单路快节奏"


def test_fast_entry_on_b_is_left_to_the_book():
    # The 14-entry book already ships 单路快 B; the signal must not duplicate it.
    signals = run(entry=execute(site="B", seconds=21.0), entry_seconds=21.0)
    assert signals == []


def test_fast_entry_too_slow_is_not_reported():
    signals = run(entry=execute(site="A", seconds=30.0), entry_seconds=30.0)
    assert signals == []


def test_fast_entry_with_two_players_is_not_reported():
    lanes = {"连接": ["p1", "p2"]}
    signals = run(entry=execute(site="A", lanes=lanes, count=2), entry_seconds=22.0)
    assert signals == []


def test_fast_entry_needs_one_recorded_lane():
    two_lanes = {"连接": ["p1", "p2"], "丛林": ["p3"]}
    assert run(entry=execute(site="A", lanes=two_lanes), entry_seconds=22.0) == []
    unknown = {"?": ["p1", "p2", "p3"]}
    assert run(entry=execute(site="A", lanes=unknown), entry_seconds=22.0) == []
    spawn = {"TSpawn": ["p1", "p2", "p3"]}
    assert run(entry=execute(site="A", lanes=spawn), entry_seconds=22.0) == []


def test_fast_entry_ignores_spawn_labels_when_a_real_lane_remains():
    lanes = {"?": ["p1"], "连接": ["p2", "p3"]}
    signals = run(entry=execute(site="A", lanes=lanes), entry_seconds=22.0)
    assert [signal["label"] for signal in signals] == ["快速进点"]
    assert signals[0]["players"] == ["p1", "p2", "p3"]


def test_fast_entry_without_timing_or_entry_is_not_guessed():
    entry = execute(site="A")
    entry.pop("tick")
    assert run(entry=entry, entry_seconds=None) == []


# --- 前压 --------------------------------------------------------------------

def test_ct_push_before_contact_emits():
    defenders = {"c1": [(0, None, "Jungle")],
                 "c2": [(0, 6, "CTSpawn"), (6, None, "Jungle")]}
    signals = run(defenders=defenders)
    assert [signal["label"] for signal in signals] == ["前压"]
    signal = signals[0]
    assert signal["kind"] == "out_of_book"
    assert signal["tick"] == LIVE + 6 * HZ
    assert signal["players"] == ["c1", "c2"]
    assert signal["evidence"] == "第 6 秒 2 名 CT 出现在 T 侧（Jungle），接触尚未发生"


def test_ct_push_before_a_late_contact_is_still_reported():
    defenders = {"c1": [(0, None, "Jungle")], "c2": [(0, None, "Jungle")]}
    signals = run(defenders=defenders, first_contact=LIVE + 30 * HZ)
    assert [signal["label"] for signal in signals] == ["前压"]
    assert signal_tick(signals) < LIVE + 30 * HZ


def test_ct_staying_home_is_not_a_push():
    at_spawn = {"c1": [(0, None, "CTSpawn")], "c2": [(0, None, "CTSpawn")]}
    assert run(defenders=at_spawn) == []
    # Holding the bombsite area is defending, not pushing out towards T spawn.
    holding = {"c1": [(0, None, "Connector")], "c2": [(0, None, "Connector")]}
    assert run(defenders=holding) == []


def test_ct_push_with_one_player_is_not_reported():
    assert run(defenders={"c1": [(0, None, "Jungle")]}) == []


def test_ct_push_without_anchors_is_not_guessed():
    defenders = {"c1": [(0, None, "Jungle")], "c2": [(0, None, "Jungle")]}
    assert run(defenders=defenders, anchors=None) == []
    assert run(defenders=defenders, anchors={}) == []


def test_ct_push_after_contact_is_not_reported():
    defenders = {"c1": [(0, 10, "CTSpawn"), (10, None, "Jungle")],
                 "c2": [(0, 10, "CTSpawn"), (10, None, "Jungle")]}
    assert run(defenders=defenders, first_contact=LIVE + 5 * HZ) == []


def test_ct_push_after_the_opening_without_contact_is_not_reported():
    defenders = {"c1": [(0, 30, "CTSpawn"), (30, None, "Jungle")],
                 "c2": [(0, 30, "CTSpawn"), (30, None, "Jungle")]}
    assert run(defenders=defenders, first_contact=None) == []


def test_ct_push_without_recorded_attackers_emits_nothing():
    # No T frame means there is no spawn side to measure "T 侧" against.
    defenders = {"c1": [(0, None, "Jungle")], "c2": [(0, None, "Jungle")]}
    ticks, order = build(attackers={}, defenders=defenders)
    assert tactic_patterns.signals_for(facts(), ticks, order, LIVE, OPENING_END,
                                       ANCHORS, None) == []


# --- contract, wording and determinism ---------------------------------------

BANNED = ("意图", "计划", "沟通", "知道", "应该", "失误", "不该", "故意", "判断错")


def signal_tick(signals):
    return signals[0]["tick"]


def test_payload_contract_and_order():
    defenders = {"c1": [(0, None, "Jungle")], "c2": [(0, None, "Jungle")]}
    signals = run(entry=execute(site="A", seconds=22.0), first_contact=LIVE + 22 * HZ,
                  entry_seconds=22.0, defenders=defenders)
    assert [signal["label"] for signal in signals] == ["前压", "快速进点"]
    ticks = [signal["tick"] for signal in signals]
    assert ticks == sorted(ticks)
    for signal in signals:
        assert set(signal) == {"label", "kind", "tick", "evidence", "players"}
        assert signal["kind"] == "out_of_book"
        assert signal["label"] in tactic_patterns.SIGNAL_LABELS
        assert isinstance(signal["tick"], int)
        assert signal["players"] == sorted(signal["players"])


def test_wording_stays_recording_only():
    defenders = {"c1": [(0, None, "Jungle")], "c2": [(0, None, "Jungle")]}
    signals = run(entry=execute(site="A", seconds=22.0), first_contact=LIVE + 22 * HZ,
                  entry_seconds=22.0, defenders=defenders)
    assert len(signals) == 2
    for signal in signals:
        for text in (signal["label"], signal["evidence"]):
            for word in BANNED:
                assert word not in text, f"unexpected wording {word!r} in {text!r}"


def test_repeated_calls_are_identical():
    defenders = {"c1": [(0, None, "Jungle")],
                 "c2": [(0, 4, "CTSpawn"), (4, None, "Jungle")]}
    first = run(entry=execute(site="A", seconds=22.0), first_contact=LIVE + 22 * HZ,
                entry_seconds=22.0, defenders=defenders)
    second = run(entry=execute(site="A", seconds=22.0), first_contact=LIVE + 22 * HZ,
                 entry_seconds=22.0, defenders=defenders)
    assert first == second
    assert first


def test_empty_and_malformed_inputs_emit_nothing():
    ticks, order = build()
    assert tactic_patterns.signals_for({}, {}, [], LIVE, OPENING_END, ANCHORS, None) == []
    assert tactic_patterns.signals_for(None, ticks, order, None, OPENING_END, ANCHORS, None) == []
    assert tactic_patterns.signals_for({}, {}, order, LIVE, OPENING_END, ANCHORS, None) == []
    # Place names missing everywhere: no lane, no spawn side, no signal.
    broken = {tick: {"p1": ("CT", 0.0, 0.0, 100, "?")} for tick in order}
    assert tactic_patterns.signals_for(facts(), broken, order, LIVE, OPENING_END,
                                       ANCHORS, None) == []
