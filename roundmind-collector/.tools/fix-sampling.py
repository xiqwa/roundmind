import pathlib
p = pathlib.Path('collector/profile.py')
s = p.read_text(encoding='utf-8')

old = """    stats = defaultdict(float)
    moments = 0
    for number, frames in (frames_by_round or {}).items():
        for tick, rows in frames:
            if tick % STEP:
                continue"""
new = """    stats = defaultdict(float)
    moments = 0
    for number, frames in (frames_by_round or {}).items():
        frames = frames or []
        # 回放从回合起点按固定步长采样，起点不一定是 STEP 的倍数；按帧序号取样，
        # 否则不同比赛的命中率会差很多（实测某张图只剩 1/6 的样本）。
        step_ticks = (frames[1][0] - frames[0][0]) if len(frames) > 1 else 8
        stride = max(1, round(STEP / step_ticks)) if step_ticks else 16
        for index, (tick, rows) in enumerate(frames):
            if index % stride:
                continue"""
assert s.count(old) == 1
s = s.replace(old, new)
p.write_text(s, encoding='utf-8')
print('sampling fixed: frame-index stride instead of tick modulo')
