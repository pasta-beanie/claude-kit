import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kit import pcjob


class PcJob(unittest.TestCase):
    def test_briefs_skip_shared_and_checker_files_and_refuse_odd_names(self):
        with tempfile.TemporaryDirectory() as d:
            b = Path(d, "briefs"); b.mkdir()
            for n in ("a.md", "b.md", "_common.md", "verify.md", "verify-codex.md", "notes.txt"):
                (b / n).write_text("x")
            self.assertEqual(pcjob.briefs(Path(d)), ["a", "b"])
            self.assertEqual(pcjob.briefs(Path(d), ["b"]), ["b"])
            (b / "x & del.md").write_text("x")
            with self.assertRaises(SystemExit):
                pcjob.briefs(Path(d))

    def test_job_must_sit_directly_in_pc_jobs(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(pcjob, "ROOT", Path(d)):
            job = Path(d, "pc-jobs", "rules"); job.mkdir(parents=True)
            self.assertEqual(pcjob.pc_dir(job, r"C:\U\claude"), r"C:\U\claude\pc-jobs\rules")
            Path(d, "elsewhere").mkdir()
            with self.assertRaises(SystemExit):
                pcjob.pc_dir(Path(d, "elsewhere"), r"C:\U\claude")

    def test_worker_command_sets_model_effort_and_blocks_the_shell(self):
        cmd = pcjob.worker_command(r"C:\U\claude", r"C:\U\claude\pc-jobs\j", "a", "haiku", "high")
        for part in ("--model haiku", "--effort high", "--disallowedTools Bash", r"logs\a.json", r"logs\a.err"):
            self.assertIn(part, cmd)

    def test_usage_reads_the_result_line_among_others(self):
        row = {"subtype": "success", "is_error": False, "duration_ms": 130000, "total_cost_usd": 0.0322,
               "usage": {"input_tokens": 10, "cache_read_input_tokens": 200, "cache_creation_input_tokens": 90, "output_tokens": 7}}
        u = pcjob.usage("warning: something\n" + json.dumps(row) + "\nmore\n")
        self.assertEqual(u, {"ok": True, "session": "", "secs": 130, "tokens_in": 300, "tokens_out": 7, "cost": 0.032})
        self.assertEqual(pcjob.usage("nothing here"), {})

    def test_guarded_carries_the_command_and_limit_intact(self):
        import base64, re
        out = pcjob.guarded('cd /d "C:\\x" && type "a b.md" | claude -p > "l.json"', 1500)
        script = base64.b64decode(out.split()[-1]).decode("utf-16-le")
        self.assertIn("AddSeconds(1500)", script)
        inner = re.search(r"FromBase64String\('([^']+)'\)", script).group(1)
        self.assertEqual(base64.b64decode(inner).decode(), 'cd /d "C:\\x" && type "a b.md" | claude -p > "l.json"')
        self.assertIn("taskkill /T /F", script)

    def test_last_session_tells_runs_apart(self):
        with tempfile.TemporaryDirectory() as d:
            log = Path(d, "a.json")
            self.assertEqual(pcjob.last_session(log), "")
            log.write_text("")
            self.assertEqual(pcjob.last_session(log), "")
            log.write_text(json.dumps({"session_id": "s1", "usage": {}}))
            self.assertEqual(pcjob.last_session(log), "s1")


if __name__ == "__main__":
    unittest.main()
