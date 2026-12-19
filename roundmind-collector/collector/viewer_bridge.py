"""Read-only bridge from a report's match identity and round cache to the HTML viewer."""
import gzip
import json
import re
from pathlib import Path
from zipfile import ZipFile

from .effects import round_effects
from .replay import readable_replay_path

ROOT = Path(__file__).resolve().parents[2] / "RoundMind-Inferno"
MAPS = {"de_inferno", "de_mirage", "de_dust2"}
SAMPLES = {
    "374b2f600880e2f8b0437314924b3745c2b0d32e63d53abbedd8bfd52ab8b0b8": "demo-sample.json.gz",
    "04f26f0f092f24fd13e7939dc56e72a3783a61872500b97b09810ed5a2363697": "mirage-demo.json.gz",
}
ASSETS = re.compile(r"(?:Inferno\.html|assets/(?:Inferno\.rmin|Mirage\.rmin|Dust2\.rmin|(?:inferno|mirage|dust2)-radar\.png|locomotion\.rman|weapons/(?:catalog\.json|[a-z0-9_]+\.rmwp)|(?:characters|viewmodels)/(?:catalog\.json|[A-Za-z0-9_]+\.glb)))")

def from_cache(cache, digest, number, match):
    with ZipFile(readable_replay_path(cache, digest)) as archive:
        data = json.loads(gzip.decompress(archive.read(f"{number}.json.gz")))
    players = [{"id": key, "name": name} for key, name in data["players"].items()]
    slots = {p["id"]: i for i, p in enumerate(players)}
    frames = []
    for tick, states in data["frames"]:
        rows = []
        for actor, side, alive, x, y, z, yaw, pitch, hp, weapon, *rest in states:
            rows.append([slots[actor], 2 if side=="T" else 3, (hp or 0) if alive else 0,
                         x or 0,y or 0,z or 0,yaw or 0,pitch or 0,(rest[0] or 0) if rest else 0,weapon])
        frames.append([tick,rows])
    kills = [[e["tick"],e.get("actor_id"),e.get("victim_id"),e["weapon"],int(bool(e.get("headshot"))),0,0,0,0]
             for e in data["moments"] if e["kind"]=="kills"]
    shots = [[e["tick"],slots[e["actor_id"]],e["weapon"],0] for e in match.get("shots",[])
             if e["round"]==number and e.get("actor_id") in slots]
    kinds={"smokegrenade":"smoke","inferno":"fire","molotov":"fire","incgrenade":"fire","flashbang":"flash","hegrenade":"he","decoy":"decoy"}
    effects = [[kinds[e["type"]],e["tick"],e["end_tick"] or e["tick"],*e["position"],slots.get(e["actor_id"],-1),e["id"]]
               for e in round_effects(match,number) if e["type"] in kinds and e.get("position") and all(v is not None for v in e["position"])]
    rnd=dict(number=number,start=data["live_tick"],live=data["live_tick"],end=data["end_tick"],
             frames=frames,kills=kills,shots=shots,effects=effects,nades=[],actions=[],blinds=[],jumps=[])
    return dict(version=3,match_id=digest,map=match["map"],name=f"分析复盘 · 第 {number} 回合",
                report_cache=True,players=players,tickRate=data["tick_rate"],sampleStep=data["sample_step"],rounds=[rnd])
