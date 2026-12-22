"""
拓樸解析測試（V27）：CDP / LLDP 鄰居欄位、對端類型判斷、節點合併（主機名稱 / 序號 / 只在名稱像 ID 時才用 IP）、
連線去重與 Native VLAN 不一致、AP / 電話收合、拓樸圖 HTML 輸出。合成 Log 由 tests/make_topology_fixtures.py 產生。
"""
import json
import os
import re
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import Cisco_Log_Analysis as cla  # noqa: E402

TOPO = os.path.join(HERE, "fixtures", "topology")

CDP_SAMPLE = """\
-------------------------
Device ID: DIST-SW.example.local
Entry address(es):
  IP address: 192.0.2.10
Platform: cisco C9300-48P,  Capabilities: Router Switch IGMP
Interface: TenGigabitEthernet1/1/1,  Port ID (outgoing port): TenGigabitEthernet1/0/48
Holdtime : 150 sec

Version :
Cisco IOS Software [Cupertino], Catalyst L3 Switch Software (CAT9K_IOSXE), Version 17.9.4

advertisement version: 2
Native VLAN: 10
Duplex: full
-------------------------
Device ID: SEP00AABBCC0001
Entry address(es):
  IP address: 192.0.2.50
Platform: Cisco IP Phone 8845,  Capabilities: Host Phone Two-port Mac Relay
Interface: GigabitEthernet1/0/5,  Port ID (outgoing port): Port 1
"""

LLDP_SAMPLE = """\
------------------------------------------------
Local Intf: Gi1/0/24
Chassis id: aabb.cc00.0101
Port id: 24
Port Description: 24
System Name: HP-EDGE

System Description:
HP J9775A 2530-48G Switch, revision YA.16.11.0002

Time remaining: 100 seconds
System Capabilities: B
Enabled Capabilities: B
Management Addresses:
    IP: 192.0.2.140
------------------------------------------------
Local Intf: Gi1/0/48
Chassis id: aabb.cc00.0202
Port id: port1
System Name: FW-01

System Description:
FortiGate-100F v7.2.8

Enabled Capabilities: R
Management Addresses:
    IP: 192.0.2.254
"""


class TestNeighborParsing(unittest.TestCase):
    def test_cdp_fields(self):
        dist, phone = cla.parse_cdp_neighbors(CDP_SAMPLE)
        self.assertEqual((dist.local, dist.name, dist.port, dist.proto),
                         ("TenGigabitEthernet1/1/1", "DIST-SW.example.local", "TenGigabitEthernet1/0/48", "CDP"))
        self.assertEqual((dist.ip, dist.platform, dist.caps), ("192.0.2.10", "cisco C9300-48P", "Router Switch IGMP"))
        self.assertTrue(dist.desc.startswith("Cisco IOS Software"))
        self.assertEqual((dist.native_vlan, dist.duplex), ("10", "full"))
        self.assertEqual((phone.port, phone.ip, phone.native_vlan), ("Port 1", "192.0.2.50", ""))

    def test_lldp_description_on_next_line_and_ip(self):
        hp, fw = cla.parse_lldp_neighbors(LLDP_SAMPLE)
        self.assertEqual((hp.local, hp.name, hp.port, hp.ip), ("Gi1/0/24", "HP-EDGE", "24", "192.0.2.140"))
        self.assertTrue(hp.desc.startswith("HP J9775A"))
        self.assertEqual(hp.chassis, "aabb.cc00.0101")
        self.assertEqual((fw.name, fw.port, fw.caps, fw.ip), ("FW-01", "port1", "R", "192.0.2.254"))

    def test_roles(self):
        dist, phone = cla.parse_cdp_neighbors(CDP_SAMPLE)
        hp, fw = cla.parse_lldp_neighbors(LLDP_SAMPLE)
        self.assertEqual([cla.neighbor_role(n) for n in (dist, phone, hp, fw)], ["switch", "phone", "switch", "firewall"])
        mk = lambda **kw: cla.Neighbor("Gi1/0/1", "X", "Gi0", "CDP", **kw)
        self.assertEqual(cla.neighbor_role(mk(platform="cisco AIR-AP2802I-E-K9", caps="Router Trans-Bridge")), "ap")
        self.assertEqual(cla.neighbor_role(mk(platform="cisco C9800-40-K9", caps="Router Switch IGMP")), "wlc")
        self.assertEqual(cla.neighbor_role(mk(caps="W")), "ap")
        self.assertEqual(cla.neighbor_role(mk(caps="Router")), "router")
        self.assertEqual(cla.neighbor_role(mk(caps="")), "other")

    def test_port_labels(self):
        self.assertEqual(cla._port_label("TenGigabitEthernet1/1/1"), "Te1/1/1")
        self.assertEqual(cla._port_label("port1"), "port1")          # FortiGate 不可縮成 Po1（Port-channel）
        self.assertEqual(cla._port_label("Port 1"), "Port 1")        # IP 電話
        self.assertEqual(cla._port_key("Te1/1/1"), cla._port_key("TenGigabitEthernet1/1/1"))
        self.assertNotEqual(cla._port_key("port1"), cla._port_key("Po1"))

    def test_looks_like_id(self):
        self.assertTrue(cla._looks_like_id("aabb.cc00.0101"))
        self.assertTrue(cla._looks_like_id("FOC0000TA11"))
        self.assertFalse(cla._looks_like_id("WLC-C9800"))


class TestBuildTopology(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.logs = []
        cls.topo = cla.analyze_topology(TOPO, log=cls.logs.append)
        cls.by_label = {n["label"]: n for n in cls.topo["nodes"]}
        cls.by_id = {n["id"]: n for n in cls.topo["nodes"]}

    def link(self, a, b):
        ia, ib = self.by_label[a]["id"], self.by_label[b]["id"]
        for l in self.topo["links"]:
            if {l["a"], l["b"]} == {ia, ib}:
                return l
        self.fail(f"找不到 {a} — {b} 的連線")

    def test_stats(self):
        st = self.topo["stats"]
        self.assertEqual((st["managed"], st["external"], st["links"], st["warn"]), (7, 2, 16, 1))
        self.assertIn("TOPO-FW", self.topo["no_neighbor"])
        self.assertTrue(any(line.startswith("拓樸解析完成：7 台有 Log 的設備") for line in self.logs))

    def test_managed_node_popup_info(self):
        info = dict(self.by_label["TOPO-CORE"]["info"])
        self.assertEqual(info["型號"], "C9300-48P、C9300-24P")
        self.assertEqual(info["序號"], "FOC0000TC11、FOC0000TC12、FOC0000TC13")
        self.assertEqual((info["版本"], info["管理 IP"]), ("17.09.05", "192.0.2.1"))
        self.assertIn("Stack ×3", info["類型"])
        self.assertEqual(self.by_label["TOPO-FW"]["role"], "firewall")
        self.assertIn("HA ×2", dict(self.by_label["TOPO-FW"]["info"])["類型"])

    def test_both_ends_deduplicated_and_aggregated(self):
        """CORE 與 DIST-A 兩端都回報同一條線 → 只算一次；兩條實體線合在同一組連線裡。"""
        ports = self.link("TOPO-CORE", "TOPO-DIST-A")["ports"]
        self.assertEqual(sorted((p["a"], p["b"]) for p in ports), [("Te1/1/1", "Te1/1/1"), ("Te2/1/1", "Te1/1/2")])
        self.assertTrue(all(p["both"] for p in ports))

    def test_native_vlan_mismatch_note(self):
        (port,) = self.link("TOPO-CORE", "TOPO-DIST-B")["ports"]
        self.assertEqual(port["notes"], ["Native VLAN 不一致：TOPO-CORE Te1/1/2 端 1、TOPO-DIST-B Te1/1/1 端 10"])

    def test_one_sided_link_is_info_not_warning(self):
        (port,) = self.link("TOPO-CORE", "TOPO-FW")["ports"]
        self.assertEqual((port["a"], port["b"], port["both"], port["notes"]), ("Gi1/0/47", "port1", False, []))
        self.assertTrue(port["info"])

    def test_cross_vendor_lldp(self):
        (port,) = self.link("TOPO-DIST-A", "TOPO-CX")["ports"]
        self.assertEqual((port["a"], port["b"], port["proto"]), ("Gi1/0/2", "1/1/49", "LLDP"))

    def test_ip_fallback_only_for_id_like_names(self):
        """WLC-C9800 的 IP 與 TOPO-C1300 管理 IP 相同（假資料撞號），名稱不像 ID → 不能被併到 C1300。"""
        wlc = self.by_label["WLC-C9800"]
        self.assertEqual((wlc["kind"], wlc["role"]), ("external", "wlc"))

    def test_groups(self):
        labels = sorted(n["label"] for n in self.topo["nodes"] if n["kind"] == "group")
        self.assertEqual(labels, ["AP ×1", "AP ×4", "IP 電話 ×3"])
        acc_ap = self.link("TOPO-ACC-1", "AP ×4")
        self.assertEqual(len(acc_ap["ports"]), 4)
        self.assertTrue(all(p.get("member") for p in acc_ap["ports"]))

    def test_every_link_points_to_existing_nodes(self):
        for l in self.topo["links"]:
            self.assertIn(l["a"], self.by_id)
            self.assertIn(l["b"], self.by_id)


class TestHostNames(unittest.TestCase):
    """設備名稱比對（V28）：一邊帶網域才用第一段比對；兩邊都帶「.」只比完整名稱；撞名不配對。"""

    def test_host_index_rules(self):
        idx = cla.HostIndex()
        for name in ("SW2", "TPE.F3.SW01", "CORE.example.com", "X.siteA", "X.siteB"):
            idx.add(name, name)
        cases = {"SW2.example.com": "SW2", "sw2": "SW2", "TPE.F3.SW01": "TPE.F3.SW01",
                 "TPE.F3.SW03": None,                    # 同樓層的另一台（未收 Log）：不可對到 SW01
                 "CORE": "CORE.example.com", "CORE.other.com": None,
                 "X": None,                              # X.siteA / X.siteB 撞名
                 "X.siteB": "X.siteB"}
        for query, want in cases.items():
            self.assertEqual(idx.get(query), want, query)
        self.assertTrue(cla._same_host("SW1.example.com", "SW1"))
        self.assertFalse(cla._same_host("TPE.F3.SW01", "TPE.F3.SW02"))

    def test_dotted_hostnames_are_different_devices(self):
        # 舊版用第一段（TPE）合併節點：TPE.F3.SW01 與 TPE.F3.SW02 被畫成同一台
        src = os.path.join(HERE, "fixtures", "192.0.2.10@CORE-STK.log")
        with open(src, encoding="utf-8") as f:
            text = f.read()
        with tempfile.TemporaryDirectory() as d:
            for name, sn, ip in (("TPE.F3.SW01", "FOC0000TSA", "192.0.2.61"), ("TPE.F3.SW02", "FOC0000TSB", "192.0.2.62")):
                with open(os.path.join(d, f"{ip}@{name}.log"), "w", encoding="utf-8") as f:
                    f.write(text.replace("CORE-STK", name).replace("FOC0000TST", sn).replace("192.0.2.10", ip))
            topo = cla.analyze_topology(d, log=lambda _m: None)
        managed = sorted(n["label"] for n in topo["nodes"] if n["kind"] == "managed")
        self.assertEqual(managed, ["TPE.F3.SW01", "TPE.F3.SW02"])


class TestTopologyHtml(unittest.TestCase):
    def test_html_is_self_contained_and_escaped(self):
        topo = cla.analyze_topology(TOPO, log=lambda _m: None)
        topo["nodes"][0]["label"] = "</script><img src=x onerror=alert(1)>"
        page = cla.topology_html(topo, title="<b>T</b>")
        self.assertNotIn("</script><img", page)
        self.assertIn("&lt;b&gt;T&lt;/b&gt;", page)
        self.assertIsNone(re.search(r"""(?:src|href)=["']https?://""", page))   # 不連外
        m = re.search(r'<script type="application/json" id="topo-data">(.*?)</script>', page, re.S)
        self.assertIsNotNone(m)
        data = json.loads(m.group(1))
        self.assertEqual(data["stats"]["managed"], 7)

    def test_write_file(self):
        topo = cla.analyze_topology(TOPO, log=lambda _m: None)
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, cla.default_topology_name())
            cla.write_topology_html(path, topo)
            with open(path, encoding="utf-8") as f:
                self.assertIn("TOPO-CORE", f.read())
        self.assertRegex(cla.default_topology_name(), r"^拓樸圖_\d{8}\.html$")


if __name__ == "__main__":
    unittest.main()
