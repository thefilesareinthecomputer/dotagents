#!/usr/bin/env python3
"""PreToolUse hook on the shell: a test run's output is never piped into a filter that can drop it.

A test run piped into head, tail, grep, sed, awk, cut, wc and the like keeps only the lines the
filter lets through, and the lines it drops are the ones that name what failed: unittest prints
each failure's traceback before its summary, and a trimmed run summary loses the failing suites.
Reading a trimmed result costs a full rerun, which is what this hook prevents.

It refuses a command where a test run (`run_all.py`, `python -m unittest`, `python -m pytest`,
`pytest`) is followed in the same pipeline by one of those filters, and names what to run instead:

  python3 tests/run_all.py --failures-only [--only <suite>]   only what failed, full log on disk
  <test command> > /tmp/<name>.log 2>&1                        then read or search the log file

A test run with no filter, or piped into `tee` or `cat`, passes. Quoted text and here-document
bodies never count. This guards the honest case: a runner started through a variable, an alias
or `bash -c "..."` is not seen. Exit 2 with the reason on stderr to refuse; exit 0 otherwise,
including on any error of its own.
"""
from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path

MAX_COMMAND = 32_000
FILTERS = {"head", "tail", "grep", "egrep", "fgrep", "rg", "ug", "ugrep", "sed", "awk", "gawk", "mawk",
           "cut", "wc", "uniq", "tr", "less", "more", "jq"}
# A quote left open runs to the end of the command, so no start position fails and rescans.
QUOTED = re.compile(r"'[^']*(?:'|$)|\"(?:[^\"\\]|\\.)*(?:\"|$)")
STATEMENTS = re.compile(r"\|\||&&|;|\n")
PIPE = re.compile(r"\|&|(?<!\|)\|(?!\|)")
PYTHON = re.compile(r"^python[0-9.]*$")
ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
# Words in front of the program that only start it: shell keywords, wrappers and their options.
LEADERS = {"do", "then", "else", "{", "(", "!", "time", "nice", "command", "exec", "env", "caffeinate"}
PYTHON_VALUE_FLAGS = {"-X", "-W", "-Q"}       # python options that take the next word as a value
REASON = (
    "Blocked: this pipes a test run into `{filt}`, which can drop the lines that name what failed, "
    "and reading a trimmed result costs a full rerun. Run it without the filter instead:\n"
    "  python3 tests/run_all.py --failures-only [--only <suite>]   (only what failed; the full log is on disk)\n"
    "  python3 tests/run_all.py --log <file>                        (every suite's output in that file)\n"
    "or send one suite's whole output to a file and read or search that file:\n"
    "  <test command> > /tmp/<name>.log 2>&1"
)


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
        print(f"blocked: test_output_guard.py could not load _fail.py ({type(exc).__name__}), so it refuses "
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


def command_words(stage: str) -> list[str]:
    """The stage's words from the program it runs on: assignments, shell keywords and starting
    wrappers (`uv run`, `timeout N`, `procguard.py ... --`) are stepped over."""
    words = stage.split()
    i = 0
    while i < len(words):
        w, name = words[i], Path(words[i]).name
        if ASSIGNMENT.match(w) or w in LEADERS:
            i += 1
        elif name == "uv" and i + 1 < len(words) and words[i + 1] == "run":
            i += 2
        elif name == "timeout":
            i += 2                                   # timeout DURATION
        elif PYTHON.match(name) and i + 1 < len(words) and Path(words[i + 1]).name == "procguard.py":
            rest = words[i + 2:]
            i = i + 3 + rest.index("--") if "--" in rest else len(words)
        else:
            break
    return words[i:]


def is_test_run(stage: str) -> bool:
    """True when the stage's program is a test runner: pytest, `python -m unittest|pytest`, or a
    python whose script is run_all.py. A path or a word that only mentions one does not count."""
    words = command_words(stage)
    if not words:
        return False
    name = Path(words[0]).name
    if name in ("pytest", "py.test"):
        return True
    if not PYTHON.match(name):
        return False
    args = iter(words[1:])
    for w in args:
        if w == "-m":
            return next(args, "") in ("unittest", "pytest")
        if w in PYTHON_VALUE_FLAGS:
            next(args, None)
        elif not w.startswith("-"):
            return Path(w).name == "run_all.py"
    return False


def program(stage: str) -> str:
    words = command_words(stage)
    return Path(words[0]).name if words else ""


def check(command: str) -> str:
    """The refusal for a command that pipes a test run into a filter, else "". One pass per
    statement: a filter stage after a test-run stage refuses."""
    if len(command) > MAX_COMMAND:      # main refuses these with a reason; direct callers get no verdict
        return ""
    text = QUOTED.sub("''", sibling("deny_debugger_attach").without_heredocs(command))
    for statement in STATEMENTS.split(text):
        after_run = False
        for stage in PIPE.split(statement):
            if after_run:
                name = program(stage)
                if name in FILTERS:
                    return REASON.format(filt=name)
            if not after_run and is_test_run(stage):
                after_run = True
    return ""


def main() -> int:
    ev = read_event()
    if ev.tool_class != "shell" or not ev.command:
        return 0
    if len(ev.command) > MAX_COMMAND:
        # Policy, not a failure: too long to read in the hook's budget, so it is refused with its reason.
        print(f"Blocked: command too long to check (over {MAX_COMMAND} characters); split it into shorter commands.",
              file=sys.stderr)
        return 2
    reason = check(ev.command)
    if not reason:
        return 0
    print(reason, file=sys.stderr)
    return 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:                                  # an error of its own refuses the call
        fail_helper().block("test_output_guard.py", exc)
