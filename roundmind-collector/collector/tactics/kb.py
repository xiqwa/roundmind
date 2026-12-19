"""Load and validate per-map CS2 tactical knowledge base and geometry assets."""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

MAPS_DIR = Path(__file__).resolve().parent / 'maps'
VALID_AREAS = frozenset({'A', 'B', 'mid', 'T', 'CT', 'connector'})
VALID_POOL_STATUS = frozenset({'active_duty', 'reserve'})
VALID_UTILITY_TYPES = frozenset({'smokegrenade', 'flashbang', 'fire', 'hegrenade'})
VALID_PHASES = frozenset({'default', 'execute', 'retake', 'post_plant', 'ct_setup'})
REQUIRED_KB_KEYS = (
    'map', 'name_zh', 'name_en', 'pool_status', 'pool_note', 'last_reviewed',
    'sources', 'callouts', 'ct_setups', 't_defaults', 'executes', 'fakes',
    'mid_round', 'retakes', 'post_plant', 'timings', 'economy', 'standard_utility',
)
SOURCED_SECTIONS = (
    'ct_setups', 't_defaults', 'executes', 'fakes', 'mid_round',
    'retakes', 'post_plant', 'timings', 'economy', 'standard_utility',
)


def normalize_map_name(map_name: str | None) -> str | None:
    """Normalize 'mirage' or 'de_mirage' to a safe canonical map id like 'de_mirage'."""
    if not isinstance(map_name, str):
        return None
    cleaned = map_name.strip().lower()
    return _canonical_map_id(cleaned) if len(cleaned) <= 64 else None


@lru_cache(maxsize=128)
def _canonical_map_id(cleaned: str) -> str | None:
    # The same map is looked up for every live player in every replay frame.
    # Check the local filesystem once per short map ID, not once per position.
    if not re.fullmatch(r'[a-z0-9_]{1,64}', cleaned):
        return None
    if (MAPS_DIR / f'{cleaned}.json').is_file():
        return cleaned
    if not cleaned.startswith('de_') and (MAPS_DIR / f'de_{cleaned}.json').is_file():
        return f'de_{cleaned}'
    return cleaned


@lru_cache(maxsize=32)
def _read_json(path: Path) -> dict | None:
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding='utf-8'))


def clear_kb_cache() -> None:
    # Lazy import: zones depends on the map reader at module import time.
    from .zones import clear_zone_cache
    _canonical_map_id.cache_clear()
    _read_json.cache_clear()
    clear_zone_cache()


def available_map_names() -> list[str]:
    names = [
        path.stem for path in MAPS_DIR.glob('*.json')
        if not path.name.endswith('.geometry.json') and re.fullmatch(r'[a-z0-9_]{1,64}', path.stem)
    ]
    return sorted(names)


def load_map_kb(map_name: str | None) -> dict | None:
    canonical = normalize_map_name(map_name)
    if not canonical:
        return None
    return _read_json(MAPS_DIR / f'{canonical}.json')


def load_map_geometry(map_name: str | None) -> dict | None:
    canonical = normalize_map_name(map_name)
    if not canonical:
        return None
    return _read_json(MAPS_DIR / f'{canonical}.geometry.json')


def list_maps(*, pool_status: str | None = None) -> list[dict]:
    """Return summary metadata for every map in the knowledge base."""
    items = []
    for name in available_map_names():
        kb = load_map_kb(name)
        if not kb:
            continue
        if pool_status and kb.get('pool_status') != pool_status:
            continue
        geom = load_map_geometry(name)
        items.append({
            'map': kb['map'],
            'name_zh': kb.get('name_zh'),
            'name_en': kb.get('name_en'),
            'pool_status': kb.get('pool_status'),
            'pool_note': kb.get('pool_note'),
            'last_reviewed': kb.get('last_reviewed'),
            'source_count': len(kb.get('sources', ())),
            'callout_count': len(kb.get('callouts', ())),
            'ct_setup_count': len(kb.get('ct_setups', ())),
            't_default_count': len(kb.get('t_defaults', ())),
            'execute_count': len(kb.get('executes', ())),
            'standard_utility_count': len(kb.get('standard_utility', ())),
            'geometry_available': geom is not None,
            'geometry_basis': geom.get('basis') if geom else None,
            'geometry_basis_note': geom.get('basis_note') if geom else None,
        })
    # Sort active_duty first, then alphabetically by map id.
    items.sort(key=lambda row: (row.get('pool_status') != 'active_duty', row['map']))
    return items


def validate_map_entry(map_name: str) -> list[str]:
    """Validate <map>.json and <map>.geometry.json against SCHEMA.md rules."""
    errors: list[str] = []
    kb = load_map_kb(map_name)
    geom = load_map_geometry(map_name)
    if kb is None:
        return [f'{map_name}: missing <map>.json']
    if geom is None:
        return [f'{map_name}: missing <map>.geometry.json']

    for key in REQUIRED_KB_KEYS:
        if key not in kb:
            errors.append(f'{map_name}: missing top-level key {key!r}')
    if kb.get('map') != map_name:
        errors.append(f'{map_name}: map field mismatch ({kb.get("map")!r})')
    if kb.get('pool_status') not in VALID_POOL_STATUS:
        errors.append(f'{map_name}: invalid pool_status {kb.get("pool_status")!r}')

    sources = kb.get('sources', ())
    if not isinstance(sources, list) or not sources:
        errors.append(f'{map_name}: sources must be a non-empty list')
    source_ids = set()
    for src in sources if isinstance(sources, list) else ():
        sid = src.get('id')
        url = src.get('url', '')
        if not sid:
            errors.append(f'{map_name}: source missing id')
        else:
            source_ids.add(sid)
        if not isinstance(url, str) or not url.startswith('https://'):
            errors.append(f'{map_name}: source {sid!r} must have https:// url')

    callout_ids = set()
    nav_ids = set()
    for callout in kb.get('callouts', ()):
        cid = callout.get('id')
        if not cid:
            errors.append(f'{map_name}: callout missing id')
            continue
        if cid in callout_ids:
            errors.append(f'{map_name}: duplicate callout id {cid!r}')
        callout_ids.add(cid)
        if callout.get('nav_place') is True:
            nav_ids.add(cid)
        if callout.get('area') not in VALID_AREAS:
            errors.append(f'{map_name}: callout {cid!r} has invalid area {callout.get("area")!r}')

    for callout in kb.get('callouts', ()):
        parent = callout.get('parent')
        if callout.get('nav_place') is False and parent and parent not in callout_ids:
            errors.append(f'{map_name}: callout {callout.get("id")!r} parent {parent!r} not in callouts')

    zones = geom.get('zones', {})
    if geom.get('map') != map_name:
        errors.append(f'{map_name}.geometry: map field mismatch ({geom.get("map")!r})')
    for cid in callout_ids:
        if cid not in zones:
            errors.append(f'{map_name}.geometry: missing zone geometry for callout {cid!r}')
    for zid, zinfo in zones.items():
        anchor = zinfo.get('anchor')
        if not (isinstance(anchor, list) and len(anchor) == 3 and all(isinstance(v, (int, float)) for v in anchor)):
            errors.append(f'{map_name}.geometry: zone {zid!r} invalid 3D anchor')
        poly = zinfo.get('polygon')
        if not (isinstance(poly, list) and len(poly) >= 3):
            errors.append(f'{map_name}.geometry: zone {zid!r} polygon needs >= 3 vertices')

    utility_ids = set()
    anchors = geom.get('utility_anchors', {})
    for util in kb.get('standard_utility', ()):
        uid = util.get('id')
        if not uid:
            errors.append(f'{map_name}: standard_utility entry missing id')
            continue
        utility_ids.add(uid)
        if util.get('type') not in VALID_UTILITY_TYPES:
            errors.append(f'{map_name}: utility {uid!r} invalid type {util.get("type")!r}')
        if util.get('phase') not in VALID_PHASES:
            errors.append(f'{map_name}: utility {uid!r} invalid phase {util.get("phase")!r}')
        tzone = util.get('target_zone')
        if tzone not in callout_ids:
            errors.append(f'{map_name}: utility {uid!r} target_zone {tzone!r} not in callouts')
        for fz in util.get('thrown_from_zones', ()):
            if fz not in callout_ids:
                errors.append(f'{map_name}: utility {uid!r} thrown_from_zone {fz!r} not in callouts')
        if uid not in anchors:
            errors.append(f'{map_name}.geometry: missing utility_anchor for {uid!r}')
        else:
            landing = anchors[uid].get('landing')
            if not (isinstance(landing, list) and len(landing) == 3 and all(isinstance(v, (int, float)) for v in landing)):
                errors.append(f'{map_name}.geometry: utility_anchor {uid!r} invalid 3D landing')

    for section in SOURCED_SECTIONS:
        entries = kb.get(section, ())
        if not isinstance(entries, list) or not entries:
            errors.append(f'{map_name}: section {section!r} must be a non-empty list')
            continue
        for entry in entries:
            eid = entry.get('id', '<unnamed>')
            refs = entry.get('sources')
            if not isinstance(refs, list) or not refs:
                if entry.get('confidence') != 'low':
                    errors.append(f'{map_name}: {section}.{eid} missing sources without confidence=low')
            else:
                unknown = [r for r in refs if r not in source_ids]
                if unknown:
                    errors.append(f'{map_name}: {section}.{eid} cites unknown sources {unknown}')

    for section in ('t_defaults', 'executes'):
        for entry in kb.get(section, ()):
            for uid in entry.get('utility', ()):
                if uid not in utility_ids:
                    errors.append(f'{map_name}: {section}.{entry.get("id")} references unknown utility {uid!r}')
    return errors
