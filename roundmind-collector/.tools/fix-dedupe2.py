import pathlib
p = pathlib.Path('collector/insight.py')
s = p.read_text(encoding='utf-8')

anchor = """    if aim and aim.get('facing'):
        distance = aim.get('nearest_distance') or 0
        if aim['facing'] == 'away' and distance <= 900:"""
new = """    # 先在准星推断之前判定"他看的方向是否被截断"，两处推断共用同一事实
    _vis = (visibility or {}).get('enemies') or []
    blocked_look = bool(_vis) and _vis[0].get('in_fov') \\
        and _vis[0].get('distance', 9999) <= 900 \\
        and (_vis[0].get('geometry') == 'blocked' or _vis[0].get('smoke_on_line'))

    if aim and aim.get('facing'):
        distance = aim.get('nearest_distance') or 0
        if aim['facing'] == 'away' and distance <= 900:"""
assert s.count(anchor) == 1
s = s.replace(anchor, new)

s = s.replace("""    blocked_look = False

    # --- what he could actually see (geometry + smoke) ---------------------""",
              """    # --- what he could actually see (geometry + smoke) ---------------------""")
s = s.replace("""            if nearest_blocked['distance'] <= 900 and nearest_blocked.get('in_fov'):
                blocked_look = True
                reads.append""", """            if nearest_blocked['distance'] <= 900 and nearest_blocked.get('in_fov'):
                reads.append""")
p.write_text(s, encoding='utf-8')
print('dedupe wired correctly')
