"""Tests for the coach-style moment explanation."""
import pytest

from collector import insight

HZ = 64
LIVE = 1000


def frame(tick, rows):
    """rows: list of (pid, side, alive, x, y, z, hp, weapon)"""
    out = []
    for pid, side, alive, x, y, z, hp, weapon in rows:
        out.append([pid, side, alive, x, y, z, 0.0, 0.0, hp, weapon, 0.0])
    return [tick, out]


def ctx(frames, **kwargs):
    base = dict(frames=frames, effects=[], kills=[], c4=[],
                round_info={'number': 1, 'live_tick': LIVE}, names={'p1': 'P1'})
    base.update(kwargs)
    return base


def test_isolated_player_is_described_as_isolated():
    f = frame(LIVE + HZ * 20, [
        ('p1', 'T', True, 0, 0, 0, 100, 'ak47'),
        ('p2', 'T', True, 3000, 0, 0, 100, 'ak47'),
        ('e1', 'CT', True, 500, 500, 0, 100, 'm4a1'),
    ])
    out = insight.explain(tick=LIVE + HZ * 20, pid='p1', **ctx([f]))
    claims = ' '.join(r['claim'] for r in out['reads'])
    assert '孤立' in claims
    assert out['moment']['round'] == 1
    assert out['moment']['tick'] == LIVE + HZ * 20


def test_close_teammate_changes_the_read():
    f = frame(LIVE + HZ * 20, [
        ('p1', 'T', True, 0, 0, 0, 100, 'ak47'),
        ('p2', 'T', True, 120, 0, 0, 100, 'ak47'),
        ('e1', 'CT', True, 900, 900, 0, 100, 'm4a1'),
    ])
    out = insight.explain(tick=LIVE + HZ * 20, pid='p1', **ctx([f]))
    claims = ' '.join(r['claim'] for r in out['reads'])
    assert '配合' in claims or '互换' in claims


def test_blind_state_is_reported_with_remaining_time():
    f = frame(LIVE + HZ * 20, [('p1', 'T', True, 0, 0, 0, 100, 'ak47')])
    effects = [{'type': 'flashbang', 'action': 'blind', 'victim_id': 'p1',
                'tick': LIVE + HZ * 19, 'end_tick': LIVE + HZ * 21}]
    out = insight.explain(tick=LIVE + HZ * 20, pid='p1', **ctx([f], effects=effects))
    facts = ' '.join(k['fact'] for k in out['knowns'])
    assert '受闪' in facts
    assert any('受闪' in r['claim'] for r in out['reads'])
    assert any('2.0' in k['fact'] or '1.0' in k['fact'] or '秒' in k['fact']
               for k in out['knowns'] if '受闪' in k['fact'])


def test_every_read_has_an_alternative_and_odd_ones_are_labelled():
    f = frame(LIVE + HZ * 20, [
        ('p1', 'T', True, 0, 0, 0, 100, 'ak47'),
        ('p2', 'T', True, 100, 0, 0, 100, 'ak47'),
        ('e1', 'CT', True, 900, 900, 0, 100, 'm4a1'),
    ])
    out = insight.explain(tick=LIVE + HZ * 20, pid='p1', **ctx([f]))
    assert out['reads'], 'expected at least one read'
    for read in out['reads']:
        assert read['claim'] and read['why'] and read['alternative']
        assert read['confidence'] in ('high', 'medium', 'low')


def test_every_fact_points_at_a_tick_and_unknowns_are_stated():
    f = frame(LIVE + HZ * 10, [('p1', 'T', True, 0, 0, 0, 100, 'ak47')])
    out = insight.explain(tick=LIVE + HZ * 10, pid='p1', **ctx([f]))
    assert out['knowns']
    for fact in out['knowns']:
        assert isinstance(fact['tick'], int)
        assert fact['source'] in ('demo', 'geometry')
    joined = ' '.join(out['unknowns'])
    assert '看到' in joined and '语音' in joined and '想' in joined


def test_missing_sample_is_declared_not_invented():
    out = insight.explain(tick=LIVE + HZ * 10, pid='nobody', **ctx([]))
    assert out['knowns'] == []
    assert out['reads'] == []
    assert out['checklist']['sampled'] is False
    assert out['unknowns']


def test_economy_and_tactics_enrich_the_facts():
    f = frame(LIVE + HZ * 5, [('p1', 'T', True, 0, 0, 0, 100, 'ak47')])
    economy = {'T': {'label': '强起', 'equipment_average': 2970}, 'CT': {'label': '经济局'}}
    tactics = {'primary': '默认展开'}
    out = insight.explain(tick=LIVE + HZ * 5, pid='p1',
                          **ctx([f], economy=economy, tactics_round=tactics))
    facts = ' '.join(k['fact'] for k in out['knowns'])
    assert '强起' in facts
    assert '默认展开' in facts
    assert out['checklist']['economy'] and out['checklist']['tactics']


def test_planted_bomb_is_a_known_fact():
    f = frame(LIVE + HZ * 40, [('p1', 'T', True, 0, 0, 0, 100, 'ak47')])
    c4 = [{'action': 'bomb_planted', 'round': 1, 'tick': LIVE + HZ * 30, 'site': 'A'}]
    out = insight.explain(tick=LIVE + HZ * 40, pid='p1', **ctx([f], c4=c4))
    assert any('C4' in k['fact'] for k in out['knowns'])
    assert '包已经下了' in out['situation']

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

# --- impact ranking and human framing -----------------------------------------

def test_focus_is_ranked_and_capped_at_three():
    f = frame(LIVE + HZ * 20, [
        ('p1', 'T', True, 0, 0, 0, 100, 'ak47'),
        ('p2', 'T', True, 3500, 0, 0, 100, 'ak47'),
        ('e1', 'CT', True, 500, 500, 0, 100, 'm4a1'),
        ('e2', 'CT', True, 600, 600, 0, 100, 'm4a1'),
        ('e3', 'CT', True, 700, 700, 0, 100, 'm4a1'),
    ])
    effects = [{'type': 'flashbang', 'action': 'blind', 'victim_id': 'p1',
                'tick': LIVE + HZ * 19, 'end_tick': LIVE + HZ * 21}]
    out = insight.explain(tick=LIVE + HZ * 20, pid='p1', **ctx([f], effects=effects))
    assert len(out['focus']) <= 3
    impacts = [r['impact'] for r in out['focus']]
    assert impacts == sorted(impacts, reverse=True)
    assert out['focus'][0]['impact'] >= 40          # 受闪属于高影响
    assert all(r['impact'] >= 0 for r in out['reads'])


def test_low_hp_outranks_background_smoke():
    f = frame(LIVE + HZ * 20, [
        ('p1', 'T', True, 0, 0, 0, 12, 'ak47'),
        ('p2', 'T', True, 3500, 0, 0, 100, 'ak47'),
        ('e1', 'CT', True, 500, 500, 0, 100, 'm4a1'),
    ])
    smokes = [{'type': 'smokegrenade', 'action': 'detonate', 'tick': LIVE + HZ * 18,
               'end_tick': LIVE + HZ * 30, 'position': [40, 40, 0]}]
    out = insight.explain(tick=LIVE + HZ * 20, pid='p1', **ctx([f], effects=smokes))
    claims = [r['claim'] for r in out['focus']]
    assert any('血量' in c for c in claims)


def test_story_reads_like_a_person_and_ends_with_a_question():
    f = frame(LIVE + HZ * 20, [
        ('p1', 'T', True, 0, 0, 0, 30, 'ak47'),
        ('p2', 'T', True, 3500, 0, 0, 100, 'ak47'),
        ('e1', 'CT', True, 200, 200, 0, 100, 'm4a1'),
    ])
    out = insight.explain(tick=LIVE + HZ * 20, pid='p1', **ctx([f]))
    story = out['story']
    assert out['situation'].rstrip('。') in story
    assert story.endswith('。')
    assert out['question'].endswith('？')
    assert len(story) > len(out['situation'])


def test_explanation_is_deterministic():
    f = frame(LIVE + HZ * 20, [
        ('p1', 'T', True, 0, 0, 0, 100, 'ak47'),
        ('p2', 'T', True, 300, 0, 0, 100, 'ak47'),
        ('e1', 'CT', True, 900, 900, 0, 100, 'm4a1'),
    ])
    first = insight.explain(tick=LIVE + HZ * 20, pid='p1', **ctx([f]))
    second = insight.explain(tick=LIVE + HZ * 20, pid='p1', **ctx([f]))
    assert first == second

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
    # 同一件事只说一次：用"视线被截断"，不再重复"架对但线不通"
    assert '正在看的方向被截断' in claims
    assert '架着威胁来的方向' not in claims      # 不能自相矛盾


def test_dead_player_has_no_aim_block():
    f = [LIVE + HZ * 20, [['p1', 'T', False, None, None, None, None, None, 0, None, None]]]
    out = insight.explain(tick=LIVE + HZ * 20, pid='p1', visibility=_vis(0), **ctx([f]))
    assert out['checklist'].get('aim') is False

# --- calibrated isolation -----------------------------------------------------

def test_isolation_without_a_threat_is_not_high_impact():
    f = frame(LIVE + HZ * 20, [
        ('p1', 'T', True, 0, 0, 0, 100, 'ak47'),
        ('p2', 'T', True, 3000, 0, 0, 100, 'ak47'),
        ('e1', 'CT', True, 2500, 0, 0, 100, 'm4a1'),
    ])
    out = insight.explain(tick=LIVE + HZ * 20, pid='p1', **ctx([f]))
    claims = ' '.join(r['claim'] for r in out['reads'])
    assert '暂时不算危险' in claims
    isolated = [r for r in out['reads'] if '暂时不算危险' in r['claim']][0]
    assert isolated['impact'] < 20


def test_isolation_with_a_close_threat_is_high_impact():
    f = frame(LIVE + HZ * 20, [
        ('p1', 'T', True, 0, 0, 0, 100, 'ak47'),
        ('p2', 'T', True, 3000, 0, 0, 100, 'ak47'),
        ('e1', 'CT', True, 600, 300, 0, 100, 'm4a1'),
    ])
    out = insight.explain(tick=LIVE + HZ * 20, pid='p1', **ctx([f]))
    claims = ' '.join(r['claim'] for r in out['reads'])
    assert '这一刻是孤立的' in claims
    isolated = [r for r in out['reads'] if '这一刻是孤立的' in r['claim']][0]
    assert isolated['impact'] >= 36

# --- compound reads -----------------------------------------------------------

def test_teammate_down_plus_isolation_is_one_compound_read():
    f = frame(LIVE + HZ * 20, [
        ('p1', 'T', True, 0, 0, 0, 100, 'ak47'),
        ('p2', 'T', True, 3000, 0, 0, 100, 'ak47'),
        ('e1', 'CT', True, 500, 500, 0, 100, 'm4a1'),
    ])
    kills = [{'round': 1, 'tick': LIVE + HZ * 18, 'actor_id': 'e1', 'victim_id': 'p2',
              'side': 'CT', 'victim_side': 'T', 'weapon': 'm4a1', 'enemy': True}]
    out = insight.explain(tick=LIVE + HZ * 20, pid='p1', **ctx([f], kills=kills))
    claims = [r['claim'] for r in out['reads']]
    assert any('队友刚倒下' in c for c in claims)
    compound = [r for r in out['reads'] if '队友刚倒下' in r['claim']][0]
    assert compound['impact'] >= 44
    assert compound['alternative']


def test_compound_read_needs_both_facts():
    # 队友没有阵亡时，不能出现"队友刚倒下"的复合判断
    f = frame(LIVE + HZ * 20, [
        ('p1', 'T', True, 0, 0, 0, 100, 'ak47'),
        ('p2', 'T', True, 3000, 0, 0, 100, 'ak47'),
        ('e1', 'CT', True, 500, 500, 0, 100, 'm4a1'),
    ])
    out = insight.explain(tick=LIVE + HZ * 20, pid='p1', **ctx([f]))
    assert not any('队友刚倒下' in r['claim'] for r in out['reads'])


def test_blind_plus_close_enemy_is_compound():
    f = frame(LIVE + HZ * 20, [
        ('p1', 'T', True, 0, 0, 0, 100, 'ak47'),
        ('p2', 'T', True, 3000, 0, 0, 100, 'ak47'),
        ('e1', 'CT', True, 400, 200, 0, 100, 'm4a1'),
    ])
    effects = [{'type': 'flashbang', 'action': 'blind', 'victim_id': 'p1',
                'tick': LIVE + HZ * 19, 'end_tick': LIVE + HZ * 21}]
    out = insight.explain(tick=LIVE + HZ * 20, pid='p1', **ctx([f], effects=effects))
    assert any('画面还白着' in r['claim'] for r in out['reads'])
