"""What a player could actually see at one tick: map geometry plus smoke.

The demo records positions and angles; it does not record the picture. This module
answers the closest answerable question — "was there a clear line from his eyes to
that enemy, and did smoke cross it" — and says so as an estimate, never as fact.

Four rays (two eye heights at each end) keep it cheap enough to run per moment.
"""
from __future__ import annotations

import math

from .effects import active_smokes
from .position import find_geometry, _checker, _trace

MAX_RANGE = 3000.0          # beyond this a duel is not happening
FOV_HALF = 55.0             # rough horizontal half-FOV when not scoped


def available(map_name, demo_patch):
    """True when a collision mesh for this map is present on this machine."""
    return find_geometry(map_name, demo_patch) is not None


def checker_for(map_name, demo_patch):
    asset = find_geometry(map_name, demo_patch)
    if asset is None:
        return None, None
    try:
        stat = asset.path.stat()
        return _checker(asset.path, stat.st_mtime_ns, stat.st_size), asset.describe(demo_patch)
    except (ImportError, OSError, RuntimeError, ValueError):
        return None, None


def _angle_gap(yaw, source, target):
    if not isinstance(yaw, (int, float)):
        return None
    dx, dy = target[0] - source[0], target[1] - source[1]
    if not (dx or dy):
        return 0.0
    bearing = math.degrees(math.atan2(dy, dx))
    return abs((bearing - yaw + 180) % 360 - 180)


def enemies(match, number, tick, pid, rows, smokes=None):
    """Per-enemy visibility snapshot for one player at one tick.

    ``rows`` is ``{steamid: {'side','alive','pos','yaw',...}}`` from the replay
    frame. Returns ``None`` when the map could not be loaded, so callers can say
    "无法核实" instead of inventing an answer.
    """
    me = rows.get(pid)
    if not me or not me['alive'] or None in me['pos']:
        return None
    checker, asset = checker_for(match.get('map'), (match.get('header') or {}).get('patch_version'))
    if checker is None:
        return None
    if smokes is None:
        smokes = active_smokes(match, number, tick)

    out = []
    for other, state in rows.items():
        if other == pid or not state['alive'] or None in state['pos']:
            continue
        if state['side'] == me['side']:
            continue
        distance = math.dist(me['pos'], state['pos'])
        if distance > MAX_RANGE:
            continue
        trace = _trace(checker, me['pos'], state['pos'], smokes)
        gap = _angle_gap(me.get('yaw'), me['pos'], state['pos'])
        out.append({
            'id': other,
            'distance': round(distance),
            'angle': round(gap) if gap is not None else None,
            'in_fov': gap is not None and gap <= FOV_HALF,
            'geometry': trace['state'],              # clear / mixed / blocked
            'clear_rays': trace['clear_rays'],
            'tested_rays': trace['tested_rays'],
            'smoke_on_line': bool(trace['smoke_overlaps']),
            # A clear line and inside the field of view is the strongest statement
            # the recording supports; smoke and walls each weaken it.
            'visible': trace['state'] == 'clear' and gap is not None and gap <= FOV_HALF,
            'likely_visible': trace['state'] in ('clear', 'mixed') and gap is not None
                              and gap <= FOV_HALF and not trace['smoke_overlaps'],
        })
    out.sort(key=lambda item: item['distance'])
    return {'asset': asset, 'enemies': out, 'smokes': len(smokes or ())}
