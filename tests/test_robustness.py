"""
穩定性測試：收集不完整、混到雜訊的 Log 也不能讓程式當掉，也不能讓設備從報表消失。
每一項都對應一個實際發生過或用 tests/fuzz_logs.py 找到的問題。
"""
import contextlib
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from openpyxl import load_workbook

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import Cisco_Log_Analysis as cla  # noqa: E402
import fuzz_logs  # noqa: E402

FIXTURES = os.path.join(HERE, "fixtures")
STACK = os.path.join(FIXTURES, "192.0.2.10@CORE-STK.log")


class TestNoise(unittest.TestCase):
    """終端機雜訊與壞掉的數字。"""

    def analyze(self, text, name="a.log"):
        """寫成檔案後分析，回傳（設備列, 執行 Log, 單檔結果）。"""
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, name), "w", encoding="utf-8") as f:
                f.write(text)
            lines = []
            devices, _aps, results = cla.analyze_folder(d, log=lines.append)
            return devices, "\n".join(lines), results[0]

    def rows(self, text):
        """分析後的設備列；去掉每次都不同的群組鍵，才能比較兩份 Log 的結果。"""
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "a.log"), "wb") as f:                # 位元組寫入，保留測試用的換行
                f.write(text.encode("utf-8"))
            return [{k: v for k, v in r.items() if k != "_group"} for r in cla.analyze_folder(d, log=lambda _x: None)[0]]

    def test_control_characters_do_not_break_excel(self):
        # 終端機的嗶聲（\x07）等控制字元：Excel 不接受，以前整份報表都存不出來
        noise = "".join(map(chr, [*range(0, 9), *range(11, 13), *range(14, 32), 127]))
        text = re.sub(r"(%[A-Z]+-\d-)", lambda m: m.group(1) + noise, cla.read_log(STACK))
        devices, _log, _r = self.analyze(text.replace("hostname CORE-STK", "hostname CORE-STK\x07"))
        self.assertEqual(devices[0]["Hostname"], "CORE-STK")
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "r.xlsx")
            cla.write_excel(path, devices, [])
            self.assertIn("%", str(load_workbook(path)["Report"].cell(2, 10).value))

    def test_terminal_sequences_are_removed(self):
        for noise in ("\x1b[1;32m", "\x1b[?25l", "\x1b]0;SW1 - PuTTY\x07", "\x1b]0;title\x1b\\", "\x1b(B", "\x1b=", "\x1b[2J"):
            self.assertEqual(cla.clean_log(f"SW1{noise}#show version"), "SW1#show version", repr(noise))

    def test_typing_errors_fixed_with_backspace(self):
        # 打錯字按退格鍵，終端機記成「退格 + 空白 + 退格」；以前整個指令讀不到，型號、序號、版本都沒有
        self.assertEqual(cla.clean_log("SW1#shoe\x08 \x08w vre\x08 \x08\x08 \x08ersion\nA\n\x08 \x08B"), "SW1#show version\nA\nB")
        text = cla.read_log(STACK)
        typo = re.sub(r"(?m)^(CORE-STK#\s*)show ", "\\1shw\x08 \x08ow ", text)
        self.assertNotEqual(typo, text)
        self.assertEqual(self.rows(typo), self.rows(text))

    def test_doubled_carriage_return(self):
        # 換行存成 CR CR LF（換行被轉換兩次）：以前每行中間多一行空白，介面設定讀不到，OOB IP 變成 N/A
        self.assertEqual(cla.decode_log(b"a\r\r\nb\r\r\r\n\r\nc\r\rd"), "a\nb\n\nc\n\nd")
        text = cla.read_log(STACK)
        self.assertEqual(self.rows(text.replace("\n", "\r\r\n")), self.rows(text))

    def test_impossible_year_keeps_the_syslog(self):
        # 時鐘沒設定或損毀的年份：以前一行就讓整個 System Log 欄位沒有值
        for bad in ("0001-01-01T00:00:00+08:00", "9999-12-31T00:00:00+08:00"):
            text = cla.merge_syslog([[(bad, "%A-3-B: one"), ("Dec 20 10:34:18", "%A-3-B: two")]], 200)
            self.assertEqual(text, f"Dec 20 10:34:18 %A-3-B: two\n{bad} %A-3-B: one")

    def test_oversized_syslog_line_is_cut(self):
        # 最新一筆超過儲存格上限：以前整個 System Log 變成空白，看起來像沒有告警
        text = cla.merge_syslog([[("Dec 20 10:34:18", "%A-3-B: " + "x" * 40000)]], 200)
        self.assertTrue(text.startswith("Dec 20 10:34:18 %A-3-B: xxx"))
        self.assertLessEqual(len(text), cla.SYSLOG_MAX_CHARS)

    def test_one_bad_field_keeps_the_device(self):
        text = cla.read_log(STACK)
        rows = len(self.analyze(text)[0])
        for method, label in cla.BaseParser.STEPS:
            with mock.patch.object(cla.IOSSwitchParser, method, side_effect=ValueError("測試")):
                devices, log, result = self.analyze(text)
            self.assertEqual(result.error, "", label)
            self.assertIn(f"{label}（ValueError: 測試） 解析失敗，其他欄位正常", log)
            self.assertEqual(len(devices), 1 if method == "_parse_inventory" else rows, label)
            if method == "_parse_env":                       # 沒有判斷出來就不能寫「正常」
                self.assertEqual({d["Fan Status"] for d in devices} | {d["Power Status"] for d in devices}, {"N/A"})

    def test_broken_numbers(self):
        # 「5.0.0」這種壞掉的數字：該欄位沒有值，但不可出錯
        nxos = cla.read_log(os.path.join(FIXTURES, "198.51.100.20@N9K-LEAF.log"))
        nxos = re.sub(r"(?im)^.*five minutes:.*\n", "", nxos) + "\nCPU states  :   5.0.0% user,   1.0% kernel,   94.0% idle\n"
        self.assertEqual(self.analyze(nxos)[2].warnings, [])
        cx = "Transceiver in 1/1/1\n Temperature : 3.4.5C\n Voltage : 3.3V\n Rx Power : 0.5.1mW, -.dBm\n"
        self.assertEqual({k: v.value for k, v in cla.parse_aoscx_transceiver(cx)["1/1/1"].items()}, {"volt": 3.3})

    def test_port_channel_failure_is_reported(self):
        with mock.patch.object(cla, "collect_lags", side_effect=KeyError("x")):
            devices, log, _r = self.analyze(cla.read_log(STACK))
        self.assertTrue(devices)
        self.assertIn("Port-channel（KeyError: 'x'） 解析失敗", log)

    def test_random_damage(self):
        """固定種子的壞 Log 測試（完整版見 tools/maintain.py）。"""
        groups = fuzz_logs.load_corpus()
        for seed in range(12):
            self.assertEqual(fuzz_logs.run_round(seed, groups), [], f"種子 {seed}")


class TestConsole(unittest.TestCase):
    """命令提示字元的編碼與檔名。"""

    def test_console_that_cannot_show_chinese(self):
        for enc in ("cp950", "cp437", "ascii"):
            with tempfile.TemporaryDirectory() as d:
                r = subprocess.run([sys.executable, os.path.join(os.path.dirname(HERE), "Cisco_Log_Analysis.py"),
                                    os.path.join(FIXTURES, "topology_vpc"), "--all", "-o", os.path.join(d, "r.xlsx")],
                                   env=dict(os.environ, PYTHONIOENCODING=enc), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                self.assertEqual(r.returncode, 0, r.stdout[-800:])
                self.assertEqual(len(os.listdir(d)), 3, enc)

    def test_all_prints_the_real_file_names(self):
        # 檔名含時間：剛好跨過整分鐘時，印出的檔名也要和實際存檔一致
        names = iter(f"介面健康檢查_{i}.xlsx" for i in range(9))
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(out), \
                mock.patch.object(cla, "default_health_name", side_effect=lambda: next(names)):
            cla.main([os.path.join(FIXTURES, "fiber"), "--all", "-o", os.path.join(d, "r.xlsx")])
            saved = [f for f in os.listdir(d) if f.startswith("介面健康檢查")]
        self.assertEqual(len(saved), 1)
        self.assertIn(saved[0], out.getvalue())


if __name__ == "__main__":
    unittest.main()
