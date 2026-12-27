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
設定比對：收合清單、換設備、兩種顯示方式、跳到上一處 / 下一處改變、左右對齊
"""
import argparse
import os
import subprocess
import sys
import tempfile
import time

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
    ok("收合清單", page.is_hidden("#side"))
    page.click("#mode-full")
    for i, d in enumerate(diff["devices"]):
        page.select_option("#pick", str(i))
        rows = page.locator(".row").count()
        ok(f"{d['host']}：選單換設備", page.inner_text("h1") == d["host"])
        ok(f"{d['host']}：完整設定列數", rows == len(d["full"]))
        if d["state"] != "有改":
            continue
        ok(f"{d['host']}：左右對齊", page.evaluate("""() => {
          const x = (e) => Math.round(e.getBoundingClientRect().left), mid = x(document.querySelectorAll(".cols span")[1]);
          return [...document.querySelectorAll(".row")].every((r) => Math.abs(x(r.children[1]) - mid) <= 1);
        }"""))
        spots = page.locator("#map button").count()
        page.click("h1")
        for n in range(spots):
            page.keyboard.press("n")
            ok(f"{d['host']}：第 {n + 1} 處改變在畫面內", page.evaluate("""() => {
              const r = document.querySelector(".row.at").getBoundingClientRect(), v = document.getElementById("view").getBoundingClientRect();
              return !document.querySelector(".row.at").classList.contains("r-same") && r.top >= v.top && r.bottom <= v.bottom + 1;
            }"""))
        page.keyboard.press("p")
        ok(f"{d['host']}：上一處", f"目前第 {max(spots - 1, 1)} 處" in page.inner_text("#count"))
    # localStorage 是非同步寫入：原頁面馬上重新整理的話，還沒寫入的內容會被丟掉。所以讓原頁面開著，另開一頁看有沒有記住
    again, remembered, deadline = ctx.new_page(), False, time.monotonic() + 10
    while not remembered and time.monotonic() < deadline:
        again.goto(url)
        remembered = again.is_hidden("#side") and again.get_attribute("#mode-full", "aria-pressed") == "true"
    ok("記住收合與顯示方式", remembered)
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
        count, failed = check_config_diff(ctx, os.path.join(d, "config.html"))
        browser.close()
    print(f"拓樸圖：{p.count} 項檢查、{len(p.failed)} 項失敗；設定比對：{count} 項檢查、{len(failed)} 項失敗")
    return 1 if p.failed or failed else 0


if __name__ == "__main__":
    sys.exit(main())
