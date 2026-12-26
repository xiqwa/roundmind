import json
from unittest.mock import patch

from client import analyzer_worker


def match():
    return {'map': 'de_inferno', 'players': [{'id': '1'}, {'id': '2'}],
            'rounds': [{'number': 1}], 'kills': [], 'damage': [], 'shots': []}


def test_success_preserves_demo_and_writes_atomic_outputs(tmp_path):
    root = tmp_path / 'spool'
    inbox = root / 'inbox'
    inbox.mkdir(parents=True)
    demo = inbox / 'match.dem'
    demo.write_bytes(b'PBDEMS2\0fixture')

    def replay(source, parsed, destination):
        destination.write_bytes(b'replay')

    with (
        patch.object(analyzer_worker, 'parse_demo', return_value=match()),
        patch.object(analyzer_worker, 'build_replay', side_effect=replay),
        patch.object(analyzer_worker, 'replay_rounds', return_value=[1]),
    ):
        assert analyzer_worker.work(root, once=True) == 0

    archive = next((root / 'archive').glob('match-*.dem'))
    assert archive.read_bytes() == b'PBDEMS2\0fixture'
    state = json.loads(next((root / 'state').glob('*.json')).read_text(encoding='utf-8'))
    assert state['status'] == 'done' and state['map'] == 'de_inferno' and state['rounds'] == 1
    assert len(list((root / 'cache').glob('v*-*.json.gz'))) == 1
    assert len(list((root / 'cache').glob('replay-v*-*.zip'))) == 1
    assert not list((root / 'working').glob('*'))


def test_failure_keeps_input_and_removes_partial_cache(tmp_path):
    root = tmp_path / 'spool'
    inbox = root / 'inbox'
    inbox.mkdir(parents=True)
    (inbox / 'broken.dem').write_bytes(b'PBDEMS2\0fixture')

    def replay(source, parsed, destination):
        destination.write_bytes(b'partial')

    with (
        patch.object(analyzer_worker, 'parse_demo', return_value=match()),
        patch.object(analyzer_worker, 'build_replay', side_effect=replay),
        patch.object(analyzer_worker, 'replay_rounds', return_value=None),
    ):
        assert analyzer_worker.work(root, once=True) == 0

    failed = root / 'failed' / 'broken.dem'
    assert failed.is_file()
    assert failed.with_suffix('.dem.error.txt').read_text(encoding='utf-8')
    assert not list((root / 'cache').glob('*'))


def test_existing_work_is_recovered_before_new_inbox_file(tmp_path):
    root = tmp_path / 'spool'
    (root / 'working').mkdir(parents=True)
    (root / 'inbox').mkdir(parents=True)
    recovered = root / 'working' / 'old.dem'
    recovered.write_bytes(b'old')
    (root / 'inbox' / 'new.dem').write_bytes(b'new')
    assert analyzer_worker.claim(root) == recovered
