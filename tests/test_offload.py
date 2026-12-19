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

    def test_a_link_back_into_the_source_is_reported_and_a_relative_one_is_not(self):
        import shutil
        with tempfile.TemporaryDirectory() as d:
            src, copy = Path(d) / "src", Path(d) / "copy"
            (src / "sub").mkdir(parents=True)
            (src / "sub" / "data.txt").write_text("x")
            (src / "alias").symlink_to(src / "sub")        # absolute, back into the source
            (src / "rel").symlink_to(os.path.join("sub"))   # relative, still works in the copy
            shutil.copytree(src, copy, symlinks=True)
            problems, info = offload.verify(src, copy, quick=False)
        self.assertTrue(any("points back into the source" in p and "alias" in p for p in problems), problems)
        self.assertEqual(len([p for p in problems if "points back" in p]), 1, problems)
        self.assertEqual(sorted(info["folder_links"]), [f"alias -> {src / 'sub'}", "rel -> sub"])


if __name__ == "__main__":
    unittest.main()
