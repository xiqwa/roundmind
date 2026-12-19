"""Position-specific weakness diagnosis calibrated to each player's T and CT pro roles."""
from __future__ import annotations

import math
from collections import defaultdict
from pathlib import Path

from ..replay import TICK_RATE
from .common import AWP_ITEMS, evidence_link, observed_incendiary_price, value_inventory
from .duels import duels_report
from .roles import ROLE_LABELS_ZH
from .utility_coach import utility_coach_report

COUNTER_STRAFE_WEAPONS = {'ak47', 'm4a1', 'm4a1_silencer', 'galilar', 'famas', 'sg556', 'aug', 'deagle'}
MOVING_SHOT_SPEED_THRESHOLD = 75.0
SEVERITY_ORDER = {'high': 0, 'medium': 1, 'low': 2}


def _valid_xyz(pos) -> bool:
    return (
        isinstance(pos, (list, tuple))
        and len(pos) == 3
        and all(isinstance(v, (int, float)) and math.isfinite(v) for v in pos)
    )


def _weakness(
    *,
    role_context: str,
    side: str,
    category: str,
    title_zh: str,
    severity: str,
    metric_value: dict,
    role_expectation: dict,
    evidence: list[dict],
    actionable_drill_zh: str,
    alternative_explanation: str,
) -> dict | None:
    clean_ev = [e for e in evidence if isinstance(e, dict) and 'round' in e and 'tick' in e]
    if not clean_ev:
        return None
    tags = '、'.join(e['label'] for e in clean_ev[:4])
    if len(clean_ev) > 4:
        tags += f' 等 {len(clean_ev)} 处'
    role_expectation = {**role_expectation, 'basis': 'training_heuristic',
                        'display': '练习参考（非职业统计）· ' + role_expectation['display']}
    role_zh = ROLE_LABELS_ZH.get(role_context, '通用枪法基本功')
    detail = (
        f'【{role_zh}】{metric_value["display"]}（位置对标：{role_expectation["display"]}）。'
        f' 证据：{tags}。'
    )
    return {
        'role_context': role_context,
        'role_context_zh': role_zh,
        'side': side,
        'category': category,
        'title': title_zh,
        'title_zh': title_zh,
        'severity': severity,
        'occurrences': len(clean_ev),
        'metric_value': metric_value,
        'role_expectation': role_expectation,
        'detail': detail,
        'evidence_layer': 'tactical_inference',
        'evidence': clean_ev,
        'evidence_links': clean_ev,
        'actionable_drill': actionable_drill_zh,
        'actionable_drill_zh': actionable_drill_zh,
        'alternative_explanation': alternative_explanation,
    }


def diagnose_players_by_role(
    match: dict,
    role_profiles: list[dict],
    *,
    archive: Path | None = None,
    duels: dict | None = None,
    util: dict | None = None,
) -> dict[str, list[dict]]:
    """Diagnose role-calibrated shortcomings for each player in role_profiles."""
    rounds = {r['number']: r for r in match.get('rounds', ())}
    duels_data = duels if duels is not None else duels_report(match, archive)
    trade_window = duels_data['trade_window_seconds']
    util_data = util if util is not None else utility_coach_report(match)
    inc_price = observed_incendiary_price(match)
    raw_economy = match.get('economy') if isinstance(match.get('economy'), dict) else {}

    enemy_kills_by_round = defaultdict(list)
    for k in sorted(match.get('kills', ()), key=lambda e: (e['tick'], e['id'])):
        if k.get('enemy'):
            enemy_kills_by_round[k['round']].append(k)

    damage_by_round = defaultdict(list)
    for h in sorted(match.get('damage', ()), key=lambda e: (e['tick'], e['id'])):
        if h.get('enemy'):
            damage_by_round[h['round']].append(h)

    shots_by_player = defaultdict(list)
    awp_shots_by_round_player = defaultdict(list)
    for s in sorted(match.get('shots', ()), key=lambda e: (e['tick'], e['id'])):
        aid = s.get('actor_id')
        if not aid:
            continue
        if s.get('weapon') in COUNTER_STRAFE_WEAPONS and s.get('speed') is not None:
            shots_by_player[aid].append(s)
        if s.get('weapon') == 'awp':
            awp_shots_by_round_player[s['round'], aid].append(s)

    flash_detonates_by_round_side = defaultdict(list)
    flash_throws_by_player = defaultdict(list)
    for u in match.get('utility', ()):
        if u.get('type') == 'flashbang':
            if u.get('action') == 'detonate' and u.get('side'):
                flash_detonates_by_round_side[u['round'], u['side']].append(u)
            elif u.get('action') == 'throw' and u.get('actor_id') and u.get('side') == 'T':
                flash_throws_by_player[u['actor_id']].append(u)

    plants_by_round = {}
    for c4 in match.get('c4', ()):
        if c4.get('action') == 'bomb_planted':
            plants_by_round.setdefault(c4['round'], c4['tick'])

    duel_by_pid = {p['id']: p for p in duels_data['players']}
    failures_by_victim = defaultdict(list)
    failures_by_near_or_attempt = defaultdict(list)
    for f in duels_data['trades']['failures_ledger']:
        failures_by_victim[f['victim_id']].append(f)
        for m_id in f.get('attempting_teammates', ()):
            failures_by_near_or_attempt[m_id].append(f)
        near_id = f.get('nearest_teammate_id')
        near_d = f.get('nearest_teammate_distance')
        if near_id and near_d is not None and near_d <= 650.0 and near_id not in f.get('attempting_teammates', ()):
            failures_by_near_or_attempt[near_id].append(f)

    trades_by_trader = defaultdict(list)
    for tr in duels_data['trades']['trades_ledger']:
        trades_by_trader[tr['trader_id']].append(tr)

    unused_by_victim = defaultdict(list)
    for un in util_data['unused_utility_deaths']['events']:
        unused_by_victim[un['victim_id']].append(un)

    team_flashes_by_thrower = defaultdict(list)
    for inc in util_data['team_flash_incidents']:
        team_flashes_by_thrower[inc['thrower_id']].append(inc)

    results: dict[str, list[dict]] = {}

    for prof in role_profiles:
        pid = prof['player_id']
        p_name = prof['player_name']
        t_role = prof['t_role']['role'] if prof.get('t_role') else None
        ct_role = prof['ct_role']['role'] if prof.get('ct_role') else None
        primary_role = prof['primary_tendency']['role']
        d_row = duel_by_pid.get(pid, {})
        feats = prof['feature_breakdown']

        items: list[dict] = []

        # =====================================================================
        # 1. T-SIDE ROLE-SPECIFIC DIAGNOSIS
        # =====================================================================
        if t_role == 'Entry Rifler':
            # (A) Untraded T opening deaths
            t_open_d = d_row.get('t_opening_deaths', 0)
            untraded_t_open = [
                f for f in failures_by_victim[pid]
                if f['opening'] and f['victim_side'] == 'T'
            ]
            if untraded_t_open and t_open_d >= 1:
                pct = round(100.0 * len(untraded_t_open) / t_open_d, 1)
                if pct > 30.0:
                    w = _weakness(
                        role_context='Entry Rifler',
                        side='T',
                        category='entry_untraded_opening_death',
                        title_zh='突破手：首死后未记录到队友补枪',
                        severity='high' if len(untraded_t_open) >= 2 else 'medium',
                        metric_value={
                            'value': pct,
                            'unit': '%',
                            'sample_n': t_open_d,
                            'display': f'T 侧首死 {t_open_d} 次中有 {len(untraded_t_open)} 次在 {trade_window}s 内无人补枪 ({pct}%)',
                        },
                        role_expectation={
                            'target': '≤30.0%',
                            'display': '首死后未被补枪的占比可先以 ≤30% 为练习目标，样本少时逐次回看',
                        },
                        evidence=[f['evidence'] for f in untraded_t_open],
                        actionable_drill_zh='对比两人接敌时的视角。下次拉出前，先确认第二名队友是否能看到同一枪线。',
                        alternative_explanation='也可能是二线补枪手被烟火阻断或遭远端 AWP 抽人无法对枪，需在 2D 回放同时检查二线队友站位。',
                    )
                    if w:
                        items.append(w)

            # (B) Dry-peek T opening deaths without friendly flash detonation in prior 3.5s
            dry_openings = []
            for r_num, rnd in rounds.items():
                if rnd.get('players', {}).get(pid) != 'T':
                    continue
                for k in enemy_kills_by_round[r_num]:
                    if k['id'] == rnd.get('opening_kill') and k.get('victim_id') == pid:
                        recent_flashes = [
                            fl for fl in flash_detonates_by_round_side[r_num, 'T']
                            if 0 <= k['tick'] - fl['tick'] <= round(3.5 * TICK_RATE)
                        ]
                        if not recent_flashes:
                            dry_openings.append(
                                evidence_link(r_num, k['tick'], event_kind='kills', event_id=k['id'],
                                              note='T 首死前 3.5s 无己方闪光爆开掩护')
                            )
            if util_data.get('available') and dry_openings and t_open_d >= 1:
                dry_pct = round(100.0 * len(dry_openings) / t_open_d, 1)
                if dry_pct >= 50.0:
                    w = _weakness(
                        role_context='Entry Rifler',
                        side='T',
                        category='entry_dry_peek_without_flash',
                        title_zh='突破手：首死前 3.5 秒无己方闪光爆开记录',
                        severity='medium',
                        metric_value={
                            'value': dry_pct,
                            'unit': '%',
                            'sample_n': t_open_d,
                            'display': f'{len(dry_openings)}/{t_open_d} 次 T 首死前 3.5s 内无任何己方闪光爆开 ({dry_pct}%)',
                        },
                        role_expectation={
                            'target': '<50.0%',
                            'display': '职业突破位冲击架点枪线时，建议多数首接火绑定队友瞬爆闪或烟火掩护',
                        },
                        evidence=dry_openings,
                        actionable_drill_zh='将第一枪位拉出时机延后 0.5–1.0 秒对齐辅助位瞬爆闪，减少纯靠身法干拉直架点。',
                        alternative_explanation='默认摸排抓 Timing 时刻意不投闪光以免暴露动向，若被对手提前预瞄反架同样会记录为无闪首死。',
                    )
                    if w:
                        items.append(w)

        elif t_role == 'Trade / Pack Rifler':
            # Missed nearby trade windows on T or overall
            t_missed = [f for f in failures_by_near_or_attempt[pid] if f['victim_side'] == 'T']
            relevant_missed = t_missed
            t_trades_done = [tr for tr in trades_by_trader[pid] if tr['victim_side'] == 'T']
            relevant_done = t_trades_done
            opp_total = len(relevant_done) + len(relevant_missed)
            if relevant_missed and opp_total >= 1:
                conv_pct = round(100.0 * len(relevant_done) / opp_total, 1)
                if conv_pct < 60.0:
                    w = _weakness(
                        role_context='Trade / Pack Rifler',
                        side='T',
                        category='pack_rifler_missed_refrag',
                        title_zh=f'二线步枪手：队友阵亡后 {trade_window} 秒内未完成补枪',
                        severity='high' if len(relevant_missed) >= 2 else 'medium',
                        metric_value={
                            'value': conv_pct,
                            'unit': '%',
                            'sample_n': opp_total,
                            'display': f'近距或接战候选 {opp_total} 次中补枪 {len(relevant_done)} 次、未补 {len(relevant_missed)} 次（占比 {conv_pct}%）',
                        },
                        role_expectation={
                            'target': '≥60.0%',
                            'display': '可先以近距或已交火时完成补枪的比例 ≥60% 为目标，隔烟或隔墙的片段单独看',
                        },
                        evidence=[f['evidence'] for f in relevant_missed],
                        actionable_drill_zh='第一身位队友接火瞬间同步大拉双架（Swing together），避免等队友倒地且对手缩回掩体后再慢半拍单拉。',
                        alternative_explanation='对手可能已经封烟撤退，另一侧也可能有人架住路线。此时追击会增加第二人阵亡的风险。',
                    )
                    if w:
                        items.append(w)

        elif t_role == 'Lurker':
            # Do NOT penalize Lurker for distance from teammates! Instead check Lurker-specific sins:
            # (A) Lurker dying FIRST (opening pickoff gifting 4v5!)
            lurk_open_deaths = [
                f for f in failures_by_victim[pid]
                if f['opening'] and f['victim_side'] == 'T'
            ]
            t_rounds_n = feats.get('t_rounds') or 1
            if lurk_open_deaths:
                rate_pct = round(100.0 * len(lurk_open_deaths) / t_rounds_n, 1)
                w = _weakness(
                    role_context='Lurker',
                    side='T',
                    category='lurker_opening_pickoff',
                    title_zh='自由人：首死后未记录到队友补枪',
                    severity='high',
                    metric_value={
                        'value': len(lurk_open_deaths),
                        'unit': 'count',
                        'sample_n': t_rounds_n,
                        'display': f'{t_rounds_n} 个 T 回合中发生 {len(lurk_open_deaths)} 次未获补枪的首死 ({rate_pct}%)',
                    },
                    role_expectation={
                        'target': '0 次 (≤10%)',
                        'display': '比较提前接战和保持牵制两种选择，留意被击杀后队友是否有补枪机会',
                    },
                    evidence=[f['evidence'] for f in lurk_open_deaths],
                    actionable_drill_zh='大部队爆弹吸引注意前以架防前压、听转点信息为主，不在无信息边路主动干拉直架位。',
                    alternative_explanation='该回合也可能在单人制造假打动静，或遭遇 CT 多人非常规反清前顶。',
                )
                if w:
                    items.append(w)

            # (B) Lurker timing desync from main pack execute (4 teammates die while lurker has 0 kills & <30 dmg prior)
            desync_evs = []
            for r_num, rnd in rounds.items():
                roster = rnd.get('players', {})
                if roster.get(pid) != 'T' or 'damage' not in match:
                    continue
                t_deaths = [
                    k for k in enemy_kills_by_round[r_num]
                    if (k.get('victim_side') == 'T' or roster.get(k.get('victim_id')) == 'T')
                ]
                mate_deaths = [k for k in t_deaths if k.get('victim_id') != pid and roster.get(k.get('victim_id')) == 'T']
                own_death = next((k for k in t_deaths if k.get('victim_id') == pid), None)
                if len(mate_deaths) >= 4 and (own_death is None or own_death['tick'] > mate_deaths[3]['tick']):
                    fourth_tick = mate_deaths[3]['tick']
                    kills_before_wipe = [
                        k for k in enemy_kills_by_round[r_num]
                        if k.get('actor_id') == pid and k['tick'] <= fourth_tick
                    ]
                    dmg_before_wipe = sum(
                        h.get('hp', 0) for h in damage_by_round[r_num]
                        if h.get('actor_id') == pid and h['tick'] <= fourth_tick
                    )
                    if not kills_before_wipe and dmg_before_wipe < 30:
                        desync_evs.append(
                            evidence_link(
                                r_num, fourth_tick, event_kind='kills', event_id=mate_deaths[3]['id'],
                                note=f'第 4 名队友阵亡前 {p_name} 0 击杀、{dmg_before_wipe} 伤害',
                            )
                        )
            if desync_evs:
                w = _weakness(
                    role_context='Lurker',
                    side='T',
                    category='lurker_desync_from_pack',
                    title_zh='自由人：复核与队友的交火时机',
                    severity='medium' if len(desync_evs) == 1 else 'high',
                    metric_value={
                        'value': len(desync_evs),
                        'unit': 'rounds',
                        'sample_n': t_rounds_n,
                        'display': f'{len(desync_evs)} 个 T 回合中，第四名队友阵亡前个人零击杀且伤害 <30',
                    },
                    role_expectation={
                        'target': '0 回合',
                        'display': '可从正面接火前 3 秒看到接火后 5 秒，检查何时有机会牵制回防或夹击',
                    },
                    evidence=desync_evs,
                    actionable_drill_zh='以正面第一颗爆弹烟/首接火枪声为同步信号立即提速摸排，迫使 CT 回防背身受敌。',
                    alternative_explanation='若队友在极短时间（<4s）内连续阵亡，自由人客观上来不及赶到或只能原地转保枪。',
                )
                if w:
                    items.append(w)

        elif t_role == 'Support Rifler':
            # (A) Low effective flash rate or flashing teammates
            ft = len(flash_throws_by_player[pid])
            eff_e = sum(1 for ev in match.get('utility', ())
                        if ev.get('side') == 'T' and ev.get('actor_id') == pid
                        and ev.get('type') == 'flashbang' and ev.get('action') == 'blind'
                        and ev.get('relationship') == 'enemy' and (ev.get('blind_seconds') or 0) > 1.0)
            eff_rate = round(eff_e / ft, 2) if ft else 0.0
            t_flashes = [inc for inc in team_flashes_by_thrower[pid] if inc.get('side') == 'T']
            if ft and ((ft >= 3 and eff_rate < 0.30) or t_flashes):
                ev_links = [inc['evidence'] for inc in t_flashes]
                if not ev_links:
                    ev_links = [
                        evidence_link(th['round'], th['tick'], event_kind='utility', event_id=th['id'],
                                      note='闪光投掷样本（复查爆点与敌方背闪空间）')
                        for th in flash_throws_by_player[pid][:4]
                    ]
                w = _weakness(
                    role_context='Support Rifler',
                    side='T',
                    category='support_flash_yield_or_teamflash',
                    title_zh='辅助位：闪光有效致盲率偏低或误白前排队友',
                    severity='medium' if len(t_flashes) >= 2 or (ft >= 5 and eff_rate < 0.2) else 'low',
                    metric_value={
                        'value': eff_rate,
                        'unit': 'enemies_per_flash',
                        'sample_n': ft,
                        'display': f'投闪 {ft} 颗，有效致盲敌方 (>1s) {eff_e} 人次 ({eff_rate}/颗)，误白队友 (>1s) {len(t_flashes)} 次',
                    },
                    role_expectation={
                        'target': '≥0.35 有效敌闪/颗 且 队闪=0',
                        'display': '职业辅助步枪手闪光应精准覆盖直架死角（≥0.35 有效敌闪/颗）并与突破手出点口令严格对齐',
                    },
                    evidence=ev_links,
                    actionable_drill_zh='进跑图服校准爆弹瞬爆闪落点（避免在空中过早爆开留给对手回头时间），并固定出点前 1 秒报闪。',
                    alternative_explanation='默认控图阶段的驱赶闪旨在逼退对手而非直接致盲，客观上会拉低单颗致盲均值。',
                )
                if w:
                    items.append(w)

            # (B) Dying before plant with >=2 unused grenades
            pre_plant_unused = [
                un for un in unused_by_victim[pid]
                if un.get('victim_side') == 'T' and un['grenade_count'] >= 2
                and (plants_by_round.get(un['round']) is None or un['tick'] < plants_by_round[un['round']])
            ]
            if pre_plant_unused:
                lost_usd = sum(u['approx_value_lost'] for u in pre_plant_unused)
                w = _weakness(
                    role_context='Support Rifler',
                    side='T',
                    category='support_early_death_with_utility',
                    title_zh='辅助位：阵亡时仍携多颗道具，复核投掷时机',
                    severity='high' if any(u['full_utility_belt'] for u in pre_plant_unused) else 'medium',
                    metric_value={
                        'value': len(pre_plant_unused),
                        'unit': 'deaths',
                        'sample_n': feats.get('t_rounds', 0),
                        'display': f'{len(pre_plant_unused)} 次在下包前携带 ≥2 颗未投道具阵亡（损失约 ${lost_usd}）',
                    },
                    role_expectation={
                        'target': '减少携多颗道具阵亡的次数',
                        'display': '辅助道具手在交完爆弹核心烟闪前应居于二三身位保护存活，避免持关键烟闪抢第一枪位',
                    },
                    evidence=[u['evidence'] for u in pre_plant_unused],
                    actionable_drill_zh='爆弹展开前保持在突破手身后掩体位，交完过点烟与反清闪后再补上第二枪线。',
                    alternative_explanation='若前排突破手提前倒地或敌方穿烟偷袭后排，辅助位会被迫持道具提前接战。',
                )
                if w:
                    items.append(w)

        # =====================================================================
        # 2. AWPer / CT AWPer ROLE-SPECIFIC DIAGNOSIS
        # =====================================================================
        if primary_role == 'AWPer' or t_role == 'AWPer' or ct_role == 'CT AWPer':
            awp_role_label = 'CT AWPer' if (ct_role == 'CT AWPer' and t_role != 'AWPer' and primary_role != 'AWPer') else 'AWPer'
            # (A) Missed AWP shot -> stayed within <=250 units -> punished within 6.0s
            repeek_punished = []
            zero_impact_awp_deaths = []
            awp_r_int = 0

            for r_num, rnd in rounds.items():
                p_side = rnd.get('players', {}).get(pid)
                if not p_side or (awp_role_label == 'CT AWPer' and p_side != 'CT'):
                    continue
                r_kills = enemy_kills_by_round[r_num]
                own_kills = [k for k in r_kills if k.get('actor_id') == pid]
                own_death = next((k for k in r_kills if k.get('victim_id') == pid), None)
                awp_shots = awp_shots_by_round_player.get((r_num, pid), ())
                w = raw_economy.get(str(r_num), {}).get(pid, {}) if isinstance(raw_economy, dict) else {}
                inv_freeze = w.get('freeze_inventory') or ()
                inv_death = own_death.get('victim_inventory') or () if own_death else ()
                had_awp = (
                    bool(awp_shots)
                    or w.get('active_weapon') in AWP_ITEMS
                    or any(i in AWP_ITEMS for i in inv_freeze)
                    or any(i in AWP_ITEMS for i in inv_death)
                )

                if had_awp:
                    awp_r_int += 1
                if own_death and had_awp:
                    if not own_kills:
                        zero_impact_awp_deaths.append(
                            evidence_link(
                                r_num, own_death['tick'], event_kind='kills', event_id=own_death['id'],
                                note='本回合有 AWP 持枪或开火记录，0 击杀阵亡',
                            )
                        )
                    kill_ticks = {k['tick'] for k in own_kills}
                    hit_ticks = {h['tick'] for h in damage_by_round[r_num]
                                 if h.get('actor_id') == pid and h.get('weapon') == 'awp'}
                    missed_before_death = [
                        sh for sh in awp_shots
                        if 'damage' in match and sh['tick'] not in kill_ticks | hit_ticks
                        and 0 < own_death['tick'] - sh['tick'] <= 6 * TICK_RATE
                    ]
                    if missed_before_death:
                        last_miss = missed_before_death[-1]
                        s_pos = last_miss.get('position')
                        d_pos = own_death.get('victim_position')
                        moved = (
                            math.hypot(d_pos[0] - s_pos[0], d_pos[1] - s_pos[1])
                            if _valid_xyz(s_pos) and _valid_xyz(d_pos) else None
                        )
                        if moved is not None and moved <= 260.0:
                            gap_s = (own_death['tick'] - last_miss['tick']) / TICK_RATE
                            repeek_punished.append(
                                evidence_link(
                                    r_num, own_death['tick'], event_kind='kills', event_id=own_death['id'],
                                    note=f'tick {last_miss["tick"]} AWP 开火当刻无对敌伤害记录，{gap_s:.1f}s 后阵亡，两处相距 {round(moved)} 单位',
                                )
                            )

            if repeek_punished:
                w = _weakness(
                    role_context=awp_role_label,
                    side='CT' if awp_role_label == 'CT AWPer' else 'ALL',
                    category='awp_miss_hold_punished',
                    title_zh='狙击手：开火后在附近阵亡，复看退路',
                    severity='high',
                    metric_value={
                        'value': len(repeek_punished),
                        'unit': 'deaths',
                        'sample_n': awp_r_int,
                        'display': f'{len(repeek_punished)} 次 AWP 开火当刻无对敌伤害记录，6s 内阵亡（两点水平距离 ≤260 单位）',
                    },
                    role_expectation={
                        'target': '0 次',
                        'display': '开火后检查退路和第二架点，结合掩体与队友站位决定是否继续架枪',
                    },
                    evidence=repeek_punished,
                    actionable_drill_zh='先标出第一枪后的退路。分别试一次退到第二架点和等队友给闪再架，比较暴露时间。',
                    alternative_explanation='死角单点位（无退路地形）或已被敌方燃烧瓶封死退路时，狙击手只能原地强行再架一枪。',
                )
                if w:
                    items.append(w)

            if zero_impact_awp_deaths and len(zero_impact_awp_deaths) / awp_r_int > 0.25:
                pct = round(100.0 * len(zero_impact_awp_deaths) / awp_r_int, 1)
                w = _weakness(
                    role_context=awp_role_label,
                    side='CT' if awp_role_label == 'CT AWPer' else 'ALL',
                    category='awp_zero_impact_loss',
                    title_zh='狙击手：持狙回合零击杀阵亡，检查队友能否回收',
                    severity='high' if len(zero_impact_awp_deaths) >= 2 else 'medium',
                    metric_value={
                        'value': pct,
                        'unit': '%',
                        'sample_n': awp_r_int,
                        'display': f'{len(zero_impact_awp_deaths)}/{awp_r_int} 个持狙回合 0 击杀阵亡 ({pct}%)',
                    },
                    role_expectation={
                        'target': '≤25.0%',
                        'display': '可先以持狙回合拿到击杀或存活的比例 ≥75% 为目标，同时复核伤害与队友回收情况',
                    },
                    evidence=zero_impact_awp_deaths,
                    actionable_drill_zh='视野被烟闪挡住时，比较原地等待、后撤回防和保狙三种选择，看看哪条路线有队友掩护。',
                    alternative_explanation='若包含回合末残局 1v4 被迫交火或替队友挡枪阵亡，掉狙并非开局架点失误。',
                )
                if w:
                    items.append(w)

        # =====================================================================
        # 3. CT-SIDE ROLE-SPECIFIC DIAGNOSIS
        # =====================================================================
        if ct_role == 'Site Anchor':
            # (A) 0-for-1 site collapse on CT deaths
            ct_deaths = []
            zero_kill_ct_deaths = []
            ct_delay_util_deaths = []

            for r_num, rnd in rounds.items():
                if rnd.get('players', {}).get(pid) != 'CT':
                    continue
                r_kills = enemy_kills_by_round[r_num]
                own_death = next((k for k in r_kills if k.get('victim_id') == pid), None)
                if not own_death:
                    continue
                ct_deaths.append(own_death)
                kills_before_d = [k for k in r_kills if k.get('actor_id') == pid and k['tick'] <= own_death['tick']]
                if not kills_before_d:
                    zero_kill_ct_deaths.append(
                        evidence_link(
                            r_num, own_death['tick'], event_kind='kills', event_id=own_death['id'],
                            note='CT 驻守防区阵亡前 0 击杀（一换零失守）',
                        )
                    )
                v_inv = own_death.get('victim_inventory')
                if isinstance(v_inv, list):
                    val = value_inventory(v_inv, incendiary_cost=inc_price)
                    stop_nades = [g['name_zh'] for g in val['grenades'] if g['type'] in ('smokegrenade', 'incgrenade', 'molotov')]
                    if stop_nades:
                        ct_delay_util_deaths.append(
                            evidence_link(
                                r_num, own_death['tick'], event_kind='kills', event_id=own_death['id'],
                                note=f'CT 阵亡时口袋仍留有阻断道具（{"、".join(stop_nades)}）',
                            )
                        )

            if zero_kill_ct_deaths and ct_deaths:
                zk_pct = round(100.0 * len(zero_kill_ct_deaths) / len(ct_deaths), 1)
                if zk_pct > 45.0:
                    w = _weakness(
                        role_context='Site Anchor',
                        side='CT',
                        category='anchor_zero_kill_collapse',
                        title_zh='主点人：接敌一换零阵亡，未能换人或拖足回防时间',
                        severity='high' if len(zero_kill_ct_deaths) >= 3 else 'medium',
                        metric_value={
                            'value': zk_pct,
                            'unit': '%',
                            'sample_n': len(ct_deaths),
                            'display': f'CT 侧阵亡 {len(ct_deaths)} 次中有 {len(zero_kill_ct_deaths)} 次为 阵亡前 0 击杀 ({zk_pct}%)',
                        },
                        role_expectation={
                            'target': '≤40.0%',
                            'display': '职业主点死守位要求“至少换一或存活等回防”，复看接敌时队友能否及时支援',
                        },
                        evidence=zero_kill_ct_deaths,
                        actionable_drill_zh='放弃第一身位直架硬拼，改用只打第一枪就缩回包点死角/交脚下烟的“看一眼打一枪”拖延站位（Jiggle & Fall back）。',
                        alternative_explanation='若该回合为其他防区先失守后的少打多回防阵亡，而非本包点正面被突破，应区分回防难度。',
                    )
                    if w:
                        items.append(w)

            if ct_delay_util_deaths:
                w = _weakness(
                    role_context='Site Anchor',
                    side='CT',
                    category='anchor_died_holding_stop_utility',
                    title_zh='主点人：口袋留存烟/火阻断道具未投即阵亡',
                    severity='medium',
                    metric_value={
                        'value': len(ct_delay_util_deaths),
                        'unit': 'deaths',
                        'sample_n': feats.get('ct_rounds', 0),
                        'display': f'{len(ct_delay_util_deaths)} 次在 CT 阵亡时仍持有未投出的烟雾弹或燃烧弹',
                    },
                    role_expectation={
                        'target': '0 次',
                        'display': '观察烟火能否延缓进点，为协防队友争取时间',
                    },
                    evidence=ct_delay_util_deaths,
                    actionable_drill_zh='把回放停在对手投出进点烟闪的时刻，看看附近有没有能安全封住通道的掩体。',
                    alternative_explanation='前期默认留烟应对尾段爆弹是合理的资源留存；若敌方静步偷袭秒杀主点人，客观上没有切道具窗口。',
                )
                if w:
                    items.append(w)

        elif ct_role == 'Rotator / Star Rifler':
            # Untraded CT opening deaths (over-aggression in Mid/Connector) or rotation isolation
            ct_open_untraded = [
                f for f in failures_by_victim[pid]
                if f['opening'] and f['victim_side'] == 'CT'
            ]
            ct_rounds_n = feats.get('ct_rounds') or 1
            if ct_open_untraded:
                w = _weakness(
                    role_context='Rotator / Star Rifler',
                    side='CT',
                    category='rotator_untraded_opening_aggression',
                    title_zh='协防位：CT 首死后未记录到补枪',
                    severity='high' if len(ct_open_untraded) >= 2 else 'medium',
                    metric_value={
                        'value': len(ct_open_untraded),
                        'unit': 'deaths',
                        'sample_n': ct_rounds_n,
                        'display': f'{ct_rounds_n} 个 CT 回合发生 {len(ct_open_untraded)} 次无补枪 CT 首死',
                    },
                    role_expectation={
                        'target': '0–1 次 (被补或全身而退)',
                        'display': '协防位率先阵亡时，回看两侧防守队员下一步需要兼顾哪些角度',
                    },
                    evidence=[f['evidence'] for f in ct_open_untraded],
                    actionable_drill_zh='拿到信息后先看队友能否掩护，比较继续对枪和借烟闪退回防区的风险。',
                    alternative_explanation='经济劣势局（强起/半起）主动前顶赌枪找突破口属于合理的战术博弈。',
                )
                if w:
                    items.append(w)

            ct_missed_trades = [f for f in failures_by_near_or_attempt[pid] if f['victim_side'] == 'CT']
            if ct_missed_trades:
                w = _weakness(
                    role_context='Rotator / Star Rifler',
                    side='CT',
                    category='rotator_missed_ct_refrag',
                    title_zh=f'协防位：队友阵亡后 {trade_window} 秒内未完成补枪',
                    severity='medium',
                    metric_value={
                        'value': len(ct_missed_trades),
                        'unit': 'windows',
                        'sample_n': ct_rounds_n,
                        'display': f'CT 侧协防/回防阶段出现 {len(ct_missed_trades)} 次近距或已接火漏补枪',
                    },
                    role_expectation={
                        'target': '协同双拉同步补枪',
                        'display': '支援到位后，和主点或回防队友尝试同时看到同一处交火点',
                    },
                    evidence=[f['evidence'] for f in ct_missed_trades],
                    actionable_drill_zh='回防前先看剩余时间。时间充足时，试着等第二名队友到位后从两个方向一起清点。',
                    alternative_explanation='下包后读秒紧迫（C4 剩余 <12s）时，协防位往往被迫不等队友强行单拉抢时间。',
                )
                if w:
                    items.append(w)

        # =====================================================================
        # 4. UNIVERSAL RIFLE MECHANICS CHECK (Counter-strafing speed > 75 u/s)
        # =====================================================================
        r_shots = shots_by_player[pid]
        if len(r_shots) >= 8:
            moving_shots = [s for s in r_shots if s['speed'] > MOVING_SHOT_SPEED_THRESHOLD]
            moving_pct = round(100.0 * len(moving_shots) / len(r_shots), 1)
            # Calibrate threshold slightly by role (Entry close-quarters gets 25%, precision roles 20%)
            speed_limit_pct = 25.0 if t_role == 'Entry Rifler' else 20.0
            if moving_pct > speed_limit_pct:
                worst_shots = sorted(moving_shots, key=lambda s: -s['speed'])[:5]
                ev_shots = [
                    evidence_link(
                        s['round'], s['tick'], event_kind='shots', event_id=s['id'],
                        note=f'{s["weapon"]} 开火水平移速 {round(s["speed"])} u/s (>75 u/s 复核线)',
                    )
                    for s in worst_shots
                ]
                w = _weakness(
                    role_context=primary_role,
                    side='ALL',
                    category='mechanics_counter_strafe_speed',
                    title_zh='枪法基本功：步枪/沙鹰移动中开火偏多，复核急停时机',
                    severity='medium' if moving_pct > 32.0 else 'low',
                    metric_value={
                        'value': moving_pct,
                        'unit': '%',
                        'sample_n': len(r_shots),
                        'display': f'{len(moving_shots)}/{len(r_shots)} 发步枪/沙鹰开火时移速 >75 u/s ({moving_pct}%)',
                    },
                    role_expectation={
                        'target': f'≤{speed_limit_pct:.0f}%',
                        'display': f'以 ≤75 u/s 为本次练习线，达标开火率建议 ≥{100 - int(speed_limit_pct)}%',
                    },
                    evidence=ev_shots,
                    actionable_drill_zh='练习反向急停按键与开火节奏，避免边按方向键边提前扣扳机或被命中减速前移动扫射。',
                    alternative_explanation='贴脸（<250 单位）紧急遭遇战、穿烟压制扫射或边退边掩护泼水时，移动开火属于合理操作。',
                )
                if w:
                    items.append(w)

        items.sort(key=lambda item: (SEVERITY_ORDER.get(item['severity'], 9), -item['occurrences']))
        results[pid] = items

    return results
