"""Turn absence into information, add two more reads, and make the checklist honest.

A coach does not only say "there is a smoke", he also says "no utility was used
yet" and "nothing has happened for ten seconds". Those absences are knowledge and
belong in the facts. The checklist then separates "applicable but unknown" from
"nothing to answer", so the coverage number stops rewarding easy moments.
"""
import pathlib

root = pathlib.Path(__file__).resolve().parents[1]
p = root / 'collector' / 'insight.py'
s = p.read_text(encoding='utf-8')

# --- 1. absence facts ------------------------------------------------------
old_recent = """    recent = _recent(kills, number, tick)
    if recent:"""
new_recent = """    recent = _recent(kills, number, tick)
    if not recent:
        knowns.append({'fact': '最近 10 秒内没有击杀记录', 'tick': tick, 'source': 'demo'})
    if recent:"""
assert s.count(old_recent) == 1
s = s.replace(old_recent, new_recent)

old_plant = """    plant = next((e for e in c4 or ()
                  if e.get('action') == 'bomb_planted' and e.get('round') == number
                  and e.get('tick') is not None and e['tick'] <= tick), None)
    if plant:"""
new_plant = """    plant = next((e for e in c4 or ()
                  if e.get('action') == 'bomb_planted' and e.get('round') == number
                  and e.get('tick') is not None and e['tick'] <= tick), None)
    if not plant:
        knowns.append({'fact': '此时尚未下包', 'tick': tick, 'source': 'demo'})
    if plant:"""
assert s.count(old_plant) == 1
s = s.replace(old_plant, new_plant)

old_mates = """    near_d, near_pid = _nearest(rows, pid, me['side'])
    if near_d is not None:"""
new_mates = """    near_d, near_pid = _nearest(rows, pid, me['side'])
    if near_d is None and alive:
        knowns.append({'fact': '当前帧内没有其他存活队友', 'tick': tick, 'source': 'demo'})
    if near_d is not None:"""
assert s.count(old_mates) == 1
s = s.replace(old_mates, new_mates)

# --- 2. two more reads -----------------------------------------------------
anchor = """    if smokes_near:
        reads.append({'claim': '身边有烟，进点与架枪的时间窗要按烟算',"""
extra = """    if alive and isinstance(me.get('hp'), int) and me['hp'] < 40:
        reads.append({'claim': '血量已经很低，这一下更像是最后的选择而不是常规交火',
                      'why': f'本人 HP 只有 {me["hp"]}',
                      'alternative': '低血量也可能是刚完成一次换人，位置主动权还在他手上',
                      'confidence': 'medium'})

    weapon = (me.get('weapon') or '').lower()
    if alive and side_eco.get('kind') in ('eco', 'force') and weapon.startswith(('ak', 'm4', 'awp')):
        reads.append({'claim': '经济局手里却有长枪，可能是保下来的枪，掉枪代价比平时更大',
                      'why': f'{side_eco["label"]} 但当前武器是 {me.get("weapon")}',
                      'alternative': '也可能刚从对手手里捡到，来源无法从录像确认',
                      'confidence': 'low'})

    if smokes_near:
        reads.append({'claim': '身边有烟，进点与架枪的时间窗要按烟算',"""
assert s.count(anchor) == 1
s = s.replace(anchor, extra)

# --- 3. honest checklist: None means "not applicable" ----------------------
old_check = """    checklist = {
        'sampled': True,
        'position': me['pos'][0] is not None,
        'hp_weapon': alive,
        'teammates': near_d is not None,
        'enemy_presence': enemy_d is not None,
        'utility': bool(smokes_near) or blind_left is not None,
        'recent_contact': bool(recent),
        'objective': plant is not None,
        'economy': bool(side_eco.get('label')),
        'tactics': bool(tactics_round and tactics_round.get('primary')),
    }"""
new_check = """    # None = 这一刻没有可回答的内容（本来就没事发生），False = 应该有但拿不到。
    any_utility = bool(_active(effects, 'smokegrenade', tick)) or blind_left is not None
    any_contact = bool(_recent(kills, number, tick, window=15 * HZ))
    checklist = {
        'sampled': True,
        'position': me['pos'][0] is not None,
        'hp_weapon': alive,
        'teammates': True if not alive else (near_d is not None or not mates),
        'enemy_presence': enemy_d is not None,
        'utility': (bool(smokes_near) or blind_left is not None) if any_utility else None,
        'recent_contact': any_contact,
        'objective': (plant is not None) if plant or any(
            e.get('action') == 'bomb_planted' and e.get('round') == number for e in c4 or ()) else None,
        'economy': bool(side_eco.get('label')),
        'tactics': bool(tactics_round and tactics_round.get('primary')),
    }"""
assert s.count(old_check) == 1
s = s.replace(old_check, new_check)
p.write_text(s, encoding='utf-8')
print('insight.py: absence facts + 2 reads + applicable-aware checklist')

# --- 4. eval: coverage over applicable items only --------------------------
e = root / '.tools' / 'eval-insight.py'
t = e.read_text(encoding='utf-8')
old_cov = """                sampled += 1
                reads_total += len(out['reads'])
                facts_total += len(out['knowns'])
                for key in keys:
                    if out['checklist'].get(key):
                        hits[key] += 1"""
new_cov = """                sampled += 1
                reads_total += len(out['reads'])
                facts_total += len(out['knowns'])
                for key in keys:
                    value = out['checklist'].get(key)
                    if value is None:
                        continue            # 这一刻没有可回答的内容，不计入分母
                    applicable[key] += 1
                    if value:
                        hits[key] += 1"""
assert t.count(old_cov) == 1
t = t.replace(old_cov, new_cov)
t = t.replace("    hits = {k: 0 for k in keys}", "    hits = {k: 0 for k in keys}\n    applicable = {k: 0 for k in keys}")
old_print = """    print('信息清单覆盖率（职业教练会先确认的项）:')
    for key in keys:
        print(f'  {key:<16} {hits[key] / sampled * 100:5.1f}%  ({hits[key]}/{sampled})')
    overall = sum(hits.values()) / (sampled * len(keys)) * 100
    print(f'  {"合计":<16} {overall:5.1f}%')"""
new_print = """    print('信息清单覆盖率（只在"这一刻该有答案"的样本上统计）:')
    for key in keys:
        total = applicable[key]
        rate = hits[key] / total * 100 if total else 0.0
        print(f'  {key:<16} {rate:5.1f}%  ({hits[key]}/{total})')
    overall = sum(hits.values()) / max(1, sum(applicable.values())) * 100
    print(f'  {"合计":<16} {overall:5.1f}%')"""
assert t.count(old_print) == 1
t = t.replace(old_print, new_print)
e.write_text(t, encoding='utf-8')
print('eval-insight.py: coverage over applicable samples')
