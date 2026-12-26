"""Extra tests for the geometry-visibility branch of the moment explanation."""
import pathlib

root = pathlib.Path(__file__).resolve().parents[1]
p = root / 'tests' / 'test_insight.py'
s = p.read_text(encoding='utf-8')

addition = '''

# --- geometry visibility ------------------------------------------------------

def _rows_frame():
    return frame(LIVE + HZ * 20, [
        ('p1', 'T', True, 0, 0, 0, 100, 'ak47'),
        ('e1', 'CT', True, 300, 200, 0, 100, 'm4a1'),
        ('e2', 'CT', True, 900, 900, 0, 100, 'm4a1'),
    ])


def _visibility(entries):
    return {'asset': {'release': '2000939'}, 'smokes': 0, 'enemies': entries}


def test_visible_enemy_is_reported_as_information():
    vis = _visibility([
        {'id': 'e1', 'distance': 360, 'angle': 20, 'in_fov': True,
         'geometry': 'clear', 'smoke_on_line': False, 'visible': True, 'likely_visible': True},
    ])
    out = insight.explain(tick=LIVE + HZ * 20, pid='p1', visibility=vis, **ctx([_rows_frame()]))
    facts = ' '.join(k['fact'] for k in out['knowns'])
    assert '视野内' in facts
    assert any('信息支撑' in r['claim'] for r in out['reads'])
    assert out['checklist']['vision'] is True


def test_blocked_nearest_enemy_is_reported_as_no_information():
    vis = _visibility([
        {'id': 'e1', 'distance': 360, 'angle': 12, 'in_fov': True,
         'geometry': 'blocked', 'smoke_on_line': False, 'visible': False, 'likely_visible': False},
    ])
    out = insight.explain(tick=LIVE + HZ * 20, pid='p1', visibility=vis, **ctx([_rows_frame()]))
    facts = ' '.join(k['fact'] for k in out['knowns'])
    assert '被墙挡住' in facts
    assert any('拿不到' in r['claim'] for r in out['reads'])


def test_missing_geometry_says_so_instead_of_guessing():
    out = insight.explain(tick=LIVE + HZ * 20, pid='p1', visibility=None, **ctx([_rows_frame()]))
    unknowns = ' '.join(out['unknowns'])
    assert '无法核实' in unknowns
    assert out['checklist']['vision'] is None


def test_visible_flag_never_claims_more_than_geometry_supports():
    # 几何 clear 但朝向没覆盖 -> 不能算可见
    vis = _visibility([
        {'id': 'e1', 'distance': 360, 'angle': 120, 'in_fov': False,
         'geometry': 'clear', 'smoke_on_line': False, 'visible': False, 'likely_visible': False},
    ])
    out = insight.explain(tick=LIVE + HZ * 20, pid='p1', visibility=vis, **ctx([_rows_frame()]))
    facts = ' '.join(k['fact'] for k in out['knowns'])
    assert '视野内可能有' not in facts
'''

s = s.rstrip() + addition
p.write_text(s, encoding='utf-8')
print('4 visibility tests appended')
