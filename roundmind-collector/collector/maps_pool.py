"""CS2 competitive map pool: Active Duty and Reserve.

Valve rotates this pool, so the lists live here, in one place, with the date they
were last reviewed. Everything else in the project derives map grouping from this
module instead of repeating map names. A map that is not listed is treated as
outside the competitive pool and is hidden from map pickers by default.

Update the tuples below when Valve changes the pool; nothing else needs editing.
Maps absent from the local asset bundle are harmless: the pool is intersected with
whatever radars and geometry actually exist on the machine.
"""
from __future__ import annotations

POOL_UPDATED = '2026-12-13'

ACTIVE_DUTY = (
    'de_ancient',
    'de_anubis',
    'de_dust2',
    'de_inferno',
    'de_mirage',
    'de_nuke',
    'de_train',
)

RESERVE = (
    'de_cache',
    'de_overpass',
    'de_vertigo',
    'cs_italy',
    'cs_office',
)

POOL_LABELS = {'active': '服役地图', 'reserve': '预备服役'}


def pool_of(name):
    """'active', 'reserve', or None when the map is outside both pools."""
    if not isinstance(name, str):
        return None
    if name in ACTIVE_DUTY:
        return 'active'
    if name in RESERVE:
        return 'reserve'
    return None


def in_pool(name):
    return pool_of(name) is not None


def order(name):
    """Sort key: Active Duty first, then Reserve, keeping the declared order."""
    pool = pool_of(name)
    if pool == 'active':
        return (0, ACTIVE_DUTY.index(name))
    if pool == 'reserve':
        return (1, RESERVE.index(name))
    return (2, name)
