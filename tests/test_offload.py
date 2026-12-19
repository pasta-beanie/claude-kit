import os
import stat
import tempfile
import unittest
from pathlib import Path

from kit import offload


class OffloadTest(unittest.TestCase):
    def test_verify_reports_a_folder_it_cannot_read(self):
        with tempfile.TemporaryDirectory() as d:
            src, dst = Path(d) / "src", Path(d) / "dst"
            (src / "sub").mkdir(parents=True)
            dst.mkdir()
            (src / "a.txt").write_text("a")
            (src / "sub" / "b.txt").write_text("b")
            (dst / "a.txt").write_text("a")
            os.chmod(src / "sub", 0)
            try:
                problems, _ = offload.verify(src, dst, quick=False)
            finally:
                os.chmod(src / "sub", stat.S_IRWXU)
        self.assertTrue(any("could not read folder" in p and "sub" in p for p in problems), problems)


if __name__ == "__main__":
    unittest.main()
