"""RoundMind Windows desktop entry point.

The analysis API only listens on an ephemeral loopback port.  The user sees a
native WebView window, not an external browser.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path


def resource_root() -> Path:
    bundle = getattr(sys, '_MEIPASS', None)
    return Path(bundle) if bundle else Path(__file__).resolve().parents[1]


def user_data_root() -> Path:
    if custom := os.getenv('ROUNDMIND_HOME'):
        return Path(custom).expanduser().resolve()
    base = Path(os.getenv('LOCALAPPDATA') or Path.home() / 'AppData' / 'Local')
    return base / 'RoundMind'


def configure_paths() -> Path:
    root = resource_root()
    data = user_data_root()
    if getattr(sys, 'frozen', False) and (Path(sys.executable).parent / 'portable.flag').is_file():
        portable = Path(sys.executable).parent / 'local-data'
        os.environ.setdefault('ROUNDMIND_HOME', str(portable))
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


def free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(('127.0.0.1', 0))
        return listener.getsockname()[1]


def wait_until_ready(port: int, timeout: float = 15, *,
                     thread: threading.Thread | None = None, check_http: bool = False) -> None:
    deadline = time.monotonic() + timeout
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({})) if check_http else None
    url = f'http://127.0.0.1:{port}/api/health'
    while time.monotonic() < deadline:
        if thread is not None and not thread.is_alive():
            raise RuntimeError(f'本地分析服务在端口 {port} 启动失败或提前退出')
        if opener is not None:
            try:
                with opener.open(url, timeout=0.35) as resp:
                    if resp.status == 200:
                        return
            except (OSError, urllib.error.URLError):
                time.sleep(0.05)
        else:
            try:
                with socket.create_connection(('127.0.0.1', port), timeout=0.25):
                    return
            except OSError:
                time.sleep(0.05)
    raise RuntimeError('本地分析服务启动超时')


def start_loopback_server(app, *, max_attempts: int = 3, timeout: float = 15):
    """Bind Uvicorn to an ephemeral loopback port with port-race fallback."""
    import uvicorn

    last_error: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        port = free_loopback_port()
        config = uvicorn.Config(app, host='127.0.0.1', port=port, log_level='warning', access_log=False)
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, name=f'roundmind-local-api-{attempt}', daemon=True)
        thread.start()
        try:
            wait_until_ready(port, timeout=timeout, thread=thread, check_http=True)
            return port, server, thread
        except RuntimeError as exc:
            last_error = exc
            server.should_exit = True
            thread.join(timeout=2)
            logging.warning('Loopback startup attempt %d on port %d failed: %s', attempt, port, exc)
    raise last_error or RuntimeError('无法绑定可用的本机回环端口')


def stop_loopback_server(server, thread: threading.Thread, timeout: float = 5) -> None:
    if server is None:
        return
    server.should_exit = True
    if thread is not None and thread.is_alive():
        thread.join(timeout=timeout)
        if thread.is_alive():
            server.force_exit = True
            thread.join(timeout=2)


def check_hidden_window(port: int, storage: Path) -> None:
    """Verify the native WebView runtime and the shipped UI in a disposable profile."""
    import webview

    window = webview.create_window('RoundMind', f'http://127.0.0.1:{port}/', hidden=True)
    result = []

    def check():
        try:
            if window.events.loaded.wait(25):
                result.append(window.evaluate_js(
                    "Boolean(document.querySelector('#import-form') && "
                    "document.querySelector('#replay-view') && typeof window.goTo === 'function')"))
        finally:
            window.destroy()

    webview.start(check, private_mode=True, storage_path=str(storage), debug=False)
    if result != [True]:
        raise RuntimeError('桌面窗口未能加载比赛中心或回放模块')


def packaged_smoke_test(demo: Path, output: Path, *, webview_check=False) -> int:
    """Exercise the packaged API, parser, optional native window and replay builder."""
    from collector.demo import parse_demo
    from collector.replay import build_replay, replay_rounds

    from collector.analysis_web import app
    port, server, thread = start_loopback_server(app)
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for path in ('/', '/assets/studio.css', '/api/health'):
            with opener.open(f'http://127.0.0.1:{port}{path}', timeout=10) as response:
                if response.status != 200 or not response.read():
                    raise RuntimeError(f'Missing application resource {path}')
        if webview_check:
            check_hidden_window(port, output.with_suffix('.webview'))
    finally:
        stop_loopback_server(server, thread)
    match = parse_demo(demo)
    replay = output.with_suffix('.replay.zip')
    build_replay(demo, match, replay)
    result = {'map': match['map'], 'rounds': len(match['rounds']), 'players': len(match['players']),
              'replay_rounds': replay_rounds(replay)}
    if webview_check:
        result['native_webview'] = True
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False), encoding='utf-8')
    return 0


def main(argv=None) -> int:
    data = configure_paths()
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument('--smoke-demo', type=Path)
    parser.add_argument('--smoke-output', type=Path)
    parser.add_argument('--smoke-webview', action='store_true')
    args, _ = parser.parse_known_args(argv)
    if args.smoke_demo:
        if args.smoke_output is None:
            raise SystemExit('--smoke-output is required with --smoke-demo')
        from contextlib import redirect_stderr, redirect_stdout

        args.smoke_output.parent.mkdir(parents=True, exist_ok=True)
        with args.smoke_output.with_suffix('.log').open('w', encoding='utf-8') as log:
            with redirect_stdout(log), redirect_stderr(log):
                try:
                    return packaged_smoke_test(args.smoke_demo, args.smoke_output, webview_check=args.smoke_webview)
                except (KeyboardInterrupt, SystemExit):
                    raise
                except BaseException:
                    import traceback

                    traceback.print_exc()
                    return 1
    log_stream = (data / 'roundmind.log').open('a', encoding='utf-8', buffering=1)
    redirected_stdout = sys.stdout is None
    redirected_stderr = sys.stderr is None
    if redirected_stdout:
        sys.stdout = log_stream
    if redirected_stderr:
        sys.stderr = log_stream
    handler = logging.StreamHandler(log_stream)
    handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(name)s %(message)s'))
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)
    root_logger.addHandler(handler)
    logging.info('RoundMind desktop starting; bundle=%s', resource_root())

    import webview
    from collector.analysis_web import app

    server = None
    thread = None
    try:
        port, server, thread = start_loopback_server(app)
        webview.create_window(
            'RoundMind · CS2 Demo 分析', f'http://127.0.0.1:{port}/',
            width=1440, height=920, min_size=(960, 640), confirm_close=True,
        )
        webview.start(private_mode=False, storage_path=str(data / 'webview'), debug=False)
        return 0
    finally:
        stop_loopback_server(server, thread, timeout=5)
        logging.info('RoundMind desktop stopped')
        root_logger.removeHandler(handler)
        handler.close()
        if redirected_stdout and sys.stdout is log_stream:
            sys.stdout = None
        if redirected_stderr and sys.stderr is log_stream:
            sys.stderr = None
        log_stream.close()


if __name__ == '__main__':
    raise SystemExit(main())
