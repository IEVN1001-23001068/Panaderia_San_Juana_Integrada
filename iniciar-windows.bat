@echo off
cd /d "%~dp0"
set PYTHONUTF8=1
where py >nul 2>&1
if not errorlevel 1 (
  py -3 iniciar-windows.py
) else (
  python iniciar-windows.py
)
if errorlevel 1 pause
