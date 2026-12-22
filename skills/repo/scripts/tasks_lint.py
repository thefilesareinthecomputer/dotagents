#!/usr/bin/env python3
"""Check a repo's tasks/ folder against the layout's lifecycle rules (references/layout.md), plus a dated
Status line on every spec.

  tasks_lint.py [REPO] [--days N] [--parked-days N]

Findings, one line each on stdout, exit 1 when there is any:
  - tasks/plan.md over 200 lines, tasks/handoff.md over 60 (the hot-file budgets)
  - a tasks/SPEC-*.md with no `Status:` line carrying a date (YYYY-MM-DD) in its first 15 lines
  - a tasks/SPEC-*.md untouched for N days (default 7): a spec directly in tasks/ claims it is being
    built this week, so a stale one belongs in tasks/backlog/ or tasks/completed/
  - any other file directly in tasks/ (a dated record, request, audit, patch or log) untouched for N
    days: it belongs in tasks/completed/ or tasks/backlog/
  - a parked tasks/backlog/SPEC-*.md with no dated `Status:` line, so nothing says what is built and
    what is left; one whose Status date is more than --parked-days old (default 30), which needs the
    user's ruling (finish, fold or drop); and one tasks/backlog/backlog.md does not name
Parking a spec is not an exit from the checks: a parked spec leaves them only by being finished and
folded to tasks/completed/, or dropped, on the user's word.
"Touched" is the file's last commit, or its modification time when it has uncommitted changes or no
commit (untracked, or a gitignored tasks/).
A repo with no tasks/ folder has nothing to check: it says so and exits 0. Given a tasks/ folder itself
(it holds plan.md or handoff.md), it says so and checks that folder's repo.
Exit 0 clean, 1 findings, 2 usage or a git error. Stdlib only, Python 3.9 or newer.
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
# A Status line that says nobody is building the spec: it is finished, parked or replaced.
NOT_BEING_BUILT = re.compile(r"built and verified|no open build|scope parked|superseded|awaiting (?:the )?user(?:'s)? sign-off"
                             r"|awaiting sign-off", re.I)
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
        said = next((line for line in spec.read_text(encoding="utf-8", errors="replace").splitlines()[:15]
                     if STATUS.search(line) and NOT_BEING_BUILT.search(line)), None)
        if said:
            out.append(f"{rel}: its own Status line says it is finished, parked or replaced, and a spec in tasks/ "
                       "is one being built this week. Next step: if it is built, check its acceptance commands, "
                       "ask the user for the sign-off now and fold it to tasks/completed/SPEC-<NAME>-YYYY-MM-DD.md; "
                       "if it is parked, move it to tasks/backlog/ with a backlog.md line.")
            continue
        age = (now - last_touched(repo, rel, dirty)) / DAY
        if age > days:
            out.append(f"{rel}: untouched for {int(age)} days, so it is not being built this week. Next step: "
                       "finish it, or park it in tasks/backlog/ with a dated Status line saying what is built "
                       "and what is left and a backlog.md line (parked specs are checked too), or, once signed "
                       "off, fold it to tasks/completed/SPEC-<NAME>-YYYY-MM-DD.md.")
    for f in sorted(p for p in tasks.iterdir() if p.is_file() and not p.name.startswith(".")):
        # what belongs directly in tasks/: the hot files, a standing reference (an all-capitals name such
        # as PUBLISHING.md) and a spec being built. A dated record, request, audit, patch or log does not.
        if f.name in BUDGETS or f.name.startswith("SPEC-") or (f.suffix == ".md" and f.stem == f.stem.upper()):
            continue
        rel = f"tasks/{f.name}"
        age = (now - last_touched(repo, rel, dirty)) / DAY
        if age > days:
            out.append(f"{rel}: a loose file directly in tasks/, untouched for {int(age)} days. Only the plan, the "
                       "handoff, standing references and specs being built sit there. Next step: move it to "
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
