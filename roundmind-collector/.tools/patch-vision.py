"""Wire geometry-based visibility into the moment explanation."""
import pathlib

root = pathlib.Path(__file__).resolve().parents[1]
p = root / 'collector' / 'insight.py'
s = p.read_text(encoding='utf-8')

# 1) explain() 增加 visibility 参数
old_sig = """def explain(frames, effects, kills, c4, round_info, tick, pid, names,
            economy=None, tactics_round=None, map_id=None):"""
new_sig = """def explain(frames, effects, kills, c4, round_info, tick, pid, names,
            economy=None, tactics_round=None, map_id=None, visibility=None):"""
assert s.count(old_sig) == 1
s = s.replace(old_sig, new_sig)

# 2) 在推断段之前插入可见性事实与推断
anchor = """    # --- reads (each with an alternative, never a verdict) ------------------"""
block = """    # --- what he could actually see (geometry + smoke) ---------------------
    vision_state = 'unknown'
    if visibility:
        seen = [e for e in visibility['enemies'] if e['visible']]
        maybe = [e for e in visibility['enemies'] if e['likely_visible']]
        vision_state = 'ok'
        if vision_state == 'ok':
            if seen or maybe:
                names_seen = '、'.join(names.get(e['id'], e['id']) for e in (seen or maybe)[:3])
                knowns.append({'fact': f"几何判定视野内可能有 {len(seen or maybe)} 名敌人：{names_seen}",
                               'tick': tick, 'source': 'geometry'})
            else:
                knowns.append({'fact': '按几何与烟体判断，视野方向内没有可见敌人',
                               'tick': tick, 'source': 'geometry'})
            nearest = visibility['enemies'][0] if visibility['enemies'] else None
            if nearest and not nearest['visible']:
                why = []
                if nearest['geometry'] == 'blocked':
                    why.append('被墙挡住')
                elif nearest['smoke_on_line']:
                    why.append('视线穿烟')
                if nearest.get('in_fov') is False and nearest.get('angle') is not None:
                    why.append(f"不在视野方向（偏 {nearest['angle']}°）")
                if why:
                    knowns.append({'fact': f"最近的敌人 {round(nearest['distance'])} 单位，{'、'.join(why)}",
                                   'tick': tick, 'source': 'geometry'})
    else:
        unknowns.append('这一刻的可见性无法核实（本机没有该地图的碰撞网格）')

    # --- reads (each with an alternative, never a verdict) ------------------"""
assert s.count(anchor) == 1
s = s.replace(anchor, block)

# 3) 可见性推断（放在烟推断之前）
anchor2 = """    if smokes_near:
        reads.append({'claim': '身边有烟，进点与架枪的时间窗要按烟算',"""
vision_read = """    if visibility:
        seen = [e for e in visibility['enemies'] if e['visible']]
        blocked = [e for e in visibility['enemies']
                   if e['geometry'] == 'blocked' or e['smoke_on_line']]
        if seen:
            reads.append({'claim': '视野里有敌人，这一下是有信息支撑的交火',
                          'why': f"几何判定可见 {len(seen)} 人，最近 {seen[0]['distance']} 单位",
                          'alternative': '几何可见不等于画面里真的出现，转身与身位仍可能错过',
                          'confidence': 'medium'})
        elif blocked:
            reads.append({'claim': '最近的威胁被挡住，这一刻他拿不到那边的情报',
                          'why': f"{len(blocked)} 条视线被墙或烟截断",
                          'alternative': '挡住不等于安全，对手也可能从别的角度出来',
                          'confidence': 'medium'})
        elif visibility['enemies']:
            reads.append({'claim': '附近有敌人但都不在视野方向，信息要靠队友或声音补',
                          'why': f"最近 {visibility['enemies'][0]['distance']} 单位，朝向未覆盖",
                          'alternative': '也可能他刚转过去，采样间隔里错过',
                          'confidence': 'low'})

""" + anchor2
assert s.count(anchor2) == 1
s = s.replace(anchor2, vision_read)

# 4) checklist 增加 vision
old_check = """        'economy': bool(side_eco.get('label')),"""
new_check = """        'vision': True if visibility else None,
        'economy': bool(side_eco.get('label')),"""
assert s.count(old_check) == 1
s = s.replace(old_check, new_check)

# 5) explain_from_match 里计算可见性
old_wrap = """    return explain(replay_round.get('frames') or [], round_effects(match, number),
                   match.get('kills') or [], match.get('c4') or [], round_info,
                   tick, pid, names, economy=economy, tactics_round=tactics_round,
                   map_id=match.get('map'))"""
new_wrap = """    frames = replay_round.get('frames') or []
    visibility = None
    try:
        from .vision import enemies as vision_enemies
        rows = _rows(_frame_at(frames, tick))
        visibility = vision_enemies(match, number, tick, pid, rows)
    except Exception:                     # 缺网格或缺采样时退化为"无法核实"
        visibility = None
    return explain(frames, round_effects(match, number),
                   match.get('kills') or [], match.get('c4') or [], round_info,
                   tick, pid, names, economy=economy, tactics_round=tactics_round,
                   map_id=match.get('map'), visibility=visibility)"""
assert s.count(old_wrap) == 1
s = s.replace(old_wrap, new_wrap)
p.write_text(s, encoding='utf-8')
print('insight.py: vision wired in')

# 6) 评估加入 vision 项
e = root / '.tools' / 'eval-insight.py'
t = e.read_text(encoding='utf-8')
t = t.replace("""    keys = ['position', 'hp_weapon', 'teammates', 'enemy_presence', 'utility',
            'recent_contact', 'objective', 'economy', 'tactics']""",
              """    keys = ['position', 'hp_weapon', 'teammates', 'enemy_presence', 'utility',
            'recent_contact', 'objective', 'vision', 'economy', 'tactics']""")
e.write_text(t, encoding='utf-8')
print('eval-insight.py: vision added to the checklist')
