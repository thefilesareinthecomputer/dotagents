#!/usr/bin/env python3
"""Tests for the test_output_guard.py PreToolUse hook.
Target: the repo's hooks/claude-code/test_output_guard.py, staged as a station holds it (tests/hook_stage.py), by default; HOOK_UNDER_TEST points the run at a
station copy such as ~/.claude/hooks/test_output_guard.py.

The pipeline logic is checked in-process on the module (fast); the hook's exit codes and message
are checked through the script once per outcome.
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hook_stage import hook as stage_hook  # noqa: E402

TARGET = Path(os.environ.get("HOOK_UNDER_TEST") or stage_hook("test_output_guard.py"))
STATE = tempfile.TemporaryDirectory()          # the failure log goes here, never to the real state folder
ENV = dict(os.environ, XDG_STATE_HOME=STATE.name)

spec = importlib.util.spec_from_file_location("test_output_guard", TARGET)
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


def run_hook(command: str, tool: str = "Bash") -> subprocess.CompletedProcess:
    payload = {"hook_event_name": "PreToolUse", "tool_name": tool, "session_id": "t",
               "tool_input": {"command": command}}
    return subprocess.run([sys.executable, str(TARGET)], input=json.dumps(payload),
                          capture_output=True, text=True, timeout=10, env=ENV)


class TestOutputGuard(unittest.TestCase):
    BLOCKED = {
        "python3 tests/run_all.py | tail -20": "tail",
        "python3 tests/run_all.py 2>/dev/null | grep -E '^FAIL'": "grep",
        "cd /r && python3 tests/run_all.py --only kg 2>&1 | head": "head",
        "python3 -m unittest discover -s tests -t tests 2>&1 | tail -3": "tail",
        "python3 -m unittest test_x |& tail -5": "tail",
        "uv run pytest -q | tail -5": "tail",
        ".venv/bin/python -m pytest -q 2>&1 | grep -c passed": "grep",
        "pytest | wc -l": "wc",
        "python3 tests/run_all.py | tee /tmp/r.log | tail -5": "tail",
        "PYTHONPATH=x python3 -m unittest t | LC_ALL=C sed -n 1,5p": "sed",
        "python3 ~/.claude/hooks/procguard.py --timeout 60 -- python3 tests/run_all.py | awk '{print}'": "awk",
        "for d in a b; do python3 -m unittest discover -s $d 2>&1 | tail -1; done": "tail",
        "uv run python -m pytest tests | tail": "tail",
        "timeout 600 python3 -I tests/run_all.py --only kg | grep FAIL": "grep",
        "/usr/bin/python3 -X importtime -m unittest t 2>&1 | head": "head",
    }
    ALLOWED = [
        "python3 tests/run_all.py --failures-only",
        "python3 tests/run_all.py > /tmp/run.log 2>&1; grep -E '^FAIL' /tmp/run.log",
        "python3 -m unittest discover -s tests -t tests",
        "python3 tests/run_all.py 2>&1 | tee /tmp/run.log",
        "python3 tests/run_all.py | cat",
        "git log --oneline | tail -5",
        "grep -n unittest notes.md | head",
        "echo 'python3 -m unittest | tail' > /tmp/x.txt",
        "git commit -m \"run_all.py | tail was the old habit\"",
        "python3 tests/run_all.py && git log | head -3",
        "cat <<'EOF'\npython3 -m unittest | tail\nEOF",
        "ls tests | grep run_all",
        # A path or a word that only mentions a runner is not a test run (review, 2026-12-01).
        "git diff HEAD -- tests/run_all.py | head -100",
        "sed -n 1,80p tests/test_run_all.py | head",
        "grep -rn pytest . | head",
        "pip show pytest | grep Version",
        "echo pytest | wc -c",
        "python3 -c 'import unittest' | head",
        "python3 tools/report.py tests/run_all.py | head",
    ]

    def test_a_long_hostile_command_is_checked_in_linear_time(self):
        for command in ("pytest |" * 3999, "'\"a" * 10666, "python3 -m unittest | " * 1400 + "tail"):
            with self.subTest(shape=command[:12]):
                start = time.process_time()
                guard.check(command[:guard.MAX_COMMAND])
                # Linear: about 10 ms here; the quadratic form took 11.9 s on the first shape.
                self.assertLess(time.process_time() - start, 1.0)

    def test_test_runs_piped_into_a_filter_are_refused(self):
        for command, filt in self.BLOCKED.items():
            with self.subTest(command=command):
                reason = guard.check(command)
                self.assertIn(f"pipes a test run into `{filt}`", reason)

    def test_unfiltered_runs_and_other_pipelines_pass(self):
        for command in self.ALLOWED:
            with self.subTest(command=command):
                self.assertEqual(guard.check(command), "")

    def test_the_hook_refuses_with_exit_2_and_names_the_alternatives(self):
        r = run_hook("python3 tests/run_all.py | tail -20")
        self.assertEqual(r.returncode, 2)
        self.assertIn("pipes a test run into `tail`", r.stderr)
        self.assertIn("python3 tests/run_all.py --failures-only", r.stderr)
        self.assertIn("> /tmp/<name>.log 2>&1", r.stderr)

    def test_the_hook_passes_other_commands_and_other_tools(self):
        for command, tool in (("python3 tests/run_all.py --failures-only", "Bash"),
                              ("python3 tests/run_all.py | tail", "Read")):
            with self.subTest(command=command, tool=tool):
                r = run_hook(command, tool)
                self.assertEqual((r.returncode, r.stderr), (0, ""))


class ErrorPaths(unittest.TestCase):
    """A guard that cannot do its check blocks the call and names itself."""

    def assertBlocked(self, r, detail):
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("blocked: test_output_guard.py could not check this call", r.stderr)
        self.assertIn(detail, r.stderr)

    def test_garbage_input_blocks(self):
        r = subprocess.run([sys.executable, str(TARGET)], input="not json", capture_output=True, text=True,
                           timeout=10, env=ENV)
        self.assertBlocked(r, "JSONDecodeError")

    def test_a_payload_that_is_not_an_object_blocks(self):
        r = subprocess.run([sys.executable, str(TARGET)], input="[]", capture_output=True, text=True,
                           timeout=10, env=ENV)
        self.assertBlocked(r, "stdin is not a JSON object")

    def test_a_command_too_long_to_read_is_refused_with_its_reason_not_as_a_failure(self):
        payload = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "echo ok\n" * 5000}}
        with tempfile.TemporaryDirectory() as state:
            r = subprocess.run([sys.executable, str(TARGET)], input=json.dumps(payload), capture_output=True,
                               text=True, timeout=10, env=dict(ENV, XDG_STATE_HOME=state))
            self.assertEqual(r.returncode, 2)
            self.assertIn("command too long to check (over 32000 characters); split it into shorter commands",
                          r.stderr)
            self.assertNotIn("could not check this call", r.stderr)
            self.assertFalse(Path(state, "agent-hooks").exists(), "a limit is not logged as a failure")

    def test_a_missing_companion_module_blocks(self):
        with tempfile.TemporaryDirectory() as folder:
            alone = Path(folder) / TARGET.name
            shutil.copy(TARGET, alone)
            shutil.copy(TARGET.with_name("_fail.py"), alone.with_name("_fail.py"))
            payload = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "ls"}}
            r = subprocess.run([sys.executable, str(alone)], input=json.dumps(payload), capture_output=True,
                               text=True, timeout=10, env=ENV)
        self.assertBlocked(r, "FileNotFoundError")

    def test_a_missing_failure_helper_still_blocks(self):
        with tempfile.TemporaryDirectory() as folder:
            alone = Path(folder) / TARGET.name
            shutil.copy(TARGET, alone)
            r = subprocess.run([sys.executable, str(alone)], input="not json", capture_output=True, text=True,
                               timeout=10, env=ENV)
        self.assertEqual(r.returncode, 2)
        self.assertIn("blocked: test_output_guard.py could not load _fail.py", r.stderr)


if __name__ == "__main__":
    unittest.main()
