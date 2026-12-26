"""基于同口径 analysis.json 的个人诊断与参考样本对比。"""
import math
import json
from collections import Counter
from pathlib import Path

WEIGHT_POLICY = json.loads(Path(__file__).with_name('pro_weights.json').read_text(encoding='utf-8'))
RANKS = {name.casefold(): i for i, name in enumerate(WEIGHT_POLICY['players'], 1)}


def player_weight(name):
    rank = RANKS.get(name.casefold())
    return 2.0 if rank and rank <= 3 else 1.5 if rank and rank <= 10 else 1.2 if rank else 1.0


def weighted_median(samples):
    """samples: (value, weight)，正权重且有限数值。"""
    samples = sorted(samples)
    half = sum(w for _, w in samples) / 2
    cumulative = 0
    for index, (value, weight) in enumerate(samples):
        cumulative += weight
        if math.isclose(cumulative, half) and index + 1 < len(samples):
            return (value + samples[index + 1][0]) / 2
        if cumulative >= half:
            return value
    raise ValueError('没有有效参考样本')

# category, group, field, label, unit, scale, preferred direction, practice
METRICS = [
    ('站位', 'positioning', 'isolated_pct', '脱节时间占比', '%', 100, -1,
     '双人跑图：移动前确认最近队友的位置与可补枪路线；每次单走先说明目的。'),
    ('站位', 'positioning', 'avg_nearest_teammate', '最近队友距离中位数', '单位', 1, 0,
     '复看热力图与接敌时站位，区分默认控图、突破与残局；距离需要结合角色判断。'),
    ('选位', 'positioning', 'death_isolation_pct', '孤立阵亡占比', '%', 100, -1,
     '逐次复看死亡前五秒：有没有退路、队友能否看到同一敌人；练习接触后退回交叉火力。'),
    ('选位', 'stats', 'trade_rate', '阵亡被补枪比例', '%', 100, 1,
     '和固定队友练第二身位：第一人接触时第二人同步出枪，复查阵亡后能否补枪。'),
    ('对枪', 'aim', 'crosshair_error_deg', '击杀前预瞄偏差中位数', '°', 1, -1,
     '在本场常走路线做十分钟清点练习：准星保持头线，每次只暴露一个角度。此指标只覆盖击杀样本。'),
    ('对枪', 'aim', 'ttk_s', '首次伤害到击杀时间', '秒', 1, -1,
     '练急停后两到三发短点射；录像中区分穿墙、拉扯和正面对枪，避免把所有延迟归为反应慢。'),
    ('对枪', 'stats', 'opening_win_rate', '首杀对决成功率', '%', 100, 1,
     '复查首死回合的道具和队友距离；优先用闪光创造首个接触，拿到优势后练习撤退。'),
    ('道具', 'utility', 'flash_eff', '每颗闪命中敌人数', '人/颗', 1, 1,
     '双人练习三颗常用进攻闪，记录爆开时刻和队友出身位时刻，每次投掷前先报闪。'),
    ('道具', 'utility', 'team_flash_rate', '每颗闪命中队友次数', '次/颗', 1, -1,
     '固定投掷口令与背闪方向；回看队友是否先于闪光爆开出身位。'),
    ('道具', 'utility', 'util_dmg_per_round', '每回合道具伤害', 'HP', 1, 1,
     '每张图先练两颗默认消耗雷和一颗清点火，结合敌方常见站位记录命中反馈。'),
]


def _value(player, group, key):
    value = player.get(group, {}).get(key)
    if not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    if group == 'aim' and not player.get('aim', {}).get('shots'):
        return None
    if key in ('flash_eff', 'team_flash_rate') and not player.get('utility', {}).get('flashes'):
        return None
    if key in ('trade_rate', 'death_isolation_pct') and not player.get('stats', {}).get('deaths'):
        return None
    if key == 'opening_win_rate' and not sum(player.get('stats', {}).get(k, 0) for k in ('opening_kills', 'opening_deaths')):
        return None
    return value


def diagnose(data, references=()):
    """references: [(source_path, analysis_dict)]，职业身份由导入者确认。"""
    output = []
    for player in data['players']:
        candidates = []
        sources = []
        for source, reference in references:
            if reference['meta'].get('map') != data['meta'].get('map'):
                continue
            # 同一场比赛不能充当自己的职业基准。
            if reference == data:
                continue
            matching = [p for p in reference['players'] if p.get('role') == player.get('role')]
            if matching:
                sources.append(str(source))
                candidates.extend(matching)
        rows = []
        for category, group, key, label, unit, scale, direction, drill in METRICS:
            value = _value(player, group, key)
            valid = [p for p in candidates if _value(p, group, key) is not None]
            identity = lambda p: str(p.get('steamid') or p['name'].casefold())
            counts = Counter(identity(p) for p in valid)
            samples = [(_value(p, group, key), player_weight(p['name']) / counts[identity(p)]) for p in valid]
            baseline = weighted_median(samples) if samples else None
            delta = value - baseline if value is not None and baseline is not None else None
            status = '缺少职业样本' if baseline is None else '缺少玩家数据' if value is None else '接近参考'
            if delta is not None and abs(delta) > 1e-9:
                status = '需要结合录像判断' if not direction else '优先复查' if delta * direction < 0 else '本场数值较有利'
            rows.append(dict(category=category, key=f'{group}.{key}', label=label, unit=unit,
                             value=None if value is None else round(value * scale, 2),
                             reference=None if baseline is None else round(baseline * scale, 2),
                             delta=None if delta is None else round(delta * scale, 2),
                             samples=len(samples), distinct_players=len(counts), status=status, drill=drill,
                             contributors=[{'name': p['name'], 'steamid': str(p.get('steamid', '')),
                                            'annual_rank': RANKS.get(p['name'].casefold()),
                                            'weight': round(player_weight(p['name']) / counts[identity(p)], 4)} for p in valid]))
        evidence = []
        for r in data['rounds']:
            opening = r.get('opening')
            if opening and (str(opening.get('attacker_steamid')) == str(player['steamid']) or
                            (opening.get('victim') == player['name'] and opening.get('victim_team') == player['team'])):
                evidence.append({'round': r['round'], 'seconds': opening.get('seconds'),
                                 'text': f"首个接触：{opening['attacker']} → {opening['victim']}，区域 {opening.get('zone', '未知')}"})
        priorities = [r for r in rows if r['status'] == '优先复查']
        output.append({'steamid': str(player['steamid']), 'name': player['name'], 'team': player['team'],
                       'role': player.get('role'), 'rounds': player['stats'].get('rounds'),
                       'reference_sources': sorted(set(sources)), 'metrics': rows,
                       'priorities': priorities[:3], 'evidence': evidence,
                       'zones': player.get('positioning', {}).get('zone_distribution', {}),
                       'sample_note': '同地图、同规则推测角色的加权中位数；2025年度前3名权重2.0，4–10名1.5，11–20名1.2，其他1.0。同一选手多场样本分摊总权重。未按攻防侧、装备、对手强度匹配，不能视为能力评分。职业身份与Top20资格由样本导入者确认。'})
    return {'schema': 'cslens.coach.v2', 'weight_policy': WEIGHT_POLICY, 'players': output}
