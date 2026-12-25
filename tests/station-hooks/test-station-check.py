#!/usr/bin/env python3
"""station_check.py end to end: the hook runs beside stand-in checks (each a small script with a
check's name), so the merge is tested without touching the station. Silent when no check has
anything to say; one merged message when some do; a crashing, missing or garbled check is named,
never dropped.
Target: the repo's hooks/station_check.py, copied beside stand-ins in a throwaway folder.
Run: python3 tests/station-hooks/test-station-check.py"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "hooks" / "station_check.py"
sys.path.insert(0, str(REPO / "hooks"))
import station_check  # noqa: E402

QUIET_PY = "import sys; sys.stdin.read()\n"
QUIET_SH = "cat >/dev/null\n"


class StationCheck(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        shutil.copy(SRC, self.dir / SRC.name)
        shutil.copy(REPO / "hooks" / "_fail.py", self.dir / "_fail.py")
        for name in station_check.CHECKS:
            self.stub(name, QUIET_SH if name.endswith(".sh") else QUIET_PY)
        self.env = {**os.environ, "XDG_STATE_HOME": str(self.dir / "state")}

    def stub(self, name, body):
        (self.dir / name).write_text(body)

    def run_hook(self):
        payload = json.dumps({"hook_event_name": "SessionStart", "source": "startup", "session_id": "s1"})
        r = subprocess.run([sys.executable, str(self.dir / SRC.name)], input=payload, capture_output=True,
                           text=True, env=self.env, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout) if r.stdout.strip() else None

    def test_every_check_quiet_means_no_output(self):
        self.assertIsNone(self.run_hook())

    def test_notes_are_merged_into_one_message_each_way(self):
        self.stub("reaper.py", 'import json,sys; sys.stdin.read(); print(json.dumps({"systemMessage": "2 orphans"}))\n')
        self.stub("agent-mail-check.sh", "cat >/dev/null; echo '{\"systemMessage\": \"1 message waiting\"}'\n")
        self.stub("ollama_exposure_check.py", 'import json,sys; sys.stdin.read(); print(json.dumps({"hookSpecificOutput": '
                                               '{"hookEventName": "SessionStart", "additionalContext": "port open"}}))\n')
        out = self.run_hook()
        self.assertEqual(sorted(out["systemMessage"].split("\n\n")), ["1 message waiting", "2 orphans"])
        self.assertEqual(out["hookSpecificOutput"], {"hookEventName": "SessionStart", "additionalContext": "port open"})

    def test_a_broken_check_is_named_not_dropped(self):
        self.stub("seed_drift_check.py", "import sys; sys.stdin.read(); sys.exit(3)\n")
        self.stub("plugin_update_check.py", "import sys; sys.stdin.read(); print('not json')\n")
        (self.dir / "reaper.py").unlink()
        msg = self.run_hook()["systemMessage"]
        self.assertIn("station check seed_drift_check.py did not run cleanly: exited 3", msg)
        self.assertIn("station check plugin_update_check.py did not run cleanly: printed text that is not JSON", msg)
        self.assertIn("station check reaper.py did not run cleanly: exited 2", msg)

    def test_the_retired_daily_scan_check_is_not_run(self):
        # local-security schedules its own scans; hooks-archive/RETIRED.md has the entry
        self.assertNotIn("daily_scan_check.py", station_check.CHECKS)
        self.assertFalse((REPO / "hooks" / "daily_scan_check.py").exists())

    def test_checks_run_in_parallel(self):
        for name in ("reaper.py", "seed_drift_check.py", "ollama_exposure_check.py"):
            self.stub(name, "import sys, time; sys.stdin.read(); time.sleep(1)\n")
        start = time.monotonic()
        self.assertIsNone(self.run_hook())
        self.assertLess(time.monotonic() - start, 2.5)


if __name__ == "__main__":
    unittest.main()
