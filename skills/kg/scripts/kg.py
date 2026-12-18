#!/usr/bin/env python3
"""kg - locate evidence across code and notes offline, grouped by heading or definition.

Reads text under --root (default: nearest .kg/kg.local.json, else Git root, else current folder).
Only init writes in the project. Indexes use KG_STATE or ~/.cache/kg. Git history is local.
Use --in to select a lane and --json for results and skipped files. Explorer limits the entire page.
Example: kg explore --pin museum --pin vestibule --alt 2 entryway --zoom section
Exit codes: 0 successful query including no hits, 1 broken links with --check, 2 invalid input or file.
"""
from __future__ import annotations

from bisect import bisect_right
from heapq import nsmallest
from collections import Counter, deque
from contextlib import closing, nullcontext
import argparse
import hashlib
import subprocess
import json
import math
import os
import re
import sqlite3
import sys
import time
import urllib.parse
from pathlib import Path

import procguard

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
# What marks a folder as a repo of its own, for a root holding several side by side
REPO_MARKS = (".git", "README.md", "README", "package.json", "Cargo.toml", "pyproject.toml", "go.mod", "pom.xml")
MAX_FILE_BYTES = 2_000_000
MD_SUFFIXES = {".md", ".markdown"}
TEST_DIR = re.compile(r"(?:^|/)(?:tests?|__tests__)/")
HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
DEFINITION = re.compile(  # one line that opens a definition, in the common languages
    r"^\s*(?:export\s+)?(?:default\s+)?(?:pub\s+)?(?:async\s+)?"
    r"(?:def|class|function|func|fn|interface|type|struct|enum|trait|module|mod|impl)\s+([A-Za-z_$][\w$.]*)"
    r"|^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:\(|function\b)")
FENCE = re.compile(r"^\s*(```|~~~)")


class Usage(Exception):
    """A call kg cannot serve; the message says why and what to do."""


def find_root(start: Path) -> Path:
    """A real KG config takes priority over any Git root."""
    parents = (start, *start.parents)
    for marker, check in ((".kg/kg.local.json", Path.is_file), (".git", Path.exists)):
        for folder in parents:
            if check(folder / marker):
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

    def __init__(self, root: Path, config: dict, lane: str | None, *, walk=True):
        self.root, self.config, self.skipped, self.all_files = root, config, [], []
        excluded = {p.strip("/") for p in config.get("exclude", [])}
        self.sizes = {}
        self.files = []
        if not walk:
            return
        for folder, dirs, names in os.walk(root):
            rel_dir = Path(folder).relative_to(root).as_posix()
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS
                             and (f"{rel_dir}/{d}" if rel_dir != "." else d) not in excluded)
            for name in sorted(names):
                rel = f"{rel_dir}/{name}" if rel_dir != "." else name
                self.all_files.append(rel)
                if not lane or self.lane(rel) == lane:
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
            self.sizes[rel] = len(raw)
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
    active = []
    for sec in out:
        while active and active[-1]["level"] >= sec["level"]:
            active.pop()["end"] = sec["line"] - 1
        sec["end"] = len(lines)
        active.append(sec)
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


TEST_WORDS = {"test", "tests", "testing", "tested", "spec", "specs", "fixture", "fixtures", "mock", "mocks"}
STOPWORDS = set("a an and are as at be by can do does for from how in is it its of on or that the this "
                "to what when where whether which who why with each all".split())
INDEX_VERSION = "12"
WAYPOINT_EDGES = 100_000
# The import graph: per language, the lines that import another module (one table, no module per language)
IMPORTS = [
    ((".py",), re.compile(r"^\s*(?:from\s+([\w.]+)\s+import|import\s+([\w.]+))")),
    ((".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts"),
     re.compile(r"""(?:\bfrom\s+|\brequire\(\s*|\bimport\(\s*|^\s*import\s+)['"]([^'"]+)['"]""")),
    ((".rs",), re.compile(r"^\s*(?:pub(?:\([\w:]+\))?\s+)?(?:use|mod)\s+([\w:]+)")),
    ((".go",), re.compile(r'^\s*(?:import\s+)?(?:[\w.]+\s+)?"([\w./-]+)"\s*$')),
    ((".sh", ".bash", ".zsh"), re.compile(r"^\s*(?:source|\.)\s+['\"]?([\w./-]+)")),
]
CODE_SUFFIXES = {".py", ".pyi", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".go", ".rs", ".java",
                 ".kt", ".scala", ".c", ".cc", ".cpp", ".h", ".hpp", ".cs", ".rb", ".php", ".swift", ".sh",
                 ".bash", ".zsh", ".ex", ".exs", ".clj", ".hs", ".lua", ".dart", ".vue", ".svelte"}
GENERIC_STEMS = {"mod", "index", "main", "lib", "__init__", "init", "types", "utils", "util", "core"}


def split_ident(text: str) -> str:
    """The words inside identifiers, so `sessionManager` and `session_manager` also say `session manager`."""
    words = re.findall(r"[A-Za-z][a-z0-9]*|[A-Z]+(?![a-z])|\d+", re.sub(r"[_\-./]", " ", text))
    return " ".join(w.lower() for w in words)


def import_keys(rel: str, lines: list[str]) -> set[str]:
    """Import segments, adjacent pairs and resolved relative paths."""
    suffix = Path(rel).suffix.lower()
    rx = next((r for sufs, r in IMPORTS if suffix in sufs), None)
    keys: set[str] = set()
    if rx is None:
        return keys
    for line in lines:
        m = rx.search(line)
        if not m:
            continue
        spec = next(g for g in m.groups() if g)
        if spec.startswith("."):
            if suffix == ".py":   # from .store import x: dots climb packages
                dots = len(spec) - len(spec.lstrip("."))
                base = Path(rel).parent
                for _ in range(dots - 1):
                    base = base.parent
                spec = (base / spec.lstrip(".").replace(".", "/")).as_posix()
            else:
                spec = os.path.normpath(os.path.join(os.path.dirname(rel), spec))
            keys.add(Path(spec).with_suffix("").as_posix() if Path(spec).suffix in (".ts", ".js") else spec)
            continue   # a relative import names one exact path; its parts would match look-alikes elsewhere
        parts = [x for x in re.split(r"[/.:]+", spec) if x and x not in ("crate", "super", "self", "@")]
        keys.update(x.lower() for x in parts)
        keys.update(f"{x}/{y}".lower() for x, y in zip(parts, parts[1:]))
    return keys


def target_keys(rel: str) -> list[str]:
    """Lookup keys for modules importing this path."""
    path = Path(rel)
    stem = file_stem(rel)
    parent = path.parent.parent.name if stem == path.parent.name else path.parent.name
    keys = [path.with_suffix("").as_posix(), f"{parent}/{stem}".lower()]
    if "_" in stem or "-" in stem or len(stem) >= 8:
        keys.append(stem.lower())
    return keys


def file_stem(rel: str) -> str:
    """The name other files use for this one: its stem, or its folder's for mod.rs, index.ts and the like."""
    path = Path(rel)
    return path.parent.name if path.stem.lower() in GENERIC_STEMS and path.parent.name else path.stem


IDENT = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]{2,}\b")
COMPOUND = re.compile(r"\b[A-Za-z]\w*?(?:[a-z][A-Z]|_)\w*")   # sessionManager, session_manager


def forget(db: sqlite3.Connection, rel: str) -> None:
    db.execute("DELETE FROM s WHERE rowid IN (SELECT rid FROM rows WHERE path = ?)", (rel,))
    db.execute("DELETE FROM rows WHERE path = ?", (rel,))
    db.execute("DELETE FROM citations WHERE src = ?", (rel,))
    db.execute("DELETE FROM edges WHERE src = ?", (rel,))
    db.execute("DELETE FROM defs WHERE path = ?", (rel,))
    db.execute("DELETE FROM uses WHERE path = ?", (rel,))
    db.execute("DELETE FROM tkeys WHERE path = ?", (rel,))


def index_dir(root: Path) -> Path:
    """Where a repo's index lives: under KG_STATE, else the user's cache folder, one folder per repo path."""
    base = os.environ.get("KG_STATE") or os.path.join(os.environ.get("XDG_CACHE_HOME") or "~/.cache", "kg")
    key = hashlib.sha1(str(root.resolve()).encode()).hexdigest()[:12]
    return Path(base).expanduser() / f"{root.name}-{key}"


SCHEMA = """CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE files (path TEXT PRIMARY KEY, mtime INTEGER, size INTEGER, why TEXT);
CREATE TABLE rows (path TEXT, rid INTEGER); CREATE INDEX rows_path ON rows (path);
CREATE TABLE citations (src TEXT, dst TEXT, PRIMARY KEY(src, dst)); CREATE INDEX citations_dst ON citations (dst);
CREATE TABLE edges (src TEXT, key TEXT); CREATE INDEX edges_key ON edges (key); CREATE INDEX edges_src ON edges (src);
CREATE TABLE tkeys (key TEXT, path TEXT); CREATE INDEX tkeys_key ON tkeys (key); CREATE INDEX tkeys_path ON tkeys (path);
CREATE TABLE commits (sha TEXT, n INTEGER, ts INTEGER, subject TEXT);
CREATE TABLE changes (sha TEXT, path TEXT); CREATE INDEX changes_path ON changes (path); CREATE INDEX changes_sha ON changes (sha);
CREATE TABLE defs (name TEXT, path TEXT); CREATE INDEX defs_name ON defs (name); CREATE INDEX defs_path ON defs (path);
CREATE TABLE uses (path TEXT, name TEXT); CREATE INDEX uses_name ON uses (name); CREATE INDEX uses_path ON uses (path);
CREATE VIRTUAL TABLE s USING fts5(title, pathwords, body, name UNINDEXED, path UNINDEXED, line UNINDEXED,
  test UNINDEXED, tokenize = 'porter unicode61');"""
# Every object kg creates, by name, the FTS5 table's own shadow tables included: anything else is foreign.
OWN_SCHEMA = set(re.findall(r"CREATE (?:VIRTUAL )?(?:TABLE|INDEX) (\w+)", SCHEMA)) | {
    f"s_{x}" for x in ("data", "idx", "content", "docsize", "config")}
HISTORY_COMMITS = 500     # how far back history reaches
HISTORY_HALF_LIFE = 60.0  # days: a commit this old counts half as much as one made today


def connect_index(path: Path | None) -> sqlite3.Connection:
    """A connection that trusts nothing in the file's schema: no trigger or view runs from it."""
    db = sqlite3.connect(str(path) if path else ":memory:")
    db.execute("PRAGMA trusted_schema = OFF")
    if hasattr(sqlite3, "SQLITE_DBCONFIG_DEFENSIVE"):   # Python 3.12+
        db.setconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE, True)
    return db


def own_schema(db: sqlite3.Connection) -> bool:
    """Whether every object in the file is one kg creates: tables and indexes by name, nothing else."""
    try:
        rows = db.execute("SELECT type, name FROM sqlite_master").fetchall()
    except sqlite3.DatabaseError as exc:   # a damaged file is rebuilt; a busy one is never deleted
        if "not a database" in str(exc) or "malformed" in str(exc):
            return False
        raise Usage(f"the index is busy or unreadable ({exc}); wait for the other kg to finish and run again")
    return all(t in ("table", "index") and (n in OWN_SCHEMA or n.startswith("sqlite_autoindex_")) for t, n in rows)


def open_index(corpus: Corpus) -> sqlite3.Connection:
    """Refresh the private index by size and mtime."""
    # Never trust a project-supplied index or its triggers.
    getuid = getattr(os, "getuid", None)
    if getuid is None:
        raise Usage("cannot verify index ownership on this platform. Use kg find or run indexed commands on POSIX")
    kg_dir = index_dir(corpus.root)
    kg_dir.mkdir(mode=0o700, parents=True, exist_ok=True)   # the index holds the repo's text: private
    st = kg_dir.stat()
    if st.st_uid != getuid() or st.st_mode & 0o022:
        raise Usage(f"{kg_dir} belongs to another account or others can write to it; kg keeps a repo's index "
                    "only in a folder you own: set KG_STATE to one, or fix its owner and mode (chmod 700)")
    path = kg_dir / "index.db"
    files = [path, *(kg_dir / f"index.db{x}" for x in ("-wal", "-shm", "-journal"))]
    for f in files:
        if f.is_symlink():
            raise Usage(f"{f} is a link; kg writes only a real index file. Remove the link first")
    db = connect_index(path)
    try:
        version = db.execute("SELECT v FROM meta WHERE k = 'version'").fetchone() if own_schema(db) and \
            db.execute("SELECT 1 FROM sqlite_master WHERE name = 'meta'").fetchone() else None
    except sqlite3.DatabaseError:   # damaged (a crash under synchronous OFF): replaced whole, like a stale one
        version = None
    if not version or version[0] != INDEX_VERSION:   # foreign, damaged or older: replaced whole, never patched
        db.close()
        for f in files:
            f.unlink(missing_ok=True)
        db = connect_index(path)
        db.executescript(SCHEMA)
        db.execute("INSERT INTO meta VALUES ('version', ?)", (INDEX_VERSION,))
        db.commit()
    db.execute("PRAGMA journal_mode = WAL")
    db.execute("PRAGMA synchronous = OFF")   # an index lost in a crash is rebuilt, never trusted half-written
    known = {p: (m, z, w) for p, m, z, w in db.execute("SELECT path, mtime, size, why FROM files")}
    seen = set()
    for rel in corpus.all_files:
        seen.add(rel)
        try:
            st = (corpus.root / rel).lstat()
        except OSError as exc:
            corpus.skipped.append({"path": rel, "why": f"unreadable ({exc.strerror})"})
            continue
        old = known.get(rel)
        if old and old[0] == st.st_mtime_ns and old[1] == st.st_size:
            if old[2] and old[2] != "binary":
                corpus.skipped.append({"path": rel, "why": old[2]})
            continue
        if old:
            forget(db, rel)
        before = len(corpus.skipped)
        lines = corpus.lines(rel)
        why = corpus.skipped[-1]["why"] if len(corpus.skipped) > before else ("binary" if lines is None else None)
        db.execute("INSERT OR REPLACE INTO files VALUES (?, ?, ?, ?)", (rel, st.st_mtime_ns, st.st_size, why))
        if lines is None:
            continue
        pathwords = split_ident(rel)
        db.executemany("INSERT INTO edges VALUES (?, ?)", [(rel, k) for k in import_keys(rel, lines)])
        if Path(rel).suffix.lower() in MD_SUFFIXES:
            db.executemany("INSERT OR IGNORE INTO citations VALUES (?, ?)",
                           ((rel, dest) for _, text in markdown_lines(lines)
                            for _, dest, _ in local_links(rel, text)
                            if dest != rel and not os.path.isabs(dest) and not dest.startswith("../")))
        if Path(rel).suffix.lower() in CODE_SUFFIXES:   # only code is imported
            db.executemany("INSERT INTO tkeys VALUES (?, ?)", [(k, rel) for k in target_keys(rel)])
        secs = sections(rel, lines) or [{"title": Path(rel).name, "line": 1, "end": len(lines), "whole": True}]
        if secs[0]["line"] > 1 and any(x.strip() for x in lines[:secs[0]["line"] - 1]):
            # The text before the first section (a module docstring, a note's frontmatter) is searchable too.
            secs = [{"title": Path(rel).name, "line": 1, "end": secs[0]["line"] - 1, "whole": True}, *secs]
        if Path(rel).suffix.lower() in CODE_SUFFIXES:   # the name graph: what a code file defines and uses
            defined = {sec["title"] for sec in secs if len(sec["title"]) >= 3 and not sec.get("whole")}
            db.executemany("INSERT INTO defs VALUES (?, ?)", [(n, rel) for n in defined])
            used = set(IDENT.findall("\n".join(lines))) - defined
            db.executemany("INSERT INTO uses VALUES (?, ?)", [(rel, n) for n in used])
        test_spans = [(t["line"], t["end"]) for t in secs if t["title"].lower() in ("tests", "test")]
        for sec in secs:
            body = "\n".join(lines[sec["line"] - 1:sec["end"]])
            idents = " ".join(split_ident(w) for w in set(COMPOUND.findall(body)))
            is_test = (sec["title"].lower().startswith("test") or TEST_DIR.search(rel) is not None
                       or any(a <= sec["line"] <= b for a, b in test_spans)
                       or (sec["line"] > 1 and "test" in lines[sec["line"] - 2] and "#[" in lines[sec["line"] - 2]))
            rid = db.execute("INSERT INTO s VALUES (?, ?, ?, ?, ?, ?, ?)",
                             (f"{split_ident(sec['title'])} {split_ident(Path(rel).stem)}", pathwords,
                              f"{body}\n{idents}", sec["title"], rel, sec["line"], int(is_test))).lastrowid
            db.execute("INSERT INTO rows VALUES (?, ?)", (rel, rid))
    gone = [p for p in known if p not in seen]
    for rel in gone:
        forget(db, rel)
        db.execute("DELETE FROM files WHERE path = ?", (rel,))
    db.commit()
    return db


GRAPH_WEIGHT = 0.3   # how much the graph rank counts against the best text match (doc-link rounds, 2026-12-15)


def rank_by_graph(db, best: dict, seeds: list, terms: set, repos: list, allowed: set) -> None:
    """Seed PageRank with text matches and reward definitions used by those files in place."""
    if not seeds:
        return
    text = {rel: -v[0][1] for rel, v in seeds}
    top = max(text.values()) or 1.0
    marks = ",".join("?" * len(text))
    rows = db.execute(f"SELECT u.path, d.path, d.name FROM uses u JOIN defs d ON d.name = u.name "
                      f"WHERE u.path IN ({marks}) AND u.path != d.path", tuple(text)).fetchall()
    definers: dict[str, set] = {}
    for _src, dst, name in rows:
        definers.setdefault(name, set()).add(dst)
    repo_of = (lambda r: r.split("/")[0]) if repos else (lambda r: "")
    out: dict[str, dict] = {}
    for src, dst, name in rows:
        if repo_of(src) != repo_of(dst) or dst not in allowed or src not in allowed:
            continue
        mul = 10.0 if set(split_ident(name).split()) & terms else 1.0
        if name.startswith("_"):
            mul *= 0.1
        if len(name) >= 8 and ("_" in name.strip("_") or re.search(r"[a-z][A-Z]", name)):
            mul *= 10.0
        w = mul / len(definers[name])
        out.setdefault(src, {})[dst] = out.get(src, {}).get(dst, 0.0) + w
    nodes = set(text) | set(out) | {d for m in out.values() for d in m}
    pers = {n: text.get(n, 0.0) / sum(text.values()) for n in nodes}
    rank = dict(pers)
    for _ in range(20):
        nxt = {n: 0.15 * pers[n] for n in nodes}
        spill = 0.0
        for n in nodes:
            edges = out.get(n)
            if not edges:
                spill += rank[n]
                continue
            total = sum(edges.values())
            for dst, w in edges.items():
                nxt[dst] += 0.85 * rank[n] * w / total
        for n in nodes:
            nxt[n] += 0.85 * spill * pers[n]
        rank = nxt
    peak = max(rank.values()) or 1.0
    for rel, r in rank.items():   # the graph reorders what the words found; it never outvotes them
        if rel in best:
            (is_named, bm), name, line = best[rel]
            best[rel] = ((is_named, bm - GRAPH_WEIGHT * top * r / peak), name, line)


def plain(text: str) -> str:
    """Text safe to print: a commit subject or a file name cannot send control bytes to a terminal."""
    return re.sub(r"[\x00-\x1f\x7f-\x9f]+", " ", text).strip()


def git_read(root: Path, *args: str, timeout: int = 120) -> str | None:
    """One read-only git command's output, or None when git cannot run it here. No hook, file monitor,
    signature check or rename detection runs, and no lock is taken, so a repo kg reads is never
    written. A filter the repo's own config names is the caller's to rule out (`cmd_recent`)."""
    # GIT_NO_LAZY_FETCH stops a partial clone fetching missing objects, from git 2.44 on (older git ignores
    # it); names-only history needs no file contents, so a blob-filtered clone fetches nothing either way.
    try:
        run = procguard.run(["git", "-C", str(root), "--no-optional-locks", "-c", "core.hooksPath=/dev/null",
                             "-c", "core.fsmonitor=false", "-c", "diff.renames=false",
                             "-c", "log.showSignature=false", *args], timeout=timeout, capture_output=True,
                            text=True, errors="replace", env={**os.environ, "GIT_NO_LAZY_FETCH": "1"})
    except (OSError, subprocess.SubprocessError):
        return None
    return run.stdout if run.returncode == 0 else None


def git_history(root: Path, known_head: str | None = None) -> tuple[str, list[tuple]] | None:
    """Read only commit metadata and filenames. Return None for unreadable history."""
    if not (root / ".git").exists():
        return None
    mark = "@kg" + os.urandom(8).hex()   # a commit message cannot forge a boundary it cannot predict
    head = git_read(root, "rev-parse", "HEAD", timeout=30)
    if head is None:
        return None
    if head.strip() == known_head:   # unchanged since the last read: no log to read
        return known_head, []
    log = git_read(root, "log", "--no-merges", "--no-renames", f"-n{HISTORY_COMMITS}", "--name-only",
                   f"--pretty=format:{mark}C%H %ct%n%s%n{mark}F")
    if log is None:
        return None
    commits, bad = [], 0
    for entry in log.split(mark + "C")[1:]:
        meta, _, files = entry.partition(mark + "F")
        first, _, subject = meta.partition("\n")
        m = re.fullmatch(r"([0-9a-f]{40}|[0-9a-f]{64}) (\d{1,11})", first.strip())
        if not m:
            bad += 1
            continue
        commits.append((m.group(1), len(commits), int(m.group(2)), plain(subject), [f for f in files.split("\n") if f]))
    if bad:
        print(f"kg: skipped {bad} history entr{'y' if bad == 1 else 'ies'} git printed in an unexpected shape",
              file=sys.stderr)
    return head.strip(), commits


def refresh_history(db: sqlite3.Connection, root: Path) -> bool:
    """Bring the commit tables up to HEAD; False when there is no readable history."""
    known = db.execute("SELECT v FROM meta WHERE k = 'head'").fetchone()
    if not (root / ".git").exists():
        return False
    got = git_history(root, known[0] if known else None)
    if got is None:
        return False
    head, commits = got
    if known and known[0] == head:
        return True
    db.execute("DELETE FROM commits")
    db.execute("DELETE FROM changes")
    db.executemany("INSERT INTO commits VALUES (?, ?, ?, ?)", [(c[0], c[1], c[2], c[3]) for c in commits])
    db.executemany("INSERT INTO changes VALUES (?, ?)", [(c[0], f) for c in commits for f in c[4]])
    db.execute("INSERT OR REPLACE INTO meta VALUES ('head', ?)", (head,))
    db.commit()
    return True


def cmd_recent(corpus: Corpus, a) -> list[dict]:
    """Show Git changes then commits, falling back to mtime outside Git."""
    def day(ts: float) -> str:
        return time.strftime("%Y-%m-%d", time.gmtime(min(ts, 253402300799)))
    with closing(open_index(corpus)) as db:
        if not (corpus.root / ".git").exists():
            listed = set(corpus.files)   # the lane asked for; the table holds every file
            rows = [(p, m) for p, m in db.execute("SELECT path, mtime FROM files WHERE why IS NULL "
                                                  "ORDER BY mtime DESC, path") if p in listed]
            a.matched = len(rows)
            return [{"state": "modified", "date": day(m / 1e9), "files": [p]} for p, m in rows[:a.limit]]
        if not refresh_history(db, corpus.root):
            raise Usage(f"no git history here ({corpus.root} is not a git repo git can read); "
                        "run kg recent inside a git repo, or in a folder with no .git for its files by time")
        # git status re-hashes changed files through any filter the repo's own config names, which
        # would run that program; git log never reads the working tree, so only this read is at risk.
        config = git_read(corpus.root, "config", "--show-scope", "-z", "--list")
        pairs = (config or "").split("\0")
        filters = sorted({k.split(".", 1)[1].rsplit(".", 1)[0] for scope, kv in zip(pairs[::2], pairs[1::2])
                          for k, _, v in [kv.partition("\n")]
                          if scope not in ("system", "global", "command") and v.strip()
                          and re.fullmatch(r"filter\..+\.(clean|process)", k)})
        status = None if filters else git_read(corpus.root, "status", "--porcelain", "-z", "--untracked-files=all",
                                               "--no-renames", "--ignore-submodules=all")
        if filters:
            print(f"kg: uncommitted work is not shown: this repo's own git config defines a filter "
                  f"({plain(', '.join(filters))}), which git status would run; run git status there yourself "
                  "if you trust the repo", file=sys.stderr)
        elif config is None or status is None:
            raise Usage(f"git status failed in {corpus.root}, so its uncommitted work is unknown; "
                        "run git status there to see why")
        changed = sorted({rec[3:] for rec in (status or "").split("\0") if len(rec) > 3})
        out = [{"state": "uncommitted", "date": day(time.time()), "files": changed}] if changed else []
        rows = db.execute("SELECT sha, ts, subject FROM commits ORDER BY n LIMIT ?", (a.limit - len(out),)).fetchall()
        a.matched = len(out) + db.execute("SELECT count(*) FROM commits").fetchone()[0]
        for sha, ts, subject in rows:
            files = sorted(f for (f,) in db.execute("SELECT path FROM changes WHERE sha = ?", (sha,)))
            out.append({"sha": sha[:10], "date": day(ts), "subject": subject, "files": files})
        return out


def changed_with(db: sqlite3.Connection, rel: str, present: set, before: tuple | None = None) -> list[tuple]:
    """Favor recent, small co-changes. Cut history at before for held-out replay."""
    now = before[1] if before else time.time()
    score: dict[str, float] = {}
    subjects: dict[str, list] = {}
    for sha, ts, subject in db.execute("SELECT c.sha, c.ts, c.subject FROM commits c JOIN changes x ON x.sha = c.sha "
                                       "WHERE x.path = ? AND c.n > ? ORDER BY c.n",
                                       (rel, before[0] if before else -1)).fetchall():
        others = [f for (f,) in db.execute("SELECT path FROM changes WHERE sha = ?", (sha,)) if f != rel]
        weight = 0.5 ** (max(now - ts, 0) / 86400 / HISTORY_HALF_LIFE) / math.log2(2 + len(others))
        for f in others:
            if f in present:
                score[f] = score.get(f, 0.0) + weight
                subjects.setdefault(f, []).append(subject)
    return sorted(((f, w, subjects[f][:3]) for f, w in score.items()), key=lambda x: -x[1])


def neighbors(db: sqlite3.Connection, rel: str, present: set, before: tuple | None = None) -> dict[str, dict]:
    """Collect import, unique-name and history evidence separately."""
    out: dict[str, dict] = {"import": {}, "name": {}, "history": {}}
    for q in ("SELECT DISTINCT t.path FROM edges e JOIN tkeys t ON t.key = e.key WHERE e.src = ? AND t.path != ?",
              "SELECT DISTINCT e.src FROM tkeys t JOIN edges e ON e.key = t.key WHERE t.path = ? AND e.src != ?"):
        out["import"].update((p, 1.0) for (p,) in db.execute(q, (rel, rel)) if p in present)
    unique = "SELECT name FROM defs GROUP BY name HAVING count(DISTINCT path) = 1"
    for q in (f"SELECT d.path, count(*) FROM uses u JOIN defs d ON d.name = u.name WHERE u.path = ? AND d.path != ? "
              f"AND d.name IN ({unique}) GROUP BY d.path",
              f"SELECT u.path, count(*) FROM defs d JOIN uses u ON u.name = d.name WHERE d.path = ? AND u.path != ? "
              f"AND d.name IN ({unique}) GROUP BY u.path"):
        for p, n in db.execute(q, (rel, rel)):
            if p in present:
                out["name"][p] = out["name"].get(p, 0.0) + n
    out["history"] = {f: w for f, w, _s in changed_with(db, rel, present, before)}
    return out


def cmd_search(corpus: Corpus, a, ctx: dict | None = None) -> list[dict]:
    """Batch callers can share an open, refreshed index across questions."""
    words = [w for w in re.findall(r"\w+", " ".join(a.words).lower()) if w]
    if not words:
        raise Usage("search needs at least one word")
    terms = [w for w in words if w not in STOPWORDS] or words
    db = ctx["db"] if ctx else open_index(corpus)
    clues = [f'"{word}"' for word in dict.fromkeys(terms)]
    query = " OR ".join(clues)
    rows = db.execute("SELECT name, path, line, bm25(s, 10.0, 5.0, 1.0), test, rowid FROM s WHERE s MATCH ?",
                      (query,)).fetchall()
    allowed = set(corpus.files)
    rows = [r for r in rows if r[1] in allowed]
    joined = "".join(words)
    wants_tests = bool(TEST_WORDS & set(words))   # a question about tests is answered by tests: no demotion

    def named(title: str) -> int:  # 0 when the name is the words, run together or split by _ - . or case
        return 0 if re.sub(r"[\W_]+", "", title.lower()) == joined else 1
    # Show the best section and score the best three per file.
    per_file: dict[str, list] = {}
    for name, rel, line, score, test, _ in rows:
        per_file.setdefault(rel, []).append((named(name), score * (0.3 if test and not wants_tests else 1.0), name, line))
    best: dict[str, tuple] = {}
    for rel, secs in per_file.items():
        secs.sort()
        total = sum(w * sec[1] for w, sec in zip((1.0, 0.5, 0.25), secs))
        best[rel] = ((secs[0][0], total), secs[0][2], secs[0][3])
    a.matched = len(best)
    ranked = sorted(best.items(), key=lambda kv: kv[1][0])[:1000]
    rank_by_graph(db, best, ranked[:50], set(terms), corpus.config.get("repos") or [], allowed)
    # Keep all lanes in graph scoring. Restrict the output before the result cap.
    kind = getattr(a, "kind", None)
    if kind in ("code", "markdown"):
        suffixes = CODE_SUFFIXES if kind == "code" else MD_SUFFIXES
        best = {path: value for path, value in best.items() if Path(path).suffix.lower() in suffixes}
        a.matched = len(best)
    ranked = sorted(best.items(), key=lambda kv: kv[1][0])[:1000]

    # In prose a topic can span several headings. Count each clue once per note.
    coverage = Counter()
    if kind == "markdown" and len(best) > 1 and 2 <= len(clues) <= 12:
        # Fetch only row IDs in the extra lookups so long sections are read just once.
        paths = {rid: path for _, path, _, _, _, rid in rows if path in best}
        for clue in clues:
            matches = db.execute("SELECT rowid FROM s WHERE s MATCH ?", (clue,))
            coverage.update({paths[rid] for rid, in matches if rid in paths})

    def score(item) -> tuple:
        rel, ((is_named, bm), _name, _line) = item
        bm *= coverage.get(rel, 1)
        if corpus.lane(rel) == "tests" and not wants_tests:
            bm *= 0.5
        return (is_named, bm)
    ranked.sort(key=score)
    out = [{"path": rel, "line": line, "lane": corpus.lane(rel), "name": name,
            "score": round(-score((rel, v))[1], 3)} for rel, v in ranked for (_k, name, line) in [v]]
    if not ctx:
        db.close()
    repos = corpus.config.get("repos") or []
    if not repos:
        return out[:a.limit]
    # Several repos: each one's best files, repo by repo, so one large repo cannot fill the list.
    order = {r: i for i, r in enumerate(repos)}
    picked, taken = [], {}
    for r in out:
        repo = next((x for x in repos if r["path"].startswith(x + "/")), None)
        if taken.get(repo, 0) < a.limit:
            taken[repo] = taken.get(repo, 0) + 1
            picked.append({"repo": repo, **r})
    picked.sort(key=lambda r: order.get(r["repo"], len(repos)))   # stable: rank order within a repo
    return picked


def resolve_arg(corpus: Corpus, arg: str) -> str | None:
    """Resolve inside the root, trying the current directory first."""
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


def family(rel: str) -> str | None:
    """Group by up to two leading tokens, leaving one distinguishing token."""
    stem = Path(rel).stem
    tokens = [t for t in re.split(r"[-_]+", stem) if t]
    if len(tokens) < 2:
        return None
    return re.match(r"[-_]*(?:[^-_]+[-_]+){%d}" % min(len(tokens) - 1, 2), stem).group(0)


def cmd_related(corpus: Corpus, a, index=None) -> list[dict]:
    """Suggest sections by shared vocabulary. A match is evidence to inspect, never a verified edge."""
    if a.section:
        section = cmd_open(corpus, a)[0]
        source, text = section["path"], section["text"]
    else:
        source, lines = read_file(corpus, a.file)
        text = "\n".join(lines)

    def terms(value):
        compounds = [w.lower() for w in COMPOUND.findall(value)]
        return [w for w in compounds + split_ident(value).split() if 3 <= len(w) <= 64 and not w.isdigit()
                and w not in STOPWORDS]

    # Bound the work even for a whole manual. Prefer words rare across sections that occur
    # outside the seed. Inspecting a named section keeps unrelated topics out of the query.
    candidates = Counter(terms(text)).most_common(64)
    with nullcontext(index) if index is not None else closing(open_index(corpus)) as db:
        weighted = []
        for word, count in candidates:
            freq = db.execute("SELECT count(*) FROM s WHERE s MATCH ? AND path != ?",
                              (f'"{word}"', source)).fetchone()[0]
            if freq:
                weighted.append((freq / (1 + math.log(count)), word))
        identifiers = {w.lower() for w in COMPOUND.findall(text)}
        weighted.sort(key=lambda pair: (pair[1] not in identifiers, pair))
        words = [w for _, w in weighted[:12]]
        if len(words) < 2 and not identifiers.intersection(words):
            return []
        query = argparse.Namespace(words=words, kind=a.kind, limit=max(30, a.limit * 3))
        hits = cmd_search(corpus, query, {"db": db})
        results = []
        for hit in hits:
            if hit["path"] == source:
                continue
            title, body = db.execute("SELECT title, body FROM rows JOIN s ON s.rowid = rows.rid "
                                     "WHERE rows.path = ? AND s.line = ?", (hit["path"], hit["line"])).fetchone()
            present = set(terms(title + " " + body))
            shared = [w for w in words if w in present]
            if len(shared) >= 2 or identifiers.intersection(shared):
                results.append({**hit, "shared": shared[:5]})
                if len(results) == a.limit:
                    break
        return results


def cmd_graph(corpus: Corpus, a) -> list[dict]:
    """Report each relation with its evidence. Folder and name similarities are only candidates."""
    with closing(open_index(corpus)) as db:
        return graph_rows(corpus, a, db)


def direct_edges(db, rel):
    """Use the indexed endpoints. Stream matching keys and let callers deduplicate files."""
    for relation, how, sql in (
        ("imports", "import", "SELECT t.path FROM edges e JOIN tkeys t USING(key) WHERE e.src=? AND t.path!=e.src"),
        ("imported-by", "import", "SELECT e.src FROM tkeys t JOIN edges e USING(key) WHERE t.path=? AND e.src!=t.path"),
        ("cites", "link", "SELECT dst FROM citations JOIN files ON path=dst WHERE src=? AND why IS NULL"),
        ("cited-by", "link", "SELECT src FROM citations JOIN files ON path=dst WHERE dst=? AND why IS NULL"),
    ):
        for path, in db.execute(sql, (rel,)):
            yield path, relation, how


def graph_rows(corpus, a, db):
    allowed = set(corpus.files)
    rel = resolve_arg(corpus, a.target)
    groups: dict[tuple, set] = {}
    history_weight: dict[str, float] = {}

    def add(kind: str, path: str, name: str | None, how: str) -> None:
        if path in allowed:
            names = groups.setdefault((kind, path, how), set())
            if name and isinstance(names, set):
                names.add(name)

    def how_by_name(name: str) -> str:
        """`name` when exactly one file defines it and it looks like an identifier, not a word."""
        n = db.execute("SELECT count(DISTINCT path) FROM defs WHERE name = ?", (name,)).fetchone()[0]
        shaped = bool(re.search(r"[a-z][A-Z]|_.|^[A-Z]\w{3,}", name)) or len(name) >= 10
        return "name" if n <= 1 and shaped else "candidate"
    if rel and (corpus.root / rel).is_file():
        for (name,) in db.execute("SELECT DISTINCT name FROM defs WHERE path = ?", (rel,)):
            add("defines", rel, name, "definition")
        for name, path in db.execute("SELECT DISTINCT u.name, d.path FROM uses u JOIN defs d ON d.name = u.name "
                                     "WHERE u.path = ? AND d.path != ?", (rel, rel)):
            add("uses", path, name, how_by_name(name))
        for name, path in db.execute("SELECT DISTINCT d.name, u.path FROM defs d JOIN uses u ON u.name = d.name "
                                     "WHERE d.path = ? AND u.path != ?", (rel, rel)):
            add("used-by", path, name, how_by_name(name))
        for path, relation, how in direct_edges(db, rel):
            add(relation, path, None, how)
        if getattr(a, "history", True) and refresh_history(db, corpus.root):
            pairs = changed_with(db, rel, allowed)
            history_weight.update((path, w) for path, w, _s in pairs)
            for path, _w, subjects in pairs:
                for subject in subjects:
                    add("changed-with", path, subject, "history")
                groups[("changed-with", path, "history")] = list(subjects)   # keep commit order, newest first
        mine = family(rel)
        for (path,) in db.execute("SELECT path FROM files WHERE why IS NULL AND path != ?", (rel,)):
            if Path(path).parent == Path(rel).parent:
                add("same-folder", path, None, "path")
            if mine and family(path) == mine:
                add("same-family", path, mine, "path")
    else:
        for (path,) in db.execute("SELECT DISTINCT path FROM defs WHERE name = ?", (a.target,)):
            add("defined-in", path, a.target, "definition")
        how = how_by_name(a.target)
        for (path,) in db.execute("SELECT DISTINCT path FROM uses WHERE name = ?", (a.target,)):
            add("used-by", path, a.target, how)
        if not groups:
            raise Usage(f"{a.target} is neither a file under {corpus.root} nor a name defined or used there; "
                        "name a file from the current folder or the root, or a function, class or type name")
    order = ("defines", "defined-in", "imports", "uses", "imported-by", "used-by", "cites", "cited-by", "changed-with",
             "same-folder", "same-family")
    trust = {"link": 0, "definition": 0, "import": 0, "history": 0, "path": 0, "name": 1, "candidate": 2}   # resolved links before guesses
    rows = sorted(groups.items(), key=lambda kv: (order.index(kv[0][0]), trust[kv[0][2]], -history_weight.get(kv[0][1], 0.0),
                                                  -len(kv[1]), kv[0][1]))
    a.matched = len(rows)
    shown, per = [], {}
    for (kind, path, how), names in rows:   # --limit applies per relation, so every relation shows
        per[kind] = per.get(kind, 0) + 1
        if per[kind] <= a.limit:
            shown.append({"rel": kind, "path": path, "how": how,
                          "names": list(names) if kind == "changed-with" else sorted(names)})
    a.per_relation = {k: (sum(1 for (kind, _p, how) in groups if kind == k and how != "candidate"),
                          sum(1 for (kind, _p, how) in groups if kind == k and how == "candidate")) for k in per}
    return shown


def cmd_outline(corpus: Corpus, a) -> list[dict]:
    rel, lines = read_file(corpus, a.file)
    return [{"path": rel, "line": s["line"], "end": s["end"], "level": s["level"], "name": s["title"]}
            for s in sections(rel, lines)]


def cmd_open(corpus: Corpus, a) -> list[dict]:
    rel, lines = read_file(corpus, a.file)
    want = a.section.strip()
    if getattr(a, "lines", None) is not None:
        if a.lines < 1 or not re.fullmatch(r"[0-9]{1,10}", want) or not 1 <= int(want) <= len(lines):
            raise Usage(f"give a starting line in {rel} (length {len(lines)}) and a positive --lines count")
        start = int(want)
        end = min(len(lines), start + a.lines - 1)
        return [{"path": rel, "line": start, "end": end, "text": "\n".join(lines[start - 1:end])}]
    s = select_section(rel, sections(rel, lines), want)
    return [{"path": rel, "line": s["line"], "end": s["end"], "name": s["title"],
             "text": "\n".join(lines[s["line"] - 1:s["end"]])}]


def select_section(rel, secs, want):
    match = [s for s in secs if (want.isdigit() and s["line"] == int(want)) or s["title"] == want]
    if not match:
        match = [s for s in secs if s["title"].lower() == want.lower()]
    if len(match) != 1:
        found = ", ".join(f"{s['title']} (line {s['line']})" for s in (match or secs)[:20])
        raise Usage(f"{'no' if not match else 'more than one'} section {want!r} in {rel}; "
                    f"name one by title or line: {found or 'the file has no sections'}")
    return match[0]


LINK = re.compile(r"(?<!!)\[[^\]]{0,500}\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
WIKI = re.compile(r"\[\[([^\]|]+)(?:\|[^\]]*)?\]\]")
INLINE_CODE = re.compile(r"`[^`]*`")


def slug(title: str) -> str:
    """The anchor GitHub and Obsidian give a heading."""
    t = re.sub(r"[^\w\- ]", "", title.strip().lower())
    return t.replace(" ", "-")


def markdown_lines(lines):
    in_fence = False
    for i, line in enumerate(lines, 1):
        if FENCE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        text = INLINE_CODE.sub("", line)
        yield i, text


def local_links(rel, text):
    for target in LINK.findall(text):
        if re.match(r"^[a-z][a-z0-9+.-]*:", target, re.I):
            continue  # a URL or mailto: outside the repo
        path_part, _, anchor = target.partition("#")
        dest = rel if not path_part else os.path.normpath(
            os.path.join(os.path.dirname(rel), path_part.replace("%20", " ")))
        yield target, dest, anchor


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
        for i, text in markdown_lines(lines):
            for target, dest, anchor in local_links(rel, text):
                why = None
                if dest.startswith("..") or not (corpus.root / dest).exists():
                    why = "no such file"
                elif anchor and Path(dest).suffix.lower() in MD_SUFFIXES and slug(urllib.parse.unquote(anchor)) not in anchors_of(dest):
                    why = f"no heading #{anchor}"
                if why:
                    broken.append({"path": rel, "line": i, "target": target, "why": why})
            for target in WIKI.findall(text):
                name, _, anchor = target.partition("#")
                found = notes.get(Path(name.strip()).name.lower().removesuffix(".md"), [])
                why = None
                if name.strip() and not found:
                    why = "no such note"
                elif anchor and slug(urllib.parse.unquote(anchor)) not in anchors_of(found[0] if name.strip() else rel):
                    why = f"no heading #{anchor}"
                if why:
                    broken.append({"path": rel, "line": i, "target": f"[[{target}]]", "why": why})
    return broken


def repos_in(root: Path) -> list[str]:
    """Find sibling projects only in a non-repo root."""
    if any((root / m).exists() for m in REPO_MARKS):
        return []
    found = [d.name for d in sorted(root.iterdir()) if d.is_dir() and not d.is_symlink()
             and not d.name.startswith(".") and d.name not in SKIP_DIRS
             and any((d / m).exists() for m in REPO_MARKS)]
    return found if len(found) >= 2 else []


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
    repos = repos_in(root)
    bases = [f"{r}/" for r in repos] or [""]
    config = {lane: [b + d for b in bases for d in names if (root / b / d).is_dir()]
              for lane, names in CONVENTIONS.items()}
    config["exclude"] = [b + d for b in bases for d in OUTPUT_DIRS if (root / b / d).is_dir()]
    if repos:
        config["repos"] = repos
    kg.mkdir(exist_ok=True)
    (kg / ".gitignore").write_bytes(b"# kg's local folder stays out of git\n*\n")
    path.write_bytes((json.dumps(config, indent=2) + "\n").encode("utf-8"))
    return {"path": str(path), **config}


def map_edges(db, paths):
    for how, sql in (("link", "SELECT src, dst FROM citations"),
                     ("import", "SELECT e.src, t.path FROM edges e JOIN tkeys t ON t.key = e.key")):
        for x, y in db.execute(sql + " ORDER BY 1, 2"):
            if x != y and x in paths and y in paths:
                yield x, y, how


def waypoint_rows(corpus, paths, hits, n, focus):
    """Shortest paths from each group to ONE shared literal occurrence, within this scope."""
    groups = [{} for _ in range(n + 1)]
    for path, _, witnesses in hits:
        for number, witness in witnesses.items():
            groups[number - 1][path] = witness
    targets = groups.pop()
    if not targets:
        focus["status"] = "no target"
        return
    for number, group in enumerate(groups, 1):
        if not group:
            focus["status"] = f"missing pin {number}"
            return
    trees, common, budget = [], set(targets), WAYPOINT_EDGES
    with closing(open_index(corpus)) as db:
        for origins in groups:
            tree = {p: (0, None, "start") for p in origins}
            queue, remaining = deque(origins), common.difference(origins)
            while queue and remaining:
                path = queue.popleft()
                for dest, relation, how in direct_edges(db, path):
                    budget -= 1
                    if budget < 0:
                        raise Usage("waypoint edge limit reached, narrow the project root or use fewer pins")
                    if dest in paths and dest not in tree:
                        edge = "reverse " + how if relation.endswith("-by") else how
                        tree[dest] = (tree[path][0] + 1, path, edge)
                        queue.append(dest)
                        remaining.discard(dest)
                        if not remaining:
                            break
            trees.append(tree)
            common.intersection_update(tree)
    if not common:
        focus["status"] = "no common route"
        return

    def distance(path):
        hops = [tree[path][0] for tree in trees]
        return max(hops), sum(hops), path

    goal = min(common, key=distance)
    focus["target"] = {"path": goal, "line": targets[goal]["line"]}
    for origins, tree in zip(groups, trees):
        route = []
        path = goal
        while path is not None:
            depth, parent, edge = tree[path]
            route.append(dict(path=path, remaining=tree[goal][0] - depth, edge=edge))
            path = parent
        route[-1].update(origins[route[-1]["path"]])
        for row in reversed(route):
            yield {**row, "pin": route[-1]["pin"]}


def intersections(corpus, a, scope, focus):
    """One witness per anchor and region. Only direct witnesses seed the one-hop expansion."""
    needles = [s.casefold() for s in a.pin]
    n = len(needles) + len(a.at)
    if not 1 <= n <= 8 or any(not s.strip() for s in needles):
        raise Usage("give one to eight nonempty --pin phrases or --at path:line locations")
    phrases = [(i, w, 0) for i, w in enumerate(needles, 1)]
    for alt, (number, text) in enumerate(a.alt, 1):
        word = text.casefold().strip()
        if (alt > 8 or not re.fullmatch("[1-8]", number) or int(number) > len(needles)
                or not word or any(word == w for _, w, _ in phrases)):
            raise Usage("use up to eight distinct --alt PIN PHRASE values for existing numbered --pin phrases")
        phrases.append((int(number), word, alt))
    if a.waypoint is not None:
        phrases.append((n + 1, a.waypoint.casefold(), 0))
    paths = {p for p in corpus.files if not scope or p == scope or p.startswith(scope + "/")}
    anchors = {}
    for number, loc in enumerate(a.at, len(needles) + 1):
        path, _, raw = loc.rpartition(":")
        if path not in paths or not re.fullmatch(r"[1-9][0-9]{0,9}", raw):
            raise Usage("use --at with a repo-relative file and line inside the current scope")
        anchors.setdefault(path, {})[number] = int(raw)

    def direct():
        for path in sorted(paths if phrases else anchors):
            text = corpus.lines(path)
            fixed = anchors.get(path, {})
            if fixed and (text is None or max(fixed.values()) > len(text)):
                raise Usage("pinned line unavailable, check the file with explore --view outline")
            if not text:
                continue
            choices = phrases if not a.alt or Path(path).suffix.lower() in MD_SUFFIXES else [
                item for item in phrases if not item[2]]
            if not fixed:
                folded_text = "\n".join(text).casefold()
                if not any(w in folded_text for _, w, _ in choices):
                    continue
            headings = None
            group, evidence = 0, {}
            for i, line in enumerate(text, 1):
                folded = line.casefold()
                found = [(j, alt) for j, w, alt in choices if w in folded]
                found.extend((j, 0) for j, pos in fixed.items() if pos == i)
                if not found:
                    continue
                if a.zoom == "section":
                    if headings is None:
                        headings = [s["line"] for s in sections(path, text)]
                    pos = bisect_right(headings, i)
                    key = headings[pos - 1] if pos else 1
                else:
                    key = i if a.zoom == "line" else 1
                if evidence and key != group:
                    yield path, group, evidence
                    evidence = {}
                group = key
                for j, alt in found:
                    if j not in evidence or (not alt and "alt" in evidence[j]):
                        evidence[j] = {"pin": j, "line": i}
                        if alt:
                            evidence[j]["alt"] = alt
                if not a.alt and a.waypoint is None and len(evidence) == n and a.zoom in ("file", "graph"):
                    break
            if evidence:
                yield path, group, evidence

    def expanded():
        if a.zoom != "graph":
            yield from direct()
            return
        seeds = {p: ev for p, _, ev in direct()}
        regions = {p: dict(ev) for p, ev in seeds.items()}
        with closing(open_index(corpus)) as db:
            for x, y, how in map_edges(db, paths):
                for src, dst in ((x, y), (y, x)):
                    if src in seeds:
                        for j, anchor in seeds[src].items():
                            regions.setdefault(dst, {}).setdefault(j, {**anchor, "via": src, "how": how})
        for path, ev in regions.items():
            yield path, 1, ev

    def rank(item):
        path, start, ev = item
        return -len(ev), sum("via" in w for w in ev.values()), path, start

    if a.waypoint is not None:
        yield from waypoint_rows(corpus, paths, direct(), n, focus)
        return
    matches = (r for r in expanded() if not a.all_pins or len(r[2]) == n)
    for path, start, ev in nsmallest(a.offset + a.limit + 1, matches, key=rank):
        witnesses = [ev[j] for j in sorted(ev)]
        yield {"path": path, "line": start, "pins": witnesses, "of": n}


def explore(corpus: Corpus, a) -> str:
    """A stateless viewport. Charge for the complete serialized page, including its cursor."""
    if not 1024 <= a.budget <= 16384 or a.offset < 0 or a.line < 1:
        raise Usage("use --budget 1024..16384 bytes, --offset >= 0 and --line >= 1")
    rel = resolve_arg(corpus, a.file) if a.file else ""
    if rel is None:
        raise Usage("path outside the repo or missing, start with kg explore")
    folder = (corpus.root / rel).is_dir()
    if a.alt and not a.pin:
        raise Usage("give a --pin before adding --alt PIN PHRASE")
    if a.waypoint is not None:
        if not a.waypoint.strip() or a.zoom not in (None, "graph"):
            raise Usage("give a nonempty --waypoint phrase and omit --zoom or use graph")
        if not folder and not (a.pin or a.at):
            a.at, a.line = [f"{rel}:{a.line}"], 1
            rel, folder = "", True
        a.zoom = "graph"
    pinned = bool(a.pin or a.at)
    if pinned and (a.view != "map" or a.section or a.line != 1):
        raise Usage("use pins on the map, with --at path:line for an exact location")
    if not pinned and (a.zoom or a.all_pins):
        raise Usage("add --pin or --at before selecting a zoom or requiring all pins")
    focus = {"path": rel or "."}
    if pinned:
        a.zoom = a.zoom or "line"
        focus["zoom"] = a.zoom
    if folder:
        if a.section or a.line != 1:
            raise Usage("choose a file before selecting a line or section")
        if a.view not in ("map", "search"):
            raise Usage("choose a file for this view, or use --view map on the folder")
    else:
        _, lines = read_file(corpus, a.file)
        if a.line > max(len(lines), 1):
            raise Usage(f"past the end of the file ({len(lines)} lines), start at --line 1")
        focus.update(lines=len(lines), bytes=corpus.sizes[rel])
        secs = sections(rel, lines)
        scope = select_section(rel, secs, a.section.strip()) if a.section else None
        stop = scope["end"] if scope else len(lines)
        if scope:
            if a.line == 1:
                a.line = scope["line"]
            if not scope["line"] <= a.line <= stop:
                raise Usage("line outside the selected section, omit --line or choose a line inside it")
            focus.update(scope_start=scope["line"], scope_end=stop)
        focus.update(at=a.line, sections=len(secs))
        here = enclosing(secs, a.line)
        if here:
            focus.update(section=here["title"][:48], start=here["line"], end=here["end"])
        start = here["line"] if here else a.line
        focus["parent"] = next((x["line"] for x in reversed(secs) if x["line"] < start <= x["end"]), None)
        focus["previous"] = next((x["line"] for x in reversed(secs) if x["line"] < start), None)
        focus["next_section"] = next((x["line"] for x in secs if x["line"] > a.line), None)
    if (a.view in ("find", "search")) != bool(a.term):
        raise Usage("use --view find or search with a nonempty --term, or omit --term for other views")
    if a.view == "search" and rel:
        raise Usage("search starts at the repo root, omit the path or use --view find in a file")
    if a.kind and a.view not in ("related", "search"):
        raise Usage("--kind filters --view related or search, omit it for other views")

    def file_row(path):
        text = corpus.lines(path)
        if text is None:
            return {"path": path, "unavailable": "binary, link, oversized or unreadable"}
        return {"path": path, "lines": len(text), "bytes": corpus.sizes[path]}

    def suggestions(limit, index=None):
        seed = a.section or (str(here["line"]) if here and a.line > 1 else None)
        query = argparse.Namespace(file=a.file, section=seed, kind=a.kind, limit=limit)
        for hit in cmd_related(corpus, query, index):
            yield {"path": hit["path"], "line": hit["line"], "name": hit["name"][:64], "shared": hit["shared"]}

    def rows():
        # JSON escapes a supplementary character as two six-byte sequences.
        width = min(256, a.budget // 20)
        if pinned:
            yield from intersections(corpus, a, rel, focus)
        elif a.view == "search":
            query = argparse.Namespace(words=[a.term], kind=a.kind, limit=1000)
            for hit in cmd_search(corpus, query):
                yield {"path": hit["path"], "line": hit["line"], "name": hit["name"][:64]}
        elif folder:
            prefix = rel + "/" if rel else ""
            children = Counter(p[len(prefix):].split("/")[0] for p in corpus.files if p.startswith(prefix))
            for name in sorted(children):
                path = prefix + name
                yield ({"path": path, "files": children[name]} if (corpus.root / path).is_dir()
                       else {"path": path})
        elif a.view == "outline":
            for sec in secs:
                if sec["end"] >= a.line and sec["line"] <= stop and (not scope or sec["line"] >= scope["line"]):
                    yield {"line": sec["line"], "end": sec["end"], "name": sec["title"][:96],
                           "lines": sec["end"] - sec["line"] + 1}
        elif a.view in ("read", "find"):
            for i in range(a.line - 1, stop):
                line = lines[i]
                if a.term:
                    match = re.search(re.escape(a.term), line, re.I)
                    if match:
                        col = max(0, match.start() - 24)
                        yield {"line": i + 1, "column": col + 1, "text": line[col:col + width]}
                    continue
                for col in range(0, max(1, len(line)), width):
                    yield {"line": i + 1, "column": col + 1, "text": line[col:col + width]}
        elif a.view == "related":
            yield from suggestions(30)
        else:
            query = argparse.Namespace(target=a.file, limit=len(corpus.files) + 1, history=False)
            with closing(open_index(corpus)) as db:
                edges = graph_rows(corpus, query, db)
                inferred = list(suggestions(5, db))
            seen = {rel}
            for edge in edges:
                if edge["path"] != rel and edge["how"] != "path":
                    seen.add(edge["path"])
                    yield {"path": edge["path"], "rel": edge["rel"], "how": edge["how"]}
            for row in inferred:
                if row["path"] not in seen:
                    seen.add(row["path"])
                    yield row
            for edge in edges:
                if edge["path"] not in seen:
                    seen.add(edge["path"])
                    yield {"path": edge["path"], "rel": edge["rel"], "how": edge["how"]}

    def display(row):
        def alternative(pin):
            return f" alt {pin['alt']}" if "alt" in pin else ""
        label = plain(row.get("path", row.get("name", "")))
        if "text" in row:
            text = re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", row["text"])
            return f"{row['line']}:{row['column']} {text}"
        if "line" in row:
            label += f":{row['line']}"
        if "end" in row and "line" in row:
            label += f"-{row['end']}"
        if "files" in row:
            return f"{label}/  {row['files']} files"
        if "unavailable" in row:
            return f"{label}  {row['unavailable']}"
        if "lines" in row:
            label += f"  {row['lines']} lines"
        if "bytes" in row:
            label += f"  {row['bytes']} B"
        if "at" in row:
            label += f"  at {row['at']}  {row['sections']} sections"
            if "section" in row:
                label += f"  {plain(row['section'])} {row['start']}-{row['end']}"
            if row["parent"]:
                label += f"  parent {row['parent']}"
            if "scope_start" in row:
                label += f"  scope {row['scope_start']}-{row['scope_end']}"
            label += f"  prev {row['previous'] or '-'}  next {row['next_section'] or '-'}"
        if "path" in row and "name" in row:
            label += "  " + plain(row["name"])
        if "zoom" in row:
            label += "  zoom " + row["zoom"]
        if "status" in row:
            label += "  " + row["status"]
        if "target" in row:
            label += f"  target {plain(row['target']['path'])}:{row['target']['line']}"
        if "remaining" in row:
            label += f"  #{row['pin']} {row['edge']}  {row['remaining']} hops left" + alternative(row)
        if "pins" in row:
            label += f"  {len(row['pins'])}/{row['of']}"
            for pin in row["pins"]:
                via = f"{pin['how']} {plain(pin['via'])}:" if "via" in pin else ""
                label += f"  #{pin['pin']} {via}L{pin['line']}"
                label += alternative(pin)
        if "shared" in row:
            label += "  shared " + ", ".join(row["shared"])
        if "rel" in row:
            label += f"  {row['rel']} ({row['how']})"
        return label

    page = []
    def encode(cursor):
        if a.json:
            return json.dumps({"view": a.view, "focus": focus, "results": page, "next": cursor,
                               "skipped": len(corpus.skipped)}, separators=(",", ":"))
        footer = f"more --offset {cursor}" if cursor is not None else "end"
        if a.view == "related":
            footer += "  top 30 candidates"
        elif a.view == "search":
            footer += "  top 1000 files"
        if corpus.skipped:
            footer += f"  skipped {len(corpus.skipped)}"
        return "\n".join([a.view + "  " + display(focus), *(display(r) for r in page), footer])

    cursor = None
    for index, row in enumerate(rows()):
        if index < a.offset:
            continue
        if len(page) == a.limit:
            cursor = index
            break
        if "path" in row and "files" not in row:
            row.update(file_row(row["path"]))
        page.append(row)
        if len(encode(index + 1).encode()) + 1 > a.budget:
            page.pop()
            cursor = index
            break
    out = encode(cursor)
    if (not page and cursor is not None) or len(out.encode()) + 1 > a.budget:
        raise Usage("one entry exceeds the page budget, increase --budget up to 16384 or narrow the path")
    return out


def render(command: str, results: list[dict]) -> str:
    out = []
    if command == "find":
        for g in results:
            where = f"  in {g['name']} (line {g['section_line']})" if g["name"] else ""
            out.append(f"{plain(g['path'])}{where}")
            out += [f"  {h['line']}: {h['text']}" for h in g["hits"]]
    elif command == "search":
        out = [f"{plain(r['path'])}:{r['line']}  {r['name']}  [{r['lane']}]" for r in results]
    elif command == "related":
        out = [f"{plain(r['path'])}:{r['line']}  {r['name']}  [shared: {', '.join(r['shared'])}]" for r in results]
    elif command == "outline":
        out = [f"{r['line']:>6}  {'  ' * (r['level'] - 1)}{r['name']}" for r in results]
    elif command == "open":
        out = [results[0]["text"]]
    elif command == "recent":
        for r in results:
            shown = plain(", ".join(r["files"][:4])) + (f", +{len(r['files']) - 4} more" if len(r["files"]) > 4 else "")
            what = f"{r['sha'][:8]}  {r['subject']}" if "sha" in r else r["state"]
            out.append(f"{r['date']}  {what}  ({shown or 'no files'})")
    elif command == "graph":
        last = None
        for r in results:
            if r["rel"] != last:
                last = r["rel"]
                out.append(f"{last}:")
            names = f"  ({', '.join(r['names'][:6])}{', ...' if len(r['names']) > 6 else ''})" if r["names"] else ""
            out.append(f"  {plain(r['path'])}  [{r['how']}]{names}")
    elif command == "links":
        out = [f"{plain(r['path'])}:{r['line']}  {r['target']}  ({r['why']})" for r in results]
    # Keep indentation and line breaks in excerpts. Only the renderer sees
    # this transformation, so JSON callers can reopen the original paths.
    return re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]+", " ", "\n".join(out))


def parser() -> argparse.ArgumentParser:
    title, details = __doc__.strip().split("\n\n", 1)
    ap = argparse.ArgumentParser(prog="kg", description=title, epilog=details,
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
    p.add_argument("--kind", choices=("code", "markdown"), help="restrict by file extension, independent of --in")
    p = sub.add_parser("related", parents=[common], help="find sections sharing terms with a file or section")
    p.add_argument("file")
    p.add_argument("--section", help="a heading, definition or its starting line")
    p.add_argument("--kind", choices=("code", "markdown"), help="restrict results by extension")
    p.add_argument("--limit", type=int, default=5, help="maximum candidates (default 5)")
    p = sub.add_parser("explore", parents=[common], help="bounded pages of paths, relationships or text")
    p.add_argument("file", nargs="?", help="file or folder, default repo root")
    p.add_argument("--view", choices=("map", "outline", "read", "find", "related", "search"), default="map")
    p.add_argument("--term", help="words for search or literal case-insensitive text for find")
    p.add_argument("--line", type=int, default=1, help="first line to read, find or outline")
    p.add_argument("--section", help="zoom to a heading or definition by title or start line")
    p.add_argument("--kind", choices=("code", "markdown"), help="related target files")
    p.add_argument("--pin", action="append", default=[], help="literal phrase to track, repeat for overlap")
    p.add_argument("--alt", nargs=2, action="append", default=[], metavar=("PIN", "PHRASE"),
                   help="alternative wording for a numbered phrase pin in Markdown, up to eight")
    p.add_argument("--waypoint", help="shortest routes from each pin to one shared literal match")
    p.add_argument("--at", action="append", default=[], help="pin a repo-relative path:line, repeatable")
    p.add_argument("--zoom", choices=("line", "section", "file", "graph"), help="pin neighborhood (default line)")
    p.add_argument("--all-pins", action="store_true", help="show only complete intersections")
    p.add_argument("--budget", type=int, default=4096, help="page bytes, 1024..16384 (default 4096)")
    p.add_argument("--limit", type=int, default=12, help="page rows (default 12)")
    p.add_argument("--offset", type=int, default=0, help="resume from the previous page's next offset")
    p = sub.add_parser("outline", parents=[common], help="the headings and definitions in a file")
    p.add_argument("file")
    p = sub.add_parser("open", parents=[common], help="print one section of a file")
    p.add_argument("file")
    p.add_argument("section", help="its title, or the line it starts on")
    p.add_argument("--lines", type=int, help="read at most this many lines from a numeric start")
    p = sub.add_parser("recent", parents=[common], help="uncommitted work and the latest commits, or files by time with no git")
    p.add_argument("--limit", type=int, default=20, help="rows to print (default 20)")
    p = sub.add_parser("graph", parents=[common], help="what a file or name links to, and how each link was found")
    p.add_argument("target", help="a file (from the current folder or the root) or a definition's name")
    p.add_argument("--limit", type=int, default=20, help="files to print per relation (default 20)")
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
                  if a.json else f"wrote {plain(made['path'])}; edit it to match where this repo keeps its code,"
                  " tests, docs and vault")
            return 0
        if getattr(a, "limit", 1) < 1:
            raise Usage("--limit must be at least 1")
        single = a.command in ("open", "outline") or (a.command == "explore" and a.view in ("outline", "read", "find"))
        config = load_config(root) or ({} if single else {"repos": repos_in(root)})
        corpus = Corpus(root, config, a.lane, walk=not single)
        if a.command == "explore":
            print(explore(corpus, a))
            return 0
        results = {"find": cmd_find, "search": cmd_search, "outline": cmd_outline, "open": cmd_open,
                   "graph": cmd_graph, "related": cmd_related, "recent": cmd_recent,
                   "links": cmd_links}[a.command](corpus, a)
    except (Usage, OSError, sqlite3.Error) as exc:
        message = plain(str(exc))
        if a.command == "explore" and len(message) > 220:
            message = message[:180] + "... check the path and retry with a narrower view"
        print(f"kg: {message}", file=sys.stderr)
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
        elif a.command == "graph":
            print("; ".join(f"{k}: {n} file(s)" + (f" + {c} candidate(s)" if c else "")
                            for k, (n, c) in a.per_relation.items()) + f"; at most {a.limit} shown per relation")
        elif not results:
            print({"related": "kg: no candidate shares enough terms, try search with different words",
                   "search": "kg: no section matches", "recent": "kg: nothing recent: no commits and no text files"}
                  .get(a.command, "kg: no headings or definitions"))
        if corpus.skipped:   # named in --json; one line here, so the answer stays readable
            whys = sorted({s["why"].split(" (")[0] for s in corpus.skipped})
            print(f"kg: skipped {len(corpus.skipped)} file(s) ({', '.join(whys)}); --json lists them", file=sys.stderr)
    return 1 if a.command == "links" and a.check and results else 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):   # file names and text are UTF-8 on every OS
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
