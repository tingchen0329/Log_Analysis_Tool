"""
產生光纖鏈路（對端損耗）的合成 Log（tests/fixtures/fiber/，假資料：文件保留 IP、虛構序號與 MAC）。
以既有 fixture 為底（CORE-STK / aruba_vsf），依官方文件格式加入光模組與 CDP / LLDP 鄰居：
  FIBER-CORE（IOS-XE）Te1/0/1 ──CDP──  FIBER-ACC（IOS-XE）Te1/1/1：ACC Rx 低於 Low Warn、CORE Tx 正常 → 問題在光纖路徑
                     Te1/0/2 ←LLDP── FIBER-CX（AOS-CX）1/1/49：只有 CX 端回報鄰居（反向補上），CORE Rx 餘裕不足 3 dB
                     Te1/0/3 ──CDP──  FIBER-DIST（Log 未放入）：CORE Rx low alarm → 建議放入對端 Log
                     Gi1/0/1 ──CDP──  AP-2F-01（銅線 AP，沒有光模組）：只列對端，不算鏈路
修改情境後執行：python tests/make_fiber_fixtures.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from make_interface_fixtures import FX, cx_iface, ios_iface  # noqa: E402

OUT = os.path.join(FX, "fiber")

DOM_HEAD = """mA: milliamperes, dBm: decibels (milliwatts), NA or N/A: not applicable.
++ : high alarm, +  : high warning, -  : low warning, -- : low alarm.
A2D readouts (if they differ), are reported in parentheses.
The threshold values are calibrated.
"""


def ios_dom(ports):
    """ports：(port, tx, rx, rx 旗標)；門檻依 Cisco 226619 範例（Tx 2.0 / -1.0 / -7.3 / -11.3、Rx 2.0 / -1.0 / -9.9 / -13.9）。"""
    def table(title, unit, rows):
        return (f"\n                              High Alarm  High Warn  Low Warn   Low Alarm\n"
                f"           {title:<19}Threshold   Threshold  Threshold  Threshold\n"
                f"Port       ({unit}){' ' * (18 - len(unit))}({unit})      ({unit})     ({unit})     ({unit})\n"
                "---------  -----------------  ----------  ---------  ---------  ---------\n" + "".join(rows))
    temp = [f"{p:<12} 33.4               75.0        70.0        0.0       -5.0\n" for p, *_ in ports]
    tx = [f"{p:<12} {t:<18} 2.0        -1.0      -7.3      -11.3\n" for p, t, _, _ in ports]
    rx = [f"{p:<12} {f'{r} {flag}'.strip():<18} 2.0        -1.0      -9.9      -13.9\n" for p, _, r, flag in ports]
    return (DOM_HEAD + table("Temperature", "Celsius", temp) + table("Transmit Power", "dBm", tx)
            + table("Receive Power", "dBm", rx))


def cdp_entry(device, local, remote, platform="cisco C9300-48P"):
    return f"""-------------------------
Device ID: {device}
Entry address(es):
  IP address: 192.0.2.99
Platform: {platform},  Capabilities: Router Switch IGMP
Interface: {local},  Port ID (outgoing port): {remote}
Holdtime : 150 sec

Version :
Cisco IOS Software [Cupertino], Catalyst L3 Switch Software (CAT9K_IOSXE), Version 17.9.4, RELEASE SOFTWARE (fc5)

advertisement version: 2
"""


def lldp_entry(local, remote, name):
    return f"""------------------------------------------------
Local Intf: {local}
Chassis id: aabb.cc00.0f01
Port id: {remote}
Port Description: {remote}
System Name: {name}

System Description:
Cisco IOS Software [Cupertino], Catalyst L3 Switch Software (CAT9K_IOSXE), Version 17.9.4

Time remaining: 101 seconds
System Capabilities: B,R
Enabled Capabilities: B,R
Management Addresses:
    IP: 192.0.2.61
Auto Negotiation - not supported
Physical media capabilities - not advertised
Media Attachment Unit type - not advertised
Vlan ID: - not advertised

"""


def ios_status(rows):
    head = "Port         Name               Status       Vlan       Duplex  Speed Type \n"
    return head + "".join(f"{p:<12} {n:<18} connected    trunk        full {s:>6} {t}\n" for p, n, s, t in rows)


def ios_fiber_log(host, ip, serial_tag, ifaces, status, dom, cdp="", lldp=""):
    base = open(os.path.join(FX, "192.0.2.10@CORE-STK.log"), encoding="utf-8").read()
    base = base.replace("CORE-STK", host).replace("192.0.2.10", ip).replace("TST", serial_tag)
    base = base.replace("aa:bb:cc:00:0", f"aa:bb:cc:{serial_tag[-2:].lower()}:0")
    extra = (f"{host}#show interfaces\n{''.join(ifaces)}{host}#show interfaces status\n\n{status}\n"
             f"{host}#show interfaces transceiver detail\n{dom}\n")
    if cdp:
        extra += f"{host}#show cdp neighbors detail\n{cdp}\nTotal cdp entries displayed : {cdp.count('Device ID')}\n"
    if lldp:
        extra += (f"{host}#show lldp neighbors detail\n{lldp}\n"
                  f"Total entries displayed: {lldp.count('Local Intf')}\n")
    return base.replace(f"{host}#exit", extra + f"{host}#exit")


def core_log():
    ten = dict(duplex="Full-duplex, 10Gb/s")
    ifaces = [ios_iface("GigabitEthernet1/0/1", "up", "TO-AP-2F-01"),
              ios_iface("TenGigabitEthernet1/0/1", "up", "TO-FIBER-ACC", **ten),
              ios_iface("TenGigabitEthernet1/0/2", "up", "TO-FIBER-CX", **ten),
              ios_iface("TenGigabitEthernet1/0/3", "up", "TO-FIBER-DIST", **ten)]
    status = ios_status([("Gi1/0/1", "TO-AP-2F-01", "a-1000", "10/100/1000BaseTX"),
                         ("Te1/0/1", "TO-FIBER-ACC", "10G", "SFP-10GBase-LR"),
                         ("Te1/0/2", "TO-FIBER-CX", "10G", "SFP-10GBase-LR"),
                         ("Te1/0/3", "TO-FIBER-DIST", "10G", "SFP-10GBase-LR")])
    dom = ios_dom([("Te1/0/1", -2.4, -5.0, ""), ("Te1/0/2", -2.4, -8.0, ""), ("Te1/0/3", -2.3, -14.5, "--")])
    cdp = (cdp_entry("FIBER-ACC.example.com", "TenGigabitEthernet1/0/1", "TenGigabitEthernet1/1/1")
           + cdp_entry("FIBER-DIST", "TenGigabitEthernet1/0/3", "TenGigabitEthernet1/0/1")
           + cdp_entry("AP-2F-01", "GigabitEthernet1/0/1", "GigabitEthernet0", platform="cisco C9120AXI-B"))
    return ios_fiber_log("FIBER-CORE", "192.0.2.61", "FC1", ifaces, status, dom, cdp=cdp)


def acc_log():
    ifaces = [ios_iface("TenGigabitEthernet1/1/1", "up", "UPLINK-CORE", duplex="Full-duplex, 10Gb/s")]
    status = ios_status([("Te1/1/1", "UPLINK-CORE", "10G", "SFP-10GBase-LR")])
    dom = ios_dom([("Te1/1/1", -2.5, -10.9, "-")])
    lldp = lldp_entry("Te1/1/1", "Te1/0/1", "FIBER-CORE.example.com")
    return ios_fiber_log("FIBER-ACC", "192.0.2.62", "FA1", ifaces, status, dom, lldp=lldp)


CX_DOM_49 = """Transceiver in 1/1/49
   Interface Name     : 1/1/49
   Type               : SFP+LR
   Connector Type     : LC
   Wavelength         : 1310nm
   Diagnostic Support : DOM
   Status
      Temperature     : 38.50C
      Voltage         : 3.30V
      Tx Bias         : 32.10mA
      Rx Power        : 0.40mW, -4.00dBm
      Tx Power        : 0.50mW, -3.00dBm

      Recent Alarms   :

      Recent Errors   :
"""

# AOS-CX show lldp neighbor-info detail（官方範例格式：Port / Neighbor Chassis-Name / Neighbor Port-ID）
CX_LLDP = """LLDP Neighbor Information
=========================

Total Neighbor Entries          : 1
Total Neighbor Entries Deleted  : 0
Total Neighbor Entries Dropped  : 0
Total Neighbor Entries Aged-Out : 0

--------------------------------------------------------------------------------
Port                           : 1/1/49
Neighbor Entries               : 1
Neighbor Entries Deleted       : 0
Neighbor Entries Dropped       : 0
Neighbor Entries Aged-Out      : 0
Neighbor Chassis-Name          : FIBER-CORE
Neighbor Chassis-Description   : Cisco IOS Software [Cupertino], Catalyst L3 Switch Software
Neighbor Chassis-ID            : aa:bb:cc:00:0f:01
Neighbor Management-Address    : 192.0.2.61
Chassis Capabilities Available : Bridge, Router
Chassis Capabilities Enabled   : Bridge, Router
Neighbor Port-ID               : Te1/0/2
Neighbor Port-Desc             : TenGigabitEthernet1/0/2
Neighbor Port VLAN ID          :
TTL                            : 120
"""


def cx_log():
    base = open(os.path.join(FX, "aruba_vsf_show_tech.txt"), encoding="utf-8").read()
    base = base.replace("6300-VSF", "FIBER-CX").replace("SG00TEST01", "SG00FIBR01").replace("08:97:34:b0:0e",
                                                                                         "aa:bb:cc:00:1e")
    sec = lambda cmd: f"*********************************\nCommand : {cmd}\n*********************************\n"
    start = base.index(sec("show interface brief"))
    end = base.index(sec("show running-config"))
    return (base[:start] + sec("show interface") + cx_iface("1/1/49", desc="uplink-core", speed=10000) + "\n"
            + sec("show interface transceiver detail") + CX_DOM_49 + "\n"
            + sec("show lldp neighbor-info detail") + CX_LLDP + "\n" + base[end:])


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    for name, text in (("192.0.2.61@FIBER-CORE.log", core_log()), ("192.0.2.62@FIBER-ACC.log", acc_log()),
                       ("FIBER-CX_show_tech.txt", cx_log())):
        with open(os.path.join(OUT, name), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print("已產生", os.path.join(OUT, name))
