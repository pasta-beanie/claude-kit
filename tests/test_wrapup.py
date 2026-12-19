"""wrapup's brain reminder. Run from the kit: PYTHONPATH=. .venv/bin/python -m unittest tests.test_wrapup"""
import io
import subprocess
import tempfile
import unittest
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
from unittest import mock

from kit import checkup, repos, wrapup


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def commit(repo, name):
    (repo / name).write_text(name + "\n")
    git(repo, "add", "-A")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", name)


def in_workspace(ws):
    """Point every kit module at a throwaway workspace folder."""
    stack = ExitStack()
    for module in ("common", "wrapup", "repos", "checkup"):
        stack.enter_context(mock.patch(f"kit.{module}.WORKSPACE", ws))
    return stack


class BrainReminderTests(unittest.TestCase):
    def test_no_brain_command_gives_nothing(self):
        with mock.patch("kit.wrapup.shutil.which", return_value=None):
            self.assertEqual(wrapup.brain_inbox(), "")

    def test_failing_brain_gives_nothing(self):
        with mock.patch("kit.wrapup.shutil.which", return_value="/x/brain"), mock.patch("kit.wrapup.run", return_value=""):
            self.assertEqual(wrapup.brain_inbox(), "")

    def test_count_is_passed_through(self):
        with mock.patch("kit.wrapup.shutil.which", return_value="/x/brain"), mock.patch("kit.wrapup.run", return_value="3\n"):
            self.assertEqual(wrapup.brain_inbox(), "3")

    def test_sync_runs_only_when_asked(self):
        with mock.patch("kit.wrapup.brain_inbox", return_value=""), mock.patch("kit.wrapup.subprocess.call") as call, \
                redirect_stdout(io.StringIO()):
            wrapup.main(["/nonexistent"])
            call.assert_not_called()
            wrapup.main(["/nonexistent", "--sync"])
            call.assert_called_once_with(wrapup.sync_command())

    def test_failed_sync_makes_wrapup_exit_nonzero(self):
        with mock.patch("kit.wrapup.brain_inbox", return_value=""), mock.patch("kit.wrapup.subprocess.call", return_value=1), \
                mock.patch("kit.wrapup.sync_command", return_value=["sync"]), redirect_stdout(io.StringIO()):
            self.assertEqual(wrapup.main(["/nonexistent", "--sync"]), 1)

    def test_sync_warnings_are_not_a_wrapup_failure(self):
        with mock.patch("kit.wrapup.brain_inbox", return_value=""), mock.patch("kit.wrapup.subprocess.call", return_value=3), \
                mock.patch("kit.wrapup.sync_command", return_value=["sync"]), redirect_stdout(io.StringIO()):
            self.assertEqual(wrapup.main(["/nonexistent", "--sync"]), 0)

    def test_sync_script_runs_directly_off_windows(self):
        with mock.patch("kit.wrapup.os.name", "posix"):
            self.assertEqual(wrapup.sync_command(), [str(wrapup.KIT / "bin" / "sync")])

    def test_sync_goes_through_sh_on_windows(self):
        with mock.patch("kit.wrapup.os.name", "nt"), mock.patch("kit.wrapup.shutil.which", return_value=__file__):
            self.assertEqual(wrapup.sync_command(), [__file__, str(wrapup.KIT / "bin" / "sync")])

    def test_no_sh_on_windows_is_reported_not_crashed(self):
        with mock.patch("kit.wrapup.os.name", "nt"), mock.patch("kit.wrapup.shutil.which", return_value=None), \
                mock.patch("kit.wrapup.os.path.exists", return_value=False):
            self.assertIsNone(wrapup.sync_command())
        # main itself runs off the fake: on a Mac a faked nt turns every Path into a WindowsPath
        with mock.patch("kit.wrapup.sync_command", return_value=None), mock.patch("kit.wrapup.brain_inbox", return_value=""), \
                mock.patch("kit.wrapup.subprocess.call") as call, redirect_stdout(io.StringIO()) as out:
            self.assertEqual(wrapup.main(["/nonexistent", "--sync"]), 1)
            call.assert_not_called()
            self.assertIn("can't run sync", out.getvalue())

    def wrapup_output(self, count):
        out = io.StringIO()
        with mock.patch("kit.wrapup.brain_inbox", return_value=count), redirect_stdout(out):
            self.assertEqual(wrapup.main(["/nonexistent"]), 0)
        return out.getvalue()

    def test_reminder_is_last_and_shows_the_count(self):
        text = self.wrapup_output("3")
        self.assertIn("Before you end", text)
        self.assertTrue(text.rstrip().endswith("3 capture(s) already wait in the brain inbox for the gardener"))

    def test_reminder_without_brain(self):
        text = self.wrapup_output("")
        self.assertTrue(text.rstrip().endswith('brain capture -t lesson "..."'))
        self.assertNotIn("capture(s) already wait", text)


class StrandedBranches(unittest.TestCase):
    def test_a_local_branch_with_commits_on_no_remote_is_reported(self):
        tmp = Path(tempfile.mkdtemp()).resolve()
        ws, repo = tmp / "ws", tmp / "ws" / "proj"
        repo.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", "--bare", str(tmp / "origin.git")], check=True)
        git(repo, "init", "-q", "-b", "main")
        commit(repo, "a.txt")
        git(repo, "remote", "add", "origin", str(tmp / "origin.git"))
        git(repo, "push", "-q", "-u", "origin", "main")
        commit(repo, "b.txt")   # main now has one commit on no remote
        git(repo, "checkout", "-q", "-b", "feature")   # checked out, with no upstream
        with in_workspace(ws):
            s = repos.state(repo)
        self.assertIn("main: 1 commit(s) not on any remote", s["issues"])
        self.assertEqual(s["stranded"], {"main": 1})

    def test_a_branch_squash_merged_into_the_remote_default_is_not_stranded(self):
        tmp = Path(tempfile.mkdtemp()).resolve()
        ws, repo = tmp / "ws", tmp / "ws" / "proj"
        repo.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", "--bare", str(tmp / "origin.git")], check=True)
        git(repo, "init", "-q", "-b", "main")
        commit(repo, "a.txt")
        git(repo, "remote", "add", "origin", str(tmp / "origin.git"))
        git(repo, "push", "-q", "-u", "origin", "main")
        git(repo, "checkout", "-q", "-b", "feature")
        commit(repo, "feat.txt")
        git(repo, "checkout", "-q", "main")
        git(repo, "merge", "-q", "--squash", "feature")   # same change, new sha on main
        git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "squash feature")
        git(repo, "push", "-q", "origin", "main")
        with in_workspace(ws):
            s = repos.state(repo)
        self.assertEqual(s["stranded"], {})
        self.assertFalse(any("not on any remote" in i for i in s["issues"]), s["issues"])

    def test_a_rename_is_not_squash_merged_while_its_old_name_is_still_on_the_remote_default(self):
        tmp = Path(tempfile.mkdtemp()).resolve()
        ws, repo = tmp / "ws", tmp / "ws" / "proj"
        repo.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", "--bare", str(tmp / "origin.git")], check=True)
        git(repo, "init", "-q", "-b", "main")
        commit(repo, "a.txt")
        git(repo, "remote", "add", "origin", str(tmp / "origin.git"))
        git(repo, "push", "-q", "-u", "origin", "main")
        git(repo, "checkout", "-q", "-b", "feature")
        git(repo, "mv", "a.txt", "b.txt")   # the branch renames a.txt to b.txt
        git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "rename")
        git(repo, "checkout", "-q", "main")
        (repo / "b.txt").write_bytes((repo / "a.txt").read_bytes())   # main has the new name, identical, and keeps a.txt
        git(repo, "add", "-A")
        git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "copy")
        git(repo, "push", "-q", "origin", "main")   # stay on main: stranded checks the other local branches
        with in_workspace(ws):
            s = repos.state(repo)
        self.assertEqual(s["stranded"], {"feature": 1})

    def test_a_timed_out_upstream_check_keeps_the_branch_reported(self):
        tmp = Path(tempfile.mkdtemp()).resolve()
        ws, repo = tmp / "ws", tmp / "ws" / "proj"
        repo.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", "--bare", str(tmp / "origin.git")], check=True)
        git(repo, "init", "-q", "-b", "main")
        commit(repo, "a.txt")
        git(repo, "remote", "add", "origin", str(tmp / "origin.git"))
        git(repo, "push", "-q", "-u", "origin", "main")
        commit(repo, "b.txt")
        git(repo, "checkout", "-q", "-b", "feature")
        real_run = subprocess.run

        def run(args, **kw):
            if "--name-only" in args:
                raise subprocess.TimeoutExpired(args, kw.get("timeout", 20))
            return real_run(args, **kw)
        with in_workspace(ws), mock.patch("kit.repos.subprocess.run", side_effect=run):
            s = repos.state(repo)
        self.assertEqual(s["stranded"], {"main": 1})


class WorkspaceEdges(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.ws = self.tmp / "ws"

    def test_a_branch_with_no_upstream_is_not_called_tidy(self):
        repo = self.ws / "proj"
        repo.mkdir(parents=True)
        git(repo, "init", "-q", "-b", "main")
        commit(repo, "a.txt")
        git(repo, "remote", "add", "origin", str(self.tmp / "remote.git"))
        git(repo, "checkout", "-q", "-b", "feature")
        commit(repo, "b.txt")
        with in_workspace(self.ws), mock.patch("kit.wrapup.brain_inbox", return_value=""), \
                mock.patch("kit.checkup.listening", return_value=[]), mock.patch("kit.checkup.processes", return_value=[]), \
                redirect_stdout(io.StringIO()) as out:
            wrapup.main([str(repo)])
        self.assertNotIn("All tidy.", out.getvalue())
        self.assertIn("!!  branch feature has no upstream, so its commits are not on GitHub", out.getvalue())

    def test_a_fresh_branch_with_nothing_new_is_not_called_unpushed(self):
        repo = self.ws / "proj"
        repo.mkdir(parents=True)
        git(repo, "init", "-q", "-b", "main")
        commit(repo, "a.txt")
        git(repo, "remote", "add", "origin", str(self.tmp / "remote.git"))
        git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        git(repo, "checkout", "-q", "-b", "feature")
        with in_workspace(self.ws), mock.patch("kit.wrapup.brain_inbox", return_value=""), \
                mock.patch("kit.checkup.listening", return_value=[]), mock.patch("kit.checkup.processes", return_value=[]), \
                redirect_stdout(io.StringIO()) as out:
            wrapup.main([str(repo)])
        self.assertNotIn("has no upstream, so its commits are not on GitHub", out.getvalue())
        self.assertIn("ok  no upstream to compare with", out.getvalue())

    def run_wrapup(self, path):
        with in_workspace(self.ws), mock.patch("kit.wrapup.brain_inbox", return_value=""), \
                mock.patch("kit.checkup.listening", return_value=[]), mock.patch("kit.checkup.processes", return_value=[]), \
                redirect_stdout(io.StringIO()) as out:
            wrapup.main([str(path)])
        return out.getvalue()

    def test_a_repo_outside_the_workspace_gets_the_same_checks(self):
        repo = self.tmp / "outside"
        repo.mkdir()
        git(repo, "init", "-q", "-b", "main")
        commit(repo, "a.txt")
        (repo / "a.txt").write_text("changed\n")
        (repo / "b.txt").write_text("new\n")
        self.ws.mkdir()
        text = self.run_wrapup(repo)
        self.assertNotIn("All tidy.", text)
        self.assertIn("!!  1 uncommitted change(s)", text)
        self.assertIn("!!  1 untracked file(s)", text)

    def test_a_path_that_is_not_a_repo_is_not_called_tidy(self):
        self.ws.mkdir()
        text = self.run_wrapup(self.tmp / "typo")
        self.assertNotIn("All tidy.", text)
        self.assertIn("!!  ", text)
        self.assertIn("is not a git repo", text)

    def test_a_listener_in_a_sibling_folder_is_not_the_workspace(self):
        sibling = self.tmp / "ws-old" / "app"
        sibling.mkdir(parents=True)
        self.ws.mkdir()
        listener = [{"port": 8000, "pid": 5, "command": "python", "cwd": str(sibling), "running": "1:00"}]
        with in_workspace(self.ws), mock.patch("kit.checkup.listening", return_value=listener), \
                mock.patch("kit.checkup.processes", return_value=[]), mock.patch("kit.wrapup.brain_inbox", return_value=""), \
                redirect_stdout(io.StringIO()) as out:
            self.assertEqual(wrapup.main([str(self.ws)]), 0)
        self.assertNotIn("port 8000", out.getvalue())

    def test_a_process_in_a_sibling_folder_is_not_listed_as_the_workspace(self):
        procs = [{"pid": 7, "name": "python", "args": f"python {self.tmp}/ws-old/run.py"},
                 {"pid": 8, "name": "python", "args": f"python {self.ws}/run.py"}]
        with in_workspace(self.ws):
            self.assertEqual([p["pid"] for p in checkup.workspace_procs(procs)], [8])


if __name__ == "__main__":
    unittest.main()
