"""Actionable CS2 coach report: evidence-linked strengths, prioritized leaks, and honest baselines."""
from __future__ import annotations

import gzip
import json
from collections import defaultdict
from pathlib import Path
from functools import lru_cache
from typing import NamedTuple

from ..demo import SCHEMA_VERSION

from ..professional import catalog
from .common import (
    COACH_DEFINITION_VERSION,
    NO_PRO_BASELINE_NOTE,
    evidence_link,
    player_names,
    team_context,
)
from .duels import duels_report
from .economy import economy_report
from .macro import macro_report
from .player_diagnosis import diagnose_players_by_role
from .roles import HONESTY_ROLE_STATEMENT, roles_report
from .utility_coach import utility_coach_report

SEVERITY_ORDER = {'high': 0, 'medium': 1, 'low': 2}


def _format_citations(links: list[dict], limit: int = 4) -> str:
    shown = [item['label'] for item in links[:limit]]
    extra = f' 等共 {len(links)} 处' if len(links) > limit else ''
    return '、'.join(shown) + extra


def _make_bullet(category: str, title: str, summary_body: str, links: list[dict],
                 alternative_explanation: str, *, severity: str = 'medium',
                 actionable_drill: str | None = None,
                 evidence_layer: str = 'demo_record') -> dict | None:
    clean_links = [lnk for lnk in links if isinstance(lnk, dict) and 'round' in lnk and 'tick' in lnk]
    if not clean_links:
        return None
    citations = _format_citations(clean_links)
    detail = f'{summary_body} 证据：{citations}。'
    out = {
        'category': category,
        'title': title,
        'severity': severity,
        'detail': detail,
        'occurrences': len(clean_links),
        'evidence_layer': evidence_layer,
        'evidence_links': clean_links,
        'alternative_explanation': alternative_explanation,
    }
    if actionable_drill:
        out['actionable_drill'] = actionable_drill
    return out


class _BaselineCounts(NamedTuple):
    opening_wins: int
    opening_total: int
    traded: int
    deaths: int
    flashes: int
    blinds: int


@lru_cache(maxsize=128)
def _baseline_counts(path: Path, mtime_ns: int, size: int, trade_window_seconds: float) -> _BaselineCounts:
    """Cache only counters. File signature and trade window determine their validity."""
    with gzip.open(path, 'rt', encoding='utf-8') as stream:
        match = json.load(stream)
    duels = duels_report(match, trade_window_seconds=trade_window_seconds)
    openings = duels['opening_duels']['events']
    traded = duels['trades']['total_traded_deaths']
    players = utility_coach_report(match)['players']
    return _BaselineCounts(
        sum(bool(ev['round_won_by_opener']) for ev in openings), len(openings),
        traded, traded + duels['trades']['total_untraded_deaths'],
        sum(p['flashes_thrown'] for p in players), sum(p['enemies_flashed'] for p in players),
    )


def _load_pro_baseline(cache_dir: Path | None, current_digest: str | None, map_name: str | None,
                       trade_window_seconds: float = 5.0) -> dict:
    missing = {'available': False, 'matches_loaded': 0, 'note': NO_PRO_BASELINE_NOTE}
    if cache_dir is None:
        return missing
    pro_db = cache_dir.parent / 'professional.sqlite3'
    entries = catalog(pro_db, map_name) or catalog(pro_db, None)
    samples = []
    same_map_only = True
    for entry in entries:
        sha = entry.get('sha256')
        if not sha or sha == current_digest:
            continue
        for ver in range(SCHEMA_VERSION, 0, -1):
            candidate = cache_dir / f'v{ver}-{sha}.json.gz'
            try:
                stat = candidate.stat()
                counts = _baseline_counts(candidate, stat.st_mtime_ns, stat.st_size, trade_window_seconds)
            except (OSError, ValueError, EOFError):
                continue
            samples.append(counts)
            same_map_only &= entry.get('map') == map_name
            break

    if not samples:
        return missing
    total = _BaselineCounts(*(sum(column) for column in zip(*samples)))
    return {
        'available': True,
        'matches_loaded': len(samples),
        'same_map_only': same_map_only,
        'trade_window_seconds': trade_window_seconds,
        'metrics': {
            'opening_kill_round_win_pct': round(100.0 * total.opening_wins / total.opening_total, 1) if total.opening_total else None,
            'traded_death_pct': round(100.0 * total.traded / total.deaths, 1) if total.deaths else None,
            'enemies_flashed_per_flash': round(total.blinds / total.flashes, 2) if total.flashes else None,
        },
        'note': f'基于本机已登记的 {len(samples)} 场授权职业录像计算同口径基线。',
    }


def coach_report(match: dict, archive: Path | None = None, *,
                 cache_dir: Path | None = None, match_digest: str | None = None,
                 player: str | None = None, team: str | None = None,
                 trade_window_seconds: float = 5.0,
                 precomputed: dict | None = None) -> dict:
    names = player_names(match)
    rounds_by_num = {r['number']: r for r in match.get('rounds', ())}
    _, lineups, identities = team_context(match)
    use_teams = bool(lineups) and len(identities) == len(match.get('rounds', ()))

    eco = precomputed['economy'] if precomputed and 'economy' in precomputed else economy_report(match, archive)
    duels = (
        precomputed['duels'] if precomputed and 'duels' in precomputed
        else duels_report(match, archive, trade_window_seconds=trade_window_seconds)
    )
    util = precomputed['utility'] if precomputed and 'utility' in precomputed else utility_coach_report(match)
    macro = precomputed['macro'] if precomputed and 'macro' in precomputed else macro_report(match, archive)
    roles = (
        precomputed['roles'] if precomputed and 'roles' in precomputed
        else roles_report(match, archive, include_weaknesses=False, trade_window_seconds=trade_window_seconds)
    )
    pos_weaknesses_map = diagnose_players_by_role(
        match, roles['players'], archive=archive, duels=duels, util=util,
    )

    pro_baseline = _load_pro_baseline(cache_dir, match_digest, match.get('map'), trade_window_seconds)

    # Map round+side -> buy_type
    buy_by_round_side = {}
    side_eco_by_round = {}
    for pair in eco.get('rounds', ()):
        r_num = pair['round']
        for faction in ('T', 'CT'):
            if faction in pair:
                buy_by_round_side[r_num, faction] = pair[faction]['buy_type']
                side_eco_by_round[r_num, faction] = pair[faction]

    # Build team reports
    team_keys = sorted(lineups) if use_teams else ['T', 'CT']
    team_reports = []

    for t_key in team_keys:
        if team is not None and use_teams and t_key != team:
            continue
        members = set(lineups[t_key]) if use_teams else None

        def belongs(r_num: int, faction: str | None, pid: str | None = None) -> bool:
            if use_teams:
                if faction and identities.get(r_num, {}).get(faction) == t_key:
                    return True
                if pid and members and pid in members:
                    return True
                return False
            return faction == t_key

        leaks = []
        strengths = []

        # Leak 1: 长枪局首死未补枪 / 首死未补枪
        untraded_openings_full = [
            f['evidence'] for f in duels['trades']['failures_ledger']
            if f['opening'] and belongs(f['round'], f['victim_side'])
            and buy_by_round_side.get((f['round'], f['victim_side'])) == 'full_buy'
        ]
        untraded_openings_all = [
            f['evidence'] for f in duels['trades']['failures_ledger']
            if f['opening'] and belongs(f['round'], f['victim_side'])
        ]
        if untraded_openings_full:
            b = _make_bullet(
                'trade_discipline',
                '长枪局首死未补枪',
                f'长枪全起局出现 {len(untraded_openings_full)} 次首死后 {trade_window_seconds}s 内未能换掉凶手，直接陷入无补偿 4v5 劣势。',
                untraded_openings_full,
                '也可能是远程狙击抽人或穿烟击杀导致队友没有补枪射界，未必是双人协同脱节。',
                severity='high' if len(untraded_openings_full) >= 2 else 'medium',
                actionable_drill='复看长枪局第一次交火前的双人间距与闪光掩护，讨论能否换到方便补枪的位置。',
            )
            if b:
                leaks.append(b)
        elif untraded_openings_all:
            b = _make_bullet(
                'trade_discipline',
                '首死未获补枪',
                f'全场出现 {len(untraded_openings_all)} 次首死后 {trade_window_seconds}s 内未能补枪换人。',
                untraded_openings_all,
                '经济局或默认架点阶段可能采取分散侦察站位，单人前顶被抓属于预设信息试探成本。',
                severity='medium',
                actionable_drill='复看这次探点是为了拿信息还是准备进点。若计划进点，试着先和队友约好谁负责补枪。',
            )
            if b:
                leaks.append(b)

        # Leak 2: 补枪尝试失败 / 近距未补枪
        failed_attempts = [
            f['evidence'] for f in duels['trades']['failures_ledger']
            if f['failure_type'] in ('trade_attempt_failed', 'nearby_no_trade')
            and belongs(f['round'], f['victim_side'])
        ]
        if failed_attempts:
            b = _make_bullet(
                'refrag_execution',
                '近距队友未能完成补枪或补枪连死',
                f'共 {len(failed_attempts)} 次阵亡发生时附近有队友或窗口内已出枪反击，但未能击杀原凶手。',
                failed_attempts,
                '凶手可能击杀后立刻缩回掩体/封烟，或利用高低差逐个接战；需结合 2D/3D 视线核实是否具备同步拉枪空间。',
                severity='high' if len(failed_attempts) >= 3 else 'medium',
                actionable_drill='从首名队友接敌的画面开始，比较两人拉出掩体的时间差。下一局尝试让第二人更早看到同一枪线。',
            )
            if b:
                leaks.append(b)

        # Leak 3: 满道具阵亡 / 满道具首死
        full_belt_open = [
            e['evidence'] for e in util['unused_utility_deaths']['opening_full_belt_deaths']
            if belongs(e['round'], e['victim_side'], e['victim_id'])
        ]
        full_belt_any = [
            e['evidence'] for e in util['unused_utility_deaths']['events']
            if e['full_utility_belt'] and belongs(e['round'], e['victim_side'], e['victim_id'])
        ]
        if full_belt_any:
            lost_sum = sum(
                e['approx_value_lost'] for e in util['unused_utility_deaths']['events']
                if e['full_utility_belt'] and belongs(e['round'], e['victim_side'], e['victim_id'])
            )
            title = '满道具首死与重道具阵亡损耗' if full_belt_open else '满道具阵亡（携带 ≥3 颗道具未投即死）'
            open_clause = f'（其中 {len(full_belt_open)} 次为满道具首死）' if full_belt_open else ''
            b = _make_bullet(
                'utility_discipline',
                title,
                f'共 {len(full_belt_any)} 次携带 ≥3 颗（或 ≥$800）未投道具阵亡{open_clause}，累计浪费约 ${lost_sum} 道具预算。',
                full_belt_open + [lnk for lnk in full_belt_any if lnk not in full_belt_open],
                'CT 主防者留存烟火等待敌方爆弹，若被敌方秒杀或快攻冲点，客观上会保留道具阵亡，不应一概视为惜用道具。',
                severity='high' if full_belt_open or len(full_belt_any) >= 3 else 'medium',
                actionable_drill='前顶对枪前先把关键默认烟/闪交给后点队友投掷，或携带满道具时退守第二交叉火力位。',
            )
            if b:
                leaks.append(b)

        # Leak 4: 5v4 / 5v3 优势局被翻盘
        team_throws = [
            th for th in macro['man_advantage_funnel']['thrown_advantages']
            if belongs(th['round'], th['side'])
        ]
        if team_throws:
            givebacks = sum(1 for th in team_throws if th['immediate_giveback'])
            gb_clause = f'（含 {givebacks} 次首杀后 8 秒内迅速掉人退回 4v4）' if givebacks else ''
            b = _make_bullet(
                'man_advantage',
                '5v4 / 5v3 人数优势局被翻盘',
                f'取得 5v4 或 5v3 优势后被逆转 {len(team_throws)} 个回合{gb_clause}。',
                [th['evidence'] for th in team_throws],
                '若首杀发生时己方主力已残血、或敌方完成高质量补枪与包点烟火切割，人数占优未必等同于场面占优。',
                severity='high' if len(team_throws) >= 2 else 'medium',
                actionable_drill='拿到人数优势后暂停，找出两名队友可以互相掩护的位置，再比较继续追击与收回防线的风险。',
            )
            if b:
                leaks.append(b)

        # Leak 5: Anti-Eco 失利
        team_anti_eco = [
            ae['evidence'] for ae in eco['matchups']['anti_eco_losses']
            if belongs(ae['round'], ae['side'])
        ]
        if team_anti_eco:
            b = _make_bullet(
                'economy_conversion',
                '长枪局被 Eco 翻盘（Anti-Eco 转换失利）',
                f'己方长枪全起面对敌方纯/半 Eco 局落败 {len(team_anti_eco)} 回合。复查下一回合装备和可用余额。',
                team_anti_eco,
                '手枪/沙鹰近距离爆头具有高随机上限；需核对是否被迫进入狭窄近距地形或未用道具清点。',
                severity='high',
                actionable_drill='对方经济较差时，先标出近点可能藏人的拐角。试着保持距离，让队友用道具协助排查。',
            )
            if b:
                leaks.append(b)

        # Leak 6: 包点回防成功率偏低 / 下包后守包失利
        for site_label in ('A', 'B'):
            ct_retake_fails = [
                row['evidence'] for row in macro['post_plant_and_retakes']['ct_decision_ledger']
                if row['site'] == site_label and row['retake_attempted'] and not row['ct_won_round']
                and belongs(row['round'], 'CT')
            ]
            ct_retake_wins = [
                row['evidence'] for row in macro['post_plant_and_retakes']['ct_decision_ledger']
                if row['site'] == site_label and row['retake_attempted'] and row['ct_won_round']
                and belongs(row['round'], 'CT')
            ]
            total_att = len(ct_retake_fails) + len(ct_retake_wins)
            if ct_retake_fails and (len(ct_retake_wins) / total_att) < 0.5:
                win_pct = round(100.0 * len(ct_retake_wins) / total_att, 1)
                b = _make_bullet(
                    'retake_execution',
                    f'{site_label} 区回防成功率偏低 ({len(ct_retake_wins)}/{total_att} · {win_pct}%)',
                    f'CT 在 {site_label} 区下包后执行回防 {total_att} 次仅获胜 {len(ct_retake_wins)} 次，{len(ct_retake_fails)} 次回防失败送出存活枪械。',
                    ct_retake_fails,
                    '若下包瞬间已是少打多（如 2v4）或缺少拆包钳/烟雾弹，回防失利主要源于前期包点失守而非回防协同本身；应同步评估是否该果断转保枪。',
                    severity='medium',
                    actionable_drill=f'设定 {site_label} 区回防门槛（人数、钳子、剩余烟闪），满足条件时同步双方向夹击，否则及时保枪控经济。',
                    evidence_layer='tactical_inference',
                )
                if b:
                    leaks.append(b)

        # Leak 7: 团队闪光误伤
        team_blinds = [
            inc['evidence'] for inc in util['team_flash_incidents']
            if belongs(inc['round'], inc['side'], inc['thrower_id'])
        ]
        if len(team_blinds) >= 2:
            b = _make_bullet(
                'flash_discipline',
                '有效时长 (>1.0s) 误白队友偏多',
                f'本队共产生 {len(team_blinds)} 次致盲队友超过 1.0 秒的失误闪光。',
                team_blinds,
                '爆弹同步出点时前排队员回头不及或临时改线也会触发队闪记录，需结合回放朝向确认是投掷落点失误还是出点时机未对齐。',
                severity='medium' if len(team_blinds) >= 3 else 'low',
                actionable_drill='固定进攻/反清背闪口令与爆点位置，避免在队友已拉出掩体后再补滞后高抛闪。',
            )
            if b:
                leaks.append(b)

        # Leak 8: CT 长枪局拆包钳不足
        low_kit_rounds = [
            entry['evidence'] for (r_num, fac), entry in sorted(side_eco_by_round.items())
            if fac == 'CT' and belongs(r_num, 'CT')
            and entry['buy_type'] == 'full_buy'
            and entry['defusers'] is not None and entry['defusers'] <= 1
        ]
        if low_kit_rounds:
            b = _make_bullet(
                'defuser_economy',
                'CT 长枪全起局拆包钳配置偏少 (≤1 把)',
                f'有 {len(low_kit_rounds)} 个 CT 全起局全队仅配置 0–1 把拆包钳，压缩了回防强拆容错窗口。',
                low_kit_rounds,
                '在极限凑长枪与道具的临界经济回合（余额 <$400），放弃钳子换取烟雾弹/头甲可能是合理的预算取舍。',
                severity='low',
                actionable_drill='冻结结束前确认谁有拆包钳，若预算允许，再考虑让两区各有一把。',
            )
            if b:
                leaks.append(b)

        # Team Strengths
        open_wins = [
            d['evidence'] for d in duels['opening_duels']['events']
            if belongs(d['round'], d['attacker_side']) and d['round_won_by_opener']
        ]
        open_all = [
            d for d in duels['opening_duels']['events']
            if belongs(d['round'], d['attacker_side'])
        ]
        if open_wins and len(open_wins) / len(open_all) >= 0.6:
            pct = round(100.0 * len(open_wins) / len(open_all), 1)
            b = _make_bullet(
                'opening_conversion',
                f'首杀胜势转化稳健 ({len(open_wins)}/{len(open_all)} · {pct}%)',
                f'本队拿到首杀的 {len(open_all)} 个回合中成功赢下 {len(open_wins)} 局。',
                open_wins,
                '对手在劣势局若频繁选择保枪或经济断档，也会推高首杀转化率，需结合长枪均势局单独审视。',
            )
            if b:
                strengths.append(b)

        team_trades = [
            tr['evidence'] for tr in duels['trades']['trades_ledger']
            if belongs(tr['round'], tr['victim_side'])
        ]
        if team_trades:
            b = _make_bullet(
                'trade_execution',
                f'有效补枪换人 ({len(team_trades)} 次)',
                f'队友阵亡后 {trade_window_seconds}s 内成功完成 {len(team_trades)} 次补枪击杀。',
                team_trades,
                '混战残局或包点狭窄交火自然会提高时间窗内的互换频率，需区分预设双架补枪与混战巧合换人。',
            )
            if b:
                strengths.append(b)

        team_flash_kills = [
            fc['evidence'] for fc in util['flash_conversions']
            if belongs(fc['round'], fc['side'], fc['flasher_id'])
        ]
        if team_flash_kills:
            b = _make_bullet(
                'flash_conversion',
                f'闪光致盲直接转化击杀 ({len(team_flash_kills)} 次)',
                f'在敌方受闪尚未消退窗口内完成 {len(team_flash_kills)} 次枪械击杀。',
                team_flash_kills,
                '受闪事件按引擎时长记录；轻微白边（<0.5s）可能未实质剥夺对方反击视野，建议核对受闪时长与准星偏移。',
            )
            if b:
                strengths.append(b)

        eco_upsets = [
            pair[fac]['evidence']
            for pair in eco.get('rounds', ())
            for fac in ('T', 'CT')
            if fac in pair and belongs(pair['round'], fac)
            and pair[fac]['won']
            and pair[fac]['buy_type'] in ('full_eco', 'semi_eco', 'half_buy', 'force_buy')
            and pair[fac]['opponent_buy_type'] == 'full_buy'
        ]
        if eco_upsets:
            b = _make_bullet(
                'eco_upset',
                f'经济劣势局成功翻盘 ({len(eco_upsets)} 回合)',
                f'在敌方长枪全起而己方非全起条件下成功翻盘 {len(eco_upsets)} 局。',
                eco_upsets,
                '强起/Eco 翻盘含较高局部爆发偶然性，不能因此放松常规控钱纪律。',
            )
            if b:
                strengths.append(b)

        leaks.sort(key=lambda item: (SEVERITY_ORDER.get(item['severity'], 9), -item['occurrences']))
        team_reports.append({
            'id': t_key,
            'label': f'队伍 {t_key}' if use_teams else f'阵营 {t_key}',
            'players': sorted(members) if members else [],
            'player_names': [names.get(pid, pid) for pid in sorted(members)] if members else [],
            'prioritized_leaks': leaks,
            'strengths': strengths,
        })

    # Build per-player reports
    duel_by_pid = {p['id']: p for p in duels['players']}
    util_by_pid = {p['id']: p for p in util['players']}
    role_by_pid = {p['player_id']: p for p in roles['players']}

    player_reports = []
    for pid, d_row in duel_by_pid.items():
        if player is not None and pid != player:
            continue
        p_team = next((tid for tid, m in lineups.items() if pid in m), None)
        if team is not None and use_teams and p_team != team:
            continue

        u_row = util_by_pid.get(pid, {})
        r_row = role_by_pid.get(pid)
        p_leaks = []
        p_strengths = []

        # Player Leak 1: Untraded opening deaths / untraded deaths
        p_untraded_open = [
            f['evidence'] for f in duels['trades']['failures_ledger']
            if f['victim_id'] == pid and f['opening']
        ]
        p_untraded_all = [
            f['evidence'] for f in duels['trades']['failures_ledger']
            if f['victim_id'] == pid and f['failure_type'] != 'last_alive_death'
        ]
        if p_untraded_open:
            b = _make_bullet(
                'opening_survival',
                f'首死未获补枪 ({len(p_untraded_open)} 次)',
                f'{d_row["name"]} 发生 {len(p_untraded_open)} 次首死且 {trade_window_seconds}s 内队友未能补枪。',
                p_untraded_open,
                '若承担第一突破位或信息前顶职责，首死风险天然更高；也可能是身后跟进队友闪光脱节或慢了半拍。',
                severity='high' if len(p_untraded_open) >= 2 else 'medium',
                actionable_drill=f'接第一枪位前确认队友能否在 {trade_window_seconds} 秒内跟进，避免无闪光掩护独自探出交叉点。',
            )
            if b:
                p_leaks.append(b)
        elif len(p_untraded_all) >= 2:
            b = _make_bullet(
                'trade_spacing',
                f'非残局阵亡未获补枪 ({len(p_untraded_all)} 次)',
                f'在仍有队友存活阶段阵亡 {len(p_untraded_all)} 次未能换掉对手。',
                p_untraded_all,
                '单摸边路（Lurk）或包点死守主防位在敌方多人抱团扑点时往往难以获得即时补枪。',
                severity='medium',
                actionable_drill='死守位接第一波人后优先借掩体/脚下烟拖延时间，争取换一或等回防到位。',
            )
            if b:
                p_leaks.append(b)

        # Player Leak 2: Unused utility on death
        p_unused = [
            e for e in util['unused_utility_deaths']['events']
            if e['victim_id'] == pid and e['grenade_count'] >= 2
        ]
        if p_unused:
            val_lost = sum(e['approx_value_lost'] for e in p_unused)
            full_cnt = sum(1 for e in p_unused if e['full_utility_belt'])
            b = _make_bullet(
                'utility_retention_loss',
                f'携多颗道具阵亡 ({len(p_unused)} 次 · 约 ${val_lost})',
                f'共 {len(p_unused)} 次阵亡时身上仍剩 ≥2 颗道具（其中 {full_cnt} 次为 ≥3 颗满道具带），损失约 ${val_lost}。',
                [e['evidence'] for e in p_unused],
                'CT 防守留道具控尾段或半路支援途中遭遇偷袭，均会导致道具留存阵亡，需结合阵亡时刻判断是否有合理投掷时机。',
                severity='high' if any(e['opening_death'] and e['full_utility_belt'] for e in p_unused) else 'medium',
                actionable_drill='进入高危对枪区前先交出过点烟或反清闪，减少持满道具与敌方拼第一枪。',
            )
            if b:
                p_leaks.append(b)

        # Player Leak 3: Failed trade attempts
        p_failed_trades = [
            f['evidence'] for f in duels['trades']['failures_ledger']
            if pid in f.get('attempting_teammates', ())
        ]
        if p_failed_trades:
            b = _make_bullet(
                'refrag_conversion',
                f'补枪交火未能终结凶手 ({len(p_failed_trades)} 次)',
                f'队友阵亡后 {trade_window_seconds} 秒窗口内参与反击 {len(p_failed_trades)} 次但未能补掉对手。',
                p_failed_trades,
                '原凶手可能有队友架枪掩护或已退回掩体只露小身位，强追反而容易送双杀。',
                severity='low',
                actionable_drill='回看补枪拉出时的预瞄高度与急停时机，确认是拉枪慢半拍还是该转道具逼位。',
            )
            if b:
                p_leaks.append(b)

        # Player Leak 4: Team flashes
        p_team_flashes = [
            inc['evidence'] for inc in util['team_flash_incidents']
            if inc['thrower_id'] == pid
        ]
        if p_team_flashes:
            b = _make_bullet(
                'team_flash',
                f'有效闪白队友 (>1.0s) ({len(p_team_flashes)} 次)',
                f'投出的闪光弹有 {len(p_team_flashes)} 次致盲队友超过 1.0 秒。',
                p_team_flashes,
                '队友临时前压抢位或未听清口令提前出掩体也会撞上预定闪光轨迹。',
                severity='low',
                actionable_drill='复查该投掷点位反弹角度，改为身后瞬爆闪或提前 1 秒提醒前排背闪。',
            )
            if b:
                p_leaks.append(b)

        # Player Leak 5: Non-KAST rounds check (ensures players without above leaks still get actionable evidence if they had 0-contribution rounds)
        non_kast_links = [
            evidence_link(
                entry['round'],
                rounds_by_num[entry['round']]['end_tick'],
                note='当回合无击杀/助攻/存活/被补枪记录',
            )
            for entry in d_row['kast_ledger']
            if entry['satisfied'] is False and entry['round'] in rounds_by_num
        ]
        if non_kast_links and not p_leaks:
            b = _make_bullet(
                'kast_consistency',
                f'无 KAST 贡献回合复查 ({len(non_kast_links)} 回合)',
                f'本场有 {len(non_kast_links)} 个回合阵亡且未产生击杀、助攻或被补枪交换。',
                non_kast_links,
                f'纯 Eco 局强行侦察拉枪线或为队友吸引火力却超出 {trade_window_seconds} 秒补枪窗，属于录像统计不到但战术有价值的牺牲。',
                severity='low',
                actionable_drill='逐回合核对阵亡前是否给团队换到明确点位信息或道具消耗。',
            )
            if b:
                p_leaks.append(b)

        # Player Strengths
        p_open_kills = [
            d['evidence'] for d in duels['opening_duels']['events']
            if d['attacker_id'] == pid
        ]
        if p_open_kills:
            b = _make_bullet(
                'opening_picks',
                f'首杀破局 ({len(p_open_kills)} 次 · 胜率转化 {d_row["opening_conversion_pct"]}%)',
                f'全场斩获 {len(p_open_kills)} 次首杀，所在队伍赢下其中 {d_row["opening_kill_round_wins"]} 回合。',
                p_open_kills,
                '首杀机会与个人出生点、队友闪光铺垫及狙击枪分配密切相关，属团队资源共同产出。',
            )
            if b:
                p_strengths.append(b)

        p_trades = [
            tr['evidence'] for tr in duels['trades']['trades_ledger']
            if tr['trader_id'] == pid
        ]
        if p_trades:
            b = _make_bullet(
                'trade_kills',
                f'及时补枪换人 ({len(p_trades)} 次)',
                f'在队友阵亡后 {trade_window_seconds}s 窗口内完成 {len(p_trades)} 次补枪击杀。',
                p_trades,
                f'包点混战中自然交火也可能落入 {trade_window_seconds} 秒补枪窗，可结合阵亡距离确认协同紧凑度。',
            )
            if b:
                p_strengths.append(b)

        p_multikills = [
            mk['evidence'] for mk in duels['multi_kills']
            if mk['player_id'] == pid
        ]
        if p_multikills:
            b = _make_bullet(
                'multi_kills',
                f'单回合多杀爆发 ({len(p_multikills)} 回合)',
                f'打出 {len(p_multikills)} 个多杀回合（2K:{d_row["multi_kills"]["2k"]} / 3K:{d_row["multi_kills"]["3k"]} / 4K+:{d_row["multi_kills"]["4k"] + d_row["multi_kills"]["5k"]}）。',
                p_multikills,
                '需结合对手购买类型区分长枪正面多杀与 Anti-Eco 收割多杀。',
            )
            if b:
                p_strengths.append(b)

        p_clutch_wins = [
            cl['evidence'] for cl in duels['clutches']
            if cl['player_id'] == pid and cl['won']
        ]
        if p_clutch_wins:
            b = _make_bullet(
                'clutches',
                f'1vX 残局获胜 ({len(p_clutch_wins)}/{d_row["clutches_attempted"]})',
                f'在 {d_row["clutches_attempted"]} 次 1vX 残局中成功赢下 {len(p_clutch_wins)} 次。',
                p_clutch_wins,
                '残局胜率同时取决于对手是否残血、C4 落点角度以及敌方是否急于单挑给机会。',
            )
            if b:
                p_strengths.append(b)

        p_flash_conv = [
            fc['evidence'] for fc in util['flash_conversions']
            if fc['flasher_id'] == pid
        ]
        if p_flash_conv:
            b = _make_bullet(
                'flash_impact',
                f'闪光致盲转化击杀 ({len(p_flash_conv)} 次)',
                f'投出闪光致盲对手期间直接促成己方 {len(p_flash_conv)} 次枪械击杀。',
                p_flash_conv,
                '时间重叠包含短时余白，建议回看 2D/3D 确认闪光爆点是否为关键转角瞬爆。',
            )
            if b:
                p_strengths.append(b)

        if not p_strengths:
            kast_links = [
                evidence_link(
                    entry['round'],
                    (
                        entry['tick_proofs'].get('K', {}).get('tick')
                        or entry['tick_proofs'].get('A', {}).get('tick')
                        or entry['tick_proofs'].get('T', {}).get('trade_tick')
                        or entry['tick_proofs'].get('S', {}).get('tick')
                        or rounds_by_num[entry['round']]['end_tick']
                    ),
                    note=f'KAST 贡献 ({",".join(entry["components"])})',
                )
                for entry in d_row['kast_ledger']
                if entry['satisfied'] is True and entry['round'] in rounds_by_num
            ]
            if kast_links:
                b = _make_bullet(
                    'kast_contribution',
                    f'基础回合参与贡献 ({len(kast_links)}/{d_row["rounds"]} 回合)',
                    f'在 {len(kast_links)} 个回合中完成击杀、助攻、存活或被队友补枪的基础团队闭环。',
                    kast_links,
                    '保枪存活也会计入 KAST 的 S 项，需结合当回合经济决策看待存活回合含金量。',
                )
                if b:
                    p_strengths.append(b)

        pos_weaknesses = pos_weaknesses_map.get(pid, [])
        existing_cats = {item['category'] for item in pos_weaknesses}
        merged_leaks = [*pos_weaknesses, *(item for item in p_leaks if item['category'] not in existing_cats)]
        merged_leaks.sort(key=lambda item: (SEVERITY_ORDER.get(item['severity'], 9), -item['occurrences']))
        player_reports.append({
            'player_id': pid,
            'player_name': d_row['name'],
            'team': p_team,
            'honesty_statement': r_row['honesty_statement'] if r_row else HONESTY_ROLE_STATEMENT,
            'role_tendency': r_row['primary_tendency'] if r_row else None,
            'secondary_tendency': r_row['secondary_tendency'] if r_row else None,
            't_role': r_row['t_role'] if r_row else None,
            'ct_role': r_row['ct_role'] if r_row else None,
            'role_feature_breakdown': r_row['feature_breakdown'] if r_row else None,
            'role_alternative_explanation': r_row['alternative_explanation'] if r_row else None,
            'metrics': {
                'rounds': d_row['rounds'],
                'kills': d_row['kills'],
                'deaths': d_row['deaths'],
                'assists': d_row['assists'],
                'adr': d_row['adr'],
                'kast_pct': d_row['kast_pct'],
                'impact_approx': d_row['impact_approx'],
                'rating_approx': d_row['rating_approx'],
                'rating_label': d_row['rating_label'],
                'opening_kills': d_row['opening_kills'],
                'opening_deaths': d_row['opening_deaths'],
                'trade_kills': d_row['trade_kills'],
                'traded_death_pct': d_row['traded_death_pct'],
                'unused_utility_value_lost': u_row.get('unused_utility_value_lost'),
            },
            'weaknesses': pos_weaknesses,
            'position_weaknesses': pos_weaknesses,
            'strengths': p_strengths,
            'prioritized_leaks': merged_leaks,
        })

    return {
        'definition_version': COACH_DEFINITION_VERSION,
        'map': match.get('map'),
        'total_rounds': len(match.get('rounds', ())),
        'pro_baseline': pro_baseline,
        'honesty_notice': (
            '所有结论严格区分【Demo 记录】与【战术推断】；每条问题或亮点均附原始 [回合 R# · tick T] 证据与替代战术解释，'
            '不猜测语音沟通与选手心理，不单凭回合胜负倒推决策对错。'
        ),
        'teams': team_reports,
        'players': player_reports,
    }
