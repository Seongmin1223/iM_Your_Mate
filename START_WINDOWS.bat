@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"

set "PY_CMD="
where py >nul 2>nul
if errorlevel 1 goto try_python
py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul
if not errorlevel 1 set "PY_CMD=py -3"
if defined PY_CMD goto run_app

:try_python
where python >nul 2>nul
if errorlevel 1 goto try_python3
python -c "import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul
if not errorlevel 1 set "PY_CMD=python"
if defined PY_CMD goto run_app

:try_python3
where python3 >nul 2>nul
if errorlevel 1 goto no_python
python3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul
if not errorlevel 1 set "PY_CMD=python3"
if defined PY_CMD goto run_app

:no_python
echo [ERROR] Python 3.10+ was not found.
echo Install Python from https://www.python.org/downloads/
echo Make sure to check "Add Python to PATH" during installation.
echo.
pause
exit /b 1

:run_app
set "PYTHONUTF8=1"
%PY_CMD% "scripts\bootstrap.py" %*
set "EXIT_CODE=%ERRORLEVEL%"
if "%EXIT_CODE%"=="0" exit /b 0
echo.
echo [INFO] Startup exited with error code %EXIT_CODE%. Please check the message above.
pause
exit /b %EXIT_CODE%
