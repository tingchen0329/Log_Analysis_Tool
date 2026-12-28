# =============================================================================
# Design By Ting Chen
# Cisco_Log_Analysis.py
#
# 功能：讀取 Cisco / Aruba / FortiGate 設備 Log 檔案，解析設備資訊並彙整輸出成 Excel 報表；
#       並可比對上季 / 本季兩份維護報表，列出新增、移除、換機與欄位異動（維護設備比對）；
#       以及依各家官方文件判斷每個實體介面與光模組是否有問題（介面健康檢查），兩季健康檢查報表可相減找出
#       仍在增加的錯誤（介面健康比對）；依 CDP / LLDP 鄰居畫出網路拓樸圖（拓樸解析）；
#       show logging 與介面健康 / 光模組 / 對端 Log / 拓樸 / 設備狀態交叉分析（Log 事件，放在介面健康檢查報表）；
#       改前 / 改後兩個 Log 資料夾，列出每台設備的 running-config 改了什麼（設定比對）。
#
# 支援設備：
#   - Cisco C9800 WLC / EWC（IOS-XE，含 HA SSO 雙機判定）
#   - Cisco AireOS WLC（2504 / 3504 / 5520）
#   - Catalyst IOS / IOS-XE Switch（C2960 / C1000 / C3850 / C9K，含 Stack 堆疊）
#   - Cisco Nexus NX-OS（N5K / N9K）
#   - Cisco Catalyst 1300（show tech-support 彙整格式）
#   - Aruba / HPE AOS-CX Switch（6300 / 6400，含 VSF 堆疊）
#   - Fortinet FortiGate（FortiOS：.conf 備份檔或 CLI 輸出，含 HA 叢集）
#   - WLC 底下的 AP（C9800：show ap summary + show ap config general；
#                    AireOS：show ap join stats summary all + show ap inventory all）
#
# 使用方式：
#   GUI：python Cisco_Log_Analysis.py             （或 pythonw 無黑視窗）
#   CLI：python Cisco_Log_Analysis.py <Log資料夾> [-o 報表.xlsx] [--compare-with 上季.xlsx]
#   比對：python Cisco_Log_Analysis.py --compare 上季.xlsx 本季.xlsx [-o 比對.xlsx]
#         （維護報表 → 維護設備比對；介面健康檢查報表 → 計數器增量比對，依報表內容自動判斷）
#   介面：python Cisco_Log_Analysis.py <Log資料夾> --health [-o 介面健康檢查.xlsx]
#   拓樸：python Cisco_Log_Analysis.py <Log資料夾> --topology [-o 拓樸圖.html]
#   設定：python Cisco_Log_Analysis.py --config-diff 改前資料夾 改後資料夾 [-o 設定比對.html]
#   全部：python Cisco_Log_Analysis.py <Log資料夾> --all [-o 報表.xlsx]（解析一次，三份一起輸出）
#
# 程式架構（依檔案順序，各區塊以「# N. 標題」分隔）：
#    1. 全域常數            欄位清單、環境狀態關鍵字、提示符 Regex
#    2. 公用輔助函式        讀檔（編碼判斷、--More-- 清除）、Syslog 合併、MAC / IP 格式
#    3. CommandIndex        把 Log 切成「指令 → 輸出」索引，支援 Cisco 縮寫（sh ip int b）
#    4. 資料容器            Unit（一台實體設備）/ DeviceInfo / IfaceIP
#    5. BaseParser          固定解析流程（Template Method）與共用策略（OOB IP、CPU、Memory）
#    6～11. 各平台解析器    IOS Switch、NX-OS、C9800、AireOS、Aruba、FortiGate（10-1）、C1300
#   12. detect_type         依 Log 內容判斷設備類型（不依檔名）
#   13. analyze_folder      分析引擎：Stack / HA 合併、排序、「○」標記（GUI / CLI / 網頁版共用）
#   14. Excel 輸出          build_sheets / write_workbook / write_excel
#   15. 維護設備比對        compare_reports / write_compare_excel（設備總表顏色標註）
#   15-1. 介面健康檢查      analyze_health / write_health_excel（各平台介面計數器、光模組 → 統一規則 → 問題介面）
#   15-2. 介面健康比對      compare_health_reports（兩季計數器相減）；compare_any 自動判斷報表種類
#   15-3. 拓樸解析          build_topology / topology_html（CDP / LLDP 鄰居 + Port-channel / vPC → 單一 HTML 互動拓樸圖）
#   15-4. Log 事件          collect_log_info（解析 show logging）/ build_log_events（交叉比對）/ build_log_sheets
#   15-5. 設定比對          collect_config / pair_configs / redact_config / diff_config / config_diff_html（密碼換成代號）
#   16. GUI（Tkinter）      分析 Log / 維護設備比對 / 介面健康檢查 / 拓樸解析 / 設定比對五種模式；背景執行緒解析，
#                           同一批檔案沒變動時沿用上次解析結果；Tk 只在主執行緒
#   17. 程式進入點          無參數開 GUI；帶參數為 CLI
#
# 要改某個功能時，先看上面的區塊；每個區塊開頭都有資料來源、格式範例與判斷規則。
# 改完執行 python tools/maintain.py（語法、沒用的程式碼、單元測試、壞 Log 測試一次檢查完）。
#
# 版本：見 APP_VERSION；各版本改了什麼見 CHANGELOG.md
# V41 重點（拓樸圖 HA 與操作修正）：
#   - 拓樸圖編輯新增「拉 HA 線」，畫成 HA 配對；設備類型、連線類型加註英文名稱
#   - 設定比對改用左右方向鍵跳到上一處 / 下一處
# =============================================================================


# ── 標準函式庫 ────────────────────────────────────────────────────────────────
import argparse
import hashlib
import ipaddress
import json
import math
import os
import pathlib
import queue
import re
import sys
import threading
import time
from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass, field, replace
from functools import lru_cache
from datetime import datetime, timedelta
from html import escape as html_escape
from typing import Callable, Dict, Iterable, List, Optional, Tuple

# ── 第三方函式庫 ──────────────────────────────────────────────────────────────
from openpyxl import Workbook
from openpyxl.utils import get_column_letter
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

# ── GUI（選用）：沒有 tkinter 的環境仍可使用 CLI 模式 ─────────────────────────
try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
except ImportError:                                   # pragma: no cover
    tk = filedialog = messagebox = ttk = None


# ==============================================================================
# 1. 全域常數
# ==============================================================================

APP_VERSION = "V41"
MARK = "○"                       # Stack / HA 非首列「與首列共用」標記

# ── Syslog：擷取等級 0~4（保留時間戳記），並排除雜訊 ─────────────────────────
# 時間戳記在「%FACILITY-SEV-MNEMONIC:」之前，格式依平台而異：
#   IOS / IOS-XE : 012025: Dec 20 10:36:00.054 GMT: %PARSER-3-URLOPENFAIL: ...
#   NX-OS        : 2023 Aug 21 09:53:52 N5K-CORE-01 %AUTHPRIV-3-SYSTEM_MSG: ...
#   AireOS       : *Dot1x_NW_MsgTask_6: Nov 26 11:23:22.118: %DOT1X-3-...: ...
SYSLOG_REGEX = re.compile(r"%[A-Z0-9_]+-[0-4]-[A-Z0-9_]+:[^\n]*")
TIMESTAMP_RE = re.compile(r"\d{1,2}:\d{2}:\d{2}")   # 行首前綴含 hh:mm:ss 才視為時間戳記
NXOS_VDC_TAG_RE = re.compile(r"%\$\s*VDC-\d+\s*%\$\s*")   # NX-OS nvram 紀錄的「%$ VDC-1 %$」雜訊
SYSLOG_MAX_CHARS = 32000         # Excel 單一儲存格上限 32,767 字元，超過會開檔報錯
EXCLUDE_LOG_PREFIXES = (
    "%LINK-3-UPDOWN",
    "%DAEMON-3-SYSTEM_MSG",
    "%L2FM-4-L2FM_MAC_MOVE2",
    "%URIB-4-SYSLOG_SL_MSG_WARNING",
    "%SW_MATM-4-MACFLAP_NOTIF",
    "%SMART_LIC-3-COMM_FAILED",
)
SYSLOG_KEEP = 200                # 每台設備保留時間最近的 N 筆不重複 Syslog
LOG_MONTHS = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}
# 行首前綴的日期時間（System Log 依時間排序用），依序嘗試：
SYSLOG_TIME_RES = tuple(re.compile(x) for x in (
    # NX-OS：2026 Jul  4 10:34:18(.123)
    r"\b(?P<y>\d{4})\s+(?P<mon>[A-Z][a-z]{2})\s+(?P<d>\d{1,2})\s+(?P<t>\d{1,2}:\d{2}:\d{2})(?:\.(?P<f>\d+))?",
    # IOS / IOS-XE / AireOS：Dec 20 (2026) 10:36:00.054，預設沒有年份
    r"\b(?P<mon>[A-Z][a-z]{2})\s+(?P<d>\d{1,2})\s+(?:(?P<y>\d{4})\s+)?(?P<t>\d{1,2}:\d{2}:\d{2})(?:\.(?P<f>\d+))?",
    # C1300：22-Oct-2026 09:30:00
    r"\b(?P<d>\d{1,2})-(?P<mon>[A-Z][a-z]{2})-(?P<y>\d{4})\s+(?P<t>\d{1,2}:\d{2}:\d{2})(?:\.(?P<f>\d+))?",
    # AOS-CX / FortiGate：2026-04-17T06:26:50.526404+08:00、2024-05-01 10:00:00
    r"\b(?P<y>\d{4})-(?P<mon>\d{2})-(?P<d>\d{2})[T ](?P<t>\d{2}:\d{2}:\d{2})(?:\.(?P<f>\d+))?(?P<z>[+-]\d{2}:?\d{2})?",
))
ARUBA_SYSLOG_KEEP = 50

# C1300 Syslog 格式：DD-Mon-YYYY HH:MM:SS :%FAC-(E|W)-MNE: msg（只收 Error / Warning）
# group(1) = 時間戳記、group(2) = 訊息
C1300_SYSLOG_REGEX = re.compile(
    r"(\d{2}-\w{3}-\d{4}\s+\d{2}:\d{2}:\d{2})\s+:(%[A-Z0-9_]+-[EW]-[A-Z0-9_]+:.*)"
)
C1300_EXCLUDE_PREFIXES = (
    "%LINK-W-Down", "%LINK-I-Up", "%STP-W-PORTSTATUS", "%TIMEMANAGE-",
    "%MLDP-I-", "%Entity-I-", "%INIT-I-",
)

# ── 環境異常關鍵字 ────────────────────────────────────────────────────────────
# FAIL / FAULT 採字首比對：Failure、Failed、Faulty 也算（Cisco 各平台用字不一）
ENV_BAD_REGEX = re.compile(
    r"\b(FAIL\w*|FAULT\w*|ALARM|CRITICAL|BAD|OFF|NOT\s+OK|DOWN|ERROR|ABSENT)\b", re.I
)
# C1300 不含 OFF：PoE 埠未接設備時「Oper: Off」屬正常
ENV_BAD_REGEX_C1300 = re.compile(
    r"\b(FAIL\w*|FAULT\w*|ALARM|CRITICAL|BAD|NOT\s+OK|ERROR|ABSENT)\b", re.I
)
# NX-OS 另含 Shutdown：電源拔線 / 斷電時 Status 顯示 Shutdown（N9K），風扇 / 電源缺件為 failure or missing
ENV_BAD_REGEX_NXOS = re.compile(
    r"\b(FAIL\w*|FAULT\w*|ALARM|CRITICAL|BAD|OFF|NOT\s+OK|DOWN|ERROR|ABSENT|SHUTDOWN)\b", re.I
)
FAN_WORD_RE = re.compile(r"\bFANS?\b|Fan", re.I)
PWR_WORD_RE = re.compile(r"\bPS-?\d|\bPWR|POWER|PSU|SUPPLY", re.I)
WLC_FAN_SPEED_RE = re.compile(r"Fan Speed\s+\d+%", re.I)   # C9800 風扇轉速狀態，非異常

# ── Log 區塊標頭（CommandIndex 用）────────────────────────────────────────────
# IOS / NX-OS / C9800：提示符「hostname#」或「hostname>」錨定行首（動態產生，見 build_prompt_index）
PROMPT_CANDIDATE_RE = re.compile(r"^([A-Za-z0-9][\w.\-/:]{0,62})[#>]", re.M)
# show tech 區段：「------------------ show version ------------------」（IOS 與 C1300 共用）
TECH_SECTION_RE = re.compile(r"^-{10,}[ \t]+(?P<cmd>[A-Za-z][^\n]*?)[ \t]+-{10,}[ \t]*$", re.M)
# AireOS：「(Cisco Controller) >show sysinfo」
AIREOS_PROMPT_RE = re.compile(r"^\([^)\n]{1,40}\)[ \t]*>[ \t]*(?P<cmd>[^\n]*)$", re.M)
# Aruba AOS-CX show tech：「*****\nCommand : show system\n*****」
ARUBA_SECTION_RE = re.compile(
    r"^\*{5,}[ \t]*\nCommand[ \t]*:[ \t]*(?P<cmd>[^\n]*?)[ \t]*\n\*{5,}[ \t]*$", re.M
)
# AOS-CX 的 show version 第一行，單獨一行：「ArubaOS-CX」（舊版）或「AOS-CX」（新版）
ARUBA_VERSION_RE = re.compile(r"^(?:ArubaOS|AOS)-CX[ \t]*$", re.M)
# 指令執行錯誤的輸出（視為空輸出，繼續找下一個同名指令）
CLI_ERROR_RE = re.compile(
    r"\A\s*(?:\^\s*\n\s*)?(?:%\s*(?:Invalid input|Ambiguous command|Incomplete command|"
    r"Unrecognized command)|Incorrect usage|This command cannot be executed|"
    r"command parse error|Command fail\. Return code)", re.I       # 後兩者為 FortiGate 的錯誤訊息
)

NXOS_BANNER = "Cisco Nexus Operating System (NX-OS) Software"
# FortiGate 提示符：「FGT-HQ # get system status」或 VDOM 內「FGT-HQ (global) # …」
FGT_PROMPT_RE = re.compile(r"^([A-Za-z0-9][\w.\-]{0,62})(?: \([\w\-]+\))? [#$] ", re.M)
# FortiGate execute tac report：每個內建指令前一行「### get system performance status」
FGT_TAC_RE = re.compile(r"^### (?=[A-Za-z])(?P<cmd>[^\n]*)", re.M)
# get system ha status 成員列：「Primary     : FGT-A , FG100FTK19000001, HA cluster index = 0」
FGT_HA_MEMBER_RE = re.compile(r"^(Primary|Secondary|Master|Slave)\s*:\s*([^,\n]+?)\s*,\s*([A-Z0-9]+)\s*,"
                              r"\s*HA cluster index\s*=\s*(\d+)", re.M | re.I)
# diagnose sys ha status 成員列（[Debug_Zone HA information]）：
#   「FG100FTK19000001:      Primary, serialno_prio=1, usr_priority=128, hostname=FGT-A」
#   三台以上叢集的角色為「Secondary-2」；[Kernel HA information] 的成員列沒有 hostname，不會對到
FGT_DIAG_HA_RE = re.compile(r"^[ \t]*([A-Za-z0-9]{6,})[ \t]*:[ \t]*(Primary|Secondary|Master|Slave)(?:-\d+)?"
                            r"[ \t]*,[ \t]*serialno_prio=\d+[ \t]*,[ \t]*usr_priority=(\d+)[ \t]*,"
                            r"[ \t]*hostname=(\S+)", re.M | re.I)
DETECT_WINDOW = 2_000_000        # 類型 / 提示符偵測只看前 2 MB（提示符一定在開頭附近出現）
NUM = r"\d+(?:\.\d+)?"           # 數字；不要寫成 [\d.]+：「5.0.0」「.」也會對到，轉成 float 時就會出錯
IPV4 = r"\d{1,3}(?:\.\d{1,3}){3}"

# ── 介面設定解析 ──────────────────────────────────────────────────────────────
IFACE_BLOCK_RE = re.compile(r"^interface[ \t]+(\S+)[^\n]*\n((?:[ \t][^\n]*(?:\n|\Z))*)", re.M)
IP_LINE_RE = re.compile(
    rf"^[ \t]+ip address[ \t]+({IPV4})(?:/(\d{{1,2}})|[ \t]+({IPV4}))?([^\n]*)", re.M
)
MGMT_IFACE_RE = re.compile(r"^(?:mgmt\d*|Management\d*|GigabitEthernet0(?:/0)?|gi0)$", re.I)

# ── Excel 報表欄位 ────────────────────────────────────────────────────────────
WLC_TYPES = {"WLC", "AireOS-WLC"}
SWITCH_TYPES = {"Switch", "NX-OS", "C1300", "Aruba"}

REPORT_COLS = ["Hostname", "Model", "OOB IP", "Serial Number", "Firmware Version",
               "CPU Usage", "Memory Usage", "Fan Status", "Power Status", "System Log"]
SWITCH_COLS = ["Hostname", "Model", "OOB IP", "Ethernet MAC", "Serial Number",
               "Firmware Version", "CPU Usage", "Memory Usage", "Fan Status",
               "Power Status", "System Log", "Source File"]
WLC_COLS = SWITCH_COLS[:1] + ["HA Role"] + SWITCH_COLS[1:]
AP_COLS = ["AP Name", "AP Model", "Ethernet MAC", "IP Address", "AP Serial Number",
           "Software Version", "Source File"]
# 偵測到設備才會建立的廠牌專屬分頁
ARUBA_COLS = ["Hostname", "VSF Role", "Part Number", "Description", "Serial Number", "OOB IP",
              "Ethernet MAC", "Firmware Version", "Active Image", "Primary Image", "Secondary Image",
              "Uptime", "Last Reboot", "CPU Usage", "Memory Usage", "Max Temperature", "Fan Status",
              "Power Status", "Ports Up/Total", "NTP Status", "Core Dumps", "System Log", "Source File"]
FORTIGATE_COLS = ["Hostname", "HA Role", "Model", "Serial Number", "OOB IP", "Firmware Version",
                  "Operation Mode", "Uptime", "Last Reboot", "CPU Usage", "Memory Usage", "Sessions",
                  "Fan Status", "Power Status", "HA Status", "System Log", "Source File"]
VENDOR_SHEETS = (("Aruba Info", "Aruba", ARUBA_COLS), ("Fortigate Info", "FortiGate", FORTIGATE_COLS))
ACTIVE_ROLES = ("active", "primary", "master", "conductor")   # HA / 堆疊中排第一列的角色


# ==============================================================================
# 2. 公用輔助函式
# ==============================================================================

def rsearch(pattern: str, text: str, group: int = 1, flags: int = re.I | re.M,
            default: Optional[str] = None) -> Optional[str]:
    """re.search 簡寫：找到回傳指定 group（去首尾空白），找不到回傳 default。"""
    m = re.search(pattern, text, flags)
    if not m or m.group(group) is None:
        return default
    return m.group(group).strip()


# 終端機分頁殘留（收 Log 前沒下 terminal length 0 / config paging disable 時會出現）
#   IOS / NX-OS / FortiGate：「 --More-- 」；AireOS：「--More-- or (q)uit」；
#   AOS-CX：「-- MORE --, next page: Space, next line: Enter, quit: Control-C」
PAGER_TEXT = r"-{1,2} ?(?:More|MORE) ?-{1,2}(?: or \(q\)uit|, next page: Space, next line: Enter, quit: (?:q|Control-C))?"
# PuTTY 等：提示文字後接「退格 + 空白 + 退格」把提示擦掉，下一行內容緊接在同一行
PAGER_BS_RE = re.compile(rf"[ \t]*{PAGER_TEXT}[ \t]*\x08+[ \t]*\x08*")
# SecureCRT / Tera Term 等：以 CR 擦掉提示，換行統一後變成「提示行 + 一行空白」
PAGER_LINE_RE = re.compile(rf"^[ \t]*{PAGER_TEXT}[ \t]*\n(?:[ \t]+\n)?", re.M)
ERASE = "\x08 \x08"               # 打字時按退格鍵，設備回應「退格 + 空白 + 退格」擦掉前一個字
EXTRA_CR_RE = re.compile(r"(?<!\r)\r+\n")                  # CR LF、CR CR LF（從第一個 \r 比對，整段 \r 才不會變慢）
CONTROL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")       # 控制字元（Tab、換行除外）
# 終端機控制碼：色彩 / 游標（ESC [ …）、視窗標題（ESC ] … 嗶聲）、切換字集等
ANSI_RE = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b\n]*(?:\x07|\x1b\\)?|[()][0-9A-Za-z]|[=>78DEHMNOZc])")


def decode_log(data: bytes) -> str:
    """
    位元組 → 文字：
      - UTF-16（有 BOM，或前段每隔一個位元組是 0x00）：Windows PowerShell 5 的「>」/ Out-File 預設編碼
      - UTF-8（自動去除 BOM）；不是合法 UTF-8 時改用 Big5（cp950，繁中 Windows 記事本舊預設）
      - 都不是時以 UTF-8 解碼並略過無法解碼的位元組
    換行統一為 \\n（含單獨的 \\r）；\\r\\r\\n 是換行被轉換兩次，只算一個換行。
    """
    head = data[:4000]
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = data.decode("utf-16", errors="ignore")
    elif len(head) > 100 and head[1::2].count(0) > len(head) // 4:      # 無 BOM 的 UTF-16LE
        text = data.decode("utf-16-le", errors="ignore")
    else:
        for enc in ("utf-8-sig", "cp950"):
            try:
                text = data.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            text = data.decode("utf-8", errors="ignore")
    return EXTRA_CR_RE.sub("\n", text).replace("\r", "\n")


def apply_erase(line: str) -> str:
    """還原打字時用退格鍵修正的內容：「shw」+ ERASE +「ow version」→「show version」。"""
    first, *rest = line.split(ERASE)
    chars = list(first)
    for part in rest:
        del chars[-1:]
        chars.extend(part)
    return "".join(chars)


def clean_log(text: str) -> str:
    """
    去除分頁提示（--More--）與終端機控制碼、還原退格鍵修正的打字錯誤，讓逐行的 Regex 不受影響。
    剩下的控制字元（退格、終端機的嗶聲 \\x07、\\x00…）也要清掉：Excel 不接受，留著會讓整份報表存不出來。
    """
    if "\x1b" in text:
        text = ANSI_RE.sub("", text)
    if "More" in text or "MORE" in text:
        text = PAGER_BS_RE.sub("", text)
        text = PAGER_LINE_RE.sub("", text)
    if ERASE in text:
        text = "\n".join(apply_erase(ln) if ERASE in ln else ln for ln in text.split("\n"))
    return CONTROL_RE.sub("", text)


def read_log(path: str) -> str:
    """讀取 Log：自動判斷編碼（decode_log）並清除分頁殘留（clean_log）。"""
    with open(path, "rb") as f:
        return clean_log(decode_log(f.read()))


def syslog_time(prefix: str) -> Tuple[Optional[int], Tuple[int, ...], timedelta]:
    """行首前綴 → (年或 None, (月, 日, 時, 分, 秒, 微秒), 時區差)；沒有日期（例：uptime「1w2d:」）回傳空的月日時分秒。"""
    for rx in SYSLOG_TIME_RES:
        m = rx.search(prefix)
        if not m:
            continue
        g = m.groupdict()
        month = LOG_MONTHS.get(g["mon"], 0) if g["mon"].isalpha() else int(g["mon"])
        if not month:
            continue
        z = (g.get("z") or "").replace(":", "")
        zone = timedelta(hours=int(z[1:3]), minutes=int(z[3:5])) * (-1 if z[0] == "-" else 1) if z else timedelta()
        return (int(g["y"]) if g["y"] else None,
                (month, int(g["d"]), *map(int, g["t"].split(":")), int((g["f"] or "0")[:6].ljust(6, "0"))), zone)
    return None, (), timedelta()


def _date_or_none(year: int, parts: Tuple[int, ...]) -> Optional[datetime]:
    """組成日期時間；日期不存在，或年份不合理（時鐘沒設定的 0001、損毀的 9999，換算時區會超出範圍）回傳 None。"""
    if not 1970 <= year <= 2100:
        return None
    try:
        return datetime(year, *parts)
    except ValueError:                               # 2 月 29 日遇到平年、或時間戳記損毀
        return None


def order_syslog(groups: Iterable[List[Tuple[str, str]]], now: Optional[datetime] = None) -> List[Tuple[str, str]]:
    """
    多段 Syslog（一個指令輸出一段，段內「舊 → 新」）→ 依時間合併成一份「舊 → 新」。
      - NX-OS 常同時收 show logging 與 show logging nvram（nvram 是更早的紀錄），照檔案順序接起來時間會跳來跳去
      - IOS / AireOS 沒有年份：每段由新往舊推，時間變成比後一筆還晚（超過 2 天，避開校時與時區的小幅跳動）就是前一年
      - 沒有日期的行跟著同一段裡的前一筆走；整段都沒有日期就排在最舊
    now：沒有年份時的基準（show clock 的時間；沒有就用現在）。
    """
    groups = [list(g) for g in groups]
    stamps = [[syslog_time(ts) for ts, _msg in g] for g in groups]
    slack = timedelta(days=2)
    known = [t for row in stamps for y, parts, _z in row if y and parts and (t := _date_or_none(y, parts))]
    newest = now or (max(known) if known else datetime.now())
    first_guess = not now and not known                 # 只有「現在」可參考：第一段定出來後，其他段以它為準
    rows: List[Tuple[datetime, Tuple[str, str]]] = []
    for g, row in zip(groups, stamps):
        times: List[Optional[datetime]] = [None] * len(g)
        later = None
        for i in range(len(g) - 1, -1, -1):
            year, parts, zone = row[i]
            if not parts:
                continue
            if year:
                t = _date_or_none(year, parts)
            else:
                limit = (later or newest) + slack
                t = next((d for y in range(limit.year, limit.year - 9, -1)
                          if (d := _date_or_none(y, parts)) and d <= limit), None)
            if t:
                times[i] = later = t
                if zone:
                    times[i] = t - zone
        dated = [t for t in times if t]
        if first_guess and dated:
            newest, first_guess = max(dated), False
        last = dated[0] if dated else datetime.min
        for t, entry in zip(times, g):
            last = t or last
            rows.append((last, entry))
    rows.sort(key=lambda r: r[0])                      # 穩定排序：同一時間維持原本先後
    return [entry for _t, entry in rows]


def merge_syslog(groups: Iterable[List[Tuple[str, str]]], keep: int,
                 exclude: Tuple[str, ...] = (), now: Optional[datetime] = None) -> str:
    """
    合併 Syslog 並保留時間戳記，輸出由新到舊（最新的在最上面）。
    groups：一個指令輸出一段，每段是「舊 → 新」的 [(時間戳記, 訊息)]。
      1. 依時間排序（order_syslog）、排除雜訊前綴（exclude）
      2. 相同訊息只留一筆，顯示最後一次發生的時間
         （同一事件持續發生時不會洗版，例：NX-OS Leaf 865 行 → 98 筆）
      3. 保留時間最近的 keep 筆，且總長度不超過 SYSLOG_MAX_CHARS（超過時捨棄最舊的）
    """
    latest: Dict[str, str] = {}
    for ts, msg in order_syslog(groups, now):
        msg, ts = msg.strip(), ts.strip()
        if not msg or msg.startswith(exclude):
            continue
        latest.pop(msg, None)
        latest[msg] = f"{ts} {msg}" if ts else msg

    lines, size = [], 0
    for line in reversed(list(latest.values())[-keep:]):     # 由新到舊累加，直到字數上限
        line = line[:SYSLOG_MAX_CHARS - 1]                   # 單獨一筆就超過上限時截斷，不可整欄空白
        size += len(line) + 1
        if size > SYSLOG_MAX_CHARS:
            break
        lines.append(line)
    return "\n".join(lines)


def truncate_ap_firmware(version: str) -> str:
    """AP 版本只取前三段：17.9.8.5 → 17.9.8；N/A 等非版本字串原樣回傳。"""
    m = re.match(r"(\d+\.\d+\.\d+)", version)
    return m.group(1) if m else version


def mac_key(mac: str) -> str:
    """MAC 正規化為 12 位小寫十六進位（去重 / 比對用），無效回傳空字串。"""
    h = re.sub(r"[^0-9a-fA-F]", "", mac or "").lower()
    return h if len(h) == 12 else ""


def mac_format(mac: str, upper: bool = True) -> str:
    """任意格式 MAC（aabb.cc00.0002 / aabbcc-000001）轉為冒號格式 AA:BB:CC:00:00:02。"""
    h = mac_key(mac)
    if not h:
        return mac or "N/A"
    s = ":".join(h[i:i + 2] for i in range(0, 12, 2))
    return s.upper() if upper else s


def ip_sort_key(ip: str) -> tuple:
    """IP 排序鍵：有效 IP 依數值排序，其餘（N/A、○）排最後。"""
    try:
        return (0, ipaddress.ip_address(ip))
    except ValueError:
        return (1, ipaddress.ip_address("0.0.0.0"))


def ips_in_text(text: str) -> List[str]:
    """擷取字串中所有 IPv4（用於檔名 IP 提示）。"""
    return re.findall(rf"(?<![\d.])({IPV4})(?![\d.])", text or "")


def title_state(state: str) -> str:
    """Redundancy 狀態正規化：'STANDBY HOT' → 'Standby Hot'。"""
    return " ".join(w.capitalize() for w in re.split(r"[\s_]+", state.strip()) if w)


def classify_env_lines(text: str, bad_re: re.Pattern = ENV_BAD_REGEX) -> Tuple[bool, bool]:
    """
    逐行判斷環境輸出：含異常關鍵字的行依內容歸類為風扇或電源異常。
    無法歸類的異常行（例如溫度）同時標記兩者，確保異常不會被漏報。
    回傳 (fan_bad, pwr_bad)。
    """
    fan_bad = pwr_bad = False
    for line in text.splitlines():
        if not bad_re.search(line):
            continue
        is_fan, is_pwr = bool(FAN_WORD_RE.search(line)), bool(PWR_WORD_RE.search(line))
        fan_bad |= is_fan or not is_pwr
        pwr_bad |= is_pwr or not is_fan
    return fan_bad, pwr_bad


# ==============================================================================
# 3. 指令索引（CommandIndex）
# ==============================================================================

class CommandIndex:
    """
    把整份 Log 一次切成「指令 → 輸出」索引：建立時掃描一次，之後查詢只比對指令清單。
    （每取一個指令就從頭搜尋整份檔案的話，13 MB 的 WLC Log 要掃十多次）

    指令比對採 Cisco CLI 縮寫規則（Log 中每個字須為目標指令對應字的前綴）：
        "sh ver"                  ⇒ "show version"
        "sh ip int b"             ⇒ "show ip interface brief"
        "show env all"            ⇒ "show environment all"
        "show process cpu sorted" ⇒ "show processes cpu sorted"
        "get sys stat"            ⇒ "get system status"（FortiGate）
    查詢優先序：
        1. 沒有管線（|）過濾的完整輸出優先，其次才是「show xxx | i yyy」
        2. 同條件取第一個「非空、非錯誤訊息」的輸出
    """

    def __init__(self, text: str, header_re: re.Pattern, prompt_host: str = ""):
        self.text = text
        self.prompt_host = prompt_host
        self._cache: Dict[Tuple, str] = {}
        self._entries: List[Tuple[Tuple[str, ...], bool, int, int]] = []
        heads = list(header_re.finditer(text))
        for i, m in enumerate(heads):
            end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
            base, pipe, _ = m.group("cmd").lower().partition("|")
            self._entries.append((tuple(base.split()), bool(pipe), m.end(), end))

    def __len__(self) -> int:
        return len(self._entries)

    @staticmethod
    def _abbrev_match(typed: Tuple[str, ...], full: Tuple[str, ...]) -> bool:
        """
        typed 每個字都是 full 對應字的前綴，字數相同（「sh ip int b」⇒「show ip interface brief」）。
        允許縮寫到 1 個字母：縮寫有歧義時設備會回「% Ambiguous command」，該輸出已被 CLI_ERROR_RE
        排除；設備接受的縮寫在該層級一定唯一，所以只要字首相符就是同一個指令。
        """
        return len(typed) == len(full) and all(f.startswith(t) for t, f in zip(typed, full))

    def get(self, *commands: str) -> str:
        """依序嘗試多個指令名稱，回傳第一個找到的輸出；皆無則回傳空字串。"""
        key = commands
        if key in self._cache:
            return self._cache[key]
        wanted = [tuple(c.lower().split()) for c in commands]
        result = ""
        for want_pipe in (False, True):
            for full in wanted:
                for toks, has_pipe, start, end in self._entries:
                    if has_pipe != want_pipe or not self._abbrev_match(toks, full):
                        continue
                    out = self.text[start:end].strip()
                    if out and not CLI_ERROR_RE.match(out):
                        result = out
                        break
                if result:
                    break
            if result:
                break
        self._cache[key] = result
        return result

    def find_all(self, prefix: str) -> List[Tuple[Tuple[str, ...], str]]:
        """
        帶參數的指令：找出所有「前綴相符、後面還有參數」的輸出（可縮寫），回傳 [(參數, 輸出)]。
        例：find_all("diagnose hardware deviceinfo nic") → [(("port1",), "..."), (("port2",), "...")]
        """
        want = tuple(prefix.lower().split())
        found = []
        for toks, has_pipe, start, end in self._entries:
            if has_pipe or len(toks) <= len(want) or not self._abbrev_match(toks[:len(want)], want):
                continue
            out = self.text[start:end].strip()
            if out and not CLI_ERROR_RE.match(out):
                found.append((toks[len(want):], out))
        return found


def build_prompt_index(text: str) -> Optional[CommandIndex]:
    """
    自動找出 CLI 提示符（出現最多次的「行首 hostname#」）並建立索引。
    只認行首提示符，所以 PuTTY 貼上的「明文指令清單」（前面沒有提示符）不會被誤認。
    """
    # 提示符在 Log 開頭就會大量出現，只統計前 2 MB（10 MB 檔案約省 30 ms）；找不到才掃全文
    counts = (Counter(PROMPT_CANDIDATE_RE.findall(text, 0, DETECT_WINDOW))
              or Counter(PROMPT_CANDIDATE_RE.findall(text)))
    if not counts:
        return None
    host = counts.most_common(1)[0][0]
    header = re.compile(rf"^{re.escape(host)}[#>][ \t]*(?P<cmd>[^\n]*)", re.M)
    return CommandIndex(text, header, prompt_host=host)


# ==============================================================================
# 4. 資料容器
# ==============================================================================

@dataclass
class Unit:
    """一台實體設備：單機 / Stack 成員 / HA 機箱。"""
    member_id: int
    model: str = "Unknown"
    serial: str = "Unknown"
    eth_mac: str = "N/A"
    ha_state: str = ""            # HA 狀態（Active / Standby Hot…），非 HA 為空字串
    rmi_ip: str = ""              # C9800 RMI IP（redun-management）
    is_local: bool = True         # False = HA 對端機箱（本 Log 看不到它的 CPU / Memory）
    extra: Dict[str, str] = field(default_factory=dict)   # 該台專屬欄位（例：VSF Role），覆蓋設備層級值


@dataclass
class DeviceInfo:
    """單份 Log 解析出的設備層級資訊（Stack / HA 成員共用）。"""
    hostname: str = "Unknown"
    oob_ip: str = "N/A"
    firmware: str = "N/A"
    cpu: str = "N/A"
    memory: str = "N/A"
    device_type: str = "Unknown"
    eth_mac: str = "N/A"
    ha_role: str = ""             # 非 C9800 HA 的 WLC 顯示用（例：Standalone）
    is_stack: bool = False
    is_ha: bool = False


@dataclass
class IfaceIP:
    """running-config 中一筆介面 IP 設定。"""
    iface: str
    ip: str
    prefix: int                   # 0 = 未知
    secondary: bool


def parse_interface_ips(config: str) -> List[IfaceIP]:
    """
    逐「interface 區塊」解析 IP（不要用 re.S 的 .*? 找整份設定，會跨到下一個介面抓錯 IP）。
    同名介面只取第一次出現（Log 內可能同時有 running / startup / show tech 多份設定）。
    """
    result, seen = [], set()
    for m in IFACE_BLOCK_RE.finditer(config):
        name = m.group(1)
        if name.lower() in seen:
            continue
        seen.add(name.lower())
        for ip, cidr, mask, rest in IP_LINE_RE.findall(m.group(2)):
            prefix = int(cidr) if cidr else 0
            if mask:
                try:
                    prefix = ipaddress.IPv4Network(f"0.0.0.0/{mask}").prefixlen
                except ValueError:
                    prefix = 0
            result.append(IfaceIP(name, ip, prefix, "secondary" in rest))
    return result


# ==============================================================================
# 5. 解析器基礎類別（BaseParser）
# ==============================================================================

class BaseParser:
    """
    所有解析器的共用父類別（Template Method）。

    run_all() 固定解析順序；各平台子類別只覆寫格式不同的步驟。
    指令輸出一律透過 self.cmd() 取得（CommandIndex，支援縮寫與 show tech 備援）。
    """

    DEVICE_TYPE = "Unknown"
    TECH_FALLBACK = True          # 找不到提示符指令時，改找 show tech 區段
    SYSLOG_NEWEST_FIRST = False   # 設備輸出 show logging 的順序：IOS / NX-OS 為舊 → 新；AireOS 為新 → 舊（報表一律新 → 舊）

    def __init__(self, content: str, source: str = "", index: Optional[CommandIndex] = None):
        self.content = content
        self.source = source                      # 來源檔名（Excel Source File）
        self.info = DeviceInfo(device_type=self.DEVICE_TYPE)
        self.units: List[Unit] = []
        self.fan_status = "正常"
        self.pwr_status = "正常"
        self.syslog = ""
        self.extra: Dict[str, str] = {}           # 廠牌專屬欄位（Aruba Info / Fortigate Info）
        self.failed: List[str] = []               # 解析失敗的欄位與原因（run_all）
        self.idx = index or self._build_index()
        self._tech_idx: Optional[CommandIndex] = None
        self.ver_sec = self.cmd("show version")
        self.inv_sec = self.cmd("show inventory")

    # ── 指令區塊存取 ─────────────────────────────────────────────────────────
    def _build_index(self) -> CommandIndex:
        return build_prompt_index(self.content) or CommandIndex(self.content, TECH_SECTION_RE)

    def cmd(self, *commands: str) -> str:
        """取指令輸出：先查提示符索引，再查 show tech 區段（延遲建立）。"""
        out = self.idx.get(*commands)
        if out or not self.TECH_FALLBACK:
            return out
        if self._tech_idx is None:
            self._tech_idx = CommandIndex(self.content, TECH_SECTION_RE)
        return self._tech_idx.get(*commands)

    # ── 解析流程 ─────────────────────────────────────────────────────────────
    # 依序執行的解析步驟：（方法, 欄位名稱）；後面的步驟會用到前面的結果，不要調換順序
    STEPS = (("_parse_hostname", "Hostname"), ("_parse_oob", "OOB IP"), ("_parse_firmware", "韌體版本"),
             ("_parse_cpu", "CPU"), ("_parse_memory", "記憶體"), ("_parse_inventory", "型號 / 序號"),
             ("_parse_env", "風扇 / 電源"), ("_parse_syslog", "System Log"), ("_parse_eth_mac", "Ethernet MAC"),
             ("_parse_extra", "廠牌專屬欄位"))

    def run_all(self) -> "BaseParser":
        """解析全部欄位。某個欄位的輸出異常時，只有該欄位沒有值並記在 self.failed，設備照樣列在報表。"""
        for method, label in self.STEPS:
            try:
                getattr(self, method)()
            except Exception as e:
                self.failed.append(f"{label}（{type(e).__name__}: {e}）")
                if method == "_parse_inventory" and not self.units:
                    self.units.append(Unit(1))
                elif method == "_parse_env":          # 沒有判斷出來就不能寫「正常」
                    self.fan_status = self.pwr_status = "N/A"
        return self

    # ── Hostname：running-config → 提示符 ────────────────────────────────────
    def _parse_hostname(self):
        self.info.hostname = (rsearch(r"^hostname\s+(\S+)", self.content)
                              or self.idx.prompt_host or "Unknown")

    # ── OOB IP：依序嘗試各策略，第一個成功者為準 ────────────────────────────
    def _parse_oob(self):
        cfg = self.cmd("show running-config") or self.content
        ips = parse_interface_ips(cfg)
        for strategy in self._oob_strategies():
            ip = strategy(ips, cfg)
            if ip:
                self.info.oob_ip = ip
                return

    def _oob_strategies(self) -> tuple:
        return (self._oob_mgmt_port, self._oob_filename_hint, self._oob_default_gateway,
                self._oob_ip_brief, self._oob_first_svi)

    @staticmethod
    def _oob_mgmt_port(ips: List[IfaceIP], cfg: str) -> Optional[str]:
        """A. 專用管理埠（Gi0/0、mgmt0…），排除 /30、/31 P2P 位址。"""
        for x in ips:
            if MGMT_IFACE_RE.match(x.iface) and not x.secondary and x.prefix < 30:
                return x.ip
        return None

    def _oob_filename_hint(self, ips: List[IfaceIP], cfg: str) -> Optional[str]:
        """B. 檔名中的 IP（工程師實際連線的位址）若有設定在設備上，即為管理 IP。"""
        configured = {x.ip for x in ips}
        return next((ip for ip in ips_in_text(self.source) if ip in configured), None)

    @staticmethod
    def _oob_default_gateway(ips: List[IfaceIP], cfg: str) -> Optional[str]:
        """C. 預設閘道 / 預設路由的下一跳所在網段的介面 IP（以子網路計算，不再只比前三段）。"""
        gw = (rsearch(rf"^ip default-gateway[ \t]+({IPV4})", cfg)
              or rsearch(rf"^ip route[ \t]+(?:vrf[ \t]+\S+[ \t]+)?0\.0\.0\.0(?:/0|[ \t]+0\.0\.0\.0)[ \t]+({IPV4})", cfg))
        if not gw:
            return None
        try:
            gw_ip = ipaddress.ip_address(gw)
            for x in ips:
                if x.prefix and gw_ip in ipaddress.ip_interface(f"{x.ip}/{x.prefix}").network:
                    return x.ip
        except ValueError:                                  # 設定中有非法位址時略過此策略
            pass
        return None

    def _oob_ip_brief(self, ips: List[IfaceIP], cfg: str) -> Optional[str]:
        """D. show ip interface brief 第一個有效 Vlan IP。"""
        for line in self.cmd("show ip interface brief").splitlines():
            if "vlan" in line.lower() and "unassigned" not in line:
                ip = rsearch(rf"({IPV4})", line)
                if ip and ip != "0.0.0.0":
                    return ip
        return None

    @staticmethod
    def _oob_first_svi(ips: List[IfaceIP], cfg: str) -> Optional[str]:
        """E. running-config 第一個 Vlan SVI 的 IP（最後備案）。"""
        return next((x.ip for x in ips if x.iface.lower().startswith("vlan")), None)

    # ── 共用：CPU 五分鐘平均 ─────────────────────────────────────────────────
    def _cpu_five_min(self) -> Optional[str]:
        sec = self.cmd("show processes cpu sorted", "show processes cpu")
        val = rsearch(r"five minutes:\s*(\d+)%", sec) or rsearch(r"five minutes:\s*(\d+)%", self.content)
        return f"{val}%" if val else None

    # ── 共用：Catalyst（IOS-XE Switch / C9800）記憶體 ───────────────────────
    PLATFORM_MEM_RE = re.compile(r"System memory:\s*(\d+)K total,\s*(\d+)K used,\s*(\d+)K free", re.I)
    POOL_MEM_RE = re.compile(r"Processor Pool Total:\s*(\d+)\s+Used:\s*(\d+)(?:\s+Free:\s*(\d+))?", re.I)

    def _catalyst_memory(self) -> Optional[str]:
        """
        依優先序只取「一個」來源，取到即回傳：
          1. show processes memory platform sorted（縮寫 show process memory platform sorted 亦可）
             System memory: 15838712K total, 4801984K used, 11036728K free
          2. show processes memory sorted
             Processor Pool Total: 1673524924 Used: 486160144 Free: 1187364780
          3. 備援：以上兩個指令都沒收集時（例：C2960 / C1000 / C9200L 的
             「show processes memory | i Pool Total」），沿用 Processor Pool 格式，避免整欄變 N/A
        """
        m = self.PLATFORM_MEM_RE.search(self.cmd("show processes memory platform sorted"))
        if m:
            t, u, f = (int(x) for x in m.groups())
            return self.format_mem(f"{t}K", f"{u}K", f"{f}K", round(u / t * 100, 1) if t else 0)

        m = (self.POOL_MEM_RE.search(self.cmd("show processes memory sorted"))
             or self.POOL_MEM_RE.search(self.cmd("show processes memory") or self.content))
        if m:
            t, u = int(m.group(1)), int(m.group(2))
            f = int(m.group(3)) if m.group(3) else t - u
            return self.format_mem(t, u, f, round(u / t * 100, 1) if t else 0)
        return None

    # ── 預設實作（子類別覆寫）───────────────────────────────────────────────
    def _parse_firmware(self): pass
    def _parse_cpu(self): pass
    def _parse_memory(self): pass
    def _parse_inventory(self): pass
    def _parse_env(self): pass
    def _parse_extra(self): pass

    def _parse_syslog(self):
        """
        等級 0~4 Syslog（保留時間戳記）：
          先用「%」開頭的 Regex 快速定位訊息，再用 rfind 往回取同一行的行首前綴；
          前綴含 hh:mm:ss 才當作時間戳記（排除設定檔等非 Log 行的雜訊前綴）。
        依指令輸出分段（show logging、show logging nvram…），再交給 merge_syslog 依時間合併、由新到舊輸出。
        """
        text, starts = self.content, self._section_starts()
        groups: Dict[int, List[Tuple[str, str]]] = {}
        for m in SYSLOG_REGEX.finditer(text):
            prefix = NXOS_VDC_TAG_RE.sub("", text[text.rfind("\n", 0, m.start()) + 1:m.start()])
            groups.setdefault(bisect_right(starts, m.start()), []).append(
                (prefix if TIMESTAMP_RE.search(prefix) else "", m.group(0)))
        if self.SYSLOG_NEWEST_FIRST:
            for g in groups.values():
                g.reverse()                           # merge_syslog 需要每段「舊 → 新」
        self.syslog = merge_syslog(groups.values(), SYSLOG_KEEP, EXCLUDE_LOG_PREFIXES, self._log_clock())

    def _section_starts(self) -> List[int]:
        """每個指令輸出的起點（提示符與 show tech 區段）。"""
        return sorted({start for _toks, _pipe, start, _end in self.idx._entries}
                      | {m.end() for m in TECH_SECTION_RE.finditer(self.content)})

    def _log_clock(self) -> Optional[datetime]:
        """show clock 的日期時間（例：10:36:00.054 TW Sun Dec 20 2026）：沒有年份的 Syslog 以它推算。"""
        m = re.search(r"(\d{1,2}):(\d{2}):(\d{2})\S*\s+\S+\s+\w{3}\s+([A-Z][a-z]{2})\s+(\d{1,2})\s+(\d{4})", self.cmd("show clock"))
        if not m or m.group(4) not in LOG_MONTHS:
            return None
        return _date_or_none(int(m.group(6)), (LOG_MONTHS[m.group(4)], *map(int, m.group(5, 1, 2, 3))))

    def _parse_eth_mac(self):
        """IOS / IOS-XE：show version 的 Base Ethernet MAC Address。"""
        mac = rsearch(r"Base\s+Ethernet\s+MAC\s+Address\s*[:\s]+([0-9a-fA-F:.]{11,17})", self.content)
        if mac:
            self.info.eth_mac = mac

    @staticmethod
    def format_mem(total, used, free, pct) -> str:
        return f"Total：{total} | Used：{used} | Free：{free} ({pct}%)"

    # ── Excel 資料列 ─────────────────────────────────────────────────────────
    def _ha_role_text(self, u: Unit) -> str:
        if not u.ha_state:
            return self.info.ha_role or "Standalone"
        text = f"{u.ha_state} (Chassis {u.member_id})"
        return f"{text}｜RMI {u.rmi_ip}" if u.rmi_ip else text

    def generate_rows(self) -> List[Dict]:
        """
        每台實體設備（Unit）一列。私有欄位（底線開頭）供合併 / 排序使用，不輸出到 Excel：
          _group    同一邏輯設備（Stack 或 HA Pair）的群組鍵
          _kind     stack / ha：非首列的「○」呈現方式不同
          _order    群組內排序（HA：Active 優先）
          _ha_key   HA 機箱 MAC，用於跨檔案去重（Active log + Standby log）
          _ha_local 此列資料是否來自該機箱本身的 Log（去重時優先保留）
        """
        units = self.units
        if not units:                       # 例：AireOS 的 AP 指令片段檔，不列出設備
            return []
        if self.info.is_ha:
            kind = "ha"
            group = "HA:" + "|".join(sorted(self._unit_key(u) or self.source for u in units))
            order_of = lambda u: (0 if u.ha_state.lower().startswith(ACTIVE_ROLES) else 1, u.member_id)
        else:
            kind, group = "stack", f"FILE:{self.source}:{id(self)}"
            order_of = lambda u: (0, u.member_id)

        units = sorted(units, key=order_of)
        rows = []
        for i, u in enumerate(units):
            first = (i == 0)
            if self.info.is_ha:
                mac = u.eth_mac
            else:
                mac = u.eth_mac if u.eth_mac != "N/A" else (self.info.eth_mac if first else MARK)
            row = {
                "Hostname":         self.info.hostname,
                "HA Role":          self._ha_role_text(u),
                "Model":            u.model,
                "OOB IP":           self.info.oob_ip,
                "Ethernet MAC":     mac,
                "Serial Number":    u.serial,
                "Firmware Version": self.info.firmware,
                "CPU Usage":        self.info.cpu if u.is_local else "N/A",
                "Memory Usage":     self.info.memory if u.is_local else "N/A",
                "Fan Status":       self.fan_status,
                "Power Status":     self.pwr_status,
                "System Log":       self.syslog if u.is_local else "",
                "Source File":      self.source,
                "_device_type":     self.info.device_type,
                "_group":           group,
                "_kind":            kind,
                "_order":           order_of(u),
                "_ha_key":          self._unit_key(u) if self.info.is_ha else "",
                "_ha_local":        u.is_local,
            }
            row.update(self.extra)
            row.update(u.extra)
            rows.append(row)
        return rows

    @staticmethod
    def _unit_key(u: Unit) -> str:
        """HA 成員的跨檔去重鍵：機箱 MAC（C9800），沒有 MAC 時用序號（FortiGate）。"""
        return mac_key(u.eth_mac) or (u.serial if u.serial not in ("Unknown", "N/A", "") else "")


# ==============================================================================
# 6. IOS / IOS-XE Switch 解析器（含 Stack）
# ==============================================================================

class IOSSwitchParser(BaseParser):
    """
    Catalyst C2960 / C1000 / C3850 / C9200 / C9300 / C9500。

    Stack 判定：show version 末端的成員表格（所有 IOS 平台皆有，C2960 不支援 show switch）
        Switch Ports Model              SW Version        SW Image
        *    1 52    C9200L-48T-4X      17.09.08          CAT9K_LITE_IOSXE
             2 52    C9200L-48T-4X      17.09.08          CAT9K_LITE_IOSXE
    成員數 > 1 即為 Stack；各成員序號從 show inventory 的 NAME:"Switch N" / NAME:"N" 取得。
    """

    DEVICE_TYPE = "Switch"
    STACK_TABLE_RE = re.compile(r"^\*?[ \t]+(\d+)[ \t]+\d+[ \t]+(\S+)[ \t]+(\S+)", re.M)

    def _parse_firmware(self):
        # 版本號由 _parse_inventory 從成員表格取得；無表格時備援取 "Version X"
        self.info.firmware = rsearch(r"\bVersion\s+([^\s,]+)", self.ver_sec, default="N/A")

    def _parse_cpu(self):
        self.info.cpu = self._cpu_five_min() or "N/A"

    def _parse_memory(self):
        self.info.memory = self._catalyst_memory() or "N/A"

    def _parse_inventory(self):
        members = self.STACK_TABLE_RE.findall(self.ver_sec)     # [(sid, model, version)]
        if not members:
            self.units.append(Unit(1))
            return
        self.info.is_stack = len(members) > 1
        for sid, model, version in members:
            self.info.firmware = version                        # 所有成員版本一致
            sn = rsearch(rf'NAME:\s*"(?:Switch\s*)?{sid}".*?PID:\s*\S+.*?SN:\s*(\S+)',
                         self.inv_sec, flags=re.S | re.I)
            self.units.append(Unit(int(sid), model, sn.strip(",") if sn else "Unknown"))

    def _parse_env(self):
        """
        show environment all（常見縮寫 show env all）逐行判斷。
        C1000 只有「Power Supply Status: Good」聲明行，出現即視為電源正常。
        """
        sec = self.cmd("show environment all", "show environment")
        fan_bad, pwr_bad = classify_env_lines(sec)
        if re.search(r"Power Supply Status:\s*Good", sec, re.I):
            pwr_bad = False
        self.fan_status = "異常" if fan_bad else "正常"
        self.pwr_status = "異常" if pwr_bad else "正常"

    def _parse_eth_mac(self):
        """
        各 Stack 成員 MAC：show version 以「Switch 0N\\n-----」分段，
        每段有 Base Ethernet MAC + System Serial Number，以序號對應到成員。
        """
        mac_re = re.compile(r"Base\s+Ethernet\s+MAC\s+Address\s*[:\s]+"
                            r"((?:[0-9a-fA-F]{2}[:\-]){5}[0-9a-fA-F]{2}|"
                            r"[0-9a-fA-F]{4}\.[0-9a-fA-F]{4}\.[0-9a-fA-F]{4})", re.I)
        sn_map: Dict[str, str] = {}
        for block in re.split(r"\n(?=Switch\s+0*\d+\s*\n[-─]+)", self.ver_sec, flags=re.I):
            mac = mac_re.search(block)
            sn = rsearch(r"System\s+Serial\s+Number\s*[:\s]+(\S+)", block)
            if mac and sn:
                sn_map[sn.rstrip(",")] = mac.group(1)

        if not sn_map:                                           # 單機：直接取第一個 Base MAC
            m = mac_re.search(self.ver_sec)
            if m:
                self.info.eth_mac = m.group(1)
                if self.units:
                    self.units[0].eth_mac = self.info.eth_mac
            return
        for u in self.units:
            u.eth_mac = sn_map.get(u.serial.rstrip(","), u.eth_mac)
        first = min(self.units, key=lambda u: u.member_id)
        self.info.eth_mac = first.eth_mac if first.eth_mac != "N/A" else next(iter(sn_map.values()))


# ==============================================================================
# 7. NX-OS 解析器（Nexus N5K / N9K）
# ==============================================================================

class NexusParser(BaseParser):
    """Nexus：固定單機；N9K 版本為「NXOS: version」，N5K 為「system: version」。"""

    DEVICE_TYPE = "NX-OS"
    TECH_FALLBACK = False         # NX-OS show tech 格式不同，不建立 IOS show tech 備援索引

    def _oob_strategies(self) -> tuple:
        # N5K 常把管理 IP 設成 secondary（mgmt0 為 /30 P2P），插在檔名提示之後
        return (self._oob_mgmt_port, self._oob_filename_hint, self._oob_nxos_secondary,
                self._oob_default_gateway, self._oob_ip_brief, self._oob_first_svi)

    @staticmethod
    def _oob_nxos_secondary(ips: List[IfaceIP], cfg: str) -> Optional[str]:
        return next((x.ip for x in ips if x.secondary), None)

    def _parse_firmware(self):
        self.info.firmware = (rsearch(r"NXOS:\s+version\s+([^\s\[]+)", self.ver_sec)
                              or rsearch(r"system:\s+version\s+(\S+)", self.ver_sec)
                              or "Unknown")

    def _parse_cpu(self):
        """N9K：five minutes: X%；N5K 無此行 → CPU states 的 user% + kernel%。"""
        cpu = self._cpu_five_min()
        if not cpu:
            m = re.search(rf"CPU states\s*:\s*({NUM})%\s*user,\s*({NUM})%\s*kernel", self.content)
            cpu = f"{round(float(m.group(1)) + float(m.group(2)), 1)}%" if m else None
        self.info.cpu = cpu or "N/A"

    def _parse_memory(self):
        m = re.search(r"Memory usage:\s+(\d+)K total,\s+(\d+)K used", self.content)
        if m:
            t, u = int(m.group(1)), int(m.group(2))
            self.info.memory = self.format_mem(f"{t}K", f"{u}K", f"{t - u}K",
                                               round(u / t * 100, 1) if t else 0)

    def _parse_inventory(self):
        m = re.search(r'NAME:\s*"Chassis".*?PID:\s*(\S+).*?SN:\s*(\S+)', self.inv_sec, re.S | re.I)
        self.units.append(Unit(1, m.group(1).strip(","), m.group(2).strip(","))
                          if m else Unit(1, "N9K-Chassis", "Unknown"))

    def _parse_env(self):
        """
        show environment 分成 Fan / Power Supply 區段，各自判斷 Status 欄（溫度區段不列入）。
        官方範例狀態：ok、failure or missing、fail/shutdown、Shutdown（N9K 電源未供電）。
        """
        section, fan_bad, pwr_bad = "", False, False
        for line in self.cmd("show environment").splitlines():
            # 區段標頭為「Fan:」或欄位標題「Fan    Model …」；資料列「Fan-1 …」「Fan1(sys_fan1)」不是標頭
            head = re.match(r"^(Fan|Power Supply|Temperature|Power Usage Summary)(?=\s*:|\s{2,}|\s*$)", line)
            if head:
                section = head.group(1)
                continue
            if ENV_BAD_REGEX_NXOS.search(line):
                psu_fan = section == "Fan" and re.match(r"\s*Fan_in_PS", line, re.I)
                fan_bad |= section == "Fan" and not psu_fan      # 電源內建風扇隨電源 Shutdown，歸類為電源
                pwr_bad |= section == "Power Supply" or bool(psu_fan)
        self.fan_status = "異常" if fan_bad else "正常"
        self.pwr_status = "異常" if pwr_bad else "正常"

    def _parse_eth_mac(self):
        """vPC local system-mac → mgmt0 的 bia（NX-OS 為 aabb.cc00.0001 格式）。"""
        mac = (rsearch(r"vPC\s+local\s+system-mac\s*[:\s]+([0-9a-fA-F:.]{14,17})", self.cmd("show vpc role"))
               or rsearch(r"^mgmt0 is[^\n]*\n(?:[^\n]*\n){0,3}?[^\n]*address:\s*([0-9a-fA-F:.]{14,17})",
                          self.content))
        if mac:
            self.info.eth_mac = mac_format(mac, upper=False)


# ==============================================================================
# 8. C9800 WLC 解析器（IOS-XE，含 HA SSO）
# ==============================================================================

class WLCParser(BaseParser):
    """
    Cisco Catalyst 9800 / EWC。

    HA SSO 判定依據（Cisco 官方 HA SSO 文件）：
      show chassis             列出 HA Pair 兩台機箱的 Role / MAC，「*」為目前登入的本機
      show redundancy states   my state / peer state（ACTIVE、STANDBY HOT…）
      show redundancy          Operating Redundancy Mode = sso、Hardware Mode = Duplex
      show inventory           NAME:"Chassis 1" / "Chassis 2" 各自的 PID / SN
      redun-management …       各機箱的 RMI IP
    WMI（wireless management interface）為 HA Pair 共用的管理 IP；
    RMI 會以 secondary IP 形式出現在同一個 SVI，因此管理 IP 必須取 primary。
    """

    DEVICE_TYPE = "WLC"
    CHASSIS_ROW_RE = re.compile(
        r"^[ \t]*(?:(\*)[ \t]*)?(\d+)[ \t]+([A-Za-z]+)[ \t]+"
        r"([0-9a-fA-F]{4}\.[0-9a-fA-F]{4}\.[0-9a-fA-F]{4})\b", re.M
    )

    # ── OOB IP：WMI → Service Port → 通用策略 ────────────────────────────────
    def _oob_strategies(self) -> tuple:
        return (self._oob_wmi, self._oob_mgmt_port) + super()._oob_strategies()[1:]

    @staticmethod
    def _oob_wmi(ips: List[IfaceIP], cfg: str) -> Optional[str]:
        wmi = rsearch(r"^wireless management interface\s+(\S+)", cfg)
        if wmi:
            return next((x.ip for x in ips if x.iface.lower() == wmi.lower() and not x.secondary), None)
        return None

    def _parse_firmware(self):
        self.info.firmware = rsearch(r"Cisco IOS XE Software, Version\s+([^\s,]+)",
                                     self.ver_sec, default="Unknown")

    def _parse_cpu(self):
        self.info.cpu = self._cpu_five_min() or "N/A"

    def _parse_memory(self):
        self.info.memory = self._catalyst_memory() or "N/A"

    # ── 硬體 / HA ────────────────────────────────────────────────────────────
    def _chassis_inventory(self, chassis: List[Tuple[str, str, str, str]]) -> Dict[int, Tuple[str, str]]:
        """
        show inventory → {機箱編號: (PID, SN)}。
        C9800 為 NAME:"Chassis 1" / "Chassis 2"；EWC（AP 內建 WLC）HA 時兩筆都叫 NAME:"Chassis"，
        沒有編號 → 以 show version 的 Processor board ID 認出本機那一筆，其餘依序分給對端。
        """
        inv: Dict[int, Tuple[str, str]] = {}
        unnumbered: List[Tuple[str, str]] = []
        for n, pid, sn in re.findall(
                r'NAME:\s*"Chassis(?:\s+(\d+))?"[^\n]*\n\s*PID:\s*([^\s,"]+)[^\n]*?SN:\s*([^\s,"]*)',
                self.inv_sec):
            if n:
                inv.setdefault(int(n), (pid, sn or "Unknown"))
            else:
                unnumbered.append((pid, sn or "Unknown"))
        if not unnumbered:
            return inv
        board_id = rsearch(r"Processor board ID\s+(\S+)", self.ver_sec)
        local_num = next((int(num) for star, num, _r, _m in chassis if star), 1)
        local = next((e for e in unnumbered if e[1] == board_id), unnumbered[0])
        inv.setdefault(local_num, local)
        unnumbered.remove(local)
        for _star, num, _r, _m in chassis:
            if int(num) not in inv and unnumbered:
                inv[int(num)] = unnumbered.pop(0)
        return inv

    def _parse_inventory(self):
        """HA 判定（show chassis 有兩台，或 SSO + Duplex），再把型號 / 序號 / MAC / RMI IP 配到每一台機箱。"""
        chassis = self.CHASSIS_ROW_RE.findall(self.cmd("show chassis"))   # [(*, num, role, mac)]
        inv = self._chassis_inventory(chassis)

        red_states = self.cmd("show redundancy states")
        red = self.cmd("show redundancy")
        my_state = rsearch(r"^\s*my state\s*=\s*\d+\s*-\s*(.+?)\s*$", red_states)
        peer_state = rsearch(r"^\s*peer state\s*=\s*\d+\s*-\s*(.+?)\s*$", red_states)
        sso_duplex = (rsearch(r"Operating Redundancy Mode\s*=\s*(\S+)", red, default="").lower() == "sso"
                      and rsearch(r"Hardware Mode\s*=\s*(\S+)", red, default="").lower() == "duplex")
        self.info.is_ha = len(chassis) >= 2 or sso_duplex

        if not self.info.is_ha:
            pid, sn = inv[min(inv)] if inv else ("Unknown-C9800", "Unknown")
            self.units.append(Unit(1, pid, sn))
            return

        # RMI：redun-management interface Vlan17 chassis 1 address A chassis 2 address B
        rmi_line = rsearch(r"^redun-management interface\s+\S+(.*)$", self.content, default="")
        rmi = {int(n): ip for n, ip in re.findall(r"chassis\s+(\d+)\s+address\s+(\S+)", rmi_line)}
        local_model = next((pid for pid, _ in inv.values()), "Unknown-C9800")

        if not chassis:                         # 只有 redundancy 資訊：僅能列出本機
            self.units.append(Unit(1, *inv.get(1, (local_model, "Unknown")),
                                   ha_state=title_state(my_state or "HA"), rmi_ip=rmi.get(1, "")))
            return

        for star, num, role, mac in chassis:
            n, local = int(num), bool(star)
            state = my_state if local else peer_state
            pid, sn = inv.get(n, (local_model, "N/A"))    # HA SSO 兩台必須同型號
            self.units.append(Unit(
                member_id=n, model=pid, serial=sn, eth_mac=mac_format(mac),
                ha_state=title_state(state or role), rmi_ip=rmi.get(n, ""), is_local=local,
            ))

        # Standby 的管理 SVI 只顯示自己的 RMI（WMI 由 Active 持有），此時 OOB IP 改用 Active 的 RMI，
        # 避免 HA 首列（Active）掛上 Standby 的位址
        active = next((u for u in self.units if u.ha_state.lower().startswith("active")), None)
        if active and not active.is_local and active.rmi_ip and self.info.oob_ip in rmi.values():
            self.info.oob_ip = active.rmi_ip

    def _parse_env(self):
        """非 Normal 且非「Fan Speed N%」（C9800 正常轉速狀態）的行才判定為異常。"""
        f_bad = p_bad = False
        for line in self.cmd("show environment all").splitlines():
            if not line.strip() or "Normal" in line or WLC_FAN_SPEED_RE.search(line):
                continue
            f_bad |= "Fan" in line
            p_bad |= "Power" in line or "PSU" in line
        self.fan_status = "異常" if f_bad else "正常"
        self.pwr_status = "異常" if p_bad else "正常"

    # ── AP 解析 ──────────────────────────────────────────────────────────────
    def parse_ap_summary(self) -> List[Dict]:
        """
        show ap summary：AP Name 可能含空白，無法 split()；
        改用表頭各欄的字元起始位置切割每一列（Column Offset）。
        """
        lines = self.cmd("show ap summary").splitlines()
        hdr_i = next((i for i, l in enumerate(lines)
                      if re.search(r"AP\s+Name\s+.*AP\s+Model\s+.*Ethernet\s+MAC", l, re.I)), -1)
        mac_re = re.compile(r"(?:[\da-fA-F]{2}[:-]){5}[\da-fA-F]{2}|[\da-fA-F]{4}\.[\da-fA-F]{4}\.[\da-fA-F]{4}")
        results = []

        if hdr_i < 0:                               # 備援：逐行 Regex
            for line in lines:
                m = re.match(r"^(\S[\S ]*?)\s{2,}(\d+)\s+(\S+)\s+([\da-fA-F:.-]+)\s+"
                             rf"([\da-fA-F:.-]+)\s+({IPV4})", line)
                if m:
                    results.append({"ap_name": m.group(1).strip(), "ap_model": m.group(3),
                                    "eth_mac": m.group(4), "ip_address": m.group(6)})
            return results

        hdr = lines[hdr_i]
        col = lambda pat: (re.search(pat, hdr, re.I).start() if re.search(pat, hdr, re.I) else -1)
        c_slots, c_model, c_eth, c_ip = col(r"Slots"), col(r"AP\s+Model"), col(r"Ethernet\s+MAC"), col(r"IP\s+Address")

        for line in lines[hdr_i + 1:]:
            if not line.strip() or line.strip().startswith("-"):
                continue
            name = line[:c_slots if c_slots > 0 else c_model].strip()
            if not name:
                continue
            seg_model = line[c_model:c_eth] if c_eth > c_model else line[c_model:]
            seg_eth = line[c_eth:c_ip] if c_ip > c_eth else line[c_eth:]
            mac = mac_re.search(seg_eth)
            ip = re.search(IPV4, line[c_ip:]) if c_ip > 0 else None
            results.append({
                "ap_name": name,
                "ap_model": (seg_model.split() or ["Unknown"])[0],
                "eth_mac": mac.group(0) if mac else "N/A",
                "ip_address": ip.group(0) if ip else "N/A",
            })
        return results

    def parse_ap_config(self) -> Dict[str, Dict]:
        """show ap config general：以「Cisco AP Name :」切段，取 Serial 與 17.x 版本（截前三段）。"""
        results = {}
        for block in re.split(r"(?=Cisco AP Name\s*:)", self.cmd("show ap config general")):
            name = rsearch(r"\ACisco AP Name\s*:\s*(.+)", block)
            if not name:
                continue
            fw = rsearch(r"Software Version\s*:\s*(17\.\S+)", block, default="N/A")
            results[name] = {
                "serial":   rsearch(r"AP Serial Number\s*:\s*(\S+)", block, default="N/A"),
                "firmware": truncate_ap_firmware(fw),
            }
        return results

    def get_ap_rows(self) -> List[Dict]:
        """以 AP Name 合併 summary（Model / MAC / IP）與 config general（Serial / 版本）。"""
        config = self.parse_ap_config()
        return [dict(ap, serial=config.get(ap["ap_name"], {}).get("serial", "N/A"),
                     firmware=config.get(ap["ap_name"], {}).get("firmware", "N/A"))
                for ap in self.parse_ap_summary()]


# ==============================================================================
# 9. AireOS WLC 解析器（2504 / 3504 / 5520）
# ==============================================================================

AIREOS_FAN_RPM_RE = re.compile(r"^(\d+)\s*rpm\b", re.I)


def aireos_fan_state(value: str) -> str:
    """
    AireOS show sysinfo 的「Fan Status」有兩種格式：
      - 「OK」：5508 / 5520 / 8540 / 3504 等（Cisco WLC Command Reference 8.5 show sysinfo 範例）
      - 「3500 rpm」：2504 顯示風扇轉速，轉速 > 0 即正常；0 rpm 代表風扇停轉 → 異常
    其他文字（Fail / Not OK 等）一律判為異常。
    """
    v = value.strip()
    m = AIREOS_FAN_RPM_RE.match(v)
    if m:
        return "正常" if int(m.group(1)) > 0 else "異常"
    return "正常" if re.match(r"OK\b", v, re.I) else "異常"


class AireOSParser(BaseParser):
    """
    AireOS 提示符固定為「(名稱) >」，資料主要來自 show sysinfo：
      Hostname / OOB IP / Firmware / CPU / Fan / 溫度 / MAC / Redundancy Mode
    AP：show ap join stats summary all（只取 Joined）+ show ap inventory all（PID / SN）
    """

    DEVICE_TYPE = "AireOS-WLC"
    TECH_FALLBACK = False
    SYSLOG_NEWEST_FIRST = True    # AireOS show logging 最新的在最上面

    def __init__(self, content: str, source: str = "", index: Optional[CommandIndex] = None):
        super().__init__(content, source, index)
        self.sysinfo_sec = self.cmd("show sysinfo")

    def _build_index(self) -> CommandIndex:
        host = rsearch(r"^\(([^)\n]+)\)[ \t]*>", self.content, default="")
        return CommandIndex(self.content, AIREOS_PROMPT_RE, prompt_host=host)

    def _sys(self, field_name: str, value_re: str = r"(\S+)") -> Optional[str]:
        """show sysinfo 的「欄位名稱.......... 值」格式。"""
        return rsearch(rf"{field_name}[.\s]+{value_re}", self.sysinfo_sec)

    def _parse_hostname(self):
        self.info.hostname = self._sys("System Name") or self.idx.prompt_host or "Unknown"

    def _parse_oob(self):
        self.info.oob_ip = self._sys("IP Address", r"([\d.]+)") or "N/A"

    def _parse_firmware(self):
        self.info.firmware = self._sys("Product Version", r"([\d.]+)") or "Unknown"
        mode = self._sys("Redundancy Mode")
        self.info.ha_role = "Standalone" if not mode or mode.lower() == "disabled" else f"HA ({mode})"

    def _parse_cpu(self):
        """show sysinfo 的 CPU Average Usage；部分機型 / 版本沒有此欄，改取 show cpu 的 Current CPU load。"""
        val = self._sys("CPU Average Usage", r"(\d+)") or rsearch(
            r"Current CPU(?:\(s\))? load\s*:\s*([\d.]+)\s*%", self.cmd("show cpu"))
        self.info.cpu = f"{val}%" if val else "N/A"

    def _parse_memory(self):
        sec = self.cmd("show memory statistics")
        total = rsearch(r"Total System Memory[.:\s]+(\d+)\s*bytes", sec)
        used = rsearch(r"Used System Memory[.:\s]+(\d+)\s*bytes", sec)
        free = rsearch(r"Free System Memory[.:\s]+(\d+)\s*bytes", sec)
        if total and used:
            t, u = int(total), int(used)
            f = int(free) if free else t - u
            self.info.memory = self.format_mem(t, u, f, round(u / t * 100, 1) if t else 0)

    def _parse_inventory(self):
        m = re.search(r'NAME:\s*"Chassis".*?PID:\s*([\w-]+).*?SN:\s*(\w+)', self.inv_sec, re.S | re.I)
        if m:
            self.units.append(Unit(1, m.group(1), m.group(2)))
        elif self.info.firmware != "Unknown":
            self.units.append(Unit(1, "WLC (AireOS)", "Unknown"))
        # firmware 也是 Unknown：代表只是 AP 指令片段檔，不列出任何設備

    def _parse_env(self):
        """
        Fan Status：見 aireos_fan_state()（OK 或「N rpm」轉速，2504 顯示轉速）。
        電源：show sysinfo 的「Power Supply N ... Present, OK」（5520 / 8540 等雙電源機型），
              Present 但不是 OK 即異常；Absent（未安裝）不算異常。
              另外 Internal / Mgig / External 任一溫度超過 Alarm 上限 → 電源異常。
        """
        fan = self._sys("Fan Status", r"([^\n]+)")
        if fan:
            self.fan_status = aireos_fan_state(fan)
        pwr_bad = any(not re.match(r"OK\b", state.strip(), re.I) for state in
                      re.findall(r"^Power Supply \d+[.\s]+Present\s*,\s*([^\n]*)$", self.sysinfo_sec, re.M | re.I))
        for limit_key, temp_key in (("Internal Temp Alarm Limits", "Internal Temperature"),
                                    ("Mgig Temp Alarm Limits", "Mgig Temperature"),
                                    ("External Temp Alarm Limits", "External Temperature")):
            limit = self._sys(re.escape(limit_key), r"[-\d]+\s+to\s+(\d+)\s*C")
            temp = self._sys(re.escape(temp_key), r"\+?(\d+)\s*C")
            if limit and temp and int(temp) > int(limit):
                pwr_bad = True
                break
        self.pwr_status = "異常" if pwr_bad else "正常"

    def _parse_eth_mac(self):
        mac = self._sys("Burned-in MAC Address", r"([0-9a-fA-F:]{17})")
        if mac:
            self.info.eth_mac = mac

    def get_ap_rows(self) -> List[Dict]:
        """join stats（只取 Joined，Not Joined 不覆蓋已 Joined 的紀錄）+ inventory 補 PID / SN。"""
        wlc_fw = truncate_ap_firmware(self.info.firmware)     # AireOS AP 版本 = WLC 版本
        aps: Dict[str, Dict] = {}
        for line in self.cmd("show ap join stats summary all").splitlines():
            m = re.match(r"\s*([\da-f:]{17})\s+([\da-f:]{17})\s+(\S+)\s+([\d.]+)\s+(\S+)", line, re.I)
            if not m:
                continue
            name = m.group(3)
            joined = bool(re.search(r"\bJoined\b", line, re.I)) and not re.search(r"\bNot\s+Joined\b", line, re.I)
            if name in aps and aps[name]["joined"] and not joined:
                continue
            aps[name] = {"ap_name": name, "ap_model": "Unknown", "eth_mac": m.group(2),
                         "ip_address": m.group(4), "serial": "N/A", "firmware": wlc_fw, "joined": joined}

        for block in re.split(r"Inventory for ", self.cmd("show ap inventory all")):
            name = rsearch(r"\A\s*(\S+)", block)
            if name in aps:
                aps[name]["ap_model"] = rsearch(r"PID:\s*([\w-]+)", block, default=aps[name]["ap_model"])
                aps[name]["serial"] = rsearch(r"SN:\s*(\w+)", block, default=aps[name]["serial"])

        return [{k: v for k, v in ap.items() if k != "joined"} for ap in aps.values() if ap["joined"]]


# ==============================================================================
# 10. Aruba / HPE AOS-CX 解析器（6300 / 6400，含 VSF 堆疊）
# ==============================================================================

class ArubaParser(BaseParser):
    """
    AOS-CX show tech：區塊邊界為「*****\\nCommand : show X\\n*****」；終端機逐條輸入的 Log 則用提示符「SW# show X」。

    Switch Info（與 Cisco 共用欄位）：
      Hostname / 型號 / 序號 / CPU / Memory / MAC → show system
      韌體 → show version（去除 FL. 前綴）；管理 IP → interface mgmt 的 ip static
    Aruba Info（Aruba 專屬欄位）：
      VSF Role             → show vsf（Conductor / Standby / Member / Not Present），無 VSF = Standalone
      Part Number / Description → show system 的 Product Name、show module
      Active / Primary / Secondary Image → show version、show images
      Uptime / Last Reboot → show system 的 Up Time、show boot-history 上一次開機原因
      Max Temperature      → show environment 溫度表最高值
      Ports Up/Total       → show interface brief；NTP → show ntp status；Core Dumps → show core-dump all
    """

    DEVICE_TYPE = "Aruba"
    TECH_FALLBACK = False
    # show vsf 成員表：「1 aa:bb:cc:00:00:01 JL666A Conductor」；不在位的成員沒有 MAC：「4 JL662A Not Present」
    VSF_ROW_RE = re.compile(
        r"^[ \t]*(\d+)[ \t]+(?:((?:[0-9a-f]{2}:){5}[0-9a-f]{2})[ \t]+)?([A-Z0-9]{5,7})[ \t]*([^\n]*?)[ \t]*$",
        re.M | re.I,
    )

    def __init__(self, content: str, source: str = "", index: Optional[CommandIndex] = None):
        super().__init__(content, source, index)
        self.sys_sec = self.cmd("show system")
        self.env_sec = self.cmd("show environment")
        self.cfg_sec = self.cmd("show running-config")

    def _build_index(self) -> CommandIndex:
        idx = CommandIndex(self.content, ARUBA_SECTION_RE)
        return idx if len(idx) else (build_prompt_index(self.content) or idx)      # show tech → 終端機逐條輸入

    def _parse_hostname(self):
        self.info.hostname = rsearch(r"^Hostname\s*:\s*(\S+)", self.sys_sec, default="Unknown")

    def _parse_oob(self):
        ip = rsearch(rf"interface\s+mgmt\b.*?ip\s+static\s+({IPV4})/\d+", self.cfg_sec, flags=re.S | re.I)
        if ip:
            self.info.oob_ip = ip

    def _parse_firmware(self):
        self.info.firmware = rsearch(r"Version\s*:\s*(?:\w+\.)?([\d.]+)", self.ver_sec, flags=0, default="Unknown")
        images = self.cmd("show images")
        self.extra.update({
            "Active Image":    rsearch(r"^Active Image\s*:\s*(\S+)", self.ver_sec, default="N/A"),
            "Primary Image":   rsearch(r"Primary Image\s*\n-+\s*\nVersion\s*:\s*(\S+)", images, default="N/A"),
            "Secondary Image": rsearch(r"Secondary Image\s*\n-+\s*\nVersion\s*:\s*(\S+)", images, default="N/A"),
        })

    def _parse_cpu(self):
        val = rsearch(r"CPU Util\s*\(%\s*avg\s*5\s*min\)\s*:\s*(\d+)", self.sys_sec, flags=0)
        self.info.cpu = f"{val}%" if val else "N/A"

    def _parse_memory(self):
        val = rsearch(r"Memory Usage\s*\(%\)\s*:\s*(\d+)", self.sys_sec, flags=0)
        self.info.memory = f"Usage: {val}%" if val else "N/A"      # AOS-CX 只提供百分比

    def _parse_inventory(self):
        """
        型號：Product Name 前三段（JL667A 6300F 48G），與 Switch Info 分頁相同；
        VSF：show vsf 有兩台以上成員即視為堆疊，每台一列（序號由 show module 對應）。
        """
        name = rsearch(r"Product Name\s*:\s*([^\r\n]+)", self.sys_sec, flags=0) or ""
        parts = name.split()
        pid = " ".join(parts[:3]) if len(parts) >= 3 else (name or "Unknown-Aruba")
        sn = rsearch(r"Chassis Serial Nbr\s*:\s*(\S+)", self.sys_sec, flags=0, default="Unknown")
        self.extra.update({"Part Number": parts[0] if parts else "N/A",
                           "Description": " ".join(parts[1:]) or "N/A",
                           "VSF Role": "Standalone"})

        # show module：「1/1  JL667A  6300F 48G 4SFP56 Sw   SG00TEST01 Ready」→ 成員編號: (料號, 描述, 序號)
        modules: Dict[int, Tuple[str, str, str]] = {}
        for n, part, desc, serial, _status in re.findall(
                r"^(\d+)/\d+\s+(\S+)\s+(.+?)\s{2,}(\S+)\s+(\S+)\s*$", self.cmd("show module"), re.M):
            modules.setdefault(int(n), (part, desc.strip(), serial))

        vsf = self.cmd("show vsf")
        table = re.split(r"^-{3}[- ]*$", vsf, maxsplit=1, flags=re.M)
        members = self.VSF_ROW_RE.findall(table[1]) if len(table) > 1 else []
        if len(members) < 2:
            self.units.append(Unit(1, pid, sn))
            return

        self.info.is_stack = True
        for num, mac, sku, status in members:
            n = int(num)
            part, desc, m_sn = modules.get(n, (sku, "", "Unknown"))
            model = " ".join([part] + desc.split()[:2]) if desc else sku
            self.units.append(Unit(
                member_id=n, model=model, serial=m_sn if status.lower() != "not present" else "N/A",
                eth_mac=mac_format(mac, upper=False) if mac else "N/A",
                extra={"VSF Role": status or "Unknown", "Part Number": part,
                       "Description": desc or "N/A"},
            ))

    def _parse_env(self):
        """
        依 AOS-CX 官方說明：
          風扇 / 風扇盤：ok、ready 正常；fault 異常；empty（未安裝）、uninitialized 不算異常
          電源：OK、OK* 正常；Input Fault / Output Fault / Warning 異常；Absent（插槽未安裝）不算異常
        """
        bad = re.compile(r"\b(FAIL\w*|FAULT\w*|ALARM|ERROR|CRITICAL)\b", re.I)
        psu_bad = re.compile(r"\b(FAIL\w*|FAULT\w*|ALARM|ERROR|CRITICAL|WARNING)\b", re.I)
        fan = rsearch(r"Fan (?:tray )?information(.*?)(?=\n\nshow environment|\Z)", self.env_sec,
                      flags=re.S | re.I, default="")
        psu = rsearch(r"show environment power-supply\s*\n.*?\n.*?\n.*?\n(.*?)(?=\n\n|\Z)",
                      self.env_sec, flags=re.S | re.I, default="")
        self.fan_status = "異常" if bad.search(fan) else "正常"
        self.pwr_status = "異常" if psu_bad.search(psu) else "正常"

        # 溫度表：「1/1-CPU   management-module   45.75 C   normal」→ 取最高溫，非 normal 另外標示
        temps = re.findall(rf"^(\S+)\s+\S+-module\s+({NUM})\s*C\s+(\S+)", self.env_sec, re.M)
        if temps:
            sensor, value, status = max(temps, key=lambda t: float(t[1]))
            abnormal = [t[0] for t in temps if t[2].lower() != "normal"]
            text = f"{float(value):.1f} C（{sensor}）"
            self.extra["Max Temperature"] = text + (f"｜異常：{', '.join(abnormal)}" if abnormal else "")

    def _parse_eth_mac(self):
        """HPE 格式「aabbcc-000001」與標準格式皆轉為 aa:bb:cc:00:00:01。"""
        raw = rsearch(r"Base\s+MAC\s+Address\s*[:\s]+([0-9a-fA-F:.]{11,17}|[0-9a-fA-F]{6}-[0-9a-fA-F]{6})",
                      self.sys_sec)
        if raw:
            self.info.eth_mac = mac_format(raw, upper=False) if mac_key(raw) else raw

    def _parse_extra(self):
        """Aruba Info 的維運狀態欄位（Uptime / 重開機原因 / Port / NTP / Core Dump）。"""
        uptime = rsearch(r"^Up Time\s*:\s*(.+?)\s*$", self.sys_sec)
        # show boot-history：第一筆非「Switch boot count」的時間 + 原因，即上一次開機原因
        reboot = re.search(r"^(\d{2} \w{3} \d{2} [\d:]+)\s*:\s*(?!Switch boot count)([^,\n]+)",
                           self.cmd("show boot-history"), re.M)
        ports = re.findall(r"^\d+/\d+/\d+\s+\S+\s+\S+\s+\S+\s+(?:yes|no)\s+(up|down)\b",
                           self.cmd("show interface brief"), re.M)
        ntp = self.cmd("show ntp status")
        ntp_state = rsearch(r"^NTP\s*:\s*(\S+)", ntp)
        synced = "Not synchronized" if re.search(r"Not synchronized", ntp, re.I) else (
            rsearch(r"(Synchronized to[^\n]*)", ntp) or "")
        cores = rsearch(r"Total number of core dumps\s*:\s*(\d+)", self.cmd("show core-dump all"))
        self.extra.update({
            "Uptime":         uptime or "N/A",
            "Last Reboot":    f"{reboot.group(1)}｜{reboot.group(2).strip()}" if reboot else "N/A",
            "Ports Up/Total": f"{ports.count('up')} / {len(ports)}" if ports else "N/A",
            "NTP Status":     "｜".join(x for x in (ntp_state, synced) if x) or "N/A",
            "Core Dumps":     cores if cores is not None else "N/A",
        })

    def _parse_syslog(self):
        """
        show events -s warn（舊 → 新）：保留行首 ISO 時間戳記，
        同事件持續發生會重複很多行，以訊息內容（Event|CODE|LEVEL|MOD|-|MSG）合併。
        """
        entries = []
        for line in self.cmd("show events -s warn").splitlines():
            line = line.strip()
            if not line or line.startswith(("---", "Event logs")):
                continue
            m = re.search(r"(Event\|\d+\|[A-Z_]+\|[^|]+\|-\|.*)", line) or re.search(r":\s+(.+)", line)
            if m:
                ts = rsearch(r"^(\d{4}-\d{2}-\d{2}T\S+)", line, default="")
                entries.append((ts, m.group(1)))
        self.syslog = merge_syslog([entries], ARUBA_SYSLOG_KEEP)


# ==============================================================================
# 10-1. FortiGate 解析器（FortiOS，含 HA 叢集）
# ==============================================================================

class FortigateParser(BaseParser):
    """
    FortiGate 支援三種來源，可同時存在於同一份檔案：
      A. 備份設定檔 .conf：首行「#config-version=FG100F-7.2.8-FW-build1639-…」，
         config system global（hostname / alias）、config system interface（管理 IP）、
         config system ha（set mode a-p / a-a）
      B. CLI 輸出（提示符「FGT # 」或「FGT (global) # 」）：
         get system status            → Hostname / 型號 / 版本 / 序號 / 運作模式 / HA 模式 / 重開機原因
         get system performance status → CPU（100 − idle）/ Memory / Sessions / Uptime
         get system ha status         → HA 成員（Primary / Secondary + 序號）、健康與同步狀態
         diagnose sys ha status       → HA 成員（序號 / 角色 / usr_priority / hostname）
         execute sensor list / detail → 風扇 / 電源（LOST / FAIL、alarm≠0、Alarm : Yes 即異常）
         execute log display          → level 為 emergency ~ warning 的事件（對應 Syslog 0~4）
      C. execute tac report：每個內建指令以「### <指令>」開頭（get system performance status、
         diagnose sys ha status、get hardware nic <port>…），與提示符一起建索引。
    .conf 本身沒有 CPU / 風扇 / 電源資訊，這些欄位會顯示 N/A（而不是假設「正常」）。
    HA 成員的 hostname 不會同步（Fortinet FGCP：「The FortiGate host name」不同步），
    所以對端 hostname 與本機不同時寫在 HA Status。
    """

    DEVICE_TYPE = "FortiGate"
    TECH_FALLBACK = False
    LOG_LEVELS = ("emergency", "alert", "critical", "error", "warning")
    ROLE_NAMES = {"master": "Primary", "slave": "Secondary", "primary": "Primary", "secondary": "Secondary"}
    # 出廠預設管理 IP（Fortinet：「configured to allow HTTPS access with the IP address 192.168.1.99」），
    # 介面還留著這個 IP 通常代表沒在用（例：mgmt 未接線），不當作 OOB IP
    FACTORY_IP = "192.168.1.99"

    def __init__(self, content: str, source: str = "", index: Optional[CommandIndex] = None):
        super().__init__(content, source, index)
        self.status = self.cmd("get system status")
        self.perf = self.cmd("get system performance status")
        self.ha = self.cmd("get system ha status")
        self.diag_ha = self.cmd("diagnose system ha status")
        self.sensor = self.cmd("execute sensor list")
        self.sensor_detail = self.cmd("execute sensor detail")
        self.model = "Unknown"
        if not self.status and re.search(r"^#config-version=", content, re.M):
            self.extra["_config_only"] = True    # 只有設定檔：finalize 時併入同 hostname 的 CLI Log 列

    def _build_index(self) -> CommandIndex:
        """提示符指令 + execute tac report 的「### 指令」區段一起建索引（區段互為結尾）。"""
        hosts = Counter(FGT_PROMPT_RE.findall(self.content, 0, DETECT_WINDOW))
        if not hosts:
            return CommandIndex(self.content, FGT_TAC_RE)
        host = hosts.most_common(1)[0][0]
        header = re.compile(rf"^(?:{re.escape(host)}(?: \([\w\-]+\))? [#$][ \t]*|### (?=[A-Za-z]))"
                            rf"(?P<cmd>[^\n]*)", re.M)
        return CommandIndex(self.content, header, prompt_host=host)

    def _cfg_block(self, name: str) -> str:
        """取頂層「config <name> … end」區塊（巢狀的 end 有縮排，不會誤判結尾）。"""
        return rsearch(rf"^config {re.escape(name)}[ \t]*\n(.*?)^end\b", self.content,
                       flags=re.M | re.S, default="")

    def _parse_hostname(self):
        self.info.hostname = (rsearch(r"^Hostname:\s*(\S+)", self.status)
                              or rsearch(r'^\s*set hostname "?([^"\n]+)"?', self._cfg_block("system global"))
                              or self.idx.prompt_host or "Unknown")

    def _parse_oob(self):
        """
        檔名 IP（有設定在介面上）優先；其餘略過「仍是出廠 IP 192.168.1.99」與 set status down 的介面後：
          mgmt 介面 → 非 WAN 角色且同時開放 https + ssh → 非 WAN 且開放 https 或 ssh
          → 任何開放 https / ssh → 第一個有 IP 的介面（都沒有時才退回出廠 IP 的介面）
        """
        ifaces = []
        for name, body in re.findall(r'^\s*edit "([^"]+)"\s*\n(.*?)^\s*next\b',
                                     self._cfg_block("system interface"), re.M | re.S):
            ip = rsearch(rf"set ip ({IPV4})\s+{IPV4}", body)
            if ip and ip != "0.0.0.0":
                acc = set(rsearch(r"set allowaccess (.+)", body, default="").split())
                wan = rsearch(r"set role (\w+)", body, default="").lower() == "wan"
                down = bool(re.search(r"^\s*set status down\b", body, re.M))
                ifaces.append((name.lower(), ip, acc, wan, down))
        configured = {i[1] for i in ifaces}
        usable = [i for i in ifaces if i[1] != self.FACTORY_IP and not i[4]]
        first = lambda cond, pool=usable: next((i[1] for i in pool if cond(i)), None)
        pick = (next((ip for ip in ips_in_text(self.source) if ip in configured), None)
                or first(lambda i: i[0].startswith("mgmt"))
                or first(lambda i: not i[3] and {"https", "ssh"} <= i[2])
                or first(lambda i: not i[3] and i[2] & {"https", "ssh"})
                or first(lambda i: i[2] & {"https", "ssh"})
                or first(lambda i: True)
                or first(lambda i: True, ifaces))
        if pick:
            self.info.oob_ip = pick

    def _parse_firmware(self):
        """型號、版本與 HA 模式：以 get system status 為準，只有 .conf 時改讀檔頭與 config system ha。"""
        m = re.search(r"^Version:\s*(Forti\S+)\s+(v[\d.]+),build(\d+)", self.status, re.M)
        if m:
            self.model, self.info.firmware = m.group(1), f"{m.group(2)} build{m.group(3)}"
        else:
            m = re.search(r"^#config-version=([A-Z0-9]+)-([\d.]+)-FW-build(\d+)", self.content, re.M)
            if m:
                self.model = self.conf_model(m.group(1), rsearch(r'^\s*set alias "([^"\n]+)"',
                                                                 self._cfg_block("system global"), default=""))
                self.info.firmware = f"v{m.group(2)} build{m.group(3)}"
        # get system status 優先；只有設定檔時看 config system ha 的 set mode（預設 standalone 不會出現）
        mode = (rsearch(r"^Current HA mode:\s*(.+?)\s*$", self.status)
                or rsearch(r"^\s*set mode (\S+)", self._cfg_block("system ha")))
        self.info.ha_role = "Standalone" if not mode or mode.lower() == "standalone" else f"HA ({mode})"
        self.extra.update({
            "Operation Mode": rsearch(r"^Operation Mode:\s*(\S+)", self.status, default="N/A"),
            "Last Reboot":    rsearch(r"^Last reboot reason:\s*(.+?)\s*$", self.status, default="N/A"),
            "HA Status":      self.info.ha_role,
        })

    @staticmethod
    def conf_model(code: str, alias: str) -> str:
        """
        設定檔首行只有平台代碼（FG201F、FGT60E）。config system global 的 alias 預設就是型號
        （「set alias "FortiGate-201F"」），與代碼對得上才採用；否則只轉換「FG/FGT + 數字 + 1 個字母」
        這種一定對得上的代碼，其他（FGVMK6、FG3K2D…）保留原樣，不猜型號。
        """
        m = re.fullmatch(r"(FortiGate|FortiWiFi)-(\S+)", alias.strip())
        if m and re.sub(r"^(FGT?|FWF)", "", code) == m.group(2).replace("-", ""):
            return m.group(0)
        m = re.fullmatch(r"FGT?(\d+[A-Z])", code)
        return f"FortiGate-{m.group(1)}" if m else code

    def _parse_cpu(self):
        idle = rsearch(r"^CPU states:.*?(\d+)% idle", self.perf)
        self.info.cpu = f"{100 - int(idle)}%" if idle else "N/A"

    def _parse_memory(self):
        m = re.search(r"Memory:\s*(\d+)k total,\s*(\d+)k used \(([\d.]+)%\),\s*(\d+)k free", self.perf)
        if m:
            t, u, pct, f = m.groups()
            self.info.memory = self.format_mem(f"{t}K", f"{u}K", f"{f}K", pct)
        self.extra.update({
            "Uptime":   re.sub(r"\s+", " ", rsearch(r"^Uptime:\s*(.+?)\s*$", self.perf, default="N/A")),
            "Sessions": (lambda s: f"{s}（1 分鐘平均）" if s else "N/A")(
                rsearch(r"^Average sessions:\s*(\d+) sessions in 1 minute", self.perf)),
        })

    def _parse_inventory(self):
        """
        單機一列；HA 成員兩台以上時每台一列（依序號跨檔去重）。成員來源：
          get system ha status  「Primary     : FGT-A , FG100FTK19000001, HA cluster index = 0」
          diagnose sys ha status「FG100FTK19000001:  Primary, serialno_prio=1, usr_priority=128, hostname=FGT-A」
          （execute tac report 只收 diagnose 版本；三台以上的叢集角色會是 Secondary-2）
        叢集成員必須同型號、同版本（Fortinet FGCP），對端沿用本機的型號 / 版本。
        """
        serial = rsearch(r"^Serial-Number:\s*(\S+)", self.status, default="Unknown")
        if self.model == "Unknown":
            self.model = rsearch(r"^Model name:\s*(\S+)", self.cmd("get hardware status"), default="Unknown")

        diag = FGT_DIAG_HA_RE.findall(self.diag_ha)
        prio = {sn: p for sn, _role, p, _host in diag}
        members = [(role, name.strip(), sn, int(index)) for role, name, sn, index in FGT_HA_MEMBER_RE.findall(self.ha)]
        from_get = len(members) >= 2
        if not from_get:
            members = [(role, host, sn, i) for i, (sn, role, _p, host) in enumerate(diag)]
        if len(members) < 2:
            self.units.append(Unit(1, self.model, serial))
            return

        self.info.is_ha = True
        health = rsearch(r"^HA Health Status:\s*(.+?)\s*$", self.ha, default="N/A")
        # Configuration Status：「FG100FTK19000001(updated 3 seconds ago): in-sync」（限同一行，
        # 避免誤抓 System Usage stats 區段同樣格式、但冒號後換行的那幾行）
        sync = dict(re.findall(r"^[ \t]*([A-Z0-9]+)[ \t]*\(updated[^)\n]*\)[ \t]*:[ \t]*(in-sync|out-of-sync)\b",
                               self.ha, re.M | re.I))
        for role, name, sn, index in members:
            local = sn == serial
            parts = [f"{health}｜{sync.get(sn, 'N/A')}"] if from_get else []
            if sn in prio:
                parts.append(f"Priority {prio[sn]}")
            if name and name != self.info.hostname:     # hostname 不同步，對端可能仍是出廠名稱
                parts.append(f"Hostname {name}")
            extra = {"HA Status": "｜".join(parts) or "N/A"}
            if not local:                       # 對端的硬體感測 / 運作時間只能從它自己的 Log 取得
                extra.update({k: "N/A" for k in ("Fan Status", "Power Status", "Uptime", "Last Reboot", "Sessions")})
            self.units.append(Unit(member_id=index + 1, model=self.model, serial=sn,
                                   ha_state=self.ROLE_NAMES.get(role.lower(), role.title()),
                                   is_local=local, extra=extra))

    def _parse_env(self):
        """
        execute sensor list：舊格式「PS1 Fan 1 alarm=0 value=6528」看 alarm≠0；新格式
        「PSU [2] ....... LOST」看 LOST / FAIL / FAULT（Fortinet 範例：PSU 未接上顯示 LOST）。
        execute sensor detail：每個感測器下方「Alarm : Yes」即異常。沒有感測資料時顯示 N/A。
        """
        if not (self.sensor or self.sensor_detail):
            self.fan_status = self.pwr_status = "N/A"
            return
        bad = []
        for line in self.sensor.splitlines():
            alarm = rsearch(r"alarm=(\d+)", line)
            if (alarm and alarm != "0") or re.search(r"\b(LOST|FAIL\w*|FAULT\w*)\b", line, re.I):
                bad.append(line)
        name = ""
        for line in self.sensor_detail.splitlines():
            head = re.match(r"^[ \t]*\d+[ \t]+(\S.*?)[ \t]*\.{2,}", line)
            if head:
                name = head.group(1)
            elif name and re.match(r"^[ \t]*Alarm[ \t]*:[ \t]*Yes\b", line, re.I):
                bad.append(name)
        fan_bad = pwr_bad = False
        for line in bad:
            is_fan = bool(re.search(r"fan", line, re.I))
            is_pwr = bool(re.search(r"\bPS\d|PSU|VIN|VOUT|POWER|PWR", line, re.I))
            fan_bad |= is_fan or not is_pwr
            pwr_bad |= is_pwr or not is_fan
        self.fan_status = "異常" if fan_bad else "正常"
        self.pwr_status = "異常" if pwr_bad else "正常"

    def _parse_syslog(self):
        """
        execute log display 的 key=value 事件，只收 emergency ~ warning：
          2024-05-01 10:00:00 [warning] logdesc: msg
        FortiOS 預設由新到舊列出，因此先依日期時間排序（ISO 格式可直接字串排序）再合併。
        """
        entries = []
        for m in re.finditer(r"^[^\n]*?\bdate=(\d{4}-\d{2}-\d{2})\s+time=(\d{2}:\d{2}:\d{2})[^\n]*",
                             self.content, re.M):
            line = m.group(0)
            level = rsearch(r'\blevel="?(\w+)"?', line, default="").lower()
            if level not in self.LOG_LEVELS:
                continue
            desc = rsearch(r'\blogdesc="([^"]*)"', line, default="")
            msg = rsearch(r'\bmsg="([^"]*)"', line, default="")
            text = f"[{level}] " + (": ".join(x for x in (desc, msg) if x) or line.strip())
            entries.append((f"{m.group(1)} {m.group(2)}", text))
        entries.sort(key=lambda e: e[0])
        self.syslog = merge_syslog([entries], SYSLOG_KEEP)

    def _parse_eth_mac(self):
        pass                                     # FortiOS 預設指令無機身 MAC，維持 N/A

    def _ha_role_text(self, u: Unit) -> str:
        return u.ha_state or self.info.ha_role or "Standalone"


# ==============================================================================
# 11. Catalyst 1300 解析器（Linux-based，show tech-support 格式）
# ==============================================================================

class C1300Parser(BaseParser):
    """
    C1300 以一條 show tech-support 彙整所有指令，區塊標頭為「-------- show X --------」。
      Hostname → show system（System Name）       OOB IP → show ip interface（vlan N UP/UP）
      Firmware → show version（Active-image）     Model / SN → show inventory（NAME:"N"）
      CPU → show cpu utilization                  Memory → memory info（Dynamic RAM）
      Fan / Power → show system 的 Fans / Temperature Status
      Stack → show stack 的 Unit Id 行數
    """

    DEVICE_TYPE = "C1300"
    TECH_FALLBACK = False

    def __init__(self, content: str, source: str = "", index: Optional[CommandIndex] = None):
        super().__init__(content, source, index)
        self.sys_sec = self.cmd("show system")
        self.cpu_sec = self.cmd("show cpu utilization")
        self.mem_sec = self.cmd("memory info")
        self.log_sec = self.cmd("show logging")
        self.ip_sec = self.cmd("show ip interface")
        self.stk_sec = self.cmd("show stack")

    def _build_index(self) -> CommandIndex:
        return CommandIndex(self.content, TECH_SECTION_RE)

    def _parse_hostname(self):
        self.info.hostname = (rsearch(r"System Name:\s+(\S+)", self.sys_sec)
                              or rsearch(r"^hostname\s+(\S+)", self.content) or "Unknown")

    def _parse_oob(self):
        ip = rsearch(rf"({IPV4})/\d+\s+vlan\s+\d+\s+UP/UP", self.ip_sec)
        if ip:
            self.info.oob_ip = ip

    def _parse_firmware(self):
        self.info.firmware = rsearch(r"Active-image:.*?\n\s*Version:\s+(\S+)", self.ver_sec,
                                     flags=re.S, default="Unknown")

    def _parse_cpu(self):
        val = rsearch(r"five minutes:\s*(\d+)%", self.cpu_sec)
        self.info.cpu = f"{val}%" if val else "N/A"

    def _parse_memory(self):
        m = re.search(r"Dynamic\s*\(OS managed\)\s*RAM\s*usage:.*?Requested\s*=\s*(\d+),\s*Free\s*=\s*(\d+),"
                      r"\s*Used\s*=\s*(\d+),\s*Usage\s*=\s*(\d+)%", self.mem_sec, re.S | re.I)
        if m:
            total, free, used, pct = m.groups()
            self.info.memory = self.format_mem(total, used, free, pct)

    def _parse_inventory(self):
        """主機箱 NAME:"1"；show stack 的 Unit 行數 > 1 即為 Stack。"""
        def inv_of(uid: int) -> Optional[Tuple[str, str]]:
            m = re.search(rf'NAME:\s*"{uid}".*?PID:\s*(\S+).*?SN:\s*(\S+)', self.inv_sec, re.S | re.I)
            return (m.group(1).strip(), m.group(2).strip()) if m else None

        pid, sn = inv_of(1) or ("Unknown-C1300", "Unknown")
        rows = re.findall(r"^\s+(\d+)\s+([\da-f:]{17})\s+(\S+)", self.stk_sec, re.M | re.I)
        if not rows:
            self.units.append(Unit(1, pid, sn))
            return
        self.info.is_stack = len(rows) > 1
        for uid_str, _mac, _role in rows:
            uid = int(uid_str)
            m_pid, m_sn = inv_of(uid) or (pid, sn if uid == 1 else "Unknown")
            self.units.append(Unit(uid, m_pid, m_sn))

    def _parse_env(self):
        fans = rsearch(r"Fans\s+Status(.*?)(?=Unit\s+Temperature|\Z)", self.sys_sec, flags=re.S | re.I, default="")
        temp = rsearch(r"Temperature.*?Status(.*?)(?=\Z|\n\n)", self.sys_sec, flags=re.S | re.I, default="")
        self.fan_status = "異常" if ENV_BAD_REGEX_C1300.search(fans) else "正常"
        self.pwr_status = "異常" if ENV_BAD_REGEX_C1300.search(temp) else "正常"

    def _parse_eth_mac(self):
        mac = rsearch(r"MAC\s+Address\s*[:\s]+([0-9a-fA-F:]{17})", self.sys_sec)
        if mac:
            self.info.eth_mac = mac

    def _parse_syslog(self):
        """C1300 show logging 為「新 → 舊」排列：反轉成舊 → 新再合併，才會保留最後一次發生的時間。"""
        entries = C1300_SYSLOG_REGEX.findall(self.log_sec)[::-1]       # [(時間戳記, 訊息)]
        self.syslog = merge_syslog([entries], SYSLOG_KEEP, C1300_EXCLUDE_PREFIXES)


# ==============================================================================
# 12. 設備類型判定
# ==============================================================================

PARSERS: Dict[str, type] = {
    "Switch": IOSSwitchParser,
    "NX-OS":  NexusParser,
    "WLC":    WLCParser,
    "AireOS": AireOSParser,
    "Aruba":  ArubaParser,
    "FortiGate": FortigateParser,
    "C1300":  C1300Parser,
}
PROMPT_BASED = (IOSSwitchParser, NexusParser, WLCParser)   # 可共用 detect 階段建好的提示符索引


def detect_type(content: str) -> Tuple[str, Optional[CommandIndex]]:
    """
    由特定到一般判斷設備類型；IOS 家族會順便回傳已建立的提示符索引供解析器重用。

      1. AireOS : 行首「(xxx) >」提示符出現 ≥ 2 次
                  （不能只看全文有沒有 RTOS Version：CDP 鄰居是 AireOS WLC 的交換器也會有）
      2. Aruba  : 含「AOS-CX」且有「Command : show」區塊（show tech）；終端機 Log 看 show version 第一行
      2-1. FortiGate : 首行「#config-version=FG…」（.conf）或「Version: FortiGate-…」（get system status）
      3. NX-OS  : 開頭 3000 字元內有 NX-OS 登入 Banner
      4. C1300  : 含 Catalyst 1300 / PID: C1300-，且有 show tech 的「show system」區段
                  （先做便宜的字串比對，Regex 只在必要時才掃描）
      5. 其餘    : 取實際執行的 show version 內容判斷 NX-OS / WLC / Switch
    """
    aireos_hits = sum(1 for _ in zip(range(2), AIREOS_PROMPT_RE.finditer(content, 0, DETECT_WINDOW)))
    if aireos_hits == 1 and AIREOS_PROMPT_RE.search(content, DETECT_WINDOW):
        aireos_hits = 2
    if aireos_hits >= 2:
        return "AireOS", None
    if "AOS-CX" in content and ARUBA_SECTION_RE.search(content):
        return "Aruba", None
    if (re.match(r"\s*#config-version=F[GW]", content[:300])
            or re.search(r"^Version:\s*Forti(?:Gate|WiFi)", content[:DETECT_WINDOW], re.M)):
        return "FortiGate", None
    if NXOS_BANNER in content[:3000]:
        return "NX-OS", None
    if (("Catalyst 1300" in content or re.search(r"PID:\s*C1300-", content))
            and re.search(r"^-{10,}[ \t]+show system[ \t]+-{10,}", content, re.M)):
        return "C1300", None

    idx = build_prompt_index(content)
    ver = ((idx.get("show version") if idx else "")
           or CommandIndex(content, TECH_SECTION_RE).get("show version")
           or content[:5000])
    if ARUBA_VERSION_RE.search(ver):                       # 終端機逐條輸入指令的 AOS-CX Log
        return "Aruba", idx
    if "NXOS" in ver or "Nexus" in ver:
        return "NX-OS", idx
    if "Wireless LAN Controller" in ver or "C9800" in ver:
        return "WLC", idx
    if "Cisco IOS" in ver or "Software" in ver:
        return "Switch", idx
    return "Unknown", idx


# ==============================================================================
# 13. 分析引擎（與 GUI 無關，可供 CLI / 測試直接呼叫）
# ==============================================================================

LOG_EXTS = (".log", ".txt", ".conf")       # .conf = FortiGate 備份設定檔


@dataclass
class FileResult:
    """單一 Log 檔的分析結果。"""
    source: str
    dev_type: str = "Unknown"
    rows: Optional[List[Dict]] = None
    aps: Optional[List[Dict]] = None
    summary: str = ""
    error: str = ""
    warnings: List[str] = field(default_factory=list)   # 部分內容解析失敗（其他欄位正常），寫進執行 Log
    seconds: float = 0.0
    health: Optional["HealthDevice"] = None      # 介面健康檢查；未解析的檔案為 None
    topo: Optional["TopoInfo"] = None            # 拓樸解析：設備節點資訊
    neighbors: List["Neighbor"] = field(default_factory=list)   # CDP / LLDP 鄰居
    logs: Optional["LogInfo"] = None             # Log 事件：show logging 規則內的事件與摘要
    config: Optional["DeviceConfig"] = None      # 設定比對：完整的 running-config；沒收到為 None


def analyze_file(path: str) -> FileResult:
    """讀檔 → 判定類型 → 解析 → 產生設備列與 AP 列。例外不會中斷整批處理。"""
    fname = os.path.basename(path)
    res = FileResult(fname, rows=[], aps=[])
    t0 = time.perf_counter()
    try:
        content = read_log(path)
        res.dev_type, idx = detect_type(content)
        cls = PARSERS.get(res.dev_type)
        if cls:
            parser = cls(content, source=fname,
                         index=idx if issubclass(cls, PROMPT_BASED) else None).run_all()
            res.warnings += parser.failed
            res.rows = parser.generate_rows()
            if hasattr(parser, "get_ap_rows"):
                res.aps = [dict(ap, source=fname) for ap in parser.get_ap_rows()]
            res.health = device_health(parser, res.dev_type)
            layout = "HA" if parser.info.is_ha else ("Stack" if parser.info.is_stack else "Single")
            res.topo = topo_info(res.rows, res.dev_type, content, fname, layout)   # finalize 前（成員列仍是原值）
            res.neighbors = collect_neighbors(parser, res.dev_type)
            if res.topo is not None:
                res.topo.ha = collect_ha(parser, res.dev_type)
                try:
                    res.topo.lags = collect_lags(parser, res.dev_type)
                except Exception as e:                       # 只影響拓樸圖的 Po / vPC 標示
                    res.warnings.append(f"Port-channel（{type(e).__name__}: {e}）")
            try:
                res.logs = collect_log_info(parser, res.dev_type)
            except Exception as e:                           # Log 事件解析失敗不影響其他功能
                res.logs = LogInfo(False, error=f"{type(e).__name__}: {e}")
            try:
                res.config = collect_config(parser, res.dev_type)
            except Exception as e:                           # 只影響設定比對
                res.warnings.append(f"running-config（{type(e).__name__}: {e}）")
            res.summary = f"{res.dev_type} | {layout} | {len(res.rows)} 台"
    except Exception as e:                                   # 單檔失敗不影響其他檔案
        res.error = f"{type(e).__name__}: {e}"
    res.seconds = time.perf_counter() - t0
    return res


def mark_member_row(row: Dict):
    """群組非首列：Stack 共用 Hostname / IP / CPU / Memory / Log；HA 只共用 Hostname / 管理 IP。"""
    if row["_kind"] == "stack":
        row.update({"Hostname": f"{MARK} (Stack)", "OOB IP": MARK, "CPU Usage": MARK,
                    "Memory Usage": MARK, "System Log": ""})
    else:
        row.update({"Hostname": f"{MARK} (HA)", "OOB IP": MARK})


EMPTY_VALUES = ("", "N/A", "Unknown")


def merge_config_rows(rows: List[Dict]) -> List[Dict]:
    """
    同一台 FortiGate 的備份設定檔（.conf 沒有序號，無法用序號去重）與 CLI Log 一起放進資料夾時，
    以「類型 + Hostname」對到 CLI 那一列（HA 時為該 Log 的首列）：只補 CLI 沒有的欄位、
    合併 Source File，不另列一台。對不到（例：HA 對端的 hostname 不同）就照常列出。
    """
    live: Dict[Tuple[str, str], Dict] = {}
    for r in rows:
        if not r.get("_config_only") and r["Hostname"] not in EMPTY_VALUES:
            live.setdefault((r["_device_type"], r["Hostname"].lower()), r)
    out = []
    for r in rows:
        target = live.get((r["_device_type"], r["Hostname"].lower())) if r.get("_config_only") else None
        if target is None:
            out.append(r)
            continue
        for k, v in r.items():
            if not k.startswith("_") and target.get(k, "") in EMPTY_VALUES and v not in EMPTY_VALUES:
                target[k] = v
        target["Source File"] = f"{target['Source File']}｜{r['Source File']}"
    return out


def finalize_device_rows(rows: List[Dict]) -> List[Dict]:
    """
    ⓪ 設定檔併入同 Hostname 的 CLI Log 列（merge_config_rows）
    ① HA 去重：同一機箱（MAC）只留一列，優先保留「來自該機箱自己 Log」的列
       （Active log 看得到 Standby 的型號 / 序號，但 CPU / Memory 要從 Standby log 取）
    ② 依群組（Stack / HA Pair）聚合，群組內依 _order 排序，群組間依首列 OOB IP 排序
    ③ 非首列套用「○」標記
    """
    kept: List[Dict] = []
    pos: Dict[str, int] = {}
    for r in merge_config_rows(rows):
        key = r["_ha_key"]
        if not key:
            kept.append(r)
        elif key not in pos:
            pos[key] = len(kept)
            kept.append(r)
        elif r["_ha_local"] and not kept[pos[key]]["_ha_local"]:
            kept[pos[key]] = r

    groups: Dict[str, List[Dict]] = {}
    for r in kept:
        groups.setdefault(r["_group"], []).append(r)
    for g in groups.values():
        g.sort(key=lambda r: r["_order"])

    result = []
    for g in sorted(groups.values(), key=lambda g: ip_sort_key(g[0]["OOB IP"])):
        for i, r in enumerate(g):
            if i:
                mark_member_row(r)
            result.append(r)
    return result


def finalize_ap_rows(aps: List[Dict]) -> List[Dict]:
    """AP 以（名稱, MAC）去重（HA 兩份 Log 可能重複列出），再依 IP 排序。"""
    uniq: Dict[Tuple[str, str], Dict] = {}
    for ap in aps:
        uniq.setdefault((ap["ap_name"], mac_key(ap["eth_mac"]) or ap["eth_mac"]), ap)
    return sorted(uniq.values(), key=lambda a: ip_sort_key(a.get("ip_address", "")))


class PartialSaveError(RuntimeError):
    """GUI 一次存兩份報表時，第一份已存好、第二份失敗（訊息要分開說明）。"""


def unique_path(path: str) -> str:
    """檔案已存在時改用「名稱 (2).副檔名」，不覆蓋（例：同一分鐘內再產出一次、或舊檔正被 Excel 開著）。"""
    if not os.path.exists(path):
        return path
    base, ext = os.path.splitext(path)
    i = 2
    while os.path.exists(f"{base} ({i}){ext}"):
        i += 1
    return f"{base} ({i}){ext}"


def list_log_files(folder: str) -> List[str]:
    return sorted(os.path.join(folder, f) for f in os.listdir(folder)
                  if f.lower().endswith(LOG_EXTS) and not f.startswith("~$"))


def folder_signature(folder: str) -> Tuple:
    """資料夾內 Log 的檔名 + 大小 + 修改時間（GUI 判斷能否沿用上次解析結果）。"""
    out = []
    for path in list_log_files(folder):
        st = os.stat(path)
        out.append((os.path.basename(path), st.st_size, st.st_mtime_ns))
    return (os.path.abspath(folder), tuple(out))


def analyze_folder(folder: str, log: Callable[[str], None] = print,
                   progress: Optional[Callable[[int, int], None]] = None
                   ) -> Tuple[List[Dict], List[Dict], List[FileResult]]:
    """分析資料夾內所有 .log / .txt，回傳（設備列, AP 列, 各檔結果）。"""
    files = list_log_files(folder)
    total, results = len(files), []
    if not files:
        log(f"[WARN] 資料夾內沒有 Log 檔案（{' / '.join(LOG_EXTS)}）：{folder}")
    for i, path in enumerate(files, 1):
        r = analyze_file(path)
        results.append(r)
        if r.error:
            log(f"  [ERR] {r.source}: {r.error}")
        elif r.dev_type not in PARSERS:
            log(f"[{i}/{total}] {r.source} -> 型態: Unknown [WARN]")
        else:
            if r.dev_type in ("WLC", "AireOS"):
                log(f"  -> 解析到 {len(r.aps)} 台 AP（{'C9800' if r.dev_type == 'WLC' else 'AireOS'}）")
            log(f"[{i}/{total}] {r.source} -> {r.summary}")
            if r.warnings:
                log(f"  [WARN] {r.source}：{'、'.join(r.warnings)} 解析失敗，其他欄位正常")
        if progress:
            progress(i, total)

    devices = finalize_device_rows([row for r in results for row in r.rows])
    aps = finalize_ap_rows([ap for r in results for ap in r.aps])
    for line in duplicate_device_warnings(devices):
        log(line)
    return devices, aps, results


def duplicate_device_warnings(devices: List[Dict]) -> List[str]:
    """
    同一個序號出現在不同檔案（不是 HA 兩份）：多半是同一台設備收了兩次、或複製了一份，報表會列兩次。
    只提醒、不自動刪除（哪一份才是這次要交的 Log，由使用者決定）。
    """
    where: Dict[str, List[str]] = {}
    for d in devices:
        sn = str(d.get("Serial Number", "")).strip()
        if sn and sn not in ("Unknown", "N/A", "-"):
            where.setdefault(sn, []).append(str(d.get("Source File", "")))
    by_files: Dict[Tuple[str, ...], List[str]] = {}            # Stack 各成員序號都重複：同一組檔案合併成一行
    for sn, src in where.items():
        files = tuple(sorted(set(src)))
        if len(files) > 1:
            by_files.setdefault(files, []).append(sn)
    return [f"  [WARN] 序號 {'、'.join(sns)} 出現在 {len(files)} 個檔案（{'、'.join(files)}）："
            "可能是同一台設備收了兩次，報表會列兩次；請移除其中一份後重新分析"
            for files, sns in by_files.items()]


# ==============================================================================
# 14. Excel 輸出
# ==============================================================================

Sheet = Tuple[List[str], List[List[str]]]       # (欄位名稱, 資料列)


def _table(rows: List[Dict], cols: List[str], missing: str = "") -> Sheet:
    """dict 資料列 → 依欄位順序排好的二維表；缺值填 missing。"""
    return cols, [[r.get(c, missing) for c in cols] for r in rows]


def build_sheets(devices: List[Dict], aps: List[Dict]) -> Dict[str, Sheet]:
    """
    Report      ：所有設備 + AP（不含 MAC / Source File）
    AP Info     ：AP 詳細資訊 + Source File
    WLC Info    ：C9800 / AireOS（含 HA Role）+ Source File
    Switch Info ：IOS / NX-OS / C1300 / Aruba + Source File
    Aruba Info / Fortigate Info：偵測到該廠牌設備才建立，含廠牌專屬欄位
    （不使用 pandas：直接以 openpyxl 寫入，打包後的 exe 約 7~10 MB；用 pandas 會變成約 60 MB）
    """
    ap_report = [{"Hostname": a["ap_name"], "Model": a["ap_model"], "OOB IP": a["ip_address"],
                  "Serial Number": a["serial"], "Firmware Version": a["firmware"],
                  "CPU Usage": "N/A", "Memory Usage": "N/A", "Fan Status": "正常",
                  "Power Status": "正常", "System Log": ""} for a in aps]
    ap_info = [{"AP Name": a["ap_name"], "AP Model": a["ap_model"], "Ethernet MAC": a["eth_mac"],
                "IP Address": a["ip_address"], "AP Serial Number": a["serial"],
                "Software Version": a["firmware"], "Source File": a["source"]} for a in aps]
    sheets = {
        "Report":      _table(devices + ap_report, REPORT_COLS),
        "AP Info":     _table(ap_info, AP_COLS),
        "WLC Info":    _table([r for r in devices if r["_device_type"] in WLC_TYPES], WLC_COLS),
        "Switch Info": _table([r for r in devices if r["_device_type"] in SWITCH_TYPES], SWITCH_COLS),
    }
    for sheet, dev_type, cols in VENDOR_SHEETS:
        rows = [r for r in devices if r["_device_type"] == dev_type]
        if rows:
            sheets[sheet] = _table(rows, cols, missing="N/A")
    return sheets


def _cell_width(value) -> int:
    """以 Big5 位元組數估算顯示寬度（中文約 2 字元寬），多行取最長行。"""
    if value is None or value == "":
        return 0
    return max(len(line.encode("big5", errors="ignore")) for line in str(value).split("\n"))


def write_workbook(path: str, sheets: Dict[str, Sheet],
                   decorate: Optional[Callable[[str, object], None]] = None):
    """寫入 Excel 並套用格式：藍底白字表頭、微軟正黑體、細框線、自動欄寬（上限 100）。
    decorate(分頁名稱, worksheet)：格式套用完後的額外處理（比對報表的顏色標註）。"""
    header_fill = PatternFill("solid", fgColor="2F75B5")
    header_font = Font(name="微軟正黑體", size=12, bold=True, color="FFFFFF")
    data_font = Font(name="微軟正黑體", size=12)
    header_align = Alignment(horizontal="center")
    thin = Side(style="thin")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    wb = Workbook()
    wb.remove(wb.active)                                 # 移除預設的空白工作表
    for name, (cols, rows) in sheets.items():
        ws = wb.create_sheet(name)
        ws.append(cols)
        for row in rows:
            ws.append(row)
            for cell in ws[ws.max_row]:
                if isinstance(cell.value, str) and cell.value.startswith("="):
                    cell.data_type = "s"                 # 以 "=" 開頭的 Log 文字不可被當成公式
        widths = [_cell_width(c) for c in cols]
        for r_idx, row_cells in enumerate(ws.iter_rows(), 1):
            for c_idx, cell in enumerate(row_cells):
                if r_idx == 1:
                    cell.fill, cell.font, cell.alignment = header_fill, header_font, header_align
                else:
                    cell.font = data_font
                    widths[c_idx] = max(widths[c_idx], _cell_width(cell.value))
                cell.border = border
        for c_idx, w in enumerate(widths):
            ws.column_dimensions[get_column_letter(c_idx + 1)].width = min(int(w * 1.2) + 4, 100)
        if decorate:
            decorate(name, ws)
    wb.save(path)


def write_excel(path: str, devices: List[Dict], aps: List[Dict]):
    """維護報表：Report / AP Info / WLC Info / Switch Info（+ 廠牌分頁）。"""
    write_workbook(path, build_sheets(devices, aps))


def default_report_name() -> str:
    return f"Network_Analysis_{datetime.now():%m%d_%H%M}.xlsx"


# ==============================================================================
# 15. 維護設備比對：上季 / 本季兩份維護報表 → 差異報表
# ==============================================================================
#
# 輸入是本工具產出的維護報表（.xlsx），不需要原始 Log。
#   ① 讀取 Switch Info / WLC Info / Fortigate Info / AP Info
#   ② Stack / HA 非首列的「○」補成首列的值（○ (Stack) / ○ (HA) → 首列 Hostname）
#   ③ 以 Serial Number 配對（序號在換機、改名、改 IP 後都不會變）；
#      沒有序號時改用 Hostname + Model，並列入「需人工確認」
#   ④ 分類：新增 / 移除 / 換機 / 欄位異動 / 需人工確認
# 輸出第一頁「設備總表」：本季全部設備 + AP，最下方列出本季已移除的設備，依顏色標註：
#   淡綠整列 = 新增；淡紅整列（Hostname、SN 深紅）= 移除；深紅 SN = 換機；
#   淺黃格子 = 欄位異動（註解為上季值）；橘黃 = 需人工確認
# CPU / Memory 是收 Log 當下的數值，每季本來就不同，不列入異動。

COMPARE_DEVICE_SHEETS = (("Switch Info", "Switch"), ("WLC Info", "WLC"), ("Fortigate Info", "FortiGate"))
COMPARE_FIELDS = ("Model", "OOB IP", "Firmware Version", "HA Role", "Fan Status", "Power Status")
COMPARE_SHEETS = ("設備總表", "摘要", "新增設備", "移除設備", "換機與成員變更", "欄位異動",
                  "新增 AP", "移除 AP", "需人工確認")
DETAIL_SHEETS = COMPARE_SHEETS[2:]
MASTER_COLS = ["狀態", "類型", "Hostname", "Model", "OOB IP", "Ethernet MAC", "Serial Number",
               "Firmware Version", "HA Role", "CPU Usage", "Memory Usage", "Fan Status", "Power Status",
               "System Log", "Source File", "變更說明"]
AP_TO_MASTER = {"Hostname": "AP Name", "Model": "AP Model", "OOB IP": "IP Address", "Ethernet MAC": "Ethernet MAC",
                "Serial Number": "AP Serial Number", "Firmware Version": "Software Version",
                "Source File": "Source File"}
DEVICE_LIST_COLS = ["類型", "Hostname", "位置", "Model", "OOB IP", "Serial Number",
                    "Firmware Version", "Source File"]
REPLACE_COLS = ["類型", "Hostname", "位置", "判定", "上季 Model", "上季 Serial", "本季 Model",
                "本季 Serial", "本季 Source File"]
CHANGE_COLS = ["類型", "Hostname", "位置", "Serial Number", "欄位", "上季", "本季"]
REVIEW_COLS = ["類型", "Hostname", "Model", "Serial Number", "季別", "原因"]
NO_SERIAL = {"", "N/A", "NA", "-", "UNKNOWN", MARK}
SYSLOG_ALERT_RE = re.compile(r"FAIL\w*|FAULT\w*|CRITICAL|SHUTDOWN|OVER[ _-]?TEMP\w*", re.I)
SYSLOG_STAMP_RE = re.compile(
    r"^[\s*.]*(?:\w{3}\s+\d{1,2}\s+(?:\d{4}\s+)?|\d{4}[-/]\d{1,2}[-/]\d{1,2}[ T]?)?"
    r"(?:\d{1,2}:\d{2}:\d{2}(?:\.\d+)?)?\s*(?:[A-Z]{2,5}\s*)?:?\s*")
ALERT_SHOW = 5                                   # 欄位異動中每台最多列出幾筆新增告警

# 顏色沿用原本維護報告的 VBA 對帳巨集：淺黃 = 異動、淡紅 = 序號異動 / 遺失
FILL_ADD = "C6EFCE"                              # 新增：整列淡綠
FILL_REMOVED = "FFC7CE"                          # 移除：整列淡紅
FILL_RED = "FF9999"                              # 換機只標 SN；移除的 Hostname / SN
FILL_CHANGED = "FFFF99"                          # 欄位異動的格子（RGB 255,255,153）
FILL_REVIEW = "FFE699"                           # 需人工確認
STATUS_ORDER = ("新增", "移除", "換機", "異動", "需確認", "")
STATUS_PRIORITY = {"": 0, "異動": 1, "需確認": 2, "換機": 3, "新增": 4, "移除": 5}


class CompareError(ValueError):
    """輸入檔不是本工具產出的維護報表。"""


@dataclass
class ReportDevice:
    """從維護報表讀回來的一台設備（Stack / HA 的每個成員各一筆）。"""
    kind: str                        # Switch / WLC / FortiGate
    host: str                        # 已補齊的 Hostname（群組成員 = 首列 Hostname）
    pos: str                         # 群組內位置：成員 N（Stack）/ 機箱 N（HA）；單機為空
    values: Dict[str, str]           # 「○」已補成首列的值
    serial: str                      # 正規化序號；無效時為空字串
    raw: Dict[str, str]              # 報表原始內容（設備總表照原樣顯示「○」）
    group: int = 0
    idx: int = 0                     # 群組內第幾台（0 = 首列）

    def key(self) -> Tuple:
        return ("SN", self.serial) if self.serial else ("HM", self.kind, self.host.upper(),
                                                        self.values.get("Model", "").upper())

    def label(self) -> str:
        return f"{self.host} {self.pos}".strip()


@dataclass
class ReportData:
    name: str
    devices: List[ReportDevice]
    aps: List[Dict[str, str]]


@dataclass
class Mark:
    """設備總表中一列的標註：狀態、整列底色、單格底色、註解、變更說明。"""
    status: str = ""
    row_fill: str = ""
    cells: Dict[str, str] = field(default_factory=dict)
    comments: Dict[str, str] = field(default_factory=dict)
    notes: List[str] = field(default_factory=list)

    def set_status(self, status: str):
        if STATUS_PRIORITY[status] > STATUS_PRIORITY[self.status]:
            self.status = status

    def change(self, col: str, old: str, new: str, note: str):
        self.set_status("異動")
        self.cells.setdefault(col, FILL_CHANGED)
        self.comments[col] = f"上季：{old or '（空白）'}"
        self.notes.append(note)


@dataclass
class MasterRow:
    values: Dict[str, str]
    mark: Mark
    label: str                       # GUI / 網頁版顯示用名稱（Stack 成員顯示真實 Hostname + 位置）
    is_ap: bool = False
    from_old: bool = False           # 上季資料（本季已移除，或上季無序號無法判斷）


@dataclass
class CompareResult:
    """維護設備比對的完整結果：各明細分頁與設備總表（含要標的顏色）。"""
    old: ReportData
    new: ReportData
    sheets: Dict[str, List[Dict[str, str]]]      # 明細分頁名稱 → 資料列
    master: List[MasterRow] = field(default_factory=list)

    def changed_units(self) -> int:
        return sum(1 for r in self.master if FILL_CHANGED in r.mark.cells.values())

    def counts(self) -> Dict[str, int]:
        """各明細分頁的數量；欄位異動以「台數」計（同一台多個欄位只算一台）。"""
        c = {name: len(rows) for name, rows in self.sheets.items()}
        c["欄位異動"] = self.changed_units()
        return c

    def device_stats(self) -> Dict[str, int]:
        devs = [r for r in self.master if not r.is_ap]
        live = [r for r in devs if not r.from_old]
        return {
            "相符": sum(1 for r in live if r.mark.status == ""),
            "換機": sum(1 for r in live if r.mark.status == "換機"),
            "移除": sum(1 for r in devs if r.mark.status == "移除"),
            "新增": sum(1 for r in live if r.mark.status == "新增"),
            "異動": sum(1 for r in devs if FILL_CHANGED in r.mark.cells.values()),
        }

    def ap_stats(self) -> Dict[str, int]:
        aps = [r for r in self.master if r.is_ap]
        return {
            "新增": sum(1 for r in aps if r.mark.status == "新增"),
            "移除": sum(1 for r in aps if r.mark.status == "移除"),
            "換機": sum(1 for r in aps if r.mark.status == "換機"),
            "改名": sum(1 for r in aps if "Hostname" in r.mark.comments),
        }


def _norm_serial(value) -> str:
    s = str(value or "").strip().upper()
    return "" if s in NO_SERIAL else s


def _cell_text(value) -> str:
    return "" if value is None else str(value).strip()


def load_report(path: str) -> ReportData:
    """讀取維護報表：補齊「○」、標上群組位置。不是本工具產出的報表時丟出 CompareError。"""
    from openpyxl import load_workbook
    name = os.path.basename(path)
    try:
        wb = load_workbook(path, read_only=True, data_only=True)
    except Exception as e:
        raise CompareError(f"{name} 無法開啟（{e}）") from e
    try:
        if "Switch Info" not in wb.sheetnames or "AP Info" not in wb.sheetnames:
            raise CompareError(f"{name} 不是本工具產出的維護報表（找不到 Switch Info / AP Info 分頁）")

        def rows_of(sheet: str) -> List[Dict[str, str]]:
            if sheet not in wb.sheetnames:
                return []
            it = wb[sheet].iter_rows(values_only=True)
            header = [_cell_text(h) for h in next(it, ())]
            return [dict(zip(header, map(_cell_text, row))) for row in it if any(c is not None for c in row)]

        devices: List[ReportDevice] = []
        group_no = 0
        for sheet, kind in COMPARE_DEVICE_SHEETS:
            rows = rows_of(sheet)
            if rows and ("Hostname" not in rows[0] or "Serial Number" not in rows[0]):
                raise CompareError(f"{name} 的 {sheet} 分頁缺少 Hostname / Serial Number 欄位")
            groups: List[List[Dict[str, str]]] = []
            for r in rows:
                if r.get("Hostname", "").startswith(MARK) and groups:
                    groups[-1].append(r)            # 「○ (Stack)」「○ (HA)」屬於上一個群組
                else:
                    groups.append([r])
            for members in groups:
                group_no += 1
                head = members[0]
                is_ha = len(members) > 1 and members[1].get("Hostname", "").endswith("(HA)")
                for i, r in enumerate(members):
                    values = {k: (head.get(k, "") if v == MARK else v) for k, v in r.items()}
                    values["Hostname"] = head.get("Hostname", "")
                    pos = (f"機箱 {i + 1}" if is_ha else f"成員 {i + 1}") if len(members) > 1 else ""
                    devices.append(ReportDevice(kind, values["Hostname"], pos, values,
                                                _norm_serial(values.get("Serial Number")), r, group_no, i))
        aps = [r for r in rows_of("AP Info") if r.get("AP Name") or r.get("AP Serial Number")]
        return ReportData(name, devices, aps)
    finally:
        wb.close()


def _alert_lines(log_text: str) -> Dict[str, str]:
    """System Log 中含 FAIL / FAULT / CRITICAL / SHUTDOWN / OVERTEMP 的訊息（去掉時間戳記後當鍵）。"""
    out: Dict[str, str] = {}
    for line in log_text.splitlines():
        line = line.strip()
        if not line or not SYSLOG_ALERT_RE.search(line):
            continue
        key = line[line.index("%"):] if "%" in line else SYSLOG_STAMP_RE.sub("", line, count=1)
        out.setdefault(key, line)
    return out


def _device_row(d: ReportDevice) -> Dict[str, str]:
    return {"類型": d.kind, "Hostname": d.host, "位置": d.pos, **{c: d.values.get(c, "") for c in
            ("Model", "OOB IP", "Serial Number", "Firmware Version", "Source File")}}


def _index(items, key_fn) -> Tuple[Dict[Tuple, object], List[object]]:
    """以 key_fn 建索引；重複的鍵只保留第一筆，其餘回傳給呼叫端列入「需人工確認」。"""
    idx: Dict[Tuple, object] = {}
    dups: List[object] = []
    for it in items:
        k = key_fn(it)
        if k in idx:
            dups.append(it)
        else:
            idx[k] = it
    return idx, dups


def _dup_reason(key: Tuple) -> str:
    return ("序號重複" if key[0] == "SN" else "無序號且名稱 / 型號重複") + "，只比對第一筆"


def _diff_devices(old: ReportData, new: ReportData, sheets: Dict[str, List[Dict[str, str]]]
                  ) -> Tuple[Dict[int, Mark], List[Tuple[ReportDevice, Mark]]]:
    """回傳（本季設備的標註 {id(device): Mark}, 本季已移除的上季設備與標註）。"""
    review = sheets["需人工確認"]
    marks: Dict[int, Mark] = {}
    removed: List[Tuple[ReportDevice, Mark]] = []
    mk = lambda d: marks.setdefault(id(d), Mark())
    describe = lambda d: {"類型": d.kind, "Hostname": d.label(), "Model": d.values.get("Model", ""),
                          "Serial Number": d.values.get("Serial Number", "")}

    def gone(d: ReportDevice, note: str, status: str = "移除"):
        m = Mark(status=status, row_fill=FILL_REMOVED if status == "移除" else "",
                 cells={"Hostname": FILL_RED, "Serial Number": FILL_RED} if status == "移除"
                 else {"狀態": FILL_REVIEW, "Serial Number": FILL_REVIEW}, notes=[note])
        removed.append((d, m))

    def needs_review(d: ReportDevice, note: str):
        m = mk(d)
        m.set_status("需確認")
        m.cells["Serial Number"] = FILL_REVIEW
        m.notes.append(note)

    o_idx, o_dups = _index(old.devices, ReportDevice.key)
    n_idx, n_dups = _index(new.devices, ReportDevice.key)
    for d in o_dups:
        review.append({**describe(d), "季別": "上季", "原因": _dup_reason(d.key())})
    for d in n_dups:
        review.append({**describe(d), "季別": "本季", "原因": _dup_reason(d.key())})
        needs_review(d, _dup_reason(d.key()))

    # ── 配對成功：逐欄比較（群組成員顯示為「○」的共用欄位只在首列比較）───────────
    changes: List[Dict[str, str]] = []
    group_sizes = Counter((d.kind, d.host) for d in new.devices)
    for k, nd in n_idx.items():
        od = o_idx.get(k)
        if od is None:
            continue
        m = mk(nd)
        if k[0] == "HM":
            review.append({**describe(nd), "季別": "兩季", "原因": "無序號，以 Hostname + Model 配對，請確認是否為同一台"})
            needs_review(nd, "無序號，以 Hostname + Model 配對")
        base = {"類型": nd.kind, "Hostname": nd.host, "位置": nd.pos,
                "Serial Number": nd.values.get("Serial Number", "")}
        shared = lambda col: nd.raw.get(col, "").startswith(MARK)
        if od.host != nd.host and not shared("Hostname"):
            changes.append({**base, "欄位": "Hostname（改名）", "上季": od.host, "本季": nd.host})
            m.change("Hostname", od.host, nd.host, f"改名：{od.host} → {nd.host}")
        for col in COMPARE_FIELDS:
            a, b = od.values.get(col, ""), nd.values.get(col, "")
            if col in nd.values and col in od.values and a != b and not shared(col):
                changes.append({**base, "欄位": col, "上季": a, "本季": b})
                m.change(col, a, b, f"{col}：{a or '—'} → {b or '—'}")
        old_alerts = _alert_lines(od.values.get("System Log", ""))
        new_alerts = [v for key, v in _alert_lines(nd.values.get("System Log", "")).items()
                      if key not in old_alerts]
        if new_alerts:
            shown = new_alerts[:ALERT_SHOW]
            more = f"\n…另 {len(new_alerts) - ALERT_SHOW} 筆" if len(new_alerts) > ALERT_SHOW else ""
            changes.append({**base, "欄位": "System Log（新增告警）", "上季": "",
                            "本季": "\n".join(shown) + more})
            m.change("System Log", "", "", f"System Log 新增告警 {len(new_alerts)} 筆")
            m.comments["System Log"] = "新增告警：\n" + "\n".join(shown) + more

    # 同一群組多台成員有相同異動（例如 Stack 一起升級韌體）→ 欄位異動分頁合併成一列
    merged: Dict[Tuple, List[Dict[str, str]]] = {}
    for c in changes:
        merged.setdefault((c["類型"], c["Hostname"], c["欄位"], c["上季"], c["本季"]), []).append(c)
    for (kind, host, *_), rows in merged.items():
        if len(rows) > 1:
            pos = (f"全部 {len(rows)} 台" if len(rows) == group_sizes[(kind, host)]
                   else "、".join(r["位置"] for r in rows))
            rows = [{**rows[0], "位置": pos, "Serial Number": ""}]
        sheets["欄位異動"].extend(rows)

    # ── 未配對：同 Hostname → 換機 / 成員增減；其餘 → 新增 / 移除 ──────────────
    o_left = [d for k, d in o_idx.items() if k not in n_idx]
    n_left = [d for k, d in n_idx.items() if k not in o_idx]
    for d in o_left:
        if not d.serial:
            review.append({**describe(d), "季別": "上季",
                           "原因": "無序號且找不到本季的同名同型號設備，無法判斷是否為移除"})
            gone(d, "上季資料：無序號，無法判斷是否移除", status="需確認")
    for d in n_left:
        if not d.serial:
            review.append({**describe(d), "季別": "本季",
                           "原因": "無序號且找不到上季的同名同型號設備，無法判斷是否為新增"})
            needs_review(d, "無序號，無法判斷是否為新增")
    o_left = [d for d in o_left if d.serial]
    n_left = [d for d in n_left if d.serial]
    old_hosts = {(d.kind, d.host.upper()) for d in old.devices}
    new_hosts = {(d.kind, d.host.upper()) for d in new.devices}

    def added(d: ReportDevice, note: str):
        sheets["新增設備"].append(_device_row(d))
        m = mk(d)
        m.set_status("新增")
        m.row_fill = FILL_ADD
        m.notes.append(note)

    def removed_dev(d: ReportDevice, note: str):
        sheets["移除設備"].append(_device_row(d))
        gone(d, note)

    for kind_host in sorted({(d.kind, d.host.upper()) for d in n_left} | {(d.kind, d.host.upper()) for d in o_left}):
        out = [d for d in o_left if (d.kind, d.host.upper()) == kind_host]
        came = [d for d in n_left if (d.kind, d.host.upper()) == kind_host]
        if kind_host not in old_hosts:              # 上季沒有這個 Hostname → 全新設備
            for d in came:
                added(d, f"新上線設備（{d.pos}）" if d.pos else "新上線設備")
            continue
        if kind_host not in new_hosts:              # 本季沒有這個 Hostname → 整組下線
            for d in out:
                removed_dev(d, f"本季找不到（上季資料，{d.pos}）" if d.pos else "本季找不到（上季資料）")
            continue
        group = len([d for d in new.devices if (d.kind, d.host.upper()) == kind_host]) > 1 or \
            len([d for d in old.devices if (d.kind, d.host.upper()) == kind_host]) > 1
        out_by_pos = {d.pos: d for d in out}
        pairs: List[Tuple[Optional[ReportDevice], Optional[ReportDevice]]] = []
        for d in came:                              # 同位置優先配對，其次依序配對
            pairs.append((out_by_pos.pop(d.pos, None), d))
        rest = list(out_by_pos.values())
        pairs = [(o or (rest.pop(0) if rest else None), n) for o, n in pairs] + [(o, None) for o in rest]
        for o, n in pairs:
            unit = "機箱" if (n or o).pos.startswith("機箱") else "成員"
            if o and n:
                verdict = f"{unit}換新" if group else "換機"
                o_sn, n_sn = o.values.get("Serial Number", ""), n.values.get("Serial Number", "")
                sheets["換機與成員變更"].append({
                    "類型": n.kind, "Hostname": n.host, "位置": n.pos, "判定": verdict,
                    "上季 Model": o.values.get("Model", ""), "上季 Serial": o_sn,
                    "本季 Model": n.values.get("Model", ""), "本季 Serial": n_sn,
                    "本季 Source File": n.values.get("Source File", "")})
                m = mk(n)
                m.set_status("換機")
                m.cells["Serial Number"] = FILL_RED
                m.comments["Serial Number"] = f"上季：{o_sn}"
                m.notes.append(f"{n.pos} {verdict[-2:]}：{o_sn} → {n_sn}" if group else f"換機：{o_sn} → {n_sn}")
                if o.values.get("Model", "") != n.values.get("Model", ""):
                    m.change("Model", o.values.get("Model", ""), n.values.get("Model", ""),
                             f"Model：{o.values.get('Model', '')} → {n.values.get('Model', '')}")
                    m.status = "換機"
            elif n:
                added(n, f"{n.pos} 新增" if n.pos else "新上線設備")
            else:
                removed_dev(o, f"{o.pos} 移除（上季資料）" if o.pos else "本季找不到（上季資料）")
    return marks, removed


def _ap_key(ap: Dict[str, str]) -> Tuple:
    sn = _norm_serial(ap.get("AP Serial Number"))
    if sn:
        return ("SN", sn)
    mac = mac_key(ap.get("Ethernet MAC", ""))
    return ("MAC", mac) if mac else ("NAME", ap.get("AP Name", "").upper())


def _diff_aps(old: ReportData, new: ReportData, sheets: Dict[str, List[Dict[str, str]]]
              ) -> Tuple[Dict[int, Mark], List[Tuple[Dict[str, str], Mark]]]:
    """比對兩季的 AP：依序用序號、MAC、名稱對應，分成新增、移除、換機（同名不同序號）、改名；同一季重複出現的列入需人工確認。"""
    review = sheets["需人工確認"]
    marks: Dict[int, Mark] = {}
    mk = lambda a: marks.setdefault(id(a), Mark())
    describe = lambda a: {"類型": "AP", "Hostname": a.get("AP Name", ""), "Model": a.get("AP Model", ""),
                          "Serial Number": a.get("AP Serial Number", "")}
    o_idx, o_dups = _index(old.aps, _ap_key)
    n_idx, n_dups = _index(new.aps, _ap_key)
    for a in o_dups:
        review.append({**describe(a), "季別": "上季", "原因": _dup_reason(_ap_key(a))})
    for a in n_dups:
        review.append({**describe(a), "季別": "本季", "原因": _dup_reason(_ap_key(a))})
        m = mk(a)
        m.set_status("需確認")
        m.cells["Serial Number"] = FILL_REVIEW
        m.notes.append(_dup_reason(_ap_key(a)))
    pick = lambda a: {c: a.get(c, "") for c in AP_COLS}
    for k, a in n_idx.items():
        o = o_idx.get(k)
        if o and o.get("AP Name") != a.get("AP Name"):
            sheets["欄位異動"].append({"類型": "AP", "Hostname": a.get("AP Name", ""), "位置": "",
                                    "Serial Number": a.get("AP Serial Number", ""),
                                    "欄位": "AP Name（改名）", "上季": o.get("AP Name", ""),
                                    "本季": a.get("AP Name", "")})
            mk(a).change("Hostname", o.get("AP Name", ""), a.get("AP Name", ""),
                         f"改名：{o.get('AP Name', '')} → {a.get('AP Name', '')}")
    gone = {k: a for k, a in o_idx.items() if k not in n_idx}
    came = {k: a for k, a in n_idx.items() if k not in o_idx}
    gone_by_name = {a.get("AP Name", "").upper(): k for k, a in gone.items() if a.get("AP Name")}
    for k, a in list(came.items()):                 # 同名 AP 換了序號 → AP 換機
        ok = gone_by_name.pop(a.get("AP Name", "").upper(), None)
        if ok is None:
            continue
        o = gone.pop(ok)
        del came[k]
        o_sn, n_sn = o.get("AP Serial Number", ""), a.get("AP Serial Number", "")
        sheets["換機與成員變更"].append({
            "類型": "AP", "Hostname": a.get("AP Name", ""), "位置": "", "判定": "AP 換機",
            "上季 Model": o.get("AP Model", ""), "上季 Serial": o_sn,
            "本季 Model": a.get("AP Model", ""), "本季 Serial": n_sn,
            "本季 Source File": a.get("Source File", "")})
        m = mk(a)
        m.set_status("換機")
        m.cells["Serial Number"] = FILL_RED
        m.comments["Serial Number"] = f"上季：{o_sn}"
        m.notes.append(f"AP 換機：{o_sn} → {n_sn}")
    for a in came.values():
        sheets["新增 AP"].append(pick(a))
        m = mk(a)
        m.set_status("新增")
        m.row_fill = FILL_ADD
        m.notes.append("新上線 AP")
    removed = []
    for a in gone.values():
        sheets["移除 AP"].append(pick(a))
        removed.append((a, Mark(status="移除", row_fill=FILL_REMOVED,
                                cells={"Hostname": FILL_RED, "Serial Number": FILL_RED},
                                notes=["本季找不到（上季資料）"])))
    return marks, removed


def _master_device(d: ReportDevice, m: Mark, from_old: bool = False) -> MasterRow:
    """本季設備照報表原樣（含「○」）；上季資料列已脫離群組，顯示補齊後的 Hostname / IP。"""
    src = {**d.values, "Hostname": d.host} if from_old else d.raw
    values = {c: src.get(c, "") for c in MASTER_COLS}
    values.update({"狀態": m.status, "類型": d.kind, "變更說明": "；".join(m.notes)})
    return MasterRow(values, m, d.label() + ("（上季）" if from_old and m.status != "移除" else ""),
                     from_old=from_old)


def _master_ap(a: Dict[str, str], m: Mark, from_old: bool = False) -> MasterRow:
    values = {c: a.get(AP_TO_MASTER[c], "") if c in AP_TO_MASTER else "" for c in MASTER_COLS}
    values.update({"狀態": m.status, "類型": "AP", "變更說明": "；".join(m.notes)})
    return MasterRow(values, m, a.get("AP Name", ""), is_ap=True, from_old=from_old)


def compare_reports(old_path: str, new_path: str) -> CompareResult:
    """上季 / 本季維護報表比對；不是本工具產出的報表或無法讀取時丟出 CompareError。"""
    old, new = load_report(old_path), load_report(new_path)
    sheets: Dict[str, List[Dict[str, str]]] = {name: [] for name in DETAIL_SHEETS}
    dev_marks, dev_removed = _diff_devices(old, new, sheets)
    ap_marks, ap_removed = _diff_aps(old, new, sheets)

    # 設備總表：本季設備依群組首列 OOB IP 排序（同維護報表），接著 AP，最下方為本季已移除
    heads = {d.group: d for d in new.devices if d.idx == 0}
    devices = sorted(new.devices, key=lambda d: (ip_sort_key(heads[d.group].raw.get("OOB IP", "")),
                                                 d.group, d.idx))
    master = [_master_device(d, dev_marks.get(id(d), Mark())) for d in devices]
    master += [_master_ap(a, ap_marks.get(id(a), Mark())) for a in new.aps]
    master += [_master_device(d, m, from_old=True) for d, m in dev_removed]
    master += [_master_ap(a, m, from_old=True) for a, m in ap_removed]
    return CompareResult(old, new, sheets, master)


def _summary_rows(result: CompareResult) -> List[List[str]]:
    """比對報表「摘要」分頁的內容：（項目, 數量, 顏色說明）。"""
    d, a = result.device_stats(), result.ap_stats()
    items = len(result.sheets["欄位異動"])
    side = lambda r: f"{r.name}（{len(r.devices)} 台設備、{len(r.aps)} 支 AP）"
    return [
        ["比對來源", "", ""],
        ["上季報表", side(result.old), ""],
        ["本季報表", side(result.new), ""],
        ["【設備盤點對帳結果】", "", ""],
        ["1. 序號完全相符（無變更）", f"{d['相符']} 台", "無底色"],
        ["2. 換機 / 成員換新（序號異動）", f"{d['換機']} 台", "只標 Serial Number（深紅）"],
        ["3. 移除設備（本季找不到）", f"{d['移除']} 台", "整列淡紅，Hostname 與 Serial Number 深紅"],
        ["4. 新增設備 / Stack 新成員", f"{d['新增']} 台", "整列淡綠"],
        ["5. 欄位異動（以台數計）", f"{d['異動']} 台", "只標有變的格子（淺黃），註解為上季值"],
        ["6. 需人工確認（無序號 / 序號重複）", f"{len(result.sheets['需人工確認'])} 筆", "狀態與 Serial Number 橘黃"],
        ["【AP】", "", ""],
        ["新增 AP", f"{a['新增']} 支", "整列淡綠"],
        ["移除 AP", f"{a['移除']} 支", "整列淡紅"],
        ["AP 換機", f"{a['換機']} 支", "只標 Serial Number（深紅）"],
        ["AP 改名", f"{a['改名']} 支", "只標 Hostname（淺黃）"],
        ["說明", "", ""],
        ["配對方式", "以 Serial Number 配對；CPU / Memory 為收 Log 當下的數值，不列入異動", ""],
        ["欄位異動明細", f"{items} 項（見「欄位異動」分頁）", ""],
        ["比對時間", f"{datetime.now():%Y-%m-%d %H:%M}", ""],
        ["版本", f"Network Analysis Tool {APP_VERSION}", ""],
    ]


SUMMARY_FILLS = {"2.": FILL_RED, "3.": FILL_REMOVED, "4.": FILL_ADD, "5.": FILL_CHANGED, "6.": FILL_REVIEW,
                 "新增 AP": FILL_ADD, "移除 AP": FILL_REMOVED, "AP 換機": FILL_RED, "AP 改名": FILL_CHANGED}
SUMMARY_SECTIONS = ("比對來源", "【設備盤點對帳結果】", "【AP】", "說明")
DETAIL_FILLS = {"新增設備": (FILL_ADD, None), "新增 AP": (FILL_ADD, None),
                "移除設備": (FILL_REMOVED, None), "移除 AP": (FILL_REMOVED, None),
                "換機與成員變更": (None, ("上季 Serial", "本季 Serial")),
                "欄位異動": (None, ("本季",)), "需人工確認": (None, ("原因",))}
WRAP_COLS = ("變更說明", "本季", "原因", "內容")


def build_compare_sheets(result: CompareResult) -> Dict[str, Sheet]:
    """比對報表分頁；沒有差異的分頁仍建立，內容寫「無」，代表已檢查過。"""
    col_map = {"新增設備": DEVICE_LIST_COLS, "移除設備": DEVICE_LIST_COLS, "換機與成員變更": REPLACE_COLS,
               "欄位異動": CHANGE_COLS, "新增 AP": AP_COLS, "移除 AP": AP_COLS, "需人工確認": REVIEW_COLS}
    sheets: Dict[str, Sheet] = {
        "設備總表": _table([r.values for r in result.master], MASTER_COLS),
        "摘要": (["項目", "數量", "設備總表標註方式"], _summary_rows(result)),
    }
    for name, cols in col_map.items():
        rows = result.sheets[name]
        sheets[name] = _table(rows, cols) if rows else (cols, [["無"] + [""] * (len(cols) - 1)])
    return sheets


def _decorate_compare(result: CompareResult):
    """write_workbook 的後製：設備總表上色 / 註解 / 圖例 / 篩選，摘要與明細分頁上色。"""
    from openpyxl.comments import Comment
    fill = lambda hex_: PatternFill("solid", fgColor=hex_)
    bold = Font(name="微軟正黑體", size=12, bold=True)
    wrap = Alignment(wrap_text=True, vertical="top")

    def wrap_cells(ws, header_row: int):
        cols = [c.column for c in ws[header_row] if c.value in WRAP_COLS]
        for row in ws.iter_rows(min_row=header_row + 1):
            for c in row:
                if c.column in cols and isinstance(c.value, str) and "\n" in c.value:
                    c.alignment = wrap

    def decorate(name: str, ws):
        if name == "設備總表":
            ws.insert_rows(1, 2)                         # 第 1 列標題、第 2 列圖例，表頭在第 3 列
            ws["A1"] = f"設備總表（本季：{result.new.name} ／ 上季：{result.old.name}）"
            ws["A1"].font = Font(name="微軟正黑體", size=14, bold=True)
            legend = [("圖例", None), ("新增", FILL_ADD), ("移除", FILL_REMOVED), ("換機（SN）", FILL_RED),
                      ("異動欄位", FILL_CHANGED), ("需人工確認", FILL_REVIEW), ("紅色三角 = 註解（上季值）", None)]
            for i, (text, color) in enumerate(legend, 1):
                c = ws.cell(row=2, column=i, value=text)
                c.font = Font(name="微軟正黑體", size=11, bold=color is None and i == 1)
                c.alignment = Alignment(horizontal="center" if color else "left")
                if color:
                    c.fill = fill(color)
            col_no = {name: i + 1 for i, name in enumerate(MASTER_COLS)}
            for r_idx, row in enumerate(result.master, 4):
                m = row.mark
                if m.row_fill:
                    for c_idx in range(1, len(MASTER_COLS) + 1):
                        ws.cell(row=r_idx, column=c_idx).fill = fill(m.row_fill)
                if m.status:
                    ws.cell(row=r_idx, column=1).font = Font(name="微軟正黑體", size=12, bold=True)
                if m.status == "需確認":
                    ws.cell(row=r_idx, column=1).fill = fill(FILL_REVIEW)
                for col, color in m.cells.items():
                    ws.cell(row=r_idx, column=col_no[col]).fill = fill(color)
                for col, text in m.comments.items():
                    cm = Comment(text, "Network Analysis Tool")
                    cm.width, cm.height = 260, 60 + 15 * text.count("\n")
                    ws.cell(row=r_idx, column=col_no[col]).comment = cm
            last = get_column_letter(len(MASTER_COLS))
            ws.auto_filter.ref = f"A3:{last}{max(3, len(result.master) + 3)}"
            ws.freeze_panes = "D4"
            ws.column_dimensions[get_column_letter(col_no["System Log"])].width = 60
            ws.column_dimensions[get_column_letter(col_no["變更說明"])].width = 50
            wrap_cells(ws, 3)
        elif name == "摘要":
            for row in ws.iter_rows(min_row=2):
                label = str(row[0].value or "")
                if label in SUMMARY_SECTIONS:
                    for c in row:
                        c.font, c.fill = bold, fill("F1EFE8")
                for key, color in SUMMARY_FILLS.items():
                    if label.startswith(key):
                        row[2].fill = fill(color)
        elif name in DETAIL_FILLS and result.sheets.get(name):
            row_color, cols = DETAIL_FILLS[name]
            header = [c.value for c in ws[1]]
            targets = [header.index(c) + 1 for c in (cols or ()) if c in header]
            cell_color = {"換機與成員變更": FILL_RED, "欄位異動": FILL_CHANGED, "需人工確認": FILL_REVIEW}.get(name)
            for row in ws.iter_rows(min_row=2):
                for c in row:
                    if row_color:
                        c.fill = fill(row_color)
                    elif c.column in targets and c.value:
                        c.fill = fill(cell_color)
            ws.freeze_panes = "A2"
            wrap_cells(ws, 1)
    return decorate


def write_compare_excel(path: str, result: CompareResult):
    write_workbook(path, build_compare_sheets(result), decorate=_decorate_compare(result))


def compare_items(result: CompareResult) -> List[Tuple[str, str, str]]:
    """每台有變化的設備 / AP 一行（狀態, 名稱, 變更說明），依新增 → 移除 → 換機 → 異動 → 需確認排序；
    GUI / CLI 記錄與網頁版預覽共用。"""
    rows = [r for r in result.master if r.mark.status]
    rows.sort(key=lambda r: STATUS_ORDER.index(r.mark.status))
    return [(("AP " if r.is_ap else "") + r.mark.status, r.label, r.values["變更說明"]) for r in rows]


def compare_log_lines(result: CompareResult) -> List[str]:
    """GUI / CLI 顯示用的比對摘要。"""
    lines = [f"[比對] 上季：{result.old.name}（{len(result.old.devices)} 台設備、{len(result.old.aps)} 支 AP）",
             f"[比對] 本季：{result.new.name}（{len(result.new.devices)} 台設備、{len(result.new.aps)} 支 AP）"]
    lines += [f"[{cat}] {name}｜{desc}" if desc else f"[{cat}] {name}" for cat, name, desc in compare_items(result)]
    c = result.counts()
    unit = lambda name: "支" if "AP" in name else "筆" if name == "需人工確認" else "台"
    lines.append("｜".join(f"{name} {c[name]} {unit(name)}" for name in DETAIL_SHEETS))
    return lines


def default_compare_name(old_path: str, new_path: str) -> str:
    stem = lambda p: os.path.splitext(os.path.basename(p))[0]
    return f"維護設備比對_{stem(old_path)}_vs_{stem(new_path)}.xlsx"


# ==============================================================================
# 15-1. 介面健康檢查：各平台介面計數器 → 問題介面判斷
# ==============================================================================
#
# 各平台資料來源（缺少的指令只會讓對應欄位空白，不會中斷；報表「平台與指令」分頁同步列出）：
#   Cisco IOS / IOS-XE / C9800 / NX-OS  show interfaces、show interfaces status、show interfaces counters errors、
#                                       show interfaces status err-disabled、show errdisable recovery、show logging、
#                                       show interfaces transceiver detail（NX-OS：show interface transceiver details）
#   Aruba AOS-CX                        show interface、show interface brief、show interface transceiver detail
#   Cisco C1300                         show interfaces status、show interfaces counters detailed（或逐 port）、
#                                       show errdisable interfaces、show fiber-ports optical-transceiver
#   FortiGate                           get system interface physical、diagnose hardware deviceinfo nic <port>、
#                                       get system interface transceiver
#   AireOS WLC                          show port summary、show stats port detailed / summary <port>
# 各平台先轉成同一組計數器名稱（in_pkts / crc / collisions …），再用同一套規則判斷（evaluate_interface）。
#
# 判斷規則依官方文件（來源見 HEALTH_RULES，報表「判斷規則」分頁同步列出）：
#   - err-disabled：port 已被關閉，不收送任何流量（Cisco 69980）；AOS-CX「State information: Disabled by …」同義
#   - Collisions 只在半雙工有效，全雙工出現 → 雙工不符（Cisco 12027、Fortinet 306050）
#   - 全雙工下 CRC / FCS / Alignment / Runts 增加 → 實體層或雙工不符（Cisco 12027、Fortinet CRC KB、Aruba Central）
#   - 半雙工：錯誤佔總流量 1% 以內通常可接受（Cisco 12027）
#   - Output drops 以「drops ÷ 輸出量」計算比例（Cisco 220491）；Catalyst 9000 以 bytes 計
#   - NX-OS Stomped CRC：錯誤來自上游 cut-through 設備，不是本鏈路（Cisco 216239）
# Link down 次數不列入判定：Log 涵蓋期間不一定、終端關機 / 省電也會 down（Cisco 218397 要先判斷是否預期），
#   真正的 link flap 由設備自己的 link-flap 偵測（Cisco 預設 10 秒 5 次）err-disable，已由 err-disabled 規則涵蓋；
#   Log 內曾 err-disable 但目前已恢復的 port 另列「注意」。次數只放在介面明細供參考。
# 計數器是「上次清除以來」的累計值，單次快照看不出是否持續增加：
#   報表列出 Last clearing，並以比例而非絕對數字分級；確認時依官方建議 clear counters 後再觀察。
# 比例門檻（全雙工 CRC、Output drops）官方沒有給固定數字，為本工具的預設值，集中在下方常數，可依現場調整。

LV_OK, LV_NOTE, LV_WARN, LV_CRIT = 0, 1, 2, 3
LEVEL_NAME = {LV_CRIT: "嚴重", LV_WARN: "警告", LV_NOTE: "注意", LV_OK: "正常"}
LEVEL_FILL = {LV_CRIT: "FF9999", LV_WARN: "FFE699", LV_NOTE: "FFFF99", LV_OK: "C6EFCE"}
FILL_NODATA = "D9D9D9"

CRC_RATIO_WARN = 1e-4            # 全雙工 CRC / 輸入封包 ≥ 0.01% → 警告（> 0 → 注意）【工具預設值】
HALF_DUPLEX_ERR_RATIO = 0.01     # 半雙工錯誤 / 輸入封包 ≥ 1% → 警告【Cisco 12027】
DROP_RATIO_NOTE = 1e-3           # Output drops ≥ 0.1% → 注意【工具預設值】
DROP_RATIO_WARN = 1e-2           # Output drops ≥ 1% → 警告【工具預設值】

DOC_ERRDISABLE = "https://www.cisco.com/c/en/us/support/docs/lan-switching/spanning-tree-protocol/69980-errdisable-recovery.html"
DOC_PORT = "https://www.cisco.com/c/en/us/support/docs/switches/catalyst-6500-series-switches/12027-53.html"
DOC_DROPS = "https://www.cisco.com/c/en/us/support/docs/switches/catalyst-9600-series-switches/220491-understand-output-drops-on-high-speed-in.html"
DOC_FLAP = "https://www.cisco.com/c/en/us/support/docs/switches/catalyst-9500-series-switches/218397-troubleshoot-port-flaps-on-catalyst-9000.html"
DOC_STOMP = "https://www.cisco.com/c/en/us/support/docs/switches/nexus-9000-series-switches/216239-nexus-9000-cloud-scale-asic-crc-identifi.html"
DOC_CX_INT = "https://arubanetworking.hpe.com/techdocs/AOS-CX/10.14/HTML/fundamentals_6300-6400/Content/Chp_IfaceCfg/Iface_cmds/sho-int-10.htm"
DOC_C1300 = "https://www.cisco.com/c/en/us/td/docs/switches/campus-lan-switches-access/Catalyst-1200-and-1300-Switches/cli/C1300-cli/ethernet-configuration-commands.html"
DOC_FGT_NIC = "https://docs.fortinet.com/document/fortigate/7.4.3/administration-guide/306050"
DOC_WLC = "https://www3-realm.cisco.com/en/US/docs/wireless/controller/7.5/command/reference/cr75_chapter_011.html"
DOC_DOM = "https://www.cisco.com/c/en/us/support/docs/ios-nx-os-software/ios-xe-17/226619-troubleshoot-transceivers-in-cisco-ios.html"
DOC_DOM_LEVEL = "https://documentation.meraki.com/Switching/MS_-_Switches/Operate_and_Maintain/How-Tos/Digital_Optical_Monitoring"
DOC_LINK_BUDGET = ("https://www.cisco.com/c/en/us/support/docs/optical-networking/"
                   "ons-15454-sonet-multiservice-provisioning-platform-mspp/27042-max-att-27042.html")
DOC_CDP = "https://www.cisco.com/E-Learning/bulk/public/tac/cim/cib/using_cisco_ios_software/cmdrefs/show_cdp_neighbors.htm"
# Rx 餘裕：距模組 Low Warn 門檻不到此值（dB）時列「注意」。依 Cisco 27042 的系統餘裕
# 「patch cords, cable bend, unpredictable optical attenuation events … around 3dB」
DOM_RX_MARGIN_DB = 3.0

# (等級, 規則, 條件, 說明, 官方文件)：報表「判斷規則」分頁
HEALTH_RULES = [
    ("嚴重", "err-disabled", "Cisco / C1300：介面為 err-disabled（原因取自 status err-disabled / errdisable 表格 / Log）；"
     "AOS-CX：Admin up 但 State information 為「Disabled by …」",
     "port 已被系統關閉，不收送任何流量；先排除原因再恢復", DOC_ERRDISABLE),
    ("注意", "曾 err-disabled（已恢復）", "Log 有 %PM-4-ERR_DISABLE，但目前狀態不是 err-disabled",
     "多為 errdisable recovery 自動恢復；原因若是 link-flap（Cisco 預設 10 秒內 5 次）代表實體層曾不穩", DOC_ERRDISABLE),
    ("警告", "半雙工連線", "已連線且雙工為 half / a-half",
     "雙工不符造成極慢、斷續、斷線；兩端都 auto 或都固定 full", DOC_PORT),
    ("警告", "全雙工出現 collisions", "非半雙工，但 collisions / late collision / excessive collision > 0",
     "Collisions 只在半雙工有效（Fortinet 306050），全雙工出現代表雙工不符", DOC_PORT),
    ("注意 / 警告", "CRC / FCS 錯誤（全雙工）",
     f"CRC+Runts+Align+Symbol > 0 為注意；佔輸入封包 ≥ {CRC_RATIO_WARN:.2%} 為警告",
     "實體層（線材、光模組、port、網卡）或雙工不符；門檻比例為工具預設值", DOC_PORT),
    ("警告", "錯誤過多（半雙工）", f"半雙工錯誤佔輸入封包 ≥ {HALF_DUPLEX_ERR_RATIO:.0%}",
     "Cisco：半雙工錯誤 1% 以內通常可接受", DOC_PORT),
    ("注意", "Stomped CRC（NX-OS）", "Stomped CRC > 0",
     "錯誤來自上游 cut-through 設備，不是本鏈路；NX-OS 10.2(1) 起才有此計數器", DOC_STOMP),
    ("注意", "Giants", "Giants / Oversize > 0", "多為對端網卡問題", DOC_PORT),
    ("注意", "Input 緩衝不足", "overrun / ignored / no buffer > 0（FortiGate：Rx_Dropped、Rx_Over_Errors）",
     "broadcast storm 或突發流量；FortiGate Rx_Dropped = 緩衝區不足", DOC_PORT),
    ("注意", "Output errors", "output errors > 0", "輸出佇列不足或介面超額使用", DOC_FLAP),
    ("注意 / 警告", "Output drops", f"drops ÷ 輸出量 ≥ {DROP_RATIO_NOTE:.1%} 注意、≥ {DROP_RATIO_WARN:.0%} 警告；C9000 以 bytes 計",
     "多為超額訂閱 / micro-burst；門檻比例為工具預設值", DOC_DROPS),
    ("嚴重 / 警告", "光模組 DOM（光功率、Tx bias、溫度、電壓）",
     "超過模組自己回報的告警（Alarm）門檻為嚴重、警告（Warning）門檻為警告；Tx / Rx 光功率與 Tx bias 只在已連線時判定",
     "門檻由光模組提供，不另訂數字；分級依 Cisco Meraki DOM（Alarm = Critical、Warning = Warning）。"
     "處理：比對對端光功率，換已知正常的光模組 / 跳線 / port 測試（Cisco 226619）", DOC_DOM_LEVEL),
    ("注意", "光模組 Rx 餘裕不足",
     f"已連線、Rx 光功率還沒到 Low Warn 門檻，但只差不到 {DOM_RX_MARGIN_DB:g} dB",
     "Cisco 27042：系統餘裕（跳線、彎折、不可預期的衰減）約 3 dB；餘裕不足時接頭髒污或多一段跳線就會告警。"
     "模組沒有提供門檻（例：AOS-CX 只有 Recent Alarms）時不判斷", DOC_LINK_BUDGET),
    ("定位", "光纖鏈路損耗（對端 Tx − 本端 Rx）",
     "兩端的 Log 都有光模組讀值，且 CDP / LLDP 鄰居對得到對端 port",
     "不另訂損耗門檻（依距離、光纖種類、接頭數而異）。本端 Rx 異常時：對端 Tx 正常 → 問題在光纖路徑"
     "（接頭、跳線、配線架、彎折）；對端 Tx 也異常 → 先處理對端光模組（Cisco 226619 步驟：檢查鄰居設備資料）",
     DOC_DOM),
    ("僅供參考", "Link down / Link transitions", "Cisco：Log 內 down 次數；AOS-CX：Link transitions",
     "不列入判定：Log 涵蓋期間不一定、終端關機 / 省電也會 down；真正的 flap 由 link-flap err-disable 規則判斷",
     DOC_FLAP),
    ("不判定", "notconnect / disabled", "未接線、管理性關閉", "多數交換器本來就有未接線的 port", DOC_PORT),
]

# (平台, 收集指令, 欄位對應, 官方文件)：報表「平台與指令」分頁
HEALTH_PLATFORMS = [
    ("Cisco IOS / IOS-XE / C9800", "show interfaces\nshow interfaces status\nshow interfaces counters errors\n"
     "show interfaces status err-disabled\nshow errdisable recovery\nshow logging\nshow clock\n"
     "show interfaces transceiver detail\nshow cdp neighbors detail\nshow lldp neighbors detail",
     "CRC、runts、giants、collisions、late collision、overrun、ignored、no buffer、output errors、"
     "Total output drops（C9000 以 bytes 計）；FCS-Err / Align-Err / Single-Col… 由 counters errors 補；"
     "光模組：值後旗標 ++ / + / - / --，與 High Alarm / High Warn / Low Warn / Low Alarm 門檻；"
     "對端：CDP「Interface: … Port ID (outgoing port): …」、LLDP「Local Intf / Port id / System Name」", DOC_PORT),
    ("Cisco NX-OS", "show interface\nshow interface status\nshow logging\nshow interface transceiver details\n"
     "show cdp neighbors detail\nshow lldp neighbors detail",
     "CRC、Stomped CRC、output discard、collision、late collision；"
     "光模組：Current Measurement + 旗標，門檻順序 Alarm High / Alarm Low / Warning High / Warning Low；"
     "對端：CDP Device ID 的「(序號)」會去掉，LLDP「Local Port id」", DOC_STOMP),
    ("Aruba AOS-CX", "show interface\nshow interface brief\nshow interface transceiver detail\n"
     "show lldp neighbor-info detail（或 show lldp neighbor-info）",
     "Statistic 表 RX / TX：Packets、Errors、CRC/FCS、Collision、Runts、Giants、Dropped(TX→Output drops)；"
     "Full-/Half-duplex、Speed；Link transitions（僅參考）；State information「Disabled by …」→ err-disabled；"
     "光模組：Status 區塊的值 + Recent Alarms（例：Rx power low alarm）；"
     "對端：「Port」「Neighbor Chassis-Name」「Neighbor Port-ID」", DOC_CX_INT),
    ("Cisco C1300", "show interfaces status\nshow interfaces counters detailed（或 show interfaces counters gi1/0/1…）\n"
     "show errdisable interfaces\nshow fiber-ports optical-transceiver",
     "FCS Errors → CRC；Single / Multiple / Excessive Collision Frames → collisions；Late Collisions；"
     "Oversize Packets → giants；Symbol Errors → 實體層錯誤；show errdisable interfaces → err-disabled；"
     "光模組：功率 mW 轉 dBm，旗標 W = Warning、E = Error", DOC_C1300),
    ("FortiGate", "get system interface physical\ndiagnose hardware deviceinfo nic <port>（每個 port 各一次）\n"
     "get system interface transceiver",
     "Rx_CRC_Errors → CRC；Collisions / Tx_Aborted_Errors → collisions；Tx_Window_Errors → late collision；"
     "Rx_Dropped / Rx_Over_Errors → 緩衝不足；Speed / Duplex / link_status；"
     "光模組：旗標同 Cisco，「?」= suspect 不判定", DOC_FGT_NIC),
    ("AireOS WLC", "show port summary\nshow stats port detailed <port>（或 summary <port>）",
     "Physical Status（1000 Full）、Link Status；FCS Errors → CRC；Alignment；Undersize → runts；"
     "Single / Multiple / Excessive Coll → collisions；Packets Received With Error / Transmit Errors", DOC_WLC),
]

# 介面名稱：長名稱 / 縮寫 → 族群代碼（show interfaces 用長名稱，status 用縮寫）
IFACE_FAMILY = [("twentyfivegige", "twe"), ("twogigabitethernet", "tw"), ("fivegigabitethernet", "fi"),
                ("tengigabitethernet", "te"), ("fortygigabitethernet", "fo"), ("hundredgige", "hu"),
                ("appgigabitethernet", "ap"), ("gigabitethernet", "gi"), ("fastethernet", "fa"),
                ("ethernet", "eth"), ("port-channel", "po"), ("mgmt", "mgmt")]
IFACE_SHORT = {"twe": "Twe", "tw": "Tw", "fi": "Fi", "te": "Te", "fo": "Fo", "hu": "Hu", "ap": "Ap",
               "gi": "Gi", "fa": "Fa", "eth": "Eth", "po": "Po", "mgmt": "mgmt"}
PHYSICAL_FAMILIES = {"twe", "tw", "fi", "te", "fo", "hu", "gi", "fa", "eth", "mgmt"}
IFACE_NAME_RE = re.compile(r"^([A-Za-z][A-Za-z\-]*?)\s*(\d[\d/.:]*)$")

IFACE_HEADER_RE = re.compile(
    r"^(?P<name>[A-Za-z][\w\-]*\d[\d/.:]*) is (?P<state>administratively down|up|down|deleted)"
    r"(?:\s*\((?P<why>[^)\n]*)\))?(?:, line protocol is (?P<proto>\w+)(?:\s*\((?P<pstat>[^)\n]*)\))?)?[ \t]*$",
    re.M)
STATUS_WORDS = (r"connected|notconnec\w*|disabled|err-?disabled|errDisab\w*|inactive|monitoring|sfpAbsent|"
                r"xcvrAbsen\w*|noOperMem\w*|suspnd|suspended|channelDo\w*|linkFlapE\w*|faulty")
STATUS_WORD_RE = re.compile(rf"(?:{STATUS_WORDS})$", re.I)
STATUS_LINE_RE = re.compile(rf"^(\S+)\s+(.*?)\s*\b({STATUS_WORDS})\s+(\S+)\s+(\S+)\s+(\S+)\s*(.*)$", re.I)
ERRDIS_REASON_LOG_RE = re.compile(r"%PM-\d-ERR_DISABLE:\s*(\S+) error detected on (\S+?)[,\s]")
FLAP_RE = re.compile(r"%LINK-3-UPDOWN: Interface (\S+?), changed state to down"
                     r"|%ETHPORT-5-IF_DOWN_\w+: Interface (\S+?) is down")

# 計數器的數字：64 位元最多 20 位。限制長度並且不從數字中間開始找，遇到超長的亂碼數字才不會卡住
CNT = r"(?<!\d)\d{1,20}"
# show interfaces 計數器：(欄位, Regex)。IOS 以逗號分隔，NX-OS 以空白分隔，兩者共用
IFACE_COUNTERS = [
    ("in_pkts", rf"({CNT}) (?:packets input|input packets)"),
    ("out_pkts", rf"({CNT}) (?:packets output|output packets)"),
    ("out_bytes", rf"{CNT} (?:packets output|output packets),?\s+({CNT}) bytes"),
    ("runts", rf"({CNT}) runts"), ("giants", rf"({CNT}) giants"), ("crc", rf"({CNT}) CRC"),
    ("in_errors", rf"({CNT}) input errors?\b"), ("frame", rf"({CNT}) frame\b"), ("overrun", rf"({CNT}) overrun\b"),
    ("ignored", rf"({CNT}) ignored"), ("no_buffer", rf"({CNT}) no buffer"),
    ("out_errors", rf"({CNT}) output errors?\b"), ("collisions", rf"({CNT}) collisions?\b"),
    ("late_col", rf"({CNT}) late collisions?\b"), ("resets", rf"({CNT}) interface resets"),
    ("stomped", rf"({CNT}) Stomped CRC"), ("out_drops", rf"Total output drops: ({CNT})|({CNT}) output discard"),
]
IFACE_COUNTER_RES = [(k, re.compile(p, re.I)) for k, p in IFACE_COUNTERS]
LAST_CLEAR_RE = re.compile(r'Last clearing of "show interfaces?" counters (\S+)', re.I)
DUPLEX_RE = re.compile(r"^[ \t]*(full|half|auto)-duplex,\s*([^,\n]+)", re.I | re.M)
DESC_RE = re.compile(r"^[ \t]*Description:[ \t]*(.*)$", re.M)


def fmt_ratio(x: float) -> str:
    """比例 → 百分比字串，小數位數隨大小調整（0.5% / 0.012% / 0.00004%）。"""
    if x <= 0:
        return "0%"
    pct = x * 100
    digits = min(8, max(2, 1 - int(math.floor(math.log10(pct)))))     # 至少 2 位有效數字
    return f"{pct:.{digits}f}%"


def iface_key(name: str) -> Tuple[str, str]:
    """介面名稱 → (族群代碼, 編號)；長名稱與縮寫對到同一個鍵（GigabitEthernet1/0/1 ⇔ Gi1/0/1）。"""
    m = IFACE_NAME_RE.match(name.strip())
    if not m:
        return name.strip().lower(), ""
    prefix = m.group(1).lower()
    for long_name, code in IFACE_FAMILY:
        if prefix == long_name:
            return code, m.group(2)
    short = {"et": "eth", "eth": "eth"}.get(prefix, prefix)
    for code in IFACE_SHORT:
        if short == code:
            return code, m.group(2)
    for long_name, code in IFACE_FAMILY:              # 其他縮寫（GigE、TenGig…）以字首判斷
        if long_name.startswith(prefix) and len(prefix) >= 2:
            return code, m.group(2)
    return prefix, m.group(2)


def iface_short(name: str) -> str:
    code, num = iface_key(name)
    return f"{IFACE_SHORT.get(code, code)}{num}" if num else name


def is_physical(name: str) -> bool:
    return iface_key(name)[0] in PHYSICAL_FAMILIES


def natural_key(text: str) -> list:
    """「Gi1/0/10」排在「Gi1/0/9」之後、「port10」排在「port9」之後。"""
    return [int(x) if x.isdigit() else x.lower() for x in re.split(r"(\d+)", text)]


def fixed_columns(text: str) -> List[List[str]]:
    """
    以「-- ------- ----」虛線列切出固定寬度欄位（AireOS show port summary 這類兩列標題、值含空白的表格，
    例：Physical Status「1000 Full」）。回傳虛線以下每一列依欄位切開的值；欄位意義由呼叫端依位置決定
    （標題列可能被 CommandIndex 去掉行首空白，不能拿來對位置）。
    """
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if re.fullmatch(r"[ \t]*-+(?:[ \t]+-+)+[ \t]*", line):
            starts = [m.start() for m in re.finditer(r"-+", line)]
            break
    else:
        return []
    bounds = list(zip(starts, starts[1:] + [None]))
    return [[(line[a:b] if b else line[a:]).strip() for a, b in bounds] for line in lines[i + 1:] if line.strip()]


@dataclass
class Finding:
    level: int
    title: str                       # 一句話說明（含數字）
    advice: str                      # 建議處理方式
    key: str = ""                    # 規則代碼（dom:rx = Rx 光功率；對端資料補充建議時用）
    base_advice: str = ""            # 補上對端資料前的原始建議（重複配對時以此為底，不會越接越長）


@dataclass
class IfaceRow:
    """一個實體介面：狀態、計數器、光模組讀值與判斷結果（各平台 collector 產生，evaluate_interface 判斷）。"""
    name: str                        # 縮寫（Gi1/0/1）；其他平台用原名（1/1/1、port1、Port 1）
    desc: str = ""
    status: str = ""                 # connected / notconnect / err-disabled / disabled
    vlan: str = ""
    duplex: str = ""                 # full / half / a-full / a-half / auto
    speed: str = ""
    ptype: str = ""
    counters: Dict[str, int] = field(default_factory=dict)
    last_clear: str = ""
    flaps: int = 0                   # Link down（Cisco Log）/ Link transitions（AOS-CX）；僅供參考，不判定
    errdis_reason: str = ""
    past_errdis: str = ""            # Log 內曾 err-disable 的原因（目前已非 err-disabled）
    drop_pct: Optional[float] = None
    dom: Dict[str, "DomReading"] = field(default_factory=dict)   # 光模組：temp / volt / bias / tx / rx
    findings: List[Finding] = field(default_factory=list)
    rx_margin: Optional[float] = None     # Rx − Low Warn（dB）；模組沒提供門檻時為 None
    nbr_host: str = ""                    # CDP / LLDP 回報的對端設備與 port（原樣）
    nbr_port: str = ""
    peer: str = ""                        # 對到的對端「Hostname port」（對端 Log 沒放入時為 CDP / LLDP 原樣）
    peer_tx: Optional[float] = None       # 對端 Tx 光功率（dBm）
    peer_tx_rank: int = 0                 # 對端 Tx 狀態：0 正常、1 Warning、2 Alarm
    loss: Optional[float] = None          # 鏈路損耗 = 對端 Tx − 本端 Rx（dB）

    @property
    def level(self) -> int:
        return max((f.level for f in self.findings), default=LV_OK)

    def dom_value(self, param: str) -> Optional[float]:
        r = self.dom.get(param)
        return r.value if r else None

    def c(self, key: str) -> int:
        return self.counters.get(key, 0)


@dataclass
class HealthDevice:
    """一台設備的介面健康檢查結果。"""
    host: str
    ip: str
    model: str
    dev_type: str
    source: str
    supported: bool
    rows: List[IfaceRow] = field(default_factory=list)
    note: str = ""                   # 無資料 / 未支援 / 只有狀態的說明
    serials: List[str] = field(default_factory=list)     # 比對上季報表時配對設備用（同維護設備比對）

    @property
    def has_data(self) -> bool:
        return bool(self.rows)

    @property
    def level(self) -> int:
        return max((r.level for r in self.rows), default=LV_OK)

    def count(self, level: int) -> int:
        return sum(1 for r in self.rows if r.level == level)

    @property
    def result(self) -> str:
        if not self.supported:
            return "此平台未支援"
        return LEVEL_NAME[self.level] if self.has_data else "無介面資料"

    def top_issue(self) -> str:
        worst = max(self.rows, key=lambda r: r.level, default=None)
        if not worst or worst.level == LV_OK:
            return self.note
        f = max(worst.findings, key=lambda x: x.level)
        return f"{worst.name} {f.title}"

    def last_clear(self) -> str:
        values = Counter(r.last_clear for r in self.rows if r.last_clear)
        return values.most_common(1)[0][0] if values else ""


# ── 光模組 DOM（Digital Optical Monitoring）────────────────────────────────
# 門檻由光模組自己回報（High Alarm / High Warn / Low Warn / Low Alarm），本工具不另訂數字：
#   Cisco IOS-XE  show interfaces transceiver detail：值後旗標「++ high alarm、+ high warning、- low warning、
#                 -- low alarm」，每列後接 4 個門檻（High Alarm / High Warn / Low Warn / Low Alarm）；括號內為 A2D 讀值
#   Cisco NX-OS   show interface transceiver details：值 + 旗標，門檻順序為 Alarm High / Alarm Low / Warning High / Low
#   Aruba AOS-CX  show interface transceiver detail：Status 區塊的值 + 「Recent Alarms」清單（例：Rx power low alarm）
#   Cisco C1300   show fiber-ports optical-transceiver：功率單位 mW（轉 dBm 顯示），旗標 W = Warning、E = Error
#   FortiGate     get system interface transceiver：表格或「Measurement Unit Value High Alarm …」格式，旗標同 Cisco，
#                 「?」= suspect（數值不可信，不判定）
# 分級依 Cisco Meraki DOM 文件：Alarm（含 C1300 Error）= Critical → 嚴重、Warning → 警告。
# 有門檻時同時用「值 vs 門檻」與設備旗標判斷，取較嚴重者；門檻全部相同（例：全 0、-inf）視為模組未提供。
# Tx / Rx 光功率與 Tx bias 只在已連線時判定（未接光纖、shutdown 時本來就是低告警）；溫度、電壓不論狀態都判定。
DOM_LABEL = {"rx": ("Rx 光功率", "dBm"), "tx": ("Tx 光功率", "dBm"), "bias": ("Tx bias", "mA"),
             "temp": ("模組溫度", "°C"), "volt": ("電壓", "V")}
DOM_LINK_PARAMS = ("rx", "tx", "bias")
DOM_FLAGS = {"++": "high alarm", "+": "high warning", "-": "low warning", "--": "low alarm"}
DOM_STATE_TEXT = {"high alarm": ("高於告警上限", 0), "high warning": ("高於警告上限", 1),
                  "low warning": ("低於警告下限", 2), "low alarm": ("低於告警下限", 3),
                  "warning": ("模組回報 Warning", None), "error": ("模組回報 Error", None)}
DOM_ADVICE = {
    "rx": "比對對端 Tx 光功率與光纖路徑（跳線、配線架、衰減器）；換已知正常的光模組 / 跳線 / port 測試（Cisco 226619）",
    "tx": "發射端光模組可能故障；換已知正常的光模組 / port 測試，確認模組相容（Cisco 226619）",
    "bias": "雷射驅動電流異常，多為光模組本身；換已知正常的光模組測試（Cisco 226619）",
    "temp": "檢查機房溫度、風扇與通風，並確認光模組相容；持續異常換模組",
    "volt": "供電異常，換已知正常的光模組 / port 測試（Cisco 226619）",
}
DOM_NAME = {"temperature": "temp", "voltage": "volt", "current": "bias", "tx bias": "bias", "tx power": "tx",
            "rx power": "rx", "transmit power": "tx", "receive power": "rx"}
NUM_TOKEN_RE = re.compile(r"[-+]?\d+(?:\.\d+)?")


def _dom_rank(state: str) -> int:
    return 2 if "alarm" in state or state == "error" else 1 if "warning" in state else 0


def _num(token: str) -> Optional[float]:
    return float(token) if NUM_TOKEN_RE.fullmatch(token) else None


@dataclass
class DomReading:
    """光模組的一項讀值（溫度、電壓、Tx bias、Tx / Rx 光功率其中之一）與模組自帶的門檻。"""
    value: Optional[float] = None
    flag: str = ""                   # high alarm / high warning / low warning / low alarm / warning / error
    limits: Optional[Tuple[float, float, float, float]] = None     # High Alarm, High Warn, Low Warn, Low Alarm

    @property
    def state(self) -> str:
        """依門檻與設備旗標判斷，取較嚴重者（門檻全部相同 = 模組未提供）。"""
        by_limit = ""
        if self.value is not None and self.limits and len(set(self.limits)) > 1:
            ha, hw, lw, la = self.limits
            v = self.value
            by_limit = ("high alarm" if v > ha else "low alarm" if v < la else
                        "high warning" if v > hw else "low warning" if v < lw else "")
        return max((by_limit, self.flag), key=_dom_rank)


def _dom_values(tokens: List[str]) -> DomReading:
    """「值 [旗標] 門檻×4」（門檻可省略）→ DomReading；門檻順序為 High Alarm / High Warn / Low Warn / Low Alarm。"""
    flag = next((DOM_FLAGS[t] for t in tokens if t in DOM_FLAGS), "")
    if "?" in tokens:                                    # FortiGate suspect：數值不可信
        return DomReading()
    nums = [t for t in tokens if t not in DOM_FLAGS]
    if len(nums) >= 5:
        limits = tuple(_num(x) for x in nums[-4:])
        return DomReading(_num(nums[-5]), flag, limits if None not in limits else None)
    return DomReading(_num(nums[0]) if nums else None, flag)


def _dom_merge(dst: Dict[str, DomReading], param: str, reading: DomReading):
    """多通道（QSFP lane）取最嚴重的一個；同等級保留先出現且有值的。"""
    if reading.value is None and not reading.flag:
        return
    old = dst.get(param)
    info = lambda r: (r.value is not None, r.limits is not None)          # 同等級時保留資訊較完整的（有值、有門檻）
    if old is None or _dom_rank(reading.state) > _dom_rank(old.state) or \
            (_dom_rank(reading.state) == _dom_rank(old.state) and info(reading) > info(old)):
        dst[param] = reading


def parse_ios_transceiver(text: str) -> Dict[str, Dict[str, DomReading]]:
    """Cisco IOS / IOS-XE show interfaces transceiver detail → {介面名: {參數: DomReading}}。"""
    out: Dict[str, Dict[str, DomReading]] = {}
    param, last = "", ""
    for raw in text.splitlines():
        line = re.sub(r"\([^)]*\)", " ", raw)            # 去掉括號內的 A2D 讀值與單位
        tokens = line.split()
        if not tokens:
            continue
        if is_physical(tokens[0]):
            last, tokens = tokens[0], tokens[1:]
        elif not (last and raw[:1].isspace() and tokens[0].isdigit() and len(tokens) >= 5):
            for word, p in (("Temperature", "temp"), ("Voltage", "volt"), ("Current", "bias"),
                            ("Transmit Power", "tx"), ("Receive Power", "rx")):
                if word in raw:
                    param = p
            continue                                     # 標題列；數字開頭的縮排列 = 同一介面的其他 lane
        if param and last:
            _dom_merge(out.setdefault(last, {}), param, _dom_values(tokens))
    return out


def parse_nxos_transceiver(text: str) -> Dict[str, Dict[str, DomReading]]:
    """NX-OS show interface transceiver details：門檻順序為 Alarm High / Alarm Low / Warning High / Warning Low。"""
    out: Dict[str, Dict[str, DomReading]] = {}
    heads = list(re.finditer(r"^(Ethernet\d\S*)\s*$", text, re.M))
    for i, m in enumerate(heads):
        block = text[m.end():heads[i + 1].start() if i + 1 < len(heads) else len(text)]
        for row in re.finditer(r"^[ \t]*(Temperature|Voltage|Current|Tx Power|Rx Power)[ \t]+(.+)$", block, re.M):
            tokens = [t for t in row.group(2).split() if t in DOM_FLAGS or t == "?" or _num(t) is not None
                      or t.upper() == "N/A"]
            nums = [t for t in tokens if t not in DOM_FLAGS]
            if not nums:
                continue                                 # 「Current Alarms Warnings」標題列
            if len(nums) >= 5:                           # 值, Alarm High, Alarm Low, Warning High, Warning Low
                v, ah, al, wh, wl = nums[:5]
                flags = [t for t in tokens if t in DOM_FLAGS]
                tokens = [v] + flags + [ah, wh, wl, al]
            _dom_merge(out.setdefault(m.group(1), {}), DOM_NAME[row.group(1).lower()], _dom_values(tokens))
    return out


def parse_aoscx_transceiver(text: str) -> Dict[str, Dict[str, DomReading]]:
    """AOS-CX show interface transceiver detail（值 + Recent Alarms）與 threshold-violations 表格。"""
    out: Dict[str, Dict[str, DomReading]] = {}
    alarm_re = re.compile(r"(Rx power|Tx power|Tx bias|Temperature|Voltage)\s+(high|low)\s+(alarm|warning)", re.I)
    heads = list(re.finditer(r"^Transceiver in (\S+)\s*$", text, re.M))
    for i, m in enumerate(heads):
        block = text[m.end():heads[i + 1].start() if i + 1 < len(heads) else len(text)]
        dom = out.setdefault(m.group(1), {})
        for label, pat in (("temp", rf"Temperature\s*:\s*(-?{NUM})\s*C"), ("volt", rf"Voltage\s*:\s*({NUM})\s*V"),
                           ("bias", rf"Tx Bias\s*:\s*({NUM})\s*mA"),
                           ("rx", rf"Rx Power\s*:.*?(-?{NUM})\s*dBm"), ("tx", rf"Tx Power\s*:.*?(-?{NUM})\s*dBm")):
            v = rsearch(rf"^[ \t]*{pat}", block, default="")
            if v:
                dom[label] = DomReading(float(v))
        alarms = re.search(r"Recent Alarms\s*:(.*?)(?:Recent Errors|\Z)", block, re.S | re.I)
        for a in alarm_re.finditer(alarms.group(1) if alarms else ""):
            param = DOM_NAME[a.group(1).lower()]
            reading = dom.get(param) or DomReading()
            _dom_merge(dom, param, DomReading(reading.value, f"{a.group(2).lower()} {a.group(3).lower()}"))
    port = ""
    for line in text.splitlines():                       # threshold-violations（沒有 detail 時也能用）
        head = re.match(r"^(\d+/\d+/\d+)\s", line)
        port = head.group(1) if head else (port if line[:1].isspace() else "")
        a = alarm_re.search(line)
        if port and a and not heads:
            param = DOM_NAME[a.group(1).lower()]
            _dom_merge(out.setdefault(port, {}), param, DomReading(None, f"{a.group(2).lower()} {a.group(3).lower()}"))
    return {k: v for k, v in out.items() if v}


def parse_c1300_transceiver(text: str) -> Dict[str, Dict[str, DomReading]]:
    """C1300 show fiber-ports optical-transceiver：Temp / Voltage / Current / Output / Input Power(mW) / LOS。"""
    out: Dict[str, Dict[str, DomReading]] = {}
    for line in text.splitlines():
        tokens = line.replace("|", " ").split()
        if len(tokens) < 3 or not is_physical(tokens[0]) or tokens[1].lower() == "copper":
            continue
        values: List[List[str]] = []
        for tok in tokens[1:]:
            if tok in ("W", "E") and values:
                values[-1][1] = tok
                continue
            m = re.fullmatch(r"(-?[\d.]+|N/A|N/S)([WE])?", tok)
            if m:
                values.append([m.group(1), m.group(2) or ""])
        dom: Dict[str, DomReading] = {}
        for param, (val, flag) in zip(("temp", "volt", "bias", "tx", "rx"), values):
            v = _num(val)
            if param in ("tx", "rx") and v is not None:
                v = round(10 * math.log10(v), 2) if v > 0 else None       # mW → dBm
            _dom_merge(dom, param, DomReading(v, {"W": "warning", "E": "error"}.get(flag, "")))
        if dom:
            out[tokens[0]] = dom
    return out


def parse_fgt_transceiver(text: str) -> Dict[str, Dict[str, DomReading]]:
    """FortiGate get system interface transceiver：彙總表格（每 port 一列）或單 port 的 Measurement 表。"""
    out: Dict[str, Dict[str, DomReading]] = {}
    current, in_table = "", False
    for line in text.splitlines():
        head = re.match(r"^\s*Interface (\S+?)\s*[:\-]\s", line)
        if head:
            current = head.group(1)
            continue
        if "Tx Power" in line and "Rx Power" in line and "Temperature" in line:
            in_table = True                              # 彙總表格標題
            continue
        if line.strip().startswith("++"):
            in_table = False                             # 旗標說明列 = 表格結束
            continue
        row = re.match(r"^\s*(?:Ch\d+\s+)?(Temperature|Voltage|Tx Bias|Tx Power|Rx Power)\s+\([^)]*\)\s+(.*)$", line)
        if row and current:
            _dom_merge(out.setdefault(current, {}), DOM_NAME[row.group(1).lower()], _dom_values(row.group(2).split()))
            continue
        tokens = line.split()
        if in_table and len(tokens) >= 6 and re.fullmatch(r"[A-Za-z][\w.\-]*\d", tokens[0]):
            values: List[List[str]] = []
            for tok in tokens[1:]:
                if (tok in DOM_FLAGS or tok == "?") and values:
                    values[-1].append(tok)
                else:
                    values.append([tok])
            dom = out.setdefault(tokens[0], {})
            for param, toks in zip(("temp", "volt", "bias", "tx", "rx"), values):
                _dom_merge(dom, param, _dom_values(toks))
    return {k: v for k, v in out.items() if v}


def attach_dom(rows: Dict, dom: Dict[str, Dict[str, DomReading]], key_fn: Callable[[str], object],
               name_fn: Callable[[str], str] = lambda n: n):
    """把光模組讀值掛到介面；介面清單沒有的 port（只有 DOM）也建立一列。"""
    for name, readings in dom.items():
        key = key_fn(name)
        row = rows.get(key)
        if row is None:
            row = rows[key] = IfaceRow(name_fn(name))
        row.dom.update(readings)


def _dom_finding(param: str, r: DomReading) -> Optional[Finding]:
    state = r.state
    rank = _dom_rank(state)
    if not rank:
        return None
    label, unit = DOM_LABEL[param]
    text, idx = DOM_STATE_TEXT.get(state, (state, None))
    limit = f" {r.limits[idx]:g} {unit}" if idx is not None and r.limits and len(set(r.limits)) > 1 else ""
    value = f" {r.value:.2f} {unit}" if r.value is not None else ""
    return Finding(LV_CRIT if rank == 2 else LV_WARN, f"光模組 {label}{value}（{text}{limit}）", DOM_ADVICE[param],
                   key=f"dom:{param}")


def rx_margin(r: DomReading) -> Optional[float]:
    """Rx − Low Warn 門檻（dB）；沒有讀值或模組沒提供門檻（全部相同）時為 None。"""
    if r.value is None or not r.limits or len(set(r.limits)) <= 1:
        return None
    return r.value - r.limits[2]


# ── 對端（CDP / LLDP 鄰居）────────────────────────────────────────────────
# 用途：兩端 Log 都放入時把光纖兩端配成一對，算鏈路損耗（對端 Tx − 本端 Rx），並判斷 Rx 異常是光纖路徑還是對端發射。
#   Cisco IOS / NX-OS  show cdp neighbors detail：「Device ID: SW2」…「Interface: Te1/1/1,  Port ID (outgoing port): Te1/0/1」
#                      NX-OS Device ID 會帶序號「N9K-2(FDO123…)」，另有「System Name:」
#   Cisco IOS / NX-OS  show lldp neighbors detail：「Local Intf: Te1/1/1」（NX-OS：「Local Port id:」）、「Port id:」、「System Name:」
#   Aruba AOS-CX       show lldp neighbor-info detail：「Port : 1/1/49」「Neighbor Chassis-Name : …」「Neighbor Port-ID : …」
#                      show lldp neighbor-info：LOCAL-PORT CHASSIS-ID PORT-ID PORT-DESC TTL SYS-NAME 表格
CDP_ENTRY_RE = re.compile(r"^[ \t]*Device ID[ \t]*:[ \t]*(\S.*?)[ \t]*$", re.M)
CDP_IFACE_RE = re.compile(r"^[ \t]*Interface[ \t]*:[ \t]*([^,\n]+?)[ \t]*,[ \t]*Port ID \(outgoing port\)[ \t]*:"
                          r"[ \t]*(\S.*?)[ \t]*$", re.M)
LLDP_FIELD_RE = re.compile(r"^[ \t]*(Local Intf|Local Port id|Chassis id|Port id|System Name|System Description|"
                           r"Enabled Capabilities|System Capabilities|IP|Management Address(?:es)?)[ \t]*:[ \t]*(.*?)[ \t]*$",
                           re.I)
CX_LLDP_FIELD_RE = re.compile(r"^[ \t]*(Port|Neighbor Chassis-Name|Neighbor Port-ID|Neighbor Chassis-ID|"
                              r"Neighbor Management-Address|Chassis Capabilities Enabled|Neighbor Chassis-Description)"
                              r"[ \t]*:[ \t]*(.*?)[ \t]*$", re.I)
CX_LLDP_ROW_RE = re.compile(r"^(\d+/\d+/\d+)\s+(\S+)\s+(\S+)\s+.*?\s(\d+)\s+(\S+)\s*$")
IPV4_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")


@dataclass
class Neighbor:
    """CDP / LLDP 回報的一筆鄰居（欄位保留原樣，比對時再正規化）。"""
    local: str                      # 本端介面
    name: str                       # 對端設備名稱（已去掉 NX-OS 的「(序號)」）
    port: str                       # 對端 port
    proto: str                      # CDP / LLDP
    device_id: str = ""             # CDP Device ID 原樣（可能是序號 / MAC，用來對序號）
    platform: str = ""
    ip: str = ""
    caps: str = ""                  # 能力原樣：「Router Switch IGMP」或 LLDP「B,R」
    chassis: str = ""               # LLDP Chassis id（多為 MAC）
    desc: str = ""                  # 版本 / System Description 第一行
    native_vlan: str = ""           # CDP「Native VLAN」（對端宣告的）
    duplex: str = ""                # CDP「Duplex」（對端宣告的）


def neighbor_name(name: str) -> str:
    """CDP / LLDP 回報的設備名稱：去掉 NX-OS 的「(序號)」與前後空白。"""
    return re.sub(r"\([^)]*\)\s*$", "", name.strip()).strip()


def _first_line_after(block: str, label: str) -> str:
    """「Version :」「System Description:」這類值在下一行的欄位：取標籤後第一個非空白行。"""
    m = re.search(rf"^[ \t]*{label}[ \t]*:[ \t]*(.*)$", block, re.M | re.I)
    if not m:
        return ""
    if m.group(1).strip():
        return m.group(1).strip()
    rest = block[m.end():].lstrip("\r\n")
    for line in rest.splitlines():
        if line.strip():
            return line.strip()
    return ""


def parse_cdp_neighbors(text: str) -> List[Neighbor]:
    """
    show cdp neighbors detail（Cisco IOS / IOS-XE / NX-OS / AireOS / C1300 同一格式）→ 鄰居清單。
    NX-OS 有 System Name 時優先用；Platform 與 Capabilities 可能同一行或分兩行。
    """
    out: List[Neighbor] = []
    heads = list(CDP_ENTRY_RE.finditer(text))
    for i, m in enumerate(heads):
        block = text[m.end():heads[i + 1].start() if i + 1 < len(heads) else len(text)]
        name = rsearch(r"^[ \t]*System Name[ \t]*:[ \t]*(\S+)", block) or neighbor_name(m.group(1))
        ip = rsearch(rf"^[ \t]*(?:IP|IPv4)[ \t]*[Aa]ddress[ \t]*:[ \t]*({IPV4})", block, default="")
        common = dict(proto="CDP", device_id=m.group(1).strip(), ip=ip,
                      platform=rsearch(r"^[ \t]*Platform[ \t]*:[ \t]*([^,\n]+?)[ \t]*(?:,|$)", block, default=""),
                      caps=rsearch(r"Capabilities[ \t]*:[ \t]*([^\n]*?)[ \t]*$", block, default=""),
                      desc=_first_line_after(block, "Version"),
                      native_vlan=rsearch(r"^[ \t]*Native VLAN[ \t]*:[ \t]*(\S+)", block, default=""),
                      duplex=rsearch(r"^[ \t]*Duplex[ \t]*:[ \t]*(\S+)", block, default=""))
        for iface in CDP_IFACE_RE.finditer(block):
            out.append(Neighbor(iface.group(1).strip(), name, iface.group(2).strip(), **common))
    return out


def parse_lldp_neighbors(text: str) -> List[Neighbor]:
    """Cisco show lldp neighbors detail（IOS「Local Intf」/ NX-OS「Local Port id」）→ 鄰居清單。"""
    out: List[Neighbor] = []
    entry: Dict[str, str] = {}
    want_desc = False

    def flush():
        local, port, name = entry.get("local intf") or entry.get("local port id"), entry.get("port id"), \
            entry.get("system name")
        if local and port and (name or entry.get("chassis id")):
            ip = entry.get("ip") or entry.get("management address") or entry.get("management addresses") or ""
            out.append(Neighbor(local, neighbor_name(name or entry["chassis id"]), port, "LLDP",
                                ip=ip if IPV4_RE.fullmatch(ip) else "",
                                caps=entry.get("enabled capabilities") or entry.get("system capabilities", ""),
                                chassis=entry.get("chassis id", ""), desc=entry.get("system description", "")))
        entry.clear()

    for line in text.splitlines():
        if want_desc and line.strip():
            entry.setdefault("system description", line.strip())
            want_desc = False
        m = LLDP_FIELD_RE.match(line)
        if not m:
            continue
        key, value = m.group(1).lower(), m.group(2)
        # 新的一筆：IOS 從 Local Intf 開始；NX-OS 從 Chassis id 開始（Local Port id 在後面）
        if key == "local intf" or (key == "chassis id" and ("chassis id" in entry)):
            flush()
        if key == "system description" and not value:
            want_desc = True                       # IOS：描述在下一行
            continue
        if key in ("ip", "management address", "management addresses") and not IPV4_RE.fullmatch(value):
            continue                               # 「Management Addresses:」標題列、IPv6
        if value.lower() in ("null", "not advertised", "- not advertised", "n/a", "-"):
            continue                               # 對方沒送這個 TLV（NX-OS 印 null）
        entry.setdefault(key, value)
    flush()
    return out


def parse_aoscx_neighbors(text: str) -> List[Neighbor]:
    """AOS-CX show lldp neighbor-info detail（或表格）→ 鄰居清單。"""
    out: List[Neighbor] = []
    entry: Dict[str, str] = {}

    def flush():
        if entry.get("port") and (entry.get("neighbor chassis-name") or entry.get("neighbor chassis-id")) \
                and entry.get("neighbor port-id"):
            ip = entry.get("neighbor management-address", "")
            out.append(Neighbor(entry["port"], neighbor_name(entry.get("neighbor chassis-name")
                                                             or entry["neighbor chassis-id"]),
                                entry["neighbor port-id"], "LLDP", ip=ip if IPV4_RE.fullmatch(ip) else "",
                                caps=entry.get("chassis capabilities enabled", ""),
                                chassis=entry.get("neighbor chassis-id", ""),
                                desc=entry.get("neighbor chassis-description", "")))
        entry.clear()

    for line in text.splitlines():
        m = CX_LLDP_FIELD_RE.match(line)
        if m:
            if m.group(1).lower() == "port":
                flush()
            entry.setdefault(m.group(1).lower(), m.group(2))
            continue
        row = CX_LLDP_ROW_RE.match(line)
        if row:
            out.append(Neighbor(row.group(1), neighbor_name(row.group(5)), row.group(3), "LLDP", chassis=row.group(2)))
    flush()
    return out


def _nbr_map(nbrs: List[Neighbor]) -> Dict[str, Tuple[str, str]]:
    out: Dict[str, Tuple[str, str]] = {}
    for n in nbrs:
        out.setdefault(n.local, (n.name, n.port))
    return out


def parse_cdp_detail(text: str) -> Dict[str, Tuple[str, str]]:
    """show cdp neighbors detail → {本端介面: (對端設備, 對端 port)}（介面健康檢查用）。"""
    return _nbr_map(parse_cdp_neighbors(text))


def parse_lldp_detail(text: str) -> Dict[str, Tuple[str, str]]:
    """Cisco show lldp neighbors detail → {本端介面: (對端設備, 對端 port)}。"""
    return _nbr_map(parse_lldp_neighbors(text))


def parse_aoscx_lldp(text: str) -> Dict[str, Tuple[str, str]]:
    """AOS-CX show lldp neighbor-info detail（或表格）→ {本端 port: (對端設備, 對端 port)}。"""
    return _nbr_map(parse_aoscx_neighbors(text))


def attach_neighbors(rows: Dict, nbrs: Dict[str, Tuple[str, str]], key_fn: Callable[[str], object]):
    """鄰居資料掛到已有的介面（不為鄰居另建介面列）。"""
    for local, (host, port) in nbrs.items():
        row = rows.get(key_fn(local))
        if row is not None and not row.nbr_host:
            row.nbr_host, row.nbr_port = host, port


# ── 判斷（所有平台共用）──────────────────────────────────────────────────────

def evaluate_interface(row: IfaceRow, drops_in_bytes: bool = False):
    """依官方文件規則產生 Finding（規則與來源見 HEALTH_RULES）。計數器名稱已由各平台解析統一。"""
    f = row.findings
    c = row.c
    if row.status == "err-disabled":
        reason = f"（原因：{row.errdis_reason}）" if row.errdis_reason else ""
        f.append(Finding(LV_CRIT, f"err-disabled{reason}",
                         "先依原因排除問題，再 shutdown / no shutdown 恢復；show errdisable recovery 可查自動恢復設定"))
    elif row.past_errdis:
        f.append(Finding(LV_NOTE, f"Log 內曾 err-disabled（原因：{row.past_errdis}），目前已恢復",
                         "確認原因是否已排除；link-flap 代表短時間內反覆斷線（Cisco 預設 10 秒 5 次），檢查線材 / 光模組"))
    connected = row.status == "connected"
    half = "half" in row.duplex.lower()
    in_pkts = c("in_pkts")
    if connected and half:
        extra = f"，late collision {c('late_col'):,}" if c("late_col") else ""
        f.append(Finding(LV_WARN, f"半雙工連線（{row.duplex}{extra}）",
                         "確認兩端速度 / 雙工設定一致（兩端都 auto 或都固定 full）；late collision 也可能是線路過長"))
    if not half and (c("collisions") or c("late_col")):
        parts = [f"{n} {c(k):,}" for k, n in (("collisions", "collisions"), ("late_col", "late collision")) if c(k)]
        f.append(Finding(LV_WARN, f"全雙工卻有 {' / '.join(parts)}",
                         "全雙工不應出現 collisions，檢查對端是否為半雙工（雙工不符）"))
    stomped = c("stomped")
    phys = max(c("crc") - stomped, 0) + c("runts") + c("align") + c("symbol")
    if phys:
        ratio = phys / in_pkts if in_pkts else 1.0
        if half:
            if in_pkts and ratio >= HALF_DUPLEX_ERR_RATIO:
                f.append(Finding(LV_WARN, f"半雙工錯誤 {phys:,}（{fmt_ratio(ratio)}）",
                                 "Cisco：半雙工錯誤超過 1% 需處理，建議改為全雙工"))
        else:
            parts = [f"CRC {max(c('crc') - stomped, 0):,}"] + \
                [f"{n} {c(k):,}" for k, n in (("runts", "Runts"), ("align", "Align"), ("symbol", "Symbol"))
                 if c(k)]
            ratio_text = f"（{fmt_ratio(ratio)}）" if in_pkts else "（Log 沒有輸入封包數，無法算比例）"
            level = LV_WARN if in_pkts and ratio >= CRC_RATIO_WARN else LV_NOTE
            f.append(Finding(level, f"{' / '.join(parts)}{ratio_text}",
                             "檢查線材 / 光模組 / 跳線與對端網卡，並確認雙工；clear counters 後觀察是否持續增加"))
    if stomped:
        f.append(Finding(LV_NOTE, f"Stomped CRC {stomped:,}",
                         "錯誤來自上游 cut-through 設備，往對端設備的 ingress 介面追查，不是本鏈路"))
    if c("giants"):
        f.append(Finding(LV_NOTE, f"Giants {c('giants'):,}", "多為對端網卡問題，檢查對端設備與 MTU"))
    buf = {n: c(k) for k, n in (("overrun", "overrun"), ("ignored", "ignored"), ("no_buffer", "no buffer")) if c(k)}
    if buf:
        f.append(Finding(LV_NOTE, "Input " + " / ".join(f"{n} {v:,}" for n, v in buf.items()),
                         "broadcast storm 或突發流量造成緩衝不足，檢查廣播量與迴圈"))
    if c("out_errors"):
        f.append(Finding(LV_NOTE, f"Output errors {c('out_errors'):,}", "輸出佇列不足或介面超額使用，檢查流量與 QoS"))
    drops = c("out_drops")
    base = c("out_bytes") if drops_in_bytes else c("out_pkts")
    if drops and base:
        row.drop_pct = drops / base
        if row.drop_pct >= DROP_RATIO_NOTE:
            f.append(Finding(LV_WARN if row.drop_pct >= DROP_RATIO_WARN else LV_NOTE,
                             f"Output drops {drops:,}（{fmt_ratio(row.drop_pct)}）",
                             "多為超額訂閱或 micro-burst（多對一、10G→1G），檢查流量與佇列 buffer"))
    for param in DOM_LABEL:                              # 光模組：模組自帶門檻
        reading = row.dom.get(param)
        if reading is None or (param in DOM_LINK_PARAMS and not connected):
            continue
        finding = _dom_finding(param, reading)
        if finding:
            f.append(finding)
        if param == "rx":
            row.rx_margin = rx_margin(reading)
            if not finding and row.rx_margin is not None and 0 <= row.rx_margin < DOM_RX_MARGIN_DB:
                low_warn = reading.limits[2]
                f.append(Finding(LV_NOTE, f"光模組 Rx 光功率 {reading.value:.2f} dBm（距 Low Warn {low_warn:g} dBm "
                                          f"只剩 {row.rx_margin:.1f} dB）",
                                 f"系統餘裕建議約 {DOM_RX_MARGIN_DB:g} dB（Cisco 27042：跳線、彎折、不可預期的衰減）；"
                                 "清潔兩端接頭、檢查跳線與配線架", key="dom:rx"))


# ── Cisco IOS / IOS-XE / C9800 / NX-OS ─────────────────────────────────────

def _status_norm(status: str) -> str:
    s = status.lower().replace("_", "")
    if "errdis" in s.replace("-", "") or "linkflape" in s:
        return "err-disabled"
    if s.startswith("notconnec"):
        return "notconnect"
    return status


def parse_show_interfaces(text: str) -> Dict[Tuple[str, str], IfaceRow]:
    """show interfaces（IOS）/ show interface（NX-OS）→ {介面鍵: IfaceRow}。"""
    rows: Dict[Tuple[str, str], IfaceRow] = {}
    heads = list(IFACE_HEADER_RE.finditer(text))
    for i, m in enumerate(heads):
        block = text[m.end():heads[i + 1].start() if i + 1 < len(heads) else len(text)]
        key = iface_key(m.group("name"))
        if key[0] not in PHYSICAL_FAMILIES or key in rows:
            continue
        row = IfaceRow(iface_short(m.group("name")))
        why = " ".join(x for x in (m.group("why"), m.group("pstat")) if x)
        state = m.group("state").lower()
        if re.search(r"err-?disabled|errdisabled|error disabled", why, re.I):
            row.status = "err-disabled"
        elif state == "administratively down" or re.search(r"administratively down", why, re.I):
            row.status = "disabled"
        elif state == "up" and (m.group("proto") or "up").lower() == "up":
            row.status = "connected"
        else:
            row.status = "notconnect"
        counters: Dict[str, int] = {}
        for k, rx in IFACE_COUNTER_RES:
            hit = rx.search(block)
            if hit:
                counters[k] = int(next(g for g in hit.groups() if g is not None))
        row.counters = counters
        d = DUPLEX_RE.search(block)
        if d:
            row.duplex = d.group(1).lower()
            row.speed = d.group(2).strip()
        lc = LAST_CLEAR_RE.search(block)
        row.last_clear = lc.group(1) if lc else ""
        desc = DESC_RE.search(block)
        row.desc = desc.group(1).strip() if desc else ""
        rows[key] = row
    return rows


def parse_interfaces_status(text: str) -> Dict[Tuple[str, str], Dict[str, str]]:
    """show interfaces status → {介面鍵: {status, vlan, duplex, speed, type, name}}。"""
    out: Dict[Tuple[str, str], Dict[str, str]] = {}
    col = -1                                           # 標題列「Status」的欄位起點（固定寬度表格）
    for line in text.splitlines():
        line = line.rstrip()
        if line.split()[:1] == ["Port"] and "Status" in line:
            col = line.index("Status")
            continue
        port = line.split()[0] if line.strip() else ""
        key = iface_key(port)
        if not port or key[0] not in PHYSICAL_FAMILIES:
            continue
        rest = line[col:].split() if col > 0 and len(line) > col and line[col - 1] == " " else []
        if len(rest) >= 4 and STATUS_WORD_RE.match(rest[0]):        # 依欄位位置（Description 有空白也不受影響）
            st, vlan, duplex, speed, ptype = rest[0], rest[1], rest[2], rest[3], " ".join(rest[4:])
            name = line[len(port):col].strip()
        else:
            m = STATUS_LINE_RE.match(line)
            if not m:
                continue
            name, st, vlan, duplex, speed, ptype = (m.group(2).strip(), m.group(3), m.group(4),
                                                    m.group(5), m.group(6), m.group(7).strip())
        out[key] = {"port": port, "name": name, "status": _status_norm(st), "vlan": vlan,
                    "duplex": duplex, "speed": speed, "type": ptype}
    return out


def parse_counters_errors(text: str) -> Dict[Tuple[str, str], Dict[str, int]]:
    """有「Port」標題列的計數器表格（可多個）→ {介面鍵: {欄位(小寫): 值}}。
    用於 IOS show interfaces counters errors、C1300 show interfaces counters 的 In / Out 表格。"""
    out: Dict[Tuple[str, str], Dict[str, int]] = {}
    header: List[str] = []
    for line in text.splitlines():
        tokens = line.split()
        if not tokens or set(line.strip()) <= set("- "):
            continue
        if tokens[0].lower() == "port":
            header = [t.lower() for t in tokens]
            continue
        if header and len(tokens) == len(header):
            key = iface_key(tokens[0])
            if key[0] in PHYSICAL_FAMILIES:
                vals = out.setdefault(key, {})
                for h, v in zip(header[1:], tokens[1:]):
                    if v.isdigit():
                        vals[h] = int(v)
    return out


def parse_errdisable_reasons(*texts: str) -> Dict[Tuple[str, str], str]:
    """err-disabled 原因：status err-disabled / errdisable recovery 的表格，以及 Log 的 %PM-4-ERR_DISABLE。"""
    out: Dict[Tuple[str, str], str] = {}
    for text in texts:
        for line in text.splitlines():
            m = ERRDIS_REASON_LOG_RE.search(line)
            if m:
                out[iface_key(m.group(2))] = m.group(1)
                continue
            tokens = line.split()
            if len(tokens) >= 2 and iface_key(tokens[0])[0] in PHYSICAL_FAMILIES:
                if "err-disabled" in tokens and tokens.index("err-disabled") + 1 < len(tokens):
                    out[iface_key(tokens[0])] = tokens[tokens.index("err-disabled") + 1]
                elif len(tokens) in (2, 3) and not tokens[1].isdigit() and (len(tokens) == 2 or tokens[2].isdigit()):
                    out.setdefault(iface_key(tokens[0]), tokens[1])   # errdisable recovery：Interface Reason Time
    return out


def errdisable_history(log_text: str) -> Dict[Tuple[str, str], str]:
    """Log 內 %PM-4-ERR_DISABLE 事件 → {介面鍵: 最後一次原因}（用來找「曾 err-disable、目前已恢復」的 port）。"""
    return {iface_key(m.group(2)): m.group(1) for m in ERRDIS_REASON_LOG_RE.finditer(log_text)}


def count_link_flaps(log_text: str) -> Counter:
    flaps: Counter = Counter()
    for m in FLAP_RE.finditer(log_text):
        flaps[iface_key(m.group(1) or m.group(2))] += 1
    return flaps


def _collect_cisco(parser: "BaseParser", dev_type: str, model: str) -> Tuple[List[IfaceRow], bool]:
    """IOS / IOS-XE / C9800 / NX-OS：合併 show interfaces、status、counters errors、err-disabled 與光模組。"""
    status = parse_interfaces_status(parser.cmd("show interfaces status"))
    rows = parse_show_interfaces(parser.cmd("show interfaces"))
    for key, st in status.items():                     # 只有 status 的介面也列出
        rows.setdefault(key, IfaceRow(st["port"]))
    if not rows:
        return [], False
    errors = parse_counters_errors(parser.cmd("show interfaces counters errors"))
    log_text = parser.cmd("show logging") or parser.content
    reasons = parse_errdisable_reasons(parser.cmd("show interfaces status err-disabled"),
                                       parser.cmd("show errdisable recovery"), log_text)
    history = errdisable_history(log_text)
    flaps = count_link_flaps(log_text)
    for key, row in rows.items():
        st = status.get(key)
        if st:
            row.name = st["port"]
            row.desc = row.desc or st["name"]
            if st["status"] == "err-disabled" or not row.counters:
                row.status = st["status"]
            elif st["status"] not in ("connected",) and row.status == "connected":
                row.status = st["status"]
            row.vlan, row.ptype = st["vlan"], st["type"]
            row.duplex, row.speed = st["duplex"], st["speed"]     # status 有 auto 前綴（a-full），較完整
        ce = errors.get(key, {})
        if ce:
            cnt = row.counters
            cnt["crc"] = max(cnt.get("crc", 0), ce.get("fcs-err", 0))
            cnt["align"] = ce.get("align-err", 0)
            cnt["late_col"] = max(cnt.get("late_col", 0), ce.get("late-col", 0))
            cnt["collisions"] = max(cnt.get("collisions", 0),
                                    sum(ce.get(k, 0) for k in ("single-col", "multi-col", "excess-col", "exces-col")))
            cnt["runts"] = max(cnt.get("runts", 0), ce.get("runts", 0))
            cnt["giants"] = max(cnt.get("giants", 0), ce.get("giants", 0))
            cnt["out_drops"] = max(cnt.get("out_drops", 0), ce.get("outdiscards", 0))
        row.errdis_reason = reasons.get(key, "")
        if row.status != "err-disabled":
            row.past_errdis = history.get(key, "")
        row.flaps = flaps.get(key, 0)
    if dev_type == "NX-OS":
        dom = parse_nxos_transceiver(parser.cmd("show interface transceiver details"))
    else:
        dom = parse_ios_transceiver(parser.cmd("show interfaces transceiver detail"))
    attach_dom(rows, dom, iface_key, iface_short)
    attach_neighbors(rows, parse_cdp_detail(parser.cmd("show cdp neighbors detail")), iface_key)
    attach_neighbors(rows, parse_lldp_detail(parser.cmd("show lldp neighbors detail")), iface_key)
    in_bytes = dev_type == "Switch" and model.upper().startswith("C9")   # C9000 output drops 以 bytes 計
    return list(rows.values()), in_bytes


# ── Aruba AOS-CX ───────────────────────────────────────────────────────────
# show interface（AOS-CX 10.14 官方範例）：
#   Interface 1/1/1 is up / Admin state is up / State information: Disabled by VSX / Link transitions: 1
#   Full-duplex / Speed 1000 Mb/s，以及「Statistics RX TX Total」表格（Packets、Dropped、Errors、CRC/FCS、
#   Collision、Runts、Giants；不適用的欄位為 n/a）。舊版（10.0x）為「Rx / N input packets …」兩段格式。
CX_IFACE_RE = re.compile(r"^(?:Interface|Aggregate) (\S+) is (up|down)\b", re.M)   # lag / vlan 也切開，只留 1/1/1
CX_STAT_RE = re.compile(r"^[ \t]*(Packets|Bytes|Dropped|Errors|CRC/FCS|Collision|Runts|Giants)"
                        r"[ \t]+(\S+)[ \t]+(\S+)[ \t]+(\S+)[ \t]*$", re.M)
CX_STAT_MAP = {("Packets", 0): "in_pkts", ("Packets", 1): "out_pkts", ("Bytes", 1): "out_bytes",
               ("Dropped", 1): "out_drops", ("Errors", 0): "in_errors", ("Errors", 1): "out_errors",
               ("CRC/FCS", 0): "crc", ("Collision", 1): "collisions", ("Runts", 0): "runts", ("Giants", 0): "giants"}
CX_OLD_RX = [("in_pkts", rf"({CNT}) input packets"), ("in_errors", rf"({CNT}) input errors?\b"),
             ("crc", rf"({CNT}) CRC/FCS")]
CX_OLD_TX = [("out_pkts", rf"({CNT}) output packets"), ("out_bytes", rf"output packets\s+({CNT}) bytes"),
             ("out_errors", rf"({CNT}) (?:input|output) errors?\b"), ("out_drops", rf"({CNT}) dropped"),
             ("collisions", rf"({CNT}) collisions?\b")]


def _cx_status(admin_up: bool, oper_up: bool, info: str, row: IfaceRow):
    if not admin_up:
        row.status = "disabled"
    elif oper_up:
        row.status = "connected"
    elif info.lower().startswith("disabled by"):          # 系統關閉（BPDU guard、VSX split…），等同 err-disabled
        row.status, row.errdis_reason = "err-disabled", info
    else:
        row.status = "notconnect"


def parse_aoscx_interfaces(text: str) -> Dict[str, IfaceRow]:
    """AOS-CX show interface（現行的統計表格，或舊版 10.0x 的 Rx / Tx 兩段格式）→ {介面: IfaceRow}。"""
    rows: Dict[str, IfaceRow] = {}
    heads = list(CX_IFACE_RE.finditer(text))
    for i, m in enumerate(heads):
        name = m.group(1)
        if name in rows or not re.fullmatch(r"\d+/\d+/\d+", name):
            continue
        block = text[m.end():heads[i + 1].start() if i + 1 < len(heads) else len(text)]
        row = rows[name] = IfaceRow(name)
        admin = rsearch(r"^[ \t]*Admin state is (\w+)", block, default="up")
        info = rsearch(r"^[ \t]*State information:[ \t]*(\S.*?)[ \t]*$", block, default="")
        _cx_status(admin.lower() != "down", m.group(2) == "up", info, row)
        if row.status == "connected":                        # 未連線時的雙工 / 速度（Speed 0 Mb/s）無意義
            row.duplex = (rsearch(r"^[ \t]*(Full|Half)-duplex\b", block, default="") or "").lower()
            speed = rsearch(r"^[ \t]*Speed (\d+) Mb/s", block, default="")
            row.speed = speed if speed not in ("", "0") else ""
        row.desc = rsearch(r"^[ \t]*Description:[ \t]*(.*?)[ \t]*$", block, default="")
        row.vlan = rsearch(r"^[ \t]*(?:Access|Native) VLAN:[ \t]*(\S+)", block, default="")
        row.flaps = int(rsearch(r"^[ \t]*Link transitions:[ \t]*(\d+)", block, default="0"))
        cnt: Dict[str, int] = {}
        for hit in CX_STAT_RE.finditer(block):
            for col in (0, 1):
                key = CX_STAT_MAP.get((hit.group(1), col))
                val = hit.group(2 + col).replace(",", "")
                if key and key not in cnt and val.isdigit():
                    cnt[key] = int(val)
        rx_m = re.search(r"^[ \t]*Rx[ \t]*$", block, re.M)
        tx_m = re.search(r"^[ \t]*Tx[ \t]*$", block, re.M)
        if not cnt and rx_m and tx_m:                        # 舊版 Rx / Tx 兩段格式
            for part, specs in ((block[rx_m.end():tx_m.start()], CX_OLD_RX), (block[tx_m.end():], CX_OLD_TX)):
                for k, p in specs:
                    v = rsearch(p, part, default="")
                    if v:
                        cnt[k] = int(v)
        row.counters = cnt
    return rows


def parse_aoscx_brief(text: str) -> Dict[str, Dict[str, str]]:
    """show interface brief（Port / Native VLAN / Mode / Type / Enabled / Status / Reason / Speed / Description）。"""
    out: Dict[str, Dict[str, str]] = {}
    cols: List[Tuple[str, int]] = []
    for line in text.splitlines():
        if line.startswith("Port") and "Status" in line and "Reason" in line:
            cols = sorted(((h, line.index(h)) for h in ("Native", "Mode", "Type", "Enabled", "Status", "Reason",
                                                        "Speed", "Description") if h in line), key=lambda x: x[1])
            continue
        m = re.match(r"(\d+/\d+/\d+)\s", line)
        if not cols or not m:
            continue
        bounds = [(h, a, cols[i + 1][1] if i + 1 < len(cols) else None) for i, (h, a) in enumerate(cols)]
        out[m.group(1)] = {h: (line[a:b] if b else line[a:]).strip() for h, a, b in bounds}
    return out


def _collect_aoscx(parser: "BaseParser", dev_type: str, model: str) -> Tuple[List[IfaceRow], bool]:
    """AOS-CX：show interface 為主，show interface brief 補類型、VLAN、說明與速度。"""
    rows = parse_aoscx_interfaces(health_cmd(parser, "show interface"))
    for name, b in parse_aoscx_brief(health_cmd(parser, "show interface brief")).items():
        row = rows.get(name)
        if row is None:
            row = rows[name] = IfaceRow(name)
            _cx_status(b.get("Enabled", "yes").lower() != "no", b.get("Status", "").lower() == "up",
                       b.get("Reason", ""), row)
        row.ptype = row.ptype or b.get("Type", "")
        row.vlan = row.vlan or b.get("Native", "")
        row.desc = row.desc or ("" if b.get("Description") == "--" else b.get("Description", ""))
        if not row.speed and b.get("Speed", "--").isdigit():
            row.speed = b["Speed"]
    dom = parse_aoscx_transceiver(health_cmd(parser, "show interface transceiver detail"))
    for name, readings in parse_aoscx_transceiver(health_cmd(parser, "show interface transceiver threshold-violations")).items():
        for param, reading in readings.items():
            _dom_merge(dom.setdefault(name, {}), param, reading)
    attach_dom(rows, dom, lambda n: n)
    attach_neighbors(rows, parse_aoscx_lldp(health_cmd(parser, "show lldp neighbor-info detail")
                                            or health_cmd(parser, "show lldp neighbor-info")), lambda n: n)
    return list(rows.values()), False


# ── Cisco C1300 ────────────────────────────────────────────────────────────
# show interfaces status：Port Type Duplex Speed Neg Flow-ctrl Link-State …（State 為 Up / Down）
# show interfaces counters <port>：In / Out 封包表格 + 「FCS Errors: 0」等 Etherlike 計數（C1300 CLI Guide）
# show errdisable interfaces：Interface Reason Time-to-recovery
C1300_KV = {"fcs errors": "crc", "single collision frames": "col_single", "multiple collision frames": "col_multi",
            "late collisions": "late_col", "excessive collisions": "col_excess", "oversize packets": "giants",
            "internal mac rx errors": "in_errors", "symbol errors": "symbol"}
C1300_KV_RE = re.compile(r"^[ \t]*([A-Za-z](?:[A-Za-z/]| {1,3}(?=[A-Za-z/]))*)[ \t]*:[ \t]*(\d+)[ \t]*$")


def parse_c1300_status(text: str) -> Dict[Tuple[str, str], Dict[str, str]]:
    out: Dict[Tuple[str, str], Dict[str, str]] = {}
    for line in text.splitlines():
        t = line.split()
        if len(t) < 4 or not is_physical(t[0]):
            continue
        state = next((x for x in t[6:7] + t[2:] if x.lower() in ("up", "down")), "")
        out[iface_key(t[0])] = {"port": t[0], "type": t[1], "duplex": "" if t[2] == "--" else t[2].lower(),
                                "speed": "" if t[3] == "--" else t[3],
                                "status": {"up": "connected", "down": "notconnect"}.get(state.lower(), "")}
    return out


def parse_c1300_counters(text: str) -> Dict[Tuple[str, str], Dict[str, int]]:
    """In / Out 表格 + 每個 port 後面的「欄位: 值」；「欄位: 值」歸屬最近一次出現的介面。"""
    out: Dict[Tuple[str, str], Dict[str, int]] = {}
    for key, vals in parse_counters_errors(text).items():
        out[key] = {"in_pkts": sum(vals.get(k, 0) for k in ("inucastpkts", "inmcastpkts", "inbcastpkts")),
                    "out_pkts": sum(vals.get(k, 0) for k in ("outucastpkts", "outmcastpkts", "outbcastpkts")),
                    "out_bytes": vals.get("outoctets", 0)}
    current = None
    for line in text.splitlines():
        t = line.split()
        if t and is_physical(t[0]):
            current = iface_key(t[0])
            continue
        m = C1300_KV_RE.match(line)
        if current and m and m.group(1).lower() in C1300_KV:
            out.setdefault(current, {})[C1300_KV[m.group(1).lower()]] = int(m.group(2))
    for vals in out.values():
        cols = [vals.pop(k, 0) for k in ("col_single", "col_multi", "col_excess")]
        if any(cols):
            vals["collisions"] = sum(cols)
    return out


def _collect_c1300(parser: "BaseParser", dev_type: str, model: str) -> Tuple[List[IfaceRow], bool]:
    """C1300：合併 status、counters（彙整或逐 port 執行都可）、err-disable 與光模組。"""
    status = parse_c1300_status(health_cmd(parser, "show interfaces status"))
    texts = [health_cmd(parser, "show interfaces counters")] + \
        [out for _, out in health_cmd_all(parser, "show interfaces counters")]
    counters: Dict[Tuple[str, str], Dict[str, int]] = {}
    for text in texts:
        for key, vals in parse_c1300_counters(text).items():
            merged = counters.setdefault(key, {})
            for k, v in vals.items():
                merged[k] = max(merged.get(k, 0), v)
    errdis = {iface_key(t[0]): t[1] for t in (line.split() for line in
                                               health_cmd(parser, "show errdisable interfaces").splitlines())
              if len(t) >= 2 and is_physical(t[0])}
    rows: Dict[Tuple[str, str], IfaceRow] = {}
    for key in set(status) | set(counters) | set(errdis):
        st = status.get(key, {})
        row = rows[key] = IfaceRow(iface_short(st.get("port", f"{key[0]}{key[1]}")))
        row.ptype, row.duplex, row.speed = st.get("type", ""), st.get("duplex", ""), st.get("speed", "")
        row.status = st.get("status", "")
        if key in errdis:
            row.status, row.errdis_reason = "err-disabled", errdis[key]
        row.counters = counters.get(key, {})
    attach_dom(rows, parse_c1300_transceiver(health_cmd(parser, "show fiber-ports optical-transceiver")),
               iface_key, iface_short)
    return list(rows.values()), False


# ── FortiGate ──────────────────────────────────────────────────────────────
# get system interface physical：「==[port1]」區塊內 status: up、speed: 1000Mbps (Duplex: full)
# diagnose hardware deviceinfo nic <port>：欄位名稱依網卡驅動不同（Fortinet 306050：「The output may vary
#   depending on the interface driver」），格式有「Rx_CRC_Errors   :0」與「Rx_Packets=5685708」兩種；
#   欄位名稱轉小寫、非英數轉底線後比對，依序取第一個出現的別名。
FGT_PHYS_RE = re.compile(r"^[ \t]*==\[([^\]\n]+)\][ \t]*$", re.M)
FGT_KV_RE = re.compile(r"^[ \t]*([A-Za-z](?:[\w.\-/]| {1,3}(?=[\w.\-/]))*)[ \t]*[:=][ \t]*(\S[^\n]*)$", re.M)
FGT_WORD_RE = re.compile(r"^[ \t]*(Speed|Duplex|Link|State)[ \t]+(\w+)[ \t]*$", re.M | re.I)
# igb 等驅動（get hardware nic mgmt / ha）沒有冒號：「Rx_CRC_Errors       0」「Link                down」
FGT_WS_RE = re.compile(r"^[ \t]*([A-Za-z][\w/\-]*)[ \t]+([^\s:=]\S*)[ \t]*$", re.M)
FGT_COUNTER_KEYS = {
    "in_pkts": ("rx_packets", "rx_pkts", "sw_rx_pkts"),
    "out_pkts": ("tx_packets", "tx_pkts", "sw_tx_pkts"),
    "out_bytes": ("tx_bytes", "sw_tx_bytes"),
    "in_errors": ("rx_errors", "rx_err"),
    "crc": ("rx_crc_errors", "rx_crc_err"),
    "align": ("rx_frame_errors",),                      # Fortinet：same as Rx_Align_Errors（10/100M）
    "runts": ("rx_undersize",),
    "giants": ("rx_frame_too_longs",),
    "late_col": ("tx_window_errors",),                   # Fortinet：LATECOL
    "overrun": ("rx_over_errors", "rx_over_err"),        # Fortinet：Receive FIFO overflow
    "no_buffer": ("rx_dropped", "rx_no_buffer_count", "rx_drop_pkts"),   # Fortinet：Running out of buffer space
}
FGT_COLLISION_KEYS = ("collisions", "tx_collision_err", "tx_aborted_errors")   # Tx_Aborted_Errors = ECOL


def _fgt_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def parse_fgt_physical(text: str) -> Dict[str, Dict[str, str]]:
    out: Dict[str, Dict[str, str]] = {}
    heads = list(FGT_PHYS_RE.finditer(text))
    for i, m in enumerate(heads):
        block = text[m.end():heads[i + 1].start() if i + 1 < len(heads) else len(text)]
        sp = re.search(r"^\s*speed:\s*(\d+)\s*Mbps\s*\(Duplex:\s*(\w+)\)", block, re.M | re.I)
        out[m.group(1).strip().lower()] = {"name": m.group(1).strip(),
                                           "status": rsearch(r"^[ \t]*status:[ \t]*(\w+)", block, default=""),
                                           "speed": sp.group(1) if sp else "",
                                           "duplex": sp.group(2).lower() if sp else ""}
    return out


def parse_fgt_nic(text: str) -> Dict[str, object]:
    """FortiGate 單一介面的 get hardware nic 輸出 → 計數器、連線狀態、速度與雙工（各驅動的欄位名稱不同，用別名對應）。"""
    fields: Dict[str, str] = {}
    for m in FGT_KV_RE.finditer(text):
        fields.setdefault(_fgt_key(m.group(1)), m.group(2).strip())
    for m in FGT_WORD_RE.finditer(text):
        fields.setdefault(_fgt_key(m.group(1)), m.group(2).strip())
    for m in FGT_WS_RE.finditer(text):
        fields.setdefault(_fgt_key(m.group(1)), m.group(2).strip())
    num = lambda k: int(fields[k]) if fields.get(k, "").isdigit() else None
    cnt: Dict[str, int] = {}
    for key, aliases in FGT_COUNTER_KEYS.items():
        val = next((num(a) for a in aliases if num(a) is not None), None)
        if val is not None:
            cnt[key] = val
    cols = [num(k) for k in FGT_COLLISION_KEYS if num(k) is not None]
    if cols:
        cnt["collisions"] = max(cols)
    link = (fields.get("link_status") or fields.get("link") or fields.get("state") or "").lower()
    return {"counters": cnt, "link": link, "admin": fields.get("admin", "").lower(),
            "speed": fields.get("speed", "") if fields.get("speed", "").isdigit() else "",
            "duplex": fields.get("duplex", "").lower()}


def _collect_fortigate(parser: "BaseParser", dev_type: str, model: str) -> Tuple[List[IfaceRow], bool]:
    """FortiGate：實體介面清單 + 每個介面的 nic 計數器 + 光模組。"""
    phys = parse_fgt_physical(parser.cmd("get system interface physical"))
    nics: Dict[str, Dict] = {}
    for prefix in ("diagnose hardware deviceinfo nic", "get hardware nic"):
        for args, out in health_cmd_all(parser, prefix):
            if len(args) == 1:
                nics.setdefault(args[0].lower(), parse_fgt_nic(out))
    rows: Dict[str, IfaceRow] = {}
    # 實體介面以 get system interface physical 為準；execute tac report 也會列出 lan（硬體交換器）、
    # npu0_vlink0（NP 內部連結）等非實體介面的 get hardware nic，沒有實體清單時才全部列出
    for key in set(phys) or set(nics):
        p, n = phys.get(key, {}), nics.get(key, {})
        row = rows[key] = IfaceRow(p.get("name", key))
        link = n.get("link") or p.get("status", "").lower()
        row.status = ("disabled" if n.get("admin") == "down"
                      else "connected" if link == "up" else "notconnect" if link else "")
        row.speed = n.get("speed") or p.get("speed", "")
        row.duplex = n.get("duplex") or p.get("duplex", "")
        if link == "down":                                   # 斷線時網卡回報的速度 / 雙工無意義（例：Speed 0、Half）
            row.speed, row.duplex = "", ""
        row.counters = dict(n.get("counters", {}))
    dom: Dict[str, Dict[str, DomReading]] = {}
    texts = [parser.cmd("get system interface transceiver")] + \
        [out for _, out in health_cmd_all(parser, "get system interface transceiver")]   # 也接受單 port 指令
    for text in texts:
        for name, readings in parse_fgt_transceiver(text).items():
            for param, reading in readings.items():
                _dom_merge(dom.setdefault(name, {}), param, reading)
    attach_dom(rows, dom, str.lower)
    return list(rows.values()), False


# ── AireOS WLC ─────────────────────────────────────────────────────────────
# show port summary：Pr / Type / STP Stat / Admin Mode / Physical Mode / Physical Status（1000 Full）/ Link Status
# show stats port summary <port>：「Packets Received With Error....... N」等（WLC Command Reference）
# show stats port detailed <port>：「FCS Errors:0」「Alignment :0」「Single Coll Frames :0」等
AIREOS_STAT_RES = [
    ("in_ok", r"Packets Received Without Errors?[.: \t]*(\d+)"),
    ("in_errors", r"Packets Received With Errors?[.: \t]*(\d+)"),
    ("out_ok", r"Packets Transmitted Without Errors?[.: \t]*(\d+)"),
    ("out_errors", r"Transmit\w* Packets? Errors?[.: \t]*(\d+)|Packets Transmitted With Errors?[.: \t]*(\d+)"),
    ("collisions", r"Collisions? Frames?[.: \t]*(\d+)"),
    ("crc", r"FCS Errors\s*:\s*(\d+)"), ("align", r"Alignment\s*:\s*(\d+)"),
    ("runts", r"Undersize\s*:\s*(\d+)"), ("overrun", r"Overruns\s*:\s*(\d+)"),
    ("col_single", r"Single Coll\w* Frames?\s*:\s*(\d+)"), ("col_multi", r"Multiple Coll\w* Frames?\s*:\s*(\d+)"),
    ("col_excess", r"Excessive Coll\w* Frames?\s*:\s*(\d+)"), ("late_col", r"Late Coll\w*\s*:\s*(\d+)"),
]


def parse_aireos_stats(text: str) -> Tuple[Dict[str, int], str]:
    """AireOS show stats port detailed 的一個 port → （計數器, 計數器清除時間）。"""
    cnt: Dict[str, int] = {}
    for key, pat in AIREOS_STAT_RES:
        m = re.search(pat, text, re.I)
        if m:
            cnt[key] = int(next(g for g in m.groups() if g is not None))
    cols = [cnt.pop(k) for k in ("col_single", "col_multi", "col_excess") if k in cnt]
    if cols:
        cnt["collisions"] = max(cnt.get("collisions", 0), sum(cols))
    for ok, total in (("in_ok", "in_pkts"), ("out_ok", "out_pkts")):     # 總封包 = 無錯誤 + 有錯誤
        if ok in cnt:
            cnt[total] = cnt.pop(ok) + cnt.get("in_errors" if ok == "in_ok" else "out_errors", 0)
    last = rsearch(r"Time Since Counters Last Cleared[.: \t]*(\S.*?)[ \t]*$", text, default="")
    return cnt, last


def _collect_aireos(parser: "BaseParser", dev_type: str, model: str) -> Tuple[List[IfaceRow], bool]:
    """AireOS：show port summary 的狀態 + show stats port detailed 的計數器。"""
    rows: Dict[str, IfaceRow] = {}
    # 欄位順序（各版本相同）：Pr / Type / STP Stat / Admin Mode / Physical Mode / Physical Status / Link Status …
    for v in fixed_columns(health_cmd(parser, "show port summary")):
        if len(v) < 7 or not v[0].isdigit():
            continue
        row = rows[v[0]] = IfaceRow(f"Port {v[0]}")
        row.ptype = v[1]
        row.status = ("disabled" if v[3].lower().startswith("disa")
                      else "connected" if v[6].lower() == "up" else "notconnect")
        sp = re.match(r"(\d+)\s+(Full|Half)", v[5], re.I)
        if sp and row.status == "connected":
            row.speed, row.duplex = sp.group(1), sp.group(2).lower()
    for prefix in ("show stats port detailed", "show stats port summary"):
        for args, out in health_cmd_all(parser, prefix):
            if len(args) != 1 or not args[0].isdigit():
                continue
            row = rows.setdefault(args[0], IfaceRow(f"Port {args[0]}"))
            cnt, last = parse_aireos_stats(out)
            for k, v in cnt.items():
                row.counters[k] = max(row.counters.get(k, 0), v)
            row.last_clear = row.last_clear or last
    return list(rows.values()), False


# ── 平台分派 ────────────────────────────────────────────────────────────────

HEALTH_COLLECTORS: Dict[str, Callable] = {
    "Switch": _collect_cisco, "WLC": _collect_cisco, "NX-OS": _collect_cisco,
    "Aruba": _collect_aoscx, "C1300": _collect_c1300, "FortiGate": _collect_fortigate, "AireOS": _collect_aireos,
}
HEALTH_TYPES = set(HEALTH_COLLECTORS)
# 無資料 / 只有狀態時提示要收的指令
HEALTH_NEED_CMDS = {
    "Switch": "show interfaces / show interfaces status", "WLC": "show interfaces / show interfaces status",
    "NX-OS": "show interface / show interface status", "Aruba": "show interface",
    "C1300": "show interfaces status / show interfaces counters detailed",
    "FortiGate": "get system interface physical / diagnose hardware deviceinfo nic <port>",
    "AireOS": "show port summary / show stats port detailed <port>",
}
HEALTH_COUNTER_CMDS = {                                  # 只有狀態、沒有計數器時提示要補收的指令
    "Switch": "show interfaces", "WLC": "show interfaces", "NX-OS": "show interface", "Aruba": "show interface",
    "C1300": "show interfaces counters detailed", "FortiGate": "diagnose hardware deviceinfo nic <port>",
    "AireOS": "show stats port summary <port> 與 show stats port detailed <port>",
}


# AireOS show tech-support 區段：「---------------Show port summary---------------」
AIREOS_TECH_RE = re.compile(r"^-{10,}[ \t]*(?P<cmd>[A-Za-z][^\n]*?)[ \t]*-{10,}[ \t]*$", re.M)


def _extra_index(parser: "BaseParser") -> Optional[CommandIndex]:
    """
    介面指令的第二個來源（主索引找不到時才用）：
      AOS-CX / C1300（show tech 格式）→ 使用者另外在提示符下執行的指令（例：「SW# show interface」）
      AireOS（提示符格式）→ show tech-support 內的區段（例：Show port summary）
    """
    if not hasattr(parser, "_health_extra_idx"):
        if parser.DEVICE_TYPE in ("Aruba", "C1300"):
            parser._health_extra_idx = build_prompt_index(parser.content)
        elif parser.DEVICE_TYPE == "AireOS-WLC":
            parser._health_extra_idx = CommandIndex(parser.content, AIREOS_TECH_RE)
        else:
            parser._health_extra_idx = None
    return parser._health_extra_idx


def health_cmd(parser: "BaseParser", *commands: str) -> str:
    out = parser.cmd(*commands)
    extra = None if out else _extra_index(parser)
    return extra.get(*commands) if extra else out


def health_cmd_all(parser: "BaseParser", prefix: str) -> List[Tuple[Tuple[str, ...], str]]:
    """帶參數的指令（diagnose hardware deviceinfo nic port1、show stats port detailed 1…）全部輸出。"""
    extra = _extra_index(parser)
    return parser.idx.find_all(prefix) + (extra.find_all(prefix) if extra else [])


def device_health(parser: "BaseParser", dev_type: str) -> HealthDevice:
    """analyze_file 呼叫：支援的平台解析介面，其他平台標示未支援；介面解析失敗不影響維護報表。"""
    model = next((u.model for u in parser.units if u.model not in ("", "Unknown")), "Unknown")
    if dev_type not in HEALTH_TYPES:
        return HealthDevice(parser.info.hostname, parser.info.oob_ip, model, dev_type, parser.source, False,
                            note="此平台的介面格式尚未支援")
    try:
        return collect_interfaces(parser, dev_type, model)
    except Exception as e:                                   # pragma: no cover
        return HealthDevice(parser.info.hostname, parser.info.oob_ip, model, dev_type, parser.source,
                            True, note=f"介面解析失敗：{type(e).__name__}: {e}")


def collect_interfaces(parser: "BaseParser", dev_type: str, model: str = "Unknown") -> HealthDevice:
    """由已完成 run_all() 的解析器取出介面資料（各平台 collector）並判斷。"""
    dev = HealthDevice(parser.info.hostname, parser.info.oob_ip, model, dev_type, parser.source, True,
                       serials=[u.serial for u in parser.units if _norm_serial(u.serial)])
    rows, in_bytes = HEALTH_COLLECTORS[dev_type](parser, dev_type, model)
    if not rows:
        dev.note = f"Log 未收介面指令（{HEALTH_NEED_CMDS[dev_type]}）"
        return dev
    for row in rows:
        evaluate_interface(row, drops_in_bytes=in_bytes)
    if not any(r.counters for r in rows):
        dev.note = f"只有介面狀態、沒有計數器，CRC / collisions 未判斷（需補收 {HEALTH_COUNTER_CMDS[dev_type]}）"
    dev.rows = sorted(rows, key=lambda r: natural_key(r.name))
    return dev


@dataclass
class FiberLink:
    """光纖鏈路一端（a）對另一端（b）；b_row 為 None = 對端 Log 未放入或對不到 port。"""
    a_dev: HealthDevice
    a_row: IfaceRow
    b_dev: Optional[HealthDevice] = None
    b_row: Optional[IfaceRow] = None

    @property
    def level(self) -> int:
        dom = [f.level for r in (self.a_row, self.b_row) if r for f in r.findings if f.key.startswith("dom:")]
        return max(dom, default=LV_OK)


@dataclass
class HealthResult:
    """整批 Log 的介面健康檢查結果：設備、光纖鏈路、Log 事件。"""
    devices: List[HealthDevice]
    links: List[FiberLink] = field(default_factory=list)
    log: Optional["LogEventResult"] = None        # Log 事件

    def stats(self) -> Dict[str, int]:
        out = {"嚴重": 0, "警告": 0, "注意": 0, "正常": 0, "無介面資料": 0, "此平台未支援": 0}
        for d in self.devices:
            out[d.result] += 1
        return out

    def problem_rows(self) -> List[Tuple[HealthDevice, IfaceRow]]:
        rows = [(d, r) for d in self.devices for r in d.rows if r.level > LV_OK]
        return sorted(rows, key=lambda x: (-x[1].level, x[0].host, x[1].name))


def build_health(results: List["FileResult"]) -> HealthResult:
    """
    各檔結果 → 介面健康檢查結果；設備依嚴重度排序。
    同 Hostname 只留一份（例：HA 兩份 Log）：先出現的優先，但先出現的沒有介面資料、後面的有時改用後面的
    （例：同資料夾的 .conf 備份檔排序在 CLI Log 前面）。
    """
    devices: List[HealthDevice] = []
    pos: Dict[str, int] = {}
    for r in results:
        dev = r.health
        if dev is None:
            continue
        if dev.host in pos and dev.host != "Unknown":
            i = pos[dev.host]
            if dev.has_data and not devices[i].has_data:
                devices[i] = dev
            continue
        pos[dev.host] = len(devices)
        devices.append(dev)
    links = link_fibers(devices)
    order = {"此平台未支援": -2, "無介面資料": -1}
    devices.sort(key=lambda d: (-(d.level if d.has_data else order.get(d.result, -1)) if d.supported else 2,
                                ip_sort_key(d.ip), d.host))
    return HealthResult(devices, links, build_log_events(results, devices))


def _host_keys(name: str) -> List[str]:
    """設備名稱比對鍵：完整名稱與第一段（CDP 常帶網域：SW2.example.com ⇔ SW2）。"""
    full = neighbor_name(name).lower()
    return [full, full.split(".")[0]] if full else []


class HostIndex:
    """
    設備名稱 → 物件。比對順序：
      1. 完整名稱相同
      2. 一邊帶網域、一邊沒有：SW2.example.com ⇔ SW2（CDP Device ID 常帶網域）
    兩邊都帶「.」時只比完整名稱：TPE.F3.SW01 與 TPE.F3.SW02 第一段都是 TPE，不可當成同一台；
    沒帶網域的名稱對到多台帶網域的設備（撞名）時不配對。
    """

    def __init__(self):
        self.full: Dict[str, object] = {}
        self.short: Dict[str, List[object]] = {}

    def add(self, name: str, obj):
        keys = _host_keys(name)
        if not keys:
            return
        self.full.setdefault(keys[0], obj)
        if keys[1] != keys[0]:
            owners = self.short.setdefault(keys[1], [])
            if not any(o is obj for o in owners):
                owners.append(obj)

    def get(self, name: str):
        keys = _host_keys(name)
        if not keys:
            return None
        full, short = keys
        if full in self.full:
            return self.full[full]
        if short != full:                                 # 查詢帶網域：對到沒帶網域的設備
            return self.full.get(short)
        owners = self.short.get(full, [])                 # 查詢沒帶網域：對到帶網域的設備（不能撞名）
        return owners[0] if len(owners) == 1 else None


def _same_host(a: str, b: str) -> bool:
    """兩個名稱是否指同一台（規則同 HostIndex）。"""
    idx = HostIndex()
    idx.add(a, True)
    return bool(idx.get(b))


def _pair(a: IfaceRow, b: IfaceRow, b_host: str):
    """a 收到的光來自 b：記錄對端、對端 Tx 與 a 方向的鏈路損耗（兩端都已連線、都有讀值時）。"""
    a.peer = f"{b_host} {b.name}"
    tx = b.dom.get("tx")
    if tx is not None and tx.value is not None:
        a.peer_tx, a.peer_tx_rank = tx.value, _dom_rank(tx.state)
        rx = a.dom_value("rx")
        if rx is not None and a.status == "connected" and b.status == "connected":
            a.loss = round(tx.value - rx, 2)


def _explain_rx(row: IfaceRow):
    """Rx 異常 / 餘裕不足時，依對端 Tx 判斷問題在光纖路徑還是對端發射（Cisco 226619：檢查鄰居設備資料）。"""
    for f in row.findings:
        if f.key != "dom:rx":
            continue
        f.base_advice = f.base_advice or f.advice
        f.advice = f.base_advice
        if row.peer_tx is not None and row.peer_tx_rank == 0:
            loss = f"、鏈路損耗 {row.loss:.1f} dB" if row.loss is not None else ""
            f.advice = (f"對端 {row.peer} Tx {row.peer_tx:.2f} dBm 正常{loss}：問題在光纖路徑，"
                        "清潔兩端接頭、檢查跳線 / 配線架 / 彎折（Cisco 226619）")
        elif row.peer_tx is not None:
            f.advice = (f"對端 {row.peer} Tx {row.peer_tx:.2f} dBm 也異常：先處理對端光模組"
                        "（換已知正常的光模組測試，Cisco 226619）")
        elif row.nbr_host:
            f.advice += (f"；放入對端 {row.peer or row.nbr_host} 的 Log（含光模組指令），"
                         "可判斷是光纖路徑還是對端發射")


def link_fibers(devices: List[HealthDevice]) -> List[FiberLink]:
    """
    以 CDP / LLDP 鄰居把兩端介面配對：任一端有鄰居資料即可（另一端反向補上）。
    回傳有光模組讀值的鏈路（每條一次），對端 Log 沒放入的也列出（b_row 為 None）。
    """
    by_host = HostIndex()
    for d in devices:
        by_host.add(d.host, d)
    by_port = {id(d): {iface_key(r.name): r for r in d.rows} for d in devices}
    partner: Dict[int, Tuple[HealthDevice, IfaceRow]] = {}
    for d in devices:
        for r in d.rows:
            if not r.nbr_host or id(r) in partner:
                continue
            peer_dev = by_host.get(r.nbr_host)
            peer_row = by_port[id(peer_dev)].get(iface_key(r.nbr_port)) if peer_dev and peer_dev is not d else None
            if peer_row is None or id(peer_row) in partner:
                r.peer = f"{r.nbr_host} {iface_short(r.nbr_port)}"
                continue
            partner[id(r)], partner[id(peer_row)] = (peer_dev, peer_row), (d, r)
            _pair(r, peer_row, peer_dev.host)
            _pair(peer_row, r, d.host)
    links: List[FiberLink] = []
    seen = set()
    for d in devices:
        for r in d.rows:
            _explain_rx(r)
            if not (r.dom.get("rx") or r.dom.get("tx")) or id(r) in seen:
                continue
            b_dev, b_row = partner.get(id(r), (None, None))
            if b_row is None and not r.nbr_host:
                continue                                   # 不知道對端是誰的光模組 port 不列
            seen.update({id(r), id(b_row)} if b_row else {id(r)})
            links.append(FiberLink(d, r, b_dev, b_row))
    return sorted(links, key=lambda x: (-x.level, x.a_dev.host, natural_key(x.a_row.name)))


def analyze_health(folder: str, log: Callable[[str], None] = print,
                   progress: Optional[Callable[[int, int], None]] = None) -> HealthResult:
    """分析資料夾並回傳介面健康檢查結果（GUI / CLI / 網頁版共用）。"""
    _, _, results = analyze_folder(folder, log=log, progress=progress)
    hr = build_health(results)
    for line in health_log_lines(hr):
        log(line)
    return hr


def health_log_lines(hr: HealthResult) -> List[str]:
    """介面健康檢查的執行 Log：每台一行結果，最後是各等級台數。"""
    lines = []
    for d in hr.devices:
        if not d.supported or not d.has_data:
            lines.append(f"[{d.result}] {d.host}（{d.dev_type}）{('：' + d.note) if d.note else ''}")
            continue
        lines.append(f"[{d.result}] {d.host}｜實體介面 {len(d.rows)}｜問題 "
                     f"{sum(1 for r in d.rows if r.level)}" + (f"｜{d.top_issue()}" if d.level else ""))
    s = hr.stats()
    lines.append("｜".join(f"{k} {v} 台" for k, v in s.items() if v or k in ("嚴重", "警告", "注意", "正常")))
    if hr.log is not None:
        lines.append("Log 事件：" + "｜".join(f"{k} {v} 項" for k, v in hr.log.counts().items()))
    return lines


def health_items(hr: HealthResult) -> List[Dict]:
    """網頁版預覽：每台設備的結果與問題介面（給 worker 轉成 JSON）。"""
    items = []
    for d in hr.devices:
        items.append({
            "host": d.host, "ip": d.ip, "model": d.model, "type": d.dev_type, "result": d.result,
            "level": d.level if d.has_data else -1, "total": len(d.rows),
            "problems": sum(1 for r in d.rows if r.level), "top": d.top_issue(), "lastClear": d.last_clear(),
            "rows": [{"name": r.name, "status": r.status, "duplex": r.duplex, "speed": r.speed, "peer": r.peer,
                      "level": r.level, "levelName": LEVEL_NAME[r.level],
                      "issues": [x.title for x in r.findings], "advice": [x.advice for x in r.findings]}
                     for r in d.rows if r.level],
        })
    return items


HEALTH_SHEETS = ("摘要", "問題介面", "光纖鏈路", "介面明細", "Log 事件", "Log 事件統計", "判斷規則", "平台與指令",
                 "Log 事件規則")
HEALTH_SUMMARY_COLS = ["Hostname", "OOB IP", "Model", "Serial Number", "類型", "結果", "嚴重", "警告", "注意",
                       "實體介面", "已連線", "計數器清除", "最主要問題", "Source File"]
HEALTH_PROBLEM_COLS = ["等級", "Hostname", "介面", "Description", "狀態", "雙工", "速度", "問題", "建議",
                       "Source File"]
# 計數器欄位也是「與上季比對」的資料來源（HEALTH_COUNTER_COLS）；欄名改了要一起改
HEALTH_DETAIL_COLS = ["Hostname", "介面", "Description", "狀態", "VLAN", "雙工", "速度", "類型", "Input 封包",
                      "Output 封包", "Output bytes", "CRC/FCS", "Stomped CRC", "Input errors", "Collisions",
                      "Late col", "Output errors", "Output drops", "Drops %", "Rx 光功率 (dBm)", "Tx 光功率 (dBm)",
                      "模組溫度 (°C)", "Rx 餘裕 (dB)", "對端", "對端 Tx (dBm)", "鏈路損耗 (dB)",
                      "Link 變化（參考）", "計數器清除", "判定", "問題 / 建議"]
HEALTH_COUNTER_COLS = {"in_pkts": "Input 封包", "out_pkts": "Output 封包", "out_bytes": "Output bytes",
                       "crc": "CRC/FCS", "stomped": "Stomped CRC", "in_errors": "Input errors",
                       "collisions": "Collisions", "late_col": "Late col", "out_errors": "Output errors",
                       "out_drops": "Output drops"}
HEALTH_DOM_COLS = {"rx": "Rx 光功率 (dBm)", "tx": "Tx 光功率 (dBm)", "temp": "模組溫度 (°C)"}
# 光纖鏈路：A → B 方向的損耗 = A Tx − B Rx；每條鏈路一列
HEALTH_LINK_COLS = ["等級", "A 設備", "A 介面", "B 設備", "B 介面", "A Tx (dBm)", "B Rx (dBm)", "A→B 損耗 (dB)",
                    "B Rx 餘裕 (dB)", "B Tx (dBm)", "A Rx (dBm)", "B→A 損耗 (dB)", "A Rx 餘裕 (dB)", "說明"]
HEALTH_RULE_COLS = ["等級", "規則", "條件", "說明", "官方文件"]
HEALTH_PLATFORM_COLS = ["平台", "收集指令", "欄位對應 / 判斷方式", "官方文件"]


def _health_detail_rows(hr: HealthResult) -> Tuple[List[List], Dict[str, int]]:
    """介面明細：每台設備一列群組標題 + 各介面列；回傳（資料列, {hostname: 標題列號（Excel 列號）}）。"""
    rows, anchor = [], {}
    for d in hr.devices:
        if not d.has_data:
            continue
        anchor[d.host] = len(rows) + 2
        problems = sum(1 for r in d.rows if r.level)
        rows.append([d.host, f"▼ {len(d.rows)} 個實體介面", d.ip, d.result] + [""] * (len(HEALTH_DETAIL_COLS) - 7) +
                    [d.last_clear(), "", f"問題介面 {problems}｜{d.model}｜{d.source}"])
        for r in d.rows:
            counters = [r.c(k) if r.counters else "" for k in HEALTH_COUNTER_COLS]   # 沒有計數器 → 空白（不是 0）
            dom = [round(r.dom_value(p), 2) if r.dom_value(p) is not None else "" for p in HEALTH_DOM_COLS]
            link = [_num_cell(r.rx_margin), r.peer, _num_cell(r.peer_tx), _num_cell(r.loss)]
            rows.append([d.host, r.name, r.desc, r.status, r.vlan, r.duplex, r.speed, r.ptype, *counters,
                         fmt_ratio(r.drop_pct) if r.drop_pct is not None else "", *dom, *link, r.flaps or "",
                         r.last_clear,
                         LEVEL_NAME[r.level] if r.level else "",
                         "\n".join(f"{x.title} → {x.advice}" for x in r.findings)])
    return rows, anchor


def _num_cell(x: Optional[float]):
    return round(x, 2) if x is not None else ""


def _link_rows(hr: HealthResult) -> List[List]:
    """「光纖鏈路」分頁：一對光纖一列，兩端光功率、損耗與說明。"""
    rows = []
    for k in hr.links:
        a, b = k.a_row, k.b_row
        val = lambda r, p: _num_cell(r.dom_value(p)) if r else ""
        if b is None:
            note = f"對端 {a.peer or a.nbr_host} 的 Log 未放入（或對不到 port / 沒有光模組資料），無法算損耗"
        else:
            note = "\n".join(f"{who} 端 {f.title}：{f.advice}" for who, r in (("A", a), ("B", b)) for f in r.findings
                             if f.key.startswith("dom:")) or "正常"
        rows.append([LEVEL_NAME[k.level] if k.level else "正常", k.a_dev.host, a.name,
                     k.b_dev.host if k.b_dev else a.nbr_host, b.name if b else iface_short(a.nbr_port),
                     val(a, "tx"), val(b, "rx"), _num_cell(b.loss) if b else "", _num_cell(b.rx_margin) if b else "",
                     val(b, "tx"), val(a, "rx"), _num_cell(a.loss), _num_cell(a.rx_margin), note])
    return rows


def build_health_sheets(hr: HealthResult) -> Dict[str, Sheet]:
    """介面健康檢查報表的各分頁內容（顏色與欄寬在 _decorate_health）。"""
    summary = [[d.host, d.ip, d.model, ", ".join(d.serials), d.dev_type, d.result,
                *([d.count(LV_CRIT), d.count(LV_WARN), d.count(LV_NOTE), len(d.rows),
                   sum(1 for r in d.rows if r.status == "connected")] if d.has_data else [""] * 5),
                d.last_clear(), d.top_issue(), d.source]
               for d in hr.devices]
    problems = [[LEVEL_NAME[r.level], d.host, r.name, r.desc, r.status, r.duplex, r.speed,
                 "\n".join(x.title for x in r.findings), "\n".join(x.advice for x in r.findings), d.source]
                for d, r in hr.problem_rows()]
    detail, _ = _health_detail_rows(hr)
    none = lambda cols: [["無"] + [""] * (len(cols) - 1)]
    return {
        "摘要": (HEALTH_SUMMARY_COLS, summary or none(HEALTH_SUMMARY_COLS)),
        "問題介面": (HEALTH_PROBLEM_COLS, problems or none(HEALTH_PROBLEM_COLS)),
        "光纖鏈路": (HEALTH_LINK_COLS, _link_rows(hr) or
                    [["無（需光模組指令與 CDP / LLDP 鄰居資料；兩端 Log 都放入才算得出損耗）"]
                     + [""] * (len(HEALTH_LINK_COLS) - 1)]),
        "介面明細": (HEALTH_DETAIL_COLS, detail or none(HEALTH_DETAIL_COLS)),
        **build_log_sheets(hr.log),
        "判斷規則": (HEALTH_RULE_COLS, [list(r) for r in HEALTH_RULES]),
        "平台與指令": (HEALTH_PLATFORM_COLS, [list(r) for r in HEALTH_PLATFORMS]),
        "Log 事件規則": (LOG_RULE_COLS, [list(r) for r in LOG_RULES]),
    }


def _decorate_health(hr: HealthResult):
    """回傳替介面健康檢查報表上色、設欄寬、加超連結的函式（給 write_workbook 逐分頁呼叫）。"""
    from openpyxl.worksheet.hyperlink import Hyperlink
    fill = lambda hex_: PatternFill("solid", fgColor=hex_)
    name_fill = {v: LEVEL_FILL[k] for k, v in LEVEL_NAME.items()}
    name_fill.update({"無介面資料": FILL_NODATA, "此平台未支援": FILL_NODATA})
    wrap = Alignment(wrap_text=True, vertical="top")
    _, anchor = _health_detail_rows(hr)
    dom_state = {(d.host, r.name, p): _dom_rank(rd.state) for d in hr.devices for r in d.rows
                 for p, rd in r.dom.items() if p in HEALTH_DOM_COLS and
                 (p not in DOM_LINK_PARAMS or r.status == "connected")}

    def decorate(name: str, ws):
        header = [c.value for c in ws[1]]
        col = {h: i + 1 for i, h in enumerate(header)}
        if name.startswith("Log 事件"):
            ws.freeze_panes = "A2" if name == "Log 事件規則" else "C2"
            if name != "Log 事件規則" and ws.max_row > 1:
                ws.auto_filter.ref = f"A1:{get_column_letter(len(header))}{ws.max_row}"
            _decorate_log(name, ws, col, name_fill)
            return
        reference = name in ("判斷規則", "平台與指令")
        ws.freeze_panes = "A2" if reference else "B2"
        if not reference and ws.max_row > 1:
            ws.auto_filter.ref = f"A1:{get_column_letter(len(header))}{ws.max_row}"
        if name == "摘要":
            for r in range(2, ws.max_row + 1):
                res = ws.cell(r, col["結果"])
                if res.value in name_fill:
                    res.fill = fill(name_fill[res.value])
                host = ws.cell(r, col["Hostname"])
                if host.value in anchor:
                    host.hyperlink = Hyperlink(ref=host.coordinate, location=f"'介面明細'!A{anchor[host.value]}",
                                               tooltip="跳到這台設備的介面明細")
                    host.font = Font(name="微軟正黑體", size=12, color="0563C1", underline="single")
        elif name == "問題介面":
            for r in range(2, ws.max_row + 1):
                lv = ws.cell(r, col["等級"])
                if lv.value in name_fill:
                    lv.fill = fill(name_fill[lv.value])
                for h in ("問題", "建議"):
                    ws.cell(r, col[h]).alignment = wrap
            ws.column_dimensions[get_column_letter(col["建議"])].width = 60
        elif name == "光纖鏈路":
            for r in range(2, ws.max_row + 1):
                lv = ws.cell(r, col["等級"])
                if lv.value in name_fill:
                    lv.fill = fill(name_fill[lv.value])
                for h in ("A Rx 餘裕 (dB)", "B Rx 餘裕 (dB)"):
                    v = ws.cell(r, col[h]).value
                    if isinstance(v, (int, float)) and v < DOM_RX_MARGIN_DB:
                        ws.cell(r, col[h]).fill = fill(LEVEL_FILL[LV_NOTE if v >= 0 else LV_WARN])
                ws.cell(r, col["說明"]).alignment = wrap
            ws.column_dimensions[get_column_letter(col["說明"])].width = 70
        elif name == "介面明細":
            ws.sheet_properties.outlinePr.summaryBelow = False       # 「+ / −」放在群組標題列
            group_fill, bold = fill("DCE6F1"), Font(name="微軟正黑體", size=12, bold=True)
            heads = set(anchor.values())
            for r in range(2, ws.max_row + 1):
                if r in heads:
                    for c in ws[r]:
                        c.fill, c.font = group_fill, bold
                    res = ws.cell(r, col["狀態"])
                    if res.value in name_fill:
                        res.fill = fill(name_fill[res.value])
                    continue
                ws.row_dimensions[r].outlineLevel = 1
                lv = ws.cell(r, col["判定"]).value
                if lv in name_fill:
                    ws.cell(r, col["判定"]).fill = fill(name_fill[lv])
                    ws.cell(r, col["介面"]).fill = fill(name_fill[lv])
                if ws.cell(r, col["狀態"]).value == "err-disabled":
                    ws.cell(r, col["狀態"]).fill = fill(LEVEL_FILL[LV_CRIT])
                key = (ws.cell(r, col["Hostname"]).value, ws.cell(r, col["介面"]).value)
                for p, h in HEALTH_DOM_COLS.items():                     # 光模組讀值超過門檻的格子上色
                    rank = dom_state.get((*key, p), 0)
                    if rank:
                        ws.cell(r, col[h]).fill = fill(LEVEL_FILL[LV_CRIT if rank == 2 else LV_WARN])
                margin = ws.cell(r, col["Rx 餘裕 (dB)"])
                if isinstance(margin.value, (int, float)) and 0 <= margin.value < DOM_RX_MARGIN_DB \
                        and ws.cell(r, col["狀態"]).value == "connected":
                    margin.fill = fill(LEVEL_FILL[LV_NOTE])
                ws.cell(r, col["問題 / 建議"]).alignment = wrap
            ws.column_dimensions[get_column_letter(col["問題 / 建議"])].width = 80
        elif reference:
            for r in range(2, ws.max_row + 1):
                link = ws.cell(r, col["官方文件"])
                link.hyperlink = link.value
                link.font = Font(name="微軟正黑體", size=12, color="0563C1", underline="single")
                for h in header[1:-1]:
                    ws.cell(r, col[h]).alignment = wrap
            for h in header[1:-1]:
                ws.column_dimensions[get_column_letter(col[h])].width = 48
    return decorate


def write_health_excel(path: str, hr: HealthResult):
    write_workbook(path, build_health_sheets(hr), decorate=_decorate_health(hr))


def default_health_name() -> str:
    return f"介面健康檢查_{datetime.now():%m%d_%H%M}.xlsx"


# ==============================================================================
# 15-2. 介面健康檢查比對：上季 / 本季兩份介面健康檢查報表 → 計數器增量
# ==============================================================================
#
# 計數器是「上次清除以來」的累計值，單看一份報表分不出是舊錯誤還是仍在增加，兩季相減才知道：
#   1. 設備配對：Serial Number（同維護設備比對）→ Hostname → OOB IP
#   2. 介面配對：同一台設備的介面名稱
#   3. 計數器重設（重開機 / clear counters）：Input / Output 封包等計數器變少、「計數器清除」比上季短、
#      或上季有清除時間而本季變回 never（重開機）→ 本期增量改用本季累計值，並標示「計數器已重設」
#   4. 本期增量套用與單次檢查相同的規則（evaluate_interface）：CRC、collisions、Output drops / errors
#   5. 每個介面歸類：持續增加 / 新出現 / 仍存在 / 未再增加 / 已改善
# 「維護設備比對」分頁、GUI 比對模式、CLI --compare 都先用 report_kind() 判斷報表種類，自動走對應的比對。

HC_ORDER = ("持續增加", "新出現", "仍存在", "未再增加", "已改善")
HC_FILL = {"持續增加": FILL_REMOVED, "新出現": FILL_REVIEW, "仍存在": FILL_CHANGED, "未再增加": "F2F2F2",
           "已改善": FILL_ADD, "新增設備": FILL_ADD, "移除設備": FILL_REMOVED, "新增介面": FILL_ADD,
           "移除介面": FILL_REMOVED}
HC_DELTA_KEYS = ("in_pkts", "out_pkts", "out_bytes", "crc", "stomped", "in_errors", "collisions", "late_col",
                 "out_errors", "out_drops")
HC_RESET_KEYS = ("in_pkts", "out_pkts", "out_bytes", "crc", "in_errors", "collisions", "out_errors", "out_drops")
AGE_UNIT = {"y": 31536000, "year": 31536000, "w": 604800, "week": 604800, "d": 86400, "day": 86400,
            "h": 3600, "hr": 3600, "hour": 3600, "m": 60, "min": 60, "s": 1, "sec": 1}


def parse_age(text: str) -> Optional[float]:
    """「計數器清除」→ 距今秒數：never → 無限大；1y2w / 3d04h / 00:01:02 / 2 day 11 hr 16 min（AireOS）。"""
    t = str(text or "").strip().lower()
    if not t:
        return None
    if t == "never":
        return float("inf")
    hms = re.fullmatch(r"(\d+):(\d{2}):(\d{2})", t)
    if hms:
        return int(hms.group(1)) * 3600 + int(hms.group(2)) * 60 + int(hms.group(3))
    parts = re.findall(r"(\d+)\s*(years?|weeks?|days?|hours?|hrs?|mins?|secs?|[ywdhms])", t)
    if not parts:
        return None
    unit = lambda u: u[:-1] if len(u) > 1 and u.endswith("s") else u
    return sum(int(n) * AGE_UNIT[unit(u)] for n, u in parts)


def _as_int(value) -> Optional[int]:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return int(value)
    text = str(value or "").replace(",", "").strip()
    return int(text) if text.isdigit() else None


def _as_float(value) -> Optional[float]:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


@dataclass
class HealthReportDevice:
    host: str
    ip: str
    model: str
    dev_type: str
    result: str
    serials: List[str]
    source: str
    rows: Dict[str, Dict[str, object]] = field(default_factory=dict)     # 介面名稱 → 介面明細列


@dataclass
class HealthReport:
    name: str
    devices: List[HealthReportDevice]

    def interfaces(self) -> int:
        return sum(len(d.rows) for d in self.devices)


def report_kind(path: str) -> str:
    """maintenance（分析 Log 報表）/ health（介面健康檢查報表）/ compare（比對報表）/ unknown。"""
    from openpyxl import load_workbook
    try:
        wb = load_workbook(path, read_only=True)
    except Exception as e:
        raise CompareError(f"{os.path.basename(path)} 無法開啟（{e}）") from e
    try:
        names = set(wb.sheetnames)
    finally:
        wb.close()
    if {"Switch Info", "AP Info"} <= names:
        return "maintenance"
    if {"摘要", "介面明細"} <= names:
        return "health"
    if "設備總表" in names or "比對摘要" in names:
        return "compare"
    return "unknown"


def load_health_report(path: str) -> HealthReport:
    """讀取介面健康檢查報表（摘要 + 介面明細）；不是本工具產出的報表時丟出 CompareError。"""
    from openpyxl import load_workbook
    name = os.path.basename(path)
    try:
        wb = load_workbook(path, read_only=True, data_only=True)
    except Exception as e:
        raise CompareError(f"{name} 無法開啟（{e}）") from e
    try:
        if "摘要" not in wb.sheetnames or "介面明細" not in wb.sheetnames:
            raise CompareError(f"{name} 不是本工具產出的介面健康檢查報表（找不到 摘要 / 介面明細 分頁）")

        def rows_of(sheet: str) -> List[Dict[str, object]]:
            it = wb[sheet].iter_rows(values_only=True)
            header = [_cell_text(h) for h in next(it, ())]
            return [dict(zip(header, row)) for row in it if any(c not in (None, "") for c in row)]

        detail = rows_of("介面明細")
        if detail and not {"Hostname", "介面", "CRC/FCS", "Input 封包"} <= set(detail[0]):
            raise CompareError(f"{name} 的 介面明細 分頁缺少 Hostname / 介面 / CRC/FCS / Input 封包 欄位")
        devices: Dict[str, HealthReportDevice] = {}
        for r in rows_of("摘要"):
            host = _cell_text(r.get("Hostname"))
            if not host or host == "無":
                continue
            serials = [_norm_serial(x) for x in _cell_text(r.get("Serial Number")).split(",")]
            devices[host] = HealthReportDevice(host, _cell_text(r.get("OOB IP")), _cell_text(r.get("Model")),
                                               _cell_text(r.get("類型")), _cell_text(r.get("結果")),
                                               [s for s in serials if s], _cell_text(r.get("Source File")))
        for r in detail:
            host, iface = _cell_text(r.get("Hostname")), _cell_text(r.get("介面"))
            if not host or not iface or iface.startswith("▼") or host == "無":
                continue
            dev = devices.setdefault(host, HealthReportDevice(host, "", "", "", "", [], ""))
            dev.rows[iface] = r
        return HealthReport(name, list(devices.values()))
    finally:
        wb.close()


@dataclass
class IfaceDelta:
    """同一個介面兩季之間的差異。"""
    host: str
    iface: str
    category: str                    # HC_ORDER 之一；空白 = 無變化；新增介面 / 移除介面
    level: int
    prev: Dict[str, object]          # 上季介面明細列（新增介面為空）
    cur: Dict[str, object]           # 本季介面明細列（移除介面為空）
    delta: Dict[str, Optional[int]] = field(default_factory=dict)
    reset: str = ""                  # 計數器重設原因
    findings: List[Finding] = field(default_factory=list)

    def get(self, key: str) -> str:
        return _cell_text((self.cur or self.prev).get(key))

    def issue(self) -> str:
        """一行說明：持續增加 → 增量判定；新出現 / 仍存在 → 狀態類問題；未再增加 → 本季問題；已改善 → 上季問題。"""
        if self.findings:
            return "；".join(f.title for f in self.findings)
        if self.category == "已改善":
            return "上季：" + "；".join(_titles(self.prev))
        titles = _titles(self.cur)
        state = [t for t in titles if t.startswith(STATE_TITLES)]
        return "；".join(state if self.category in ("新出現", "仍存在") and state else titles)


@dataclass
class DeviceDelta:
    """兩季對到的同一台設備，以及它所有介面的差異。"""
    host: str
    ip: str
    model: str
    match: str                       # Serial Number / Hostname / OOB IP / 新增設備 / 移除設備
    prev: Optional[HealthReportDevice]
    cur: Optional[HealthReportDevice]
    ifaces: List[IfaceDelta] = field(default_factory=list)

    def count(self, category: str) -> int:
        return sum(1 for i in self.ifaces if i.category == category)

    def resets(self) -> int:
        return sum(1 for i in self.ifaces if i.reset)

    def top(self) -> str:
        for cat in HC_ORDER[:3]:
            hits = sorted((i for i in self.ifaces if i.category == cat), key=lambda i: -i.level)
            if hits:
                return f"{cat}：{hits[0].iface} {hits[0].issue()}"
        return ""


@dataclass
class HealthCompareResult:
    """介面健康比對的完整結果。"""
    old: HealthReport
    new: HealthReport
    devices: List[DeviceDelta]

    def ifaces(self) -> List[IfaceDelta]:
        return [i for d in self.devices for i in d.ifaces]

    def counts(self) -> List[Tuple[str, int, str]]:
        cats = Counter(i.category for i in self.ifaces())
        out = [(c, cats.get(c, 0), "個介面") for c in HC_ORDER]
        out.append(("計數器重設", sum(d.resets() for d in self.devices), "個介面"))
        out += [(m, sum(1 for d in self.devices if d.match == m), "台") for m in ("新增設備", "移除設備")]
        return out


def _match_devices(old: HealthReport, new: HealthReport) -> List[DeviceDelta]:
    """兩季的設備配對：先序號，再 Hostname，最後 OOB IP；上季的一台只會配到一次。"""
    by_sn = {s: d for d in old.devices for s in d.serials}
    by_host = {d.host.lower(): d for d in old.devices}
    by_ip = {d.ip: d for d in old.devices if d.ip not in ("", "N/A")}
    used, out = set(), []
    for cur in new.devices:
        prev, how = None, ""
        for sn in cur.serials:
            if sn in by_sn and id(by_sn[sn]) not in used:
                prev, how = by_sn[sn], "Serial Number"
                break
        if prev is None and cur.host.lower() in by_host and id(by_host[cur.host.lower()]) not in used:
            prev, how = by_host[cur.host.lower()], "Hostname"
        if prev is None and cur.ip in by_ip and id(by_ip[cur.ip]) not in used:
            prev, how = by_ip[cur.ip], "OOB IP"
        if prev is not None:
            used.add(id(prev))
            if prev.host != cur.host:
                how += f"（上季 Hostname：{prev.host}）"
        out.append(DeviceDelta(cur.host, cur.ip, cur.model, how or "新增設備", prev, cur))
    out += [DeviceDelta(d.host, d.ip, d.model, "移除設備", d, None) for d in old.devices if id(d) not in used]
    return out


# 狀態類問題（不是計數器累計，兩季相減沒有意義）的判定標題開頭
STATE_TITLES = ("err-disabled", "半雙工連線", "光模組", "Log 內曾 err-disabled")


def _titles(row: Dict[str, object]) -> List[str]:
    """介面明細「問題 / 建議」欄（每行「標題 → 建議」）→ 標題清單。"""
    return [line.split(" → ")[0].strip() for line in _cell_text(row.get("問題 / 建議")).split("\n") if line.strip()]


def _state_issue(row: Dict[str, object]) -> bool:
    return any(t.startswith(STATE_TITLES) for t in _titles(row))


def _reset_reason(prev: Dict[str, object], cur: Dict[str, object]) -> str:
    """判斷計數器在兩季之間是否歸零過（清除時間變短、或數字變小），回傳原因；沒有歸零為空字串。"""
    p_age, c_age = parse_age(prev.get("計數器清除")), parse_age(cur.get("計數器清除"))
    if p_age is not None and c_age is not None:
        if p_age != float("inf") and c_age == float("inf"):
            return "計數器清除時間變回 never（重開機）"
        if c_age < p_age:
            return f"計數器清除時間比上季短（上季 {_cell_text(prev.get('計數器清除'))}、本季 {_cell_text(cur.get('計數器清除'))}）"
    for key in HC_RESET_KEYS:
        col = HEALTH_COUNTER_COLS[key]
        p, c = _as_int(prev.get(col)), _as_int(cur.get(col))
        if p is not None and c is not None and c < p:
            return f"{col} 比上季少（{p:,} → {c:,}）"
    return ""


def _compare_iface(host: str, iface: str, prev: Dict[str, object], cur: Dict[str, object],
                   drops_in_bytes: bool) -> IfaceDelta:
    """比對同一個介面的兩季資料：計數器增量、狀態變化，決定分類（持續增加 / 新出現 / 已改善…）與等級。"""
    item = IfaceDelta(host, iface, "", LV_OK, prev, cur)
    item.reset = _reset_reason(prev, cur)
    counters: Dict[str, int] = {}
    for key in HC_DELTA_KEYS:
        col = HEALTH_COUNTER_COLS[key]
        p, c = _as_int(prev.get(col)), _as_int(cur.get(col))
        if c is None or (p is None and not item.reset):         # 任一季沒有這個計數器 → 無法算增量
            continue
        d = c if item.reset else c - p
        item.delta[key] = d
        counters[key] = max(d, 0)
    if counters:                                             # 本期增量套用相同規則（不含狀態類規則）
        probe = IfaceRow(iface, duplex=_cell_text(cur.get("雙工")), counters=counters)
        evaluate_interface(probe, drops_in_bytes=drops_in_bytes)
        item.findings = [Finding(f.level, f"本期 {f.title}", f.advice) for f in probe.findings]
        drops, base = counters.get("out_drops", 0), counters.get("out_bytes" if drops_in_bytes else "out_pkts", 0)
        if drops and not base:
            item.findings.append(Finding(LV_NOTE, f"本期 Output drops {drops:,}（報表沒有輸出量，無法算比例）",
                                         "多為超額訂閱或 micro-burst，檢查流量與佇列 buffer"))
    cur_level = next((k for k, v in LEVEL_NAME.items() if v == _cell_text(cur.get("判定"))), LV_OK)
    if item.findings:
        item.category, item.level = "持續增加", max(f.level for f in item.findings)
    elif _state_issue(cur):
        item.category, item.level = ("仍存在" if _state_issue(prev) else "新出現"), cur_level
    elif cur_level:
        item.category = "未再增加"
    elif _cell_text(prev.get("判定")):
        item.category = "已改善"
    return item


def compare_health_reports(old_path: str, new_path: str) -> HealthCompareResult:
    """上季 / 本季介面健康檢查報表比對；不是本工具產出的報表或無法讀取時丟出 CompareError。"""
    old, new = load_health_report(old_path), load_health_report(new_path)
    devices = _match_devices(old, new)
    for d in devices:
        if d.prev is None or d.cur is None:
            continue
        in_bytes = d.cur.dev_type == "Switch" and d.cur.model.upper().startswith("C9")
        for iface in sorted(set(d.prev.rows) | set(d.cur.rows), key=natural_key):
            p, c = d.prev.rows.get(iface), d.cur.rows.get(iface)
            if p is None or c is None:
                d.ifaces.append(IfaceDelta(d.host, iface, "新增介面" if p is None else "移除介面", LV_OK,
                                           p or {}, c or {}))
            else:
                d.ifaces.append(_compare_iface(d.host, iface, p, c, in_bytes))
    rank = {m: i for i, m in enumerate(("新增設備", "移除設備"))}
    # 有「持續增加」的設備排最前面（最需要處理），其次「新出現」，再依等級、IP；新增 / 移除設備放最後
    devices.sort(key=lambda d: (d.match in rank, rank.get(d.match, 0), -min(d.count("持續增加"), 1),
                                -min(d.count("新出現"), 1),
                                -max((i.level for i in d.ifaces if i.category in HC_ORDER[:3]), default=-1),
                                ip_sort_key(d.ip), d.host))
    return HealthCompareResult(old, new, devices)


def health_compare_items(result: HealthCompareResult) -> List[Tuple[str, str, str]]:
    """（類別, 名稱, 說明）：持續增加 → 新出現 → 仍存在 → 已改善 → 未再增加，再列新增 / 移除設備。"""
    rows = sorted((i for i in result.ifaces() if i.category in HC_ORDER),
                  key=lambda i: (HC_ORDER.index(i.category) if i.category != "未再增加" else 9, -i.level))
    items = [(i.category, f"{i.host} {i.iface}", i.issue() + (f"（計數器已重設：{i.reset}）" if i.reset else ""))
             for i in rows]
    items += [(d.match, d.host, f"{d.model}｜{d.ip}") for d in result.devices if d.match in ("新增設備", "移除設備")]
    return items


def health_compare_log_lines(result: HealthCompareResult) -> List[str]:
    side = lambda r: f"{r.name}（{len(r.devices)} 台設備、{r.interfaces()} 個介面）"
    lines = [f"[比對] 上季：{side(result.old)}", f"[比對] 本季：{side(result.new)}"]
    lines += [f"[{cat}] {name}｜{desc}" for cat, name, desc in health_compare_items(result)]
    lines.append("｜".join(f"{n} {c} {u.replace('個介面', '')}".strip() for n, c, u in result.counts()))
    return lines


HC_SUMMARY_COLS = ["Hostname", "OOB IP", "Model", "配對方式", "上季結果", "本季結果", "持續增加", "新出現", "仍存在",
                   "未再增加", "已改善", "計數器重設", "最主要變化", "上季 Source File", "本季 Source File"]
HC_GROW_COLS = ["等級", "Hostname", "介面", "Description", "狀態", "雙工", "本期 Input 封包", "本期 CRC/FCS",
                "CRC 上季 → 本季", "本期 Collisions", "本期 Output drops", "本期 Output errors", "計數器重設",
                "說明", "建議"]
HC_STATE_COLS = ["變化", "等級", "Hostname", "介面", "Description", "上季狀態", "本季狀態", "上季判定", "本季判定",
                 "上季問題", "本季問題"]
HC_DETAIL_COLS = ["Hostname", "介面", "變化", "本季狀態", "上季狀態", "Input 封包 上季", "Input 封包 本季",
                  "Input 封包 本期", "CRC 上季", "CRC 本季", "CRC 本期", "Collisions 本期", "Output drops 本期",
                  "Output errors 本期", "Rx 上季 (dBm)", "Rx 本季 (dBm)", "Rx 變化 (dB)", "計數器重設"]
HC_NOTES = [
    ["比對來源", ""],
    ["上季報表", ""],
    ["本季報表", ""],
    ["設備配對", "依序以 Serial Number、Hostname、OOB IP 配對（同維護設備比對）；配不到的為新增 / 移除設備"],
    ["本期增量", "本季累計值 − 上季累計值；套用與介面健康檢查相同的判斷規則（CRC、collisions、Output drops / errors）"],
    ["計數器重設", "Input / Output 封包等計數器比上季少、「計數器清除」時間比上季短、或從有清除時間變回 never（重開機）"
                  " → 本期增量改用本季累計值"],
    ["持續增加", "本期增量符合判斷規則 → 錯誤仍在發生，優先處理"],
    ["新出現", "狀態類問題（err-disabled、已連線半雙工、光模組、曾 err-disabled）上季沒有、本季有"],
    ["仍存在", "狀態類問題兩季都有"],
    ["未再增加", "本季累計值有錯誤，但本期沒有增加（舊錯誤）→ 可 clear counters 後下季再看"],
    ["已改善", "上季有判定、本季沒有"],
    ["光模組 Rx 變化", "只列兩季差值供參考，不判定；判定以模組自帶門檻為準（見介面健康檢查報表）"],
    ["版本", f"Network Analysis Tool {APP_VERSION}"],
]


def build_health_compare_sheets(result: HealthCompareResult) -> Dict[str, Sheet]:
    """介面健康比對報表的各分頁內容（顏色在 _decorate_health_compare）。"""
    cell = lambda row, col: _cell_text(row.get(col)) if row else ""
    summary = []
    for d in result.devices:
        summary.append([d.host, d.ip, d.model, d.match, d.prev.result if d.prev else "", d.cur.result if d.cur else "",
                        *[d.count(c) if d.prev and d.cur else "" for c in HC_ORDER],
                        d.resets() if d.prev and d.cur else "", d.top(),
                        d.prev.source if d.prev else "", d.cur.source if d.cur else ""])
    grow = []
    for i in sorted((i for i in result.ifaces() if i.category == "持續增加"), key=lambda i: (-i.level, i.host)):
        dv = lambda k: i.delta.get(k)
        crc = f"{cell(i.prev, 'CRC/FCS') or 0} → {cell(i.cur, 'CRC/FCS') or 0}"
        grow.append([LEVEL_NAME[i.level], i.host, i.iface, i.get("Description"), i.get("狀態"), i.get("雙工"),
                     dv("in_pkts"), dv("crc"), crc, dv("collisions"), dv("out_drops"), dv("out_errors"), i.reset,
                     "\n".join(f.title for f in i.findings), "\n".join(dict.fromkeys(f.advice for f in i.findings))])
    order = {c: n for n, c in enumerate(("新出現", "仍存在", "已改善", "未再增加"))}
    state = [[i.category, LEVEL_NAME[i.level] if i.level else "", i.host, i.iface, i.get("Description"),
              cell(i.prev, "狀態"), cell(i.cur, "狀態"), cell(i.prev, "判定"), cell(i.cur, "判定"),
              cell(i.prev, "問題 / 建議").split(" → ")[0], cell(i.cur, "問題 / 建議").split(" → ")[0]]
             for i in sorted((i for i in result.ifaces() if i.category in order),
                             key=lambda i: (order[i.category], -i.level, i.host))]
    detail = []
    for i in result.ifaces():
        rx_p, rx_c = _as_float(i.prev.get(HEALTH_DOM_COLS["rx"])), _as_float(i.cur.get(HEALTH_DOM_COLS["rx"]))
        detail.append([i.host, i.iface, i.category, cell(i.cur, "狀態"), cell(i.prev, "狀態"),
                       _as_int(i.prev.get("Input 封包")), _as_int(i.cur.get("Input 封包")), i.delta.get("in_pkts"),
                       _as_int(i.prev.get("CRC/FCS")), _as_int(i.cur.get("CRC/FCS")), i.delta.get("crc"),
                       i.delta.get("collisions"), i.delta.get("out_drops"), i.delta.get("out_errors"),
                       rx_p, rx_c, round(rx_c - rx_p, 2) if rx_p is not None and rx_c is not None else None, i.reset])
    notes = [list(r) for r in HC_NOTES]
    side = lambda r: f"{r.name}（{len(r.devices)} 台設備、{r.interfaces()} 個介面）"
    notes[1][1], notes[2][1] = side(result.old), side(result.new)
    notes[0][1] = f"比對時間 {datetime.now():%Y-%m-%d %H:%M}"
    none = lambda cols: [["無"] + [""] * (len(cols) - 1)]
    fix = lambda rows: [[("" if v is None else v) for v in r] for r in rows]
    return {
        "比對摘要": (HC_SUMMARY_COLS, fix(summary) or none(HC_SUMMARY_COLS)),
        "持續增加": (HC_GROW_COLS, fix(grow) or none(HC_GROW_COLS)),
        "狀態變化": (HC_STATE_COLS, fix(state) or none(HC_STATE_COLS)),
        "介面比對明細": (HC_DETAIL_COLS, fix(detail) or none(HC_DETAIL_COLS)),
        "比對說明": (["項目", "說明"], notes),
    }


def _decorate_health_compare(result: HealthCompareResult):
    """回傳替介面健康比對報表上色、設欄寬的函式（給 write_workbook 逐分頁呼叫）。"""
    fill = lambda hex_: PatternFill("solid", fgColor=hex_)
    name_fill = {v: LEVEL_FILL[k] for k, v in LEVEL_NAME.items() if k}
    name_fill.update({"無介面資料": FILL_NODATA, "此平台未支援": FILL_NODATA})
    wrap = Alignment(wrap_text=True, vertical="top")

    def decorate(name: str, ws):
        header = [c.value for c in ws[1]]
        col = {h: i + 1 for i, h in enumerate(header)}
        ws.freeze_panes = "A2" if name == "比對說明" else "C2"
        if name != "比對說明" and ws.max_row > 1:
            ws.auto_filter.ref = f"A1:{get_column_letter(len(header))}{ws.max_row}"
        for r in range(2, ws.max_row + 1):
            if name == "比對摘要":
                match = ws.cell(r, col["配對方式"]).value
                if match in HC_FILL:                                  # 新增 / 移除設備：整列上色
                    for c in ws[r]:
                        c.fill = fill(HC_FILL[match])
                    continue
                for h in ("上季結果", "本季結果"):
                    if ws.cell(r, col[h]).value in name_fill:
                        ws.cell(r, col[h]).fill = fill(name_fill[ws.cell(r, col[h]).value])
                for h in HC_ORDER + ("計數器重設",):
                    c = ws.cell(r, col[h])
                    if isinstance(c.value, int) and c.value and h in HC_FILL:
                        c.fill = fill(HC_FILL[h])
            elif name == "持續增加":
                lv = ws.cell(r, col["等級"])
                if lv.value in name_fill:
                    lv.fill = fill(name_fill[lv.value])
                for h in ("說明", "建議"):
                    ws.cell(r, col[h]).alignment = wrap
            elif name == "狀態變化":
                c = ws.cell(r, col["變化"])
                if c.value in HC_FILL:
                    c.fill = fill(HC_FILL[c.value])
                for h in ("上季判定", "本季判定"):
                    if ws.cell(r, col[h]).value in name_fill:
                        ws.cell(r, col[h]).fill = fill(name_fill[ws.cell(r, col[h]).value])
                for h in ("上季問題", "本季問題"):
                    ws.cell(r, col[h]).alignment = wrap
            elif name == "介面比對明細":
                c = ws.cell(r, col["變化"])
                if c.value in HC_FILL:
                    c.fill = fill(HC_FILL[c.value])
                for h in ("CRC 本期", "Collisions 本期", "Output drops 本期", "Output errors 本期"):
                    v = ws.cell(r, col[h])
                    if isinstance(v.value, int) and v.value > 0:
                        v.fill = fill(FILL_CHANGED)
                if ws.cell(r, col["計數器重設"]).value:
                    ws.cell(r, col["計數器重設"]).fill = fill(FILL_REVIEW)
            elif name == "比對說明":
                ws.cell(r, 2).alignment = wrap
        if name == "比對說明":
            ws.column_dimensions["B"].width = 100
        elif name in ("持續增加", "狀態變化"):
            for h in ("說明", "建議", "上季問題", "本季問題"):
                if h in col:
                    ws.column_dimensions[get_column_letter(col[h])].width = 55
    return decorate


def write_health_compare_excel(path: str, result: HealthCompareResult):
    write_workbook(path, build_health_compare_sheets(result), decorate=_decorate_health_compare(result))


def default_health_compare_name(old_path: str, new_path: str) -> str:
    stem = lambda p: os.path.splitext(os.path.basename(p))[0]
    return f"介面健康比對_{stem(old_path)}_vs_{stem(new_path)}.xlsx"


# ── 比對入口：自動判斷報表種類（維護報表 / 介面健康檢查報表）───────────────────

@dataclass
class AnyCompare:
    """GUI / CLI / 網頁版共用的比對結果包裝：kind = maintenance / health。"""
    kind: str
    result: object
    old_path: str
    new_path: str

    def write(self, path: str):
        (write_compare_excel if self.kind == "maintenance" else write_health_compare_excel)(path, self.result)

    def default_name(self) -> str:
        fn = default_compare_name if self.kind == "maintenance" else default_health_compare_name
        return fn(self.old_path, self.new_path)

    def log_lines(self) -> List[str]:
        return (compare_log_lines if self.kind == "maintenance" else health_compare_log_lines)(self.result)

    def items(self) -> List[Tuple[str, str, str]]:
        return (compare_items if self.kind == "maintenance" else health_compare_items)(self.result)

    def counts(self) -> List[Tuple[str, int, str]]:
        if self.kind == "health":
            return self.result.counts()
        unit = lambda n: "支" if "AP" in n else "筆" if n == "需人工確認" else "台"
        return [(n, c, unit(n)) for n, c in self.result.counts().items()]

    def summary(self) -> str:
        r = self.result
        if self.kind == "health":
            return (f"介面健康比對完成：上季 {len(r.old.devices)} 台 / {r.old.interfaces()} 個介面 → "
                    f"本季 {len(r.new.devices)} 台 / {r.new.interfaces()} 個介面")
        return (f"比對完成：上季 {len(r.old.devices)} 台設備 / {len(r.old.aps)} 支 AP → "
                f"本季 {len(r.new.devices)} 台設備 / {len(r.new.aps)} 支 AP")


REPORT_KIND_NAME = {"maintenance": "維護報表（分析 Log）", "health": "介面健康檢查報表", "compare": "比對報表",
                    "unknown": "非本工具報表"}


def compare_any(old_path: str, new_path: str) -> AnyCompare:
    """依報表種類自動比對：兩份都是維護報表 → 維護設備比對；兩份都是介面健康檢查報表 → 介面健康比對。"""
    kinds = [report_kind(p) for p in (old_path, new_path)]
    for path, kind in zip((old_path, new_path), kinds):
        if kind in ("compare", "unknown"):
            raise CompareError(f"{os.path.basename(path)} 是{REPORT_KIND_NAME[kind]}，請放「分析 Log」或"
                               "「介面健康檢查」產出的報表")
    if kinds[0] != kinds[1]:
        raise CompareError(f"兩份報表種類不同：上季是{REPORT_KIND_NAME[kinds[0]]}、本季是{REPORT_KIND_NAME[kinds[1]]}")
    if kinds[0] == "health":
        return AnyCompare("health", compare_health_reports(old_path, new_path), old_path, new_path)
    return AnyCompare("maintenance", compare_reports(old_path, new_path), old_path, new_path)


# ==============================================================================
# 15-3. 拓樸解析：CDP / LLDP 鄰居 + Port-channel / vPC → 設備拓樸圖（可互動的單一 HTML）
# ==============================================================================
#
# 資料來源（鄰居解析與介面健康檢查共用）：
#   Cisco IOS / IOS-XE / C9800 / NX-OS  show cdp neighbors detail、show lldp neighbors detail
#   Cisco AireOS / C1300                show cdp neighbors detail（Cisco CDP 標準格式）
#   Aruba AOS-CX                        show lldp neighbor-info detail（或 show lldp neighbor-info 表格）
#   FortiGate                           沒有鄰居表可解析，由連到它的交換器那端畫出連線
# 對應方式：鄰居名稱（去網域、去 NX-OS「(序號)」）→ Hostname；對不到再用 IP（管理 IP / 設定的介面 IP）、
#   LLDP Chassis id（設備 MAC）、CDP Device ID 內的序號。對不到的鄰居列為「未收 Log」設備。
#
# 畫圖的原則：
#   1. 只畫網路設備（防火牆、路由器、交換器、WLC）。AP / 電話 / 終端依類型收在所接的交換器上；
#      名稱只有 MAC、也沒有平台 / 描述的鄰居（多半是電腦網卡自己送的 LLDP）歸為「只有 MAC」，預設不顯示。
#   2. 鄰居身分以完整 MAC / 完整名稱判斷，不可只取第一個「.」前面：aabb.cc10.0001 會只剩 aabb，
#      同廠牌的不同電腦就被併成一台（圖上出現一個 MAC 連到幾十台交換器）。
#   3. Port-channel（show etherchannel summary / show port-channel summary / running-config / show interfaces）
#      與 vPC（show vpc、running-config）、AOS-CX VSX：同一組 Po 的線合成一條，vPC 兩台畫成一對。
#   4. 層級（邊界 / 核心 / 匯聚 / 存取）：名稱關鍵字 → 型號 → 連線位置，依 Cisco 三層式與 Spine-Leaf 架構；
#      別的據點的核心歸在邊界。
#   5. 防火牆 HA 兩台畫成一對（_find_ha）；C9800 HA SSO 的備機併回主機（base_host）；vPC 設定提醒見 _vpc_notices。
# 鄰居關係檢查（CDP 兩端都有回報時）：Native VLAN、Duplex 兩端不一致 → 該連線標示「注意」
#   （Cisco 對應系統訊息 %CDP-4-NATIVE_VLAN_MISMATCH、%CDP-4-DUPLEX_MISMATCH）；
#   Port-channel 成員沒有綁定（suspended / individual）、只有一端設 Port-channel → 也標示「注意」。

TOPO_NEIGHBOR_CMDS: Dict[str, Tuple[Tuple[str, Callable[[str], List[Neighbor]]], ...]] = {
    "Switch": (("show cdp neighbors detail", parse_cdp_neighbors), ("show lldp neighbors detail", parse_lldp_neighbors)),
    "WLC":    (("show cdp neighbors detail", parse_cdp_neighbors), ("show lldp neighbors detail", parse_lldp_neighbors)),
    "NX-OS":  (("show cdp neighbors detail", parse_cdp_neighbors), ("show lldp neighbors detail", parse_lldp_neighbors)),
    "AireOS": (("show cdp neighbors detail", parse_cdp_neighbors),),
    "C1300":  (("show cdp neighbors detail", parse_cdp_neighbors),),
    "Aruba":  (("show lldp neighbor-info detail", parse_aoscx_neighbors),
               ("show lldp neighbor-info", parse_aoscx_neighbors)),
}
TOPO_ROLE_OF_TYPE = {"FortiGate": "firewall", "WLC": "wlc", "AireOS": "wlc", "NX-OS": "switch",
                     "Switch": "switch", "Aruba": "switch", "C1300": "switch"}
TOPO_ROLE_NAME = {"firewall": "防火牆", "router": "路由器", "switch": "交換器", "wlc": "無線控制器",
                  "ap": "AP", "phone": "IP 電話", "host": "伺服器 / 終端", "other": "其他", "mac": "只有 MAC"}
TOPO_INFRA_ROLES = ("firewall", "router", "switch", "wlc")     # 畫成節點；其他收在所接的交換器上
TOPO_END_ORDER = ("ap", "phone", "host", "other", "mac")
CONFIG_IP_RE = re.compile(rf"^[ \t]*(?:ip address|ipv4 address|set ip)[ \t]+({IPV4})", re.M | re.I)
# 「名稱就是一個 MAC」：整串都是 MAC 才算（LAB-FACADE-12-34 這種剛好湊滿 12 個十六進位字元的主機名稱不算）
MAC_NAME_RE = re.compile(r"(?:[0-9a-f]{4}\.){2}[0-9a-f]{4}|(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}|[0-9a-f]{12}|"
                         r"[0-9a-f]{6}-[0-9a-f]{6}", re.I)


@dataclass
class TopoInfo:
    """一份 Log 對應的設備（拓樸節點）；Stack / HA 成員合在同一個節點。"""
    host: str
    dev_type: str
    models: List[str]
    serials: List[str]
    firmware: str
    oob_ip: str
    layout: str                      # Single / Stack ×3 / HA ×2
    source: str
    ips: List[str] = field(default_factory=list)
    macs: List[str] = field(default_factory=list)
    lags: Optional["DeviceLags"] = None
    ha: Dict = field(default_factory=dict)       # FortiGate HA：collect_ha()


def topo_info(rows: List[Dict], dev_type: str, content: str, source: str, layout: str) -> Optional[TopoInfo]:
    """解析後、finalize 之前的設備列 → 拓樸節點資訊（Stack 成員列的 Hostname 等欄位此時仍是原值）。"""
    if not rows:
        return None
    first = rows[0]
    uniq = lambda vals: list(dict.fromkeys(v for v in vals if v and v not in EMPTY_VALUES))
    ips = uniq([first.get("OOB IP", "")] + CONFIG_IP_RE.findall(content))
    return TopoInfo(host=first.get("Hostname", "Unknown"), dev_type=dev_type,
                    models=uniq(r.get("Model", "") for r in rows), serials=uniq(r.get("Serial Number", "") for r in rows),
                    firmware=first.get("Firmware Version", ""), oob_ip=first.get("OOB IP", ""),
                    layout=layout if len(rows) == 1 else f"{layout} ×{len(rows)}", source=source,
                    ips=[ip for ip in ips if ip not in ("0.0.0.0", "N/A")],
                    macs=uniq(mac_key(r.get("Ethernet MAC", "")) for r in rows))


# ── Port-channel / vPC ───────────────────────────────────────────────────────
@dataclass
class Lag:
    """一組 Port-channel（AOS-CX lag、FortiGate aggregate 相同）。members：port 鍵 → 摘要旗標（只有設定時為空字串）。"""
    name: str
    members: Dict[str, str] = field(default_factory=dict)
    proto: str = ""                  # LACP / PAgP / 靜態 / ""（不知道）
    state: str = ""                  # SU / RU / SD…
    vpc: str = ""                    # vPC 編號；AOS-CX multi-chassis 為 lag 編號
    vpc_state: str = ""              # up / down
    peer_link: bool = False          # vPC peer-link / VSX ISL


@dataclass
class DeviceLags:
    """一台設備的 Port-channel 與 vPC / VSX 設定。known：Log 有足夠資料判斷「哪些 port 不在 Port-channel 裡」。"""
    lags: Dict[str, Lag] = field(default_factory=dict)
    known: bool = False
    kind: str = ""                   # vPC / VSX
    domain: str = ""
    role: str = ""
    peer_status: str = ""
    keepalive: str = ""
    ka_dst: str = ""
    ka_port: str = ""                # 送 keepalive 的實體 port 或 Port-channel（show vpc peer-keepalive / 設定的 source IP）
    system_mac: str = ""             # vPC system-mac（預設由 Domain ID 產生；手動設定過才會不同）

    def of_port(self) -> Dict[str, Lag]:
        return {p: lag for lag in self.lags.values() for p in lag.members}


PO_ROW_RE = re.compile(r"^[ \t]*\d+[ \t]+(Po\d+)[ \t]*\(([A-Za-z]+)\)[ \t]+(?:Eth[ \t]+)?(LACP|PAgP|NONE|-)[ \t]*(.*)$", re.I)
PO_MEMBER_RE = re.compile(r"([A-Za-z]+\d[\d/.]*)[ \t]*\(([A-Za-z]+)\)")
PO_CONT_RE = re.compile(r"^[ \t]+(?:[A-Za-z]+\d[\d/.]*[ \t]*\([A-Za-z]+\)[ \t]*)+$")
PO_IFACE_MEMBERS_RE = re.compile(r"^port-channel(\d+) is [^\n]*|^[ \t]+Members in this channel:[ \t]*([^\n]+)", re.I | re.M)
CFG_IFACE_RE = re.compile(r"^interface[ \t]+(\S[^\n]*?)[ \t]*\n((?:[ \t]+[^\n]*(?:\n|$))*)", re.M | re.I)
PO_FLAG_BAD = {"s": "suspended", "I": "獨立運作，沒有綁進去", "D": "down", "w": "等待綁定", "r": "模組已移除"}


def _lag(d: DeviceLags, name: str) -> Lag:
    return d.lags.setdefault(name, Lag(name))


def parse_po_summary(text: str, d: DeviceLags):
    """show etherchannel summary（IOS）/ show port-channel summary（NX-OS）：成員可能換行接續。"""
    cur: Optional[Lag] = None
    for line in text.splitlines():
        m = PO_ROW_RE.match(line)
        if m:
            cur = _lag(d, iface_short(m.group(1)))
            cur.state = m.group(2)
            cur.proto = {"LACP": "LACP", "PAGP": "PAgP"}.get(m.group(3).upper(), "靜態")
            members = m.group(4)
        elif cur is not None and PO_CONT_RE.match(line):
            members = line
        else:
            cur = None if line.strip() else cur
            continue
        for port, flag in PO_MEMBER_RE.findall(members):
            cur.members[_port_key(port)] = flag


def parse_vpc(text: str, d: DeviceLags):
    """show vpc / show vpc brief：Domain、角色、peer-link 的 Po、各 vPC 編號對應的 Po 與狀態。"""
    domain = rsearch(r"^[ \t]*vPC domain id[ \t]*:[ \t]*(\d+)", text, default="")
    if not domain:
        return
    d.kind, d.domain = "vPC", domain
    d.peer_status = rsearch(r"^[ \t]*Peer status[ \t]*:[ \t]*(\S[^\n]*?)[ \t]*$", text, default="")
    d.keepalive = rsearch(r"^[ \t]*vPC keep-alive status[ \t]*:[ \t]*(\S[^\n]*?)[ \t]*$", text, default="")
    d.role = rsearch(r"^[ \t]*vPC role[ \t]*:[ \t]*(\S[^\n]*?)[ \t]*$", text, default="") or d.role
    head, _, tail = text.partition("vPC status")
    for m in re.finditer(r"^[ \t]*\d+[ \t]+(Po\d+)[ \t]+(up|down)\b", head[max(head.find("vPC Peer-link status"), 0):],
                         re.M | re.I):
        _lag(d, iface_short(m.group(1))).peer_link = True
    for m in re.finditer(r"^[ \t]*(\d+)[ \t]+(Po\d+)[ \t]+(up|down)\b", tail, re.M | re.I):
        lag = _lag(d, iface_short(m.group(2)))
        lag.vpc, lag.vpc_state = m.group(1), m.group(3).lower()


def parse_lag_config(cfg: str, d: DeviceLags, dev_type: str):
    """running-config：channel-group / lag 成員、vpc 編號、peer-link、keepalive（摘要指令沒收時的備援，也補 vPC 編號）。"""
    aruba = dev_type == "Aruba"
    for name, body in CFG_IFACE_RE.findall(cfg):
        code, num = iface_key(name)
        if aruba:
            m = re.match(r"lag[ \t]+(\d+)([ \t]+multi-chassis)?", name, re.I)
            if m:
                lag = _lag(d, f"lag{m.group(1)}")
                lag.proto = "LACP" if re.search(r"^[ \t]+lacp mode", body, re.M) or m.group(2) else (lag.proto or "靜態")
                if m.group(2):
                    lag.vpc = m.group(1)
                continue
            m = re.search(r"^[ \t]+lag[ \t]+(\d+)", body, re.M)
            if m:
                _lag(d, f"lag{m.group(1)}").members.setdefault(_port_key(name), "")
            continue
        if code == "po" and num:
            m = re.search(r"^[ \t]+vpc[ \t]+(peer-link|\d+)", body, re.M | re.I)
            if m:
                lag = _lag(d, f"Po{num}")
                if m.group(1).lower() == "peer-link":
                    lag.peer_link = True
                else:
                    lag.vpc = lag.vpc or m.group(1)
            continue
        m = re.search(r"^[ \t]+channel-group[ \t]+(\d+)(?:[ \t]+(?:force[ \t]+)?mode[ \t]+(\S+))?", body, re.M | re.I)
        if m:
            lag, mode = _lag(d, f"Po{m.group(1)}"), (m.group(2) or "on").lower()
            lag.members.setdefault(_port_key(name), "")
            if not lag.proto:
                lag.proto = "LACP" if mode in ("active", "passive") or (dev_type == "C1300" and mode == "auto") else \
                    "PAgP" if mode in ("desirable", "auto") else "靜態"
    m = re.search(r"^vpc domain[ \t]+(\d+)[^\n]*\n((?:[ \t]+[^\n]*(?:\n|$))*)", cfg, re.M | re.I)
    if m:
        d.kind, d.domain = "vPC", d.domain or m.group(1)
        d.ka_dst = rsearch(rf"peer-keepalive destination[ \t]+({IPV4})", m.group(2), default="")
        src = rsearch(rf"peer-keepalive destination[ \t]+{IPV4}[ \t]+source[ \t]+({IPV4})", m.group(2), default="")
        if src and not d.ka_port:                             # source IP 設在哪個介面上
            d.ka_port = next((_port_key(name) for name, body in CFG_IFACE_RE.findall(cfg)
                              if re.search(rf"^[ \t]+ip address[ \t]+{re.escape(src)}[/ \t]", body, re.M)), "")
    m = re.search(r"^vsx[ \t]*\n((?:[ \t]+[^\n]*(?:\n|$))*)", cfg, re.M) if aruba else None
    if m:
        d.kind = "VSX"
        d.role = rsearch(r"^[ \t]+role[ \t]+(\S+)", m.group(1), default="")
        d.ka_dst = rsearch(rf"keepalive peer[ \t]+({IPV4})", m.group(1), default="")
        isl = rsearch(r"^[ \t]+inter-switch-link[ \t]+lag[ \t]+(\d+)", m.group(1), default="")
        if isl:
            _lag(d, f"lag{isl}").peer_link = True


def collect_lags(parser: "BaseParser", dev_type: str) -> DeviceLags:
    """各平台的 Port-channel 與 vPC / VSX：摘要指令優先，running-config 與 show interfaces 補足。"""
    d = DeviceLags()
    if dev_type == "FortiGate":
        block = re.search(r"^config system interface[ \t]*\n(.*?)^end", parser.content, re.M | re.S)
        for name, body in re.findall(r'^[ \t]+edit "([^"]+)"[ \t]*\n(.*?)^[ \t]+next', block.group(1) if block else "", re.M | re.S):
            members = re.search(r"^[ \t]+set member[ \t]+(.+)$", body, re.M)
            if re.search(r"^[ \t]+set type aggregate", body, re.M) and members:
                lag = _lag(d, name)
                lag.members = {_port_key(p): "" for p in re.findall(r'"([^"]+)"', members.group(1))}
                lag.proto = "靜態" if re.search(r"^[ \t]+set lacp-mode static", body, re.M) else "LACP"
        d.known = bool(block)
        return d
    if dev_type != "Aruba":
        summary = health_cmd(parser, "show port-channel summary" if dev_type == "NX-OS" else "show etherchannel summary")
        if summary:
            parse_po_summary(summary, d)
            d.known = True
        if dev_type == "NX-OS":
            parse_vpc(health_cmd(parser, "show vpc", "show vpc brief"), d)
            role = health_cmd(parser, "show vpc role")
            d.role = d.role or rsearch(r"^[ \t]*vPC role[ \t]*:[ \t]*(\S[^\n]*?)[ \t]*$", role, default="")
            sent = rsearch(r"^[ \t]*--[ \t]*Sent on interface[ \t]*:[ \t]*(\S+)", health_cmd(parser, "show vpc peer-keepalive"), default="")
            d.ka_port = _port_key(sent) if sent else ""
            d.system_mac = mac_key(rsearch(r"^[ \t]*vPC system-mac[ \t]*:[ \t]*(\S+)", role, default=""))
    cfg = health_cmd(parser, "show running-config", "show startup-config")
    if cfg:
        parse_lag_config(cfg, d, dev_type)
        d.known = d.known or bool(CFG_IFACE_RE.search(cfg))
    if dev_type != "Aruba":
        po = ""
        for m in PO_IFACE_MEMBERS_RE.finditer(health_cmd(parser, "show interface" if dev_type == "NX-OS" else "show interfaces")):
            if m.group(1):
                po = m.group(1)
            elif po:
                lag = _lag(d, f"Po{po}")
                for port in re.split(r"[,\s]+", m.group(2).strip()):
                    if port:
                        lag.members.setdefault(_port_key(port), "")
    return d


def collect_ha(parser: "BaseParser", dev_type: str) -> Dict:
    """
    FortiGate HA：mode（a-p / a-a / standalone / 空字串 = Log 沒有資料）、members（角色、Hostname、序號）、health。
      get system ha status / diagnose sys ha status → 成員名單（可確認對端是誰）
      get system status「Current HA mode」、config system ha「set mode」→ 只知道有沒有開 HA
    """
    if dev_type != "FortiGate":
        return {}
    cfg = parser._cfg_block("system ha")
    mode = (rsearch(r"^Current HA mode:\s*([^,\n]+?)\s*(?:,|$)", parser.status, default="")
            or rsearch(r"^Mode:\s*HA\s+(\S+)", parser.ha, default="") or rsearch(r"^\s*set mode (\S+)", cfg, default="")
            or ("standalone" if cfg.strip() else "")).lower()
    members = [{"role": FortigateParser.ROLE_NAMES.get(role.lower(), role), "name": name.strip(), "sn": sn}
               for role, name, sn, _i in FGT_HA_MEMBER_RE.findall(parser.ha)]
    if len(members) < 2:
        members = [{"role": FortigateParser.ROLE_NAMES.get(role.lower(), role), "name": name, "sn": sn}
                   for sn, role, _p, name in FGT_DIAG_HA_RE.findall(parser.diag_ha)]
    return {"mode": mode, "members": members if len(members) >= 2 else [],
            "sn": rsearch(r"^Serial-Number:\s*(\S+)", parser.status, default=""),
            "health": rsearch(r"^HA Health Status:\s*(\S[^\n]*?)\s*$", parser.ha, default="")}


# ── 鄰居 ─────────────────────────────────────────────────────────────────────
def is_mac_name(name: str) -> bool:
    return bool(MAC_NAME_RE.fullmatch(name.strip()))


def _nbr_host(name: str) -> str:
    """同一個 port 上比對 CDP / LLDP 是否同一台用：MAC 用完整 12 碼，名稱去網域。"""
    return mac_key(name) if is_mac_name(name) else name.lower().split(".")[0]


def neighbor_identified(n: Neighbor) -> bool:
    """只有 MAC（沒有 System Name），也沒有平台 / 描述 → 無法判斷是什麼設備。"""
    return (bool(n.name) and not is_mac_name(n.name)) or bool(n.platform or n.desc)


def collect_neighbors(parser: "BaseParser", dev_type: str) -> List[Neighbor]:
    """依平台讀 CDP / LLDP；同一條連線 CDP 與 LLDP 都有時合併（CDP 優先，LLDP 補 Chassis id 等欄位）。"""
    out: List[Neighbor] = []
    exact: Dict[Tuple, Neighbor] = {}
    by_port: Dict[Tuple, List[Neighbor]] = {}
    for cmd, fn in TOPO_NEIGHBOR_CMDS.get(dev_type, ()):
        text = health_cmd(parser, cmd)
        if not text:
            continue
        for n in fn(text):
            port, host = iface_key(n.local), _nbr_host(n.name)
            key = (port, host, iface_key(n.port))
            old = exact.get(key)
            if old is None:                          # 對端 port 寫法不同（LLDP 送 MAC / 描述）：同 port、不同協定、同名或同 IP
                old = next((o for o in by_port.get(port, ()) if n.proto not in o.proto
                            and (_nbr_host(o.name) == host or (n.ip and o.ip == n.ip))), None)
            if old is None:
                exact[key] = n
                by_port.setdefault(port, []).append(n)
                out.append(n)
                continue
            for f_ in ("ip", "platform", "caps", "chassis", "desc", "device_id"):
                if not getattr(old, f_) and getattr(n, f_):
                    setattr(old, f_, getattr(n, f_))
            if n.proto not in old.proto:
                old.proto = f"{old.proto} + {n.proto}"
    return out


SERVER_OS_RE = re.compile(r"vmware esx|\b(?:ubuntu|debian|centos|red hat|rocky linux|almalinux|suse|proxmox)\b|"
                          r"\bwindows\b|^\s*linux\b|\blinux \d+\.\d+\.\d+\S* #\d+")


def neighbor_role(n: Neighbor) -> str:
    """
    對端類型：CDP Capabilities（Router / Switch / Trans-Bridge / Host / Phone）、
    LLDP 能力代碼（B Bridge、R Router、T Telephone、W WLAN AP、S Station）與平台名稱。
    """
    caps, plat = n.caps.lower(), f"{n.platform} {n.desc}".lower()
    letters = set(re.findall(r"\b([brtwsco])\b", caps))
    words = set(re.findall(r"[a-z\-]+", caps))
    if "phone" in words or "telephone" in words or "t" in letters or "phone" in plat:
        return "phone"
    if SERVER_OS_RE.search(n.platform.lower()) or SERVER_OS_RE.search(n.desc.lower()):
        return "host"                                                # 伺服器裝虛擬交換器時也會宣告 Bridge / Router
    if re.search(r"\b(air-|c9\d{3}ax|cw9\d|ap\d|mr\d\d|aruba ap|ap-\d)", plat) or "w" in letters \
            or "wlan" in words or ("trans-bridge" in words and not words & {"router", "switch"}):
        return "ap"
    if re.search(r"internet router", plat):                          # Juniper MX / ACX 的 System Description
        return "router"
    if re.search(r"fortigate|firewall|palo alto|\bpa-\d{3,4}\b|check point", plat):
        return "firewall"
    if re.search(r"\b(c9800|air-ct\d|wlc)", plat):
        return "wlc"
    if "switch" in words or "bridge" in words or "b" in letters:     # L3 交換器（Router + Switch）也算交換器
        return "switch"
    if "router" in words or "r" in letters:
        return "router"
    if "host" in words or "station" in words or "s" in letters:
        return "host"
    return "other"


def _port_label(name: str) -> str:
    """顯示用 port 名稱：Cisco 長名稱縮寫（GigabitEthernet1/0/1 → Gi1/0/1）；FortiGate「port1」、電話「Port 1」維持原樣。"""
    return name.strip() if re.match(r"(?i)port[\s-]?\d", name.strip()) else iface_short(name)


def _port_key(name: str) -> str:
    if re.match(r"(?i)port[\s-]?\d", name.strip()):
        return re.sub(r"[\s-]", "", name.strip().lower())
    code, num = iface_key(name)
    return f"{code}{num}"


def _is_mgmt_port(key: str, node: Dict) -> bool:
    """帶外管理 port：NX-OS / AOS-CX mgmt0；Catalyst 的 Gi0/0、Fa0、Fa1，C9800 的 Gi0（路由器的 Gi0/0 是一般 port）。"""
    return key.startswith("mgmt") or (node["role"] in ("switch", "wlc") and key in ("gi0/0", "gi0", "fa0", "fa1"))


def _looks_like_id(name: str) -> bool:
    """鄰居名稱其實是 MAC / 序號（沒設 System Name）時，才改用 IP / MAC 對設備。"""
    return not name or is_mac_name(name) or bool(re.fullmatch(r"[A-Z0-9]{8,14}", name))


# ── 層級判斷 ─────────────────────────────────────────────────────────────────
TIER_WORDS = (("core", ("core", "spine", "backbone")), ("dist", ("dist", "leaf", "aggr", "agg")),
              ("access", ("acc", "access")),
              ("edge", ("wan", "isp", "internet", "mpls", "sdwan", "border", "dmz")))
TIER_MODEL_RES = (                                       # 依 Cisco 產品定位；只在名稱看不出層級時使用
    ("core", re.compile(r"C93(?:32|36|64)[A-Z]|N9K-C95\d\d|N7[7K]|\bC9[56]00|WS-C6[58]", re.I)),
    ("dist", re.compile(r"N9K|N[356]K|Nexus|\bC94\d\d|WS-C45|\b8[34]\d\d\b", re.I)),
    ("access", re.compile(r"C9[23]\d\d|WS-C[23]\d|C1[0-3]00|IE-|CBS|SG\d|\b6[0-4]\d\d\b|\bJ9\d\d", re.I)),
)


def _tier_by_name(host: str) -> str:
    """Hostname 切成英文字：SITE-SPINE-01 → spine；字首相符即可（LEAF01、CORESW）。"""
    words = re.findall(r"[a-z]+", host.lower())
    for tier, keys in TIER_WORDS:
        for w in words:
            if any(w == k or (len(k) >= 4 and (w.startswith(k) or w.endswith(k))) for k in keys):
                return tier
    return ""


def _tier_by_model(text: str) -> str:
    return next((tier for tier, rx in TIER_MODEL_RES if rx.search(text)), "")


def infer_tiers(nodes: List[Dict], links: List[Dict], pairs: List[Dict]):
    """
    判斷每台網路設備的層級，寫入 node["tier"] / node["tier_why"]。
      1. 防火牆 / 路由器 / WLC → 邊界 / 服務；2. 名稱關鍵字；3. 型號定位；4. 連線位置（接最多下游交換器的為核心）。
    vPC / VSX 兩台一起判斷，一定在同一層。沒有任何連線的設備 tier 為空字串（圖上另外列出）。
    """
    by_id = {n["id"]: n for n in nodes}
    unit = {n["id"]: n["id"] for n in nodes}
    for p in pairs:
        unit[p["b"]] = unit[p["a"]]
    group: Dict[str, List[Dict]] = {}
    for n in nodes:
        group.setdefault(unit[n["id"]], []).append(n)
    adj: Dict[str, set] = {u: set() for u in group}
    for ln in links:
        a, b = unit[ln["a"]], unit[ln["b"]]
        if a != b and not ln.get("mgmt"):                # 管理線不代表網路層級（管理交換器會接到每一台）
            adj[a].add(b)
            adj[b].add(a)
    tier: Dict[str, str] = {}
    why: Dict[str, str] = {}

    def put(u: str, t: str, reason: str):
        tier[u], why[u] = t, reason

    is_sw = {u: any(n["role"] == "switch" for n in ns) for u, ns in group.items()}
    model = {u: next(filter(None, (_tier_by_model(n["sub"] or "") for n in ns)), "") for u, ns in group.items()}
    sw_adj = {u: {v for v in adj[u] if is_sw[v]} for u in group}
    leaves = {u: sum(1 for v in sw_adj[u] if len(sw_adj[v]) == 1) for u in group}      # 只接到它的交換器數
    for u, ns in group.items():
        if not adj[u]:
            put(u, "", "沒有連線")
        elif not is_sw[u]:
            put(u, "edge", TOPO_ROLE_NAME[ns[0]["role"]])
        else:
            t = next(filter(None, (_tier_by_name(n["label"]) for n in ns)), "")
            if t:
                put(u, t, "依名稱")
    named_core = {u for u, t in tier.items() if t == "core"}
    rest = [u for u in group if u not in tier]
    for u in rest:
        if model[u] == "core":
            put(u, "dist" if adj[u] & named_core else "core", "依型號")
    if "core" not in tier.values():                      # 名稱、型號都看不出核心：接最多交換器的那台（至少接 2 台）
        rank = {"core": 2, "dist": 1, "": 1, "access": 0}
        cands = [u for u in rest if u not in tier and len(sw_adj[u]) >= 2 and leaves[u] >= 1]
        if cands and "dist" not in tier.values():
            best = max(cands, key=lambda u: (leaves[u] + len(sw_adj[u]), rank[model[u]]))
            put(best, "core", "依連線位置（接最多交換器）")
    cores = {u for u, t in tier.items() if t == "core"}
    for u in rest:
        if u in tier:
            continue
        if leaves[u] == 0 and all(tier.get(v) == "edge" and is_sw[v] for v in adj[u]):
            put(u, "edge", "只接在邊界交換器後面")
        elif model[u] == "dist" and (adj[u] & cores or leaves[u] >= 1):
            put(u, "dist", "依型號與連線位置")
        elif adj[u] & cores and leaves[u] >= (3 if model[u] == "access" else 1):
            put(u, "dist", f"依連線位置（接核心，下接 {leaves[u]} 台交換器）")
        else:
            put(u, "access", "依型號" if model[u] == "access" else "依連線位置")
    # 名稱有 CORE / Leaf、但沒有 Log 又只接在邊界設備後面：是別的據點的核心，不是這個據點的
    if any(n["kind"] == "managed" and tier[u] in ("core", "dist") for u, ns in group.items() for n in ns):
        for u, ns in group.items():
            if tier[u] in ("core", "dist", "access") and all(n["kind"] == "external" for n in ns) and all(tier[v] == "edge" for v in adj[u]):
                put(u, "edge", "沒有 Log，只接在邊界設備後面（其他據點）")
    for u, ns in group.items():
        for n in ns:
            by_id[n["id"]]["tier"], by_id[n["id"]]["tier_why"] = tier[u], why[u]


# ── 組合 ─────────────────────────────────────────────────────────────────────
def short_host(name: str) -> str:
    """圖上顯示的名稱：去掉網域（SW1.example.com → SW1）；TPE.F3.SW01 這種用「.」分段的名稱不動。"""
    return re.sub(r"(?i)(?:\.[a-z0-9\-]+)*\.(?:com|net|org|edu|gov|local|lan|corp|internal|intra|tw|cn|jp|hk|sg)$", "", name) or name


def base_host(name: str) -> str:
    """HA SSO 的備機以「主機名稱-stby」送 CDP / LLDP：和主機是同一套（C9800 HA SSO 共用一份設定）。"""
    return re.sub(r"(?i)-stby$", "", short_host(name)) if re.search(r"(?i)-stby$", short_host(name)) else name


def short_platform(n: Neighbor) -> str:
    """鄰居的型號：CDP Platform 直接用；LLDP 只有 System Description，取出型號或作業系統，不顯示整段描述。"""
    if n.platform:
        return re.sub(r"(?i)^cisco\s+", "", n.platform)
    d = n.desc
    m = re.search(r"\b(FortiGate-\w+|FGT_\w+)", d)
    if m:
        return m.group(1)
    m = re.match(r"Juniper Networks, Inc\. (\S+)", d)
    if m:
        return f"Juniper {m.group(1).upper()}"
    m = re.match(r"Cisco (?:IOS|Nexus)[^\n]*?\((\w+?)(?:_IOSXE)?(?:-[\w-]+)?\)", d)
    if m:
        return "Cisco Nexus" if m.group(1) == "NX" else f"Cisco {m.group(1).replace('_', ' ')}"
    return d[:40]


class _Externals:
    """
    未收 Log 的鄰居 → 節點。網路設備以名稱合併（規則同 HostIndex）；只有 MAC 的以完整 MAC 合併。
    終端 / 電話的名稱可能是通用字（VoIP、localhost），沒設定 Hostname 的交換器都叫 Switch：
    名稱相同但 IP 或 MAC 不同 → 不同台。
    """

    def __init__(self):
        self.items: List[Dict] = []
        self.by_name = HostIndex()
        self.by_id: Dict[Tuple[str, str], List[Dict]] = {}

    def get(self, n: Neighbor) -> Dict:
        """鄰居 → 圖上的設備：同一台設備從不同交換器看到時要回傳同一個物件（名稱 → IP → MAC 依序比對，都沒有才新增）。"""
        role = neighbor_role(n) if neighbor_identified(n) else "mac"
        if base_host(n.name) != n.name:                       # X-stby：和主機 X 算同一套
            n = replace(n, name=base_host(n.name))
        ids = {"ip": n.ip, "mac": mac_key(n.chassis) or (mac_key(n.name) if is_mac_name(n.name) else "")}
        named = bool(n.name) and not is_mac_name(n.name)
        if named and role in TOPO_INFRA_ROLES and n.name.lower() not in ("switch", "router", "localhost"):
            x = self.by_name.get(n.name)
            if x is None:
                x = self._new(n, role, ids)
                self.by_name.add(n.name, x)
            return x
        key = ("name", n.name.lower()) if named else ("mac", ids["mac"] or n.name.lower() or n.ip)
        same = lambda x: not any(ids[k] and x["ids"][k] for k in ids) or any(ids[k] and ids[k] == x["ids"][k] for k in ids)
        x = next((x for x in self.by_id.get(key, ()) if same(x)), None)
        if x is None:
            x = self._new(n, role, ids)
            self.by_id.setdefault(key, []).append(x)
        else:
            x["ids"] = {k: x["ids"][k] or ids[k] for k in ids}
        return x

    def _new(self, n: Neighbor, role: str, ids: Dict[str, str]) -> Dict:
        label = short_host(n.name) or n.chassis or n.ip
        if is_mac_name(label) and role != "mac":          # 沒有名稱但有描述：用描述當名稱，比 MAC 好認
            label = f"{(n.platform or n.desc)[:28].strip()}（{mac_key(label)[-6:]}）"
        x = {"id": f"x{len(self.items)}", "label": label, "kind": "external", "role": role, "ids": ids,
             "sub": short_platform(n) or TOPO_ROLE_NAME[role], "seen": [],
             "platform": n.platform or n.desc[:60],
             "info": [["平台", n.platform or "N/A"], ["IP", n.ip or "N/A"], ["MAC", n.chassis or "N/A"],
                      ["能力", n.caps or "N/A"], ["版本 / 描述", n.desc or "N/A"]]}
        self.items.append(x)
        return x


def _find_pairs(managed: List[Tuple[Dict, TopoInfo, List[Neighbor]]], edges: List[Dict], by_ip: Dict[str, Dict]) -> List[Dict]:
    """
    vPC / VSX 是哪兩台：peer-link 的成員 port 接到誰 → keepalive 目的 IP 是誰 → 同一個 Domain 剛好只有兩台。
    """
    cand = [(node, info.lags) for node, info, _ in managed if info.lags and info.lags.kind]
    pairs: List[Dict] = []
    done = set()
    for node, d in cand:
        if node["id"] in done:
            continue
        ports = {p for lag in d.lags.values() if lag.peer_link for p in lag.members}
        peer = next((e["b"] if e["a"] == node["id"] else e["a"] for e in edges
                     if (e["a"] == node["id"] and e["ka"] in ports) or (e["b"] == node["id"] and e["kb"] in ports)), None)
        if peer is None and d.ka_dst in by_ip:
            peer = by_ip[d.ka_dst]["id"]
        if peer is None and d.domain:
            same = [m["id"] for m, x in cand if x.kind == d.kind and x.domain == d.domain and m is not node]
            peer = same[0] if len(same) == 1 else None
        if peer is None or peer == node["id"] or peer in done:
            continue
        done |= {node["id"], peer}
        other = next((x for m, x in cand if m["id"] == peer), None)
        pairs.append({"id": f"p{len(pairs)}", "kind": d.kind, "domain": d.domain, "a": node["id"], "b": peer,
                      "peer_link": next((lag.name for lag in d.lags.values() if lag.peer_link), ""),
                      "status": d.peer_status, "keepalive": d.keepalive,
                      "roles": [d.role, other.role if other else ""]})
    return pairs


def _fw_model(node: Dict) -> str:
    """防火牆型號代碼（FortiGate-200F v7.4… → 200f）；認不出來回傳空字串。"""
    return rsearch(r"(?:FortiGate|FGT?)[-_ ]?(\d+[A-Z]\w*)", node["sub"], default="").lower() or \
        rsearch(r"\b(PA-\d{3,4}\w*)", node["sub"], default="").lower()


def _alike_names(a: str, b: str) -> bool:
    """兩個名稱只差一段：DC1-FW-01 / DC2-FW-01、FW-A / FW-B、FW01 / FW02（成對設備常見的命名）。"""
    if a.lower() == b.lower():
        return False
    x, y = (re.findall(r"[a-z]+|\d+", v.lower()) for v in (a, b))
    return len(x) == len(y) and len(x) > 1 and sum(p != q for p, q in zip(x, y)) == 1


def _find_ha(managed: List[Tuple[Dict, TopoInfo, List[Neighbor]]], infra: List[Dict], by_host: "HostIndex",
             ext: "_Externals", used: set) -> Tuple[List[Dict], List[Dict]]:
    """
    防火牆 HA 是哪兩台，回傳（配對, 提醒）：
      sure=True ：Log 的 HA 成員名單（get system ha status / diagnose sys ha status）裡有對方的 Hostname
      sure=False：Log 只知道有開 HA、或完全沒有 HA 資料，但有另一台同型號、管理 IP 相同或名稱只差一段的防火牆
    Log 明確寫 standalone 的不配對。
    """
    pairs, notices = [], []
    info_of = {node["id"]: info for node, info, _ in managed}
    fws = [n for n in infra if n["role"] == "firewall"]
    done = set(used)

    def add(a: Dict, b: Dict, sure: bool, mode: str, roles: List[str], status: str, why: str):
        done.update((a["id"], b["id"]))
        name = {"a-p": "Active-Passive", "a-a": "Active-Active"}.get(mode, "")
        pairs.append({"kind": "HA", "domain": "", "mode": name, "a": a["id"], "b": b["id"], "peer_link": "", "status": status,
                      "keepalive": "", "roles": roles, "sure": sure, "why": why})

    for node in fws:                                       # 1. 成員名單直接點名
        ha = info_of[node["id"]].ha if node["id"] in info_of else {}
        if node["id"] in done or not ha.get("members"):
            continue
        me = next((m for m in ha["members"] if m["sn"] == ha["sn"]), None) or \
            next((m for m in ha["members"] if m["name"].lower() == node["label"].lower()), ha["members"][0])
        for m in ha["members"]:
            peer = None if m is me or m["name"].lower() == node["label"].lower() else by_host.get(m["name"]) or ext.by_name.get(m["name"])
            if peer is None or peer is node or peer["id"] in done:
                continue
            add(node, peer, True, ha["mode"], [me["role"], m["role"]], ha["health"], "get system ha status 的成員名單")
            node["units"] = 1
            node["info"] = [[k, me["sn"] or v] if k == "序號" else [k, v] for k, v in node["info"]]
            if peer["kind"] == "external":
                peer["info"].insert(0, ["序號", m["sn"]])
            break
    for i, a in enumerate(fws):                            # 2. 推測：同型號，且管理 IP 相同或名稱只差一段
        ha = info_of[a["id"]].ha if a["id"] in info_of else {}
        if a["id"] in done or ha.get("mode") == "standalone" or (ha.get("members") and a.get("units", 1) > 1):
            continue
        for b in fws[i + 1:] + fws[:i]:
            hb = info_of[b["id"]].ha if b["id"] in info_of else {}
            if b["id"] in done or hb.get("mode") == "standalone" or not _fw_model(a) or _fw_model(a) != _fw_model(b):
                continue
            ips = lambda n: set(info_of[n["id"]].ips) if n["id"] in info_of else {n["ids"]["ip"]} - {""}
            same_ip, alike = bool(ips(a) & ips(b)), _alike_names(a["label"], b["label"])
            if not (same_ip or alike):
                continue
            mode = ha.get("mode") or hb.get("mode") or ""
            why = "、".join(x for x in ("同型號", "管理 IP 相同" if same_ip else "", "名稱只差一段" if alike else "") if x)
            add(a, b, False, mode, ["", ""], "", why)
            notices.append({"kind": "ha", "ids": [a["id"], b["id"]], "title": f"{a['label']} / {b['label']}：可能是 HA，待確認",
                            "text": f"{a['label']} 與 {b['label']} " + ("有開 HA，對端是依" if mode else "可能是 HA，依") + why +
                                    ("推測" if mode else "推測；Log 沒有 HA 資料") + "。加收 get system ha status 即可確認"})
            break
    for node in fws:                                       # 3. 有開 HA，但找不到另一台
        ha = info_of[node["id"]].ha if node["id"] in info_of else {}
        if node["id"] not in done and ha.get("mode") not in (None, "", "standalone") and not ha.get("members"):
            notices.append({"kind": "ha", "ids": [node["id"]], "title": f"{node['label']}：有開 HA，看不出對端",
                            "text": f"{node['label']} 有開 HA（{ha['mode'].upper()}），但 Log 沒有成員名單，也沒看到另一台同型號、管理 IP 相同或名稱相近的防火牆。"
                                    "加收 get system ha status 就會列出兩台的 Hostname 與序號"})
    return pairs, notices


def _vpc_notices(managed: List[Tuple[Dict, TopoInfo, List[Neighbor]]], pairs: List[Dict]) -> List[Dict]:
    """vPC 設定提醒：找不到對端；同一個 Domain ID 用在兩對以上（Cisco 要求同一個二層網路內要唯一）。"""
    out, domains = [], {}
    paired = {x: p for p in pairs for x in (p["a"], p["b"])}
    for node, info, _ in managed:
        d = info.lags
        if not d or d.kind != "vPC" or not d.domain:
            continue
        domains.setdefault((d.domain, d.system_mac), {}).setdefault(paired[node["id"]]["id"] if node["id"] in paired else node["id"], []).append(node)
        if node["id"] not in paired:
            out.append({"kind": "vpc", "ids": [node["id"]], "title": f"{node['label']}：找不到 vPC 對端",
                        "text": f"{node['label']} 有 vPC Domain {d.domain}，但找不到對端：對端沒有 Log，CDP / LLDP 也沒看到"
                                + (f"（{d.peer_status}）" if d.peer_status else "")})
    for (domain, _mac), groups in domains.items():
        if len(groups) > 1:
            names = "；".join(" / ".join(n["label"] for n in ns) for ns in groups.values())
            out.append({"kind": "vpc", "ids": [n["id"] for ns in groups.values() for n in ns], "title": f"vPC Domain {domain} 用在 {len(groups)} 組設備",
                        "text": f"vPC Domain {domain} 用在 {len(groups)} 組設備（{names}）。Cisco 要求同一個二層網路內 Domain ID 要唯一"
                                "（系統 MAC 與 LACP ID 由它產生）；兩組之間沒有二層互通、或已手動設定 system-mac 則沒有影響"})
    return out


def build_topology(results: List["FileResult"]) -> Dict:
    """各檔結果 → 拓樸資料（nodes / links / pairs / ends），直接序列化成 JSON 給拓樸圖使用。"""
    nodes: List[Dict] = []
    managed: List[Tuple[Dict, TopoInfo, List[Neighbor]]] = []
    by_name: Dict[str, Dict] = {}                 # 同一台的多份 Log：Hostname 完全相同才合併
    by_host = HostIndex()                         # 鄰居名稱對設備（可帶網域）
    by_serial: Dict[str, Dict] = {}
    for r in results:
        info = r.topo
        if info is None:
            continue
        node = by_name.get(info.host.lower()) if info.host != "Unknown" else None
        # HA 兩台的 Hostname 不同（FW-A / FW-B）：各畫一台再配成一對，不用序號合併（兩份 Log 都列出兩台的序號）
        two = len({m["name"].lower() for m in info.ha.get("members", ())}) > 1
        own = [info.ha["sn"]] if two and info.ha.get("sn") else info.serials
        node = node or next((by_serial[s_.lower()] for s_ in own if s_.lower() in by_serial), None)
        if node is not None:                     # 同一台的第二份 Log（例：HA 對端）：合併鄰居、補序號
            for m in managed:
                if m[0] is node:
                    m[2].extend(r.neighbors)
                    m[1].serials.extend(s_ for s_ in info.serials if s_ not in m[1].serials)
                    m[1].ips.extend(ip for ip in info.ips if ip not in m[1].ips)
                    m[1].macs.extend(mac for mac in info.macs if mac not in m[1].macs)
                    if m[1].lags is None or not m[1].lags.lags:
                        m[1].lags = info.lags
            node["sources"].append(info.source)
            continue
        node = {"id": f"d{len(nodes)}", "label": info.host, "kind": "managed",
                "role": TOPO_ROLE_OF_TYPE.get(info.dev_type, "switch"), "sources": [info.source]}
        nodes.append(node)
        # 複製可變欄位：同一批解析結果會重複使用（快取），合併第二份 Log 時不可改到原資料
        info = TopoInfo(**{**vars(info), "serials": list(info.serials), "ips": list(info.ips), "macs": list(info.macs)})
        managed.append((node, info, list(r.neighbors)))
        if info.host != "Unknown":
            by_name.setdefault(info.host.lower(), node)
            by_host.add(info.host, node)
        for s_ in own:
            by_serial.setdefault(s_.lower(), node)

    by_ip: Dict[str, Dict] = {}
    by_mac: Dict[str, Dict] = {}
    for node, info, _ in managed:
        for ip in info.ips:
            by_ip.setdefault(ip, node)
        for mac in info.macs:
            by_mac.setdefault(mac, node)
        d = info.lags
        node["info"] = [["型號", "、".join(info.models) or "N/A"], ["序號", "、".join(info.serials) or "N/A"],
                        ["版本", info.firmware or "N/A"], ["管理 IP", info.oob_ip or "N/A"],
                        ["類型", f"{info.dev_type}（{info.layout}）"], ["來源檔", "、".join(node["sources"])]]
        if d and d.kind:
            node["info"].insert(5, [d.kind, " · ".join(x for x in (f"Domain {d.domain}" if d.domain else "", d.role,
                                                                  d.peer_status, f"keepalive：{d.keepalive}" if d.keepalive else "") if x)])
        node["sub"] = info.models[0] if info.models else info.dev_type
        count = re.search(r"×(\d+)", info.layout)
        node["units"] = int(count.group(1)) if count else 1
        ha = info.ha
        node["ha"] = info.layout.startswith("HA") or ha.get("mode", "") not in ("", "standalone")
        if ha.get("mode") or ha.get("members"):
            who = "、".join(f"{m['role']} {m['name']}（{m['sn']}）" for m in ha["members"])
            node["info"].insert(5, ["HA", " · ".join(x for x in (ha["mode"].upper() if ha["mode"] != "standalone" else "Standalone（沒有 HA）",
                                                                who, f"健康狀態 {ha['health']}" if ha["health"] else "") if x)])
        elif info.dev_type == "FortiGate":
            node["info"].insert(5, ["HA", "Log 沒有 HA 資料（加收 get system ha status）"])

    def resolve(n: Neighbor) -> Optional[Dict]:
        hit = (by_host.get(n.name) or by_host.get(base_host(n.name))) if not is_mac_name(n.name) else None
        if hit is None:
            inner = re.findall(r"\(([^)]+)\)", n.device_id)
            hit = next((by_serial[x.lower()] for x in inner + [n.device_id] if x.lower() in by_serial), None)
        # 名稱是正常的 Hostname 卻對不到 → 視為未收 Log 的設備，不用 IP 硬配（避免 IP 重複 / 舊資料誤配）
        if hit is None and n.ip and _looks_like_id(n.name):
            hit = by_ip.get(n.ip)
        if hit is None and _looks_like_id(n.name):
            hit = by_mac.get(mac_key(n.chassis)) or (by_mac.get(mac_key(n.name)) if is_mac_name(n.name) else None)
        return hit

    ext = _Externals()
    edges: Dict[frozenset, Dict] = {}
    has_nbr = {node["id"]: bool(nbrs) for node, _info, nbrs in managed}
    for node, info, nbrs in managed:
        for n in nbrs:
            peer = resolve(n)
            if peer is node:
                continue
            standby = peer is not None and base_host(n.name) != n.name      # HA SSO 備機送的 CDP / LLDP
            if peer is None:
                peer = ext.get(n)
                peer["seen"].append((node["id"], f"{info.host} {_port_label(n.local)}"))
                if peer["role"] not in TOPO_INFRA_ROLES:
                    continue                                   # AP / 電話 / 終端 / 只有 MAC：不畫線，收在交換器上
            ka, kb = _port_key(n.local), _port_key(n.port)
            k = frozenset(((node["id"], ka), (peer["id"], kb)))
            e = edges.get(k)
            if e is None:
                e = edges[k] = {"nodata": False, "standby": standby, "a": node["id"], "b": peer["id"], "ka": ka, "kb": kb, "pa": _port_label(n.local),
                                "pb": _port_label(n.port), "protos": [], "by": set(), "cdp": {},
                                "mgmt": _is_mgmt_port(ka, node) or _is_mgmt_port(kb, peer)}
            e["by"].add(node["id"])
            for proto in n.proto.split(" + "):
                if proto not in e["protos"]:
                    e["protos"].append(proto)
            if "CDP" in n.proto:
                e["cdp"][node["id"]] = (n.native_vlan, n.duplex)    # node 看到的「對端」宣告值

    # 鄰居關係檢查：notes = 需注意（Native VLAN / Duplex / Port-channel）；info = 說明（只有一端回報的原因）
    managed_ids = {node["id"] for node, _i, _n in managed}
    infra = nodes + [x for x in ext.items if x["role"] in TOPO_INFRA_ROLES]
    labels = {n["id"]: n["label"] for n in infra}
    protos_of = {node["id"]: {p_ for nb in nbrs for p_ in nb.proto.split(" + ")} for node, _i, nbrs in managed}
    lag_known = {node["id"]: bool(info.lags and info.lags.known) for node, info, _ in managed}
    port_lag = {node["id"]: info.lags.of_port() if info.lags else {} for node, info, _ in managed}
    lag_peers: Dict[Tuple[str, str], set] = {}
    for e in edges.values():
        notes, info_ = [], []
        both_managed = e["a"] in managed_ids and e["b"] in managed_ids
        e["both"] = len(e["by"]) == 2 or not both_managed
        if both_managed and len(e["by"]) == 1:
            other = e["b"] if e["a"] in e["by"] else e["a"]
            missing = [p_ for p_ in e["protos"] if p_ not in protos_of.get(other, set())]
            if e["standby"]:
                e["nodata"] = True
                info_.append(f"接到 {labels[other]} 的備機（-stby）；主機的 Log 只看得到主機自己的鄰居")
            elif not has_nbr.get(other):
                e["nodata"] = True                              # 對端的 Log 本來就沒有鄰居資料：不是連線異常，照常畫實線
                info_.append(f"{labels[other]} 的 Log 沒有 CDP / LLDP 鄰居資料，只有一端回報")
            elif missing:
                cmd = "show lldp neighbors detail" if "LLDP" in missing else "show cdp neighbors detail"
                info_.append(f"{labels[other]} 的 Log 沒有 {' / '.join(missing)} 鄰居資料（非 Cisco 設備只送 LLDP），"
                             f"加收 {cmd} 即可兩端都看到")
            else:
                info_.append("只有一端看到對方：另一端的這個 port 可能關閉 CDP / LLDP")
        if len(e["cdp"]) == 2:
            (va, da), (vb, db) = e["cdp"][e["a"]], e["cdp"][e["b"]]   # a 看到 b 的宣告值、b 看到 a 的宣告值
            if va and vb and va != vb:
                notes.append(f"Native VLAN 不一致：{labels[e['a']]} {e['pa']} 端 {vb}、{labels[e['b']]} {e['pb']} 端 {va}")
            if da and db and da.lower() != db.lower():
                notes.append(f"Duplex 不一致：{labels[e['a']]} {e['pa']} 端 {db}、{labels[e['b']]} {e['pb']} 端 {da}")
        for side, key, port in (("a", "ka", "pa"), ("b", "kb", "pb")):
            lag = e["l" + side] = port_lag.get(e[side], {}).get(e[key])
            if lag is None:
                continue
            lag_peers.setdefault((e[side], lag.name), set()).add(e["b" if side == "a" else "a"])
            flag = lag.members.get(e[key], "")
            if flag in PO_FLAG_BAD:
                notes.append(f"{labels[e[side]]} {e[port]} 沒有綁進 {lag.name}（{flag} = {PO_FLAG_BAD[flag]}）")
            if lag.vpc_state == "down":
                notes.append(f"{labels[e[side]]} vPC {lag.vpc}（{lag.name}）狀態為 down")
        if both_managed and not e["mgmt"] and bool(e["la"]) != bool(e["lb"]) and lag_known[e["a"]] and lag_known[e["b"]]:
            has, no, port, lag = ("a", "b", "pb", e["la"]) if e["la"] else ("b", "a", "pa", e["lb"])
            notes.append(f"只有一端設 Port-channel：{labels[e[has]]} 是 {lag.name}，{labels[e[no]]} {e[port]} 不在 Port-channel 裡")
        e["notes"], e["info"] = notes, info_

    pairs = _find_pairs(managed, list(edges.values()), by_ip)
    notices = _vpc_notices(managed, pairs)
    ha_pairs, ha_notes = _find_ha(managed, infra, by_host, ext, {x for p in pairs for x in (p["a"], p["b"])})
    pairs += [{"id": f"p{len(pairs) + i}", **p} for i, p in enumerate(ha_pairs)]
    notices += ha_notes

    # 同一對設備的線合成一條 link；裡面依 Port-channel 分組成 bundles。管理線（mgmt0）另成一條，不和業務線混在一起
    links: Dict[Tuple, Dict] = {}
    firewalls = {n["id"] for n in infra if n["role"] == "firewall"}
    vpc_of = {x: p for p in pairs if p["kind"] != "HA" for x in (p["a"], p["b"])}
    ka_port = {node["id"]: info.lags.ka_port for node, info, _ in managed if info.lags and info.lags.ka_port}
    for e in edges.values():
        k = (frozenset((e["a"], e["b"])), e["mgmt"])
        link = links.get(k)
        if link is None:
            link = links[k] = {"id": f"l{len(links)}", "a": e["a"], "b": e["b"], "mgmt": e["mgmt"], "ports": [], "bundles": [],
                               "lag_known": lag_known.get(e["a"], False) or lag_known.get(e["b"], False)}
        ka = False
        if vpc_of.get(e["a"]) is not None and vpc_of.get(e["a"]) is vpc_of.get(e["b"]):      # vPC 兩台之間：分出 keepalive
            ka = any(ka_port.get(e[x]) and ka_port[e[x]] in (e[k], e["l" + x].name.lower() if e["l" + x] else "") for x, k in (("a", "ka"), ("b", "kb")))
            if ka:
                e["info"].append(f"{e['pa']} ↔ {e['pb']} 是 vPC peer-keepalive（只送心跳，不走資料），本來就不在 peer-link 裡")
            elif not e["la"] and not e["lb"] and not e["mgmt"] and lag_known.get(e["a"]) and lag_known.get(e["b"]):
                e["info"].append(f"{e['pa']} ↔ {e['pb']} 沒有綁進 peer-link：兩台 vPC 之間另外拉的線多半是 peer-keepalive 或三層互連，"
                                 "加收 show vpc peer-keepalive 可確認")
        flip = link["a"] != e["a"]
        la, lb = (e["lb"], e["la"]) if flip else (e["la"], e["lb"])
        link["ports"].append({"a": e["pb"] if flip else e["pa"], "b": e["pa"] if flip else e["pb"],
                              "pa": la.name if la else "", "pb": lb.name if lb else "",
                              "proto": " / ".join(e["protos"]), "both": e["both"], "nodata": e["nodata"], "ka": ka, "notes": e["notes"], "info": e["info"]})
        if la is None and lb is None:
            link["bundles"].append({"a": "", "b": "", "n": 1, "proto": "", "vpc": "", "mlag": False, "peer_link": False})
            continue
        # 同一條 Po：只有一端有 Port-channel 資料時，以有資料的那端為準
        b = next((x for x in link["bundles"] if (la and x["a"] == la.name) or (lb and x["b"] == lb.name)), None)
        if b is None:
            b = {"a": "", "b": "", "n": 0, "proto": "", "vpc": "", "mlag": False, "peer_link": False}
            link["bundles"].append(b)
        b["a"], b["b"], b["n"] = b["a"] or (la.name if la else ""), b["b"] or (lb.name if lb else ""), b["n"] + 1
        b["proto"] = b["proto"] or (la.proto if la else "") or (lb.proto if lb else "")
        b["vpc"] = b["vpc"] or (la.vpc if la else "") or (lb.vpc if lb else "")
        b["peer_link"] = b["peer_link"] or bool((la and la.peer_link) or (lb and lb.peer_link))
        # 同一個 Po 接到兩台不同交換器 → 對端是 vPC / VSX / MLAG（對端沒 Log 也看得出來）；接到 HA 兩台防火牆的不是
        b["mlag"] = b["mlag"] or any(lag and len(lag_peers[(nid, lag.name)] - firewalls) > 1 for nid, lag in ((link["a"], la), (link["b"], lb)))
    link_list = list(links.values())
    infer_tiers(infra, link_list, pairs)

    # AP / 電話 / 終端 / 只有 MAC → 依「接在哪幾台」與類型收合
    ends: Dict[Tuple, Dict] = {}
    for x in ext.items:
        if x["role"] in TOPO_INFRA_ROLES:
            continue
        parents = tuple(sorted({nid for nid, _ in x["seen"]}, key=natural_key))
        g = ends.setdefault((parents, x["role"]), {"cat": x["role"], "parents": list(parents), "members": []})
        g["members"].append({"name": x["label"], "platform": x["platform"], "ip": x["ids"]["ip"], "mac": x["info"][2][1].replace("N/A", ""),
                             "port": "、".join(s for _, s in x["seen"])})
    for g in ends.values():
        g["members"].sort(key=lambda m: natural_key(m["port"]))
    end_list = sorted(ends.values(), key=lambda g: (TOPO_END_ORDER.index(g["cat"]), natural_key(g["parents"][0])))
    for x in ext.items:
        x["info"].append(["發現於", "、".join(s for _, s in x["seen"])])
        for k in ("seen", "ids", "platform"):
            x.pop(k)
    for node in nodes:
        node.pop("sources", None)
    count = lambda *cats: sum(len(g["members"]) for g in end_list if g["cat"] in cats)
    return {"nodes": infra, "links": link_list, "pairs": pairs, "ends": end_list, "notices": notices,
            "stats": {"managed": len(nodes), "external": len(infra) - len(nodes),
                      "grouped": count("ap", "phone", "host", "other"), "unidentified": count("mac"),
                      "links": sum(len(ln["ports"]) for ln in link_list if not ln["mgmt"]),
                      "mgmt": sum(len(ln["ports"]) for ln in link_list if ln["mgmt"]),
                      "lags": sum(1 for ln in link_list for b in ln["bundles"] if b["a"] or b["b"]),
                      "pairs": sum(1 for p in pairs if p["kind"] != "HA"), "ha": len(ha_pairs),
                      "warn": sum(1 for ln in link_list for p in ln["ports"] if p["notes"])},
            # 沒有對應指令的平台（FortiGate）只要對端交換器有看到它就不用提醒
            "no_neighbor": [node["label"] for node, info, nbrs in managed if not nbrs and (
                info.dev_type in TOPO_NEIGHBOR_CMDS or not any(node["id"] in (ln["a"], ln["b"]) for ln in link_list))],
            "no_lag": [node["label"] for node, info, _ in managed
                       if node["role"] == "switch" and not (info.lags and info.lags.known)]}


def topology_log_lines(topo: Dict) -> List[str]:
    """拓樸解析的執行 Log：台數、連線數、提醒，以及哪些設備少收了指令。"""
    st = topo["stats"]
    lines = [f"拓樸解析完成：{st['managed']} 台有 Log 的設備、{st['external']} 台未收 Log 的網路設備、"
             f"{st['links']} 條設備間連線（Port-channel {st['lags']} 組、vPC / VSX {st['pairs']} 對）"]
    lines.append(f"  收在交換器上：{st['grouped']} 個 AP / 電話 / 終端；另有 {st['unidentified']} 個鄰居只有 MAC、"
                 "無法識別，圖上預設不顯示" + (f"；{st['mgmt']} 條帶外管理線（mgmt0）預設不顯示" if st["mgmt"] else ""))
    if st["warn"]:
        lines.append(f"  注意：{st['warn']} 條連線需注意（Native VLAN / Duplex 不一致、Port-channel 成員沒有綁定）")
    lines += [f"  提醒：{x['text']}" for x in topo["notices"]]
    if topo["no_neighbor"]:
        lines.append(f"  沒有 CDP / LLDP 鄰居資料：{'、'.join(topo['no_neighbor'])}"
                     "（Log 請加收 show cdp neighbors detail / show lldp neighbors detail）")
    if topo["no_lag"]:
        lines.append(f"  沒有 Port-channel 資料：{'、'.join(topo['no_lag'])}"
                     "（Log 請加收 show etherchannel summary；NX-OS：show port-channel summary、show vpc）")
    return lines


def analyze_topology(folder: str, log: Callable[[str], None] = print,
                     progress: Optional[Callable[[int, int], None]] = None) -> Dict:
    """分析資料夾並回傳拓樸資料（GUI / CLI / 網頁版共用）。"""
    _, _, results = analyze_folder(folder, log=log, progress=progress)
    topo = build_topology(results)
    for line in topology_log_lines(topo):
        log(line)
    return topo


def default_topology_name() -> str:
    return f"拓樸圖_{datetime.now():%Y%m%d}.html"


def fill_page(page: str, title: str, data: Dict) -> str:
    """把標題、版本與資料（JSON）填進內嵌頁面；資料裡的 </ 與特殊換行要跳脫，否則會提早結束 <script>。"""
    text = json.dumps(data, ensure_ascii=False).replace("</", "<\\/").replace("\u2028", "\\u2028") \
        .replace("\u2029", "\\u2029")
    return (page.replace("__TITLE__", html_escape(title)).replace("__VERSION__", APP_VERSION).replace("__DATA__", text))


def topology_html(topo: Dict, title: str = "") -> str:
    """拓樸資料 → 單一 HTML（不連外、不需安裝；雙擊即可用瀏覽器開啟）。"""
    return fill_page(TOPOLOGY_HTML, title or f"網路拓樸圖 {datetime.now():%Y-%m-%d}", topo)


def write_topology_html(path: str, topo: Dict, title: str = ""):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(topology_html(topo, title))


# 拓樸圖頁面（單一 HTML，不連外）：資料以 JSON 放在 <script type="application/json">，由頁面內的 JS 排版與互動
TOPOLOGY_HTML = r"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="generator" content="Network Analysis Tool __VERSION__">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
  :root { --bg:#f4f6fa; --panel:#ffffff; --ink:#1b2333; --muted:#5d687c; --line:#d2d9e4; --band:#eaeff6;
          --accent:#2563c9; --hl:#e8890c; --shadow:0 6px 24px rgba(16,24,40,.12);
          --firewall:#d9480f; --router:#7048e8; --wan:#96700b; --core:#4338ca; --dist:#1f6fd0; --access:#46708a;
          --wlc:#0b7a6b; --ap:#2b8a3e; --phone:#c2670a; --host:#6c757d; --other:#8b7355; --mac:#8c95a5;
          --single:#8793a8; --lag:#1f6fd0; --vpc:#9333c9; --warn:#e03e1a; --device:#5f6b7a; --note:#fff3c4; --note-line:#b98900; color-scheme: light; }
  [data-theme="dark"] { --bg:#10141b; --panel:#1a202a; --ink:#e6e9ef; --muted:#9aa5b8; --line:#364052; --band:#161c26;
          --accent:#74abff; --hl:#ffd43b; --shadow:0 6px 24px rgba(0,0,0,.45);
          --firewall:#ff8a5b; --router:#b197fc; --wan:#e0b84c; --core:#a5a2ff; --dist:#6ea8fe; --access:#8fb8cf;
          --wlc:#4fd1bd; --ap:#69db7c; --phone:#ffb366; --host:#adb5bd; --other:#cdb591; --mac:#8590a3;
          --single:#66748a; --lag:#5b9bff; --vpc:#cf8dfb; --warn:#ff7a55; --device:#b4bfcc; --note:#3d3413; --note-line:#e3bd4d; color-scheme: dark; }
  * { box-sizing: border-box; }
  html, body { margin: 0; height: 100%; background: var(--bg); color: var(--ink);
               font: 14px/1.5 "Segoe UI", "Microsoft JhengHei", "PingFang TC", "Noto Sans TC", "Noto Sans CJK TC", system-ui, sans-serif; }
  body { display: flex; flex-direction: column; overflow: hidden; }
  header { flex: none; background: var(--panel); border-bottom: 1px solid var(--line); padding: 7px 12px; display: flex; flex-wrap: wrap;
           gap: 6px 14px; align-items: center; }
  header b.title { font-size: 16px; white-space: nowrap; }
  #stats { color: var(--muted); font-size: 13px; flex: 1 1 260px; min-width: 0; }
  .tools { display: inline-flex; border: 1px solid var(--line); border-radius: 8px; overflow: hidden; }
  .tools button { border: 0; border-right: 1px solid var(--line); background: transparent; color: var(--ink); font: inherit; font-size: 13px;
                  padding: 5px 11px; cursor: pointer; white-space: nowrap; }
  .tools button:last-child { border-right: 0; }
  .tools button:hover:not(:disabled) { color: var(--accent); background: var(--band); }
  .tools button:disabled { opacity: .4; cursor: default; }
  input[type=search] { width: 190px; padding: 5px 10px; border-radius: 8px; border: 1px solid var(--line);
                       background: var(--bg); color: var(--ink); font: inherit; font-size: 13px; }
  [hidden] { display: none !important; }
  #edit-bar { flex: none; display: flex; flex-wrap: wrap; gap: 6px 12px; align-items: center; padding: 6px 12px; background: var(--accent); color: var(--panel); font-size: 13px; font-weight: 600; }
  #edit-bar button { font: inherit; border: 1.5px solid currentColor; border-radius: 8px; background: none; color: inherit; padding: 3px 11px; cursor: pointer; }
  #edit-bar button:hover, #edit-bar button[aria-pressed="true"] { background: var(--panel); color: var(--accent); }
  #edit-tip { flex: 1 1 260px; }
  .tools button.on { background: var(--accent); color: var(--panel); }
  main { flex: 1; min-height: 0; display: flex; }
  #side { flex: none; width: 252px; overflow: auto; background: var(--panel); border-right: 1px solid var(--line); }
  #side.hide { display: none; }
  .sec { padding: 9px 10px 10px; border-bottom: 1px solid var(--line); }
  .sec h2 { margin: 0 0 5px; font-size: 13px; font-weight: 700; display: flex; align-items: baseline; gap: 6px; }
  .sec h2 small { font-weight: 400; font-size: 11.5px; color: var(--muted); flex: 1; }
  .sec h2 button { border: 0; background: none; color: var(--accent); font: inherit; font-size: 11.5px; font-weight: 400; cursor: pointer; padding: 0 2px; }
  .lay { display: grid; gap: 2px; }
  .lay button { display: grid; grid-template-columns: 34px 1fr; gap: 9px; align-items: center; border: 1px solid transparent; border-radius: 7px; background: none;
                color: var(--ink); font: inherit; font-size: 13px; text-align: left; padding: 3px 6px; cursor: pointer; }
  .lay button svg { width: 34px; height: 24px; display: block; stroke: var(--muted); fill: none; stroke-width: 1.4; }
  .lay button:hover { background: var(--band); }
  .lay button[aria-pressed="true"] { background: var(--accent); color: var(--panel); font-weight: 600; }
  .lay button[aria-pressed="true"] svg { stroke: var(--panel); }
  .tg { display: grid; grid-template-columns: 11px 1fr auto 26px; gap: 8px; align-items: center; width: 100%; border: 0; background: none; border-radius: 6px;
        color: var(--ink); font: inherit; font-size: 13px; text-align: left; padding: 3px 6px; cursor: pointer; }
  .tg:hover { background: var(--band); }
  .tg i { width: 11px; height: 11px; border-radius: 3px; background: var(--c, var(--muted)); }
  .tg span { white-space: nowrap; }
  .tg small, .lay small { color: var(--muted); font-size: 11px; margin-left: 5px; } .lay [aria-pressed="true"] small { color: inherit; }
  .tg .n { color: var(--muted); font-variant-numeric: tabular-nums; }
  .tg .sw { width: 26px; height: 14px; border-radius: 7px; background: var(--line); position: relative; }
  .tg .sw::after { content: ""; position: absolute; top: 2px; left: 2px; width: 10px; height: 10px; border-radius: 50%; background: var(--panel); }
  .tg[aria-pressed="true"] .sw { background: var(--accent); } .tg[aria-pressed="true"] .sw::after { left: 14px; }
  .tg[aria-pressed="false"] { color: var(--muted); } .tg[aria-pressed="false"] i { opacity: .35; }
  .al { display: grid; grid-template-columns: 9px 1fr; gap: 8px; align-items: start; width: 100%; border: 0; background: none; border-radius: 6px; color: var(--ink);
        font: inherit; font-size: 12.5px; line-height: 1.4; text-align: left; padding: 4px 6px; cursor: pointer; }
  .al:hover { background: var(--band); } .al i { width: 9px; height: 9px; border-radius: 50%; background: var(--hl); margin-top: 4px; }
  .al.bad i { background: var(--warn); }
  .seg { display: inline-flex; border: 1px solid var(--line); border-radius: 9px; overflow: hidden; }
  .seg button { border: 0; border-right: 1px solid var(--line); background: transparent; color: var(--ink); font: inherit;
                font-size: 13px; padding: 5px 12px; cursor: pointer; white-space: nowrap; }
  .seg button:last-child { border-right: 0; }
  .seg button[aria-pressed="true"] { background: var(--accent); color: var(--panel); font-weight: 600; }
  .lbl { font-size: 12px; color: var(--muted); white-space: nowrap; }
  button.btn { padding: 5px 11px; border-radius: 8px; border: 1px solid var(--line); background: var(--panel);
               color: var(--ink); font: inherit; font-size: 13px; cursor: pointer; white-space: nowrap; }
  button.btn:hover, .seg button:hover:not([aria-pressed="true"]) { color: var(--accent); }
  button:focus-visible, input:focus-visible { outline: 2px solid var(--accent); outline-offset: 1px; }
  button.btn.on { background: var(--accent); color: var(--panel); border-color: var(--accent); font-weight: 600; } button.btn.on:hover { color: var(--panel); }
  #float .btn { box-shadow: var(--shadow); }
  #float { position: absolute; left: 10px; top: 10px; z-index: 3; display: flex; gap: 6px; }
  #stage { position: relative; flex: 1; min-width: 0; min-height: 0; overflow: hidden; }
  #svg { width: 100%; height: 100%; display: block; cursor: grab; touch-action: none; user-select: none; }
  #svg.panning { cursor: grabbing; } #svg.placing, #svg.placing .s-node, #svg.placing .s-hit { cursor: crosshair; }
  .s-band { fill: var(--band); }
  .s-lane { fill: var(--c); fill-opacity: .16; } .s-lanebar { fill: var(--c); }
  .s-zone { fill: var(--c); fill-opacity: .05; stroke: var(--c); stroke-opacity: .55; stroke-width: 1.4; }
  .s-tab { fill: var(--c); } .s-tabtext { font-size: 13px; font-weight: 700; fill: var(--panel); }
  .s-bandname { font-size: 17px; font-weight: 700; fill: var(--ink); }
  .s-bandsub { font-size: 14px; fill: var(--muted); }
  .s-frame { fill: none; stroke: var(--line); stroke-width: 1.5; }
  .s-frame.fill { fill: var(--band); }
  .s-frame.vpc { stroke: var(--vpc); stroke-dasharray: 6 4; }
  .s-frame.ha { stroke: var(--firewall); stroke-dasharray: 6 4; } .s-frame.guess { stroke: var(--muted); stroke-dasharray: 2 4; }
  .s-w.ha { stroke: var(--firewall); stroke-width: 4; }
  .s-frametext { font-size: 13px; font-weight: 600; fill: var(--muted); paint-order: stroke; stroke: var(--bg); stroke-width: 5px; stroke-linejoin: round; }
  .s-frametext.inband { stroke: var(--band); }
  .s-frametext.vpc { fill: var(--vpc); } .s-frametext.ha { fill: var(--firewall); }
  .s-w { fill: none; stroke: var(--single); stroke-width: 1.6; }
  .s-w.lag { stroke: var(--lag); stroke-width: 3; }
  .s-w.vpc { stroke: var(--vpc); stroke-width: 3; }
  .s-w.peer { stroke: var(--vpc); stroke-width: 5; }
  .s-w.thin { stroke-width: 1.4; }
  .s-w.mgmt { stroke: var(--wlc); stroke-width: 1.3; stroke-dasharray: 2 4; }
  .s-w.warn { stroke: var(--warn); }
  .s-w.oneside { stroke-dasharray: 7 5; }
  .s-w.manual, .s-node.manual .s-card { stroke-dasharray: 14 4 3 4; }
  .s-hit { fill: none; stroke: transparent; stroke-width: 13; cursor: pointer; }
  .s-w.ka { stroke: var(--vpc); stroke-width: 1.6; stroke-dasharray: 5 4; }
  .s-ring { fill: none; stroke: var(--lag); stroke-width: 2.4; }
  .s-ring.vpc { stroke: var(--vpc); }
  .s-t { font-size: 12.5px; fill: var(--muted); paint-order: stroke; stroke: var(--bg); stroke-width: 4px; stroke-linejoin: round; pointer-events: none; }
  .s-t.mark { font-size: 14px; font-weight: 700; } .s-t.lag { fill: var(--lag); } .s-t.vpc { fill: var(--vpc); } .s-t.warn { fill: var(--warn); }
  .s-t.ha { fill: var(--firewall); }
  .s-t.inband { stroke: var(--band); }
  .s-node { cursor: pointer; }
  .s-card { fill: var(--panel); stroke: var(--c); stroke-width: 1.6; }
  .s-back { fill: var(--panel); stroke: var(--c); stroke-width: 1.2; }
  .s-node.external .s-card { stroke-dasharray: 5 4; }
  .s-name { font-size: 14px; font-weight: 600; fill: var(--ink); }
  .s-sub { font-size: 11.5px; fill: var(--muted); }
  .s-sub.lag { fill: var(--lag); } .s-sub.vpc { fill: var(--vpc); } .s-sub.warn { fill: var(--warn); font-weight: 600; }
  .s-icon { fill: none; stroke: var(--c); stroke-width: 1.8; stroke-linecap: round; stroke-linejoin: round; }
  .s-badge { fill: var(--c); } .s-badgetext { font-size: 10px; font-weight: 700; fill: var(--panel); }
  .s-pill { font-size: 11.5px; font-weight: 600; fill: var(--c); }
  .s-node.sel .s-card { stroke: var(--hl); stroke-width: 3; }
  .s-node.match .s-card, .s-node.pick .s-card { stroke: var(--hl); stroke-width: 3; }
  .s-note { fill: var(--note); stroke: var(--note-line); stroke-width: 1.2; }
  .s-notetext { font-size: 13px; fill: var(--ink); }
  .s-noteline { fill: none; stroke: var(--note-line); stroke-width: 1.4; stroke-dasharray: 3 3; }
  .editing .s-noteg { cursor: move; }
  .s-dim { opacity: .2; } .s-t.s-dim { opacity: 0; }
  .hot .s-w, .s-ring.hot { stroke: var(--hl); } .s-t.hot { fill: var(--ink); font-weight: 600; }
  .s-hlring { fill: none; stroke: var(--hl); stroke-width: 2.8; pointer-events: none; }
  .s-hl { fill: none; stroke: var(--hl); stroke-width: 2.6; pointer-events: none; }
  .s-hltext { font-size: 13px; font-weight: 600; fill: var(--ink); paint-order: stroke; stroke: var(--bg); stroke-width: 5px; stroke-linejoin: round; pointer-events: none; }
  #panel { position: absolute; top: 10px; right: 12px; width: 294px; max-width: calc(100% - 24px); max-height: calc(100% - 20px);
           overflow: auto; background: var(--panel); border: 1px solid var(--line); border-radius: 12px; box-shadow: var(--shadow);
           padding: 12px 14px 14px; display: none; z-index: 4; }
  #panel.show { display: block; }
  #panel.wide { width: 720px; }
  #panel h3 { margin: 0 24px 2px 0; font-size: 15.5px; overflow-wrap: anywhere; }
  #panel .kind { color: var(--muted); font-size: 12px; margin-bottom: 8px; }
  #panel .close { position: absolute; top: 8px; right: 8px; border: 0; background: transparent; color: var(--muted);
                  font-size: 18px; cursor: pointer; line-height: 1; }
  #panel table { width: 100%; border-collapse: collapse; font-size: 12.5px; margin: 4px 0 10px; }
  #panel th, #panel td { text-align: left; padding: 4px 5px 4px 0; border-bottom: 1px solid var(--line); vertical-align: top; overflow-wrap: anywhere; }
  #panel td small { display: block; color: var(--muted); font-size: 11.5px; }
  #panel td:first-child { white-space: nowrap; } #panel.wide td:first-child { white-space: normal; }
  #panel th { color: var(--muted); font-weight: 500; white-space: nowrap; }
  #panel h4 { margin: 10px 0 2px; font-size: 13px; color: var(--muted); }
  #panel .note { color: var(--warn); font-size: 12px; } #panel .info { color: var(--muted); font-size: 12px; }
  #panel .text { font-size: 13px; margin: 4px 0 8px; }
  #panel .actions { display: flex; gap: 6px; flex-wrap: wrap; margin: 6px 0; align-items: center; }
  #panel .form { display: grid; grid-template-columns: auto 1fr; gap: 6px 9px; align-items: center; margin: 6px 0 10px; font-size: 12.5px; }
  #panel .form b { grid-column: 1 / -1; margin-top: 4px; overflow-wrap: anywhere; }
  #panel .form input, #panel .form select, #panel .form textarea { width: 100%; min-width: 0; font: inherit; font-size: 13px; color: var(--ink); background: var(--bg); border: 1px solid var(--line); border-radius: 7px; padding: 4px 8px; }
  #panel .form textarea { grid-column: 1 / -1; min-height: 92px; resize: vertical; }
  button.btn.del { color: var(--warn); }
  #panel a.go { color: var(--accent); cursor: pointer; text-decoration: underline; }
  #legend { flex: none; display: flex; flex-wrap: wrap; gap: 2px 16px; padding: 5px 14px; font-size: 12px; color: var(--muted);
            background: var(--panel); border-top: 1px solid var(--line); align-items: center; }
  #legend span { display: inline-flex; align-items: center; gap: 6px; }
  #legend svg { display: block; flex: none; }
  .empty { position: absolute; inset: 0; pointer-events: none; display: none; align-items: center; justify-content: center; color: var(--muted); text-align: center; padding: 20px; }
  @media (max-width: 760px) { #panel { top: auto; bottom: 8px; max-height: 60%; } input[type=search] { width: 150px; } #legend { display: none; } main { position: relative; } #side { position: absolute; inset: 0 auto 0 0; z-index: 5; box-shadow: var(--shadow); } }
</style>
</head>
<body>
<header>
  <button type="button" class="btn" id="side-btn" title="開 / 關左側設定" aria-label="開 / 關左側設定">☰</button><b class="title">__TITLE__</b><span id="stats"></span>
  <input type="search" id="q" placeholder="搜尋名稱 / IP / 序號 / MAC" aria-label="搜尋設備">
  <div class="tools" role="group" aria-label="復原"><button type="button" id="undo" title="復原上一個動作，畫面縮放不變（Ctrl+Z）" disabled>↶ 復原</button><button type="button" id="redo" title="重做（Ctrl+Y）" disabled>↷ 重做</button></div>
  <div class="tools" role="group" aria-label="檢視"><button type="button" id="fit" title="縮放到看得到整張圖">全部顯示</button><button type="button" id="relayout" title="清掉手動拖曳的位置與層級調整，畫面縮放不變">重新排列</button></div>
  <div class="tools" role="group" aria-label="輸出"><button type="button" id="edit-btn" aria-pressed="false" title="補上 Log 看不到的設備、連線與註解">編輯</button><button type="button" id="list-btn">清單</button><button type="button" id="svg-btn">匯出 SVG</button></div>
</header>
<div id="edit-bar" hidden>
  <button type="button" data-tool="link">拉線</button><button type="button" data-tool="ha" title="兩台設備互為 HA 備援（High Availability）">拉 HA 線</button><button type="button" data-tool="device">加設備</button><button type="button" data-tool="note">加註解</button>
  <span id="edit-tip" aria-live="polite"></span>
  <button type="button" id="import-btn" title="把以前存的拓樸圖 HTML 裡的位置、連線與註解，套到這次的圖上">套用舊圖的編輯</button><button type="button" id="save-btn">儲存 HTML</button>
  <input type="file" id="import-file" accept=".html,.htm" hidden>
</div>
<main>
  <nav id="side" aria-label="版面與顯示設定"></nav>
  <div id="stage">
    <svg id="svg" xmlns="http://www.w3.org/2000/svg" aria-label="網路拓樸圖"><g id="vp"></g></svg>
    <div id="float"></div>
    <div class="empty" id="empty">沒有可畫的設備：Log 需要有 show cdp neighbors detail / show lldp neighbors detail（AOS-CX：show lldp neighbor-info detail）。</div>
    <aside id="panel" aria-live="polite"></aside>
  </div>
</main>
<div id="legend"></div>
<script type="application/json" id="topo-data">__DATA__</script>
<script>
(() => {
  "use strict";
  const RAW = document.getElementById("topo-data").textContent, D = JSON.parse(RAW);
  const BLANK = document.documentElement.cloneNode(true);      // 還沒畫上內容的頁面：儲存 HTML 時換掉資料再存
  const NS = "http://www.w3.org/2000/svg";
  const CAT = { firewall: "防火牆", router: "路由器", wan: "邊界 / WAN 交換器", core: "核心 / Spine", dist: "匯聚 / Leaf", access: "存取交換器",
                wlc: "無線控制器", ap: "AP", phone: "IP 電話", device: "其他設備", host: "伺服器 / 終端", other: "其他", mac: "只有 MAC（無法識別）" };
  // 左側清單在中文後面加註的常用英文名稱
  const EN = { firewall: "Firewall", router: "Router", wan: "Edge", core: "Core", dist: "Distribution", access: "Access", wlc: "WLC", phone: "IP Phone", device: "Device", host: "Server / PC",
               tier: "3-Tier", logic: "Logical", block: "Block", tree: "Tree", radial: "Radial" };
  const PILL = { ap: "AP", phone: "電話", host: "終端", other: "其他", mac: "MAC" };
  const ENDS = ["ap", "phone", "host", "other", "mac"];
  const TIERS = ["edge", "core", "dist", "access"];
  const TIER = { edge: "邊界 / 服務", core: "核心 / Spine", dist: "匯聚 / Leaf", access: "存取 / Access" };
  const LAYOUTS = [
    ["tier", "三層式架構", "M13 2h8v4h-8zM5 10h8v4H5zM21 10h8v4h-8zM3 18h5v4H3zM11 18h5v4h-5zM19 18h5v4h-5zM27 18h5v4h-5zM17 6 9 10M17 6l8 4M9 14l-4 4M9 14l4 4M25 14l-4 4M25 14l4 4"],
    ["logic", "邏輯簡圖", "M11 2h12v5H11zM2 16h12v5H2zM20 16h12v5H20zM17 7 8 16M17 7l9 9"],
    ["block", "區塊圖", "M2 2h13v9H2zM19 2h13v9H19zM2 14h13v9H2zM19 14h13v9H19zM5 5h3M10 5h2M22 5h3M27 5h2M5 17h3M10 17h2M22 17h3M27 17h2"],
    ["tree", "左右樹狀", "M2 9h7v5H2zM14 3h7v4h-7zM14 16h7v4h-7zM9 11.5h2.5M11.5 5v13M11.5 5H14M11.5 18H14M21 5h3M21 18h3M26 3h6M26 7h6M26 16h6M26 20h6"],
    ["radial", "放射狀", "M14 10h6v4h-6zM17 10V3M17 14v7M14 12H5M20 12h9M14 10 8 5M20 10l6-5M14 14l-6 5M20 14l6 5"]];
  const TIERVAR = { edge: "wan", core: "core", dist: "dist", access: "access" };
  const GROUP = { fw: ["防火牆", "firewall"], wlc: ["無線控制器", "wlc"], wan: ["WAN 交換器", "wan"], remote: ["其他據點 / 電信", "router"] };
  const ICON = {
    firewall: "M3 5h14v10H3zM3 8.3h14M3 11.7h14M7 5v3.3M12 5v3.3M9.5 8.3v3.4M5 11.7V15M14.5 11.7V15",
    router: "M10 3.5a6.5 6.5 0 1 0 0 13a6.5 6.5 0 1 0 0-13M10 6v8M6 10h8M8.4 7.6 10 6l1.6 1.6M8.4 12.4 10 14l1.6-1.6",
    switch: "M2.5 6h15v8h-15zM5.5 9h7l-1.6-1.6M14.5 11h-7l1.6 1.6",
    device: "M4 3.5h12v5H4zM4 11.5h12v5H4zM6.5 6h1M6.5 14h1",
    wlc: "M3 11h14v5H3zM10 11V6M7 4.2a4.3 4.3 0 0 1 6 0M5.3 2.6a6.8 6.8 0 0 1 9.4 0M6 13.5h1M9 13.5h1",
  };
  const $ = (id) => document.getElementById(id);
  const svg = $("svg"), vp = $("vp"), panel = $("panel");
  const el = (tag, attrs, parent, text) => {
    const e = document.createElementNS(NS, tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    if (text != null) e.textContent = text;
    if (parent) parent.appendChild(e);
    return e;
  };
  const h = (tag, text, cls) => { const e = document.createElement(tag); if (text != null) e.textContent = text; if (cls) e.className = cls; return e; };
  const natural = new Intl.Collator("en", { numeric: true, sensitivity: "base" }).compare;
  const sum = (a, f) => a.reduce((s, x) => s + f(x), 0);
  const mctx = document.createElement("canvas").getContext("2d");
  const FONT = '"Segoe UI","Microsoft JhengHei","PingFang TC","Noto Sans TC","Noto Sans CJK TC",system-ui,sans-serif';
  const textW = (s, px, w = 400) => { mctx.font = `${w} ${px}px ${FONT}`; return mctx.measureText(s).width; };
  const clip = (s, max, px, w) => {
    s = String(s || "");
    if (textW(s, px, w) <= max) return s;
    while (s.length > 1 && textW(s + "…", px, w) > max) s = s.slice(0, -1);
    return s + "…";
  };

  // 主題：嵌在網頁版時跟著外層，單獨開啟時跟著系統設定
  function syncTheme() {
    let theme = "";
    try { theme = window.frameElement ? parent.document.documentElement.dataset.theme || "" : ""; } catch (e) { theme = ""; }
    if (!theme) theme = matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
    document.documentElement.dataset.theme = theme;
  }
  syncTheme();
  try {
    if (window.frameElement) new MutationObserver(syncTheme).observe(parent.document.documentElement, { attributes: true });
  } catch (e) { /* 跨來源時略過 */ }
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", syncTheme);

  // ── 資料與狀態 ──
  // nodes / links / pairs = Log 解析出來的 + 手動加上的（由 sync() 放進來）
  const nodes = D.nodes.slice(), byId = new Map(nodes.map((n) => [n.id, n])), links = D.links.slice(), pairs = D.pairs.slice(), mgmtN = sum(links.filter((l) => l.mgmt), (l) => l.ports.length);
  nodes.forEach((n) => { n.tier0 = n.raw = n.tier; });
  const cat = (n) => (n.role !== "switch" ? n.role : n.tier === "edge" ? "wan" : n.tier || "access");
  const S = { layout: "tier", off: new Set(ENDS), src: new Set(), cross: null, mgmt: false, focus: "", moves: {}, size: null };       // size：排版用的畫面大小，開始編輯後固定，換電腦開啟時手動擺的位置才不會跑掉
  const E = { nodes: [], links: [], notes: [] };    // 手動加上的內容；清單只整份換掉、不直接改，復原時才能放回舊的
  const lk = () => S.layout + (S.focus ? "@" + S.focus : "");              // 「只看這台」另外排版，拖曳的位置分開記
  const pinKey = (id) => lk() + "|" + id;
  const KEY = "nat-topology-view";                 // 只記版面與類別開關，不存任何設備資料
  try {
    const old = JSON.parse(localStorage.getItem(KEY) || "{}");
    if (LAYOUTS.some(([k]) => k === old.layout)) S.layout = old.layout;
    if (Array.isArray(old.off)) S.off = new Set(old.off.filter((c) => c in CAT));
  } catch (e) { /* 瀏覽器不允許儲存時用預設值 */ }
  const save = () => { try { localStorage.setItem(KEY, JSON.stringify({ layout: S.layout, off: [...S.off] })); } catch (e) { /* 略過 */ } };

  // ── 復原 / 重做：每個動作前先記下狀態；只拖曳設備時復原不動縮放，換版面 / 篩選則回到當時的畫面 ──
  const past = [], future = [];
  const tiers = () => nodes.filter((n) => n.tier !== n.tier0).map((n) => [n.id, n.tier]);
  const state = () => ({ layout: S.layout, off: [...S.off], src: [...S.src], cross: S.cross, mgmt: S.mgmt, focus: S.focus, moves: { ...S.moves }, size: S.size, tiers: tiers(), add: { ...E } });
  const snap = () => ({ ...state(), view: { ...view } });
  function load(x) {
    Object.assign(S, { layout: x.layout, off: new Set(x.off), src: new Set(x.src), cross: x.cross, mgmt: x.mgmt, focus: x.focus, moves: { ...x.moves }, size: x.size });
    Object.assign(E, x.add); sync();
    const t = new Map(x.tiers);
    nodes.forEach((n) => { n.tier = t.has(n.id) ? t.get(n.id) : n.tier0; });
  }
  const base = (x) => JSON.stringify([x.layout, x.off.filter((c) => !ENDS.includes(c)).sort(), x.src, x.focus, x.tiers]);
  function mark() { stopGlide(true); past.push(snap()); if (past.length > 200) past.shift(); future.length = 0; moved = ""; }
  function restore(from, to) {
    if (!from.length) return;
    stopGlide(true);
    const cur = snap(), x = from.pop();
    to.push(cur); moved = "";
    load(x);
    save(); draw(false);
    if (base(cur) !== base(x)) { Object.assign(view, x.view); applyView(); }      // 版面 / 篩選不同：回到當時的畫面；只是拖曳：縮放不動
    select(selected && selected.node && cardOf(selected.node.id) ? selected : null);
  }
  const histUI = () => { $("undo").disabled = !past.length; $("redo").disabled = !future.length; };
  // 先記下狀態再改；refit = 重新縮放到整張圖。拖曳過的位置一律保留，只有「重新排列」會清掉
  function change(fn, { refit = true } = {}) { mark(); fn(); save(); if (refit) select(null); redraw(refit); }
  let selected = null, query = "", scene = null;
  const view = { x: 0, y: 0, k: 1 };
  const other = (l, id) => (l.a === id ? l.b : l.a);
  const isLag = (b) => !!(b.a || b.b);
  const notesOf = (l) => l.ports.flatMap((p) => p.notes);
  const pairOf = (id) => pairs.find((p) => p.a === id || p.b === id);
  const isEdge = (id) => byId.get(id).tier === "edge";
  const joins = (x, a, b) => (x.a === a && x.b === b) || (x.a === b && x.b === a);       // x（連線或配對）接的是不是這兩台
  const isPeer = (l) => l.ha || (!l.manual && pairs.some((p) => joins(p, l.a, l.b)));

  function linkKind(ls) {                          // 一組連線的類型：vpc / lag / single
    const bs = ls.flatMap((l) => l.bundles);
    if (bs.some((b) => b.vpc || b.mlag)) return "vpc";
    return bs.length && bs.every(isLag) ? "lag" : "single";
  }
  const lineCls = (ls, extra = "") => {
    const ps = ls.flatMap((l) => l.ports);
    return ["s-w", linkKind(ls), extra, ps.some((p) => p.notes.length) ? "warn" : "", ps.every((p) => !p.both && !p.nodata) ? "oneside" : "", ls.length && ls.every((l) => l.manual) ? "manual" : ""].filter(Boolean).join(" ");
  };
  function linkText(l) {                           // 線上的文字：Po10 ⇄ Po1 LACP ×2
    if (l.ha) return [`HA${l.ports.length > 1 ? ` ×${l.ports.length}` : ""}`, l.text].filter(Boolean).join(" · ");
    const parts = l.bundles.filter(isLag).map((b) => {
      const po = b.a && b.b && b.a !== b.b ? `${b.a} ⇄ ${b.b}` : b.a || b.b;
      return `${b.vpc ? `vPC ${b.vpc} · ` : ""}${po}${b.proto ? " " + b.proto : ""}${b.n > 1 ? " ×" + b.n : ""}`;
    });
    const single = l.bundles.filter((b) => !isLag(b)).length;
    if (single > 1) parts.push(`${single} 條`);
    return [parts.join("、"), l.text].filter(Boolean).join(" · ");
  }
  function uplink(n, ls) {                         // 存取交換器卡片上的上行摘要
    const ports = sum(ls, (l) => l.ports.length), kind = linkKind(ls);
    const mine = ls.flatMap((l) => l.bundles.filter(isLag).map((b) => (l.a === n.id ? b.a : b.b))).filter(Boolean);
    const vpc = ls.flatMap((l) => l.bundles.map((b) => b.vpc)).find(Boolean);
    const po = [...new Set(mine)].join("/");
    const warn = ls.some((l) => notesOf(l).length);
    const text = kind === "vpc" ? [vpc ? `vPC ${vpc}` : "vPC", po].filter(Boolean).join(" · ") + ` ×${ports}`
      : kind === "lag" ? `${po || "Po"} ×${ports}` : ports > 1 ? `${ports} 條${ls.some((l) => l.lag_known) ? "（無 Po）" : ""}` : ls.length && ls[0].ports[0] ? "單線" : "";
    return { kind, text, warn, ports };
  }
  const endsOf = (ids) => {                        // 這幾台設備上（已開啟的）AP / 電話 / 終端 / MAC 數量
    const set = new Set(ids), out = {};
    for (const g of D.ends) if (!S.off.has(g.cat) && set.has(g.parents.find((p) => byId.has(p) && set.has(p)))) out[g.cat] = (out[g.cat] || 0) + g.members.length;
    return ENDS.filter((c) => out[c]).map((c) => [c, out[c]]);
  };

  // ── 目前顯示的設備 → 單位（vPC / HA 一對算一個）、存取交換器的上層、區塊 ──
  function model() {
    const f = S.focus, near = f ? new Set([f, ...links.filter((l) => l.a === f || l.b === f).map((l) => other(l, f)), ...pairs.filter((p) => p.a === f || p.b === f).map((p) => (p.a === f ? p.b : p.a))]) : null;
    const vis = nodes.filter((n) => n.id === f || ((!near || near.has(n.id)) && !S.off.has(cat(n)) && !S.src.has(n.kind)));
    const on = new Set(vis.map((n) => n.id));
    // 手動加上的設備、Log 裡沒有連線的設備，拖到想要的位置之後就不再參與排版：替它拉線時，其他設備不會跟著移動
    const floats = vis.filter((n) => (n.kind === "manual" || !n.raw) && S.moves[pinKey(n.id)]), isFloat = new Set(floats.map((n) => n.id));
    const every = links.filter((l) => on.has(l.a) && on.has(l.b) && !l.mgmt);     // 管理線不參與排版
    const L = every.filter((l) => !isFloat.has(l.a) && !isFloat.has(l.b)), floatLines = every.filter((l) => !L.includes(l));
    const mgmt = S.mgmt || f ? links.filter((l) => on.has(l.a) && on.has(l.b) && l.mgmt) : [];
    const adj = new Map(vis.map((n) => [n.id, []]));
    for (const l of L) { adj.get(l.a).push([l, byId.get(l.b)]); adj.get(l.b).push([l, byId.get(l.a)]); }
    const duos = pairs.filter((p) => on.has(p.a) && on.has(p.b) && !isFloat.has(p.a) && !isFloat.has(p.b) && byId.get(p.a).tier === byId.get(p.b).tier);
    const linked = new Set(every.flatMap((l) => [l.a, l.b]));
    for (const p of duos) if (linked.has(p.a) || linked.has(p.b)) { linked.add(p.a); linked.add(p.b); }      // 另一台沒有線也排在一起
    const lone = vis.filter((n) => !linked.has(n.id) && !isFloat.has(n.id)).sort((a, b) => natural(a.label, b.label));
    const live = vis.filter((n) => linked.has(n.id) && !isFloat.has(n.id));
    const isAcc = (id) => !["edge", "core", "dist"].includes(byId.get(id).tier);
    const units = new Map(), unitOf = new Map(), mate = new Map();
    for (const p of duos) {
      if (!linked.has(p.a)) continue;
      if (isAcc(p.a)) { mate.set(p.a, p); mate.set(p.b, p); continue; }        // 存取層的一對：在區塊裡排在一起
      const u = { id: p.id, nodes: [byId.get(p.a), byId.get(p.b)].sort((x, y) => natural(x.label, y.label)), pair: p, tier: byId.get(p.a).tier };
      units.set(u.id, u); unitOf.set(p.a, u); unitOf.set(p.b, u);
    }
    for (const n of live) if (!unitOf.has(n.id)) { const u = { id: n.id, nodes: [n], tier: n.tier || "access" }; units.set(u.id, u); unitOf.set(n.id, u); }

    const wired = (id) => adj.get(id).filter(([l]) => !l.manual);      // 手動加的連線一律單獨畫（才標得上說明），不併進存取區塊
    // 存取交換器：上層 = 最近的一層（匯聚 → 核心 → 邊界）；只接在另一台存取交換器後面 → 串接
    const used = new Set(), par = new Map(), subs = new Map();
    const acc = live.filter((n) => isAcc(n.id));
    const rank = { edge: 0, core: 1, dist: 2 };
    for (const n of acc) {
      const up = wired(n.id).filter(([, o]) => o.tier in rank);
      if (!up.length) continue;
      const best = Math.max(...up.map(([, o]) => rank[o.tier]));
      const near2 = up.filter(([, o]) => rank[o.tier] === best), ups = near2.some(([, o]) => o.role !== "wlc") ? near2.filter(([, o]) => o.role !== "wlc") : near2;
      par.set(n.id, [...new Set(ups.map(([, o]) => o.id))]); ups.forEach(([l]) => used.add(l.id));
    }
    const queue = acc.filter((n) => par.has(n.id)).map((n) => n.id);
    const seen = new Set(queue);
    const rest = acc.filter((n) => !seen.has(n.id)).sort((a, b) => adj.get(b.id).length - adj.get(a.id).length);
    const walk = () => {
      while (queue.length) {
        const id = queue.shift();
        for (const [l, o] of wired(id)) if (isAcc(o.id) && !seen.has(o.id)) {
          seen.add(o.id); used.add(l.id); (subs.get(id) || subs.set(id, []).get(id)).push(o); queue.push(o.id);
        }
      }
    };
    walk();
    for (const n of rest) if (!seen.has(n.id)) { seen.add(n.id); par.set(n.id, []); queue.push(n.id); walk(); }
    const blocks = new Map(), keyOf = new Map(), upOf = new Map();
    const tops = acc.filter((x) => par.has(x.id)).sort((a, b) => natural(a.label, b.label));
    for (const n of tops) {
      const ps = par.get(n.id).slice().sort((a, b) => natural(byId.get(a).label, byId.get(b).label));
      const ls = wired(n.id).filter(([, o]) => ps.includes(o.id)).map(([l]) => l);
      const up = uplink(n, ls), kind = up.kind === "single" && ps.length > 1 ? (ls.some((l) => l.lag_known) ? "dual" : "dual0") : up.kind;
      upOf.set(n.id, { ps, ls, up, kind }); keyOf.set(n.id, ps.join("|") + "#" + kind);
    }
    const together = (id) => { const p = mate.get(id); return p && keyOf.get(p.a) && keyOf.get(p.a) === keyOf.get(p.b) ? p : null; };
    for (const n of tops) {
      const { ps, ls, up, kind } = upOf.get(n.id), p = together(n.id), key = keyOf.get(n.id) + (p ? "#" + p.kind.slice(0, 2) : "");
      const b = blocks.get(key) || blocks.set(key, { id: "b" + blocks.size, parents: ps, kind, pairs: p ? (p.kind === "HA" ? "HA 設備" : "vPC 交換器") : "", items: [], cells: [] }).get(key);
      const push = (x, depth, xls, cell) => {
        const it = { n: x, depth, links: xls, up: depth ? uplink(x, xls) : up };
        b.items.push(it); cell.items.push(it);
        for (const c of (subs.get(x.id) || []).sort((q, r) => natural(q.label, r.label))) push(c, depth + 1, wired(c.id).filter(([, o]) => o.id === x.id).map(([l]) => l), cell);
      };
      const cell = (p && b.cells.find((c) => c.pair === p)) || b.cells[b.cells.push({ pair: p, items: [] }) - 1];
      push(n, 0, ls, cell);
      if (p) cell.items.sort((q, r) => q.depth - r.depth);
    }
    const order = { vpc: 0, lag: 1, dual: 2, dual0: 2, single: 3 };
    const blist = [...blocks.values()].sort((a, b) => !!b.pairs - !!a.pairs || order[a.kind] - order[b.kind] || b.items.length - a.items.length);

    // 匯聚群：共用下層區塊的匯聚設備排在一起
    const root = new Map([...units.keys()].map((k) => [k, k]));
    const find = (x) => { while (root.get(x) !== x) x = root.get(x); return x; };
    for (const b of blist) {
      const us = [...new Set(b.parents.map((p) => unitOf.get(p)).filter((u) => u.tier === "dist").map((u) => u.id))];
      us.slice(1).forEach((u) => root.set(find(u), find(us[0])));
    }
    const clusters = new Map();
    for (const u of [...units.values()].filter((x) => x.tier === "dist").sort((a, b) => natural(a.nodes[0].label, b.nodes[0].label))) {
      const r = find(u.id);
      (clusters.get(r) || clusters.set(r, { units: [], blocks: [] }).get(r)).units.push(u);
    }
    for (const b of blist) {
      const du = b.parents.map((p) => unitOf.get(p)).find((u) => u.tier === "dist");
      const key = du ? find(du.id) : "up:" + b.parents.join("|");
      (clusters.get(key) || clusters.set(key, { units: [], blocks: [] }).get(key)).blocks.push(b);
    }
    const clist = [...clusters.values()].sort((a, b) => !a.blocks.length - !b.blocks.length || !a.units.length - !b.units.length);
    const tierUnits = (t) => [...units.values()].filter((u) => u.tier === t).sort((a, b) => natural(a.nodes[0].label, b.nodes[0].label));

    // 沒有畫在區塊裡的連線；存取交換器的「其他連線」預設收起來（可打開），但不能讓設備看起來沒接線
    const restL = L.filter((l) => !used.has(l.id));
    const drawn = new Set();
    for (const l of L) if (used.has(l.id)) { drawn.add(l.a); drawn.add(l.b); }
    const main = restL.filter((l) => (!isAcc(l.a) && !isAcc(l.b)) || (isAcc(l.a) && isAcc(l.b) && isPeer(l)));
    main.forEach((l) => { if (!isPeer(l)) { drawn.add(l.a); drawn.add(l.b); } });
    const cross = restL.filter((l) => !main.includes(l));
    const need = cross.filter((l) => l.manual || !drawn.has(l.a) || !drawn.has(l.b));
    return { live, lone, floats, floatLines, adj, units, unitOf, blocks: blist, clusters: clist, tierUnits, main, cross, mgmt, cross_on: !!f || (S.cross ?? nodes.length <= 20), lines: main.concat(f || (S.cross ?? nodes.length <= 20) ? cross : need) };
  }

  const KINDTEXT = { vpc: "vPC 雙上行", lag: "Port-channel 上行", dual: "雙上行，沒有 Port-channel", dual0: "雙上行", single: "單一上行" };
  const KINDVAR = { vpc: "vpc", lag: "lag", dual: "single", dual0: "single", single: "single" };
  const noUp = (b) => (b.items.some((i) => links.some((l) => l.manual && (l.a === i.n.id || l.b === i.n.id))) ? "手動連線" : "沒有上層設備");
  function blockTitle(b, long) {
    const p = b.parents.length === 1 ? byId.get(b.parents[0]) : null;
    let t = !b.parents.length ? noUp(b) : b.kind === "vpc" && p ? "vPC 上行（只看到 1 台上層）" : KINDTEXT[b.kind];
    if (b.pairs) t = `${b.pairs} ${b.cells.length} 對 · ${t}`;
    if (long && b.kind === "dual0") t += "（Log 沒有 Port-channel 資料）";
    if (long && p && pairOf(p.id)) t += `，只接 ${p.label}`;
    return b.pairs ? t : `${t} · ${b.items.length} 台`;
  }

  // ── 排版共用 ──
  const CW = 212, CH = 44, DW = 214, PADT = 24, HEAD = 32, LANE = 136;   // 存取卡片、設備卡片、配對框上方文字、區塊標題、左側層級標示
  const pillH = () => (ENDS.some((c) => !S.off.has(c)) ? 17 : 0);
  const cardH = (n, base) => base + (endsOf([n.id]).length ? 17 : 0);
  const mk = (cards, n, x, y, w, hh, style, extra) => cards.set(n.id, Object.assign({ id: n.id, n, x, y, w, h: hh, style }, extra));
  const cx = (c) => c.x + c.w / 2, cy = (c) => c.y + c.h / 2;
  const tabW = (text) => textW(text, 13, 700) + 20;
  const pairText = (p) => p.kind !== "HA" ? `${p.kind}${p.domain ? " Domain " + p.domain : ""}${p.peer_link ? " · peer-link " + p.peer_link : ""}`
    : p.sure ? `HA${p.mode ? " " + p.mode : ""}` : "可能是 HA（待確認）";
  const pairFrame = (p, ns) => ({ of: ns.map((n) => n.id), pad: [12, PADT, 12, 12], cls: p.kind !== "HA" ? "vpc" : p.sure ? "ha" : "guess", text: pairText(p) });
  // 一個單位（單台或一對）連同配對框的大小；vert = 上下排
  function unitSize(u, vert) {
    const n = u.nodes.length, hh = Math.max(...u.nodes.map((x) => cardH(x, 46))), g = u.pair ? (u.pair.kind === "HA" ? (vert ? 14 : 26) : vert ? 34 : 64) : 0;
    return { hh, g, w: (vert ? DW : n * DW + (n - 1) * g) + (u.pair ? 24 : 0), h: (vert ? n * hh + (n - 1) * g : hh) + (u.pair ? PADT + 12 : 0) };
  }
  function placeUnit(cards, frames, u, x, y, vert) {
    const { hh, g } = unitSize(u, vert), x0 = x + (u.pair ? 12 : 0), y0 = y + (u.pair ? PADT : 0);
    u.nodes.forEach((n, i) => mk(cards, n, x0 + (vert ? 0 : i * (DW + g)), y0 + (vert ? i * (hh + g) : 0), DW, hh, "std"));
    if (u.pair) frames.push(pairFrame(u.pair, u.nodes));
  }
  // 依想要的位置排一列，不重疊；整列平均落在想要的位置附近
  function spread(list, gap) {
    list.sort((a, b) => a.want - b.want);
    let x = -Infinity;
    for (const o of list) { o.x = Math.max(o.want - o.w / 2, x); x = o.x + o.w + gap; }
    const shift = list.length ? sum(list, (o) => o.want - o.w / 2 - o.x) / list.length : 0;
    list.forEach((o) => { o.x += shift; });
  }
  // 邊界設備分列：直接接內部的一列，只接在邊界設備後面的（例：防火牆接 WAN 交換器、WAN 接其他據點）往外一列
  function edgeRows(m) {
    const us = m.tierUnits("edge"), depth = new Map();
    const nb = (u) => u.nodes.flatMap((n) => m.adj.get(n.id).map(([, o]) => m.unitOf.get(o.id))).filter((v) => v !== u);
    let cur = us.filter((u) => nb(u).some((v) => v.tier !== "edge"));
    if (!cur.length) cur = us.slice(0, 1);
    for (let d = 0; cur.length; d++) {
      cur.forEach((u) => depth.set(u.id, d));
      cur = us.filter((u) => !depth.has(u.id) && nb(u).some((v) => depth.get(v.id) === d));
    }
    const rows = [];
    for (const u of us) { const d = Math.min(depth.get(u.id) ?? 0, 2); (rows[d] = rows[d] || []).push(u); }
    return rows.filter(Boolean);                   // [最靠內部, …, 最外面]
  }
  // 邊界的功能區塊：防火牆 / 無線控制器 / WAN / 其他據點
  const groupOf = (u) => { const n = u.nodes[0]; return n.role === "firewall" ? "fw" : n.role === "wlc" ? "wlc" : u.nodes.every((x) => x.kind === "external" || (x.kind === "manual" && x.role === "router")) ? "remote" : "wan"; };
  function zonesOf(us) {
    const g = {};
    us.forEach((u) => { (g[groupOf(u)] = g[groupOf(u)] || []).push(u); });
    return Object.keys(GROUP).filter((k) => g[k]).map((k) => ({ key: k, us: g[k], text: GROUP[k][0], c: GROUP[k][1] }));
  }
  function zoneSize(z, size, vert, gap) {
    const s = z.us.map(size), k = gap * (s.length - 1), top = !vert && z.us.some((u) => u.pair) ? PADT : 0;
    const hs = s.map((v, i) => v.h + (vert || z.us[i].pair ? 0 : top));
    return { top, w: Math.max((vert ? Math.max(...s.map((v) => v.w)) : sum(s, (v) => v.w) + k) + 28, tabW(z.text) + 20), h: HEAD + (vert ? sum(hs, (v) => v) + k : Math.max(...hs)) + 14 };
  }
  function placeZone(zones, z, x, y, size, put, vert, gap) {
    const o = zoneSize(z, size, vert, gap);
    let p = vert ? y + HEAD : x + (o.w - (sum(z.us, (u) => size(u).w) + gap * (z.us.length - 1))) / 2;
    for (const u of z.us) {
      const s = size(u);
      if (vert) put(u, x + (o.w - s.w) / 2, p); else put(u, p, y + HEAD + (u.pair ? 0 : o.top));
      p += (vert ? s.h : s.w) + gap;
    }
    zones.push({ x, y, w: o.w, h: o.h, c: z.c, text: z.text });
  }
  const meanAt = (m, cards, us, f, fallback) => {  // 相連設備的平均位置
    const v = us.flatMap((u) => u.nodes.flatMap((n) => m.adj.get(n.id).map(([, o]) => cards.get(o.id)))).filter(Boolean).map(f);
    return v.length ? sum(v, (q) => q) / v.length : fallback;
  };
  const byWant = (m, cards, us, f) => us.map((u) => [meanAt(m, cards, [u], f, 0), u]).sort((a, b) => a[0] - b[0]).map((v) => v[1]);
  // 這一層的卡片往旁邊讓開，不擋住「跨過這一層」的線（例：防火牆直接接 Leaf，線會經過 Spine 那一層）
  function dodge(list, lines, g0, mid, across) {
    if (!list.length) return [];
    const W = (g) => sum(list, (o) => o.w) + g * (list.length - 1);
    const spans = lines.map((at) => { const v = []; for (let t = 0; t <= 1; t += 0.02) { const q = at(t); if (q[0] >= across[0] && q[0] <= across[1]) v.push(q[1]); } return v.length ? [Math.min(...v), Math.max(...v)] : [0, 0]; });
    let best = null;
    for (const g of list.length > 1 ? [g0, g0 * 0.6, g0 * 1.5, g0 * 2.2, 40] : [0]) for (let s = 0; s <= 900; s += 20) for (const d of s ? [s, -s] : [0]) {
      let x = mid - W(g) / 2 + d, hit = 0;
      const at = list.map((o) => { const v = x; x += o.w + g; return v; });
      for (const [u0, u1] of spans) at.forEach((v, i) => { if (u1 > v - 12 && u0 < v + list[i].w + 12) hit++; });
      const cost = hit * 5000 + s + Math.abs(g - g0) * 0.4;
      if (!best || cost < best.cost) best = { cost, at };
    }
    return best.at;
  }

  // ── 連線 ──
  const line = (x1, y1, x2, y2) => ({ d: `M${x1} ${y1}L${x2} ${y2}`, at: (t) => [x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, Math.atan2(y2 - y1, x2 - x1) * 180 / Math.PI] });
  const curve = (x1, y1, a1, b1, a2, b2, x2, y2) => ({
    d: `M${x1} ${y1}C${a1} ${b1} ${a2} ${b2} ${x2} ${y2}`,
    at: (t) => {
      const u = 1 - t, f = (p, q, r, s) => u * u * u * p + 3 * u * u * t * q + 3 * u * t * t * r + t * t * t * s, g = (p, q, r, s) => 3 * u * u * (q - p) + 6 * u * t * (r - q) + 3 * t * t * (s - r);
      return [f(x1, a1, a2, x2), f(y1, b1, b2, y2), Math.atan2(g(y1, b1, b2, y2), g(x1, a1, a2, x2)) * 180 / Math.PI];
    } });
  function poly(pts) {                             // 直角折線，轉角圓弧
    let d = `M${pts[0][0]} ${pts[0][1]}`;
    const seg = [];
    for (let i = 1; i < pts.length; i++) {
      const [x0, y0] = pts[i - 1], [x1, y1] = pts[i], n = pts[i + 1], len = Math.hypot(x1 - x0, y1 - y0);
      seg.push([x0, y0, x1, y1, len]);
      if (!n) { d += `L${x1} ${y1}`; break; }
      const l2 = Math.hypot(n[0] - x1, n[1] - y1), r = Math.min(10, len / 2, l2 / 2) || 0;
      d += `L${x1 - (x1 - x0) / (len || 1) * r} ${y1 - (y1 - y0) / (len || 1) * r}Q${x1} ${y1} ${x1 + (n[0] - x1) / (l2 || 1) * r} ${y1 + (n[1] - y1) / (l2 || 1) * r}`;
    }
    const total = sum(seg, (s) => s[4]);
    return { d, at: (t) => { let k = t * total; for (const [x0, y0, x1, y1, len] of seg) { if (k <= len) return [x0 + (x1 - x0) * k / (len || 1), y0 + (y1 - y0) * k / (len || 1), Math.atan2(y1 - y0, x1 - x0) * 180 / Math.PI]; k -= len; } const z = pts[pts.length - 1]; return [z[0], z[1], 0]; } };
  }
  // 一組 Port-channel 的標準畫法：每台對端（或每條成員線）各一條線，進設備前併攏，再用一個環框起來。vPC = 線來自兩台
  function bunch(c, srcs, gap = 12, run = 40) {
    const n = srcs.length, mx = sum(srcs, cx) / n - cx(c), my = sum(srcs, cy) / n - cy(c), tiny = 1e-6;
    const vert = Math.abs(my) * c.w >= Math.abs(mx) * c.h, dir = (vert ? my : mx) < 0 ? -1 : 1, half = (n - 1) / 2 * gap;
    const lim = Math.max(0, (vert ? c.w : c.h) / 2 - half - 8), k = vert ? c.h / 2 / Math.max(tiny, Math.abs(my)) : c.w / 2 / Math.max(tiny, Math.abs(mx));
    const e = (vert ? cx(c) : cy(c)) + Math.max(-lim, Math.min(lim, (vert ? mx : my) * k)), b0 = vert ? (dir < 0 ? c.y : c.y + c.h) : dir < 0 ? c.x : c.x + c.w;
    const far = Math.min(...srcs.map((o) => (vert ? (dir < 0 ? b0 - o.y - o.h : o.y - b0) : dir < 0 ? b0 - o.x - o.w : o.x - b0)));
    const L = Math.max(14, Math.min(run, far * 0.6)), order = srcs.map((o, i) => [o, i]).sort((p, q) => (vert ? cx(p[0]) - cx(q[0]) : cy(p[0]) - cy(q[0]))), lines = [];
    order.forEach(([o, i], j) => {
      const off = (j - (n - 1) / 2) * gap, P = vert ? [e + off, b0 + dir * L] : [b0 + dir * L, e + off], Q = vert ? [e + off, b0] : [b0, e + off];
      const same = order.filter((q) => q[0] === o), sh = (same.findIndex((q) => q[1] === i) - (same.length - 1) / 2) * gap;     // 同一台有好幾條成員線：平行畫
      const dx = P[0] - cx(o), dy = P[1] - cy(o), t = Math.min(1, o.w / 2 / Math.max(tiny, Math.abs(dx)), o.h / 2 / Math.max(tiny, Math.abs(dy)));
      const A = [cx(o) + dx * t + (vert ? sh : 0), cy(o) + dy * t + (vert ? 0 : sh)];
      lines[i] = { d: `M${A[0]} ${A[1]}L${P[0]} ${P[1]}L${Q[0]} ${Q[1]}`, at: line(A[0], A[1], P[0], P[1]).at };
    });
    return { lines, mark: markOf(vert ? e : b0 + dir * L / 2, vert ? b0 + dir * L / 2 : e, n, vert, gap) };
  }
  // 環：vert = 線是直的（環是扁的）
  const markOf = (x, y, n, vert, gap = 12) => { const r = (n - 1) / 2 * gap + 9; return { x, y, rx: vert ? r : 6, ry: vert ? 6 : r, vert }; };
  const markWire = (mk2, cls, links, text) => ({ mark: { ...mk2, cls }, links, text: text || "", tcls: cls + " mark", px: 14, weight: 700, at: () => [mk2.x, mk2.y, mk2.vert ? 90 : 0], ts: [0], off: (mk2.vert ? mk2.rx : mk2.ry) + 3, cls: "" });
  const ringed = (b) => b.kind === "vpc" || b.kind === "lag";
  function bunchText(b, count) {                   // 環旁邊的文字：vPC ×33（33 台各有一組）/ 只有一台時寫 vPC 編號與 Po
    const first = b.items.filter((i) => !i.depth), n = sum(first, (i) => i.up.ports);
    if (first.length === 1 && ringed(b)) return first[0].up.text;
    return [b.kind === "vpc" ? `vPC ×${first.length}` : b.kind === "lag" ? `Port-channel ×${first.length}` : "", count && n > 1 ? `${n} 條線` : ""].filter(Boolean).join(" · ");
  }
  const mineOf = (b, id) => b.items.filter((i) => !i.depth).flatMap((i) => i.links).filter((l) => l.a === id || l.b === id);
  // 上層 → 一個區塊 / 一張合併卡片：每台上層一條線，併攏後用環框起來
  function feed(cards, b, target) {
    const ps = b.parents.map((p) => cards.get(p)).filter(Boolean), all = b.items.filter((i) => !i.depth).flatMap((i) => i.links), kc = KINDVAR[b.kind];
    if (!ps.length) return [];
    const g = bunch(target, ps, 14, 44);
    const out = ps.map((p, i) => ({ d: g.lines[i].d, cls: `s-w ${kc}`, links: mineOf(b, p.id) }));
    if (ringed(b)) out.push(markWire(g.mark, kc, all, bunchText(b, true)));
    else if (bunchText(b, true)) out.push({ at: g.lines[0].at, text: bunchText(b, true), links: all, tcls: kc, cls: "", ts: [0.62, 0.5, 0.74, 0.4] });
    return out;
  }
  // 防火牆 / WLC / WAN 交換器這類單獨畫線的設備：同一組 Port-channel 接到兩台（vPC）→ 兩條線一起框，不要各畫一個環
  function vpcGroups(list, cards) {
    const G = new Map(), taken = new Set();
    for (const l of list) {
      const b = l.bundles[0];
      if (isPeer(l) || l.bundles.length !== 1 || !(b.vpc || b.mlag) || !cards.has(l.a) || !cards.has(l.b)) continue;
      for (const [me, o, po] of [[l.a, l.b, b.a], [l.b, l.a, b.b]]) { const k = me + "|" + (po || (b.vpc ? "vPC" + b.vpc : b.a || b.b)); (G.get(k) || G.set(k, { me, ls: [], os: [] }).get(k)).ls.push(l); G.get(k).os.push(o); }
    }
    return [...G.values()].filter((g) => new Set(g.os).size > 1 && g.ls.every((l) => !taken.has(l)) && g.ls.forEach((l) => taken.add(l)) === undefined)
      .map((g) => { const b = g.ls[0].bundles[0], n = sum(g.ls, (l) => l.bundles[0].n); return { ...g, text: [g.ls.map((l) => l.bundles[0].vpc).find(Boolean) ? `vPC ${g.ls.map((l) => l.bundles[0].vpc).find(Boolean)}` : "vPC", (g.ls[0].a === g.me ? b.a : b.b) || "", `×${n}`].filter(Boolean).join(" · ").replace(" · ×", " ×") }; });
  }
  // vPC 兩台之間：peer-link 本身也是 Port-channel（粗線 + 環）；沒有綁進去的線（keepalive…）另外畫一條虛線
  function peerWires(l, x1, y1, x2, y2) {
    if (l.ha || pairOf(l.a).kind === "HA") return [wireOf(line(x1, y1, x2, y2), l)];
    const rest = l.bundles.filter((b) => !isLag(b)), po = l.bundles.some(isLag), len = Math.hypot(x2 - x1, y2 - y1) || 1, flat = Math.abs(x2 - x1) >= Math.abs(y2 - y1);
    const out = [Object.assign(line(x1, y1, x2, y2), { cls: "s-w peer", links: [l], ring: po ? "vpc" : "", text: "", ts: [0.5] })];
    if (!po || !rest.length) return out;
    const d = flat ? 13 : 46, nx = Math.abs(y2 - y1) / len * d, ny = Math.abs(x2 - x1) / len * d, ka = l.ports.some((p) => p.ka);
    return out.concat(Object.assign(line(x1 + nx, y1 + ny, x2 + nx, y2 + ny), { cls: "s-w ka", links: [l], text: ka ? "keepalive" : "", tcls: "vpc", sides: flat ? [-1, 1] : [1, -1], ts: [0.5] }));
  }
  const wireOf = (geo, l, extra) => {
    const peer = isPeer(l), kind = linkKind([l]);
    return Object.assign({ cls: l.ha ? "s-w ha manual" : peer ? "s-w " + (pairOf(l.a).kind === "HA" ? "ha" : "peer") : lineCls([l]), links: [l], text: peer && !l.ha ? "" : linkText(l), ring: !peer && l.bundles.some(isLag) ? kind : "", tcls: l.ha ? "ha" : kind }, geo, extra);
  };
  // 一般連線：依相對位置選上下 / 左右邊，同一邊的線依對端位置分散，避免全擠在一點
  function connect(cards, list, horizontal) {
    const ends = [], side = new Map(), extra = [], vg = vpcGroups(list, cards), inVg = new Map(vg.flatMap((g) => g.ls.map((l) => [l, g])));
    if (!horizontal) for (const g of vg) {
      const b = bunch(cards.get(g.me), g.os.map((o) => cards.get(o)), 14, 44);
      g.ls.forEach((l, i) => extra.push({ d: b.lines[i].d, cls: lineCls([l]), links: [l] }));
      extra.push(markWire(b.mark, "vpc", g.ls, g.text));
    }
    for (const l of list) {
      const a = cards.get(l.a), b = cards.get(l.b);
      if (!a || !b || (!horizontal && inVg.has(l))) continue;
      const dx = Math.abs(cx(a) - cx(b)), dy = Math.abs(cy(a) - cy(b)), same = horizontal ? dx < 60 : dy < 24, peer = isPeer(l);
      let sa, sb;
      if (peer) [sa, sb] = dx > dy ? (cx(a) < cx(b) ? ["r", "l"] : ["l", "r"]) : cy(a) < cy(b) ? ["b", "t"] : ["t", "b"];
      else if (same && !horizontal && dx < a.w + 120) [sa, sb] = cx(a) < cx(b) ? ["r", "l"] : ["l", "r"];
      else if (same) [sa, sb] = horizontal ? ["r", "r"] : ["b", "b"];
      else if (horizontal) [sa, sb] = cx(a) < cx(b) ? ["r", "l"] : ["l", "r"];
      else [sa, sb] = cy(a) < cy(b) ? ["b", "t"] : ["t", "b"];
      const w = { l, a, b, sa, sb, same, peer };
      ends.push(w);
      for (const [c, s, o] of [[a, sa, b], [b, sb, a]]) { const k = c.id + s; (side.get(k) || side.set(k, []).get(k)).push([w, c, s, o]); }
    }
    for (const arr of side.values()) {
      const s = arr[0][2], vert = s === "t" || s === "b";
      arr.sort((p, q) => (vert ? cx(p[3]) - cx(q[3]) : cy(p[3]) - cy(q[3])));
      arr.forEach(([w, c], i) => {
        const t = (i + 1) / (arr.length + 1);
        const pt = vert ? [c.x + c.w * (0.12 + 0.76 * t), s === "t" ? c.y : c.y + c.h] : [s === "l" ? c.x : c.x + c.w, c.y + c.h * t];
        if (w.a === c && w.sa === s && !w.pa) w.pa = pt; else w.pb = pt;
      });
    }
    if (horizontal) for (const g of vg) {          // 左右版面：線離開設備時本來就是平行的，環直接框在那裡
      const pts = ends.filter((w) => inVg.get(w.l) === g).map((w) => (w.a.id === g.me ? [w.pa, w.sa] : [w.pb, w.sb])), ys = pts.map((q) => q[0][1]);
      if (pts.length > 1) extra.push(markWire({ x: pts[0][0][0] + (pts[0][1] === "r" ? 18 : -18), y: (Math.min(...ys) + Math.max(...ys)) / 2, rx: 6, ry: (Math.max(...ys) - Math.min(...ys)) / 2 + 8, vert: false }, "vpc", g.ls, g.text));
    }
    return extra.concat(ends.flatMap((w) => {
      const [x1, y1] = w.pa, [x2, y2] = w.pb;
      if (w.peer) return peerWires(w.l, x1, y1, x2, y2);
      let geo;
      if (w.same && w.sa === w.sb) {      // 同一層的兩台：走弧線
        const bend = Math.min(60, 18 + Math.abs(horizontal ? y2 - y1 : x2 - x1) * 0.1);
        geo = horizontal ? curve(x1, y1, x1 + bend, y1, x2 + bend, y2, x2, y2) : curve(x1, y1, x1, y1 + bend, x2, y2 + bend, x2, y2);
      } else if (horizontal) { const bow = (x2 - x1) * 0.45; geo = curve(x1, y1, x1 + bow, y1, x2 - bow, y2, x2, y2); } else geo = line(x1, y1, x2, y2);
      const down = horizontal ? x2 > x1 : y2 > y1;
      return wireOf(geo, w.l, { ts: w.same ? [0.5, 0.35, 0.65] : isEdge(w.l.a) && isEdge(w.l.b) && !horizontal ? (down ? [0.34, 0.42, 0.26, 0.5] : [0.66, 0.58, 0.74, 0.5]) : (down ? [0.62, 0.5, 0.74, 0.38, 0.84, 0.26] : [0.38, 0.5, 0.26, 0.62, 0.16, 0.74]), ...(inVg.has(w.l) ? { ring: "", text: "" } : {}) });
    }));
  }
  const nearHop = (w, x, y) => !!w.clear && w.clear.some((q) => Math.hypot(q[0] - x, q[1] - y) < 19);
  // 線上文字：沿著線試幾個位置，避開設備、區塊標題與其他文字；真的放不下就不畫（點線仍看得到）
  function settle(list, boxes) {
    const placed = boxes.slice();
    for (const w of list) {
      const tw = textW(w.text, w.px || 12.5, w.weight || 400), off = w.off ?? (w.ring ? 11 : 5);
      let best = null;
      search: for (const t of w.ts || [0.5, 0.38, 0.62, 0.26, 0.74]) {
        const [x, y, ang] = w.at(t), a = ((ang % 180) + 180) % 180, steep = a > 28 && a < 152;
        for (const s of w.sides || [1, -1]) {
          const p = steep ? { tx: x + s * (off + 4), ty: y + 4, anchor: s > 0 ? "start" : "end" } : { tx: x, ty: s > 0 ? y - off - 1 : y + off + 11, anchor: "middle" };
          const x0 = p.anchor === "start" ? p.tx : p.anchor === "end" ? p.tx - tw : p.tx - tw / 2, r = [x0 - 2, p.ty - 12, x0 + tw + 2, p.ty + 4];
          let bad = 0;
          for (const q of placed) { const ox = Math.min(r[2], q[2]) - Math.max(r[0], q[0]), oy = Math.min(r[3], q[3]) - Math.max(r[1], q[1]); if (ox > 0 && oy > 0) bad += ox * oy; }
          if (nearHop(w, x, y)) bad += 6;            // 環不要壓在拱上（只是盡量，不影響文字畫不畫）
          if (!best || bad < best.bad) best = Object.assign(p, { bad, r, x, y, ang });
          if (!bad) break search;
        }
      }
      w.pos = best.bad > tw * 16 * 0.12 ? { x: best.x, y: best.y, ang: best.ang, hide: true } : best;
      if (!w.pos.hide) placed.push(best.r);
    }
  }

  // 被拖出群組的設備：從它的上層直接拉線，一樣用環框起來
  function solo(cards, b, i) {
    const c = cards.get(i.n.id), ps = b.parents.map((p) => cards.get(p)).filter((p) => p && i.links.some((l) => l.a === p.id || l.b === p.id));
    if (!ps.length) return [];
    const g = bunch(c, ps, 14, 40), ws = ps.map((p, k) => ({ d: g.lines[k].d, cls: lineCls(i.links), links: i.links.filter((l) => l.a === p.id || l.b === p.id) }));
    return ringed(b) ? ws.concat(markWire(g.mark, KINDVAR[b.kind], i.links)) : ws;
  }
  // 區塊的梳狀接線：上層 → 匯合點（vPC / Port-channel 畫橢圓）→ 每欄一條主幹 → 每台一條短線；被拖走的設備改由匯合點直接拉線
  function comb(cards, b, g, horizontal) {
    const ws = [], first = b.items.filter((i) => i.depth === 0);
    if (!g || !b.parents.length || !first.length) return chain(cards, b, ws);
    const all = first.flatMap((i) => i.links), ps = b.parents.map((p) => cards.get(p)).filter(Boolean), kc = KINDVAR[b.kind];
    const moved = (c) => S.moves[pinKey(c.id)];
    if (first.every((i) => moved(cards.get(i.n.id)))) return chain(cards, b, first.flatMap((i) => solo(cards, b, i)));      // 整組都拖走了：不留匯合點
    const off = (i, k) => (i - (ps.length - 1) / 2) * k;
    if (horizontal) {
      const { rx, jy } = g, ys = first.map((i) => cards.get(i.n.id)).filter((c) => !moved(c)).map(cy);
      ps.forEach((p, i) => ws.push({ d: `M${p.x + p.w} ${cy(p)}L${rx - 60} ${jy + off(i, 14)}L${rx} ${jy + off(i, 14)}`, cls: `s-w ${kc}`, links: mineOf(b, p.id) }));
      ws.push({ d: `M${rx} ${Math.min(jy + off(0, 14), ...ys)}L${rx} ${Math.max(jy - off(0, 14), ...ys)}`, cls: `s-w ${kc}`, links: all });
      if (ringed(b)) ws.push(markWire(markOf(rx - 30, jy, ps.length, false, 14), kc, all, bunchText(b)));
      first.forEach((i) => { const c = cards.get(i.n.id); ws.push({ d: moved(c) ? `M${rx} ${jy}L${c.x} ${cy(c)}` : `M${rx} ${cy(c)}L${c.x} ${cy(c)}`, cls: lineCls(i.links), links: i.links }); });
      return chain(cards, b, ws);
    }
    const { jx, bus, top } = g, half = (ps.length - 1) / 2 * 14;
    ps.forEach((p, i) => ws.push({ d: `M${cx(p)} ${p.y + p.h}L${jx + off(i, 14)} ${top - 8}L${jx + off(i, 14)} ${bus}`, cls: `s-w ${kc}`, links: mineOf(b, p.id) }));
    if (ringed(b)) ws.push(markWire(markOf(jx, top + 30, ps.length, true, 14), kc, all, bunchText(b)));
    const deep = new Map();
    for (const i of first) {
      const c = cards.get(i.n.id);
      if (moved(c)) { const s = Math.min(c.w / 2 / Math.max(1e-6, Math.abs(cx(c) - jx)), c.h / 2 / Math.max(1e-6, Math.abs(cy(c) - bus)), 1); ws.push({ d: `M${jx} ${bus}L${cx(c) + (jx - cx(c)) * s} ${cy(c) + (bus - cy(c)) * s}`, cls: lineCls(i.links), links: i.links }); continue; }
      const r = g.rails.reduce((p, q) => (q <= c.x && c.x - q < Math.abs(c.x - p) ? q : p), g.rails[0]);
      deep.set(r, Math.max(deep.get(r) || bus, cy(c)));
      ws.push({ d: `M${r} ${cy(c)}L${c.x} ${cy(c)}`, cls: lineCls(i.links), links: i.links });
    }
    const rs = [...deep.keys(), jx - half, jx + half];      // 橫的主幹只畫到還有設備的那幾欄，不留沒接東西的線
    if (Math.max(...rs) - Math.min(...rs) > 1) ws.push({ d: `M${Math.min(...rs)} ${bus}L${Math.max(...rs)} ${bus}`, cls: `s-w ${kc}`, links: all });
    for (const [r, y] of deep) ws.push({ d: `M${r} ${bus}L${r} ${y}`, cls: `s-w ${kc}`, links: all });
    return chain(cards, b, ws);
  }
  function chain(cards, b, ws) {                   // 串接在另一台存取交換器後面
    for (const i of b.items) if (i.depth) {
      const c = cards.get(i.n.id), p = cards.get(other(i.links[0], i.n.id));
      if (c && p) ws.push({ d: `M${p.x + 8} ${p.y + p.h}L${p.x + 8} ${cy(c)}L${c.x} ${cy(c)}`, cls: lineCls(i.links, "thin"), links: i.links });
    }
    return ws;
  }
  const loneText = (n) => `沒有連線的設備 · ${n} 台（Log 沒有鄰居資料、只有管理線，或相連的設備被隱藏；按「編輯」可自己拉線）`;
  function loneRow(m, cards, zones, x0, y, width) {
    if (!m.lone.length) return;
    const per = Math.max(1, Math.floor((width - 12) / (CW + 16))), rows = Math.ceil(m.lone.length / per);
    const text = loneText(m.lone.length);
    m.lone.forEach((n, i) => mk(cards, n, x0 + 14 + (i % per) * (CW + 16), y + HEAD + Math.floor(i / per) * (CH + 26), CW, cardH(n, CH), "acc"));
    zones.push({ x: x0, y, w: Math.max(Math.min(per, m.lone.length) * (CW + 16) + 12, tabW(text) + 20), h: HEAD + rows * (CH + 26), c: "muted", text, lone: true });
  }

  // ── 版面 1：三層式架構（邊界 / 核心 / 匯聚 / 存取，各一條橫帶）；版面 2 邏輯簡圖：同一套排版，上層每台都畫，只把存取交換器依上行方式合成一張卡 ──
  function layTier(m, compact) {
    const cards = new Map(), frames = [], bands = [], zones = [], geo = new Map();
    const r = basis, rowH = CH + 9 + pillH();
    const cellH = (c) => sum(c.items, (it) => cardH(it.n, CH) + 9) + (c.pair ? PADT + 21 + 14 : 0);
    const BW = 236, BH = 94, plan = (b, rows) => { // 一個存取區塊分幾欄、多大
      if (compact) return { b, w: Math.max(BW, ringed(b) ? textW(bunchText(b, true), 14, 700) * 2 + 60 : 0), h: BH + 20 };
      const cw = CW + (b.pairs ? 60 : 32), hs = b.cells.map(cellH), cols = Math.min(b.cells.length, Math.max(1, Math.ceil(sum(hs, (v) => v) / (rows * rowH)))), per = Math.ceil(b.cells.length / cols);
      const n = Math.ceil(b.cells.length / per), h = Math.max(...Array.from({ length: n }, (_, q) => sum(hs.slice(q * per, (q + 1) * per), (v) => v)));
      return { b, cw, per, w: Math.max(n * cw + 20, tabW(blockTitle(b)) + 70 + (ringed(b) ? textW(bunchText(b), 14, 700) : 0)), h: h + 72 };
    };
    const dims = (rows) => m.clusters.map((c) => {
      const bs = c.blocks.map((b) => plan(b, rows)), uw = c.units.length ? sum(c.units, (u) => unitSize(u).w + 34) - 34 : 0, bw = bs.length ? sum(bs, (o) => o.w + 22) - 22 : 0;
      return { c, bs, uw, bw, w: Math.max(uw + 20, bw) };
    });
    // 先決定各層高度
    const eRows = edgeRows(m), eZ = eRows.map(zonesOf), size = (u) => unitSize(u), eH = eZ.map((zs) => Math.max(...zs.map((z) => zoneSize(z, size, false, 26).h)));
    const cores = m.tierUnits("core"), dists = m.clusters.flatMap((c) => c.units), tall = (us) => Math.max(...us.map((u) => unitSize(u).h));
    const edgeH = eRows.length ? sum(eH, (v) => v) + (eRows.length - 1) * 64 + 28 : 0, coreH = cores.length ? tall(cores) + 44 : 0, distH = dists.length ? tall(dists) + 32 : 0;
    const wide = compact ? sum(dims(1), (x) => x.w + 40) + LANE + 60 : 0, gaps = 164 + (compact ? 60 : 0), low = edgeH + coreH + distH + gaps + BH + 60;
    const add = compact ? Math.min(90, Math.max(0, (Math.max(wide, 900) * r.height / Math.max(1, r.width) - low) / 3)) : 0;      // 邏輯簡圖設備少：把層與層拉開
    const yCore = edgeH ? edgeH + 40 + add : 0, yDist = yCore + (coreH ? coreH + 84 + add : 0), yAcc = yDist + (distH ? distH + (compact ? 100 : 40) + add : 0);
    let best = null;
    for (let rows = 3; rows <= 26; rows++) {
      const d = dims(rows), W = sum(d, (x) => x.w + 40), H = yAcc + 60 + Math.max(0, ...d.flatMap((x) => x.bs.map((o) => o.h))), score = Math.min(r.width / (Math.max(W, 760) + LANE + 60), r.height / (H + 30));
      if (!best || score > best.score * 1.002) best = { d, W, score };
    }
    const total = Math.max(best.W - 40, 760);
    let x = (total - (best.W - 40)) / 2, bottom = yAcc;
    for (const { c, bs, uw, bw, w } of best.d) {
      let ux = x + (w - uw) / 2;
      const top = c.units.some((u) => u.pair) ? PADT : 0;
      for (const u of c.units) { placeUnit(cards, frames, u, ux, yDist + 16 + (u.pair ? 0 : top)); ux += unitSize(u).w + 34; }
      let bx = x + (w - bw) / 2;
      if (compact) for (const o of bs) {
        cards.set(o.b.id, { id: o.b.id, b: o.b, x: bx + (o.w - BW) / 2, y: yAcc + 22, w: BW, h: BH, style: "unit" });
        bottom = Math.max(bottom, yAcc + 22 + BH); bx += o.w + 22;
      }
      else for (const o of bs) {
        const yb = yAcc + 18, rails = [], pad = o.b.pairs ? 34 : 24;
        for (let q = 0; q * o.per < o.b.cells.length; q++) {
          const cxl = bx + 12 + q * o.cw + pad;
          let y = yb + 72;
          rails.push(cxl - (o.b.pairs ? 24 : 14));
          for (const cell of o.b.cells.slice(q * o.per, (q + 1) * o.per)) {
            if (cell.pair) { y += PADT - 6; frames.push(pairFrame(cell.pair, cell.items.slice(0, 2).map((i) => i.n))); }
            cell.items.forEach((it, k) => {
              const hh = cardH(it.n, CH), ind = Math.min(it.depth, 3) * 20;
              mk(cards, it.n, cxl + ind, y, CW - ind, hh, "acc", { up: it.up });
              y += hh + (cell.pair && !k ? 30 : cell.pair && k === 1 ? 29 : 9);
            });
          }
          bottom = Math.max(bottom, y);
        }
        const tw = tabW(blockTitle(o.b));
        zones.push({ x: bx, y: yb, w: o.w, h: o.h, c: KINDVAR[o.b.kind], text: blockTitle(o.b) });
        const lw = ringed(o.b) ? textW(bunchText(o.b), 14, 700) + 6 : 0;
        geo.set(o.b.id, { top: yb, bus: yb + 52, rails, jx: Math.max(bx + tw + 28, Math.min(bx + o.w - 30 - lw, bx + o.w / 2)) });
        bottom = Math.max(bottom, yb + o.h);
        bx += o.w + 22;
      }
      x += w + 40;
    }
    // 核心先放中間、邊界依相連設備決定位置，最後核心讓開「邊界直接接匯聚」的線
    const cl = cores.map((u) => ({ u, w: unitSize(u).w })), g0 = Math.min(280, Math.max(60, (total * 0.7 - sum(cl, (o) => o.w)) / Math.max(1, cl.length - 1)));
    const putCore = (at) => cl.forEach((o, i) => { for (let k = frames.length - 1; k >= 0; k--) if (frames[k].core === o.u.id) frames.splice(k, 1); const n0 = frames.length; placeUnit(cards, frames, o.u, at[i], yCore + 22); if (frames.length > n0) frames[n0].core = o.u.id; });
    putCore(dodge(cl, [], g0, total / 2, [0, 1]));
    let y = 14 + sum(eH.slice(1), (v) => v + 64);
    eZ.forEach((zs, i) => {
      zs.forEach((z) => { z.us = byWant(m, cards, z.us, cx); });
      const list = zs.map((z) => ({ z, w: zoneSize(z, size, false, 26).w, want: meanAt(m, cards, z.us, cx, total / 2) }));
      spread(list, 34);
      list.forEach((o) => placeZone(zones, o.z, o.x, y, size, (u, a, b) => placeUnit(cards, frames, u, a, b), false, 26));
      y -= (eH[i + 1] || 0) + 64;
    });
    const skip = m.lines.map((l) => [cards.get(l.a), cards.get(l.b)]).filter(([a, b]) => a && b).map(([a, b]) => (a.y < b.y ? [a, b] : [b, a]))
      .filter(([a, b]) => a.n.tier === "edge" && b.n.tier === "dist").map(([a, b]) => { const g = line(cx(a), a.y + a.h, cx(b), b.y); return (t) => [g.at(t)[1], g.at(t)[0]]; });
    if (cores.length) putCore(dodge(cl, skip, g0, total / 2, [yCore + 10, yCore + coreH - 10]));
    const xs = [...cards.values(), ...zones], left = Math.min(0, ...xs.map((c) => c.x)) - LANE - 22, rightX = Math.max(total, ...xs.map((c) => c.x + c.w)) + 22;
    const cnt = (t) => m.live.filter((n) => (n.tier || "access") === t).length;
    const band = (t, yy, hh) => { if (cnt(t)) bands.push({ x: left, y: yy, w: rightX - left, h: hh, name: TIER[t], sub: `${cnt(t)} 台`, c: TIERVAR[t] }); };
    band("edge", 0, edgeH); band("core", yCore, coreH); band("dist", yDist, distH); band("access", yAcc, bottom - yAcc + 18);
    loneRow(m, cards, zones, left, bottom + 50, rightX - left);
    const rest = () => {                           // 邏輯簡圖：合併卡片之間、合併卡片與其他設備的連線（打開「存取層的其他連線」時）
      const card = new Map(m.blocks.flatMap((b) => b.items.map((i) => [i.n.id, b.id]))), agg = new Map();
      for (const l of m.lines) { const a = card.get(l.a) || l.a, b = card.get(l.b) || l.b; if (a === b || (cards.has(l.a) && cards.has(l.b)) || !cards.has(a) || !cards.has(b)) continue; const k = [a, b].sort().join("|"); (agg.get(k) || agg.set(k, [a, b, []]).get(k))[2].push(l); }
      return [...agg.values()].map(([a, b, ls]) => {
        const p = cards.get(a), q = cards.get(b), n = sum(ls, (l) => l.ports.length), flat = Math.abs(p.y - q.y) < 20, y = Math.max(p.y + p.h, q.y + q.h);
        return Object.assign(flat ? curve(cx(p), y, cx(p), y + 40, cx(q), y + 40, cx(q), y) : line(cx(p), cy(p), cx(q), cy(q)), { cls: lineCls(ls).replace(" warn", ""), links: ls, text: ls.length === 1 ? linkText(ls[0]) : `${n} 條線`, tcls: linkKind(ls), ring: linkKind(ls) === "single" ? "" : linkKind(ls) });
      });
    };
    return { cards, frames, bands, zones, wires: () => connect(cards, m.lines).concat(compact ? rest().concat(m.blocks.flatMap((b) => feed(cards, b, cards.get(b.id)))) : m.blocks.flatMap((b) => comb(cards, b, geo.get(b.id)))) };
  }
  const layLogic = (m) => layTier(m, true);

  // 兩欄之間要留多寬：放得下線上的文字，不被卡片遮住
  const labelGap = (m, A, B, min) => Math.max(min, ...m.lines.filter((l) => (A.has(l.a) && B.has(l.b)) || (A.has(l.b) && B.has(l.a))).map((l) => textW(linkText(l), 12.5) + 64));
  const idsOf = (us) => new Set(us.flatMap((u) => u.nodes.map((n) => n.id)));
  // 邊界設備排成直欄（靠內部的一欄在 dir 的起點），回傳 { w, h }；place(x0, yMid) 才真正放上去
  function edgeColumns(m, size) {
    const rows = edgeRows(m), cols = rows.map((us) => { const zs = zonesOf(us), s = zs.map((z) => zoneSize(z, size, true, 14)); return { us, zs, s, w: Math.max(...s.map((v) => v.w)), h: sum(s, (v) => v.h) + 26 * (s.length - 1) }; });
    cols.forEach((c, i) => { c.gap = i ? labelGap(m, idsOf(cols[i - 1].us), idsOf(c.us), 90) : 0; });
    return { cols, w: sum(cols, (c) => c.w + c.gap), h: Math.max(0, ...cols.map((c) => c.h)) };
  }
  function placeEdge(m, E, cards, frames, zones, x0, yMid, dir) {
    let x = x0;
    for (const c of E.cols) {
      const order = c.zs.map((z, i) => { z.us = byWant(m, cards, z.us, cy); return { z, s: c.s[i], want: meanAt(m, cards, z.us, cy, yMid) }; });
      if (c !== E.cols[0]) order.sort((a, b) => a.want - b.want);
      const mid = c === E.cols[0] ? yMid : Math.max(yMid - (E.h - c.h) / 2, Math.min(yMid + (E.h - c.h) / 2, sum(order, (o) => o.want) / order.length));
      let y = mid - c.h / 2;
      x += dir * c.gap;
      for (const o of order) { placeZone(zones, o.z, dir > 0 ? x : x - o.s.w, y, (u) => unitSize(u, true), (u, a, b) => placeUnit(cards, frames, u, a, b, true), true, 14); y += o.s.h + 26; }
      x += dir * c.w;
    }
  }

  // ── 版面 3：區塊圖（每組匯聚與它的存取交換器放在同一個框；匯聚到每一組存取都畫出 vPC / Port-channel） ──
  function layBlock(m) {
    const cards = new Map(), frames = [], bands = [], zones = [], texts = [], TW = 212, TH = 40, tH = TH + (pillH() ? 15 : 0), PW = 2 * TW + 36 + 24;
    const flow = (b, x0, y0, inner, draw) => {     // 區塊裡的磚：一般交換器一格，vPC 一對兩格加框
      let x = 0, y = 0, rh = 0;
      const next = (w, hh) => { if (x && x + w > inner + 1) { x = 0; y += rh; rh = 0; } const p = [x0 + x, y0 + y]; x += w + 10; rh = Math.max(rh, hh + 8); return p; };
      for (const cell of b.cells) {
        const its = cell.items.slice();
        if (cell.pair) {
          const [px, py] = next(PW, PADT + tH + 12), two = its.splice(0, 2);
          if (draw) { two.forEach((it, i) => mk(cards, it.n, px + 12 + i * (TW + 36), py + PADT, TW, tH, "tile", { up: it.up })); frames.push(pairFrame(cell.pair, two.map((i) => i.n))); }
        }
        for (const it of its) { const [px, py] = next(TW, tH); if (draw) mk(cards, it.n, px, py, TW, tH, "tile", { up: it.up, sub: it.depth ? "↳ 接 " + byId.get(other(it.links[0], it.n.id)).label : "" }); }
      }
      return y + rh;
    };
    const subH = (b, inner) => HEAD + 2 + flow(b, 0, 0, inner), geo = new Map();
    // 沒有匯聚的區塊（直接接核心 / 防火牆）每一種上行方式各一個框
    const boxes = m.clusters.flatMap((c) => (c.units.length ? [c] : c.blocks.map((b) => ({ units: [], blocks: [b] })))).map((c) => {
      const n = sum(c.blocks, (b) => b.items.length), us = c.units.map((u) => unitSize(u)), uw = us.length ? sum(us, (s) => s.w + 26) - 26 : 0, uh = us.length ? Math.max(...us.map((s) => s.h)) : 0;
      const ps = c.blocks[0] ? c.blocks[0].parents : [];
      const title = (c.units.length ? c.units.flatMap((u) => u.nodes.map((x) => x.label)).join(" / ") : ps.length ? "直接接 " + ps.map((p) => byId.get(p).label).join("、") : c.blocks[0] ? noUp(c.blocks[0]) : "沒有上層設備") + (n ? ` · 下接 ${n} 台` : "");
      const cols = Math.max(Math.ceil(uw / (TW + 10)), n > 24 ? 4 : n > 6 ? 3 : 2), inner = Math.max(cols * (TW + 10) - 10, uw, c.blocks.some((b) => b.pairs) ? PW : 0, Math.min(tabW(title), 900) - 12);
      // 第一組正對匯聚；其他組的線走框內左側的走道
      const lanes = c.units.length ? sum(c.blocks.slice(1), (b) => b.parents.length) : 0, gut2 = lanes ? 44 + lanes * 11 : 0, link = c.units.length ? (c.blocks.length ? 66 + lanes * 8 : 4) : 34;
      return { c, title, inner, lanes, gut: gut2, link, w: inner + 56 + gut2, uw, uh, h: HEAD + 6 + uh + link + sum(c.blocks, (b) => subH(b, inner) + 12) + 6 };
    });
    // 分到核心的上方 / 下方，兩邊寬度盡量接近
    const top = [], bot = [];
    if (boxes.length > 3) { let a = 0, b = 0; for (const o of boxes.slice().sort((p, q) => q.w - p.w)) { if (b <= a || !o.c.units.length) { bot.push(o); b += o.w; } else { top.push(o); a += o.w; } } } else bot.push(...boxes);
    const rowW = (row) => sum(row, (o) => o.w + 40) - 40, hTop = Math.max(0, ...top.map((o) => o.h)), total = Math.max(rowW(top), rowW(bot), 700);
    const cores = m.tierUnits("core"), cs = cores.map((u) => unitSize(u)), cw = cores.length ? sum(cs, (s) => s.w + 60) - 60 : 0, ch = cores.length ? HEAD + Math.max(...cs.map((s) => s.h)) + 14 : 0;
    const E = edgeColumns(m, (u) => unitSize(u, true)), out = m.lines.filter((l) => isEdge(l.a) !== isEdge(l.b)), half = Math.max(ch, E.h) / 2;
    const lanesN = out.length + sum(m.blocks, (b) => b.parents.filter(isEdge).length), lanes = lanesN * 18 + 16;
    const yMid = (top.length ? hTop + Math.max(70, lanes) : Math.max(0, lanes * (cores.length ? 1 : 0))) + half, yBot = yMid + half + Math.max(120, lanes + 40), yc = top.length ? yMid : yMid + half - ch / 2;
    const nonDist = [], boxOf = new Map();
    // 被拖出群組的設備：不再算在群組裡，另外畫線接回它的上層
    const gone = (id) => { const c = cards.get(id), b = S.moves[pinKey(id)] && m.blocks.find((q) => q.items.some((i) => i.n.id === id)); return !!(b && c && !inZone(boxOf.get(b.id), c)); };
    const stay = (b) => ({ ...b, items: b.items.filter((i) => !gone(i.n.id)) });
    const keep = (v) => { if (!v.b) return v; const b = stay(v.b), ls = mineOf(b, v.e.id); return ls.length ? { ...v, b, ls } : null; };
    const loose = () => m.blocks.flatMap((b) => b.items.flatMap((i) => {
      if (i.depth) return gone(i.n.id) || i.links.some((l) => gone(other(l, i.n.id))) ? connect(cards, i.links) : [];
      return gone(i.n.id) ? solo(cards, b, i) : [];
    }));
    const draw = (row, up) => {
      let x = (total - rowW(row)) / 2;
      for (const o of row) {
        const y = up ? hTop - o.h : yBot, inX = x + 18 + o.gut, dir = up ? -1 : 1, tp = o.c.units.some((u) => u.pair) ? PADT : 0;
        const uy = up ? y + o.h - o.uh - 12 : y + HEAD + 6;
        let ux = x + (o.w - o.uw) / 2;
        for (const u of o.c.units) { placeUnit(cards, frames, u, ux, uy + (u.pair ? 0 : tp)); ux += unitSize(u).w + 26; }
        let ay = up ? uy - o.link : uy + o.uh + o.link, ln = o.lanes;
        for (const b of o.c.blocks) {
          const sh = subH(b, o.inner), sy = up ? ay - sh : ay, text = blockTitle(b, true), first = b === o.c.blocks[0];
          zones.push({ x: inX, y: sy, w: o.inner + 20, h: sh, c: KINDVAR[b.kind], text }); boxOf.set(b.id, zones[zones.length - 1]);
          flow(b, inX + 10, sy + HEAD, o.inner, true);
          const lw = ringed(b) ? textW(bunchText(b, true), 14, 700) : 0;
          if (first) geo.set(b.id, { x: up ? x + o.w / 2 : Math.min(Math.max(inX + tabW(text) + 26, x + o.w / 2), inX + o.inner - 20 - lw), y: up ? sy + sh : sy, dir });
          else { ln -= b.parents.length; geo.set(b.id, { side: true, x: inX, y: sy + 22 + 22, dir, lane: ln, gx: x + 12, from: up ? uy : uy + o.uh }); }
          ay += dir * (sh + 12);
        }
        zones.unshift({ x, y, w: o.w, h: o.h, c: o.c.units.length ? "dist" : "access", text: clip(o.title, o.w - 30, 13, 700) });
        if (!o.c.units.length) nonDist.push({ c: o.c, box: { x, y, w: o.w, h: o.h } });
        x += o.w + 40;
      }
    };
    draw(top, true); draw(bot, false);
    // 核心 + 邊界整組置中：核心在左、邊界在右，中間留走線的空間
    const gut = cores.length && E.cols.length ? 70 + lanesN * 12 : 0, x0 = (total - (cw + (cw ? 48 : 0) + gut + E.w)) / 2, ex = x0 + cw + (cw ? 48 : 0) + gut;
    let cxx = x0 + 24;
    cores.forEach((u, i) => { placeUnit(cards, frames, u, cxx, yc - ch / 2 + HEAD); cxx += cs[i].w + 60; });
    if (cores.length) zones.push({ x: x0, y: yc - ch / 2, w: cw + 48, h: ch, c: "core", text: TIER.core });
    placeEdge(m, E, cards, frames, zones, ex, yMid, 1);
    // 邊界 → 核心 / 匯聚 / 直接接的區塊：走邊界左側的走道，再沿區塊之間的空隙橫走，不穿過任何設備
    const jobs = out.filter((l) => [l.a, l.b].every((id) => cards.get(id) && cards.get(id).style === "std")).map((l) => ({ ls: [l], e: cards.get(isEdge(l.a) ? l.a : l.b), o: cards.get(isEdge(l.a) ? l.b : l.a) }));
    for (const { c } of nonDist) for (const b of c.blocks) {
      const g = geo.get(b.id), ps = b.parents.map((p) => cards.get(p)).sort((p, q) => cx(p) - cx(q));
      ps.forEach((p, i) => { const ls = mineOf(b, p.id); if (ls.length) jobs.push({ ls, b, e: p, o: { x: g.x, y: g.y, w: 0, h: 0 }, tx: g.x + (i - (ps.length - 1) / 2) * 14 }); });
    }
    const coreR = cores.length ? cores[cores.length - 1].nodes.slice(-1)[0].id : "", above = yc - ch / 2;
    const sides = jobs.filter((v) => isEdge(v.e.id)), plain = jobs.filter((v) => !isEdge(v.e.id));
    const lane = () => {
      const list = sides.map(keep).filter(Boolean).sort((p, q) => p.e.y - q.e.y || cx(p.o) - cx(q.o)), per = new Map(), tgt = new Map();
      for (const v of list) for (const [t, k] of [[per, v.e], [tgt, v.o]]) (t.get(k) || t.set(k, []).get(k)).push(v);
      const vg = vpcGroups(list.filter((v) => !v.b).map((v) => v.ls[0]), cards).filter((g) => isEdge(g.me) && !g.ls.some((l) => S.moves[pinKey(l.a)] || S.moves[pinKey(l.b)])), inVg = new Set(vg.flatMap((g) => g.ls));
      const marks = vg.map((g) => { const e = cards.get(g.me), a = per.get(e), ys = a.map((v, i) => [v, e.y + e.h * (i + 1) / (a.length + 1)]).filter(([v]) => g.ls.includes(v.ls[0])).map((q) => q[1]); return markWire({ x: e.x - 12, y: (Math.min(...ys) + Math.max(...ys)) / 2, rx: 5, ry: (Math.max(...ys) - Math.min(...ys)) / 2 + 8, vert: false }, "vpc", g.ls, g.text); });
      return marks.concat(list.map((v, i) => {
        const { ls, e, o } = v, one = ls.length === 1, a = per.get(e), b = tgt.get(o), y1 = e.y + e.h * (a.indexOf(v) + 1) / (a.length + 1), f = (b.indexOf(v) + 1) / (b.length + 1), x2 = v.tx ?? o.x + o.w * (0.3 + 0.6 * f), gx = ex - 26 - (list.length - 1 - i) * 12;
        const done = (pts) => (one && !v.b ? wireOf(poly(pts), ls[0], { ts: [0.5, 0.42, 0.58, 0.34, 0.66, 0.74, 0.26, 0.82], ...(inVg.has(ls[0]) ? { ring: "", text: "" } : {}) }) : Object.assign(poly(pts), { cls: v.b ? "s-w " + KINDVAR[v.b.kind] : lineCls(ls).replace(" warn", ""), links: ls }));
        if (S.moves[pinKey(e.id)] || S.moves[pinKey(o.id)]) return one && !v.b ? connect(cards, ls)[0] || {} : done([[cx(e), cy(e)], [x2, o.y - 30], [x2, o.y]]);
        if (o.id && o.id === coreR) { const y2 = o.y + o.h * f; return done([[e.x, y1], [gx, y1], [gx, y2], [o.x + o.w, y2]]); }
        const isCore = o.n && o.n.tier === "core", down = !isCore && cy(o) > yMid, k = list.length - 1 - i, ly = isCore ? above - 12 - k * 10 : down ? yMid + half + 20 + i * 18 : yMid - half - 14 - k * 18;
        return done([[e.x, y1], [gx, y1], [gx, ly], [x2, ly], [x2, down || isCore ? o.y : o.y + o.h]]);
      }));
    };
    const fromCore = () => {
      const list = m.lines.filter((l) => !both(l) && !sides.some((v) => v.ls[0] === l)), stub = new Map(), key = (l) => S.moves[pinKey(l.a)] || S.moves[pinKey(l.b)];
      const ws = list.map((l) => { const a = cards.get(l.a), b = cards.get(l.b); if (!a || !b) return null; const c = a.n.tier === "core" && b.n.tier === "dist" ? [a, b] : b.n.tier === "core" && a.n.tier === "dist" ? [b, a] : null; return c && !key(l) ? { l, c: c[0], o: c[1] } : null; });
      ws.filter(Boolean).forEach((w) => { w.down = w.o.y > w.c.y; for (const [id, q] of [[w.c.id + w.down, w.o], [w.o.id, w.c]]) (stub.get(id) || stub.set(id, []).get(id)).push([w, cx(q)]); });
      for (const v of stub.values()) v.sort((p, q) => p[1] - q[1]);
      const at = (id, w, c) => { const v = stub.get(id); return c.x + c.w * (0.12 + 0.76 * (v.findIndex((q) => q[0] === w) + 1) / (v.length + 1)); };
      return ws.flatMap((w, i) => {
        if (!w) return connect(cards, [list[i]]);
        const x1 = at(w.c.id + w.down, w, w.c), x2 = at(w.o.id, w, w.o), y1 = w.down ? w.c.y + w.c.h : w.c.y, ys = w.down ? Math.max(y1, yMid + half + 6) : Math.min(y1, yMid - half - 6), y2 = w.down ? w.o.y : w.o.y + w.o.h, g = line(x1, ys, x2, y2);
        return wireOf({ d: `M${x1} ${y1}L${x1} ${ys}L${x2} ${y2}`, at: g.at }, w.l, { ts: [0.5, 0.36, 0.62, 0.25] });
      });
    };
    const direct = () => plain.map(keep).filter(Boolean).map(({ ls, b, e, o, tx }) => ({ d: `M${cx(e)} ${e.y + e.h}L${tx} ${Math.max(e.y + e.h, o.y - HEAD - 14)}L${tx} ${o.y}`, cls: "s-w " + KINDVAR[b.kind], links: ls }));
    // 框內：匯聚 → 每一組存取。第一組直接往下接；其他組走左側走道，從左邊進去
    const inside = () => m.clusters.filter((c) => c.units.length).flatMap((c) => c.blocks.map(stay).filter((b) => b.items.some((i) => !i.depth)).flatMap((b) => {
      const g = geo.get(b.id), ps = b.parents.map((p) => cards.get(p)).filter(Boolean).sort((p, q) => cx(p) - cx(q)), kc = KINDVAR[b.kind], n = ps.length, all = b.items.filter((i) => !i.depth).flatMap((i) => i.links), d = g.dir;
      const out2 = ps.map((p, i) => {
        const off = (i - (n - 1) / 2) * 14, y0 = d > 0 ? p.y + p.h : p.y, links2 = mineOf(b, p.id), cls = `s-w ${kc}`;
        if (!g.side) return { d: `M${cx(p)} ${y0}L${g.x + off} ${g.y - d * 44}L${g.x + off} ${g.y}`, cls, links: links2 };
        const k = g.lane + i, chY = g.from + d * (14 + k * 8), gx = g.gx + k * 11, px = p.x + 22 + k * 7, ye = g.y - d * off;
        return Object.assign(poly([[px, y0], [px, chY], [gx, chY], [gx, ye], [g.x, ye]]), { cls, links: links2 });
      });
      if (ringed(b)) out2.push(g.side ? markWire(markOf(g.x - 15, g.y, n, false, 14), kc, all) : markWire(markOf(g.x, g.y - d * 22, n, true, 14), kc, all, bunchText(b, true)));
      return out2;
    }));
    const rings = () => nonDist.flatMap(({ c }) => c.blocks.map(stay).filter((b) => b.items.some((i) => !i.depth)).filter((b) => ringed(b) && b.parents.length).map((b) => { const g = geo.get(b.id); return markWire(markOf(g.x, g.y - 16, b.parents.length, true, 14), KINDVAR[b.kind], b.items.flatMap((i) => i.links), bunchText(b, true)); }));
    const bottom = Math.max(0, ...[...cards.values(), ...zones].map((c) => c.y + c.h));
    loneRow(m, cards, zones, 0, bottom + 50, total);
    const both = (l) => isEdge(l.a) && isEdge(l.b), pads = lanesN ? [{ x: x0 - (cores.length ? 0 : 30 + lanesN * 12), y: above - 20 - lanesN * 10, w: 1, h: 1 }] : [];
    return { cards, frames, bands, zones, texts, pads, wires: () => connect(cards, m.lines.filter(both), true).concat(lane(), fromCore(), direct(), inside(), rings(), loose()) };
  }

  // ── 版面 4：左右樹狀（一台一列，名稱、型號、Port-channel、兩端 port 都看得到） ──
  function layTree(m) {
    const cards = new Map(), frames = [], bands = [], zones = [], texts = [], geo = new Map(), RW = 668, RH = 27, V = (u) => unitSize(u, true);
    const E = edgeColumns(m, V), cores = m.tierUnits("core"), dists = m.clusters.flatMap((c) => c.units), eIds = idsOf(m.tierUnits("edge")), dw = Math.max(DW, ...dists.map((u) => V(u).w)), cw = Math.max(DW, ...cores.map((u) => V(u).w));
    const X = { edge: 0 };
    X.core = E.cols.length ? labelGap(m, eIds, new Set([...idsOf(cores), ...idsOf(dists)]), 110) : 0;
    X.dist = X.core + (cores.length ? cw + labelGap(m, idsOf(cores), idsOf(dists), 130) : 0);
    X.access = X.dist + (dists.length ? dw + 164 : 0);
    let y = 52;
    for (const c of m.clusters) {
      const y0 = y;
      for (const b of c.blocks) {
        const yb = y;
        y += HEAD;
        for (const cell of b.cells) {
          if (cell.pair) { y += PADT - 4; frames.push(pairFrame(cell.pair, cell.items.slice(0, 2).map((i) => i.n))); }
          cell.items.forEach((it, k) => { const ind = Math.min(it.depth, 3) * 22 + (cell.pair ? 14 : 0); mk(cards, it.n, X.access + 14 + ind, y, RW - ind - (cell.pair ? 14 : 0), RH, "row", { up: it.up, links: it.links }); y += RH + (cell.pair ? (k ? 20 : 14) : 4); });
        }
        y += 8;
        zones.push({ x: X.access, y: yb, w: RW + 28, h: y - yb, c: KINDVAR[b.kind], text: blockTitle(b, true) });
        geo.set(b.id, { rx: X.access - 24, jy: (yb + HEAD + y) / 2 });
        y += 16;
      }
      const dh = c.units.length ? sum(c.units, (u) => V(u).h + 24) - 24 : 0;
      if (y - y0 < dh + 20) y = y0 + dh + 20;
      let dy = (y0 + y - dh) / 2 - 6;
      for (const u of c.units) { placeUnit(cards, frames, u, X.dist, dy, true); dy += V(u).h + 24; }
      y += 18;
    }
    const mid = Math.max(Math.min(Math.max(y, 300) / 2, 430), 52 + E.h / 2 + 10);
    placeEdge(m, E, cards, frames, zones, 0, mid, -1);
    const cl = cores.map((u) => ({ u, w: V(u).h })), skip = m.lines.map((l) => [cards.get(l.a), cards.get(l.b)]).filter(([a, b]) => a && b).map(([a, b]) => (a.x < b.x ? [a, b] : [b, a]))
      .filter(([a, b]) => a.n.tier === "edge" && b.n.tier === "dist").map(([a, b]) => { const x1 = a.x + a.w, w = (b.x - x1) * 0.45; return curve(x1, cy(a), x1 + w, cy(a), b.x - w, cy(b), b.x, cy(b)).at; });
    dodge(cl, skip, 60, mid, [X.core - 10, X.core + cw + 10]).forEach((v, i) => placeUnit(cards, frames, cores[i], X.core, v, true));
    const all = [...cards.values(), ...zones], y1 = Math.min(0, ...all.map((c) => c.y - 40)), yEnd = Math.max(0, ...all.map((c) => c.y + c.h)) + 20, cnt = (t) => m.live.filter((n) => (n.tier || "access") === t).length;
    const colBand = (t, x, w) => { if (cnt(t)) bands.push({ x: x - 16, y: y1, w: w + 32, h: yEnd - y1, name: TIER[t], sub: `${cnt(t)} 台`, c: TIERVAR[t], vert: true }); };
    colBand("edge", -E.w, E.w); colBand("core", X.core, cw); colBand("dist", X.dist, dw); colBand("access", X.access, RW + 28);
    loneRow(m, cards, zones, X.access, yEnd + 30, RW + 28);
    return { cards, frames, bands, zones, texts, fitWidth: true, wires: () => connect(cards, m.lines, true).concat(m.blocks.flatMap((b) => comb(cards, b, geo.get(b.id), true))) };
  }

  // ── 版面 5：放射狀（核心在中間，匯聚一圈，存取在外圈） ──
  function layRadial(m) {
    const cards = new Map(), frames = [], bands = [], zones = [], SW = 168, SH = 36;
    const cores = m.tierUnits("core"), coreN = cores.flatMap((u) => u.nodes);
    coreN.forEach((n, i) => mk(cards, n, -DW / 2, (i - (coreN.length - 1) / 2) * 62 - 22, DW, 44, "std"));
    const sect = m.clusters.map((c) => ({ c, us: c.units, n: Math.max(sum(c.blocks, (b) => b.items.length), c.units.length * 2, 2) }));
    const at = new Map(sect.flatMap((q) => q.c.units.map((u) => [u.id, q])));
    edgeRows(m).flat().forEach((u) => {
      const near = u.nodes.flatMap((n) => m.adj.get(n.id).map(([, o]) => at.get(m.unitOf.get(o.id).id))).find(Boolean) || sect[0] || sect[sect.push({ c: { units: [], blocks: [] }, us: [], n: 0 }) - 1];
      (near.edge = near.edge || []).push(u); at.set(u.id, near);
    });
    sect.forEach((s) => { s.n += (s.edge || []).length * 1.6; });
    const tot = Math.max(sum(sect, (s) => s.n + 1), 6), R1 = Math.max(300, sect.length * 74), R2 = Math.max(R1 + 230, tot * 10.5);
    let a = -Math.PI / 2;
    for (const s of sect) {
      const da = (s.n + 1) / tot * Math.PI * 2, mid = a + da / 2;
      const ds = s.c.units.flatMap((u) => u.nodes);
      ds.forEach((n, i) => {
        const t = mid + (i - (ds.length - 1) / 2) * Math.min(0.5, 200 / R1);
        mk(cards, n, Math.cos(t) * R1 * 1.25 - DW / 2, Math.sin(t) * R1 - 22 + (Math.abs(Math.cos(t)) > 0.8 ? 0 : (i % 2) * 6), DW, 44, "std");
      });
      const items = s.c.blocks.flatMap((b) => b.items).map((it) => ({ n: it.n, up: it.up })).concat((s.edge || []).flatMap((u) => u.nodes.map((n) => ({ n, edge: true }))));
      items.forEach((it, i) => {
        const t = a + da * (i + 1) / (items.length + 1), r = R2 + (i % 3) * 70;
        mk(cards, it.n, Math.cos(t) * r * 1.25 - SW / 2, Math.sin(t) * r - SH / 2, SW, SH, "mini", { up: it.up });
      });
      a += da;
    }
    const all = [...cards.values()], heavy = (c) => (c.style === "mini" ? 1 : 0);
    for (let it = 0, moved = true; it < 200 && moved; it++) {
      moved = false;
      for (let i = 0; i < all.length; i++) for (let j = i + 1; j < all.length; j++) {
        const p = all[i], q = all[j], ox = (p.w + q.w) / 2 + 10 - Math.abs(cx(p) - cx(q)), oy = (p.h + q.h) / 2 + 8 - Math.abs(cy(p) - cy(q));
        if (ox <= 0 || oy <= 0) continue;
        const wp = heavy(p), wq = heavy(q), t = wp + wq || 2, fp = (wp || (wq ? 0 : 1)) / t, fq = (wq || (wp ? 0 : 1)) / t;
        moved = true;
        if (oy < ox) { const s = cy(p) <= cy(q) ? -1 : 1; p.y += s * oy * fp; q.y -= s * oy * fq; } else { const s = cx(p) <= cx(q) ? -1 : 1; p.x += s * ox * fp; q.x -= s * ox * fq; }
      }
    }
    const bottom = Math.max(0, ...[...cards.values()].map((c) => c.y + c.h)), left = Math.min(0, ...[...cards.values()].map((c) => c.x));
    loneRow(m, cards, zones, left, bottom + 50, -2 * left);
    const wires = () => {
      const out = [], vg = vpcGroups(m.lines, cards), inVg = new Set(vg.flatMap((g) => g.ls));
      for (const g of vg) {
        const b = bunch(cards.get(g.me), g.os.map((o) => cards.get(o)), 10, 26);
        g.ls.forEach((l, i) => out.push({ d: b.lines[i].d, cls: lineCls([l]), links: [l] }));
        out.push(markWire(b.mark, "vpc", g.ls, g.text));
      }
      for (const l of m.lines) {
        const p = cards.get(l.a), q = cards.get(l.b);
        if (p && q && !inVg.has(l)) out.push(...(isPeer(l) ? peerWires(l, cx(p), cy(p), cx(q), cy(q)) : [wireOf(line(cx(p), cy(p), cx(q), cy(q)), l, { text: l.manual || isEdge(l.a) || isEdge(l.b) ? linkText(l) : "", ts: [0.5, 0.42, 0.58, 0.34, 0.66, 0.26, 0.74] })]));
      }
      for (const b of m.blocks) for (const it of b.items) {
        const c = cards.get(it.n.id), ls = it.links.filter((l) => cards.get(other(l, it.n.id)));
        if (!c || !ls.length) continue;
        const kind = linkKind(ls), g = bunch(c, ls.map((l) => cards.get(other(l, it.n.id))), 8, 22);
        ls.forEach((l, i) => out.push({ d: kind === "single" ? line(cx(c), cy(c), cx(cards.get(other(l, it.n.id))), cy(cards.get(other(l, it.n.id)))).d : g.lines[i].d, cls: lineCls([l], "thin"), links: [l] }));
        if (kind !== "single") out.push(markWire({ ...g.mark, rx: g.mark.vert ? g.mark.rx - 3 : 4, ry: g.mark.vert ? 4 : g.mark.ry - 3 }, kind, ls));
      }
      return out;
    };
    return { cards, frames, bands, zones, wires };
  }
  const LAY = { tier: layTier, logic: layLogic, block: layBlock, tree: layTree, radial: layRadial };

  // ── 繪製 ──
  let gWire, gHl, gHlText, gText, gNode, gNote, cardEls = new Map(), wireEls = [];
  const inZone = (z, c) => cx(c) > z.x && cx(c) < z.x + z.w && cy(c) > z.y && cy(c) < z.y + z.h;
  const emptyZone = (z) => z.ids.length > 0 && !z.ids.some((id) => inZone(z, scene.cards.get(id)));      // 裡面的設備都被拖走了：不留空框
  // 改完重新排版：其他設備如果整體移動了，手動擺的位置與畫面跟著移一樣多，看起來才不會跑掉
  function redraw(refit) {
    const key = lk() + "|", spots = () => new Map(scene ? [...scene.cards.values()].filter((c) => !S.moves[pinKey(c.id)]).map((c) => [c.id, [c.x, c.y]]) : []), old = redraw.key === key ? spots() : new Map();
    draw(false);
    const d = [...spots()].filter(([id]) => old.has(id)).map(([id, p]) => p.map((v, i) => v - old.get(id)[i])), mid = (i) => d.map((v) => v[i]).sort((a, b) => a - b)[d.length >> 1] || 0, dx = mid(0), dy = mid(1);
    const pins = Object.keys(S.moves).filter((k) => k.startsWith(key)), free = E.notes.some((n) => !n.at && n.layout === lk());
    if ((dx || dy) && (pins.length || free)) {
      for (const k of pins) S.moves[k] = [S.moves[k][0] + dx, S.moves[k][1] + dy];
      E.notes = E.notes.map((n) => (!n.at && n.layout === lk() ? { ...n, x: n.x + dx, y: n.y + dy } : n));
      view.x -= dx * view.k; view.y -= dy * view.k; applyView();
      draw(false);
    }
    if (refit) requestAnimationFrame(fit);
  }
  let basis = null;                                // 這次排版用的畫面大小
  function draw(refit) {
    $("empty").style.display = nodes.length ? "none" : "flex";
    if (!nodes.length) { vp.replaceChildren(); scene = null; histUI(); return; }
    const r = svg.getBoundingClientRect(), m = model();
    basis = S.size || { width: r.width, height: r.height };
    redraw.key = lk() + "|";
    scene = LAY[S.layout](m);
    scene.m = m;
    for (const z of scene.zones) z.ids = [...scene.cards.values()].filter((c) => inZone(z, c)).map((c) => c.id);
    for (const c of scene.cards.values()) { const p = S.moves[pinKey(c.id)]; if (p) [c.x, c.y] = p; }     // 手動拖曳過的位置
    for (const n of m.floats) mk(scene.cards, n, ...S.moves[pinKey(n.id)], DW, cardH(n, 46), "std");
    for (const p of pairs) if (m.floats.some((n) => n.id === p.a || n.id === p.b) && scene.cards.has(p.a) && scene.cards.has(p.b)) scene.frames.push(pairFrame(p, [byId.get(p.a), byId.get(p.b)]));
    // 接到手動擺放設備的線：兩端都有自己的卡片時和其他連線同一套畫法；邏輯簡圖的合併卡片直接拉一條
    const alone = (l) => scene.cards.has(l.a) && scene.cards.has(l.b);
    const base = scene.wires, loose = () => connect(scene.cards, m.floatLines.filter(alone), S.layout === "tree").concat(m.floatLines.filter((l) => !alone(l)).map((l) => {
      const a = cardOf(l.a), b = cardOf(l.b);
      return a && b && a !== b ? wireOf(line(...rim(a, b), ...rim(b, a)), l) : {};
    }));
    scene.wires = () => base().concat(loose(), m.mgmt.map((l) => {
      const a = cardOf(l.a), b = cardOf(l.b);
      return a && b && a !== b ? Object.assign(line(cx(a), cy(a), cx(b), cy(b)), { cls: "s-w mgmt", links: [l] }) : {};
    }));
    render();
    if (refit) requestAnimationFrame(fit);
    sideUI(m); statsUI(); histUI(); chip();
  }
  function frameBox(f) {                           // 配對框跟著設備走；兩台被拉開太遠就不畫框（peer-link 還在）
    const cs = f.of.map((id) => scene.cards.get(id)).filter(Boolean), [l, t, r, b] = f.pad;
    const x = Math.min(...cs.map((c) => c.x)) - l, y = Math.min(...cs.map((c) => c.y)) - t;
    const o = { x, y, w: Math.max(...cs.map((c) => c.x + c.w)) + r - x, h: Math.max(...cs.map((c) => c.y + c.h)) + b - y };
    o.far = o.w * o.h > 2.6 * (sum(cs, (c) => c.w * c.h) + (o.w + o.h) * 26);
    return o;
  }
  function render() {
    vp.replaceChildren(); cardEls = new Map();
    const gBack = el("g", {}, vp); gWire = el("g", {}, vp); const gTop = el("g", {}, vp); gHl = el("g", {}, vp); gNode = el("g", {}, vp); gText = el("g", {}, vp); gHlText = el("g", {}, vp); gNote = el("g", {}, vp);
    scene.fixed = [];                              // 文字要避開的區塊標題
    for (const b of scene.bands) {
      const g = el("g", { style: `--c:var(--${b.c})` }, gBack);
      el("rect", { class: "s-band", x: b.x, y: b.y, width: b.w, height: b.h, rx: 10 }, g);
      if (b.vert) {
        el("rect", { class: "s-lane", x: b.x, y: b.y, width: b.w, height: 34, rx: 10 }, g); el("rect", { class: "s-lanebar", x: b.x, y: b.y, width: b.w, height: 5, rx: 2.5 }, g);
        el("text", { class: "s-bandname", x: b.x + 14, y: b.y + 25 }, g, b.name); el("text", { class: "s-bandsub", x: b.x + 14 + textW(b.name, 17, 700) + 10, y: b.y + 25 }, g, b.sub);
      } else {
        el("rect", { class: "s-lane", x: b.x, y: b.y, width: LANE, height: b.h, rx: 10 }, g); el("rect", { class: "s-lanebar", x: b.x, y: b.y, width: 6, height: b.h, rx: 3 }, g);
        const ty = b.y + Math.min(b.h / 2, 90);
        el("text", { class: "s-bandname", x: b.x + 20, y: ty - 2 }, g, b.name); el("text", { class: "s-bandsub", x: b.x + 20, y: ty + 18 }, g, b.sub);
        scene.fixed.push([b.x, b.y, b.x + LANE, b.y + b.h]);
      }
    }
    scene.zoneEls = [];
    for (const z of scene.zones) {                 // 功能區塊：淡底框 + 有底色的標題
      const w = tabW(z.text), g = el("g", { style: `--c:var(--${z.c})` }, gBack), t = el("g", { style: `--c:var(--${z.c})` }, gTop);
      el("rect", { class: "s-zone", x: z.x, y: z.y, width: z.w, height: z.h, rx: 10 }, g);
      el("rect", { class: "s-tab", x: z.x, y: z.y, width: w, height: 22, rx: 7 }, t); const label = el("text", { class: "s-tabtext", x: z.x + 10, y: z.y + 16 }, t, z.text);
      scene.zoneEls.push({ z, w, label, els: [g, t] });
    }
    scene.frameEls = scene.frames.map((f) => ({ f, box: el("rect", { class: "s-frame " + f.cls, rx: 12 }, gBack), t: el("text", { class: `s-frametext inband ${f.cls}` }, gTop, f.text), w: textW(f.text, 13, 600) }));
    for (const t of scene.texts || []) { el("text", { class: t.cls, x: t.x, y: t.y }, gTop, t.text); scene.fixed.push([t.x, t.y - 13, t.x + textW(t.text, 13, 600), t.y + 4]); }
    for (const c of scene.cards.values()) cardEls.set(c.id, drawCard(gNode, c));
    wires(); highlight();
  }
  // 線與線交叉：畫在上層的那一條在交叉點拱起來（像電路圖的跨線），看得出兩條線沒有相接。
  // 接點（一條線的端點落在另一條線上，例：主幹與分支）不是交叉；被設備蓋住的地方不用畫
  const HOP = 8;
  function flat(d) {                               // 路徑 → 折線點（曲線取樣）
    const pts = [];
    for (const m of d.matchAll(/([MLCQ])([^MLCQ]+)/g)) {
      const v = m[2].trim().split(/[\s,]+/).map(Number), [x, y] = pts[pts.length - 1] || [0, 0];
      if (m[1] === "C") for (let i = 1; i <= 24; i++) { const t = i / 24, u = 1 - t, f = (p, a, b, q) => u * u * u * p + 3 * u * u * t * a + 3 * u * t * t * b + t * t * t * q; pts.push([f(x, v[0], v[2], v[4]), f(y, v[1], v[3], v[5])]); }
      else if (m[1] === "Q") for (let i = 1; i <= 4; i++) { const t = i / 4, u = 1 - t, f = (p, a, q) => u * u * p + 2 * u * t * a + t * t * q; pts.push([f(x, v[0], v[2]), f(y, v[1], v[3])]); }
      else pts.push([v[0], v[1]]);
    }
    return pts;
  }
  function hops(list, solid, under = []) {         // under：墊在下面的線（只被跨過，自己不拱）；回傳拱的位置，環與文字會讓開
    const own = list.filter((w) => w.d).length, spots = [], P = list.filter((w) => w.d).concat(under).map((w) => {
      const p = flat(w.d), s = [0];
      for (let i = 1; i < p.length; i++) s[i] = s[i - 1] + Math.hypot(p[i][0] - p[i - 1][0], p[i][1] - p[i - 1][1]);
      const xs = p.map((q) => q[0]), ys = p.map((q) => q[1]);
      return { w, p, s, len: s[s.length - 1], box: [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)], at: [], stiff: /peer|\bka\b|\bha\b/.test(w.cls || "") };
    });
    const free = (a, q) => (a.stiff ? 0 : Math.min(HOP, q - 1, a.len - q - 1)), inner = (a, q) => q > 4 && q < a.len - 4;
    const put = (a, q, x, y) => { a.at.push([q, free(a, q)]); spots.push([x, y]); };
    for (let i = 1; i < P.length; i++) for (let j = 0; j < Math.min(i, own); j++) {
      const [a, b] = i < own ? [P[i], P[j]] : [P[j], P[i]];
      if (i >= own && a.w.links && b.w.links && a.w.links.some((l) => b.w.links.includes(l))) continue;       // 黃線和它自己原本的那條線
      if (a.box[0] > b.box[2] || b.box[0] > a.box[2] || a.box[1] > b.box[3] || b.box[1] > a.box[3]) continue;
      for (let u = 1; u < a.p.length; u++) {
        const [x1, y1] = a.p[u - 1], [x2, y2] = a.p[u], dx = x2 - x1, dy = y2 - y1;
        for (let v = 1; v < b.p.length; v++) {
          const [x3, y3] = b.p[v - 1], [x4, y4] = b.p[v], ex = x4 - x3, ey = y4 - y3, den = dx * ey - dy * ex;
          if (Math.abs(den) < 1e-6) continue;
          const t = ((x3 - x1) * ey - (y3 - y1) * ex) / den, r = ((x3 - x1) * dy - (y3 - y1) * dx) / den;
          if (t < 0 || t > 1 || r < 0 || r > 1) continue;
          const qa = a.s[u - 1] + t * (a.s[u] - a.s[u - 1]), qb = b.s[v - 1] + r * (b.s[v] - b.s[v - 1]), x = x1 + dx * t, y = y1 + dy * t;
          if (!inner(a, qa) || !inner(b, qb) || solid.some((q) => x > q[0] && x < q[2] && y > q[1] && y < q[3])) continue;
          if (i >= own || free(a, qa) >= Math.min(HOP, free(b, qb))) put(a, qa, x, y); else put(b, qb, x, y);      // 上層的線離端點太近放不下，就由下層的線拱
        }
      }
    }
    for (const a of P) if (a.at.length) a.w.hop = arch(a);
    return spots;
  }
  function arch({ p, s, at }) {                    // 在 at（沿線距離）的位置把線換成半圓；靠太近的併成一個長拱
    const iv = [], pos = (q) => { let i = 1; while (i < s.length - 1 && s[i] < q) i++; const t = (q - s[i - 1]) / (s[i] - s[i - 1] || 1); return [p[i - 1][0] + (p[i][0] - p[i - 1][0]) * t, p[i - 1][1] + (p[i][1] - p[i - 1][1]) * t]; };
    for (const [q, r] of at.sort((x, y) => x[0] - y[0])) { const l = iv[iv.length - 1]; if (l && q - r < l[1] + 3) l[1] = Math.max(l[1], q + r); else iv.push([q - r, q + r]); }
    let d = `M${p[0][0]} ${p[0][1]}`, k = 1;
    for (const [q0, q1] of iv) {
      while (k < p.length && s[k] < q0) { d += `L${p[k][0]} ${p[k][1]}`; k++; }
      const [x1, y1] = pos(q0), [x2, y2] = pos(q1), dx = x2 - x1, dy = y2 - y1, L = Math.hypot(dx, dy) || 1, nx = dy / L, ny = -dx / L;
      const up = ny < -0.2 || (ny <= 0.2 && nx > 0) ? 1 : -1, r = Math.min(HOP, L / 2), sw = up > 0 ? 1 : 0, ux = dx / L, uy = dy / L, X = nx * up * r, Y = ny * up * r;      // 一律往上拱；直的線往右拱
      d += `L${x1} ${y1}A${r} ${r} 0 0 ${sw} ${x1 + ux * r + X} ${y1 + uy * r + Y}L${x2 - ux * r + X} ${y2 - uy * r + Y}A${r} ${r} 0 0 ${sw} ${x2} ${y2}`;      // 連續跨好幾條：兩端圓角、中間平行，像一座橋
      while (k < p.length && s[k] <= q1) k++;
    }
    for (; k < p.length; k++) d += `L${p[k][0]} ${p[k][1]}`;
    return d;
  }
  const cardBoxes = (on = () => true) => [...scene.cards.values()].filter(on).map((c) => [c.x - 2, c.y - 2, c.x + c.w + 2, c.y + c.h + 2]);
  function wires() {
    gWire.replaceChildren(); gText.replaceChildren(); wireEls = [];
    const fixed = scene.fixed.slice();
    for (const { z, w, label, els } of scene.zoneEls) {
      const gone = emptyZone(z);
      if (z.lone) label.textContent = loneText(z.ids.filter((id) => inZone(z, scene.cards.get(id))).length);
      els.forEach((e) => { e.style.display = gone ? "none" : ""; }); if (!gone) fixed.push([z.x, z.y, z.x + w, z.y + 22]);
    }
    for (const o of scene.frameEls) {
      const b = frameBox(o.f);
      o.box.style.display = o.t.style.display = b.far ? "none" : "";
      for (const [k, v] of [["x", b.x], ["y", b.y], ["width", b.w], ["height", b.h]]) o.box.setAttribute(k, v);
      o.t.setAttribute("x", b.x + 12); o.t.setAttribute("y", b.y + 16);
      if (!b.far) fixed.push([b.x + 12, b.y + 3, b.x + 12 + o.w, b.y + 20]);
    }
    drawNotes();
    for (const n of E.notes) { const b = noteBox(n); if (b) fixed.push([b.x, b.y, b.x + b.w, b.y + b.h]); }
    scene.titles = fixed;
    const all = scene.wires(), labels = all.filter((w) => w.text), spots = hops(all, cardBoxes());
    all.forEach((w) => { if (w.ring) w.clear = spots; });
    const solid = fixed.concat(cardBoxes());
    settle(labels, solid.concat(all.filter((w) => w.mark).map(({ mark: k }) => [k.x - k.rx - 1, k.y - k.ry - 1, k.x + k.rx + 1, k.y + k.ry + 1])));
    // 文字放不下時，環也要避開設備，才看得到
    const spot = (w) => { for (const t of [0.5, 0.42, 0.58, 0.34, 0.66, 0.26, 0.74, 0.18, 0.82]) { const [x, y, a] = w.at(t); if (!nearHop(w, x, y) && !solid.some((q) => x + 9 > q[0] && x - 9 < q[2] && y + 9 > q[1] && y - 9 < q[3])) return [x, y, a]; } return w.at(0.5); };
    const ring = (g, cls, x, y, rx, ry, a) => el("ellipse", { class: "s-ring " + cls, cx: x, cy: y, rx, ry, transform: a != null ? `rotate(${a} ${x} ${y})` : "" }, g);
    for (const w of all) {
      const ids = new Set((w.links || []).flatMap((l) => [l.a, l.b]));
      if (w.d) {
        const g = el("g", {}, gWire);
        el("path", { class: w.cls, d: w.hop || w.d }, g);
        const hit = el("path", { class: "s-hit", d: w.d }, g);
        el("title", {}, hit, w.links.length > 6 ? `${w.links.length} 組連線（點存取交換器看細節）` : w.links.flatMap((l) => l.ports.map((p) => portLine(l, p))).join("\n"));
        hit.addEventListener("click", (e) => {
          e.stopPropagation();
          if (tool === "note" || tool === "device") placeAt(e); else select(editing && w.links.length === 1 && w.links[0].manual ? { edit: w.links[0].id } : { links: w.links });
        });
        wireEls.push({ g, ids, links: w.links, d: w.d });
      }
      if (w.mark) wireEls.push({ ids, links: w.links, g: ring(gWire, w.mark.cls, w.mark.x, w.mark.y, w.mark.rx, w.mark.ry) });
      if (!w.at || (!w.text && !w.ring)) continue;
      const [x, y, ang] = w.pos && !w.pos.hide ? [w.pos.x, w.pos.y, w.pos.ang] : spot(w);
      if (w.ring) wireEls.push({ ids, links: w.links, g: ring(gWire, w.ring, x, y, 5, /peer/.test(w.cls) ? 11 : 9, ang) });
      if (w.pos && !w.pos.hide) wireEls.push({ ids, links: w.links, g: el("text", { class: `s-t ${w.tcls || ""}${/ warn/.test(w.cls) ? " warn" : ""}`, x: w.pos.tx, y: w.pos.ty, "text-anchor": w.pos.anchor }, gText, w.text) });
    }
    for (const [id, g] of cardEls) { const c = scene.cards.get(id); g.setAttribute("transform", `translate(${c.x} ${c.y})`); }
  }
  const portLine = (l, p) => `${byId.get(l.a).label} ${p.a}${p.pa ? `（${p.pa}）` : ""} ↔ ${byId.get(l.b).label} ${p.b}${p.pb ? `（${p.pb}）` : ""}`;
  function pills(g, ids, x, y) {
    for (const [c, n] of endsOf(ids)) { const s = `${PILL[c]} ${n}`; el("text", { class: "s-pill", x, y, style: `--c:var(--${c})` }, g, s); x += textW(s, 11.5, 600) + 10; }
  }
  const badgeOf = (n) => (n.ha ? "HA" : n.units > 1 ? `×${n.units}` : "");
  const haRole = (n) => { const p = pairOf(n.id); return p && p.kind === "HA" && p.roles[0] ? ` · ${p.roles[p.a === n.id ? 0 : 1]}` : ""; };
  function drawCard(parent, c) {
    const n = c.n, main = n || c.b.items[0].n;
    const color = c.b ? "--access" : "--" + cat(main);
    const g = el("g", { class: "s-node " + (n ? n.kind : ""), style: `--c:var(${color})` }, parent);
    const icon = ICON[main.role] || ICON.switch, up = c.up;
    if (c.b && c.b.items.length > 1) { el("rect", { class: "s-back", x: 8, y: -8, width: c.w, height: c.h, rx: 10 }, g); el("rect", { class: "s-back", x: 4, y: -4, width: c.w, height: c.h, rx: 10 }, g); }
    el("rect", { class: "s-card", width: c.w, height: c.h, rx: c.style === "row" ? 6 : 9 }, g);
    const upCls = up ? "s-sub " + (up.warn ? "warn" : up.kind) : "";
    const upTxt = up ? (up.warn ? "⚠ " : "") + up.text : "";
    if (c.style === "std" || c.style === "acc" || c.style === "tile") {
      const std = c.style === "std", tile = c.style === "tile", tx = std ? 34 : 10, y1 = tile ? 17 : 19, y2 = tile ? 32 : 36;
      if (std) el("path", { class: "s-icon", d: icon, transform: "translate(8 13)" }, g);
      const mark2 = n.ha && pairOf(n.id) && pairOf(n.id).kind === "HA" ? "" : badgeOf(n), badge = mark2 ? 28 : 0;
      el("text", { class: "s-name", x: tx, y: y1 }, g, clip(n.label, c.w - tx - 8 - badge, 14, 600));
      const uw = up ? textW(upTxt, 11.5, up.warn ? 600 : 400) + 8 : 0;
      el("text", { class: "s-sub", x: tx, y: y2 }, g, clip(c.sub || n.sub + haRole(n), c.w - tx - 6 - uw, 11.5));
      if (up) el("text", { class: upCls, x: c.w - 8, y: y2, "text-anchor": "end" }, g, upTxt);
      if (badge) { el("rect", { class: "s-badge", x: c.w - 32, y: y1 - 12, width: 25, height: 15, rx: 7.5 }, g); el("text", { class: "s-badgetext", x: c.w - 19.5, y: y1 - 1, "text-anchor": "middle" }, g, mark2); }
      pills(g, [n.id], tx, y2 + 16);
    } else if (c.style === "mini") {
      el("text", { class: "s-name", x: 9, y: 16 }, g, clip(n.label, c.w - 16, 14, 600));
      el("text", { class: up ? upCls : "s-sub", x: 9, y: 30 }, g, clip(up ? upTxt : n.sub + haRole(n), c.w - 16, 11.5));
    } else if (c.style === "row") {
      el("text", { class: "s-name", x: 10, y: 18 }, g, clip(n.label, 172, 14, 600));
      if (n.units > 1) { el("rect", { class: "s-badge", x: 186, y: 6, width: 25, height: 15, rx: 7.5 }, g); el("text", { class: "s-badgetext", x: 198.5, y: 17, "text-anchor": "middle" }, g, `×${n.units}`); }
      el("text", { class: "s-sub", x: 220, y: 18 }, g, clip(n.sub, 100, 11.5));
      el("text", { class: upCls, x: 326, y: 18 }, g, clip(upTxt, 124, 11.5));
      const e = endsOf([n.id]), ports = (c.links || []).flatMap((l) => l.ports.map((p) => (l.a === n.id ? `${p.a} → ${p.b}` : `${p.b} → ${p.a}`))).join("、");
      const pw = e.length ? sum(e, ([k, v]) => textW(`${PILL[k]} ${v}`, 11.5, 600) + 10) : 0;
      el("text", { class: "s-sub", x: 456, y: 18 }, g, clip(ports, c.w - 464 - pw, 11.5));
      if (pw) pills(g, [n.id], c.w - pw, 18);
    } else {                                       // 邏輯簡圖：一組存取交換器合成一張卡
      const its = c.b.items, tx = 40, mods = new Map(), phys = sum(its, (i) => i.n.units || 1);
      its.forEach((i) => mods.set(i.n.sub, (mods.get(i.n.sub) || 0) + 1));
      el("path", { class: "s-icon", d: icon, transform: "translate(10 11) scale(1.15)" }, g);
      el("text", { class: "s-name", x: tx, y: 24, style: "font-size:15px" }, g, its.length === 1 ? clip(its[0].n.label, c.w - tx - 8, 15, 600) : c.b.pairs ? `${c.b.pairs} ×${its.length}（${c.b.cells.length} 對）` : `存取交換器 ×${its.length}`);
      el("text", { class: "s-sub", x: tx, y: 41 }, g, clip([...mods].sort((a, b) => b[1] - a[1]).map(([k, v]) => (its.length === 1 ? k : `${k} ×${v}`)).join("、"), c.w - tx - 8, 11.5));
      el("text", { class: "s-sub", x: tx, y: 57 }, g, phys > its.length ? `含 Stack 成員共 ${phys} 台` : "");
      el("text", { class: "s-sub " + c.b.kind, x: tx, y: phys > its.length ? 73 : 57 }, g, !c.b.parents.length ? noUp(c.b) : c.b.kind === "vpc" && c.b.parents.length === 1 ? "vPC 上行（只看到 1 台上層）" : KINDTEXT[c.b.kind]);
      pills(g, its.map((i) => i.n.id), tx, 88);
    }
    el("title", {}, g, n ? `${n.label}\n${n.sub}${up ? "\n" + up.text : ""}` : "點一下看清單");
    drag(g, c);
    return g;
  }

  // ── 縮放 / 平移 / 拖曳 ──
  const applyView = () => vp.setAttribute("transform", `translate(${view.x} ${view.y}) scale(${view.k})`);
  function bounds() {
    if (!scene) return null;
    const r = E.notes.map(noteBox).filter(Boolean).map((b) => [b.x, b.y, b.x + b.w, b.y + b.h]);
    for (const c of scene.cards.values()) r.push([c.x, c.y - 6, c.x + c.w, c.y + c.h]);
    for (const b of [...scene.bands, ...scene.zones.filter((z) => !emptyZone(z)), ...(scene.pads || []), ...scene.frames.map(frameBox).filter((q) => !q.far)]) r.push([b.x, b.y, b.x + b.w, b.y + b.h]);
    return r.length ? [Math.min(...r.map((x) => x[0])), Math.min(...r.map((x) => x[1])), Math.max(...r.map((x) => x[2])), Math.max(...r.map((x) => x[3]))] : null;
  }
  const room = () => { const r = svg.getBoundingClientRect(), p = panel.classList.contains("show") && r.width > 760 ? panel.offsetWidth + 20 : 0; return { width: Math.max(200, r.width - p), height: r.height }; };   // 扣掉右側資訊卡
  function fit() {
    const b = bounds();
    if (!b) return;
    stopGlide();
    const r = room(), [x0, y0, x1, y1] = [b[0] - 20, b[1] - 16, b[2] + 20, b[3] + 16];
    const kw = r.width / (x1 - x0), k = scene.fitWidth ? Math.min(1.15, kw) : Math.min(1.4, Math.max(0.05, Math.min(kw, r.height / (y1 - y0))));
    view.k = k; view.x = (r.width - (x1 - x0) * k) / 2 - x0 * k;
    view.y = Math.max(0, (r.height - (y1 - y0) * k) / 2) - y0 * k;
    applyView();
  }
  const cardOf = (id) => scene.cards.get(id) || [...scene.cards.values()].find((c) => c.b && c.b.items.some((i) => i.n.id === id));
  // 平滑移動畫面；途中有其他操作就停在當下，系統設定減少動態時直接到位
  let glide = null;
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  function moveTo(to) {
    stopGlide();
    if (still.matches || document.hidden) { Object.assign(view, to); return applyView(); }
    const from = { ...view }, t0 = performance.now(), step = (now) => {
      const p = Math.min(1, Math.max(0, (now - t0) / 240)), e = 1 - (1 - p) ** 3;
      for (const k of ["x", "y", "k"]) view[k] = from[k] + (to[k] - from[k]) * e;
      applyView(); glide = p < 1 ? { to, id: requestAnimationFrame(step) } : null;
    };
    glide = { to, id: requestAnimationFrame(step) };
  }
  function stopGlide(jump) { if (!glide) return; cancelAnimationFrame(glide.id); if (jump) { Object.assign(view, glide.to); applyView(); } glide = null; }
  // 把設備移到畫面中央（扣掉右側資訊卡）；minK：太小時放大到看得清楚（搜尋用），不給就維持目前縮放
  function centerOn(id, minK = 0) {
    const c = cardOf(id), r = room(), k = Math.max(view.k, minK);
    if (c) moveTo({ k, x: r.width / 2 - cx(c) * k, y: r.height / 2 - cy(c) * k });
  }
  svg.addEventListener("wheel", (e) => {
    e.preventDefault(); stopGlide();
    const r = svg.getBoundingClientRect(), mx = e.clientX - r.left, my = e.clientY - r.top;
    const k = Math.min(3, Math.max(0.05, view.k * Math.exp(-e.deltaY * 0.0015)));
    view.x = mx - (mx - view.x) * (k / view.k); view.y = my - (my - view.y) * (k / view.k); view.k = k; applyView();
  }, { passive: false });
  let pan = null;
  svg.addEventListener("pointerdown", (e) => {
    if (e.button || e.target.closest(".s-node") || e.target.closest(".s-hit")) return;
    stopGlide(); pan = { sx: e.clientX, sy: e.clientY, x: view.x, y: view.y, moved: false };
    svg.classList.add("panning"); svg.setPointerCapture(e.pointerId);
  });
  svg.addEventListener("pointermove", (e) => {
    if (!pan) return;
    const dx = e.clientX - pan.sx, dy = e.clientY - pan.sy;
    if (Math.abs(dx) + Math.abs(dy) > 3) pan.moved = true;
    view.x = pan.x + dx; view.y = pan.y + dy; applyView();
  });
  svg.addEventListener("pointercancel", () => { pan = null; svg.classList.remove("panning"); });
  svg.addEventListener("pointerup", (e) => { if (pan && !pan.moved) { if (tool === "note" || tool === "device") placeAt(e); else if (!tool) select(null); } pan = null; svg.classList.remove("panning"); });
  function drag(g, c) {
    let d = null;
    const name = () => (c.n ? c.n.label : "這組交換器");
    g.addEventListener("pointerdown", (e) => {
      if (e.button) return;                        // 右鍵、中鍵不是拖曳
      e.stopPropagation(); stopGlide(); gNode.appendChild(g);     // 正在看的設備放到最上層，不被其他設備蓋住
      d = { sx: e.clientX, sy: e.clientY, x: c.x, y: c.y, moved: false }; g.setPointerCapture(e.pointerId);
    });
    g.addEventListener("pointermove", (e) => {
      if (!d) return;
      const dx = (e.clientX - d.sx) / view.k, dy = (e.clientY - d.sy) / view.k;
      if (!d.moved && Math.abs(dx) + Math.abs(dy) > 4 / view.k) { d.moved = true; mark(); }
      if (d.moved) { c.x = d.x + dx; c.y = d.y + dy; S.moves[pinKey(c.id)] = [c.x, c.y]; wires(); highlight(); }
    });
    const free = () => c.n && (c.n.kind === "manual" || !c.n.raw) && !scene.m.floats.some((n) => n.id === c.id);       // 第一次拖曳的手動設備：放開後不再參與排版，馬上重排，畫面才會和存檔一致
    g.addEventListener("pointercancel", () => { d = null; });
    g.addEventListener("pointerup", () => { if (d && d.moved) { if (free()) redraw(false); moved = name(); histUI(); chip(); } else if (d && !(tool && tapCard(c))) { select(c.n ? { node: c.n } : { card: c }); if (!editing) centerOn(c.n ? c.n.id : c.id); } d = null; });
  }

  // ── 選取 / 搜尋：選到的設備畫出它實際的每一條線與兩端 port ──
  const hay = new Map();                           // 每台設備可以搜尋的文字
  function indexText() {
    hay.clear();
    for (const n of nodes) hay.set(n.id, [n.label, n.sub, ...(n.info || []).map((r) => r[1])].join(" ").toLowerCase());
    for (const g of D.ends) for (const p of g.parents) if (hay.has(p)) hay.set(p, hay.get(p) + " " + g.members.map((m) => `${m.name} ${m.ip} ${m.mac}`).join(" ").toLowerCase());
  }
  const cardIds = (c) => (c.n ? [c.n.id] : c.b.items.map((i) => i.n.id));
  // 從 p 的中心往 o 的中心走，碰到 p 邊緣的那一點
  const rim = (p, o) => { const dx = cx(o) - cx(p), dy = cy(o) - cy(p), t = Math.min(p.w / 2 / Math.max(1e-6, Math.abs(dx)), p.h / 2 / Math.max(1e-6, Math.abs(dy))); return [cx(p) + dx * t, cy(p) + dy * t]; };
  function highlight() {
    if (!scene) return;
    gHl.replaceChildren(); gHlText.replaceChildren();
    const q = query.trim().toLowerCase(), card = selected && (selected.node ? cardOf(selected.node.id) : selected.card ? scene.cards.get(selected.card.id) : null);
    const mineIds = new Set(selected && selected.node ? [selected.node.id] : card ? cardIds(card) : []), sel = mineIds.size > 0;
    const mine = sel ? links.filter((l) => mineIds.has(l.a) !== mineIds.has(l.b)) : [], hot = new Set(!selected ? [] : selected.edit ? links.filter((l) => l.id === selected.edit) : selected.links || []);
    const near = new Set([...mineIds, ...mine.flatMap((l) => [l.a, l.b])]);
    for (const [id, g] of cardEls) {
      const ids = cardIds(scene.cards.get(id)), match = q && ids.some((i) => hay.get(i).includes(q));
      g.classList.toggle("sel", ids.some((i) => mineIds.has(i))); g.classList.toggle("match", !!match); g.classList.toggle("pick", ids.includes(from));
      g.classList.toggle("s-dim", !!((q && !match) || (sel && !ids.some((i) => near.has(i)))));
    }
    const paint = (on) => { for (const w of wireEls) { const y = !!w.links && w.links.length > 0 && on(w.links); w.g.classList.toggle("hot", y); w.g.classList.toggle("s-dim", !y && !!(sel || q)); } };
    paint((ls) => hot.size > 0 && ls.every((l) => hot.has(l)));
    if (!card) return;
    // 依「自己這端的 Port-channel」分組：同一組的線（vPC 會接到兩台）進設備前併攏，用環框起來，和圖上的 Port-channel 圖樣一樣
    const groups = new Map(), labels = [], yellow = [], onlyMgmt = mine.filter((l) => l.mgmt).length * 2 > mine.length;
    for (const l of mine) {
      if (l.mgmt && !scene.m.mgmt.includes(l) && !onlyMgmt) continue;      // 管理線沒打開就不畫（資訊卡裡有列）；管理交換器例外
      const f = mineIds.has(l.a), me = f ? l.a : l.b, o = cardOf(f ? l.b : l.a);
      if (!o || o === card) continue;
      for (const b of l.bundles) {
        const lag = isLag(b), po = f ? b.a || b.b : b.b || b.a, key = !lag ? "s|" + o.id : mineIds.size > 1 ? "po" : "po|" + (o.b ? o.id : po);
        const g = groups.get(key) || groups.set(key, { lag, po, me, n: 0, vpc: "", proto: b.proto, srcs: new Map() }).get(key);
        const e = g.srcs.get(o.id) || g.srcs.set(o.id, { o, n: 0, ports: [] }).get(o.id);
        g.n += b.n; e.n += b.n; e.ls = (e.ls || new Set()).add(l); g.vpc = g.vpc || b.vpc;
        e.ports.push(...l.ports.filter((p) => (lag ? (b.a && p.pa === b.a) || (b.b && p.pb === b.b) : !p.pa && !p.pb)).filter((p) => p.a !== "—" || p.b !== "—").map((p) => (f ? `${p.a} ↔ ${p.b}` : `${p.b} ↔ ${p.a}`)));
      }
    }
    if (!groups.size && card.b) { const up = new Set(card.b.items.flatMap((i) => i.links)); paint((ls) => ls.some((l) => up.has(l))); }      // 串接在同一張合併卡片裡：改亮整張卡的上行
    // 接很多組的設備（Leaf / Spine）：把圖上原本的線和環直接變黃，不再疊幾十條斜線；圖上沒畫的線（例：管理線）才另外畫
    const busy = groups.size > 4, shown = new Set(busy ? wireEls.flatMap((w) => w.links || []) : []);
    if (busy) paint((ls) => ls.some((l) => mineIds.has(l.a) !== mineIds.has(l.b)));
    for (const g of groups.values()) {
      const es = [...g.srcs.values()].filter((e) => ![...e.ls].every((l) => shown.has(l)));
      if (!es.length) continue;
      const text = (e) => [...new Set(e.ports)].slice(0, 4).join("、") + (e.ports.length > 4 ? "…" : "");
      if (!g.lag) {
        for (const e of es) {
          const geo = line(...rim(card, e.o), ...rim(e.o, card));
          yellow.push({ d: geo.d, links: [...e.ls] });
          labels.push({ text: text(e), at: geo.at, ts: [0.55, 0.68, 0.42, 0.8, 0.3], px: 13, weight: 600 });
        }
        continue;
      }
      const lots = mineIds.size > 1 || es.some((e) => e.o.b), list = es.flatMap((e) => Array(lots ? 1 : Math.min(3, Math.max(1, e.n))).fill(e));
      const b = bunch(card, list.map((e) => e.o), 12, 40), k = b.mark;
      b.lines.forEach((w) => yellow.push({ d: w.d, links: es.flatMap((e) => [...e.ls]) }));
      el("ellipse", { class: "s-hlring", cx: k.x, cy: k.y, rx: k.rx, ry: k.ry }, gHlText);
      const name = lots ? `${g.vpc ? "vPC" : "Port-channel"} · ${g.n} 條線` : [g.vpc ? `vPC ${g.vpc} ·` : "", g.po, g.proto, g.n > 1 ? `×${g.n}` : ""].filter(Boolean).join(" ");
      labels.unshift({ text: name, at: () => [k.x, k.y, k.vert ? 90 : 0], ts: [0], off: k.vert ? k.rx : k.ry, px: 13, weight: 600 });
      if (!lots) es.forEach((e) => labels.push({ text: text(e), at: b.lines[list.indexOf(e)].at, ts: [0.45, 0.32, 0.6, 0.2, 0.75], px: 13, weight: 600 }));
    }
    hops(yellow, cardBoxes((c) => cardIds(c).some((i) => near.has(i))), wireEls.filter((w) => w.d && !w.g.classList.contains("hot")));
    yellow.forEach((w) => el("path", { class: "s-hl", d: w.hop || w.d }, gHl));
    if (labels.length > 24) return;
    settle(labels, scene.titles.concat(cardBoxes((c) => cardIds(c).some((i) => near.has(i)))));      // 變淡的設備不用避開
    labels.forEach((w) => { if (!w.pos.hide) el("text", { class: "s-hltext", x: w.pos.tx, y: w.pos.ty, "text-anchor": w.pos.anchor }, gHlText, w.text); });
  }

  // ── 資訊卡 ──
  function table(rows, head) {
    const t = h("table");
    if (head) { const tr = h("tr"); head.forEach((c) => { const th = h("th", c); if (c.length > 14) th.style.whiteSpace = "normal"; tr.appendChild(th); }); t.appendChild(tr); }
    for (const r of rows) { const tr = h("tr"); r.forEach((c, i) => { const td = h(i === 0 && !head ? "th" : "td"); if (c instanceof Node) td.append(c); else td.textContent = c; tr.appendChild(td); }); t.appendChild(tr); }
    return t;
  }
  const go = (n) => { const a = h("a", n.label, "go"); a.onclick = () => { select({ node: n }); centerOn(n.id); }; return a; };
  const two = (top, sub) => { const d = h("div"); d.append(top); if (sub) d.append(h("small", sub)); return d; };       // 上下兩行：資訊卡變窄，名稱與 port 疊在一起

  const btn = (text, fn) => { const b = h("button", text, "btn"); b.type = "button"; b.onclick = fn; return b; };
  function copyBtn(head, rows) {
    const b = btn("複製（可貼到 Excel）", async () => {
      const text = [head, ...rows].map((r) => r.map((c) => (c instanceof Node ? c.textContent : c)).join("\t")).join("\n");
      try { await navigator.clipboard.writeText(text); } catch (e) { const ta = h("textarea"); ta.value = text; document.body.appendChild(ta); ta.select(); document.execCommand("copy"); ta.remove(); }
      b.textContent = "已複製";
    });
    return b;
  }
  const poText = (p, flip) => { const [x, y] = flip ? [p.pb, p.pa] : [p.pa, p.pb]; return x && y && x !== y ? `${x} ⇄ ${y}` : x || y || "—"; };
  function notes(ls) {
    for (const t of new Set(ls.flatMap(notesOf))) panel.appendChild(h("div", "⚠ " + t, "note"));
    for (const t of new Set(ls.flatMap((l) => l.ports.flatMap((p) => p.info)))) panel.appendChild(h("div", "ⓘ " + t, "info"));
  }
  const LISTS = {
    links: ["設備間連線", ["A 端", "Port", "Po", "B 端", "Port", "vPC", "說明"], () => links.flatMap((l) => l.ports.map((p) => {
      const b = l.bundles.find((x) => (p.pa && x.a === p.pa) || (p.pb && x.b === p.pb));
      return [byId.get(l.a).label, p.a, poText(p), byId.get(l.b).label, p.b, b ? (b.peer_link ? "peer-link" : b.vpc || (b.mlag ? "是" : "")) : "", [...p.notes, ...p.info].join("；")];
    }))],
    pairs: ["vPC / HA", ["類型", "Domain / 模式", "A 端", "角色", "B 端", "角色", "狀態", "判斷依據"], () => pairs.map((p) => [p.kind + (p.sure === false ? "（待確認）" : ""), p.domain || p.mode || "", byId.get(p.a).label, p.roles[0], byId.get(p.b).label, p.roles[1], p.status, p.why || "show vpc / show vsx"])],
    ends: ["AP / 電話 / 終端", ["類別", "名稱", "平台", "IP", "接在"], () => D.ends.filter((g) => g.cat !== "mac").flatMap((g) => g.members.map((x) => [CAT[g.cat], x.name, x.platform, x.ip, x.port]))],
    mac: ["只有 MAC（無法識別）", ["MAC", "接在"], () => D.ends.filter((g) => g.cat === "mac").flatMap((g) => g.members.map((x) => [x.name, x.port]))],
  };
  function select(s) {
    selected = s;
    if (s && s.node && !byId.has(s.node.id)) selected = s = null;
    panel.replaceChildren(); panel.className = s ? "show" : ""; panel.scrollTop = 0;
    highlight();
    if (!s) return;
    const x = h("button", "×", "close"); x.type = "button"; x.title = "關閉"; x.onclick = () => select(null); panel.appendChild(x);
    if (s.edit) form(s.edit);
    else if (s.node) {
      const n = byId.get(s.node.id), mine = links.filter((l) => l.a === n.id || l.b === n.id);
      panel.appendChild(h("h3", n.label));
      panel.appendChild(h("div", `${CAT[cat(n)]} · ${n.kind === "managed" ? "有 Log" : n.kind === "manual" ? "手動加上的設備" : "未收 Log（由鄰居的 CDP / LLDP 得知）"}`, "kind"));
      if (editing) editNode(n);
      if (!editing || n.kind !== "manual") panel.appendChild(table(n.info));
      const pr = pairOf(n.id), act0 = h("div", null, "actions");
      if (pr) { const o = byId.get(pr.a === n.id ? pr.b : pr.a), d = h("div", `${pairText(pr)}：對端 `, "info"); d.append(go(o), pr.kind === "HA" ? `（依據：${pr.why}${pr.sure ? "" : "；加收 get system ha status 可確認"}）` : ""); panel.appendChild(d); }
      if (S.focus !== n.id && mine.length) { const b = btn("只看這台和相連設備", () => { change(() => { S.focus = n.id; }); select({ node: n }); }); b.id = "focus-btn"; act0.append(b); panel.appendChild(act0); }
      if (n.role === "switch" && n.kind !== "manual") {
        const act = h("div", null, "actions"), seg = h("div", null, "seg");
        act.append(h("span", "層級", "lbl"));
        for (const t of TIERS) { const b = h("button", TIER[t].split(" / ")[0]); b.title = { edge: "Edge", core: "Core / Spine", dist: "Distribution / Leaf", access: "Access" }[t]; b.type = "button"; b.setAttribute("aria-pressed", n.tier === t); b.onclick = () => { if (n.tier !== t) { change(() => { n.tier = t; delete S.moves[pinKey(n.id)]; }); select({ node: n }); } }; seg.append(b); }
        act.append(seg, h("span", n.tier !== n.tier0 ? "手動調整" : n.tier_why || "", "info")); panel.appendChild(act);
      }
      if (mine.length) {
        panel.appendChild(h("h4", `設備間連線（${sum(mine, (l) => l.ports.length)}）`));
        const rows = [];
        for (const l of mine.slice().sort((p, q) => natural(byId.get(other(p, n.id)).label, byId.get(other(q, n.id)).label))) {
          const f = l.b === n.id;
          for (const p of l.ports) { const b = l.bundles.find((v) => (p.pa && v.a === p.pa) || (p.pb && v.b === p.pb)); rows.push([f ? p.b : p.a, two(go(byId.get(other(l, n.id))), f ? p.a : p.b), two(p.ka ? "keepalive" : poText(p, f), b && b.vpc ? `vPC ${b.vpc}` : b && b.peer_link ? "peer-link" : "")]); }
        }
        panel.appendChild(table(rows, ["本端", "對端 / port", "Port-channel"]));
        notes(mine);
      }
      for (const g of D.ends.filter((e) => e.parents.includes(n.id))) {
        panel.appendChild(h("h4", `${CAT[g.cat]}（${g.members.length}）`));
        panel.appendChild(table(g.members.map((x2) => (g.cat === "mac" ? [x2.name, x2.port] : [two(x2.name, x2.ip || x2.platform), x2.port])), [g.cat === "mac" ? "MAC" : "名稱 / IP", "接在"]));
      }
    } else if (s.card) {
      const c = s.card, ns = c.b.items.map((i) => i.n);
      panel.appendChild(h("h3", ns.length === 1 ? ns[0].label : `存取交換器 ×${ns.length}`));
      panel.appendChild(h("div", blockTitle(c.b), "kind"));
      panel.appendChild(table(ns.map((n) => { return [two(go(n), n.sub + (n.units > 1 ? ` ×${n.units}` : "")), c.b.items.find((i) => i.n === n).up.text]; }), ["設備 / 型號", "上行"]));
    } else if (s.links) {
      const ls = s.links, one = ls.length === 1;
      panel.appendChild(h("h3", one ? `${byId.get(ls[0].a).label} ↔ ${byId.get(ls[0].b).label}` : `${ls.length} 組連線`));
      panel.appendChild(h("div", `${sum(ls, (l) => l.ports.length)} 條線${one && linkText(ls[0]) ? " · " + linkText(ls[0]) : ""}${one && isPeer(ls[0]) ? " · peer-link" : ""}`, "kind"));
      panel.appendChild(one ? table(ls[0].ports.map((p) => [p.a, p.ka ? "keepalive" : poText(p), p.b, p.proto + (p.both ? "" : "（單端）")]), [byId.get(ls[0].a).label, "Port-channel", byId.get(ls[0].b).label, "來源"])
        : table(ls.flatMap((l) => l.ports.map((p) => [two(go(byId.get(l.a)), p.a), two(go(byId.get(l.b)), p.b), poText(p)])), ["A 端 / port", "B 端 / port", "Po"]));
      notes(ls);
    } else if (s.list) {
      panel.classList.add("wide");
      const [title, head, fn] = LISTS[s.list], rows = fn(), act = h("div", null, "actions"), seg = h("div", null, "seg");
      for (const [k, v] of Object.entries(LISTS)) { const b = h("button", v[0]); b.type = "button"; b.setAttribute("aria-pressed", k === s.list); b.onclick = () => select({ list: k }); seg.append(b); }
      panel.appendChild(h("h3", title)); act.append(seg, copyBtn(head, rows)); panel.appendChild(act);
      panel.appendChild(h("div", `${rows.length} 筆` + (s.list === "mac" ? "：鄰居只送 MAC（沒有名稱、平台、描述），多半是電腦網卡自己送的 LLDP；可到該 port 用 show mac address-table 追查" : ""), "kind"));
      panel.appendChild(table(rows, head));
    } else if (s.notice) {
      panel.appendChild(h("h3", s.notice.title)); panel.appendChild(h("div", s.notice.text, "text"));
      panel.appendChild(table(s.notice.ids.map((id) => { const n = byId.get(id); return [two(go(n), n.sub), (n.info.find((r) => r[0] === "管理 IP" || r[0] === "IP") || [])[1] || ""]; }), ["設備 / 型號", "IP"]));
    } else if (s.names) {
      panel.appendChild(h("h3", s.title)); panel.appendChild(h("div", s.hint, "kind"));
      panel.appendChild(table(s.names.map((v) => [v])));
    }
  }

  // ── 編輯：補上 Log 看不到的設備（關閉 CDP / LLDP、沒收 Log）、連線與註解 ──
  // 手動加的連線轉成和 Log 解析結果一樣的格式，排版、環、高亮、清單、匯出都共用同一套；圖上用點劃線區分
  const ADD = { router: ["路由器 / 電信 / Internet（Router / ISP）", "edge"], firewall: ["防火牆（Firewall）", "edge"], wan: ["邊界 / WAN 交換器（Edge / WAN Switch）", "edge"],
                core: ["核心交換器（Core / Spine）", "core"], dist: ["匯聚交換器（Distribution / Leaf）", "dist"], access: ["存取交換器（Access Switch）", "access"],
                wlc: ["無線控制器（WLC）", "edge"], device: ["其他設備（Server、NVR、IP-PBX…）", "access"] };
  const LINK = [["single", "單線（Single Link）"], ["lag", "Port-channel（LAG / LACP）"], ["ha", "HA 備援（High Availability）"]];
  function asNode(r) {
    const role = r.cat === "wan" || TIERS.includes(r.cat) ? "switch" : r.cat;
    return { id: r.id, label: r.label || "（未命名）", sub: r.sub, kind: "manual", role, raw: ADD[r.cat][1], units: 1, ha: false, info: [["型號 / 說明", r.sub], ["管理 IP", r.ip]].filter((x) => x[1]) };
  }
  function asLink(r, vpc) {
    const list = (t) => t.split(/[,，、;；]/).map((x) => x.trim()).filter(Boolean), A = list(r.pa), B = list(r.pb), n = Math.max(1, r.n, A.length, B.length);
    const pa = r.lag ? r.poA || (r.poB ? "" : "Port-channel") : "", pb = r.lag ? r.poB : "", info = [`手動加上的${r.ha ? " HA " : ""}連線${r.text ? "：" + r.text : ""}`];
    const bundle = (k) => ({ a: pa, b: pb, n: k, proto: "", vpc: "", mlag: vpc, peer_link: false });
    return { id: r.id, a: r.a, b: r.b, manual: true, ha: !!r.ha, text: r.text, mgmt: false, lag_known: true, bundles: r.lag ? [bundle(n)] : Array.from({ length: n }, () => bundle(1)),
             ports: Array.from({ length: n }, (_, i) => ({ a: A[i] || "—", b: B[i] || "—", pa, pb, proto: "手動", both: true, nodata: true, ka: false, notes: [], info })) };
  }
  function sync() {                                // E → nodes / links
    const po = new Map(), key = (id, name) => id + "|" + name.toLowerCase();       // 同一台的同一個 Po 接到兩台不同設備 = vPC
    for (const r of E.links) if (r.lag) for (const [me, name, to] of [[r.a, r.poA, r.b], [r.b, r.poB, r.a]]) if (name) po.set(key(me, name), (po.get(key(me, name)) || new Set()).add(to));
    const many = (id, name) => !!name && po.get(key(id, name)).size > 1;
    nodes.splice(D.nodes.length, Infinity, ...E.nodes.map(asNode));
    links.splice(D.links.length, Infinity, ...E.links.map((r) => asLink(r, r.lag && (many(r.a, r.poA) || many(r.b, r.poB)))));
    byId.clear(); nodes.forEach((n) => byId.set(n.id, n));
    // 手動 HA 線 = 兩台互為備援。Log 只判斷到「可能是 HA」的同一對，改成已確認；已經和別台配對的只畫線
    pairs.splice(0, Infinity, ...D.pairs.filter((p) => p.sure !== false || !E.links.some((r) => r.ha && joins(p, r.a, r.b))));
    for (const r of E.links) if (r.ha && !pairOf(r.a) && !pairOf(r.b)) pairs.push({ id: "p" + r.id, a: r.a, b: r.b, kind: "HA", sure: true, manual: true, roles: ["", ""], status: "", why: "手動加上" });
    // Log 裡沒有任何連線的設備沒有層級：接上手動連線後，防火牆 / 路由器放邊界，交換器放存取
    const joined = new Set(E.links.flatMap((r) => [r.a, r.b]));
    for (const n of nodes) { const t = n.raw || (joined.has(n.id) ? (n.role === "switch" ? "access" : "edge") : ""); if (n.tier === n.tier0) n.tier = t; n.tier0 = t; }
    indexText();
  }
  let editing = false, tool = "", from = "", rubber = null, file = null;       // tool：link / ha / device / note；from：拉線時先點的那一台；file：儲存過的檔案，之後直接更新
  const content = () => JSON.stringify([E, S.moves, tiers()]);
  const unsaved = () => editing && content() !== saved;
  const tip = (t) => { $("edit-tip").textContent = t; };
  const TIPS = { "": "拖曳設備可調整位置；點手動加上的連線、設備或註解可以修改、刪除", link: "點第一台設備（Esc 取消）", ha: "點 HA 的第一台設備（Esc 取消）", device: "在圖上點一下要放的位置（Esc 取消）",
                 note: "點設備：註解跟著那台設備走；點空白處：註解只出現在目前的版面（Esc 取消）" };
  function setTool(t, id = "") {
    tool = t; from = id;
    if (rubber) { rubber.remove(); rubber = null; }
    for (const b of document.querySelectorAll("[data-tool]")) b.setAttribute("aria-pressed", b.dataset.tool === t);
    svg.classList.toggle("placing", !!t);
    tip(id ? `再點要和 ${byId.get(id).label} 相連的設備（Esc 取消）` : TIPS[t]);
    highlight();
  }
  function setEditing(on) {
    editing = on;
    if (on) S.size = S.size || basis;
    $("edit-bar").hidden = !on; $("edit-btn").textContent = on ? "結束編輯" : "編輯"; $("edit-btn").classList.toggle("on", on); $("edit-btn").setAttribute("aria-pressed", on);
    document.body.classList.toggle("editing", on);
    setTool(""); select(null);
  }
  function edit(fn) { mark(); fn(); sync(); redraw(false); }
  const newId = () => "u" + (1 + Math.max(0, ...[...E.nodes, ...E.links, ...E.notes].map((x) => Number(x.id.slice(1)))));
  const put = (list, id, v) => { E[list] = E[list].map((x) => (x.id === id ? { ...x, ...v } : x)); };
  const toMap = (e) => { const r = svg.getBoundingClientRect(); return [(e.clientX - r.left - view.x) / view.k, (e.clientY - r.top - view.y) / view.k]; };
  function placeAt(e) {                            // 在空白處（或線上）點一下：放設備或註解
    const [x, y] = toMap(e), id = newId();
    if (tool === "note") { addNote({ id, text: "註解", at: "", layout: lk(), x, y }); return; }
    edit(() => { E.nodes = [...E.nodes, { id, cat: "router", label: "新設備", sub: "", ip: "" }]; S.off.delete("router"); S.moves[pinKey(id)] = [x - CW / 2, y - CH / 2]; });
    setTool(""); select({ node: byId.get(id) }); focusForm();
  }
  function tapCard(c) {                            // 選了工具後點設備；回傳 true = 已處理，不用開資訊卡
    const id = c.n ? c.n.id : c.b.items[0].n.id;
    if (tool === "note") addNote({ id: newId(), text: "註解", at: id, layout: "", ...beside(cardOf(id)) });
    else if (tool === "link" || tool === "ha") {
      if (!c.n && c.b.items.length > 1) tip("這張卡片是好幾台合成的，請先換到其他版面再拉線");
      else if (!from) setTool(tool, id);
      else if (from !== id) {
        const r = { id: newId(), a: from, b: id, pa: "", pb: "", poA: "", poB: "", lag: false, ha: tool === "ha", n: 1, text: "" };
        edit(() => { E.links = [...E.links, r]; });
        setTool(tool); select({ edit: r.id });
        tip(`已加上${r.ha ? " HA " : ""}連線，右邊可以填 port 與說明；要再拉一條就點下一台（Esc 結束）`);
      }
    } else return false;
    return true;
  }
  function addNote(n) { edit(() => { E.notes = [...E.notes, n]; }); setTool(""); select({ edit: n.id }); focusForm(); }
  // 註解的大小與位置；目前版面不顯示時回傳 null
  function wrapText(text) {
    return text.split("\n").flatMap((row) => {
      const out = [];
      let s = "";
      for (const ch of row) {
        if (s && textW(s + ch, 13) > 230) { const k = /[!-~]/.test(ch) ? s.lastIndexOf(" ") + 1 : 0; out.push(k ? s.slice(0, k) : s); s = k ? s.slice(k) : ""; }      // 英文在空白處換行
        s += ch;
      }
      return out.concat(s);
    });
  }
  function noteBox(n) {
    const c = n.at ? cardOf(n.at) : null;
    if (n.at ? !c : n.layout !== lk()) return null;
    const lines = wrapText(n.text);
    return { c, lines, x: n.x + (c ? c.x : 0), y: n.y + (c ? c.y : 0), w: Math.max(24, ...lines.map((t) => textW(t, 13))) + 20, h: lines.length * 19 + 11 };
  }
  function beside(c) {                             // 新註解放在設備旁邊：依序試右、左、上、下，選第一個不會壓到其他設備的位置
    const w = 130, hh = 50, at = [[c.w + 24, 0], [-w - 24, 0], [0, -hh - 24], [0, c.h + 24]], boxes = cardBoxes((o) => o !== c);
    const p = at.find(([x, y]) => !boxes.some((q) => c.x + x < q[2] && c.x + x + w > q[0] && c.y + y < q[3] && c.y + y + hh > q[1])) || at[0];
    return { x: p[0], y: p[1] };
  }
  function drawNotes() {
    gNote.replaceChildren();
    for (const { id } of E.notes) {
      const box = () => noteBox(E.notes.find((n) => n.id === id)), b = box();
      if (!b) continue;
      const tie = b.c ? el("path", { class: "s-noteline" }, gNote) : null, g = el("g", { class: "s-noteg" }, gNote);
      el("rect", { class: "s-note", width: b.w, height: b.h, rx: 6 }, g);
      b.lines.forEach((t, i) => el("text", { class: "s-notetext", x: 10, y: 19 + i * 19 }, g, t));
      const place = () => {
        const q = box();
        g.setAttribute("transform", `translate(${q.x} ${q.y})`);
        if (tie) tie.setAttribute("d", line(...rim(q, q.c), ...rim(q.c, q)).d);
      };
      place();
      let d = null;
      g.addEventListener("pointerdown", (e) => {
        if (!editing || e.button) return;          // 沒有在編輯：當成空白處，可以拖曳畫面
        e.stopPropagation(); stopGlide();
        const n = E.notes.find((x) => x.id === id);
        d = { sx: e.clientX, sy: e.clientY, x: n.x, y: n.y, moved: false }; g.setPointerCapture(e.pointerId);
      });
      g.addEventListener("pointermove", (e) => {
        if (!d) return;
        const dx = (e.clientX - d.sx) / view.k, dy = (e.clientY - d.sy) / view.k;
        if (!d.moved && Math.abs(dx) + Math.abs(dy) > 4 / view.k) { d.moved = true; mark(); }
        if (d.moved) { put("notes", id, { x: d.x + dx, y: d.y + dy }); place(); }
      });
      g.addEventListener("pointercancel", () => { d = null; });
      g.addEventListener("pointerup", () => { const x = d; d = null; if (x && x.moved) { wires(); highlight(); histUI(); chip(); } else if (x) select({ edit: id }); });
    }
  }
  svg.addEventListener("pointermove", (e) => {     // 拉線：先點的設備到滑鼠之間的預覽線
    if (!from || !cardOf(from)) return;
    const c = cardOf(from), [x, y] = toMap(e);
    rubber = rubber || el("path", { class: "s-hl" }, vp);
    rubber.setAttribute("d", line(cx(c), cy(c), x, y).d);
  });

  // ── 編輯用的表單（放在右側資訊卡） ──
  const focusForm = () => { const f = panel.querySelector(".form input, .form textarea"); if (f) { f.focus(); f.select(); } };
  function field(box, name, tag, value, fn, attrs = {}) {
    const f = Object.assign(h(tag), attrs);
    if (tag === "select") for (const [k, t] of attrs.list) { const o = h("option", t); o.value = k; f.append(o); }
    f.value = value; f.setAttribute("aria-label", name);
    f.addEventListener("change", () => fn(f.value.trim(), f));
    if (tag !== "textarea") box.append(h("span", name));
    box.append(f);
    return f;
  }
  function delBtn(text, fn) { const b = btn(text, () => { edit(fn); select(null); }); b.classList.add("del"); return b; }
  function form(id) {
    const r = E.links.find((x) => x.id === id), n = E.notes.find((x) => x.id === id), box = h("div", null, "form"), act = h("div", null, "actions");
    if (n) {
      panel.append(h("h3", "註解"), h("div", n.at ? `跟著 ${byId.get(n.at).label}` : "只出現在目前的版面", "kind"), box, act);
      let typed = false;                           // 邊打邊更新圖上的文字；一次輸入只記一筆復原
      const f = field(box, "註解內容", "textarea", n.text, () => { typed = false; });
      f.addEventListener("input", () => { if (!typed) { typed = true; mark(); histUI(); } put("notes", id, { text: f.value }); wires(); highlight(); });
      act.append(delBtn("刪除註解", () => { E.notes = E.notes.filter((x) => x.id !== id); }));
    } else if (r) {
      const upd = (k) => (v) => edit(() => put("links", id, { [k]: v }));
      panel.append(h("h3", r.ha ? "手動 HA 連線" : "手動連線"), h("div", `${byId.get(r.a).label} ↔ ${byId.get(r.b).label}`, "kind"), box, act);
      field(box, "類型", "select", r.ha ? "ha" : r.lag ? "lag" : "single", (v) => { edit(() => put("links", id, { lag: v === "lag", ha: v === "ha" })); select({ edit: id }); }, { list: LINK });
      field(box, "線數", "input", r.n, (v, f) => { const k = Math.min(16, Math.max(1, Math.round(Number(v)) || 1)); f.value = k; upd("n")(k); }, { type: "number", min: 1, max: 16 });
      for (const [e, k, po] of [[r.a, "pa", "poA"], [r.b, "pb", "poB"]]) {
        box.append(h("b", byId.get(e).label));
        field(box, "Port", "input", r[k], upd(k), { placeholder: "多個用逗號分開" });
        if (r.lag) field(box, "Po 編號", "input", r[po], upd(po), { placeholder: "例：Po10" });
      }
      box.append(h("b", "說明"));
      field(box, "標在線上", "input", r.text, upd("text"), { placeholder: "例：專線 100M" });
      act.append(delBtn("刪除連線", () => { E.links = E.links.filter((x) => x.id !== id); }));
    }
  }
  function editNode(n) {                           // 編輯時，設備資訊卡最上面的按鈕與欄位
    const act = h("div", null, "actions"), r = E.nodes.find((x) => x.id === n.id);
    if (r) {
      const box = h("div", null, "form"), upd = (k) => (v) => edit(() => { put("nodes", n.id, { [k]: v }); if (k === "cat") S.off.delete(v); });
      panel.append(box);
      field(box, "名稱", "input", r.label, upd("label"));
      field(box, "類型", "select", r.cat, upd("cat"), { list: Object.entries(ADD).map(([k, v]) => [k, v[0]]) });
      field(box, "型號 / 說明", "input", r.sub, upd("sub"));
      field(box, "管理 IP", "input", r.ip, upd("ip"));
    }
    act.append(btn("從這台拉線", () => { select(null); setTool("link", n.id); }), btn("拉 HA 線", () => { select(null); setTool("ha", n.id); }), btn("加註解", () => { const c = cardOf(n.id); tool = "note"; tapCard(c); }));
    if (r) act.append(delBtn("刪除設備", () => {
      E.nodes = E.nodes.filter((x) => x.id !== n.id); E.links = E.links.filter((x) => x.a !== n.id && x.b !== n.id); E.notes = E.notes.filter((x) => x.at !== n.id);
      for (const k of Object.keys(S.moves)) if (k.endsWith("|" + n.id)) delete S.moves[k];
      if (S.focus === n.id) S.focus = "";
    }));
    panel.append(act);
  }

  // ── 儲存與套用：編輯內容放在 HTML 自己的資料裡，重新開啟後可以繼續改 ──
  function pageHtml() {
    const copy = BLANK.cloneNode(true), data = JSON.stringify({ ...JSON.parse(RAW), edit: { ...state(), focus: "" } });
    copy.querySelector("#topo-data").textContent = data.replace(/</g, "\\u003c");       // 避免註解裡有 HTML 標籤時，頁面的程式提早結束
    return "<!DOCTYPE html>\n" + copy.outerHTML;
  }
  const download = (text, type, name) => { const a = h("a"); a.href = URL.createObjectURL(new Blob([text], { type })); a.download = name; document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 60000); };
  async function saveHtml() {
    const text = pageHtml(), now = content(), here = location.protocol === "file:" ? decodeURIComponent(location.pathname.split("/").pop()) : "", name = here || `${document.title}.html`;
    // Chrome / Edge 可以直接寫回選定的檔案（選原本的檔名就是更新它），之後再按就不用重選；其他瀏覽器改用下載
    if (window.showSaveFilePicker) try {
      file = file || await window.showSaveFilePicker({ suggestedName: name, types: [{ description: "HTML", accept: { "text/html": [".html", ".htm"] } }] });
      const w = await file.createWritable();
      await w.write(text); await w.close();
      saved = now; tip(`已儲存 ${file.name}`);
      return;
    } catch (e) { file = null; if (e.name === "AbortError") return; }
    download(text, "text/html", name); saved = now; tip("已下載編輯後的 HTML（在瀏覽器的下載資料夾）");
  }
  function applyOld(text) {                        // 把舊圖的編輯套到這次的圖：設備用名稱對應（同一台在兩次解析的編號可能不同）
    const box = new DOMParser().parseFromString(text, "text/html").getElementById("topo-data");
    let old = null;
    try { old = JSON.parse(box.textContent); } catch (e) { /* 不是拓樸圖：下面提示 */ }
    if (!old || !old.edit) return tip("這個檔案沒有編輯過的內容，請選用「儲存 HTML」存下來的拓樸圖");
    const ed = old.edit, add = ed.add, byName = new Map(D.nodes.map((n) => [n.label.toLowerCase(), n.id])), to = new Map(add.nodes.map((n) => [n.id, n.id]));
    for (const n of [...old.nodes, ...add.nodes]) if (byName.has(n.label.toLowerCase())) to.set(n.id, byName.get(n.label.toLowerCase()));
    const has = (ls, a, b) => ls.some((l) => joins(l, a, b));
    const both = add.links.filter((l) => to.has(l.a) && to.has(l.b)), known = both.filter((l) => !l.ha && has(D.links, to.get(l.a), to.get(l.b)) && !has(old.links, l.a, l.b));
    const notes = add.notes.filter((n) => !n.at || to.has(n.at)), lost = add.links.length - both.length + add.notes.length - notes.length;
    const key = (k) => { const p = k.lastIndexOf("|"); return to.has(k.slice(p + 1)) && !k.includes("@") ? k.slice(0, p + 1) + to.get(k.slice(p + 1)) : ""; };
    mark();
    load({ ...ed, focus: "", tiers: ed.tiers.filter(([id]) => to.has(id)).map(([id, t]) => [to.get(id), t]), moves: Object.fromEntries(Object.entries(ed.moves).map(([k, v]) => [key(k), v]).filter(([k]) => k)),
           add: { nodes: add.nodes.filter((n) => to.get(n.id) === n.id), links: both.filter((l) => !known.includes(l)).map((l) => ({ ...l, a: to.get(l.a), b: to.get(l.b) })), notes: notes.map((n) => ({ ...n, at: n.at && to.get(n.at) })) } });
    save(); select(null); draw(true);
    tip(["已套用舊圖的編輯", known.length ? `${known.length} 條連線這次 Log 已解析得到，不再用手動的` : "", lost ? `${lost} 項找不到對應的設備，沒有套用` : ""].filter(Boolean).join("；"));
  }
  $("edit-btn").addEventListener("click", () => setEditing(!editing));
  for (const b of document.querySelectorAll("[data-tool]")) b.addEventListener("click", () => setTool(tool === b.dataset.tool ? "" : b.dataset.tool));
  $("save-btn").addEventListener("click", saveHtml);
  $("import-btn").addEventListener("click", () => $("import-file").click());
  $("import-file").addEventListener("change", async (e) => { const f = e.target.files[0]; e.target.value = ""; if (f) applyOld(await f.text()); });
  window.addEventListener("beforeunload", (e) => { if (unsaved()) { e.preventDefault(); e.returnValue = ""; } });
  // 網頁版的「下載」「另開視窗」在外層頁面：由這裡提供編輯後的內容（沒改過回傳 null）
  window.topoEdit = { unsaved, html: () => (content() === opened ? null : pageHtml()), saved: () => { saved = content(); } };

  // ── 左側面板：版面 / 網路設備 / 端點 / 連線 / 提醒 ──
  const plural = (list, n = 2) => list.slice(0, n).join("、") + (list.length > n ? ` 等 ${list.length} 台` : "");
  function sideUI(m) {
    const box = $("side"), keep = document.activeElement && box.contains(document.activeElement) ? document.activeElement.dataset.k : "";
    const count = Object.fromEntries(Object.keys(CAT).map((c) => [c, 0]));
    nodes.forEach((n) => { count[cat(n)]++; });
    D.ends.forEach((g) => { count[g.cat] += g.members.length; });
    const sec = (title, small, acts, body) => {
      const s = h("section", null, "sec"), t = h("h2", title); t.append(h("small", small || ""));
      for (const [text, k, fn] of acts) { const b = h("button", text); b.type = "button"; b.dataset.k = k; b.onclick = fn; t.append(b); }
      s.append(t, ...body); return s;
    };
    const tg = (k, text, num, on, color, fn) => {
      const b = h("button", null, "tg"); b.type = "button"; b.dataset.k = k; b.setAttribute("aria-pressed", on); b.title = on ? "點一下隱藏" : "點一下顯示"; if (color) b.style.setProperty("--c", `var(--${color})`);
      const t = h("span", text); if (EN[k]) t.append(h("small", EN[k])); b.append(h("i"), t, h("span", String(num), "n"), h("span", null, "sw")); b.onclick = fn; return b;
    };
    const al = (text, fn, bad) => { const b = h("button", null, "al" + (bad ? " bad" : "")); b.type = "button"; b.append(h("i"), h("span", text)); b.onclick = fn; return b; };
    const flip = (set, k) => () => { if (set.has(k)) set.delete(k); else set.add(k); };
    const lay = h("div", null, "lay");
    for (const [k, name, d] of LAYOUTS) {
      const b = h("button"), ic = document.createElementNS(NS, "svg"); b.type = "button"; b.dataset.layout = b.dataset.k = k; b.setAttribute("aria-pressed", S.layout === k);
      ic.setAttribute("viewBox", "0 0 34 24"); el("path", { d }, ic); const t = h("span", name); t.append(h("small", EN[k])); b.append(ic, t);
      b.onclick = () => { if (S.layout !== k) change(() => { S.layout = k; }); }; lay.append(b);
    }
    const devs = Object.keys(CAT).filter((c) => count[c] && !ENDS.includes(c)), ends = ENDS.filter((c) => count[c]), ext = nodes.filter((n) => n.kind === "external").length;
    const dev = (c) => tg(c, CAT[c], count[c], !S.off.has(c), c, () => change(flip(S.off, c)));
    const end = (c) => tg(c, c === "mac" ? "只有 MAC 的鄰居" : CAT[c], count[c], !S.off.has(c), c, () => change(flip(S.off, c), { refit: false }));
    const setAll = (cs, on, o) => () => change(() => { cs.forEach((c) => (on ? S.off.delete(c) : S.off.add(c))); if (cs === devs && on) S.src.clear(); }, o);
    const quiet = { refit: false }, out = [sec("版面", "", [], [lay])];
    out.push(sec("網路設備", `${nodes.length} 台`, [["全部顯示", "dev-on", setAll(devs, true)]], devs.map(dev).concat(ext ? [tg("external", "未收 Log 的設備", ext, !S.src.has("external"), "", () => change(flip(S.src, "external")))] : [])));
    if (ends.length) out.push(sec("端點", "標在交換器上", [["全開", "end-on", setAll(ends, true, quiet)], ["全關", "end-off", setAll(ends, false, quiet)]], ends.map(end)));
    const ln = [];
    if (m.cross.length) ln.push(tg("cross", "存取層的其他連線", m.cross.length, m.cross_on, "single", () => change(() => { S.cross = !m.cross_on; }, quiet)));
    if (mgmtN) ln.push(tg("mgmt", "帶外管理線 mgmt", mgmtN, S.mgmt, "wlc", () => change(() => { S.mgmt = !S.mgmt; }, quiet)));
    if (ln.length) out.push(sec("連線", "", [], ln));
    const w = [];
    if (D.stats.warn) w.push(al(`${D.stats.warn} 條連線需注意`, () => select({ links: links.filter((l) => notesOf(l).length) }), true));
    D.notices.filter((x) => !(x.kind === "ha" && x.ids.length && x.ids.every((id) => pairs.some((p) => p.manual && (p.a === id || p.b === id))))).forEach((x) => w.push(al(x.title, () => select({ notice: x }))));
    if (D.no_neighbor.length) w.push(al(`${plural(D.no_neighbor, 1)} 沒有鄰居資料`, () => select({ names: D.no_neighbor, title: "沒有鄰居資料的設備", hint: "Cisco 加收 show cdp neighbors detail、show lldp neighbors detail；AOS-CX 加收 show lldp neighbor-info detail；FortiGate 不用另外收，對端交換器的 show lldp neighbors detail 看得到它就能畫出連線。設備關閉 CDP / LLDP 時，按上方「編輯」自己拉線" })));
    if (D.no_lag.length) w.push(al(`${plural(D.no_lag, 1)} 沒有 Port-channel 資料`, () => select({ names: D.no_lag, title: "沒有 Port-channel 資料的設備", hint: "加收 show etherchannel summary；NX-OS 加收 show port-channel summary、show vpc（有 show running-config 也可以）" })));
    if (w.length) out.push(sec("提醒", `${w.length} 項`, [], w));
    box.replaceChildren(...out);
    if (keep) { const b = box.querySelector(`[data-k="${keep}"]`); if (b) b.focus({ preventScroll: true }); }
  }
  // 圖左上角：目前只看哪一台、剛拖曳過可以直接復原
  let moved = "";
  function chip() {
    const out = [];
    if (S.focus) { const b = btn(`只看 ${byId.get(S.focus).label} 和相連設備　✕ 看全部`, () => { const n = byId.get(S.focus); change(() => { S.focus = ""; }); select({ node: n }); }); b.classList.add("on"); b.id = "unfocus"; out.push(b); }
    if (moved && past.length) { const b = btn(`↶ 把 ${moved} 放回原位`, () => restore(past, future)); b.id = "putback"; out.push(b); }
    $("float").replaceChildren(...out);
  }
  function statsUI() {
    const st = D.stats, add = [E.nodes.length ? `${E.nodes.length} 台` : "", E.links.length ? `${E.links.length} 條連線` : ""].filter(Boolean).join("、");
    $("stats").textContent = [`${st.managed} 台有 Log`, st.external ? `${st.external} 台未收 Log` : "", `${st.links} 條連線`, st.lags ? `Port-channel ${st.lags} 組` : "", st.pairs ? `vPC / VSX ${st.pairs} 對` : "", st.ha ? `HA ${st.ha} 對` : "", add ? `手動加上 ${add}` : ""].filter(Boolean).join(" · ");
    $("lg-manual").hidden = !add;
  }
  $("side-btn").addEventListener("click", () => { $("side").classList.toggle("hide"); fit(); });
  if (matchMedia("(max-width: 760px)").matches) $("side").classList.add("hide");
  $("q").addEventListener("input", (e) => { query = e.target.value; if (selected) select(null); else highlight(); });
  $("q").addEventListener("keydown", (e) => {
    const q = query.trim().toLowerCase();
    if (e.key !== "Enter" || !q) return;
    const n = nodes.find((x2) => hay.get(x2.id).includes(q) && cardOf(x2.id));
    if (n) { query = e.target.value = ""; select({ node: n }); centerOn(n.id, 0.9); }
  });
  $("undo").addEventListener("click", () => restore(past, future));
  $("redo").addEventListener("click", () => restore(future, past));
  $("fit").addEventListener("click", fit);
  $("relayout").addEventListener("click", () => {
    const keep = selected;
    change(() => { nodes.forEach((n) => { n.tier = n.tier0; }); for (const k of Object.keys(S.moves)) if (k.startsWith(lk() + "|")) delete S.moves[k]; }, { refit: false });
    select(keep);
  });
  $("list-btn").addEventListener("click", () => select({ list: "links" }));
  $("svg-btn").addEventListener("click", () => {
    setTool("");
    const cs = getComputedStyle(document.documentElement), b = bounds();
    if (!b) return;
    const [x, y, w, hh] = [b[0] - 24, b[1] - 24, b[2] - b[0] + 48, b[3] - b[1] + 48];
    const out = svg.cloneNode(true); out.removeAttribute("id"); out.querySelector("#vp").removeAttribute("transform");
    out.querySelectorAll(".s-hit").forEach((e) => e.remove());
    out.setAttribute("viewBox", `${x} ${y} ${w} ${hh}`); out.setAttribute("width", Math.round(w)); out.setAttribute("height", Math.round(hh));
    // Word / Visio 不支援 CSS 變數：類別顏色直接寫在每個圖形上
    const prop = { "s-card": ["stroke"], "s-back": ["stroke"], "s-icon": ["stroke"], "s-badge": ["fill"], "s-pill": ["fill"], "s-lane": ["fill"], "s-lanebar": ["fill"], "s-tab": ["fill"], "s-zone": ["fill", "stroke"] };
    for (const [c, attrs] of Object.entries(prop)) out.querySelectorAll("." + c).forEach((e) => {
      const v = /--c:\s*var\(--([\w-]+)\)/.exec((e.closest("[style*='--c']") || e).getAttribute("style") || "");
      attrs.forEach((a) => e.setAttribute(a, cs.getPropertyValue(v ? "--" + v[1] : "--muted").trim()));
    });
    out.querySelectorAll("[style*='--c']").forEach((e) => e.removeAttribute("style"));
    let css = [...document.styleSheets[0].cssRules].map((r) => r.cssText).filter((t) => t.startsWith(".s-")).join("\n");
    css = css.replace(/(?:stroke|fill): var\(--c\);?/g, "").replace(/var\(--([\w-]+)\)/g, (_all, v) => cs.getPropertyValue("--" + v).trim()) + `\ntext{font-family:${FONT}}`;
    out.insertBefore(el("rect", { x, y, width: w, height: hh, fill: cs.getPropertyValue("--bg").trim() }), out.firstChild);
    out.insertBefore(el("style", {}, null, css), out.firstChild);
    download(new XMLSerializer().serializeToString(out), "image/svg+xml", `${document.title || "topology"}.svg`);
  });
  const lg = (inner, text, wd, ht) => { const s = h("span"); const w = wd || 34; s.innerHTML = `<svg width="${w}" height="${ht || 14}" viewBox="0 0 ${w} ${ht || 14}">${inner}</svg>`; s.append(text); return s; };
  const bx = (x, y, c) => `<rect x="${x}" y="${y}" width="11" height="8" rx="2" style="fill:var(--panel);stroke:var(--${c});stroke-width:1.6"/>`;
  $("legend").append(
    lg('<path class="s-w" d="M1 7H33"/>', "單線"),
    lg('<path class="s-w lag" d="M1 7H33"/><ellipse class="s-ring" cx="17" cy="7" rx="4" ry="6"/>', "Port-channel（環 = 綁成一組；旁邊標 Po 編號、LACP、成員數）"),
    lg('<path class="s-w vpc" style="stroke-width:2.4" d="M12 5 28 8H52M12 19 28 16H52"/><ellipse class="s-ring vpc" cx="40" cy="12" rx="4.5" ry="8.5"/>' + bx(1, 1, "dist") + bx(1, 15, "dist") + bx(52, 8, "access"), "vPC / VSX（兩台 Leaf 各一條線，環框成同一組 Port-channel）", 66, 24),
    lg('<path class="s-w peer" d="M12 7H46"/><ellipse class="s-ring vpc" cx="29" cy="7" rx="4" ry="6"/>' + bx(1, 3, "dist") + bx(46, 3, "dist"), "peer-link（兩台 Leaf 之間）", 58),
    ...(links.some((l) => l.ports.some((p) => p.ka)) ? [lg('<path class="s-w ka" d="M1 7H33"/>', "keepalive")] : []),
    lg('<path class="s-w" d="M17 1V17M1 12H9A8 8 0 0 1 25 12H33"/>', "拱起 = 兩條線只是交叉，沒有相接", 34, 18),
    lg('<rect class="s-frame ha" x="2" y="1" width="30" height="12" rx="4"/>', "HA"),
    lg('<path class="s-w warn" d="M1 7H33"/>', "需注意"),
    lg('<path class="s-w oneside" d="M1 7H33"/>', "只有一端回報"),
    Object.assign(lg('<path class="s-w manual" style="stroke-width:2" d="M1 7H45"/>', "手動加上（不是 Log 解析出來的）", 46), { id: "lg-manual" }),
    lg('<rect class="s-card" style="--c:var(--muted);stroke-dasharray:4 3" x="5" y="1.5" width="24" height="11" rx="3"/>', "未收 Log"),
    h("span", "點設備看細節與實際 port · 拖曳空白處或用方向鍵移動 · 滾輪縮放 · Ctrl+Z 復原"));
  if (D.edit) load(D.edit); else sync();
  const opened = content();                        // 開啟時的內容：用來判斷有沒有改過
  let saved = opened;
  draw(true);
  let rt = 0;
  window.addEventListener("resize", () => { clearTimeout(rt); rt = setTimeout(() => { if (nodes.length) fit(); }, 120); });
  // 方向鍵移動畫面：按一下移一小段，按住連續移動，Shift 加快；在搜尋框打字時不作用
  const ARROW = { ArrowLeft: [1, 0], ArrowRight: [-1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] }, held = new Set();
  let run = 0, fast = 1;
  const nudge = (px) => { for (const k of held) { view.x += ARROW[k][0] * px * fast; view.y += ARROW[k][1] * px * fast; } applyView(); };
  function keyRun() {
    let last = performance.now();
    const step = (now) => { if (!held.size) { run = 0; return; } nudge(Math.min(50, Math.max(0, now - last)) * 0.9); last = now; run = requestAnimationFrame(step); };
    run = requestAnimationFrame(step);
  }
  window.addEventListener("keyup", (e) => { held.delete(e.key); fast = e.shiftKey ? 3 : 1; });
  window.addEventListener("blur", () => held.clear());
  document.documentElement.addEventListener("pointerenter", () => { if (window !== window.top && !document.hasFocus()) window.focus(); });      // 網頁版內嵌：滑鼠移到圖上就能用方向鍵
  window.addEventListener("keydown", (e) => {
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName);
    if (e.key === "Escape") { if (typing) e.target.blur(); return tool ? setTool("") : select(null); }      // 先離開欄位，打到一半的內容才會存下來
    if (ARROW[e.key] && !e.ctrlKey && !e.metaKey && !e.altKey && !typing && nodes.length) {
      e.preventDefault(); stopGlide(); fast = e.shiftKey ? 3 : 1;
      if (held.has(e.key)) return;
      held.add(e.key);
      const d = ARROW[e.key]; view.x += d[0] * 40 * fast; view.y += d[1] * 40 * fast; applyView();
      if (!run) keyRun();
      return;
    }
    const k = e.key.toLowerCase();
    if (!(e.ctrlKey || e.metaKey) || typing || (k !== "z" && k !== "y")) return;
    e.preventDefault();
    if (k === "y" || e.shiftKey) restore(future, past); else restore(past, future);
  });
})();
</script>
</body>
</html>
"""


# ==============================================================================
# 15-4. Log 事件：show logging 交叉分析
# ==============================================================================
#
# show logging 依「訊息代碼」歸類，再和其他資料交叉比對；結果放在介面健康檢查報表的
# 「Log 事件」「Log 事件統計」「Log 事件規則」三個分頁（維護報表不變）：
#   - 一列 = 一台設備 × 一種事件 × 一個對象（介面 / 鄰居 / 成員…）；同類 Log 合併成次數與第一次 / 最後一次
#   - 依訊息代碼比對、不看嚴重度數字（同一訊息在不同版本嚴重度不同：HSRP-5 / HSRP-6、SFF8472-3 / -5），
#     所以等級 5（notification）的重要訊息也會收：介面 up/down、路由鄰居、HSRP、STP Root、光模組、重開機
#   - 交叉比對：介面健康（CRC / 光功率 / 目前狀態）、CDP / LLDP 對端同時間的 Log、拓樸解析、
#     維護報表（CPU / 電源 / 風扇）、show version（uptime / reload reason）、事件前的設定變更 / shutdown
#   - 一般 port（接電腦等終端）只在 10 分鐘內反覆斷線才列，電腦開關機造成的上下線不列；每台最多 LOG_MAX_ROWS 列
# 目前支援 Cisco IOS / IOS-XE（含 C9800）與 NX-OS；其他平台不解析，在「Log 事件統計」標示。
# 時間：IOS 預設沒有年份，以 show clock 的年份（沒有就用今天）由新往舊推算跨年；
#       時間戳記前的 * = 時間不可信、. = NTP 未同步（Cisco show clock），跨設備的「同時發生」只作參考。

LOG_SUPPORTED = ("Switch", "WLC", "NX-OS")
LOG_CMDS = ("show logging", "show logging logfile", "show logging last")
LOG_MAX_ROWS = 20                  # 每台設備最多列數，超過的併成「其他」一列
LOG_FLAP_WARN = 5                  # 介面 down ≥ 5 次 → 警告（Cisco link-flap 預設 10 秒 5 次會 err-disable）
LOG_EDGE_BURST = (3, 600)          # 一般 port：10 分鐘內 down ≥ 3 次才列
LOG_PEER_SECONDS = 3               # 兩端 down 時間差 ≤ 3 秒視為同時
LOG_NEAR_SECONDS = 60              # 路由鄰居 / HSRP / STP 與介面 down 的關聯時間窗
LOG_HUMAN_SECONDS = 300            # 設定變更 / shutdown 後 5 分鐘內的 down 視為人為操作
LOG_BOOT_SECONDS = 900             # 重開機後 15 分鐘內的 Stack 成員訊息併入重開機
LOG_MACFLAP_CRIT = 100             # 兩個 port 都接交換器且 ≥ 100 次 → 嚴重
LOG_AUTH_MIN = 10                  # 同一來源認證失敗 ≥ 10 次才列
LOG_CPU_HIGH = 80                  # CPU ≥ 80% 時在判斷中提到
LOG_INFRA_ROLES = {"switch", "router", "wlc", "firewall", "ap"}

DOC_MACLOOP = ("https://www.cisco.com/c/en/us/support/docs/lan-switching/spanning-tree-protocol-stp-8021d/"
               "221722-troubleshoot-mac-flaps-loop-on-cisco-cat.html")
DOC_EIGRP_DOWN = "https://www.cisco.com/c/ja_jp/support/docs/ip/ip-routing/eigrp-neighbor-down.html"
DOC_POE = ("https://www.cisco.com/c/en/us/support/docs/switches/catalyst-9200-series-switches/"
           "215636-troubleshooting-power-over-ethernet-poe.html")
DOC_CLOCK = "https://www.cisco.com/E-Learning/bulk/public/tac/cim/cib/using_cisco_ios_software/cmdrefs/show_clock.htm"
DOC_NX_SYSMSG = ("https://www.cisco.com/c/en/us/td/docs/switches/datacenter/nexus9000/sw/102x/system-messages/"
                 "n9k-syslogs-10-2-3-f.html")

LC_FLAP, LC_ERRDIS, LC_MACFLAP = "介面反覆 Up/Down", "err-disable", "MAC flapping"
LC_NATIVE, LC_DUPLEX, LC_ROUTE = "Native VLAN 不一致", "Duplex 不一致", "路由鄰居中斷"
LC_HSRP, LC_STP, LC_OPTIC = "HSRP 閘道切換", "STP Root 變更 / Guard", "光模組告警"
LC_ENV, LC_RESTART, LC_CPU = "電源 / 風扇 / 溫度", "重開機 / Stack / HA", "CPU / 記憶體"
LC_POE, LC_AUTH, LC_OTHER = "PoE 供電異常", "登入 / SNMP 認證失敗", "其他事件"
LC_PCSUSPEND = "Port-channel 成員暫停"
LOG_CAT_ORDER = [LC_ENV, LC_RESTART, LC_FLAP, LC_ERRDIS, LC_PCSUSPEND, LC_MACFLAP, LC_ROUTE, LC_HSRP, LC_STP, LC_NATIVE,
                 LC_DUPLEX, LC_OPTIC, LC_POE, LC_CPU, LC_AUTH, LC_OTHER]
EV_ADMIN, EV_CONFIG, EV_RECOVER, EV_LOGICAL = "_admin", "_config", "_recover", "_logical"   # 只當證據，不單獨列
EV_SYSTEM = "_system"              # NX-OS 系統 / 模組狀態造成的 down（Initializing、module removed…）：只計數
# NX-OS %ETHPORT-5-IF_DOWN_<原因>（Cisco Nexus 9000 NX-OS System Messages Reference）依原因分流：
#   實體斷線才算介面中斷；管理 / 設定造成的當作人為操作；Port-channel 成員暫停另列；其他系統狀態只計數
NX_DOWN_COUNT = {"LINK_FAILURE", "HW_FAILURE", "SOFTWARE_FAILURE", "NONE", "PORT_CHANNEL_MEMBERS_DOWN"}
NX_DOWN_ADMIN = {"ADMIN_DOWN", "CHANNEL_ADMIN_DOWN", "PARENT_ADMIN_DOWN", "CHANNEL_MEMBERSHIP_UPDATE_IN_PROGRESS",
                 "CFG_CHANGE", "INTERFACE_REMOVED", "VRF_UNUSABLE"}
NX_DOWN_SUSPEND = {"SUSPENDED", "SUSPENDED_BY_MODE", "SUSPENDED_BY_SPEED", "SUSPENDED_BY_WWN"}
LOG_ADMIN_SECONDS = 5              # shutdown 後 5 秒內的 line protocol down 是同一件事，不算中斷
LOG_PEER_BOOT_SECONDS = 300        # 對端重開機 / Stack 異動前後 5 分鐘內的中斷 → 對端重開機造成

LOG_MSG_RE = re.compile(r"%([A-Z][A-Z0-9_]*)-([0-7])-([A-Z0-9_]+)\s*:\s?(.*)")
LOG_TS_NX_RE = re.compile(r"\b(\d{4})\s+([A-Z][a-z]{2})\s+(\d{1,2})\s+(\d{1,2}):(\d{2}):(\d{2})")
LOG_TS_IOS_RE = re.compile(r"([*.]?)\b([A-Z][a-z]{2})\s+(\d{1,2})\s+(?:(\d{4})\s+)?(\d{1,2}):(\d{2}):(\d{2})")
LOG_BUFFER_RE = re.compile(r"Buffer logging:\s+level \w+,\s+(\d+) messages logged", re.I)
LOG_ENV_RE = re.compile(r"(?:^|[_\s])(?:PS|PWR|POWER|PEM|FAN|TEMP|THERM)", re.I)
LOG_SEQ_RE = re.compile(r"^\d+:\s*")
LOG_RE = {k: re.compile(v) for k, v in {                     # classify_log 用（先編譯，大量 Log 時較快）
    "updown": r"Interface (\S+?), changed state to (\w+)",
    "admin": r"Interface (\S+?), changed state to administratively down",
    "ethport": r"Interface (\S+?) is (down|up)\b(?:[^(]*\(([^)]*)\))?",
    "errdis": r"(\S+) error detected on (\S+?)[,\s]",
    "macflap": r"Host (\S+) in vlan (\d+) is flapping between port (\S+) and port (\S+)",
    "cdp": r"discovered on (\S+) \(([^)]*)\),? with (\S+) (\S+) \(([^)]*)\)",
    "ospf": r"Nbr (\S+) on (\S+?),? (?:from \S+ to (\w+)(?:,\s*(.*))?|went (\w+))",
    "eigrp": r"Neighbor (\S+) \((\S+?)\) is (\w+):?\s*(.*)",
    "hsrp": r"(\S+) Grp (\d+) state (\w+) -> (\w+)",
    "sff": rf"^(\S+?):\s*(.+?)\s+(alarm|warning);\s*Operating value:\s*(-?{NUM})",
    "nx_sfp": r"Interface (\S+?),\s*(.+)",
    "login_src": r"\[Source:\s*([^\]\s]+)",
    "login_user": r"\[user:\s*([^\]]*)\]",
}.items()}

ERRDIS_TEXT = {      # err-disable 原因 → (判斷, 建議)；原因名稱見 Cisco 69980
    "bpduguard": ("port 收到 BPDU（使用者端接了交換器或形成迴圈），被 BPDU Guard 關閉",
                  "移除使用者端的交換器 / 迴圈後 shutdown → no shutdown；不要關閉 BPDU Guard"),
    "link-flap": ("短時間內反覆斷線（Cisco 預設 10 秒 5 次）", "檢查線材、光模組與對端網卡"),
    "psecure-violation": ("違反 port security（MAC 數量超過或不是允許的 MAC）", "確認接入的設備；處理後 shutdown → no shutdown"),
    "udld": ("UDLD 偵測到單向連線", "檢查光纖兩芯（Tx / Rx）是否接反或斷芯"),
    "loopback": ("偵測到迴圈（keepalive 回到自己）", "檢查下游是否形成迴圈"),
    "channel-misconfig": ("EtherChannel 兩端設定不一致", "比對兩端 channel-group mode 與成員設定"),
    "storm-control": ("廣播 / 群播流量超過 storm-control 門檻", "找出產生大量廣播的設備或迴圈"),
    "dhcp-rate-limit": ("DHCP 封包超過 DHCP snooping 速率限制", "找出大量送 DHCP 的設備，或調整速率限制"),
    "arp-inspection": ("ARP 封包超過 Dynamic ARP Inspection 速率限制", "找出大量送 ARP 的設備，或調整速率限制"),
    "security-violation": ("802.1X 安全違規", "確認接入設備與認證設定"),
    "inline-power": ("PoE 供電錯誤", "檢查受電設備與線材"),
}


@dataclass
class LogLine:
    """一筆 show logging 紀錄；cat / obj / data 由 classify_log 填入。"""
    stamp: tuple                     # (年或 None, 月, 日, 時, 分, 秒)；只有開機時間的 Log 為 ()
    sync: str                        # IOS 時間戳記前綴：* 時間不可信 / . NTP 未同步 / 空白 已同步
    fac: str
    sev: int
    mn: str
    msg: str
    text: str                        # 原始一行（去掉 IOS 序號），顯示用
    ts: Optional[datetime] = None
    cat: str = ""
    obj: str = ""
    data: Dict = field(default_factory=dict)


@dataclass
class LogInfo:
    """一份 Log 的 show logging 摘要與規則內的事件（analyze_file 時收集）。"""
    supported: bool
    events: List[LogLine] = field(default_factory=list)
    total: int = 0                   # Log 行數（去重後）
    logged: Optional[int] = None     # show logging 標頭「Buffer logging: … N messages logged」
    first: Optional[datetime] = None
    last: Optional[datetime] = None
    sync: str = ""                   # * / . / 空白 / nx（NX-OS 不標示）/ uptime（只有開機時間）
    uptime: str = ""
    reload_reason: str = ""
    error: str = ""                  # 解析失敗的原因（不影響其他功能）


@dataclass
class LogEventRow:
    """「Log 事件」分頁的一列 = 一台設備 × 一種事件 × 一個對象。"""
    level: int
    host: str
    ip: str
    cat: str
    obj: str
    count: int
    first: str
    last: str
    evidence: List[str]
    judgment: str
    advice: str
    sample: str
    source: str


@dataclass
class LogDevice:
    host: str
    ip: str
    dev_type: str
    source: str
    info: Optional[LogInfo]
    rows: List[LogEventRow] = field(default_factory=list)
    configs: int = 0
    notes: List[str] = field(default_factory=list)


@dataclass
class LogEventResult:
    rows: List[LogEventRow]
    devices: List[LogDevice]

    def counts(self) -> Dict[str, int]:
        out = {"嚴重": 0, "警告": 0, "注意": 0}
        for r in self.rows:
            out[LEVEL_NAME[r.level]] += 1
        return out


# ── 解析 ─────────────────────────────────────────────────────────────────────

def _log_stamp(prefix: str) -> Tuple[tuple, str]:
    m = LOG_TS_NX_RE.search(prefix) if prefix[:4].isdigit() and prefix[4:5] == " " else None   # NX-OS：年份開頭
    if m and m.group(2) in LOG_MONTHS:
        return (int(m.group(1)), LOG_MONTHS[m.group(2)], *map(int, m.group(3, 4, 5, 6))), ""
    m = LOG_TS_IOS_RE.search(prefix)
    if m and m.group(2) in LOG_MONTHS:
        year = int(m.group(4)) if m.group(4) else None
        return (year, LOG_MONTHS[m.group(2)], *map(int, m.group(3, 5, 6, 7))), m.group(1)
    return (), ""


def parse_log_lines(text: str) -> List[LogLine]:
    """
    一段 Log 文字 → LogLine（舊 → 新）。
    同一段裡只略過「連序號都相同」的重複行；沒有序號的相同內容是真的發生多次
    （例：時間戳記只到 uptime「1w2d:」、或同一秒內重複），全部保留，避免低估次數。
    """
    out, seen = [], set()
    for raw in text.splitlines():
        if "%" not in raw:
            continue
        m = LOG_MSG_RE.search(raw)
        if not m:
            continue
        clean = (NXOS_VDC_TAG_RE.sub("", raw) if "%$" in raw else raw).strip()
        line = LOG_SEQ_RE.sub("", clean)
        if line != clean:                              # 有序號：序號 + 內容都相同才是同一筆
            if clean in seen:
                continue
            seen.add(clean)
        stamp, sync = _log_stamp(raw[:m.start()])
        out.append(LogLine(stamp, sync, m.group(1), int(m.group(2)), m.group(3), m.group(4).strip(), line))
    return out


def merge_log_lines(groups: List[List[LogLine]]) -> List[LogLine]:
    """
    多份 Log（同一台設備的 show logging / show logging logfile、或 HA 兩份檔案）合併：
    內容相同的行取「各份中最多的次數」，不是全部相加，也不是只留一筆
    （兩份都有的同一事件只算一次；同一份裡真的重複發生的仍保留）。
    """
    out: List[LogLine] = []
    best: Dict[str, int] = {}
    for lines in groups:
        here: Dict[str, int] = {}
        for ln in lines:
            here[ln.text] = here.get(ln.text, 0) + 1
            if here[ln.text] > best.get(ln.text, 0):
                out.append(ln)
        for k, v in here.items():
            best[k] = max(best.get(k, 0), v)
    return out


def _assign_years(lines: List[LogLine], base_year: int):
    """IOS 沒有年份：由新往舊，月份往回跳超過半年（1 月 → 12 月）就是前一年。"""
    year, newer_month = base_year, None
    for ln in reversed(lines):
        if not ln.stamp:
            continue
        y, mon, day, hh, mm, ss = ln.stamp
        if y:
            year = y
        elif newer_month is not None and mon - newer_month >= 6:
            year -= 1
        newer_month = mon
        try:
            ln.ts = datetime(y or year, mon, day, hh, mm, ss)
        except ValueError:
            ln.ts = None


@lru_cache(maxsize=4096)
def _log_ifname(name: str) -> str:
    code, num = iface_key(name)
    return f"{IFACE_SHORT[code]}{num}" if code in IFACE_SHORT and num else name.strip()


@lru_cache(maxsize=4096)
def _log_pair(a: str, b: str) -> Tuple[str, str]:
    return tuple(sorted((_log_ifname(a), _log_ifname(b)), key=natural_key))


@lru_cache(maxsize=4096)
def _log_iface_ok(name: str) -> bool:
    """實體 port 與 Port-channel 才算介面中斷（SVI / Loopback 只當證據）。"""
    code = iface_key(name)[0]
    return code in PHYSICAL_FAMILIES or code == "po"


def classify_log(ln: LogLine) -> Optional[Tuple[str, str, Dict]]:
    """一行 Log → (事件類型, 對象, 細節)；不在規則內回傳 None。規則與來源見 LOG_RULES。"""
    f, mn, msg = ln.fac, ln.mn, ln.msg
    if f in ("LINK", "LINEPROTO") and mn == "UPDOWN":
        m = LOG_RE["updown"].search(msg)
        if not m:
            return None
        down = m.group(2).lower() == "down"
        if _log_iface_ok(m.group(1)):
            return LC_FLAP, _log_ifname(m.group(1)), {"down": down, "proto": f == "LINEPROTO", "why": ""}
        return EV_LOGICAL, _log_ifname(m.group(1)), {"down": down}
    if f == "LINK" and mn == "CHANGED":
        m = LOG_RE["admin"].search(msg)
        return (EV_ADMIN, _log_ifname(m.group(1)), {}) if m else None
    if f == "ETHPORT" and re.match(r"IF_(?:SFP|XCVR)_(ALARM|WARNING|ERROR)$", mn):
        m = LOG_RE["nx_sfp"].search(msg)
        if m:
            port = _log_ifname(m.group(1))
            return LC_OPTIC, f"{port} {m.group(2).strip()}", {"port": port, "param": m.group(2).strip(),
                                                               "kind": mn.rsplit("_", 1)[1].lower(), "value": None}
        return None
    if f == "ETHPORT" and mn.startswith("IF_"):
        m = LOG_RE["ethport"].search(msg)
        if not m or not _log_iface_ok(m.group(1)):
            return None
        name, why = _log_ifname(m.group(1)), (m.group(3) or "").strip()
        if m.group(2) == "up":
            return LC_FLAP, name, {"down": False, "proto": False, "why": ""}
        kind = mn[len("IF_DOWN_"):] if mn.startswith("IF_DOWN_") else ""
        if kind in NX_DOWN_ADMIN or "administratively" in why.lower():
            return EV_ADMIN, name, {}
        if re.search(r"err\w*[\s-]?disabled", why, re.I):
            reason = rsearch(r"Reason:\s*([\w-]+)", why, default="") or why.split("-", 1)[-1].strip(" .") or \
                "error-disabled"
            return LC_ERRDIS, name, {"reason": reason}
        if kind in NX_DOWN_SUSPEND:
            return LC_PCSUSPEND, name, {"why": why or kind}
        if kind in NX_DOWN_COUNT or not kind:
            return LC_FLAP, name, {"down": True, "proto": False, "why": why}
        return EV_SYSTEM, name, {"why": why or kind}
    if f == "PM" and mn == "ERR_DISABLE":
        m = LOG_RE["errdis"].search(msg)
        return (LC_ERRDIS, _log_ifname(m.group(2)), {"reason": m.group(1)}) if m else None
    if f == "PM" and mn == "ERR_RECOVER":
        m = re.search(r"\bon (\S+?)\.?\s*$", msg)
        return (EV_RECOVER, _log_ifname(m.group(1)), {}) if m else None
    if f == "SW_MATM" and mn == "MACFLAP_NOTIF":
        m = LOG_RE["macflap"].search(msg)
        if m:
            a, b = _log_pair(m.group(3), m.group(4))
            return LC_MACFLAP, f"VLAN {m.group(2)}：{a} ↔ {b}", {"mac": m.group(1).lower(), "ports": (a, b)}
        return None
    if f == "CDP" and mn in ("NATIVE_VLAN_MISMATCH", "DUPLEX_MISMATCH"):
        m = LOG_RE["cdp"].search(msg)
        if m:
            local, peer, pport = _log_ifname(m.group(1)), neighbor_name(m.group(3)), _log_ifname(m.group(4))
            return (LC_NATIVE if mn.startswith("NATIVE") else LC_DUPLEX, f"{local} ↔ {peer} {pport}",
                    {"local": local, "mine": m.group(2), "peer": peer, "pport": pport, "theirs": m.group(5)})
        return None
    if f in ("OSPF", "OSPFV3") and mn in ("ADJCHG", "ADJCHANGE"):
        m = LOG_RE["ospf"].search(msg)
        if m:
            proto = "OSPFv3" if f.endswith("V3") else "OSPF"
            return LC_ROUTE, f"{proto} {m.group(1)}", {
                "proto": proto, "nbr": m.group(1), "iface": _log_ifname(m.group(2)),
                "down": (m.group(3) or m.group(5) or "").upper() == "DOWN", "why": (m.group(4) or "").strip()}
        return None
    if (f == "DUAL" and mn == "NBRCHANGE") or (f == "EIGRP" and mn == "NBRCHANGE_DUAL"):
        m = LOG_RE["eigrp"].search(msg)
        if m:
            return LC_ROUTE, f"EIGRP {m.group(1)}", {"proto": "EIGRP", "nbr": m.group(1), "iface": _log_ifname(m.group(2)),
                                                     "down": m.group(3).lower() == "down", "why": m.group(4).strip()}
        return None
    if f == "BGP" and mn == "ADJCHANGE":
        m = re.search(r"neighbor (\S+)(?:\s+vpn vrf \S+)?\s+(Up|Down)\b\W*(.*)", msg, re.I)
        if m:
            return LC_ROUTE, f"BGP {m.group(1)}", {"proto": "BGP", "nbr": m.group(1), "iface": "",
                                                   "down": m.group(2).lower() == "down", "why": m.group(3).strip()}
        return None
    if f == "HSRP" and mn == "STATECHANGE":
        m = LOG_RE["hsrp"].search(msg)
        if m:
            return LC_HSRP, f"{_log_ifname(m.group(1))} Grp {m.group(2)}", {"from": m.group(3), "to": m.group(4)}
        return None
    if f == "SPANTREE" and mn == "ROOTCHANGE":
        m = re.search(r"Root Changed for vlan (\d+): New Root Port is ([^.]+)", msg, re.I)
        return (LC_STP, "Root 變更", {"vlan": m.group(1), "port": m.group(2).strip()}) if m else None
    if f == "SPANTREE" and mn in ("LOOPGUARD_BLOCK", "ROOTGUARD_BLOCK"):
        m = re.search(r"port (\S+?) on (\S+?)\.?\s*$", msg)
        kind = "Loop guard" if mn.startswith("LOOP") else "Root guard"
        return (LC_STP, f"{kind} 阻擋 {_log_ifname(m.group(1))}", {"vlan": m.group(2)}) if m else None
    if f == "SFF8472" and mn == "THRESHOLD_VIOLATION":
        m = LOG_RE["sff"].search(msg)
        if m:
            port = _log_ifname(m.group(1))
            return LC_OPTIC, f"{port} {m.group(2)}", {"port": port, "param": m.group(2), "kind": m.group(3),
                                                      "value": float(m.group(4))}
        return None
    if (f.startswith("PLATFORM") or f in ("ENVMON", "IOSXE_PEM")) and LOG_ENV_RE.search(f"{mn} {msg}") \
            and (ln.sev <= 4 or re.search(r"remov|fail|fault|absent|shut", msg, re.I)):
        text = f"{mn} {msg}"
        kind = "電源" if re.search(r"(?:^|[_\s])(?:PS|PWR|POWER|PEM)", text, re.I) else \
            "風扇" if re.search(r"FAN", text, re.I) else "溫度"
        member = rsearch(r"\bSwitch (\d+)", msg, default="")
        return LC_ENV, kind + (f"（成員 {member}）" if member else ""), {"kind": kind, "member": member}
    if f == "SYS" and mn in ("RESTART", "RELOAD"):
        return LC_RESTART, "整台設備", {"kind": mn, "by": rsearch(r"requested by (\S+)", msg, default="")}
    if f == "STACKMGR":
        member = rsearch(r"\bSwitch (\d+)", msg, default="")
        return LC_RESTART, f"Stack 成員 {member}" if member else "Stack", {"kind": "stack"}
    if f == "REDUNDANCY":
        return LC_RESTART, "HA", {"kind": "ha"}
    if f == "SYS" and mn in ("CPUHOG", "MALLOCFAIL", "CPURISINGTHRESHOLD"):
        name = {"CPUHOG": "CPU 長時間占用（CPUHOG）", "MALLOCFAIL": "記憶體配置失敗（MALLOCFAIL）",
                "CPURISINGTHRESHOLD": "CPU 超過門檻"}[mn]
        return LC_CPU, name, {}
    if f == "ILPOWER" and re.search(r"DENY|DENIED|ERR|OVERDRAWN|FAULT", mn):
        port = rsearch(r"Interface (\S+?):", msg, default="")
        return LC_POE, _log_ifname(port) if port else mn, {"mn": mn}
    if f == "SEC_LOGIN" and mn == "LOGIN_FAILED":
        src, user = LOG_RE["login_src"].search(msg), LOG_RE["login_user"].search(msg)
        src = src.group(1) if src else "?"
        return LC_AUTH, f"登入失敗　來源 {src}", {"src": src, "user": user.group(1).strip() if user else ""}
    if f == "SNMP" and mn == "AUTHFAIL":
        src = rsearch(r"from host (\S+)", msg, default="?")
        return LC_AUTH, f"SNMP 認證失敗　來源 {src}", {"src": src, "snmp": True}
    if f == "DAEMON" and mn == "SYSTEM_MSG":
        m = re.search(r"Authentication failure for (?:illegal )?user (\S+) from (\S+)", msg)
        return (LC_AUTH, f"登入失敗　來源 {m.group(2)}", {"src": m.group(2), "user": m.group(1)}) if m else None
    if (f == "SYS" and mn == "CONFIG_I") or (f == "VSHD" and mn == "VSHD_SYSLOG_CONFIG_I"):
        return EV_CONFIG, "", {"by": rsearch(r"\bby (\S+)", msg, default="")}
    return None


def collect_log_info(parser: "BaseParser", dev_type: str) -> LogInfo:
    """analyze_file 時呼叫：解析 show logging、推算年份，只保留規則內的事件。"""
    if dev_type not in LOG_SUPPORTED:
        return LogInfo(False)
    texts = [t for t in (parser.cmd(c) for c in LOG_CMDS) if t]
    text = "\n".join(texts) or parser.content
    groups = [parse_log_lines(t) for t in texts] if texts else [parse_log_lines(text)]
    clock_year = rsearch(r"\b((?:19|20)\d{2})\b", parser.cmd("show clock") or "", default="")
    years = [ln.stamp[0] for g in groups for ln in g if ln.stamp and ln.stamp[0]]
    now = datetime.now()
    base = int(clock_year) if clock_year else (max(years) if years else now.year)
    for g in groups:                                   # 每份輸出各自由新往舊推算年份（各份內部才是舊 → 新）
        _assign_years(g, base)
    stamped = [ln.ts for g in groups for ln in g if ln.ts]
    if stamped and not clock_year and not years and max(stamped) > now + timedelta(days=2):
        for g in groups:
            _assign_years(g, base - 1)                 # 一月收的 Log 只有十二月的紀錄：屬於去年
    lines = merge_log_lines(groups)
    stamped = [ln.ts for ln in lines if ln.ts]
    info = LogInfo(True, total=len(lines))
    for ln in lines:
        hit = classify_log(ln)
        if hit:
            ln.cat, ln.obj, ln.data = hit
            info.events.append(ln)
    logged = LOG_BUFFER_RE.search(text)
    info.logged = int(logged.group(1)) if logged else None
    if stamped:
        info.first, info.last = min(stamped), max(stamped)
    if dev_type == "NX-OS":
        info.sync = "nx" if stamped else ("uptime" if lines else "")
    elif not stamped:
        info.sync = "uptime" if lines else ""
    else:
        recent = [ln.sync for ln in lines if ln.stamp][-20:]
        info.sync = "*" if "*" in recent else ("." if "." in recent else "")
    ver = parser.cmd("show version") or parser.content
    info.uptime = rsearch(r"uptime is ([^\n]+)", ver, default="")
    info.reload_reason = (rsearch(r"Last reload reason:\s*([^\n]+)", ver, default="")
                          or rsearch(r"Last reset[^\n]*\n\s*Reason:\s*([^\n]+)", ver, default=""))
    return info


# ── 交叉比對 ─────────────────────────────────────────────────────────────────

def _near(ts: Optional[datetime], others: List[datetime], seconds: float) -> bool:
    return ts is not None and any(abs((ts - t).total_seconds()) <= seconds for t in others)


def _burst(lines: List[LogLine], count: int, window: float) -> bool:
    ts = sorted(ln.ts for ln in lines if ln.ts)
    return any((ts[i + count - 1] - ts[i]).total_seconds() <= window for i in range(len(ts) - count + 1))


def _span_text(a: datetime, b: datetime) -> str:
    hours = (b - a).total_seconds() / 3600
    if hours < 1:
        return f"{max(1, round(hours * 60))} 分鐘"
    return f"{hours:.1f} 小時" if hours < 48 else f"{hours / 24:.1f} 天"


def _fmt_time(ln: LogLine) -> str:
    if ln.ts:
        return f"{ln.ts:%m-%d %H:%M:%S}"
    return ln.text.split("%", 1)[0].strip(" :")


class _LogCtx:
    """一台設備（同 Hostname 的 Log 合併，例：HA 兩份）的事件與交叉比對資料。"""

    def __init__(self, host: str, ip: str, dev_type: str):
        self.host, self.ip, self.dev_type = host, ip, dev_type
        self.sources: List[str] = []
        self.info: Optional[LogInfo] = None
        self.events: List[LogLine] = []
        self.mrows: List[Dict] = []
        self.nbrs: Dict[Tuple[str, str], Tuple[str, str, str]] = {}
        self.nbr_ip: Dict[str, Tuple[str, str]] = {}
        self.hrows: Dict[Tuple[str, str], "IfaceRow"] = {}
        self.flap_down: Dict[Tuple[str, str], List[datetime]] = {}
        self.skipped_edge = 0
        self.skipped_peer_boot = 0

    def add(self, r: "FileResult"):
        """加入同一台設備的一份 Log（HA 主備各收一份時會有兩份）。"""
        self.sources.append(r.source)
        if self.info is None or (r.logs.total > self.info.total):
            self.info = r.logs
        self.events = merge_log_lines([self.events, r.logs.events])     # HA 兩份 Log：同一事件只算一次
        if not self.mrows:
            self.mrows = [x for x in (r.rows or []) if x.get("_device_type")]
        for n in r.neighbors:
            peer = (neighbor_role(n), neighbor_name(n.name) or n.ip or n.chassis, _port_label(n.port))
            self.nbrs.setdefault(iface_key(n.local), peer)
            if n.ip:
                self.nbr_ip.setdefault(n.ip, (iface_key(n.local), peer[1]))

    @property
    def synced(self) -> bool:
        return bool(self.info) and self.info.sync in ("", "nx")

    def nbr(self, key) -> Optional[Tuple[str, str, str]]:
        if key in self.nbrs:
            return self.nbrs[key]
        row = self.hrows.get(key)
        if row is not None and row.nbr_host:
            return "other", neighbor_name(row.nbr_host), _port_label(row.nbr_port)
        return None

    def cpu(self) -> Optional[float]:
        for r in self.mrows:
            v = rsearch(r"(\d+(?:\.\d+)?)\s*%", str(r.get("CPU Usage", "")), default="")
            if v:
                return float(v)
        return None

    def env_status(self, col: str, member: str) -> str:
        values = [str(r.get(col, "")) for r in sorted(self.mrows, key=lambda x: x.get("_order", (0, 0)))]
        if member.isdigit() and len(values) >= int(member) > 0 and len(values) > 1:
            return values[int(member) - 1]
        bad = [v for v in values if v and v not in ("正常", "N/A") and not v.startswith("正常")]
        return bad[0] if bad else next((v for v in values if v), "")

    def row(self, level, cat, obj, count, lines, evidence, judgment, advice) -> LogEventRow:
        stamped = [ln for ln in lines if ln.ts]
        first = min(stamped, key=lambda x: x.ts) if stamped else lines[0]
        last = max(stamped, key=lambda x: x.ts) if stamped else lines[-1]
        return LogEventRow(level, self.host, self.ip, cat, obj, count, _fmt_time(first), _fmt_time(last),
                           evidence, judgment, advice, last.text, "、".join(self.sources))


def _role_text(peer: Optional[Tuple[str, str, str]]) -> str:
    if not peer:
        return "沒有 CDP / LLDP 鄰居"
    role = TOPO_ROLE_NAME.get(peer[0], "") if peer[0] != "other" else ""
    return f"{peer[1]} {peer[2]}" + (f"（{role}）" if role else "")


def _ev_flap(c: _LogCtx, obj: str, lines: List[LogLine], world: Dict) -> Optional[LogEventRow]:
    """介面反覆 Up/Down：對照本端介面健康與對端同時間的紀錄，分出實體層問題、對端重開機、人為操作。一般終端 port 不列。"""
    key = iface_key(obj)
    link = [ln for ln in lines if not ln.data["proto"]]
    use = link if any(ln.data["down"] for ln in link) else lines        # 有 LINK 用 LINK，否則用 LINEPROTO
    admin_ts = world["admin"].get((c.host, key), [])
    downs = [ln for ln in use if ln.data["down"] and not (       # shutdown 本身造成的 line protocol down 不算
        ln.ts and any(0 <= (ln.ts - t).total_seconds() <= LOG_ADMIN_SECONDS for t in admin_ts))]
    downs = [ln for ln in downs if id(ln) not in world["folded_ids"]]      # 本機重開機 / Stack 異動時的中斷已併入
    if not downs:
        return None
    n, row, peer = len(downs), c.hrows.get(key), c.nbr(key)
    infra = (peer and peer[0] in LOG_INFRA_ROLES) or (row is not None and row.vlan == "trunk") or key[0] == "po"
    if not infra and not _burst(downs, *LOG_EDGE_BURST):
        c.skipped_edge += n
        return None
    human_ts = world["config"].get(c.host, []) + admin_ts
    human = all(ln.ts and any(0 <= (ln.ts - t).total_seconds() <= LOG_HUMAN_SECONDS for t in human_ts)
                for ln in downs)
    bad = [x for x in (row.findings if row else []) if "err-disabled" not in x.title]
    ev = [f"對端：{_role_text(peer)}"] if peer else []
    whys = Counter(ln.data.get("why", "") for ln in downs if ln.data.get("why"))
    if whys:
        ev.append("中斷原因：" + "、".join(f"{k} ×{v}" if v > 1 else k for k, v in whys.most_common(3)))
    if row is not None and row.status and row.status != "connected":
        ev.append(f"目前狀態：{row.status}")
    if bad:
        ev.append("介面健康：" + "；".join(x.title for x in bad))
    matched, peer_downs, peer_bad, peer_boot = 0, None, [], 0
    if peer:
        pctx = world["ctx"].get(peer[1])
        prow = pctx.hrows.get(iface_key(peer[2])) if pctx and pctx is not c else None
        peer_bad = [x for x in (prow.findings if prow else []) if "err-disabled" not in x.title]
        if peer_bad:
            ev.append("對端介面健康：" + "；".join(x.title for x in peer_bad))
        if pctx and pctx is not c and pctx.info and pctx.info.supported:
            boots = [x.ts for x in pctx.events if x.cat == LC_RESTART and x.ts]
            peer_boot = sum(1 for ln in downs if _near(ln.ts, boots, LOG_PEER_BOOT_SECONDS))
            if peer_boot:
                ev.append(f"{peer_boot} 次中斷時對端 {pctx.host} 正在重開機 / Stack 異動")
            peer_downs = pctx.flap_down.get(iface_key(peer[2]), [])
            matched = sum(1 for ln in downs if _near(ln.ts, peer_downs, LOG_PEER_SECONDS))
            if peer_downs:
                ev.append(f"對端 {pctx.host} {peer[2]} 同時段 down {len(peer_downs)} 次，{matched} 次時間差 ≤ "
                          f"{LOG_PEER_SECONDS} 秒" + ("" if c.synced and pctx.synced else "（設備時間未同步，只作參考）"))
            else:
                ev.append(f"對端 {pctx.host} {peer[2]} 的 Log 沒有中斷紀錄")
        elif pctx is None:
            ev.append(f"對端 {peer[1]} 的 Log 未放入，無法比對")
    if human:
        ev.append("每次中斷前 5 分鐘內都有設定變更或 shutdown")
    if peer_boot == n and not human and not bad:            # 全部是對端重開機造成：不列，統計頁記次數
        c.skipped_peer_boot += n
        return None
    health_bad = any(x.level >= LV_WARN for x in bad + peer_bad)          # 同一條線：任一端有錯誤都算
    level = LV_WARN if n >= LOG_FLAP_WARN else LV_NOTE
    phys = "清潔或更換跳線與光模組、檢查配線；處理後 clear counters，下次維護比對是否還在增加"
    if human:
        level, judge, adv = LV_NOTE, "人為操作：設定變更或 shutdown 後重新啟用介面", "確認為維護作業即可"
    elif key[0] == "po" and any("operational members" in w.lower() for w in whys):
        judge, adv = "Port-channel 全部成員都斷線", "看各成員介面的中斷原因（同一台的其他列）"
    elif n >= LOG_FLAP_WARN and health_bad:
        level, judge, adv = LV_CRIT, "實體層問題：" + ("兩端同時中斷，" if matched else "") + "並有錯誤計數 / 光功率異常", phys
    elif health_bad:
        judge, adv = "實體層問題可能性高：介面同時有錯誤計數 / 光功率異常", phys
    elif matched:
        judge, adv = "兩端同時中斷：線路、光纖或中間設備問題，或對端重開機", "檢查兩端之間的線路、跳線與配線架；對照對端同時間的 Log"
    elif peer_downs == []:
        judge, adv = "只有本端記錄到中斷", "檢查本端光模組 / 網卡與線材；對端 Log 若已被覆蓋則無法比對"
    else:
        judge = "介面反覆中斷" if n > 1 else "介面曾中斷"
        adv = "依 Cisco 218397 檢查線材、光模組、對端設備與速度 / 雙工設定"
    return c.row(level, LC_FLAP, obj, n, downs, ev, judge, adv)


def _ev_errdis(c: _LogCtx, obj: str, lines: List[LogLine], world: Dict) -> LogEventRow:
    """err-disable：目前仍關閉 → 嚴重；已恢復 → 注意。"""
    key, reasons = iface_key(obj), list(dict.fromkeys(ln.data["reason"] for ln in lines))
    row, peer = c.hrows.get(key), c.nbr(key)
    now = row is not None and row.status == "err-disabled"
    ev = [f"目前狀態：{row.status}（介面健康檢查）" if row is not None else "目前狀態：Log 沒有介面狀態"]
    recover = len(world["recover"].get((c.host, key), []))
    if recover:
        ev.append(f"errdisable recovery 自動恢復 {recover} 次")
    ev.append(f"對端：{_role_text(peer)}")
    judge, adv = ERRDIS_TEXT.get(reasons[-1].lower(), (f"因 {reasons[-1]} 被 err-disable",
                                                       "依原因排除後 shutdown → no shutdown；可設定 errdisable recovery"))
    return c.row(LV_CRIT if now else LV_NOTE, LC_ERRDIS, f"{obj}（{'、'.join(reasons)}）", len(lines), lines, ev,
                 judge + ("，目前仍關閉" if now else "，目前已恢復"), adv)


def _ev_pcsuspend(c: _LogCtx, obj: str, lines: List[LogLine], world: Dict) -> LogEventRow:
    """Port-channel 成員被暫停：依設備給的原因說明是模式、速度還是對端不一致。"""
    whys = Counter(ln.data["why"] for ln in lines)
    why = whys.most_common(1)[0][0].lower()
    ev = ["原因：" + "、".join(f"{k} ×{v}" if v > 1 else k for k, v in whys.most_common(3))]
    peer = c.nbr(iface_key(obj))
    if peer:
        ev.append(f"對端：{_role_text(peer)}")
    if "mode" in why:
        judge = "兩端 Port-channel 模式不一致（incompatible mode）"
    elif "speed" in why:
        judge = "成員速度與 Port-channel 不一致（incompatible speed）"
    elif "wwn" in why:
        judge = "成員接到不同的對端交換器（incompatible remote switch WWN）"
    else:
        judge = "成員啟用時發生錯誤，被 Port-channel 暫停"
    return c.row(LV_WARN, LC_PCSUSPEND, obj, len(lines), lines, ev, judge,
                 "比對兩端 channel-group mode、速度與接線；修正後 shutdown → no shutdown")


def _ev_macflap(c: _LogCtx, obj: str, lines: List[LogLine], world: Dict) -> LogEventRow:
    """MAC flapping：看兩個 port 各接什麼設備，分出無線漫遊（接 AP）與疑似迴圈（都接交換器）。"""
    a, b = lines[0].data["ports"]
    pa, pb = c.nbr(iface_key(a)), c.nbr(iface_key(b))
    roles = {p[0] if p else "" for p in (pa, pb)}
    macs = {ln.data["mac"] for ln in lines}
    ev = [f"{a} 接 {_role_text(pa)}", f"{b} 接 {_role_text(pb)}", f"{len(macs)} 個 MAC"]
    n = len(lines)
    if "ap" in roles:
        level, judge, adv = (LV_NOTE, "無線用戶端在 AP 之間漫遊，一般不影響網路（Cisco 221140）",
                             "不需處理；次數異常多時確認 AP 沒有把兩個 port 橋接")
    elif roles == {"switch"}:
        level = LV_CRIT if n >= LOG_MACFLAP_CRIT else LV_WARN
        judge = "疑似 L2 迴圈：兩個 port 都接交換器"
        adv = "依 Cisco 221722 檢查 STP 狀態與實體接線（下游交換器之間是否被串接）；access port 開 BPDU Guard"
    else:
        level, judge, adv = (LV_WARN, "同一個 MAC 在兩個 port 之間移動",
                             "依 Cisco 221140 確認是否為迴圈、LACP 未成功或兩張網卡橋接")
    return c.row(level, LC_MACFLAP, obj, n, lines, ev, judge, adv)


def _ev_cdp(c: _LogCtx, obj: str, lines: List[LogLine], world: Dict) -> LogEventRow:
    """CDP 回報兩端 Native VLAN 或雙工不一致：再查拓樸解析與對端 Log 是否也有同樣結論。"""
    d, cat = lines[-1].data, lines[-1].cat
    ev = [f"本端 {d['local']}：{d['mine']}；對端 {d['peer']} {d['pport']}：{d['theirs']}"]
    notes = world["topo_notes"]().get((c.host.lower(), _port_key(d["local"])), [])
    if any(("Native VLAN" if cat == LC_NATIVE else "Duplex") in x for x in notes):
        ev.append("拓樸解析同樣判定（兩端 CDP 宣告不同）")
    pctx = world["ctx"].get(d["peer"])
    if pctx and any(x.cat == cat and _same_host(x.data["peer"], c.host) for x in pctx.events):
        ev.append(f"對端 {pctx.host} 的 Log 也有同樣訊息")
    if cat == LC_NATIVE:
        judge, adv = "兩端 trunk 的 native VLAN 設定不同", "統一兩端 switchport trunk native vlan"
    else:
        judge, adv = "兩端雙工設定不同", "兩端都設 auto，或都固定相同的速度 / 雙工"
    return c.row(LV_WARN, cat, obj, len(lines), lines, ev, judge, adv)


def _ev_route(c: _LogCtx, obj: str, lines: List[LogLine], world: Dict) -> Optional[LogEventRow]:
    """EIGRP / OSPF / BGP 鄰居中斷：先看同時間有沒有介面中斷，沒有才往 CPU、Hold time、對端重啟判斷。"""
    downs = [ln for ln in lines if ln.data["down"]]
    if not downs:
        return None
    d = downs[-1].data
    reasons = Counter(ln.data["why"] for ln in downs if ln.data["why"])
    port_key, peer_name = c.nbr_ip.get(d["nbr"], (None, ""))
    if port_key is None and d["iface"] and _log_iface_ok(d["iface"]):
        port_key = iface_key(d["iface"])
    ev = ["原因：" + "、".join(f"{k} ×{v}" if v > 1 else k for k, v in reasons.most_common(3))] if reasons else []
    linked = 0
    if port_key:
        pdowns = c.flap_down.get(port_key, [])
        linked = sum(1 for ln in downs if _near(ln.ts, pdowns, LOG_NEAR_SECONDS))
        pname = f"{IFACE_SHORT.get(port_key[0], port_key[0])}{port_key[1]}"
        ev.append(f"同時間 {pname} {'有' if linked else '沒有'} down 紀錄" + (f"（{linked} 次）" if linked else ""))
    svi = world["logical"].get((c.host, d["iface"].lower()), [])
    svi_near = sum(1 for ln in downs if _near(ln.ts, svi, LOG_NEAR_SECONDS))
    if svi_near:
        ev.append(f"同時間 {d['iface']} line protocol down {svi_near} 次")
    cpu = c.cpu()
    why = " ".join(reasons).lower()
    high = cpu is not None and cpu >= LOG_CPU_HIGH
    by_iface = bool(linked or svi_near or re.search(r"interface down|detached", why))
    if cpu is not None and not by_iface:
        ev.append(f"CPU {cpu:g}%（維護報表）")
    if by_iface:
        judge, adv = "介面中斷造成鄰居中斷", "先處理同時間的介面中斷（見同一台的「介面反覆 Up/Down」）"
    elif re.search(r"hold|dead timer", why):
        judge = "不是介面中斷造成：Hello / Hold time 逾時" + ("，CPU 偏高" if high else "")
        adv = "檢查 CPU、介面 input / output drops 與兩端之間的封包遺失（Cisco EIGRP / OSPF Neighbor Down 文件）"
    elif re.search(r"peer restart|goodbye|termination", why):
        judge, adv = "對端重啟或對端設定變更", "確認對端同時間是否有設定變更或重開機"
    elif "retry limit" in why:
        judge, adv = "對端沒有回應可靠封包（retry limit exceeded）", "檢查兩端之間的單向通訊、MTU 與封包遺失"
    else:
        judge, adv = "路由鄰居中斷", "對照對端同時間的 Log 與介面狀態"
    label = f"{d['proto']} {d['nbr']}" + (f"（{d['iface']}）" if d["iface"] else "") + (
        f"\n{peer_name}" if peer_name else "")
    return c.row(LV_WARN, LC_ROUTE, label, len(downs), downs, ev, judge, adv)


def _ev_hsrp(c: _LogCtx, obj: str, lines: List[LogLine], world: Dict) -> Optional[LogEventRow]:
    """HSRP 切換：只看 Active 的得失，對照同時間的介面中斷與路由鄰居中斷。"""
    lost = [ln for ln in lines if ln.data["from"].lower() == "active"]
    gained = [ln for ln in lines if ln.data["to"].lower() == "active"]
    if not lost and not gained:
        return None
    changes = sorted(lost + gained, key=lambda x: x.ts or datetime.min)
    downs = [t for k, v in c.flap_down.items() for t in v]
    near = sum(1 for ln in changes if _near(ln.ts, downs, LOG_NEAR_SECONDS))
    routes = [x for x in c.events if x.cat == LC_ROUTE and x.data["down"] and x.ts]
    route_near = list(dict.fromkeys(f"{x.data['proto']} {x.data['nbr']}" for x in routes
                                    if _near(x.ts, [y.ts for y in changes if y.ts], LOG_NEAR_SECONDS)))
    ev = [f"成為 Active {len(gained)} 次、失去 Active {len(lost)} 次"]
    if near:
        ev.append(f"{near} 次切換的前後 1 分鐘內有介面中斷")
    if route_near:
        ev.append("同時間路由鄰居中斷：" + "、".join(route_near[:3]))
    if near:
        judge = "介面中斷造成閘道切換"
    elif route_near:
        judge = "與路由鄰居中斷同時發生：兩台之間的 Hello 遺失（查 CPU 與兩台之間的連線）"
    else:
        judge = "閘道曾切換：另一台 HSRP 路由器重開、priority 變化或 Hello 遺失"
    return c.row(LV_WARN if lost else LV_NOTE, LC_HSRP, obj, len(changes), changes, ev, judge,
                 "確認 HSRP priority / preempt / track 設定，與兩台之間的連線")


def _ev_stp(c: _LogCtx, obj: str, lines: List[LogLine], world: Dict) -> LogEventRow:
    """STP Root 變更、Loop guard / Root guard 阻擋。"""
    vlans = sorted({ln.data["vlan"] for ln in lines}, key=natural_key)
    ev = [f"VLAN {', '.join(vlans[:10])}" + (f" 等 {len(vlans)} 個" if len(vlans) > 10 else "")]
    if obj == "Root 變更":
        ports = list(dict.fromkeys(ln.data["port"] for ln in lines))
        ev.append("新的 Root Port：" + "、".join(ports[:3]))
        judge = "STP Root 變更：拓撲重新收斂，期間可能短暫中斷"
        adv = "確認 Root Bridge 優先權設定（核心交換器應固定為 Root），並查同時間的介面中斷"
    else:
        judge = f"{obj.split(' 阻擋')[0]} 阻擋 port"
        adv = "Loop guard：檢查單向連線（UDLD）；Root guard：下游送出更優先的 BPDU，檢查下游交換器設定"
    downs = [t for v in c.flap_down.values() for t in v]
    near = sum(1 for ln in lines if _near(ln.ts, downs, LOG_NEAR_SECONDS))
    if near:
        ev.append(f"{near} 次變更的前後 1 分鐘內有介面中斷")
    return c.row(LV_WARN, LC_STP, obj, len(lines), lines, ev, judge, adv)


def _ev_optic(c: _LogCtx, obj: str, lines: List[LogLine], world: Dict) -> LogEventRow:
    """光模組超過門檻：對照目前讀值，分出仍異常、已恢復、未接線。"""
    d = lines[-1].data
    row = c.hrows.get(iface_key(d["port"]))
    vals = [ln.data["value"] for ln in lines if ln.data["value"] is not None]
    kinds = {ln.data["kind"] for ln in lines}
    worst = "alarm" if "alarm" in kinds else ("error" if "error" in kinds else "warning")
    if vals:
        rng = f"{min(vals):g}" if min(vals) == max(vals) else f"{min(vals):g} ～ {max(vals):g}"
        ev = [f"Log 讀值 {rng}（{worst}）"]
    else:
        ev = [f"Log：{d['param']}（{worst}）"]
    param = "rx" if d["param"].lower().startswith("rx") else ("tx" if d["param"].lower().startswith("tx") else "")
    dom_f = [x for x in (row.findings if row else []) if x.title.startswith("光模組")]
    if row is not None:
        ev.append(f"目前狀態：{row.status}" + (f"，{DOM_LABEL[param][0]} {row.dom_value(param):.2f} dBm"
                                               if param and row.dom_value(param) is not None else ""))
    if dom_f:
        level, judge, adv = max(x.level for x in dom_f), "目前仍超出門檻（光模組檢查）", dom_f[0].advice
    elif row is not None and row.status != "connected" and vals and min(vals) <= -30:
        level, judge, adv = (LV_NOTE, "未連線的 port 沒有收到光（讀值 ≤ -30 dBm）",
                             "未使用的 port 可 shutdown，避免持續告警")
    else:
        level, judge, adv = LV_NOTE, "曾超出門檻，目前已恢復", "下次維護再比對；若再出現就清潔接頭、檢查光纖"
    return c.row(level, LC_OPTIC, obj, len(lines), lines, ev, judge, adv)


def _ev_env(c: _LogCtx, obj: str, lines: List[LogLine], world: Dict) -> LogEventRow:
    """電源 / 風扇 / 溫度告警：維護報表目前仍異常 → 嚴重；目前正常 → 注意。"""
    d = lines[-1].data
    col = {"電源": "Power Status", "風扇": "Fan Status"}.get(d["kind"], "")
    status = c.env_status(col, d["member"]) if col else ""
    ev = [f"目前{d['kind']}狀態：{status}（維護報表 {col}）"] if status else []
    fix = {"電源": "檢查電源線與 PDU；仍異常時更換電源模組", "風扇": "檢查風扇模組與機櫃散熱；仍異常時更換",
           "溫度": "檢查機房溫度與通風"}[d["kind"]]
    if status and status != "N/A" and not status.startswith("正常"):
        level, judge, adv = LV_CRIT, f"{d['kind']}目前仍異常", fix
    elif status.startswith("正常"):
        level, judge, adv = LV_NOTE, f"{d['kind']}曾告警，目前正常", "確認當時是否有斷電或維護作業"
    else:
        level, judge, adv = LV_WARN, f"{d['kind']}告警（Log 沒有目前狀態可比對）", fix
    return c.row(level, LC_ENV, obj, len(lines), lines, ev, judge, adv)


def _ev_restart(c: _LogCtx, obj: str, lines: List[LogLine], world: Dict) -> Optional[LogEventRow]:
    """重開機、Stack 成員異動、HA 切換；有 reload 指令的視為人為。"""
    info = c.info
    base = ([f"uptime：{info.uptime}"] if info and info.uptime else []) + \
        ([f"Last reload reason：{info.reload_reason}"] if info and info.reload_reason else [])
    if obj == "整台設備":
        restarts = [ln for ln in lines if ln.data["kind"] == "RESTART"]
        reloads = [ln for ln in lines if ln.data["kind"] == "RELOAD"]
        folded = world["folded"].get(c.host, 0)
        ev = base + ([f"重開前有 reload 指令（by {reloads[-1].data['by']}）"] if reloads and reloads[-1].data["by"]
                     else ["重開前有 reload 指令"] if reloads else []) + \
            ([f"開機時的 Stack 成員訊息 {folded} 筆已併入"] if folded else []) + \
            ([f"重開機前後的介面中斷 {world['folded_flaps'].get(c.host, 0)} 次已併入"]
             if world["folded_flaps"].get(c.host) else [])
        if reloads:
            return c.row(LV_NOTE, LC_RESTART, obj, max(len(restarts), 1), lines, ev, "人為重開機（reload 指令）",
                         "確認是否為計畫性維護")
        return c.row(LV_WARN, LC_RESTART, obj, len(restarts), lines, ev, "設備曾重開機",
                     "確認 reload reason（斷電 / crash）；必要時收集 show logging onboard、crashinfo")
    mns = list(dict.fromkeys(ln.mn for ln in lines))
    ev = base + ["訊息：" + "、".join(mns[:4])]
    if obj == "HA":
        return c.row(LV_WARN, LC_RESTART, obj, len(lines), lines, ev, "HA 狀態變化 / 切換",
                     "以 show redundancy switchover history 確認切換原因")
    return c.row(LV_WARN, LC_RESTART, obj, len(lines), lines, ev, "Stack 成員異動（加入 / 移除 / stack port 變化）",
                 "確認電源與 stack cable；以 show switch、show logging onboard 查原因")


def _ev_cpu(c: _LogCtx, obj: str, lines: List[LogLine], world: Dict) -> LogEventRow:
    cpu = c.cpu()
    mem = next((str(r.get("Memory Usage")) for r in c.mrows if r.get("Memory Usage") not in (None, "", MARK)), "")
    ev = ([f"CPU {cpu:g}%（維護報表）"] if cpu is not None else []) + ([f"Memory：{mem}"] if mem else [])
    return c.row(LV_WARN, LC_CPU, obj, len(lines), lines, ev, obj.split("（")[0],
                 "以 show processes cpu sorted / show processes memory sorted 找出占用的程序")


def _ev_poe(c: _LogCtx, obj: str, lines: List[LogLine], world: Dict) -> LogEventRow:
    peer = c.nbr(iface_key(obj))
    ev = [f"接 {_role_text(peer)}"] if peer else []
    ev.append("訊息：" + "、".join(dict.fromkeys(ln.mn for ln in lines)))
    return c.row(LV_WARN, LC_POE, obj, len(lines), lines, ev, "PoE 供電被拒或供電錯誤",
                 "以 show power inline 檢查剩餘功率與該 port 的等級；必要時調整供電或分散設備（Cisco 215636）")


def _ev_auth(c: _LogCtx, obj: str, lines: List[LogLine], world: Dict) -> Optional[LogEventRow]:
    """同一來源的登入 / SNMP 認證失敗，達 LOG_AUTH_MIN 次才列。"""
    if len(lines) < LOG_AUTH_MIN:
        return None
    stamped = sorted(ln.ts for ln in lines if ln.ts)
    ev = [f"{len(lines)} 次" + (f"，{_span_text(stamped[0], stamped[-1])}內" if len(stamped) > 1 else "")]
    users = [u for u in dict.fromkeys(ln.data.get("user", "") for ln in lines) if u]
    if users:
        ev.append("帳號：" + "、".join(users[:3]) + (f" 等 {len(users)} 個" if len(users) > 3 else ""))
    if lines[0].data.get("snmp"):
        judge = "SNMP community / 帳號不符：多為監控系統設定錯誤"
        adv = "確認監控系統使用的 community / SNMPv3 帳號與設備設定一致；限制 SNMP 來源"
    else:
        judge, adv = "多次登入失敗：密碼錯誤或暴力嘗試", "確認來源；限制管理存取（ACL、login block-for）"
    return c.row(LV_NOTE, LC_AUTH, obj, len(lines), lines, ev, judge, adv)


LOG_HANDLERS = {LC_FLAP: _ev_flap, LC_ERRDIS: _ev_errdis, LC_PCSUSPEND: _ev_pcsuspend, LC_MACFLAP: _ev_macflap,
                LC_NATIVE: _ev_cdp,
                LC_DUPLEX: _ev_cdp, LC_ROUTE: _ev_route, LC_HSRP: _ev_hsrp, LC_STP: _ev_stp, LC_OPTIC: _ev_optic,
                LC_ENV: _ev_env, LC_RESTART: _ev_restart, LC_CPU: _ev_cpu, LC_POE: _ev_poe, LC_AUTH: _ev_auth}


def _log_sort_key(r: LogEventRow):
    return -r.level, LOG_CAT_ORDER.index(r.cat), natural_key(r.obj)


def _cap_rows(rows: List[LogEventRow]) -> List[LogEventRow]:
    """每台最多 LOG_MAX_ROWS 列：其餘併成一列「其他事件」。"""
    if len(rows) <= LOG_MAX_ROWS:
        return rows
    keep, rest = rows[:LOG_MAX_ROWS - 1], rows[LOG_MAX_ROWS - 1:]
    r0 = rest[0]
    other = LogEventRow(max(r.level for r in rest), r0.host, r0.ip, LC_OTHER, f"另外 {len(rest)} 項",
                        sum(r.count for r in rest), "", "",
                        [f"{r.cat} {r.obj.splitlines()[0]} ×{r.count}" for r in rest[:8]] +
                        ([f"…等 {len(rest)} 項"] if len(rest) > 8 else []),
                        "每台最多列 20 項，其餘併在這一列", "依序處理上面的項目後，下次維護再比對", "", r0.source)
    return keep + [other]


def build_log_events(results: List["FileResult"], devices: List["HealthDevice"]) -> LogEventResult:
    """各檔結果 + 介面健康檢查結果 → Log 事件（build_health 時呼叫）。"""
    ctxs: Dict[str, _LogCtx] = {}
    for r in results:
        if r.error or r.logs is None or (r.health is None and r.topo is None):
            continue
        host = r.health.host if r.health else r.topo.host
        ip = (r.health.ip if r.health else "") or (r.topo.oob_ip if r.topo else "")
        key = host if host != "Unknown" else f"{host}\0{r.source}"     # 抓不到 Hostname 的不同設備不合併
        c = ctxs.setdefault(key, _LogCtx(host, ip, r.dev_type))
        c.add(r)
    for d in devices:
        if d.host in ctxs:
            ctxs[d.host].hrows = {iface_key(x.name): x for x in d.rows}
    world: Dict = {"ctx": HostIndex(), "config": {}, "admin": {}, "recover": {}, "logical": {}, "folded": {},
                   "folded_flaps": {}, "folded_ids": set(), "system": {}}
    for c in ctxs.values():
        if c.host != "Unknown":
            world["ctx"].add(c.host, c)
        for ln in c.events:
            if ln.cat == LC_FLAP and ln.data["down"] and ln.ts and not ln.data["proto"]:
                c.flap_down.setdefault(iface_key(ln.obj), []).append(ln.ts)
            elif ln.cat == EV_CONFIG and ln.ts:
                world["config"].setdefault(c.host, []).append(ln.ts)
            elif ln.cat == EV_ADMIN and ln.ts:
                world["admin"].setdefault((c.host, iface_key(ln.obj)), []).append(ln.ts)
            elif ln.cat == EV_RECOVER:
                world["recover"].setdefault((c.host, iface_key(ln.obj)), []).append(ln.ts)
            elif ln.cat == EV_LOGICAL and ln.data["down"] and ln.ts:
                world["logical"].setdefault((c.host, ln.obj.lower()), []).append(ln.ts)
            elif ln.cat == EV_SYSTEM:
                world["system"][c.host] = world["system"].get(c.host, 0) + 1
        if not any(c.flap_down.values()):                   # 只有 LINEPROTO（沒有 LINK 訊息）的平台
            for ln in c.events:
                if ln.cat == LC_FLAP and ln.data["down"] and ln.ts:
                    c.flap_down.setdefault(iface_key(ln.obj), []).append(ln.ts)

    topo_cache: Dict = {}

    def topo_notes() -> Dict:
        if "map" not in topo_cache:
            topo = build_topology(results)
            labels = {n["id"]: n["label"].lower() for n in topo["nodes"]}
            notes: Dict = {}
            for link in topo["links"]:
                for p in link["ports"]:
                    notes.setdefault((labels[link["a"]], _port_key(p["a"])), []).extend(p["notes"])
                    notes.setdefault((labels[link["b"]], _port_key(p["b"])), []).extend(p["notes"])
            topo_cache["map"] = notes
        return topo_cache["map"]

    world["topo_notes"] = topo_notes
    all_rows: List[LogEventRow] = []
    out_devices: List[LogDevice] = []
    order = {d.host: i for i, d in enumerate(devices)}
    for c in sorted(ctxs.values(), key=lambda x: (order.get(x.host, len(order)), x.host)):
        dev = LogDevice(c.host, c.ip, c.dev_type, "、".join(c.sources), c.info)
        if c.info and c.info.supported:
            boots = [ln.ts for ln in c.events if ln.cat == LC_RESTART and ln.data["kind"] == "RESTART" and ln.ts]
            members = [(ln.ts, ln.obj.split()[-1]) for ln in c.events
                       if ln.cat == LC_RESTART and ln.data["kind"] == "stack" and ln.ts and ln.obj[-1:].isdigit()]
            groups: Dict[Tuple[str, str], List[LogLine]] = {}
            folded = folded_flaps = 0
            for ln in c.events:
                if ln.cat not in LOG_HANDLERS:
                    continue
                if ln.cat == LC_FLAP and ln.data["down"] and ln.ts and (
                        any(-120 <= (ln.ts - t).total_seconds() <= LOG_BOOT_SECONDS for t in boots) or
                        any(abs((ln.ts - t).total_seconds()) <= 120 and iface_key(ln.obj)[1].split("/")[0] == sw
                            for t, sw in members)):
                    world["folded_ids"].add(id(ln))               # 本機重開機 / 該 Stack 成員異動時的介面中斷
                    folded_flaps += 1
                if ln.cat == LC_RESTART and ln.data["kind"] == "stack" and ln.ts and \
                        any(0 <= (ln.ts - t).total_seconds() <= LOG_BOOT_SECONDS for t in boots):
                    folded += 1
                    continue
                groups.setdefault((ln.cat, ln.obj), []).append(ln)
            world["folded"][c.host] = folded
            world["folded_flaps"][c.host] = folded_flaps
            rows = [r for (cat, obj), lines in groups.items()
                    for r in [LOG_HANDLERS[cat](c, obj, lines, world)] if r is not None]
            dev.rows = _cap_rows(sorted(rows, key=_log_sort_key))
            configs = [ln for ln in c.events if ln.cat == EV_CONFIG]
            dev.configs = len(configs)
            info = c.info
            if not info.total:
                dev.notes.append("沒有 show logging 內容（收集指令見「平台與指令」）")
            if info.logged and info.logged > info.total:
                span = f"（涵蓋 {_span_text(info.first, info.last)}）" if info.first and info.last else ""
                dev.notes.append(f"緩衝區已覆蓋：共記錄 {info.logged:,} 筆，只剩最近 {info.total:,} 筆{span}；"
                                 "建議加大 logging buffered 或送 Syslog Server")
            if info.sync == "*":
                dev.notes.append("設備時間不可信（時間戳記前有 *）：建議設定 NTP；跨設備的「同時發生」只作參考")
            elif info.sync == ".":
                dev.notes.append("NTP 未同步（時間戳記前有 .）：跨設備的「同時發生」只作參考")
            elif info.sync == "uptime":
                dev.notes.append("Log 只有開機時間、沒有日期，無法比對時間：建議 service timestamps log datetime msec")
            if configs and configs[-1].data["by"]:
                dev.notes.append(f"最近一次設定變更：{_fmt_time(configs[-1])} by {configs[-1].data['by']}")
            if c.skipped_edge:
                dev.notes.append(f"一般 port 上下線 {c.skipped_edge} 次未列入（多為終端開關機）")
            if c.skipped_peer_boot:
                dev.notes.append(f"對端重開機造成的介面中斷 {c.skipped_peer_boot} 次未列入（見對端的重開機列）")
            if folded_flaps:
                dev.notes.append(f"重開機 / Stack 成員異動時的介面中斷 {folded_flaps} 次已併入「重開機 / Stack / HA」")
            if world["system"].get(c.host):
                dev.notes.append(f"系統 / 模組狀態造成的 down {world['system'][c.host]} 筆未列入"
                                 "（Initializing、module removed 等，NX-OS）")
        elif c.info and c.info.error:
            dev.notes.append(f"Log 事件解析失敗：{c.info.error}")
        else:
            dev.notes.append("此平台尚未支援 Log 事件")
        all_rows.extend(dev.rows)
        out_devices.append(dev)
    all_rows.sort(key=lambda r: (_log_sort_key(r)[0], order.get(r.host, len(order)), r.host, *_log_sort_key(r)[1:]))
    return LogEventResult(all_rows, out_devices)


# ── 報表 ─────────────────────────────────────────────────────────────────────

LOG_EVENT_COLS = ["等級", "Hostname", "OOB IP", "事件類型", "對象", "次數", "第一次", "最後一次", "交叉比對", "判斷",
                  "建議", "最近一筆 Log", "Source File"]
LOG_STAT_COLS = ["Hostname", "OOB IP", "類型", "Log 時間範圍", "時間同步", "Log 筆數", "嚴重", "警告", "注意", "設定變更",
                 "主要事件", "說明", "Source File"]
LOG_RULE_COLS = ["事件類型", "比對的訊息", "等級（工具預設值）", "交叉比對", "判斷方式", "官方文件"]
LOG_SYNC_TEXT = {"": "已同步", "*": "未同步（時間戳記前有 *）", ".": "NTP 未同步（時間戳記前有 .）",
                 "nx": "—（NX-OS 不標示）", "uptime": "—（只有開機時間）"}
LOG_RULES = [
    (LC_FLAP, "IOS：%LINK-*-UPDOWN 為主；同一個 port 沒有 LINK 訊息時才用 %LINEPROTO-*-UPDOWN（同一次中斷兩個訊息"
     "只算一次）；Vlan / Loopback 的 LINEPROTO 只當證據。NX-OS：%ETHPORT-5-IF_DOWN_LINK_FAILURE、HW_FAILURE、"
     "SOFTWARE_FAILURE、NONE（原因寫在括號內，例 Transceiver Absent）、PORT_CHANNEL_MEMBERS_DOWN",
     "1～4 次 → 注意；≥ 5 次 → 警告（Cisco link-flap 預設 10 秒 5 次會 err-disable）；≥ 5 次且兩端任一端介面健康有警告以上"
     " → 嚴重；中斷前 5 分鐘內有設定變更 / shutdown → 注意（人為操作）。不列：一般 port（沒有交換器 / AP 等鄰居、不是 trunk）"
     "10 分鐘內 down 未達 3 次、shutdown 後 5 秒內的 line protocol down、本機重開機 / 該 Stack 成員異動時的中斷、"
     "全部發生在對端重開機時的中斷（都在「Log 事件統計」記次數）",
     "介面健康（CRC、errors、光功率、目前狀態）、CDP / LLDP 對端同時間是否也 down（≤ 3 秒）、對端是否正在重開機、"
     "%SYS-5-CONFIG_I、%LINK-5-CHANGED administratively down",
     "兩端同時中斷 + 錯誤計數 → 實體層；只有本端 → 本端模組 / 線材；設定變更後 → 人為操作", DOC_FLAP),
    ("NX-OS 介面 down 原因分流", "%ETHPORT-5-IF_DOWN_<原因>（Cisco Nexus 9000 NX-OS System Messages Reference）",
     "LINK_FAILURE / HW_FAILURE / SOFTWARE_FAILURE / NONE / PORT_CHANNEL_MEMBERS_DOWN → 介面中斷；"
     "ADMIN_DOWN / CHANNEL_ADMIN_DOWN / PARENT_ADMIN_DOWN / CHANNEL_MEMBERSHIP_UPDATE_IN_PROGRESS / CFG_CHANGE / "
     "INTERFACE_REMOVED / VRF_UNUSABLE → 人為操作（只當證據）；SUSPENDED* → Port-channel 成員暫停；"
     "原因為 Error disabled → err-disable；其他（INITIALIZING、MODULE_REMOVED、OFFLINE、UPGRADE_IN_PROGRESS、"
     "PARENT_DOWN、FC / FCIP 相關）→ 系統狀態，只計數",
     "", "依官方說明：Link failure = 實體連線中斷；Initializing = 介面正在啟動；No operational members = "
     "Port-channel 成員全部 down", DOC_NX_SYSMSG),
    (LC_PCSUSPEND, "%ETHPORT-5-IF_DOWN_SUSPENDED、SUSPENDED_BY_MODE、SUSPENDED_BY_SPEED、SUSPENDED_BY_WWN（NX-OS）", "警告",
     "該 port 的 CDP / LLDP 鄰居", "incompatible mode → 兩端模式不一致；incompatible speed → 速度不一致", DOC_NX_SYSMSG),
    (LC_ERRDIS, "%PM-*-ERR_DISABLE、%PM-*-ERR_RECOVER（IOS）、%ETHPORT-*-IF_DOWN_*（Error disabled，NX-OS）",
     "目前仍 err-disabled → 嚴重；已恢復 → 注意（與介面健康檢查一致）", "介面健康檢查的目前狀態、對端鄰居",
     "依原因（bpduguard、link-flap、psecure-violation、udld…）給建議", DOC_ERRDISABLE),
    (LC_MACFLAP, "%SW_MATM-*-MACFLAP_NOTIF", "任一 port 接 AP → 注意（無線漫遊）；兩個 port 都接交換器 → 警告，"
     "≥ 100 次 → 嚴重；其他 → 警告", "拓樸：兩個 port 各接什麼設備", "區分無線漫遊、迴圈、LACP 未成功", DOC_MACLOOP),
    (f"{LC_NATIVE} / {LC_DUPLEX}", "%CDP-*-NATIVE_VLAN_MISMATCH、%CDP-*-DUPLEX_MISMATCH", "警告",
     "拓樸解析的兩端 CDP 宣告、對端 Log 是否也有", "與拓樸圖的橘色連線一致", DOC_CDP),
    (LC_ROUTE, "%OSPF-*-ADJCHG、%DUAL-*-NBRCHANGE、%BGP-*-ADJCHANGE（IOS）、%OSPF-*-ADJCHANGE、"
     "%EIGRP-*-NBRCHANGE_DUAL（NX-OS）", "鄰居 down ≥ 1 次 → 警告",
     "CDP 鄰居 IP = 路由鄰居時對到實體 port，比對前後 60 秒內是否有介面 down；SVI line protocol；CPU 使用率",
     "有介面 down → 介面中斷造成；holding time / dead timer → Hello 逾時（查 CPU、封包遺失）；"
     "peer restarted / goodbye → 對端重啟或設定變更", DOC_EIGRP_DOWN),
    (LC_HSRP, "%HSRP-*-STATECHANGE", "失去 Active → 警告；只有成為 Active → 注意；只有 Speak / Standby 之間 → 不列",
     "切換前後 60 秒內是否有介面中斷", "有介面中斷 → 介面造成；沒有 → 另一台重開 / priority / Hello 遺失", ""),
    (LC_STP, "%SPANTREE-*-ROOTCHANGE、%SPANTREE-*-LOOPGUARD_BLOCK、%SPANTREE-*-ROOTGUARD_BLOCK", "警告",
     "變更前後 60 秒內是否有介面中斷", "Root 變更代表拓撲重新收斂", ""),
    (LC_OPTIC, "%SFF8472-*-THRESHOLD_VIOLATION（IOS）、%ETHPORT-*-IF_SFP_ / IF_XCVR_ ALARM / WARNING / ERROR（NX-OS）", "目前仍超出門檻 → 依光模組檢查等級；未連線且讀值 ≤ -30 dBm → 注意；"
     "已恢復 → 注意", "光模組檢查的目前讀值與狀態", "區分「仍異常」「曾經異常」「未接線」", DOC_DOM),
    (LC_ENV, "%PLATFORM*-*、%ENVMON-*、%IOSXE_PEM-*（電源 / 風扇 / 溫度，嚴重度 0～4 或 removed / fail）",
     "目前仍異常 → 嚴重；目前正常 → 注意；無法比對 → 警告", "維護報表 Power Status / Fan Status", "", ""),
    (LC_RESTART, "%SYS-*-RESTART、%SYS-*-RELOAD、%STACKMGR-*、%REDUNDANCY-*",
     "重開機 → 警告；有 reload 指令 → 注意（人為）；Stack 成員 / HA → 警告",
     "show version 的 uptime、Last reload reason；重開機後 15 分鐘內的 Stack 訊息併入重開機", "", ""),
    (LC_CPU, "%SYS-*-CPUHOG、%SYS-*-MALLOCFAIL、%SYS-*-CPURISINGTHRESHOLD", "警告", "維護報表 CPU / Memory", "", ""),
    (LC_POE, "%ILPOWER-*-（DENY / ERR / OVERDRAWN / FAULT）", "警告", "該 port 的 CDP / LLDP 鄰居（AP / 電話）",
     "", DOC_POE),
    (LC_AUTH, "%SEC_LOGIN-*-LOGIN_FAILED、%SNMP-*-AUTHFAIL（IOS）、%DAEMON-*-SYSTEM_MSG Authentication failure（NX-OS）",
     "同一來源 ≥ 10 次 → 注意", "次數、時間範圍、帳號", "SNMP 多為監控系統 community 設定錯誤", ""),
    ("設定變更（不單獨列）", "%SYS-*-CONFIG_I（IOS）、%VSHD-*-VSHD_SYSLOG_CONFIG_I（NX-OS）", "只計次數（Log 事件統計）",
     "其他事件前 5 分鐘內有設定變更 → 標示人為操作", "", ""),
    ("時間同步（不單獨列）", "IOS 時間戳記前綴：* 時間不可信、. NTP 未同步", "只標示在「Log 事件統計」",
     "未同步時，跨設備的「同時發生」只作參考", "", DOC_CLOCK),
    ("緩衝區覆蓋（不單獨列）", "show logging 標頭「Buffer logging: … N messages logged」", "只標示在「Log 事件統計」",
     "記錄總數 > 緩衝區剩下的行數 → 較早的事件已被覆蓋", "", ""),
]


def build_log_sheets(lr: Optional[LogEventResult]) -> Dict[str, Sheet]:
    """「Log 事件」「Log 事件統計」「Log 事件規則」三個分頁的內容。"""
    events = [[LEVEL_NAME[r.level], r.host, r.ip, r.cat, r.obj, r.count, r.first, r.last,
               "\n".join(f"• {x}" for x in r.evidence), r.judgment, r.advice, r.sample, r.source]
              for r in (lr.rows if lr else [])]
    stats = []
    for d in (lr.devices if lr else []):
        info = d.info if d.info and d.info.supported else None
        cnt = Counter(LEVEL_NAME[r.level] for r in d.rows)
        span = (f"{info.first:%m-%d %H:%M} ～ {info.last:%m-%d %H:%M}（{_span_text(info.first, info.last)}）"
                if info and info.first and info.last else "—")
        total = (f"{info.total:,}" + (f" / {info.logged:,}" if info.logged and info.logged > info.total else "")
                 if info else "—")
        cats = list(dict.fromkeys(r.cat for r in d.rows if r.cat != LC_OTHER))
        stats.append([d.host, d.ip, d.dev_type, span, LOG_SYNC_TEXT.get(info.sync, "") if info else "—", total,
                      *([cnt.get("嚴重", 0), cnt.get("警告", 0), cnt.get("注意", 0), d.configs] if info else [""] * 4),
                      "、".join(cats) or "—", "\n".join(d.notes), d.source])
    none = lambda cols, text: [[text] + [""] * (len(cols) - 1)]
    return {
        "Log 事件": (LOG_EVENT_COLS, events or none(LOG_EVENT_COLS, "無（沒有符合規則的 Log 事件）")),
        "Log 事件統計": (LOG_STAT_COLS, stats or none(LOG_STAT_COLS, "無")),
    }


def _decorate_log(name: str, ws, col: Dict[str, int], name_fill: Dict[str, str]):
    """Log 事件三個分頁的欄寬、對齊與等級顏色。"""
    fill = lambda hex_: PatternFill("solid", fgColor=hex_)
    top = Alignment(wrap_text=True, vertical="top")
    if name == "Log 事件":
        widths = {"事件類型": 20, "對象": 26, "交叉比對": 48, "判斷": 34, "建議": 40, "最近一筆 Log": 70}
        for r in range(2, ws.max_row + 1):
            for c in ws[r]:
                c.alignment = top
            lv = ws.cell(r, col["等級"])
            if lv.value in name_fill:
                lv.fill = fill(name_fill[lv.value])
                lv.font = Font(name="微軟正黑體", size=12, bold=True)
            ws.cell(r, col["次數"]).number_format = "#,##0"
            ws.cell(r, col["最近一筆 Log"]).font = Font(name="Consolas", size=10)
    elif name == "Log 事件統計":
        widths = {"Log 時間範圍": 34, "時間同步": 24, "主要事件": 40, "說明": 60}
        for r in range(2, ws.max_row + 1):
            for c in ws[r]:
                c.alignment = top
            for h in ("嚴重", "警告", "注意"):
                v = ws.cell(r, col[h])
                if isinstance(v.value, int) and v.value > 0:
                    v.fill = fill(name_fill[h])
            for h in ("時間同步", "說明"):
                v = ws.cell(r, col[h])
                if v.value and ("未同步" in str(v.value) or h == "說明"):
                    v.fill = fill(LEVEL_FILL[LV_NOTE])
    else:                                                               # Log 事件規則
        widths = {h: 44 for h in LOG_RULE_COLS[1:-1]}
        widths.update({"事件類型": 22, "官方文件": 30})
        for r in range(2, ws.max_row + 1):
            for c in ws[r]:
                c.alignment = top
            link = ws.cell(r, col["官方文件"])
            if str(link.value or "").startswith("http"):
                link.hyperlink = link.value
                link.font = Font(name="微軟正黑體", size=12, color="0563C1", underline="single")
    for h, w in widths.items():
        ws.column_dimensions[get_column_letter(col[h])].width = w


# ==============================================================================
# 15-5. 設定比對：改前 / 改後兩個 Log 資料夾 → 每台設備的 running-config 改了什麼
# ==============================================================================
# 流程：collect_config（取出設定，analyze_file 呼叫）→ pair_configs（配對同一台）→ redact_config（密碼換成代號）
#       → parse_config（依縮排 / FortiGate 的 config…end 切成樹）→ 逐層比對 → config_diff_html（單一 HTML，不連外）
# 比對原則：
#   - 以「區塊」為單位（interface、vlan、router…），同名區塊互相比，區塊換位置不算改變；ACL / 防火牆規則另外看順序
#   - 密碼先換成代號再比，畫面看得出「密碼有改」，但 HTML 裡沒有密碼；FortiGate 的 ENC 密碼與私鑰每次匯出都會不同
#     （沒改設定也一樣），不比對：
#     https://community.fortinet.com/t5/FortiGate/Technical-Tip-Constant-changing-of-password-and-encrypted/ta-p/258874
#   - VLAN 清單先展開成編號再比。NX-OS 清單太長會折成好幾行，多一個 VLAN 後面全部移位，逐行比會誤報

CONFIG_CMDS = {                    # 各平台「完整設定」的指令；帶 | 過濾或參數（show run interface…）的不算
    "FortiGate": (("show", "full-configuration"), ("show",)),
    "AireOS": (("show", "run-config", "commands"),),
}
CONFIG_CMDS_DEFAULT = (("show", "running-config"),)
CONFIG_NEED = {"FortiGate": "備份設定檔 .conf 或 show full-configuration", "AireOS": "show run-config commands"}
CONFIG_END_TYPES = ("Switch", "WLC")                 # IOS / IOS-XE 的設定一定以 end 結尾
CONFIG_NOISE_RE = re.compile(                        # 每次執行都不同、不是設定的行
    r"^(?:Building configuration|Current configuration|Load for |Time source |No configuration change|ntp clock-period"
    r"|#(?!config-version)|!(?!\s*Version )|[*.]?[A-Z][a-z]{2}\s+\d+ .*%[A-Z0-9_]+-\d-|\d{4} [A-Z][a-z]{2}\s+\d+ .*%[A-Z0-9_]+-\d-)")
CERT_HEX_RE = re.compile(r"^\s*(?:[0-9A-Fa-f]{2,8}\s*){1,10}$")
VLAN_IDS = r"\d{1,4}(?:-\d{1,4})?(?:,\d{1,4}(?:-\d{1,4})?)*,?"
VLAN_LINE_RE = re.compile(rf"^vlan ({VLAN_IDS})$")
VLAN_IN_LINE_RE = re.compile(rf"^(.*?\bvlan (?:(?:trunk )?allowed )?(?:add )?)({VLAN_IDS})( .*)?$")
TRUNK_RE = re.compile(rf"^((?:switchport .*\b)?(?:trunk )?(?:allowed vlan|vlan trunk allowed)) (?:add )?({VLAN_IDS})$")


@dataclass
class DeviceConfig:
    """從一份 Log 取出的設定。"""
    lines: List[str]
    source: str = ""                                 # 由哪個指令取得
    notes: List[str] = field(default_factory=list)   # 提醒：可能沒收完整、有兩份以上…


def _config_outputs(parser: "BaseParser", dev_type: str) -> List[Tuple[str, str, bool]]:
    """依優先順序找完整設定的輸出：[(指令, 內容, 後面還有沒有其他輸出)]；找到第一種來源就回傳。"""
    sources = [parser.idx, _extra_index(parser)]
    if parser.TECH_FALLBACK:
        sources.append(CommandIndex(parser.content, TECH_SECTION_RE))
    for want in CONFIG_CMDS.get(dev_type, CONFIG_CMDS_DEFAULT):
        for idx in sources:
            found = []
            for toks, pipe, start, end in (idx._entries if idx else ()):
                if pipe or not idx._abbrev_match(toks, want):
                    continue
                out = idx.text[start:end]
                if out.strip() and not CLI_ERROR_RE.match(out.strip()):
                    found.append((" ".join(want), out, end < len(idx.text)))
            if found:
                return found
    return []


def collect_config(parser: "BaseParser", dev_type: str) -> Optional[DeviceConfig]:
    """取出完整的 running-config；沒收到回傳 None。同一份 Log 收了好幾次時用最後一份（改完設定後常會再收一次）。"""
    if dev_type == "FortiGate" and re.match(r"\s*#config-version=", parser.content[:300]):
        found = [("備份設定檔", parser.content, True)]
    else:
        found = _config_outputs(parser, dev_type)
    if not found:
        return None
    source, text, closed = found[-1]
    cfg = DeviceConfig([ln.rstrip() for ln in text.split("\n") if ln.strip() and not CONFIG_NOISE_RE.match(ln)], source)
    if len(found) > 1:
        cfg.notes.append(f"這份 Log 有 {len(found)} 次 {source}，採用最後一份")
    if dev_type in CONFIG_END_TYPES or dev_type == "FortiGate":
        ends = [i for i, ln in enumerate(cfg.lines) if ln == "end"]
        closed = bool(ends)
        if ends and dev_type != "FortiGate":
            del cfg.lines[ends[-1]:]                 # end 之後不是設定（例：畫面上跳出來的訊息）
        elif ends and cfg.lines[-1] != "end":
            closed = source != "備份設定檔"           # .conf 被截斷；CLI 後面可能接著提示符，不當成截斷
    if not closed:
        cfg.notes.append("設定可能沒收完整（結尾不完整），後半段會被看成「移除」或「新增」，請先確認 Log")
    return cfg


# ── 密碼：換成代號 ────────────────────────────────────────────────────────────
_SEC = r"(?P<s>\"[^\"]*\"|\S+)"
_TYP = (r"(?:(?:\d{1,2}|ciphertext|plaintext|encrypted|cipher|clear|clear-text|ascii|hex|md5|text|key-string|"
        r"auth-pass|priv-pass|hmac-\S+|sha\d*(?:-\d+)?|aes(?:-\d+)?)\s+)*")
# 所有平台共用的密碼規則（只有這一份）：群組 s 是要換掉的內容。寧可多遮，不可漏掉
MASK_RES = [re.compile(p, re.I) for p in (
    rf"(?<![\w-])(?:password|secret|passphrase|passwd|key-string|auth-pass|priv-pass)\s+(?!lifetime\b|strength|polic|encryption|expir|history|prompt|min-|complex|recovery)"
    rf"(?:level\s+\d+\s+)?(?:encrypted\s+)?{_TYP}{_SEC}",
    rf"(?<!crypto )(?<!ssh )(?<![\w-])key\s+(?!chain\b|config-key\b|\d+$){_TYP}{_SEC}",
    rf"\bcrypto (?:isakmp|ikev\d) key\s+{_TYP}{_SEC}",
    rf"\bpre-shared-key\s+(?:(?:local|remote)\s+)?(?:address\s+\S+(?:\s+\d\S+)?\s+key\s+)?{_TYP}{_SEC}",
    rf"\b(?:server-key|authentication-key(?:\s+\d+)?|message-digest-key\s+\d+)\s+{_TYP}{_SEC}",
    rf"\b(?:wpa-psk|set-key|wep\d*)\s+{_TYP}{_SEC}",
    rf"^\s*(?:standby|vrrp|glbp|hsrp|authentication)\b.*?\bauthentication\s+(?!mode\b|key-chain\b|open\b|order\b|priority\b){_TYP}{_SEC}",
    rf"^\s*authentication\s+(?:text|md5)\s+(?!key-chain\b){_TYP}{_SEC}",
    rf"\bsnmp-server community\s+{_SEC}",
    r"\bsnmp-server host\s+\S+(?:\s+vrf\s+\S+)?(?:\s+(?:traps?|informs?))?(?:\s+version\s+(?:1|v1|2c|v2c|3\s+\w+|v3\s+\w+))?"
    rf"(?:\s+community)?\s+(?!version\b|traps?\b|informs?\b|udp-port\b|source-interface\b|use-vrf\b|filter-vrf\b){_SEC}",
    rf"\bauth\s+(?:md5|sha\S*)\s+(?:auth-pass\s+)?{_TYP}{_SEC}",
    rf"\bpriv\s+(?:(?:des|3des|aes(?:-\d+)?(?:\s+\d{{3}})?)\s+)?(?:priv-pass\s+)?{_TYP}{_SEC}",
    rf"\bid-?token\s+{_SEC}",
    r"://[^\s:/@]+:(?P<s>[^\s@/]+)@",
    # AireOS：show run-config commands
    rf"^\s*config snmp community (?:create|delete)\s+{_SEC}",
    rf"^\s*config snmp community (?:accessmode|mode)\s+\S+\s+{_SEC}",
    rf"^\s*config snmp community ipaddr\s+\S+\s+\S+\s+{_SEC}",
    rf"^\s*config (?:mgmtuser|netuser) add\s+\S+\s+{_SEC}",
    rf"^\s*config snmp v3user create\s+\S+\s+\S+\s+\S+\s+\S+\s+{_SEC}",
    rf"^\s*config snmp v3user create\s+\S+\s+\S+\s+\S+\s+\S+\s+\S+\s+{_SEC}",
    rf"^\s*config (?:radius|tacacs) \w+ add\s+\d+\s+\S+\s+\d+\s+(?:ascii|hex)\s+{_SEC}",
)]
FGT_MASK_RE = re.compile(r"^\s*set\s+(?:\S*(?:passw(?:or)?d|passphrase|psksecret|secret|token|-pwd|-key)\S*|key|community|seed|reg-id)\s+"
                         r"(?P<s>\"(?:[^\"\\]|\\.)*\"|\S.*)$", re.I)
FGT_ENC_RE = re.compile(r"\bENC\s+\S+|\"?-----BEGIN [A-Z ]*PRIVATE KEY-----[^\"]*\"?")
FGT_ENC_TEXT = "<密碼，每次匯出都不同，不比對>"
REMOVED_RE = re.compile(r"<removed>|<hidden>|\*{4,}", re.I)


class Redactor:
    """密碼 → 流水號代號。同一個密碼永遠是同一個代號，所以看得出有沒有改、哪些地方用同一組。"""

    def __init__(self):
        self.ids: Dict[str, str] = {}

    def label(self, secret: str) -> str:
        return self.ids.setdefault(secret.strip('"'), f"<密碼{len(self.ids) + 1}>")

    def line(self, text: str) -> str:
        for rx in MASK_RES:
            pos = 0
            while True:
                m = rx.search(text, pos)
                if not m:
                    break
                a, b = m.span("s")
                s = m.group("s")
                if s.startswith("<密碼") or REMOVED_RE.fullmatch(s.strip('"')):
                    pos = max(b, pos + 1)
                    continue
                new = self.label(s)
                text = text[:a] + new + text[b:]
                pos = a + len(new)
        return text

    def sweep(self, lines: List[str]) -> List[str]:
        """已知的密碼如果也出現在其他地方（例：description 裡），一併換掉。太短或純數字的不掃，避免把一般內容換掉。"""
        known = sorted((s for s in self.ids if len(s) >= 4 and not s.isdigit()), key=len, reverse=True)
        if not known:
            return lines
        rx = re.compile(r"(?<![\w-])(?:" + "|".join(map(re.escape, known)) + r")(?![\w-])")
        return rx.sub(lambda m: self.ids[m.group()], "\n".join(lines)).split("\n")


def join_quotes(lines: List[str]) -> List[str]:
    """FortiGate：引號內換行的字串（憑證、私鑰、登入頁面）接成一行，憑證換成指紋；超過 400 行沒有結尾就不接。"""
    out, i, n = [], 0, len(lines)
    odd = lambda t: t.replace("\\\\", "").replace('\\"', "").count('"') % 2
    while i < n:
        text = lines[i]
        i += 1
        if odd(text):
            j = next((k for k in range(i, min(n, i + 400)) if odd(lines[k])), None)
            if j is None and "PRIVATE KEY" in text:              # Log 在私鑰中間斷掉：後面全部當成私鑰遮掉
                j = n - 1
            if j is not None:
                text = " ⏎ ".join([text] + [ln.strip() for ln in lines[i:j + 1]])
                i = j + 1
        if "-----BEGIN CERT" in text:
            text = re.sub(r"-----BEGIN CERT.*-----END [^\"]*", lambda m: cert_text([m.group()]), text)
        out.append(text)
    return out


def cert_text(lines: List[str]) -> str:
    """憑證 →「憑證內容（指紋 xxxxxxxx）」：重新產生時只列一行，不會列出幾十行亂碼。"""
    return f"憑證內容（指紋 {hashlib.sha256(''.join(''.join(lines).split()).encode('utf-8')).hexdigest()[:8]}）"


def redact_config(lines: List[str], red: Redactor, fortigate: bool = False) -> List[str]:
    """設定裡的密碼全部換成代號（在比對與寫進 HTML 之前）。"""
    if not fortigate:
        return [red.line(ln) for ln in lines]
    out, path = [], []
    for ln in join_quotes(lines):                      # 先接成一行再遮：私鑰有很多行，逐行遮會漏掉內文
        s = ln.strip()
        if s.startswith("config "):
            path.append(s[7:])
        elif s == "end" and path:
            path.pop()
        ln = FGT_ENC_RE.sub(FGT_ENC_TEXT, ln)
        m = FGT_MASK_RE.match(ln)
        if not m and path and path[-1] == "system snmp community":
            m = re.match(r'^\s*set name (?P<s>"[^"]*"|\S+)$', ln)
        if m and FGT_ENC_TEXT not in m.group("s"):
            ln = ln[:m.start("s")] + red.label(m.group("s"))
        out.append(ln)
    return out


# ── 設定 → 樹 ────────────────────────────────────────────────────────────────
class CfgNode:
    """設定的一行，以及縮排在它底下的行。"""
    __slots__ = ("text", "kids")

    def __init__(self, text: str, kids: Optional[List["CfgNode"]] = None):
        self.text, self.kids = text, kids or []


def join_blocks(lines: List[str]) -> List[Tuple[int, str]]:
    """設定 → [(縮排, 文字)]：憑證（十六進位或 BEGIN…END）收成一行，banner 的內文縮排在 banner 底下。"""
    out, i, n = [], 0, len(lines)
    while i < n:
        ln = lines[i]
        text, ind = ln.strip(), len(ln) - len(ln.lstrip())
        i += 1
        if "-----BEGIN" in text:
            j = i
            while j < n and "-----END" not in lines[j - 1]:
                j += 1
            out.append((ind, cert_text(lines[i - 1:j])))
            i = j
            continue
        out.append((ind, text))
        if re.match(r"certificate \S", text):
            j = i
            while j < n and CERT_HEX_RE.match(lines[j]):
                j += 1
            if j > i:
                out.append((ind + 1, cert_text(lines[i:j])))
                i = j + (j < n and lines[j].strip() == "quit")
            continue
        m = re.match(r"banner \S+ (\S.*)$", text)
        if m:
            rest = m[1]
            mark = "^C" if rest.startswith("^C") else rest[0]
            if not mark.isalnum() and mark not in rest[len(mark):]:
                j = next((k for k in range(i, min(n, i + 200)) if mark in lines[k]), None)
                if j is not None:
                    out += [(ind + 1, x.strip()) for x in lines[i:j + 1] if x.strip(f" {mark}")]
                    i = j + 1
    return out


def parse_config(lines: List[str], fortigate: bool = False) -> List[CfgNode]:
    """設定 → 頂層節點。一般設備看縮排；FortiGate 看 config / edit … next / end（vdom 裡的區塊沒有縮排）。"""
    root = CfgNode("")
    stack: List[Tuple[int, CfgNode]] = [(-1, root)]
    for ind, text in ([(0, ln.strip()) for ln in lines] if fortigate else join_blocks(lines)):
        if fortigate:
            if text in ("next", "end"):
                if text == "end" and len(stack) > 2 and stack[-1][1].text.startswith("edit "):
                    stack.pop()                                  # vdom：edit 沒有 next，直接 end
                if len(stack) > 1:
                    stack.pop()
                continue
            node = CfgNode(text)
            stack[-1][1].kids.append(node)
            if text.startswith(("config ", "edit ")):
                stack.append((0, node))
            continue
        while len(stack) > 1 and stack[-1][0] >= ind:
            stack.pop()
        node = CfgNode(text)
        stack[-1][1].kids.append(node)
        stack.append((ind, node))
    return root.kids


def expand_vlans(text: str) -> set:
    """「1,10-12」→ {1, 10, 11, 12}"""
    out = set()
    for part in text.split(","):
        if part:
            a, _, b = part.partition("-")
            out.update(range(int(a), min(int(b or a), 4095) + 1))
    return out


def vlan_text(ids: set) -> str:
    """{1, 10, 11, 12} →「1,10-12」"""
    out, ids = [], sorted(ids)
    for v in ids:
        if out and out[-1][1] == v - 1:
            out[-1][1] = v
        else:
            out.append([v, v])
    return ",".join(str(a) if a == b else f"{a}-{b}" for a, b in out)


def vlan_change(old: set, new: set) -> str:
    return "；".join(f"{name} VLAN {vlan_text(ids)}" for name, ids in (("新增", new - old), ("移除", old - new)) if ids)


def _merge_trunk(node: CfgNode):
    """介面底下的 VLAN 清單常拆成好幾行（allowed vlan … / allowed vlan add …），合併成一行再比。"""
    first: Dict[str, CfgNode] = {}
    kids = []
    for k in node.kids:
        m = TRUNK_RE.match(k.text) if not k.kids else None
        if not m:
            kids.append(k)
        elif m[1] in first:
            f = first[m[1]]
            f.text = f"{m[1]} {vlan_text(expand_vlans(f.text.rsplit(' ', 1)[1]) | expand_vlans(m[2]))}"
        else:
            first[m[1]] = k
            k.text = f"{m[1]} {vlan_text(expand_vlans(m[2]))}"
            kids.append(k)
    node.kids = kids


def acl_line_name(text: str) -> str:
    """單行寫法的 ACL / prefix-list（access-list 10 permit …）屬於哪一條；不是就回傳空字串。"""
    m = re.match(r"((?:ip(?:v6)? )?(?:access-list|prefix-list) \S+)\s+\S", text)
    return m[1] if m and m[1].split()[-1] not in ("standard", "extended", "resequence") else ""


def split_sections(top: List[CfgNode], fortigate: bool = False) -> Tuple[Dict[str, CfgNode], set]:
    """
    頂層節點 → ({區塊名稱: 節點}, 全部 VLAN 編號)。
    沒有下層的單行設定放進「全域設定」；同一條 access-list / prefix-list 的各行收成一個區塊（要看順序）。
    """
    out: Dict[str, CfgNode] = {}
    vlans: set = set()

    def put(name: str, kids: List[CfgNode]):
        out.setdefault(name, CfgNode(name)).kids.extend(kids)

    for node in top:
        text = node.text
        m = VLAN_LINE_RE.match(text)
        if m:
            vlans |= expand_vlans(m[1])
            if node.kids and m[1].isdigit():
                put(text, node.kids)
                continue
            if not node.kids:
                continue
        if fortigate and text == "config vdom":
            for vdom in node.kids:
                for k in vdom.kids:
                    put(f"{vdom.text[5:]} › {k.text}", k.kids)
            continue
        if fortigate and text == "config global":
            for k in node.kids:
                put(f"global › {k.text}", k.kids)
            continue
        if not node.kids and acl_line_name(text):
            put(acl_line_name(text), [CfgNode(text)])
        elif node.kids or re.match(r"(?:interface|config) \S", text):
            _merge_trunk(node)
            put(text, node.kids)
        else:
            put("", [node])
    return out, vlans


# ── 比對 ─────────────────────────────────────────────────────────────────────
ORDERED_RE = re.compile(r"access-list|prefix-list|^policy-map|^aaa group server|config firewall (?:\S*policy|central-snat-map)", re.I)
# 同一個指令改值時算「修改」：至少要有幾個字相同才配成一對。沒列到的：3 個字以內 1、其他 2
PAIR_RULES = [(re.compile(p, re.I), n) for p, n in (
    (r"(?:vlan \d|interface|feature|access-list|permit|deny|remark|member vni)\b", 99),
    (r"\d+ (?:permit|deny|remark)\b", 1),
    (r"ip(?:v6)? route vrf\b", 6), (r"ip(?:v6)? route \S+/\d+", 3), (r"ip(?:v6)? route\b", 4),
    (r"(?:ntp|logging|snmp-server|radius-server|tacacs-server) (?:server|peer|host)\b", 3), (r"logging server\b", 3),
    (r"neighbor\b", 3), (r"(?:username|user|network|aggregate-address|redistribute|edit|snmpv3)\b", 2),
    (r"ip(?:v6)? (?:prefix-list|host|name-server)\b", 5), (r"standby|vrrp|crypto|aaa\b", 3), (r"config\b", 4),
    (r"(?:description|channel-group)\b", 1))]
# 需注意的改變（會影響連線、管理或安全）：（類別, 區塊名稱或該行符合的內容）；判斷時忽略開頭的 no / undo / unset
ATTENTION = [(name, re.compile(p, re.I)) for name, p in (
    ("埠啟用 / 關閉", r"^(?:shutdown|set status (?:up|down|enable|disable))\b"),
    ("埠的 VLAN 成員", r"^(?:switchport (?!nonegotiate|port-security)|vlan (?:access|trunk)\b|voice vlan|private-vlan\b)"),
    ("VLAN", r"^(?:vlan \d|vn-segment\b|VLAN 清單)"),
    ("STP", r"^spanning-tree\b"),
    ("Port-channel / vPC", r"^(?:channel-group|lag |vpc\b|lacp\b|peer-keepalive|vsx\b|set member\b)"),
    ("IP 位址", r"^(?:ip(?:v6)? (?:address|static)\b|set ip\b)"),
    ("閘道備援", r"^(?:standby|vrrp|hsrp|glbp|active-gateway|fabric forwarding)\b"),
    ("路由", r"^(?:ip(?:v6)? route\b|router \S|network \S|neighbor \S|redistribute\b|ip default-gateway|vrf\b|route-map\b)|"
            r"config router\b"),
    ("ACL / 防火牆規則", r"access-list\b|access-group\b|prefix-list\b|access-class\b|config firewall\b|^(?:\d+ )?(?:permit|deny)\b"),
    ("VXLAN", r"^(?:interface nve|member vni|evpn|vni \d)"),
    ("帳號 / 認證", r"^(?:username|user |aaa\b|radius|tacacs|enable (?:secret|password)|login\b|dot1x|mab\b)|config (?:system admin|user)\b"),
    ("管理存取", r"^(?:line (?:vty|con)|transport input|ip (?:http|ssh)|ssh |telnet|https-server|feature (?:telnet|ssh)|set allowaccess)|"
                r"config system global\b"),
    ("SNMP", r"^(?:config )?(?:system )?snmp|system snmp"),
)]


def _pair_need(text: str, tokens: int) -> int:
    for rx, n in PAIR_RULES:
        if rx.match(text):
            return n
    return 1 if tokens <= 3 else 2


def _strip_no(text: str) -> str:
    return re.sub(r"^(?:no|undo|unset) ", "", text)


def pair_lines(old: List[str], new: List[str]) -> List[Tuple[int, int]]:
    """同一層裡「移除的行」與「新增的行」配對：是同一個指令改了值 → [(old 索引, new 索引)]，其餘維持一刪一增。"""
    if len(old) * len(new) > 40000:                              # 整個區塊換掉，逐行配對沒有意義
        return []
    A, B = [_strip_no(t) for t in old], [_strip_no(t) for t in new]
    cand = []
    for i, a in enumerate(A):
        ta, va = a.split(), VLAN_IN_LINE_RE.match(a)
        need = _pair_need(a, len(ta))
        for j, b in enumerate(B):
            tb = b.split()
            if ta[0] != tb[0]:
                continue
            vb = VLAN_IN_LINE_RE.match(b) if va and (need != 99 or min(len(va[2]), len(b) - 5) > 4) else None   # 單一 VLAN 編號不同就是不同的 VLAN
            if a == b or (vb and va[1] == vb[1] and va[3] == vb[3]):
                score = 1000
            else:
                score = next((k for k, (x, y) in enumerate(zip(ta, tb)) if x != y), min(len(ta), len(tb)))
                if score < need:
                    continue
            cand.append((-score, abs(i - j), i, j))
    used_a, used_b, out = set(), set(), []
    for _s, _d, i, j in sorted(cand):
        if i not in used_a and j not in used_b:
            used_a.add(i)
            used_b.add(j)
            out.append((i, j))
    return out


def _change_note(a: str, b: str) -> str:
    """修改的補充說明：VLAN 清單差在哪、密碼有改。"""
    va, vb = VLAN_IN_LINE_RE.match(a), VLAN_IN_LINE_RE.match(b)
    if va and vb and va[1] == vb[1] and va[3] == vb[3] and re.search(r"[,-]|allowed", va[2] + vb[2] + va[1]):
        return vlan_change(expand_vlans(va[2]), expand_vlans(vb[2]))
    if re.sub(r"<密碼\d+>", "", a) == re.sub(r"<密碼\d+>", "", b):
        return "密碼有改"
    return "憑證內容不同" if "憑證內容" in a and "憑證內容" in b else ""


def _keyed(nodes: List[CfgNode]) -> Dict[Tuple[str, int], CfgNode]:
    """同一層可能有內容相同的行：加上出現次序當作鍵。"""
    seen: Counter = Counter()
    out = {}
    for n in nodes:
        out[(n.text, seen[n.text])] = n
        seen[n.text] += 1
    return out


def _size(node: CfgNode) -> int:
    return sum(1 + _size(k) for k in node.kids)


def _closing(node: CfgNode) -> str:
    """FortiGate 區塊的結尾（只有「完整設定」要顯示）。"""
    return "end" if node.text.startswith("config ") else "next" if node.text.startswith("edit ") else ""


def _emit(rows: List[List], sign: str, node: CfgNode, depth: int, close: bool = False):
    def put(text: str):
        text = "  " * depth + text
        rows.append([sign, "" if sign == "+" else text, "" if sign == "-" else text, ""])

    put(node.text)
    for k in node.kids:
        _emit(rows, sign, k, depth + 1, close)
    if close and _closing(node):
        put(_closing(node))


def _moved(old: List, new: List) -> set:
    """兩邊都有、但前後順序不同的項目（最少要搬動哪幾個）。"""
    pos = {k: i for i, k in enumerate(old)}
    tails: List[int] = []                                        # 最長遞增子序列：不在裡面的就是被搬動的
    prev, idx = {}, []
    for k in new:
        p = pos[k]
        at = bisect_right(tails, p)
        if at == len(tails):
            tails.append(p)
            idx.append(k)
        else:
            tails[at] = p
            idx[at] = k
        prev[k] = idx[at - 1] if at else None
    keep, k = set(), idx[-1] if idx else None
    while k is not None:
        keep.add(k)
        k = prev[k]
    return set(new) - keep


def diff_nodes(old: List[CfgNode], new: List[CfgNode], rows: List[List], depth: int = 0, ordered: bool = False,
               full: bool = False, close: bool = False):
    """
    比對同一層的行，結果依「改後」的順序加進 rows：[符號, 改前, 改後, 說明]
      = 相同、~ 修改、- 移除、+ 新增、> 順序改變、… 相同的下層區塊（只寫行數）
    full：相同的下層區塊也逐行列出（完整設定用）；close：補上 FortiGate 的 next / end
    """
    A, B = _keyed(old), _keyed(new)
    gone = [k for k in A if k not in B]
    came = [k for k in B if k not in A]
    leaf_a, leaf_b = [k for k in gone if not A[k].kids], [k for k in came if not B[k].kids]
    pairs = {leaf_b[j]: leaf_a[i] for i, j in pair_lines([k[0] for k in leaf_a], [k[0] for k in leaf_b])}
    paired = {a: b for b, a in pairs.items()}
    both_a, both_b = [k for k in A if k in B], [k for k in B if k in A]
    moved = _moved(both_a, both_b) if ordered and both_a != both_b else set()
    if full and depth == 0:                                      # 單行寫法的 ACL / prefix-list：同一條的各行要看順序
        for name in {acl_line_name(k[0]) for k in both_a} - {""}:
            moved |= _moved([k for k in both_a if acl_line_name(k[0]) == name], [k for k in both_b if acl_line_name(k[0]) == name])
    after: Dict[Optional[Tuple], List] = {}                      # 移除的行：接在改前的上一行（兩邊都有，或改了值的行）後面
    last = None
    for k in A:
        if k in B or k in paired:
            last = paired.get(k, k)
        else:
            after.setdefault(last, []).append(k)
    pad = "  " * depth
    for k in after.get(None, []):
        _emit(rows, "-", A[k], depth, close)
    for k in B:
        node = B[k]
        if k in A:
            text = pad + node.text
            if k in moved:
                rows.append([">", text, text, "順序改變"])
            sub: List[List] = []
            if node.kids or A[k].kids:
                diff_nodes(A[k].kids, node.kids, sub, depth + 1, ordered or bool(ORDERED_RE.search(node.text)), full, close)
            if full or any(r[0] not in "=…" for r in sub):
                if k not in moved:
                    rows.append(["=", text, text, ""])
                rows += sub
                if close and _closing(node):
                    rows.append(["=", pad + _closing(node), pad + _closing(node), ""])
            elif k not in moved:
                rows.append(["…", text, text, f"{_size(node)} 行沒有改"] if node.kids else ["=", text, text, ""])
        elif k in pairs:
            a = pairs[k][0]
            rows.append(["~", pad + a, pad + node.text, _change_note(a, node.text)])
        else:
            _emit(rows, "+", node, depth, close)
        for g in after.get(k, []):
            _emit(rows, "-", A[g], depth, close)


def attention_of(title: str, rows: List[List]) -> List[str]:
    """這個區塊的改變屬於哪些「需注意」類別。"""
    texts = [_strip_no(title.split(" › ")[-1])] + [_strip_no(t.strip()) for r in rows if r[0] not in "=…" for t in r[1:3] if t]
    return [name for name, rx in ATTENTION if any(rx.search(t) for t in texts)]


def merge_vlan_lists(top: List[CfgNode]) -> List[CfgNode]:
    """完整設定用：折成好幾行的 VLAN 清單合併成一行（放在第一行的位置），兩邊才對得齊。"""
    lists = [n for n in top if not n.kids and VLAN_LINE_RE.match(n.text)]
    if len(lists) < 2:
        return top
    one = CfgNode("vlan " + vlan_text(set().union(*(expand_vlans(n.text[5:]) for n in lists))))
    return [one if n is lists[0] else n for n in top if n is lists[0] or n not in lists[1:]]


def full_config_rows(old: List[CfgNode], new: List[CfgNode], fortigate: bool = False) -> List:
    """整份設定逐行對齊 → 相同的行只存文字，有改的行存 [符號, 改前, 改後, 說明]。以改後的順序為準。"""
    rows: List[List] = []
    diff_nodes(merge_vlan_lists(old), merge_vlan_lists(new), rows, full=True, close=fortigate)
    return [r[2] if r[0] == "=" else r for r in rows]


def diff_config(old: List[str], new: List[str], fortigate: bool = False) -> Tuple[List[Dict], List]:
    """
    兩份（已換掉密碼的）設定 → (有改的區塊, 完整設定)
      有改的區塊：[{title, state, attention, rows}]，依改後設定的順序；完整設定：見 full_config_rows
    """
    tops = [parse_config(x, fortigate) for x in (old, new)]
    (A, va), (B, vb) = (split_sections(t, fortigate) for t in tops)
    out = []

    def add(title: str, state: str, rows: List[List]):
        out.append({"title": title or "全域設定", "state": state, "attention": attention_of(title, rows), "rows": rows})

    shown = {int(t[5:]) for t in set(A) ^ set(B) if re.fullmatch(r"vlan \d+", t)}   # 自己有區塊的 VLAN，下面會列
    if (va ^ vb) - shown:
        add("VLAN 清單", "~", [["~", f"vlan {vlan_text(va)}", f"vlan {vlan_text(vb)}", vlan_change(va, vb)]])
    for title in list(B) + [t for t in A if t not in B]:
        a, b = A.get(title), B.get(title)
        m = re.fullmatch(r"vlan (\d+)", title)
        if (a is None or b is None) and not (m and int(m[1]) in va & vb):   # VLAN 原本就在清單裡，只是多了名稱 → 算修改
            sign = "+" if a is None else "-"
            if title:
                rows: List[List] = []
                _emit(rows, sign, CfgNode(title.split(" › ")[-1], (b or a).kids), 0)
                add(title, sign, rows)
                continue
        rows = []
        diff_nodes(a.kids if a else [], b.kids if b else [], rows, 0, bool(ORDERED_RE.search(title)))
        if not title:                                              # 全域設定彼此無關，只列有改的
            rows = [r for r in rows if r[0] not in "=…"]
        if any(r[0] not in "=…" for r in rows):
            add(title, "~", rows)
    return out, full_config_rows(*tops, fortigate)


# ── 配對與整體結果 ────────────────────────────────────────────────────────────
@dataclass
class ConfigDevice:
    """一台設備在一個資料夾裡的設定。"""
    host: str
    dev_type: str
    model: str
    serials: List[str]
    file: str
    config: Optional[DeviceConfig]
    notes: List[str] = field(default_factory=list)


def config_devices(results: List["FileResult"]) -> List[ConfigDevice]:
    """各檔解析結果 → 設備清單；同一台收了好幾份時只留一份（有設定的優先，其次檔名排序最後的）。"""
    groups: Dict[Tuple, List[ConfigDevice]] = {}
    for r in results:
        rows = r.rows or []
        host = next((str(x["Hostname"]) for x in rows if not str(x["Hostname"]).startswith(MARK)
                     and x["Hostname"] not in EMPTY_VALUES), "") or (r.health.host if r.health else "")
        serials = [s for s in (_norm_serial(x.get("Serial Number")) for x in rows) if s not in NO_SERIAL]
        d = ConfigDevice(host if host not in EMPTY_VALUES else r.source, r.dev_type, str(rows[0].get("Model", "")) if rows else "",
                         serials, r.source, r.config)
        groups.setdefault((d.dev_type, d.host.lower(), serials[0] if serials else ""), []).append(d)
    for key in [k for k in groups if not k[2]]:                    # .conf 沒有序號：併進同名、有序號的那台
        same = [k for k in groups if k[:2] == key[:2] and k[2]]
        if len(same) == 1:
            groups[same[0]] += groups.pop(key)
    out = []
    for items in groups.values():
        items.sort(key=lambda d: d.file)
        best = max(items, key=lambda d: (d.config is not None, items.index(d)))
        if len(items) > 1:
            best.notes.append(f"這台有 {len(items)} 份 Log，採用 {best.file}")
            best.serials = best.serials or next((d.serials for d in items if d.serials), [])
        out.append(best)
    return out


def pair_configs(old: List[ConfigDevice], new: List[ConfigDevice]) -> List[Tuple[Optional[ConfigDevice], Optional[ConfigDevice]]]:
    """
    配對同一台設備：先看序號（Stack / HA 有一台相同就算，所以改 Hostname、更換成員都配得到），再看 Hostname。
    一對多時依「序號、Hostname、首台序號、檔名」相同的項目多寡決定。
    """
    cand = []
    for i, a in enumerate(old):
        for j, b in enumerate(new):
            serial = bool(set(a.serials) & set(b.serials))
            host = a.host.lower() == b.host.lower() and a.dev_type == b.dev_type
            if serial or host:
                cand.append((-serial, -host, -(a.serials[:1] == b.serials[:1]), -(a.file == b.file), i, j))
    left, right, out = set(range(len(old))), set(range(len(new))), []
    for *_score, i, j in sorted(cand):
        if i in left and j in right:
            left.discard(i)
            right.discard(j)
            out.append((old[i], new[j]))
    return out + [(old[i], None) for i in sorted(left)] + [(None, new[j]) for j in sorted(right)]


def _diff_pair(a: Optional[ConfigDevice], b: Optional[ConfigDevice], red: Redactor) -> Dict:
    """一對設備 → 結果（寫進 HTML 的內容，密碼已換成代號）。"""
    d = b or a
    out = {"host": d.host, "type": d.dev_type, "model": d.model, "serial": "、".join(d.serials), "state": "無法比對", "reason": "",
           "files": [x.file if x else "" for x in (a, b)], "source": [], "notes": [], "sections": [], "full": []}
    for x, side in ((a, "改前"), (b, "改後")):
        if x is None:
            out["reason"] = f"「{side}」資料夾沒有這台的 Log"
            return out
        out["notes"] += [f"{side}：{t}" for t in x.notes + (x.config.notes if x.config else [])]
    missing = [side for x, side in ((a, "改前"), (b, "改後")) if x.config is None]
    if missing:
        out["reason"] = ("判斷不出設備類型" if d.dev_type not in PARSERS else
                         f"{'與'.join(missing)}的 Log 沒有完整設定（{CONFIG_NEED.get(d.dev_type, 'show running-config')}）")
        return out
    if a.host.lower() != b.host.lower():
        out["notes"].append(f"Hostname 不同（改前 {a.host}），依序號配對")
    if a.serials and b.serials and not set(a.serials) & set(b.serials):
        out["notes"].append("序號不同，可能已換機（依 Hostname 配對）")
    elif set(a.serials) != set(b.serials) and a.serials and b.serials:
        out["notes"].append("成員序號有變（依相同的序號配對）")
    if a.config.source != b.config.source:
        out["notes"].append(f"兩邊的設定來源不同（改前 {a.config.source}、改後 {b.config.source}），部分差異可能只是輸出格式不同")
    fgt = d.dev_type == "FortiGate"
    texts = [redact_config(x.config.lines, red, fgt) for x in (a, b)]
    if any(REMOVED_RE.search(ln) for t in texts for ln in t):      # show tech 會把密碼拿掉：不能拿來判斷密碼有沒有改
        texts = [[re.sub(r"\d{1,2} (?=<密碼)", "", re.sub(r"<密碼\d+>", "<密碼>", REMOVED_RE.sub("<密碼>", ln))) for ln in red.sweep(t)]
                 for t in texts]
        out["notes"].append("其中一份設定已把密碼移除（例：show tech），密碼有沒有改無法比對")
    out["sections"], out["full"] = diff_config(*texts, fgt)
    out["source"] = [f"{x.config.source}，原始 {len(x.config.lines)} 行" for x in (a, b)]
    out["state"] = "有改" if out["sections"] else "沒有改"
    return out


def build_config_diff(old: List["FileResult"], new: List["FileResult"]) -> Dict:
    """兩個資料夾的解析結果 → 設定比對結果（可直接轉 JSON）。有改的排前面，其次無法比對。"""
    red = Redactor()
    devices = [_diff_pair(a, b, red) for a, b in pair_configs(config_devices(old), config_devices(new))]
    sections = [s for d in devices for s in d["sections"]]           # 已知的密碼若出現在其他地方，一起換掉
    blocks = [s["rows"] for s in sections] + [d["full"] for d in devices]
    texts = iter(red.sweep([s["title"] for s in sections]
                           + [t for rows in blocks for r in rows for t in ([r] if isinstance(r, str) else r[1:3])]))
    for s in sections:
        s["title"] = next(texts)
    for rows in blocks:
        for i, r in enumerate(rows):
            rows[i] = next(texts) if isinstance(r, str) else [r[0], next(texts), next(texts), r[3]]
    for d in devices:
        signs = Counter(r[0] for s in d["sections"] for r in s["rows"])
        d["counts"] = {"新增": signs["+"], "移除": signs["-"], "修改": signs["~"] + signs[">"]}
        d["attention"] = sum(bool(s["attention"]) for s in d["sections"])
    order = {"有改": 0, "無法比對": 1, "沒有改": 2}
    devices.sort(key=lambda d: (order[d["state"]], -d["attention"], natural_key(d["host"])))
    return {"devices": devices, "stats": {k: sum(d["state"] == k for d in devices) for k in order}}


def config_diff_log_lines(diff: Dict) -> List[str]:
    """執行紀錄：每台一行。"""
    s = diff["stats"]
    out = [f"設定比對：{s['有改']} 台有改、{s['沒有改']} 台沒有改、{s['無法比對']} 台無法比對"]
    for d in diff["devices"]:
        if d["state"] == "有改":
            c = d["counts"]
            labels = list(dict.fromkeys(a for x in d["sections"] for a in x["attention"]))
            out.append(f"  {d['host']}：{len(d['sections'])} 個區塊有改（新增 {c['新增']} 行、移除 {c['移除']} 行、修改 {c['修改']} 行）"
                       + (f"；需注意：{'、'.join(labels)}" if labels else ""))
        elif d["state"] == "無法比對":
            out.append(f"  [WARN] {d['host']}：{d['reason']}")
        out += [f"  [WARN] {d['host']}：{n}" for n in d["notes"] if "沒收完整" in n]
    return out


def analyze_config_diff(old_dir: str, new_dir: str, log: Callable[[str], None] = print,
                        progress: Optional[Callable[[int, int], None]] = None) -> Dict:
    """分析改前 / 改後兩個資料夾並比對設定（GUI / CLI / 網頁版共用）。"""
    counts = [len(list_log_files(d)) for d in (old_dir, new_dir)]
    results = []
    for i, (folder, name) in enumerate(((old_dir, "改前"), (new_dir, "改後"))):
        log(f"── {name} ──")
        base = counts[0] * i
        results.append(analyze_folder(folder, log=log, progress=progress and (lambda n, _t, b=base: progress(b + n, sum(counts))))[2])
    diff = build_config_diff(*results)
    for line in config_diff_log_lines(diff):
        log(line)
    return diff


def default_config_diff_name() -> str:
    return f"設定比對_{datetime.now():%Y%m%d}.html"


def config_diff_html(diff: Dict) -> str:
    """設定比對結果 → 單一 HTML（不連外；密碼已換成代號）。"""
    return fill_page(CONFIGDIFF_HTML, f"設定比對 {datetime.now():%Y-%m-%d}", diff)


def write_config_diff_html(path: str, diff: Dict):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(config_diff_html(diff))


# 設定比對頁面（單一 HTML，不連外）：資料以 JSON 放在 <script type="application/json">
CONFIGDIFF_HTML = r"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="generator" content="Network Analysis Tool __VERSION__">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
  :root { --bg:#f4f6fa; --panel:#ffffff; --ink:#1b2333; --muted:#5d687c; --line:#d2d9e4; --band:#eaeff6; --accent:#2563c9;
          --add:#e0f4e5; --add-ink:#12602f; --del:#fde7e5; --del-ink:#97241b; --mod:#fdf2cf; --mod-ink:#6d4c00;
          --add-mark:#a5dfb6; --del-mark:#f7b8b2; --warn:#8f4a00; --warn-bg:#fdebd3; --here:#0b5cff; color-scheme: light; }
  [data-theme="dark"] { --bg:#10141b; --panel:#1a202a; --ink:#e6e9ef; --muted:#9aa5b8; --line:#364052; --band:#161c26; --accent:#74abff;
          --add:#16321f; --add-ink:#8fe0a8; --del:#3d1e1d; --del-ink:#ffaca4; --mod:#383010; --mod-ink:#f5d876;
          --add-mark:#23643a; --del-mark:#7a322d; --warn:#ffc078; --warn-bg:#3a2a14; --here:#2f8dff; color-scheme: dark; }
  * { box-sizing: border-box; }
  html, body { margin: 0; height: 100%; }
  body { background: var(--bg); color: var(--ink); display: flex; flex-direction: column;
         font: 14px/1.5 "Segoe UI", "Microsoft JhengHei", "PingFang TC", "Noto Sans TC", "Noto Sans CJK TC", system-ui, sans-serif; }
  button { font: inherit; color: inherit; cursor: pointer; }
  header { flex: none; background: var(--panel); border-bottom: 1px solid var(--line); padding: 8px 14px; display: flex; flex-wrap: wrap;
           gap: 6px 14px; align-items: center; }
  header b { font-size: 16px; }
  #stats { color: var(--muted); font-size: 13px; flex: 1 1 200px; }
  header label { display: inline-flex; gap: 6px; align-items: center; font-size: 13px; cursor: pointer; }
  header button { border: 1px solid var(--line); border-radius: 8px; background: none; padding: 4px 11px; font-size: 13px; }
  header button:hover, #side .icon:hover { border-color: var(--accent); color: var(--accent); }
  #pick { font: inherit; font-size: 13px; color: var(--ink); background: var(--bg); border: 1px solid var(--line); border-radius: 8px; padding: 4px 8px; max-width: 320px; }
  .seg { display: inline-flex; border: 1px solid var(--line); border-radius: 8px; overflow: hidden; }
  header .seg button { border: 0; border-radius: 0; }
  header .seg button[aria-pressed="true"] { background: var(--accent); color: var(--panel); }
  [hidden] { display: none !important; }
  main { flex: 1; min-height: 0; display: flex; }
  nav { flex: none; width: 262px; background: var(--panel); border-right: 1px solid var(--line); display: flex; flex-direction: column; }
  .find { display: flex; gap: 6px; padding: 10px 8px 8px 10px; }
  .icon { flex: none; border: 1px solid var(--line); border-radius: 8px; background: none; padding: 0 9px; min-height: 32px; font-weight: 700; letter-spacing: -1px; }
  nav.closed { width: 46px; } nav.closed input, nav.closed #list { display: none; } nav.closed .find { padding: 10px 4px; justify-content: center; }
  nav input { flex: 1; min-width: 0; padding: 6px 10px; border: 1px solid var(--line); border-radius: 8px; background: var(--bg);
              color: var(--ink); font: inherit; font-size: 13px; }
  #list { overflow: auto; padding: 0 6px 10px; flex: 1; }
  .dev { display: block; width: 100%; border: 0; border-radius: 8px; background: none; text-align: left; padding: 7px 9px; }
  .dev:hover { background: var(--band); }
  .dev[aria-current="true"] { background: var(--accent); color: var(--panel); }
  .dev strong { display: block; overflow-wrap: anywhere; line-height: 1.35; }
  .dev span { font-size: 12px; color: var(--muted); }
  .dev[aria-current="true"] span { color: inherit; }
  #view { flex: 1; min-width: 0; overflow: auto; padding: 14px 18px 40px; }
  #view:focus { outline: none; }
  /* 完整設定：兩邊放在同一個捲動區，每一列左右對齊；每 200 列一塊，畫面外的先不排版，上萬行也順 */
  #view.full { padding: 0 0 40px; }
  #view.full .top { padding: 14px 18px 2px; }
  #tools { position: sticky; top: 0; z-index: 2; background: var(--panel); border: solid var(--line); border-width: 1px 0; }
  #tools > div:first-child { background: var(--accent); color: var(--panel); font-weight: 600; display: flex; flex-wrap: wrap; gap: 6px 10px; align-items: center; padding: 6px 18px; font-size: 13px; }
  #tools button { border: 1.5px solid currentColor; border-radius: 8px; background: none; padding: 3px 11px; }
  #tools button:hover { background: var(--panel); color: var(--accent); }
  #place { margin-left: auto; font-variant-numeric: tabular-nums; }
  #tools button:disabled { opacity: .45; pointer-events: none; }
  .cols, .row { display: grid; grid-template-columns: 1fr 1fr; }
  .cols { font-weight: 600; font-size: 12px; color: var(--muted); background: var(--band); }
  .cols span { padding: 3px 18px; } .cols span + span, .row > div + div { border-left: 1px solid var(--line); }
  .chunk { content-visibility: auto; contain-intrinsic-size: auto 3900px; font: 12.5px/1.55 Consolas, "Cascadia Mono", Menlo, "Noto Sans Mono CJK TC", monospace; }
  .row > div { padding: 0 18px; white-space: pre-wrap; overflow-wrap: anywhere; min-height: 1.55em; }
  .row.r-add > div:last-child { background: var(--add); color: var(--add-ink); } .row.r-del > div:first-child { background: var(--del); color: var(--del-ink); }
  .row.r-add > div:first-child, .row.r-del > div:last-child { background: repeating-linear-gradient(135deg, transparent 0 5px, var(--band) 5px 10px); }
  .row.r-mod > div { background: var(--mod); color: var(--mod-ink); }
  .row.r-mod > div:first-child mark { background: var(--del-mark); color: inherit; } .row.r-mod > div:last-child mark { background: var(--add-mark); color: inherit; }
  .row.at > div { box-shadow: inset 0 2px var(--accent), inset 0 -2px var(--accent); }
  /* 右側的位置條：標出有改的地方；藍線是目前畫面的位置，拖曳或點一下可以移動 */
  #map { flex: none; width: 34px; position: relative; background: var(--band); border-left: 1px solid var(--line); cursor: pointer; touch-action: none; }
  #map button { position: absolute; left: 9px; right: 4px; height: 5px; min-height: 5px; padding: 0; border: 0; border-radius: 2px; background: var(--mod-ink); }
  #map button.r-add { background: var(--add-ink); } #map button.r-del { background: var(--del-ink); }
  #here { position: absolute; left: 0; right: 0; height: 4px; margin-top: -2px; z-index: 1; pointer-events: none; background: var(--here); box-shadow: 0 0 0 1px var(--panel); }
  h1 { font-size: 19px; margin: 0; overflow-wrap: anywhere; }
  .meta { color: var(--muted); font-size: 13px; margin: 2px 0 10px; overflow-wrap: anywhere; }
  .note { background: var(--warn-bg); color: var(--warn); border-radius: 8px; padding: 6px 11px; margin: 0 0 8px; font-size: 13px; }
  .empty { border: 1px dashed var(--line); border-radius: 10px; padding: 26px; text-align: center; color: var(--muted); }
  section { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; margin: 0 0 12px; overflow: hidden; }
  section h2 { margin: 0; font-size: 14px; padding: 7px 12px; background: var(--band); display: flex; flex-wrap: wrap; gap: 4px 9px; align-items: center; }
  section h2 code { font: 600 13px/1.5 Consolas, "Cascadia Mono", Menlo, monospace; overflow-wrap: anywhere; }
  .tag { font-size: 12px; font-weight: 600; border-radius: 99px; padding: 1px 9px; }
  .tag.t-add { background: var(--add); color: var(--add-ink); } .tag.t-del { background: var(--del); color: var(--del-ink); }
  .tag.t-mod { background: var(--mod); color: var(--mod-ink); } .tag.t-warn { background: var(--warn-bg); color: var(--warn); }
  table { width: 100%; border-collapse: collapse; table-layout: fixed; font: 12.5px/1.55 Consolas, "Cascadia Mono", Menlo, "Noto Sans Mono CJK TC", monospace; }
  th { font: 600 12px/1.5 "Segoe UI", "Microsoft JhengHei", sans-serif; color: var(--muted); text-align: left; padding: 3px 12px; border-bottom: 1px solid var(--line); }
  td { vertical-align: top; padding: 1px 12px; white-space: pre-wrap; overflow-wrap: anywhere; }
  th + th, td + td { border-left: 1px solid var(--line); }
  .r-add td:last-child { background: var(--add); color: var(--add-ink); } .r-del td:first-child { background: var(--del); color: var(--del-ink); }
  .r-mod td { background: var(--mod); color: var(--mod-ink); }
  .r-same td { color: var(--muted); }
  .r-mod td:first-child mark { background: var(--del-mark); color: inherit; } .r-mod td:last-child mark { background: var(--add-mark); color: inherit; }
  small { display: block; font: 600 12px/1.6 "Segoe UI", "Microsoft JhengHei", sans-serif; }
  .r-same small { display: inline; font-weight: 400; margin-left: 8px; }
  .fold td { padding: 0; } .fold button { width: 100%; border: 0; background: var(--band); color: var(--accent); font-size: 12px; padding: 1px; }
  @media (max-width: 760px) { main { flex-direction: column; } nav, nav.closed { width: auto; max-height: 34vh; border-right: 0; border-bottom: 1px solid var(--line); }
                              #view { padding: 12px 10px 30px; } td, th { padding-left: 6px; padding-right: 6px; } }
  dialog { width: min(560px, calc(100vw - 24px)); max-height: 88vh; border: 1px solid var(--line); border-radius: 12px; background: var(--panel); color: var(--ink); padding: 18px 20px; }
  dialog::backdrop { background: #0009; }
  dialog h2 { font-size: 17px; margin: 0 0 10px; } dialog fieldset { border: 0; padding: 0; margin: 0 0 12px; } dialog legend { font-weight: 600; padding: 0; margin-bottom: 4px; }
  dialog label { display: flex; gap: 8px; align-items: baseline; padding: 3px 0; cursor: pointer; } dialog label small { font-weight: 400; color: var(--muted); }
  #ex-list { border: 1px solid var(--line); border-radius: 8px; max-height: 30vh; overflow: auto; padding: 4px 10px; }
  dialog .bar { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin: 4px 0 6px; } dialog .bar span { flex: 1; color: var(--muted); font-size: 13px; }
  dialog button { border: 1px solid var(--line); border-radius: 8px; background: none; padding: 5px 13px; } dialog button.go { background: var(--accent); border-color: var(--accent); color: var(--panel); font-weight: 700; }
  dialog button:disabled { opacity: .45; }
  #print { display: none; }
  @media print { html, body { height: auto; } nav, #map, #tools button, header label, header button, header select { display: none; } main, #view { display: block; overflow: visible; } }
  @page { size: A4 landscape; margin: 10mm; }
  @media print {                                      /* 匯出 PDF：只印 #print 裡選到的設備 */
    html, body { height: auto; } body { display: block; background: none; } .printing body > *:not(#print) { display: none !important; }
    #print { display: block; } * { print-color-adjust: exact; -webkit-print-color-adjust: exact; }
    #print article + article { break-before: page; } section { break-inside: auto; } section h2, tr { break-inside: avoid; } section h2 { break-after: avoid; }
    table { font-size: 9.5px; } .fold button { color: var(--muted); }
  }
</style>
</head>
<body>
<header><b>__TITLE__</b>
  <select id="pick" aria-label="選擇設備"></select><span id="stats"></span>
  <span class="seg" role="group" aria-label="顯示方式"><button type="button" id="mode-part">只看改變</button><button type="button" id="mode-full">完整設定</button></span>
  <label id="only-box"><input type="checkbox" id="only"> 只看需注意的改變</label>
  <button type="button" id="export">匯出…</button><button type="button" id="theme">深色 / 淺色</button></header>
<main>
  <nav id="side"><div class="find"><input type="search" id="q" placeholder="搜尋設備或設定內容" aria-label="搜尋設備或設定內容"><button type="button" class="icon" id="fold" aria-controls="list"></button></div><div id="list"></div></nav>
  <div id="view" tabindex="0"></div>
  <div id="map" hidden></div>
</main>
<dialog id="ex" aria-labelledby="ex-title"><form method="dialog">
  <h2 id="ex-title">匯出比對結果</h2>
  <fieldset><legend>格式</legend>
    <label><input type="radio" name="fmt" value="xlsx" checked><span>Excel <small>總表＋改變明細，可篩選、加註（建議）</small></span></label>
    <label><input type="radio" name="fmt" value="pdf"><span>PDF <small>左右對照，適合附在報告；在列印視窗選「另存為 PDF」</small></span></label>
    <label><input type="radio" name="fmt" value="html"><span>HTML <small>可以搜尋、展開；用瀏覽器開啟</small></span></label>
    <label id="ex-full"><input type="checkbox"><span>附上完整設定 <small>整份 running-config 都會給出去，預設不附</small></span></label>
  </fieldset>
  <fieldset><legend>設備</legend>
    <div class="bar"><button type="button" data-pick="changed">有改的</button><button type="button" data-pick="all">全選</button><button type="button" data-pick="none">全不選</button><button type="button" data-pick="current">只選目前這台</button><span id="ex-count"></span></div>
    <div id="ex-list"></div>
  </fieldset>
  <div class="bar"><span id="ex-note">密碼都是代號；內容仍有 IP、VLAN 與設備名稱。</span><button type="submit">取消</button><button type="button" class="go" id="ex-go">匯出</button></div>
</form></dialog>
<div id="print"></div>
<script type="application/json" id="data">__DATA__</script>
<script>
"use strict";
(() => {
  const $ = (id) => document.getElementById(id);
  const DATA = JSON.parse($("data").textContent);
  const BLANK = document.documentElement.cloneNode(true);              // 還沒畫上內容的頁面：匯出 HTML 時換掉資料再存
  BLANK.querySelector("#data").textContent = "";
  const CONTEXT = 3;                                  // 有改的行前後各留幾行沒改的
  const TAG = { "+": ["t-add", "新增"], "-": ["t-del", "移除"], "~": ["t-mod", "修改"] };
  const ROW = { "+": "r-add", "-": "r-del", "~": "r-mod", ">": "r-mod", "=": "r-same", "…": "r-same" };
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
  const same = (r) => r[0] === "=" || r[0] === "…";
  const indent = (r) => { const t = r[2] || r[1]; return t.length - t.trimStart().length; };
  let current = 0, full = false, spots = [], spotRows = [], spot = -1;     // 完整設定裡每一處改變：第一列的元素、列號、目前是第幾處

  // 記住收合與顯示方式（有些環境不能存，不影響使用）
  const store = { get: (k) => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* 不能存就算了 */ } } };

  const root = document.documentElement;
  if (matchMedia("(prefers-color-scheme: dark)").matches) root.dataset.theme = "dark";
  $("theme").addEventListener("click", () => { root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark"; });

  // 修改的行：標出不同的字。VLAN 這類逗號清單逐項比對，其他從前後相同的地方往中間夾
  function marked(text, other, tag) {
    const td = el(tag), a = text.split(/(\s+|,)/), b = other.split(/(\s+|,)/);
    let s = 0, e = 0;
    while (s < a.length && s < b.length && a[s] === b[s]) s++;
    while (e < a.length - s && e < b.length - s && a[a.length - 1 - e] === b[b.length - 1 - e]) e++;
    const mid = a.slice(s, a.length - e), have = new Set(b);
    td.append(a.slice(0, s).join(""));
    if (mid.filter((x) => x === ",").length > 1) {
      let same = "";
      for (const x of mid) {
        if (x === "," || have.has(x)) { same += x; continue; }
        td.append(same, el("mark", "", x));
        same = "";
      }
      td.append(same);
    } else td.append(el("mark", "", mid.join("")));
    td.append(a.slice(a.length - e).join(""));
    return td;
  }
  function line(r, tag = "tr", cell = "td") {
    const [sign, a, b, note] = r;
    const tr = el(tag, tag === "tr" ? ROW[sign] : `row ${ROW[sign]}`);
    if (sign === "~") tr.append(marked(a, b, cell), marked(b, a, cell));
    else tr.append(el(cell, "", a), el(cell, "", b));
    if (note) tr.lastChild.append(el("small", "", note));
    return tr;
  }
  // 沒改的行太長就收起來；有改的行的上層（縮排較少的行）一定保留，看得出是在哪個區塊
  function visible(rows) {
    const keep = new Set();
    rows.forEach((r, i) => {
      if (same(r)) return;
      for (let k = i - CONTEXT; k <= i + CONTEXT; k++) keep.add(k);
      let depth = indent(r);
      for (let k = i - 1; k >= 0 && depth > 0; k--) if (indent(rows[k]) < depth) { depth = indent(rows[k]); keep.add(k); }
    });
    return keep;
  }
  function table(rows) {
    const t = el("table"), body = el("tbody"), head = el("tr"), keep = visible(rows);
    head.append(el("th", "", "改前"), el("th", "", "改後"));
    for (let i = 0; i < rows.length; i++) {
      let j = i;
      while (j < rows.length && !keep.has(j)) j++;
      if (j - i > 1) {
        const hidden = rows.slice(i, j), tr = el("tr", "fold"), td = el("td"), b = el("button", "", `顯示中間 ${hidden.length} 行沒有改的設定`);
        td.colSpan = 2; b.type = "button"; td.append(b); tr.append(td); body.append(tr);
        b.addEventListener("click", () => tr.replaceWith(...hidden.map((r) => line(r))));
        i = j - 1;
      } else body.append(line(rows[i]));
    }
    t.append(el("thead"), body);
    t.tHead.append(head);
    return t;
  }
  function card(s) {
    const box = el("section"), h = el("h2");
    h.append(el("code", "", s.title), el("span", `tag ${TAG[s.state][0]}`, TAG[s.state][1]), ...s.attention.map((a) => el("span", "tag t-warn", `需注意：${a}`)));
    box.append(h, table(s.rows));
    return box;
  }

  const words = () => $("q").value.trim().toLowerCase();
  const hitSection = (s, q) => s.title.toLowerCase().includes(q) || s.rows.some((r) => !same(r) && (r[1] + "\n" + r[2]).toLowerCase().includes(q));
  const hitDevice = (d, q) => [d.host, d.model, d.serial, ...d.files].join("\n").toLowerCase().includes(q);
  function shown(d) {
    const q = words();
    return d.sections.filter((s) => (!$("only").checked || s.attention.length) && (!q || hitDevice(d, q) || hitSection(s, q)));
  }
  // 完整設定：整份 running-config 左右對齊。相同的行資料裡只存文字，有改的行存 [符號, 改前, 改後, 說明]
  function fullView(d) {
    const chunks = [], marks = [];
    let box, last = "=";
    d.full.forEach((r, i) => {
      if (i % 200 === 0) chunks.push(box = el("div", "chunk"));
      const row = line(typeof r === "string" ? ["=", r, r, ""] : r, "div", "div");
      const sign = typeof r === "string" ? "=" : r[0];
      if (sign !== "=" && last === "=") { spots.push(row); marks.push([i, ROW[sign]]); }      // 連在一起的改變算一處
      last = sign;
      box.append(row);
    });
    const tools = el("div"), bar = el("div"), cols = el("div", "cols"), count = el("span"), prev = el("button", "", "← 上一處"), next = el("button", "", "下一處 →"), place = el("span");
    tools.id = "tools"; count.id = "count"; place.id = "place"; prev.type = next.type = "button";
    prev.disabled = next.disabled = !spots.length;
    prev.addEventListener("click", () => jump(-1)); next.addEventListener("click", () => jump(1));
    bar.append(prev, next, count, place);
    cols.append(el("span", "", `改前（${d.source[0]}）`), el("span", "", `改後（${d.source[1]}）`));
    tools.append(bar, cols);
    const here = el("div");
    here.id = "here";
    spotRows = marks.map(([i]) => i);
    $("map").replaceChildren(here, ...marks.map(([i, cls], n) => {
      const b = el("button", cls);
      b.type = "button"; b.style.top = `${i / d.full.length * 99}%`; b.title = `第 ${n + 1} 處改變`;
      b.setAttribute("aria-label", b.title);
      b.addEventListener("click", (e) => { if (!e.detail) moveTo(n); });     // 鍵盤按的；滑鼠在 pointerdown 處理
      return b;
    }));
    return [tools, ...chunks];
  }
  function countText() {
    $("count").textContent = spots.length ? `${spots.length} 處有改` + (spot >= 0 ? `，目前第 ${spot + 1} 處` : "") + "（鍵盤 ← 上一處 / → 下一處）" : "設定沒有改";
  }
  function moveTo(n) {
    if (spots[spot]) spots[spot].classList.remove("at");
    spot = n;
    spots[n].classList.add("at");
    spots[n].scrollIntoView({ block: "center" });
    spots[n].scrollIntoView({ block: "center" });           // 畫面外的列高度是估計值，排版後再對一次才準
    countText();
  }
  // 目前畫面看到第幾列到第幾列（畫面外的列高度是估計值，所以用實際的列去找，不用捲動比例換算）
  function seen() {
    const view = $("view").getBoundingClientRect(), tools = $("tools").getBoundingClientRect();
    const find = (list, y) => {                              // 第一個下緣超過 y 的元素
      let lo = 0, hi = list.length - 1;
      while (lo < hi) { const m = (lo + hi) >> 1; if (list[m].getBoundingClientRect().bottom > y) hi = m; else lo = m + 1; }
      return lo;
    };
    const chunks = $("view").querySelectorAll(".chunk"), at = (y) => { const c = find(chunks, y); return c * 200 + find(chunks[c].children, y); };
    return [at(Math.min(tools.bottom, view.bottom) + 1), at(view.bottom - 1)];
  }
  function showPlace() {
    const d = DATA.devices[current];
    if ($("map").hidden || !d.full.length) return;
    const [from, to] = seen(), n = d.full.length;
    $("here").hidden = to - from + 1 >= n;                  // 整份都在畫面裡：不用標位置
    $("here").style.top = `${(from + to + 1) / 2 / n * 100}%`;
    $("place").textContent = `目前位置 ${Math.round((to + 1) / n * 100)}%（第 ${from + 1}–${to + 1} 列，共 ${n} 列）`;
  }
  let waiting = false;
  function placeSoon() {
    if (waiting) return;
    waiting = true;
    requestAnimationFrame(() => { waiting = false; showPlace(); });
  }
  $("view").addEventListener("scroll", placeSoon, { passive: true });
  addEventListener("resize", placeSoon);
  // 位置條：點一下或拖曳就移到那個位置；點到標記就跳到那一處改變
  function dragMap(e) {
    const box = $("map").getBoundingClientRect(), rows = DATA.devices[current].full.length;
    const i = Math.min(rows - 1, Math.max(0, Math.floor((e.clientY - box.top) / box.height * rows)));
    const row = $("view").querySelectorAll(".chunk")[Math.floor(i / 200)].children[i % 200];
    row.scrollIntoView({ block: "center" });
    row.scrollIntoView({ block: "center" });
  }
  let press = null;                                          // 按下的位置；移動超過 4px 才算拖曳，按標記時手抖不會跑掉
  $("map").addEventListener("pointerdown", (e) => {
    if (e.button) return;
    e.preventDefault();
    press = e.clientY;
    $("map").setPointerCapture(e.pointerId);
    // 標記只有 5px 高：點在附近 6px 內都算，標記擠在一起時取最近的
    const near = [...$("map").querySelectorAll("button")].map((b, n) => { const r = b.getBoundingClientRect(); return [Math.abs(e.clientY - (r.top + r.bottom) / 2), n]; }).sort((p, q) => p[0] - q[0])[0];
    if (near && near[0] <= 6) moveTo(near[1]); else dragMap(e);
  });
  $("map").addEventListener("pointermove", (e) => {
    if (press === null || (press !== true && Math.abs(e.clientY - press) <= 4)) return;
    press = true;
    dragMap(e);
  });
  for (const t of ["pointerup", "pointercancel"]) $("map").addEventListener(t, () => { press = null; });
  // 上一處 / 下一處：自己捲到別的地方之後，從目前看到的位置往前 / 往後找
  function jump(step) {
    if (!spots.length) return;
    const [from, to] = seen(), n = spots.length;
    if (spot >= 0 && spotRows[spot] >= from && spotRows[spot] <= to) { moveTo((spot + step + n) % n); return; }
    const i = step > 0 ? spotRows.findIndex((r) => r >= from) : spotRows.filter((r) => r <= to).length - 1;
    moveTo(i >= 0 ? i : step > 0 ? 0 : n - 1);
  }

  function show() {
    const d = DATA.devices[current], view = $("view");
    const whole = full && d && d.full.length > 0;
    spots = []; spotRows = []; spot = -1;          // 無法比對的設備沒有內容可跳：不能留著上一台的
    view.classList.toggle("full", Boolean(whole));
    $("map").hidden = !whole;
    $("only-box").hidden = full;
    if (!d) { view.replaceChildren(el("p", "empty", "兩個資料夾都沒有可以比對的設備")); return; }
    const c = d.counts, top = el("div", "top");
    top.append(el("h1", "", d.host),
      el("p", "meta", [d.type, d.model, d.serial, `改前：${d.files[0] || "—"}`, `改後：${d.files[1] || "—"}`].filter(Boolean).join("｜")),
      ...d.notes.map((n) => el("p", "note", n)));
    view.replaceChildren(top);
    if (d.state === "無法比對") view.append(el("p", "empty", `無法比對：${d.reason}`));
    else if (whole) {
      view.append(...fullView(d));
      countText();
    } else if (d.state === "沒有改") view.append(el("p", "empty", "設定沒有改"));
    else {
      const list = shown(d);
      top.append(el("p", "meta", `${d.sections.length} 個區塊有改：新增 ${c["新增"]} 行、移除 ${c["移除"]} 行、修改 ${c["修改"]} 行` +
        (list.length < d.sections.length ? `（目前顯示 ${list.length} 個區塊）` : "")));
      view.append(...list.map(card));
      if (!list.length) view.append(el("p", "empty", "沒有符合目前篩選條件的區塊"));
    }
    view.scrollTop = 0;
    showPlace();
  }
  const info = (d) => d.state === "有改" ? `${d.sections.length} 個區塊有改` + (d.attention ? `，${d.attention} 個需注意` : "") : d.state;
  function choose(i) { current = i; render(); }
  function render() {
    const q = words();
    $("list").replaceChildren(...DATA.devices.map((d, i) => {
      if (q && !hitDevice(d, q) && !d.sections.some((s) => hitSection(s, q))) return "";
      const b = el("button", "dev");
      b.type = "button";
      b.setAttribute("aria-current", String(i === current));
      b.append(el("strong", "", d.host), el("span", "", info(d)));
      b.addEventListener("click", () => choose(i));
      return b;
    }));
    $("pick").value = String(current);
    $("mode-part").setAttribute("aria-pressed", String(!full));
    $("mode-full").setAttribute("aria-pressed", String(full));
    show();
  }
  function setSide(open) {
    $("side").classList.toggle("closed", !open);
    $("fold").textContent = open ? "<<" : ">>";
    $("fold").title = open ? "收合清單" : "展開清單";
    $("fold").setAttribute("aria-label", $("fold").title);
    $("fold").setAttribute("aria-expanded", String(open));
    placeSoon();
  }
  function setMode(whole) { full = whole; render(); }
  $("pick").append(...DATA.devices.map((d, i) => { const o = el("option", "", `${d.host}（${info(d)}）`); o.value = String(i); return o; }));
  $("pick").hidden = !DATA.devices.length;
  $("pick").addEventListener("change", (e) => choose(Number(e.target.value)));
  $("fold").addEventListener("click", () => {
    const open = $("side").classList.contains("closed");
    setSide(open);
    store.set("cfgdiff-side", open ? "1" : "0");
  });
  // 只在使用者按下時才存：開啟頁面時不寫入，才不會蓋掉上次的選擇
  $("mode-part").addEventListener("click", () => { setMode(false); store.set("cfgdiff-full", "0"); });
  $("mode-full").addEventListener("click", () => { setMode(true); store.set("cfgdiff-full", "1"); });
  document.addEventListener("keydown", (e) => {
    // 剛用上方選單換設備時游標還在選單上：左右鍵一樣是跳到下一處，上下鍵才是換設備
    const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (!step || !full || $("ex").open || e.ctrlKey || e.metaKey || e.altKey || e.shiftKey || e.target.tagName === "INPUT") return;
    e.preventDefault();
    jump(step);
  });

  // ── 匯出：選設備、選格式 ─────────────────────────────────────────────────────
  const KIND = { "+": "新增", "-": "移除", "~": "修改", ">": "順序改變" };
  const NOTE = "密碼、SNMP community 與金鑰以代號表示（例：<密碼1>）；同一個代號代表同一組密碼。";
  const picked = () => [...$("ex-list").querySelectorAll("input:checked")].map((x) => DATA.devices[Number(x.value)]);
  const format = () => $("ex").querySelector("[name=fmt]:checked").value;
  function exportState() {
    const n = picked().length;
    $("ex-count").textContent = `已選 ${n} 台`;
    $("ex-go").disabled = !n;
    $("ex-full").hidden = format() !== "html";
  }
  function pick(which) {
    for (const x of $("ex-list").querySelectorAll("input")) {
      const i = Number(x.value);
      x.checked = which === "all" || (which === "changed" && DATA.devices[i].state === "有改") || (which === "current" && i === current);
    }
    exportState();
  }
  $("ex-list").append(...DATA.devices.map((d, i) => {
    const l = el("label"), x = el("input"), t = el("span", "", d.host + " ");
    x.type = "checkbox"; x.value = String(i);
    t.append(el("small", "", info(d)));
    l.append(x, t);
    return l;
  }));
  $("ex").addEventListener("change", exportState);
  for (const b of $("ex").querySelectorAll("[data-pick]")) b.addEventListener("click", () => pick(b.dataset.pick));
  $("export").addEventListener("click", () => { pick(DATA.stats["有改"] ? "changed" : "all"); $("ex").showModal(); });
  $("ex-go").addEventListener("click", () => {
    const list = picked(), kind = format();
    $("ex").close();
    if (kind === "xlsx") save(workbook(list), "xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet");
    else if (kind === "html") save([pageOf(list, $("ex-full").querySelector("input").checked)], "html", "text/html;charset=utf-8");
    else printOut(list);
  });
  function save(parts, ext, type) {
    const a = el("a"), url = URL.createObjectURL(new Blob(parts, { type }));
    a.href = url;
    a.download = `${document.title.replace(/ /g, "_").replace(/-/g, "")}.${ext}`;
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  }
  function pageOf(list, whole) {
    const stats = Object.fromEntries(Object.keys(DATA.stats).map((k) => [k, list.filter((d) => d.state === k).length]));
    const devices = whole ? list : list.map((d) => ({ ...d, full: [] }));
    const copy = BLANK.cloneNode(true);
    copy.querySelector("#data").textContent = JSON.stringify({ devices, stats }).replace(/<\//g, "<\\/");
    return "<!DOCTYPE html>\n" + copy.outerHTML;
  }
  function printOut(list) {
    const theme = root.dataset.theme;
    root.dataset.theme = "light";
    root.classList.add("printing");
    $("print").replaceChildren(...list.map((d) => {
      const box = el("article"), c = d.counts;
      box.append(el("h1", "", d.host), el("p", "meta", [d.type, d.model, d.serial, document.title].filter(Boolean).join("｜")), ...d.notes.map((n) => el("p", "note", n)),
        el("p", "meta", d.state === "有改" ? `${d.sections.length} 個區塊有改：新增 ${c["新增"]} 行、移除 ${c["移除"]} 行、修改 ${c["修改"]} 行。${NOTE}` : d.state === "沒有改" ? "設定沒有改" : `無法比對：${d.reason}`),
        ...d.sections.map(card));
      for (const b of box.querySelectorAll(".fold button")) b.textContent = b.textContent.replace("顯示中間", "中間");
      return box;
    }));
    addEventListener("afterprint", () => { $("print").replaceChildren(); root.classList.remove("printing"); root.dataset.theme = theme || "light"; }, { once: true });
    setTimeout(() => print(), 50);                            // 等畫面更新再開列印視窗
  }

  // Excel：總表、改變明細、說明。自己組 xlsx（zip 不壓縮），不需要網路與其他套件
  function workbook(list) {
    const H = 1, TEXT = 2, CODE = 3, ADD = 4, DEL = 5, MOD = 6, STATE = { "有改": MOD, "沒有改": ADD, "無法比對": TEXT };
    const labels = (d) => [...new Set(d.sections.flatMap((s) => s.attention))].join("、");
    const total = [["設備", "型號", "序號", "結果", "有改的區塊", "新增行數", "移除行數", "修改行數", "需注意的類別", "備註"].map((t) => [t, H]),
      ...list.map((d) => [[d.host, TEXT], [d.model, TEXT], [d.serial, TEXT], [d.state, STATE[d.state]], [d.sections.length, TEXT], [d.counts["新增"], TEXT], [d.counts["移除"], TEXT],
        [d.counts["修改"], TEXT], [labels(d), TEXT], [[d.reason, ...d.notes].filter(Boolean).join("\n"), TEXT]])];
    const detail = [["設備", "設定區塊", "類型", "改前", "改後", "說明", "需注意"].map((t) => [t, H])];
    for (const d of list) for (const s of d.sections) {
      const rows = s.rows.filter((r) => !same(r));
      for (let i = 0; i < rows.length; i++) {
        const [sign] = rows[i], a = [rows[i][1]], b = [rows[i][2]];
        // 連續新增 / 移除的行放在同一格；一格最多 25 行（Excel 的列高上限約 27 行）
        while ((sign === "+" || sign === "-") && rows[i + 1] && rows[i + 1][0] === sign && a.length < 25) { i++; a.push(rows[i][1]); b.push(rows[i][2]); }
        detail.push([[d.host, TEXT], [s.title, CODE], [KIND[sign], { "+": ADD, "-": DEL }[sign] || MOD], [sign === "+" ? "" : a.join("\n"), CODE], [sign === "-" ? "" : b.join("\n"), CODE],
          [rows[i][3], TEXT], [s.attention.join("、"), TEXT]]);
      }
    }
    const about = [[[document.title, H]], [[`共 ${list.length} 台設備。`, TEXT]], [["「改變明細」只列有改的設定；沒有列出的設定與改前相同。", TEXT]], [[NOTE, TEXT]]];
    const sheets = [["總表", total, [24, 20, 26, 11, 12, 10, 10, 10, 34, 46]], ["改變明細", detail, [22, 32, 10, 52, 52, 30, 24]], ["說明", about, [90]]];
    const x = (t) => String(t).replace(/[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]/g, "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
    const col = (i) => String.fromCharCode(65 + i);
    const cell = ([v, style], r, c) => typeof v === "number" ? `<c r="${col(c)}${r}" s="${style}"><v>${v}</v></c>`
      : `<c r="${col(c)}${r}" s="${style}" t="inlineStr"><is><t xml:space="preserve">${x(v.length > 32000 ? v.slice(0, 32000) + "…" : v)}</t></is></c>`;
    const HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n', MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main", REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships";
    const sheet = ([, rows, widths], i) => `${HEAD}<worksheet xmlns="${MAIN}"><sheetPr>${i < 2 ? '<pageSetUpPr fitToPage="1"/>' : ""}</sheetPr><sheetViews><sheetView workbookViewId="0"${i ? "" : ' tabSelected="1"'}>`
      + `${i < 2 ? '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>' : ""}</sheetView></sheetViews><cols>${widths.map((w, c) => `<col min="${c + 1}" max="${c + 1}" width="${w}" customWidth="1"/>`).join("")}</cols>`
      + `<sheetData>${rows.map((row, r) => `<row r="${r + 1}">${row.map((v, c) => cell(v, r + 1, c)).join("")}</row>`).join("")}</sheetData>`
      + `${i < 2 ? `<autoFilter ref="A1:${col(widths.length - 1)}${rows.length}"/><pageMargins left="0.4" right="0.4" top="0.5" bottom="0.5" header="0.3" footer="0.3"/><pageSetup paperSize="9" orientation="landscape" fitToHeight="0"/>` : ""}</worksheet>`;
    const fill = (rgb) => `<fill><patternFill patternType="solid"><fgColor rgb="FF${rgb}"/><bgColor indexed="64"/></patternFill></fill>`;
    const xf = (font, bg) => `<xf numFmtId="0" fontId="${font}" fillId="${bg}" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>`;
    const side = (n) => `<${n} style="thin"><color rgb="FFBFC7D5"/></${n}>`;
    const styles = `${HEAD}<styleSheet xmlns="${MAIN}"><fonts count="3"><font><sz val="11"/><name val="Microsoft JhengHei"/></font><font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Microsoft JhengHei"/></font><font><sz val="10"/><name val="Consolas"/></font></fonts>`
      + `<fills count="6"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>${fill("2F75B5")}${fill("C6EFCE")}${fill("FFC7CE")}${fill("FFEB9C")}</fills>`
      + `<borders count="2"><border><left/><right/><top/><bottom/><diagonal/></border><border>${["left", "right", "top", "bottom"].map(side).join("")}<diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>`
      + `<cellXfs count="7"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>${xf(1, 2)}${xf(0, 0)}${xf(2, 0)}${xf(0, 3)}${xf(0, 4)}${xf(0, 5)}</cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>`;
    const each = (f) => sheets.map((_s, i) => f(i + 1)).join("");
    return zip([
      ["[Content_Types].xml", `${HEAD}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>${each((i) => `<Override PartName="/xl/worksheets/sheet${i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>`)}</Types>`],
      ["_rels/.rels", `${HEAD}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="${REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>`],
      ["xl/workbook.xml", `${HEAD}<workbook xmlns="${MAIN}" xmlns:r="${REL}"><sheets>${sheets.map(([n], i) => `<sheet name="${n}" sheetId="${i + 1}" r:id="rId${i + 1}"/>`).join("")}</sheets><definedNames>${sheets.slice(0, 2).map(([n, rows, w], i) => `<definedName name="_xlnm._FilterDatabase" localSheetId="${i}" hidden="1">'${n}'!$A$1:$${col(w.length - 1)}$${rows.length}</definedName>`).join("")}</definedNames></workbook>`],
      ["xl/_rels/workbook.xml.rels", `${HEAD}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">${each((i) => `<Relationship Id="rId${i}" Type="${REL}/worksheet" Target="worksheets/sheet${i}.xml"/>`)}<Relationship Id="rId9" Type="${REL}/styles" Target="styles.xml"/></Relationships>`],
      ["xl/styles.xml", styles], ...sheets.map((s, i) => [`xl/worksheets/sheet${i + 1}.xml`, sheet(s, i)])]);
  }
  function zip(files) {
    const table = Array.from({ length: 256 }, (_x, n) => { for (let k = 0; k < 8; k++) n = n & 1 ? 0xEDB88320 ^ (n >>> 1) : n >>> 1; return n >>> 0; });
    const crc = (d) => { let c = 0xFFFFFFFF; for (const v of d) c = table[(c ^ v) & 255] ^ (c >>> 8); return (c ^ 0xFFFFFFFF) >>> 0; };
    const bytes = (...items) => {                             // [位元組數, 值] → 小端序
      const out = new Uint8Array(items.reduce((n, [size]) => n + size, 0));
      let at = 0;
      for (const [size, v] of items) for (let k = 0; k < size; k++) out[at++] = Math.floor(v / 256 ** k) & 255;
      return out;
    };
    const parts = [], central = [], enc = new TextEncoder();
    let offset = 0;
    for (const [name, text] of files) {
      const n = enc.encode(name), d = enc.encode(text);
      const info = [[2, 20], [2, 0x800], [2, 0], [2, 0], [2, 0x5A21], [4, crc(d)], [4, d.length], [4, d.length], [2, n.length], [2, 0]];
      parts.push(bytes([4, 0x04034B50], ...info), n, d);
      central.push(bytes([4, 0x02014B50], [2, 20], ...info, [2, 0], [2, 0], [2, 0], [4, 0], [4, offset]), n);
      offset += 30 + n.length + d.length;
    }
    const size = central.reduce((s, c) => s + c.length, 0);
    return [...parts, ...central, bytes([4, 0x06054B50], [2, 0], [2, 0], [2, files.length], [2, files.length], [4, size], [4, offset], [2, 0])];
  }

  const s = DATA.stats;
  $("stats").textContent = `${s["有改"]} 台有改、${s["沒有改"]} 台沒有改、${s["無法比對"]} 台無法比對`;
  $("q").addEventListener("input", render);
  $("only").addEventListener("change", render);
  setSide(store.get("cfgdiff-side") !== "0" && innerWidth > 760);
  const hasFull = DATA.devices.some((d) => d.full.length);             // 匯出時沒附完整設定，就只有「只看改變」
  document.querySelector(".seg").hidden = !hasFull;
  setMode(hasFull && store.get("cfgdiff-full") === "1");
})();
</script>
</body>
</html>
"""


# ==============================================================================
# 16. GUI（Tkinter）
# ==============================================================================

class CiscoParserApp:
    """
    操作流程：
      分析 Log    ：選擇資料夾 → 產生分析報表（背景執行緒解析）→ 選擇儲存路徑 → 輸出 Excel
      介面健康檢查：同上，輸出介面健康檢查報表
      拓樸解析    ：同上，輸出 HTML 並用瀏覽器開啟
      維護設備比對：選擇上季 / 本季報表 → 產生比對報表（背景執行緒比對）→ 選擇儲存路徑 → 輸出 Excel
      設定比對    ：選擇改前 / 改後 Log 資料夾 → 比對 running-config → 輸出 HTML 並用瀏覽器開啟

    執行緒模型：
      背景執行緒只做「解析」與「寫檔」，所有 Tk 呼叫（文字框、進度條、對話框）
      一律經由 _ui_queue 交給主執行緒的輪詢器處理。Tkinter 不是 thread-safe，
      在背景執行緒直接呼叫 filedialog / messagebox 會有機率卡死或閃退。
    """

    THEMES: Dict[str, Dict[str, str]] = {
        "light": {
            "root_bg": "#F0F2F5", "toolbar_bg": "#FFFFFF", "sep_color": "#DDE0E6",
            "body_bg": "#F0F2F5", "entry_bg": "#FFFFFF", "entry_fg": "#1A1A1A",
            "entry_border": "#C8CDD5", "text_bg": "#FFFFFF", "text_fg": "#1A1A1A",
            "text_border": "#C8CDD5", "label_fg": "#333333", "btn_folder_bg": "#EAEDF1",
            "btn_folder_fg": "#333333", "btn_run_bg": "#2F75B5", "btn_run_fg": "#FFFFFF",
            "btn_run_active": "#1A5FA0", "progress_trough": "#DDE0E6", "progress_fill": "#2F75B5",
            "toggle_track_off": "#C8CDD5", "toggle_track_on": "#2F75B5", "toggle_thumb": "#FFFFFF",
        },
        "dark": {
            "root_bg": "#1A1B2E", "toolbar_bg": "#252639", "sep_color": "#35364D",
            "body_bg": "#1A1B2E", "entry_bg": "#2E2F45", "entry_fg": "#D8D9E8",
            "entry_border": "#3E3F58", "text_bg": "#21223A", "text_fg": "#C4C5D6",
            "text_border": "#3E3F58", "label_fg": "#C4C5D6", "btn_folder_bg": "#35364D",
            "btn_folder_fg": "#C4C5D6", "btn_run_bg": "#2F75B5", "btn_run_fg": "#FFFFFF",
            "btn_run_active": "#1A5FA0", "progress_trough": "#2E2F45", "progress_fill": "#2F75B5",
            "toggle_track_off": "#555570", "toggle_track_on": "#2F75B5", "toggle_thumb": "#FFFFFF",
        },
    }
    FONT_ZH, FONT_MONO, FONT_SYM = "Microsoft JhengHei", "Consolas", "Arial"

    def __init__(self, root: "tk.Tk"):
        self.root = root
        self.root.title("Network Analysis Tool")
        self.root.resizable(True, True)

        # ── 依螢幕解析度等比例縮放視窗（基準 1920 × 1200）────────────────────
        scale = min(root.winfo_screenwidth() / 1920, root.winfo_screenheight() / 1200)
        self.root.geometry(f"{max(int(905 * scale), 480)}x{max(int(600 * scale), 380)}")
        self.root.minsize(max(int(480 * scale), 380), max(int(400 * scale), 260))

        self.selected_path = tk.StringVar()
        self.old_report = tk.StringVar()
        self.new_report = tk.StringVar()
        self.old_folder = tk.StringVar()                  # 設定比對：改前 / 改後的 Log 資料夾
        self.new_folder = tk.StringVar()
        self.mode = "analyze"                             # analyze / compare / health / topology / configdiff
        self.health: Optional[HealthResult] = None
        self.topology: Optional[Dict] = None
        self.config_diff: Optional[Dict] = None
        self.with_health = tk.BooleanVar(value=True)       # 分析 Log 時同時產出介面健康檢查報表
        self._parsed: Optional[Tuple] = None              # (資料夾簽章, results, devices, aps)：同一批檔案只解析一次
        self._job_folder, self._job_with_health = "", False   # start_process 在主執行緒記下（背景執行緒不讀 Tk 變數）
        self.compare_result: Optional[CompareResult] = None
        self.devices: List[Dict] = []
        self.aps: List[Dict] = []
        self._is_dark = False
        self._btn_enabled = True
        self._btn_hover = False
        self._resize_job = None
        self._ui_queue: queue.Queue = queue.Queue()      # 背景執行緒 → 主執行緒

        try:                                              # 應用程式圖示（找不到就略過）
            self.root.iconbitmap(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                              "icon_ironman.ico"))
        except Exception:
            pass

        self._setup_ui()
        self._apply_theme()
        self.root.after(100, self._poll_ui_queue)

    # ── UI 建立 ───────────────────────────────────────────────────────────────
    def _setup_ui(self):
        # 頂部工具列：選單圖示 + 標題 + Dark 切換
        self.toolbar = tk.Frame(self.root, height=48)
        self.toolbar.pack(fill="x", side="top")
        self.toolbar.pack_propagate(False)
        self.lbl_menu = tk.Label(self.toolbar, text="≡", font=(self.FONT_SYM, 16),
                                 padx=12, pady=10, cursor="hand2")
        self.lbl_menu.pack(side="left")
        self.lbl_title = tk.Label(self.toolbar, text=f"Network Analysis Tool by TING  {APP_VERSION}",
                                  font=(self.FONT_SYM, 12, "bold"), padx=4)
        self.lbl_title.pack(side="left")

        self.toggle_outer = tk.Frame(self.toolbar)
        self.toggle_outer.pack(side="right", padx=14)
        self.lbl_dark = tk.Label(self.toggle_outer, text="Dark", font=(self.FONT_SYM, 10), padx=6)
        self.lbl_dark.pack(side="left")
        self.toggle_canvas = tk.Canvas(self.toggle_outer, width=46, height=24, bd=0,
                                       highlightthickness=0, cursor="hand2")
        self.toggle_canvas.pack(side="left", pady=12)
        self.toggle_canvas.bind("<Button-1>", lambda _e: self._toggle_theme())

        self.sep_top = tk.Frame(self.root, height=1)
        self.sep_top.pack(fill="x")

        # 功能切換標籤
        self.mode_outer = tk.Frame(self.root)
        self.mode_outer.pack(fill="x", padx=14, pady=(10, 0))
        self.mode_frame = tk.Frame(self.mode_outer, padx=1, pady=1)
        self.mode_frame.pack(side="left")
        self.mode_tabs: Dict[str, "tk.Label"] = {}
        for i, (mode, text) in enumerate((("analyze", "分析 Log"), ("compare", "維護設備比對"),
                                                ("health", "介面健康檢查"), ("topology", "拓樸解析"),
                                                ("configdiff", "設定比對"))):
            lbl = tk.Label(self.mode_frame, text=text, font=(self.FONT_ZH, 10), padx=16, pady=4,
                           cursor="hand2")
            lbl.grid(row=0, column=i, padx=(1 if i else 0, 0))
            lbl.bind("<Button-1>", lambda _e, m=mode: self.set_mode(m))
            self.mode_tabs[mode] = lbl

        # 資料夾選擇列
        self.folder_frame = tk.Frame(self.root, pady=10)
        self.folder_frame.pack(fill="x", padx=14)
        self.lbl_folder = tk.Label(self.folder_frame, text="選擇資料夾", font=(self.FONT_ZH, 10),
                                   width=8, anchor="w")
        self.lbl_folder.pack(side="left", padx=(0, 8))
        self.entry_border_frame = tk.Frame(self.folder_frame, bd=1, relief="flat")
        self.entry_border_frame.pack(side="left", fill="x", expand=True)
        self.entry_path = tk.Entry(self.entry_border_frame, textvariable=self.selected_path,
                                   state="readonly", font=(self.FONT_MONO, 10), relief="flat", bd=4)
        self.entry_path.pack(fill="x", expand=True)
        self.btn_folder_border = tk.Frame(self.folder_frame, padx=1, pady=1)
        self.btn_folder_border.pack(side="left", padx=(6, 0))
        self.btn_folder = tk.Button(self.btn_folder_border, text="🗁", font=(self.FONT_SYM, 13),
                                    relief="flat", bd=0, cursor="hand2", padx=8, pady=2,
                                    command=self.select_folder)
        self.btn_folder.pack()

        # 分析 Log 的選項：同時產出介面健康檢查報表（共用同一次解析，存在維護報表旁邊）
        self.opt_frame = tk.Frame(self.root)
        self.opt_frame.pack(fill="x", padx=14)
        self.chk_health = tk.Checkbutton(self.opt_frame, text="同時產出介面健康檢查報表（共用同一次解析，存在維護報表旁邊）",
                                         variable=self.with_health, font=(self.FONT_ZH, 9), anchor="w",
                                         relief="flat", bd=0, highlightthickness=0, cursor="hand2")
        self.chk_health.pack(side="left", padx=(96, 0))

        # 維護設備比對：上季 / 本季報表（切換到比對模式時取代資料夾列）
        # 維護報表或介面健康檢查報表皆可，依報表內容自動判斷比對方式（compare_any）
        self.compare_frame = tk.Frame(self.root, pady=4)
        self.compare_rows = [
            self._make_path_row(self.compare_frame, "上季報表", self.old_report,
                                lambda: self.select_report(self.old_report, "選擇上季報表（維護報表或介面健康檢查報表）")),
            self._make_path_row(self.compare_frame, "本季報表", self.new_report,
                                lambda: self.select_report(self.new_report, "選擇本季報表（維護報表或介面健康檢查報表）")),
        ]

        # 設定比對：改前 / 改後的 Log 資料夾
        self.config_frame = tk.Frame(self.root, pady=4)
        self.config_rows = [
            self._make_path_row(self.config_frame, "改前 Log", self.old_folder,
                                lambda: self.select_folder(self.old_folder, "選擇改前的 Log 資料夾")),
            self._make_path_row(self.config_frame, "改後 Log", self.new_folder,
                                lambda: self.select_folder(self.new_folder, "選擇改後的 Log 資料夾")),
        ]

        # 佈局順序：先把固定高度元件鎖在底部，Log 文字框最後 pack 取剩餘空間
        self.btn_frame = tk.Frame(self.root, height=70)
        self.btn_frame.pack(fill="x", side="bottom")
        self.btn_frame.pack_propagate(False)
        self.btn_canvas = tk.Canvas(self.btn_frame, width=220, height=46, bd=0,
                                    highlightthickness=0, cursor="hand2")
        self.btn_canvas.place(relx=0.5, rely=0.5, anchor="center")
        self.btn_canvas.bind("<Button-1>", lambda _e: self._on_run_btn_click())
        self.btn_canvas.bind("<Enter>", lambda _e: self._on_run_btn_hover(True))
        self.btn_canvas.bind("<Leave>", lambda _e: self._on_run_btn_hover(False))
        self.btn_frame.bind("<Configure>", self._on_btn_frame_resize)

        self.sep_bot = tk.Frame(self.root, height=1)
        self.sep_bot.pack(fill="x", side="bottom")

        self.prog_frame = tk.Frame(self.root)
        self.prog_frame.pack(fill="x", padx=14, pady=(0, 4), side="bottom")
        self.pb_style = ttk.Style()
        self.pb_style.layout("Flat.Horizontal.TProgressbar", [
            ("Horizontal.Progressbar.trough", {
                "children": [("Horizontal.Progressbar.pbar", {"side": "left", "sticky": "ns"})],
                "sticky": "nswe"})
        ])
        self.progress = ttk.Progressbar(self.prog_frame, orient="horizontal", mode="determinate",
                                        style="Flat.Horizontal.TProgressbar")
        self.progress.pack(fill="x")

        self.log_border_frame = tk.Frame(self.root, bd=1, relief="flat")
        self.log_border_frame.pack(fill="both", expand=True, padx=14, pady=(0, 4))
        self.txt_log = tk.Text(self.log_border_frame, font=(self.FONT_MONO, 9), relief="flat",
                               bd=6, wrap="word")
        self.txt_log.pack(fill="both", expand=True)

    def _make_path_row(self, parent, text: str, var: "tk.StringVar", command) -> Dict[str, object]:
        """標籤 + 唯讀路徑框 + 🗁 按鈕（維護設備比對、設定比對的兩列）。"""
        row = tk.Frame(parent, pady=6)
        row.pack(fill="x", padx=14)
        lbl = tk.Label(row, text=text, font=(self.FONT_ZH, 10), width=8, anchor="w")
        lbl.pack(side="left", padx=(0, 8))
        border = tk.Frame(row, bd=1, relief="flat")
        border.pack(side="left", fill="x", expand=True)
        entry = tk.Entry(border, textvariable=var, state="readonly", font=(self.FONT_MONO, 10),
                         relief="flat", bd=4)
        entry.pack(fill="x", expand=True)
        btn_border = tk.Frame(row, padx=1, pady=1)
        btn_border.pack(side="left", padx=(6, 0))
        btn = tk.Button(btn_border, text="🗁", font=(self.FONT_SYM, 13), relief="flat", bd=0,
                        cursor="hand2", padx=8, pady=2, command=command)
        btn.pack()
        return {"row": row, "label": lbl, "border": border, "entry": entry,
                "btn_border": btn_border, "btn": btn}

    def set_mode(self, mode: str):
        """切換功能；執行中不切換。維護設備比對、設定比對要選兩個來源，其他三種共用同一個 Log 資料夾欄位。"""
        if mode == self.mode or not self._btn_enabled:
            return
        self.mode = mode
        for frame in (self.folder_frame, self.compare_frame, self.config_frame, self.opt_frame):
            frame.pack_forget()
        if mode in ("compare", "configdiff"):
            frame = self.compare_frame if mode == "compare" else self.config_frame
            frame.pack(fill="x", before=self.log_border_frame)
        else:
            self.folder_frame.pack(fill="x", padx=14, before=self.log_border_frame)
        if mode == "analyze":
            self.opt_frame.pack(fill="x", padx=14, before=self.log_border_frame)
        self.progress.configure(value=0)
        self._apply_theme()

    # ── 主題 / 按鈕繪製 ───────────────────────────────────────────────────────
    def _theme(self) -> Dict[str, str]:
        return self.THEMES["dark" if self._is_dark else "light"]

    def _draw_toggle(self):
        """圓角 Toggle：左右半圓 + 中間矩形 + 白色拇指。"""
        t, c = self._theme(), self.toggle_canvas
        c.delete("all")
        w, h = 46, 24
        r = h // 2
        col = t["toggle_track_on"] if self._is_dark else t["toggle_track_off"]
        tx = w - r - 2 if self._is_dark else r + 2
        c.create_oval(0, 0, h, h, fill=col, outline="")
        c.create_oval(w - h, 0, w, h, fill=col, outline="")
        c.create_rectangle(r, 0, w - r, h, fill=col, outline="")
        c.create_oval(tx - r + 3, 3, tx + r - 3, h - 3, fill=t["toggle_thumb"], outline="")

    def _on_btn_frame_resize(self, event):
        """視窗寬度改變時節流（30ms）重繪按鈕。"""
        if self._resize_job:
            self.root.after_cancel(self._resize_job)
        self._resize_job = self.root.after(30, lambda: self._do_btn_resize(event.width))

    def _do_btn_resize(self, frame_width: int):
        self.btn_canvas.config(width=min(max(frame_width - 60, 180), 360))
        self._draw_run_btn(hover=self._btn_hover)

    def _draw_run_btn(self, hover: bool = False):
        """圓角矩形「產生分析報表 / 產生比對報表」按鈕（四角弧 + 兩個填充矩形）。"""
        c, t = self.btn_canvas, self._theme()
        c.delete("all")
        w, h, r = int(c.cget("width")), 46, 12
        if not self._btn_enabled:
            bg = "#888899" if self._is_dark else "#AABBD0"
        else:
            bg = t["btn_run_active"] if hover else t["btn_run_bg"]
        for x0, y0, start in ((0, 0, 90), (w - 2 * r, 0, 0), (0, h - 2 * r, 180), (w - 2 * r, h - 2 * r, 270)):
            c.create_arc(x0, y0, x0 + 2 * r, y0 + 2 * r, start=start, extent=90, fill=bg, outline="")
        c.create_rectangle(r, 0, w - r, h, fill=bg, outline="")
        c.create_rectangle(0, r, w, h - r, fill=bg, outline="")
        label = {"compare": "產生比對報表", "health": "產生健康檢查報表", "topology": "產生拓樸圖",
                 "configdiff": "產生設定比對"}.get(self.mode, "產生分析報表")
        c.create_text(w // 2, h // 2, text=label,
                      fill=t["btn_run_fg"],
                      font=(self.FONT_ZH, 11, "bold"))

    def _on_run_btn_click(self):
        if self._btn_enabled:
            self.start_process()

    def _on_run_btn_hover(self, entering: bool):
        self._btn_hover = entering
        self._draw_run_btn(hover=entering)

    def _set_run_btn_state(self, enabled: bool):
        self._btn_enabled = enabled
        self.btn_canvas.config(cursor="hand2" if enabled else "watch")
        self._draw_run_btn(hover=False)

    def _toggle_theme(self):
        self._is_dark = not self._is_dark
        self._apply_theme()

    def _apply_theme(self):
        t = self._theme()
        for w in (self.root, self.folder_frame, self.prog_frame, self.btn_frame, self.btn_canvas,
                  self.mode_outer, self.compare_frame, self.config_frame, self.opt_frame):
            w.config(bg=t["body_bg"] if w is not self.root else t["root_bg"])
        self.chk_health.config(bg=t["body_bg"], fg=t["label_fg"], activebackground=t["body_bg"],
                               activeforeground=t["label_fg"], selectcolor=t["entry_bg"])
        self.mode_frame.config(bg=t["entry_border"])
        for mode, lbl in self.mode_tabs.items():
            on = mode == self.mode
            lbl.config(bg=t["btn_run_bg"] if on else t["entry_bg"],
                       fg=t["btn_run_fg"] if on else t["label_fg"])
        for r in self.compare_rows + self.config_rows:
            r["row"].config(bg=t["body_bg"])
            r["label"].config(bg=t["body_bg"], fg=t["label_fg"])
            r["border"].config(bg=t["entry_border"])
            r["entry"].config(bg=t["entry_bg"], fg=t["entry_fg"], readonlybackground=t["entry_bg"],
                              disabledbackground=t["entry_bg"], insertbackground=t["entry_fg"])
            r["btn_border"].config(bg=t["btn_folder_bg"] if self._is_dark else t["entry_border"])
            r["btn"].config(bg=t["btn_folder_bg"], fg=t["btn_folder_fg"],
                            activebackground=t["btn_run_bg"], activeforeground=t["btn_run_fg"])
        for w in (self.toolbar, self.toggle_outer, self.toggle_canvas):
            w.config(bg=t["toolbar_bg"])
        for w in (self.sep_top, self.sep_bot):
            w.config(bg=t["sep_color"])
        for w in (self.lbl_menu, self.lbl_title, self.lbl_dark):
            w.config(bg=t["toolbar_bg"], fg=t["label_fg"])
        self.lbl_folder.config(bg=t["body_bg"], fg=t["label_fg"])
        self.log_border_frame.config(bg=t["text_border"])
        self.entry_border_frame.config(bg=t["entry_border"])
        self.entry_path.config(bg=t["entry_bg"], fg=t["entry_fg"], readonlybackground=t["entry_bg"],
                               disabledbackground=t["entry_bg"], insertbackground=t["entry_fg"])
        # 淺色：資料夾按鈕外框顯示邊框色；深色：外框與按鈕同色
        self.btn_folder_border.config(bg=t["btn_folder_bg"] if self._is_dark else t["entry_border"])
        self.btn_folder.config(bg=t["btn_folder_bg"], fg=t["btn_folder_fg"],
                               activebackground=t["btn_run_bg"], activeforeground=t["btn_run_fg"])
        self.txt_log.config(bg=t["text_bg"], fg=t["text_fg"], insertbackground=t["text_fg"])
        self.pb_style.configure("Flat.Horizontal.TProgressbar", troughcolor=t["progress_trough"],
                                background=t["progress_fill"], borderwidth=0, thickness=6)
        self._draw_toggle()
        self._draw_run_btn(hover=self._btn_hover)

    # ── 背景執行緒 → 主執行緒 的訊息處理 ─────────────────────────────────────
    def log(self, msg: str):
        """任何執行緒皆可呼叫：訊息放入佇列，由主執行緒每 100ms 批次寫入。"""
        self._ui_queue.put(("log", msg))

    def _poll_ui_queue(self):
        """
        主執行緒每 100ms 處理一次背景執行緒送來的訊息。
        存檔對話框開著時會停在 handler 裡，所以先把目前的 Log 寫上畫面再開；
        handler 出錯也一定要排下一次並恢復按鈕，否則視窗會永遠停在執行中。
        """
        handlers = {"analyzed": self._on_analyzed, "compared": self._on_compared, "health": self._on_health,
                    "topology": self._on_topology, "configdiff": self._on_config_diff, "saved": self._on_saved}
        lines: List[str] = []
        try:
            while True:
                kind, value = self._ui_queue.get_nowait()
                if kind == "log":
                    lines.append(value)
                elif kind == "progress":
                    self.progress.configure(value=value)
                else:
                    self._show_log(lines)
                    handlers[kind](value)
        except queue.Empty:
            pass
        except Exception as e:
            lines.append(f"[ERR] {type(e).__name__}: {e}")
            self._set_run_btn_state(True)
        finally:
            self._show_log(lines)
            self.root.after(100, self._poll_ui_queue)

    def _show_log(self, lines: List[str]):
        """把累積的訊息寫進 Log 文字框並清空。"""
        if lines:
            self.txt_log.insert(tk.END, "\n".join(lines) + "\n")
            self.txt_log.see(tk.END)
            self.root.update_idletasks()
            lines.clear()

    # ── 主流程 ───────────────────────────────────────────────────────────────
    def select_folder(self, var: Optional["tk.StringVar"] = None, title: str = "選擇 Log 資料夾"):
        path = filedialog.askdirectory(title=title)
        if path:
            (var or self.selected_path).set(path)

    def select_report(self, var: "tk.StringVar", title: str):
        path = filedialog.askopenfilename(title=title, filetypes=[("Excel", "*.xlsx")])
        if path:
            var.set(path)

    def start_process(self):
        """按下執行：依目前的功能啟動對應的背景執行緒。"""
        if self.mode == "compare":
            self.start_compare()
            return
        if self.mode == "configdiff":
            self.start_config_diff()
            return
        if not self.selected_path.get():
            messagebox.showwarning("警告", "請選擇資料夾")
            return
        self._set_run_btn_state(False)
        self.progress.configure(value=0)
        # Tk 變數只在主執行緒讀取：背景執行緒用這裡記下的值（tkinter 不保證跨執行緒安全）
        self._job_folder, self._job_with_health = self.selected_path.get(), bool(self.with_health.get())
        target = {"health": self._health_worker, "topology": self._topology_worker}.get(self.mode, self._analyze_worker)
        threading.Thread(target=target, daemon=True).start()

    def _parse(self) -> List[FileResult]:
        """背景執行緒：解析資料夾；同一個資料夾、檔案沒變（檔名 / 大小 / 修改時間）時沿用上次結果。"""
        folder = self._job_folder
        sig = folder_signature(folder)
        if self._parsed and self._parsed[0] == sig:
            self.log(f"沿用上次解析結果（{len(sig[1])} 個檔案沒有變動，不重新解析）")
            self._ui_queue.put(("progress", 100))
            _sig, results, self.devices, self.aps = self._parsed
            return results
        self.devices, self.aps, results = analyze_folder(
            folder, log=self.log, progress=lambda i, n: self._ui_queue.put(("progress", i / n * 100)))
        self._parsed = (sig, results, self.devices, self.aps)
        return results

    def _analyze_worker(self):
        """背景執行緒：解析整個資料夾（不碰任何 Tk 物件）；勾選時一併判斷介面健康。"""
        t0 = time.perf_counter()
        self.health = None
        try:
            results = self._parse()
            self.log(f"解析完成：{len(self.devices)} 台設備、{len(self.aps)} 台 AP，"
                     f"耗時 {time.perf_counter() - t0:.2f} 秒")
        except Exception as e:
            self.devices, self.aps = [], []
            self.log(f"[ERR] {e}")
            self._ui_queue.put(("analyzed", e))
            return
        if self._job_with_health:
            try:
                self.health = build_health(results)
                for line in health_log_lines(self.health):
                    self.log(line)
            except Exception as e:                               # 維護報表照常輸出
                self.health = None
                self.log(f"[ERR] 介面健康檢查失敗，只輸出維護報表：{type(e).__name__}: {e}")
        self._ui_queue.put(("analyzed", None))

    def _on_analyzed(self, error: Optional[Exception]):
        """主執行緒：詢問儲存路徑，再交由背景執行緒寫檔。"""
        if error or (not self.devices and not self.aps):
            messagebox.showwarning("警告", f"無可分析資料{('：' + str(error)) if error else ''}")
            self._set_run_btn_state(True)
            return
        path = filedialog.asksaveasfilename(initialfile=default_report_name(), defaultextension=".xlsx",
                                            filetypes=[("Excel", "*.xlsx")])
        if not path:
            self._set_run_btn_state(True)
            return

        hr = self.health

        def _save():
            try:
                write_excel(path, self.devices, self.aps)
            except Exception as e:
                self._ui_queue.put(("saved", e))
                return
            self.log(f"已儲存：{path}")
            if hr and hr.devices:                                # 同時產出：存在維護報表旁邊，不再問一次
                health_path = unique_path(os.path.join(os.path.dirname(path), default_health_name()))
                try:
                    write_health_excel(health_path, hr)
                except Exception as e:                           # 維護報表已存好：訊息要講清楚是哪一份沒存到
                    self._ui_queue.put(("saved", PartialSaveError(
                        f"維護報表已儲存：{path}\n\n介面健康檢查報表無法寫入：{health_path}\n{e}")))
                    return
                self.log(f"已儲存：{health_path}")
            self._ui_queue.put(("saved", None))
        threading.Thread(target=_save, daemon=True).start()

    # ── 介面健康檢查────────────────────────────────────────────────────
    def _health_worker(self):
        """背景執行緒：分析資料夾並判斷介面（不碰任何 Tk 物件）。"""
        t0 = time.perf_counter()
        try:
            self.health = build_health(self._parse())
            for line in health_log_lines(self.health):
                self.log(line)
            self.log(f"介面健康檢查完成，耗時 {time.perf_counter() - t0:.2f} 秒")
            self._ui_queue.put(("health", None))
        except Exception as e:
            self.health = None
            self.log(f"[ERR] {e}")
            self._ui_queue.put(("health", e))

    def _on_health(self, error: Optional[Exception]):
        """主執行緒：詢問儲存路徑，再交由背景執行緒寫檔。"""
        if error or not self.health or not self.health.devices:
            messagebox.showwarning("警告", f"無可分析資料{('：' + str(error)) if error else ''}")
            self._set_run_btn_state(True)
            return
        path = filedialog.asksaveasfilename(initialfile=default_health_name(),
                                            initialdir=self.selected_path.get(), defaultextension=".xlsx",
                                            filetypes=[("Excel", "*.xlsx")])
        if not path:
            self._set_run_btn_state(True)
            return
        hr = self.health

        def _save():
            try:
                write_health_excel(path, hr)
                self.log(f"已儲存：{path}")
                self._ui_queue.put(("saved", None))
            except Exception as e:
                self._ui_queue.put(("saved", e))
        threading.Thread(target=_save, daemon=True).start()

    # ── 拓樸解析────────────────────────────────────────────────────────
    def _topology_worker(self):
        """背景執行緒：解析資料夾並建立拓樸（不碰任何 Tk 物件）。"""
        t0 = time.perf_counter()
        try:
            self.topology = build_topology(self._parse())
            for line in topology_log_lines(self.topology):
                self.log(line)
            self.log(f"拓樸解析完成，耗時 {time.perf_counter() - t0:.2f} 秒")
            self._ui_queue.put(("topology", None))
        except Exception as e:
            self.topology = None
            self.log(f"[ERR] {e}")
            self._ui_queue.put(("topology", e))

    def _on_topology(self, error: Optional[Exception]):
        """主執行緒：存成 HTML 並用預設瀏覽器開啟。"""
        if error or not self.topology or not self.topology["nodes"]:
            messagebox.showwarning("警告", f"沒有可畫的設備{('：' + str(error)) if error else ''}")
            self._set_run_btn_state(True)
            return
        path = filedialog.asksaveasfilename(initialfile=default_topology_name(),
                                            initialdir=self.selected_path.get(), defaultextension=".html",
                                            filetypes=[("HTML", "*.html")])
        if not path:
            self._set_run_btn_state(True)
            return
        self._save_and_open(lambda: write_topology_html(path, self.topology), path)

    def _save_and_open(self, write: Callable[[], None], path: str):
        """主執行緒：存成 HTML 後用預設瀏覽器開啟（拓樸解析、設定比對共用）。"""
        try:
            write()
            self.log(f"已儲存：{path}")
            import webbrowser                                # 只在 GUI 用到
            webbrowser.open(pathlib.Path(os.path.abspath(path)).as_uri())   # 中文 / 空白路徑也正確編碼
            self._ui_queue.put(("saved", None))
        except Exception as e:
            self._ui_queue.put(("saved", e))

    # ── 設定比對 ──────────────────────────────────────────────────────────────
    def start_config_diff(self):
        old, new = self.old_folder.get(), self.new_folder.get()
        if not old or not new:
            messagebox.showwarning("警告", "請選擇改前與改後的 Log 資料夾")
            return
        if os.path.abspath(old) == os.path.abspath(new):
            messagebox.showwarning("警告", "改前與改後選到同一個資料夾")
            return
        self._set_run_btn_state(False)
        self.progress.configure(value=0)
        threading.Thread(target=self._config_diff_worker, args=(old, new), daemon=True).start()

    def _config_diff_worker(self, old: str, new: str):
        """背景執行緒：解析兩個資料夾並比對設定（不碰任何 Tk 物件）。"""
        t0 = time.perf_counter()
        try:
            self.config_diff = analyze_config_diff(
                old, new, log=self.log, progress=lambda i, n: self._ui_queue.put(("progress", i / n * 100)))
            self.log(f"設定比對完成，耗時 {time.perf_counter() - t0:.2f} 秒")
            self._ui_queue.put(("configdiff", None))
        except Exception as e:
            self.config_diff = None
            self.log(f"[ERR] {e}")
            self._ui_queue.put(("configdiff", e))

    def _on_config_diff(self, error: Optional[Exception]):
        """主執行緒：存成 HTML 並用預設瀏覽器開啟。"""
        if error or not self.config_diff or not self.config_diff["devices"]:
            messagebox.showwarning("警告", f"沒有可比對的設備{('：' + str(error)) if error else ''}")
            self._set_run_btn_state(True)
            return
        path = filedialog.asksaveasfilename(initialfile=default_config_diff_name(), initialdir=self.new_folder.get(),
                                            defaultextension=".html", filetypes=[("HTML", "*.html")])
        if not path:
            self._set_run_btn_state(True)
            return
        self._save_and_open(lambda: write_config_diff_html(path, self.config_diff), path)

    # ── 維護設備比對 ──────────────────────────────────────────────────────────
    def start_compare(self):
        old, new = self.old_report.get(), self.new_report.get()
        if not old or not new:
            messagebox.showwarning("警告", "請選擇上季與本季的報表（維護報表或介面健康檢查報表）")
            return
        if os.path.abspath(old) == os.path.abspath(new):
            messagebox.showwarning("警告", "上季與本季選到同一份報表")
            return
        self._set_run_btn_state(False)
        self.progress.configure(value=0)
        threading.Thread(target=self._compare_worker, args=(old, new), daemon=True).start()

    def _compare_worker(self, old: str, new: str):
        """背景執行緒：讀取兩份報表並比對（不碰任何 Tk 物件）。"""
        t0 = time.perf_counter()
        try:
            self.compare_result = compare_any(old, new)
            self._ui_queue.put(("progress", 100))
            for line in self.compare_result.log_lines():
                self.log(line)
            self.log(f"比對完成，耗時 {time.perf_counter() - t0:.2f} 秒")
            self._ui_queue.put(("compared", None))
        except Exception as e:
            self.compare_result = None
            self.log(f"[ERR] {e}")
            self._ui_queue.put(("compared", e))

    def _on_compared(self, error: Optional[Exception]):
        """主執行緒：詢問比對報表儲存路徑，再交由背景執行緒寫檔。"""
        if error or self.compare_result is None:
            messagebox.showerror("錯誤", f"比對失敗：{error}")
            self._set_run_btn_state(True)
            return
        new = self.new_report.get()
        path = filedialog.asksaveasfilename(initialfile=self.compare_result.default_name(),
                                            initialdir=os.path.dirname(new), defaultextension=".xlsx",
                                            filetypes=[("Excel", "*.xlsx")])
        if not path:
            self._set_run_btn_state(True)
            return
        result = self.compare_result

        def _save():
            try:
                result.write(path)
                self.log(f"已儲存：{path}")
                self._ui_queue.put(("saved", None))
            except Exception as e:
                self._ui_queue.put(("saved", e))
        threading.Thread(target=_save, daemon=True).start()

    def _on_saved(self, error: Optional[Exception]):
        """主執行緒：寫檔結束，顯示結果並恢復按鈕。"""
        if isinstance(error, PartialSaveError):
            messagebox.showwarning("部分完成", str(error))
        elif error:
            messagebox.showerror("錯誤", f"儲存失敗: {error}")
        else:
            done = {"compare": "比對報表已儲存", "health": "介面健康檢查報表已儲存",
                    "topology": "拓樸圖已儲存，並已用瀏覽器開啟",
                    "configdiff": "設定比對已儲存，並已用瀏覽器開啟"}.get(self.mode, "報表已儲存")
            if self.mode == "analyze" and self.health and self.health.devices:
                done = "維護報表與介面健康檢查報表已儲存"
            messagebox.showinfo("成功", done)
        self._set_run_btn_state(True)


# ==============================================================================
# 17. 程式進入點：無參數 → GUI；帶資料夾參數 → CLI 批次模式
# ==============================================================================

def run_compare_cli(old_path: str, new_path: str, out: Optional[str] = None) -> str:
    """CLI 比對（維護報表 / 介面健康檢查報表自動判斷）：印出摘要並輸出比對報表，回傳輸出路徑。"""
    try:
        result = compare_any(old_path, new_path)
    except CompareError as e:
        sys.exit(f"[ERR] {e}")
    out = out or os.path.join(os.path.dirname(os.path.abspath(new_path)), result.default_name())
    result.write(out)
    print("\n".join(result.log_lines()))
    print(f"已輸出：{out}")
    return out


def run_config_diff_cli(old_dir: str, new_dir: str, out: Optional[str] = None) -> str:
    """CLI 設定比對：印出每台的結果並輸出 HTML（預設放在改後資料夾），回傳輸出路徑。"""
    out = out or os.path.join(new_dir, default_config_diff_name())
    write_config_diff_html(out, analyze_config_diff(old_dir, new_dir))
    print(f"已輸出：{out}")
    return out


def safe_console():
    """命令提示字元顯示不出來的字（例：中文版 cp950 沒有的符號、英文版 Windows 的中文）改印「?」，不要因此當掉。"""
    for stream in (sys.stdout, sys.stderr):              # pythonw / 無黑視窗的 exe 沒有主控台，兩者都是 None
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")


def main(argv: Optional[List[str]] = None):
    """指令列進入點：沒有參數開 GUI，有參數走 CLI。"""
    safe_console()
    ap = argparse.ArgumentParser(
        description=f"Cisco / Aruba / FortiGate Log 分析工具 {APP_VERSION}",
        epilog="維護設備比對：--compare 上季.xlsx 本季.xlsx [-o 比對.xlsx]；"
               "分析後順便比對：<Log資料夾> -o 本季.xlsx --compare-with 上季.xlsx；"
               "介面健康檢查：<Log資料夾> --health [-o 介面健康檢查.xlsx]；"
               "拓樸圖：<Log資料夾> --topology [-o 拓樸圖.html]；三份一起：<Log資料夾> --all；"
               "設定比對：--config-diff 改前資料夾 改後資料夾 [-o 設定比對.html]")
    ap.add_argument("folder", nargs="?", help="Log 資料夾（省略則開啟 GUI）")
    ap.add_argument("-o", "--output", help="輸出 Excel 路徑（預設存在 Log 資料夾內）")
    ap.add_argument("--compare", nargs=2, metavar=("上季.xlsx", "本季.xlsx"),
                    help="比對兩份本工具產出的報表：維護報表 → 維護設備比對；介面健康檢查報表 → 計數器增量比對")
    ap.add_argument("--config-diff", nargs=2, metavar=("改前資料夾", "改後資料夾"),
                    help="設定比對：列出兩個 Log 資料夾裡，每台設備的 running-config 改了什麼（輸出 HTML）")
    ap.add_argument("--compare-with", metavar="上季.xlsx",
                    help="分析 Log 資料夾後，再與這份上季報表比對")
    ap.add_argument("--health", action="store_true",
                    help="介面健康檢查：輸出介面健康檢查報表（-o 指定此報表路徑）")
    ap.add_argument("--topology", action="store_true",
                    help="拓樸解析：依 CDP / LLDP 鄰居輸出拓樸圖 HTML（-o 指定此檔路徑）")
    ap.add_argument("--all", action="store_true",
                    help="解析一次，同時輸出維護報表、介面健康檢查報表與拓樸圖（-o 指定維護報表路徑，其餘放同一資料夾）")
    args = ap.parse_args(argv)
    if args.config_diff and (args.folder or args.compare or args.compare_with or args.health or args.topology or args.all):
        ap.error("--config-diff 不能與其他功能同時使用")
    if args.folder is None and not args.compare and not args.config_diff:
        if args.compare_with or args.health or args.topology or args.all or args.output:
            ap.error("--compare-with / --health / --topology / --all / -o 需要搭配 Log 資料夾")
        if tk is None:
            sys.exit(f"此環境沒有 tkinter，請改用 CLI：python {os.path.basename(__file__)} <Log資料夾>")
        root = tk.Tk()
        CiscoParserApp(root)
        root.mainloop()
        return
    for folder in [args.folder] + (args.config_diff or []):
        if folder is not None and not os.path.isdir(folder):
            ap.error(f"找不到 Log 資料夾：{folder}")
    try:
        _run_cli(ap, args)
    except OSError as e:                                # 輸出資料夾不存在、檔案被 Excel 開著（PermissionError）…
        sys.exit(f"[ERR] 無法讀寫檔案：{e}")


def _run_cli(ap: argparse.ArgumentParser, args: argparse.Namespace):
    """CLI 各模式：--config-diff / --compare / --all / --topology / --health / 預設只輸出維護報表。"""
    if args.config_diff:
        run_config_diff_cli(*args.config_diff, out=args.output)
        return
    if args.compare:
        if args.folder or args.compare_with:
            ap.error("--compare 不能與 Log 資料夾或 --compare-with 同時使用")
        run_compare_cli(*args.compare, out=args.output)
        return
    if args.compare_with and not args.folder:
        ap.error("--compare-with 需要搭配 Log 資料夾")
    if sum((args.health, args.topology, args.all)) > 1:
        ap.error("--health / --topology / --all 只能選一個")
    if args.all:
        if not args.folder:
            ap.error("--all 需要搭配 Log 資料夾")
        t0 = time.perf_counter()
        devices, aps, results = analyze_folder(args.folder)
        out = args.output or os.path.join(args.folder, default_report_name())
        write_excel(out, devices, aps)
        base = os.path.dirname(os.path.abspath(out))
        health_name, topo_name = default_health_name(), default_topology_name()      # 檔名含時間：只取一次
        hr = build_health(results)
        for line in health_log_lines(hr):
            print(line)
        write_health_excel(os.path.join(base, health_name), hr)
        topo = build_topology(results)
        for line in topology_log_lines(topo):
            print(line)
        write_topology_html(os.path.join(base, topo_name), topo)
        print(f"完成：{len(devices)} 台設備 → {out}、{health_name}、{topo_name}"
              f"（{time.perf_counter() - t0:.2f} 秒）")
        if args.compare_with:
            run_compare_cli(args.compare_with, out)
        return
    if args.topology:
        if not args.folder or args.compare_with:
            ap.error("--topology 需要搭配 Log 資料夾，且不能與 --compare-with 同時使用")
        t0 = time.perf_counter()
        topo = analyze_topology(args.folder)
        out = args.output or os.path.join(args.folder, default_topology_name())
        write_topology_html(out, topo)
        print(f"完成：{topo['stats']['managed']} 台設備、{topo['stats']['links']} 條連線 → {out}"
              f"（{time.perf_counter() - t0:.2f} 秒）")
        return
    if args.health:
        if not args.folder or args.compare_with:
            ap.error("--health 需要搭配 Log 資料夾，且不能與 --compare-with 同時使用")
        t0 = time.perf_counter()
        hr = analyze_health(args.folder)
        out = args.output or os.path.join(args.folder, default_health_name())
        write_health_excel(out, hr)
        print(f"完成：{len(hr.devices)} 台設備 → {out}（{time.perf_counter() - t0:.2f} 秒）")
        return

    if args.folder:
        t0 = time.perf_counter()
        devices, aps, _ = analyze_folder(args.folder)
        out = args.output or os.path.join(args.folder, default_report_name())
        write_excel(out, devices, aps)
        print(f"完成：{len(devices)} 台設備、{len(aps)} 台 AP → {out}（{time.perf_counter() - t0:.2f} 秒）")
        if args.compare_with:
            run_compare_cli(args.compare_with, out)


if __name__ == "__main__":
    main()
