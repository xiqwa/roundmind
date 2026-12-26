"""Open the offline analysis workspace in the user's browser."""
import argparse
import os
import socket
import threading
import webbrowser
from pathlib import Path
import uvicorn

def main():
    options=argparse.ArgumentParser()
    options.add_argument("--no-browser",action="store_true")
    args=options.parse_args()
    root=Path(__file__).resolve().parents[1]
    desktop=Path(os.environ.get("LOCALAPPDATA",root))/"RoundMind"/"analysis"
    os.environ.setdefault("ROUNDMIND_CACHE",str(desktop if any(desktop.glob("v*-*.json.gz")) else root/"data"/"analysis"))
    os.environ.setdefault("POLARS_SKIP_CPU_CHECK","1")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        url=f"http://127.0.0.1:{sock.getsockname()[1]}/"
        print(url,flush=True)
        if not args.no_browser:
            threading.Timer(1,webbrowser.open,args=(url,)).start()
        uvicorn.Server(uvicorn.Config("collector.analysis_web:app",log_level="warning")).run(sockets=[sock])

if __name__=="__main__":
    main()
