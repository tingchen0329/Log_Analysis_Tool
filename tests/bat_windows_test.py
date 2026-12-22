"""
Windows 實機測試兩個推送腳本（V28，由 .github/workflows/bat-test.yml 在 windows-latest 執行）。

用暫存資料夾裡的 bare repo 當作 GitHub（路徑含 tingchen0329/Log_Analysis_Tool.git，讓 push_release_tag.bat 認得），
不會連到真正的 GitHub、不需要帳號或 Token。每個情境都用檔案餵入鍵盤輸入（commit 訊息、tag、pause）。

    python tests/bat_windows_test.py                  測目前的 .bat
    python tests/bat_windows_test.py --old <commit>   另外用舊版 .bat 跑同樣情境（對照用，預期失敗）

舊版 push_to_github.bat 用 cmd 的 set /p 讀輸入，而 set /p 在 chcp 65001 下讀不到導向的輸入（只有鍵盤可以），
所以對照時把舊版的 set /p 兩行拿掉，改由環境變數 MSG / TAG 帶入同樣的內容；其餘每一行都是舊版原文。

只能在 Windows 執行（需要 cmd.exe）；其他平台直接略過。
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DENY_WORD = "ACMEQZ"                      # 假的客戶關鍵字（只寫在測試 repo 的 privacy_denylist.txt）
SPECIAL_MSG = 'fix(V99): 測試 "引號" & | < > ^ 100% ! (括號) 完成'
ENV = dict(os.environ, GIT_TERMINAL_PROMPT="0")


def run(cmd, cwd, check=True, **kw):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, env=ENV, **kw)
    if check and r.returncode != 0:
        raise RuntimeError(f"{cmd} 失敗：{r.stderr.decode('utf-8', 'replace')}")
    return r.stdout.decode("utf-8", "replace").strip()


def git(cwd, *args, check=True):
    return run(["git", *args], cwd, check=check)


class Sandbox:
    """一個假的 GitHub（bare repo）+ 使用者電腦上的 repo + 另一份 clone（模擬在別處推送）。"""

    def __init__(self, bats: dict, version="V99"):
        self.tmp = tempfile.mkdtemp(prefix="bat_test_")
        self.last = ""
        bare = os.path.join(self.tmp, "tingchen0329", "Log_Analysis_Tool.git")
        os.makedirs(bare)
        git(bare, "init", "-q", "--bare", "-b", "main")
        self.url = "file:///" + bare.replace("\\", "/")
        self.repo = os.path.join(self.tmp, "Log_Analysis_Tool_v21")
        git(self.tmp, "clone", "-q", self.url, self.repo)
        for d in (self.repo,):
            git(d, "config", "user.name", "tester")
            git(d, "config", "user.email", "tester@example.com")
            git(d, "config", "commit.gpgsign", "false")
            git(d, "config", "tag.gpgsign", "false")
        shutil.copytree(os.path.join(ROOT, "tools"), os.path.join(self.repo, "tools"),
                        ignore=shutil.ignore_patterns("__pycache__"))
        for name in (".gitattributes", "privacy_denylist.example"):
            shutil.copy(os.path.join(ROOT, name), self.repo)
        for name, data in bats.items():
            with open(os.path.join(self.repo, name), "wb") as f:
                f.write(data)
        self.write(".gitignore", "privacy_denylist.txt\n*.log\n__pycache__/\n")
        self.write("Cisco_Log_Analysis.py", f'APP_VERSION = "{version}"\n')
        self.write("privacy_denylist.txt", f"# 測試用\n{DENY_WORD}\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "init")
        git(self.repo, "push", "-q", "origin", "HEAD:main")

    def write(self, rel, text):
        with open(os.path.join(self.repo, rel), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)

    def commit(self, msg):
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", msg)

    def push_elsewhere(self):
        other = os.path.join(self.tmp, "other")
        git(self.tmp, "clone", "-q", self.url, other)
        with open(os.path.join(other, "from_github.md"), "w", encoding="utf-8") as f:
            f.write("pushed elsewhere\n")
        git(other, "add", "-A")
        git(other, "-c", "user.name=o", "-c", "user.email=o@example.com", "commit", "-q", "-m", "elsewhere")
        git(other, "push", "-q", "origin", "HEAD:main")

    def bat(self, name, *lines):
        """執行 .bat，鍵盤輸入由檔案餵入（UTF-8、CRLF），同樣內容也放在 MSG / TAG（舊版對照用）；回傳（結束代碼, 畫面輸出）。"""
        feed = os.path.join(self.tmp, "input.txt")
        with open(feed, "w", encoding="utf-8", newline="\r\n") as f:
            f.write("\n".join([*lines, "", "", ""]))
        with open(feed, "rb") as stdin:
            env = dict(ENV, MSG=lines[0] if lines else "", TAG=lines[1] if len(lines) > 1 else "")
            r = subprocess.run(["cmd", "/d", "/c", os.path.join(self.repo, name)], cwd=self.repo, stdin=stdin,
                               capture_output=True, env=env, timeout=180)
        self.last = (r.stdout + r.stderr).decode("utf-8", "replace")
        return r.returncode, self.last

    def remote(self, *args):
        return git(self.tmp, "--git-dir", self.url[8:], *args, check=False)

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


def scenarios(bats):
    """每個情境回傳（名稱, 是否通過, 說明）。"""
    out = []

    def case(title, fn):
        box = Sandbox(bats)
        try:
            ok, detail = fn(box)
        except Exception as e:                         # 情境本身出錯也算不通過
            ok, detail = False, f"例外：{e}"
        finally:
            box.close()
        if not ok and box.last:                        # 失敗時附上畫面輸出最後幾行，方便判斷原因
            detail += "\n      " + "\n      ".join(box.last.strip().splitlines()[-14:])
        out.append((title, ok, detail))

    def special_message(b):
        b.write("app.py", "x = 1\n")
        code, text = b.bat("push_to_github.bat", SPECIAL_MSG, "")
        got = b.remote("log", "-1", "--format=%s", "main")
        return code == 0 and got == SPECIAL_MSG, f"exit={code}；GitHub 上的 commit 訊息：{got!r}"

    def tag_ok(b):
        b.write("app.py", "x = 2\n")
        code, text = b.bat("push_to_github.bat", "add tag", "v99")
        tags = b.remote("tag", "--list")
        return code == 0 and "v99" in tags.split(), f"exit={code}；GitHub 上的 tag：{tags or '（無）'}"

    def bad_tag(b):
        b.write("app.py", "x = 3\n")
        marker = os.path.join(b.repo, "HACKED.txt")
        code, text = b.bat("push_to_github.bat", "bad tag", "v1 & echo x> HACKED.txt")
        tags = b.remote("tag", "--list")
        ok = code != 0 and not tags and not os.path.exists(marker)
        return ok, f"exit={code}；GitHub 上的 tag：{tags or '（無）'}；注入的指令{'有' if os.path.exists(marker) else '沒有'}被執行"

    def github_newer(b):
        b.push_elsewhere()
        b.write("app.py", "x = 4\n")
        code, text = b.bat("push_to_github.bat", "after sync", "")
        log = b.remote("log", "--format=%s", "main").splitlines()
        return code == 0 and log[:2] == ["after sync", "elsewhere"], f"exit={code}；GitHub main 最新兩筆：{log[:2]}"

    def privacy_stop(b):
        b.write("notes.md", f"customer {DENY_WORD} core switch\n")
        before = b.remote("rev-parse", "main")
        code, text = b.bat("push_to_github.bat", "leak", "")
        after = b.remote("rev-parse", "main")
        return code != 0 and before == after, f"exit={code}；GitHub main {'沒變' if before == after else '被推送了'}"

    def not_main(b):
        git(b.repo, "checkout", "-q", "-b", "feature")
        b.write("app.py", "x = 5\n")
        code, text = b.bat("push_to_github.bat", "on feature", "")
        heads = b.remote("branch", "--list")
        return code != 0 and "feature" not in heads, f"exit={code}；GitHub 分支：{heads.split()}"

    def release_new(b):
        code, text = b.bat("push_release_tag.bat")
        target = b.remote("rev-parse", "v99^{commit}")
        head = git(b.repo, "rev-parse", "HEAD")
        return code == 0 and target == head, f"exit={code}；GitHub v99 → {target[:7] or '（無）'}，HEAD {head[:7]}"

    def release_stale_local(b):
        git(b.repo, "tag", "-a", "v99", "-m", "v99")          # 之前推送失敗留下的舊 tag
        b.write("app.py", "fixed = True\n")
        b.commit("more fixes")
        git(b.repo, "push", "-q", "origin", "HEAD:main")
        code, text = b.bat("push_release_tag.bat")
        target = b.remote("rev-parse", "v99^{commit}")
        head = git(b.repo, "rev-parse", "HEAD")
        return code == 0 and target == head, f"exit={code}；GitHub v99 → {target[:7] or '（無）'}，HEAD {head[:7]}"

    def release_already(b):
        git(b.repo, "tag", "-a", "v99", "-m", "v99")
        git(b.repo, "push", "-q", "origin", "v99")
        released = b.remote("rev-parse", "v99^{commit}")
        b.write("app.py", "after = True\n")
        b.commit("after release")
        git(b.repo, "push", "-q", "origin", "HEAD:main")
        code, text = b.bat("push_release_tag.bat")
        target = b.remote("rev-parse", "v99^{commit}")
        ok = code == 0 and target == released and "already released" in text
        return ok, f"exit={code}；GitHub v99 仍指向 {target[:7]}（發布時 {released[:7]}）"

    case("commit 訊息含 \" & | < > ^ % ! ( ) 與中文", special_message)
    case("輸入版本 tag v99 → 推上 GitHub", tag_ok)
    case("tag 輸入夾帶指令（v1 & echo ...）→ 拒絕、不執行", bad_tag)
    case("GitHub 已有較新的 commit → 先同步再推送", github_newer)
    case("含客戶關鍵字 → 隱私檢查擋下、不推送", privacy_stop)
    case("不在 main 分支 → 停止", not_main)
    case("release：建立 v99 並推送", release_new)
    case("release：本機有舊的 v99（GitHub 沒有）→ 改建在目前 commit", release_stale_local)
    case("release：GitHub 已發布 v99 → 不再推送", release_already)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--old", help="另外用這個 commit 的 .bat 跑同樣情境（對照用）")
    args = ap.parse_args(argv)
    if os.name != "nt":
        print("略過：需要 Windows 的 cmd.exe")
        return 0
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    names = ("push_to_github.bat", "push_release_tag.bat")
    current = {n: open(os.path.join(ROOT, n), "rb").read() for n in names}
    failed = 0
    diag = tempfile.mkdtemp()
    with open(os.path.join(diag, "d.bat"), "w", newline="\r\n") as f:
        f.write("@echo off\nset /p A=\necho A=[%A%]\nchcp 65001 >nul\nset /p B=\necho B(chcp_65001)=[%B%]\n")
    with open(os.path.join(diag, "d2.bat"), "w", newline="\r\n") as f:
        f.write("@echo off\nchcp 65001 >nul\n"
                "python -c \"import subprocess as s;s.run(['git','--version'],capture_output=True);print('D=['+input()+']')\"\n"
                "python -c \"import subprocess as s;s.run(['git','--version'],capture_output=True,stdin=s.DEVNULL);"
                "print('E=['+input()+']')\"\n"
                "py -3 -c \"print('F=['+input()+']')\"\n")
    with open(os.path.join(diag, "d3.bat"), "w", newline="\r\n") as f:
        f.write("@echo off\n"
                "python -c \"import subprocess as s;s.run(['git','--version'],capture_output=True);print('G=['+input()+']')\"\n"
                "py -3 -c \"print('H=['+input()+']')\"\n")
    with open(os.path.join(diag, "in.txt"), "w", newline="\r\n") as f:
        f.write("one\ntwo\nthree\n")
    for name in ("d.bat", "d2.bat", "d3.bat"):
        with open(os.path.join(diag, "in.txt"), "rb") as stdin:
            r = subprocess.run(["cmd", "/d", "/c", os.path.join(diag, name)], stdin=stdin, capture_output=True)
        print(f"診斷 {name}（導向的鍵盤輸入）：", r.stdout.decode("utf-8", "replace").split(),
              (r.stderr.decode("utf-8", "replace").strip().splitlines() or [""])[-1])
    print("== 目前版本的 .bat ==")
    for title, ok, detail in scenarios(current):
        failed += not ok
        print(f"[{'PASS' if ok else 'FAIL'}] {title}：{detail}")
    if args.old:
        old = {n: subprocess.run(["git", "show", f"{args.old}:{n}"], cwd=ROOT, capture_output=True, check=True).stdout
               for n in names}
        keep = [ln for ln in old["push_to_github.bat"].split(b"\r\n")
                if not ln.startswith((b'set "MSG="', b"set /p MSG=", b'set "TAG="', b"set /p TAG="))]
        old["push_to_github.bat"] = b"\r\n".join(keep)          # 輸入改由環境變數帶入（見檔頭說明）
        print(f"\n== 對照：舊版 .bat（{args.old}，只供比較，不影響結果）==")
        for title, ok, detail in scenarios(old):
            print(f"[{'PASS' if ok else 'FAIL'}] {title}：{detail}")
    print(f"\n目前版本：{'全部通過' if not failed else f'{failed} 個情境失敗'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
