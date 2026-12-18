#!/usr/bin/env python3
"""Tests for the claimed-artifacts check of the auditor_verdict_record.py SubagentStop hook.
Target: the repo's hooks/auditor_verdict_record.py, staged as a station holds it
(tests/hook_stage.py), by default; HOOK_UNDER_TEST points the run at a station copy.
Run: python3 tests/station-hooks/test-claimed-artifacts.py   (also under /usr/bin/python3)

Contract: when any subagent stops, each file its report says in the first person that it wrote
("I wrote", "I've written", "I created", "I saved") must have a write in its own transcript (a
Write, Edit, MultiEdit or NotebookEdit of that path, or a shell command naming it), and a claimed
absolute or home path must be on disk. A claim that fails either is shown to the user in one
systemMessage and logged by reason id with no path text. The hook never blocks a stop. Prose
about what code writes ("it is written to x.json") and shell patterns (`{a,b}`) are not claims.
The claim sentences copy the shape of real subagent reports; the names and values are invented.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hook_stage import hook as stage_hook  # noqa: E402

TARGET = Path(os.environ.get("HOOK_UNDER_TEST") or stage_hook("auditor_verdict_record.py"))


def tool_row(name: str, inp: dict) -> dict:
    return {"type": "assistant", "message": {"role": "assistant",
                                             "content": [{"type": "tool_use", "id": "t1", "name": name, "input": inp}]}}


class ClaimedArtifacts(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        cls.draft = cls.dir / "drafts" / "ADR-004.md"
        cls.draft.parent.mkdir()
        cls.draft.write_text("# ADR-004\n")
        (cls.dir / "drafts" / "ADR-005.md").write_text("# ADR-005\n")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def setUp(self) -> None:
        state = tempfile.TemporaryDirectory()
        self.addCleanup(state.cleanup)
        self.env = dict(os.environ, XDG_STATE_HOME=state.name)
        self.log = Path(state.name) / "agent-hooks" / "claimed-artifacts.log"

    def run_hook(self, report: str, rows: list | None, agent: str = "worker") -> subprocess.CompletedProcess:
        payload = {"hook_event_name": "SubagentStop", "agent_type": agent, "agent_id": "a0123",
                   "stop_hook_active": False, "last_assistant_message": report, "cwd": str(self.dir)}
        if rows is not None:
            fd, name = tempfile.mkstemp(suffix=".jsonl", dir=self.dir)
            os.write(fd, "".join(json.dumps(r) + "\n" for r in rows).encode())
            os.close(fd)
            payload["agent_transcript_path"] = name
        return subprocess.run([sys.executable, str(TARGET)], input=json.dumps(payload),
                              capture_output=True, text=True, timeout=10, env=self.env)

    def said(self, p: subprocess.CompletedProcess) -> str:
        self.assertEqual(p.returncode, 0, p.stderr)
        if not p.stdout.strip():
            return ""
        out = json.loads(p.stdout)
        self.assertNotIn("decision", out)                     # it reports; it never blocks a stop
        return out.get("systemMessage", "")

    def test_a_claim_backed_by_a_write_in_the_transcript_is_silent(self):
        report = (f"I've written all three drafts to the scratch folder: `{self.draft}`, `ADR-005.md` and"
                  " `ADR-006.md`. Nothing else was touched.")
        rows = [tool_row("Write", {"file_path": str(self.draft), "content": "x"}),
                tool_row("Edit", {"file_path": str(self.dir / "drafts" / "ADR-005.md")}),
                tool_row("Bash", {"command": f"cat > {self.dir}/drafts/ADR-006.md <<'EOF'\nx\nEOF"})]
        self.assertEqual(self.said(self.run_hook(report, rows)), "")
        self.assertFalse(self.log.exists())

    def test_a_claimed_file_with_no_write_and_not_on_disk_is_reported_and_logged_without_its_path(self):
        ghost = self.dir / "drafts" / "ADR-009.md"
        report = f"I saved the summary to `{ghost}`. I wrote run logs to `{self.draft}` as well."
        msg = self.said(self.run_hook(report, [tool_row("Read", {"file_path": str(self.draft)})]))
        self.assertIn("worker said it wrote 2 files", msg)
        self.assertIn(f"{ghost} (no write in its transcript; not on disk)", msg)
        self.assertIn(f"{self.draft} (no write in its transcript)", msg)
        self.assertIn("Check them before relying on its report", msg)
        logged = [json.loads(line) for line in self.log.read_text().splitlines()]
        self.assertEqual([(r["agent"], r["reasons"]) for r in logged],
                         [("worker", {"claimed-unwritten": 2, "claimed-missing": 1})])
        self.assertNotIn(str(self.dir), self.log.read_text())

    def test_prose_about_what_code_writes_and_shell_patterns_are_not_claims(self):
        report = ("It is written to `graph.json` only after the user confirms. The script saved to"
                  " `/tmp/x.json` in the old version. I wrote run logs to `/tmp/run-{lib,kg}.txt`.")
        self.assertEqual(self.said(self.run_hook(report, [])), "")

    def test_a_claim_with_no_transcript_to_check_says_it_was_not_checked(self):
        msg = self.said(self.run_hook(f"I created `{self.draft}`.", None))
        self.assertIn("could not be checked", msg)
        self.assertIn("no transcript", msg)

    def test_an_unreadable_transcript_is_reported_as_the_hooks_failure(self):
        payload = {"hook_event_name": "SubagentStop", "agent_type": "worker", "agent_id": "a1",
                   "last_assistant_message": f"I created `{self.draft}`.", "agent_transcript_path": str(self.dir)}
        p = subprocess.run([sys.executable, str(TARGET)], input=json.dumps(payload), capture_output=True,
                           text=True, timeout=10, env=self.env)
        self.assertIn("auditor_verdict_record.py failed and did not do its job", self.said(p))

    def test_a_crafted_report_runs_fast_and_control_characters_never_reach_the_message(self):
        start = time.monotonic()
        self.assertEqual(self.said(self.run_hook("I wrote " + "/-" * 40000, [])), "")
        self.assertLess(time.monotonic() - start, 2.0)
        self.assertEqual(self.said(self.run_hook("I wrote `a\x1b[2Jb\x07.md`.", [])), "")

    def test_a_300_kb_report_runs_under_two_seconds(self):
        report = ("I wrote nothing new here. " * 12000) + f"I created `{self.draft}`."
        rows = [tool_row("Write", {"file_path": str(self.draft), "content": "y" * 1000})] * 50
        best = 9.0
        for _ in range(3):
            start = time.monotonic()
            self.assertEqual(self.said(self.run_hook(report, rows)), "")
            best = min(best, time.monotonic() - start)
        self.assertLess(best, 2.0)


if __name__ == "__main__":
    unittest.main()
