"""
光纖鏈路測試（V26）：CDP / LLDP 鄰居配對兩端介面、鏈路損耗（對端 Tx − 本端 Rx）、Rx 餘裕不足、
Rx 異常時依對端 Tx 判斷問題在光纖路徑還是對端發射。合成 Log 由 tests/make_fiber_fixtures.py 產生。
"""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import Cisco_Log_Analysis as cla  # noqa: E402

FIBER = os.path.join(HERE, "fixtures", "fiber")


def rows_of(hr):
    return {(d.host, r.name): r for d in hr.devices for r in d.rows}


class TestFiberLinks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hr = cla.analyze_health(FIBER, log=lambda _m: None)
        cls.rows = rows_of(cls.hr)

    def test_cdp_pair_and_loss(self):
        """CORE 以 CDP（Device ID 帶網域）、ACC 以 LLDP 回報對方 → 配成一對，兩個方向各算損耗。"""
        core, acc = self.rows[("FIBER-CORE", "Te1/0/1")], self.rows[("FIBER-ACC", "Te1/1/1")]
        self.assertEqual((core.peer, acc.peer), ("FIBER-ACC Te1/1/1", "FIBER-CORE Te1/0/1"))
        self.assertEqual((acc.peer_tx, acc.loss), (-2.4, 8.5))           # CORE Tx −2.4 − ACC Rx −10.9
        self.assertEqual((core.peer_tx, core.loss), (-2.5, 2.5))
        rx = [f for f in acc.findings if f.key == "dom:rx"][0]
        self.assertEqual(rx.level, cla.LV_WARN)
        self.assertIn("對端 FIBER-CORE Te1/0/1 Tx -2.40 dBm 正常、鏈路損耗 8.5 dB：問題在光纖路徑", rx.advice)

    def test_reverse_fill_from_one_side(self):
        """只有 AOS-CX 端回報 LLDP 鄰居：CORE Te1/0/2 也要補上對端；CORE Rx 餘裕 1.9 dB < 3 dB → 注意。"""
        core, cx = self.rows[("FIBER-CORE", "Te1/0/2")], self.rows[("FIBER-CX", "1/1/49")]
        self.assertEqual((core.peer, cx.peer), ("FIBER-CX 1/1/49", "FIBER-CORE Te1/0/2"))
        self.assertAlmostEqual(core.rx_margin, 1.9)
        self.assertEqual(core.loss, 5.0)
        notes = [f for f in core.findings if f.key == "dom:rx"]
        self.assertEqual([f.level for f in notes], [cla.LV_NOTE])
        self.assertIn("只剩 1.9 dB", notes[0].title)
        self.assertIn("問題在光纖路徑", notes[0].advice)
        self.assertIsNone(cx.rx_margin)                                   # AOS-CX 沒有門檻 → 不判斷餘裕

    def test_peer_log_missing(self):
        core = self.rows[("FIBER-CORE", "Te1/0/3")]
        self.assertEqual(core.peer, "FIBER-DIST Te1/0/1")
        self.assertIsNone(core.loss)
        rx = [f for f in core.findings if f.key == "dom:rx"][0]
        self.assertEqual(rx.level, cla.LV_CRIT)
        self.assertIn("放入對端 FIBER-DIST Te1/0/1 的 Log", rx.advice)

    def test_copper_neighbor_not_a_link(self):
        self.assertEqual(self.rows[("FIBER-CORE", "Gi1/0/1")].peer, "AP-2F-01 Gi0")
        names = [(k.a_row.name, k.b_row.name if k.b_row else None) for k in self.hr.links]
        self.assertEqual(names, [("Te1/0/3", None), ("Te1/0/1", "Te1/1/1"), ("Te1/0/2", "1/1/49")])

    def test_excel_links_sheet(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "fiber.xlsx")
            cla.write_health_excel(path, self.hr)
            from openpyxl import load_workbook
            wb = load_workbook(path)
            self.assertEqual(wb.sheetnames, list(cla.HEALTH_SHEETS))
            ws = wb["光纖鏈路"]
            head = [c.value for c in ws[1]]
            data = [dict(zip(head, [c.value for c in row])) for row in ws.iter_rows(min_row=2)]
            self.assertEqual([r["等級"] for r in data], ["嚴重", "警告", "注意"])
            self.assertIn("未放入", data[0]["說明"])
            self.assertEqual((data[1]["A→B 損耗 (dB)"], data[1]["B→A 損耗 (dB)"]), (8.5, 2.5))
            self.assertEqual(data[2]["A Rx 餘裕 (dB)"], 1.9)
            detail = wb["介面明細"]
            head = [c.value for c in detail[1]]
            row = next(dict(zip(head, [c.value for c in r])) for r in detail.iter_rows(min_row=2)
                       if r[0].value == "FIBER-ACC" and r[1].value == "Te1/1/1")
            self.assertEqual((row["對端"], row["對端 Tx (dBm)"], row["鏈路損耗 (dB)"]), ("FIBER-CORE Te1/0/1", -2.4, 8.5))
            # 新欄位不影響與上季比對（依欄名讀取）
            self.assertEqual(cla.report_kind(path), "health")
            rep = cla.load_health_report(path)
            self.assertIn("FIBER-ACC", {d.host for d in rep.devices})


class TestNeighborParsers(unittest.TestCase):
    def test_cdp_nxos(self):
        """NX-OS：Device ID 帶序號、另有 System Name（Cisco Nexus 指令參考範例格式）。"""
        text = """----------------------------------------
Device ID:N9K-SPINE-1(FDO00000001)
System Name: N9K-SPINE-1
Interface address(es):
    IPv4 Address: 198.51.100.1
Platform: N9K-C9364C, Capabilities: Router Switch IGMP Filtering Supports-STP-Dispute
Interface: Ethernet1/49, Port ID (outgoing port): Ethernet1/1
Holdtime: 173 sec
----------------------------------------
Device ID:N9K-SPINE-2(FDO00000002)
Interface: Ethernet1/50, Port ID (outgoing port): Ethernet1/1
"""
        self.assertEqual(cla.parse_cdp_detail(text), {"Ethernet1/49": ("N9K-SPINE-1", "Ethernet1/1"),
                                                      "Ethernet1/50": ("N9K-SPINE-2", "Ethernet1/1")})

    def test_lldp_nxos(self):
        text = """Capability codes:
  (R) Router, (B) Bridge, (T) Telephone, (C) DOCSIS Cable Device
Chassis id: aabb.cc00.0a01
Port id: Ethernet1/1
Local Port id: Eth1/49
Port Description: Ethernet1/1
System Name: N9K-SPINE-1
System Description: Cisco Nexus Operating System (NX-OS) Software 10.2(5)
Chassis id: aabb.cc00.0a02
Port id: Ethernet1/2
Local Port id: Eth1/50
System Name: N9K-SPINE-2
"""
        self.assertEqual(cla.parse_lldp_detail(text), {"Eth1/49": ("N9K-SPINE-1", "Ethernet1/1"),
                                                       "Eth1/50": ("N9K-SPINE-2", "Ethernet1/2")})

    def test_aoscx_table(self):
        """show lldp neighbor-info 表格（官方範例：LOCAL-PORT CHASSIS-ID PORT-ID PORT-DESC TTL SYS-NAME）。"""
        text = """LLDP Neighbor Information
=========================

LOCAL-PORT  CHASSIS-ID         PORT-ID     PORT-DESC     TTL    SYS-NAME
---------------------------------------------------------------------------
1/1/21      aa:bb:cc:00:0b:01  1/1/16      1/1/16        120    Core-1
1/1/22      aa:bb:cc:00:0b:02  1/1/16      1/1/16        120    Core-2
"""
        self.assertEqual(cla.parse_aoscx_lldp(text), {"1/1/21": ("Core-1", "1/1/16"), "1/1/22": ("Core-2", "1/1/16")})

    def test_rx_margin(self):
        limits = (2.0, -1.0, -9.9, -13.9)
        self.assertAlmostEqual(cla.rx_margin(cla.DomReading(-8.0, "", limits)), 1.9)
        self.assertIsNone(cla.rx_margin(cla.DomReading(-8.0, "", (-40.0, -40.0, -40.0, -40.0))))
        self.assertIsNone(cla.rx_margin(cla.DomReading(-8.0)))
        row = cla.IfaceRow("Te1/0/9", status="connected", dom={"rx": cla.DomReading(-6.0, "", limits)})
        cla.evaluate_interface(row)
        self.assertEqual(row.findings, [])                                # 餘裕 3.9 dB ≥ 3 dB
        row = cla.IfaceRow("Te1/0/9", status="notconnect", dom={"rx": cla.DomReading(-8.0, "", limits)})
        cla.evaluate_interface(row)
        self.assertEqual(row.findings, [])                                # 未連線不判斷


if __name__ == "__main__":
    unittest.main()
