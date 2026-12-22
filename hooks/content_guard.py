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
import os
import pathlib
import re
import shlex
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from _fail import block  # noqa: E402
from _paths import HEREDOC, heredocs  # noqa: E402

NAME = "content_guard.py"


_DETECT = []


def _load_detect():
    """The engine by exact file path, loaded once: a missing folder must not import another module
    named detect, and a test's --terms-file must reach the same module main() uses."""
    if _DETECT:
        return _DETECT[0]
    # skills/ sits beside the hook's folder, whether that is a station's (~/.claude/hooks) or the
    # repo's own hooks/; a linked hook folder is tried as linked first, then where it resolves to.
    beside = [pathlib.Path(os.path.abspath(__file__)).parent.parent, HERE.parent]
    paths = [b / "skills" / "sanitize" / "scripts" / "detect.py" for b in beside]
    path = next((p for p in paths if p.is_file()), paths[0])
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


class Parsed:
    """One reading of a command, made once per call: the simple commands as token lists (None when
    the quoting cannot be parsed), the here-document bodies a program reads as data, the same bodies
    as the shell would hand them on (None where it may change the bytes), and whether the parts run
    one after another to the end (no pipe, `||`, subshell or background job, any of which can leave
    a file half written, or unwritten, when gh reads it)."""

    def __init__(self, command):
        cut, found = heredocs(command, every=True)
        # a message is checked as written, so a body the shell expands or runs is read here too
        self.docs = [text for _, text, _, ended in found if ended]
        self.bodies = []
        for opener, text, _, ended in found:
            quoted = bool(HEREDOC.search(opener).group(2))
            self.bodies.append(text if ended and (quoted or not re.search(r"[$`\\]", text)) else None)
        self.segments, self.plain = None, True
        # _paths.segments is not used: it falls back to a regex split when quoting is unbalanced, and
        # this hook must refuse that case. Each line a backslash continues is joined to the next.
        lex = shlex.shlex(cut.replace("\\\n", ""), posix=True, punctuation_chars=";&|()<>\n")
        lex.whitespace_split = True
        lex.whitespace = lex.whitespace.replace("\n", "")
        try:
            tokens = list(lex)
        except ValueError:
            return
        out, cur = [], []
        for tok in tokens:
            if not tok.strip(";&|()<>\n") and (set(tok) & set("|()") or re.search(r"(?<![&<>])&(?![&>])", tok)):
                self.plain = False
            # shlex merges a run of punctuation into one token (`;\n`, `&&\n`): any all-punctuation
            # token holding a separator character separates; a redirect (`>`, `2>&1`, `<<`) holds none.
            if tok in OPERATORS or (not tok.strip(";&|()<>\n") and any(c in tok for c in ";|()\n")):
                if cur:
                    out.append(cur)
                cur = []
            else:
                cur.append(tok)
        if cur:
            out.append(cur)
        self.segments = out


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


def _norm(word, base):
    """A literal path as one absolute string, None for a word the shell would expand."""
    if not word or word.startswith("-") or re.search(r"[$`*?\[\]{}]", word):
        return None
    p = pathlib.Path(word).expanduser()
    return os.path.normpath(str(p if p.is_absolute() else base / p))


def _heredoc_write(tokens):
    """(target word, redirect kind) when these tokens are `cat > F <<D`, `cat <<D > F` or `tee F <<D`,
    else None: any other producer, or a second redirect, makes the final bytes unclear."""
    words, targets, i = [], [], 0
    while i < len(tokens):
        tok = tokens[i]
        if tok == "<<":
            i += 2                                # the delimiter word
            continue
        if tok in (">", ">>") and i + 1 < len(tokens):
            targets.append((tok, tokens[i + 1]))
            i += 2
            continue
        if any(c in tok for c in "<>&"):
            return None
        words.append(tok)
        i += 1
    if words == ["cat"] and len(targets) == 1 and targets[0][0] == ">":
        return targets[0][1]
    if len(words) == 2 and words[0] == "tee" and not targets and not words[1].startswith("-"):
        return words[1]
    return None


def _track_write(tokens, bodies, ordinal, writes, base):
    """Record in `writes` what this segment does to files: a literal heredoc write sets the path's
    body; a second write, an append, another redirect or any other mention of a written path makes
    it None (unclear). Returns the heredoc ordinal after this segment."""
    count = tokens.count("<<")
    target = _heredoc_write(tokens) if count == 1 else None
    path = _norm(target, base) if target else None
    for i, tok in enumerate(tokens):
        key = _norm(tok, base)
        if key is not None and key != path and (key in writes or (i and tokens[i - 1] in (">", ">>"))):
            writes[key] = None
    if path is not None:
        writes[path] = None if path in writes else (bodies[ordinal] if ordinal < len(bodies) else None)
    return ordinal + count


def _cd_target(tokens, base):
    """The folder a `cd`, `pushd` or `popd` leaves the command in, as a path; None when it cannot be
    followed (no operand, `-`, a word the shell expands, or a stack pop)."""
    args = [t for t in tokens[1:] if not (t.startswith("-") and len(t) > 1)]
    if tokens[0] == "popd" or base is None or len(args) != 1 or args[0] == "-":
        return None
    key = _norm(args[0], base)
    return pathlib.Path(key) if key else None


def _read_body(value, base, parsed, unverifiable, writes=None):
    if value == "-":
        if not parsed.docs:
            unverifiable.append("a PR body read from stdin with no heredoc in the command")
        return parsed.docs
    try:
        p = pathlib.Path(value).expanduser()
        if base is None and not p.is_absolute():
            unverifiable.append("a PR body file in a folder the command changed to in a way that cannot be followed (pass its absolute path)")
            return []
        p = p if p.is_absolute() else base / p
        key = _norm(value, base)
        if key is not None and writes and key in writes:     # this command writes it before the call
            if writes[key] is not None:
                return [writes[key]]
            unverifiable.append("a PR body file that does not exist yet (write it in an earlier call)")
        elif not p.is_file():
            unverifiable.append("a PR body file that does not exist yet (write it in an earlier call)")
        elif p.stat().st_size > GH_BODY_FILE_MAX:
            unverifiable.append(f"a PR body file over {GH_BODY_FILE_MAX} bytes")
        else:
            return [p.read_text(encoding="utf-8", errors="replace")]
    except (OSError, RuntimeError):
        unverifiable.append("a PR body file that cannot be read")
    return []


def gh_text(command, cwd=None, parsed=None):
    """(text, unverifiable) for every `gh pr` and pulls-API call: titles, subjects, bodies and body
    files, and a reason for each body that cannot be read before it is sent. A relative body file is
    read in the folder gh runs in: the payload's, moved by each `cd` before the call."""
    parsed = parsed or Parsed(command)
    segments = parsed.segments
    if segments is None:
        return "", ["the command could not be parsed, so a PR title or body in it cannot be checked"] \
            if re.search(r"\bgh\b[^\n]*\b(pr|api)\b", command) else []
    chunks, unverifiable = [], []
    base = pathlib.Path(cwd) if cwd else pathlib.Path.cwd()
    bodies, writes, ordinal = parsed.bodies, {}, 0
    # openers and bodies disagree, or a part may not have finished when gh runs: trust no body
    if sum(t.count("<<") for t in segments) != len(bodies) or (bodies and not parsed.plain):
        bodies = []
    for tokens in segments:
        if tokens[0] in ("cd", "pushd", "popd"):    # a relative path now names another file
            bodies, writes = [], {k: None for k in writes}
            base = _cd_target(tokens, base) if parsed.plain else None
        kind, words = _gh_kind(tokens)
        if kind == "pr":
            chunks += _flag_values(words, GH_TEXT_LONG, GH_TEXT_SHORT)
            for value in _flag_values(words, GH_FILE_LONG, GH_FILE_SHORT):
                chunks += _read_body(value, base, parsed, unverifiable, writes)
        elif kind == "api" and any("pulls" in w for w in words):
            for value in _flag_values(words, ("--field", "--raw-field"), ("-f", "-F")):
                key, _, val = value.partition("=")
                if key in GH_API_FIELDS:
                    chunks.append(val)
        if base is not None:
            ordinal = _track_write(tokens, bodies, ordinal, writes, base)
    return "\n".join(c for c in _with_substituted(chunks, parsed) if c), unverifiable


def _with_substituted(chunks, parsed):
    """The message chunks, plus the command's here-document bodies when a chunk takes its text from
    one (`-m "$(cat <<'EOF' ... )"`, `--body "$(cat <<'EOF' ... )"`): the text is in the body, and
    the flag's own value holds only the opener."""
    return chunks + parsed.docs if any("<<" in c for c in chunks if c) else chunks


def git_message(command, parsed=None):
    """The `git commit` message: its -m/--message values, and a heredoc only when the commit reads
    its message from stdin (-F - or --file=-). Empty when the command runs no commit. Text in
    other commands of the same line (a script, a heredoc fed to python) is never the message."""
    parsed = parsed or Parsed(command)
    segments = parsed.segments or []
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
                chunks += parsed.docs
    return "\n".join(_with_substituted(chunks, parsed))


def message_of(command, cwd=None, gh=None, parsed=None):
    """Every message text the command sends: a commit's and every PR title, subject and body. `gh` is
    gh_text's result and `parsed` the command's one reading, when the caller already has them."""
    parsed = parsed or Parsed(command)
    return "\n".join(t for t in (git_message(command, parsed), (gh or gh_text(command, cwd, parsed))[0]) if t)


def check_command(ti: dict, cwd, detect) -> int:
    command = ti.get("command", "")
    if not isinstance(command, str):
        raise ValueError("tool_input.command is not text")
    parsed = Parsed(command)
    gh = gh_text(command, cwd, parsed)
    unverifiable = gh[1]
    if unverifiable:
        print("PR text refused: it cannot be checked before it becomes a merge commit's message: "
              + "; ".join(unverifiable) + ". Pass the title and body inline, or write the body file "
              "in an earlier call and pass its path.", file=sys.stderr)
        return 2
    text = message_of(command, cwd, gh, parsed)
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
    if tool == "Bash" and isinstance(ti.get("command"), str) and not re.search(r"\b(git|gh)\b", ti["command"]):
        return 0                                  # nothing here can send a commit or PR text: skip the load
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
