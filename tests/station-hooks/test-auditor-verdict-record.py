#!/usr/bin/env python3
"""Tests for the auditor_verdict_record.py SubagentStop hook.
Target: the repo's hooks/auditor_verdict_record.py, staged as a station holds it
(tests/hook_stage.py), by default; HOOK_UNDER_TEST points the run at a station copy.
Run: python3 tests/station-hooks/test-auditor-verdict-record.py   (also under /usr/bin/python3)

Contract: when a `build-reviewer` subagent stops, every file its report names that is a regular file
directly under /tmp has its sha256 appended to agent-hooks/build-reviewer.log under the state folder.
The report is the closing reply, or, when the auditor ended on a hand-back tool call and the payload
carries none, the last assistant row of its own transcript. Any other subagent ends in silence. A
report that names no recordable file writes no record and tells the user. The hook never blocks.
The payload field names are the harness's own (SubagentStop: agent_type, agent_id,
last_assistant_message, agent_transcript_path), and the transcript rows copy the shape of the first
real audit's (a `SubagentHandback` tool call with a `message` input); the values are invented.
"""
from __future__ import annotations

import hashlib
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

TARGET = Path(os.environ.get("HOOK_UNDER_TEST") or stage_hook("auditor_verdict_record.py"))
VERDICTS = b'[{"id": "a1", "verdict": "confirmed", "evidence": "ran the suite -> OK"}]\n'


class Record(unittest.TestCase):
    def setUp(self) -> None:
        state = self.state = tempfile.TemporaryDirectory()
        self.addCleanup(state.cleanup)
        self.env = dict(os.environ, XDG_STATE_HOME=state.name)
        self.log = Path(state.name) / "agent-hooks" / "build-reviewer.log"
        # The hook reads only a file directly under /tmp, so the fixture lives there.
        fd, name = tempfile.mkstemp(prefix="claims-audit-test-", suffix=".json", dir="/tmp")
        os.write(fd, VERDICTS)
        os.close(fd)
        self.file = Path(name)
        self.addCleanup(lambda: self.file.unlink() if self.file.exists() else None)

    def run_hook(self, reply: object, *, agent: str = "build-reviewer", raw: str | None = None,
                 **extra) -> subprocess.CompletedProcess:
        payload = {"hook_event_name": "SubagentStop", "agent_type": agent, "agent_id": "a0123",
                   "stop_hook_active": False, "last_assistant_message": reply, **extra}
        return subprocess.run([sys.executable, str(TARGET)], input=raw if raw is not None else json.dumps(payload),
                              capture_output=True, text=True, timeout=10, env=self.env)

    def rows(self) -> list:
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()] \
            if self.log.exists() else []

    def told(self, p: subprocess.CompletedProcess, needle: str) -> None:
        self.assertEqual(p.returncode, 0, p.stderr)
        message = json.loads(p.stdout)["systemMessage"]
        self.assertIn("auditor_verdict_record.py failed", message)
        self.assertIn(needle, message)
        self.assertEqual(self.rows(), [])

    def test_auditor_reply_naming_its_file_is_recorded(self) -> None:
        p = self.run_hook(f"{self.file}: 1 confirmed, 0 partial, 0 false.")
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))
        (row,) = self.rows()
        self.assertEqual((row["sha256"], row["bytes"], row["file"], row["agent_id"], row["agent"]),
                         (hashlib.sha256(VERDICTS).hexdigest(), len(VERDICTS),
                          os.path.join(os.path.realpath("/tmp"), self.file.name), "a0123", "build-reviewer"))
        self.assertNotIn("confirmed", self.log.read_text(encoding="utf-8"))     # the reply is not logged

    def test_the_final_reviewer_is_recorded_under_its_own_name(self) -> None:
        # slices.py takes a slice review only from build-reviewer and a final review only from
        # build-reviewer-final, so the row says which one wrote the file.
        p = self.run_hook(f"{self.file}: pass.", agent="build-reviewer-final")
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))
        (row,) = self.rows()
        self.assertEqual((row["agent"], row["sha256"]), ("build-reviewer-final", hashlib.sha256(VERDICTS).hexdigest()))

    @unittest.skipUnless(os.path.realpath("/tmp") == "/private/tmp", "only where /tmp is a link to /private/tmp")
    def test_one_file_named_through_both_temp_paths_is_one_file(self) -> None:
        p = self.run_hook(f"Wrote {self.file} (that is /private{self.file}): 1 confirmed.")
        self.assertEqual((p.returncode, p.stdout), (0, ""))
        self.assertEqual(len(self.rows()), 1)

    def test_the_retired_claims_auditor_is_not_recorded(self) -> None:
        p = self.run_hook(f"{self.file}: 1 confirmed.", agent="claims-auditor")
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))
        self.assertEqual(self.rows(), [])
        self.assertFalse((Path(self.state.name) / "agent-hooks" / "claims-auditor.log").exists())
        # a reviewer that names no file is told, with its next step
        p = self.run_hook("No file written.")
        self.assertIn("slices.py close and final refuse a review with no record; spawn the same reviewer again",
                      json.loads(p.stdout)["systemMessage"])

    def test_any_other_subagent_ends_in_silence(self) -> None:
        p = self.run_hook(f"Wrote {self.file}.", agent="reader")
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))
        self.assertEqual(self.rows(), [])

    def test_reply_naming_no_file_writes_no_record_and_tells_the_user(self) -> None:
        self.told(self.run_hook("The write was refused; here are the verdicts: []"), "names 0 verdict files")

    def transcript(self, *rows: dict) -> str:
        path = Path(self.state.name) / "agent.jsonl"
        path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
        return str(path)

    @staticmethod
    def said(*blocks: dict) -> dict:
        return {"type": "assistant", "isSidechain": True, "message": {"role": "assistant", "content": list(blocks)}}

    def audit_rows(self, report: str, wrote: str) -> list:
        """A claims auditor's transcript in the shape of the first real ones: it reads its claims list,
        writes its verdict file with a shell redirect, and ends on a SubagentHandback tool call."""
        return [{"type": "user", "isSidechain": True, "message": {"role": "user", "content": "Repo: /example/repo"}},
                self.said({"type": "text", "text": "Checking claim 1."}),
                self.said({"type": "tool_use", "name": "Bash", "input": {"command": f"cat > {wrote} <<'EOF'\n[]\nEOF"}}),
                self.said({"type": "tool_use", "name": "SubagentHandback", "input": {"message": report}}),
                {"type": "user", "isSidechain": True, "message": {"role": "user", "content": [{"type": "tool_result"}]}},
                '{"type": "attachment", "note": "a later row that mentions "assistant" and is not JSON',
                {"type": "attachment", "attachment": {"type": "note"}}]

    def write_rows(self, rows: list) -> str:
        path = Path(self.state.name) / "agent.jsonl"
        path.write_text("\n".join(r if isinstance(r, str) else json.dumps(r) for r in rows) + "\n", encoding="utf-8")
        return str(path)

    def test_an_auditor_that_ends_on_a_hand_back_call_is_read_from_its_transcript(self) -> None:
        # Seen on the first real audit: no closing reply in the payload; the report is the input of a
        # SubagentHandback tool call, the last assistant row of the subagent's own transcript.
        rows = self.audit_rows(f"{self.file} - 1 verdicts: 1 confirmed, 0 partial, 0 false.", str(self.file))
        p = self.run_hook(None, agent_transcript_path=self.write_rows(rows))
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))
        (row,) = self.rows()
        self.assertEqual(row["sha256"], hashlib.sha256(VERDICTS).hexdigest())

    def test_only_a_file_the_auditor_itself_wrote_gets_a_record(self) -> None:
        # The first real report also named the claims list the auditor was given. That file is the
        # session's: a record for it would bless bytes the auditor only read.
        fd, listed = tempfile.mkstemp(prefix="claims-audit-test-list-", suffix=".json", dir="/tmp")
        os.write(fd, b"[]\n")
        os.close(fd)
        self.addCleanup(os.unlink, listed)
        report = (f"{self.file} - 50 verdicts: 31 confirmed, 18 partial, 0 false, 1 not-a-claim. The file parses, "
                  f"and its ids match {listed} in the same order.")
        path = self.write_rows(self.audit_rows(report, str(self.file)))
        for reply in (None, report):            # the report read from the transcript, and from a closing reply
            with self.subTest(closing_reply=reply is not None):
                self.log.unlink() if self.log.exists() else None
                p = self.run_hook(reply, agent_transcript_path=path)
                self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))
                (row,) = self.rows()
                self.assertEqual(row["sha256"], hashlib.sha256(VERDICTS).hexdigest())
        self.log.unlink()
        # a report that names only a file the auditor read
        self.told(self.run_hook(None, agent_transcript_path=self.write_rows(self.audit_rows(f"See {listed}.", str(self.file)))),
                  "none of its own commands wrote")
        # with no transcript there is no way to tell which of two files is the auditor's
        self.told(self.run_hook(report), "names 2 verdict files under /tmp, not one")

    def test_a_final_reviewer_that_writes_its_file_another_way_is_recorded(self) -> None:
        # Two real final reviews were refused: one wrote after `cd /tmp` with a relative name, one
        # wrote from a Python heredoc with open(); both named the full path on the report's last line.
        name = self.file.name
        for command in (f"cd /tmp; cat > {name} <<'EOF'\n{{}}\nEOF\nsed -i '' \"s/@HEAD@/abc/\" {name}",
                        f"cd /example/repo; python3 - <<'E'\nimport json\njson.dump({{}}, open('{self.file}', 'w'))\nE"):
            with self.subTest(command=command[:30]):
                self.log.unlink() if self.log.exists() else None
                rows = self.audit_rows(f"Review file:\n{self.file}", "/tmp/unused-other.json")
                rows[2] = self.said({"type": "tool_use", "name": "Bash", "input": {"command": command}})
                p = self.run_hook(None, agent="build-reviewer-final", agent_transcript_path=self.write_rows(rows))
                self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))
                (row,) = self.rows()
                self.assertEqual((row["agent"], row["sha256"]), ("build-reviewer-final", hashlib.sha256(VERDICTS).hexdigest()))
        # a command that only reads the file it names, or writes another file, is no write of it
        self.log.unlink()
        for command in (f"cat {self.file}", f"cat {self.file} 2>/dev/null", f"jq . {self.file} >/dev/null",
                        f"python3 -c 'import json;print(json.load(open(\"{self.file}\")))'",
                        f"cp {self.file} /tmp/mine.json", f"cat > /tmp/data-{name} <<'EOF'\n{{}}\nEOF"):
            with self.subTest(read_only=command[:40]):
                rows = self.audit_rows(f"Review file:\n{self.file}", "/tmp/unused-other.json")
                rows[2] = self.said({"type": "tool_use", "name": "Bash", "input": {"command": command}})
                p = self.run_hook(None, agent="build-reviewer-final", agent_transcript_path=self.write_rows(rows))
                self.told(p, "none of its own commands wrote")
                self.assertIn("cat > /tmp/<name>.json", json.loads(p.stdout)["systemMessage"])
        # an Edit changes a file someone else made; only the Write tool creates one
        rows = self.audit_rows(f"Review file:\n{self.file}", "/tmp/unused-other.json")
        rows[2] = self.said({"type": "tool_use", "name": "Edit", "input": {"file_path": str(self.file)}})
        self.told(self.run_hook(None, agent="build-reviewer-final", agent_transcript_path=self.write_rows(rows)),
                  "none of its own commands wrote")

    def test_a_file_the_auditor_wrote_that_cannot_be_read_is_said_beside_one_that_was_recorded(self) -> None:
        gone = "/tmp/claims-audit-test-removed.json"
        rows = self.audit_rows(f"Wrote {self.file} and {gone}.", str(self.file))
        rows.insert(3, self.said({"type": "tool_use", "name": "Bash", "input": {"command": f"echo [] > {gone}"}}))
        p = self.run_hook(None, agent_transcript_path=self.write_rows(rows))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("not recorded: FileNotFoundError", json.loads(p.stdout)["systemMessage"])
        self.assertEqual(len(self.rows()), 1)

    def test_no_reply_and_no_usable_transcript_tells_the_user(self) -> None:
        self.told(self.run_hook(None), "no last_assistant_message and no agent transcript on disk")
        self.told(self.run_hook("", agent_transcript_path=self.transcript({"type": "user", "message": {"content": "x"}})),
                  "the auditor's transcript ends with no report")

    def test_link_folder_and_missing_file_are_refused(self) -> None:
        link = Path(str(self.file)[:-5] + "-link.json")
        os.symlink(self.file, link)
        self.addCleanup(link.unlink)
        self.told(self.run_hook(f"Verdicts: {link}"), "is a link, not a regular file")
        self.told(self.run_hook("Verdicts: /tmp/claims-audit-test-never-written.json"), "FileNotFoundError")
        fifo = Path(str(self.file)[:-5] + "-fifo.json")
        os.mkfifo(fifo)
        self.addCleanup(fifo.unlink)
        self.told(self.run_hook(f"Verdicts: {fifo}"), "is not a regular file")      # and it does not hang

    def test_file_outside_the_temp_folder_is_not_read(self) -> None:
        self.told(self.run_hook(f"Verdicts: /etc/hosts.json and {self.file.parent}/sub/x.json"), "names 0 verdict files")

    def test_unreadable_input_tells_the_user(self) -> None:
        p = self.run_hook("", raw="not json")
        self.assertEqual(p.returncode, 0)
        self.assertIn("not JSON", json.loads(p.stdout)["systemMessage"])

    def test_log_is_cut_when_it_grows_past_its_limit(self) -> None:
        self.log.parent.mkdir(parents=True)
        self.log.write_text(("x" * 199 + "\n") * 1500, encoding="utf-8")        # 300 KB, over the 256 KiB limit
        self.run_hook(f"{self.file}: 1 confirmed.")
        lines = self.log.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 501)
        self.assertEqual(json.loads(lines[-1])["sha256"], hashlib.sha256(VERDICTS).hexdigest())

    def test_large_payload_is_fast(self) -> None:
        reply = "x" * 300_000 + f" {self.file}"
        best = 9.0
        for _ in range(3):                      # best of three, so a busy machine cannot fail it
            start = time.monotonic()
            self.assertEqual(self.run_hook(reply).returncode, 0)
            best = min(best, time.monotonic() - start)
        self.assertLess(best, 2.0)
        self.assertEqual(len(self.rows()), 3)


if __name__ == "__main__":
    unittest.main()
