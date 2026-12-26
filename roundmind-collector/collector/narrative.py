"""Turn a round into the story a coach would tell.

The moment explainer answers "what was true at this tick". A coach also needs the
round as a whole: how it opened, where it turned, and which single decision decided
it. That is what this module builds, using only recorded events:

- the tactic book's opening / execution / transition entries (already computed)
- first blood, man advantage, plant, and the moment the round became a 1vX
- kills and deaths with ticks, so every sentence can be checked

The narrative is deliberately plain: no adjectives about "good" or "bad" play, and
no claims about what anyone intended. Each turning point carries the evidence that
made it one.
"""
from __future__ import annotations

from collections import defaultdict

HZ = 64
STEP_SECONDS = 2


def _seconds(tick, live):
    return round((tick - live) / HZ, 1)


def _alive_timeline(frames, live):
    """(tick, {side: alive_count}) sampled every few frames."""
    timeline = []
    frames = frames or []
    if len(frames) < 2:
        return timeline
    step_ticks = frames[1][0] - frames[0][0]
    stride = max(1, round((STEP_SECONDS * HZ) / step_ticks)) if step_ticks else 16
    for index, (tick, rows) in enumerate(frames):
        if index % stride:
            continue
        counts = defaultdict(int)
        for row in rows:
            if row[2]:
                counts[row[1]] += 1
        timeline.append((tick, dict(counts)))
    return timeline


def _first_swing(timeline):
    """The first tick where one side stops having the larger count."""
    for i in range(1, len(timeline)):
        prev, now = timeline[i - 1][1], timeline[i][1]
        if prev.get('T') == prev.get('CT'):
            continue
        was_leader = 'T' if prev.get('T', 0) > prev.get('CT', 0) else 'CT'
        is_leader = 'T' if now.get('T', 0) > now.get('CT', 0) else 'CT'
        if was_leader != is_leader:
            return timeline[i][0], was_leader, is_leader
    return None


def _turning_points(match, number, live, kills, timeline, plant, tactics_round, names):
    """Ordered moments that changed the shape of the round."""
    points = []
    names = names or {}
    round_kills = sorted((k for k in kills or () if k.get('round') == number),
                         key=lambda k: k['tick'])

    if round_kills:
        first = round_kills[0]
        actor = names.get(first.get('actor_id'), first.get('actor_id'))
        victim = names.get(first.get('victim_id'), first.get('victim_id'))
        points.append({
            'tick': first['tick'],
            'title': '首杀',
            'evidence': f"{actor} 用 {first.get('weapon')} "
                        f"{'爆头' if first.get('headshot') else ''}击杀 {victim}".replace('  ', ' '),
            'kind': 'first_blood',
        })

    swing = _first_swing(timeline)
    if swing:
        tick, was, now = swing
        points.append({
            'tick': tick,
            'title': '人数优势易手',
            'evidence': f"{was} 方的人数优势丢失，{now} 方开始占优",
            'kind': 'swing',
        })

    if plant:
        points.append({
            'tick': plant['tick'],
            'title': '下包',
            'evidence': f"安放 C4，站位 {(tactics_round or {}).get('plant', {}).get('site') or plant.get('site') or '未记录'}",
            'kind': 'plant',
        })

    if tactics_round:
        for pattern in tactics_round.get('patterns') or ():
            if pattern.get('family') in ('转变', '进攻') and pattern.get('label') in ('回收转点', '集中执行', '夹 A', '夹 B', '单路快 B'):
                points.append({
                    'tick': pattern.get('tick'),
                    'title': pattern['label'],
                    'evidence': pattern.get('evidence') or '',
                    'kind': 'tactic',
                })

    # 残局：必须是从多人减到 1 人；开场就是 1v1 不算
    for index in range(1, len(timeline)):
        tick, counts = timeline[index]
        before = timeline[index - 1][1]
        for side in ('T', 'CT'):
            if (counts.get(side) == 1 and before.get(side, 0) > 1
                    and counts.get('T' if side == 'CT' else 'CT', 0) >= 1):
                points.append({
                    'tick': tick,
                    'title': f'{side} 方进入残局',
                    'evidence': f"{side} 方只剩 1 人",
                    'kind': 'clutch',
                })
                break
        else:
            continue
        break

    points.sort(key=lambda item: item['tick'] or 0)
    # 同一 tick 只留第一条，避免叙事拥挤
    seen, unique = set(), []
    for point in points:
        if point['tick'] in seen:
            continue
        seen.add(point['tick'])
        unique.append(point)
    return unique


def _phases(tactics_round, live, end):
    """Opening / execution / end, from the tactic book when available."""
    if tactics_round and tactics_round.get('phases'):
        return [{'label': phase.get('title') or phase.get('kind'),
                 'tick': phase.get('tick'),
                 'evidence': phase.get('evidence') or ''}
                for phase in tactics_round['phases']]
    return [{'label': '回合开始', 'tick': live, 'evidence': ''},
            {'label': '回合结束', 'tick': end, 'evidence': ''}]


def analyze_round(match, number, frames, tactics_round=None, economy=None, names=None):
    """The round as a coach would summarise it: phases, turning points, story."""
    round_info = next((r for r in match.get('rounds', ()) if r.get('number') == number), {})
    live = round_info.get('live_tick') or 0
    end = round_info.get('end_tick') or (frames[-1][0] if frames else live)
    kills = match.get('kills') or []
    timeline = _alive_timeline(frames, live)
    plant = next((e for e in match.get('c4', ())
                  if e.get('action') == 'bomb_planted' and e.get('round') == number), None)

    phases = _phases(tactics_round, live, end)
    names = names or {p['id']: p['name'] for p in match.get('players', ())}
    points = _turning_points(match, number, live, kills, timeline, plant, tactics_round, names)

    side_economy = (economy or {}).get('T') or {}
    opening = (tactics_round or {}).get('opening_label') or '未判定'
    story_parts = [f"第 {number} 回合，T 方{side_economy.get('label') or '经济未知'}开局，"
                   f"打法为{opening}。"]
    previous = None
    for index, point in enumerate(points[:3]):
        at = _seconds(point['tick'], live)
        if index == 0:
            head = f"第 {at} 秒，"
        elif previous is not None:
            gap = at - previous
            head = f"又过了 {gap:.0f} 秒，" if gap >= 2 else "紧接着，"
        else:
            head = f"第 {at} 秒，"
        story_parts.append(f"{head}{point['title'].lstrip()}——{point['evidence']}。")
        previous = at
    if not points:
        story_parts.append('这一回合没有记录到明显的转折点。')

    lessons = []
    if points:
        latest = points[-1]
        if len(points) > 1:
            latest = points[1]
            lessons.append(f"回看时最值得先看第 {_seconds(latest['tick'], live)} 秒的 {latest['title']}，"
                           '它决定了后面还剩多少可用的人和空间。')
        else:
            lessons.append(f"这一回合只有一个转折点：第 {_seconds(latest['tick'], live)} 秒的 {latest['title']}。")
    if len(points) >= 2:
        gaps = [(points[i]['tick'] - points[i - 1]['tick']) / HZ for i in range(1, len(points))
                if points[i]['tick'] and points[i - 1]['tick']]
        if gaps and min(gaps) <= 3:
            close = gaps.index(min(gaps))
            lessons.append(f"第 {_seconds(points[close]['tick'], live)} 秒到 "
                           f"{_seconds(points[close + 1]['tick'], live)} 秒之间只隔 "
                           f"{min(gaps):.1f} 秒，两件事要一起看。")
    if plant:
        lessons.append('下包之后的站位与回防时间窗，是这回合后半段最值得核对的。')

    return {
        'round': number,
        'live_tick': live,
        'end_tick': end,
        'winner_side': round_info.get('winner_side'),
        'end_reason': round_info.get('end_reason'),
        'phases': phases,
        'turning_points': points,
        'story': ''.join(story_parts),
        'lessons': lessons,
    }
