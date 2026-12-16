import unittest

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

    def test_empty_drop_refused(self):
        with self.assertRaises(ValueError):
            drop.parse("idea:   ")

    def test_answer_parsing(self):
        out = 'Here you go:\n{"title": "T", "summary": "S", "type": "idea", "tell": "L",' \
              ' "job": {"text": "build it", "goal": "money", "expect": "3 sales"}}'
        a = drop.answer(out)
        self.assertEqual((a["title"], a["type"], a["job"]["goal"]), ("T", "idea", "money"))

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
