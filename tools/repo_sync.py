"""
推送前先跟 GitHub 同步（V28）：push_to_github.bat 會在 commit 之前自動執行。

為什麼需要：GitHub 上可能已經有比你電腦新的 commit（例如在對話中由 Claude 直接推送的修正）。
這時直接 commit + push 會被 GitHub 拒絕（non-fast-forward），所以先把本機快轉到 GitHub 的最新版。

    python tools/repo_sync.py

處理方式
  1. 目前不在 main 分支 → 停止（推送腳本只推 main）
  2. 本機已是最新、或只有本機有新的 commit → 不用動
  3. GitHub 比較新 → 快轉（git merge --ff-only）。
     你資料夾裡改過、但內容跟 GitHub 最新版「完全相同」的檔案（例：從對話下載後覆蓋的檔案）會自動視為已同步；
     內容不同的檔案不會被覆蓋，會列出來並停止，由你決定保留哪一份
  4. 本機與 GitHub 各有不同的新 commit → 停止，提示用 git pull --rebase 處理
回傳值：0 = 可以繼續 commit / 推送；1 = 停止
"""
import os
import subprocess
import sys


def _utf8_output():
    """輸出被導向（管線 / 檔案，例：CI）時用 UTF-8；在命令提示字元視窗中由 Python 直接寫入主控台，不受影響。"""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure") and not stream.isatty():
            stream.reconfigure(encoding="utf-8", errors="replace")


_utf8_output()


def git(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    r = subprocess.run(["git", "-c", "core.quotepath=false", *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)   # 不讀鍵盤輸入（留給 push.py 的問答）
    if check and r.returncode != 0:
        print(f"[STOP] git {' '.join(args)} 失敗：{r.stderr.strip()}")
        sys.exit(1)
    return r


def out(*args: str) -> str:
    return git(*args).stdout.strip()


def is_ancestor(a: str, b: str) -> bool:
    return git("merge-base", "--is-ancestor", a, b, check=False).returncode == 0


def blob_of(path: str) -> str:
    """工作目錄檔案「存進 Git 後」的 blob id（套用 .gitattributes 的換行設定，CRLF / LF 不影響比對）。"""
    return out("hash-object", "--", path)


def remote_blob(rev: str, path: str) -> str:
    return git("rev-parse", "-q", "--verify", f"{rev}:{path}", check=False).stdout.strip()


def main(argv=None) -> int:
    """推送前先跟 GitHub 同步：GitHub 較新就快轉；兩邊都有新 commit、或同一個檔案內容不同時停下，不覆蓋任何檔案。"""
    os.chdir(out("rev-parse", "--show-toplevel"))
    branch = out("rev-parse", "--abbrev-ref", "HEAD")
    if branch != "main":
        print(f"[STOP] 目前在 {branch} 分支，推送腳本只推 main；請先 git checkout main")
        return 1
    fetch = git("fetch", "-q", "origin", "main", check=False)
    if fetch.returncode != 0:
        print(f"[STOP] 連不到 GitHub，無法確認是否有新版本：{fetch.stderr.strip()}")
        return 1
    head, remote = out("rev-parse", "HEAD"), out("rev-parse", "origin/main")
    if head == remote or is_ancestor(remote, head):
        print("[OK] 已與 GitHub 同步" + ("" if head == remote else "（本機有尚未推送的 commit）"))
        return 0
    if not is_ancestor(head, remote):
        print("[STOP] 你的電腦和 GitHub 各有不同的新 commit，無法自動合併。\n"
              "       請執行 git pull --rebase origin main，解決衝突後再執行一次")
        return 1

    incoming = set(p for p in out("diff", "--name-only", "-z", "HEAD", "origin/main").split("\0") if p)
    conflicts, same = [], []
    for line in git("status", "--porcelain", "-z", "--untracked-files=all", "--no-renames").stdout.split("\0"):
        if len(line) < 4:
            continue
        path = line[3:]
        if path not in incoming:
            continue                                   # GitHub 沒改到的檔案：快轉不影響，保留你的改動
        target = remote_blob("origin/main", path)
        if os.path.isfile(path) and target and blob_of(path) == target:
            same.append((line[:2], path))
        else:
            conflicts.append(path)
    if conflicts:
        print("[STOP] GitHub 上有新版本，但下列檔案你也改過、而且內容不同（不會自動覆蓋）：")
        for p in conflicts:
            print(f"         {p}")
        print("       要保留你的版本：先 commit，再執行 git pull --rebase origin main；\n"
              "       要改用 GitHub 的版本：git checkout -- <檔案>（新檔案直接刪除）後再執行一次")
        return 1
    for status, path in same:                          # 內容已經跟 GitHub 最新版相同：還原後快轉
        if status == "??" or status[0] == "A":         # 新檔案（未追蹤 / 已 git add）：移除後由快轉帶回同樣內容
            git("rm", "-q", "--cached", "--ignore-unmatch", "--", path)
            os.remove(path)
        else:
            git("checkout", "HEAD", "--", path)
    git("merge", "-q", "--ff-only", "origin/main")
    n = int(out("rev-list", "--count", f"{head}..{remote}"))
    print(f"[OK] 已從 GitHub 更新 {n} 個 commit" + (f"（{len(same)} 個檔案內容本來就相同）" if same else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
