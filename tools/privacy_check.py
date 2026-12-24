"""
推送前隱私檢查（V27）：公開 Repo 推送前，確認沒有客戶資料、密碼或金鑰會被推上 GitHub。
push_to_github.bat / push_release_tag.bat 推送前會自動執行；也可以手動執行：

    python tools/privacy_check.py                 檢查這次要推送的內容（預設）
    python tools/privacy_check.py --all-history   稽核整個 Git 歷史（每一個 commit）
    python tools/privacy_check.py --staged        只檢查已 git add、尚未 commit 的內容

檢查範圍
  1. 目前版本（HEAD）的所有檔案內容與檔名
  2. 還沒推上 GitHub 的每一個 commit 新增的內容（就算後面的 commit 刪掉了，推上去後仍留在歷史裡）

規則
  A. 客戶關鍵字（只放在你電腦上的 privacy_denylist.txt，不會提交）：客戶主機名稱前綴、序號前綴、網段、
     公司名稱、帳號…。每行一筆，不分大小寫；「re:」開頭為正規表示式；「#」開頭為註解。
  B. 不該出現在 Repo 的檔案：*.log / *.conf / *.cfg / *.txt / *.xlsx / *.csv / *.pcap / *.zip / *.bundle / *.db / 金鑰檔…
     （tests/fixtures/ 的合成測試資料與 requirements*.txt 除外）
  C. 密碼與金鑰的格式：GitHub Token、私鑰、Cisco type 7 / 6 / 5 / 8 / 9 密碼、VPN 預共享金鑰、SNMP community、
     TACACS / RADIUS key、FortiGate「set password ENC」、Aruba「password ciphertext」…
找到問題時只顯示前 2 個字元（其餘以 * 遮住），避免在畫面或紀錄裡再洩漏一次；回傳值 1 = 停止推送。
"""
import argparse
import os
import re
import subprocess
import sys


def _utf8_output():
    """輸出被導向（管線 / 檔案，例：CI）時用 UTF-8；在命令提示字元視窗中由 Python 直接寫入主控台，不受影響。"""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure") and not stream.isatty():
            stream.reconfigure(encoding="utf-8", errors="replace")


_utf8_output()

DENYLIST_NAME = "privacy_denylist.txt"
ALLOWED_PREFIXES = ("tests/fixtures/",)
ALLOWED_FILES = ("requirements.txt", "requirements-build.txt", "web/requirements-web.txt")
BLOCKED_EXT = (".log", ".conf", ".cfg", ".txt", ".xlsx", ".xls", ".csv", ".pcap", ".pcapng", ".cap", ".zip", ".7z",
               ".rar", ".pem", ".key", ".pfx", ".p12", ".ppk", ".kdbx", ".env", ".bundle", ".db", ".sqlite", ".sqlite3")
SECRET_RULES = [
    ("GitHub Token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,})")),
    ("私鑰", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |ENCRYPTED )?PRIVATE KEY-----")),
    ("AWS Access Key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Cisco type 7 / 6 密碼（可還原）", re.compile(r"\b(?:password|secret|key|key-string)\s+[67]\s+\S{8,}")),
    ("VPN 預共享金鑰", re.compile(r"\b(?:crypto isakmp key|pre-shared-key(?:\s+(?:local|remote))?)\s+(?:\d\s+)?\S{4,}",
                                re.I)),
    ("Cisco 雜湊密碼（type 5 / 8 / 9）", re.compile(r"\bsecret\s+[589]\s+\$\S{8,}")),
    ("SNMP community", re.compile(r"^\s*snmp-server community\s+\S+", re.M)),
    ("TACACS / RADIUS key", re.compile(r"^\s*(?:tacacs-server|radius-server|server-private|key)\b.*\bkey\s+(?:\d\s+)?\S{6,}",
                                       re.M | re.I)),
    ("FortiGate 加密密碼", re.compile(r"\bset\s+(?:password|passwd|psksecret|secret|key|auth-pwd|priv-pwd)\s+ENC\s+\S{8,}",
                                    re.I)),
    ("Aruba 密碼", re.compile(r"\bpassword\s+(?:plaintext|ciphertext)\s+\S{6,}", re.I)),
    ("明碼密碼設定", re.compile(r"^\s*username\s+\S+\s+(?:privilege\s+\d+\s+)?password\s+0\s+\S+", re.M)),
]
EXAMPLE_ENTRIES = {"EXAMPLE-CORP", "EX1-", "FOC9999", r"re:\b10\.99\.\d+\.\d+", "corp.example.com"}
IGNORE_MARK = "privacy-check: ignore"          # 同一行加這段註解可略過（只用在確定是假資料時）


def git(*args: str, check: bool = True) -> str:
    r = subprocess.run(["git", "-c", "core.quotepath=false", *args], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", stdin=subprocess.DEVNULL)   # 不讀鍵盤輸入（留給 push.py 的問答）
    if check and r.returncode != 0:
        sys.exit(f"[ERROR] git {' '.join(args)}：{r.stderr.strip()}")
    return r.stdout


def mask(text: str) -> str:
    text = text.strip()
    return text[:2] + "*" * max(3, min(len(text) - 2, 12)) if len(text) > 2 else "***"


def find_denylist(root: str):
    """LOG_TOOL_DENYLIST 環境變數 → repo 資料夾 → repo 的上一層（多個 repo 複本可共用同一份清單）。"""
    env = os.environ.get("LOG_TOOL_DENYLIST")
    if env:
        return env
    for folder in (root, os.path.dirname(root)):
        path = os.path.join(folder, DENYLIST_NAME)
        if os.path.exists(path):
            return path
    return None


def create_denylist(root: str, open_editor: bool) -> str:
    path = os.path.join(root, DENYLIST_NAME)
    example = os.path.join(root, "privacy_denylist.example")
    with open(example, encoding="utf-8") as src, open(path, "w", encoding="utf-8") as dst:
        dst.write(src.read())
    if open_editor and hasattr(os, "startfile"):
        os.startfile(path)                             # Windows：用預設的文字編輯器開啟
    return path


def load_denylist(root: str, allow_missing: bool, open_editor: bool = False) -> list:
    """讀取客戶關鍵字清單 → [(原始文字, Regex)]；第一次使用時建立範本並停下，請使用者填好再執行。"""
    if git("ls-files", DENYLIST_NAME).strip():
        sys.exit(f"[STOP] {DENYLIST_NAME} 被 Git 追蹤了：它本身就是客戶資料清單，請先執行 "
                 f"git rm --cached {DENYLIST_NAME}，再 commit 後推送")
    path = find_denylist(root)
    if not path or not os.path.exists(path):
        if allow_missing:
            print(f"[WARN] 找不到 {DENYLIST_NAME}，這次只檢查檔案類型與密碼 / 金鑰格式")
            return []
        made = create_denylist(root, open_editor)
        sys.exit(f"[STOP] 第一次使用：已建立 {made}\n"
                 "       這個檔案只留在你的電腦（已列在 .gitignore），不會被提交。\n"
                 "       請把裡面的假範例換成你的客戶關鍵字（公司名稱、主機名稱前綴、序號前綴、網段），"
                 "存檔後再執行一次。")
    rules = []
    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            pattern = line[3:] if line.startswith("re:") else re.escape(line)
            try:
                rules.append((line, re.compile(pattern, re.I)))
            except re.error as e:
                sys.exit(f"[STOP] {DENYLIST_NAME} 這行不是有效的正規表示式：{line}（{e}）")
    if rules and all(r[0] in EXAMPLE_ENTRIES for r in rules):
        sys.exit(f"[STOP] {path} 還是範本內容，請換成你的客戶關鍵字後再執行一次")
    return rules


def blocked_path(path: str) -> bool:
    if path in ALLOWED_FILES or path.startswith(ALLOWED_PREFIXES):
        return False
    base = path.rsplit("/", 1)[-1].lower()
    return base == DENYLIST_NAME or base.endswith(BLOCKED_EXT) or base.startswith(".env")


def scan_text(where: str, text: str, deny: list, findings: list):
    for no, line in enumerate(text.splitlines(), 1):
        if IGNORE_MARK in line:
            continue
        for label, rx in deny:
            m = rx.search(line)
            if m:
                findings.append(f"{where}:{no}  客戶關鍵字（{mask(label)}）：{mask(m.group(0))}")
        for label, rx in SECRET_RULES:
            m = rx.search(line)
            if m:
                findings.append(f"{where}:{no}  {label}：{mask(m.group(0))}")


def read_blobs(rev: str, paths: list) -> dict:
    """一次用 git cat-file --batch 讀出所有檔案內容（比每個檔案呼叫一次 git show 快很多）。"""
    data = subprocess.run(["git", "cat-file", "--batch"], capture_output=True,
                          input="".join(f"{rev}:{p}\n" for p in paths).encode("utf-8")).stdout
    blobs, pos = {}, 0
    for p in paths:
        end = data.index(b"\n", pos)
        head = data[pos:end].split()
        pos = end + 1
        if len(head) == 3 and head[1] == b"blob":
            size = int(head[2])
            blobs[p] = data[pos:pos + size]
            pos += size + 1
    return blobs


def scan_tree(rev: str, deny: list, findings: list):
    paths = [p for p in git("ls-tree", "-r", "--name-only", rev).splitlines() if p]
    for path in paths:
        if blocked_path(path):
            findings.append(f"{rev}:{path}  不該提交的檔案類型（客戶 Log / 報表 / 金鑰）")
        for label, rx in deny:
            if rx.search(path):
                findings.append(f"{rev}:{path}  檔名含客戶關鍵字（{mask(label)}）")
    for path, blob in read_blobs(rev, paths).items():
        if b"\0" in blob[:8000]:
            continue                                   # 二進位檔（xlsx 等）由檔案類型規則處理
        scan_text(f"{rev}:{path}", blob.decode("utf-8", "replace"), deny, findings)


def scan_paths(paths: list, label: str, deny: list, findings: list):
    """新增 / 修改 / 改名後的檔名：不該提交的檔案類型、檔名含客戶關鍵字（二進位檔沒有 +++ 行，要另外檢查）。"""
    for path in paths:
        if blocked_path(path):
            findings.append(f"{label}:{path}  不該提交的檔案類型（客戶 Log / 報表 / 金鑰）")
        for lbl, rx in deny:
            if rx.search(path):
                findings.append(f"{label}:{path}  檔名含客戶關鍵字（{mask(lbl)}）")


def changed_paths(*diff_args: str) -> list:
    """git diff-tree / diff 的 --name-only：--no-renames 讓改名 / 複製也當成新增，-z 避免特殊字元被引號包住。"""
    out = git(*diff_args, "--name-only", "-z", "--no-renames", "--diff-filter=AM")
    return [p for p in out.split("\0") if p]


def scan_patch(patch: str, label: str, deny: list, findings: list):
    """只看新增的行（+）；檔名另由 scan_paths 檢查。"""
    path, no = "?", 0
    for line in patch.splitlines():
        if line.startswith("+++ b/"):
            path = line[6:]
        elif line.startswith("@@"):
            m = re.search(r"\+(\d+)", line)
            no = int(m.group(1)) - 1 if m else 0
        elif line.startswith("+") and not line.startswith("+++"):
            no += 1
            sub: list = []
            scan_text(f"{label}:{path}", line[1:], deny, sub)
            findings.extend(f.replace(":1  ", f":{no}  ", 1) for f in sub)
        elif not line.startswith("-"):
            no += 1


def main(argv=None) -> int:
    """依參數檢查目前檔案、待提交內容或整段歷史；有命中就列出位置並回傳 1。"""
    ap = argparse.ArgumentParser(description="推送前隱私檢查")
    ap.add_argument("--all-history", action="store_true", help="稽核整個 Git 歷史")
    ap.add_argument("--staged", action="store_true", help="只檢查已 git add 的內容")
    ap.add_argument("--allow-no-denylist", action="store_true", help="沒有客戶關鍵字清單時只警告（CI 用）")
    ap.add_argument("--open-editor", action="store_true", help="第一次建立清單時自動開啟編輯器（.bat 用）")
    args = ap.parse_args(argv)
    root = git("rev-parse", "--show-toplevel").strip()
    os.chdir(root)
    deny = load_denylist(root, args.allow_no_denylist, args.open_editor)
    findings: list = []
    if args.staged:
        scan_paths(changed_paths("diff", "--cached"), "staged", deny, findings)
        scan_patch(git("diff", "--cached", "-U0", "--no-color", "--no-renames"), "staged", deny, findings)
    else:
        scan_tree("HEAD", deny, findings)
        upstream = git("rev-parse", "--verify", "-q", "origin/main", check=False).strip()
        if args.all_history:
            commits = git("rev-list", "--all").split()
        else:
            commits = git("rev-list", f"{upstream}..HEAD").split() if upstream else git("rev-list", "HEAD").split()
        for c in commits:
            scan_paths(changed_paths("diff-tree", "-r", "--root", "--no-commit-id", c), c[:8], deny, findings)
            patch = git("show", "--format=", "-U0", "--no-color", "--no-renames", "--diff-filter=AM", c)
            scan_patch(patch, c[:8], deny, findings)
            msg = git("log", "-1", "--format=%B", c)
            sub: list = []
            scan_text(f"{c[:8]}:commit 訊息", msg, deny, sub)
            findings.extend(sub)
        print(f"已檢查：HEAD 的全部檔案 + {len(commits)} 個{'' if args.all_history else '尚未推送的'} commit"
              f"（客戶關鍵字 {len(deny)} 筆）")
    findings = list(dict.fromkeys(findings))
    if findings:
        print(f"\n[STOP] 找到 {len(findings)} 個可能洩漏的地方，已停止推送：")
        for f in findings[:200]:
            print("  " + f)
        print("\n處理方式：")
        print("  - 還沒推送的 commit：改掉內容後 git commit --amend（或 git reset --soft origin/main 重新 commit）")
        print("  - 確定是假資料：在該行加註解「privacy-check: ignore」")
        print("  - 已經推上 GitHub：見 README「資安與隱私」的處理步驟（換密碼、清歷史）")
        return 1
    print("[OK] 沒有發現客戶資料、密碼或金鑰")
    return 0


if __name__ == "__main__":
    sys.exit(main())
