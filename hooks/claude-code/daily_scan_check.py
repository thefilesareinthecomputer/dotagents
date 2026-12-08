#!/usr/bin/env python3
"""SessionStart hook: offer local-security's daily scan until it has run today.

Each session start runs `local-security signatures scan --check` with a deadline:
  - exit 0 (today's scan finished, clean or with findings): prints nothing;
  - exit 1 (not yet today): a systemMessage for the user, and additionalContext asking the agent to
    offer the scan once, at a natural pause, and to take "later" or "no thanks" without asking again
    in that session. The next session asks again until the scan has run;
  - exit 3 with a line starting "signatures scan: ran today but did not finish whole": that line, cleaned of
    control and format characters and capped, as the systemMessage, and fixed additionalContext asking the
    agent to point the user at `local-security doctor` rather than offer a rerun;
  - anything else (a crash, the deadline): a systemMessage saying the check could not run, so a check
    that did not run never reads as a scan that did.
Tool text reaches only the systemMessage, always cleaned; additionalContext is fixed text.
With no `local-security` command on PATH it prints nothing: a station without the tool has nothing to
offer. It never runs the scan itself; the scan reads and reports only, and the user decides when.

Exit 0 on every path: the hook is advisory and never blocks a session.
A check that could not run goes through _fail.report, which shows the user the failure and logs it.

Test inputs are flags, never environment variables: --bin PATH names the command to ask, and
--deadline SECONDS shortens the wait (at most 5). The installed binding passes neither.
"""
from __future__ import annotations

import argparse
import os
import json
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _fail  # noqa: E402

DEADLINE_S = 5.0  # with GRACE_S, under the binding's 10 s hook timeout
GRACE_S = 1.0
SCAN = "local-security signatures scan"
NOT_YET = "signatures scan: not yet today"  # --check's own line; a traceback also exits 1 without it
INCOMPLETE = 3  # --check: today's scan ran but did not finish whole (a gap, a refusal or a failure)
HOOK = "daily_scan_check.py"
BY_HAND = f"run `{SCAN} --check` by hand"
INCOMPLETE_LINE = "signatures scan: ran today but did not finish whole"


def clean(text: str, limit: int) -> str:
    """Tool text for a message: control and format characters (escapes, bidi overrides, tag characters) dropped,
    then capped, so a crafted name in the tool's output cannot restyle or hide text in front of the user."""
    return "".join(ch for ch in text if not unicodedata.category(ch).startswith("C"))[:limit]


def emit(user: str, agent: str | None = None) -> None:
    out: dict = {"systemMessage": user, "suppressOutput": True}
    if agent:
        out["hookSpecificOutput"] = {"hookEventName": "SessionStart", "additionalContext": agent}
    print(json.dumps(out))


def main(argv: list[str]) -> int:
    if os.environ.get("CLAUDE_HOOKS_PROBE") == "1":
        return 0    # a test probe session: no person reads this notice
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--bin")
    parser.add_argument("--deadline", type=float, default=DEADLINE_S)
    args, _ = parser.parse_known_args(argv)
    deadline = min(max(args.deadline, 0.1), DEADLINE_S)
    try:
        sys.stdin.read()  # the hook payload; nothing in it changes the answer
    except OSError:
        pass
    binary = args.bin or shutil.which("local-security")
    if not binary:
        return 0
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import procguard
    try:
        done = procguard.run([binary, "signatures", "scan", "--check"], timeout=deadline, grace=GRACE_S,
                             capture_output=True, text=True, errors="replace", stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        _fail.report(HOOK, f"today's scan could not be checked (no answer in {deadline:g} s)", next_step=BY_HAND)
    except OSError as exc:
        _fail.report(HOOK, f"today's scan could not be checked ({exc.strerror or exc})", next_step=BY_HAND)
    if done.returncode == 0:
        return 0
    if done.returncode == 1 and NOT_YET in done.stdout:
        emit(f"local-security: today's scan hasn't run. Run `{SCAN}` when it suits you, "
             "or tell the agent later or no thanks.",
             f"local-security's daily scan has not run today. At a natural pause, not mid-task, ask the user "
             f"once whether to run `{SCAN}` now (in the background under procguard; it reads and reports only), "
             "later in this session, or not today. Take later or no thanks as the answer for this session and "
             "do not ask again; the next session's start asks again until the scan has run.")
        return 0
    line = next((ln for ln in done.stdout.splitlines() if ln.startswith(INCOMPLETE_LINE)), None)
    if done.returncode == INCOMPLETE and line is not None:
        emit(f"local-security: {clean(line, 300)}",
             "local-security's daily scan ran today but did not finish whole. Tell the user once, at a natural "
             "pause, and offer to run `local-security doctor` to name the cause; do not offer a rerun until the "
             "cause is known.")
        return 0
    reason = (done.stderr or done.stdout).strip().splitlines()[-1:] or [f"exit {done.returncode}"]
    _fail.report(HOOK, f"today's scan could not be checked ({clean(reason[0], 200)})", next_step=BY_HAND)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception as exc:  # advisory: never block a session, but never stay silent either
        _fail.report(HOOK, exc)
