"""RoundMind Windows desktop entry point.

The analysis API only listens on an ephemeral loopback port.  The user sees a
native WebView window, not an external browser.
"""
from __future__ import annotations

import os
import logging
import argparse
import json
import socket
import sys
import threading
import time
from pathlib import Path


def resource_root() -> Path:
    bundle = getattr(sys, '_MEIPASS', None)
    return Path(bundle) if bundle else Path(__file__).resolve().parents[1]


def user_data_root() -> Path:
    base = Path(os.getenv('LOCALAPPDATA') or Path.home() / 'AppData' / 'Local')
    return base / 'RoundMind'


def configure_paths() -> Path:
    root = resource_root()
    data = user_data_root()
    cache = data / 'analysis'
    cache.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault('ROUNDMIND_CACHE', str(cache))
    os.environ.setdefault('ROUNDMIND_MAPS', str(root / 'data' / 'map-assets' / '2000939'))
    os.environ.setdefault('ROUNDMIND_GEOMETRY', str(root / 'data' / 'geometry-assets' / '2000939'))
    # Some embedded launchers omit this standard Windows variable. Polars uses
    # it while selecting the correct 64-bit runtime.
    if sys.maxsize > 2**32:
        os.environ.setdefault('PROCESSOR_ARCHITECTURE', 'AMD64')
    return data


def loopback_listener() -> socket.socket:
    """Bind the socket we will actually serve on.

    Picking a port and releasing it again before uvicorn binds leaves a window
    where another process can take it, and the window then shows a dead page.
    """
    listener = socket.socket()
    try:
        listener.bind(('127.0.0.1', 0))
        listener.listen(128)
    except OSError:
        listener.close()
        raise
    return listener


def free_loopback_port() -> int:
    with loopback_listener() as listener:
        return listener.getsockname()[1]


def wait_until_ready(port: int, timeout: float = 15) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(('127.0.0.1', port), timeout=.25):
                return
        except OSError:
            time.sleep(.05)
    raise RuntimeError('本地分析服务启动超时')


def packaged_smoke_test(demo: Path, output: Path) -> int:
    """Exercise the packaged parser and replay builder without opening a UI."""
    from collector.demo import parse_demo
    from collector.replay import build_replay, replay_rounds

    match = parse_demo(demo)
    replay = output.with_suffix('.replay.zip')
    build_replay(demo, match, replay)
    result = {'map': match['map'], 'rounds': len(match['rounds']), 'players': len(match['players']),
              'replay_rounds': replay_rounds(replay)}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False), encoding='utf-8')
    return 0


def main(argv=None) -> int:
    data = configure_paths()
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument('--smoke-demo', type=Path)
    parser.add_argument('--smoke-output', type=Path)
    args, _ = parser.parse_known_args(argv)
    if args.smoke_demo:
        if args.smoke_output is None:
            raise SystemExit('--smoke-output is required with --smoke-demo')
        from contextlib import redirect_stderr, redirect_stdout

        args.smoke_output.parent.mkdir(parents=True, exist_ok=True)
        with args.smoke_output.with_suffix('.log').open('w', encoding='utf-8') as log:
            with redirect_stdout(log), redirect_stderr(log):
                try:
                    return packaged_smoke_test(args.smoke_demo, args.smoke_output)
                except (KeyboardInterrupt, SystemExit):
                    raise
                except BaseException:
                    import traceback

                    traceback.print_exc()
                    return 1
    log_stream = (data / 'roundmind.log').open('a', encoding='utf-8', buffering=1)
    if sys.stdout is None:
        sys.stdout = log_stream
    if sys.stderr is None:
        sys.stderr = log_stream
    logging.basicConfig(stream=log_stream, level=logging.INFO,
                        format='%(asctime)s %(levelname)s %(name)s %(message)s')
    logging.info('RoundMind desktop starting; bundle=%s', resource_root())
    import uvicorn
    import webview
    from collector.analysis_web import app

    listener = loopback_listener()
    port = listener.getsockname()[1]
    config = uvicorn.Config(app, host='127.0.0.1', port=port, log_level='warning', access_log=False)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, kwargs={'sockets': [listener]},
                              name='roundmind-local-api', daemon=True)
    thread.start()
    try:
        wait_until_ready(port)
        window = webview.create_window(
            'RoundMind · CS2 Demo 分析', f'http://127.0.0.1:{port}/',
            width=1440, height=920, min_size=(960, 640), confirm_close=True,
        )
        webview.start(private_mode=False, storage_path=str(data / 'webview'), debug=False)
        return 0
    finally:
        server.should_exit = True
        thread.join(timeout=5)
        try:
            listener.close()
        except OSError:
            pass
        logging.info('RoundMind desktop stopped')
        log_stream.close()


if __name__ == '__main__':
    raise SystemExit(main())
