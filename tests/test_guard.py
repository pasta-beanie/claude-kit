import subprocess
import tempfile
import unittest
from pathlib import Path

from kit.guard import check

FAKE = "ghp_" + "a" * 36  # split so guard doesn't flag this file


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


if __name__ == "__main__":
    unittest.main()
