import contextlib
import io
import unittest

from kit import loud


class LoudTest(unittest.TestCase):
    def test_preset_and_lufs_refused_together(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            loud.main(["mix.wav", "--for", "youtube", "--lufs", "-18"])

    def test_preset_alone_is_fine(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(loud.main(["no-such-file.wav", "--for", "youtube"]), 1)  # got past the argument check


if __name__ == "__main__":
    unittest.main()
