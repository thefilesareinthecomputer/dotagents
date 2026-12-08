#!/usr/bin/env python3
"""Failure reporting for hooks: no hook fails open, and no failure is silent.

A hook that cannot finish its own work has two possible endings, chosen by what the hook is:

- A guard (it can block a call) that cannot complete its check blocks the call: `block()` names the
  hook, says what went wrong and how to recover, and exits 2. Every harness reads exit 2 from a
  PreToolUse hook as a block, and shows the reason to the agent.
- A hook that only reports (SessionStart, UserPromptSubmit, an advisory PreToolUse or PostToolUse,
  SessionEnd) shows the failure instead of staying quiet: `report()` prints a `systemMessage`, which
  the user sees, and exits 0, since a broken notice must not stop the session. SessionEnd output
  reaches no one, so every `report()` is also appended to the failure log, and `unread()` hands a
  SessionStart hook the entries it has not shown yet.

A hook whose work does not apply to a call (another tool, no match) still exits 0 in silence; that is
the documented behavior, not a failure. Stdlib only, Python 3.9 or newer.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import NoReturn

LOG = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "agent-hooks" / "failures.log"
SEEN = LOG.with_name("failures.seen")
RECOVERY = ("fix the hook, or the user switches it off in the harness's hook settings until it is fixed; "
            "never retry the call another way")


def _printable(text: str) -> str:
    """Control and format characters out, so error text that quotes a crafted name cannot restyle
    or hide what the user and the agent read."""
    return "".join(ch if ch.isprintable() else " " for ch in text)


def _describe(error: object) -> str:
    if isinstance(error, BaseException):
        text = _printable(str(error).strip())
        return f"{type(error).__name__}: {text[:200]}" if text else type(error).__name__
    return _printable(str(error))[:300]


def _log(hook: str, kind: str, what: str) -> None:
    """Append one line; a log that cannot be written is said on stderr, the one channel left."""
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "hook": hook, "kind": kind,
                                 "what": what}) + "\n")
    except OSError as exc:
        print(f"{hook}: could not write the hook failure log {LOG}: {exc}", file=sys.stderr)


def block(hook: str, error: object, *, recovery: str = RECOVERY) -> NoReturn:
    """A guard that could not complete its check: block the call, say why and how to recover."""
    what = _describe(error)
    _log(hook, "blocked", what)
    print(f"blocked: {hook} could not check this call ({what}), so it refuses it rather than let it "
          f"through unchecked. Next step: {recovery}.", file=sys.stderr)
    sys.exit(2)


def report(hook: str, error: object, *, next_step: str = "tell the user; the hook needs fixing") -> NoReturn:
    """A reporting hook that failed: show it to the user, log it, and let the session go on."""
    what = _describe(error)
    _log(hook, "failed", what)
    print(json.dumps({"systemMessage": f"{hook} failed and did not do its job ({what}). Next step: {next_step}.",
                      "suppressOutput": True}))
    sys.exit(0)


def unread() -> list[dict]:
    """Failure-log entries not yet shown by a SessionStart hook, oldest first; marks them shown.

    Never raises: a log or marker it cannot read or write comes back as an entry saying so, since
    the caller is the one place these failures reach the user. A log shorter than the marker (it was
    truncated or rotated) is read from its start."""
    try:
        lines = LOG.read_text(encoding="utf-8", errors="replace").splitlines()
    except FileNotFoundError:
        return []
    except OSError as exc:
        return [{"hook": "_fail.py", "kind": "unreadable", "what": f"the failure log {LOG} cannot be read: {_describe(exc)}"}]
    try:
        seen = int(SEEN.read_text(encoding="utf-8").strip() or 0)
    except (FileNotFoundError, ValueError):
        seen = 0
    except OSError as exc:
        return [{"hook": "_fail.py", "kind": "unreadable", "what": f"the shown-marker {SEEN} cannot be read: {_describe(exc)}"}]
    if seen > len(lines) or seen < 0:
        seen = 0
    entries = []
    for line in lines[seen:]:
        try:
            entry = json.loads(line)
        except ValueError:
            entry = None
        if not isinstance(entry, dict):           # a cut-off, hand-edited or foreign line
            entry = {"hook": "?", "kind": "unreadable", "what": _printable(line[:200])}
        entries.append(entry)
    try:
        SEEN.write_text(str(len(lines)), encoding="utf-8")
    except OSError as exc:
        entries.append({"hook": "_fail.py", "kind": "unwritable",
                        "what": f"the shown-marker {SEEN} cannot be written, so these may show again: {_describe(exc)}"})
    return entries
