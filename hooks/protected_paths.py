#!/usr/bin/env python3
"""Purpose: keep agents away from what must not be touched or lost without the user: secret env
files, the station's private and state folders, the installed git hooks (which run the push
check), the folder claude-mem puts first on PATH, published copies another repo owns, the config
that changes every session (a question first), a destructive delete, work detached from the
session, and a skill brought in from outside this repo (a
skill installer, or a shell fetch of a skill marketplace site, as _intake.py names them).
Radius: PreToolUse on the file-read, file-write, search and shell tools, as hooks/_input.py names
them for the harness that sent the call (Read, Write, Edit, MultiEdit, NotebookEdit, Grep, Glob
and Bash in Claude Code; Bash and apply_patch in Codex). It reads the paths a call operates on
(the file a file tool names; a search's path and glob; the path arguments of a shell command) and,
in a shell command, the deletes it runs, the work it would detach and the installers and
marketplace sites it would reach, never prose: a commit
message that mentions a file or a delete is not a hit. It reads the scratch and temp folders'
real paths and a published folder's markers; it writes nothing.
It can deny a call or ask the user first; it changes nothing.

Every check that applies to a call runs, and a deny from one beats an ask from another.

Paths. Regex text in a here-document fed to a program is not a glob, nor is the pattern operand
of grep, rg or sed (after a shell keyword such as `do` or `then` too), a find pattern that names no
file or a search filter that selects by shape alone (`--include '*.*'`), and a redirect to a place
a write rule does not protect is not a write of the protected place. A name that `ls`, `du` or
`stat` only lists or sizes is not a read of an env file, unless the command could carry that name
on into a read (xargs, a read loop, a substitution, -exec). A file a plain command only reads or
copies out of a write-protected folder is not written, and a memory file is the main session's
own to write (a subagent or a seat is still asked). The path rules are data, in protected-paths.json beside this file, with `~` resolved to the
home folder at runtime. A station adds its own private paths in
~/.claude/private/guard-private-paths.txt (one "fragment<TAB>reason" per line; format in
guard-private-paths.example.txt), matched without regard to case against the same paths. The rules
match text, not the file system, so a path reached through a variable or a link is not caught: an
honest-case guard, not a sandbox. zsh glob qualifiers that run code (`.env(e:...:)`) are caught in
the spellings _paths.QUALIFIER knows, best effort: a text matcher cannot know every zsh spelling.
Shell text over _paths.MAX_TOKENIZED characters is scanned word by word, not parsed, so it is read
more widely, never less.

Published copies. A file write is refused when its physical target has an ancestor folder holding
a publisher's marker (`.sources`, `.published-copy`), sits in a `<name>-mirror` folder that is not
under `tests/` or `fixtures/`, or holds a fragment listed in published-copy-paths.txt beside this
file (format in published-copy-paths.example.txt). The copy's own instruction and marker files at
its root stay editable.

Deletes. A recursive rm of /, ~, ., .. or .git is denied. Any other recursive, glob, find, xargs,
`git clean -f`, `rsync --delete` or interpreter tree delete is asked in the main session and denied
for a subagent, whose rmdir is held to the same rule; inside this session's scratchpad or the temp
folders it passes. One named file passes.

Detached work. A lone `&` the command does not wait for, and `nohup`, `setsid`, `disown` or
`daemonize` as a program, are denied; the harness's own run_in_background is the tracked way.

A headless seat (AGENTS_APP_SEAT or BRAIN_SEAT set) and a subagent (`agent_id` in the payload)
cannot answer a question, so an ask becomes a deny there. An error of its own, a helper it cannot
load, or a config or station list it cannot read blocks the call with exit 2 (fail closed, through
_fail.block).
"""
from __future__ import annotations

import json
import os
import re
import shlex
import sys
from fnmatch import fnmatchcase
from pathlib import Path

NAME = "protected_paths.py"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
try:
    import _intake  # noqa: E402
    from _fail import block  # noqa: E402
    from _input import detect_harness, format_decision, parse_event  # noqa: E402
    from _paths import (CODE_WRITE, DETACHER_NAMED, LONE_AMP, MAX_TOKENIZED, REDIRECT, SPLIT, broad_filter, code_paths,  # noqa: E402
                        detacher, heredocs, listing_operands, norm, read_only_operands, run_paths, segments, shell_paths,
                        temp_variables_named, unquoted, verb_args, write_targets)
except Exception as exc:        # a guard that cannot load its helpers still refuses (H3.4)
    print(f"blocked: {NAME} could not load its helpers ({type(exc).__name__}), so it refuses this call rather than "
          "let it through unchecked. Next step: restore the hook folder with `bash sync-hooks.sh` from the repo, or the "
          "user switches the hook off in the harness's hook settings until it is fixed; never retry the call another way.",
          file=sys.stderr)
    sys.exit(2)

Verdict = tuple          # (decision, reason): decision is "deny" or "ask"


def home() -> str:
    return os.path.expanduser("~")


class Call:
    """One tool call as the checks read it. What several rules need from the command is read once."""

    def __init__(self, payload: dict):
        harness = detect_harness(payload=payload)
        # a payload no harness marks is read as the home harness's, so its tool names are still known
        self.ev = parse_event(payload, "claude-code" if harness == "unknown" else harness)
        self.payload = payload
        self.kind = self.ev.tool_class          # file-read, file-write, search, shell, or one no check reads
        self.command = self.ev.command if self.kind == "shell" else ""
        self.cwd = self.ev.cwd
        self.shape_only: set = set()            # search filters that select by shape alone and name no file
        self._memo: dict = {}

    def once(self, key: str, make):
        if key not in self._memo:
            self._memo[key] = make()
        return self._memo[key]

    def named(self) -> list[str]:
        """The paths the call names."""
        return self.once("named", self._named)

    def _named(self) -> list[str]:
        if self.kind in ("file-read", "file-write"):
            return list(self.ev.paths)
        if self.kind == "shell":
            return shell_paths(self.command)
        if self.kind == "search":
            ti = self.payload.get("tool_input") if isinstance(self.payload.get("tool_input"), dict) else {}
            p, pat, g = (ti.get(k) if isinstance(ti.get(k), str) else "" for k in ("path", "pattern", "glob"))
            pat = pat if self.ev.tool_name == "Glob" else ""      # Grep's pattern is a regex, not a path
            # a filter that selects by shape alone (`*.*`) names no file, so no rule on a file's name reads
            # it; one aimed at dotfiles or at a name still does, and every rule on a folder reads them all
            for x in (g, pat):
                if x and broad_filter(x):
                    self.shape_only.update((x, f"{p}/{x}"))
            return [x for x in (p, g, pat, f"{p}/{g}" if p and g else "", f"{p}/{pat}" if p and pat else "") if x]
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


def segments_match(pattern: str, path: str) -> bool:
    """A path pattern against a path, segment by segment: a `*` never crosses a `/`."""
    want, got = pattern.split("/"), path.split("/")
    return len(want) == len(got) and all(fnmatchcase(g, w) for g, w in zip(got, want))


def hit(rule: dict, raw: str, path: str, exempt: bool = True) -> bool:
    """Whether a path is one the rule protects. `exempt` is whether the rule's `except_path` holds
    for this caller."""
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
    if low != under and not low.startswith(under + "/"):
        return False
    return not (exempt and any(segments_match(norm(x, "/").casefold(), low) for x in rule.get("except_path", [])))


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


def shell_named(call: Call) -> list[str]:
    """The paths the shell text of a command names that it may write: every path, less the script a
    simple command runs (running a file is not writing it) and less what a plain command only reads
    or copies from (`cp ~/.claude/x /tmp/y` writes /tmp/y). One occurrence of each is taken out, so
    the same path named again as a target stays."""
    shell = call.once("heredocs", lambda: heredocs(call.command))[0]
    out = shell_paths(shell)
    for word in run_paths(call.command) + read_only_operands(shell):
        for part in (x for x in SPLIT.split(word) if x):
            if part in out:
                out.remove(part)
    return out


def written(rule: dict, call: Call) -> list[str]:
    """The paths of a shell command that a write rule judges. When the command's own text writes
    (the rule's `bash_writes`), the paths it may write count (shell_named). A here-document fed to a
    program is that program's data: when its code writes, the paths it names as whole literals
    count, and a path that only sits in the text it writes does not (H6.2)."""
    shell, bodies = call.once("heredocs", lambda: heredocs(call.command))
    out: list[str] = []
    if re.search(rule["bash_writes"], without_redirects_elsewhere(rule, shell, call.cwd)):
        out = list(call.once("shell_named", lambda: shell_named(call)))
    # code is not shell: only a write call counts, and it may write under a folder the command changed into
    return out + call.once("code_written", lambda: [
        p for body in bodies if CODE_WRITES.search(body)
        for p in code_paths(body) + [m.group(2) for m in CHANGED_INTO.finditer(shell)]])


def not_listed(call: Call) -> list[str]:
    """The named paths less each one `ls`, `du` or `stat` only lists or sizes; each listed
    occurrence drops one, so the same name read elsewhere in the command still counts."""
    out = list(call.named())
    for listed in listing_operands(call.command):
        if listed in out:
            out.remove(listed)
    return out


def path_rules(call: Call) -> list[Verdict]:
    """One verdict for each rule that a path of the call hits."""
    if not call.named():
        return []
    out: list[Verdict] = []
    shell = call.kind == "shell"
    # a rule's exception is the main session's: a memory file is its own to write, while a subagent
    # or a seat, which may be carrying text it just read, is still asked (and so refused)
    exempt = not (call.payload.get("agent_id") or os.environ.get("AGENTS_APP_SEAT") or os.environ.get("BRAIN_SEAT"))
    for rule in load_rules():
        kinds = rule.get("tools", "all")
        if kinds != "all" and call.kind not in kinds:
            continue
        if shell and rule.get("aimed"):
            # a deny for a write aimed at this exact place: the target the command names, nothing looser
            found = call.once("aimed", lambda: write_targets(call.command))
        elif shell and rule.get("bash_writes"):
            # a write named by its own flag (`-o`, a clone's destination, `git -C dir pull`) counts for
            # that target, so `grep -o` near a ~/.claude path is no write of it
            found = written(rule, call) + call.once("named_writes", lambda: named_write_targets(call.command))
        elif shell and "basename" in rule:
            found = call.once("not_listed", lambda: not_listed(call))
        elif "basename" in rule:
            found = [x for x in call.named() if x not in call.shape_only]
        else:
            found = call.named()
        for raw in found:
            if hit(rule, raw, norm(raw, call.cwd), exempt):
                out.append((rule["decision"], rule["reason"].replace("{path}", raw)))
                break
    return out


NAMED_WRITE = (
    re.compile(r"(?:^|\s)(?:-o|--output|--output-document|--out)(?:=|\s+)(['\"]?)([^\s'\";&|<>]+)\1"),
    re.compile(r"\bgit\s+(?:-C\s+\S+\s+)?clone\b[^|;&\n]*?\s(['\"]?)([^\s'\";&|<>-][^\s'\";&|<>]*)\1\s*(?:$|[;&|\n>])"),
    re.compile(r"\bgit\s+-C\s+(['\"]?)([^\s'\";&|<>]+)\1\s+(?:pull|checkout|restore|reset|apply|am|merge|stash|switch|worktree)\b"),
)


def named_write_targets(command: str) -> list[str]:
    """The targets of writes the command aims at one path: an `-o`/`--output` value, the last
    argument of `git clone`, and the folder `git -C` points a writing git subcommand at."""
    return [m.group(2) for rx in NAMED_WRITE for m in rx.finditer(command)]


# A publisher's own bookkeeping, left in the folder it refreshes: the claim that the folder's
# contents come from somewhere else.
COPY_MARKERS = (".sources", ".published-copy")
# Authored inside a published folder, at its root only: its instructions to the local agent and the
# publisher's own files. The same name one level down is published content.
COPY_ROOT_FILES = {"AGENTS.md", "CLAUDE.md", ".sources", ".published-copy"}
MIRROR_SUFFIX = "-mirror"           # a whole path segment `<name>-mirror` is a publication target
TEST_FOLDERS = {"tests", "fixtures"}    # a mirror-named folder under one of these is a test's own data
# Station fragments for a published folder whose publisher leaves no marker; never committed, and no
# environment variable moves it.
COPY_PATHS_FILE = HERE / "published-copy-paths.txt"


def station_copy_fragments() -> list[str]:
    """Path fragments from the station's list. A missing file means none, which is right on a
    machine that publishes nothing; any other failure to read it is the guard's own error."""
    try:
        lines = COPY_PATHS_FILE.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return []
    return [e.replace(os.sep, "/") for e in (line.strip() for line in lines) if e and not e.startswith("#")]


def marked_ancestor(path: Path) -> Path | None:
    """The nearest ancestor folder holding a publisher's marker. The target itself is not looked at:
    a marker file is not published by the tool that writes it."""
    for parent in path.parents:
        for marker in COPY_MARKERS:
            # os.stat, not Path.exists: since Python 3.14 exists() returns False on a permission error,
            # which would pass an unreadable ancestor in silence. Only "not there" is absent; any
            # other error is the guard's own and blocks the call.
            try:
                os.stat(parent / marker)
            except (FileNotFoundError, NotADirectoryError):
                continue
            return parent
    return None


def copy_reason(path: Path) -> str:
    """Why this physical path is a published copy, or "". Marked ancestors are read first, so a
    copy's own root files stay editable wherever the copy sits."""
    root = marked_ancestor(path)
    if root is not None:
        return "" if path.name in COPY_ROOT_FILES and path.parent == root else "in a folder that holds a publisher's marker"
    parts = path.parts
    for i, part in enumerate(parts[:-1]):
        if part.endswith(MIRROR_SUFFIX) and len(part) > len(MIRROR_SUFFIX) and not TEST_FOLDERS.intersection(parts[:i]):
            return "inside a publication target, which is refreshed whole from its source repo"
    posix = str(path).replace(os.sep, "/")
    if any(fragment in posix for fragment in station_copy_fragments()):
        return "a published copy on this station's list"
    return ""


def published_copy(call: Call) -> list[Verdict]:
    """A file write whose physical target is a published copy another repo owns."""
    if call.kind != "file-write":
        return []
    for raw in call.ev.paths:
        # both readings of a `..` after a link: collapsed as written, and resolved through the link
        as_written = os.path.join(call.cwd or "/", os.path.expanduser(raw))
        why = copy_reason(Path(os.path.realpath(norm(raw, call.cwd)))) or copy_reason(Path(os.path.realpath(as_written)))
        if why:
            return [("deny", f"Blocked: {raw} is a published copy ({why}). An edit here is erased by the next republish, "
                             "with no conflict to show it. Make the change in the repo that owns it and republish; a "
                             "difference meant to exist only in the copy goes in the publisher's transform list.")]
    return []


# Delete forms that are not rm, each read on one line of the unquoted view.
OTHER_DELETES = (
    re.compile(r"(^|[^\w-])find\s[^|&;]*\s-delete(\s|$)"),
    re.compile(r"(^|[^\w-])git\s([^|&;]*\s)?clean(\s[^|&;]*)?\s(-[a-zA-Z]*f|--force)"),
    re.compile(r"(^|[^\w-])rsync\s[^|&;]*--delete"),
)
# An interpreter one-liner that calls a tree-delete API. Code is quoted, so this reads the raw command.
INTERPRETER_NAMED = re.compile(r"\b(python[0-9.]*|node|perl|ruby|bun|deno|pwsh|powershell)\b")
TREE_DELETE = re.compile(r"\b(rmtree|removedirs|rm_rf|rm_r|remove_tree|rmSync|rmdirSync|rimraf|Remove-Item|rmdir)\b|\bfs\.rm\b")
RECURSIVE = re.compile(r"(^|\s)-[a-zA-Z]*[rR]|(^|\s)--recursive(\s|$)")
GLOB = re.compile(r"[*?]|\[[^]]*\]")
# rm fed by find -exec or xargs deletes a set of paths the command line does not show
DYNAMIC = re.compile(r"(xargs[^|&;]*\srm(\s|$))|(-exec(dir)?\s+(sudo\s+)?rm(\s|$))")
# the filesystem root, the home folder, the current or parent folder, or the git folder
CATASTROPHIC = re.compile(r"(^|\s)/(\s|$)|(^|\s)/\*|(^|\s)~/?(\s|$)|(^|\s)\$\{?HOME\}?/?(\s|$)|(^|\s)\.\.?/?(\s|$)|(^|\s)\.git([\s/]|$)")
TEMP_ROOT = re.compile(r"^((?:/private)?/tmp|(?:/private)?/var/folders/[A-Za-z0-9_+-]+/[A-Za-z0-9_+-]+/T)"
                       r"/(?!claude-)[A-Za-z0-9._-]+(?:/[A-Za-z0-9._/-]*)?$")
DENY_WIPE = ("Blocked: this is a recursive rm targeting a filesystem/home root, the current directory, or .git - an "
             "irreversible wipe with blast radius far beyond one file, and it bypasses /rewind entirely. This is never a "
             "safe agent action. Do NOT rephrase to evade it. If a specific directory genuinely must go, name it explicitly "
             "(not /, ~, $HOME, ., or .git) and hand the exact command to the user to run.")
DENY_SUBAGENT_DELETE = ("Blocked: a subagent may not delete folders or delete recursively, by glob, in bulk or through find, "
                        "git clean, rsync --delete or an interpreter outside the temp folders (/tmp, the per-user T/ folder) "
                        "and this session's scratchpad. Leave the files in place and list in your report what should be "
                        "deleted; the main session asks the user. Do NOT rephrase to evade this.")
ASK_DELETE = ("This deletes recursively, by glob, over a find/xargs set, or through find -delete, git clean, rsync --delete or "
              "an interpreter - destructive, and it bypasses /rewind checkpointing (a shell delete is not recoverable the way "
              "a Write/Edit is). Prefer the reversible path: mv the target into an __archive/ folder, or work in this "
              "session's scratchpad, where deletes pass. If it truly must be deleted, confirm the exact paths first - a "
              "glob, -r, or find/xargs can match more than intended.")


def climbs_to_a_root(args: str) -> bool:
    """A home- or root-anchored target that resolves through `..` to the home folder, an ancestor
    of it, or `/`: a wipe in disguise (`$HOME/../..`). A real subfolder reached through `..` is not
    one. Only absolute, `~` and `$HOME` targets are resolved; a relative one needs a folder the
    guard does not trust."""
    try:
        words = shlex.split(args)
    except ValueError:
        words = args.split()
    home_dir = home()
    for word in words:
        if word.startswith("-"):
            continue
        x = word.replace("${HOME}", home_dir).replace("$HOME", home_dir)
        if x == "~" or x.startswith("~/"):
            x = home_dir + x[1:]
        if not x.startswith("/"):
            continue
        n = os.path.normpath(x)
        if n == "/" or n == home_dir or home_dir.startswith(n + "/"):
            return True
    return False


def in_scratch(args: str, session_id: str) -> bool:
    """Whether every target is a literal path inside this session's scratchpad,
    /tmp/claude-<uid>/<slug>/<session id>/scratchpad/, or inside the temp folders outside the
    /tmp/claude-* tree, and stays there physically. Never the wider /tmp/claude-<uid> tree, whose
    sibling tasks/ folder links into the config folder, and never another session's folder. Closed
    on doubt: no session id, no target, a `..`, or a target that is or passes through a link out."""
    lane = re.compile(r"^(?:/private)?/tmp/claude-" + re.escape(str(os.getuid())) + r"/[A-Za-z0-9._-]+/"
                      + re.escape(session_id) + r"/scratchpad/[A-Za-z0-9._/-]+$")
    targets = [t for t in args.split() if not t.startswith("-")]
    if not targets or not session_id:
        return False
    for t in targets:
        if ".." in t.split("/"):
            return False
        if lane.match(t):
            root = os.path.realpath(t[: t.index("/scratchpad/") + len("/scratchpad")])
        elif TEMP_ROOT.match(t):
            root = os.path.realpath(TEMP_ROOT.match(t).group(1))
        else:
            return False
        if not os.path.realpath(t).startswith(root + "/") or os.path.islink(t.rstrip("/")):
            return False
    return True


def deletes(call: Call) -> list[Verdict]:
    """A destructive delete the user would not get back. A recursive rm of /, ~, ., .. or .git is
    denied. Any other recursive, glob, find, xargs, `git clean -f`, `rsync --delete` or interpreter
    tree delete is asked in the main session and denied for a subagent, whose `rmdir` is held to
    the same rule; inside this session's scratchpad or the temp folders it passes for both. One
    named file, no -r and no glob, passes: the guard is for the dangerous habit, not every rm.
    The rm is read where the shell would run it, so quoted text that mentions one is inert, while
    a quoted catastrophic target is as fatal as a bare one."""
    command = call.command.rstrip("\n")
    if not command:
        return []
    if re.search(r"rm.*\$", command, re.S):
        command = temp_variables_named(command)
    view = unquoted(command)
    rm_args, rmdir_args = verb_args(view, "rm"), verb_args(view, "rmdir")
    lines = view.split("\n")
    other = any(rx.search(line) for rx in OTHER_DELETES for line in lines)
    raw_lines = command.split("\n")
    other = other or (any(INTERPRETER_NAMED.search(line) for line in raw_lines)
                      and any(TREE_DELETE.search(line) for line in raw_lines))
    has_rm, has_rmdir = bool(rm_args.strip()), bool(rmdir_args.strip())
    if not (has_rm or has_rmdir or other):
        return []
    recursive, glob = bool(RECURSIVE.search(rm_args)), bool(GLOB.search(rm_args))
    dynamic = any(DYNAMIC.search(line) for line in lines)
    # the catastrophic targets are read with the quote characters peeled off, so quoting one hides nothing
    peeled = verb_args(command.replace('"', "").replace("'", ""), "rm")
    if recursive and (CATASTROPHIC.search(peeled) or climbs_to_a_root(peeled)):
        return [("deny", DENY_WIPE)]
    # the lane reads the unquoted view, where a quoted word has no content: a quote or a backslash in
    # the delete's own arguments keeps the call out of it, so a quoted path beside a temp path is read
    quoted = any(c in verb_args(command, "rm(?:dir)?") for c in "\"'\\")
    session_id = str(call.payload.get("session_id") or "")
    if session_id and not (dynamic or other or glob or quoted) and in_scratch(f"{rm_args} {rmdir_args}", session_id):
        return []
    destructive = recursive or glob or dynamic or other
    if call.payload.get("agent_id"):
        return [("deny", DENY_SUBAGENT_DELETE)] if destructive or has_rmdir else []
    return [("ask", ASK_DELETE)] if destructive else []


DENY_DETACH = ("Blocked: `{what}` detaches work from this session, so nothing would stop it or report it. Use the Bash "
               "tool's run_in_background instead.")


def detached(call: Call) -> list[Verdict]:
    """Work a shell command would detach from the session, where nothing stops or reports it: a lone
    `&` the command does not wait for, or `nohup`, `setsid`, `disown` or `daemonize` as a program,
    also inside the string a shell runs with -c. A job the command waits for, quoted text and a
    here-document fed to a program are not detached work, and a `run_in_background` call is the
    harness's own tracked task. An alias, a variable, `eval` or a script file that detaches is not
    seen: the honest case."""
    command = call.command
    if not command:
        return []
    if len(command) > MAX_TOKENIZED:        # scanned for a detacher, not parsed, to stay in the time budget
        named = DETACHER_NAMED.search(command)
        what = named.group(1) if named else "&" if LONE_AMP.search(command) else ""
    else:
        what = detacher(call.once("heredocs", lambda: heredocs(command))[0])
    return [("deny", DENY_DETACH.format(what=what))] if what else []


def skill_sources(call: Call) -> list[Verdict]:
    """A shell command that runs a skill installer or fetches a skill marketplace site (the names
    and the sites are in _intake.py). It reads the programs a command runs, here-document bodies
    left out, so a search, an echo or a commit message that only mentions one is not a hit. A
    command past the tokenizer's size limit is not read, to stay in the time budget."""
    command = call.command
    if not command or len(command) > MAX_TOKENIZED or not _intake.HINT.search(command):
        return []
    reason = _intake.shell_refusals(call.once("heredocs", lambda: heredocs(command))[0], segments)
    return [("deny", reason)] if reason else []


CHECKS = (path_rules, published_copy, deletes, detached, skill_sources)


def decide(call: Call) -> Verdict | None:
    """Every check runs on every call it reads; a deny from any of them beats an ask."""
    verdicts = [v for check in CHECKS for v in check(call)]
    return next((v for v in verdicts if v[0] == "deny"), verdicts[0] if verdicts else None)


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict):
            raise ValueError(f"the payload is a JSON {type(payload).__name__}, not an object")
        call = Call(payload)
        verdict = decide(call)
    except Exception as e:      # the guard's own error refuses the call; block() exits 2 and names the hook
        block(NAME, e)
    if verdict is None:
        return 0
    decision, reason = verdict
    seat = os.environ.get("AGENTS_APP_SEAT") or os.environ.get("BRAIN_SEAT")
    if decision == "ask" and seat:
        decision, reason = "deny", f"brain-gate: claude-folder: seat {seat} may not do this; a headless seat cannot answer the question it raises. {reason}"
    elif decision == "ask" and payload.get("agent_id"):
        decision, reason = "deny", (f"Blocked: this needs the user's answer, and a subagent cannot be asked. Stop and report it "
                                    f"to the session that started you, which can ask. {reason}")
    print(json.dumps(format_decision(call.ev.harness, decision, reason)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
