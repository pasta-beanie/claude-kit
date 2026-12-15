import unittest
from pathlib import Path

from kit.today import only_once


class OnlyOnce(unittest.TestCase):
    def test_worktree_copies_count_once_under_the_main_checkout(self):
        c = lambda h: {"hash": h, "when": "", "subject": "", "files": 1}
        ws = Path("/w")
        found = {ws / ".jobs/brain-1": [c("a"), c("b"), c("x")], ws / "brain": [c("a"), c("b")], ws / "kit": [c("k")]}
        got = only_once(found)
        self.assertEqual({str(k): [r["hash"] for r in v] for k, v in got.items()},
                         {"/w/.jobs/brain-1": ["x"], "/w/brain": ["a", "b"], "/w/kit": ["k"]})


if __name__ == "__main__":
    unittest.main()
