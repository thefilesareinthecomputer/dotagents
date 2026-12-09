#!/usr/bin/env python3
"""Refuse a shell command that carries a file out of a temp root, for deny-bash-file-writes.sh.

Shell writes may land in /tmp, /private/tmp or macOS's /var/folders/<a>/<b>/T. Moving such content
to a path outside those roots is the same as writing that path from the shell, so it is refused for
cp, mv, install, rsync, ditto, ln (and gcp, gmv), tar or bsdtar extracting, unzip, cpio, pax, patch
and git apply. Planting a link in temp that points outside it is refused too, as is copying onto a
temp path that is a link, because the write goes through to the link's target.

The command is tokenized once with shell quoting, so a quoted ";" or "cp" stays data. A copier is
found anywhere in a segment, not only as its first word, so prefixes, `find -exec`, `xargs`,
`if ...; then` and subshells are covered; when the command starts nested code (`bash -c`, `eval`,
`$(...)`, backticks, `source`), the same check runs over its text with the quotes removed. The guard
hands this check the command with its data heredoc bodies already removed (a body fed to a program
that is not a shell), so every line it sees here is a command line or a body a shell reads.

Two words are not copiers where they stand. The subcommand of a git call in command position is
git's own word: `git mv` moves a tracked file inside its repository, so that one word is skipped
and the rest of the segment is still read (`git submodule foreach cp ...` is checked); `git apply`
is checked in the folder git acts on (`-C`). `install` after a package manager's name that leads
its segment (`pip install`, `uv tool install`) is that program's subcommand.

A source counts as temp when it resolves into a temp root or cannot be resolved: stdin (`-`,
/dev/stdin, /dev/fd/N, `<(...)`, a pipe), an operand fed by `find` or `xargs`, a folder reached
through an unresolved `cd`, a glob in a folder name, or a variable this check cannot read. A
variable is read only in the few forms where the command's own text says, without doubt, what it
holds (class Bindings); every other form leaves it unknown. A glob in the last part of a path is
expanded, and its folder is checked as well. A destination counts as outside unless its real path
is in a temp root and it is neither a symlink nor a hard link. A command that names one of the
commands and does not tokenize is read once more without its substitution bodies
(without_substitutions), and refused when that fails too.

Reads the hook payload on stdin. On a refusal it prints one line, `<reason id><TAB><detail>`, and
nothing otherwise; the reason ids are the keys of REASONS. Stdlib only, Python 3.9. Out of reach of
any text check: a program that writes files itself (a script run by an interpreter) and text
decoded at run time.
"""
from __future__ import annotations

import glob
import itertools
import json
import os
import re
import shlex
import sys

from _shell_dirs import PREFIXES, git_target

COPIERS = {"cp", "gcp", "mv", "gmv", "install", "rsync", "ditto", "ln"}
EXTRACTORS = {"tar", "gtar", "bsdtar", "unzip", "cpio", "pax"}
PATCHERS = {"patch"}
ALL = COPIERS | EXTRACTORS | PATCHERS | {"apply"}
# What each refusal means; the guard's contract (hooks/claude-code/manifest.json) carries the remedies.
REASONS = {
    "copy-from-temp": "a copy, move, link, extract or patch carries temp content to a path outside the temp folder",
    "copy-unknown-source": "the source of a copy, move, link, extract or patch cannot be read from the command",
    "link-out-of-temp": "a link planted in the temp folder points outside it",
    "copy-unreadable": "a command naming a copy, extract or patch tool cannot be tokenized or read",
}
# Programs whose `install` is their own subcommand, not install(1), as the words that come before
# `install`. Each runs itself, never the word after it, and counts only when it leads its segment.
INSTALL_OWNERS = {
    ("uv", "tool"), ("uv", "pip"), ("python", "-m", "pip"), ("claude", "plugin"),
    ("pip",), ("pip3",), ("pipx",), ("npm",), ("pnpm",), ("yarn",), ("bun",), ("brew",), ("cargo",), ("gem",),
    ("go",), ("apt",), ("apt-get",), ("dnf",), ("yum",), ("conda",), ("mamba",), ("poetry",), ("pdm",),
    ("make",), ("gmake",), ("cmake",), ("rustup",), ("deno",), ("composer",), ("bundle",), ("helm",),
    ("playwright",), ("pre-commit",),
}
# Options that take a value, per command, so the value is not read as a path operand.
VALUE_FLAGS = {
    "install": {"-m", "--mode", "-o", "--owner", "-g", "--group", "-B", "-S", "--suffix"},
    "rsync": {"-e", "--rsh", "-f", "--filter", "--exclude", "--include", "--exclude-from", "--include-from"},
    "unzip": {"-P", "-x"},
    "patch": {"-p", "-F", "-B", "-r", "-z", "-V"},
}
for _name in ("cp", "gcp", "mv", "gmv", "ln", "ditto"):
    VALUE_FLAGS[_name] = {"-S", "--suffix"}
TEMP = re.compile(r"^(/private)?/tmp(/|$)|^(/private)?/var/folders/[^/]+/[^/]+/T(/|$)")
UNRESOLVED = re.compile(r"[$`*?\[{]")
GLOB = re.compile(r"[*?\[]")
STDIN = re.compile(r"^(-|/dev/stdin|/dev/fd/\d+|<\(.*)$")
REDIRECT = re.compile(r"^\d*(>>?|<<?<?|<>|>&|&>>?)")
SHELLS = r"(?:bash|sh|zsh|dash|ksh|fish)"
# `source` and `.` run inline code only when they read a /dev or /proc path (stdin, a file
# descriptor) or a process substitution; a lone "." is usually an argument (the guard's INLINE rule).
NESTED = re.compile(
    r"(^|[^A-Za-z0-9_.-])(\S*/)?" + SHELLS + r"(\s+--?[A-Za-z-]+)*\s+-[A-Za-z]*c(\s|$)"
    r"|(^|[;&|(`\s])eval(\s|$)"
    r"|(^|[;&|(`\s])(source|\.)\s+[\"'$]*(/+(\./+)*(dev|proc)/|<\(|=\()"
    r"|\$\(|`|\$\{?SHELL\b")
NAME = r"[A-Za-z_][A-Za-z0-9_]*"
ASSIGN = re.compile(r"^(" + NAME + r")(\+?=)(.*)$", re.S)
VARREF = re.compile(r"\$(?:\{(" + NAME + r")\}|(" + NAME + r"))")
KEYWORDS = {"then", "do", "else", "{", "!", "if", "elif", "while", "until"}
RESETTERS = {"eval", "source", "."}   # a segment led by one can set any variable out of sight
ENV_NAMES = ("TMPDIR", "HOME")
MAX_TEXTS = 64                        # a word standing for more texts than this is not resolved
# Control flow and grouping. With any of these in a command, whether an assignment ran cannot be read
# off the text, so no variable the command sets is resolved. `for ... do ... done` is tracked instead.
COMPLEX = {"if", "then", "elif", "else", "fi", "while", "until", "case", "esac", "select", "function",
           "coproc", "{", "}"}
# A quote or backslash that touches a variable reference. shlex joins the two sides into one word, so
# `"$S"X` would read as `$SX` and `$"S"` as `$S`, which is not what the shell expands.
QUOTE_EDGE = re.compile(r"\$\{?" + NAME + r"(?:[\"']+|\\)[A-Za-z0-9_]|\$(?:[\"']+|\\)[A-Za-z_{]")
_NOT_PATH = r"\s$`(){}\\\"'&;|<>#!"
VALUE_OK = re.compile(r"^[^" + _NOT_PATH + r"*?\[\]-][^" + _NOT_PATH + r"*?\[\]]*$")   # one literal path, no flag
LOOP_WORD_OK = re.compile(r"^[^" + _NOT_PATH + r"-][^" + _NOT_PATH + r"]*$")           # the same, a glob allowed


class Bindings:
    """What a shell variable holds, in the few forms where the command's own text leaves no doubt.

    This is an allowlist: a name resolves only in one of these forms, and anything else leaves it
    unknown, which the caller treats as a source that cannot be read.

    - A plain variable: exactly one assignment in the whole command, `NAME=value` or `export
      NAME=value`, in a segment that holds only assignments, outside every loop, where the value is
      one literal path (no `$`, quote, glob, space or leading dash). The segment starts the command
      or follows `;` or a newline, so it always runs, or it follows `&&`, and then the name resolves
      only later in that same `&&` chain. A segment that ends in `|` or `&` runs in a subshell and
      binds nothing. The assignment comes before the use.
    - A loop variable: inside the body of `for NAME in words`, where every word is literal (a glob is
      allowed) and the name is assigned nowhere else. An empty word list binds nothing.
    - TMPDIR and HOME, from this process's environment, when the command never mentions setting them.

    A name is unknown when anything else could set or reshape it: a second assignment, `+=`, an
    assignment in front of a command or as an argument, `NAME[...]`, a bare mention of the name as a
    word (`read NAME`, `unset NAME`, `printf -v NAME`), a reference inside single quotes or behind a
    backslash, or a reference followed by `:`, `[` or `(` (zsh modifiers and subscripts). Nothing at
    all resolves when the command has control flow or grouping (COMPLEX, a subshell, a function), a
    heredoc, `eval`, `source` or `.`, an assignment to IFS, a quote that touches a reference
    (QUOTE_EDGE), or when the text is nested code read with its quotes removed.
    """

    def __init__(self, segs: list[tuple[str, list[str]]], command: str, nested: bool = False) -> None:
        self.plain: dict[str, tuple[str, int, int | None]] = {}       # name -> (value, segment, && chain or None)
        self.loops: dict[str, list[tuple[list[str], int, int]]] = {}  # name -> [(words, first body segment, last)]
        self.unknown: set[str] = set()
        self.chains: list[int] = []
        self.off = nested or "<<" in command or bool(QUOTE_EDGE.search(command))
        assigned: dict[str, int] = {}
        open_loops: list[tuple[str | None, list[str], int]] = []
        chain = 0
        for n, (sep, words) in enumerate(segs):
            # A pipeline binds tighter than `&&`, so `a && N=v && b | c && use` is one chain: `use`
            # runs only when the assignment did. `;`, `||` and `&` start a new one.
            chain += sep not in ("&&", "|")
            self.chains.append(chain)
            after = segs[n + 1][0] if n + 1 < len(segs) else ";"
            body = words[1:] if words[0] == "do" else words
            head = body[0] if body else ""
            if (head in COMPLEX or head.startswith("(") or any("()" in w for w in body[:2])
                    or os.path.basename(head) in RESETTERS):
                self.off = True
            if head == "for":
                if len(body) >= 3 and re.fullmatch(NAME, body[1]) and body[2] == "in":
                    open_loops.append((body[1], body[3:], n))
                else:                               # `for NAME` over "$@", or `for ((...))`
                    open_loops.append((None, [], n))
                    self.off = True
                continue
            if head == "done" and open_loops:
                self._close_loop(open_loops.pop(), n - 1)
                continue
            rest = body[1:] if head == "export" else body
            pure = bool(rest) and all(ASSIGN.match(w) for w in rest)
            for w in body:
                m = ASSIGN.match(w.lstrip("({"))
                if not m:
                    m = re.match(r"^(" + NAME + r")\[", w)
                    if m:
                        self.unknown.add(m.group(1))
                    continue
                name, op, value = m.groups()
                assigned[name] = assigned.get(name, 0) + 1
                if name == "IFS":
                    self.off = True
                if (pure and op == "=" and ASSIGN.match(w) and not open_loops and sep in (";", "&&")
                        and after in (";", "&&", "||") and VALUE_OK.match(value)):
                    self.plain[name] = (value, n, None if sep == ";" else chain)
                else:
                    self.unknown.add(name)
        while open_loops:                           # a loop with no `done` in the text runs to its end
            self._close_loop(open_loops.pop(), len(segs) - 1)
        self.unknown.update(name for name, count in assigned.items() if count != 1 or name in self.loops)
        known = set(self.plain) | set(self.loops) | set(ENV_NAMES)
        for _sep, words in segs:
            for i, w in enumerate(words):
                if w in known and not (i and words[i - 1] == "for"):
                    self.unknown.add(w)
        for name in known:
            ref = r"\$\{?" + name + r"(?![A-Za-z0-9_])"
            if re.search(r"'[^']*" + ref + r"[^']*'", command) or re.search(r"\\" + ref, command):
                self.unknown.add(name)

    def _close_loop(self, loop: tuple[str | None, list[str], int], last: int) -> None:
        name, words, start = loop
        if name is None:
            return
        if not words or not all(LOOP_WORD_OK.match(w) for w in words):
            self.unknown.add(name)
        self.loops.setdefault(name, []).append((words, start + 1, last))

    def _texts(self, name: str, n: int) -> list[str] | None:
        """The values a name holds at segment n, or None when that cannot be known there."""
        if self.off or name in self.unknown:
            return None
        if name in self.loops:
            for words, first, last in self.loops[name]:
                if first <= n <= last:
                    return words or None
            return None
        if name in self.plain:
            value, at, chain = self.plain[name]
            if at >= n or (chain is not None and self.chains[n] != chain):
                return None
            return [value]
        if name in ENV_NAMES and os.environ.get(name):
            return [os.environ[name]]
        return None

    def expand(self, word: str, n: int) -> list[str] | None:
        """Every text a word can stand for at segment n once its variables are replaced, or None when
        one of them is unknown. A word with no plain `$NAME` or `${NAME}` comes back as it is."""
        refs = list(VARREF.finditer(word))
        if not refs:
            return [word]
        if "$" in VARREF.sub("", word):
            return None
        options: list[list[str]] = []
        for m in refs:
            # zsh reads `$NAME:t`, `$NAME[1]` and `$NAME(...)` as a modifier, a subscript or a qualifier.
            if m.group(2) and word[m.end():m.end() + 1] in (":", "[", "("):
                return None
            texts = self._texts(m.group(1) or m.group(2), n)
            if not texts:
                return None
            options.append(texts)
        total = 1
        for opt in options:
            total *= len(opt)
        if total > MAX_TEXTS:
            return None
        out = []
        for combo in itertools.product(*options):
            parts, last = [], 0
            for m, text in zip(refs, combo):
                parts += [word[last:m.start()], text]
                last = m.end()
            out.append("".join(parts) + word[last:])
        return out or None


def resolve(path: str, here: str | None) -> str | None:
    """The real absolute path, or None when it cannot be known before the command runs."""
    if here is None or STDIN.match(path):
        return None
    path = os.path.expanduser(path)
    if UNRESOLVED.search(path) or path.startswith("~"):
        return None
    return os.path.realpath(os.path.join(here, path))


def real_paths(text: str, here: str | None) -> list[str] | None:
    """The real paths one literal source word names, or None when they cannot be known. A glob is
    read only in the last part of the path: its folder is returned with every match, so a pattern
    that matches nothing yet is judged by the folder its files will be in. A parenthesis is a zsh
    glob qualifier this check cannot expand."""
    if not GLOB.search(text):
        real = resolve(text, here)
        return None if real is None else [real]
    if here is None or STDIN.match(text):
        return None
    text = os.path.expanduser(text)
    if text.startswith("~") or re.search(r"[$`{()]", text):
        return None
    head, tail = os.path.split(text.rstrip("/"))
    if GLOB.search(head):
        return None
    folder = os.path.join(here, head)
    matches = glob.glob(os.path.join(glob.escape(folder), tail))
    return [os.path.realpath(folder)] + [os.path.realpath(m) for m in matches]


def is_temp(real: str | None) -> bool:
    return real is not None and bool(TEMP.match(real)) and "/tmp/claude-" not in real


def safe_dest(dest: str, here: str | None) -> bool:
    """A destination is safe only when it resolves into temp and is not itself a link."""
    real = resolve(dest, here)
    if not is_temp(real):
        return False
    literal = os.path.join(here or "", os.path.expanduser(dest))
    if os.path.islink(literal):
        return False
    return not (os.path.isfile(real) and os.stat(real).st_nlink > 1)


def dest_safe(dest: str, here: str | None, n: int, binds: Bindings) -> bool:
    """safe_dest for every text the destination word can stand for; unknown is not safe."""
    texts = binds.expand(dest, n)
    return bool(texts) and all(safe_dest(t, here) for t in texts)


def source_reals(src: str, here: str | None, n: int, binds: Bindings) -> list[str] | None:
    """Every real path a source word can name, or None when one cannot be known."""
    texts = binds.expand(src, n)
    if not texts:
        return None
    out: list[str] = []
    for text in texts:
        reals = real_paths(text, here)
        if not reals:
            return None
        out.extend(reals)
    return out


def segments(text: str):
    """Split a command into segments of words on ; | & && || and newlines, honoring quotes. Yields
    (separator, words), where the separator is the one before the segment: ";" (also the start and a
    newline), "&&", "||", "|" or "&"."""
    lex = shlex.shlex(text.replace("\n", " ; "), posix=True, punctuation_chars=";|")
    lex.whitespace_split = True
    lex.commenters = ""
    seg: list[str] = []
    before = ";"
    fresh = True                      # no word read since the last separator
    for word in lex:
        if word in ("&&", "&") or (word and set(word) <= set(";|")):
            if seg:
                yield before, seg
                seg = []
            # A run of separators (`|` then a newline, `&` then `;`) keeps its first operator, since
            # the newline or `;` after it only ends the line. An odd run (`;|`) reads as a pipe.
            sep = word if word in ("&&", "&", "|", "||") else ";" if set(word) <= {";"} else "|"
            if not (fresh and before != ";"):
                before = sep
            fresh = True
        else:
            seg.append(word)
            fresh = False
    if seg:
        yield before, seg


# A ${...} whose text cannot change how the shell pairs quotes or parentheses: outside double quotes,
# and inside them (where a single quote and a parenthesis are plain characters).
_BRACE = re.compile(r"[^${}`\\\"'()]*\}")
_BRACE_DQ = re.compile(r"[^${}`\\\"]*\}")
_CASE = re.compile(r"\b(?:case|esac)\b")
MAX_NESTING = 40


def _quote_end(text: str, i: int) -> int | None:
    """i is at a single quote or at the "$" of $'...'. The index of the closing quote, or None."""
    ansi = text[i] == "$"
    j = i + (2 if ansi else 1)
    while j < len(text) and text[j] != "'":
        j += 2 if ansi and text[j] == "\\" else 1         # only $'...' escapes a quote
    return j if j < len(text) else None


def _dollar_end(text: str, i: int, indq: bool, depth: int) -> int | None:
    """i is at a "$". The index of the last character of what it opens: the ")" of a $(...), the
    "}" of a plain ${...}, or i itself. None when where it ends cannot be told from the text."""
    opener = text[i + 1:i + 2]
    if opener == "(":
        return None if text[i + 2:i + 3] == "(" else _body_end(text, i + 2, depth + 1)
    if opener == "{":
        m = (_BRACE_DQ if indq else _BRACE).match(text, i + 2)
        return m.end() - 1 if m else None
    return i


def _body_end(text: str, i: int, depth: int = 0) -> int | None:
    """i is the first character of a $(...) body, where quoting starts afresh. The index of the ")"
    that closes it when the text alone settles where that is, else None.

    It is None when the body holds, outside its own quotes, a parenthesis that opens no "$(" (a
    subshell, arithmetic, a glob such as [(], an escaped one), a bracket, a backtick, a comment, a
    heredoc, the word case or esac, or a ${...} that is not plain: shells count parentheses
    differently in those (zsh and dash do not count the "(" in ${x%(}; bash 3.2 does), and a case
    pattern ends in a ")" that closes nothing. The guard's subst_end holds the same rule."""
    start, n = i, len(text)
    if depth > MAX_NESTING:
        return None
    while i < n:
        c = text[i]
        if c == ")":
            return None if _CASE.search(text, start, i) else i
        if c in "([`" or text.startswith("<<", i) or (c == "#" and (i == 0 or text[i - 1] in " \t\n;&|(")):
            return None
        end: int | None = i
        if c == "\\":
            end = None if text[i + 1:i + 2] in ("(", ")") else i + 1
        elif c == "'" or text.startswith("$'", i):
            end = _quote_end(text, i)
        elif c == "$":
            end = _dollar_end(text, i, False, depth)
        elif c == '"':
            end = i + 1
            while end is not None and end < n and text[end] != '"':
                if text[end] == "`":
                    end = None
                elif text[end] == "\\":
                    end += 2
                else:
                    end = _dollar_end(text, end, True, depth) if text[end] == "$" else end
                    end = None if end is None else end + 1
            if end is not None and end >= n:
                end = None
        if end is None:
            return None
        i = end + 1
    return None


def without_substitutions(text: str) -> str | None:
    """The command with the body of each $(...) and backtick substitution taken out, leaving `$()`
    or an empty backtick pair, or None when a quote does not close or where a body ends cannot be
    told from the text (_body_end).

    shlex reads one level of quoting, but a substitution starts its own: in "$(grep "a b" f)" the
    inner quotes do not end the outer string, so shlex pairs them wrongly and fails on a command
    the shell reads without trouble. With the bodies out, the rest tokenizes as the shell reads
    it. The bodies are not lost: refusal() reads the whole command again with its quotes removed
    whenever it holds a substitution."""
    out: list[str] = []
    i, n, dq = 0, len(text), False
    while i < n:
        c = text[i]
        end: int | None = i               # the last character of this piece
        kept = None                       # what stands for it, when not the piece itself
        if c == "\\":
            end = min(i + 1, n - 1)
        elif not dq and (c == "'" or text.startswith("$'", i)):
            end = _quote_end(text, i)
        elif c == '"':
            dq = not dq
        elif text.startswith("$(", i):
            end, kept = _body_end(text, i + 2), "$()"
        elif c == "`":
            end = i + 1
            while end < n and text[end] != "`":
                end += 2 if text[end] == "\\" else 1
            end, kept = (end if end < n else None), "``"
        if end is None:
            return None
        out.append(text[i:end + 1] if kept is None else kept)
        i = end + 1
    return None if dq else "".join(out)


def split_redirects(words: list[str]) -> tuple[list[str], list[str]]:
    """Drop redirections from a command's words; return the rest and any input-redirect sources."""
    rest, inputs, i = [], [], 0
    while i < len(words):
        w = words[i]
        m = REDIRECT.match(w)
        if m and not w.startswith("<("):
            target = w[m.end():] or (words[i + 1] if i + 1 < len(words) else "")
            if m.group(1).startswith("<"):
                inputs.append("-" if m.group(1) in ("<<", "<<<") else target)
            i += 1 if w[m.end():] else 2
            continue
        rest.append(w)
        i += 1
    return rest, inputs


def operands(name: str, args: list[str]) -> tuple[list[str], str | None]:
    """Sources and destination of a copier (-t / --target-directory aware)."""
    flags = VALUE_FLAGS.get(name, set())
    plain, target, i = [], None, 0
    while i < len(args):
        w = args[i]
        if w in ("-t", "--target-directory"):
            target = args[i + 1] if i + 1 < len(args) else None
            i += 2
            continue
        if w.startswith("--target-directory="):
            target = w.split("=", 1)[1]
        elif w in flags:
            i += 1
        elif w == "--":
            plain.extend(args[i + 1:])
            break
        elif not w.startswith("-") or STDIN.match(w):
            plain.append(w)
        i += 1
    if target is not None:
        return plain, target
    if len(plain) < 2:
        return plain, None
    return plain[:-1], plain[-1]


def extraction(name: str, args: list[str], inputs: list[str]) -> tuple[list[str], str]:
    """Archive or patch sources and the folder they land in ('.' when unnamed)."""
    dest, sources, i = ".", [], 0
    flags = VALUE_FLAGS.get(name, set())
    if name in ("tar", "gtar", "bsdtar"):
        mode = args[0] if args and not args[0].startswith("-") else ""
        if not (any(w in ("--extract", "--get") or re.match(r"^-[a-zA-Z]*x[a-zA-Z]*$", w) for w in args)
                or "x" in mode):
            return [], dest
    while i < len(args):
        w = args[i]
        if w in ("-C", "--directory", "-d") and i + 1 < len(args):
            dest = args[i + 1]
            i += 2
            continue
        if w.startswith("--directory="):
            dest = w.split("=", 1)[1]
        elif w in ("-f", "--file", "-i", "--input") and i + 1 < len(args):
            sources.append(args[i + 1])
            i += 2
            continue
        elif name in ("tar", "gtar", "bsdtar") and re.match(r"^-?[a-zA-Z]*f$", w) and i + 1 < len(args):
            sources.append(args[i + 1])
            i += 2
            continue
        elif w in flags:
            i += 1
        elif not w.startswith("-") and name in ("unzip", "patch", "apply") and not sources:
            sources.append(w)
        elif not w.startswith("-") and name in ("cpio", "pax"):
            dest = w
        i += 1
    return sources or inputs or ["-"], dest


def leads(words: list[str], at: int) -> bool:
    """True when words[at] is its segment's command: only keywords, prefixes (sudo, env, time ...)
    and assignments stand before it. `sudo -u git cp ...` and `find git -exec cp ...` do not qualify."""
    return all(w.lstrip("({") in KEYWORDS or w in PREFIXES or ASSIGN.match(w) for w in words[:at])


def owns_install(words: list[str], at: int) -> bool:
    """True when the `install` at words[at] is the subcommand of a package manager that leads the
    segment. `env -u go install ...` runs install(1): there `go` is an option's value."""
    before = [re.sub(r"^python[0-9.]*$", "python", os.path.basename(w)) for w in words[:at]]
    for owner in INSTALL_OWNERS:
        start = at - len(owner)
        if start >= 0 and tuple(before[start:]) == owner and leads(words, start):
            return True
    return False


def check_segment(words: list[str], here: str | None, n: int, binds: Bindings) -> tuple[str, str]:
    """(reason id, detail) for the first refused copier in one segment, or ("", "")."""
    words, inputs = split_redirects(words)
    fed = False
    i = 0
    while i < len(words):
        at, i = i, i + 1
        name = os.path.basename(words[at].lstrip("({!").rstrip(")}"))
        where = here
        if name in ("find", "xargs", "parallel"):
            fed = True
        if name == "git" and leads(words, at):
            folder, sub = git_target(words[at:], here if here is not None else os.sep)
            if at + sub >= len(words) or words[at + sub].rstrip(")") != "apply":
                i = at + sub + 1                 # git's own subcommand word; the words after it are still read
                continue
            name, i = "apply", at + sub + 1
            where = folder if here is not None else None
        elif name not in ALL or (name == "apply" and (at == 0 or os.path.basename(words[at - 1]) != "git")):
            continue
        elif name == "install" and owns_install(words, at):
            continue
        args = [a.rstrip(")") for a in words[i:]]
        if fed and args and args[-1] == "+":     # `find -exec cp {} dest +`: the "+" ends -exec, it is no operand
            args = args[:-1]
        if name in COPIERS:
            sources, dest = operands(name, args)
            if dest is None:
                continue
            if name == "ln" and dest_safe(dest, where, n, binds):
                for src in sources:
                    reals = source_reals(src, where, n, binds)
                    if reals is None or not all(is_temp(r) for r in reals):
                        return "link-out-of-temp", f"ln plants a link in the temp folder to '{src}', outside it"
                continue
        else:
            sources, dest = extraction(name, args, inputs)
            if not sources:
                continue
        if dest_safe(dest, where, n, binds):
            continue
        for src in sources:
            reals = None if fed else source_reals(src, where, n, binds)
            if reals is None:
                return "copy-unknown-source", f"{name} sends '{src}' to '{dest}', and where '{src}' comes from cannot be read"
            if any(is_temp(r) for r in reals):
                return "copy-from-temp", f"{name} carries '{src}' out of the temp folder to '{dest}'"
    return "", ""


def refusal_in(text: str, cwd: str, nested: bool) -> tuple[str, str]:
    segs = list(segments(text))
    binds = Bindings(segs, text, nested)
    here: str | None = cwd
    for n, (_sep, words) in enumerate(segs):
        head = os.path.basename(words[0].lstrip("({"))
        if head in ("cd", "pushd"):
            texts = binds.expand(words[1] if len(words) > 1 else "~", n)
            dest = os.path.expanduser(texts[0]) if texts and len(texts) == 1 else None
            here = None if here is None or dest is None or UNRESOLVED.search(dest) or dest.startswith("-") \
                else os.path.realpath(os.path.join(here, dest))
            continue
        reason = check_segment(words, here, n, binds)
        if reason[0]:
            return reason
    return "", ""


def refusal(command: str, cwd: str) -> tuple[str, str]:
    if not re.search(r"(^|[^A-Za-z0-9_-])(" + "|".join(sorted(ALL)) + r")([^A-Za-z0-9_-]|$)", command):
        return "", ""
    # The command as written, then (when it starts nested code) the same text with its quotes off.
    # A nested shell has its own variables and the quoting is gone, so nothing is resolved there.
    texts = [(command, False)]
    if NESTED.search(command):
        texts.append((re.sub(r"\\(.)", r"\1", command).replace('"', " ").replace("'", " ")
                      .replace("$(", " ; ").replace("`", " ; ").replace(")", " ; "), True))
    unreadable = ("copy-unreadable",
                  "a command naming a copy, extract or patch tool does not tokenize (an unclosed quote)")
    for text, nested in texts:
        try:
            reason = refusal_in(text, cwd, nested)
        except ValueError:
            # Quotes inside a substitution are the one thing shlex misreads in a command the shell
            # accepts, so the text as written is read once more without the substitution bodies. The
            # quotes-off pass that follows still reads those bodies, as it does for every command.
            bare = None if nested or len(texts) < 2 else without_substitutions(text)
            if bare is None or bare == text:
                return unreadable
            try:
                reason = refusal_in(bare, cwd, False)
            except ValueError:
                return unreadable
        if reason[0]:
            return reason
    return "", ""


def main() -> int:
    try:
        payload = json.loads(sys.stdin.read() or "{}")
        tool_input = payload.get("tool_input") or {}
        reason = refusal(str(tool_input.get("command") or ""), str(payload.get("cwd") or os.getcwd()))
    except Exception:  # noqa: BLE001 - a guard that cannot read its input refuses
        reason = ("copy-unreadable", "the copy check could not read the command")
    if reason[0]:
        print(reason[0] + "\t" + reason[1].replace("\t", " ").replace("\n", " "))
    return 0


if __name__ == "__main__":
    sys.exit(main())
