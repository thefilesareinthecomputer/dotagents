#!/usr/bin/env python3
"""Tests for hooks/_fail.py: a guard's failure blocks, a reporting hook's failure is shown, every
failure is logged, and unread() hands back each logged failure once without ever raising."""
from __future__ import annotations

import importlib.util
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

HOOKS = Path(__file__).resolve().parents[1] / "hooks"
RTL = chr(0x202E)


class FailHelper(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        old = os.environ.get("XDG_STATE_HOME")
        os.environ["XDG_STATE_HOME"] = self.tmp.name
        self.addCleanup(lambda: os.environ.__setitem__("XDG_STATE_HOME", old) if old is not None
                        else os.environ.pop("XDG_STATE_HOME", None))
        spec = importlib.util.spec_from_file_location("_fail_under_test", HOOKS / "_fail.py")
        self.fail_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.fail_mod)    # LOG is read from XDG_STATE_HOME at load

    def call(self, fn, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err), self.assertRaises(SystemExit) as ended:
            fn(*args)
        return ended.exception.code, out.getvalue(), err.getvalue()

    def test_block_exits_2_names_the_hook_and_logs(self):
        code, out, err = self.call(self.fail_mod.block, "x_guard.py", ValueError("bad input"))
        self.assertEqual((code, out), (2, ""))
        self.assertIn("blocked: x_guard.py could not check this call (ValueError: bad input)", err)
        entry = json.loads(self.fail_mod.LOG.read_text().splitlines()[-1])
        self.assertEqual((entry["hook"], entry["kind"]), ("x_guard.py", "blocked"))

    def test_report_exits_0_with_a_visible_message_and_logs(self):
        code, out, _ = self.call(self.fail_mod.report, "x_notice.py", OSError("gone"))
        self.assertEqual(code, 0)
        self.assertIn("x_notice.py failed and did not do its job (OSError: gone)", json.loads(out)["systemMessage"])
        self.assertEqual(json.loads(self.fail_mod.LOG.read_text())["kind"], "failed")

    def test_control_characters_never_reach_the_message(self):
        _, out, _ = self.call(self.fail_mod.report, "x.py", ValueError("a\x1b[31mred" + RTL + "b"))
        message = json.loads(out)["systemMessage"]
        self.assertNotIn("\x1b", message)
        self.assertNotIn(RTL, message)

    def test_unread_returns_each_entry_once(self):
        self.call(self.fail_mod.report, "a.py", "one")
        self.call(self.fail_mod.report, "b.py", "two")
        self.assertEqual([e["hook"] for e in self.fail_mod.unread()], ["a.py", "b.py"])
        self.assertEqual(self.fail_mod.unread(), [])

    def test_a_truncated_log_is_read_from_its_start(self):
        self.call(self.fail_mod.report, "a.py", "one")
        self.call(self.fail_mod.report, "b.py", "two")
        self.fail_mod.unread()
        self.fail_mod.LOG.write_text(json.dumps({"hook": "c.py", "kind": "failed", "what": "three"}) + "\n")
        self.assertEqual([e["hook"] for e in self.fail_mod.unread()], ["c.py"])

    def test_an_unreadable_log_comes_back_as_an_entry_not_an_exception(self):
        self.call(self.fail_mod.report, "a.py", "one")
        self.fail_mod.LOG.chmod(0)
        self.addCleanup(self.fail_mod.LOG.chmod, 0o600)
        entries = self.fail_mod.unread()
        self.assertEqual(entries[0]["kind"], "unreadable")
        self.assertIn("cannot be read", entries[0]["what"])

    def test_a_marker_that_cannot_be_written_is_said(self):
        self.call(self.fail_mod.report, "a.py", "one")
        self.fail_mod.SEEN.mkdir()                 # a folder where the marker file should be
        entries = self.fail_mod.unread()
        self.assertTrue(any(e["kind"] in ("unreadable", "unwritable") for e in entries), entries)

    def test_lines_that_are_not_objects_come_back_as_unreadable_entries(self):
        self.fail_mod.LOG.parent.mkdir(parents=True, exist_ok=True)
        self.fail_mod.LOG.write_text('1\n{"hook": "a.py", "kind": "failed", "what": "x"}\n{cut\n')
        self.fail_mod.SEEN.write_text("-4")
        kinds = [e["kind"] for e in self.fail_mod.unread()]
        self.assertEqual(kinds, ["unreadable", "failed", "unreadable"])

    def test_no_log_means_no_entries(self):
        self.assertEqual(self.fail_mod.unread(), [])


if __name__ == "__main__":
    unittest.main()
