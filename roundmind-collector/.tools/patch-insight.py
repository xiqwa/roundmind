"""Apply the utility-scoping fix and move the evaluation window to the decision moment."""
import pathlib

root = pathlib.Path(__file__).resolve().parents[1]

# --- engine: scope utility to the player -----------------------------------
p = root / 'collector' / 'insight.py'
s = p.read_text(encoding='utf-8')

old = """    smokes = _active(effects, 'smokegrenade', tick)
    if me['alive'] and smokes and me['pos'][0] is not None:
        close = [s for s in smokes
                 if s.get('position') and None not in s['position']
                 and _dist(me['pos'], tuple(s['position'])) < SMOKE_RADIUS * 3]
        if close:
            knowns.append({'fact': f"身边 {len(close)} 处烟体正在生效（按落点半径估算）",
                           'tick': tick, 'source': 'geometry'})"""
new = """    smokes = _active(effects, 'smokegrenade', tick)
    smokes_near = []
    if me['alive'] and me['pos'][0] is not None:
        smokes_near = [s for s in smokes
                       if s.get('position') and None not in s['position']
                       and _dist(me['pos'], tuple(s['position'])) < SMOKE_RADIUS * 3]
    if smokes_near:
        knowns.append({'fact': f"身边 {len(smokes_near)} 处烟体正在生效（按落点半径估算）",
                       'tick': tick, 'source': 'geometry'})"""
assert s.count(old) == 1, 'utility block not found'
s = s.replace(old, new)

old2 = """    if smokes:
        reads.append({'claim': '场上有烟，进点与架枪的时间窗要按烟算',
                      'why': f'当前生效烟体 {len(smokes)} 处',"""
new2 = """    if smokes_near:
        reads.append({'claim': '身边有烟，进点与架枪的时间窗要按烟算',
                      'why': f'身边生效烟体 {len(smokes_near)} 处',"""
assert s.count(old2) == 1, 'smoke read not found'
s = s.replace(old2, new2)
s = s.replace("'utility': bool(smokes) or blind_left is not None,",
              "'utility': bool(smokes_near) or blind_left is not None,")
p.write_text(s, encoding='utf-8')
print('insight.py: utility now scoped to the player')

# --- eval: look at the decision moment, not the corpse ---------------------
e = root / '.tools' / 'eval-insight.py'
t = e.read_text(encoding='utf-8')
old3 = """            for kill in (k for k in kills if k['round'] == number):
                out = insight.explain_from_match(
                    match, replay, kill['tick'], kill.get('victim_id') or kill.get('actor_id'),
                    names=names, tactics_round=tactic_rounds.get(number))"""
new3 = """            live = replay.get('live_tick') or 0
            for kill in (k for k in kills if k['round'] == number):
                # 教练看的是决策时刻，不是倒下之后：取阵亡前 2 秒。
                moment = max(live, kill['tick'] - 2 * 64)
                out = insight.explain_from_match(
                    match, replay, moment, kill.get('victim_id') or kill.get('actor_id'),
                    names=names, tactics_round=tactic_rounds.get(number))"""
assert t.count(old3) == 1, 'eval loop not found'
t = t.replace(old3, new3)
e.write_text(t, encoding='utf-8')
print('eval-insight.py: sampling moved to 2s before death')
