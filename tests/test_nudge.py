import importlib.util
import tempfile
import unittest
from pathlib import Path

from kit import nudge

spec = importlib.util.spec_from_file_location("nudge_hook", Path(__file__).parent.parent / "hooks" / "nudge_hook.py")
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)


class Nudge(unittest.TestCase):
    def test_a_nudge_is_handed_over_once_to_its_own_session(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            nudge.write("0c58e1e6", "merge when done", folder)
            nudge.write("0c58e1e6", "and push", folder)
            self.assertIsNone(hook.take("aaaaaaaa-1111", folder))
            text = hook.take("0c58e1e6-82dd-4e6e-95f4-64f6590cb3fe", folder)
            self.assertIn("merge when done", text)
            self.assertIn("and push", text)
            self.assertIsNone(hook.take("0c58e1e6-82dd-4e6e-95f4-64f6590cb3fe", folder))
            self.assertEqual(len(list((folder / "delivered").glob("*.txt"))), 1)

    def test_bad_ids_and_empty_text_are_refused(self):
        with tempfile.TemporaryDirectory() as d:
            for sid, text in (("../x", "hi"), ("0C58E1E6", "hi"), ("0c58e1e6", "  ")):
                with self.assertRaises(SystemExit):
                    nudge.write(sid, text, Path(d))
            self.assertIsNone(hook.take(None, Path(d)))


if __name__ == "__main__":
    unittest.main()
