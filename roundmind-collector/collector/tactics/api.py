"""FastAPI router for per-map CS2 tactical knowledge base and match strategy recognition."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from ..replay import replay_path
from .analyzer import analyze_match_tactics, analyze_round_tactics
from .kb import list_maps, load_map_geometry, load_map_kb, normalize_map_name
from .zones import lookup_zone, world_to_radar

router = APIRouter(tags=['tactics'])


def _load_match_and_replay(analysis_id: str):
    # Resolve via analysis_web at request time so monkeypatching CACHE / load_match in tests works seamlessly.
    from .. import analysis_web

    match = analysis_web.load_match(analysis_id)
    archive = replay_path(analysis_web.CACHE, analysis_id)
    return match, archive


@router.get('/api/tactics/maps')
def tactics_maps(pool_status: str | None = Query(None, pattern='^(active_duty|reserve)$')):
    maps = list_maps(pool_status=pool_status)
    return {
        'maps': maps,
        'summary': {
            'total': len(maps),
            'active_duty': sum(1 for m in maps if m.get('pool_status') == 'active_duty'),
            'reserve': sum(1 for m in maps if m.get('pool_status') == 'reserve'),
        },
    }


@router.get('/api/tactics/maps/{map_name}')
def tactics_map_detail(map_name: str, include_geometry: bool = False):
    canonical = normalize_map_name(map_name)
    kb = load_map_kb(canonical)
    if kb is None:
        raise HTTPException(404, '知识库中未收录该地图')
    geom = load_map_geometry(canonical)
    payload = {
        **kb,
        'geometry_available': geom is not None,
        'geometry_basis': geom.get('basis') if geom else None,
        'geometry_basis_note': geom.get('basis_note') if geom else None,
    }
    if include_geometry:
        payload['geometry'] = geom
    return payload


@router.get('/api/tactics/maps/{map_name}/lookup')
def tactics_zone_lookup(
    map_name: str,
    x: float | None = None,
    y: float | None = None,
    z: float | None = None,
    place: str | None = None,
):
    canonical = normalize_map_name(map_name)
    if load_map_kb(canonical) is None:
        raise HTTPException(404, '知识库中未收录该地图')
    pos = [x, y, z] if (x is not None and y is not None) else None
    zone = lookup_zone(canonical, pos, place)
    radar = world_to_radar(canonical, pos) if pos is not None else None
    return {'map': canonical, 'zone': zone, 'radar': radar}


@router.get('/api/analysis/{analysis_id}/tactics')
def match_tactics(
    analysis_id: str,
    team: str | None = Query(None, pattern='^(A|B)$'),
    side: str | None = Query(None, pattern='^(T|CT)$'),
    player: str | None = None,
    round_number: int | None = Query(None, ge=1),
    include_timeline: bool = False,
):
    if side is not None and team is None:
        raise HTTPException(422, '按攻防阵营筛选时，请同时指定队伍 team=A 或 team=B。')
    match, archive = _load_match_and_replay(analysis_id)
    return {
        'match_id': analysis_id,
        **analyze_match_tactics(
            match, archive,
            round_number=round_number,
            team=team,
            side=side,
            player=player,
            include_timeline=include_timeline,
        ),
    }


@router.get('/api/analysis/{analysis_id}/tactics/players')
def match_player_tactical_roles(analysis_id: str, player: str | None = None):
    match, archive = _load_match_and_replay(analysis_id)
    report = analyze_match_tactics(match, archive, player=player, include_timeline=False)
    if player and not report['player_roles']['players']:
        raise HTTPException(404, '未找到该选手的战术角色记录')
    return {
        'match_id': analysis_id,
        'map': report['map'],
        'map_name_zh': report['map_name_zh'],
        'replay_coverage': report['replay_coverage'],
        **report['player_roles'],
    }


@router.get('/api/analysis/{analysis_id}/tactics/rounds/{round_number}')
def round_tactics_detail(analysis_id: str, round_number: int):
    if round_number < 1:
        raise HTTPException(404, '没有此回合的战术分析')
    match, archive = _load_match_and_replay(analysis_id)
    detail = analyze_round_tactics(match, round_number, archive, include_timeline=True)
    if detail is None:
        raise HTTPException(404, '没有此回合的战术分析')
    return {
        'match_id': analysis_id,
        'map': normalize_map_name(match.get('map')) or match.get('map'),
        **detail,
    }
