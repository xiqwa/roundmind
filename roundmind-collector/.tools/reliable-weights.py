import pathlib
p = pathlib.Path('collector/profile.py')
s = p.read_text(encoding='utf-8')

old = """# 判别效度实测（Inferno 职业 vs 普通，修正采样后）：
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
new = """# 权重来自"bootstrap 置信区间 vs 职业/普通差距"的比较（Inferno 41 回合）：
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
}

CONFIDENCE_NOTES = {
    'chair': '',
    'close_mate_pct': '职业与普通的差距小于 bootstrap 置信区间，暂不计入评分',
    'low_hp_pct': '职业与普通的差距小于 bootstrap 置信区间，暂不计入评分',
    'mate_avg': '差距大于置信区间但余量不大，降权处理',
}"""
assert s.count(old) == 1
s = s.replace(old, new)

# 0 权维度只展示不参与总分
old2 = """    weights = [item.get('weight', 1.0) for item in dimensions]
    total = (sum(item['score'] * item.get('weight', 1.0) for item in dimensions)
             / sum(weights)) if dimensions else None"""
new2 = """    for item in dimensions:
        item['used_in_score'] = (item.get('weight') or 0) > 0
        item['note'] = CONFIDENCE_NOTES.get(item['key'], '')
    scored = [item for item in dimensions if item['used_in_score']]
    weights = [item['weight'] for item in scored]
    total = (sum(item['score'] * item['weight'] for item in scored) / sum(weights)
             if weights else None)"""
assert s.count(old2) == 1
s = s.replace(old2, new2)
p.write_text(s, encoding='utf-8')
print('reliability-based weights applied')
