"""
判斷這次推送到 main 要不要自動發佈 exe（.github/workflows/build.yml 執行；也可以在本機執行看結果，不會改任何東西）：

    python tools/release_check.py

  1. APP_VERSION 比 GitHub 上所有 vXX tag 都新 → 要發佈
     （只比「有沒有同名 tag」不夠：版本還原成舊版時，舊版可能沒有 tag，會把舊程式發佈成最新版）
  2. GitHub 的 main 目前已經是別的版本 → 不發佈（打包要好幾分鐘，這段時間修改可能已經被還原）
  在 GitHub Actions 裡會把 release=true/false 與 tag=vXX 寫進 GITHUB_OUTPUT。
  回傳 0 = 判斷完成；1 = 錯誤（讀不到版本號或連不到 GitHub）
"""
import os
import re
import subprocess
import sys

MAIN_FILE = "Cisco_Log_Analysis.py"


def git(*args: str) -> str:
    r = subprocess.run(["git", *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       stdin=subprocess.DEVNULL)
    if r.returncode != 0:
        sys.exit(f"[ERROR] git {' '.join(args)}：{r.stderr.strip()}")
    return r.stdout


def version_of(source: str) -> int:
    m = re.search(r'^APP_VERSION = "V(\d+)"', source, re.M)
    if not m:
        sys.exit(f"[ERROR] {MAIN_FILE} 找不到 APP_VERSION")
    return int(m[1])


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    with open(MAIN_FILE, encoding="utf-8") as f:
        version = version_of(f.read())
    released = [int(n) for n in re.findall(r"refs/tags/v(\d+)$", git("ls-remote", "--tags", "origin"), re.M)]
    latest = max(released, default=0)
    git("fetch", "-q", "--depth=1", "origin", "main")
    on_main = version_of(git("show", f"FETCH_HEAD:{MAIN_FILE}"))
    if version <= latest:
        release, why = False, f"V{version} 沒有比已發佈的 v{latest} 新"
    elif on_main != version:
        release, why = False, f"main 目前已經是 V{on_main}"
    else:
        release, why = True, f"上一個發佈的版本是 v{latest}"
    print(f"V{version}：{'要發佈' if release else '不發佈'}（{why}）")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write(f"release={str(release).lower()}\ntag=v{version}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
