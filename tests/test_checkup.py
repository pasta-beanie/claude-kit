import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from kit import checkup


class Worktrees(unittest.TestCase):
    def test_an_edit_inside_a_worktree_counts_as_recent(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            wt = root / "proj/.claude/worktrees/job1"
            (wt / "src").mkdir(parents=True)
            (wt / "src/a.py").write_text("x")
            old = time.time() - 10 * 86400
            os.utime(wt / "src", (old, old))
            os.utime(wt, (old, old))
            (wt / "src/a.py").write_text("y")  # edited today, the folder entries are untouched
            with mock.patch.object(checkup, "WORKSPACE", root):
                got = checkup.worktrees()
        self.assertEqual(len(got), 1)
        self.assertLess(got[0]["age_days"], 1)

    def test_generated_folders_are_not_walked(self):
        with tempfile.TemporaryDirectory() as d:
            wt = Path(d)
            (wt / "src").mkdir()
            (wt / "src/a.py").write_text("x")
            (wt / "node_modules/pkg").mkdir(parents=True)
            (wt / "node_modules/pkg/i.js").write_text("y")
            old = time.time() - 10 * 86400
            for p in [wt, wt / "src", wt / "src/a.py", wt / "node_modules", wt / "node_modules/pkg", wt / "node_modules/pkg/i.js"]:
                os.utime(p, (old, old))
            (wt / "node_modules/pkg/i.js").write_text("z")  # churn inside a dependency folder only
            self.assertLess(time.time() - checkup.newest_mtime(wt), 86400 * 11)
            self.assertGreater(time.time() - checkup.newest_mtime(wt), 86400 * 9)

    def test_names_folder_before_shell_separators(self):
        ws = "/Users/ben/Documents/claude"
        self.assertTrue(checkup._names_folder(ws, "/bin/sh -c cd /Users/ben/Documents/claude&&python3 srv.py"))
        self.assertTrue(checkup._names_folder(ws, "/usr/bin/env sh -c cd /Users/ben/Documents/claude;python3 srv.py"))
        self.assertFalse(checkup._names_folder(ws, "node /Users/ben/Documents/claude-old/server.js"))
        self.assertFalse(checkup._names_folder(ws, "vim /Users/ben/Documents/claude.md"))


class Listening(unittest.TestCase):
    def test_the_folders_of_all_listeners_come_from_one_lsof_call(self):
        listen = "p101\ncnode\nn*:3000\np202\ncpython\nn*:8000\nn*:8001\n"
        cwd = subprocess.CompletedProcess([], 1, stdout="p101\nfcwd\nn/Users/ben/proj\np202\nfcwd\nn/tmp/other\n")
        with mock.patch.object(checkup, "run", return_value=listen) as run, \
                mock.patch.object(checkup.subprocess, "run", return_value=cwd) as lsof:
            rows = checkup.listening({})
        self.assertEqual(run.call_count, 1)
        self.assertEqual(lsof.call_count, 1)
        self.assertEqual(sorted((r["port"], r["cwd"]) for r in rows),
                         [(3000, "/Users/ben/proj"), (8000, "/tmp/other"), (8001, "/tmp/other")])


if __name__ == "__main__":
    unittest.main()
