"""Add questions for the aim categories, and validate the facing distribution."""
import pathlib

root = pathlib.Path(__file__).resolve().parents[1]

p = root / 'collector' / 'insight.py'
s = p.read_text(encoding='utf-8')
old = """    ('正在快速转身', ('他正在转身：',))"""
if s.count(old) == 0:
    old = """    ('正在快速转身', ('他正在转身：',)),"""
new = """    ('正在快速转身', ('他正在转身：',)),
    ('正看着的方向没有威胁', ('如果只看错方向，是信息没给到，还是他判断错了？',
                              '这一点该由谁提醒他？')),
    ('准星架的方向是对的', ('架对了方向之后，剩下的问题是什么？',
                            '这条线被挡的事实，他知道吗？')),"""
assert s.count(old) == 1, 'opener table anchor missing'
s = s.replace(old, new)
p.write_text(s, encoding='utf-8')
print('insight.py: questions added for aim categories')
