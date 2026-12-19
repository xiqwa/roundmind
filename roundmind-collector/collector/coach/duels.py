"""Coach-grade duels, trades, multi-kills, clutches, KAST tick proofs, and Impact/Rating."""
from __future__ import annotations

import math
from collections import defaultdict
from pathlib import Path
from statistics import median

from ..demo import GUNS
from ..replay import TICK_RATE, read_frames
from .common import COACH_DEFINITION_VERSION, TEAM_SIDES, evidence_link, find_trade, player_names, team_context

NEARBY_TRADE_DISTANCE = 650.0
SHOT_PROXIMITY_DISTANCE = 1000.0

RATING_DISCLOSURE = {
    'tag': '[近似指标 / 公开回归公式]',
    'name': 'HLTV 2.0/2.1 风格公开线性回归近似评分',
    'impact_formula': 'Impact_approx = 2.13 * KPR + 0.42 * APR - 0.41',
    'rating_formula': (
        'Rating_approx = 0.0073 * KAST_pct + 0.3591 * KPR - 0.5329 * DPR '
        '+ 0.2372 * Impact_approx + 0.0032 * ADR + 0.1587'
    ),
    'coefficients': {
        'impact': {'kpr': 2.13, 'apr': 0.42, 'intercept': -0.41},
        'rating': {
            'kast_pct': 0.0073,
            'kpr': 0.3591,
            'dpr': -0.5329,
            'impact': 0.2372,
            'adr': 0.0032,
            'intercept': 0.1587,
        },
    },
    'disclaimer': (
        'HLTV 官方未公开 2.0/2.1 内部闭源权重，本指标采用社区公开回归系数计算；'
        '缺少助攻或存活采样时返回 None，绝不静默代 0。'
    ),
}


def _valid_xyz(pos) -> bool:
    return (
        isinstance(pos, (list, tuple))
        and len(pos) == 3
        and all(isinstance(v, (int, float)) and math.isfinite(v) for v in pos)
    )


def _zone_label(kill: dict, role: str) -> str | None:
    key = 'attacker_place' if role == 'attacker' else 'victim_place'
    place = kill.get(key)
    return place if isinstance(place, str) and place else None


def _round_clutches_from_deaths(rnd: dict, all_round_deaths: list[dict], names: dict[str, str],
                                team_by_side: dict[str, str], snapshots: dict) -> list[dict]:
    """Detect exact 1vN clutch entry ticks on complete 5v5 rounds."""
    roster = rnd.get('players', {})
    by_side = {
        faction: {pid for pid, s in roster.items() if s == faction}
        for faction in TEAM_SIDES
    }
    if len(roster) != 10 or any(len(by_side[s]) != 5 for s in TEAM_SIDES):
        return []

    # Verify all 10 started alive if live_tick snapshot is present
    live_states = snapshots.get(rnd.get('live_tick'))
    if live_states and len(live_states) == 10:
        if any(not state[2] for state in live_states):
            return []

    alive = {s: set(by_side[s]) for s in TEAM_SIDES}
    entered: dict[str, dict] = {}
    ordered_deaths = sorted(all_round_deaths, key=lambda e: (e['tick'], e['id']))

    # Group deaths by tick so simultaneous deaths on the same tick are resolved atomically before checking 1vN
    idx = 0
    while idx < len(ordered_deaths):
        tick = ordered_deaths[idx]['tick']
        while idx < len(ordered_deaths) and ordered_deaths[idx]['tick'] == tick:
            death = ordered_deaths[idx]
            vid = death.get('victim_id')
            vside = death.get('victim_side') or roster.get(vid)
            if vid and vside in alive:
                alive[vside].discard(vid)
            # Track kills scored by an already-active clutcher
            aid = death.get('actor_id')
            aside = death.get('side')
            if death.get('enemy') and aside in entered and entered[aside]['player_id'] == aid:
                if tick > entered[aside]['entered_tick']:
                    entered[aside]['kills_in_clutch'] += 1
            idx += 1

        for faction in TEAM_SIDES:
            opp = 'CT' if faction == 'T' else 'T'
            if faction not in entered and len(alive[faction]) == 1 and len(alive[opp]) >= 1:
                lone_id = next(iter(alive[faction]))
                opponents = sorted(alive[opp])
                entered[faction] = {
                    'round': rnd['number'],
                    'entered_tick': tick,
                    'player_id': lone_id,
                    'player_name': names.get(lone_id, lone_id),
                    'side': faction,
                    'team': team_by_side.get(faction),
                    'situation': f'1v{len(opponents)}',
                    'opponents_count': len(opponents),
                    'opponents': opponents,
                    'opponent_names': [names.get(oid, oid) for oid in opponents],
                    'kills_in_clutch': 0,
                    'survived': None,
                    'won': rnd.get('winner_side') == faction,
                    'outcome': None,
                    'evidence': evidence_link(rnd['number'], tick, note=f'{names.get(lone_id, lone_id)} 进入 1v{len(opponents)} 残局'),
                }

    clutches = []
    for faction in TEAM_SIDES:
        if faction in entered:
            ep = entered[faction]
            survived = ep['player_id'] in alive[faction]
            ep['survived'] = survived
            if ep['won']:
                ep['outcome'] = 'won'
            elif not survived:
                ep['outcome'] = 'lost_eliminated'
            else:
                ep['outcome'] = 'lost_saved_or_objective'
            clutches.append(ep)
    return clutches


def duels_report(match: dict, archive: Path | None = None, *,
                 player: str | None = None, team: str | None = None,
                 side: str | None = None, round_number: int | None = None,
                 trade_window_seconds: float = 5.0) -> dict:
    window_ticks = max(1, round(trade_window_seconds * TICK_RATE))
    names = player_names(match)
    _, lineups, identities = team_context(match)
    all_rounds = match.get('rounds', ())
    selected_rounds = [r for r in all_rounds if round_number is None or r['number'] == round_number]
    selected_numbers = {r['number'] for r in selected_rounds}

    kills_all_by_round = defaultdict(list)
    enemy_kills_by_round = defaultdict(list)
    for k in sorted(match.get('kills', ()), key=lambda e: (e['tick'], e['id'])):
        kills_all_by_round[k['round']].append(k)
        if k.get('enemy'):
            enemy_kills_by_round[k['round']].append(k)

    damage_by_round = defaultdict(list)
    for hit in sorted(match.get('damage', ()), key=lambda e: (e['tick'], e['id'])):
        damage_by_round[hit['round']].append(hit)

    shots_by_round = defaultdict(list)
    for shot in sorted(match.get('shots', ()), key=lambda e: (e['tick'], e['id'])):
        if shot.get('weapon') in GUNS:
            shots_by_round[shot['round']].append(shot)

    assists_available = any('assister_id' in k for k in match.get('kills', ()))

    frames = {}
    if archive is not None:
        wanted = {
            r['number']: {
                r['live_tick'],
                r['end_tick'],
                *(k['tick'] for k in enemy_kills_by_round[r['number']]),
            }
            for r in selected_rounds
        }
        frames = read_frames(archive, wanted)

    raw_economy = match.get('economy') if isinstance(match.get('economy'), dict) else {}

    def matches_filter(pid: str | None, p_side: str | None, r_num: int) -> bool:
        t_map = identities.get(r_num, {})
        return (
            (player is None or pid == player)
            and (side is None or p_side == side)
            and (team is None or t_map.get(p_side) == team)
        )

    # Per-player accumulators
    p_stats = {}

    def ensure_player(pid: str):
        if pid not in p_stats:
            p_stats[pid] = {
                'id': pid,
                'name': names.get(pid, pid),
                'rounds': 0,
                'wins': 0,
                'kills': 0,
                'deaths': 0,
                'enemy_deaths': 0,
                'assists': 0,
                'flash_assists': 0,
                'survived_rounds': 0,
                'survival_known_rounds': 0,
                'enemy_hp_damage': 0,
                'headshots': 0,
                'opening_kills': 0,
                'opening_deaths': 0,
                'opening_kill_round_wins': 0,
                'opening_death_round_wins': 0,
                't_opening_kills': 0,
                't_opening_deaths': 0,
                'ct_opening_kills': 0,
                'ct_opening_deaths': 0,
                'trade_kill_ids': set(),
                'traded_deaths': 0,
                'untraded_deaths': 0,
                'failed_trade_attempts_involved': 0,
                'refrag_distances': [],
                'death_teammate_distances': [],
                'multi_kills': {'1k': 0, '2k': 0, '3k': 0, '4k': 0, '5k': 0},
                'clutches_attempted': 0,
                'clutches_won': 0,
                'clutches_by_situation': {
                    f'1v{n}': {'attempts': 0, 'wins': 0} for n in range(1, 6)
                },
                'kast_rounds': 0,
                'kast_known_rounds': 0,
                'kast_ledger': [],
            }
        return p_stats[pid]

    opening_duels = []
    pairwise_opening = defaultdict(lambda: {'duels': 0, 'attacker_kills': 0, 'weapons': defaultdict(int), 'zones': defaultdict(int)})
    trades_ledger = []
    trade_failures_ledger = []
    multi_kill_episodes = []
    clutches_ledger = []

    for rnd in selected_rounds:
        r_num = rnd['number']
        team_by_side = identities.get(r_num, {})
        roster = rnd.get('players', {})
        r_enemy_kills = enemy_kills_by_round[r_num]
        r_all_deaths = kills_all_by_round[r_num]
        r_damage = damage_by_round[r_num]
        r_shots = shots_by_round[r_num]
        r_frames = frames.get(r_num, {})
        r_wallets = raw_economy.get(str(r_num), {}) if isinstance(raw_economy, dict) else {}

        # Register round participation & damage for filtered players
        participating_filtered = {}
        for pid, p_side in roster.items():
            if matches_filter(pid, p_side, r_num):
                st = ensure_player(pid)
                st['rounds'] += 1
                st['wins'] += int(p_side == rnd.get('winner_side'))
                participating_filtered[pid] = p_side

        for hit in r_damage:
            aid, aside = hit.get('actor_id'), hit.get('side')
            if hit.get('enemy') and aid in participating_filtered and participating_filtered[aid] == aside:
                ensure_player(aid)['enemy_hp_damage'] += hit.get('hp', 0)

        # Count non-enemy deaths toward DPR as well
        died_in_round = {}
        for d in r_all_deaths:
            vid = d.get('victim_id')
            vside = d.get('victim_side') or roster.get(vid)
            if vid:
                died_in_round[vid] = d
                if vid in participating_filtered and participating_filtered[vid] == vside:
                    ensure_player(vid)['deaths'] += 1

        # Determine round survival for every roster player
        end_snap = {state[0]: state[2] for state in r_frames.get(rnd.get('end_tick'), ())}
        complete_10 = len(roster) == 10
        survival_map: dict[str, tuple[bool | None, str]] = {}
        for pid in roster:
            w = r_wallets.get(pid, {}) if isinstance(r_wallets, dict) else {}
            if w.get('end_alive') is not None:
                survival_map[pid] = (bool(w['end_alive']), 'tick_snapshot')
            elif pid in end_snap and isinstance(end_snap[pid], bool):
                survival_map[pid] = (end_snap[pid], 'replay_frame')
            elif pid in died_in_round:
                survival_map[pid] = (False, 'death_event')
            elif complete_10:
                survival_map[pid] = (True, 'no_death_in_complete_roster')
            else:
                survival_map[pid] = (None, 'unsampled')

        # Track per-round K, A, T proofs and multi-kills
        round_kills_by_actor = defaultdict(list)
        round_assist_proof = {}
        round_traded_proof = {}

        opening_id = rnd.get('opening_kill')
        if opening_id is None and r_enemy_kills:
            opening_id = r_enemy_kills[0]['id']

        for kill in r_enemy_kills:
            kid = kill['id']
            ktick = kill['tick']
            killer, kside = kill.get('actor_id'), kill.get('side')
            victim, vside = kill.get('victim_id'), kill.get('victim_side')
            assister, aside = kill.get('assister_id'), kill.get('assister_side')
            is_opening = (kid == opening_id)

            if killer:
                round_kills_by_actor[killer].append(kill)
            if assister and assister != killer and aside == kside:
                round_assist_proof.setdefault(assister, kill)

            trade_ev = find_trade(kill, r_enemy_kills, window_ticks)

            # Distance from teammates at death tick
            snap_at_death = r_frames.get(ktick)
            nearest_mate = None
            nearest_dist = None
            trader_dist_at_death = None
            teammates_alive_at_death = None
            if snap_at_death and _valid_xyz(kill.get('victim_position')):
                vpos = kill['victim_position']
                mates = [
                    state for state in snap_at_death
                    if state[1] == vside and state[0] != victim and state[2] and _valid_xyz(state[3:6])
                ]
                teammates_alive_at_death = len(mates)
                if mates:
                    dists = [(math.dist(vpos, state[3:6]), state[0]) for state in mates]
                    nearest_dist, nearest_mate = min(dists)
                    if trade_ev:
                        for d_val, m_id in dists:
                            if m_id == trade_ev['actor_id']:
                                trader_dist_at_death = round(d_val, 1)
                                break

            refrag_kill_dist = None
            if trade_ev and _valid_xyz(trade_ev.get('position')) and _valid_xyz(kill.get('victim_position')):
                refrag_kill_dist = round(math.dist(trade_ev['position'], kill['victim_position']), 1)

            if trade_ev and victim:
                round_traded_proof.setdefault(victim, (kill, trade_ev))

            # Record trade or analyze trade attempt failure
            if trade_ev:
                trader_id = trade_ev['actor_id']
                trade_record = {
                    'round': r_num,
                    'death_tick': ktick,
                    'trade_tick': trade_ev['tick'],
                    'delay_seconds': round((trade_ev['tick'] - ktick) / TICK_RATE, 2),
                    'victim_id': victim,
                    'victim_name': names.get(victim, victim),
                    'victim_side': vside,
                    'killer_id': killer,
                    'killer_name': names.get(killer, killer),
                    'trader_id': trader_id,
                    'trader_name': names.get(trader_id, trader_id),
                    'trade_weapon': trade_ev.get('weapon'),
                    'opening_death_traded': is_opening,
                    'refrag_distance': refrag_kill_dist,
                    'trader_distance_at_death': trader_dist_at_death,
                    'evidence': evidence_link(r_num, trade_ev['tick'], event_kind='kills', event_id=trade_ev['id'],
                                              note=f'{names.get(trader_id, trader_id)} 补枪击杀 {names.get(killer, killer)}'),
                }
                if (matches_filter(victim, vside, r_num) or matches_filter(trader_id, vside, r_num)
                        or matches_filter(killer, kside, r_num)):
                    trades_ledger.append(trade_record)
            elif killer and victim:
                # Inspect why no trade happened within window_ticks
                limit_tick = ktick + window_ticks
                dmg_attempts = [
                    h for h in r_damage
                    if ktick < h['tick'] <= limit_tick
                    and h.get('enemy')
                    and h.get('side') == vside
                    and h.get('victim_id') == killer
                    and h.get('actor_id') not in (None, victim)
                ]
                followup_deaths = [
                    ev for ev in r_enemy_kills
                    if ktick < ev['tick'] <= limit_tick
                    and ev.get('actor_id') == killer
                    and ev.get('victim_side') == vside
                    and ev.get('victim_id') != victim
                ]
                shot_attempts = []
                vpos = kill.get('victim_position')
                kpos = kill.get('position')
                for sh in r_shots:
                    if not (ktick < sh['tick'] <= limit_tick and sh.get('side') == vside and sh.get('actor_id') not in (None, victim)):
                        continue
                    spos = sh.get('position')
                    if _valid_xyz(spos) and (
                        (_valid_xyz(vpos) and math.dist(spos, vpos) <= SHOT_PROXIMITY_DISTANCE)
                        or (_valid_xyz(kpos) and math.dist(spos, kpos) <= SHOT_PROXIMITY_DISTANCE)
                    ):
                        shot_attempts.append(sh)

                attempting_mates = sorted({
                    *(h['actor_id'] for h in dmg_attempts),
                    *(ev['victim_id'] for ev in followup_deaths if ev.get('victim_id')),
                    *(sh['actor_id'] for sh in shot_attempts),
                })

                if attempting_mates:
                    failure_type = 'trade_attempt_failed'
                    failure_zh = '补枪尝试失败（窗口内队友已交火但未换掉凶手）'
                    for m_id in attempting_mates:
                        if m_id in participating_filtered and participating_filtered[m_id] == vside:
                            ensure_player(m_id)['failed_trade_attempts_involved'] += 1
                elif nearest_dist is not None and nearest_dist <= NEARBY_TRADE_DISTANCE:
                    failure_type = 'nearby_no_trade'
                    failure_zh = f'近距未补枪（{names.get(nearest_mate, nearest_mate)} 距阵亡点 {round(nearest_dist)} 单位未出枪换人）'
                elif teammates_alive_at_death == 0:
                    failure_type = 'last_alive_death'
                    failure_zh = '回合末一人阵亡（无存活队友可补枪）'
                elif nearest_dist is not None:
                    failure_type = 'isolated_untraded'
                    failure_zh = f'脱节阵亡未补枪（最近队友距阵亡点 {round(nearest_dist)} 单位）'
                else:
                    failure_type = 'untraded_unsampled'
                    failure_zh = '未补枪（缺少阵亡同帧队友位置采样）'

                fail_record = {
                    'round': r_num,
                    'death_tick': ktick,
                    'opening': is_opening,
                    'failure_type': failure_type,
                    'failure_label_zh': failure_zh,
                    'victim_id': victim,
                    'victim_name': names.get(victim, victim),
                    'victim_side': vside,
                    'victim_team': team_by_side.get(vside),
                    'killer_id': killer,
                    'killer_name': names.get(killer, killer),
                    'nearest_teammate_id': nearest_mate,
                    'nearest_teammate_distance': round(nearest_dist, 1) if nearest_dist is not None else None,
                    'attempting_teammates': attempting_mates,
                    'damage_dealt_in_attempt': sum(h.get('hp', 0) for h in dmg_attempts),
                    'killer_followup_kills_in_window': len(followup_deaths),
                    'evidence': evidence_link(r_num, ktick, event_kind='kills', event_id=kid, note=failure_zh),
                }
                if (matches_filter(victim, vside, r_num) or matches_filter(killer, kside, r_num)
                        or any(matches_filter(m_id, vside, r_num) for m_id in attempting_mates)):
                    trade_failures_ledger.append(fail_record)

            # Opening duel entry
            if is_opening and killer and victim:
                atk_zone = _zone_label(kill, 'attacker')
                vic_zone = _zone_label(kill, 'victim')
                duel_dist = (
                    round(math.dist(kill['position'], kill['victim_position']), 1)
                    if _valid_xyz(kill.get('position')) and _valid_xyz(kill.get('victim_position'))
                    else None
                )
                opener_won = (rnd.get('winner_side') == kside)
                duel_item = {
                    'round': r_num,
                    'tick': ktick,
                    'kill_id': kid,
                    'attacker_id': killer,
                    'attacker_name': names.get(killer, killer),
                    'attacker_side': kside,
                    'attacker_team': team_by_side.get(kside),
                    'victim_id': victim,
                    'victim_name': names.get(victim, victim),
                    'victim_side': vside,
                    'victim_team': team_by_side.get(vside),
                    'weapon': kill.get('weapon'),
                    'headshot': bool(kill.get('headshot')),
                    'attacker_zone': atk_zone,
                    'victim_zone': vic_zone,
                    'zone': vic_zone or atk_zone,
                    'distance': duel_dist,
                    'traded': trade_ev is not None,
                    'round_won_by_opener': opener_won,
                    'evidence': evidence_link(r_num, ktick, event_kind='kills', event_id=kid,
                                              note=f'首杀 {names.get(killer, killer)} -> {names.get(victim, victim)}'),
                }
                if matches_filter(killer, kside, r_num) or matches_filter(victim, vside, r_num):
                    opening_duels.append(duel_item)
                    cell = pairwise_opening[killer, victim]
                    cell['duels'] += 1
                    cell['attacker_kills'] += 1
                    if kill.get('weapon'):
                        cell['weapons'][kill['weapon']] += 1
                    if duel_item['zone']:
                        cell['zones'][duel_item['zone']] += 1

            # Update per-player stats for killer, victim, assister, trader
            if killer in participating_filtered and participating_filtered[killer] == kside:
                ks = ensure_player(killer)
                ks['kills'] += 1
                ks['headshots'] += int(bool(kill.get('headshot')))
                if is_opening:
                    ks['opening_kills'] += 1
                    ks['opening_kill_round_wins'] += int(rnd.get('winner_side') == kside)
                    if kside == 'T':
                        ks['t_opening_kills'] += 1
                    elif kside == 'CT':
                        ks['ct_opening_kills'] += 1

            if victim in participating_filtered and participating_filtered[victim] == vside:
                vs = ensure_player(victim)
                vs['enemy_deaths'] += 1
                if is_opening:
                    vs['opening_deaths'] += 1
                    vs['opening_death_round_wins'] += int(rnd.get('winner_side') == vside)
                    if vside == 'T':
                        vs['t_opening_deaths'] += 1
                    elif vside == 'CT':
                        vs['ct_opening_deaths'] += 1
                if trade_ev:
                    vs['traded_deaths'] += 1
                else:
                    vs['untraded_deaths'] += 1
                if nearest_dist is not None:
                    vs['death_teammate_distances'].append(nearest_dist)

            if assister and assister != killer and aside == kside:
                if assister in participating_filtered and participating_filtered[assister] == aside:
                    ast = ensure_player(assister)
                    ast['assists'] += 1
                    ast['flash_assists'] += int(kill.get('flash_assist') is True)

            if trade_ev:
                tid = trade_ev['actor_id']
                tside = trade_ev['side']
                if tid in participating_filtered and participating_filtered[tid] == tside:
                    tst = ensure_player(tid)
                    if trade_ev['id'] not in tst['trade_kill_ids']:
                        tst['trade_kill_ids'].add(trade_ev['id'])
                        if refrag_kill_dist is not None:
                            tst['refrag_distances'].append(refrag_kill_dist)

        # Multi-kills for the round
        for actor_id, a_kills in round_kills_by_actor.items():
            a_side = roster.get(actor_id) or a_kills[0].get('side')
            if actor_id not in participating_filtered:
                continue
            k_count = min(5, len(a_kills))
            if k_count >= 1:
                ensure_player(actor_id)['multi_kills'][f'{k_count}k'] += 1
            if len(a_kills) >= 2:
                multi_kill_episodes.append({
                    'round': r_num,
                    'player_id': actor_id,
                    'player_name': names.get(actor_id, actor_id),
                    'side': a_side,
                    'team': team_by_side.get(a_side),
                    'kills': len(a_kills),
                    'label': f'{len(a_kills)}K',
                    'first_tick': a_kills[0]['tick'],
                    'last_tick': a_kills[-1]['tick'],
                    'weapons': sorted({ev['weapon'] for ev in a_kills if ev.get('weapon')}),
                    'won_round': rnd.get('winner_side') == a_side,
                    'evidence': evidence_link(r_num, a_kills[0]['tick'], event_kind='kills', event_id=a_kills[0]['id'],
                                              note=f'{names.get(actor_id, actor_id)} 单回合 {len(a_kills)} 杀'),
                })

        # Clutches for the round
        for ep in _round_clutches_from_deaths(rnd, r_all_deaths, names, team_by_side, r_frames):
            cid = ep['player_id']
            cside = ep['side']
            if matches_filter(cid, cside, r_num):
                clutches_ledger.append(ep)
                cst = ensure_player(cid)
                cst['clutches_attempted'] += 1
                cst['clutches_won'] += int(ep['won'])
                sit_key = ep['situation']
                if sit_key in cst['clutches_by_situation']:
                    cst['clutches_by_situation'][sit_key]['attempts'] += 1
                    cst['clutches_by_situation'][sit_key]['wins'] += int(ep['won'])

        # KAST per-round proof ledger
        round_assists_known = assists_available and all('assister_id' in k for k in r_enemy_kills)
        for pid, p_side in participating_filtered.items():
            pst = ensure_player(pid)
            survived_flag, survival_basis = survival_map.get(pid, (None, 'unsampled'))
            if survived_flag is not None:
                pst['survival_known_rounds'] += 1
                pst['survived_rounds'] += int(survived_flag)

            components = []
            proofs = {}
            if round_kills_by_actor.get(pid):
                first_k = round_kills_by_actor[pid][0]
                components.append('K')
                proofs['K'] = {'tick': first_k['tick'], 'kill_id': first_k['id']}
            if pid in round_assist_proof:
                a_ev = round_assist_proof[pid]
                components.append('A')
                proofs['A'] = {'tick': a_ev['tick'], 'kill_id': a_ev['id']}
            if survived_flag is True:
                components.append('S')
                proofs['S'] = {'tick': rnd.get('end_tick'), 'basis': survival_basis}
            if pid in round_traded_proof:
                d_ev, t_ev = round_traded_proof[pid]
                components.append('T')
                proofs['T'] = {
                    'death_tick': d_ev['tick'],
                    'trade_tick': t_ev['tick'],
                    'trade_kill_id': t_ev['id'],
                    'trader_id': t_ev['actor_id'],
                }

            if components:
                satisfied = True
            elif survived_flag is False and (round_assists_known or not r_enemy_kills):
                satisfied = False
            else:
                satisfied = None

            if satisfied is not None:
                pst['kast_known_rounds'] += 1
                pst['kast_rounds'] += int(satisfied)

            pst['kast_ledger'].append({
                'round': r_num,
                'side': p_side,
                'satisfied': satisfied,
                'components': components,
                'tick_proofs': proofs,
                'survival_basis': survival_basis,
            })

    # Finalize player rows including Impact & HLTV 2.0/2.1 approx rating
    players_out = []
    for pid, st in p_stats.items():
        r_cnt = st['rounds']
        if not r_cnt:
            continue
        trade_kills_cnt = len(st.pop('trade_kill_ids'))
        refrag_dists = st.pop('refrag_distances')
        death_dists = st.pop('death_teammate_distances')

        kpr = st['kills'] / r_cnt
        dpr = st['deaths'] / r_cnt
        adr = st['enemy_hp_damage'] / r_cnt
        apr = (st['assists'] / r_cnt) if (assists_available or st['kills'] == 0 and not match.get('kills')) else None
        kast_complete = st['kast_known_rounds'] == r_cnt and r_cnt > 0
        kast_pct = (100.0 * st['kast_rounds'] / st['kast_known_rounds']) if kast_complete else None

        if apr is not None:
            impact_approx = round(2.13 * kpr + 0.42 * apr - 0.41, 2)
        else:
            impact_approx = None

        if kast_pct is not None and impact_approx is not None:
            rating_approx = round(
                0.0073 * kast_pct
                + 0.3591 * kpr
                - 0.5329 * dpr
                + 0.2372 * impact_approx
                + 0.0032 * adr
                + 0.1587,
                2,
            )
            rating_missing_reason = None
        else:
            rating_approx = None
            rating_missing_reason = '缺少完整助攻或回合末存活采样，不静默代 0 计算近似 Rating'

        open_attempts = st['opening_kills'] + st['opening_deaths']
        players_out.append({
            **st,
            'assists': st['assists'] if assists_available else None,
            'flash_assists': st['flash_assists'] if assists_available else None,
            'trade_kills': trade_kills_cnt,
            'traded_death_pct': (
                round(100.0 * st['traded_deaths'] / st['enemy_deaths'], 1)
                if st['enemy_deaths'] else None
            ),
            'refrag_distance_median': round(median(refrag_dists), 1) if refrag_dists else None,
            'death_teammate_distance_median': round(median(death_dists), 1) if death_dists else None,
            'opening_attempts': open_attempts,
            'opening_success_pct': round(100.0 * st['opening_kills'] / open_attempts, 1) if open_attempts else None,
            'opening_conversion_pct': (
                round(100.0 * st['opening_kill_round_wins'] / st['opening_kills'], 1)
                if st['opening_kills'] else None
            ),
            'kpr': round(kpr, 3),
            'dpr': round(dpr, 3),
            'apr': round(apr, 3) if apr is not None else None,
            'adr': round(adr, 1),
            'hs_pct': round(100.0 * st['headshots'] / st['kills'], 1) if st['kills'] else None,
            'kast_pct': round(kast_pct, 1) if kast_pct is not None else None,
            'impact_approx': impact_approx,
            'rating_approx': rating_approx,
            'rating_label': RATING_DISCLOSURE['tag'],
            'rating_missing_reason': rating_missing_reason,
        })

    players_out.sort(key=lambda row: (-(row['rating_approx'] if row['rating_approx'] is not None else -99.0), -row['kills'], row['name']))

    matrix_rows = [
        {
            'attacker_id': atk,
            'attacker_name': names.get(atk, atk),
            'victim_id': vic,
            'victim_name': names.get(vic, vic),
            'opening_kills': cell['attacker_kills'],
            'weapons': dict(cell['weapons']),
            'zones': dict(cell['zones']),
        }
        for (atk, vic), cell in sorted(pairwise_opening.items(), key=lambda item: (-item[1]['attacker_kills'], item[0]))
    ]

    return {
        'definition_version': COACH_DEFINITION_VERSION,
        'trade_window_seconds': trade_window_seconds,
        'trade_window_ticks': window_ticks,
        'tick_rate': TICK_RATE,
        'assists_available': assists_available,
        'rating_disclosure': RATING_DISCLOSURE,
        'opening_duels': {
            'total': len(opening_duels),
            'opener_round_win_pct': (
                round(100.0 * sum(1 for d in opening_duels if d['round_won_by_opener']) / len(opening_duels), 1)
                if opening_duels else None
            ),
            'matrix': matrix_rows,
            'events': opening_duels,
        },
        'trades': {
            'total_traded_deaths': len(trades_ledger),
            'total_untraded_deaths': len(trade_failures_ledger),
            'failed_trade_attempts': sum(1 for f in trade_failures_ledger if f['failure_type'] == 'trade_attempt_failed'),
            'nearby_untraded_deaths': sum(1 for f in trade_failures_ledger if f['failure_type'] == 'nearby_no_trade'),
            'trades_ledger': trades_ledger,
            'failures_ledger': trade_failures_ledger,
        },
        'multi_kills': multi_kill_episodes,
        'clutches': clutches_ledger,
        'players': players_out,
    }
