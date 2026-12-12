import argparse
import functools
import http.server
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from threading import Lock
from urllib.parse import unquote, urlsplit
import webbrowser


ROOT = Path(__file__).resolve().parent
PUBLIC = {
    "/", "/Inferno.html", "/assets/Inferno.rmin", "/assets/demo-sample.json.gz", "/assets/inferno-radar.png",
}
DEMO_LIMIT = 2 * 1024 ** 3
DEFAULT_PORT = 8777
# 深链录像：/replays/<slug>.json.gz 对应 assets/replays/<slug>.json.gz，slug 只允许小写字母、数字和连字符。
REPLAY_PATH = re.compile(r"/replays/([a-z0-9-]{1,80})\.json\.gz")
PARSE_LOCK = Lock()


def parser_python():
    candidates = [
        ROOT / ".venv" / "Scripts" / "python.exe",
        ROOT.parent / "roundmind-collector" / ".venv-desktop" / "Scripts" / "python.exe",
    ]
    return str(next((candidate for candidate in candidates if candidate.is_file()), Path(sys.executable)))


class ViewerHandler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {
        **http.server.SimpleHTTPRequestHandler.extensions_map,
        ".rmin": "application/octet-stream",
        ".rmwp": "application/octet-stream",
        ".glb": "model/gltf-binary",
    }

    def send_head(self):
        path = urlsplit(self.path).path
        weapon_asset = re.fullmatch(r"/assets/weapons/(catalog\.json|[a-z0-9_]+\.rmwp)", path)
        viewmodel_asset = re.fullmatch(r"/assets/viewmodels/(catalog\.json|[a-z0-9_]+\.glb)", path)
        replay_asset = REPLAY_PATH.fullmatch(path)
        self.gzip_file = False
        if path not in PUBLIC and not weapon_asset and not viewmodel_asset and not replay_asset:
            self.send_error(404)
            return None
        if path == "/":
            self.path = "/Inferno.html"
        elif replay_asset:
            # 仍是白名单：只映射到 assets/replays/ 下固定格式的文件名，不接受任何路径片段。
            self.path = f"/assets/replays/{replay_asset[1]}.json.gz"
        served = urlsplit(self.path).path
        self.gzip_file = served.endswith(".json.gz") and (ROOT / served.lstrip("/")).is_file()
        return super().send_head()

    def guess_type(self, path):
        if str(path).endswith(".json.gz"):
            return "application/json; charset=utf-8"
        return super().guess_type(path)

    def end_headers(self):
        # 不发送 X-Frame-Options / frame-ancestors：本机报告页（file:// 等）需要用 iframe 内嵌查看器。
        if getattr(self, "gzip_file", False):
            self.send_header("Content-Encoding", "gzip")
        super().end_headers()

    def json_error(self, status, message):
        data = json.dumps({"error": message}, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if self.path != "/demo/parse":
            self.send_error(404)
            return
        expected_origin = f"http://127.0.0.1:{self.server.server_port}"
        if self.headers.get("Origin") != expected_origin:
            self.json_error(403, "请从本机查看器导入录像")
            return
        if self.headers.get_content_type() != "application/octet-stream":
            self.json_error(400, "请从本机查看器导入 .dem 文件")
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            size = 0
        if not 0 < size <= DEMO_LIMIT:
            self.json_error(413, "请选择不超过 2 GB 的 .dem 文件")
            return
        if not PARSE_LOCK.acquire(blocking=False):
            self.json_error(409, "有另一场录像正在解析")
            return
        try:
            self.parse_demo(size)
        except (BrokenPipeError, ConnectionResetError):
            return
        except TimeoutError:
            self.json_error(408, "读取录像超时，请重试")
        finally:
            PARSE_LOCK.release()

    def parse_demo(self, size):
        self.connection.settimeout(45)
        name = Path(unquote(self.headers.get("X-Demo-Name", "Inferno"), errors="replace")).stem[:160]
        with tempfile.TemporaryDirectory(prefix="roundmind-replay-") as directory:
            source = Path(directory) / "match.dem"
            output = Path(directory) / "replay.json.gz"
            with source.open("wb") as handle:
                while size:
                    chunk = self.rfile.read(min(size, 1024 * 1024))
                    if not chunk:
                        self.json_error(400, "录像文件读取不完整")
                        return
                    handle.write(chunk)
                    size -= len(chunk)
            with source.open("rb") as handle:
                if handle.read(8) != b"PBDEMS2\0":
                    self.json_error(400, "所选文件不是 CS2 .dem 录像")
                    return
            try:
                result = subprocess.run(
                    [parser_python(), "-X", "utf8", str(ROOT / "parse-demo.py"), str(source), str(output),
                     "--name", name or "Inferno"],
                    cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace", timeout=360,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                )
            except (OSError, subprocess.TimeoutExpired):
                self.json_error(503, "录像解析器启动失败或超时")
                return
            if result.returncode or not output.is_file():
                error = result.stderr.strip().splitlines()
                reason = error[-1] if error else ""
                if "No module named" in reason:
                    self.json_error(503, "缺少 demoparser2 解析依赖，请参考项目 README")
                else:
                    self.json_error(422, reason.removeprefix("ValueError: ")[:240] if reason else "无法解析这场录像")
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(output.stat().st_size))
            self.end_headers()
            with output.open("rb") as handle:
                shutil.copyfileobj(handle, self.wfile, 256 * 1024)


class ViewerServer(http.server.ThreadingHTTPServer):
    # Windows 上 SO_REUSEADDR 会让两个进程同时绑定同一端口，关掉后才能可靠地发现端口被占用。
    allow_reuse_address = os.name != "nt"


def open_server(port, handler):
    """固定端口让报告里的深链长期有效；被占用时退回随机端口并在控制台说明。"""
    try:
        return ViewerServer(("127.0.0.1", port), handler)
    except OSError:
        if not port:
            raise
        print(f"端口 {port} 已被占用，改用随机端口；报告里指向 {port} 的深链本次不可用。", file=sys.stderr, flush=True)
        return ViewerServer(("127.0.0.1", 0), handler)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"监听端口，默认 {DEFAULT_PORT}；0 为随机端口")
    options = parser.parse_args()
    handler = functools.partial(ViewerHandler, directory=str(ROOT))
    with open_server(options.port, handler) as server:
        url = f"http://127.0.0.1:{server.server_port}/?official=1"
        print(url, flush=True)
        if not options.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
