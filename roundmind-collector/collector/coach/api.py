"""FastAPI router for coach-grade match analytics."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from .cards import coach_cards
from .common import COACH_DEFINITION_VERSION
from .duels import duels_report
from .economy import economy_report
from .macro import macro_report
from .report import coach_report
from .roles import roles_report
from .utility_coach import utility_coach_report

router = APIRouter()


def _load_context(digest: str):
    from .. import analysis_web

    match = analysis_web.load_match(digest)
    cache_dir = analysis_web.CACHE
    archive = analysis_web.replay_path(cache_dir, digest)
    return match, archive, cache_dir


@router.get('/api/analysis/{digest}/coach/cards')
def get_coach_cards(
    digest: str,
    player: str | None = None,
    team: str | None = Query(None, pattern='^(A|B)$'),
    side: str | None = Query(None, pattern='^(T|CT)$'),
    trade_window: float = Query(5.0, ge=0.5, le=15.0),
):
    from .. import analysis_web

    return coach_cards(analysis_web.load_match(digest), digest, player=player, team=team,
                       side=side, trade_window=trade_window)


@router.get('/api/analysis/{digest}/coach')
def get_coach_overview(
    digest: str,
    player: str | None = None,
    team: str | None = Query(None, pattern='^(A|B)$'),
    side: str | None = Query(None, pattern='^(T|CT)$'),
    trade_window: float = Query(5.0, ge=0.5, le=15.0),
):
    match, archive, cache_dir = _load_context(digest)
    eco = economy_report(match, archive, team=team, side=side)
    duels = duels_report(match, archive, player=player, team=team, side=side, trade_window_seconds=trade_window)
    util = utility_coach_report(match, player=player, team=team, side=side)
    macro = macro_report(match, archive, team=team, side=side)
    roles = roles_report(match, archive, player=player, team=team, trade_window_seconds=trade_window,
                         include_weaknesses=False)

    # Reuse the same scope. Team-wide comparisons still need both sides' duel and utility data.
    pre = {'roles': roles}
    if team is None and side is None:
        pre.update(economy=eco, macro=macro)
        if player is None:
            pre.update(duels=duels, utility=util)
    rep = coach_report(
        match, archive, cache_dir=cache_dir, match_digest=digest,
        player=player, team=team, trade_window_seconds=trade_window, precomputed=pre,
    )
    weaknesses = {p['player_id']: p['position_weaknesses'] for p in rep['players']}
    for profile in roles['players']:
        profile['position_weaknesses'] = weaknesses.get(profile['player_id'], [])
    return {
        **coach_cards(match, digest, player=player, team=team, side=side, trade_window=trade_window,
                      duels=duels, utility=util),
        'scope_note': '阵营筛选适用于阵亡卡、经济、对枪、道具和宏观统计。位置与教练报告保留全场换边信息。',
        'economy': eco,
        'duels': duels,
        'utility': util,
        'macro': macro,
        'roles': roles,
        'report': rep,
    }


@router.get('/api/analysis/{digest}/coach/economy')
def get_coach_economy(
    digest: str,
    team: str | None = Query(None, pattern='^(A|B)$'),
    side: str | None = Query(None, pattern='^(T|CT)$'),
):
    match, archive, _ = _load_context(digest)
    return economy_report(match, archive, team=team, side=side)


@router.get('/api/analysis/{digest}/coach/duels')
def get_coach_duels(
    digest: str,
    player: str | None = None,
    team: str | None = Query(None, pattern='^(A|B)$'),
    side: str | None = Query(None, pattern='^(T|CT)$'),
    round_number: int | None = Query(None, ge=1),
    trade_window: float = Query(5.0, ge=0.5, le=15.0),
):
    match, archive, _ = _load_context(digest)
    return duels_report(
        match, archive, player=player, team=team, side=side,
        round_number=round_number, trade_window_seconds=trade_window,
    )


@router.get('/api/analysis/{digest}/coach/utility')
def get_coach_utility(
    digest: str,
    player: str | None = None,
    team: str | None = Query(None, pattern='^(A|B)$'),
    side: str | None = Query(None, pattern='^(T|CT)$'),
    round_number: int | None = Query(None, ge=1),
    effective_blind_min: float = Query(1.0, ge=0.0, le=5.0),
):
    match, _, _ = _load_context(digest)
    return utility_coach_report(
        match, player=player, team=team, side=side,
        round_number=round_number, effective_blind_min=effective_blind_min,
    )


@router.get('/api/analysis/{digest}/coach/macro')
def get_coach_macro(
    digest: str,
    team: str | None = Query(None, pattern='^(A|B)$'),
    side: str | None = Query(None, pattern='^(T|CT)$'),
):
    match, archive, _ = _load_context(digest)
    return macro_report(match, archive, team=team, side=side)


@router.get('/api/analysis/{digest}/coach/roles')
def get_coach_roles(
    digest: str,
    player: str | None = None,
    team: str | None = Query(None, pattern='^(A|B)$'),
    trade_window: float = Query(5.0, ge=0.5, le=15.0),
):
    match, archive, _ = _load_context(digest)
    return roles_report(match, archive, player=player, team=team, trade_window_seconds=trade_window)


@router.get('/api/analysis/{digest}/coach/report')
def get_coach_actionable_report(
    digest: str,
    player: str | None = None,
    team: str | None = Query(None, pattern='^(A|B)$'),
    trade_window: float = Query(5.0, ge=0.5, le=15.0),
):
    match, archive, cache_dir = _load_context(digest)
    return coach_report(
        match, archive, cache_dir=cache_dir, match_digest=digest,
        player=player, team=team, trade_window_seconds=trade_window,
    )


@router.get('/api/analysis/{digest}/coach/players/{steam_id}')
def get_coach_player_dossier(
    digest: str,
    steam_id: str,
    trade_window: float = Query(5.0, ge=0.5, le=15.0),
):
    match, archive, cache_dir = _load_context(digest)
    if not any(p.get('id') == steam_id for p in match.get('players', ())):
        raise HTTPException(404, '本场比赛未找到该选手')
    duels = duels_report(match, archive, trade_window_seconds=trade_window)
    util = utility_coach_report(match)
    roles = roles_report(match, archive, include_weaknesses=False, trade_window_seconds=trade_window)
    rep = coach_report(
        match, archive, cache_dir=cache_dir, match_digest=digest,
        player=steam_id, trade_window_seconds=trade_window,
        precomputed={'duels': duels, 'utility': util, 'roles': roles},
    )
    role_entry = next((r for r in roles['players'] if r['player_id'] == steam_id), None)
    rep_entry = next((p for p in rep['players'] if p['player_id'] == steam_id), None)
    duel_entry = next((p for p in duels['players'] if p['id'] == steam_id), None)
    util_entry = next((p for p in util['players'] if p['id'] == steam_id), None)
    return {
        'definition_version': COACH_DEFINITION_VERSION,
        'match_id': digest,
        'map': match.get('map'),
        'player_id': steam_id,
        'player_name': rep_entry['player_name'] if rep_entry else steam_id,
        'team': rep_entry['team'] if rep_entry else None,
        'pro_baseline': rep['pro_baseline'],
        'role_profile': {
            **(role_entry or {}),
            'position_weaknesses': rep_entry['position_weaknesses'] if rep_entry else [],
        },
        'weaknesses': rep_entry['weaknesses'] if rep_entry else [],
        'position_weaknesses': rep_entry['position_weaknesses'] if rep_entry else [],
        'strengths': rep_entry['strengths'] if rep_entry else [],
        'prioritized_leaks': rep_entry['prioritized_leaks'] if rep_entry else [],
        'combat_and_duels': duel_entry,
        'utility_discipline': {
            'summary': util_entry,
            'unused_utility_deaths': [
                e for e in util['unused_utility_deaths']['events'] if e['victim_id'] == steam_id
            ],
        },
    }
