"""Shared helper for path guards, copied beside them and never wired: the paths a shell command
names, and one way to normalize a path. A guard matches what a call operates on, never prose.
Stdlib only, Python 3.9 or newer."""
from __future__ import annotations

import os
import re
import shlex

SPLIT = re.compile(r"""[\s'"`(){},;|&<>=:]+""")
# The word before a code string: `eval`, or a flag that ends in c or e, alone or last in a cluster
# (`-c`, `-lc`, `-ic`, `-e`, `-ne`, `-pe`). An exact-word list let `bash -lc '...'` through as prose.
CODE_FLAG = re.compile(r"eval$|-[A-Za-z0-9]*[ce]$")
# Programs whose first operand is pattern text, not a path: a regex for grep and rg, a script for sed.
REGEX_VERBS = {"grep", "egrep", "fgrep", "rg", "sed"}
REGEX_VALUE_FLAGS = {"-e", "--regexp", "--expression"}
REGEX_ARG_FLAGS = {"-f", "--file", "-m", "--max-count", "-A", "-B", "-C", "-g", "--glob", "--include", "--exclude", "--exclude-dir"}
# With one of these the pattern comes from a file or from the flag's own value, so no operand is it.
PATTERN_FILE_FLAGS = {"-f", "--file"}
PATTERN_IN_FLAG = ("--file=", "--regexp=", "--expression=")
# find's tests that take a pattern; one whose last part is wildcards only names no file.
FIND_PATTERN_FLAGS = {"-name", "-iname", "-path", "-ipath", "-wholename", "-iwholename", "-regex", "-iregex",
                      "-lname", "-ilname"}
FIND_ACTIONS = {"-exec", "-execdir", "-ok", "-okdir", "-delete", "-print0", "-fprint", "-fprint0", "-fprintf", "-fls", "xargs"}
SUBSTITUTION = ("$(", "`", "<(", ">(")   # in a word, a command the shell runs before the verb sees it
SEP = "\x00"            # stands in a word list for an unquoted `;`, `|`, `&&`, `||` or newline
# A here-document opener: `<<WORD`, `<<-WORD`, `<<'WORD'`; never `<<<`, a here-string.
HEREDOC = re.compile(r"(?<!<)<<(?!<)(-?)[ \t]*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\2")
SHELLS = {"bash", "sh", "zsh", "dash", "ksh", "csh", "tcsh", "fish", "eval", "source", ".", "xargs",
          "su", "sudo", "ssh", "watch"}
# A redirect and its target: `> f`, `>> f`, `2> f`, `&> f`; one reading for every guard (H6.1).
REDIRECT = re.compile(r"(?:^|[^0-9&<>])(?:[0-9]?>>?|&>>?)\s*(['\"]?)([^\s'\"<>|;&]+)\1")


def heredocs(command: str) -> tuple[str, list[str]]:
    """The command with each here-document body that a program reads as data cut out, and those
    bodies (hook standard H6.2). A body stays shell text when any word on its opening line is a
    shell or runs one (bash, sh, sudo, ssh, xargs and the like, before the `<<` or after a pipe),
    when its delimiter is unquoted and it holds `$(` or a backtick, which the shell runs while
    expanding it, or when its delimiter line never comes. One here-document per line is read."""
    lines, keep, data, i = command.split("\n"), [], [], 0
    while i < len(lines):
        line = lines[i]
        keep.append(line)
        i += 1
        m = HEREDOC.search(line)
        if not m:
            continue
        dash, quoted, delim = m.group(1) == "-", bool(m.group(2)), m.group(3)
        body = []
        while i < len(lines) and (lines[i].lstrip("\t") if dash else lines[i]) != delim:
            body.append(lines[i])
            i += 1
        text = "\n".join(body)
        ended = i < len(lines)
        words = re.split(r"[\s;&|()'\"]+", line[:m.start()] + " " + line[m.end():])
        if not ended or any(os.path.basename(w) in SHELLS for w in words) \
                or (not quoted and re.search(r"\$\(|`", text)):
            keep += body + lines[i:i + 1]
        else:
            data.append(text)
        i += 1                                  # the delimiter line
    return "\n".join(keep), data


def thin_glob(word: str) -> bool:
    """A glob-shaped word with no folder part whose name holds fewer than two letters outside its
    wildcards: `.*`, `.*?` or `[0-9.]*` in program text is a regex, while `.env*` still names
    something and `~/.claude/state/*` names a folder's files."""
    return "/" not in word and any(c in word for c in "*?[") \
        and sum(ch.isalpha() for ch in re.sub(r"\[[^\]]*\]", "", word)) < 2


def names_nothing(pattern: str) -> bool:
    """A find pattern whose last part is wildcards only (`.*`, `./.*`, `*`): it selects by shape and
    spells no file's name, while `.env*` and `.e*` do."""
    base = os.path.basename(pattern.rstrip("/"))
    return any(c in base for c in "*?[") and not any(ch.isalpha() for ch in re.sub(r"\[[^\]]*\]", "", base))


def mark_separators(command: str) -> str:
    """The command with each unquoted `;`, `|`, `&&`, `||` and newline replaced by SEP as a word of
    its own, so the command after one is read from its own first word (`cd x; grep 'a.*b' f` has two
    verbs). A separator inside quotes, after a backslash or inside `${...}` is text and stays, and
    so does the `|` of a `>|` redirect: marking one of those would start a command the shell never
    runs, and hide a real file behind it as that command's pattern."""
    out, quote, ansi, braces, i = [], "", False, 0, 0
    while i < len(command):
        c = command[i]
        if c == "\\" and (quote != "'" or ansi) and i + 1 < len(command):
            out.append(command[i:i + 2])
            i += 2
            continue
        if quote:
            if c == quote:
                quote, ansi = "", False
        elif c == "$" and command[i:i + 2] == "$'":
            quote, ansi = "'", True
            out.append("$'")
            i += 2
            continue
        elif c in "'\"":
            quote = c
        elif command.startswith("${", i):
            braces += 1
        elif c == "}" and braces:
            braces -= 1
        elif braces or (c == "|" and command[i - 1:i] == ">"):
            pass
        elif c in ";|\n" or command.startswith("&&", i):
            i += 2 if command.startswith(("&&", "||", "|&"), i) else 1
            out.append(f" {SEP} ")
            continue
        out.append(c)
        i += 1
    return "".join(out)


def norm(path: str, cwd: str) -> str:
    """~ and $HOME expanded, made absolute against cwd, . and .. collapsed lexically (a link is
    never followed, so a path reached through one inside a protected folder stays protected)."""
    home = os.path.expanduser("~")
    for var in ("${HOME}", "$HOME"):
        if path.startswith(var):
            path = home + path[len(var):]
    path = os.path.expanduser(path)
    if not os.path.isabs(path):
        path = os.path.join(cwd or "/", path)
    return os.path.normpath(path)


def shell_paths(command: str, _in_code: bool = False) -> list[str]:
    """Path-like words of a shell command. A quoted argument holding spaces is prose (a commit
    message) unless something runs it: it follows a code flag (CODE_FLAG), its command names a
    shell or a program that runs one (SHELLS), or it holds a substitution. Then it is code and
    is read the same way.
    Pattern text is skipped: the regex operand of grep and rg, the script operand of sed, a find
    pattern that names no file, and bare regex wildcards inside -c/-e code. So `grep -E '.*' file`
    and `sed 's/.*//' file` are not mistaken for a shell glob, while `cat .*` stays a path, and so
    does every file beside a pattern. Each command of a line is read from its own first word."""
    bodies: list[str] = []
    if not _in_code:
        command, bodies = heredocs(command)
        command = mark_separators(command)
    try:
        words = shlex.split(command, posix=True)
    except ValueError:              # an unbalanced quote: fall back to whitespace
        words = command.split()
    # a data body is read the way the whole command was before (quoted prose stays prose); only its
    # thin globs, regex text such as `.*?`, are dropped
    out: list[str] = [p for body in bodies for p in shell_paths(body) if not thin_glob(p)]
    prev = ""
    verb = ""
    need_pattern = False
    skip_next_as_pattern = False
    skip_next_flag_val = False
    operands_only = False               # after `--` every word is an operand, a leading `-` included
    # a find that acts on what it finds (or hands it to xargs) reads those files, so its patterns count
    find_acts = bool(FIND_ACTIONS.intersection(words))
    runs_shell = False                  # a word of this command is a shell or runs one
    for w in words:
        if not _in_code and w == SEP:
            verb = ""
            runs_shell = False
            need_pattern = False
            skip_next_as_pattern = False
            skip_next_flag_val = False
            operands_only = False
            prev = w
            continue
        if not _in_code:
            if not verb and not w.startswith("-") and "=" not in w:
                verb = os.path.basename(w) or "\x01"
                need_pattern = verb in REGEX_VERBS
            elif skip_next_as_pattern:
                skip_next_as_pattern = False
                if not any(mark in w for mark in SUBSTITUTION):   # the shell runs one of those
                    prev = w
                    continue
            elif skip_next_flag_val:
                skip_next_flag_val = False
            elif verb in REGEX_VERBS:
                # Only a word that is certainly the pattern is skipped. Wherever the pattern might
                # be elsewhere, nothing is skipped and every operand is read as a file.
                flag = w.startswith("-") and not operands_only
                cluster = flag and not w.startswith("--") and len(w) > 2      # `-ne`, `-nep`, `-nf`
                if w == "--" and not operands_only:
                    operands_only = True
                elif flag and (w in PATTERN_FILE_FLAGS or w.startswith(PATTERN_IN_FLAG)
                               or (cluster and (set("ef") & set(w[1:-1]) or w.endswith("f")))):
                    need_pattern = False        # a pattern file, or a pattern attached inside its cluster
                # `-e` alone, or last in a cluster (`-ne`): the next word is the pattern
                if flag and (w in REGEX_VALUE_FLAGS or (cluster and w.endswith("e") and need_pattern)):
                    skip_next_as_pattern = True
                    need_pattern = False
                    prev = w
                    continue
                if flag and w in REGEX_ARG_FLAGS:
                    skip_next_flag_val = True
                    prev = w
                    continue
                if need_pattern and not flag and w != "--":
                    need_pattern = False
                    if not any(mark in w for mark in SUBSTITUTION):   # the shell runs one of those
                        prev = w
                        continue
            elif verb == "find" and not find_acts and prev in FIND_PATTERN_FLAGS and names_nothing(w):
                prev = w
                continue
        if any(c.isspace() for c in w):
            if runs_shell or CODE_FLAG.match(prev) or any(mark in w for mark in SUBSTITUTION):
                out += shell_paths(w, _in_code=True)
        else:
            parts = [p for p in SPLIT.split(w) if p]
            if _in_code:
                parts = [p for p in parts if p not in (".*", ".*?")]
            out += parts
        runs_shell = runs_shell or os.path.basename(w) in SHELLS
        prev = w
    return out
