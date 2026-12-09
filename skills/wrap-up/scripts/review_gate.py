#!/usr/bin/env python3
"""Stop the closeout review from looping: a review settled once is not run again.

    python3 review_gate.py check                  # exit 0 PASS, exit 1 REVIEW plus what changed
    python3 review_gate.py close findings.json    # exit 1 while any finding is open

Exit 2 is a usage error, an unreadable findings file, or a git command that failed: nothing
is recorded and nothing passes.

`close` runs once, after every finding of the one review is fixed or dismissed. It
records the staged set and the working tree (tracked and untracked files, ignored
ones excepted) in the repo's git directory. `check` compares both with that record:

  PASS     nothing changed since the close; skip the review and the fixes
  REVIEW   lists the files changed since the close, or says no review was closed

The findings file is a JSON list of {"finding", "status", "reason"}, `[]` when the
review found nothing or was skipped. A status of "fixed" or "dismissed" settles a
finding; a dismissal needs a reason.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

STATE_NAME = "wrap-up-review.json"
SETTLED = {"fixed", "dismissed"}


def git(*args: str, env: dict | None = None) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, timeout=120,
                          check=True, env=env).stdout.strip()


def state_path() -> Path:
    return Path(git("rev-parse", "--absolute-git-dir")) / STATE_NAME


def tree_now() -> str:
    """Hash the whole working tree through a throwaway index; the real index is untouched."""
    index = Path(git("rev-parse", "--absolute-git-dir")) / "index"
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp) / "index"
        if index.exists():
            shutil.copy2(index, scratch)
        env = {**os.environ, "GIT_INDEX_FILE": str(scratch)}
        # `git add` skips a tracked file marked assume-unchanged or skip-worktree, so an edit to
        # one would not change the hash. Both marks are cleared, in the throwaway index only.
        # `ls-files -v` tags an assume-unchanged entry in lower case and a skip-worktree one `S`.
        # Both commands work on the folder they run in, so they run at the top of the tree.
        top = git("rev-parse", "--show-toplevel")
        marked = [entry[2:] for entry in git("-C", top, "ls-files", "-v", "-z", env=env).split("\0")
                  if entry[:1].islower() or entry[:1] == "S"]
        # one call per mark: given both options at once, update-index applies only the first
        for unmark in ("--no-assume-unchanged", "--no-skip-worktree") if marked else ():
            subprocess.run(["git", "-C", top, "update-index", unmark, "-z", "--stdin"], input="\0".join(marked) + "\0",
                           capture_output=True, text=True, timeout=120, check=True, env=env)
        # The hash must come from each file's content, not from its size and times, which an edit
        # can leave as they were. git compares content for any entry not older than its index
        # file, so the throwaway index is dated to the start of the clock and every entry is.
        # A repo with no index yet has no entries to compare, and the add hashes every file.
        if scratch.exists():
            os.utime(scratch, (1, 1))
        # No file-watcher's word for what changed, and paths outside a sparse checkout included.
        git("-C", top, "-c", "core.fsmonitor=false", "add", "-A", "--sparse", env=env)
        return git("write-tree", env=env)


def open_findings(path: str) -> list[str]:
    items = json.loads(Path(path).read_text())
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        raise ValueError("expected a JSON list of objects")
    problems = []
    for item in items:
        name = str(item.get("finding", "?"))
        status = item.get("status")
        if status not in SETTLED:
            problems.append(f"open: {name}")
        elif status == "dismissed" and not str(item.get("reason", "")).strip():
            problems.append(f"dismissed without a reason: {name}")
    return problems


def check() -> int:
    state = state_path()
    if not state.exists():
        print("REVIEW: no review has been closed in this repo")
        return 1
    record = json.loads(state.read_text())
    closed, now = record.get("tree", ""), tree_now()
    staged_same = record.get("index") == git("write-tree")
    if now == closed and staged_same:
        print("PASS: nothing changed since the review was closed; skip the review")
        return 0
    try:
        changed = git("diff", "--name-only", closed, now).splitlines()
    except subprocess.CalledProcessError:
        print("REVIEW: the closed review's record is gone")
        return 1
    print("REVIEW: changed since the review was closed:")
    if not staged_same:
        print("  (the staged set)")
    for name in changed:
        print(f"  {name}")
    return 1


def close(path: str) -> int:
    try:
        problems = open_findings(path)
    except (OSError, ValueError) as e:
        print(f"review_gate: cannot read findings from {path}: {e}; write a JSON list of "
              '{"finding", "status", "reason"} objects ([] for none) and pass its path', file=sys.stderr)
        return 2
    if problems:
        print("NOT CLOSED:")
        for line in problems:
            print(f"  {line}")
        return 1
    record = {"tree": tree_now(), "index": git("write-tree")}
    state_path().write_text(json.dumps(record) + "\n")
    print("CLOSED: the review is settled; do not run it again")
    return 0


def main(argv: list[str]) -> int:
    try:
        if argv[:1] == ["check"] and len(argv) == 1:
            return check()
        if argv[:1] == ["close"] and len(argv) == 2:
            return close(argv[1])
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
        # Never a PASS: the tree could not be hashed, so the review stands as not settled.
        said = " ".join(str(getattr(e, "stderr", "") or "").split())[:300]
        print(f"review_gate: `{' '.join(map(str, e.cmd))[:200]}` failed ({said or type(e).__name__}); nothing was "
              "recorded and no review was passed. Fix what git reports, then run the command again", file=sys.stderr)
        return 2
    print(next(line for line in __doc__.splitlines() if "review_gate.py check" in line), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
