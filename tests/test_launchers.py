import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

BIN = Path(__file__).resolve().parent.parent / "bin"


class MissingVenv(unittest.TestCase):
    def test_each_launcher_names_itself_when_the_venv_is_missing(self):
        names = [p.name for p in BIN.iterdir() if p.name != "sync"]  # sync is plain bash, no venv
        with tempfile.TemporaryDirectory() as d:
            for name in names:  # a copy with no .venv beside it, so the launcher hits its own check
                (Path(d) / "bin").mkdir(exist_ok=True)
                target = Path(d) / "bin" / name
                shutil.copy(BIN / name, target)
                r = subprocess.run(["bash", str(target)], capture_output=True, text=True)
                self.assertEqual(r.returncode, 1, name)
                self.assertTrue(r.stderr.startswith(f"{name}: the kit has no .venv yet"), (name, r.stderr))


if __name__ == "__main__":
    unittest.main()
