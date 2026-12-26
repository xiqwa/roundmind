"""Tests for impact ranking and the coach-style framing."""
import pathlib

root = pathlib.Path(__file__).resolve().parents[1]
p = root / 'tests' / 'test_insight.py'
s = p.read_text(encoding='utf-8')

addition = '''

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
'''

s = s.rstrip() + addition
p.write_text(s, encoding='utf-8')
print('4 focus/framing tests appended')
