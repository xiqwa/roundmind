@echo off
rem Launches the newest roundmind-collector\dist-*\RoundMind.exe (by build time).
rem Pass a dist directory name to pin a specific build:
rem   Open-RoundMind.cmd dist-workspace-ui
setlocal
cd /d "%~dp0roundmind-collector"

if not "%~1"=="" goto pinned

for /f "delims=" %%D in ('dir /b /ad /o-d "dist-*" 2^>nul') do (
  if exist "%%D\RoundMind.exe" (
    set "TARGET=%%D"
    goto launch
  )
)
echo No RoundMind.exe found under roundmind-collector\dist-* .
echo Build the Windows app first, or pin a build: Open-RoundMind.cmd ^<dist-dir^>
pause
exit /b 1

:pinned
if exist "%~1\RoundMind.exe" (
  set "TARGET=%~1"
  goto launch
)
echo Missing executable: %~1\RoundMind.exe
pause
exit /b 1

:launch
echo RoundMind build: %TARGET%
start "" "%TARGET%\RoundMind.exe"
exit /b 0
