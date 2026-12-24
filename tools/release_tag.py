"""
建立版本 tag（V28）：push_release_tag.bat 在隱私檢查通過後執行，決定這次要不要推 tag。

    python tools/release_tag.py v28

  1. GitHub 已經有這個 tag → 不再推送（Release 已發布；要發布新的修正請把 APP_VERSION 改成下一版）
     回傳 2，並顯示該 tag 指向的 commit
  2. 只有你的電腦有這個 tag，但它指向舊的 commit（例：之前推送失敗留下的）→ 刪掉重建在目前的 commit
  3. 沒有這個 tag → 在目前的 commit 建立 annotated tag
  回傳 0 = 可以推送；1 = 錯誤；2 = 已發布、不用推送
"""
import re
import subprocess
import sys


def _utf8_output():
    """輸出被導向（管線 / 檔案，例：CI）時用 UTF-8；在命令提示字元視窗中由 Python 直接寫入主控台，不受影響。"""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure") and not stream.isatty():
            stream.reconfigure(encoding="utf-8", errors="replace")


_utf8_output()


def git(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    r = subprocess.run(["git", *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       stdin=subprocess.DEVNULL)
    if check and r.returncode != 0:
        print(f"[ERROR] git {' '.join(args)}：{r.stderr.strip()}")
        sys.exit(1)
    return r


def commit_of(ref: str) -> str:
    return git("rev-parse", "-q", "--verify", f"{ref}^{{commit}}", check=False).stdout.strip()


def main(argv=None) -> int:
    """
    檢查版本號 → 確認 GitHub 上還沒有同名 tag → 在目前的 commit 建立 annotated tag（不推送）。
    回傳 0 = 可以推送、1 = 有錯、2 = GitHub 已有這個版本，不用推。
    """
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1 or not re.fullmatch(r"v\d+", argv[0]):
        print("用法：python tools/release_tag.py v28")
        return 1
    tag = argv[0]
    head = commit_of("HEAD")
    remote = git("ls-remote", "--tags", "origin", f"refs/tags/{tag}", f"refs/tags/{tag}^{{}}", check=False)
    if remote.returncode != 0:
        print(f"[ERROR] 連不到 GitHub：{remote.stderr.strip()}")
        return 1
    refs = dict(reversed(line.split("\t")) for line in remote.stdout.splitlines() if "\t" in line)
    if refs:
        target = refs.get(f"refs/tags/{tag}^{{}}") or refs.get(f"refs/tags/{tag}")
        where = "目前的 commit" if target == head else f"commit {target[:7]}（不是目前的 {head[:7]}）"
        print(f"[INFO] GitHub 已經有 {tag}（指向{where}），Release 已發布，這次不推送。")
        if target != head:
            print("       要發布新的修正：把 Cisco_Log_Analysis.py 的 APP_VERSION 改成下一版（例：V33），"
                  "commit 推送後再執行一次")
        return 2
    local = commit_of(f"refs/tags/{tag}")
    if local and local != head:
        print(f"[INFO] 你的電腦上有舊的 {tag}（指向 {local[:7]}，GitHub 上沒有）→ 改建在目前的 commit {head[:7]}")
        git("tag", "-d", tag)
        local = ""
    if not local:
        git("tag", "-a", tag, "-m", tag)
        print(f"[OK] 已建立 {tag} → {head[:7]}")
    else:
        print(f"[OK] {tag} 已在目前的 commit {head[:7]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
