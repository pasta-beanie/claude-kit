import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from kit import proof


class ProofTest(unittest.TestCase):
    def test_fix_dashes_keeps_paragraphs_apart(self):
        self.assertEqual(proof.fix_dashes("The first point is simple \u2014\n\nSecond paragraph follows here."),
                         "The first point is simple\n\nSecond paragraph follows here.")

    def test_fix_dashes_leaves_code_alone(self):
        text = "---\ntitle: a \u2014 b\n---\nSome text \u2014 more.\n\n```\nx \u2014 y\n```\n"
        self.assertEqual(proof.fix_dashes(text), "---\ntitle: a \u2014 b\n---\nSome text, more.\n\n```\nx \u2014 y\n```\n")

    def test_fix_dashes_leaves_inline_code_alone(self):
        self.assertEqual(proof.fix_dashes("Use `a \u2014 b` here \u2014 ok."), "Use `a \u2014 b` here, ok.")

    def test_fix_dashes_keeps_words_before_inline_code(self):
        self.assertEqual(proof.fix_dashes("word \u2014 `code`"), "word, `code`")
        self.assertEqual(proof.fix_dashes("word \u2014`code`"), "word, `code`")

    def test_fix_dashes_drops_a_dash_that_opens_a_line(self):
        self.assertEqual(proof.fix_dashes("Fine.\n\n\u2014 starts para\n"), "Fine.\n\nstarts para\n")
        self.assertEqual(proof.fix_dashes("Quote.\n\u2014 Ben, 14 Dec 2026\n"), "Quote.\nBen, 14 Dec 2026\n")
        self.assertEqual(proof.fix_dashes("A \u2014 B and\n\u2014 line start\n"), "A, B and\nline start\n")

    def test_fix_dashes_file_output(self):
        tmp = Path(tempfile.mkdtemp())
        draft = tmp / "draft.md"
        draft.write_text("The first point is simple \u2014\n\nSecond paragraph follows here.\n", encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            proof.main([str(draft), "--fix-dashes"])
        fixed = (tmp / "draft.fixed.md").read_text(encoding="utf-8")
        self.assertIn("\n\nSecond paragraph", fixed)


if __name__ == "__main__":
    unittest.main()
