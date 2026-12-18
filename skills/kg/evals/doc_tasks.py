#!/usr/bin/env python3
"""doc_tasks - questions with independent answers, mined from a repo's own docs.

A markdown passage that links to a source file in the same repo, or names its path in backticks, is a description of what that file
does, written by the repo's authors. Each such passage, with its links and code spans removed,
becomes a question; the linked file is its key. A passage that names the file (its stem, or all of
its words) gives the answer away and is dropped. Tasks split into `tune` and `holdout` by source document.
Within a repo, identical questions with conflicting answers go into the excluded list for review.

Usage: doc_tasks.py REPO [REPO ...] --out BATTERY.json [--min-words N]

Exit codes: 0 wrote the battery (the count per repo is printed); 1 no task was found in any repo;
2 usage, or a repo that is not a folder.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path

CODE = {".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".go", ".rs", ".java", ".kt", ".scala", ".c", ".cc",
        ".cpp", ".h", ".hpp", ".cs", ".rb", ".php", ".swift", ".sh", ".sql", ".ex", ".exs", ".clj", ".hs"}
SKIP = {".git", "node_modules", "vendor", "third_party", "dist", "build", "target", ".venv", "venv"}
LINK = re.compile(r"\[([^\]]{0,500})\]\(\s*<?([^)\s>#]+)(?:#[^)\s>]*)?>?(?:\s+\"[^\"]*\")?\s*\)")
CHANGELOG = re.compile(r"(?i)^(changelog|changes|history|release[_-]?notes?|news)")
GITHUB_BLOB = re.compile(r"^https://github\.com/[^/]+/([^/]+)/(?:blob|tree)/[^/]+/(.+)$")


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text).lower())


def passages(lines: list[str]):
    """Paragraphs and list items, each with the text of the heading above it."""
    heading, buf, in_fence = "", [], False
    for line in lines + [""]:
        if line.lstrip().startswith(("```", "~~~")):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if line.startswith("#"):
            if buf:
                yield heading, " ".join(buf)
            heading, buf = line.lstrip("#").strip(), []
        elif not line.strip() or re.match(r"^\s*([-*+]|\d+\.)\s", line) or line.lstrip().startswith("|"):
            if buf:
                yield heading, " ".join(buf)
            buf = [line.strip()] if line.strip() else []
        else:
            buf.append(line.strip())


def tasks_for(repo: Path, min_words: int, excluded: list | None = None) -> list[dict]:
    repo = repo.resolve()
    out, seen = [], set()
    for folder, dirs, names in os.walk(repo):
        dirs[:] = sorted(d for d in dirs if d not in SKIP and not d.startswith("."))
        for name in sorted(names):
            if not name.lower().endswith((".md", ".markdown")):
                continue
            doc = Path(folder) / name
            if doc.is_symlink() or CHANGELOG.search(doc.name):   # outside the repo, or a list of changes
                continue
            try:
                lines = doc.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError as exc:
                print(f"doc_tasks: skipped {doc}: {exc.strerror}", file=sys.stderr)
                continue
            source = doc.relative_to(repo).as_posix()
            group = hashlib.sha256(f"{repo.name}/{source}".encode()).digest()
            split = "holdout" if int.from_bytes(group, "big") % 3 == 0 else "tune"
            for heading, text in passages(lines):
                if text.lstrip().startswith("|"):
                    continue   # a table row is a cell list, not a description a person would search with
                cited = [t for _l, t in LINK.findall(text)]
                cited += [c for c in re.findall(r"`([\w./-]+\.\w+)`", text)
                          if (repo / c).is_file() or (Path(folder) / c).is_file()]
                files = {}
                for target in cited:
                    m = GITHUB_BLOB.match(target)
                    if m:
                        if m.group(1).lower().removesuffix(".git") != repo.name.lower():
                            continue   # a file in another repo, however alike its path
                        rel = m.group(2)
                    elif re.match(r"^[a-z][a-z0-9+.-]*:", target, re.I):
                        continue
                    elif (Path(folder) / target).is_file():
                        rel = os.path.relpath(os.path.normpath(Path(folder) / target), repo)
                    else:
                        rel = target
                    rel = rel.replace(os.sep, "/")
                    if (repo / rel).resolve().is_relative_to(repo) and Path(rel).suffix.lower() in CODE \
                            and (repo / rel).is_file():
                        files.setdefault(rel, set()).add(target)
                if len(files) > 2:
                    continue   # a list of files: one key among many is not a fair question
                for rel, targets in files.items():
                    # Hide the answer only: its links and paths go, every other name in the passage stays,
                    # since those are the words an agent would search with.
                    question = LINK.sub(lambda m: " " if m.group(2) in targets else m.group(1), text)
                    for t in sorted(targets | {rel, Path(rel).name}, key=len, reverse=True):
                        question = question.replace(t, " ")
                    question = re.sub(r"https?://\S+|[\x00-\x1f\x7f-\x9f]", " ", question).replace("`", "")
                    question = " ".join(question.split())   # no control bytes: the text comes from another repo
                    body_words = set(words(question))   # the passage must carry the question, not its heading
                    heading = re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", heading)
                    question = " ".join(f"{heading}: {question}".split())[:400]
                    q = set(words(question))
                    stem = Path(rel).stem
                    if len(body_words) < min_words or stem.lower() in question.lower() or set(words(stem)) <= q:
                        continue   # too short to search, or it names the file
                    key = (rel, question[:80])
                    if key in seen:
                        continue
                    seen.add(key)
                    tid = f"{repo.name}:{hashlib.sha1(f'{rel}|{question}'.encode()).hexdigest()[:10]}"
                    out.append({"id": tid, "repo": repo.name, "split": split, "question": question,
                                "source": source,
                                "key": {"type": "covers", "match": "path", "items": [rel]},
                                "oracle": {"tool": ["search", question]}})
    # Questions already have normalized whitespace. A single-answer key cannot
    # fairly score multiple different files for the same question in one repo.
    answers = {}
    for task in out:
        answers.setdefault(task["question"], set()).add(task["key"]["items"][0])
    conflicts = [t for t in out if len(answers[t["question"]]) > 1]
    if excluded is not None:
        excluded.extend(conflicts)
    if conflicts:
        print(f"{repo.name}: excluded {len(conflicts)} cases with conflicting keys", file=sys.stderr)
    return [t for t in out if len(answers[t["question"]]) == 1]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="doc_tasks.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("repos", nargs="+", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--min-words", type=int, default=8)
    a = ap.parse_args(argv)
    bad = [r for r in a.repos if not r.is_dir()]
    if bad:
        print(f"doc_tasks: {bad[0]} is not a folder; name repo folders", file=sys.stderr)
        return 2
    if len({r.resolve().name for r in a.repos}) != len(a.repos):
        ap.error("repo folder names must be unique, pass each repo once")
    tasks, excluded = [], []
    for repo in a.repos:
        mine = tasks_for(repo, a.min_words, excluded)
        print(f"{repo.name}: {len(mine)} task(s), {sum(t['split'] == 'holdout' for t in mine)} holdout")
        tasks += mine
    if not tasks:
        print("doc_tasks: no unambiguous doc questions, check the passages and source links", file=sys.stderr)
        return 1
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps({"name": "doc-links", "tasks": tasks, "excluded_conflicts": excluded}, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {len(tasks)} task(s) to {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
