#!/usr/bin/env python3
"""repo-history: a repo's git history for an answer-run trial, through three fixed commands.

    repo-history log [PATH]          commits (newest first, at most 200) with the files each changed
    repo-history show REV[:PATH]     one commit's message and diff, or a file as it was at REV
    repo-history blame PATH [REV]    who last changed each line of PATH

A trial's agent gets this instead of git: git's own flags include ones that write files
(`--output`) and its argument parsing has corners that turn a path into an option, so no flag is
passed through at all. Every argument is a revision or a path, none may start with `-`, and the
git command line is built here, with `--` before every path. git runs with no user or system
config, no pager, no hooks, and no external diff or textconv program.

Exit codes: git's own; 2 when the command or an argument is refused (the message says the form).
Stdlib only.
"""
from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import procguard  # noqa: E402
from answer_eval import clean_git_env  # noqa: E402

USAGE = "repo-history log [PATH] | show REV[:PATH] | blame PATH [REV]"
REV = re.compile(r"[A-Za-z0-9][A-Za-z0-9_./~^@{}-]*")   # HEAD~3, main, a1b2c3d, v1.2^, HEAD@{2}
SAFE = ["--no-pager", "-c", "core.attributesFile=/dev/null", "-c", "core.hooksPath=/dev/null",
        "-c", "core.fsmonitor=false"]


def command(args: list[str]) -> list[str] | None:
    """git's arguments for one repo-history call, or None when it is not one of the three forms."""
    if not args or any(a.startswith("-") or not a for a in args):
        return None
    sub, rest = args[0], args[1:]
    if sub == "log" and len(rest) <= 1:
        return ["log", "-n200", "--date=short", "--format=%h %ad %an%n    %s", "--name-status",
                "--no-ext-diff", "--no-textconv", "--", *rest]
    if sub == "show" and len(rest) == 1:
        rev, _, path = rest[0].partition(":")
        if not REV.fullmatch(rev) or path.startswith("-"):
            return None
        return ["show", "--stat", "--patch", "--no-ext-diff", "--no-textconv", rest[0]]
    if sub == "blame" and len(rest) in (1, 2):
        if len(rest) == 2 and not REV.fullmatch(rest[1]):
            return None
        return ["blame", "--no-textconv", *rest[1:], "--", rest[0]]
    return None


def main(argv: list[str]) -> int:
    args = command(argv)
    if args is None:
        print(f"repo-history: use {USAGE}; arguments are revisions and paths, none starting with -",
              file=sys.stderr)
        return 2
    git = shutil.which("git")
    if git is None:
        print("repo-history: git is not installed", file=sys.stderr)
        return 2
    r = procguard.run([git, *SAFE, *args], env=clean_git_env(), timeout=120, capture_output=True, text=True)
    sys.stdout.write(r.stdout)
    sys.stderr.write(r.stderr)
    return r.returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
