import pathlib
p = pathlib.Path('collector/insight.py')
s = p.read_text(encoding='utf-8')
s = s.replace("""    ('盯着的那条线', ('看不见那条线的时候，他要等多久才换位置？',
                      '这条线断了，谁能替他把信息补上？')),""",
              """    ('正在看的方向', ('看不见那条线的时候，他要等多久才换位置？',
                      '这条线断了，谁能替他把信息补上？')),""")
s = s.replace("""    ('正在转身', ('他转身要处理的，是已经确认的信息还是猜测？',)),""",
              """    ('正在转身', ('他转身要处理的，是已经确认的信息还是猜测？',)),
    ('过渡姿态', ('这个中间姿态，是他在等消息，还是还没决定去哪？',)),""")
p.write_text(s, encoding='utf-8')
print('question keys aligned')
