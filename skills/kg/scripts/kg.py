#!/usr/bin/env python3
"""kg: one front door over the code-kg and markdown-kg engines.

One product, two engines: the code graph of a repo and the markdown graph of
each docs lane (`docs/`, `kb/`, ...). `kg` finds every graph around a path,
searches them all in one call with one fused, lane-labeled hit list,
outlines one file, follows one file's links both ways across code and docs,
and opens any hit, outline line or link by its id. Each engine still owns its
own store, refresh and deeper commands; `kg` reaches them through their
command lines only.

Examples:
  kg.py graphs
  kg.py search "invoice totals"
  kg.py search ~/dev/<repo> "invoice totals" --lane docs --json
  kg.py outline src/billing.py
  kg.py backlinks src/billing.py
  kg.py read 'code:src/billing.py::Invoice.total'
  kg.py read 'docs:SPEC#Goal > Scope'
"""
from __future__ import annotations

import argparse
import os
import posixpath
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve()
LIB_DIR = str(HERE.parents[3] / "lib")
if LIB_DIR not in sys.path:
    sys.path.insert(0, LIB_DIR)
try:
    from kg_core import (NO_TERMS, RRF_K, emit, find_code_db, glob_match,
                         ignored_by, load_ws_config, read_ignore_rules,
                         ro_connect, run_cli, run_sibling, stored_ingested_at,
                         ws_value)
except ModuleNotFoundError as e:
    if e.name != "kg_core":
        raise
    sys.exit(f"error: kg needs {LIB_DIR}/kg_core.py; install the skill from"
             " the repo it ships in")

SKILLS = HERE.parents[2]
CODE_CLI = SKILLS / "code-kg" / "scripts" / "code_kg.py"
MD_CLI = SKILLS / "markdown-kg" / "scripts" / "markdown_kg.py"
CODE, MARKDOWN = "code-kg", "markdown-kg"
NO_TERMS_REASON = "no searchable terms"


def notice(msg: str) -> None:
    print(f"kg: {msg}", file=sys.stderr)


def usage(msg: str) -> int:
    print(f"error: {msg}", file=sys.stderr)
    return 2


# ---------- discovery ----------
def discover(path: Path, meta: dict | None = None) -> tuple[list[dict], list[str]]:
    """(lanes, not-indexed labels) around `path`, presence only: nothing is
    refreshed. The code lane comes first, then the markdown lanes in the
    order markdown-kg lists them. A lane whose label would break a hit id
    (`:`) or reads as the code lane, or whose path would break a `--graphs`
    list (`,`), is skipped with a notice."""
    lanes = []
    db = find_code_db(path)
    if db:
        lanes.append({"lane": "code", "engine": CODE,
                      "path": str(db.parent.parent), "db": db,
                      "legacy": db.parent.name == ".code-kg"})
    found, why = run_sibling(MD_CLI, MARKDOWN, ("graphs", str(path)))
    if meta is not None and found is not None:
        meta["root"] = found.get("root")
    if found is None:
        notice(f"markdown lanes not listed: {why}")
        return lanes, []
    for g, excluded in ([(g, False) for g in found["graphs"]]
                        + [(g, True) for g in found.get("excluded", [])]):
        if ":" in g["label"] or "," in g["path"] or g["label"] == "code":
            notice(f"skipped markdown lane {g['label']!r}: its label holds"
                   " ':' or is 'code', or its path holds ','")
            continue
        lanes.append({"lane": g["label"], "engine": MARKDOWN,
                      "path": g["path"], "legacy": g["legacy"],
                      "declared": g.get("declared", False),
                      "excluded": excluded, "hint": g.get("hint"),
                      "ingested_at": g["ingested_at"]})
    for problem in found.get("problems") or []:
        notice(f"config: {problem}")
    # Every displayed path is built from the lane's folder, never its label:
    # `root` and a declared lane's label need not name a folder.
    root = Path(found.get("root") or path)
    for ln in lanes:
        rel = rel_to(ln["path"], root)
        ln["rel"] = "" if rel == "." else rel
    return lanes, [n["label"] for n in found["not_indexed"]]


def resolved(raw: str) -> Path | None:
    p = Path(raw).expanduser().resolve()
    return p if p.exists() else None


# ---------- graphs ----------
NOT_NOTES = {"AGENTS.md", "CLAUDE.md", "README.md"}
CODE_HINT = ("no code graph: `code-kg/scripts/code_kg.py ingest .` from the"
             " workspace root builds one; {what}")
CODE_HINT_NEW = ("it creates .kg/ there with README.md, AGENTS.md, CLAUDE.md and"
                 " .gitignore, which are meant to be committed")
CODE_HINT_ADD = "it adds code-kg's config and database to the existing .kg/"


# Entries one hint or staleness walk reads before it gives up; a huge tree
# gets no hint rather than a slow command.
WALK_LIMIT = 20000


class WalkCapped(Exception):
    """A walk passed WALK_LIMIT entries; its answer is unknown."""


def capped_walk(folder: Path):
    """os.walk without dot-folders; raises WalkCapped after WALK_LIMIT
    entries, so a caller can say "unknown" rather than a wrong answer."""
    seen = 0
    for dirpath, dirnames, filenames in os.walk(folder):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        seen += len(dirnames) + len(filenames)
        if seen > WALK_LIMIT:
            raise WalkCapped(str(folder))
        yield dirpath, filenames


def holds_notes(folder: Path) -> bool:
    try:
        for _, filenames in capped_walk(folder):
            if any(f.endswith(".md") and f not in NOT_NOTES for f in filenames):
                return True
    except WalkCapped:
        return False     # too large to tell; no hint rather than a slow one
    return False


def unspotted_folders(root: Path, lanes: list[dict], not_indexed: list[str]) -> int:
    """Top-level folders under the root that hold notes and are no lane, no
    unindexed spot and not ignored by the root's .kgignore: what kg cannot
    see, as a count."""
    if root == Path.home():
        return 0      # no repo around the path: nothing to count
    taken = {Path(ln["path"]) for ln in lanes if ln["engine"] == MARKDOWN}
    taken |= {root / n for n in not_indexed}
    rules = read_ignore_rules(root, "")
    n = 0
    for d in sorted(root.iterdir()) if root.is_dir() else []:
        if (not d.is_dir() or d.is_symlink() or d.name.startswith(".")
                or d.name in ("PROJECTS", "docs", "kb") or ignored_by(d.name, True, rules)
                or any(t == d or d in t.parents or t in d.parents for t in taken)):
            continue
        n += holds_notes(d)
    return n


def rel_to(path: str, root: Path) -> str:
    try:
        rel = Path(path).relative_to(root).as_posix()
    except ValueError:
        return path
    return "." if rel == "." else rel


def cmd_graphs(args: argparse.Namespace) -> int:
    path = resolved(args.path)
    if path is None:
        return usage(f"path not found: {args.path}")
    meta: dict = {}
    lanes, not_indexed = discover(path, meta)
    root = Path(meta.get("root") or path)
    rows = [{"lane": ln["lane"], "engine": ln["engine"], "path": ln["path"],
             "rel": rel_to(ln["path"], root), "legacy": ln["legacy"],
             "excluded": ln.get("excluded", False), "hint": ln.get("hint"),
             "ingested_at": (stored_ingested_at(ln["db"]) if "db" in ln
                             else ln["ingested_at"])} for ln in lanes]
    hints = []
    if not any(ln["engine"] == CODE for ln in lanes):
        hints.append(CODE_HINT.format(what=CODE_HINT_ADD if (root / ".kg").is_dir()
                                      else CODE_HINT_NEW))
    unspotted = unspotted_folders(root, lanes, not_indexed)
    if unspotted:
        has_code = any(ln["engine"] == CODE for ln in lanes)
        hints.append(f"{unspotted} top-level folder(s) hold notes outside every"
                     " docs lane; " + ("the code lane searches them by file;"
                                       " declare one in .kg/kg.json lanes.extra"
                                       " to search it by section" if has_code else
                                       "declare one in .kg/kg.json lanes.extra"
                                       " to search it"))
    payload = {"root": str(root), "lanes": rows, "not_indexed": not_indexed,
               "unspotted_folders": unspotted, "hints": hints}

    def render(p):
        if not p["lanes"]:
            print("no graphs")
        for r in p["lanes"]:
            line = (f"{r['lane']}  {r['engine']}  ingested"
                    f" {r['ingested_at'] or 'never'}  {r['rel']}")
            if r["excluded"]:
                line += "  EXCLUDED (lanes.exclude; --lane reaches it)"
            elif r["legacy"]:
                line += f"  LEGACY - {r['hint']}" if r["hint"] else "  LEGACY"
            print(line)
        if p["not_indexed"]:
            print("not indexed: " + ", ".join(p["not_indexed"]))
        for h in p["hints"]:
            print(f"hint: {h}")
        return 0
    return emit(args, payload, render)


# ---------- ownership ----------
def lane_excludes(lane_path: Path, file: Path) -> bool:
    """Whether the lane's engine leaves `file` out: it sits under a
    dot-folder, or a `.kgignore` at or below the lane ignores it or a folder
    on its way."""
    parts = file.relative_to(lane_path).parts
    if any(p.startswith(".") for p in parts[:-1]):
        return True
    rules = read_ignore_rules(lane_path, "")
    for i in range(len(parts)):
        sub = "/".join(parts[:i + 1])
        is_dir = i < len(parts) - 1
        if ignored_by(sub, is_dir, rules):
            return True
        if is_dir:
            rules += read_ignore_rules(lane_path / sub, sub)
    return False


def lane_of_file(file: Path, md_lanes: list[dict]) -> dict | None:
    """The markdown lane that owns a `.md` file: the deepest lane whose
    folder holds it and whose engine does not leave it out; None for any
    other file. A note in a lane belongs to markdown-kg, and every other
    file, markdown outside the lanes included, to code-kg."""
    if file.suffix.lower() != ".md":
        return None
    for ln in sorted(md_lanes, key=lambda ln: -len(ln["path"])):
        lane_path = Path(ln["path"])
        if lane_path in file.parents and not lane_excludes(lane_path, file):
            return ln
    return None


def owned_by_markdown(code_lane: dict, rel: str, md_lanes: list[dict]) -> bool:
    return lane_of_file(Path(code_lane["path"]) / rel, md_lanes) is not None


# ---------- search ----------
def code_hit(h: dict) -> dict:
    loc = f"{h['file']}:{h['lines']}"
    if "symbol" in h:
        return {"id": f"code:{h['symbol']}", "location": loc,
                "title": f"{h['kind']} {h['qualname']}"}
    return {"id": f"code:{loc}", "location": loc,
            "title": f"{h['file']} ({h['language']}, {h['role']})"}


def lane_join(ln: dict, rel: str) -> str:
    """A path inside a lane, shown from the workspace root."""
    return posixpath.join(ln.get("rel", ln["lane"]), rel) if ln.get("rel", ln["lane"]) else rel


def md_hit(h: dict, lane: str, ln: dict | None = None) -> dict:
    where = lane_join(ln, h["path"]) if ln else f"{lane}/{h['path']}"
    hit = {"id": f"{lane}:{h['section_id']}",
           "location": f"{where}:{h['lines']}",
           "title": h["heading_path"]}
    if h.get("snippet"):
        hit["snippet"] = h["snippet"]
    return hit


def searched_row(lane: str, payload: dict) -> dict:
    return {"lane": lane, "ingested_at": payload.get("ingested_at"),
            "rung": payload.get("rung") or None, "total": payload["total"]}


def lane_stale(folder: Path, ingested_at: str | None) -> bool | None:
    """Whether a note in the lane changed after its last ingest; a lane kg
    did not refresh is then searched as it was. None: too large to check."""
    if not ingested_at:
        return True
    try:
        since = datetime.fromisoformat(ingested_at.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None
    try:
        for dirpath, filenames in capped_walk(folder):
            for f in filenames:
                if f.endswith(".md"):
                    try:
                        if os.stat(os.path.join(dirpath, f)).st_mtime > since:
                            return True
                    except OSError:
                        continue
    except WalkCapped:
        return None
    return False


TEST_PATTERNS = ["**/tests/**", "**/test/**", "**/__tests__/**", "**/test_*",
                 "**/*_test.*", "**/*.test.*", "**/*.spec.*"]


def search_lanes(selected: list[dict], question: str, limit: int,
                 order: dict, test_patterns: list[str] | None = None
                 ) -> tuple[list, list, list]:
    """Each selected engine searched once: (scored hits, searched rows,
    skipped rows). A hit is (score, lane order, rank, hit). Code hits in
    test files (`test_patterns`) rank after the rest; None keeps the
    engine's order."""
    scored, searched, skipped = [], [], []
    code = [ln for ln in selected if ln["engine"] == CODE]
    md = [ln for ln in selected if ln["engine"] == MARKDOWN]
    if code:
        # A wider window when tests are demoted, so the implementation hits
        # behind them can surface; fusion cuts to `limit` afterwards.
        window = max(limit * 3, 30) if test_patterns else limit
        res, why = run_sibling(CODE_CLI, CODE,
                               ("search", code[0]["path"], question),
                               ("--limit", str(window)))
        if res is None or res["status"] == NO_TERMS:
            skipped.append({"lane": "code", "reason": NO_TERMS_REASON
                            if res else f"failed: {why}"})
        else:
            searched.append(searched_row("code", res))
            # One owner per file: a note inside a searched markdown lane
            # is answered by markdown-kg, by section, never twice.
            # tasks/ is working state with no graph (the lanes standard), so
            # its notes never answer through the code lane either.
            kept = [h for h in res["results"]
                    if not owned_by_markdown(code[0], h["file"], md)
                    and not (h["file"].startswith("tasks/")
                             and h["file"].endswith(".md"))]
            if test_patterns:
                is_test = [any(glob_match(h["file"], p) for p in test_patterns)
                           for h in kept]
                searched[-1]["tests_demoted"] = sum(is_test)
                kept = ([h for h, t in zip(kept, is_test) if not t]
                        + [h for h, t in zip(kept, is_test) if t])
            for rank, h in enumerate(kept, 1):
                scored.append((round(1.0 / (RRF_K + rank), 6), order["code"],
                               rank, {**code_hit(h), "lane": "code",
                                      "engine": CODE}))
    if md:
        # Lanes go to markdown-kg by path: its labels depend on the workspace
        # root it finds above its first lane, which need not be ours. Each
        # row it returns carries the path, which maps it back to our lane.
        by_path = {ln["path"]: ln["lane"] for ln in md}
        res, why = run_sibling(MD_CLI, MARKDOWN,
                               ("search", md[0]["path"], question),
                               (f"--graphs={','.join(by_path)}",
                                "--limit", str(limit)))
        if res is None or res["status"] == NO_TERMS:
            skipped += [{"lane": ln["lane"], "reason": NO_TERMS_REASON
                         if res else f"failed: {why}"} for ln in md]
        else:
            mine = {g["graph"]: by_path[g["path"]] for g in res["graphs"]
                    if g.get("path") in by_path}
            searched += [searched_row(mine[g["graph"]], g)
                         for g in res["graphs"] if g["graph"] in mine]
            # The engine refreshes only the first lane it was given.
            for row in searched:
                ln = next((x for x in md[1:] if x["lane"] == row["lane"]), None)
                if ln is not None:
                    row["stale"] = lane_stale(Path(ln["path"]), row["ingested_at"])
            # A lane the engine answered under a path we did not send is
            # reported, not dropped and not a crash.
            skipped += [{"lane": ln["lane"], "reason": "failed: markdown-kg"
                         " returned no row for this lane"}
                        for ln in md if ln["lane"] not in mine.values()]
            ranks: dict[str, int] = {}
            by_label = {ln["lane"]: ln for ln in md}
            for h in res["results"]:
                lane = mine.get(h["graph"])
                if lane is None:
                    continue
                # One owner per note: a parent lane's copy of a note a deeper
                # selected lane owns is dropped.
                owner = lane_of_file(Path(by_label[lane]["path"]) / h["path"], md)
                if owner is not None and owner["lane"] != lane:
                    continue
                ranks[lane] = ranks.get(lane, 0) + 1
                scored.append((h["fused"], order[lane], ranks[lane],
                               {**md_hit(h, lane, by_label[lane]), "lane": lane,
                                "engine": MARKDOWN}))
    return scored, searched, skipped


def cmd_search(args: argparse.Namespace) -> int:
    path = resolved(args.path)
    if path is None:
        return usage(f"path not found: {args.path}")
    meta: dict = {}
    lanes, not_indexed = discover(path, meta)
    if not lanes:
        print(f"error: no graphs around {path}"
              + (f"; not indexed: {', '.join(not_indexed)}" if not_indexed
                 else "; index one with code-kg or markdown-kg `ingest`"),
              file=sys.stderr)
        return 1
    known = [ln["lane"] for ln in lanes]
    # A path inside a non-root lane that sits off the standard spots
    # (declared or legacy) searches that lane alone: such a lane is kept
    # apart on purpose, and fusing it with the spots mixes its hits in.
    apart = [ln for ln in lanes if ln["engine"] == MARKDOWN and ln["lane"] != "root"
             and (ln["legacy"] or ln["declared"]) and not ln["excluded"]
             and (path == Path(ln["path"]) or Path(ln["path"]) in path.parents)]
    default = ([apart[-1]["lane"]] if apart
               else [ln["lane"] for ln in lanes if not ln.get("excluded")])
    wanted = args.lane or default
    for label in wanted:
        if label in not_indexed:
            return usage(f"lane {label!r} is not indexed")
        if label not in known:
            return usage(f"no lane {label!r}; lanes: {', '.join(known)}")
    selected = [ln for ln in lanes if ln["lane"] in wanted]
    order = {ln["lane"]: i for i, ln in enumerate(lanes)}
    patterns = None
    if not args.tests:
        ws = load_ws_config(Path(meta["root"])) if meta.get("root") else {}
        patterns = ws_value(ws, "search", "test_patterns", TEST_PATTERNS) if ws else TEST_PATTERNS
    scored, searched, skipped = search_lanes(selected, args.question,
                                             args.limit, order, patterns)
    skipped = [{"lane": ln["lane"],
                "reason": ("excluded (lanes.exclude)" if ln.get("excluded")
                           and not args.lane else "not selected")}
               for ln in lanes if ln["lane"] not in wanted] + skipped
    scored.sort(key=lambda s: (-s[0], s[1], s[2]))
    failed = [s for s in skipped if s["reason"].startswith("failed")]
    no_terms = [s for s in skipped if s["reason"] == NO_TERMS_REASON]
    # The engines' status words, plus the two a fan-out adds.
    status = (NO_TERMS if len(no_terms) == len(selected)
              else "FAILED" if len(failed) == len(selected)
              else "PARTIAL" if failed else "COMPLETE")
    payload = {"query": args.question, "status": status,
               "results": [s[3] for s in scored[:args.limit]],
               "scope": {"searched": searched, "skipped": skipped,
                         "not_indexed": not_indexed}}
    for s in failed:
        notice(f"lane {s['lane']} {s['reason']}")

    def render(p):
        if p["status"] == NO_TERMS:
            print(f"no searchable terms in {p['query']!r}: every word is a"
                  " stopword")
        elif not p["results"]:
            print(f"no matches for {p['query']!r}")
        for h in p["results"]:
            print(f"{h['id']}  {h['title']}")
            for line in h.get("snippet", "").splitlines():
                print(f"    {line}")
        sc = p["scope"]
        print("searched: " + (", ".join(
            f"{s['lane']} ({s['total']} found, ingested"
            f" {s['ingested_at'] or 'never'}"
            + (f"; STALE, notes changed since; --lane {s['lane']} refreshes it"
               if s.get("stale") else
               f"; freshness unknown (lane too large to check); --lane {s['lane']} refreshes it"
               if "stale" in s and s["stale"] is None else "")
            + (f"; {s['tests_demoted']} test-file hits ranked last, --tests keeps"
               " them in place" if s.get("tests_demoted") else "") + ")"
            for s in sc["searched"])
            or "none"))
        print("skipped: " + (", ".join(f"{s['lane']} ({s['reason']})"
                                       for s in sc["skipped"]) or "none"))
        print("not indexed: " + (", ".join(sc["not_indexed"]) or "none"))
        return 0
    emit(args, payload, render)
    return 1 if len(failed) == len(selected) else 0


# ---------- read and outline ----------
def lane_for_id(hit_id: str, lanes: list[dict]) -> dict | None:
    """The lane a hit id names: the longest lane label followed by `:` that
    starts the id, so a `:` inside the native id never splits it."""
    for ln in sorted(lanes, key=lambda ln: -len(ln["lane"])):
        if hit_id.startswith(ln["lane"] + ":"):
            return ln
    return None


def show(args, payload: dict) -> int:
    """`read` output: the engine's payload plus `id`, `lane` and `location`
    as JSON, or one text form for both engines."""
    def render(p):
        print(f"# {p['id']}")
        print(p["location"])
        print("---")
        print(p["text"], end="" if p["text"].endswith("\n") else "\n")
        return 0
    return emit(args, payload, render)


def cmd_read(args: argparse.Namespace) -> int:
    path = resolved(args.path)
    if path is None:
        return usage(f"path not found: {args.path}")
    lanes, _ = discover(path)
    lane = lane_for_id(args.hit_id, lanes)
    if lane is None:
        print(f"error: {args.hit_id!r} names no lane; lanes: "
              f"{', '.join(ln['lane'] for ln in lanes) or 'none'}",
              file=sys.stderr)
        return 1
    native = args.hit_id[len(lane["lane"]) + 1:]
    if lane["engine"] == CODE:
        res, why = run_sibling(CODE_CLI, CODE, ("read", lane["path"], native))
        location = f"{res['file']}:{res['lines']}" if res else ""
    else:
        res, why = run_sibling(MD_CLI, MARKDOWN,
                               ("read", lane["path"], native))
        location = f"{lane_join(lane, res['path'])}:{res['lines']}" if res else ""
    if res is None:
        print(f"error: {why}", file=sys.stderr)
        return 1
    return show(args, {**res, "id": args.hit_id, "lane": lane["lane"],
                       "location": location})


def owner(file: Path) -> tuple[dict | None, str, list[dict]]:
    """(the lane that owns `file`, `file` relative to that lane's root, every
    lane around it). The owner is None when no graph holds the file."""
    lanes, _ = discover(file.parent)
    md_lane = lane_of_file(file, [ln for ln in lanes
                                  if ln["engine"] == MARKDOWN])
    code = next((ln for ln in lanes if ln["engine"] == CODE), None)
    lane = md_lane or (code if code and Path(code["path"]) in file.parents
                       else None)
    rel = file.relative_to(lane["path"]).as_posix() if lane else ""
    return lane, rel, lanes


def code_holds(lane: dict, rel: str) -> bool:
    """Whether the code graph indexed this file (its .kgignore may skip it).
    Read-only; an unreadable store counts as holding, so the engine's own
    answer decides."""
    try:
        con = ro_connect(str(lane["db"]))
        try:
            return con.execute("SELECT 1 FROM files WHERE id=?",
                               (rel,)).fetchone() is not None
        finally:
            con.close()
    except (sqlite3.Error, KeyError):
        return True


def no_graph(file: Path) -> int:
    print(f"error: no graph holds {file}; `graphs` lists what is indexed",
          file=sys.stderr)
    return 1


def cmd_outline(args: argparse.Namespace) -> int:
    file = resolved(args.file)
    if file is None or not file.is_file():
        return usage(f"file not found: {args.file}")
    lane, rel, _ = owner(file)
    if lane is None or (lane["engine"] == CODE and not code_holds(lane, rel)):
        return no_graph(file)
    if lane["engine"] == MARKDOWN:
        res, why = run_sibling(MD_CLI, MARKDOWN,
                               ("outline", lane["path"], rel))
        # every heading, folded subsections included; each opens as the
        # section that holds it
        rows = [{"id": f"{lane['lane']}:{h['section_id']}"
                 if h["section_id"] else None,
                 "lines": h["lines"] or str(h["line"]), "line": h["line"],
                 "title": h["heading_path"], "level": h["level"],
                 "depth": h["depth"],
                 # folded: the heading has no section of its own, so its id
                 # opens the section that holds it
                 "folded": bool(h["section_id"]) and
                 h["section_id"].split("#", 1)[-1] != h["heading_path"],
                 "label": f"{'#' * h['level']} {h['heading']}"}
                for h in (res or {}).get("headings", [])]
    else:
        res, why = run_sibling(CODE_CLI, CODE, ("symbols", lane["path"], rel))
        rows = [{"id": f"code:{s['symbol']}", "lines": s["lines"],
                 "line": int(s["lines"].split("-")[0]),
                 "title": f"{s['kind']} {s['qualname']}",
                 "level": s["qualname"].count(".") + 1,
                 "depth": s["qualname"].count("."),
                 "label": f"{s['kind']} {s['qualname'].rsplit('.', 1)[-1]}"}
                for s in res or []]
    if res is None:
        print(f"error: {why}", file=sys.stderr)
        return 1
    if args.depth:
        rows = [r for r in rows if r["depth"] < args.depth]

    def render(p):
        for r in p["outline"]:
            at = r["lines"] if p["lane"] == "code" else str(r["line"])
            print(f"{at:>9}  {'  ' * r['depth']}{r['label']}"
                  f"  {r['id'] or ''}".rstrip()
                  + ("  (folded: opens the section holding it)"
                     if r.get("folded") else ""))
        if not p["outline"]:
            print("(nothing to outline)")
        return 0
    return emit(args, {"file": str(file), "lane": lane["lane"],
                       "outline": rows}, render)


# ---------- links ----------
def note_id(lane: dict, rel: str) -> str:
    """A note's id in markdown-kg: its lane-relative path without `.md`."""
    return rel[:-3] if rel.lower().endswith(".md") else rel


def note_path(md: dict, note: str, code: dict | None) -> str:
    """A note's path for display: repo-relative when there is a code lane
    to be relative to, else under its lane label."""
    full = Path(md["path"]) / f"{note}.md"
    if code and Path(code["path"]) in full.parents:
        return full.relative_to(code["path"]).as_posix()
    return lane_join(md, f"{note}.md")


def code_row(lanes: list[dict], code: dict | None, rel: str | None,
             **row) -> dict:
    """A link row whose far end is the file `rel` (code-lane relative). Its
    id opens the note when a docs lane owns the file, else the code file."""
    md = (lane_of_file(Path(code["path"]) / rel,
                       [ln for ln in lanes if ln["engine"] == MARKDOWN])
          if code and rel else None)
    if md:
        nrel = (Path(code["path"]) / rel).relative_to(md["path"]).as_posix()
        return {"lane": md["lane"], "path": rel,
                "id": f"{md['lane']}:{note_id(md, nrel)}", **row}
    return {"lane": "code" if code and rel else None, "path": rel,
            "id": f"code:{rel}" if code and rel else None, **row}


def lane_sections(lane: dict, r: dict) -> dict:
    """markdown-kg's `sections` (each section writing the link, and how
    often), as ids `read` opens; nothing when the engine gave none."""
    if not r.get("sections"):
        return {}
    return {"sections": [{"id": f"{lane['lane']}:{s['section_id']}",
                          "count": s["count"]} for s in r["sections"]]}


def shown_path(lane: dict, dst: str) -> str:
    """An engine's file path as shown: from the workspace root when the
    engine gave an absolute path inside it, else as given."""
    if not os.path.isabs(dst):
        return dst
    root = Path(lane["path"])
    for _ in Path(lane.get("rel") or ".").parts if lane.get("rel") else ():
        root = root.parent
    return rel_to(dst, root)


def outbound(file: Path, lane: dict, rel: str, lanes: list[dict]):
    """What `file` links to, from the engine that owns it."""
    code = next((ln for ln in lanes if ln["engine"] == CODE), None)
    if lane["engine"] == CODE:
        res, why = run_sibling(CODE_CLI, CODE, ("imports", lane["path"], rel))
        return [code_row(lanes, code, r["dst"] if r["status"] == "resolved"
                         else None, kind=r["kind"], status=r["status"],
                         target=r["target"], at=f"{rel}:{r['line']}")
                for r in res or []], ([] if res is not None else [why])
    res, why = run_sibling(MD_CLI, MARKDOWN,
                           ("links", lane["path"], note_id(lane, rel)),
                           flags=("--sections",))
    rows = []
    for r in res or []:
        at = f"{lane['lane']}:{r['section_id']}"
        common = {"kind": f"{r['syntax']}/{r['kind']}", "status": r["status"],
                  "target": r["target"], "at": at,
                  **lane_sections(lane, r)}
        if r["kind"] == "file" and r["dst"]:
            # markdown-kg calls a file outside its vault external; a file
            # the code graph holds is resolved from the repo's point of view
            if code and (Path(code["path"]) / r["dst"]).is_file():
                rows.append(code_row(lanes, code, r["dst"],
                                     **{**common, "status": "resolved"}))
            else:
                rows.append({"lane": None, "path": shown_path(lane, r["dst"]),
                             "id": None, **common})
        elif r["status"] == "resolved":
            rows.append({"lane": lane["lane"],
                         "path": note_path(lane, r["dst"], code),
                         "id": f"{lane['lane']}:{r['dst']}", **common})
        else:
            rows.append({"lane": None, "path": r["dst"] or r["target"],
                         "id": None, **common})
    return rows, ([] if res is not None else [why])


def inbound(file: Path, lane: dict, rel: str, lanes: list[dict]):
    """What links to `file`, from every graph: the owning lane's backlinks,
    the other docs lanes' links to the file by path, and code-kg importers
    that no docs lane owns."""
    rows, failed = [], []
    code = next((ln for ln in lanes if ln["engine"] == CODE), None)
    md_lanes = [ln for ln in lanes if ln["engine"] == MARKDOWN]
    for md in md_lanes:
        flags: tuple = ()
        mrel = os.path.relpath(file, md["path"]).replace(os.sep, "/")
        # A parent lane that also holds the note links to it by note, as the
        # owner does; any other lane can only cite it by path.
        holds = md is lane or (Path(md["path"]) in file.parents
                               and not lane_excludes(Path(md["path"]), file))
        if holds:
            argv, flags = ("backlinks", md["path"],
                           note_id(md, mrel if md is not lane else rel)), \
                ("--sections",)
        else:
            argv = ("refs", md["path"], mrel)
        res, why = run_sibling(MD_CLI, MARKDOWN, argv, flags=flags)
        if res is None:
            failed.append(why)
            continue
        if md is not lane and holds:
            # only the parent's own notes; a note a deeper lane owns is
            # already answered by that lane
            res = [r for r in res if lane_of_file(
                Path(md["path"]) / f"{r['src']}.md", md_lanes) in (md, None)]
        for r in res:
            rows.append({"lane": md["lane"],
                         "path": note_path(md, r["src"], code),
                         "id": f"{md['lane']}:{r['section_id']}",
                         "kind": f"{r['syntax']}/{r.get('kind', 'file')}",
                         "status": "resolved", "target": r["target"],
                         "at": f"{md['lane']}:{r['section_id']}",
                         **lane_sections(md, r)})
    if code and Path(code["path"]) in file.parents:
        crel = file.relative_to(code["path"]).as_posix()
        res, why = run_sibling(CODE_CLI, CODE,
                               ("importers", code["path"], crel))
        # A note the code graph does not hold (its folder is ignored there)
        # simply has no code-side importers; that is not a failure.
        if res is None and not (lane is not None and lane["engine"] == MARKDOWN
                                and "unknown file" in why):
            failed.append(why)
        for r in res or []:
            if not owned_by_markdown(code, r["src"], [
                    ln for ln in lanes if ln["engine"] == MARKDOWN]):
                rows.append(code_row(lanes, code, r["src"], kind=r["kind"],
                                     status="resolved", target=crel,
                                     at=f"{r['src']}:{r['line']}"))
    return rows, failed


def cmd_links(args: argparse.Namespace) -> int:
    file = resolved(args.file)
    if file is None or not file.is_file():
        return usage(f"file not found: {args.file}")
    lane, rel, lanes = owner(file)
    if lane is None:
        return no_graph(file)
    walk = inbound if args.cmd == "backlinks" else outbound
    rows, failed = walk(file, lane, rel, lanes)
    for why in failed:
        notice(why)
    if failed and not rows:
        return 1

    def render(p):
        arrow = "<-" if p["direction"] == "backlinks" else "->"
        for r in p["links"]:
            status = "" if r["status"] == "resolved" else f"  [{r['status']}]"
            secs = r.get("sections") or []
            # name every section only when there is more than the one use
            at = (", ".join(f"{s['id']} x{s['count']}" for s in secs)
                  if len(secs) > 1 or (secs and secs[0]["count"] > 1)
                  else r["at"])
            print(f"{arrow} {r['path'] or r['target']}  {r['kind']}"
                  f"  at {at}{status}")
        if not p["links"]:
            print("(no links)" if p["direction"] == "links"
                  else "(nothing links here)")
        return 0
    return emit(args, {"file": str(file), "lane": lane["lane"],
                       "direction": args.cmd, "links": rows}, render)


# ---------- CLI ----------
def limit_arg(text: str) -> int:
    try:
        n = int(text)
    except ValueError:
        n = 0
    if n < 1:
        raise argparse.ArgumentTypeError(f"must be a whole number of 1 or"
                                         f" more, not {text!r}")
    return n


# Optional so the everyday form carries no bare "." beside a quoted id: a
# station shell guard re-scans such a command as if "." sourced it.
PATH_HELP = ("a file or folder inside the repo (default: the current"
             " folder)")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="kg.py", description=__doc__.split("\n\n")[0],
        epilog=__doc__[__doc__.index("Examples:"):],
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version="kg 1")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("graphs", help="every graph around a path, code and"
                       " markdown lanes, with stored ingest times; writes"
                       " nothing")
    p.add_argument("path", nargs="?", default=".", help=PATH_HELP)
    p.add_argument("--json", action="store_true",
                   help="machine-readable output")
    p.set_defaults(fn=cmd_graphs)

    p = sub.add_parser("search", help="search every lane in one call; one"
                       " fused, lane-labeled hit list with its scope")
    p.add_argument("path", nargs="?", default=".", help=PATH_HELP)
    p.add_argument("question", help="what to look for, in plain words")
    p.add_argument("--limit", type=limit_arg, default=10,
                   help="hits to return (default 10)")
    p.add_argument("--lane", action="append", metavar="LABEL",
                   help="search only this lane (repeatable): code, docs, kb,"
                        " ... as `graphs` lists them")
    p.add_argument("--tests", action="store_true",
                   help="keep test files in the code lane's own order; by"
                        " default they rank after the rest")
    p.add_argument("--json", action="store_true",
                   help="machine-readable output")
    p.set_defaults(fn=cmd_search)

    p = sub.add_parser("outline", help="one file's symbols or sections, one"
                       " line each with the id `read` opens; no bodies")
    p.add_argument("file", help="a code file or a note inside a lane")
    p.add_argument("--depth", type=limit_arg, default=None, metavar="N",
                   help="only the top N nesting levels: H1 and H2 of a note"
                        " with 2, or a file's top-level classes and"
                        " functions with 1")
    p.add_argument("--json", action="store_true",
                   help="machine-readable output")
    p.set_defaults(fn=cmd_outline)

    for name, text in (("links", "what one file links to, from the engine"
                        " that owns it"),
                       ("backlinks", "what links to one file, from every"
                        " graph: code importers and notes in every lane")):
        p = sub.add_parser(name, help=text + "; each row has the id `read`"
                           " opens")
        p.add_argument("file", help="a code file or a note inside a lane")
        p.add_argument("--json", action="store_true",
                       help="machine-readable output")
        p.set_defaults(fn=cmd_links)

    p = sub.add_parser("read", help="open one hit by the id `search` or"
                       " `outline` printed")
    p.add_argument("path", nargs="?", default=".", help=PATH_HELP)
    p.add_argument("hit_id", help="a hit id, such as"
                   " 'code:src/app.py::main' or 'docs:SPEC#Goal'")
    p.add_argument("--json", action="store_true",
                   help="machine-readable output")
    p.set_defaults(fn=cmd_read)

    args = ap.parse_args(argv)
    return run_cli(args)


if __name__ == "__main__":
    if sys.platform == "win32":  # the console code page is not UTF-8
        for _stream in (sys.stdout, sys.stderr):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
