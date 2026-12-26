"""Give the composed explanation different openings per situation.

Right now every moment is narrated as "最要紧的是：…". A person changes how he
starts depending on what kind of problem it is, so this picks the opening from the
top read instead of using one template everywhere.
"""
import pathlib

root = pathlib.Path(__file__).resolve().parents[1]
p = root / 'collector' / 'insight.py'
s = p.read_text(encoding='utf-8')

old = """def compose(situation, focus):
    \"\"\"Two or three sentences, the way a person would explain the moment.\"\"\"
    if not focus:
        return situation
    top = focus[0]
    parts = [situation.rstrip('。') + '。']
    parts.append(f"最要紧的是：{top['claim']}，依据是{top['why']}。")
    if top.get('alternative'):
        parts.append(f"但也可以反过来说——{top['alternative']}。")
    if len(focus) > 1:
        second = focus[1]
        parts.append(f"另外，{second['claim']}。")
    return ''.join(parts)"""
new = """# 不同处境用不同的起句，读起来才不像同一段模板。
OPENERS = (
    ('受闪', '他现在什么都看不清——'),
    ('孤立', '先看队友在哪：'),
    ('人数处于劣势', '先把人数摆出来：'),
    ('视野里有敌人', '画面里有人了：'),
    ('盯着的那条线', '问题出在他盯的那条线：'),
    ('血量', '血量决定了他还能做什么：'),
    ('身边有烟', '烟把这一下变成了另一种局面：'),
)


def _opener(top):
    claim = top.get('claim') or ''
    for key, opener in OPENERS:
        if key in claim:
            return opener
    return '先看他手上的信息：'


def compose(situation, focus):
    \"\"\"Two or three sentences, the way a person would explain the moment.\"\"\"
    if not focus:
        return situation
    top = focus[0]
    parts = [situation.rstrip('。') + '。']
    lead = _opener(top) + top['claim'].rstrip('。')
    parts.append(lead + f"，依据是{top['why']}。")
    if top.get('alternative'):
        parts.append(f"换个角度看，{top['alternative']}。")
    if len(focus) > 1:
        second = focus[1]
        parts.append(f"同时，{second['claim']}。")
    return ''.join(parts)"""
assert s.count(old) == 1
s = s.replace(old, new)
p.write_text(s, encoding='utf-8')
print('insight.py: per-situation openings added')
