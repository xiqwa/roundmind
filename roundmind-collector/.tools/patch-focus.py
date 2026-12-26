"""Rank the reads by impact and turn the top ones into something a coach would say.

A coach does not list eight observations. He says: here is the situation, here is
the one thing that matters, here is the counter-reading, and here is the question
the player has to answer. This patch adds exactly that on top of the existing
fact/read structure, without changing what the facts are.
"""
import pathlib

root = pathlib.Path(__file__).resolve().parents[1]
p = root / 'collector' / 'insight.py'
s = p.read_text(encoding='utf-8')

helpers = '''

# --- impact and human framing -----------------------------------------------

# Weight by "how much would this change the decision", not by how easy it is.
IMPACT = {
    '受闪': 40,
    '孤立': 35,
    '人数处于劣势': 30,
    '视野里有敌人': 35,
    '拿不到': 32,
    '被墙挡住': 30,
    '血量': 28,
    '没有可用的存活队友': 20,
    '配合': 15,
    '有支援': 12,
    '身边有烟': 10,
}

QUESTIONS = (
    ('受闪', '这一刻他还能给队友什么信息，还是只剩自保？'),
    ('孤立', '孤立是他自己的选择，还是队伍把他留在了那里？'),
    ('人数处于劣势', '劣势下这一枪该不该接，换什么条件才值得接？'),
    ('视野里有敌人', '他看到之后的第一反应，是打还是先要位置？'),
    ('拿不到', '信息拿不到的时候，是等、是绕，还是换个人去看？'),
    ('血量', '这个血量下，他还有什么理由主动开火？'),
    ('身边有烟', '烟是帮他的，还是把他也一起挡住了？'),
)


def impact_of(read, context):
    """0-100: how much this observation would change what the player should do."""
    claim = read.get('claim') or ''
    score = 0
    for key, weight in IMPACT.items():
        if key in claim:
            score = max(score, weight)
    if context.get('recent_contact'):
        score += 8
    if context.get('low_hp'):
        score += 10
    score += {'high': 10, 'medium': 5, 'low': 0}.get(read.get('confidence') or '', 0)
    return min(100, score)


def focus_question(focus):
    if not focus:
        return '这一刻他还有别的选择吗？'
    claim = focus[0].get('claim') or ''
    for key, question in QUESTIONS:
        if key in claim:
            return question
    return '如果只能改一件事，他会改哪里？'


def compose(situation, focus):
    """Two or three sentences, the way a person would explain the moment."""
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
    return ''.join(parts)

'''

anchor = "def _situation(name, alive, seconds, mates, enemies, near_d, near_pid, names, blind, smokes, plant):"
assert s.count(anchor) == 1
s = s.replace(anchor, helpers.strip('\n') + '\n\n\n' + anchor)

# 在 return 之前加入排序与成文
old_ret = """    return {'moment': {'round': number, 'tick': tick, 'player': pid, 'name': name},
            'situation': situation, 'knowns': knowns, 'reads': reads,
            'unknowns': unknowns, 'checklist': checklist}"""
new_ret = """    context = {'recent_contact': bool(recent), 'low_hp': alive and isinstance(me.get('hp'), int)
               and me['hp'] < 40}
    for read in reads:
        read['impact'] = impact_of(read, context)
    reads.sort(key=lambda item: (-item['impact'], item['claim']))
    focus, other = reads[:3], reads[3:]
    return {'moment': {'round': number, 'tick': tick, 'player': pid, 'name': name},
            'situation': situation, 'knowns': knowns,
            'focus': focus, 'other': other, 'reads': reads,
            'story': compose(situation, focus),
            'question': focus_question(focus),
            'unknowns': unknowns, 'checklist': checklist}"""
assert s.count(old_ret) == 1
s = s.replace(old_ret, new_ret)
p.write_text(s, encoding='utf-8')
print('insight.py: impact ranking + human framing added')
