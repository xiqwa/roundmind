"""CS2 demo -> structured tactical analysis.

The heavy lifting (demo parsing) is done by awpy.  This module turns the raw
event tables into coach-friendly metrics and evidence-backed findings.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd
from awpy import Demo
from awpy.data import map_data, radar_path
from PIL import Image, ImageDraw, ImageFilter

GUNS_EXCLUDE = {
    "weapon_knife", "weapon_knife_t", "weapon_taser", "weapon_c4",
    "weapon_hegrenade", "weapon_flashbang", "weapon_smokegrenade",
    "weapon_molotov", "weapon_incgrenade", "weapon_decoy",
}
RIFLES = {
    "weapon_ak47", "weapon_m4a1", "weapon_m4a1_silencer", "weapon_m4a1_silencer_off",
    "weapon_aug", "weapon_sg556", "weapon_galilar", "weapon_famas",
}
SNIPERS = {"weapon_awp", "weapon_ssg08", "weapon_scar20", "weapon_g3sg1"}
PISTOLS = {
    "weapon_glock", "weapon_usp_silencer", "weapon_hkp2000", "weapon_p250",
    "weapon_deagle", "weapon_fiveseven", "weapon_tec9", "weapon_cz75a",
    "weapon_elite", "weapon_revolver",
}
UTIL_DAMAGE = {"hegrenade", "inferno", "molotov"}

CATEGORY_ORDER = ["战术", "枪法", "选位", "道具", "经济", "配合"]


def _clean_name(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and math.isnan(value):
        return ""
    return str(value).strip()


def _safe_slug(name: str) -> str:
    ascii_part = re.sub(r"[^A-Za-z0-9_.-]+", "_", name).strip("_")
    digest = hashlib.md5(name.encode("utf-8", "replace")).hexdigest()[:8]
    return (ascii_part[:40] + "_" if ascii_part else "") + digest


def _f(value: Any, default: float = 0.0) -> float:
    try:
        if value is None:
            return default
        v = float(value)
        if math.isnan(v) or math.isinf(v):
            return default
        return v
    except (TypeError, ValueError):
        return default


def _i(value: Any, default: int = 0) -> int:
    try:
        if value is None:
            return default
        return int(value)
    except (TypeError, ValueError):
        return default


def _angle_between(a: np.ndarray, b: np.ndarray) -> float:
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    if na < 1e-6 or nb < 1e-6:
        return 0.0
    c = float(np.clip(np.dot(a, b) / (na * nb), -1.0, 1.0))
    return math.degrees(math.acos(c))


def _dir_from_angles(yaw: float, pitch: float) -> np.ndarray:
    y, p = math.radians(yaw), math.radians(pitch)
    return np.array([math.cos(p) * math.cos(y),
                     math.cos(p) * math.sin(y),
                     -math.sin(p)], dtype=float)


def _fmt_time(seconds: float) -> str:
    seconds = max(0, int(round(seconds)))
    return f"{seconds // 60}:{seconds % 60:02d}"


def _records_df(records: list[dict]) -> pd.DataFrame:
    """DataFrame from polars rows while keeping 17-digit Steam IDs exact."""
    df = pd.DataFrame(records)
    for col in ("steamid", "attacker_steamid", "victim_steamid", "assister_steamid"):
        if col in df.columns and records:
            df[col] = pd.array(
                [None if r.get(col) is None else int(r[col]) for r in records],
                dtype="Int64",
            )
    return df


def _buy_label(value: str) -> str:
    return {
        "pistol": "手枪局",
        "eco": "纯E",
        "semi": "半起",
        "force": "强起",
        "full": "全起",
        "unknown": "未知",
    }.get(str(value), str(value))


@dataclass
class TeamInfo:
    key: str
    name: str
    start_side: str
    players: list[dict] = field(default_factory=list)


class DemoAnalyzer:
    def __init__(self, path: str, *, out_dir: str | None = None):
        self.path = os.path.abspath(path)
        self.out_dir = out_dir or os.path.join(os.path.dirname(self.path), "..", "out")
        self.demo = Demo(self.path)
        self.demo.load(
            "rounds", "kills", "damages", "shots", "stats", "players",
            "round_economy", "bomb", "grenades", "blinds", "smokes", "fires",
            "item_events",
        )
        self.map_name = _clean_name(self.demo.header.get("map_name")) or "unknown"
        self.tick_rate = float(self.demo.tick_rate or 64)
        self.roster = [p for p in self.demo.players.to_dicts() if _i(p.get("steamid")) != 0]
        self.slot_to_steamid = {
            idx: _i(p.get("steamid"))
            for idx, p in enumerate(self.demo.players.to_dicts())
            if _i(p.get("steamid")) != 0
        }
        self.steamid_to_name = {_i(p["steamid"]): _clean_name(p.get("name")) for p in self.roster}
        self._load_tables()
        self._build_rounds()
        self._build_teams()
        self._build_zones()
        self._prepare_snapshots()
        self._prepare_kills()
        self._prepare_shots()
        self._prepare_utility()
        self._prepare_economy()

    # ------------------------------------------------------------------ tables
    def _load_tables(self) -> None:
        d = self.demo

        def frame(name: str) -> pd.DataFrame:
            # to_dicts keeps 17-digit Steam IDs exact; to_pandas turns nullable
            # integer columns into float64 and silently rounds the last digits.
            return _records_df(getattr(d, name).to_dicts())

        self.rounds = frame("rounds")
        self.rounds = self.rounds[~self.rounds["is_knife_round"].fillna(False)].reset_index(drop=True)
        self.rounds["round_num"] = self.rounds["round_num"].astype(int)
        # A demo can end mid-round; keep the round but give freeze/end sane bounds.
        self.rounds["freeze_end_tick"] = self.rounds["freeze_end_tick"].fillna(
            self.rounds["start_tick"] + int(15 * (self.demo.tick_rate or 64))
        )
        self.rounds["official_end_tick"] = self.rounds["official_end_tick"].fillna(self.rounds["end_tick"])
        self.rounds["end_tick"] = self.rounds["end_tick"].fillna(self.rounds["official_end_tick"])
        self.kills = frame("kills")
        self.damages = frame("damages")
        self.damages = self.damages[self.damages["attacker_steamid"].notna()].copy()
        self.shots = frame("shots")
        self.player_stats = frame("stats")
        self.economy = frame("round_economy")
        self.bomb = frame("bomb")
        self.blinds = frame("blinds")
        self.item_events = frame("item_events")
        self.grenades = frame("grenades")
        self.smokes = frame("smokes")
        self.fires = frame("fires")
        for df in (self.kills, self.damages, self.shots, self.blinds):
            for col in ("attacker_steamid", "victim_steamid", "steamid"):
                if col in df.columns:
                    # Steam IDs are 17 digits; float64 would round the last digits.
                    df[col] = df[col].map(lambda v: int(v) if pd.notna(v) else None)
        self.kills["tick"] = self.kills["tick"].astype(int)
        self.damages["tick"] = self.damages["tick"].astype(int)
        self.shots["tick"] = self.shots["tick"].astype(int)
        self.blinds["tick"] = self.blinds["tick"].astype(int)

    def _round_for_tick(self, ticks: pd.Series | np.ndarray) -> np.ndarray:
        starts = self.rounds["start_tick"].to_numpy()
        idx = np.searchsorted(starts, np.asarray(ticks), side="right") - 1
        idx = np.clip(idx, 0, len(self.rounds) - 1)
        return self.rounds["round_num"].to_numpy()[idx]

    def _build_rounds(self) -> None:
        self.rounds["winner_side"] = self.rounds["winner_side"].astype(str)
        self.rounds["round_seconds"] = (
            (self.rounds["official_end_tick"] - self.rounds["start_tick"]) / self.tick_rate
        )
        self.kills["round_num"] = self._round_for_tick(self.kills["tick"])
        self.damages["round_num"] = self._round_for_tick(self.damages["tick"])
        self.shots["round_num"] = self._round_for_tick(self.shots["tick"])
        self.blinds["round_num"] = self._round_for_tick(self.blinds["tick"])
        self.bomb["round_num"] = self._round_for_tick(self.bomb["tick"])
        for df in (self.kills, self.damages, self.shots, self.blinds):
            df.sort_values("tick", inplace=True)
            df.reset_index(drop=True, inplace=True)

    def _build_teams(self) -> None:
        first = self.rounds.iloc[0]
        probe_tick = max(int(first["start_tick"]) + 32, 1)
        snap = _records_df(self.demo.snapshots(ticks=[probe_tick]).to_dicts())
        side_by_sid = {_i(r.steamid): str(r.side) for r in snap.itertuples()}
        t_start = [s for s, side in side_by_sid.items() if side == "terrorist"]
        ct_start = [s for s, side in side_by_sid.items() if side == "counter-terrorist"]
        self.team_of: dict[int, str] = {}
        for sid in t_start:
            self.team_of[sid] = "A"
        for sid in ct_start:
            self.team_of[sid] = "B"
        # Fallback: first five in roster are T, next five CT (Valve demos order).
        if len(self.team_of) < 2:
            for i, p in enumerate(self.roster):
                self.team_of[_i(p["steamid"])] = "A" if i < 5 else "B"

        clan_by_sid = {_i(p["steamid"]): _clean_name(p.get("team_clan_name")) for p in self.roster}
        clans_a = Counter(clan_by_sid.get(s, "") for s in self.team_of if self.team_of[s] == "A")
        clans_b = Counter(clan_by_sid.get(s, "") for s in self.team_of if self.team_of[s] == "B")
        name_a = clans_a.most_common(1)[0][0] if clans_a else ""
        name_b = clans_b.most_common(1)[0][0] if clans_b else ""
        if not name_a:
            name_a = "T方(开局)"
        if not name_b:
            name_b = "CT方(开局)"
        if name_a == name_b:
            name_a, name_b = "队伍A", "队伍B"

        self.teams = {
            "A": TeamInfo("A", name_a, "terrorist"),
            "B": TeamInfo("B", name_b, "counter-terrorist"),
        }
        # Sides per round, probed at the end of freeze time.
        freeze_ticks = [max(int(r["start_tick"]) + 32, 1) for r in self.rounds.to_dict("records")]
        snap = _records_df(self.demo.snapshots(ticks=freeze_ticks).to_dicts())
        snap["probe_tick"] = snap["tick"]
        rep_a = next((s for s, t in self.team_of.items() if t == "A"), None)
        rep_b = next((s for s, t in self.team_of.items() if t == "B"), None)
        self.round_side: dict[int, dict[str, str]] = {}
        for r, tick in zip(self.rounds.to_dict("records"), freeze_ticks):
            frame = snap[snap["tick"] == tick]
            a_side = frame.loc[frame["steamid"] == rep_a, "side"]
            b_side = frame.loc[frame["steamid"] == rep_b, "side"]
            if len(a_side):
                a = str(a_side.iloc[0])
                b = "counter-terrorist" if a == "terrorist" else "terrorist"
            elif len(b_side):
                b = str(b_side.iloc[0])
                a = "counter-terrorist" if b == "terrorist" else "terrorist"
            else:
                a = "terrorist" if int(r["round_num"]) <= 12 else "counter-terrorist"
                b = "counter-terrorist" if a == "terrorist" else "terrorist"
            self.round_side[int(r["round_num"])] = {"A": a, "B": b}

        self.score = {"A": 0, "B": 0}
        for r in self.rounds.to_dict("records"):
            rn = int(r["round_num"])
            sides = self.round_side[rn]
            winner_side = str(r["winner_side"])
            winner_team = "A" if sides["A"] == winner_side else "B"
            self.score[winner_team] += 1

        self.player_team = {
            _i(p["steamid"]): self.team_of.get(_i(p["steamid"]), "A") for p in self.roster
        }
        self.team_names = {k: v.name for k, v in self.teams.items()}

    def _build_zones(self) -> None:
        md = map_data().get(self.map_name, {})
        self.map_meta = md
        self.radar_path = str(radar_path(self.map_name))
        self.site_centers: dict[str, tuple[float, float]] = {}
        plants = self.bomb[self.bomb["event"] == "finish_plant"]
        for site, grp in plants.groupby("bombsite"):
            if str(site) in {"A", "B"} and len(grp):
                self.site_centers[str(site)] = (float(grp["x"].median()), float(grp["y"].median()))
        # If a site was never planted, use the map's radar centre offset as a weak anchor.
        for site in ("A", "B"):
            if site not in self.site_centers:
                px, py = self.world_to_radar(0, 0)
                self.site_centers[site] = (0.0, 0.0)
        first_round = int(self.rounds.iloc[0]["round_num"])
        r0 = self.rounds[self.rounds["round_num"] == first_round].iloc[0]
        probe = max(int(r0["start_tick"]) + 64, 1)
        snap = _records_df(self.demo.snapshots(ticks=[probe]).to_dicts())
        t_spawn = snap[snap["side"] == "terrorist"]
        ct_spawn = snap[snap["side"] == "counter-terrorist"]
        self.spawns: dict[str, tuple[float, float]] = {}
        if len(t_spawn):
            self.spawns["T出生点"] = (float(t_spawn["x"].median()), float(t_spawn["y"].median()))
        if len(ct_spawn):
            self.spawns["CT出生点"] = (float(ct_spawn["x"].median()), float(ct_spawn["y"].median()))

    def world_to_radar(self, x: float, y: float) -> tuple[float, float]:
        meta = self.map_meta
        scale = _f(meta.get("scale"), 5.0) or 5.0
        return ((x - _f(meta.get("pos_x"))) / scale, (_f(meta.get("pos_y")) - y) / scale)

    def zone_of(self, x: float, y: float) -> str:
        best, best_d = "中路/其他", 1e18
        for site, (sx, sy) in self.site_centers.items():
            d = math.hypot(x - sx, y - sy)
            if d < best_d:
                best, best_d = f"{site}包点", d
        if best_d <= 900:
            return best
        for name, (sx, sy) in self.spawns.items():
            d = math.hypot(x - sx, y - sy)
            if d < best_d:
                best, best_d = name, d
        if best_d <= 700:
            return best
        return "中路/其他"

    # --------------------------------------------------------------- snapshots
    def _prepare_snapshots(self) -> None:
        snap = _records_df(self.demo.snapshots(seconds=1).to_dicts())
        snap = snap[snap["steamid"].isin(self.team_of.keys())].copy()
        snap["round_num"] = self._round_for_tick(snap["tick"])
        snap = snap.merge(
            self.rounds[["round_num", "start_tick", "freeze_end_tick", "end_tick"]],
            on="round_num", how="left",
        )
        snap = snap[(snap["tick"] >= snap["start_tick"]) & (snap["tick"] <= snap["end_tick"])]
        snap["alive"] = snap["health"].fillna(0) > 0
        snap["team"] = snap["steamid"].map(self.team_of)
        snap["team_name"] = snap["team"].map(self.team_names)
        snap["side"] = snap["side"].astype(str)
        snap["elapsed"] = (snap["tick"] - snap["freeze_end_tick"]) / self.tick_rate
        snap["zone"] = [self.zone_of(x, y) for x, y in zip(snap["x"], snap["y"])]
        snap["nearest_teammate"] = np.nan
        snap["centroid_dist"] = np.nan
        alive = snap[snap["alive"]].copy()
        keys = ["round_num", "tick", "team"]
        for _, g in alive.groupby(keys, sort=False):
            pts = g[["x", "y"]].to_numpy(dtype=float)
            if len(pts) < 2:
                continue
            d = np.sqrt(((pts[:, None, :] - pts[None, :, :]) ** 2).sum(axis=2))
            np.fill_diagonal(d, np.inf)
            nearest = d.min(axis=1)
            centroid = pts.mean(axis=0)
            cdist = np.sqrt(((pts - centroid) ** 2).sum(axis=1))
            snap.loc[g.index, "nearest_teammate"] = nearest
            snap.loc[g.index, "centroid_dist"] = cdist
        self.snap = snap
        self.alive_snap = snap[snap["alive"]].copy()

    def _snapshot_near(self, round_num: int, tick: int, *, before: bool = True) -> pd.DataFrame:
        df = self.snap[self.snap["round_num"] == round_num]
        if before:
            df = df[df["tick"] <= tick]
            if df.empty:
                return df
            last = df["tick"].max()
            return df[df["tick"] == last]
        df = df[df["tick"] >= tick]
        if df.empty:
            return df
        first = df["tick"].min()
        return df[df["tick"] == first]

    # ------------------------------------------------------------------- kills
    def _prepare_kills(self) -> None:
        kills = self.kills.copy()
        kills["attacker_team"] = kills["attacker_steamid"].map(self.team_of)
        kills["victim_team"] = kills["victim_steamid"].map(self.team_of)
        kills["attacker_name"] = kills["attacker_steamid"].map(self.steamid_to_name).fillna(kills["attacker_name"])
        kills["victim_name"] = kills["victim_steamid"].map(self.steamid_to_name).fillna(kills["victim_name"])
        kills["zone"] = [self.zone_of(x, y) for x, y in zip(kills["victim_x"], kills["victim_y"])]
        kills["seconds"] = 0.0
        for rn, g in kills.groupby("round_num"):
            row = self.rounds[self.rounds["round_num"] == rn]
            if len(row):
                kills.loc[g.index, "seconds"] = (g["tick"] - int(row.iloc[0]["freeze_end_tick"])) / self.tick_rate
        self.kills = kills

        # Opening duel per round.
        self.openings: dict[int, dict] = {}
        for rn, g in kills.groupby("round_num"):
            g = g.sort_values("tick")
            first = g.iloc[0]
            self.openings[int(rn)] = {
                "tick": int(first["tick"]),
                "attacker": _clean_name(first["attacker_name"]),
                "attacker_steamid": _i(first["attacker_steamid"]),
                "attacker_team": first["attacker_team"],
                "victim": _clean_name(first["victim_name"]),
                "victim_team": first["victim_team"],
                "weapon": _clean_name(first["weapon"]),
                "zone": first["zone"],
                "seconds": float(first["seconds"]),
            }

        # Man advantage timeline.
        self.man_advantage: dict[int, dict] = {}
        for rn, g in kills.groupby("round_num"):
            alive = {"A": 5, "B": 5}
            advantage = None
            advantage_tick = None
            for row in g.sort_values("tick").itertuples():
                victim_team = row.victim_team
                if victim_team in alive:
                    alive[victim_team] -= 1
                if advantage is None and alive["A"] != alive["B"]:
                    advantage = "A" if alive["A"] > alive["B"] else "B"
                    advantage_tick = int(row.tick)
            sides = self.round_side.get(int(rn), {"A": "terrorist", "B": "counter-terrorist"})
            winner_side = str(self.rounds[self.rounds["round_num"] == rn].iloc[0]["winner_side"])
            winner_team = "A" if sides["A"] == winner_side else "B"
            self.man_advantage[int(rn)] = {
                "team": advantage, "tick": advantage_tick, "winner": winner_team,
                "final": alive,
            }

    # ------------------------------------------------------------------- shots
    def _prepare_shots(self) -> None:
        shots = self.shots.copy()
        shots["is_gun"] = shots["weapon"].astype(str).str.startswith("weapon_") & ~shots["weapon"].isin(GUNS_EXCLUDE)
        shots["steamid"] = shots["steamid"].map(lambda v: int(v) if pd.notna(v) else None)
        hits = self.damages[["attacker_steamid", "tick"]].dropna(subset=["attacker_steamid"])
        hit_set = set(zip(hits["attacker_steamid"].astype(int), hits["tick"].astype(int)))
        shots["hit"] = [
            (int(s), int(t)) in hit_set if pd.notna(s) else False
            for s, t in zip(shots["steamid"], shots["tick"])
        ]
        shots["team"] = shots["steamid"].map(self.team_of)
        # Kill pre-aim error and flick magnitude.
        self.aim_by_player: dict[int, dict] = defaultdict(lambda: {
            "errors": [], "flicks": [], "ttk": [],
        })
        gun_shots = shots[shots["is_gun"]].sort_values("tick")
        by_player = {int(s): g for s, g in gun_shots.groupby("steamid")}
        for kill in self.kills.itertuples():
            sid = _i(kill.attacker_steamid)
            g = by_player.get(sid)
            if g is None or len(g) == 0:
                continue
            window = g[(g["tick"] <= int(kill.tick)) & (g["tick"] >= int(kill.tick) - 64)]
            if len(window) == 0:
                continue
            shot = window.iloc[-1]
            direction = _dir_from_angles(_f(shot["yaw"]), _f(shot["pitch"]))
            target = np.array([
                _f(kill.victim_x) - _f(shot["x"]),
                _f(kill.victim_y) - _f(shot["y"]),
                _f(kill.victim_z) - _f(shot["z"]),
            ])
            err = _angle_between(direction, target)
            if err <= 45:
                self.aim_by_player[sid]["errors"].append(err)
        for sid, g in by_player.items():
            g = g.sort_values("tick")
            last = None
            for row in g.itertuples():
                cur = _dir_from_angles(_f(row.yaw), _f(row.pitch))
                if last is not None and int(row.tick) - last[0] <= 8:
                    ang = _angle_between(cur, last[1])
                    if ang <= 60:
                        self.aim_by_player[sid]["flicks"].append(ang)
                last = (int(row.tick), cur)
        # Time-to-kill: first damage -> death.
        first_dmg = (
            self.damages.groupby(["round_num", "attacker_steamid", "victim_steamid"])["tick"]
            .min().reset_index()
        )
        ttk = self.kills.merge(
            first_dmg, on=["round_num", "attacker_steamid", "victim_steamid"],
            how="left", suffixes=("", "_dmg"),
        )
        ttk["ttk_ticks"] = (ttk["tick"] - ttk["tick_dmg"]).clip(lower=0)
        for row in ttk.itertuples():
            if pd.notna(row.tick_dmg):
                self.aim_by_player[_i(row.attacker_steamid)]["ttk"].append(_f(row.ttk_ticks) / self.tick_rate)
        self.shots = shots

    # ----------------------------------------------------------------- utility
    def _prepare_utility(self) -> None:
        def event_df(name: str) -> pd.DataFrame:
            try:
                df = self.demo.events[name].to_pandas()
            except Exception:
                return pd.DataFrame()
            if len(df):
                df["round_num"] = self._round_for_tick(df["tick"])
                df["steamid"] = df["userid"].apply(
                    lambda v: self.slot_to_steamid.get(_i(v), None)
                )
            return df

        self.smoke_events = event_df("smokegrenade_detonate")
        self.flash_events = event_df("flashbang_detonate")
        self.he_events = event_df("hegrenade_detonate")
        self.util = defaultdict(lambda: {
            "smokes": 0, "flashes": 0, "hes": 0, "mollies": 0,
            "enemies_flashed": 0, "team_flashed": 0, "self_flashed": 0,
            "flash_duration": 0.0, "util_damage": 0.0,
            "late_utility": 0, "smokes_before_plant": 0, "smokes_after_plant": 0,
        })
        for ev, key in ((self.smoke_events, "smokes"), (self.flash_events, "flashes"), (self.he_events, "hes")):
            for row in ev.itertuples():
                sid = _i(row.steamid)
                if sid:
                    self.util[sid][key] += 1
        # Molotovs: purchases are the reliable per-player source.
        mol = self.item_events[self.item_events["item"].isin(["molotov", "incgrenade"])]
        for row in mol.itertuples():
            sid = _i(row.steamid)
            if sid:
                self.util[sid]["mollies"] += 1
        for row in self.blinds.itertuples():
            att = _i(row.attacker_steamid)
            if not att:
                continue
            self.util[att]["flash_duration"] += _f(row.duration)
            if str(row.attacker_side) == str(row.victim_side):
                if att == _i(row.victim_steamid):
                    self.util[att]["self_flashed"] += 1
                else:
                    self.util[att]["team_flashed"] += 1
            else:
                self.util[att]["enemies_flashed"] += 1
        util_dmg = self.damages[self.damages["weapon"].isin(UTIL_DAMAGE)]
        for row in util_dmg.itertuples():
            self.util[_i(row.attacker_steamid)]["util_damage"] += _f(row.dmg_health)
        # Late utility = detonated after 75s of play or after the bomb plant.
        plant_ticks = {
            int(r.round_num): int(r.tick)
            for r in self.bomb[self.bomb["event"] == "finish_plant"].itertuples()
        }
        for ev in (self.smoke_events, self.flash_events, self.he_events):
            if ev is None or len(ev) == 0:
                continue
            for row in ev.itertuples():
                rn = int(row.round_num)
                match = self.rounds[self.rounds["round_num"] == rn]
                if not len(match):
                    continue
                start = int(match.iloc[0]["freeze_end_tick"])
                late = int(row.tick) > start + int(75 * self.tick_rate)
                if rn in plant_ticks:
                    late = late or int(row.tick) > plant_ticks[rn] + int(2 * self.tick_rate)
                if late:
                    self.util[_i(row.steamid)]["late_utility"] += 1
                if int(row.tick) <= plant_ticks.get(rn, 10**12):
                    self.util[_i(row.steamid)]["smokes_before_plant"] += 1
        # Died with unused utility.
        self.death_util: dict[int, int] = Counter()
        self.death_money: dict[int, list[float]] = defaultdict(list)
        for kill in self.kills.itertuples():
            rn, tick, sid = int(kill.round_num), int(kill.tick), _i(kill.victim_steamid)
            snap = self.snap[(self.snap["round_num"] == rn) & (self.snap["steamid"] == sid)]
            snap = snap[(snap["tick"] <= tick - 1) & (snap["tick"] >= tick - int(1.5 * self.tick_rate))]
            if len(snap):
                row = snap.iloc[-1]
                n = sum(_i(row.get(k)) for k in ("flashbangs", "smoke_grenades", "he_grenades", "fire_grenades"))
                if n > 0:
                    self.death_util[sid] += 1
                self.death_money[sid].append(_f(row.get("money")))

    # ----------------------------------------------------------------- economy
    def _prepare_economy(self) -> None:
        self.economy["team"] = self.economy.apply(
            lambda r: "A" if self.round_side.get(int(r["round_num"]), {}).get("A") == r["side"] else "B",
            axis=1,
        )
        self.buy_by_round: dict[int, dict[str, str]] = defaultdict(dict)
        self.equip_by_round: dict[int, dict[str, float]] = defaultdict(dict)
        for row in self.economy.itertuples():
            rn = int(row.round_num)
            self.buy_by_round[rn][row.team] = str(row.buy_type)
            self.equip_by_round[rn][row.team] = _f(row.equipment_value)
        self.player_equip: dict[int, list[float]] = defaultdict(list)
        self.player_money_start: dict[int, list[float]] = defaultdict(list)
        for rn, g in self.snap.groupby("round_num"):
            freeze = g["freeze_end_tick"].iloc[0]
            near = g[(g["tick"] >= freeze - 32) & (g["tick"] <= freeze + 32) & g["alive"]]
            for row in near.itertuples():
                self.player_equip[_i(row.steamid)].append(_f(row.equipment_value))
                self.player_money_start[_i(row.steamid)].append(_f(row.money))

    # ---------------------------------------------------------------- public
    def analyze(self) -> dict:
        data = {
            "meta": self._meta(),
            "teams": {k: self._team_summary(k) for k in ("A", "B")},
            "players": [self._player_summary(sid) for sid in self.team_of],
            "rounds": self._round_summaries(),
            "findings": [],
            "benchmarks": self._benchmarks(),
        }
        data["findings"] = self._findings(data)
        return data

    def _meta(self) -> dict:
        return {
            "file": os.path.basename(self.path),
            "map": self.map_name,
            "map_cn": {
                "de_mirage": "荒漠迷城", "de_inferno": "炼狱小镇", "de_dust2": "炙热沙城 II",
                "de_nuke": "核子危机", "de_ancient": "远古遗迹", "de_anubis": "阿努比斯",
                "de_vertigo": "殒命大厦", "de_train": "列车停放站", "de_overpass": "死亡游乐园",
                "de_cache": "缓存", "cs_office": "办公室", "cs_italy": "意大利",
            }.get(self.map_name, self.map_name),
            "tick_rate": self.tick_rate,
            "rounds": len(self.rounds),
            "score": self.score,
            "teams": {
                k: {"name": v.name, "start_side": v.start_side, "score": self.score[k]}
                for k, v in self.teams.items()
            },
            "duration_s": float(self.rounds["round_seconds"].sum()),
            "generated_from": "awpy 3.x + CS Lens",
        }

    def _round_win(self, rn: int, team: str) -> bool:
        row = self.rounds[self.rounds["round_num"] == rn]
        if not len(row):
            return False
        winner_side = str(row.iloc[0]["winner_side"])
        return self.round_side.get(rn, {}).get(team) == winner_side

    def _side_rounds(self, team: str) -> dict[str, list[int]]:
        out = {"terrorist": [], "counter-terrorist": []}
        for rn, sides in self.round_side.items():
            out[sides[team]].append(rn)
        return out

    def _player_stats_row(self, sid: int) -> dict:
        if len(self.player_stats):
            row = self.player_stats[self.player_stats["steamid"] == sid]
            if len(row):
                return row.iloc[0].to_dict()
        return {}

    def _player_summary(self, sid: int) -> dict:
        name = self.steamid_to_name.get(sid, str(sid))
        team = self.team_of.get(sid, "A")
        st = self._player_stats_row(sid)
        kills = int(st.get("kills", 0) or 0)
        deaths = int(st.get("deaths", 0) or 0)
        assists = int(st.get("assists", 0) or 0)
        rounds_played = int(st.get("rounds_played", len(self.rounds)) or len(self.rounds))
        side_rounds = self._side_rounds(team)
        side_stats = {}
        for side in ("terrorist", "counter-terrorist"):
            k = len(self.kills[(self.kills["attacker_steamid"] == sid) & (self.kills["attacker_side"] == side)])
            d = len(self.kills[(self.kills["victim_steamid"] == sid) & (self.kills["victim_side"] == side)])
            dmg = self.damages[(self.damages["attacker_steamid"] == sid) & (self.damages["attacker_side"] == side)]["dmg_health"].sum()
            nr = len(side_rounds[side])
            side_stats["T" if side == "terrorist" else "CT"] = {
                "rounds": nr, "kills": k, "deaths": d,
                "adr": round(_f(dmg) / max(1, nr), 1),
                "kd": round(k / max(1, d), 2),
            }
        # Aim
        shots = self.shots[(self.shots["steamid"] == sid) & self.shots["is_gun"]]
        hits = int(shots["hit"].sum()) if len(shots) else 0
        aim = {
            "shots": int(len(shots)),
            "hits": hits,
            "accuracy": round(hits / max(1, len(shots)), 3),
            "hs_pct": round(_f(st.get("headshot_pct")), 1),
            "crosshair_error_deg": round(float(np.median(self.aim_by_player[sid]["errors"])), 1) if self.aim_by_player[sid]["errors"] else None,
            "flick_deg": round(float(np.mean(self.aim_by_player[sid]["flicks"])), 1) if self.aim_by_player[sid]["flicks"] else None,
            "ttk_s": round(float(np.median(self.aim_by_player[sid]["ttk"])), 3) if self.aim_by_player[sid]["ttk"] else None,
            "shots_per_kill": round(len(shots) / max(1, kills), 1),
        }
        by_class = {}
        for cls, pool in (("rifle", RIFLES), ("sniper", SNIPERS), ("pistol", PISTOLS)):
            sub = shots[shots["weapon"].isin(pool)]
            by_class[cls] = {
                "shots": int(len(sub)),
                "accuracy": round(float(sub["hit"].mean()), 3) if len(sub) else None,
            }
        aim["by_class"] = by_class
        # Utility
        u = self.util[sid]
        util = {
            "smokes": u["smokes"], "flashes": u["flashes"], "hes": u["hes"], "mollies": u["mollies"],
            "enemies_flashed": u["enemies_flashed"], "team_flashed": u["team_flashed"],
            "self_flashed": u["self_flashed"],
            "flash_eff": round(u["enemies_flashed"] / max(1, u["flashes"]), 2),
            "team_flash_rate": round(u["team_flashed"] / max(1, u["flashes"]), 2),
            "flash_duration": round(u["flash_duration"], 1),
            "util_damage": round(_f(st.get("utility_damage", u["util_damage"])), 0),
            "util_dmg_per_round": round(_f(st.get("utility_damage", u["util_damage"])) / max(1, rounds_played), 2),
            "died_with_util": int(self.death_util.get(sid, 0)),
            "late_utility": u["late_utility"],
        }
        # Positioning
        mine = self.alive_snap[self.alive_snap["steamid"] == sid]
        zone_counts = Counter(mine["zone"].tolist())
        zone_dist = {k: round(v / max(1, len(mine)), 2) for k, v in zone_counts.items()}
        death_iso = 0
        death_total = 0
        for kill in self.kills[self.kills["victim_steamid"] == sid].itertuples():
            death_total += 1
            row = self.snap[(self.snap["round_num"] == int(kill.round_num)) & (self.snap["steamid"] == sid)]
            row = row[row["tick"] <= int(kill.tick)]
            if len(row):
                nd = _f(row.iloc[-1]["nearest_teammate"], 0)
                if nd > 1200:
                    death_iso += 1
        pos = {
            "avg_nearest_teammate": round(float(mine["nearest_teammate"].median()), 0) if len(mine) else None,
            "isolated_pct": round(float((mine["nearest_teammate"] > 1200).mean()), 2) if len(mine) else None,
            "avg_centroid_dist": round(float(mine["centroid_dist"].median()), 0) if len(mine) else None,
            "zone_distribution": zone_dist,
            "death_isolation_pct": round(death_iso / max(1, death_total), 2),
            "deaths": death_total,
        }
        # Economy
        econ = {
            "equip_avg": round(float(np.mean(self.player_equip[sid])), 0) if self.player_equip[sid] else None,
            "money_start_avg": round(float(np.mean(self.player_money_start[sid])), 0) if self.player_money_start[sid] else None,
            "money_left_at_death": round(float(np.mean(self.death_money[sid])), 0) if self.death_money[sid] else None,
        }
        opening_k = int(st.get("opening_kills", 0) or 0)
        opening_d = int(st.get("opening_deaths", 0) or 0)
        traded = int(st.get("traded_deaths", 0) or 0)
        awp_kills = len(self.kills[(self.kills["attacker_steamid"] == sid) & (self.kills["weapon"] == "awp")])
        role = "步枪手"
        if awp_kills >= max(3, kills * 0.3):
            role = "狙击手"
        elif opening_k >= max(2, kills * 0.2):
            role = "突破手"
        elif util["flash_eff"] >= 1.0 and util["flashes"] >= 8:
            role = "辅助"
        elif deaths and traded / max(1, deaths) > 0.45:
            role = "补枪位"
        core = {
            "steamid": sid, "name": name, "team": team, "team_name": self.team_names[team],
            "role": role,
            "stats": {
                "rounds": rounds_played, "kills": kills, "deaths": deaths, "assists": assists,
                "kd": round(kills / max(1, deaths), 2),
                "kast": round(_f(st.get("kast")), 1),
                "adr": round(_f(st.get("adr")), 1),
                "hs_pct": round(_f(st.get("headshot_pct")), 1),
                "opening_kills": opening_k, "opening_deaths": opening_d,
                "opening_win_rate": round(opening_k / max(1, opening_k + opening_d), 2),
                "traded_deaths": traded,
                "trade_rate": round(traded / max(1, deaths), 2),
                "clutches_won": int(st.get("clutches_won", 0) or 0),
                "multikills": int(st.get("multikill_2k", 0) or 0) + int(st.get("multikill_3k", 0) or 0) * 2,
                "flash_assists": int(st.get("flash_assists", 0) or 0),
            },
            "sides": side_stats, "aim": aim, "utility": util, "positioning": pos, "economy": econ,
        }
        core["findings"] = self._player_findings(core)
        return core

    def _team_summary(self, team: str) -> dict:
        name = self.team_names[team]
        players = [sid for sid, t in self.team_of.items() if t == team]
        side_rounds = self._side_rounds(team)
        side_stats = {}
        for side, rns in side_rounds.items():
            wins = sum(1 for rn in rns if self._round_win(rn, team))
            side_stats["T" if side == "terrorist" else "CT"] = {
                "rounds": len(rns), "wins": wins, "losses": len(rns) - wins,
                "win_rate": round(wins / max(1, len(rns)), 2),
            }
        k = sum(int(self._player_stats_row(s).get("kills", 0) or 0) for s in players)
        d = sum(int(self._player_stats_row(s).get("deaths", 0) or 0) for s in players)
        dmg = sum(_f(self._player_stats_row(s).get("adr", 0)) for s in players)
        opening_k = sum(1 for o in self.openings.values() if o["attacker_team"] == team)
        opening_d = sum(1 for o in self.openings.values() if o["victim_team"] == team)
        opening_wins = sum(1 for rn, o in self.openings.items() if o["attacker_team"] == team and self._round_win(rn, team))
        opening_losses = sum(1 for rn, o in self.openings.items() if o["victim_team"] == team and not self._round_win(rn, team))
        first_kill_rounds = [rn for rn, o in self.openings.items() if o["attacker_team"] == team]
        traded_deaths = sum(int(self._player_stats_row(s).get("traded_deaths", 0) or 0) for s in players)
        team_deaths = sum(int(self._player_stats_row(s).get("deaths", 0) or 0) for s in players)
        buy_stats = {}
        for rn, bt in self.buy_by_round.items():
            b = bt.get(team, "unknown")
            if b not in buy_stats:
                buy_stats[b] = {"rounds": 0, "wins": 0}
            buy_stats[b]["rounds"] += 1
            buy_stats[b]["wins"] += int(self._round_win(rn, team))
        for b in buy_stats.values():
            b["win_rate"] = round(b["wins"] / max(1, b["rounds"]), 2)
        # Utility
        smokes = sum(self.util[s]["smokes"] for s in players)
        flashes = sum(self.util[s]["flashes"] for s in players)
        enemies = sum(self.util[s]["enemies_flashed"] for s in players)
        team_flash = sum(self.util[s]["team_flashed"] for s in players)
        util_dmg = sum(_f(self._player_stats_row(s).get("utility_damage", 0)) for s in players)
        # Positioning
        mine = self.alive_snap[self.alive_snap["team"] == team]
        ct_rounds = side_rounds["counter-terrorist"]
        stack_rounds = 0
        for rn in ct_rounds:
            row = self.rounds[self.rounds["round_num"] == rn]
            if not len(row):
                continue
            target = int(row.iloc[0]["freeze_end_tick"]) + int(10 * self.tick_rate)
            snap = self._snapshot_near(rn, target)
            snap = snap[(snap["team"] == team) & snap["alive"]]
            counts = Counter(snap["zone"].tolist())
            if max([counts.get("A包点", 0), counts.get("B包点", 0)]) >= 3:
                stack_rounds += 1
        retake_dists = []
        post_plant_loss = 0
        plants = 0
        for row in self.bomb[self.bomb["event"] == "finish_plant"].itertuples():
            rn = int(row.round_num)
            site = f"{row.bombsite}包点"
            if str(row.bombsite) not in self.site_centers:
                continue
            sx, sy = self.site_centers[site.replace("包点", "")]
            side_here = self.round_side.get(rn, {}).get(team)
            snap = self._snapshot_near(rn, int(row.tick))
            if side_here == "counter-terrorist":
                ct_snap = snap[(snap["team"] == team) & (snap["side"] == "counter-terrorist") & snap["alive"]]
                if len(ct_snap):
                    retake_dists.append(float(np.mean([
                        math.hypot(x - sx, y - sy) for x, y in zip(ct_snap["x"], ct_snap["y"])
                    ])))
            elif side_here == "terrorist":
                plants += 1
                if not self._round_win(rn, team):
                    post_plant_loss += 1
        # Execute spacing (T rounds with a plant).
        executes = []
        for row in self.bomb[self.bomb["event"] == "finish_plant"].itertuples():
            rn = int(row.round_num)
            snap = self._snapshot_near(rn, int(row.tick))
            snap = snap[(snap["team"] == team) & (snap["side"] == "terrorist") & snap["alive"]]
            if len(snap) >= 2:
                pts = snap[["x", "y"]].to_numpy()
                distances = np.sqrt(((pts[:, None, :] - pts[None, :, :]) ** 2).sum(axis=2))
                executes.append(float(distances[np.triu_indices(len(pts), 1)].mean()))
        adv = [v for v in self.man_advantage.values() if v["team"] == team]
        throws = sum(1 for v in adv if v["winner"] != team)
        comebacks = sum(1 for v in self.man_advantage.values() if v["team"] not in (None, team) and v["winner"] == team)
        return {
            "name": name, "score": self.score[team],
            "sides": side_stats,
            "totals": {
                "kills": k, "deaths": d, "kd": round(k / max(1, d), 2),
                "adr": round(dmg / max(1, len(players)), 1),
                "opening_kills": opening_k, "opening_deaths": opening_d,
                "opening_win_rate": round(opening_k / max(1, opening_k + opening_d), 2),
                "first_kill_conversion": round(opening_wins / max(1, len(first_kill_rounds)), 2),
                "trade_rate": round(traded_deaths / max(1, team_deaths), 2),
            },
            "buy": buy_stats,
            "utility": {
                "smokes": smokes, "flashes": flashes, "enemies_flashed": enemies,
                "team_flashed": team_flash,
                "flash_eff": round(enemies / max(1, flashes), 2),
                "util_damage": round(util_dmg, 0),
                "util_per_round": round((smokes + flashes + sum(self.util[s]["hes"] for s in players) + sum(self.util[s]["mollies"] for s in players)) / max(1, len(self.rounds)), 2),
            },
            "positioning": {
                "avg_nearest_teammate": round(float(mine["nearest_teammate"].median()), 0) if len(mine) else None,
                "isolated_pct": round(float((mine["nearest_teammate"] > 1200).mean()), 2) if len(mine) else None,
                "ct_stack_rate": round(stack_rounds / max(1, len(ct_rounds)), 2),
                "retake_distance": round(float(np.mean(retake_dists)), 0) if retake_dists else None,
                "execute_spread": round(float(np.mean(executes)), 0) if executes else None,
                "post_plant_loss_rate": round(post_plant_loss / max(1, plants), 2) if plants else None,
                "plants": plants,
            },
            "man_advantage": {
                "throws": throws, "comebacks": comebacks,
                "advantage_rounds": len(adv),
            },
            "economy": {
                "equip_avg": round(float(np.mean([e for rn in self.equip_by_round for e in [self.equip_by_round[rn].get(team, 0)]])), 0),
                "force_win_rate": buy_stats.get("force", {}).get("win_rate"),
                "eco_win_rate": buy_stats.get("eco", {}).get("win_rate"),
            },
        }

    def _round_summaries(self) -> list[dict]:
        out = []
        for r in self.rounds.to_dict("records"):
            rn = int(r["round_num"])
            sides = self.round_side[rn]
            winner_side = str(r["winner_side"])
            winner_team = "A" if sides["A"] == winner_side else "B"
            opening = self.openings.get(rn)
            plant = self.bomb[(self.bomb["event"] == "finish_plant") & (self.bomb["round_num"] == rn)]
            plant_info = None
            if len(plant):
                p = plant.iloc[0]
                plant_info = {
                    "site": _clean_name(p["bombsite"]),
                    "tick": int(p["tick"]),
                    "planter": _clean_name(p["name"]),
                    "seconds": round((int(p["tick"]) - int(r["freeze_end_tick"])) / self.tick_rate, 1),
                }
            # First kill after plant / notable event.
            notes = []
            adv = self.man_advantage.get(rn, {})
            if adv.get("team") and adv.get("winner") != adv.get("team"):
                notes.append(f"{adv['team']}方先拿到人数优势但被翻盘")
            t_team = "A" if sides["A"] == "terrorist" else "B"
            if plant_info and winner_team != t_team:
                notes.append("下包后被 CT 回防成功")
            if opening and opening["attacker_team"] and not self._round_win(rn, opening["attacker_team"]):
                notes.append("拿到首杀却输掉回合")
            out.append({
                "round": rn,
                "sides": sides,
                "winner": winner_team,
                "winner_name": self.team_names[winner_team],
                "reason": _clean_name(r.get("reason_name")),
                "buy": {k: _buy_label(v) for k, v in self.buy_by_round.get(rn, {}).items()},
                "score": self._score_after(rn),
                "opening": opening,
                "plant": plant_info,
                "notes": notes,
                "duration_s": round(_f(r.get("round_seconds")), 1),
            })
        return out

    def _score_after(self, rn: int) -> dict:
        a = b = 0
        for r in self.rounds.to_dict("records"):
            if int(r["round_num"]) > rn:
                break
            sides = self.round_side[int(r["round_num"])]
            winner = "A" if sides["A"] == str(r["winner_side"]) else "B"
            if winner == "A":
                a += 1
            else:
                b += 1
        return {"A": a, "B": b}

    def _benchmarks(self) -> dict:
        return {
            "adr": {"pro": 80, "avg": 70, "low": 60},
            "kast": {"pro": 72, "avg": 68, "low": 63},
            "hs_pct": {"pro": 48, "avg": 42, "low": 35},
            "opening_win_rate": {"pro": 0.55, "avg": 0.50, "low": 0.42},
            "trade_rate": {"pro": 0.60, "avg": 0.50, "low": 0.40},
            "flash_eff": {"pro": 1.20, "avg": 0.90, "low": 0.70},
            "util_dmg_per_round": {"pro": 9.0, "avg": 6.0, "low": 4.0},
            "isolated_pct": {"pro": 0.15, "avg": 0.22, "low": 0.30},
            "crosshair_error_deg": {"pro": 4.0, "avg": 7.0, "low": 10.0},
        }

    # ---------------------------------------------------------------- findings
    def _player_findings(self, p: dict) -> list[dict]:
        out = []
        s, a, u, pos, e = p["stats"], p["aim"], p["utility"], p["positioning"], p["economy"]
        rounds = max(1, s["rounds"])

        def add(category, severity, title, detail, evidence, advice, drill, ref):
            out.append({
                "scope": f"player:{p['name']}", "player": p["name"], "team": p["team"],
                "category": category, "severity": severity, "title": title,
                "detail": detail, "evidence": evidence, "advice": advice,
                "drill": drill, "pro_ref": ref,
            })

        ev = [{"round": rn, "text": f"第 {rn} 回合"} for rn in self._rounds_for_player(p["steamid"])[:3]]
        if s["adr"] and s["adr"] < 60:
            add("枪法", 3, f"{p['name']} 的输出偏低（ADR {s['adr']}）",
                "伤害转化不足，常见于开枪时机晚、只打残血或站位离交火点太远。",
                ev, "优先复盘自己每回合第一次开枪前的 3 秒：是否在队友交火时仍处于无用角度。",
                "死斗 15 分钟只练“先手预瞄 + 第一枪”，每局记录自己的首杀/首死。", "aim")
        if s["kast"] and s["kast"] < 65:
            add("配合", 3, f"{p['name']} 的 KAST 只有 {s['kast']}%",
                "有较多回合既没击杀、助攻，也没被补枪或存活，说明参与度低或脱节。",
                ev, "跟紧队内第一交火点，确保自己处于“能补枪/能被补”的距离。",
                "5 人跑图：固定两人一组，练习同进同退与 3 秒内补枪。", "trade")
        if a["accuracy"] is not None and a["shots"] >= 100 and a["accuracy"] < 0.16:
            add("枪法", 3, f"{p['name']} 的子弹命中率仅 {a['accuracy']*100:.0f}%",
                "大量子弹落空，可能是压枪/急停不过关，或远距离强行对枪。",
                ev, "减少无意义的超远距离扫射，先保证 15 米内急停第一枪。",
                "创意工坊压枪图 + 急停图各 10 分钟，命中率低于 70% 不进入下一组。", "aim")
        if a["crosshair_error_deg"] is not None and a["crosshair_error_deg"] > 10:
            add("枪法", 4, f"{p['name']} 的预瞄偏差约 {a['crosshair_error_deg']}°",
                "击杀前准星离目标较远，说明更多依赖甩枪而不是预瞄，稳定性会差。",
                ev, "把准星放在敌人“可能出现”的头部高度，而不是看到人再甩。",
                "跑图：沿默认架枪位走，准星始终贴住墙角/爆头线，每张图 5 分钟。", "crosshair")
        if s["opening_kills"] + s["opening_deaths"] >= 5 and s["opening_win_rate"] < 0.42:
            add("战术", 3, f"{p['name']} 的首杀对决胜率 {s['opening_win_rate']*100:.0f}%",
                "开局对枪吃亏，会让队伍长期处于 4v5。",
                ev, "减少无道具、无队友补枪的干拉；开局先用闪光/烟雾拿信息。",
                "和队友练 2 套开局道具 + 同步拉，目标是首杀后 3 秒内形成补枪位。", "opening")
        if s["trade_rate"] < 0.4 and s["deaths"] >= 8:
            add("配合", 3, f"{p['name']} 的死亡补枪率仅 {s['trade_rate']*100:.0f}%",
                "死亡后队友没能换掉击杀者，单走或被抓时尤其明显。",
                ev, "每次推进保持一名队友在 1 秒补枪距离内，不要独自探点。",
                "双人架点练习：一人peek、一人补枪，统计 10 次中能换掉几次。", "trade")
        if pos["death_isolation_pct"] and pos["death_isolation_pct"] > 0.3 and pos["deaths"] >= 6:
            add("选位", 4, f"{p['name']} 有 {pos['death_isolation_pct']*100:.0f}% 的死亡是“孤身阵亡”",
                "死亡时离最近队友超过 1200 单位，说明脱节、单摸或防守站位过深。",
                ev, "把“最近队友距离”作为硬指标：进攻时不独自越过第一交火点，防守时不站无退路的死点。",
                "看自己的死亡回放，给每次死亡标注“可退/不可退”，不可退的位置下一局换掉。", "position")
        if u["util_dmg_per_round"] < 4 and rounds >= 8:
            add("道具", 3, f"{p['name']} 的道具伤害仅 {u['util_dmg_per_round']}/回合",
                "道具更多是“丢了”，没有形成实际伤害或逼迫走位。",
                ev, "每次丢雷前先确认敌人可能站位，燃烧瓶用来清点而不是封路。",
                "跑图记 3 个常用燃烧瓶落点，每局至少完成 2 次有效清点。", "utility")
        if u["flashes"] >= 8 and u["flash_eff"] < 0.7:
            add("道具", 3, f"{p['name']} 每颗闪光只闪到 {u['flash_eff']} 个敌人",
                "闪光要么丢晚、要么没和队友同步，甚至闪到队友。",
                ev, "闪光出手前报点，确保队友知道“要出了”；反闪优先于干拉。",
                "双人闪身练习：队友数 3 后拉出，闪光在 2.2 秒内爆开。", "flash")
        if u["team_flashed"] >= 3:
            add("道具", 4, f"{p['name']} 有 {u['team_flashed']} 次闪到队友",
                "团队闪光配合失误，直接送掉队友的对枪窗口。",
                ev, "建立“谁先出、谁丢闪”的固定口令，丢闪后必须报“闪了”。",
                "5 人跑图：只允许辅助位丢闪，突破手听到“闪”后 0.5 秒内拉出。", "flash")
        if u["died_with_util"] >= 3:
            add("道具", 4, f"{p['name']} 有 {u['died_with_util']} 次带着道具阵亡",
                "道具没花出去就死，等于每回合少半套战术资源。",
                ev, "开局先规划道具用途：哪颗烟、哪颗闪、什么时候丢，不要留到残局。",
                "每回合前 20 秒至少消耗 1 颗道具，训练“用道具换信息/换位置”。", "utility")
        if e["money_left_at_death"] and e["money_left_at_death"] > 2500 and s["deaths"] >= 6:
            add("经济", 2, f"{p['name']} 死亡时平均还剩 ${e['money_left_at_death']:.0f}",
                "有钱没花，可能是保枪过度或没参与团队买枪。",
                ev, "和队伍统一 buy 口令；确定要打就花到能打，确定要保就彻底保。",
                "复盘每回合购买：标出“该花没花”和“不该花乱花”各 3 次。", "economy")
        return out

    def _rounds_for_player(self, sid: int) -> list[int]:
        rns = sorted(set(self.kills[self.kills["attacker_steamid"] == sid]["round_num"].astype(int)))
        return rns or [1]

    def _findings(self, data: dict) -> list[dict]:
        out = []
        for p in data["players"]:
            out.extend(p["findings"])
        for team in ("A", "B"):
            t = data["teams"][team]
            name = t["name"]
            ev = [{"round": rn, "text": f"第 {rn} 回合"} for rn in [1, 2, 3]]

            def add(category, severity, title, detail, evidence, advice, drill, ref):
                out.append({
                    "scope": f"team:{name}", "team": team, "category": category,
                    "severity": severity, "title": title, "detail": detail,
                    "evidence": evidence, "advice": advice, "drill": drill, "pro_ref": ref,
                })

            ct = t["sides"]["CT"]
            tt = t["sides"]["T"]
            if ct["rounds"] >= 4 and ct["win_rate"] < 0.4:
                add("战术", 4, f"{name} 的 CT 半场胜率只有 {ct['win_rate']*100:.0f}%",
                    "防守端丢分过多，常见原因是前压送首杀、包点站位被读透、或回防脱节。",
                    ev, "先把默认防守站稳：每回合至少保留 1 名自由人拿信息，不要 5 人全缩包点。",
                    "跑图：CT 默认 2-1-2 站位，练习 10 秒内从信息到轮转的沟通。", "ct_setup")
            if tt["rounds"] >= 4 and tt["win_rate"] < 0.4:
                add("战术", 4, f"{name} 的 T 半场胜率只有 {tt['win_rate']*100:.0f}%",
                    "进攻端拿不到包点或下包后守不住，说明默认、道具、同步至少有一环断裂。",
                    ev, "先固定 2 套默认：一套打快、一套打默认转点，减少五人无信息干拉。",
                    "5 人跑图：25 秒内完成一套默认道具 + 进点，失败就复盘谁没到位。", "t_execute")
            if t["totals"]["opening_win_rate"] < 0.45 and t["totals"]["opening_kills"] + t["totals"]["opening_deaths"] >= 5:
                add("战术", 4, f"{name} 的首杀对决胜率仅 {t['totals']['opening_win_rate']*100:.0f}%",
                    "开局对枪长期吃亏，回合从 4v5 开始，战术空间被压缩。",
                    ev, "把开局道具和拉枪顺序固定下来，避免无信息干拉；首杀后立刻报“几个、哪、血”。",
                    "练 3 套开局：A 快、B 慢、中路控制，每套要求首杀时至少 4 人活着。", "opening")
            if t["totals"]["trade_rate"] < 0.5:
                add("配合", 4, f"{name} 的团队补枪率只有 {t['totals']['trade_rate']*100:.0f}%",
                    "队友死亡后很少换掉击杀者，说明队形拉得太开或没人愿意补枪。",
                    ev, "进攻/防守都保持双人链：一人死，另一人必须在 1.5 秒内能补枪。",
                    "双人补枪练习：10 次 peek 中至少换掉 6 次，否则加练同步。", "trade")
            if t["man_advantage"]["throws"] >= 2:
                add("战术", 5, f"{name} 有 {t['man_advantage']['throws']} 次多打少被翻盘",
                    "拿到人数优势后没有收节奏，继续单摸或被逐个击破。",
                    ev, "多打少时先控图、逼道具、等队友到位，禁止无信息单挑。",
                    "5v4 演练：只允许双人同步行动，目标是把回合拖到 30 秒内结束。", "man_advantage")
            if t["positioning"]["ct_stack_rate"] and t["positioning"]["ct_stack_rate"] > 0.5:
                add("选位", 3, f"{name} 的 CT 有 {t['positioning']['ct_stack_rate']*100:.0f}% 回合 3 人以上同区",
                    "站位过于集中，容易被一颗烟/一波爆弹直接打穿，另一侧也缺乏信息。",
                    ev, "默认阶段保持 2-1-2 或 2-2-1，不要三人挤同一包点。",
                    "跑图：教练随机报点，队伍在 8 秒内完成默认展开。", "ct_setup")
            if t["positioning"]["retake_distance"] and t["positioning"]["retake_distance"] > 2500:
                add("选位", 3, f"{name} 的 CT 下包时平均离包点 {t['positioning']['retake_distance']:.0f} 单位",
                    "回防距离过远，下包后往往只能 3v5 硬打，回防成功率低。",
                    ev, "防守时不要全员缩后点，至少保留一名近点/可回防的队员。",
                    "练“听到下包后的第一波回防”：从最近点位 5 秒内到位。", "retake")
            if t["utility"]["flash_eff"] < 0.8 and t["utility"]["flashes"] >= 10:
                add("道具", 3, f"{name} 每颗闪光只闪到 {t['utility']['flash_eff']} 个敌人",
                    "道具投入没有换来对枪优势，可能是丢法、时机或同步问题。",
                    ev, "把闪光分为“自己出”和“给队友出”两类，分别统计成功率。",
                    "跑图：每人 20 颗闪，要求至少 15 颗能闪到指定位置。", "flash")
            if t["positioning"]["execute_spread"] and t["positioning"]["execute_spread"] > 1800:
                add("战术", 3, f"{name} 的 T 下包时队形过散（平均间距 {t['positioning']['execute_spread']:.0f}）",
                    "进点时五人不在同一节奏，容易被逐个击破。",
                    ev, "进点前先集合到 1 个区域，道具覆盖后 3 人同步进，2 人控后路。",
                    "5 人进点演练：从集合到下包不超过 12 秒。", "t_execute")
            if ct["rounds"] >= 4 and t["positioning"]["post_plant_loss_rate"] and t["positioning"]["post_plant_loss_rate"] > 0.6:
                add("战术", 3, f"{name} 的下包后守包失败率 {t['positioning']['post_plant_loss_rate']*100:.0f}%",
                    "下包后站位/道具没做好，被 CT 逐个清掉。",
                    ev, "下包后立刻分配交叉火力与道具，不要五人挤在包点同一侧。",
                    "守包演练：3 人守包 + 2 人卡回防，目标至少拖到 20 秒。", "post_plant")
        # Deduplicate and cap.
        seen = set()
        unique = []
        for f in sorted(out, key=lambda x: (-x["severity"], CATEGORY_ORDER.index(x["category"]) if x["category"] in CATEGORY_ORDER else 9)):
            key = (f["scope"], f["title"])
            if key in seen:
                continue
            seen.add(key)
            unique.append(f)
        return unique[:18]

    # --------------------------------------------------------------- heatmaps
    def render_heatmaps(self, out_dir: str) -> dict[str, str]:
        os.makedirs(out_dir, exist_ok=True)
        base = Image.open(self.radar_path).convert("RGBA").resize((768, 768), Image.LANCZOS)
        paths = {}
        groups = {}
        for team in ("A", "B"):
            for side, label in (("terrorist", "T"), ("counter-terrorist", "CT")):
                groups[f"team_{team}_{label}"] = self.alive_snap[
                    (self.alive_snap["team"] == team) & (self.alive_snap["side"] == side)
                ]
        for sid in self.team_of:
            groups[f"player_{_safe_slug(self.steamid_to_name.get(sid, str(sid)))}"] = self.alive_snap[
                self.alive_snap["steamid"] == sid
            ]
        for key, df in groups.items():
            if len(df) < 20:
                continue
            path = os.path.join(out_dir, f"{key}.png")
            self._heatmap_image(base, df, path)
            paths[key] = path
        return paths

    def _heatmap_image(self, base: Image.Image, df: pd.DataFrame, path: str) -> None:
        w, h = base.size
        pts = []
        for x, y in zip(df["x"], df["y"]):
            rx, ry = self.world_to_radar(float(x), float(y))
            if 0 <= rx < 1024 and 0 <= ry < 1024:
                pts.append((rx / 1024 * w, ry / 1024 * h))
        if not pts:
            return
        density = np.zeros((h, w), dtype=float)
        for px, py in pts:
            ix, iy = int(px), int(py)
            if 0 <= ix < w and 0 <= iy < h:
                density[iy, ix] += 1
        # Blur at a radius proportional to the sample count.
        radius = 10 if len(pts) < 800 else 14
        arr = np.clip(density / max(1, density.max()), 0, 1)
        img = Image.fromarray((arr * 255).astype(np.uint8), mode="L").filter(ImageFilter.GaussianBlur(radius))
        heat = np.asarray(img, dtype=float) / 255.0
        if heat.max() > 0:
            heat = heat / heat.max()
        # Blue -> cyan -> yellow -> red.
        stops = np.array([
            [0.0, 0.0, 0.0, 0.0, 0.0],
            [0.18, 0.10, 0.35, 0.95, 0.35],
            [0.42, 0.00, 0.75, 0.95, 0.5],
            [0.62, 0.25, 0.95, 0.70, 0.6],
            [0.80, 0.95, 0.85, 0.20, 0.7],
            [1.00, 1.00, 0.20, 0.10, 0.8],
        ])
        rgba = np.zeros((h, w, 4), dtype=np.uint8)
        for i in range(len(stops) - 1):
            a, b = stops[i], stops[i + 1]
            mask = (heat >= a[0]) & (heat <= b[0])
            t = (heat[mask] - a[0]) / max(1e-6, b[0] - a[0])
            for c in range(4):
                rgba[..., c][mask] = (a[c + 1] * (1 - t) + b[c + 1] * t) * 255
        # Smooth alpha edges.
        alpha = Image.fromarray(rgba[..., 3], mode="L").filter(ImageFilter.GaussianBlur(2))
        rgba[..., 3] = np.asarray(alpha)
        overlay = Image.fromarray(rgba, mode="RGBA")
        out = Image.alpha_composite(base, overlay)
        out.save(path, optimize=True)
