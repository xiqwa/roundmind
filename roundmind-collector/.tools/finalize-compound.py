import pathlib

# 1) 单测
t = pathlib.Path('tests/test_insight.py')
u = t.read_text(encoding='utf-8')
u = u.rstrip() + '''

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
'''
t.write_text(u, encoding='utf-8')
print('3 compound tests appended')

# 2) 文档
r = pathlib.Path('README.md')
doc = r.read_text(encoding='utf-8')
anchor = '**排序与成文。**'
add = '''**复合判断。** 单条推断只说一件事（"他孤立"），教练的话往往是两件事连起来（"队友刚倒下，而他是这条线唯一还在看的人"）。所以推断层增加了五类复合判断，每类都必须同时满足两个记录到的事实：

| 复合判断 | 两个条件 |
|---|---|
| 队友刚倒下，这条线只剩他 | 10 秒内有己方阵亡 + 最近队友 >1200 |
| 刚少一个人，敌人已经压上来 | 10 秒内有己方阵亡 + 近期敌人 ≤900 |
| 刚拿到人头，选择比平时多 | 10 秒内有己方击杀 + 人数占优 |
| 画面白着，近处已经有人 | 本人在受闪 + 敌人 ≤600 |
| 包已下，进入回防时间窗 | C4 已安放 + 本人是 CT |

实测（职业 Inferno 132 个阵亡前 2 秒的时刻）：复合判断有 **42% 排在最关键一条**，平均每时刻 0.5 条。样本里最典型的一段：

> 第 51.5 秒，YEKINDAR 还活着，5 对 3……**节奏在你们这边**：刚拿到人头，人数占优，这一下的选择比平时多，依据是最近 10 秒内有己方击杀、当前 5 对 3。换个角度看，优势也可能让人放松，站位是否收好要看后续几秒。

同时修掉了一个**语义重复**：以前"他正在看的方向被截断"和"准星架的方向是对的但线不通"会同时出现，其实是同一件事说两遍；现在只保留信息量更大的那句，避免自相矛盾。

'''
assert doc.count(anchor) == 1
doc = doc.replace(anchor, add + anchor)
r.write_text(doc, encoding='utf-8')
print('README updated,', len(doc.splitlines()), 'lines')
