import pathlib
p = pathlib.Path('collector/narrative.py')
s = p.read_text(encoding='utf-8')
old = """    # 残局：第一次只剩一人时
    for tick, counts in timeline:
        for side in ('T', 'CT'):
            if counts.get(side) == 1 and counts.get('T' if side == 'CT' else 'CT', 0) >= 1:
                points.append({
                    'tick': tick,
                    'title': f'{side} 方进入残局',
                    'evidence': f"{side} 方只剩 1 人",
                    'kind': 'clutch',
                })
                break
        else:
            continue
        break"""
new = """    # 残局：必须是从多人减到 1 人；开场就是 1v1 不算
    for index in range(1, len(timeline)):
        tick, counts = timeline[index]
        before = timeline[index - 1][1]
        for side in ('T', 'CT'):
            if (counts.get(side) == 1 and before.get(side, 0) > 1
                    and counts.get('T' if side == 'CT' else 'CT', 0) >= 1):
                points.append({
                    'tick': tick,
                    'title': f'{side} 方进入残局',
                    'evidence': f"{side} 方只剩 1 人",
                    'kind': 'clutch',
                })
                break
        else:
            continue
        break"""
assert s.count(old) == 1
s = s.replace(old, new)
p.write_text(s, encoding='utf-8')
print('clutch now requires a drop from a larger count')
