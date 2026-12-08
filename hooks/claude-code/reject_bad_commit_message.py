#!/usr/bin/env python3
"""PreToolUse hook: refuse a commit message that describes sensitive material.

A commit message is permanent, searchable, and never scrubbed. Removing an identifier
from a file while the commit says what was removed leaves a signpost that is worse than
the original: it names the category, points at the files, and dates the window, and no
file-level scan or later edit reaches it.

This blocks the `git commit` before it lands. Two classes:

  DISCLOSURE  the message describes the sensitivity rather than the change - "private
              aliases", "identifiers removed", "anonymize" refuse on their own; "scrub",
              "sanitize", "redact", "leak", "expose", "mask" are also ordinary
              engineering words and refuse unless the message uses them in a listed
              harmless collocation (a memory leak, sanitize user input, an exposed
              port, scrub build artifacts, a bitmask) - an unlisted subject fails
              closed
  IDENTIFIER  the message contains the thing itself - an alias, a work-item id, a
              person's initials with a role code, an environment-prefixed catalog

Say what changed, not why it was sensitive. "Generalize skill examples and paths for
packaging" carries the same meaning to a future reader with none of the signposting; the
rationale belongs in the private tracker, not in the object that ships with the code.

On any internal error (unreadable input, a missing companion file, an unreadable PROJECTS/ folder)
the hook refuses the commit through _fail.block and names itself, since a guard that cannot check
must not let the commit through.
"""
import importlib.util
import json
import os
import pathlib
import re
import shlex
import sys

# One matcher for both gates: the term list, the alias edge and case rules, the
# synthetic-ID rule and the no-echo report all live in the write-time hook.
# The companion reject_identifiers.py is loaded when main needs it, so a missing or broken one is
# an error the guard reports rather than an import failure that lets the commit through.
def _load(name):
    spec = importlib.util.spec_from_file_location(name, pathlib.Path(__file__).with_name(name + ".py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def fail_helper():
    """The shared failure helper; a hook that cannot load it still refuses the call."""
    try:
        return _load("_fail")
    except Exception as exc:
        print(f"blocked: reject_bad_commit_message.py could not load _fail.py ({type(exc).__name__}), so it "
              "refuses this call rather than let it through unchecked. Next step: restore _fail.py beside "
              "the hook, or the user switches the hook off in the harness's hook settings until it is fixed.",
              file=sys.stderr)
        sys.exit(2)

# Scope: this hook inspects ONE thing, the message of a `git commit` this command runs.
# Every other Bash call exits 0 immediately. The tool matcher can only key on tool name,
# so the narrowing to commits happens here in `_is_git_commit`.

# Phrases that only ever describe sensitivity: refused on their own.
DISCLOSURE = re.compile(
    r"\b("
    r"de-?identif\w*|anonymi[sz]\w*|pseudonymi[sz]\w*|"
    r"identifiers?\s+(removed|stripped|cleared|out)|"
    r"(private|client|project)\s+(alias|aliases|identifiers?|names?|data)|"
    r"real\s+(incident|incidents|names?|people|dates?)|"
    r"person(al)?\s+(initials|identifiers?)|work-?item\s+identifiers?"
    r")\b",
    re.I,
)
# Verbs that are also ordinary engineering vocabulary. They refuse on their own
# unless the message uses them in one of the listed harmless collocations (a
# memory leak, an input sanitizer, an exposed port, scrubbed build artifacts),
# so an unlisted subject fails closed rather than open. Paths, urls, filenames,
# output and markdown are what this repo scrubs, so "sanitize paths" is not
# harmless unless it is the user's or untrusted ones.
DISCLOSURE_VERB = re.compile(
    r"\b(scrub(bed|bing|s)?|saniti[sz](e|es|ed|er|ers|ing|ation)|redact(s|ed|ing|ion)?|"
    r"leak(ed|ing|s|age)?|expos(e|es|ed|ure|ing)|mask(ed|ing|s)?)\b",
    re.I,
)
HARMLESS_USE = re.compile(
    r"\b(memory|connection|resource|handle|fd|file[- ]descriptor|goroutine|thread|socket)"
    r"\s+leak(s|ed|age)?\b|"
    r"\bsaniti[sz]\w*\s+(the\s+)?((user|untrusted)\s+)?(input|inputs|html|sql|args|arguments|"
    r"query|queries)\b|"
    r"\bsaniti[sz]\w*\s+(the\s+)?(user|untrusted)\s+(output|markdown|filename|filenames|"
    r"url|urls|path|paths)\b|"
    r"\bexpos\w*\s+(a\s+|the\s+)?(port|ports|endpoint|endpoints|api|metric|metrics|method|"
    r"methods|function|functions|prop|props|option|options|flag|flags|hook|hooks|"
    r"type|types|interface|interfaces)\b|"
    r"\bscrub\w*\s+(stale\s+)?(the\s+)?(cache|caches|build|builds|artifact|artifacts|tmp|temp)\b|"
    r"\b(bit|subnet|net|affinity|signal)\s*mask(s|ed|ing)?\b|\bmask\s+(bits?|the\s+cursor)\b|"
    # CodeQL rule names and query ids, e.g. "Incomplete URL substring sanitization".
    r"\bincomplete[\s-]+(url[\s-]+substring|multi[\s-]?character|html[\s-]+attribute)"
    r"[\s-]+saniti[sz]ation\b|"
    # The skill named sanitize, as a proper noun: a subject prefix, the spec
    # file, a backticked name, or "the sanitize skill" (user ruling 2026-10-09).
    r"(?:^|\n)\s*saniti[sz]e:|`saniti[sz]e`|\bSPEC-SANITIZE\b|"
    r"\b(the\s+)?saniti[sz]e\s+(skill|spec|engine|command)\b",
    re.I,
)
PLACEHOLDER = {
    "poc", "alias", "project", "vault", "name", "out", "x", "y", "v", "id",
    "acme", "test", "example", "sample", "foo", "bar", "contoso", "client",
    "certs", "drafts", "shared", "common", "archive", "templates",
}
IDENTIFIER = (
    (re.compile(r"\b[A-Z]{1,4}\s*\((?:DE|DA|ITL|BA|PM|QA|SA|SO)\d+\)"),
     "a person's initials with a role code"),
    (re.compile(r"\b(?:prod|uat|dev|stg)[-_]?(?:bronze|silver|gold|raw|landing)\b", re.I),
     "an environment-prefixed catalog name"),
    (re.compile(r"(?:PROJECTS/)?[\w]+[-_](?:OKF|ENRICH|STAGING|PREV)\b"),
     "a project folder-naming convention"),
)


def aliases(cwd):
    """Subjects from the repo's own PROJECTS/ folders, so a new project needs no edit."""
    found = set()
    base = pathlib.Path(cwd) / "PROJECTS"
    if not base.is_dir():                       # a repo with no PROJECTS/ folder has no such subjects
        return found
    for child in base.iterdir():                # an unreadable folder raises: the guard reports it
        if not child.is_dir():
            continue
        low = child.name.lower()
        if not any(s in low for s in ("-okf", "-enrich", "-staging", "-prev")):
            continue
        head = re.split(r"[-_]", child.name, maxsplit=1)[0]
        if len(head) >= 2 and not head.isdigit() and head.lower() not in PLACEHOLDER:
            found.add(head)
    return found


def _is_git_commit(segment):
    """Whether this shell segment actually RUNS `git commit`.

    Keyed on the command being invoked, never on the string appearing somewhere in the
    line. `python3 - <<PY ... git commit -m "..." ... PY` runs python, not git, and a
    grep for the word `commit` runs grep. Matching those is the difference between a
    guard and an obstacle."""
    try:
        tokens = shlex.split(segment, posix=True)
    except ValueError:
        tokens = segment.split()
    while tokens and ("=" in tokens[0] and not tokens[0].startswith("-")):
        tokens = tokens[1:]                       # strip leading VAR=value assignments
    if not tokens:
        return False
    if pathlib.PurePath(tokens[0]).name != "git":
        return False
    for tok in tokens[1:]:
        if tok == "commit":
            return True
        if tok in ("-C", "--git-dir", "--work-tree", "-c"):
            continue
        if tok.startswith("-") or "/" in tok or "=" in tok:
            continue
        return False                              # some other subcommand
    return False


# A PR's title becomes the merge commit's message on the remote, where no commit hook ever sees it
# (2026-12-02), so `gh pr create|edit|merge` and the pulls API are read here too.
GH_PR_ACTIONS = ("create", "edit", "merge")
# gh pr create/edit: -t/--title, -b/--body, -F/--body-file. gh pr merge: -t/--subject, -b/--body, -F/--body-file.
GH_TEXT_LONG = ("--title", "--subject", "--body")
GH_TEXT_SHORT = ("-t", "-b")
GH_FILE_LONG = ("--body-file",)
GH_FILE_SHORT = ("-F",)
GH_VALUE_FLAGS = ("-R", "--repo", "--hostname")   # flags whose next token is their value, not a command word
# The pulls API's fields that become a PR title or a merge commit's message.
GH_API_FIELDS = ("title", "body", "commit_title", "commit_message")
GH_BODY_FILE_MAX = 256 * 1024
WRAPPERS = ("env", "command", "time", "exec", "nohup", "builtin")
OPERATORS = {";", "&&", "||", "|", "&", "|&", ";;", "(", ")"}


def _segments(command):
    """The command's simple commands as token lists, split on shell operators after quoting is
    resolved, so a `;` inside a quoted title is part of the title. None when it cannot be parsed."""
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
    """The tokens from the program name on: leading VAR=value assignments and wrappers such as
    `env`, `command` and `time` (with env's own assignments and flags) removed."""
    tokens = list(tokens)
    while tokens:
        if "=" in tokens[0] and not tokens[0].startswith("-"):
            tokens = tokens[1:]
        elif pathlib.PurePath(tokens[0]).name in WRAPPERS:
            tokens = tokens[1:]
            while tokens and (tokens[0].startswith("-") or ("=" in tokens[0])):
                tokens = tokens[1:]
        else:
            break
    return tokens


def _gh_kind(tokens):
    """('pr', rest) for `gh pr create|edit|merge`, ('api', rest) for `gh api`, else (None, [])."""
    words = _command_words(tokens)
    if not words or pathlib.PurePath(words[0]).name != "gh":
        return None, []
    rest, plain = words[1:], []
    i = 0
    while i < len(rest):                      # the command words, with gh's flags and their values skipped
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
    """Every value given to the flags, in all the forms gh's parser takes: `--x v`, `--x=v`, `-x v`, `-xv`."""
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


def gh_text(command, cwd=None):
    """(text, unverifiable) for every `gh pr` and pulls-API call in the command: the titles,
    subjects, bodies and body files it sends, and a reason for each body that cannot be read (a
    missing, unreadable or oversized file, or stdin with no heredoc to read)."""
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
                if value == "-":
                    docs = _heredocs(command)
                    if docs:
                        chunks += docs
                    else:
                        unverifiable.append("a PR body read from stdin with no heredoc in the command")
                    continue
                try:
                    p = pathlib.Path(value).expanduser()
                    p = p if p.is_absolute() else base / p
                    if not p.is_file():
                        unverifiable.append("a PR body file that does not exist yet (write it in an earlier call)")
                    elif p.stat().st_size > GH_BODY_FILE_MAX:
                        unverifiable.append(f"a PR body file over {GH_BODY_FILE_MAX} bytes")
                    else:
                        chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except (OSError, RuntimeError):
                    unverifiable.append("a PR body file that cannot be read")
        elif kind == "api" and any("pulls" in w for w in words):
            for value in _flag_values(words, ("--field", "--raw-field"), ("-f", "-F")):
                key, _, val = value.partition("=")
                if key in GH_API_FIELDS:
                    chunks.append(val)
    return "\n".join(c for c in chunks if c), unverifiable


def message_of(command, cwd=None):
    """Every message text the command sends: a `git commit`'s -m/--message values and heredoc
    body, and every `gh pr` or pulls-API title, subject and body. Empty when none is inline,
    which is the editor path and cannot be inspected here."""
    return "\n".join(t for t in (git_message(command), gh_text(command, cwd)[0]) if t)


def git_message(command):
    """The `git commit` message text, from -m/--message or a heredoc body; empty when the command
    runs no commit."""
    segments = [s for s in re.split(r"(?:\|\||&&|[;|])", command) if s.strip()]
    if not any(_is_git_commit(s) for s in segments):
        return ""
    chunks = []
    try:
        tokens = shlex.split(command, posix=True)
    except ValueError:
        tokens = []
    for i, tok in enumerate(tokens):
        # Glued form first: git reads every -mX as the message X, whatever X ends in.
        if tok.startswith("-m") and len(tok) > 2:
            chunks.append(tok[2:])
            continue
        # -m, --message, and a short-flag cluster ending in m such as -am or -qm.
        cluster = tok.startswith("-") and not tok.startswith("--") and len(tok) > 2 and tok.endswith("m")
        if (tok in ("-m", "--message") or cluster) and i + 1 < len(tokens):
            chunks.append(tokens[i + 1])
        elif tok.startswith("--message="):
            chunks.append(tok.split("=", 1)[1])
    # A heredoc body is not a shell token; take everything after the delimiter.
    here = re.search(r"<<-?\s*'?([A-Za-z_]\w*)'?\s*\n(.*?)\n\1", command, re.S)
    if here:
        chunks.append(here.group(2))
    return "\n".join(chunks)


def main():
    payload = json.load(sys.stdin)
    if not isinstance(payload, dict):
        raise ValueError("stdin is not a JSON object")
    if payload.get("tool_name") != "Bash":
        return 0
    command = (payload.get("tool_input") or {}).get("command", "")
    if not isinstance(command, str):
        raise ValueError("tool_input.command is not text")
    cwd = payload.get("cwd") if isinstance(payload.get("cwd"), str) else None
    unverifiable = gh_text(command, cwd)[1]
    if unverifiable:
        print("PR text refused: it cannot be checked before it becomes a merge commit's message: "
              + "; ".join(unverifiable) + ". Pass the title and body inline, or write the body file "
              "in an earlier call and pass its path.", file=sys.stderr)
        return 2
    text = message_of(command, cwd)
    if not text.strip():
        return 0
    shared = _load("reject_identifiers")
    if shared.detect is None:
        raise RuntimeError("the sanitize detectors did not load, so the term list and work-item rules "
                           "cannot be applied")
    hits = []
    why = "describes the sensitivity, not the change"
    for match in DISCLOSURE.finditer(text):
        hits.append((match.group(0), why, match.start()))
    # A harmless collocation exempts only the verb inside it, so a second
    # subject elsewhere in the same message still refuses.
    safe = [m.span() for m in HARMLESS_USE.finditer(text)]
    for match in DISCLOSURE_VERB.finditer(text):
        if not any(a <= match.start() < b for a, b in safe):
            hits.append((match.group(0), why, match.start()))
    for regex, why in IDENTIFIER:
        for match in regex.finditer(text):
            hits.append((match.group(0), why, match.start()))
    for match in shared.WORK_ITEM_RE.finditer(text):
        if not shared.synthetic(match.group(1)):
            hits.append((match.group(0), shared.WORK_ITEM_WHY, match.start()))
    # The station term list plus this repo's PROJECTS/ folders, matched exactly
    # as the write-time hook matches them.
    hits.extend(shared.alias_hits(text, shared.station_terms() | aliases(os.getcwd())))
    if not hits:
        return 0

    # Reason, line and length only. A refused message must not be quoted back, or
    # the refusal itself becomes the disclosure.
    detail = shared.describe(hits, text)
    print(
        "commit message refused:\n  " + "; ".join(detail[:8])
        + ("; ..." if len(detail) > 8 else "")
        + "\n\nA commit message is permanent, searchable and never scrubbed. One that "
        "names what was removed is a signpost: it gives the category, the files and the "
        "date window, and no later edit reaches it.\n"
        "Say what changed, not why it was sensitive. 'Generalize skill examples and paths "
        "for packaging' reads the same to a future maintainer and points at nothing. Keep "
        "the rationale in the private tracker.",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:                                  # an error of its own refuses the call
        fail_helper().block("reject_bad_commit_message.py", exc)
