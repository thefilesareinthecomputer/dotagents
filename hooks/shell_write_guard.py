#!/usr/bin/env python3
"""Purpose: stop a shell command from writing the files nothing else guards from the shell: the
harness's own config (~/.claude/settings.json and settings.local.json, the installed hooks in
~/.claude/hooks), the installed git hooks (~/.config/git/hooks, which run the push check) and a
repo's git internals (.git/config, .git/hooks). protected_paths.py covers the file tools, and a
shell write to the rest of ~/.claude or to a repo's .claude/settings files, where it asks first;
a local write in neither list is not guarded, and the push check catches what leaves the machine.
Radius: PreToolUse on Bash. It reads the write targets a command names (a redirect target, tee's
files, sed -i or perl -i files, the destination of cp, mv, install, ln, rsync, dd of=) and inline
interpreter code that writes; it denies the call or lets it through, and changes nothing.

Writing these files goes through their owners: `bash sync-hooks.sh` for the hooks and their
wiring, `git config` and the sanitize skill's install-git-hooks.sh for git. It matches text, so a
target built in a variable or written by a script the command runs is not caught: an honest-case
guard, not a sandbox. A payload it cannot read blocks the call (fail closed, through _fail.block).
"""
from __future__ import annotations

import json
import os
import re
import shlex
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _fail import block  # noqa: E402
from _paths import REDIRECT, heredocs, norm, shell_paths  # noqa: E402

NAME = "shell_write_guard.py"
SEGMENT = re.compile(r"\|\||&&|[;|\n]")
LAST_ARG_VERBS = {"cp", "mv", "install", "ln", "rsync"}
INPLACE = {"sed", "perl", "gsed"}
CODE_WRITE = re.compile(r"\.write_(text|bytes)\(|(writeFile|appendFile)(Sync)?\s*\(|open\([^)]*,\s*(mode\s*=\s*)?['\"][rbt]*[wax+]")


def protected(path: str) -> str | None:
    """What the path is, when it is one of the files this guard keeps; None otherwise."""
    home = os.path.expanduser("~")
    claude = os.path.join(home, ".claude")
    low = path.casefold()
    if low in (os.path.join(claude, "settings.json").casefold(), os.path.join(claude, "settings.local.json").casefold()):
        return "the harness settings"
    hooks = os.path.join(claude, "hooks").casefold()
    if low == hooks or low.startswith(hooks + "/"):
        return "the installed hooks"
    git_hooks = os.path.join(home, ".config", "git", "hooks").casefold()
    if low == git_hooks or low.startswith(git_hooks + "/"):
        return "the installed git hooks, which run the push check"
    if low.endswith("/.git/config"):
        return "a repo's git config"
    if "/.git/hooks/" in low + "/":
        return "a repo's git hooks"
    return None


def targets(command: str) -> list[str]:
    """The write targets the command names. A here-document body fed to a program is that program's
    data (H6.2): no redirect or verb is read in it, and code in it that writes counts the paths that
    code names, not every path in the command."""
    command, bodies = heredocs(command)
    out = [m.group(2) for m in REDIRECT.finditer(command)]
    for seg in SEGMENT.split(command):
        try:
            words = shlex.split(seg, posix=True)
        except ValueError:
            words = seg.split()
        if not words:
            continue
        verb, args = os.path.basename(words[0]), [w for w in words[1:] if not w.startswith("-")]
        if verb == "tee":
            out += args
        elif verb in INPLACE and any(w.startswith("-i") or w.startswith("-pi") for w in words[1:]):
            out += args
        elif verb in LAST_ARG_VERBS and args:
            out.append(args[-1])
        elif verb == "dd":
            out += [w[3:] for w in words[1:] if w.startswith("of=")]
    if CODE_WRITE.search(command):
        out += shell_paths(command)
    for body in bodies:
        if CODE_WRITE.search(body):
            out += shell_paths(body)
    return out


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except ValueError as e:
        block(NAME, f"the payload is not JSON ({e})")
    if not isinstance(payload, dict) or payload.get("tool_name") != "Bash":
        return 0
    ti = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    command, cwd = str(ti.get("command") or ""), str(payload.get("cwd") or "")
    for target in targets(command):
        what = protected(norm(target, cwd))
        if what:
            reason = (f"Blocked: this command writes {target}, {what}, from the shell. Change the hooks and their "
                      "wiring in the repo's hooks/ and run `bash sync-hooks.sh`; change the git hooks in the sanitize "
                      "skill's git-hooks/ and run its install-git-hooks.sh; change settings with the Edit tool (the "
                      "user approves it); change git config with `git config`.")
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                     "permissionDecisionReason": reason}}))
            return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
