"""Shared helper for path guards, copied beside them and never wired: the paths a shell command
names, and one way to normalize a path. A guard matches what a call operates on, never prose.
Stdlib only, Python 3.9 or newer."""
from __future__ import annotations

import os
import re
import shlex

SPLIT = re.compile(r"""[\s'"`(){},;|&<>=:]+""")
CODE_FLAGS = {"-c", "-e", "eval"}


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


def shell_paths(command: str) -> list[str]:
    """Path-like words of a shell command. A quoted argument holding spaces is prose (a commit
    message) unless it follows -c, -e or eval, where it is code and is read the same way."""
    try:
        words = shlex.split(command, posix=True)
    except ValueError:              # an unbalanced quote: fall back to whitespace
        words = command.split()
    out: list[str] = []
    prev = ""
    for w in words:
        if any(c.isspace() for c in w):
            if prev in CODE_FLAGS:
                out += shell_paths(w)
        else:
            out += [p for p in SPLIT.split(w) if p]
        prev = w
    return out
