#!/usr/bin/env python3
"""content_guard.py end to end: real payloads through the staged hook, with a throwaway term list
(--terms-file) so the station's own list is never read. Covers each thing a caller notices:
invisible characters refused, identifiers surfaced only in files that travel, a commit or PR
message that names sensitive material refused, and a guard that cannot check refusing.
Target: the repo's hooks/content_guard.py, staged as a station holds it (tests/hook_stage.py).
Run: python3 tests/station-hooks/test-content-guard.py"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hook_stage import hook  # noqa: E402

HOOK = hook("content_guard.py")
TERM = "Zorbulate"                       # an invented project alias
ZWSP = chr(0x200B)
DISCLOSURE = "anonymize the fixtures"


class Guard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        base = Path(cls.tmp.name)
        cls.terms = base / "terms.txt"
        cls.terms.write_text(TERM + "\n")
        cls.env = {**os.environ, "HOME": str(base), "XDG_STATE_HOME": str(base / "state")}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_hook(self, tool, ti, cwd="/work/repo", hook=HOOK, raw=None):
        body = raw if raw is not None else json.dumps({"tool_name": tool, "tool_input": ti, "cwd": cwd,
                                                       "hook_event_name": "PreToolUse"})
        return subprocess.run([sys.executable, str(hook), "--terms-file", str(self.terms)], input=body,
                              capture_output=True, text=True, env=self.env, timeout=30)

    def commit(self, command, **kw):
        return self.run_hook("Bash", {"command": command}, **kw)

    def test_invisible_characters_in_new_content_are_refused(self):
        r = self.run_hook("Write", {"file_path": "/work/repo/notes.md", "content": f"a{ZWSP}b"})
        self.assertEqual(r.returncode, 2)
        self.assertIn("U+200B at offset(s) 1", r.stderr)
        r = self.run_hook("Edit", {"file_path": "/work/repo/notes.md", "old_string": f"a{ZWSP}b", "new_string": "ab"})
        self.assertEqual((r.returncode, r.stdout), (0, ""))          # old_string is exempt

    def test_identifiers_are_surfaced_in_files_that_travel_and_nowhere_else(self):
        r = self.run_hook("Write", {"file_path": "/home/u/.agents/skills/s/SKILL.md", "content": f"about {TERM}\n"})
        self.assertEqual(r.returncode, 0)
        ctx = json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("a project alias, line 1, 9 chars", ctx)
        self.assertNotIn(TERM, ctx)                                    # the value is never shown
        for path in ("/home/u/.agents/tasks/plan.md", "/work/repo/src/app.py"):
            r = self.run_hook("Write", {"file_path": path, "content": f"about {TERM}\n"})
            self.assertEqual((r.returncode, r.stdout), (0, ""), path)

    def test_station_specs_keep_identifier_reporting_in_docs_harnesses(self):
        r = self.run_hook("Write", {"file_path": "/home/u/.agents/docs/harnesses/SPEC-X.md", "content": f"about {TERM}\n"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout, "a station spec is a file that travels")
        self.assertIn("a project alias", json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"])
        self.assertNotIn(TERM, r.stdout)

    def test_harness_seed_sources_keep_identifier_reporting(self):
        for path in ("/home/u/.agents/.codex/sources/AGENTS.md", "/home/u/.agents/.copilot/seed.json",
                     "/home/u/.agents/.antigravity/sources/settings.json", "/home/u/.agents/.goose/seed.json",
                     "/home/u/.agents/.pi/seed.json", "/home/u/.agents/.ollama/sources/ollama_gate.py",
                     "/home/u/.agents/.cursor/seed.json", "/home/u/.agents/.claude/sources/settings.json"):
            with self.subTest(path=path):
                r = self.run_hook("Write", {"file_path": path, "content": f"about {TERM}\n"})
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertTrue(r.stdout, "a seed source is a file that travels")
        r = self.run_hook("Write", {"file_path": "/home/u/.codex/config.toml", "content": f"about {TERM}\n"})
        self.assertEqual((r.returncode, r.stdout), (0, ""), "a station's own config is not a file that travels")

    def test_relocated_research_keeps_identifier_reporting(self):
        for path in ("/work/repo/tasks/research/topic/findings.md", "/work/repo/docs/research/topic.md"):
            with self.subTest(path=path):
                r = self.run_hook("Write", {"file_path": path, "content": f"about {TERM}\n"})
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertTrue(r.stdout, "research target must retain identifier reporting")
                self.assertIn("a project alias", json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"])
                self.assertNotIn(TERM, r.stdout)
        r = self.run_hook("Write", {"file_path": "/work/repo/tasks/plan.md", "content": f"mention tasks/research and {TERM}\n"})
        self.assertEqual((r.returncode, r.stdout), (0, ""))

    def test_a_commit_message_that_describes_sensitivity_is_refused(self):
        for command in (f'git commit -m "{DISCLOSURE}"', f'git commit -qam "{DISCLOSURE}"',
                        f'git -C /work/repo commit --message="{DISCLOSURE}"',
                        f"git commit -F - <<'EOF'\n{DISCLOSURE}\nEOF",
                        f'git commit -m "fix {TERM} export"'):
            r = self.commit(command)
            self.assertEqual(r.returncode, 2, command)
            self.assertIn("commit message refused", r.stderr)
        self.assertNotIn(TERM, self.commit(f'git commit -m "fix {TERM} export"').stderr)

    def test_text_outside_the_commit_message_is_not_read(self):
        """The 2026-12-13 gotcha: a script chained before the commit is not its message."""
        for command in (f"python3 - <<'EOF'\nprint('{DISCLOSURE} {TERM}')\nEOF\ngit commit -m 'tests: one fixture added'",
                        f"python3 -m unittest && git commit -m 'build: tests run'",
                        f'grep -n "{DISCLOSURE}" notes.md', "git commit -m 'fix a memory leak in the reader'"):
            r = self.commit(command)
            self.assertEqual((r.returncode, r.stderr), (0, ""), command)

    def test_pr_titles_bodies_and_merge_subjects_are_checked(self):
        self.assertEqual(self.commit(f'gh pr create --title "{DISCLOSURE}" --body ok').returncode, 2)
        self.assertEqual(self.commit(f'gh pr merge 31 --merge --subject "{DISCLOSURE}"').returncode, 2)
        self.assertEqual(self.commit(f"gh pr create -t ok -F - <<'EOF'\n{DISCLOSURE}\nEOF").returncode, 2)
        self.assertEqual(self.commit("gh pr create -t 'Add the export' -b 'Adds CSV export.'").returncode, 0)
        r = self.commit("gh pr create -t ok -F -")
        self.assertEqual(r.returncode, 2)
        self.assertIn("read from stdin with no heredoc", r.stderr)
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "body.md").write_text(DISCLOSURE + "\n")
            self.assertEqual(self.commit("gh pr create -t ok -F body.md", cwd=d).returncode, 2)
            r = self.commit("gh pr create -t ok --body-file later.md", cwd=d)
            self.assertIn("does not exist yet", r.stderr)

    def test_board_ids_pass_in_messages_pr_text_and_files_that_travel(self):
        """The user's ruling (2026-12-14): a story or work-item ID is not sensitive."""
        story = "STORY-" + "583920"
        for command in (f'git commit -m "Add the export ({story})"',
                        "gh pr create -t 'Add the export' -b 'Stories carried: " + story + ", WI-" + "771204'"):
            r = self.commit(command)
            self.assertEqual((r.returncode, r.stderr), (0, ""), command)
        r = self.run_hook("Write", {"file_path": "/home/u/.agents/skills/s/SKILL.md", "content": f"see {story}\n"})
        self.assertEqual((r.returncode, r.stdout), (0, ""))

    def test_a_guard_that_cannot_check_refuses(self):
        r = self.run_hook("Bash", {}, raw="not json")
        self.assertEqual(r.returncode, 2)
        self.assertIn("content_guard.py", r.stderr)
        with tempfile.TemporaryDirectory() as lone:              # no sanitize skill beside the copy
            alone = Path(lone) / "hooks" / HOOK.name
            alone.parent.mkdir()
            shutil.copy(HOOK, alone)
            shutil.copy(HOOK.with_name("_fail.py"), alone.with_name("_fail.py"))
            r = self.run_hook("Write", {"file_path": "/x/notes.md", "content": "plain"}, hook=alone)
            self.assertEqual(r.returncode, 2)
            self.assertIn("detect.py is missing", r.stderr)


if __name__ == "__main__":
    unittest.main()
