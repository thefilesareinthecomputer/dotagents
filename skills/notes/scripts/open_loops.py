#!/usr/bin/env python3
"""Purpose: Report unfinished local work, mail and handoff issues before closeout.
Radius: Reads local Git tracking state (no fetch), inboxes, handoff and the named spec.

  open_loops.py [--repo PATH]

Report uncommitted and unpushed work, missing upstream, outstanding messages,
invalid Next or State sections and unresolved spec decisions. Record blockers
needing the user's word. Exit 0 clean, 1 findings, 2 usage or verification error.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

AGENT_ROOTS = (".claude", ".agents", ".cursor")
SPEC_NAMED = re.compile(r"tasks/SPEC-[A-Z0-9-]+\.md")
ITEM = re.compile(r"^(?:- )?\*\*")
# An approved spec is explicitly approved, actively building, or queued for build.
APPROVED_STATUS = re.compile(r"^status:\s*(?:approved|building|queued)\b", re.I)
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
        loops.append(f"uncommitted: {plural(len(paths), 'path')} ({shown}): "
                     "identify session changes before any authorized commit")

    branch = git(repo, "symbolic-ref", "--quiet", "--short", "HEAD").stdout.strip()
    if branch:
        upstream = git(repo, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
        if upstream.returncode != 0:
            loops.append(f"unpushed: {branch} has no upstream: confirm the intended remote before any push")
        else:
            ahead = int(git_ok(repo, "rev-list", "--count", "@{u}..HEAD").strip())
            if ahead:
                loops.append(f"unpushed: {branch} is {plural(ahead, 'commit')} ahead of "
                             f"{upstream.stdout.strip()}: leave local unless a push is authorized")
    else:
        loops.append("unpushed: HEAD is detached: identify the intended branch before any push")

    for root in AGENT_ROOTS:
        inbox = repo / root / "inbox"
        if inbox.is_dir():
            unread = [p for p in inbox.glob("*.md") if p.is_file() and p.name != MAIL_GUIDE]
            if unread:
                loops.append(f"mail: {plural(len(unread), 'unprocessed message')} in {root}/inbox: "
                             "report pending mail for agent-mail")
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
    starts on one item, from an approved spec when named, with state shown by command."""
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
    next_item = "\n".join(parts["next"]).strip()
    named = SPEC_NAMED.search(next_item)
    if named:
        loops += spec_loops(repo, named.group(0), next_item)
    for line in parts.get("state", []):
        if line.startswith("- ") and "`" not in line:
            loops.append(f"handoff: State line names no command ({line.strip()}): show it by a command, or close it now")
    return loops


def spec_loops(repo: Path, rel: str, next_item: str) -> list[str]:
    spec = repo / rel
    if not spec.is_file():
        return [f"handoff: Next names {rel}, which does not exist: fix the pointer"]
    # The authoring tool owns requirement checks. Handoff reads the recorded decision.
    status = next((ln.strip() for ln in spec.read_text(encoding="utf-8").splitlines() if ln.startswith("Status:")), "")
    if re.match(r"Status:\s*built(?: and verified)?[,;]\s*awaiting (?:(?:the )?user(?:'s)? )?sign-off", status, re.I):
        if "sign-off" in next_item.splitlines()[0].lower() and "/build" not in next_item.lower():
            return []
        return [f"handoff: {rel} is built. Name the pending sign-off in Next instead of starting another build."]
    if not APPROVED_STATUS.match(status) or NOT_ALL_APPROVED.search(status):
        return [f"handoff: {rel} is not approved ({status or 'no Status line'}): ask the user now, "
                "or name it in Next as the decision that blocks it"]
    return []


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
    except (CheckError, subprocess.TimeoutExpired, OSError, UnicodeError) as exc:
        print(f"open_loops: could not verify: {exc}; fix that and run it again", file=sys.stderr)
        return 2
    if not loops:
        print("no open loops")
        return 0
    print("\n".join(loops))
    return 1


if __name__ == "__main__":
    if sys.platform == "win32":
        for stream in (sys.stdout, sys.stderr):
            stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
