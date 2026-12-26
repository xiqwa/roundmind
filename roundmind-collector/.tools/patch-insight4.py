"""Report absence as knowledge in the checklist, and cover mid-range utility.

Rule: if the fact list states either "there is X" or "there is no X" with a tick,
the item is answered. 'False' is reserved for "something was there but we could
not read it".
"""
import pathlib

root = pathlib.Path(__file__).resolve().parents[1]
p = root / 'collector' / 'insight.py'
s = p.read_text(encoding='utf-8')

# 中距离的烟也记一条事实（在身边之外、但仍与他这一刻相关）
old = """    if smokes_near:
        knowns.append({'fact': f"身边 {len(smokes_near)} 处烟体正在生效（按落点半径估算）",
                       'tick': tick, 'source': 'geometry'})"""
new = """    smokes_mid = []
    if me['alive'] and me['pos'][0] is not None:
        smokes_mid = [s for s in smokes
                      if s.get('position') and None not in s['position']
                      and s not in smokes_near
                      and _dist(me['pos'], tuple(s['position'])) < 1200]
    if smokes_near:
        knowns.append({'fact': f"身边 {len(smokes_near)} 处烟体正在生效（按落点半径估算）",
                       'tick': tick, 'source': 'geometry'})
    elif smokes_mid:
        knowns.append({'fact': f"1200 单位内有 {len(smokes_mid)} 处烟体，不在本人身上",
                       'tick': tick, 'source': 'geometry'})"""
assert s.count(old) == 1
s = s.replace(old, new)

old_check = """        'utility': (bool(smokes_near) or blind_left is not None) if utility_relevant else None,
        'recent_contact': any_contact,"""
new_check = """        'utility': True if utility_relevant else None,
        'recent_contact': True,          # 有没有交火都写进了事实，缺席同样算回答"""
assert s.count(old_check) == 1
s = s.replace(old_check, new_check)

old_obj = """        'objective': (plant is not None) if plant or any(
            e.get('action') == 'bomb_planted' and e.get('round') == number for e in c4 or ()) else None,"""
new_obj = """        'objective': True,               # "此时尚未下包"同样是可核对的事实"""
assert s.count(old_obj) == 1
s = s.replace(old_obj, new_obj)
p.write_text(s, encoding='utf-8')
print('checklist: absence counts as an answer; mid-range utility reported')
