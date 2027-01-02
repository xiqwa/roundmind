"""Smoke-test the actual packaged app and compare source and frozen imports."""
import argparse
import gzip
import http.client
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

BASE = Path(__file__).resolve().parent
APP = BASE.parents[1]
RAW = APP / 'demos/test_demo.dem'
SRC = APP / 'roundmind-collector'
DIST = BASE / 'dist/RoundMind'


def run(args):
    port = 0
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
    binary = [str(DIST / 'RoundMind.exe')] if args.frozen else [sys.executable, '-B', str(SRC / 'studio_server.py')]
    binary += ['--no-browser', '--port', str(port), '--idle', '2']
    with subprocess.Popen(binary, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)) as proc:
        def request(path, expected=200, body=None, headers=None):
            conn = http.client.HTTPConnection('127.0.0.1', port, timeout=150)
            try:
                conn.request('POST' if body is not None else 'GET', path, body, headers or {})
                response = conn.getresponse()
                content = response.read()
                assert response.status == expected, (path, expected, response.status, content[:100])
                if response.getheader('Content-Encoding') == 'gzip':
                    content = gzip.decompress(content)
                return content, response.getheader('Content-Type')
            finally:
                conn.close()
        try:
            deadline = time.monotonic() + 15
            while True:
                try:
                    request('/alive', 204)
                    break
                except ConnectionRefusedError:
                    if proc.poll() is not None or time.monotonic() > deadline:
                        raise
                    time.sleep(.07)
            print('App ready', proc.pid, port, flush=True)
            check = [
                ('/vendor/three.module.min.js', 'text/javascript'),
                ('/assets/de_mirage.mesh', 'application/octet-stream'),
                ('/assets/de_inferno.mesh', 'application/octet-stream'),
                ('/assets/de_dust2.mesh', 'application/octet-stream'),
                ('/assets/de_nuke.mesh', 'application/octet-stream'),
                ('/sandbox.mjs', 'text/javascript'),
            ]
            check += [('/training.mjs', 'text/javascript'), ('/training.css', 'text/css'),
                      ('/assets/studio.json.gz', 'application/json'),
                      ('/assets/pro.json.gz', 'application/json')]
            if not args.partial:
                check += [('/', 'text/html'), ('/studio.html', 'text/html'),
                          ('/studio.mjs', 'text/javascript'), ('/studio-core.mjs', 'text/javascript'),
                          ('/studio.css', 'text/css'), ('/studio-optics.mjs', 'text/javascript'),
                          ('/studio-mark.svg', 'image/svg+xml')]
            sample = None
            for path, mime in check:
                body, ctype = request(path)
                assert ctype.startswith(mime) and body, (path, mime, ctype)
                if mime == 'application/json':
                    info = json.loads(body)
                    if path == '/assets/studio.json.gz':
                        sample = info
                    print(path, len(body), list(info), len(info.get('rounds', [])), flush=True)
            print('Viewer resources ok', len(check), flush=True)
            # Invalid format must return a visible error without attempting playback.
            error = json.loads(request('/import', 422, b'wrong format' * 16)[0])
            assert error.get('error')
            print('Format error reported:', error['error'], flush=True)
            start = time.monotonic()
            with RAW.open('rb') as stream:
                blob, ctype = request('/import', 200, stream, {'Content-Length': str(RAW.stat().st_size),
                                      'Content-Type': 'application/octet-stream',
                                      'Origin': 'http://127.0.0.1:%d' % port})
            assert ctype.startswith('application/json')
            record = json.loads(blob)
            print('Real .dem parsed', round(time.monotonic() - start, 2), 's', len(blob), list(record),
                  len(record.get('rounds', [])), flush=True)
            assert record and not list((DIST if args.frozen else BASE / 'tmp').glob('rm-import-*'))
            if sample is not None:
                assert record.keys() == sample.keys(), (list(record), list(sample))
                differences = [key for key in record if sample[key] != record[key]]
                print('Sample-vs-live keys differing:', differences, flush=True)
                assert record['source'] == 'local' and sample['source'] == 'sample'
                assert record['map'] == 'de_mirage' and len(record['rounds']) == 9
                assert set(differences) <= {'source', 'names', 'training'}
                aliases = {v: sample['names'][k] for k,v in record['names'].items()}
                def alias(data):
                    if isinstance(data, dict):
                        return {k:alias(v) for k,v in data.items()}
                    if isinstance(data, list):
                        return [alias(v) for v in data]
                    return aliases.get(data, data) if isinstance(data, str) else data
                assert alias(record['training']) == sample['training']
                print('All replay frames and training events match after anonymization.', flush=True)
            request('/alive', 204)
            assert proc.wait(timeout=8) == 0
            print('Automatic exit OK', flush=True)
        finally:
            if proc.poll() is None:
                proc.terminate()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--frozen', action='store_true')
    parser.add_argument('--partial', action='store_true')
    run(parser.parse_args())
