import pathlib
p = pathlib.Path('collector/player_awareness.py')
s = p.read_text(encoding='utf-8')

old = """    # 最值得练的一项：出现次数够多、且死亡率高于个人整体
    risky = [item for item in situations
             if item['moments'] >= 10 and item['death_rate_pct'] is not None
             and own_rate is not None and item['death_rate_pct'] > own_rate]
    focus = max(risky, key=lambda item: item['moments'], default=None)"""
new = """    # 最值得练的一项：只从真正的风险处境里选，按"超出个人基线的多余阵亡"排序。
    # 队友贴身、残血不是同类问题，不参与这个选择。
    RISK_KINDS = ('孤立且敌人近', '人数劣势且敌人近')
    risky = []
    if own_rate is not None:
        for item in situations:
            if item['kind'] not in RISK_KINDS or item['moments'] < 10:
                continue
            if item['death_rate_pct'] is None:
                continue
            excess = item['deaths'] - item['moments'] * own_rate / 100
            risky.append((excess, item))
    focus = max(risky, key=lambda pair: pair[0], default=(None, None))[1]"""
assert s.count(old) == 1
s = s.replace(old, new)

# verdict 里说明"多余阵亡"
old2 = """    return (f'最值得练的是「{focus["kind"]}」：本场出现 {focus["moments"]} 次，'
            f'其中 {focus["deaths"]} 次在五秒内阵亡（{focus["death_rate_pct"]}%）{gap}。')"""
new2 = """    return (f'最值得练的是「{focus["kind"]}」：本场出现 {focus["moments"]} 次，'
            f'其中 {focus["deaths"]} 次在五秒内阵亡（{focus["death_rate_pct"]}%）{gap}。'
            '这类局面出现得多、又比自己的平均水平更容易死，是能直接拿去做训练的一组时刻。')"""
assert s.count(old2) == 1
s = s.replace(old2, new2)
p.write_text(s, encoding='utf-8')
print('focus now restricted to genuine risk kinds + excess deaths')
