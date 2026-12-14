#!/usr/bin/env python3
"""kg - find, search, outline and check links across a repo's code and notes, from one root .kg/.

Purpose: answer "where is X" in a codebase or a markdown vault with every hit placed under its
enclosing heading or definition, and say when a link or anchor does not resolve.
Radius: reads the text files under the repo root (the folder holding .kg/kg.local.json, else .git,
else the current folder); only `init` writes, and only <root>/.kg/. No network, no subprocess, stdlib only.

Commands:
  kg init [--force]                 write <root>/.kg/kg.local.json: where code, tests, docs and the
                                    vault live (found by convention; edit it to match the repo)
  kg find PATTERN [-i] [--regex]    every hit, grouped under its enclosing heading or definition,
                                    with the true total
  kg search WORDS ...               sections ranked by full-text match; a heading or definition
                                    named by the words comes first
  kg outline FILE                   the headings and definitions in one file, with line numbers
  kg open FILE SECTION              print one section, named by its title or its line number
  kg links [PATH ...] [--check]     every markdown link, wikilink and anchor that does not resolve

Every command takes --root DIR, --in LANE (code, tests, docs, vault, other) and --json, which
prints one object: {"command", "root", "total", "results", "skipped"}; "total" counts every match,
however many --limit prints. A text file kg could not read (a link, over 2 MB, unreadable) is
named in "skipped", never dropped silently; binary files are not text and are passed over.

Exit codes: 0 the command ran (an empty result says so, and "total" is 0); 1 only with
`links --check`, when a link does not resolve; 2 usage, an unreadable config, a file or section
that does not exist, or a `links` path that holds no markdown file.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
from pathlib import Path

LANES = ("code", "tests", "docs", "vault")
CONVENTIONS = {  # the folder names `init` looks for at the root, per lane
    "code": ("src", "app", "lib", "pkg", "packages", "cmd", "internal", "server", "client", "skills"),
    "tests": ("tests", "test", "__tests__", "spec", "e2e"),
    "docs": ("docs", "doc"),
    "vault": ("kb", "vault", "notes"),
}
# Never source, at any depth. Build output (build/, dist/, target/) can share a name with source,
# as a skill named build does, so `init` lists it in the config's visible "exclude" instead.
SKIP_DIRS = {".git", ".kg", "node_modules", "__pycache__", ".venv", "venv", ".tox", ".next",
             ".mypy_cache", ".pytest_cache"}
OUTPUT_DIRS = ("build", "dist", "target", "out", "coverage")
MAX_FILE_BYTES = 2_000_000
MD_SUFFIXES = {".md", ".markdown"}
TEST_DIR = re.compile(r"(?:^|/)(?:tests?|__tests__)/")
HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
DEFINITION = re.compile(  # one line that opens a definition, in the common languages
    r"^\s*(?:export\s+)?(?:default\s+)?(?:pub\s+)?(?:async\s+)?"
    r"(?:def|class|function|func|fn|interface|type|struct|enum|trait|module|impl)\s+([A-Za-z_$][\w$.]*)"
    r"|^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:\(|function\b)")
FENCE = re.compile(r"^\s*(```|~~~)")


class Usage(Exception):
    """A call kg cannot serve; the message says why and what to do."""


def find_root(start: Path) -> Path:
    """The folder holding .kg/kg.local.json, else .git, else start. A .kg/ with no kg.local.json is
    another tool's folder (older kg engines left them in docs/ and kb/), never a root."""
    for folder in (start, *start.parents):
        if (folder / ".kg" / "kg.local.json").is_file():
            return folder
    for folder in (start, *start.parents):
        if (folder / ".git").exists():
            return folder
    return start


def load_config(root: Path) -> dict:
    path = root / ".kg" / "kg.local.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not all(isinstance(v, list) for v in data.values()):
            raise ValueError("each key must hold a list of folders")
        return data
    except (OSError, ValueError) as exc:
        raise Usage(f"{path} cannot be read ({exc}); fix it, or delete it and run `kg init`")


class Corpus:
    """The repo's readable text files, each labeled with its lane from the config."""

    def __init__(self, root: Path, config: dict, lane: str | None):
        self.root, self.config, self.skipped, self.all_files = root, config, [], []
        excluded = {p.strip("/") for p in config.get("exclude", [])}
        self.files = []
        for folder, dirs, names in os.walk(root):
            rel_dir = Path(folder).relative_to(root).as_posix()
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS
                             and (f"{rel_dir}/{d}" if rel_dir != "." else d) not in excluded)
            for name in sorted(names):
                rel = f"{rel_dir}/{name}" if rel_dir != "." else name
                self.all_files.append(rel)
                if lane and self.lane(rel) != lane:
                    continue
                self.files.append(rel)

    def lane(self, rel: str) -> str:
        if TEST_DIR.search(rel):   # a test folder is tests wherever it sits (skills/x/tests/, __tests__/)
            return "tests"
        for lane in ("tests", "vault", "docs", "code"):  # the most specific lane wins
            if any(rel == f or rel.startswith(f.rstrip("/") + "/") for f in self.config.get(lane, [])):
                return lane
        return "other"

    def lines(self, rel: str) -> list[str] | None:
        path = self.root / rel
        try:
            if path.is_symlink() or path.stat().st_size > MAX_FILE_BYTES:
                self.skipped.append({"path": rel, "why": "a link" if path.is_symlink() else "over 2 MB"})
                return None
            raw = path.read_bytes()
        except OSError as exc:
            self.skipped.append({"path": rel, "why": f"unreadable ({exc.strerror})"})
            return None
        if b"\0" in raw[:8192]:
            return None  # binary: not text, so not a skip worth reporting
        return raw.decode("utf-8", errors="replace").splitlines()


def sections(rel: str, lines: list[str]) -> list[dict]:
    """The headings (markdown) or definitions (code) in a file, each with its line span."""
    out, in_fence, md = [], False, Path(rel).suffix.lower() in MD_SUFFIXES
    for i, line in enumerate(lines, 1):
        if md:
            if FENCE.match(line):
                in_fence = not in_fence
                continue
            m = None if in_fence else HEADING.match(line)
            if m:
                out.append({"title": m.group(2), "line": i, "level": len(m.group(1))})
        else:
            m = DEFINITION.match(line)
            if m:
                indent = len(line.expandtabs(4)) - len(line.expandtabs(4).lstrip())
                out.append({"title": m.group(1) or m.group(2), "line": i, "level": 1 + indent // 2,
                            "text": line.strip()})
    for n, s in enumerate(out):  # a section ends where the next one at its level or above starts
        s["end"] = next((t["line"] - 1 for t in out[n + 1:] if t["level"] <= s["level"]), len(lines))
    return out


def enclosing(secs: list[dict], line: int) -> dict | None:
    inside = [s for s in secs if s["line"] <= line <= s["end"]]
    return inside[-1] if inside else None


def cmd_find(corpus: Corpus, a) -> list[dict]:
    try:
        rx = re.compile(a.pattern if a.regex else re.escape(a.pattern), re.I if a.ignore_case else 0)
    except re.error as exc:
        raise Usage(f"--regex pattern {a.pattern!r} does not compile ({exc}); fix it or drop --regex")
    groups: dict[tuple, dict] = {}
    for rel in corpus.files:
        lines = corpus.lines(rel)
        if lines is None:
            continue
        hits = [(i, l) for i, l in enumerate(lines, 1) if rx.search(l)]
        if not hits:
            continue
        secs = sections(rel, lines)
        for i, line in hits:
            sec = enclosing(secs, i)
            key = (rel, sec["line"] if sec else 0)
            g = groups.setdefault(key, {"path": rel, "lane": corpus.lane(rel),
                                        "name": sec["title"] if sec else None,
                                        "section_line": sec["line"] if sec else None, "hits": []})
            g["hits"].append({"line": i, "text": line.strip()[:200]})
    return list(groups.values())


def cmd_search(corpus: Corpus, a) -> list[dict]:
    words = [w for w in re.findall(r"\w+", " ".join(a.words).lower()) if w]
    if not words:
        raise Usage("search needs at least one word")
    db = sqlite3.connect(":memory:")
    db.execute("CREATE VIRTUAL TABLE s USING fts5(title, body, name UNINDEXED, path UNINDEXED, line UNINDEXED,"
               " lane UNINDEXED)")
    for rel in corpus.files:
        lines = corpus.lines(rel)
        if lines is None:
            continue
        secs = sections(rel, lines) or [{"title": Path(rel).name, "line": 1, "end": len(lines)}]
        for s in secs:
            body = "\n".join(lines[s["line"] - 1:s["end"]])
            split = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", s["title"]).replace("_", " ")  # BudgetExceeded
            db.execute("INSERT INTO s VALUES (?, ?, ?, ?, ?, ?)",
                       (f"{split} {Path(rel).stem}", body, s["title"], rel, s["line"], corpus.lane(rel)))
    query = " OR ".join('"' + w.replace('"', "") + '"' for w in words)
    # Every match is ranked, so a definition named by the words is first however many sections
    # outscore it on text; the index is in memory, so reading all matches is cheap.
    rows = db.execute("SELECT name, path, line, lane, bm25(s, 10.0, 1.0) FROM s WHERE s MATCH ?",
                      (query,)).fetchall()
    joined = "".join(words)

    def named(title: str) -> int:  # 0 when the name is the words, run together or split by _ - . or case
        return 0 if re.sub(r"[\W_]+", "", title.lower()) == joined else 1
    rows.sort(key=lambda r: (named(r[0]), r[4]))
    a.matched = len(rows)
    return [{"path": p, "line": ln, "lane": lane, "name": t, "score": round(-sc, 3)}
            for t, p, ln, lane, sc in rows[:a.limit]]


def resolve_arg(corpus: Corpus, arg: str) -> str | None:
    """A path named from the current folder, else from the root, as a root-relative path; None when
    neither exists inside the root."""
    root = corpus.root.resolve()
    for path in ((Path.cwd() / arg).resolve(), (root / arg).resolve()):
        if path.exists() and path.is_relative_to(root):
            rel = path.relative_to(root).as_posix()
            return "" if rel == "." else rel
    return None


def read_file(corpus: Corpus, arg: str) -> tuple[str, list[str]]:
    rel = resolve_arg(corpus, arg)
    if rel is None or not (corpus.root / rel).is_file():
        raise Usage(f"{arg} is not a file under {corpus.root}; name it from the current folder or the root")
    lines = corpus.lines(rel)
    if lines is None:
        raise Usage(f"{rel} is not a text file kg reads (binary, a link, or over 2 MB)")
    return rel, lines


def cmd_outline(corpus: Corpus, a) -> list[dict]:
    rel, lines = read_file(corpus, a.file)
    return [{"path": rel, "line": s["line"], "end": s["end"], "level": s["level"], "name": s["title"]}
            for s in sections(rel, lines)]


def cmd_open(corpus: Corpus, a) -> list[dict]:
    rel, lines = read_file(corpus, a.file)
    secs = sections(rel, lines)
    want = a.section.strip()
    match = [s for s in secs if (want.isdigit() and s["line"] == int(want)) or s["title"] == want]
    if not match:
        match = [s for s in secs if s["title"].lower() == want.lower()]
    if len(match) != 1:
        found = ", ".join(f"{s['title']} (line {s['line']})" for s in (match or secs)[:20])
        raise Usage(f"{'no' if not match else 'more than one'} section {want!r} in {rel}; "
                    f"name one by title or line: {found or 'the file has no sections'}")
    s = match[0]
    return [{"path": rel, "line": s["line"], "end": s["end"], "name": s["title"],
             "text": "\n".join(lines[s["line"] - 1:s["end"]])}]


LINK = re.compile(r"(?<!!)\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
WIKI = re.compile(r"\[\[([^\]|]+)(?:\|[^\]]*)?\]\]")
INLINE_CODE = re.compile(r"`[^`]*`")


def slug(title: str) -> str:
    """The anchor GitHub and Obsidian give a heading."""
    t = re.sub(r"[^\w\- ]", "", title.strip().lower())
    return t.replace(" ", "-")


def cmd_links(corpus: Corpus, a) -> list[dict]:
    md = [f for f in corpus.files if Path(f).suffix.lower() in MD_SUFFIXES]
    if a.paths:
        chosen = []
        for arg in a.paths:   # named from the current folder or the root, like a file to outline
            rel = resolve_arg(corpus, arg)
            mine = [f for f in md if rel is not None and (not rel or f == rel or f.startswith(rel + "/"))]
            if not mine:
                raise Usage(f"{arg} matches no markdown file under {corpus.root}; name a file or folder that holds one")
            chosen += [f for f in mine if f not in chosen]
        md = chosen
    notes: dict[str, list[str]] = {}   # every note resolves, whatever lane --in checks
    for f in (x for x in corpus.all_files if Path(x).suffix.lower() in MD_SUFFIXES):
        notes.setdefault(Path(f).stem.lower(), []).append(f)
    anchors: dict[str, set] = {}

    def anchors_of(rel: str) -> set:
        if rel not in anchors:
            lines = corpus.lines(rel) or []
            anchors[rel] = {slug(s["title"]) for s in sections(rel, lines)}
        return anchors[rel]
    broken = []
    for rel in md:
        lines = corpus.lines(rel)
        if lines is None:
            continue
        in_fence = False
        for i, line in enumerate(lines, 1):
            if FENCE.match(line):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            text = INLINE_CODE.sub("", line)
            for target in LINK.findall(text):
                if re.match(r"^[a-z][a-z0-9+.-]*:", target, re.I):
                    continue  # a URL or mailto: outside the repo
                path_part, _, anchor = target.partition("#")
                dest = rel if not path_part else os.path.normpath(
                    os.path.join(os.path.dirname(rel), path_part.replace("%20", " ")))
                why = None
                if dest.startswith("..") or not (corpus.root / dest).exists():
                    why = "no such file"
                elif anchor and Path(dest).suffix.lower() in MD_SUFFIXES and slug(anchor) not in anchors_of(dest):
                    why = f"no heading #{anchor}"
                if why:
                    broken.append({"path": rel, "line": i, "target": target, "why": why})
            for target in WIKI.findall(text):
                name, _, anchor = target.partition("#")
                found = notes.get(Path(name.strip()).name.lower().removesuffix(".md"), [])
                why = None
                if name.strip() and not found:
                    why = "no such note"
                elif anchor and slug(anchor) not in anchors_of(found[0] if name.strip() else rel):
                    why = f"no heading #{anchor}"
                if why:
                    broken.append({"path": rel, "line": i, "target": f"[[{target}]]", "why": why})
    return broken


def cmd_init(root: Path, force: bool) -> dict:
    kg = root / ".kg"
    if kg.is_symlink():   # a link would send the writes outside the repo
        raise Usage(f"{kg} is a link; kg writes only a real .kg/ folder at the root. Remove the link first")
    path = kg / "kg.local.json"
    for target in (kg / ".gitignore", path):   # write_bytes follows a link, so a linked file is refused
        if target.is_symlink():
            raise Usage(f"{target} is a link; kg writes only real files in .kg/. Remove the link first")
    if path.exists() and not force:
        raise Usage(f"{path} already exists; edit it, or run `kg init --force` to write it again")
    config = {lane: [d for d in names if (root / d).is_dir()] for lane, names in CONVENTIONS.items()}
    config["exclude"] = [d for d in OUTPUT_DIRS if (root / d).is_dir()]
    kg.mkdir(exist_ok=True)
    (kg / ".gitignore").write_bytes(b"# kg's local folder stays out of git\n*\n")
    path.write_bytes((json.dumps(config, indent=2) + "\n").encode("utf-8"))
    return {"path": str(path), **config}


def render(command: str, results: list[dict]) -> str:
    out = []
    if command == "find":
        for g in results:
            where = f"  in {g['name']} (line {g['section_line']})" if g["name"] else ""
            out.append(f"{g['path']}{where}")
            out += [f"  {h['line']}: {h['text']}" for h in g["hits"]]
    elif command == "search":
        out = [f"{r['path']}:{r['line']}  {r['name']}  [{r['lane']}]" for r in results]
    elif command == "outline":
        out = [f"{r['line']:>6}  {'  ' * (r['level'] - 1)}{r['name']}" for r in results]
    elif command == "open":
        out = [results[0]["text"]]
    elif command == "links":
        out = [f"{r['path']}:{r['line']}  {r['target']}  ({r['why']})" for r in results]
    return "\n".join(out)


def parser() -> argparse.ArgumentParser:
    title, *rest = __doc__.strip().split("\n\n")
    ap = argparse.ArgumentParser(prog="kg", description=title, epilog="\n\n".join(rest[2:]),
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--root", type=Path,
                        help="the repo root (default: the folder holding .kg/kg.local.json, else .git)")
    common.add_argument("--in", dest="lane", choices=(*LANES, "other"), help="only files in this lane")
    common.add_argument("--json", action="store_true", help="print one JSON object")
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("init", parents=[common], help="write <root>/.kg/kg.local.json")
    p.add_argument("--force", action="store_true", help="write it again over an existing one")
    p = sub.add_parser("find", parents=[common], help="every hit, under its heading or definition")
    p.add_argument("pattern")
    p.add_argument("-i", "--ignore-case", action="store_true")
    p.add_argument("--regex", action="store_true", help="PATTERN is a Python regex, not a literal")
    p = sub.add_parser("search", parents=[common], help="sections ranked by full-text match")
    p.add_argument("words", nargs="+")
    p.add_argument("--limit", type=int, default=10, help="sections to print (default 10)")
    p = sub.add_parser("outline", parents=[common], help="the headings and definitions in a file")
    p.add_argument("file")
    p = sub.add_parser("open", parents=[common], help="print one section of a file")
    p.add_argument("file")
    p.add_argument("section", help="its title, or the line it starts on")
    p = sub.add_parser("links", parents=[common], help="every link and anchor that does not resolve")
    p.add_argument("paths", nargs="*", help="files or folders to check (default: every markdown file)")
    p.add_argument("--check", action="store_true", help="exit 1 when a link does not resolve (for CI and gates)")
    return ap


def main(argv: list[str] | None = None) -> int:
    a = parser().parse_args(argv)
    root = (a.root or find_root(Path.cwd())).resolve()
    try:
        if not root.is_dir():
            raise Usage(f"--root {root} is not a folder")
        if a.command == "init":
            made = cmd_init(root, a.force)
            print(json.dumps({"command": "init", "root": str(root), "total": 1, "results": [made], "skipped": []})
                  if a.json else f"wrote {made['path']}; edit it to match where this repo keeps its code,"
                  " tests, docs and vault")
            return 0
        if getattr(a, "limit", 1) < 1:
            raise Usage("--limit must be at least 1")
        corpus = Corpus(root, load_config(root), a.lane)
        results = {"find": cmd_find, "search": cmd_search, "outline": cmd_outline, "open": cmd_open,
                   "links": cmd_links}[a.command](corpus, a)
    except Usage as exc:
        print(f"kg: {exc}", file=sys.stderr)
        return 2
    total = (sum(len(g["hits"]) for g in results) if a.command == "find"
             else getattr(a, "matched", len(results)))
    if a.json:
        print(json.dumps({"command": a.command, "root": str(root), "total": total, "results": results,
                          "skipped": corpus.skipped}))
    else:
        if results:
            print(render(a.command, results))
        if a.command == "find":
            print(f"{total} hit(s) in {len(results)} section(s)")
        elif a.command == "links":
            print(f"{total} broken link(s)" if total else "every link resolves")
        elif not results:
            print(f"kg: no {'section matches' if a.command == 'search' else 'headings or definitions'}")
        for s in corpus.skipped:
            print(f"kg: skipped {s['path']}: {s['why']}", file=sys.stderr)
    return 1 if a.command == "links" and a.check and results else 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):   # file names and text are UTF-8 on every OS
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
