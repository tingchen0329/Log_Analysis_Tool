"""
產生「Spine-Leaf + vPC + Port-channel」的合成 Log（假資料：文件保留 IP、虛構序號與 MAC）。

  python tests/make_topology_vpc_fixtures.py                 → tests/fixtures/topology_vpc/（6 台）與 topology_ha/（4 台），單元測試用
  python tests/make_topology_vpc_fixtures.py --large <資料夾>  → 約 70 台的大型環境（檢查版面可讀性用，不提交）

小型情境（指令輸出依 Cisco NX-OS / IOS-XE 官方格式）：
  VPC-SPINE-1 ── VPC-LEAF-1 ══ peer-link Po1 ══ VPC-LEAF-2（vPC Domain 10）
                    ├─ vPC 11 ─┴── VPC-ACC-1（Po1 LACP ×2）：AP ×2（Cisco 預設名稱）、同廠牌 MAC 的電腦 ×3
                    ├─ vPC 12 ─┴── VPC-ACC-2（Po1 其中一條 suspended）
                    └── VPC-ACC-3（單一上行，沒有 Port-channel）── VMware 主機 ×1
HA 情境：
  HA-SW-1 ── HA-FW-A（有 Log，get system ha status 列出 HA-FW-B）      ── HA-WLC（C9800 HA SSO）
  HA-SW-2 ── HA-FW-B（未收 Log，LLDP 得知）                          ── HA-WLC-stby（備機送的 CDP，和 HA-WLC 是同一套）
"""
import argparse
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from make_interface_fixtures import FX  # noqa: E402
from make_topology_fixtures import cdp, lldp  # noqa: E402

OUT, OUT_HA = os.path.join(FX, "topology_vpc"), os.path.join(FX, "topology_ha")
LONG = {"Eth": "Ethernet", "Te": "TenGigabitEthernet", "Gi": "GigabitEthernet", "Twe": "TwentyFiveGigE"}


def long_name(port):
    head = port.rstrip("0123456789/.")
    return LONG.get(head, head) + port[len(head):]


def lldp_mac(local, mac, nxos=False):
    """只有 MAC 的 LLDP 鄰居（電腦網卡自己送的 LLDP：沒有 System Name / Description）。"""
    if nxos:
        return (f"Chassis id: {mac}\nPort id: {mac}\nLocal Port id: {local}\nPort Description: null\nSystem Name: null\n"
                "System Description: null\nTime remaining: 3500 seconds\nSystem Capabilities: null\n"
                "Enabled Capabilities: null\nManagement Address: null\nVlan ID: not advertised\n\n")
    return (f"------------------------------------------------\nLocal Intf: {local}\nChassis id: {mac}\nPort id: {mac}\n"
            "Port Description - not advertised\nSystem Name - not advertised\nSystem Description - not advertised\n\n"
            "Time remaining: 3500 seconds\nSystem Capabilities - not advertised\nEnabled Capabilities - not advertised\n"
            "Management Addresses - not advertised\n\n")


def fixture(name: str) -> str:
    with open(os.path.join(FX, name), encoding="utf-8") as f:
        return f.read()


class Net:
    """設備、連線、Port-channel → 每台一份 Log。"""

    def __init__(self):
        self.dev = {}
        self.links = []
        self.lags = defaultdict(dict)           # host → {Po 編號: dict(ports, proto, flags, vpc, peer)}
        self.extra = defaultdict(str)           # host → 額外的 CDP / LLDP 鄰居（AP、電話、終端）
        self.vpc = {}                           # host → dict(domain, role, peer_ip, my_ip)
        self.cfg = defaultdict(str)             # host → 額外的 running-config
        self.other = {}                         # 未收 Log 的設備：host → (platform, caps, ip)

    def add(self, host, kind, model, ip, units=1, ha=""):
        self.dev[host] = dict(kind=kind, model=model, ip=ip, units=units, n=len(self.dev) + 1, ha=ha)

    def link(self, a, pa, b, pb):
        self.links.append((a, pa, b, pb))

    def lag(self, host, po, ports, proto="LACP", flags=None, vpc=None, peer=False):
        self.lags[host][po] = dict(ports=ports, proto=proto, flags=flags or {}, vpc=vpc, peer=peer)

    def pair(self, a, b, domain):
        for me, other, role in ((a, b, "primary"), (b, a, "secondary")):
            self.vpc[me] = dict(domain=domain, role=role, peer_ip=self.dev[other]["ip"], my_ip=self.dev[me]["ip"])

    def cdp_of(self, host):
        out = []
        for a, pa, b, pb in self.links:
            for me, mp, peer, pp in ((a, pa, b, pb), (b, pb, a, pa)):
                if me != host:
                    continue
                d = self.dev.get(peer)
                plat, caps, ip = (d["model"], "Router Switch IGMP", d["ip"]) if d else self.other[peer][:3]
                if plat.startswith("FortiGate"):                  # FortiGate 只送 LLDP
                    continue
                name = f"{peer}(FDO{d['n']:05d}TV)" if d and d["kind"] == "nxos" else peer
                out.append(cdp(name, long_name(mp), long_name(pp), platform=plat, caps=caps, ip=ip))
        return "".join(out)

    def lldp_of(self, host, nxos):
        """對端是 FortiGate / Juniper 這類只送 LLDP 的設備。"""
        out = ""
        for a, pa, b, pb in self.links:
            for me, mp, peer, pp in ((a, pa, b, pb), (b, pb, a, pa)):
                d = self.dev.get(peer)
                plat, ip = (d["model"], d["ip"]) if d else (self.other.get(peer, ("", "", ""))[0], self.other.get(peer, ("", "", ""))[2])
                if me != host or not plat.startswith("FortiGate"):
                    continue
                desc = f"{plat} v7.4.12,build2902,260101 (GA.M)"
                if nxos:
                    out += (f"Chassis id: aabb.cc0f.00{len(peer):02x}\nPort id: {pp}\nLocal Port id: {mp}\nPort Description: {pp}\n"
                            f"System Name: {peer}\nSystem Description: {desc}\nTime remaining: 100 seconds\nSystem Capabilities: B, R\n"
                            f"Enabled Capabilities: R\nManagement Address: {ip}\nVlan ID: not advertised\n\n")
                else:
                    out += lldp(mp, pp, peer, chassis=f"aabb.cc0f.00{len(peer):02x}", caps="R", ip=ip, desc=desc)
        return out

    def log(self, host):
        return {"nxos": self._nxos, "ios": self._ios, "fgt": self._fgt, "wlc": self._wlc}[self.dev[host]["kind"]](host)

    def _fgt(self, host):
        """FortiGate：ha = 對端 Hostname（get system ha status 有成員名單）；空字串 = Log 沒有任何 HA 資料。"""
        d = self.dev[host]
        t = fixture("10.1.1.1@FGT-HQ-primary.log")
        t = t.replace("Secondary   : FGT-HQ ", f"Secondary   : {d['ha']} ") if d["ha"] else t
        t = t.replace("FGT-HQ", host).replace("FGT-HA", "DEMO-HA").replace("10.1.1.1", d["ip"])
        t = t.replace("FG100FTK1900000", f"FG100FTK{d['n']:02d}0000").replace("FortiGate-100F", d["model"])
        if not d["ha"]:
            i, j = t.index(f"{host} # get system ha status"), t.index(f"{host} # execute sensor list")
            t = "\n".join(ln for ln in (t[:i] + t[j:]).split("\n") if "HA mode" not in ln and "Cluster" not in ln)
        cfg = "".join(f'    edit "LAG{po}"\n        set vdom "root"\n        set type aggregate\n        set member {" ".join(chr(34) + p + chr(34) for p in g["ports"])}\n    next\n'
                      for po, g in self.lags[host].items())
        return t.replace("config system interface\n", "config system interface\n" + cfg, 1)

    def _wlc(self, host):
        d = self.dev[host]
        t = fixture("10.0.0.10@WLC-HA.log")
        t = t.replace("WLC-HA", host).replace("10.0.0.1", d["ip"] + "0" if len(d["ip"].split(".")[3]) < 2 else "203.0.113.1")
        t = t.replace("FCLTEST000", f"FCL{d['n']:03d}TV0").replace("AA:BB:CC:00:00:0", f"AA:BB:CC:0E:{d['n']:02X}:0")
        t = t.replace("aabb.cc00.000", f"aabb.cc0e.{d['n']:02x}0").replace("C9800-L-C-K9", d["model"])
        return t.replace(f"{host}#exit", f"{host}#show cdp neighbors detail\n{self.cdp_of(host)}\n{host}#exit")

    def _config(self, host, nxos):
        txt = ""
        v = self.vpc.get(host)
        if v:
            txt += (f"vpc domain {v['domain']}\n  peer-switch\n  peer-keepalive destination {v['peer_ip']} source {v['my_ip']}\n"
                    "  peer-gateway\n")
        for po, g in self.lags[host].items():
            txt += f"interface {'port-channel' if nxos else 'Port-channel'}{po}\n switchport mode trunk\n"
            txt += " vpc peer-link\n" if g["peer"] else f" vpc {g['vpc']}\n" if g["vpc"] else ""
            for p in g["ports"]:
                txt += f"interface {long_name(p)}\n switchport mode trunk\n channel-group {po} mode " \
                       f"{'active' if g['proto'] == 'LACP' else 'on'}\n"
        return txt + self.cfg[host]

    def keepalive(self, a, pa, b, pb, ips):
        """兩台 vPC 之間專用的 keepalive 線（獨立 VRF、不在 peer-link 裡）。"""
        self.link(a, pa, b, pb)
        for me, port, mine, other in ((a, pa, ips[0], ips[1]), (b, pb, ips[1], ips[0])):
            self.vpc[me].update(peer_ip=other, my_ip=mine)
            self.cfg[me] += f"interface {long_name(port)}\n no switchport\n vrf member KEEPALIVE\n ip address {mine}/30\n"

    def _nxos(self, host):
        d = self.dev[host]
        t = fixture("198.51.100.20@N9K-LEAF.log")
        t = t.replace("N9K-LEAF", host).replace("198.51.100.20", d["ip"]).replace("FDO00000TST", f"FDO{d['n']:05d}TV")
        t = t.replace("aa:bb:cc:00:20:01", f"aa:bb:cc:01:{d['n']:02x}:01").replace("C93180YC-FX", d["model"].replace("N9K-", ""))
        if host not in self.vpc:
            i, j = t.index(f"{host}# show vpc role"), t.index(f"{host}# show running-config")
            t = t[:i] + t[j:]
        rows = ""
        for po, g in self.lags[host].items():
            mem = [f"{p}({g['flags'].get(p, 'P')})" for p in g["ports"]]
            for k in range(0, len(mem), 3):
                head = f"{po:<6}{'Po%s(SU)' % po:<12}Eth      {'LACP' if g['proto'] == 'LACP' else 'NONE':<10}" if k == 0 else " " * 37
                rows += head + "    ".join(mem[k:k + 3]) + "\n"
        extra = ""
        if rows:
            extra += (f"{host}# show port-channel summary\nFlags:  D - Down        P - Up in port-channel (members)\n"
                      "        I - Individual  H - Hot-standby (LACP only)\n        s - Suspended   r - Module-removed\n"
                      "        S - Switched    R - Routed\n        U - Up (port-channel)\n" + "-" * 80 +
                      "\nGroup Port-       Type     Protocol  Member Ports\n      Channel\n" + "-" * 80 + f"\n{rows}\n")
        v = self.vpc.get(host)
        if v:
            peer = next((po for po, g in self.lags[host].items() if g["peer"]), 1)
            extra += (f"{host}# show vpc\nLegend:\n                (*) - local vPC is down, forwarding via vPC peer-link\n\n"
                      f"vPC domain id                     : {v['domain']}\nPeer status                       : peer adjacency formed ok\n"
                      "vPC keep-alive status             : peer is alive\nConfiguration consistency status  : success\n"
                      f"vPC role                          : {v['role']}\nPeer Gateway                      : Enabled\n\n"
                      "vPC Peer-link status\n" + "-" * 69 + "\nid    Port   Status Active vlans\n--    ----   ------ " + "-" * 49 +
                      f"\n1     Po{peer}    up     1,10,20\n\nvPC status\n" + "-" * 76 +
                      "\nId    Port          Status Consistency Reason                Active vlans\n"
                      "--    ------------  ------ ----------- ------                ---------------\n")
            for po, g in self.lags[host].items():
                if g["vpc"]:
                    extra += f"{g['vpc']:<6}Po{po:<12}up     success     success               1,10,20\n"
            extra += "\n"
        nb = self.cdp_of(host)
        if nb:
            extra += f"{host}# show cdp neighbors detail\n{nb}\n"
        ld = self.lldp_of(host, True) + self.extra[host]
        if ld:
            extra += f"{host}# show lldp neighbors detail\nCapability codes:\n  (R) Router, (B) Bridge\n{ld}\n"
        t = t.replace(f"{host}# show logging", self._config(host, True) + "\n" + extra + f"{host}# show logging")
        return t

    def _ios(self, host):
        d = self.dev[host]
        t = fixture("192.0.2.10@CORE-STK.log")
        t = t.replace("CORE-STK", host).replace("192.0.2.10", d["ip"]).replace("FOC0000TST", f"FOC{d['n']:04d}TV")
        t = t.replace("aa:bb:cc:00:0", f"aa:bb:cc:{d['n']:02x}:0").replace("C9300-48P", d["model"]).replace("C9300-24P", d["model"])
        if d["units"] < 3:                       # 合成 Stack 台數：刪掉多的成員
            t = trim_stack(t, d["units"])
        rows = ""
        for po, g in self.lags[host].items():
            mem = [f"{p}({g['flags'].get(p, 'P')})" for p in g["ports"]]
            for k in range(0, len(mem), 3):
                head = f"{po:<7}{'Po%s(SU)' % po:<16}{'LACP' if g['proto'] == 'LACP' else '  -':<12}" if k == 0 else " " * 35
                rows += head + "    ".join(mem[k:k + 3]) + "\n"
        extra = ""
        if rows:
            extra += (f"{host}#show etherchannel summary\nFlags:  D - down        P - bundled in port-channel\n"
                      "        I - stand-alone s - suspended\n        H - Hot-standby (LACP only)\n        R - Layer3      S - Layer2\n"
                      f"        U - in use      f - failed to allocate aggregator\n\nNumber of channel-groups in use: {len(self.lags[host])}\n"
                      f"Number of aggregators:           {len(self.lags[host])}\n\nGroup  Port-channel  Protocol    Ports\n"
                      f"------+-------------+-----------+{'-' * 47}\n{rows}\n")
        nb = self.cdp_of(host)
        cdp_extra, _, lldp_extra = self.extra[host].partition("@@LLDP@@")
        lldp_extra = self.lldp_of(host, False) + lldp_extra
        extra += f"{host}#show cdp neighbors detail\n{nb}{cdp_extra}\n"
        if lldp_extra:
            extra += f"{host}#show lldp neighbors detail\n{lldp_extra}\n"
        t = t.replace(f"{host}#show logging", self._config(host, False) + f"{host}#show logging", 1)
        return t.replace(f"{host}#exit", extra + f"{host}#exit")

    def write(self, out):
        os.makedirs(out, exist_ok=True)
        for host, d in self.dev.items():
            with open(os.path.join(out, f"{d['ip']}@{host}.log"), "w", encoding="utf-8", newline="\n") as f:
                f.write(self.log(host))
        print(f"已產生 {len(self.dev)} 份 Log → {out}")


def trim_stack(text, units):
    """CORE-STK 是 3 台 Stack：show version 的成員表與 show inventory 只留前 units 台。"""
    out, skip = [], False
    for line in text.splitlines(keepends=True):
        for m in range(units + 1, 4):
            if line.startswith(f"Switch 0{m}") or line.startswith(f'NAME: "Switch {m}') or line.startswith(f'NAME: "c93xx Stack{m}'):
                skip = True
            if line.lstrip("* ").startswith(f"{m} ") and "CAT9K" in line:
                line = ""
        if skip and (line.startswith("Switch 0") or line.startswith("NAME:") or "#show" in line) and \
                not any(line.startswith((f"Switch 0{m}", f'NAME: "Switch {m}', f'NAME: "c93xx Stack{m}')) for m in range(units + 1, 4)):
            skip = False
        if not skip:
            out.append(line)
    return "".join(out)


def ap(name, port, ip):
    return cdp(name, long_name(port), "GigabitEthernet0", platform="cisco C9120AXI-T", caps="Trans-Bridge Source-Route-Bridge IGMP",
               ip=ip, native="")


def phone(name, port, ip):
    return cdp(name, long_name(port), "Port 1", platform="Cisco IP Phone 8845", caps="Host Phone Two-port Mac Relay", ip=ip, native="")


def small():
    n = Net()
    n.add("VPC-SPINE-1", "nxos", "N9K-C9336C-FX2", "192.0.2.201")
    n.add("VPC-LEAF-1", "nxos", "N9K-C93180YC-FX3", "192.0.2.211")
    n.add("VPC-LEAF-2", "nxos", "N9K-C93180YC-FX3", "192.0.2.212")
    for i in (1, 2, 3):
        n.add(f"VPC-ACC-{i}", "ios", "C9200L-48T-4X", f"192.0.2.22{i}", units=1)
    n.pair("VPC-LEAF-1", "VPC-LEAF-2", 10)
    n.link("VPC-SPINE-1", "Eth1/1", "VPC-LEAF-1", "Eth1/49")
    n.link("VPC-SPINE-1", "Eth1/2", "VPC-LEAF-2", "Eth1/49")
    for k in (53, 54):
        n.link("VPC-LEAF-1", f"Eth1/{k}", "VPC-LEAF-2", f"Eth1/{k}")
    for leaf in ("VPC-LEAF-1", "VPC-LEAF-2"):
        n.lag(leaf, 1, ["Eth1/53", "Eth1/54"], peer=True)
        for i in (1, 2):
            n.lag(leaf, 10 + i, [f"Eth1/{i}"], vpc=10 + i)
    for i in (1, 2):
        n.link("VPC-LEAF-1", f"Eth1/{i}", f"VPC-ACC-{i}", "Te1/1/1")
        n.link("VPC-LEAF-2", f"Eth1/{i}", f"VPC-ACC-{i}", "Te1/1/2")
        n.lag(f"VPC-ACC-{i}", 1, ["Te1/1/1", "Te1/1/2"], flags={"Te1/1/2": "s"} if i == 2 else {})
    n.link("VPC-LEAF-1", "Eth1/3", "VPC-ACC-3", "Te1/1/1")
    # Cisco AP 預設名稱（APxxxx.xxxx.xxxx）與同廠牌電腦的 MAC：前 4 碼相同，不可併成一台
    n.extra["VPC-ACC-1"] = (ap("APAABB.CC00.0A01", "Gi1/0/1", "192.0.2.131") + ap("APAABB.CC00.0A02", "Gi1/0/2", "192.0.2.132") +
                            "@@LLDP@@" + "".join(lldp_mac(f"Gi1/0/{10 + i}", f"aabb.cc10.000{i}") for i in range(1, 4)))
    n.extra["VPC-ACC-2"] = "@@LLDP@@" + "".join(lldp_mac(f"Gi1/0/{10 + i}", f"aabb.cc10.001{i}") for i in range(1, 3))
    n.extra["VPC-LEAF-1"] = lldp_mac("Eth1/20", "aabb.cc20.0001", nxos=True)
    n.extra["VPC-ACC-3"] = ("@@LLDP@@------------------------------------------------\nLocal Intf: Gi1/0/5\nChassis id: aabb.cc30.0001\n"
                            "Port id: vmnic0\nPort Description: port 5 on dvSwitch\nSystem Name: ESX-HOST-1\n\nSystem Description:\n"
                            "VMware ESX Releasebuild-00000000\n\nTime remaining: 100 seconds\nSystem Capabilities: B\n"
                            "Enabled Capabilities: B\nManagement Addresses:\n    IP: 192.0.2.141\n\n")
    return n


def ha():
    """防火牆 HA（只有一台有 Log）、C9800 HA SSO（備機以 -stby 名稱送 CDP）。"""
    n = Net()
    n.add("HA-SW-1", "ios", "C9300-48P", "192.0.2.231")
    n.add("HA-SW-2", "ios", "C9300-48P", "192.0.2.232")
    n.add("HA-FW-A", "fgt", "FortiGate-200F", "192.0.2.241", ha="HA-FW-B")
    n.add("HA-WLC", "wlc", "C9800-40-K9", "192.0.2.24")
    n.other["HA-FW-B"] = ("FortiGate-200F", "Router", "192.0.2.241")
    n.other["HA-WLC-stby"] = ("cisco C9800-40-K9", "Router Switch IGMP", "192.0.2.24")
    n.link("HA-SW-1", "Gi1/0/1", "HA-SW-2", "Gi1/0/1")
    n.link("HA-SW-1", "Gi1/0/47", "HA-FW-A", "port1")
    n.link("HA-SW-2", "Gi1/0/47", "HA-FW-B", "port1")
    n.link("HA-SW-1", "Gi1/0/48", "HA-WLC", "Te0/1/0")
    n.link("HA-SW-2", "Gi1/0/48", "HA-WLC-stby", "Te0/1/0")
    return n


def large(fw_ha="DEMO-FW-B"):
    """
    大型園區的常見結構（名稱與編號皆虛構）：2 Spine、2 組 Leaf vPC、1 台 vPC 對端沒看到的 Leaf、掛在 Leaf 下的 2 組延伸 Nexus vPC、
    約 60 台存取、防火牆 HA（只有一台有 Log）、C9800 HA SSO、2 台 WAN 交換器與 4 個其他據點 / 電信設備。
    """
    n = Net()
    ip = iter([f"192.0.2.{i}" for i in range(10, 255)] + [f"198.51.100.{i}" for i in range(1, 255)])
    port = defaultdict(int)

    def nxt(h):
        port[h] += 1
        return f"Eth1/{port[h]}"

    spines = ["DEMO-SPINE-01", "DEMO-SPINE-02"]
    for sp in spines:
        n.add(sp, "nxos", "N9K-C9336C-FX2", next(ip))
    office, plant, lab = ("DEMO-OFFICE-LEAF-1A", "DEMO-OFFICE-LEAF-1B"), ("DEMO-PLANT-LEAF-2A", "DEMO-PLANT-LEAF-2B"), "DEMO-LAB-LEAF-3A"
    for h in (*office, *plant, lab):
        n.add(h, "nxos", "N9K-C93180YC-FX3", next(ip))
        for sp in spines:
            n.link(sp, nxt(sp), h, f"Eth1/{51 + spines.index(sp)}")
    for (a, b), dom in ((office, 20), (plant, 20)):                   # 兩組用了同一個 Domain ID（提醒用）
        n.pair(a, b, dom)
        for q in (53, 54):
            n.link(a, f"Eth1/{q}", b, f"Eth1/{q}")
        for h in (a, b):
            n.lag(h, 4096, ["Eth1/53", "Eth1/54"], peer=True)
    n.keepalive(office[0], "Eth1/48", office[1], "Eth1/48", ("203.0.113.241", "203.0.113.242"))
    n.link(plant[0], "Eth1/48", plant[1], "Eth1/48")                  # 不在 peer-link、Log 也看不出用途
    n.vpc[lab] = dict(domain=30, role="primary", peer_ip="203.0.113.99", my_ip=n.dev[lab]["ip"])   # 對端沒有 Log、也看不到
    for k, name in enumerate(("DEMO-NAS-SW", "DEMO-SRV-SW")):     # 掛在 Leaf 下的延伸 Nexus（雙層 vPC）
        a, b = f"{name}-{1 + 2 * k}", f"{name}-{2 + 2 * k}"
        for h in (a, b):
            n.add(h, "nxos", "N9K-C93180YC-FX3", next(ip))
        n.pair(a, b, 71 + k)
        n.link(a, "Eth1/46", b, "Eth1/46")
        n.link(a, "Eth1/47", b, "Eth1/47")
        for h in (a, b):
            n.lag(h, 4096, ["Eth1/46", "Eth1/47"], peer=True)
            up = []
            for i, lf in enumerate(office):
                q = nxt(lf)
                n.link(h, f"Eth1/{49 + i}", lf, q)
                up.append(f"Eth1/{49 + i}")
                n.lags[lf].setdefault(49 + k, dict(ports=[], proto="LACP", flags={}, vpc=49 + k, peer=False))["ports"].append(q)
            n.lag(h, 49, up, vpc=49)
    seq = 0
    for area, leafs, cnt in (("OFFICE", office, 18), ("PLANT", plant, 30), ("LAB", (lab,), 12)):
        for i in range(cnt):
            seq += 1
            poe = i % 4 == 3
            host = f"{area}-{i // 3 + 1}F-{'POE' if poe else 'SW'}{i + 1:02d}"
            units = 1 if poe else (i % 3) + 1
            n.add(host, "ios", "C9200L-24P-4X" if poe else "C9200L-48T-4X", next(ip), units=units)
            single = area != "LAB" and i == cnt - 1                    # 每組最後一台：單一上行
            ups = []
            for k, lf in enumerate(leafs[:1] if single else leafs):
                q, mine = nxt(lf), f"Te{1 if k == 0 else min(units, 2)}/1/{1 if k == 0 or units > 1 else 2}"
                n.link(lf, q, host, mine)
                ups.append(mine)
                if not single:
                    n.lag(lf, 100 + seq, [q], vpc=100 + seq)
            if not single:
                n.lag(host, 48, ups, flags={ups[-1]: "s"} if seq == 22 else {})
            cd = ld = ""
            for q in range(1, 9 if poe else 1):
                cd += ap(f"APAABB.CC{seq:02X}.{q:04X}", f"Gi1/0/{q}", f"203.0.113.{(seq * 12 + q) % 200 + 1}")
            for q in range(1, 1 if poe else 3):
                cd += phone(f"SEPAABBCC{seq:02X}{q:04X}", f"Gi1/0/{q}", f"203.0.113.{(seq * 4 + q) % 200 + 1}")
            for q in range(1, 1 if poe else 14):
                ld += lldp_mac(f"Gi1/0/{10 + q}", f"{['aabb', 'aabc', 'aabd', 'aabe', 'aabf'][q % 5]}.cc{seq:02x}.{q:04x}")
            n.extra[host] = cd + ("@@LLDP@@" + ld if ld else "")
    # 一般 Port-channel：兩條線都接同一台 Leaf；再串接一台
    n.add("LAB-9F-SW90", "ios", "C9200L-48T-4X", next(ip))
    n.add("LAB-9F-SW91", "ios", "C9200L-24T-4X", next(ip))
    up = [nxt(lab), nxt(lab)]
    for q, mine in zip(up, ("Te1/1/1", "Te1/1/2")):
        n.link(lab, q, "LAB-9F-SW90", mine)
    n.lag(lab, 90, up)
    n.lag("LAB-9F-SW90", 48, ["Te1/1/1", "Te1/1/2"])
    for q in ("Gi1/0/47", "Gi1/0/48"):
        n.link("LAB-9F-SW90", q, "LAB-9F-SW91", q)
    for h in ("LAB-9F-SW90", "LAB-9F-SW91"):
        n.lag(h, 10, ["Gi1/0/47", "Gi1/0/48"])
    # 防火牆 HA：A 接 1A、B 接 1B；各自再接一台 WAN 交換器。B 沒有 Log
    n.add("DEMO-FW-A", "fgt", "FortiGate-200F", "203.0.113.221", ha=fw_ha)
    n.other["DEMO-FW-B"] = ("FortiGate-200F", "Router", "203.0.113.221")
    for w in ("DEMO-WAN-SW1", "DEMO-WAN-SW2"):
        n.add(w, "ios", "C9200L-24T-4X", next(ip))
    n.link("DEMO-WAN-SW1", "Te1/1/1", "DEMO-WAN-SW2", "Te1/1/1")
    for fw, lf, w in (("DEMO-FW-A", office[0], "DEMO-WAN-SW1"), ("DEMO-FW-B", office[1], "DEMO-WAN-SW2")):
        q = nxt(lf)
        n.link(lf, q, fw, "x1")
        n.lag(lf, 40, [q])
        n.link(w, "Gi1/0/25", fw, "port1")
        n.lag(w, 25, ["Gi1/0/25"])
    n.lag("DEMO-FW-A", 1, ["x1"])
    n.lag("DEMO-FW-A", 2, ["port1"])
    for x, plat, w, q in (("BRANCH1-WAN-SW1", "cisco C9200L-48T-4X", "DEMO-WAN-SW1", 1), ("BRANCH2-WAN-SW1", "cisco C9200L-48T-4X", "DEMO-WAN-SW2", 1),
                          ("BRANCH3-CORE.example.com", "cisco C9407R", "DEMO-WAN-SW1", 2), ("ISP-CPE-01", "cisco C8300-1N1S-4T2X", "DEMO-WAN-SW1", 3)):
        n.other[x] = (plat, "Router Switch IGMP" if "ISP" not in x else "Router", f"203.0.113.{250 + q}")
        n.link(w, f"Gi1/0/{q}", x, "Gi1/0/1")
    n.link("DEMO-WAN-SW2", "Gi1/0/2", "BRANCH3-CORE.example.com", "Gi1/0/2")
    # C9800 HA SSO：主機接 1A、備機（-stby）接 1B
    n.add("DEMO-WLC", "wlc", "C9800-40-K9", "203.0.113.1")
    n.other["DEMO-WLC-stby"] = ("cisco C9800-40-K9", "Router Switch IGMP", "203.0.113.10")
    n.link(office[0], nxt(office[0]), "DEMO-WLC", "Te0/1/0")
    n.link(office[1], nxt(office[1]), "DEMO-WLC-stby", "Te0/1/0")
    # 帶外管理交換器：接到每一台 Nexus 的 mgmt0，自己再單線上行
    n.add("DEMO-MGMT-SW1", "ios", "C9200L-48T-4X", next(ip))
    n.link(office[1], nxt(office[1]), "DEMO-MGMT-SW1", "Te1/1/1")
    for q, h in enumerate([h for h, d in n.dev.items() if d["kind"] == "nxos"], 1):
        n.link(h, "mgmt0", "DEMO-MGMT-SW1", f"Gi1/0/{q}")
    return n


if __name__ == "__main__":
    ap_ = argparse.ArgumentParser()
    ap_.add_argument("--large", metavar="DIR")
    a_ = ap_.parse_args()
    if a_.large:
        large().write(a_.large)
    else:
        small().write(OUT)
        ha().write(OUT_HA)
