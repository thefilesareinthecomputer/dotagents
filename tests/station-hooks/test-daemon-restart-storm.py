#!/usr/bin/env python3
"""Tests for the daemon_restart_storm.py SessionStart and UserPromptSubmit hook.
Target: the repo's hooks/claude-code/daemon_restart_storm.py, staged as a station holds it (tests/hook_stage.py), by
default; HOOK_UNDER_TEST points the run at a station copy.
Run: python3 tests/station-hooks/test-daemon-restart-storm.py   (or via unittest discover)

Contract: counts daemon starts in the newest worker logs inside a window. Over the threshold, SessionStart gets a
systemMessage plus additionalContext and UserPromptSubmit is blocked (exit 2) until the ack file is touched. A missing
log folder, or a count under the threshold, is silent. A failure of the check itself (input that is not JSON, an
unreadable log, a bad override) never blocks: a systemMessage naming the hook, and a log entry.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hook_stage import hook as stage_hook  # noqa: E402

TARGET = Path(os.environ.get("HOOK_UNDER_TEST") or stage_hook("daemon_restart_storm.py"))
SESSION = {"hook_event_name": "SessionStart"}
PROMPT = {"hook_event_name": "UserPromptSubmit"}


class TestDaemonRestartStorm(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="drs-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.logs = self.tmp / "logs"
        self.logs.mkdir()
        self.ack = self.tmp / "ack"

    def storm(self, starts):
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        (self.logs / "claude-mem-test.log").write_text(
            "".join(f"[{stamp}] [INFO ] Worker started pid={n}\n" for n in range(starts)))

    def run_hook(self, payload=SESSION, stdin=None, **env):
        e = dict(os.environ, DAEMON_STORM_LOG_DIR=str(self.logs), DAEMON_STORM_ACK_FILE=str(self.ack),
                 XDG_STATE_HOME=str(self.tmp / "xdg"))
        e.update(env)
        return subprocess.run([sys.executable, str(TARGET)], input=stdin if stdin is not None else json.dumps(payload),
                              env=e, capture_output=True, text=True, timeout=30)

    def assert_reported(self, r, detail):
        self.assertEqual(r.returncode, 0, r.stderr)
        message = json.loads(r.stdout)["systemMessage"]
        self.assertIn("daemon_restart_storm.py failed", message)
        self.assertIn(detail, message)
        self.assertIn('"hook": "daemon_restart_storm.py"', (self.tmp / "xdg/agent-hooks/failures.log").read_text())

    def test_a_quiet_log_is_silent(self):
        self.storm(2)
        r = self.run_hook()
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))

    def test_a_missing_log_folder_is_silent(self):
        r = self.run_hook(DAEMON_STORM_LOG_DIR=str(self.tmp / "absent"))
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))

    def test_a_storm_at_session_start_reports_to_user_and_model(self):
        self.storm(6)
        r = self.run_hook()
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertIn("6 worker starts", out["systemMessage"])
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "SessionStart")

    def test_a_storm_blocks_a_prompt_until_acknowledged(self):
        self.storm(6)
        r = self.run_hook(PROMPT)
        self.assertEqual(r.returncode, 2)
        self.assertIn("6 worker starts", r.stderr)
        self.ack.touch()
        self.assertEqual(self.run_hook(PROMPT).returncode, 0)

    def test_input_that_is_not_json_is_reported(self):
        self.assert_reported(self.run_hook(stdin="not json"), "hook input is not JSON")

    def test_a_log_that_cannot_be_read_is_reported_not_counted_as_quiet(self):
        self.storm(6)
        log = self.logs / "claude-mem-test.log"
        log.chmod(0)
        self.addCleanup(log.chmod, 0o600)
        if os.access(log, os.R_OK):
            self.skipTest("running as a user that ignores file modes")
        self.assert_reported(self.run_hook(PROMPT), "PermissionError")

    def test_a_log_folder_that_is_a_file_is_reported(self):
        notdir = self.tmp / "notdir"
        notdir.write_text("not a folder")
        self.assert_reported(self.run_hook(DAEMON_STORM_LOG_DIR=str(notdir)), "is not a folder")

    def test_a_bad_override_is_reported(self):
        self.assert_reported(self.run_hook(DAEMON_STORM_THRESHOLD="many"),
                             "DAEMON_STORM_THRESHOLD must be a whole number")


if __name__ == "__main__":
    unittest.main()
