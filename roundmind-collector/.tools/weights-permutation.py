import pathlib
p = pathlib.Path('collector/profile.py')
s = p.read_text(encoding='utf-8')

old = """# 权重来自"bootstrap 置信区间 vs 职业/普通差距"的比较（Inferno 41 回合）：
#   差距明显大于 CI 半宽 -> 计入评分；否则无论均值多好看都不可分辨，权重记 0。
#   人数劣势   : 差距 9.2  vs CI ±2.6  -> 1.0
#   5 秒阵亡   : 差距 3.1  vs CI ±0.8  -> 1.0
#   孤立且敌人近: 差距 1.6  vs CI ±0.8  -> 1.0
#   平均贴身距离: 差距 ~58  vs CI ±37   -> 0.5（方向对但勉强）
#   贴身占比   : 差距 1.6  vs CI ±2.9  -> 0（不可分辨）
#   残血存活   : 差距 1.2  vs CI ±2.0  -> 0（不可分辨）
WEIGHTS = {
    'mate_avg': 0.5,
    'close_mate_pct': 0.0,
    'isolated_threat_pct': 1.0,
    'died_pct': 1.0,
    'low_hp_pct': 0.0,
    'outnumbered_pct': 1.0,
}"""
new = """# 权重来自置换检验（职业 41 回合 vs 普通 23 回合，4000 次标签置换）：
#   died_pct          d=1.18  p<0.001  -> 1.0
#   outnumbered_pct   d=1.03  p<0.001  -> 1.0
#   isolated_threat   d=0.42  p=0.106  -> 0.5（方向对，样本还不够）
#   low_hp_pct        d=0.28  p=0.298  -> 0（不显著）
#   mate_avg          d=0.27  p=0.338  -> 0（不显著）
#   close_mate_pct    d=0.12  p=0.653  -> 0（不显著）
# 也就是：目前只有两条信号真正站得住，评分就由它们主导。
WEIGHTS = {
    'mate_avg': 0.0,
    'close_mate_pct': 0.0,
    'isolated_threat_pct': 0.5,
    'died_pct': 1.0,
    'low_hp_pct': 0.0,
    'outnumbered_pct': 1.0,
}"""
assert s.count(old) == 1
s = s.replace(old, new)

s = s.replace("""CONFIDENCE_NOTES = {
    'chair': '',
    'close_mate_pct': '职业与普通的差距小于 bootstrap 置信区间，暂不计入评分',
    'low_hp_pct': '职业与普通的差距小于 bootstrap 置信区间，暂不计入评分',
    'mate_avg': '差距大于置信区间但余量不大，降权处理',
}""",
"""CONFIDENCE_NOTES = {
    'close_mate_pct': '置换检验不显著（d=0.12），不计入评分',
    'low_hp_pct': '置换检验不显著（d=0.28），不计入评分',
    'mate_avg': '置换检验不显著（d=0.27），不计入评分',
    'isolated_threat_pct': '边缘显著（d=0.42, p=0.106），降权计入',
}""")
p.write_text(s, encoding='utf-8')
print('weights rebuilt from permutation evidence')
