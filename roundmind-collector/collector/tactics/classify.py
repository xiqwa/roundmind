"""Per-round T strategy classification, CT setup recognition, and post-plant/retake analysis.

Every classification strictly adheres to RoundMind's 3-evidence-layer rule:
1. `demo_record`: observed ticks, player IDs/names, coordinates, grenade detonations, C4 events, economy.
2. `geometry_approximation`: coordinate -> callout/macro-area assignments and anchor distances.
3. `tactical_inference`: matched archetype / knowledge-base tactic with calibrated `confidence`
   AND an explicit `alternative_hypothesis` (never inventing voice comms or judging by outcome).
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from statistics import median

from ..demo import GUNS
from ..replay import TICK_RATE
from .control import nearest_frame
from .kb import load_map_geometry, load_map_kb, normalize_map_name
from .zones import _valid_xyz, lookup_zone

T_ARCHETYPES = frozenset({'default', 'rush', 'execute', 'split', 'fake', 'contact_late', 'save'})
RIFLES_AND_AWP = frozenset({'ak47', 'm4a1', 'm4a1_silencer', 'awp', 'sg556', 'aug', 'galilar', 'famas', 'g3sg1', 'scar20'})
SMG_HEAVY_SCOUT = frozenset({'mac10', 'mp9', 'mp7', 'mp5sd', 'ump45', 'p90', 'bizon', 'ssg08', 'xm1014', 'mag7', 'nova', 'deagle'})

# Outer T approach / staging zones that carry macro `area` A or B, but are NOT yet inside the bombsite itself.
# Entering these in 0..22s is map control / staging, whereas entering the core site (`BombsiteA`/`BombsiteB` etc.) is a site entry.
APPROACH_STAGING_ZONES = frozenset({
    # Mirage
    'TRamp', 'PalaceAlley', 'PalaceInterior', 'Apartments', 'BackAlley', 'House', 'SideAlley',
    # Inferno
    'Banana', 'Car', 'Sandbags', 'SecondMid', 'Apartments', 'Boiler', 'BackAlley', 'Bridge', 'Deck', 'Kitchen', 'Upstairs', 'TRamp',
    # Dust2
    'OutsideLong', 'LongDoors', 'Blue', 'LongA', 'CarA', 'Side', 'OutsideTunnel', 'UpperTunnel', 'TRamp',
    # Nuke
    'Lobby', 'Roof', 'Trophy', 'Squeaky', 'Ramp', 'Tunnels',
    # Ancient
    'MainHall', 'Outside', 'SideEntrance', 'BLane', 'BLong', 'BShort', 'Ruins', 'Water', 'BackAlley',
    # Anubis
    'Main', 'Walkway', 'Fountain', 'OutsideLong', 'Ruins', 'Alley', 'Street',
    # Cache / Train / Overpass
    'AMain', 'BMain', 'TMain', 'Sunroom', 'BrownHalls', 'Popdog', 'Longdog', 'Ivy', 'Alley',
    'Playground', 'Fountain', 'Restroom', 'AShort', 'LongA', 'Party', 'Canal', 'Water', 'Pipe', 'ShortB', 'Monster',
})


def _is_core_site_zone(zone_id: str | None, nav_zone_id: str | None, area: str | None) -> bool:
    if area not in ('A', 'B') or not zone_id:
        return False
    if zone_id in ('BombsiteA', 'BombsiteB') or nav_zone_id in ('BombsiteA', 'BombsiteB'):
        return True
    return zone_id not in APPROACH_STAGING_ZONES and (nav_zone_id not in APPROACH_STAGING_ZONES)
# Forward / T-leaning zones where a CT presence inside 0..20s indicates an early push / info aggression.
FORWARD_ZONES_BY_MAP = {
    'de_mirage': {'TopofMid', 'SideAlley', 'House', 'BackAlley', 'Apartments', 'PalaceInterior', 'PalaceAlley', 'TRamp', 'Underpass'},
    'de_inferno': {'Banana', 'Car', 'LowerMid', 'SecondMid', 'Middle', 'TRamp', 'Bridge', 'Upstairs', 'Kitchen', 'BackAlley'},
    'de_dust2': {'OutsideLong', 'LongDoors', 'TopofMid', 'UpperTunnel', 'OutsideTunnel', 'LowerTunnel', 'TunnelStairs'},
    'de_nuke': {'Lobby', 'Roof', 'Tunnels', 'Outside', 'Silo'},
    'de_ancient': {'TopofMid', 'TRamp', 'TAlley', 'OutsideA', 'Ruins', 'Water'},
    'de_anubis': {'Canal', 'Water', 'Bridge', 'TopofMid', 'TRamp', 'Ruins'},
    'de_cache': {'Garage', 'Boost', 'AMain', 'BMain', 'Sunroom'},
    'de_train': {'TMain', 'AMain', 'UpperB', 'LowerB', 'Popdog', 'Ivy'},
    'de_overpass': {'Fountain', 'Playground', 'Restroom', 'Monster', 'Canal', 'Water', 'Pipe'},
}


def classify_side_economy(match: dict, rnd: dict, side: str) -> dict:
    """Classify a side's buy tier from freeze-end equipment values or observed weapon fallback."""
    number = rnd['number']
    game_round = rnd.get('game_round', number)
    # Standard MR12 pistol rounds: round 1 and round 13.
    if game_round in (1, 13):
        return {
            'status': 'ok',
            'tier': 'pistol',
            'label_zh': '手枪局',
            'total_equipment': None,
            'mean_equipment': None,
            'source': 'game_round_rule',
        }

    roster = [pid for pid, s in rnd.get('players', {}).items() if s == side]
    wallets = match.get('economy', {}).get(str(number), {})
    equips = [
        float(wallets[pid]['equipment'])
        for pid in roster
        if pid in wallets and isinstance(wallets[pid].get('equipment'), (int, float))
        and math.isfinite(wallets[pid]['equipment'])
    ]
    if equips:
        total = round(sum(equips), 0)
        mean_eq = total / len(equips)
        full_threshold = 3900 if side == 'T' else 4300
        force_threshold = 2100 if side == 'T' else 2400
        half_threshold = 1100
        if mean_eq >= full_threshold:
            tier, zh = 'full_buy', '全起长枪局'
        elif mean_eq >= force_threshold:
            tier, zh = 'force_buy', '强起/半长枪局'
        elif mean_eq >= half_threshold:
            tier, zh = 'half_buy', '半起局'
        else:
            tier, zh = 'eco', '纯存钱局 (Eco)'
        return {
            'status': 'ok',
            'tier': tier,
            'label_zh': zh,
            'total_equipment': int(total),
            'mean_equipment': round(mean_eq, 1),
            'sampled_players': len(equips),
            'source': 'freeze_end_equipment',
        }

    # Fallback to observed purchases / fired weapons in the round if freeze-end economy table is absent.
    observed_weapons = set()
    for kind in ('shots', 'kills', 'damage'):
        for ev in match.get(kind, ()):
            if ev.get('round') == number and ev.get('side') == side and ev.get('weapon') in GUNS:
                observed_weapons.add(ev['weapon'])
    if observed_weapons:
        if observed_weapons & RIFLES_AND_AWP:
            return {'status': 'partial_weapon_fallback', 'tier': 'full_buy', 'label_zh': '长枪局（由开火武器推断）',
                    'total_equipment': None, 'mean_equipment': None, 'source': 'observed_weapons'}
        if observed_weapons & SMG_HEAVY_SCOUT:
            return {'status': 'partial_weapon_fallback', 'tier': 'force_buy', 'label_zh': '冲锋枪/沙鹰强起（由开火武器推断）',
                    'total_equipment': None, 'mean_equipment': None, 'source': 'observed_weapons'}
        return {'status': 'partial_weapon_fallback', 'tier': 'eco', 'label_zh': '手枪存钱局（由开火武器推断）',
                'total_equipment': None, 'mean_equipment': None, 'source': 'observed_weapons'}

    return {
        'status': 'missing_economy',
        'tier': 'unknown',
        'label_zh': '缺经济采样/无法核实',
        'total_equipment': None,
        'mean_equipment': None,
        'source': None,
    }


def _ct_snapshot_at(map_name: str | None, rnd: dict, round_frames: dict[int, list] | None,
                    players: dict[str, str], offset_s: float) -> dict:
    live_tick = rnd['live_tick']
    end_tick = rnd['end_tick']
    target = live_tick + int(offset_s * TICK_RATE)
    if target > end_tick:
        return {
            'status': 'round_ended_early',
            'label': f'回合在 +{offset_s:.0f}s 前已结束',
            'offset_s': offset_s,
            'tick': None,
            'alive_ct': None,
            'counts': None,
            'formation': None,
            'positions': [],
        }
    if not round_frames:
        return {
            'status': 'missing_sample',
            'label': '缺采样/无法核实',
            'offset_s': offset_s,
            'tick': None,
            'alive_ct': None,
            'counts': None,
            'formation': None,
            'positions': [],
        }
    sampled_tick, states = nearest_frame(round_frames, target, max_gap_ticks=TICK_RATE)
    if sampled_tick is None or not states:
        return {
            'status': 'missing_sample',
            'label': '缺采样/无法核实',
            'offset_s': offset_s,
            'tick': None,
            'alive_ct': None,
            'counts': None,
            'formation': None,
            'positions': [],
        }

    counts = {'A': 0, 'mid': 0, 'B': 0, 'CT': 0, 'T': 0}
    positions = []
    missing_xyz = 0
    for st in states:
        pid, side, alive = st[0], st[1], bool(st[2])
        if side != 'CT' or not alive:
            continue
        xyz = _valid_xyz(st[3:6])
        place_hint = st[11] if len(st) > 11 and isinstance(st[11], str) else None
        if xyz is None and not place_hint:
            missing_xyz += 1
            positions.append({
                'player_id': pid,
                'player_name': players.get(pid, pid),
                'position': None,
                'zone_id': None,
                'zone_zh': '缺采样/无法核实',
                'area': None,
                'weapon': st[9] if len(st) > 9 else None,
            })
            continue
        zinfo = lookup_zone(map_name, xyz, place_hint)
        raw_area = zinfo.get('area')
        folded = 'mid' if raw_area in ('mid', 'connector') else (raw_area if raw_area in counts else 'CT')
        counts[folded] += 1
        positions.append({
            'player_id': pid,
            'player_name': players.get(pid, pid),
            'position': [round(v, 1) for v in xyz] if xyz else None,
            'zone_id': zinfo.get('zone_id'),
            'zone_zh': zinfo.get('zh'),
            'area': raw_area,
            'folded_lane': folded,
            'weapon': st[9] if len(st) > 9 else None,
        })

    alive_ct = len(positions)
    if missing_xyz == alive_ct and alive_ct > 0:
        return {
            'status': 'missing_sample',
            'label': '缺坐标采样/无法核实',
            'offset_s': round((sampled_tick - live_tick) / TICK_RATE, 2),
            'tick': sampled_tick,
            'alive_ct': alive_ct,
            'counts': None,
            'formation': None,
            'positions': positions,
        }

    # Fold CT-spawn anchor players only into the summary string note while keeping exact counts transparent.
    formation = f"{counts['A']}-{counts['mid']}-{counts['B']}"
    if counts['CT']:
        formation_note = f"{formation}（另有 {counts['CT']} 人在 CT 出生区/机动转点位）"
    else:
        formation_note = formation

    return {
        'status': 'sampled',
        'label': formation_note,
        'offset_s': round((sampled_tick - live_tick) / TICK_RATE, 2),
        'tick': sampled_tick,
        'alive_ct': alive_ct,
        'missing_player_coords': missing_xyz,
        'counts': counts,
        'formation': formation,
        'positions': positions,
    }


def _detect_ct_early_pushes(match: dict, rnd: dict, round_frames: dict[int, list] | None,
                            map_name: str | None, players: dict[str, str]) -> list[dict]:
    """Detect CT players pushing into forward/T-contested zones or taking forward duels in 0..20s."""
    live_tick = rnd['live_tick']
    cutoff = min(rnd['end_tick'], live_tick + 20 * TICK_RATE)
    forward_zones = set(FORWARD_ZONES_BY_MAP.get(map_name or '', ()))
    pushes_by_player = {}

    if round_frames:
        for tick in sorted(t for t in round_frames if live_tick + 3 * TICK_RATE <= t <= cutoff):
            for st in round_frames[tick]:
                pid, side, alive = st[0], st[1], bool(st[2])
                if side != 'CT' or not alive or pid in pushes_by_player:
                    continue
                xyz = _valid_xyz(st[3:6])
                place_hint = st[11] if len(st) > 11 and isinstance(st[11], str) else None
                if xyz is None and not place_hint:
                    continue
                zinfo = lookup_zone(map_name, xyz, place_hint)
                zid = zinfo.get('zone_id')
                nav_id = zinfo.get('nav_zone_id')
                if zinfo.get('area') == 'T' or zid in forward_zones or nav_id in forward_zones:
                    # On Inferno Banana, only count deep Banana (y < 1950) as forward push rather than top-of-Banana sandbags.
                    if map_name == 'de_inferno' and (zid == 'Banana' or nav_id == 'Banana') and xyz and xyz[1] > 2050:
                        continue
                    pushes_by_player[pid] = {
                        'player_id': pid,
                        'player_name': players.get(pid, pid),
                        'tick': tick,
                        'offset_s': round((tick - live_tick) / TICK_RATE, 2),
                        'zone_id': zid,
                        'zone_zh': zinfo.get('zh'),
                        'area': zinfo.get('area'),
                        'position': [round(v, 1) for v in xyz] if xyz else None,
                        'source': 'replay_trajectory',
                    }

    # Event fallback: CT firing / dealing damage / dying inside forward/T zones before 20s.
    for kind in ('kills', 'damage'):
        for ev in match.get(kind, ()):
            if ev.get('round') != rnd['number'] or not (live_tick <= ev['tick'] <= cutoff):
                continue
            for role_id, role_side, pos_key in (
                (ev.get('actor_id'), ev.get('side'), 'position'),
                (ev.get('victim_id'), ev.get('victim_side'), 'victim_position'),
            ):
                if role_side != 'CT' or not role_id or role_id in pushes_by_player:
                    continue
                xyz = _valid_xyz(ev.get(pos_key))
                if not xyz:
                    continue
                zinfo = lookup_zone(map_name, xyz)
                if zinfo.get('area') == 'T' or zinfo.get('zone_id') in forward_zones or zinfo.get('nav_zone_id') in forward_zones:
                    pushes_by_player[role_id] = {
                        'player_id': role_id,
                        'player_name': players.get(role_id, role_id),
                        'tick': ev['tick'],
                        'offset_s': round((ev['tick'] - live_tick) / TICK_RATE, 2),
                        'zone_id': zinfo.get('zone_id'),
                        'zone_zh': zinfo.get('zh'),
                        'area': zinfo.get('area'),
                        'position': [round(v, 1) for v in xyz],
                        'source': f'{kind}_event',
                    }

    return sorted(pushes_by_player.values(), key=lambda item: item['tick'])


def _measure_ct_rotations(match: dict, rnd: dict, round_frames: dict[int, list] | None,
                          map_name: str | None, players: dict[str, str]) -> dict:
    """Measure CT rotation departure and arrival latencies after the primary site commit trigger."""
    number = rnd['number']
    live_tick = rnd['live_tick']
    end_tick = rnd['end_tick']

    # Determine earliest clear site-commit trigger (bomb plant, >=2 T site smokes/mollies within 8s, or T kill/fight on site).
    triggers = []
    for ev in match.get('c4', ()):
        if ev.get('round') == number and ev.get('action') == 'bomb_planted':
            xyz = _valid_xyz(ev.get('position'))
            site = lookup_zone(map_name, xyz).get('area') if xyz else None
            if site in ('A', 'B'):
                triggers.append((ev['tick'], site, 'bomb_planted', ev))

    site_util = defaultdict(list)
    for ev in match.get('utility', ()):
        if ev.get('round') == number and ev.get('side') == 'T' and ev.get('action') in ('start', 'detonate'):
            if ev.get('type') in ('smokegrenade', 'fire', 'flashbang'):
                xyz = _valid_xyz(ev.get('position'))
                if xyz:
                    area = lookup_zone(map_name, xyz).get('area')
                    if area in ('A', 'B'):
                        site_util[area].append(ev)
    for site, evs in site_util.items():
        evs.sort(key=lambda e: e['tick'])
        for i in range(len(evs) - 1):
            # Two execute utility effects landing on the same site within 8s.
            if evs[i + 1]['tick'] - evs[i]['tick'] <= 8 * TICK_RATE:
                triggers.append((evs[i + 1]['tick'], site, 't_site_utility_wave', evs[i + 1]))
                break

    for ev in sorted(match.get('kills', ()), key=lambda e: e['tick']):
        if ev.get('round') == number and ev.get('enemy'):
            for pos_key in ('victim_position', 'position'):
                xyz = _valid_xyz(ev.get(pos_key))
                if xyz:
                    area = lookup_zone(map_name, xyz).get('area')
                    if area in ('A', 'B'):
                        triggers.append((ev['tick'], area, 'site_kill_contact', ev))
                        break

    if not triggers:
        return {
            'status': 'no_site_trigger',
            'label': '本回合无明确的包点交火/爆弹/下包触发点',
            'trigger': None,
            'rotators': [],
            'median_departure_s': None,
            'median_arrival_s': None,
        }

    triggers.sort(key=lambda item: item[0])
    trig_tick, target_site, trig_kind, trig_ev = triggers[0]
    trig_info = {
        'tick': trig_tick,
        'offset_s': round((trig_tick - live_tick) / TICK_RATE, 2),
        'target_site': target_site,
        'kind': trig_kind,
        'event_id': trig_ev.get('id'),
    }

    if not round_frames:
        return {
            'status': 'missing_sample',
            'label': '缺位置采样/无法核实转点延迟',
            'trigger': trig_info,
            'rotators': [],
            'median_departure_s': None,
            'median_arrival_s': None,
        }

    base_tick, base_states = nearest_frame(round_frames, trig_tick, max_gap_ticks=2 * TICK_RATE)
    if base_tick is None or not base_states:
        return {
            'status': 'missing_sample',
            'label': '触发时刻附近缺位置采样/无法核实转点延迟',
            'trigger': trig_info,
            'rotators': [],
            'median_departure_s': None,
            'median_arrival_s': None,
        }

    later_ticks = sorted(t for t in round_frames if base_tick < t <= end_tick)
    rotators = []
    dep_values = []
    arr_values = []

    for st in base_states:
        pid, side, alive = st[0], st[1], bool(st[2])
        if side != 'CT' or not alive:
            continue
        start_xyz = _valid_xyz(st[3:6])
        place_hint = st[11] if len(st) > 11 and isinstance(st[11], str) else None
        if start_xyz is None and not place_hint:
            continue
        start_zone = lookup_zone(map_name, start_xyz, place_hint)
        if start_zone.get('area') == target_site:
            continue  # Already anchoring target site.

        depart_tick = None
        arrive_tick = None
        arrive_zone_zh = None
        for t in later_ticks:
            cur = next((row for row in round_frames[t] if row[0] == pid), None)
            if cur is None or not cur[2]:
                break
            cxyz = _valid_xyz(cur[3:6])
            chint = cur[11] if len(cur) > 11 and isinstance(cur[11], str) else None
            if cxyz is None and not chint:
                continue
            czone = lookup_zone(map_name, cxyz, chint)
            moved_far = (start_xyz is not None and cxyz is not None
                         and math.hypot(cxyz[0] - start_xyz[0], cxyz[1] - start_xyz[1]) >= 220.0)
            if depart_tick is None and (czone.get('zone_id') != start_zone.get('zone_id') or moved_far):
                depart_tick = t
            if czone.get('area') == target_site:
                arrive_tick = t
                arrive_zone_zh = czone.get('zh')
                if depart_tick is None:
                    depart_tick = t
                break

        dep_s = round(max(0.0, (depart_tick - trig_tick) / TICK_RATE), 2) if depart_tick is not None else None
        arr_s = round(max(0.0, (arrive_tick - trig_tick) / TICK_RATE), 2) if arrive_tick is not None else None
        if dep_s is not None:
            dep_values.append(dep_s)
        if arr_s is not None:
            arr_values.append(arr_s)
        rotators.append({
            'player_id': pid,
            'player_name': players.get(pid, pid),
            'from_zone_id': start_zone.get('zone_id'),
            'from_zone_zh': start_zone.get('zh'),
            'from_area': start_zone.get('area'),
            'departure_latency_s': dep_s,
            'arrival_latency_s': arr_s,
            'arrived_zone_zh': arrive_zone_zh,
            'rotated_to_site': arrive_tick is not None,
        })

    med_dep = round(median(dep_values), 2) if dep_values else None
    med_arr = round(median(arr_values), 2) if arr_values else None
    return {
        'status': 'sampled',
        'label': f'已测量 {len(rotators)} 名异区 CT 的转点响应',
        'trigger': trig_info,
        'rotators': rotators,
        'median_departure_s': med_dep,
        'median_arrival_s': med_arr,
    }


def recognize_ct_setup(match: dict, rnd: dict, round_frames: dict[int, list] | None,
                       utility_matches: dict) -> dict:
    """Recognize CT formation (+12s/+20s), stacks, early pushes, and rotation latencies."""
    map_name = normalize_map_name(match.get('map'))
    kb = load_map_kb(map_name)
    players = {p['id']: p['name'] for p in match.get('players', ())}
    economy = classify_side_economy(match, rnd, 'CT')

    snap_12 = _ct_snapshot_at(map_name, rnd, round_frames, players, 12.0)
    snap_20 = _ct_snapshot_at(map_name, rnd, round_frames, players, 20.0)
    pushes = _detect_ct_early_pushes(match, rnd, round_frames, map_name, players)
    rotations = _measure_ct_rotations(match, rnd, round_frames, map_name, players)

    ct_util = [
        item for item in utility_matches.get('matched', ())
        if item['evidence']['demo_record'].get('side') == 'CT'
        and (item['evidence']['demo_record'].get('landing_offset_s') or 999) <= 25.0
    ]

    primary_snap = snap_12 if snap_12['status'] == 'sampled' else snap_20
    if primary_snap['status'] != 'sampled':
        return {
            'status': 'missing_sample',
            'formation': None,
            'name_zh': '缺位置采样/无法核实 CT 阵型',
            'matched_kb_setup_id': None,
            'economy': economy,
            'snapshot_12s': snap_12,
            'snapshot_20s': snap_20,
            'stack': {'detected': None, 'site': None, 'count': None, 'note': '缺采样/无法核实'},
            'early_pushes': pushes,
            'rotations': rotations,
            'confidence': None,
            'confidence_level': None,
            'evidence': {
                'demo_record': {
                    'round': rnd['number'],
                    'early_ct_utility': [u['evidence']['demo_record'] for u in ct_util],
                    'observed_pushes': pushes,
                },
                'geometry_approximation': {'snapshot_12s_status': snap_12['status'], 'snapshot_20s_status': snap_20['status']},
                'tactical_inference': None,
            },
            'alternative_hypothesis': '当前回合无 +12s/+20s 玩家位置采样（或回合在采样点前已结束），无法核实 CT 初始分路站位。',
        }

    counts = primary_snap['counts']
    formation = primary_snap['formation']

    # Detect stack (>=3 CTs at A or B with >=4 alive CTs).
    stack_site = None
    stack_count = None
    if primary_snap['alive_ct'] >= 4:
        for site in ('A', 'B'):
            if counts[site] >= 3:
                stack_site = site
                stack_count = counts[site]
                break

    # Match against `<map>.json["ct_setups"]`.
    matched_setup = None
    if kb:
        best = None
        for setup in kb.get('ct_setups', ()):
            sc = setup.get('counts') or {}
            diff = (
                abs(counts['A'] - int(sc.get('A', 0)))
                + abs(counts['mid'] - int(sc.get('mid', 0)) - int(sc.get('connector', 0)))
                + abs(counts['CT'] - int(sc.get('CT', 0)))
                + abs(counts['B'] - int(sc.get('B', 0)))
            )
            zone_overlap = len(
                {p['zone_id'] for p in primary_snap['positions'] if p.get('zone_id')}
                & {pos.get('zone') for pos in setup.get('positions', ())}
            )
            score = (diff, -zone_overlap)
            if best is None or score < best[0]:
                best = (score, diff, zone_overlap, setup)
        if best and best[1] <= 1:
            matched_setup = best[3]

    conf = 0.86 if (snap_12['status'] == 'sampled' and snap_20['status'] == 'sampled') else 0.72
    if counts.get('CT', 0) > 0:
        conf -= 0.08
    if primary_snap.get('missing_player_coords', 0) > 0:
        conf -= 0.12
    conf = round(max(0.45, min(0.94, conf)), 2)
    level = 'high' if conf >= 0.80 else 'medium' if conf >= 0.62 else 'low'

    if matched_setup:
        name_zh = matched_setup['name_zh']
    elif stack_site:
        name_zh = f'{formation}（{stack_site} 区 {stack_count} 人重防/赌点）'
    else:
        name_zh = f'{formation} 防守阵型'

    if counts.get('CT', 0) > 0:
        alt = (
            f"在 +{primary_snap['offset_s']}s 采样时仍有 {counts['CT']} 名 CT 位于出生区/转点通道，可能还在跑位途中，"
            f"实际落位阵型可能在 +20s 变为 {snap_20.get('formation') or '另一分路'}。"
        )
    elif pushes:
        alt = (
            f"检测到 {len(pushes)} 名 CT 在前 20 秒前压争抢信息，+12s 站位数字仅反映瞬时切片，"
            "也可能是拿完首波前顶信息后立即退回常规默认防守。"
        )
    else:
        alt = (
            f"+12s 阵型为 {formation}，但录像不包含语音指挥，可能是按出生位就近落位或针对上回合对手习惯的临时微调。"
        )

    return {
        'status': 'ok',
        'formation': formation,
        'name_zh': name_zh,
        'matched_kb_setup_id': matched_setup['id'] if matched_setup else None,
        'economy': economy,
        'snapshot_12s': snap_12,
        'snapshot_20s': snap_20,
        'stack': {
            'detected': stack_site is not None,
            'site': stack_site,
            'count': stack_count,
            'note': f'{stack_site} 区重防 ({stack_count} 人)' if stack_site else '无明显单点 3+ 人堆叠',
        },
        'early_pushes': pushes,
        'rotations': rotations,
        'confidence': conf,
        'confidence_level': level,
        'evidence': {
            'demo_record': {
                'round': rnd['number'],
                'snapshot_12s_tick': snap_12.get('tick'),
                'snapshot_20s_tick': snap_20.get('tick'),
                'early_ct_utility': [
                    {
                        'lineup_id': u['matched_lineup_id'],
                        'name_zh': u['label'],
                        'tick': u['evidence']['demo_record']['landing_tick'],
                        'offset_s': u['evidence']['demo_record']['landing_offset_s'],
                        'player_name': u['evidence']['demo_record']['player_name'],
                    }
                    for u in ct_util
                ],
                'early_pushes': pushes,
            },
            'geometry_approximation': {
                'counts_12s': snap_12.get('counts'),
                'counts_20s': snap_20.get('counts'),
                'positions_12s': snap_12.get('positions'),
            },
            'tactical_inference': {
                'formation': formation,
                'matched_kb_setup': {
                    'id': matched_setup['id'],
                    'name_zh': matched_setup['name_zh'],
                    'when': matched_setup.get('when'),
                    'sources': matched_setup.get('sources', []),
                } if matched_setup else None,
            },
        },
        'alternative_hypothesis': alt,
    }


def _collect_t_presence_events(match: dict, rnd: dict, round_frames: dict[int, list] | None,
                               map_name: str | None, players: dict[str, str]) -> dict:
    """Gather T player zone transitions, lane diversity, bomb plant, and utility waves."""
    number = rnd['number']
    live_tick = rnd['live_tick']
    end_tick = rnd['end_tick']

    plants = [e for e in match.get('c4', ()) if e.get('round') == number and e.get('action') == 'bomb_planted']
    plant = plants[0] if plants else None
    plant_site = None
    plant_zone = None
    if plant:
        pxyz = _valid_xyz(plant.get('position'))
        if pxyz:
            plant_zone = lookup_zone(map_name, pxyz)
            if plant_zone.get('area') in ('A', 'B'):
                plant_site = plant_zone['area']

    # T utility detonations grouped by site/area and time.
    t_utils = []
    for ev in sorted(match.get('utility', ()), key=lambda e: e['tick']):
        if ev.get('round') != number or ev.get('side') != 'T':
            continue
        if ev.get('action') not in ('start', 'detonate') or ev.get('type') == 'decoy':
            continue
        xyz = _valid_xyz(ev.get('position'))
        zinfo = lookup_zone(map_name, xyz) if xyz else lookup_zone(map_name, None)
        t_utils.append({
            'event_id': ev.get('id'),
            'tick': ev['tick'],
            'offset_s': round((ev['tick'] - live_tick) / TICK_RATE, 2),
            'type': ev['type'],
            'actor_id': ev.get('actor_id'),
            'player_name': players.get(ev.get('actor_id'), ev.get('actor_id')),
            'position': list(xyz) if xyz else None,
            'zone_id': zinfo.get('zone_id'),
            'zone_zh': zinfo.get('zh'),
            'area': zinfo.get('area'),
        })

    # Kills & gunfights in the round.
    round_kills = [
        k for k in sorted(match.get('kills', ()), key=lambda e: e['tick'])
        if k.get('round') == number and k.get('enemy')
    ]
    first_contact_tick = None
    first_contact_area = None
    for kind in ('damage', 'kills'):
        for ev in match.get(kind, ()):
            if ev.get('round') != number or not ev.get('enemy'):
                continue
            if first_contact_tick is None or ev['tick'] < first_contact_tick:
                first_contact_tick = ev['tick']
                xyz = _valid_xyz(ev.get('victim_position')) or _valid_xyz(ev.get('position'))
                first_contact_area = lookup_zone(map_name, xyz).get('area') if xyz else None

    # Replay trajectory observations: early spread (12-30s), site entries, alive T at end.
    early_areas_by_player = defaultdict(set)
    early_zones_seen = Counter()
    site_entries = {'A': [], 'B': []}  # list of (tick, offset_s, pid, from_lane, zone_id)
    last_non_site_lane = {}
    last_lane_tick = {}
    alive_t_at_end = None
    end_t_areas = Counter()

    if round_frames:
        sorted_ticks = sorted(t for t in round_frames if live_tick <= t <= end_tick)
        seen_in_site = {'A': set(), 'B': set()}
        for t in sorted_ticks:
            off_s = (t - live_tick) / TICK_RATE
            for st in round_frames[t]:
                pid, side, alive = st[0], st[1], bool(st[2])
                if side != 'T' or not alive:
                    continue
                xyz = _valid_xyz(st[3:6])
                hint = st[11] if len(st) > 11 and isinstance(st[11], str) else None
                if xyz is None and not hint:
                    continue
                zinfo = lookup_zone(map_name, xyz, hint)
                area = zinfo.get('area')
                zid = zinfo.get('zone_id')
                nav_id = zinfo.get('nav_zone_id')
                if 10.0 <= off_s <= 32.0 and area in ('A', 'B', 'mid', 'connector'):
                    early_areas_by_player[pid].add('mid' if area == 'connector' else area)
                    if zid:
                        early_zones_seen[zid] += 1
                if area in ('mid', 'connector', 'CT', 'T') or (area in ('A', 'B') and not _is_core_site_zone(zid, nav_id, area)):
                    last_lane_tick[pid] = t
                if area in ('mid', 'connector'):
                    last_non_site_lane[pid] = 'mid_connector'
                elif area == 'CT':
                    last_non_site_lane[pid] = 'ct_flank'
                elif area == 'T':
                    last_non_site_lane[pid] = 'unknown'
                elif area in ('A', 'B') and not _is_core_site_zone(zid, nav_id, area):
                    # Staging in outer A/B main lane (e.g. TRamp, Palace, Apartments, Banana, LongDoors, B Tunnels).
                    last_non_site_lane[pid] = f'{area}_main'
                elif area in ('A', 'B') and _is_core_site_zone(zid, nav_id, area):
                    # A previous mid sighting cannot establish the player's route
                    # after a large gap, a return to spawn or a move to the other site.
                    origin_lane = last_non_site_lane.get(pid, 'unknown')
                    if t - last_lane_tick.get(pid, t) > 18 * TICK_RATE or origin_lane not in (
                        f'{area}_main', 'mid_connector', 'ct_flank',
                    ):
                        origin_lane = 'unknown'
                    if zid in ('Jungle', 'Connector', 'Stairs', 'Arch', 'Library', 'Catwalk', 'ShortStairs',
                               'MidDoors', 'CTSpawn', 'Heaven', 'Vent', 'Vents', 'Secret', 'SideHall', 'Highway'):
                        origin_lane = 'mid_connector'
                    if pid not in seen_in_site[area]:
                        seen_in_site[area].add(pid)
                        site_entries[area].append({
                            'tick': t,
                            'offset_s': round(off_s, 2),
                            'player_id': pid,
                            'player_name': players.get(pid, pid),
                            'lane': origin_lane,
                            'zone_id': zid,
                            'zone_zh': zinfo.get('zh'),
                        })

        if sorted_ticks:
            end_states = round_frames[sorted_ticks[-1]]
            alive_ts = [st for st in end_states if st[1] == 'T' and st[2]]
            alive_t_at_end = len(alive_ts)
            for st in alive_ts:
                xyz = _valid_xyz(st[3:6])
                hint = st[11] if len(st) > 11 and isinstance(st[11], str) else None
                if xyz or hint:
                    a = lookup_zone(map_name, xyz, hint).get('area')
                    if a:
                        end_t_areas[a] += 1
    else:
        # Discrete fallback from kills/shots/c4 when replay is absent.
        t_roster = {pid for pid, s in rnd.get('players', {}).items() if s == 'T'}
        t_deaths = {
            k['victim_id'] for k in match.get('kills', ())
            if k.get('round') == number and k.get('victim_side') == 'T' and k.get('victim_id')
        }
        if len(t_roster) == 5:
            alive_t_at_end = len(t_roster - t_deaths)
        for kind in ('shots', 'kills', 'damage', 'c4'):
            for ev in match.get(kind, ()):
                if ev.get('round') != number or ev.get('side') != 'T':
                    continue
                xyz = _valid_xyz(ev.get('position'))
                if not xyz:
                    continue
                off_s = (ev['tick'] - live_tick) / TICK_RATE
                zinfo = lookup_zone(map_name, xyz)
                area = zinfo.get('area')
                zid = zinfo.get('zone_id')
                if 10.0 <= off_s <= 32.0 and area in ('A', 'B', 'mid', 'connector'):
                    early_areas_by_player[ev.get('actor_id')].add('mid' if area == 'connector' else area)
                    if zid:
                        early_zones_seen[zid] += 1
                if area in ('A', 'B'):
                    lane = 'mid_connector' if zid in (
                        'Jungle', 'Connector', 'Stairs', 'Arch', 'Library', 'Catwalk', 'ShortStairs', 'CTSpawn'
                    ) else f'{area}_main'
                    site_entries[area].append({
                        'tick': ev['tick'],
                        'offset_s': round(off_s, 2),
                        'player_id': ev.get('actor_id'),
                        'player_name': players.get(ev.get('actor_id'), ev.get('actor_id')),
                        'lane': lane,
                        'zone_id': zid,
                        'zone_zh': zinfo.get('zh'),
                    })

    return {
        'plant': plant,
        'plant_site': plant_site,
        'plant_zone': plant_zone,
        't_utils': t_utils,
        'round_kills': round_kills,
        'first_contact_tick': first_contact_tick,
        'first_contact_s': round((first_contact_tick - live_tick) / TICK_RATE, 2) if first_contact_tick else None,
        'first_contact_area': first_contact_area,
        'early_areas_by_player': early_areas_by_player,
        'early_zones_seen': early_zones_seen,
        'site_entries': site_entries,
        'alive_t_at_end': alive_t_at_end,
        'end_t_areas': end_t_areas,
    }


def _find_utility_wave(t_utils: list[dict], site: str, window_s: float = 15.0) -> list[dict]:
    """Find the densest burst of T utility landing on `site` (or CT choke adjacent to `site`)."""
    site_evs = [u for u in t_utils if u.get('area') == site]
    if not site_evs:
        return []
    best = []
    for i, start in enumerate(site_evs):
        cluster = [u for u in site_evs[i:] if u['offset_s'] - start['offset_s'] <= window_s]
        if len(cluster) > len(best):
            best = cluster
    return best


def classify_t_strategy(match: dict, rnd: dict, round_frames: dict[int, list] | None,
                        utility_matches: dict) -> dict:
    """Classify the round's T-side strategy into one of:
    `default` / `rush` / `execute` / `split` / `fake` / `contact_late` / `save`.
    """
    map_name = normalize_map_name(match.get('map'))
    kb = load_map_kb(map_name)
    players = {p['id']: p['name'] for p in match.get('players', ())}
    live_tick = rnd['live_tick']
    duration_s = round((rnd['end_tick'] - live_tick) / TICK_RATE, 2)
    economy = classify_side_economy(match, rnd, 'T')
    obs = _collect_t_presence_events(match, rnd, round_frames, map_name, players)
    has_replay = bool(round_frames)

    matched_t_lineups = [
        item for item in utility_matches.get('matched', ())
        if item['evidence']['demo_record'].get('side') == 'T'
    ]
    matched_lineup_ids = {item['matched_lineup_id'] for item in matched_t_lineups}

    wave_a = _find_utility_wave(obs['t_utils'], 'A')
    wave_b = _find_utility_wave(obs['t_utils'], 'B')
    entries_a = obs['site_entries']['A']
    entries_b = obs['site_entries']['B']

    # Determine primary attacked site (`target_site`): plant site wins, else site with more entries + utility.
    if obs['plant_site'] in ('A', 'B'):
        target_site = obs['plant_site']
    else:
        score_a = len({e['player_id'] for e in entries_a}) * 2 + len(wave_a)
        score_b = len({e['player_id'] for e in entries_b}) * 2 + len(wave_b)
        if score_a > score_b and score_a >= 2:
            target_site = 'A'
        elif score_b > score_a and score_b >= 2:
            target_site = 'B'
        else:
            target_site = None

    other_site = 'B' if target_site == 'A' else ('A' if target_site == 'B' else None)
    target_entries = obs['site_entries'].get(target_site, []) if target_site else []
    target_wave = wave_a if target_site == 'A' else (wave_b if target_site == 'B' else [])
    other_wave = wave_b if target_site == 'A' else (wave_a if target_site == 'B' else [])

    distinct_early_lanes = set().union(*obs['early_areas_by_player'].values()) if obs['early_areas_by_player'] else set()
    had_early_default = len(distinct_early_lanes) >= 2 and len(obs['early_areas_by_player']) >= 3

    # Check 1: SAVE (no bomb plant, time ran out or surviving Ts retreated/stayed out of sites at round end after losses).
    t_deaths = [k for k in obs['round_kills'] if k.get('victim_side') == 'T']
    last_combat_s = round((obs['round_kills'][-1]['tick'] - live_tick) / TICK_RATE, 2) if obs['round_kills'] else 0.0
    no_late_site_presence = (obs['end_t_areas'].get('A', 0) + obs['end_t_areas'].get('B', 0)) == 0
    is_save = (
        obs['plant'] is None
        and rnd.get('winner_side') == 'CT'
        and (obs['alive_t_at_end'] or 0) >= 1
        and duration_s >= 75.0
        and (len(t_deaths) >= 2 or duration_s >= 105.0)
        and (no_late_site_presence or (duration_s - last_combat_s) >= 15.0)
    )

    # Check 2: RUSH (>=3 distinct T players entering target_site within <=22s, or plant <=28s with minimal early spread).
    early_target_players = {e['player_id'] for e in target_entries if e['offset_s'] <= 22.5 and e['player_id']}
    plant_offset_s = round((obs['plant']['tick'] - live_tick) / TICK_RATE, 2) if obs['plant'] else None
    is_rush = bool(
        target_site and (
            len(early_target_players) >= 3
            or (len(early_target_players) >= 2 and plant_offset_s is not None and plant_offset_s <= 28.0)
        )
        and len(distinct_early_lanes - {target_site}) <= 1
    )

    # Check 3: FAKE (>=2 T utility effects at `other_site` >=5s BEFORE main commit/plant at `target_site`, with <=1 T entering `other_site`).
    commit_s = (
        min([e['offset_s'] for e in target_entries] or [999.0])
        if target_entries else (plant_offset_s or 999.0)
    )
    early_other_util = [u for u in other_wave if u['offset_s'] <= commit_s + 2.0]
    other_site_players = {e['player_id'] for e in obs['site_entries'].get(other_site or '', ()) if e['player_id']}
    target_site_players = {e['player_id'] for e in target_entries if e['player_id']}
    is_fake = bool(
        target_site and other_site
        and len(early_other_util) >= 2
        and len(other_site_players) <= 1
        and (len(target_site_players) >= 2 or obs['plant_site'] == target_site)
        and early_other_util[0]['offset_s'] + 4.0 <= (plant_offset_s or commit_s + 6.0)
    )

    # Check 4: SPLIT (T players converge on `target_site` from >=2 distinct macro lanes within an 18s window).
    is_split = False
    split_lanes = []
    if target_site and len(target_entries) >= 2:
        sorted_ent = sorted(target_entries, key=lambda e: e['offset_s'])
        for i, first in enumerate(sorted_ent):
            window = [e for e in sorted_ent[i:] if e['offset_s'] - first['offset_s'] <= 18.0]
            window = [e for e in window if e['lane'] != 'unknown']
            lanes = sorted({e['lane'] for e in window})
            players_in_window = {e['player_id'] for e in window if e['player_id']}
            if len(lanes) >= 2 and len(players_in_window) >= 2 and ('mid_connector' in lanes or 'ct_flank' in lanes):
                is_split = True
                split_lanes = lanes
                break

    # Check 5: EXECUTE (coordinated utility burst >=2 pieces on `target_site` or >=2 matched execute lineups for `target_site` + site push/plant).
    matched_site_exec_utils = [
        u for u in matched_t_lineups
        if u.get('site') == target_site and u.get('phase') in ('execute', 'default')
    ]
    is_execute = bool(
        target_site and (
            (len(target_wave) >= 2 and (len(target_site_players) >= 2 or obs['plant_site'] == target_site))
            or (len(matched_site_exec_utils) >= 2 and (len(target_site_players) >= 1 or obs['plant_site'] == target_site))
        )
    )

    # Check 6: CONTACT_LATE (first site entry or first enemy contact >= 42s with <=1 T utility landing on target site beforehand).
    first_commit_s = min(
        [x for x in (commit_s if commit_s < 900 else None, obs['first_contact_s'], plant_offset_s) if x is not None],
        default=None,
    )
    pre_commit_site_smokes = [
        u for u in target_wave
        if u['type'] == 'smokegrenade' and first_commit_s is not None and u['offset_s'] <= first_commit_s + 1.0
    ]
    is_contact_late = bool(
        not is_save and not is_execute and not is_fake and not is_rush
        and (
            (commit_s < 900 and commit_s >= 44.0 and len(pre_commit_site_smokes) <= 1)
            or (first_commit_s is not None and first_commit_s >= 45.0 and len(target_wave) <= 1)
        )
    )

    # Priority resolution into canonical archetype + multi-phase timeline.
    phases = []
    if had_early_default and not is_rush:
        phases.append({'phase': 'opening', 'window_s': [0, 32], 'archetype': 'default', 'lanes': sorted(distinct_early_lanes)})

    if is_save and not is_execute and not is_rush and not is_split:
        archetype = 'save'
        name_zh = 'T 方保枪 / 放弃进攻 (Save)'
    elif is_rush:
        archetype = 'rush'
        name_zh = f'{target_site} 区快攻提速 (Rush {target_site})'
        phases.append({'phase': 'commit', 'window_s': [0, 24], 'archetype': 'rush', 'site': target_site})
    elif is_fake:
        archetype = 'fake'
        name_zh = f'假打 {other_site} 转攻 {target_site} (Fake {other_site} → {target_site})'
        phases.append({'phase': 'deception', 'archetype': 'fake', 'fake_site': other_site, 'real_site': target_site})
    elif is_split:
        archetype = 'split'
        name_zh = f'{target_site} 区多路夹击 ({target_site} Split)'
        phases.append({'phase': 'commit', 'archetype': 'split', 'site': target_site, 'lanes': split_lanes})
    elif is_execute:
        archetype = 'execute'
        name_zh = f'{target_site} 区道具爆弹进攻 ({target_site} Execute)'
        w_start = round(target_wave[0]['offset_s'], 1) if target_wave else round(commit_s, 1)
        phases.append({'phase': 'commit', 'window_s': [w_start, round(w_start + 18.0, 1)], 'archetype': 'execute', 'site': target_site})
    elif is_contact_late:
        archetype = 'contact_late'
        site_prefix = f'{target_site} 区' if target_site else ''
        name_zh = f'{site_prefix}晚点静摸/干拉接触 (Late Contact)'
        phases.append({'phase': 'commit', 'archetype': 'contact_late', 'site': target_site})
    else:
        archetype = 'default'
        site_suffix = f'（后续偏向 {target_site}）' if target_site else ''
        name_zh = f'默认控图拿首杀/打补枪 (Default){site_suffix}'
        if not phases:
            phases.append({'phase': 'opening', 'archetype': 'default', 'lanes': sorted(distinct_early_lanes)})

    if is_save and archetype != 'save':
        phases.append({'phase': 'ending', 'archetype': 'save', 'alive_t': obs['alive_t_at_end']})

    # Match against `<map>.json` tactics entries (`executes`, `fakes`, `t_defaults`).
    matched_kb_entry = None
    if kb:
        if archetype in ('execute', 'split', 'rush') and target_site:
            candidates = [e for e in kb.get('executes', ()) if e.get('site') == target_site]
            best_exec = None
            for ex in candidates:
                ex_utils = set(ex.get('utility', ()))
                overlap = len(ex_utils & matched_lineup_ids)
                kind_bonus = 2 if ex.get('kind') == archetype else 0
                score = overlap * 3 + kind_bonus
                if best_exec is None or score > best_exec[0]:
                    best_exec = (score, overlap, ex)
            if best_exec and (best_exec[0] >= 2 or len(candidates) == 1):
                matched_kb_entry = {
                    'section': 'executes',
                    'id': best_exec[2]['id'],
                    'name_zh': best_exec[2]['name_zh'],
                    'matched_utility_ids': sorted(set(best_exec[2].get('utility', ())) & matched_lineup_ids),
                    'sources': best_exec[2].get('sources', []),
                }
        elif archetype == 'fake' and target_site and other_site:
            for fk in kb.get('fakes', ()):
                if fk.get('fake_site') == other_site and fk.get('real_site') == target_site:
                    matched_kb_entry = {
                        'section': 'fakes',
                        'id': fk['id'],
                        'name_zh': fk['name_zh'],
                        'sources': fk.get('sources', []),
                    }
                    break
        elif archetype == 'default':
            best_def = None
            for td in kb.get('t_defaults', ()):
                z_overlap = len(set(td.get('early_zones', ())) & set(obs['early_zones_seen']))
                u_overlap = len(set(td.get('utility', ())) & matched_lineup_ids)
                score = z_overlap + u_overlap * 2
                if best_def is None or score > best_def[0]:
                    best_def = (score, td)
            if best_def:
                matched_kb_entry = {
                    'section': 't_defaults',
                    'id': best_def[1]['id'],
                    'name_zh': best_def[1]['name_zh'],
                    'sources': best_def[1].get('sources', []),
                }

    # Calibrate confidence & explicit alternative hypothesis (3-evidence-layer honesty).
    base_conf = {
        'rush': 0.87,
        'execute': 0.85,
        'split': 0.83,
        'fake': 0.76,
        'save': 0.86,
        'contact_late': 0.74,
        'default': 0.78,
    }[archetype]
    if not has_replay:
        base_conf -= 0.18
    if matched_kb_entry and matched_kb_entry.get('matched_utility_ids'):
        base_conf += 0.06
    if not obs['t_utils'] and archetype not in ('save', 'contact_late', 'rush'):
        base_conf -= 0.08
    conf = round(max(0.40, min(0.95, base_conf)), 2)
    level = 'high' if conf >= 0.80 else 'medium' if conf >= 0.62 else 'low'

    if not has_replay:
        alt = (
            '本回合缺少逐帧位置采样（replay），分类仅基于离散的交火、道具落点与 C4 事件推断；'
            '未开火/未投掷选手的真实走位路线无法核实。'
        )
    elif archetype == 'fake':
        alt = (
            f'虽然 {other_site} 区先出现 {len(early_other_util)} 颗 T 道具随后主力在 {target_site} 区进点/下包，'
            f'但录像无队内语音，也可能是原计划打 {other_site} 受阻（如听到重防或吃反清道具）后临场转点，而非预设假打。'
        )
    elif archetype == 'execute':
        alt = (
            f'{target_site} 区观察到集中道具波次与进点，但部分早期默认控图动作与直接爆弹在时间上连续，'
            '也可能是默认控图拿到信息优势后临时组织的第二时间爆弹，而非开局既定的一波战术。'
        )
    elif archetype == 'split':
        alt = (
            f'多条路线（{", ".join(split_lanes)}）在相近窗口进入 {target_site} 区，'
            '也可能是单侧队员断后骚扰时顺势跟进补枪，而非严格同步计时的预设夹击。'
        )
    elif archetype == 'rush':
        alt = (
            f'前 22 秒内多名 T 快速抵达 {target_site} 区入口，也可能是抢占前点默认控制权时与前压 CT 直接发生人数交换并顺势进点。'
        )
    elif archetype == 'save':
        alt = (
            '回合末存活 T 未下包且远离包点交火，也可能是尝试残局静摸找落单 CT 未果而耗尽时间，录像无法直接确认保枪口令。'
        )
    elif archetype == 'contact_late':
        alt = (
            '中后期在少烟/无爆弹铺垫下发生首次深度接触，也可能是 T 方此前道具已在默认控图阶段耗尽后的被迫干拉。'
        )
    else:
        alt = (
            '前期呈多路分散默认占位，回合在成型爆弹前已由局部对枪决定走向；无法从录像得知若未减员原计划进攻哪个包点。'
        )

    return {
        'status': 'ok' if has_replay else 'degraded_no_replay',
        'archetype': archetype,
        'target_site': target_site,
        'fake_site': other_site if archetype == 'fake' else None,
        'name_zh': name_zh,
        'economy': economy,
        'phases': phases,
        'matched_kb_entry': matched_kb_entry,
        'confidence': conf,
        'confidence_level': level,
        'evidence': {
            'demo_record': {
                'round': rnd['number'],
                'duration_s': duration_s,
                'winner_side': rnd.get('winner_side'),
                'end_reason': rnd.get('end_reason'),
                'replay_sampled': has_replay,
                'first_contact_s': obs['first_contact_s'],
                'first_contact_area': obs['first_contact_area'],
                'bomb_planted': obs['plant'] is not None,
                'plant_tick': obs['plant']['tick'] if obs['plant'] else None,
                'plant_offset_s': plant_offset_s,
                'alive_t_at_end': obs['alive_t_at_end'],
                't_utility_events': obs['t_utils'],
            },
            'geometry_approximation': {
                'plant_site': obs['plant_site'],
                'plant_zone': obs['plant_zone'].get('zone_id') if obs['plant_zone'] else None,
                'early_lanes_10_32s': sorted(distinct_early_lanes),
                'early_top_zones': [z for z, _ in obs['early_zones_seen'].most_common(6)],
                'site_entries_A': entries_a,
                'site_entries_B': entries_b,
            },
            'tactical_inference': {
                'archetype': archetype,
                'target_site': target_site,
                'matched_kb_entry': matched_kb_entry,
                'matched_standard_utility': [
                    {
                        'lineup_id': item['matched_lineup_id'],
                        'name_zh': item['label'],
                        'site': item.get('site'),
                        'phase': item.get('phase'),
                        'offset_s': item['evidence']['demo_record']['landing_offset_s'],
                        'player_name': item['evidence']['demo_record']['player_name'],
                        'confidence': item['confidence'],
                    }
                    for item in matched_t_lineups
                ],
            },
        },
        'alternative_hypothesis': alt,
    }


def analyze_post_plant_and_retake(match: dict, rnd: dict, round_frames: dict[int, list] | None,
                                  utility_matches: dict) -> dict:
    """Analyze post-plant T positions and CT retake vs CT save after `bomb_planted`."""
    number = rnd['number']
    live_tick = rnd['live_tick']
    end_tick = rnd['end_tick']
    map_name = normalize_map_name(match.get('map'))
    kb = load_map_kb(map_name)
    players = {p['id']: p['name'] for p in match.get('players', ())}

    plants = [e for e in match.get('c4', ()) if e.get('round') == number and e.get('action') == 'bomb_planted']
    if not plants:
        return {'planted': False, 'status': 'no_plant'}

    plant = plants[0]
    plant_tick = plant['tick']
    defused = any(e.get('round') == number and e.get('action') == 'bomb_defused' for e in match.get('c4', ()))
    exploded = any(e.get('round') == number and e.get('action') == 'bomb_exploded' for e in match.get('c4', ()))

    pxyz = _valid_xyz(plant.get('position'))
    pzone = lookup_zone(map_name, pxyz) if pxyz else lookup_zone(map_name, None)
    site = pzone.get('area') if pzone.get('area') in ('A', 'B') else None

    post_kills = [
        k for k in match.get('kills', ())
        if k.get('round') == number and k.get('enemy') and k['tick'] >= plant_tick
    ]
    post_ct_util = [
        e for e in match.get('utility', ())
        if e.get('round') == number and e.get('side') == 'CT'
        and e.get('action') in ('start', 'detonate') and e['tick'] >= plant_tick
    ]

    t_post_positions = []
    ct_retake_entries = []
    alive_at_plant = None
    alive_ct_at_end = None

    if round_frames:
        pt_frame_tick, pt_states = nearest_frame(round_frames, plant_tick, max_gap_ticks=2 * TICK_RATE)
        if pt_states:
            alive_at_plant = {
                'T': sum(1 for s in pt_states if s[1] == 'T' and s[2]),
                'CT': sum(1 for s in pt_states if s[1] == 'CT' and s[2]),
            }
        hold_tick, hold_states = nearest_frame(
            round_frames, min(end_tick, plant_tick + 4 * TICK_RATE), max_gap_ticks=2 * TICK_RATE
        )
        if hold_states:
            for st in hold_states:
                if st[1] == 'T' and st[2]:
                    xyz = _valid_xyz(st[3:6])
                    hint = st[11] if len(st) > 11 and isinstance(st[11], str) else None
                    zinfo = lookup_zone(map_name, xyz, hint)
                    t_post_positions.append({
                        'player_id': st[0],
                        'player_name': players.get(st[0], st[0]),
                        'zone_id': zinfo.get('zone_id'),
                        'zone_zh': zinfo.get('zh'),
                        'area': zinfo.get('area'),
                    })

        seen_ct = set()
        for t in sorted(tk for tk in round_frames if plant_tick < tk <= end_tick):
            for st in round_frames[t]:
                if st[1] != 'CT' or not st[2] or st[0] in seen_ct:
                    continue
                xyz = _valid_xyz(st[3:6])
                hint = st[11] if len(st) > 11 and isinstance(st[11], str) else None
                zinfo = lookup_zone(map_name, xyz, hint)
                if site and zinfo.get('area') == site:
                    seen_ct.add(st[0])
                    ct_retake_entries.append({
                        'player_id': st[0],
                        'player_name': players.get(st[0], st[0]),
                        'tick': t,
                        'after_plant_s': round((t - plant_tick) / TICK_RATE, 2),
                        'zone_id': zinfo.get('zone_id'),
                        'zone_zh': zinfo.get('zh'),
                    })
        last_tick = max(round_frames)
        alive_ct_at_end = sum(1 for s in round_frames[last_tick] if s[1] == 'CT' and s[2])

    # Classify CT decision: retake_attempt vs ct_save vs all_ct_eliminated_before_plant.
    if alive_at_plant and alive_at_plant['CT'] == 0:
        ct_decision = 'no_ct_alive'
        decision_zh = '下包时 CT 已全灭'
    elif defused or ct_retake_entries or len(post_kills) >= 1 and (alive_ct_at_end == 0 or len(post_ct_util) >= 1):
        # Refine: if >=1 CT survived explosion without ever entering site and without defuse, it's a CT save (possibly with exit frags).
        if exploded and (alive_ct_at_end or 0) >= 1 and not ct_retake_entries:
            ct_decision = 'ct_save'
            decision_zh = f'CT 保枪 ({alive_ct_at_end} 人存活未进点拆包)'
        else:
            ct_decision = 'retake_attempt'
            decision_zh = 'CT 组织回防 (Retake)'
    elif (alive_ct_at_end or 0) >= 1:
        ct_decision = 'ct_save'
        decision_zh = f'CT 保枪 ({alive_ct_at_end} 人存活)'
    else:
        ct_decision = 'unknown_without_replay' if not round_frames else 'retake_attempt'
        decision_zh = '缺位置采样/无法核实回防或保枪' if not round_frames else 'CT 回防交火'

    matched_retake = None
    matched_post_plant = None
    if kb and site:
        retakes = [r for r in kb.get('retakes', ()) if r.get('site') == site]
        if retakes:
            matched_retake = {'id': retakes[0]['id'], 'name_zh': retakes[0]['name_zh'], 'sources': retakes[0].get('sources', [])}
        posts = [p for p in kb.get('post_plant', ()) if p.get('site') == site]
        if posts:
            matched_post_plant = {'id': posts[0]['id'], 'name_zh': posts[0]['name_zh'], 'sources': posts[0].get('sources', [])}

    conf = 0.84 if round_frames else 0.60
    alt = (
        '下包后 CT 有交火记录但最终存活离开，可能是尝试回防拿首杀失败后中途改保枪（半回防转保枪）。'
        if ct_decision == 'ct_save' and post_kills
        else '回防与保枪由下包后存活轨迹、进点记录和拆包/爆炸事件判定，录像不含队内保枪口令。'
    )

    return {
        'planted': True,
        'status': 'ok' if round_frames else 'degraded_no_replay',
        'plant_tick': plant_tick,
        'plant_offset_s': round((plant_tick - live_tick) / TICK_RATE, 2),
        'site': site or '缺坐标/无法核实包点',
        'plant_zone': pzone.get('zone_id'),
        'alive_at_plant': alive_at_plant,
        'outcome': 'defused' if defused else ('exploded' if exploded else 'elimination'),
        't_post_plant_positions': t_post_positions if round_frames else '缺采样/无法核实',
        'ct_decision': ct_decision,
        'ct_decision_zh': decision_zh,
        'ct_retake_entries': ct_retake_entries,
        'post_plant_ct_utility_count': len(post_ct_util),
        'matched_kb_post_plant': matched_post_plant,
        'matched_kb_retake': matched_retake,
        'confidence': conf,
        'confidence_level': 'high' if conf >= 0.80 else 'medium',
        'evidence': {
            'demo_record': {
                'plant_event_id': plant.get('id'),
                'plant_tick': plant_tick,
                'planter_id': plant.get('actor_id'),
                'planter_name': players.get(plant.get('actor_id'), plant.get('actor_id')),
                'post_plant_kills': len(post_kills),
                'post_plant_ct_utility': len(post_ct_util),
                'defused': defused,
                'exploded': exploded,
            },
            'geometry_approximation': {
                'site': site,
                't_hold_zones': [p['zone_id'] for p in t_post_positions if p.get('zone_id')],
                'ct_entry_zones': [e['zone_id'] for e in ct_retake_entries if e.get('zone_id')],
            },
            'tactical_inference': {
                'ct_decision': ct_decision,
                'matched_kb_post_plant': matched_post_plant,
                'matched_kb_retake': matched_retake,
            },
        },
        'alternative_hypothesis': alt,
    }
