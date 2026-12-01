@echo off
setlocal
cd /d "%~dp0"
title MotionPing - Setup
if exist ".venv\Scripts\python.exe" goto install
where py >nul 2>nul
if errorlevel 1 goto pythoncheck
py -3.12 -c "import sys" >nul 2>nul
if not errorlevel 1 (
  py -3.12 -m venv .venv
  goto checkvenv
)
py -3.11 -c "import sys" >nul 2>nul
if not errorlevel 1 (
  py -3.11 -m venv .venv
  goto checkvenv
)
py -3 -c "import sys; assert sys.version_info[:2] in [(3,11),(3,12),(3,13)]" >nul 2>nul
if not errorlevel 1 (
  py -3 -m venv .venv
  goto checkvenv
)
:pythoncheck
where python >nul 2>nul
if errorlevel 1 goto missing
python -c "import sys; assert sys.version_info[:2] in [(3,11),(3,12),(3,13)]" >nul 2>nul
if errorlevel 1 goto missing
python -m venv .venv
:checkvenv
if not exist ".venv\Scripts\python.exe" goto failed
:install
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0app.py"
exit /b 0
:missing
echo Python 3.12 is recommended. Install from https://www.python.org/downloads/windows/
echo Or run this command in a new PowerShell window:
echo winget install -e --id Python.Python.3.12
echo Then close this window and run Setup.cmd again.
pause
exit /b 1
:failed
echo Setup failed. Copy the error above for troubleshooting.
pause
exit /b 1
