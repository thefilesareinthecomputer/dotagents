#!/usr/bin/env python3
"""Purpose: keep agents away from the files that must not be touched without the user: secret
env files, the station's private and state folders, the installed git hooks (which run the push
check), the folder claude-mem puts first on PATH, and the config that changes every session (a
question first).
Radius: PreToolUse on Read, Write, Edit, MultiEdit, NotebookEdit, Grep, Glob and Bash. It reads
the paths a call operates on (the file a file tool names; a search's path and glob; the path
arguments of a shell command), never prose: a commit message that mentions a file is not a hit.
It can deny a call or ask the user first; it changes nothing.

The rules are data, in protected-paths.json beside this file, with `~` resolved to the home
folder at runtime. A station adds its own private paths in ~/.claude/private/guard-private-paths.txt
(one "fragment<TAB>reason" per line; format in guard-private-paths.example.txt), matched without
regard to case against the same paths. It matches text, not the file system, so a path reached
through a variable or a link is not caught: an honest-case guard, not a sandbox. A headless seat
(AGENTS_APP_SEAT or BRAIN_SEAT set) cannot answer a question, so an ask becomes a deny there.
A config or station list it cannot read blocks every call (fail closed, through _fail.block).
"""
from __future__ import annotations

import json
import os
import re
import sys
from fnmatch import fnmatchcase
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from _fail import block  # noqa: E402
from _paths import norm, shell_paths  # noqa: E402

NAME = "protected_paths.py"
FILE_TOOLS = {"Read", "Write", "Edit", "MultiEdit", "NotebookEdit"}
WRITE_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}


def home() -> str:
    return os.path.expanduser("~")


def candidates(tool: str, ti: dict) -> list[str]:
    if tool in FILE_TOOLS:
        paths = [ti.get("file_path"), ti.get("notebook_path")] + [e.get("file_path") for e in ti.get("edits") or [] if isinstance(e, dict)]
        return [p for p in paths if isinstance(p, str) and p]
    if tool in ("Grep", "Glob"):
        p, pat, g = (ti.get(k) if isinstance(ti.get(k), str) else "" for k in ("path", "pattern", "glob"))
        joined = [f"{p}/{g}" if p and g else "", f"{p}/{pat}" if p and pat and tool == "Glob" else ""]
        return [x for x in (p, g, pat if tool == "Glob" else "", *joined) if x]
    if tool == "Bash":
        return shell_paths(str(ti.get("command") or ""))
    return []


def load_rules() -> list[dict]:
    try:
        rules = json.loads((HERE / "protected-paths.json").read_text(encoding="utf-8"))["rules"]
    except (OSError, ValueError, KeyError) as e:
        block(NAME, f"protected-paths.json could not be read ({e})")
    station = Path(home()) / ".claude" / "private" / "guard-private-paths.txt"
    if station.exists() or station.is_symlink():
        if not station.is_file():
            block(NAME, f"{station} is not a readable file")
        try:
            lines = station.read_text(encoding="utf-8-sig").splitlines()
        except (OSError, UnicodeDecodeError) as e:
            block(NAME, f"{station} could not be read ({e})")
        for n, line in enumerate(lines, 1):
            frag, _, reason = line.partition("\t")
            frag = frag.strip()
            if not frag or frag.startswith("#"):
                continue
            if any(c.isspace() for c in frag):
                block(NAME, f"line {n} of {station} has whitespace inside its path fragment; a tab must separate the reason")
            rules.append({"name": "station", "contains": frag.casefold(), "decision": "deny",
                          "reason": f"Blocked: this call names {frag}, which the user keeps private on this machine. "
                                    + (reason.strip() or "Ask the user.")})
    return rules


def hit(rule: dict, raw: str, path: str) -> bool:
    low = path.casefold()
    if "contains" in rule:
        return rule["contains"] in low or rule["contains"] in raw.casefold()
    if "basename" in rule:
        base = os.path.basename(low)
        if any(c in base for c in "*?["):       # a glob: does it name a protected file? A bare * does not
            if not base.strip("*?[]"):
                return False
            samples = [b.replace("*", "x") for b in rule["basename"]]
            return any(fnmatchcase(s, base) for s in samples)
        return any(fnmatchcase(base, b) for b in rule["basename"]) and not any(fnmatchcase(base, x) for x in rule.get("except", []))
    if "suffix" in rule:
        return any(low.endswith(s.casefold()) for s in rule["suffix"])
    under = norm(rule["under"], "/").casefold()
    return low == under or low.startswith(under + "/")


def applies(rule: dict, tool: str, command: str) -> bool:
    tools = rule.get("tools", "all")
    if tools != "all" and tool not in tools:
        return False
    if tool == "Bash" and rule.get("bash_writes") and not re.search(rule["bash_writes"], command):
        return False
    return True


def decide(payload: dict) -> tuple[str, str] | None:
    tool = str(payload.get("tool_name") or "")
    ti = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    found = candidates(tool, ti)
    if not found:
        return None
    command = str(ti.get("command") or "")
    cwd = str(payload.get("cwd") or "")
    for rule in load_rules():
        if not applies(rule, tool, command):
            continue
        for raw in found:
            if hit(rule, raw, norm(raw, cwd)):
                return rule["decision"], rule["reason"].replace("{path}", raw)
    return None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except ValueError as e:
        block(NAME, f"the payload is not JSON ({e})")
    verdict = decide(payload if isinstance(payload, dict) else {})
    if verdict is None:
        return 0
    decision, reason = verdict
    seat = os.environ.get("AGENTS_APP_SEAT") or os.environ.get("BRAIN_SEAT")
    if decision == "ask" and seat:
        decision, reason = "deny", f"brain-gate: claude-folder: seat {seat} may not do this; a headless seat cannot answer the question it raises. {reason}"
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision,
                                             "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
