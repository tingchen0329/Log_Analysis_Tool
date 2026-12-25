"""
推送腳本的 Git 輔助工具（V28）：tools/repo_sync.py（推送前先跟 GitHub 同步）、tools/release_tag.py（建立版本 tag）、
tools/release_check.py（要不要自動發佈 exe）、
tools/push.py（push_to_github.bat 的實際步驟：commit 訊息、隱私檢查、tag、推送）。
用暫存的 bare repo 當作 GitHub，另一份 clone 模擬「在別處（例：對話中）推送了新 commit」。
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SYNC = os.path.join(ROOT, "tools", "repo_sync.py")
TAG = os.path.join(ROOT, "tools", "release_tag.py")
PUSH = os.path.join(ROOT, "tools", "push.py")
CHECK = os.path.join(ROOT, "tools", "release_check.py")
ENV = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com", GIT_COMMITTER_NAME="t",
           GIT_COMMITTER_EMAIL="t@example.com", PYTHONIOENCODING="utf-8")


@unittest.skipUnless(shutil.which("git"), "需要 git")
class RepoToolTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.remote = os.path.join(self.tmp, "github.git")
        self.git(self.tmp, "init", "-q", "--bare", "-b", "main", self.remote)
        self.me = os.path.join(self.tmp, "me")              # 使用者電腦上的 repo
        self.other = os.path.join(self.tmp, "other")        # 在別處推送新 commit 的 repo
        self.git(self.tmp, "clone", "-q", self.remote, self.me)
        self.write(self.me, "app.py", "v = 1\n")
        self.commit(self.me, "init")
        self.git(self.me, "push", "-q", "origin", "HEAD:main")
        self.git(self.tmp, "clone", "-q", self.remote, self.other)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def git(self, cwd, *args):
        return subprocess.run(["git", "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false", *args], cwd=cwd,
                              env=ENV, check=True, capture_output=True, text=True).stdout.strip()

    def write(self, repo, rel, text):
        """寫檔，並讓每次的修改時間都不同：Git 先比時間與長度，同一秒內改成一樣長的內容時可能看不出有改。"""
        path = os.path.join(repo, rel)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        self.writes = getattr(self, "writes", 0) + 1
        stamp = os.stat(path).st_mtime + 2 * self.writes
        os.utime(path, (stamp, stamp))

    def read(self, repo, rel):
        with open(os.path.join(repo, rel), encoding="utf-8") as f:
            return f.read()

    def commit(self, repo, msg):
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "-q", "-m", msg)

    def run_tool(self, script, *args, feed=""):
        r = subprocess.run([sys.executable, script, *args], cwd=self.me, env=ENV, capture_output=True, text=True,
                           encoding="utf-8", input=feed)
        return r.returncode, r.stdout + r.stderr

    def remote_log(self):
        return subprocess.run(["git", "--git-dir", self.remote, "log", "--format=%s", "main"], capture_output=True,
                              text=True, encoding="utf-8").stdout.splitlines()

    def remote_tags(self):
        return subprocess.run(["git", "--git-dir", self.remote, "tag", "--list"], capture_output=True,
                              text=True).stdout.split()

    def ready_to_push(self):
        """push.py 需要隱私檢查的清單（只在本機、不提交）。"""
        shutil.copy(os.path.join(ROOT, "privacy_denylist.example"), self.me)
        self.write(self.me, ".gitignore", "privacy_denylist.txt\n")
        self.commit(self.me, "gitignore")
        self.git(self.me, "push", "-q", "origin", "HEAD:main")
        self.git(self.other, "pull", "-q", "origin", "main")
        self.write(self.me, "privacy_denylist.txt", "ACMEQZ\n")

    def push_elsewhere(self, rel="app.py", text="v = 2\n"):
        self.write(self.other, rel, text)
        self.commit(self.other, f"update {rel}")
        self.git(self.other, "push", "-q", "origin", "HEAD:main")

    def head(self, repo=None):
        return self.git(repo or self.me, "rev-parse", "HEAD")

    # ── repo_sync.py ─────────────────────────────────────────────────────────
    def test_up_to_date_and_local_ahead(self):
        self.assertEqual(self.run_tool(SYNC)[0], 0)
        self.write(self.me, "app.py", "v = 9\n")
        self.commit(self.me, "local only")
        code, out = self.run_tool(SYNC)
        self.assertEqual(code, 0, out)
        self.assertIn("尚未推送", out)

    def test_fast_forward_when_github_is_newer(self):
        self.push_elsewhere()
        code, out = self.run_tool(SYNC)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.head(), self.head(self.other))
        self.assertEqual(self.read(self.me, "app.py"), "v = 2\n")

    def test_same_content_already_copied_is_not_a_conflict(self):
        # 使用者把對話中下載的新版檔案覆蓋到資料夾（內容與 GitHub 相同，含 GitHub 新增的檔案）
        self.push_elsewhere()
        self.push_elsewhere("new_tool.py", "x = 1\n")
        self.write(self.me, "app.py", "v = 2\n")
        self.write(self.me, "new_tool.py", "x = 1\n")
        code, out = self.run_tool(SYNC)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.head(), self.head(self.other))
        self.assertEqual(self.git(self.me, "status", "--porcelain"), "")

    def test_different_local_edit_is_kept_and_stops(self):
        self.push_elsewhere()
        self.write(self.me, "app.py", "v = 3  # 我的改動\n")
        before = self.head()
        code, out = self.run_tool(SYNC)
        self.assertEqual(code, 1, out)
        self.assertIn("app.py", out)
        self.assertEqual(self.head(), before)
        self.assertEqual(self.read(self.me, "app.py"), "v = 3  # 我的改動\n")       # 沒有被覆蓋

    def test_unrelated_local_edit_is_kept(self):
        self.write(self.me, "notes.md", "a\n")
        self.commit(self.me, "notes")
        self.git(self.me, "push", "-q", "origin", "HEAD:main")
        self.git(self.other, "pull", "-q", "origin", "main")
        self.push_elsewhere()
        self.write(self.me, "notes.md", "a\nb\n")
        code, out = self.run_tool(SYNC)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.read(self.me, "notes.md"), "a\nb\n")
        self.assertEqual(self.read(self.me, "app.py"), "v = 2\n")

    def test_diverged_stops(self):
        self.push_elsewhere()
        self.write(self.me, "other.py", "y = 1\n")
        self.commit(self.me, "local commit")
        code, out = self.run_tool(SYNC)
        self.assertEqual(code, 1, out)
        self.assertIn("git pull --rebase", out)

    def test_not_on_main_stops(self):
        self.git(self.me, "checkout", "-q", "-b", "feature")
        code, out = self.run_tool(SYNC)
        self.assertEqual(code, 1, out)
        self.assertIn("feature", out)

    # ── release_tag.py ───────────────────────────────────────────────────────
    def tag_target(self, repo, tag):
        return self.git(repo, "rev-parse", f"{tag}^{{commit}}")

    def test_new_tag_on_head(self):
        code, out = self.run_tool(TAG, "v28")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.tag_target(self.me, "v28"), self.head())
        self.assertEqual(self.git(self.me, "cat-file", "-t", "v28"), "tag")           # annotated tag

    def test_stale_local_tag_is_moved(self):
        self.git(self.me, "tag", "-a", "v28", "-m", "v28")                           # 之前推送失敗留下的
        old = self.head()
        self.write(self.me, "app.py", "v = 5\n")
        self.commit(self.me, "more fixes")
        code, out = self.run_tool(TAG, "v28")
        self.assertEqual(code, 0, out)
        self.assertIn(old[:7], out)
        self.assertEqual(self.tag_target(self.me, "v28"), self.head())

    def test_already_released_is_not_pushed_again(self):
        self.git(self.me, "tag", "-a", "v28", "-m", "v28")
        self.git(self.me, "push", "-q", "origin", "v28")
        released = self.head()
        self.write(self.me, "app.py", "v = 6\n")
        self.commit(self.me, "after release")
        code, out = self.run_tool(TAG, "v28")
        self.assertEqual(code, 2, out)
        self.assertIn("APP_VERSION", out)
        self.assertEqual(self.tag_target(self.me, "v28"), released)                  # 沒有被移動

    def test_bad_tag_name(self):
        self.assertEqual(self.run_tool(TAG, "V28 & echo x")[0], 1)

    # ── release_check.py（GitHub 自動發佈 exe）────────────────────────────────
    def main_version(self, version, tags=()):
        """把 main 設成指定版本，並在 GitHub 上放好已發佈的 tag。"""
        self.write(self.me, "Cisco_Log_Analysis.py", f'APP_VERSION = "V{version}"\n')
        self.commit(self.me, f"V{version}")
        self.git(self.me, "push", "-q", "origin", "HEAD:main")
        for t in tags:
            self.git(self.me, "tag", "-a", t, "-m", t)
            self.git(self.me, "push", "-q", "origin", t)

    def release_check(self):
        path = os.path.join(self.tmp, "output.txt")
        if os.path.exists(path):
            os.remove(path)
        with unittest.mock.patch.dict(ENV, GITHUB_OUTPUT=path):
            code, out = self.run_tool(CHECK)
        self.assertEqual(code, 0, out)
        with open(path, encoding="utf-8") as f:
            return dict(line.strip().split("=") for line in f)

    def test_release_check_new_version(self):
        self.main_version(35, tags=("v9", "v25"))                   # v9 < v25：要比數字，不能比文字
        self.assertEqual(self.release_check(), {"release": "true", "tag": "v35"})

    def test_release_check_already_released_or_older(self):
        self.main_version(35, tags=("v35",))
        self.assertEqual(self.release_check()["release"], "false")
        self.main_version(34)                                       # 還原成沒有 tag 的舊版
        self.assertEqual(self.release_check()["release"], "false")

    def test_release_check_main_reverted_while_building(self):
        self.main_version(36, tags=("v35",))
        self.git(self.other, "pull", "-q", "origin", "main")
        self.write(self.other, "Cisco_Log_Analysis.py", 'APP_VERSION = "V35"\n')
        self.commit(self.other, "revert")
        self.git(self.other, "push", "-q", "origin", "HEAD:main")
        self.assertEqual(self.release_check()["release"], "false")

    def test_release_check_without_version(self):
        code, out = self.run_tool(CHECK)
        self.assertEqual(code, 1, out)

    # ── push.py（push_to_github.bat）────────────────────────────────────────
    def test_push_special_characters_and_tag(self):
        self.ready_to_push()
        self.push_elsewhere("from_github.md", "x\n")                # GitHub 比較新：先同步再推
        msg = 'fix(V28): 測試 "引號" & | < > ^ 100% ! (括號) 完成'
        self.write(self.me, "app.py", "v = 7\n")
        code, out = self.run_tool(PUSH, feed=f"{msg}\nv28\n")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.remote_log()[:2], [msg, "update from_github.md"])
        self.assertIn("v28", self.remote_tags())

    def test_push_rejects_bad_tag(self):
        self.ready_to_push()
        self.write(self.me, "app.py", "v = 8\n")
        before = self.remote_log()
        code, out = self.run_tool(PUSH, feed="change\nv1 & echo x\n")
        self.assertEqual(code, 1, out)
        self.assertIn("tag 格式", out)
        self.assertEqual(self.remote_log(), before)                 # 沒有推送
        self.assertEqual(self.remote_tags(), [])

    def test_push_stops_on_privacy(self):
        self.ready_to_push()
        self.write(self.me, "notes.md", "ACMEQZ core\n")
        before = self.remote_log()
        code, out = self.run_tool(PUSH, feed="notes\n\n")
        self.assertEqual(code, 1, out)
        self.assertIn("隱私檢查沒有通過", out)
        self.assertEqual(self.remote_log(), before)

    def test_push_nothing_to_commit(self):
        self.ready_to_push()
        code, out = self.run_tool(PUSH, feed="msg\n\n")
        self.assertEqual(code, 0, out)
        self.assertIn("沒有變更可以 commit", out)
        self.assertEqual(self.remote_log()[0], "gitignore")


if __name__ == "__main__":
    unittest.main()
