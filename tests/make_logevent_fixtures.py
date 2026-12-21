"""
產生「Log 事件」交叉分析的合成 Log（tests/fixtures/logevents/，假資料：文件保留 IP、虛構序號與 MAC）。
以 CORE-STK（IOS-XE Stack）與 N9K-LEAF（NX-OS）為底，加入介面、光模組、CDP 鄰居與 show logging：

  LOG-CORE Te1/1/1 ═ LOG-ACC Te1/1/1：兩端同時 down 6 次，ACC 端 CRC 與 Rx 光功率偏低 → 嚴重（實體層）
  LOG-CORE Te1/1/2 ═ LOG-DIST Te1/1/1：兩端 Native VLAN 不一致（兩端 Log 都有，拓樸也判定）
  LOG-CORE Te1/1/3 ═ LOG-ACC Te1/1/2：LOG-ACC 重開機時斷一次 → 對端重開機造成
  LOG-CORE：EIGRP 鄰居（LOG-DIST）Hold time 逾時、介面沒斷、CPU 85% → Hello 逾時；HSRP 失去 Active；
            STP Root 變更（與 Te1/1/1 中斷同時）；電源 B 異常；Stack 成員 3 重新加入；SNMP 認證失敗 12 次；CPUHOG
  LOG-ACC：Gi1/0/12 bpduguard 仍 err-disabled；Gi1/0/5 ↔ Gi1/0/6（都接 AP）MAC flapping；Gi1/0/7 PoE 被拒；
           Gi1/0/20 設定變更後重新啟用（人為）；Gi1/0/30 電腦開關機（不列）；Te1/1/4 未接線光模組告警；
           Gi1/0/6 shutdown（line protocol down 不算中斷）；登入失敗 15 次；
           reload 指令後重開機（開機時的 Stack 訊息與 AP port 中斷併入）
  LOG-DIST（時間未同步、緩衝區已覆蓋）：Gi1/0/10 ↔ Gi1/0/11（都接交換器）MAC flapping 150 次 → 嚴重；
           Gi1/0/48 斷線造成 OSPF 鄰居中斷
  LOG-NX（NX-OS）：Ethernet1/49 10 分鐘內斷 5 次（Link failure）+ 光模組拔除 1 次並造成 OSPF 中斷；EIGRP Hold time 逾時；
           電源 2 異常；%ETHPORT-5-IF_DOWN_* 依原因分流：Initializing（不列）、Administratively down（人為）、
           Suspended due to incompatible mode（Port-channel 成員暫停）、No operational members（port-channel10）
修改情境後執行：python tests/make_logevent_fixtures.py
"""
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from make_fiber_fixtures import ios_dom  # noqa: E402
from make_interface_fixtures import FX, ios_iface  # noqa: E402

OUT = os.path.join(FX, "logevents")
T0 = datetime(2026, 12, 20, 2, 11, 5)
FLAPS = [T0 + timedelta(minutes=10 * i) for i in range(6)]          # CORE / ACC Te1/1/1 同時 down


def ios_ts(t: datetime, sync: str = "") -> str:
    return f"{sync}{t:%b} {t.day:>2} {t:%H:%M:%S}.{t.microsecond // 1000:03d} TW"


def ios_lines(events, sync=""):
    """events：(datetime, 訊息)；依時間排序（舊 → 新）並加上 IOS 序號。"""
    return [f"{i:06d}: {ios_ts(t, sync)}: {m}" for i, (t, m) in enumerate(sorted(events, key=lambda e: e[0]), 1001)]


def cdp(device, ip, local, remote, platform="cisco C9300-48P", caps="Router Switch IGMP", vlan=None):
    native = f"Native VLAN: {vlan}\n" if vlan else ""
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
{native}Duplex: full
"""


def status(rows):
    head = "Port         Name               Status       Vlan       Duplex  Speed Type \n"
    return head + "".join(f"{p:<12} {n:<18} {st:<12} {vl:<10} {dx:>6} {sp:>6} {ty}\n" for p, n, st, vl, dx, sp, ty in rows)


def ios_device(host, ip, tag, ifaces, stat, logging, cdp_text="", dom="", cpu5=None, clock="", logged=None):
    base = open(os.path.join(FX, "192.0.2.10@CORE-STK.log"), encoding="utf-8").read()
    base = base.replace("CORE-STK", host).replace("192.0.2.10", ip).replace("TST", tag)
    base = base.replace("aa:bb:cc:00:0", f"aa:bb:cc:{tag[-2:].lower()}:0")
    if cpu5 is not None:
        base = base.replace("one minute: 6%; five minutes: 7%", f"one minute: {cpu5}%; five minutes: {cpu5}%")
    head = base[:base.index(f"{host}#show logging")]
    count = logged if logged is not None else len(logging)
    log = (f"{host}#show logging\nSyslog logging: enabled (0 messages dropped, 0 flushes, 0 overruns, xml disabled)\n"
           f"    Buffer logging:  level debugging, {count} messages logged, xml disabled,\n"
           f"Log Buffer (102400 bytes):\n\n" + "\n".join(logging) + "\n")
    extra = (f"{host}#show clock\n{clock}\n{host}#show interfaces\n{''.join(ifaces)}"
             f"{host}#show interfaces status\n\n{stat}\n")
    if dom:
        extra += f"{host}#show interfaces transceiver detail\n{dom}\n"
    if cdp_text:
        extra += (f"{host}#show cdp neighbors detail\n{cdp_text}\n"
                  f"Total cdp entries displayed : {cdp_text.count('Device ID')}\n")
    return head + extra + log + f"{host}#exit\n"


def core_log():
    ten = dict(duplex="Full-duplex, 10Gb/s")
    ifaces = [ios_iface("TenGigabitEthernet1/1/1", "up", "TO-LOG-ACC", **ten),
              ios_iface("TenGigabitEthernet1/1/2", "up", "TO-LOG-DIST", **ten),
              ios_iface("TenGigabitEthernet1/1/3", "up", "TO-LOG-ACC-B", **ten)]
    stat = status([("Te1/1/1", "TO-LOG-ACC", "connected", "trunk", "full", "10G", "SFP-10GBase-LR"),
                   ("Te1/1/2", "TO-LOG-DIST", "connected", "trunk", "full", "10G", "SFP-10GBase-LR"),
                   ("Te1/1/3", "TO-LOG-ACC-B", "connected", "trunk", "full", "10G", "SFP-10GBase-LR")])
    nbr = (cdp("LOG-ACC.example.com", "192.0.2.72", "TenGigabitEthernet1/1/1", "TenGigabitEthernet1/1/1", vlan=1)
           + cdp("LOG-DIST", "192.0.2.73", "TenGigabitEthernet1/1/2", "TenGigabitEthernet1/1/1", vlan=10)
           + cdp("LOG-ACC.example.com", "192.0.2.72", "TenGigabitEthernet1/1/3", "TenGigabitEthernet1/1/2", vlan=1))
    acc_boot = datetime(2026, 12, 14, 3, 0, 20)                         # LOG-ACC 重開機（acc_log 的 boot）時斷線
    ev = [(acc_boot, "%LINK-3-UPDOWN: Interface TenGigabitEthernet1/1/3, changed state to down"),
          (acc_boot + timedelta(minutes=3), "%LINK-3-UPDOWN: Interface TenGigabitEthernet1/1/3, changed state to up")]
    for t in FLAPS:
        ev += [(t, "%LINK-3-UPDOWN: Interface TenGigabitEthernet1/1/1, changed state to down"),
               (t + timedelta(seconds=5), "%LINK-3-UPDOWN: Interface TenGigabitEthernet1/1/1, changed state to up")]
    ev += [(T0 + timedelta(seconds=1), f"%SPANTREE-5-ROOTCHANGE: Root Changed for vlan {v}: New Root Port is "
                                       "TenGigabitEthernet1/1/2. New Root Mac Address is aabb.cc00.7301") for v in (10, 20)]
    ev += [(datetime(2026, 12, 19, 22, 1, 12) + timedelta(minutes=i),
            "%CDP-4-NATIVE_VLAN_MISMATCH: Native VLAN mismatch discovered on TenGigabitEthernet1/1/2 (1), "
            "with LOG-DIST TenGigabitEthernet1/1/1 (10).") for i in range(3)]
    for t in (datetime(2026, 12, 20, 14, 5, 31), datetime(2026, 12, 21, 8, 42, 9)):
        ev += [(t, "%DUAL-5-NBRCHANGE: EIGRP-IPv4 100: Neighbor 192.0.2.73 (Vlan100) is down: holding time expired"),
               (t + timedelta(seconds=40), "%DUAL-5-NBRCHANGE: EIGRP-IPv4 100: Neighbor 192.0.2.73 (Vlan100) is up: "
                                           "new adjacency")]
    ev += [(datetime(2026, 12, 20, 14, 5, 35), "%HSRP-5-STATECHANGE: Vlan100 Grp 1 state Active -> Speak"),
           (datetime(2026, 12, 20, 14, 5, 45), "%HSRP-5-STATECHANGE: Vlan100 Grp 1 state Speak -> Standby"),
           (datetime(2026, 12, 20, 14, 20, 0), "%HSRP-5-STATECHANGE: Vlan100 Grp 1 state Standby -> Active"),
           (datetime(2026, 12, 19, 3, 20, 11), "%PLATFORM_PS-3-PS_FAIL: Switch 3: power supply B: No input power"),
           (datetime(2026, 12, 15, 5, 47, 30), "%STACKMGR-6-SWITCH_ADDED: Switch 3 R0/0: stack_mgr: Switch 3 has been "
                                               "added to the stack."),
           (datetime(2026, 12, 21, 9, 0, 0), "%SYS-5-CONFIG_I: Configured from console by admin on vty0 (192.0.2.50)"),
           (datetime(2026, 12, 20, 16, 0, 2), "%SYS-3-CPUHOG: Task is running for (2001)msecs, more than (2000)msecs "
                                              "(0/0),process = IP Input.")]
    ev += [(datetime(2026, 12, 21, 1, 0, 0) + timedelta(minutes=5 * i),
            "%SNMP-3-AUTHFAIL: Authentication failure for SNMP req from host 198.51.100.40") for i in range(12)]
    return ios_device("LOG-CORE", "192.0.2.71", "LC1", ifaces, stat, ios_lines(ev), cdp_text=nbr, cpu5=85,
                      clock="10:30:00.000 TW Mon Dec 21 2026")


def acc_log():
    ten = dict(duplex="Full-duplex, 10Gb/s")
    ifaces = [ios_iface("GigabitEthernet1/0/5", "up", "AP-2F-01"),
              ios_iface("GigabitEthernet1/0/6", "up", "AP-2F-02"),
              ios_iface("GigabitEthernet1/0/7", "notconnect", "AP-2F-03", duplex="Auto-duplex, Auto-speed"),
              ios_iface("GigabitEthernet1/0/12", "err-disabled", "MEETING-ROOM", duplex="Auto-duplex, Auto-speed"),
              ios_iface("GigabitEthernet1/0/20", "up", "PC-20"),
              ios_iface("GigabitEthernet1/0/30", "up", "PC-30"),
              ios_iface("TenGigabitEthernet1/1/1", "up", "UPLINK-CORE", in_pkts=15000000, crc=18402,
                        in_errors=18402, **ten),
              ios_iface("TenGigabitEthernet1/1/4", "notconnect", "SPARE", duplex="Auto-duplex, Auto-speed")]
    stat = status([("Gi1/0/5", "AP-2F-01", "connected", "30", "a-full", "a-1000", "10/100/1000BaseTX"),
                   ("Gi1/0/6", "AP-2F-02", "connected", "30", "a-full", "a-1000", "10/100/1000BaseTX"),
                   ("Gi1/0/7", "AP-2F-03", "notconnect", "30", "auto", "auto", "10/100/1000BaseTX"),
                   ("Gi1/0/12", "MEETING-ROOM", "err-disabled", "10", "auto", "auto", "10/100/1000BaseTX"),
                   ("Gi1/0/20", "PC-20", "connected", "10", "a-full", "a-1000", "10/100/1000BaseTX"),
                   ("Gi1/0/30", "PC-30", "connected", "10", "a-full", "a-1000", "10/100/1000BaseTX"),
                   ("Te1/1/1", "UPLINK-CORE", "connected", "trunk", "full", "10G", "SFP-10GBase-LR"),
                   ("Te1/1/4", "SPARE", "notconnect", "1", "full", "10G", "SFP-10GBase-LR")])
    dom = ios_dom([("Te1/1/1", -2.4, -10.6, "-")])
    ap = dict(platform="cisco C9120AXI-B", caps="Router Trans-Bridge")
    nbr = (cdp("LOG-CORE", "192.0.2.71", "TenGigabitEthernet1/1/1", "TenGigabitEthernet1/1/1", vlan=1)
           + cdp("AP-2F-01", "192.0.2.201", "GigabitEthernet1/0/5", "GigabitEthernet0", **ap)
           + cdp("AP-2F-02", "192.0.2.202", "GigabitEthernet1/0/6", "GigabitEthernet0", **ap))
    ev = []
    for t in FLAPS:
        t1 = t + timedelta(seconds=1)
        ev += [(t1, "%LINK-3-UPDOWN: Interface TenGigabitEthernet1/1/1, changed state to down"),
               (t1 + timedelta(seconds=5), "%LINK-3-UPDOWN: Interface TenGigabitEthernet1/1/1, changed state to up")]
    ev += [(T0 + timedelta(minutes=20 * i, seconds=30),
            "%SFF8472-5-THRESHOLD_VIOLATION: Te1/1/1: Rx power low warning; Operating value: -10.6 dBm, "
            "Threshold value: -9.9 dBm.") for i in range(3)]
    ev += [(datetime(2026, 12, 18, 9, 0, 0) + timedelta(minutes=10 * i),
            "%SFF8472-5-THRESHOLD_VIOLATION: Te1/1/4: Rx power low alarm; Operating value: -40.0 dBm, "
            "Threshold value: -13.9 dBm.") for i in range(2)]
    ev += [(datetime(2026, 12, 19, 10, 15, 20), "%PM-4-ERR_DISABLE: bpduguard error detected on Gi1/0/12, putting "
                                                "Gi1/0/12 in err-disable state")]
    macs = ["aabb.cc00.0456", "aabb.cc00.0457", "aabb.cc00.0458"]
    ev += [(datetime(2026, 12, 20, 7, 55, 10) + timedelta(minutes=20 * i),
            f"%SW_MATM-4-MACFLAP_NOTIF: Host {macs[i % 3]} in vlan 30 is flapping between port Gi1/0/{5 + i % 2} "
            f"and port Gi1/0/{6 - i % 2}") for i in range(30)]
    ev += [(datetime(2026, 12, 20, 11, 0, 0) + timedelta(hours=i), "%ILPOWER-5-ILPOWER_POWER_DENY: Interface Gi1/0/7: "
                                                                    "inline power denied") for i in range(2)]
    t = datetime(2026, 12, 21, 14, 2, 10)
    ev += [(t, "%SYS-5-CONFIG_I: Configured from console by admin on vty0 (192.0.2.50)")]
    for s in (60, 92, 110):
        ev += [(t + timedelta(seconds=s), "%LINK-3-UPDOWN: Interface GigabitEthernet1/0/20, changed state to down"),
               (t + timedelta(seconds=s + 5), "%LINK-3-UPDOWN: Interface GigabitEthernet1/0/20, changed state to up")]
    for day in (19, 20):
        ev += [(datetime(2026, 12, day, 18, 30, 0), "%LINK-3-UPDOWN: Interface GigabitEthernet1/0/30, changed state to down"),
               (datetime(2026, 12, day + 1, 8, 10, 0), "%LINK-3-UPDOWN: Interface GigabitEthernet1/0/30, changed state to up")]
    ev += [(datetime(2026, 12, 21, 1, 12, 40) + timedelta(seconds=75 * i),
            f"%SEC_LOGIN-4-LOGIN_FAILED: Login failed [user: {'admin' if i % 2 else 'root'}] [Source: 198.51.100.23] "
            "[localport: 22] [Reason: Login Authentication Failed] at 01:12:40 TW Mon Dec 21 2026") for i in range(15)]
    boot = datetime(2026, 12, 14, 3, 0, 0)
    ev += [(boot - timedelta(minutes=2), "%SYS-5-RELOAD: Reload requested by admin on vty0 (192.0.2.50). "
                                          "Reload Reason: Reload Command."),
           (boot, "%SYS-5-RESTART: System restarted --"),
           (boot + timedelta(minutes=3), "%STACKMGR-6-SWITCH_ADDED: Switch 2 R0/0: stack_mgr: Switch 2 has been "
                                         "added to the stack."),
           (boot + timedelta(minutes=3), "%STACKMGR-6-SWITCH_ADDED: Switch 3 R0/0: stack_mgr: Switch 3 has been "
                                         "added to the stack."),
           (boot + timedelta(minutes=4), "%LINK-3-UPDOWN: Interface GigabitEthernet1/0/5, changed state to down"),
           (boot + timedelta(minutes=4, seconds=3), "%LINK-3-UPDOWN: Interface GigabitEthernet1/0/5, changed state to up")]
    t = datetime(2026, 12, 21, 9, 30, 0)
    ev += [(t, "%LINK-5-CHANGED: Interface GigabitEthernet1/0/6, changed state to administratively down"),
           (t + timedelta(seconds=1), "%LINEPROTO-5-UPDOWN: Line protocol on Interface GigabitEthernet1/0/6, "
                                      "changed state to down")]
    return ios_device("LOG-ACC", "192.0.2.72", "LA1", ifaces, stat, ios_lines(ev), cdp_text=nbr, dom=dom,
                      clock="10:30:00.000 TW Mon Dec 21 2026")


def dist_log():
    ifaces = [ios_iface("GigabitEthernet1/0/10", "up", "TO-LOG-ACC-2"),
              ios_iface("GigabitEthernet1/0/11", "up", "TO-LOG-ACC-3"),
              ios_iface("GigabitEthernet1/0/48", "up", "TO-LOG-WAN"),
              ios_iface("TenGigabitEthernet1/1/1", "up", "TO-LOG-CORE", duplex="Full-duplex, 10Gb/s")]
    stat = status([("Gi1/0/10", "TO-LOG-ACC-2", "connected", "trunk", "a-full", "a-1000", "10/100/1000BaseTX"),
                   ("Gi1/0/11", "TO-LOG-ACC-3", "connected", "trunk", "a-full", "a-1000", "10/100/1000BaseTX"),
                   ("Gi1/0/48", "TO-LOG-WAN", "connected", "routed", "a-full", "a-1000", "10/100/1000BaseTX"),
                   ("Te1/1/1", "TO-LOG-CORE", "connected", "trunk", "full", "10G", "SFP-10GBase-LR")])
    nbr = (cdp("LOG-CORE", "192.0.2.71", "TenGigabitEthernet1/1/1", "TenGigabitEthernet1/1/2", vlan=1)
           + cdp("LOG-ACC-2", "192.0.2.74", "GigabitEthernet1/0/10", "GigabitEthernet1/0/52", platform="cisco C9200L-48P")
           + cdp("LOG-ACC-3", "192.0.2.75", "GigabitEthernet1/0/11", "GigabitEthernet1/0/52", platform="cisco C9200L-48P")
           + cdp("LOG-WAN", "192.0.2.80", "GigabitEthernet1/0/48", "GigabitEthernet0/0/1", platform="cisco ISR4331/K9",
                 caps="Router Switch IGMP".replace(" Switch", "")))
    ev = [(datetime(2026, 12, 21, 0, 30, 0) + timedelta(minutes=i),
           "%CDP-4-NATIVE_VLAN_MISMATCH: Native VLAN mismatch discovered on TenGigabitEthernet1/1/1 (10), "
           "with LOG-CORE TenGigabitEthernet1/1/2 (1).") for i in range(2)]
    macs = [f"aabb.cc00.{0x120 + i:04x}" for i in range(12)]
    ev += [(datetime(2026, 12, 20, 21, 0, 0) + timedelta(seconds=20 * i),
            f"%SW_MATM-4-MACFLAP_NOTIF: Host {macs[i % 12]} in vlan 20 is flapping between port Gi1/0/10 and port "
            "Gi1/0/11") for i in range(150)]
    t = datetime(2026, 12, 21, 3, 0, 0)
    ev += [(t, "%LINK-3-UPDOWN: Interface GigabitEthernet1/0/48, changed state to down"),
           (t + timedelta(seconds=1), "%OSPF-5-ADJCHG: Process 1, Nbr 192.0.2.80 on GigabitEthernet1/0/48 from FULL to "
                                      "DOWN, Neighbor Down: Interface down or detached"),
           (t + timedelta(seconds=20), "%LINK-3-UPDOWN: Interface GigabitEthernet1/0/48, changed state to up"),
           (t + timedelta(seconds=60), "%OSPF-5-ADJCHG: Process 1, Nbr 192.0.2.80 on GigabitEthernet1/0/48 from "
                                       "LOADING to FULL, Loading Done")]
    return ios_device("LOG-DIST", "192.0.2.73", "LD1", ifaces, stat, ios_lines(ev, sync="*"), cdp_text=nbr,
                      clock="*10:30:00.000 TW Mon Dec 21 2026", logged=9000)


def nx_log():
    base = open(os.path.join(FX, "198.51.100.20@N9K-LEAF.log"), encoding="utf-8").read()
    base = base.replace("N9K-LEAF", "LOG-NX").replace("198.51.100.20", "198.51.100.74")
    head, tail = base.split("LOG-NX# show logging\n", 1)
    keep = [x for x in tail.split("LOG-NX# exit")[0].splitlines() if "PLATFORM-2-PS" in x]
    t = datetime(2026, 12, 21, 4, 0, 0)
    ev = []
    for i in range(5):
        d = t + timedelta(seconds=110 * i)
        ev += [(d, "%ETHPORT-5-IF_DOWN_LINK_FAILURE: Interface Ethernet1/49 is down (Link failure)"),
               (d + timedelta(seconds=4), "%ETHPORT-5-IF_UP: Interface Ethernet1/49 is up in mode routed")]
    ev += [(t + timedelta(seconds=600), "%ETHPORT-5-IF_DOWN_NONE: Interface Ethernet1/49 is down (Transceiver Absent)")]
    boot = datetime(2026, 12, 20, 23, 0, 0)
    ev += [(boot + timedelta(seconds=i), f"%ETHPORT-5-IF_DOWN_INITIALIZING: Interface Ethernet1/{i} is down "
                                         "(Initializing)") for i in range(1, 4)]
    ev += [(datetime(2026, 12, 21, 5, 0, 0), "%ETHPORT-5-IF_DOWN_ADMIN_DOWN: Interface Ethernet1/20 is down "
                                             "(Administratively down)"),
           (datetime(2026, 12, 21, 5, 10, 0), "%ETHPORT-5-IF_DOWN_SUSPENDED_BY_MODE: Interface Ethernet1/51 is down "
                                              "(Suspended due to incompatible mode)"),
           (datetime(2026, 12, 21, 5, 12, 0), "%ETHPORT-5-IF_DOWN_SUSPENDED_BY_MODE: Interface Ethernet1/51 is down "
                                              "(Suspended due to incompatible mode)"),
           (datetime(2026, 12, 21, 5, 20, 0), "%ETHPORT-5-IF_DOWN_PORT_CHANNEL_MEMBERS_DOWN: Interface port-channel10 "
                                              "is down (No operational members)")]
    ev += [(t + timedelta(seconds=1), "%OSPF-5-ADJCHANGE: ospf-1 [3236] Nbr 192.0.2.91 on Ethernet1/49 went DOWN"),
           (t + timedelta(seconds=30), "%OSPF-5-ADJCHANGE: ospf-1 [3236] Nbr 192.0.2.91 on Ethernet1/49 went FULL"),
           (datetime(2026, 12, 21, 6, 0, 0), "%EIGRP-5-NBRCHANGE_DUAL: eigrp-100 [4049] (default-base) IP-EIGRP(0) "
                                             "100: Neighbor 192.0.2.92 (Vlan100) is down: holding time expired")]
    lines = [f"{d:%Y %b %d %H:%M:%S} LOG-NX {m}" for d, m in sorted(ev)]
    return head + "LOG-NX# show logging\n" + "\n".join(keep + lines) + "\nLOG-NX# exit\n"


def main():
    os.makedirs(OUT, exist_ok=True)
    files = {"192.0.2.71@LOG-CORE.log": core_log(), "192.0.2.72@LOG-ACC.log": acc_log(),
             "192.0.2.73@LOG-DIST.log": dist_log(), "198.51.100.74@LOG-NX.log": nx_log()}
    for name, text in files.items():
        with open(os.path.join(OUT, name), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print("wrote", name)


if __name__ == "__main__":
    main()
