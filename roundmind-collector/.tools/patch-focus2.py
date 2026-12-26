"""Stop the generic 'blocked line' read from dominating, and vary the question.

The measurement showed the same sentence in 55% of moments: whenever the nearest
enemy happened to be behind a wall, we said "he gets no information from that
side". That is true almost always and therefore useless. A blocked line only
matters when the threat is close AND he is actually looking that way; otherwise it
is background and should stay out of the focus list.
"""
import pathlib

root = pathlib.Path(__file__).resolve().parents[1]
p = root / 'collector' / 'insight.py'
s = p.read_text(encoding='utf-8')

# 1) 收紧"被挡住"推断：必须近 + 在视野方向，才算"拿不到情报"
old = """        elif blocked:
            reads.append({'claim': '最近的威胁被挡住，这一刻他拿不到那边的情报',
                          'why': f"{len(blocked)} 条视线被墙或烟截断",
                          'alternative': '挡住不等于安全，对手也可能从别的角度出来',
                          'confidence': 'medium'})"""
new = """        elif blocked:
            nearest_blocked = blocked[0]
            # 只有"近且在看的那个方向被挡"才影响判断；地图上随便一堵墙不算。
            if nearest_blocked['distance'] <= 900 and nearest_blocked.get('in_fov'):
                reads.append({'claim': '盯着的那条线被挡住了，这一刻他拿不到那边的情报',
                              'why': f"最近敌人 {nearest_blocked['distance']} 单位，"
                                     f"视线被{'墙' if nearest_blocked['geometry'] == 'blocked' else '烟'}截断",
                              'alternative': '挡住不等于安全，对手也可能从别的角度出来',
                              'confidence': 'medium'})"""
assert s.count(old) == 1
s = s.replace(old, new)

# 2) 问题库按类别给多个变体，按 tick 稳定挑选（保持确定性）
old_q = """QUESTIONS = (
    ('受闪', '这一刻他还能给队友什么信息，还是只剩自保？'),
    ('孤立', '孤立是他自己的选择，还是队伍把他留在了那里？'),
    ('人数处于劣势', '劣势下这一枪该不该接，换什么条件才值得接？'),
    ('视野里有敌人', '他看到之后的第一反应，是打还是先要位置？'),
    ('拿不到', '信息拿不到的时候，是等、是绕，还是换个人去看？'),
    ('血量', '这个血量下，他还有什么理由主动开火？'),
    ('身边有烟', '烟是帮他的，还是把他也一起挡住了？'),
)"""
new_q = """QUESTIONS = (
    ('受闪', ('这一刻他还能给队友什么信息，还是只剩自保？',
              '画面白着的时候，他这一步该不该动？')),
    ('孤立', ('孤立是他自己的选择，还是队伍把他留在了那里？',
              '一个人守这条线，他能撑到队友回防吗？')),
    ('人数处于劣势', ('劣势下这一枪该不该接，换什么条件才值得接？',
                      '少一个人时，是抢回人数还是先换空间？')),
    ('视野里有敌人', ('他看到之后的第一反应，是打还是先要位置？',
                      '这个距离开火，收益和暴露哪个更大？')),
    ('盯着的那条线', ('看不见那条线的时候，他要等多久才换位置？',
                      '这条线断了，谁能替他把信息补上？')),
    ('血量', ('这个血量下，他还有什么理由主动开火？',
              '残血时换个位置，比留在这里更划算吗？')),
    ('身边有烟', ('烟是帮他的，还是把他也一起挡住了？',
                  '烟起之后，他应该往前还是要位置？')),
)"""
assert s.count(old_q) == 1
s = s.replace(old_q, new_q)

old_fq = """def focus_question(focus):
    if not focus:
        return '这一刻他还有别的选择吗？'
    claim = focus[0].get('claim') or ''
    for key, question in QUESTIONS:
        if key in claim:
            return question
    return '如果只能改一件事，他会改哪里？'"""
new_fq = """def focus_question(focus, tick=0):
    if not focus:
        return '这一刻他还有别的选择吗？'
    claim = focus[0].get('claim') or ''
    for key, variants in QUESTIONS:
        if key in claim:
            # 同一个问题不要每秒都重复；按 tick 稳定轮换，结果仍然确定。
            return variants[int(tick or 0) % len(variants)]
    return '如果只能改一件事，他会改哪里？'"""
assert s.count(old_fq) == 1
s = s.replace(old_fq, new_fq)

s = s.replace("'question': focus_question(focus),", "'question': focus_question(focus, tick),")
p.write_text(s, encoding='utf-8')
print('insight.py: blocked-read tightened, questions varied')
