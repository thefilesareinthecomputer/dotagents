#!/usr/bin/env python3
"""PreToolUse hook: a sanitize gate on outbound tool calls; one layer of the station's
Purpose: keep secrets and identifiers out of what leaves through outbound tool calls.
Radius: PreToolUse on WebFetch, WebSearch, Agent and Workflow; refuses a call whose outgoing text holds a blocking finding.
defense in depth, beside the commit gate and the write-time identifier check.

It runs the sanitize skill's detectors (skills/sanitize/scripts/detect.py, the one rule
source, with the station term list) over three outbound calls before they are made:

    WebSearch   the query, with its allowed and blocked domain lists
    WebFetch    the URL
    Agent       the brief, for subagent types that act on the web (`researcher`, any case)

Queries and URLs are also checked after percent-decoding, up to three rounds. A hit is
`ask` in the main session, where the user rules, and `deny` in a subagent. The reason names
the classes found, never a value. The classes are CLASSES below: terms, secrets, personal
shapes, hidden characters, and private host names and MAC addresses, which name a machine.
A brief may name local files, so home paths count only in
queries and URLs. The gate is aimed at accidental disclosure, not deliberate exfiltration.

Not checked: shell fetches (the settings ask before a shell download), MCP tools, other subagent
types, and the fetch tool's prompt, which stays with the model.

The gate does not go quiet when broken or slow: when detect.py cannot load, the term list is
missing or empty, the check runs past its own deadline, or an input has an unexpected shape
or the check raises, the call is `ask` in the main session, where a person can answer, with
the reason, and is blocked through _fail.block (exit 2, naming the hook) in a subagent. A
payload that is not JSON cannot say which it is, so it is blocked. Text longer than the check
allows is refused the same way as a finding (`ask` in the main session, `deny` in a subagent)
with that reason.

The detectors load from this file's own location and the term list from detect.terms_file();
no variable the gate reads redirects either. A leading `--terms-file` exists for the tests only.

Claude Code payloads only (manifest `harnesses`). Stdlib only, Python 3.9.
"""
from __future__ import annotations

import importlib.util
import json
import pathlib
import signal
import sys
from urllib.parse import unquote_plus

HERE = pathlib.Path(__file__).resolve().parent
SANITIZE = HERE.parent / "skills" / "sanitize" / "scripts"
# A host name or MAC address names this machine or one on its network; a search engine or a
# fetched site would log it. A bare IP address is not here: fetching a public address is a
# legitimate call, and the commit gate covers addresses in published text.
CLASSES = {"term", "secret", "email", "phone", "home_path", "work_item", "invisible", "host", "mac_address"}
BRIEF_SKIPS = {"home_path"}
OUTBOUND_AGENTS = {"researcher"}
CEILINGS = {"the search query": 2000, "the fetched URL": 8192, "the subagent brief": 100_000}
DEADLINE = 8          # seconds; under the 10-second hook timeout in settings.json
LABELS = {"term": "a station term", "secret": "a secret", "email": "an email address",
          "phone": "a phone number", "home_path": "a home path", "work_item": "a work-item id",
          "invisible": "hidden characters", "host": "a machine or private host name",
          "mac_address": "a MAC address"}


def load_detect():
    """The engine by exact file path: a missing folder must not import some other module
    that happens to be named `detect`."""
    path = SANITIZE / "detect.py"
    if not path.is_file():
        raise FileNotFoundError("detect.py")
    if str(SANITIZE) not in sys.path:
        sys.path.insert(0, str(SANITIZE))   # detect imports its sibling normalize.py
    spec = importlib.util.spec_from_file_location("detect", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["detect"] = module
    spec.loader.exec_module(module)
    return module


def decision(verdict: str, reason: str) -> None:
    """Print the one decision this run makes; the deadline alarm is cancelled first so it
    cannot add a second."""
    alarm_off = getattr(signal, "alarm", None)
    if alarm_off is not None:
        alarm_off(0)
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": verdict,
        "permissionDecisionReason": reason,
    }}), flush=True)


def outbound(payload: dict) -> tuple[str, str, set[str], bool] | None:
    """(what, text, classes, decode) for a call that sends text off the station, else None."""
    tool = payload.get("tool_name") or ""
    ti = payload.get("tool_input") or {}
    if not isinstance(ti, dict):
        return None
    if tool == "WebSearch":
        parts = [str(ti.get("query") or "")]
        for key in ("allowed_domains", "blocked_domains"):   # sent to the search provider too
            value = ti.get(key)
            if value is None:
                continue
            if not isinstance(value, list) or not all(isinstance(d, str) for d in value):
                raise ValueError(f"unexpected {key}")
            parts += value
        return "the search query", "\n".join(parts), CLASSES, True
    if tool == "WebFetch":
        return "the fetched URL", str(ti.get("url") or ""), CLASSES, True
    if tool == "Agent" and str(ti.get("subagent_type") or "").strip().lower() in OUTBOUND_AGENTS:
        return "the subagent brief", str(ti.get("prompt") or ""), CLASSES - BRIEF_SKIPS, False
    return None


def views(text: str, decode: bool) -> list[str]:
    """The text, plus each round of percent-decoding that changes it (at most three)."""
    out = [text]
    while decode and len(out) < 4:
        nxt = unquote_plus(out[-1])
        if nxt == out[-1]:
            break
        out.append(nxt)
    return out


def main(argv: list[str]) -> int:
    payload = json.loads(sys.stdin.read())      # empty or garbage input raises: the gate reports it
    if not isinstance(payload, dict):
        raise ValueError("stdin is not a JSON object")
    if payload.get("hook_event_name", "PreToolUse") != "PreToolUse":
        return 0
    global REFUSAL
    REFUSAL = refusal = "deny" if payload.get("agent_id") else "ask"
    call = outbound(payload)
    if call is None:
        return 0
    what, text, classes, decode = call

    def overtime(_signum, _frame):
        fail(f"the check on {what} ran past its {DEADLINE}-second deadline")

    alarm = getattr(signal, "SIGALRM", None)
    if alarm is not None:            # Windows has no SIGALRM; the length ceiling still holds there
        signal.signal(alarm, overtime)
        signal.alarm(DEADLINE)
    if len(text) > CEILINGS[what]:
        decision(refusal, f"sanitize gate: {what} is longer than the check allows "
                          f"({CEILINGS[what]} characters). Shorten it and retry.")
        return 0
    detect = load_detect()           # the gate is down: raised, and reported as a block
    detect.take_terms_file(argv[1:])
    terms = detect.read_term_file(detect.terms_file())
    if not terms:
        raise ValueError(f"the station term list is empty, so {what} cannot be checked; restore it (sanitize doctor)")
    if not text:
        return 0
    found = sorted({h.cls for view in views(text, decode) for h in detect.find(view, terms)
                    if h.cls in classes})
    if found:
        decision(refusal, f"sanitize gate: {what} holds "
                          f"{', '.join(LABELS.get(c, c) for c in found)}. "
                          "Rewrite it in general terms and retry.")
    return 0


def fail_helper():
    """The shared failure helper, loaded from this folder; a hook that cannot load it still refuses."""
    try:
        spec = importlib.util.spec_from_file_location("_fail", HERE / "_fail.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except Exception as exc:
        print(f"blocked: sanitize_guard.py could not load _fail.py ({type(exc).__name__}), so it refuses "
              "this call rather than let it through unchecked. Next step: restore _fail.py beside the "
              "hook, or the user switches the hook off in the harness's hook settings until it is fixed.",
              file=sys.stderr)
        sys.exit(2)


REFUSAL = None   # "ask" in the main session, "deny" in a subagent; None until the payload is read


def fail(error) -> None:
    """The gate could not complete its check. In the main session a person is there to answer, so the
    call is `ask` with the reason; in a subagent, or when the payload could not be read, nobody can
    answer, so it is blocked through _fail.block. Either way the call is not let through unchecked."""
    if REFUSAL == "ask":
        what = f"{type(error).__name__}: {error}"[:200] if isinstance(error, BaseException) else str(error)[:200]
        decision("ask", f"sanitize gate (sanitize_guard.py) could not check this call ({what}), so it asks "
                        "rather than let it through unchecked. Restore the detectors and the term list "
                        "(sanitize doctor), then retry.")
        sys.exit(0)
    fail_helper().block("sanitize_guard.py", error)


def guarded_main(argv: list[str]) -> int:
    """main, with any exception turned into a refusal: an exit 1 would let the call through."""
    try:
        return main(argv)
    except Exception as exc:
        fail(exc)


if __name__ == "__main__":  # portable: exempt output is json.dumps, ASCII only
    sys.exit(guarded_main(sys.argv))
