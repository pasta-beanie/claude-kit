"""wrapup's brain reminder. Run from the kit: PYTHONPATH=. .venv/bin/python -m unittest tests.test_wrapup"""
import io
import unittest
from contextlib import redirect_stdout
from unittest import mock

from kit import wrapup


class BrainReminderTests(unittest.TestCase):
    def test_no_brain_command_gives_nothing(self):
        with mock.patch("kit.wrapup.shutil.which", return_value=None):
            self.assertEqual(wrapup.brain_inbox(), "")

    def test_failing_brain_gives_nothing(self):
        with mock.patch("kit.wrapup.shutil.which", return_value="/x/brain"), mock.patch("kit.wrapup.run", return_value=""):
            self.assertEqual(wrapup.brain_inbox(), "")

    def test_count_is_passed_through(self):
        with mock.patch("kit.wrapup.shutil.which", return_value="/x/brain"), mock.patch("kit.wrapup.run", return_value="3\n"):
            self.assertEqual(wrapup.brain_inbox(), "3")

    def test_sync_runs_only_when_asked(self):
        with mock.patch("kit.wrapup.brain_inbox", return_value=""), mock.patch("kit.wrapup.subprocess.call") as call, \
                redirect_stdout(io.StringIO()):
            wrapup.main(["/nonexistent"])
            call.assert_not_called()
            wrapup.main(["/nonexistent", "--sync"])
            call.assert_called_once_with(wrapup.sync_command())

    def test_sync_script_runs_directly_off_windows(self):
        with mock.patch("kit.wrapup.os.name", "posix"):
            self.assertEqual(wrapup.sync_command(), [str(wrapup.KIT / "bin" / "sync")])

    def test_sync_goes_through_sh_on_windows(self):
        with mock.patch("kit.wrapup.os.name", "nt"), mock.patch("kit.wrapup.shutil.which", return_value=__file__):
            self.assertEqual(wrapup.sync_command(), [__file__, str(wrapup.KIT / "bin" / "sync")])

    def test_no_sh_on_windows_is_reported_not_crashed(self):
        with mock.patch("kit.wrapup.os.name", "nt"), mock.patch("kit.wrapup.shutil.which", return_value=None), \
                mock.patch("kit.wrapup.os.path.exists", return_value=False):
            self.assertIsNone(wrapup.sync_command())
        # main itself runs off the fake: on a Mac a faked nt turns every Path into a WindowsPath
        with mock.patch("kit.wrapup.sync_command", return_value=None), mock.patch("kit.wrapup.brain_inbox", return_value=""), \
                mock.patch("kit.wrapup.subprocess.call") as call, redirect_stdout(io.StringIO()) as out:
            self.assertEqual(wrapup.main(["/nonexistent", "--sync"]), 1)
            call.assert_not_called()
            self.assertIn("can't run sync", out.getvalue())

    def wrapup_output(self, count):
        out = io.StringIO()
        with mock.patch("kit.wrapup.brain_inbox", return_value=count), redirect_stdout(out):
            self.assertEqual(wrapup.main(["/nonexistent"]), 0)
        return out.getvalue()

    def test_reminder_is_last_and_shows_the_count(self):
        text = self.wrapup_output("3")
        self.assertIn("Before you end", text)
        self.assertTrue(text.rstrip().endswith("3 capture(s) already wait in the brain inbox for the gardener"))

    def test_reminder_without_brain(self):
        text = self.wrapup_output("")
        self.assertTrue(text.rstrip().endswith('brain capture -t lesson "..."'))
        self.assertNotIn("capture(s) already wait", text)


if __name__ == "__main__":
    unittest.main()
