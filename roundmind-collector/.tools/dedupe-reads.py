import pathlib
p = pathlib.Path('collector/insight.py')
s = p.read_text(encoding='utf-8')

# 视线被截断时，不再重复"架对但线不通"
old = """        elif aim['facing'] == 'toward' and aim.get('line_clear') is False:
            reads.append({'claim': '准星架的方向是对的，但这条线此时此刻并不通',"""
new = """        elif aim['facing'] == 'toward' and aim.get('line_clear') is False and not blocked_look:
            reads.append({'claim': '准星架的方向是对的，但这条线此时此刻并不通',"""
assert s.count(old) == 1
s = s.replace(old, new)

# 记录"已经说过视线被截断"
old2 = """            if nearest_blocked['distance'] <= 900 and nearest_blocked.get('in_fov'):
                reads.append({'claim': '他正在看的方向被截断了，这一刻拿不到那边的情报',"""
new2 = """            if nearest_blocked['distance'] <= 900 and nearest_blocked.get('in_fov'):
                blocked_look = True
                reads.append({'claim': '他正在看的方向被截断了，这一刻拿不到那边的情报',"""
assert s.count(old2) == 1
s = s.replace(old2, new2)

# 初始化标记（放在可见性块之前）
old3 = """    # --- what he could actually see (geometry + smoke) ---------------------"""
new3 = """    blocked_look = False

    # --- what he could actually see (geometry + smoke) ---------------------"""
assert s.count(old3) == 1
s = s.replace(old3, new3)
p.write_text(s, encoding='utf-8')
print('deduplicated the two blocked-line reads')
