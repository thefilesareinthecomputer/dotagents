#!/usr/bin/env python3
"""SubagentStop - records, from the harness's side, the review file a build reviewer wrote.
Purpose: record, from the harness's side, which build reviewer wrote a review file.
Radius: SubagentStop; appends one record to the state folder; never blocks.

Why: the build skill's reviews reach `slices.py close` (a slice, by `build-reviewer`) and
`slices.py final` (the whole build, by `build-reviewer-final`) as files the reviewer wrote under
/tmp. The session that asked for the review can also write there, so nothing showed that the file
it was handed is the one the reviewer left. This hook runs when the reviewer stops, before the
session gets its turn back, and appends the file's sha256 and the reviewer's name to a log those
two read. A file edited afterwards no longer matches a record. (The word "auditor" below means
that reviewer.)

Inputs, from the SubagentStop payload (names confirmed in the installed harness's own schema):
- `agent_type`: only `build-reviewer` and `build-reviewer-final` are recorded, each under its own
  name; every other subagent ends here in silence.
- `agent_id`: kept in the record.
- `last_assistant_message`: the auditor's closing reply, when it has one. It is optional in the
  payload, and a subagent that ends on a hand-back tool call sends none (seen on the first real
  audit, which this hook then failed to record).
- `agent_transcript_path`: the auditor's own transcript. Its last assistant row is the report when
  there is no closing reply, and its shell commands show which files the auditor itself wrote.

Which files are recorded. The report names the verdict file and may name others the auditor only
read, such as the ledger it was given. A record means "the auditor left this file as it is",
so only a file the auditor wrote gets one:
- with a transcript, a name in the report is recorded only when one of the auditor's own shell
  commands redirects into it (`> /tmp/<name>.json`, the way its instructions tell it to write);
- with no transcript, the report must name exactly one file.
Each file must be a regular file directly in the temp folder, named `*.json`, no larger than
2 MiB; at most MAX_FILES are recorded. The report itself is never logged.

When nothing can be recorded, or a file the reviewer wrote cannot be read, the user is told through
`_fail.report`, and `close` or `final` then refuses the review instead of trusting it.

Record: one JSON line per file in `agent-hooks/build-reviewer.log` under the state folder, with the
time, the agent's name and id, the file's path, its size and its sha256. Past 256 KiB the log is cut to its last
500 lines. This hook never blocks a stop. Stdlib only, Python 3.9 or newer.
"""
from __future__ import annotations

import errno
import hashlib
import json
import os
import re
import stat
import sys
import time
from pathlib import Path

HOOK = "auditor_verdict_record.py"
AGENTS = ("build-reviewer", "build-reviewer-final")
STATE = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "agent-hooks"
LOG = STATE / "build-reviewer.log"
TEMP_JSON = r"(/(?:private/)?tmp/[A-Za-z0-9._-]+\.json)(?![\w/-])"
NAMED = re.compile(r"(?<![\w/.-])" + TEMP_JSON)
WROTE = re.compile(r">\s*" + TEMP_JSON)         # a shell redirect into the file
MAX_BYTES = 2 << 20
MAX_FILES = 5
LOG_MAX_BYTES, LOG_KEEP_LINES = 256 << 10, 500
NEXT = ("slices.py close and final refuse a review with no record; spawn the same reviewer again "
        "with its file directly under /tmp")


def fail_helper():
    """The shared failure helper, loaded from this folder. Without it the failure is still shown."""
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import _fail
        return _fail
    except Exception as exc:
        print(json.dumps({"systemMessage": f"{HOOK} could not load _fail.py ({type(exc).__name__}), so the "
                                           "build reviewer's review file was not recorded. Next step: restore "
                                           "_fail.py beside the hook."}))
        sys.exit(0)


def canon(name: str) -> str:
    """/tmp and /private/tmp are one folder on macOS; the same file named both ways is one file."""
    return os.path.join(os.path.realpath(os.path.dirname(name)), os.path.basename(name))


def read_transcript(path: str) -> tuple[str, set]:
    """The auditor's own transcript: the text of its last assistant row (its text blocks and the
    string values of a tool call's input), and the temp files its shell commands redirected into.
    Rows that are not JSON or not assistant rows are passed over."""
    last, wrote = None, set()
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if '"assistant"' not in line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if not isinstance(row, dict) or row.get("type") != "assistant":
                continue
            last = (row.get("message") or {}).get("content")
            for block in last if isinstance(last, list) else []:
                command = (block.get("input") or {}).get("command") if isinstance(block, dict) else None
                if isinstance(command, str):
                    wrote.update(canon(n) for n in WROTE.findall(command))
    if isinstance(last, str):
        return last, wrote
    parts = []
    for block in last if isinstance(last, list) else []:
        if isinstance(block, dict) and block.get("type") == "text":
            parts.append(str(block.get("text", "")))
        elif isinstance(block, dict) and block.get("type") == "tool_use":
            parts += [v for v in (block.get("input") or {}).values() if isinstance(v, str)]
    return "\n".join(parts), wrote


def read_file(path: str) -> bytes:
    """One named file's bytes. It is opened once, without following a link, and checked through that
    handle, so what is checked is what is read."""
    try:                                        # a missing file raises; O_NONBLOCK keeps a FIFO from hanging
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise ValueError(f"{path} is a link, not a regular file")
        raise
    with os.fdopen(fd, "rb") as fh:
        if not stat.S_ISREG(os.fstat(fh.fileno()).st_mode):
            raise ValueError(f"{path} is not a regular file")
        data = fh.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError(f"{path} is over the {MAX_BYTES} byte limit")
    return data


def files_to_record(payload: dict) -> list:
    """The paths to record: what the report names, kept to what the auditor itself wrote."""
    reply = payload.get("last_assistant_message")
    transcript = payload.get("agent_transcript_path")
    have = isinstance(transcript, str) and bool(transcript) and Path(transcript).is_file()
    closing, wrote = read_transcript(transcript) if have else ("", set())
    report = reply if isinstance(reply, str) and reply.strip() else closing
    if not report.strip():
        raise ValueError("the payload carries no last_assistant_message and the auditor's transcript ends with no "
                         "report, so the verdict file's path cannot be read" if have else
                         "the payload carries no last_assistant_message and no agent transcript on disk, so the "
                         "verdict file's path cannot be read")
    names = sorted({canon(n) for n in NAMED.findall(report)})
    if not names:
        raise ValueError("the auditor's report names 0 verdict files under /tmp")
    if have:
        names = [n for n in names if n in wrote]
        if not names:
            raise ValueError("the auditor's report names no file under /tmp that its own commands wrote")
    elif len(names) != 1:
        raise ValueError(f"the auditor's report names {len(names)} verdict files under /tmp, not one, and there is "
                         "no transcript to show which the auditor wrote")
    if len(names) > MAX_FILES:
        raise ValueError(f"the auditor wrote {len(names)} files under /tmp, more than the {MAX_FILES} this hook "
                         "records")
    return names


def record(agent: str, agent_id: str, files: list, log: Path = LOG) -> None:
    log.parent.mkdir(parents=True, exist_ok=True)
    if log.is_file() and log.stat().st_size > LOG_MAX_BYTES:
        kept = log.read_text(encoding="utf-8", errors="replace").splitlines()[-LOG_KEEP_LINES:]
        part = log.with_name(f"{log.name}.{os.getpid()}.part")       # swapped in whole, so a parallel
        part.write_bytes(("\n".join(kept) + "\n").encode("utf-8"))   # session never reads a half-cut log
        os.replace(part, log)
    with log.open("a", encoding="utf-8", newline="\n") as fh:
        for path, data in files:
            fh.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "agent": agent,
                                 "agent_id": agent_id[:80],
                                 "file": path, "bytes": len(data),
                                 "sha256": hashlib.sha256(data).hexdigest()}) + "\n")


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except ValueError as exc:
        fail_helper().report(HOOK, f"hook input is not JSON ({exc})", next_step=NEXT)
    if not isinstance(payload, dict) or payload.get("hook_event_name") != "SubagentStop" \
            or payload.get("agent_type") not in AGENTS:
        return 0
    try:
        found, unread = [], []
        for path in files_to_record(payload):
            try:
                found.append((path, read_file(path)))
            except (OSError, ValueError) as exc:
                unread.append(f"{type(exc).__name__}: {exc}")
        if found:
            record(payload["agent_type"], str(payload.get("agent_id") or ""), found)
        if unread:      # a file the auditor wrote that cannot be recorded is said, even beside one that was
            raise ValueError("not recorded: " + "; ".join(unread))
    except Exception as exc:
        fail_helper().report(HOOK, exc, next_step=NEXT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
