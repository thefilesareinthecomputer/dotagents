#!/usr/bin/env python3
"""Hooks on the page-fetch tool: remember a refusal, and space out requests to one host.
Purpose: remember a host that refused a fetch, space out requests to one host, and refuse a skill marketplace site.
Radius: PreToolUse, PostToolUse and PostToolUseFailure on WebFetch; refuses a fetch to a site in _intake.py's REFUSED_SITES, to a host that refused, or one asked too soon after the last.

Every fetch goes out from the user's own address, so a host that refuses one must not be
asked again. This script is wired on three events of the fetch tool:

  PostToolUse, PostToolUseFailure
      When the result is a 401 or 403, the host is recorded as blocked for the session;
      a 429 or 503 blocks it for one hour (`_web_guard.py`), as this hook reads only the
      status and never a Retry-After header.
  PreToolUse
      A site in REFUSED_SITES (`_intake.py`), or a subdomain of one, is `deny` for the main
      session and a subagent alike: the user ruled those sites out, so there is nothing to ask.
      A blocked host, or a host past its request cap, is refused: `deny` for a subagent,
      `ask` for the main session, where the user rules. Otherwise the call is booked a
      slot at least the minimum delay after the last one to that host and waits for it; a
      wait longer than MAX_WAIT seconds is refused with the time stated. A government or
      military host, in every country form `_web_guard.py` knows, is `deny` for a
      subagent and `ask` for the main session; that rule reads only the address, so it
      holds with no session id. Session state that cannot be used is an error, below.

An approved `ask` does not clear a block: the next call to that host asks again until the
block lifts. Loopback hosts are not tracked. State and its lock are in
`_web_guard.py`. The hook cannot see a fetch made another way (a shell command, a browser
tool); the settings ask before a shell download.

An error of its own (garbage input, a payload with no url, session state that cannot be used)
blocks the call through _fail.block; after the fetch, on PostToolUse and PostToolUseFailure, it
shows a systemMessage through _fail.report instead, since there is no call left to block.
"""
from __future__ import annotations

import importlib.util
import json
import re
import sys
import time
from pathlib import Path

MAX_WAIT = 6.0  # seconds a call may wait for its slot inside the hook
STATUS = re.compile(r"status code (\d{3})")

BLOCKED = (
    "{host} refused an automated request earlier in this session and is blocked {note}. "
    "Make no request to this host while the block holds, do not retry it another way, and "
    "record it as unavailable."
)
CAPPED = (
    "This session has already sent {count} requests to {host}, the per-host limit. Make no "
    "further request to this host; use a source's official API or bulk download if more is "
    "needed, and say so in your reply."
)
STRICT = (
    "{host} is a government or military host. Fetching from it needs the user's yes for a "
    "specific purpose; one request, no retry after a refusal."
)
WAIT = (
    "Requests to {host} are queued {wait:.0f} seconds deep, because several calls are "
    "aimed at it at once. Do not retry now: fetch from this host one page at a time."
)


def sibling(name: str):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + ".py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


EVENT = ""    # the hook event being handled, set once the payload is read; the failure handler needs it


def fail(exc: Exception) -> None:
    """An error of the hook's own. Before the fetch (PreToolUse, or an unreadable payload) it blocks the
    call; after it (PostToolUse, PostToolUseFailure) there is nothing left to block, so it reports."""
    try:
        helper = sibling("_fail")
    except Exception as load_exc:
        print(f"blocked: web_fetch_guard.py could not load _fail.py ({type(load_exc).__name__}), so it "
              "refuses this call rather than let it through unchecked. Next step: restore _fail.py beside "
              "the hook, or the user switches the hook off in the harness's hook settings until it is fixed.",
              file=sys.stderr)
        sys.exit(2)
    if EVENT in ("PostToolUse", "PostToolUseFailure"):
        helper.report("web_fetch_guard.py", exc)
    helper.block("web_fetch_guard.py", exc)


def decision(verdict: str, reason: str) -> None:
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": verdict,
        "permissionDecisionReason": reason,
    }}))


def status_of(payload: dict) -> int:
    """The HTTP status of a fetch. After a call that returned, only the result object's
    own `code` counts: the result's text is the page, and a page that mentions a status
    must not block its host. After a call that failed, the status named in the error."""
    if payload.get("hook_event_name") == "PostToolUseFailure":
        m = STATUS.search(str(payload.get("error") or "")[:2000])
        return int(m.group(1)) if m else 0
    resp = payload.get("tool_response")
    if isinstance(resp, str):
        try:
            resp = json.loads(resp)
        except ValueError:
            return 0
    if isinstance(resp, dict) and isinstance(resp.get("code"), int):
        return resp["code"]
    return 0


def main() -> int:
    global EVENT
    payload = json.load(sys.stdin)
    if not isinstance(payload, dict):
        raise ValueError("stdin is not a JSON object")
    EVENT = str(payload.get("hook_event_name") or "")
    tool_input = payload.get("tool_input")
    url = tool_input.get("url") if isinstance(tool_input, dict) else None
    if not isinstance(url, str):
        raise ValueError("tool_input.url is missing or is not text")
    if EVENT == "PreToolUse":
        intake = sibling("_intake")
        site = intake.refused_site(url)
        if site:        # a deny for the main session too: the user ruled these sites out, so there is nothing to ask
            decision("deny", intake.FETCH_REFUSED.format(site=site))
            return 0
    guard = sibling("_web_guard")
    host = guard.host_of(url)
    sid = guard.session_id(payload)
    if not host or guard.is_local(host):
        return 0
    event = payload.get("hook_event_name")

    if event in ("PostToolUse", "PostToolUseFailure"):
        code = status_of(payload)
        if sid and code in guard.REFUSAL_CODES:
            with guard.locked(sid) as state:
                guard.refuse(state, host, code)
        return 0

    if event != "PreToolUse":
        return 0
    refusal = "deny" if payload.get("agent_id") else "ask"
    # No session id means no session to track; state that cannot be used raises.
    verdict, value, note = "ok", 0.0, ""
    if sid:
        with guard.locked(sid) as state:
            verdict, value = guard.reserve(state, host)
            note = guard.block_note(state, host)
            if verdict == "ok" and value > MAX_WAIT:
                guard.unbook(state, host)     # this call is refused, so its slot goes back
    if verdict == "blocked":
        decision(refusal, BLOCKED.format(host=host, note=note or "(HTTP %d)" % value))
    elif verdict == "cap":
        decision(refusal, CAPPED.format(host=host, count=int(value)))
    elif value > MAX_WAIT:
        decision("deny", WAIT.format(host=host, wait=value))
    else:
        if value > 0:
            time.sleep(value)
        if guard.is_strict(host):
            decision(refusal, STRICT.format(host=host))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:                                  # an error of its own is shown, never silent
        fail(exc)
