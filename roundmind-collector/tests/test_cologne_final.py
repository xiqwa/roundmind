import hashlib
import json
import os
from collections import Counter
from pathlib import Path

import pytest

from collector import analysis_web, professional
from collector.combat import identify_teams
from collector.demo import parse_demo, summarize
from collector.replay import read_frames, replay_path, replay_rounds

# Hand-reviewed numbers for the three Cologne maps. Refreshing this file is an
# explicit act: ROUNDMIND_BASELINE_WRITE=1 ... pytest tests/test_cologne_final.py
BASELINE = Path(__file__).with_name('cologne-baseline.json')


def read_baseline():
    if not BASELINE.is_file():
        return {'maps': {}}
    return json.loads(BASELINE.read_text(encoding='utf-8'))


def write_baseline(baseline, map_name, observed):
    baseline.setdefault('maps', {})[map_name] = observed
    BASELINE.write_text(json.dumps(baseline, ensure_ascii=False, indent=2, sort_keys=True) + '\n',
                        encoding='utf-8')


@pytest.mark.skipif(not os.getenv('ROUNDMIND_TEST_COLOGNE'), reason='set path to Cologne final demos')
@pytest.mark.parametrize(('number', 'map_name'), [(1, 'mirage'), (2, 'anubis'), (3, 'inferno')])
def test_cologne_final_source_tv_rounds(number, map_name, monkeypatch, tmp_path):
    cache = tmp_path / 'analysis'
    cache.mkdir()
    monkeypatch.setattr(analysis_web, 'CACHE', cache)
    demo = Path(os.environ['ROUNDMIND_TEST_COLOGNE']) / f'furia-vs-falcons-m{number}-{map_name}.dem'
    with demo.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    match, cached = analysis_web.analyze(demo, digest)
    assert not cached
    assert match['map'] == f'de_{map_name}' and len(match['players']) == 10
    assert len(match['rounds']) == 21
    _, _, identities = identify_teams(match['rounds'])
    score = Counter(identities[rnd['number']][rnd['winner_side']] for rnd in match['rounds'])
    assert sorted(score.values()) == [8, 13]
    archive = replay_path(cache, digest)
    assert replay_rounds(archive) == list(range(1, 22))
    kill = next(event for event in match['kills'] if event['round'] == 12 and event['enemy'])
    frame = read_frames(archive, {12: {kill['tick']}})[12][kill['tick']]
    assert len(frame) == 10
    kills = sum(row['kills'] for row in summarize(match))
    assert kills == sum(event['enemy'] and bool(event['actor_id']) for event in match['kills'])
    throws = sum(event['action'] == 'throw' for event in match['utility'])
    assert throws and any(event['action'] == 'bomb_planted' for event in match['c4'])

    observed = {'sha256': digest, 'rounds': len(match['rounds']), 'score': sorted(score.values()),
                'kills': kills, 'throws': throws, 'c4': len(match['c4']), 'tick': kill['tick']}
    baseline = read_baseline()
    recorded = baseline.get('maps', {}).get(map_name)
    if recorded is None:
        if not os.getenv('ROUNDMIND_BASELINE_WRITE'):
            pytest.fail(f'no {map_name} entry in {BASELINE.name}; observed {observed}. '
                        'Rerun with ROUNDMIND_BASELINE_WRITE=1 once the numbers are reviewed.')
    else:
        assert observed == recorded, (
            f'{map_name} drifted from {BASELINE.name}: observed {observed} != baseline {recorded}')
    if os.getenv('ROUNDMIND_BASELINE_WRITE'):
        write_baseline(baseline, map_name, observed)

    print(f'{map_name}: {digest} / {observed["rounds"]} rounds / {kills} kills / {throws} throws / '
          f'{len(match["c4"])} C4 events / R12 kill {kill["id"]}, sample tick {kill["tick"]}')

    if map_name != 'inferno' or not os.getenv('ROUNDMIND_TEST_INFERNO'):
        return
    # Exercise retrieval in an ephemeral index with no asserted ranking or rights metadata.
    _, lineups, _ = identify_teams(match['rounds'])
    manifest = {'sha256': digest, 'source_match_id': 'local-test', 'map': match['map'],
                'played_on': None, 'match_url': None,
                'teams': [{'name': key, 'score': score[key], 'rank': None, 'players': sorted(players)}
                          for key, players in lineups.items()]}
    db = tmp_path / 'sample.sqlite3'
    available = replay_rounds(archive)
    assert professional._index_match(db, manifest, match, available) > 0
    reference = Path(os.environ['ROUNDMIND_TEST_INFERNO'])
    with reference.open('rb') as stream:
        other_digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    assert digest != other_digest
    query = parse_demo(reference)
    retrieved = {}
    for event in query['kills']:
        result = professional.compare(db, other_digest, query, event, available=lambda _: available)
        for scene in result['scenes']:
            assert scene['digest'] == digest and scene['rank_weight'] == 1
            retrieved[scene['kill_id']] = scene
    assert retrieved
    wanted = {}
    for scene in retrieved.values():
        wanted.setdefault(scene['round'], set()).add(scene['tick'])
    frames = read_frames(archive, wanted)
    for event in match['kills']:
        if event['id'] in retrieved:
            scene = retrieved[event['id']]
            assert (scene['round'], scene['tick'], scene['player_id']) == (
                event['round'], event['tick'], event['actor_id'])
            assert scene['tick'] in frames[scene['round']]
    print(f'Inferno: {len(retrieved)} distinct final scenes verified against original ticks')
