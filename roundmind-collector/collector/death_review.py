"""Explain a single death the way a coach reviews it.

Stats say a player died. A coach asks four things in order: where was he, who could
have helped, was he looking the right way, and was the kill traded. This module
answers exactly those from recorded events, and separates the factors that are
recorded facts (distance, facing, HP) from the ones that are geometry estimates
(line of sight at the moment of the kill).

It never says "he should have". It lists the factors, and for each one notes what
was true — the reader draws the conclusion.
"""
from __future__ import annotations

import math

HZ = 64
TRADE_WINDOW = 5 * HZ      # a revenge kill within 5s counts as a trade
ISOLATED = 1200.0
CLOSE = 600.0


def _dist(a, b):
    return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2) ** 0.5


def _rows(frame):
    out = {}
    for row in (frame[1] if frame else ()):
        steamid, side, alive, x, y, z, yaw, pitch, hp, weapon, *rest = row
        out[steamid] = {'side': side, 'alive': bool(alive), 'pos': (x, y, z),
                        'yaw': yaw, 'hp': hp, 'weapon': weapon}
    return out


def _frame_at(frames, tick):
    best = None
    for frame in frames or ():
        if frame[0] <= tick:
            best = frame
        else:
            break
    return best


def _angle_gap(yaw, source, target):
    if not isinstance(yaw, (int, float)) or None in target:
        return None
    dx, dy = target[0] - source[0], target[1] - source[1]
    if not (dx or dy):
        return 0.0
    bearing = math.degrees(math.atan2(dy, dx))
    return round(abs((bearing - yaw + 180) % 360 - 180), 1)


def _line_of_sight(match, source, target, smokes, number, tick):
    """Geometry estimate: was there a clear line at the kill tick."""
    try:
        from .position import find_geometry, _checker, _trace
    except ImportError:
        return None
    asset = find_geometry(match.get('map'), (match.get('header') or {}).get('patch_version'))
    if asset is None:
        return None
    try:
        stat = asset.path.stat()
        checker = _checker(asset.path, stat.st_mtime_ns, stat.st_size)
        return _trace(checker, source, target, smokes)['state']
    except Exception:
        return None


def review_death(match, replay_round, kill, names=None, effects=None):
    """Causal review of one death: factors first, then a plain-language story."""
    number = kill.get('round')
    tick = kill.get('tick')
    names = names or {p['id']: p['name'] for p in match.get('players', ())}
    victim, killer = kill.get('victim_id'), kill.get('actor_id')
    victim_name = names.get(victim, victim)
    killer_name = names.get(killer, killer)

    frames = replay_round.get('frames') or []
    # 中弹那一帧本人已阵亡、坐标为空，退到 0.25 秒前取位置
    rows = _rows(_frame_at(frames, tick - 16) or _frame_at(frames, tick))
    me = rows.get(victim) or {}
    him = rows.get(killer) or {}
    live = replay_round.get('live_tick') or 0
    seconds = round((tick - live) / HZ, 1)

    factors = []
    distance = None
    if None not in me.get('pos', (None,)) and None not in him.get('pos', (None,)):
        distance = round(_dist(me['pos'], him['pos']))
        factors.append({'factor': '距离', 'value': f'{distance} 单位',
                        'kind': 'demo'})

    angle = None
    if me.get('pos') and him.get('pos'):
        angle = _angle_gap(me.get('yaw'), me['pos'], him['pos'])
        if angle is not None:
            if angle <= 30:
                reading = '正对着凶手'
            elif angle <= 90:
                reading = '侧对凶手'
            else:
                reading = '背对凶手'
            factors.append({'factor': '朝向', 'value': f'{reading}（偏 {angle}°）',
                            'kind': 'demo'})

    if me.get('hp') is not None:
        factors.append({'factor': '血量', 'value': str(me['hp']), 'kind': 'demo'})

    # 队友距离：用凶手击杀前的最后一帧
    mate_distance = None
    my_side = me.get('side')
    if my_side and me.get('pos') and None not in me['pos']:
        for pid, state in rows.items():
            if pid == victim or not state['alive'] or state['side'] != my_side:
                continue
            if None in state['pos'] or state['pos'] == me['pos']:
                continue
            d = _dist(me['pos'], state['pos'])
            if mate_distance is None or d < mate_distance:
                mate_distance = d
    if mate_distance is not None:
        alone = '孤立（无队友在 1200 内）' if mate_distance > ISOLATED else (
            '有队友贴身' if mate_distance <= 400 else '有队友但不在身边')
        factors.append({'factor': '支援', 'value': f'{round(mate_distance)} 单位 · {alone}',
                        'kind': 'demo'})
    else:
        factors.append({'factor': '支援', 'value': '当时没有存活的队友采样', 'kind': 'demo'})

    # 补枪：凶手是否在窗口内被反杀
    traded = None
    traded_by = None
    for other in match.get('kills', ()):
        if other.get('round') != number or not other.get('tick'):
            continue
        if other['tick'] <= tick or other['tick'] > tick + TRADE_WINDOW:
            continue
        if other.get('victim_id') == killer and other.get('side') == my_side:
            traded = round((other['tick'] - tick) / HZ, 1)
            traded_by = names.get(other.get('actor_id'), other.get('actor_id'))
            break
    if traded is not None:
        factors.append({'factor': '补枪', 'value': f'{traded} 秒后 {traded_by} 反杀凶手', 'kind': 'demo'})
    else:
        factors.append({'factor': '补枪', 'value': '五秒内没有人替他反杀凶手', 'kind': 'demo'})

    # 视线（几何）
    los = None
    if me.get('pos') and him.get('pos') and None not in me['pos'] and None not in him['pos']:
        try:
            from .effects import active_smokes
            smokes = active_smokes(match, number, tick) if effects is None else effects
        except Exception:
            smokes = []
        los = _line_of_sight(match, me['pos'], him['pos'], smokes, number, tick)
        if los is not None:
            if los == 'clear':
                factors.append({'factor': '视线', 'value': '交火瞬间视线是通的', 'kind': 'geometry'})
            else:
                # 人已经被打死，说明子弹是通的；此时几何说"被挡"多半是网格版本或采样高度的问题，
                # 把它当成不可靠的估计如实标注，而不是给出与结果矛盾的结论。
                factors.append({
                    'factor': '视线',
                    'value': '几何估计显示视线受阻，但子弹确实命中，这条估计不可靠（可能是网格版本或采样问题）',
                    'kind': 'geometry-unreliable'})

    story = _story(victim_name, killer_name, weapon=kill.get('weapon'), seconds=seconds,
                   headshot=kill.get('headshot'), angle=angle, distance=distance,
                   mate_distance=mate_distance, traded=traded, traded_by=traded_by,
                   hp=me.get('hp'))

    return {
        'round': number,
        'tick': tick,
        'seconds': seconds,
        'victim': {'id': victim, 'name': victim_name},
        'killer': {'id': killer, 'name': killer_name},
        'weapon': kill.get('weapon'),
        'headshot': bool(kill.get('headshot')),
        'factors': factors,
        'story': story,
        'line_of_sight': los,
    }


def _story(name, killer_name, weapon, seconds, headshot, angle, distance,
           mate_distance, traded, traded_by, hp):
    head = f"第 {seconds} 秒，{name} 被 {killer_name} 用 {weapon}{' 爆头' if headshot else ''}击杀。"
    parts = [head]
    if angle is not None:
        if angle > 90:
            parts.append(f"开火时他背对着凶手（偏 {angle}°）。")
        elif angle <= 30:
            parts.append(f"他当时正对着凶手（偏 {angle}°），这是一次正面对枪。")
        else:
            parts.append(f"凶手在他的侧向（偏 {angle}°）。")
    if distance is not None:
        parts.append(f"交火距离 {distance} 单位。")
    if mate_distance is not None and mate_distance > ISOLATED:
        parts.append(f"最近的队友在 {round(mate_distance)} 单位外，这一枪没人能替他挡。")
    elif mate_distance is not None and mate_distance <= 400:
        parts.append(f"队友就在 {round(mate_distance)} 单位内。")
    if traded is not None:
        parts.append(f"{traded} 秒后 {traded_by} 反杀了凶手，这一换一打成了。")
    else:
        parts.append("五秒内没有人替他反杀凶手。")
    return ''.join(parts)
