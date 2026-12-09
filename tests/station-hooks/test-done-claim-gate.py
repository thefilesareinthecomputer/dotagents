#!/usr/bin/env python3
"""Tests for the done_claim_gate.py Stop and SubagentStop hook.
Target: the repo's hooks/claude-code/done_claim_gate.py, staged as a station holds it (tests/hook_stage.py), by default;
HOOK_UNDER_TEST points the run at a station copy such as ~/.claude/hooks/done_claim_gate.py.
Run: python3 tests/station-hooks/test-done-claim-gate.py   (also under /usr/bin/python3)

Contract: a reply that claims completion (done, completed, passed, ...) while a session job failed or is
still running, and that does not state each such job's result, is blocked with exit 2 and a reason
naming each job. A job's failure stated in any later reply clears it. With stop_hook_active the reply
goes out and a systemMessage names the jobs. An error of the hook's own blocks once, then reports.
The notice rows copy the harness's real <task-notification> format; their content is invented.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hook_stage import hook as stage_hook  # noqa: E402

TARGET = Path(os.environ.get("HOOK_UNDER_TEST") or stage_hook("done_claim_gate.py"))
STATE = tempfile.TemporaryDirectory()
ENV = dict(os.environ, XDG_STATE_HOME=STATE.name)
DECISIONS = Path(STATE.name) / "agent-hooks" / "done-claim-gate.log"


def notice(desc: str, status: str, code: int | None, sidechain: bool = False) -> str:
    tail = f"failed with exit code {code}" if status == "failed" and code is not None else \
        f"completed (exit code {code})" if code is not None else "failed: the agent stopped"
    text = (f"<task-notification>\n<task-id>b{abs(hash(desc)) % 10000}</task-id>\n<tool-use-id>toolu_x</tool-use-id>\n"
            f"<output-file>/tmp/example/tasks/x.output</output-file>\n<status>{status}</status>\n"
            f"<summary>Background command \"{desc}\" {tail}</summary>\n</task-notification>")
    return json.dumps({"type": "user", "isSidechain": sidechain, "origin": {"kind": "task-notification"},
                       "message": {"role": "user", "content": text}})


def queued(desc: str, code: int) -> str:
    """The same notice delivered mid-turn: an attachment row (queued_command) with the text in prompt."""
    text = json.loads(notice(desc, "failed", code))["message"]["content"]
    return json.dumps({"type": "attachment", "isSidechain": False,
                       "attachment": {"type": "queued_command", "prompt": text,
                                      "origin": {"kind": "task-notification", "producer": "session-task"}}})


def said(text: str, sidechain: bool = False) -> str:
    return json.dumps({"type": "assistant", "isSidechain": sidechain,
                       "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}})


def human(text: str) -> str:
    return json.dumps({"type": "user", "origin": {"kind": "human"}, "message": {"role": "user", "content": text}})


def launch(ident: str) -> str:
    """The tool result that names a background job's id: what marks a job as launched in this transcript."""
    return json.dumps({"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "content": f"Command running in background with ID: {ident}."}]}})


def running(ident: str, desc: str) -> list:
    return [{"id": ident, "type": "local_bash", "status": "running", "description": desc}]


class Gate(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.transcript = Path(tmp.name) / "t.jsonl"
        self.transcript.write_text("", encoding="utf-8")

    def write(self, *lines: str) -> None:
        self.transcript.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def run_hook(self, reply: str, *, event: str = "Stop", tasks: object = None, active: bool = False,
                 raw: str | None = None, **extra) -> subprocess.CompletedProcess:
        payload = {"hook_event_name": event, "last_assistant_message": reply, "stop_hook_active": active,
                   "background_tasks": tasks if tasks is not None else [], **extra}
        if event == "Stop":
            payload.setdefault("transcript_path", str(self.transcript))
        return subprocess.run([sys.executable, str(TARGET)], input=raw if raw is not None else json.dumps(payload),
                              capture_output=True, text=True, timeout=10, env=ENV)

    def blocked(self, p: subprocess.CompletedProcess, *needles: str) -> None:
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIn("done_claim_gate.py", p.stderr)
        for n in needles:
            self.assertIn(n, p.stderr)

    def passed(self, p: subprocess.CompletedProcess) -> None:
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stderr, "")

    # A-1 and A-2
    def test_failed_job_then_completed_claim_blocks(self) -> None:
        self.write(human("run the scan"), said("Started."), notice("Run the day's scan", "failed", 4))
        self.blocked(self.run_hook("The scan completed."), "Run the day's scan", "exit code 4")

    def test_notice_delivered_mid_turn_blocks(self) -> None:
        self.write(said("Starting the probe."), queued("Probe job", 3))
        p = self.run_hook("The probe job is done.")
        self.blocked(p, "Probe job", "exit code 3")
        self.assertEqual(p.stderr.count("Probe job"), 1)

    def test_same_notice_in_two_rows_is_one_job(self) -> None:
        self.write(queued("Probe job", 3), notice("Probe job", "failed", 3))
        self.assertEqual(self.run_hook("Done.").stderr.count("Probe job"), 1)

    def test_same_reply_stating_the_exit_passes(self) -> None:
        self.write(notice("Run the day's scan", "failed", 4))
        self.passed(self.run_hook("The scan completed its folders but ended with exit 4; 5,000 files were skipped."))
        self.passed(self.run_hook("Done: the scan exited with code 4."))

    # A-3
    def test_in_flight_job_blocks_a_done_claim_until_named(self) -> None:
        tasks = running("b9", "Full test suite")
        self.write(launch("b9"))
        self.blocked(self.run_hook("All done.", tasks=tasks), "Full test suite", "still running")
        self.passed(self.run_hook("Step one is done; the full suite is still running.", tasks=tasks))

    # A-4
    def test_no_jobs_any_reply_passes(self) -> None:
        self.write(human("hi"), said("hello"))
        self.passed(self.run_hook("Everything is done and verified."))

    # A-5
    def test_failure_acknowledged_earlier_does_not_block_later(self) -> None:
        self.write(notice("Rerun the suite", "failed", 1), said("The suite failed with exit code 1; fixing it."),
                   human("ok"))
        self.passed(self.run_hook("Fixed, and the rerun passed."))

    def test_acknowledgement_of_one_code_does_not_clear_another(self) -> None:
        self.write(notice("Scan A", "failed", 4), notice("Scan B", "failed", 5), said("Scan A ended with exit 4."))
        p = self.run_hook("Both are done.")
        self.blocked(p, "Scan B", "exit code 5")
        self.assertNotIn("Scan A", p.stderr)

    # A-6
    def test_stop_hook_active_never_blocks_and_tells_the_user(self) -> None:
        self.write(notice("Run the day's scan", "failed", 4))
        p = self.run_hook("The scan completed.", active=True)
        self.assertEqual(p.returncode, 0)
        self.assertIn("exit code 4", json.loads(p.stdout)["systemMessage"])

    def test_own_error_blocks_once_then_reports(self) -> None:
        p = self.run_hook("done", tasks="not a list")
        self.blocked(p, "could not check")
        p = self.run_hook("done", tasks="not a list", active=True)
        self.assertEqual(p.returncode, 0)
        self.assertIn("did not run", json.loads(p.stdout)["systemMessage"])

    def test_unreadable_input_reports_visibly(self) -> None:
        p = self.run_hook("", raw="not json")
        self.assertEqual(p.returncode, 0)
        self.assertIn("done_claim_gate.py failed", json.loads(p.stdout)["systemMessage"])

    def test_missing_transcript_is_an_error_not_a_pass(self) -> None:
        self.blocked(self.run_hook("done", transcript_path=str(self.transcript) + ".gone"), "could not check")

    # A-7b
    def test_subagent_reads_its_own_transcript(self) -> None:
        self.write(notice("Subagent build", "failed", 3, sidechain=True))
        p = self.run_hook("Build finished.", event="SubagentStop", agent_transcript_path=str(self.transcript))
        self.blocked(p, "Subagent build", "exit code 3")

    def test_subagent_ignores_the_session_job_list(self) -> None:
        # Seen live: a subagent's payload lists the whole session's jobs, the subagent itself included.
        tasks = [{"id": "a1", "type": "local_agent", "status": "running", "description": "Security review"}]
        self.write(said("Reading the files."))
        self.passed(self.run_hook("Review complete; findings verified.", event="SubagentStop", tasks=tasks,
                                  agent_transcript_path=str(self.transcript)))

    def test_subagent_with_no_transcript_on_disk_passes_and_is_logged(self) -> None:
        # Seen live: agent_transcript_path named a file that did not exist.
        p = self.run_hook("Done.", event="SubagentStop", agent_transcript_path=str(self.transcript) + ".gone",
                          agent_type="reader")
        self.passed(p)
        last = json.loads(DECISIONS.read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual((last["event"], last["decision"], last["agent_type"]),
                         ("SubagentStop", "no-agent-transcript", "reader"))

    def test_exit_code_in_the_description_is_not_the_result(self) -> None:
        self.write(notice("Check usage error gives exit code 2", "completed", 0))
        self.passed(self.run_hook("Done, all checks passed."))

    def test_an_earlier_running_statement_does_not_clear_a_later_claim(self) -> None:
        # The gap this closes: "started the suite" in one reply, then "all passed" while it still runs.
        tasks = running("srv1", "Full suite")
        self.write(launch("srv1"), said("The full suite is running in the background."), human("and the config?"))
        self.blocked(self.run_hook("Yes, the config is ready.", tasks=tasks), "Full suite", "still running")
        self.passed(self.run_hook("The config is ready; the full suite is still running.", tasks=tasks))

    def test_background_wording_names_an_in_flight_job(self) -> None:
        tasks = running("b9", "Suite")
        self.write(launch("b9"))
        self.passed(self.run_hook("Started the suite in the background; I'll report when it is done.", tasks=tasks))
        self.blocked(self.run_hook("All done.", tasks=tasks), "Suite")

    def test_job_launched_by_a_subagent_does_not_block_the_main_reply(self) -> None:
        # Seen live: the main session's list holds a job a subagent launched; its id is in no main row.
        self.write(human("review it"), said("Reviewer spawned."))
        tasks = running("sub7", "Subagent's test run")
        p = self.run_hook("The review is done.", tasks=tasks)
        self.passed(p)
        last = json.loads(DECISIONS.read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual((last["decision"], last["jobs"][0]["id"]), ("skip-launched-elsewhere", "sub7"))
        # No other check reads that job, so the user is told the claim went out over it.
        message = json.loads(p.stdout)["systemMessage"]
        self.assertIn('"Subagent\'s test run" is still running', message)
        self.assertIn("was not held for it", message)
        for quiet in ("The review is done; the subagent's test run is still running.", "Reading the report next."):
            with self.subTest(reply=quiet):
                p = self.run_hook(quiet, tasks=tasks)
                self.passed(p)
                self.assertEqual(p.stdout, "")

    def test_running_job_with_no_id_counts_as_this_sessions(self) -> None:
        tasks = [{"type": "local_bash", "status": "running", "description": "Unnamed job"}]
        self.blocked(self.run_hook("Done.", tasks=tasks), "Unnamed job")

    def test_every_claim_word_blocks_over_a_failed_job(self) -> None:
        self.write(notice("Seed the hooks", "failed", 1))
        for reply in ("The hooks are seeded.", "It works now.", "The fix is live.", "Implemented as specified.",
                      "Built and shipped.", "Merged.", "The suite passes.", "The run succeeded."):
            with self.subTest(reply=reply):
                self.blocked(self.run_hook(reply), "Seed the hooks", "exit code 1")
        self.passed(self.run_hook("Still looking at why the seed step stopped."))

    def test_main_session_ignores_sidechain_rows(self) -> None:
        self.write(notice("Subagent build", "failed", 3, sidechain=True))
        self.passed(self.run_hook("Finished."))

    # Edges
    def test_successful_job_and_watchers_are_not_open(self) -> None:
        self.write(notice("Lint", "completed", 0))
        tasks = [{"id": "m1", "type": "monitor_mcp", "status": "running", "description": "watch CI"}]
        self.passed(self.run_hook("Done.", tasks=tasks))

    def test_failure_without_a_code_needs_the_word_failed(self) -> None:
        self.write(notice("Reviewer agent", "failed", None))
        self.blocked(self.run_hook("Review complete."), '"Reviewer agent" failed')
        self.passed(self.run_hook("The reviewer agent failed, so the review is not complete."))

    def test_claim_words_inside_code_do_not_count(self) -> None:
        self.write(notice("Scan", "failed", 4))
        self.passed(self.run_hook("Next I will run `scan --mode complete`:\n```\nstatus: done\n```"))

    def test_corrupt_middle_row_is_reported(self) -> None:
        self.write(human("x"), '{"type": "user", "content": "<task-notification> cut', said("ok"))
        p = self.run_hook("Done.")
        self.assertEqual(p.returncode, 0)
        self.assertIn("unreadable", json.loads(p.stdout)["systemMessage"])

    def test_decisions_are_logged_without_reply_text(self) -> None:
        self.write(notice("Secret-free job", "failed", 7))
        self.run_hook("Completed the private thing.")
        rows = [json.loads(line) for line in DECISIONS.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(rows[-1]["decision"], "block")
        self.assertNotIn("private thing", DECISIONS.read_text(encoding="utf-8"))

    def test_decision_log_is_cut_when_it_grows_past_its_limit(self) -> None:
        DECISIONS.write_text(("x" * 199 + "\n") * 6000, encoding="utf-8")       # 1.2 MB, over the 1 MiB limit
        self.addCleanup(DECISIONS.write_text, "", encoding="utf-8")
        self.write(notice("Any job", "failed", 7))
        self.run_hook("Completed.")
        lines = DECISIONS.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 2001)
        self.assertEqual(json.loads(lines[-1])["decision"], "block")

    # A-8
    def test_large_transcript_is_fast(self) -> None:
        filler = said("x" * 2000)
        self.write(*([filler] * 3000), notice("Scan", "failed", 4), *([filler] * 3000))
        best = 9.0
        for _ in range(3):                      # best of three, so a busy machine cannot fail it
            start = time.monotonic()
            self.blocked(self.run_hook("Done."), "exit code 4")
            best = min(best, time.monotonic() - start)
        self.assertLess(best, 1.0)


if __name__ == "__main__":
    unittest.main()
