# 版本紀錄

> 註：V19 起重新整理版號。2026/05 舊版 README 內的「V20～V24」是舊編號，與下列版本內容不同。

## V41

拓樸圖

- 編輯新增「拉 HA 線」：兩台畫成 HA 配對（橘色框），五個版面都排在一起；Log 只判斷到「可能是 HA（待確認）」的，拉線後變成已確認
- 設備類型、連線類型、版面與左側清單加註常用英文名稱（Firewall、Core / Spine、Distribution / Leaf、LAG / LACP…）
- 修正：手動加的設備第一次拖曳後，存檔重開的排版和當時畫面不同
- 修正：只剩「沒有連線的設備」時，左右樹狀的設備位置算成無限大，整張圖空白
- 修正：用右鍵、中鍵按設備或畫面會變成拖曳，觸控中斷後設備會黏著游標

設定比對

- 改用鍵盤左右方向鍵 ← / → 跳到上一處 / 下一處（剛用選單換設備時也可以）
- 修正：完整設定時切到「無法比對」的設備，再按跳轉鍵會出現 JavaScript 錯誤
- 標題的行數註明是「原始」行數：憑證、VLAN 清單會合併成一行顯示，所以和畫面列數不同

網頁版

- 修正：網站剛更新時頁面會自動重新整理，把已選好的設定比對資料夾、比對報表清掉
- 修正：分析失敗後換回上一批檔案，會一直顯示「請重新按一次」
- 修正：執行到一半中斷（例：記憶體不足）時停在執行中，按鈕不能再按

維護

- 新增亂按測試 `tests/browser_monkey.py`，併入每週維護

## V40

每週維護：讀檔與 System Log 的修正

- 修正：打指令時打錯字、按退格鍵改過的 Log（終端機記成「退格 + 空白 + 退格」），那個指令整個讀不到；`show version` 遇到時型號、序號、版本都沒有值，Stack 只剩一台。現在會還原成修正後的指令
- 修正：換行存成 CR CR LF 的 Log（換行被轉換兩次），每行中間多一行空白，介面設定讀不到，OOB IP 變成 `N/A`；AOS-CX 連 Hostname、型號、序號都沒有
- 修正：一行 Syslog 的年份不合理（時鐘沒設定的 `0001`、損毀的 `9999`）時，整個 System Log 欄位沒有值。現在這一行視為沒有日期，其他行照常排序
- 修正：最新一筆 Syslog 超過儲存格上限時，System Log 變成空白，看起來像沒有告警。現在截斷後照樣列出
- 正常的 Log 結果與 V39 完全相同

## V39

拓樸圖可以編輯

- 新增「編輯」：拉線、加設備、加註解，補上 Log 看不到的部分（關閉 CDP / LLDP、沒收 Log、電信線路）；手動加的以點劃線表示，和 Log 解析出來的分得清楚
- 「儲存 HTML」把位置、連線、設備、註解與目前的版面存在同一個檔案，重新開啟可以繼續改；Chrome / Edge 可直接更新原本的檔案。匯出 SVG 也包含編輯內容
- 「套用舊圖的編輯」：重新收 Log 解析後，用設備名稱把上次的編輯套到新的圖；這次 Log 已解析得到的連線不再用手動的
- 拖曳過的位置在換版面、篩選後會保留（以前篩選就會清掉），按「重新排列」才清除

設定比對

- 右側目前位置改成一條藍線，不顯示百分比、不擋住有改的標記；點在標記附近就會跳到那一處
- 按鍵說明改為「P鍵 跳到上一處 / N鍵 跳到下一處」

修正

- 沒有任何設備的拓樸圖，按「全部顯示」或搜尋會出現 JavaScript 錯誤

## V38

設定比對的操作與匯出

- 完整設定右側的位置條加寬，以藍色方塊與百分比標出目前看到哪裡，點一下或拖曳就能移動；上方藍色橫條同時顯示目前第幾列
- 設備清單改用搜尋欄旁的 `<<` / `>>` 收合
- 「上一處 / 下一處」那一條改成藍底；自己捲動之後，會從目前看到的位置往前 / 往後找，不再跳回上次那一處附近
- 新增「匯出」：選設備後輸出 Excel（總表＋改變明細）、PDF（左右對照）或 HTML（預設不附完整設定）

修正

- VLAN 清單有好幾處不同時，從第一個不同的地方整段標色；改為逐項比對，只標出不同的 VLAN

## V37

設定比對的顯示方式

- 新增「完整設定」：只取 `show running-config`，整份左右對齊、一起捲動，標出每一行有沒有改；可跳到上一處 / 下一處改變（按鈕、鍵盤 N / P、右側位置條）。原本的畫面改稱「只看改變」
- 左邊的設備清單可以收合，上方新增設備選單；收合與顯示方式會記住
- 修改的 VLAN 清單只標出不同的 VLAN，不再整段標色
- FortiGate 的 FortiToken `seed`、`reg-id` 也換成代號

## V36

設定比對

- 新增「設定比對」：選改前 / 改後兩個 Log 資料夾，列出每台設備的 running-config 改了什麼，左右對照，並標出需注意的改變（GUI、網頁版、CLI `--config-diff`）
- 依序號配對同一台設備，改 Hostname、更換 Stack 成員都配得到；NX-OS 折行的 VLAN 清單先展開再比，不會誤報
- 密碼、SNMP community、金鑰在比對前換成代號，輸出的 HTML 沒有原文；FortiGate 的 ENC 密碼與私鑰不比對

修正

- 終端機逐條輸入指令的 AOS-CX Log（`SW# show version`）判成 `Unknown`、沒有任何報表；改為看 `show version` 判斷，show tech 格式的結果不變

## V35

教學影片

- README 首頁新增教學影片（2 分鐘，中文旁白 + 字幕，9.5 MB）與六個步驟的說明；網頁版新增 `tutorial.html` 播放頁，可跳到想看的段落，頁尾有連結
- 影片不放進離線快取，只想用工具的人不必多下載；網頁版開到沒有快取的網址時改成先連網，沒有網路才回到首頁
- 修正（網頁版）：已經選好 Log 時，狀態文字還寫「請先選擇 Log」；改成「已選好 Log，請按「開始分析」」
- 解析引擎與報表沒有改變

自動發佈 exe

- 問題：exe 要另外推送版本 tag 才會打包，V26～V34 都沒有發佈，Release 一直停在 v25
- 改成 main 的 `APP_VERSION` 比已發佈的版本新，而且 Linux、Python 3.8、Windows 測試全部通過時，GitHub 自動打包 exe、建立 tag 與 Release
- 發佈前會實際執行 exe：產生維護報表、健康檢查報表、拓樸圖，並確認視窗能開啟；任何一項失敗就不發佈
- 新增 `tools/release_check.py` 判斷要不要發佈；版本還原成舊版時不會重新發佈舊程式

## V34

穩定性：當機與卡住的修正，並建立每週維護用的檢查

- 修正：Log 混到控制字元（例：終端機的嗶聲 `\x07`）時，整份 Excel 存不出來，同一批的其他設備也一起失敗。讀檔時清除；視窗標題等終端機控制碼也一併清掉
- 修正：某個欄位的數字壞掉（例：`5.0.0%`）時，整台設備從報表消失。現在只有該欄位沒有值，設備照樣列出，執行 Log 會寫是哪個欄位
- 修正：超長的單行（空白、數字、空行）會讓 WLC、交換器、AOS-CX、FortiGate、C1300 的解析卡住，最久 270 秒 → 不到 1 秒
- 修正（GUI）：存檔對話框或寫檔出錯後，視窗停在執行中、只能關掉；介面健康檢查失敗時連維護報表也沒有輸出；存檔對話框開著時看不到解析 Log
- 修正（CLI）：命令提示字元顯示不出來的字（英文版 Windows 的中文、特殊符號）會讓程式當掉；`--all` 剛好跨過整分鐘時，印出的檔名和實際不同
- 清理：刪除沒用的常數與欄位；程式檔頭的歷代版本摘要（和這份文件重複）；補上 53 個函式的說明，更新過時的註解
- 不穩定的測試：推送流程的測試在同一秒內把檔案改成一樣長的內容時，Git 可能看不出有改而失敗；改成每次寫檔的時間都不同
- 新增 `tools/maintain.py`（一個指令跑完全部檢查）、`tests/fuzz_logs.py`（壞 Log 測試）、`tests/browser_check.py`（拓樸圖瀏覽器檢查）、GUI 測試；CI 加跑 Python 3.8 / 3.13 與 Windows
- 測試：全部 218 → 237 個

## V33

拓樸圖操作與線的畫法（使用者回饋：資訊卡太寬、線交叉時看不出是不是同一條、點設備後要自己找位置）

- 線交叉：兩條不同的線只是交叉時，上層的線在交叉點拱起來（像電路圖的跨線）；連續跨好幾條時畫成一座橋。五個版面與點選後的黃線都適用，拖曳時即時更新，匯出的 SVG 也有。主幹與分支相接的地方不會拱
- 點設備後畫面平滑移到以它為中心（扣掉資訊卡的寬度），縮放不變；資訊卡裡點對端也一樣
- 上下左右鍵移動畫面：按一下移一小段、按住連續移動、Shift 加快；在搜尋框打字時不作用
- 資訊卡寬度縮小 1/3（440 → 294 px）：對端名稱與 port、Po 與 vPC 編號改成上下兩行，長名稱自動換行
- 圖例右下角拿掉工具名稱與版本（改放在 HTML 的 meta），加上拱形的說明
- 修正：設備拖走後留下沒有接任何東西的線、空的色框；區塊圖的設備拖出群組後沒有線，改成直接接回它的上層，群組標示的台數與線數跟著扣
- 測試：新增 1 個（全部 217 → 218 個）

## V32

System Log 欄位排序（使用者回饋：時間跳來跳去，應該由最新排到最舊）

- 維護報表的 System Log 一律由新到舊，最新的在最上面；適用所有平台（IOS / IOS-XE、NX-OS、C9800、AireOS、C1300、AOS-CX、FortiGate）
- 原因：以前照檔案裡出現的順序合併，`show logging` 後面接 `show logging nvram`（更早的紀錄）時，2026 年後面又從 2024 年開始。改成每個指令輸出分段、依時間合併
- 修正：每台保留 200 筆、單格 32,000 字的上限以前依檔案位置計算，可能丟掉最近的紀錄、留下舊的；改為捨棄時間最舊的
- IOS / AireOS 沒有年份：以 `show clock` 為基準（沒有就用現在），每段由新往舊推算，跨年與隔年的紀錄都排得對；沒有日期的行跟著前一筆
- 兩季比對的「System Log（新增告警）」只列前 5 筆時，改列最新的 5 筆
- 測試：新增 7 個（全部 210 → 217 個）

## V31

vPC / Port-channel 圖樣改版（使用者回饋：圖例有 vPC 圖樣、圖上卻找不到；邏輯簡圖的 Leaf 太簡略；點選後的黃線看不出是 Port-channel）

- 五個版面用同一種畫法：兩台匯聚各一條線，進交換器前併攏，用環框起來 = 同一組 Port-channel；環加大並標 `vPC ×台數`；圖例改成和圖上完全一樣
- 邏輯簡圖：防火牆、核心、匯聚每台都畫，標 vPC Domain、peer-link、HA；只有存取交換器合成一張卡
- 區塊圖：補上匯聚到每一組存取交換器的線與環（以前只用外框表示），每組存取各有自己的框與標題
- 左右樹狀、放射狀：環加大；放射狀補上環（以前沒有）
- 點選設備的黃線：同一組 Port-channel 用環框起來並標 vPC / Po 編號、協定、成員數；點合併的存取交換器卡片、點連線也會變黃；接很多台的設備改成把圖上的線變黃，不再疊幾十條斜線
- WLC、WAN 交換器以同一組 Port-channel 接到兩台匯聚時，兩條線用同一個環框起來（以前各畫一個環）
- peer-link 加上環；兩台之間沒有綁進 peer-link 的線另外畫虛線，由 `show vpc peer-keepalive` 或設定的 source IP 確認是 keepalive 時標示
- 串接的交換器在區塊圖標「↳ 接 哪一台」；資訊卡的表格在名稱很長時不再超出邊界
- 測試：keepalive 判斷（全部 209 → 210 個）

## V30

拓樸圖改版（使用者回饋：排版雜亂、功能區塊不清楚、線上文字被設備遮住、拖曳後沒有復原、看不出防火牆 HA）

操作

- 上方只留標題、搜尋、復原 / 重做、全部顯示、重新排列、清單、匯出；版面、類別開關、提醒移到左側面板，分成版面 / 網路設備 / 端點 / 連線 / 提醒五區
- 復原 / 重做（Ctrl+Z / Ctrl+Y、圖左上角「放回原位」）：拖曳後復原位置，縮放不變；換版面、篩選、調整層級、重新排列都可復原
- 「重新排列」不再改變縮放；拖曳中的設備放到最上層；開關端點與連線時保留縮放與拖曳位置
- 「只看這台和相連設備」；資訊卡打開時「全部顯示」會扣掉資訊卡的寬度

排版

- 功能區塊加上有底色的標題：各層、防火牆、無線控制器、WAN 交換器、其他據點 / 電信、每一組存取交換器（依上行方式）
- 欄與欄的間距依線上文字的長度決定；文字會避開設備、標題與其他文字；區塊圖的防火牆上行走空隙，不從設備後面穿過去；核心層讓開防火牆直接接匯聚的線
- 掛在匯聚下面的 vPC 交換器（雙層 vPC）畫成一對並標 Domain、peer-link，另成一組

判斷

- 防火牆 HA：`get system ha status` 成員名單確認；沒有名單時依型號、管理 IP、名稱推測並標「可能是 HA（待確認）」；有開 HA 但看不出對端時提醒要加收的指令
- C9800 HA SSO 備機（名稱-stby）併回主機，不再多畫一台；FortiGate 沒有鄰居資料時，連線不再畫成「只有一端回報」的虛線
- 提醒：找不到 vPC 對端、同一個 vPC Domain ID 用在兩組以上（Cisco 116271）
- 別的據點的核心（沒有 Log、只接在 WAN 交換器後面）歸在「其他據點 / 電信」，不再放進核心層；名稱去掉網域、LLDP 的長描述只留型號
- 只看到一台上層的 vPC 不再寫成「vPC 雙上行」；存取交換器同時接防火牆與 WLC 時，WLC 不算上行

測試

- 新增 `tests/fixtures/topology_ha/`（4 份合成 Log）；拓樸測試 37 → 45 個（全部 201 → 209 個）；網頁版煙霧測試涵蓋 HA

## V29

拓樸解析改版（使用者回饋：設備一多就看不懂，還畫進一堆只有 MAC 的設備）

問題修正

- 同廠牌的不同電腦被併成同一台：鄰居名稱以第一個「.」切開比對，`aabb.cc10.0001` 只剩 `aabb`，圖上會出現一個 MAC 連到幾十台交換器；Cisco 預設名稱的 AP（`APxxxx.xxxx.xxxx`）、帶「.」的未收 Log 設備也一樣。改以完整 MAC / 完整名稱判斷
- 只有 MAC（沒有名稱、平台、描述）的鄰居不再畫進圖，列在「清單」；NX-OS LLDP 沒送的欄位印 `null`，不再當成名稱
- mgmt0 / Gi0/0 管理線與業務線分開，預設不顯示：管理交換器接到每一台設備，會把整張圖連成一團，也會被誤認成核心
- VMware / Linux / Windows 主機宣告 Bridge 能力時不再當成交換器；沒設定名稱、都叫 Switch 的設備不再併成一台
- 主機名稱剛好湊滿 12 個十六進位字元（例：`LAB-FACADE-12-34`）不再被當成 MAC
- 同一個 port 上 CDP 與 LLDP 回報的是同一台（對端 port 寫法不同）時合併，不重複計算

新功能

- Port-channel：解析 `show etherchannel summary` / `show port-channel summary` / running-config / `show interfaces`，同一組 Po 畫成一條並標兩端 Po 編號、LACP / PAgP / 靜態、成員數
- vPC（`show vpc`、running-config）與 AOS-CX VSX：兩台畫成一對，標 Domain、peer-link；存取交換器標 vPC 編號
- 需注意新增：Port-channel 成員沒有綁定、vPC down、只有一端設 Port-channel
- 五種版面：三層式架構（預設）、邏輯簡圖、區塊圖、左右樹狀、放射狀
- 每一類設備各一個開關；層級自動判斷（名稱 → 型號 → 連線位置），可在資訊卡手動調整
- 點設備時畫出它實際的每一條線與兩端 port；清單可複製到 Excel；搜尋支援 MAC
- 網頁版：有新版本而且還沒選檔案時自動換成新版（之前要手動重新整理，容易一直用到舊版）

測試

- 新增 `tests/make_topology_vpc_fixtures.py` 與 6 份合成 Log；拓樸測試 18 → 37 個（全部 182 → 201 個）；網頁版煙霧測試涵蓋 vPC / Port-channel

## V28

新功能：Log 事件（show logging 交叉分析）

- 介面健康檢查報表新增「Log 事件」「Log 事件統計」「Log 事件規則」三個分頁；維護報表不變
- 一列 = 一台設備 × 一種事件 × 一個對象，同類 Log 合併成次數與第一次 / 最後一次；每台最多 20 列，其餘併成「其他事件」
- 依訊息代碼比對、不看嚴重度數字，等級 5 的重要訊息也會列出：介面 up/down（`%LINEPROTO-5-UPDOWN`、NX-OS `%ETHPORT-5-IF_DOWN_*`）、路由鄰居（`%OSPF-5-ADJCHG`、`%DUAL-5-NBRCHANGE`、`%BGP-5-ADJCHANGE`、NX-OS `%OSPF-5-ADJCHANGE`、`%EIGRP-5-NBRCHANGE_DUAL`）、`%HSRP-5-STATECHANGE`、`%SPANTREE-5-ROOTCHANGE`、`%SFF8472-5-THRESHOLD_VIOLATION`、`%SYS-5-RESTART` / `RELOAD`、`%ILPOWER-5-ILPOWER_POWER_DENY`
- 交叉比對：
  - 介面反覆 Up/Down：介面健康（CRC / 光功率 / 目前狀態，兩端任一端有錯誤都算）、CDP / LLDP 對端同時間（≤ 3 秒）的 Log、事件前 5 分鐘內的設定變更 / shutdown（人為操作）
  - 路由鄰居中斷：CDP 鄰居 IP 對到實體 port，前後 60 秒內是否有介面 down；Hello 逾時時附 CPU 使用率
  - HSRP 閘道切換：同時間的介面中斷與路由鄰居中斷
  - MAC flapping：拓樸判斷兩個 port 接 AP（無線漫遊）或交換器（疑似迴圈）
  - err-disable / 光模組 / 電源：與介面健康檢查、維護報表的目前狀態比對（仍異常 / 已恢復 / 未接線）
  - Native VLAN / Duplex 不一致：拓樸解析與對端 Log
  - 重開機 / Stack / HA：show version uptime、Last reload reason、reload 指令；開機時的 Stack 訊息併入重開機
- 雜訊控制（不列的都在統計頁記次數）：
  - IOS 同一次斷線的 `%LINK-3-UPDOWN` 與 `%LINEPROTO-5-UPDOWN` 只算一次；Vlan / Loopback 的 LINEPROTO 只當證據；shutdown 後 5 秒內的 line protocol down 不算
  - NX-OS `%ETHPORT-5-IF_DOWN_<原因>` 依 Cisco NX-OS System Messages Reference 分流：LINK_FAILURE 等實體斷線才算介面中斷、ADMIN_DOWN 等算人為操作、SUSPENDED* 另列「Port-channel 成員暫停」、INITIALIZING / MODULE_REMOVED 等系統狀態只計數；NX-OS 光模組 `IF_SFP_*` / `IF_XCVR_*` 訊息併入光模組告警
  - 本機重開機 / Stack 成員異動時的中斷併入重開機列；全部發生在對端重開機時的中斷不列
  - 一般 port 只在 10 分鐘內 down ≥ 3 次才列（電腦開關機不列）；認證失敗同一來源 ≥ 10 次才列
- Log 事件統計：Log 時間範圍、時間同步（`*` / `.` 前綴）、緩衝區是否已覆蓋（`Buffer logging: … messages logged`）、設定變更次數
- IOS 沒有年份時以 `show clock` 的年份推算（含跨年）；收集指令加入 `show clock`
- 第一版支援 Cisco IOS / IOS-XE（含 C9800）與 NX-OS；其他平台在統計頁標示
- 網頁版介面健康檢查結果多一個「Log 事件」標籤（嚴重 / 警告數）

程式檢視修正

- Log 事件：只有 uptime 時間戳記（`1w2d:`）或同一秒內重複的相同訊息，之前會被當成重複行只算一次，造成次數偏低；改為同一份 Log 只略過「序號也相同」的重複行，`show logging` 與 `show logging logfile`、HA 兩份 Log 之間取各份最多的次數（同一事件不重複計算）
- Log 事件：抓不到 Hostname（Unknown）的不同設備不再合併成同一台
- 同一個序號出現在不同檔案（同一台設備收了兩次、或複製了一份）：Log 視窗提醒「報表會列兩次」，不自動刪除
- 網頁版：同一批檔案再拖放 / 選擇一次不會重複加入（同檔名、大小、修改時間）；Python 錯誤在狀態列只顯示最後一行、完整內容寫進 Log 視窗；比對失敗時也清掉暫存的兩份報表
- CLI：Log 資料夾不存在、輸出資料夾不存在或檔案被 Excel 開著時顯示錯誤訊息（不再丟出 Traceback）；`--health` / `--topology` / `--all` / `-o` 沒帶資料夾時提示；資料夾內沒有 Log 時提醒
- GUI：背景執行緒不再讀取 Tk 變數（開始時在主執行緒記下資料夾與勾選狀態）；拓樸圖以正確編碼的 file:// 網址開啟（中文 / 空白路徑）
- 推送前隱私檢查補三個漏洞：二進位檔（`.xlsx` / `.pcap`）在 patch 裡沒有 `+++` 行、改名或複製的檔案、已 `git add -f` 的二進位檔，之前都不會被檔案類型 / 檔名規則擋下；改用 `git diff-tree --name-only --no-renames` 另外檢查檔名，並加入 `.db` / `.sqlite`
- 移除誤提交的 `.coverage`（測試覆蓋率資料庫，只含程式路徑），並加入 `.gitignore`
- GitHub Actions 最小權限：預設 `contents: read`，只有建立 Release 的工作有寫入權
- 設備名稱比對：兩個名稱都帶「.」時只比完整名稱。之前用第一段比對，`TPE.F3.SW01` 與 `TPE.F3.SW02` 這類命名會在拓樸圖被併成同一台、光纖兩端與 Log 事件對端也可能對錯；沒帶網域的名稱對到多台時不配對（`HostIndex`）
- Log 事件：`show logging` 與 `show logging logfile` 各自推算年份後再合併（跨年的 logfile 不會被算成未來的日期）
- GUI：「分析 Log」同時產出介面健康檢查報表時，同名檔已存在（或正被 Excel 開著）改存成「名稱 (2).xlsx」；只有健康檢查報表寫入失敗時，訊息會說明維護報表已存好
- `push_to_github.bat`：步驟改由 `tools/push.py` 執行（雙擊方式與畫面問答不變）。commit 訊息由 Python 讀取、寫進暫存檔交給 `git commit -F`，含 `"` `&` `|` `<` `>` `^` `%` `!` 括號與中文都不會出錯（之前含 `"` 會中斷、tag 欄位含 `&` 會被當成指令執行）；tag 只接受 `v` + 數字；沒有變更時略過 commit；不在 main 分支時停止；推送前先執行 `tools/repo_sync.py` 跟 GitHub 同步
- `push_release_tag.bat`：改由 `tools/release_tag.py` 建立 tag。GitHub 已發布同名 tag 時不再推送；只在本機、指向舊 commit 的 tag 改建在目前的 commit（之前會把舊 commit 的 tag 推上去，exe 用的是舊程式）
- 新增 Windows 實機測試 `.github/workflows/bat-test.yml`：用暫存的本機 bare repo 當 GitHub，跑 9 個推送情境（雙擊 .bat → 畫面輸入 → 檢查 GitHub 上的結果）
- `push_to_github.bat` / `build_exe.bat` 改成純英文、不切換頁碼（`chcp 65001`）：Windows 實機測試中，含中文的舊版 `push_to_github.bat` 一執行就解析錯誤（`'"' is not recognized`、`& was unexpected at this time`，exit 255）；中文提示改由 `tools/push.py` 顯示。`bat-test.yml` 也實際執行 `build_exe.bat` 打包 exe

測試

- 新增 `tests/make_logevent_fixtures.py` 與 4 份合成 Log（IOS-XE ×3、NX-OS）、22 個 Log 事件測試（130 → 152 個測試）；網頁版煙霧測試涵蓋 Log 事件
- 程式檢視：新增 Log 重複行 / 合併、同一台設備兩份 Log、隱私檢查（二進位檔、改名）、CLI 錯誤處理、設備名稱比對、推送前同步、一鍵推送與版本 tag 測試（152 → 182 個測試）

## V27

新功能：拓樸解析（依 CDP / LLDP 鄰居畫出網路拓樸圖）

- 讀取 `show cdp neighbors detail` / `show lldp neighbors detail`（IOS / IOS-XE / C9800 / NX-OS）、AireOS 與 C1300 `show cdp neighbors detail`、AOS-CX `show lldp neighbor-info detail`（或表格）；FortiGate 目前不解析鄰居（由對端交換器的 LLDP 帶出連線）
- 有 Log 的設備以主機名稱或序號合併成一個節點（Stack / HA 成員合在一起）；對端名稱是 MAC / 序號（沒設 System Name）時才改用 IP / MAC 對設備，避免 IP 相同的不同設備被誤併
- 同一條線兩端都回報只畫一次，同一對設備的多條線合成一組；兩端 CDP 宣告的 Native VLAN / Duplex 不一致標成「注意」；只有一端回報時提示另一台要補收的指令
- 沒有 Log 的鄰居依 CDP Capabilities / LLDP 能力代碼與平台判斷類型（交換器、路由器、防火牆、無線控制器、AP、IP 電話、終端）；只接在同一台的 AP / 電話 / 終端收合成「AP ×4」這類群組，可一鍵展開
- 拓樸圖是單一 HTML 檔（不連外、不需安裝），點設備顯示型號 / 序號 / 版本 / 管理 IP / 類型 / 來源檔，點連線顯示兩端 port 與協定；可拖曳、縮放、搜尋設備、列出全部連線（可複製）、匯出 SVG；深淺色模式
- GUI 新增「拓樸解析」模式（存檔後自動用瀏覽器開啟）；網頁版新增「拓樸解析」標籤頁（頁內直接顯示，可另開或下載）；CLI `--topology`

效能與操作

- 「分析 Log」可勾選「同時產出介面健康檢查報表」（預設勾選）：解析一次，兩份報表一起存；網頁版兩份都可下載，健康檢查結果同時顯示在「介面健康檢查」頁
- 同一批檔案沒有變動（檔名、大小、修改時間相同）時，切換到介面健康檢查 / 拓樸解析會沿用上次的解析結果，不再重新解析
- CLI `--all`：解析一次，同時輸出維護報表、介面健康檢查報表與拓樸圖

網頁版離線使用

- 加入 Service Worker：第一次開啟後整個網站（含 Pyodide 執行環境）存進瀏覽器，之後沒有網路也能開啟與分析；右上角顯示「已可離線使用」
- 有新版本時背景下載，完成後顯示「已下載新版本，重新整理頁面即可使用」；快取依網站內容的雜湊值區分版本，舊版快取自動清除

資安：推送前隱私檢查

- 新增 `tools/privacy_check.py`，`push_to_github.bat` / `push_release_tag.bat` 推送前自動執行，沒通過就停止推送（不會建立 tag）
- 檢查目前版本的所有檔案與每一個尚未推送的 commit（含 commit 訊息與後來又刪掉的內容）：客戶關鍵字（本機 `privacy_denylist.txt`，已列入 `.gitignore`，不會提交）、不該提交的檔案類型（Log / 設定檔 / 報表 / 封包 / 金鑰，`tests/fixtures/` 除外）、密碼與金鑰格式（GitHub Token、私鑰、Cisco type 7 / 5 / 8 / 9、SNMP community、TACACS / RADIUS key、FortiGate `ENC`、Aruba ciphertext）
- 找到的內容只顯示前 2 個字元，避免在畫面再洩漏一次；`--all-history` 可稽核整個 Git 歷史，`--staged` 只檢查已 `git add` 的內容
- CI 也會跑內建規則（不含客戶關鍵字）
- 移除程式註解與文件中的客戶名稱，並以 git filter-repo 改寫 Git 歷史（v22～v25 的 tag 一併更新），舊 commit 也不再含客戶名稱
- `.gitignore` 與隱私檢查加入 `*.bundle`

測試

- 新增 `tests/make_topology_fixtures.py` 與 7 份拓樸合成 Log（IOS-XE Stack ×4、AOS-CX、C1300、FortiGate HA）、16 個拓樸測試與 9 個隱私檢查測試（105 → 130 個測試）；網頁版煙霧測試涵蓋拓樸解析與解析結果沿用

## V26

網頁版：選擇 Log 後可在檔案清單挑選要分析的檔案

- 檔案清單每個檔案前有勾選框，預設全選；取消勾選的檔案不會送去「分析 Log」與「介面健康檢查」
- 「Select All」：不是全選時點一下全選，已全選時再點一下全不選；部分勾選時顯示半選狀態
- 按住 Shift 點選可一次勾選 / 取消一段；已選數量顯示「已選 57 / 59 個 Log（大小）」，全部取消時「開始分析」「開始檢查」不能按

介面健康檢查：光纖鏈路（對端損耗）與 Rx 餘裕

- 解析 CDP / LLDP 鄰居：Cisco IOS / NX-OS `show cdp neighbors detail`、`show lldp neighbors detail`，AOS-CX `show lldp neighbor-info detail`（或表格）；CDP Device ID 的網域與 NX-OS「(序號)」會去掉後再對 Hostname
- 兩端 Log 都放入時把光纖兩端配成一對（只有一端回報鄰居也行），算兩個方向的鏈路損耗（對端 Tx − 本端 Rx）
- Rx 異常時依對端 Tx 判斷：對端 Tx 正常 → 問題在光纖路徑（接頭、跳線、配線架、彎折）；對端 Tx 也異常 → 先處理對端光模組（Cisco 226619）；對端 Log 沒放入時提示要補哪一台
- 新規則「光模組 Rx 餘裕不足」（注意）：已連線、Rx 還沒到 Low Warn 但只差不到 3 dB（Cisco 27042 系統餘裕約 3 dB）；模組沒提供門檻時不判斷
- 報表新增「光纖鏈路」分頁；介面明細加 Rx 餘裕 / 對端 / 對端 Tx / 鏈路損耗；網頁版問題介面顯示對端
- 新增 `tests/make_fiber_fixtures.py` 與 fiber 合成 Log（IOS-XE ×2 + AOS-CX）、9 個測試（96 → 105 個測試）；網頁版煙霧測試涵蓋光纖鏈路

維護

- GitHub Actions 升級到 Node 24 版本（checkout / setup-python / setup-node / upload-artifact v6、upload-pages-artifact / deploy-pages v5、action-gh-release v3），消除「Node.js 20 is deprecated」警告
- 網頁版執行環境 Pyodide 314.0.7 → 314.0.8

## V25

新功能：介面健康檢查優化（光模組檢查、與上季比對）

- 光模組檢查（DOM）：IOS-XE `show interfaces transceiver detail`、NX-OS `show interface transceiver details`、AOS-CX `show interface transceiver detail`、C1300 `show fiber-ports optical-transceiver`、FortiGate `get system interface transceiver`；依模組自帶的 Alarm（嚴重）/ Warning（警告）門檻與旗標判定，光功率只判已連線的 port；介面明細加上 Rx / Tx 光功率與模組溫度
- 介面健康比對：上季 / 本季兩份健康檢查報表相減，以 Serial Number 配對設備，偵測計數器重設（重開機 / clear counters），分出持續增加 / 新出現 / 仍存在 / 未再增加 / 已改善；「維護設備比對」入口與 CLI `--compare` 依報表內容自動判斷種類；網頁版健康檢查結果可一鍵「與上季比對」
- 健康檢查報表：摘要加 Serial Number，介面明細加 Output 封包 / Output bytes / Stomped CRC；沒有計數器的介面留空白（不寫 0）
- 網頁版健康檢查設備清單的標題列改為與「開始檢查」按鈕同色（深淺色模式各自對應）
- 「維護設備比對」分頁 / GUI 比對模式說明改為可放維護報表或介面健康檢查報表；比對結果的狀態列與標籤依報表種類顯示
- 新增光模組 fixture（5 個平台）與 12 個測試（79 → 91 個測試）；網頁版煙霧測試涵蓋介面健康比對；維護報表輸出與 V24 逐格相同

FortiGate 修正（以真實 FG-201F HA 叢集的 `execute tac report` Log 與 `.conf` 驗證）：

- 讀取 `execute tac report` 的「`### 指令`」區段（與提示符一起建索引）：`get system performance status` 只在 TAC 內時，CPU / Memory / Uptime / Sessions 原本是 N/A
- HA 成員多讀 `diagnose sys ha status`（`序號: Primary, serialno_prio=…, usr_priority=…, hostname=…`；TAC 只收這個、沒有 `get system ha status`）：原本只列出本機，現在列出對端序號；HA Status 寫 priority，對端 hostname 與本機不同時一併寫出（FGCP 不同步 hostname）
- 對端機箱的 Uptime / Last Reboot / Sessions 改為 N/A（原本沿用本機的值）
- `.conf`：依 `config system ha` 的 `set mode` 顯示 HA (a-p)（原本一律 Standalone）；OOB IP 略過仍是出廠 IP 192.168.1.99、`set status down` 的介面，並優先非 WAN 角色、同時開放 https + ssh 的介面；型號用 `config system global` 的 alias（與首行代碼對得上才用，例：FG201F → FortiGate-201F）
- 同一台的 `.conf`（沒有序號）與 CLI Log 一起放進資料夾時，以 Hostname 併入 CLI 那一列，不再重複列出
- 環境：支援 `execute sensor detail` 的 `Alarm : Yes`；FortiGate 的 `command parse error` / `Command fail. Return code` 視為指令錯誤
- 介面健康檢查：支援 igb 驅動沒有冒號的 `Rx_CRC_Errors       0` 格式（mgmt / ha port）；讀 TAC 內的 `get hardware nic <port>`；有 `get system interface physical` 時只列實體介面（不列 lan 硬體交換器、npu0_vlink）
- 修正：介面健康檢查同 Hostname 只留第一份，`.conf` 排序在 Log 前面時會把有介面資料的 Log 蓋掉
- 新增 FortiGate TAC 合成 Log / `.conf`（假資料）與 5 個測試（91 → 96 個測試）

## V24

新功能：介面健康檢查（依各家官方文件判斷每個實體介面）

- 支援 Cisco IOS / IOS-XE Switch（含 Stack）、C9800、NX-OS；解析 `show interfaces`、`show interfaces status`、`show interfaces counters errors`，err-disabled 原因取自 status err-disabled / errdisable recovery / Log
- 支援 Aruba AOS-CX（`show interface` 新舊兩種格式、`show interface brief`）、Cisco C1300（`show interfaces status` / `counters` / `show errdisable interfaces`）、FortiGate（`get system interface physical`、`diagnose hardware deviceinfo nic <port>`）、AireOS（`show port summary`、`show stats port summary / detailed <port>`，也讀 show tech-support 內的 Show port summary）；各平台轉成相同計數器後套同一組規則
- 判斷：err-disabled（嚴重）、曾 err-disabled 已恢復（注意）、半雙工、全雙工出現 collisions、CRC / FCS / Runts / Align / Symbol（依比例分級）、NX-OS Stomped CRC、Giants、緩衝不足、Output errors、Output drops（C9000 以 bytes 計）；notconnect / 管理性關閉不判定
- Link down 次數改為僅供參考（不判定）：Log 期間不一定、終端關機 / 省電也會 down；真正的 flap 由 link-flap err-disable（Cisco 預設 10 秒 5 次）判斷
- 只有介面狀態、沒有計數器的設備會註明要補收的指令
- 報表：摘要（Hostname 超連結）、問題介面、介面明細（每台可收合）、判斷規則、平台與指令（附官方文件連結）
- 網頁版設備清單加上標題列（Hostname / OOB IP / 問題 / 介面 / 最主要問題），捲動時固定在上方；收集指令說明可展開
- 修正：show tech 區段標頭 Regex 會把「---------- ------------ ----------」表格虛線誤判成新區段（C1300 show interfaces counters 等表格）
- GUI 新增第三個模式「介面健康檢查」；網頁版新增標籤頁（`#health`，與分析 Log 共用選好的 Log，點設備展開問題介面）；CLI 新增 `--health`
- 收集指令新增介面相關指令（README）；新增 `push_release_tag.bat`（自動讀取版本號推送 tag）
- 新增 6 個平台的介面合成 Log（依官方文件格式）與 23 個測試（56 → 79 個測試）；網頁版煙霧測試涵蓋介面健康檢查；維護報表輸出與 V23 逐格相同

## V23

新功能：維護設備比對（上季 / 本季兩份維護報表 → 差異報表）

- 以 Serial Number 配對；Stack / HA 的「○」先補成首列的值再比對，共用欄位只在首列比較
- 判定：新增設備、移除設備、換機、Stack 成員換新 / 新增 / 移除、HA 機箱換新、AP 換機、改名
- 欄位異動：Model、OOB IP、Firmware、HA Role、Fan / Power Status、System Log 新增告警；以台數計
- 沒有序號或序號重複時，改用 Hostname + Model 配對並列入「需人工確認」
- 比對報表第一頁「設備總表」：本季完整設備 + AP，移除的設備列在最下方；顏色沿用原本的 VBA 對帳規則
  （新增淡綠整列、移除淡紅整列、換機只標 SN 深紅、異動格子淺黃並以註解記錄上季值、需確認橘黃），表頭固定並開啟篩選
- 摘要改為 1～6 條列（序號相符 / 換機 / 移除 / 新增 / 欄位異動 / 需人工確認），其後為各明細分頁（無差異寫「無」）
- 修正 AireOS 2504 風扇誤判為異常：2504 的 `show sysinfo`「Fan Status」顯示轉速（例：`3500 rpm`），V22 只認 `OK`；改為轉速 > 0 正常、0 rpm 異常
- 讀檔強化：自動判斷 UTF-16（Windows PowerShell 5 的 `>` / `Out-File` 預設）、UTF-8、Big5；清除 `--More--` 分頁殘留、退格字元與色彩控制碼（V22 讀 UTF-16 Log 全部變成 Unknown；沒下 `terminal length 0` 時部分欄位讀錯）
- 指令縮寫允許 1 個字母（`sh ip int b`）：設備會拒絕有歧義的縮寫，接受的就一定唯一
- GUI 新增「分析 Log / 維護設備比對」切換；網頁版新增標籤頁（網址 `#compare`）；CLI 新增 `--compare`、`--compare-with`
- 新增合成兩季範例報表 `tests/fixtures/compare_2026Q2/Q3.xlsx` 與 18 個比對測試（29 → 56 個測試）；網頁版煙霧測試涵蓋比對

## V22

依 Cisco / HPE Aruba 官方文件的指令輸出與狀態值比對，修正環境狀態漏判：

- 環境異常關鍵字改為字首比對：Failure / Failed / Faulty 也算異常（V21 只認完整單字 FAIL / FAULT）
- NX-OS：電源 `Shutdown` 判為異常、`Fan_in_PSn` 歸類為電源；修正 N3K 風扇列 `Fan-1 …` 被誤認為區段標頭而略過
- AireOS：電源改看 show sysinfo 的 `Power Supply N ... Present, OK`（V21 只看溫度）；sysinfo 沒有 CPU 欄位時改取 `show cpu`
- Aruba：PSU `Warning` 判為異常、`Absent`（插槽未安裝）不再判為異常；風扇同時檢查 Fan tray
- 新增 IOS Stack、NX-OS、AireOS、C1300 合成測試資料與單元測試（7 → 29 個測試）
- 新增網頁版（GitHub Pages + Pyodide，瀏覽器內解析、Log 不上傳），push 到 main 自動部署
- 新增 `tests/compare_versions.py`：新舊版本以真實 Log 逐欄比對
- README 整理為三種使用方式：exe、Python 原始碼、網頁版

## V21

- 移除 pandas 依賴，Excel 改由 openpyxl 直接寫入（輸出逐格與 V20 相同），exe 由約 60 MB 降到約 7~10 MB、啟動更快
- 程式註解中的範例資料全部改為假資料；Git 歷史中的 V18 同步去識別化
- 新增 push_to_github.bat 一鍵推送

## V20

- 新增 FortiGate 解析器：支援 `.conf` 備份檔與 CLI 輸出；HA 叢集兩台各一列，依序號跨檔去重
- Aruba 加強：VSF 堆疊成員各一列、Active / Primary / Secondary 映像、Uptime、上次重開機原因、最高溫、Port Up/Total、NTP、Core Dump
- Excel：偵測到 Aruba / FortiGate 時自動新增「Aruba Info」「Fortigate Info」分頁
- 新增單元測試（合成 fixtures）、PyInstaller 打包腳本、GitHub Actions 自動建置 exe

## V19

- C9800 HA SSO 判定：兩台機箱各一列、HA Role 欄、Active / Standby Log 自動合併、OOB IP 改取 WMI
- 架構重構：CommandIndex 一次掃描建索引、支援 Cisco 指令縮寫、解析引擎與 GUI 分離（可 CLI 執行）
- 效能：提示符錨定行首，消除 Aruba show tech 41 萬字元單行造成的 O(n²) Regex 回溯
- 管理 IP：逐介面解析（不再跨介面誤抓），新增「檔名中的 IP」與「預設路由所在網段」判斷
- Excel：AP Info / WLC Info / Switch Info 最後一欄新增 Source File
- Catalyst Memory 優先序：`show processes memory platform sorted` → `sorted` → `| i Pool Total`
- System Log 保留時間戳記；單格限制 32,000 字元以符合 Excel 上限
- 修正：AireOS 誤判、縮寫環境指令讀不到（PSU 故障被顯示為正常）、NX-OS MAC、跨介面誤抓 IP、Tk 執行緒安全

## V18

- NX-OS 判定修正；WLC CPU 指令單複數相容
