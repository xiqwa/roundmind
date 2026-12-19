import socket
from pathlib import Path

import pytest

from collector import desktop


def test_desktop_paths_are_private_and_bundled(monkeypatch, tmp_path):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    for name in ('ROUNDMIND_CACHE', 'ROUNDMIND_MAPS', 'ROUNDMIND_GEOMETRY'):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv('PROCESSOR_ARCHITECTURE', raising=False)
    data = desktop.configure_paths()
    assert data == tmp_path / 'RoundMind'
    assert Path(desktop.os.environ['ROUNDMIND_CACHE']) == data / 'analysis'
    assert Path(desktop.os.environ['ROUNDMIND_MAPS']).name == '2000939'
    assert Path(desktop.os.environ['ROUNDMIND_GEOMETRY']).name == '2000939'
    assert desktop.os.environ['PROCESSOR_ARCHITECTURE'] == 'AMD64'


def test_desktop_uses_an_ephemeral_loopback_port():
    port = desktop.free_loopback_port()
    assert 0 < port < 65536


def test_loopback_listener_already_holds_the_port_it_reports():
    listener = desktop.loopback_listener()
    try:
        port = listener.getsockname()[1]
        assert 0 < port < 65536
        # The port must be taken already, so nothing can claim it between picking
        # and binding, which used to leave the window showing a dead page.
        with pytest.raises(OSError):
            with socket.socket() as rival:
                rival.bind(('127.0.0.1', port))
    finally:
        listener.close()


def test_packaged_smoke_test_reports_parser_and_replay(monkeypatch, tmp_path):
    match = {'map': 'de_inferno', 'rounds': [{'number': 1}], 'players': [{'id': '1'}]}
    monkeypatch.setattr('collector.demo.parse_demo', lambda path: match)
    monkeypatch.setattr('collector.replay.build_replay',
                        lambda demo, parsed, replay: replay.write_bytes(b'zip'))
    monkeypatch.setattr('collector.replay.replay_rounds', lambda replay: [1])
    output = tmp_path / 'smoke.json'
    assert desktop.packaged_smoke_test(tmp_path / 'demo.dem', output) == 0
    assert desktop.json.loads(output.read_text(encoding='utf-8')) == {
        'map': 'de_inferno', 'rounds': 1, 'players': 1, 'replay_rounds': [1]}
