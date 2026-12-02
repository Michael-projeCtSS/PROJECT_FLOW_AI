@echo off
rem ProjectFlow AI - local demo (synthetic data, no sending, 127.0.0.1 only). Same as start_demo.ps1, for a double click.
rem A NEW demo session with NEW passwords on every start; the login page lists the accounts of this session.
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Missing .venv - see README.md ^(Start w Windows^) to create it first.
  pause
  exit /b 1
)
set PYTHONIOENCODING=utf-8
echo Starting ProjectFlow AI demo... (stop: Ctrl+C)
echo Open the address printed below; the login page lists the demo accounts of this session.
".venv\Scripts\python.exe" -m project_flow.web --demo --host 127.0.0.1
pause
