"""
產生介面健康檢查的合成 Log（tests/fixtures/interfaces/，假資料：文件保留 IP、虛構序號與 MAC）。
以既有 fixture 為底（CORE-STK / N9K-LEAF / aruba_vsf / C1300-ACCESS / FGT-HQ / WLC5520），
依各家官方文件的輸出格式加入介面指令，涵蓋每一條判斷規則：
  Cisco IOS / NX-OS : show interfaces、status、counters errors、Log 的 err-disable / link down
  Aruba AOS-CX      : show interface（10.14 新版 Statistics 表格 + 10.0x 舊版 Rx / Tx 格式）、brief
  Cisco C1300       : show interfaces status、show interfaces counters detailed、show errdisable interfaces
  FortiGate         : get system interface physical、diagnose hardware deviceinfo nic（「:」與「=」兩種格式）
  AireOS            : show port summary、show stats port summary / detailed <port>
修改情境後執行：python tests/make_interface_fixtures.py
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
Gi1/1/4                         notconnect   1            auto   auto SFP-10GBase-SR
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
              "putting Gi1/0/4 in err-disable state\n"
              "000191: Oct 23 11:05:00.000 TW: %PM-4-ERR_DISABLE: link-flap error detected on Gi2/0/1, "
              "putting Gi2/0/1 in err-disable state\n")
    base = base.replace("ACC-STK-IF#exit", flaps + errdis + "ACC-STK-IF#exit")
    extra = (f"ACC-STK-IF#show interfaces\n{show_int}ACC-STK-IF#show interfaces status\n\n{status}\n"
             f"ACC-STK-IF#show interfaces counters errors\n{errors}\n"
             "ACC-STK-IF#show interfaces status err-disabled\n\n"
             "Port         Name               Status       Reason               Err-disabled Vlans\n"
             "Gi1/0/4      MEETING-ROOM       err-disabled bpduguard\n\n"
             f"ACC-STK-IF#show interfaces transceiver detail\n{IOS_DOM}\n")
    return base.replace("ACC-STK-IF#exit", extra + "ACC-STK-IF#exit")


# Cisco IOS-XE show interfaces transceiver detail（格式依官方範例：值後旗標 + High Alarm / High Warn / Low Warn /
# Low Alarm 門檻）：Te1/1/1 已連線 Rx 低於警告下限 → 警告；Gi1/1/4 未連線 Rx 低告警 → 不判定
IOS_DOM = """mA: milliamperes, dBm: decibels (milliwatts), NA or N/A: not applicable.
++ : high alarm, +  : high warning, -  : low warning, -- : low alarm.
A2D readouts (if they differ), are reported in parentheses.
The threshold values are calibrated.

                              High Alarm  High Warn  Low Warn   Low Alarm
           Temperature        Threshold   Threshold  Threshold  Threshold
Port       (Celsius)          (Celsius)   (Celsius)  (Celsius)  (Celsius)
---------  -----------------  ----------  ---------  ---------  ---------
Te1/1/1      33.4               75.0        70.0        0.0       -5.0
Gi1/1/4      31.0               75.0        70.0        0.0       -5.0

                              High Alarm  High Warn  Low Warn   Low Alarm
           Optical            Threshold   Threshold  Threshold  Threshold
           Transmit Power     Threshold   Threshold  Threshold  Threshold
Port       (dBm)              (dBm)       (dBm)      (dBm)      (dBm)
---------  -----------------  ----------  ---------  ---------  ---------
Te1/1/1      -2.4                2.0        -1.0      -7.3      -11.3
Gi1/1/4      -2.6                2.0        -1.0      -7.3      -11.3

                              High Alarm  High Warn  Low Warn   Low Alarm
           Optical            Threshold   Threshold  Threshold  Threshold
           Receive Power      Threshold   Threshold  Threshold  Threshold
Port       (dBm)              (dBm)       (dBm)      (dBm)      (dBm)
---------  -----------------  ----------  ---------  ---------  ---------
Te1/1/1     -10.9 -              2.0        -1.0      -9.9      -13.9
Gi1/1/4     -40.0 --             2.0        -1.0      -9.9      -13.9
"""


def nx_dom(name, rx, flag=""):
    """NX-OS show interface transceiver details（門檻順序 Alarm High / Alarm Low / Warning High / Warning Low）。"""
    return f"""{name}
    transceiver is present
    type is 10Gbase-SR
    name is CISCO-FAKE
          SFP Detail Diagnostics Information (internal calibration)
  ----------------------------------------------------------------------------
                Current              Alarms                  Warnings
                Measurement     High        Low         High          Low
  ----------------------------------------------------------------------------
  Temperature   30.03 C        75.00 C     -5.00 C     70.00 C        0.00 C
  Voltage        3.29 V         3.63 V      2.97 V      3.46 V        3.13 V
  Current        6.51 mA       10.50 mA     2.50 mA    10.50 mA       2.50 mA
  Tx Power      -2.27 dBm       1.69 dBm  -11.30 dBm   -1.30 dBm     -7.30 dBm
  Rx Power     {rx:>6} dBm {flag:<2}  1.99 dBm  -13.97 dBm   -1.00 dBm     -9.91 dBm
  ----------------------------------------------------------------------------
  Note: ++ high-alarm; + high-warning; -- low-alarm; - low-warning

"""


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
    dom = nx_dom("Ethernet1/1", "-2.85") + nx_dom("Ethernet1/4", "-40.00", "--") + nx_dom("Ethernet1/5", "-14.45", "--")
    extra = (f"N9K-IF# show interface\n{show_int}N9K-IF# show interface status\n{status}\n"
             f"N9K-IF# show interface transceiver details\n{dom}")
    return base.replace("N9K-IF# exit", extra + "N9K-IF# exit")


# ── Aruba AOS-CX ────────────────────────────────────────────────────────────
CX_STATS = """ Statistics                         RX                   TX                Total
 ---------------- -------------------- -------------------- --------------------
 Packets                  {in_pkts:>12}         {out_pkts:>12}         {total:>12}
   Unicast                {in_pkts:>12}         {out_pkts:>12}         {total:>12}
   Multicast                         0                    0                    0
   Broadcast                         0                    0                    0
 Bytes                    {in_bytes:>12}         {out_bytes:>12}         {total_bytes:>12}
 Jumbos                              0                    0                    0
 Dropped                             0         {tx_drop:>12}         {tx_drop:>12}
 Filtered                            0                  n/a                    0
 Pause Frames                        0                    0                    0
 Errors                   {crc:>12}                    0         {crc:>12}
   CRC/FCS                {crc:>12}                  n/a         {crc:>12}
   Collision                       n/a                    0                    0
   Runts                             0                  n/a                    0
   Giants                            0                  n/a                    0
"""


def cx_iface(name, up=True, admin="up", info="", desc="", duplex="Full", speed=1000, transitions=1,
             in_pkts=1000000, out_pkts=2000000, crc=0, tx_drop=0, old_layout=False, collisions=0):
    lines = [f"Interface {name} is {'up' if up else 'down'}", f" Admin state is {admin}"]
    if info:
        lines.append(f" State information: {info}")
    lines += [f" Link state: {'up' if up else 'down'} for 2 days (since Sun Oct 18 05:30:22 UTC 2026)",
              f" Link transitions: {transitions}", f" Description: {desc}",
              f" Hardware: Ethernet, MAC Address: aa:bb:cc:00:20:{int(name.split('/')[-1]):02x}",
              " MTU 1500", f" {duplex}-duplex", " qos trust none",
              f" Speed {speed if up else 0} Mb/s", " Auto-negotiation is on", " Flow-control: off",
              " Error-control: off", " VLAN Mode: access", " Access VLAN: 10",
              " Rate collection interval: 300 seconds", ""]
    if old_layout:                                     # AOS-CX 10.0x 舊版格式
        lines += [" Rx", f"           {in_pkts} input packets         {in_pkts * 90} bytes",
                  "                0 input error                  0 dropped", "                0 CRC/FCS",
                  " Tx", f"           {out_pkts} output packets        {out_pkts * 90} bytes",
                  "                0 input error                  0 dropped", f"               {collisions} collision"]
    else:
        lines.append(CX_STATS.format(in_pkts=in_pkts, out_pkts=out_pkts, total=in_pkts + out_pkts,
                                     in_bytes=in_pkts * 900, out_bytes=out_pkts * 900,
                                     total_bytes=(in_pkts + out_pkts) * 900, tx_drop=tx_drop, crc=crc))
    return "\n".join(lines) + "\n"


# AOS-CX show interface transceiver detail（官方範例格式）：1/1/1 已連線 Recent Alarms 有 Rx power low warning → 警告；
# 1/1/2 未連線 Rx power low alarm → 不判定
CX_DOM = """Transceiver in 1/1/1
   Interface Name     : 1/1/1
   Type               : SFP+SR
   Connector Type     : LC
   Wavelength         : 850nm
   Diagnostic Support : DOM
   Status
      Temperature     : 41.20C
      Voltage         : 3.31V
      Tx Bias         : 7.90mA
      Rx Power        : 0.09mW, -10.46dBm
      Tx Power        : 0.56mW, -2.49dBm

      Recent Alarms   :
          Rx power low warning

      Recent Errors   :

Transceiver in 1/1/2
   Interface Name     : 1/1/2
   Type               : SFP+SR
   Status
      Temperature     : 39.00C
      Voltage         : 3.30V
      Tx Bias         : 7.80mA
      Rx Power        : 0.00mW, -inf
      Tx Power        : 0.56mW, -2.51dBm

      Recent Alarms   :
          Rx power low alarm

      Recent Errors   :
          Rx loss of signal
"""


def cx_log():
    base = open(os.path.join(FX, "aruba_vsf_show_tech.txt"), encoding="utf-8").read()
    base = base.replace("6300-VSF", "CX-ACC-IF")
    show_int = "".join([
        cx_iface("1/1/1", desc="uplink"),
        cx_iface("1/1/2", up=False, info="Waiting for link"),
        cx_iface("1/1/3", desc="TO-NVR", crc=800),
        cx_iface("1/1/4", desc="TO-PRINTER", duplex="Half", speed=100),
        cx_iface("1/1/5", up=False, info="Disabled by VSX", desc="TO-SERVER"),   # 官方文件範例的 State information
        cx_iface("1/1/6", desc="TO-OLD-PRINTER", old_layout=True, in_pkts=400000, out_pkts=500000, collisions=25),
        cx_iface("1/1/7", up=False, admin="down", info="Administratively down"),
        cx_iface("2/1/1", desc="uplink2", tx_drop=50000, transitions=37),
        "Interface vlan1 is up\n Admin state is up\n",
    ])
    brief = """Port           Native  Mode   Type           Enabled Status  Reason                  Speed   Description
--------------------------------------------------------------------------------------------------------
1/1/1          10      access 1GbT           yes     up                              1000    uplink
1/1/8          10      access 1GbT           yes     down    Waiting for link        --      --
"""
    sec = lambda cmd: f"*********************************\nCommand : {cmd}\n*********************************\n"
    start = base.index(sec("show interface brief"))
    end = base.index(sec("show running-config"))
    return (base[:start] + sec("show interface") + show_int + "\n" + sec("show interface brief") + brief + "\n"
            + sec("show interface transceiver detail") + CX_DOM + "\n" + base[end:])


# ── Cisco C1300 ─────────────────────────────────────────────────────────────
def c1300_counters(port, in_u, out_u, fcs=0, single=0, late=0, symbol=0):
    return f"""Port       InUcastPkts  InMcastPkts  InBcastPkts    InOctets
---------- ------------ ------------ ------------ ------------
{port:<10} {in_u:>12} {1000:>12} {200:>12} {in_u * 900:>12}
Port       OutUcastPkts OutMcastPkts OutBcastPkts  OutOctets
---------- ------------ ------------ ------------ ------------
{port:<10} {out_u:>12} {100:>12} {35:>12} {out_u * 900:>12}
FCS Errors: {fcs}
Single Collision Frames: {single}
Multiple Collision Frames: 0
SQE Test Errors: 0
Deferred Transmissions: 0
Late Collisions: {late}
Excessive Collisions: 0
Carrier Sense Errors: 0
Oversize Packets: 0
Internal MAC Rx Errors: 0
Symbol Errors: {symbol}
Received Pause Frames: 0
Transmitted Pause Frames: 0

"""


def c1300_log():
    base = open(os.path.join(FX, "C1300-ACCESS_show_tech.txt"), encoding="utf-8").read()
    base = base.replace("C1300-ACCESS", "C1300-IF").replace("192.0.2.30", "192.0.2.31")
    sec = lambda cmd: f"------------------ {cmd} ------------------\n\n"
    status = """                                        Flow  Link   Back     Mdix
Port   Type      Duplex  Speed Neg      ctrl  State  Pressure Mode
------ --------- ------  ----- -------- ----  ------ -------- --
gi1/0/1  1G-Copper  Full   1000  Enabled  Off   Up     Disabled On
gi1/0/2  1G-Copper  Half   100   Enabled  Off   Up     Disabled On
gi1/0/3  1G-Copper  Full   1000  Enabled  Off   Up     Disabled On
gi1/0/4  1G-Copper  --     --     --      --    Down   --       --
gi1/0/5  1G-Copper  Full   1000  Enabled  Off   Up     Disabled On
te1/0/1  10G-Fiber  --     --     --      --    Down   --       --
te1/0/2  10G-Fiber  Full   10000 Disabled Off   Up     Disabled Off

                                       Flow     Link
PO     Type      Duplex Speed  Neg     control  State
-----  -------   ------ -----  ------- ----     ------
Po1    1G        Full   10000  Disabled Off     Up
"""
    counters = "".join([c1300_counters("gi1/0/1", 500000, 600000),
                        c1300_counters("gi1/0/2", 80000, 90000, single=300),
                        c1300_counters("gi1/0/3", 600000, 700000, fcs=120),
                        c1300_counters("gi1/0/5", 900000, 800000, late=9)])
    errdis = """Interface                  Reason                        Time to recovery (sec)
------------          ------------------                 -------------
gi1/0/4                    port-security                        250
"""
    # show fiber-ports optical-transceiver（C1300 CLI Guide 格式，功率 mW，旗標 W = Warning）：
    # te1/0/2 已連線 Input Power 0.02 mW（-17 dBm）帶 W → 警告；te1/0/1 未連線 → 不判定
    optics = """   Port      Temp  Voltage Current Output  Input   LOS
             [C]   [Volt]  [mA]    Power   Power
                                   [mWatt] [mWatt]
----------- ------ ------- ------- ------- ------- ---
  gi1/0/1     Copper
  te1/0/1      30    3.31    6.80    0.55    0.00 E  Yes
  te1/0/2      29    3.33    6.50    0.53    0.02 W  No
 Temp         - Internally measured transceiver temperature
 N/A - Not Available, N/S - Not Supported, W - Warning, E - Error
"""
    extra = (sec("show interfaces status") + status + "\n" + sec("show interfaces counters detailed") + counters
             + sec("show errdisable interfaces") + errdis + "\n" + sec("show fiber-ports optical-transceiver")
             + optics + "\n")
    i = base.index(sec("show logging").rstrip("\n"))
    return base[:i] + extra + base[i:]


# ── FortiGate ───────────────────────────────────────────────────────────────
def fgt_phys(name, up=True, speed=1000, duplex="full"):
    sp = f"{speed}Mbps (Duplex: {duplex})" if up else "n/a"
    return (f"        ==[{name}]\n                mode: static\n                ip: 0.0.0.0 0.0.0.0\n"
            f"                ipv6: ::/0\n                status: {'up' if up else 'down'}\n"
            f"                speed: {sp}\n                FEC: none\n")


FGT_NIC_COLON = """Description     :FortiASIC NP6XLITE Adapter
Driver Name     :FortiASIC NP6XLITE Driver
Board           :FGT100F
Current_HWaddr   aa:bb:cc:00:30:{mac}
Permanent_HWaddr aa:bb:cc:00:30:{mac}
========== Link Status ==========
Admin           :up
netdev status   :up
autonego_setting:1
link_setting    :1
speed_setting   :1000
duplex_setting  :0
Speed           :1000
Duplex          :Full
link_status     :Up
============ Counters ===========
Rx_Packets      :{rx}
Tx_Packets      :{tx}
Rx_Bytes        :{rxb}
Tx_Bytes        :{txb}
Rx_Errors       :{crc}
Tx_Errors       :0
Rx_Dropped      :{drop}
Tx_Dropped      :0
Collisions      :0
Rx_CRC_Errors   :{crc}
Rx_Frame_Too_Longs:0
Tx_Window_Errors:0
"""

FGT_NIC_EQUAL = """Permanent_HWaddr aa:bb:cc:00:30:03
State up
Link up
Speed 100
Duplex half
Rx_Packets=400000
Tx_Packets=300000
Rx_Bytes=36000000
Tx_Bytes=27000000
Rx_Errors=0
Tx_Errors=0
Rx_Dropped=0
Tx_Dropped=0
Collisions=40
Rx_CRC_Errors=0
"""


# FortiGate get system interface transceiver（官方範例格式）：彙總表 x1 已連線 Rx 低警告 → 警告；
# x2 未連線 Rx -40 低告警 → 不判定，但單 port 表格的溫度高告警（++）→ 嚴重（溫度不論連線狀態都判定）
FGT_DOM = """Interface port1: SFP or QSFP transceiver is not detected.
Interface x1 - SFP/SFP+
  Vendor Name  :            FAKE-OPTICS
  Part No.     :            FAKE-SR
  Serial No.   :            FAKESN0001
Interface x2 - SFP/SFP+
  Vendor Name  :            FAKE-OPTICS
  Part No.     :            FAKE-SR
  Serial No.   :            FAKESN0002
             Optical      Optical      Optical
SFP/SFP+     Temperature  Voltage      Tx Bias      Tx Power     Rx Power
Interface    (Celsius)    (Volts)      (mA)         (dBm)        (dBm)
------------ ------------ ------------ ------------ ------------ ------------
x1           34.1         3.31         6.35         -1.9         -14.0 -
x2           78.2 ++      3.30         6.40         -2.0         -40.0 --
  ++ : high alarm, + : high warning, - : low warning, -- : low alarm, ? : suspect.
FGT-IF # get system interface transceiver x2
Interface x2 - SFP/SFP+/SFP28, 10GBASE-SR
  Measurement  Unit         Value        High Alarm   High Warning Low Warning  Low Alarm
  ------------ ------------ ------------ ------------ ------------ ------------ ------------
  Temperature  (Celsius)     78.2 ++      75.0         70.0          0.0         -5.0
  Rx Power     (dBm)         -40.0 --      3.0         -1.0         -9.9        -15.0
  ++ : high alarm, + : high warning, - : low warning, -- : low alarm, ? : suspect.
"""


def fgt_log():
    base = open(os.path.join(FX, "10.1.1.1@FGT-HQ-primary.log"), encoding="utf-8").read()
    base = base.replace("FGT-HQ", "FGT-IF")
    phys = "== [onboard]\n" + "".join([fgt_phys("port1"), fgt_phys("port2"), fgt_phys("port3", speed=100,
                                                                                     duplex="half"),
                                       fgt_phys("port4", up=False), fgt_phys("wan1"),
                                       fgt_phys("x1", speed=10000), fgt_phys("x2", up=False)])
    nic = lambda port, body: f"FGT-IF # diagnose hardware deviceinfo nic {port}\n{body}\n"
    extra = (f"FGT-IF # get system interface physical\n{phys}\n"
             + nic("port2", FGT_NIC_COLON.format(mac="02", rx=1000000, tx=2000000, rxb=900000000,
                                                 txb=1800000000, crc=3000, drop=0))
             + "FGT-IF # diag hard dev nic port3\n" + FGT_NIC_EQUAL + "\n"
             + nic("wan1", FGT_NIC_COLON.format(mac="05", rx=5000000, tx=4000000, rxb=4500000000,
                                                txb=3600000000, crc=0, drop=500)))
    extra += "FGT-IF # get system interface transceiver\n" + FGT_DOM + "\n"
    return base.replace("FGT-IF # exit", extra + "FGT-IF # exit")


# ── AireOS WLC ──────────────────────────────────────────────────────────────
def aireos_port_summary():
    widths = [2, 7, 4, 7, 10, 10, 6, 7, 7, 10]
    row = lambda *v: " ".join(f"{x:<{w}}" for x, w in zip(v, widths)).rstrip()
    lines = ["", row("", "", "STP", "Admin", "Physical", "Physical", "Link", "Link", "", ""),
             row("Pr", "Type", "Stat", "Mode", "Mode", "Status", "Status", "Trap", "POE", "SFPType"),
             " ".join("-" * w for w in widths),
             row("1", "Normal", "Forw", "Enable", "Auto", "10000 Full", "Up", "Enable", "N/A", "10GBase-SR"),
             row("2", "Normal", "Forw", "Enable", "Auto", "10000 Full", "Up", "Enable", "N/A", "10GBase-SR"),
             row("3", "Normal", "Disa", "Enable", "Auto", "Auto", "Down", "Enable", "N/A", "NotPresent"),
             row("4", "Normal", "Forw", "Enable", "100 Half", "100 Half", "Up", "Enable", "N/A", "NotPresent")]
    return "\n".join(lines) + "\n"


def aireos_stats_summary(rx_ok, rx_err, tx_ok):
    return (f"Packets Received Without Error................. {rx_ok}\n"
            f"Packets Received With Error.................... {rx_err}\n"
            "Broadcast Packets Received..................... 5000\n"
            f"Packets Transmitted Without Error.............. {tx_ok}\n"
            "Transmit Packets Errors........................ 0\n"
            "Collisions Frames.............................. 0\n"
            "Time Since Counters Last Cleared............... 2 day 11 hr 16 min 23 sec\n")


AIREOS_DETAILED = """
 PACKETS RECEIVED WITH MAC ERRORS
     Jabbers   :0               Undersize :5               Alignment :0
     FCS Errors:900             Overruns  :0

 TRANSMIT ERRORS
     Underrun Error........................... 0

 Single Coll Frames  :0              Multiple Coll Frames:0
 Excessive Coll Frame:0              Port Membership     :0
"""


def aireos_log():
    base = open(os.path.join(FX, "192.0.2.50@WLC5520.log"), encoding="utf-8").read()
    base = base.replace("WLC5520", "WLC-IF").replace("192.0.2.50", "192.0.2.51")
    p = "(WLC-IF) >"
    extra = (f"{p}show port summary\n{aireos_port_summary()}\n"
             f"{p}show stats port summary 1\n\n{aireos_stats_summary(3000000, 0, 4000000)}\n"
             f"{p}show stats port summary 2\n\n{aireos_stats_summary(1000000, 905, 2000000)}\n"
             f"{p}show stats port detailed 2\n{AIREOS_DETAILED}\n")
    return base.replace(f"{p}logout", extra + f"{p}logout")


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    for name, text in (("192.0.2.30@ACC-STK-IF.log", ios_log()), ("198.51.100.40@N9K-IF.log", nx_log()),
                       ("CX-ACC-IF_show_tech.txt", cx_log()), ("C1300-IF_show_tech.txt", c1300_log()),
                       ("10.1.1.9@FGT-IF.log", fgt_log()), ("192.0.2.51@WLC-IF.log", aireos_log())):
        with open(os.path.join(OUT, name), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print("已產生", os.path.join(OUT, name))
