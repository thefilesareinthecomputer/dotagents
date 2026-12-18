#!/usr/bin/env python3
"""PreToolUse guard - a brief or message that claims the user's approval must quote the user.
Purpose: stop an agent from handing a subagent or a peer session an approval the user never gave.
Radius: PreToolUse on Agent and SendMessage; reads the payload and the session transcript; appends
one line per decision to agent-hooks/guard_quoted_approval.log; never edits anything.

Why: a model is known to fabricate the user's approval, and a subagent or peer that reads "the user
approved X" acts on it as if the user had said so. So an Agent prompt or a SendMessage message that
says the user approved, said, asked for, wants, chose or ruled something must quote, in double quotes
(straight or curly), at least 12 characters the user typed in this session. The user's words are the
typed user rows of the session transcript at `transcript_path`: never a tool result, a system reminder,
a hook's feedback, a task notice, a peer's message (marked meta) or a compaction summary, which the
model writes. A claim with no such quote is `unquoted-approval`.

Record-only (standard H5.3): no existing hook reads `transcript_path` or SendMessage's text, so this
guard logs the ask it would make and lets the call through. RECORD_ONLY goes to False, and the
contract's `record_only` comes out, after the log has been read against real traffic, on the user's word.

Threat: honest-case. Out of its reach: a claim worded another way ("we agreed", "as discussed"), a
quote taken out of its context, and a brief written to a file that the subagent then reads.
An error of its own blocks the call through _fail.block. Stdlib only, Python 3.9 or newer.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
import time
from pathlib import Path

HOOK = "guard_quoted_approval.py"
RECORD_ONLY = True
STATE = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "agent-hooks"
LOG = STATE / "guard_quoted_approval.log"
LOG_MAX_BYTES, LOG_KEEP_LINES = 256 << 10, 500
TEXT_KEY = {"Agent": "prompt", "SendMessage": "message"}
CLAIM = re.compile(r"\b(?:the user(?:'s)? (?:approv\w*|said|says|asked|wants|confirmed|agreed|decided|chose|ruled|gave"
                   r"|okay\w*|signed off)|approved by the user|user(?:'s)? (?:approval|go-ahead|sign-off)"
                   r"|per the user|on the user's (?:word|yes|say))", re.I)
QUOTE = re.compile(r'"([^"\n]{12,})"')
NOT_TYPED = ("Stop hook feedback", "<task-notification>", "<system-reminder>", "<command-", "Caveat:", "[Request interrupted")
REMEDY = ("quote, in double quotes, what the user typed in this session that gives it, or drop the claim and ask"
          " the user")


def fail_helper():
    """The shared failure helper, loaded from this folder; a hook that cannot load it still refuses."""
    try:
        spec = importlib.util.spec_from_file_location("_fail", Path(__file__).with_name("_fail.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except Exception as exc:
        print(f"blocked: {HOOK} could not load _fail.py ({type(exc).__name__}), so it refuses this call rather "
              "than let it through unchecked. Next step: restore _fail.py beside the hook.", file=sys.stderr)
        sys.exit(2)


def norm(text: str) -> str:
    return " ".join(text.replace("“", '"').replace("”", '"').replace("’", "'").replace("‘", "'").split())


def typed(transcript: str) -> str:
    """Everything the user typed in the session, normalized and joined. A user row that carries a
    tool result, is marked meta, or opens with harness text is not the user's."""
    if not Path(transcript).is_file():
        raise ValueError(f"the session transcript {transcript} is not a readable file")
    said = []
    with open(transcript, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if '"user"' not in line or '"tool_result"' in line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if not isinstance(row, dict) or row.get("type") != "user" or row.get("isMeta") \
                    or row.get("isCompactSummary") or row.get("isVisibleInTranscriptOnly"):
                continue
            content = (row.get("message") or {}).get("content")
            text = content if isinstance(content, str) else " ".join(
                str(b.get("text") or "") for b in content if isinstance(b, dict)) if isinstance(content, list) else ""
            if not text.lstrip().startswith(NOT_TYPED):
                said.append(text)
    return norm("\n".join(said))


def decide(payload: dict) -> str | None:
    """The ask's reason text when the call claims the user's approval without quoting them, else None."""
    tool = payload.get("tool_name")
    tool_input = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    text = tool_input.get(TEXT_KEY.get(tool, ""))
    if not isinstance(text, str):
        return None
    claim = CLAIM.search(text)
    if not claim:
        return None
    quotes = [norm(q) for q in QUOTE.findall(norm(text)) if q.strip()]
    transcript = payload.get("transcript_path")
    if quotes and (not isinstance(transcript, str) or not transcript):
        raise ValueError("the payload names no session transcript, so the user's words cannot be read")
    if quotes:                                      # only a quote needs the user's words to check it against
        words = typed(transcript)
        if any(q in words for q in quotes):
            return None
    return (f"{HOOK}: this {tool} says \"{claim.group(0)}\" but quotes nothing the user typed in this session"
            f" (unquoted-approval). Next step: {REMEDY}.")


def log(tool: str) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    if LOG.is_file() and LOG.stat().st_size > LOG_MAX_BYTES:
        kept = LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-LOG_KEEP_LINES:]
        part = LOG.with_name(f"{LOG.name}.{os.getpid()}.part")
        part.write_text("\n".join(kept) + "\n", encoding="utf-8")
        os.replace(part, LOG)
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "reason": "unquoted-approval", "tool": tool,
                             "would": "ask" if RECORD_ONLY else "asked"}) + "\n")


def main() -> int:
    try:
        payload = json.loads(sys.stdin.read())
        if not isinstance(payload, dict):
            raise ValueError("stdin is not a JSON object")
        if payload.get("hook_event_name") != "PreToolUse" or payload.get("tool_name") not in TEXT_KEY:
            return 0
        why = decide(payload)
        if why is None:
            return 0
        log(str(payload["tool_name"]))
        if not RECORD_ONLY:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask",
                                                     "permissionDecisionReason": why}}))
        return 0
    except Exception as exc:                                # an error of its own refuses the call
        fail_helper().block(HOOK, exc)


if __name__ == "__main__":
    sys.exit(main())
