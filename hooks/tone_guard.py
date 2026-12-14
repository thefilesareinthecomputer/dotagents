#!/usr/bin/env python3
"""Purpose: keep machine-sounding text out of authored documents, in one plain message: a word
from reject-words.json is refused with what to write instead, and a chat-register phrase from
no-meta-commentary.patterns (narration, notes to the user, a document describing itself) gets one
line of advice while the write proceeds.
Radius: PreToolUse on Write, Edit, MultiEdit and NotebookEdit, doc files only (DOC_SUFFIXES); code
is never checked. It reads only the new text; it can refuse the write or add context.

Scope: doc files only (DOC_SUFFIXES); code is never checked. A word joined to
others by a hyphen or underscore is part of a name, slug or identifier and is
ignored. A word inside a fenced block, a code span or double quotes is being
named rather than used, and is ignored.

Only new occurrences count. The incoming text is compared with the text it
replaces (Edit old_string, or the current file for Write), so keeping or
removing an existing occurrence never fires.

A legitimate use gets through by resubmitting the identical write: the first
deny records a hash of the path and incoming text for the session, and the
matching retry is allowed once.

A file that is somebody else's text verbatim (a quoted source, a transcript)
is exempt as a whole when its YAML frontmatter `tags` holds one of the tags the
list's `exempt` entry names. The frontmatter is read from the file on disk
when one exists and from the incoming content only for a new file, so the tag
cannot arrive in the same write as the word; a tag anywhere else in the file
does not count.

List location: reject-words.json beside this script, or REJECT_WORDS_FILE. The phrase list is
no-meta-commentary.patterns beside it: one regular expression per line, # comments dropped, and the
pattern after a "# @tasks-ok" line stays silent for a file under a tasks/ folder (honest status
words belong there). A phrase inside a code span, a fenced block or double quotes is named, not
said, and is ignored; memory files, agent mail and the sites that quote the phrases are exempt.
Fail-closed: a garbage payload, a missing or unparseable list, a list with no
usable category, or an unwritable state dir refuses the write through
_fail.block, which names the hook. A file or folder that does not exist where
absence is normal (no earlier deny marker, no file yet at the target path) is
not an error.
"""
import hashlib
import importlib.util
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

DOC_SUFFIXES = (".md", ".mdx", ".markdown", ".txt", ".rst")
FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,}).*?^[ \t]*\1", re.MULTILINE | re.DOTALL)
CODE_SPAN = re.compile(r"`[^`\n]*`")
QUOTED = re.compile(r"[\"“][^\"”\n]*[\"”]")

# Sites that quote the words on purpose: the hooks and their tests, fixtures,
# and the slop catalog.
EXEMPT = ("/hooks/", "/tests/", "/fixtures/", "/skills/ai-slop-magic-eraser/")
# Also written in first person by design, so the phrase advice skips them.
FIRST_PERSON = ("/memory/", "/inbox/", "/processed/")
REPORT_NAME = re.compile(r"(REPORT|SUMMARY|FINDINGS)[^/]*\.md$|-(analysis|report|summary)\.md$")


def load_phrases(in_tasks):
    """The chat-register patterns, compiled; a missing or empty file raises."""
    lines = Path(__file__).resolve().with_name("no-meta-commentary.patterns").read_text().splitlines()
    out, skip = [], False
    for line in lines:
        if line.strip() == "# @tasks-ok":
            skip = in_tasks
            continue
        if not line.strip() or line.startswith("#"):
            continue
        if skip:
            skip = False
            continue
        out.append(line.replace("[[:space:]]", r"\s"))
    if not out:
        raise ValueError("no-meta-commentary.patterns holds no patterns, so nothing can be checked")
    return re.compile("|".join(f"(?:{x})" for x in out), re.IGNORECASE | re.MULTILINE)


def phrase_advice(path, new, old):
    """One line naming a chat-register phrase the write adds, or a new report-shaped file; None."""
    if any(p in path for p in FIRST_PERSON):
        return None
    name = Path(path).name
    found = load_phrases("/tasks/" in path).search(strip_named(new))
    if found and found.group(0).lower() not in strip_named(old).lower():
        return (f'"{found.group(0).strip()}" in {name} reads as chat rather than content. If it is about the '
                "work, addressed to the user, or narrating what just happened, say it in the reply instead; "
                "the file gets the instruction, the path, the criterion. Keep it only if it is part of the document.")
    if "/tasks/" not in path and not Path(path).exists() and REPORT_NAME.search(name):
        return (f"{name} looks like a session report. A finding usually belongs in the reply rather than in "
                "a new file; write the file only if the user asked for it.")
    return None


def list_path():
    env = os.environ.get("REJECT_WORDS_FILE")
    return Path(env) if env else Path(__file__).resolve().with_name("reject-words.json")


def read_list(path):
    """The list as a dict. A missing, unreadable, unparseable or non-object list raises."""
    data = json.loads(Path(path).read_text())
    if not isinstance(data, dict):
        raise ValueError(f"the word list {path} is not a JSON object")
    return data


def load_categories(path):
    """Return [(name, compiled pattern, spec dict)] for the list's categories that hold words."""
    data = read_list(path)
    cats = []
    for name, spec in data.items():
        if not isinstance(spec, dict) or not isinstance(spec.get("words"), list):
            continue
        words = [w for w in spec["words"] if isinstance(w, str) and w.strip()]
        if not words:
            continue
        alts = "|".join(
            r"\s+".join(map(re.escape, w.split()))
            for w in sorted(words, key=len, reverse=True)
        )
        pattern = re.compile(rf"(?<![\w-])({alts})(?![\w-])", re.IGNORECASE)
        cats.append((name, pattern, spec))
    return cats


def exempt_tags(path):
    """The exempt entry's tags list; () when the entry or its tags are absent. A malformed entry raises."""
    entry = read_list(path).get("exempt")
    if entry is None:
        return ()
    if not isinstance(entry, dict):
        raise ValueError("the word list's exempt entry is not an object")
    tags = entry.get("tags")
    if tags is None:
        return ()
    if not isinstance(tags, list):
        raise ValueError("the word list's exempt tags are not a list")
    return tuple(t.strip().lower() for t in tags if isinstance(t, str) and t.strip())


FRONTMATTER = re.compile("\\A\ufeff?---[ \\t]*\\r?\\n(.*?)\\r?\\n---[ \\t]*(?:\\r?\\n|\\Z)", re.DOTALL)


def frontmatter_tags(text):
    """Lowercased values of a frontmatter `tags` key: inline list, bare
    scalar, or block list. Plain YAML shapes only, no parser."""
    m = FRONTMATTER.match(text)
    if not m:
        return set()
    lines = m.group(1).splitlines()
    found = set()
    for i, line in enumerate(lines):
        km = re.match(r"^tags:[ \t]*(.*?)[ \t]*$", line)
        if not km:
            continue
        inline = km.group(1)
        if inline:
            found.update(re.findall(r"[^\s,\[\]\"']+", inline))
        else:
            for nxt in lines[i + 1:]:
                lm = re.match(r"^[ \t]+-[ \t]*(.+?)[ \t]*$", nxt)
                if not lm:
                    break
                found.add(lm.group(1).strip("\"'"))
        break
    return {t.lower() for t in found}


def is_exempt(tool_input, new, tags):
    """True when the file's frontmatter names an exempt tag. The tag is read
    from the file on disk whenever one exists, and from the incoming content
    only for a file being created, so a tag cannot be added to an authored
    document in the same write that adds a rejected word."""
    if not tags:
        return False
    p = Path(tool_input.get("file_path") or "")
    if p.is_file():                  # an unreadable file raises: the guard reports it
        with p.open(encoding="utf-8", errors="replace") as f:
            text = f.read(8192)
    else:
        text = new if "content" in tool_input else ""
    return bool(frontmatter_tags(text) & set(tags))


def strip_named(text):
    """Remove fenced blocks, code spans and double-quoted spans."""
    return QUOTED.sub("", CODE_SPAN.sub("", FENCE.sub("", text)))


def hits(text, cats):
    """Counter of (category, word) for every use outside named spans."""
    clean = strip_named(text)
    found = Counter()
    for name, pattern, _ in cats:
        for m in pattern.findall(clean):
            found[(name, " ".join(m.lower().split()))] += 1
    return found


def incoming_and_replaced(tool_input):
    """Return (new text, text it replaces) for the tool call."""
    ti = tool_input
    if "content" in ti:
        old = ""
        path = Path(ti.get("file_path") or "")
        if path.is_file():           # an unreadable file raises: the guard reports it
            old = path.read_text(errors="replace")
        return ti.get("content") or "", old
    if "edits" in ti:
        edits = ti.get("edits") or []
        return (
            "\n".join(e.get("new_string") or "" for e in edits),
            "\n".join(e.get("old_string") or "" for e in edits),
        )
    if "new_string" in ti:
        return ti.get("new_string") or "", ti.get("old_string") or ""
    return ti.get("new_source") or "", ""


def state_dir(session):
    """One directory per session; "." is excluded so no component is . or .."""
    sid = re.sub(r"[^A-Za-z0-9_-]", "", session or "") or "nosession"
    base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "reject-words" / sid


def seen_before(session, digest):
    """True if this exact write was already denied once; consumes the marker.
    unlink never follows a symlink, so a planted link only removes itself."""
    try:
        os.unlink(state_dir(session) / digest)
        return True
    except FileNotFoundError:
        return False                 # no earlier deny of this write; any other failure raises


def remember(session, digest):
    """Record the deny as an empty marker file. Never writes through a symlink.
    A state dir that cannot hold the marker raises, since the retry escape could not work."""
    d = state_dir(session)
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    if d.is_symlink() or not d.is_dir():
        raise OSError(f"the state folder {d} is a link or not a folder")
    try:
        fd = os.open(d / digest, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        os.close(fd)
    except FileExistsError:
        pass


def reason(added, cats, filename):
    """One steer block per category hit, in list order."""
    specs = {name: spec for name, _, spec in cats}
    blocks = []
    for name, _, _ in cats:
        words = sorted(w for (c, w) in added if c == name)
        if not words:
            continue
        spec = specs[name]
        quoted = ", ".join(f'"{w}"' for w in words)
        parts = [f"{quoted} [{name}]."]
        if spec.get("why"):
            parts.append(f"Why: {spec['why']}")
        if spec.get("instead"):
            parts.append(f"Instead: {spec['instead']}")
        if spec.get("ask"):
            parts.append(spec["ask"])
        blocks.append(" ".join(parts))
    return (
        f"Rejected words in {filename}. " + " | ".join(blocks)
        + " If a use is the legitimate exception, resubmit the same write unchanged."
    )


def main():
    try:
        return check(json.loads(sys.stdin.read()))
    except Exception as exc:                          # an error of its own refuses the write
        fail_helper().block("tone_guard.py", exc)


def fail_helper():
    """The shared failure helper, loaded from this folder; a hook that cannot load it still refuses."""
    try:
        spec = importlib.util.spec_from_file_location("_fail", Path(__file__).with_name("_fail.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except Exception as exc:
        print(f"blocked: tone_guard.py could not load _fail.py ({type(exc).__name__}), so it refuses "
              "this call rather than let it through unchecked. Next step: restore _fail.py beside the "
              "hook, or the user switches the hook off in the harness's hook settings until it is fixed.",
              file=sys.stderr)
        sys.exit(2)


def check(payload):
    if not isinstance(payload, dict):
        raise ValueError("stdin is not a JSON object")
    tool_input = payload.get("tool_input") or {}
    path = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
    if not path.lower().endswith(DOC_SUFFIXES) or any(p in path for p in EXEMPT):
        return 0
    cats = load_categories(list_path())
    if not cats:
        raise ValueError(f"the word list {list_path()} holds no category with words, so nothing can be checked")

    new, old = incoming_and_replaced(tool_input)
    if is_exempt(tool_input, new, exempt_tags(list_path())):
        return 0
    added = hits(new, cats) - hits(old, cats)
    if not added:
        advice = phrase_advice(path, new, old)
        if advice:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": advice}}))
        return 0

    session = payload.get("session_id") or ""
    digest = hashlib.sha256(f"{path}\0{new}".encode()).hexdigest()
    if seen_before(session, digest):
        return 0
    remember(session, digest)

    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason(added, cats, Path(path).name),
    }}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
