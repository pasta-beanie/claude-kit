import contextlib
import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kit import drop


class DropTest(unittest.TestCase):
    def test_what_counts_as_a_drop(self):
        for t in ("https://youtu.be/abc", "  http://example.com", "idea: a patch", "/drop thing", "Note: x", "drop: y"):
            self.assertTrue(drop.is_drop(t), t)
        for t in ("", "fix the build", "drop the table", "can you read https://x.com"):
            self.assertFalse(drop.is_drop(t), t)  # normal requests still go to a full Claude run

    def test_kinds(self):
        self.assertEqual(drop.parse("https://www.youtube.com/watch?v=abc")["kind"], "youtube")
        self.assertEqual(drop.parse("https://youtu.be/abc?t=3 great bit on BCIs")["kind"], "youtube")
        self.assertEqual(drop.parse("https://youtube.com/shorts/xyz")["kind"], "youtube")
        a = drop.parse("https://example.com/post).", source="telegram")
        self.assertEqual((a["kind"], a["url"], a["source"], a["status"]), ("link", "https://example.com/post", "telegram", "waiting"))
        i = drop.parse("idea: sonify EEG alpha into the Pi radio")
        self.assertEqual((i["kind"], i["url"], i["text"]), ("idea", "", "sonify EEG alpha into the Pi radio"))
        # a link inside an idea text is still a link item, with Ben's words kept
        self.assertEqual(drop.parse("idea: like https://example.org but for sound")["kind"], "link")

    def test_link_keeps_its_own_closing_bracket(self):
        self.assertEqual(drop.parse("https://en.wikipedia.org/wiki/Python_(programming_language)")["url"],
                         "https://en.wikipedia.org/wiki/Python_(programming_language)")

    def test_command_words_inside_text_are_queued(self):
        tmp = Path(tempfile.mkdtemp())
        with mock.patch.object(drop, "DIR", tmp), mock.patch.object(drop, "QUEUE", tmp / "q.jsonl"), \
                mock.patch.object(drop, "IO_LOCK", tmp / "io.lock"), mock.patch.object(drop, "kick"):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(drop.main(["list", "of", "ideas", "for", "the", "Pi"]), 0)
        items = [json.loads(l) for l in (tmp / "q.jsonl").read_text().splitlines()]
        self.assertEqual([i["text"] for i in items], ["list of ideas for the Pi"])

    def test_a_link_from_the_phone_leaves_its_job_to_the_link_board(self):
        item = drop.parse("https://example.org/a", source="telegram")
        a = {"title": "T", "summary": "s", "type": "source", "tell": "t", "job": {"text": "build it", "expect": "3 sales"}}
        with mock.patch.object(drop.subprocess, "run") as ran, mock.patch.object(drop, "LINK_BOARD", Path(__file__)):
            self.assertIn("Link Board", drop.file_it(item, a))
        self.assertEqual(ran.call_count, 1)  # the brain note only, no job

    def test_job_idea_uses_the_job_board_add(self):
        item = drop.parse("idea: a patch for the Pi radio", source="mac")
        a = {"title": "Pi radio patch", "summary": "S", "type": "idea", "tell": "L",
             "job": {"text": "build it", "goal": "money", "expect": "3 sales"}}
        calls = []

        def fake_run(cmd, **kw):
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, stdout="J7 [proposed] Pi radio patch\n", stderr="")
        with mock.patch.object(drop.subprocess, "run", side_effect=fake_run):
            extra = drop.file_it(item, a)
        job_cmd = calls[1]
        self.assertEqual(Path(job_cmd[1]).parts[-3:], (".claude", "scripts", "jobs.py"))
        self.assertEqual(job_cmd[2], "add")
        self.assertIn("--done-when", job_cmd)
        self.assertNotIn("--ben", job_cmd)  # Ben's yes is still needed
        self.assertIn("(job 7)", extra)

    def test_unreadable_queue_line_keeps_the_rest(self):
        tmp = Path(tempfile.mkdtemp())
        q = tmp / "q.jsonl"
        q.write_text('{"id": "aa", "status": "waiting"}\n{"id": "bb", "sta\n')
        with mock.patch.object(drop, "DIR", tmp), mock.patch.object(drop, "QUEUE", q), \
                mock.patch.object(drop, "IO_LOCK", tmp / "io.lock"):
            self.assertEqual([i["id"] for i in drop.read()], ["aa"])
            self.assertEqual(drop.add({"id": "cc", "status": "waiting"}), 2)
            with self.assertRaises(ValueError):
                drop.update("aa", status="done")  # must not rewrite the file and lose the torn line
        self.assertIn('"sta\n', q.read_text())

    def test_a_drop_cut_off_by_a_restart_is_picked_up_again_and_list_names_bad_lines(self):
        tmp = Path(tempfile.mkdtemp())
        q = tmp / "q.jsonl"
        q.write_text(json.dumps({**drop.parse("idea: x"), "status": "working"}) + "\n")
        with mock.patch.object(drop, "DIR", tmp), mock.patch.object(drop, "QUEUE", q), \
                mock.patch.object(drop, "IO_LOCK", tmp / "io.lock"), mock.patch.object(drop, "PICK_LOCK", tmp / "p.lock"), \
                mock.patch.object(drop, "LOG", tmp / "log"), mock.patch.object(drop, "notify") as told, \
                mock.patch.object(drop, "ask_haiku", return_value={"title": "T", "tell": "L"}), \
                mock.patch.object(drop, "file_it", return_value=""):
            self.assertEqual(drop.pick(), 1)
            told.assert_called_once_with("Filed: L", "mac")
            q.write_text('{"id": "ab", "sta')
            with contextlib.redirect_stdout(io.StringIO()) as out:
                drop.main(["list"])
        self.assertIn("drop repair", out.getvalue())

    def test_only_a_drop_from_the_bot_is_answered_there(self):
        from kit import listen, tell
        with mock.patch.object(listen, "say") as say, mock.patch.object(tell, "keep") as keep, mock.patch.object(tell, "config", return_value=("t", 1)):
            drop.notify("Filed: x", "telegram")
            self.assertEqual((say.call_count, keep.call_count), (1, 0))
            drop.notify("Filed: x", "mac")
            self.assertEqual((say.call_count, keep.call_count), (1, 1))

    def test_repair_moves_unreadable_lines_aside(self):
        tmp = Path(tempfile.mkdtemp())
        q = tmp / "q.jsonl"
        q.write_text('{"id": "aa", "status": "waiting"}\n{"id": "bb", "sta\n')
        with mock.patch.object(drop, "DIR", tmp), mock.patch.object(drop, "QUEUE", q), \
                mock.patch.object(drop, "BAD", tmp / "bad.jsonl"), mock.patch.object(drop, "LOG", tmp / "log"), \
                mock.patch.object(drop, "IO_LOCK", tmp / "io.lock"):
            self.assertEqual(drop.repair(), 1)
            self.assertEqual([i["id"] for i in drop.read()], ["aa"])
            self.assertEqual(drop.load()[1], 0)
            self.assertIn('"sta\n', (tmp / "bad.jsonl").read_text())
            drop.update("aa", status="done")  # the queue writes again after the repair
            self.assertEqual(drop.read()[0]["status"], "done")

    def test_new_drop_starts_its_own_line_after_a_torn_append(self):
        tmp = Path(tempfile.mkdtemp())
        q = tmp / "q.jsonl"
        q.write_text('{"id": "aa", "status": "waiting"}\n{"id": "bb", "sta')  # no final newline
        with mock.patch.object(drop, "DIR", tmp), mock.patch.object(drop, "QUEUE", q), \
                mock.patch.object(drop, "IO_LOCK", tmp / "io.lock"):
            self.assertEqual(drop.add({"id": "cc", "status": "waiting"}), 2)
            self.assertEqual([i["id"] for i in drop.read()], ["aa", "cc"])  # cc is not glued to bb
            self.assertEqual(drop.load()[1], 1)

    def test_torn_line_during_a_pickup_still_tells_the_phone(self):
        tmp = Path(tempfile.mkdtemp())
        q = tmp / "q.jsonl"
        q.write_text('{"id": "aa", "status": "waiting", "kind": "idea", "url": "", "text": "t"}\n')

        def tear(item):
            q.write_text(q.read_text() + '{"id": "bb", "sta\n')
            raise ValueError("no answer")
        with mock.patch.object(drop, "DIR", tmp), mock.patch.object(drop, "QUEUE", q), \
                mock.patch.object(drop, "PICK_LOCK", tmp / "pick.lock"), \
                mock.patch.object(drop, "IO_LOCK", tmp / "io.lock"), mock.patch.object(drop, "LOG", tmp / "log"), \
                mock.patch.object(drop, "notify") as note, mock.patch.object(drop, "ask_haiku", tear):
            drop.pick()
        self.assertIn("Couldn't pick up", note.call_args[0][0])

    def test_pickup_refusal_tells_the_phone(self):
        tmp = Path(tempfile.mkdtemp())
        q = tmp / "q.jsonl"
        q.write_text('{"id": "aa", "status": "waiting"}\n{"id": "bb", "sta\n')
        with mock.patch.object(drop, "DIR", tmp), mock.patch.object(drop, "QUEUE", q), \
                mock.patch.object(drop, "PICK_LOCK", tmp / "pick.lock"), \
                mock.patch.object(drop, "IO_LOCK", tmp / "io.lock"), \
                mock.patch.object(drop, "notify") as note, mock.patch.object(drop, "ask_haiku") as ask:
            self.assertEqual(drop.pick(), 0)
        ask.assert_not_called()  # Haiku never runs on a queue it cannot rewrite
        self.assertIn("hand fix", note.call_args[0][0])
        self.assertIn('"waiting"', q.read_text())

    def test_empty_drop_refused(self):
        with self.assertRaises(ValueError):
            drop.parse("idea:   ")

    def test_answer_parsing(self):
        out = 'Here you go:\n{"title": "T", "summary": "S", "type": "idea", "tell": "L",' \
              ' "job": {"text": "build it", "goal": "money", "expect": "3 sales"}}'
        a = drop.answer(out)
        self.assertEqual((a["title"], a["type"], a["job"]["goal"]), ("T", "idea", "money"))

    def test_job_needs_no_goal_and_the_job_line_has_none(self):
        a = drop.answer('{"title": "T", "summary": "S", "tell": "L", "type": "idea",'
                        ' "job": {"text": "build it", "expect": "3 sales"}}')
        self.assertEqual(a["job"]["text"], "build it")
        item = drop.parse("idea: a patch for the Pi radio", source="mac")
        calls = []

        def fake_run(cmd, **kw):
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, stdout="J8 [proposed] T\n", stderr="")
        with mock.patch.object(drop.subprocess, "run", side_effect=fake_run):
            drop.file_it(item, a)
        self.assertNotIn("goal", calls[1][calls[1].index("--why") + 1])

    def test_answer_drops_bad_jobs_and_types(self):
        a = drop.answer('{"title": "T", "summary": "S", "tell": "L", "type": "weird",'
                        ' "job": {"text": "x", "goal": "fame", "expect": "lots"}}')
        self.assertIsNone(a["job"])  # goal must be one of the three, expect must hold a number
        self.assertEqual(a["type"], "source")

    def test_answer_missing(self):
        for out in ("no json here", '{"title": "T", "summary": "S"}', '{"summary": ""}'):
            with self.assertRaises(ValueError):
                drop.answer(out)


if __name__ == "__main__":
    unittest.main()
