import random
import string
import subprocess
import tempfile
import unittest
from pathlib import Path

from kit import guard
from kit.guard import check

HOOK = Path(__file__).resolve().parent.parent / "hooks" / "pre-commit"

URLSAFE = string.ascii_letters + string.digits + "-_"
# Every fake is built at run time, so no line of this file looks like a secret to guard itself.
FAKE = "ghp_" + "a" * 36
FAKE_TELEGRAM = "1234567890" + ":" + "".join(random.Random(7).choices(URLSAFE, k=35))   # BotFather's shape
FAKE_SERVICE = "".join(random.Random(3).choices(URLSAFE, k=43))                         # secrets.token_urlsafe(32)'s shape
PLACEHOLDER_TELEGRAM = "123456789" + ":" + "A" * 35
HARMLESS = [
    "Win32_PerfFormattedData_" + "PerfProc_Process",                          # a long name with digits
    "lorenz_vs_stageA_random_" + "features_L10_raw",
    string.ascii_uppercase + string.ascii_lowercase + string.digits,          # an alphabet
    "0123456789abcdef" * 2 + "01234567",                                      # a git hash: no upper case
    "data:font/woff2;base64,d09GMgABAAAAA" + FAKE_SERVICE + "/x9" + FAKE_SERVICE + "+AA==",   # inside a blob
    "https://example.com/files/" + FAKE_SERVICE + "/index.html",              # a path
    "assets/app." + FAKE_SERVICE + ".js",                                     # a dotted name
    f'token = "{PLACEHOLDER_TELEGRAM}"',                                      # one repeated letter is a placeholder
]
LEAKS = [
    FAKE_TELEGRAM,
    f"https://api.telegram.org/bot{FAKE_TELEGRAM}/sendMessage",
    f'const TOKEN = "{FAKE_TELEGRAM}";',
    FAKE_SERVICE,
    f"BRAIN_SEARCH_TOKEN={FAKE_SERVICE}",
    f'"token": "{FAKE_SERVICE}",',
    f"Authorization: Bearer {FAKE_SERVICE}",
]


def repo_with(files: dict[str, str]) -> Path:
    repo = Path(tempfile.mkdtemp())
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    for name, text in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text)
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    return repo


class Staged(unittest.TestCase):
    def test_staged_blocks_token_and_ignores_unstaged(self):
        repo = Path(tempfile.mkdtemp())
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        (repo / "leak.py").write_text(f'x = "{FAKE}"\n')
        (repo / "clean.py").write_text("y = 1\n")
        subprocess.run(["git", "-C", str(repo), "add", "clean.py"], check=True)
        stop, _, _, vis, n = check(repo, False, staged=True)
        self.assertEqual((stop, vis, n), ([], "not checked", 1))
        subprocess.run(["git", "-C", str(repo), "add", "leak.py"], check=True)
        stop, *_ = check(repo, False, staged=True)
        self.assertTrue(any("GitHub token" in s for s in stop))

    def test_a_normal_repo_is_read_in_batches_not_one_git_call_per_file(self):
        """blob_size and blob_text (one git call per file each) are only the fallback for paths the batch cannot answer."""
        from unittest import mock
        repo = repo_with({f"n{i}.txt": f"note {i}\n" for i in range(5)} | {"leak.py": f'x = "{FAKE}"\n'})
        with mock.patch.object(guard, "blob_size", side_effect=AssertionError("per-file size call")), \
                mock.patch.object(guard, "blob_text", side_effect=AssertionError("per-file text call")):
            stop, *_ = check(repo, False, staged=True)
        self.assertTrue(any("GitHub token" in s for s in stop), stop)


class NoSecretsShipped(unittest.TestCase):
    """The audit's test (14 Dec 2026): a .dev.vars with an unquoted secret and a file with a Telegram-shaped
    token are both refused."""

    def test_dev_vars_and_a_bare_telegram_token_are_both_refused(self):
        repo = repo_with({".dev.vars": "API_SECRET=plainvalue123\n", "worker/.dev.vars.staging": "X=1\n",
                          "bot.ts": f'const TOKEN = "{FAKE_TELEGRAM}";\n'})
        stop, *_ = check(repo, False, staged=True)
        self.assertIn(".dev.vars: a secrets file by its name", stop)
        self.assertIn("worker/.dev.vars.staging: a secrets file by its name", stop)
        self.assertTrue(any(s.startswith("bot.ts:1: Telegram bot token") for s in stop), stop)
        self.assertFalse(any(FAKE_TELEGRAM in s for s in stop), "the token itself must stay masked")
        self.assertEqual(guard.main(["--staged", str(repo)]), 1)

    def test_a_service_token_is_refused_wherever_it_sits(self):
        self.assertTrue(guard.looks_random(FAKE_SERVICE), "pick another seed: this fake does not look random")
        repo = repo_with({"brain-search-token": FAKE_SERVICE + "\n", "conf.py": f'TOKEN = "{FAKE_SERVICE}"\n',
                          "run.sh": f"export GATEWAY_TOKEN={FAKE_SERVICE}\n"})
        stop, *_ = check(repo, False, staged=True)
        for name in ("brain-search-token:1", "conf.py:1", "run.sh:1"):
            self.assertTrue(any(s.startswith(f"{name}: a bare token of 43 characters") for s in stop), (name, stop))

    def test_every_leak_shape_is_caught_and_harmless_text_is_not(self):
        for line in LEAKS:
            self.assertTrue(guard.shaped_secrets(line), line[:12] + "...")
        for line in HARMLESS:
            self.assertEqual(guard.shaped_secrets(line), [], line)

    def test_templates_placeholders_and_long_names_pass(self):
        repo = repo_with({".dev.vars.example": "API_SECRET=\n", ".env.example": "KEY=\n", "names.py": "\n".join(HARMLESS) + "\n"})
        stop, look, *_ = check(repo, False, staged=True)
        self.assertEqual(stop, [])
        self.assertEqual(guard.main(["--staged", str(repo)]), 0)

    def test_a_dotted_example_value_is_a_placeholder_not_a_literal(self):
        repo = repo_with({"notes.md": 'export ANTHROPIC_API_KEY="sk-ant-..."\n'})
        stop, look, *_ = check(repo, False, staged=True)
        self.assertEqual(stop, [])
        self.assertFalse(any(s.startswith("notes.md:1:") for s in look), look)

    def test_a_dotted_comment_does_not_hide_a_real_literal(self):
        pw = "hunter2" + "Secret9"   # built at run time, like the other fakes
        repo = repo_with({"env.py": f'password = "{pw}"  # see the docs...\n'})
        _, look, *_ = check(repo, False, staged=True)
        self.assertTrue(any(s.startswith("env.py:1: password set to a literal") for s in look), look)

    def test_a_literal_under_a_prefixed_name_is_looked_at(self):
        """CLOUDFLARE_API_KEY and DB_PASSWORD hold secrets too: the keyword follows an underscore."""
        key, pw = "q9Xk2mP7" + "vR4tL8wN", "hunter2" + "Secret9"   # built at run time, like the other fakes
        repo = repo_with({"env.py": f'CLOUDFLARE_API_KEY = "{key}"\nDB_PASSWORD = "{pw}"\n'})
        _, look, *_ = check(repo, False, staged=True)
        self.assertTrue(any(s.startswith("env.py:1: API_KEY set to a literal") for s in look), look)
        self.assertTrue(any(s.startswith("env.py:2: PASSWORD set to a literal") for s in look), look)

    def test_wrangler_state_is_called_out_as_junk(self):
        repo = repo_with({".wrangler/state/v3/d1/db.sqlite": "x\n"})
        _, look, *_ = check(repo, False, staged=True)
        self.assertTrue(any("belongs in .gitignore" in s for s in look), look)


class History(unittest.TestCase):
    def test_a_secret_committed_then_removed_is_still_stopped(self):
        """The unpushed commits still carry it: the push sends the history, not only the last version of each file."""
        repo = Path(tempfile.mkdtemp())
        subprocess.run(["git", "init", "-q", str(repo)], check=True)

        def commit(text):
            (repo / "config.txt").write_text(text)
            subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
            subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "c"],
                           check=True)

        commit(f'aws = "{"AKIA" + "Q7WXZ2MN4PRT6VBK"}"\n')
        commit('aws = "removed"\n')
        stop, *_ = check(repo, False)
        self.assertTrue(any(s.startswith("an unpushed commit: AWS access key") for s in stop), stop)


class PreCommitHook(unittest.TestCase):
    def test_hook_finds_the_kit_copy_when_guard_is_not_linked(self):
        import os
        from unittest import mock
        kit = Path(tempfile.mkdtemp())
        (kit / "hooks").mkdir()
        (kit / "bin").mkdir()
        hook = kit / "hooks/pre-commit"
        hook.write_text(HOOK.read_text())
        (kit / "bin/guard").write_text('#!/bin/sh\necho "guard ran $1"\n')
        (kit / "bin/guard").chmod(0o755)
        link = Path(tempfile.mkdtemp()) / "pre-commit"
        link.symlink_to(hook)  # the way hooks/install.sh links it into a repo
        with mock.patch.dict(os.environ, {"HOME": str(Path(tempfile.mkdtemp()))}):
            r = subprocess.run(["sh", str(link)], capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), "guard ran --staged")


if __name__ == "__main__":
    unittest.main()
