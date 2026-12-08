#!/usr/bin/env python3
"""PreToolUse on the dialog tools (AskUserQuestion, ExitPlanMode) - blocks.

A dialog opened on a turn the user did not start lands on top of whatever the
user is typing or dictating at that moment, and the text in the prompt is lost.
Turns start without the user all the time: another session's message, a
subagent's hand-back, a background task finishing.

The hook finds what started the current turn: the most recent main-thread row
in the transcript that names its origin. Claude Code marks each such row with
`origin.kind` - `human` for the person, `peer` for another session,
`task-notification` for a background task. Any origin other than `human` means
the user is not at the prompt waiting for this turn, so the dialog is denied
and the model is told to answer in plain text instead. A row with no `origin`
field (an older harness) is judged by its opening text.

A transcript with no row that names an origin exits 0 with no output. A hook that cannot read its
input (garbage input, no transcript path, a missing or unreadable transcript, or a transcript
whose user rows are corrupt and none reads) refuses the dialog through _fail.block, which names
the hook. An unparseable last line is skipped, since it may be a write in progress; a corrupt row
elsewhere is skipped too, the turn is judged from the rows that read, and a systemMessage says so.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

NOT_HUMAN_OPENINGS = (
    "Another Claude session sent a message",
    "<cross-session-message",
    "<agent-message",
    "<task-notification>",
)

REASON = (
    "This turn was started by {origin}, not by the user. A dialog opened now "
    "replaces whatever the user is typing or dictating, and that text is lost. "
    "Do not retry the dialog on this turn: answer a peer with SendMessage, and "
    "put any question for the user in your plain-text reply, so the user answers "
    "it on their own turn."
)


def row_text(row: dict) -> str:
    content = (row.get("message") or {}).get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content
                         if isinstance(b, dict) and b.get("type") == "text")
    return ""


def turn_origin(transcript: Path) -> tuple[str, list[int]]:
    """('human', another origin kind, or '' when the transcript names none; the line numbers of
    corrupt user rows). An unparseable last line is a write in progress or a cut-off one and is
    skipped without a mention. Any other corrupt row is skipped and listed, so the caller says so.
    When rows are corrupt and none parses at all, the origin cannot be judged and it raises."""
    origin = ""
    corrupt: list[int] = []
    parsed = 0
    pending = 0                              # a corrupt row waits here until a later row shows it was not the last
    with transcript.open(encoding="utf-8", errors="replace") as fh:
        for number, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            if pending:
                corrupt.append(pending)
                pending = 0
            if '"user"' not in line:  # only user rows matter; most lines skip the parse
                continue
            try:
                row = json.loads(line)
            except ValueError:
                pending = number
                continue
            parsed += 1
            if not isinstance(row, dict) or row.get("type") != "user" or row.get("isSidechain"):
                continue
            kind = (row.get("origin") or {}).get("kind") if isinstance(row.get("origin"), dict) else None
            if isinstance(kind, str) and kind:
                origin = kind
                continue
            text = row_text(row).lstrip()
            if text.startswith(NOT_HUMAN_OPENINGS):
                origin = "peer"
    if corrupt and not parsed:
        raise ValueError(f"the transcript has {len(corrupt)} unreadable user row(s), first at line "
                         f"{corrupt[0]}, and no row that reads, so the turn's origin cannot be judged")
    return origin, corrupt


def describe(origin: str) -> str:
    return {
        "peer": "another session's message",
        "task-notification": "a background task finishing",
    }.get(origin, f"a '{origin}' event")


def main() -> int:
    payload = json.load(sys.stdin)
    if not isinstance(payload, dict):
        raise ValueError("stdin is not a JSON object")
    if payload.get("hook_event_name") != "PreToolUse":
        return 0
    path = payload.get("transcript_path")
    if not path:
        raise ValueError("the payload names no transcript_path, so the turn's origin cannot be read")
    origin, corrupt = turn_origin(Path(path))   # a missing or unreadable transcript raises
    notice = {"systemMessage": f"peer_turn_no_dialog.py: the transcript has {len(corrupt)} unreadable row(s), "
                               f"first at line {corrupt[0]}; the turn's origin was judged from the rows that read. "
                               "Tell the user the transcript looks damaged."} if corrupt else {}
    if origin in ("", "human"):
        if notice:
            print(json.dumps(notice))
        return 0
    print(json.dumps({
        **notice,
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": REASON.format(origin=describe(origin)),
        }
    }))
    return 0


def fail_helper():
    """The shared failure helper, loaded from this folder; a hook that cannot load it still refuses."""
    try:
        spec = importlib.util.spec_from_file_location("_fail", Path(__file__).with_name("_fail.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except Exception as exc:
        print(f"blocked: peer_turn_no_dialog.py could not load _fail.py ({type(exc).__name__}), so it "
              "refuses this call rather than let it through unchecked. Next step: restore _fail.py beside "
              "the hook, or the user switches the hook off in the harness's hook settings until it is fixed.",
              file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:                                  # an error of its own refuses the dialog
        fail_helper().block("peer_turn_no_dialog.py", exc)
