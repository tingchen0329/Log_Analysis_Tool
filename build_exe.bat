@echo off
setlocal EnableExtensions
REM ============================================================================
REM  Build a single exe (no Python needed on the target PC): dist\Log_Analysis_Tool.exe
REM  Needs Windows + Python 3.8 or newer. The release exe is also built by GitHub Actions
REM  (push a v* tag), so this is only for local builds.
REM  ASCII only on purpose (no chcp): Chinese text inside a .bat can break cmd parsing.
REM ============================================================================
cd /d "%~dp0"
python -m pip install -r requirements-build.txt || goto :error

set "ICON_ARGS="
if exist icon_ironman.ico set "ICON_ARGS=--icon icon_ironman.ico --add-data icon_ironman.ico;."

python -m PyInstaller --noconfirm --clean --onefile --windowed --name Log_Analysis_Tool %ICON_ARGS% Cisco_Log_Analysis.py || goto :error
echo.
echo Done: %~dp0dist\Log_Analysis_Tool.exe
pause
exit /b 0

:error
echo [ERROR] Build failed. Check that Python is installed and pip can download packages.
pause
exit /b 1
