#!/usr/bin/env python3
"""open_loops - name the chores a session must close before it writes its handoff.

Usage:
  open_loops.py [--repo PATH]

Reports, for the repo at PATH (default: the current folder):
  uncommitted  paths git status shows as changed or untracked
  unpushed     commits the branch's upstream lacks, or a branch with no upstream
  mail         unprocessed agent mail: top-level *.md in .claude/, .agents/ or .cursor/ inbox/,
               apart from HOW-TO-AGENT-MAIL.md
  handoff      tasks/handoff.md handing over a chore: a Next section missing or holding more than
               one item, the spec it names missing, failing spec_check or not yet approved, or a
               State line that names no command

It reads the local tracking ref and does not fetch; run `git fetch` first for a current answer.
Each finding names the fix. A loop that must stay open (it needs the user's word) is named in the
handoff with that reason; everything else is closed before the session ends.

Exit codes: 0 no open loops; 1 open loops, one line each on stdout; 2 bad usage, not a git work tree,
or a git command that failed or timed out (the state is unknown, never reported clean).
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

AGENT_ROOTS = (".claude", ".agents", ".cursor")
SPEC_CHECK = Path(__file__).resolve().parents[2] / "spec" / "scripts" / "spec_check.py"
SPEC_NAMED = re.compile(r"tasks/SPEC-[A-Z0-9-]+\.md")
ITEM = re.compile(r"^(?:- )?\*\*")
# A Status line that approves only part of the spec, or holds a proposal, is not an approval.
NOT_ALL_APPROVED = re.compile(r"\b(?:except|proposed|waiting|pending|not yet|draft)\b", re.I)
MAIL_GUIDE = "HOW-TO-AGENT-MAIL.md"


class CheckError(Exception):
    """A check could not run, so the repo's state is unknown, never clean."""


def git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    # core.fsmonitor off: git status never runs a hook program named in the target repo's config
    return subprocess.run(["git", "-c", "core.fsmonitor=false", "-C", str(repo), *args], capture_output=True,
                          text=True, timeout=30)


def git_ok(repo: Path, *args: str) -> str:
    """stdout of a git command that must succeed, unstripped: status lines start with a space."""
    run = git(repo, *args)
    if run.returncode != 0:
        raise CheckError(f"git {' '.join(args)} failed: {run.stderr.strip()}")
    return run.stdout


def plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def find_loops(repo: Path) -> list[str]:
    loops = []
    status = git_ok(repo, "status", "--porcelain", "--untracked-files=all")
    paths = [line[3:] for line in status.splitlines() if line]
    if paths:
        shown = ", ".join(paths[:5]) + (", ..." if len(paths) > 5 else "")
        loops.append(f"uncommitted: {plural(len(paths), 'path')} ({shown}): commit what this session made; "
                     "ask the user about changes it did not make")

    branch = git(repo, "symbolic-ref", "--quiet", "--short", "HEAD").stdout.strip()
    if branch:
        upstream = git(repo, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
        if upstream.returncode != 0:
            loops.append(f"unpushed: {branch} has no upstream: push it with -u, or merge and delete it")
        else:
            ahead = int(git_ok(repo, "rev-list", "--count", "@{u}..HEAD").strip())
            if ahead:
                loops.append(f"unpushed: {branch} is {plural(ahead, 'commit')} ahead of "
                             f"{upstream.stdout.strip()}: push it")
    else:
        loops.append("unpushed: HEAD is detached: check out a branch and push it")

    for root in AGENT_ROOTS:
        inbox = repo / root / "inbox"
        if inbox.is_dir():
            unread = [p for p in inbox.glob("*.md") if p.is_file() and p.name != MAIL_GUIDE]
            if unread:
                loops.append(f"mail: {plural(len(unread), 'unprocessed message')} in {root}/inbox: "
                             "read, act, resolve with agent-mail")
    return loops + handoff_loops(repo)


def sections(text: str) -> dict[str, list[str]]:
    """The note's lines under each `## ` heading, keyed by the heading's first word."""
    out: dict[str, list[str]] = {}
    key = None
    for line in text.splitlines():
        if line.startswith("## "):
            key = (line[3:].split() or [""])[0].lower()
            out[key] = []
        elif key is not None:
            out[key].append(line)
    return out


def handoff_loops(repo: Path) -> list[str]:
    """What the handoff note hands over that the session should have closed: the next session
    starts on one item, from a spec that checks clean and is approved, with state shown by command."""
    note = repo / "tasks" / "handoff.md"
    if not note.is_file():
        return []
    parts = sections(note.read_text(encoding="utf-8"))
    if "next" not in parts:
        return ["handoff: tasks/handoff.md has no Next section: name the one item the next session starts"]
    loops = []
    items = sum(1 for line in parts["next"] if ITEM.match(line))
    if items > 1:
        loops.append(f"handoff: Next holds {items} items: keep one, move the rest to Later")
    named = SPEC_NAMED.search("\n".join(parts["next"]))
    if named:
        loops += spec_loops(repo, named.group(0))
    for line in parts.get("state", []):
        if line.startswith("- ") and "`" not in line:
            loops.append(f"handoff: State line names no command ({line.strip()}): show it by a command, or close it now")
    return loops


def spec_loops(repo: Path, rel: str) -> list[str]:
    spec = repo / rel
    if not spec.is_file():
        return [f"handoff: Next names {rel}, which does not exist: fix the pointer"]
    if not SPEC_CHECK.is_file():
        raise CheckError(f"spec_check.py is not at {SPEC_CHECK}, so {rel} cannot be checked")
    try:
        run = subprocess.run([sys.executable, str(SPEC_CHECK), str(spec)], capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired as exc:
        raise CheckError(f"spec_check.py timed out after 60 seconds on {rel}") from exc
    if run.returncode == 2:
        raise CheckError(f"spec_check.py could not read {rel}: {run.stderr.strip()}")
    loops = []
    if run.returncode != 0:
        first = (run.stdout.strip().splitlines() or [run.stderr.strip()])[0].replace(str(spec), rel)
        loops.append(f"handoff: {rel} fails spec_check: fix it now ({first})")
    status = next((ln.strip() for ln in spec.read_text(encoding="utf-8").splitlines() if ln.startswith("Status:")), "")
    if not status.lower().startswith("status: approved") or NOT_ALL_APPROVED.search(status):
        loops.append(f"handoff: {rel} is not approved ({status or 'no Status line'}): ask the user now, "
                     "or name it in Next as the decision that blocks it")
    return loops


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Name the chores to close before a session hands off.")
    parser.add_argument("--repo", default=".", help="repo to check (default: the current folder)")
    args = parser.parse_args(argv)
    repo = Path(args.repo).resolve()
    try:
        inside = git(repo, "rev-parse", "--is-inside-work-tree") if repo.is_dir() else None
        if inside is None or inside.stdout.strip() != "true":
            print(f"open_loops: {repo} is not a git work tree; pass --repo with a repo's path", file=sys.stderr)
            return 2
        loops = find_loops(Path(git_ok(repo, "rev-parse", "--show-toplevel").strip()))
    except (CheckError, subprocess.TimeoutExpired, OSError) as exc:
        print(f"open_loops: could not verify: {exc}; fix that and run it again", file=sys.stderr)
        return 2
    if not loops:
        print("no open loops")
        return 0
    print("\n".join(loops))
    return 1


if __name__ == "__main__":
    sys.exit(main())
