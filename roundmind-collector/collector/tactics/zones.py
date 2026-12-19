"""Map world coordinates (x, y, z) or Valve navmesh place names to callouts and macro areas."""
from __future__ import annotations

import math
from functools import lru_cache

from .kb import VALID_AREAS, load_map_geometry, load_map_kb, normalize_map_name

UNIVERSAL_NAV_AREAS = {
    'BombsiteA': ('A 点', 'Bombsite A', 'A'),
    'BombsiteB': ('B 点', 'Bombsite B', 'B'),
    'TSpawn': ('T 出生区', 'T Spawn', 'T'),
    'CTSpawn': ('CT 出生区', 'CT Spawn', 'CT'),
    'Middle': ('中路', 'Middle', 'mid'),
    'TopofMid': ('中路上段', 'Top of Mid', 'mid'),
    'LowerMid': ('中路下段', 'Lower Mid', 'mid'),
    'Connector': ('连接', 'Connector', 'connector'),
    'Underpass': ('下水道', 'Underpass', 'connector'),
    'Banana': ('香蕉道', 'Banana', 'B'),
    'Apartments': ('公寓', 'Apartments', 'A'),
    'Catwalk': ('小道', 'Catwalk', 'mid'),
    'Outside': ('外场', 'Outside', 'mid'),
    'Ramp': ('斜坡', 'Ramp', 'B'),
    'LongA': ('A 大道', 'Long A', 'A'),
    'UpperTunnel': ('B 一层通道', 'Upper Tunnel', 'B'),
    'LowerTunnel': ('B 下层通道', 'Lower Tunnel', 'mid'),
}


def _valid_xyz(position) -> tuple[float, float, float] | None:
    if not isinstance(position, (list, tuple)) or len(position) < 2:
        return None
    x, y = position[0], position[1]
    z = position[2] if len(position) >= 3 and position[2] is not None else None
    if not (isinstance(x, (int, float)) and isinstance(y, (int, float)) and math.isfinite(x) and math.isfinite(y)):
        return None
    if z is not None:
        if not (isinstance(z, (int, float)) and math.isfinite(z)):
            return None
        return float(x), float(y), float(z)
    return float(x), float(y), math.nan


def point_in_polygon(x: float, y: float, polygon: list[list[float]]) -> bool:
    """Even-odd ray casting in 2D XY space (inclusive of boundary proximity)."""
    n = len(polygon)
    if n < 3:
        return False
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = polygon[i][0], polygon[i][1]
        xj, yj = polygon[j][0], polygon[j][1]
        if (yi > y) != (yj > y):
            x_intersect = (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi
            if x <= x_intersect:
                inside = not inside
        j = i
    return inside


def _z_penalty(z: float, z_range: list[float] | None, vertical_split_z: float | None, anchor_z: float) -> tuple[bool, float]:
    """Return (compatible, penalty_units). Enforces floor separation on multi-level maps."""
    if math.isnan(z):
        return True, 0.0
    if vertical_split_z is not None:
        # Hard split between upper and lower floors (e.g. de_nuke z = -495) with small transition buffer at stairs/vents.
        if (z < vertical_split_z - 35.0 and anchor_z > vertical_split_z + 35.0) or (
            z > vertical_split_z + 35.0 and anchor_z < vertical_split_z - 35.0
        ):
            return False, 9999.0
    if not z_range or len(z_range) < 2:
        dz = abs(z - anchor_z)
        return dz <= 220.0, dz
    z_min, z_max = float(z_range[0]), float(z_range[1])
    if z_min <= z <= z_max:
        return True, 0.0
    gap = (z_min - z) if z < z_min else (z - z_max)
    # Hard reject if more than 130 Hammer units above/below zone floor envelope (e.g. Underpass vs Ladder/Catwalk).
    return gap <= 130.0, gap


# XY grid only prunes impossible matches. The original polygon, height,
# distance, and tie-breaking rules still decide which candidate wins.
_CELL_SIZE = 384
_RELAXED_RADIUS = 1.85


def _cell(value: float) -> int:
    return math.floor(value / _CELL_SIZE)


def _spatial_index(zones: dict, ids, mode: str) -> dict:
    # Fine matching accepts either a polygon or a tight anchor radius.
    # General matching checks polygon hits *before* wider radius fallbacks.
    cells = {}
    for cid in ids:
        zone = zones.get(cid)
        if not zone:
            continue
        x, y, _ = zone['anchor']
        if mode == 'polygon':
            poly = zone.get('polygon', ())
            if len(poly) < 3:
                continue
            left = right = poly[0][0]
            bottom = top = poly[0][1]
        else:
            fine = mode == 'fine'
            radius = float(zone.get('radius') or (200.0 if fine else 350.0))
            reach = min(radius * 0.75, 180.0) if fine else radius * _RELAXED_RADIUS
            left, right, bottom, top = x - reach, x + reach, y - reach, y + reach
        if mode != 'radius':
            for vx, vy, *_ in zone.get('polygon', ()):
                left, right = min(left, vx), max(right, vx)
                bottom, top = min(bottom, vy), max(top, vy)
        for ix in range(_cell(left), _cell(right) + 1):
            for iy in range(_cell(bottom), _cell(top) + 1):
                # Keep source order even on exact score ties.
                cells.setdefault((ix, iy), []).append(cid)
    return cells


def clear_zone_cache() -> None:
    _lookup_cached.cache_clear()
    _compiled_map_index.cache_clear()


@lru_cache(maxsize=16)
def _compiled_map_index(map_name: str):
    kb = load_map_kb(map_name)
    geom = load_map_geometry(map_name)
    if not kb or not geom:
        return None
    callouts_by_id = {}
    alias_to_id = {}
    children_by_parent: dict[str, list[str]] = {}
    for item in kb.get('callouts', ()):
        cid = item['id']
        callouts_by_id[cid] = item
        alias_to_id[cid.lower()] = cid
        for alias in item.get('aliases', ()):
            if isinstance(alias, str) and alias.strip():
                alias_to_id[alias.strip().lower()] = cid
        if item.get('en'):
            alias_to_id[str(item['en']).strip().lower()] = cid
        parent = item.get('parent')
        if item.get('nav_place') is False and parent:
            children_by_parent.setdefault(parent, []).append(cid)
    zones = geom.get('zones', {})
    subzones = (cid for cid, c in callouts_by_id.items() if not c.get('nav_place'))
    return {
        'polygon_cells': _spatial_index(zones, zones, 'polygon'),
        'radius_cells': _spatial_index(zones, zones, 'radius'),
        'fine_cells': _spatial_index(zones, subzones, 'fine'),
        'kb': kb,
        'geom': geom,
        'callouts': callouts_by_id,
        'aliases': alias_to_id,
        'children': children_by_parent,
        'zones': zones,
        'radar': geom.get('radar') or {},
    }


def missing_zone_result(reason: str = '缺采样/无法核实') -> dict:
    return {
        'status': 'missing_sample',
        'label': reason,
        'zone_id': None,
        'nav_zone_id': None,
        'zh': reason,
        'en': None,
        'area': None,
        'evidence_layer': 'missing',
        'method': None,
        'distance': None,
    }


def _format_hit(callout: dict, *, nav_zone_id: str | None, evidence_layer: str, method: str,
                distance: float | None = None, basis: str | None = None) -> dict:
    area = callout.get('area') if callout.get('area') in VALID_AREAS else None
    return {
        'status': 'ok',
        'label': callout.get('zh') or callout['id'],
        'zone_id': callout['id'],
        'nav_zone_id': nav_zone_id or (callout['id'] if callout.get('nav_place') else callout.get('parent')),
        'zh': callout.get('zh') or callout['id'],
        'en': callout.get('en') or callout['id'],
        'area': area,
        'evidence_layer': evidence_layer,
        'method': method,
        'distance': round(distance, 1) if distance is not None else None,
        'geometry_basis': basis,
    }


def _match_subzone(x: float, y: float, z: float, candidate_ids: list[str], index: dict) -> tuple[dict, float, str] | None:
    zones = index['zones']
    callouts = index['callouts']
    split_z = index['radar'].get('vertical_split_z')
    best = None
    for cid in candidate_ids:
        zgeom = zones.get(cid)
        callout = callouts.get(cid)
        if not zgeom or not callout:
            continue
        ax, ay, az = zgeom['anchor']
        ok_z, z_pen = _z_penalty(z, zgeom.get('z_range'), split_z, az)
        if not ok_z or z_pen > 64.0:
            continue
        dist_xy = math.hypot(x - ax, y - ay)
        poly = zgeom.get('polygon', ())
        radius = float(zgeom.get('radius') or 200.0)
        in_poly = point_in_polygon(x, y, poly)
        if in_poly or dist_xy <= min(radius * 0.75, 180.0):
            score = (0 if in_poly else 1, dist_xy + z_pen * 2.0)
            if best is None or score < best[0]:
                best = (score, callout, dist_xy, zgeom.get('basis'))
    return (best[1], best[2], best[3]) if best else None


def lookup_zone(map_name: str | None, position=None, last_place_name: str | None = None) -> dict:
    """Resolve world (x, y, z) and/or Valve `last_place_name` to callout and macro area.

    Follows RoundMind's 3-evidence-layer honesty rule:
    - Missing both valid coordinates and place name -> `status='missing_sample'`, `label='缺采样/无法核实'`.
    - Direct `last_place_name` match -> `evidence_layer='demo_record'` (optionally refined to a child
      sub-callout via `geometry_approximation` when `(x, y, z)` falls inside a known sub-zone).
    - Coordinate-only resolution -> `evidence_layer='geometry_approximation'`.
    """
    xyz = _valid_xyz(position)
    place = last_place_name.strip() if isinstance(last_place_name, str) else ''
    if place in ('', '?', 'unknown', 'None'):
        place = ''

    if xyz is None and not place:
        return missing_zone_result('缺采样/无法核实')

    canonical = normalize_map_name(map_name)
    # Cache exact floats, never quantized coordinates. A caller may annotate
    # the returned flat dict, so never expose cache-owned values directly.
    if len(place) > 128:
        return _resolve_zone(canonical, xyz, place)
    return _lookup_cached(canonical, xyz, place).copy()


@lru_cache(maxsize=16384)
def _lookup_cached(canonical, xyz, place):
    return _resolve_zone(canonical, xyz, place)


def _resolve_zone(canonical, xyz, place):
    index = _compiled_map_index(canonical) if canonical else None

    if index is None:
        if place:
            if place in UNIVERSAL_NAV_AREAS:
                zh, en, area = UNIVERSAL_NAV_AREAS[place]
                return {
                    'status': 'ok',
                    'label': zh,
                    'zone_id': place,
                    'nav_zone_id': place,
                    'zh': zh,
                    'en': en,
                    'area': area,
                    'evidence_layer': 'demo_record',
                    'method': 'universal_nav_place',
                    'distance': None,
                    'geometry_basis': None,
                }
            return {
                'status': 'partial_nav_only',
                'label': place,
                'zone_id': place,
                'nav_zone_id': place,
                'zh': place,
                'en': place,
                'area': None,
                'evidence_layer': 'demo_record',
                'method': 'raw_nav_place',
                'distance': None,
                'geometry_basis': None,
            }
        return {
            'status': 'unsupported_map',
            'label': '无此地图区域几何/无法核实',
            'zone_id': None,
            'nav_zone_id': None,
            'zh': '无此地图区域几何/无法核实',
            'en': None,
            'area': None,
            'evidence_layer': 'missing',
            'method': None,
            'distance': None,
            'geometry_basis': None,
        }

    callouts = index['callouts']
    zones = index['zones']
    split_z = index['radar'].get('vertical_split_z')

    # 1. If Demo explicitly recorded Valve's `last_place_name`, honor it as Demo-record ground truth,
    #    and optionally refine to a finer child sub-callout if (x, y, z) lands inside one.
    if place:
        matched_id = index['aliases'].get(place.lower())
        if matched_id and matched_id in callouts:
            base_callout = callouts[matched_id]
            if xyz is not None:
                children = index['children'].get(matched_id, ())
                sub = _match_subzone(xyz[0], xyz[1], xyz[2], children, index) if children else None
                if sub is not None:
                    sub_callout, dist_xy, basis = sub
                    res = _format_hit(
                        sub_callout,
                        nav_zone_id=matched_id,
                        evidence_layer='geometry_approximation',
                        method='nav_place_plus_subzone_polygon',
                        distance=dist_xy,
                        basis=basis,
                    )
                    res['nav_record'] = matched_id
                    return res
            zgeom = zones.get(matched_id, {})
            dist = None
            if xyz is not None and 'anchor' in zgeom:
                dist = math.hypot(xyz[0] - zgeom['anchor'][0], xyz[1] - zgeom['anchor'][1])
            return _format_hit(
                base_callout,
                nav_zone_id=matched_id if base_callout.get('nav_place') else base_callout.get('parent'),
                evidence_layer='demo_record',
                method='last_place_name',
                distance=dist,
                basis=zgeom.get('basis'),
            )

    # 2. Coordinate lookup (x, y, z) against map geometry polygons and 3D anchors.
    if xyz is None:
        # Unknown non-empty `last_place_name` without coordinates.
        return {
            'status': 'partial_nav_only',
            'label': place,
            'zone_id': place,
            'nav_zone_id': place,
            'zh': place,
            'en': place,
            'area': UNIVERSAL_NAV_AREAS.get(place, (None, None, None))[2],
            'evidence_layer': 'demo_record',
            'method': 'unmapped_last_place_name',
            'distance': None,
            'geometry_basis': None,
        }

    x, y, z = xyz
    # Check fine sub-callouts (`nav_place: false`) first when strictly inside their polygon & tight Z range.
    cell = _cell(x), _cell(y)
    sub_ids = index['fine_cells'].get(cell, ())
    sub_hit = _match_subzone(x, y, z, sub_ids, index)
    if sub_hit is not None:
        sub_callout, dist_xy, basis = sub_hit
        return _format_hit(
            sub_callout,
            nav_zone_id=sub_callout.get('parent'),
            evidence_layer='geometry_approximation',
            method='subzone_polygon',
            distance=dist_xy,
            basis=basis,
        )

    # Check primary nav_place polygons, then nearest compatible anchor within radius tolerance.
    # Polygon hits always outrank anchor matches. Most sampled positions are
    # inside a polygon, so defer the wider-radius scan until it is needed.
    for method, candidates in (('zone_polygon', index['polygon_cells'].get(cell, ())),
                               ('nearest_anchor', index['radius_cells'].get(cell, ()))):
        best = None
        for cid in candidates:
            callout = callouts.get(cid)
            if not callout:
                continue
            zone = zones[cid]
            ax, ay, az = zone['anchor']
            radius = float(zone.get('radius') or 350.0)
            dist = math.hypot(x - ax, y - ay)
            if method == 'nearest_anchor' and dist > radius * _RELAXED_RADIUS:
                continue
            ok_z, z_pen = _z_penalty(z, zone.get('z_range'), split_z, az)
            dz = 0.0 if math.isnan(z) else abs(z - az)
            bias = 0.0 if callout.get('nav_place') else 60.0
            weighted = dist + z_pen * 2.5 + dz * 0.35 + bias
            match_method = method
            if method == 'zone_polygon':
                if not ok_z or not point_in_polygon(x, y, zone['polygon']):
                    continue
                specificity = dist / max(radius, 120.0) + z_pen * 0.02
                score = (z_pen > 0, specificity, weighted)
            elif ok_z and dist <= radius * 1.45:
                score = (0, weighted)
            elif z_pen < 300.0:
                score = (1, weighted + z_pen * 3.0)
                match_method = 'nearest_anchor_relaxed_z'
            else:
                continue
            if best is None or score < best[0]:
                best = score, callout, dist, zone.get('basis'), match_method
        if best is not None:
            _, callout, dist, basis, match_method = best
            return _format_hit(
                callout,
                nav_zone_id=callout['id'] if callout.get('nav_place') else callout.get('parent'),
                evidence_layer='geometry_approximation',
                method=match_method,
                distance=dist,
                basis=basis,
            )

    return {
        'status': 'out_of_bounds',
        'label': '超出已知区域/无法核实',
        'zone_id': None,
        'nav_zone_id': None,
        'zh': '超出已知区域/无法核实',
        'en': None,
        'area': None,
        'evidence_layer': 'geometry_approximation',
        'method': None,
        'distance': None,
        'geometry_basis': index['geom'].get('basis'),
    }


def world_to_radar(map_name: str | None, position) -> dict | None:
    """Project 3D world coordinates onto 1024x1024 radar pixel space when radar metadata exists."""
    xyz = _valid_xyz(position)
    canonical = normalize_map_name(map_name)
    index = _compiled_map_index(canonical) if canonical else None
    if xyz is None or index is None:
        return None
    radar = index['radar']
    pos_x, pos_y, scale = radar.get('pos_x'), radar.get('pos_y'), radar.get('scale')
    if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in (pos_x, pos_y, scale)) or scale <= 0:
        return None
    x, y, z = xyz
    split_z = radar.get('vertical_split_z')
    layer = 'lower' if (split_z is not None and not math.isnan(z) and z < split_z) else 'default'
    return {
        'px': round((x - pos_x) / scale, 2),
        'py': round((pos_y - y) / scale, 2),
        'layer': layer,
    }
