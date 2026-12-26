import pathlib
p = pathlib.Path('.tools/patch-aim.py')
s = p.read_text(encoding='utf-8')
old = '''anchor3 = """    if visibility:
        seen = [e for e in visibility['enemies'] if e['visible']]"""'''
new = '''anchor3 = """    if visibility:
        seen = [e for e in visibility['enemies'] if e['visible']]
        blocked = [e for e in visibility['enemies']"""'''
assert s.count(old) == 1
s = s.replace(old, new)
p.write_text(s, encoding='utf-8')
print('anchor fixed')
