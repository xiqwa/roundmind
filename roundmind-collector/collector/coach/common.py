"""Shared constants, CS2 item valuations, bombsite resolution, and evidence helpers."""
from __future__ import annotations

import math
from collections import defaultdict

from ..combat import TEAM_SIDES, identify_teams
from ..demo import weapon_id
from ..replay import TICK_RATE

COACH_DEFINITION_VERSION = 'coach-v1'
DEGRADED_ECONOMY_NOTE = '无经济记录/旧缓存未采样'
NO_PRO_BASELINE_NOTE = '本机职业基线未加载，仅做队内/对局自身对照'

# CS2 equipment valuation table matching in-engine current_equip_value conventions.
ITEM_PRICES: dict[str, int] = {
    # Pistols (starter pistols carry $200 equip value in CS2 engine)
    'Glock-18': 200, 'glock': 200,
    'USP-S': 200, 'usp_silencer': 200,
    'P2000': 200, 'hkp2000': 200,
    'Dual Berettas': 300, 'elite': 300,
    'P250': 300, 'p250': 300,
    'Five-SeveN': 500, 'fiveseven': 500,
    'Tec-9': 500, 'tec9': 500,
    'CZ75-Auto': 500, 'cz75a': 500,
    'Desert Eagle': 700, 'deagle': 700,
    'R8 Revolver': 600, 'revolver': 600,
    'Zeus x27': 200, 'taser': 200,
    # SMGs & Heavy
    'MAC-10': 1050, 'mac10': 1050,
    'MP9': 1250, 'mp9': 1250,
    'MP7': 1500, 'mp7': 1500,
    'MP5-SD': 1500, 'mp5sd': 1500,
    'UMP-45': 1200, 'ump45': 1200,
    'P90': 2350, 'p90': 2350,
    'PP-Bizon': 1400, 'bizon': 1400,
    'Nova': 1050, 'nova': 1050,
    'XM1014': 2000, 'xm1014': 2000,
    'Sawed-Off': 1100, 'sawedoff': 1100,
    'MAG-7': 1300, 'mag7': 1300,
    'M249': 5200, 'm249': 5200,
    'Negev': 1700, 'negev': 1700,
    # Rifles & Snipers
    'Galil AR': 1800, 'galilar': 1800,
    'FAMAS': 1950, 'famas': 1950,
    'AK-47': 2700, 'ak47': 2700,
    'M4A1-S': 2900, 'm4a1_silencer': 2900,
    'M4A4': 3000, 'm4a1': 3000,
    'SG 553': 3000, 'sg556': 3000,
    'AUG': 3300, 'aug': 3300,
    'SSG 08': 1700, 'ssg08': 1700,
    'AWP': 4750, 'awp': 4750,
    'G3SG1': 5000, 'g3sg1': 5000,
    'SCAR-20': 5000, 'scar20': 5000,
    # Grenades
    'Smoke Grenade': 300, 'smokegrenade': 300,
    'Flashbang': 200, 'flashbang': 200,
    'High Explosive Grenade': 300, 'hegrenade': 300,
    'Molotov': 400, 'molotov': 400,
    'Incendiary Grenade': 500, 'incgrenade': 500,
    'Decoy Grenade': 50, 'decoy': 50,
}

UTILITY_INVENTORY_INFO: dict[str, tuple[str, str, int]] = {
    'Smoke Grenade': ('smokegrenade', '烟雾弹', 300),
    'smokegrenade': ('smokegrenade', '烟雾弹', 300),
    'Flashbang': ('flashbang', '闪光弹', 200),
    'flashbang': ('flashbang', '闪光弹', 200),
    'High Explosive Grenade': ('hegrenade', '高爆手雷', 300),
    'hegrenade': ('hegrenade', '高爆手雷', 300),
    'Molotov': ('molotov', '燃烧瓶', 400),
    'molotov': ('molotov', '燃烧瓶', 400),
    'Incendiary Grenade': ('incgrenade', '燃烧弹', 500),
    'incgrenade': ('incgrenade', '燃烧弹', 500),
    'Decoy Grenade': ('decoy', '诱饵弹', 50),
    'decoy': ('decoy', '诱饵弹', 50),
}

PRIMARY_ITEMS = {
    'MAC-10', 'mac10', 'MP9', 'mp9', 'MP7', 'mp7', 'MP5-SD', 'mp5sd',
    'UMP-45', 'ump45', 'P90', 'p90', 'PP-Bizon', 'bizon',
    'Nova', 'nova', 'XM1014', 'xm1014', 'Sawed-Off', 'sawedoff', 'MAG-7', 'mag7',
    'M249', 'm249', 'Negev', 'negev',
    'Galil AR', 'galilar', 'FAMAS', 'famas', 'AK-47', 'ak47',
    'M4A1-S', 'm4a1_silencer', 'M4A4', 'm4a1', 'SG 553', 'sg556', 'AUG', 'aug',
    'SSG 08', 'ssg08', 'AWP', 'awp', 'G3SG1', 'g3sg1', 'SCAR-20', 'scar20',
}

RIFLE_OR_AWP_ITEMS = {
    'Galil AR', 'galilar', 'FAMAS', 'famas', 'AK-47', 'ak47',
    'M4A1-S', 'm4a1_silencer', 'M4A4', 'm4a1', 'SG 553', 'sg556', 'AUG', 'aug',
    'AWP', 'awp', 'G3SG1', 'g3sg1', 'SCAR-20', 'scar20',
}

AWP_ITEMS = {'AWP', 'awp'}

# Approximate world-coordinate centers of A and B bombsites for legacy caches
# that recorded C4 coordinates without last_place_name. Marked as 3D approximation.
MAP_BOMBSITE_CENTERS: dict[str, dict[str, tuple[float, float, float]]] = {
    'de_mirage': {'A': (-450.0, -2050.0, -170.0), 'B': (-2000.0, 260.0, -160.0)},
    'de_inferno': {'A': (1980.0, 390.0, 160.0), 'B': (450.0, 2670.0, 160.0)},
    'de_dust2': {'A': (1150.0, 2480.0, 96.0), 'B': (-1520.0, 2550.0, 10.0)},
    'de_ancient': {'A': (-1180.0, 1180.0, 70.0), 'B': (1070.0, 930.0, 80.0)},
    'de_anubis': {'A': (950.0, 1950.0, 30.0), 'B': (-1050.0, 1150.0, -20.0)},
    'de_nuke': {'A': (600.0, -900.0, -415.0), 'B': (600.0, -950.0, -760.0)},
    'de_vertigo': {'A': (-160.0, -1100.0, 11780.0), 'B': (-1950.0, 420.0, 11780.0)},
    'de_overpass': {'A': (-2450.0, 700.0, 520.0), 'B': (-1050.0, 300.0, 95.0)},
    'de_train': {'A': (420.0, -220.0, -150.0), 'B': (-450.0, -1350.0, -300.0)},
}


def player_names(match: dict) -> dict[str, str]:
    return {p['id']: p.get('name') or p['id'] for p in match.get('players', ())}


def team_context(match: dict):
    rounds = match.get('rounds', ())
    anchor, lineups, identities = identify_teams(rounds)
    return anchor, lineups, identities


def find_trade(death: dict, ordered_enemy_kills: list[dict], window_ticks: int) -> dict | None:
    """Earliest teammate kill in the same round, strictly after death, including the right edge."""
    killer = death.get('actor_id')
    victim = death.get('victim_id')
    side = death.get('victim_side')
    if not (killer and victim and side in TEAM_SIDES):
        return None
    tick = death['tick']
    return next((ev for ev in ordered_enemy_kills
                 if tick < ev['tick'] <= tick + window_ticks
                 and ev.get('victim_id') == killer and ev.get('side') == side
                 and ev.get('actor_id') and ev['actor_id'] != victim), None)


def evidence_link(round_number: int, tick: int, *, event_kind: str | None = None,
                  event_id: int | None = None, note: str | None = None) -> dict:
    item = {
        'round': int(round_number),
        'tick': int(tick),
        'label': f'[回合 R{int(round_number)} · tick {int(tick)}]',
    }
    if event_kind is not None:
        item['event_kind'] = event_kind
    if event_id is not None:
        item['event_id'] = int(event_id)
    if note is not None:
        item['note'] = note
    return item


def seconds_since_freeze(tick: int | None, live_tick: int | None) -> float | None:
    if tick is None or live_tick is None:
        return None
    return round((tick - live_tick) / TICK_RATE, 2)


def value_inventory(items: list[str] | None, *, armor: int | None = None,
                    has_helmet: bool | None = None, has_defuser: bool | None = None,
                    incendiary_cost: int = 500) -> dict:
    """Compute CS2 replacement equipment value from an explicit inventory snapshot."""
    if items is None:
        return {'total': None, 'weapons': [], 'grenades': [], 'grenade_value': None}
    total = 0
    weapons = []
    grenades = []
    grenade_value = 0
    for raw in items:
        if raw in ('knife', 'knife_t', 'C4 Explosive') or 'Knife' in raw or 'Bayonet' in raw or 'Karambit' in raw or 'Daggers' in raw:
            continue
        if raw in UTILITY_INVENTORY_INFO:
            canonical, zh_name, default_price = UTILITY_INVENTORY_INFO[raw]
            price = incendiary_cost if canonical == 'incgrenade' else default_price
            grenades.append({'item': raw, 'type': canonical, 'name_zh': zh_name, 'price': price})
            grenade_value += price
            total += price
            continue
        price = ITEM_PRICES.get(raw)
        if price is None:
            wid = weapon_id(raw.lower())
            price = ITEM_PRICES.get(wid, 0)
        weapons.append({'item': raw, 'price': price, 'primary': raw in PRIMARY_ITEMS})
        total += price
    if has_helmet:
        total += 1000
    elif armor is not None and armor > 0:
        total += 650
    if has_defuser:
        total += 400
    return {
        'total': total,
        'weapons': weapons,
        'primary_weapons': [w['item'] for w in weapons if w['primary']],
        'grenades': grenades,
        'grenade_value': grenade_value,
    }


def observed_incendiary_price(match: dict, round_number: int | None = None) -> int:
    """Detect whether the demo patch charges $500 or $600 for CT Incendiary Grenade."""
    for entry in match.get('purchases', ()):
        if round_number is not None and entry.get('round') != round_number:
            continue
        if entry.get('item') in ('Incendiary Grenade', 'incgrenade') and entry.get('cost') in (500, 600):
            return int(entry['cost'])
    return 500


def resolve_c4_sites(match: dict) -> dict[int, dict]:
    """Resolve A/B bombsite for each C4 event id across new and legacy payloads."""
    c4_events = match.get('c4', ())
    map_name = match.get('map')
    centers = MAP_BOMBSITE_CENTERS.get(map_name or '')
    entity_to_site: dict[float, str] = {}
    resolved: dict[int, dict] = {}

    for ev in c4_events:
        direct = ev.get('site')
        place = ev.get('place')
        if direct not in ('A', 'B') and place in ('BombsiteA', 'BombsiteB'):
            direct = 'A' if place == 'BombsiteA' else 'B'
        if direct in ('A', 'B'):
            resolved[ev['id']] = {'site': direct, 'source': 'demo_record'}
            if ev.get('site_entity') is not None and ev.get('action') in ('bomb_planted', 'bomb_defused'):
                entity_to_site[ev['site_entity']] = direct

    for ev in c4_events:
        if ev['id'] in resolved:
            continue
        ent = ev.get('site_entity')
        if ent is not None and ent in entity_to_site and ev.get('action') in ('bomb_planted', 'bomb_defused', 'bomb_exploded'):
            resolved[ev['id']] = {'site': entity_to_site[ent], 'source': 'demo_record_entity'}
            continue
        pos = ev.get('position')
        if (centers and ev.get('action') in ('bomb_planted', 'bomb_defused')
                and isinstance(pos, (list, tuple)) and len(pos) == 3
                and all(isinstance(v, (int, float)) and math.isfinite(v) for v in pos)):
            site = min(('A', 'B'), key=lambda label: math.dist(pos, centers[label]))
            resolved[ev['id']] = {'site': site, 'source': '3d_coord_approximation'}
            if ent is not None:
                entity_to_site.setdefault(ent, site)
        else:
            resolved[ev['id']] = {'site': None, 'source': 'unknown'}

    # Second pass in case bomb_exploded shares site_entity with a coord-approximated plant.
    for ev in c4_events:
        if resolved[ev['id']]['site'] is None and ev.get('action') == 'bomb_exploded':
            ent = ev.get('site_entity')
            if ent is not None and ent in entity_to_site:
                resolved[ev['id']] = {'site': entity_to_site[ent], 'source': '3d_coord_approximation'}
    return resolved


__all__ = [
    'AWP_ITEMS',
    'COACH_DEFINITION_VERSION',
    'DEGRADED_ECONOMY_NOTE',
    'ITEM_PRICES',
    'MAP_BOMBSITE_CENTERS',
    'NO_PRO_BASELINE_NOTE',
    'PRIMARY_ITEMS',
    'RIFLE_OR_AWP_ITEMS',
    'TEAM_SIDES',
    'UTILITY_INVENTORY_INFO',
    'evidence_link',
    'observed_incendiary_price',
    'player_names',
    'resolve_c4_sites',
    'seconds_since_freeze',
    'team_context',
    'value_inventory',
]
