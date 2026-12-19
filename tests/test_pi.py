import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kit import pi

GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com"]


def commit(repo: Path, msg: str) -> str:
    subprocess.run(GIT + ["commit", "-q", "--allow-empty", "-m", msg], cwd=repo, check=True)
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()


class PiTest(unittest.TestCase):
    def test_pi_ahead_of_origin_is_not_called_the_same(self):
        repo = Path(tempfile.mkdtemp())
        subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
        a = commit(repo, "A")
        subprocess.run(["git", "update-ref", "refs/remotes/origin/main", a], cwd=repo, check=True)
        b = commit(repo, "B")  # the Pi's sonic-bin is this one commit ahead of origin/main
        out = "\n".join(["@@uptime", "100 0 0", "0 0 0 0 0", "4", "@@temp", "temp=50.0'C", "@@throttled",
                         "throttled=0x0", "@@mem", "8000 6000", "@@disk", "/dev/x 100 50 50000000 50% /",
                         "@@services", "@@tunnel", "active", "@@failed", "@@repo", b, "2 days ago", "0",
                         "@@log", "@@end"])
        with mock.patch.object(pi, "ssh", return_value=out), mock.patch.object(pi, "radio", return_value={"code": "200", "seconds": 0.1}), \
                mock.patch.object(pi, "MAC_REPO", repo):
            R = pi.gather()
        self.assertEqual((R["repo_behind"], R["repo_ahead"]), (0, 1))
        text = pi.report(R)
        self.assertIn("1 commit(s) ahead of the Mac's origin/main", text)
        self.assertNotIn("same as", text)

    def test_pi_diverged_from_origin_says_so(self):
        repo = Path(tempfile.mkdtemp())
        subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
        base = commit(repo, "A")
        empty_tree = subprocess.run(["git", "hash-object", "-t", "tree", "/dev/null"], capture_output=True,
                                    text=True, check=True).stdout.strip()

        def branch_off(parent: str, msg: str) -> str:
            return subprocess.run(GIT + ["commit-tree", empty_tree, "-p", parent, "-m", msg], cwd=repo,
                                  capture_output=True, text=True, check=True).stdout.strip()

        origin = branch_off(base, "B")   # origin/main moved on from A
        pi_head = branch_off(base, "C")  # the Pi's sonic-bin is one commit on its own branch
        subprocess.run(["git", "update-ref", "refs/remotes/origin/main", origin], cwd=repo, check=True)
        out = "\n".join(["@@uptime", "100 0 0", "0 0 0 0 0", "4", "@@temp", "temp=50.0'C", "@@throttled",
                         "throttled=0x0", "@@mem", "8000 6000", "@@disk", "/dev/x 100 50 50000000 50% /",
                         "@@services", "@@tunnel", "active", "@@failed", "@@repo", pi_head, "2 days ago", "0",
                         "@@log", "@@end"])
        with mock.patch.object(pi, "ssh", return_value=out), mock.patch.object(pi, "radio", return_value={"code": "200", "seconds": 0.1}), \
                mock.patch.object(pi, "MAC_REPO", repo):
            R = pi.gather()
        self.assertEqual((R["repo_behind"], R["repo_ahead"]), (1, 1))
        text = pi.report(R)
        self.assertIn("1 commit(s) behind and 1 ahead of the Mac's origin/main (diverged)", text)
        self.assertNotIn("same as", text)


if __name__ == "__main__":
    unittest.main()
