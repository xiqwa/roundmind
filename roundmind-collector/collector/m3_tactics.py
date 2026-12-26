"""M3: Jev AI Pre-Screening, Context-Conditioned Pro Retrieval, Conventional Fallback & Form Curve.

Key design guarantees:
  1. Jev Pre-Screening enforces Anti-Survivorship-Bias: `winner_side` is stripped
     before any Jev judge sees a round, so rounds are NEVER filtered by win/loss outcome.
  2. Multi-Variable Retrieval conditions on side, economy tier, weapon class, utility count,
     and user-selectable difficulty level (solo vs multi-player execution difficulty).
  3. Conventional Tactical Baseline supplies transparent fallback options for sparse states.
  4. Multi-Granularity Form Curve drills from match -> half -> side -> single round.
"""
from __future__ import annotations

import hashlib
import json
import math
from collections import Counter, defaultdict
from statistics import pstdev
from typing import Callable

from .m1_micro import classify_economy_tier, weapon_class
from .replay import TICK_RATE, read_frames

ALLY_AREA_RADIUS = 800.0

# Jev judge contract: accepts sanitized round record (WITHOUT winner_side), returns (keep: bool, reason: str)
JevJudge = Callable[[dict], tuple[bool, str]]

DIFFICULTY_LEVELS = ('solo_easy', 'team_medium', 'pro_hard')


def _default_jev_rule(sanitized_round: dict) -> tuple[bool, str]:
    """Deterministic local fallback when external Jev AI judge is not connected."""
    if sanitized_round['player_count'] != 10:
        return False, 'incomplete_roster'
    if sanitized_round['duration_sec'] < 12.0:
        return False, 'abnormally_short_round'
    if sanitized_round['total_shots'] == 0 and sanitized_round['total_utility'] == 0:
        return False, 'idle_or_no_combat_activity'
    if sanitized_round['economy_tiers'].get('T') == 'eco' and sanitized_round['economy_tiers'].get('CT') == 'eco':
        return False, 'double_eco_noise'
    return True, 'valid_tactical_round'


def jev_screen_rounds(match, *, jev_judge: JevJudge | None = None, source_label: str = 'local_rule_fallback') -> dict:
    """Screen out garbage/redundant rounds into a deterministic, reproducible manifest.

    Structurally strips `winner_side` and `end_reason` before passing each round
    to `jev_judge` to prevent outcome-based survivorship bias.
    """
    judge = jev_judge or _default_jev_rule
    src = 'jev_ai' if jev_judge is not None else source_label

    shots_by_round = Counter(s['round'] for s in match.get('shots', []))
    util_by_round = Counter(u['round'] for u in match.get('utility', []) if u.get('action') == 'throw')
    kills_by_round = Counter(k['round'] for k in match.get('kills', []) if k.get('enemy'))
    econ = match.get('economy', {})

    decisions = []
    for rnd in match.get('rounds', []):
        rnum = rnd['number']
        wallets = econ.get(str(rnum), {})
        tiers = {}
        for side in ('T', 'CT'):
            roster = [pid for pid, s in rnd.get('players', {}).items() if s == side]
            equips = [wallets.get(pid, {}).get('equipment') for pid in roster]
            total = sum(equips) if len(roster) == 5 and all(v is not None for v in equips) else None
            tiers[side] = classify_economy_tier(rnum, total)

        # Explicitly omit winner_side / end_reason to forbid outcome-based filtering!
        sanitized = {
            'round': rnum,
            'player_count': len(rnd.get('players', {})),
            'duration_sec': round(max(0, rnd.get('end_tick', 0) - rnd.get('live_tick', 0)) / TICK_RATE, 2),
            'total_shots': shots_by_round[rnum],
            'total_utility': util_by_round[rnum],
            'total_enemy_kills': kills_by_round[rnum],
            'economy_tiers': tiers,
        }
        keep, reason = judge(sanitized)
        decisions.append({
            'round': rnum,
            'status': 'keep' if keep else 'drop',
            'reason': str(reason),
            'source': src,
            'economy_tiers': tiers,
        })

    canonical = json.dumps(decisions, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    digest = hashlib.sha256(canonical.encode('utf-8')).hexdigest()
    kept = [d['round'] for d in decisions if d['status'] == 'keep']
    dropped = [d['round'] for d in decisions if d['status'] == 'drop']
    return {
        'manifest_sha256': digest,
        'source': src,
        'anti_survivorship_bias': True,
        'kept_rounds': kept,
        'dropped_rounds': dropped,
        'kept_count': len(kept),
        'dropped_count': len(dropped),
        'decisions': decisions,
    }


def _execution_difficulty(team_utility_window: int, active_allies_same_area: int | None) -> tuple[str, str]:
    """Rate how hard a pro pattern is to replicate in ordinary matchmaking (solo vs multi).

    `active_allies_same_area` is a measured count from replay frames.  None means
    the frames were not available; then only the utility count can be used and
    the caller records that weaker basis.
    """
    if team_utility_window >= 3 and active_allies_same_area is not None and active_allies_same_area >= 2:
        return 'pro_hard', 'multi_player_coordinated'
    if team_utility_window >= 1 or (active_allies_same_area is not None and active_allies_same_area >= 1):
        return 'team_medium', 'duo_or_small_group'
    return 'solo_easy', 'solo_executable'


def _count_active_allies(states, side: str, position, exclude_id=None) -> int | None:
    """Count living same-side teammates within ALLY_AREA_RADIUS of the contact."""
    if states is None or not position:
        return None
    count = 0
    for st in states:
        if st[0] == exclude_id or st[1] != side or not st[2] or None in st[3:6]:
            continue
        if math.dist(position, st[3:6]) <= ALLY_AREA_RADIUS:
            count += 1
    return count


def extract_playbook_entries(match, *, kept_rounds: set[int] | None = None, archive=None) -> list[dict]:
    """Extract context-tagged tactical moments from a match (for pro playbook indexing).

    With `archive`, active same-side allies are measured from replay frames at the
    opening contact instead of being back-filled from a utility count.
    """
    econ = match.get('economy', {})
    util_by_round = defaultdict(list)
    for ev in match.get('utility', []):
        if ev.get('action') == 'throw':
            util_by_round[ev['round']].append(ev)
    kills_by_round = defaultdict(list)
    for k in sorted(match.get('kills', []), key=lambda x: (x['tick'], x['id'])):
        if k.get('enemy'):
            kills_by_round[k['round']].append(k)
    c4_by_round = defaultdict(list)
    for ev in match.get('c4', []):
        if ev.get('action') == 'bomb_planted':
            c4_by_round[ev['round']].append(ev)

    wanted_ticks = {}
    for rnum, ks in kills_by_round.items():
        if (kept_rounds is None or rnum in kept_rounds) and ks:
            wanted_ticks[rnum] = {ks[0]['tick']}
    frames = read_frames(archive, wanted_ticks) if archive is not None and wanted_ticks else {}

    entries = []
    for rnd in match.get('rounds', []):
        rnum = rnd['number']
        if kept_rounds is not None and rnum not in kept_rounds:
            continue
        wallets = econ.get(str(rnum), {})
        ks = kills_by_round[rnum]
        if not ks:
            continue
        first_kill = ks[0]
        r_util = util_by_round[rnum]
        planted_ticks = [c['tick'] for c in c4_by_round[rnum]]

        for side in ('T', 'CT'):
            roster = [pid for pid, s in rnd.get('players', {}).items() if s == side]
            equips = [wallets.get(pid, {}).get('equipment') for pid in roster]
            total = sum(equips) if len(roster) == 5 and all(v is not None for v in equips) else None
            econ_tier = classify_economy_tier(rnum, total)
            # Count utility thrown in +/-5s around opening contact
            t0 = first_kill['tick']
            near_util = sum(1 for u in r_util if u.get('side') == side and abs(u['tick'] - t0) <= 5 * TICK_RATE)
            state = frames.get(rnum, {}).get(t0)
            exclude = first_kill.get('actor_id') if first_kill.get('side') == side else first_kill.get('victim_id')
            active = _count_active_allies(state, side, first_kill.get('position'), exclude_id=exclude)
            diff_level, mode = _execution_difficulty(near_util, active)
            w_cls = weapon_class(first_kill.get('weapon') if first_kill.get('side') == side else None)
            entries.append({
                'map': match.get('map'),
                'round': rnum,
                'tick': t0,
                'sec': round((t0 - rnd['live_tick']) / TICK_RATE, 1),
                'side': side,
                'economy_tier': econ_tier,
                'weapon_class': w_cls,
                'utility_in_window': near_util,
                'active_allies_same_area': active,
                'difficulty_basis': 'utility_window+positions' if active is not None else 'utility_window_only',
                'bomb_planted': any(pt <= t0 for pt in planted_ticks),
                'difficulty': diff_level,
                'coordination_mode': mode,
                'trigger': 'opening_contact',
            })
    return entries


def retrieve_pro_playbook(
    query: dict,
    playbook: list[dict],
    *,
    difficulty_filter: str = 'all',
    top_k: int = 5,
) -> list[dict]:
    """Context-conditioned multi-variable retrieval with user-adjustable difficulty filter."""
    results = []
    for item in playbook:
        if query.get('map') and item.get('map') != query['map']:
            continue
        if query.get('side') and item.get('side') != query['side']:
            continue
        if difficulty_filter != 'all' and item.get('difficulty') != difficulty_filter:
            continue
        score = 0.0
        reasons = []
        if query.get('economy_tier') and item.get('economy_tier') == query['economy_tier']:
            score += 3.0
            reasons.append(f"同经济局型({item['economy_tier']})")
        if query.get('weapon_class') and item.get('weapon_class') == query['weapon_class']:
            score += 2.0
            reasons.append(f"同枪械类别({item['weapon_class']})")
        u_diff = abs((query.get('utility_in_window') or 0) - (item.get('utility_in_window') or 0))
        if u_diff <= 1:
            score += 1.5
            reasons.append('道具投入密度相近')
        sec_diff = abs((query.get('sec') or 0.0) - (item.get('sec') or 0.0))
        if sec_diff <= 15.0:
            score += 1.5
            reasons.append('回合时点相近')
        if query.get('bomb_planted') == item.get('bomb_planted'):
            score += 1.0
        results.append({**item, 'match_score': round(score, 2), 'match_reasons': reasons})
    results.sort(key=lambda r: (-r['match_score'], r['round'], r['tick']))
    return results[:top_k]


def conventional_tactical_baseline(
    *,
    side: str,
    own_alive: int,
    enemy_alive: int,
    bomb_planted: bool,
    economy_tier: str = 'full_buy',
    utility_available: int = 1,
) -> dict:
    """Transparent conventional tactical decision baseline for sparse/unmatched situations."""
    options = []
    diff = own_alive - enemy_alive

    if side == 'CT' and bomb_planted and diff <= -1:
        is_severe = diff <= -2
        options = [
            {'action': 'save_equipment', 'priority': 'high' if is_severe else 'medium',
             'rationale': f'{own_alive}v{enemy_alive} 且已下包，强行回防风险极高，保枪留经济通常期望更稳。',
             'flip_condition': '若对手全员残血或手里有烟/闪且队友能同步两路夹击，可切回防。'},
            {'action': 'coordinated_retake', 'priority': 'medium' if not is_severe else 'low',
             'rationale': '仅在拥有充足道具（烟/闪）且队友能同步两路夹击时执行回防。',
             'flip_condition': '缺少道具或站位脱节时强行回防代价过高。'},
            {'action': 'exit_damage_or_info_hunt', 'priority': 'medium',
             'rationale': '在撤离路线尝试打掉对方关键长枪，不深入包点强拼。',
             'flip_condition': '自身经济见底或拿大狙时优先保命。'},
        ]
    elif side == 'CT' and not bomb_planted and diff < 0:
        options = [
            {'action': 'info_push_one_lane', 'priority': 'high',
             'rationale': f'{own_alive}v{enemy_alive} 少打多死守容易被逐个击破，常规选择主动反清一条线压缩对手空间。',
             'flip_condition': '若手里道具充足且时间仅剩 20 秒内，改为延迟拖时间。'},
            {'action': 'gamble_stack_site', 'priority': 'medium',
             'rationale': '赌防大概率进攻点位，用局部多打少换取翻盘机会。',
             'flip_condition': '若前序信息已明确指向另一侧，立刻转回防或保枪。'},
        ]
    elif side == 'T' and bomb_planted:
        options = [
            {'action': 'play_postplant_crossfire', 'priority': 'high',
             'rationale': '下包后以交叉火力与拖时间为主，避免无意义单摸对枪。',
             'flip_condition': '仅剩 1vX 且无道具时需主动抓对手回防 timing。'},
            {'action': 'utility_delay_defuse', 'priority': 'medium' if utility_available > 0 else 'low',
             'rationale': '利用剩余火/雷/烟拖延拆包时间。',
             'flip_condition': '无可用道具时退回掩体听拆包声。'},
        ]
    else:
        options = [
            {'action': 'maintain_default_info', 'priority': 'high',
             'rationale': f'{own_alive}v{enemy_alive} 常规节奏下优先维持控图与信息更新，再决定提速或转点。',
             'flip_condition': '出现人数变动或关键道具消耗后重新评估。'},
            {'action': 'grouped_trade_hit', 'priority': 'medium',
             'rationale': '保持队友在补枪半径内协同进攻/反清。',
             'flip_condition': f'当前经济局型为 {economy_tier}，需结合武器射程选择交火距离。'},
        ]

    return {
        'mode': 'conventional_fallback',
        'state': {'side': side, 'own_alive': own_alive, 'enemy_alive': enemy_alive,
                  'bomb_planted': bomb_planted, 'economy_tier': economy_tier,
                  'utility_available': utility_available},
        'options': options,
    }


def personal_form_curve(match, player_id: str) -> dict:
    """Multi-granularity performance & volatility breakdown: match -> half -> side -> round."""
    kills_by_round = Counter()
    deaths_by_round = Counter()
    dmg_by_round = Counter()
    for k in match.get('kills', []):
        if k.get('enemy'):
            if k.get('actor_id') == player_id:
                kills_by_round[k['round']] += 1
            if k.get('victim_id') == player_id:
                deaths_by_round[k['round']] += 1
    for d in match.get('damage', []):
        if d.get('enemy') and d.get('actor_id') == player_id:
            dmg_by_round[d['round']] += d.get('hp', 0)

    round_rows = []
    by_half = defaultdict(list)
    by_side = defaultdict(list)

    for rnd in sorted(match.get('rounds', []), key=lambda r: r['number']):
        rnum = rnd['number']
        pside = rnd.get('players', {}).get(player_id)
        if not pside:
            continue
        k = kills_by_round[rnum]
        d = deaths_by_round[rnum]
        dmg = dmg_by_round[rnum]
        # Simple transparent per-round impact index
        impact = round(k * 1.0 + (dmg / 100.0) * 0.6 - d * 0.45, 2)
        half = 'H1' if rnum <= 12 else ('H2' if rnum <= 24 else 'OT')
        row = {'round': rnum, 'half': half, 'side': pside, 'kills': k, 'deaths': d, 'damage': dmg, 'impact': impact}
        round_rows.append(row)
        by_half[half].append(impact)
        by_side[pside].append(impact)

    impacts = [r['impact'] for r in round_rows]
    # Detect longest positive/negative streaks
    best_streak = cur_pos = worst_slump = cur_neg = 0
    for val in impacts:
        if val >= 0.6:
            cur_pos += 1
            cur_neg = 0
            best_streak = max(best_streak, cur_pos)
        elif val <= -0.2:
            cur_neg += 1
            cur_pos = 0
            worst_slump = max(worst_slump, cur_neg)
        else:
            cur_pos = cur_neg = 0

    def agg(vals: list[float]) -> dict:
        if not vals:
            return {'rounds': 0, 'mean_impact': None, 'volatility': None}
        return {
            'rounds': len(vals),
            'mean_impact': round(sum(vals) / len(vals), 3),
            'volatility': round(pstdev(vals), 3) if len(vals) >= 2 else 0.0,
        }

    return {
        'player_id': player_id,
        'match': agg(impacts),
        'by_half': {h: agg(v) for h, v in by_half.items()},
        'by_side': {s: agg(v) for s, v in by_side.items()},
        'hot_streak_max': best_streak,
        'slump_streak_max': worst_slump,
        'rounds': round_rows,
    }


def m3_report(
    match,
    *,
    archive=None,
    player: str | None = None,
    difficulty: str = 'all',
    jev_judge: JevJudge | None = None,
    pro_playbook: list[dict] | None = None,
    query: dict | None = None,
    baseline_state: dict | None = None,
) -> dict:
    """Build complete M3 report: screen manifest, pro retrieval, fallback & form curve.

    A pro playbook must be supplied from an external pro corpus.  When it is
    missing this report returns no retrieval matches instead of indexing the
    current match against itself (the old top-1 was the query itself at 9.0).
    """
    manifest = jev_screen_rounds(match, jev_judge=jev_judge)
    kept_set = set(manifest['kept_rounds'])
    local_entries = extract_playbook_entries(match, kept_rounds=kept_set, archive=archive)

    if pro_playbook is not None:
        sample_query = query if query is not None else (local_entries[0] if local_entries else None)
        if sample_query is not None:
            retrieved = retrieve_pro_playbook(sample_query, pro_playbook, difficulty_filter=difficulty, top_k=5)
            retrieval = {'status': 'ok', 'query': sample_query, 'difficulty_filter': difficulty,
                         'matches': retrieved}
        else:
            retrieval = {'status': 'no_query', 'query': None, 'difficulty_filter': difficulty, 'matches': []}
    else:
        retrieval = {'status': 'no_pro_playbook', 'query': query, 'difficulty_filter': difficulty,
                     'matches': [],
                     'reason': '未提供职业库；不会把本场条目当作职业库召回。'}

    if baseline_state is not None:
        fallback = conventional_tactical_baseline(**baseline_state)
    else:
        # Without an actual state this is not a baseline for the current round.
        fallback = {'status': 'needs_state', 'options': [],
                    'reason': 'conventional_tactical_baseline 需要真实的存活数/下包/经济状态'}

    target_player = player or (match['players'][0]['id'] if match.get('players') else None)
    form = personal_form_curve(match, target_player) if target_player else None

    return {
        'module': 'M3',
        'map': match.get('map'),
        'jev_manifest': manifest,
        'playbook_count': len(pro_playbook) if pro_playbook is not None else 0,
        'local_entries_count': len(local_entries),
        'sample_retrieval': retrieval,
        'conventional_fallback': fallback,
        'personal_form': form,
    }
