"""Coach-grade, map-agnostic CS2 match analytics package."""
from .api import router as coach_router
from .common import COACH_DEFINITION_VERSION, DEGRADED_ECONOMY_NOTE, NO_PRO_BASELINE_NOTE
from .duels import RATING_DISCLOSURE, duels_report
from .economy import BUY_LABELS_ZH, LOSS_BONUS_TABLE, classify_buy, economy_report
from .macro import macro_report
from .player_diagnosis import diagnose_players_by_role
from .report import coach_report
from .roles import (
    CT_ROLE_LABELS_ZH,
    HONESTY_ROLE_STATEMENT,
    ROLE_LABELS_ZH,
    T_ROLE_LABELS_ZH,
    roles_report,
)
from .utility_coach import utility_coach_report

__all__ = [
    'BUY_LABELS_ZH',
    'COACH_DEFINITION_VERSION',
    'CT_ROLE_LABELS_ZH',
    'DEGRADED_ECONOMY_NOTE',
    'HONESTY_ROLE_STATEMENT',
    'LOSS_BONUS_TABLE',
    'NO_PRO_BASELINE_NOTE',
    'RATING_DISCLOSURE',
    'ROLE_LABELS_ZH',
    'T_ROLE_LABELS_ZH',
    'classify_buy',
    'coach_report',
    'coach_router',
    'diagnose_players_by_role',
    'duels_report',
    'economy_report',
    'macro_report',
    'roles_report',
    'utility_coach_report',
]
