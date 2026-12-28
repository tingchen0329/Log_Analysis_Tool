"""
亂按測試：在拓樸圖與設定比對頁面隨機操作，找出照著步驟測不到的問題。

    python tests/browser_monkey.py [秒數] [種子]        找到問題時會印出種子與最後幾個動作，用同一個種子可以重現

每一輪結束都檢查：
  - 沒有 JavaScript 錯誤，圖上沒有 NaN / undefined
  - 拓樸圖：存成 HTML 重開後內容相同；復原到底回到剛打開的樣子，再全部重做也相同
"""
import os
import random
import subprocess
import sys
import tempfile
import time

from playwright.sync_api import Error, sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import Cisco_Log_Analysis as cla  # noqa: E402

# 位置只比到整數：重做時小數點後的誤差不算
SCENE = """() => [...document.querySelectorAll("#svg .s-node, #svg .s-noteg, #svg .s-w, #svg .s-frame")].map((e) => (e.querySelector("title, text") ? e.textContent : "")
  + (e.style.display || "") + ["transform", "d", "x", "y", "class"].map((k) => (e.getAttribute(k) || "").replace(/-?[\\d.]+(e-?\\d+)?/g, (v) => Math.round(+v / 2) * 2).replace(/ (pick|match|sel|hot|s-dim)\\b/g, "")).join(";").replace(/\\s+/g, " ").trim()).sort()"""
BAD = """() => { const t = document.getElementById("svg").innerHTML; return (/NaN|undefined|Infinity|\\[object/.exec(t) || [""])[0]; }"""
CENTER = """([sel, i]) => { const v = [...document.querySelectorAll(sel)].filter((e) => e.getClientRects().length), e = v[i % (v.length || 1)];
  if (!e) return null; const r = (e.querySelector(".s-card") || e).getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; }"""
TEXTS = ["Po1", "Gi1/0/1, Gi1/0/2", "", "<b>x</b>", "DEMO", "第一行 很長的說明文字 very long text to wrap", "0", "99", "-3", "' \" & ,,、"]


class Monkey:
    def __init__(self, page, seed):
        self.page, self.r, self.errors, self.trail = page, random.Random(seed), [], []
        page.on("pageerror", lambda e: self.errors.append((e.stack or str(e))[:600]))
        page.on("dialog", lambda d: d.accept())
        page.on("download", lambda d: None)

    def tap(self, selector):
        """點畫面上隨機一個符合的元素；被其他東西蓋住就點到上層的，和真人操作一樣。"""
        at = self.page.evaluate(CENTER, [selector, self.r.randrange(1000)])
        if at:
            self.page.mouse.click(*at)
        return at

    def type_in(self, selector):
        fields = [f for f in self.page.query_selector_all(selector) if f.is_visible()]
        if not fields:
            return
        f = self.r.choice(fields)
        if f.evaluate("(e) => e.tagName") == "SELECT":
            f.select_option(index=self.r.randrange(f.evaluate("(e) => e.options.length")))
        elif f.get_attribute("type") == "number":
            f.fill(self.r.choice(["1", "2", "0", "99", ""]))
        else:
            f.fill(self.r.choice(TEXTS))

    def drag(self, selector):
        at = self.page.evaluate(CENTER, [selector, self.r.randrange(1000)])
        if at:
            m = self.page.mouse
            m.move(*at)
            m.down()
            m.move(at[0] + self.r.randint(-260, 260), at[1] + self.r.randint(-200, 200), steps=2)
            m.up()

    def wheel(self):
        self.page.mouse.move(self.r.randint(300, 1200), self.r.randint(150, 700))
        self.page.mouse.wheel(0, self.r.choice([-240, 240]))

    def step(self, actions):
        name, fn = self.r.choices([a[:2] for a in actions], [a[2] for a in actions])[0]
        self.trail.append(name)
        fn()

    def key(self, keys):
        self.page.keyboard.press(self.r.choice(keys))


def topology_round(ctx, seed, path, folder, steps):
    page = ctx.new_page()
    page.add_init_script("delete window.showSaveFilePicker")
    m = Monkey(page, seed)
    page.goto("file://" + path)
    page.wait_for_selector(".s-node")
    first = page.evaluate(SCENE)
    page.click("#edit-btn")

    def link():
        m.tap(m.r.choice(["[data-tool=link]", "[data-tool=ha]"]))
        m.tap("#svg .s-node")
        m.tap("#svg .s-node")

    def note():
        m.tap("[data-tool=note]")
        m.tap(m.r.choice(["#svg .s-node", "#svg"]))
        page.keyboard.type("note")

    actions = [("拉線", link, 5), ("註解", note, 2), ("加設備", lambda: (m.tap("[data-tool=device]"), page.mouse.click(m.r.randint(300, 1100), m.r.randint(150, 650))), 2),
               ("填欄位", lambda: m.type_in("#panel input, #panel select, #panel textarea"), 6), ("側欄", lambda: m.tap("#side button"), 4),
               ("資訊卡按鈕", lambda: m.tap("#panel button"), 4), ("點設備", lambda: m.tap("#svg .s-node"), 3), ("點線", lambda: m.tap("#svg .s-hit"), 2), ("點註解", lambda: m.tap("#svg .s-noteg"), 2),
               ("拖設備", lambda: m.drag("#svg .s-node"), 5), ("拖註解", lambda: m.drag("#svg .s-noteg"), 2), ("拖空白", lambda: m.drag("#svg"), 1), ("滾輪", m.wheel, 1),
               ("上方按鈕", lambda: m.tap("#undo, #redo, #fit, #relayout, #edit-btn, #list-btn, #unfocus, #putback"), 4), ("搜尋", lambda: page.fill("#q", m.r.choice(["", "", "core", "10.", "zzz"])), 1),
               ("鍵盤", lambda: m.key(["Escape", "Control+z", "Control+y", "ArrowLeft", "ArrowUp", "Tab", "Enter", "Delete"]), 3)]
    problem = ""
    for _ in range(steps):
        m.step(actions)
        problem = "\n".join(m.errors) or page.evaluate(BAD)
        if problem:
            return problem, m
    # 收尾：離開輸入欄位、看全部設備，再檢查存檔與復原
    for _ in range(3):
        page.keyboard.press("Escape")
    if page.is_visible("#unfocus"):
        page.click("#unfocus")
    page.wait_for_timeout(300)
    last, html = page.evaluate(SCENE), page.evaluate("topoEdit.html()")
    if html:
        saved = os.path.join(folder, "monkey.html")
        with open(saved, "w", encoding="utf-8") as f:
            f.write(html)
        again = ctx.new_page()
        n = Monkey(again, 0)
        again.goto("file://" + saved)
        again.wait_for_timeout(200)
        problem = "\n".join(n.errors) or differ("存檔重開", last, again.evaluate(SCENE))
        again.close()
    # 復原到底，再重做一樣多步（結束時可能還有沒重做的步驟，不能按到底）
    click = "([q, n]) => { const b = document.querySelector(q); let i = 0; for (; i < n && !b.disabled; i++) b.click(); return i; }"
    done = page.evaluate(click, ["#undo", 999]) if not problem else 0
    if done:
        page.wait_for_timeout(50)
        problem = "\n".join(m.errors) or (differ("復原到底", first, page.evaluate(SCENE)) if done < 200 else "")      # 最多記 200 步
    if done and not problem:
        page.evaluate(click, ["#redo", done])
        page.wait_for_timeout(50)
        problem = "\n".join(m.errors) or differ("全部重做", last, page.evaluate(SCENE))
    page.close()
    return problem, m


def differ(name, want, got):
    if want == got:
        return ""
    a, b = [x for x in want if x not in got], [x for x in got if x not in want]
    return f"{name}後內容不同：少 {len(a)}、多 {len(b)}\n  少 {a[:2]}\n  多 {b[:2]}"


def config_round(ctx, seed, path, _folder, steps):
    page = ctx.new_page()
    m = Monkey(page, seed)
    page.add_init_script("window.print = () => {}")
    page.goto("file://" + path)

    def export():
        if not page.evaluate("document.getElementById('ex').open"):
            m.tap("#export")
        m.tap("#ex input, #ex button")
        if m.r.random() < 0.5:
            page.keyboard.press("Escape")

    actions = [("上方", lambda: m.tap("header button:not(#export), .icon"), 3), ("選設備", lambda: m.tap("#list button"), 3), ("選單", lambda: m.type_in("#pick"), 2), ("搜尋", lambda: m.type_in("#q"), 2),
               ("上下一處", lambda: m.tap("#tools button"), 3), ("位置條", lambda: m.drag("#map"), 2), ("標記", lambda: m.tap("#map button"), 2), ("展開", lambda: m.tap("#view button"), 2), ("匯出", export, 3),
               ("鍵盤", lambda: m.key(["ArrowLeft", "ArrowRight", "Escape", "Tab", "Enter", "PageDown", "End"]), 6), ("滾輪", m.wheel, 2)]
    for _ in range(steps):
        m.step(actions)
        if m.errors:
            break
    problem = "\n".join(m.errors)
    page.close()
    return problem, m


def main():
    seconds = int(sys.argv[1]) if len(sys.argv) > 1 else 120
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else None
    quiet = lambda _m: None
    with tempfile.TemporaryDirectory() as d, sync_playwright() as p:
        logs = os.path.join(d, "logs")
        subprocess.run([sys.executable, os.path.join(HERE, "make_topology_vpc_fixtures.py"), "--large", logs], check=True, stdout=subprocess.DEVNULL)
        big, small, cfg = (os.path.join(d, x) for x in ("big.html", "small.html", "cfg.html"))
        cla.write_topology_html(big, cla.analyze_topology(logs, log=quiet))
        cla.write_topology_html(small, cla.analyze_topology(os.path.join(HERE, "fixtures", "topology"), log=quiet))
        fx = os.path.join(HERE, "fixtures", "config_diff")
        cla.write_config_diff_html(cfg, cla.analyze_config_diff(os.path.join(fx, "old"), os.path.join(fx, "new"), log=quiet))
        jobs = [(topology_round, small, 60), (config_round, cfg, 60), (topology_round, big, 40)]
        browser, end, rounds = p.chromium.launch(), time.time() + seconds, 0
        while time.time() < end or (seed is not None and rounds < 1):
            s = seed if seed is not None else random.randrange(10 ** 8)
            fn, path, steps = jobs[s % len(jobs)]
            ctx = browser.new_context(viewport={"width": 1500, "height": 850}, reduced_motion="reduce", accept_downloads=True)
            ctx.set_default_timeout(8000)
            try:
                problem, m = fn(ctx, s, path, d, steps)
                trail = m.trail
            except Error as e:
                problem, trail = f"操作沒有回應：{e}"[:600], []
            ctx.close()
            rounds += 1
            if problem:
                print(f"✗ 種子 {s}（{fn.__name__}）\n{problem}\n最後的動作：{' → '.join(trail[-12:])}")
                return 1
            if seed is not None:
                break
        browser.close()
    print(f"亂按測試：{rounds} 輪、{seconds} 秒、沒有找到問題")
    return 0


if __name__ == "__main__":
    sys.exit(main())
