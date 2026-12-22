"""
Log 事件交叉分析測試（V28）：訊息解析、年份推算、各類事件規則，以及合成情境（tests/make_logevent_fixtures.py）
的交叉比對結果：兩端同時中斷 + CRC、Hello 逾時 + CPU、HSRP 與路由鄰居、MAC flapping 依拓樸分級、人為操作、
未接線光模組、重開機併入 Stack 訊息、緩衝區覆蓋、時間未同步。
"""
import os
import sys
import tempfile
import unittest
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import Cisco_Log_Analysis as cla  # noqa: E402

FX = os.path.join(HERE, "fixtures")
LOGEVENTS = os.path.join(FX, "logevents")


def classify(text):
    ln = cla.parse_log_lines(text)[0]
    hit = cla.classify_log(ln)
    return hit and hit[:2], hit and hit[2]


class TestParsing(unittest.TestCase):
    def test_ios_and_nxos_lines(self):
        lines = cla.parse_log_lines(
            "000123: *Dec 19 21:40:33.118 TW: %LINK-3-UPDOWN: Interface Gi1/0/1, changed state to down\n"
            "000123: *Dec 19 21:40:33.118 TW: %LINK-3-UPDOWN: Interface Gi1/0/1, changed state to down\n"   # 重複
            ".Dec 19 21:41:00: %SYS-5-CONFIG_I: Configured from console by admin on vty0 (192.0.2.50)\n"
            "2026 Oct 21 10:00:01 N9K %$ VDC-1 %$ %PLATFORM-2-PS_FAIL: Power supply 2 failed\n"
            "1w2d: %SYS-5-RESTART: System restarted --\n"
            "no log here\n")
        self.assertEqual(len(lines), 4)
        a, b, c, d = lines
        self.assertEqual((a.sync, a.fac, a.sev, a.mn, a.stamp[1:3]), ("*", "LINK", 3, "UPDOWN", (12, 19)))
        self.assertTrue(a.text.startswith("*Dec 19"))                     # 序號已去掉
        self.assertEqual(b.sync, ".")
        self.assertEqual((c.stamp[0], c.fac, c.mn), (2026, "PLATFORM", "PS_FAIL"))
        self.assertNotIn("VDC", c.text)
        self.assertEqual(d.stamp, ())

    def test_repeats_without_sequence_are_kept(self):
        # 只有 uptime 時間戳記（或同一秒）的相同訊息是真的發生多次，不可合併（V28 修正：之前會被當成重複行）
        flap = "%LINK-3-UPDOWN: Interface Gi1/0/4, changed state to down\n"
        self.assertEqual(len(cla.parse_log_lines("000001: 1w2d: " + flap + "000002: 1w2d: " + flap)), 2)
        self.assertEqual(len(cla.parse_log_lines("1w2d: " + flap + "1w2d: " + flap + flap)), 3)
        self.assertEqual(len(cla.parse_log_lines("000009: 1w2d: " + flap + "000009: 1w2d: " + flap)), 1)

    def test_merge_takes_max_count(self):
        a = cla.parse_log_lines("1d: %SYS-5-CONFIG_I: x\n1d: %SYS-5-CONFIG_I: x\n2d: %SYS-5-CONFIG_I: y\n")
        b = cla.parse_log_lines("1d: %SYS-5-CONFIG_I: x\n3d: %SYS-5-CONFIG_I: z\n")
        merged = cla.merge_log_lines([a, b])
        self.assertEqual([ln.text.split(": ", 1)[1] for ln in merged], ["%SYS-5-CONFIG_I: x"] * 2 +
                         ["%SYS-5-CONFIG_I: y", "%SYS-5-CONFIG_I: z"])

    def test_years_per_output(self):
        # show logging（只剩最近）+ show logging logfile（較長、跨年）：各份依自己的順序推算年份，再合併
        buf = "Jan  2 09:00:00: %SYS-5-CONFIG_I: Configured from console by admin on vty0\n"
        logfile = "Dec 31 23:00:00: %SYS-5-CONFIG_I: Configured from console by ops on vty0\n" + buf

        class Stub:
            content = ""

            def cmd(self, c):
                return {"show logging": buf, "show logging logfile": logfile,
                        "show clock": "*10:00:00.000 UTC Sat Jan 2 2027"}.get(c, "")
        info = cla.collect_log_info(Stub(), "Switch")
        self.assertEqual(info.total, 2)
        self.assertEqual((info.first, info.last), (datetime(2026, 12, 31, 23, 0), datetime(2027, 1, 2, 9, 0)))

    def test_year_rollover(self):
        lines = cla.parse_log_lines("Dec 31 23:59:00: %SYS-5-CONFIG_I: x\nJan  1 00:01:00: %SYS-5-CONFIG_I: y\n")
        cla._assign_years(lines, 2027)
        self.assertEqual([ln.ts for ln in lines], [datetime(2026, 12, 31, 23, 59), datetime(2027, 1, 1, 0, 1)])


class TestClassify(unittest.TestCase):
    def test_interfaces(self):
        self.assertEqual(classify("%LINK-3-UPDOWN: Interface GigabitEthernet1/0/48, changed state to down"),
                         ((cla.LC_FLAP, "Gi1/0/48"), {"down": True, "proto": False, "why": ""}))
        self.assertEqual(classify("%LINEPROTO-5-UPDOWN: Line protocol on Interface Vlan2, changed state to down")[0],
                         (cla.EV_LOGICAL, "Vlan2"))
        self.assertEqual(classify("%LINK-5-CHANGED: Interface Gi1/0/3, changed state to administratively down")[0],
                         (cla.EV_ADMIN, "Gi1/0/3"))
        self.assertEqual(classify("%ETHPORT-5-IF_DOWN_LINK_FAILURE: Interface Ethernet1/5 is down (Link failure)"),
                         ((cla.LC_FLAP, "Eth1/5"), {"down": True, "proto": False, "why": "Link failure"}))
        self.assertEqual(classify("%ETHPORT-5-IF_UP: Interface Ethernet1/36 is up in mode trunk")[1]["down"], False)
        self.assertEqual(classify("%ETHPORT-5-IF_DOWN_PORT_CHANNEL_MEMBERS_DOWN: Interface port-channel100 is down "
                                  "(No operational members)")[0], (cla.LC_FLAP, "Po100"))
        self.assertEqual(classify("%PM-4-ERR_DISABLE: bpduguard error detected on Gi1/0/12, putting Gi1/0/12 in "
                                  "err-disable state"), ((cla.LC_ERRDIS, "Gi1/0/12"), {"reason": "bpduguard"}))

    def test_nxos_down_reasons(self):
        """%ETHPORT-5-IF_DOWN_<原因> 依 Cisco NX-OS System Messages Reference 分流。"""
        nx = lambda mn, why, port="Ethernet1/7": classify(f"%ETHPORT-5-IF_DOWN_{mn}: Interface {port} is down ({why})")
        self.assertEqual(nx("ADMIN_DOWN", "Administratively down")[0], (cla.EV_ADMIN, "Eth1/7"))
        self.assertEqual(nx("CHANNEL_ADMIN_DOWN", "Channel admin down")[0], (cla.EV_ADMIN, "Eth1/7"))
        self.assertEqual(nx("INITIALIZING", "Initializing")[0], (cla.EV_SYSTEM, "Eth1/7"))
        self.assertEqual(nx("MODULE_REMOVED", "module removed")[0], (cla.EV_SYSTEM, "Eth1/7"))
        self.assertEqual(nx("SUSPENDED_BY_MODE", "Suspended due to incompatible mode"),
                         ((cla.LC_PCSUSPEND, "Eth1/7"), {"why": "Suspended due to incompatible mode"}))
        self.assertEqual(nx("NONE", "Transceiver Absent")[1], {"down": True, "proto": False, "why": "Transceiver Absent"})
        self.assertEqual(nx("HW_FAILURE", "Hardware Failure")[0], (cla.LC_FLAP, "Eth1/7"))
        self.assertEqual(nx("EPP_FAILURE", "Error Disabled - EPP Failure"),
                         ((cla.LC_ERRDIS, "Eth1/7"), {"reason": "EPP Failure"}))
        key, data = classify("%ETHPORT-4-IF_SFP_WARNING: Interface Ethernet1/49, Low Rx Power Warning")
        self.assertEqual((key[0], data["port"], data["kind"], data["value"]), (cla.LC_OPTIC, "Eth1/49", "warning", None))

    def test_l2_and_routing(self):
        key, data = classify("%SW_MATM-4-MACFLAP_NOTIF: Host 0011.2233.4455 in vlan 10 is flapping between port "
                             "Po1 and port Gi1/0/10")
        self.assertEqual(key, (cla.LC_MACFLAP, "VLAN 10：Gi1/0/10 ↔ Po1"))
        key, data = classify("%CDP-4-NATIVE_VLAN_MISMATCH: Native VLAN mismatch discovered on TenGigabitEthernet1/1/2 "
                             "(1), with SW-B TenGigabitEthernet1/1/1 (10).")
        self.assertEqual((key[0], data["mine"], data["theirs"], data["pport"]), (cla.LC_NATIVE, "1", "10", "Te1/1/1"))
        key, data = classify("%OSPF-5-ADJCHG: Process 100, Nbr 10.106.254.213 on Ethernet0 from FULL to DOWN, "
                             "Neighbor Down: Dead timer expired")
        self.assertEqual((key, data["down"], data["why"]), ((cla.LC_ROUTE, "OSPF 10.106.254.213"), True,
                                                            "Neighbor Down: Dead timer expired"))
        self.assertTrue(classify("%OSPF-5-ADJCHANGE: ospf-1 [3236] Nbr 192.0.2.26 on Vlan902 went DOWN")[1]["down"])
        self.assertFalse(classify("%OSPF-5-ADJCHANGE: ospf-1 [3236] Nbr 192.0.2.26 on Vlan902 went FULL")[1]["down"])
        _, data = classify("%DUAL-5-NBRCHANGE: EIGRP-IPv4 1: Neighbor 172.30.24.12 (Vlan28) is down: holding time "
                           "expired")
        self.assertEqual((data["iface"], data["why"]), ("Vlan28", "holding time expired"))
        _, data = classify("%EIGRP-5-NBRCHANGE_DUAL: eigrp-10 [4049] (default-base) IP-EIGRP(0) 10: Neighbor "
                           "192.0.2.84 (Vlan1064) is down: holding time expired")
        self.assertEqual((data["proto"], data["down"]), ("EIGRP", True))
        _, data = classify("%BGP-5-ADJCHANGE: neighbor 192.0.2.9 Down BGP Notification sent")
        self.assertEqual((data["proto"], data["down"]), ("BGP", True))

    def test_severity_number_is_ignored(self):
        """同一訊息在不同版本嚴重度不同（HSRP-5 / HSRP-6、SFF8472-3 / -5）都要收。"""
        for sev in (5, 6):
            key, data = classify(f"%HSRP-{sev}-STATECHANGE: Vlan200 Grp 100 state Active -> Speak")
            self.assertEqual((key, data["from"], data["to"]), ((cla.LC_HSRP, "Vlan200 Grp 100"), "Active", "Speak"))
        for sev in (3, 5):
            key, data = classify(f"%SFF8472-{sev}-THRESHOLD_VIOLATION: Te2/1/5: Rx power low warning; Operating value: "
                                 "-9.9 dBm, Threshold value: -9.9 dBm.")
            self.assertEqual((key[0], data["port"], data["value"]), (cla.LC_OPTIC, "Te2/1/5", -9.9))

    def test_platform_and_security(self):
        self.assertEqual(classify("%SPANTREE-5-ROOTCHANGE: Root Changed for vlan 103: New Root Port is "
                                  "Port-channel1. New Root Mac Address is 001e.4a37.2667")[1]["vlan"], "103")
        self.assertEqual(classify("%PLATFORM_FEP-6-FRU_PS_OIR: Switch 1: FRU power supply B removed")[0],
                         (cla.LC_ENV, "電源（成員 1）"))
        self.assertIsNone(classify("%PLATFORM_FEP-6-FRU_PS_OIR: Switch 1: FRU power supply B inserted")[0])
        self.assertEqual(classify("%SYS-5-RELOAD: Reload requested by admin on vty0 (192.0.2.50). Reload Reason: "
                                  "Reload Command.")[1], {"kind": "RELOAD", "by": "admin"})
        self.assertEqual(classify("%STACKMGR-6-SWITCH_ADDED: Switch 2 R0/0: stack_mgr: Switch 2 has been added to "
                                  "the stack.")[0], (cla.LC_RESTART, "Stack 成員 2"))
        self.assertEqual(classify("%ILPOWER-5-ILPOWER_POWER_DENY: Interface Gi2/10: inline power denied. Reason: "
                                  "Requested power(16211) exceeds interface or module capability.")[0],
                         (cla.LC_POE, "Gi2/10"))
        self.assertIsNone(classify("%ILPOWER-5-POWER_GRANTED: Interface Gi0/2: Power Granted")[0])
        key, data = classify("%SEC_LOGIN-4-LOGIN_FAILED: Login failed [user: admin] [Source: 198.51.100.23] "
                             "[localport: 22] [Reason: Login Authentication Failed]")
        self.assertEqual((key[0], data["src"], data["user"]), (cla.LC_AUTH, "198.51.100.23", "admin"))
        self.assertEqual(classify("%SNMP-3-AUTHFAIL: Authentication failure for SNMP req from host 192.0.2.43")[1]
                         ["src"], "192.0.2.43")
        self.assertEqual(classify("%SYS-5-CONFIG_I: Configured from console by admin on vty0 (192.0.2.99)")[1],
                         {"by": "admin"})
        self.assertIsNone(classify("%DOT1X-5-FAIL: Authentication failed for client")[0])


class TestScenario(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, _, cls.results = cla.analyze_folder(LOGEVENTS, log=lambda _m: None)
        cls.hr = cla.build_health(cls.results)
        cls.log = cls.hr.log
        cls.dev = {d.host: d for d in cls.log.devices}

    def find(self, host, cat, obj_start):
        for r in self.log.rows:
            if r.host == host and r.cat == cat and r.obj.startswith(obj_start):
                return r
        self.fail(f"找不到 {host} {cat} {obj_start}")

    def test_counts(self):
        self.assertEqual(self.log.counts(), {"嚴重": 6, "警告": 14, "注意": 8})
        self.assertEqual([r.level for r in self.log.rows], sorted((r.level for r in self.log.rows), reverse=True))

    def test_both_ends_flap_with_crc(self):
        acc = self.find("LOG-ACC", cla.LC_FLAP, "Te1/1/1")
        core = self.find("LOG-CORE", cla.LC_FLAP, "Te1/1/1")
        for r in (acc, core):
            self.assertEqual((r.level, r.count), (cla.LV_CRIT, 6))
            self.assertIn("兩端同時中斷", r.judgment)
        self.assertTrue(any("6 次時間差 ≤ 3 秒" in x for x in acc.evidence))
        self.assertTrue(any(x.startswith("介面健康：CRC 18,402") for x in acc.evidence))
        self.assertTrue(any(x.startswith("對端介面健康：CRC 18,402") for x in core.evidence))

    def test_hello_timeout_and_hsrp(self):
        r = self.find("LOG-CORE", cla.LC_ROUTE, "EIGRP 192.0.2.73")
        self.assertEqual(r.judgment, "不是介面中斷造成：Hello / Hold time 逾時，CPU 偏高")
        self.assertIn("同時間 Te1/1/2 沒有 down 紀錄", r.evidence)
        h = self.find("LOG-CORE", cla.LC_HSRP, "Vlan100 Grp 1")
        self.assertEqual(h.level, cla.LV_WARN)
        self.assertIn("同時間路由鄰居中斷：EIGRP 192.0.2.73", h.evidence)

    def test_route_down_caused_by_interface(self):
        r = self.find("LOG-DIST", cla.LC_ROUTE, "OSPF 192.0.2.80")
        self.assertEqual(r.judgment, "介面中斷造成鄰居中斷")
        nx = self.find("LOG-NX", cla.LC_ROUTE, "OSPF 192.0.2.91")
        self.assertIn("同時間 Eth1/49 有 down 紀錄（1 次）", nx.evidence)

    def test_macflap_by_topology(self):
        self.assertEqual(self.find("LOG-DIST", cla.LC_MACFLAP, "VLAN 20").level, cla.LV_CRIT)
        ap = self.find("LOG-ACC", cla.LC_MACFLAP, "VLAN 30")
        self.assertEqual(ap.level, cla.LV_NOTE)
        self.assertIn("漫遊", ap.judgment)

    def test_human_and_edge_ports(self):
        r = self.find("LOG-ACC", cla.LC_FLAP, "Gi1/0/20")
        self.assertEqual((r.level, r.count), (cla.LV_NOTE, 3))
        self.assertTrue(r.judgment.startswith("人為操作"))
        self.assertFalse(any(x.host == "LOG-ACC" and x.obj == "Gi1/0/30" for x in self.log.rows))
        self.assertIn("一般 port 上下線 2 次未列入（多為終端開關機）", self.dev["LOG-ACC"].notes)

    def test_noise_filters(self):
        """shutdown 本身、重開機時的中斷、對端重開機、NX-OS 系統狀態都不單獨列，統計頁記次數。"""
        objs = {(r.host, r.cat, r.obj) for r in self.log.rows}
        self.assertNotIn(("LOG-ACC", cla.LC_FLAP, "Gi1/0/6"), objs)          # shutdown 後的 line protocol down
        self.assertNotIn(("LOG-ACC", cla.LC_FLAP, "Gi1/0/5"), objs)          # 重開機時的 AP port 中斷
        self.assertNotIn(("LOG-CORE", cla.LC_FLAP, "Te1/1/3"), objs)         # LOG-ACC 重開機造成
        self.assertIn("重開機 / Stack 成員異動時的介面中斷 1 次已併入「重開機 / Stack / HA」", self.dev["LOG-ACC"].notes)
        self.assertIn("對端重開機造成的介面中斷 1 次未列入（見對端的重開機列）", self.dev["LOG-CORE"].notes)
        self.assertIn("系統 / 模組狀態造成的 down 3 筆未列入（Initializing、module removed 等，NX-OS）",
                      self.dev["LOG-NX"].notes)
        self.assertIn("重開機前後的介面中斷 1 次已併入", self.find("LOG-ACC", cla.LC_RESTART, "整台設備").evidence)

    def test_nxos_rows(self):
        eth = self.find("LOG-NX", cla.LC_FLAP, "Eth1/49")
        self.assertEqual((eth.level, eth.count), (cla.LV_WARN, 6))
        self.assertIn("中斷原因：Link failure ×5、Transceiver Absent", eth.evidence)
        po = self.find("LOG-NX", cla.LC_FLAP, "Po10")
        self.assertEqual((po.level, po.judgment), (cla.LV_NOTE, "Port-channel 全部成員都斷線"))
        sus = self.find("LOG-NX", cla.LC_PCSUSPEND, "Eth1/51")
        self.assertEqual((sus.level, sus.count, sus.judgment), (cla.LV_WARN, 2, "兩端 Port-channel 模式不一致（incompatible mode）"))
        self.assertFalse(any(r.host == "LOG-NX" and r.obj in ("Eth1/1", "Eth1/20") for r in self.log.rows))

    def test_optics_errdisable_env_restart(self):
        self.assertEqual(self.find("LOG-ACC", cla.LC_OPTIC, "Te1/1/1").level, cla.LV_WARN)
        spare = self.find("LOG-ACC", cla.LC_OPTIC, "Te1/1/4")
        self.assertEqual(spare.level, cla.LV_NOTE)
        self.assertIn("未連線", spare.judgment)
        self.assertEqual(self.find("LOG-ACC", cla.LC_ERRDIS, "Gi1/0/12").level, cla.LV_CRIT)
        self.assertEqual(self.find("LOG-CORE", cla.LC_ENV, "電源（成員 3）").level, cla.LV_CRIT)
        boot = self.find("LOG-ACC", cla.LC_RESTART, "整台設備")
        self.assertEqual((boot.level, boot.judgment), (cla.LV_NOTE, "人為重開機（reload 指令）"))
        self.assertIn("開機時的 Stack 成員訊息 2 筆已併入", boot.evidence)
        self.assertEqual(self.find("LOG-CORE", cla.LC_RESTART, "Stack 成員 3").level, cla.LV_WARN)

    def test_cdp_mismatch_cross_checked(self):
        r = self.find("LOG-CORE", cla.LC_NATIVE, "Te1/1/2")
        self.assertIn("拓樸解析同樣判定（兩端 CDP 宣告不同）", r.evidence)
        self.assertIn("對端 LOG-DIST 的 Log 也有同樣訊息", r.evidence)

    def test_auth_threshold(self):
        self.assertEqual(self.find("LOG-CORE", cla.LC_AUTH, "SNMP").count, 12)
        self.assertEqual(self.find("LOG-ACC", cla.LC_AUTH, "登入失敗").count, 15)

    def test_device_stats(self):
        dist = self.dev["LOG-DIST"]
        self.assertEqual((dist.info.total, dist.info.logged, dist.info.sync), (156, 9000, "*"))
        self.assertTrue(dist.notes[0].startswith("緩衝區已覆蓋：共記錄 9,000 筆，只剩最近 156 筆"))
        self.assertTrue(any(x.startswith("設備時間不可信") for x in dist.notes))
        self.assertEqual(self.dev["LOG-CORE"].info.sync, "")
        self.assertEqual(self.dev["LOG-NX"].info.sync, "nx")
        self.assertEqual(self.dev["LOG-CORE"].info.first, datetime(2026, 12, 14, 3, 0, 20))

    def test_excel(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "health.xlsx")
            cla.write_health_excel(path, self.hr)
            from openpyxl import load_workbook
            wb = load_workbook(path)
            self.assertEqual(wb.sheetnames, list(cla.HEALTH_SHEETS))
            ws = wb["Log 事件"]
            self.assertEqual([c.value for c in ws[1]], cla.LOG_EVENT_COLS)
            self.assertEqual(ws.max_row, 28 + 1)
            self.assertEqual(ws["A2"].value, "嚴重")
            self.assertEqual(wb["Log 事件統計"].max_row, 4 + 1)
            self.assertEqual(wb["Log 事件規則"].max_row, len(cla.LOG_RULES) + 1)
            self.assertTrue(wb["Log 事件規則"]["F2"].hyperlink.target.startswith("https://www.cisco.com/"))
            self.assertEqual(cla.report_kind(path), "health")


class TestOtherPlatforms(unittest.TestCase):
    def test_unsupported_platforms_are_marked(self):
        _, _, results = cla.analyze_folder(FX, log=lambda _m: None)
        log = cla.build_health(results).log
        notes = {d.host: d.notes for d in log.devices}
        for host in ("FGT-DC", "6300-VSF", "C1300-ACCESS", "WLC5520"):
            self.assertIn("此平台第一版先不解析 Log 事件", notes[host])
        self.assertTrue(all(r.host in ("CORE-STK", "N9K-LEAF") for r in log.rows))

    def test_same_device_twice_counts_once(self):
        # 同一台設備的 Log 出現兩份（HA、或複製了一份）：事件次數不可加倍；另外提醒報表會列兩次
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(LOGEVENTS, "192.0.2.72@LOG-ACC.log")
            for name in ("192.0.2.72@LOG-ACC.log", "192.0.2.72@LOG-ACC (2).log"):
                with open(src, "rb") as f, open(os.path.join(d, name), "wb") as g:
                    g.write(f.read())
            msgs = []
            _, _, results = cla.analyze_folder(d, log=msgs.append)
            twice = {(r.cat, r.obj): r.count for r in cla.build_health(results).log.rows}
            _, _, results = cla.analyze_folder(LOGEVENTS, log=lambda _m: None)
            once = {(r.cat, r.obj): r.count for r in cla.build_health(results).log.rows if r.host == "LOG-ACC"}
        self.assertEqual(twice, once)
        warn = [m for m in msgs if "[WARN]" in m]
        self.assertEqual(len(warn), 1, msgs)
        self.assertIn("2 個檔案", warn[0])

    def test_unknown_hosts_are_not_merged(self):
        a = cla.FileResult("a.log", "Switch")
        b = cla.FileResult("b.log", "Switch")
        for r, port in ((a, "Gi1/0/1"), (b, "Gi1/0/2")):
            r.topo = cla.TopoInfo("Unknown", "Switch", [], [], "", "", "Single", r.source)
            r.logs = cla.LogInfo(True, total=1)
            ln = cla.parse_log_lines(f"%PM-4-ERR_DISABLE: bpduguard error detected on {port}, "
                                     f"putting {port} in err-disable state\n")[0]
            ln.cat, ln.obj, ln.data = cla.classify_log(ln)
            r.logs.events.append(ln)
        log = cla.build_log_events([a, b], [])
        self.assertEqual(len(log.devices), 2)
        self.assertEqual(sorted(r.source for r in log.rows), ["a.log", "b.log"])

    def test_row_cap(self):
        row = lambda i: cla.LogEventRow(cla.LV_NOTE, "H", "", cla.LC_FLAP, f"Gi1/0/{i}", 1, "", "", [], "", "", "", "")
        capped = cla._cap_rows([row(i) for i in range(25)])
        self.assertEqual(len(capped), cla.LOG_MAX_ROWS)
        self.assertEqual((capped[-1].cat, capped[-1].obj, capped[-1].count), (cla.LC_OTHER, "另外 6 項", 6))


if __name__ == "__main__":
    unittest.main()
