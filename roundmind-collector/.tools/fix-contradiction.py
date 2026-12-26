import pathlib
p = pathlib.Path('collector/insight.py')
s = p.read_text(encoding='utf-8')

# 视线不通时，不能再落到"架着威胁来的方向"这条泛化推断
old = """        elif aim['facing'] == 'toward':
            reads.append({'claim': '准星正架着威胁来的方向，这一步的站位是有准备的',"""
new = """        elif aim['facing'] == 'toward' and aim.get('line_clear') is not False:
            reads.append({'claim': '准星正架着威胁来的方向，这一步的站位是有准备的',"""
assert s.count(old) == 1
s = s.replace(old, new)
p.write_text(s, encoding='utf-8')
print('removed the contradictory fallback read')

# 更新测试预期
t = pathlib.Path('tests/test_insight.py')
u = t.read_text(encoding='utf-8')
old_test = """    out = insight.explain(tick=LIVE + HZ * 20, pid='p1',
                          visibility=_vis(10, clear=False), **ctx([_aim_frame(0.0)]))
    claims = ' '.join(r['claim'] for r in out['reads'])
    assert '架的方向是对的' in claims
    assert '并不通' in claims"""
new_test = """    out = insight.explain(tick=LIVE + HZ * 20, pid='p1',
                          visibility=_vis(10, clear=False), **ctx([_aim_frame(0.0)]))
    claims = ' '.join(r['claim'] for r in out['reads'])
    # 同一件事只说一次：用"视线被截断"，不再重复"架对但线不通"
    assert '正在看的方向被截断' in claims
    assert '架着威胁来的方向' not in claims      # 不能自相矛盾"""
assert u.count(old_test) == 1
u = u.replace(old_test, new_test)
t.write_text(u, encoding='utf-8')
print('test updated')
