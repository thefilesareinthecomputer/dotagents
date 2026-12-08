#!/usr/bin/env python3
"""Tests for the daily_scan_check.py SessionStart hook.
Target: the repo's hooks/claude-code/daily_scan_check.py, staged as a station holds it (tests/hook_stage.py), by
default; HOOK_UNDER_TEST points the run at a station copy such as ~/.claude/hooks/daily_scan_check.py.
Run: python3 tests/station-hooks/test-daily-scan-check.py   (or via unittest discover)

Contract: exit 0 on every path. Asks `local-security signatures scan --check` (a fake here, named with --bin):
silent when today's scan ran; a systemMessage plus additionalContext offering the scan when it has not; the
cleaned "ran today but did not finish whole" line plus fixed context on exit 3; a systemMessage naming the
failure when the check itself could not run, so a failed check never reads as a scan.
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

TARGET = Path(os.environ.get("HOOK_UNDER_TEST") or stage_hook("daily_scan_check.py"))


class TestDailyScanCheck(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="dsc-test-"))

    def fake(self, name, body):
        path = self.tmp / name
        path.write_text("#!/bin/bash\n" + body + "\n")
        path.chmod(0o755)
        return path

    def run_hook(self, binary, *extra, target=None):
        env = {**os.environ, "XDG_STATE_HOME": str(self.tmp / "state")}
        return subprocess.run([sys.executable, str(target or TARGET), "--bin", str(binary), *extra], input="{}",
                              capture_output=True, text=True, timeout=30, env=env)

    def test_a_crash_in_the_hook_itself_is_reported_and_logged(self):
        # A station copy whose procguard raises: the top-level handler must name the hook, not exit silently.
        copy = self.tmp / "broken"
        shutil.copytree(TARGET.parent, copy, ignore=shutil.ignore_patterns("__pycache__"))
        (copy / "procguard.py").write_text("def run(*a, **k):\n    raise RuntimeError('boom')\n")
        r = self.run_hook(self.fake("any", "exit 0"), target=copy / "daily_scan_check.py")
        self.assertEqual(r.returncode, 0, r.stderr)
        message = json.loads(r.stdout)["systemMessage"]
        self.assertIn("daily_scan_check.py failed", message)
        self.assertIn("RuntimeError: boom", message)
        log = (self.tmp / "state" / "agent-hooks" / "failures.log").read_text()
        self.assertIn('"hook": "daily_scan_check.py"', log)

    def test_silent_when_today_scan_ran_and_the_check_got_the_right_arguments(self):
        binary = self.fake("ran", '[ "$*" = "signatures scan --check" ] || exit 9\n'
                                  'echo "signatures scan: ran today, finished 08:00"; exit 0')
        r = self.run_hook(binary)
        self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)

    def test_offers_the_scan_once_per_session_when_it_has_not_run(self):
        # Single quotes: inside double quotes bash would run the backticked command for real.
        binary = self.fake("notyet", "echo 'signatures scan: not yet today; run `local-security signatures scan`'; exit 1")
        r = self.run_hook(binary)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertIn("today's scan hasn't run", out["systemMessage"])
        context = out["hookSpecificOutput"]["additionalContext"]
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "SessionStart")
        self.assertIn("local-security signatures scan", context)
        self.assertIn("do not ask again", context)
        self.assertIn("not mid-task", context)

    def test_a_crash_that_exits_1_is_a_failed_check_not_a_missing_scan(self):
        binary = self.fake("crash", 'echo "Traceback: something broke" >&2; exit 1')
        out = json.loads(self.run_hook(binary).stdout)
        self.assertIn("could not be checked (Traceback: something broke)", out["systemMessage"])
        self.assertNotIn("hookSpecificOutput", out)

    def test_a_scan_that_ran_but_not_whole_is_relayed_not_offered_again(self):
        line = "signatures scan: ran today but did not finish whole (exit 5 at 14:05 local time); run doctor"
        # an ANSI escape and a right-to-left override (UTF-8 octal, as bash 3.2's printf has no \u) after the line
        r = self.run_hook(self.fake("partial", f"printf '%s\\033[31m\\342\\200\\256%s\\n' '{line}' '{'x' * 400}'; exit 3"))
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        message = out["systemMessage"]
        self.assertTrue(message.startswith(f"local-security: {line}"), message)
        self.assertEqual(len(message), len("local-security: ") + 300)  # capped
        self.assertNotIn(chr(0x1B), message)
        self.assertNotIn(chr(0x202E), message)
        context = out["hookSpecificOutput"]["additionalContext"]
        self.assertIn("local-security doctor", context)
        self.assertNotIn("14:05", context)  # tool text never reaches the agent's context
        self.assertNotIn("could not be checked", message)

    def test_exit_3_without_its_line_at_a_line_start_is_a_failed_check(self):
        r = self.run_hook(self.fake("odd", 'echo "path/signatures scan: ran today but did not finish whole"; '
                                           'echo "unexpected" >&2; exit 3'))
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertIn("could not be checked (unexpected)", out["systemMessage"])
        self.assertNotIn("hookSpecificOutput", out)

    def test_another_exit_names_itself(self):
        out = json.loads(self.run_hook(self.fake("store", 'echo "store locked" >&2; exit 2')).stdout)
        self.assertIn("could not be checked (store locked)", out["systemMessage"])

    def test_a_check_past_its_deadline_says_so(self):
        out = json.loads(self.run_hook(self.fake("slow", "sleep 20"), "--deadline", "0.3").stdout)
        self.assertIn("no answer in 0.3 s", out["systemMessage"])

    def test_a_missing_command_named_on_the_flag_says_so(self):
        r = self.run_hook(self.tmp / "absent")
        self.assertEqual(r.returncode, 0)
        self.assertIn("could not be checked", json.loads(r.stdout)["systemMessage"])


if __name__ == "__main__":
    unittest.main()
