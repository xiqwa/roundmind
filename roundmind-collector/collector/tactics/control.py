"""Per-round macro map-control timeline built from replay snapshots and recorded events."""
from __future__ import annotations

from bisect import bisect_left

from ..effects import round_effects
from ..replay import TICK_RATE
from .kb import normalize_map_name
from .zones import _valid_xyz, lookup_zone

MACRO_AREAS = ('A', 'mid', 'connector', 'B', 'T', 'CT')
CONTESTED_AREAS = ('A', 'mid', 'connector', 'B')
SLICE_STEP_SECONDS = 4.0
FRAME_TOLERANCE_TICKS = 48  # 0.75s tolerance around target checkpoint


def nearest_frame(round_frames: dict[int, list] | None, target_tick: int,
                  max_gap_ticks: int = FRAME_TOLERANCE_TICKS) -> tuple[int | None, list | None]:
    """Find the closest sampled tick within `max_gap_ticks` of `target_tick`."""
    if not round_frames:
        return None, None
    sorted_ticks = sorted(round_frames)
    idx = bisect_left(sorted_ticks, target_tick)
    candidates = []
    if idx < len(sorted_ticks):
        candidates.append(sorted_ticks[idx])
    if idx > 0:
        candidates.append(sorted_ticks[idx - 1])
    best = min(candidates, key=lambda t: abs(t - target_tick), default=None)
    if best is None or abs(best - target_tick) > max_gap_ticks:
        return None, None
    return best, round_frames[best]


def _discrete_sightings(match: dict, rnd: dict, map_name: str | None) -> list[dict]:
    """Extract Demo-record coordinate sightings when continuous replay frames are unavailable."""
    number = rnd['number']
    live = rnd['live_tick']
    players = {p['id']: p['name'] for p in match.get('players', ())}
    sightings = []
    for kind in ('kills', 'damage', 'utility', 'c4'):
        for ev in match.get(kind, ()):
            if ev.get('round') != number:
                continue
            if kind == 'utility' and ev.get('action') not in ('throw', 'start', 'detonate'):
                continue
            pos = ev.get('position')
            xyz = _valid_xyz(pos)
            zone = lookup_zone(map_name, xyz) if xyz else lookup_zone(map_name, None)
            sightings.append({
                'tick': ev['tick'],
                'offset_s': round((ev['tick'] - live) / TICK_RATE, 2),
                'kind': kind,
                'action': ev.get('action') or kind,
                'side': ev.get('side'),
                'actor_id': ev.get('actor_id'),
                'player_name': players.get(ev.get('actor_id'), ev.get('actor_id')),
                'zone_id': zone.get('zone_id'),
                'zone_zh': zone.get('zh'),
                'area': zone.get('area'),
                'evidence_layer': 'demo_record' if zone.get('evidence_layer') == 'demo_record' else 'geometry_approximation',
            })
    sightings.sort(key=lambda row: row['tick'])
    return sightings


def build_round_control_timeline(match: dict, rnd: dict, round_frames: dict[int, list] | None) -> dict:
    """Construct a per-round map-control timeline across macro areas.

    Never emits silent zeros when replay sampling is missing: reports `sampling_status='missing_replay'`
    with explicit Chinese label `'缺位置采样/无法核实连续控图时间线'` and falls back to discrete Demo-record events.
    """
    map_name = normalize_map_name(match.get('map'))
    number = rnd['number']
    live_tick = rnd['live_tick']
    end_tick = rnd['end_tick']
    players = {p['id']: p['name'] for p in match.get('players', ())}

    plants = [
        e for e in match.get('c4', ())
        if e.get('round') == number and e.get('action') == 'bomb_planted'
    ]
    plant_tick = plants[0]['tick'] if plants else None

    if not round_frames:
        return {
            'round': number,
            'sampling_status': 'missing_replay',
            'status_label': '缺位置采样/无法核实连续控图时间线',
            'slices': [],
            'summary': {
                'mid_control_15_30s': '缺采样/无法核实',
                'first_site_entry': None,
                'peak_t_contested_areas': None,
            },
            'discrete_event_sightings': _discrete_sightings(match, rnd, map_name),
            'honesty_note': '当前回合缺少逐帧位置采样（replay），连续区域控图标记为无法核实，仅列出离散事件坐标记录。',
        }

    effects = round_effects(match, number)
    combat_ticks_by_area: list[tuple[int, str]] = []
    for kind in ('kills', 'damage'):
        for ev in match.get(kind, ()):
            if ev.get('round') != number or not ev.get('enemy'):
                continue
            for key in ('position', 'victim_position'):
                xyz = _valid_xyz(ev.get(key))
                if xyz:
                    area = lookup_zone(map_name, xyz).get('area')
                    if area:
                        combat_ticks_by_area.append((ev['tick'], area))

    step_ticks = int(SLICE_STEP_SECONDS * TICK_RATE)
    target_ticks = set(range(live_tick, end_tick + 1, step_ticks))
    for fixed_s in (0, 6, 12, 20, 30, 45, 60):
        cand = live_tick + fixed_s * TICK_RATE
        if live_tick <= cand <= end_tick:
            target_ticks.add(cand)
    if plant_tick is not None and live_tick <= plant_tick <= end_tick:
        target_ticks.add(plant_tick)
    target_ticks.add(end_tick)

    slices = []
    seen_sampled_ticks = set()
    first_site_entry = None
    mid_t_votes = 0
    mid_ct_votes = 0
    peak_t_contested = 0

    for target in sorted(target_ticks):
        sampled_tick, states = nearest_frame(round_frames, target)
        if sampled_tick is None or sampled_tick in seen_sampled_ticks:
            continue
        seen_sampled_ticks.add(sampled_tick)
        offset_s = round((sampled_tick - live_tick) / TICK_RATE, 2)

        by_area = {area: {'T': [], 'CT': [], 'utility': []} for area in MACRO_AREAS}
        alive_counts = {'T': 0, 'CT': 0}
        missing_coords = 0

        for state in states:
            pid, side, alive = state[0], state[1], bool(state[2])
            if not alive or side not in ('T', 'CT'):
                continue
            alive_counts[side] += 1
            xyz = _valid_xyz(state[3:6])
            place_hint = state[11] if len(state) > 11 and isinstance(state[11], str) else None
            if xyz is None and not place_hint:
                missing_coords += 1
                continue
            zinfo = lookup_zone(map_name, xyz, place_hint)
            area = zinfo.get('area')
            entry = {
                'player_id': pid,
                'name': players.get(pid, pid),
                'zone_id': zinfo.get('zone_id'),
                'zone_zh': zinfo.get('zh'),
            }
            if area in by_area:
                by_area[area][side].append(entry)
                if side == 'T' and area in ('A', 'B') and first_site_entry is None:
                    first_site_entry = {
                        'tick': sampled_tick,
                        'offset_s': offset_s,
                        'site': area,
                        'zone_id': zinfo.get('zone_id'),
                        'zone_zh': zinfo.get('zh'),
                        'player_id': pid,
                        'player_name': players.get(pid, pid),
                    }

        # Active smokes and fires at sampled_tick.
        for eff in effects:
            if eff['type'] not in ('smokegrenade', 'fire'):
                continue
            eff_end = eff.get('end_tick') or (eff['tick'] + (18 if eff['type'] == 'smokegrenade' else 7) * TICK_RATE)
            if eff['tick'] <= sampled_tick < eff_end:
                xyz = _valid_xyz(eff.get('position'))
                if xyz:
                    zinfo = lookup_zone(map_name, xyz)
                    area = zinfo.get('area')
                    if area in by_area:
                        by_area[area]['utility'].append({
                            'type': eff['type'],
                            'side': eff.get('side'),
                            'zone_id': zinfo.get('zone_id'),
                            'zone_zh': zinfo.get('zh'),
                        })

        area_states = {}
        t_contested_here = 0
        for area in MACRO_AREAS:
            t_here = len(by_area[area]['T'])
            ct_here = len(by_area[area]['CT'])
            util_here = len(by_area[area]['utility'])
            recent_fight = any(
                a == area and abs(ft - sampled_tick) <= 3 * TICK_RATE
                for ft, a in combat_ticks_by_area
            )
            if t_here > 0 and ct_here > 0:
                control = 'contested'
            elif recent_fight and (t_here > 0 or ct_here > 0):
                control = 'contested'
            elif t_here > 0:
                control = 'T_presence'
                if area in CONTESTED_AREAS:
                    t_contested_here += 1
            elif ct_here > 0:
                control = 'CT_presence'
            elif util_here > 0:
                control = 'utility_denied'
            elif missing_coords > 0 and t_here == 0 and ct_here == 0:
                control = 'missing_sample'
            else:
                control = 'unoccupied'

            area_states[area] = {
                'state': control,
                'T_count': t_here,
                'CT_count': ct_here,
                'T_players': by_area[area]['T'],
                'CT_players': by_area[area]['CT'],
                'active_utility': by_area[area]['utility'],
            }

        peak_t_contested = max(peak_t_contested, t_contested_here)
        if 15.0 <= offset_s <= 30.0:
            mid_state = area_states['mid']['state']
            conn_state = area_states['connector']['state']
            if mid_state == 'T_presence' or conn_state == 'T_presence':
                mid_t_votes += 1
            if mid_state == 'CT_presence' or conn_state == 'CT_presence':
                mid_ct_votes += 1

        slices.append({
            'tick': sampled_tick,
            'offset_s': offset_s,
            'alive': alive_counts,
            'missing_player_coords': missing_coords,
            'planted': plant_tick is not None and sampled_tick >= plant_tick,
            'areas': area_states,
        })

    if mid_t_votes > mid_ct_votes and mid_t_votes > 0:
        mid_winner = 'T_leaning'
    elif mid_ct_votes > mid_t_votes and mid_ct_votes > 0:
        mid_winner = 'CT_leaning'
    elif mid_t_votes > 0 and mid_ct_votes > 0:
        mid_winner = 'contested'
    else:
        mid_winner = 'uncontested_or_unoccupied'

    return {
        'round': number,
        'sampling_status': 'sampled' if slices else 'missing_replay',
        'status_label': '已采样' if slices else '缺位置采样/无法核实连续控图时间线',
        'slice_count': len(slices),
        'slices': slices,
        'summary': {
            'mid_control_15_30s': mid_winner,
            'first_site_entry': first_site_entry,
            'peak_t_contested_areas': peak_t_contested,
        },
        'honesty_note': '区域状态反映该采样帧存活选手坐标落入的区域多边形与在场烟火（3D/区域几何近似），不代表已逐角清空或视线绝对安全。',
    }
