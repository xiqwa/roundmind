"""Browser launcher and loopback-only HTTP adapter for RoundMind Studio.

The desktop build serves only a manifest of viewer assets. The last successful
import leaves a memory-only observation index, never the original demo or name.
"""
from __future__ import annotations

import argparse
import contextlib
import gzip
import io
import json
import multiprocessing
import os
import shutil
import sys
import tempfile
import threading
import time
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from studio_observe import MAX_QUERY, ObservationError, ObservationStore

FROZEN = getattr(sys, 'frozen', False)
HOME = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parents[1]
WEB = HOME / ('studio' if FROZEN else 'RoundMind-Inferno')
HOST = '127.0.0.1'
MAX_DEMO = 2 * 1024**3
MIMES = {
    '.glb': 'model/gltf-binary', '.mp4': 'video/mp4',
    '.html': 'text/html; charset=utf-8', '.mjs': 'text/javascript; charset=utf-8',
    '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8',
    '.gz': 'application/json; charset=utf-8', '.mesh': 'application/octet-stream',
    '.ico': 'image/x-icon', '.svg': 'image/svg+xml', '.woff2': 'font/woff2',
    '.png': 'image/png', '.webp': 'image/webp', '.jpg': 'image/jpeg',
}


def web_files(root=WEB):
    """A positive list, shared with the packaging script. Never join a URL to disk."""
    paths = ('studio.html', 'studio*.mjs', 'studio*.css', 'studio*.js', 'studio*.svg',
             'sandbox*.mjs', 'sandbox*.css', 'training*.mjs', 'training*.css',
             'pov-effects.mjs', 'collision.mjs', 'smoke.mjs',
             'vendor/three*.js', 'assets/studio.json.gz', 'assets/pro.json.gz', 'assets/de_*.mesh',
             'assets/roundmind.ico', 'assets/studio*.woff2', 'assets/studio*.png',
             'assets/studio-rm16.glb','assets/studio-opener.mp4','assets/studio-opener.jpg','assets/studio-surprise.mp4')
    return {'/' + p.relative_to(root).as_posix(): p
            for glob in paths for p in root.glob(glob)
            if p.is_file() and p.resolve().is_relative_to(root.resolve())}


class UserError(Exception):
    pass


def import_demo(stream, length, observations=None):
    """Stream the original bytes to private scratch storage next to the app."""
    if length < 16 or stream.read(8) != b'PBDEMS2\0':
        raise UserError('请使用已解压的 CS2 .dem 文件。')
    scratch = HOME if FROZEN else HOME.parent / 'tmp'
    scratch.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='rm-import-', dir=scratch) as folder:
        path = Path(folder) / 'match.dem'
        with path.open('wb') as target:
            target.write(b'PBDEMS2\0')
            remaining = length - 8
            while remaining:
                chunk = stream.read(min(remaining, 1024 * 1024))
                if not chunk:
                    raise UserError('文件传输中断，请重新选择录像。')
                target.write(chunk)
                remaining -= len(chunk)
        # Heavy numerical libraries should not delay the built-in sample.
        from studio_build import build_data
        try:
            data = build_data(path)
        except ValueError as exc:
            raise UserError('请选用完整的 Mirage、Inferno、Dust II 或 Nuke 比赛录像。') from exc
    result = io.BytesIO()
    # Emit compressed data without an extra full-size encoded copy.
    with gzip.GzipFile(fileobj=result, mode='wb', compresslevel=2, mtime=0) as compressed:
        with io.TextIOWrapper(compressed, encoding='utf-8') as text:
            json.dump(data, text, allow_nan=False, ensure_ascii=False, separators=(',', ':'))
    payload = result.getvalue()
    if observations is not None:
        observations.remember(data)
    return payload


class Studio(ThreadingHTTPServer):
    request_queue_size = 32
    allow_reuse_address = False

    def __init__(self, port, idle=None, verbose=False):
        super().__init__((HOST, port), Handler)
        self.timeout = 1
        self.idle = idle
        self.verbose = verbose
        self.last_access = time.monotonic()
        self.heartbeat = False
        self.busy = threading.Lock()
        self.sources = web_files()
        self.observations = ObservationStore(self.sources)
        self.hosts = {f'{name}:{self.server_port}' for name in (HOST, 'localhost')}

    def run(self):
        while True:
            self.handle_request()
            ttl = self.idle if self.idle is not None else (300 if self.heartbeat else 3600)
            if ttl and time.monotonic() - self.last_access > ttl and not self.busy.locked():
                return


class Handler(BaseHTTPRequestHandler):
    server_version = 'RoundMind'
    sys_version = ''
    timeout = 90

    def log_message(self, *args):
        pass

    def _header(self, code, mime, length, encoded=False):
        self.send_response(code)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(length))
        if encoded:
            self.send_header('Content-Encoding', 'gzip')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()

    def _reply(self, code, message='', *, payload=None):
        encoded = payload is not None
        if payload is None:
            payload = json.dumps({'error': message}, ensure_ascii=False).encode() if message else b''
        self._header(code, MIMES['.gz'], len(payload), encoded)
        if self.command != 'HEAD' and payload:
            self.wfile.write(payload)

    def _reject_small_post(self, code, message):
        # Windows may reset a loopback connection with an unread request
        # body before a client receives the error. Never drain an upload.
        if self.command == 'POST' and self.path == '/api/observation':
            with contextlib.suppress(ValueError, OSError):
                length = int(self.headers.get('Content-Length', '0'))
                if 0 < length <= 2 * MAX_QUERY:
                    self.connection.settimeout(1.5)
                    self.rfile.read(length)
        return self._reply(code, message)

    def _local(self, write=False):
        host = self.headers.get('Host', '').lower()
        origin = self.headers.get('Origin')
        if (host not in self.server.hosts or (origin and origin != f'http://{host}')
                or (write and self.headers.get('Sec-Fetch-Site') not in (None, 'same-origin'))):
            self._reject_small_post(403, '仅限本机页面使用。')
            return False
        self.server.last_access = time.monotonic()
        return True

    def do_GET(self):
        if not self._local():
            return
        resource = urlsplit(self.path).path
        if resource == '/alive':
            self.server.heartbeat = True
            return self._reply(204)
        if resource == '/':
            resource = '/studio.html'
        if resource == '/favicon.ico':
            resource = '/assets/roundmind.ico'
            if resource not in self.server.sources:
                return self._reply(204)
        path = self.server.sources.get(resource)
        if not path or not path.is_file():
            return self._reply(404, '没有这份资源。')
        with path.open('rb') as src:
            self._header(200, MIMES[path.suffix], os.fstat(src.fileno()).st_size, path.suffix == '.gz')
            if self.command != 'HEAD':
                with contextlib.suppress(ConnectionError):
                    shutil.copyfileobj(src, self.wfile, 256 * 1024)

    do_HEAD = do_GET

    def _observation(self):
        if self.headers.get_content_type() != 'application/json':
            return self._reject_small_post(415, '请使用 application/json。')
        try:
            size = int(self.headers['Content-Length'])
        except (TypeError, ValueError):
            return self._reply(411, '未提供请求大小。')
        if not 0 <= size <= MAX_QUERY:
            return self._reject_small_post(413, '观测请求过大。')
        try:
            result = self.server.observations.query(self.rfile.read(size))
        except ObservationError as exc:
            return self._reply(exc.code, str(exc))
        payload = json.dumps(result, ensure_ascii=False, allow_nan=False).encode('utf-8')
        self._header(200, MIMES['.gz'], len(payload))
        with contextlib.suppress(ConnectionError):
            self.wfile.write(payload)

    def do_POST(self):
        if not self._local(write=True):
            return
        if self.path == '/api/observation':
            return self._observation()
        if self.path != '/import':
            return self._reply(404, '没有此接口。')
        try:
            size = int(self.headers['Content-Length'])
        except (TypeError, ValueError):
            return self._reply(411, '未提供文件大小。')
        if not 0 < size <= MAX_DEMO:
            return self._reply(413, '请选择大小在 2 GiB 以内的非空 .dem 文件。')
        if not self.server.busy.acquire(blocking=False):
            return self._reply(409, '正在分析另一份录像，请稍后再试。')
        try:
            try:
                result = import_demo(self.rfile, size, self.server.observations)
            except (SystemExit, KeyboardInterrupt):
                raise
            except BaseException as exc:  # PyO3 PanicException is not an Exception subclass.
                if self.server.verbose and sys.stderr:
                    traceback.print_exc()
                if isinstance(exc, UserError):
                    return self._reply(422, str(exc))
                if isinstance(exc, OSError):
                    return self._reply(500, '请将程序放到可写入的目录，并检查磁盘空间。')
                return self._reply(422, '解析失败，请检查 CS2 录像版本与文件完整性。')
            with contextlib.suppress(ConnectionError):
                self._reply(200, payload=result)
        finally:
            self.server.last_access = time.monotonic()
            self.server.busy.release()


def main():
    parser = argparse.ArgumentParser(description='RoundMind · 本地录像复盘')
    parser.add_argument('--no-browser', action='store_true')
    parser.add_argument('--port', type=int, help='local HTTP port, 0 = automatic')
    parser.add_argument('--idle', type=int, help='idle shutdown in seconds, 0 = disabled')
    args = parser.parse_args()
    try:
        http = Studio(args.port if args.port is not None else 17319, args.idle, args.no_browser)
    except OSError:
        if args.port is not None:
            raise
        http = Studio(0, args.idle, args.no_browser)
    with http:
        url = f'http://{HOST}:{http.server_port}/'
        if sys.stdout:
            print(url, flush=True)
        if not args.no_browser:
            if sys.platform == 'win32':
                os.startfile(url+'#reel')
            else:
                webbrowser.open(url+'#reel')
        http.run()


if __name__ == '__main__':
    multiprocessing.freeze_support()
    main()
