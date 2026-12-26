"""Canonical display names for CS2 weapons.

Demo event fields are inconsistent across recordings and parser versions: the
same gun can arrive as ``mp9``, ``weapon_mp9`` or ``mp9_vip``. The analysis keeps
the raw identifier for statistics, but anything shown to a person goes through
:func:`label` so the UI reads "MP9" instead of "mp9_vip".

The mapping is deliberately explicit: a wrong guess here silently mislabels a
weapon in every report, so unknown names fall back to a cleaned-up form instead
of pretending to be known.
"""
from __future__ import annotations

# Variants that only carry recording noise, not a different weapon.
SUFFIXES = ('_vip',)

LABELS = {
    'ak47': 'AK-47',
    'aug': 'AUG',
    'awp': 'AWP',
    'bizon': 'PP-Bizon',
    'c4': 'C4',
    'cz75a': 'CZ75-Auto',
    'deagle': 'Desert Eagle',
    'decoy': 'Decoy',
    'elite': 'Dual Berettas',
    'famas': 'FAMAS',
    'fiveseven': 'Five-SeveN',
    'flashbang': 'Flashbang',
    'g3sg1': 'G3SG1',
    'galilar': 'Galil AR',
    'glock': 'Glock-18',
    'hegrenade': 'HE Grenade',
    'hkp2000': 'P2000',
    'incgrenade': 'Incendiary',
    'inferno': 'Molotov',
    'knife': 'Knife',
    'knife_t': 'Knife',
    'm249': 'M249',
    'm4a1': 'M4A4',
    'm4a1_silencer': 'M4A1-S',
    'mac10': 'MAC-10',
    'mag7': 'MAG-7',
    'molotov': 'Molotov',
    'mp5sd': 'MP5-SD',
    'mp7': 'MP7',
    'mp9': 'MP9',
    'negev': 'Negev',
    'nova': 'Nova',
    'p250': 'P250',
    'p90': 'P90',
    'revolver': 'R8 Revolver',
    'sawedoff': 'Sawed-Off',
    'scar20': 'SCAR-20',
    'smokegrenade': 'Smoke Grenade',
    'sg556': 'SG 553',
    'ssg08': 'SSG 08',
    'taser': 'Zeus x27',
    'tec9': 'Tec-9',
    'ump45': 'UMP-45',
    'usp_silencer': 'USP-S',
    'xm1014': 'XM1014',
    'unknown': '未知武器',
}


def label(weapon):
    """Human-readable name for a recorded weapon identifier."""
    if not isinstance(weapon, str) or not weapon:
        return LABELS['unknown']
    name = weapon.strip().lower().removeprefix('weapon_')
    for suffix in SUFFIXES:
        name = name.removesuffix(suffix)
    if name in LABELS:
        return LABELS[name]
    # Knife and glove variants only differ by finish; the family name is enough.
    if name.startswith('knife'):
        return LABELS['knife']
    return name.replace('_', ' ').strip() or LABELS['unknown']


def labels_for(weapons):
    """Map raw identifiers to display names, for a filter list or a legend."""
    return {weapon: label(weapon) for weapon in sorted(weapons) if isinstance(weapon, str)}
