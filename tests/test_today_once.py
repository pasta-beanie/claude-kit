import datetime as dt
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from kit.today import commits, only_once


class OnlyOnce(unittest.TestCase):
    def test_worktree_copies_count_once_under_the_main_checkout(self):
        c = lambda h: {"hash": h, "when": "", "subject": "", "files": 1}
        ws = Path("/w")
        found = {ws / ".jobs/brain-1": [c("a"), c("b"), c("x")], ws / "brain": [c("a"), c("b")], ws / "kit": [c("k")]}
        got = only_once(found)
        self.assertEqual({str(k): [r["hash"] for r in v] for k, v in got.items()},
                         {"/w/.jobs/brain-1": ["x"], "/w/brain": ["a", "b"], "/w/kit": ["k"]})


class CommitDay(unittest.TestCase):
    def test_a_backdated_commit_shows_the_day_it_was_committed(self):
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["git", "init", "-q", d], check=True)
            (Path(d) / "a.txt").write_text("a")
            subprocess.run(["git", "-C", d, "add", "-A"], check=True)
            env = dict(os.environ, GIT_AUTHOR_DATE="2020-01-02 12:00")   # authored long ago, committed now
            subprocess.run(["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "old"],
                           env=env, check=True)
            rows = commits(d, "1 day ago")
        self.assertEqual(rows[0]["when"][:10], dt.date.today().isoformat(), rows)

    def test_a_stash_entry_is_not_a_commit_done_today(self):
        with tempfile.TemporaryDirectory() as d:
            ident = ["-c", "user.name=t", "-c", "user.email=t@t"]
            subprocess.run(["git", "init", "-q", d], check=True)
            (Path(d) / "a.txt").write_text("a")
            subprocess.run(["git", "-C", d, "add", "-A"], check=True)
            subprocess.run(["git", "-C", d, *ident, "commit", "-q", "-m", "Fix the parser"], check=True)
            (Path(d) / "a.txt").write_text("b")
            subprocess.run(["git", "-C", d, *ident, "stash", "-q"], check=True)   # leaves a stash entry in refs/stash
            rows = commits(d, "1 day ago")
        self.assertEqual([r["subject"] for r in rows], ["Fix the parser"], rows)


if __name__ == "__main__":
    unittest.main()
