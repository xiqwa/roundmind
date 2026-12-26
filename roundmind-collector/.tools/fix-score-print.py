import pathlib
p = pathlib.Path('.tools/score-profile.py')
s = p.read_text(encoding='utf-8')
s = s.replace("""        print(f"\\n=== {label}（{match.get('map')} · {result['moments']} 个时刻）===")""",
              """        print(f"\\n=== {label}（{match.get('map')} · {result['rounds']} 个回合）===")""")
p.write_text(s, encoding='utf-8')
print('fixed print fields')
