"""
產生介面健康檢查的合成 Log（tests/fixtures/interfaces/，假資料：文件保留 IP、虛構序號與 MAC）。
以既有的 CORE-STK（C9300 Stack）與 N9K-LEAF fixture 為底，加入 show interfaces 等指令輸出，
涵蓋每一條判斷規則。修改情境後執行：python tests/make_interface_fixtures.py
"""
import os

ROOT = os.path.dirname(os.path.abspath(__file__))
FX = os.path.join(ROOT, "fixtures")
OUT = os.path.join(FX, "interfaces")

IOS_TAIL = """  Last clearing of "show interface" counters never
  Input queue: 0/2000/0/0 (size/max/drops/flushes); Total output drops: {drops}
  Queueing strategy: fifo
  Output queue: 0/40 (size/max)
  5 minute input rate 1000 bits/sec, 1 packets/sec
  5 minute output rate 2000 bits/sec, 2 packets/sec
     {in_pkts} packets input, {in_bytes} bytes, {no_buffer} no buffer
     Received 1234 broadcasts (1000 multicasts)
     {runts} runts, {giants} giants, 0 throttles 
     {in_errors} input errors, {crc} CRC, 0 frame, {overrun} overrun, {ignored} ignored
     0 watchdog, 1000 multicast, 0 pause input
     0 input packets with dribble condition detected
     {out_pkts} packets output, {out_bytes} bytes, 0 underruns
     Output 0 broadcasts (0 multicasts)
     {out_errors} output errors, {collisions} collisions, 1 interface resets
     0 unknown protocol drops
     0 babbles, {late} late collision, 0 deferred
     0 lost carrier, 0 no carrier, 0 pause output
     0 output buffer failures, 0 output buffers swapped out
"""


def ios_iface(name, state, desc="", duplex="Full-duplex, 1000Mb/s", mac="aabb.cc00.0000", **kw):
    c = dict(drops=0, in_pkts=1000000, in_bytes=900000000, no_buffer=0, runts=0, giants=0, in_errors=0,
             crc=0, overrun=0, ignored=0, out_pkts=2000000, out_bytes=1800000000, out_errors=0,
             collisions=0, late=0)
    c.update(kw)
    head = {"up": "is up, line protocol is up (connected)",
            "notconnect": "is down, line protocol is down (notconnect)",
            "err-disabled": "is down, line protocol is down (err-disabled)",
            "disabled": "is administratively down, line protocol is down (disabled)"}[state]
    lines = [f"{name} {head} ", f"  Hardware is Gigabit Ethernet, address is {mac} (bia {mac})"]
    if desc:
        lines.append(f"  Description: {desc}")
    lines += ["  MTU 1500 bytes, BW 1000000 Kbit/sec, DLY 10 usec, ",
              "     reliability 255/255, txload 1/255, rxload 1/255",
              "  Encapsulation ARPA, loopback not set", "  Keepalive set (10 sec)",
              f"  {duplex}, media type is 10/100/1000BaseTX",
              "  input flow-control is on, output flow-control is unsupported ",
              "  ARP type: ARPA, ARP Timeout 04:00:00", "  Last input never, output 00:00:01, output hang never"]
    return "\n".join(lines) + "\n" + IOS_TAIL.format(**c)


def ios_log():
    base = open(os.path.join(FX, "192.0.2.10@CORE-STK.log"), encoding="utf-8").read()
    base = base.replace("CORE-STK", "ACC-STK-IF").replace("192.0.2.10", "192.0.2.30")
    show_int = "".join([
        "Vlan1 is up, line protocol is up \n  Hardware is Ethernet SVI, address is aabb.cc00.0001\n"
        "  Internet address is 192.0.2.30/24\n     0 input errors, 99 CRC, 0 frame, 0 overrun, 0 ignored\n",
        ios_iface("GigabitEthernet1/0/1", "up", "TO-PC-101", in_pkts=50000000),
        ios_iface("GigabitEthernet1/0/2", "up", "TO-PRINTER-3F", duplex="Half-duplex, 100Mb/s",
                  collisions=1500, late=412),
        ios_iface("GigabitEthernet1/0/3", "up", "TO-AP-2F", collisions=37),
        ios_iface("GigabitEthernet1/0/4", "err-disabled", "MEETING-ROOM", duplex="Auto-duplex, Auto-speed"),
        ios_iface("GigabitEthernet1/0/5", "up", "TO-NVR", in_pkts=50000000, crc=20, in_errors=20),
        ios_iface("GigabitEthernet1/0/6", "up", "TO-IPCAM-B1", crc=5000, in_errors=5000),
        ios_iface("GigabitEthernet1/0/7", "notconnect", duplex="Auto-duplex, Auto-speed"),
        ios_iface("GigabitEthernet1/0/8", "disabled", "UNUSED", duplex="Auto-duplex, Auto-speed"),
        ios_iface("TenGigabitEthernet1/1/1", "up", "UPLINK-CORE", duplex="Full-duplex, 10Gb/s",
                  drops=30000000, out_bytes=1000000000),
        ios_iface("GigabitEthernet2/0/1", "up", "TO-SERVER-9"),
        ios_iface("GigabitEthernet2/0/2", "up", "TO-POS-01", giants=5, in_errors=5),
        ios_iface("GigabitEthernet2/0/3", "up", "TO-STORAGE", overrun=120, ignored=30, in_errors=150),
        "Port-channel1 is up, line protocol is up (connected) \n     0 input errors, 7 CRC, 0 frame\n",
    ])
    status = """Port         Name               Status       Vlan       Duplex  Speed Type 
Gi1/0/1      TO-PC-101          connected    10         a-full a-1000 10/100/1000BaseTX
Gi1/0/2      TO-PRINTER-3F      connected    10         a-half  a-100 10/100/1000BaseTX
Gi1/0/3      TO-AP-2F           connected    trunk      a-full a-1000 10/100/1000BaseTX
Gi1/0/4      MEETING-ROOM       err-disabled 10           auto   auto 10/100/1000BaseTX
Gi1/0/5      TO-NVR             connected    20         a-full a-1000 10/100/1000BaseTX
Gi1/0/6      TO-IPCAM-B1        connected    20         a-full a-1000 10/100/1000BaseTX
Gi1/0/7                         notconnect   1            auto   auto 10/100/1000BaseTX
Gi1/0/8      UNUSED             disabled     1            auto   auto 10/100/1000BaseTX
Te1/1/1      UPLINK-CORE        connected    trunk        full    10G SFP-10GBase-SR
Gi2/0/1      TO-SERVER-9        connected    30         a-full a-1000 10/100/1000BaseTX
Gi2/0/2      TO-POS-01          connected    40         a-full a-1000 10/100/1000BaseTX
Gi2/0/3      TO-STORAGE         connected    30         a-full a-1000 10/100/1000BaseTX
Po1          UPLINK-PO          connected    trunk      a-full a-1000 
"""
    errors = """
Port        Align-Err     FCS-Err    Xmit-Err     Rcv-Err  UnderSize  OutDiscards
Gi1/0/1             0           0           0           0          0            0
Gi1/0/5             0          20           0           0          0            0
Gi1/0/6             3        5000           0           0          0            0

Port      Single-Col  Multi-Col   Late-Col  Excess-Col  Carri-Sen      Runts     Giants
Gi1/0/1            0          0          0           0          0          0          0
Gi1/0/2         1200        300        412           0         88          0          0
Gi1/0/3           30          7          0           0          0          0          0
"""
    flaps = "".join(f"0002{i:02d}: Oct 23 0{i % 10}:1{i % 6}:00.000 TW: %LINK-3-UPDOWN: Interface "
                    f"GigabitEthernet2/0/1, changed state to down\n" for i in range(12))
    errdis = ("000190: Oct 23 11:00:00.000 TW: %PM-4-ERR_DISABLE: bpduguard error detected on Gi1/0/4, "
              "putting Gi1/0/4 in err-disable state\n")
    base = base.replace("ACC-STK-IF#exit", flaps + errdis + "ACC-STK-IF#exit")
    extra = (f"ACC-STK-IF#show interfaces\n{show_int}ACC-STK-IF#show interfaces status\n\n{status}\n"
             f"ACC-STK-IF#show interfaces counters errors\n{errors}\n"
             "ACC-STK-IF#show interfaces status err-disabled\n\n"
             "Port         Name               Status       Reason               Err-disabled Vlans\n"
             "Gi1/0/4      MEETING-ROOM       err-disabled bpduguard\n\n")
    return base.replace("ACC-STK-IF#exit", extra + "ACC-STK-IF#exit")


def nx_iface(name, head, desc="--", duplex="full-duplex, 10 Gb/s", crc=0, stomped=None, in_pkts=10000000,
             out_pkts=100000, discard=0, collisions=0):
    lines = [f"{name} is {head}", "admin state is up, Dedicated Interface",
             "  Hardware: 100/1000/10000/25000 Ethernet, address: aabb.cc00.1100 (bia aabb.cc00.1100)"]
    if desc != "--":
        lines.append(f"  Description: {desc}")
    lines += ["  MTU 9216 bytes, BW 10000000 Kbit , DLY 10 usec", f"  {duplex}, media type is 10G",
              "  Last link flapped 04:09:21", '  Last clearing of "show interface" counters never',
              "  1 interface resets", "  RX",
              "    8 unicast packets  253 multicast packets  2 broadcast packets",
              f"    {in_pkts} input packets  {in_pkts * 1000} bytes",
              "    0 jumbo packets  0 storm suppression bytes",
              f"    0 runts  0 giants  {crc} CRC  0 no buffer",
              f"    {crc} input error  0 short frame  0 overrun   0 underrun  0 ignored",
              "    0 watchdog  0 bad etype drop  0 bad proto drop  0 if down drop",
              "    0 input with dribble  0 input discard", "    0 Rx pause"]
    if stomped is not None:
        lines.append(f"    {stomped} Stomped CRC")
    lines += ["  TX", "    90 unicast packets  10 multicast packets  0 broadcast packets",
              f"    {out_pkts} output packets  {out_pkts * 800} bytes", "    0 jumbo packets",
              f"    0 output error  {collisions} collision  0 deferred  0 late collision",
              f"    0 lost carrier  0 no carrier  0 babble  {discard} output discard", "    0 Tx pause", ""]
    return "\n".join(lines) + "\n"


def nx_log():
    base = open(os.path.join(FX, "198.51.100.20@N9K-LEAF.log"), encoding="utf-8").read()
    base = base.replace("N9K-LEAF", "N9K-IF").replace("198.51.100.20", "198.51.100.40")
    show_int = "".join([
        "mgmt0 is up\nadmin state is up,\n  full-duplex, 1000 Mb/s\n"
        '  Last clearing of "show interface" counters never\n  RX\n    500 input packets  50000 bytes\n',
        nx_iface("Ethernet1/1", "up", "TO-SPINE-01", crc=1832, stomped=1832),
        nx_iface("Ethernet1/2", "up", "TO-SPINE-02", crc=92113, stomped=0),
        nx_iface("Ethernet1/3", "down (errDisabled)", "TO-FW"),
        nx_iface("Ethernet1/4", "down (Link not connected)", duplex="auto-duplex, auto-speed"),
        nx_iface("Ethernet1/5", "up", "TO-HOST-5", discard=2000),
    ])
    status = """
--------------------------------------------------------------------------------
Port          Name               Status    Vlan      Duplex  Speed   Type
--------------------------------------------------------------------------------
mgmt0         --                 connected routed    full    1000    --
Eth1/1        TO-SPINE-01        connected trunk     full    10G     10Gbase-SR
Eth1/2        TO-SPINE-02        connected trunk     full    10G     10Gbase-SR
Eth1/3        TO-FW              errDisabl 1         auto    auto    10Gbase-SR
Eth1/4        --                 notconnec 1         auto    auto    10Gbase-SR
Eth1/5        TO-HOST-5          connected 100       full    10G     10Gbase-SR
"""
    flaps = "".join(f"2026 Oct 23 0{i}:00:00 N9K-IF %ETHPORT-5-IF_DOWN_LINK_FAILURE: Interface Ethernet1/2 "
                    f"is down (Link failure)\n" for i in range(4))
    base = base.replace("N9K-IF# exit", flaps + "N9K-IF# exit")
    extra = f"N9K-IF# show interface\n{show_int}N9K-IF# show interface status\n{status}\n"
    return base.replace("N9K-IF# exit", extra + "N9K-IF# exit")


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    for name, text in (("192.0.2.30@ACC-STK-IF.log", ios_log()), ("198.51.100.40@N9K-IF.log", nx_log())):
        with open(os.path.join(OUT, name), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print("已產生", os.path.join(OUT, name))
