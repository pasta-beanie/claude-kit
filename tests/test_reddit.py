import unittest
from kit import reddit


class PostId(unittest.TestCase):
    def test_forms(self):
        self.assertEqual(reddit.post_id("https://www.reddit.com/r/x/comments/abc123/title/"), "abc123")
        self.assertEqual(reddit.post_id("https://redd.it/xyz9"), "xyz9")
        self.assertEqual(reddit.post_id("t3_q1"), "q1")


if __name__ == "__main__":
    unittest.main()
