"""CS2 economy analytics: buy types, loss-bonus ladder, saves, resets, and matchups."""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from ..replay import read_frames
from .common import (
    COACH_DEFINITION_VERSION,
    DEGRADED_ECONOMY_NOTE,
    ITEM_PRICES,
    RIFLE_OR_AWP_ITEMS,
    TEAM_SIDES,
    evidence_link,
    observed_incendiary_price,
    player_names,
    team_context,
    value_inventory,
)

BUY_LABELS_ZH = {
    'pistol': '手枪局',
    'full_eco': '纯 Eco',
    'semi_eco': '半 Eco（配枪/少量道具）',
    'half_buy': '半起控钱局',
    'force_buy': '强起局',
    'full_buy': '长枪全起局',
    'unknown': '未采样',
}

# Valve CS2 standard loss counter c in 0..4 (mp_starting_losses = 1 -> c = 1 on pistol reset).
# Loss payout on losing a round with counter c_before is 1400 + 500 * c_before.
LOSS_BONUS_TABLE = (1400, 1900, 2400, 2900, 3400)
FULL_BUY_THRESHOLD = {'T': 20000.0, 'CT': 22500.0}
RIFLE_COUNT_THRESHOLD = {'T': 18500.0, 'CT': 21000.0}


def _is_pistol_or_reset(rnd: dict, prev_rnd: dict | None, identities: dict,
                        side_wallets: dict[str, dict[str, dict]]) -> tuple[bool, bool]:
    """Return (is_pistol_round, is_overtime_reset)."""
    game_round = rnd.get('game_round')
    swapped = False
    if prev_rnd is not None:
        cur_map = identities.get(rnd['number'])
        prev_map = identities.get(prev_rnd['number'])
        if cur_map and prev_map and cur_map.get('T') != prev_map.get('T'):
            swapped = True

    all_wallets = [w for roster in side_wallets.values() for w in roster.values() if w]
    start_vals = [w.get('start_balance') for w in all_wallets if w.get('start_balance') is not None]
    equip_vals = [w.get('equipment') for w in all_wallets if w.get('equipment') is not None]
    bal_vals = [w.get('balance') for w in all_wallets if w.get('balance') is not None]

    # Overtime reset detection (MR12 OT starts at game_round 25, every 6 rounds, or start cash >= $8000 on swap)
    if (isinstance(game_round, int) and game_round >= 25 and (game_round - 25) % 3 == 0):
        return False, (game_round - 25) % 6 == 0
    if swapped and start_vals and min(start_vals) >= 8000:
        return False, True

    if game_round == 1:
        return True, False
    if start_vals and len(start_vals) >= 8 and all(v == 800 for v in start_vals):
        return True, False
    if swapped and game_round in (13, 16):
        return True, False
    # Legacy v4 fallback without start_balance: pistol round has all players balance+equip <= 1050
    if (prev_rnd is None or swapped) and len(equip_vals) >= 8 and len(bal_vals) == len(equip_vals):
        if all(b <= 800 and eq <= 1050 for b, eq in zip(bal_vals, equip_vals)):
            return True, False
    return False, False


def classify_buy(side: str, equipment: float | None, freeze_balance: float | None,
                 wallets: dict[str, dict], *, is_pistol: bool) -> str:
    if is_pistol:
        return 'pistol'
    if equipment is None:
        return 'unknown'
    full_thresh = FULL_BUY_THRESHOLD[side]
    if equipment >= full_thresh:
        return 'full_buy'
    # Also recognize full buy when >= 4 players carry rifles/AWPs + armor (e.g. 4x AK + Kevlar on T = ~18,800)
    rifle_carriers = 0
    armored = 0
    for w in wallets.values():
        inv = w.get('freeze_inventory')
        if isinstance(inv, list) and any(item in RIFLE_OR_AWP_ITEMS for item in inv):
            rifle_carriers += 1
        if (w.get('armor') or 0) > 0:
            armored += 1
    if rifle_carriers >= 4 and armored >= 4 and equipment >= RIFLE_COUNT_THRESHOLD[side]:
        return 'full_buy'

    if equipment < 5000:
        return 'full_eco'
    if equipment < 10000:
        if freeze_balance is not None and freeze_balance < 5000:
            return 'force_buy'
        return 'semi_eco'
    # 10,000 <= equipment < full_buy threshold
    if freeze_balance is not None:
        return 'force_buy' if freeze_balance < 7500 else 'half_buy'
    return 'half_buy' if equipment < 16000 else 'force_buy'


def _is_eco_tier(buy_type: str) -> bool:
    return buy_type in ('full_eco', 'semi_eco')


def _is_low_buy(buy_type: str) -> bool:
    return buy_type in ('full_eco', 'semi_eco', 'half_buy', 'force_buy')


def economy_report(match: dict, archive: Path | None = None, *,
                   team: str | None = None, side: str | None = None) -> dict:
    rounds = match.get('rounds', ())
    names = player_names(match)
    _, lineups, identities = team_context(match)
    raw_economy = match.get('economy')

    if not isinstance(raw_economy, dict) or not raw_economy:
        return {
            'definition_version': COACH_DEFINITION_VERSION,
            'available': False,
            'detail_level': 'missing',
            'degraded_note': DEGRADED_ECONOMY_NOTE,
            'rounds': [],
            'loss_bonus_timeline': [],
            'saves': [],
            'economy_events': [],
            'matchups': {'matrix': [], 'buckets': [], 'anti_eco_losses': []},
            'teams': [],
        }

    # Check whether full coach economy fields or basic v4 fields are present
    sample_wallets = [w for r_map in raw_economy.values() if isinstance(r_map, dict) for w in r_map.values()]
    has_extended = any('cash_spent' in w or 'freeze_inventory' in w or 'end_inventory' in w for w in sample_wallets)
    detail_level = 'full' if has_extended else 'basic_v4'
    degraded_note = (
        None if has_extended else
        f'{DEGRADED_ECONOMY_NOTE}（当前缓存仅含冻结结束余额与装备值，未采样回合初余额与回合末保枪背包明细）'
    )

    # Fallback end-of-round alive states from replay archive when end_alive wasn't in economy
    end_frames = {}
    if not has_extended and archive is not None:
        wanted = {rnd['number']: {rnd['end_tick']} for rnd in rounds if rnd.get('end_tick') is not None}
        end_frames = read_frames(archive, wanted)

    purchases_by_round = defaultdict(list)
    for pur in match.get('purchases', ()):
        purchases_by_round[pur['round']].append(pur)

    kills_by_round = defaultdict(list)
    for kill in match.get('kills', ()):
        kills_by_round[kill['round']].append(kill)

    c4_by_round = defaultdict(list)
    for ev in match.get('c4', ()):
        c4_by_round[ev['round']].append(ev)

    inc_price = observed_incendiary_price(match)

    # Track loss counter per persistent team ('A', 'B') or fallback to side ('T', 'CT')
    use_team_keys = bool(lineups) and len(identities) == len(rounds)
    loss_counter = {k: 1 for k in (('A', 'B') if use_team_keys else TEAM_SIDES)}

    per_round_entries = []
    loss_timeline = []
    saves = []

    prev_rnd = None
    for rnd in rounds:
        number = rnd['number']
        team_by_side = identities.get(number, {})
        wallets_round = raw_economy.get(str(number), {})
        side_wallets = {
            faction: {pid: wallets_round.get(pid, {}) for pid, p_side in rnd.get('players', {}).items() if p_side == faction}
            for faction in TEAM_SIDES
        }

        is_pistol, is_ot_reset = _is_pistol_or_reset(rnd, prev_rnd, identities, side_wallets)
        if is_pistol:
            for k in loss_counter:
                loss_counter[k] = 1
        elif is_ot_reset:
            for k in loss_counter:
                loss_counter[k] = 1

        planted = any(ev.get('action') == 'bomb_planted' for ev in c4_by_round[number])
        end_reason = rnd.get('end_reason')
        end_msg = rnd.get('end_message') or ''
        time_expired = (end_reason == 12) or ('Target_Saved' in end_msg)

        deaths_in_round = {k['victim_id'] for k in kills_by_round[number] if k.get('victim_id')}
        replay_end = {
            state[0]: state for state in end_frames.get(number, {}).get(rnd.get('end_tick'), ())
        }

        round_sides = {}
        for faction in TEAM_SIDES:
            t_key = team_by_side.get(faction)
            tracker_key = t_key if use_team_keys and t_key else faction
            c_before = loss_counter.get(tracker_key, 1)
            won = rnd.get('winner_side') == faction

            roster = side_wallets[faction]
            complete_5 = len(roster) == 5
            equips = [w.get('equipment') for w in roster.values()]
            balances = [w.get('balance') for w in roster.values()]
            starts = [w.get('start_balance') for w in roster.values()]
            spends = [w.get('cash_spent') for w in roster.values()]

            equipment_sum = sum(equips) if complete_5 and all(v is not None for v in equips) else None
            freeze_bal_sum = sum(balances) if complete_5 and all(v is not None for v in balances) else None
            start_bal_sum = sum(starts) if complete_5 and all(v is not None for v in starts) else None

            if complete_5 and all(v is not None for v in spends):
                spend_sum = sum(spends)
                spend_source = 'demo_record'
            elif purchases_by_round[number]:
                side_purs = [
                    p for p in purchases_by_round[number]
                    if (p.get('side') == faction or p.get('actor_id') in roster)
                    and not p.get('was_sold') and p.get('cost') is not None
                ]
                spend_sum = sum(p['cost'] for p in side_purs)
                spend_source = 'item_purchase_events'
            else:
                spend_sum = None
                spend_source = 'missing'

            buy_type = classify_buy(faction, equipment_sum, freeze_bal_sum, roster, is_pistol=is_pistol)

            defusers = (
                sum(1 for w in roster.values() if w.get('has_defuser') is True)
                if any(w.get('has_defuser') is not None for w in roster.values()) else None
            )
            helmets = (
                sum(1 for w in roster.values() if w.get('has_helmet') is True)
                if any(w.get('has_helmet') is not None for w in roster.values()) else None
            )
            armors = (
                sum(1 for w in roster.values() if (w.get('armor') or 0) > 0)
                if any(w.get('armor') is not None for w in roster.values()) else None
            )

            # Determine survivors at round end
            survivors = []
            saved_total = 0
            saved_known = True
            saved_source = 'demo_record'
            for pid, w in roster.items():
                alive = w.get('end_alive')
                survival_basis = 'tick_snapshot'
                if alive is None and pid in replay_end:
                    alive = bool(replay_end[pid][2])
                    survival_basis = 'replay_frame'
                elif alive is None and complete_5:
                    alive = pid not in deaths_in_round
                    survival_basis = 'no_death_event'
                if alive:
                    inv = w.get('end_inventory')
                    if isinstance(inv, list):
                        val = value_inventory(
                            inv,
                            armor=w.get('end_armor'),
                            has_helmet=w.get('end_has_helmet'),
                            has_defuser=w.get('end_has_defuser'),
                            incendiary_cost=inc_price,
                        )
                        p_saved = val['total']
                        primaries = val['primary_weapons']
                        grenades = [g['item'] for g in val['grenades']]
                    elif pid in replay_end and replay_end[pid][9]:
                        saved_source = 'replay_active_weapon_approx'
                        held = replay_end[pid][9]
                        p_saved = ITEM_PRICES.get(held, 0) + (650 if (w.get('equipment') or 0) >= 1000 else 0)
                        primaries = [held] if ITEM_PRICES.get(held, 0) >= 1050 else []
                        grenades = []
                    elif w.get('equipment') is not None:
                        saved_source = 'freeze_equipment_upper_bound'
                        p_saved = int(w['equipment'])
                        primaries = []
                        grenades = []
                    else:
                        saved_known = False
                        saved_source = 'missing'
                        p_saved = None
                        primaries = []
                        grenades = []
                    if p_saved is not None:
                        saved_total += p_saved
                    survivors.append({
                        'player_id': pid,
                        'name': names.get(pid, pid),
                        'saved_equipment_value': p_saved,
                        'primary_weapons': primaries,
                        'grenades': grenades,
                        'survival_basis': survival_basis,
                        'zero_income_time_save': bool(not won and faction == 'T' and time_expired),
                    })

            if_lose_bonus = LOSS_BONUS_TABLE[c_before]
            c_after = max(0, c_before - 1) if won else min(4, c_before + 1)
            loss_counter[tracker_key] = c_after
            actual_loss_bonus = None if won else if_lose_bonus
            plant_loss_bonus = 800 if (not won and faction == 'T' and planted) else 0

            side_entry = {
                'round': number,
                'game_round': rnd.get('game_round'),
                'live_tick': rnd.get('live_tick'),
                'end_tick': rnd.get('end_tick'),
                'side': faction,
                'team': t_key,
                'won': won,
                'is_pistol': is_pistol,
                'is_overtime_reset': is_ot_reset,
                'buy_type': buy_type,
                'buy_label_zh': BUY_LABELS_ZH[buy_type],
                'start_balance': start_bal_sum,
                'freeze_balance': freeze_bal_sum,
                'spend': spend_sum,
                'spend_source': spend_source,
                'equipment_value': equipment_sum,
                'armors': armors,
                'helmets': helmets,
                'defusers': defusers if faction == 'CT' else None,
                'loss_counter_before': c_before,
                'loss_counter_after': c_after,
                'loss_bonus_if_lost': if_lose_bonus,
                'loss_bonus_received': actual_loss_bonus,
                't_plant_bonus_on_loss': plant_loss_bonus if faction == 'T' and not won else 0,
                'survivor_count': len(survivors),
                'survivors': survivors,
                'saved_equipment_value': saved_total if saved_known else None,
                'saved_value_source': saved_source if survivors else 'none_alive',
                'evidence': evidence_link(number, rnd['live_tick'], note=f'{faction} 冻结结束经济快照'),
            }
            round_sides[faction] = side_entry

            loss_timeline.append({
                'round': number,
                'side': faction,
                'team': t_key,
                'won': won,
                'pistol_or_ot_reset': is_pistol or is_ot_reset,
                'loss_step_before': c_before + 1,
                'if_lose_bonus': if_lose_bonus,
                'loss_bonus_paid': actual_loss_bonus,
                'next_if_lose_bonus': LOSS_BONUS_TABLE[c_after],
            })

            if not won and survivors:
                saves.append({
                    'round': number,
                    'end_tick': rnd.get('end_tick'),
                    'side': faction,
                    'team': t_key,
                    'buy_type': buy_type,
                    'survivor_count': len(survivors),
                    'saved_equipment_value': saved_total if saved_known else None,
                    'saved_value_source': saved_source,
                    't_time_save_zero_income': bool(faction == 'T' and time_expired),
                    'survivors': survivors,
                    'evidence': evidence_link(number, rnd['end_tick'], note=f'{faction} 败局存活保枪'),
                })

        # Pair opponent buy type on the round
        for faction in TEAM_SIDES:
            opp = 'CT' if faction == 'T' else 'T'
            round_sides[faction]['opponent_buy_type'] = round_sides[opp]['buy_type']
            round_sides[faction]['opponent_equipment_value'] = round_sides[opp]['equipment_value']
            eq_own = round_sides[faction]['equipment_value']
            eq_opp = round_sides[opp]['equipment_value']
            round_sides[faction]['equipment_delta'] = (
                eq_own - eq_opp if eq_own is not None and eq_opp is not None else None
            )

        per_round_entries.append({'round': number, 'T': round_sides['T'], 'CT': round_sides['CT']})
        prev_rnd = rnd

    # Detect Economy Resets, Economy Breaks, and Anti-Eco Losses across consecutive rounds
    economy_events = []
    anti_eco_losses = []
    for idx, pair in enumerate(per_round_entries):
        number = pair['round']
        next_pair = per_round_entries[idx + 1] if idx + 1 < len(per_round_entries) else None
        for faction in TEAM_SIDES:
            cur = pair[faction]
            opp = pair['CT' if faction == 'T' else 'T']

            # Check next round for the same team (if not a pistol/OT reset)
            next_cur = None
            if next_pair is not None:
                for cand_side in TEAM_SIDES:
                    cand = next_pair[cand_side]
                    if cand['is_pistol'] or cand['is_overtime_reset']:
                        continue
                    if (use_team_keys and cur['team'] and cand['team'] == cur['team']) or (
                        not use_team_keys and cand_side == faction
                    ):
                        next_cur = cand
                        break

            # 1) Anti-Eco conversion loss: Full Buy loses to Full Eco / Semi Eco
            if not cur['won'] and cur['buy_type'] == 'full_buy' and _is_eco_tier(opp['buy_type']):
                item = {
                    'kind': 'anti_eco_loss',
                    'label_zh': '长枪局被 Eco 翻盘',
                    'round': number,
                    'side': faction,
                    'team': cur['team'],
                    'own_buy': cur['buy_type'],
                    'opponent_buy': opp['buy_type'],
                    'own_equipment': cur['equipment_value'],
                    'opponent_equipment': opp['equipment_value'],
                    'evidence': evidence_link(number, cur['end_tick'], note='Anti-Eco 失利'),
                }
                anti_eco_losses.append(item)
                economy_events.append(item)

            # 2) Economy Reset: entered at minimum loss bonus ($1400, c_before == 0), lost, and forced off full_buy next round (or bank < $7500)
            forced_down_next = next_cur is not None and _is_low_buy(next_cur['buy_type'])
            low_bank = cur['freeze_balance'] is not None and cur['freeze_balance'] < 7500
            if not cur['won'] and not cur['is_pistol'] and cur['loss_counter_before'] == 0 and (forced_down_next or low_bank):
                economy_events.append({
                    'kind': 'economy_reset',
                    'label_zh': '经济重置（连胜中断跌回 $1400 战败奖励）',
                    'round': number,
                    'side': faction,
                    'team': cur['team'],
                    'loss_bonus_received': cur['loss_bonus_received'],
                    'freeze_balance': cur['freeze_balance'],
                    'next_round_buy': next_cur['buy_type'] if next_cur else None,
                    'evidence': evidence_link(number, cur['end_tick'], note='胜后被重置至 $1400 档'),
                })

            # 3) Economy Break: team was on full_buy, lost, and forced into non-full-buy next round
            elif not cur['won'] and cur['buy_type'] == 'full_buy' and forced_down_next:
                economy_events.append({
                    'kind': 'economy_break',
                    'label_zh': '经济崩盘（长枪局失利导致下回合断枪）',
                    'round': number,
                    'side': faction,
                    'team': cur['team'],
                    'loss_bonus_received': cur['loss_bonus_received'],
                    'next_round': next_cur['round'],
                    'next_round_buy': next_cur['buy_type'],
                    'evidence': evidence_link(number, cur['end_tick'], note=f'下回合 R{next_cur["round"]} 被迫 {BUY_LABELS_ZH[next_cur["buy_type"]]}'),
                })

    # Filter entries by optional team/side parameters for summaries & matchup tables
    def in_scope(entry: dict) -> bool:
        return ((side is None or entry['side'] == side)
                and (team is None or entry['team'] == team))

    scoped_entries = [
        pair[faction]
        for pair in per_round_entries
        for faction in TEAM_SIDES
        if in_scope(pair[faction])
    ]

    # Exact (own_buy, opponent_buy) matchup matrix + high-level coaching buckets
    matrix_map = defaultdict(lambda: {'rounds': 0, 'wins': 0, 'round_numbers': []})
    bucket_map = defaultdict(lambda: {'rounds': 0, 'wins': 0, 'round_numbers': []})

    def bucket_name(own_b: str, opp_b: str) -> str:
        if own_b == 'pistol' or opp_b == 'pistol':
            return 'pistol_vs_pistol'
        if own_b == 'full_buy' and opp_b == 'full_buy':
            return 'full_buy_vs_full_buy'
        if own_b == 'full_buy' and _is_eco_tier(opp_b):
            return 'full_buy_vs_eco'
        if own_b == 'full_buy' and opp_b in ('half_buy', 'force_buy'):
            return 'full_buy_vs_force_or_half'
        if _is_eco_tier(own_b) and opp_b == 'full_buy':
            return 'eco_vs_full_buy'
        if own_b in ('half_buy', 'force_buy') and opp_b == 'full_buy':
            return 'force_or_half_vs_full_buy'
        return 'mixed_or_mirror_low_buy'

    bucket_labels_zh = {
        'pistol_vs_pistol': '手枪局对抗',
        'full_buy_vs_full_buy': '长枪全起均势局',
        'full_buy_vs_eco': 'Anti-Eco（己方全起 vs 敌方纯/半 Eco）',
        'full_buy_vs_force_or_half': '己方全起 vs 敌方强起/半起',
        'eco_vs_full_buy': '己方纯/半 Eco vs 敌方全起（翻盘率）',
        'force_or_half_vs_full_buy': '己方强起/半起 vs 敌方全起（强起翻盘率）',
        'mixed_or_mirror_low_buy': '双方均非全起混战局',
    }

    for entry in scoped_entries:
        own_b, opp_b = entry['buy_type'], entry['opponent_buy_type']
        if 'unknown' in (own_b, opp_b):
            continue
        cell = matrix_map[own_b, opp_b]
        cell['rounds'] += 1
        cell['wins'] += int(entry['won'])
        cell['round_numbers'].append(entry['round'])

        b_key = bucket_name(own_b, opp_b)
        b_cell = bucket_map[b_key]
        b_cell['rounds'] += 1
        b_cell['wins'] += int(entry['won'])
        b_cell['round_numbers'].append(entry['round'])

    matrix_rows = [
        {
            'own_buy': own_b,
            'own_buy_zh': BUY_LABELS_ZH[own_b],
            'opponent_buy': opp_b,
            'opponent_buy_zh': BUY_LABELS_ZH[opp_b],
            'rounds': stats['rounds'],
            'wins': stats['wins'],
            'win_rate_pct': round(100.0 * stats['wins'] / stats['rounds'], 1),
            'round_numbers': stats['round_numbers'],
        }
        for (own_b, opp_b), stats in sorted(matrix_map.items())
    ]

    bucket_rows = [
        {
            'bucket': b_key,
            'label_zh': bucket_labels_zh[b_key],
            'rounds': stats['rounds'],
            'wins': stats['wins'],
            'win_rate_pct': round(100.0 * stats['wins'] / stats['rounds'], 1),
            'round_numbers': stats['round_numbers'],
        }
        for b_key, stats in sorted(bucket_map.items())
    ]

    # Per-team aggregate summary
    team_keys = sorted(lineups) if use_team_keys else list(TEAM_SIDES)
    team_summaries = []
    for t_id in team_keys:
        if use_team_keys and team is not None and t_id != team:
            continue
        t_entries = [
            e for e in scoped_entries
            if (e['team'] == t_id if use_team_keys else e['side'] == t_id)
        ]
        if not t_entries:
            continue
        equips = [e['equipment_value'] for e in t_entries if e['equipment_value'] is not None]
        spends = [e['spend'] for e in t_entries if e['spend'] is not None]
        t_saves = [s for s in saves if (s['team'] == t_id if use_team_keys else s['side'] == t_id) and in_scope(s)]
        saved_vals = [s['saved_equipment_value'] for s in t_saves if s['saved_equipment_value'] is not None]
        buy_counts = defaultdict(int)
        for e in t_entries:
            buy_counts[e['buy_type']] += 1
        team_summaries.append({
            'id': t_id,
            'label': f'队伍 {t_id}' if use_team_keys else f'阵营 {t_id}',
            'rounds': len(t_entries),
            'wins': sum(1 for e in t_entries if e['won']),
            'avg_equipment_value': round(sum(equips) / len(equips), 1) if equips else None,
            'total_spend': round(sum(spends), 1) if spends else None,
            'buy_type_counts': dict(buy_counts),
            'save_rounds': len(t_saves),
            'total_saved_equipment_value': sum(saved_vals) if len(saved_vals) == len(t_saves) else None,
            'anti_eco_losses': sum(
                1 for item in anti_eco_losses
                if (item['team'] == t_id if use_team_keys else item['side'] == t_id)
            ),
        })

    filtered_rounds = []
    for pair in per_round_entries:
        row = {'round': pair['round']}
        for faction in TEAM_SIDES:
            if in_scope(pair[faction]):
                row[faction] = pair[faction]
        if len(row) > 1:
            filtered_rounds.append(row)

    return {
        'definition_version': COACH_DEFINITION_VERSION,
        'available': True,
        'detail_level': detail_level,
        'degraded_note': degraded_note,
        'loss_bonus_ladder': list(LOSS_BONUS_TABLE),
        'rounds': filtered_rounds,
        'loss_bonus_timeline': [row for row in loss_timeline if in_scope(row)],
        'saves': [row for row in saves if in_scope(row)],
        'economy_events': [row for row in economy_events if in_scope(row)],
        'matchups': {
            'matrix': matrix_rows,
            'buckets': bucket_rows,
            'anti_eco_losses': [row for row in anti_eco_losses if in_scope(row)],
        },
        'teams': team_summaries,
    }
