"""
介面健康檢查測試（V24）：只使用 tests/fixtures/interfaces 的合成 Log
（由 tests/make_interface_fixtures.py 產生，每條判斷規則各有一個介面）。
"""
import importlib.util
import os
import tempfile
import unittest

from openpyxl import load_workbook

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FX = os.path.join(ROOT, "tests", "fixtures")
IFX = os.path.join(FX, "interfaces")
_spec = importlib.util.spec_from_file_location("cla", os.path.join(ROOT, "Cisco_Log_Analysis.py"))
cla = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cla)


class TestHealthScenario(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hr = cla.analyze_health(IFX, log=lambda _m: None)
        cls.dev = {d.host: d for d in cls.hr.devices}
        cls.ios = {r.name: r for r in cls.dev["ACC-STK-IF"].rows}
        cls.nx = {r.name: r for r in cls.dev["N9K-IF"].rows}

    def level(self, row):
        return cla.LEVEL_NAME[row.level]

    def test_physical_only(self):
        self.assertEqual(len(self.ios), 12)                       # Vlan1 / Po1 不列入
        self.assertNotIn("Po1", self.ios)
        self.assertEqual(sorted(self.nx), ["Eth1/1", "Eth1/2", "Eth1/3", "Eth1/4", "Eth1/5", "mgmt0"])

    def test_err_disabled_with_reason(self):
        r = self.ios["Gi1/0/4"]
        self.assertEqual((r.status, self.level(r), r.errdis_reason), ("err-disabled", "嚴重", "bpduguard"))
        self.assertEqual((self.nx["Eth1/3"].status, self.level(self.nx["Eth1/3"])), ("err-disabled", "嚴重"))

    def test_duplex_rules(self):
        self.assertEqual(self.level(self.ios["Gi1/0/2"]), "警告")          # a-half + late collision
        self.assertIn("late collision 412", self.ios["Gi1/0/2"].findings[0].title)
        self.assertEqual(self.level(self.ios["Gi1/0/3"]), "警告")          # 全雙工卻有 collisions
        self.assertIn("全雙工卻有 collisions", self.ios["Gi1/0/3"].findings[0].title)

    def test_crc_ratio(self):
        self.assertEqual(self.level(self.ios["Gi1/0/5"]), "注意")          # 20 / 5000 萬
        self.assertEqual(self.level(self.ios["Gi1/0/6"]), "警告")          # 0.5%，含 counters errors 的 Align
        self.assertIn("Align 3", self.ios["Gi1/0/6"].findings[0].title)

    def test_not_judged(self):
        for name in ("Gi1/0/1", "Gi1/0/7", "Gi1/0/8"):
            self.assertEqual(self.ios[name].level, cla.LV_OK, name)
        self.assertEqual((self.ios["Gi1/0/7"].status, self.ios["Gi1/0/8"].status), ("notconnect", "disabled"))

    def test_output_drops_c9000_bytes(self):
        r = self.ios["Te1/1/1"]                                         # 3,000 萬 / 10 億 bytes
        self.assertAlmostEqual(r.drop_pct, 0.03)
        self.assertEqual(self.level(r), "警告")

    def test_flaps_giants_buffers(self):
        self.assertEqual((self.ios["Gi2/0/1"].flaps, self.level(self.ios["Gi2/0/1"])), (12, "警告"))
        self.assertEqual(self.level(self.ios["Gi2/0/2"]), "注意")
        self.assertIn("overrun 120", self.ios["Gi2/0/3"].findings[0].title)

    def test_nxos_stomped_and_discard(self):
        self.assertEqual([f.title for f in self.nx["Eth1/1"].findings], ["Stomped CRC 1,832"])
        self.assertEqual(self.level(self.nx["Eth1/2"]), "警告")
        self.assertEqual(self.nx["Eth1/2"].flaps, 4)
        self.assertAlmostEqual(self.nx["Eth1/5"].drop_pct, 0.02)       # NX-OS 以封包數計

    def test_stats_and_items(self):
        self.assertEqual(self.hr.stats()["嚴重"], 2)
        items = cla.health_items(self.hr)
        self.assertEqual(items[0]["problems"], 9)
        self.assertTrue(all(r["level"] > 0 for it in items for r in it["rows"]))

    def test_excel(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "h.xlsx")
            cla.write_health_excel(out, self.hr)
            wb = load_workbook(out)
            self.assertEqual(wb.sheetnames, list(cla.HEALTH_SHEETS))
            s = wb["摘要"]
            self.assertEqual(s["A2"].value, "ACC-STK-IF")
            self.assertTrue(s["A2"].hyperlink.location.startswith("'介面明細'!A"))
            detail = wb["介面明細"]
            row = int(s["A2"].hyperlink.location.split("!A")[1])
            self.assertEqual(detail.cell(row, 1).value, "ACC-STK-IF")
            self.assertTrue(detail.cell(row, 2).value.startswith("▼ 12"))
            self.assertEqual(detail.row_dimensions[row + 1].outlineLevel, 1)
            self.assertEqual(wb["問題介面"]["A2"].value, "嚴重")
            self.assertEqual(wb["問題介面"].max_row, 14)              # 13 個問題介面
            self.assertEqual(wb["判斷規則"].max_row, len(cla.HEALTH_RULES) + 1)


class TestHealthEdgeCases(unittest.TestCase):
    def test_no_interface_data_and_unsupported(self):
        hr = cla.analyze_health(FX, log=lambda _m: None)
        result = {d.host: d.result for d in hr.devices}
        self.assertEqual(result["CORE-STK"], "無介面資料")
        self.assertEqual(result["aruba-core"] if "aruba-core" in result else "此平台未支援", "此平台未支援")
        self.assertIn("此平台未支援", result.values())

    def test_iface_key(self):
        for a, b in (("GigabitEthernet1/0/1", "Gi1/0/1"), ("TenGigabitEthernet1/1/1", "Te1/1/1"),
                     ("TwentyFiveGigE1/0/1", "Twe1/0/1"), ("TwoGigabitEthernet1/0/1", "Tw1/0/1"),
                     ("Ethernet1/1", "Eth1/1"), ("FastEthernet0/1", "Fa0/1"), ("HundredGigE1/0/49", "Hu1/0/49")):
            self.assertEqual(cla.iface_key(a), cla.iface_key(b), a)
            self.assertEqual(cla.iface_short(a), b)

    def test_status_with_spaces_in_description(self):
        text = ("Port         Name               Status       Vlan       Duplex  Speed Type\n"
                "Gi1/0/9      link down to core  err-disabled 10           auto   auto 10/100/1000BaseTX\n")
        st = cla.parse_interfaces_status(text)[cla.iface_key("Gi1/0/9")]
        self.assertEqual((st["name"], st["status"], st["vlan"]), ("link down to core", "err-disabled", "10"))

    def test_fmt_ratio(self):
        self.assertEqual([cla.fmt_ratio(x) for x in (0, 0.005, 0.00012, 4e-7)],
                         ["0%", "0.50%", "0.012%", "0.000040%"])

    def test_cli_health(self):
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "h.xlsx")
            with contextlib.redirect_stdout(io.StringIO()) as buf:
                cla.main([IFX, "--health", "-o", out])
            self.assertTrue(os.path.exists(out))
            self.assertIn("[嚴重] ACC-STK-IF", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
