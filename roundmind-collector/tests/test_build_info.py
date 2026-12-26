"""Tests for build identity / watermark."""
import importlib

from collector import build_info


def test_dev_build_reports_a_sentinel_until_stamped():
    build_id, built_at = build_info.BUILD_ID, build_info.BUILT_AT
    assert isinstance(build_id, str) and build_id
    assert isinstance(built_at, str)


def test_fingerprint_is_stable_and_short():
    first = build_info.source_fingerprint()
    second = build_info.source_fingerprint()
    assert first == second
    assert len(first) == 16
    int(first, 16)


def test_info_exposes_the_fields_a_leak_report_needs():
    info = build_info.info()
    assert set(info) == {'build_id', 'built_at', 'fingerprint', 'python', 'platform'}
    assert info['python'].count('.') >= 1
