"""Refresh the viewer and the local usage notice after packaging or UI edits."""
from pathlib import Path
import shutil
import sys

base = Path(__file__).resolve().parent
app = base.parents[1]
src = app / 'roundmind-collector'
sys.path.insert(0, str(src))
from studio_server import web_files

target = base / 'dist/RoundMind'
viewer = target / 'studio'
assert (target / 'RoundMind.exe').is_file()
assets = web_files()
for key, path in assets.items():
    dest = viewer / key.lstrip('/')
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, dest)
shutil.copy2(app / 'RoundMind-Inferno/vendor/LICENSE', viewer / 'vendor/LICENSE')
shutil.copy2(src / 'collector/assets/roundmind.ico', viewer / 'assets/roundmind.ico')
shutil.copy2(app / 'LICENSE', target / 'LICENSE.txt')
print('Copied', len(assets), 'studio resources.')
print('Missing:', sorted({'/studio.html', '/assets/studio.json.gz', '/assets/pro.json.gz', '/sandbox.mjs',
                          '/training.mjs', '/training.css'} - assets.keys()))
