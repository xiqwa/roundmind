"""Add profile tests and the profile API route."""
import pathlib

root = pathlib.Path(__file__).resolve().parents[1]

# --- tests -----------------------------------------------------------------
tests = root / 'tests' / 'test_profile.py'
tests.write_text('''"""Tests for the pro-similarity profile."""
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
    result = profile.similarity(dict(profile.PRO_BASELINE, moments=500))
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
''', encoding='utf-8')
print('tests/test_profile.py written')

# --- API route -------------------------------------------------------------
p = root / 'collector' / 'analysis_web.py'
s = p.read_text(encoding='utf-8')
anchor = "@app.get('/api/analysis/{digest}/insight')"
route = '''@app.get('/api/analysis/{digest}/profile')
def pro_similarity(digest: str):
    """Behaviour profile for one match, scored against the pro baseline."""
    match = load_match(digest)
    frames = {}
    try:
        with ZipFile(readable_replay_path(CACHE, digest)) as archive:
            for entry in archive.namelist():
                if entry.endswith('.json.gz'):
                    frames[int(entry.split('.')[0])] = json.loads(
                        gzip.decompress(archive.read(entry)))['frames']
    except (FileNotFoundError, BadZipFile) as exc:
        raise HTTPException(404, '没有回放缓存，请重新导入原 Demo') from exc
    from .profile import moment_metrics, similarity, verdict
    metrics = moment_metrics(match, frames)
    result = similarity(metrics)
    return {**result, 'metrics': metrics, 'verdict': verdict(result['score'])}


''' + anchor
assert s.count(anchor) == 1
s = s.replace(anchor, route)
p.write_text(s, encoding='utf-8')
print('profile route added')
