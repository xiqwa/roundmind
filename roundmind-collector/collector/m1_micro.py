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
from .combat import TRADE_SECONDS
from .demo import GUNS
from .economy import classify_tier as _economy_tier_from_average
from .effects import round_effects
from .replay import TICK_RATE, read_frames
from .utility import UTILITY_WEAPONS

SNIPER_GUNS = {'awp', 'ssg08', 'g3sg1', 'scar20'}
RIFLE_GUNS = {'ak47', 'm4a1', 'm4a1_silencer', 'famas', 'galilar', 'aug', 'sg556'}
PISTOL_GUNS = {'glock', 'usp_silencer', 'hkp2000', 'p250', 'fiveseven', 'tec9', 'cz75a', 'deagle', 'elite', 'revolver'}
SMG_GUNS = {'mp9', 'mac10', 'mp7', 'mp5sd', 'ump45', 'p90', 'bizon', 'mp5'}
SHOTGUN_GUNS = {'nova', 'xm1014', 'mag7', 'sawedoff'}
MACHINE_GUNS = {'m249', 'negev'}

# Weapon-class horizontal speed thresholds (u/s) for accurate counter-strafing
STOP_SPEED_LIMITS = {
    'sniper': 55.0,
    'rifle': 75.0,
    'other': 95.0,
}

CROSSFIRE_MAX_DIST = 1100.0
CROSSFIRE_MAX_FACING_DEG = 60.0
COORDINATED_TRADE_DIST = 950.0
COORDINATED_TRADE_SEC = 3.5
ENTRY_SUPPORT_DIST = 1100.0
UTILITY_SUPPORT_WINDOW_TICKS = 4 * TICK_RATE
SMOKE_EXTINGUISH_RADIUS = 260.0
HE_BREAK_SMOKE_RADIUS = 240.0

# Purchases in the parsed match use display names ("Smoke Grenade"), while utility
# events use internal keys ("smokegrenade"). Normalize only for the unused-on-death check.
_PURCHASE_ITEM_ALIASES = {
    'smokegrenade': 'smokegrenade',
    'flashbang': 'flashbang',
    'highexplosivegrenade': 'hegrenade',
    'hegrenade': 'hegrenade',
    'molotov': 'molotov',
    'incendiarygrenade': 'incgrenade',
    'incgrenade': 'incgrenade',
    'decoygrenade': 'decoy',
    'decoy': 'decoy',
}


def normalize_utility_item(value) -> str | None:
    """Map purchase display names / v3 internal keys to a UTILITY_WEAPONS key."""
    if not value:
        return None
    key = ''.join(ch for ch in str(value).lower() if ch.isalpha())
    return _PURCHASE_ITEM_ALIASES.get(key)


def weapon_class(weapon: str | None) -> str:
    """Coarse weapon class; `unknown` for an absent/unknown weapon (never 'other')."""
    if not weapon:
        return 'unknown'
    if weapon in SNIPER_GUNS:
        return 'sniper'
    if weapon in RIFLE_GUNS:
        return 'rifle'
    if weapon in PISTOL_GUNS:
        return 'pistol'
    if weapon in SMG_GUNS:
        return 'smg'
    if weapon in SHOTGUN_GUNS:
        return 'shotgun'
    if weapon in MACHINE_GUNS:
        return 'mg'
    return 'other'


def classify_economy_tier(round_number: int, equipment_total: int | None) -> str:
    """One economy taxonomy (aligned with `economy.round_economy`).

    `equipment_total` is the 5-player team total; the canonical thresholds in
    `economy.py` are per-player averages (2000 / 4000).  `full` maps to
    `full_buy` for the analysis API.  No parallel M1-only threshold table.
    """
    average = None if equipment_total is None else equipment_total / 5.0
    return _economy_tier_from_average(round_number, average)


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
    """Nearest living same-side teammate.

    `states is None` means the replay frame was not sampled and the caller must
    classify the event as unknown rather than as "no teammate".
    """
    if states is None or not pos:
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


def _facing_error_deg(state, target_pos) -> float | None:
    """Horizontal difference between a sampled player's yaw and the direction to target_pos."""
    if state is None or len(state) < 7 or state[6] is None or not target_pos:
        return None
    dx = target_pos[0] - state[3]
    dy = target_pos[1] - state[4]
    if math.hypot(dx, dy) < 1e-3:
        return 0.0
    heading = math.degrees(math.atan2(dy, dx))
    return abs(((heading - state[6] + 180.0) % 360.0) - 180.0)


def _crossfire_check(states, actor_id: str, actor_side: str, actor_pos, enemy_pos) -> dict:
    """Check whether a living teammate holds a crossfire angle *and* faces the enemy.

    The old version called any same-side teammate within 1100u with an angle in
    25–155° a crossfire, even if they were looking elsewhere.  A crossfire threat
    needs the teammate's yaw pointing at the enemy within 60°.  This is still a
    geometric heuristic (no wall/line-of-sight check), not proof of coordinated fire.
    """
    if states is None or not actor_pos or not enemy_pos:
        return {'status': 'unknown', 'has_crossfire': None, 'teammate_id': None,
                'angle_deg': None, 'facing_deg': None}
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
        facing = _facing_error_deg(st, enemy_pos)
        if (facing is not None and facing <= CROSSFIRE_MAX_FACING_DEG
                and ang is not None and 25.0 <= ang <= 155.0):
            if best is None or d_ally < best[0]:
                best = (d_ally, pid, round(ang, 1), round(facing, 1))
    if best is not None:
        return {'status': 'observed', 'has_crossfire': True, 'teammate_id': best[1],
                'distance': round(best[0], 1), 'angle_deg': best[2], 'facing_deg': best[3]}
    return {'status': 'observed', 'has_crossfire': False, 'teammate_id': None,
            'distance': None, 'angle_deg': None, 'facing_deg': None}


def _team_utility_support(utility_events, side: str, tick: int) -> bool:
    for ev in utility_events:
        if ev['side'] == side and ev['action'] in ('start', 'detonate', 'blind'):
            if 0 <= tick - ev['tick'] <= UTILITY_SUPPORT_WINDOW_TICKS:
                return True
    return False


def _effect_covers(effect, tick: int) -> bool:
    """A duration effect is active only when BOTH boundaries are known.

    `end_tick is None` means the recording could not establish the end.  Falling
    back to a guessed lifetime made old effects look active forever and paired a
    later HE detonation with the wrong smoke.  Unknown is safer than a guess.
    """
    end = effect.get('end_tick')
    return end is not None and effect['tick'] <= tick <= end


def _dual_track_utility(match, *, round_numbers=None, side=None, player=None) -> dict:
    """Evaluate utility on two separate tracks:
    - structured_setup: enemy flash blinds, flash-assisted kills, damaging fire & HE
    - improvised_reactive: smoke extinguishing fire, HE breaking an active smoke

    Raw smoke starts are NOT scored: without a line-of-sight / usage check they
    are just activity, not evidence of a useful screen.  Missing replay/blind data
    never becomes a positive or negative utility value.

    `round_numbers` / `side` / `player` limit both the event lists and the
    aggregated `by_player` view to the same scope as the rest of M1.
    """
    if 'utility' not in match:
        return {'available': False, 'structured': [], 'reactive': [], 'by_player': {},
                'unused_on_death': {'available': False}}

    rounds_sel = [r for r in match.get('rounds', [])
                  if round_numbers is None or r['number'] in round_numbers]
    round_set = {r['number'] for r in rounds_sel}

    def in_scope(ev_side, actor_id):
        if side is not None and ev_side != side:
            return False
        if player is not None and actor_id != player:
            return False
        return True

    by_round_util = defaultdict(list)
    for ev in match['utility']:
        if ev['round'] in round_set:
            by_round_util[ev['round']].append(ev)

    by_round_dmg = defaultdict(list)
    for dmg in match.get('damage', []):
        if dmg.get('enemy') and dmg.get('weapon') in UTILITY_WEAPONS:
            by_round_dmg[dmg['round']].append(dmg)

    kills_by_round = defaultdict(list)
    for k in match.get('kills', []):
        if k.get('flash_assist') and k.get('assister_id') and k.get('round') in round_set:
            kills_by_round[k['round']].append(k)

    structured = []
    reactive = []
    player_scores = defaultdict(lambda: {'structured_count': 0, 'structured_value': 0.0,
                                         'reactive_count': 0, 'reactive_value': 0.0})

    def add_structured(rnum, tick, pid, kind, value, **extra):
        player_scores[pid]['structured_count'] += 1
        player_scores[pid]['structured_value'] += value
        structured.append({'round': rnum, 'tick': tick, 'player_id': pid, 'kind': kind,
                           'value': round(value, 2), **extra})

    def add_reactive(rnum, tick, pid, kind, value, **extra):
        player_scores[pid]['reactive_count'] += 1
        player_scores[pid]['reactive_value'] += value
        reactive.append({'round': rnum, 'tick': tick, 'player_id': pid, 'kind': kind,
                         'value': round(value, 2), **extra})

    for rnd in rounds_sel:
        rnum = rnd['number']
        effects = round_effects(match, rnum)
        active_fires = [e for e in effects if e['type'] == 'fire' and e.get('action') == 'start']
        active_smokes = [e for e in effects
                         if e['type'] == 'smokegrenade' and e.get('action') == 'start']
        r_util = [ev for ev in by_round_util[rnum]
                  if in_scope(ev.get('side'), ev.get('actor_id'))]
        r_dmg = [d for d in by_round_dmg[rnum]
                 if in_scope(d.get('side'), d.get('actor_id'))]

        for ev in r_util:
            pid = ev.get('actor_id')
            if not pid:
                continue
            if ev['action'] == 'blind' and ev.get('relationship') == 'enemy':
                dur = ev.get('blind_seconds') or 0.0
                if dur >= 0.6:
                    add_structured(rnum, ev['tick'], pid, 'enemy_flash',
                                   round(min(2.0, dur / 1.5), 2), blind_seconds=round(dur, 2),
                                   source_event_id=ev.get('id'))
            elif ev['type'] == 'smokegrenade' and ev['action'] == 'start' and ev.get('position'):
                # Only an actually-extinguished fire is measurable reactive utility.
                extinguished = any(
                    f.get('position') and _effect_covers(f, ev['tick'])
                    and math.dist(ev['position'], f['position']) <= SMOKE_EXTINGUISH_RADIUS
                    for f in active_fires
                )
                if extinguished:
                    add_reactive(rnum, ev['tick'], pid, 'smoke_extinguish_fire', 1.2,
                                 source_event_id=ev.get('id'))
                # A bare smoke start is not scored.  A screen's line-of-sight effect
                # is a geometry question that this module cannot verify yet.
            elif ev['type'] == 'hegrenade' and ev['action'] == 'detonate' and ev.get('position'):
                broke_smoke = any(
                    s.get('position') and _effect_covers(s, ev['tick'])
                    and math.dist(ev['position'], s['position']) <= HE_BREAK_SMOKE_RADIUS
                    for s in active_smokes
                )
                if broke_smoke:
                    add_reactive(rnum, ev['tick'], pid, 'he_break_smoke', 1.1,
                                 source_event_id=ev.get('id'))

        for dmg in r_dmg:
            pid = dmg.get('actor_id')
            if not pid or dmg['hp'] <= 0:
                continue
            kind = UTILITY_WEAPONS.get(dmg.get('weapon'))
            if kind == 'fire':
                label = 'fire_area_denial'
            elif dmg.get('weapon') == 'hegrenade':
                label = 'he_chip_damage'
            else:
                # Smoke/flash "damage" is 1hp oddity from the demo, not HE chip damage.
                continue
            val = min(1.5, dmg['hp'] / 40.0)
            add_structured(rnum, dmg['tick'], pid, label, val, hp=dmg['hp'],
                           source_event_id=dmg.get('id'))

        # v4 demos contain no `player_blind` events (utility.action=='blind' is 0).
        # The game still records flash assists on kills; use them as a clearly
        # labelled fallback only when there is no blind event for that assister in
        # the round.  This keeps older demos with blind events from double-counting.
        blind_actors = Counter(ev['actor_id'] for ev in r_util
                               if ev['action'] == 'blind' and ev.get('relationship') == 'enemy')
        for k in kills_by_round[rnum]:
            assister = k.get('assister_id')
            if not assister or not k.get('flash_assist'):
                continue
            if not in_scope(k.get('assister_side'), assister):
                continue
            if blind_actors[assister]:
                continue
            add_structured(rnum, k['tick'], assister, 'flash_assist', 0.6,
                           kill_id=k.get('id'), source='kill.flash_assist')

    # Unused utility lost on death (requires the purchases field).
    unused_info: dict = {'available': 'purchases' in match, 'by_player': {}}
    if 'purchases' in match:
        bought = Counter()
        thrown = Counter()
        for p in match.get('purchases', []):
            rnd_no = p.get('round')
            actor = p.get('actor_id')
            if rnd_no not in round_set or not actor:
                continue
            if not in_scope(p.get('side'), actor):
                continue
            if p.get('was_sold') is True:
                continue
            item = normalize_utility_item(p.get('weapon') or p.get('item'))
            if item in UTILITY_WEAPONS:
                bought[(rnd_no, actor)] += 1
        for ev in match['utility']:
            if ev.get('action') == 'throw' and ev.get('round') in round_set and ev.get('actor_id'):
                if in_scope(ev.get('side'), ev.get('actor_id')):
                    thrown[(ev['round'], ev['actor_id'])] += 1
        dead_rounds = set()
        for k in match.get('kills', []):
            if not k.get('victim_id') or k.get('round') not in round_set:
                continue
            if in_scope(k.get('victim_side'), k.get('victim_id')):
                dead_rounds.add((k['round'], k['victim_id']))
        for key in dead_rounds:
            rem = max(0, bought[key] - thrown[key])
            if rem > 0:
                unused_info['by_player'][key[1]] = unused_info['by_player'].get(key[1], 0) + rem

    return {
        'available': True,
        'structured': structured,
        'reactive': reactive,
        'by_player': {k: {**v, 'structured_value': round(v['structured_value'], 2),
                          'reactive_value': round(v['reactive_value'], 2)}
                      for k, v in player_scores.items()},
        'unused_on_death': unused_info,
    }


def _economy_summary(match, *, round_numbers=None, side=None, player=None) -> dict:
    """Classify every selected round's economy tier per side.

    Applies the same round/side/player scope as the rest of the report.  A
    player filter keeps only the side that player was on in each round.
    """
    if 'economy' not in match:
        return {'available': False, 'rounds': []}
    rows = []
    econ = match['economy']
    for rnd in match.get('rounds', []):
        rnum = rnd['number']
        if round_numbers is not None and rnum not in round_numbers:
            continue
        wallets = econ.get(str(rnum), {})
        for row_side in ('T', 'CT'):
            if side is not None and row_side != side:
                continue
            if player is not None and rnd['players'].get(player) != row_side:
                continue
            roster = [pid for pid, s in rnd['players'].items() if s == row_side]
            equips = [wallets.get(pid, {}).get('equipment') for pid in roster]
            total = sum(equips) if len(roster) == 5 and all(v is not None for v in equips) else None
            rows.append({
                'round': rnum,
                'side': row_side,
                'equipment_total': total,
                'tier': classify_economy_tier(rnum, total),
            })
    return {'available': True, 'rounds': rows}


def _clamp01(x: float) -> float:
    return max(0.0, min(1.0, x))


def _weighted_or_none(terms: list[tuple[float, float | None]]) -> float | None:
    """Weighted 0..100 score from available terms only; None when no signal exists."""
    usable = [(w, v) for w, v in terms if v is not None]
    if not usable:
        return None
    total_w = sum(w for w, _ in usable)
    if total_w <= 0:
        return None
    return 100.0 * sum(w * v for w, v in usable) / total_w


def m1_report(match, archive=None, *, player=None, side=None, round_number=None) -> dict:
    """Build complete M1 report: mechanics, context taxonomy, crossfire, economy, dual-track utility & rating.

    Scope contract
    --------------
    * round_number limits every section (players, evidence, utility, economy).
    * side limits both player rows and per-player statistics to the rounds that
      player actually played on that side.
    * player limits profiles, utility events and evidence to that player.
    * Missing frames/data are `unknown`; they never become "solo", "dry", a
      default score, or zero-filled "available" facts.
    """
    names = {p['id']: p['name'] for p in match.get('players', [])}
    all_rounds = match.get('rounds', [])
    rounds = [r for r in all_rounds if round_number is None or r['number'] == round_number]
    round_numbers = {r['number'] for r in rounds}

    rounds_played = Counter()
    for rnd in rounds:
        for pid, pside in rnd.get('players', {}).items():
            if side is None or pside == side:
                rounds_played[pid] += 1

    if player is not None:
        target_players = [player] if rounds_played.get(player, 0) > 0 else []
    else:
        target_players = sorted(rounds_played)

    status = 'ok'
    if round_number is not None and not rounds:
        status = 'unknown_round'
    elif player is not None and player not in names:
        status = 'unknown_player'
    elif player is not None and not target_players:
        status = 'no_rounds_for_filter'

    round_players = {r['number']: r.get('players', {}) for r in rounds}

    def in_scope(pid, rnum=None) -> bool:
        if pid is None or pid not in names:
            return False
        if player is not None and pid != player:
            return False
        if side is not None:
            if rnum is None:
                return rounds_played.get(pid, 0) > 0
            return round_players[rnum].get(pid) == side
        return True

    # 1. Mechanics: counter-strafing rate & hitgroup breakdown & utility assists
    shots_available = 'shots' in match
    damage_available = 'damage' in match
    kills_available = 'kills' in match
    headshot_available = kills_available and all('headshot' in k for k in match.get('kills', []))
    shots = [s for s in match.get('shots', []) if s.get('actor_id') and s.get('weapon') in GUNS
             and s['round'] in round_numbers
             and (side is None or s['side'] == side)
             and (player is None or s['actor_id'] == player)]
    damage = [d for d in match.get('damage', []) if d.get('enemy') and d.get('actor_id')
              and d['round'] in round_numbers
              and (side is None or d['side'] == side)
              and (player is None or d['actor_id'] == player)]
    aim_data = {}
    if shots_available and damage_available and kills_available:
        aim_data = aim_report(match, player=player, side=side, round_number=round_number, shot_limit=0)
    damage_by_player = Counter()
    for d in damage:
        damage_by_player[d['actor_id']] += d.get('hp') or 0
    gun_damage = [d for d in damage if d.get('weapon') in GUNS]
    if shots and gun_damage:
        _, links = link_gun_damage(shots, gun_damage)
    else:
        links = {}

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
        limit = STOP_SPEED_LIMITS.get(wcls, STOP_SPEED_LIMITS['other'])
        cs_stats[pid]['samples'] += 1
        cs_stats[pid]['speeds'].append(s['speed'])
        if s['speed'] <= limit:
            cs_stats[pid]['stopped'] += 1

    # Utility assist vs gun assist split
    util_assists = Counter()
    gun_assists = Counter()
    for k in match.get('kills', []):
        if k.get('round') not in round_numbers:
            continue
        assister = k.get('assister_id')
        if not assister or assister == k.get('actor_id') or k.get('assister_side') != k.get('side'):
            continue
        if side is not None and k.get('assister_side') != side:
            continue
        if k.get('flash_assist'):
            util_assists[assister] += 1
        else:
            gun_assists[assister] += 1
    hitgroups_by_player = defaultdict(Counter)
    for d in gun_damage:
        hitgroups_by_player[d['actor_id']][d.get('hitgroup') or 'unknown'] += 1

    # All deaths (teamkill, suicide, C4) drive alive counts.  Enemy kills alone do not.
    all_kills_by_round = defaultdict(list)
    for k in sorted(match.get('kills', []), key=lambda x: (x['tick'], x['id'])):
        if k.get('round') in round_numbers:
            all_kills_by_round[k['round']].append(k)

    wanted_ticks = {rnum: {k['tick'] for k in ks} for rnum, ks in all_kills_by_round.items() if ks}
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
    sniper_kills = Counter()
    headshot_kills = Counter()
    total_kills = Counter()
    total_deaths = Counter()
    clutch_episodes = []

    trade_counts = defaultdict(Counter)
    entry_counts = defaultdict(Counter)
    crossfire_counts = defaultdict(Counter)

    def want(pid, rnum) -> bool:
        """Append-evidence gate: same target scope as the profile list."""
        return pid is not None and (player is None or pid == player) and in_scope(pid, rnum)

    for rnd in rounds:
        rnum = rnd['number']
        all_ks = all_kills_by_round[rnum]
        r_frames = frames.get(rnum, {})
        r_util = util_by_round[rnum]
        alive_counts = Counter(rnd['players'].values())

        for idx, k in enumerate(all_ks):
            is_enemy = bool(k.get('enemy'))
            killer = k.get('actor_id')
            victim = k.get('victim_id')
            kside = k.get('side')
            vside = k.get('victim_side')

            if victim and in_scope(victim, rnum):
                total_deaths[victim] += 1

            st = r_frames.get(k['tick'])
            if is_enemy:
                if killer and in_scope(killer, rnum):
                    total_kills[killer] += 1
                    if k.get('headshot') is True:
                        headshot_kills[killer] += 1
                    if k.get('weapon') in SNIPER_GUNS:
                        sniper_kills[killer] += 1
                        if k.get('weapon') == 'awp':
                            awp_kills[killer] += 1
                            if k['id'] == rnd.get('opening_kill'):
                                awp_opening[killer] += 1

                # Crossfire check for killer
                if killer and in_scope(killer, rnum) and k.get('position') and k.get('victim_position'):
                    cf = _crossfire_check(st, killer, kside, k['position'], k['victim_position'])
                    if cf['has_crossfire'] is not None:
                        crossfire_counts[killer]['supported' if cf['has_crossfire'] else 'solo'] += 1
                        if cf['has_crossfire']:
                            crossfire_events.append({'round': rnum, 'tick': k['tick'], 'player_id': killer,
                                                     'kill_id': k.get('id'), **cf})
                    else:
                        crossfire_counts[killer]['unknown'] += 1

                # Entry classification (opening kill/death of the round)
                if k['id'] == rnd.get('opening_kill'):
                    if killer:
                        ally_d, ally_id, _ = _nearest_ally(st, killer, kside, k.get('position'))
                        util_sup = _team_utility_support(r_util, kside, k['tick'])
                        if st is None:
                            label = 'unknown'
                        else:
                            label = 'space_creating_entry' if (util_sup or (ally_d is not None and ally_d <= ENTRY_SUPPORT_DIST)) else 'solo_opening_pick'
                        if in_scope(killer, rnum):
                            entry_counts[killer][label] += 1
                        if want(killer, rnum):
                            entry_events.append({'round': rnum, 'tick': k['tick'], 'player_id': killer,
                                                 'role': 'killer', 'label': label, 'kill_id': k.get('id'),
                                                 'ally_dist': round(ally_d, 1) if ally_d is not None else None,
                                                 'utility_support': util_sup})
                    if victim:
                        ally_d, ally_id, _ = _nearest_ally(st, victim, vside, k.get('victim_position'))
                        util_sup = _team_utility_support(r_util, vside, k['tick'])
                        traded = any(
                            0 < nk['tick'] - k['tick'] <= TRADE_SECONDS * TICK_RATE and nk.get('victim_id') == killer
                            for nk in all_ks[idx + 1:] if nk.get('enemy')
                        )
                        if st is None:
                            label = 'unknown'
                        elif traded or util_sup or (ally_d is not None and ally_d <= ENTRY_SUPPORT_DIST):
                            label = 'space_creating_entry_death'
                        else:
                            label = 'dry_isolated_feed'
                        if in_scope(victim, rnum):
                            entry_counts[victim][label] += 1
                        if want(victim, rnum):
                            entry_events.append({'round': rnum, 'tick': k['tick'], 'player_id': victim,
                                                 'role': 'victim', 'label': label, 'kill_id': k.get('id'),
                                                 'traded': traded,
                                                 'ally_dist': round(ally_d, 1) if ally_d is not None else None,
                                                 'utility_support': util_sup})

                # Trade quality classification: check if killer avenged a teammate who died within TRADE_SECONDS
                prev_mate_death = None
                for pk in reversed(all_ks[:idx]):
                    if not pk.get('enemy'):
                        continue
                    dt = (k['tick'] - pk['tick']) / TICK_RATE
                    if dt > TRADE_SECONDS:
                        break
                    # A victim's own posthumous molotov kill is not a teammate trade.
                    if (pk.get('victim_side') == kside and pk.get('actor_id') == victim
                            and pk.get('victim_id') != killer):
                        prev_mate_death = (pk, dt)
                        break
                if killer and in_scope(killer, rnum) and prev_mate_death is not None:
                    pk, dt = prev_mate_death
                    st_prev = r_frames.get(pk['tick'])
                    nearest_d, _, _ = _nearest_ally(st_prev, pk['victim_id'], kside, pk.get('victim_position'))
                    # Quality must use the player who actually got this revenge kill,
                    # not whichever teammate happened to be nearest the victim.
                    avenger_state = next((s for s in (st_prev or []) if s[0] == killer), None)
                    avenger_d = None
                    if (avenger_state is not None and avenger_state[2]
                            and None not in avenger_state[3:6] and pk.get('victim_position')):
                        avenger_d = math.dist(pk['victim_position'], avenger_state[3:6])
                    if st_prev is None or avenger_state is None or avenger_d is None:
                        t_label = 'unknown'
                    elif dt <= COORDINATED_TRADE_SEC and avenger_d <= COORDINATED_TRADE_DIST:
                        t_label = 'coordinated_trade'
                    else:
                        t_label = 'late_or_bait_trade'
                    trade_counts[killer][t_label] += 1
                    if want(killer, rnum):
                        trade_events.append({'round': rnum, 'tick': k['tick'], 'player_id': killer,
                                             'label': t_label, 'kill_id': k.get('id'),
                                             'delay_sec': round(dt, 2),
                                             'mate_dist_at_death': round(avenger_d, 1) if avenger_d is not None else None,
                                             'nearest_ally_dist_at_death': round(nearest_d, 1) if nearest_d is not None else None,
                                             'avenger_facing_deg': round(_facing_error_deg(avenger_state, pk.get('position')), 1)
                                             if avenger_state is not None and _facing_error_deg(avenger_state, pk.get('position')) is not None else None,
                                             'avenger_hp_at_death': avenger_state[8] if avenger_state is not None and len(avenger_state) > 8 else None})
                elif killer and in_scope(killer, rnum) and alive_counts[kside] == 1 and alive_counts[vside] >= 3:
                    # Lone survivor vs 3+: an information/exit frag.  Outcome is NOT used.
                    trade_counts[killer]['isolated_info_frag'] += 1
                    if want(killer, rnum):
                        trade_events.append({'round': rnum, 'tick': k['tick'], 'player_id': killer,
                                             'label': 'isolated_info_frag', 'kill_id': k.get('id'),
                                             'delay_sec': None, 'mate_dist_at_death': None})

            # Every death reduces the alive count — including teamkills, suicides and C4.
            if victim and vside in alive_counts and alive_counts[vside] > 0:
                alive_counts[vside] -= 1
                if alive_counts[vside] == 1 and kside in alive_counts and alive_counts[kside] >= 1:
                    dead_ids = {x.get('victim_id') for x in all_ks[:idx + 1] if x.get('victim_id')}
                    survivors = [p for p, s in rnd['players'].items()
                                 if s == vside and p not in dead_ids]
                    if len(survivors) == 1:
                        surv = survivors[0]
                        if in_scope(surv, rnum):
                            clutch_episodes.append({
                                'round': rnum, 'start_tick': k['tick'], 'player_id': surv,
                                'side': vside, 'opponents': alive_counts[kside],
                                'won': rnd.get('winner_side') == vside,
                                'clutch_kills': sum(1 for nk in all_ks[idx + 1:]
                                                    if nk.get('enemy') and nk.get('actor_id') == surv),
                                'start_kill_id': k.get('id'),
                            })

    # 3. Fact sheet: KDA / KAST / opening duels. These are counts for the same
    # scope, not a rating.  KAST semantics follow combat.py: kill, assist,
    # survived, or died and the killer was traded within TRADE_SECONDS.
    kda_by_player = {}
    kast_by_player = {}
    opening_by_player = {}
    for pid in target_players:
        rp = rounds_played[pid]
        if not kills_available:
            kda_by_player[pid] = None
            kast_by_player[pid] = None
            opening_by_player[pid] = None
            continue
        kills_n = total_kills[pid]
        deaths_n = total_deaths[pid]
        assists_n = gun_assists[pid] + util_assists[pid]
        kda_by_player[pid] = {
            'kills': kills_n,
            'deaths': deaths_n,
            'assists': assists_n,
            'utility_assists': util_assists[pid],
            'other_assists': gun_assists[pid],
            'ratio': round((kills_n + assists_n) / max(1, deaths_n), 2),
            'kd_ratio': round(kills_n / max(1, deaths_n), 2),
            'kpr': round(kills_n / rp, 2),
            'apr': round(assists_n / rp, 2),
            'damage_dealt': damage_by_player[pid] if damage_available else None,
            'adr': round(damage_by_player[pid] / rp, 1) if damage_available else None,
        }
        k_rounds = 0
        known = 0
        opening_k = 0
        opening_d = 0
        opening_w = 0
        for rnd in rounds:
            rnum = rnd['number']
            if not in_scope(pid, rnum):
                continue
            ks = all_kills_by_round[rnum]
            pside = round_players[rnum].get(pid)
            got_kill = any(k.get('enemy') and k.get('actor_id') == pid for k in ks)
            got_assist = any(k.get('assister_id') == pid and k.get('assister_side') == k.get('side')
                             for k in ks)
            survived = not any(k.get('victim_id') == pid for k in ks)
            traded = False
            for k in ks:
                if not k.get('enemy') or k.get('victim_id') != pid:
                    continue
                killer = k.get('actor_id')
                if not killer or killer == pid:
                    continue
                end_tick = k['tick'] + TRADE_SECONDS * TICK_RATE
                if any(ek.get('enemy') and k['tick'] < ek['tick'] <= end_tick
                       and ek.get('victim_id') == killer
                       and ek.get('side') == k.get('victim_side')
                       and ek.get('actor_id') not in (None, pid)
                       for ek in ks):
                    traded = True
                    break
            known += 1
            k_rounds += int(got_kill or got_assist or survived or traded)
            opening = next((k for k in ks if k.get('id') == rnd.get('opening_kill')), None)
            if opening:
                if opening.get('actor_id') == pid:
                    opening_k += 1
                    if rnd.get('winner_side') == pside:
                        opening_w += 1
                if opening.get('victim_id') == pid:
                    opening_d += 1
        kast_by_player[pid] = {
            'pct': round(100.0 * k_rounds / known, 1) if known else None,
            'rounds': k_rounds,
            'known_rounds': known,
        }
        opening_by_player[pid] = {
            'kills': opening_k,
            'deaths': opening_d,
            'wins': opening_w,
            'duel_win_pct': round(100.0 * opening_k / (opening_k + opening_d), 1)
            if opening_k + opening_d else None,
        }

    # 4. Dual-track utility & economy — same scope as the profiles.
    util_dual = _dual_track_utility(match, round_numbers=round_numbers, side=side, player=player)
    economy = _economy_summary(match, round_numbers=round_numbers, side=side, player=player)

    # 5. Self-developed n-dimensional role-adaptive rating (legacy, provisional; see docs)
    player_profiles = []
    for pid in target_players:
        rp = rounds_played[pid]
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

        # AWP archetype tagging (sniper counts are not all AWP; unknown when no kills)
        tk = total_kills[pid]
        awp_share = (awp_kills[pid] / tk) if tk > 0 else None
        if not kills_available or tk == 0:
            awp_tag = 'unknown'
        elif awp_kills[pid] >= 3 and awp_share is not None and awp_share >= 0.30:
            awp_tag = 'aggressive_opener' if awp_opening[pid] >= 2 else 'anchor_holder'
        elif awp_kills[pid] >= 2 and awp_share is not None and awp_share >= 0.15:
            awp_tag = 'hybrid_awp'
        else:
            awp_tag = 'non_awp'

        # Six dimensions in [0, 100]; None means no usable evidence (never a default).
        aim_terms = []
        if shots_available and (cs_rate is not None or hs_hit_rate is not None):
            if cs_rate is not None:
                aim_terms.append((0.50, cs_rate))
            if hs_hit_rate is not None:
                aim_terms.append((0.30, min(1.0, hs_hit_rate / 0.45)))
            if kills_available:
                aim_terms.append((0.20, min(1.0, tk / rp)))
        dim_aim = _weighted_or_none(aim_terms)

        classified_trades = sum(v for k, v in tc.items() if k != 'unknown')
        dim_trade = None
        if classified_trades > 0:
            dim_trade = 100.0 * _clamp01(0.50 + 0.14 * tc['coordinated_trade']
                                         - 0.08 * tc['late_or_bait_trade']
                                         - 0.10 * tc['isolated_info_frag'])
        classified_entries = sum(v for k, v in ec.items() if k != 'unknown')
        dim_entry = None
        if classified_entries > 0:
            dim_entry = 100.0 * _clamp01(0.45 + 0.16 * ec['space_creating_entry']
                                         + 0.08 * ec['solo_opening_pick']
                                         + 0.05 * ec['space_creating_entry_death']
                                         - 0.14 * ec['dry_isolated_feed'])
        cf_total = cf['supported'] + cf['solo']
        dim_synergy = (100.0 * _clamp01(cf['supported'] / cf_total)) if cf_total > 0 else None
        dim_utility = None
        if util_dual['available']:
            dim_utility = 100.0 * _clamp01(
                (ut['structured_value'] + 1.15 * ut['reactive_value']) / (rp * 0.55))
        my_clutches = [c for c in clutch_episodes if c['player_id'] == pid]
        if my_clutches:
            c_score = sum((1.0 if c['won'] else 0.35 * min(2, c['clutch_kills'])) for c in my_clutches) / len(my_clutches)
            dim_clutch = 100.0 * _clamp01(0.35 + 0.65 * c_score)
        else:
            dim_clutch = None

        dims = {
            'aim': round(dim_aim, 1) if dim_aim is not None else None,
            'entry': round(dim_entry, 1) if dim_entry is not None else None,
            'trade': round(dim_trade, 1) if dim_trade is not None else None,
            'synergy': round(dim_synergy, 1) if dim_synergy is not None else None,
            'utility': round(dim_utility, 1) if dim_utility is not None else None,
            'clutch': round(dim_clutch, 1) if dim_clutch is not None else None,
        }

        # Dynamic role assignment (flexible, not rigid).  No data means no role claim.
        if all(v is None for v in dims.values()):
            role = 'unknown'
            weights = {k: None for k in dims}
        elif awp_tag in ('aggressive_opener', 'anchor_holder'):
            role = 'AWPer'
            weights = {'aim': 0.30, 'entry': 0.20, 'trade': 0.12, 'synergy': 0.13, 'utility': 0.10, 'clutch': 0.15}
        elif ec['space_creating_entry'] + ec['space_creating_entry_death'] >= max(2, rp // 6):
            role = 'Entry'
            weights = {'aim': 0.24, 'entry': 0.28, 'trade': 0.16, 'synergy': 0.14, 'utility': 0.10, 'clutch': 0.08}
        elif (dim_utility is not None and dim_utility >= 65.0) or util_assists[pid] >= 2:
            role = 'Support'
            weights = {'aim': 0.18, 'entry': 0.10, 'trade': 0.20, 'synergy': 0.18, 'utility': 0.26, 'clutch': 0.08}
        elif len(my_clutches) >= 2:
            role = 'Anchor/Clutch'
            weights = {'aim': 0.24, 'entry': 0.10, 'trade': 0.16, 'synergy': 0.14, 'utility': 0.14, 'clutch': 0.22}
        else:
            role = 'Balanced'
            weights = {'aim': 0.25, 'entry': 0.17, 'trade': 0.18, 'synergy': 0.15, 'utility': 0.15, 'clutch': 0.10}

        overall = None
        if all(v is not None for v in dims.values()):
            overall = round(sum(dims[k] * weights[k] for k in weights), 1)
        role_rating = round(0.55 + (overall / 100.0) * 1.05, 2) if overall is not None else None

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
            'kda': kda_by_player.get(pid),
            'kast': kast_by_player.get(pid),
            'opening': opening_by_player.get(pid),
            'mechanics': {
                'counter_strafe_samples': cs['samples'],
                'counter_strafe_rate': round(cs_rate, 3) if cs_rate is not None else None,
                'first_shot_speed_median': round(median(cs['speeds']), 1) if cs['speeds'] else None,
                'hitgroups': dict(hg),
                'head_hit_share': round(hs_hit_rate, 3) if hs_hit_rate is not None else None,
                'headshot_kills': headshot_kills[pid] if headshot_available else None,
                'headshot_kill_pct': round(100.0 * headshot_kills[pid] / total_kills[pid], 1)
                if headshot_available and total_kills[pid] else None,
                'gun_assists': gun_assists[pid] if kills_available else None,
                'utility_assists': util_assists[pid] if kills_available else None,
                'sniper_kills': sniper_kills[pid] if kills_available else None,
                'awp_kills': awp_kills[pid] if kills_available else None,
                'awp_share': round(awp_share, 3) if awp_share is not None else None,
                'awp_opening': awp_opening[pid] if kills_available else None,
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

    player_profiles.sort(key=lambda row: (row['role_rating'] is None, -(row['role_rating'] or 0), row['name']))
    evidence = {
        'trades': trade_events,
        'entries': entry_events,
        'crossfires': crossfire_events,
        'clutches': clutch_episodes,
    }
    return {
        'module': 'M1',
        'status': status,
        'archive_status': 'ok' if frames else ('missing' if archive is None else 'no_frames'),
        'filters': {'player': player, 'side': side, 'round_number': round_number},
        'map': match.get('map'),
        'players': player_profiles,
        'economy': economy,
        'utility_dual_track': util_dual,
        'evidence': evidence,
        'evidence_totals': {k: len(v) for k, v in evidence.items()},
        'aim_distance_bands': aim_data.get('distance_bands'),
    }
