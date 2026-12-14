#!/usr/bin/env python3
"""Purpose: no shell command detaches work from the session, where nothing would stop or report it.
Radius: PreToolUse on Bash; it reads the command and refuses it or lets it through.

A detached process outlives the session with nothing to stop or report it; that is how a
forgotten benchmark held a CPU core for 40 hours. A `run_in_background` command is tracked by
the harness as a task, so it passes in any form (wrapping it in procguard is optional, and the
reaper reports anything left running).

No command, foreground or background, may detach work from the session itself: a lone
   `&` operator, or `nohup`, `setsid`, `disown` or `daemonize` as a program, including
   inside the string an `sh`, `bash` or `zsh` runs with `-c`. A command shlex cannot parse
   falls back to a plain scan for a lone `&`.

Quoted text, `&&`, `2>&1`, `&>` and here-document bodies never count. A command longer than
MAX_COMMAND characters is not parsed but scanned for a lone `&` and the detacher names. Exit 2 with the reason on stderr
to refuse; exit 0 otherwise. An error of its own (unreadable input, a missing companion file) refuses the call through
_fail.block, since a guard that cannot check must not let the call through. This guards the honest case: an alias, a
variable, `eval` or a script file that detaches is not seen, and the reaper reports what
gets through.
"""
from __future__ import annotations

import importlib.util
import json
import re
import shlex
import sys
from pathlib import Path

MAX_COMMAND = 32_000
DETACHERS = {"nohup", "setsid", "disown", "daemonize"}
SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
LONE_AMP = re.compile(r"(^|[^&|>0-9])&($|[^&>])")
REASON_DETACH = ("Blocked: `{what}` detaches work from this session, so nothing would stop it or report "
                 "it. Use the Bash tool's run_in_background instead.")


def sibling(name: str):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + ".py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def fail_helper():
    """The shared failure helper; a hook that cannot load it still refuses the call."""
    try:
        return sibling("_fail")
    except Exception as exc:
        print(f"blocked: background_guard.py could not load _fail.py ({type(exc).__name__}), so it refuses "
              "this call rather than let it through unchecked. Next step: restore _fail.py beside the "
              "hook, or the user switches the hook off in the harness's hook settings until it is fixed.",
              file=sys.stderr)
        sys.exit(2)


def read_event():
    """The event on stdin. A payload that is not a JSON object is an error, not a call to skip."""
    payload = json.loads(sys.stdin.read())
    if not isinstance(payload, dict):
        raise ValueError("stdin is not a JSON object")
    return sibling("_input").parse_event(payload)


def tokens(command: str) -> list[str]:
    lex = shlex.shlex(command, posix=True, punctuation_chars=";&|()<>\n")
    lex.whitespace_split = True
    lex.whitespace = lex.whitespace.replace("\n", "")
    return list(lex)


def detacher(text: str, segments, depth: int = 0) -> str:
    """The first token that detaches work, or ''. A command shlex cannot parse
    (bash's $'...' quoting, say) falls back to a plain scan for a lone `&`,
    which may over-match inside quotes but never under-matches. The string a
    shell runs with -c is checked the same way, two levels deep."""
    try:
        # shlex keeps runs of punctuation together, so `(cmd &)` yields `&)`: test each
        # punctuation token for a lone `&` rather than the bare token only.
        if any(LONE_AMP.search(t) for t in tokens(text) if not t.strip(";&|()<>\n")):
            return "&"
    except ValueError:
        if LONE_AMP.search(text):
            return "&"
    for words in segments(text):
        own = [w for w in words if not ASSIGNMENT.match(w)]
        if not own:
            continue
        prog = own[0].rsplit("/", 1)[-1]
        if prog in DETACHERS:
            return prog
        if prog in SHELLS and "-c" in own[1:-1] and depth < 2:
            inner = detacher(own[own.index("-c") + 1], segments, depth + 1)
            if inner:
                return inner
    return ""


def check(command: str) -> str:
    if not command:
        return ""
    if len(command) > MAX_COMMAND:          # too long to parse in the hook's budget: scan instead
        named = re.search(r"\b(nohup|setsid|disown|daemonize)\b", command)
        if named or LONE_AMP.search(command):
            return REASON_DETACH.format(what=named.group(1) if named else "&")
        return ""
    text = sibling("deny_debugger_attach").without_heredocs(command)
    segments = sibling("guard_git_bypass").segments
    what = detacher(text, segments)
    return REASON_DETACH.format(what=what) if what else ""


def main() -> int:
    ev = read_event()
    if ev.tool_class != "shell" or not ev.command:
        return 0
    reason = check(ev.command)
    if not reason:
        return 0
    print(reason, file=sys.stderr)
    return 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:                                  # an error of its own refuses the call
        fail_helper().block("background_guard.py", exc)
