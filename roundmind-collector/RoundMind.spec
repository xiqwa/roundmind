import os
from PyInstaller.utils.hooks import collect_all

os.environ.setdefault('PROCESSOR_ARCHITECTURE', 'AMD64')

datas = [
    ('collector/analysis.html', 'collector'),
    ('collector/workspace.css', 'collector'),
    ('collector/agent.js', 'collector'),
    ('collector/aim.js', 'collector'),
    ('collector/combat.js', 'collector'),
    ('collector/coordination.js', 'collector'),
    ('collector/replay.js', 'collector'),
    ('collector/replay3d.mjs', 'collector'),
    ('collector/vendor', 'collector/vendor'),
    ('collector/assets', 'collector/assets'),
    ('data/map-assets/2000939', 'data/map-assets/2000939'),
    ('data/geometry-assets/2000939', 'data/geometry-assets/2000939'),
    ('data/validation', 'data/validation'),
]
binaries = []
hiddenimports = []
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
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas,
    name='RoundMind',
    icon='collector/assets/roundmind.ico',
    console=False,
    disable_windowed_traceback=False,
    uac_admin=False,
)
