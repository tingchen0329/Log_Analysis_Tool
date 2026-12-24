"""
組出網頁版的靜態網站（GitHub Pages 與本機測試共用）。

    python web/build_site.py [輸出資料夾，預設 _site]

產出內容（全部自行託管，不連任何 CDN；公司網路常擋 jsDelivr 等外部來源）：
    _site/index.html              介面
    _site/worker.js               Module Web Worker：在瀏覽器內執行 Python
    _site/Cisco_Log_Analysis.py   與桌面版 / exe 完全相同的解析引擎
    _site/pyodide/                Pyodide 執行環境（從 npm registry 下載，比對 sha512）
    _site/wheels/                 openpyxl / et_xmlfile wheel + manifest.json
    _site/sw.js                   離線快取（Service Worker）：版本 = 全部檔案內容的雜湊，檔案清單自動產生

本機預覽：python -m http.server -d _site 8000，再開 http://localhost:8000/
（不能直接雙擊 index.html：瀏覽器不允許 file:// 頁面啟動 Web Worker）
"""
import base64
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import urllib.request

PYODIDE_VERSION = "314.0.8"
PYODIDE_SHA512 = "74Wq1kXOC+CCEzAfxuRAO701nAcCMLjf8NrwvWpu8S41dVMXwXmLQ05dYB+F4e46AdnGo0oq7YHSVUpHsoarLQ=="
PYODIDE_FILES = ("pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, "web")


def fetch_pyodide(dest: str):
    url = f"https://registry.npmjs.org/pyodide/-/pyodide-{PYODIDE_VERSION}.tgz"
    print(f"下載 {url}")
    with urllib.request.urlopen(url, timeout=120) as r:
        data = r.read()
    digest = base64.b64encode(hashlib.sha512(data).digest()).decode()
    if digest != PYODIDE_SHA512:
        sys.exit(f"Pyodide 套件 sha512 不符：{digest}")
    os.makedirs(dest, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        for name in PYODIDE_FILES:
            member = tar.extractfile(f"package/{name}")
            if member is None:
                sys.exit(f"Pyodide 套件缺少 {name}")
            with open(os.path.join(dest, name), "wb") as f:
                f.write(member.read())


def fetch_wheels(dest: str):
    os.makedirs(dest, exist_ok=True)
    subprocess.run([sys.executable, "-m", "pip", "download", "--quiet", "--no-deps", "--only-binary=:all:",
                    "-r", os.path.join(WEB, "requirements-web.txt"), "-d", dest], check=True)
    wheels = sorted(f for f in os.listdir(dest) if f.endswith(".whl"))
    if not any(w.startswith("openpyxl-") for w in wheels):
        sys.exit("找不到 openpyxl wheel")
    with open(os.path.join(dest, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump({"wheels": wheels}, f)


def write_service_worker(out: str):
    """sw.js：把網站全部檔案列入離線快取；BUILD_ID = 檔案內容雜湊（網站有任何變更，瀏覽器就會更新快取）。"""
    files = sorted(os.path.relpath(os.path.join(d, f), out).replace(os.sep, "/")
                   for d, _, fs in os.walk(out) for f in fs
                   if not f.startswith(".") and not f.endswith(".mp4"))        # 影片要看才下載，不佔離線快取
    digest = hashlib.sha256()
    for rel in files:
        digest.update(rel.encode())
        with open(os.path.join(out, rel), "rb") as fh:
            digest.update(hashlib.sha256(fh.read()).digest())
    src = open(os.path.join(WEB, "sw.js"), encoding="utf-8").read()
    src = src.replace("__BUILD_ID__", digest.hexdigest()[:12]).replace(
        "__FILES__", json.dumps(["./"] + [f"./{rel}" for rel in files]))
    with open(os.path.join(out, "sw.js"), "w", encoding="utf-8") as fh:
        fh.write(src)


def main(out: str = "_site"):
    out = os.path.abspath(out)
    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(out)
    fetch_pyodide(os.path.join(out, "pyodide"))
    fetch_wheels(os.path.join(out, "wheels"))
    for name in ("index.html", "worker.js", "tutorial.html"):
        shutil.copy2(os.path.join(WEB, name), out)
    shutil.copytree(os.path.join(WEB, "tutorial"), os.path.join(out, "tutorial"), ignore=shutil.ignore_patterns("*.gif"))
    shutil.copy2(os.path.join(ROOT, "Cisco_Log_Analysis.py"), out)
    open(os.path.join(out, ".nojekyll"), "w").close()
    write_service_worker(out)
    size = sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(out) for f in fs)
    print(f"完成：{out}（{size / 1024 / 1024:.1f} MB）")


if __name__ == "__main__":
    main(*sys.argv[1:2])
