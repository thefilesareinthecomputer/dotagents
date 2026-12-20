#!/usr/bin/env python3
"""Tests for the background_guard.py PreToolUse hook.
Target: the repo's hooks/background_guard.py, staged as a station holds it (tests/hook_stage.py), by default; HOOK_UNDER_TEST points the run
at a station copy such as ~/.claude/hooks/background_guard.py.
Run: python3 tests/station-hooks/test-background-guard.py   (or via unittest discover)

Contract: a run_in_background command passes in any form. Any command that detaches work (a lone
`&`, nohup, setsid, disown, daemonize) exits 2, foreground or background. Quoted text, `&&`, `2>&1`
and here-document bodies never count. A command too long to parse is scanned for a lone `&` and the
detacher names. An error of the hook's own (garbage input, a missing companion file) exits 2 and
names it.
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

TARGET = Path(os.environ.get("HOOK_UNDER_TEST") or stage_hook("background_guard.py"))
STATE = tempfile.TemporaryDirectory()          # the failure log goes here, never to the real state folder
# Declare the binding under test; never inherit the agent running the suite.
ENV = dict(os.environ, XDG_STATE_HOME=STATE.name, HOOK_HARNESS="claude-code")
REPO = Path(__file__).resolve().parents[2]
# The guard accepts procguard by content, so the tests point at the copy beside the hook
# under test rather than at whatever this machine's station holds.
PG = f"python3 {TARGET.parent / 'procguard.py'}"
SKILL_COPY = REPO / "skills" / "skill-design" / "scripts" / "procguard.py"


def run(command: str, background: bool = False, tool: str = "Bash",
        harness: str = "claude-code") -> subprocess.CompletedProcess:
    tool_input = {"command": command}
    if background:
        tool_input["run_in_background"] = True
    payload = {"hook_event_name": "PreToolUse", "tool_name": tool, "session_id": "t", "tool_input": tool_input}
    return subprocess.run([sys.executable, str(TARGET)], input=json.dumps(payload),
                          capture_output=True, text=True, timeout=10,
                          env=dict(ENV, HOOK_HARNESS=harness))


class BackgroundCase(unittest.TestCase):
    ALLOWED = [
        f"{PG} --timeout 600 -- python3 /tmp/scratch/bench.py",
        f"cd /tmp/x && {PG} --timeout 7200 --grace 5 -- npm run build",
        f"/usr/bin/python3 {SKILL_COPY} --timeout 30 -- make test",
        f"{PG} --timeout 900 -- bash -c 'make serve & wait'",
        f"{PG} --timeout 60 -- bash -c 'echo $(date)'",                            # inside the guard
    ]
    # Once refused for their form; a background command no longer has to be a procguard call.
    UNWRAPPED = [
        "python3 /Users/someone/.claude/hooks/procguard.py --timeout 30 -- make test",   # no such file
        f"{PG} --timeout 60 --det --timeout 9999999 -- sleep 99999",                     # abbreviation, repeat
        f"{PG} --timeout 60 --timeout 9999999 -- sleep 99999",
        f"{PG} --timeout 60 --grace 9999999 -- sleep 99999",
        f"{PG} --timeout=60 -- sleep 99999",
        f"{PG} --timeout 60 -- setsid sleep 99999",
        f"{PG} --timeout 60 -- nohup sleep 99999",
        f'cd "$(sleep 99999; echo /tmp)" && {PG} --timeout 60 -- make',            # runs outside the guard
        f"{PG} --timeout 60 -- echo `sleep 99999`",
        "python3 -I - <<'EOF'\nimport time\ntime.sleep(99999)\nEOF",   # the Nov 14 command shape
        "python3 /tmp/bench.py",
        "sleep 1000",
        f"{PG} -- python3 x.py",
        f"{PG} --timeout 0 -- python3 x.py",
        f"{PG} --timeout 7201 -- python3 x.py",
        f"{PG} --timeout soon -- python3 x.py",
        f"{PG} --timeout 60 --detached -- python3 x.py",
        f"{PG} --timeout 60",
        f"{PG} --timeout 60 -- python3 - <<'EOF'\nprint(1)\nEOF",
        f"{PG} --timeout 60 -- python3 -I -",
        f"git status; {PG} --timeout 60 -- make",
        f"{PG} --timeout 10 -- sleep 1 > >(sleep 999)",                              # runs outside the guard
        f"cd /tmp;\nsleep 99999\n{PG} --timeout 10 -- true",                         # `;\n` is one token
        f"cd /tmp &&\nsleep 99999\n{PG} --timeout 10 -- true",
        f"cd {TARGET.parent} && python3 procguard.py --timeout 10 -- sleep 1",        # relative path
    ]

    def test_allowed(self):
        for cmd in self.ALLOWED:
            with self.subTest(cmd=cmd):
                p = run(cmd, background=True)
                self.assertEqual(p.returncode, 0, p.stderr)

    def test_unwrapped_background_commands_pass(self):
        for cmd in self.UNWRAPPED:
            with self.subTest(cmd=cmd):
                p = run(cmd, background=True)
                self.assertEqual(p.returncode, 0, p.stderr)

    def test_foreground_commands_are_not_wrapped(self):
        for cmd in ("python3 /tmp/bench.py", "python3 - <<'EOF'\nprint(1)\nEOF", "make test"):
            with self.subTest(cmd=cmd):
                self.assertEqual(run(cmd).returncode, 0)

    def test_claude_code_and_codex_share_shell_decisions(self):
        for harness in ("claude-code", "codex"):
            for cmd, want in (("sleep 1000 &", 2), ("make && make test", 0)):
                with self.subTest(harness=harness, cmd=cmd):
                    self.assertEqual(run(cmd, harness=harness).returncode, want)


class DetachCase(unittest.TestCase):
    BLOCKED = [
        "python3 server.py &",
        "python3 server.py & echo started",
        "nohup python3 server.py",
        "setsid python3 server.py",
        "python3 a.py & disown",
        "FOO=1 nohup ./run.sh > log 2>&1",
        "nohup sleep 99999 & echo $'a\\'b'",       # bash quoting shlex cannot parse
        'bash -c "sleep 99999 &"',
        "sh -c 'setsid sleep 99999'",
        "(sleep 1000 &)",
        "sleep 1000 &;echo x",
        "(sleep 1000 &); wait",                      # a subshell's job is not the outer shell's to wait for
        "sleep 1000 & echo wait",                    # the word as an argument is no wait
        "wait; sleep 1000 &",                        # a wait before the job waits for nothing
        "bash <<'EOF'\nsleep 1000 &\nEOF",          # a here-document a shell runs is commands
        # found by the security review of 2026-12-18: a wait that does not wait for every job
        "sleep 100 & sleep 1 & wait -n",             # one job only
        "sleep 100 & sleep 1 & wait $!",             # the last job only
        "(sleep 100 & ) ; wait",                     # the job is the subshell's
        "sleep 100 & true | wait",                   # wait in a pipeline runs in a subshell
        "sleep 100 & (wait)",
        "sleep 100 & false && wait",                 # wait never runs
        "echo $(sleep 100 >/dev/null 2>&1 & ) ; wait",
        "echo `sleep 100 >/dev/null 2>&1 &` ; wait",
        "sleep 100 & exit 0; wait",
        # a wait by PID covers one job, and only the job whose PID it captured
        "sleep 100 & pid=$!; wait $other",
        "sleep 100 & sleep 1 & pid=$!; wait $pid",
        "sleep 100 & pid=$!; false && wait $pid",
        # found by the security review of 2026-12-19: zsh's `wait PID` returns while an earlier
        # stage of a pipeline still runs, and a variable set again no longer holds the job's PID
        "sleep 30 | true & wait $!",
        "sleep 30 | true & p=$!; wait $p",
        "sleep 30 & pid=$!; pid=1; wait $pid",
    ]
    ALLOWED = [
        "make && make test",
        "make 2>&1 | tee build.log",
        "make |& tee build.log",
        "cmd > out.log 2>&1",
        "cmd &> out.log",
        "echo 'a & b'",
        'git commit -m "fix: x & y; nohup in text"',
        "grep -n 'nohup' file.sh",
        "cat <<'EOF' > notes.txt\nrun it with nohup &\nEOF",
        "curl -s 'https://example.com/?a=1&b=2'",
        # one job joined by its own PID, and a closed or copied input, detach nothing
        "serve & pid=$!; curl -s localhost:1; kill $pid; wait $pid",
        "sleep 2 & wait $!",
        'sleep 2 &\npid=$!\nwait "$pid" 2>/dev/null',
        "cmd <&0", "cmd <&-", "exec 3<&-",
        # the command waits for its own jobs, so nothing outlives it (seen 2026-12-18 in a replay)
        "for s in a b; do (run-tests $s > /tmp/$s.log 2>&1) & done; wait",   # the subshell itself is the job
        "{ sleep 2 & } ; wait",
        "/bin/sleep 2 & ps -o pid,nice -p $!; wait",
        "a.sh > a.log 2>&1 &\nb.sh > b.log 2>&1 &\nwait\ncat a.log b.log",
    ]

    def test_blocked_foreground_and_background(self):
        for cmd in self.BLOCKED:
            for bg in (False, True):
                with self.subTest(cmd=cmd, background=bg):
                    p = run(cmd, background=bg)
                    self.assertEqual(p.returncode, 2, cmd)
                    self.assertIn("detaches", p.stderr)

    def test_allowed(self):
        for cmd in self.ALLOWED:
            with self.subTest(cmd=cmd):
                p = run(cmd)
                self.assertEqual(p.returncode, 0, p.stderr)


class EdgeCase(unittest.TestCase):
    def test_other_tools_pass(self):
        self.assertEqual(run("python3 server.py &", tool="Read").returncode, 0)


    def test_unparseable_commands_fall_back_to_a_plain_scan(self):
        # shlex cannot parse these; a lone `&` still refuses, anything else passes.
        self.assertEqual(run("echo 'unterminated &").returncode, 2)
        self.assertEqual(run("echo $'it\\'s fine' && make").returncode, 0)


class ErrorPaths(unittest.TestCase):
    """A guard that cannot do its check blocks the call and names itself."""

    def assertBlocked(self, p, detail):
        self.assertEqual(p.returncode, 2, p.stderr)
        self.assertIn("blocked: background_guard.py could not check this call", p.stderr)
        self.assertIn(detail, p.stderr)

    def test_garbage_input_blocks(self):
        p = subprocess.run([sys.executable, str(TARGET)], input="not json", capture_output=True,
                           text=True, timeout=10, env=ENV)
        self.assertBlocked(p, "JSONDecodeError")

    def test_a_payload_that_is_not_an_object_blocks(self):
        p = subprocess.run([sys.executable, str(TARGET)], input="[]", capture_output=True,
                           text=True, timeout=10, env=ENV)
        self.assertBlocked(p, "stdin is not a JSON object")

    def test_a_long_command_is_scanned_not_refused(self):
        """Length is no reason to refuse: a long command is scanned for a lone `&` instead."""
        for tail, want in (("", 0), (" &", 2), (" ; nohup sleep 1", 2)):
            payload = {"hook_event_name": "PreToolUse", "tool_name": "Bash",
                       "tool_input": {"command": "echo " + "x" * 33_000 + tail}}
            p = subprocess.run([sys.executable, str(TARGET)], input=json.dumps(payload), capture_output=True,
                               text=True, timeout=10, env=ENV)
            self.assertEqual(p.returncode, want, p.stderr)

    def test_the_refusal_names_run_in_background_only(self):
        p = run("sleep 5 &", background=False)
        self.assertIn("Use the Bash tool's run_in_background instead.", p.stderr)
        self.assertNotIn("procguard", p.stderr)

    def test_a_missing_companion_module_blocks(self):
        with tempfile.TemporaryDirectory() as folder:
            alone = Path(folder) / TARGET.name
            shutil.copy(TARGET, alone)
            shutil.copy(TARGET.with_name("_fail.py"), alone.with_name("_fail.py"))
            payload = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "ls"}}
            p = subprocess.run([sys.executable, str(alone)], input=json.dumps(payload),
                               capture_output=True, text=True, timeout=10, env=ENV)
        self.assertBlocked(p, "FileNotFoundError")

    def test_a_missing_failure_helper_still_blocks(self):
        with tempfile.TemporaryDirectory() as folder:
            alone = Path(folder) / TARGET.name
            shutil.copy(TARGET, alone)
            p = subprocess.run([sys.executable, str(alone)], input="not json", capture_output=True,
                               text=True, timeout=10, env=ENV)
        self.assertEqual(p.returncode, 2)
        self.assertIn("blocked: background_guard.py could not load _fail.py", p.stderr)


if __name__ == "__main__":
    unittest.main()
