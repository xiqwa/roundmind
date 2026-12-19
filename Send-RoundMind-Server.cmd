@echo off
setlocal
chcp 65001 >nul
if "%~1"=="" (
  echo Drag a CS2 .dem file onto this command.
  pause
  exit /b 2
)
if not defined ROUNDMIND_SSH_HOST (
  echo Set ROUNDMIND_SSH_HOST to your own SSH destination first.
  pause
  exit /b 2
)
cd /d "%~dp0roundmind-collector"
if exist .deps\demoparser2 set "PYTHONPATH=%CD%\.deps;%PYTHONPATH%"
if not defined ROUNDMIND_CACHE set "ROUNDMIND_CACHE=%LOCALAPPDATA%\RoundMind\analysis"
if not defined PROCESSOR_ARCHITECTURE set "PROCESSOR_ARCHITECTURE=AMD64"
python -B -m client.remote_analysis "%~1" ^
  --host "%ROUNDMIND_SSH_HOST%" ^
  --identity "%USERPROFILE%\.ssh\roundmind_worker_ed25519" ^
  --known-hosts "%USERPROFILE%\.ssh\roundmind_known_hosts" ^
  --output "%ROUNDMIND_CACHE%"
pause
