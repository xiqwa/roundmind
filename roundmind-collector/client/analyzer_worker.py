"""Single-process local spool worker for full CS2 Demo analysis."""
import argparse
import gzip
import hashlib
import json
import os
import tempfile
import time
from pathlib import Path

from collector.demo import SCHEMA_VERSION, parse_demo
from collector.replay import REPLAY_VERSION, build_replay, replay_path, replay_rounds

MAX_BYTES = 1024 ** 3


def _unique_path(directory, name):
    candidate = directory / name
    if not candidate.exists():
        return candidate
    stem, suffix = Path(name).stem, Path(name).suffix
    for number in range(2, 10000):
        candidate = directory / f'{stem}-{number}{suffix}'
        if not candidate.exists():
            return candidate
    raise RuntimeError(f'无法为 {name} 创建归档文件名')


def _move(source, directory, name=None):
    directory.mkdir(parents=True, exist_ok=True)
    target = _unique_path(directory, name or source.name)
    os.replace(source, target)
    return target


def claim(root):
    working = root / 'working'
    working.mkdir(parents=True, exist_ok=True)
    recovered = sorted(working.glob('*.dem'))
    if recovered:
        return recovered[0]
    inbox = root / 'inbox'
    inbox.mkdir(parents=True, exist_ok=True)
    for source in sorted(inbox.glob('*.dem')):
        target = working / source.name
        try:
            os.replace(source, target)
        except (FileNotFoundError, FileExistsError):
            continue
        return target
    return None


def _write_analysis(cache, digest, match):
    cache.mkdir(parents=True, exist_ok=True)
    target = cache / f'v{SCHEMA_VERSION}-{digest}.json.gz'
    temporary = cache / f'.{target.name}.{os.getpid()}.tmp'
    try:
        with gzip.open(temporary, 'wt', encoding='utf-8') as stream:
            json.dump(match, stream, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def analyze_one(root, path):
    size = path.stat().st_size
    if not 0 < size <= MAX_BYTES:
        raise ValueError('Demo 文件为空或超过 1 GiB')
    with path.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    cache = root / 'cache'
    match = parse_demo(path)
    cache.mkdir(parents=True, exist_ok=True)
    checksums = {}
    with tempfile.TemporaryDirectory(dir=cache) as staging:
        directory = Path(staging)
        analysis = _write_analysis(directory, digest, match)
        replay = replay_path(directory, digest)
        build_replay(path, match, replay)
        expected = [rnd['number'] for rnd in match['rounds']]
        if not expected or replay_rounds(replay) != expected:
            raise RuntimeError('位置回放生成不完整')
        for file in (replay, analysis):
            with file.open('rb') as stream:
                checksums[file.name] = hashlib.file_digest(stream, 'sha256').hexdigest()
        for file in (replay, analysis):
            os.replace(file, cache / file.name)
    archive_name = f'{path.stem}-{digest[:12]}.dem'
    archive = _move(path, root / 'archive', archive_name)
    status = {
        'status': 'done', 'sha256': digest, 'source_name': path.name,
        'archive': archive.name, 'map': match['map'], 'rounds': len(match['rounds']),
        'schema_version': SCHEMA_VERSION, 'replay_version': REPLAY_VERSION, 'checksums': checksums,
        'players': len(match['players']), 'bytes': size, 'finished_at': int(time.time()),
    }
    state = root / 'state'
    state.mkdir(parents=True, exist_ok=True)
    temporary = state / f'.{digest}.tmp'
    temporary.write_text(
        json.dumps(status, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    os.replace(temporary, state / f'{digest}.json')
    return status


def fail(root, path, error):
    target = _move(path, root / 'failed')
    message = f'{type(error).__name__}: {error}'[:4000]
    target.with_suffix(target.suffix + '.error.txt').write_text(message, encoding='utf-8')
    return message


def work(root, once=False, interval=5):
    root.mkdir(parents=True, exist_ok=True)
    while True:
        path = claim(root)
        if path is None:
            if once:
                return 0
            time.sleep(max(1, interval))
            continue
        try:
            result = analyze_one(root, path)
            print(json.dumps(result, ensure_ascii=False), flush=True)
        except BaseException as error:
            if isinstance(error, (KeyboardInterrupt, SystemExit)):
                raise
            print(json.dumps({'status': 'failed', 'file': path.name,
                              'error': fail(root, path, error)}, ensure_ascii=False), flush=True)
        if once:
            return 0


def main():
    parser = argparse.ArgumentParser(description='RoundMind 单任务 Demo 解析器')
    parser.add_argument('--root', type=Path, default=Path('/var/lib/roundmind-analyzer'))
    parser.add_argument('--once', action='store_true')
    parser.add_argument('--interval', type=int, default=5)
    args = parser.parse_args()
    raise SystemExit(work(args.root, args.once, args.interval))


if __name__ == '__main__':
    main()
