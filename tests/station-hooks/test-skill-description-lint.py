#!/usr/bin/env python3
"""Tests for the skill_description_lint.py PostToolUse hook.
Target: the repo's hooks/claude-code/skill_description_lint.py, staged as a station holds it (tests/hook_stage.py), by default; HOOK_UNDER_TEST points the run
at a station copy such as ~/.claude/hooks/skill_description_lint.py (seeded per SPEC-CLAUDE-CODE.md §8).
Run: python3 tests/station-hooks/test-skill-description-lint.py

Contract: a SKILL.md whose description breaks the cap or the colon rule exits 2
with the reason on stderr; a clean SKILL.md, any other file, and fixture paths
exit 0; a failure of the hook itself (a missing checker, unreadable payload, a crash) never
blocks: exit 0 with a systemMessage naming the hook, and a log entry.
"""

from __future__ import annotations

import atexit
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

HOOK = Path(os.environ.get("HOOK_UNDER_TEST") or stage_hook("skill_description_lint.py"))
CHECKER = Path(__file__).resolve().parents[2] / "skills" / "skill-authoring" / "scripts" / "check_descriptions.py"


XDG = tempfile.mkdtemp(prefix="sdl-xdg-")     # the hook failure log lands here, never in the real state folder
atexit.register(shutil.rmtree, XDG, True)


def run_full(file_path: str, checker: Path | None = CHECKER, raw: str | None = None):
    env = dict(os.environ, XDG_STATE_HOME=XDG)
    env["SKILL_DESCRIPTION_CHECKER"] = str(checker) if checker else "/nonexistent/check_descriptions.py"
    payload = raw if raw is not None else json.dumps({"tool_name": "Edit", "tool_input": {"file_path": file_path}})
    return subprocess.run([sys.executable, str(HOOK)], input=payload, capture_output=True, text=True, env=env,
                          timeout=30)


def run(file_path: str, checker: Path | None = CHECKER, raw: str | None = None) -> tuple[int, str]:
    p = run_full(file_path, checker, raw)
    return p.returncode, p.stderr


def skill(description: str) -> str:
    return f"---\nname: example\ndescription: {description}\n---\n\n# example\n"


class SkillDescriptionLintTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / "skills" / "example"
        self.dir.mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, text: str, name: str = "SKILL.md", where: Path | None = None) -> Path:
        path = (where or self.dir) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_clean_skill_passes(self):
        code, err = run(str(self.write(skill("Does a thing. Use when asked."))))
        self.assertEqual((code, err), (0, ""))

    def test_over_cap_exits_2_with_length(self):
        code, err = run(str(self.write(skill("x" * 1005))))
        self.assertEqual(code, 2)
        self.assertIn("1005 characters", err)
        self.assertIn("house cap", err)

    def test_colon_in_plain_scalar_exits_2(self):
        code, err = run(str(self.write(skill("Runs at two moments: before and after."))))
        self.assertEqual(code, 2)
        self.assertIn("plain scalar", err)

    def test_folded_block_with_colon_passes(self):
        text = "---\nname: example\ndescription: >-\n  Runs at two moments: before and after.\n---\n"
        code, _ = run(str(self.write(text)))
        self.assertEqual(code, 0)

    def test_other_markdown_is_ignored(self):
        code, _ = run(str(self.write(skill("x" * 900), name="README.md")))
        self.assertEqual(code, 0)

    def test_subagent_and_command_files_are_checked(self):
        for folder in ("agents", "commands"):
            where = Path(self.tmp.name) / folder
            code, err = run(str(self.write(skill("Flags drift: scope, rot."), name="x.md", where=where)))
            self.assertEqual(code, 2, folder)
            self.assertIn("plain scalar", err)
            code, _ = run(str(self.write(skill("Flags drift - scope, rot."), name="y.md", where=where)))
            self.assertEqual(code, 0, folder)
        code, _ = run(str(self.write(skill("Flags drift: scope."), name="x.md", where=Path(self.tmp.name) / "agents" / "deep")))
        self.assertEqual(code, 0)   # only files directly under agents/
        code, _ = run(str(self.write("# Notes on agents\n\nPlain prose: no frontmatter.\n", name="notes.md", where=Path(self.tmp.name) / "agents")))
        self.assertEqual(code, 0)   # a document without frontmatter is not a definition

    def test_fixture_paths_are_skipped(self):
        where = Path(self.tmp.name) / "skills" / "example" / "tests" / "fixtures" / "bad"
        code, _ = run(str(self.write(skill("x" * 900), where=where)))
        self.assertEqual(code, 0)

    def assert_reported(self, p, detail):
        self.assertEqual(p.returncode, 0, p.stderr)
        message = json.loads(p.stdout)["systemMessage"]
        self.assertIn("skill_description_lint.py failed", message)
        self.assertIn(detail, message)
        self.assertIn('"hook": "skill_description_lint.py"', (Path(XDG) / "agent-hooks" / "failures.log").read_text())

    def test_missing_checker_is_reported_not_skipped(self):
        path = self.write(skill("x" * 900))
        self.assert_reported(run_full(str(path), checker=None), "the description checker")

    def test_garbage_payload_is_reported(self):
        self.assert_reported(run_full("", raw="not json"), "hook input is not JSON")

    def test_a_crash_in_the_checker_is_reported(self):
        broken = Path(self.tmp.name) / "broken_checker.py"
        broken.write_text("raise RuntimeError('checker broke')\n")
        self.assert_reported(run_full(str(self.write(skill("fine"))), checker=broken), "RuntimeError: checker broke")


if __name__ == "__main__":
    unittest.main()
