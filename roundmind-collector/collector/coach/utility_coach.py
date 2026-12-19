"""Coach-grade utility efficiency, area denial, unused-utility death ledger, and smoke timings."""
from __future__ import annotations

from collections import Counter, defaultdict
from statistics import median

from ..effects import flash_end
from ..replay import TICK_RATE
from ..utility import UTILITY_WEAPONS
from .common import (
    COACH_DEFINITION_VERSION,
    TEAM_SIDES,
    UTILITY_INVENTORY_INFO,
    evidence_link,
    observed_incendiary_price,
    player_names,
    seconds_since_freeze,
    team_context,
    value_inventory,
)

SMOKE_BUCKETS = (
    ('early_default_0_15s', '开局默认/抢点烟 (0–15s)', 0.0, 15.0),
    ('early_mid_15_35s', '前中期控图烟 (15–35s)', 15.0, 35.0),
    ('mid_exec_35_70s', '中期执行/二次控图烟 (35–70s)', 35.0, 70.0),
    ('late_70s_plus', '残局/回合末封烟 (≥70s)', 70.0, float('inf')),
)


def _purchase_utility_type(item_name: str | None) -> tuple[str, str, int] | None:
    if not isinstance(item_name, str):
        return None
    if item_name in UTILITY_INVENTORY_INFO:
        return UTILITY_INVENTORY_INFO[item_name]
    normalized = item_name.removeprefix('weapon_').strip()
    return UTILITY_INVENTORY_INFO.get(normalized)


def grenade_source(match: dict) -> str:
    """Choose one source for the match so missing snapshots are never silently inferred."""
    if 'utility' not in match:
        return 'missing'
    if any(k.get('victim_inventory') is not None for k in match.get('kills', ())):
        return 'demo_record'
    return 'round_purchases_lower_bound' if isinstance(match.get('purchases'), list) else 'missing'


def grenades_at_death(match: dict, deaths: list[dict], source: str, inc_price: int) -> dict[int, list]:
    """Use the same inventory valuation for the five-card preview and the full ledger."""
    if not deaths or source == 'missing':
        return {}
    if source == 'demo_record':
        return {
            k['id']: value_inventory(k['victim_inventory'], incendiary_cost=inc_price)['grenades']
            for k in deaths if k.get('victim_inventory') is not None
        }

    # Old caches lack snapshots. Limit the two small indexes to the requested players/rounds.
    wanted = {(d['round'], d.get('victim_id')) for d in deaths if d.get('victim_id')}
    buys = defaultdict(list)
    throws = defaultdict(list)
    for pur in match['purchases']:
        key = pur['round'], pur.get('actor_id')
        if key in wanted and not pur.get('was_sold'):
            info = _purchase_utility_type(pur.get('item'))
            if info:
                buys[key].append((pur, info))
    for ev in match.get('utility', ()):
        key = ev['round'], ev.get('actor_id')
        if key in wanted and ev.get('action') == 'throw':
            throws[key].append(ev)

    result = {}
    for death in deaths:
        key = death['round'], death.get('victim_id')
        bought = Counter()
        items = {}
        for pur, (kind, label, price) in buys[key]:
            if pur['tick'] <= death['tick']:
                bought[kind] += 1
                cost = int(pur.get('cost') or (inc_price if kind == 'incgrenade' else price))
                items[kind] = {'item': kind, 'type': kind, 'name_zh': label, 'price': cost}
        for ev in throws[key]:
            if ev['tick'] <= death['tick']:
                kind = ev['type']
                if kind == 'fire':
                    kind = 'molotov' if bought['molotov'] > 0 else 'incgrenade'
                bought[kind] -= 1
        result[death['id']] = [items[kind] for kind in bought.elements()]
    return result


def utility_coach_report(match: dict, *, player: str | None = None,
                         team: str | None = None, side: str | None = None,
                         round_number: int | None = None,
                         effective_blind_min: float = 1.0) -> dict:
    if 'utility' not in match:
        return {
            'definition_version': COACH_DEFINITION_VERSION,
            'available': False,
            'degraded_note': '旧缓存未记录道具事件，请重新导入原 Demo 升级。',
            'effective_blind_min_seconds': effective_blind_min,
            'players': [],
            'teams': [],
            'flash_conversions': [],
            'team_flash_incidents': [],
            'unused_utility_deaths': {
                'available': False,
                'source': 'missing',
                'degraded_note': '旧缓存未记录道具与阵亡背包快照',
                'total_deaths_with_utility': 0,
                'total_value_lost': None,
                'opening_full_belt_deaths': [],
                'events': [],
            },
            'smoke_timing': {},
        }

    names = player_names(match)
    _, lineups, identities = team_context(match)
    rounds = {
        r['number']: r for r in match.get('rounds', ())
        if round_number is None or r['number'] == round_number
    }
    inc_price = observed_incendiary_price(match, round_number=round_number)

    def in_scope(pid: str | None, p_side: str | None, r_num: int, *, check_player: bool = True) -> bool:
        if r_num not in rounds:
            return False
        t_map = identities.get(r_num, {})
        return (
            (not check_player or player is None or pid == player)
            and (side is None or p_side == side)
            and (team is None or t_map.get(p_side) == team)
        )

    p_rows = {}

    def ensure_player(pid: str):
        if pid not in p_rows:
            p_rows[pid] = {
                'id': pid,
                'name': names.get(pid, pid),
                'rounds': 0,
                'flashes_thrown': 0,
                'flashes_detonated': 0,
                'enemies_flashed': 0,
                'effective_enemy_flashes': 0,
                'enemy_blind_seconds': 0.0,
                'enemy_blind_samples': 0,
                'flash_assists_recorded': 0,
                'flash_to_kill_conversions': 0,
                'self_flash_kill_conversions': 0,
                'teammate_flash_kill_conversions': 0,
                'team_flashes': 0,
                'effective_team_flashes': 0,
                'team_flash_seconds': 0.0,
                'self_flashes': 0,
                'self_flash_seconds': 0.0,
                'he_thrown': 0,
                'he_detonated': 0,
                'he_enemy_hp': 0,
                'he_friendly_hp': 0,
                'fire_thrown': 0,
                'fire_started': 0,
                'fire_enemy_hp': 0,
                'fire_friendly_hp': 0,
                'fire_paired_zones': 0,
                'fire_extinguished_zones': 0,
                'fire_denial_seconds': 0.0,
                'smokes_thrown': 0,
                'smokes_paired': 0,
                'smoke_coverage_seconds': 0.0,
                'deaths_with_utility': 0,
                'opening_full_belt_deaths': 0,
                'unused_grenades_died_with': 0,
                'unused_utility_value_lost': 0,
            }
        return p_rows[pid]

    for r_num, rnd in rounds.items():
        for pid, p_side in rnd.get('players', {}).items():
            if in_scope(pid, p_side, r_num):
                ensure_player(pid)['rounds'] += 1

    utility_events = [e for e in match.get('utility', ()) if e['round'] in rounds]
    utility_by_id = {e['id']: e for e in utility_events}

    # Index enemy blind intervals per round and victim for flash-to-kill conversion checks
    enemy_blinds_by_victim = defaultdict(list)
    team_flash_incidents = []
    plant_tick_by_round = {}
    for ev in match.get('c4', ()):
        if ev['round'] in rounds and ev.get('action') == 'bomb_planted':
            plant_tick_by_round.setdefault(ev['round'], ev['tick'])

    smoke_timings_all = []
    smoke_timings_by_side = {'T': [], 'CT': []}
    smoke_post_plant = {'T': 0, 'CT': 0}
    smoke_pre_plant = {'T': 0, 'CT': 0}

    for ev in utility_events:
        r_num = ev['round']
        actor = ev.get('actor_id')
        ev_side = ev.get('side')
        kind = ev.get('type')
        action = ev.get('action')

        if kind == 'flashbang' and action == 'blind' and ev.get('relationship') == 'enemy' and ev.get('victim_id'):
            end_t = flash_end(ev)
            if end_t is not None:
                enemy_blinds_by_victim[r_num, ev['victim_id']].append((ev, end_t))

        if not actor or not in_scope(actor, ev_side, r_num):
            continue

        row = ensure_player(actor)
        if kind == 'flashbang':
            if action == 'throw':
                row['flashes_thrown'] += 1
            elif action == 'detonate':
                row['flashes_detonated'] += 1
            elif action == 'blind':
                rel = ev.get('relationship')
                dur = ev.get('blind_seconds')
                valid_dur = dur if isinstance(dur, (int, float)) and dur > 0 else 0.0
                if rel == 'enemy':
                    row['enemies_flashed'] += 1
                    if dur is not None:
                        row['enemy_blind_seconds'] += valid_dur
                        row['enemy_blind_samples'] += 1
                        if valid_dur > effective_blind_min:
                            row['effective_enemy_flashes'] += 1
                elif rel == 'team':
                    row['team_flashes'] += 1
                    row['team_flash_seconds'] += valid_dur
                    if valid_dur > effective_blind_min:
                        row['effective_team_flashes'] += 1
                        team_flash_incidents.append({
                            'round': r_num,
                            'tick': ev['tick'],
                            'thrower_id': actor,
                            'thrower_name': names.get(actor, actor),
                            'teammate_id': ev.get('victim_id'),
                            'teammate_name': names.get(ev.get('victim_id'), ev.get('victim_id')),
                            'side': ev_side,
                            'blind_seconds': round(valid_dur, 2),
                            'evidence': evidence_link(
                                r_num, ev['tick'], event_kind='utility', event_id=ev['id'],
                                note=f'{names.get(actor, actor)} 闪白队友 {names.get(ev.get("victim_id"), ev.get("victim_id"))} {valid_dur:.2f}s',
                            ),
                        })
                elif rel == 'self':
                    row['self_flashes'] += 1
                    row['self_flash_seconds'] += valid_dur
        elif kind == 'hegrenade':
            if action == 'throw':
                row['he_thrown'] += 1
            elif action == 'detonate':
                row['he_detonated'] += 1
        elif kind == 'fire':
            if action == 'throw':
                row['fire_thrown'] += 1
            elif action == 'start':
                row['fire_started'] += 1
                dur_ticks = ev.get('duration_ticks')
                if isinstance(dur_ticks, int) and dur_ticks > 0:
                    row['fire_paired_zones'] += 1
                    row['fire_denial_seconds'] += dur_ticks / TICK_RATE
                    end_ev = utility_by_id.get(ev.get('end_event_id'))
                    if end_ev and end_ev.get('source_event') == 'inferno_extinguish':
                        row['fire_extinguished_zones'] += 1
        elif kind == 'smokegrenade':
            if action == 'throw':
                row['smokes_thrown'] += 1
                sec = seconds_since_freeze(ev['tick'], rounds[r_num].get('live_tick'))
                if sec is not None and sec >= 0:
                    smoke_timings_all.append(sec)
                    if ev_side in smoke_timings_by_side:
                        smoke_timings_by_side[ev_side].append(sec)
                p_tick = plant_tick_by_round.get(r_num)
                if ev_side in ('T', 'CT'):
                    if p_tick is not None and ev['tick'] >= p_tick:
                        smoke_post_plant[ev_side] += 1
                    else:
                        smoke_pre_plant[ev_side] += 1
            elif action == 'start':
                dur_ticks = ev.get('duration_ticks')
                if isinstance(dur_ticks, int) and dur_ticks > 0:
                    row['smokes_paired'] += 1
                    row['smoke_coverage_seconds'] += dur_ticks / TICK_RATE

    # HE & Molotov damage totals
    he_burst_by_tick = defaultdict(int)
    for hit in match.get('damage', ()):
        r_num = hit['round']
        actor = hit.get('actor_id')
        h_side = hit.get('side')
        u_kind = UTILITY_WEAPONS.get(hit.get('weapon'))
        if u_kind not in ('hegrenade', 'fire') or not actor or not in_scope(actor, h_side, r_num):
            continue
        row = ensure_player(actor)
        prefix = 'he' if u_kind == 'hegrenade' else 'fire'
        if hit.get('enemy'):
            row[f'{prefix}_enemy_hp'] += hit.get('hp', 0)
            if u_kind == 'hegrenade':
                he_burst_by_tick[r_num, hit['tick'], actor, h_side] += hit.get('hp', 0)
        elif h_side and h_side == hit.get('victim_side'):
            row[f'{prefix}_friendly_hp'] += hit.get('hp', 0)

    high_impact_he = [
        {
            'round': r_num,
            'tick': tick,
            'actor_id': actor,
            'actor_name': names.get(actor, actor),
            'side': h_side,
            'enemy_hp': dmg,
            'evidence': evidence_link(r_num, tick, note=f'{names.get(actor, actor)} 高爆手雷造成 {dmg} HP 伤害'),
        }
        for (r_num, tick, actor, h_side), dmg in sorted(he_burst_by_tick.items())
        if dmg >= 40
    ]

    # Flash-to-kill conversions & recorded flash assists
    flash_conversions = []
    assists_available = any('assister_id' in k for k in match.get('kills', ()))
    for kill in sorted(match.get('kills', ()), key=lambda e: (e['tick'], e['id'])):
        r_num = kill['round']
        if r_num not in rounds or not kill.get('enemy'):
            continue
        ktick = kill['tick']
        killer, kside = kill.get('actor_id'), kill.get('side')
        victim = kill.get('victim_id')
        assister, aside = kill.get('assister_id'), kill.get('assister_side')

        if assister and kill.get('flash_assist') is True and aside == kside and in_scope(assister, aside, r_num):
            ensure_player(assister)['flash_assists_recorded'] += 1

        # Active enemy blinds on victim at kill tick
        active_by_flasher = {}
        for blind_ev, end_t in enemy_blinds_by_victim.get((r_num, victim), ()):
            flasher = blind_ev.get('actor_id')
            fside = blind_ev.get('side')
            if flasher and fside == kside and blind_ev['tick'] <= ktick < end_t:
                # Keep the most recent active flash per flasher
                prev = active_by_flasher.get(flasher)
                if prev is None or blind_ev['tick'] >= prev['tick']:
                    active_by_flasher[flasher] = blind_ev

        for flasher, blind_ev in active_by_flasher.items():
            fside = blind_ev.get('side')
            if not in_scope(flasher, fside, r_num):
                continue
            frow = ensure_player(flasher)
            frow['flash_to_kill_conversions'] += 1
            if flasher == killer:
                frow['self_flash_kill_conversions'] += 1
            else:
                frow['teammate_flash_kill_conversions'] += 1
            flash_conversions.append({
                'round': r_num,
                'kill_tick': ktick,
                'blind_tick': blind_ev['tick'],
                'flasher_id': flasher,
                'flasher_name': names.get(flasher, flasher),
                'killer_id': killer,
                'killer_name': names.get(killer, killer),
                'victim_id': victim,
                'victim_name': names.get(victim, victim),
                'side': fside,
                'self_followup': flasher == killer,
                'blind_seconds': blind_ev.get('blind_seconds'),
                'evidence': evidence_link(
                    r_num, ktick, event_kind='kills', event_id=kill['id'],
                    note=f'{names.get(flasher, flasher)} 致盲助攻/跟进击杀 {names.get(victim, victim)}',
                ),
            })

    # Unused utility died-with ledger
    scoped_deaths = [
        k for k in sorted(match.get('kills', ()), key=lambda e: (e['tick'], e['id']))
        if k['round'] in rounds and k.get('victim_id')
        and in_scope(k['victim_id'], k.get('victim_side') or rounds[k['round']]['players'].get(k['victim_id']), k['round'])
    ]
    unused_events = []
    opening_full_belt = []
    unused_source = grenade_source(match)
    unused_available = unused_source != 'missing'
    unused_note = {
        'demo_record': None,
        'round_purchases_lower_bound': '旧缓存按本回合购买减已投掷估算，换枪、转交、拾取与留存可能影响结果',
        'missing': '旧缓存未采样阵亡时背包与购买记录',
    }[unused_source]
    inventory = grenades_at_death(match, scoped_deaths, unused_source, inc_price)
    for death in scoped_deaths:
        grenades = inventory.get(death['id'])
        if not grenades:
            continue
        lost_val = sum(g['price'] for g in grenades)
        r_num = death['round']
        rnd = rounds[r_num]
        vid = death['victim_id']
        vside = death.get('victim_side') or rnd['players'].get(vid)
        is_opening = death['id'] == rnd.get('opening_kill')
        full_belt = len(grenades) >= 3 or lost_val >= 800
        vrow = ensure_player(vid)
        vrow['deaths_with_utility'] += 1
        vrow['unused_grenades_died_with'] += len(grenades)
        vrow['unused_utility_value_lost'] += lost_val
        if is_opening and full_belt:
            vrow['opening_full_belt_deaths'] += 1

        entry = {
            'round': r_num,
            'tick': death['tick'],
            'kill_id': death['id'],
            'victim_id': vid,
            'victim_name': names.get(vid, vid),
            'victim_side': vside,
            'killer_id': death.get('actor_id'),
            'killer_name': names.get(death.get('actor_id'), death.get('actor_id')),
            'opening_death': is_opening,
            'full_utility_belt': full_belt,
            'grenade_count': len(grenades),
            'grenades': [g['name_zh'] for g in grenades],
            'grenade_items': grenades,
            'approx_value_lost': lost_val,
            'source': unused_source,
            'evidence': evidence_link(
                r_num, death['tick'], event_kind='kills', event_id=death['id'],
                note=f'{names.get(vid, vid)} 阵亡遗留 {len(grenades)} 颗道具（约 ${lost_val}）',
            ),
        }
        unused_events.append(entry)
        if is_opening and full_belt:
            opening_full_belt.append(entry)

    # Smoke timing distribution helper
    def summarize_smoke_times(samples: list[float], pre_cnt: int, post_cnt: int) -> dict:
        buckets = []
        total = len(samples)
        for key, label, lo, hi in SMOKE_BUCKETS:
            cnt = sum(1 for s in samples if lo <= s < hi)
            buckets.append({
                'bucket': key,
                'label_zh': label,
                'count': cnt,
                'share_pct': round(100.0 * cnt / total, 1) if total else None,
            })
        return {
            'total_smokes': total,
            'median_seconds_from_freeze': round(median(samples), 1) if samples else None,
            'pre_plant_smokes': pre_cnt,
            'post_plant_smokes': post_cnt,
            'buckets': buckets,
        }

    smoke_timing = {
        'overall': summarize_smoke_times(
            smoke_timings_all,
            smoke_pre_plant['T'] + smoke_pre_plant['CT'],
            smoke_post_plant['T'] + smoke_post_plant['CT'],
        ),
        'by_side': {
            s: summarize_smoke_times(smoke_timings_by_side[s], smoke_pre_plant[s], smoke_post_plant[s])
            for s in TEAM_SIDES
            if side is None or side == s
        },
    }

    # Finalize player rows
    players_out = []
    for pid, row in p_rows.items():
        if not row['rounds']:
            continue
        ft = row['flashes_thrown']
        ht = row['he_thrown']
        mt = row['fire_thrown']
        players_out.append({
            **row,
            'flash_assists_recorded': row['flash_assists_recorded'] if assists_available else None,
            'enemy_blind_seconds': round(row['enemy_blind_seconds'], 2),
            'avg_enemy_blind_seconds': (
                round(row['enemy_blind_seconds'] / row['enemy_blind_samples'], 2)
                if row['enemy_blind_samples'] else None
            ),
            'enemies_flashed_per_flash': round(row['enemies_flashed'] / ft, 2) if ft else None,
            'effective_enemies_per_flash': round(row['effective_enemy_flashes'] / ft, 2) if ft else None,
            'flash_kill_conversion_per_flash': round(row['flash_to_kill_conversions'] / ft, 2) if ft else None,
            'team_flash_seconds': round(row['team_flash_seconds'], 2),
            'self_flash_seconds': round(row['self_flash_seconds'], 2),
            'he_damage_per_grenade': round(row['he_enemy_hp'] / ht, 1) if ht else None,
            'fire_damage_per_grenade': round(row['fire_enemy_hp'] / mt, 1) if mt else None,
            'fire_denial_seconds': round(row['fire_denial_seconds'], 1),
            'fire_avg_denial_seconds': (
                round(row['fire_denial_seconds'] / row['fire_paired_zones'], 2)
                if row['fire_paired_zones'] else None
            ),
            'smoke_coverage_seconds': round(row['smoke_coverage_seconds'], 1),
            'unused_utility_value_lost': row['unused_utility_value_lost'] if unused_available else None,
        })

    players_out.sort(key=lambda r: (-(r['enemies_flashed'] + r['smokes_thrown']), r['name']))

    # Team aggregate utility summaries
    use_team_keys = bool(lineups) and len(identities) == len(match.get('rounds', ()))
    team_summaries = []
    if use_team_keys:
        for t_id, members in sorted(lineups.items()):
            if team is not None and t_id != team:
                continue
            m_rows = [p for p in players_out if p['id'] in members]
            if not m_rows:
                continue
            ft_sum = sum(p['flashes_thrown'] for p in m_rows)
            ef_sum = sum(p['enemies_flashed'] for p in m_rows)
            eff_sum = sum(p['effective_enemy_flashes'] for p in m_rows)
            ht_sum = sum(p['he_thrown'] for p in m_rows)
            he_hp = sum(p['he_enemy_hp'] for p in m_rows)
            mt_sum = sum(p['fire_thrown'] for p in m_rows)
            fire_hp = sum(p['fire_enemy_hp'] for p in m_rows)
            team_summaries.append({
                'id': t_id,
                'label': f'队伍 {t_id}',
                'flashes_thrown': ft_sum,
                'enemies_flashed': ef_sum,
                'effective_enemy_flashes': eff_sum,
                'enemies_flashed_per_flash': round(ef_sum / ft_sum, 2) if ft_sum else None,
                'flash_to_kill_conversions': sum(p['flash_to_kill_conversions'] for p in m_rows),
                'team_flashes': sum(p['team_flashes'] for p in m_rows),
                'team_flash_seconds': round(sum(p['team_flash_seconds'] for p in m_rows), 2),
                'he_thrown': ht_sum,
                'he_enemy_hp': he_hp,
                'he_damage_per_grenade': round(he_hp / ht_sum, 1) if ht_sum else None,
                'fire_thrown': mt_sum,
                'fire_enemy_hp': fire_hp,
                'fire_damage_per_grenade': round(fire_hp / mt_sum, 1) if mt_sum else None,
                'fire_denial_seconds': round(sum(p['fire_denial_seconds'] for p in m_rows), 1),
                'smokes_thrown': sum(p['smokes_thrown'] for p in m_rows),
                'unused_utility_value_lost': (
                    sum(p['unused_utility_value_lost'] for p in m_rows) if unused_available else None
                ),
                'opening_full_belt_deaths': sum(p['opening_full_belt_deaths'] for p in m_rows),
            })

    return {
        'definition_version': COACH_DEFINITION_VERSION,
        'available': True,
        'degraded_note': unused_note,
        'effective_blind_min_seconds': effective_blind_min,
        'incendiary_unit_price_used': inc_price,
        'players': players_out,
        'teams': team_summaries,
        'flash_conversions': flash_conversions,
        'team_flash_incidents': team_flash_incidents,
        'high_impact_he_events': high_impact_he,
        'unused_utility_deaths': {
            'available': unused_available,
            'source': unused_source,
            'degraded_note': unused_note,
            'total_deaths_with_utility': len(unused_events),
            'total_value_lost': sum(e['approx_value_lost'] for e in unused_events) if unused_available else None,
            'opening_full_belt_deaths': opening_full_belt,
            'events': unused_events,
        },
        'smoke_timing': smoke_timing,
    }
