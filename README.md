# 🌐 Network Log Analysis Tool

> 自動解析 Cisco / Aruba / FortiGate 設備 Log，一鍵產生 Excel 維護報告；比對上季與本季的報告，找出新增、移除、換機與異動的設備；依各家官方文件檢查每個介面的健康狀態，並把 show logging 與介面、對端設備交叉分析；依 CDP / LLDP 鄰居畫出網路拓樸圖

![Python](https://img.shields.io/badge/Python-3.8%2B-blue?logo=python)
![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20Web-lightgrey)
![Version](https://img.shields.io/badge/Version-V41-green)

---

## 教學影片

https://github.com/user-attachments/assets/afb66218-aeb1-47cf-84a2-ea84b831f628

▶ **[看完整影片（2 分鐘，中文旁白 + 字幕）](https://tingchen0329.github.io/Log_Analysis_Tool/tutorial.html)**，可以直接跳到想看的段落；公司網路打不開時，也可以[下載影片檔](https://github.com/tingchen0329/Log_Analysis_Tool/raw/main/web/tutorial/tutorial.mp4)（9.5 MB）。

| 步驟 | 做什麼 |
|---|---|
| 1. 準備 Log | 每台設備收一份 Log（[要收哪些指令](#log-收集指令)），存成 `.log` 或 `.txt`，放在同一個資料夾 |
| 2. 放入 Log | 打開[網頁版](https://tingchen0329.github.io/Log_Analysis_Tool/)，等上方顯示「就緒」，把整個資料夾拖進去（Log 不會上傳） |
| 3. 分析 Log | 按「開始分析」→「下載 Excel 報表」 |
| 4. 介面健康檢查 | 切到「介面健康檢查」，有問題的設備排在最上面，點開看原因與處理建議 |
| 5. 拓樸解析 | 切到「拓樸解析」→「開始解析」；點設備看連線與兩端 port，拖曳後可按「復原」 |
| 6. 與上季比對 | 切到「維護設備比對」，放入上季與本季的 Excel →「開始比對」 |

[設定比對](#設定比對)是 V36 新增的功能，影片裡沒有介紹。

影片中的設備名稱、IP 與序號都是虛構的示範資料。旁白是合成語音，用 [ZipVoice](https://github.com/k2-fsa/ZipVoice) 與 [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) 產生（Apache-2.0；模型的訓練資料限非商用，影片請不要用在商業宣傳）。

---

## 目錄

- [三種使用方式](#三種使用方式)
  - [方式一：下載 exe，離線使用](#方式一下載-exe離線使用)
  - [方式二：下載 Python 原始碼，離線使用](#方式二下載-python-原始碼離線使用)
  - [方式三：網頁版](#方式三網頁版)
- [支援設備](#支援設備)
- [輸出報表](#輸出報表)
- [維護設備比對](#維護設備比對)
- [介面健康檢查](#介面健康檢查)
- [Log 事件（show logging 交叉分析）](#log-事件show-logging-交叉分析)
- [拓樸解析](#拓樸解析)
- [設定比對](#設定比對)
- [Log 收集指令](#log-收集指令)
- [資安與隱私](#資安與隱私)
- [開發與版本控制](#開發與版本控制)

---

## 三種使用方式

三種方式共用**同一份**解析引擎 `Cisco_Log_Analysis.py`，同樣的 Log 產生的 Excel 內容完全相同。

| | 方式一：exe | 方式二：Python 原始碼 | 方式三：網頁版 |
|---|---|---|---|
| 適合 | 一般使用者 | 開發者、需要 CLI 批次處理 | 不能執行 exe 的電腦、臨時使用 |
| 需要安裝 | 不需要 | Python 3.8+ 與 openpyxl | 不需要（Chrome / Edge 瀏覽器） |
| 需要網路 | 只有下載時 | 只有安裝套件時 | 第一次開啟時（之後可離線使用） |
| Log 是否離開電腦 | 否 | 否 | 否（在瀏覽器內解析，不上傳） |
| 操作 | GUI | GUI 或 CLI | 網頁拖放 |

### 方式一：下載 exe，離線使用

1. 到 [最新版 Release](https://github.com/tingchen0329/Log_Analysis_Tool/releases/latest) 下載 `Log_Analysis_Tool.exe`（約 12 MB）。
2. 把 exe 放在任何資料夾，雙擊執行（不需要安裝 Python，也不需要網路）。
3. 選擇 Log 資料夾 → 開始分析 → 選擇 Excel 存檔位置。
   勾選「同時產出介面健康檢查報表」（預設勾選）時，健康檢查報表會存在維護報表旁邊；切換到「介面健康檢查」「拓樸解析」時，同一批 Log 不會重新解析。

> 💡 第一次執行時 Windows SmartScreen 可能顯示「已保護您的電腦」：點「其他資訊 → 仍要執行」。
> 若公司電腦的 AppLocker / 應用程式控制擋住 exe，請改用[方式三：網頁版](#方式三網頁版)。

### 方式二：下載 Python 原始碼，離線使用

**1. 安裝 Python**

到 [python.org](https://www.python.org/downloads/) 下載 Python 3.8 以上版本。Windows 安裝時請勾選 **Add python.exe to PATH**。

**2. 下載原始碼**

在 Repo 頁面按 **Code → Download ZIP** 後解壓縮，或使用 Git：

```bash
git clone https://github.com/tingchen0329/Log_Analysis_Tool.git
cd Log_Analysis_Tool
```

**3. 安裝套件**（只需要 openpyxl）

```bash
pip install -r requirements.txt
```

<details>
<summary>完全沒有網路的電腦（離線安裝）</summary>

在可以上網的電腦下載套件，再把 `packages` 資料夾複製過去：

```bash
# 可上網的電腦
pip download -r requirements.txt -d packages

# 離線電腦
pip install --no-index --find-links packages -r requirements.txt
```

</details>

**4. 執行**

```bash
python Cisco_Log_Analysis.py                          # GUI（Windows 可用 pythonw 不顯示黑視窗）
python Cisco_Log_Analysis.py <Log資料夾> -o 報表.xlsx    # CLI 批次模式（不需要 tkinter）

# 維護設備比對（見下方「維護設備比對」）
python Cisco_Log_Analysis.py --compare 上季.xlsx 本季.xlsx -o 比對.xlsx
python Cisco_Log_Analysis.py <本季Log資料夾> -o 本季.xlsx --compare-with 上季.xlsx   # 分析後順便比對

# 介面健康檢查（見下方「介面健康檢查」）
python Cisco_Log_Analysis.py <Log資料夾> --health -o 介面健康檢查.xlsx

# 拓樸解析（見下方「拓樸解析」）
python Cisco_Log_Analysis.py <Log資料夾> --topology -o 拓樸圖.html

# 設定比對（見下方「設定比對」）
python Cisco_Log_Analysis.py --config-diff 改前資料夾 改後資料夾 -o 設定比對.html

# 解析一次，維護報表 + 介面健康檢查報表 + 拓樸圖一起輸出
python Cisco_Log_Analysis.py <Log資料夾> --all -o 報表.xlsx
```

**自行打包 exe**：在 Windows 執行 `build_exe.bat`，產出 `dist\Log_Analysis_Tool.exe`。

### 方式三：網頁版

👉 **https://tingchen0329.github.io/Log_Analysis_Tool/**

1. 開啟網頁，等右上角顯示「就緒（V41）」。
2. 把 Log 資料夾或檔案拖曳到網頁（或按「選擇資料夾」「選擇檔案」，會一併讀取子資料夾）。
   展開「檔案清單」可取消不要分析的檔案（預設全選；「Select All」全選 ↔ 全不選；按住 Shift 可連續勾選）。
3. 按「開始分析」→「下載 Excel 報表」（預設同時產出介面健康檢查報表，兩份都可下載）。

維護設備比對在「維護設備比對」標籤頁（可直接開啟 [#compare](https://tingchen0329.github.io/Log_Analysis_Tool/#compare)）；
介面健康檢查在「介面健康檢查」標籤頁（[#health](https://tingchen0329.github.io/Log_Analysis_Tool/#health)），
拓樸圖在「拓樸解析」標籤頁（[#topology](https://tingchen0329.github.io/Log_Analysis_Tool/#topology)），都與「分析 Log」共用選好的 Log；同一批 Log 只解析一次。
設定比對在「設定比對」標籤頁（[#configdiff](https://tingchen0329.github.io/Log_Analysis_Tool/#configdiff)），改前與改後各選一個資料夾。

- **Log 與報表不會上傳**：網頁以 [Pyodide](https://pyodide.org/)（WebAssembly 版 Python）在瀏覽器內執行與 exe 相同的程式，Log 只存在瀏覽器記憶體中，分析完即清除。
- **全部自行託管**：Pyodide 與 openpyxl 都放在 GitHub Pages 上，不連任何外部 CDN（公司網路擋 CDN 也能用）。
- 第一次開啟需下載約 14 MB 的執行環境；下載完成後右上角顯示「已可離線使用」，之後**沒有網路也能開啟與分析**（Service Worker 快取）。
  有新版本時會在背景下載，完成後顯示「已下載新版本，重新整理頁面即可使用」。
- 支援瀏覽器：Chrome / Edge 80 以上、Firefox 114 以上、Safari 15 以上（需支援 Module Web Worker）。

<details>
<summary>在自己的電腦預覽網頁版</summary>

```bash
python web/build_site.py _site                 # 下載 Pyodide 與 wheel，組出網站
python -m http.server -d _site 8000            # 開啟 http://localhost:8000/
```

不能直接雙擊 `index.html`：瀏覽器不允許 `file://` 頁面啟動 Web Worker。

</details>

---

## 支援設備

| 廠牌 | 系列 | OS | 檔案 |
|------|------|----|------|
| Cisco | Catalyst 9200 / 9300 / 9500 / 3850 / 2960 / 1000（含 Stack） | IOS / IOS-XE | `.log` `.txt` |
| Cisco | Catalyst 9800 WLC / EWC（含 **HA SSO**） | IOS-XE | `.log` `.txt` |
| Cisco | WLC 2504 / 3504 / 5520 / 8540 | AireOS | `.log` `.txt` |
| Cisco | Nexus 3000 / 5000 / 9000 | NX-OS | `.log` `.txt` |
| Cisco | Catalyst 1300（含 Stack） | show tech-support | `.log` `.txt` |
| HPE Aruba | 6300 / 6400（含 **VSF**） | AOS-CX show tech | `.log` `.txt` |
| Fortinet | FortiGate（含 **HA 叢集**） | FortiOS | `.conf` `.log` `.txt` |

設備類型依 Log 內容自動判斷，不依檔名。

---

## 輸出報表

| 分頁 | 內容 |
|------|------|
| Report | 所有設備 + AP 總覽（不含 MAC） |
| AP Info | WLC 底下的 AP + Source File |
| WLC Info | C9800 / AireOS，含 **HA Role**（Active / Standby Hot、Chassis、RMI）+ Source File |
| Switch Info | IOS / NX-OS / C1300 / Aruba + Source File |
| Aruba Info | 偵測到 Aruba 才建立：VSF Role、映像版本、Uptime、重開機原因、最高溫、Port 數、NTP、Core Dump |
| Fortigate Info | 偵測到 FortiGate 才建立：HA Role / HA Status、運作模式、Uptime、Sessions、重開機原因 |

- Stack / VSF / HA 每台實體設備一列；非首列以「○」表示與首列共用。
- HA 兩台的 Log 同時放入時（C9800 Active + `-stby`、FortiGate Primary + Secondary），會自動去重合併。
- System Log 由新到舊排列（最新的在最上面），保留時間戳記，同一訊息只顯示最後一次發生；每台最多 200 筆，超過時捨棄最舊的。同時收 `show logging` 與 `show logging nvram` 會依時間合併；IOS 沒有年份，請一併收 `show clock`，跨年才判斷得準。
- Fan / Power Status 依各廠牌官方狀態值判斷；未安裝的插槽（Cisco `Not Present`、Aruba `Absent`、AireOS `Absent`）不算異常。

---

## 維護設備比對

每季（或每次）維護後，拿**上季**與**本季**兩份由本工具產出的 Excel 報表比對，不需要上季的原始 Log。

| 使用方式 | 操作 |
|---|---|
| exe / Python GUI | 視窗上方切換到「維護設備比對」→ 選上季報表、本季報表 →「產生比對報表」 |
| 網頁版 | 「維護設備比對」標籤頁 → 拖入兩份 .xlsx →「開始比對」→「下載比對報表」 |
| Python CLI | `python Cisco_Log_Analysis.py --compare 上季.xlsx 本季.xlsx -o 比對.xlsx` |

**判定方式**：以 Serial Number 配對（換機、改名、改 IP 後序號都不會變）。

| 情況 | 判定 |
|---|---|
| 只有本季有的序號，且上季沒有這個 Hostname | 新增設備 |
| 只有上季有的序號，且本季沒有這個 Hostname | 移除設備 |
| 同一個 Hostname，序號不同 | 換機；Stack 為「成員換新」、HA 為「機箱換新」 |
| 同一個 Stack / HA 多了或少了一台 | 新增設備 / 移除設備（標出「成員 N」「機箱 N」） |
| 序號相同，Hostname 不同 | 改名（列在欄位異動，不算新增） |
| 同名 AP 換了序號 | AP 換機 |
| 沒有序號（N/A）或序號重複 | 改用 Hostname + Model 配對，並列入「需人工確認」 |

- Stack / HA 非首列的「○」會先補成首列的值再比對。
- 欄位異動只比：Hostname、Model、OOB IP、Firmware Version、HA Role、Fan Status、Power Status，以及 System Log **新增**的告警（FAIL / FAULT / CRITICAL / SHUTDOWN / OVERTEMP，不比時間戳記）。
- CPU / Memory 是收 Log 當下的數值，每季本來就不同，不列入異動。
- Stack / HA 成員顯示為「○」的共用欄位（Hostname、OOB IP）只在首列比較，不重複列出。
- 欄位異動以**台數**計算（同一台改了多個欄位只算一台）；「欄位異動」分頁中，同群組多台相同異動會合併成一列。

**比對報表**

第一頁「設備總表」是本季的完整設備清單（設備 → AP），本季已移除的設備列在最下方。最前面一欄是「狀態」，最後一欄是「變更說明」，表頭固定並開啟篩選。顏色沿用原本維護報告 VBA 對帳巨集的規則：

| 顏色 | 狀態 | 標註位置 |
|---|---|---|
| 淡綠 `C6EFCE` | 新增（新設備、Stack 新成員、新 AP） | 整列 |
| 淡紅 `FFC7CE` ＋ 深紅 `FF9999` | 移除（本季找不到，上季資料） | 整列淡紅，Hostname 與 Serial Number 深紅 |
| 深紅 `FF9999` | 換機（換機、成員換新、AP 換機） | 只標 Serial Number |
| 淺黃 `FFFF99` | 異動（改名、Firmware、Power 等） | 只標有變的格子，儲存格註解為上季的值 |
| 橘黃 `FFE699` | 需人工確認 | 狀態與 Serial Number |

其餘分頁：摘要（1～6 條列：序號相符、換機、移除、新增、欄位異動、需人工確認，以台數計）、新增設備、移除設備、換機與成員變更、欄位異動、新增 AP、移除 AP、需人工確認。沒有差異的分頁仍會建立，內容寫「無」，代表已檢查過。

> 💡 想先試用：`tests/fixtures/compare_2026Q2.xlsx` 與 `compare_2026Q3.xlsx` 是合成的範例報表（假資料），包含 Stack 成員換新、新增 Switch、新增 AP 等情境。

---

## 介面健康檢查

依各家官方文件判斷每個**實體介面**是否有問題（Vlan、Port-channel / LAG、Loopback 等邏輯介面不列入）。

| 使用方式 | 操作 |
|---|---|
| exe / Python GUI | 視窗上方切換到「介面健康檢查」→ 選 Log 資料夾 →「產生健康檢查報表」 |
| 網頁版 | 「介面健康檢查」標籤頁（與「分析 Log」共用選好的 Log）→「開始檢查」→ 點設備展開問題介面 →「下載介面健康檢查報表」 |
| Python CLI | `python Cisco_Log_Analysis.py <Log資料夾> --health -o 介面健康檢查.xlsx` |

**支援平台與需要的指令**（完整指令見下方「Log 收集指令」；報表「平台與指令」分頁有欄位對應）

| 平台 | 指令 | 依據的官方輸出格式 |
|---|---|---|
| Cisco IOS / IOS-XE / C9800 | `show interfaces`、`show interfaces status`、`show interfaces counters errors`（err-disabled 原因：`show interfaces status err-disabled` / `show errdisable recovery` / Log）；光模組 `show interfaces transceiver detail` | [12027](https://www.cisco.com/c/en/us/support/docs/switches/catalyst-6500-series-switches/12027-53.html)、[226619](https://www.cisco.com/c/en/us/support/docs/ios-nx-os-software/ios-xe-17/226619-troubleshoot-transceivers-in-cisco-ios.html) |
| Cisco NX-OS | `show interface`、`show interface status`；光模組 `show interface transceiver details` | [216239](https://www.cisco.com/c/en/us/support/docs/switches/nexus-9000-series-switches/216239-nexus-9000-cloud-scale-asic-crc-identifi.html) |
| Aruba AOS-CX | `show interface`（Statistics 表格；10.0x 舊版 Rx / Tx 格式也支援）、`show interface brief`；光模組 `show interface transceiver detail` | [AOS-CX show interface](https://arubanetworking.hpe.com/techdocs/AOS-CX/10.14/HTML/fundamentals_6300-6400/Content/Chp_IfaceCfg/Iface_cmds/sho-int-10.htm)、[show interface transceiver](https://arubanetworking.hpe.com/techdocs/AOS-CX/10.14/HTML/fundamentals_6200/Content/Chp_IfaceCfg/Iface_cmds/sho-int-tra-10.htm) |
| Cisco C1300 | `show interfaces status`、`show interfaces counters detailed`（或逐 port `show interfaces counters gi1/0/1`）、`show errdisable interfaces`；光模組 `show fiber-ports optical-transceiver` | [C1300 CLI Guide](https://www.cisco.com/c/en/us/td/docs/switches/campus-lan-switches-access/Catalyst-1200-and-1300-Switches/cli/C1300-cli/ethernet-configuration-commands.html)、[PHY Diagnostics](https://www.cisco.com/c/en/us/td/docs/switches/campus-lan-switches-access/Catalyst-1200-and-1300-Switches/cli/C1300-cli/phy-diagnostics-commands.html) |
| FortiGate | `get system interface physical`、每個 port 各一次 `diagnose hardware deviceinfo nic <port>`；光模組 `get system interface transceiver` | [Fortinet 306050](https://docs.fortinet.com/document/fortigate/7.4.3/administration-guide/306050)、[Physical interface](https://docs.fortinet.com/document/fortigate/7.6.1/administration-guide/620045) |
| AireOS WLC | `show port summary`、每個 port 各一次 `show stats port summary <port>` 與 `show stats port detailed <port>` | [WLC Command Reference](https://www3-realm.cisco.com/en/US/docs/wireless/controller/7.5/command/reference/cr75_chapter_011.html) |

- Log 沒有收介面指令的設備標示「無介面資料」；只有狀態（例：AOS-CX show tech 只有 `show interface brief`、AireOS show tech-support 只有 `Show port summary`）會判斷 err-disabled / 半雙工，並註明「只有介面狀態、沒有計數器」與要補收的指令。
- AOS-CX、C1300 的 show tech 之外，另外在提示符下執行的指令（例：`6300# show interface`）也會讀到。
- FortiGate `diagnose hardware deviceinfo nic` / `get hardware nic` 的欄位名稱依網卡驅動不同（Fortinet 文件註明），已支援 `Rx_CRC_Errors   :0`、`Rx_Packets=123` 與 igb 驅動沒有冒號的 `Rx_CRC_Errors       0` 三種格式；NP6XLITE 的 port 只有封包 / bytes 計數器（沒有 CRC 欄位）。遇到沒對應到的欄位請提供 Log 樣本。

**判斷規則**（所有平台先轉成相同的計數器名稱，再套同一組規則）

| 等級 | 規則 | 依據 |
|---|---|---|
| 嚴重 | 介面 err-disabled（附原因）；AOS-CX 為 Admin up 但 State information「Disabled by …」 | [Recover Errdisable Port State](https://www.cisco.com/c/en/us/support/docs/lan-switching/spanning-tree-protocol/69980-errdisable-recovery.html)：port 已被關閉，不收送任何流量 |
| 注意 | Log 內曾 err-disabled、目前已恢復（例：link-flap 後自動恢復） | 同上：link-flap 預設為 10 秒內 5 次，代表實體層曾不穩 |
| 警告 | 已連線且為半雙工 | [Troubleshoot Switch Port and Interface Problems](https://www.cisco.com/c/en/us/support/docs/switches/catalyst-6500-series-switches/12027-53.html)：雙工不符造成極慢、斷續、斷線 |
| 警告 | 全雙工卻有 collisions / late / excessive collision | 同上；[Fortinet 306050](https://docs.fortinet.com/document/fortigate/7.4.3/administration-guide/306050)：Collisions 只在半雙工有效 |
| 注意 / 警告 | 全雙工下 CRC / FCS / Runts / Align / Symbol（≥ 0.01% 為警告） | 12027；[Fortinet CRC](https://community.fortinet.com/t5/FortiGate/Technical-Tip-CRC-Errors-troubleshooting/ta-p/265309)、[Aruba Central CRC Alert](https://arubanetworking.hpe.com/techdocs/new-central/content/alerts/switch-alerts/interface-crc-error.htm)：實體層（線材）或雙工不符 |
| 警告 | 半雙工錯誤 ≥ 1% | 12027：半雙工錯誤 1% 以內通常可接受 |
| 注意 | NX-OS Stomped CRC | [Nexus 9000 CRC](https://www.cisco.com/c/en/us/support/docs/switches/nexus-9000-series-switches/216239-nexus-9000-cloud-scale-asic-crc-identifi.html)：錯誤來自上游 cut-through 設備，不是本鏈路 |
| 注意 | Giants / Oversize、overrun / ignored / no buffer（FortiGate Rx_Dropped）、Output errors | 12027；Fortinet：Rx_Dropped = 緩衝區不足 |
| 注意 / 警告 | Output drops ≥ 0.1% / ≥ 1%（Catalyst 9000 以 bytes 計） | [C9000 Output Drops](https://www.cisco.com/c/en/us/support/docs/switches/catalyst-9600-series-switches/220491-understand-output-drops-on-high-speed-in.html) |
| 嚴重 / 警告 | 光模組 Rx / Tx 光功率、Tx bias、溫度、電壓超過**模組自己回報**的 Alarm（嚴重）/ Warning（警告）門檻；光功率與 Tx bias 只在已連線時判定 | [Meraki DOM](https://documentation.meraki.com/Switching/MS_-_Switches/Operate_and_Maintain/How-Tos/Digital_Optical_Monitoring)：Alarm = Critical、Warning = Warning；處理依 [226619](https://www.cisco.com/c/en/us/support/docs/ios-nx-os-software/ios-xe-17/226619-troubleshoot-transceivers-in-cisco-ios.html)：比對對端、換已知正常的模組 / 跳線 / port |
| 注意 | 光模組 Rx 餘裕不足：已連線、Rx 還沒到 Low Warn，但只差不到 3 dB（模組有提供門檻時才判斷） | [Cisco 27042](https://www.cisco.com/c/en/us/support/docs/optical-networking/ons-15454-sonet-multiservice-provisioning-platform-mspp/27042-max-att-27042.html)：系統餘裕（跳線、彎折、不可預期的衰減）約 3 dB |
| 定位 | 光纖鏈路：以 CDP / LLDP 配對兩端，損耗 = 對端 Tx − 本端 Rx；Rx 異常時對端 Tx 正常 → 光纖路徑，對端 Tx 也異常 → 對端光模組 | [226619](https://www.cisco.com/c/en/us/support/docs/ios-nx-os-software/ios-xe-17/226619-troubleshoot-transceivers-in-cisco-ios.html)：檢查鄰居設備資料；損耗依距離、光纖種類而異，不另訂門檻 |
| 僅供參考 | Link down 次數（Cisco Log）/ Link transitions（AOS-CX） | 不列入判定，見下方說明 |
| 不判定 | notconnect、管理性關閉 | 12027：多數交換器本來就有 notconnect 的 port |

- **為什麼 Link down 次數不判定**：Log 涵蓋的期間不一定（buffer 滿了就覆蓋），而且電腦關機、AP / 終端省電、每天重開機都會 down，次數只會一直累加。[C9000 Port Flaps](https://www.cisco.com/c/en/us/support/docs/switches/catalyst-9500-series-switches/218397-troubleshoot-port-flaps-on-catalyst-9000.html) 的判斷方式是「同一介面短時間內反覆 up/down」並先確認是不是預期中的 down；設備本身的 link-flap 偵測（`show errdisable flap-values`，預設 10 秒 5 次）就是這個判斷，超過會 err-disable，已由「err-disabled / 曾 err-disabled」兩條規則涵蓋。次數仍列在「介面明細」供排查時參考。
- **光模組門檻不自訂**：IOS-XE / NX-OS / FortiGate 用輸出裡的 High Alarm / High Warn / Low Warn / Low Alarm 門檻與旗標（`++` `+` `-` `--`），兩者取較嚴重；AOS-CX 用 `Recent Alarms`（官方文件未定義保留期間）；C1300 用旗標 W（Warning）/ E（Error），功率由 mW 換算成 dBm；FortiGate `?`（suspect）不判定。未接光纖、shutdown 的 port 本來就是 Rx 低告警，所以光功率只判已連線的 port，溫度 / 電壓不論狀態都判。
- 比例門檻（全雙工 CRC 0.01%、Output drops 0.1% / 1%）官方沒有給固定數字，是本工具的預設值，集中在程式常數 `CRC_RATIO_WARN`、`DROP_RATIO_*`，可依現場調整。
- **計數器是「上次清除以來」的累計值**，單次 Log 看不出是否還在增加 → 用下方「與上季比對」兩季相減。

**報表分頁**：摘要（每台一列，含 Serial Number；Hostname 可點擊跳到明細）、問題介面（依嚴重度排序）、光纖鏈路（V26：兩端 Tx / Rx、兩個方向的損耗與 Rx 餘裕；對端 Log 沒放入的也列出）、介面明細（全部介面與計數器、光模組讀值，每台設備一個可收合的區塊，左側 + / −）、Log 事件與 Log 事件統計（V28，見下一節）、判斷規則、平台與指令、Log 事件規則（皆附官方文件連結）。

### 與上季比對（計數器增量）

拿**上季**與**本季**兩份「介面健康檢查」報表相減，找出**仍在增加**的錯誤。操作與維護設備比對相同（同一個入口，自動判斷報表種類）：

| 使用方式 | 操作 |
|---|---|
| exe / Python GUI | 切到「維護設備比對」→ 上季 / 本季各選一份介面健康檢查報表 →「產生比對報表」 |
| 網頁版 | 健康檢查結果按「與上季比對」（本季自動放入）→ 放上季報表 →「開始比對」；或直接在「維護設備比對」放兩份 |
| Python CLI | `python Cisco_Log_Analysis.py --compare 上季健康檢查.xlsx 本季健康檢查.xlsx -o 介面健康比對.xlsx` |

| 步驟 / 結果 | 說明 |
|---|---|
| 設備配對 | Serial Number → Hostname → OOB IP（同維護設備比對；改名也配得到） |
| 本期增量 | 本季累計 − 上季累計，套用與健康檢查相同的規則（CRC 比例、全雙工 collisions、Output drops / errors） |
| 計數器重設 | 封包數比上季少、「計數器清除」時間比上季短、或從有清除時間變回 never（重開機）→ 增量改用本季累計值並標示 |
| **持續增加** | 本期增量符合判斷規則 → 錯誤仍在發生，優先處理 |
| 新出現 / 仍存在 | 狀態類問題（err-disabled、已連線半雙工、光模組、曾 err-disabled）本季才有 / 兩季都有 |
| 未再增加 | 本季有累計錯誤但本期沒增加（舊錯誤）→ 可 `clear counters`，下季再看 |
| 已改善 | 上季有判定、本季沒有 |

比對報表分頁：比對摘要（每台一列，新增設備整列淡綠、移除淡紅）、持續增加、狀態變化、介面比對明細（含兩季 Rx 光功率差，僅供參考）、比對說明。V24 產出的健康檢查報表（沒有 Serial Number / Output 封包欄）也能比對，改用 Hostname 配對，缺少的計數器不算增量。

---

## Log 事件（show logging 交叉分析）

V28 起，介面健康檢查報表多三個分頁：**Log 事件**、**Log 事件統計**、**Log 事件規則**。維護報表（System Log 欄）不變。

- **一列 = 一台設備 × 一種事件 × 一個對象**（介面、路由鄰居、Stack 成員…）：同類 Log 合併成次數與第一次 / 最後一次，列數取決於問題有幾個，不取決於 Log 有多長；每台最多 20 列，其餘併成「其他事件」。
- **依訊息代碼比對，不看嚴重度數字**：同一訊息在不同版本的嚴重度可能不同（例 `%HSRP-5` / `%HSRP-6`、`%SFF8472-3` / `-5`），所以等級 5（notification）的重要訊息也會列出：`%LINEPROTO-5-UPDOWN`、`%OSPF-5-ADJCHG`、`%DUAL-5-NBRCHANGE`、`%BGP-5-ADJCHANGE`、`%HSRP-5-STATECHANGE`、`%SPANTREE-5-ROOTCHANGE`、`%SFF8472-5-THRESHOLD_VIOLATION`、`%SYS-5-RESTART` / `RELOAD`、`%ILPOWER-5-ILPOWER_POWER_DENY`、NX-OS `%ETHPORT-5-IF_DOWN_*`。`%SYS-5-CONFIG_I`（設定變更）只當證據，不單獨列。
- **交叉比對**（「交叉比對」欄列出依據，「判斷」「建議」欄給結論）：

| 事件 | 比對的資料 | 例子 |
|---|---|---|
| 介面反覆 Up/Down | 介面健康（CRC、光功率、目前狀態）、CDP / LLDP 對端**同時間**的 Log（≤ 3 秒）、事件前 5 分鐘內的設定變更 / shutdown | 兩端同時斷 6 次 + 對端 CRC 0.12% → 嚴重（實體層）；設定變更後重新啟用 → 注意（人為操作） |
| 路由鄰居中斷 | CDP 鄰居 IP 對到實體 port，前後 60 秒內有沒有介面 down；CPU | 介面沒斷、holding time expired、CPU 85% → Hello 逾時（[EIGRP](https://www.cisco.com/c/ja_jp/support/docs/ip/ip-routing/eigrp-neighbor-down.html) / [OSPF](https://www.cisco.com/c/ja_jp/support/docs/ip/ip-routing/ospf-neighbor-down.html) Neighbor Down 文件） |
| HSRP 閘道切換 | 前後 60 秒內的介面中斷、路由鄰居中斷 | 與 EIGRP 鄰居同時中斷 → 兩台之間 Hello 遺失 |
| MAC flapping | 拓樸：兩個 port 各接什麼 | 都接 AP → 注意（無線漫遊，[Cisco 221140](https://www.cisco.com/c/en/us/support/docs/ip/syslog/221140-troubleshoot-mac-address-flap-notificati.html)）；都接交換器 → 疑似迴圈（[Cisco 221722](https://www.cisco.com/c/en/us/support/docs/lan-switching/spanning-tree-protocol-stp-8021d/221722-troubleshoot-mac-flaps-loop-on-cisco-cat.html)） |
| err-disable / 光模組 / 電源 | 介面健康檢查與維護報表的**目前**狀態 | 仍異常 → 嚴重；曾經異常、目前正常 → 注意；未接線 port 收光 -40 dBm → 注意 |
| Native VLAN / Duplex 不一致 | 拓樸解析、對端 Log | 兩端 Log 都有、拓樸也判定 |
| 重開機 / Stack / HA | show version uptime、Last reload reason、reload 指令 | 有 reload 指令 → 人為；開機時的 Stack 訊息併入重開機 |

- **不會變成雜訊的設計**（不列的都在「Log 事件統計」記次數）：
  - IOS 同一次斷線會同時出現 `%LINK-3-UPDOWN` 與 `%LINEPROTO-5-UPDOWN`：以 LINK 為主只算一次，該 port 沒有 LINK 訊息時才用 LINEPROTO；Vlan / Loopback 的 LINEPROTO 只當證據，不列。
  - `shutdown` 後 5 秒內的 line protocol down 是同一件事，不算中斷；設定變更 / shutdown 後 5 分鐘內的中斷標「人為操作」。
  - NX-OS `%ETHPORT-5-IF_DOWN_<原因>` 依 [Cisco Nexus 9000 NX-OS System Messages Reference](https://www.cisco.com/c/en/us/td/docs/switches/datacenter/nexus9000/sw/102x/system-messages/n9k-syslogs-10-2-3-f.html) 分流：只有 `LINK_FAILURE`（實體連線中斷）、`HW_FAILURE`、`SOFTWARE_FAILURE`、`NONE`（原因在括號內，例 Transceiver Absent）、`PORT_CHANNEL_MEMBERS_DOWN` 算介面中斷；`ADMIN_DOWN` 等管理 / 設定造成的當人為操作；`SUSPENDED*` 另列「Port-channel 成員暫停」；`INITIALIZING`（介面正在啟動）、`MODULE_REMOVED`、`OFFLINE` 等系統狀態只計數。
  - 本機重開機、該 Stack 成員異動時的中斷併入「重開機 / Stack / HA」；全部發生在對端重開機時的中斷不列。
  - 一般 port（沒有交換器 / AP 等鄰居、不是 trunk）只在 10 分鐘內 down ≥ 3 次才列，電腦開關機造成的上下線不列；認證失敗同一來源 ≥ 10 次才列。
- **Log 事件統計**（每台一列）：Log 時間範圍、時間同步（時間戳記前的 `*` = 時間不可信、`.` = NTP 未同步，見 [show clock](https://www.cisco.com/E-Learning/bulk/public/tac/cim/cib/using_cisco_ios_software/cmdrefs/show_clock.htm)；未同步時跨設備的「同時發生」只作參考）、**緩衝區是否已覆蓋**（`Buffer logging: … N messages logged` 大於緩衝區剩下的行數 → 較早的事件看不到，建議加大 `logging buffered` 或送 Syslog Server）、設定變更次數。
- **支援平台**：Cisco IOS / IOS-XE（含 C9800）與 NX-OS；AireOS、C1300、Aruba、FortiGate 在統計頁標示「此平台尚未支援 Log 事件」。IOS 預設沒有年份，請一併收 `show clock`（年份與跨年判斷）。
- 門檻（5 次、10 分鐘 3 次、3 秒、60 秒、100 次、10 次）是本工具的預設值，集中在程式常數 `LOG_*`，報表「Log 事件規則」分頁有完整規則與官方文件連結。

---

## 拓樸解析

依每台設備 Log 裡的 CDP / LLDP 鄰居，自動畫出網路架構圖，並標出 Port-channel（LACP / PAgP / 靜態）與 vPC / VSX。設備清單與「分析 Log」相同（同一批 Log）。

| 使用方式 | 操作 |
|---|---|
| exe / Python GUI | 視窗上方切換到「拓樸解析」→ 選 Log 資料夾 →「產生拓樸圖」→ 存檔後自動用瀏覽器開啟 |
| 網頁版 | 「拓樸解析」標籤頁 →「開始解析」→ 頁內直接顯示（可另開新分頁或下載 HTML） |
| Python CLI | `python Cisco_Log_Analysis.py <Log資料夾> --topology -o 拓樸圖.html` |

輸出是單一 HTML 檔，不連外、不需安裝，雙擊即可開啟，也可以直接寄給同事。

**五種版面**（圖左側切換，會記住上次的選擇）

| 版面 | 畫法 | 適合 |
|---|---|---|
| 1 三層式架構（預設） | 邊界 / 核心 / 匯聚 / 存取各一條橫帶；邊界再分防火牆、無線控制器、WAN、其他據點；存取交換器依上行方式分組，掛在所屬匯聚的下方 | 平常看架構、放進維護報告 |
| 2 邏輯簡圖 | 防火牆、核心、匯聚每台都畫（標 vPC Domain、peer-link、HA）；同一組存取交換器合成一張卡，環旁標 vPC 組數與總條數 | 給主管、簡報 |
| 3 區塊圖 | 一組匯聚與它的存取交換器放同一個框，匯聚到每一組存取都畫出 vPC / Port-channel；防火牆、WAN、其他據點由左到右排 | 依棟別 / 樓層看、列印 |
| 4 左右樹狀 | 一台一列：名稱、型號、vPC / Po、兩端 port | 對線、查 port |
| 5 放射狀 | 核心在中間、存取在外圈 | 看整體規模 |

層級依 Cisco 的三層式架構（[Campus 設計模型](https://www.cisco.com/en/US/docs/solutions/Enterprise/Campus/Borderless_Campus_Network_1.0/BN_Campus_Models.html)）與 [Spine-Leaf 架構](https://www.cisco.com/c/en/us/products/collateral/switches/nexus-9000-series-switches/white-paper-c11-743245.html)：Spine 放在核心層、Leaf 放在匯聚層。

**線的畫法**

| 線 | 意思 |
|---|---|
| 灰色細線 | 單線（沒有 Port-channel） |
| 藍色粗線 + 環 | Port-channel：環 = 綁成一組，線上標兩端 Po 編號、協定、成員數（例：`Po20 ⇄ Po1 LACP ×2`） |
| 紫色兩條線 + 環 | vPC / VSX：兩台匯聚各一條線，進交換器前併攏、用環框成同一組 Port-channel（[Cisco 說明](https://www.cisco.com/c/en/us/support/docs/switches/nexus-9000-series-switches/218333-understand-and-configure-nexus-9000-vpc.html)）。整組畫一次並標 `vPC ×台數`；每台的卡片標 `vPC 編號 · Po ×條數` |
| 紫色虛線框 + 粗線 + 環 | vPC 的兩台設備（標 Domain）與中間的 peer-link（本身也是 Port-channel） |
| 紫色細虛線 | 兩台之間沒有綁進 peer-link 的線；確認是 peer-keepalive 時標 `keepalive` |
| 黃色線 + 環 | 點選設備後的實際連線：同一組 Port-channel 用環框起來，標 vPC / Po 編號與兩端 port；接很多台的設備（Leaf / Spine）直接把圖上的線變黃 |
| 橘色虛線框 | 防火牆 HA 的兩台（標 Active-Passive / Active-Active 與 Primary / Secondary）；灰色虛線框「可能是 HA（待確認）」是推測的 |
| 橘紅色 | 需注意（見下方判斷規則） |
| 小拱形 | 兩條不同的線只是交叉、沒有相接：上層的線在交叉點拱起來；沒有拱的地方才是接在一起 |

**操作**

- 移動畫面：拖曳空白處，或用鍵盤上下左右鍵（按住連續移動，Shift 加快）；滾輪縮放。點設備後畫面會移到以它為中心，縮放不變
- 左側面板分成版面、網路設備、端點、連線、提醒五區（☰ 可收起）。每一類設備各一個開關，預設只顯示網路設備
- **復原 / 重做**（Ctrl+Z / Ctrl+Y）：拖曳設備看完線後按「復原」（或圖左上角「放回原位」），位置回來、縮放不變；換版面、篩選、調整層級、「重新排列」也都可以復原，並回到當時的畫面
- **只看這台和相連設備**：點設備 → 資訊卡的按鈕，其他設備先藏起來；圖左上角「看全部」回到整張圖
- 提醒：需注意的連線、可能是 HA 待確認、找不到 vPC 對端、vPC Domain ID 重複、沒有鄰居 / Port-channel 資料的設備，點一下看說明
- AP / 電話 / 終端不畫成獨立的節點：打開後以「AP 12」「電話 4」標在所接的交換器上，點交換器看名稱、IP 與 port
- 點設備：型號、序號（Stack / HA 每台都列）、版本、管理 IP，圖上直接畫出它實際的每一條線與兩端 port；層級判斷不對時可在這裡改
- 「清單」：設備間連線（含 Po / vPC）、vPC / HA 配對（角色、狀態、判斷依據）、AP / 電話 / 終端、只有 MAC 的鄰居，都可複製貼到 Excel
- 搜尋 Hostname / IP / 序號 / MAC（MAC 會找到它接的交換器）；拖曳設備、滾輪縮放；匯出 SVG（可放進 Word / Visio）

**編輯**（右上角「編輯」）：補上 Log 看不到的部分，例如防火牆 / 路由器關閉 CDP / LLDP、沒有收 Log、電信線路

| 按鈕 | 用法 |
|---|---|
| 拉線 | 點第一台 → 點第二台，右側填單線 / Port-channel、線數、兩端 port、Po 編號與標在線上的說明；可以接著拉下一條，Esc 結束。同一台的同一個 Po 接到兩台設備時畫成 vPC |
| 拉 HA 線 | 點互為備援的兩台，畫成橘色 HA 配對框，兩台排在一起。Log 只判斷到「可能是 HA（待確認）」的兩台，拉線後就變成已確認。一般連線也可以在右側的「類型」改成 HA |
| 加設備 | 在圖上點要放的位置，填名稱、類型（Router / ISP、Firewall、WAN / Core / Distribution / Access Switch、WLC、其他設備）、型號、IP |
| 加註解 | 點設備：註解跟著那台設備，每個版面都看得到；點空白處：只出現在目前的版面 |
| 修改 / 刪除 | 點手動加上的連線、設備或註解；Log 解析出來的內容不能刪，只能調整位置與層級 |
| 儲存 HTML | 位置、連線、註解都存在 HTML 裡，重新開啟可以繼續改。Chrome / Edge 選原本的檔案就是更新它；其他瀏覽器會下載新檔 |
| 套用舊圖的編輯 | 下次重新收 Log 產生新圖後，選上次存的 HTML，依設備名稱套回來；Log 已經解析得到的連線會自動換掉手動的 |

手動加的連線與設備用**點劃線**表示，清單與資訊卡也會註明「手動加上」，不會和 Log 解析的結果混在一起。改完按「匯出 SVG」就是編輯後的圖。

**判斷規則**

| 項目 | 規則 |
|---|---|
| 同一台設備 | 有 Log 的設備以 Hostname 或序號對應（CDP Device ID 的網域、NX-OS 的「(序號)」會先去掉）；對端名稱是 MAC / 序號（沒設 System Name）時才改用 IP / MAC 對應 |
| 只有 MAC、無法識別 | 鄰居的名稱就是 MAC，也沒有平台 / 描述：多半是電腦網卡自己送的 LLDP。不畫進圖，列在「清單」裡（MAC 與所接的 port） |
| 層級 | 防火牆 / 路由器 / WLC → 邊界；其餘依序看名稱（core、spine、leaf、dist、agg、acc、wan…）→ 型號（例：C9336C 為 Spine、C93180YC 為 Leaf、C9200L 為存取）→ 連線位置（接最多交換器的為核心） |
| Port-channel | `show etherchannel summary` / `show port-channel summary` 優先，沒收時從 running-config（`channel-group`）與 `show interfaces`（Members in this channel）判斷 |
| vPC 是哪兩台 | peer-link 成員 port 的 CDP 鄰居 → `peer-keepalive destination` 的 IP → 同一個 Domain 剛好兩台；對端沒收 Log 時，同一個 Po 接到兩台設備也視為 vPC / MLAG |
| 防火牆 HA | `get system ha status` 的成員名單有另一台的 Hostname → 確認是 HA，標角色與狀態（[Fortinet 說明](https://docs.fortinet.com/document/fortigate/7.4.6/administration-guide/63913)）。沒有名單時，另一台同型號、而且管理 IP 相同或名稱只差一段 → 標「可能是 HA（待確認）」；Log 寫 standalone 的不配對 |
| WLC HA | C9800 HA SSO 的備機以「名稱-stby」送 CDP / LLDP，和主機併成同一套（標 HA） |
| vPC Domain ID 重複 | 兩組以上的 vPC 用同一個 Domain ID 會提醒：同一個二層網路內要唯一（[Cisco 116271](https://www.cisco.com/c/en/us/support/docs/switches/nexus-5000-series-switches/116271-problem-vpc-00.html)）；兩組之間沒有二層互通、或已手動設 system-mac 則沒有影響 |
| 其他據點 | 沒有 Log、又只接在防火牆 / WAN 交換器後面的設備，名稱有 CORE 也歸在邊界的「其他據點 / 電信」 |
| 管理線 | 任一端是 mgmt0（Catalyst 為 Gi0/0、Fa0）：另成一類、不參與層級判斷，預設不顯示 |
| 同一條線 | 兩端都回報只畫一次；只有一端回報時以虛線表示並提示要補收的指令 |
| 需注意 | 兩端 CDP 宣告的 Native VLAN 或 Duplex 不一致（`%CDP-4-NATIVE_VLAN_MISMATCH` / `DUPLEX_MISMATCH`）；Port-channel 成員沒有綁定（s suspended、I individual、D down）；vPC 狀態 down；兩端 Log 都有、但只有一端設 Port-channel |
| 沒有 Log 的鄰居類型 | CDP Capabilities（Router / Switch / Trans-Bridge / Host / Phone）、LLDP 能力代碼（B 橋接、R 路由、T 電話、W 無線 AP、S 終端）與平台名稱；VMware / Linux / Windows 主機即使宣告 Bridge 也歸為伺服器 |

**需要的指令**：Cisco `show cdp neighbors detail`、`show lldp neighbors detail`、`show etherchannel summary`（NX-OS 為 `show port-channel summary`、`show vpc`）；AireOS / C1300 `show cdp neighbors detail`；AOS-CX `show lldp neighbor-info detail`。
FortiGate 目前不解析鄰居，連線由對端交換器的 LLDP 帶出（FortiGate 介面需開啟 LLDP 傳送：`set lldp-transmission enable`）；要確認 HA 是哪兩台，防火牆請加收 `get system ha status`。

---

## 設定比對

選「改前」和「改後」兩個 Log 資料夾，自動取出每台設備的 running-config、配對同一台，列出哪幾台改了什麼，點進去看左右對照。

| 使用方式 | 操作 |
|---|---|
| exe / Python GUI | 視窗上方切換到「設定比對」→ 選改前、改後的 Log 資料夾 →「產生設定比對」→ 存檔後自動用瀏覽器開啟 |
| 網頁版 | 「設定比對」標籤頁 → 改前、改後各拖入一個資料夾 →「開始比對」→ 頁內直接顯示（可另開新分頁或下載 HTML） |
| Python CLI | `python Cisco_Log_Analysis.py --config-diff 改前資料夾 改後資料夾 -o 設定比對.html` |

**要收的設定**

| 平台 | 指令 |
|---|---|
| Cisco IOS / IOS-XE / C9800、NX-OS、C1300、Aruba AOS-CX | `show running-config`（完整的，加了 `\|` 過濾的不算） |
| FortiGate | 備份設定檔 `.conf`，或 `show full-configuration` |
| AireOS | `show run-config commands` |

**兩種顯示方式**（右上角切換，會記住上次的選擇）

| 顯示方式 | 內容 |
|---|---|
| 只看改變（預設） | 只列有改的區塊，並標出需注意的改變；可用「只看需注意的改變」篩選 |
| 完整設定 | 整份 running-config 左右對齊、一起捲動，Log 裡的其他指令不顯示。有改的行標色，按「上一處 / 下一處」（或鍵盤左右方向鍵 ← / →）跳到改變的地方，也可以點右側的位置條 |

- **目前位置**：完整設定右側的位置條，以藍線標出畫面看到哪裡，點一下或拖曳就能移動；上方藍色橫條同時顯示第幾列。
- **設備清單**：按搜尋欄旁的 `<<` 收起來、`>>` 展開；上方選單隨時可以換設備。

**匯出**（結果頁右上角「匯出…」，先選設備再選格式）

| 格式 | 適合 | 內容 |
|---|---|---|
| Excel（建議） | 給客戶逐項確認、篩選、加註 | 總表（每台改了多少）、改變明細（設備、區塊、改前、改後、說明） |
| PDF | 附在變更報告、不希望被修改 | 左右對照，每台從新的一頁開始；在瀏覽器的列印視窗選「另存為 PDF」 |
| HTML | 客戶要自己搜尋、展開 | 與結果頁相同；預設只有改變，要附整份設定需自己勾選 |

**比對方式**

- **配對**：先看序號，再看 Hostname。Stack / HA 只要有一台序號相同就算同一台，所以改 Hostname、更換成員都配得到；序號全部不同時會提醒「可能已換機」。
- **以區塊為單位**：interface、vlan、router 等同名區塊互相比，區塊換位置不算改變；ACL、prefix-list、防火牆規則會另外檢查順序。
- **VLAN 清單先展開再比**：NX-OS 的 VLAN 清單太長會折成好幾行，多一個 VLAN 後面全部移位；這裡只會列出「新增 VLAN x」。`switchport trunk allowed vlan add` 也會先合併。
- **不列入比對**：產生時間、註解（完整設定也不顯示），以及 FortiGate 的 ENC 密碼與私鑰（[沒改設定時每次匯出也會不同](https://community.fortinet.com/t5/FortiGate/Technical-Tip-Constant-changing-of-password-and-encrypted/ta-p/258874)）。
- **需注意**：標出會影響連線、管理或安全的改變，例如埠啟用 / 關閉、埠的 VLAN、STP、IP 位址、路由、ACL、帳號、SNMP。
- **密碼**：密碼、SNMP community、金鑰都換成代號（`<密碼1>`），看得出有沒有改，但結果裡沒有原文。產生的 HTML 裡有整份設定（IP、VLAN、設備名稱、規則），請當成客戶資料保管；給客戶請用「匯出」。
- **提醒**：設定可能沒收完整、同一份 Log 有兩次 `show running-config`（採用最後一份）、同一台有兩份 Log 時，會在畫面上註明。

## Log 收集指令

- 指令可以用縮寫：`sh ver`、`sh ip int b`、`sh env all`、`sh proc cpu sort`、`get sys stat` 都能辨識（設備接受的縮寫一定唯一）。
- 建議先下 `terminal length 0`（AireOS：`config paging disable`）；忘了也沒關係，`--More--` 分頁殘留會自動清除。
- Log 編碼 UTF-8、UTF-16（PowerShell `>` / `Out-File`）、Big5 皆可。

### Cisco IOS / IOS-XE / C9800

```
show version
show inventory
show environment all
show processes cpu sorted
show processes memory platform sorted
show processes memory sorted
show running-config
show logging
show clock
! 介面健康檢查（V24；光模組 transceiver 指令 V25）
show interfaces
show interfaces status
show interfaces counters errors
show interfaces status err-disabled
show interfaces transceiver detail
! 光纖鏈路（V26）：對端是誰，兩端 Log 都放入才算得出鏈路損耗
show cdp neighbors detail
show lldp neighbors detail
! 拓樸圖的 Port-channel（V29）
show etherchannel summary
! C9800 另需
show chassis
show redundancy
show redundancy states
show ap summary
show ap config general
```

### Cisco AireOS

```
config paging disable
show sysinfo
show cpu
show memory statistics
show inventory
show logging
show ap join stats summary all
show ap inventory all
! 介面健康檢查（V24）：port 編號以 show port summary 的 Pr 欄為準，每個 port 各執行一次
show port summary
show stats port summary 1
show stats port detailed 1
show stats port summary 2
show stats port detailed 2
! 拓樸解析（V27）
show cdp neighbors detail
! 設定比對（V36）
show run-config commands
```

### Cisco NX-OS

```
show version
show inventory
show environment
show system resources
show processes cpu
show vpc role
show interface mgmt0
show running-config
show logging
! 介面健康檢查（V24；光模組 transceiver 指令 V25）
show interface
show interface status
show interface counters errors
show interface transceiver details
! 光纖鏈路（V26）
show cdp neighbors detail
show lldp neighbors detail
! 拓樸圖的 Port-channel / vPC（V29）
show port-channel summary
show vpc
show vpc peer-keepalive
```

### Cisco Catalyst 1300

`show tech-support`（已包含 show system / version / inventory / stack / cpu utilization / ip interface / logging）。

介面健康檢查（V24）：若 show tech-support 沒有下列區段，請在同一個 Log 另外執行：

```
show interfaces status
show interfaces counters detailed
show errdisable interfaces
show fiber-ports optical-transceiver
show cdp neighbors detail
```

### Aruba AOS-CX

`show tech`（已包含所需的 show system / version / images / vsf / module / environment / interface brief / boot-history / ntp status / core-dump / events）。

介面健康檢查（V24）：show tech 只有 `show interface brief`（沒有計數器），請在同一個 Log 另外執行：

```
show interface
show interface transceiver detail
show lldp neighbor-info detail
```

### FortiGate

`.conf` 備份檔只有設定（Hostname、型號、版本、管理 IP、HA 模式），健康資訊需另外收集 CLI。
`execute tac report` 的輸出（`### get system performance status`、`### diagnose sys ha status`、`### get hardware nic <port>` 等區段）也讀得到；同一台的 `.conf` 與 CLI Log 一起放入時會依 Hostname 合併成一列。

```
get system status
get system performance status
get system ha status
diagnose sys ha status
execute sensor list
execute sensor detail
execute log display
show system interface
# 介面健康檢查（V24；transceiver 指令 V25）：nic 指令每個實體 port 各執行一次
get system interface physical
get system interface transceiver
diagnose hardware deviceinfo nic port1
diagnose hardware deviceinfo nic port2
diagnose hardware deviceinfo nic wan1
```

---

## 資安與隱私

Log 與報表含有大量可以拿來攻擊客戶網路的資訊。本 Repo 是**公開**的，推上 GitHub 的每一個 commit 任何人都看得到，事後刪除也收不回已被下載或 fork 的副本。

### Log 與報表裡有哪些敏感資訊

| 類別 | 例子 | 風險 |
|---|---|---|
| 可還原的密碼 | Cisco type 7（`service password-encryption`）、type 6、FortiGate 預設金鑰加密的 `ENC` | Cisco type 7 是可還原的弱加密（[Cisco 107614](https://www.cisco.com/c/en/us/support/docs/security-vpn/remote-authentication-dial-user-service-radius/107614-64.html)、[Protecting Secrets](https://www.cisco.com/c/en/us/about/trust-center/resilient-infrastructure/protecting-secrets.html)）；FortiGate 沒開 `private-data-encryption` 時用的是內建金鑰（[FG-IR-19-007](https://fortiguard.com/psirt/FG-IR-19-007)） |
| 共用金鑰 | SNMP community、TACACS+ / RADIUS key、VPN PSK、無線 PSK | 拿到就能讀設備資訊、冒充認證伺服器或建 VPN |
| 網路架構 | Hostname、管理 IP、網段、VLAN、ACL、路由、拓樸圖 | 攻擊者不必掃描就知道打哪裡 |
| 資產資訊 | 序號、MAC、型號、版本 | 對照已知漏洞找出沒更新的設備 |
| 人與組織 | 客戶名稱、帳號、Email、地點 | 社交工程、違反保密協定（NDA） |

### 推送前隱私檢查（V27）

`push_to_github.bat` / `push_release_tag.bat` 推送前會自動執行 `tools/privacy_check.py`，找到問題就**停止推送**（也不會建立 tag）：

1. **第一次執行**時會用 `privacy_denylist.example` 建立 `privacy_denylist.txt` 並開啟，請換成你的客戶關鍵字（客戶名稱 / 簡稱、主機名稱前綴、序號前綴、內部網段），一行一筆，`re:` 開頭為正規表示式。
   這個檔案已列入 `.gitignore`，只留在你的電腦；放在 repo 資料夾或它的上一層都可以（多個 repo 複本共用一份）。
2. 檢查範圍：目前版本的所有檔案與檔名，以及**每一個還沒推送的 commit**（含 commit 訊息、中途加入後來又刪掉的內容、改名過的檔案，以及 `.xlsx` / `.pcap` 這類二進位檔的檔名）。
3. 內建規則：不該提交的檔案類型（`.log` / `.conf` / `.cfg` / `.txt` / `.xlsx` / `.csv` / `.pcap` / 壓縮檔 / Git bundle / 資料庫檔 `.db` / 金鑰檔，`tests/fixtures/` 除外）、密碼與金鑰格式（GitHub Token、私鑰、Cisco type 7 / 6 / 5 / 8 / 9、VPN 預共享金鑰、SNMP community、TACACS / RADIUS key、FortiGate `ENC`、Aruba ciphertext）。
4. 找到的內容只顯示前 2 個字元，不會在畫面上再洩漏一次。

```bash
python tools/privacy_check.py                 # 檢查這次要推送的內容
python tools/privacy_check.py --all-history   # 稽核整個 Git 歷史
python tools/privacy_check.py --staged        # 只檢查已 git add 的內容
```

- 擋下時還沒推送：修改內容後 `git commit --amend`；多個 commit 時 `git reset --soft origin/main` 再重新 commit。
- 確定是假資料：在那一行加上註解 `privacy-check: ignore`。
- GitHub 對公開 Repo 預設開啟 push protection，但只認得 GitHub Token、雲端金鑰這類已知格式（[Push protection for users](https://docs.github.com/en/code-security/how-tos/secure-your-secrets/prevent-future-leaks/push-protection-for-users)），不會認得客戶名稱或 Cisco 密碼，所以本機檢查仍然需要。

### 已經推上 GitHub 怎麼辦

依 GitHub 官方 [Removing sensitive data from a repository](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository)：

1. **先當作已經外洩**：立刻更換洩漏的密碼、community、key、PSK。這一步最重要，清除歷史收不回別人已經 clone / fork 的副本。
2. 用 `git filter-repo --sensitive-data-removal --replace-text 清單.txt`（替換文字）或 `--invert-paths --path 檔案`（整個檔案移除）重寫歷史，再 `git push --force --mirror origin`。
3. 透過 GitHub Support 移除 Pull Request 等快取檢視（GitHub 只在換密碼無法降低風險時協助）。
4. 通知客戶 / 主管，依公司資安事件流程處理。

### 日常習慣

- **只用合成資料**：測試 Log、範例、截圖、程式註解一律用假資料（序號 `SN000000001`、MAC `aabb.cc00.0001`、IP `192.0.2.x` / `198.51.100.x` / `203.0.113.x`，見 [RFC 5737](https://www.rfc-editor.org/rfc/rfc5737)）。
- **分享 Log 前先去識別化**：寄給原廠、貼到論壇或 AI 對話前，先把 Hostname、IP、序號、密碼換掉；截圖也一樣（檔案總管、Excel、終端機畫面常常帶到主機名稱與 IP）。
- **設備端減少可還原的密碼**：Cisco 帳號改用 `secret`（type 8 / 9），RADIUS / TACACS key 改用 type 6（`password encryption aes`）；FortiGate 開 `private-data-encryption`，備份設定檔加密碼。
- **報表當機密文件**：維護報表、健康檢查報表、拓樸圖都含序號與 IP，存在公司核准的位置，寄送時加密壓縮。
- **GitHub 帳號**：開啟兩步驟驗證；推送用 Git Credential Manager 的瀏覽器登入，不要把 Token 寫進檔案或貼到任何對話。

---

## 開發與版本控制

```
Cisco_Log_Analysis.py          主程式（單一檔案，GUI / CLI / 網頁版共用）
tests/test_parsers.py          解析器單元測試
tests/test_compare.py          維護設備比對單元測試
tests/test_health.py           介面健康檢查單元測試
tests/make_interface_fixtures.py  產生介面健康檢查合成 Log（tests/fixtures/interfaces/）
tests/make_fiber_fixtures.py   產生光纖鏈路合成 Log（tests/fixtures/fiber/，兩端以 CDP / LLDP 配對）
tests/test_topology.py         拓樸解析單元測試
tests/test_config_diff.py      設定比對單元測試（樣本在 tests/fixtures/config_diff/old、new）
tests/make_topology_fixtures.py  產生拓樸合成 Log（tests/fixtures/topology/）
tests/make_topology_vpc_fixtures.py  產生 Spine-Leaf + vPC、HA 合成 Log（tests/fixtures/topology_vpc/、topology_ha/；--large 產生約 75 台的大型環境）
tests/test_logevents.py        Log 事件交叉分析單元測試
tests/make_logevent_fixtures.py  產生 Log 事件合成 Log（tests/fixtures/logevents/）
tests/test_privacy_check.py    推送前隱私檢查單元測試
tests/test_cli.py              CLI 錯誤處理單元測試（資料夾不存在、輸出路徑無法寫入）
tests/test_repo_tools.py       推送前同步 / 一鍵推送 / 建立版本 tag 單元測試
tests/bat_windows_test.py      兩個 .bat 的 Windows 實機情境測試（由 bat-test.yml 在 GitHub Actions 執行）
tests/compare_scenario.py      比對用的合成兩季情境（產生 tests/fixtures/compare_2026Q2/Q3.xlsx）
tests/fixtures/                合成測試 Log 與範例報表（不含客戶資料）
tests/compare_versions.py      新舊版本回歸比對（用真實 Log 在本機執行）
tests/test_robustness.py       穩定性單元測試：雜訊、壞掉的數字、單一欄位失敗、主控台編碼
tests/test_gui.py              GUI 測試：用真的視窗跑完五種功能與出錯情況（沒有畫面時略過）
tests/fuzz_logs.py             壞 Log 測試：把合成 Log 隨機弄壞，找出會當機 / 卡住的地方
tests/browser_check.py         拓樸圖與設定比對頁面的瀏覽器檢查（需要 playwright）
tests/browser_monkey.py        同樣兩個頁面的亂按測試：隨機操作，找出照步驟測不到的問題
tools/maintain.py              每週維護檢查：一個指令跑完全部檢查
web/index.html                 網頁版介面
web/worker.js                  網頁版 Module Web Worker（Pyodide 執行 Python）
web/sw.js                      網頁版 Service Worker（離線使用；版本號與檔案清單由 build_site.py 填入）
web/build_site.py              組出網頁版網站（Pyodide + wheel 自行託管）
web/tutorial.html              教學影片播放頁；影片、封面與 README 預覽圖在 web/tutorial/
web/smoke_test.cjs             網頁版煙霧測試（Node 模擬瀏覽器 Worker）
web/requirements-web.txt       網頁版使用的 wheel
build_exe.bat                  Windows 打包腳本
push_to_github.bat             一鍵 commit / tag / 推送（先跟 GitHub 同步；commit 訊息可含任何符號與中文）
push_release_tag.bat           手動發佈（平常不需要，GitHub 會自動發佈）：讀取 APP_VERSION 並推送對應的 vXX tag
tools/privacy_check.py         推送前隱私檢查（兩個 .bat 推送前自動執行）
tools/push.py                  一鍵推送的實際步驟（push_to_github.bat 執行）：同步 → commit → 隱私檢查 → tag → 推送
tools/repo_sync.py             推送前先跟 GitHub 同步（push_to_github.bat 自動執行）
tools/release_check.py         判斷要不要自動發佈 exe（GitHub Actions 執行）
tools/release_tag.py           建立版本 tag（push_release_tag.bat 自動執行）
privacy_denylist.example       客戶關鍵字清單範本（複製成 privacy_denylist.txt，不會提交）
.github/workflows/build.yml    CI：push 跑測試；main 的版本號變新且測試全部通過，自動打包 exe 並建立 Release
.github/workflows/pages.yml    CI：push 到 main 自動部署網頁版到 GitHub Pages
.github/workflows/bat-test.yml CI：Windows 實機跑全部測試（含 GUI）與兩個推送腳本、打包 exe
```

```bash
python tools/maintain.py --quick                              # 改完程式後的快速檢查（約 1 分鐘）
python tools/maintain.py                                      # 每週維護的完整檢查（約 10 分鐘）
python -m unittest discover -s tests -v                       # 只跑單元測試
python tests/compare_versions.py 舊版.py Cisco_Log_Analysis.py <真實Log資料夾>   # 改版回歸比對

python web/build_site.py _site                                # 組出網頁版
node --no-warnings web/smoke_test.cjs _site tests/fixtures    # 網頁版煙霧測試（含維護設備比對、介面健康檢查、拓樸解析、設定比對、Log 事件）
python tools/privacy_check.py                                 # 推送前隱私檢查

python tools/release_check.py                                 # 看目前的版本推上 main 後會不會自動發佈 exe
```

- **每週維護**：`python tools/maintain.py` 依序檢查語法、沒用的程式碼、單元測試（不同順序 / 時區 / 日期重複跑，找出有時會失敗的測試）、GUI、壞 Log、拓樸圖與網頁版，最後列出要處理的項目。只檢查、不改檔案。
- 網頁版已啟用（Repo **Settings → Pages → Source** 為 **GitHub Actions**）；fork 本專案時需自行開啟這項設定。
- 發佈新版本：改 `APP_VERSION` 與 CHANGELOG → push 到 main。網頁版自動更新；Linux 與 Windows 測試全部通過、exe 試跑正常後，自動建立 `vXX` tag 與 Release（約 5 分鐘）。版本號沒有變新就不會發佈；測試沒過也不會發佈，修好再推一次即可。自動發佈失敗時，可以雙擊 `push_release_tag.bat` 手動發佈。
- `push_to_github.bat` 會先執行 `tools/repo_sync.py`：GitHub 上有較新的 commit（例：在對話中直接推送的修正）時先快轉；你資料夾裡改過、但內容與 GitHub 最新版相同的檔案（例：從對話下載後覆蓋）視為已同步；內容不同的檔案不會被覆蓋，會列出來並停止。
- `push_release_tag.bat`：GitHub 已經有同名 tag 時不再推送（要發布新的修正請把 `APP_VERSION` 改成下一版）；只有本機有、但指向舊 commit 的 tag 會改建在目前的 commit。
- 第一次在新電腦推送時，Git 會要求登入 GitHub：請用瀏覽器登入（`git config --global credential.helper manager`），不要輸入帳號密碼；GitHub 已不接受密碼推送。
- 網頁版不需要另外改程式：只要 `analyze_folder` / `write_excel` / `build_sheets` / `compare_reports` / `write_compare_excel` / `compare_items` / `analyze_health` / `build_health` / `write_health_excel` / `health_items` / `build_topology` / `topology_html` / `analyze_config_diff` / `config_diff_html` 的介面不變，push 到 main 就會自動更新。

> ⚠️ 本 Repo 為公開專案，`.gitignore` 已排除 `*.log` / `*.conf` / `*.txt` / `*.xlsx`（`tests/fixtures/` 的合成資料除外），請勿提交客戶 Log 或報表；推送前的隱私檢查見[資安與隱私](#資安與隱私)。

版本紀錄見 [CHANGELOG.md](CHANGELOG.md)。

---

**TING CHEN** — Network Engineer
