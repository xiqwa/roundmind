import pathlib
p = pathlib.Path('collector/profile.py')
s = p.read_text(encoding='utf-8')

# 维度权重：实测不稳定的降权
old = """DIMENSIONS = (
    ('mate_avg', '平均最近队友距离', 'closer'),
    ('close_mate_pct', '贴身队友占比', 'higher'),
    ('isolated_threat_pct', '孤立且敌人近', 'lower'),
    ('died_pct', '5 秒内阵亡', 'lower'),
    ('low_hp_pct', '残血存活', 'higher'),
    ('outnumbered_pct', '人数劣势时间', 'lower'),
)"""
new = """DIMENSIONS = (
    ('mate_avg', '平均最近队友距离', 'closer'),
    ('close_mate_pct', '贴身队友占比', 'higher'),
    ('isolated_threat_pct', '孤立且敌人近', 'lower'),
    ('died_pct', '5 秒内阵亡', 'lower'),
    ('low_hp_pct', '残血存活', 'higher'),
    ('outnumbered_pct', '人数劣势时间', 'lower'),
)

# 权重来自判别效度实测：同一维度在 Inferno 与 Mirage 上方向一致才给满权。
# 「残血存活」在 Inferno 上职业更高、在 Mirage 上却更低，方向不稳定，降为 0.4。
WEIGHTS = {
    'mate_avg': 1.0,
    'close_mate_pct': 1.0,
    'isolated_threat_pct': 1.0,
    'died_pct': 1.0,
    'low_hp_pct': 0.4,
    'outnumbered_pct': 1.0,
}"""
assert s.count(old) == 1
s = s.replace(old, new)

# 加权平均
old2 = """        dimensions.append({'key': key, 'title': title, 'direction': direction,
                           'baseline': round(base, 1), 'value': round(value, 1),
                           'score': round(score * 100, 1)})
    total = sum(item['score'] for item in dimensions) / len(dimensions) if dimensions else None"""
new2 = """        dimensions.append({'key': key, 'title': title, 'direction': direction,
                           'baseline': round(base, 1), 'value': round(value, 1),
                           'score': round(score * 100, 1),
                           'weight': WEIGHTS.get(key, 1.0)})
    weights = [item.get('weight', 1.0) for item in dimensions]
    total = (sum(item['score'] * item.get('weight', 1.0) for item in dimensions)
             / sum(weights)) if dimensions else None"""
assert s.count(old2) == 1
s = s.replace(old2, new2)
p.write_text(s, encoding='utf-8')
print('weights added')
