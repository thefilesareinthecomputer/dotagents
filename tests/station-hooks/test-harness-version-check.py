#!/usr/bin/env python3
"""Tests for the harness_version_check.py SessionStart hook.
Target: the repo's hooks/claude-code/harness_version_check.py, staged as a station holds it (tests/hook_stage.py), by default; HOOK_UNDER_TEST points the run
at a station copy such as ~/.claude/hooks/harness_version_check.py (seeded per SPEC-CLAUDE-CODE.md §8).
Run: python3 tests/station-hooks/test-harness-version-check.py   (or via unittest discover)

Contract: exit 0 on every path; a failure is a systemMessage naming the hook. Runs harness-bench's `versions --quiet` at most once
per local date, decided by a stamp file written before the check, and prints a
systemMessage plus additionalContext only when that command reports something newer.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hook_stage import hook as stage_hook  # noqa: E402

TARGET = Path(os.environ.get("HOOK_UNDER_TEST") or stage_hook("harness_version_check.py"))

FAKE_BENCH = """import sys
from pathlib import Path
calls = Path(__file__).with_name("calls")
calls.write_text(calls.read_text() + "x" if calls.exists() else "x")
assert sys.argv[1:] == ["versions", "--quiet"], sys.argv
print(Path(__file__).with_name("reply").read_text(), end="")
"""


class TestHarnessVersionCheck(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="hvc-test-"))
        self.bench = self.tmp / "harness_bench.py"
        self.bench.write_text(FAKE_BENCH)
        (self.tmp / "reply").write_text("harness updates available: pi 1.1.0 -> 1.2.0. Re-run the egress audit.\n")
        self.stamp = self.tmp / "state" / "version-check.stamp"
        patch = mock.patch.dict(os.environ, {"XDG_STATE_HOME": str(self.tmp / "xdg")})
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def assert_reported(self, r, detail):
        self.assertEqual(r.returncode, 0, r.stderr)
        message = json.loads(r.stdout)["systemMessage"]
        self.assertIn("harness_version_check.py failed", message)
        self.assertIn(detail, message)
        self.assertIn('"hook": "harness_version_check.py"', (self.tmp / "xdg/agent-hooks/failures.log").read_text())

    def test_a_failing_bench_is_reported(self):
        failing = self.tmp / "failing_bench.py"
        failing.write_text("import sys\nprint('boom detail', file=sys.stderr)\nsys.exit(3)\n")
        self.assert_reported(self.run_hook(bench=failing), "exited 3 (boom detail)")

    def test_an_unwritable_stamp_is_reported(self):
        self.stamp.parent.mkdir()
        self.stamp.parent.chmod(0o500)
        self.addCleanup(self.stamp.parent.chmod, 0o700)
        if os.access(self.stamp.parent, os.W_OK):
            self.skipTest("running as a user that ignores file modes")
        self.assert_reported(self.run_hook(), "cannot write the stamp")

    def test_an_unreadable_stamp_is_reported(self):
        self.stamp.parent.mkdir()
        self.stamp.mkdir()              # a directory where the stamp file belongs
        self.assert_reported(self.run_hook(), "cannot read the stamp")

    def run_hook(self, today="2026-10-13", bench=None, project=None):
        env = dict(os.environ, HARNESS_VERSION_STAMP=str(self.stamp), HARNESS_VERSION_TODAY=today,
                   HARNESS_BENCH_SCRIPT=str(bench or self.bench), HARNESS_VERSION_REPO=str(self.tmp),
                   CLAUDE_PROJECT_DIR=str(project or self.tmp))
        return subprocess.run([sys.executable, str(TARGET)], input="{}", env=env, capture_output=True,
                              text=True, timeout=30)

    def calls(self):
        f = self.tmp / "calls"
        return len(f.read_text()) if f.exists() else 0

    def test_first_run_of_the_day_reports(self):
        r = self.run_hook()
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertIn("pi 1.1.0 -> 1.2.0", out["systemMessage"])
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "SessionStart")
        self.assertEqual(self.stamp.read_text().strip(), "2026-10-13")
        self.assertEqual(self.calls(), 1)

    def test_second_run_the_same_day_is_silent_and_checks_nothing(self):
        self.run_hook()
        r = self.run_hook()
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        self.assertEqual(self.calls(), 1)

    def test_next_day_checks_again(self):
        self.run_hook(today="2026-10-13")
        r = self.run_hook(today="2026-10-14")
        self.assertIn("1.2.0", r.stdout)
        self.assertEqual(self.calls(), 2)

    def test_nothing_newer_prints_nothing(self):
        (self.tmp / "reply").write_text("")
        r = self.run_hook()
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        self.assertEqual(self.calls(), 1)

    def test_missing_bench_is_reported_and_still_stamps(self):
        r = self.run_hook(bench=self.tmp / "nope.py")
        self.assert_reported(r, "nope.py is missing")
        self.assertEqual(self.stamp.read_text().strip(), "2026-10-13")

    def test_other_projects_are_silent_and_leave_the_stamp(self):
        other = self.tmp / "other-repo"
        other.mkdir()
        r = self.run_hook(project=other)
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        self.assertFalse(self.stamp.exists())
        self.assertEqual(self.calls(), 0)
        self.assertIn("1.2.0", self.run_hook().stdout)  # the bench repo still gets today's check

    def test_no_project_dir_is_silent(self):
        env = dict(os.environ, HARNESS_VERSION_STAMP=str(self.stamp), HARNESS_BENCH_SCRIPT=str(self.bench),
                   HARNESS_VERSION_REPO=str(self.tmp))
        env.pop("CLAUDE_PROJECT_DIR", None)
        r = subprocess.run([sys.executable, str(TARGET)], input="{}", env=env, capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        self.assertFalse(self.stamp.exists())

    def test_a_hung_check_is_killed_with_its_children(self):
        tag = f"hvc-grandchild-{os.getpid()}"
        slow = self.tmp / "slow_bench.py"
        slow.write_text("import subprocess, sys, time\n"
                        f"subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)', '{tag}'])\n"
                        "time.sleep(60)\n")
        env = dict(os.environ, HARNESS_VERSION_STAMP=str(self.stamp), HARNESS_BENCH_SCRIPT=str(slow),
                   HARNESS_VERSION_REPO=str(self.tmp), CLAUDE_PROJECT_DIR=str(self.tmp),
                   HARNESS_VERSION_TIMEOUT="1")
        r = subprocess.run([sys.executable, str(TARGET)], input="{}", env=env, capture_output=True, text=True,
                           timeout=30)
        self.assert_reported(r, "did not finish")
        left = subprocess.run(["pgrep", "-f", tag], capture_output=True, text=True).stdout.strip()
        self.assertEqual(left, "", "a grandchild outlived the hook's timeout")

    def test_control_characters_are_stripped(self):
        (self.tmp / "reply").write_text("harness updates available: x\x1b[31m 1 -> 2\x07\n")
        out = json.loads(self.run_hook().stdout)
        self.assertNotIn("\x1b", out["systemMessage"])
        self.assertNotIn("\x07", out["systemMessage"])


if __name__ == "__main__":
    unittest.main()
