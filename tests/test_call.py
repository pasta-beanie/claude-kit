import unittest
from unittest import mock

from kit import call

CORTEX = """# Cortex

## Active experiments
- job 20 [planning] Market research

## Open questions and decisions
- question: Synthetic Brain's run is waiting on Ben
- inbox decision: something

## Other
- not this
"""

JOBS = """[{"id": "J1", "state": "ready", "title": "Eval thing"},
{"id": "J12", "state": "landed", "title": "Old thing"},
{"id": "J19", "state": "proposed", "title": "Research: patterns"},
{"id": "J22", "state": "doing", "title": "Job outcomes feed waste.py"}]
"""


class CallTest(unittest.TestCase):
    def test_section(self):
        self.assertEqual(call.section(CORTEX, "Open questions and decisions"),
                         ["question: Synthetic Brain's run is waiting on Ben", "inbox decision: something"])
        self.assertEqual(call.section(CORTEX, "Missing"), [])

    def test_open_jobs(self):
        self.assertEqual(call.open_jobs(JOBS), ["J1 [ready] Eval thing", "J19 [proposed] Research: patterns",
                                                "J22 [doing] Job outcomes feed waste.py"])
        self.assertEqual(call.open_jobs('[{"id": "J12", "state": "landed", "title": "Old thing"}]'), [])

    def test_failed_command_is_not_an_empty_board(self):
        self.assertIsNone(call._run(["python3", "-c", "import sys; sys.exit(3)"]))

    def test_failed_cortex_is_not_an_empty_question_list(self):
        with mock.patch.object(call, "_run", side_effect=[None, "[]"]):
            questions, _ = call.gather()
        self.assertEqual(questions, ["(cortex could not be read)"])

    def test_sheet_and_caption(self):
        sheet = call.build_sheet("voice calls", ["q1"], [], "15 Dec")
        for part in ("# Call: voice calls", "## Agenda", "- q1", "(board is clear)", "## Decisions", "## Actions"):
            self.assertIn(part, sheet)
        cap = call.short_caption("x", ["q" * 500] * 9)
        self.assertLessEqual(len(cap), 900)
        self.assertEqual(cap.count("\n- "), 5)

    def test_talking_points(self):
        sheet = call.build_sheet("t", [], [], "now", ["pick A or B", "ship tonight?"])
        self.assertIn("## Talking points (Claude leads, Ben responds)\n1. pick A or B\n2. ship tonight?", sheet)
        self.assertNotIn("Talking points", call.build_sheet("t", [], [], "now"))
        cap = call.short_caption("t", ["q"], points=["pick A or B"])
        self.assertIn("1. pick A or B", cap)
        self.assertNotIn("q", cap.split("\n", 2)[-1])

    def test_slug(self):
        self.assertEqual(call.slug("Voice calls, v2!"), "voice-calls-v2")
        self.assertEqual(call.slug("!!!"), "call")

    def test_usage(self):
        self.assertEqual(call.main([]), 1)
        self.assertEqual(call.main(["agenda"]), 1)  # no topic
        self.assertEqual(call.main(["nope", "x"]), 1)


if __name__ == "__main__":
    unittest.main()
