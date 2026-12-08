#!/usr/bin/env python3
"""Tests for ask-before-claude-folder-edits.sh, the prompt before a file write inside ~/.claude.

Target: the repo's hooks/claude-code/ask-before-claude-folder-edits.sh, staged as a station
holds it (tests/hook_stage.py), since it sources _require.sh from its own folder;
HOOK_UNDER_TEST points the run at a station copy such as
~/.claude/hooks/ask-before-claude-folder-edits.sh.
Run: python3 tests/station-hooks/test-ask-before-claude-folder-edits.py   (or via unittest discover)

Contract: a write tool aimed at a file inside ~/.claude (after ~ expansion, a relative path
against cwd, and lexical .. collapse) gets `ask`; so does a repository's own
.claude/settings.json or settings.local.json; a headless seat (AGENTS_APP_SEAT or
BRAIN_SEAT) gets `deny` with the `brain-gate: claude-folder:` prefix instead; any other path
or tool gets no decision; every error path (no jq, a garbage or empty payload, a relative path
without a cwd, a failing python3, a missing preamble) blocks with exit 2 and the stderr line. HOME is a
temporary folder, so nothing here reads or writes the real one.
"""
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
from hook_stage import hook as stage_hook  # noqa: E402

BASH = shutil.which("bash")  # the bash this run uses; a restricted PATH cannot find it again
TARGET = Path(os.environ.get("HOOK_UNDER_TEST") or stage_hook("ask-before-claude-folder-edits.sh"))


class ClaudeFolderPrompt(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="ask-claude-folder-"))
        cls.home = cls.tmp / "home"
        (cls.home / ".claude").mkdir(parents=True)
        cls.state = cls.tmp / "state"

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_hook(self, tool, tool_input, *, cwd=None, seat=None, target=None):
        env = {k: v for k, v in os.environ.items() if k not in ("AGENTS_APP_SEAT", "BRAIN_SEAT")}
        env["HOME"] = str(self.home)
        env["XDG_STATE_HOME"] = str(self.state)
        if seat:
            env["AGENTS_APP_SEAT"] = seat
        payload = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tool_input,
                   "cwd": str(cwd or self.home)}
        p = subprocess.run(["bash", str(target or TARGET)], input=json.dumps(payload), env=env,
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)["hookSpecificOutput"] if p.stdout.strip() else None

    def decision(self, out):
        self.assertIsNotNone(out)
        return out["permissionDecision"]

    def test_a_write_inside_the_claude_folder_asks_however_the_path_is_written(self):
        h = self.home
        for tool, ti in (("Write", {"file_path": f"{h}/.claude/settings.json"}),
                         ("Edit", {"file_path": "~/.claude/hooks/x.sh"}),
                         ("MultiEdit", {"file_path": ".claude/CLAUDE.md"}),
                         ("Write", {"file_path": f"{h}/Documents/../.claude/x.md"}),
                         ("NotebookEdit", {"notebook_path": f"{h}/.claude/n.ipynb"}),
                         ("Write", {"file_path": f"{h}/.claude"})):
            out = self.run_hook(tool, ti)
            self.assertEqual(self.decision(out), "ask", ti)
            self.assertIn("global ~/.claude config folder", out["permissionDecisionReason"])

    def test_a_repository_permission_file_asks(self):
        for name in ("settings.json", "settings.local.json"):
            out = self.run_hook("Edit", {"file_path": f"{self.tmp}/repo/.claude/{name}"})
            self.assertEqual(self.decision(out), "ask")
            self.assertIn("repository permission file", out["permissionDecisionReason"])

    def test_a_headless_seat_is_denied_with_the_parseable_prefix(self):
        for path in (f"{self.home}/.claude/settings.json", f"{self.tmp}/repo/.claude/settings.json"):
            out = self.run_hook("Write", {"file_path": path}, seat="seat-1")
            self.assertEqual(self.decision(out), "deny")
            self.assertTrue(out["permissionDecisionReason"].startswith("brain-gate: claude-folder: seat seat-1"))

    def test_other_paths_and_tools_get_no_decision(self):
        h = self.home
        for tool, ti in (("Write", {"file_path": f"{h}/project/app.py"}),
                         ("Write", {"file_path": f"{h}/.claudex/x"}),
                         ("Write", {"file_path": f"{self.tmp}/repo/.claude/agents/a.md"}),
                         ("Read", {"file_path": f"{h}/.claude/settings.json"}),
                         ("Write", {})):
            self.assertIsNone(self.run_hook(tool, ti), ti)

    # ---- error paths: the guard blocks (exit 2 plus the stderr line) and logs ----------------
    GOOD = {"hook_event_name": "PreToolUse", "tool_name": "Write", "cwd": "/",
            "tool_input": {"file_path": "/nowhere/app.py"}}

    def run_raw(self, stdin, *, target=None, path=None):
        env = {k: v for k, v in os.environ.items() if k not in ("AGENTS_APP_SEAT", "BRAIN_SEAT")}
        env.update(HOME=str(self.home), XDG_STATE_HOME=str(self.state))
        if path:
            env["PATH"] = path
        return subprocess.run([BASH, str(target or TARGET)], input=stdin, env=env,
                              capture_output=True, text=True, timeout=30)

    def assert_blocked(self, p, what, *, logged=True):
        name = TARGET.name
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertEqual(p.stdout, "")
        self.assertEqual(p.stderr.strip(),
                         f"blocked: {name} could not check this call ({what}), so it refuses it rather than "
                         "let it through unchecked. Next step: fix the hook, or the user switches it off in the "
                         "harness's hook settings until it is fixed; never retry the call another way.")
        if logged:
            line = json.loads((self.state / "agent-hooks" / "failures.log").read_text().splitlines()[-1])
            self.assertEqual((line["hook"], line["kind"]), (name, "blocked"))
            self.assertTrue(line["ts"] and line["what"])

    def test_no_jq_blocks(self):
        bindir = self.tmp / "nojq"
        bindir.mkdir(exist_ok=True)
        for tool in ("cat", "tr", "date", "mkdir", "dirname", "python3"):
            if not (bindir / tool).exists():
                (bindir / tool).symlink_to(shutil.which(tool))
        self.assert_blocked(self.run_raw(json.dumps(self.GOOD), path=str(bindir)), "dependency missing: jq")

    def test_garbage_and_empty_stdin_block(self):
        self.assert_blocked(self.run_raw("not even json"), "jq could not parse the payload")
        self.assert_blocked(self.run_raw(""), "the payload is empty")

    def test_a_relative_path_without_a_cwd_blocks(self):
        payload = dict(self.GOOD, cwd="", tool_input={"file_path": "app.py"})
        self.assert_blocked(self.run_raw(json.dumps(payload)), "a relative path came without a cwd")

    def test_a_failing_python_blocks(self):
        bindir = self.tmp / "badpy"
        bindir.mkdir(exist_ok=True)
        for tool in ("cat", "tr", "date", "mkdir", "dirname", "jq"):
            if not (bindir / tool).exists():
                (bindir / tool).symlink_to(shutil.which(tool))
        (bindir / "python3").write_text("#!/bin/sh\nexit 1\n")
        (bindir / "python3").chmod(0o755)
        self.assert_blocked(self.run_raw(json.dumps(self.GOOD), path=str(bindir)),
                            "python3 could not normalize the path")

    def test_a_missing_preamble_blocks_instead_of_passing(self):
        lone = self.tmp / "lone"
        lone.mkdir()
        shutil.copy2(TARGET, lone / TARGET.name)
        self.assert_blocked(self.run_raw(json.dumps(self.GOOD), target=lone / TARGET.name),
                            "_require.sh is missing", logged=False)


if __name__ == "__main__":
    unittest.main()
