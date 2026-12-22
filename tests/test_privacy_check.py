"""推送前隱私檢查（tools/privacy_check.py）：在暫存的 Git repo 裡模擬各種洩漏情境。"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "tools", "privacy_check.py")
GIT_ID = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]


@unittest.skipUnless(shutil.which("git"), "需要 git")
class PrivacyCheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.repo = os.path.join(self.tmp, "repo")
        os.makedirs(os.path.join(self.repo, "tests", "fixtures"))
        self.git("init", "-q", "-b", "main")
        self.write("README.md", "# demo\n")
        self.write(".gitignore", "privacy_denylist.txt\n")
        self.write("tests/fixtures/sw1.log", "hostname FAKE-SW\nsnmp-server location lab\n")
        shutil.copy(os.path.join(ROOT, "privacy_denylist.example"), self.repo)
        self.commit("init")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")      # 模擬「已推送」的位置
        self.write("privacy_denylist.txt", "# customer\nACME-\nFOC1234\nre:\\b10\\.88\\.\\d+\\.\\d+\n")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def git(self, *args):
        subprocess.run(["git", *GIT_ID, *args], cwd=self.repo, check=True, capture_output=True)

    def write(self, rel, text):
        path = os.path.join(self.repo, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def commit(self, msg, *paths):
        self.git("add", *(("-f", *paths) if paths else ("-A",)))
        self.git("commit", "-q", "-m", msg)

    def run_check(self, *args, env=None):
        e = dict(os.environ, PYTHONIOENCODING="utf-8")
        e.pop("LOG_TOOL_DENYLIST", None)
        e.update(env or {})
        r = subprocess.run([sys.executable, SCRIPT, *args], cwd=self.repo, capture_output=True, text=True,
                           encoding="utf-8", env=e)
        return r.returncode, r.stdout + r.stderr

    def test_clean_repo_passes(self):
        code, out = self.run_check()
        self.assertEqual(code, 0, out)
        self.assertIn("[OK]", out)

    def test_customer_keyword_in_file_and_commit_message(self):
        self.write("notes.md", "core switch ACME-CORE-01 uplink\nmgmt 10.88.1.5\n")
        self.commit("add notes for FOC1234ABCD")
        code, out = self.run_check()
        self.assertEqual(code, 1, out)
        self.assertIn("notes.md:1", out)
        self.assertIn("notes.md:2", out)
        self.assertIn("commit 訊息", out)
        self.assertNotIn("ACME-CORE-01", out)                          # 結果要遮罩，不能再洩漏一次
        self.assertNotIn("10.88.1.5", out)

    def test_deleted_later_is_still_caught(self):
        self.write("leak.md", "ACME-FW-01\n")
        self.commit("oops")
        os.remove(os.path.join(self.repo, "leak.md"))
        self.commit("remove")
        code, out = self.run_check()
        self.assertEqual(code, 1, out)
        self.assertIn("leak.md", out)                                   # 歷史裡還在，推上去一樣公開

    def test_blocked_file_types_outside_fixtures(self):
        self.write("customer/core.log", "hostname X\n")
        self.write("report.xlsx", "PK")
        self.write("tests/fixtures/ok.log", "hostname FAKE\n")
        self.commit("files")
        code, out = self.run_check()
        self.assertEqual(code, 1, out)
        self.assertIn("customer/core.log", out)
        self.assertIn("report.xlsx", out)
        self.assertNotIn("tests/fixtures/ok.log", out)

    def test_secret_patterns(self):
        self.write("cfg.md", "\n".join([
            "username admin privilege 15 password " + "7 0822455D0A16544541",    # 拆開寫：這個檔案本身也會被掃描
            "enable secret " + "9 $9$abcdefghijklmnopqrstuv",
            "snmp-server community Publ1cX RO",
            "set password " + "ENC SH2abcdefghijklmnopqrstuvwxyz",
            "token ghp_" + "a" * 36,
            "safe line ACME-LAB  # privacy-check: ignore",
        ]) + "\n")
        self.commit("cfg")
        code, out = self.run_check()
        self.assertEqual(code, 1, out)
        for label in ("Cisco type 7", "雜湊密碼", "SNMP community", "FortiGate 加密密碼", "GitHub Token"):
            self.assertIn(label, out)
        self.assertNotIn("cfg.md:6", out)                               # 有 ignore 註解的行略過
        self.assertNotIn("0822455D0A16544541", out)

    def write_bytes(self, rel, data):
        path = os.path.join(self.repo, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)

    def test_binary_report_added_then_deleted(self):
        # xlsx 是二進位檔：git 的 patch 沒有「+++ b/」行，檔名要另外檢查（V28 修正）
        self.write_bytes("Q4_report.xlsx", b"PK\x03\x04\x00\x00" + bytes(64))
        self.git("add", "-f", "Q4_report.xlsx")
        self.commit("report")
        os.remove(os.path.join(self.repo, "Q4_report.xlsx"))
        self.commit("remove report")
        code, out = self.run_check()
        self.assertEqual(code, 1, out)
        self.assertIn("Q4_report.xlsx", out)

    def test_binary_staged(self):
        self.write_bytes("dump.pcap", bytes(range(256)))
        self.git("add", "-f", "dump.pcap")
        code, out = self.run_check("--staged")
        self.assertEqual(code, 1, out)
        self.assertIn("staged:dump.pcap", out)

    def test_rename_to_customer_name(self):
        self.write("notes.md", "lab notes\n")
        self.commit("notes")
        self.git("mv", "notes.md", "ACME-site-notes.md")              # 內容沒變的改名：patch 沒有任何 + 行
        self.commit("rename")
        self.git("rm", "-q", "ACME-site-notes.md")
        self.commit("remove")
        code, out = self.run_check()
        self.assertEqual(code, 1, out)
        self.assertIn("檔名含客戶關鍵字", out)

    def test_staged_only(self):
        self.write("wip.md", "ACME-SW-9\n")
        self.git("add", "wip.md")
        code, out = self.run_check("--staged")
        self.assertEqual(code, 1, out)
        self.assertIn("staged:wip.md:1", out)

    def test_denylist_must_not_be_tracked(self):
        self.commit("track denylist", "privacy_denylist.txt")
        code, out = self.run_check()
        self.assertEqual(code, 1, out)
        self.assertIn("git rm --cached", out)

    def test_missing_denylist_is_created_from_example(self):
        os.remove(os.path.join(self.repo, "privacy_denylist.txt"))
        code, out = self.run_check()
        self.assertEqual(code, 1, out)
        self.assertIn("第一次使用", out)
        self.assertTrue(os.path.exists(os.path.join(self.repo, "privacy_denylist.txt")))
        code, out = self.run_check()                                    # 還沒改範本 → 一樣擋下
        self.assertEqual(code, 1, out)
        self.assertIn("範本", out)
        code, out = self.run_check("--allow-no-denylist", env={"LOG_TOOL_DENYLIST": os.path.join(self.tmp, "none")})
        self.assertEqual(code, 0, out)

    def test_denylist_next_to_repo_is_used(self):
        shutil.move(os.path.join(self.repo, "privacy_denylist.txt"), os.path.join(self.tmp, "privacy_denylist.txt"))
        self.write("x.md", "ACME-AP-1\n")
        self.commit("x")
        code, out = self.run_check()
        self.assertEqual(code, 1, out)
        self.assertIn("x.md:1", out)


if __name__ == "__main__":
    unittest.main()
