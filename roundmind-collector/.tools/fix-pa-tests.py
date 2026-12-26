import pathlib
p = pathlib.Path('tests/test_player_awareness.py')
s = p.read_text(encoding='utf-8')

# 夹具需要至少两帧（真实回放也是），补一帧
s = s.replace('''    frames = {1: [
        frame(LIVE + 1024, [('p1', 'T', True, 0, 0, 0, 100),
                            ('p2', 'T', True, 100, 0, 0, 100),
                            ('e1', 'CT', True, 900, 0, 0, 100),
                            ('e2', 'CT', True, 950, 0, 0, 100)]),
    ]}''', '''    rows = [('p1', 'T', True, 0, 0, 0, 100),
            ('p2', 'T', True, 100, 0, 0, 100),
            ('e1', 'CT', True, 900, 0, 0, 100),
            ('e2', 'CT', True, 950, 0, 0, 100)]
    frames = {1: [frame(LIVE + 1024, rows), frame(LIVE + 1032, rows)]}''')

s = s.replace('''    frames = {1: [
        frame(LIVE + 1024, [('p1', 'T', True, 0, 0, 0, 100),
                            ('p2', 'T', True, 3000, 0, 0, 100),
                            ('e1', 'CT', True, 500, 0, 0, 100),
                            ('e2', 'CT', True, 3000, 3000, 0, 100)]),
    ]}''', '''    rows = [('p1', 'T', True, 0, 0, 0, 100),
            ('p2', 'T', True, 3000, 0, 0, 100),
            ('e1', 'CT', True, 500, 0, 0, 100),
            ('e2', 'CT', True, 3000, 3000, 0, 100)]
    frames = {1: [frame(LIVE + 1024, rows), frame(LIVE + 1032, rows)]}''')

s = s.replace('''    frames = {1: [
        frame(LIVE + 1024, [('p1', 'T', True, 0, 0, 0, 100),
                            ('p2', 'T', True, 120, 0, 0, 100),
                            ('e1', 'CT', True, 500, 0, 0, 100),
                            ('e2', 'CT', True, 3000, 3000, 0, 100)]),
    ]}''', '''    rows = [('p1', 'T', True, 0, 0, 0, 100),
            ('p2', 'T', True, 120, 0, 0, 100),
            ('e1', 'CT', True, 500, 0, 0, 100),
            ('e2', 'CT', True, 3000, 3000, 0, 100)]
    frames = {1: [frame(LIVE + 1024, rows), frame(LIVE + 1032, rows)]}''')
p.write_text(s, encoding='utf-8')
print('fixtures now have two frames')
