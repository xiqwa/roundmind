# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
import os
from PyInstaller.utils.hooks import copy_metadata

os.environ.setdefault('PROCESSOR_ARCHITECTURE', 'AMD64')
src = Path(SPECPATH).resolve().parents[1] / 'roundmind-collector'
if not (src / 'studio_build.py').is_file():
    raise FileNotFoundError('Missing studio_build.py')

# demoparser2 imports the numerical stack from native code.
hidden = ['demoparser2.demoparser2', 'pandas', 'numpy', 'polars',
          '_polars_runtime_32._polars_runtime', 'pyarrow', 'tqdm']
a = Analysis(
    [str(src / 'studio_server.py')],
    pathex=[str(src)], binaries=[],
    datas=copy_metadata('demoparser2') + copy_metadata('polars-runtime-32'),
    hiddenimports=hidden,
    runtime_hooks=[str(src / 'deploy' / 'pyinstaller_windows_arch.py')],
    excludes=['pytest', '_pytest', 'IPython', 'tkinter', 'matplotlib', 'notebook', 'unittest.mock',
              'setuptools', 'pip', 'scipy', 'jupyter', 'awpy', 'webview', 'pyside6', 'Qt',
              'fastapi', 'uvicorn', 'pydantic', 'pandas.tests', 'numpy.tests',
              'pyarrow.tests', 'polars.testing', 'polars.tests', 'numpy.f2py.tests'],
    noarchive=False,
)
# The pyarrow hook collects its C++ headers, benchmarks and Cython source tree,
# although none is used by the frozen demo analyzer.
a.datas = [f for f in a.datas if not f[0].replace('\\', '/').startswith(
           ('pyarrow/include/', 'pyarrow/tests/', 'pyarrow/src/', 'pyarrow/vendored/tests/'))
           and not f[0].endswith(('.pxd', '.pxi', '.pyx', '.pyi', '.h', '.cpp', '.lib'))]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='RoundMind',
          icon=str(src / 'collector' / 'assets' / 'roundmind.ico'),
          console=False, strip=False, upx=False, uac_admin=False)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='RoundMind')
