#!/usr/bin/env python3
"""Tests for the deny_debugger_attach.py PreToolUse hook.
Target: the repo's hooks/deny_debugger_attach.py, staged as a station holds it (tests/hook_stage.py), by default; HOOK_UNDER_TEST points the run
at a station copy such as ~/.claude/hooks/deny_debugger_attach.py.
Run: python3 tests/station-hooks/test-deny-debugger-attach.py   (or via unittest discover)

Contract: a shell command whose program is lldb, gdb, debugserver or DevToolsSecurity exits 2
with the reason on stderr; a command that only mentions them exits 0. An error of the hook's own
(garbage input, a missing companion file, a command too long to read) exits 2 and names the hook.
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

TARGET = Path(os.environ.get("HOOK_UNDER_TEST") or stage_hook("deny_debugger_attach.py"))
STATE = tempfile.TemporaryDirectory()          # the failure log goes here, never to the real state folder
# Declare the binding under test; never inherit the agent running the suite.
ENV = dict(os.environ, XDG_STATE_HOME=STATE.name, HOOK_HARNESS="claude-code")


def run(command: str, tool: str = "Bash", harness: str = "claude-code") -> subprocess.CompletedProcess:
    payload = {"hook_event_name": "PreToolUse", "tool_name": tool, "session_id": "t",
               "tool_input": {"command": command}}
    return subprocess.run([sys.executable, str(TARGET)], input=json.dumps(payload),
                          capture_output=True, text=True, timeout=10,
                          env=dict(ENV, HOOK_HARNESS=harness))


class DebuggerCase(unittest.TestCase):
    BLOCKED = [
        'timeout 180 lldb --batch -p 75541 -o "command script import /tmp/scan.py" -o scan',
        "lldb -p 1234",
        "lldb --attach-name Python",
        "/usr/bin/lldb -p 1",
        "sudo lldb -p 1",
        "env FOO=1 lldb",
        "nohup gdb -p 99 &",
        "git status && gdb ./a.out",
        "cd /tmp; debugserver localhost:1234 --attach=99",
        "DevToolsSecurity -enable",
        "DevToolsSecurity -status",
        "X=1 timeout -s KILL 30 lldb",
        "xcrun lldb --version",
        "cat <<EOF | lldb -p 1\nscript\nEOF",
        "(gdb -p 1)",
        "cat <<<X\nlldb -p 1\nX",  # a here-string has no body to leave out
        "echo 1 | xargs lldb -p",
        "arch -arm64 lldb",
    ]
    ALLOWED = [
        "grep -n lldb file.py",
        "echo gdb",
        "which lldb",
        "ls /usr/bin/lldb",
        "git commit -m 'never run lldb on a live process'",
        "python3 -m unittest",
        "rg 'lldb|gdb' src",
        # quoted text and here-documents that hold a separator or start a line with the word
        'git commit -m "fix\n\ngdb was mentioned on its own line"',
        'grep -n "a; lldb -p 1" notes.md',
        'echo "(gdb) prompt text"',
        "python3 script.py <<EOF\nlldb is named on a here-document line\nEOF",
        "python3 - <<'PY'\ncommands = ['lldb -p 1']\nPY",
    ]

    def test_debugger_programs_are_blocked(self):
        for cmd in self.BLOCKED:
            with self.subTest(cmd=cmd):
                p = run(cmd)
                self.assertEqual(p.returncode, 2, p.stderr)
                self.assertIn("Blocked:", p.stderr)
                self.assertIn("`!`", p.stderr)

    def test_mentions_pass(self):
        for cmd in self.ALLOWED:
            with self.subTest(cmd=cmd):
                p = run(cmd)
                self.assertEqual(p.returncode, 0, p.stderr)

    def test_a_large_command_is_fast(self):
        """Unclosed here-document openings once made the scan quadratic: 64 KB took six seconds."""
        import time
        for cmd in ("cat <<A\n" * 3500, "x = y << z\n" * 2800):
            with self.subTest(size=len(cmd)):
                started = time.monotonic()
                self.assertEqual(run(cmd).returncode, 0)
                self.assertLess(time.monotonic() - started, 2)

    def test_other_tools_pass(self):
        self.assertEqual(run("lldb -p 1", tool="Read").returncode, 0)

    def test_claude_code_and_codex_share_shell_decisions(self):
        for harness in ("claude-code", "codex"):
            for cmd, want in (("lldb -p 1234", 2), ("grep -n lldb file.py", 0)):
                with self.subTest(harness=harness, cmd=cmd):
                    self.assertEqual(run(cmd, harness=harness).returncode, want)


class ErrorPaths(unittest.TestCase):
    """A guard that cannot do its check blocks the call and names itself."""

    def assertBlocked(self, p, detail):
        self.assertEqual(p.returncode, 2, p.stderr)
        self.assertIn("blocked: deny_debugger_attach.py could not check this call", p.stderr)
        self.assertIn(detail, p.stderr)

    def test_garbage_input_blocks(self):
        p = subprocess.run([sys.executable, str(TARGET)], input="not json",
                           capture_output=True, text=True, timeout=10, env=ENV)
        self.assertBlocked(p, "JSONDecodeError")

    def test_a_payload_that_is_not_an_object_blocks(self):
        p = subprocess.run([sys.executable, str(TARGET)], input="[]",
                           capture_output=True, text=True, timeout=10, env=ENV)
        self.assertBlocked(p, "stdin is not a JSON object")

    def test_a_command_too_long_to_read_is_refused_with_its_reason_not_as_a_failure(self):
        payload = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "echo ok\n" * 40000}}
        with tempfile.TemporaryDirectory() as state:
            p = subprocess.run([sys.executable, str(TARGET)], input=json.dumps(payload), capture_output=True,
                               text=True, timeout=10, env=dict(ENV, XDG_STATE_HOME=state))
            self.assertEqual(p.returncode, 2)
            self.assertIn("command too long to check (over 32000 characters); split it into shorter commands",
                          p.stderr)
            self.assertNotIn("could not check this call", p.stderr)
            self.assertFalse(Path(state, "agent-hooks").exists(), "a limit is not logged as a failure")

    def test_a_missing_companion_module_blocks(self):
        with tempfile.TemporaryDirectory() as folder:
            alone = Path(folder) / TARGET.name
            shutil.copy(TARGET, alone)
            shutil.copy(TARGET.with_name("_fail.py"), alone.with_name("_fail.py"))
            payload = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "lldb -p 1"}}
            p = subprocess.run([sys.executable, str(alone)], input=json.dumps(payload),
                               capture_output=True, text=True, timeout=10, env=ENV)
        self.assertBlocked(p, "FileNotFoundError")

    def test_a_missing_failure_helper_still_blocks(self):
        with tempfile.TemporaryDirectory() as folder:
            alone = Path(folder) / TARGET.name
            shutil.copy(TARGET, alone)
            p = subprocess.run([sys.executable, str(alone)], input="not json",
                               capture_output=True, text=True, timeout=10, env=ENV)
        self.assertEqual(p.returncode, 2)
        self.assertIn("blocked: deny_debugger_attach.py could not load _fail.py", p.stderr)


if __name__ == "__main__":
    unittest.main()
