@echo off
chcp 65001 >nul
rem ==========================================================================
rem  一鍵推送到 GitHub：雙擊執行即可（實際步驟在 tools\push.py）
rem    1. 先跟 GitHub 同步（tools\repo_sync.py）：GitHub 有較新的 commit 時先快轉，避免推送被拒絕
rem    2. 顯示目前變更，輸入 commit 訊息（直接 Enter 則略過 commit，只推送已存在的 commit / tag）
rem    3. 推送前隱私檢查（tools\privacy_check.py + 本機的 privacy_denylist.txt），沒通過就停止（不會建立 tag）
rem    4. 詢問是否建立版本 tag，再推送 main 與所有版本 tag（推 v* tag 會觸發 GitHub Actions 自動打包 exe）
rem  輸入改由 Python 讀取：commit 訊息可含引號、and 符號、括號、百分比、驚嘆號與中文
rem  第一次執行會跳出 GitHub 登入視窗（Git Credential Manager），之後自動記住
rem ==========================================================================
cd /d "%~dp0"
where git >nul 2>&1 || goto :nogit
set "PY="
where py >nul 2>&1 && set "PY=py -3"
if not defined PY where python >nul 2>&1 && set "PY=python"
if not defined PY goto :nopython
if not exist tools\push.py goto :notools

%PY% tools\push.py
set "RC=%ERRORLEVEL%"
pause
exit /b %RC%

:nogit
echo 找不到 git，請先安裝 Git for Windows：https://git-scm.com/download/win
pause
exit /b 1

:nopython
echo.
echo 找不到 Python，無法做推送前隱私檢查，已停止推送
pause
exit /b 1

:notools
echo.
echo 找不到 tools\push.py：這個 .bat 要放在 Log_Analysis_Tool 資料夾裡執行
pause
exit /b 1
