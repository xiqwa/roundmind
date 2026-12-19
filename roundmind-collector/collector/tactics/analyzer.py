"""Full-match and single-round tactical analysis orchestrator."""
from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from ..combat import identify_teams
from ..replay import read_frames
from .classify import analyze_post_plant_and_retake, classify_t_strategy, recognize_ct_setup
from .control import build_round_control_timeline
from .kb import load_map_geometry, load_map_kb, normalize_map_name
from .player_roles import analyze_player_tactical_profiles
from .utility_match import match_round_utility

EVIDENCE_LAYERS_NOTE = (
    'RoundMind 战术分析严格分离三层证据：(1) Demo 记录（tick、选手、坐标、投掷爆点、C4、经济）；'
    '(2) 3D/区域几何近似（世界坐标映射 callout 多边形与预设道具锚点距离）；'
    '(3) 战术推断（开局阵型、进攻原型、假打/夹击/爆弹匹配）。每条推断均附带替代解释（alternative_hypothesis）；'
    '缺位置或道具采样时显式报告“缺采样/无法核实”，不默填 0。'
)


def _resolve_frames(replay_source, round_numbers: list[int]) -> dict[int, dict[int, list]]:
    if replay_source is None:
        return {}
    if isinstance(replay_source, dict):
        return {n: replay_source[n] for n in round_numbers if n in replay_source}
    path = Path(replay_source)
    if not path.is_file():
        return {}
    return read_frames(path, {n: None for n in round_numbers})


def analyze_round_tactics(match: dict, round_number: int, replay_source=None,
                          *, include_timeline: bool = True, team_by_side: dict | None = None) -> dict | None:
    """Produce complete tactical breakdown for one round."""
    rnd = next((r for r in match.get('rounds', ()) if r['number'] == round_number), None)
    if rnd is None:
        return None
    if team_by_side is None:
        _, _, identities = identify_teams(match.get('rounds', ()))
        team_by_side = identities.get(round_number, {})

    frames_map = _resolve_frames(replay_source, [round_number])
    round_frames = frames_map.get(round_number)

    utility_report = match_round_utility(match, round_number)
    t_strategy = classify_t_strategy(match, rnd, round_frames, utility_report)
    ct_setup = recognize_ct_setup(match, rnd, round_frames, utility_report)
    post_plant = analyze_post_plant_and_retake(match, rnd, round_frames, utility_report)
    control = build_round_control_timeline(match, rnd, round_frames) if include_timeline else None

    result = {
        'round': round_number,
        'game_round': rnd.get('game_round', round_number),
        'live_tick': rnd['live_tick'],
        'end_tick': rnd['end_tick'],
        'winner_side': rnd.get('winner_side'),
        'end_reason': rnd.get('end_reason'),
        'team_by_side': team_by_side,
        'replay_sampled': bool(round_frames),
        'replay_status_label': '已采样' if round_frames else '缺采样/无法核实',
        't_strategy': t_strategy,
        'ct_setup': ct_setup,
        'utility_lineups': utility_report,
        'post_plant_retake': post_plant,
    }
    if include_timeline:
        result['map_control'] = control
    return result


def _summarize_team_tendencies(rounds_data: list[dict], lineups: dict, identities: dict,
                               players_by_id: dict[str, str]) -> dict:
    """Aggregate T and CT tactical tendencies across rounds (both overall by side and per persistent team A/B)."""
    def empty_bucket(label: str):
        return {
            'label': label,
            't_rounds': 0,
            't_wins': 0,
            't_archetypes': Counter(),
            't_archetype_wins': Counter(),
            't_target_sites': Counter(),
            'ct_rounds': 0,
            'ct_wins': 0,
            'ct_formations': Counter(),
            'ct_Formation_missing_rounds': 0,
            'ct_stack_rounds': 0,
            'ct_early_push_rounds': 0,
            'ct_rotation_departures_s': [],
            'ct_rotation_arrivals_s': [],
            'post_plant_situations': 0,
            'ct_retake_attempts': 0,
            'ct_retake_wins': 0,
            'ct_saves_post_plant': 0,
            'matched_lineups': Counter(),
        }

    buckets = {'overall': empty_bucket('全场合计')}
    for tid in sorted(lineups):
        roster_names = [players_by_id.get(pid, pid) for pid in sorted(lineups[tid])]
        buckets[f'team_{tid}'] = empty_bucket(f'队伍 {tid}（{", ".join(roster_names[:3])}…）')

    for r in rounds_data:
        rnum = r['round']
        winner = r.get('winner_side')
        t_team = identities.get(rnum, {}).get('T')
        ct_team = identities.get(rnum, {}).get('CT')

        t_targets = ['overall', *([f'team_{t_team}'] if t_team and f'team_{t_team}' in buckets else [])]
        ct_targets = ['overall', *([f'team_{ct_team}'] if ct_team and f'team_{ct_team}' in buckets else [])]

        arch = r['t_strategy']['archetype']
        site = r['t_strategy'].get('target_site')
        for key in t_targets:
            b = buckets[key]
            b['t_rounds'] += 1
            b['t_wins'] += int(winner == 'T')
            b['t_archetypes'][arch] += 1
            if winner == 'T':
                b['t_archetype_wins'][arch] += 1
            if site in ('A', 'B'):
                b['t_target_sites'][site] += 1

        ct = r['ct_setup']
        pp = r['post_plant_retake']
        for key in ct_targets:
            b = buckets[key]
            b['ct_rounds'] += 1
            b['ct_wins'] += int(winner == 'CT')
            if ct['status'] == 'ok' and ct.get('formation'):
                b['ct_formations'][ct['formation']] += 1
                if ct['stack'].get('detected'):
                    b['ct_stack_rounds'] += 1
            else:
                b['ct_Formation_missing_rounds'] += 1
            if ct.get('early_pushes'):
                b['ct_early_push_rounds'] += 1
            rot = ct.get('rotations', {})
            if rot.get('median_departure_s') is not None:
                b['ct_rotation_departures_s'].append(rot['median_departure_s'])
            if rot.get('median_arrival_s') is not None:
                b['ct_rotation_arrivals_s'].append(rot['median_arrival_s'])
            if pp.get('planted'):
                b['post_plant_situations'] += 1
                if pp.get('ct_decision') == 'retake_attempt':
                    b['ct_retake_attempts'] += 1
                    b['ct_retake_wins'] += int(winner == 'CT')
                elif pp.get('ct_decision') == 'ct_save':
                    b['ct_saves_post_plant'] += 1

        for u in r['utility_lineups'].get('matched', ()):
            u_side = u['evidence']['demo_record'].get('side')
            lid = f"{u['matched_lineup_id']} ({u['label']})"
            buckets['overall']['matched_lineups'][lid] += 1
            owner = t_team if u_side == 'T' else (ct_team if u_side == 'CT' else None)
            if owner and f'team_{owner}' in buckets:
                buckets[f'team_{owner}']['matched_lineups'][lid] += 1

    formatted = {}
    for key, b in buckets.items():
        deps = b.pop('ct_rotation_departures_s')
        arrs = b.pop('ct_rotation_arrivals_s')
        arch_counts = dict(b.pop('t_archetypes'))
        arch_wins = dict(b.pop('t_archetype_wins'))
        missing_ct = b.pop('ct_Formation_missing_rounds')
        sampled_ct = b['ct_rounds'] - missing_ct
        formatted[key] = {
            **b,
            't_strategy_breakdown': [
                {
                    'archetype': k,
                    'rounds': count,
                    'wins': arch_wins.get(k, 0),
                    'win_rate_pct': round(100.0 * arch_wins.get(k, 0) / count, 1) if count else None,
                }
                for k, count in sorted(arch_counts.items(), key=lambda kv: (-kv[1], kv[0]))
            ],
            't_target_sites': dict(b['t_target_sites']),
            'ct_sampled_formation_rounds': sampled_ct,
            'ct_missing_formation_rounds': missing_ct,
            'ct_formations': dict(b['ct_formations']),
            'ct_median_rotation_departure_s': round(median(deps), 2) if deps else None,
            'ct_median_rotation_arrival_s': round(median(arrs), 2) if arrs else None,
            'top_matched_utility_lineups': [
                {'lineup': k, 'count': v} for k, v in b.pop('matched_lineups').most_common(10)
            ],
        }
    return formatted


def analyze_match_tactics(match: dict, replay_source=None, *, round_number: int | None = None,
                          team: str | None = None, side: str | None = None,
                          player: str | None = None, include_timeline: bool = False) -> dict:
    """Analyze tactics across an entire match (or filtered subset of rounds)."""
    map_name = normalize_map_name(match.get('map'))
    kb = load_map_kb(map_name)
    geom = load_map_geometry(map_name)
    anchor, lineups, identities = identify_teams(match.get('rounds', ()))
    players_by_id = {p['id']: p['name'] for p in match.get('players', ())}

    selected_rounds = []
    for rnd in match.get('rounds', ()):
        num = rnd['number']
        if round_number is not None and num != round_number:
            continue
        if team is not None:
            mapped = identities.get(num, {})
            if side is not None:
                if mapped.get(side) != team:
                    continue
            elif team not in mapped.values():
                continue
        selected_rounds.append(rnd)

    frames_map = _resolve_frames(replay_source, [r['number'] for r in selected_rounds])

    rounds_output = []
    for rnd in selected_rounds:
        num = rnd['number']
        item = analyze_round_tactics(
            match, num, frames_map,
            include_timeline=include_timeline,
            team_by_side=identities.get(num, {}),
        )
        if item is not None:
            rounds_output.append(item)

    sampled_n = sum(1 for r in rounds_output if r['replay_sampled'])
    total_n = len(rounds_output)
    player_profiles = analyze_player_tactical_profiles(
        match, rounds_output, frames_map, player_filter=player,
    )

    return {
        'map': map_name or match.get('map'),
        'map_name_zh': kb.get('name_zh') if kb else None,
        'pool_status': kb.get('pool_status') if kb else None,
        'knowledge_base_available': kb is not None,
        'geometry_available': geom is not None,
        'geometry_basis': geom.get('basis') if geom else None,
        'geometry_basis_note': geom.get('basis_note') if geom else '无此地图几何库/仅支持通用导航名',
        'replay_coverage': {
            'sampled_rounds': sampled_n,
            'total_rounds': total_n,
            'status': (
                'complete' if total_n > 0 and sampled_n == total_n else
                'partial' if sampled_n > 0 else
                'missing_replay'
            ),
            'label': (
                f'完整采样 ({sampled_n}/{total_n} 回合)' if total_n > 0 and sampled_n == total_n else
                f'部分采样 ({sampled_n}/{total_n} 回合)' if sampled_n > 0 else
                '缺位置采样/无法核实完整走位与阵型'
            ),
        },
        'team_identity': {
            'anchor_round': anchor,
            'mapped_rounds': len(identities),
            'lineups': {tid: sorted(pids) for tid, pids in lineups.items()},
        },
        'summary': _summarize_team_tendencies(rounds_output, lineups, identities, players_by_id),
        'player_roles': player_profiles,
        'rounds': rounds_output,
        'evidence_layers_note': EVIDENCE_LAYERS_NOTE,
    }
