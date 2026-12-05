#!/usr/bin/env python3
"""Tests for the daily_scan_check.py SessionStart hook.
Target: the repo's hooks/claude-code/daily_scan_check.py, staged as a station holds it (tests/hook_stage.py), by
default; HOOK_UNDER_TEST points the run at a station copy such as ~/.claude/hooks/daily_scan_check.py.
Run: python3 tests/station-hooks/test-daily-scan-check.py   (or via unittest discover)

Contract: exit 0 on every path. Asks `local-security signatures scan --check` (a fake here, named with --bin):
silent when today's scan ran; a systemMessage plus additionalContext offering the scan when it has not; a
systemMessage naming the failure when the check itself could not run, so a failed check never reads as a scan.
"""

import json
import os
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

    def run_hook(self, binary, *extra):
        return subprocess.run([sys.executable, str(TARGET), "--bin", str(binary), *extra], input="{}",
                              capture_output=True, text=True, timeout=30)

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
