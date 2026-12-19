@echo off
setlocal
cd /d "%~dp0roundmind-collector"
if exist ".venv\Scripts\python.exe" set "RMPY=.venv\Scripts\python.exe"
if not defined RMPY set "RMPY=py -3.13"
if /i "%~1"=="--dev" (
  %RMPY% -m collector.desktop
  exit /b
)
if exist "dist-inferno-library\RoundMind.exe" (
  start "" "dist-inferno-library\RoundMind.exe"
  exit /b 0
)
if exist "dist\RoundMind.exe" (
  start "" "dist\RoundMind.exe"
  exit /b 0
)
%RMPY% -m collector.desktop
if errorlevel 1 pause
