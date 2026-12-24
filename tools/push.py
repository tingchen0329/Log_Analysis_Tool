"""
一鍵推送（V28）：push_to_github.bat 雙擊後執行這個程式。

  1. 跟 GitHub 同步（tools/repo_sync.py）：GitHub 有較新的 commit 時先快轉，避免推送被拒絕
  2. 顯示目前變更 → 輸入 commit 訊息（直接 Enter 略過，只推送已存在的 commit / tag）
  3. 推送前隱私檢查（tools/privacy_check.py），沒通過就停止（commit 留在本機，不會建立 tag）
  4. 輸入版本 tag（例：v28，直接 Enter 略過）→ 推送 main 與版本 tag（v* tag 會觸發 GitHub Actions 打包 exe）

為什麼由 Python 讀輸入：commit 訊息含 " & | < > ^ % ! 時，在 .bat 裡展開會中斷或被當成指令執行；
cmd 的 set /p 在 chcp 65001（.bat 要顯示中文所需）之後也讀不到導向的輸入（Windows 實機測試）。
所以 push_to_github.bat 只放英文、不切換頁碼，中文提示與輸入都在這裡；訊息寫進暫存檔交給 git commit -F。
回傳值：0 = 完成；1 = 停止（畫面上有原因）
"""
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import privacy_check  # noqa: E402
import repo_sync  # noqa: E402


def _console_io():
    """在命令提示字元視窗中，Python 直接用主控台讀寫（中文正常）；被導向時（測試 / CI）一律 UTF-8。"""
    if hasattr(sys.stdin, "reconfigure") and not sys.stdin.isatty():
        sys.stdin.reconfigure(encoding="utf-8-sig", errors="replace")


def ask(prompt: str) -> str:
    try:
        return input(prompt).strip()
    except EOFError:
        return ""


def git(*args: str, keyboard: bool = False) -> int:
    """
    畫面直接顯示 git 的輸出（推送時 Git Credential Manager 的登入視窗也能正常跳出）。
    keyboard=False：git 不接鍵盤輸入，避免把下一題（tag）的輸入讀走；只有 push 需要時保留。
    """
    return subprocess.run(["git", *args], stdin=None if keyboard else subprocess.DEVNULL).returncode


def git_out(*args: str) -> str:
    return subprocess.run(["git", "-c", "core.quotepath=false", *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL).stdout.strip()


def run_tool(module, argv) -> int:
    try:
        return module.main(argv) or 0
    except SystemExit as e:                            # 工具內部用 sys.exit 停止
        if isinstance(e.code, str):
            print(e.code)
            return 1
        return e.code or 0


def main(argv=None) -> int:
    """推送流程：同步 → commit → 隱私檢查 → tag → 推送；任何一步失敗就停下，commit 會留在本機。"""
    _console_io()
    if run_tool(repo_sync, []) != 0:
        print("\n沒有推送：請先處理上方的同步問題（你的檔案都沒有被更動）")
        return 1

    changes = git_out("status", "--short")
    print(changes or "（沒有未提交的變更）")
    print()
    msg = ask("輸入 commit 訊息（Enter 略過）：")
    if msg:
        if not changes:
            print("沒有變更可以 commit，略過")
        else:
            fd, path = tempfile.mkstemp(prefix="log_tool_commit_", suffix=".txt")
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
                f.write(msg + "\n")
            try:
                if git("add", "-A") != 0 or git("commit", "-q", "-F", path) != 0:
                    print("\ncommit 失敗，請看上方錯誤訊息")
                    return 1
            finally:
                os.remove(path)
            print("已建立 commit：" + git_out("log", "-1", "--format=%h %s"))

    if run_tool(privacy_check, ["--open-editor"]) != 0:
        print("\n隱私檢查沒有通過，已停止推送（commit 還在你的電腦上，修正後再執行一次）")
        return 1

    tag = ask("要建立版本 tag 嗎？輸入例如 v28（Enter 略過）：")
    if tag:
        if not re.fullmatch(r"v\d+", tag):
            print(f"\ntag 格式要像 v28（小寫 v 加數字），收到的是「{tag}」，已停止；commit 還在你的電腦上，重新執行即可")
            return 1
        if git("tag", "-a", tag, "-m", tag) != 0:
            print("\n建立 tag 失敗（可能已經有同名 tag），請看上方錯誤訊息")
            return 1

    if git("push", "origin", "main", "--follow-tags", keyboard=True) != 0:
        print("\n推送失敗，請看上方錯誤訊息（常見原因：尚未登入 GitHub、網路中斷）")
        return 1
    print("\n推送完成：https://github.com/tingchen0329/Log_Analysis_Tool")
    return 0


if __name__ == "__main__":
    sys.exit(main())
