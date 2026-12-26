import pathlib
p = pathlib.Path('tests/test_insight.py')
s = p.read_text(encoding='utf-8')
s = s.rstrip() + '''

# --- crosshair / danger direction ---------------------------------------------

def _aim_frame(yaw):
    return [LIVE + HZ * 20, [
        ['p1', 'T', True, 0, 0, 0, yaw, 0, 100, 'ak47', 0.0],
        ['e1', 'CT', True, 300, 0, 0, 180.0, 0, 100, 'm4a1', 0.0],
    ]]


def _vis(angle, clear=True, distance=360):
    return {'asset': {}, 'smokes': 0, 'enemies': [{
        'id': 'e1', 'distance': distance, 'angle': angle, 'in_fov': angle <= 55,
        'geometry': 'clear' if clear else 'blocked', 'smoke_on_line': False,
        'visible': clear and angle <= 55, 'likely_visible': clear and angle <= 55}]}


def test_aim_points_toward_nearest_threat():
    # 玩家朝 +X（yaw 0），敌人也在 +X：夹角 0
    out = insight.explain(tick=LIVE + HZ * 20, pid='p1',
                          visibility=_vis(0), **ctx([_aim_frame(0.0)]))
    claims = ' '.join(r['claim'] for r in out['reads'])
    assert '架着威胁来的方向' in claims
    assert out['checklist']['aim'] is True


def test_aim_facing_away_is_called_out():
    out = insight.explain(tick=LIVE + HZ * 20, pid='p1',
                          visibility=_vis(140), **ctx([_aim_frame(0.0)]))
    claims = ' '.join(r['claim'] for r in out['reads'])
    assert '正看着的方向没有威胁' in claims


def test_aim_toward_but_blocked_is_not_blamed_on_the_player():
    out = insight.explain(tick=LIVE + HZ * 20, pid='p1',
                          visibility=_vis(10, clear=False), **ctx([_aim_frame(0.0)]))
    claims = ' '.join(r['claim'] for r in out['reads'])
    assert '架的方向是对的' in claims
    assert '并不通' in claims


def test_dead_player_has_no_aim_block():
    f = [LIVE + HZ * 20, [['p1', 'T', False, None, None, None, None, None, 0, None, None]]]
    out = insight.explain(tick=LIVE + HZ * 20, pid='p1', visibility=_vis(0), **ctx([f]))
    assert out['checklist'].get('aim') is False
'''
p.write_text(s, encoding='utf-8')
print('4 aim tests appended')
