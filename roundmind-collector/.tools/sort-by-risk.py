import pathlib
p = pathlib.Path('collector/analysis_web.py')
s = p.read_text(encoding='utf-8')
old = """    reports = [player_report(match, frames, pid) for pid in names]
    reports.sort(key=lambda item: -(item['death_rate_pct'] or 0))"""
new = """    reports = [player_report(match, frames, pid) for pid in names]
    # 按"风险局面里的阵亡率"排序：同一类局面里谁更容易死，才是可操作的差异。
    reports.sort(key=lambda item: -((item.get('focus') or {}).get('death_rate_pct') or 0))"""
assert s.count(old) == 1
s = s.replace(old, new)
p.write_text(s, encoding='utf-8')
print('sorted by in-situation death rate')
