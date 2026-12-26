import pathlib
p = pathlib.Path('collector/narrative.py')
s = p.read_text(encoding='utf-8')

# 1) 接受名字映射
s = s.replace("def _turning_points(match, number, live, kills, timeline, plant, tactics_round):",
              "def _turning_points(match, number, live, kills, timeline, plant, tactics_round, names):")
s = s.replace("""    round_kills = sorted((k for k in kills or () if k.get('round') == number),
                         key=lambda k: k['tick'])""",
              """    names = names or {}
    round_kills = sorted((k for k in kills or () if k.get('round') == number),
                         key=lambda k: k['tick'])""")
# 2) evidence 里不再重复时间，改用名字
s = s.replace("""        points.append({
            'tick': first['tick'],
            'title': '首杀',
            'evidence': f"第 {_seconds(first['tick'], live)} 秒，{first.get('actor_id')} "
                        f"用 {first.get('weapon')} 击杀 {first.get('victim_id')}"
                        f"{'（爆头）' if first.get('headshot') else ''}",
            'kind': 'first_blood',
        })""",
              """        actor = names.get(first.get('actor_id'), first.get('actor_id'))
        victim = names.get(first.get('victim_id'), first.get('victim_id'))
        points.append({
            'tick': first['tick'],
            'title': '首杀',
            'evidence': f"{actor} 用 {first.get('weapon')} "
                        f"{'爆头' if first.get('headshot') else ''}击杀 {victim}".replace('  ', ' '),
            'kind': 'first_blood',
        })""")
s = s.replace("""            'evidence': f"第 {_seconds(tick, live)} 秒，{was} 方的人数优势丢失，{now} 方开始占优",""",
              """            'evidence': f"{was} 方的人数优势丢失，{now} 方开始占优",""")
s = s.replace("""            'evidence': f"第 {_seconds(plant['tick'], live)} 秒安放 C4，"
                        f"站位 {plant.get('site') or '未记录'}",""",
              """            'evidence': f"安放 C4，站位 {plant.get('site') or '未记录'}",""")
s = s.replace("""                    'evidence': f"第 {_seconds(tick, live)} 秒，{side} 方只剩 1 人",""",
              """                    'evidence': f"{side} 方只剩 1 人",""")

# 3) 叙事更自然：时间在句首，证据是内容
s = s.replace("""    for point in points[:3]:
        story_parts.append(f"第 {_seconds(point['tick'], live)} 秒出现 {point['title']}："
                           f"{point['evidence'].split('，', 1)[-1]}。")""",
              """    for point in points[:3]:
        story_parts.append(f"第 {_seconds(point['tick'], live)} 秒是{point['title']}："
                           f"{point['evidence']}。")""")

# 4) analyze_round 接受 names 并传下去
s = s.replace("def analyze_round(match, number, frames, tactics_round=None, economy=None):",
              "def analyze_round(match, number, frames, tactics_round=None, economy=None, names=None):")
s = s.replace("    points = _turning_points(match, number, live, kills, timeline, plant, tactics_round)",
              "    names = names or {p['id']: p['name'] for p in match.get('players', ())}\n"
              "    points = _turning_points(match, number, live, kills, timeline, plant, tactics_round, names)")
p.write_text(s, encoding='utf-8')
print('narrative fixed: names, no duplicate time, cleaner evidence')
