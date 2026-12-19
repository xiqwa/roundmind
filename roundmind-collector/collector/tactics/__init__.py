"""CS2 per-map tactical knowledge base and automatic round strategy recognition."""
from .analyzer import EVIDENCE_LAYERS_NOTE, analyze_match_tactics, analyze_round_tactics
from .classify import (
    T_ARCHETYPES,
    analyze_post_plant_and_retake,
    classify_side_economy,
    classify_t_strategy,
    recognize_ct_setup,
)
from .control import build_round_control_timeline
from .kb import (
    available_map_names,
    clear_kb_cache,
    list_maps,
    load_map_geometry,
    load_map_kb,
    normalize_map_name,
    validate_map_entry,
)
from .player_roles import PRO_ROLE_LABELS_ZH, analyze_player_tactical_profiles
from .utility_match import match_round_utility
from .zones import lookup_zone, point_in_polygon, world_to_radar

__all__ = [
    'EVIDENCE_LAYERS_NOTE',
    'PRO_ROLE_LABELS_ZH',
    'T_ARCHETYPES',
    'analyze_match_tactics',
    'analyze_player_tactical_profiles',
    'analyze_post_plant_and_retake',
    'analyze_round_tactics',
    'available_map_names',
    'build_round_control_timeline',
    'classify_side_economy',
    'classify_t_strategy',
    'clear_kb_cache',
    'list_maps',
    'load_map_geometry',
    'load_map_kb',
    'lookup_zone',
    'match_round_utility',
    'normalize_map_name',
    'point_in_polygon',
    'recognize_ct_setup',
    'validate_map_entry',
    'world_to_radar',
]
