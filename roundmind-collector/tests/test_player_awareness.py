"""Tests for the per-player awareness report."""
from collector import player_awareness

HZ = 64
LIVE = 1000


def frame(tick, rows):
    return [tick, [[pid, side, alive, x, y, z, 0.0, 0.0, hp, 'ak47', 0.0]
                   for pid, side, alive, x, y, z, hp in rows]]


def match(players, kills=()):
    return {'players': [{'id': pid, 'name': name} for pid, name in players],
            'kills': list(kills),
            'rounds': [{'number': 1, 'live_tick': LIVE, 'end_tick': LIVE + 8000}]}


def test_report_shape_and_counts():
    rows = [('p1', 'T', True, 0, 0, 0, 100),
            ('p2', 'T', True, 100, 0, 0, 100),
            ('e1', 'CT', True, 900, 0, 0, 100),
            ('e2', 'CT', True, 950, 0, 0, 100)]
    frames = {1: [frame(LIVE + 1024, rows), frame(LIVE + 1032, rows)]}
    report = player_awareness.player_report(
        match([('p1', 'P1'), ('p2', 'P2'), ('e1', 'E1'), ('e2', 'E2')]), frames, 'p1')
    assert report['player'] == {'id': 'p1', 'name': 'P1'}
    assert report['moments'] == 1
    kinds = {item['kind'] for item in report['situations']}
    assert kinds == {'孤立且敌人近', '人数劣势且敌人近', '队友贴身', '残血'}
    assert report['death_rate_pct'] is not None


def test_isolated_with_close_enemy_is_counted():
    rows = [('p1', 'T', True, 0, 0, 0, 100),
            ('p2', 'T', True, 3000, 0, 0, 100),
            ('e1', 'CT', True, 500, 0, 0, 100),
            ('e2', 'CT', True, 3000, 3000, 0, 100)]
    frames = {1: [frame(LIVE + 1024, rows), frame(LIVE + 1032, rows)]}
    report = player_awareness.player_report(
        match([('p1', 'P1'), ('p2', 'P2'), ('e1', 'E1'), ('e2', 'E2')]), frames, 'p1')
    isolated = next(i for i in report['situations'] if i['kind'] == '孤立且敌人近')
    assert isolated['moments'] == 1


def test_close_teammate_is_not_counted_as_isolation():
    rows = [('p1', 'T', True, 0, 0, 0, 100),
            ('p2', 'T', True, 120, 0, 0, 100),
            ('e1', 'CT', True, 500, 0, 0, 100),
            ('e2', 'CT', True, 3000, 3000, 0, 100)]
    frames = {1: [frame(LIVE + 1024, rows), frame(LIVE + 1032, rows)]}
    report = player_awareness.player_report(
        match([('p1', 'P1'), ('p2', 'P2'), ('e1', 'E1'), ('e2', 'E2')]), frames, 'p1')
    isolated = next(i for i in report['situations'] if i['kind'] == '孤立且敌人近')
    assert isolated['moments'] == 0


def test_focus_never_picks_a_positive_situation():
    # 队友贴身次数最多，但它不是风险，不能被选成"最值得练"
    rows, at = [], LIVE + 1024
    for i in range(12):
        rows.append(frame(at + i * 1024, [('p1', 'T', True, 0, 0, 0, 100),
                                          ('p2', 'T', True, 100, 0, 0, 100),
                                          ('e1', 'CT', True, 2500, 0, 0, 100),
                                          ('e2', 'CT', True, 3000, 0, 0, 100)]))
    report = player_awareness.player_report(
        match([('p1', 'P1'), ('p2', 'P2'), ('e1', 'E1'), ('e2', 'E2')]), {1: rows}, 'p1')
    assert report['focus'] is None
    assert '没有明显集中' in report['verdict']


def test_unknown_player_returns_empty_but_valid_report():
    report = player_awareness.player_report(
        match([('p1', 'P1'), ('p2', 'P2'), ('e1', 'E1'), ('e2', 'E2')]), {}, 'nobody')
    assert report['moments'] == 0
    assert report['player']['name'] == 'nobody'
    assert report['verdict']
