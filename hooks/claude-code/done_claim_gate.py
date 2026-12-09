#!/usr/bin/env python3
"""Stop and SubagentStop - blocks a reply that claims the work is done while a session job failed or
is still running, and the reply does not say so.

The pattern it stops: a background command fails with exit code 4, and the next reply says "the scan
completed". The user reads the claim, not the job log, and learns the truth later at their own cost.

Inputs, from the harness's Stop and SubagentStop payload:
- `last_assistant_message`: the reply being sent (the transcript may not hold it yet, so it is
  never read from there).
- `background_tasks` (Stop only): jobs still in flight, each with `id`, `type`, `status` and
  `description`. Long-lived watchers (monitors and the like) are not jobs and are skipped. The list
  also holds jobs a subagent launched; only a job whose id appears in this session's own transcript
  is this session's to account for. The others do not hold the reply: when it claims completion
  they are logged and named to the user in a systemMessage, since no other check reads them. A
  SubagentStop payload carries the whole session's list, the subagent itself included, so it is not
  read there.
- `transcript_path` (Stop) or `agent_transcript_path` (SubagentStop): read for the completion notices
  of jobs that already finished (`<task-notification>` rows with `<status>failed</status>` or
  "exit code N"; a `user` row when delivered idle, an `attachment` row when delivered mid-turn). A
  subagent with no transcript on disk recorded no jobs; that is logged.
- `stop_hook_active`: true when this stop was already blocked once.

Rule:
1. A finished job is open when it failed (status failed, or a nonzero exit code) and no reply since its
   notice states its exit (`exit 4`, `exit code 4`, `exited with code 4`; `failed` when the notice has
   no code). An in-flight job is open unless this reply says running, in progress, in the background,
   started, launched or waiting; an earlier reply does not clear it, because the person reading a
   completion claim reads that reply. The statement is not tied to a job by name: any reply saying
   `exit 4` clears every job that exited 4, and a killed or stopped job is not treated as failed.
   Both are known gaps, kept for simplicity.
2. The reply claims completion when its text outside code contains one of the CLAIM words below
   (done, completed, passed, verified, fixed, built, shipped, seeded, works, live and the like).
3. A completion claim with any open job blocks (exit 2) with a reason naming each job.
4. With `stop_hook_active` true it never blocks: the reply goes out, and a systemMessage tells the
   user which jobs the claim did not account for.
5. Every decision that involves an open job is appended to `agent-hooks/done-claim-gate.log` under
   the state folder, so false blocks can be counted. Reply text is never logged. Past 1 MiB the log
   is cut to its last 2000 lines.
6. An error of its own blocks once (the agent is told to state each job's real result), and on the
   second stop it lets the reply through with a systemMessage. Nothing passes silently.

Stdlib only, Python 3.9 or newer.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
import time
from pathlib import Path

HOOK = "done_claim_gate.py"
LOG = (Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")
       / "agent-hooks" / "done-claim-gate.log")

CLAIM = re.compile(r"\b(done|complete|completed|finished|clean|passed|passes|verified|fixed|ready|built|shipped|"
                   r"merged|implemented|seeded|works|working|live|succeeded)\b", re.I)
CODE = re.compile(r"```.*?(?:```|\Z)|`[^`\n]*`", re.S)
IN_FLIGHT_WORDS = re.compile(r"\b(running|in progress|in the background|started|launched|waiting)\b", re.I)
FAILED_WORD = re.compile(r"\bfail(?:ed|s|ure)?\b", re.I)
NOTICE = re.compile(r"<task-notification>(.*?)</task-notification>", re.S)
WATCHER = re.compile(r"monitor|auto_mode_scan|dream|teammate|remote_agent", re.I)
FINISHED = {"completed", "failed", "killed", "stopped", "cancelled", "canceled"}
LOG_MAX_BYTES, LOG_KEEP_LINES = 1 << 20, 2000


def exit_pattern(code: str) -> re.Pattern:
    return re.compile(rf"\bexit(?:ed)?(?:\s+with)?(?:\s+(?:code|status))?\s*[:=]?\s*{re.escape(code)}\b", re.I)


def tag(block: str, name: str) -> str:
    m = re.search(rf"<{name}>(.*?)</{name}>", block, re.S)
    return m.group(1).strip() if m else ""


def text_of(row: dict) -> str:
    content = (row.get("message") or {}).get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return ""


class Job:
    def __init__(self, ident: str, description: str, code: str | None, running: bool):
        self.ident, self.description, self.code, self.running = ident, description, code, running

    def stated_in(self, text: str) -> bool:
        if self.running:
            return bool(IN_FLIGHT_WORDS.search(text))
        if self.code is not None:
            return bool(exit_pattern(self.code).search(text))
        return bool(FAILED_WORD.search(text))

    def describe(self) -> str:
        name = f'"{self.description}"' if self.description else f"job {self.ident}"
        if self.running:
            return f"{name} is still running"
        return f"{name} failed with exit code {self.code}" if self.code is not None else f"{name} failed"

    def record(self) -> dict:
        return {"id": self.ident, "running": self.running, "code": self.code}


def failed_jobs(transcript: Path, sidechain_ok: bool,
                running: tuple[str, ...] = ()) -> tuple[list[Job], int, set[str]]:
    """Failed jobs whose exit no later reply states; the count of unreadable rows that could have
    mattered (a corrupt last line is a write in progress and is not counted); and the running jobs
    this transcript names, which are the ones launched here."""
    jobs: list[Job] = []
    seen: set[str] = set()
    launched: set[str] = set()
    corrupt = 0
    pending = False
    with transcript.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if pending:
                corrupt += 1
                pending = False
            launched.update(r for r in running if r and r in line)
            notice = "<task-notification>" in line and ('"user"' in line or '"attachment"' in line)
            reply = bool(jobs) and '"assistant"' in line
            if not (notice or reply):
                continue
            try:
                row = json.loads(line)
            except ValueError:
                pending = True
                continue
            if not isinstance(row, dict) or (row.get("isSidechain") and not sidechain_ok):
                continue
            kind = row.get("type")
            if notice and kind in ("user", "attachment"):
                # A notice delivered while the agent is idle is a user row; one delivered mid-turn is an
                # attachment row (queued_command) holding the same text in its prompt.
                att = row.get("attachment")
                text = (att.get("prompt") if isinstance(att, dict) and isinstance(att.get("prompt"), str)
                        else "") if kind == "attachment" else text_of(row)
                for block in NOTICE.findall(text):
                    ident = tag(block, "task-id")
                    status, summary = tag(block, "status").lower(), tag(block, "summary")
                    # The code is in the summary's tail, after the quoted description, which may itself
                    # mention an exit code ("Check usage error gives exit code 2").
                    m = re.search(r"exit code (\d+)", summary.rsplit('"', 1)[-1])
                    code = m.group(1) if m else None
                    if ident in seen or not (status == "failed" or (code is not None and code != "0")):
                        continue
                    seen.add(ident)
                    desc = re.search(r'"(.*)"', summary)
                    jobs.append(Job(ident, desc.group(1) if desc else summary[:120], code, False))
            elif kind == "assistant":
                text = text_of(row)
                jobs = [j for j in jobs if not j.stated_in(text)]
    return jobs, corrupt, launched


def running_jobs(tasks: object) -> list[Job]:
    if tasks is None:
        return []
    if not isinstance(tasks, list):
        raise ValueError("background_tasks is not a list")
    out = []
    for t in tasks:
        if not isinstance(t, dict):
            raise ValueError("a background_tasks entry is not an object")
        if WATCHER.search(str(t.get("type", ""))) or str(t.get("status", "")).lower() in FINISHED:
            continue
        out.append(Job(str(t.get("id", "")), str(t.get("description", ""))[:120], None, True))
    return out


def log(event: str, decision: str, jobs: list[Job], **extra) -> None:
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        if LOG.is_file() and LOG.stat().st_size > LOG_MAX_BYTES:
            kept = LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-LOG_KEEP_LINES:]
            part = LOG.with_name(f"{LOG.name}.{os.getpid()}.part")       # swapped in whole, so a parallel
            part.write_text("\n".join(kept) + "\n", encoding="utf-8")    # session never reads a half-cut log
            os.replace(part, LOG)
        with LOG.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "event": event, "decision": decision,
                                 "jobs": [j.record() for j in jobs], **extra}) + "\n")
    except OSError as exc:
        print(f"{HOOK}: could not write its decision log {LOG}: {exc}", file=sys.stderr)


def main(payload: dict) -> int:
    event = payload.get("hook_event_name")
    if event not in ("Stop", "SubagentStop"):
        return 0
    reply = payload.get("last_assistant_message") or ""
    if not isinstance(reply, str):
        raise ValueError("last_assistant_message is not text")
    claim = CLAIM.search(CODE.sub(" ", reply))

    corrupt = 0
    elsewhere: list[Job] = []
    if event == "Stop":
        running = running_jobs(payload.get("background_tasks"))
        path = payload.get("transcript_path")
        if not path:
            raise ValueError("the payload names no transcript_path, so finished jobs cannot be checked")
        failed, corrupt, launched = failed_jobs(Path(path), sidechain_ok=False,   # a missing transcript raises
                                                running=tuple(j.ident for j in running))
        # A job with no id cannot be placed, so it counts as this session's.
        elsewhere = [j for j in running if j.ident and j.ident not in launched]
        if elsewhere and claim:
            log(event, "skip-launched-elsewhere", elsewhere)
        jobs = [j for j in running if j not in elsewhere] + failed
    else:
        # A subagent's payload lists the whole session's jobs, the subagent itself included, so only
        # the jobs in its own transcript are its own. No transcript on disk means it recorded none.
        jobs = []
        path = payload.get("agent_transcript_path")
        if path and Path(path).is_file():
            jobs, corrupt, _ = failed_jobs(Path(path), sidechain_ok=True)
        else:
            log(event, "no-agent-transcript", [], has_path=bool(path),
                agent_type=str(payload.get("agent_type") or "")[:60])
    damaged = (f" The transcript has {corrupt} unreadable row(s), so a job notice may have been missed; "
               "tell the user the transcript looks damaged.") if corrupt else ""
    # A subagent's running job holds no reply, so the user is told about it: nothing else checks it.
    unheld = [j for j in elsewhere if not j.stated_in(reply)] if claim else []
    others = (f" This reply says '{claim.group(1)}' while a job a subagent launched has not finished, and the "
              f"reply was not held for it: {'; '.join(j.describe() for j in unheld)}. Check it before relying "
              "on the claim.") if unheld else ""

    open_jobs = [j for j in jobs if not j.stated_in(reply)]
    if not claim or not open_jobs:
        if open_jobs:
            log(event, "pass-no-claim", open_jobs)
        if damaged or others:
            print(json.dumps({"systemMessage": f"{HOOK}:{others}{damaged}"}))
        return 0

    listing = "; ".join(j.describe() for j in open_jobs)
    if payload.get("stop_hook_active"):
        log(event, "pass-after-block", open_jobs, word=claim.group(1).lower())
        print(json.dumps({"systemMessage": f"{HOOK}: this reply says '{claim.group(1)}' but does not account for: "
                                           f"{listing}. Check those jobs before relying on the claim.{others}{damaged}"}))
        return 0
    log(event, "block", open_jobs, word=claim.group(1).lower())
    print(f"{HOOK}: this reply says '{claim.group(1)}', but these session jobs did not succeed or have not "
          f"finished: {listing}. Rewrite the reply so it states each job's real result (for example "
          "'exit 4' or 'still running') and what that means for the claim, then send it again. If a job "
          f"does not bear on the claim, say that and give its exit code.{damaged}", file=sys.stderr)
    return 2


def fail_helper(second_stop: bool):
    """The shared failure helper, loaded from this folder. When it cannot load, the first stop is
    refused and the second goes through with a message the user sees, so a stop never loops."""
    try:
        spec = importlib.util.spec_from_file_location("_fail", Path(__file__).with_name("_fail.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except Exception as exc:
        text = (f"{HOOK} could not load _fail.py ({type(exc).__name__}), so the completion check did not run. "
                "Next step: restore _fail.py beside the hook")
        if second_stop:
            print(json.dumps({"systemMessage": text + "; check any background job's exit code yourself."}))
            sys.exit(0)
        print(f"blocked: {text}; state each background job's real result in the reply.", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    payload = None
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict):
            raise ValueError("stdin is not a JSON object")
        sys.exit(main(payload))
    except Exception as exc:
        first_stop = isinstance(payload, dict) and not payload.get("stop_hook_active")
        helper = fail_helper(second_stop=not first_stop)
        if first_stop:
            helper.block(HOOK, exc, recovery="say in the reply that the completion check could not run, and "
                                             "give each background job's real exit code; the hook needs fixing")
        helper.report(HOOK, exc, next_step="the completion check did not run on this reply; check any "
                                           "background job's exit code yourself, and the hook needs fixing")
