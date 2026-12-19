"""Map-specific player position roles (CT defense zones & T attack routes) and route-related tactical diagnostics.

Addresses per-player behavioral profiling grounded in map geography:
- Assigns pro-style roles (`突破步枪手`, `自由人/摸排位`, `跟进补枪步枪手`, `道具辅助步枪手`, `主狙游走位`,
  `死守主点人`, `协防转点步枪手`, `前顶争抢手`) paired with concrete map-specific zone/route titles
  (e.g. Mirage `拱门/连接协防转点人`、`下水道/B 二楼自由人摸排`, Inferno `香蕉道争夺手`、`大坑/A 二楼死守主点人`).
- Diagnoses map-route-specific shortcomings with `[第 R 回合 · tick T (+Xs)]` Demo-record evidence
  and explicit `alternative_hypothesis` (never inventing comms or judging solely by round outcome).
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from statistics import median

from ..combat import TRADE_SECONDS
from ..demo import GUNS
from ..effects import active_smokes
from ..replay import TICK_RATE
from .classify import FORWARD_ZONES_BY_MAP
from .control import nearest_frame
from .kb import load_map_geometry, normalize_map_name
from .zones import _valid_xyz, lookup_zone

AWP_WEAPONS = frozenset({'awp', 'weapon_awp'})
TRADE_TICKS = TRADE_SECONDS * TICK_RATE
FLASH_COVER_TICKS = int(3.5 * TICK_RATE)

# Map-specific CT defense position titles keyed by (map_name, primary_zone_or_area).
MAP_CT_POSITION_TITLES: dict[str, list[tuple[set[str], str, str]]] = {
    'de_mirage': [
        ({'SnipersNest'}, '中窗/中路架点位', 'star_rotator'),
        ({'Connector', 'Jungle', 'Stairs'}, '拱门/连接协防转点人', 'star_rotator'),
        ({'Catwalk', 'Ladder'}, 'B 小道/梯子间协防位', 'star_rotator'),
        ({'BombsiteB', 'Shop', 'Bench', 'DefaultB', 'Truck', 'Apartments'}, 'B 区二楼/超市死守主点人', 'site_anchor'),
        ({'BombsiteA', 'CTSpawn', 'Ticket', 'Firebox', 'DefaultA', 'Tetris', 'Scaffolding'}, 'A 区主点/警家重防步枪手', 'site_anchor'),
    ],
    'de_inferno': [
        ({'Banana', 'Car', 'Sandbags'}, '香蕉道争夺/反清手', 'aggressive_space_taker'),
        ({'BombsiteB', 'Ruins', 'Coffins', 'Dark', 'Newbox', 'FirstOranges'}, 'B 区棺材/死角主点人', 'site_anchor'),
        ({'Arch', 'Library', 'TopofMid', 'Middle'}, '拱门/书房机动协防位', 'star_rotator'),
        ({'Apartments', 'Balcony', 'Boiler'}, 'A 二楼/阳台近点卡点人', 'site_anchor'),
        ({'Pit', 'Graveyard', 'BombsiteA', 'DefaultA', 'Moto', 'Quad'}, 'A 区大坑/包点死守主点人', 'site_anchor'),
    ],
    'de_dust2': [
        ({'LongA', 'LongDoors', 'Pit', 'Blue', 'CarA', 'Side'}, 'A 大道抢点/大坑驻守手', 'aggressive_space_taker'),
        ({'Catwalk', 'ShortStairs', 'BombsiteA', 'ExtendedA', 'Goose', 'ARamp'}, 'A 小道/平台协防步枪手', 'star_rotator'),
        ({'MidDoors', 'CTSpawn', 'UnderA', 'Middle'}, '中门/警家机动协防位', 'star_rotator'),
        ({'BombsiteB', 'BDoors', 'Hole', 'WindowB', 'CarB', 'Closet', 'UpperTunnel'}, 'B 区死守主点人', 'site_anchor'),
    ],
    'de_nuke': [
        ({'Outside', 'Garage', 'Mini', 'Secret'}, '外场/正门协防位', 'star_rotator'),
        ({'Hut', 'HutRoof', 'Squeaky', 'BombsiteA', 'Heaven', 'Rafters'}, 'A 区小屋/铁门内场主点人', 'site_anchor'),
        ({'Ramp', 'Trophy', 'Control', 'Observation'}, '斜坡防守主点步枪手', 'site_anchor'),
        ({'BombsiteB', 'Decon', 'Vents', 'Tunnels', 'LockerRoom', 'Hell'}, 'B 区下层/通风管机动协防人', 'star_rotator'),
    ],
    'de_ancient': [
        ({'SideEntrance', 'BLane', 'BombsiteB', 'Ramp', 'BLong', 'BShort', 'Tunnel', 'BackAlley'}, 'B 区黑屋/斜坡争夺与主点人', 'aggressive_space_taker'),
        ({'Middle', 'SideHall', 'House', 'RedRoom', 'Elbow'}, '中路/甜甜圈协防转点人', 'star_rotator'),
        ({'BombsiteA', 'Temple', 'CTSpawn', 'MainHall', 'APlat'}, 'A 区神庙/包点死守主点人', 'site_anchor'),
    ],
    'de_anubis': [
        ({'Canal', 'Water', 'Bridge', 'Middle', 'Connector', 'EBox'}, '水下/中路桥前压协防手', 'star_rotator'),
        ({'BombsiteB', 'OutsideLong', 'BPillar', 'PalaceInterior', 'Street', 'BackofB'}, 'B 区黑屋/包点主点步枪手', 'site_anchor'),
        ({'BombsiteA', 'Main', 'Heaven', 'AConnector', 'Fountain', 'Walkway', 'APillar'}, 'A 区平台/连接死守主点人', 'site_anchor'),
    ],
    'de_cache': [
        ({'Middle', 'WhiteBox', 'Highway', 'ZConnector', 'Sandbags', 'Vent'}, '中路/高速协防转点步枪手', 'star_rotator'),
        ({'BombsiteA', 'Quad', 'Forklift', 'Squeaky', 'NBK', 'Truck'}, 'A 区四箱/叉车死守主点人', 'site_anchor'),
        ({'BombsiteB', 'Checkers', 'BHeaven', 'BHalls', 'TreeRoom'}, 'B 区死点/二楼死守主点人', 'site_anchor'),
    ],
    'de_train': [
        ({'Ivy', 'Alley'}, '绿通远端卡点主点人', 'site_anchor'),
        ({'BombsiteA', 'Olof', 'RedTrain', 'EBox', 'ZConnector', 'Middle'}, 'A 区外场/中路连接协防手', 'star_rotator'),
        ({'BombsiteB', 'UpperB', 'LowerB', 'UpperBHut', 'BCatwalk', 'Oil', 'BackB'}, 'B 区高低坡/狗洞死守主点人', 'site_anchor'),
    ],
    'de_overpass': [
        ({'Restroom', 'AShort', 'Fountain', 'Playground', 'LongA', 'Party'}, 'A 大/厕所前压控图手', 'aggressive_space_taker'),
        ({'BombsiteA', 'Bank', 'Truck', 'Dice'}, 'A 区银行/包点后点协防位', 'star_rotator'),
        ({'Connector', 'Water', 'Bridge', 'Construction', 'Pipe'}, '工地/下水道机动协防人', 'star_rotator'),
        ({'BombsiteB', 'Monster', 'Barrels', 'Toxic', 'Heaven', 'Pillar'}, 'B 区下水道口/油桶死守主点人', 'site_anchor'),
    ],
}

# Map-specific T attack route titles keyed by (map_name, zones, is_lurk).
MAP_T_ROUTE_TITLES: dict[str, list[tuple[set[str], str, str]]] = {
    'de_mirage': [
        ({'Underpass', 'Apartments', 'BackAlley'}, '下水道/B 二楼摸排与夹击手', 'B/下水道线'),
        ({'TopofMid', 'Middle', 'Catwalk', 'Connector'}, '中路控图与拱门/B小夹击手', '中路线'),
        ({'TRamp', 'PalaceInterior', 'PalaceAlley', 'BombsiteA', 'Tetris'}, 'A 坡/宫殿正面突破手', 'A 正面线'),
    ],
    'de_inferno': [
        ({'Banana', 'Car', 'Sandbags', 'BombsiteB'}, '香蕉道正面争夺突破手', '香蕉道线'),
        ({'SecondMid', 'Apartments', 'Balcony', 'Boiler', 'Upstairs', 'Bridge'}, '侧道/A 二楼摸排破点手', 'A 二楼线'),
        ({'Middle', 'TopofMid', 'Arch', 'LowerMid'}, '中路/拱门推进与连接夹击手', '中路拱门线'),
    ],
    'de_dust2': [
        ({'OutsideLong', 'LongDoors', 'LongA', 'Pit', 'ARamp'}, 'A 大道抢点突破手', 'A 大道线'),
        ({'TopofMid', 'Middle', 'Catwalk', 'ShortStairs'}, '中路/A 小道推进控图手', 'A 小道/中路线'),
        ({'OutsideTunnel', 'UpperTunnel', 'LowerTunnel', 'TunnelStairs', 'BombsiteB'}, 'B 洞摸排/出洞突破手', 'B 洞线'),
    ],
    'de_nuke': [
        ({'Outside', 'Silo', 'Secret', 'Garage'}, '外场控图与外场楼梯潜入手', '外场/Secret 线'),
        ({'Lobby', 'Roof', 'Hut', 'Squeaky', 'BombsiteA'}, '大厅/铁门小屋内场突破手', '大厅内场线'),
        ({'Ramp', 'Trophy', 'Tunnels', 'Vents', 'Decon'}, '斜坡/地下通道摸排推进手', '斜坡/下层线'),
    ],
    'de_ancient': [
        ({'SideEntrance', 'BLane', 'Ramp', 'BombsiteB', 'Ruins', 'Water', 'BLong', 'BShort', 'Tunnel'}, 'B 坡/黑屋正面争夺突破手', 'B 坡黑屋线'),
        ({'TopofMid', 'Middle', 'SideHall', 'House', 'Elbow'}, '中路抢控与甜甜圈夹击手', '中路线'),
        ({'MainHall', 'Outside', 'BombsiteA', 'APlat'}, 'A 厅摸排牵制/爆弹进点手', 'A 厅线'),
    ],
    'de_anubis': [
        ({'Canal', 'Water', 'Connector', 'EBox'}, '水下抢控与暗道夹击手', '水下线'),
        ({'Bridge', 'MidDoors', 'Middle', 'SnipersNest'}, '中路桥压制与夹 A 推进手', '中路桥线'),
        ({'OutsideLong', 'BombsiteB', 'Ruins'}, 'B 外正面爆弹突破手', 'B 外线'),
        ({'Main', 'BombsiteA', 'Walkway', 'AConnector'}, 'A 外牵制摸排/爆弹手', 'A 外线'),
    ],
    'de_cache': [
        ({'Garage', 'Boost', 'Middle', 'WhiteBox', 'Highway'}, '中路车库控图与高速夹击手', '中路线'),
        ({'AMain', 'Squeaky', 'BombsiteA'}, 'A 厅/铁门正面突破手', 'A 厅铁门线'),
        ({'BMain', 'Sunroom', 'Checkers', 'BombsiteB'}, 'B 厅/阳光房推进与摸排手', 'B 厅线'),
    ],
    'de_train': [
        ({'Ivy', 'Alley'}, '绿通摸排断后与夹 A 手', '绿通线'),
        ({'TMain', 'BombsiteA', 'Olof', 'Popdog'}, 'A 外场正面爆弹突破手', 'A 主道线'),
        ({'BrownHalls', 'UpperBHut', 'UpperB', 'LowerB', 'BombsiteB'}, '红楼梯/狗洞 B 区推进手', 'B 高低坡线'),
    ],
    'de_overpass': [
        ({'Water', 'Pipe', 'Construction', 'Monster', 'BombsiteB'}, '工地/下水道正面争夺突破手', 'B 下水道工地线'),
        ({'Playground', 'Fountain', 'Restroom', 'AShort', 'LongA', 'BombsiteA'}, '喷泉/厕所控图推进手', 'A 大厕所线'),
        ({'Connector'}, '连接道转点牵制自由人', '连接线'),
    ],
}

PRO_ROLE_LABELS_ZH = {
    'entry_rifler': '突破步枪手 (Entry Rifler)',
    'lurker': '自由人 / 摸排断后位 (Lurker)',
    'pack_trader_rifler': '跟进补枪步枪手 (Pack / Trade Rifler)',
    'support_utility_rifler': '道具辅助步枪手 (Support Rifler)',
    'awper': '进攻狙击手 (T AWPer)',
    'site_anchor': '死守主点人 (Site Anchor)',
    'star_rotator': '协防转点步枪手 (Rotator)',
    'awp_rotator': '主狙机动协防位 (CT AWPer)',
    'aggressive_space_taker': '前顶空间争抢手 (Space-Maker)',
    'insufficient_sample': '缺位置采样/仅由交火记录部分推断',
}


def _clean_weapon(w: str | None) -> str:
    if not isinstance(w, str):
        return ''
    return w.removeprefix('weapon_')


def _nearest_teammate_at(states: list | None, pid: str, side: str, ref_xyz: tuple[float, float, float] | None,
                         players: dict[str, str]) -> dict | None:
    if not states or ref_xyz is None:
        return None
    best = None
    for st in states:
        other_id, other_side, alive = st[0], st[1], bool(st[2])
        if other_id == pid or other_side != side or not alive:
            continue
        oxyz = _valid_xyz(st[3:6])
        if oxyz is None:
            continue
        d = math.hypot(oxyz[0] - ref_xyz[0], oxyz[1] - ref_xyz[1])
        if best is None or d < best[0]:
            best = (d, other_id, oxyz)
    if best is None:
        return None
    return {
        'player_id': best[1],
        'player_name': players.get(best[1], best[1]),
        'distance_xy': round(best[0], 1),
        'position': [round(v, 1) for v in best[2]],
    }


def _pick_ct_map_title(map_name: str | None, top_zones: list[str], top_area: str | None,
                       is_awp: bool, push_rate: float) -> tuple[str, str]:
    zone_rank = {z: i for i, z in enumerate(top_zones[:2])}
    for zset, title, default_role in sorted(
        MAP_CT_POSITION_TITLES.get(map_name or '', ()),
        key=lambda row: min((zone_rank.get(z, 99) for z in row[0]), default=99),
    ):
        if zone_rank.keys() & zset:
            if is_awp:
                return f'{title}（主狙）', 'awp_rotator'
            if push_rate >= 0.35 and default_role != 'aggressive_space_taker':
                return f'{title}（偏激进前压）', 'aggressive_space_taker'
            return title, default_role

    area_zh = {'A': 'A 区', 'B': 'B 区', 'mid': '中路', 'connector': '连接', 'CT': '警家机动'}.get(top_area or '', '机动')
    if is_awp:
        return f'{area_zh}主狙协防位', 'awp_rotator'
    if push_rate >= 0.35:
        return f'{area_zh}前顶争抢手', 'aggressive_space_taker'
    if top_area in ('mid', 'connector', 'CT'):
        return f'{area_zh}协防转点步枪手', 'star_rotator'
    return f'{area_zh}驻守主点人', 'site_anchor'


def _pick_t_map_title(map_name: str | None, top_zones: list[str], pro_role: str) -> tuple[str, str]:
    zone_rank = {z: i for i, z in enumerate(top_zones[:3])}
    role_suffix = {
        'entry_rifler': '突破步枪手',
        'lurker': '自由人摸排/断后位',
        'support_utility_rifler': '道具辅助与补枪手',
        'pack_trader_rifler': '大部队跟进补枪手',
        'awper': '架点狙击手',
    }.get(pro_role, '步枪手')

    for zset, base_title, lane_name in sorted(
        MAP_T_ROUTE_TITLES.get(map_name or '', ()),
        key=lambda row: min((zone_rank.get(z, 99) for z in row[0]), default=99),
    ):
        if zone_rank.keys() & zset:
            if pro_role == 'lurker':
                return f'{lane_name} · 自由人单摸/断后', lane_name
            if pro_role == 'awper':
                return f'{lane_name} · 进攻狙架点破点', lane_name
            if pro_role == 'support_utility_rifler':
                return f'{lane_name} · 道具投掷与补枪辅助', lane_name
            return f'{lane_name} · {role_suffix}', lane_name

    return f'常规进攻线 · {role_suffix}', '综合路线'


def analyze_player_tactical_profiles(
    match: dict,
    rounds_tactics: list[dict],
    frames_by_round: dict[int, dict[int, list]] | None = None,
    *,
    player_filter: str | None = None,
) -> dict:
    """Profile each player's map-specific CT/T positions, pro roles, and route-related tactical shortcomings."""
    map_name = normalize_map_name(match.get('map'))
    geom = load_map_geometry(map_name)
    players_by_id = {p['id']: p['name'] for p in match.get('players', ())}
    frames_by_round = frames_by_round or {}
    rounds_by_num = {r['number']: r for r in match.get('rounds', ())}
    tactics_by_num = {r['round']: r for r in rounds_tactics}

    # Index kills, shots, utility by round for fast evidence lookups.
    kills_by_round = defaultdict(list)
    for k in sorted(match.get('kills', ()), key=lambda e: (e['tick'], e['id'])):
        if k.get('enemy'):
            kills_by_round[k['round']].append(k)

    shots_by_player_side = defaultdict(Counter)
    awp_shots_by_round = defaultdict(list)
    for sh in match.get('shots', ()):
        w = _clean_weapon(sh.get('weapon'))
        if sh.get('round') in tactics_by_num and w in GUNS and sh.get('actor_id') and sh.get('side') in ('T', 'CT'):
            shots_by_player_side[sh['actor_id'], sh['side']][w] += 1
            if w == 'awp':
                awp_shots_by_round[sh['round']].append(sh)

    util_by_round = defaultdict(list)
    for u in match.get('utility', ()):
        util_by_round[u['round']].append(u)

    # Actual evidence per player and side. A round with a teammate's replay
    # does not establish a position for this player.
    observations = defaultdict(list)
    def observe(pid, side, rnum, tick, kind, **details):
        if pid in stats and tick is not None:
            observations[pid, side].append({'round': rnum, 'tick': tick, 'kind': kind, **details})

    # Per-player accumulators.
    stats = {}
    for p in match.get('players', ()):
        pid = p['id']
        if player_filter and pid != player_filter:
            continue
        stats[pid] = {
            'player_id': pid,
            'player_name': p['name'],
            't_rounds': 0,
            'ct_rounds': 0,

            'ct_hold_zones': Counter(),
            'ct_hold_areas': Counter(),
            'ct_early_pushes': 0,
            'ct_rotations_measured': [],
            't_early_zones': Counter(),
            't_entry_attempts': 0,
            't_opening_kills': 0,
            't_opening_deaths': 0,
            't_trade_kills': 0,
            't_lurk_rounds': 0,
            't_matched_utility': 0,
            'ct_matched_utility': 0,
            't_flash_assists': 0,
            'shortcomings': [],
        }

    # Helper to record a shortcoming incident with [回合 · tick] citation and 3-layer evidence.
    def add_incident(pid: str, code: str, title_zh: str, side: str, rnum: int, tick: int, live_tick: int,
                     detail_zh: str, demo_ev: dict, geom_ev: dict, alt_zh: str):
        if pid not in stats:
            return
        off_s = round((tick - live_tick) / TICK_RATE, 2)
        stats[pid]['shortcomings'].append({
            'code': code,
            'title_zh': title_zh,
            'side': side,
            'round': rnum,
            'tick': tick,
            'offset_s': off_s,
            'citation': f'[第 {rnum} 回合 · tick {tick} (+{off_s}s)]',
            'detail_zh': detail_zh,
            'confidence': 0.55 if geom_ev else 0.35,
            'evidence': {
                'demo_record': {'round': rnum, 'tick': tick, 'offset_s': off_s, **demo_ev},
                'geometry_approximation': geom_ev,
                'tactical_inference': {'issue_code': code, 'title_zh': title_zh},
            },
            'alternative_hypothesis': alt_zh,
        })

    forward_zones = set(FORWARD_ZONES_BY_MAP.get(map_name or '', ()))

    for rnum, rnd in sorted(rounds_by_num.items()):
        rtac = tactics_by_num.get(rnum)
        if rtac is None:
            continue
        live_tick = rnd['live_tick']
        end_tick = rnd['end_tick']
        rframes = frames_by_round.get(rnum, {})
        rkills = kills_by_round[rnum]
        rutils = util_by_round[rnum]

        for pid, side in rnd.get('players', {}).items():
            if pid not in stats:
                continue
            if side == 'T':
                stats[pid]['t_rounds'] += 1

            elif side == 'CT':
                stats[pid]['ct_rounds'] += 1


        for shot in awp_shots_by_round[rnum]:
            observe(shot.get('actor_id'), shot.get('side'), rnum, shot.get('tick'), 'awp_shot')
        # Count matched utility lineups per player.
        for u in rtac['utility_lineups'].get('matched', ()):
            dr = u['evidence']['demo_record']
            aid = dr.get('actor_id')
            if aid in stats:
                observe(aid, dr.get('side'), rnum, dr.get('landing_tick'), 'utility')
                if dr.get('side') == 'T':
                    stats[aid]['t_matched_utility'] += 1
                elif dr.get('side') == 'CT':
                    stats[aid]['ct_matched_utility'] += 1

        # Check flash team-blinds without enemy-blinds (`unmatched_or_wasted_execute_utility`).
        blinds_by_proj = defaultdict(list)
        for u in rutils:
            if u.get('action') == 'blind' and u.get('actor_id'):
                key = u.get('projectile_id') or (u['actor_id'], u['tick'] // 4)
                blinds_by_proj[u['actor_id'], key].append(u)
        for (aid, _), blist in blinds_by_proj.items():
            if aid not in stats:
                continue
            team_b = [b for b in blist if b.get('relationship') == 'team' and (b.get('blind_seconds') or 0) >= 1.2]
            enemy_b = [b for b in blist if b.get('relationship') == 'enemy' and (b.get('blind_seconds') or 0) >= 0.8]
            if team_b and not enemy_b:
                first_b = team_b[0]
                vname = players_by_id.get(first_b.get('victim_id'), first_b.get('victim_id'))
                add_incident(
                    aid,
                    'team_flash_without_enemy_blind',
                    '队友受闪至少 1.2 秒，未匹配到敌方受闪至少 0.8 秒',
                    first_b.get('side') or rnd['players'].get(aid, 'T'),
                    rnum,
                    first_b['tick'],
                    live_tick,
                    f"投掷闪光弹致盲队友 {vname}（记录时长 {round(first_b.get('blind_seconds') or 0, 2)}s），同组事件中未见达到 0.8 秒的敌方受闪记录。",
                    {'victim_teammate': vname, 'blind_seconds': first_b.get('blind_seconds'), 'team_blinds': len(team_b)},
                    {'thrower_zone': lookup_zone(map_name, first_b.get('position')).get('zh')},
                    '队友可能在闪光出手后临时改变拉出时机撞上爆点，或该闪光用于逼退敌方转角预瞄（敌方背身躲闪未留下受闪记录）。',
                )

        # CT setup positions, early pushes, and slow rotations from `rtac['ct_setup']`.
        ct_info = rtac['ct_setup']
        for snap_key in ('snapshot_12s', 'snapshot_20s'):
            snap = ct_info.get(snap_key) or {}
            if snap.get('status') == 'sampled':
                for pos in snap.get('positions', ()):
                    pid = pos.get('player_id')
                    if pid in stats and pos.get('zone_id'):
                        observe(pid, 'CT', rnum, snap.get('tick'), 'hold', zone=pos['zone_id'])
                        stats[pid]['ct_hold_zones'][pos['zone_id']] += 1
                        if pos.get('area'):
                            stats[pid]['ct_hold_areas'][pos['area']] += 1

        pushed_pids = set()
        for push in ct_info.get('early_pushes', ()):
            pid = push.get('player_id')
            pushed_pids.add(pid)
            if pid in stats:
                stats[pid]['ct_early_pushes'] += 1

        rot_info = ct_info.get('rotations') or {}
        if rot_info.get('status') == 'sampled' and rot_info.get('trigger'):
            trig = rot_info['trigger']
            for rot in rot_info.get('rotators', ()):
                pid = rot['player_id']
                dep_s = rot.get('departure_latency_s')
                arr_s = rot.get('arrival_latency_s')
                if pid in stats and dep_s is not None:
                    stats[pid]['ct_rotations_measured'].append(dep_s)
                # Detect slow rotation when bomb_planted or utility wave hit opposite site!
                if (
                    pid in stats
                    and trig['kind'] in ('bomb_planted', 't_site_utility_wave')
                    and dep_s is not None and dep_s >= 9.0
                    and rtac['post_plant_retake'].get('ct_decision') != 'ct_save'
                ):
                    add_incident(
                        pid,
                        'ct_slow_rotation_trigger',
                        'CT 异区协防/回防启动偏慢',
                        'CT',
                        rnum,
                        trig['tick'],
                        live_tick,
                        f"{trig['target_site']} 区出现明确触发事件（{trig['kind']}）后，驻守「{rot.get('from_zone_zh')}」的该队员在 +{dep_s}s 才离开原防区。",
                        {'trigger_kind': trig['kind'], 'target_site': trig['target_site'], 'departure_latency_s': dep_s, 'arrival_latency_s': arr_s},
                        {'from_zone': rot.get('from_zone_id'), 'from_area': rot.get('from_area')},
                        '也可能是防止 T 方假打声东击西而按纪律留守原包点卡断后，或等待远端队友汇合后再同步启动回防。',
                    )

        # T early zones & lurk detection from replay frames.
        t_roster = [pid for pid, s in rnd.get('players', {}).items() if s == 'T']
        if rframes:
            # Sample early T routes (12s..26s).
            for off in (14, 22):
                sample_tick, st_list = nearest_frame(rframes, live_tick + off * TICK_RATE, max_gap_ticks=TICK_RATE)
                for st in st_list or ():
                    pid, side, alive = st[0], st[1], bool(st[2])
                    if side == 'T' and alive and pid in stats:
                        xyz = _valid_xyz(st[3:6])
                        if xyz:
                            zid = lookup_zone(map_name, xyz, st[11] if len(st) > 11 else None).get('zone_id')
                            if zid and zid != 'TSpawn':
                                stats[pid]['t_early_zones'][zid] += 1
                                observe(pid, 'T', rnum, sample_tick, 'route', zone=zid)

            # Check lurk presence & lurker desync at commit window!
            t_strat = rtac['t_strategy']
            target_site = t_strat.get('target_site')
            site_entries = (
                t_strat['evidence']['geometry_approximation'].get(f'site_entries_{target_site}', [])
                if target_site in ('A', 'B') else []
            )
            commit_tick = (
                min(e['tick'] for e in site_entries) if site_entries
                else t_strat['evidence']['demo_record'].get('plant_tick')
            )
            check_tick = commit_tick or (live_tick + 35 * TICK_RATE)
            sampled_ctick, cstates = nearest_frame(rframes, min(end_tick, check_tick), max_gap_ticks=2 * TICK_RATE)
            if cstates:
                alive_t_pos = {}
                for st in cstates:
                    if st[1] == 'T' and st[2]:
                        xyz = _valid_xyz(st[3:6])
                        if xyz:
                            alive_t_pos[st[0]] = (xyz, lookup_zone(map_name, xyz))
                if len(alive_t_pos) >= 4:
                    # Compare each route with the remaining T players.
                    for pid, (xyz, zinfo) in alive_t_pos.items():
                        others = [oxyz for opid, (oxyz, _) in alive_t_pos.items() if opid != pid]
                        dists = sorted(math.hypot(xyz[0] - ox[0], xyz[1] - ox[1]) for ox in others)
                        # Separated from ALL other alive Ts by >= 850 units in a distinct macro area!
                        other_areas = {oz.get('area') for opid, (_, oz) in alive_t_pos.items() if opid != pid}
                        area = zinfo.get('area')
                        if area:
                            observe(pid, 'T', rnum, sampled_ctick, 'commit_position', zone=zinfo.get('zone_id'))
                        if area and area not in other_areas and area != target_site and dists and dists[0] >= 850.0:
                            if pid in stats:
                                stats[pid]['t_lurk_rounds'] += 1
                                observe(pid, 'T', rnum, sampled_ctick, 'separated', nearest_xy=round(dists[0]))
                            # Check if this lurker desynced during an execute/rush/split commit where pack fought & died!
                            if (
                                pid in stats
                                and commit_tick is not None
                                and t_strat['archetype'] in ('execute', 'rush', 'split')
                                and target_site in ('A', 'B')
                            ):
                                pack_deaths_in_window = [
                                    k for k in rkills
                                    if k.get('victim_side') == 'T' and k.get('victim_id') != pid
                                    and commit_tick - 2 * TICK_RATE <= k['tick'] <= commit_tick + 10 * TICK_RATE
                                ]
                                lurk_actions = [
                                    ev for kind in ('kills', 'damage')
                                    for ev in match.get(kind, ())
                                    if ev.get('round') == rnum and ev.get('actor_id') == pid and ev.get('enemy')
                                    and commit_tick - 3 * TICK_RATE <= ev['tick'] <= commit_tick + 10 * TICK_RATE
                                ]
                                if len(pack_deaths_in_window) >= 2 and not lurk_actions:
                                    site_anchor = geom['zones'].get(f'Bombsite{target_site}', {}).get('anchor') if geom else None
                                    dist_site = round(math.hypot(xyz[0] - site_anchor[0], xyz[1] - site_anchor[1]), 1) if site_anchor else round(dists[0], 1)
                                    add_incident(
                                        pid,
                                        'lurker_late_desync_on_execute',
                                        '侧翼与主力距离较远，复核进点时机',
                                        'T',
                                        rnum,
                                        sampled_ctick,
                                        live_tick,
                                        f"主力在 {target_site} 区发起「{t_strat['name_zh']}」并阵亡 {len(pack_deaths_in_window)} 人期间，"
                                        f"该队员位于「{zinfo.get('zh')}」（距包点约 {dist_site} 单位，距最近队友 {round(dists[0], 0):.0f} 单位），"
                                        "进点前 3 秒到后 10 秒内未记录该选手的对敌伤害或击杀。",
                                        {'pack_deaths': len(pack_deaths_in_window), 'commit_tick': commit_tick, 'lurk_actions_in_window': 0},
                                        {'lurker_zone': zinfo.get('zone_id'), 'lurker_area': zinfo.get('area'),
                                         'nearest_teammate_distance_xy': round(dists[0], 1), 'distance_to_target_site_xy': dist_site},
                                        '也可能是指挥安排该队员卡断后防 CT 绕后、保留残局抄后路线，或前点被 CT 单向烟/火瓶封锁被迫延后推进。',
                                    )

        # Analyze kills & deaths in this round for opening roles, trades, CT overpushes, and T dry-peeks!
        t_econ_tier = rtac['t_strategy']['economy'].get('tier')
        entries, trades = set(), set()
        for idx, kill in enumerate(rkills):
            ktick = kill['tick']
            off_s = (ktick - live_tick) / TICK_RATE
            killer, kside = kill.get('actor_id'), kill.get('side')
            victim, vside = kill.get('victim_id'), kill.get('victim_side')
            is_opening = (idx == 0)
            def record_entry(pid):
                if pid not in entries:
                    entries.add(pid)
                    stats[pid]['t_entry_attempts'] += 1
                    observe(pid, 'T', rnum, ktick, 'opening' if is_opening else 'early_death')


            if is_opening:
                if killer in stats and kside == 'T':
                    stats[killer]['t_opening_kills'] += 1
                    record_entry(killer)
                if victim in stats and vside == 'T':
                    stats[victim]['t_opening_deaths'] += 1
                    record_entry(victim)
            elif off_s <= 35.0 and vside == 'T' and victim in stats:
                # Early T attacker death on entry choke also counts toward entry attempts.
                vxyz = _valid_xyz(kill.get('victim_position'))
                if vxyz and lookup_zone(map_name, vxyz).get('area') in ('A', 'B', 'mid'):
                    record_entry(victim)

            if kill.get('flash_assist') and kill.get('assister_id') in stats and kside == 'T':
                stats[kill['assister_id']]['t_flash_assists'] += 1
                observe(kill['assister_id'], 'T', rnum, ktick, 'flash_assist')

            # Was this death traded within 5s?
            trade_kill = next(
                (later for later in rkills[idx + 1:]
                 if 0 < later['tick'] - ktick <= TRADE_TICKS
                 and later.get('victim_id') == killer and later.get('side') == vside
                 and later.get('actor_id') != victim),
                None,
            )
            if trade_kill and trade_kill.get('actor_id') in stats and vside == 'T' and trade_kill['id'] not in trades:
                trades.add(trade_kill['id'])
                observe(trade_kill['actor_id'], 'T', rnum, trade_kill['tick'], 'trade')
                stats[trade_kill['actor_id']]['t_trade_kills'] += 1

            vxyz = _valid_xyz(kill.get('victim_position'))
            kxyz = _valid_xyz(kill.get('position'))
            vzone = lookup_zone(map_name, vxyz) if vxyz else lookup_zone(map_name, None)
            kzone = lookup_zone(map_name, kxyz) if kxyz else lookup_zone(map_name, None)
            _, kstates = nearest_frame(rframes, ktick, max_gap_ticks=TICK_RATE) if rframes else (None, None)
            nearest_mate = _nearest_teammate_at(kstates, victim, vside, vxyz, players_by_id) if victim else None
            alive_allies = (
                sum(1 for st in kstates if st[1] == vside and st[2] and st[0] != victim)
                if kstates else None
            )

            # Diagnostic A: CT over-push untraded early death (`ct_anchor_overpush_untraded`).
            if (
                vside == 'CT' and victim in stats and off_s <= 24.0 and trade_kill is None
                and (victim in pushed_pids or vzone.get('area') == 'T'
                     or vzone.get('zone_id') in forward_zones or vzone.get('nav_zone_id') in forward_zones)
            ):
                mate_txt = (
                    f"，阵亡时最近队友 {nearest_mate['player_name']} 相距 {nearest_mate['distance_xy']} 单位，5 秒内未见补枪"
                    if nearest_mate and nearest_mate['distance_xy'] >= 400
                    else '，5 秒内无队友完成补枪交换'
                )
                add_incident(
                    victim,
                    'ct_overpush_untraded_death',
                    'CT 前压阵亡，5 秒内未见补枪',
                    'CT',
                    rnum,
                    ktick,
                    live_tick,
                    f"开局 +{round(off_s, 1)}s 前顶至「{vzone.get('zh')}」阵亡{mate_txt}，直接造成防区少人。",
                    {'killer_name': players_by_id.get(killer, killer), 'weapon': kill.get('weapon'), 'traded_within_5s': False},
                    {'victim_zone': vzone.get('zone_id'), 'victim_area': vzone.get('area'), 'nearest_teammate': nearest_mate},
                    '可能是赛前设计的双人反清/赌点前压拿首杀战术（搭档闪光未到位或对枪失利），录像无法确认是否为个人擅自前顶。',
                )

            # Diagnostic B: T dry-peek death at choke/bombsite without active smoke or flash cover ingun rounds!
            if (
                vside == 'T' and victim in stats and trade_kill is None
                and t_econ_tier not in ('eco',)
                and off_s <= 75.0
                and vzone.get('area') in ('A', 'B', 'mid', 'connector')
            ):
                smokes_now = active_smokes(match, rnum, ktick)
                t_smokes_near = [
                    s for s in smokes_now
                    if s.get('side') == 'T' and s.get('position') and (
                        lookup_zone(map_name, s['position']).get('area') in {vzone.get('area'), kzone.get('area')}
                        or (kxyz and math.hypot(s['position'][0] - kxyz[0], s['position'][1] - kxyz[1]) <= 650.0)
                    )
                ]
                recent_t_flashes = [
                    u for u in rutils
                    if u.get('side') == 'T' and u.get('type') == 'flashbang'
                    and u.get('action') in ('detonate', 'blind')
                    and 0 <= ktick - u['tick'] <= FLASH_COVER_TICKS
                ]
                if match.get('utility') is not None and not t_smokes_near and not recent_t_flashes:
                    add_incident(
                        victim,
                        't_dry_peek_without_utility',
                        '进攻阵亡前未匹配到附近的烟或近期闪光',
                        'T',
                        rnum,
                        ktick,
                        live_tick,
                        f"在「{vzone.get('zh')}」被「{kzone.get('zh')}」的 {players_by_id.get(killer, killer)} 击杀且未被补枪；"
                        "区域附近未匹配到己方烟雾，前 3.5 秒没有己方闪光爆开记录。请回放核对实际视线。",
                        {'killer_name': players_by_id.get(killer, killer), 'weapon': kill.get('weapon'),
                         't_economy_tier': t_econ_tier, 'active_area_t_smokes': 0, 'prior_3_5s_t_flashes': 0},
                        {'victim_zone': vzone.get('zone_id'), 'killer_zone': kzone.get('zone_id'), 'nearest_teammate': nearest_mate},
                        '也可能是默认控图阶段静音慢摸偷抓 Timing（故意不投道具暴露位置），或手头道具已在此前区域消耗完毕。',
                    )
                elif nearest_mate and nearest_mate['distance_xy'] >= 780.0 and (alive_allies or 0) >= 2:
                    # Diagnostic C: Had some utility on map, or mid-round, but died isolated >=780 units from nearest teammate untraded!
                    add_incident(
                        victim,
                        't_isolated_untraded_death',
                        '进攻阵亡时距队友较远，5 秒内未见补枪',
                        'T',
                        rnum,
                        ktick,
                        live_tick,
                        f"在「{vzone.get('zh')}」单人活动阵亡且 5 秒内无补枪；最近存活队友 {nearest_mate['player_name']} 远在 {nearest_mate['distance_xy']} 单位外。",
                        {'killer_name': players_by_id.get(killer, killer), 'traded_within_5s': False, 'alive_teammates': alive_allies},
                        {'victim_zone': vzone.get('zone_id'), 'nearest_teammate': nearest_mate},
                        '可能是自由人单摸牵制敌方回防注意力、为大部队另一侧爆弹创造空间的战术性试探。',
                    )

    # Assemble final player profiles + ranked shortcoming summaries.
    profiles = []
    for pid, pstat in stats.items():
        for side in ('T', 'CT'):
            pstat[f'{side.lower()}_sampled_rounds'] = len({
                ev['round'] for ev in observations[pid, side]
                if ev['kind'] in ('hold', 'route', 'commit_position')
            })
        # Primary weapons per side.
        t_weaps = shots_by_player_side.get((pid, 'T'), Counter())
        ct_weaps = shots_by_player_side.get((pid, 'CT'), Counter())
        t_total_shots = sum(t_weaps.values())
        ct_total_shots = sum(ct_weaps.values())
        t_is_awp = t_total_shots >= 3 and (t_weaps.get('awp', 0) / t_total_shots) >= 0.38
        ct_is_awp = ct_total_shots >= 3 and (ct_weaps.get('awp', 0) / ct_total_shots) >= 0.38

        # CT Role Classification.
        ct_top_zones = [z for z, _ in pstat['ct_hold_zones'].most_common(4)]
        ct_top_area = pstat['ct_hold_areas'].most_common(1)[0][0] if pstat['ct_hold_areas'] else None
        push_rate = (pstat['ct_early_pushes'] / pstat['ct_rounds']) if pstat['ct_rounds'] else 0.0
        if pstat['ct_sampled_rounds'] == 0 and pstat['ct_rounds'] > 0:
            ct_map_title = '缺位置采样/无法核实固定防区'
            ct_pro_role = 'insufficient_sample'
        elif pstat['ct_rounds'] == 0:
            ct_map_title = '本场无 CT 回合记录'
            ct_pro_role = None
        else:
            ct_map_title, ct_pro_role = _pick_ct_map_title(map_name, ct_top_zones, ct_top_area, ct_is_awp, push_rate)

        # T Role Classification.
        t_top_zones = [z for z, _ in pstat['t_early_zones'].most_common(4)]
        if pstat['t_rounds'] == 0:
            t_pro_role = None
            t_map_title = '本场无 T 回合记录'
            t_lane = None
        else:
            entry_rate = pstat['t_entry_attempts'] / pstat['t_rounds']
            lurk_rate = (pstat['t_lurk_rounds'] / pstat['t_sampled_rounds']) if pstat['t_sampled_rounds'] else 0.0
            util_rate = (pstat['t_matched_utility'] + pstat['t_flash_assists']) / pstat['t_rounds']
            if t_is_awp:
                t_pro_role = 'awper'
            elif lurk_rate >= 0.30 and lurk_rate >= entry_rate:
                t_pro_role = 'lurker'
            elif entry_rate >= 0.32 or (pstat['t_opening_kills'] + pstat['t_opening_deaths']) >= max(3, pstat['t_rounds'] * 0.35):
                t_pro_role = 'entry_rifler'
            elif util_rate >= 0.55 and pstat['t_matched_utility'] >= 2:
                t_pro_role = 'support_utility_rifler'
            elif pstat['t_trade_kills'] > 0:
                t_pro_role = 'pack_trader_rifler'
            else:
                t_pro_role = 'insufficient_sample'

            if t_pro_role == 'insufficient_sample':
                t_map_title = '证据不足，无法确认进攻职责'
                t_lane = None
            else:
                t_map_title, t_lane = _pick_t_map_title(map_name, t_top_zones, t_pro_role)

        # Group shortcomings by code so recurring habits stand out clearly to a coach!
        by_code = defaultdict(list)
        for inc in pstat['shortcomings']:
            by_code[inc['code']].append(inc)
        grouped_shortcomings = []
        for code, incidents in sorted(by_code.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            sample = incidents[0]
            citations = ', '.join(i['citation'] for i in incidents[:4])
            grouped_shortcomings.append({
                'code': code,
                'title_zh': sample['title_zh'],
                'side': sample['side'],
                'occurrences': len(incidents),
                'confidence': sample['confidence'],
                'evidence': sample['evidence'],
                'summary_zh': f"共出现 {len(incidents)} 次（{citations}）。代表案例：{sample['detail_zh']}",
                'alternative_hypothesis': sample['alternative_hypothesis'],
                'incidents': incidents,
            })

        med_rot = None
        if pstat['ct_rotations_measured']:
            med_rot = round(median(pstat['ct_rotations_measured']), 2)

        def role_evidence(side, role):
            obs = observations[pid, side]
            selected = {
                'awper': {'awp_shot'}, 'awp_rotator': {'awp_shot'},
                'lurker': {'separated'}, 'entry_rifler': {'opening', 'early_death'},
                'support_utility_rifler': {'flash_assist', 'utility'},
                'pack_trader_rifler': {'trade'},
            }.get(role, {'hold'} if side == 'CT' else set())
            hits = [ev for ev in obs if ev['kind'] in selected]
            n = len({ev['round'] for ev in hits})
            # A bounded support index, not a statistical probability.
            confidence = min(0.85, round(0.25 + 0.1 * n, 2)) if n and role != 'insufficient_sample' else None
            return {
                'confidence': confidence, 'supporting_rounds': n,
                'evidence': {
                    'demo_record': {'events': [{k: ev[k] for k in ('round', 'tick', 'kind')} for ev in hits]},
                    'geometry_approximation': {'samples': [ev for ev in obs if 'zone' in ev or 'nearest_xy' in ev]},
                    'tactical_inference': {'role': role, 'single_round': n == 1},
                },
            }

        profiles.append({
            'player_id': pid,
            'player_name': pstat['player_name'],
            'rounds_played': {'T': pstat['t_rounds'], 'CT': pstat['ct_rounds']},
            'sampled_rounds': {'T': pstat['t_sampled_rounds'], 'CT': pstat['ct_sampled_rounds']},
            't_role': {
                **role_evidence('T', t_pro_role),
                'pro_role': t_pro_role,
                'pro_role_zh': PRO_ROLE_LABELS_ZH.get(t_pro_role) if t_pro_role else None,
                'map_route_title_zh': t_map_title,
                'primary_lane_zh': t_lane,
                'top_early_zones': t_top_zones,
                'primary_weapon': t_weaps.most_common(1)[0][0] if t_weaps else None,
                'metrics': {
                    'entry_attempts': pstat['t_entry_attempts'],
                    'opening_kills': pstat['t_opening_kills'],
                    'opening_deaths': pstat['t_opening_deaths'],
                    'trade_kills': pstat['t_trade_kills'],
                    'lurk_rounds': pstat['t_lurk_rounds'] if pstat['t_sampled_rounds'] else '缺采样/无法核实',
                    'matched_standard_utility': pstat['t_matched_utility'],
                    'flash_assists': pstat['t_flash_assists'],
                },
                'alternative_hypothesis': (
                    '进攻角色由前 25 秒路线分布、首杀/首死交火、单摸距离与标准道具投掷频次归纳；'
                    '路人局或换位频繁的队伍中同一选手可能兼任突破与断后。'
                ),
            },
            'ct_role': {
                **role_evidence('CT', ct_pro_role),
                'pro_role': ct_pro_role,
                'pro_role_zh': PRO_ROLE_LABELS_ZH.get(ct_pro_role) if ct_pro_role else None,
                'map_position_title_zh': ct_map_title,
                'primary_area': ct_top_area,
                'top_hold_zones': ct_top_zones,
                'primary_weapon': ct_weaps.most_common(1)[0][0] if ct_weaps else None,
                'metrics': {
                    'early_push_rounds': pstat['ct_early_pushes'],
                    'early_push_rate_pct': round(100.0 * push_rate, 1) if pstat['ct_rounds'] else None,
                    'median_rotation_departure_s': med_rot if pstat['ct_sampled_rounds'] else '缺采样/无法核实',
                    'matched_standard_utility': pstat['ct_matched_utility'],
                },
                'alternative_hypothesis': (
                    '防守位置由冻结结束后 +12s/+20s 驻守区域与武器统计归纳；'
                    '部分回合按出生位（Spawn-based）临时换防不属于固定主点变更。'
                ),
            },
            'shortcoming_count': sum(g['occurrences'] for g in grouped_shortcomings),
            'shortcomings': grouped_shortcomings,
        })

    profiles.sort(key=lambda row: (-row['shortcoming_count'], row['player_name']))
    return {
        'map': map_name or match.get('map'),
        'player_count': len(profiles),
        'players': profiles,
        'honesty_note': (
            '选手地图位置角色与路线不足均基于录像可观测的驻守/推进区域、道具时间窗、队友距离与 5 秒补枪记录生成，'
            '每类不足均附带 [回合 · tick] 原始证据与战术替代解释，不推断语音口令或主观心态。'
        ),
    }
