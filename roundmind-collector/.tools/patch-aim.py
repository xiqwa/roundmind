"""Add a crosshair block: where he is looking versus where the danger is.

This is the sentence a coach actually says: "you were holding the A-short angle,
but the threat came from B." The demo records yaw, so the direction is a fact; the
angle to the nearest threat and whether that line is clear are estimates. The
module keeps the two apart and never claims he did not see something just because
he was facing elsewhere — an off-angle player may still have information from a
teammate.
"""
import pathlib

root = pathlib.Path(__file__).resolve().parents[1]
p = root / 'collector' / 'insight.py'
s = p.read_text(encoding='utf-8')

# 1. 插入准星分析函数
anchor = "def focus_question(focus, tick=0):"
helper = '''def _frames_before(frames, tick, back=32):
    """The sampled frame closest to `back` ticks before `tick`."""
    target = tick - back
    best = None
    for frame in frames or ():
        if frame[0] <= target:
            best = frame
        else:
            break
    return best


def _yaw_delta(a, b):
    if not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
        return None
    return abs((a - b + 180) % 360 - 180)


def aim_context(frames, tick, pid, me, visibility):
    """Where the crosshair points, and how that lines up with the nearest threat."""
    if not me or not me['alive']:
        return None
    yaw = me.get('yaw')
    if not isinstance(yaw, (int, float)):
        return None
    previous = _rows(_frames_before(frames, tick))
    prev_me = previous.get(pid)
    turn = None
    if prev_me and isinstance(prev_me.get('yaw'), (int, float)):
        delta = _yaw_delta(yaw, prev_me['yaw'])
        if delta is not None:
            turn = round(delta / 0.5, 1)        # 0.5 秒窗口里的平均转速

    out = {'yaw': round(yaw, 1), 'pitch': round(me.get('pitch') or 0.0, 1),
           'turn_deg_s': turn, 'nearest_angle': None, 'nearest_distance': None,
           'facing': None, 'line_clear': None}
    if not visibility or not visibility.get('enemies'):
        return out
    nearest = visibility['enemies'][0]
    out['nearest_angle'] = nearest.get('angle')
    out['nearest_distance'] = nearest.get('distance')
    out['line_clear'] = nearest.get('geometry') == 'clear' and not nearest.get('smoke_on_line')
    angle = nearest.get('angle')
    if angle is None:
        out['facing'] = 'unknown'
    elif angle <= 25:
        out['facing'] = 'toward'
    elif angle <= 90:
        out['facing'] = 'angled'
    else:
        out['facing'] = 'away'
    return out


'''
assert s.count(anchor) == 1
s = s.replace(anchor, helper + anchor)

# 2. 在可见性事实之后补准星事实与推断
old_vis_tail = """    else:
        unknowns.append('这一刻的可见性无法核实（本机没有该地图的碰撞网格）')
"""
new_vis_tail = """    else:
        unknowns.append('这一刻的可见性无法核实（本机没有该地图的碰撞网格）')

    aim = aim_context(frames, tick, pid, me, visibility)
    if aim and aim.get('facing'):
        distance = aim.get('nearest_distance')
        angle = aim.get('nearest_angle')
        if aim['facing'] == 'toward' and distance is not None:
            knowns.append({'fact': f"准星对着最近威胁的方向（偏 {angle}°，{distance} 单位）",
                           'tick': tick, 'source': 'demo'})
        elif aim['facing'] == 'away' and distance is not None:
            knowns.append({'fact': f"准星背对最近威胁（偏 {angle}°，{distance} 单位）",
                           'tick': tick, 'source': 'demo'})
        elif angle is not None and distance is not None:
            knowns.append({'fact': f"准星与最近威胁相差 {angle}°（{distance} 单位）",
                           'tick': tick, 'source': 'demo'})
"""
assert s.count(old_vis_tail) == 1
s = s.replace(old_vis_tail, new_vis_tail)

# 3. 准星推断（放在可见性推断之前）
anchor3 = """    if visibility:
        seen = [e for e in visibility['enemies'] if e['visible']]
        blocked = [e for e in visibility['enemies']"""
aim_reads = """    if aim and aim.get('facing'):
        distance = aim.get('nearest_distance') or 0
        if aim['facing'] == 'away' and distance <= 900:
            reads.append({'claim': '他正看着的方向没有威胁，最近的敌人却在身后不远处',
                          'why': f"准星偏离 {aim['nearest_angle']}°，距离 {distance} 单位",
                          'alternative': '背身也可能是队形安排——有人替他看那一边',
                          'confidence': 'high'})
        elif aim['facing'] == 'toward' and aim.get('line_clear') is False:
            reads.append({'claim': '准星架的方向是对的，但这条线此时此刻并不通',
                          'why': f"对着 {aim['nearest_angle']}° 方向，视线却被挡",
                          'alternative': '他可能在等烟散或等队友先动，架住本身就是目的',
                          'confidence': 'medium'})
        elif aim['facing'] == 'toward':
            reads.append({'claim': '准星正架着威胁来的方向，这一步的站位是有准备的',
                          'why': f"偏差只有 {aim['nearest_angle']}°，距离 {distance} 单位",
                          'alternative': '架对方向不等于能打到，身位和掩体仍需核对',
                          'confidence': 'medium'})
        elif aim['facing'] == 'angled':
            reads.append({'claim': '准星在侧向，既不正面架也不完全背对，属于过渡姿态',
                          'why': f"与最近威胁相差 {aim['nearest_angle']}°",
                          'alternative': '过渡姿态可能正是他想要的，不用急着下结论',
                          'confidence': 'low'})
        if aim.get('turn_deg_s') and aim['turn_deg_s'] >= 60:
            reads.append({'claim': '他正在快速转身，说明这一刻状态在变化',
                          'why': f"半秒内转了约 {aim['turn_deg_s']:.0f}°",
                          'alternative': '也可能只是常规搜点，不一定是反应',
                          'confidence': 'low'})

    if visibility:
        seen = [e for e in visibility['enemies'] if e['visible']]"""
assert s.count(anchor3) == 1
s = s.replace(anchor3, aim_reads)

# 4. checklist 增加 aim
old_check = """        'vision': True if visibility else None,"""
new_check = """        'vision': True if visibility else None,
        'aim': bool(aim and aim.get('facing')),"""
assert s.count(old_check) == 1
s = s.replace(old_check, new_check)

# 5. 影响权重与起句
s = s.replace("""    '身边有烟': 10,
}""", """    '身边有烟': 10,
    '正看着的方向没有威胁': 38,
    '准星架的方向是对的': 26,
    '正在快速转身': 14,
}""")
s = s.replace("""    ('正在看的方向', '视线的问题在于：'),""",
              """    ('正在看的方向', '视线的问题在于：'),
    ('正看着的方向没有威胁', '先说朝向：'),
    ('准星架的方向是对的', '朝向这一步是对的：'),
    ('正在快速转身', '他正在转身：'),""")
p.write_text(s, encoding='utf-8')
print('insight.py: crosshair block added')
