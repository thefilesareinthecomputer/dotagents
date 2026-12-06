#!/usr/bin/env python3
"""staging: everything between the files a user names and the folder a harness reads.

agent-review and agent-conference both import this module; neither reaches into the other's
names for any of it. It owns:

  file specs     split_file_specs, validate_files, excerpts_by_rel
  sanitizing     stage_files (each file through `sanitize copy` into the stage), record_excerpts
  the stage      is_stage_record, staged_file, render_staged_file, inline_files, stage_digest
  manifest       manifest_entries, pointer_manifest, make_inline_stage, inline_listing
  graph, index   build_graph, pin_workspace, build_index
  libraries      deny_list, library_copy, make_library (one seat's private folder for library mode)
  lifecycle      remove (the one removal path), scratch_stage, prune

The library's tools themselves are library.py beside this file. Standard library only,
Python 3.9 and later. Not a command: it has no main.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import secrets
import shlex
import shutil
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILLS_ROOT = HERE.parents[1]
# procguard and library sit beside this file; the skills and the tests load this module by path.
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import library  # noqa: E402
import procguard  # noqa: E402

EXIT_OK, EXIT_ARGS, EXIT_UNAVAILABLE, EXIT_FAILED = 0, 2, 3, 4
ENV_ALLOW = ("HOME", "PATH", "USER", "LANG", "SHELL", "TERM", "TMPDIR")
BYTES_PER_TOKEN = 3
MAX_FILE_BYTES = 5 * 1024 * 1024


class ReviewError(Exception):
    """The error every agent-review and staging step raises. `kind` classifies a failure
    structurally, so a retry decision never reads error text: `args`, `http` (with `status`),
    `transport`, `protocol`, `app`, `timeout`."""

    def __init__(self, msg: str, code: int = EXIT_ARGS, kind: str = "args", status: int | None = None):
        super().__init__(msg)
        self.code = code
        self.kind = kind
        self.status = status
        self.partial: dict | None = None   # text received before a stream failed, kept for the record
        self.kept_path: str | None = None  # where that text was written, once it was


def child_env_minimal() -> dict[str, str]:
    """The trimmed environment the sanitize and graph children get."""
    return {k: os.environ[k] for k in ENV_ALLOW if k in os.environ}


# ---------------------------------------------------------------- file specs ---

FILE_RANGE_RE = re.compile(r"^(?P<path>.+?):(?P<ranges>\d+-\d+(?:,\d+-\d+)*)$")
EXCERPTS_FILE = ".excerpts.json"   # in the stage: {rel: [[first, last], ...]}; never inlined itself


def split_file_specs(specs: list[str]) -> tuple[list[str], dict[str, list[list[int]]]]:
    """`--file path` or `--file path:START-END[,START-END...]`. Returns the files, each once, and
    the merged line ranges of each excerpted one, keyed by the file as named. A path that exists
    as named is a whole file even if it ends in `:N-M`. Repeating a file merges its ranges; a
    file named both whole and with ranges is refused, since the two disagree."""
    files: list[str] = []
    ranges: dict[str, list[list[int]]] = {}
    whole: set[str] = set()
    for spec in specs:
        m = FILE_RANGE_RE.match(spec)
        if m and not Path(spec).expanduser().exists():
            path = m["path"]
            for part in m["ranges"].split(","):
                first, last = (int(x) for x in part.split("-"))
                if first < 1 or last < first:
                    raise ReviewError(f"--file {spec}: a range is START-END with 1 <= START <= END, not {part}")
                ranges.setdefault(path, []).append([first, last])
        else:
            path = spec
            whole.add(path)
        if path not in files:
            files.append(path)
    both = sorted(whole & set(ranges))
    if both:
        raise ReviewError(f"--file names {', '.join(both)} both whole and as line ranges; name it one way")
    for path, rs in ranges.items():
        rs.sort()
        merged = [rs[0]]
        for first, last in rs[1:]:
            if first <= merged[-1][1] + 1:
                merged[-1][1] = max(merged[-1][1], last)
            else:
                merged.append([first, last])
        ranges[path] = merged
    return files, ranges


def excerpts_by_rel(files: list[str], rels: list[str], ranges: dict[str, list[list[int]]]) -> dict[str, list[list[int]]]:
    """split_file_specs' ranges re-keyed from the file as named to its staged relative path."""
    return {rel: ranges[f] for f, rel in zip(files, rels) if f in ranges}


def validate_files(files: list[str], root: str | None) -> tuple[list[Path], list[str]]:
    """Resolve the named files and their relative paths, refusing symlinks, directories,
    missing and oversized files and anything outside --root, before anything is created."""
    if not files:
        raise ReviewError("at least one --file is required")
    paths = []
    for raw in files:
        p = Path(raw).expanduser()
        if p.is_symlink():
            raise ReviewError(f"{raw} is a symlink; name the real file")
        p = p.resolve()
        if not p.is_file():
            raise ReviewError(f"{raw} is not a file")
        if p.stat().st_size > MAX_FILE_BYTES:
            raise ReviewError(f"{raw} is over {MAX_FILE_BYTES // (1024 * 1024)} MB")
        paths.append(p)
    base = Path(root).expanduser().resolve() if root else Path(os.path.commonpath([str(p.parent) for p in paths]))
    rels = []
    for p, raw in zip(paths, files):
        try:
            rel = p.relative_to(base)
        except ValueError:
            raise ReviewError(f"{p} is outside --root {base}")
        # Every component below the base, not only the last: a symlinked parent inside the
        # tree would be resolved silently. System links above the base (/var on macOS) are fine.
        cur = Path(raw).expanduser()
        cur = cur if cur.is_absolute() else Path.cwd() / cur
        walk = Path(os.path.normpath(cur))
        probe = walk
        for _ in rel.parts:
            if probe.is_symlink():
                raise ReviewError(f"{raw} crosses a symlink at {probe}; name the real path")
            probe = probe.parent
        rels.append(rel.as_posix())
    if len(set(rels)) != len(rels):
        raise ReviewError("two --file entries name the same file; name it once, with all its line ranges "
                          "comma-separated (path:1-5,9-12)")
    return paths, rels


def base_of(paths: list[Path], rels: list[str]) -> Path:
    """The folder the rels are relative to: the approved root, or the files' common parent."""
    return Path(str(paths[0])[: -len(rels[0])]).resolve()


# ---------------------------------------------------------------- sanitizing ---

SANITIZE_SCRIPT = SKILLS_ROOT / "sanitize" / "scripts" / "sanitize.py"
REDACTION_NOTE = ("Placeholders such as [SECRET], [TERM], [EMAIL] or [HOME] mark text removed before "
                  "you saw the files. Treat them as redactions, not as defects to report.")

# Tests only: a leading `--terms-file PATH` on agent-review or agent-conference, forwarded to
# `sanitize --terms-file`. No environment variable moves the station term list.
TERMS_FILE_ARG: str | None = None


def take_terms_file(argv: list[str]) -> list[str]:
    global TERMS_FILE_ARG
    if len(argv) >= 2 and argv[0] == "--terms-file":
        TERMS_FILE_ARG = argv[1]
        return argv[2:]
    return argv


def stage_files(paths: list[Path], rels: list[str], out: Path, sanitize: bool = True,
                excerpts: dict[str, list[list[int]]] | None = None, stage_dir: Path | None = None,
                merge_excerpts: bool = False) -> tuple[Path, dict]:
    """Stage the validated files, and nothing else, into the plain folder out/stage, or into
    `stage_dir` when given (a folder that may already exist, for files added to a run later).
    `excerpts` maps a rel path to the line ranges a model sees of it (inline_files shows only
    those, with their real line numbers); `merge_excerpts` keeps the ranges an earlier call
    recorded in the folder for other files.

    With `sanitize` on, the only copy that ever exists outside the source repo is the clean
    one: each file goes through `sanitize copy` straight into its stage path, the per-file
    reports are folded into counts and removed from the stage, and a hit on the term list
    refuses the run before anything is sent anywhere. Returns (stage, sanitize record)."""
    reserved = [rel for rel in rels if is_stage_record(Path(rel).parts)]
    if reserved:
        raise ReviewError(f"{reserved[0]} sits under a name the stage keeps for its own records "
                          f"({', '.join(sorted(STAGE_RECORDS))}), which is never sent to a model; review it "
                          "from a copy under another name")
    if EXCERPTS_FILE in rels:
        raise ReviewError(f"a file under review is named {EXCERPTS_FILE} at the top of the file set, the name the "
                          "stage keeps its line ranges under; rename it, or set --root one folder higher")
    stage = stage_dir if stage_dir is not None else out / "stage"
    stage.mkdir(parents=True, exist_ok=stage_dir is not None)
    record: dict = {"on": sanitize}
    if sanitize:
        if not SANITIZE_SCRIPT.exists():
            raise ReviewError(f"the sanitize skill is missing at {SANITIZE_SCRIPT}; pass --no-sanitize to stage the files as they are")
        removed: dict = {}
        env = child_env_minimal()
        lead = ["--terms-file", TERMS_FILE_ARG] if TERMS_FILE_ARG else []
        for p, rel in zip(paths, rels):
            (stage / rel).parent.mkdir(parents=True, exist_ok=True)

        def copy(p: Path, rel: str):
            return procguard.run([sys.executable, str(SANITIZE_SCRIPT), *lead, "copy", str(p), "--out", str(stage / rel)],
                                 capture_output=True, text=True, timeout=600, env=env)

        # One sanitize process per file, all at once: each is an interpreter start, and the files
        # are independent. The results are then checked in the files' own order, so the first
        # refusal reported is the same one a one-at-a-time run would report.
        with ThreadPoolExecutor(max_workers=min(8, len(paths)) or 1) as pool:
            procs = list(pool.map(copy, paths, rels))
        for p, rel, proc in zip(paths, rels, procs):
            dst = stage / rel
            report_path = Path(str(dst) + ".sanitize-report.json")
            if proc.returncode != 0:
                raise ReviewError(f"sanitize refused {rel}: {(proc.stderr or proc.stdout).strip()[-300:]}")
            try:
                report = json.loads(report_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                raise ReviewError(f"sanitize wrote no report for {rel}")
            report_path.unlink()
            if report.get("skipped"):
                why = ", ".join(s.get("why", "?") for s in report["skipped"])
                raise ReviewError(f"sanitize skipped {rel} ({why}); the stage would be missing a named file")
            counts = report.get("removed") or {}
            for k, v in counts.items():
                removed[k] = removed.get(k, 0) + v
            hits = {k: v for k, v in counts.items() if k.split("-")[0] in ("term", "ban", "path") and v}
            if hits:
                raise ReviewError(f"{rel} holds a protected term ({', '.join(f'{k} {v}' for k, v in sorted(hits.items()))}); "
                                  "nothing was sent. Review the file or drop it from the list")
            if not dst.exists():
                raise ReviewError(f"sanitize wrote nothing for {rel}")
            os.chmod(dst, 0o600)
        record.update({"files": len(paths), "removed": dict(sorted(removed.items()))})
    else:
        for p, rel in zip(paths, rels):
            dst = stage / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(p, dst)
            os.chmod(dst, 0o600)
    if excerpts:
        record_excerpts(stage, paths, rels, excerpts, merge=merge_excerpts)
        record["excerpts"] = {rel: excerpts[rel] for rel in rels if rel in excerpts}
    # A plain folder: every harness starts in its own empty working folder and gets the files
    # inlined from here (inline_files), so nothing reads a repo or a commit. A commit here also
    # ran the station's git hooks on every call.
    return stage, record


def record_excerpts(stage: Path, paths: list[Path], rels: list[str], excerpts: dict[str, list[list[int]]],
                    merge: bool = False) -> None:
    """Check each excerpt's ranges against its staged file and write them to the stage for
    inline_files. The staged copy must keep the source's line count, or a cited line would point
    at the wrong text: sanitizing a multi-line secret into one placeholder shifts every line after
    it, and that file is refused rather than numbered wrongly. With `merge`, the ranges already
    recorded in the stage stay for the files this call does not name; the ones it names replace
    their own."""
    for p, rel in zip(paths, rels):
        ranges = excerpts.get(rel)
        if not ranges:
            continue
        staged = len((stage / rel).read_text(encoding="utf-8", errors="replace").splitlines())
        source = len(p.read_text(encoding="utf-8", errors="replace").splitlines())
        if staged != source:
            raise ReviewError(f"{rel}: sanitizing changed its line count ({source} to {staged}), so excerpt line "
                              "numbers would not match the file; name the whole file instead of a line range")
        if ranges[-1][1] > staged:
            raise ReviewError(f"{rel} has {staged} lines, so the range ending at line {ranges[-1][1]} is past its end")
    path = stage / EXCERPTS_FILE
    kept = json.loads(path.read_text(encoding="utf-8")) if merge and path.is_file() else {}
    kept.update({rel: excerpts[rel] for rel in rels if rel in excerpts})
    path.write_text(json.dumps(kept, indent=1), encoding="utf-8")
    os.chmod(path, 0o600)


# ---------------------------------------------------------------- the stage ---

STAGE_RECORDS = {".git", ".kg", ".kgignore"}   # names in a stage that are never inlined or reviewed


def is_stage_record(parts) -> bool:
    """True when any part of a path is one of the stage's own record names, in any letter case:
    macOS and Windows file systems treat `.KG` and `.kg` as the same folder."""
    return any(str(part).casefold() in STAGE_RECORDS for part in parts)


def read_excerpts(stage: Path) -> dict:
    """The stage's excerpt record ({rel: [[first, last], ...]}), empty when it has none."""
    marker = stage / EXCERPTS_FILE
    return json.loads(marker.read_text(encoding="utf-8")) if marker.is_file() else {}


def staged_file(stage: Path, rel: str) -> Path:
    """A staged file by its rel path, confined: a regular file inside the stage, no link on the way.
    A rel read back from a run record or a manifest is untrusted; one that leaves the stage is refused."""
    p = stage / str(rel)
    try:
        inside = p.resolve().is_relative_to(stage.resolve())
    except (OSError, RuntimeError):
        inside = False
    if not rel or Path(str(rel)).is_absolute() or not inside or p.is_symlink() or not p.is_file():
        raise ReviewError(f"{rel!r} is not a regular file inside the stage {stage}; the run record or "
                          "manifest names a file that was never staged. Make the bundle or run again")
    return p


def render_staged_file(stage: Path, p: Path, excerpts: dict) -> str:
    """One staged file as the models see it: a fenced block headed by its path, each line
    numbered as in the whole file; an excerpted file shows only its ranges."""
    rel = p.relative_to(stage).as_posix()
    lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
    width = len(str(max(1, len(lines))))
    ranges = excerpts.get(rel)
    if ranges:
        parts = ["\n".join(f"{i:>{width}}: {lines[i - 1]}" for i in range(first, last + 1))
                 for first, last in ranges]
        numbered = f"\n{'':>{width}}  ...\n".join(parts)
        spans = ", ".join(f"{first}-{last}" for first, last in ranges)
        return f"## {rel} (lines {spans} of {len(lines)})\n\n```\n{numbered}\n```"
    numbered = "\n".join(f"{i:>{width}}: {line}" for i, line in enumerate(lines, 1))
    return f"## {rel}\n\n```\n{numbered}\n```"


_INLINED: dict = {}   # stage path -> (fingerprint, result); every call of a stage inlines it once
_INLINED_LOCK = threading.Lock()   # the seats of a stage call in parallel threads


def inline_files(stage: Path) -> tuple[str, int]:
    """Every staged file as a fenced block headed by its path, each line prefixed by its
    number, so a model with no tools can cite file and line. An excerpted file shows only its
    ranges, each line with its number in the whole file, and its heading names the ranges.

    The result is kept per stage and reused while every file's path, size and mtime are the
    same, so the size gate and each seat's calls render the bundle once; a changed, added or
    removed file renders it again."""
    marker = stage / EXCERPTS_FILE
    # the stage's own records are never review material: git's folder, and the graph a bundle
    # builds over the stage (`.kg/` and `.kgignore`) for the driving session to query
    files = sorted(p for p in stage.rglob("*") if p.is_file() and p != marker
                   and not is_stage_record(p.relative_to(stage).parts))
    fingerprint = tuple((p.relative_to(stage).as_posix(), st.st_size, st.st_mtime_ns)
                        for p in files + ([marker] if marker.is_file() else []) for st in (p.stat(),))
    key = str(stage.resolve())
    with _INLINED_LOCK:
        cached = _INLINED.get(key)
    if cached and cached[0] == fingerprint:
        return cached[1]
    excerpts = read_excerpts(stage)
    result = ("\n\n".join(render_staged_file(stage, p, excerpts) for p in files), len(files))
    with _INLINED_LOCK:
        _INLINED[key] = (fingerprint, result)
    return result


def stage_digest(stage: Path) -> dict[str, str]:
    """sha256 of every staged review file and the excerpt record. A link anywhere under the stage
    is refused: a stage holds only what staging wrote, and a link would send whatever it points at."""
    digest = {}
    for dirpath, dirnames, filenames in os.walk(stage, followlinks=False):
        here = Path(dirpath)
        for name in list(dirnames) + filenames:
            if (here / name).is_symlink():
                raise ReviewError(f"{(here / name).relative_to(stage.parent)} is a link; a stage holds only the "
                                  "files staging wrote. Rebuild it with bundle --refresh")
        dirnames[:] = [d for d in dirnames if not is_stage_record((here / d).relative_to(stage).parts)]
        for name in filenames:
            rel = (here / name).relative_to(stage)
            if not is_stage_record(rel.parts):
                digest[rel.as_posix()] = hashlib.sha256((here / name).read_bytes()).hexdigest()
    return digest


# ---------------------------------------------------------------- manifest ---

def manifest_entries(stage: Path, rels: list[str], intent_rel: str, reasons: dict | None = None,
                     marks: dict | None = None) -> list[dict]:
    """One entry per staged file: path, ranges or "whole", line count, tokens as sent and reason, plus
    the `inline` mark a refresh carries over (`marks`, path -> bool)."""
    excerpts = read_excerpts(stage)
    entries = []
    for rel in rels:
        p = staged_file(stage, rel)
        entries.append({"path": rel, "ranges": excerpts.get(rel) or "whole",
                        "lines": len(p.read_text(encoding="utf-8", errors="replace").splitlines()),
                        "tokens": len(render_staged_file(stage, p, excerpts).encode()) // BYTES_PER_TOKEN,
                        "reason": "intent record" if rel == intent_rel else (reasons or {}).get(rel, ""),
                        **({"inline": (marks or {})[rel]} if rel in (marks or {}) and rel != intent_rel else {})})
    return entries


def pointer_manifest(stage: Path, rels: list[str], intent_rel: str | None = None, reasons: dict | None = None) -> str:
    """The pointer manifest a library seat's brief carries in place of the files: one row per staged
    file with its line count, size and why it is staged (`reasons`, path -> text)."""
    rows = ["| file | lines | about tokens | why it is here |", "| --- | ---: | ---: | --- |"]
    for e in manifest_entries(stage, rels, intent_rel or "", reasons):
        span = "" if e["ranges"] == "whole" else " (lines " + ", ".join(f"{a}-{b}" for a, b in e["ranges"]) + ")"
        why = " ".join((e["reason"] or "-").replace("|", "/").split())   # any line break, \r or U+2028 included
        rows.append(f"| {e['path']}{span} | {e['lines']:,} | {e['tokens']:,} | {why} |")
    return "\n".join(rows)


def staged_rels(stage: Path) -> list[str]:
    """Every review file in a stage, as rel paths, without the stage's own records."""
    marker = stage / EXCERPTS_FILE
    return [p.relative_to(stage).as_posix() for p in sorted(stage.rglob("*"))
            if p.is_file() and not p.is_symlink() and p != marker and not is_stage_record(p.relative_to(stage).parts)]


def make_inline_stage(stage: Path, dest: Path, rels: list[str] | None, intent_rel: str | None,
                      within: Path | None = None) -> Path:
    """The inline set as a stage of its own: the chosen files (every file when `rels` is None) with
    their excerpt ranges, the intent record left out because every brief carries it. Built afresh;
    an earlier `dest` is removed inside `within`, the run's top folder (default: dest's parent)."""
    if dest.exists() or dest.is_symlink():
        remove(dest, within if within is not None else dest.parent)
    dest.mkdir(parents=True)
    excerpts = read_excerpts(stage)
    staged = staged_rels(stage)
    chosen = [r for r in staged if r != intent_rel and (rels is None or r in rels)]
    missing = sorted(set(rels or []) - set(staged))
    if missing:
        raise ReviewError(f"the inline set names files that are not staged: {', '.join(missing)}; fix manifest.json")
    for rel in chosen:
        (dest / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(stage / rel, dest / rel)
    kept = {r: v for r, v in excerpts.items() if r in chosen}
    if kept:
        (dest / EXCERPTS_FILE).write_text(json.dumps(kept), encoding="utf-8")
    return dest


def inline_listing(inline_stage: Path) -> list[str]:
    """The files of an inline set, as a run record lists them."""
    return sorted(p.relative_to(inline_stage).as_posix() for p in inline_stage.rglob("*")
                  if p.is_file() and p.name != EXCERPTS_FILE)


# ---------------------------------------------------------------- graph and index ---

GRAPH_ENGINES = (("code-kg", "code_kg.py"), ("markdown-kg", "markdown_kg.py"))
KG_CLI = SKILLS_ROOT / "kg" / "scripts" / "kg.py"
INDEX_FILE = "index.md"
INDEX_DEPTH = 2                    # H1 and H2 of a note, a file's classes and their methods
INDEX_ITEMS_PER_FILE = 40


def build_graph(stage: Path) -> list[str]:
    """Index a folder with the graph engines beside these skills, so a seat's tools (or the driving
    session's kg) can query it: code-kg always, markdown-kg when markdown is staged. Each writes only
    under <folder>/.kg/, which is never inlined. A missing engine or a failed build stops with the reason."""
    has_md = any(p.suffix.lower() == ".md" for p in stage.rglob("*")
                 if p.is_file() and not is_stage_record(p.relative_to(stage).parts))
    built = []
    for name, script in GRAPH_ENGINES:
        if name == "markdown-kg" and not has_md:
            continue
        engine = SKILLS_ROOT / name / "scripts" / script
        if not engine.is_file():
            raise ReviewError(f"the {name} skill is missing at {engine}; install it beside agent-review "
                              "(sync-skills.sh), then run again", EXIT_FAILED)
        proc = procguard.run([sys.executable, str(engine), "init", str(stage)],
                             capture_output=True, text=True, timeout=600, env=child_env_minimal())
        if proc.returncode != 0:
            raise ReviewError(f"{name} could not index {stage}: {(proc.stderr or proc.stdout).strip()[-300:]}", EXIT_FAILED)
        built.append(name)
    pin_workspace(stage)
    return built


def pin_workspace(root: Path) -> None:
    """Make `root` its own kg workspace (an empty .kg/kg.json), so a kg query from it never walks up
    to an enclosing repo, as a bundle under <repo>/tasks/reviews/ would. Never follows a link."""
    kg_dir = root / ".kg"
    if kg_dir.is_symlink() or not kg_dir.is_dir():
        raise ReviewError(f"{kg_dir} is missing or a link after indexing; the graph cannot be pinned to the stage", EXIT_FAILED)
    for name in ("kg.json", "kg.local.json"):
        if (kg_dir / name).is_symlink():
            raise ReviewError(f"{kg_dir / name} is a link; a graph's workspace config is written here, never "
                              "linked. Remove it and build again", EXIT_FAILED)
        if (kg_dir / name).exists():
            return
    try:
        fd = os.open(kg_dir / "kg.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except OSError as exc:
        raise ReviewError(f"could not pin the graph to {root} ({exc.strerror or exc})", EXIT_FAILED)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write("{}\n")


def file_outline(stage: Path, rel: str) -> list[str] | str:
    """One staged file's index lines from the stage's graph: each section or symbol with its lines,
    to INDEX_DEPTH levels, capped at INDEX_ITEMS_PER_FILE. A string is why it has none."""
    proc = procguard.run([sys.executable, str(KG_CLI), "outline", "--json", "--depth", str(INDEX_DEPTH), "--", rel],
                         capture_output=True, text=True, timeout=60, cwd=str(stage), env=child_env_minimal())
    try:
        items = json.loads(proc.stdout).get("outline") if proc.returncode == 0 else None
    except (json.JSONDecodeError, AttributeError):
        items = None
    if not isinstance(items, list):
        why = " ".join(((proc.stderr or proc.stdout or "").strip().splitlines() or ["no output"])[-1].split())[:200]
        return f"no outline ({why}); read it by line"
    lines = []
    for it in items[:INDEX_ITEMS_PER_FILE]:
        # a folded markdown heading reports its parent's span, so its own start line is the pointer
        span = f"line {it.get('line')}" if it.get("folded") else f"lines {it.get('lines') or it.get('line')}"
        lines.append(f"{'  ' * int(it.get('depth') or 0)}- {' '.join(str(it.get('label') or '').split())} ({span})")
    if len(items) > INDEX_ITEMS_PER_FILE:
        lines.append(f"- ... {len(items) - INDEX_ITEMS_PER_FILE} more; `outline` lists them all")
    return lines or "no sections or symbols; read it by line"


def build_index(stage: Path, entries: list[dict]) -> str:
    """index.md: every staged file with its sections or symbols and their lines, so a seat (or the
    driving session) goes straight to `read path start=N`. Built from the stage's graph; a file the
    graph does not parse is listed with the reason, never dropped."""
    if not KG_CLI.is_file():
        raise ReviewError(f"the kg skill is missing at {KG_CLI}; install it beside agent-review (sync-skills.sh)", EXIT_FAILED)
    with ThreadPoolExecutor(max_workers=8) as pool:
        outlines = dict(zip([e["path"] for e in entries], pool.map(lambda e: file_outline(stage, e["path"]), entries)))
    missing = [f"{rel}: {o}" for rel, o in outlines.items() if isinstance(o, str)]
    if missing:
        print(f"  index: {len(missing)} of {len(entries)} file(s) have no outline, listed by line only:\n"
              + "\n".join(f"    {m}" for m in missing), file=sys.stderr)
    out = ["# Index", "", "Every staged file, with its sections or symbols and their lines. `read` any file in full, "
           "or from a line here.", ""]
    for e in entries:
        span = "" if e["ranges"] == "whole" else " (excerpt: lines " + ", ".join(f"{a}-{b}" for a, b in e["ranges"]) + ")"
        out.append(f"## {e['path']}{span}")
        out.append("")
        o = outlines[e["path"]]
        out += o if isinstance(o, list) else [f"- {o}"]
        out.append("")
    return "\n".join(out)


# ---------------------------------------------------------------- library folders ---
# In library mode a seat gets no inlined files. It gets its own folder (its library): a copy of
# the stage, its brief at _conference/brief.md, the companions its brief names (the pointer
# manifest, the index, a conference's answers), a graph over all of it, and _conference/work/ to
# write in. agent-review runs the seat with library.py's tools as its only tools.

LIBRARY_CONF = library.CONF
LIBRARY_TOOL_NOTE = (
    "The files are not in this message: they are in your library, a private folder of your own, at the paths in "
    "the manifest below (also at _conference/manifest.md), each with its size and why it is there. Wherever this "
    "brief says the files or the answers follow, they are in your library instead. Your only tools are the "
    "library's: `list_files` (each file with its lines and tokens), `search` (the library's knowledge graph, in "
    "plain words), `outline` and `open` (a file's symbols or sections, and one of them by its id), `read` (a file's "
    "numbered lines, a page at a time from `start`) and `write` (markdown files in your own work folder, "
    "_conference/work/). Work deliberately: start from the manifest and the question, run a handful of searches "
    "(about five) with specific terms, and read the sections they point to; do not sweep the whole library. Cite "
    "file and line from `read`'s numbers. Your context window may be smaller than the material, so read in pages "
    "and keep notes in _conference/work/notes.md that you can read back. Write your complete answer to "
    "_conference/work/reply.md (`append` writes it in parts): that file is your answer, and your final "
    "message is not. The library's `write` is allowed whatever mode your tool reports (ask, plan or read-only): it "
    "writes only into _conference/work/. This brief is in your library too, at _conference/brief.md. Every file in the manifest can be "
    "read in full with `read`; a search hit or an outline is a pointer, not the text. _conference/index.md lists "
    "each file's sections and symbols with their lines, so `read` can go straight to them. Before you name anything "
    "as missing, check the manifest and the index: what they list is in your library.")
# A path a brief names under _conference/, cut at the first character no path holds.
CONF_PATH_RE = re.compile(re.escape(LIBRARY_CONF) + r"/[A-Za-z0-9._/-]*[A-Za-z0-9_/-]")


def deny_list(paths) -> list[str]:
    """The folders a library seat may not read, from candidates: each resolved once, None skipped. A
    folder that is the home folder or holds it is left out, since denying it would deny the CLI its
    own install; its own contents are then still covered by the narrower entries."""
    home = Path.home().resolve()
    out = []
    for p in paths:
        if p is None:
            continue
        p = Path(p).resolve()
        if p == home or p in home.parents or str(p) == "/":
            continue
        if str(p) not in out:
            out.append(str(p))
    return out


def library_copy(stage: Path, root: Path) -> None:
    """The stage's files into a library, at the paths the brief cites. An excerpted file keeps its
    line numbers, with every line outside its ranges blank, so the graph and `read` hold only what
    the stage would have inlined."""
    marker = stage / EXCERPTS_FILE
    excerpts = read_excerpts(stage)
    for p in sorted(stage.rglob("*")):
        rel = p.relative_to(stage)
        if p == marker or not p.is_file() or p.is_symlink() or is_stage_record(rel.parts):
            continue
        if rel.parts[0].casefold() == LIBRARY_CONF.casefold() or any(library.is_reserved(x) for x in rel.parts):
            raise ReviewError(f"a staged file uses a name library mode keeps for itself ({LIBRARY_CONF}/ or "
                              f"{', '.join(sorted(library.RESERVED))}): {rel.as_posix()}; "
                              "rename it, or run inline")
        dst = root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        ranges = excerpts.get(rel.as_posix())
        if ranges:
            lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
            keep = {i for first, last in ranges for i in range(first, last + 1)}
            dst.write_text("\n".join(line if i in keep else "" for i, line in enumerate(lines, 1)) + "\n", encoding="utf-8")
        else:
            shutil.copyfile(p, dst)


def unresolved_paths(root: Path, brief: str) -> list[str]:
    """Every _conference/ path the brief names that the library does not hold. Paths under work/ are
    the seat's to write, so they are not checked."""
    work = f"{LIBRARY_CONF}/work"
    named = sorted({m.group(0).rstrip("/") for m in CONF_PATH_RE.finditer(brief)})
    return [p for p in named if p != work and not p.startswith(work + "/") and not (root / p).exists()]


def make_library(stage: Path | None, root: Path, brief: str, extras: dict[str, str] | None = None) -> Path:
    """One seat's library for one call: the stage's files (none for an empty stage), the brief at
    _conference/brief.md, `extras` (rel under _conference/ -> text), an empty _conference/work/,
    and the graph over it all, with work/ left out of the graph. A brief that names a _conference/
    file the library does not hold is refused, naming the file: the seat would look for it and fail."""
    if root.exists() or root.is_symlink():
        # a stage run again (a resumed or retried stage) builds afresh; the earlier folder is kept beside it
        moved = root.with_name(f"{root.name}.superseded-{secrets.token_hex(3)}")
        root.rename(moved)
        print(f"  library: {root} existed from an earlier attempt; kept as {moved.name}", file=sys.stderr)
    root.mkdir(parents=True)
    os.chmod(root, 0o700)
    if stage is not None:
        library_copy(stage, root)
    conf = root / LIBRARY_CONF
    (conf / "work").mkdir(parents=True)
    (conf / "brief.md").write_text(brief, encoding="utf-8")
    for rel, text in (extras or {}).items():
        dst = conf / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(text, encoding="utf-8")
    missing = unresolved_paths(root, brief)
    if missing:
        raise ReviewError(f"the brief for {root.name} names {', '.join(missing)}, which its library does not hold; "
                          "nothing was called. Stage the file, or take its mention out of the brief", EXIT_FAILED)
    (root / ".kgignore").write_text(f"{LIBRARY_CONF}/work/\n", encoding="utf-8")
    build_graph(root)
    return root


# ---------------------------------------------------------------- lifecycle ---

def remove(path: Path, within: Path) -> None:
    """The one way staging folders are removed. `within` is a fixed root the caller owns (a state
    folder, a run's top folder), never derived from `path`. Refuses anything not strictly inside it,
    and a link at any step from it down to `path`, so a planted link can never steer the delete
    elsewhere; deletes; then checks. A path still on disk raises with the command to finish by hand,
    so no failed removal passes silently. Links above `within` (macOS's /var) are the system's."""
    base = Path(os.path.abspath(within))
    path = Path(os.path.abspath(path))   # `..` is resolved by name, and the delete uses this form
    try:
        rel = path.relative_to(base)
    except ValueError:
        rel = None
    if not rel or not rel.parts:
        raise ReviewError(f"{path} is not inside {base}; refusing to remove it", EXIT_FAILED)
    step = base
    for part in rel.parts:
        step = step / part
        if step.is_symlink():
            raise ReviewError(f"{step} is a link; a staging folder is never reached through one, so {path} was not "
                              "removed. Remove the link by hand after checking where it points", EXIT_FAILED)
    if not path.exists():
        return
    errors: list[str] = []
    if path.is_dir():
        if sys.version_info >= (3, 12):   # `onerror` is deprecated from 3.12; 3.9 has only it
            shutil.rmtree(path, onexc=lambda fn, p, exc: errors.append(f"{p}: {exc}"))
        else:
            shutil.rmtree(path, onerror=lambda fn, p, exc: errors.append(f"{p}: {exc[1]}"))
    else:
        try:
            path.unlink()
        except OSError as exc:
            errors.append(f"{path}: {exc}")
    if path.exists() or path.is_symlink():
        detail = f" ({errors[0]}{'; and more' if len(errors) > 1 else ''})" if errors else ""
        raise ReviewError(f"could not remove all of {path}{detail}; finish by hand: rm -rf {shlex.quote(str(path))}",
                          EXIT_FAILED)


@contextlib.contextmanager
def scratch_stage(state: Path, prefix: str):
    """An empty stage in a scratch folder under `state`, for a call whose brief carries all its
    material; yields the stage, whose parent is the call's work folder. Removed afterwards through
    remove(): a failed removal raises, or, when the body already raised, is said on stderr."""
    work = Path(state) / f"{prefix}-{secrets.token_hex(4)}"
    stage = work / "stage"
    stage.mkdir(parents=True)
    try:
        yield stage
    except BaseException:
        try:
            remove(work, state)
        except ReviewError as exc:
            print(f"staging: {exc}", file=sys.stderr)
        raise
    remove(work, state)


RUN_ID_RE = re.compile(r"[0-9]{8}-[0-9]{6}-[0-9a-f]{6}")   # the folder name both skills give a run


def prune(state: Path, older_than_days: int, keep: tuple = ()) -> tuple[list[Path], list[str]]:
    """Remove the finished runs under `state` (a folder holding run.json) last changed more than
    `older_than_days` ago, except the names in `keep`. A run folder that old with no run.json (a
    run that stopped before its record) is left in place and reported, since nothing says it is
    done. Returns (removed, failures); each failure is a message naming the path and the fix, for
    the caller to print and exit nonzero on."""
    cutoff = time.time() - int(older_than_days) * 86400
    removed, failed = [], []
    for d in sorted(Path(state).iterdir()):
        if d.name in keep or d.is_symlink() or not d.is_dir() or d.stat().st_mtime >= cutoff:
            continue
        if not (d / "run.json").is_file():
            if RUN_ID_RE.fullmatch(d.name):
                failed.append(f"{d} has no run.json: a run that stopped before its record, so it was left. Check "
                              f"that nothing uses it, then remove it by hand: rm -rf {shlex.quote(str(d))}")
            continue
        try:
            remove(d, state)
            removed.append(d)
        except ReviewError as exc:
            failed.append(str(exc))
    return removed, failed
