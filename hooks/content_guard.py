#!/usr/bin/env python3
"""Purpose: keep sensitive or hidden content out of what the agent writes, at the moment it writes
it: invisible characters in new file content (refused), project identifiers in files that travel
(surfaced, the write proceeds), and a commit message or PR text that names sensitive material or
carries an identifier (refused, since a message is permanent and never scrubbed).
Radius: PreToolUse on Write, Edit, MultiEdit, NotebookEdit and Bash. For a file tool it reads only
the new text (old_string is exempt, so existing bytes stay matchable); for Bash it reads only the
message a `git commit` or `gh pr create|edit|merge` (or the pulls API) sends. It can refuse the
call or add context; it changes nothing.

Every detector and the term rule are the sanitize skill's (skills/sanitize/scripts/detect.py, the
one rule source), found beside this hook's folder; the station term list is
~/.claude/private/identifier-terms.txt, plus the PROJECTS/ folder names of the target's repo. The
push check runs the same rules over everything pushed, so this is the early warning.

Identifiers are surfaced for files that travel (GUARDED below), including explicit
research paths. Other project working files (detect.PROJECT_PATHS) are exempt;
the model judges each hit and is never shown the value.
A detector that does not load, or a payload it cannot read, refuses the call (_fail.block): a
guard that cannot check does not let the write through. A leading `--terms-file PATH` is for tests.
"""
from __future__ import annotations

import importlib.util
import json
import pathlib
import re
import shlex
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from _fail import block  # noqa: E402

NAME = "content_guard.py"


_DETECT = []


def _load_detect():
    """The engine by exact file path, loaded once: a missing folder must not import another module
    named detect, and a test's --terms-file must reach the same module main() uses."""
    if _DETECT:
        return _DETECT[0]
    path = HERE.parent / "skills" / "sanitize" / "scripts" / "detect.py"
    if not path.is_file():
        raise FileNotFoundError(f"{path} is missing")
    sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location("detect", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["detect"] = module
    spec.loader.exec_module(module)
    _DETECT.append(module)
    return module


# ------------------------------------------------------------------ files that travel

RESEARCH_PATHS = ("/tasks/research/", "/docs/research/")

GUARDED = (
    "/.claude/skills/", "/.agents/skills/", "/.claude/hooks/", "/.claude/tools/", "/.claude/agents/",
    "/.claude/commands/", "/.agents/hooks/", "/.agents/agents/", "/.agents/commands/",
    "/_RESEARCH/", "/RESEARCH/", "/LEARNING/", "/KNOWLEDGE-BASE/", "/docs/harnesses/",
    # harness seed sources in the agents repo; a station's own ~/.codex and the like are not these
    "/.agents/.claude/sources/", "/.agents/.claude/seed.json", "/.agents/.codex/", "/.agents/.copilot/",
    "/.agents/.antigravity/", "/.agents/.cursor/", "/.agents/.goose/", "/.agents/.pi/", "/.agents/.ollama/",
)
# Always checked: this guard and the term list itself (only the list's comment lines).
SELF_GUARDED = ("/hooks/content_guard.py", "/private/identifier-terms.txt")
REASONS = {
    "disclosure": "describes the sensitivity, not the change",
    "term": "a project alias",
    "role_code": "a person's initials with a role code",
    "catalog": "an environment-prefixed catalog name",
    "project_folder": "a project folder-naming convention",
}
WRITE_TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")


def new_text(tool: str, ti: dict) -> str:
    if tool == "Write":
        text = ti.get("content", "")
    elif tool == "Edit":
        text = ti.get("new_string", "")
    elif tool == "NotebookEdit":
        text = ti.get("new_source", "")
    else:
        edits = ti.get("edits", [])
        text = "\n".join(e.get("new_string", "") for e in edits if isinstance(e, dict)) if isinstance(edits, list) else ""
    if not isinstance(text, str):
        raise ValueError(f"the new text of a {tool} call is not a string")
    return text


def guarded(path: str, detect) -> bool:
    p = path.replace("\\", "/")
    p = p if p.startswith("/") else "/" + p
    if p.endswith(SELF_GUARDED):
        return True
    if any(m in p for m in RESEARCH_PATHS):
        return True
    if any(m in p for m in detect.PROJECT_PATHS):
        return False
    return any(m in p for m in GUARDED)


def repo_of(path: pathlib.Path) -> pathlib.Path | None:
    for parent in [path] + list(path.parents):
        if (parent / ".git").exists():
            return parent
    return None


def terms_for(path: pathlib.Path, detect) -> set[str]:
    return set(detect.station_terms_lenient() or ()) | detect.project_aliases(repo_of(path))


def describe(hits, text: str) -> list[str]:
    """Reason, line and length per distinct value, never the value: the list is not the model's."""
    seen, out = set(), []
    for h in sorted(hits, key=lambda h: h.start):
        value = text[h.start:h.end]
        if value in seen:
            continue
        seen.add(value)
        out.append(f"{REASONS.get(h.cls, 'a ' + h.cls.replace('_', ' '))}, line {text.count(chr(10), 0, h.start) + 1}, {len(value)} chars")
    return out


def check_write(tool: str, ti: dict, detect) -> int:
    text = new_text(tool, ti)
    hidden: dict[str, list[int]] = {}
    for i, _rule in detect.hidden_chars(text, skip_leading_bom=False):
        hidden.setdefault(f"U+{ord(text[i]):04X}", []).append(i)
    if hidden:
        detail = "; ".join(f'{cp} at offset(s) {", ".join(map(str, pos[:5]))}{" ..." if len(pos) > 5 else ""}'
                           for cp, pos in sorted(hidden.items()))
        print(f"invisible/non-standard characters rejected in new content: {detail}. Replace each with a plain "
              "space or remove it; old_string matching is exempt, new content is not.", file=sys.stderr)
        return 2
    target = ti.get("file_path") or ti.get("notebook_path") or ""
    if not text or not target or not guarded(str(target), detect):
        return 0
    scanned = text
    if str(target).replace("\\", "/").endswith(SELF_GUARDED[1]):       # the list's entries ARE the terms
        scanned = "\n".join(ln for ln in text.splitlines() if ln.strip() == "#" or ln.strip().startswith("# "))
    path = pathlib.Path(str(target)).expanduser()
    hits = [h for h in detect.find(scanned, terms_for(path, detect)) if h.cls in REASONS]
    if not hits:
        return 0
    detail = describe(hits, scanned)
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "additionalContext": (
            f"IDENTIFIER CHECK (write allowed) on a file that travels: {target}. Hits: "
            f"{'; '.join(detail[:8])}{' ...' if len(detail) > 8 else ''}. Judge each one: if it is a private "
            "project, client or person identifier, or a real tracker number, replace it now with a role "
            "description or a synthetic stand-in, or move the content under PROJECTS/ or tasks/. If it is an "
            "ordinary word or a fixture, leave it and say so in one line to the user. Do not quote the token back.")}}))
    return 0


# ------------------------------------------------------------------ commit and PR messages

GH_PR_ACTIONS = ("create", "edit", "merge")
GH_TEXT_LONG, GH_TEXT_SHORT = ("--title", "--subject", "--body"), ("-t", "-b")
GH_FILE_LONG, GH_FILE_SHORT = ("--body-file",), ("-F",)
GH_VALUE_FLAGS = ("-R", "--repo", "--hostname")
GH_API_FIELDS = ("title", "body", "commit_title", "commit_message")
GH_BODY_FILE_MAX = 256 * 1024
WRAPPERS = ("env", "command", "time", "exec", "nohup", "builtin")
OPERATORS = {";", "&&", "||", "|", "&", "|&", ";;", "(", ")"}


def _segments(command):
    """The simple commands as token lists, split on operators after quoting is resolved; None when
    the command cannot be parsed."""
    try:
        lex = shlex.shlex(command, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        tokens = list(lex)
    except ValueError:
        return None
    out, cur = [], []
    for tok in tokens:
        if tok in OPERATORS:
            if cur:
                out.append(cur)
            cur = []
        else:
            cur.append(tok)
    if cur:
        out.append(cur)
    return out


def _command_words(tokens):
    """The tokens from the program name on: VAR=value assignments and wrappers (env, time) removed."""
    tokens = list(tokens)
    while tokens:
        if "=" in tokens[0] and not tokens[0].startswith("-"):
            tokens = tokens[1:]
        elif pathlib.PurePath(tokens[0]).name in WRAPPERS:
            tokens = tokens[1:]
            while tokens and (tokens[0].startswith("-") or "=" in tokens[0]):
                tokens = tokens[1:]
        else:
            break
    return tokens


def _git_commit_args(tokens):
    """The arguments after `commit` when these tokens run `git commit`, else None."""
    words = _command_words(tokens)
    if not words or pathlib.PurePath(words[0]).name != "git":
        return None
    i = 1
    while i < len(words):
        tok = words[i]
        if tok == "commit":
            return words[i + 1:]
        if tok in ("-C", "--git-dir", "--work-tree", "-c"):
            i += 2
            continue
        if tok.startswith("-"):
            i += 1
            continue
        return None                               # some other subcommand
    return None


def _gh_kind(tokens):
    """('pr', words) for `gh pr create|edit|merge`, ('api', words) for `gh api`, else (None, [])."""
    words = _command_words(tokens)
    if not words or pathlib.PurePath(words[0]).name != "gh":
        return None, []
    rest, plain, i = words[1:], [], 0
    while i < len(rest):
        tok = rest[i]
        if tok in GH_VALUE_FLAGS:
            i += 2
            continue
        if tok.startswith("-"):
            i += 1
            continue
        plain.append(tok)
        if len(plain) == 2:
            break
        i += 1
    if plain[:1] == ["api"]:
        return "api", words
    if len(plain) == 2 and plain[0] == "pr" and plain[1] in GH_PR_ACTIONS:
        return "pr", words
    return None, []


def _flag_values(tokens, long_flags, short_flags):
    """Every value given to the flags: `--x v`, `--x=v`, `-x v`, `-xv`."""
    values = []
    for i, tok in enumerate(tokens):
        nxt = tokens[i + 1] if i + 1 < len(tokens) else None
        if tok in long_flags or tok in short_flags:
            if nxt is not None:
                values.append(nxt)
        elif tok.startswith("--") and tok.split("=", 1)[0] in long_flags and "=" in tok:
            values.append(tok.split("=", 1)[1])
        elif any(tok.startswith(s) and len(tok) > 2 and not tok.startswith("--") for s in short_flags):
            values.append(tok[2:])
    return values


def _heredocs(command):
    return [m.group(2) for m in re.finditer(r"<<-?\s*['\"]?([A-Za-z_]\w*)['\"]?[^\n]*\n(.*?)\n\s*\1\b", command, re.S)]


def _read_body(value, base, command, unverifiable):
    if value == "-":
        docs = _heredocs(command)
        if not docs:
            unverifiable.append("a PR body read from stdin with no heredoc in the command")
        return docs
    try:
        p = pathlib.Path(value).expanduser()
        p = p if p.is_absolute() else base / p
        if not p.is_file():
            unverifiable.append("a PR body file that does not exist yet (write it in an earlier call)")
        elif p.stat().st_size > GH_BODY_FILE_MAX:
            unverifiable.append(f"a PR body file over {GH_BODY_FILE_MAX} bytes")
        else:
            return [p.read_text(encoding="utf-8", errors="replace")]
    except (OSError, RuntimeError):
        unverifiable.append("a PR body file that cannot be read")
    return []


def gh_text(command, cwd=None):
    """(text, unverifiable) for every `gh pr` and pulls-API call: titles, subjects, bodies and body
    files, and a reason for each body that cannot be read before it is sent."""
    segments = _segments(command)
    if segments is None:
        return "", ["the command could not be parsed, so a PR title or body in it cannot be checked"] \
            if re.search(r"\bgh\b[^\n]*\b(pr|api)\b", command) else []
    chunks, unverifiable = [], []
    base = pathlib.Path(cwd) if cwd else pathlib.Path.cwd()
    for tokens in segments:
        kind, words = _gh_kind(tokens)
        if kind == "pr":
            chunks += _flag_values(words, GH_TEXT_LONG, GH_TEXT_SHORT)
            for value in _flag_values(words, GH_FILE_LONG, GH_FILE_SHORT):
                chunks += _read_body(value, base, command, unverifiable)
        elif kind == "api" and any("pulls" in w for w in words):
            for value in _flag_values(words, ("--field", "--raw-field"), ("-f", "-F")):
                key, _, val = value.partition("=")
                if key in GH_API_FIELDS:
                    chunks.append(val)
    return "\n".join(c for c in chunks if c), unverifiable


def git_message(command):
    """The `git commit` message: its -m/--message values, and a heredoc only when the commit reads
    its message from stdin (-F - or --file=-). Empty when the command runs no commit. Text in
    other commands of the same line (a script, a heredoc fed to python) is never the message."""
    segments = _segments(command) or []
    chunks = []
    for tokens in segments:
        args = _git_commit_args(tokens)
        if args is None:
            continue
        for i, tok in enumerate(args):
            nxt = args[i + 1] if i + 1 < len(args) else None
            if tok.startswith("--message="):
                chunks.append(tok.split("=", 1)[1])
            elif tok in ("-m", "--message") and nxt is not None:
                chunks.append(nxt)
            elif tok.startswith("-m") and len(tok) > 2:
                chunks.append(tok[2:])
            elif tok.startswith("-") and not tok.startswith("--") and len(tok) > 2 and tok.endswith("m") and nxt is not None:
                chunks.append(nxt)                # a cluster such as -am or -qm
            elif (tok in ("-F", "--file") and nxt in ("-", "/dev/stdin")) or tok in ("--file=-", "-F-"):
                chunks += _heredocs(command)
    return "\n".join(chunks)


def message_of(command, cwd=None):
    """Every message text the command sends: a commit's and every PR title, subject and body."""
    return "\n".join(t for t in (git_message(command), gh_text(command, cwd)[0]) if t)


def check_command(ti: dict, cwd, detect) -> int:
    command = ti.get("command", "")
    if not isinstance(command, str):
        raise ValueError("tool_input.command is not text")
    unverifiable = gh_text(command, cwd)[1]
    if unverifiable:
        print("PR text refused: it cannot be checked before it becomes a merge commit's message: "
              + "; ".join(unverifiable) + ". Pass the title and body inline, or write the body file "
              "in an earlier call and pass its path.", file=sys.stderr)
        return 2
    text = message_of(command, cwd)
    if not text.strip():
        return 0
    hits = detect.find_message(text, terms_for(pathlib.Path(cwd or pathlib.Path.cwd()), detect))
    if not hits:
        return 0
    detail = describe(hits, text)
    print("commit message refused:\n  " + "; ".join(detail[:8]) + ("; ..." if len(detail) > 8 else "")
          + "\n\nA commit message is permanent, searchable and never scrubbed. One that names what was "
          "removed is a signpost: it gives the category, the files and the date window, and no later edit "
          "reaches it.\nSay what changed, not why it was sensitive. 'Generalize skill examples and paths for "
          "packaging' reads the same to a future maintainer and points at nothing. Keep the rationale in the "
          "private tracker.", file=sys.stderr)
    return 2


def main() -> int:
    payload = json.load(sys.stdin)
    if not isinstance(payload, dict):
        raise ValueError("stdin is not a JSON object")
    tool = payload.get("tool_name", "")
    if tool not in WRITE_TOOLS and tool != "Bash":
        return 0
    ti = payload.get("tool_input") or {}
    detect = _load_detect()
    if tool == "Bash":
        cwd = payload.get("cwd") if isinstance(payload.get("cwd"), str) else None
        return check_command(ti, cwd, detect)
    return check_write(tool, ti, detect)


if __name__ == "__main__":
    try:
        if sys.argv[1:3] and sys.argv[1] == "--terms-file":
            _load_detect().take_terms_file(sys.argv[1:])
        sys.exit(main())
    except Exception as exc:                      # a guard that cannot check refuses the call
        block(NAME, exc)
