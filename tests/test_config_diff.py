"""
設定比對：取出設定 → 配對設備 → 遮掉密碼 → 比對 → HTML。Log 都是假資料（tests/fixtures/config_diff/）。
密碼用程式組出來，不直接寫成「指令 + 密碼」的樣子，推送前的隱私檢查才不會誤判。
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import Cisco_Log_Analysis as cla  # noqa: E402

OLD, NEW = (os.path.join(HERE, "fixtures", "config_diff", d) for d in ("old", "new"))


def both(old, new, fortigate=False):
    """兩段設定文字 → (有改的區塊, 完整設定)。"""
    red = cla.Redactor()
    return cla.diff_config(*(cla.redact_config(t.strip("\n").split("\n"), red, fortigate) for t in (old, new)), fortigate)


def diff(old, new, fortigate=False):
    return both(old, new, fortigate)[0]


def changes(sections):
    """只留有改的行：[(區塊, 符號, 改前, 改後, 說明)]"""
    return [(s["title"], r[0], r[1].strip(), r[2].strip(), r[3]) for s in sections for r in s["rows"] if r[0] not in "=…"]


class ScenarioTest(unittest.TestCase):
    """兩個資料夾完整跑一次。"""

    @classmethod
    def setUpClass(cls):
        cls.lines = []
        cls.diff = cla.analyze_config_diff(OLD, NEW, log=cls.lines.append)
        cls.dev = {d["host"]: d for d in cls.diff["devices"]}

    def test_stats_and_order(self):
        self.assertEqual(self.diff["stats"], {"有改": 4, "無法比對": 1, "沒有改": 1})
        states = [d["state"] for d in self.diff["devices"]]
        self.assertEqual(states, ["有改"] * 4 + ["無法比對", "沒有改"])

    def test_same_config_has_no_change(self):
        self.assertEqual(self.dev["CFG-SAME"]["state"], "沒有改")          # 只有產生時間不同

    def test_missing_side(self):
        self.assertIn("「改後」資料夾沒有這台的 Log", self.dev["CFG-ONLY-OLD"]["reason"])

    def test_renamed_stack_with_replaced_member_is_paired_by_serial(self):
        d = self.dev["CFG-ACC-1A"]
        self.assertTrue(any("Hostname 不同（改前 CFG-ACC-1）" in n for n in d["notes"]), d["notes"])
        self.assertTrue(any("成員序號有變" in n for n in d["notes"]), d["notes"])
        got = changes(d["sections"])
        for want in (("interface GigabitEthernet1/0/1", "~", "description PC", "description PRINTER", ""),
                     ("interface GigabitEthernet1/0/2", "+", "", "shutdown", ""),
                     ("interface GigabitEthernet1/0/48", "~", "switchport trunk allowed vlan 10,20",
                      "switchport trunk allowed vlan 10,20,30", "新增 VLAN 30"),
                     ("vlan 30", "+", "", "name GUEST", ""),
                     ("全域設定", "~", "ip route 0.0.0.0 0.0.0.0 192.0.2.254", "ip route 0.0.0.0 0.0.0.0 192.0.2.253", "")):
            self.assertIn(want, got)
        self.assertEqual([c for c in got if c[0].startswith("ip access-list")][0][1:2], (">",))      # ACL 順序改變
        self.assertEqual(len(got), 8, got)

    def test_nxos_wrapped_vlan_list_reports_only_the_new_vlan(self):
        d = self.dev["CFG-LEAF"]
        self.assertEqual([(s["title"], s["state"]) for s in d["sections"]], [("vlan 167", "+")])
        self.assertEqual(d["counts"], {"新增": 3, "移除": 0, "修改": 0})

    def test_aoscx_terminal_log(self):
        d = self.dev["CFG-CX"]
        self.assertEqual((d["type"], d["serial"]), ("Aruba", "SN000000501"))
        self.assertIn(("interface 1/1/2", "~", "vlan trunk allowed 10", "vlan trunk allowed 10,20", "新增 VLAN 20"),
                      changes(d["sections"]))
        self.assertTrue(any(n.startswith("改後") and "沒收完整" in n for n in d["notes"]))
        self.assertTrue(any("CFG-CX" in x and "沒收完整" in x for x in self.lines))

    def test_fortigate_policy_order(self):
        got = changes(self.dev["CFG-FGT"]["sections"])
        self.assertEqual([(c[0], c[1]) for c in got], [("config system interface", "~"), ("config firewall policy", ">")])

    def test_html_is_self_contained(self):
        html = cla.config_diff_html(self.diff)
        self.assertNotRegex(html, r"""(?:src|href)\s*=\s*["']?(?:https?:)?//""")
        data = json.loads(re.search(r'id="data">(.*?)</script>', html, re.S)[1])
        self.assertEqual(data["stats"], self.diff["stats"])

    def test_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "結果.html")
            r = subprocess.run([sys.executable, os.path.join(ROOT, "Cisco_Log_Analysis.py"), "--config-diff", OLD, NEW, "-o", out],
                               capture_output=True, env=dict(os.environ, PYTHONIOENCODING="utf-8"))
            text = r.stdout.decode("utf-8")
            self.assertEqual(r.returncode, 0, r.stderr.decode("utf-8", "replace"))
            self.assertIn("4 台有改、1 台沒有改、1 台無法比對", text)
            self.assertTrue(os.path.getsize(out) > 5000)
            bad = subprocess.run([sys.executable, os.path.join(ROOT, "Cisco_Log_Analysis.py"), "--config-diff", OLD,
                                  os.path.join(tmp, "nope")], capture_output=True)
            self.assertNotEqual(bad.returncode, 0)


class DiffRuleTest(unittest.TestCase):
    def test_moved_block_is_not_a_change(self):
        a = "interface Gi1\n description A\ninterface Gi2\n description B"
        b = "interface Gi2\n description B\ninterface Gi1\n description A"
        self.assertEqual(diff(a, b), [])

    def test_value_change_is_one_modified_line(self):
        for a, b, note in (("no spanning-tree vlan 1-10", "no spanning-tree vlan 1-10,12", "新增 VLAN 12"),
                           ("line vty 0 4\n transport input ssh", "line vty 0 4\n transport input telnet ssh", ""),
                           ("interface Gi1\n shutdown", "interface Gi1\n no shutdown", ""),
                           ("interface Gi1\n channel-group 1 mode active", "interface Gi1\n channel-group 2 mode active", ""),
                           ("vlan 7-8,10", "vlan 7-8,10-11", "新增 VLAN 11")):
            got = changes(diff(a, b))
            self.assertEqual([(c[1], c[4]) for c in got], [("~", note)], got)

    def test_unrelated_lines_stay_separate(self):
        got = changes(diff("ntp server 192.0.2.1\nfeature lacp", "ntp server 192.0.2.2\nfeature telnet"))
        self.assertEqual(sorted(c[1] for c in got), ["+", "+", "-", "-"])

    def test_split_trunk_list_is_merged(self):
        a = "interface Gi1\n switchport trunk allowed vlan 1-5\n switchport trunk allowed vlan add 9"
        self.assertEqual(diff(a, "interface Gi1\n switchport trunk allowed vlan 1-5,9"), [])

    def test_attention(self):
        for old, new, label in (("no spanning-tree vlan 5", "no spanning-tree vlan 6", "STP"),
                                ("interface Gi1\n switchport voice vlan 5", "interface Gi1\n switchport voice vlan 6", "埠的 VLAN 成員"),
                                ("interface Gi1\n switchport private-vlan mapping 10 20", "interface Gi1\n switchport private-vlan mapping 10 21",
                                 "埠的 VLAN 成員"),
                                ("x", "x\nusername bob privilege 15", "帳號 / 認證"),
                                ("router bgp 65001\n neighbor 192.0.2.1 remote-as 1", "router bgp 65001", "路由")):
            self.assertIn(label, [a for s in diff(old, new) for a in s["attention"]], new)
        self.assertEqual(diff("interface Gi1\n description A", "interface Gi1\n description B")[0]["attention"], [])

    def test_certificate_is_one_line(self):
        cert = lambda x: f"crypto pki certificate chain TP\n certificate self-signed 01\n  {x} 30820212\n  2A864886 F70D\n  \tquit"
        got = changes(diff(cert("3082032A"), cert("3082032B")))
        self.assertEqual([(c[1], c[4]) for c in got], [("~", "憑證內容不同")])

    def test_huge_numbers_and_long_lines(self):
        for text in ("vlan " + "9" * 6000, "vlan 1-" + "9" * 6000, "vlan " + ",".join(["1-4094"] * 3000),
                     "key " + "7 " * 20000, "snmp-server host " + "x " * 20000, "standby 1 " + "authentication " * 3000, " " * 50000 + "x"):
            start = time.monotonic()
            diff("hostname A", "hostname A\n" + text)
            self.assertLess(time.monotonic() - start, 5, text[:30])

    def test_banner_text_is_not_parsed_as_config(self):
        a = "banner motd ^C\ninterface X\nhello\n^C\nhostname A"
        self.assertEqual([s["title"] for s in diff(a, a.replace("hello", "hi"))], ["banner motd ^C"])


class FullConfigTest(unittest.TestCase):
    """完整設定：兩邊的每一行都在、順序不變，而且和「只看改變」的結論一致。"""

    @staticmethod
    def side(rows, i):
        return [t for t in (r if isinstance(r, str) else r[i] for r in rows) if t]

    def test_every_line_is_kept_in_order(self):
        for d in cla.analyze_config_diff(OLD, NEW, log=lambda x: None)["devices"]:
            changed = any(not isinstance(r, str) for r in d["full"])
            self.assertEqual(changed, d["state"] == "有改", d["host"])
        a = "hostname A\nvlan 10\ninterface Gi1\n description X\n shutdown\ninterface Gi2\n mtu 1500"
        b = "hostname B\nvlan 10\nvlan 20\n name N\ninterface Gi1\n description Y\ninterface Gi2\n mtu 1500"
        rows = both(a, b)[1]
        self.assertEqual([t.strip() for t in self.side(rows, 1)], [t.strip() for t in a.split("\n")])
        self.assertEqual([t.strip() for t in self.side(rows, 2)], [t.strip() for t in b.split("\n")])
        self.assertEqual([r[0] for r in rows if not isinstance(r, str)], ["~", "+", "+", "~", "-"])

    def test_fortigate_keeps_next_and_end(self):
        text = "config system interface\n    edit \"port1\"\n        set mtu 1500\n    next\nend"
        self.assertEqual([r.strip() for r in both(text, text, True)[1]], [t.strip() for t in text.split("\n")])

    def test_wrapped_vlan_list_is_one_row(self):
        rows = both("vlan 1,10-20,\nvlan 30,40", "vlan 1,10-20,25,\nvlan 30,40")[1]
        self.assertEqual(rows, [["~", "vlan 1,10-20,30,40", "vlan 1,10-20,25,30,40", "新增 VLAN 25"]])

    def test_one_line_acl_order(self):
        a, b = "access-list 10 permit 192.0.2.1", "access-list 10 deny any"
        sections, rows = both(f"{a}\n{b}\nhostname A", f"{b}\n{a}\nhostname A")
        self.assertEqual(len(sections), 1)
        self.assertEqual([r[0] for r in rows if not isinstance(r, str)], [">"])


class CollectTest(unittest.TestCase):
    def collect(self, text):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "a.log")
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            return cla.analyze_file(path).config

    def setUp(self):
        with open(os.path.join(OLD, "192.0.2.20@CFG-SAME.log"), encoding="utf-8") as f:
            self.log = f.read()

    def test_filtered_output_is_not_a_config(self):
        self.assertIsNone(self.collect(self.log.replace("#show running-config", "#show running-config | include vlan")))
        self.assertIsNone(self.collect(self.log.replace("#show running-config", "#show running-config interface vlan 10")))

    def test_last_config_is_used(self):
        run = self.log[self.log.index("CFG-SAME#show running-config"):]
        cfg = self.collect(self.log + run.replace("description PC", "description LAST"))
        self.assertIn(" description LAST", cfg.lines)
        self.assertNotIn(" description PC", cfg.lines)
        self.assertIn("有 2 次", cfg.notes[0])

    def test_truncated_config(self):
        self.assertEqual(self.collect(self.log).notes, [])
        cut = self.collect(self.log[:self.log.index("interface Vlan10")])
        self.assertIn("沒收完整", cut.notes[0])

    def test_duplicate_logs_and_changed_serial(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = os.path.join(tmp, "a"), os.path.join(tmp, "b")
            os.mkdir(a)
            os.mkdir(b)
            for name in ("1.log", "2.log"):
                shutil.copy(os.path.join(OLD, "192.0.2.20@CFG-SAME.log"), os.path.join(a, name))
            with open(os.path.join(b, "1.log"), "w", encoding="utf-8") as f:
                f.write(self.log.replace("FOC0000CF21", "FOC0000CF99"))
            devices = cla.analyze_config_diff(a, b, log=lambda x: None)["devices"]
        self.assertEqual(len(devices), 1)
        self.assertTrue(any("2 份 Log，採用 2.log" in n for n in devices[0]["notes"]), devices[0]["notes"])
        self.assertTrue(any("可能已換機" in n for n in devices[0]["notes"]), devices[0]["notes"])


class SecretTest(unittest.TestCase):
    """密碼不可以出現在結果裡。每一種寫法都要遮掉，而且看得出有沒有改。"""
    X = "Zq7Secret"
    LINES = ["enable secret 9 {x}", "enable password level 15 7 {x}", "username bob privilege 15 secret 9 {x}", "username bob password 0 {x}",
             "username bob password 5 {x}  role network-admin", "snmp-server community {x} RO 10", "snmp-server community {x} group network-operator",
             "snmp-server host 192.0.2.1 version 2c {x}", "snmp-server host 192.0.2.1 traps version 2c {x}  udp-port 162", "snmp-server host 192.0.2.1 {x}",
             "snmp-server host 192.0.2.1 trap version v2c community {x}", "snmp-server user bob network-admin auth md5 {x} priv aes-128 {x} localizedkey",
             "snmp-server user bob grp v3 auth sha {x} priv aes 128 {x}", "snmpv3 user bob auth sha auth-pass ciphertext {x} priv aes priv-pass ciphertext {x}",
             "radius-server host 192.0.2.1 key 7 {x}", 'radius-server host 192.0.2.1 key 7 "{x}" authentication accounting', "tacacs-server key {x}",
             "aaa server radius dynamic-author\n client 192.0.2.1 server-key 7 {x}", "tacacs server T\n key 7 {x}", "key chain K\n key 1\n  key-string 7 {x}",
             "crypto isakmp key {x} address 192.0.2.1", "crypto ikev2 keyring K\n peer P\n  pre-shared-key local {x}", "neighbor 192.0.2.1 password 7 {x}",  # privacy-check: ignore
             "ip ospf message-digest-key 1 md5 7 {x}", "ip ospf authentication-key {x}", "standby 1 authentication {x}",
             "standby 1 authentication md5 key-string 7 {x}", "vrrp 1 authentication text {x}", "ntp authentication-key 1 md5 {x} 7",
             "security wpa psk set-key ascii 0 {x}", "wpa-psk ascii 0 {x}", "user admin group administrators password ciphertext {x}",
             "username cisco password encrypted {x} privilege 15", "copy ftp://bob:{x}@192.0.2.1/a flash:", "description old password is\ndescription {x}",
             "config mgmtuser add bob {x} read-write", "config snmp community create {x}", "config radius auth add 1 192.0.2.1 1812 ascii {x}"]
    FGT = ["set password ENC {x}", "set passwd {x}", "set psksecret {x}", 'set secret "{x} abc"', "set auth-pwd {x}", "set key {x}", 'set seed "{x}"', 'set reg-id "{x}"',
           'set private-key "-----BEGIN ENCRYPTED PRIVATE KEY-----\n{x}\nabc=\n-----END ENCRYPTED PRIVATE KEY-----"',  # privacy-check: ignore
           'set private-key "-----BEGIN ENCRYPTED PRIVATE KEY-----\n{x}\nabc=']      # 最後一種：Log 在私鑰中間斷掉；privacy-check: ignore

    def test_no_secret_in_result(self):
        known = "username known secret 0 {x}\n"                       # 讓最後一次掃描也知道這個密碼（description 那一種用得到）
        for line in self.LINES:
            for a, b in ((line, "hostname A"), ("hostname A", line)):
                first = known if "description" in line else ""
                text = json.dumps(self.result(*((first + t).replace("{x}", self.X) for t in (a, b)), "Switch"), ensure_ascii=False)
                self.assertNotIn(self.X, text, line)
                self.assertIn("<密碼1>", text, line)
        for line in self.FGT:
            text = json.dumps(self.result(f"config vpn x\n edit 1\n  {line}\n next\nend".replace("{x}", self.X), "config a\nend", "FortiGate"), ensure_ascii=False)
            self.assertNotIn(self.X, text, line)

    def result(self, old, new, dev_type):
        res = [cla.FileResult("a.log", dev_type=dev_type, rows=[{"Hostname": "A", "Serial Number": "SN000000001", "Model": "M"}],
                              config=cla.DeviceConfig(t.split("\n"), "x")) for t in (old, new)]
        d = cla.build_config_diff(res[:1], res[1:])
        self.assertEqual(d["devices"][0]["state"], "有改", (old, new))
        return d

    def test_changed_password_is_visible(self):
        a = "enable secret 9 {x}"
        got = changes(diff(a.replace("{x}", self.X), a.replace("{x}", self.X + "2")))
        self.assertEqual([(c[1], c[4]) for c in got], [("~", "密碼有改")])

    def test_fortigate_enc_is_not_compared(self):
        a = "config system admin\n    edit \"bob\"\n        set password ENC {x}\n    next\nend"
        self.assertEqual(diff(a.replace("{x}", "AAAA1111"), a.replace("{x}", "BBBB2222"), True), [])

    def test_not_a_secret(self):
        red = cla.Redactor()
        for line in ("service password-encryption", "no password strength-check", "username bob passphrase  lifetime 99999", "key chain EIGRP",
                     "send-community extended", "private-vlan community", "ip authentication key-chain eigrp 1 K", "aaa authentication login default local"):
            self.assertEqual(red.line(line), line)

    def test_removed_password_is_not_reported_as_changed(self):
        a = "hostname A\nenable secret 9 {x}\nusername bob password 7 {x}".replace("{x}", self.X)  # privacy-check: ignore
        b = "hostname A\nenable secret 9 <removed>\nusername bob password 7 <removed>"  # privacy-check: ignore
        rows = [{"Hostname": "A", "Serial Number": "SN000000001", "Model": "M"}]
        res = [cla.FileResult("a.log", dev_type="Switch", rows=rows, config=cla.DeviceConfig(t.split("\n"), "x")) for t in (a, b)]
        d = cla.build_config_diff(res[:1], res[1:])["devices"][0]
        self.assertEqual(d["state"], "沒有改", d["sections"])
        self.assertTrue(any("密碼移除" in n for n in d["notes"]))


if __name__ == "__main__":
    unittest.main()
