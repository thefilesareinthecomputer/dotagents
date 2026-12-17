#!/usr/bin/env python3
"""commit_tasks - impact questions with independent answers, mined from a repo's commit history.

A commit's message says what change was wanted; the code files it modified are where that change
landed. Each commit that touched 1 to 8 code files still present at HEAD (tests left out) becomes a
question, its message, whose key is those files: which files will this change touch? Merges,
releases, version bumps and dependency updates are skipped, and so is a message that names every key
file. Only git metadata is read (no file contents, no rename detection), so a history fetched
without file contents (`--filter=blob:none`) is enough. Tasks split into `tune` and `holdout` by a
hash of their id.

Usage: commit_tasks.py REPO [REPO ...] --out BATTERY.json [--commits N]

Exit codes: 0 wrote the battery (the count per repo is printed); 1 no commit qualified in any repo;
2 usage, or a folder that is not a git repo.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path

import procguard

CODE = {".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".go", ".rs", ".java", ".kt", ".scala", ".c", ".cc",
        ".cpp", ".h", ".hpp", ".cs", ".rb", ".php", ".swift", ".sh", ".ex", ".exs", ".clj", ".hs"}
SKIP_SUBJECT = re.compile(r"^(merge|release|bump|chore\(deps|chore\(release|build\(deps|revert)"
                          r"|\b(version bump|update dependencies|dependabot)\b", re.I)
MARK = "@kg" + os.urandom(8).hex()   # a boundary no commit message can forge
TEST_PATH = re.compile(r"(^|/)(tests?|__tests__|spec|e2e|fixtures?)/|(^|/)test_|_test[.]|[.]test[.]|[.]spec[.]")


def git(repo: Path, *args: str) -> str:
    r = procguard.run(["git", "-C", str(repo), "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false",
                       "-c", "diff.renames=false", *args], timeout=120, capture_output=True, text=True,
                      env={**os.environ, "GIT_NO_LAZY_FETCH": "1"})   # metadata only: never fetch contents
    if r.returncode != 0:
        raise RuntimeError(f"git {args[0]} failed in {repo}: {' '.join(r.stderr.strip().splitlines()[-1:])}")
    return r.stdout


def tasks_for(repo: Path, commits: int) -> list[dict]:
    present = set(git(repo, "ls-files").splitlines())
    log = git(repo, "log", "--no-merges", "--no-renames", f"-n{commits}", "--name-only",
              f"--pretty=format:{MARK}C%H%n%s%n%b{MARK}F")
    out = []
    for entry in log.split(MARK + "C")[1:]:
        meta, _, files = entry.partition(MARK + "F")
        sha, _, rest = meta.partition("\n")
        subject, _, body = rest.partition("\n")
        if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", sha):
            continue
        if SKIP_SUBJECT.search(subject):
            continue
        key = sorted({f for f in files.split("\n") if f and Path(f).suffix.lower() in CODE
                      and f in present and not TEST_PATH.search(f)})
        text = re.sub(r"(?im)\(#\d+\)|#\d+|https?://\S+|^[\w-]+-by:.*$", " ", f"{subject}\n{body}")
        question = " ".join(re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", text).split())[:400]   # no control bytes from another repo
        # A file the message names is given away, not found: it leaves the key (whole words only).
        named = set(re.findall(r"[a-z0-9]+", re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", question).lower()))
        key = [f for f in key if not set(re.findall(r"[a-z0-9]+", Path(f).stem.lower())) <= named]
        if not 1 <= len(key) <= 8 or len(question.split()) < 4:
            continue
        tid = f"{repo.name}:{sha[:10]}"
        split = "holdout" if int(hashlib.sha1(tid.encode()).hexdigest(), 16) % 3 == 0 else "tune"
        out.append({"id": tid, "repo": repo.name, "split": split, "question": question, "commit": sha,
                    "key": {"type": "covers", "match": "path", "items": key},
                    "oracle": {"tool": ["search", question]}})
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="commit_tasks.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("repos", nargs="+", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--commits", type=int, default=200, help="commits to read per repo (default 200)")
    a = ap.parse_args(argv)
    bad = [r for r in a.repos if not (r / ".git").exists()]
    if bad:
        print(f"commit_tasks: {bad[0]} is not a git repo; name repo folders", file=sys.stderr)
        return 2
    tasks = []
    for repo in a.repos:
        try:
            mine = tasks_for(repo.resolve(), a.commits)
        except RuntimeError as exc:
            print(f"commit_tasks: {exc}; skipped", file=sys.stderr)
            continue
        print(f"{repo.name}: {len(mine)} task(s), {sum(t['split'] == 'holdout' for t in mine)} holdout")
        tasks += mine
    if not tasks:
        print("commit_tasks: no commit qualified in these repos", file=sys.stderr)
        return 1
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps({"name": "commit-impact", "tasks": tasks}, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {len(tasks)} task(s) to {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
