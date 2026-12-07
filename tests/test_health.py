"""
介面健康檢查測試（V24）：只使用 tests/fixtures/interfaces 的合成 Log
（由 tests/make_interface_fixtures.py 依各家官方文件的輸出格式產生，每條判斷規則各有一個介面）。
平台：Cisco IOS-XE（C9300 Stack）、NX-OS、Aruba AOS-CX、Cisco C1300、FortiGate、AireOS。
"""
import importlib.util
import os
import re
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
        cls.cx = {r.name: r for r in cls.dev["CX-ACC-IF"].rows}
        cls.sb = {r.name: r for r in cls.dev["C1300-IF"].rows}
        cls.fgt = {r.name: r for r in cls.dev["FGT-IF"].rows}
        cls.wlc = {r.name: r for r in cls.dev["WLC-IF"].rows}

    def level(self, row):
        return cla.LEVEL_NAME[row.level]

    def test_physical_only(self):
        self.assertEqual(len(self.ios), 13)                       # Vlan1 / Po1 不列入（Gi1/1/4 只在 status）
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

    def test_link_down_count_is_reference_only(self):
        r = self.ios["Gi2/0/1"]                     # Log 內 down 12 次 + 曾 link-flap err-disable、目前已恢復
        self.assertEqual((r.flaps, r.status, self.level(r)), (12, "connected", "注意"))
        self.assertEqual([f.title for f in r.findings], ["Log 內曾 err-disabled（原因：link-flap），目前已恢復"])
        self.assertNotIn("Link", " ".join(f.title for f in self.nx["Eth1/2"].findings))   # 4 次 down 不判定
        self.assertEqual(self.nx["Eth1/2"].flaps, 4)

    def test_giants_buffers(self):
        self.assertEqual(self.level(self.ios["Gi2/0/2"]), "注意")
        self.assertIn("overrun 120", self.ios["Gi2/0/3"].findings[0].title)

    def test_nxos_stomped_and_discard(self):
        self.assertEqual([f.title for f in self.nx["Eth1/1"].findings], ["Stomped CRC 1,832"])
        self.assertEqual(self.level(self.nx["Eth1/2"]), "警告")
        self.assertAlmostEqual(self.nx["Eth1/5"].drop_pct, 0.02)       # NX-OS 以封包數計

    def test_aoscx(self):
        cx = self.cx
        self.assertNotIn("vlan1", cx)
        self.assertEqual((cx["1/1/3"].c("crc"), self.level(cx["1/1/3"])), (800, "警告"))       # 新版 Statistics 表格
        self.assertEqual(self.level(cx["1/1/4"]), "警告")                                      # Half-duplex
        self.assertEqual((cx["1/1/5"].status, cx["1/1/5"].errdis_reason), ("err-disabled", "Disabled by VSX"))
        self.assertEqual((cx["1/1/6"].c("collisions"), self.level(cx["1/1/6"])), (25, "警告"))  # 舊版 Rx / Tx
        self.assertEqual((cx["1/1/7"].status, cx["1/1/7"].level), ("disabled", cla.LV_OK))
        self.assertEqual((cx["1/1/8"].status, cx["1/1/8"].level), ("notconnect", cla.LV_OK))   # 只在 brief
        self.assertAlmostEqual(cx["2/1/1"].drop_pct, 0.025)
        self.assertEqual(cx["2/1/1"].flaps, 37)                                               # Link transitions

    def test_c1300(self):
        sb = self.sb
        self.assertEqual(sorted(sb), ["Gi1/0/1", "Gi1/0/2", "Gi1/0/3", "Gi1/0/4", "Gi1/0/5", "Te1/0/1", "Te1/0/2"])
        self.assertEqual(sb["Gi1/0/1"].c("in_pkts"), 501200)                                   # In 表格加總
        self.assertEqual(sb["Gi1/0/2"].c("collisions"), 300)
        self.assertEqual([f.title for f in sb["Gi1/0/2"].findings], ["半雙工連線（half）"])      # 半雙工 collisions 正常
        self.assertEqual(self.level(sb["Gi1/0/3"]), "警告")                                    # FCS 120 / 60 萬
        self.assertEqual((sb["Gi1/0/4"].status, sb["Gi1/0/4"].errdis_reason), ("err-disabled", "port-security"))
        self.assertIn("late collision 9", sb["Gi1/0/5"].findings[0].title)

    def test_fortigate(self):
        f = self.fgt
        self.assertEqual(sorted(f), ["port1", "port2", "port3", "port4", "wan1", "x1", "x2"])
        self.assertEqual((f["port2"].c("crc"), self.level(f["port2"])), (3000, "警告"))     # 「:」格式
        self.assertEqual((f["port3"].duplex, f["port3"].c("collisions")), ("half", 40))     # 「=」格式
        self.assertEqual([x.title for x in f["port3"].findings], ["半雙工連線（half）"])
        self.assertEqual(f["port4"].status, "notconnect")
        self.assertEqual(f["wan1"].findings[0].title, "Input no buffer 500")                # Rx_Dropped

    def test_aireos(self):
        w = self.wlc
        self.assertEqual((w["Port 1"].status, w["Port 1"].speed, w["Port 1"].level), ("connected", "10000", 0))
        self.assertEqual(w["Port 2"].c("in_pkts"), 1000905)
        self.assertEqual(self.level(w["Port 2"]), "警告")                                    # FCS 900 + Undersize 5
        self.assertEqual(w["Port 2"].last_clear, "2 day 11 hr 16 min 23 sec")
        self.assertEqual(w["Port 3"].status, "notconnect")
        self.assertEqual(self.level(w["Port 4"]), "警告")                                    # 100 Half

    def test_dom_cisco(self):
        te = self.ios["Te1/1/1"]                    # 已連線，Rx 低於模組的 Low Warn 門檻 -9.9
        self.assertEqual((te.dom["rx"].value, te.dom["rx"].limits), (-10.9, (2.0, -1.0, -9.9, -13.9)))
        self.assertIn("光模組 Rx 光功率 -10.90 dBm（低於警告下限 -9.9 dBm）", [f.title for f in te.findings])
        self.assertEqual(self.ios["Gi1/1/4"].level, cla.LV_OK)           # 未連線的 Rx 低告警不判定
        eth5 = self.nx["Eth1/5"]                    # NX-OS 門檻順序 Alarm High / Low / Warning High / Low
        self.assertEqual(eth5.dom["rx"].limits, (1.99, -1.0, -9.91, -13.97))
        self.assertEqual(self.level(eth5), "嚴重")
        self.assertEqual(self.nx["Eth1/4"].level, cla.LV_OK)

    def test_dom_other_platforms(self):
        self.assertEqual(self.level(self.cx["1/1/1"]), "警告")             # AOS-CX Recent Alarms
        self.assertEqual(self.cx["1/1/2"].level, cla.LV_OK)                # 未連線
        te2 = self.sb["Te1/0/2"]                                            # C1300：0.02 mW → -16.99 dBm，W
        self.assertEqual((te2.dom["rx"].value, te2.dom["rx"].flag, self.level(te2)), (-16.99, "warning", "警告"))
        self.assertEqual(self.sb["Te1/0/1"].level, cla.LV_OK)
        self.assertEqual(self.level(self.fgt["x1"]), "警告")
        x2 = self.fgt["x2"]                         # 未連線，但溫度高告警不論連線狀態都判定
        self.assertEqual([f.title for f in x2.findings], ["光模組 模組溫度 78.20 °C（高於告警上限 75 °C）"])

    def test_dom_parsers_from_docs(self):
        r = cla.parse_ios_transceiver("Port Lane (dBm)\n  Optical Receive Power\nHu1/0/49  1  -2.1  2.0 -1.0 -9.9 -13.9\n"
                                      "            2  -14.5  2.0 -1.0 -9.9 -13.9\n")
        self.assertEqual(r["Hu1/0/49"]["rx"].state, "low alarm")          # 多 lane 取最嚴重
        self.assertEqual(cla.DomReading(-3.0, "", (0.0, 0.0, 0.0, 0.0)).state, "")   # 門檻全 0 = 模組未提供
        fgt = cla.parse_fgt_transceiver("Interface x9 - SFP/SFP+\n  Rx Power     (dBm)   -inf ?   -inf -inf -inf -inf\n")
        self.assertEqual(fgt, {})                                            # ? = suspect 不判定
        tv = cla.parse_aoscx_transceiver("1/2/1    QSFP+SR4  1        Tx power low alarm\n"
                                         "                            -17.00 dBm < -0.50 dBm\n"
                                         "                   2        Tx bias low warning\n")
        self.assertEqual((tv["1/2/1"]["tx"].flag, tv["1/2/1"]["bias"].flag), ("low alarm", "low warning"))

    def test_stats_and_items(self):
        self.assertEqual(self.hr.stats()["嚴重"], 5)
        items = cla.health_items(self.hr)
        self.assertEqual((items[0]["host"], items[0]["problems"]), ("FGT-IF", 5))         # 嚴重中 IP 最小
        self.assertTrue(all(r["level"] > 0 for it in items for r in it["rows"]))

    def test_excel(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "h.xlsx")
            cla.write_health_excel(out, self.hr)
            wb = load_workbook(out)
            self.assertEqual(wb.sheetnames, list(cla.HEALTH_SHEETS))
            s = wb["摘要"]
            self.assertEqual(s["A2"].value, "FGT-IF")
            self.assertEqual(s["D2"].value, "FG100FTK19000001, FG100FTK19000002")        # Serial Number
            self.assertTrue(s["A2"].hyperlink.location.startswith("'介面明細'!A"))
            detail = wb["介面明細"]
            row = int(s["A2"].hyperlink.location.split("!A")[1])
            self.assertEqual(detail.cell(row, 1).value, "FGT-IF")
            self.assertTrue(detail.cell(row, 2).value.startswith("▼ 7"))
            head = [c.value for c in detail[1]]
            x2 = next(r for r in detail.iter_rows(min_row=2, values_only=True) if r[0] == "FGT-IF" and r[1] == "x2")
            self.assertEqual(x2[head.index("模組溫度 (°C)")], 78.2)
            self.assertEqual(x2[head.index("Input 封包")], None)                  # 沒有計數器 → 空白
            self.assertEqual(detail.row_dimensions[row + 1].outlineLevel, 1)
            self.assertEqual(wb["問題介面"]["A2"].value, "嚴重")
            self.assertEqual(wb["問題介面"].max_row, 32)              # 31 個問題介面
            self.assertEqual(wb["判斷規則"].max_row, len(cla.HEALTH_RULES) + 1)
            self.assertEqual(wb["平台與指令"].max_row, len(cla.HEALTH_PLATFORMS) + 1)
            self.assertTrue(wb["判斷規則"]["E2"].hyperlink.target.startswith("https://"))


class TestHealthEdgeCases(unittest.TestCase):
    def test_no_interface_data_and_status_only(self):
        hr = cla.analyze_health(FX, log=lambda _m: None)
        dev = {d.host: d for d in hr.devices}
        self.assertEqual(dev["CORE-STK"].result, "無介面資料")
        self.assertIn("show interfaces", dev["CORE-STK"].note)
        self.assertEqual(dev["FGT-BRANCH"].result, "無介面資料")                 # .conf 備份檔沒有介面輸出
        cx = dev["6300-VSF"]                                                    # show tech 只有 brief
        self.assertEqual((cx.result, len(cx.rows)), ("正常", 3))
        self.assertIn("需補收 show interface", cx.top_issue())
        self.assertNotIn("此平台未支援", [d.result for d in hr.devices])

    def test_fortigate_tac_report_and_conf(self):
        """
        execute tac report 的 get hardware nic：NP6XLITE「Rx Pkts :N」與 igb「Rx_CRC_Errors   N」兩種格式；
        lan（硬體交換器）/ npu0_vlink0（Command fail）不是實體介面；同資料夾、排序在前的 .conf
        （無介面資料）不會蓋掉有資料的 Log。
        """
        hr = cla.analyze_health(FX, log=lambda _m: None)
        dev = {d.host: d for d in hr.devices}["FGT-DC"]
        self.assertEqual(dev.source, "FGT-DC_tac.log")
        rows = {r.name: r for r in dev.rows}
        self.assertEqual(sorted(rows), ["ha", "mgmt", "port1", "port16"])
        self.assertEqual(rows["ha"].counters["crc"], 120)
        self.assertEqual((rows["ha"].status, rows["ha"].speed, rows["ha"].duplex), ("connected", "1000", "full"))
        self.assertEqual(rows["mgmt"].status, "notconnect")
        self.assertEqual(rows["port16"].counters["in_pkts"], 6070962)
        self.assertEqual(sorted(dev.serials), ["FG201FTK26000001", "FG201FTK26000002"])

    def test_tech_section_ignores_table_rules(self):
        text = ("------------------ show interfaces counters ------------------\n"
                "Port       InUcastPkts\n---------- ------------ ------------ ------------\ngi1/0/1  5\n")
        idx = cla.CommandIndex(text, cla.TECH_SECTION_RE)
        self.assertEqual(len(idx), 1)                                           # 表格虛線不是區段標頭
        self.assertIn("gi1/0/1", idx.get("show interfaces counters"))

    def test_find_all_with_args(self):
        text = "FW # diag hard dev nic port1\nSpeed :1000\nFW # diagnose hardware deviceinfo nic wan1 | grep x\n" \
               "y\nFW # diagnose hardware deviceinfo nic\nlist\n"
        idx = cla.CommandIndex(text, re.compile(r"^FW # (?P<cmd>[^\n]*)", re.M))
        self.assertEqual(idx.find_all("diagnose hardware deviceinfo nic"), [(("port1",), "Speed :1000")])

    def test_fixed_columns_values_with_spaces(self):
        text = ("Pr  Type   Stat   Mode     Mode      Status   Status\n"
                "-- ------- ---- ------- ---------- ---------- ------\n"
                "1  Normal  Forw Enable  Auto       1000 Full  Up\n")
        self.assertEqual(cla.fixed_columns(text), [["1", "Normal", "Forw", "Enable", "Auto", "1000 Full", "Up"]])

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
