"""Pytest path bootstrap so `pytest roundmind-collector/tests` works from repo root."""
import sys
from pathlib import Path

_COLLECTOR_ROOT = str(Path(__file__).resolve().parent.parent)
if _COLLECTOR_ROOT not in sys.path:
    sys.path.insert(0, _COLLECTOR_ROOT)
