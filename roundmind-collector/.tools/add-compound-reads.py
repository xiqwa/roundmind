"""Add compound reads: two recorded facts combined into one judgement.

A single-fact read says "he is isolated". A coach says "his teammate just died, and
nobody else is covering that side, so he is the only eye on that lane". The second
sentence is what makes the analysis feel like reasoning rather than a dashboard.

Every compound read below names both facts it combines, so it can still be checked
tick by tick. No prescriptions, no intent.
"""
import pathlib

root = pathlib.Path(__file__).resolve().parents[1]
p = root / 'collector' / 'insight.py'
s = p.read_text(encoding='utf-8')

# 1) 需要知道"最近谁死了/谁杀了"——在 recent 之后计算阵营级事实
old_recent = """    recent = _recent(kills, number, tick)
    if not recent:"""
new_recent = """    recent = _recent(kills, number, tick)
    mate_down = any(k.get('victim_side') == me['side'] for k in recent
                    if k.get('victim_id') != pid)
    we_killed = any(k.get('enemy') and k.get('side') == me['side'] for k in recent)
    if not recent:"""
assert s.count(old_recent) == 1
s = s.replace(old_recent, new_recent)

# 2) 复合推断：放在单条推断之后、排序之前
anchor = """    context = {'recent_contact': bool(recent), 'low_hp': alive and isinstance(me.get('hp'), int)
               and me['hp'] < 40}"""
compound = '''    # --- 复合判断：两个事实连起来才说明问题 -------------------------------
    if alive and mate_down and near_d is not None and near_d >= ISOLATED:
        reads.append({'claim': '队友刚倒下，而他离其他人很远，这条线短时间内只剩他在看',
                      'why': f'最近 10 秒内有队友阵亡，最近队友仍在 {round(near_d)} 单位外',
                      'alternative': '也可能队伍已经决定放弃这一侧，只是他没来得及退',
                      'confidence': 'high'})
    if alive and mate_down and enemy_d is not None and enemy_d <= THREAT_RANGE:
        reads.append({'claim': '刚少一个人，最近的敌人已经压到近处，人数差可能马上被利用',
                      'why': f'队友阵亡与敌人 {round(enemy_d)} 单位的距离同时成立',
                      'alternative': '对面也可能只是路过，不一定会马上打进来',
                      'confidence': 'high'})
    if alive and we_killed and len(mates) + 1 > len(enemies):
        reads.append({'claim': '刚拿到人头，人数占优，这一下的选择比平时多',
                      'why': f'最近 10 秒内有己方击杀，当前 {len(mates) + 1} 对 {len(enemies)}',
                      'alternative': '优势也可能让人放松，站位是否收好要看后续几秒',
                      'confidence': 'medium'})
    if alive and blind_left is not None and enemy_d is not None and enemy_d <= 600:
        reads.append({'claim': '画面还白着，近处已经有人，他要同时处理恢复视线和防近点',
                      'why': f'受闪还剩 {blind_left} 秒，最近敌人 {round(enemy_d)} 单位',
                      'alternative': '闪光也可能同样影响了对面，双方都在盲区里',
                      'confidence': 'medium'})
    if alive and plant and me['side'] == 'CT':
        reads.append({'claim': '包已经下了，防守方现在要按回防时间窗决定抢还是等',
                      'why': f'C4 已在第 {(plant["tick"] - live) / HZ:.0f} 秒安放',
                      'alternative': '也可能队伍已经放弃这一分，改为保存装备',
                      'confidence': 'medium'})

''' + anchor
assert s.count(anchor) == 1
s = s.replace(anchor, compound)

# 3) 给复合推断更高的权重（它们组合了两个事实）
s = s.replace("""    '这一刻是孤立的': 36,""",
              """    '这一刻是孤立的': 36,
    '队友刚倒下': 44,
    '刚少一个人': 45,
    '刚拿到人头': 30,
    '画面还白着': 42,
    '包已经下了': 32,""")

# 4) 起句
s = s.replace("""    ('正在看的方向', '视线的问题在于：'),""",
              """    ('正在看的方向', '视线的问题在于：'),
    ('队友刚倒下', '先说队友：'),
    ('刚少一个人', '局势刚变：'),
    ('刚拿到人头', '节奏在你们这边：'),
    ('画面还白着', '他现在是半盲的：'),
    ('包已经下了', '进入残局阶段了：'),""")

# 5) 追问
s = s.replace("""    ('过渡姿态', ('这个中间姿态，是他在等消息，还是还没决定去哪？',)),""",
              """    ('过渡姿态', ('这个中间姿态，是他在等消息，还是还没决定去哪？',)),
    ('队友刚倒下', ('队友倒下之后这几秒，谁该替他看那条线？',
                    '这个空档是队伍安排出来的，还是没人反应过来？')),
    ('刚少一个人', ('人数刚变，是该立刻抢回来，还是先稳住位置？',)),
    ('画面还白着', ('白屏这几秒，他该退还是该喊队友接手？',)),
    ('包已经下了', ('回防时间窗还剩多少，够不够打完这一轮？',)),""")

p.write_text(s, encoding='utf-8')
print('compound reads added')
