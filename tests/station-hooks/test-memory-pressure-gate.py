#!/usr/bin/env python3
"""Tests for the memory_pressure_gate.py hook.
Target: the repo's hooks/claude-code/memory_pressure_gate.py, staged as a station holds it (tests/hook_stage.py), by default; HOOK_UNDER_TEST points
the run at a station copy such as ~/.claude/hooks/memory_pressure_gate.py.
Run: python3 tests/station-hooks/test-memory-pressure-gate.py   (or via unittest discover)

Contract under test: a normal reading is silent; a UserPromptSubmit warn is
emitted once per episode and then stays silent while the same reason holds,
re-emits when the reason changes, and never suppresses critical; the
PreToolUse ask on a load-adding tool is unaffected by the warn record.
An error of the gate's own blocks a tool call or prompt and names the hook, and at SessionStart,
which cannot block, shows a systemMessage that names it.
"""

import importlib.util
import io
import json
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hook_stage import hook as stage_hook  # noqa: E402

HOOK = Path(os.environ.get("HOOK_UNDER_TEST") or stage_hook("memory_pressure_gate.py"))
STATE = tempfile.TemporaryDirectory()          # the failure log goes here, never to the real state folder


class GateCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="memgate-test-"))
        self.warn_file = self.tmp / "warned"
        self.ack_file = self.tmp / "ack"

    def tearDown(self):
        for p in self.tmp.iterdir():
            p.unlink()
        self.tmp.rmdir()

    def run_hook(self, event, level, free, swap=0, tool="", swap_ask=100000, seat=""):
        env = {**os.environ, "XDG_STATE_HOME": STATE.name,
               "MEMGATE_PRESSURE_LEVEL": str(level), "MEMGATE_FREE_PCT": str(free),
               "MEMGATE_SWAP_MB": str(swap), "MEMGATE_SWAP_ASK_MB": str(swap_ask),
               "MEMGATE_WARN_FILE": str(self.warn_file), "MEMGATE_ACK_FILE": str(self.ack_file)}
        env.pop("AGENTS_APP_SEAT", None)
        env.pop("BRAIN_SEAT", None)
        if seat:
            env["AGENTS_APP_SEAT"] = seat
        payload = {"hook_event_name": event}
        if tool:
            payload["tool_name"] = tool
        proc = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(payload),
                              capture_output=True, text=True, env=env, timeout=20)
        return proc.returncode, proc.stdout, proc.stderr

    def test_normal_reading_is_silent(self):
        code, out, err = self.run_hook("UserPromptSubmit", level=1, free=60)
        self.assertEqual((code, out, err), (0, "", ""))
        self.assertFalse(self.warn_file.exists())

    def test_prompt_warn_emits_once_per_episode(self):
        code, out, _ = self.run_hook("UserPromptSubmit", level=2, free=30)
        self.assertEqual(code, 0)
        self.assertIn("additionalContext", out)
        self.assertIn("Memory is tight", out)
        self.assertIn("30% free", out)
        self.assertTrue(self.warn_file.exists())
        code, out, err = self.run_hook("UserPromptSubmit", level=2, free=30)
        self.assertEqual((code, out, err), (0, "", ""))

    def test_prompt_warn_re_emits_when_the_reason_changes(self):
        self.run_hook("UserPromptSubmit", level=2, free=30)
        code, out, _ = self.run_hook("UserPromptSubmit", level=1, free=60, swap=200, swap_ask=100)
        self.assertEqual(code, 0)
        self.assertIn("additionalContext", out)

    def test_prompt_warn_stays_silent_however_long_the_episode_lasts(self):
        self.run_hook("UserPromptSubmit", level=2, free=30)
        old = 10 ** 9
        os.utime(self.warn_file, (old, old))
        code, out, err = self.run_hook("UserPromptSubmit", level=2, free=30)
        self.assertEqual((code, out, err), (0, "", ""))

    def test_a_normal_reading_clears_the_record_so_the_next_episode_warns(self):
        self.run_hook("UserPromptSubmit", level=2, free=30)
        self.assertTrue(self.warn_file.exists())
        # a reading just over the line flaps; it does not end the episode
        code, out, err = self.run_hook("UserPromptSubmit", level=1, free=38)
        self.assertEqual((code, out, err), (0, "", ""))
        self.assertTrue(self.warn_file.exists())
        code, out, err = self.run_hook("UserPromptSubmit", level=1, free=60)
        self.assertEqual((code, out, err), (0, "", ""))
        self.assertFalse(self.warn_file.exists())
        code, out, _ = self.run_hook("UserPromptSubmit", level=2, free=30)
        self.assertEqual(code, 0)
        self.assertIn("additionalContext", out)

    def test_a_swap_episode_warns_once_while_its_megabytes_change(self):
        outs = [self.run_hook("UserPromptSubmit", level=1, free=60, swap=mb, swap_ask=1000)[1]
                for mb in (1200, 1250, 1310)]
        self.assertIn("Memory is tight", outs[0])
        self.assertEqual(outs[1:], ["", ""])

    def test_an_old_record_ends_on_any_normal_reading(self):
        self.run_hook("UserPromptSubmit", level=2, free=30)
        old = 10 ** 9
        os.utime(self.warn_file, (old, old))
        # normal by the kernel but below the margin: a fresh record would survive this
        code, out, err = self.run_hook("UserPromptSubmit", level=1, free=44)
        self.assertEqual((code, out, err), (0, "", ""))
        self.assertFalse(self.warn_file.exists())
        code, out, _ = self.run_hook("UserPromptSubmit", level=2, free=30)
        self.assertIn("additionalContext", out)

    def test_a_file_that_is_not_a_warn_record_is_never_overwritten_or_deleted(self):
        self.warn_file.write_text("not a warn record\n")
        code, out, _ = self.run_hook("UserPromptSubmit", level=2, free=30)
        self.assertIn("additionalContext", out)
        self.run_hook("UserPromptSubmit", level=1, free=60)
        self.assertEqual(self.warn_file.read_text(), "not a warn record\n")

    def test_a_record_from_the_previous_version_is_replaced_not_repeated(self):
        self.warn_file.write_text("swap in use 1200 MB (warn)\n")
        outs = [self.run_hook("UserPromptSubmit", level=1, free=60, swap=mb, swap_ask=1000)[1]
                for mb in (1300, 1350)]
        self.assertIn("Memory is tight", outs[0])
        self.assertEqual(outs[1], "")

    def test_an_unreadable_record_does_not_crash_the_gate(self):
        self.warn_file.write_bytes(b"\xff\xfe\x00 binary")
        code, out, _ = self.run_hook("UserPromptSubmit", level=2, free=30)
        self.assertEqual(code, 0)
        self.assertIn("additionalContext", out)

    def test_a_record_dated_in_the_future_still_clears(self):
        self.run_hook("UserPromptSubmit", level=2, free=30)
        future = 4 * 10 ** 9
        os.utime(self.warn_file, (future, future))
        self.run_hook("UserPromptSubmit", level=1, free=60)
        self.assertFalse(self.warn_file.exists())

    def test_critical_is_never_suppressed_by_the_warn_record(self):
        self.run_hook("UserPromptSubmit", level=2, free=30)
        code, out, err = self.run_hook("UserPromptSubmit", level=4, free=5)
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("critically low", err)

    def test_tool_calls_at_warn_pass_silently(self):
        for tool in ("Bash", "Agent", "mcp__x__y"):
            self.assertEqual(self.run_hook("PreToolUse", level=2, free=30, tool=tool), (0, "", ""))
        self.assertEqual(self.run_hook("PreToolUse", level=1, free=60, swap=900, swap_ask=100, tool="Bash"),
                         (0, "", ""))

    def test_tool_calls_at_critical_are_denied_or_asked_once_acknowledged(self):
        code, out, _ = self.run_hook("PreToolUse", level=4, free=5, tool="Bash")
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "deny")
        self.ack_file.touch()
        code, out, _ = self.run_hook("PreToolUse", level=4, free=5, tool="Bash")
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "ask")
        self.assertEqual(self.run_hook("PreToolUse", level=4, free=5, tool="Read"), (0, "", ""))

    def test_a_seat_passes_at_warn_and_is_denied_with_the_prefix_at_critical(self):
        self.assertEqual(self.run_hook("PreToolUse", level=2, free=30, tool="Bash", seat="w"), (0, "", ""))
        self.ack_file.touch()   # a fresh ack eases the gate for a person, never for a headless seat
        code, out, _ = self.run_hook("PreToolUse", level=4, free=5, tool="Bash", seat="w")
        spec = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(spec["permissionDecision"], "deny")
        self.assertTrue(spec["permissionDecisionReason"].startswith("brain-gate: memory-pressure"))

    def test_a_seat_gets_no_heads_up_and_leaves_the_users_record(self):
        for event in ("SessionStart", "UserPromptSubmit"):
            self.assertEqual(self.run_hook(event, level=2, free=30, seat="w"), (0, "", ""))
        self.assertFalse(self.warn_file.exists())
        _, out, _ = self.run_hook("UserPromptSubmit", level=2, free=30)
        self.assertIn("Memory is tight", out)

    def test_one_heads_up_per_episode_across_session_start_and_prompts(self):
        code, out, _ = self.run_hook("SessionStart", level=2, free=30)
        self.assertIn("additionalContext", out)
        self.assertTrue(self.warn_file.exists())
        self.assertEqual(self.run_hook("UserPromptSubmit", level=2, free=30), (0, "", ""))
        self.assertEqual(self.run_hook("SessionStart", level=2, free=30), (0, "", ""))

    def test_the_heads_up_is_short_and_plain(self):
        _, out, _ = self.run_hook("UserPromptSubmit", level=2, free=30, swap=2560)
        payload = json.loads(out)
        model = payload["hookSpecificOutput"]["additionalContext"]
        self.assertLess(len(model), 220, model)
        self.assertLess(len(payload["systemMessage"]), 200, payload["systemMessage"])
        for jargon in ("level 2", "containment", "load-adding", "(warn)"):
            self.assertNotIn(jargon, model)


class ErrorPaths(unittest.TestCase):
    """A gate that cannot read its inputs blocks (or, at SessionStart, reports) and names itself."""

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("memory_pressure_gate_under_test", HOOK)
        cls.gate = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.gate)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_a_process_list_that_failed_is_said_not_left_out(self):
        sig = self.gate.Signals(level=4, free_pct=3, swap_mb=8192, mem_mb=16384)
        user, _ = self.gate.texts(sig, "critical", "level", None)
        self.assertIn("heaviest processes could not be listed (ps failed)", user)
        user, _ = self.gate.texts(sig, "critical", "level", [("worker", 2048)])
        self.assertIn("Heaviest: worker 2.0 GB.", user)

    def raw(self, text, hook=HOOK, **env):
        full = {**os.environ, "XDG_STATE_HOME": STATE.name, "MEMGATE_PRESSURE_LEVEL": "1",
                "MEMGATE_FREE_PCT": "60", "MEMGATE_SWAP_MB": "0",
                "MEMGATE_WARN_FILE": str(self.root / "warned"), "MEMGATE_ACK_FILE": str(self.root / "ack"), **env}
        return subprocess.run([sys.executable, str(hook)], input=text, capture_output=True, text=True,
                              env=full, timeout=20)

    def event(self, name):
        return json.dumps({"hook_event_name": name, "tool_name": "Bash"})

    def assertBlocked(self, p, detail):
        self.assertEqual((p.returncode, p.stdout), (2, ""), p.stderr)
        self.assertIn("blocked: memory_pressure_gate.py could not check this call", p.stderr)
        self.assertIn(detail, p.stderr)

    def test_garbage_input_blocks(self):
        self.assertBlocked(self.raw("not json"), "JSONDecodeError")
        self.assertBlocked(self.raw(""), "JSONDecodeError")
        self.assertBlocked(self.raw("[]"), "stdin is not a JSON object")

    def test_a_malformed_override_blocks_a_gated_call(self):
        self.assertBlocked(self.raw(self.event("PreToolUse"), MEMGATE_FREE_PCT="lots"),
                           "MEMGATE_FREE_PCT is not a whole number: 'lots'")

    def assertReported(self, p, detail):
        """The gate's own failure at a prompt or session start: shown to the user, never a stopped prompt."""
        self.assertEqual(p.returncode, 0, p.stderr)
        message = json.loads(p.stdout)["systemMessage"]
        self.assertIn("memory_pressure_gate.py failed and did not do its job", message)
        self.assertIn(detail, message)

    def test_a_malformed_override_at_a_prompt_or_session_start_is_reported_not_blocked(self):
        for event in ("SessionStart", "UserPromptSubmit"):
            with self.subTest(event=event):
                self.assertReported(self.raw(self.event(event), MEMGATE_FREE_PCT="lots"),
                                    "MEMGATE_FREE_PCT is not a whole number")

    def test_an_unreadable_warn_record_at_a_prompt_is_reported_not_blocked(self):
        (self.root / "warned").mkdir()          # a folder where the record belongs
        self.assertReported(self.raw(self.event("UserPromptSubmit"), MEMGATE_PRESSURE_LEVEL="2", MEMGATE_FREE_PCT="30"),
                            "IsADirectoryError")

    def test_a_sysctl_that_fails_or_prints_garbage_raises_and_a_missing_one_means_no_gate(self):
        env = {}
        patcher = mock.patch("platform.system", return_value="Darwin")     # the macOS path, whatever runs the test
        patcher.start()
        self.addCleanup(patcher.stop)

        def fails(keys):
            raise subprocess.CalledProcessError(1, "sysctl")

        with self.assertRaises(subprocess.CalledProcessError):
            self.gate.read_signals(env, run=fails)
        with self.assertRaises(ValueError):
            self.gate.read_signals(env, run=lambda keys: "x\ny\nz\nw\n")
        with self.assertRaises(IndexError):
            self.gate.read_signals(env, run=lambda keys: "1\n")

        def missing(keys):
            raise FileNotFoundError("sysctl")

        self.assertIsNone(self.gate.read_signals(env, run=missing))

    def in_process(self, payload, *, system="Darwin", sysctl=None):
        """The hook's __main__ path in this process, with platform and subprocess.run stubbed, so a real
        sysctl is never asked and a timeout can be forced."""
        env = {k: v for k, v in os.environ.items() if not k.startswith("MEMGATE_")}
        env.update(XDG_STATE_HOME=STATE.name, MEMGATE_WARN_FILE=str(self.root / "warned"),
                   MEMGATE_ACK_FILE=str(self.root / "ack"))
        run = mock.Mock(side_effect=sysctl)
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, env, clear=True), mock.patch("platform.system", return_value=system), \
                mock.patch("subprocess.run", run), mock.patch.object(sys, "stdin", io.StringIO(json.dumps(payload))), \
                mock.patch.object(sys, "stdout", out), mock.patch.object(sys, "stderr", err), \
                self.assertRaises(SystemExit) as raised:
            runpy.run_path(str(HOOK), run_name="__main__")
        return raised.exception.code, out.getvalue(), err.getvalue(), run

    def test_a_host_that_is_not_macos_has_no_gate_and_never_asks_sysctl(self):
        for event in ("UserPromptSubmit", "SessionStart", "PreToolUse"):
            with self.subTest(event=event):
                code, out, err, run = self.in_process({"hook_event_name": event, "tool_name": "Bash"}, system="Linux",
                                                      sysctl=subprocess.CalledProcessError(1, "sysctl"))
                self.assertEqual((code, out, err), (0, "", ""))
                run.assert_not_called()

    def test_read_signals_returns_none_off_macos(self):
        with mock.patch("platform.system", return_value="Linux"):
            self.assertIsNone(self.gate.read_signals({}, run=lambda keys: self.fail("sysctl was asked")))

    def test_a_sysctl_timeout_at_a_prompt_or_session_start_is_reported_not_blocked(self):
        for event in ("UserPromptSubmit", "SessionStart"):
            with self.subTest(event=event):
                code, out, err, _ = self.in_process({"hook_event_name": event},
                                                    sysctl=subprocess.TimeoutExpired("sysctl", 1))
                self.assertEqual((code, err), (0, ""))
                message = json.loads(out)["systemMessage"]
                self.assertIn("memory_pressure_gate.py failed and did not do its job", message)
                self.assertIn("TimeoutExpired", message)

    def test_a_sysctl_timeout_at_a_gated_tool_blocks(self):
        code, out, err, _ = self.in_process({"hook_event_name": "PreToolUse", "tool_name": "Bash"},
                                            sysctl=subprocess.TimeoutExpired("sysctl", 1))
        self.assertEqual((code, out), (2, ""))
        self.assertIn("blocked: memory_pressure_gate.py could not check this call", err)
        self.assertIn("TimeoutExpired", err)

    def test_an_ungated_tool_never_asks_sysctl(self):
        code, out, err, run = self.in_process({"hook_event_name": "PreToolUse", "tool_name": "Read"},
                                              sysctl=subprocess.TimeoutExpired("sysctl", 1))
        self.assertEqual((code, out, err), (0, "", ""))
        run.assert_not_called()

    def test_a_missing_failure_helper_still_blocks(self):
        alone = self.root / HOOK.name
        shutil.copy(HOOK, alone)
        p = self.raw("not json", hook=alone)
        self.assertEqual(p.returncode, 2)
        self.assertIn("blocked: memory_pressure_gate.py could not load _fail.py", p.stderr)


if __name__ == "__main__":
    unittest.main()
