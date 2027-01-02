#!/usr/bin/env python3
"""Purpose: Check task budgets, placement, dated spec status and aging.
Radius: Reads local tasks and git history. Reports fixes without editing.

  tasks_lint.py [REPO] [--days N] [--parked-days N]

Active specs (including pending sign-off) and loose files age by last commit
or local modification. Parked specs age by status date and need backlog links.
Exit 0 clean or no tasks folder, 1 findings, 2 usage or git error.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import time
from pathlib import Path

BUDGETS = {"plan.md": 200, "handoff.md": 60}
STATUS = re.compile(r"^\W*status\b.*:", re.I)      # "Status: ..." or "**Status (2026-12-02):** ..."
PENDING = re.compile(r"awaiting (?:(?:the )?user(?:'s)? )?sign-off", re.I)
INACTIVE = re.compile(r"no open build|scope parked|superseded|^\W*status:\s*(?:parked|signed[- ]off)\b", re.I)
DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
DAY = 86400


def git(repo: Path, *args: str) -> str:
    p = subprocess.run(["git", "-c", "core.quotePath=false", "-C", str(repo), *args],
                       capture_output=True, text=True, timeout=30)
    if p.returncode:
        raise RuntimeError(f"git {' '.join(args)} failed: {p.stderr.strip() or p.returncode}")
    return p.stdout


def last_touched(repo: Path, rel: str, dirty: set[str]) -> float:
    """The last commit's time; the file's own modification time when it has uncommitted changes or no
    commit at all (untracked, or in a gitignored tasks/)."""
    out = "" if rel in dirty else git(repo, "log", "-1", "--format=%ct", "--", rel).strip()
    return float(out) if out else (repo / rel).stat().st_mtime


def status_date(spec: Path) -> float | None:
    """The newest date on a Status: line in a spec's first 15 lines, as a time; None when there is none."""
    found = []
    for line in spec.read_text(encoding="utf-8", errors="replace").splitlines()[:15]:
        if STATUS.search(line):
            for text in DATE.findall(line):
                try:
                    found.append(time.mktime(time.strptime(text, "%Y-%m-%d")))
                except ValueError:      # 2026-13-40 has the shape of a date and is not one
                    pass
    return max(found) if found else None


def findings(repo: Path, days: int, parked_days: int = 30) -> list[str]:
    tasks = repo / "tasks"
    out = []
    for name, limit in BUDGETS.items():
        f = tasks / name
        if f.is_file():
            n = len(f.read_text(encoding="utf-8", errors="replace").splitlines())
            if n > limit:
                out.append(f"tasks/{name}: {n} lines, over its budget of {limit}. Next step: move what no longer "
                           "changes what a session does next to tasks/completed/ or tasks/backlog/.")
    entries = git(repo, "status", "--porcelain", "-z", "--untracked-files=all", "--", "tasks").split("\0")
    dirty, skip = set(), False
    for entry in entries:
        if skip or len(entry) < 4:          # a rename's second entry is its old path, with no status
            skip = False
            continue
        dirty.add(entry[3:])
        skip = entry[0] in "RC"
    now = time.time()
    for spec in sorted(tasks.glob("SPEC-*.md")):
        rel = f"tasks/{spec.name}"
        if status_date(spec) is None:
            out.append(f"{rel}: no dated Status: line in its first 15 lines. Next step: add `Status: <what is "
                       "left, in one sentence> (YYYY-MM-DD)` under the Station: line.")
        status = next((line for line in spec.read_text(encoding="utf-8", errors="replace").splitlines()[:15]
                       if STATUS.search(line)), "")
        pending = PENDING.search(status)
        if INACTIVE.search(status) or ("built and verified" in status.lower() and not pending):
            out.append(f"{rel}: inactive spec. Move parked work to tasks/backlog/ and link it in backlog.md. "
                       "Move signed-off or superseded work to tasks/completed/. Confirm sign-off before archiving.")
            continue
        age = (now - last_touched(repo, rel, dirty)) / DAY
        if age > days:
            action = ("Follow up on sign-off. Keep the spec here until the user signs off." if pending else
                      "Verify remaining work, park it with a backlog link, or archive it after sign-off.")
            out.append(f"{rel}: untouched for {int(age)} days. Next step: {action}")
    for f in sorted(p for p in tasks.iterdir() if p.is_file() and not p.name.startswith(".")):
        # what belongs directly in tasks/: the hot files, a standing reference (an all-capitals name such
        # as PUBLISHING.md) and a spec being built. A dated record, request, audit, patch or log does not.
        if f.name in BUDGETS or f.name.startswith("SPEC-") or (f.suffix == ".md" and f.stem == f.stem.upper()):
            continue
        rel = f"tasks/{f.name}"
        age = (now - last_touched(repo, rel, dirty)) / DAY
        if age > days:
            out.append(f"{rel}: a loose file directly in tasks/, untouched for {int(age)} days. Only the plan, the "
                       "handoff, standing references and active specs sit there. Next step: move it to "
                       "tasks/completed/ if its work is done, or to tasks/backlog/ with a backlog.md line if it "
                       "is real and unscheduled, and repoint what names it.")
    backlog = tasks / "backlog"
    index = backlog / "backlog.md"
    listed = index.read_text(encoding="utf-8", errors="replace") if index.is_file() else ""
    for spec in sorted(backlog.glob("SPEC-*.md")):
        rel = f"tasks/backlog/{spec.name}"
        when = status_date(spec)
        if when is None:
            out.append(f"{rel}: parked with no dated Status: line in its first 15 lines. Next step: check the "
                       "spec against the code, then add `Status: <what is built and what is left> "
                       "(YYYY-MM-DD)`; when nothing is left, ask the user to sign it off into tasks/completed/.")
        elif when - now > DAY:
            out.append(f"{rel}: its Status is dated in the future. Next step: correct the date.")
        elif (now - when) / DAY > parked_days:
            out.append(f"{rel}: its Status is dated {int((now - when) / DAY)} days ago, past the {parked_days} "
                       "days a spec stays parked without a ruling. Next step: ask the user to rule on it "
                       "(finish it, fold it to tasks/completed/, or drop it) and record the ruling and its "
                       "date on the Status line.")
        if not re.search(r"(?<![A-Za-z0-9_-])" + re.escape(spec.name) + r"(?![A-Za-z0-9_])", listed):
            out.append(f"{rel}: not named in tasks/backlog/backlog.md. Next step: add its line there, naming "
                       "what is left.")
    return out


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Check a repo's tasks/ folder against its own rules.")
    ap.add_argument("repo", nargs="?", default=".", help="repo root (default: the current folder)")
    ap.add_argument("--days", type=int, default=7, help="days a spec in tasks/ may go untouched (default 7)")
    ap.add_argument("--parked-days", type=int, default=30,
                    help="days a parked spec's Status date may age before it needs the user's ruling (default 30)")
    args = ap.parse_args(argv)
    repo = Path(args.repo).resolve()
    if args.days < 1 or args.parked_days < 1:
        ap.error("--days and --parked-days must be 1 or more")
    if repo.name == "tasks" and not (repo / "tasks").is_dir() and any((repo / f).is_file() for f in BUDGETS):
        print(f"tasks_lint: {repo} is a tasks/ folder; checking its repo, {repo.parent}.", file=sys.stderr)
        repo = repo.parent
    if not (repo / "tasks").is_dir():
        print(f"tasks_lint: {repo} has no tasks/ folder; nothing to check.")
        return 0
    try:
        found = findings(repo, args.days, args.parked_days)
    except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
        print(f"tasks_lint: could not check {repo}: {exc}. Next step: run it inside a git repo.", file=sys.stderr)
        return 2
    for line in found:
        print(line)
    specs = len(list((repo / "tasks").glob("SPEC-*.md")))
    parked = len(list((repo / "tasks" / "backlog").glob("SPEC-*.md")))
    print(f"tasks_lint: {len(found)} finding(s) over {specs} spec(s) in tasks/ and {parked} parked in "
          "tasks/backlog/.", file=sys.stderr if found else sys.stdout)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
