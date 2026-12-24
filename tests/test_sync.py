"""sync's own secret check (bin/sync, plain bash): the same shapes guard stops, on a throwaway workspace."""
import os
import random
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from kit import guard
from tests.test_guard import FAKE_SERVICE, FAKE_TELEGRAM, HARMLESS, LEAKS, URLSAFE

SYNC = Path(__file__).resolve().parent.parent / "bin" / "sync"


def git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, check=True).stdout.strip()


class SameTokenShapes(unittest.TestCase):
    """guard.TOKENS and bin/sync's SECRET_TEXT are two copies of one list: each guard shape must match in sync too."""

    def test_every_guard_token_shape_has_a_match_in_sync(self):
        text = re.search(r"^SECRET_TEXT='(.*)'$", SYNC.read_text(), re.M).group(1)
        fakes = {   # built by concatenation, so no line of this file looks like a secret to guard or sync
            "AWS access key": "AKIA" + "Q7WXZ2MN4PRT6VBK",
            "GitHub token": "ghp_" + "a" * 36,
            "Anthropic key": "sk-ant-" + "abcdefghijklmnopqrst1234",
            "OpenAI-style key": "sk-" + "Abcdefgh" * 5,
            "Stripe live key": "sk" + "_live_" + "Ab3" * 6,
            "Slack token": "xox" + "b-" + "1234567890-abcdefgh",
            "Google API key": "AIza" + "Sy" + "0" * 33,
            "xAI (Grok) key": "xai-" + "Ab3" * 8,
            "private key": "-----BEGIN " + "RSA " + "PRIVATE KEY-----",
            "Cloudflare tunnel token": "eyJhIjoi" + "Ab3" * 14,
        }
        self.assertEqual(set(fakes), {name for name, _ in guard.TOKENS})
        for name, rx in guard.TOKENS:
            self.assertTrue(rx.search(fakes[name]), name)
            self.assertIsNotNone(re.search(text, fakes[name]), f"{name} is in guard but not in bin/sync SECRET_TEXT")


class Workspace(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.ws = self.tmp / "ws"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.tmp / "remote.git")], check=True)
        self.ws.mkdir()
        git(self.ws, "init", "-q", "-b", "main")
        git(self.ws, "config", "user.email", "t@t")
        git(self.ws, "config", "user.name", "t")
        git(self.ws, "config", "core.hooksPath", str(self.tmp / "no-hooks"))   # sync's own check, not the pre-commit hook
        (self.ws / "sync.conf").write_text("auto .\n")
        git(self.ws, "add", "-A")
        git(self.ws, "commit", "-q", "-m", "start")
        git(self.ws, "remote", "add", "origin", str(self.tmp / "remote.git"))
        git(self.ws, "push", "-q", "-u", "origin", "main")

    def sync(self):
        r = subprocess.run(["bash", str(SYNC)], env=dict(os.environ, SYNC_ROOT=str(self.ws)), capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def unpushed(self):
        return int(git(self.ws, "rev-list", "--count", "@{u}..HEAD"))

    def test_clean_work_is_committed_and_pushed(self):
        (self.ws / "notes.txt").write_text("\n".join(HARMLESS) + "\n")
        (self.ws / ".dev.vars.example").write_text("API_SECRET=\n")
        code, out = self.sync()
        self.assertEqual((code, self.unpushed(), git(self.ws, "status", "--porcelain")), (0, 0, ""), out)

    def test_local_merges_keep_their_commits_when_github_has_nothing_new(self):
        """24 Dec 2026: sync rebased with nothing to pull, which flattened merged worker branches under running jobs."""
        git(self.ws, "checkout", "-q", "-b", "job")
        (self.ws / "job.txt").write_text("done\n")
        git(self.ws, "add", "-A")
        git(self.ws, "commit", "-q", "-m", "job")
        git(self.ws, "checkout", "-q", "main")
        git(self.ws, "merge", "-q", "--no-ff", "--no-edit", "job")
        merged = git(self.ws, "rev-parse", "HEAD")
        code, out = self.sync()
        self.assertEqual((code, self.unpushed(), git(self.ws, "rev-parse", "HEAD")), (0, 0, merged), out)

    def test_a_branch_listed_twice_in_fetch_head_still_pulls(self):
        """16 Dec 2026: two syncs fetching one repo at once left FETCH_HEAD naming main twice, and `git pull`
        then failed with 'Cannot rebase onto multiple branches' in six repos."""
        other = self.tmp / "other"
        subprocess.run(["git", "clone", "-q", str(self.tmp / "remote.git"), str(other)], check=True)
        git(other, "config", "user.email", "t@t")
        git(other, "config", "user.name", "t")
        (other / "from-elsewhere.txt").write_text("hi\n")
        git(other, "add", "-A")
        git(other, "commit", "-q", "-m", "elsewhere")
        git(other, "push", "-q")
        git(self.ws, "fetch", "-q")
        fh = self.ws / ".git" / "FETCH_HEAD"
        fh.write_text(fh.read_text() * 2)
        code, out = self.sync()
        self.assertEqual(code, 0, out)
        self.assertTrue((self.ws / "from-elsewhere.txt").exists(), out)

    def test_refuses_to_commit_each_secret(self):
        for name, text in ((".dev.vars", "API_SECRET=plainvalue123\n"), ("bot.ts", f'const T = "{FAKE_TELEGRAM}";\n'),
                           ("run.sh", f"export GATEWAY_TOKEN={FAKE_SERVICE}\n"), ("brain-search-token", FAKE_SERVICE + "\n")):
            with self.subTest(name):
                (self.ws / name).write_text(text)
                before = git(self.ws, "rev-parse", "HEAD")
                code, out = self.sync()
                self.assertNotEqual(code, 0, out)
                self.assertIn("refused to commit", out)
                self.assertEqual(git(self.ws, "rev-parse", "HEAD"), before)
                self.assertNotIn(FAKE_TELEGRAM, out)
                self.assertNotIn(FAKE_SERVICE, out)
                (self.ws / name).unlink()

    def test_refuses_a_cloudflare_tunnel_token(self):
        """About 170 characters, so past the bare-token shape: only the eyJhIjoi prefix rule catches it."""
        token = "eyJhIjoi" + "".join(random.Random(5).choices(URLSAFE, k=170))
        (self.ws / "tunnel.sh").write_text(f"cloudflared tunnel run --token {token}\n")
        code, out = self.sync()
        self.assertNotEqual(code, 0, out)
        self.assertIn("refused to commit", out)
        self.assertNotIn(token, out)

    def test_refuses_to_push_a_hand_made_commit_with_a_token(self):
        (self.ws / "bot.ts").write_text(f'const T = "{FAKE_TELEGRAM}";\n')
        git(self.ws, "add", "-A")
        git(self.ws, "commit", "-q", "-m", "by hand")
        code, out = self.sync()
        self.assertNotEqual(code, 0, out)
        self.assertIn("refused to push", out)
        self.assertEqual(self.unpushed(), 1)


class SameRuleAsGuard(unittest.TestCase):
    """bin/sync repeats guard's two shape rules in awk; they must agree line for line."""

    def setUp(self):
        body = re.search(r"^shaped_secret\(\) \{\n.*?^\}\n", SYNC.read_text(), re.S | re.M)
        self.assertIsNotNone(body, "shaped_secret() not found in bin/sync")
        self.script = body.group(0) + "shaped_secret\n"

    def awk_says(self, line):
        return subprocess.run(["bash", "-c", self.script], input=line + "\n", text=True).returncode == 0

    def test_agrees_with_guard(self):
        edge = [f"key={FAKE_SERVICE}", f"key=={FAKE_SERVICE}", f"x/{FAKE_SERVICE}", f"{FAKE_SERVICE}=", f"{FAKE_SERVICE}.txt",
                f"a {FAKE_SERVICE[:39]} b", f"a {FAKE_SERVICE}{FAKE_SERVICE[:21]} b", f"a {FAKE_SERVICE}{FAKE_SERVICE[:22]} b",
                "12345:" + FAKE_TELEGRAM[11:], "1234567890123:" + FAKE_TELEGRAM[11:], FAKE_TELEGRAM[:11 + 29],
                "nothing here", "", "port 127.0.0.1:8765 and 2026-12-14T20:03:00"]
        for line in LEAKS + HARMLESS + edge:
            with self.subTest(line[:16]):
                self.assertEqual(self.awk_says(line), bool(guard.shaped_secrets(line)))


# A stand-in git on PATH: a push from the repo named "gated" gets the publish gate's refusal, a push from "rejected"
# a plain rejection. Every other git call goes to the real git.
FAKE_GIT = """#!/bin/bash
if [ "$1" = push ]; then
  case "${PWD##*/}" in
    gated) echo "publish gate: owner/gated puts content live, so this push waits for Ben (P41). It goes through once he replies 'approve P41'; push again then. Don't work around this." >&2; exit 1 ;;
    rejected) echo "! [rejected]        main -> main (non-fast-forward)" >&2; exit 1 ;;
  esac
fi
exec "$REAL_GIT" "$@"
"""


class Help(unittest.TestCase):
    def test_help_prints_the_usage_block_and_no_code(self):
        r = subprocess.run(["bash", str(SYNC), "--help"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        self.assertIn("sync --dry-run", r.stdout)
        self.assertNotIn("ROOT=", r.stdout)


class PublishGate(unittest.TestCase):
    """A push the publish gate holds is reported as held, not as a failure; the other repos still sync."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.ws = self.tmp / "ws"
        self.ws.mkdir()
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        (self.bin / "git").write_text(FAKE_GIT)
        (self.bin / "git").chmod(0o755)
        self.real_git = shutil.which("git")

    def repo(self, name):
        remote = self.tmp / f"{name}.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
        path = self.ws / name
        path.mkdir()
        git(path, "init", "-q", "-b", "main")
        git(path, "config", "user.email", "t@t")
        git(path, "config", "user.name", "t")
        git(path, "config", "core.hooksPath", str(self.tmp / "no-hooks"))
        (path / "README.txt").write_text("start\n")
        git(path, "add", "-A")
        git(path, "commit", "-q", "-m", "start")
        git(path, "remote", "add", "origin", str(remote))
        git(path, "push", "-q", "-u", "origin", "main")
        return path

    def conf(self, *lines):
        (self.ws / "sync.conf").write_text("\n".join(("skip .",) + lines) + "\n")

    def commit(self, path, name):
        (path / name).write_text("change\n")
        git(path, "add", "-A")
        git(path, "commit", "-q", "-m", name)

    def sync(self):
        env = dict(os.environ, SYNC_ROOT=str(self.ws), REAL_GIT=self.real_git,
                   PATH=f"{self.bin}{os.pathsep}{os.environ['PATH']}")
        r = subprocess.run(["bash", str(SYNC)], env=env, capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def test_gated_push_is_held_and_the_others_still_sync(self):
        gated = self.repo("gated")
        private = self.repo("private")
        self.conf("push gated", "auto private")
        self.commit(gated, "live.txt")
        (private / "notes.txt").write_text("private work\n")
        code, out = self.sync()
        self.assertEqual(code, 0, out)
        self.assertIn("held for Ben's approval: gated (P41)", out)
        self.assertIn("1 synced, 1 held for Ben's approval: gated (P41).", out)
        self.assertNotIn("✗", out)
        self.assertNotIn("⚠", out)
        self.assertNotIn("All ", out)
        self.assertEqual(git(gated, "rev-list", "--count", "@{u}..HEAD"), "1")   # still waiting, not pushed
        self.assertEqual(git(private, "status", "--porcelain"), "")
        self.assertEqual(git(private, "rev-parse", "HEAD"), git(private, "rev-parse", "@{u}"))   # private was pushed

    def test_only_a_gated_push_still_exits_zero(self):
        gated = self.repo("gated")
        self.conf("push gated")
        self.commit(gated, "live.txt")
        code, out = self.sync()
        self.assertEqual(code, 0, out)
        self.assertIn("0 synced, 1 held for Ben's approval: gated (P41).", out)

    def test_any_other_push_failure_is_still_an_error(self):
        rejected = self.repo("rejected")
        private = self.repo("private")
        self.conf("push rejected", "auto private")
        self.commit(rejected, "change.txt")
        (private / "notes.txt").write_text("private work\n")
        code, out = self.sync()
        self.assertNotEqual(code, 0, out)
        self.assertIn("✗ rejected", out)
        self.assertIn("push failed", out)
        self.assertNotIn("held for Ben", out)
        self.assertIn("1 synced, 0 need a look (⚠), 1 failed (✗).", out)
        self.assertEqual(git(private, "rev-parse", "HEAD"), git(private, "rev-parse", "@{u}"))


if __name__ == "__main__":
    unittest.main()
