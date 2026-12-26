"""Only call a player isolated when a threat is actually near.

Calibration on 560 moments: plain "nearest teammate > 1200" lifts the 5s death
rate by 1.16x (noise). "Nearest teammate > 1200 AND an enemy within 900" lifts it
2.07x. The difference is the whole point of the read: being alone is fine when
nobody is around; it is dangerous when someone is close.
"""
import pathlib

root = pathlib.Path(__file__).resolve().parents[1]
p = root / 'collector' / 'insight.py'
s = p.read_text(encoding='utf-8')

old = """        elif near_d >= ISOLATED:
            reads.append({'claim': '这一刻基本是孤立的，出现问题只能自己处理',
                          'why': f'最近队友 {round(near_d)} 单位，超出及时支援范围',
                          'alternative': '也可能是队伍有意让他单走牵制，孤立本身不等于失误',
                          'confidence': 'medium'})"""
new = """        elif near_d >= ISOLATED:
            threat_close = enemy_d is not None and enemy_d <= THREAT_RANGE
            if threat_close:
                reads.append({'claim': '他离队友很远，而最近的敌人已经贴到近处，这一刻是孤立的',
                              'why': f'最近队友 {round(near_d)} 单位，最近敌人只有 {round(enemy_d)} 单位',
                              'alternative': '也可能是队伍有意让他单走牵制，孤立本身不等于失误',
                              'confidence': 'high'})
            else:
                reads.append({'claim': '他离队友很远，不过附近也没有敌人，暂时不算危险',
                              'why': f'最近队友 {round(near_d)} 单位，最近的敌人还在 {round(enemy_d) if enemy_d else "更远"} 单位外',
                              'alternative': '位置孤立只是当下的状态，敌人随时可以靠近',
                              'confidence': 'low'})"""
assert s.count(old) == 1
s = s.replace(old, new)

s = s.replace("ISOLATED = 1200.0            # too far for any help in this fight",
              "ISOLATED = 1200.0            # too far for any help in this fight\nTHREAT_RANGE = 900.0         # an enemy this close is the reason isolation matters")

# 影响权重跟着实测走：孤立+敌人近 2.07x -> 高；单纯孤立 1.16x -> 低
s = s.replace("""    '正看着的方向没有威胁': 38,""", """    '正看着的方向没有威胁': 38,
    '这一刻是孤立的': 36,""")
p.write_text(s, encoding='utf-8')
print('insight.py: isolation now requires a nearby threat')

# 测试
t = root / 'tests' / 'test_insight.py'
u = t.read_text(encoding='utf-8')
u = u.rstrip() + '''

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
'''
t.write_text(u, encoding='utf-8')
print('2 calibrated isolation tests appended')
