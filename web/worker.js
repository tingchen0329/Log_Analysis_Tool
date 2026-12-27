// =============================================================================
// 網頁版 Python 執行端（Module Web Worker）
//
// 在瀏覽器內以 Pyodide 執行與桌面版完全相同的 Cisco_Log_Analysis.py：
//   1. 載入 ./pyodide/（自行託管，不連 CDN）
//   2. 把 wheels/manifest.json 列出的 openpyxl / et_xmlfile wheel 解壓到 site-packages（不用 micropip、不連外）
//   3. 載入 ./Cisco_Log_Analysis.py，呼叫 analyze_folder() 與 write_excel()
//      維護設備比對（V23）：呼叫 compare_any()（維護報表 / 介面健康檢查報表自動判斷）
//      介面健康檢查（V24）：呼叫 build_health() 與 write_health_excel()
//      拓樸解析（V27）：呼叫 build_topology() 與 topology_html()
//      設定比對（V36）：呼叫 analyze_config_diff() 與 config_diff_html()
//   4. 回傳 Excel bytes 與各分頁列數
// 解析結果快取（V27）：同一批檔案（檔名 + 大小 + 修改時間）只解析一次，分析 Log / 介面健康檢查 / 拓樸解析共用；
//   主執行緒帶 cached: true 時不再傳檔案內容。
// Log 只寫進瀏覽器記憶體內的虛擬檔案系統，不會上傳到任何伺服器。
//
// Pyodide 314 起不支援 classic worker，index.html 必須以 new Worker(url, { type: "module" }) 啟動。
//
// 訊息格式
//   主執行緒 → worker：{ type: "analyze", key, cached, withHealth, files: [{ name, data: ArrayBuffer }] }
//                      { type: "health" | "topology", key, cached, files }
//                      { type: "compare", old: { name, data }, new: { name, data } }
//                      { type: "configdiff", old: [{ name, data }], new: [{ name, data }] }
//   worker → 主執行緒：status / ready / log / progress / done（withHealth 時含 health）/ compared / health-done /
//                      topology-done / configdiff-done / error（含 job）/ fatal
// =============================================================================

import { loadPyodide } from "./pyodide/pyodide.mjs";

const BASE = new URL(".", import.meta.url);
const send = (type, data = {}, transfer = []) => self.postMessage({ type, ...data }, transfer);

// analyze_folder / write_excel / build_sheets / compare_any（AnyCompare）/ build_health / write_health_excel /
// health_items / health_log_lines / build_topology / topology_html / analyze_config_diff / config_diff_html 為桌面版既有介面；若修改其參數，需同步修改這裡
const PY_HELPER = `
import json
import Cisco_Log_Analysis as cla

_cache = {"key": None}

def has_cache(key):
    return key is not None and _cache.get("key") == key

def parse(folder, key, log, progress):
    devices, aps, results = cla.analyze_folder(folder, log=log, progress=progress)
    _cache.clear()
    _cache.update(key=key, devices=devices, aps=aps, results=results)

def _health(out_path, log):
    hr = cla.build_health(_cache["results"])
    for line in cla.health_log_lines(hr):
        log(line)
    cla.write_health_excel(out_path, hr)
    return {"stats": hr.stats(), "devices": cla.health_items(hr), "fileName": cla.default_health_name(),
            "logEvents": hr.log.counts() if hr.log else None}

def run_web(out_path, health_out, log):
    devices, aps, results = _cache["devices"], _cache["aps"], _cache["results"]
    cla.write_excel(out_path, devices, aps)
    sheets = cla.build_sheets(devices, aps)
    return json.dumps({
        "sheets": [[name, len(rows)] for name, (_cols, rows) in sheets.items()],
        "devices": len(devices),
        "aps": len(aps),
        "files": [{"source": r.source, "type": r.dev_type, "summary": r.summary,
                   "error": r.error, "seconds": round(r.seconds, 3)} for r in results],
        "health": _health(health_out, log) if health_out else None,
    }, ensure_ascii=False)

def run_health(out_path, log):
    return json.dumps(_health(out_path, log), ensure_ascii=False)

def run_topology(log):
    topo = cla.build_topology(_cache["results"])
    for line in cla.topology_log_lines(topo):
        log(line)
    return json.dumps({"stats": topo["stats"], "noNeighbor": topo["no_neighbor"], "html": cla.topology_html(topo),
                       "fileName": cla.default_topology_name()}, ensure_ascii=False)

def run_config_diff(old_dir, new_dir, log, progress):
    diff = cla.analyze_config_diff(old_dir, new_dir, log=log, progress=progress)
    return json.dumps({"stats": diff["stats"], "attention": sum(d["attention"] for d in diff["devices"]),
                       "html": cla.config_diff_html(diff), "fileName": cla.default_config_diff_name()}, ensure_ascii=False)

def run_compare(old_path, new_path, out_path):
    # 維護報表 / 介面健康檢查報表自動判斷（compare_any）
    try:
        r = cla.compare_any(old_path, new_path)
    except cla.CompareError as e:
        return json.dumps({"error": str(e)}, ensure_ascii=False)
    r.write(out_path)
    return json.dumps({
        "kind": r.kind,
        "summary": r.summary(),
        "counts": [list(c) for c in r.counts()],
        "items": r.items(),
        "lines": r.log_lines(),
        "fileName": r.default_name(),
    }, ensure_ascii=False)

`;

async function fetchBytes(path) {
  const res = await fetch(new URL(path, BASE));
  if (!res.ok) throw new Error(`無法下載 ${path}（HTTP ${res.status}）`);
  return new Uint8Array(await res.arrayBuffer());
}

async function boot() {
  send("status", { text: "載入 Python 執行環境…" });
  const pyodide = await loadPyodide({
    indexURL: new URL("./pyodide/", BASE).href,
    stdout: (text) => send("log", { text }),
    stderr: (text) => send("log", { text }),
  });

  send("status", { text: "安裝 openpyxl…" });
  const manifest = JSON.parse(new TextDecoder().decode(await fetchBytes("./wheels/manifest.json")));
  pyodide.FS.mkdirTree("/wheels");
  for (const whl of manifest.wheels) {
    pyodide.FS.writeFile(`/wheels/${whl}`, await fetchBytes(`./wheels/${whl}`));
  }
  pyodide.runPython(`
import os, site, zipfile
for _name in sorted(os.listdir("/wheels")):
    with zipfile.ZipFile(os.path.join("/wheels", _name)) as _z:
        _z.extractall(site.getsitepackages()[0])
`);

  send("status", { text: "載入解析引擎…" });
  pyodide.FS.mkdirTree("/app");
  pyodide.FS.writeFile("/app/Cisco_Log_Analysis.py", await fetchBytes("./Cisco_Log_Analysis.py"));
  pyodide.runPython('import sys\nsys.path.insert(0, "/app")\n' + PY_HELPER);

  const version = pyodide.runPython("cla.APP_VERSION");
  send("ready", { version });
  const g = (name) => pyodide.globals.get(name);
  return { pyodide, hasCache: g("has_cache"), parse: g("parse"), runWeb: g("run_web"), runCompare: g("run_compare"),
           runHealth: g("run_health"), runTopology: g("run_topology"), runConfigDiff: g("run_config_diff") };
}

function resetDir(FS, dir) {
  FS.mkdirTree(dir);
  for (const name of FS.readdir(dir)) {
    if (name !== "." && name !== "..") FS.unlink(`${dir}/${name}`);
  }
}

const logFn = (text) => send("log", { text: String(text) });

// 分析 Log / 介面健康檢查 / 拓樸解析共用：同一批檔案只解析一次（Log 寫入 /logs → 解析 → 清除記憶體中的 Log）
function ensureParsed(engine, msg) {
  if (engine.hasCache(msg.key)) {
    if (msg.cached) send("log", { text: "沿用上次解析結果（同一批檔案，不重新解析）" });
    return;
  }
  if (msg.cached) throw new Error("找不到上次的解析結果，請重新按一次");
  const FS = engine.pyodide.FS;
  resetDir(FS, "/logs");
  for (const f of msg.files || []) {
    FS.writeFile(`/logs/${f.name.replace(/[\\/]/g, "_")}`, new Uint8Array(f.data));
  }
  try {
    engine.parse("/logs", msg.key, logFn, (done, total) => send("progress", { done, total }));
  } finally {
    resetDir(FS, "/logs");
  }
}

function readOut(FS, path) {
  const bytes = FS.readFile(path);
  FS.unlink(path);
  return bytes.buffer;
}

async function analyze(engine, msg) {
  ensureParsed(engine, msg);
  const FS = engine.pyodide.FS;
  FS.mkdirTree("/out");
  const result = JSON.parse(engine.runWeb("/out/report.xlsx", msg.withHealth ? "/out/health.xlsx" : "", logFn));
  const xlsx = readOut(FS, "/out/report.xlsx");
  const transfer = [xlsx];
  if (result.health) {
    result.health.xlsx = readOut(FS, "/out/health.xlsx");
    transfer.push(result.health.xlsx);
  }
  send("done", { ...result, key: msg.key, xlsx }, transfer);
}

async function health(engine, msg) {
  ensureParsed(engine, msg);
  engine.pyodide.FS.mkdirTree("/out");
  const result = JSON.parse(engine.runHealth("/out/health.xlsx", logFn));
  const xlsx = readOut(engine.pyodide.FS, "/out/health.xlsx");
  send("health-done", { ...result, key: msg.key, xlsx }, [xlsx]);
}

async function topology(engine, msg) {
  ensureParsed(engine, msg);
  send("topology-done", { ...JSON.parse(engine.runTopology(logFn)), key: msg.key });
}

// 設定比對：改前 / 改後各自一個資料夾；不使用、也不影響上面的解析快取
async function configDiff(engine, msg) {
  const FS = engine.pyodide.FS;
  const dirs = [["/cfg/old", msg.old], ["/cfg/new", msg.new]];
  try {
    for (const [dir, files] of dirs) {
      resetDir(FS, dir);
      for (const f of files) FS.writeFile(`${dir}/${f.name.replace(/[\\/]/g, "_")}`, new Uint8Array(f.data));
    }
    const result = engine.runConfigDiff("/cfg/old", "/cfg/new", logFn, (done, total) => send("progress", { done, total }));
    send("configdiff-done", JSON.parse(result));
  } finally {
    for (const [dir] of dirs) resetDir(FS, dir);
  }
}

async function compare(engine, oldFile, newFile) {
  const { pyodide, runCompare } = engine;
  const FS = pyodide.FS;
  const paths = [];
  for (const [dir, f] of [["/cmp/old", oldFile], ["/cmp/new", newFile]]) {
    resetDir(FS, dir);                         // 分開資料夾：兩份報表同名也不會互相覆蓋
    const p = `${dir}/${f.name.replace(/[\\/]/g, "_")}`;
    FS.writeFile(p, new Uint8Array(f.data));
    paths.push(p);
  }
  FS.mkdirTree("/out");
  const out = "/out/compare.xlsx";
  let result;
  try {
    result = JSON.parse(runCompare(paths[0], paths[1], out));
  } finally {                                  // Python 例外時也要清掉，避免兩份報表一直留在記憶體
    resetDir(FS, "/cmp/old");
    resetDir(FS, "/cmp/new");
  }
  if (result.error) throw new Error(result.error);
  for (const text of result.lines) send("log", { text });
  const bytes = FS.readFile(out);
  FS.unlink(out);
  send("compared", { ...result, xlsx: bytes.buffer }, [bytes.buffer]);
}

const ready = boot().catch((err) => {
  send("fatal", { text: String(err && err.message ? err.message : err) });
  throw err;
});

let busy = Promise.resolve();
self.onmessage = (event) => {
  const msg = event.data || {};
  if (!["analyze", "compare", "health", "topology", "configdiff"].includes(msg.type)) return;
  busy = busy.then(async () => {
    try {
      if (msg.type === "compare") await compare(await ready, msg.old, msg.new);
      else if (msg.type === "health") await health(await ready, msg);
      else if (msg.type === "topology") await topology(await ready, msg);
      else if (msg.type === "configdiff") await configDiff(await ready, msg);
      else await analyze(await ready, msg);
    } catch (err) {
      // Python 例外（PythonError）的 message 是整段 Traceback：完整內容寫進 Log 視窗，狀態列只顯示最後一行
      const full = String(err && err.message ? err.message : err).trim();
      const lines = full.split("\n");
      if (lines.length > 1) send("log", { text: full });
      send("error", { job: msg.type, text: lines[lines.length - 1] });
    }
  });
};
