#!/usr/bin/env python3
"""PreToolUse and PostToolUse(Write|Edit) hook for the file-based memory dirs.
Purpose: lint the memory file just written, hold the cap of 100 memory files per folder, and lint whole memory folders on demand (--check).
Radius: PreToolUse on the file-write tools refuses (exit 2) creating a memory file in a folder that already holds 100; PostToolUse for memory files exits 2 on a fault in the written file (or, for MEMORY.md, in the index), gives advice as context at exit 0, and prints nothing for a clean write.

Fires after a write whose path is a memory file
(~/.claude/projects/<slug>/memory/*.md) and lints that file only (for MEMORY.md,
the index's own pointers and line lengths); a fault in a sibling file never fails
this write. `--check` lints whole folders. Split by what is actually verifiable:

  DETERMINISTIC -> exit 2 (blocks / returns stderr to the agent so it is fixed
  now). Footgun, verified: exit 2 returns stderr to the agent; exit 1 is
  swallowed silently. A lint that exits 1 does nothing - so failures use 2.

  JUDGMENT -> advisory, exit 0, delivered as PostToolUse additionalContext on
  stdout. Stderr at exit 0 is swallowed by the harness (the same footgun), so
  an advisory printed there reaches nobody.

Stdlib only, no network. Fails CLOSED: when the lint itself cannot run (input that is not JSON, an
unreadable memory folder or file, a crash), _fail.block names the hook and why on stderr, logs it and
exits 2, so a write the lint could not check is never taken as clean. A path that is not a memory
file is ignored (exit 0).
"""

from __future__ import annotations

import datetime
import json
import os
import re
import sys
from pathlib import Path

# Seeded, _fail.py sits beside this file; in the repo it is one folder up, in hooks/.
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent)]
import _fail  # noqa: E402

HOOK = "memory_lint.py"
PRE_RECOVERY = ("tell the user the memory lint is broken; the new memory file was not written, "
                "so write it once the hook is fixed or switched off in the harness's hook settings")
RECOVERY = ("tell the user the memory lint is broken; the memory file was written but is unchecked, "
            "so re-run the lint once the hook is fixed or switched off in the harness's hook settings")

VALID_TYPES = {"user", "feedback", "project", "reference"}
# Claude Code loads the first 200 lines or 25KB of MEMORY.md. 100 memories x 220
# chars stays under 25KB with room for the header and section headings.
INDEX_LINE_CAP = 220
# A memory folder holds at most this many memory files (the index is not one); a new file past it is refused.
MEMORY_FILE_CAP = 100
# An index line's title (the text in the brackets) states the rule in at least this many words.
MIN_TITLE_WORDS = 5
REVIEW_TYPES = {"project", "reference"}


def frontmatter(text: str) -> str | None:
    m = re.match(r"^---\n(.*?)\n---", text, re.S)
    return m.group(1) if m else None


def clean(s: str) -> str:
    """Escape control chars before echoing a captured value to the agent's
    stderr - a memory file's `name:`/`type:` is untrusted-ish and could carry
    ANSI escapes otherwise."""
    return s.encode("unicode_escape").decode("ascii", "replace")


USAGE = """usage: memory_lint.py --check [FOLDER ...]

Without arguments it is the PostToolUse hook and reads the payload on stdin.
--check lints whole memory folders by hand, every index line included, and prints the
findings: each FOLDER given, or every <config dir>/projects/*/memory folder.
Exit codes with --check: 0 no failure (advisories may print), 1 a failure, 2 usage.

Example: python3 memory_lint.py --check ~/.claude/projects/-Users-me-repo/memory"""


def config_root() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def check(argv: list[str]) -> int:
    """Lint memory folders by hand: the same checks the hook runs, scoped to the whole
    folder as if its MEMORY.md had just been written."""
    folders = [Path(a).expanduser() for a in argv] or sorted(
        d for d in (config_root() / "projects").glob("*/memory") if d.is_dir())
    if not folders:
        print(f"memory-lint: no memory folder under {config_root() / 'projects'}", file=sys.stderr)
        return 2
    failed = False
    for memdir in folders:
        if not memdir.is_dir():
            print(f"memory-lint: {memdir} is not a folder", file=sys.stderr)
            return 2
        errors, warns = lint(memdir, "MEMORY.md", whole=True)
        print(f"{memdir}: {len(errors)} failure(s), {len(warns)} advisory")
        for e in errors:
            print(f"  FAIL  {e}")
        for w in warns:
            print(f"  note  {w}")
        failed = failed or bool(errors)
    return 1 if failed else 0


def main() -> int:
    if sys.argv[1:2] == ["--check"]:
        return check(sys.argv[2:])
    if sys.argv[1:2] in (["-h"], ["--help"]):
        print(USAGE)
        return 0
    if sys.argv[1:]:
        print(f"memory-lint: unknown argument {clean(sys.argv[1])}\n{USAGE}", file=sys.stderr)
        return 2
    try:
        payload = json.load(sys.stdin)
    except ValueError as exc:
        _fail.block(HOOK, f"hook input is not JSON ({exc})", recovery=RECOVERY)

    fp = (payload.get("tool_input") or {}).get("file_path", "")
    if not fp:
        return 0
    p = Path(fp)
    if not is_memory_path(p):
        return 0
    if payload.get("hook_event_name") == "PreToolUse":
        return cap(p)

    errors, warns = lint(p.parent, p.name)
    if errors:
        for e in errors:
            print(f"memory-lint [FAIL]: {e}", file=sys.stderr)
        return 2
    if not warns:
        return 0
    # Advice only: the verified channel at exit 0 is additionalContext.
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PostToolUse",
        "additionalContext": "memory-lint [advisory]: " + " | ".join(warns),
    }}))
    return 0


def is_memory_path(p: Path) -> bool:
    """Only memory files: <config dir>/projects/<slug>/memory/<name>.md, anchored on the
    harness config dir so a repo folder with the same layout is never linted as
    memory. Both sides resolve, so a linked config folder and a trailing slash still match."""
    if p.suffix != ".md" or p.parent.name != "memory":
        return False
    return p.parent.parent.resolve().parent == (config_root() / "projects").resolve()


def is_memory_file(f: Path) -> bool:
    """A memory file as the lint counts it: a visible .md file that is not the index."""
    return f.suffix == ".md" and not f.name.startswith(".") and f.name != "MEMORY.md"


def cap(p: Path) -> int:
    """PreToolUse: refuse creating a memory file when the folder already holds MEMORY_FILE_CAP.
    The count is taken before the write (no lock). An existing file, the index and a name the
    lint does not count always pass."""
    if not is_memory_file(p) or p.exists():
        return 0
    try:
        names = os.listdir(p.parent)
        count = sum(1 for n in names if is_memory_file(p.parent / n) and (p.parent / n).is_file())
    except FileNotFoundError:
        return 0        # the folder does not exist yet, so this is its first file
    except OSError as exc:
        _fail.block(HOOK, f"cannot read the memory folder {p.parent} ({exc})", recovery=PRE_RECOVERY)
    if count < MEMORY_FILE_CAP:
        return 0
    print(f"memory-lint [FAIL]: the memory folder already holds {count} memory files (the cap is {MEMORY_FILE_CAP}), "
          f"so {clean(p.name)} was not created. Merge the new fact into an existing memory file, or remove the "
          f"least relevant memory file first, then write again.", file=sys.stderr)
    return 2


def lint(memdir: Path, written: str, whole: bool = False) -> tuple[list[str], list[str]]:
    """(failures, advisories) for one memory folder; `written` is the file just written.
    Hook mode (whole=False) checks that file only, or the index itself when MEMORY.md was
    written; whole=True (--check) checks every file and every index line."""
    p = memdir / written
    index = memdir / "MEMORY.md"
    try:
        index_text = index.read_text(encoding="utf-8", errors="replace") if index.exists() else ""
        # os.listdir, not Path.glob: glob swallows a read error and returns an empty folder.
        mem_files = sorted(f for f in (memdir / n for n in os.listdir(memdir))
                           if is_memory_file(f) and f.is_file())
    except OSError as exc:
        _fail.block(HOOK, f"cannot read the memory folder {memdir} ({exc})", recovery=RECOVERY)

    errors: list[str] = []   # deterministic -> exit 2
    warns: list[str] = []    # advice (notes under --check)
    index_written = p.name == "MEMORY.md"

    if not index.exists():
        errors.append("MEMORY.md index is missing - every memory dir needs one")

    targets = mem_files if whole else [f for f in mem_files if f.name == p.name]
    today = datetime.date.today()

    for f in targets:
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            _fail.block(HOOK, f"cannot read {f} ({exc})", recovery=RECOVERY)
        stem = f.stem

        # Pointer in the index (unindexed memory is never recalled), matched exactly as
        # `(file.md)`. The file just written cannot have its pointer yet, since the two
        # land in separate writes, so for it the missing line is a reminder, not a failure.
        if f"({f.name})" not in index_text:
            if f.name == p.name:
                warns.append(f"{f.name}: add its pointer line to MEMORY.md next")
            else:
                errors.append(f"{f.name}: no pointer line in MEMORY.md (an unindexed memory is dead weight)")

        fm = frontmatter(text)
        if fm is None:
            errors.append(f"{f.name}: no YAML frontmatter")
            continue

        nm = re.search(r"(?m)^name:\s*(\S+)", fm)
        if not nm:
            errors.append(f"{f.name}: frontmatter missing `name:`")
        elif nm.group(1) != stem:
            errors.append(f"{f.name}: `name: {clean(nm.group(1))}` does not match filename stem `{stem}`")

        if not re.search(r"(?m)^description:\s*\S", fm):
            errors.append(f"{f.name}: frontmatter missing `description:`")

        tm = re.search(r"(?m)^\s*type:\s*(\S+)", fm)
        if not tm:
            errors.append(f"{f.name}: frontmatter missing `metadata.type`")
        elif tm.group(1) not in VALID_TYPES:
            errors.append(f"{f.name}: `type: {clean(tm.group(1))}` not in {sorted(VALID_TYPES)}")

        if whole:
            if tm and tm.group(1) in REVIEW_TYPES:
                warns.extend(review_notes(f.name, fm, today))
            warns.extend(path_notes(f.name, text[len(fm) + 4:]))

    # Every index pointer resolves to a file that exists (whole folder, or the index itself written).
    if whole or index_written:
        for link in re.findall(r"\]\(([^)\n]{1,200}\.md)\)", index_text):
            if not (memdir / Path(link).name).exists():
                errors.append(f"MEMORY.md pointer \u2192 {link} does not resolve to a file")

    # The index is the only memory text loaded every session: a title states the rule.
    # Bounded: the shown list is capped and each line is escaped before it reaches the agent.
    if whole:
        line_re = r"\s*[-*]\s*\[([^\]\n]{0,200})\]\(([^)\n]{1,200}\.md)\)(.*)"
        thin = []
        for ln in index_text.splitlines():
            m = re.fullmatch(line_re, ln)
            if m and len(m.group(1).split()) < MIN_TITLE_WORDS:
                thin.append((len(m.group(1).split()), ln.strip()))
        for n, ln in thin[:5]:
            warns.append(f"index line title has {n} words (want {MIN_TITLE_WORDS} or more, stating the rule): {clean(ln)}")
        if len(thin) > 5:
            warns.append(f"+{len(thin) - 5} more index lines with short titles")

    # The index loads every session, so each line stays under the cap.
    pointer = f"]({p.name})"
    long_lines = [ln for ln in index_text.splitlines()
                  if len(ln) >= INDEX_LINE_CAP and (whole or index_written or pointer in ln)]
    for ln in long_lines[:5]:
        stem = re.search(r"\]\(([^)\n]{1,200})\)", ln) if (whole or index_written) else None
        label = stem.group(1) if stem else p.name
        warns.append(f"index line for {clean(label)} is {len(ln)} chars; "
                     f"keep it under {INDEX_LINE_CAP}: what the memory holds and when to open it")
    if len(long_lines) > 5:
        warns.append(f"+{len(long_lines) - 5} more index lines over {INDEX_LINE_CAP} chars")

    return errors, warns


def review_notes(name: str, fm: str, today: datetime.date) -> list[str]:
    """Notes for a project or reference memory with no, a malformed or a past `review_by:`."""
    m = re.search(r"(?m)^[ \t]+review_by:[ \t]*(\S*)", fm)
    if not m or not m.group(1):
        return [f"{name}: no `review_by: YYYY-MM-DD` under metadata (project and reference memories get a review date)"]
    raw = m.group(1)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        return [f"{name}: review_by `{clean(raw)}` is not YYYY-MM-DD"]
    try:
        due = datetime.date.fromisoformat(raw)
    except ValueError:
        return [f"{name}: review_by `{clean(raw)}` is not YYYY-MM-DD"]
    return [f"{name}: review_by {raw} is in the past - re-check the memory, then set a new date"] if due < today else []


def path_notes(name: str, body: str) -> list[str]:
    """Notes for backticked `~/` paths in a memory body that do not exist on disk."""
    notes = []
    for span in dict.fromkeys(re.findall(r"`([^`\n]{1,200})`", body)):
        if not span.startswith("~/") or re.search(r"[<>*$]|\.\.\.", span):
            continue
        path = span.split()[0]
        if not Path(path).expanduser().exists():
            notes.append(f"{name}: path `{clean(path)}` does not exist")
    return notes


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        # The lint could not run, so the write is not known to be clean: block it and say why.
        _fail.block(HOOK, exc, recovery=RECOVERY)
