"""Pro-system CS2 role identification (T-side, CT-side, and overall primary/secondary tendencies)."""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from ..demo import GUNS
from ..effects import flash_end
from ..replay import TICK_RATE, read_frames
from .common import AWP_ITEMS, COACH_DEFINITION_VERSION, RIFLE_OR_AWP_ITEMS, evidence_link, find_trade, player_names, team_context

RIFLE_WEAPONS = {'ak47', 'm4a1', 'm4a1_silencer', 'galilar', 'famas', 'sg556', 'aug'}
SECTOR_CELL_SIZE = 700.0

T_ROLE_LABELS_ZH = {
    'Entry Rifler': '突破步枪手（Entry Rifler）',
    'Trade / Pack Rifler': '二线补枪步枪手（Trade / Pack Rifler）',
    'Lurker': '自由人 / 单摸断后位（Lurker）',
    'Support Rifler': '辅助道具步枪手（Support Rifler）',
    'AWPer': '主狙（AWPer）',
}

CT_ROLE_LABELS_ZH = {
    'Site Anchor': '主点死守位（Site Anchor）',
    'Rotator / Star Rifler': '游走协防步枪手（Rotator / Star Rifler）',
    'CT AWPer': '防守狙（CT AWPer）',
}

ROLE_LABELS_ZH = {
    'Unknown': '证据不足，暂不判定',
    **T_ROLE_LABELS_ZH,
    **CT_ROLE_LABELS_ZH,
}

HONESTY_ROLE_STATEMENT = '由本场行为轨迹归纳的位置倾向，非队内固定编制'


def _clamp01(value: float) -> float:
    return round(min(1.0, max(0.0, value)), 3)


def _valid_xyz(pos) -> bool:
    return (
        isinstance(pos, (list, tuple))
        and len(pos) == 3
        and all(isinstance(v, (int, float)) and math.isfinite(v) for v in pos)
    )


def _shannon_entropy_bits(counts: Counter) -> float | None:
    total = sum(counts.values())
    if total <= 0:
        return None
    entropy = 0.0
    for cnt in counts.values():
        if cnt > 0:
            p = cnt / total
            entropy -= p * math.log2(p)
    return round(entropy, 3)


def _nearest_frame_at_or_before(round_frames: dict[int, list], target_tick: int, max_gap: int = 16):
    if not round_frames:
        return None
    if target_tick in round_frames:
        return round_frames[target_tick]
    candidates = [t for t in round_frames if 0 <= target_tick - t <= max_gap]
    return round_frames[max(candidates)] if candidates else None


def _nearest_frame_near(round_frames: dict[int, list], target_tick: int, max_gap: int = 32):
    if not round_frames:
        return None
    best = min(round_frames, key=lambda t: abs(t - target_tick))
    return round_frames[best] if abs(best - target_tick) <= max_gap else None


def roles_report(match: dict, archive: Path | None = None, *,
                 player: str | None = None, team: str | None = None,
                 include_weaknesses: bool = True, trade_window_seconds: float = 5.0) -> dict:
    rounds = match.get('rounds', ())
    names = player_names(match)
    _, lineups, _ = team_context(match)
    window_ticks = max(1, round(trade_window_seconds * TICK_RATE))
    raw_economy = match.get('economy') if isinstance(match.get('economy'), dict) else {}

    frames = {}
    if archive is not None and rounds:
        frames = read_frames(archive, {r['number']: None for r in rounds})

    enemy_kills_by_round = defaultdict(list)
    for k in sorted(match.get('kills', ()), key=lambda e: (e['tick'], e['id'])):
        if k.get('enemy'):
            enemy_kills_by_round[k['round']].append(k)

    gun_damage_by_round = defaultdict(list)
    for h in sorted(match.get('damage', ()), key=lambda e: (e['tick'], e['id'])):
        if h.get('enemy') and h.get('weapon') in GUNS:
            gun_damage_by_round[h['round']].append(h)

    shots_by_round_player = defaultdict(Counter)
    awp_shot_by_round = {}
    for s in match.get('shots', ()):
        if s.get('actor_id') and s.get('weapon') in GUNS:
            shots_by_round_player[s['round'], s['actor_id']][s['weapon']] += 1
            if s['weapon'] == 'awp':
                awp_shot_by_round.setdefault((s['round'], s['actor_id']), s)

    utility_by_round = defaultdict(list)
    for u in match.get('utility', ()):
        utility_by_round[u['round']].append(u)

    plants_by_round = defaultdict(list)
    for c4 in match.get('c4', ()):
        if c4.get('action') == 'bomb_planted':
            plants_by_round[c4['round']].append(c4)

    acc = {}

    def ensure(pid: str):
        if pid not in acc:
            acc[pid] = {
                'id': pid,
                'name': names.get(pid, pid),
                'rounds': 0,
                't_rounds': 0,
                'ct_rounds': 0,
                'gun_kills': 0,
                't_gun_kills': 0, 'ct_gun_kills': 0, 't_rifle_kills': 0,
                't_gun_shots': 0, 't_rifle_shots': 0, 't_awp_shots': 0,
                't_flash_smoke': 0, 't_flash_setups': 0,
                'rifle_kills': 0,
                'awp_kills': 0,
                't_awp_kills': 0,
                'ct_awp_kills': 0,
                'gun_shots': 0,
                'rifle_shots': 0,
                'awp_shots': 0,
                'awp_rounds': 0,
                't_awp_rounds': 0,
                'ct_awp_rounds': 0,
                'rifle_rounds': 0,
                'opening_kills': 0,
                'opening_deaths': 0,
                't_opening_kills': 0,
                't_opening_deaths': 0,
                'ct_opening_kills': 0,
                'ct_opening_deaths': 0,
                't_first_team_contacts': 0,
                't_second_pack_contacts': 0,
                'trade_kills': set(),
                't_trade_kills': set(),
                't_enemy_deaths': 0,
                't_traded_deaths': 0,
                'bomb_plants': 0,
                'flashes_thrown': 0,
                'smokes_thrown': 0,
                'he_or_fire_thrown': 0,
                't_utility_thrown': 0,
                'flash_setups_or_assists': 0,
                't_contact_centroid_distances': [],
                't_movement_centroid_distances': [],
                't_pack_cohesion_hits': 0,
                't_pack_cohesion_samples': 0,
                'all_centroid_distances': [],
                't_solo_contacts': 0,
                't_sampled_contacts': 0,
                't_contact_times': [],
                'ct_early_20s_sectors': Counter(),
                'ct_early_mid_displacements': [],
                'ct_retake_displacements': [],
                'ct_contact_zones': Counter(),
                'evidence_by_role': defaultdict(list),
            }
        return acc[pid]

    for rnd in rounds:
        r_num = rnd['number']
        roster = rnd.get('players', {})
        r_frames = frames.get(r_num, {})
        r_kills = enemy_kills_by_round[r_num]
        r_dmg = gun_damage_by_round[r_num]
        r_wallets = raw_economy.get(str(r_num), {}) if isinstance(raw_economy, dict) else {}
        live_tick = rnd.get('live_tick')

        for pid, p_side in roster.items():
            st = ensure(pid)
            st['rounds'] += 1
            if p_side == 'T':
                st['t_rounds'] += 1
            elif p_side == 'CT':
                st['ct_rounds'] += 1

            shot_counts = shots_by_round_player.get((r_num, pid), Counter())
            g_shots = sum(shot_counts.values())
            st['gun_shots'] += g_shots
            st['rifle_shots'] += sum(cnt for w_name, cnt in shot_counts.items() if w_name in RIFLE_WEAPONS)
            st['awp_shots'] += shot_counts.get('awp', 0)

            if p_side == 'T':
                st['t_gun_shots'] += g_shots
                st['t_rifle_shots'] += sum(n for key, n in shot_counts.items() if key in RIFLE_WEAPONS)
                st['t_awp_shots'] += shot_counts.get('awp', 0)
            w = r_wallets.get(pid, {}) if isinstance(r_wallets, dict) else {}
            inv = w.get('freeze_inventory') or ()
            held_awp = (
                any(item in AWP_ITEMS for item in inv)
                or w.get('active_weapon') in AWP_ITEMS
                or shot_counts.get('awp', 0) > 0
            )
            held_rifle = (
                not held_awp and (
                    any(item in RIFLE_OR_AWP_ITEMS and item not in AWP_ITEMS for item in inv)
                    or any(w_name in RIFLE_WEAPONS for w_name in shot_counts)
                )
            )
            if held_awp:
                st['awp_rounds'] += 1
                sh = awp_shot_by_round.get((r_num, pid))
                if sh or live_tick is not None:
                    link = (evidence_link(r_num, sh['tick'], event_kind='shots', event_id=sh['id'],
                                          note=f'{p_side} 侧 AWP 开火') if sh else
                            evidence_link(r_num, live_tick, note=f'{p_side} 侧冻结结束时持有 AWP'))
                    st['evidence_by_role']['CT AWPer' if p_side == 'CT' else 'AWPer'].append(link)
                if p_side == 'T':
                    st['t_awp_rounds'] += 1
                elif p_side == 'CT':
                    st['ct_awp_rounds'] += 1
            elif held_rifle:
                st['rifle_rounds'] += 1

        for pl_ev in plants_by_round[r_num]:
            planter = pl_ev.get('actor_id')
            if planter in roster and roster[planter] == 'T':
                ensure(planter)['bomb_plants'] += 1
                ensure(planter)['evidence_by_role']['Support Rifler'].append(
                    evidence_link(r_num, pl_ev['tick'], event_kind='c4', event_id=pl_ev['id'], note='携带并安装 C4')
                )

        # Ordered T contacts in round to identify 1st-in (Entry) and 2nd-in pack follow-up (Trade/Pack Rifler)
        t_contact_seq = []
        seen_t_contact = set()
        for ev in sorted((*r_dmg, *r_kills), key=lambda e: (e['tick'], e['id'])):
            if ev.get('side') == 'T' and ev.get('actor_id') in roster:
                t_pid = ev['actor_id']
                t_pos = ev.get('position')
            elif ev.get('victim_side') == 'T' and ev.get('victim_id') in roster:
                t_pid = ev['victim_id']
                t_pos = ev.get('victim_position')
            else:
                continue
            if t_pid not in seen_t_contact:
                seen_t_contact.add(t_pid)
                t_contact_seq.append((ev['tick'], t_pid, t_pos, ev))
                if live_tick is not None and ev['tick'] >= live_tick:
                    ensure(t_pid)['t_contact_times'].append((ev['tick'] - live_tick) / TICK_RATE)

        if t_contact_seq:
            t1_tick, t1_pid, t1_pos, _ = t_contact_seq[0]
            ensure(t1_pid)['t_first_team_contacts'] += 1
            ensure(t1_pid)['evidence_by_role']['Entry Rifler'].append(
                evidence_link(r_num, t1_tick, note='T 方本回合第一身位首次接敌')
            )
            if len(t_contact_seq) >= 2:
                t2_tick, t2_pid, t2_pos, _ = t_contact_seq[1]
                close_in_time = (t2_tick - t1_tick) <= 5.5 * TICK_RATE
                close_in_space = (
                    _valid_xyz(t1_pos) and _valid_xyz(t2_pos)
                    and math.dist(t1_pos, t2_pos) <= 800.0
                )
                if close_in_time and close_in_space:
                    ensure(t2_pid)['t_second_pack_contacts'] += 1
                    ensure(t2_pid)['evidence_by_role']['Trade / Pack Rifler'].append(
                        evidence_link(r_num, t2_tick, note='紧随第一突破手 5.5s 内第二身位协同接火')
                    )

        first_round_contact_tick = min(
            (*(e['tick'] for e in r_dmg), *(e['tick'] for e in r_kills), rnd['end_tick'])
        )

        # Sample replay trajectories:
        # 1) T-side default/approach movement centroid distance & pack cohesion (8s..24s post-freeze)
        # 2) CT-side opening-20s defensive sector cell (for Shannon entropy) & pre-contact displacement
        # 3) CT-side retake displacement after bomb plant
        if live_tick is not None and r_frames:
            for offset_s in (10, 15, 20):
                probe_t = live_tick + offset_s * TICK_RATE
                if probe_t > min(first_round_contact_tick + 2 * TICK_RATE, rnd['end_tick']):
                    break
                f_probe = _nearest_frame_near(r_frames, probe_t, max_gap=20)
                if not f_probe:
                    continue
                t_alive_pts = {
                    s[0]: s[3:6] for s in f_probe
                    if s[1] == 'T' and s[2] and s[0] in roster and _valid_xyz(s[3:6])
                }
                if len(t_alive_pts) >= 3:
                    for pid, pt in t_alive_pts.items():
                        others = [op for oid, op in t_alive_pts.items() if oid != pid]
                        cx = sum(p[0] for p in others) / len(others)
                        cy = sum(p[1] for p in others) / len(others)
                        cz = sum(p[2] for p in others) / len(others)
                        c_dist = math.dist(pt, (cx, cy, cz))
                        nearest_mate = min(math.dist(pt, p) for p in others)
                        pst = ensure(pid)
                        pst['t_movement_centroid_distances'].append(c_dist)
                        pst['t_pack_cohesion_samples'] += 1
                        if nearest_mate >= 750.0 and c_dist >= 920.0:
                            pst['evidence_by_role']['Lurker'].append(evidence_link(
                                r_num, min(r_frames, key=lambda t: abs(t - probe_t)),
                                note=f'T 侧行进时距最近队友 {round(nearest_mate)} 单位'))
                        if nearest_mate <= 600.0:
                            pst['t_pack_cohesion_hits'] += 1

                if offset_s == 15:
                    for s in f_probe:
                        if s[1] == 'CT' and s[2] and s[0] in roster and _valid_xyz(s[3:6]):
                            sector = (round(s[3] / SECTOR_CELL_SIZE), round(s[4] / SECTOR_CELL_SIZE))
                            ensure(s[0])['ct_early_20s_sectors'][sector] += 1

            # CT opening setup (10s) -> mid/pre-contact (up to 26s) displacement
            setup_tick = live_tick + 10 * TICK_RATE
            probe_tick = min(first_round_contact_tick, live_tick + 26 * TICK_RATE)
            if probe_tick - setup_tick >= 5 * TICK_RATE:
                f_start = _nearest_frame_near(r_frames, setup_tick, max_gap=24)
                f_mid = _nearest_frame_near(r_frames, probe_tick, max_gap=24)
                if f_start and f_mid:
                    pos_start = {s[0]: s[3:6] for s in f_start if s[1] == 'CT' and s[2] and _valid_xyz(s[3:6])}
                    pos_mid = {s[0]: s[3:6] for s in f_mid if s[1] == 'CT' and s[2] and _valid_xyz(s[3:6])}
                    for pid in pos_start.keys() & pos_mid.keys():
                        if pid in roster and roster[pid] == 'CT':
                            disp = math.hypot(pos_mid[pid][0] - pos_start[pid][0], pos_mid[pid][1] - pos_start[pid][1])
                            ensure(pid)['ct_early_mid_displacements'].append(disp)
                            if disp <= 360:
                                ensure(pid)['evidence_by_role']['Site Anchor'].append(
                                    evidence_link(r_num, probe_tick, note=f'CT 开局驻守防区位移仅 {round(disp)} 单位')
                                )
                            elif disp >= 700:
                                ensure(pid)['evidence_by_role']['Rotator / Star Rifler'].append(
                                    evidence_link(r_num, probe_tick, note=f'CT 前中期跨区协防机动位移 {round(disp)} 单位')
                                )

            # CT retake displacement after bomb plant
            if plants_by_round[r_num]:
                p_tick = plants_by_round[r_num][0]['tick']
                f_plant = _nearest_frame_near(r_frames, p_tick, max_gap=24)
                f_end = _nearest_frame_near(r_frames, rnd['end_tick'], max_gap=24)
                if f_plant and f_end:
                    p_pos = {s[0]: s[3:6] for s in f_plant if s[1] == 'CT' and s[2] and _valid_xyz(s[3:6])}
                    e_pos = {s[0]: s[3:6] for s in f_end if s[1] == 'CT' and s[2] and _valid_xyz(s[3:6])}
                    for pid in p_pos.keys() & e_pos.keys():
                        if pid in roster and roster[pid] == 'CT':
                            r_disp = math.hypot(e_pos[pid][0] - p_pos[pid][0], e_pos[pid][1] - p_pos[pid][1])
                            ensure(pid)['ct_retake_displacements'].append(r_disp)

        # Utility & blinds
        blinds_by_victim = defaultdict(list)
        for u in utility_by_round[r_num]:
            uid = u.get('actor_id')
            if uid in roster:
                ust = ensure(uid)
                if u.get('action') == 'throw':
                    if roster[uid] == 'T':
                        ust['t_utility_thrown'] += 1
                        if u.get('type') in ('flashbang', 'smokegrenade'):
                            ust['t_flash_smoke'] += 1
                            ust['evidence_by_role']['Support Rifler'].append(
                                evidence_link(r_num, u['tick'], event_kind='utility', event_id=u['id'],
                                              note='T 侧投掷闪光弹或烟雾弹'))
                    if u.get('type') == 'flashbang':
                        ust['flashes_thrown'] += 1
                    elif u.get('type') == 'smokegrenade':
                        ust['smokes_thrown'] += 1
                    elif u.get('type') in ('hegrenade', 'fire'):
                        ust['he_or_fire_thrown'] += 1
                elif u.get('action') == 'blind' and u.get('relationship') == 'enemy' and u.get('victim_id'):
                    end_t = flash_end(u)
                    if end_t is not None:
                        blinds_by_victim[u['victim_id']].append((u, end_t))

        opening_id = rnd.get('opening_kill')
        if opening_id is None and r_kills:
            opening_id = r_kills[0]['id']

        for k in r_kills:
            ktick = k['tick']
            killer, kside = k.get('actor_id'), k.get('side')
            victim, vside = k.get('victim_id'), k.get('victim_side')
            assister, aside = k.get('assister_id'), k.get('assister_side')
            is_open = (k['id'] == opening_id)

            if killer in roster:
                kst = ensure(killer)
                if k.get('weapon') in GUNS:
                    kst['gun_kills'] += 1
                    if kside in ('T', 'CT'):
                        kst['t_gun_kills' if kside == 'T' else 'ct_gun_kills'] += 1
                if k.get('weapon') in RIFLE_WEAPONS:
                    kst['rifle_kills'] += 1
                    if kside == 'T':
                        kst['t_rifle_kills'] += 1
                if k.get('weapon') == 'awp':
                    kst['awp_kills'] += 1
                    if kside == 'T':
                        kst['t_awp_kills'] += 1
                        kst['evidence_by_role']['AWPer'].append(
                            evidence_link(r_num, ktick, event_kind='kills', event_id=k['id'], note='T 侧 AWP 狙杀')
                        )
                    elif kside == 'CT':
                        kst['ct_awp_kills'] += 1
                        kst['evidence_by_role']['CT AWPer'].append(
                            evidence_link(r_num, ktick, event_kind='kills', event_id=k['id'], note='CT 侧防守狙击杀')
                        )
                if is_open:
                    kst['opening_kills'] += 1
                    if kside == 'T':
                        kst['t_opening_kills'] += 1
                    elif kside == 'CT':
                        kst['ct_opening_kills'] += 1
                if kside == 'CT' and k.get('attacker_place'):
                    kst['ct_contact_zones'][k['attacker_place']] += 1

            if victim in roster:
                vst = ensure(victim)
                if vside == 'T':
                    vst['t_enemy_deaths'] += 1
                if is_open:
                    vst['opening_deaths'] += 1
                    if vside == 'T':
                        vst['t_opening_deaths'] += 1
                    elif vside == 'CT':
                        vst['ct_opening_deaths'] += 1
                if vside == 'CT' and k.get('victim_place'):
                    vst['ct_contact_zones'][k['victim_place']] += 1

            if assister in roster and assister != killer and aside == kside and k.get('flash_assist') is True:
                ast = ensure(assister)
                ast['flash_setups_or_assists'] += 1
                if kside == 'T':
                    ast['t_flash_setups'] += 1
                    ast['evidence_by_role']['Support Rifler'].append(
                        evidence_link(r_num, ktick, event_kind='kills', event_id=k['id'], note='T 侧闪光助攻队友击杀')
                    )
            else:
                for b_ev, b_end in reversed(blinds_by_victim.get(victim, ())):
                    fid = b_ev.get('actor_id')
                    if fid in roster and fid != killer and b_ev.get('side') == kside and b_ev['tick'] <= ktick < b_end:
                        fst = ensure(fid)
                        fst['flash_setups_or_assists'] += 1
                        if kside == 'T':
                            fst['t_flash_setups'] += 1
                            fst['evidence_by_role']['Support Rifler'].append(
                                evidence_link(r_num, ktick, event_kind='kills', event_id=k['id'], note='T 侧闪光致盲窗口掩护击杀')
                            )
                        break

            trade_ev = find_trade(k, r_kills, window_ticks)
            if trade_ev and trade_ev['actor_id'] in roster:
                if victim in roster and vside == 'T':
                    ensure(victim)['t_traded_deaths'] += 1
                tst = ensure(trade_ev['actor_id'])
                tst['trade_kills'].add(trade_ev['id'])
                if trade_ev['side'] == 'T':
                    tst['t_trade_kills'].add(trade_ev['id'])
                    tst['evidence_by_role']['Trade / Pack Rifler'].append(
                        evidence_link(r_num, trade_ev['tick'], event_kind='kills', event_id=trade_ev['id'],
                                      note=f'{trade_window_seconds}s 内跟进补枪击杀')
                    )

            # Team centroid distance at contact
            snap = _nearest_frame_at_or_before(r_frames, ktick, max_gap=16)
            if snap:
                for subj_id, subj_side, subj_pos in (
                    (killer, kside, k.get('position')),
                    (victim, vside, k.get('victim_position')),
                ):
                    if subj_id not in roster or not _valid_xyz(subj_pos):
                        continue
                    mates = [
                        s[3:6] for s in snap
                        if s[1] == subj_side and s[0] != subj_id and s[2] and _valid_xyz(s[3:6])
                    ]
                    if len(mates) >= 2:
                        cx = sum(p[0] for p in mates) / len(mates)
                        cy = sum(p[1] for p in mates) / len(mates)
                        cz = sum(p[2] for p in mates) / len(mates)
                        c_dist = math.dist(subj_pos, (cx, cy, cz))
                        nearest_d = min(math.dist(subj_pos, p) for p in mates)
                        pst = ensure(subj_id)
                        pst['all_centroid_distances'].append(c_dist)
                        if subj_side == 'T':
                            pst['t_contact_centroid_distances'].append(c_dist)
                            pst['t_sampled_contacts'] += 1
                            if nearest_d >= 750.0 and c_dist >= 920.0:
                                pst['t_solo_contacts'] += 1
                                pst['evidence_by_role']['Lurker'].append(
                                    evidence_link(
                                        r_num, ktick, event_kind='kills', event_id=k['id'],
                                        note=f'T 侧远端单摸交火（距大部队质心 {round(c_dist)} 单位）',
                                    )
                                )

    allowed_players = set(lineups.get(team, ())) if team is not None else None

    # Optional position-specific weakness diagnosis lookup
    weaknesses_by_pid = {}
    profiles = []

    for pid, st in acc.items():
        if not st['rounds']:
            continue
        if player is not None and pid != player:
            continue
        if allowed_players is not None and pid not in allowed_players:
            continue

        r_cnt = st['rounds']
        t_cnt = st['t_rounds']
        ct_cnt = st['ct_rounds']

        open_rate = (st['opening_kills'] + st['opening_deaths']) / r_cnt
        t_open_rate = (st['t_opening_kills'] + st['t_opening_deaths']) / t_cnt if t_cnt else None
        t_first_rate = st['t_first_team_contacts'] / t_cnt if t_cnt else None
        t_second_rate = st['t_second_pack_contacts'] / t_cnt if t_cnt else None
        ct_open_rate = (st['ct_opening_kills'] + st['ct_opening_deaths']) / ct_cnt if ct_cnt else None

        rifle_kill_share = st['rifle_kills'] / st['gun_kills'] if st['gun_kills'] else 0.0
        rifle_shot_share = st['rifle_shots'] / st['gun_shots'] if st['gun_shots'] else 0.0
        awp_kill_share = st['awp_kills'] / st['gun_kills'] if st['gun_kills'] else 0.0
        awp_shot_share = st['awp_shots'] / st['gun_shots'] if st['gun_shots'] else 0.0
        awp_round_share = st['awp_rounds'] / r_cnt
        t_awp_round_share = st['t_awp_rounds'] / t_cnt if t_cnt else 0.0
        ct_awp_round_share = st['ct_awp_rounds'] / ct_cnt if ct_cnt else 0.0

        trade_kill_rate = len(st['trade_kills']) / r_cnt
        t_trade_rate = len(st['t_trade_kills']) / t_cnt if t_cnt else 0.0
        t_traded_death_pct = (100.0 * st['t_traded_deaths'] / st['t_enemy_deaths']) if st['t_enemy_deaths'] else None

        flash_smoke_per_round = (st['flashes_thrown'] + st['smokes_thrown']) / r_cnt
        total_util_per_round = (st['flashes_thrown'] + st['smokes_thrown'] + st['he_or_fire_thrown']) / r_cnt
        flash_assist_rate = st['flash_setups_or_assists'] / r_cnt
        plant_rate = st['bomb_plants'] / t_cnt if t_cnt else 0.0

        t_contact_centroid_med = median(st['t_contact_centroid_distances']) if st['t_contact_centroid_distances'] else None
        t_move_centroid_med = median(st['t_movement_centroid_distances']) if st['t_movement_centroid_distances'] else None
        t_solo_rate = st['t_solo_contacts'] / st['t_sampled_contacts'] if st['t_sampled_contacts'] else None
        t_pack_cohesion = (
            st['t_pack_cohesion_hits'] / st['t_pack_cohesion_samples']
            if st['t_pack_cohesion_samples'] else None
        )
        t_contact_time_med = median(st['t_contact_times']) if st['t_contact_times'] else None

        ct_disp_med = median(st['ct_early_mid_displacements']) if st['ct_early_mid_displacements'] else None
        ct_retake_disp_med = median(st['ct_retake_displacements']) if st['ct_retake_displacements'] else None
        ct_sector_entropy = _shannon_entropy_bits(st['ct_early_20s_sectors'])
        ct_named_zone_entropy = _shannon_entropy_bits(st['ct_contact_zones'])
        ct_zone_entropy = ct_sector_entropy if ct_sector_entropy is not None else ct_named_zone_entropy

        ct_zone_total = sum(st['ct_contact_zones'].values())
        ct_top_zone, ct_top_zone_cnt = (
            st['ct_contact_zones'].most_common(1)[0] if ct_zone_total else (None, 0)
        )
        ct_zone_concentration = (ct_top_zone_cnt / ct_zone_total) if ct_zone_total >= 2 else None

        # Scores use only the observed side. Combined shares below remain descriptive.
        t_awp_kill_share = st['t_awp_kills'] / max(st['t_gun_kills'], 1)
        t_awp_shot_share = st['t_awp_shots'] / max(st['t_gun_shots'], 1)
        t_rifle_share = max(st['t_rifle_kills'] / max(st['t_gun_kills'], 1),
                            st['t_rifle_shots'] / max(st['t_gun_shots'], 1))
        non_awp_factor = 0.55 if t_awp_kill_share >= 0.50 or t_awp_round_share >= 0.45 else 1.0

        # --- T-SIDE PRO ROLES (5 classes) ---
        # 1) Entry Rifler (突破步枪手)
        entry_raw = (
            0.50 * min(1.0, (t_open_rate if t_open_rate is not None else open_rate) / 0.36)
            + 0.38 * min(1.0, (t_first_rate if t_first_rate is not None else open_rate) / 0.34)
            + 0.12 * min(1.0, t_rifle_share / 0.75)
        ) * non_awp_factor
        if t_solo_rate is not None and t_solo_rate >= 0.65 and (t_contact_centroid_med or 0) >= 1200:
            entry_raw *= 0.75  # Distinguish extremity solo lurker from pack entry rifler
        t_entry_score = _clamp01(entry_raw)

        # 2) Trade / Pack Rifler (二线补枪步枪手)
        cohesion_val = t_pack_cohesion if t_pack_cohesion is not None else (
            0.75 if (t_contact_centroid_med is not None and t_contact_centroid_med <= 650) else 0.0
        )
        trade_pack_raw = (
            0.38 * min(1.0, t_trade_rate / 0.22)
            + 0.27 * min(1.0, (t_second_rate or 0.0) / 0.28)
            + 0.20 * cohesion_val
            + 0.15 * min(1.0, t_rifle_share / 0.75)
        ) * non_awp_factor
        t_trade_pack_score = _clamp01(trade_pack_raw)

        # 3) Lurker (自由人 / 单摸断后位)
        eff_t_centroid = (
            max(t_contact_centroid_med or 0.0, (t_move_centroid_med or 0.0) * 0.95)
            if (t_contact_centroid_med is not None or t_move_centroid_med is not None)
            else None
        )
        if eff_t_centroid is not None:
            dist_comp = min(1.0, max(0.0, (eff_t_centroid - 550.0) / 800.0))
            solo_comp = min(1.0, (t_solo_rate or 0.0) / 0.50) if t_solo_rate is not None else dist_comp * 0.7
            late_comp = min(1.0, max(0.0, ((t_contact_time_med or 25.0) - 20.0) / 30.0))
            t_lurk_score = _clamp01((0.50 * dist_comp + 0.35 * solo_comp + 0.15 * late_comp) * non_awp_factor)
        else:
            t_lurk_score = 0.0

        # 4) Support Rifler (辅助道具步枪手)
        t_support_score = _clamp01((
            0.45 * min(1.0, st['t_flash_smoke'] / max(t_cnt, 1) / 1.50)
            + 0.30 * min(1.0, st['t_flash_setups'] / max(t_cnt, 1) / 0.25)
            + 0.15 * min(1.0, st['t_utility_thrown'] / max(t_cnt, 1) / 2.20)
            + 0.10 * min(1.0, plant_rate / 0.25)
        ) * (0.75 if t_awp_round_share >= 0.5 else 1.0))

        # 5) AWPer (主狙)
        t_awp_score = _clamp01(
            0.45 * min(1.0, t_awp_kill_share / 0.42)
            + 0.35 * min(1.0, t_awp_round_share / 0.38)
            + 0.20 * min(1.0, t_awp_shot_share / 0.35)
        )

        t_scores = {
            'Entry Rifler': t_entry_score,
            'Trade / Pack Rifler': t_trade_pack_score,
            'Lurker': t_lurk_score,
            'Support Rifler': t_support_score,
            'AWPer': t_awp_score,
        }

        # --- CT-SIDE PRO ROLES (3 classes) ---
        ct_awp_kill_share = st['ct_awp_kills'] / max(1, st['ct_gun_kills'])
        ct_awp_score = _clamp01(
            0.55 * min(1.0, ct_awp_round_share / 0.35)
            + 0.45 * min(1.0, ct_awp_kill_share / 0.38)
        ) if ct_cnt else 0.0
        ct_non_awp = 0.45 if ct_awp_round_share >= 0.40 else 1.0

        if ct_cnt == 0:
            ct_anchor_score = 0.0
            ct_rotator_score = 0.0
        else:
            # Site Anchor: low early displacement + low opening-20s sector entropy + low early opening gambits
            disp_stationary = (
                max(0.0, 1.0 - max(0.0, ct_disp_med - 220.0) / 680.0)
                if ct_disp_med is not None else 0.5
            )
            entropy_stationary = (
                max(0.0, 1.0 - max(0.0, ct_zone_entropy - 0.55) / 1.45)
                if ct_zone_entropy is not None
                else (ct_zone_concentration if ct_zone_concentration is not None else 0.5)
            )
            passive_hold = max(0.0, 1.0 - (ct_open_rate or 0.0) / 0.45)
            ct_anchor_score = _clamp01((0.45 * disp_stationary + 0.35 * entropy_stationary + 0.20 * passive_hold) * ct_non_awp)

            # Rotator / Star Rifler: higher pre-contact mobility + higher sector entropy + active opening/mid presence
            disp_mobile = (
                min(1.0, max(0.0, (ct_disp_med - 320.0) / 620.0))
                if ct_disp_med is not None else 0.35
            )
            entropy_mobile = (
                min(1.0, max(0.0, (ct_zone_entropy - 0.65) / 1.35))
                if ct_zone_entropy is not None
                else (min(1.0, max(0, len(st['ct_contact_zones']) - 1) / 3.0) if ct_zone_total >= 2 else 0.35)
            )
            active_ct = min(1.0, (ct_open_rate or 0.0) / 0.32)
            ct_rotator_score = _clamp01((0.45 * disp_mobile + 0.30 * entropy_mobile + 0.25 * active_ct) * ct_non_awp)

        if not st['ct_early_mid_displacements'] and sum(st['ct_early_20s_sectors'].values()) < 2 and ct_zone_total < 2:
            ct_anchor_score = ct_rotator_score = 0.0
        ct_scores = {
            'Site Anchor': ct_anchor_score,
            'Rotator / Star Rifler': ct_rotator_score,
            'CT AWPer': ct_awp_score,
        }

        # Combined Overall Pro Role Leaderboard (weighted by T/CT round share so partial-half demos stay faithful)
        t_weight = (t_cnt / r_cnt) if t_cnt else 0.0
        ct_weight = (ct_cnt / r_cnt) if ct_cnt else 0.0
        combined_awp = _clamp01(t_weight * t_awp_score + ct_weight * ct_awp_score)
        overall_scores = {
            'Entry Rifler': round(t_entry_score * (0.65 + 0.35 * t_weight), 3) if t_cnt else 0.0,
            'Trade / Pack Rifler': round(t_trade_pack_score * (0.65 + 0.35 * t_weight), 3) if t_cnt else 0.0,
            'Lurker': round(t_lurk_score * (0.65 + 0.35 * t_weight), 3) if t_cnt else 0.0,
            'Support Rifler': round(t_support_score * (0.75 + 0.25 * t_weight), 3),
            'AWPer': combined_awp,
            'Site Anchor': round(ct_anchor_score * (0.65 + 0.35 * ct_weight), 3) if ct_cnt else 0.0,
            'Rotator / Star Rifler': round(ct_rotator_score * (0.65 + 0.35 * ct_weight), 3) if ct_cnt else 0.0,
        }

        if max(overall_scores.values()) < 0.20:
            overall_scores = {'Unknown': 0.0}
        ranked_overall = sorted(overall_scores.items(), key=lambda kv: (-kv[1], kv[0]))
        top_role, top_score = ranked_overall[0]
        sec_role, sec_score = ranked_overall[1] if len(ranked_overall) > 1 and ranked_overall[1][1] > 0 else ('Unknown', 0.0)

        t_ranked = sorted(t_scores.items(), key=lambda kv: (-kv[1], kv[0]))
        ct_ranked = sorted(ct_scores.items(), key=lambda kv: (-kv[1], kv[0]))

        has_spatial = bool(st['all_centroid_distances'] or st['ct_early_mid_displacements'])
        score_gap = top_score - sec_score
        if r_cnt >= 14 and top_score >= 0.50 and score_gap >= 0.10 and (has_spatial or top_role in ('AWPer', 'Entry Rifler', 'Support Rifler')):
            confidence = 'high'
        elif r_cnt >= 6 and top_score >= 0.32:
            confidence = 'medium'
        else:
            confidence = 'low'

        alt_reasons = [HONESTY_ROLE_STATEMENT]
        if r_cnt < 15:
            alt_reasons.append(f'本场有效样本为 {r_cnt} 回合（T:{t_cnt} / CT:{ct_cnt}），小样本易受出生点与强起局枪械分配影响')
        if top_role == 'AWPer':
            alt_reasons.append('可能含保枪留存或队友掉落转交的狙击枪回合，未必是固定专职主狙')
        elif top_role == 'Entry Rifler':
            alt_reasons.append('高频首接火也可能是敌方前顶反清导致的被动接战，不全是主动突破指令')
        elif top_role == 'Trade / Pack Rifler':
            alt_reasons.append('大部队抱团爆弹战术下多名步枪手均会呈现近质心与高频补枪特征')
        elif top_role == 'Lurker':
            alt_reasons.append('远端站位也可能是执行默认控图、断后防前压或残局保枪，未必是专职自由人编制')
        elif top_role == 'Support Rifler':
            alt_reasons.append('高闪烟投掷密度常与特定地图控图点位绑定，主力步枪手在默认阶段同样会承担道具职责')
        elif top_role in ('Site Anchor', 'Rotator / Star Rifler'):
            if not st['ct_early_mid_displacements']:
                alt_reasons.append('缺少逐帧回放采样时，CT 主点/协防倾向仅由交火地名熵值近似估计')
            else:
                alt_reasons.append('CT 位移与防区熵值受对手主攻方向影响显著：敌方若连续打另一区，主点人也会高频跑动回防')

        ev_list = st['evidence_by_role'].get(top_role, [])[:4]
        if top_role == 'AWPer':
            ev_list = (ev_list[:2] + st['evidence_by_role'].get('CT AWPer', [])[:2]) or ev_list
        if not ev_list or len({ev['round'] for ev in ev_list}) < 2:
            confidence = 'low'
        if top_role == 'Unknown':
            alt_reasons.append('缺少稳定的交火、道具或站位样本，暂不分配位置')
        p_team = next((tid for tid, members in lineups.items() if pid in members), None)
        t_primary = (
            {
                'role': t_ranked[0][0],
                'role_zh': T_ROLE_LABELS_ZH[t_ranked[0][0]],
                'score': t_ranked[0][1],
                'secondary_role': t_ranked[1][0],
                'secondary_role_zh': T_ROLE_LABELS_ZH[t_ranked[1][0]],
                'secondary_score': t_ranked[1][1],
                'sample_rounds_n': t_cnt,
                'scores': t_scores,
                'supporting_evidence': st['evidence_by_role'].get(t_ranked[0][0], [])[:4],
            }
            if t_cnt and t_ranked[0][1] >= 0.20 else None
        )
        ct_primary = (
            {
                'role': ct_ranked[0][0],
                'role_zh': CT_ROLE_LABELS_ZH[ct_ranked[0][0]],
                'score': ct_ranked[0][1],
                'secondary_role': ct_ranked[1][0],
                'secondary_role_zh': CT_ROLE_LABELS_ZH[ct_ranked[1][0]],
                'secondary_score': ct_ranked[1][1],
                'sample_rounds_n': ct_cnt,
                'scores': ct_scores,
                'supporting_evidence': st['evidence_by_role'].get(ct_ranked[0][0], [])[:4],
            }
            if ct_cnt and ct_ranked[0][1] >= 0.20 else None
        )

        for tendency in (t_primary, ct_primary):
            if tendency:
                samples = len({ev['round'] for ev in tendency['supporting_evidence']})
                tendency['confidence'] = 'low' if samples < 2 or tendency['sample_rounds_n'] < 6 else 'medium'
                tendency['alternative_explanation'] = HONESTY_ROLE_STATEMENT + '，出生点、经济与队友换枪都会改变单局分工。'
                if not tendency['secondary_score']:
                    tendency.update(secondary_role=None, secondary_role_zh=None)

        profiles.append({
            'player_id': pid,
            'player_name': st['name'],
            'team': p_team,
            'sample_rounds_n': r_cnt,
            'evidence_layer': 'tactical_inference',
            'honesty_statement': HONESTY_ROLE_STATEMENT,
            'framing_note': HONESTY_ROLE_STATEMENT,
            'primary_tendency': {
                'role': top_role,
                'role_zh': ROLE_LABELS_ZH[top_role],
                'score': top_score,
                'confidence': confidence,
                'sample_rounds_n': r_cnt,
            },
            'secondary_tendency': {
                'role': sec_role,
                'role_zh': ROLE_LABELS_ZH[sec_role],
                'score': sec_score,
            },
            't_role': t_primary,
            'ct_role': ct_primary,
            'side_tendencies': {
                'T': {'role': t_primary['role'], 'role_zh': t_primary['role_zh'], 'score': t_primary['score']} if t_primary else None,
                'CT': {'role': ct_primary['role'], 'role_zh': ct_primary['role_zh'], 'score': ct_primary['score']} if ct_primary else None,
            },
            'role_scores': overall_scores,
            'feature_breakdown': {
                'rounds': r_cnt,
                't_rounds': t_cnt,
                'ct_rounds': ct_cnt,
                'opening_engagement_rate': round(open_rate, 3),
                't_opening_engagement_rate': round(t_open_rate, 3) if t_open_rate is not None else None,
                't_first_team_contact_rate': round(t_first_rate, 3) if t_first_rate is not None else None,
                't_second_pack_contact_rate': round(t_second_rate, 3) if t_second_rate is not None else None,
                'ct_opening_engagement_rate': round(ct_open_rate, 3) if ct_open_rate is not None else None,
                'rifle_kill_share': round(rifle_kill_share, 3) if st['gun_kills'] else None,
                'rifle_shot_share': round(rifle_shot_share, 3) if st['gun_shots'] else None,
                'awp_rounds': st['awp_rounds'],
                'awp_kills': st['awp_kills'],
                't_gun_kills': st['t_gun_kills'],
                'ct_gun_kills': st['ct_gun_kills'],
                't_awp_kill_share': round(t_awp_kill_share, 3) if st['t_gun_kills'] else None,
                'ct_awp_kill_share': round(ct_awp_kill_share, 3) if st['ct_gun_kills'] else None,
                't_flash_smoke_per_round': round(st['t_flash_smoke'] / t_cnt, 2) if t_cnt and 'utility' in match else None,
                'awp_kill_share': round(awp_kill_share, 3) if st['gun_kills'] else None,
                'awp_shot_share': round(awp_shot_share, 3) if st['gun_shots'] else None,
                'awp_round_share': round(awp_round_share, 3),
                't_awp_round_share': round(t_awp_round_share, 3) if t_cnt else None,
                'ct_awp_round_share': round(ct_awp_round_share, 3) if ct_cnt else None,
                'trade_kill_rate': round(trade_kill_rate, 3),
                't_trade_kill_rate': round(t_trade_rate, 3) if t_cnt else None,
                't_traded_death_pct': round(t_traded_death_pct, 1) if t_traded_death_pct is not None else None,
                'flashes_and_smokes_per_round': round(flash_smoke_per_round, 2) if 'utility' in match else None,
                'total_utility_throws_per_round': round(total_util_per_round, 2) if 'utility' in match else None,
                'flash_assists_and_setups_per_round': round(flash_assist_rate, 2) if 'utility' in match else None,
                't_bomb_plant_rate': round(plant_rate, 3) if t_cnt else None,
                't_movement_centroid_distance_median': round(t_move_centroid_med, 1) if t_move_centroid_med is not None else None,
                't_contact_centroid_distance_median': round(t_contact_centroid_med, 1) if t_contact_centroid_med is not None else None,
                't_centroid_distance_at_contact_median': round(t_contact_centroid_med, 1) if t_contact_centroid_med is not None else None,
                't_pack_cohesion_rate': round(t_pack_cohesion, 3) if t_pack_cohesion is not None else None,
                't_solo_contact_rate': round(t_solo_rate, 3) if t_solo_rate is not None else None,
                't_sampled_contacts': st['t_sampled_contacts'],
                'ct_early_20s_zone_entropy_bits': ct_zone_entropy,
                'ct_early_mid_displacement_median': round(ct_disp_med, 1) if ct_disp_med is not None else None,
                'ct_retake_displacement_median': round(ct_retake_disp_med, 1) if ct_retake_disp_med is not None else None,
                'ct_displacement_samples': len(st['ct_early_mid_displacements']),
                'ct_primary_contact_zone': ct_top_zone,
                'ct_zone_concentration': round(ct_zone_concentration, 3) if ct_zone_concentration is not None else None,
            },
            'supporting_evidence': ev_list,
            'alternative_explanation': '；'.join(alt_reasons) + '。',
        })

    if include_weaknesses and profiles:
        from .player_diagnosis import diagnose_players_by_role

        from .duels import duels_report
        duels = duels_report(match, archive, trade_window_seconds=trade_window_seconds)
        weaknesses_by_pid = diagnose_players_by_role(match, profiles, archive=archive, duels=duels)
        for prof in profiles:
            prof['position_weaknesses'] = weaknesses_by_pid.get(prof['player_id'], [])

    profiles.sort(key=lambda p: (p['team'] or 'Z', -p['primary_tendency']['score'], p['player_name']))
    return {
        'definition_version': COACH_DEFINITION_VERSION,
        'evidence_layer': 'tactical_inference',
        'spatial_sampling_available': any(frames.values()),
        'trade_window_seconds': trade_window_seconds,
        'honesty_statement': HONESTY_ROLE_STATEMENT,
        'framing_disclaimer': f'{HONESTY_ROLE_STATEMENT}；不预设队内语音指挥（IGL）或场外固定分工。',
        'players': profiles,
    }
