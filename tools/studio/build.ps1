param([string]$Python = "python")
$ErrorActionPreference = "Stop"
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:PYTHONUTF8 = "1"
$env:PROCESSOR_ARCHITECTURE = "AMD64"
$env:PYINSTALLER_CONFIG_DIR = Join-Path $PSScriptRoot "pyinst"
$env:TEMP = $env:TMP = Join-Path $PSScriptRoot "tmp"
New-Item -ItemType Directory -Force -Path $env:TEMP | Out-Null
& $Python -B -m PyInstaller --noconfirm --distpath (Join-Path $PSScriptRoot "dist") --workpath (Join-Path $PSScriptRoot "build") (Join-Path $PSScriptRoot "RoundMind.spec")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed." }
& $Python -B (Join-Path $PSScriptRoot "sync.py")
if ($LASTEXITCODE -ne 0) { throw "Asset copy failed." }
