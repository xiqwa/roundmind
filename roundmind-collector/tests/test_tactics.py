"""Tests for CS2 per-map tactical knowledge base, zone lookup, utility matching, and strategy recognition."""
from __future__ import annotations

import os
import gzip
import hashlib
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from collector import analysis_web
from collector.replay import TICK_RATE, replay_path, replay_rounds
from collector.tactics import (
    T_ARCHETYPES,
    analyze_match_tactics,
    analyze_round_tactics,
    available_map_names,
    build_round_control_timeline,
    clear_kb_cache,
    list_maps,
    load_map_geometry,
    load_map_kb,
    lookup_zone,
    match_round_utility,
    validate_map_entry,
    world_to_radar,
)

EXPECTED_MAPS = {
    'de_mirage': 'active_duty',
    'de_inferno': 'active_duty',
    'de_dust2': 'active_duty',
    'de_nuke': 'active_duty',
    'de_ancient': 'active_duty',
    'de_anubis': 'active_duty',
    'de_cache': 'active_duty',
    'de_train': 'reserve',
    'de_overpass': 'reserve',
}

T_IDS = [f'7656119800000000{i}' for i in range(1, 6)]
CT_IDS = [f'7656119800000001{i}' for i in range(1, 6)]

REPO_ROOT = Path(__file__).resolve().parents[2]
TACTICS_CACHE = Path(__file__).resolve().parents[1] / 'data' / 'tactics_cache' / 'analysis'
DEMO_ROOT = Path(os.getenv('ROUNDMIND_DEMOS') or REPO_ROOT / 'demos')
LOCAL_TEST_DEMO_CANDIDATES = [
    DEMO_ROOT / 'mine/test_demo.dem',
    DEMO_ROOT / 'test_demo.dem',
    REPO_ROOT / 'RoundMind_V4.2_整理' / 'P02 Demo解析与统一数据底座' / 'demos' / 'test_demo.dem',
]
PRO_DEMO_CANDIDATES = [
    ('dust2_pro', DEMO_ROOT / '9z-pari/9z-vs-parivision-m3-dust2.dem'),
    ('inferno_pro', DEMO_ROOT / '9z-pari/9z-vs-parivision-m2-inferno.dem'),
    ('mirage_pro', DEMO_ROOT / '9z-pari/9z-vs-parivision-m1-mirage.dem'),
]


def _first_existing(paths: list[Path]) -> Path | None:
    return next((p for p in paths if p.is_file()), None)


def _state(pid: str, side: str, xyz: list[float] | None, *, alive: bool = True, weapon: str = 'ak47') -> list:
    if not alive or xyz is None:
        return [pid, side, alive, None, None, None, None, None, 0 if not alive else 100, None, None]
    return [pid, side, True, xyz[0], xyz[1], xyz[2], 0.0, 0.0, 100, weapon, 0.0]


def _assert_three_layer_evidence(item: dict) -> None:
    assert 'confidence' in item
    assert 'evidence' in item
    ev = item['evidence']
    assert {'demo_record', 'geometry_approximation', 'tactical_inference'} <= ev.keys()
    alt = item.get('alternative_hypothesis')
    assert isinstance(alt, str) and len(alt.strip()) >= 8


def _base_match(map_name: str = 'de_mirage', *, end_offset_s: int = 80) -> dict:
    players = (
        [{'id': pid, 'name': f'T{i}'} for i, pid in enumerate(T_IDS, 1)]
        + [{'id': pid, 'name': f'CT{i}'} for i, pid in enumerate(CT_IDS, 1)]
    )
    roster = {**{pid: 'T' for pid in T_IDS}, **{pid: 'CT' for pid in CT_IDS}}
    live = 1000
    end = live + end_offset_s * TICK_RATE
    return {
        'schema_version': 4,
        'map': map_name,
        'header': {'map_name': map_name, 'patch_version': '14000'},
        'players': players,
        'rounds': [{
            'number': 1,
            'game_round': 4,
            'start_tick': live - 15 * TICK_RATE,
            'live_tick': live,
            'end_tick': end,
            'winner_side': 'T',
            'end_reason': 'bomb_exploded',
            'players': roster,
            'opening_kill': None,
        }],
        'kills': [],
        'damage': [],
        'shots': [],
        'utility': [],
        'trajectories': {'status': 'parsed', 'tracks': []},
        'c4': [],
        'purchases': [],
        'economy': {
            '1': {
                **{pid: {'balance': 1500.0, 'equipment': 4700.0} for pid in T_IDS},
                **{pid: {'balance': 1200.0, 'equipment': 5200.0} for pid in CT_IDS},
            }
        },
    }


def _zone_anchor(map_name: str, zone_id: str) -> list[float]:
    geom = load_map_geometry(map_name)
    assert geom is not None and zone_id in geom['zones'], f'Missing {zone_id} in {map_name}.geometry.json'
    return list(geom['zones'][zone_id]['anchor'])


def test_knowledge_base_covers_all_required_maps_and_passes_schema():
    clear_kb_cache()
    names = set(available_map_names())
    assert set(EXPECTED_MAPS) <= names

    for map_name, expected_status in EXPECTED_MAPS.items():
        errors = validate_map_entry(map_name)
        assert errors == [], f'Schema validation errors for {map_name}: {errors}'
        kb = load_map_kb(map_name)
        assert kb['pool_status'] == expected_status
        assert len(kb['callouts']) >= 15
        assert len(kb['standard_utility']) >= 6
        assert len(kb['ct_setups']) >= 2
        assert len(kb['executes']) >= 2

    active = list_maps(pool_status='active_duty')
    reserve = list_maps(pool_status='reserve')
    assert len(active) == 7
    assert {m['map'] for m in reserve} >= {'de_train', 'de_overpass'}


def test_zone_lookup_handles_coordinates_nav_places_multifloor_and_missing_honestly():
    # Missing input must explicitly report 缺采样/无法核实, never silent default/0.
    missing = lookup_zone('de_mirage', None, None)
    assert missing['status'] == 'missing_sample'
    assert '缺采样' in missing['label']
    assert missing['area'] is None
    assert missing['evidence_layer'] == 'missing'

    # Direct Valve nav_place_name uses demo_record layer.
    by_nav = lookup_zone('de_mirage', None, 'Jungle')
    assert by_nav['status'] == 'ok'
    assert by_nav['zone_id'] == 'Jungle'
    assert by_nav['area'] == 'A'
    assert by_nav['evidence_layer'] == 'demo_record'

    # Mirage world coordinates from real measured demo anchors.
    a_anchor = _zone_anchor('de_mirage', 'BombsiteA')
    hit_a = lookup_zone('de_mirage', a_anchor)
    assert hit_a['status'] == 'ok'
    assert hit_a['area'] == 'A'
    assert hit_a['evidence_layer'] == 'geometry_approximation'

    b_anchor = _zone_anchor('de_mirage', 'BombsiteB')
    hit_b = lookup_zone('de_mirage', b_anchor)
    assert hit_b['status'] == 'ok'
    assert hit_b['area'] == 'B'

    # Multi-level separation on de_nuke: BombsiteA (upper, z > -495) vs BombsiteB (lower, z < -495).
    nuke_a = _zone_anchor('de_nuke', 'BombsiteA')
    nuke_b = _zone_anchor('de_nuke', 'BombsiteB')
    res_upper = lookup_zone('de_nuke', nuke_a)
    res_lower = lookup_zone('de_nuke', nuke_b)
    assert res_upper['area'] == 'A'
    assert res_lower['area'] == 'B'

    radar_upper = world_to_radar('de_nuke', nuke_a)
    radar_lower = world_to_radar('de_nuke', nuke_b)
    assert radar_upper['layer'] == 'default'
    assert radar_lower['layer'] == 'lower'

    # Out of bounds coordinate must not silently invent a callout.
    oob = lookup_zone('de_mirage', [99999.0, -99999.0, 0.0])
    assert oob['status'] == 'out_of_bounds'
    assert oob['area'] is None


def test_standard_utility_lineup_matching_and_missing_position_honesty():
    match = _base_match('de_mirage')
    kb = load_map_kb('de_mirage')
    geom = load_map_geometry('de_mirage')

    # Pick a T-side A-site smoke from de_mirage standard_utility.
    t_smoke = next(
        u for u in kb['standard_utility']
        if u['side'] == 'T' and u['type'] == 'smokegrenade' and u['site'] == 'A'
    )
    anchor_info = geom['utility_anchors'][t_smoke['id']]
    landing = list(anchor_info['landing'])
    throw_zone = (anchor_info.get('throw_zones') or t_smoke.get('thrown_from_zones'))[0]
    throw_xyz = _zone_anchor('de_mirage', throw_zone)

    match['utility'] = [
        {
            'id': 1, 'round': 1, 'tick': 1000 + 38 * TICK_RATE,
            'actor_id': T_IDS[0], 'side': 'T', 'type': 'smokegrenade', 'weapon': 'smokegrenade',
            'action': 'throw', 'position': throw_xyz, 'projectile_id': 1, 'projectile_link': 'launch_window',
        },
        {
            'id': 2, 'round': 1, 'tick': 1000 + 42 * TICK_RATE,
            'actor_id': T_IDS[0], 'side': 'T', 'type': 'smokegrenade', 'weapon': 'smokegrenade',
            'action': 'start', 'position': [landing[0] + 25.0, landing[1] - 18.0, landing[2]],
            'duration_ticks': 18 * TICK_RATE, 'projectile_id': 1, 'projectile_link': 'entity',
        },
        {
            'id': 3, 'round': 1, 'tick': 1000 + 44 * TICK_RATE,
            'actor_id': T_IDS[1], 'side': 'T', 'type': 'flashbang', 'weapon': 'flashbang',
            'action': 'detonate', 'position': None,
        },
    ]

    report = match_round_utility(match, 1)
    assert report['available'] is True
    assert report['matched_count'] == 1
    assert report['missing_position_count'] == 1

    matched = report['matched'][0]
    assert matched['matched_lineup_id'] == t_smoke['id']
    assert matched['confidence'] >= 0.75
    _assert_three_layer_evidence(matched)

    missing_item = next(i for i in report['items'] if i['status'] == 'missing_position')
    assert '缺落点坐标' in missing_item['label']


def test_t_strategy_archetypes_rush_execute_split_fake_default_contact_and_save():
    mirage_geom = load_map_geometry('de_mirage')
    mirage_kb = load_map_kb('de_mirage')
    b_site = _zone_anchor('de_mirage', 'BombsiteB')
    apps = _zone_anchor('de_mirage', 'Apartments')
    a_site = _zone_anchor('de_mirage', 'BombsiteA')
    tramp = _zone_anchor('de_mirage', 'TRamp')
    palace = _zone_anchor('de_mirage', 'PalaceInterior')
    conn = _zone_anchor('de_mirage', 'Connector')
    top_mid = _zone_anchor('de_mirage', 'TopofMid')
    under = _zone_anchor('de_mirage', 'Underpass')
    tspawn = _zone_anchor('de_mirage', 'TSpawn')
    jungle = _zone_anchor('de_mirage', 'Jungle')
    ct_b = _zone_anchor('de_mirage', 'Shop')

    def ct_212_states():
        return [
            _state(CT_IDS[0], 'CT', a_site),
            _state(CT_IDS[1], 'CT', jungle),
            _state(CT_IDS[2], 'CT', _zone_anchor('de_mirage', 'SnipersNest')),
            _state(CT_IDS[3], 'CT', b_site),
            _state(CT_IDS[4], 'CT', ct_b),
        ]

    # 1. RUSH B: 4 Ts enter BombsiteB by +15s and plant at +21s.
    m_rush = _base_match('de_mirage', end_offset_s=45)
    live = m_rush['rounds'][0]['live_tick']
    m_rush['c4'] = [{'id': 1, 'kind': 'c4', 'action': 'bomb_planted', 'round': 1,
                     'tick': live + 21 * TICK_RATE, 'actor_id': T_IDS[0], 'side': 'T', 'position': b_site}]
    frames_rush = {
        1: {
            live + 12 * TICK_RATE: [*(_state(pid, 'T', apps) for pid in T_IDS), *ct_212_states()],
            live + 16 * TICK_RATE: [*(_state(pid, 'T', b_site) for pid in T_IDS[:4]), _state(T_IDS[4], 'T', apps), *ct_212_states()],
            live + 24 * TICK_RATE: [*(_state(pid, 'T', b_site) for pid in T_IDS[:4]), _state(T_IDS[4], 'T', b_site), *ct_212_states()],
        }
    }
    res_rush = analyze_round_tactics(m_rush, 1, frames_rush)
    assert res_rush['t_strategy']['archetype'] == 'rush'
    assert res_rush['t_strategy']['target_site'] == 'B'
    _assert_three_layer_evidence(res_rush['t_strategy'])

    # 2. EXECUTE A: 3 matched A-site execute smokes at +44..46s followed by T push from TRamp + plant.
    m_exec = _base_match('de_mirage', end_offset_s=85)
    a_smokes = [
        u for u in mirage_kb['standard_utility']
        if u['side'] == 'T' and u['site'] == 'A' and u['type'] == 'smokegrenade'
    ][:3]
    assert len(a_smokes) >= 2
    for idx, sm in enumerate(a_smokes, 1):
        land = list(mirage_geom['utility_anchors'][sm['id']]['landing'])
        m_exec['utility'].append({
            'id': idx, 'round': 1, 'tick': live + (44 + idx) * TICK_RATE,
            'actor_id': T_IDS[idx - 1], 'side': 'T', 'type': 'smokegrenade', 'weapon': 'smokegrenade',
            'action': 'start', 'position': land, 'duration_ticks': 18 * TICK_RATE,
        })
    m_exec['c4'] = [{'id': 1, 'kind': 'c4', 'action': 'bomb_planted', 'round': 1,
                     'tick': live + 55 * TICK_RATE, 'actor_id': T_IDS[0], 'side': 'T', 'position': a_site}]
    frames_exec = {
        1: {
            live + 12 * TICK_RATE: [_state(T_IDS[0], 'T', tramp), _state(T_IDS[1], 'T', palace),
                                    _state(T_IDS[2], 'T', top_mid), _state(T_IDS[3], 'T', under),
                                    _state(T_IDS[4], 'T', tspawn), *ct_212_states()],
            live + 20 * TICK_RATE: [_state(T_IDS[0], 'T', tramp), _state(T_IDS[1], 'T', palace),
                                    _state(T_IDS[2], 'T', tramp), _state(T_IDS[3], 'T', tspawn),
                                    _state(T_IDS[4], 'T', tspawn), *ct_212_states()],
            live + 50 * TICK_RATE: [*(_state(pid, 'T', a_site) for pid in T_IDS[:4]), _state(T_IDS[4], 'T', palace), *ct_212_states()],
        }
    }
    res_exec = analyze_round_tactics(m_exec, 1, frames_exec)
    assert res_exec['t_strategy']['archetype'] == 'execute'
    assert res_exec['t_strategy']['target_site'] == 'A'
    assert len(res_exec['utility_lineups']['matched']) >= 2
    _assert_three_layer_evidence(res_exec['t_strategy'])

    # 3. SPLIT A: simultaneous entries from Connector (mid/connector) AND TRamp/Palace (A main).
    m_split = _base_match('de_mirage', end_offset_s=80)
    m_split['c4'] = [{'id': 1, 'kind': 'c4', 'action': 'bomb_planted', 'round': 1,
                      'tick': live + 46 * TICK_RATE, 'actor_id': T_IDS[0], 'side': 'T', 'position': a_site}]
    frames_split = {
        1: {
            live + 12 * TICK_RATE: [_state(T_IDS[0], 'T', tramp), _state(T_IDS[1], 'T', palace),
                                    _state(T_IDS[2], 'T', top_mid), _state(T_IDS[3], 'T', top_mid),
                                    _state(T_IDS[4], 'T', under), *ct_212_states()],
            live + 32 * TICK_RATE: [_state(T_IDS[0], 'T', tramp), _state(T_IDS[1], 'T', palace),
                                    _state(T_IDS[2], 'T', conn), _state(T_IDS[3], 'T', conn),
                                    _state(T_IDS[4], 'T', top_mid), *ct_212_states()],
            live + 40 * TICK_RATE: [_state(T_IDS[0], 'T', a_site), _state(T_IDS[1], 'T', a_site),
                                    _state(T_IDS[2], 'T', jungle), _state(T_IDS[3], 'T', a_site),
                                    _state(T_IDS[4], 'T', conn), *ct_212_states()],
        }
    }
    res_split = analyze_round_tactics(m_split, 1, frames_split)
    assert res_split['t_strategy']['archetype'] == 'split'
    assert res_split['t_strategy']['target_site'] == 'A'

    # 4. FAKE B -> A: 2 smokes thrown on B at +35s by 1 lurker while 4 Ts take and plant A at +50s.
    m_fake = _base_match('de_mirage', end_offset_s=85)
    m_fake['utility'] = [
        {'id': 1, 'round': 1, 'tick': live + 35 * TICK_RATE, 'actor_id': T_IDS[4], 'side': 'T',
         'type': 'smokegrenade', 'weapon': 'smokegrenade', 'action': 'start', 'position': b_site, 'duration_ticks': 1152},
        {'id': 2, 'round': 1, 'tick': live + 36 * TICK_RATE, 'actor_id': T_IDS[4], 'side': 'T',
         'type': 'flashbang', 'weapon': 'flashbang', 'action': 'detonate', 'position': b_site},
    ]
    m_fake['c4'] = [{'id': 1, 'kind': 'c4', 'action': 'bomb_planted', 'round': 1,
                     'tick': live + 50 * TICK_RATE, 'actor_id': T_IDS[0], 'side': 'T', 'position': a_site}]
    frames_fake = {
        1: {
            live + 12 * TICK_RATE: [_state(T_IDS[4], 'T', apps), *(_state(pid, 'T', tspawn) for pid in T_IDS[:4]), *ct_212_states()],
            live + 36 * TICK_RATE: [_state(T_IDS[4], 'T', apps), *(_state(pid, 'T', tramp) for pid in T_IDS[:4]), *ct_212_states()],
            live + 48 * TICK_RATE: [_state(T_IDS[4], 'T', under), *(_state(pid, 'T', a_site) for pid in T_IDS[:4]), *ct_212_states()],
        }
    }
    res_fake = analyze_round_tactics(m_fake, 1, frames_fake)
    assert res_fake['t_strategy']['archetype'] == 'fake'
    assert res_fake['t_strategy']['fake_site'] == 'B'
    assert res_fake['t_strategy']['target_site'] == 'A'

    # 5. CONTACT LATE: zero smokes, Ts hold passive then walk out A at +54s.
    m_contact = _base_match('de_mirage', end_offset_s=85)
    m_contact['c4'] = [{'id': 1, 'kind': 'c4', 'action': 'bomb_planted', 'round': 1,
                        'tick': live + 60 * TICK_RATE, 'actor_id': T_IDS[0], 'side': 'T', 'position': a_site}]
    frames_contact = {
        1: {
            live + 12 * TICK_RATE: [*(_state(pid, 'T', tspawn) for pid in T_IDS), *ct_212_states()],
            live + 35 * TICK_RATE: [*(_state(pid, 'T', tspawn) for pid in T_IDS), *ct_212_states()],
            live + 55 * TICK_RATE: [*(_state(pid, 'T', a_site) for pid in T_IDS[:4]), _state(T_IDS[4], 'T', tramp), *ct_212_states()],
        }
    }
    res_contact = analyze_round_tactics(m_contact, 1, frames_contact)
    assert res_contact['t_strategy']['archetype'] == 'contact_late'

    # 6. SAVE: 3 Ts die early in mid, remaining 2 Ts retreat to TSpawn until 115s timer expires (CT win).
    m_save = _base_match('de_mirage', end_offset_s=115)
    m_save['rounds'][0]['winner_side'] = 'CT'
    m_save['rounds'][0]['end_reason'] = 'target_saved'
    m_save['kills'] = [
        {'id': idx, 'round': 1, 'tick': live + (18 + idx) * TICK_RATE, 'actor_id': CT_IDS[0], 'side': 'CT',
         'victim_id': T_IDS[idx - 1], 'victim_side': 'T', 'enemy': True, 'weapon': 'm4a1_silencer',
         'headshot': True, 'position': conn, 'victim_position': top_mid}
        for idx in (1, 2, 3)
    ]
    frames_save = {
        1: {
            live + 12 * TICK_RATE: [*(_state(pid, 'T', top_mid) for pid in T_IDS[:3]),
                                    *(_state(pid, 'T', tspawn) for pid in T_IDS[3:]), *ct_212_states()],
            live + 90 * TICK_RATE: [*(_state(pid, 'T', None, alive=False) for pid in T_IDS[:3]),
                                    *(_state(pid, 'T', tspawn) for pid in T_IDS[3:]), *ct_212_states()],
            live + 115 * TICK_RATE: [*(_state(pid, 'T', None, alive=False) for pid in T_IDS[:3]),
                                     *(_state(pid, 'T', tspawn) for pid in T_IDS[3:]), *ct_212_states()],
        }
    }
    res_save = analyze_round_tactics(m_save, 1, frames_save)
    assert res_save['t_strategy']['archetype'] == 'save'

    # 7. DEFAULT: Ts spread across 3 lanes (Apps, Mid, Palace) and win round via picks at +28s without site execute/plant.
    m_def = _base_match('de_mirage', end_offset_s=50)
    m_def['rounds'][0]['end_reason'] = 't_killed_ct'
    frames_def = {
        1: {
            live + 14 * TICK_RATE: [
                _state(T_IDS[0], 'T', palace), _state(T_IDS[1], 'T', top_mid),
                _state(T_IDS[2], 'T', under), _state(T_IDS[3], 'T', apps),
                _state(T_IDS[4], 'T', tramp), *ct_212_states(),
            ],
            live + 24 * TICK_RATE: [
                _state(T_IDS[0], 'T', palace), _state(T_IDS[1], 'T', top_mid),
                _state(T_IDS[2], 'T', under), _state(T_IDS[3], 'T', apps),
                _state(T_IDS[4], 'T', tramp), *ct_212_states(),
            ],
        }
    }
    res_def = analyze_round_tactics(m_def, 1, frames_def)
    assert res_def['t_strategy']['archetype'] == 'default'


def test_ct_setup_stack_early_push_rotation_latency_and_missing_replay():
    match = _base_match('de_mirage', end_offset_s=75)
    live = match['rounds'][0]['live_tick']
    a_site = _zone_anchor('de_mirage', 'BombsiteA')
    b_site = _zone_anchor('de_mirage', 'BombsiteB')
    shop = _zone_anchor('de_mirage', 'Shop')
    top_mid = _zone_anchor('de_mirage', 'TopofMid')
    ct_spawn = _zone_anchor('de_mirage', 'CTSpawn')
    tspawn = _zone_anchor('de_mirage', 'TSpawn')

    # Without replay: CT setup and map control must report missing_sample / 缺采样, never fake 0-0-0!
    no_replay_res = analyze_round_tactics(match, 1, None)
    assert no_replay_res['ct_setup']['status'] == 'missing_sample'
    assert no_replay_res['ct_setup']['formation'] is None
    assert '缺' in no_replay_res['ct_setup']['name_zh']
    assert no_replay_res['map_control']['sampling_status'] == 'missing_replay'

    # With replay: 1A - 1Mid(pushing TopofMid!) - 3B stack, followed by A bomb plant at +40s and B->A rotation!
    match['c4'] = [{'id': 1, 'kind': 'c4', 'action': 'bomb_planted', 'round': 1,
                    'tick': live + 40 * TICK_RATE, 'actor_id': T_IDS[0], 'side': 'T', 'position': a_site}]
    frames = {
        1: {
            live + 12 * TICK_RATE: [
                *(_state(pid, 'T', tspawn) for pid in T_IDS),
                _state(CT_IDS[0], 'CT', a_site),
                _state(CT_IDS[1], 'CT', top_mid),  # Early forward push!
                _state(CT_IDS[2], 'CT', b_site),
                _state(CT_IDS[3], 'CT', b_site),
                _state(CT_IDS[4], 'CT', shop),
            ],
            live + 20 * TICK_RATE: [
                *(_state(pid, 'T', tspawn) for pid in T_IDS),
                _state(CT_IDS[0], 'CT', a_site),
                _state(CT_IDS[1], 'CT', top_mid),
                _state(CT_IDS[2], 'CT', b_site),
                _state(CT_IDS[3], 'CT', b_site),
                _state(CT_IDS[4], 'CT', shop),
            ],
            live + 40 * TICK_RATE: [
                *(_state(pid, 'T', a_site) for pid in T_IDS[:3]),
                *(_state(pid, 'T', tspawn) for pid in T_IDS[3:]),
                _state(CT_IDS[0], 'CT', None, alive=False),
                _state(CT_IDS[1], 'CT', top_mid),
                _state(CT_IDS[2], 'CT', b_site),
                _state(CT_IDS[3], 'CT', b_site),
                _state(CT_IDS[4], 'CT', shop),
            ],
            live + 43 * TICK_RATE: [
                *(_state(pid, 'T', a_site) for pid in T_IDS[:3]),
                *(_state(pid, 'T', tspawn) for pid in T_IDS[3:]),
                _state(CT_IDS[0], 'CT', None, alive=False),
                _state(CT_IDS[1], 'CT', ct_spawn),
                _state(CT_IDS[2], 'CT', ct_spawn),
                _state(CT_IDS[3], 'CT', b_site),
                _state(CT_IDS[4], 'CT', shop),
            ],
            live + 48 * TICK_RATE: [
                *(_state(pid, 'T', a_site) for pid in T_IDS[:3]),
                *(_state(pid, 'T', tspawn) for pid in T_IDS[3:]),
                _state(CT_IDS[0], 'CT', None, alive=False),
                _state(CT_IDS[1], 'CT', a_site),
                _state(CT_IDS[2], 'CT', a_site),
                _state(CT_IDS[3], 'CT', ct_spawn),
                _state(CT_IDS[4], 'CT', ct_spawn),
            ],
        }
    }
    res = analyze_round_tactics(match, 1, frames)
    ct = res['ct_setup']
    assert ct['status'] == 'ok'
    assert ct['formation'] == '1-1-3'
    assert ct['stack']['detected'] is True
    assert ct['stack']['site'] == 'B'
    assert ct['stack']['count'] == 3
    assert any(p['player_id'] == CT_IDS[1] and p['zone_id'] == 'TopofMid' for p in ct['early_pushes'])
    assert ct['rotations']['status'] == 'sampled'
    assert ct['rotations']['median_departure_s'] == 5.5
    assert ct['rotations']['median_arrival_s'] == 8.0
    assert res['post_plant_retake']['planted'] is True
    assert res['post_plant_retake']['ct_decision'] == 'retake_attempt'
    _assert_three_layer_evidence(ct)


def test_tactics_fastapi_endpoints(monkeypatch, tmp_path):
    monkeypatch.setattr(analysis_web, 'CACHE', tmp_path)
    digest = 'b' * 64
    match = _base_match('de_mirage')
    with gzip.open(tmp_path / f'v4-{digest}.json.gz', 'wt', encoding='utf-8') as stream:
        json.dump(match, stream)

    with TestClient(analysis_web.app, base_url='http://localhost') as client:
        maps_resp = client.get('/api/tactics/maps')
        assert maps_resp.status_code == 200
        body = maps_resp.json()
        assert body['summary']['active_duty'] == 7
        assert body['summary']['reserve'] >= 2

        mirage_resp = client.get('/api/tactics/maps/mirage?include_geometry=true')
        assert mirage_resp.status_code == 200
        m_body = mirage_resp.json()
        assert m_body['map'] == 'de_mirage'
        assert 'geometry' in m_body and 'zones' in m_body['geometry']

        assert client.get('/api/tactics/maps/de_nonexistent').status_code == 404

        anchor = m_body['geometry']['zones']['Jungle']['anchor']
        lk = client.get(f"/api/tactics/maps/de_mirage/lookup?x={anchor[0]}&y={anchor[1]}&z={anchor[2]}")
        assert lk.status_code == 200
        assert lk.json()['zone']['area'] == 'A'

        tac = client.get(f'/api/analysis/{digest}/tactics')
        assert client.get(f'/api/analysis/{digest}/tactics?side=T').status_code == 422
        assert client.get(f'/api/analysis/{digest}/tactics?team=A&side=T').status_code == 200
        assert tac.status_code == 200
        tac_body = tac.json()
        assert tac_body['map'] == 'de_mirage'
        assert len(tac_body['rounds']) == 1
        assert tac_body['rounds'][0]['t_strategy']['archetype'] in T_ARCHETYPES

        rnd_resp = client.get(f'/api/analysis/{digest}/tactics/rounds/1')
        assert rnd_resp.status_code == 200
        assert 'map_control' in rnd_resp.json()
        assert client.get(f'/api/analysis/{digest}/tactics/rounds/99').status_code == 404

        players_resp = client.get(f'/api/analysis/{digest}/tactics/players')
        assert players_resp.status_code == 200
        assert players_resp.json()['player_count'] == 10
        p1_resp = client.get(f'/api/analysis/{digest}/tactics/players?player={T_IDS[0]}')
        assert p1_resp.status_code == 200
        assert len(p1_resp.json()['players']) == 1
        assert client.get('/api/analysis/' + digest + '/tactics/players?player=nonexistent').status_code == 404


def test_player_map_position_roles_and_route_shortcoming_diagnostics():
    match = _base_match('de_mirage', end_offset_s=80)
    live = match['rounds'][0]['live_tick']
    a_site = _zone_anchor('de_mirage', 'BombsiteA')
    tramp = _zone_anchor('de_mirage', 'TRamp')
    palace = _zone_anchor('de_mirage', 'PalaceInterior')
    apps = _zone_anchor('de_mirage', 'Apartments')
    top_mid = _zone_anchor('de_mirage', 'TopofMid')
    window = _zone_anchor('de_mirage', 'SnipersNest')
    jungle = _zone_anchor('de_mirage', 'Jungle')
    b_site = _zone_anchor('de_mirage', 'BombsiteB')
    shop = _zone_anchor('de_mirage', 'Shop')

    # Setup:
    # - CT1 over-pushes TopofMid at +14s and dies untraded (`ct_overpush_untraded_death`).
    # - T1 dry-peeks BombsiteA at +36s without any active smoke or flash (`t_dry_peek_without_utility`).
    # - T5 lurks far away in Apartments while T1..T4 execute A at +42s and lose 2 teammates without T5 engaging (`lurker_late_desync_on_execute`).
    # - CT2 fires AWP from SnipersNest (`中窗主狙/中路架点位`).
    # - CT4 & CT5 anchor B site (`B 区二楼/超市死守主点人`) and do not rotate for >=10s after A execute wave (`ct_slow_rotation_trigger`).
    match['shots'] = [
        {'id': i, 'round': 1, 'tick': live + (20 + i) * TICK_RATE, 'actor_id': CT_IDS[1], 'side': 'CT',
         'weapon': 'awp', 'position': window, 'speed': 0.0}
        for i in range(1, 5)
    ]
    match['kills'] = [
        # 1) CT1 pushed TopofMid and died untraded at +14s.
        {'id': 1, 'round': 1, 'tick': live + 14 * TICK_RATE, 'actor_id': T_IDS[0], 'side': 'T',
         'victim_id': CT_IDS[0], 'victim_side': 'CT', 'enemy': True, 'weapon': 'ak47', 'headshot': True,
         'position': top_mid, 'victim_position': top_mid},
        # 2) T1 dry-peeks A site at +34s with zero smokes/flashes active and dies untraded!
        {'id': 2, 'round': 1, 'tick': live + 34 * TICK_RATE, 'actor_id': CT_IDS[2], 'side': 'CT',
         'victim_id': T_IDS[0], 'victim_side': 'T', 'enemy': True, 'weapon': 'm4a1_silencer', 'headshot': True,
         'position': a_site, 'victim_position': tramp},
        # 3 & 4) Pack T2 & T3 die during A execute at +45s..+47s while T5 stays far in Apartments!
        {'id': 3, 'round': 1, 'tick': live + 45 * TICK_RATE, 'actor_id': CT_IDS[2], 'side': 'CT',
         'victim_id': T_IDS[1], 'victim_side': 'T', 'enemy': True, 'weapon': 'm4a1_silencer', 'headshot': False,
         'position': a_site, 'victim_position': a_site},
        {'id': 4, 'round': 1, 'tick': live + 47 * TICK_RATE, 'actor_id': CT_IDS[1], 'side': 'CT',
         'victim_id': T_IDS[2], 'victim_side': 'T', 'enemy': True, 'weapon': 'awp', 'headshot': False,
         'position': jungle, 'victim_position': a_site},
    ]
    match['rounds'][0]['opening_kill'] = 1
    match['rounds'][0]['winner_side'] = 'CT'
    match['utility'] = [
        # Two T execute smokes land on A at +42s and +43s (after T1's dry peek at +34s!).
        {'id': 1, 'round': 1, 'tick': live + 42 * TICK_RATE, 'actor_id': T_IDS[1], 'side': 'T',
         'type': 'smokegrenade', 'weapon': 'smokegrenade', 'action': 'start', 'position': a_site, 'duration_ticks': 1152},
        {'id': 2, 'round': 1, 'tick': live + 43 * TICK_RATE, 'actor_id': T_IDS[2], 'side': 'T',
         'type': 'smokegrenade', 'weapon': 'smokegrenade', 'action': 'start', 'position': jungle, 'duration_ticks': 1152},
        # Team-blind flash by T4 without enemy blind.
        {'id': 3, 'round': 1, 'tick': live + 44 * TICK_RATE, 'actor_id': T_IDS[3], 'side': 'T',
         'type': 'flashbang', 'weapon': 'flashbang', 'action': 'blind', 'position': tramp,
         'victim_id': T_IDS[1], 'victim_side': 'T', 'relationship': 'team', 'blind_seconds': 2.3},
    ]

    frames = {
        1: {
            live + 12 * TICK_RATE: [
                _state(T_IDS[0], 'T', top_mid),
                _state(T_IDS[1], 'T', tramp),
                _state(T_IDS[2], 'T', palace),
                _state(T_IDS[3], 'T', tramp),
                _state(T_IDS[4], 'T', apps),  # T5 lurker in B Apartments!
                _state(CT_IDS[0], 'CT', top_mid),  # CT1 overpushing TopofMid
                _state(CT_IDS[1], 'CT', window, weapon='awp'),
                _state(CT_IDS[2], 'CT', a_site),
                _state(CT_IDS[3], 'CT', b_site),
                _state(CT_IDS[4], 'CT', shop),
            ],
            live + 22 * TICK_RATE: [
                _state(T_IDS[0], 'T', tramp),
                _state(T_IDS[1], 'T', tramp),
                _state(T_IDS[2], 'T', palace),
                _state(T_IDS[3], 'T', tramp),
                _state(T_IDS[4], 'T', apps),
                _state(CT_IDS[0], 'CT', None, alive=False),
                _state(CT_IDS[1], 'CT', window, weapon='awp'),
                _state(CT_IDS[2], 'CT', a_site),
                _state(CT_IDS[3], 'CT', b_site),
                _state(CT_IDS[4], 'CT', shop),
            ],
            live + 43 * TICK_RATE: [
                _state(T_IDS[0], 'T', None, alive=False),
                _state(T_IDS[1], 'T', a_site),
                _state(T_IDS[2], 'T', a_site),
                _state(T_IDS[3], 'T', a_site),
                _state(T_IDS[4], 'T', apps),
                _state(CT_IDS[0], 'CT', None, alive=False),
                _state(CT_IDS[1], 'CT', jungle, weapon='awp'),
                _state(CT_IDS[2], 'CT', a_site),
                _state(CT_IDS[3], 'CT', b_site),
                _state(CT_IDS[4], 'CT', shop),
            ],
            live + 56 * TICK_RATE: [
                _state(T_IDS[0], 'T', None, alive=False),
                _state(T_IDS[1], 'T', None, alive=False),
                _state(T_IDS[2], 'T', None, alive=False),
                _state(T_IDS[3], 'T', a_site),
                _state(T_IDS[4], 'T', apps),
                _state(CT_IDS[0], 'CT', None, alive=False),
                _state(CT_IDS[1], 'CT', jungle, weapon='awp'),
                _state(CT_IDS[2], 'CT', a_site),
                _state(CT_IDS[3], 'CT', jungle),  # Departed B late (+13s after +43s trigger)
                _state(CT_IDS[4], 'CT', shop),
            ],
        }
    }

    report = analyze_match_tactics(match, frames)
    by_pid = {p['player_id']: p for p in report['player_roles']['players']}

    # Verify map-specific position titles & pro roles!
    assert by_pid[T_IDS[4]]['t_role']['pro_role'] == 'lurker'
    assert '自由人' in by_pid[T_IDS[4]]['t_role']['map_route_title_zh']
    assert by_pid[T_IDS[0]]['t_role']['pro_role'] == 'entry_rifler'
    assert by_pid[CT_IDS[1]]['ct_role']['pro_role'] == 'awp_rotator'
    assert '主狙' in by_pid[CT_IDS[1]]['ct_role']['map_position_title_zh']
    assert by_pid[CT_IDS[3]]['ct_role']['pro_role'] == 'site_anchor'
    assert 'B 区' in by_pid[CT_IDS[3]]['ct_role']['map_position_title_zh']

    # Verify shortcoming diagnostics with [回合 · tick] citations and alternative hypotheses!
    ct1_codes = {s['code'] for s in by_pid[CT_IDS[0]]['shortcomings']}
    assert 'ct_overpush_untraded_death' in ct1_codes

    t1_codes = {s['code'] for s in by_pid[T_IDS[0]]['shortcomings']}
    assert 't_dry_peek_without_utility' in t1_codes

    t5_codes = {s['code'] for s in by_pid[T_IDS[4]]['shortcomings']}
    assert 'lurker_late_desync_on_execute' in t5_codes

    t4_codes = {s['code'] for s in by_pid[T_IDS[3]]['shortcomings']}
    assert 'team_flash_without_enemy_blind' in t4_codes

    for p in by_pid.values():
        for group in p['shortcomings']:
            assert '第 1 回合 · tick' in group['summary_zh']
            assert len(group['alternative_hypothesis']) >= 8
            for inc in group['incidents']:
                assert inc['citation'].startswith('[第 1 回合 · tick ')


def _load_or_analyze_real_demo(label: str, demo_path: Path) -> tuple[str, dict, Path]:
    TACTICS_CACHE.mkdir(parents=True, exist_ok=True)
    old_cache = analysis_web.CACHE
    try:
        analysis_web.CACHE = TACTICS_CACHE
        h = hashlib.sha256()
        with demo_path.open('rb') as stream:
            while chunk := stream.read(4 * 1024 * 1024):
                h.update(chunk)
        digest = h.hexdigest()
        match, _ = analysis_web.analyze(demo_path, digest)
        return digest, match, replay_path(TACTICS_CACHE, digest)
    finally:
        analysis_web.CACHE = old_cache


def test_real_local_mirage_test_demo():
    pytest.importorskip('demoparser2')
    demo_path = _first_existing(LOCAL_TEST_DEMO_CANDIDATES)
    if demo_path is None:
        pytest.skip('local test_demo.dem not present on this machine')

    digest, match, archive = _load_or_analyze_real_demo('mirage_test', demo_path)
    assert match['map'] == 'de_mirage'
    report = analyze_match_tactics(match, archive, include_timeline=True)
    assert report['knowledge_base_available'] is True
    assert report['geometry_available'] is True
    assert report['replay_coverage']['sampled_rounds'] == len(match['rounds'])

    for rnd in report['rounds']:
        assert rnd['t_strategy']['archetype'] in T_ARCHETYPES
        _assert_three_layer_evidence(rnd['t_strategy'])
        if rnd['ct_setup']['status'] == 'ok':
            _assert_three_layer_evidence(rnd['ct_setup'])
        assert rnd['map_control']['sampling_status'] == 'sampled'
        assert len(rnd['map_control']['slices']) >= 2


def test_real_pro_demo_tactical_analysis():
    pytest.importorskip('demoparser2')
    found = next(((label, path) for label, path in PRO_DEMO_CANDIDATES if path.is_file()), None)
    if found is None:
        pytest.skip('local pro CS2 demo not present on this machine')

    label, demo_path = found
    digest, match, archive = _load_or_analyze_real_demo(label, demo_path)
    report = analyze_match_tactics(match, archive, include_timeline=False)
    assert report['knowledge_base_available'] is True
    assert len(report['rounds']) >= 13
    assert report['replay_coverage']['sampled_rounds'] == len(report['rounds'])

    overall = report['summary']['overall']
    assert overall['t_rounds'] == len(report['rounds'])
    # A full pro match must recognize multiple distinct tactical archetypes and matched standard utility lineups.
    observed_archetypes = {row['archetype'] for row in overall['t_strategy_breakdown']}
    assert len(observed_archetypes) >= 2
    assert len(overall['top_matched_utility_lineups']) >= 1
    assert overall['ct_sampled_formation_rounds'] >= 10
    assert 'team_A' in report['summary'] and 'team_B' in report['summary']

    # Spot-check detailed single-round timeline on round 1.
    r1 = analyze_round_tactics(match, 1, archive, include_timeline=True)
    assert r1 is not None
    assert r1['map_control']['sampling_status'] == 'sampled'
    _assert_three_layer_evidence(r1['t_strategy'])


def test_player_samples_are_individual_and_scoped_to_selected_rounds():
    match = _base_match()
    live = match['rounds'][0]['live_tick']
    match['shots'] = [
        {'round': 2, 'actor_id': T_IDS[0], 'side': 'T', 'weapon': 'awp', 'tick': 99999 + i}
        for i in range(8)
    ]
    frames = {1: {live + 12 * TICK_RATE: [
        _state(CT_IDS[0], 'CT', _zone_anchor('de_mirage', 'BombsiteB')),
    ]}}
    report = analyze_match_tactics(match, frames, round_number=1)
    by_pid = {p['player_id']: p for p in report['player_roles']['players']}
    absent = by_pid[CT_IDS[1]]
    assert absent['sampled_rounds']['CT'] == 0
    assert absent['ct_role']['pro_role'] == 'insufficient_sample'
    assert absent['ct_role']['confidence'] is None
    role = by_pid[CT_IDS[0]]['ct_role']
    _assert_three_layer_evidence(role)
    assert role['supporting_rounds'] == 1
    assert role['evidence']['demo_record']['events'][0]['tick'] == live + 12 * TICK_RATE
    assert by_pid[T_IDS[0]]['t_role']['pro_role'] == 'insufficient_sample'
    assert by_pid[T_IDS[0]]['t_role']['primary_weapon'] is None


def test_role_title_respects_zone_frequency_and_current_map_keys():
    from collector.tactics.player_roles import _pick_ct_map_title, _pick_t_map_title
    assert 'B 区' in _pick_ct_map_title('de_mirage', ['BombsiteB', 'SnipersNest'], 'B', False, 0)[0]
    assert 'A 厅' in _pick_t_map_title('de_ancient', ['MainHall', 'BLane'], 'entry_rifler')[0]
    assert 'A 外' in _pick_t_map_title('de_anubis', ['Main'], 'entry_rifler')[0]
    assert 'A 大' in _pick_t_map_title('de_overpass', ['Restroom'], 'entry_rifler')[0]


def test_role_trade_once_for_two_teammates_and_entry_once_per_round():
    match = _base_match()
    live = match['rounds'][0]['live_tick']
    def kill(n, attacker, target, side, victim_side):
        return {'id': n, 'tick': live + (10 + n) * TICK_RATE, 'round': 1,
                'actor_id': attacker, 'victim_id': target, 'side': side, 'victim_side': victim_side,
                'enemy': True, 'weapon': 'ak47', 'headshot': False,
                'position': _zone_anchor('de_mirage', 'BombsiteB'),
                'victim_position': _zone_anchor('de_mirage', 'BombsiteB')}
    match['kills'] = [
        kill(1, T_IDS[0], CT_IDS[0], 'T', 'CT'),
        kill(2, CT_IDS[1], T_IDS[0], 'CT', 'T'),
        kill(3, CT_IDS[1], T_IDS[1], 'CT', 'T'),
        kill(4, T_IDS[2], CT_IDS[1], 'T', 'CT'),
    ]
    report = analyze_match_tactics(match)
    by_pid = {p['player_id']: p for p in report['player_roles']['players']}
    assert by_pid[T_IDS[0]]['t_role']['metrics']['entry_attempts'] == 1
    assert by_pid[T_IDS[2]]['t_role']['metrics']['trade_kills'] == 1
    assert by_pid[T_IDS[2]]['t_role']['pro_role'] == 'pack_trader_rifler'
    assert by_pid[T_IDS[2]]['t_role']['evidence']['demo_record']['events'][0]['tick'] == live + 14 * TICK_RATE


def test_zone_cache_keeps_caller_edits_private_and_invalidates_maps():
    from collector.tactics import zones

    clear_kb_cache()
    xyz = _zone_anchor('de_nuke', 'BombsiteA')
    original = lookup_zone('de_nuke', xyz)
    first = lookup_zone(' NUKE ', xyz)
    assert first == original and first is not original
    first['zone_id'] = 'user-annotation'
    assert lookup_zone('de_nuke', xyz) == original
    assert zones._lookup_cached.cache_info().hits >= 2
    clear_kb_cache()
    assert zones._lookup_cached.cache_info().currsize == 0
    assert zones._compiled_map_index.cache_info().currsize == 0


def test_spatial_candidates_match_full_scan_on_nine_maps(monkeypatch):
    from collector.tactics import zones

    class AllCandidates:
        def __init__(self, ids):
            self.ids = list(ids)

        def get(self, cell, default):
            return self.ids

    for name in EXPECTED_MAPS:
        index = zones._compiled_map_index(name)
        samples = []
        for zone in index['zones'].values():
            x, y, z = zone['anchor']
            vx, vy = zone['polygon'][0][:2]
            radius = zone['radius']
            samples.extend([
                (x, y, z), (vx, vy), (vx, vy, z),
                (x - radius * 1.85, y, z), (x, y + radius * 1.45, z),
                (x, y, z + 130), (x, y, z - 130),
                (int(x // 384) * 384, int(y // 384) * 384, z),
            ])
        actual = [lookup_zone(name, pos) for pos in samples]
        with monkeypatch.context() as patch:
            subzones = [cid for cid, c in index['callouts'].items() if not c['nav_place']]
            patch.setitem(index, 'fine_cells', AllCandidates(subzones))
            patch.setitem(index, 'polygon_cells', AllCandidates(index['zones']))
            patch.setitem(index, 'radius_cells', AllCandidates(index['zones']))
            expected = [zones._resolve_zone(name, zones._valid_xyz(pos), '') for pos in samples]
        assert actual == expected, name
