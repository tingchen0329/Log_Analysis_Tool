"""
產生拓樸解析的合成 Log（tests/fixtures/topology/，假資料：文件保留 IP、虛構序號與 MAC）。
以既有 fixture 為底，依 Cisco / Aruba 官方輸出格式加入 CDP / LLDP 鄰居：

  TOPO-FW（FortiGate，鄰居指令未支援）
     │ LLDP（只有 CORE 回報）
  TOPO-CORE（IOS-XE Stack）══ CDP ×2 ══ TOPO-DIST-A ── CDP ── TOPO-ACC-1 ── AP ×4、IP 電話 ×3（收合）
     │                                   │ LLDP（兩端都回報）        └── LLDP ── HP-OFFICE-SW（未收 Log）
     │ CDP（Native VLAN 不一致）          TOPO-CX（AOS-CX）── LLDP ── Aruba AP ×1
  TOPO-DIST-B
     └── WLC-C9800（未收 Log）
  TOPO-C1300（沒有鄰居資料 → 單獨列出）
修改情境後執行：python tests/make_topology_fixtures.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from make_interface_fixtures import FX  # noqa: E402

OUT = os.path.join(FX, "topology")


def cdp(device, local, remote, platform="cisco C9300-48P", caps="Router Switch IGMP", ip="192.0.2.99",
        native="1", duplex="full"):
    """Cisco show cdp neighbors detail 單筆（IOS-XE 格式）。"""
    vlan = f"Native VLAN: {native}\n" if native else ""
    return f"""-------------------------
Device ID: {device}
Entry address(es):
  IP address: {ip}
Platform: {platform},  Capabilities: {caps}
Interface: {local},  Port ID (outgoing port): {remote}
Holdtime : 150 sec

Version :
Cisco IOS Software [Cupertino], Catalyst L3 Switch Software (CAT9K_IOSXE), Version 17.9.4, RELEASE SOFTWARE (fc5)

advertisement version: 2
{vlan}Duplex: {duplex}
Management address(es):
  IP address: {ip}

"""


def lldp(local, remote, name, chassis="aabb.cc00.0f01", caps="B,R", ip="192.0.2.98", desc="Cisco IOS Software"):
    """Cisco show lldp neighbors detail 單筆（IOS-XE 格式）。"""
    return f"""------------------------------------------------
Local Intf: {local}
Chassis id: {chassis}
Port id: {remote}
Port Description: {remote}
System Name: {name}

System Description:
{desc}

Time remaining: 101 seconds
System Capabilities: {caps}
Enabled Capabilities: {caps}
Management Addresses:
    IP: {ip}
Auto Negotiation - not supported
Vlan ID: - not advertised

"""


def ios_topo_log(host, ip, tag, cdp_entries="", lldp_entries=""):
    base = open(os.path.join(FX, "192.0.2.10@CORE-STK.log"), encoding="utf-8").read()
    base = base.replace("CORE-STK", host).replace("192.0.2.10", ip).replace("TST", tag)
    base = base.replace("aa:bb:cc:00:0", f"aa:bb:cc:{tag[-2:].lower()}:0")
    extra = ""
    if cdp_entries:
        extra += f"{host}#show cdp neighbors detail\n{cdp_entries}\nTotal cdp entries displayed : {cdp_entries.count('Device ID')}\n"
    if lldp_entries:
        extra += f"{host}#show lldp neighbors detail\n{lldp_entries}\nTotal entries displayed: {lldp_entries.count('Local Intf')}\n"
    return base.replace(f"{host}#exit", extra + f"{host}#exit")


def core():
    return ios_topo_log("TOPO-CORE", "192.0.2.1", "TC1",
                        cdp("TOPO-DIST-A.example.com", "TenGigabitEthernet1/1/1", "TenGigabitEthernet1/1/1")
                        + cdp("TOPO-DIST-A.example.com", "TenGigabitEthernet2/1/1", "TenGigabitEthernet1/1/2")
                        + cdp("TOPO-DIST-B.example.com", "TenGigabitEthernet1/1/2", "TenGigabitEthernet1/1/1", native="10"),
                        lldp("Gi1/0/47", "port1", "TOPO-FW", chassis="aabb.cc00.0f99", caps="R", ip="192.0.2.254",
                             desc="FortiGate-201F v7.4.13,build2933"))


def dist_a():
    return ios_topo_log("TOPO-DIST-A", "192.0.2.2", "TD1",
                        cdp("TOPO-CORE.example.com", "TenGigabitEthernet1/1/1", "TenGigabitEthernet1/1/1")
                        + cdp("TOPO-CORE.example.com", "TenGigabitEthernet1/1/2", "TenGigabitEthernet2/1/1")
                        + cdp("TOPO-ACC-1", "GigabitEthernet1/0/1", "GigabitEthernet1/1/1"),
                        lldp("Gi1/0/2", "1/1/49", "TOPO-CX", chassis="aabb.cc00.1e00", caps="B,R"))


def dist_b():
    return ios_topo_log("TOPO-DIST-B", "192.0.2.3", "TB1",
                        cdp("TOPO-CORE", "TenGigabitEthernet1/1/1", "TenGigabitEthernet1/1/2", native="1")
                        + cdp("WLC-C9800", "TenGigabitEthernet1/1/3", "TenGigabitEthernet0/1/0",
                              platform="cisco C9800-40-K9", caps="Router Switch IGMP", ip="192.0.2.30"))


def acc_1():
    aps = "".join(cdp(f"AP-1F-0{i}", f"GigabitEthernet1/0/{i}", "GigabitEthernet0", platform="cisco C9120AXI-B",
                      caps="Trans-Bridge Source-Route-Bridge IGMP", ip=f"192.0.2.{110 + i}", native="")
                  for i in range(1, 5))
    phones = "".join(cdp(f"SEPAABBCC00010{i}", f"GigabitEthernet1/0/{9 + i}", "Port 1", platform="Cisco IP Phone 8845",
                         caps="Host Phone Two-port Mac Relay", ip=f"192.0.2.{120 + i}", native="")
                     for i in range(1, 4))
    return ios_topo_log("TOPO-ACC-1", "192.0.2.4", "TA1",
                        cdp("TOPO-DIST-A", "GigabitEthernet1/1/1", "GigabitEthernet1/0/1") + aps + phones,
                        lldp("Gi1/0/20", "24", "HP-OFFICE-SW", chassis="aabb.cc00.2a00", caps="B", ip="192.0.2.140",
                             desc="HP J9775A 2530-48G Switch"))


CX_LLDP = """LLDP Neighbor Information
=========================

Total Neighbor Entries          : 2

--------------------------------------------------------------------------------
Port                           : 1/1/49
Neighbor Entries               : 1
Neighbor Chassis-Name          : TOPO-DIST-A
Neighbor Chassis-Description   : Cisco IOS Software [Cupertino], Catalyst L3 Switch Software
Neighbor Chassis-ID            : aa:bb:cc:d1:00:01
Neighbor Management-Address    : 192.0.2.2
Chassis Capabilities Available : Bridge, Router
Chassis Capabilities Enabled   : Bridge, Router
Neighbor Port-ID               : Gi1/0/2
TTL                            : 120
--------------------------------------------------------------------------------
Port                           : 1/1/1
Neighbor Entries               : 1
Neighbor Chassis-Name          : AP-2F-01
Neighbor Chassis-Description   : ArubaOS (MODEL: 535), Version 8.10.0.6
Neighbor Chassis-ID            : aa:bb:cc:00:3a:00
Neighbor Management-Address    : 192.0.2.150
Chassis Capabilities Available : Bridge, WLAN Access Point
Chassis Capabilities Enabled   : WLAN Access Point
Neighbor Port-ID               : aa:bb:cc:00:3a:00
TTL                            : 120
"""


def cx():
    base = open(os.path.join(FX, "aruba_vsf_show_tech.txt"), encoding="utf-8").read()
    base = base.replace("6300-VSF", "TOPO-CX").replace("SG00TEST01", "SG00TOPO01").replace("08:97:34:b0:0e",
                                                                                         "aa:bb:cc:00:1e")
    sec = lambda cmd: f"*********************************\nCommand : {cmd}\n*********************************\n"
    end = base.index(sec("show running-config"))
    return base[:end] + sec("show lldp neighbor-info detail") + CX_LLDP + "\n" + base[end:]


def fw():
    base = open(os.path.join(FX, "10.1.1.1@FGT-HQ-primary.log"), encoding="utf-8").read()
    return base.replace("FGT-HQ", "TOPO-FW").replace("FG100FTK19", "FG100FTK26")


def c1300():
    base = open(os.path.join(FX, "C1300-ACCESS_show_tech.txt"), encoding="utf-8").read()
    return base.replace("C1300-ACCESS", "TOPO-C1300")


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    for name, text in (("192.0.2.1@TOPO-CORE.log", core()), ("192.0.2.2@TOPO-DIST-A.log", dist_a()),
                       ("192.0.2.3@TOPO-DIST-B.log", dist_b()), ("192.0.2.4@TOPO-ACC-1.log", acc_1()),
                       ("TOPO-CX_show_tech.txt", cx()), ("192.0.2.254@TOPO-FW.log", fw()),
                       ("TOPO-C1300_show_tech.txt", c1300())):
        with open(os.path.join(OUT, name), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print("已產生", os.path.join(OUT, name))
