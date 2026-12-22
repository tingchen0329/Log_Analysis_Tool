@echo off
setlocal EnableExtensions
REM ============================================================================
REM  Log_Analysis_Tool - one-click commit / tag / push (double-click to run)
REM  The steps and all Chinese prompts are in tools\push.py:
REM    1. sync with GitHub first (tools\repo_sync.py) so the push is not rejected
REM    2. show changes, ask for the commit message (Enter = no commit)
REM    3. privacy check (tools\privacy_check.py + your local privacy_denylist.txt)
REM    4. ask for a version tag (e.g. v28, Enter = none), then push main + tags
REM  Why Python reads the input: cmd "set /p" cannot read redirected input after
REM  "chcp 65001", and commit messages with " & | < > ^ %% ! break .bat parsing.
REM  This file is ASCII only on purpose (no chcp): Chinese text inside a .bat is
REM  decoded with the console code page and can break cmd parsing.
REM  First run opens a GitHub login window (Git Credential Manager).
REM ============================================================================
cd /d "%~dp0"
where git >nul 2>&1 || goto :nogit
set "PY="
where py >nul 2>&1 && set "PY=py -3"
if not defined PY where python >nul 2>&1 && set "PY=python"
if not defined PY goto :nopython
if not exist "tools\push.py" goto :notools

%PY% tools\push.py
set "RC=%ERRORLEVEL%"
pause
exit /b %RC%

:nogit
echo [ERROR] Git is not installed. Install Git for Windows: https://git-scm.com/download/win
pause
exit /b 1

:nopython
echo [ERROR] Python not found - the privacy check cannot run, so nothing was pushed.
pause
exit /b 1

:notools
echo [ERROR] tools\push.py not found - run this .bat inside the Log_Analysis_Tool folder.
pause
exit /b 1
