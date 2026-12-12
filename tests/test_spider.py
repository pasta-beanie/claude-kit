import unittest

from kit.spider import pick_follow, slug


class Spider(unittest.TestCase):
    def test_follow_keeps_same_site_plain_links_once(self):
        page = {"url": "https://a.org/x", "links": [
            {"href": "https://a.org/y#top", "kind": "link"},
            {"href": "https://a.org/y", "kind": "link"},
            {"href": "https://a.org/x#refs", "kind": "link"},
            {"href": "https://b.org/z", "kind": "link"},
            {"href": "https://a.org/doi", "kind": "doi"},
        ]}
        seen, queue = {"https://a.org/x"}, []
        pick_follow(page, seen, queue)
        self.assertEqual(queue, ["https://a.org/y"])

    def test_slug(self):
        self.assertEqual(slug("https://en.wikipedia.org/wiki/Spider?x=1"), "en-wikipedia-org-wiki-Spider")


if __name__ == "__main__":
    unittest.main()
