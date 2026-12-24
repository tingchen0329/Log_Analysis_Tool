// =============================================================================
// 網頁版離線快取（Service Worker，V27）
//
// 第一次開啟網頁後，把整個網站（介面、解析引擎、Pyodide 執行環境、openpyxl wheel，約 14 MB）存進瀏覽器的
// Cache Storage；之後沒有網路（客戶現場、公司 proxy 擋住）也能開啟與分析。Log 仍只在瀏覽器內處理。
//
// 版本：build_site.py 組網站時把 __BUILD_ID__ 換成全部檔案內容的雜湊、__FILES__ 換成檔案清單。
//   網站更新 → sw.js 內容改變 → 瀏覽器在背景下載新版整包 → 啟用後刪除舊版快取，並通知頁面「重新整理即可更新」。
// 讀取：一律先用同一版的快取（整包同版本，不會出現新介面配舊引擎），快取沒有才連網。
// 教學影片（.mp4）不列入快取：只想用工具的人不必多下載。
// =============================================================================

const BUILD = "__BUILD_ID__";
const FILES = __FILES__;
const CACHE = `nat-${BUILD}`;

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE)
      .then((cache) => cache.addAll(FILES.map((f) => new Request(f, { cache: "reload" }))))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil((async () => {
    const keys = await caches.keys();
    const old = keys.filter((k) => k.startsWith("nat-") && k !== CACHE);
    await Promise.all(old.map((k) => caches.delete(k)));
    await self.clients.claim();
    const clients = await self.clients.matchAll({ type: "window" });
    for (const c of clients) c.postMessage({ type: "offline-ready", build: BUILD, updated: old.length > 0 });
  })());
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET" || new URL(req.url).origin !== self.location.origin) return;
  event.respondWith((async () => {
    const cache = await caches.open(CACHE);
    const hit = await cache.match(req, { ignoreSearch: true });
    if (hit) return hit;
    try {
      return await fetch(req);                         // 例：教學影片太大，不放進離線快取，播放時才連網
    } catch (err) {
      const page = req.mode === "navigate" && await cache.match("./index.html");
      if (page) return page;                           // 沒有網路又開到沒快取的網址：回到首頁
      throw err;
    }
  })());
});
