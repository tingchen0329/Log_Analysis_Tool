"""
GUI 測試：用真的 Tk 視窗跑完整流程（按按鈕 → 背景解析 → 選存檔位置 → 寫檔 → 完成訊息），對話框以假的取代。
沒有 tkinter 或沒有畫面（一般 Linux 伺服器）時略過；Linux 可用 xvfb-run -a python -m unittest …
"""
import gc
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import Cisco_Log_Analysis as cla  # noqa: E402
import compare_scenario  # noqa: E402

LOGS = os.path.join(HERE, "fixtures", "topology_vpc")
CONFIGS = [os.path.join(HERE, "fixtures", "config_diff", d) for d in ("old", "new")]


def _has_display():
    if cla.tk is None:
        return False
    try:
        cla.tk.Tk().destroy()
        return True
    except cla.tk.TclError:
        return False


@unittest.skipUnless(_has_display(), "沒有 tkinter 或沒有畫面")
class GuiTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.said = []                                       # 跳出過的訊息：（種類, 內容）
        for kind in ("showinfo", "showwarning", "showerror"):
            self._patch(cla.messagebox, kind, lambda title, text, k=kind: self.said.append((k, text)))
        self.save_as = self._patch(cla.filedialog, "asksaveasfilename", lambda **kw: self.path(kw["initialfile"]))
        self.browser = self._patch(__import__("webbrowser"), "open", lambda url: True)
        self.root = cla.tk.Tk()
        self.addCleanup(self.close)
        self.app = cla.CiscoParserApp(self.root)

    def close(self):
        """Tk 物件只能在主執行緒回收：關視窗後立刻清乾淨，免得留到下一個測試的背景執行緒才回收而當掉。"""
        for t in threading.enumerate():
            if t is not threading.current_thread() and t.daemon:
                t.join(10)
        for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.after_cancel(job)
        self.root.destroy()
        self.app = self.root = None
        gc.collect()

    def _patch(self, owner, name, fn):
        p = mock.patch.object(owner, name, side_effect=fn)
        self.addCleanup(p.stop)
        return p.start()

    def path(self, name):
        return os.path.join(self.dir.name, name)

    def files(self):
        return sorted(os.listdir(self.dir.name))

    def log_text(self):
        return self.app.txt_log.get("1.0", "end")

    def wait(self, done, what, seconds=60):
        """等條件成立；期間照常處理視窗事件。只看條件、不靠固定等待時間，電腦慢也不會誤判。"""
        end = time.monotonic() + seconds
        while not done():
            self.assertLess(time.monotonic(), end, f"等不到：{what}\n{self.log_text()}")
            self.root.update()
            time.sleep(0.01)

    def press_run(self):
        self.app._on_run_btn_click()
        self.wait(lambda: self.app._btn_enabled, "按鈕恢復可按")

    # ── 五種功能 ─────────────────────────────────────────────────────────────
    def test_analyze_saves_both_reports(self):
        self.app.selected_path.set(LOGS)
        self.press_run()
        self.assertEqual(self.said, [("showinfo", "維護報表與介面健康檢查報表已儲存")])
        self.assertEqual(len(self.files()), 2, self.files())
        self.assertIn("解析完成", self.log_text())

    def test_health_and_topology_reuse_parsed_result(self):
        self.app.selected_path.set(LOGS)
        for mode, done in (("health", "介面健康檢查報表已儲存"), ("topology", "拓樸圖已儲存，並已用瀏覽器開啟")):
            self.app.set_mode(mode)
            self.press_run()
            self.assertEqual(self.said.pop(), ("showinfo", done))
        self.assertIn("沿用上次解析結果", self.log_text())
        self.assertEqual(self.browser.call_count, 1)

    def test_compare(self):
        self.app.set_mode("compare")
        for var, q in ((self.app.old_report, "Q2"), (self.app.new_report, "Q3")):
            path = self.path(f"{q}.xlsx")
            cla.write_excel(path, *compare_scenario.quarter(q))
            var.set(path)
        self.press_run()
        self.assertEqual(self.said, [("showinfo", "比對報表已儲存")])
        self.assertEqual(len(self.files()), 3, self.files())

    def test_config_diff(self):
        self.app.set_mode("configdiff")
        self.app.old_folder.set(CONFIGS[0])
        self.app.new_folder.set(CONFIGS[1])
        self.press_run()
        self.assertEqual(self.said, [("showinfo", "設定比對已儲存，並已用瀏覽器開啟")])
        self.assertEqual(self.files(), [cla.default_config_diff_name()])
        self.assertIn("4 台有改、1 台沒有改、1 台無法比對", self.log_text())
        self.assertEqual(self.browser.call_count, 1)

    def test_config_diff_wrong_folders(self):
        self.app.set_mode("configdiff")
        for old, new in (("", ""), (CONFIGS[0], ""), (CONFIGS[0], CONFIGS[0]), (self.dir.name, self.path("not-there")),
                         (CONFIGS[0], self.path("not-there"))):
            self.app.old_folder.set(old)
            self.app.new_folder.set(new)
            self.press_run()
            self.assertEqual(self.said.pop()[0], "showwarning", (old, new))
            self.assertEqual(self.said, [])

    def test_theme_and_mode_switch(self):
        for mode in ("compare", "configdiff", "health", "topology", "analyze"):
            self.app.set_mode(mode)
            self.app._toggle_theme()
            self.root.update()
            self.assertEqual(self.app.mode, mode)

    # ── 不順利的情況：一定要有訊息，而且按鈕要恢復可按 ────────────────────────
    def test_nothing_selected(self):
        self.app._on_run_btn_click()
        self.app.set_mode("compare")
        self.app._on_run_btn_click()
        self.assertEqual([k for k, _t in self.said], ["showwarning"] * 2)
        self.assertTrue(self.app._btn_enabled)

    def test_folder_removed(self):
        self.app.selected_path.set(self.path("not-there"))
        for mode in ("analyze", "health", "topology"):
            self.app.set_mode(mode)
            self.press_run()
            self.assertEqual(self.said.pop()[0], "showwarning", mode)

    def test_cancel_save_dialog(self):
        self.save_as.side_effect = lambda **_kw: ""
        self.app.selected_path.set(LOGS)
        for mode in ("analyze", "health", "topology"):
            self.app.set_mode(mode)
            self.press_run()
        self.assertEqual((self.files(), self.said), ([], []))

    def test_cannot_write(self):
        self.save_as.side_effect = lambda **kw: self.path(os.path.join("no-such-dir", kw["initialfile"]))
        self.app.selected_path.set(LOGS)
        for mode in ("analyze", "health", "topology"):
            self.app.set_mode(mode)
            self.press_run()
            self.assertEqual(self.said.pop()[0], "showerror", mode)

    def test_dialog_error_does_not_freeze_window(self):
        def broken(**_kw):
            raise RuntimeError("對話框打不開")
        self.save_as.side_effect = broken
        self.app.selected_path.set(LOGS)
        self.press_run()
        self.assertIn("對話框打不開", self.log_text())
        self.save_as.side_effect = lambda **kw: self.path(kw["initialfile"])     # 之後仍可正常使用
        self.press_run()
        self.assertEqual(self.said[-1][0], "showinfo")

    def test_health_failure_keeps_maintenance_report(self):
        self.app.selected_path.set(LOGS)
        with mock.patch.object(cla, "build_health", side_effect=RuntimeError("測試")):
            self.press_run()
        self.assertEqual(self.said, [("showinfo", "報表已儲存")])
        self.assertEqual(len(self.files()), 1, self.files())
        self.assertIn("介面健康檢查失敗", self.log_text())

    def test_log_is_shown_before_save_dialog(self):
        seen = []

        def dialog(**_kw):
            seen.append(self.log_text())
            return ""
        self.save_as.side_effect = dialog
        self.app.selected_path.set(LOGS)
        self.press_run()
        self.assertIn("解析完成", seen[0])


if __name__ == "__main__":
    unittest.main()
