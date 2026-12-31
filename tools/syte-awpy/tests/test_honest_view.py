"""Honest-view rules: visibility, radar delay, memory expiry."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from syte_awpy_encoder import HonestView, PlayerTick, RADAR_DELAY_TICKS


def always_visible(a, b):
    return True


def never_visible(a, b):
    return False


def players(enemy_x=100.0):
    return [
        PlayerTick("me", 3, 0, 0, 0),
        PlayerTick("mate", 3, 10, 0, 0),
        PlayerTick("foe", 2, enemy_x, 0, 0, health=37, armor=50),
    ]


def test_visible_enemy_position_known_without_health():
    view = HonestView("me", always_visible)
    out = view.update(1000, players())["foe"]
    assert out["visible"] and out["known"]
    assert out["pos"] == (100.0, 0, 0)
    assert "health" not in out and "armor" not in out


def test_hidden_enemy_unknown():
    view = HonestView("me", never_visible)
    out = view.update(1000, players())["foe"]
    assert not out["known"] and out["pos"] is None


def test_memory_expires_after_10_seconds():
    state = {"visible": True}
    view = HonestView("me", lambda a, b: state["visible"])
    view.update(0, players())
    state["visible"] = False
    assert view.update(64 * 9, players())["foe"]["known"]
    assert not view.update(64 * 11, players())["foe"]["known"]


def test_radar_needs_24_tick_teammate_streak():
    # Focal player sees nothing; teammate sight is simulated by making
    # only rays starting at the teammate's eye position succeed.
    def mate_only(a, b):
        return a[0] == 10

    view = HonestView("me", mate_only)
    for tick in range(RADAR_DELAY_TICKS - 1):
        out = view.update(tick, players())["foe"]
    assert not out["on_radar"]
    out = view.update(RADAR_DELAY_TICKS - 1, players())["foe"]
    assert out["on_radar"] and out["known"] and not out["visible"]
