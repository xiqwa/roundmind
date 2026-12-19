import os
from pathlib import Path
from PyInstaller.utils.hooks import collect_all

os.environ.setdefault('PROCESSOR_ARCHITECTURE', 'AMD64')

datas = [
    ('collector/analysis.html', 'collector'),
    ('collector/agent.js', 'collector'),
    ('collector/coach_tactics.js', 'collector'),
    ('collector/aim.js', 'collector'),
    ('collector/combat.js', 'collector'),
    ('collector/coordination.js', 'collector'),
    ('collector/replay.js', 'collector'),
    ('collector/replay3d.mjs', 'collector'),
    ('collector/vendor', 'collector/vendor'),
    ('collector/assets', 'collector/assets'),

]
# Assets already shipped in the P02/P07 archive must also work in a clean checkout.
archive = Path('../RoundMind_V4.2_整理')
for path, family in [('map-assets/2000939', 'P07'), ('geometry-assets/2000939', 'P07'), ('validation', 'P02')]:
    local = Path('data') / path
    src = local if local.is_dir() else next(archive.glob(f'{family} */{path}'), None)
    if src is not None:
        datas.append((str(src.resolve()), local.as_posix()))
if Path('collector/mirror.mjs').is_file():
    datas.append(('collector/mirror.mjs', 'collector'))
for optional_dir in ('collector/tactics/maps', 'data/tactics'):
    if Path(optional_dir).is_dir():
        datas.append((optional_dir, optional_dir))

binaries = []
hiddenimports = ['uvicorn.logging','uvicorn.loops.auto','uvicorn.protocols.http.auto',
                 'uvicorn.protocols.websockets.auto','uvicorn.lifespan.on']
for package in ('demoparser2', 'awpy', 'webview'):
    package_datas, package_binaries, package_hidden = collect_all(package)
    datas += package_datas
    binaries += package_binaries
    hiddenimports += package_hidden

a = Analysis(
    ['collector/desktop.py'],
    pathex=['.'],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    runtime_hooks=['deploy/pyinstaller_windows_arch.py'],
    excludes=['tkinter', 'matplotlib', 'notebook'],
    noarchive=False,
)
pyz = PYZ(a.pure)
portable = os.getenv('ROUNDMIND_ONEDIR') == '1'
exe = EXE(
    pyz, a.scripts, *([] if portable else [a.binaries, a.datas]),
    exclude_binaries=portable,
    name='RoundMind',
    icon='collector/assets/roundmind.ico',
    console=False,
    disable_windowed_traceback=False,
    uac_admin=False,
)

if portable:
    dist = COLLECT(exe, a.binaries, a.datas, name='RoundMind', upx=False)
