#!/usr/bin/env python3
"""Repo-side tests for reject_identifiers.py: the guarded paths this repo adds and the
engine it reads. The full behavior suite (case and edge rules, the term list header, the
commit-message hook) lives with the station in ~/.claude/tests/test_identifier_hooks.py.
Target: the repo's hooks/claude-code/reject_identifiers.py, staged as a station holds it (tests/hook_stage.py), by default; HOOK_UNDER_TEST points the run
at a station copy.
An advisory hook: an error of its own (garbage input, a missing engine) shows a systemMessage that
names the hook and exits 0.
Run: python3 tests/station-hooks/test-reject-identifiers.py
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hook_stage import hook as stage_hook  # noqa: E402

HOOK = Path(os.environ.get("HOOK_UNDER_TEST") or stage_hook("reject_identifiers.py"))
TERM = "Zebrafish"   # invented
STATE = tempfile.TemporaryDirectory()          # the failure log goes here, never to the real state folder
ENV = dict(os.environ, XDG_STATE_HOME=STATE.name)


class TestGuardedPaths(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.terms = Path(self.tmp.name) / "terms.txt"
        self.terms.write_text(TERM + "\n")

    def tearDown(self):
        self.tmp.cleanup()

    def run_raw(self, raw, hook=None, **env):
        r = subprocess.run([sys.executable, str(hook or HOOK), "--terms-file", str(self.terms)],
                           input=raw, capture_output=True, text=True, env=dict(ENV, **env))
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def run_hook(self, path, text, hook=None, **env):
        payload = {"tool_name": "Write", "tool_input": {"file_path": path, "content": text}}
        return self.run_raw(json.dumps(payload), hook=hook, **env)

    def assertReported(self, out, detail):
        """An error shows a systemMessage that names the hook; the write still proceeds (exit 0)."""
        message = json.loads(out)["systemMessage"]
        self.assertIn("reject_identifiers.py failed and did not do its job", message)
        self.assertIn(detail, message)

    def test_this_repos_hooks_agents_and_commands_are_guarded(self):
        for path in ("/x/.agents/hooks/new.py", "/x/.agents/agents/helper.md", "/x/.agents/commands/run.md"):
            self.assertIn("a project alias", self.run_hook(path, f"about {TERM}"), path)

    def test_research_folders_are_guarded_under_both_names(self):
        for path in ("/x/.agents/_RESEARCH/notes.md", "/x/vault/RESEARCH/brief.md"):
            self.assertIn("a project alias", self.run_hook(path, f"about {TERM}"), path)

    def test_working_state_stays_unguarded(self):
        self.assertEqual(self.run_hook("/x/.agents/tasks/plan.md", f"about {TERM}"), "")

    def test_shapes_come_from_the_engine(self):
        out = self.run_hook("/x/.agents/skills/s/SKILL.md", "owner AB (" + "PM1) on STORY-" + "583920")
        self.assertIn("a person's initials with a role code", out)
        self.assertIn("a work-item identifier", out)
        self.assertNotIn("583920", out)

    def test_a_missing_engine_is_reported_for_a_guarded_path_only(self):
        lone = Path(self.tmp.name) / "lone"
        lone.mkdir()
        shutil.copy(HOOK, lone / HOOK.name)            # a copy with no sanitize skill beside it
        shutil.copy(HOOK.with_name("_fail.py"), lone / "_fail.py")
        self.assertReported(self.run_hook("/x/.agents/skills/s/SKILL.md", f"about {TERM}", hook=lone / HOOK.name),
                            "the sanitize detectors did not load (FileNotFoundError)")
        self.assertEqual(self.run_hook("/x/.agents/tasks/plan.md", f"about {TERM}", hook=lone / HOOK.name), "")

    def test_garbage_input_is_reported(self):
        for raw, detail in (("not json", "JSONDecodeError"), ("", "JSONDecodeError"),
                            ("[]", "stdin is not a JSON object"),
                            (json.dumps({"tool_name": "Write", "tool_input": {"file_path": "/x/a.md", "content": 5}}),
                             "is not a string")):
            with self.subTest(raw=raw):
                self.assertReported(self.run_raw(raw), detail)

    def test_a_missing_failure_helper_is_still_shown(self):
        lone = Path(self.tmp.name) / "nohelper"
        lone.mkdir()
        shutil.copy(HOOK, lone / HOOK.name)
        out = self.run_raw("not json", hook=lone / HOOK.name)
        message = json.loads(out)["systemMessage"]
        self.assertIn("reject_identifiers.py failed and could not load _fail.py", message)

    def test_no_environment_variable_redirects_the_hook(self):
        stub = Path(self.tmp.name) / "stub"
        stub.mkdir()
        (stub / "detect.py").write_text("raise SystemExit('stub loaded')\n")
        out = self.run_hook("/x/.agents/skills/s/SKILL.md", f"about {TERM}",
                            SANITIZE_SCRIPTS=str(stub), IDENTIFIER_TERMS_FILE=str(stub / "none.txt"))
        self.assertIn("a project alias", out)


if __name__ == "__main__":
    unittest.main()
