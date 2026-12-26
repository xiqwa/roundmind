import pathlib
p = pathlib.Path('collector/narrative.py')
s = p.read_text(encoding='utf-8')

# 下包站点：优先用战术报告里推导出的 site
s = s.replace("""            'evidence': f"安放 C4，站位 {plant.get('site') or '未记录'}",""",
              """            'evidence': f"安放 C4，站位 {(tactics_round or {}).get('plant', {}).get('site') or plant.get('site') or '未记录'}",""")

# 叙事改成带时间差的因果句
old = """    story_parts = [f"第 {number} 回合，T 方{side_economy.get('label') or '经济未知'}开局，"
                   f"打法为{opening}。"]
    for point in points[:3]:
        story_parts.append(f"第 {_seconds(point['tick'], live)} 秒是{point['title']}："
                           f"{point['evidence']}。")"""
new = """    story_parts = [f"第 {number} 回合，T 方{side_economy.get('label') or '经济未知'}开局，"
                   f"打法为{opening}。"]
    previous = None
    for index, point in enumerate(points[:3]):
        at = _seconds(point['tick'], live)
        if index == 0:
            head = f"第 {at} 秒，"
        elif previous is not None:
            gap = at - previous
            head = f"又过了 {gap:.0f} 秒，" if gap >= 2 else "紧接着，"
        else:
            head = f"第 {at} 秒，"
        story_parts.append(f"{head}{point['title'].lstrip()}——{point['evidence']}。")
        previous = at"""
assert s.count(old) == 1
s = s.replace(old, new)
p.write_text(s, encoding='utf-8')
print('story now connects events by gap')
