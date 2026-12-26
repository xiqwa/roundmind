import pathlib
p = pathlib.Path('collector/insight.py')
s = p.read_text(encoding='utf-8')

# 在准星判断之前，独立算出"视线被挡且在看"这件事（不依赖后面的赋值）
old = """    if aim and aim.get('facing'):"""
new = """    # 先判断"他看的方向是否被截断"——后面视线推断会用同一事实，避免两句话说一件事
    nearest_vis = (visibility or {}).get('enemies') or []
    blocked_look = bool(nearest_vis) and nearest_vis[0].get('in_fov') \\
        and nearest_vis[0].get('distance', 9999) <= 900 \\
        and (nearest_vis[0].get('geometry') == 'blocked' or nearest_vis[0].get('smoke_on_line'))

    if aim and aim.get('facing'):"""
assert s.count(old) == 1
s = s.replace(old, new)

# 去掉后面重复的初始化与赋值
s = s.replace("""    blocked_look = False

    # --- what he could actually see (geometry + smoke) ---------------------""",
              """    # --- what he could actually see (geometry + smoke) ---------------------""")
s = s.replace("""            if nearest_blocked['distance'] <= 900 and nearest_blocked.get('in_fov'):
                blocked_look = True
                reads.append""",
              """            if nearest_blocked['distance'] <= 900 and nearest_blocked.get('in_fov'):
                reads.append""")
p.write_text(s, encoding='utf-8')
print('blocked_look computed before aim reads')
