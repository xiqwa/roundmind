"""Submit one local Demo to the private SSH analyzer and fetch verified caches."""
import argparse
import gzip
import hashlib
import json
import os
import re
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from collector.demo import SCHEMA_VERSION
from collector.replay import REPLAY_VERSION

REMOTE_ROOT = '/var/lib/roundmind-analyzer'
MAX_BYTES = 1024 ** 3
HOST_PATTERN = re.compile(
    r'(?:[A-Za-z_][A-Za-z0-9_.-]*@)?(?:[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?|\[[0-9A-Fa-f:]+\])')


def inspect_demo(path):
    if path.suffix.lower() != '.dem' or not path.is_file():
        raise ValueError('请选择 .dem 文件')
    size = path.stat().st_size
    if not 0 < size <= MAX_BYTES:
        raise ValueError('Demo 文件为空或超过 1 GiB')
    with path.open('rb') as stream:
        if stream.read(8) != b'PBDEMS2\0':
            raise ValueError('请选择有效的 CS2 .dem 文件')
        stream.seek(0)
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    return digest


class SSH:
    def __init__(self, host, identity, known_hosts):
        if not HOST_PATTERN.fullmatch(host):
            raise ValueError('SSH 地址格式无效')
        for path, label in ((identity, 'SSH 私钥'), (known_hosts, '服务器指纹记录')):
            if not path.is_file():
                raise ValueError(f'{label}不存在：{path}')
        self.host = host
        self.options = [
            '-i', str(identity), '-o', f'UserKnownHostsFile={known_hosts}',
            '-o', 'StrictHostKeyChecking=yes', '-o', 'BatchMode=yes',
            '-o', 'IdentitiesOnly=yes', '-o', 'ConnectTimeout=10',
        ]

    def command(self, command, *, check=True):
        return subprocess.run(
            ['ssh', *self.options, self.host, command], check=check,
            capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=30)

    def upload(self, source, destination):
        subprocess.run(
            ['scp', *self.options, str(source), f'{self.host}:{destination}'],
            check=True, timeout=300)

    def download(self, source, destination):
        subprocess.run(
            ['scp', *self.options, f'{self.host}:{source}', str(destination)],
            check=True, timeout=120)


def remote_status(ssh, digest, job):
    state = f'{REMOTE_ROOT}/state/{digest}.json'
    analysis = f'{REMOTE_ROOT}/cache/v{SCHEMA_VERSION}-{digest}.json.gz'
    replay = f'{REMOTE_ROOT}/cache/replay-v{REPLAY_VERSION}-{digest}.zip'
    failure = f'{REMOTE_ROOT}/failed/{job}.dem.error.txt'
    command = (
        f"if test -f '{state}' && test -f '{analysis}' && test -f '{replay}'; "
        f"then printf 'done\\n'; cat '{state}'; "
        f"elif test -f '{failure}'; then printf 'failed\\n'; cat '{failure}'; "
        "else printf 'pending\\n'; fi")
    lines = ssh.command(command).stdout.splitlines()
    status = lines[0] if lines else 'pending'
    return status, '\n'.join(lines[1:])


def submit(ssh, demo, digest):
    job = uuid.uuid4().hex
    status, _ = remote_status(ssh, digest, job)
    if status == 'done':
        return job
    temporary = f'{REMOTE_ROOT}/inbox/.{job}.part'
    target = f'{REMOTE_ROOT}/inbox/{job}.dem'
    try:
        ssh.upload(demo, temporary)
        ssh.command(
            f"chown roundmind:roundmind '{temporary}' && chmod 640 '{temporary}' "
            f"&& mv -- '{temporary}' '{target}'")
    except BaseException:
        ssh.command(f"rm -f -- '{temporary}'", check=False)
        raise
    return job


def wait(ssh, digest, job, timeout):
    deadline = time.monotonic() + timeout
    while True:
        status, detail = remote_status(ssh, digest, job)
        if status == 'done':
            result = json.loads(detail)
            if result.get('sha256') != digest or result.get('status') != 'done':
                raise RuntimeError('服务器结果摘要与本机 Demo 不一致')
            return result
        if status == 'failed':
            raise RuntimeError(f'服务器解析失败：{detail}')
        if time.monotonic() >= deadline:
            raise TimeoutError('等待服务器解析超时，任务会继续在服务器运行')
        time.sleep(3)


def validate_outputs(analysis, replay, digest):
    try:
        with gzip.open(analysis, 'rt', encoding='utf-8') as stream:
            match = json.load(stream)
    except (OSError, ValueError, EOFError) as error:
        raise ValueError('服务器分析缓存损坏') from error
    if match.get('schema_version') != SCHEMA_VERSION or not match.get('map'):
        raise ValueError('服务器分析缓存版本或地图无效')
    rounds = [rnd['number'] for rnd in match.get('rounds', ())]
    try:
        with ZipFile(replay) as archive:
            stored = sorted(int(Path(name).stem.removesuffix('.json')) for name in archive.namelist())
    except (BadZipFile, ValueError) as error:
        raise ValueError('服务器回放缓存损坏') from error
    if not rounds or stored != rounds:
        raise ValueError('服务器回放回合不完整')
    return {'id': digest, 'map': match['map'], 'rounds': len(rounds),
            'players': len(match.get('players', ()))}


def fetch(ssh, digest, output):
    output.mkdir(parents=True, exist_ok=True)
    analysis_name = f'v{SCHEMA_VERSION}-{digest}.json.gz'
    replay_name = f'replay-v{REPLAY_VERSION}-{digest}.zip'
    with tempfile.TemporaryDirectory(dir=output, prefix='.remote-') as temporary:
        directory = Path(temporary)
        analysis, replay = directory / analysis_name, directory / replay_name
        ssh.download(f'{REMOTE_ROOT}/cache/{analysis_name}', analysis)
        ssh.download(f'{REMOTE_ROOT}/cache/{replay_name}', replay)
        result = validate_outputs(analysis, replay, digest)
        os.replace(analysis, output / analysis_name)
        os.replace(replay, output / replay_name)
    return result


def main():
    parser = argparse.ArgumentParser(description='通过私人 SSH 解析一场 CS2 Demo')
    parser.add_argument('demo', type=Path)
    parser.add_argument('--host', required=True)
    parser.add_argument('--identity', type=Path, required=True)
    parser.add_argument('--known-hosts', type=Path, required=True)
    parser.add_argument('--output', type=Path, default=Path('data/analysis'))
    parser.add_argument('--timeout', type=int, default=300)
    args = parser.parse_args()
    try:
        digest = inspect_demo(args.demo)
        ssh = SSH(args.host, args.identity, args.known_hosts)
        job = submit(ssh, args.demo, digest)
        print(f'服务器任务 {job} · {digest}', flush=True)
        wait(ssh, digest, job, max(1, args.timeout))
        result = fetch(ssh, digest, args.output)
    except (ValueError, RuntimeError, TimeoutError, OSError, subprocess.SubprocessError,
            json.JSONDecodeError) as error:
        parser.error(str(error))
    print(f'已取回 {result["map"]} · {result["rounds"]} 回合 · {result["players"]} 名玩家')
    print(f'http://127.0.0.1:8766/?match={digest}')


if __name__ == '__main__':
    main()
