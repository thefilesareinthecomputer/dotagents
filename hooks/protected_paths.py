#!/usr/bin/env python3
"""Purpose: keep agents away from the files that must not be touched without the user: secret
env files, the station's private and state folders, the installed git hooks (which run the push
check), the folder claude-mem puts first on PATH, and the config that changes every session (a
question first).
Radius: PreToolUse on Read, Write, Edit, MultiEdit, NotebookEdit, Grep, Glob and Bash. It reads
the paths a call operates on (the file a file tool names; a search's path and glob; the path
arguments of a shell command), never prose: a commit message that mentions a file is not a hit.
Regex text in a here-document fed to a program is not a glob, nor is the pattern operand of grep,
rg or sed (after a shell keyword such as `do` or `then` too) or a find pattern that names no file,
and a redirect to a place a write rule does not protect is not a write of the protected place.
A name that `ls`, `du` or `stat` only lists or sizes is not a read of an env file, unless the
command could carry that name on into a read (xargs, a read loop, a substitution, -exec).
It can deny a call or ask the user first; it changes nothing.

The rules are data, in protected-paths.json beside this file, with `~` resolved to the home
folder at runtime. A station adds its own private paths in ~/.claude/private/guard-private-paths.txt
(one "fragment<TAB>reason" per line; format in guard-private-paths.example.txt), matched without
regard to case against the same paths. It matches text, not the file system, so a path reached
through a variable or a link is not caught: an honest-case guard, not a sandbox. zsh glob
qualifiers that run code (`.env(e:...:)`) are caught in the spellings _paths.QUALIFIER knows,
best effort: a text matcher cannot know every zsh spelling. A headless seat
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
from _paths import CODE_WRITE, REDIRECT, SPLIT, code_paths, heredocs, listing_operands, norm, run_paths, shell_paths, write_targets  # noqa: E402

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


CHANGES_DIR = re.compile(r"(^|[;&|(\s])(cd|pushd)\s|\s-C\s")
CHANGED_INTO = re.compile(r"(?:^|[;&|(\s])(?:cd|pushd)\s+(['\"]?)([^\s'\";&|)]+)\1")
CODE_WRITES = re.compile(CODE_WRITE.pattern + r"|shutil\.(copy|move)")


def without_redirects_elsewhere(rule: dict, command: str, cwd: str) -> str:
    """The command with each redirect cut out whose target is a plain path this rule does not
    protect (`> /tmp/run.log`), so that redirect is no evidence of writing the protected place. A
    target holding `$`, a backtick, a backslash, a glob or `..`, one the shell reads on past a quote,
    or a relative one after a `cd` or a `-C`, stays in."""
    def keep_or_cut(m: re.Match) -> str:
        target, after = m.group(2), command[m.end():m.end() + 1]
        if any(c in target for c in "$`\\*?[") or ".." in target.split("/") or after in ("'", '"') \
                or (not target.startswith(("/", "~")) and CHANGES_DIR.search(command)):
            return m.group(0)
        if hit(rule, target, norm(target, cwd)):
            return m.group(0)
        lead = m.group(0)[0]
        return (lead if lead not in "0123456789&>" else "") + " "
    return REDIRECT.sub(keep_or_cut, command)


def written(rule: dict, command: str, cwd: str) -> list[str]:
    """The paths of a shell command that a write rule judges. When the command's own text writes
    (the rule's `bash_writes`), every path it names counts except the script a simple command runs,
    since running a file is not writing it. A here-document fed to a program is that program's
    data: when its code writes, the paths it names as whole literals count, and a path that only
    sits in the text it writes does not (H6.2)."""
    shell, bodies = heredocs(command)
    out: list[str] = []
    if re.search(rule["bash_writes"], without_redirects_elsewhere(rule, shell, cwd)):
        out = shell_paths(shell)
        for ran in run_paths(command):
            for part in (x for x in SPLIT.split(ran) if x):
                if part in out:
                    out.remove(part)        # one occurrence: the same path as a redirect target stays
    for body in bodies:
        if CODE_WRITES.search(body):
            # code is not shell: only a write call counts, and it may write under a folder the command changed into
            out += code_paths(body) + [m.group(2) for m in CHANGED_INTO.finditer(shell)]
    return out


def decide(payload: dict) -> tuple[str, str] | None:
    tool = str(payload.get("tool_name") or "")
    ti = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    found = candidates(tool, ti)
    if not found:
        return None
    command = str(ti.get("command") or "")
    cwd = str(payload.get("cwd") or "")
    for rule in load_rules():
        tools = rule.get("tools", "all")
        if tools != "all" and tool not in tools:
            continue
        if tool == "Bash" and rule.get("aimed"):
            # a deny for a write aimed at this exact place: the target the command names, nothing looser
            found_here = write_targets(command)
        elif tool == "Bash" and rule.get("bash_writes"):
            # a write named by its own flag (`-o`, a clone's destination, `git -C dir pull`) counts for
            # that target, so `grep -o` near a ~/.claude path is no write of it
            found_here = written(rule, command, cwd) + named_write_targets(command)
        elif tool == "Bash" and "basename" in rule:
            # a name only listed or sized (`ls`, `du`, `stat`) is not a read of the file; each listed
            # occurrence drops one, so the same name read elsewhere in the command still counts
            found_here = list(found)
            for listed in listing_operands(command):
                if listed in found_here:
                    found_here.remove(listed)
        else:
            found_here = found
        for raw in found_here:
            if hit(rule, raw, norm(raw, cwd)):
                return rule["decision"], rule["reason"].replace("{path}", raw)
    return None


NAMED_WRITE = (
    re.compile(r"(?:^|\s)(?:-o|--output|--output-document|--out)(?:=|\s+)(['\"]?)([^\s'\";&|<>]+)\1"),
    re.compile(r"\bgit\s+(?:-C\s+\S+\s+)?clone\b[^|;&\n]*?\s(['\"]?)([^\s'\";&|<>-][^\s'\";&|<>]*)\1\s*(?:$|[;&|\n>])"),
    re.compile(r"\bgit\s+-C\s+(['\"]?)([^\s'\";&|<>]+)\1\s+(?:pull|checkout|restore|reset|apply|am|merge|stash|switch|worktree)\b"),
)


def named_write_targets(command: str) -> list[str]:
    """The targets of writes the command aims at one path: an `-o`/`--output` value, the last
    argument of `git clone`, and the folder `git -C` points a writing git subcommand at."""
    return [m.group(2) for rx in NAMED_WRITE for m in rx.finditer(command)]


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
