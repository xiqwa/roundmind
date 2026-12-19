"""Round flow & macro analytics: man-advantage funnel, post-plant/retakes, timings, and site hits."""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from statistics import mean, median

from ..replay import TICK_RATE, read_frames
from .common import (
    COACH_DEFINITION_VERSION,
    TEAM_SIDES,
    evidence_link,
    observed_incendiary_price,
    player_names,
    resolve_c4_sites,
    seconds_since_freeze,
    team_context,
    value_inventory,
)

FUNNEL_STATES = ((5, 4), (4, 5), (5, 3), (3, 5), (4, 4), (3, 3), (2, 2), (1, 1))
GIVEBACK_WINDOW_SECONDS = 8.0


def macro_report(match: dict, archive: Path | None = None, *,
                 team: str | None = None, side: str | None = None) -> dict:
    rounds = match.get('rounds', ())
    names = player_names(match)
    _, lineups, identities = team_context(match)
    c4_available = 'c4' in match
    site_lookup = resolve_c4_sites(match) if c4_available else {}
    raw_economy = match.get('economy') if isinstance(match.get('economy'), dict) else {}
    inc_price = observed_incendiary_price(match)

    kills_by_round = defaultdict(list)
    enemy_kills_by_round = defaultdict(list)
    for k in sorted(match.get('kills', ()), key=lambda e: (e['tick'], e['id'])):
        kills_by_round[k['round']].append(k)
        if k.get('enemy'):
            enemy_kills_by_round[k['round']].append(k)

    damage_by_round = defaultdict(list)
    for h in sorted(match.get('damage', ()), key=lambda e: (e['tick'], e['id'])):
        if h.get('enemy'):
            damage_by_round[h['round']].append(h)

    c4_by_round = defaultdict(list)
    for ev in sorted(match.get('c4', ()), key=lambda e: (e['tick'], e['id'])):
        c4_by_round[ev['round']].append(ev)

    end_frames = {}
    if archive is not None and not raw_economy:
        wanted = {r['number']: {r['end_tick']} for r in rounds if r.get('end_tick') is not None}
        end_frames = read_frames(archive, wanted)

    def side_in_scope(faction: str, r_num: int) -> bool:
        t_map = identities.get(r_num, {})
        return (side is None or faction == side) and (team is None or t_map.get(faction) == team)

    # Funnel accumulators keyed by (own_alive, opp_alive)
    funnel = {st: {'rounds': 0, 'wins': 0, 'round_numbers': []} for st in FUNNEL_STATES}
    transitions_5v4 = {
        'total_5v4': 0,
        'won_5v4': 0,
        'escalated_to_5v3': 0,
        'escalated_5v3_wins': 0,
        'traded_to_4v4': 0,
        'immediate_giveback_within_8s': 0,
        'traded_4v4_wins': 0,
    }
    thrown_advantages = []

    contact_timings = []
    plant_timings = []
    plant_timings_by_site = {'A': [], 'B': []}

    site_stats = {
        key: {
            'site': key,
            'plants': 0,
            't_post_plant_wins': 0,
            'ct_retake_wins': 0,
            'ct_retake_attempts': 0,
            'defuses': 0,
            'explosions': 0,
            't_eliminations_post_plant': 0,
        }
        for key in ('A', 'B', 'unknown', 'overall')
    }

    ct_post_plant_ledger = []
    unplanted_site_inference = {'A': 0, 'B': 0, 'mid_or_approach': 0, 'rounds': []}

    for rnd in rounds:
        r_num = rnd['number']
        t_map = identities.get(r_num, {})
        roster = rnd.get('players', {})
        by_side = {s: {pid for pid, ps in roster.items() if ps == s} for s in TEAM_SIDES}
        complete_5v5 = len(roster) == 10 and all(len(by_side[s]) == 5 for s in TEAM_SIDES)

        # 1) Time to first contact (first enemy damage or enemy kill)
        first_dmg = damage_by_round[r_num][0] if damage_by_round[r_num] else None
        first_kill = enemy_kills_by_round[r_num][0] if enemy_kills_by_round[r_num] else None
        candidates = [ev for ev in (first_dmg, first_kill) if ev is not None]
        if candidates:
            earliest = min(candidates, key=lambda e: e['tick'])
            sec = seconds_since_freeze(earliest['tick'], rnd.get('live_tick'))
            if sec is not None and sec >= 0 and (side_in_scope('T', r_num) or side_in_scope('CT', r_num)):
                contact_timings.append({
                    'round': r_num,
                    'tick': earliest['tick'],
                    'seconds': sec,
                    'event_kind': 'damage' if earliest is first_dmg else 'kills',
                    't_team': t_map.get('T'),
                    'ct_team': t_map.get('CT'),
                    'evidence': evidence_link(r_num, earliest['tick'], note=f'开局 {sec:.1f}s 首次交火接触'),
                })

        # 2) Man-advantage state trajectory on complete 5v5 rounds
        r_deaths = kills_by_round[r_num]
        if complete_5v5:
            alive = {'T': set(by_side['T']), 'CT': set(by_side['CT'])}
            visited_states_by_side = {'T': [], 'CT': []}
            idx = 0
            while idx < len(r_deaths):
                tick = r_deaths[idx]['tick']
                while idx < len(r_deaths) and r_deaths[idx]['tick'] == tick:
                    d = r_deaths[idx]
                    vid = d.get('victim_id')
                    vside = d.get('victim_side') or roster.get(vid)
                    if vid and vside in alive:
                        alive[vside].discard(vid)
                    idx += 1
                state_t = (len(alive['T']), len(alive['CT']))
                state_ct = (len(alive['CT']), len(alive['T']))
                visited_states_by_side['T'].append((tick, state_t))
                visited_states_by_side['CT'].append((tick, state_ct))

            for faction in TEAM_SIDES:
                if not side_in_scope(faction, r_num):
                    continue
                won = rnd.get('winner_side') == faction
                seq = visited_states_by_side[faction]
                seen_in_round = {}
                for tick, st in seq:
                    if st not in seen_in_round:
                        seen_in_round[st] = tick
                for st in FUNNEL_STATES:
                    if st in seen_in_round:
                        funnel[st]['rounds'] += 1
                        funnel[st]['wins'] += int(won)
                        funnel[st]['round_numbers'].append(r_num)

                # Track 5v4 transition path when faction opened 5v4
                if seq and seq[0][1] == (5, 4):
                    t_open = seq[0][0]
                    transitions_5v4['total_5v4'] += 1
                    transitions_5v4['won_5v4'] += int(won)
                    if len(seq) >= 2:
                        t_next, st_next = seq[1]
                        if st_next == (5, 3):
                            transitions_5v4['escalated_to_5v3'] += 1
                            transitions_5v4['escalated_5v3_wins'] += int(won)
                        elif st_next == (4, 4):
                            transitions_5v4['traded_to_4v4'] += 1
                            transitions_5v4['traded_4v4_wins'] += int(won)
                            if (t_next - t_open) <= GIVEBACK_WINDOW_SECONDS * TICK_RATE:
                                transitions_5v4['immediate_giveback_within_8s'] += 1

                if not won and ((5, 3) in seen_in_round or (5, 4) in seen_in_round):
                    peak = '5v3' if (5, 3) in seen_in_round else '5v4'
                    p_tick = seen_in_round[(5, 3) if peak == '5v3' else (5, 4)]
                    thrown_advantages.append({
                        'round': r_num,
                        'side': faction,
                        'team': t_map.get(faction),
                        'advantage': peak,
                        'advantage_tick': p_tick,
                        'immediate_giveback': bool(
                            seq and seq[0][1] == (5, 4) and len(seq) >= 2
                            and seq[1][1] == (4, 4)
                            and (seq[1][0] - seq[0][0]) <= GIVEBACK_WINDOW_SECONDS * TICK_RATE
                        ),
                        'evidence': evidence_link(r_num, p_tick, note=f'{faction} 取得 {peak} 人数优势但最终落败'),
                    })

        # 3) C4 plant, post-plant, retake vs save ledger
        plants = [ev for ev in c4_by_round[r_num] if ev.get('action') == 'bomb_planted']
        defuses = [ev for ev in c4_by_round[r_num] if ev.get('action') == 'bomb_defused']
        explosions = [ev for ev in c4_by_round[r_num] if ev.get('action') == 'bomb_exploded']

        if plants:
            plant = plants[0]
            p_tick = plant['tick']
            s_info = site_lookup.get(plant['id'], {'site': None, 'source': 'unknown'})
            site_key = s_info['site'] if s_info['site'] in ('A', 'B') else 'unknown'
            p_sec = seconds_since_freeze(p_tick, rnd.get('live_tick'))

            if p_sec is not None and p_sec >= 0 and side_in_scope('T', r_num):
                p_item = {
                    'round': r_num,
                    'tick': p_tick,
                    'seconds': p_sec,
                    'site': site_key,
                    'site_source': s_info['source'],
                    'planter_id': plant.get('actor_id'),
                    'planter_name': names.get(plant.get('actor_id'), plant.get('actor_id')),
                    't_team': t_map.get('T'),
                    'evidence': evidence_link(r_num, p_tick, event_kind='c4', event_id=plant['id'],
                                              note=f'{site_key} 区下包 ({p_sec:.1f}s)'),
                }
                plant_timings.append(p_item)
                if site_key in ('A', 'B'):
                    plant_timings_by_site[site_key].append(p_sec)

            # Alive at plant tick
            dead_before_plant = {
                d['victim_id'] for d in r_deaths
                if d.get('victim_id') and d['tick'] <= p_tick
            }
            t_alive_plant = [pid for pid in by_side['T'] if pid not in dead_before_plant] if complete_5v5 else None
            ct_alive_plant = [pid for pid in by_side['CT'] if pid not in dead_before_plant] if complete_5v5 else None

            # Post-plant CT deaths & end-of-round CT survivors
            ct_deaths_after = [
                d for d in r_deaths
                if d['tick'] > p_tick and (d.get('victim_side') == 'CT' or roster.get(d.get('victim_id')) == 'CT')
            ]
            r_wallets = raw_economy.get(str(r_num), {}) if isinstance(raw_economy, dict) else {}
            end_snap = {st[0]: st[2] for st in end_frames.get(r_num, {}).get(rnd.get('end_tick'), ())}
            all_dead_ids = {d['victim_id'] for d in r_deaths if d.get('victim_id')}

            ct_survivors = []
            saved_val = 0
            saved_known = True
            for pid in by_side['CT']:
                w = r_wallets.get(pid, {}) if isinstance(r_wallets, dict) else {}
                if w.get('end_alive') is not None:
                    alive_end = bool(w['end_alive'])
                elif pid in end_snap:
                    alive_end = bool(end_snap[pid])
                elif complete_5v5:
                    alive_end = pid not in all_dead_ids
                else:
                    alive_end = False
                if alive_end:
                    ct_survivors.append(pid)
                    inv = w.get('end_inventory')
                    if isinstance(inv, list):
                        v_info = value_inventory(
                            inv,
                            armor=w.get('end_armor'),
                            has_helmet=w.get('end_has_helmet'),
                            has_defuser=w.get('end_has_defuser'),
                            incendiary_cost=inc_price,
                        )
                        saved_val += v_info['total'] or 0
                    elif w.get('equipment') is not None:
                        saved_val += int(w['equipment'])
                    else:
                        saved_known = False

            ct_defusers_at_plant = None
            if ct_alive_plant is not None and r_wallets:
                kit_flags = [r_wallets.get(pid, {}).get('has_defuser') for pid in ct_alive_plant]
                if any(f is not None for f in kit_flags):
                    ct_defusers_at_plant = sum(1 for f in kit_flags if f is True)

            t_won = rnd.get('winner_side') == 'T'
            defused = bool(defuses) or not t_won
            exploded = bool(explosions)

            # Classify CT post-plant choice from purely observable actions
            if ct_alive_plant is not None and len(ct_alive_plant) == 0:
                ct_choice = 'no_ct_alive_at_plant'
                ct_choice_zh = '下包时 CT 已全灭'
                retake_attempted = False
            elif defused or len(ct_survivors) == 0:
                ct_choice = 'full_retake'
                ct_choice_zh = '执行回防到底'
                retake_attempted = True
            elif len(ct_deaths_after) > 0:
                ct_choice = 'retake_then_save'
                ct_choice_zh = '尝试回防掉人后转保枪'
                retake_attempted = True
            else:
                ct_choice = 'direct_save'
                ct_choice_zh = '直接保枪撤离'
                retake_attempted = False

            if side_in_scope('T', r_num) or side_in_scope('CT', r_num):
                for bucket in (site_key, 'overall'):
                    st = site_stats[bucket]
                    st['plants'] += 1
                    st['t_post_plant_wins'] += int(t_won)
                    st['ct_retake_wins'] += int(not t_won)
                    st['ct_retake_attempts'] += int(retake_attempted)
                    st['defuses'] += int(bool(defuses))
                    st['explosions'] += int(exploded)
                    st['t_eliminations_post_plant'] += int(t_won and not exploded)

            if side_in_scope('CT', r_num) and (ct_alive_plant is None or len(ct_alive_plant) >= 1):
                ct_post_plant_ledger.append({
                    'round': r_num,
                    'plant_tick': p_tick,
                    'end_tick': rnd.get('end_tick'),
                    'ct_team': t_map.get('CT'),
                    'site': site_key,
                    'site_source': s_info['source'],
                    't_alive_at_plant': len(t_alive_plant) if t_alive_plant is not None else None,
                    'ct_alive_at_plant': len(ct_alive_plant) if ct_alive_plant is not None else None,
                    'situation_at_plant': (
                        f'CT {len(ct_alive_plant)}v{len(t_alive_plant)}'
                        if ct_alive_plant is not None and t_alive_plant is not None else None
                    ),
                    'ct_defusers_at_plant': ct_defusers_at_plant,
                    'observed_choice': ct_choice,
                    'choice_label_zh': ct_choice_zh,
                    'retake_attempted': retake_attempted,
                    'ct_won_round': not t_won,
                    'ct_deaths_post_plant': len(ct_deaths_after),
                    'ct_survivors': len(ct_survivors),
                    'saved_equipment_value': saved_val if (ct_survivors and saved_known) else (0 if not ct_survivors else None),
                    'evidence_layer': 'tactical_inference',
                    'evidence': evidence_link(r_num, p_tick, event_kind='c4', event_id=plant['id'],
                                              note=f'{site_key} 区下包后 CT {ct_choice_zh}'),
                    'alternative_explanation': (
                        '仅按可观测的下包后阵亡与回合末存活归类；无法从录像区分指挥主动下令保枪、'
                        '缺少拆包钳不敢强拆，还是回防通道被烟火阻断后时间耗尽。'
                    ),
                })
        else:
            # Unplanted round: check if combat reached BombsiteA or BombsiteB
            if side_in_scope('T', r_num) or side_in_scope('CT', r_num):
                first_site_hit = None
                for k in enemy_kills_by_round[r_num]:
                    for pl in (k.get('victim_place'), k.get('attacker_place')):
                        if pl == 'BombsiteA':
                            first_site_hit = ('A', k['tick'])
                            break
                        if pl == 'BombsiteB':
                            first_site_hit = ('B', k['tick'])
                            break
                    if first_site_hit:
                        break
                if first_site_hit:
                    s_label, s_tick = first_site_hit
                    unplanted_site_inference[s_label] += 1
                    unplanted_site_inference['rounds'].append({
                        'round': r_num,
                        'inferred_site': s_label,
                        'tick': s_tick,
                        'evidence_layer': 'tactical_inference',
                        'evidence': evidence_link(r_num, s_tick, note=f'未下包回合首次包点区交火 ({s_label})'),
                    })
                else:
                    unplanted_site_inference['mid_or_approach'] += 1

    # Finalize funnel rows
    funnel_rows = []
    for own_n, opp_n in FUNNEL_STATES:
        cell = funnel[own_n, opp_n]
        cnt = cell['rounds']
        funnel_rows.append({
            'situation': f'{own_n}v{opp_n}',
            'own_alive': own_n,
            'opponent_alive': opp_n,
            'rounds': cnt,
            'wins': cell['wins'],
            'win_rate_pct': round(100.0 * cell['wins'] / cnt, 1) if cnt else None,
            'round_numbers': cell['round_numbers'],
        })

    # Finalize site rows
    site_rows = []
    for key in ('A', 'B', 'unknown', 'overall'):
        st = site_stats[key]
        if key == 'unknown' and st['plants'] == 0:
            continue
        p_cnt = st['plants']
        att_cnt = st['ct_retake_attempts']
        site_rows.append({
            **st,
            't_post_plant_win_pct': round(100.0 * st['t_post_plant_wins'] / p_cnt, 1) if p_cnt else None,
            'ct_post_plant_win_pct': round(100.0 * st['ct_retake_wins'] / p_cnt, 1) if p_cnt else None,
            'ct_contested_retake_win_pct': round(100.0 * st['ct_retake_wins'] / att_cnt, 1) if att_cnt else None,
        })

    def summarize_timings(vals: list[float], thresholds: tuple[tuple[str, str, float, float], ...]) -> dict:
        if not vals:
            return {'samples': 0, 'median_seconds': None, 'mean_seconds': None,
                    'min_seconds': None, 'max_seconds': None, 'buckets': []}
        buckets = [
            {
                'bucket': b_key,
                'label_zh': b_zh,
                'count': sum(1 for v in vals if lo <= v < hi),
                'share_pct': round(100.0 * sum(1 for v in vals if lo <= v < hi) / len(vals), 1),
            }
            for b_key, b_zh, lo, hi in thresholds
        ]
        return {
            'samples': len(vals),
            'median_seconds': round(median(vals), 1),
            'mean_seconds': round(mean(vals), 1),
            'min_seconds': round(min(vals), 1),
            'max_seconds': round(max(vals), 1),
            'buckets': buckets,
        }

    contact_vals = [c['seconds'] for c in contact_timings]
    plant_vals = [p['seconds'] for p in plant_timings]

    total_scoped_rounds = sum(
        1 for r in rounds if side_in_scope('T', r['number']) or side_in_scope('CT', r['number'])
    )
    total_plants = site_stats['overall']['plants']

    return {
        'definition_version': COACH_DEFINITION_VERSION,
        'c4_available': c4_available,
        'man_advantage_funnel': {
            'states': funnel_rows,
            'opening_5v4_transitions': {
                **transitions_5v4,
                'win_rate_pct': (
                    round(100.0 * transitions_5v4['won_5v4'] / transitions_5v4['total_5v4'], 1)
                    if transitions_5v4['total_5v4'] else None
                ),
                'immediate_giveback_pct': (
                    round(100.0 * transitions_5v4['immediate_giveback_within_8s'] / transitions_5v4['total_5v4'], 1)
                    if transitions_5v4['total_5v4'] else None
                ),
            },
            'thrown_advantages': thrown_advantages,
        },
        'post_plant_and_retakes': {
            'by_site': site_rows,
            'ct_decision_ledger': ct_post_plant_ledger,
        },
        'timings': {
            'time_to_first_contact': {
                **summarize_timings(contact_vals, (
                    ('fast_under_15s', '快节奏抢点 (<15s)', 0.0, 15.0),
                    ('standard_15_to_45s', '常规默认控图 (15–45s)', 15.0, 45.0),
                    ('slow_over_45s', '慢节奏架枪摸排 (≥45s)', 45.0, float('inf')),
                )),
                'events': contact_timings,
            },
            'time_to_plant': {
                **summarize_timings(plant_vals, (
                    ('fast_exec_under_35s', '快攻提速下包 (<35s)', 0.0, 35.0),
                    ('mid_exec_35_to_70s', '中段控图展开下包 (35–70s)', 35.0, 70.0),
                    ('late_exec_over_70s', '残局/读秒极限下包 (≥70s)', 70.0, float('inf')),
                )),
                'by_site_median_seconds': {
                    s: round(median(plant_timings_by_site[s]), 1) if plant_timings_by_site[s] else None
                    for s in ('A', 'B')
                },
                'events': plant_timings,
            },
        },
        'bombsite_hits': {
            'total_rounds': total_scoped_rounds,
            'planted_rounds': total_plants,
            'no_plant_rounds': max(0, total_scoped_rounds - total_plants),
            'planted_A': site_stats['A']['plants'],
            'planted_B': site_stats['B']['plants'],
            'planted_unknown': site_stats['unknown']['plants'],
            'planted_A_share_pct': round(100.0 * site_stats['A']['plants'] / total_plants, 1) if total_plants else None,
            'planted_B_share_pct': round(100.0 * site_stats['B']['plants'] / total_plants, 1) if total_plants else None,
            'unplanted_inferred_contacts': {
                'evidence_layer': 'tactical_inference',
                'note': '未下包回合仅按首次出现 BombsiteA/BombsiteB 交火记录推断受压包点；可能是佯攻或单摸侦察。',
                **unplanted_site_inference,
            },
        },
    }
