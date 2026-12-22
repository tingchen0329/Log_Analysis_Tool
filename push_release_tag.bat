@echo off
setlocal EnableExtensions
REM ============================================================================
REM  Log_Analysis_Tool - publish the release tag for the current version
REM  - Reads APP_VERSION from Cisco_Log_Analysis.py (V24 -> tag v24); never needs editing.
REM  - Repo used, in this order:
REM      1. the folder this .bat is in (when it is the git repo itself)
REM      2. Log_Analysis_Tool_v21 / Log_Analysis_Tool next to this .bat
REM      3. otherwise clones a fresh copy to Log_Analysis_Tool_latest next to this .bat
REM    A repo is used only if its origin is tingchen0329/Log_Analysis_Tool, it has no
REM    uncommitted changes and it can fast-forward to GitHub main.
REM  - Runs the privacy check (tools\privacy_check.py + your local privacy_denylist.txt,
REM    kept in the repo folder or next to this .bat; never committed).
REM  - Then creates the tag and pushes it -> GitHub Actions builds the exe Release
REM    (tools\release_tag.py: tag already on GitHub -> nothing to push; a local-only tag
REM    left on an older commit is moved to the current commit).
REM  Messages are English on purpose (Chinese text in .bat breaks cmd parsing).
REM ============================================================================
set "REPO_URL=https://github.com/tingchen0329/Log_Analysis_Tool.git"
set "BASE=%~dp0"
set "REPO="

where git >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Git is not installed. Install it from https://git-scm.com/download/win and run this file again.
  goto :fail
)

echo [1/6] Looking for the local repo
call :try_repo "%BASE:~0,-1%"
for %%D in (Log_Analysis_Tool_v21 Log_Analysis_Tool) do (
  if not defined REPO call :try_repo "%BASE%%%D"
)
if not defined REPO (
  set "REPO=%BASE%Log_Analysis_Tool_latest"
  if exist "%BASE%Log_Analysis_Tool_latest\.git" (
    git -C "%BASE%Log_Analysis_Tool_latest" pull --ff-only origin main
    if errorlevel 1 goto :fail
  ) else (
    echo        no usable repo found - cloning to %BASE%Log_Analysis_Tool_latest
    git clone "%REPO_URL%" "%BASE%Log_Analysis_Tool_latest"
    if errorlevel 1 goto :fail
  )
)
cd /d "%REPO%"
echo        repo folder: %REPO%

echo [2/6] Reading APP_VERSION
set "VER="
for /f "tokens=2 delims==" %%V in ('findstr /b /c:"APP_VERSION = " Cisco_Log_Analysis.py') do set "VER=%%~V"
set "VER=%VER: =%"
set "VER=%VER:"=%"
if not defined VER (
  echo [ERROR] APP_VERSION not found in Cisco_Log_Analysis.py
  goto :fail
)
set "TAG=v%VER:~1%"
echo        version %VER%  -^>  tag %TAG%

echo [3/6] Git settings for this repo (browser login, no password)
git config credential.helper manager
git config user.name >nul 2>nul || git config user.name "tingchen0329"
git config user.email >nul 2>nul || git config user.email "122866883+tingchen0329@users.noreply.github.com"

echo [4/6] Privacy check (customer keywords, log/report files, passwords and keys)
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
  echo [ERROR] Python not found - the privacy check cannot run, so nothing was pushed.
  goto :fail
)
%PY% tools\privacy_check.py --open-editor
if errorlevel 1 (
  echo [STOP] Privacy check did not pass - the tag was NOT pushed. Fix the items above and run again.
  goto :fail
)

echo [5/6] Creating tag %TAG%
REM tools\release_tag.py: already on GitHub -> exit 2 (nothing to push);
REM a local-only tag on an older commit is moved to the current commit.
%PY% tools\release_tag.py %TAG%
if errorlevel 2 goto :released
if errorlevel 1 goto :fail

echo [6/6] Pushing tag %TAG%  (a browser window may open for GitHub login)
git push origin %TAG%
if errorlevel 1 goto :fail

echo.
echo Done. GitHub Actions is building Log_Analysis_Tool.exe (about 2-3 minutes).
echo Release page: https://github.com/tingchen0329/Log_Analysis_Tool/releases/tag/%TAG%
if not defined CI start "" "https://github.com/tingchen0329/Log_Analysis_Tool/actions"
pause
exit /b 0

:released
echo.
echo Nothing to push: %TAG% is already released on GitHub (see the message above).
echo Release page: https://github.com/tingchen0329/Log_Analysis_Tool/releases/tag/%TAG%
pause
exit /b 0

REM ---------------------------------------------------------------------------
REM  :try_repo <folder>  - use it if it is our repo, clean, and pulls cleanly
REM ---------------------------------------------------------------------------
:try_repo
if defined REPO exit /b 0
if not exist "%~1\.git" exit /b 0
git -C "%~1" remote get-url origin 2>nul | findstr /i /c:"tingchen0329/Log_Analysis_Tool" >nul
if errorlevel 1 exit /b 0
git -C "%~1" status --porcelain 2>nul | findstr . >nul
if not errorlevel 1 (
  echo        skip %~1 : it has uncommitted changes
  exit /b 0
)
echo        trying %~1
git -C "%~1" checkout -q main 2>nul
git -C "%~1" pull --ff-only origin main
if errorlevel 1 (
  echo        skip %~1 : cannot fast-forward to GitHub main
  exit /b 0
)
set "REPO=%~1"
exit /b 0

:fail
echo.
echo [ERROR] Stopped. Read the message above.
pause
exit /b 1
