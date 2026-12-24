"""
拓樸解析測試：CDP / LLDP 鄰居欄位、對端類型判斷、節點合併（主機名稱 / 序號 / 只在名稱像 ID 時才用 IP）、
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

sys.path.insert(0, HERE)
TOPO = os.path.join(HERE, "fixtures", "topology")
HA = os.path.join(HERE, "fixtures", "topology_ha")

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
        self.assertEqual((st["managed"], st["external"], st["links"], st["warn"]), (7, 2, 8, 1))
        self.assertEqual((st["grouped"], st["unidentified"], st["lags"], st["pairs"], st["mgmt"]), (8, 0, 0, 0, 0))
        # C1300 的 Log 沒有鄰居資料要提醒；FortiGate 由對端交換器看到就不用
        self.assertEqual(self.topo["no_neighbor"], ["TOPO-C1300"])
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

    def test_endpoints_are_attached_not_drawn(self):
        """AP / 電話不畫成節點，依類型收在所接的交換器上（清單保留名稱、IP、port）。"""
        ends = {(self.by_id[g["parents"][0]]["label"], g["cat"]): g["members"] for g in self.topo["ends"]}
        self.assertEqual({k: len(v) for k, v in ends.items()},
                         {("TOPO-ACC-1", "ap"): 4, ("TOPO-ACC-1", "phone"): 3, ("TOPO-CX", "ap"): 1})
        self.assertEqual(ends[("TOPO-ACC-1", "ap")][0]["port"], "TOPO-ACC-1 Gi1/0/1")
        self.assertTrue(all(n["role"] in cla.TOPO_INFRA_ROLES for n in self.topo["nodes"]))

    def test_tiers(self):
        tiers = {n["label"]: n["tier"] for n in self.topo["nodes"]}
        self.assertEqual(tiers, {"TOPO-FW": "edge", "WLC-C9800": "edge", "TOPO-CORE": "core", "TOPO-DIST-A": "dist",
                                 "TOPO-DIST-B": "dist", "TOPO-ACC-1": "access", "TOPO-CX": "access",
                                 "HP-OFFICE-SW": "access", "TOPO-C1300": ""})

    def test_every_link_points_to_existing_nodes(self):
        for l in self.topo["links"]:
            self.assertIn(l["a"], self.by_id)
            self.assertIn(l["b"], self.by_id)


PO_IOS = """Group  Port-channel  Protocol    Ports
------+-------------+-----------+-----------------------------------------------
1      Po1(SU)         LACP      Te1/1/1(P)     Te2/1/1(P)     Te3/1/1(s)
                                 Te4/1/1(P)
2      Po2(SD)          -        Gi1/0/1(D)
"""
PO_NX = """--------------------------------------------------------------------------------
Group Port-       Type     Protocol  Member Ports
      Channel
--------------------------------------------------------------------------------
1     Po1(SU)     Eth      LACP      Eth1/53(P)   Eth1/54(P)
40    Po40(SU)    Eth      NONE      Eth1/10(P)
"""
VPC = """Legend:
                (*) - local vPC is down, forwarding via vPC peer-link

vPC domain id                     : 100
Peer status                       : peer adjacency formed ok
vPC keep-alive status             : peer is alive
vPC role                          : secondary, operational primary
Number of vPCs configured         : 2

vPC Peer-link status
---------------------------------------------------------------------
id    Port   Status Active vlans
--    ----   ------ -------------------------------------------------
1     Po1    up     1-2,10

vPC status
----------------------------------------------------------------------------
Id    Port          Status Consistency Reason                Active vlans
--    ------------  ------ ----------- ------                ---------------
20    Po20          up     success     success               1-2,10
33    Po33          down*  failed      Peer does not have    -
                                       corresponding vPC
"""


class TestPortChannel(unittest.TestCase):
    def test_etherchannel_summary(self):
        d = cla.DeviceLags()
        cla.parse_po_summary(PO_IOS, d)
        self.assertEqual(d.lags["Po1"].members, {"te1/1/1": "P", "te2/1/1": "P", "te3/1/1": "s", "te4/1/1": "P"})
        self.assertEqual((d.lags["Po1"].proto, d.lags["Po1"].state, d.lags["Po2"].proto), ("LACP", "SU", "靜態"))

    def test_nxos_summary_and_vpc(self):
        d = cla.DeviceLags()
        cla.parse_po_summary(PO_NX, d)
        cla.parse_vpc(VPC, d)
        self.assertEqual(d.lags["Po1"].members, {"eth1/53": "P", "eth1/54": "P"})
        self.assertEqual((d.kind, d.domain, d.role), ("vPC", "100", "secondary, operational primary"))
        self.assertTrue(d.lags["Po1"].peer_link)
        self.assertEqual((d.lags["Po20"].vpc, d.lags["Po33"].vpc, d.lags["Po33"].vpc_state), ("20", "33", "down"))
        self.assertFalse(d.lags["Po20"].peer_link)
        empty = cla.DeviceLags()
        cla.parse_vpc("vPC domain id                     : Not configured\n", empty)
        self.assertEqual(empty.kind, "")

    def test_config_only(self):
        """摘要指令沒收：從 running-config 判斷。"""
        d = cla.DeviceLags()
        cla.parse_lag_config("vpc domain 10\n  peer-keepalive destination 192.0.2.2 source 192.0.2.1\n"
                             "interface port-channel1\n  vpc peer-link\ninterface port-channel20\n  vpc 20\n"
                             "interface Ethernet1/1\n  channel-group 20 mode active\n"
                             "interface Ethernet1/53\n  channel-group 1\n", d, "NX-OS")
        self.assertEqual((d.domain, d.ka_dst), ("10", "192.0.2.2"))
        self.assertEqual((d.lags["Po20"].vpc, d.lags["Po20"].proto, d.lags["Po1"].proto), ("20", "LACP", "靜態"))
        self.assertEqual(d.of_port()["eth1/53"].name, "Po1")

    def test_aoscx_vsx_config(self):
        d = cla.DeviceLags()
        cla.parse_lag_config("vsx\n    inter-switch-link lag 256\n    role primary\n"
                             "    keepalive peer 192.0.2.2 source 192.0.2.1 vrf KA\n"
                             "interface lag 1 multi-chassis\n    lacp mode active\ninterface lag 256\n    lacp mode active\n"
                             "interface 1/1/1\n    lag 1\ninterface 1/1/49\n    lag 256\n", d, "Aruba")
        self.assertEqual((d.kind, d.role, d.ka_dst), ("VSX", "primary", "192.0.2.2"))
        self.assertEqual((d.lags["lag1"].vpc, d.lags["lag256"].peer_link), ("1", True))
        self.assertEqual(d.of_port()["1/1/1"].name, "lag1")


class TestVpcTopology(unittest.TestCase):
    """Spine-Leaf + vPC 合成環境（tests/make_topology_vpc_fixtures.py）。"""

    @classmethod
    def setUpClass(cls):
        cls.topo = cla.analyze_topology(os.path.join(HERE, "fixtures", "topology_vpc"), log=lambda _m: None)
        cls.id = {n["label"]: n["id"] for n in cls.topo["nodes"]}

    def bundle(self, a, b):
        (link,) = [ln for ln in self.topo["links"] if {ln["a"], ln["b"]} == {self.id[a], self.id[b]}]
        return link, link["bundles"][0]

    def test_pair(self):
        (p,) = self.topo["pairs"]
        self.assertEqual({p["a"], p["b"]}, {self.id["VPC-LEAF-1"], self.id["VPC-LEAF-2"]})
        self.assertEqual((p["kind"], p["domain"], p["peer_link"], p["keepalive"]), ("vPC", "10", "Po1", "peer is alive"))
        _, b = self.bundle("VPC-LEAF-1", "VPC-LEAF-2")
        self.assertEqual((b["n"], b["proto"], b["peer_link"]), (2, "LACP", True))

    def test_vpc_member_links(self):
        for leaf in ("VPC-LEAF-1", "VPC-LEAF-2"):
            link, b = self.bundle(leaf, "VPC-ACC-1")
            mine = b["b"] if link["b"] == self.id["VPC-ACC-1"] else b["a"]
            self.assertEqual((b["vpc"], b["mlag"], mine), ("11", True, "Po1"))
        _, single = self.bundle("VPC-LEAF-1", "VPC-ACC-3")
        self.assertEqual((single["a"], single["b"], single["vpc"]), ("", "", ""))

    def test_suspended_member_is_flagged(self):
        notes = [p["notes"] for ln in self.topo["links"] for p in ln["ports"] if p["notes"]]
        self.assertEqual(notes, [["VPC-ACC-2 Te1/1/2 沒有綁進 Po1（s = suspended）"]])

    def test_mac_only_neighbors_are_not_merged_or_drawn(self):
        """舊版以第一個「.」切開：aabb.cc10.0001 只剩 aabb，同廠牌的電腦全部併成一台。"""
        macs = sorted(m["name"] for g in self.topo["ends"] if g["cat"] == "mac" for m in g["members"])
        self.assertEqual(macs, ["aabb.cc10.0001", "aabb.cc10.0002", "aabb.cc10.0003", "aabb.cc10.0011", "aabb.cc10.0012",
                                "aabb.cc20.0001"])
        self.assertFalse([n["label"] for n in self.topo["nodes"] if cla.is_mac_name(n["label"])])
        aps = [m["name"] for g in self.topo["ends"] if g["cat"] == "ap" for m in g["members"]]
        self.assertEqual(aps, ["APAABB.CC00.0A01", "APAABB.CC00.0A02"])

    def test_tiers(self):
        tiers = {n["label"]: n["tier"] for n in self.topo["nodes"]}
        self.assertEqual([tiers[k] for k in ("VPC-SPINE-1", "VPC-LEAF-1", "VPC-LEAF-2", "VPC-ACC-1")], ["core", "dist", "dist", "access"])

    def test_cached_results_are_not_modified(self):
        """同一批解析結果會重複使用：建兩次拓樸，結果要相同。"""
        _, _, results = cla.analyze_folder(os.path.join(HERE, "fixtures", "topology_vpc"), log=lambda _m: None)
        self.assertEqual(json.dumps(cla.build_topology(results)), json.dumps(cla.build_topology(results)))


class TestHaTopology(unittest.TestCase):
    """HA：FortiGate 成員名單、推測配對、C9800 HA SSO 備機（-stby）。"""

    def build(self, edit=None, drop=()):
        """複製 topology_ha 的 Log（edit：{檔名片段: 改寫函式}），回傳拓樸。"""
        with tempfile.TemporaryDirectory() as d:
            for name in os.listdir(HA):
                if any(x in name for x in drop):
                    continue
                with open(os.path.join(HA, name), encoding="utf-8") as f:
                    text = f.read()
                for k, fn in (edit or {}).items():
                    text = fn(text) if k in name else text
                with open(os.path.join(d, name), "w", encoding="utf-8") as f:
                    f.write(text)
            return cla.analyze_topology(d, log=lambda _m: None)

    @staticmethod
    def no_ha(text):
        """Log 完全沒有 HA 資料：拿掉 get system ha status 與 Current HA mode。"""
        text = re.sub(r"(?ms)^\S+ # get system ha status\n.*?(?=^\S+ # )", "", text)
        return re.sub(r"(?m)^(?:Current HA mode|Cluster).*\n", "", text)

    @staticmethod
    def no_members(text):
        """只知道有開 HA（get system status），沒有成員名單。"""
        return re.sub(r"(?ms)^\S+ # get system ha status\n.*?(?=^\S+ # )", "", text)

    @staticmethod
    def pair(topo):
        by_id = {n["id"]: n["label"] for n in topo["nodes"]}
        p = [x for x in topo["pairs"] if x["kind"] == "HA"]
        return {by_id[p[0]["a"]], by_id[p[0]["b"]]} if p else set(), (p or [None])[0]

    def test_member_list_confirms_pair(self):
        """一台有 Log、一台只在 LLDP 看到：成員名單點名 → 確認是 HA。"""
        topo = self.build()
        names, p = self.pair(topo)
        self.assertEqual(names, {"HA-FW-A", "HA-FW-B"})
        self.assertEqual((p["sure"], p["mode"], p["roles"]), (True, "Active-Passive", ["Primary", "Secondary"]))
        self.assertEqual((topo["stats"]["ha"], topo["stats"]["pairs"], topo["notices"]), (1, 0, []))
        a, b = (next(n for n in topo["nodes"] if n["label"] == x) for x in ("HA-FW-A", "HA-FW-B"))
        self.assertEqual((a["units"], b["kind"], a["tier"], b["tier"]), (1, "external", "edge", "edge"))
        self.assertNotEqual(dict(a["info"])["序號"], dict(b["info"])["序號"])

    def test_guess_is_marked_unconfirmed(self):
        """沒有成員名單：同型號 + 管理 IP 相同 / 名稱只差一段 → 標示待確認，並告訴要收哪個指令。"""
        for fn in (self.no_ha, self.no_members):
            topo = self.build({"HA-FW-A": fn})
            names, p = self.pair(topo)
            self.assertEqual(names, {"HA-FW-A", "HA-FW-B"})
            self.assertFalse(p["sure"])
            self.assertIn("名稱只差一段", p["why"])
            self.assertIn("get system ha status", topo["notices"][0]["text"])

    def test_standalone_is_not_paired(self):
        topo = self.build({"HA-FW-A": lambda t: re.sub(r"(?m)^Current HA mode.*$", "Current HA mode: standalone", self.no_members(t))})
        self.assertEqual((self.pair(topo)[0], topo["stats"]["ha"], topo["notices"]), (set(), 0, []))

    def test_ha_on_but_peer_unseen(self):
        """有開 HA，但沒有成員名單、鄰居也看不到另一台：提醒加收指令，不亂配。"""
        topo = self.build({"HA-FW-A": self.no_members, "HA-SW-2": lambda t: t.replace("HA-FW-B", "EDGE-RTR").replace("FortiGate-200F", "Juniper")})
        self.assertEqual(self.pair(topo)[0], set())
        self.assertEqual([x["title"] for x in topo["notices"]], ["HA-FW-A：有開 HA，看不出對端"])

    def test_wlc_standby_is_same_device(self):
        """C9800 HA SSO 備機以「名稱-stby」送 CDP：和主機是同一套，不另外畫一台，線畫實線。"""
        topo = self.build()
        labels = {n["label"]: n for n in topo["nodes"]}
        self.assertNotIn("HA-WLC-stby", labels)
        wlc = labels["HA-WLC"]
        self.assertTrue(wlc["ha"])
        mine = [l for l in topo["links"] if wlc["id"] in (l["a"], l["b"])]
        self.assertEqual(len(mine), 2)
        stby = [p for l in mine for p in l["ports"] if not p["both"]]
        self.assertEqual(len(stby), 1)
        self.assertTrue(stby[0]["nodata"])
        self.assertIn("備機", stby[0]["info"][0])

    def test_helpers(self):
        self.assertEqual([cla.short_host(x) for x in ("SW1.example.com", "TPE.F3.SW01", "SW2")], ["SW1", "TPE.F3.SW01", "SW2"])
        self.assertEqual([cla.base_host(x) for x in ("WLC-stby", "WLC-stby.example.com", "WLC")], ["WLC", "WLC", "WLC"])
        self.assertTrue(cla._alike_names("DC1-FW-01", "DC2-FW-01") and cla._alike_names("FW-A", "FW-B"))
        self.assertFalse(cla._alike_names("DC1-FW-01", "DC2-FW-02") or cla._alike_names("FW-A", "FW-A") or cla._alike_names("CORE", "EDGE"))


class TestVpcNotices(unittest.TestCase):
    def test_missing_peer_and_duplicate_domain(self):
        """vPC 對端沒看到；同一個 Domain ID 用在兩組設備（Cisco 文件 116271）。"""
        import make_topology_vpc_fixtures as gen
        with tempfile.TemporaryDirectory() as d:
            gen.large().write(d)
            topo = cla.analyze_topology(d, log=lambda _m: None)
        titles = [x["title"] for x in topo["notices"]]
        self.assertIn("DEMO-LAB-LEAF-3A：找不到 vPC 對端", titles)
        self.assertIn("vPC Domain 20 用在 2 組設備", titles)
        self.assertEqual((topo["stats"]["pairs"], topo["stats"]["ha"]), (4, 1))
        # vPC 兩台之間：設定的 keepalive source IP 在 Eth1/48 → 確認；另一組看不出用途 → 說明可加收的指令
        labels = {n["id"]: n["label"] for n in topo["nodes"]}
        ka = {labels[l["a"]]: p for l in topo["links"] for p in l["ports"] if p["a"] == p["b"] == "Eth1/48"}
        self.assertEqual({k: p["ka"] for k, p in ka.items()}, {"DEMO-OFFICE-LEAF-1A": True, "DEMO-PLANT-LEAF-2A": False})
        self.assertIn("vPC peer-keepalive", ka["DEMO-OFFICE-LEAF-1A"]["info"][-1])
        self.assertIn("show vpc peer-keepalive", ka["DEMO-PLANT-LEAF-2A"]["info"][-1])
        self.assertEqual(sum(1 for l in topo["links"] for p in l["ports"] if p["ka"]), 1)

    def test_keepalive_port_sources(self):
        """keepalive 走哪個 port：show vpc peer-keepalive 優先；沒收時看 source IP 設在哪個介面（可以是 Port-channel）。"""
        cfg = ("vpc domain 5\n  peer-keepalive destination 203.0.113.2 source 203.0.113.1 vrf KA\n"
               "interface port-channel20\n  no switchport\n  vrf member KA\n  ip address 203.0.113.1/30\n"
               "interface Ethernet1/1\n  ip address 203.0.113.10/30\n")
        d = cla.DeviceLags()
        cla.parse_lag_config(cfg, d, "NX-OS")
        self.assertEqual((d.ka_dst, d.ka_port), ("203.0.113.2", "po20"))
        d = cla.DeviceLags(ka_port="mgmt0")
        cla.parse_lag_config(cfg, d, "NX-OS")
        self.assertEqual(d.ka_port, "mgmt0")
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(HERE, "fixtures", "topology_vpc", "192.0.2.211@VPC-LEAF-1.log"), encoding="utf-8") as f:
                text = f.read()
            out = ("VPC-LEAF-1# show vpc peer-keepalive\n\nvPC keep-alive status             : peer is alive\n--Send status                   : Success\n"
                   "--Sent on interface             : Eth1/48\n--Receive status                : Success\n\n")
            with open(os.path.join(tmp, "a.log"), "w", encoding="utf-8") as f:
                f.write(text.replace("VPC-LEAF-1# show vpc\n", out + "VPC-LEAF-1# show vpc\n"))
            _, _, res = cla.analyze_folder(tmp, log=lambda _m: None)
        self.assertEqual(res[0].topo.lags.ka_port, "eth1/48")


class TestIdentity(unittest.TestCase):
    def test_mac_names(self):
        for name in ("aabb.cc10.0001", "aa:bb:cc:10:00:01", "AA-BB-CC-10-00-01", "aabbcc100001"):
            self.assertTrue(cla.is_mac_name(name), name)
        for name in ("LAB-FACADE-12-34", "SW01", "APAABB.CC00.0A01", "TPE.F3.SW01"):
            self.assertFalse(cla.is_mac_name(name), name)

    def test_identified(self):
        mk = lambda name, **kw: cla.Neighbor("Gi1/0/1", name, "x", "LLDP", **kw)
        self.assertFalse(cla.neighbor_identified(mk("aabb.cc10.0001", caps="B")))
        self.assertTrue(cla.neighbor_identified(mk("aabb.cc10.0001", desc="HP LaserJet")))
        self.assertTrue(cla.neighbor_identified(mk("SW-1")))
        self.assertEqual(cla.neighbor_role(mk("srv", caps="B,R", desc="Ubuntu 22.04.4 LTS Linux 5.15.0")), "host")
        self.assertEqual(cla.neighbor_role(mk("esx", caps="B", desc="VMware ESX Releasebuild-0")), "host")

    def test_lldp_null_system_name(self):
        """NX-OS 對沒送的欄位印 null：不可把所有鄰居當成同一台叫 null 的設備。"""
        text = ("Chassis id: aabb.cc20.0001\nPort id: aabb.cc20.0001\nLocal Port id: Eth1/20\nPort Description: null\n"
                "System Name: null\nSystem Description: null\nManagement Address: null\n\n")
        (n,) = cla.parse_lldp_neighbors(text)
        self.assertEqual((n.name, n.desc), ("aabb.cc20.0001", ""))

    def test_same_generic_name_different_devices(self):
        ext = cla._Externals()
        mk = lambda name, mac, caps: cla.Neighbor("Gi1/0/1", name, "x", "LLDP", chassis=mac, caps=caps)
        a, b = ext.get(mk("Switch", "aabb.cc00.0001", "B")), ext.get(mk("Switch", "aabb.cc00.0002", "B"))
        self.assertIsNot(a, b)
        self.assertIs(ext.get(mk("SW-9", "aabb.cc00.0003", "B")), ext.get(mk("SW-9.example.com", "aabb.cc00.0004", "B")))


class TestTiers(unittest.TestCase):
    @staticmethod
    def tiers(models, links, pairs=(), external=()):
        nodes = [{"id": k, "label": k, "role": "firewall" if k.startswith("FW") else "switch", "sub": m,
                  "kind": "external" if k in external else "managed"} for k, m in models.items()]
        lk = [{"a": a, "b": b, "mgmt": bool(rest)} for a, b, *rest in links]
        cla.infer_tiers(nodes, lk, [{"a": a, "b": b} for a, b in pairs])
        return {n["id"]: n["tier"] for n in nodes}

    def test_no_name_hint_uses_model_and_position(self):
        """名稱看不出層級：接最多交換器的是核心，其他依型號與位置。"""
        t = self.tiers({"SW1": "C9300-48P", **{f"SW{i}": "C9200L-48T-4X" for i in range(2, 7)}}, [("SW1", f"SW{i}") for i in range(2, 7)])
        self.assertEqual(t["SW1"], "core")
        self.assertEqual({t[f"SW{i}"] for i in range(2, 7)}, {"access"})

    def test_nexus_pair_without_names(self):
        t = self.tiers({"NX-A": "N9K-C9336C-FX2", "NX-B": "N9K-C93180YC-FX3", "NX-C": "N9K-C93180YC-FX3", "S1": "C9200L-24P-4X", "FW1": "FortiGate"},
                       [("NX-A", "NX-B"), ("NX-A", "NX-C"), ("NX-B", "S1"), ("NX-C", "S1"), ("FW1", "NX-A")], [("NX-B", "NX-C")])
        self.assertEqual(t, {"NX-A": "core", "NX-B": "dist", "NX-C": "dist", "S1": "access", "FW1": "edge"})

    def test_management_links_do_not_decide_tier(self):
        """管理交換器接到每一台的 mgmt0：不可因此變成核心。"""
        t = self.tiers({"SYS": "C9200L-48T-4X", "CORE1": "N9K-C9336C-FX2", "LEAF1": "N9K-C93180YC-FX3", "LEAF2": "N9K-C93180YC-FX3"},
                       [("SYS", "CORE1", 1), ("SYS", "LEAF1", 1), ("SYS", "LEAF2", 1), ("SYS", "LEAF1"), ("CORE1", "LEAF1"), ("CORE1", "LEAF2")])
        self.assertEqual((t["SYS"], t["CORE1"], t["LEAF1"]), ("access", "core", "dist"))

    def test_other_site_core_is_edge(self):
        """別的據點的核心（名稱有 CORE、沒有 Log、只接在 WAN 交換器後面）不算這個據點的核心。"""
        models = {"SITE-CORE": "N9K-C9336C-FX2", "SITE-LEAF1": "N9K-C93180YC-FX3", "WAN-SW1": "C9200L-24T-4X", "BRANCH-CORE": "C9407R"}
        links = [("SITE-CORE", "SITE-LEAF1"), ("SITE-LEAF1", "WAN-SW1"), ("WAN-SW1", "BRANCH-CORE")]
        self.assertEqual(self.tiers(models, links, external=("BRANCH-CORE",)),
                         {"SITE-CORE": "core", "SITE-LEAF1": "dist", "WAN-SW1": "edge", "BRANCH-CORE": "edge"})
        # 只收到 WAN 交換器的 Log：核心雖然沒有 Log，仍是核心
        self.assertEqual(self.tiers({"WAN-SW1": "C9200L-24T-4X", "SITE-CORE": "C9407R"}, [("WAN-SW1", "SITE-CORE")], external=("SITE-CORE",))["SITE-CORE"], "core")

    def test_management_ports(self):
        sw, rt = {"role": "switch"}, {"role": "router"}
        self.assertTrue(cla._is_mgmt_port(cla._port_key("mgmt0"), sw))
        self.assertTrue(cla._is_mgmt_port(cla._port_key("GigabitEthernet0/0"), sw))
        self.assertFalse(cla._is_mgmt_port(cla._port_key("GigabitEthernet0/0"), rt))
        self.assertFalse(cla._is_mgmt_port(cla._port_key("Gi1/0/1"), sw))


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

    def test_version_only_in_meta(self):
        # 版本放在 <meta>，畫面上不出現工具名稱
        page = cla.topology_html(cla.analyze_topology(TOPO, log=lambda _m: None))
        meta = f'<meta name="generator" content="Network Analysis Tool {cla.APP_VERSION}">'
        self.assertIn(meta, page)
        self.assertNotIn("Network Analysis Tool", page.replace(meta, ""))
        self.assertNotIn("__VERSION__", page)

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
