#!/usr/bin/env python3
"""sync_antigravity_agents.py - translate canonical agents/*.md into Antigravity subagents.

Purpose: Translate Claude-format agents/*.md into Antigravity subagent definitions under ~/.gemini/config/agents/.
Radius: Run by hand or by seed.py (--check / --home / --repo). Reads <repo>/agents/*.md; writes only translated
*.md files and .sync-antigravity-agents under <home>/.gemini/config/agents/; never overwrites or removes
unmanaged station-local agent files, and refuses a symlinked destination directory.

Exit codes: 0 in parity or synced; 1 --check found changes needed; 2 usage, schema, or safety error.
Stdlib only, Python 3.9+.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from pathlib import Path

VERSION = "1.0.0"
REPO = Path(os.environ.get("AGENTS_REPO") or Path(__file__).resolve().parents[3])
MANIFEST = ".sync-antigravity-agents"

# Verified empirically against Antigravity CLI (agy 1.6.5) and antigravity.google/docs/subagents.md.
MODEL_MAP: dict[str, str] = {
    "inherit": "inherit",
    "opus": "pro",
    "sonnet": "flash",
    "haiku": "flash",
    "pro": "pro",
    "flash": "flash",
    "flash_lite": "flash_lite",
}

# Verified against agy 1.6.5 declared CLI tools. IDE-only names (grep_search, find_by_name,
# read_url_content) are dropped or can hang subagents in CLI mode; codebase search runs through
# sandboxed run_command.
TOOL_MAP: dict[str, list[str]] = {
    "Read": ["read_file"],
    "Write": ["write_file"],
    "Edit": ["edit_file"],
    "Bash": ["run_command", "manage_task"],
    "Grep": ["run_command"],
    "Glob": ["run_command"],
    "WebSearch": ["search_web"],
    "WebFetch": ["search_web"],
    "read_file": ["read_file"],
    "write_file": ["write_file"],
    "edit_file": ["edit_file"],
    "run_command": ["run_command"],
    "manage_task": ["manage_task"],
    "search_web": ["search_web"],
    "send_message": ["send_message"],
}

NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")


class SyncError(Exception):
    pass


def _unquote(raw: str) -> str:
    s = raw.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ("'", '"'):
        return s[1:-1]
    return s


def parse_frontmatter(text: str, path: Path) -> tuple[dict[str, object], str]:
    """Parse minimal YAML frontmatter (scalars, folded scalars, and string lists) and body."""
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        raise SyncError(f"{path}: missing opening YAML frontmatter delimiter '---'")
    end = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end = i
            break
    if end is None:
        raise SyncError(f"{path}: missing closing YAML frontmatter delimiter '---'")

    fm: dict[str, object] = {}
    fm_lines = [ln.rstrip("\r\n") for ln in lines[1:end]]
    i = 0
    while i < len(fm_lines):
        line = fm_lines[i]
        if not line.strip() or line.lstrip().startswith("#"):
            i += 1
            continue
        m = re.match(r"^([A-Za-z0-9_-]+)\s*:\s*(.*)$", line)
        if not m:
            raise SyncError(f"{path}: unreadable frontmatter line {i + 2}: {line!r}")
        key, val = m.group(1), m.group(2).strip()
        if val in (">", ">-", "|", "|-"):
            block: list[str] = []
            i += 1
            while i < len(fm_lines) and (fm_lines[i].startswith((" ", "\t")) or not fm_lines[i].strip()):
                block.append(fm_lines[i].strip())
                i += 1
            sep = " " if val.startswith(">") else "\n"
            fm[key] = sep.join(p for p in block if p).strip()
            continue
        if not val:
            items: list[str] = []
            i += 1
            while i < len(fm_lines):
                sub = fm_lines[i]
                if not sub.strip():
                    i += 1
                    continue
                lm = re.match(r"^\s+-\s+(.+)$", sub)
                if not lm:
                    break
                items.append(_unquote(lm.group(1)))
                i += 1
            fm[key] = items
            continue
        if val.startswith("[") and val.endswith("]"):
            inner = val[1:-1].strip()
            fm[key] = [_unquote(x) for x in inner.split(",") if x.strip()] if inner else []
        else:
            fm[key] = _unquote(val)
        i += 1

    body = "".join(lines[end + 1:])
    return fm, body


def map_tools(raw_tools: object, path: Path) -> list[str]:
    if isinstance(raw_tools, str):
        names = [t.strip() for t in raw_tools.split(",") if t.strip()]
    elif isinstance(raw_tools, list):
        names = [str(t).strip() for t in raw_tools if str(t).strip()]
    elif raw_tools is None:
        names = []
    else:
        raise SyncError(f"{path}: tools must be a comma-separated string or YAML list")

    mapped: list[str] = []
    for name in names:
        if name not in TOOL_MAP:
            raise SyncError(f"{path}: unmapped tool {name!r}; add a verified Antigravity CLI tool mapping before seeding")
        for agy_tool in TOOL_MAP[name]:
            if agy_tool not in mapped:
                mapped.append(agy_tool)
    if "send_message" not in mapped:
        mapped.append("send_message")
    return mapped


def map_model(raw_model: object, path: Path) -> str:
    if raw_model is None or raw_model == "":
        return "inherit"
    if not isinstance(raw_model, str):
        raise SyncError(f"{path}: model must be a string")
    key = raw_model.strip().lower()
    if key not in MODEL_MAP:
        raise SyncError(f"{path}: unmapped model {raw_model!r}; expected one of {', '.join(sorted(MODEL_MAP))}")
    return MODEL_MAP[key]


def map_skills(raw_skills: object, repo: Path, path: Path) -> list[str]:
    if raw_skills is None or raw_skills == "":
        return []
    if isinstance(raw_skills, str):
        names = [s.strip() for s in raw_skills.split(",") if s.strip()]
    elif isinstance(raw_skills, list):
        names = [str(s).strip() for s in raw_skills if str(s).strip()]
    else:
        raise SyncError(f"{path}: skills must be a list of skill names")

    resolved: list[str] = []
    for name in names:
        skill_dir = (repo / "skills" / name).resolve()
        if not (skill_dir / "SKILL.md").is_file():
            raise SyncError(f"{path}: skill {name!r} not found at {skill_dir / 'SKILL.md'}")
        resolved.append(str(skill_dir))
    return resolved


def translate_agent(src: Path, repo: Path) -> str:
    """Translate one canonical agents/*.md file into Antigravity frontmatter + verbatim body."""
    fm, body = parse_frontmatter(src.read_text(encoding="utf-8"), src)
    name = fm.get("name")
    desc = fm.get("description")
    if not isinstance(name, str) or not NAME_RE.fullmatch(name):
        raise SyncError(f"{src}: valid frontmatter 'name' is required")
    if not isinstance(desc, str) or not desc.strip():
        raise SyncError(f"{src}: non-empty frontmatter 'description' is required")

    tools = map_tools(fm.get("tools"), src)
    model = map_model(fm.get("model"), src)
    policy = "sandbox" if "run_command" in tools else "off"
    skills = map_skills(fm.get("skills"), repo, src)

    header = [
        "---",
        f"name: {name}",
        f"description: {json.dumps(desc)}",
        "subagent: true",
        "mainAgent: false",
        f"model: {model}",
        f"commandExecutionPolicy: {policy}",
        "tools:",
        *(f"  - {t}" for t in tools),
    ]
    if skills:
        header.append("skills:")
        header.extend(f"  - {s}" for s in skills)
    header.append("---")
    text = "\n".join(header) + "\n" + body.replace("\r\n", "\n")
    return text if text.endswith("\n") else text + "\n"


def _write_atomic(dest: Path, text: str) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=dest.parent, prefix=f".{dest.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.chmod(tmp, 0o644)
        os.replace(tmp, dest)
    except Exception:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _read_manifest(path: Path) -> set[str]:
    if not path.is_file():
        return set()
    return {ln.strip() for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()}


def sync(repo: Path, home: Path, check_only: bool) -> tuple[int, list[str]]:
    agents_src = repo / "agents"
    if not agents_src.is_dir():
        raise SyncError(f"{agents_src} does not exist")
    sources = sorted(p for p in agents_src.glob("*.md") if p.is_file())
    if not sources:
        raise SyncError(f"{agents_src} holds no *.md agent files")

    dest_dir = home / ".gemini" / "config" / "agents"
    if dest_dir.is_symlink():
        raise SyncError(f"{dest_dir} is a symlink; replace it with a real directory before syncing")

    desired: dict[str, str] = {p.name: translate_agent(p, repo) for p in sources}
    manifest_path = dest_dir / MANIFEST
    managed = _read_manifest(manifest_path)

    lines: list[str] = []
    needs_action = False
    new_managed: set[str] = set()

    for name, expected in desired.items():
        target = dest_dir / name
        if target.is_symlink():
            lines.append(f"skip local : {name} (symlink present - keeping yours)")
            continue
        if target.exists():
            current = target.read_text(encoding="utf-8")
            if name not in managed:
                lines.append(f"skip local : {name} (unmanaged local file - keeping yours)")
                continue
            new_managed.add(name)
            if current == expected:
                continue
            needs_action = True
            if check_only:
                lines.append(f"differs    : {name}")
            else:
                _write_atomic(target, expected)
                lines.append(f"updated    : {name}")
        else:
            needs_action = True
            new_managed.add(name)
            if check_only:
                lines.append(f"missing    : {name}")
            else:
                _write_atomic(target, expected)
                lines.append(f"installed  : {name}")

    stale = sorted(managed - set(desired))
    for name in stale:
        target = dest_dir / name
        if target.exists() and not target.is_symlink():
            needs_action = True
            if check_only:
                lines.append(f"prune      : {name} (removed from agents/)")
            else:
                target.unlink()
                lines.append(f"pruned     : {name}")

    manifest_text = "".join(f"{n}\n" for n in sorted(new_managed))
    if not check_only and (not manifest_path.exists() or manifest_path.read_text(encoding="utf-8") != manifest_text):
        _write_atomic(manifest_path, manifest_text)

    if not lines:
        lines.append(f"~/.gemini/config/agents matches agents/ ({len(desired)} subagents in parity)")
    return (1 if (check_only and needs_action) else 0), lines


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="sync_antigravity_agents.py",
        description="Translate canonical agents/*.md into Antigravity subagents under ~/.gemini/config/agents/.",
        epilog=(
            "examples:\n"
            "  python3 sync_antigravity_agents.py --check\n"
            "  python3 sync_antigravity_agents.py\n\n"
            "exit 0 in parity or synced, 1 --check found changes needed, 2 usage, schema, or safety error"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--check", action="store_true", help="report differences without writing; exit 1 if action needed")
    ap.add_argument("--home", default="~", help="target home directory (default: ~)")
    ap.add_argument("--repo", default=str(REPO), help="source ~/.agents repository path")
    ap.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    args = ap.parse_args(argv)

    try:
        rc, lines = sync(Path(args.repo).expanduser().resolve(), Path(args.home).expanduser().resolve(), args.check)
    except (SyncError, OSError, UnicodeError) as e:
        print(f"sync_antigravity_agents: {e}", file=sys.stderr)
        return 2

    for line in lines:
        print(line)
    return rc


if __name__ == "__main__":
    if sys.platform == "win32":
        for _stream in (sys.stdout, sys.stderr):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
