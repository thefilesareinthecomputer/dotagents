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

Quoted text, `&&`, `2>&1`, `&>` and a here-document fed to a program never count, and a job the same
command waits for (`a & b & wait`) is not detached. A command longer than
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
LONE_AMP = re.compile(r"(^|[^&|<>0-9])&($|[^&>])")      # `<&0` and `<&-` copy or close an input
OWN_PID = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)=\$!$")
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


def waited_for(toks: list[str], lone: list[int]) -> bool:
    """Whether the command itself waits for every job it put in the background. It does when each
    lone `&` sits outside any parentheses (a job started inside a subshell or a `$(...)` is not this
    shell's to wait for), no backtick is used, and a `wait` follows the last `&` as a command of its
    own at the top level. The wait is bare, or, when the command started one job only, names that
    job's own PID (`$!`, or the variable assigned `$!` right after the `&` and not set again), and
    that job is no pipeline; `wait -n`, another variable and a PID among several jobs wait for less.
    At the top level means:
    after `;`, `&` or a newline, never behind `&&`, `||` or a pipe, and with no exit, exec or
    return before it. Such a command detaches nothing: it ends when its jobs do."""
    if any("`" in t for t in toks):
        return False
    depth, amp_depths, wait_ok = 0, [], False
    punct = [not t.strip(";&|()<>\n") for t in toks]
    named = OWN_PID.match(toks[lone[0] + 1]) if lone[0] + 1 < len(toks) else None
    own = [["$!"]] + ([["$" + named.group(1)], ["${" + named.group(1) + "}"]] if named else [])
    s = lone[0] - 1                     # the one job: a pipeline's earlier stages outlive `wait PID` in zsh
    while s >= 0 and not (punct[s] and (set(toks[s]) & set(";\n") or toks[s] in ("&&", "||", "&"))):
        if punct[s] and "|" in toks[s]:
            own = []
        s -= 1
    for j, t in enumerate(toks):
        if punct[j]:
            for k, ch in enumerate(t):
                if ch == "(":
                    depth += 1
                elif ch == ")":
                    depth -= 1
                elif ch == "&" and j in lone and LONE_AMP.search(t[max(0, k - 1):k + 2] if len(t) > 1 else t):
                    amp_depths.append(depth)
            continue
        if j > lone[-1]:
            if t in ("exit", "exec", "return") and not wait_ok:
                return False
            starts = punct[j - 1] and set(toks[j - 1]) <= set(";&\n") and "&&" not in toks[j - 1]
            if t == "wait" and starts and depth == 0:
                k = j + 1
                while k < len(toks) and not punct[k]:
                    k += 1
                args = toks[j + 1:k]
                if args and args[-1].isdigit() and k < len(toks) and toks[k][:1] in "<>":
                    args.pop()                  # the descriptor of a redirect (`2>/dev/null`)
                again = named and any(toks[x].startswith(named.group(1) + "=") for x in range(lone[0] + 2, j))
                if not args or (len(lone) == 1 and args in own and not (again and args != ["$!"])):
                    wait_ok = True
    return wait_ok and bool(amp_depths) and all(d == 0 for d in amp_depths)


def detacher(text: str, segments, depth: int = 0) -> str:
    """The first token that detaches work, or ''. A command shlex cannot parse
    (bash's $'...' quoting, say) falls back to a plain scan for a lone `&`,
    which may over-match inside quotes but never under-matches. The string a
    shell runs with -c is checked the same way, two levels deep."""
    try:
        # shlex keeps runs of punctuation together, so `(cmd &)` yields `&)`: test each
        # punctuation token for a lone `&` rather than the bare token only.
        toks = tokens(text)
        lone = [i for i, t in enumerate(toks) if not t.strip(";&|()<>\n") and LONE_AMP.search(t)]
        if lone and not waited_for(toks, lone):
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
    paths = sibling("_paths")
    text = paths.heredocs(command)[0]       # a here-document fed to a program is data; one a shell runs stays
    segments = paths.segments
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
