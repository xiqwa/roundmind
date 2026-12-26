"""Review B-side opening allocation and teammate flash conversions on Inferno."""
import json
from pathlib import Path
from demoparser2 import DemoParser

ROOT = Path(__file__).resolve().parents[2]
registry = json.loads((ROOT / "roundmind-collector/AI-R02-sources.json").read_text())
report = []
for source in registry:
    if source["map"] != "de_inferno":
        continue
    parser = DemoParser(str(ROOT / source["demo"]))
    starts = source["freeze_end_ticks"]
    ends = source["round_end_ticks"]
    events = parser.parse_event("player_blind")
    if len(events):
        actors = parser.parse_ticks(["team_num","last_place_name"], ticks=sorted(set(events.tick)))
        for role in ("attacker","user"):
            states = actors[["tick","steamid","team_num","last_place_name"]].rename(columns={k:role+"_"+k for k in ("steamid","team_num","last_place_name")})
            states[role+"_steamid"] = states[role+"_steamid"].astype(str)
            events = events.merge(states,on=["tick",role+"_steamid"],how="left",validate="many_to_one")
    hurts = parser.parse_event("player_hurt", player=["team_num", "last_place_name"])
    openings, flashes = [], []
    ticks = [int(t + 640) for i,t in enumerate(starts,1) if t + 640 < ends[str(i)]]
    frames = parser.parse_ticks(["team_num","is_alive","last_place_name"],ticks=ticks)
    for i,start in enumerate(starts,1):
        stop = ends[str(i)]
        tick = start + 640
        frame = frames[(frames.tick == tick) & (frames.team_num == 3) & frames.is_alive]
        if len(frame):
            places = frame.last_place_name.value_counts().to_dict()
            openings.append(dict(round=i,tick=tick,ct_areas=places))
        if len(events) == 0:
            continue
        blinds = events[(events.tick >= start) & (events.tick < stop) &
                        (events.attacker_team_num == 3) & (events.user_team_num == 2)]
        for b in blinds.itertuples():
            hits = hurts[(hurts.tick > b.tick) & (hurts.tick < min(stop,b.tick+64*b.blind_duration)) &
                         (hurts.user_steamid == b.user_steamid) & (hurts.attacker_team_num == 3) &
                         (hurts.attacker_steamid != b.attacker_steamid) &
                         (hurts.attacker_last_place_name == "Banana")]
            hits = hits[~hits.weapon.isin(["inferno","hegrenade","decoy","flashbang","smokegrenade"])]
            if len(hits):
                h = hits.sort_values("tick").iloc[0]
                flashes.append(dict(round=i,flash_tick=int(b.tick),entity=int(b.entityid),thrower=b.attacker_last_place_name,
                                    target=b.user_last_place_name,blind_seconds=round(b.blind_duration,2),
                                    hit_tick=int(h.tick),weapon=h.weapon,damage=int(h.dmg_health)))
    report.append(dict(demo=source["demo"],blind_event_count=len(events),opening_samples=openings,flash_windows=flashes))
out = ROOT / "roundmind-collector/data/banana-tactical-review.json"
out.write_text(json.dumps(report,indent=2),encoding="utf-8")
for item in report:
    counts = [sum(o["ct_areas"].get(k,0) for k in ("Banana","BombsiteB")) for o in item["opening_samples"]]
    print(item["demo"],len(counts),[(k,counts.count(k)) for k in sorted(set(counts))],item["flash_windows"][:4],len(item["flash_windows"]))


