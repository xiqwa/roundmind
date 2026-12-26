import pathlib
p = pathlib.Path('collector/death_review.py')
s = p.read_text(encoding='utf-8')

old = """    frames = replay_round.get('frames') or []
    rows = _rows(_frame_at(frames, tick))"""
new = """    frames = replay_round.get('frames') or []
    # 中弹那一帧本人已阵亡、坐标为空，退到 0.25 秒前取位置
    rows = _rows(_frame_at(frames, tick - 16) or _frame_at(frames, tick))"""
assert s.count(old) == 1
s = s.replace(old, new)

# 支援距离：确保 me['pos'] 有效
old2 = """    if my_side and me.get('pos'):"""
new2 = """    if my_side and me.get('pos') and None not in me['pos']:"""
assert s.count(old2) == 1
s = s.replace(old2, new2)
s = s.replace("""            if None in state['pos']:
                continue""", """            if None in state['pos'] or state['pos'] == me['pos']:
                continue""")
p.write_text(s, encoding='utf-8')
print('death review now uses the pre-hit frame')
