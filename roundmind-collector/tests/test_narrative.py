"""Tests for the round narrative."""
from collector import narrative

HZ = 64
LIVE = 1000


def frames(entries_per_tick):
    """entries_per_tick: list of (tick, [(pid, side, alive)])"""
    out = []
    for tick, rows in entries_per_tick:
        out.append([tick, [[pid, side, alive, 0.0, 0.0, 0.0, 0.0, 0.0, 100, 'ak47', 0.0]
                           for pid, side, alive in rows]])
    return out


def match(kills=(), c4=()):
    return {'rounds': [{'number': 1, 'live_tick': LIVE, 'end_tick': 9000,
                        'winner_side': 'T', 'end_reason': 'bomb_exploded'}],
            'players': [{'id': 't1', 'name': 'T1'}, {'id': 'c1', 'name': 'C1'}],
            'kills': list(kills), 'c4': list(c4)}


def test_first_blood_uses_player_names():
    f = frames([
        (LIVE, [('t1', 'T', True), ('c1', 'CT', True)]),
        (LIVE + 2000, [('t1', 'T', True), ('c1', 'CT', False)]),
    ])
    kills = [{'round': 1, 'tick': LIVE + 1200, 'actor_id': 't1', 'victim_id': 'c1',
              'weapon': 'ak47', 'headshot': True, 'enemy': True}]
    result = narrative.analyze_round(match(kills), 1, f)
    point = result['turning_points'][0]
    assert point['title'] == '首杀'
    assert 'T1' in point['evidence'] and 'C1' in point['evidence']
    assert 'AK47' in point['evidence'] or 'ak47' in point['evidence']


def test_story_connects_events_with_time_gaps():
    f = frames([
        (LIVE, [('t1', 'T', True), ('c1', 'CT', True)]),
        (LIVE + 3000, [('t1', 'T', True), ('c1', 'CT', False)]),
    ])
    kills = [{'round': 1, 'tick': LIVE + 600, 'actor_id': 't1', 'victim_id': 'c1',
              'weapon': 'ak47', 'enemy': True}]
    c4 = [{'action': 'bomb_planted', 'round': 1, 'tick': LIVE + 2400}]
    result = narrative.analyze_round(match(kills, c4), 1, f)
    story = result['story']
    assert '首杀' in story and '下包' in story
    assert '又过了' in story or '紧接着' in story


def test_plant_site_comes_from_the_tactic_report():
    f = frames([(LIVE, [('t1', 'T', True), ('c1', 'CT', True)])])
    c4 = [{'action': 'bomb_planted', 'round': 1, 'tick': LIVE + 1500}]
    tactics_round = {'plant': {'site': 'B'}, 'opening_label': '默认展开', 'phases': []}
    result = narrative.analyze_round(match(c4=c4), 1, f, tactics_round=tactics_round)
    assert any('站位 B' in point['evidence'] for point in result['turning_points'])


def test_empty_round_says_so_instead_of_inventing():
    result = narrative.analyze_round(match(), 1, [])
    assert result['turning_points'] == []
    assert '没有记录到明显的转折点' in result['story']


def test_narrative_is_deterministic():
    kills = [{'round': 1, 'tick': LIVE + 600, 'actor_id': 't1', 'victim_id': 'c1',
              'weapon': 'ak47', 'enemy': True}]
    f = frames([(LIVE, [('t1', 'T', True), ('c1', 'CT', True)])])
    first = narrative.analyze_round(match(kills), 1, f)
    second = narrative.analyze_round(match(kills), 1, f)
    assert first == second
