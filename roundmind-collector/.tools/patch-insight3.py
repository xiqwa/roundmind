"""Only count utility as 'applicable' when it is close enough to matter to this player."""
import pathlib

root = pathlib.Path(__file__).resolve().parents[1]
p = root / 'collector' / 'insight.py'
s = p.read_text(encoding='utf-8')

old = """    any_utility = bool(_active(effects, 'smokegrenade', tick)) or blind_left is not None"""
new = """    utility_relevant = bool(smokes_near) or blind_left is not None
    if not utility_relevant and me['alive'] and me['pos'][0] is not None:
        # 地图另一头的烟与他这一刻无关，只有附近 1200 单位内才算"该有答案"。
        utility_relevant = any(
            s.get('position') and None not in s['position']
            and _dist(me['pos'], tuple(s['position'])) < 1200
            for s in _active(effects, 'smokegrenade', tick))"""
assert s.count(old) == 1
s = s.replace(old, new)
s = s.replace("'utility': (bool(smokes_near) or blind_left is not None) if any_utility else None,",
              "'utility': (bool(smokes_near) or blind_left is not None) if utility_relevant else None,")
p.write_text(s, encoding='utf-8')
print('utility applicability scoped to 1200 units')
