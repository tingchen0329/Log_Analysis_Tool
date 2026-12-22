"""CLI 錯誤處理（V28）：資料夾不存在、輸出路徑無法寫入、參數組合錯誤時給清楚的訊息，不丟出 Traceback。"""
import contextlib
import io
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import Cisco_Log_Analysis as cla  # noqa: E402

FIXTURES = os.path.join(HERE, "fixtures")


def run(argv):
    """執行 CLI，回傳（SystemExit 的 code 或 None, stdout + stderr）。"""
    buf = io.StringIO()
    code = None
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        try:
            cla.main(argv)
        except SystemExit as e:
            code = e.code
    return code, buf.getvalue()


class TestCliErrors(unittest.TestCase):
    def test_missing_folder(self):
        code, out = run([os.path.join(HERE, "no-such-folder")])
        self.assertEqual(code, 2)
        self.assertIn("找不到 Log 資料夾", out)
        self.assertNotIn("Traceback", out)

    def test_folder_options_need_folder(self):
        for flag in ("--health", "--topology", "--all"):
            code, out = run([flag])
            self.assertEqual(code, 2, flag)
            self.assertIn("需要搭配 Log 資料夾", out)

    def test_output_folder_missing(self):
        with tempfile.TemporaryDirectory() as d:
            code, out = run([FIXTURES, "-o", os.path.join(d, "no-such-dir", "r.xlsx")])
        self.assertIsInstance(code, str)
        self.assertTrue(code.startswith("[ERR] 無法讀寫檔案"), code)

    def test_empty_folder_warns(self):
        with tempfile.TemporaryDirectory() as d:
            code, out = run([d, "-o", os.path.join(d, "r.xlsx")])
            self.assertIsNone(code)
            self.assertIn("[WARN] 資料夾內沒有 Log 檔案", out)
            self.assertTrue(os.path.exists(os.path.join(d, "r.xlsx")))


class TestUniquePath(unittest.TestCase):
    def test_existing_file_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "介面健康檢查_1222_0441.xlsx")
            self.assertEqual(cla.unique_path(p), p)
            open(p, "w").close()
            p2 = cla.unique_path(p)
            self.assertEqual(os.path.basename(p2), "介面健康檢查_1222_0441 (2).xlsx")
            open(p2, "w").close()
            self.assertEqual(os.path.basename(cla.unique_path(p)), "介面健康檢查_1222_0441 (3).xlsx")


if __name__ == "__main__":
    unittest.main()
