import json
import os
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cslens.core import DemoAnalyzer

path = sys.argv[1] if len(sys.argv) > 1 else ROOT.parents[1] / "demos" / "test_demo.dem"
out = sys.argv[2] if len(sys.argv) > 2 else ROOT / "out" / "test_demo"
os.makedirs(out, exist_ok=True)

try:
    analyzer = DemoAnalyzer(path, out_dir=out)
    data = analyzer.analyze()
    with open(os.path.join(out, "analysis.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, default=str)
    print("OK")
    print(json.dumps({
        "meta": data["meta"],
        "players": [
            {"name": p["name"], "team": p["team"], "adr": p["stats"]["adr"],
             "kast": p["stats"]["kast"], "hs": p["stats"]["hs_pct"],
             "acc": p["aim"]["accuracy"], "err": p["aim"]["crosshair_error_deg"],
             "isolated": p["positioning"]["death_isolation_pct"],
             "findings": len(p["findings"])}
            for p in data["players"]
        ],
        "findings": len(data["findings"]),
    }, ensure_ascii=False, indent=2))
except Exception:
    traceback.print_exc()
    sys.exit(1)
