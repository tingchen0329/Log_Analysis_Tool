"""
拓樸圖與設定比對頁面的瀏覽器檢查：用 Chromium 實際打開操作。拓樸圖的資料是合成的約 80 台設備。

    pip install playwright && playwright install chromium
    python tests/browser_check.py [--shots 資料夾]      加 --shots 會存五個版面的截圖

五個版面都檢查：
  - 卡片不重疊、線的端點都有接到東西、沒有空的群組框、Port-channel 的環沒有被設備蓋住
  - 兩條線交叉的地方有拱起來（和頁面程式分開計算，互相核對）
  - 點設備 → 畫面置中、縮放不變、資訊卡沒有超出邊界
  - 拖曳 → 復原 / 重做 / 重新排列；換版面、篩選、只看這台、改層級都可以復原
  - 方向鍵、搜尋、清單、匯出 SVG，過程中沒有任何 JavaScript 錯誤
拓樸圖編輯：拉線、加設備、加註解、刪除、復原 / 重做；儲存後換視窗大小重開、套用到新的圖，內容都要相同
設定比對：收合清單、換設備、兩種顯示方式、跳到上一處 / 下一處改變、左右對齊、位置條、匯出
"""
import argparse
import io
import os
import subprocess
import sys
import tempfile
import time

from openpyxl import load_workbook
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import Cisco_Log_Analysis as cla  # noqa: E402

LAYOUTS = ("tier", "logic", "block", "tree", "radial")

# 頁面內執行：量目前畫面上的卡片、線、環、框（座標都是圖的座標，不受縮放影響）
MEASURE = r"""() => {
  const svg = document.getElementById("svg"), near = (p, q) => Math.hypot(p[0] - q[0], p[1] - q[1]);
  const inside = (p, b, m = 0) => p[0] > b[0] - m && p[0] < b[2] + m && p[1] > b[1] - m && p[1] < b[3] + m;
  const cards = [...svg.querySelectorAll(".s-node")].map((g) => {
    const m = /translate\(([-\d.e]+) ([-\d.e]+)\)/.exec(g.getAttribute("transform")), r = g.querySelector(".s-card");
    return [+m[1], +m[2], +m[1] + +r.getAttribute("width"), +m[2] + +r.getAttribute("height"), g.querySelector(".s-name").textContent];
  });
  const zones = [...svg.querySelectorAll(".s-zone")].filter((e) => e.parentNode.style.display !== "none").map((e) => {
    const [x, y, w, h] = ["x", "y", "width", "height"].map((k) => +e.getAttribute(k)); return [x, y, x + w, y + h];
  });
  // s-hit 是沒有拱的原始路徑；它前面那個是畫面上看到的線
  const lines = [...svg.querySelectorAll("path.s-hit")].map((h) => {
    const len = h.getTotalLength(), n = Math.max(2, Math.ceil(len / 3)), p = Array.from({ length: n + 1 }, (_, i) => { const q = h.getPointAtLength(len * i / n); return [q.x, q.y]; });
    return { p, len, shown: h.previousElementSibling, box: [Math.min(...p.map((q) => q[0])), Math.min(...p.map((q) => q[1])), Math.max(...p.map((q) => q[0])), Math.max(...p.map((q) => q[1]))] };
  });
  const overlap = [], loose = [], flat = [];
  cards.forEach((a, i) => cards.slice(i + 1).forEach((b) => { if (a[0] + 1 < b[2] && b[0] + 1 < a[2] && a[1] + 1 < b[3] && b[1] + 1 < a[3]) overlap.push(`${a[4]} × ${b[4]}`); }));
  lines.forEach((a, i) => { for (const e of [a.p[0], a.p[a.p.length - 1]]) {
    if (cards.some((c) => inside(e, c, 3))) continue;
    if (zones.some((z) => (inside(e, z, 2) && (Math.abs(e[1] - z[1]) < 3 || Math.abs(e[1] - z[3]) < 3 || Math.abs(e[0] - z[0]) < 3)))) continue;
    if (!lines.some((b, j) => j !== i && inside(e, b.box, 5) && b.p.some((q) => near(q, e) < 5))) loose.push(e.map(Math.round));
  } });
  let cross = 0;
  const seen = new Map(), dist = (path, x, y) => {      // 畫面上的線到某一點的最短距離（取樣一次，之後重複使用）
    if (!seen.has(path)) { const n = path.getTotalLength(), q = []; for (let s = 0; s <= n; s += 2) { const v = path.getPointAtLength(s); q.push([v.x, v.y]); } seen.set(path, q); }
    return Math.min(...seen.get(path).map((q) => Math.hypot(q[0] - x, q[1] - y)));
  };
  for (let i = 1; i < lines.length; i++) for (let j = 0; j < i; j++) {
    const A = lines[i], B = lines[j];
    if (A.box[0] > B.box[2] || B.box[0] > A.box[2] || A.box[1] > B.box[3] || B.box[1] > A.box[3]) continue;
    for (let u = 1; u < A.p.length; u++) for (let v = 1; v < B.p.length; v++) {
      const [x1, y1] = A.p[u - 1], [x2, y2] = A.p[u], [x3, y3] = B.p[v - 1], [x4, y4] = B.p[v];
      if (Math.max(x1, x2) < Math.min(x3, x4) || Math.max(x3, x4) < Math.min(x1, x2) || Math.max(y1, y2) < Math.min(y3, y4) || Math.max(y3, y4) < Math.min(y1, y2)) continue;
      const den = (x2 - x1) * (y4 - y3) - (y2 - y1) * (x4 - x3); if (Math.abs(den) < 1e-9) continue;
      const t = ((x3 - x1) * (y4 - y3) - (y3 - y1) * (x4 - x3)) / den, r = ((x3 - x1) * (y2 - y1) - (y3 - y1) * (x2 - x1)) / den;
      if (t < 0 || t >= 1 || r < 0 || r >= 1) continue;
      const x = x1 + (x2 - x1) * t, y = y1 + (y2 - y1) * t, qa = A.len * (u - 1 + t) / (A.p.length - 1), qb = B.len * (v - 1 + r) / (B.p.length - 1);
      if (Math.min(qa, qb, A.len - qa, B.len - qb) < 5 || cards.some((c) => inside([x, y], c, 2))) continue;      // 接點、被設備蓋住的不算
      cross++;
      if (dist(A.shown, x, y) < 3 && dist(B.shown, x, y) < 3) flat.push([Math.round(x), Math.round(y)]);
    }
  }
  const covered = [...svg.querySelectorAll(".s-ring")].filter((e) => cards.some((c) => inside([+e.getAttribute("cx"), +e.getAttribute("cy")], c))).length;
  const empty = zones.filter((z) => !cards.some((c) => inside([(c[0] + c[2]) / 2, (c[1] + c[3]) / 2], z))).length;
  return { overlap, loose, cross, flat, covered, empty, rings: svg.querySelectorAll(".s-ring").length };
}"""
# 點第 i 台設備（直接送事件，不受目前捲到哪裡影響），回傳置中誤差與資訊卡有沒有超出
CLICK = r"""(i) => {
  const g = document.querySelectorAll("#svg .s-node")[i], o = { bubbles: true, clientX: 0, clientY: 0, pointerId: 1 };
  g.setPointerCapture = () => {};
  g.dispatchEvent(new PointerEvent("pointerdown", o)); g.dispatchEvent(new PointerEvent("pointerup", o));
  const s = document.getElementById("svg").getBoundingClientRect(), c = g.querySelector(".s-card").getBoundingClientRect(), p = document.getElementById("panel");
  return { dx: c.x + c.width / 2 - (s.x + (s.width - p.offsetWidth - 20) / 2), dy: c.y + c.height / 2 - (s.y + s.height / 2), over: p.scrollWidth - p.clientWidth, name: p.querySelector("h3").textContent };
}"""
POSITIONS = """() => [...document.querySelectorAll("#svg .s-node")].map((g) => g.querySelector(".s-name").textContent + g.getAttribute("transform")).sort().join("|")"""


class Page:
    """一頁拓樸圖與常用操作；檢查結果記在 failed。"""

    def __init__(self, page, path):
        self.page, self.failed, self.count, self.errors = page, [], 0, []
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.on("console", lambda m: self.errors.append(m.text) if m.type == "error" else None)
        page.goto("file://" + path)
        page.wait_for_selector("#svg .s-node")

    def ok(self, name, good, detail=""):
        self.count += 1
        if not good:
            self.failed.append(name)
            print(f"✗ {name} {detail}", flush=True)

    def view(self):
        return self.page.get_attribute("#vp", "transform")

    def cards(self):
        return self.page.evaluate(POSITIONS)

    def layout(self, key):
        self.page.keyboard.press("Escape")
        if self.page.get_attribute(f'[data-layout="{key}"]', "aria-pressed") != "true":
            self.page.click(f'[data-layout="{key}"]')
        self.page.wait_for_timeout(80)                       # 換版面後在下一個畫格才調整縮放

    def drag_first(self, dx, dy):
        """拖曳畫面中央附近的一台設備。"""
        x, y = self.page.evaluate("""() => { for (const g of document.querySelectorAll("#svg .s-node")) {
          const r = g.getBoundingClientRect(), x = r.x + r.width / 3, y = r.y + r.height / 2;
          if (x > 350 && x < 1500 && y > 150 && y < 700 && g.contains(document.elementFromPoint(x, y))) return [x, y]; } }""")
        mouse = self.page.mouse
        mouse.move(x, y)
        mouse.down()
        mouse.move(x + dx, y + dy, steps=4)
        mouse.up()

    def geometry(self, key, when):
        m = self.page.evaluate(MEASURE)
        for name, bad in (("線沒有接到東西", m["loose"]), ("空的群組框", m["empty"]), ("交叉沒有拱", m["flat"])):
            self.ok(f"{key} {when}：{name}", not bad, bad if isinstance(bad, int) else bad[:4])
        return m


def check(p, shots):
    page = p.page
    for key in LAYOUTS:
        p.layout(key)
        if shots:
            page.screenshot(path=os.path.join(shots, f"{key}.png"))
        m = p.geometry(key, "原始")
        p.ok(f"{key}：卡片重疊", not m["overlap"], m["overlap"][:3])
        p.ok(f"{key}：環被設備蓋住", not m["covered"], m["covered"])
        p.ok(f"{key}：有 Port-channel 的環", m["rings"] > 0)
        # 點每一台：置中、縮放不變、資訊卡不超出
        scale = p.view().split("scale")[1]
        hits = [page.evaluate(CLICK, i) for i in range(page.locator("#svg .s-node").count())]
        p.ok(f"{key}：點設備後置中", all(abs(h["dx"]) < 2 and abs(h["dy"]) < 2 for h in hits), hits[:2])
        p.ok(f"{key}：點設備後縮放不變", p.view().split("scale")[1] == scale)
        p.ok(f"{key}：資訊卡超出邊界", not [h["name"] for h in hits if h["over"] > 0], [h["name"] for h in hits if h["over"] > 0][:3])
        page.keyboard.press("Escape")
        page.click("#fit")
        # 拖曳與復原
        before, view = p.cards(), p.view()
        p.drag_first(180, 90)
        after = p.cards()
        p.ok(f"{key}：拖曳後位置改變、縮放不變", after != before and p.view() == view)
        p.geometry(key, "拖曳後")
        page.click("#putback")
        p.ok(f"{key}：放回原位", p.cards() == before and p.view() == view)
        page.click("#redo")
        p.ok(f"{key}：重做", p.cards() == after)
        page.click("#relayout")
        p.ok(f"{key}：重新排列", p.cards() == before)
        page.keyboard.press("Control+z")
        page.keyboard.press("Control+z")
        p.ok(f"{key}：Ctrl+Z 兩次回到最初", p.cards() == before and p.view() == view)

    p.layout("tier")
    # 左側每一個開關都有作用，而且可以復原
    state = lambda: (p.cards(), page.locator("#svg .s-pill").count(), page.locator("#svg .s-w").count())
    for i in range(page.locator("#side .tg").count()):
        switch, before = page.locator("#side .tg").nth(i), state()
        name = switch.locator("span").first.inner_text()
        switch.click()
        page.wait_for_timeout(60)
        changed = state() != before
        page.click("#undo")
        page.wait_for_timeout(60)
        p.ok(f"開關「{name}」有作用且可復原", changed and state() == before)
    # 搜尋 → 只看這台 → 看全部；改層級 → 復原
    total = page.locator("#svg .s-node").count()
    page.fill("#q", "OFFICE-LEAF-1A")
    page.press("#q", "Enter")
    p.ok("搜尋", "OFFICE-LEAF-1A" in page.inner_text("#panel h3"))
    page.click("#focus-btn")
    p.ok("只看這台和相連設備", 1 < page.locator("#svg .s-node").count() < total)
    page.click("#unfocus")
    p.ok("看全部", page.locator("#svg .s-node").count() == total)
    before = p.cards()
    page.click('#panel .seg button:has-text("邊界")')
    p.ok("手動調整層級", p.cards() != before)
    page.click("#undo")
    p.ok("復原層級", p.cards() == before)
    page.keyboard.press("Escape")
    # 方向鍵；在搜尋框裡不可以動到畫面
    page.evaluate("document.activeElement.blur()")
    view = p.view()
    page.keyboard.press("ArrowRight")
    moved = p.view()
    p.ok("方向鍵移動畫面", moved != view)
    page.wait_for_timeout(100)                               # 等放開按鍵後停下來
    page.click("#q")
    view = p.view()
    page.keyboard.press("ArrowRight")
    p.ok("在搜尋框裡按方向鍵不移動畫面", p.view() == view)
    # 提醒、清單、匯出
    for i in range(page.locator("#side .al").count()):
        page.locator("#side .al").nth(i).click()
        p.ok(f"提醒 {i + 1} 有內容", len(page.inner_text("#panel")) > 10)
    page.click("#list-btn")
    for i in range(page.locator("#panel .seg button").count()):
        page.locator("#panel .seg button").nth(i).click()
        p.ok(f"清單 {i + 1} 有內容", page.locator("#panel table tr").count() > 1)
    with page.expect_download() as d:
        page.click("#svg-btn")
    with open(d.value.path(), encoding="utf-8") as f:
        svg = f.read()
    p.ok("匯出 SVG", svg.startswith("<svg") and "var(--" not in svg, svg[:80])
    p.ok("沒有 JavaScript 錯誤", not p.errors, p.errors[:3])


CARD = """(name) => { const g = [...document.querySelectorAll("#svg .s-node")].find((e) => e.querySelector("title").textContent.startsWith(name + "\\n"));
  const r = g.querySelector(".s-card").getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; }"""
SCENE = """() => [...document.querySelectorAll("#svg .s-node, #svg .s-noteg, #svg .s-w")].map((e) => e.textContent + (e.getAttribute("transform") || e.getAttribute("d"))).sort().join("|")"""


def check_edit(ctx, folder):
    """拓樸圖編輯：拉線、加設備、加註解、刪除、復原；存成 HTML 後換視窗大小重開、套用到新的圖，內容都要一樣。"""
    path = os.path.join(folder, "edit.html")
    topo = cla.analyze_topology(os.path.join(HERE, "fixtures", "topology"), log=lambda _m: None)
    cla.write_topology_html(path, topo)
    page = ctx.new_page()
    page.add_init_script("delete window.showSaveFilePicker")      # 選檔視窗不能自動操作：測下載的那條路
    page.on("dialog", lambda d: d.accept())
    p = Page(page, path)
    mouse, before = page.mouse, page.evaluate(SCENE)

    def tap(name):
        mouse.click(*page.evaluate(CARD, name))

    page.click("#edit-btn")
    page.click("#fit")
    stay = page.evaluate(CARD, "TOPO-CORE")
    page.click("[data-tool=device]")
    box = page.locator("#svg").bounding_box()
    spot = (box["x"] + 60, box["y"] + 200)
    mouse.click(*spot)
    page.keyboard.type("ISP<b>&</script>")                       # 名稱含 HTML 字元，存檔後不能弄壞頁面
    page.keyboard.press("Tab")
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    name = "ISP<b>&</script>"
    page.click("[data-tool=link]")
    tap(name)
    tap("TOPO-CORE")
    p.ok("編輯：拉線後開啟表單", page.inner_text("#panel h3") == "手動連線")
    page.select_option("#panel select", "lag")
    page.fill('#panel [aria-label="Po 編號"] >> nth=0', "Po9")
    page.fill('#panel [aria-label="Port"] >> nth=0', "Gi0/1, Gi0/2")
    page.fill('#panel [aria-label="標在線上"]', "DEMO-LINE")
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    p.ok("編輯：線上有 Po、條數與說明", "Po9 ×2 · DEMO-LINE" in page.text_content("#svg"))
    now = [page.evaluate(CARD, "TOPO-CORE"), page.evaluate(CARD, name)]
    p.ok("編輯：拉線時其他設備與手動擺的位置不動", all(abs(a - b) < 1.5 for q, w in zip(now, (stay, spot)) for a, b in zip(q, w)), [now, stay, spot])
    # Log 裡沒有連線的設備：接上線後排進存取層；同一個 Po 接兩台 = vPC
    page.click("[data-tool=link]")
    for x in ("TOPO-C1300", "TOPO-DIST-A", "TOPO-C1300", "TOPO-DIST-B"):
        tap(x)
        if x.startswith("TOPO-DIST"):
            page.select_option("#panel select", "lag")
            page.fill('#panel [aria-label="Po 編號"] >> nth=0', "Po1")
            page.keyboard.press("Tab")
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    p.ok("編輯：同一個 Po 接兩台畫成 vPC", page.locator("#svg .s-w.manual.vpc").count() == 2, page.locator("#svg .s-w.manual").count())
    p.ok("編輯：接上線後不再列在沒有連線的設備", "沒有連線的設備" not in page.text_content("#svg"))
    # HA 線：兩台畫成 HA 配對；改類型會變回一般連線，復原又是 HA
    page.click("[data-tool=ha]")
    tap("TOPO-DIST-A")
    tap("TOPO-DIST-B")
    ha = "() => [document.querySelectorAll('#svg .s-w.ha.manual').length, [...document.querySelectorAll('#svg .s-frametext.ha')].filter((e) => e.style.display !== 'none').length]"
    p.ok("編輯：HA 線畫成 HA 配對", page.inner_text("#panel h3") == "手動 HA 連線" and page.evaluate(ha) == [1, 1], page.evaluate(ha))
    page.select_option("#panel select", "single")
    p.ok("編輯：HA 改成單線", page.evaluate(ha) == [0, 0], page.evaluate(ha))
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    page.click("#undo")
    p.ok("編輯：復原後又是 HA", page.evaluate(ha) == [1, 1], page.evaluate(ha))
    # 拖曳手動設備放開後的畫面，要和存檔重開的一樣（後面會比對）
    x, y = page.evaluate(CARD, name)
    mouse.move(x, y)
    mouse.down()
    mouse.move(x + 30, y + 40, steps=3)
    mouse.up()
    # 註解：跟著設備的在每個版面都有；放在空白處的只在目前版面
    page.click("[data-tool=note]")
    tap("TOPO-FW")
    page.keyboard.type("第一行\n第二行")
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    page.click("[data-tool=note]")
    mouse.click(box["x"] + 60, box["y"] + 420)
    page.keyboard.type("空白處的註解")
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    for key in LAYOUTS:
        p.layout(key)
        p.ok(f"編輯 {key}：註解數", page.locator("#svg .s-note").count() == (2 if key == "tier" else 1))
        p.ok(f"編輯 {key}：手動連線都有畫", page.locator("#svg .s-w.manual").count() >= 3)
        p.geometry(key, "編輯後")
    p.layout("tier")
    page.click("#list-btn")
    p.ok("編輯：清單列出手動連線", "手動加上的連線：DEMO-LINE" in page.inner_text("#panel"))
    page.keyboard.press("Escape")
    after = page.evaluate(SCENE)
    with page.expect_download() as d:
        page.click("#save-btn")
    saved = os.path.join(folder, "saved.html")
    d.value.save_as(saved)
    p.ok("編輯：儲存後不再提醒未儲存", not page.evaluate("topoEdit.unsaved()"))
    # 換視窗大小重開：排版與內容都要相同，而且可以繼續編輯
    small = ctx.new_page()
    small.set_viewport_size({"width": 1100, "height": 620})
    q = Page(small, saved)
    p.ok("編輯：重開後內容相同", small.evaluate(SCENE) == after)
    with small.expect_download() as d:
        small.click("#svg-btn")
    with open(d.value.path(), encoding="utf-8") as f:
        svg = f.read()
    p.ok("編輯：SVG 有手動加的內容", "DEMO-LINE" in svg and "第二行" in svg and "var(--" not in svg)
    small.click("#edit-btn")
    small.mouse.click(*small.evaluate(CARD, name))
    small.click('#panel button:has-text("刪除設備")')
    p.ok("編輯：刪除設備會一起刪掉它的線", name not in small.text_content("#svg") and "DEMO-LINE" not in small.text_content("#svg"))
    # 套用到新的圖；選錯檔案要說明，不能當掉
    fresh = ctx.new_page()
    n = Page(fresh, path)
    fresh.click("#edit-btn")
    # 只留一種設備（其他類別都關掉）：每個版面都要畫得出來，不能算出無限大的位置
    kinds = fresh.evaluate("[...document.querySelectorAll('#side .tg[data-k]')].map((b) => b.dataset.k)")
    kinds = [k for k in kinds if k in ("firewall", "router", "wan", "core", "dist", "access", "wlc", "device")]
    bad = []
    for key in LAYOUTS:
        fresh.click(f'[data-layout="{key}"]')
        for keep in kinds:
            for k in kinds:
                if k != keep:
                    fresh.click(f'#side [data-k="{k}"]')
            got = fresh.evaluate("[document.querySelectorAll('#svg .s-node').length, /NaN|Infinity/.test(document.getElementById('svg').innerHTML)]")
            if not got[0] or got[1]:
                bad.append((key, keep, got))
            fresh.click('#side [data-k="dev-on"]')
    p.ok("編輯：只留一種設備時每個版面都正常", not bad, bad)
    n.layout("tier")
    fresh.set_input_files("#import-file", path)
    fresh.wait_for_function("document.getElementById('edit-tip').textContent.includes('沒有編輯過的內容')")
    fresh.set_input_files("#import-file", saved)
    fresh.wait_for_function("document.getElementById('edit-tip').textContent.includes('已套用')")
    p.ok("編輯：套用舊圖的編輯", fresh.evaluate(SCENE) == after)
    # Chrome / Edge 可以直接寫回檔案：第一次選檔，之後不再詢問；按取消不能當成已儲存
    fresh.evaluate("""() => { window.asked = 0; window.showSaveFilePicker = async () => {
      if (!window.asked++) throw new DOMException("cancel", "AbortError");
      return { name: "map.html", createWritable: async () => ({ write: async (x) => { window.wrote = x; }, close: async () => {} }) }; }; }""")
    fresh.click("#save-btn")
    n.ok("編輯：取消選檔仍算未儲存", fresh.evaluate("topoEdit.unsaved()"))
    for _ in range(2):
        fresh.click("#save-btn")
        fresh.wait_for_function("document.getElementById('edit-tip').textContent.includes('map.html')")
    p.ok("編輯：直接更新原本的檔案", not n.failed and fresh.evaluate("window.asked") == 2 and "DEMO-LINE" in fresh.evaluate("window.wrote")
         and not fresh.evaluate("topoEdit.unsaved()"))
    # 復原到底回到原本的圖，再全部重做
    while page.is_enabled("#undo"):
        page.click("#undo")
    p.ok("編輯：復原到底", page.evaluate(SCENE) == before)
    while page.is_enabled("#redo"):
        page.click("#redo")
    p.ok("編輯：全部重做", page.evaluate(SCENE) == after)
    p.ok("編輯：沒有 JavaScript 錯誤", not (p.errors + q.errors + n.errors), (p.errors + q.errors + n.errors)[:3])
    # 沒有任何設備的圖：不能當掉，也可以自己加設備
    empty = os.path.join(folder, "empty.html")
    cla.write_topology_html(empty, cla.build_topology([]))
    blank, errors = ctx.new_page(), []
    blank.on("pageerror", lambda e: errors.append(str(e)))
    blank.goto("file://" + empty)
    blank.fill("#q", "x")
    blank.click("#fit")
    blank.fill("#q", "")
    blank.click("#edit-btn")
    blank.click("[data-tool=device]")
    blank.mouse.click(700, 500)
    p.ok("編輯：空的圖可以加設備", blank.locator("#svg .s-node").count() == 1 and not errors, errors[:2])
    for x in (page, small, fresh, blank):
        x.close()
    return p


def check_config_place(ctx, ok, errors):
    """位置條：藍色方塊跟著捲動、拖曳可以移動、下一處從目前位置往後找。用 3,000 行的設定，超過一個畫面才測得到。"""
    lines = [x for n in range(1, 1001) for x in (f"interface Vlan{n}", f"  description SITE-{n}", "  no shutdown")]
    new = [x + "-B" if x in ("  description SITE-100", "  description SITE-900") else x for x in lines]
    with tempfile.TemporaryDirectory() as d:
        for side, body in (("old", lines), ("new", new)):
            os.makedirs(os.path.join(d, side))
            with open(os.path.join(d, side, "big.log"), "w", encoding="utf-8") as f:
                f.write("\n".join(["DEMO-SW#show version", "Cisco IOS XE Software, Version 17.09.04a", "Processor board ID SN000000001", "DEMO-SW#show running-config",
                                   "Building configuration...", "hostname DEMO-SW", *body, "end", "DEMO-SW#"]))
        path = os.path.join(d, "big.html")
        cla.write_config_diff_html(path, cla.analyze_config_diff(os.path.join(d, "old"), os.path.join(d, "new"), log=lambda _m: None))
        url = "http://config-big.test/"
        ctx.route(url, lambda route: route.fulfill(path=path, content_type="text/html; charset=utf-8"))
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(url)
        page.click("#mode-full")
        # 方塊中心在位置條的比例，和畫面中間那一列在整份設定的比例，要一致（方塊有最小高度，所以頭尾允許差 2%）
        where = """() => {
          const m = document.getElementById("map").getBoundingClientRect(), h = document.getElementById("here").getBoundingClientRect();
          const v = document.getElementById("view").getBoundingClientRect(), rows = [...document.querySelectorAll(".row")];
          const mid = document.elementFromPoint(v.left + 60, (document.getElementById("tools").getBoundingClientRect().bottom + v.bottom) / 2).closest(".row");
          return [(h.top + h.height / 2 - m.top) / m.height, rows.indexOf(mid) / rows.length];
        }"""
        def at(name, share=None):
            page.wait_for_timeout(100)                       # 方塊在下一個畫面更新時才移動
            box, row = page.evaluate(where)
            ok(f"{name}（方塊 {box:.2f}、畫面 {row:.2f}）", abs(box - row) < 0.02 and (share is None or abs(box - share) < 0.03))
        for share in (0.3, 0.7):
            page.evaluate("(f) => { const v = document.getElementById('view'); v.scrollTop = f * v.scrollHeight; }", share)
            at(f"捲到 {share:.0%}")
        box = page.locator("#map").bounding_box()
        page.mouse.move(box["x"] + 4, box["y"] + box["height"] * 0.7)
        page.mouse.down()
        page.mouse.move(box["x"] + 4, box["y"] + box["height"] * 0.5, steps=4)
        page.mouse.up()
        at("拖曳位置條", 0.5)
        page.keyboard.press("ArrowRight")
        ok("下一處從目前位置往後找", "目前第 2 處" in page.inner_text("#count"))
        page.close()


def check_config_export(page, ctx, diff, ok, errors):
    """匯出：只含選到的設備；Excel 能開、內容與比對結果一致；HTML 預設沒有完整設定；PDF 只印選到的設備。"""
    changed = [d for d in diff["devices"] if d["state"] == "有改"]
    def export(kind, pick, whole=False):
        page.click("#export")
        page.check(f"[name=fmt][value={kind}]")
        page.click(f"[data-pick={pick}]")
        if kind == "html":
            page.locator("#ex-full input").set_checked(whole)
        if kind == "pdf":
            page.click("#ex-go")
            return None
        with page.expect_download() as got:
            page.click("#ex-go")
        return got.value.path()

    book = load_workbook(io.BytesIO(open(export("xlsx", "changed"), "rb").read()))
    total, detail = list(book["總表"].values)[1:], list(book["改變明細"].values)[1:]
    ok("Excel 總表", [r[0] for r in total] == [d["host"] for d in changed])
    want = [(d["host"], s["title"], r[0]) for d in changed for s in d["sections"] for r in s["rows"] if r[0] not in "=…"]
    lines = sum(max(str(r[3] or "").count("\n"), str(r[4] or "").count("\n")) + 1 for r in detail)
    ok("Excel 改變明細沒有遺漏", lines == len(want) and {r[:2] for r in detail} == {w[:2] for w in want})
    page.select_option("#pick", str(diff["devices"].index(changed[1])))
    for whole in (False, True):
        with open(export("html", "current", whole), encoding="utf-8") as f:
            text = f.read()
        url = f"http://config-{int(whole)}.test/"
        ctx.route(url, lambda route, _r, text=text: route.fulfill(body=text, content_type="text/html; charset=utf-8"))
        sub = ctx.new_page()
        sub.on("pageerror", lambda e: errors.append(str(e)))
        sub.goto(url)
        ok(f"匯出 HTML（完整設定 {whole}）", sub.locator("#pick option").count() == 1 and changed[0]["host"] not in text and sub.is_visible(".seg") == whole)
        sub.close()
    page.evaluate("() => { window.print = () => { window.printed = [...document.querySelectorAll('#print h1')].map((h) => h.textContent); }; }")
    export("pdf", "changed")
    page.wait_for_function("window.printed")
    ok("PDF 只印選到的設備", page.evaluate("window.printed") == [d["host"] for d in changed])
    page.evaluate("dispatchEvent(new Event('afterprint'))")
    ok("印完恢復原本的畫面", page.locator("#print > *").count() == 0 and not page.evaluate("document.documentElement.classList.contains('printing')"))


def check_config_diff(ctx, path):
    """設定比對頁面；回傳 (檢查項數, 失敗的項目)。"""
    sides = [os.path.join(HERE, "fixtures", "config_diff", d) for d in ("old", "new")]
    diff = cla.analyze_config_diff(*sides, log=lambda _m: None)
    cla.write_config_diff_html(path, diff)
    page, errors, results = ctx.new_page(), [], []
    page.on("pageerror", lambda e: errors.append(str(e)))
    ok = lambda name, good: results.append((name, bool(good)))
    # 用 http 位址載入：Chromium 在 file:// 偶爾不會把 localStorage 交給新開的頁面（約 1/80），測試會時好時壞
    url = "http://config.test/"
    ctx.route(url, lambda route: route.fulfill(path=path, content_type="text/html; charset=utf-8"))
    page.goto(url)
    ok("預設只看改變、清單展開", page.is_visible("#side") and page.locator("section").count() == len(diff["devices"][0]["sections"]))
    page.click("#fold")
    ok("收合清單", page.is_hidden("#list") and page.is_hidden("#q") and page.inner_text("#fold") == ">>")
    page.click("#mode-full")
    for i, d in enumerate(diff["devices"]):
        page.select_option("#pick", str(i))
        rows = page.locator(".row").count()
        ok(f"{d['host']}：選單換設備", page.inner_text("h1") == d["host"])
        ok(f"{d['host']}：完整設定列數", rows == len(d["full"]))
        if d["state"] != "有改":                                 # 沒有可以跳的地方：按方向鍵不能出錯（最後檢查 errors）
            page.keyboard.press("ArrowRight")
            continue
        ok(f"{d['host']}：左右對齊", page.evaluate("""() => {
          const x = (e) => Math.round(e.getBoundingClientRect().left), mid = x(document.querySelectorAll(".cols span")[1]);
          return [...document.querySelectorAll(".row")].every((r) => Math.abs(x(r.children[1]) - mid) <= 1);
        }"""))
        spots = page.locator("#map button").count()
        page.click("h1")
        for n in range(spots):
            page.keyboard.press("ArrowRight")
            ok(f"{d['host']}：第 {n + 1} 處改變在畫面內", page.evaluate("""() => {
              const r = document.querySelector(".row.at").getBoundingClientRect(), v = document.getElementById("view").getBoundingClientRect();
              return !document.querySelector(".row.at").classList.contains("r-same") && r.top >= v.top && r.bottom <= v.bottom + 1;
            }"""))
        page.keyboard.press("ArrowLeft")
        ok(f"{d['host']}：上一處", f"目前第 {max(spots - 1, 1)} 處" in page.inner_text("#count"))
    # localStorage 是非同步寫入：原頁面馬上重新整理的話，還沒寫入的內容會被丟掉。所以讓原頁面開著，另開一頁看有沒有記住
    again, remembered, deadline = ctx.new_page(), False, time.monotonic() + 10
    while not remembered and time.monotonic() < deadline:
        again.goto(url)
        remembered = again.is_hidden("#list") and again.get_attribute("#mode-full", "aria-pressed") == "true"
    ok("記住收合與顯示方式", remembered)
    check_config_place(ctx, ok, errors)
    check_config_export(page, ctx, diff, ok, errors)
    ok(f"沒有 JavaScript 錯誤 {errors}", not errors)
    failed = [name for name, good in results if not good]
    for name in failed:
        print(f"[FAIL] 設定比對：{name}")
    return len(results), failed


def main():
    ap = argparse.ArgumentParser(description="拓樸圖的瀏覽器檢查")
    ap.add_argument("--shots", help="存五個版面的截圖到這個資料夾")
    args = ap.parse_args()
    if args.shots:
        os.makedirs(args.shots, exist_ok=True)
    with tempfile.TemporaryDirectory() as d, sync_playwright() as pw:
        logs, path = os.path.join(d, "logs"), os.path.join(d, "topo.html")
        subprocess.run([sys.executable, os.path.join(HERE, "make_topology_vpc_fixtures.py"), "--large", logs], check=True,
                       stdout=subprocess.DEVNULL)
        cla.write_topology_html(path, cla.analyze_topology(logs, log=lambda _m: None))
        browser = pw.chromium.launch()
        # 關閉動畫：點設備後直接到位，量測結果才不會受電腦快慢影響
        ctx = browser.new_context(viewport={"width": 1900, "height": 960}, reduced_motion="reduce", accept_downloads=True)
        p = Page(ctx.new_page(), path)
        check(p, args.shots)
        e = check_edit(ctx, d)
        count, failed = check_config_diff(ctx, os.path.join(d, "config.html"))
        browser.close()
    print(f"拓樸圖：{p.count} 項檢查、{len(p.failed)} 項失敗；拓樸圖編輯：{e.count} 項檢查、{len(e.failed)} 項失敗；設定比對：{count} 項檢查、{len(failed)} 項失敗")
    return 1 if p.failed or e.failed or failed else 0


if __name__ == "__main__":
    sys.exit(main())
