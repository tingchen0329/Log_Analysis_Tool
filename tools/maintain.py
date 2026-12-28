"""
每週維護檢查：一個指令跑完全部自動檢查，最後列出需要處理的項目。只檢查，不修改任何檔案。

    python tools/maintain.py            完整檢查（約 15 分鐘），每週維護用
    python tools/maintain.py --quick    快速檢查（約 1 分鐘），改完程式後用

檢查項目：
  1. 語法與沒用到的 import（pyflakes）
  2. 沒用的程式碼：只有定義、沒有任何地方使用的函式 / 常數 / JS 名稱 / CSS / 圖示變數
  3. 單元測試：每次用不同的順序、時區、雜湊種子、日期重複跑，找出「有時候會失敗」的測試
     GUI：用真的視窗跑完五種功能與出錯情況
  4. 壞 Log 測試：tests/fuzz_logs.py（當機、吞掉的例外、超長單行卡住）
  5. 拓樸圖與設定比對頁面：tests/browser_check.py（用瀏覽器照步驟操作）、tests/browser_monkey.py（隨機亂按 4 分鐘）
  6. 網頁版：組出網站並跑煙霧測試

少了選用工具（pyflakes、playwright、node、faketime、xvfb-run）時略過該項並標示，不算失敗。
"""
import argparse
import ast
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAIN = os.path.join(ROOT, "Cisco_Log_Analysis.py")
# 由外部呼叫或框架規定的名稱，在主程式裡看起來「沒人用」是正常的
KNOWN = {"health_items",             # web/worker.js 使用
         "HEALTH_SHEETS",            # 報表分頁順序，測試用來核對
         "TOPOLOGY_HTML", "CONFIGDIFF_HTML"}
DATES = ("2028-02-29 12:00:00", "2027-01-01 00:00:30", "2030-12-31 23:59:00", "2026-03-01 08:00:00")
ZONES = ("UTC", "Asia/Taipei", "America/Los_Angeles", "Pacific/Kiritimati")


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def run(cmd, timeout=1800, **env):
    """執行子程式，回傳（結束碼, 輸出）。"""
    try:
        r = subprocess.run(cmd, cwd=ROOT, env=dict(os.environ, PYTHONIOENCODING="utf-8", **env), timeout=timeout,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    except subprocess.TimeoutExpired:
        return 1, f"超過 {timeout} 秒沒有結束"
    return r.returncode, r.stdout.decode("utf-8", errors="replace")


# ── 1. 語法 ──────────────────────────────────────────────────────────────────
def check_syntax(_quick):
    if run([sys.executable, "-m", "pyflakes", "--version"])[0]:
        return None, "沒有安裝 pyflakes（pip install pyflakes）"
    files = [MAIN] + [os.path.join(ROOT, d, f) for d in ("tools", "tests", "web")
                      for f in sorted(os.listdir(os.path.join(ROOT, d))) if f.endswith(".py")]
    code, out = run([sys.executable, "-m", "pyflakes", *files])
    return code == 0, out.strip() or f"{len(files)} 個檔案"


# ── 2. 沒用的程式碼 ──────────────────────────────────────────────────────────
def dead_python(src):
    """主程式中只出現過一次（= 只有定義）的函式、類別、模組常數、dataclass 欄位。"""
    code = re.sub(r'(TOPOLOGY_HTML|CONFIGDIFF_HTML) = r""".*?"""', r"\1 = 0", src, flags=re.S)
    names = []
    tree = ast.parse(code)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            names.append(node.name)
    for node in tree.body + [x for c in tree.body if isinstance(c, ast.ClassDef) for x in c.body]:
        targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
        names += [e.id for t in targets for e in ast.walk(t) if isinstance(e, ast.Name)]
    text = re.sub(r"(?m)#.*$", "", code)                     # 註解裡提到的不算使用
    return sorted({n for n in names if not n.startswith("__") and n not in KNOWN
                   and len(re.findall(rf"\b{n}\b", text)) == 1})


def dead_web(html):
    """網頁中沒人用的 JS 名稱、CSS class / id、CSS 變數。"""
    script = "\n".join(re.findall(r"<script>(.*?)</script>", html, re.S))
    css = "\n".join(re.findall(r"<style>(.*?)</style>", html, re.S))
    body = re.sub(r"<style>.*?</style>", "", html, flags=re.S)
    has = lambda word, text: re.search(rf"(?<![\w-]){re.escape(word)}(?![\w-])", text)
    names = set(re.findall(r"\b(?:const|let|var|function)\s+(\w+)", script))
    out = [f"JS {n}" for n in sorted(names) if len(re.findall(rf"\b{n}\b", script)) == 1]
    rules = re.sub(r"\{[^}]*\}", "{}", css)
    out += [f"CSS {c}" for c in sorted(set(re.findall(r"[.#](-?[a-zA-Z_][\w-]*)", rules))) if not has(c, body)]
    out += [f"CSS 變數 {v}" for v in sorted(set(re.findall(r"(--[\w-]+)\s*:", css)))
            if f"var({v}" not in html and not has(v[2:], body)]
    return out


def check_dead(_quick):
    src = read(MAIN)
    found = [f"主程式：{n}" for n in dead_python(src)]
    for name, label in (("TOPOLOGY_HTML", "拓樸頁"), ("CONFIGDIFF_HTML", "設定比對頁")):
        page = src[src.index(f'{name} = r"""'):]
        found += [f"{label}：{x}" for x in dead_web(page[:page.index("</html>")])]
    found += [f"網頁版：{x}" for x in dead_web(read(os.path.join(ROOT, "web", "index.html")))]
    return not found, "\n".join(found) or "沒有找到"


# ── 3. 單元測試 ──────────────────────────────────────────────────────────────
def run_shuffled(seed):
    """（子程式內執行）以指定的隨機順序跑全部單元測試。"""
    def flat(suite):
        for t in suite:
            if isinstance(t, unittest.TestSuite):
                yield from flat(t)
            else:
                yield t
    tests = list(flat(unittest.TestLoader().discover(os.path.join(ROOT, "tests"))))
    random.Random(seed).shuffle(tests)
    result = unittest.TextTestRunner(verbosity=0).run(unittest.TestSuite(tests))
    return 0 if result.wasSuccessful() else 1


def check_tests(quick):
    rounds, bad, count = 1 if quick else 8, [], ""
    for i in range(rounds):
        fake = ["faketime", DATES[i % len(DATES)]] if i % 2 and shutil.which("faketime") else []
        env = {"TZ": ZONES[i % len(ZONES)], "PYTHONHASHSEED": str(i)}
        code, out = run([*fake, sys.executable, os.path.abspath(__file__), "--shuffled", str(i)], **env)
        how = f"第 {i + 1} 輪（順序 {i}、{env['TZ']}{'、日期 ' + fake[1] if fake else ''}）"
        if code:
            names = re.findall(r"^(?:FAIL|ERROR): (.+)$", out, re.M) or [out.strip()[-300:]]
            bad += [f"{how}：{n}" for n in names]
        ran, skip = re.search(r"^Ran (\d+) tests", out, re.M), re.search(r"skipped=(\d+)", out)
        count = (ran.group(1) if ran else "?") + " 個測試" + (f"（其中 {skip.group(1)} 個略過）" if skip else "")
    return not bad, "\n".join(bad) or f"{count} × {rounds} 輪"


def check_gui(quick):
    """GUI 需要 tkinter 與畫面：目前的 Python 沒有 tkinter 時換一個有的；Linux 沒有畫面時用虛擬畫面。"""
    pythons = [sys.executable] + [p for p in map(shutil.which, ("python3", "python3.12", "python3.11")) if p]
    python = next((p for p in pythons if run([p, "-c", "import tkinter, openpyxl"])[0] == 0), "")
    if not python:
        return None, "沒有 tkinter"
    display = []
    if sys.platform.startswith("linux") and not os.environ.get("DISPLAY"):
        if not shutil.which("xvfb-run"):
            return None, "沒有畫面，也沒有 xvfb-run"
        display = ["xvfb-run", "-a"]
    rounds = 1 if quick else 5
    for i in range(rounds):
        code, out = run([*display, python, "-m", "unittest", "discover", "-s", "tests", "-p", "test_gui.py"], 600)
        if code or "skipped=" in out:
            return False, out.strip()[-2000:]
    return True, f"{re.search(r'Ran ([0-9]+) tests', out).group(1)} 個測試 × {rounds} 輪"


# ── 4 ～ 6. 壞 Log、拓樸圖、網頁版 ─────────────────────────────────────────────
def check_fuzz(quick):
    fuzz = os.path.join(ROOT, "tests", "fuzz_logs.py")
    code, out = run([sys.executable, fuzz, "--long-lines", "--seconds", "20" if quick else "300"])
    return code == 0, out.strip() if code else out.strip().splitlines()[-1]


def check_browser(quick, script="browser_check.py", args=()):
    if quick:
        return None, "快速檢查不跑"
    if run([sys.executable, "-c", "import playwright"])[0]:
        return None, "沒有安裝 playwright（pip install playwright && playwright install chromium）"
    code, out = run([sys.executable, os.path.join(ROOT, "tests", script), *args])
    return code == 0, out.strip() if code else out.strip().splitlines()[-1]


def check_monkey(quick):
    return check_browser(quick, "browser_monkey.py", ["240"])


def check_web(quick):
    if quick:
        return None, "快速檢查不跑"
    if not shutil.which("node") or not shutil.which("npm"):
        return None, "沒有安裝 Node.js"
    with tempfile.TemporaryDirectory() as d:
        site = os.path.join(d, "_site")
        code, out = run([sys.executable, os.path.join(ROOT, "web", "build_site.py"), site])
        if code == 0:
            code, out = run(["node", "--no-warnings", os.path.join("web", "smoke_test.cjs"), site,
                             os.path.join("tests", "fixtures")])
    return code == 0, out.strip()[-1500:] if code else out.strip().splitlines()[-1]


CHECKS = (("語法", check_syntax), ("沒用的程式碼", check_dead), ("單元測試", check_tests), ("GUI", check_gui),
          ("壞 Log 測試", check_fuzz), ("拓樸圖", check_browser), ("亂按測試", check_monkey), ("網頁版", check_web))


def main():
    ap = argparse.ArgumentParser(description="每週維護檢查（只檢查，不修改檔案）")
    ap.add_argument("--quick", action="store_true", help="快速檢查，約 1 分鐘")
    ap.add_argument("--shuffled", type=int, help=argparse.SUPPRESS)
    args = ap.parse_args()
    if args.shuffled is not None:
        return run_shuffled(args.shuffled)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    failed = []
    for name, fn in CHECKS:
        t0 = time.perf_counter()
        ok, note = fn(args.quick)
        mark = "略過" if ok is None else "通過" if ok else "要處理"
        print(f"[{mark}] {name}（{time.perf_counter() - t0:.0f} 秒）：{note}", flush=True)
        if ok is False:
            failed.append(name)
    print("\n" + (f"需要處理：{'、'.join(failed)}" if failed else "全部通過"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
