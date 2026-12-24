import json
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

    def test_only_the_executive_sends(self):
        py, worker = "/Library/Python.app/Contents/MacOS/Python -B ", str(tell.SENDERS[0])
        claude = "/Users/x/Library/Application Support/Claude/claude.app/Contents/MacOS/claude --args"
        for above, sends in (([py + worker], True), (["/bin/bash x", py + str(tell.SENDERS[1]) + " run --timed"], True), (["zsh -c tell hi", claude], False),
                             (["claude -p --input-format x", py + worker], False), ([py + "/x/standing.py run"], False), ([], False),
                             (["/bin/zsh -c echo " + worker], False), ([py + worker + ".bak"], False)):
            self.assertEqual(tell.from_executive(above), sends, above)
        self.assertEqual((tell.from_executive(None), tell.from_executive(None, wake=True)), (False, True))

    def test_everything_else_is_kept_for_the_executive_and_never_sent(self):
        real = tell.INBOX, tell.callers, tell.config
        with tempfile.TemporaryDirectory() as d:
            tell.INBOX, tell.callers = Path(d) / "inbox", lambda: ["/bin/zsh -c x", "claude -p"]
            tell.config = lambda: self.fail("it went on to send")
            try:
                self.assertEqual([tell.send("hello"), tell.send("spoken", voice=True, caption="shown"), tell.send("now", wake=True)], [0, 0, 0])
            finally:
                tell.INBOX, tell.callers, tell.config = real
            kept = [json.loads(f.read_text()) for f in sorted((Path(d) / "inbox").glob("*.json"))]
        self.assertEqual([k["text"] for k in kept], ["hello", "shown", "now"])
        self.assertEqual(kept[0]["from"], "claude -p")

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
