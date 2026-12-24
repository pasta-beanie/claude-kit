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

    def test_nights_are_silent_unless_it_must_wake_him(self):
        self.assertEqual([tell.silent(False, h) for h in (22, 23, 0, 6, 7)], [False, True, True, True, False])
        self.assertFalse(any(tell.silent(True, h) for h in range(24)))

    def test_flags(self):
        seen = []
        real, tell.send = tell.send, lambda text, voice=False, caption=None, wake=False: seen.append((text, voice, wake)) or 0
        try:
            for argv in (["hi", "there"], ["--wake", "up"], ["--voice", "--wake", "up"], ["say", "--wake"]):
                tell.main(argv)
        finally:
            tell.send = real
        self.assertEqual(seen, [("hi there", False, False), ("up", False, True), ("up", True, True), ("say --wake", False, False)])

    def test_clip(self):
        self.assertEqual(tell.clip("  hi "), "hi")
        self.assertLessEqual(len(tell.clip("x" * 9000)), tell.LIMIT)

    def test_multipart(self):
        body, ctype = tell.multipart({"chat_id": "42"}, "voice", "a.ogg", b"OGGDATA")
        b = ctype.split("boundary=")[1]
        self.assertTrue(body.startswith(f"--{b}".encode()) and body.endswith(f"--{b}--\r\n".encode()))
        self.assertIn(b'name="chat_id"\r\n\r\n42', body)
        self.assertIn(b"OGGDATA", body)


if __name__ == "__main__":
    unittest.main()
