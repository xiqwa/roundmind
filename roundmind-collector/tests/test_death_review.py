"""Tests for the death review."""
from collector import death_review

HZ = 64
LIVE = 1000


def frame(tick, rows):
    return [tick, [[pid, side, alive, x, y, z, yaw, 0.0, hp, 'ak47', 0.0]
                   for pid, side, alive, x, y, z, yaw, hp in rows]]


def match(kills=()):
    return {'players': [{'id': 'v1', 'name': 'Victim'}, {'id': 'k1', 'name': 'Killer'},
                        {'id': 'm1', 'name': 'Mate'}],
            'kills': list(kills), 'rounds': [{'number': 1, 'live_tick': LIVE}],
            'map': 'de_inferno', 'header': {}}


def kill(**kwargs):
    base = {'round': 1, 'tick': LIVE + 1000, 'victim_id': 'v1', 'actor_id': 'k1',
            'weapon': 'ak47', 'headshot': True, 'enemy': True, 'side': 'CT', 'victim_side': 'T'}
    base.update(kwargs)
    return base


def test_review_lists_core_factors():
    frames = [frame(LIVE + 900, [('v1', 'T', True, 0, 0, 0, 180.0, 100),
                                 ('k1', 'CT', True, 800, 0, 0, 0.0, 100),
                                 ('m1', 'T', True, 3000, 0, 0, 0.0, 100)])]
    review = death_review.review_death(match([kill()]), {'round': 1, 'live_tick': LIVE,
                                                         'frames': frames}, kill())
    names = [factor['factor'] for factor in review['factors']]
    assert '距离' in names and '朝向' in names and '支援' in names and '补枪' in names
    assert review['story'].startswith('第 15.6 秒')
    assert 'Victim' in review['story'] and 'Killer' in review['story']


def test_facing_away_is_described_as_back_turned():
    # 玩家朝 -X（yaw 180），凶手在 +X：夹角 180
    frames = [frame(LIVE + 900, [('v1', 'T', True, 0, 0, 0, 180.0, 100),
                                 ('k1', 'CT', True, 500, 0, 0, 0.0, 100),
                                 ('m1', 'T', True, 3000, 0, 0, 0.0, 100)])]
    review = death_review.review_death(match([kill()]), {'round': 1, 'live_tick': LIVE,
                                                         'frames': frames}, kill())
    assert '背对着凶手' in review['story']


def test_trade_is_detected():
    kills = [kill(), kill(tick=LIVE + 1000 + 2 * HZ, victim_id='k1', actor_id='m1',
                          side='T', victim_side='CT')]
    frames = [frame(LIVE + 900, [('v1', 'T', True, 0, 0, 0, 0.0, 100),
                                 ('k1', 'CT', True, 500, 0, 0, 0.0, 100),
                                 ('m1', 'T', True, 600, 0, 0, 0.0, 100)])]
    review = death_review.review_death(match(kills), {'round': 1, 'live_tick': LIVE,
                                                      'frames': frames}, kills[0])
    traded = next(f for f in review['factors'] if f['factor'] == '补枪')
    assert '反杀凶手' in traded['value']
    assert '打成了' in review['story']


def test_missing_trade_is_stated():
    frames = [frame(LIVE + 900, [('v1', 'T', True, 0, 0, 0, 0.0, 100),
                                 ('k1', 'CT', True, 500, 0, 0, 0.0, 100),
                                 ('m1', 'T', True, 600, 0, 0, 0.0, 100)])]
    review = death_review.review_death(match([kill()]), {'round': 1, 'live_tick': LIVE,
                                                         'frames': frames}, kill())
    traded = next(f for f in review['factors'] if f['factor'] == '补枪')
    assert '没有人替他反杀' in traded['value']


def test_contradictory_line_of_sight_is_marked_unreliable(monkeypatch):
    monkeypatch.setattr(death_review, '_line_of_sight', lambda *a, **k: 'blocked')
    frames = [frame(LIVE + 900, [('v1', 'T', True, 0, 0, 0, 0.0, 100),
                                 ('k1', 'CT', True, 500, 0, 0, 0.0, 100),
                                 ('m1', 'T', True, 3000, 0, 0, 0.0, 100)])]
    review = death_review.review_death(match([kill()]), {'round': 1, 'live_tick': LIVE,
                                                         'frames': frames}, kill())
    los = next((f for f in review['factors'] if f['factor'] == '视线'), None)
    assert los is not None
    assert los['kind'] == 'geometry-unreliable'
    assert '不可靠' in los['value']
