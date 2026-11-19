from pathlib import Path
import runpy
import unittest

from projectiles import add_tracks


parser = runpy.run_path(str(Path(__file__).with_name("parse-demo.py")))


class LandingTests(unittest.TestCase):
    def test_round_boundaries_with_incremented_end_counter(self):
        tables = {
            "round_start": [
                {"tick": 100, "round": 1, "is_warmup_period": False},
                {"tick": 200, "round": 2, "is_warmup_period": False},
            ],
            "round_freeze_end": [
                {"tick": 120, "is_warmup_period": False},
                {"tick": 220, "is_warmup_period": False},
            ],
            "round_end": [
                {"tick": 190, "round": 2, "winner": "T", "is_warmup_period": False},
                {"tick": 290, "round": 3, "winner": "CT", "is_warmup_period": False},
            ],
        }
        rounds = parser["make_rounds"](tables)
        self.assertEqual(
            [(r["number"], r["start"], r["live"], r["end"], r["winner"]) for r in rounds],
            [(1, 100, 120, 190, "T"), (2, 200, 220, 290, "CT")],
        )

    def test_landing_coordinates_and_event_boundaries(self):
        rounds = [
            {"start": 100, "end": 190, "landings": []},
            {"start": 200, "end": 290, "landings": []},
        ]
        airburst = {"tick": 190, "x": 0.0, "y": -20.25, "z": 673.125, "is_warmup_period": False}
        tables = {
            "flashbang_detonate": [
                {**airburst, "tick": 201, "x": float("nan")},
                airburst,
                {**airburst, "tick": 191},
                {**airburst, "tick": 199},
            ],
            "smokegrenade_detonate": [
                {**airburst, "tick": 200, "z": 42.0},
                {**airburst, "tick": 160, "is_warmup_period": True},
            ],
            "hegrenade_detonate": [{**airburst, "z": 8.0}],
            "inferno_startburn": [{**airburst, "z": None}],
        }
        parser["add_landings"](rounds, [100, 200], tables)
        self.assertEqual(rounds[0]["landings"], [
            {"tick": 190, "kind": "flash", "position": [0.0, -20.25, 673.125]},
            {"tick": 190, "kind": "he", "position": [0.0, -20.25, 8.0]},
        ])
        self.assertEqual(rounds[1]["landings"], [
            {"tick": 200, "kind": "smoke", "position": [0.0, -20.25, 42.0]},
        ])

    def test_actions_keep_only_observed_firearm_shots(self):
        row = {"tick": 115, "user_steamid": "42", "is_warmup_period": False,
               "user_X": 0, "user_Y": 10, "user_Z": 300.25}
        tables = {
            "weapon_fire": [
                {**row, "weapon": "weapon_ak47"},
                {**row, "weapon": "weapon_flashbang"},
                {**row, "weapon": "weapon_awp", "is_warmup_period": True},
            ],
            "weapon_reload": [{**row, "tick": 120}],
            "player_footstep": [{**row, "tick": 125, "user_Z": None}],
        }
        actual = parser["action_ticks"]([{"start": 100, "end": 130}], [100], tables)
        self.assertEqual(actual, {
            115: [(0, "42", "fire", "ak47", [0, 10, 300.25])],
            120: [(0, "42", "reload", None, [0, 10, 300.25])],
            125: [(0, "42", "step", None, None)],
        })

    def test_projectiles_preserve_height_and_stop_on_recorded_detonation(self):
        rounds = [{"start": 100, "end": 200}]
        samples = [
            (tick, "CSmokeGrenadeProjectile", 21, 42, tick - 110, 0, 140 - tick)
            for tick in range(110, 120)
        ]
        samples.extend([(tick, "CSmokeGrenadeProjectile", 21, 42, tick - 121, 0, 17)
                        for tick in range(121, 128)])
        add_tracks(rounds, [100], samples, {(0, "smoke", 21): [116]})
        self.assertEqual(rounds[0]["tracks"], [
            ["smoke", [[110, 0, 0, 30], [114, 4, 0, 26], [116, 6, 0, 24]]],
            ["smoke", [[121, 0, 0, 17], [125, 4, 0, 17], [127, 6, 0, 17]]],
        ])


if __name__ == "__main__":
    unittest.main()
