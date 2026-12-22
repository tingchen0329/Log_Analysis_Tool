@echo off
chcp 65001 >nul
setlocal EnableExtensions EnableDelayedExpansion
rem ==========================================================================
rem  一鍵推送到 GitHub：雙擊執行即可
rem    1. 先跟 GitHub 同步（tools\repo_sync.py）：GitHub 有較新的 commit 時先快轉，避免推送被拒絕
rem    2. 顯示目前變更，輸入 commit 訊息（直接 Enter 則略過 commit，只推送已存在的 commit / tag）
rem       訊息可含引號、and 符號、括號、百分比、驚嘆號與中文：經由暫存檔交給 git commit -F，不經過 cmd 解析
rem    3. 推送前隱私檢查（tools\privacy_check.py + 本機的 privacy_denylist.txt），沒通過就停止（不會建立 tag）
rem    4. 詢問是否建立版本 tag，再推送 main 與所有版本 tag（推 v* tag 會觸發 GitHub Actions 自動打包 exe）
rem  第一次執行會跳出 GitHub 登入視窗（Git Credential Manager），之後自動記住
rem  注意：括號區塊內不放中文（cmd 以 UTF-8 解析括號區塊時會出錯），訊息一律放在 goto 標籤後
rem ==========================================================================
cd /d "%~dp0"
where git >nul 2>&1 || goto :nogit
set "PY="
where py >nul 2>&1 && set "PY=py -3"
if not defined PY where python >nul 2>&1 && set "PY=python"
if not defined PY goto :nopython

rem ── 1. 先跟 GitHub 同步 ──
%PY% tools\repo_sync.py || goto :sync

rem ── 2. commit ──
git status --short
echo.
set "MSG="
set /p "MSG=輸入 commit 訊息（Enter 略過）："
if not defined MSG goto :privacy_check
set "MSGFILE=%TEMP%\log_tool_commit_%RANDOM%%RANDOM%.txt"
> "%MSGFILE%" echo(!MSG!
git add -A
git commit -q -F "%MSGFILE%"
set "RC=%ERRORLEVEL%"
del "%MSGFILE%" >nul 2>&1
if not "%RC%"=="0" goto :error
git log -1 --format="已建立 commit：%%h %%s"

:privacy_check
rem ── 3. 推送前隱私檢查（tools\privacy_check.py）：客戶關鍵字、不該提交的檔案、密碼 / 金鑰格式 ──
%PY% tools\privacy_check.py --open-editor || goto :privacy

rem ── 4. tag 與推送 ──
set "TAG="
set /p "TAG=要建立版本 tag 嗎？輸入例如 v23（Enter 略過）："
if not defined TAG goto :push
rem tag 只能是 v + 數字：逐一去掉 v 與 0-9，剩下任何字元就是格式錯誤（不用管線，避免延遲展開失效）
set "T=!TAG!"
if not "!T:~0,1!"=="v" goto :badtag
set "T=!T:~1!"
if not defined T goto :badtag
for %%D in (0 1 2 3 4 5 6 7 8 9) do if defined T set "T=!T:%%D=!"
if defined T goto :badtag
git tag -a !TAG! -m !TAG! || goto :error

:push
git push origin main --follow-tags || goto :error
echo.
echo 推送完成：https://github.com/tingchen0329/Log_Analysis_Tool
pause
exit /b 0

:nogit
echo 找不到 git，請先安裝 Git for Windows：https://git-scm.com/download/win
pause
exit /b 1

:nopython
echo.
echo 找不到 Python，無法做推送前隱私檢查，已停止推送
pause
exit /b 1

:sync
echo.
echo 沒有推送：請先處理上方的同步問題（你的檔案都沒有被更動）
pause
exit /b 1

:badtag
echo.
echo tag 格式要像 v28（小寫 v 加數字），已停止；commit 還在你的電腦上，重新執行即可
pause
exit /b 1

:privacy
echo.
echo 隱私檢查沒有通過，已停止推送（commit 還在你的電腦上，修正後再執行一次）
pause
exit /b 1

:error
echo.
echo 推送失敗，請看上方錯誤訊息（常見原因：尚未登入 GitHub、網路中斷）
pause
exit /b 1
