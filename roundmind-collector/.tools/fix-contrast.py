import pathlib
p = pathlib.Path('.tools/eval-pro-contrast.py')
s = p.read_text(encoding='utf-8')
old = """            for tick, rows in replay.get('frames') or ():
                if tick % STEP:
                    continue"""
new = """            frames = replay.get('frames') or []
            step_ticks = (frames[1][0] - frames[0][0]) if len(frames) > 1 else 8
            stride = max(1, round(STEP / step_ticks)) if step_ticks else 16
            for index, (tick, rows) in enumerate(frames):
                if index % stride:
                    continue"""
assert s.count(old) == 1
s = s.replace(old, new)
p.write_text(s, encoding='utf-8')
print('contrast sampling fixed')
