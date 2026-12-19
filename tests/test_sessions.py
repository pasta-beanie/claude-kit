import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from kit import sessions


def ev(t, s, e, x="", **kw):
    return json.dumps({"t": t, "s": s, "p": "proj", "e": e, "x": x, **kw})


class Sessions(unittest.TestCase):
    def test_plan_changes_replay_onto_the_list(self):
        items = sessions.apply_plan([], json.dumps({"i": [["a", "in_progress"], ["b", "pending"], ["c", "pending"]]}))
        self.assertEqual(sessions.plan_step(items), "1/3 a")
        items = sessions.apply_plan(items, '{"adv":1}')
        self.assertEqual(sessions.plan_step(items), "2/3 b")
        items = sessions.apply_plan(items, '{"done":[2],"start":3}')
        self.assertEqual(sessions.plan_step(items), "3/3 c")
        self.assertEqual(sessions.apply_plan(items, "not json"), items)

    def test_summary_states_and_words_stay_out_by_default(self):
        now = time.time()
        with tempfile.TemporaryDirectory() as d, mock.patch.object(sessions, "PET_DIR", Path(d)):
            sessions.day_file(now).write_text("\n".join([
                ev(now - 10, "aaaa", "tool", "Run the tests"),
                ev(now - 5, "aaaa", "tool", "subagent step", sub=1),
                ev(now - 600, "bbbb", "prompt", "my private words"),
                ev(now - 590, "bbbb", "wait", "asks you: which one?"),
                ev(now - 900, "cccc", "end", "session ended"),
                "garbage"]) + "\n")
            got = {s["id"]: s for s in sessions.summary(sessions.read(now - 3600, now), now)}
        self.assertEqual(got["aaaa"]["state"], "working")
        self.assertEqual(got["aaaa"]["doing"], "Run the tests")
        self.assertEqual(got["bbbb"]["state"], "waiting")
        self.assertEqual(got["bbbb"]["doing"], "asking Ben a question")
        self.assertEqual(got["cccc"]["state"], "ended")
        self.assertNotIn("private", json.dumps(list(got.values())))
        self.assertEqual(sessions.describe({"e": "prompt", "x": "hi"}, text=True), "hi")

    def test_a_window_over_two_days_reads_the_days_in_between(self):
        now = time.time()
        with tempfile.TemporaryDirectory() as d, mock.patch.object(sessions, "PET_DIR", Path(d)):
            for days_back in (3, 2, 1, 0):
                t = now - days_back * 86400 + 60
                sessions.day_file(t).write_text(ev(t, f"day{days_back}", "tool", "step") + "\n")
            got = sessions.read(now - 72 * 3600, now)
        self.assertEqual([d["s"] for d in got], ["day3", "day2", "day1", "day0"])


if __name__ == "__main__":
    unittest.main()
