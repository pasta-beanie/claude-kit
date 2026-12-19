import json
import os
import tempfile
import time
import unittest
from pathlib import Path

from kit import quota


def line(primary, secondary):
    return json.dumps({"type": "event_msg", "payload": {"type": "token_count", "rate_limits": {
        "limit_id": "codex", "primary": primary, "secondary": secondary}}})


class Quota(unittest.TestCase):
    def test_newest_non_null_reading_wins(self):
        with tempfile.TemporaryDirectory() as d:
            old = Path(d, "2026/12/14/a.jsonl"); old.parent.mkdir(parents=True); old.write_text(
                line({"used_percent": 10.0, "window_minutes": 300, "resets_at": 1}, None) + "\n")
            new = Path(d, "2026/12/15/b.jsonl"); new.parent.mkdir(parents=True); new.write_text(
                line({"used_percent": 32.0, "window_minutes": 300, "resets_at": 2},
                     {"used_percent": 83.0, "window_minutes": 10080, "resets_at": 3}) + "\n"
                + line({"used_percent": None, "window_minutes": 300, "resets_at": None}, None) + "\n")
            os.utime(old, (time.time() - 3600,) * 2)
            age, got = quota.latest(Path(d))
            self.assertLess(age, 60)
            self.assertEqual([(w["window"], w["used"]) for w in quota.windows(got)], [("5 h", 32), ("week", 83)])

    def test_stale_reading_after_failed_refresh_is_not_room(self):
        import contextlib
        import io
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            old = Path(d, "2026/12/13/a.jsonl"); old.parent.mkdir(parents=True); old.write_text(
                line({"used_percent": 57.0, "window_minutes": 10080, "resets_at": 3}, None) + "\n")
            os.utime(old, (time.time() - 2 * 86400,) * 2)
            real_latest = quota.latest
            out = io.StringIO()
            with mock.patch.object(quota, "latest", lambda: real_latest(Path(d))), mock.patch.object(quota, "refresh"), \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(quota.main(["--json"]), 2)
            self.assertEqual(json.loads(out.getvalue())["family"], "codex")

    def test_no_reading(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(quota.latest(Path(d)))


if __name__ == "__main__":
    unittest.main()
