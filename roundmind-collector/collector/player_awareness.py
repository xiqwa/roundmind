"""Per-player awareness report built from the validated risk signals.

The moment explainer answers "what is true right now". A coach building a training
plan needs the same facts aggregated per player: how often this player ends up in a
risk situation, how often he dies there compared with his own baseline, and which
side of the risk he is usually on.

Only signals that passed the predictive check are reported as risk. Everything is a
count of recorded moments, so the player can go back and watch them.
"""
from __future__ import annotations

from collections import defaultdict

STEP = 128          # 2s
WINDOW = 320        # 5s look-ahead
ISOLATED = 1200.0
THREAT = 900.0
CLOSE_TEAMMATE = 400.0


def _dist(a, b):
    return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2) ** 0.5


def _sample(match, frames_by_round):
    """Yield one record per (round, tick, player) at the shared sampling cadence."""
    deaths = defaultdict(list)
    for kill in match.get('kills', ()):
        if kill.get('victim_id'):
            deaths[(kill['round'], kill['victim_id'])].append(kill['tick'])

    for number, frames in (frames_by_round or {}).items():
        frames = frames or []
        if len(frames) < 2:
            continue
        step_ticks = frames[1][0] - frames[0][0] or 8
        stride = max(1, round(STEP / step_ticks))
        for index, (tick, rows) in enumerate(frames):
            if index % stride:
                continue
            alive = [r for r in rows if r[2]]
            if len(alive) < 4:
                continue
            sides = defaultdict(list)
            for row in alive:
                sides[row[1]].append(row)
            for row in alive:
                pid, side = row[0], row[1]
                pos = (row[3], row[4], row[5])
                if None in pos:
                    continue
                mates = [m for m in sides[side] if m[0] != pid]
                enemies = sides['CT' if side == 'T' else 'T']
                near_mate = min((_dist(pos, (m[3], m[4], m[5])) for m in mates
                                 if None not in (m[3], m[4], m[5])), default=None)
                near_enemy = min((_dist(pos, (x[3], x[4], x[5])) for x in enemies
                                  if None not in (x[3], x[4], x[5])), default=None)
                yield {
                    'round': number, 'tick': tick, 'pid': pid, 'side': side,
                    'hp': row[8], 'near_mate': near_mate, 'near_enemy': near_enemy,
                    'mates': len(sides[side]) - 1, 'enemies': len(enemies),
                    'died': any(tick < t <= tick + WINDOW for t in deaths[(number, pid)]),
                }


def player_report(match, frames_by_round, player_id):
    """Risk profile for one player, plus the match average for comparison."""
    names = {p['id']: p['name'] for p in match.get('players', ())}
    overall = {'moments': 0, 'deaths': 0}
    mine = {'moments': 0, 'deaths': 0}
    kinds = ('孤立且敌人近', '人数劣势且敌人近', '队友贴身', '残血')
    bucket = {kind: {'moments': 0, 'deaths': 0} for kind in kinds}
    mate_distances = []

    for row in _sample(match, frames_by_round):
        overall['moments'] += 1
        overall['deaths'] += int(row['died'])
        if row['pid'] != player_id:
            continue
        mine['moments'] += 1
        mine['deaths'] += int(row['died'])
        if row['near_mate'] is not None:
            mate_distances.append(row['near_mate'])

        checks = {
            '孤立且敌人近': row['near_mate'] is not None and row['near_mate'] > ISOLATED
                            and row['near_enemy'] is not None and row['near_enemy'] <= THREAT,
            '人数劣势且敌人近': row['mates'] < row['enemies']
                              and row['near_enemy'] is not None and row['near_enemy'] <= THREAT,
            '队友贴身': row['near_mate'] is not None and row['near_mate'] <= CLOSE_TEAMMATE,
            '残血': row['hp'] is not None and row['hp'] < 40,
        }
        for kind, hit in checks.items():
            if hit:
                bucket[kind]['moments'] += 1
                bucket[kind]['deaths'] += int(row['died'])

    def rate(count, total):
        return round(count / total * 100, 1) if total else None

    team_rate = rate(overall['deaths'], overall['moments'])
    own_rate = rate(mine['deaths'], mine['moments'])
    situations = []
    for kind in kinds:
        data = bucket[kind]
        situations.append({
            'kind': kind,
            'moments': data['moments'],
            'share_pct': rate(data['moments'], mine['moments']),
            'deaths': data['deaths'],
            'death_rate_pct': rate(data['deaths'], data['moments']),
        })
    situations.sort(key=lambda item: -item['moments'])

    # 最值得练的一项：只从真正的风险处境里选，按"超出个人基线的多余阵亡"排序。
    # 队友贴身、残血不是同类问题，不参与这个选择。
    RISK_KINDS = ('孤立且敌人近', '人数劣势且敌人近')
    risky = []
    if own_rate is not None:
        for item in situations:
            if item['kind'] not in RISK_KINDS or item['moments'] < 10:
                continue
            if item['death_rate_pct'] is None:
                continue
            excess = item['deaths'] - item['moments'] * own_rate / 100
            risky.append((excess, item))
    focus = max(risky, key=lambda pair: pair[0], default=(None, None))[1]

    return {
        'player': {'id': player_id, 'name': names.get(player_id, player_id)},
        'moments': mine['moments'],
        'death_rate_pct': own_rate,
        'team_death_rate_pct': team_rate,
        'mate_distance_avg': round(sum(mate_distances) / len(mate_distances)) if mate_distances else None,
        'situations': situations,
        'focus': focus,
        'verdict': _verdict(focus, own_rate, team_rate),
    }


def _verdict(focus, own_rate, team_rate):
    if focus is None:
        return '这几类风险局面没有明显集中，样本也不足以下结论。'
    gap = ''
    if own_rate is not None and team_rate is not None and own_rate > team_rate:
        gap = f'，整体阵亡率 {own_rate}% 也高于队伍 {team_rate}%'
    return (f'最值得练的是「{focus["kind"]}」：本场出现 {focus["moments"]} 次，'
            f'其中 {focus["deaths"]} 次在五秒内阵亡（{focus["death_rate_pct"]}%）{gap}。'
            '这类局面出现得多、又比自己的平均水平更容易死，是能直接拿去做训练的一组时刻。')
