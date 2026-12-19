import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock


def write(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(r) for r in records) + "\n")


class Slim(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        env = {"SLIM_PROJECTS": str(self.tmp / "p"), "SLIM_SKILLS": str(self.tmp / "skills"),
               "SLIM_SETTINGS": str(self.tmp / "settings.json"), "SLIM_STATE": str(self.tmp / "state")}
        self.env = mock.patch.dict(os.environ, env)
        self.env.start()
        import importlib, kit.slim
        self.slim = importlib.reload(kit.slim)
        listing = {"type": "skill_listing", "isInitial": True,
                   "content": "- big-one: " + "x" * 2000 + "\n- used-one: " + "y" * 2000 + "\n- biz:pay: " + "z" * 2000}
        mcp = {"type": "mcp_instructions_delta", "addedNames": ["abc-123"],
               "addedBlocks": ['## abc-123\nThis connector is named "Trials".' + "w" * 2000]}
        tools = {"type": "deferred_tools_delta", "addedNames": ["mcp__abc-123__search"]}
        # the same listing again after a compaction must not count twice
        write(self.tmp / "p/proj/s1.jsonl", [{"attachment": listing}, {"attachment": mcp}, {"attachment": tools},
                                            {"attachment": listing}, {"attachment": mcp},
                                            {"message": {"content": [{"type": "tool_use", "name": "Skill", "input": {"skill": "used-one"}}]}}])
        (self.tmp / "skills/big-one").mkdir(parents=True)
        (self.tmp / "settings.json").write_text(json.dumps({"enabledPlugins": {"biz@market": True}}))

    def tearDown(self):
        self.env.stop()

    def test_flags_unused_and_counts_once(self):
        load = self.slim.startup_load(self.tmp / "p/proj/s1.jsonl")
        self.slim.count_uses(load, 0)
        self.assertEqual(load.items["skill:big-one"]["tokens"], len("- big-one: " + "x" * 2000) // 4)
        ids = {f["id"] for f in self.slim.flags(load)}
        self.assertIn("skill:big-one", ids)
        self.assertIn("plugin:biz", ids)
        self.assertIn("connector:Trials", ids)
        self.assertNotIn("skill:used-one", ids)

    def test_connector_use_is_counted(self):
        write(self.tmp / "p/proj/s2.jsonl", [{"message": {"content": [{"type": "tool_use", "name": "mcp__abc-123__search", "input": {}}]}}])
        load = self.slim.startup_load(self.tmp / "p/proj/s1.jsonl")
        self.slim.count_uses(load, 0)
        self.assertEqual(load.items["connector:Trials"]["uses"], 1)

    def test_connector_without_an_instructions_block_is_counted(self):
        listing = {"type": "skill_listing", "isInitial": True, "content": "- big-one: " + "x" * 200}
        tools = {"type": "deferred_tools_delta", "addedNames": ["mcp__def-456__search"]}
        use = {"message": {"content": [{"type": "tool_use", "name": "mcp__def-456__search", "input": {}}]}}
        write(self.tmp / "p/proj/s3.jsonl", [{"attachment": listing}, {"attachment": tools}, use])
        load = self.slim.startup_load(self.tmp / "p/proj/s3.jsonl")
        self.slim.count_uses(load, 0)
        self.assertEqual(load.items["connector:def-456"]["uses"], 1)

    def test_off_and_on_are_reversible(self):
        self.assertEqual(self.slim.switch("skill:big-one", on=False), 0)
        self.assertFalse((self.tmp / "skills/big-one").exists())
        self.assertEqual(self.slim.switch("skill:big-one", on=True), 0)
        self.assertTrue((self.tmp / "skills/big-one").is_dir())
        self.assertEqual(self.slim.switch("plugin:biz", on=False), 0)
        self.assertFalse(json.loads((self.tmp / "settings.json").read_text())["enabledPlugins"]["biz@market"])
        self.assertTrue((self.tmp / "settings.json.bak-slim").exists())

    def test_bad_ids_move_nothing(self):
        (self.tmp / "skills/other").mkdir()
        for bad in ("skill:*", "skill:../*", "skill:", "skills:../x-*", "skill:a/b"):
            self.assertNotEqual(self.slim.switch(bad, on=False), 0, bad)
        self.assertTrue((self.tmp / "skills/other").is_dir())
        self.assertTrue((self.tmp / "skills/big-one").is_dir())

    def test_family_is_all_or_none(self):
        for n in ("fam-a", "fam-b"):
            (self.tmp / "skills" / n).mkdir()
        (self.tmp / "state/off/fam-b").mkdir(parents=True)
        self.assertEqual(self.slim.switch("skills:fam-*", on=False), 1)
        self.assertTrue((self.tmp / "skills/fam-a").is_dir())

    def test_backup_keeps_the_original(self):
        s = json.loads((self.tmp / "settings.json").read_text())
        s["enabledPlugins"]["two@market"] = True
        (self.tmp / "settings.json").write_text(json.dumps(s))
        self.slim.switch("plugin:biz", on=False)
        self.slim.switch("plugin:two", on=False)
        self.assertTrue(json.loads((self.tmp / "settings.json.bak-slim").read_text())["enabledPlugins"]["biz@market"])

    def test_utc_stamps_are_read_as_utc(self):
        since = 1782900000  # 2026-07-01 10:00 UTC
        write(self.tmp / "p/proj/s2.jsonl", [{"timestamp": "2026-07-01T10:30:00Z", "message": {"content": [
            {"type": "tool_use", "name": "mcp__abc-123__search", "input": {}}]}}])
        load = self.slim.startup_load(self.tmp / "p/proj/s1.jsonl")
        with mock.patch.dict(os.environ, {"TZ": "Europe/London"}):
            time.tzset()
            self.addCleanup(time.tzset)
            self.slim.count_uses(load, since)
        self.assertEqual(load.items["connector:Trials"]["uses"], 1)

    def test_old_uses_inside_a_recent_file_dont_count(self):
        write(self.tmp / "p/proj/s2.jsonl", [{"timestamp": "2020-01-01T00:00:00Z", "message": {"content": [
            {"type": "tool_use", "name": "mcp__abc-123__search", "input": {}}]}}])
        load = self.slim.startup_load(self.tmp / "p/proj/s1.jsonl")
        self.slim.count_uses(load, time.time() - 86400)
        self.assertEqual(load.items["connector:Trials"]["uses"], 0)

    def test_keep_stops_the_flag(self):
        load = self.slim.startup_load(self.tmp / "p/proj/s1.jsonl")
        self.slim.keep("skill:big-one", True)
        self.assertNotIn("skill:big-one", {f["id"] for f in self.slim.flags(load)})
        self.slim.keep("skill:big-one", False)
        self.assertIn("skill:big-one", {f["id"] for f in self.slim.flags(load)})

    def test_damaged_keep_file_is_not_overwritten(self):
        self.slim.keep("skill:one", True)
        keep_file = self.tmp / "state" / "keep.json"
        keep_file.write_text('["skill:one", "skill:')  # a write cut short
        self.assertEqual(self.slim.keep("skill:two", True), 1)
        self.assertEqual(keep_file.read_text(), '["skill:one", "skill:')

    def test_cannot_switch_app_connectors(self):
        self.assertEqual(self.slim.switch("connector:Trials", on=False), 1)


if __name__ == "__main__":
    unittest.main()
