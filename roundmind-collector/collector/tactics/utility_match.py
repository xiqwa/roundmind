"""Match observed Demo utility throws and detonations against standard map utility lineups."""
from __future__ import annotations

import math
from collections import defaultdict

from ..demo import UTILITY_WEAPONS
from ..replay import TICK_RATE
from .kb import load_map_geometry, load_map_kb, normalize_map_name
from .zones import _valid_xyz, lookup_zone

FIRE_FLIGHT_MAX_TICKS = 7 * TICK_RATE


def _zone_matches(zone_result: dict, expected_zones: list[str] | set[str]) -> bool:
    if not zone_result or zone_result.get('status') != 'ok':
        return False
    candidates = {zone_result.get('zone_id'), zone_result.get('nav_zone_id')}
    return bool(candidates & set(expected_zones))


def _pair_round_utility(match: dict, round_number: int) -> list[dict]:
    """Build observed utility instances (effect + linked throw/track + blinds/damage) for one round."""
    events = [e for e in match.get('utility', ()) if e.get('round') == round_number]
    tracks = {
        t['id']: t for t in match.get('trajectories', {}).get('tracks', ())
        if t.get('round') == round_number
    }
    throws = [e for e in events if e.get('action') == 'throw']
    effects = [e for e in events if e.get('action') in ('start', 'detonate') and e.get('type') != 'decoy']
    blinds = [e for e in events if e.get('action') == 'blind']
    damages = [
        d for d in match.get('damage', ())
        if d.get('round') == round_number and UTILITY_WEAPONS.get(d.get('weapon')) in ('fire', 'hegrenade')
    ]

    throw_by_proj = {}
    unlinked_throws_by_actor = defaultdict(list)
    for th in throws:
        pid = th.get('projectile_id')
        if pid is not None:
            throw_by_proj[pid] = th
        unlinked_throws_by_actor[th.get('actor_id'), th.get('type')].append(th)

    fire_tracks_by_actor = defaultdict(list)
    for tr in tracks.values():
        if tr.get('type') == 'fire' and tr.get('samples'):
            fire_tracks_by_actor[tr.get('actor_id')].append(tr)

    used_throw_ids = set()
    instances = []
    for eff in sorted(effects, key=lambda item: (item['tick'], item['id'])):
        proj_id = eff.get('projectile_id')
        linked_throw = None
        link_method = None
        track = tracks.get(proj_id) if proj_id is not None else None

        if proj_id is not None and proj_id in throw_by_proj:
            linked_throw = throw_by_proj[proj_id]
            used_throw_ids.add(linked_throw['id'])
            link_method = linked_throw.get('projectile_link') or eff.get('projectile_link') or 'entity'
        elif eff.get('type') == 'fire':
            # CS2 inferno_startburn has a distinct entity id from CMolotovProjectile.
            eff_xyz = _valid_xyz(eff.get('position'))
            best_track = None
            if eff_xyz is not None:
                for cand_tr in fire_tracks_by_actor.get(eff.get('actor_id'), ()):
                    end_tick, ex, ey, ez = cand_tr['samples'][-1]
                    if -4 <= eff['tick'] - end_tick <= 32:
                        gap = math.hypot(eff_xyz[0] - ex, eff_xyz[1] - ey)
                        if gap <= 200.0 and (best_track is None or gap < best_track[0]):
                            best_track = (gap, cand_tr)
            if best_track is not None:
                track = best_track[1]
                proj_id = track['id']
                if proj_id in throw_by_proj and throw_by_proj[proj_id]['id'] not in used_throw_ids:
                    linked_throw = throw_by_proj[proj_id]
                    used_throw_ids.add(linked_throw['id'])
                    link_method = 'trajectory_endpoint'
            if linked_throw is None and eff.get('actor_id'):
                cands = [
                    th for th in unlinked_throws_by_actor.get((eff['actor_id'], 'fire'), ())
                    if th['id'] not in used_throw_ids and 0 <= eff['tick'] - th['tick'] <= FIRE_FLIGHT_MAX_TICKS
                ]
                if len(cands) == 1:
                    linked_throw = cands[0]
                    used_throw_ids.add(linked_throw['id'])
                    link_method = 'actor_time_window'

        throw_pos = linked_throw.get('position') if linked_throw else None
        if _valid_xyz(throw_pos) is None and track and track.get('samples'):
            _, sx, sy, sz = track['samples'][0]
            throw_pos = [sx, sy, sz]
            if link_method is None:
                link_method = 'trajectory_origin'

        enemy_blinds = []
        if eff['type'] == 'flashbang':
            for b in blinds:
                same_proj = proj_id is not None and b.get('projectile_id') == proj_id
                same_tick_actor = (
                    proj_id is None and b.get('actor_id') == eff.get('actor_id')
                    and 0 <= b['tick'] - eff['tick'] <= 2
                )
                if (same_proj or same_tick_actor) and b.get('relationship') == 'enemy':
                    enemy_blinds.append(b)

        enemy_hp = 0
        if eff['type'] == 'hegrenade':
            enemy_hp = sum(
                int(d.get('hp', 0)) for d in damages
                if d.get('weapon') == 'hegrenade' and d.get('enemy')
                and d.get('actor_id') == eff.get('actor_id') and abs(d['tick'] - eff['tick']) <= 2
            )
        elif eff['type'] == 'fire':
            end_tick = eff['tick'] + int(eff.get('duration_ticks') or (7 * TICK_RATE))
            enemy_hp = sum(
                int(d.get('hp', 0)) for d in damages
                if UTILITY_WEAPONS.get(d.get('weapon')) == 'fire' and d.get('enemy')
                and d.get('actor_id') == eff.get('actor_id') and eff['tick'] <= d['tick'] <= end_tick
            )

        instances.append({
            'effect': eff,
            'throw': linked_throw,
            'track': track,
            'projectile_id': proj_id,
            'link_method': link_method,
            'throw_position': throw_pos,
            'landing_position': eff.get('position'),
            'enemy_blinds': len(enemy_blinds),
            'enemy_blind_seconds': round(sum(float(b.get('blind_seconds') or 0.0) for b in enemy_blinds), 2),
            'enemy_damage_hp': enemy_hp,
        })
    return instances


def match_round_utility(match: dict, round_number: int) -> dict:
    """Match all utility detonations in `round_number` against the map's `standard_utility`.

    Every match includes 3-layer evidence (`demo_record`, `geometry_approximation`,
    `tactical_inference`), numeric + categorical `confidence`, and `alternative_hypothesis`.
    """
    map_name = normalize_map_name(match.get('map'))
    rnd = next((r for r in match.get('rounds', ()) if r['number'] == round_number), None)
    if rnd is None:
        return {'available': False, 'status': 'missing_round', 'note': '未找到该回合记录', 'items': [], 'matched': []}
    if 'utility' not in match:
        return {
            'available': False,
            'status': 'missing_utility_table',
            'note': '旧缓存无道具表/无法核实，请重新导入原 Demo',
            'items': [],
            'matched': [],
        }

    kb = load_map_kb(map_name)
    geom = load_map_geometry(map_name)
    players = {p['id']: p['name'] for p in match.get('players', ())}
    live_tick = rnd['live_tick']
    instances = _pair_round_utility(match, round_number)

    standard_list = kb.get('standard_utility', ()) if kb else ()
    anchors = geom.get('utility_anchors', {}) if geom else {}

    items = []
    matched_only = []
    missing_positions = 0

    for inst in instances:
        eff = inst['effect']
        th = inst['throw']
        actor_id = eff.get('actor_id') or (th.get('actor_id') if th else None)
        side = eff.get('side') or (th.get('side') if th else None) or rnd.get('players', {}).get(actor_id)
        offset_s = round((eff['tick'] - live_tick) / TICK_RATE, 2)
        throw_offset_s = round((th['tick'] - live_tick) / TICK_RATE, 2) if th else None

        landing_xyz = _valid_xyz(inst['landing_position'])
        throw_xyz = _valid_xyz(inst['throw_position'])
        landing_zone = lookup_zone(map_name, landing_xyz) if landing_xyz else lookup_zone(map_name, None)
        throw_zone = lookup_zone(map_name, throw_xyz) if throw_xyz else lookup_zone(map_name, None)

        demo_record = {
            'round': round_number,
            'effect_event_id': eff.get('id'),
            'throw_event_id': th.get('id') if th else None,
            'projectile_id': inst['projectile_id'],
            'link_method': inst['link_method'] or 'unlinked',
            'type': eff['type'],
            'side': side,
            'actor_id': actor_id,
            'player_name': players.get(actor_id, actor_id),
            'throw_tick': th['tick'] if th else None,
            'throw_offset_s': throw_offset_s,
            'landing_tick': eff['tick'],
            'landing_offset_s': offset_s,
            'duration_ticks': eff.get('duration_ticks'),
            'throw_position': list(throw_xyz) if throw_xyz else None,
            'landing_position': list(landing_xyz) if landing_xyz else None,
            'enemy_blinds': inst['enemy_blinds'],
            'enemy_blind_seconds': inst['enemy_blind_seconds'],
            'enemy_damage_hp': inst['enemy_damage_hp'],
        }

        if landing_xyz is None:
            missing_positions += 1
            items.append({
                'status': 'missing_position',
                'label': '缺落点坐标/无法核实',
                'matched_lineup_id': None,
                'confidence': None,
                'confidence_level': None,
                'evidence': {
                    'demo_record': demo_record,
                    'geometry_approximation': {'landing_zone': landing_zone, 'throw_zone': throw_zone},
                    'tactical_inference': None,
                },
                'alternative_hypothesis': '录像该条道具事件缺少有效三维落点坐标，无法核实其对应的战术点位。',
            })
            continue

        # Score candidate standard_utility entries for this map/side/type.
        best_candidate = None
        for std in standard_list:
            if std.get('type') != eff['type'] or std.get('side') != side:
                continue
            uid = std['id']
            anchor = anchors.get(uid)
            if not anchor or not _valid_xyz(anchor.get('landing')):
                continue
            ax, ay, az = anchor['landing']
            dist_xy = math.hypot(landing_xyz[0] - ax, landing_xyz[1] - ay)
            dz = abs(landing_xyz[2] - az)
            radius = float(anchor.get('landing_radius') or 280.0)
            target_zone_ok = _zone_matches(landing_zone, [std['target_zone']])
            # Floor sanity check (important on Nuke upper vs lower).
            if dz > 220.0 and not target_zone_ok:
                continue
            within_anchor = dist_xy <= radius and dz <= 190.0
            within_zone_margin = target_zone_ok and dist_xy <= radius * 1.55 and dz <= 220.0
            if not (within_anchor or within_zone_margin):
                continue

            expected_throws = anchor.get('throw_zones') or std.get('thrown_from_zones') or []
            throw_zone_ok = _zone_matches(throw_zone, expected_throws) if expected_throws else False
            throw_known = throw_zone.get('status') == 'ok'

            # Compute calibrated confidence from spatial tightness + throw-zone confirmation + geometry basis.
            proximity = max(0.0, 1.0 - dist_xy / (radius * 1.55))
            conf = 0.56 + 0.24 * proximity
            if target_zone_ok:
                conf += 0.06
            if throw_zone_ok:
                conf += 0.12
            elif throw_known and expected_throws:
                conf -= 0.06
            if anchor.get('basis') == 'radar_estimate':
                conf -= 0.05
            conf = round(min(0.96, max(0.42, conf)), 2)

            rank_key = (
                -conf,
                0 if throw_zone_ok else 1,
                0 if target_zone_ok else 1,
                dist_xy + dz * 0.5,
            )
            if best_candidate is None or rank_key < best_candidate[0]:
                best_candidate = (rank_key, std, anchor, round(dist_xy, 1), round(dz, 1), conf, target_zone_ok, throw_zone_ok)

        if best_candidate is None:
            items.append({
                'status': 'unmatched_freeform',
                'label': f"{landing_zone.get('zh', '未知区域')}自由道具",
                'matched_lineup_id': None,
                'confidence': None,
                'confidence_level': None,
                'evidence': {
                    'demo_record': demo_record,
                    'geometry_approximation': {
                        'landing_zone': landing_zone,
                        'throw_zone': throw_zone,
                        'anchor_distance_xy': None,
                    },
                    'tactical_inference': None,
                },
                'alternative_hypothesis': '落点未命中知识库预设常规描点半径，可能是临场补烟/近点清角道具，或非常规自定义描点。',
            })
            continue

        _, std, anchor, dist_xy, dz, conf, target_zone_ok, throw_zone_ok = best_candidate
        level = 'high' if conf >= 0.80 else 'medium' if conf >= 0.62 else 'low'
        if not throw_zone_ok and throw_zone.get('status') == 'ok':
            alt = (
                f"落点接近「{std['name_zh']}」（水平偏差 {dist_xy} 单位），但出手区为"
                f"「{throw_zone.get('zh')}」而非典型描点区，也可能是现场近点随手投掷或转点补道具。"
            )
        elif throw_zone.get('status') != 'ok':
            alt = (
                f"落点匹配「{std['name_zh']}」（水平偏差 {dist_xy} 单位），但缺少可唯一关联的出手坐标，"
                "无法区分固定站位描点与移动中临场投掷。"
            )
        else:
            alt = (
                f"出手区与落点均符合「{std['name_zh']}」，但录像不含玩家准星描点意图与语音，"
                "也可能是自由投掷恰好落入同一封锁口，或用于假打牵制而非直接进点。"
            )

        record = {
            'status': 'matched',
            'label': std['name_zh'],
            'matched_lineup_id': std['id'],
            'site': std.get('site'),
            'phase': std.get('phase'),
            'confidence': conf,
            'confidence_level': level,
            'evidence': {
                'demo_record': demo_record,
                'geometry_approximation': {
                    'landing_zone': landing_zone,
                    'throw_zone': throw_zone,
                    'anchor_landing': anchor.get('landing'),
                    'anchor_distance_xy': dist_xy,
                    'anchor_distance_z': dz,
                    'target_zone_matched': target_zone_ok,
                    'throw_zone_matched': throw_zone_ok,
                    'geometry_basis': anchor.get('basis') or (geom.get('basis') if geom else None),
                },
                'tactical_inference': {
                    'lineup_id': std['id'],
                    'name_zh': std['name_zh'],
                    'en': std.get('en'),
                    'site': std.get('site'),
                    'phase': std.get('phase'),
                    'purpose': std.get('purpose'),
                    'sources': std.get('sources', []),
                },
            },
            'alternative_hypothesis': alt,
        }
        items.append(record)
        matched_only.append(record)

    return {
        'available': True,
        'status': 'ok' if kb else 'no_map_kb',
        'map': map_name,
        'round': round_number,
        'total_effects': len(instances),
        'matched_count': len(matched_only),
        'missing_position_count': missing_positions,
        'trajectory_status': match.get('trajectories', {}).get('status') or 'missing',
        'items': items,
        'matched': matched_only,
    }
