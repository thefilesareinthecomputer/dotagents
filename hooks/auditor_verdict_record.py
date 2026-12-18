#!/usr/bin/env python3
"""SubagentStop - records the review file a build reviewer wrote, and checks any subagent's claimed files.
Purpose: record, from the harness's side, which build reviewer wrote a review file; and tell the
user when any subagent says it wrote a file that its own transcript or the disk does not back.
Radius: SubagentStop; appends records to the state folder; reads claimed paths; never blocks.

Claimed files (every subagent). A sentence of the report that claims a write in the first person
("I wrote", "I've written", "I created", "I saved") names its files as backticked names with an
extension or bare absolute or home paths. Each must have a write in the agent's transcript (a
Write, Edit, MultiEdit or NotebookEdit of that path or name, or a shell command naming it), and an
absolute or home path must be on disk. Prose about what code writes is not a claim, and a name
holding a shell pattern (`{`, `*`) is skipped. The claims that fail are shown in one systemMessage
and logged by reason id (`claimed-unwritten`, `claimed-missing`), with no path text, to
`agent-hooks/claimed-artifacts.log`. A claim with no transcript on disk is said to be unchecked.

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
- with a transcript, a name in the report is recorded only when the auditor wrote it: one of its own
  shell commands writes that file itself (a redirect or tee into it, cp or mv onto it, a Python open
  of it for writing), or its Write tool created it; a read, or an Edit of an existing file, does not;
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
CLAIMS_LOG = STATE / "claimed-artifacts.log"
CLAIM = re.compile(r"\bI(?:'ve| have)? (?:wrote|written|created|saved)\b", re.I)
# A claimed name is one whitespace-separated token, checked whole, so a crafted report cannot make
# the match backtrack: backticked with an extension, or a bare absolute or home path with one.
NAME = re.compile(r"[~/\w.@-][\w.@/-]*")
EXTENSION = re.compile(r"\.[A-Za-z0-9]{1,8}")
REPORT_MAX = 64 << 10             # the claims read from a report end here
SENTENCE = re.compile(r"(?<=[.!?])\s+|\n")
WRITE_TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")
TEMP_JSON = r"(/(?:private/)?tmp/[A-Za-z0-9._-]+\.json)(?![\w/-])"
NAMED = re.compile(r"(?<![\w/.-])" + TEMP_JSON)
WROTE = re.compile(r">\s*" + TEMP_JSON)         # a shell redirect into the file


def command_wrote(name: str, command: str) -> bool:
    """True when the command writes that file itself: a redirect or tee into it (not `2>`), cp or mv
    with it as the last argument, or a Python open of it for writing. `cd /tmp; cat > x.json` and a
    heredoc's json.dump(open(path, "w")) are how real reviewers wrote theirs; a read does not count."""
    path = r"(?:(?:/private)?/tmp/)?" + re.escape(os.path.basename(name)) + r"(?![\w.-])"
    q = r"['\"]?"
    return re.search(rf"(?<![0-9&])>>?\s*{q}{path}"
                     rf"|\btee\b(?:\s+-\w+)*\s+{q}{path}"
                     rf"|\b(?:cp|mv)\b[^;&|\n]*\s{q}{path}{q}\s*(?:$|[;&|\n])"
                     rf"|\bopen\(\s*{q}{path}{q}\s*,\s*['\"][wax]", command) is not None
MAX_BYTES = 2 << 20
MAX_FILES = 5
LOG_MAX_BYTES, LOG_KEEP_LINES = 256 << 10, 500
NEXT = ("slices.py close and final refuse a review with no record; spawn the same reviewer again: it writes "
        "its review file as its instructions show (`cat > /tmp/<name>.json <<'EOF'`) and ends its report "
        "with that full path on its own line")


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


def read_transcript(path: str) -> tuple[str, set, set, list, set]:
    """The agent's own transcript: the text of its last assistant row (its text blocks and the
    string values of a tool call's input), the temp files its shell commands redirected into, the
    paths its file tools wrote, and its shell commands. Rows that are not JSON or not assistant rows
    are passed over."""
    last, wrote, edited, commands, created = None, set(), set(), [], set()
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
                inp = (block.get("input") or {}) if isinstance(block, dict) else {}
                command = inp.get("command") if isinstance(inp, dict) else None
                if isinstance(command, str):
                    wrote.update(canon(n) for n in WROTE.findall(command))
                    commands.append(command)
                target = inp.get("file_path") or inp.get("notebook_path") if isinstance(inp, dict) else None
                if isinstance(block, dict) and block.get("name") in WRITE_TOOLS and isinstance(target, str):
                    edited.add(target)
                    if block.get("name") == "Write":
                        created.add(canon(target))
    if isinstance(last, str):
        return last, wrote, edited, commands, created
    parts = []
    for block in last if isinstance(last, list) else []:
        if isinstance(block, dict) and block.get("type") == "text":
            parts.append(str(block.get("text", "")))
        elif isinstance(block, dict) and block.get("type") == "tool_use":
            parts += [v for v in (block.get("input") or {}).values() if isinstance(v, str)]
    return "\n".join(parts), wrote, edited, commands, created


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


def transcript_of(payload: dict) -> tuple[str, set, set, list, set] | None:
    """The agent's transcript read once, or None when the payload names none that exists. A path that
    exists but is not a regular file is an error, not a missing transcript."""
    transcript = payload.get("agent_transcript_path")
    if not (isinstance(transcript, str) and transcript and os.path.exists(transcript)):
        return None
    if not Path(transcript).is_file():
        raise ValueError(f"the agent transcript {transcript} is not a regular file")
    return read_transcript(transcript)


def report_of(payload: dict, seen: tuple | None) -> str:
    reply = payload.get("last_assistant_message")
    return reply if isinstance(reply, str) and reply.strip() else (seen[0] if seen else "")


def unbacked_claims(agent: str, report: str, seen: tuple | None, cwd: str) -> tuple[str, dict]:
    """The message about claimed files that the transcript or the disk does not back, and the count
    per reason id; ("", {}) when there are none."""
    claimed = []
    for sentence in SENTENCE.split(report[:REPORT_MAX]):
        m = CLAIM.search(sentence)
        for token in sentence[m.end():].split() if m else ():
            ticked = token.lstrip("(['\"").startswith("`")
            name = token.strip("`([\"'").rstrip("`,.;:)]\"'")
            if not NAME.fullmatch(name) or not EXTENSION.fullmatch(name[name.rfind("."):] if "." in name else ""):
                continue                        # not a file name, or a shell pattern such as {a,b}
            if (ticked or name.startswith(("~", "/"))) and name not in claimed:
                claimed.append(name[:200])
    if not claimed:
        return "", {}
    plural = "s" if len(claimed) > 1 else ""
    if seen is None:
        return (f"{agent} said it wrote {len(claimed)} file{plural}, which could not be checked: the payload has"
                " no transcript on disk. Check them before relying on its report.", {"claimed-unchecked": 1})
    _, _, edited, commands, _ = seen
    items, reasons = [], {}
    for name in claimed:
        full = os.path.expanduser(name) if name.startswith(("~", "/")) else os.path.join(cwd, name)
        base = os.path.basename(name)
        written = any(e == full or os.path.basename(e) == base for e in edited) \
            or any(name in c or base in c for c in commands)
        missing = name.startswith(("~", "/")) and not os.path.exists(full)
        why = (["no write in its transcript"] if not written else []) + (["not on disk"] if missing else [])
        if why:
            items.append(f"{name} ({'; '.join(why)})")
            for rid, hit in (("claimed-unwritten", not written), ("claimed-missing", missing)):
                reasons[rid] = reasons.get(rid, 0) + hit
    if not items:
        return "", {}
    return (f"{agent} said it wrote {len(claimed)} file{plural} its own transcript or the disk does not back: "
            + "; ".join(items[:MAX_FILES]) + ". Check them before relying on its report.",
            {k: v for k, v in reasons.items() if v})


def files_to_record(payload: dict, seen: tuple | None) -> list:
    """The paths to record: what the report names, kept to what the auditor itself wrote."""
    have = seen is not None
    _, wrote, _, commands, created = seen if have else ("", set(), set(), [], set())
    report = report_of(payload, seen)
    if not report.strip():
        raise ValueError("the payload carries no last_assistant_message and the auditor's transcript ends with no "
                         "report, so the verdict file's path cannot be read" if have else
                         "the payload carries no last_assistant_message and no agent transcript on disk, so the "
                         "verdict file's path cannot be read")
    names = sorted({canon(n) for n in NAMED.findall(report)})
    if not names:
        raise ValueError("the auditor's report names 0 verdict files under /tmp")
    if have:
        named = names
        names = [n for n in names if n in wrote or n in created or any(command_wrote(n, c) for c in commands)]
        if not names:
            raise ValueError(f"the auditor's report names {', '.join(named)} under /tmp, but none of its own commands "
                             "wrote them (a redirect or tee into the file, cp or mv onto it, a Python open of it "
                             "for writing, or the Write tool)")
    elif len(names) != 1:
        raise ValueError(f"the auditor's report names {len(names)} verdict files under /tmp, not one, and there is "
                         "no transcript to show which the auditor wrote")
    if len(names) > MAX_FILES:
        raise ValueError(f"the auditor wrote {len(names)} files under /tmp, more than the {MAX_FILES} this hook "
                         "records")
    return names


def append(log: Path, rows: list) -> None:
    """Append JSON rows to a state log, cutting it to its last LOG_KEEP_LINES past LOG_MAX_BYTES."""
    log.parent.mkdir(parents=True, exist_ok=True)
    if log.is_file() and log.stat().st_size > LOG_MAX_BYTES:
        kept = log.read_text(encoding="utf-8", errors="replace").splitlines()[-LOG_KEEP_LINES:]
        part = log.with_name(f"{log.name}.{os.getpid()}.part")       # swapped in whole, so a parallel
        part.write_bytes(("\n".join(kept) + "\n").encode("utf-8"))   # session never reads a half-cut log
        os.replace(part, log)
    with log.open("a", encoding="utf-8", newline="\n") as fh:
        for row in rows:
            fh.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), **row}) + "\n")


def record(agent: str, agent_id: str, files: list, log: Path = LOG) -> None:
    append(log, [{"agent": agent, "agent_id": agent_id[:80], "file": path, "bytes": len(data),
                  "sha256": hashlib.sha256(data).hexdigest()} for path, data in files])


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except ValueError as exc:
        fail_helper().report(HOOK, f"hook input is not JSON ({exc})", next_step=NEXT)
    if not isinstance(payload, dict) or payload.get("hook_event_name") != "SubagentStop":
        return 0
    agent = str(payload.get("agent_type") or "subagent")
    claims = ""
    try:
        seen = transcript_of(payload)
        claims, reasons = unbacked_claims(agent, report_of(payload, seen), seen, str(payload.get("cwd") or os.getcwd()))
        if reasons:
            append(CLAIMS_LOG, [{"agent": agent, "reasons": reasons}])
        if agent in AGENTS:
            found, unread = [], []
            for path in files_to_record(payload, seen):
                try:
                    found.append((path, read_file(path)))
                except (OSError, ValueError) as exc:
                    unread.append(f"{type(exc).__name__}: {exc}")
            if found:
                record(agent, str(payload.get("agent_id") or ""), found)
            if unread:      # a file the auditor wrote that cannot be recorded is said, even beside one that was
                raise ValueError("not recorded: " + "; ".join(unread))
    except Exception as exc:
        fail_helper().report(HOOK, f"{exc}" + (f". Also: {claims}" if claims else ""),
                             next_step=NEXT if agent in AGENTS else "tell the user; the hook needs fixing")
    if claims:
        print(json.dumps({"systemMessage": claims}))
    return 0

if __name__ == "__main__":
    sys.exit(main())
