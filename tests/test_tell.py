import tempfile
import unittest
from pathlib import Path

from kit import tell


class TellTest(unittest.TestCase):
    def test_config(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "t.json"
            self.assertIsNone(tell.config(p))  # no file means off
            p.write_text('{"token": "123:abc", "chat_id": 0}')
            self.assertIsNone(tell.config(p))  # no chat yet means off
            p.write_text('{"token": "123:abc", "chat_id": 42}')
            self.assertEqual(tell.config(p), ("123:abc", 42))

    def test_rate_limit(self):
        with tempfile.TemporaryDirectory() as d:
            s = Path(d) / "last"
            self.assertEqual(tell.too_soon(1000, s), 0)
            s.write_text("1000")
            self.assertEqual(tell.too_soon(1010, s), 20)
            self.assertEqual(tell.too_soon(1031, s), 0)

    def test_clip(self):
        self.assertEqual(tell.clip("  hi "), "hi")
        self.assertLessEqual(len(tell.clip("x" * 9000)), tell.LIMIT)


if __name__ == "__main__":
    unittest.main()
