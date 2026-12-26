import pathlib
p = pathlib.Path('collector/insight.py')
s = p.read_text(encoding='utf-8')

old = """    '队友刚倒下': 44,
    '刚少一个人': 45,
    '刚拿到人头': 30,
    '画面还白着': 42,
    '包已经下了': 32,"""
new = """    # 权重来自无偏采样的预测力实测（9702 个时刻，基线 3.99% 五秒内阵亡）：
    #   刚少一人+敌人近 7.26x -> 55；队友刚倒下+孤立 2.25x -> 48
    #   刚拿到人头+人数占优 1.79x -> 32；包已下+CT 1.27x -> 20（偏弱）
    #   受闪类未能在本机录像上验证（该 demo 不记录 player_blind），沿用 42
    '队友刚倒下': 48,
    '刚少一个人': 55,
    '刚拿到人头': 32,
    '画面还白着': 42,
    '包已经下了': 20,"""
assert s.count(old) == 1
s = s.replace(old, new)
p.write_text(s, encoding='utf-8')
print('impacts tuned by measured lift')
