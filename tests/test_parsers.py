"""
解析器回歸測試（只使用 tests/fixtures 的合成 Log，不含任何客戶資料）。

執行：python -m unittest discover -s tests -v
"""
import importlib.util
import os
import tempfile
import unittest

from openpyxl import load_workbook

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURES = os.path.join(ROOT, "tests", "fixtures")

_spec = importlib.util.spec_from_file_location("cla", os.path.join(ROOT, "Cisco_Log_Analysis.py"))
cla = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cla)


def read_fixture(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as f:
        return f.read()


def analyze(*names):
    """只分析指定的 fixture 檔（放到暫存資料夾，模擬使用者的 Log 資料夾）。"""
    with tempfile.TemporaryDirectory() as d:
        for n in names:
            with open(os.path.join(FIXTURES, n), encoding="utf-8") as src, \
                 open(os.path.join(d, n), "w", encoding="utf-8") as dst:
                dst.write(src.read())
        devices, aps, results = cla.analyze_folder(d, log=lambda _m: None)
    return devices, aps, results


class TestCommandIndex(unittest.TestCase):
    def test_cisco_abbreviation_and_errors(self):
        log = ("SW#sh ver\nCisco IOS Software, Version 17.9\n"
               "SW#show in\n% Ambiguous command: \"show in\"\n"
               "SW#show inventory\nNAME: \"1\"\n"
               "SW#show processes cpu | i CPU\nCPU utilization for five seconds: 1%/0%; five minutes: 3%\n"
               "SW#end\n")
        idx = cla.build_prompt_index(log)
        self.assertTrue(idx.get("show version").startswith("Cisco IOS"))
        self.assertEqual(idx.get("show inventory"), 'NAME: "1"')          # 跳過錯誤輸出
        self.assertIn("five minutes: 3%", idx.get("show processes cpu"))  # 管線過濾版本備援
        self.assertEqual(idx.get("show interfaces"), "")

    def test_pasted_command_list_is_ignored(self):
        log = "N9K# terminal length 0\n!\nshow version\nshow inventory\nN9K# show version\nNXOS: version 10.3(6)\nN9K# exit\n"
        self.assertIn("NXOS", cla.build_prompt_index(log).get("show version"))


    def test_single_letter_abbreviation(self):
        """V23：sh ip int b / sh run 等常見縮寫；有歧義的縮寫設備會回錯誤，輸出被略過。"""
        log = ("SW#sh ip int b\nInterface  IP-Address  OK? Method Status Protocol\nVlan10  192.0.2.1  YES NVRAM up up\n"
               "SW#sh r\n% Ambiguous command:  \"sh r\"\n"
               "SW#sh run\nhostname SW\n"
               "SW#end\n")
        idx = cla.build_prompt_index(log)
        self.assertIn("Vlan10", idx.get("show ip interface brief"))
        self.assertEqual(idx.get("show running-config"), "hostname SW")
        self.assertEqual(idx.get("show redundancy"), "")


class TestReadLog(unittest.TestCase):
    """V23：編碼自動判斷與分頁殘留清除。"""

    BASE = "SW#show version\nCisco IOS Software, Version 17.9\n  Model number : C9300-48P\nSW#end\n"

    def read(self, data: bytes) -> str:
        with tempfile.NamedTemporaryFile(suffix=".log", delete=False) as f:
            f.write(data)
        try:
            return cla.read_log(f.name)
        finally:
            os.unlink(f.name)

    def test_encodings(self):
        for data in (self.BASE.encode("utf-8"), b"\xef\xbb\xbf" + self.BASE.encode("utf-8"),
                     self.BASE.encode("utf-16"), self.BASE.encode("utf-16-le"),
                     self.BASE.replace("\n", "\r\n").encode("utf-8")):
            self.assertEqual(self.read(data), self.BASE)

    def test_big5(self):
        text = "SW#show running-config\ndescription 機房一樓\nSW#end\n"
        self.assertEqual(self.read(text.encode("cp950")), text)

    def test_pager_putty_and_cr(self):
        putty = "SW#show version\nCisco IOS Software, Version 17.9\n --More-- \x08\x08\x08\x08\x08\x08\x08\x08\x08\x08          \x08\x08\x08\x08\x08\x08\x08\x08\x08\x08  Model number : C9300-48P\nSW#end\n"
        crt = "SW#show version\r\nCisco IOS Software, Version 17.9\r\n --More-- \r          \r  Model number : C9300-48P\r\nSW#end\r\n"
        aireos = "SW#show version\nCisco IOS Software, Version 17.9\n--More-- or (q)uit\n  Model number : C9300-48P\nSW#end\n"
        for raw in (putty, crt, aireos):
            self.assertEqual(self.read(raw.encode("utf-8")), self.BASE, repr(raw[:60]))

    def test_ansi_codes(self):
        raw = self.BASE.replace("Cisco", "\x1b[1;32mCisco\x1b[0m")
        self.assertEqual(self.read(raw.encode("utf-8")), self.BASE)


class TestC9800HA(unittest.TestCase):
    def test_ha_pair_rows(self):
        devices, aps, _ = analyze("10.0.0.10@WLC-HA.log")
        self.assertEqual(len(devices), 2)
        active, standby = devices
        self.assertTrue(active["HA Role"].startswith("Active (Chassis 2)"))
        self.assertEqual(active["Serial Number"], "FCLTEST0002")
        self.assertEqual(active["OOB IP"], "10.0.0.10")                    # WMI primary，不是 RMI secondary
        self.assertIn("15838712K", active["Memory Usage"])                 # platform sorted 優先
        self.assertEqual(standby["Hostname"], "○ (HA)")
        self.assertEqual(standby["Serial Number"], "FCLTEST0001")
        self.assertEqual(len(aps), 1)
        self.assertEqual(aps[0]["source"], "10.0.0.10@WLC-HA.log")


class TestFortiGate(unittest.TestCase):
    def test_ha_cluster_merged_by_serial(self):
        devices, _, results = analyze("10.1.1.1@FGT-HQ-primary.log", "10.1.1.2@FGT-HQ-secondary.log")
        self.assertTrue(all(r.dev_type == "FortiGate" for r in results))
        self.assertEqual(len(devices), 2)                                  # 兩份 Log、兩台、不重複
        primary, secondary = devices
        self.assertEqual((primary["HA Role"], primary["Serial Number"]), ("Primary", "FG100FTK19000001"))
        self.assertEqual((secondary["HA Role"], secondary["Serial Number"]), ("Secondary", "FG100FTK19000002"))
        self.assertEqual(primary["Model"], "FortiGate-100F")
        self.assertEqual(primary["Firmware Version"], "v7.2.8 build1639")
        self.assertEqual(primary["OOB IP"], "10.1.1.1")
        self.assertEqual(primary["CPU Usage"], "4%")                       # 100 − 96% idle
        self.assertEqual(primary["Power Status"], "異常")                  # PS2 VIN alarm=1
        self.assertEqual(secondary["Power Status"], "正常")                # 取自 Secondary 自己的 Log
        self.assertEqual(primary["HA Status"], "OK｜in-sync")
        self.assertEqual(secondary["CPU Usage"], "1%")
        log = primary["System Log"].splitlines()
        self.assertEqual(log, ["2024-05-01 14:59:00 [warning] Power supply failure: Power supply 2 failure"])

    def test_backup_conf_only(self):
        devices, _, _ = analyze("FGT-BRANCH.conf")
        r = devices[0]
        # 型號：首行平台代碼 FG60F 與 config system global 的 alias「FortiGate-60F」對得上 → 用 alias
        self.assertEqual((r["Hostname"], r["Model"], r["Firmware Version"]),
                         ("FGT-BRANCH", "FortiGate-60F", "v7.0.15 build0632"))
        self.assertEqual(r["OOB IP"], "192.168.10.1")
        self.assertEqual((r["CPU Usage"], r["Fan Status"], r["Power Status"]), ("N/A", "N/A", "N/A"))
        self.assertEqual(r["HA Role"], "Standalone")                       # 沒有 config system ha

    def test_tac_report_with_diagnose_ha_and_conf_merged(self):
        """
        execute tac report（「### 指令」區段）+ 同 hostname 的 .conf：
          get system performance status 只在 TAC 內 → CPU / Memory / Uptime 要讀得到
          HA 成員只有 diagnose sys ha status → 列出對端序號，對端 hostname 不同步（仍為出廠名稱）
          .conf 沒有序號 → 併入 CLI 那一列，不另列一台
        """
        devices, _, results = analyze("FGT-DC_tac.log", "FGT-DC.conf")
        self.assertEqual(len(devices), 2)
        primary, peer = devices
        self.assertEqual((primary["HA Role"], primary["Serial Number"]), ("Primary", "FG201FTK26000001"))
        self.assertEqual((peer["HA Role"], peer["Serial Number"]), ("Secondary", "FG201FTK26000002"))
        self.assertEqual((peer["Hostname"], peer["Model"]), ("○ (HA)", "FortiGate-201F"))
        self.assertEqual(primary["OOB IP"], "192.0.2.11")                  # 略過出廠 IP 192.168.1.99 的 mgmt
        self.assertEqual(primary["CPU Usage"], "3%")
        self.assertIn("(56.0%)", primary["Memory Usage"])
        self.assertEqual((primary["Uptime"], primary["Sessions"]), ("38 days, 22 hours, 58 minutes", "4682（1 分鐘平均）"))
        self.assertEqual(primary["Power Status"], "異常")                  # PSU [2] LOST
        self.assertEqual(primary["Fan Status"], "異常")                    # sensor detail：FAN 2 Alarm : Yes
        self.assertEqual(primary["HA Status"], "Priority 128")
        self.assertEqual(peer["HA Status"], "Priority 64｜Hostname FortiGate-201F")
        # 對端的 CPU / 感測 / 運作時間在本機 Log 看不到
        self.assertEqual({peer[k] for k in ("CPU Usage", "Fan Status", "Power Status", "Uptime", "Last Reboot")},
                         {"N/A"})
        self.assertEqual(primary["Source File"], "FGT-DC_tac.log｜FGT-DC.conf")

    def test_conf_only_ha_mode_and_oob(self):
        r = analyze("FGT-DC.conf")[0][0]
        self.assertEqual((r["HA Role"], r["Model"], r["OOB IP"]), ("HA (a-p)", "FortiGate-201F", "192.0.2.11"))

    def test_conf_model_code(self):
        m = cla.FortigateParser.conf_model
        self.assertEqual(m("FG201F", ""), "FortiGate-201F")
        self.assertEqual(m("FGT60E", ""), "FortiGate-60E")
        self.assertEqual(m("FGVM64", "FortiGate-VM64"), "FortiGate-VM64")   # alias 與代碼對得上
        self.assertEqual(m("FG201F", "Edge-FW"), "FortiGate-201F")           # alias 被改過 → 不採用
        self.assertEqual(m("FGVMK6", ""), "FGVMK6")                          # 對不出型號就保留代碼
        self.assertEqual(m("FG3K2D", ""), "FG3K2D")

    def test_tac_index_skips_failed_commands(self):
        p = cla.FortigateParser(read_fixture("FGT-DC_tac.log"), "FGT-DC_tac.log")
        nics = dict(p.idx.find_all("get hardware nic"))
        self.assertNotIn(("npu0_vlink0",), nics)                           # Command fail. Return code -1
        self.assertIn(("mgmt",), nics)
        self.assertTrue(p.cmd("get system performance status").startswith("CPU states"))


class TestAruba(unittest.TestCase):
    def test_vsf_members_and_health(self):
        devices, _, _ = analyze("aruba_vsf_show_tech.txt")
        self.assertEqual([r["VSF Role"] for r in devices], ["Conductor", "Standby", "Not Present"])
        conductor, standby, _missing = devices
        self.assertEqual(conductor["Serial Number"], "SG00TEST01")
        self.assertEqual(standby["Serial Number"], "SG00TEST02")
        self.assertEqual(conductor["OOB IP"], "10.9.9.9")
        self.assertEqual(conductor["Fan Status"], "異常")
        self.assertEqual(conductor["Ports Up/Total"], "2 / 3")
        self.assertEqual(conductor["Core Dumps"], "1")
        self.assertEqual((conductor["Primary Image"], conductor["Secondary Image"]), ("FL.10.16.1020", "FL.10.13.1040"))
        self.assertIn("2/1-CPU", conductor["Max Temperature"])
        self.assertTrue(conductor["System Log"].startswith("2026-04-17T06:26:50"))   # 同訊息保留最後一次


class TestIOSStack(unittest.TestCase):
    """C9300 三台 Stack：show version 成員表格 + Switch 0N 分段（格式依 Cisco 官方 C9200/C9300 重開機排查文件）。"""

    def setUp(self):
        self.devices, _, self.results = analyze("192.0.2.10@CORE-STK.log")

    def test_detect_and_members(self):
        self.assertEqual(self.results[0].dev_type, "Switch")
        self.assertIn("Stack | 3", self.results[0].summary)
        self.assertEqual([r["Serial Number"] for r in self.devices], ["FOC0000TST1", "FOC0000TST2", "FOC0000TST3"])
        self.assertEqual([r["Model"] for r in self.devices], ["C9300-48P", "C9300-48P", "C9300-24P"])
        self.assertTrue(all(r["Firmware Version"] == "17.09.05" for r in self.devices))

    def test_member_mac_matched_by_serial(self):
        self.assertEqual([r["Ethernet MAC"] for r in self.devices],
                         ["aa:bb:cc:00:01:00", "aa:bb:cc:00:02:00", "aa:bb:cc:00:03:00"])

    def test_first_row_and_member_marks(self):
        first, second, _third = self.devices
        self.assertEqual(first["Hostname"], "CORE-STK")
        self.assertEqual(first["OOB IP"], "192.0.2.10")                    # Gi0/0 管理埠優先於 SVI
        self.assertEqual(first["CPU Usage"], "7%")                         # 無管線版本優先於「| i CPU」
        self.assertIn("(46.1%)", first["Memory Usage"])                    # platform sorted
        self.assertEqual((second["Hostname"], second["OOB IP"], second["CPU Usage"]), ("○ (Stack)", "○", "○"))
        self.assertEqual(second["System Log"], "")

    def test_environment(self):
        r = self.devices[0]
        self.assertEqual(r["Fan Status"], "正常")                          # NOT PRESENT 不算異常
        self.assertEqual(r["Power Status"], "異常")                        # 3B No Input Power / Bad

    def test_syslog_dedup_and_filter(self):
        log = self.devices[0]["System Log"].splitlines()
        self.assertEqual(len(log), 2)                                      # LINK-3-UPDOWN 排除、SYS-5 等級過濾
        self.assertTrue(log[0].startswith("000104: Oct 22 09:30:00.456"))  # 最新在最上面；重複訊息保留最後一次
        self.assertIn("PS_FAIL", log[1])


class TestNexus(unittest.TestCase):
    """N9K 單機：show environment 格式依官方 NX-API CLI Reference 與 PSU Shutdown 範例。"""

    def setUp(self):
        self.devices, _, self.results = analyze("198.51.100.20@N9K-LEAF.log")
        self.r = self.devices[0]

    def test_basic_fields(self):
        self.assertEqual(self.results[0].dev_type, "NX-OS")
        self.assertEqual((self.r["Hostname"], self.r["Model"], self.r["Serial Number"]),
                         ("N9K-LEAF", "N9K-C93180YC-FX", "FDO00000TST"))
        self.assertEqual(self.r["Firmware Version"], "10.3(6)")
        self.assertEqual(self.r["OOB IP"], "198.51.100.20")                # mgmt0
        self.assertEqual(self.r["Ethernet MAC"], "aa:bb:cc:00:20:01")      # vPC local system-mac
        self.assertEqual(self.r["CPU Usage"], "17.5%")                     # 無 five minutes → user + kernel
        self.assertIn("(63.5%)", self.r["Memory Usage"])

    def test_psu_shutdown(self):
        self.assertEqual(self.r["Power Status"], "異常")                   # V22：Shutdown 判為異常
        self.assertEqual(self.r["Fan Status"], "正常")                     # Fan_in_PS2 歸類為電源

    def test_fan_failure_or_missing(self):
        log = ("N3K# show environment\nFan:\n---------------------------------------------------\n"
               "Fan             Model                Hw         Status\n"
               "---------------------------------------------------\n"
               "Fan-1           NXA-FAN-30CFM-F      --         ok\n"
               "Fan-2           NXA-FAN-30CFM-F      --         failure or missing\n"
               "N3K# exit\n")
        p = cla.NexusParser(log, source="n3k.log").run_all()
        self.assertEqual((p.fan_status, p.pwr_status), ("異常", "正常"))   # V21 的 \bFAIL\b 抓不到 failure

    def test_syslog_strips_vdc_tag(self):
        log = self.r["System Log"]
        self.assertNotIn("VDC-1", log)
        self.assertNotIn("DAEMON-3-SYSTEM_MSG", log)                       # 雜訊排除
        self.assertTrue(log.startswith("2026 Oct 21 10:00:02 N9K-LEAF %PLATFORM-2-PS_RED_MODE_CHG"))
        self.assertTrue(log.splitlines()[-1].startswith("2026 Oct 21 10:00:01 N9K-LEAF %PLATFORM-2-PS_FAIL"))


class TestAireOS(unittest.TestCase):
    """5520：show sysinfo 欄位依 Cisco Wireless Controller Command Reference 8.10。"""

    def setUp(self):
        self.devices, self.aps, self.results = analyze("192.0.2.50@WLC5520.log")
        self.r = self.devices[0]

    def test_sysinfo_fields(self):
        self.assertEqual(self.results[0].dev_type, "AireOS")
        self.assertEqual((self.r["Hostname"], self.r["OOB IP"]), ("WLC5520", "192.0.2.50"))
        self.assertEqual((self.r["Model"], self.r["Serial Number"]), ("AIR-CT5520-K9", "FCH0000TST5"))
        self.assertEqual(self.r["Firmware Version"], "8.10.190.0")
        self.assertEqual(self.r["HA Role"], "Standalone")
        self.assertEqual(self.r["Ethernet MAC"], "AA:BB:CC:00:50:00")
        self.assertIn("(58.7%)", self.r["Memory Usage"])

    def test_cpu_falls_back_to_show_cpu(self):
        self.assertEqual(self.r["CPU Usage"], "3%")                        # sysinfo 無 CPU 欄 → show cpu

    def test_power_supply_lines(self):
        self.assertEqual(self.r["Fan Status"], "正常")
        self.assertEqual(self.r["Power Status"], "異常")                   # Power Supply 2: Present, Not OK

    def test_power_supply_absent_is_normal(self):
        text = read_fixture("192.0.2.50@WLC5520.log").replace("Present, Not OK", "Absent")
        p = cla.AireOSParser(text, source="x.log").run_all()
        self.assertEqual(p.pwr_status, "正常")

    def test_fan_rpm_2504(self):
        """2504 的 Fan Status 顯示轉速（例：3500 rpm），轉速 > 0 為正常、0 rpm 為異常（V23 修正）。"""
        base = read_fixture("192.0.2.50@WLC5520.log")
        line = "Fan Status....................................... OK"
        for value, expected in (("3500 rpm", "正常"), ("0 rpm", "異常"), ("Fail", "異常"), ("OK", "正常")):
            p = cla.AireOSParser(base.replace(line, line[:-2] + value), source="x.log").run_all()
            self.assertEqual(p.fan_status, expected, value)

    def test_joined_aps_only(self):
        self.assertEqual([a["ap_name"] for a in self.aps], ["AP-LOBBY-01", "AP-OFFICE-02"])   # Not joined 排除
        lobby = self.aps[0]
        self.assertEqual((lobby["ap_model"], lobby["serial"]), ("AIR-AP2802I-H-K9", "FGL0000AP01"))
        self.assertEqual(lobby["eth_mac"], "aa:bb:cc:00:a1:01")
        self.assertEqual(lobby["firmware"], "8.10.190")                    # AP 版本沿用 WLC 版本前三段

    def test_syslog_newest_first(self):
        log = self.r["System Log"].splitlines()
        self.assertEqual(len(log), 2)
        self.assertIn("Oct 22 10:15:01.100", log[0])                       # 重複訊息保留最後一次，最新在最上面
        self.assertIn("DISC_OTAP_ERR", log[1])


class TestC1300(unittest.TestCase):
    """C1300 兩台 Stack 的 show tech-support；show cpu utilization / show inventory 格式依官方 CLI Guide。"""

    def setUp(self):
        self.devices, _, self.results = analyze("C1300-ACCESS_show_tech.txt")

    def test_detect_and_stack(self):
        self.assertEqual(self.results[0].dev_type, "C1300")
        self.assertEqual([r["Serial Number"] for r in self.devices], ["PSZ0000TS01", "PSZ0000TS02"])
        self.assertEqual(self.devices[1]["Hostname"], "○ (Stack)")

    def test_fields(self):
        r = self.devices[0]
        self.assertEqual((r["Hostname"], r["OOB IP"], r["Firmware Version"]),
                         ("C1300-ACCESS", "192.0.2.30", "4.1.6.53"))            # Active-image，不是 Inactive
        self.assertEqual(r["Ethernet MAC"], "aa:bb:cc:00:13:00")
        self.assertEqual(r["CPU Usage"], "3%")
        self.assertEqual(r["Memory Usage"], "Total：1048576000 | Used：346030080 | Free：702545920 (33%)")
        self.assertEqual((r["Fan Status"], r["Power Status"]), ("異常", "正常"))    # Unit 2 風扇 Failure

    def test_syslog(self):
        log = self.devices[0]["System Log"].splitlines()
        self.assertEqual(len(log), 2)                                      # STP-W-PORTSTATUS 排除、I 等級不收
        self.assertTrue(log[0].startswith("22-Oct-2026 09:30:00 %AAA-W-REJECT"))
        self.assertIn("POE-E-OVERLOAD", log[1])


class TestSyslogOrder(unittest.TestCase):
    """System Log 欄位一律由新到舊（V32）。"""

    @staticmethod
    def nxos(*sections):
        """sections：(指令, [Log 行])，一份檔案收了好幾個 show logging。"""
        text = "".join(f"N9K-DEMO# {cmd}\n" + "\n".join(lines) + "\n" for cmd, lines in sections) + "N9K-DEMO# exit\n"
        return cla.NexusParser(text, source="n9k.log").run_all().syslog.splitlines()

    @staticmethod
    def ios(*sections, clock=""):
        text = "".join(f"SW-DEMO#{cmd}\n" + "\n".join(lines) + "\n" for cmd, lines in sections)
        text += (f"SW-DEMO#show clock\n{clock}\n" if clock else "") + "SW-DEMO#exit\n"
        return cla.BaseParser(text, source="sw.log").run_all().syslog.splitlines()

    def test_nxos_logging_plus_nvram(self):
        """show logging（2026）後面接 show logging nvram（2024 ~ 2025）：合併後由新到舊，同一時間後發生的在上面。"""
        log = self.nxos(
            ("show logging", ["2026 Jul  4 10:34:18 N9K-DEMO %LICMGR-3-LOG_SMART_LIC_COMM_FAILED: Communications failure",
                              "2026 Aug  5 18:49:14 N9K-DEMO %AUTHPRIV-3-SYSTEM_MSG: Authentication failed - dcos_sshd[1]"]),
            ("show logging nvram", ["2024 Mar 16 09:36:36 N9K-DEMO %$ VDC-1 %$ %PLATFORM-2-PS_OK: Power supply 1 ok",
                                    "2024 Mar 16 09:36:36 N9K-DEMO %$ VDC-1 %$ %PLATFORM-2-PS_FANOK: Fan in Power supply 1 ok",
                                    "2025 May 12 10:51:48 N9K-DEMO %$ VDC-1 %$ %DAEMON-2-SYSTEM_MSG: fatal: Broken pipe - dcos_sshd[2]",
                                    "2026 Jul 20 08:00:00 N9K-DEMO %$ VDC-1 %$ %PLATFORM-2-PS_FAIL: Power supply 2 failed"]))
        self.assertEqual([x[:20] for x in log], ["2026 Aug  5 18:49:14", "2026 Jul 20 08:00:00", "2026 Jul  4 10:34:18",
                                                 "2025 May 12 10:51:48", "2024 Mar 16 09:36:36", "2024 Mar 16 09:36:36"])
        self.assertIn("PS_FANOK", log[4])
        self.assertIn("PS_OK", log[5])

    def test_limit_keeps_the_newest(self):
        """超過 200 筆時丟掉的是時間最舊的（nvram），不是檔案裡排在前面的。"""
        new = [f"2026 Aug  5 18:{i // 60:02d}:{i % 60:02d} N9K-DEMO %PLATFORM-2-NEW: event {i}" for i in range(150)]
        old = [f"2024 Mar 16 09:{i // 60:02d}:{i % 60:02d} N9K-DEMO %PLATFORM-2-OLD: event {i}" for i in range(150)]
        log = self.nxos(("show logging", new), ("show logging nvram", old))
        self.assertEqual((len(log), sum("NEW" in x for x in log), sum("OLD" in x for x in log)), (200, 150, 50))
        self.assertTrue(log[0].endswith("event 149") and "NEW" in log[0])

    def test_duplicate_across_sections(self):
        """同一筆在兩個指令都出現只留一筆；同訊息不同時間留最後一次。"""
        a = "2026 Aug  5 18:49:14 N9K-DEMO %PLATFORM-2-PS_FAIL: Power supply 2 failed"
        log = self.nxos(("show logging", [a]), ("show logging nvram", [a.replace("2026", "2025"), a]))
        self.assertEqual(log, [a])

    def test_ios_without_year(self):
        """IOS 沒有年份：跨年（12 月 → 1 月）與隔了 10 個月（去年 10 月 → 今年 8 月）都判斷得出來。"""
        lines = ["*Oct 10 08:00:00.000: %SYS-3-A: a", "*Dec 30 08:00:00.000: %SYS-3-B: b", "*Jan  2 08:00:00.000: %SYS-3-C: c",
                 "*Mar  5 08:00:00.000: %SYS-3-D: d"]
        self.assertEqual([x[-1] for x in self.ios(("show logging", lines), clock="09:00:00.000 TW Fri Mar 6 2026")], list("dcba"))
        lines = ["Oct 10 08:00:00.000: %SYS-3-A: a", "Aug  5 08:00:00.000: %SYS-3-B: b"]
        self.assertEqual([x[-1] for x in self.ios(("show logging", lines))], list("ba"))

    def test_ios_two_sections(self):
        """同一份檔案收了兩次 show logging：兩段各自推年份再合併，不會把其中一段當成去年。"""
        log = self.ios(("show logging", ["Dec  1 08:00:00: %SYS-3-A: a", "Dec 20 08:00:00: %SYS-3-B: b"]),
                       ("show logging", ["Dec 10 08:00:00: %SYS-3-C: c", "Dec 21 08:00:00: %SYS-3-D: d"]))
        self.assertEqual([x[-1] for x in log], list("dbca"))

    def test_lines_without_date(self):
        """沒有日期的行跟著前一筆；整段都沒有日期（uptime 時間戳記）就照原本順序反過來。"""
        log = self.ios(("show logging", ["Dec  1 08:00:00: %SYS-3-A: a", "%SYS-3-B: b", "Dec 20 08:00:00: %SYS-3-C: c"]))
        self.assertEqual([x[-1] for x in log], list("cba"))
        log = self.ios(("show logging", ["1w2d: %SYS-3-A: a", "1w3d: %SYS-3-B: b", "2w0d: %SYS-3-C: c"]))
        self.assertEqual([x[-1] for x in log], list("cba"))

    def test_time_formats(self):
        for text, want in (("2026 Jul  4 10:34:18 SW ", (2026, (7, 4, 10, 34, 18, 0))),
                           ("012025: Dec 20 10:36:00.054 GMT: ", (None, (12, 20, 10, 36, 0, 54000))),
                           ("*Dec 20 2026 10:36:00: ", (2026, (12, 20, 10, 36, 0, 0))),
                           ("*Dot1x_NW_MsgTask_6: Nov 26 11:23:22.118: ", (None, (11, 26, 11, 23, 22, 118000))),
                           ("22-Oct-2026 09:30:00", (2026, (10, 22, 9, 30, 0, 0))),
                           ("2024-05-01 10:00:00", (2024, (5, 1, 10, 0, 0, 0))),
                           ("1w2d: ", (None, ()))):
            self.assertEqual(cla.syslog_time(text)[:2], want, text)
        # AOS-CX 帶時區：日光節約時間切換時以實際時間比較
        order = cla.order_syslog([[("2026-10-25T01:30:00.000000+01:00", "later"), ("2026-10-25T01:45:00.000000+02:00", "earlier")]])
        self.assertEqual([m for _t, m in order], ["earlier", "later"])
        # 2 月 29 日沒有年份：推到最近的閏年，不會出錯
        order = cla.order_syslog([[("Feb 29 08:00:00", "a"), ("Mar  1 08:00:00", "b")]], cla.datetime(2026, 3, 2))
        self.assertEqual([m for _t, m in order], ["a", "b"])


class TestArubaEnvironment(unittest.TestCase):
    """AOS-CX 電源 / 風扇狀態值依官方 show environment power-supply / fan 說明。"""

    def _parse(self, text):
        return cla.ArubaParser(text, source="aruba.txt").run_all()

    def test_psu_absent_slot_is_normal(self):
        text = read_fixture("aruba_vsf_show_tech.txt").replace(
            "1/1      N/A      N/A               OK                 AC     100V-240V  200",
            "1/1      N/A      N/A               OK                 AC     100V-240V  200\n"
            "1/2      N/A      N/A               Absent             --     --         0")
        self.assertEqual(self._parse(text).pwr_status, "正常")

    def test_psu_warning_and_fault(self):
        base = read_fixture("aruba_vsf_show_tech.txt")
        for state in ("Warning", "Input Fault", "Output Fault"):
            text = base.replace("N/A               OK      ", f"N/A               {state:<8}")
            self.assertEqual(self._parse(text).pwr_status, "異常", state)

    def test_fan_tray_fault(self):
        base = read_fixture("aruba_vsf_show_tech.txt").replace("left-to-back   fault   0", "left-to-back   ok      4000")
        self.assertEqual(self._parse(base).fan_status, "正常")
        tray = base.replace("show environment fan\n",
                            "show environment fan\n\nFan tray information\n"
                            "---------------------------------------------------------\n"
                            "Mbr/Tray  Description            Status  Serial Number  Fans\n"
                            "---------------------------------------------------------\n"
                            "1/1       JL000A Fan tray        fault   SG0000FT01     4\n")
        self.assertEqual(self._parse(tray).fan_status, "異常")


class TestExcel(unittest.TestCase):
    def _sheets(self, *names):
        devices, aps, _ = analyze(*names)
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "out.xlsx")
            cla.write_excel(path, devices, aps)
            wb = load_workbook(path)
            return {ws.title: [c.value for c in ws[1]] for ws in wb.worksheets}

    def test_vendor_sheets_created_only_when_detected(self):
        sheets = self._sheets("10.0.0.10@WLC-HA.log")
        self.assertEqual(list(sheets), ["Report", "AP Info", "WLC Info", "Switch Info"])
        sheets = self._sheets("aruba_vsf_show_tech.txt", "FGT-BRANCH.conf")
        self.assertIn("Aruba Info", sheets)
        self.assertIn("Fortigate Info", sheets)
        for name in ("AP Info", "WLC Info", "Switch Info", "Aruba Info", "Fortigate Info"):
            self.assertEqual(sheets[name][-1], "Source File")

    def test_all_fixtures_rows_by_sheet(self):
        names = sorted(n for n in os.listdir(FIXTURES) if n.lower().endswith(cla.LOG_EXTS))
        devices, aps, results = analyze(*names)
        self.assertFalse([r.source for r in results if r.error or r.dev_type == "Unknown"])
        sheets = cla.build_sheets(devices, aps)
        self.assertEqual(list(sheets), ["Report", "AP Info", "WLC Info", "Switch Info", "Aruba Info", "Fortigate Info"])
        count = lambda name: len(sheets[name][1])
        self.assertEqual(count("WLC Info"), 3)                             # C9800 HA ×2 + AireOS
        self.assertEqual(count("Switch Info"), 3 + 1 + 2 + 3)              # IOS Stack、NX-OS、C1300 Stack、Aruba VSF
        self.assertEqual(count("AP Info"), 3)
        self.assertEqual(count("Report"), len(devices) + len(aps))
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "all.xlsx")
            cla.write_excel(path, devices, aps)
            wb = load_workbook(path)
            longest = max(len(str(c.value)) for ws in wb.worksheets for row in ws.iter_rows() for c in row
                          if c.value is not None)
            self.assertLess(longest, 32767)


if __name__ == "__main__":
    unittest.main()
