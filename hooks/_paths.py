"""Shared helper for path guards, copied beside them and never wired: the paths a shell command
names, and one way to normalize a path. A guard matches what a call operates on, never prose.
Stdlib only, Python 3.9 or newer."""
from __future__ import annotations

import os
import re
import shlex

SPLIT = re.compile(r"""[\s'"`(){},;|&<>=:]+""")
CODE_FLAGS = {"-c", "-e", "eval"}
REGEX_VERBS = {"grep", "egrep", "fgrep", "rg"}
REGEX_VALUE_FLAGS = {"-e", "--regexp"}
REGEX_ARG_FLAGS = {"-f", "--file", "-m", "--max-count", "-A", "-B", "-C", "-g", "--glob", "--include", "--exclude", "--exclude-dir"}
SEPARATORS = {";", "|", "&&", "||"}


def norm(path: str, cwd: str) -> str:
    """~ and $HOME expanded, made absolute against cwd, . and .. collapsed lexically (a link is
    never followed, so a path reached through one inside a protected folder stays protected)."""
    home = os.path.expanduser("~")
    for var in ("${HOME}", "$HOME"):
        if path.startswith(var):
            path = home + path[len(var):]
    path = os.path.expanduser(path)
    if not os.path.isabs(path):
        path = os.path.join(cwd or "/", path)
    return os.path.normpath(path)


def shell_paths(command: str, _in_code: bool = False) -> list[str]:
    """Path-like words of a shell command. A quoted argument holding spaces is prose (a commit
    message) unless it follows -c, -e or eval, where it is code and is read the same way.
    Regex pattern operands of grep/rg (and bare regex wildcards inside -c/-e code) are skipped so
    `grep -E '.*' file` is not mistaken for a shell glob, while `cat .*` stays a path."""
    try:
        words = shlex.split(command, posix=True)
    except ValueError:              # an unbalanced quote: fall back to whitespace
        words = command.split()
    out: list[str] = []
    prev = ""
    verb = ""
    need_pattern = False
    skip_next_as_pattern = False
    skip_next_flag_val = False
    for w in words:
        if not _in_code and w in SEPARATORS:
            verb = ""
            need_pattern = False
            skip_next_as_pattern = False
            skip_next_flag_val = False
            prev = w
            continue
        if not _in_code:
            if not verb and not w.startswith("-") and "=" not in w:
                verb = os.path.basename(w)
                need_pattern = verb in REGEX_VERBS
            elif skip_next_as_pattern:
                skip_next_as_pattern = False
                prev = w
                continue
            elif skip_next_flag_val:
                skip_next_flag_val = False
            elif verb in REGEX_VERBS:
                if w in REGEX_VALUE_FLAGS:
                    skip_next_as_pattern = True
                    need_pattern = False
                    prev = w
                    continue
                if w in REGEX_ARG_FLAGS:
                    skip_next_flag_val = True
                    prev = w
                    continue
                if need_pattern and not w.startswith("-"):
                    need_pattern = False
                    prev = w
                    continue
        if any(c.isspace() for c in w):
            if prev in CODE_FLAGS:
                out += shell_paths(w, _in_code=True)
        else:
            parts = [p for p in SPLIT.split(w) if p]
            if _in_code:
                parts = [p for p in parts if p not in (".*", ".*?")]
            out += parts
        prev = w
    return out
