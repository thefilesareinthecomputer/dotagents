#!/usr/bin/env python3
"""A test probe session (CLAUDE_HOOKS_PROBE=1, set by skill-authoring's trigger_eval.py) has no person
reading it: the session-start and prompt notice hooks print nothing and touch no state, so a probe can
neither skew the measurement with injected text nor use up a notice meant for the user's real session.
Guards are not in this list: they run in every session, probes included.
Run: python3 tests/station-hooks/test-probe-skip.py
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

NOTICE_HOOKS = ["daily_scan_check.py", "reaper.py", "claude_mem_health.py", "ollama_exposure_check.py",
                "harness_version_check.py", "plugin_update_check.py", "seed_drift_check.py", "agent-mail-check.sh"]


class ProbeSkip(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.state = Path(cls.tmp.name) / "state"
        cls.env = dict(os.environ, XDG_STATE_HOME=str(cls.state), CLAUDE_HOOKS_PROBE="1")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_every_notice_hook_is_silent_and_writes_nothing_in_a_probe(self):
        for name in NOTICE_HOOKS:
            with self.subTest(hook=name):
                path = stage_hook(name)
                runner = "bash" if name.endswith(".sh") else sys.executable
                for event in ({"hook_event_name": "SessionStart", "source": "startup"},
                              {"hook_event_name": "UserPromptSubmit", "prompt": "hi"}):
                    p = subprocess.run([runner, str(path)], input=json.dumps(dict(event, session_id="p1")),
                                       capture_output=True, text=True, env=self.env, timeout=30)
                    self.assertEqual((p.returncode, p.stdout.strip(), p.stderr.strip()), (0, "", ""))
                self.assertFalse(self.state.exists(), f"{name} wrote state in a probe")


if __name__ == "__main__":
    unittest.main()
