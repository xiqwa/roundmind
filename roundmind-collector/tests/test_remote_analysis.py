import gzip
import hashlib
import json
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from client import remote_analysis
from collector.demo import SCHEMA_VERSION


def test_inspect_demo_checks_header_and_hash(tmp_path):
    demo = tmp_path / 'match.dem'
    body = b'PBDEMS2\0' + b'fixture'
    demo.write_bytes(body)
    assert remote_analysis.inspect_demo(demo) == hashlib.sha256(body).hexdigest()
    demo.write_bytes(b'not a demo')
    with pytest.raises(ValueError, match='有效'):
        remote_analysis.inspect_demo(demo)


def test_validate_complete_outputs(tmp_path):
    digest = '1' * 64
    analysis = tmp_path / 'analysis.json.gz'
    replay = tmp_path / 'replay.zip'
    match = {'schema_version': SCHEMA_VERSION, 'map': 'de_mirage',
             'players': [{'id': str(i)} for i in range(10)],
             'rounds': [{'number': 1}, {'number': 2}]}
    with gzip.open(analysis, 'wt', encoding='utf-8') as stream:
        json.dump(match, stream)
    with ZipFile(replay, 'w') as archive:
        for number in (1, 2):
            archive.writestr(f'{number}.json.gz', gzip.compress(json.dumps(
                {'round': number, 'frames': [[100, []]]}).encode()))
    assert remote_analysis.validate_outputs(analysis, replay, digest) == {
        'id': digest, 'map': 'de_mirage', 'rounds': 2, 'players': 10}
    match['c4'] = [{'round': 2, 'tick': 101}]
    with gzip.open(analysis, 'wt', encoding='utf-8') as stream:
        json.dump(match, stream)
    with pytest.raises(ValueError, match='关键事件 tick'):
        remote_analysis.validate_outputs(analysis, replay, digest)
    with ZipFile(replay, 'w') as archive:
        archive.writestr('1.json.gz', b'one')
    with pytest.raises(ValueError, match='不完整'):
        remote_analysis.validate_outputs(analysis, replay, digest)


def test_host_and_key_validation(tmp_path):
    identity, known = tmp_path / 'identity', tmp_path / 'known'
    identity.write_text('test', encoding='utf-8')
    known.write_text('test', encoding='utf-8')
    remote_analysis.SSH('root@8.163.65.88', identity, known)
    with pytest.raises(ValueError, match='地址'):
        remote_analysis.SSH('-oProxyCommand=bad', identity, known)


def test_done_status_requires_both_remote_cache_files():
    class FakeSSH:
        command_text = None

        def command(self, command):
            self.command_text = command
            return SimpleNamespace(stdout='pending\n')

    ssh = FakeSSH()
    digest = 'a' * 64
    assert remote_analysis.remote_status(ssh, digest, 'job') == ('pending', '')
    assert f'v{SCHEMA_VERSION}-{digest}.json.gz' in ssh.command_text
    assert f'replay-v{remote_analysis.REPLAY_VERSION}-{digest}.zip' in ssh.command_text


def test_failed_download_keeps_existing_cache(tmp_path):
    digest = 'b' * 64
    name = f'v{SCHEMA_VERSION}-{digest}.json.gz'
    previous = tmp_path / name
    previous.write_bytes(b'previous')

    class BrokenSSH:
        def download(self, source, destination):
            if destination.suffix == '.zip':
                raise OSError('interrupted')
            destination.write_bytes(b'incomplete')

    with pytest.raises(OSError, match='interrupted'):
        remote_analysis.fetch(BrokenSSH(), digest, tmp_path)
    assert previous.read_bytes() == b'previous'
    assert list(tmp_path.iterdir()) == [previous]


def test_completed_incompatible_job_fails_without_wait(monkeypatch):
    monkeypatch.setattr(remote_analysis, 'remote_status', lambda *args:
                        ('other_version', json.dumps({'source_name': 'sample.dem'})))
    with pytest.raises(RuntimeError, match='版本'):
        remote_analysis.wait(None, 'a' * 64, 'sample', 100)


def test_publish_failure_restores_previous_pair(monkeypatch, tmp_path):
    digest = 'a' * 64
    analysis = tmp_path / f'v{SCHEMA_VERSION}-{digest}.json.gz'
    replay = tmp_path / f'replay-v{remote_analysis.REPLAY_VERSION}-{digest}.zip'
    for file in (analysis, replay):
        file.write_bytes(b'old')
    ssh = SimpleNamespace(download=lambda source, destination: destination.write_bytes(b'new'))
    monkeypatch.setattr(remote_analysis, 'validate_outputs', lambda *args: {})
    replace = remote_analysis.os.replace
    def fail_analysis(source, target):
        if target == analysis:
            raise OSError('locked')
        replace(source, target)
    monkeypatch.setattr(remote_analysis.os, 'replace', fail_analysis)
    with pytest.raises(OSError, match='locked'):
        remote_analysis.fetch(ssh, digest, tmp_path)
    assert analysis.read_bytes() == replay.read_bytes() == b'old'
    with pytest.raises(ValueError, match='校验'):
        remote_analysis.fetch(ssh, digest, tmp_path, {'checksums': {}})
