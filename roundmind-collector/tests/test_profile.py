"""Tests for the pro-similarity profile."""
import pytest

from collector import profile

HZ = 64


def frame(tick, rows):
    return [tick, [[pid, side, alive, x, y, z, 0.0, 0.0, hp, 'ak47', 0.0]
                   for pid, side, alive, x, y, z, hp in rows]]


def match_with(kills=()):
    return {'rounds': [{'number': 1, 'live_tick': 1000, 'end_tick': 9000}],
            'kills': list(kills)}


def test_metrics_count_moments_and_rates():
    frames = {1: [
        frame(1024, [('t1', 'T', True, 0, 0, 0, 100),
                     ('t2', 'T', True, 100, 0, 0, 100),
                     ('c1', 'CT', True, 900, 0, 0, 100),
                     ('c2', 'CT', True, 950, 0, 0, 100)]),
        frame(1152, [('t1', 'T', True, 0, 0, 0, 30),
                     ('t2', 'T', True, 3000, 0, 0, 100),
                     ('c1', 'CT', True, 600, 0, 0, 100),
                     ('c2', 'CT', True, 650, 0, 0, 100)]),
    ]}
    metrics = profile.moment_metrics(match_with(), frames)
    assert metrics['moments'] == 8          # 2 frames x 4 players
    assert metrics['close_mate_pct'] > 0
    assert metrics['low_hp_pct'] > 0


def test_death_within_window_is_counted():
    frames = {1: [frame(1024, [('t1', 'T', True, 0, 0, 0, 100),
                               ('t2', 'T', True, 100, 0, 0, 100),
                               ('c1', 'CT', True, 900, 0, 0, 100),
                               ('c2', 'CT', True, 950, 0, 0, 100)])]}
    kills = [{'round': 1, 'tick': 1100, 'victim_id': 't1', 'actor_id': 'c1', 'enemy': True}]
    metrics = profile.moment_metrics(match_with(kills), frames)
    assert metrics['died_pct'] > 0


def test_similarity_is_100_for_the_baseline_itself():
    result = profile.similarity(dict(profile.FALLBACK_BASELINE, moments=500))
    assert result['score'] == pytest.approx(100.0, abs=0.5)


def test_similarity_drops_when_behaviour_diverges():
    far = {'moments': 500, 'mate_avg': 1200.0, 'close_mate_pct': 10.0,
           'isolated_threat_pct': 20.0, 'died_pct': 20.0,
           'low_hp_pct': 1.0, 'outnumbered_pct': 40.0}
    result = profile.similarity(far)
    assert result['score'] < 30
    assert all(dim['score'] <= 100 for dim in result['dimensions'])


def test_empty_profile_has_no_score():
    assert profile.similarity({'moments': 0})['score'] is None
    assert profile.verdict(None)


def test_verdict_thresholds_are_monotonic():
    assert '接近职业' in profile.verdict(85)
    assert '个别维度' in profile.verdict(70)
    assert '差距明显' in profile.verdict(30)

# --- score interval -----------------------------------------------------------

def _frames_for(rounds):
    out = {}
    for number in rounds:
        rows = [[('t1', 'T', True, 0, 0, 0, 100),
                 ('t2', 'T', True, 100, 0, 0, 100),
                 ('c1', 'CT', True, 900, 0, 0, 100),
                 ('c2', 'CT', True, 950, 0, 0, 100)]]
        out[number] = [frame(1000 + i * 8, rows[0]) for i in range(20)]
    return out


def test_interval_brackets_the_point_estimate():
    frames = _frames_for(range(1, 11))
    result = profile.score_interval(match_with(), frames, iterations=200)
    assert result['score'] is not None
    assert result['low'] <= result['score'] <= result['high']
    assert result['rounds'] == 10
    assert result['method'] == 'bootstrap over rounds'


def test_interval_is_none_without_rounds():
    result = profile.score_interval(match_with(), {})
    assert result['score'] is None
    assert result['rounds'] == 0


def test_interval_is_deterministic_for_a_fixed_seed():
    frames = _frames_for(range(1, 6))
    first = profile.score_interval(match_with(), frames, iterations=100)
    second = profile.score_interval(match_with(), frames, iterations=100)
    assert first == second


def test_per_round_metrics_skip_empty_rounds():
    frames = _frames_for(range(1, 4))
    frames[9] = []
    rows = profile.per_round_metrics(match_with(), frames)
    assert len(rows) == 3
    assert all(row['moments'] > 0 for row in rows)
