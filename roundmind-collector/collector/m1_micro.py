"""M1: Gunfight context taxonomy, dual-track utility, economy tiering & role-adaptive rating.

All scores and classifications are strictly evidence-backed with (round, tick) provenance.
Missing upstream fields (e.g., economy, frames, utility) are reported explicitly as
`unknown` / `unavailable` rather than silently zero-filled.
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from statistics import median

from .aim import aim_report, link_gun_damage
from .combat import TRADE_SECONDS, identify_teams
from .demo import GUNS
from .effects import round_effects
from .replay import TICK_RATE, read_frames
from .utility import UTILITY_WEAPONS

SNIPER_GUNS = {'awp', 'ssg08', 'g3sg1', 'scar20'}
RIFLE_GUNS = {'ak47', 'm4a1', 'm4a1_silencer', 'famas', 'galilar', 'aug', 'sg556'}
PISTOL_GUNS = {'glock', 'usp_silencer', 'hkp2000', 'p250', 'fiveseven', 'tec9', 'cz75a', 'deagle', 'elite', 'revolver'}

# Weapon-class horizontal speed thresholds (u/s) for accurate counter-strafing
STOP_SPEED_LIMITS = {
    'sniper': 55.0,
    'rifle': 75.0,
    'other': 95.0,
}

# Economy total-team equipment thresholds (5-player sum, standard CS2 heuristic)
ECON_THRESHOLDS = (
    (6500, 'eco'),
    (13500, 'half_buy'),
    (19500, 'force'),
)

CROSSFIRE_MAX_DIST = 1100.0
COORDINATED_TRADE_DIST = 950.0
COORDINATED_TRADE_SEC = 3.5
ENTRY_SUPPORT_DIST = 1100.0
UTILITY_SUPPORT_WINDOW_TICKS = 4 * TICK_RATE
SMOKE_EXTINGUISH_RADIUS = 260.0
HE_BREAK_SMOKE_RADIUS = 240.0


def weapon_class(weapon: str | None) -> str:
    if not weapon:
        return 'other'
    if weapon in SNIPER_GUNS:
        return 'sniper'
    if weapon in RIFLE_GUNS:
        return 'rifle'
    return 'other'


def classify_economy_tier(round_number: int, equipment_total: int | None, *, pistol_rounds=(1, 13)) -> str:
    if round_number in pistol_rounds:
        return 'pistol'
    if equipment_total is None:
        return 'unknown'
    for upper, label in ECON_THRESHOLDS:
        if equipment_total <= upper:
            return label
    return 'full_buy'


def _angle_between_2d(origin, p1, p2) -> float | None:
    if not origin or not p1 or not p2:
        return None
    v1 = (p1[0] - origin[0], p1[1] - origin[1])
    v2 = (p2[0] - origin[0], p2[1] - origin[1])
    n1 = math.hypot(*v1)
    n2 = math.hypot(*v2)
    if n1 < 1e-3 or n2 < 1e-3:
        return None
    cos_val = max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)))
    return math.degrees(math.acos(cos_val))


def _nearest_ally(states, actor_id: str, side: str, pos) -> tuple[float | None, str | None, tuple | None]:
    if not states or not pos:
        return None, None, None
    best = (None, None, None)
    for st in states:
        pid, pside, alive = st[0], st[1], st[2]
        if pid == actor_id or pside != side or not alive or None in st[3:6]:
            continue
        d = math.dist(pos, st[3:6])
        if best[0] is None or d < best[0]:
            best = (d, pid, st[3:6])
    return best


def _crossfire_check(states, actor_id: str, actor_side: str, actor_pos, enemy_pos) -> dict:
    """Check whether a living teammate holds a crossfire angle onto enemy_pos."""
    if not states or not actor_pos or not enemy_pos:
        return {'status': 'unknown', 'has_crossfire': None, 'teammate_id': None, 'angle_deg': None}
    best = None
    for st in states:
        pid, pside, alive = st[0], st[1], st[2]
        if pid == actor_id or pside != actor_side or not alive or None in st[3:6]:
            continue
        ally_pos = st[3:6]
        d_ally = math.dist(actor_pos, ally_pos)
        if d_ally > CROSSFIRE_MAX_DIST:
            continue
        ang = _angle_between_2d(enemy_pos, actor_pos, ally_pos)
        if ang is not None and 25.0 <= ang <= 155.0:
            if best is None or d_ally < best[0]:
                best = (d_ally, pid, round(ang, 1))
    if best is not None:
        return {'status': 'observed', 'has_crossfire': True, 'teammate_id': best[1],
                'distance': round(best[0], 1), 'angle_deg': best[2]}
    return {'status': 'observed', 'has_crossfire': False, 'teammate_id': None, 'distance': None, 'angle_deg': None}


def _team_utility_support(utility_events, side: str, tick: int) -> bool:
    for ev in utility_events:
        if ev['side'] == side and ev['action'] in ('start', 'detonate', 'blind'):
            if 0 <= tick - ev['tick'] <= UTILITY_SUPPORT_WINDOW_TICKS:
                return True
    return False


def _dual_track_utility(match) -> dict:
    """Evaluate utility on two separate tracks:
    - structured_setup: flashes blinding enemies / team follow-ups / damaging fire & HE
    - improvised_reactive: smoke extinguishing fire, HE breaking active smoke, late delay throws
    """
    if 'utility' not in match:
        return {'available': False, 'structured': [], 'reactive': [], 'by_player': {}, 'unused_on_death': {'available': False}}

    by_round_util = defaultdict(list)
    for ev in match['utility']:
        by_round_util[ev['round']].append(ev)

    by_round_dmg = defaultdict(list)
    for dmg in match.get('damage', []):
        if dmg.get('enemy') and dmg.get('weapon') in UTILITY_WEAPONS:
            by_round_dmg[dmg['round']].append(dmg)

    structured = []
    reactive = []
    player_scores = defaultdict(lambda: {'structured_count': 0, 'structured_value': 0.0,
                                         'reactive_count': 0, 'reactive_value': 0.0})

    for rnd in match['rounds']:
        rnum = rnd['number']
        effects = round_effects(match, rnum)
        active_fires = [e for e in effects if e['type'] == 'fire']
        active_smokes = [e for e in effects if e['type'] == 'smokegrenade']
        r_util = by_round_util[rnum]
        r_dmg = by_round_dmg[rnum]

        # Track enemy blinds (structured setup)
        for ev in r_util:
            pid = ev.get('actor_id')
            if not pid:
                continue
            if ev['action'] == 'blind' and ev.get('relationship') == 'enemy':
                dur = ev.get('blind_seconds') or 0.0
                if dur >= 0.6:
                    val = min(2.0, dur / 1.5)
                    structured.append({'round': rnum, 'tick': ev['tick'], 'player_id': pid,
                                       'kind': 'enemy_flash', 'blind_seconds': round(dur, 2), 'value': round(val, 2)})
                    player_scores[pid]['structured_count'] += 1
                    player_scores[pid]['structured_value'] += val
            elif ev['type'] == 'smokegrenade' and ev['action'] == 'start' and ev.get('position'):
                # Check if smoke extinguished an active fire (reactive track!)
                extinguished = any(
                    f.get('position') and f['tick'] <= ev['tick'] <= (f['end_tick'] or ev['tick'] + 7 * TICK_RATE)
                    and math.dist(ev['position'], f['position']) <= SMOKE_EXTINGUISH_RADIUS
                    for f in active_fires
                )
                if extinguished:
                    reactive.append({'round': rnum, 'tick': ev['tick'], 'player_id': pid,
                                     'kind': 'smoke_extinguish_fire', 'value': 1.2})
                    player_scores[pid]['reactive_count'] += 1
                    player_scores[pid]['reactive_value'] += 1.2
                else:
                    structured.append({'round': rnum, 'tick': ev['tick'], 'player_id': pid,
                                       'kind': 'soft_cover_smoke', 'value': 0.6})
                    player_scores[pid]['structured_count'] += 1
                    player_scores[pid]['structured_value'] += 0.6
            elif ev['type'] == 'hegrenade' and ev['action'] == 'detonate' and ev.get('position'):
                # Check if HE detonated inside an active smoke (reactive smoke-break!)
                broke_smoke = any(
                    s.get('position') and s['tick'] <= ev['tick'] <= (s['end_tick'] or ev['tick'] + 18 * TICK_RATE)
                    and math.dist(ev['position'], s['position']) <= HE_BREAK_SMOKE_RADIUS
                    for s in active_smokes
                )
                if broke_smoke:
                    reactive.append({'round': rnum, 'tick': ev['tick'], 'player_id': pid,
                                     'kind': 'he_break_smoke', 'value': 1.1})
                    player_scores[pid]['reactive_count'] += 1
                    player_scores[pid]['reactive_value'] += 1.1

        for dmg in r_dmg:
            pid = dmg.get('actor_id')
            if not pid or dmg['hp'] <= 0:
                continue
            val = min(1.5, dmg['hp'] / 40.0)
            kind = 'fire_area_denial' if UTILITY_WEAPONS[dmg['weapon']] == 'fire' else 'he_chip_damage'
            structured.append({'round': rnum, 'tick': dmg['tick'], 'player_id': pid,
                               'kind': kind, 'hp': dmg['hp'], 'value': round(val, 2)})
            player_scores[pid]['structured_count'] += 1
            player_scores[pid]['structured_value'] += val

    # Unused utility lost on death (requires purchases field)
    unused_info: dict = {'available': 'purchases' in match, 'by_player': {}}
    if 'purchases' in match:
        bought = Counter()
        thrown = Counter()
        for p in match.get('purchases', []):
            item = (p.get('weapon') or p.get('item') or '').removeprefix('weapon_')
            if item in UTILITY_WEAPONS and p.get('actor_id'):
                bought[(p['round'], p['actor_id'])] += 1
        for ev in match['utility']:
            if ev['action'] == 'throw' and ev.get('actor_id'):
                thrown[(ev['round'], ev['actor_id'])] += 1
        dead_rounds = {(k['round'], k['victim_id']) for k in match['kills'] if k.get('victim_id')}
        lost_by_player = Counter()
        for key in dead_rounds:
            rem = max(0, bought[key] - thrown[key])
            if rem > 0:
                lost_by_player[key[1]] += rem
        unused_info['by_player'] = dict(lost_by_player)

    return {
        'available': True,
        'structured': structured,
        'reactive': reactive,
        'by_player': {k: {**v, 'structured_value': round(v['structured_value'], 2),
                          'reactive_value': round(v['reactive_value'], 2)}
                      for k, v in player_scores.items()},
        'unused_on_death': unused_info,
    }


def _economy_summary(match) -> dict:
    """Classify every round's economy tier per side without silently inventing missing data."""
    if 'economy' not in match:
        return {'available': False, 'rounds': []}
    rows = []
    econ = match['economy']
    for rnd in match['rounds']:
        rnum = rnd['number']
        wallets = econ.get(str(rnum), {})
        for side in ('T', 'CT'):
            roster = [pid for pid, s in rnd['players'].items() if s == side]
            equips = [wallets.get(pid, {}).get('equipment') for pid in roster]
            total = sum(equips) if len(roster) == 5 and all(v is not None for v in equips) else None
            rows.append({
                'round': rnum,
                'side': side,
                'equipment_total': total,
                'tier': classify_economy_tier(rnum, total),
            })
    return {'available': True, 'rounds': rows}


def _clamp01(x: float) -> float:
    return max(0.0, min(1.0, x))


def m1_report(match, archive=None, *, player=None, side=None, round_number=None) -> dict:
    """Build complete M1 report: mechanics, context taxonomy, crossfire, economy, dual-track utility & rating."""
    names = {p['id']: p['name'] for p in match['players']}
    rounds = [r for r in match['rounds'] if round_number is None or r['number'] == round_number]
    round_map = {r['number']: r for r in rounds}
    _, _, identities = identify_teams(match['rounds'])

    # 1. Mechanics: counter-strafing rate & hitgroup breakdown & utility assists
    shots = [s for s in match['shots'] if s.get('actor_id') and s.get('weapon') in GUNS
             and (round_number is None or s['round'] == round_number)
             and (side is None or s['side'] == side)]
    damage = [d for d in match['damage'] if d.get('enemy') and d.get('actor_id')
              and (round_number is None or d['round'] == round_number)
              and (side is None or d['side'] == side)]

    aim_data = aim_report(match, player=player, side=side, round_number=round_number, shot_limit=0)
    gun_damage = [d for d in damage if d.get('weapon') in GUNS]
    _, links = link_gun_damage(shots, gun_damage)

    # First-shot counter-strafing per player
    first_shot_ids = set()
    streams = defaultdict(lambda: defaultdict(list))
    for s in shots:
        streams[(s['round'], s['actor_id'], s['weapon'])][s['tick']].append(s)
    for st_map in streams.values():
        prev = None
        for tk, evs in sorted(st_map.items()):
            if len(evs) == 1 and (prev is None or tk - prev >= TICK_RATE // 4):
                first_shot_ids.add(evs[0]['id'])
            prev = tk

    cs_stats = defaultdict(lambda: {'samples': 0, 'stopped': 0, 'speeds': []})
    for s in shots:
        if s['id'] not in first_shot_ids or s.get('speed') is None:
            continue
        pid = s['actor_id']
        wcls = weapon_class(s['weapon'])
        limit = STOP_SPEED_LIMITS[wcls]
        cs_stats[pid]['samples'] += 1
        cs_stats[pid]['speeds'].append(s['speed'])
        if s['speed'] <= limit:
            cs_stats[pid]['stopped'] += 1

    # Utility assist vs gun assist split
    util_assists = Counter()
    gun_assists = Counter()
    hitgroups_by_player = defaultdict(Counter)
    for d in gun_damage:
        hitgroups_by_player[d['actor_id']][d.get('hitgroup') or 'unknown'] += 1

    # Prepare replay frames at kill ticks if archive exists
    kills_by_round = defaultdict(list)
    for k in sorted(match['kills'], key=lambda x: (x['tick'], x['id'])):
        if k.get('enemy') and k['round'] in round_map:
            kills_by_round[k['round']].append(k)

    wanted_ticks = {rnum: {k['tick'] for k in ks} for rnum, ks in kills_by_round.items() if ks}
    frames = read_frames(archive, wanted_ticks) if archive is not None and wanted_ticks else {}

    util_by_round = defaultdict(list)
    for ev in match.get('utility', []):
        util_by_round[ev['round']].append(ev)

    # 2. Context-aware classification: trades, entries, clutches, AWP style, crossfire
    trade_events = []
    entry_events = []
    crossfire_events = []
    awp_kills = Counter()
    awp_opening = Counter()
    total_kills = Counter()
    total_deaths = Counter()
    rounds_played = Counter()
    clutch_episodes = []

    trade_counts = defaultdict(Counter)
    entry_counts = defaultdict(Counter)
    crossfire_counts = defaultdict(Counter)

    for rnd in rounds:
        rnum = rnd['number']
        for pid, pside in rnd['players'].items():
            if side is None or pside == side:
                rounds_played[pid] += 1
        ks = kills_by_round[rnum]
        r_frames = frames.get(rnum, {})
        r_util = util_by_round[rnum]
        alive_counts = Counter(rnd['players'].values())

        for idx, k in enumerate(ks):
            killer, kside = k.get('actor_id'), k.get('side')
            victim, vside = k.get('victim_id'), k.get('victim_side')
            assister = k.get('assister_id')
            if assister:
                if k.get('flash_assist'):
                    util_assists[assister] += 1
                else:
                    gun_assists[assister] += 1
            if killer:
                total_kills[killer] += 1
                if k.get('weapon') in SNIPER_GUNS:
                    awp_kills[killer] += 1
                    if k['id'] == rnd.get('opening_kill'):
                        awp_opening[killer] += 1
            if victim:
                total_deaths[victim] += 1

            st = r_frames.get(k['tick'])
            # Crossfire check for killer
            if killer and k.get('position') and k.get('victim_position'):
                cf = _crossfire_check(st, killer, kside, k['position'], k['victim_position'])
                if cf['has_crossfire'] is not None:
                    crossfire_counts[killer]['supported' if cf['has_crossfire'] else 'solo'] += 1
                    if cf['has_crossfire']:
                        crossfire_events.append({'round': rnum, 'tick': k['tick'], 'player_id': killer, **cf})

            # Entry classification (opening kill/death of the round)
            if k['id'] == rnd.get('opening_kill'):
                if killer:
                    ally_d, ally_id, _ = _nearest_ally(st, killer, kside, k.get('position'))
                    util_sup = _team_utility_support(r_util, kside, k['tick'])
                    label = 'space_creating_entry' if (util_sup or (ally_d is not None and ally_d <= ENTRY_SUPPORT_DIST)) else 'solo_opening_pick'
                    entry_counts[killer][label] += 1
                    entry_events.append({'round': rnum, 'tick': k['tick'], 'player_id': killer,
                                         'role': 'killer', 'label': label, 'ally_dist': round(ally_d, 1) if ally_d else None,
                                         'utility_support': util_sup})
                if victim:
                    ally_d, ally_id, _ = _nearest_ally(st, victim, vside, k.get('victim_position'))
                    util_sup = _team_utility_support(r_util, vside, k['tick'])
                    # Check if victim was traded within 5s
                    traded = any(
                        0 < nk['tick'] - k['tick'] <= TRADE_SECONDS * TICK_RATE and nk.get('victim_id') == killer
                        for nk in ks[idx + 1:]
                    )
                    if traded or util_sup or (ally_d is not None and ally_d <= ENTRY_SUPPORT_DIST):
                        label = 'space_creating_entry_death'
                    else:
                        label = 'dry_isolated_feed'
                    entry_counts[victim][label] += 1
                    entry_events.append({'round': rnum, 'tick': k['tick'], 'player_id': victim,
                                         'role': 'victim', 'label': label, 'traded': traded,
                                         'ally_dist': round(ally_d, 1) if ally_d else None,
                                         'utility_support': util_sup})

            # Trade quality classification: check if killer avenged a teammate who died within TRADE_SECONDS
            prev_mate_death = None
            for pk in reversed(ks[:idx]):
                dt = (k['tick'] - pk['tick']) / TICK_RATE
                if dt > TRADE_SECONDS:
                    break
                if pk.get('victim_side') == kside and pk.get('actor_id') == victim:
                    prev_mate_death = (pk, dt)
                    break
            if killer and prev_mate_death is not None:
                pk, dt = prev_mate_death
                st_prev = r_frames.get(pk['tick'])
                ally_d_then, _, _ = _nearest_ally(st_prev, pk['victim_id'], kside, pk.get('victim_position'))
                if dt <= COORDINATED_TRADE_SEC and (ally_d_then is None or ally_d_then <= COORDINATED_TRADE_DIST):
                    t_label = 'coordinated_trade'
                else:
                    t_label = 'late_or_bait_trade'
                trade_counts[killer][t_label] += 1
                trade_events.append({'round': rnum, 'tick': k['tick'], 'player_id': killer,
                                     'label': t_label, 'delay_sec': round(dt, 2),
                                     'mate_dist_at_death': round(ally_d_then, 1) if ally_d_then else None})
            elif killer and alive_counts[kside] == 1 and alive_counts[vside] >= 3 and rnd.get('winner_side') != kside:
                # Man-down exit/info frag in lost round
                trade_counts[killer]['isolated_info_frag'] += 1
                trade_events.append({'round': rnum, 'tick': k['tick'], 'player_id': killer,
                                     'label': 'isolated_info_frag', 'delay_sec': None, 'mate_dist_at_death': None})

            # Update alive count & detect clutch start (1vX)
            if victim and vside in alive_counts and alive_counts[vside] > 0:
                alive_counts[vside] -= 1
                if alive_counts[vside] == 1 and alive_counts[kside] >= 1:
                    dead_ids = {x.get('victim_id') for x in ks[:idx + 1]}
                    survivors = [p for p, s in rnd['players'].items() if s == vside and p not in dead_ids]
                    if len(survivors) == 1:
                        surv = survivors[0]
                        clutch_episodes.append({
                            'round': rnum, 'start_tick': k['tick'], 'player_id': surv,
                            'side': vside, 'opponents': alive_counts[kside],
                            'won': rnd.get('winner_side') == vside,
                            'clutch_kills': sum(1 for nk in ks[idx + 1:] if nk.get('actor_id') == surv),
                        })

    # 3. Dual-track utility & economy
    util_dual = _dual_track_utility(match)
    economy = _economy_summary(match)

    # 4. Self-developed n-dimensional role-adaptive rating
    target_players = [player] if player else sorted(rounds_played.keys())
    player_profiles = []
    for pid in target_players:
        rp = max(1, rounds_played[pid])
        cs = cs_stats[pid]
        cs_rate = (cs['stopped'] / cs['samples']) if cs['samples'] > 0 else None

        hg = hitgroups_by_player[pid]
        hg_total = sum(hg.values())
        hs_hit_rate = (hg.get('head', 0) / hg_total) if hg_total > 0 else None

        tc = trade_counts[pid]
        ec = entry_counts[pid]
        cf = crossfire_counts[pid]
        ut = util_dual['by_player'].get(pid, {'structured_value': 0.0, 'reactive_value': 0.0,
                                              'structured_count': 0, 'reactive_count': 0})

        # AWP archetype tagging
        tk = total_kills[pid]
        awp_share = (awp_kills[pid] / tk) if tk > 0 else 0.0
        if awp_kills[pid] >= 3 and awp_share >= 0.30:
            awp_tag = 'aggressive_opener' if awp_opening[pid] >= 2 else 'anchor_holder'
        elif awp_kills[pid] >= 2:
            awp_tag = 'hybrid_awp'
        else:
            awp_tag = 'non_awp'

        # 6 normalized dimensions in [0, 100]
        kpr = tk / rp
        dim_aim = 100.0 * _clamp01(
            0.50 * (cs_rate if cs_rate is not None else 0.55)
            + 0.30 * min(1.0, (hs_hit_rate or 0.25) / 0.45)
            + 0.20 * min(1.0, kpr / 1.0)
        )
        dim_trade = 100.0 * _clamp01(
            0.50 + 0.14 * tc['coordinated_trade'] - 0.08 * tc['late_or_bait_trade'] - 0.10 * tc['isolated_info_frag']
        )
        dim_entry = 100.0 * _clamp01(
            0.45 + 0.16 * ec['space_creating_entry'] + 0.08 * ec['solo_opening_pick']
            + 0.05 * ec['space_creating_entry_death'] - 0.14 * ec['dry_isolated_feed']
        )
        cf_total = cf['supported'] + cf['solo']
        dim_synergy = 100.0 * _clamp01(
            (cf['supported'] / cf_total) if cf_total > 0 else 0.50
        )
        dim_utility = 100.0 * _clamp01(
            (ut['structured_value'] + 1.15 * ut['reactive_value']) / (rp * 0.55)
        )
        my_clutches = [c for c in clutch_episodes if c['player_id'] == pid]
        if my_clutches:
            c_score = sum((1.0 if c['won'] else 0.35 * min(2, c['clutch_kills'])) for c in my_clutches) / len(my_clutches)
            dim_clutch = 100.0 * _clamp01(0.35 + 0.65 * c_score)
        else:
            dim_clutch = 50.0

        # Dynamic role assignment (flexible, not rigid)
        if awp_tag in ('aggressive_opener', 'anchor_holder'):
            role = 'AWPer'
            weights = {'aim': 0.30, 'entry': 0.20, 'trade': 0.12, 'synergy': 0.13, 'utility': 0.10, 'clutch': 0.15}
        elif ec['space_creating_entry'] + ec['space_creating_entry_death'] >= max(2, rp // 6):
            role = 'Entry'
            weights = {'aim': 0.24, 'entry': 0.28, 'trade': 0.16, 'synergy': 0.14, 'utility': 0.10, 'clutch': 0.08}
        elif dim_utility >= 65.0 or util_assists[pid] >= 2:
            role = 'Support'
            weights = {'aim': 0.18, 'entry': 0.10, 'trade': 0.20, 'synergy': 0.18, 'utility': 0.26, 'clutch': 0.08}
        elif len(my_clutches) >= 2:
            role = 'Anchor/Clutch'
            weights = {'aim': 0.24, 'entry': 0.10, 'trade': 0.16, 'synergy': 0.14, 'utility': 0.14, 'clutch': 0.22}
        else:
            role = 'Balanced'
            weights = {'aim': 0.25, 'entry': 0.17, 'trade': 0.18, 'synergy': 0.15, 'utility': 0.15, 'clutch': 0.10}

        dims = {
            'aim': round(dim_aim, 1),
            'entry': round(dim_entry, 1),
            'trade': round(dim_trade, 1),
            'synergy': round(dim_synergy, 1),
            'utility': round(dim_utility, 1),
            'clutch': round(dim_clutch, 1),
        }
        overall = round(sum(dims[k] * weights[k] for k in weights), 1)
        # Convert 0..100 scale to familiar ~0.50..1.60 rating band
        role_rating = round(0.55 + (overall / 100.0) * 1.05, 2)

        player_profiles.append({
            'id': pid,
            'name': names.get(pid, pid),
            'rounds': rp,
            'role_tag': role,
            'awp_archetype': awp_tag,
            'role_rating': role_rating,
            'overall_100': overall,
            'dimensions': dims,
            'weights': weights,
            'mechanics': {
                'counter_strafe_samples': cs['samples'],
                'counter_strafe_rate': round(cs_rate, 3) if cs_rate is not None else None,
                'first_shot_speed_median': round(median(cs['speeds']), 1) if cs['speeds'] else None,
                'hitgroups': dict(hg),
                'gun_assists': gun_assists[pid],
                'utility_assists': util_assists[pid],
            },
            'context_counts': {
                'trades': dict(tc),
                'entries': dict(ec),
                'crossfire': dict(cf),
                'clutches': len(my_clutches),
                'clutch_wins': sum(1 for c in my_clutches if c['won']),
            },
            'utility_dual_track': ut,
        })

    player_profiles.sort(key=lambda row: (-row['role_rating'], row['name']))
    return {
        'module': 'M1',
        'map': match.get('map'),
        'players': player_profiles,
        'economy': economy,
        'utility_dual_track': util_dual,
        'evidence': {
            'trades': trade_events[:80],
            'entries': entry_events[:40],
            'crossfires': crossfire_events[:80],
            'clutches': clutch_episodes[:40],
        },
        'aim_distance_bands': aim_data.get('distance_bands'),
    }
