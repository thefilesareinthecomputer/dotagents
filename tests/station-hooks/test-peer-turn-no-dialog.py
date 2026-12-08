#!/usr/bin/env python3
"""Tests for the peer_turn_no_dialog.py PreToolUse hook.
Target: the repo's hooks/claude-code/peer_turn_no_dialog.py, staged as a station holds it (tests/hook_stage.py), by default; HOOK_UNDER_TEST
points the run at a station copy such as ~/.claude/hooks/peer_turn_no_dialog.py.
Run: python3 tests/station-hooks/test-peer-turn-no-dialog.py   (or via unittest discover)

Contract: a dialog tool is denied when the turn was started by anything but the user (the
latest main-thread row with an origin is not `human`), and allowed otherwise. An error of the
hook's own (garbage input, no transcript path, a missing transcript, a transcript where no user
row reads) exits 2 and names the hook. A truncated last line is skipped; a corrupt row elsewhere
is named in a systemMessage and the turn is judged from the rows that read.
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

TARGET = Path(os.environ.get("HOOK_UNDER_TEST") or stage_hook("peer_turn_no_dialog.py"))
STATE = tempfile.TemporaryDirectory()          # the failure log goes here, never to the real state folder
ENV = dict(os.environ, XDG_STATE_HOME=STATE.name)


def row(content, origin: dict | None = None, sidechain: bool = False, meta: bool = False) -> str:
    r = {"type": "user", "isSidechain": sidechain, "message": {"role": "user", "content": content}}
    if origin is not None:
        r["origin"] = origin
    if meta:
        r["isMeta"] = True
    return json.dumps(r)


def human(text: str) -> str:
    return row(text, {"kind": "human"})


def peer(text: str = "hello") -> str:
    return row("Another Claude session sent a message:\n<cross-session-message from=\"uds:x\">\n"
               + text + "\n</cross-session-message>", {"kind": "peer", "name": "other"}, meta=True)


def task() -> str:
    return row("<task-notification>\n<task-id>b1</task-id>\n</task-notification>",
               {"kind": "task-notification"})


def tool_result() -> str:
    return row([{"type": "tool_result", "content": "ok"}])


def assistant(text: str = "ok") -> str:
    return json.dumps({"type": "assistant", "message": {"role": "assistant",
                                                        "content": [{"type": "text", "text": text}]}})


class DialogCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.transcript = Path(self.tmp.name) / "t.jsonl"

    def write(self, *lines: str) -> None:
        self.transcript.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def run_hook(self, payload: dict | None = None) -> tuple[int, dict | None]:
        payload = payload or {"hook_event_name": "PreToolUse", "tool_name": "AskUserQuestion",
                              "tool_input": {}, "transcript_path": str(self.transcript)}
        p = subprocess.run([sys.executable, str(TARGET)], input=json.dumps(payload),
                           capture_output=True, text=True, timeout=10, env=ENV)
        out = json.loads(p.stdout) if p.stdout.strip() else None
        return p.returncode, out

    def assertDenied(self) -> None:
        code, out = self.run_hook()
        self.assertEqual(code, 0)
        self.assertIsNotNone(out)
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")

    def assertAllowed(self) -> None:
        code, out = self.run_hook()
        self.assertEqual(code, 0)
        self.assertIsNone(out)

    def test_peer_started_turn_is_denied(self):
        self.write(human("earlier"), assistant(), peer(), assistant("reading"), tool_result())
        self.assertDenied()

    def test_task_notification_turn_is_denied(self):
        self.write(human("earlier"), assistant(), task(), tool_result())
        self.assertDenied()

    def test_human_turn_is_allowed(self):
        self.write(peer(), assistant(), human("pick one for me"), assistant(), tool_result())
        self.assertAllowed()

    def test_skill_load_and_interrupt_rows_do_not_change_the_origin(self):
        self.write(peer(), row("Base directory for this skill: /x", meta=True),
                   row([{"type": "text", "text": "[Request interrupted by user for tool use]"}]))
        self.assertDenied()

    def test_sidechain_rows_are_ignored(self):
        self.write(human("go"), assistant(), row("sub prompt", {"kind": "peer"}, sidechain=True))
        self.assertAllowed()

    def test_row_without_origin_judged_by_its_opening(self):
        self.write(human("go"), row("<task-notification>\n<task-id>x</task-id>"))
        self.assertDenied()

    def test_reason_names_the_cause_and_the_alternative(self):
        self.write(peer())
        _, out = self.run_hook()
        reason = out["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertIn("another session's message", reason)
        self.assertIn("SendMessage", reason)

    def test_lines_that_are_not_user_rows_are_skipped(self):
        self.write("not json", "{", peer())
        self.assertDenied()

    def test_another_event_and_a_transcript_with_no_origin_pass(self):
        self.assertEqual(self.run_hook({"hook_event_name": "PostToolUse"}), (0, None))
        self.write(assistant("no user row here"))
        self.assertAllowed()

    def raw(self, text, target=TARGET):
        return subprocess.run([sys.executable, str(target)], input=text, capture_output=True, text=True,
                              timeout=10, env=ENV)

    def assertBlocked(self, p, detail):
        """An error of the hook's own blocks the dialog and names the hook."""
        self.assertEqual((p.returncode, p.stdout), (2, ""), p.stderr)
        self.assertIn("blocked: peer_turn_no_dialog.py could not check this call", p.stderr)
        self.assertIn(detail, p.stderr)

    def test_garbage_input_blocks(self):
        self.assertBlocked(self.raw("garbage"), "JSONDecodeError")
        self.assertBlocked(self.raw(""), "JSONDecodeError")
        self.assertBlocked(self.raw("[]"), "stdin is not a JSON object")

    def test_a_missing_transcript_blocks(self):
        gone = {"hook_event_name": "PreToolUse", "tool_name": "AskUserQuestion",
                "transcript_path": str(Path(self.tmp.name) / "gone.jsonl")}
        self.assertBlocked(self.raw(json.dumps(gone)), "FileNotFoundError")

    def test_a_payload_with_no_transcript_path_blocks(self):
        self.assertBlocked(self.raw(json.dumps({"hook_event_name": "PreToolUse", "tool_name": "AskUserQuestion"})),
                           "names no transcript_path")

    CUT = '{"type": "user", "message": '

    def run_raw_hook(self):
        payload = {"hook_event_name": "PreToolUse", "tool_name": "AskUserQuestion",
                   "transcript_path": str(self.transcript)}
        return self.raw(json.dumps(payload))

    def test_a_truncated_last_line_is_skipped_silently(self):
        self.write(peer(), assistant(), self.CUT)          # a cut-off or in-progress write
        p = self.run_raw_hook()
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertNotIn("systemMessage", p.stdout)
        self.write(human("go"), assistant(), self.CUT)
        p = self.run_raw_hook()
        self.assertEqual((p.returncode, p.stdout), (0, ""))

    def test_a_truncated_only_line_allows_with_no_origin(self):
        self.write(self.CUT)
        p = self.run_raw_hook()
        self.assertEqual((p.returncode, p.stdout), (0, ""))

    def test_a_corrupt_row_elsewhere_is_judged_around_and_named(self):
        self.write(peer(), self.CUT, assistant())
        p = self.run_raw_hook()
        self.assertEqual(p.returncode, 0, p.stderr)
        out = json.loads(p.stdout)
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("peer_turn_no_dialog.py: the transcript has 1 unreadable row(s), first at line 2",
                      out["systemMessage"])
        self.write(human("go"), self.CUT, assistant())
        p = self.run_raw_hook()
        self.assertEqual(p.returncode, 0, p.stderr)
        out = json.loads(p.stdout)
        self.assertNotIn("hookSpecificOutput", out)
        self.assertIn("first at line 2", out["systemMessage"])

    def test_a_transcript_where_no_user_row_reads_blocks(self):
        self.write(self.CUT, assistant(), self.CUT)
        self.assertBlocked(self.run_raw_hook(), "no row that reads")

    def test_a_missing_failure_helper_still_blocks(self):
        alone = Path(self.tmp.name) / TARGET.name
        shutil.copy(TARGET, alone)
        p = self.raw("garbage", target=alone)
        self.assertEqual(p.returncode, 2)
        self.assertIn("blocked: peer_turn_no_dialog.py could not load _fail.py", p.stderr)

    def test_large_transcript_is_fast(self):
        import time
        lines = [human("x" * 200), assistant("y" * 200)] * 20000 + [peer()]
        self.write(*lines)
        start = time.monotonic()
        self.assertDenied()
        self.assertLess(time.monotonic() - start, 3.0)


if __name__ == "__main__":
    unittest.main()
