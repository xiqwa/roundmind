"""Synthetic hand-verified tests and real CS2 demo verification for collector.coach."""
from __future__ import annotations

import gzip
import hashlib
import json
import re
import os
from pathlib import Path
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

pytest.importorskip('demoparser2')

from collector import analysis_web
from collector.coach import (
    COACH_DEFINITION_VERSION,
    DEGRADED_ECONOMY_NOTE,
    HONESTY_ROLE_STATEMENT,
    NO_PRO_BASELINE_NOTE,
    RATING_DISCLOSURE,
    coach_report,
    duels_report,
    economy_report,
    macro_report,
    roles_report,
    utility_coach_report,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRATCH_DEMOS = Path(os.getenv('ROUNDMIND_DEMOS') or REPO_ROOT / 'demos')
REAL_MIRAGE = (
    SCRATCH_DEMOS / 'mine' / 'test_demo.dem'
    if (SCRATCH_DEMOS / 'mine' / 'test_demo.dem').is_file()
    else REPO_ROOT / 'demos' / 'test_demo.dem'
)
if not REAL_MIRAGE.is_file():
    REAL_MIRAGE = (REPO_ROOT / 'RoundMind_V4.2_整理' / 'P02 Demo解析与统一数据底座'
                   / 'demos' / 'test_demo.dem')
REAL_PRO_DUST2 = SCRATCH_DEMOS / '9z-pari' / '9z-vs-parivision-m3-dust2.dem'
LOCAL_TEST_CACHE = Path(__file__).resolve().parents[1] / 'data' / 'coach-test-cache'

EVIDENCE_RE = re.compile(r'^\[回合 R\d+ · tick \d+\]$')


def _team_ids():
    team_a = [f'7656119800000000{i}' for i in range(1, 6)]
    team_b = [f'7656119800000001{i}' for i in range(1, 6)]
    return team_a, team_b


def _assert_weakness_schema(weakness: dict):
    assert weakness['category'] and weakness['title_zh']
    assert weakness['role_context'] and weakness['role_context_zh']
    assert 'value' in weakness['metric_value'] and 'display' in weakness['metric_value']
    assert 'target' in weakness['role_expectation'] and 'display' in weakness['role_expectation']
    assert weakness['evidence'], f'Weakness missing evidence: {weakness}'
    for ev in weakness['evidence']:
        assert EVIDENCE_RE.match(ev['label']), f'Bad evidence label: {ev}'
    assert len(weakness['actionable_drill_zh'].strip()) >= 10
    assert len(weakness['alternative_explanation'].strip()) >= 10


def _assert_report_bullet_invariants(rep: dict):
    """Every single team and player bullet must carry [回合 R# · tick T] links and an alternative explanation."""
    total_bullets = 0
    for group in (*rep['teams'], *rep['players']):
        for bucket in ('prioritized_leaks', 'strengths'):
            for bullet in group[bucket]:
                total_bullets += 1
                assert bullet['evidence_links'], f'Bullet without evidence: {bullet}'
                for lnk in bullet['evidence_links']:
                    assert EVIDENCE_RE.match(lnk['label']), f'Invalid evidence label: {lnk}'
                    assert lnk['round'] >= 1 and lnk['tick'] >= 0
                assert '[回合 R' in bullet['detail']
                assert isinstance(bullet['alternative_explanation'], str)
                assert len(bullet['alternative_explanation'].strip()) >= 10
    for p in rep['players']:
        assert p['honesty_statement'] == HONESTY_ROLE_STATEMENT
        for w in p['weaknesses']:
            _assert_weakness_schema(w)
    assert total_bullets > 0


def test_economy_buy_types_loss_ladder_saves_resets_and_anti_eco():
    a, b = _team_ids()
    first_half = dict.fromkeys(a, 'T') | dict.fromkeys(b, 'CT')
    second_half = dict.fromkeys(a, 'CT') | dict.fromkeys(b, 'T')

    def make_wallets(t_eq, t_bal, t_spend, ct_eq, ct_bal, ct_spend, *,
                     roster=first_half, t_start=800, ct_start=800,
                     survivors=(), survivor_inv=None):
        out = {}
        for pid, side in roster.items():
            is_t = side == 'T'
            alive = pid in survivors
            out[pid] = {
                'start_balance': t_start if is_t else ct_start,
                'balance': t_bal if is_t else ct_bal,
                'equipment': t_eq if is_t else ct_eq,
                'cash_spent': t_spend if is_t else ct_spend,
                'armor': 100 if (t_eq if is_t else ct_eq) >= 2000 else 0,
                'has_helmet': (t_eq if is_t else ct_eq) >= 2000,
                'has_defuser': (not is_t) and ct_eq >= 4500,
                'freeze_inventory': ['AK-47'] if (is_t and t_eq >= 4000) else (['M4A1-S'] if (not is_t and ct_eq >= 4500) else ['Glock-18']),
                'end_alive': alive,
                'end_armor': 100 if alive else 0,
                'end_has_helmet': alive,
                'end_has_defuser': False,
                'end_inventory': list(survivor_inv or ['Glock-18', 'AK-47', 'Smoke Grenade']) if alive else [],
            }
        return out

    rounds = [
        {'number': 1, 'game_round': 1, 'live_tick': 1000, 'end_tick': 2000, 'winner_side': 'T', 'end_reason': 9, 'players': first_half, 'opening_kill': None},
        {'number': 2, 'game_round': 2, 'live_tick': 3000, 'end_tick': 4000, 'winner_side': 'CT', 'end_reason': 8, 'players': first_half, 'opening_kill': None},
        {'number': 3, 'game_round': 3, 'live_tick': 5000, 'end_tick': 6000, 'winner_side': 'CT', 'end_reason': 8, 'players': first_half, 'opening_kill': None},
        {'number': 4, 'game_round': 4, 'live_tick': 7000, 'end_tick': 8000, 'winner_side': 'CT', 'end_reason': 12, 'players': first_half, 'opening_kill': None},
        {'number': 5, 'game_round': 5, 'live_tick': 9000, 'end_tick': 10000, 'winner_side': 'T', 'end_reason': 9, 'players': first_half, 'opening_kill': None},
        {'number': 6, 'game_round': 13, 'live_tick': 11000, 'end_tick': 12000, 'winner_side': 'T', 'end_reason': 9, 'players': second_half, 'opening_kill': None},
    ]

    economy = {
        '1': make_wallets(700, 100, 700, 800, 0, 800, survivors=(a[0], a[1])),
        '2': make_wallets(4500, 500, 4000, 300, 1900, 0, t_start=4500, ct_start=1900, survivors=(b[0],)),
        '3': make_wallets(2600, 400, 2600, 5000, 1000, 4800, t_start=3000, ct_start=5800,
                          survivors=(a[0], b[0], b[1]), survivor_inv=['Glock-18', 'AK-47', 'Smoke Grenade']),
        '4': make_wallets(2300, 1900, 2100, 5200, 2500, 2000, t_start=4000, ct_start=4500,
                          survivors=(a[1], b[0], b[1], b[2]), survivor_inv=['Glock-18', 'Desert Eagle']),
        '5': make_wallets(4600, 800, 4500, 4700, 500, 4700, t_start=5300, ct_start=5200, survivors=(a[0], a[2])),
        '6': make_wallets(800, 0, 800, 800, 0, 800, roster=second_half, t_start=800, ct_start=800, survivors=(b[0],)),
    }

    match = {
        'map': 'de_mirage',
        'players': [{'id': pid, 'name': pid} for pid in a + b],
        'rounds': rounds,
        'economy': economy,
        'kills': [],
        'damage': [],
        'shots': [],
        'c4': [],
        'purchases': [],
    }

    rep = economy_report(match)
    assert rep['available'] is True and rep['detail_level'] == 'full' and rep['degraded_note'] is None

    r_by_num = {r['round']: r for r in rep['rounds']}
    assert r_by_num[1]['T']['buy_type'] == 'pistol' and r_by_num[1]['CT']['buy_type'] == 'pistol'
    assert r_by_num[1]['CT']['loss_bonus_received'] == 1900
    assert r_by_num[2]['T']['buy_type'] == 'full_buy' and r_by_num[2]['CT']['buy_type'] == 'full_eco'
    assert r_by_num[2]['T']['loss_bonus_received'] == 1400
    assert r_by_num[3]['T']['buy_type'] == 'force_buy' and r_by_num[3]['T']['loss_bonus_received'] == 1900
    assert r_by_num[4]['T']['buy_type'] == 'half_buy' and r_by_num[4]['T']['loss_bonus_received'] == 2400
    assert r_by_num[6]['CT']['team'] == 'A' and r_by_num[6]['CT']['buy_type'] == 'pistol'
    assert r_by_num[6]['CT']['loss_bonus_received'] == 1900

    r3_save = next(s for s in rep['saves'] if s['round'] == 3 and s['side'] == 'T')
    assert r3_save['survivor_count'] == 1 and r3_save['saved_equipment_value'] == 4200
    assert r3_save['t_time_save_zero_income'] is False

    r4_save = next(s for s in rep['saves'] if s['round'] == 4 and s['side'] == 'T')
    assert r4_save['t_time_save_zero_income'] is True

    assert [ae['round'] for ae in rep['matchups']['anti_eco_losses']] == [2]
    resets = [(ev['round'], ev['team']) for ev in rep['economy_events'] if ev['kind'] == 'economy_reset']
    assert (2, 'A') in resets and (5, 'B') in resets


def test_legacy_cache_degrades_gracefully_never_faking_zero():
    p1, p2 = '76561198000000001', '76561198000000011'
    legacy_v1 = {
        'schema_version': 1,
        'map': 'de_inferno',
        'players': [{'id': p1, 'name': 'Alpha'}, {'id': p2, 'name': 'Bravo'}],
        'rounds': [{'number': 1, 'live_tick': 100, 'end_tick': 900, 'winner_side': 'T',
                    'players': {p1: 'T', p2: 'CT'}, 'opening_kill': 1}],
        'kills': [{'id': 1, 'round': 1, 'tick': 300, 'actor_id': p1, 'side': 'T',
                   'victim_id': p2, 'victim_side': 'CT', 'enemy': True, 'weapon': 'ak47', 'headshot': True}],
        'damage': [{'id': 1, 'round': 1, 'tick': 300, 'actor_id': p1, 'side': 'T',
                    'victim_id': p2, 'victim_side': 'CT', 'enemy': True, 'weapon': 'ak47', 'hp': 100, 'armor': 0}],
        'shots': [],
    }

    eco = economy_report(legacy_v1)
    assert eco['available'] is False and eco['degraded_note'] == DEGRADED_ECONOMY_NOTE

    duels = duels_report(legacy_v1)
    by_id = {p['id']: p for p in duels['players']}
    assert by_id[p1]['assists'] is None and by_id[p1]['rating_approx'] is None
    assert by_id[p2]['kast_pct'] is None

    util = utility_coach_report(legacy_v1)
    assert util['available'] is False and util['unused_utility_deaths']['total_value_lost'] is None

    basic_v4 = {
        **legacy_v1,
        'schema_version': 4,
        'economy': {'1': {p1: {'balance': 500.0, 'equipment': 4700.0}, p2: {'balance': 200.0, 'equipment': 4900.0}}},
        'utility': [{'id': 1, 'round': 1, 'tick': 200, 'actor_id': p2, 'side': 'CT', 'type': 'flashbang', 'action': 'throw'}],
        'purchases': [
            {'id': 1, 'round': 1, 'tick': 80, 'actor_id': p2, 'side': 'CT', 'item': 'Smoke Grenade', 'cost': 300.0, 'was_sold': False},
            {'id': 2, 'round': 1, 'tick': 82, 'actor_id': p2, 'side': 'CT', 'item': 'Flashbang', 'cost': 200.0, 'was_sold': False},
        ],
    }
    eco_v4 = economy_report(basic_v4)
    assert eco_v4['available'] is True and eco_v4['detail_level'] == 'basic_v4'
    assert DEGRADED_ECONOMY_NOTE in eco_v4['degraded_note']

    util_v4 = utility_coach_report(basic_v4)
    assert util_v4['unused_utility_deaths']['source'] == 'round_purchases_lower_bound'
    ev, = util_v4['unused_utility_deaths']['events']
    assert ev['victim_id'] == p2 and ev['approx_value_lost'] == 300


def test_duels_trades_clutches_kast_proofs_and_rating_regression(tmp_path):
    a, b = _team_ids()
    roster = dict.fromkeys(a, 'T') | dict.fromkeys(b, 'CT')
    rounds = [
        {'number': 1, 'game_round': 1, 'live_tick': 100, 'end_tick': 1200,
         'winner_side': 'T', 'end_reason': 9, 'players': roster, 'opening_kill': 1},
    ]

    def mk_kill(kid, tick, actor, victim, *, weapon='ak47', assister=None, flash_assist=False,
                pos=(0.0, 0.0, 0.0), vpos=(300.0, 0.0, 0.0), place='Middle'):
        return {
            'id': kid, 'round': 1, 'tick': tick,
            'actor_id': actor, 'side': roster[actor],
            'victim_id': victim, 'victim_side': roster[victim],
            'enemy': True, 'weapon': weapon, 'headshot': True,
            'assister_id': assister, 'assister_side': roster.get(assister),
            'flash_assist': flash_assist,
            'position': list(pos), 'victim_position': list(vpos),
            'attacker_place': place, 'victim_place': place,
        }

    # tick 200: b1 kills a1. tick 456 (+4.0s): a2 trades b1 (refrag dist 300.0).
    # tick 500: b2 kills a2; a3 damages b2 at 550 but b2 kills a3 at 580 and a4 at 600 -> 1v4 clutch entered at tick 600!
    # tick 850 (> 500 + 320, so a2's death at 500 is NOT traded within 5.0s -> trade_attempt_failed!): a5 kills b2..b5!
    kills = [
        mk_kill(1, 200, b[0], a[0], pos=(800, 0, 0), vpos=(400, 0, 0), place='Middle'),
        mk_kill(2, 456, a[1], b[0], pos=(100, 0, 0), vpos=(800, 0, 0), place='Middle'),
        mk_kill(3, 500, b[1], a[1], pos=(900, 0, 0), vpos=(100, 0, 0), place='BombsiteA'),
        mk_kill(4, 580, b[1], a[2], pos=(900, 0, 0), vpos=(150, 0, 0), place='BombsiteA'),
        mk_kill(5, 600, b[1], a[3], pos=(900, 0, 0), vpos=(200, 0, 0), place='BombsiteA'),
        mk_kill(6, 850, a[4], b[1], assister=a[3], pos=(0, 0, 0), vpos=(900, 0, 0), place='BombsiteA'),
        mk_kill(7, 920, a[4], b[2], pos=(0, 0, 0), vpos=(920, 0, 0), place='BombsiteA'),
        mk_kill(8, 990, a[4], b[3], pos=(0, 0, 0), vpos=(940, 0, 0), place='BombsiteA'),
        mk_kill(9, 1060, a[4], b[4], pos=(0, 0, 0), vpos=(960, 0, 0), place='BombsiteA'),
    ]
    damage = [
        {'id': 1, 'round': 1, 'tick': 550, 'actor_id': a[2], 'side': 'T',
         'victim_id': b[1], 'victim_side': 'CT', 'enemy': True, 'weapon': 'ak47', 'hp': 54, 'armor': 10},
        {'id': 2, 'round': 1, 'tick': 850, 'actor_id': a[4], 'side': 'T',
         'victim_id': b[1], 'victim_side': 'CT', 'enemy': True, 'weapon': 'ak47', 'hp': 46, 'armor': 0},
        {'id': 3, 'round': 1, 'tick': 920, 'actor_id': a[4], 'side': 'T',
         'victim_id': b[2], 'victim_side': 'CT', 'enemy': True, 'weapon': 'ak47', 'hp': 100, 'armor': 0},
        {'id': 4, 'round': 1, 'tick': 990, 'actor_id': a[4], 'side': 'T',
         'victim_id': b[3], 'victim_side': 'CT', 'enemy': True, 'weapon': 'ak47', 'hp': 100, 'armor': 0},
        {'id': 5, 'round': 1, 'tick': 1060, 'actor_id': a[4], 'side': 'T',
         'victim_id': b[4], 'victim_side': 'CT', 'enemy': True, 'weapon': 'ak47', 'hp': 100, 'armor': 0},
    ]

    archive = tmp_path / 'replay.zip'
    live_frame = [[pid, roster[pid], True, 100.0, 0.0, 0.0, 0.0, 0.0, 100, 'ak47', 0.0] for pid in a + b]
    end_frame = [[pid, roster[pid], pid == a[4], 0.0, 0.0, 0.0, 0.0, 0.0, 100 if pid == a[4] else 0, 'ak47', 0.0] for pid in a + b]
    with ZipFile(archive, 'w') as zf:
        zf.writestr('1.json.gz', gzip.compress(json.dumps({'frames': [[100, live_frame], [1200, end_frame]]}).encode()))

    match = {
        'map': 'de_mirage',
        'players': [{'id': pid, 'name': pid} for pid in a + b],
        'rounds': rounds,
        'kills': kills,
        'damage': damage,
        'shots': [],
    }

    rep5 = duels_report(match, archive, trade_window_seconds=5.0)
    assert rep5['rating_disclosure']['tag'] == '[近似指标 / 公开回归公式]'
    assert rep5['opening_duels']['events'][0]['traded'] is True
    assert duels_report(match, archive, trade_window_seconds=3.0)['opening_duels']['events'][0]['traded'] is False

    fail_a2 = next(f for f in rep5['trades']['failures_ledger'] if f['victim_id'] == a[1])
    assert fail_a2['failure_type'] == 'trade_attempt_failed'
    assert a[2] in fail_a2['attempting_teammates'] and fail_a2['damage_dealt_in_attempt'] == 54

    tr_a1 = next(t for t in rep5['trades']['trades_ledger'] if t['victim_id'] == a[0])
    assert tr_a1['refrag_distance'] == 300.0

    t_clutch = next(c for c in rep5['clutches'] if c['player_id'] == a[4])
    assert (t_clutch['entered_tick'], t_clutch['situation'], t_clutch['kills_in_clutch'], t_clutch['won']) == (600, '1v4', 4, True)

    by_pid = {p['id']: p for p in rep5['players']}
    p_a5 = by_pid[a[4]]
    assert p_a5['kast_pct'] == 100.0
    assert p_a5['kast_ledger'][0]['tick_proofs']['K']['tick'] == 850
    assert p_a5['kast_ledger'][0]['tick_proofs']['S']['tick'] == 1200
    expected_impact = round(2.13 * 4.0 + 0.42 * 0.0 - 0.41, 2)
    expected_rating = round(0.0073 * 100.0 + 0.3591 * 4.0 - 0.5329 * 0.0 + 0.2372 * expected_impact + 0.0032 * 346.0 + 0.1587, 2)
    assert (p_a5['impact_approx'], p_a5['rating_approx']) == (expected_impact, expected_rating)
    assert by_pid[a[0]]['kast_ledger'][0]['tick_proofs']['T']['trade_tick'] == 456
    assert by_pid[a[3]]['kast_ledger'][0]['tick_proofs']['A']['tick'] == 850


def test_utility_discipline_and_macro_flow():
    a, b = _team_ids()
    roster = dict.fromkeys(a, 'T') | dict.fromkeys(b, 'CT')
    rounds = [
        {'number': 1, 'game_round': 1, 'live_tick': 1000, 'end_tick': 5000, 'winner_side': 'T', 'end_reason': 1, 'players': roster, 'opening_kill': 1},
        {'number': 2, 'game_round': 2, 'live_tick': 6000, 'end_tick': 10000, 'winner_side': 'CT', 'end_reason': 7, 'players': roster, 'opening_kill': 5},
    ]
    kills = [
        {'id': 1, 'round': 1, 'tick': 1200, 'actor_id': a[0], 'side': 'T', 'victim_id': b[0], 'victim_side': 'CT',
         'enemy': True, 'weapon': 'ak47', 'headshot': True, 'assister_id': a[1], 'assister_side': 'T', 'flash_assist': True,
         'victim_inventory': ['USP-S', 'Smoke Grenade', 'Flashbang', 'Flashbang', 'Incendiary Grenade']},
        {'id': 2, 'round': 1, 'tick': 1400, 'actor_id': b[1], 'side': 'CT', 'victim_id': a[0], 'victim_side': 'T',
         'enemy': True, 'weapon': 'm4a1_silencer', 'headshot': False, 'victim_inventory': ['AK-47']},
        {'id': 3, 'round': 1, 'tick': 2000, 'actor_id': a[1], 'side': 'T', 'victim_id': b[1], 'victim_side': 'CT',
         'enemy': True, 'weapon': 'ak47', 'headshot': True, 'victim_inventory': ['M4A1-S']},
        {'id': 4, 'round': 1, 'tick': 2200, 'actor_id': a[2], 'side': 'T', 'victim_id': b[2], 'victim_side': 'CT',
         'enemy': True, 'weapon': 'ak47', 'headshot': False, 'victim_inventory': ['M4A1-S']},
        {'id': 5, 'round': 2, 'tick': 6200, 'actor_id': a[0], 'side': 'T', 'victim_id': b[0], 'victim_side': 'CT',
         'enemy': True, 'weapon': 'ak47', 'headshot': True, 'victim_inventory': ['M4A1-S']},
        {'id': 6, 'round': 2, 'tick': 8300, 'actor_id': b[1], 'side': 'CT', 'victim_id': a[0], 'victim_side': 'T',
         'enemy': True, 'weapon': 'm4a1_silencer', 'headshot': True, 'victim_inventory': ['AK-47']},
        {'id': 7, 'round': 2, 'tick': 8400, 'actor_id': b[2], 'side': 'CT', 'victim_id': a[1], 'victim_side': 'T',
         'enemy': True, 'weapon': 'm4a1_silencer', 'headshot': True, 'victim_inventory': ['AK-47']},
        {'id': 8, 'round': 2, 'tick': 8500, 'actor_id': b[3], 'side': 'CT', 'victim_id': a[2], 'victim_side': 'T',
         'enemy': True, 'weapon': 'm4a1_silencer', 'headshot': False, 'victim_inventory': ['AK-47']},
        {'id': 9, 'round': 2, 'tick': 8600, 'actor_id': b[4], 'side': 'CT', 'victim_id': a[3], 'victim_side': 'T',
         'enemy': True, 'weapon': 'm4a1_silencer', 'headshot': False, 'victim_inventory': ['AK-47']},
        {'id': 10, 'round': 2, 'tick': 8700, 'actor_id': b[4], 'side': 'CT', 'victim_id': a[4], 'victim_side': 'T',
         'enemy': True, 'weapon': 'm4a1_silencer', 'headshot': False, 'victim_inventory': ['AK-47']},
    ]
    utility = [
        {'id': 1, 'round': 1, 'tick': 1150, 'actor_id': a[1], 'side': 'T', 'type': 'flashbang', 'action': 'throw'},
        {'id': 2, 'round': 1, 'tick': 1180, 'actor_id': a[1], 'side': 'T', 'type': 'flashbang', 'action': 'detonate'},
        {'id': 3, 'round': 1, 'tick': 1180, 'actor_id': a[1], 'side': 'T', 'type': 'flashbang', 'action': 'blind',
         'victim_id': b[0], 'victim_side': 'CT', 'relationship': 'enemy', 'blind_seconds': 2.4},
        {'id': 4, 'round': 1, 'tick': 1180, 'actor_id': a[1], 'side': 'T', 'type': 'flashbang', 'action': 'blind',
         'victim_id': a[2], 'victim_side': 'T', 'relationship': 'team', 'blind_seconds': 1.6},
        {'id': 5, 'round': 1, 'tick': 1500, 'actor_id': a[1], 'side': 'T', 'type': 'fire', 'action': 'throw'},
        {'id': 6, 'round': 1, 'tick': 1540, 'actor_id': a[1], 'side': 'T', 'type': 'fire', 'action': 'start',
         'duration_ticks': 256, 'end_event_id': 7},
        {'id': 7, 'round': 1, 'tick': 1796, 'actor_id': a[1], 'side': 'T', 'type': 'fire', 'action': 'end',
         'source_event': 'inferno_extinguish'},
        {'id': 8, 'round': 1, 'tick': 1320, 'actor_id': a[2], 'side': 'T', 'type': 'smokegrenade', 'action': 'throw'},
        {'id': 9, 'round': 1, 'tick': 2600, 'actor_id': a[3], 'side': 'T', 'type': 'smokegrenade', 'action': 'throw'},
    ]
    damage = [
        {'id': 1, 'round': 1, 'tick': 1600, 'actor_id': a[1], 'side': 'T', 'victim_id': b[1], 'victim_side': 'CT',
         'enemy': True, 'weapon': 'inferno', 'hp': 32, 'armor': 0},
    ]
    c4 = [
        {'id': 1, 'kind': 'c4', 'action': 'bomb_planted', 'round': 1, 'tick': 2500, 'actor_id': a[1], 'side': 'T', 'site': 'A', 'site_entity': 101},
        {'id': 2, 'kind': 'c4', 'action': 'bomb_exploded', 'round': 1, 'tick': 4900, 'actor_id': a[1], 'side': 'T', 'site': 'A', 'site_entity': 101},
        {'id': 3, 'kind': 'c4', 'action': 'bomb_planted', 'round': 2, 'tick': 8000, 'actor_id': a[1], 'side': 'T', 'site': 'B', 'site_entity': 102},
        {'id': 4, 'kind': 'c4', 'action': 'bomb_defused', 'round': 2, 'tick': 9800, 'actor_id': b[1], 'side': 'CT', 'site': 'B', 'site_entity': 102},
    ]

    match = {
        'map': 'de_mirage',
        'players': [{'id': pid, 'name': pid} for pid in a + b],
        'rounds': rounds,
        'kills': kills,
        'damage': damage,
        'shots': [],
        'utility': utility,
        'c4': c4,
        'purchases': [],
    }

    u_rep = utility_coach_report(match)
    p_a2 = next(p for p in u_rep['players'] if p['id'] == a[1])
    assert p_a2['effective_enemy_flashes'] == 1 and p_a2['flash_to_kill_conversions'] == 1
    assert p_a2['effective_team_flashes'] == 1
    assert p_a2['fire_damage_per_grenade'] == 32.0 and p_a2['fire_denial_seconds'] == 4.0

    belt, = u_rep['unused_utility_deaths']['opening_full_belt_deaths']
    assert belt['victim_id'] == b[0] and belt['grenade_count'] == 4 and belt['approx_value_lost'] == 1200

    m_rep = macro_report(match)
    funnel = {row['situation']: row for row in m_rep['man_advantage_funnel']['states']}
    assert (funnel['5v4']['rounds'], funnel['5v4']['wins'], funnel['5v4']['win_rate_pct']) == (2, 1, 50.0)
    assert m_rep['man_advantage_funnel']['opening_5v4_transitions']['immediate_giveback_within_8s'] == 1
    choices = {row['round']: row['observed_choice'] for row in m_rep['post_plant_and_retakes']['ct_decision_ledger']}
    assert choices == {1: 'direct_save', 2: 'full_retake'}


def test_pro_roles_and_position_specific_weakness_diagnosis(monkeypatch, tmp_path):
    """Verify all pro roles (Entry, Trade/Pack Rifler, Lurker, Support, AWPer, Anchor, Rotator)
    and verify each role is diagnosed against its OWN position benchmark (never one-size-fits-all)."""
    a, b = _team_ids()
    # Team A on T (4 rounds):
    #   a[0] = Entry Rifler: dry-peeks first and dies untraded in R1 & R2; traded in R3 -> triggers entry_untraded_opening_death + entry_dry_peek_without_flash
    #   a[1] = Trade / Pack Rifler: moves with a[0] (dist 120), trades in R3, but fails nearby trade in R1 & R2 + fires moving AK shots (>75 u/s) -> triggers pack_rifler_missed_refrag + mechanics_counter_strafe_speed
    #   a[2] = Support Rifler: throws 2 flashes + 1 smoke/round, flashes teammate >1s, dies pre-plant holding Smoke+Flash -> triggers support_flash_yield_or_teamflash + support_early_death_with_utility
    #   a[3] = AWPer (T): holds AWP, misses shot in R1 & stays in place -> killed 2s later -> triggers awp_miss_hold_punished + awp_zero_impact_loss
    #   a[4] = Lurker (自由人): operates 2200 units away from pack; in R4 dies FIRST alone (lurker_opening_pickoff), in R1/R2 4 teammates wipe while lurker has 0 kills/0 dmg (lurker_desync_from_pack)!
    # Team B on CT (4 rounds):
    #   b[0] = CT AWPer: holds AWP every round, 5 AWP kills
    #   b[1] = Rotator / Star Rifler: high pre-contact movement across sectors + untraded CT opening death in R3 -> triggers rotator_untraded_opening_aggression
    #   b[2] = Site Anchor: stationary on BombsiteB every round (entropy 0 bits), dies 0-for-1 holding Smoke+Incendiary -> triggers anchor_zero_kill_collapse + anchor_died_holding_stop_utility
    roster = dict.fromkeys(a, 'T') | dict.fromkeys(b, 'CT')
    rounds = [
        {'number': r, 'game_round': r, 'live_tick': r * 6000, 'end_tick': r * 6000 + 3500,
         'winner_side': 'CT' if r in (1, 2, 4) else 'T', 'end_reason': 8 if r in (1, 2, 4) else 9,
         'players': roster, 'opening_kill': None}
        for r in range(1, 5)
    ]

    kills = []
    damage = []
    shots = []
    utility = []
    kid = 1
    did = 1
    sid = 1
    uid = 1
    frames_by_round = {}

    for r in range(1, 5):
        base = r * 6000
        # Support Rifler a[2] utility every round (late flashes after opening so R1/R2 openings are dry peeks!)
        for off, kind in ((1500, 'smokegrenade'), (1550, 'flashbang'), (1600, 'flashbang')):
            utility.append({'id': uid, 'round': r, 'tick': base + off, 'actor_id': a[2], 'side': 'T', 'type': kind, 'action': 'throw'})
            uid += 1
        if r == 1:
            utility.append({'id': uid, 'round': r, 'tick': base + 1580, 'actor_id': a[2], 'side': 'T', 'type': 'flashbang', 'action': 'blind',
                            'victim_id': a[1], 'victim_side': 'T', 'relationship': 'team', 'blind_seconds': 1.8})
            uid += 1

        # Trade Rifler a[1] fires 3 moving AK shots per round (12 total, speed=135 u/s) + T AWPer a[3] fires AWP
        for s_off in (1210, 1230, 1250):
            shots.append({'id': sid, 'round': r, 'tick': base + s_off, 'actor_id': a[1], 'side': 'T',
                          'weapon': 'ak47', 'speed': 135.0, 'position': [120.0, 100.0, 0.0]})
            sid += 1
        shots.append({'id': sid, 'round': r, 'tick': base + 1300, 'actor_id': a[3], 'side': 'T',
                      'weapon': 'awp', 'speed': 0.0, 'position': [-200.0, 50.0, 0.0]})
        sid += 1
        shots.append({'id': sid, 'round': r, 'tick': base + 1190, 'actor_id': b[0], 'side': 'CT',
                      'weapon': 'awp', 'speed': 0.0, 'position': [0.0, -1400.0, 0.0]})
        sid += 1

        if r in (1, 2):
            # Entry a[0] dry-peeks and dies to CT AWPer b[0] at base+1200, UNTRADED!
            rounds[r - 1]['opening_kill'] = kid
            kills.append({
                'id': kid, 'round': r, 'tick': base + 1200,
                'actor_id': b[0], 'side': 'CT', 'victim_id': a[0], 'victim_side': 'T',
                'enemy': True, 'weapon': 'awp', 'headshot': False,
                'position': [0.0, -1400.0, 0.0], 'victim_position': [100.0, 100.0, 0.0],
                'attacker_place': 'Middle', 'victim_place': 'Middle', 'victim_inventory': ['AK-47'],
            })
            kid += 1
            # Trade Rifler a[1] shoots & damages b[0] within 5s (base+1240) at close proximity to a[0], fails to trade!
            damage.append({
                'id': did, 'round': r, 'tick': base + 1240,
                'actor_id': a[1], 'side': 'T', 'victim_id': b[0], 'victim_side': 'CT',
                'enemy': True, 'weapon': 'ak47', 'hp': 27, 'armor': 5,
            })
            did += 1
            # T AWPer a[3] missed AWP at base+1300 from (-200,50,0) and dies at base+1420 (+1.87s) at (-190,55,0) with 0 kills!
            kills.append({
                'id': kid, 'round': r, 'tick': base + 1420,
                'actor_id': b[0], 'side': 'CT', 'victim_id': a[3], 'victim_side': 'T',
                'enemy': True, 'weapon': 'awp', 'headshot': False,
                'position': [0.0, -1400.0, 0.0], 'victim_position': [-190.0, 55.0, 0.0],
                'attacker_place': 'Middle', 'victim_place': 'TopofMid', 'victim_inventory': ['AWP'],
            })
            kid += 1
            # Support a[2] & Trade a[1] also die (4 T teammates dead while Lurker a[4] is at [2400,2400,0] with 0 kills/0 dmg!)
            kills.append({
                'id': kid, 'round': r, 'tick': base + 1700,
                'actor_id': b[1], 'side': 'CT', 'victim_id': a[2], 'victim_side': 'T',
                'enemy': True, 'weapon': 'm4a1_silencer', 'headshot': True,
                'position': [0.0, -900.0, 0.0], 'victim_position': [80.0, 60.0, 0.0],
                'attacker_place': 'Middle', 'victim_place': 'Middle',
                'victim_inventory': ['AK-47', 'Smoke Grenade', 'Flashbang'],
            })
            kid += 1
            kills.append({
                'id': kid, 'round': r, 'tick': base + 1800,
                'actor_id': b[1], 'side': 'CT', 'victim_id': a[1], 'victim_side': 'T',
                'enemy': True, 'weapon': 'm4a1_silencer', 'headshot': True,
                'position': [0.0, -900.0, 0.0], 'victim_position': [120.0, 100.0, 0.0],
                'attacker_place': 'Middle', 'victim_place': 'Middle', 'victim_inventory': ['AK-47'],
            })
            kid += 1
            # Late meaningless kill by Lurker a[4] after pack wiped
            kills.append({
                'id': kid, 'round': r, 'tick': base + 2600,
                'actor_id': a[4], 'side': 'T', 'victim_id': b[4], 'victim_side': 'CT',
                'enemy': True, 'weapon': 'ak47', 'headshot': True,
                'position': [2400.0, 2400.0, 0.0], 'victim_position': [2500.0, 2400.0, 0.0],
                'attacker_place': 'Apartments', 'victim_place': 'BombsiteB', 'victim_inventory': ['M4A1-S'],
            })
            kid += 1
        elif r == 3:
            # R3: Rotator b[1] overpeeks Mid and suffers untraded CT opening death to Entry a[0]; Trade a[1] follows up on Anchor b[2] (0-for-1 holding Smoke+Incendiary!)
            rounds[r - 1]['opening_kill'] = kid
            kills.append({
                'id': kid, 'round': r, 'tick': base + 1150,
                'actor_id': a[0], 'side': 'T', 'victim_id': b[1], 'victim_side': 'CT',
                'enemy': True, 'weapon': 'ak47', 'headshot': True,
                'position': [100.0, 100.0, 0.0], 'victim_position': [100.0, -500.0, 0.0],
                'attacker_place': 'Middle', 'victim_place': 'Connector', 'victim_inventory': ['M4A1-S'],
            })
            kid += 1
            # b[3] kills Entry a[0] at base+1700, and Trade/Pack Rifler a[1] IMMEDIATELY trades b[3] at base+1780!
            kills.append({
                'id': kid, 'round': r, 'tick': base + 1700,
                'actor_id': b[3], 'side': 'CT', 'victim_id': a[0], 'victim_side': 'T',
                'enemy': True, 'weapon': 'm4a1_silencer', 'headshot': False,
                'position': [-1800.0, 100.0, 0.0], 'victim_position': [-1500.0, 100.0, 0.0],
                'attacker_place': 'BombsiteB', 'victim_place': 'Apartments', 'victim_inventory': ['AK-47'],
            })
            kid += 1
            kills.append({
                'id': kid, 'round': r, 'tick': base + 1780,
                'actor_id': a[1], 'side': 'T', 'victim_id': b[3], 'victim_side': 'CT',
                'enemy': True, 'weapon': 'ak47', 'headshot': True,
                'position': [-1450.0, 100.0, 0.0], 'victim_position': [-1800.0, 100.0, 0.0],
                'attacker_place': 'Apartments', 'victim_place': 'BombsiteB', 'victim_inventory': ['M4A1-S'],
            })
            kid += 1
            # Site Anchor b[2] dies 0-for-1 holding Smoke + Incendiary!
            kills.append({
                'id': kid, 'round': r, 'tick': base + 1900,
                'actor_id': a[3], 'side': 'T', 'victim_id': b[2], 'victim_side': 'CT',
                'enemy': True, 'weapon': 'awp', 'headshot': False,
                'position': [-1400.0, 150.0, 0.0], 'victim_position': [-1950.0, 220.0, 0.0],
                'attacker_place': 'Apartments', 'victim_place': 'BombsiteB',
                'victim_inventory': ['M4A1-S', 'Smoke Grenade', 'Incendiary Grenade'],
            })
            kid += 1
        elif r == 4:
            # R4: Lurker a[4] gets picked off FIRST alone at [2400, 2400, 0] -> lurker_opening_pickoff!
            rounds[r - 1]['opening_kill'] = kid
            kills.append({
                'id': kid, 'round': r, 'tick': base + 1100,
                'actor_id': b[2], 'side': 'CT', 'victim_id': a[4], 'victim_side': 'T',
                'enemy': True, 'weapon': 'm4a1_silencer', 'headshot': True,
                'position': [2500.0, 2400.0, 0.0], 'victim_position': [2400.0, 2400.0, 0.0],
                'attacker_place': 'BombsiteB', 'victim_place': 'Apartments', 'victim_inventory': ['AK-47'],
            })
            kid += 1
            # Anchor b[2] later dies in another round? Let's keep b[2]'s R3 death 0-for-1; in R4 a[3] gets an AWP kill on b[2]?
            # Wait: if b[2] got a kill in R4, R4 wouldn't be 0-for-1; let's have b[4] get the R4 opening kill on Lurker a[4], and b[2] die 0-for-1 in R4 too so b[2] is 2/2 (100%) 0-for-1 on CT!
            kills[-1]['actor_id'] = b[4]
            kills.append({
                'id': kid, 'round': r, 'tick': base + 1900,
                'actor_id': a[1], 'side': 'T', 'victim_id': b[2], 'victim_side': 'CT',
                'enemy': True, 'weapon': 'ak47', 'headshot': True,
                'position': [-1800.0, 200.0, 0.0], 'victim_position': [-1950.0, 220.0, 0.0],
                'attacker_place': 'BombsiteB', 'victim_place': 'BombsiteB',
                'victim_inventory': ['M4A1-S', 'Smoke Grenade'],
            })
            kid += 1

        # Replay frames for spatial features (640=10s, 960=15s, 1100..2600)
        def mk_frame(off, b1_pos):
            rows = []
            for pid in a:
                if pid == a[4]:
                    pos = [2400.0, 2400.0, 0.0]
                elif pid == a[3]:
                    pos = [-200.0, 50.0, 0.0]
                else:
                    pos = [100.0, 100.0, 0.0]
                rows.append([pid, 'T', True, *pos, 0.0, 0.0, 100, 'awp' if pid == a[3] else 'ak47', 0.0])
            for pid in b:
                if pid == b[2]:
                    pos = [-1950.0, 220.0, 0.0]  # Stationary Anchor in same sector every round!
                elif pid == b[1]:
                    pos = b1_pos  # Mobile Rotator shifting sectors across rounds & moving >850u pre-contact!
                else:
                    pos = [0.0, -1400.0, 0.0]
                rows.append([pid, 'CT', True, *pos, 0.0, 0.0, 100, 'awp' if pid == b[0] else 'm4a1_silencer', 0.0])
            return [base + off, rows]

        rot_start = [r * 800.0 - 1600.0, -1200.0, 0.0]
        rot_mid = [r * 800.0 - 600.0, -300.0, 0.0]
        frames_by_round[r] = {
            'frames': [
                mk_frame(0, rot_start),
                mk_frame(640, rot_start),
                mk_frame(960, rot_start),
                mk_frame(1100, rot_mid),
                mk_frame(1200, rot_mid),
                mk_frame(1700, rot_mid),
                mk_frame(2600, rot_mid),
                mk_frame(3500, rot_mid),
            ]
        }

    digest = 'd' * 64
    cache_dir = tmp_path / 'analysis'
    cache_dir.mkdir()
    monkeypatch.setattr(analysis_web, 'CACHE', cache_dir)

    match = {
        'schema_version': 4,
        'coach_extension_version': 1,
        'map': 'de_mirage',
        'players': [{'id': pid, 'name': f'Pro_{pid[-2:]}'} for pid in a + b],
        'rounds': rounds,
        'kills': kills,
        'damage': damage,
        'shots': shots,
        'utility': utility,
        'c4': [],
        'purchases': [],
        'economy': {
            str(r): {
                pid: {
                    'balance': 1000.0, 'equipment': 4800.0, 'cash_spent': 3800.0, 'start_balance': 4800.0,
                    'armor': 100, 'has_helmet': True, 'has_defuser': roster[pid] == 'CT',
                    'freeze_inventory': ['AWP'] if pid in (a[3], b[0]) else ['AK-47'],
                    'end_alive': True, 'end_inventory': ['AK-47'],
                }
                for pid in a + b
            }
            for r in range(1, 5)
        },
    }

    with gzip.open(analysis_web.cache_path(digest), 'wt', encoding='utf-8') as f:
        json.dump(match, f)
    archive = analysis_web.replay_path(cache_dir, digest)
    with ZipFile(archive, 'w') as zf:
        for r, payload in frames_by_round.items():
            zf.writestr(f'{r}.json.gz', gzip.compress(json.dumps(payload).encode()))

    roles = roles_report(match, archive)
    by_pid = {p['player_id']: p for p in roles['players']}

    # 1. Verify exact pro-system T & CT role identifications
    assert by_pid[a[0]]['t_role']['role'] == 'Entry Rifler'
    assert by_pid[a[1]]['t_role']['role'] == 'Trade / Pack Rifler'
    assert by_pid[a[2]]['t_role']['role'] == 'Support Rifler'
    assert by_pid[a[3]]['t_role']['role'] == 'AWPer'
    assert by_pid[a[4]]['t_role']['role'] == 'Lurker'
    assert by_pid[b[0]]['ct_role']['role'] == 'CT AWPer'
    assert by_pid[b[1]]['ct_role']['role'] == 'Rotator / Star Rifler'
    assert by_pid[b[2]]['ct_role']['role'] == 'Site Anchor'
    assert by_pid[b[2]]['feature_breakdown']['ct_early_20s_zone_entropy_bits'] == 0.0
    assert by_pid[b[1]]['feature_breakdown']['ct_early_20s_zone_entropy_bits'] > 1.5

    # 2. Verify position-specific weakness diagnosis (different yardsticks per role!)
    w_cats = {pid: {w['category'] for w in prof['position_weaknesses']} for pid, prof in by_pid.items()}
    assert {'entry_untraded_opening_death', 'entry_dry_peek_without_flash'} <= w_cats[a[0]]
    assert {'pack_rifler_missed_refrag', 'mechanics_counter_strafe_speed'} <= w_cats[a[1]]
    assert {'support_flash_yield_or_teamflash', 'support_early_death_with_utility'} <= w_cats[a[2]]
    assert {'awp_miss_hold_punished', 'awp_zero_impact_loss'} <= w_cats[a[3]]
    assert {'lurker_opening_pickoff', 'lurker_desync_from_pack'} <= w_cats[a[4]]
    # Lurker must NOT be diagnosed with entry_dry_peek or pack_rifler_missed_refrag!
    assert 'entry_dry_peek_without_flash' not in w_cats[a[4]]
    assert 'rotator_untraded_opening_aggression' in w_cats[b[1]]
    assert {'anchor_zero_kill_collapse', 'anchor_died_holding_stop_utility'} <= w_cats[b[2]]

    # A hit need not be lethal. A missing death position cannot establish a short move.
    from copy import deepcopy
    for variant in ('missing_position', 'nonlethal_hit'):
        changed = deepcopy(match)
        if variant == 'missing_position':
            for kill in changed['kills']:
                if kill['victim_id'] == a[3]:
                    kill['victim_position'] = None
        else:
            for shot in changed['shots']:
                if shot['actor_id'] == a[3]:
                    changed['damage'].append({**shot, 'enemy': True, 'hp': 60,
                                              'victim_id': b[0], 'victim_side': 'CT'})
        result = roles_report(changed, archive, player=a[3])['players'][0]
        assert 'awp_miss_hold_punished' not in {w['category'] for w in result['position_weaknesses']}

    rep = coach_report(match, archive, cache_dir=cache_dir, match_digest=digest)
    assert rep['pro_baseline']['available'] is False
    assert rep['pro_baseline']['note'] == NO_PRO_BASELINE_NOTE
    _assert_report_bullet_invariants(rep)

    # 3. Verify all FastAPI endpoints including /coach/players/{steam_id}
    with TestClient(analysis_web.app, base_url='http://localhost') as client:
        base = f'/api/analysis/{digest}/coach'
        overview = client.get(base, params={'player': a[0]}).json()
        assert overview['mode'] == 'local_rules'
        assert overview['cards'] and all(c['evidence']['victim_id'] == a[0] for c in overview['cards'])
        narrow = client.get(base, params={'side': 'T', 'team': 'A', 'trade_window': 0.75}).json()
        assert narrow['sample_n'] == sum(k['victim_side'] == 'T' for k in kills)
        assert all(c['evidence']['victim_side'] == 'T' for c in narrow['cards'])
        assert all('0.75s' in c['suggestion'] for c in narrow['cards'] if not c['traded'])
        assert client.get(base, params={'side': 'CT', 'team': 'A'}).json()['cards'] == []
        for params in ({}, {'player': a[0]}, {'team': 'A', 'side': 'T', 'trade_window': 0.75},
                       {'player': a[3], 'trade_window': 1.25}, {'side': 'CT', 'team': 'A'}):
            full = client.get(base, params=params).json()
            lite = client.get(base + '/cards', params=params).json()
            assert lite == {key: full[key] for key in lite}
            assert 'report' not in lite and 'roles' not in lite
            assert len(lite['cards']) == min(5, lite['sample_n'])
        assert narrow['roles']['trade_window_seconds'] == 0.75
        pack = next(p for p in narrow['roles']['players'] if p['player_id'] == a[1])
        assert pack['feature_breakdown']['t_trade_kill_rate'] == 0.0
        for sub in ('economy', 'duels', 'utility', 'macro', 'roles', 'report'):
            res = client.get(f'{base}/{sub}')
            assert res.status_code == 200
            assert res.json()['definition_version'] == COACH_DEFINITION_VERSION

        lurker_dossier = client.get(f'{base}/players/{a[4]}').json()
        assert lurker_dossier['role_profile']['t_role']['role'] == 'Lurker'
        assert lurker_dossier['role_profile']['honesty_statement'] == HONESTY_ROLE_STATEMENT
        assert {w['category'] for w in lurker_dossier['weaknesses']} >= {'lurker_opening_pickoff', 'lurker_desync_from_pack'}
        assert client.get(f'{base}/players/76561199999999999').status_code == 404


def _load_or_analyze_real_demo(demo_path: Path) -> tuple[str, dict, Path]:
    LOCAL_TEST_CACHE.mkdir(parents=True, exist_ok=True)
    with demo_path.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    old_cache = analysis_web.CACHE
    try:
        analysis_web.CACHE = LOCAL_TEST_CACHE
        match, _ = analysis_web.analyze(demo_path, digest)
        if not match.get('coach_extension_version'):
            analysis_web.cache_path(digest).unlink(missing_ok=True)
            match, _ = analysis_web.analyze(demo_path, digest)
        archive = analysis_web.replay_path(LOCAL_TEST_CACHE, digest)
    finally:
        analysis_web.CACHE = old_cache
    return digest, match, archive


@pytest.mark.skipif(not REAL_MIRAGE.is_file(), reason='local Mirage test_demo.dem unavailable')
def test_real_mirage_demo_coach_analytics(monkeypatch):
    digest, match, archive = _load_or_analyze_real_demo(REAL_MIRAGE)
    assert match['map'] == 'de_mirage' and len(match['rounds']) == 9
    assert match.get('coach_extension_version') == 1

    eco = economy_report(match, archive)
    assert eco['available'] and eco['detail_level'] == 'full' and len(eco['rounds']) == 9
    r1 = eco['rounds'][0]
    assert r1['T']['buy_type'] == 'pistol' and r1['CT']['buy_type'] == 'pistol'
    assert r1['T']['start_balance'] == 4000 and r1['CT']['start_balance'] == 4000
    assert r1['CT']['loss_bonus_received'] == 1900

    duels = duels_report(match, archive)
    assert duels['opening_duels']['total'] == 9 and len(duels['players']) == 10
    assert all(p['kast_pct'] is not None and p['rating_approx'] is not None for p in duels['players'])

    util = utility_coach_report(match)
    assert util['available'] and util['unused_utility_deaths']['source'] == 'demo_record'
    assert util['unused_utility_deaths']['total_deaths_with_utility'] > 0

    macro = macro_report(match, archive)
    assert macro['bombsite_hits']['planted_rounds'] == 6
    assert macro['bombsite_hits']['planted_A'] + macro['bombsite_hits']['planted_B'] == 6
    assert macro['timings']['time_to_first_contact']['samples'] == 9

    roles = roles_report(match, archive)
    assert len(roles['players']) == 10 and roles['spatial_sampling_available'] is True
    assert any(p['position_weaknesses'] for p in roles['players'])

    rep = coach_report(match, archive, cache_dir=LOCAL_TEST_CACHE, match_digest=digest)
    assert rep['pro_baseline']['available'] is False
    assert rep['pro_baseline']['note'] == NO_PRO_BASELINE_NOTE
    _assert_report_bullet_invariants(rep)

    monkeypatch.setattr(analysis_web, 'CACHE', LOCAL_TEST_CACHE)
    sample_pid = match['players'][0]['id']
    with TestClient(analysis_web.app, base_url='http://localhost') as client:
        resp = client.get(f'/api/analysis/{digest}/coach')
        assert resp.status_code == 200 and resp.json()['report']['total_rounds'] == 9
        lite = client.get(f'/api/analysis/{digest}/coach/cards').json()
        assert lite['sample_n'] > 5 and lite['cards'] == resp.json()['cards']
        p_resp = client.get(f'/api/analysis/{digest}/coach/players/{sample_pid}')
        assert p_resp.status_code == 200
        assert p_resp.json()['role_profile']['honesty_statement'] == HONESTY_ROLE_STATEMENT


@pytest.mark.skipif(not REAL_PRO_DUST2.is_file(), reason='local pro Dust2 demo unavailable')
def test_real_pro_demo_coach_analytics(monkeypatch):
    digest, match, archive = _load_or_analyze_real_demo(REAL_PRO_DUST2)
    assert match['map'] == 'de_dust2' and len(match['players']) == 10
    assert len(match['rounds']) >= 13

    eco = economy_report(match, archive)
    assert eco['available'] and eco['detail_level'] == 'full'
    pistols = [r['round'] for r in eco['rounds'] if r['T']['is_pistol']]
    assert 1 in pistols and len(pistols) >= 2

    duels = duels_report(match, archive)
    assert len(duels['players']) == 10
    assert all(p['rating_approx'] is not None and 0.1 <= p['rating_approx'] <= 3.0 for p in duels['players'])
    assert duels['trades']['total_traded_deaths'] > 0

    util = utility_coach_report(match)
    assert util['unused_utility_deaths']['source'] == 'demo_record'
    assert util['unused_utility_deaths']['total_value_lost'] > 0

    macro = macro_report(match, archive)
    assert macro['bombsite_hits']['planted_rounds'] > 0
    assert macro['bombsite_hits']['planted_unknown'] == 0

    roles = roles_report(match, archive)
    assert len(roles['players']) == 10
    t_roles_seen = {p['t_role']['role'] for p in roles['players'] if p['t_role']}
    ct_roles_seen = {p['ct_role']['role'] for p in roles['players'] if p['ct_role']}
    assert len(t_roles_seen) >= 2 and len(ct_roles_seen) >= 2
    assert any(p['position_weaknesses'] for p in roles['players'])

    rep = coach_report(match, archive, cache_dir=LOCAL_TEST_CACHE, match_digest=digest)
    _assert_report_bullet_invariants(rep)

    monkeypatch.setattr(analysis_web, 'CACHE', LOCAL_TEST_CACHE)
    sample_pid = match['players'][0]['id']
    with TestClient(analysis_web.app, base_url='http://localhost') as client:
        dossier = client.get(f'/api/analysis/{digest}/coach/players/{sample_pid}').json()
        assert dossier['role_profile']['t_role'] is not None
        assert dossier['role_profile']['ct_role'] is not None


def test_role_signals_are_separated_across_halves_and_missing_geometry():
    a, b = _team_ids()
    pid = a[0]
    rounds = [{'number': i, 'live_tick': 1000 * i, 'end_tick': 1000 * i + 800,
               'players': {pid: side, b[0]: 'CT' if side == 'T' else 'T'}}
              for i, side in enumerate(('T', 'T', 'CT', 'CT'), 1)]
    match = {'rounds': rounds, 'players': [{'id': pid, 'name': 'Player'}],
             'economy': {str(i): {pid: {'freeze_place': 'CTSpawn'}} for i in (3, 4)}}
    def profile():
        return roles_report(match, player=pid, include_weaknesses=False)['players'][0]

    no_data = profile()
    assert no_data['primary_tendency']['role'] == 'Unknown'
    assert no_data['t_role'] is no_data['ct_role'] is None
    assert not no_data['supporting_evidence']
    match['shots'] = [{'id': i, 'round': i, 'tick': i * 1000 + 100,
                       'actor_id': pid, 'weapon': 'awp'} for i in (3, 4)]
    match['utility'] = [{'id': i, 'round': 3, 'tick': 3100 + i, 'actor_id': pid,
                         'side': 'CT', 'type': 'flashbang', 'action': 'throw'} for i in range(4)]
    ct_only = profile()
    assert ct_only['t_role'] is None
    assert ct_only['ct_role']['role'] == 'CT AWPer'
    assert ct_only['ct_role']['confidence'] == 'low'
    assert ct_only['feature_breakdown']['t_flash_smoke_per_round'] == 0
    assert {ev['round'] for ev in ct_only['ct_role']['supporting_evidence']} == {3, 4}
    assert not roles_report(match, team='A', include_weaknesses=False)['players']


def test_coach_preview_is_bounded_and_needs_no_reports_or_replay(monkeypatch):
    from collector.coach import api

    a, b = _team_ids()
    roster = dict.fromkeys(a, 'T') | dict.fromkeys(b, 'CT')
    swapped = dict.fromkeys(a, 'CT') | dict.fromkeys(b, 'T')
    kill = {'id': 1, 'round': 1, 'tick': 100, 'side': 'CT', 'actor_id': b[0],
            'victim_id': a[0], 'victim_side': 'T', 'enemy': True}
    trade = {'id': 2, 'round': 1, 'tick': 132, 'side': 'T', 'actor_id': a[1],
             'victim_id': b[0], 'victim_side': 'CT', 'enemy': True}
    match = {
        'rounds': [{'number': 1, 'players': roster, 'opening_kill': 1},
                   {'number': 2, 'players': swapped, 'opening_kill': 3}],
        'kills': [trade, kill, dict(kill, id=3, round=2, tick=800, side='T', victim_side='CT')],
        'players': [{'id': a[1], 'name': 'Teammate'}],
    }
    def reject(*args, **kwargs):
        pytest.fail('Card preview accessed replay data or a heavyweight report')

    for name in ('coach_report', 'roles_report', 'macro_report', 'duels_report',
                 'economy_report', 'utility_coach_report'):
        monkeypatch.setattr(api, name, reject)
    monkeypatch.setattr(analysis_web, 'load_match', lambda digest: match)
    monkeypatch.setattr(analysis_web, 'replay_path', reject)
    with TestClient(analysis_web.app, base_url='http://localhost') as client:
        url = '/api/analysis/' + 'a' * 64 + '/coach/cards'
        params = {'player': a[0], 'team': 'A', 'trade_window': 0.5}
        result = client.get(url, params=params).json()
        assert result['sample_n'] == 2
        assert [c['traded'] for c in result['cards']] == [True, False]
        assert 'Teammate' in result['cards'][0]['suggestion']
        assert result['cards'][0]['unused_grenades_source'] == 'missing'
        assert client.get(url, params={**params, 'side': 'CT'}).json()['sample_n'] == 1
        assert client.get(url, params={**params, 'team': 'B'}).json()['cards'] == []
        assert client.get(url, params={'player': 'absent'}).json()['sample_n'] == 0
        for tick in (100, 133):
            trade['tick'] = tick
            assert not client.get(url, params=params).json()['cards'][0]['traded']
        for bad in ({'trade_window': 0}, {'side': 'invalid'}, {'team': 'C'}):
            assert client.get(url, params=bad).status_code == 422


def test_preview_matches_legacy_inventory_and_skips_sold_or_late_items():
    from collector.coach.cards import coach_cards

    a, b = _team_ids()
    pur = {'round': 1, 'tick': 10, 'actor_id': a[0], 'item': 'Flashbang', 'cost': 200}
    match = {
        'rounds': [{'number': 1, 'players': {a[0]: 'T', b[0]: 'CT'}, 'opening_kill': 1}],
        'kills': [{'id': 1, 'round': 1, 'tick': 100, 'actor_id': b[0], 'side': 'CT',
                   'enemy': True, 'victim_id': a[0], 'victim_side': 'T'}],
        'utility': [{'id': 1, 'round': 1, 'tick': 50, 'actor_id': a[0], 'side': 'T',
                     'action': 'throw', 'type': 'flashbang'}],
        'purchases': [pur, pur, dict(pur, item='Smoke Grenade', cost=300),
                      dict(pur, was_sold=True), dict(pur, tick=200)],
    }
    params = dict(player=a[0], side=None, team=None, trade_window=5.0)
    lite = coach_cards(match, 'digest', **params)
    full = coach_cards(match, 'digest', utility=utility_coach_report(match), **params)
    assert lite == full
    card, = lite['cards']
    assert card['unused_grenades_source'] == 'round_purchases_lower_bound'
    assert card['unused_grenades'] == ['闪光弹', '烟雾弹']
    assert '估算' in card['suggestion'] and '$500' in card['suggestion']


def test_professional_baseline_reuses_counts_and_invalidates_by_file_and_window(monkeypatch, tmp_path):
    from collector.coach import report
    from collector.demo import SCHEMA_VERSION

    digest = 'f' * 64
    path = tmp_path / f'v{SCHEMA_VERSION}-{digest}.json.gz'
    monkeypatch.setattr(report, 'catalog', lambda db, name: [{'sha256': digest, 'map': 'de_mirage'}])
    calls = []

    def duel_counts(match, *, trade_window_seconds):
        calls.append(trade_window_seconds)
        return {'opening_duels': {'events': []},
                'trades': {'total_traded_deaths': match['trades'], 'total_untraded_deaths': 1}}

    monkeypatch.setattr(report, 'duels_report', duel_counts)
    monkeypatch.setattr(report, 'utility_coach_report', lambda m: {'players': []})
    path.write_bytes(gzip.compress(b'{"trades": 1}'))
    for window in (5.0, 5.0, 0.5):
        baseline = report._load_pro_baseline(tmp_path, None, 'de_mirage', window)
        assert baseline['metrics']['traded_death_pct'] == 50.0
    assert calls == [5.0, 0.5]
    path.write_bytes(gzip.compress(b'{"trades": 3, "changed": true}'))
    assert report._load_pro_baseline(tmp_path, None, 'de_mirage')['metrics']['traded_death_pct'] == 75.0
    assert len(calls) == 3
    assert not report._load_pro_baseline(tmp_path, digest, 'de_mirage')['available']
