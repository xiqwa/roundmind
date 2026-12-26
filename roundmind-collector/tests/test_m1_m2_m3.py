"""Unit & integration tests for M1 (micro/dual-track/rating), M2 (Fog-of-War info layer), M3 (Jev/tactics)."""
from __future__ import annotations

import copy
import gzip
import json
from collections import Counter
from pathlib import Path

from fastapi.testclient import TestClient

from collector import analysis_web
from collector.m1_micro import classify_economy_tier, m1_report
from collector.m1_trade import trade_quality_report
from collector.m2_info import observe_at_tick
from collector.m3_tactics import (
    conventional_tactical_baseline,
    jev_screen_rounds,
    m3_report,
    personal_form_curve,
)


def _synthetic_match():
    """Minimal complete 2-round CS2 match covering M1, M2, and M3 paths."""
    players = [
        {'id': f'1000{i}', 'name': f'T{i}'} for i in range(1, 6)
    ] + [
        {'id': f'2000{i}', 'name': f'CT{i}'} for i in range(1, 6)
    ]
    roster = {f'1000{i}': 'T' for i in range(1, 6)} | {f'2000{i}': 'CT' for i in range(1, 6)}
    return {
        'schema_version': 4,
        'map': 'de_inferno',
        'players': players,
        'rounds': [
            {'number': 1, 'game_round': 1, 'start_tick': 0, 'live_tick': 640, 'end_tick': 3200,
             'winner_side': 'T', 'end_reason': 't_killed', 'players': roster, 'opening_kill': 1},
            {'number': 2, 'game_round': 2, 'start_tick': 3300, 'live_tick': 3840, 'end_tick': 7000,
             'winner_side': 'CT', 'end_reason': 'ct_killed', 'players': roster, 'opening_kill': 3},
            # Garbage short round (should be dropped by Jev default rule)
            {'number': 3, 'game_round': 3, 'start_tick': 7100, 'live_tick': 7200, 'end_tick': 7500,
             'winner_side': 'T', 'end_reason': 'surrender', 'players': roster, 'opening_kill': None},
        ],
        'economy': {
            '1': {pid: {'equipment': 800} for pid in roster},
            '2': {pid: {'equipment': 4500} for pid in roster},
            '3': {pid: {'equipment': 1000} for pid in roster},
        },
        'purchases': [
            {'round': 2, 'actor_id': '20001', 'side': 'CT', 'weapon': 'smokegrenade'},
            {'round': 2, 'actor_id': '20001', 'side': 'CT', 'weapon': 'flashbang'},
        ],
        'shots': [
            {'id': 1, 'round': 1, 'tick': 1200, 'actor_id': '10001', 'side': 'T', 'weapon': 'ak47',
             'speed': 12.0, 'position': [100.0, 100.0, 0.0]},
            {'id': 2, 'round': 1, 'tick': 1320, 'actor_id': '20002', 'side': 'CT', 'weapon': 'm4a1_silencer',
             'speed': 180.0, 'position': [500.0, 100.0, 0.0]},
            # Future shot (> query tick 1250) used for Fog-of-War test
            {'id': 3, 'round': 1, 'tick': 2000, 'actor_id': '20003', 'side': 'CT', 'weapon': 'awp',
             'speed': 5.0, 'position': [200.0, 120.0, 0.0]},
            {'id': 4, 'round': 2, 'tick': 4500, 'actor_id': '20001', 'side': 'CT', 'weapon': 'awp',
             'speed': 10.0, 'position': [1200.0, 600.0, 0.0]},
        ],
        'damage': [
            {'id': 1, 'round': 1, 'tick': 1200, 'actor_id': '10001', 'side': 'T', 'victim_id': '20001',
             'victim_side': 'CT', 'weapon': 'ak47', 'hp': 100, 'armor': 0, 'hitgroup': 'head',
             'enemy': True, 'position': [100.0, 100.0, 0.0], 'victim_position': [480.0, 100.0, 0.0]},
            {'id': 2, 'round': 1, 'tick': 1320, 'actor_id': '20002', 'side': 'CT', 'victim_id': '10001',
             'victim_side': 'T', 'weapon': 'm4a1_silencer', 'hp': 100, 'armor': 0, 'hitgroup': 'chest',
             'enemy': True, 'position': [500.0, 100.0, 0.0], 'victim_position': [100.0, 100.0, 0.0]},
            {'id': 3, 'round': 2, 'tick': 4500, 'actor_id': '20001', 'side': 'CT', 'victim_id': '10002',
             'victim_side': 'T', 'weapon': 'awp', 'hp': 100, 'armor': 0, 'hitgroup': 'chest',
             'enemy': True, 'position': [1200.0, 600.0, 0.0], 'victim_position': [600.0, 600.0, 0.0]},
        ],
        'kills': [
            {'id': 1, 'round': 1, 'tick': 1200, 'actor_id': '10001', 'side': 'T', 'victim_id': '20001',
             'victim_side': 'CT', 'weapon': 'ak47', 'enemy': True, 'assister_id': '10002',
             'assister_side': 'T', 'flash_assist': True,
             'position': [100.0, 100.0, 0.0], 'victim_position': [480.0, 100.0, 0.0]},
            {'id': 2, 'round': 1, 'tick': 1320, 'actor_id': '20002', 'side': 'CT', 'victim_id': '10001',
             'victim_side': 'T', 'weapon': 'm4a1_silencer', 'enemy': True, 'assister_id': None,
             'assister_side': None, 'flash_assist': False,
             'position': [500.0, 100.0, 0.0], 'victim_position': [100.0, 100.0, 0.0]},
            {'id': 3, 'round': 2, 'tick': 4500, 'actor_id': '20001', 'side': 'CT', 'victim_id': '10002',
             'victim_side': 'T', 'weapon': 'awp', 'enemy': True, 'assister_id': None,
             'assister_side': None, 'flash_assist': False,
             'position': [1200.0, 600.0, 0.0], 'victim_position': [600.0, 600.0, 0.0]},
        ],
        'utility': [
            # Flash setup right before opening kill
            {'id': 1, 'round': 1, 'tick': 1120, 'actor_id': '10002', 'side': 'T', 'type': 'flashbang',
             'weapon': 'flashbang', 'action': 'throw', 'position': [120.0, 180.0, 0.0]},
            {'id': 2, 'round': 1, 'tick': 1170, 'actor_id': '10002', 'side': 'T', 'type': 'flashbang',
             'weapon': 'flashbang', 'action': 'blind', 'relationship': 'enemy', 'victim_id': '20001',
             'blind_seconds': 2.1, 'position': [120.0, 180.0, 0.0]},
            # Active fire + reactive smoke extinguish in round 2
            {'id': 3, 'round': 2, 'tick': 4200, 'actor_id': '10001', 'side': 'T', 'type': 'fire',
             'weapon': 'fire', 'action': 'start', 'entity_id': 77, 'position': [1000.0, 600.0, 0.0],
             'duration_ticks': 400},
            {'id': 4, 'round': 2, 'tick': 4260, 'actor_id': '20001', 'side': 'CT', 'type': 'smokegrenade',
             'weapon': 'smokegrenade', 'action': 'throw', 'position': [1150.0, 600.0, 0.0]},
            {'id': 5, 'round': 2, 'tick': 4290, 'actor_id': '20001', 'side': 'CT', 'type': 'smokegrenade',
             'weapon': 'smokegrenade', 'action': 'start', 'entity_id': 78, 'position': [1020.0, 610.0, 0.0],
             'duration_ticks': 500},
            # Active smoke broken by reactive HE in round 2
            {'id': 6, 'round': 2, 'tick': 4350, 'actor_id': '10003', 'side': 'T', 'type': 'hegrenade',
             'weapon': 'hegrenade', 'action': 'detonate', 'position': [1030.0, 605.0, 0.0]},
        ],
        'c4': [],
        'trajectories': {'status': 'parsed', 'tracks': []},
    }


def _synthetic_frames():
    """Frames at the synthetic kill ticks; enough to exercise nearest-ally context."""
    def state(pid, side, alive=True, x=0.0, y=0.0, z=0.0, yaw=0.0, hp=100, weapon='ak47'):
        return [pid, side, alive, x, y, z, yaw, 0.0, hp, weapon]

    return {
        1: {
            1200: [
                state('10001', 'T', True, 100.0, 100.0),
                state('10002', 'T', True, 180.0, 100.0),
                state('20001', 'CT', False, 480.0, 100.0),
                state('20002', 'CT', True, 520.0, 100.0, yaw=180.0),
            ],
            1320: [
                state('20002', 'CT', True, 500.0, 100.0, yaw=180.0),
                state('10001', 'T', False, 100.0, 100.0),
                state('20001', 'CT', False, 480.0, 100.0),
            ],
        },
        2: {
            4500: [
                state('20001', 'CT', True, 1200.0, 600.0, yaw=180.0),
                state('10002', 'T', False, 600.0, 600.0),
                state('10001', 'T', True, 600.0, 600.0),
            ],
        },
    }


def test_m1_micro_dual_track_and_rating(monkeypatch):
    match = _synthetic_match()
    frames = _synthetic_frames()
    monkeypatch.setattr('collector.m1_micro.read_frames', lambda archive, wanted: frames)
    rep = m1_report(match, object())
    assert rep['module'] == 'M1'
    assert rep['archive_status'] == 'ok'
    assert classify_economy_tier(1, 800) == 'pistol'
    assert classify_economy_tier(2, 22500) == 'full_buy'
    assert classify_economy_tier(2, None) == 'unknown'

    by_id = {p['id']: p for p in rep['players']}
    # T1 stopped cleanly (12 u/s <= 75) on ak47 first shot -> 100% counter-strafe
    assert by_id['10001']['mechanics']['counter_strafe_rate'] == 1.0
    # CT2 moved at 180 u/s (> 75) -> 0% counter-strafe
    assert by_id['20002']['mechanics']['counter_strafe_rate'] == 0.0
    # T2 got flash_assist -> utility_assists == 1
    assert by_id['10002']['mechanics']['utility_assists'] == 1
    # KDA/KAST/opening are present and keep utility assists distinguishable.
    assert by_id['10002']['kda']['assists'] == 1
    assert by_id['10002']['kda']['utility_assists'] == 1
    assert by_id['10002']['kda']['other_assists'] == 0
    assert by_id['10001']['kda']['damage_dealt'] == 100
    assert by_id['10001']['kda']['adr'] == 33.3
    assert by_id['10001']['kda']['kd_ratio'] == 1.0
    assert by_id['10002']['kast']['pct'] == 66.7
    assert by_id['20002']['kast']['pct'] == 100.0
    assert by_id['10001']['opening']['kills'] == 1
    assert by_id['10001']['opening']['deaths'] == 0
    # Dual-track utility detected both reactive smoke extinguish and reactive HE smoke-break
    reactive_kinds = {item['kind'] for item in rep['utility_dual_track']['reactive']}
    assert 'smoke_extinguish_fire' in reactive_kinds
    assert 'he_break_smoke' in reactive_kinds
    # Raw smoke starts are observations, not structured utility points.
    assert 'soft_cover_smoke' not in {x['kind'] for x in rep['utility_dual_track']['structured']}
    # Coordinated trade detected for CT2 trading CT1 within 120 ticks (~1.88s), using frames.
    assert by_id['20002']['context_counts']['trades'].get('coordinated_trade', 0) == 1
    assert by_id['20002']['dimensions']['trade'] == 64.0
    # Role rating, when produced, is bounded cleanly (None means insufficient evidence).
    for p in rep['players']:
        if p['role_rating'] is not None:
            assert 0.5 <= p['role_rating'] <= 1.7
    # Evidence is no longer silently truncated and every classification points back to its kill.
    assert rep['evidence_totals'] == {k: len(v) for k, v in rep['evidence'].items()}
    assert all(e.get('kill_id') is not None for e in rep['evidence']['entries'])
    assert all(e.get('kill_id') is not None for e in rep['evidence']['trades'])
    assert all(e.get('kill_id') is not None for e in rep['evidence']['crossfires'])
    assert all(e.get('start_kill_id') is not None for e in rep['evidence']['clutches'])


def test_m2_strict_fog_of_war_zero_leakage():
    match = _synthetic_match()
    # Frame at tick 1250:
    # T1 is at (100, 100, 0) looking east (yaw=0).
    # CT2 is at (500, 100, 0) IN FOV (directly east, dist=400).
    # CT5 is at (-900, -1800, 0) BEHIND T1 (out of FOV) and silent.
    base_frames = {
        1250: [
            ['10001', 'T', True, 100.0, 100.0, 0.0, 0.0, 0.0, 100, 'ak47'],
            ['20002', 'CT', True, 500.0, 100.0, 0.0, 180.0, 0.0, 100, 'm4a1_silencer'],
            ['20005', 'CT', True, -900.0, -1800.0, 0.0, 0.0, 0.0, 100, 'usp_silencer'],
        ],
        2000: [
            ['10001', 'T', True, 100.0, 100.0, 0.0, 0.0, 0.0, 100, 'ak47'],
            ['20003', 'CT', True, 200.0, 120.0, 0.0, 180.0, 0.0, 100, 'awp'],
        ],
    }
    obs_a = observe_at_tick(match, base_frames, 1, 1250, '10001')
    assert obs_a['observation_only'] is True
    assert len(obs_a['pov_sightings']) == 1  # only CT2 inside FOV
    # Mutate silent out-of-FOV enemy CT5 AND mutate future tick 2000 AND future shots!
    mut_match = copy.deepcopy(match)
    mut_match['shots'][2]['position'] = [105.0, 100.0, 0.0]  # future shot at tick 2000 right next to T1!
    mut_frames = copy.deepcopy(base_frames)
    mut_frames[1250][2] = ['20005', 'CT', True, -2500.0, -3500.0, 0.0, 90.0, 0.0, 100, 'awp']
    mut_frames[2000][1] = ['20003', 'CT', True, 101.0, 100.0, 0.0, 0.0, 0.0, 100, 'awp']

    obs_b = observe_at_tick(mut_match, mut_frames, 1, 1250, '10001')
    assert obs_a == obs_b, 'Fog-of-War leakage detected between original and mutated hidden/future state!'
    # Ensure ZERO subjective tactical guesses ('假打' / 'fake') appear in observation fields
    serialized = json.dumps(obs_a, ensure_ascii=False)
    assert '"fake"' not in serialized.lower()


def test_m3_jev_anti_survivorship_bias_and_fallback():
    match = _synthetic_match()
    seen_keys = []

    def mock_jev(sanitized_round: dict) -> tuple[bool, str]:
        seen_keys.append(set(sanitized_round.keys()))
        assert 'winner_side' not in sanitized_round
        assert 'end_reason' not in sanitized_round
        if sanitized_round['duration_sec'] < 12.0:
            return False, 'jev_short_noise'
        return True, 'jev_kept'

    m1 = jev_screen_rounds(match, jev_judge=mock_jev)
    # Flip winner_side on every round -> manifest MUST remain byte-identical!
    flipped = copy.deepcopy(match)
    for r in flipped['rounds']:
        r['winner_side'] = 'CT' if r['winner_side'] == 'T' else 'T'
    m2 = jev_screen_rounds(flipped, jev_judge=mock_jev)
    assert m1['manifest_sha256'] == m2['manifest_sha256']
    assert m1['kept_rounds'] == [1, 2]
    assert m1['dropped_rounds'] == [3]

    # Conventional fallback baseline for 2v3 planted CT
    fb = conventional_tactical_baseline(side='CT', own_alive=2, enemy_alive=3, bomb_planted=True)
    assert fb['options'][0]['action'] == 'save_equipment'

    # Multi-granularity personal form curve
    form = personal_form_curve(match, '10001')
    assert form['match']['rounds'] == 3
    assert 'H1' in form['by_half'] and 'T' in form['by_side']

    rep = m3_report(match, player='10001', difficulty='all')
    assert rep['module'] == 'M3'
    assert rep['jev_manifest']['anti_survivorship_bias'] is True


def test_m1_m2_m3_api_endpoints(tmp_path, monkeypatch):
    digest = 'a' * 64
    match = _synthetic_match()
    with gzip.open(tmp_path / f'v4-{digest}.json.gz', 'wt', encoding='utf-8') as f:
        json.dump(match, f)
    monkeypatch.setattr(analysis_web, 'CACHE', tmp_path)
    client = TestClient(analysis_web.app, base_url='http://127.0.0.1')

    r1 = client.get(f'/api/analysis/{digest}/m1')
    assert r1.status_code == 200 and r1.json()['module'] == 'M1'

    r2 = client.get(f'/api/analysis/{digest}/m2', params={'round_number': 1, 'tick': 1250, 'player': '10001'})
    assert r2.status_code == 200 and r2.json()['observation_only'] is True
    # No explicit economy tier → derive the listener-side tier from recorded equipment.
    assert r2.json()['economy_tier'] == 'pistol'

    r3 = client.get(f'/api/analysis/{digest}/m3', params={'player': '10001', 'difficulty': 'all'})
    assert r3.status_code == 200 and r3.json()['module'] == 'M3'

    tq = client.get(f'/api/analysis/{digest}/m1/trade-quality', params={'round_number': 1})
    assert tq.status_code == 200 and tq.json()['module'] == 'M1-trade-quality'
    assert client.get(f'/api/analysis/{digest}/m1/trade-quality', params={'player': 'ghost'}).status_code == 404
    assert client.get(f'/api/analysis/{digest}/m1/trade-quality', params={'round_number': 999}).status_code == 404

    # Invalid player/round must not silently return the first player/round.
    assert client.get(f'/api/analysis/{digest}/m1', params={'player': 'ghost'}).status_code == 404
    assert client.get(f'/api/analysis/{digest}/m1', params={'round_number': 999}).status_code == 404
    assert client.get(f'/api/analysis/{digest}/m1', params={'player': '10001', 'side': 'CT'}).status_code == 404
    assert client.get(f'/api/analysis/{digest}/m2', params={'player': 'ghost'}).status_code == 404
    assert client.get(f'/api/analysis/{digest}/m2', params={'round_number': 999}).status_code == 404
    assert client.get(f'/api/analysis/{digest}/m3', params={'player': 'ghost'}).status_code == 404


def test_m1_m3_on_real_inferno_cache_if_present():
    real_cache = Path(__file__).resolve().parents[2] / 'RoundMind_V4.2_整理' / 'P02 Demo解析与统一数据底座' / 'analysis' / 'v3-b7d556564daf6086e117b00ba858ed2d7af5114928469080d06e9b6260da3d71.json.gz'
    if not real_cache.is_file():
        return
    with gzip.open(real_cache, 'rt', encoding='utf-8') as f:
        match = json.load(f)
    r1 = m1_report(match)
    assert len(r1['players']) == 10
    assert r1['utility_dual_track']['available'] is True
    r3 = m3_report(match)
    assert r3['jev_manifest']['kept_count'] > 0


def test_m1_missing_replay_never_fabricates_context_labels():
    """No replay → context labels are unknown, dimensions stay None, no ranked rating."""
    rep = m1_report(_synthetic_match())
    assert rep['archive_status'] == 'missing'
    for player in rep['players']:
        assert set(player['context_counts']['trades']) <= {'unknown'}
        assert set(player['context_counts']['entries']) <= {'unknown'}
        assert set(player['context_counts']['crossfire']) <= {'unknown'}
        assert player['dimensions']['entry'] is None
        assert player['dimensions']['trade'] is None
        assert player['dimensions']['synergy'] is None
        assert player['role_rating'] is None
    labels = Counter()
    for player in rep['players']:
        labels.update(player['context_counts']['entries'])
        labels.update(player['context_counts']['trades'])
        labels.update(player['context_counts']['crossfire'])
    assert labels and set(labels) == {'unknown'}
    # Counter-strafing still has evidence; only the frame-dependent parts are unknown.
    by_id = {p['id']: p for p in rep['players']}
    assert by_id['10001']['dimensions']['aim'] is not None


def test_m1_filters_apply_to_every_section(monkeypatch):
    match = _synthetic_match()
    frames = _synthetic_frames()
    monkeypatch.setattr('collector.m1_micro.read_frames', lambda archive, wanted: frames)

    ct = m1_report(match, object(), side='CT')
    assert {p['id'] for p in ct['players']} == {f'2000{i}' for i in range(1, 6)}
    assert ct['economy']['rounds'] and all(row['side'] == 'CT' for row in ct['economy']['rounds'])
    assert all(e['player_id'].startswith('2') for e in ct['evidence']['trades'])
    assert all(e['player_id'].startswith('2') for e in ct['evidence']['entries'])
    assert all(e['player_id'].startswith('2') for e in ct['evidence']['crossfires'])

    r1 = m1_report(match, object(), round_number=1)
    assert len(r1['economy']['rounds']) == 2
    assert all(row['round'] == 1 for row in r1['economy']['rounds'])
    for name in ('trades', 'entries', 'crossfires', 'clutches'):
        assert all(e['round'] == 1 for e in r1['evidence'][name])
    assert all(e['round'] == 1 for e in r1['utility_dual_track']['structured'])
    assert all(e['round'] == 1 for e in r1['utility_dual_track']['reactive'])

    one = m1_report(match, object(), player='20002')
    assert len(one['players']) == 1 and one['players'][0]['id'] == '20002'
    for name in ('trades', 'entries', 'crossfires', 'clutches'):
        assert all(e['player_id'] == '20002' for e in one['evidence'][name])
    assert all(k == '20002' for k in one['utility_dual_track']['by_player'])
    assert len(one['economy']['rounds']) == 3
    assert one['players'][0]['context_counts']['trades'].get('coordinated_trade') == 1


def test_m1_teamkill_death_is_counted_in_alive_state():
    match = copy.deepcopy(_synthetic_match())

    def kill(kid, tick, actor, victim, side, victim_side, enemy=True):
        return {'id': kid, 'round': 1, 'tick': tick, 'actor_id': actor, 'side': side,
                'weapon': 'ak47', 'position': [0.0, 0.0, 0.0], 'victim_id': victim,
                'victim_side': victim_side, 'victim_position': [10.0, 0.0, 0.0],
                'enemy': enemy, 'assister_id': None, 'assister_side': None, 'flash_assist': False}

    match['kills'] = [
        kill(101, 1000, '20004', '20001', 'CT', 'CT', enemy=False),  # team kill
        kill(102, 1100, '10001', '20002', 'T', 'CT'),
        kill(103, 1200, '10003', '20003', 'T', 'CT'),
        kill(104, 1300, '10004', '20004', 'T', 'CT'),
        kill(105, 1400, '10005', '20005', 'T', 'CT'),
    ] + [k for k in match['kills'] if k['round'] != 1]
    match['rounds'][0]['opening_kill'] = None

    rep = m1_report(match)
    clutches = rep['evidence']['clutches']
    assert [c['player_id'] for c in clutches] == ['20005']
    assert clutches[0]['start_tick'] == 1300 and clutches[0]['opponents'] == 5
    assert all(c['player_id'] != '20001' for c in clutches)


def test_m1_unused_on_death_accepts_display_names_and_skips_sold():
    match = copy.deepcopy(_synthetic_match())
    names = {'smokegrenade': 'Smoke Grenade', 'flashbang': 'Flashbang'}
    for p in match['purchases']:
        p['item'] = names[p.pop('weapon')]
    match['purchases'].append({'round': 2, 'actor_id': '20001', 'side': 'CT',
                               'item': 'Incendiary Grenade', 'cost': 600, 'was_sold': True})
    match['kills'].append({
        'id': 99, 'round': 2, 'tick': 5000, 'actor_id': '10003', 'side': 'T',
        'weapon': 'ak47', 'victim_id': '20001', 'victim_side': 'CT',
        'victim_position': [0.0, 0.0, 0.0], 'enemy': True,
        'assister_id': None, 'flash_assist': False,
    })
    rep = m1_report(match)
    unused = rep['utility_dual_track']['unused_on_death']
    assert unused['available'] is True
    # bought smoke+flash; threw smoke; sold incendiary is excluded → 1 left on death
    assert unused['by_player'].get('20001') == 1


def test_m1_v4_style_flash_assist_fills_missing_blind_events():
    match = _synthetic_match()
    with_blind = m1_report(match)
    assert not any(e['kind'] == 'flash_assist' for e in with_blind['utility_dual_track']['structured'])

    mutated = copy.deepcopy(match)
    mutated['utility'] = [u for u in mutated['utility'] if u['action'] != 'blind']
    rep = m1_report(mutated)
    fallback = [e for e in rep['utility_dual_track']['structured'] if e['kind'] == 'flash_assist']
    assert len(fallback) == 1
    assert fallback[0]['player_id'] == '10002' and fallback[0]['kill_id'] == 1


def test_m1_zero_headshot_rate_is_not_replaced_by_a_prior():
    match = copy.deepcopy(_synthetic_match())
    for hit in match['damage']:
        hit['hitgroup'] = 'chest'
    rep = m1_report(match)
    by_id = {p['id']: p for p in rep['players']}
    assert by_id['10001']['mechanics']['head_hit_share'] == 0.0
    assert by_id['10001']['dimensions']['aim'] == 56.7
    # no shot/hitgroup sample at all → aim is unknown, not a default score
    assert by_id['10003']['dimensions']['aim'] is None
    assert by_id['10003']['mechanics']['counter_strafe_samples'] == 0


def test_m1_economy_tier_uses_the_same_thresholds_as_economy_report():
    from collector import economy

    match = _synthetic_match()
    rows = {(row['round'], row['side']): row['tier'] for row in m1_report(match)['economy']['rounds']}
    for rnd in match['rounds']:
        report = economy.round_economy(match, rnd)
        for side in ('T', 'CT'):
            expected = {'full': 'full_buy'}.get(report[side]['kind'], report[side]['kind'])
            assert rows[(rnd['number'], side)] == expected


def test_m1_trade_quality_opportunity_attempt_and_trade(monkeypatch):
    match = _synthetic_match()
    frames = _synthetic_frames()
    monkeypatch.setattr('collector.m1_trade.read_frames', lambda archive, wanted: frames)
    rep = trade_quality_report(match, object(), round_number=1)
    assert rep['definition_version'] == 'trade-quality-v1'
    assert rep['summary']['enemy_kills'] == 2
    assert rep['summary']['in_range_deaths'] == 1
    assert rep['summary']['traded_deaths'] == 1
    assert rep['summary']['unique_trade_kills'] == 1
    assert rep['summary']['no_teammate_in_range'] == 1

    first = next(e for e in rep['events'] if e['kill_id'] == 1)
    assert first['response'] == 'traded'
    assert first['opportunity'] == 'in_range'
    assert first['in_range_teammates'][0]['player_id'] == '20002'
    assert first['in_range_teammates'][0]['distance'] == 40.0
    assert first['damage_to_killer'][0]['player_id'] == '20002'
    assert first['avenged_by']['player_id'] == '20002'
    assert first['avenged_by']['distance_at_death'] == 40.0
    assert first['avenged_by']['in_range_at_death'] is True
    assert rep['by_player']['20002']['trade_kills_from_range'] == 1

    second = next(e for e in rep['events'] if e['kill_id'] == 2)
    assert second['response'] == 'no_teammate_in_range'
    assert second['opportunity'] == 'none'

    # Without replay frames the opportunity is unknown, but the kill-based trade fact remains.
    no_frame = trade_quality_report(match, round_number=1)
    assert no_frame['summary']['unknown_opportunity'] == 2
    assert no_frame['events'][0]['response'] == 'traded'
    assert no_frame['events'][0]['opportunity'] == 'unknown'
    assert no_frame['events'][0]['avenged_by']['in_range_at_death'] is None

    # side filters by the victim's side (the side that could trade) and reduces the event set.
    only_ct = trade_quality_report(match, object(), round_number=1, side='CT')
    assert len(only_ct['events']) == 1 and only_ct['events'][0]['victim_side'] == 'CT'


def test_m1_crossfire_requires_teammate_to_face_the_enemy():
    from collector.m1_micro import _crossfire_check

    actor = ['a', 'T', True, 0.0, 0.0, 0.0, 0.0, 0.0, 100, 'ak47']
    enemy = ['e', 'CT', True, 0.0, 100.0, 0.0, 0.0, 0.0, 100, 'm4a1']
    facing = ['b', 'T', True, 100.0, 100.0, 0.0, 180.0, 0.0, 100, 'ak47']
    looking_away = ['b', 'T', True, 100.0, 100.0, 0.0, 0.0, 0.0, 100, 'ak47']

    supported = _crossfire_check([actor, enemy, facing], 'a', 'T', actor[3:6], enemy[3:6])
    assert supported['has_crossfire'] is True
    assert supported['facing_deg'] <= 60.0
    assert supported['angle_deg'] == 90.0

    unsupported = _crossfire_check([actor, enemy, looking_away], 'a', 'T', actor[3:6], enemy[3:6])
    assert unsupported['has_crossfire'] is False


def test_m3_difficulty_uses_measured_allies_and_pro_hard_is_reachable(monkeypatch):
    from collector.m3_tactics import _execution_difficulty, extract_playbook_entries

    assert _execution_difficulty(3, 2)[0] == 'pro_hard'
    # without replay frames we cannot claim a pro_hard team pattern
    assert _execution_difficulty(3, None)[0] == 'team_medium'
    assert _execution_difficulty(0, 0)[0] == 'solo_easy'

    monkeypatch.setattr('collector.m3_tactics.read_frames', lambda archive, wanted: _synthetic_frames())
    entries = extract_playbook_entries(_synthetic_match(), archive=object())
    assert entries and all(e['active_allies_same_area'] is not None for e in entries)
    assert all(e['difficulty_basis'] == 'utility_window+positions' for e in entries)
    # The side that did not get the opening kill must not be called 'other'.
    assert any(e['weapon_class'] == 'unknown' for e in entries)
    assert all(e['weapon_class'] != 'other' for e in entries)


def test_m3_does_not_retrieve_against_itself_without_a_pro_playbook():
    match = _synthetic_match()
    rep = m3_report(match)
    assert rep['sample_retrieval']['status'] == 'no_pro_playbook'
    assert rep['sample_retrieval']['matches'] == []
    assert rep['playbook_count'] == 0
    assert rep['conventional_fallback']['status'] == 'needs_state'

    pool = [{'map': 'de_inferno', 'side': 'CT', 'economy_tier': 'eco', 'weapon_class': 'rifle',
             'utility_in_window': 0, 'sec': 20.0, 'bomb_planted': False,
             'difficulty': 'solo_easy', 'round': 99, 'tick': 1}]
    query = {'map': 'de_inferno', 'side': 'CT', 'economy_tier': 'eco', 'weapon_class': 'rifle',
             'utility_in_window': 0, 'sec': 20.0, 'bomb_planted': False}
    rep = m3_report(match, pro_playbook=pool, query=query)
    assert rep['sample_retrieval']['status'] == 'ok'
    assert rep['sample_retrieval']['matches'][0]['round'] == 99
    assert rep['playbook_count'] == 1
