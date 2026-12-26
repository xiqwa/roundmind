import pathlib
p = pathlib.Path('collector/profile.py')
s = p.read_text(encoding='utf-8')
old = """WEIGHTS = {
    'mate_avg': 1.0,
    'close_mate_pct': 1.0,
    'isolated_threat_pct': 1.0,
    'died_pct': 1.0,
    'low_hp_pct': 0.4,
    'outnumbered_pct': 1.0,
}"""
new = """# 判别效度实测（Inferno 职业 vs 普通，修正采样后）：
#   孤立且敌人近 -40%、5 秒阵亡 -44%、人数劣势 -43% -> 满权
#   平均贴身距离 -10% -> 0.6；贴身占比 +3%（几乎无差异）-> 0.3
#   残血存活 +27%，但 Mirage 上方向相反 -> 0.4
WEIGHTS = {
    'mate_avg': 0.6,
    'close_mate_pct': 0.3,
    'isolated_threat_pct': 1.0,
    'died_pct': 1.0,
    'low_hp_pct': 0.4,
    'outnumbered_pct': 1.0,
}"""
assert s.count(old) == 1
s = s.replace(old, new)
p.write_text(s, encoding='utf-8')
print('weights recalibrated from corrected measurements')
