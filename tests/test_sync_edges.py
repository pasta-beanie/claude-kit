"""bin/sync on small made-up workspaces: diverged branches, missing folders, names with spaces, a stop halfway and
uncommitted work. Every remote is a bare repo in a temporary folder, so nothing leaves the machine.

Run from the claude-kit root: python3 -m unittest tests.test_sync_edges
SYNC_UNDER_TEST=<path> runs the same tests against another copy of the script (used to show a test fails before a fix).
"""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SYNC = Path(os.environ.get("SYNC_UNDER_TEST") or Path(__file__).resolve().parent.parent / "bin" / "sync")
SCRATCH = os.environ.get("SYNC_TEST_TMP")   # where the throwaway workspaces go (default: the system temp folder)


def git(cwd, *args, check=True):
    r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True)
    if check and r.returncode:
        raise AssertionError(f"git {' '.join(args)} failed in {cwd}: {r.stderr}")
    return r.stdout.strip()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir=SCRATCH)).resolve()
        self.ws = self.tmp / "ws"
        self.ws.mkdir()
        self.hooks = self.tmp / "no-hooks"
        # No template hooks in the throwaway repos (and some sandboxes refuse writes to .git/hooks).
        (self.tmp / "no-template").mkdir()
        os.environ["GIT_TEMPLATE_DIR"] = str(self.tmp / "no-template")

    def config(self, path):
        git(path, "config", "user.email", "t@t")
        git(path, "config", "user.name", "t")
        git(path, "config", "core.hooksPath", str(self.hooks))

    def repo(self, rel, files=None):
        """A repo at ws/<rel> with one pushed commit and a bare 'GitHub' next to the workspace."""
        remote = self.tmp / "remotes" / (rel.replace("/", "_") + ".git")
        remote.parent.mkdir(exist_ok=True)
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
        path = self.ws / rel if rel != "." else self.ws
        path.mkdir(parents=True, exist_ok=True)
        git(path, "init", "-q", "-b", "main")
        self.config(path)
        for name, text in (files or {"README.txt": "start\n"}).items():
            (path / name).parent.mkdir(parents=True, exist_ok=True)
            (path / name).write_text(text)
        git(path, "add", "-A")
        git(path, "commit", "-q", "-m", "start")
        git(path, "remote", "add", "origin", str(remote))
        git(path, "push", "-q", "-u", "origin", "main")
        return path

    def clone(self, path):
        """Another machine: a second clone of path's remote."""
        other = self.tmp / ("other-" + str(len(list(self.tmp.glob("other-*")))))
        subprocess.run(["git", "clone", "-q", git(path, "remote", "get-url", "origin"), str(other)], check=True,
                       capture_output=True)
        self.config(other)
        return other

    def commit(self, path, name, text="change\n", msg=None):
        (path / name).parent.mkdir(parents=True, exist_ok=True)
        (path / name).write_text(text)
        git(path, "add", "-A")
        git(path, "commit", "-q", "-m", msg or name)

    def conf(self, *lines):
        (self.ws / "sync.conf").write_text("\n".join(lines) + "\n")

    def sync(self, *args):
        r = subprocess.run(["bash", str(SYNC), *args], env=dict(os.environ, SYNC_ROOT=str(self.ws)),
                           capture_output=True, text=True, timeout=60)
        return r.returncode, r.stdout + r.stderr

    def unpushed(self, path):
        return int(git(path, "rev-list", "--count", "@{u}..HEAD"))


class Diverged(Base):
    def test_plain_divergence_rebases_and_pushes(self):
        a = self.repo("a")
        self.conf("skip .", "auto a")
        other = self.clone(a)
        self.commit(other, "theirs.txt")
        git(other, "push", "-q")
        self.commit(a, "mine.txt")
        code, out = self.sync()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.unpushed(a), 0, out)
        self.assertTrue((a / "theirs.txt").exists() and (a / "mine.txt").exists(), out)

    def test_divergence_keeps_local_merges(self):
        """The 24 Dec fix stopped the rebase from flattening merged worker branches when GitHub had nothing new.
        When GitHub has something new too, the rebase still flattened them: the worker branch no longer meets main."""
        a = self.repo("a")
        self.conf("skip .", "auto a")
        other = self.clone(a)
        self.commit(other, "theirs.txt")
        git(other, "push", "-q")
        git(a, "checkout", "-q", "-b", "job")
        self.commit(a, "job.txt")
        job_tip = git(a, "rev-parse", "HEAD")
        git(a, "checkout", "-q", "main")
        git(a, "merge", "-q", "--no-ff", "--no-edit", "job")
        code, out = self.sync()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.unpushed(a), 0, out)
        self.assertTrue((a / "theirs.txt").exists(), out)
        ancestor = subprocess.run(["git", "-C", str(a), "merge-base", "--is-ancestor", job_tip, "HEAD"]).returncode
        self.assertEqual(ancestor, 0, "the merged job branch is no longer part of main after sync\n" + out)

    def test_divergence_with_merges_and_a_conflict_leaves_the_repo_as_it_was(self):
        a = self.repo("a")
        self.conf("skip .", "auto a")
        other = self.clone(a)
        self.commit(other, "README.txt", "theirs\n")
        git(other, "push", "-q")
        git(a, "checkout", "-q", "-b", "job")
        self.commit(a, "README.txt", "mine\n")
        git(a, "checkout", "-q", "main")
        git(a, "merge", "-q", "--no-ff", "--no-edit", "job")
        before = git(a, "rev-parse", "HEAD")
        code, out = self.sync()
        self.assertEqual(code, 3, out)
        self.assertIn("conflict in: README.txt", out)
        self.assertEqual((git(a, "rev-parse", "HEAD"), git(a, "status", "--porcelain")), (before, ""), out)
        self.assertFalse((a / ".git" / "MERGE_HEAD").exists())

    def test_divergence_with_a_conflict_leaves_the_repo_as_it_was(self):
        a = self.repo("a")
        self.conf("skip .", "auto a")
        other = self.clone(a)
        self.commit(other, "README.txt", "theirs\n")
        git(other, "push", "-q")
        self.commit(a, "README.txt", "mine\n")
        before = git(a, "rev-parse", "HEAD")
        code, out = self.sync()
        self.assertEqual(code, 3, out)
        self.assertIn("conflict in: README.txt", out)
        self.assertEqual(git(a, "rev-parse", "HEAD"), before)
        self.assertEqual(git(a, "status", "--porcelain"), "")


class MissingFolder(Base):
    def test_listed_repo_not_cloned_here_is_quietly_absent(self):
        a = self.repo("a")
        self.conf("skip .", "auto a", "auto not-cloned")
        (a / "n.txt").write_text("x\n")
        code, out = self.sync()
        self.assertEqual(code, 0, out)

    def test_missing_remote_folder_is_an_error_not_a_success(self):
        a = self.repo("a")
        self.conf("skip .", "auto a")
        url = git(a, "remote", "get-url", "origin")
        os.rename(url, url + ".moved")
        (a / "n.txt").write_text("x\n")
        code, out = self.sync()
        self.assertEqual(code, 1, out)
        self.assertIn("✗ a", out)

    def test_nested_repo_is_not_committed_as_an_empty_folder(self):
        """A new repo inside an auto repo, before anyone adds it to .gitignore: `git add -A` stages it as a bare
        gitlink. The other machine then gets an empty folder where the repo should be, and nothing says so."""
        self.repo(".")
        self.repo("newproj")
        self.conf("auto .", "auto newproj")
        git(self.ws, "add", "sync.conf")
        git(self.ws, "commit", "-q", "-m", "conf")
        git(self.ws, "push", "-q")
        code, out = self.sync()
        tree = git(self.ws, "ls-tree", "HEAD")
        self.assertNotIn("160000", tree, out)   # 160000 = a gitlink, a pointer to another repo's commit
        self.assertNotEqual(code, 0, out)
        self.assertIn("newproj", out)


class Spaces(Base):
    def test_repo_and_file_names_with_spaces(self):
        a = self.repo("my projects/a b")
        self.conf("skip .", "auto my projects/a b")
        (a / "two words.txt").write_text("x\n")
        code, out = self.sync()
        self.assertEqual(code, 0, out)
        self.assertEqual((self.unpushed(a), git(a, "status", "--porcelain")), (0, ""), out)
        code, out = self.sync("--list")
        self.assertIn("auto   my projects/a b", out)

    def test_secret_file_name_in_a_quoted_path_is_still_refused_on_push(self):
        """git quotes unusual paths ("caf\\303\\251/.env") in --name-only output unless -z is given. The quote stuck to
        the file name, so the .env check in check_outgoing never matched."""
        a = self.repo("a")
        self.conf("skip .", "push a")
        self.commit(a, "café/.env", "X=1\n")
        code, out = self.sync()
        self.assertNotEqual(code, 0, out)
        self.assertIn("refused to push", out)
        self.assertEqual(self.unpushed(a), 1)

    def test_secret_file_name_with_a_space_in_the_folder_is_refused_on_push(self):
        a = self.repo("a")
        self.conf("skip .", "push a")
        self.commit(a, "my keys/.env", "X=1\n")
        code, out = self.sync()
        self.assertIn("refused to push", out)
        self.assertEqual(self.unpushed(a), 1)


class StopHalfway(Base):
    def test_a_rebase_left_over_from_a_stopped_run_is_reported_and_left_alone(self):
        a = self.repo("a")
        self.conf("skip .", "auto a")
        other = self.clone(a)
        self.commit(other, "README.txt", "theirs\n")
        git(other, "push", "-q")
        self.commit(a, "README.txt", "mine\n")
        git(a, "fetch", "-q")
        git(a, "rebase", "@{u}", check=False)   # stops on the conflict, as a killed sync would leave it
        code, out = self.sync()
        self.assertEqual(code, 1, out)
        self.assertIn("middle of a rebase", out)

    def test_a_stale_index_lock_fails_loudly(self):
        a = self.repo("a")
        self.conf("skip .", "auto a")
        (a / "n.txt").write_text("x\n")
        (a / ".git" / "index.lock").write_text("")
        code, out = self.sync()
        self.assertEqual(code, 1, out)
        self.assertEqual(self.unpushed(a), 0)

    def test_files_staged_by_a_stopped_run_are_committed_next_time(self):
        a = self.repo("a")
        self.conf("skip .", "auto a")
        (a / "n.txt").write_text("x\n")
        git(a, "add", "-A")   # what a run stopped between `git add -A` and `git commit` leaves
        code, out = self.sync()
        self.assertEqual(code, 0, out)
        self.assertEqual((self.unpushed(a), git(a, "status", "--porcelain")), (0, ""), out)

    def test_one_failing_repo_does_not_stop_the_rest(self):
        a = self.repo("a")
        b = self.repo("b")
        self.conf("skip .", "auto a", "auto b")
        git(a, "remote", "remove", "origin")
        (b / "n.txt").write_text("x\n")
        code, out = self.sync()
        self.assertEqual(code, 1, out)
        self.assertEqual((self.unpushed(b), git(b, "status", "--porcelain")), (0, ""), out)


class UncommittedWork(Base):
    def test_conflict_markers_from_a_stash_pop_are_not_committed(self):
        """`git stash pop` that conflicts leaves files unmerged (UU) with no MERGE_HEAD, so mid_operation misses it,
        and `git add -A` committed and pushed the <<<<<<< markers."""
        a = self.repo("a")
        self.conf("skip .", "auto a")
        (a / "README.txt").write_text("stashed edit\n")
        git(a, "stash", "-q")
        self.commit(a, "README.txt", "committed edit\n")
        git(a, "push", "-q")
        git(a, "stash", "pop", check=False)
        self.assertIn("UU README.txt", git(a, "status", "--porcelain"))
        code, out = self.sync()
        self.assertNotIn("<<<<<<<", git(a, "show", "@{u}:README.txt"), out)
        self.assertNotEqual(code, 0, out)

    def test_push_mode_never_commits_loose_work(self):
        a = self.repo("a")
        self.conf("skip .", "push a")
        other = self.clone(a)
        self.commit(other, "theirs.txt")
        git(other, "push", "-q")
        (a / "loose.txt").write_text("x\n")
        code, out = self.sync()
        self.assertEqual(code, 3, out)
        self.assertIn("?? loose.txt", git(a, "status", "--porcelain"))
        self.assertTrue((a / "theirs.txt").exists(), out)

    def test_half_staged_file_is_left_alone(self):
        a = self.repo("a")
        self.conf("skip .", "auto a")
        (a / "README.txt").write_text("staged\n")
        git(a, "add", "README.txt")
        (a / "README.txt").write_text("staged then edited\n")
        code, out = self.sync()
        self.assertEqual(code, 3, out)
        self.assertIn("half-staged", out)
        self.assertEqual(git(a, "show", ":README.txt"), "staged")

    def test_dirty_diverged_push_repo_changes_nothing(self):
        a = self.repo("a")
        self.conf("skip .", "push a")
        other = self.clone(a)
        self.commit(other, "theirs.txt")
        git(other, "push", "-q")
        self.commit(a, "mine.txt")
        (a / "loose.txt").write_text("x\n")
        before = git(a, "rev-parse", "HEAD")
        code, out = self.sync()
        self.assertEqual(code, 3, out)
        self.assertEqual(git(a, "rev-parse", "HEAD"), before)


if __name__ == "__main__":
    unittest.main()
