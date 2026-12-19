"""Locate the workspace golden samples for the real-Demo regressions.

Both real-footage suites were gated behind hand-set environment variables, so a
plain `pytest` run silently skipped the only tests that touch actual recordings.
The samples are checked into the workspace, so fall back to them when the caller
did not point the variables at their own copies of the footage.
"""
import os
from pathlib import Path

# tests/ -> roundmind-collector -> workspace root
WORKSPACE = Path(__file__).resolve().parents[2]
COLOGNE = WORKSPACE / 'demos' / 'cologne-major-2026-final'
INFERNO = WORKSPACE / 'demos' / 'inferno-d38abdf7595c.dem'


def _fallback(name, candidate):
    """Keep an explicit value; only fill in a sample that is actually present."""
    if os.getenv(name) or not candidate.exists():
        return
    os.environ[name] = str(candidate)


_fallback('ROUNDMIND_TEST_COLOGNE', COLOGNE)
_fallback('ROUNDMIND_TEST_INFERNO', INFERNO)
