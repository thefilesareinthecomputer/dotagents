"""Purpose: parse command paths and normalize them for the station's path guards.
Radius: inspects supplied command and path text in memory. Never executes commands,
reads file contents or decides permissions. Copied beside the guards, never wired.
Stdlib only, Python 3.9 or newer."""
from __future__ import annotations

import os
import re
import shlex
from functools import lru_cache

# Shell text longer than this is scanned word by word, not tokenized: shlex reads one character at a
# time, and tokenizing 300 KB several ways took the hook past its time limit. A scan knows no quoting,
# so it reads more words as paths than a parse would, never fewer.
MAX_TOKENIZED = 32_000
SPLIT = re.compile(r"""[\s'"`(){},;|&<>=:]+""")
# The word before a code string: `eval`, or a flag that ends in c or e, alone or last in a cluster
# (`-c`, `-lc`, `-ic`, `-e`, `-ne`, `-pe`). An exact-word list let `bash -lc '...'` through as prose.
CODE_FLAG = re.compile(r"eval$|-[A-Za-z0-9]*[ce]$")
# Programs whose first operand is pattern text, not a path: a regex for grep and rg, a script for sed.
SEARCH_VERBS = {"grep", "egrep", "fgrep", "rg"}
REGEX_VERBS = SEARCH_VERBS | {"sed"}
# jq's first operand is its filter, where a dotted name is a JSON path. Its flags are its own:
# these take a name and a value, or a name and then a file that is read.
JQ_NAME_VALUE = {"--arg", "--argjson"}
JQ_NAME_FILE = {"--slurpfile", "--rawfile"}
REGEX_VALUE_FLAGS = {"-e", "--regexp", "--expression"}
REGEX_ARG_FLAGS = {"-f", "--file", "-m", "--max-count", "-A", "-B", "-C", "-g", "--glob", "--include", "--exclude", "--exclude-dir"}
# Flags whose value filters which files a search visits. One that selects by shape alone is skipped.
FILTER_FLAGS = {"-g", "--glob", "--include", "--exclude", "--exclude-dir"}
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
# Shell words that come before a command rather than being one: the program is the next word.
# `for`, `case` and `select` are not here: the words after them are a name and a list.
KEYWORDS = {"do", "then", "else", "elif", "if", "while", "until", "!", "time", "{"}
# Programs that report names and sizes and never print a file's contents.
LISTING_VERBS = {"ls", "du", "stat"}
# The only other programs a listing command may hold: none opens a file named by its input, and
# the shell's own closers. Anything else, by name or by path, keeps every listed name a read.
LISTING_PEERS = {"sort", "head", "tail", "wc", "uniq", "cut", "column", "echo", "true", "fi", "done", "}"}
# Text that defines, substitutes, saves or re-reads: never a listing command. `(` covers function
# definitions, subshells, substitutions and zsh glob qualifiers that run code.
NOT_A_LISTING = re.compile(r"[(`]|\bfunction\b|\balias\b|--files0-from|--exclude-from|(?:^|\s)-[A-Za-z]*X"
                           r"|\bsort\b[^|;&\n]*\s-(?:[A-Za-z]*o|-output)")     # `sort -oFILE` writes FILE
# A zsh glob qualifier that runs code, found anywhere a glob can stand in a word: at its start or
# after `=`, `(`, `{` or `,` (an array, `+=`, a subshell, a brace list), and followed by its end or
# by `)`, `}`, `,`, a redirect or a separator. A name or glob, then `(`, any flags, then `e` and its
# delimited body (`e:...:`, `e{...}`, `e[...]`, `e<...>`; never a parenthesis, and the body never
# spans one) or `+name`, then any flags and `)`. So `fix(core): ...` in a commit message is not one.
QUALIFIER = re.compile(
    r"(?:^|(?<=[=({,]))([^\s(){},=<>|;&]+)\("
    r"([^\s()]*?(?:e(?:\{[^()]*?\}|\[[^()]*?\]|<[^()]*?>|([^\w\s(){}\[\]<>])[^()]*?\3)|\+\w+)[^\s()]*)"
    r"\)(?=$|[)},<>|;&])")
HARMLESS_REDIRECT = re.compile(r"2>\s*/dev/null|2>&1")
# A redirect and its target: `> f`, `>> f`, `2> f`, `&> f`; one reading for every guard (H6.1).
REDIRECT = re.compile(r"(?:^|[^0-9&<>])(?:[0-9]?>>?|&>>?)\s*(['\"]?)([^\s'\"<>|;&]+)\1")


# Shell control tokens that end one simple command. Redirections (`2>&1`, `&>`) come out of the
# tokenizer as their own tokens and are not separators.
SEPARATORS = re.compile(r"&&|\|\||;|\||\n|(?<![&>])&(?![&>])")  # no \s* around it: that is quadratic on long whitespace
SEPARATOR_TOKENS = {";", ";;", ";&", ";;&", "&", "&&", "||", "|", "|&", "(", ")", "\n"}
# Write verbs, for write_targets: where each one's target sits among its arguments.
SEGMENT = re.compile(r"\|\||&&|[;|\n]")
LAST_ARG_VERBS = {"cp", "mv", "install", "ln", "rsync"}
INPLACE = {"sed", "perl", "gsed"}
CODE_WRITE = re.compile(r"\.write_(text|bytes)\(|(writeFile|appendFile)(Sync)?\s*\(|open\([^)]*,\s*(mode\s*=\s*)?\\?['\"][rbt]*[wax+]")
LITERAL = re.compile(r"""(['"])([^'"\s]+)\1""")
# What a here-document is fed to. A sink keeps the body as data; an interpreter runs it as code, and
# that code names a file by opening it or by handing a command to a shell. Any other program gets the
# whole body read.
DATA_SINKS = {"cat", "tee", "git", "gh"}
INTERPRETER = re.compile(r"(python[0-9.]*|node|deno|bun|ruby|perl|php)$")
# Code that starts a process: with one of these in a body, a literal holding a command line is read
# as that command. A backtick literal is itself a command in ruby, perl and php.
RUN_MARK = re.compile(r"os\.system|os\.popen|subprocess|shell\s*=\s*True|child_process|execSync|spawnSync"
                      r"|\bexec\s*\(|\bsystem\s*\(|\bpopen\b|shell_exec|passthru|%x[\[{(]")
BACKTICK_RUNS = {"ruby", "perl", "php"}
ASSIGNED = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")


def heredocs(command: str, openers: bool = False, every: bool = False) -> tuple[str, list]:
    """The command with each here-document body that a program reads as data cut out, and those
    bodies (hook standard H6.2). A body stays shell text when any word on its opening line is a
    shell or runs one (bash, sh, sudo, ssh, xargs and the like, before the `<<` or after a pipe),
    when its delimiter is unquoted and it holds `$(` or a backtick, which the shell runs while
    expanding it, or when its delimiter line never comes. One here-document per line is read.
    With `openers`, each body comes back as (its opening line, the body). With `every`, the list
    holds every here-document in opening order as (its opening line, the body, whether a program
    reads it as data, whether its delimiter line came); the text returned is the same either way."""
    lines, keep, data, found, i = command.split("\n"), [], [], [], 0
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
        # `.` runs a script only as the command word; as an argument it is the current folder
        runs = any(os.path.basename(w) in SHELLS for w in words if w != ".") \
            or re.search(r"(?:^|[;&|(])\s*\.\s", line)
        shell_text = not ended or runs or (not quoted and re.search(r"\$\(|`", text))
        if shell_text:
            keep += body + lines[i:i + 1]
        else:
            data.append((line, text))
        found.append((line, text, not shell_text, ended))
        i += 1                                  # the delimiter line
    if every:
        return "\n".join(keep), found
    return "\n".join(keep), (data if openers else [text for _, text in data])


def top_literals(code: str, quotes: str) -> list[tuple[str, str]]:
    """Each string literal of a piece of code as (its quote character, its text), outermost only: a
    quoted word inside the text another literal holds is that text's, not a value the code uses.
    A one-line literal ends at its line."""
    out, i, n = [], 0, len(code)
    while i < n:
        c = code[i]
        if c not in quotes:
            i += 1
        elif code.startswith(c * 3, i):
            end = code.find(c * 3, i + 3)
            end = n if end < 0 else end
            out.append((c, code[i + 3:end]))
            i = end + 3
        else:
            j = i + 1
            while j < n and code[j] != c and code[j] != "\n":
                j += 2 if code[j] == "\\" else 1
            out.append((c, code[i + 1:j]))
            i = j + 1
    return out


def body_paths(opener: str, body: str) -> list[str]:
    """The paths a here-document body names, by what it is fed to (H6.2): nothing for a data sink
    (`cat > notes.md <<EOF` writes text that may mention any file); for an interpreter, each
    outermost literal that holds no whitespace, so a path inside a sentence the code writes is text,
    and, when the code starts a process, each one-line literal that holds a command line; and every word for
    a program not known here. A body piped onward (`cat <<EOF | python3`) is the last program's."""
    head, _, tail = opener.partition("<<")
    piped = tail.rsplit("|", 1)[1] if "|" in tail else ""
    words = [w for w in words_of(piped if piped.strip() else SEGMENT.split(head)[-1]) if not ASSIGNED.match(w)]
    prog = os.path.basename(words[0]) if words else ""
    if prog in DATA_SINKS:
        return []
    if not INTERPRETER.match(prog):
        return [p for p in _shell_paths(body, nested=True) if not thin_glob(p)]
    runs = bool(RUN_MARK.search(body))
    out: list[str] = []
    for quote, text in top_literals(body, "'\"" if prog.startswith("python") else "'\"`"):
        if not any(ch.isspace() for ch in text):
            out.append(text)
        elif "\n" not in text and (runs or (quote == "`" and prog in BACKTICK_RUNS)):
            out += shell_paths(text, _in_code=True)     # one line: a command line, not a block of text
    return [p for p in out if p and not thin_glob(p)]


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


def broad_filter(glob: str) -> bool:
    """A search filter that selects by shape and is not aimed at dotfiles: `*.*`, `*`, `**/*.*`. It
    spells no file's name, so it names no env file, while `.*` selects dotfiles and `.env*` names one.
    A bracket class can spell a name a letter at a time (`[.][e][n][v]*`), so a glob with one is read."""
    return "[" not in glob and names_nothing(glob) and not os.path.basename(glob.rstrip("/")).startswith(".")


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


@lru_cache(maxsize=None)        # every rule reads the same paths of one call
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
    """Path-like words of a shell command; see _shell_paths. Read once for each text: one call's
    rules ask for the same command several times, and tokenizing a long one is the hook's main cost."""
    return list(_shell_paths(command, _in_code))


def _pattern_words(command: str) -> tuple[list[str], set[int]]:
    """Like shlex.split, remembering only whole single-quoted words by position.
    A literal backtick in a search regex is not command substitution. Mixed
    quoting, malformed input and substitutions elsewhere remain conservative.
    """
    lexer = shlex.shlex(command, posix=True)
    lexer.whitespace_split = True
    lexer.commenters = ""
    words: list[str] = []
    literals: set[int] = set()
    simple = True
    start = 0
    try:
        for word in lexer:
            end = lexer.instream.tell()
            raw = command[start:end].strip(lexer.whitespace)
            if raw == "'" + word + "'":
                literals.add(len(words))
            elif (any(m in raw for m in ("`", "(", "\\", "$'", "${", "$[", "<<", "#", ">|"))
                  or raw.endswith(">&") or re.search(r"(?<![&<>])&(?![&>])", raw)):
                # shlex can disagree with the shell about quotes and comments.
                # A background separator can also leave a stale search verb.
                simple = False
            words.append(word)
            start = end
    except ValueError:
        return command.split(), set()
    return words, literals if simple else set()


@lru_cache(maxsize=32)
def _shell_paths(command: str, _in_code: bool = False, *, nested: bool = False) -> tuple:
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
        command, bodies = heredocs(command, openers=True)
        if len(command) > MAX_TOKENIZED:
            return tuple([p for opener, body in bodies for p in body_paths(opener, body)]
                         + [w for w in SPLIT.split(command) if w])
        command = mark_separators(command)
    if (not nested and not _in_code and "<<" not in command and "'" in command
            and any(m in command for m in SUBSTITUTION)):
        words, literals = _pattern_words(command)
    else:
        literals = set()
        try:
            words = shlex.split(command, posix=True)
        except ValueError:
            words = command.split()
    out: list[str] = [p for opener, body in bodies for p in body_paths(opener, body)]
    prev = ""
    verb = ""
    need_pattern = False
    skip_next_as_pattern = False
    skip_next_flag_val = False
    filter_value_next = False           # the next word is the value of a FILTER_FLAGS flag
    operands_only = False               # after `--` every word is an operand, a leading `-` included
    jq_skip = 0                         # words still owed to a jq flag that takes a name and a value
    # a find that acts on what it finds (or hands it to xargs) reads those files, so its patterns count
    find_acts = bool(FIND_ACTIONS.intersection(words))
    runs_shell = False                  # a word of this command is a shell or runs one
    for index, w in enumerate(words):
        if not _in_code and w == SEP:
            verb = ""
            runs_shell = False
            need_pattern = False
            skip_next_as_pattern = False
            skip_next_flag_val = False
            filter_value_next = False
            operands_only = False
            jq_skip = 0
            prev = w
            continue
        if not _in_code:
            literal_search = index in literals and verb in SEARCH_VERBS
            if not verb and not w.startswith("-") and "=" not in w:
                verb = os.path.basename(w) or "\x01"
                if verb in KEYWORDS:        # `do grep ...`: the program is the next word
                    verb = ""
                    prev = w
                    continue
                need_pattern = verb in REGEX_VERBS or verb == "jq"
            elif verb == "jq":
                if jq_skip:
                    jq_skip -= 1
                    prev = w
                    continue
                if w in JQ_NAME_VALUE or w in JQ_NAME_FILE:
                    jq_skip = 2 if w in JQ_NAME_VALUE else 1
                    prev = w
                    continue
                if w in ("-f", "--from-file"):
                    need_pattern = False            # the filter comes from the file named next
                elif need_pattern and not w.startswith("-"):
                    need_pattern = False
                    if not any(mark in w for mark in SUBSTITUTION):   # the shell runs one of those
                        prev = w
                        continue
            elif skip_next_as_pattern:
                # Unless proven literal, substitution markers need the normal path scan.
                skip_next_as_pattern = False
                if literal_search or not any(mark in w for mark in SUBSTITUTION):
                    prev = w
                    continue
            elif skip_next_flag_val:
                skip_next_flag_val = False
                # a filter's value is still read, so `--include .env*` is a hit; one that selects by
                # shape alone (`--include '*.*'`) names no file
                if filter_value_next and broad_filter(w):
                    filter_value_next = False
                    prev = w
                    continue
                filter_value_next = False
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
                    filter_value_next = w in FILTER_FLAGS
                    prev = w
                    continue
                if flag and w.partition("=")[0] in FILTER_FLAGS and broad_filter(w.partition("=")[2]):
                    prev = w                    # the attached form, `--include=*.*`
                    continue
                if need_pattern and not flag and w != "--":
                    need_pattern = False
                    if literal_search or not any(mark in w for mark in SUBSTITUTION):
                        prev = w
                        continue
            elif verb == "find" and not find_acts and prev in FIND_PATTERN_FLAGS and names_nothing(w):
                prev = w
                continue
        qualified = list(QUALIFIER.finditer(w))
        if qualified:
            # a zsh glob qualifier that runs code on the files it matches (`name(e:...:)`, `(Ne{...})`,
            # `(+fn)`): the name or glob before it is a path, and only the qualifier body is code
            for q in qualified:
                out.append(q.group(1))
                out += shell_paths(q.group(2), _in_code=True)
        elif any(c in " \t\r\n" for c in w):
            # only the whitespace shlex splits on: a word held together by another space character
            # (a line separator, a no-break space) would come back whole and be re-read forever
            if runs_shell:
                # a shell runs it: read it as a whole shell command (its globs are globs, its grep
                # patterns are patterns), not as other code where `.*` is a regex
                # The outer shell may have expanded substitutions before this parse.
                out += _shell_paths(w, nested=True)
            elif CODE_FLAG.match(prev) or any(mark in w for mark in SUBSTITUTION):
                out += shell_paths(w, _in_code=True)
        else:
            parts = [p for p in SPLIT.split(w) if p]
            if _in_code:
                parts = [p for p in parts if p not in (".*", ".*?")]
            out += parts
        runs_shell = runs_shell or os.path.basename(w) in SHELLS
        prev = w
    return tuple(out)


def words_of(segment: str) -> list[str]:
    return list(_words_of(segment))


@lru_cache(maxsize=64)
def _words_of(segment: str) -> tuple:
    try:
        return tuple(shlex.split(segment))
    except ValueError:
        return tuple(segment.split())


@lru_cache(maxsize=8)
def _lexed(command: str):
    """The command's tokens with operators as tokens of their own, or None when its quoting cannot
    be parsed. Read once for each text."""
    lex = shlex.shlex(command, posix=True, punctuation_chars=";&|()<>\n")
    lex.whitespace_split = True
    lex.whitespace = lex.whitespace.replace("\n", "")
    try:
        return tuple(lex)
    except ValueError:
        return None


def segments(command: str) -> list[list[str]]:
    """The command's simple commands as word lists. The tokenizer keeps quoted text whole, so a
    `;`, `|` or `&` inside a commit message never splits a command; a newline still separates."""
    tokens = _lexed(command or "")
    if tokens is None:
        return [words_of(s) for s in SEPARATORS.split(command or "")]
    out: list[list[str]] = []
    current: list[str] = []
    for tok in tokens:
        # shlex merges a run of punctuation into one token (`;\n`, `&&\n`, `|(`), so any
        # all-punctuation token holding a separator character separates; redirects hold none.
        if tok in SEPARATOR_TOKENS or (not tok.strip(";&|()<>\n") and any(c in tok for c in ";|()\n")):
            if current:
                out.append(current)
            current = []
        else:
            current.append(tok)
    if current:
        out.append(current)
    return out


def listing_operands(command: str) -> list[str]:
    """The operands of `ls`, `du` and `stat` when the whole command only lists: those programs print
    names and sizes, never contents, so naming an env file to them is not reading it. An allowlist,
    not a list of dangers: every program of the command is one of LISTING_VERBS or LISTING_PEERS by
    its bare name (not a path, so no look-alike), nothing is defined, substituted or written to a
    file (NOT_A_LISTING, any `>` beyond HARMLESS_REDIRECT), and there is no here-document. Anything
    else returns [] and every name stays a read."""
    shell, bodies = heredocs(command)
    if bodies or len(shell) > MAX_TOKENIZED or NOT_A_LISTING.search(shell) or ">" in HARMLESS_REDIRECT.sub("", shell):
        return []
    out: list[str] = []
    for words in segments(shell):
        i = 0
        while i < len(words) and words[i] in KEYWORDS:
            i += 1
        if i >= len(words):
            continue
        verb = words[i]
        if verb in LISTING_PEERS:
            continue
        if verb not in LISTING_VERBS:
            return []
        out += [p for w in words[i + 1:] if not w.startswith("-") for p in SPLIT.split(w) if p]
    return out


# Programs that only read the files they are given, by bare name: none writes an operand.
# A pager is not one: `less -o FILE` writes a log. A flag that hands the files to another program
# (rg's --pre) takes the command out of the relaxation.
READ_VERBS = {"cat", "head", "tail", "wc", "diff", "cmp", "ls", "du", "stat", "file", "grep", "egrep",
              "fgrep", "rg", "jq", "echo", "printf", "shasum", "md5", "basename", "dirname", "realpath", "readlink"}
READER_RUNS = ("--pre",)
# `cp` reads every operand but the last, which it writes, when its flags are only these letters:
# none takes a value, and none links the copy to its source (`-l`, `-s`) so a later write lands in
# it. rsync is not here: `--log-file`, `--backup-dir` and its kin write a path given as a value.
COPY_VERBS = {"cp"}
COPY_PLAIN_FLAGS = set("rRpavfni")
# The other programs a command may hold for its read operands to be told apart: each writes only what
# it is given by name, and none runs text or acts on names read from its input.
PLAIN_PEERS = {"tee", "cd", "mkdir", "touch", "true", "fi", "done", "}"}
# Text a word list cannot be trusted on: an escape, `$'...'`, a substitution or a here-document.
UNKNOWN_TARGET = re.compile(r"[$*?\[]|(?:^|/)\.\.(?:/|$)")     # a variable, a glob or a climb in a write's target
NOT_PLAIN = re.compile(r"\\|\$'|\$\(|`|<\(|>\(|<<")


def read_only_operands(command: str) -> list[str]:
    """The operands a command only reads, so naming them is no write of them: every operand of a
    program that only reads (READ_VERBS), and each source of a `cp` with plain flags. An allowlist,
    as listing_operands is: it answers only when the text is plain (NOT_PLAIN) and every program of
    the command is a reader, a copier or one of PLAIN_PEERS by its bare name, so nothing redefines a
    reader, runs text, or acts on names another program printed. A redirect's target is never one of
    them. Anything else returns [] and every path the command names stays a possible write."""
    if len(command) > MAX_TOKENIZED or NOT_PLAIN.search(command):
        return []
    if _lexed(command) is None:         # an unbalanced quote: no word list to trust
        return []
    out: list[str] = []
    for words in segments(command):
        i = 0
        while i < len(words) and words[i] in KEYWORDS:
            i += 1
        if i >= len(words):
            continue
        verb, operands, flags, redirected = words[i], [], [], False
        if verb not in READ_VERBS and verb not in COPY_VERBS and verb not in PLAIN_PEERS:
            return []
        for w in words[i + 1:]:
            if not w.strip("<>&") and w:            # a redirect operator: the next word is its target
                redirected = True
            elif redirected:
                redirected = False
                if UNKNOWN_TARGET.search(w):        # a target only the shell can name: nothing is told apart
                    return []
            elif w.startswith("-"):
                flags.append(w)
            else:
                operands.append(w)
        if verb in READ_VERBS:
            if any(f.startswith(READER_RUNS) for f in flags):
                return []
            out += operands
        elif verb in COPY_VERBS and len(operands) > 1 and not UNKNOWN_TARGET.search(operands[-1]) and all(
                not f.startswith("--") and set(f[1:]) <= COPY_PLAIN_FLAGS for f in flags):
            out += operands[:-1]
    return out


def code_paths(code: str) -> list[str]:
    """The paths inline code names: each quoted literal that holds no whitespace. A path inside a
    sentence the code writes into a file is text, not a target (hook standard H6.2)."""
    return [m.group(2) for m in LITERAL.finditer(code)]


def write_targets(command: str) -> list[str]:
    """The paths a shell command aims a write at: a redirect's target, tee's files, a sed -i or
    perl -i file, the destination of cp, mv, install, ln and rsync, dd's of=, and the paths inline
    code names when that code writes. A here-document body fed to a program is that program's data
    (H6.2): no redirect or verb is read in it, and code in it that writes counts the paths that
    code names as whole literals, not every path in its text."""
    command, bodies = heredocs(command)
    out = [m.group(2) for m in REDIRECT.finditer(command)]
    if len(command) > MAX_TOKENIZED:        # too long to read verb by verb: every word may be a target
        return out + [w for w in SPLIT.split(command) if w] + [p for b in bodies if CODE_WRITE.search(b) for p in code_paths(b)]
    for seg in SEGMENT.split(command):
        words = words_of(seg)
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
            out += code_paths(body)
    return out


# A script an interpreter runs: the interpreter starts a simple command (the start of the text, or
# after an unescaped `&&`, `;`, `|` or newline, past any VAR=value words), and the script is its
# first argument, a plain path. Read from the raw text on purpose: a word list can be fooled by an
# escaped operator or `$'...'` quoting into taking a copy's destination for a command.
RUN_SCRIPT = re.compile(
    r"(?:^|(?<!\\)(?:&&|;|\||\n))[ \t]*(?:[A-Za-z_][A-Za-z0-9_]*=[^\s'\"`$;&|]*[ \t]+)*"
    r"(?:python[0-9.]*|bash|sh|zsh|node|ruby|perl)[ \t]+(?:-[A-Za-z][ \t]+)*?([~/.A-Za-z0-9_][A-Za-z0-9_~./@+-]*)(?=[ \t\n]|$)")


def run_paths(command: str) -> list[str]:
    """The script each interpreter command runs. Running a file is not writing it. Only this one
    plain form counts; a path that is itself the command word, or anything quoted, is left in."""
    return [m.group(1) for m in RUN_SCRIPT.finditer(heredocs(command)[0]) if not CODE_FLAG.match(m.group(1))]


# ---- what a shell command deletes, and what it leaves running ----------------------------------

def unquoted(command: str) -> str:
    """The command with quoted text and escaped characters cut out: only what the shell reads as
    words of its own. A delete that is only quoted text shows no delete here, and a quoted target
    shows no content, so a reader of this view asks about it and never passes it unread."""
    out, i, n, state = [], 0, len(command), 0          # state: 0 bare, 1 single-quoted, 2 double-quoted
    while i < n:
        c = command[i]
        if c == "\\" and state != 1:
            i += 2
            continue
        if state == 0:
            if c == "'":
                state = 1
            elif c == '"':
                state = 2
            else:
                out.append(c)
        elif (state == 1 and c == "'") or (state == 2 and c == '"'):
            state = 0
        i += 1
    return "".join(out)


# Where a program word may stand: the start, after a separator, after a wrapper that runs it, or
# after find's -exec. So `rm-stuff`, `alarm` and `run rm-foo` are not `rm`.
_RUNS = r"(?:^|[|&;(){}\n`]|\b(?:sudo|command|env|xargs|time|nice)\b|-exec(?:dir)?\b)[ \t]*(?:/(?:usr/)?bin/)?"


def verb_args(text: str, verb: str) -> str:
    """The argument text of every run of `verb` (a regex: `rm`, `rmdir`) in the text, each up to the
    next separator, joined by spaces: the flags and targets of other commands in a chain stay out."""
    return " ".join(m.group(1) for m in re.finditer(_RUNS + verb + r"\b([^|&;()\n]*)", text))


_TEMP = r"(?:/private)?(?:/tmp|/var/folders/[A-Za-z0-9_+-]+/[A-Za-z0-9_+-]+/T)/(?!claude-)[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)*"
# mktemp -d alone, with -t NAME, or with a template that is itself a literal temp path
_MKTEMP = r"\$\(mktemp -d(?: -t [A-Za-z0-9._-]+| " + _TEMP + r")?\)"
_TEMP_SET = re.compile(r"(?:^|(?<=[;\n]))[ \t]*([A-Za-z_][A-Za-z0-9_]*)=(\"?)(" + _MKTEMP + r"|" + _TEMP + r")\2(?=[ \t]*(?:;|&&|\n|$))")
# eval or source anywhere, or `.` as a command word: either can set a variable out of sight
_SETS_UNSEEN = re.compile(r"\b(?:eval|source)\b|(?:^|[;&|(){}\n]|\b(?:then|do|else|elif))[ \t]*\.[ \t]")


def temp_variables_named(command: str) -> str:
    """The command with each variable that names temp scratch written out as that folder. A variable
    counts when this same command sets it exactly once, from `mktemp -d` or to a literal path inside
    the temp folders, as a statement of its own: at the start or after `;` or a newline, and followed
    by `;`, `&&`, a newline or the end. A prefix on another command (`d=/tmp/x true`), one behind
    `&&`, `||`, `then` or `(`, and one in a pipeline do not count. A name the hook's own environment
    holds (HOME, PWD, TMPDIR) never counts, and a command holding eval, source or the `.` command is
    left alone. Only the bare variable is replaced, quoted or not, with nothing appended: one set
    twice, set by read or a loop, or used with a suffix, a glob or `..` stays a variable."""
    if _SETS_UNSEEN.search(command):
        return command
    for name, _, value in {m.groups() for m in _TEMP_SET.finditer(command)}:
        if name in os.environ:
            continue
        if len(re.findall(r"(?<![A-Za-z0-9_])" + name + r"\+?=", command)) != 1:
            continue
        # set some other way: the loop variable of for or select, printf -v, or named as a bare word
        # (not `$name`, not part of a path) by read, declare, local, typeset, export, unset and the like
        word = r"(?<![${/A-Za-z0-9_.-])" + name + r"(?![A-Za-z0-9_/.-])"
        if re.search(r"\b(?:for|select)[ \t]+" + name + r"\b|\bprintf[ \t]+-v[ \t]+" + name + r"\b"
                     r"|\b(?:read|getopts|declare|local|typeset|unset|export|mapfile|readarray)\b[^;|&\n]*" + word, command):
            continue
        literal = value if value.startswith("/") else "/tmp/guard-rm-mktemp-" + name
        bare = (r"(?:\"\$\{" + name + r"\}\"|\"\$" + name + r"\"|\$\{" + name + r"\}|\$" + name
                + r"(?![A-Za-z0-9_]))(?![A-Za-z0-9_/.*?\[\"\x27$~-])")
        command = re.sub(bare, lambda _m: literal, command)
    return command


DETACHERS = {"nohup", "setsid", "disown", "daemonize"}
DETACHER_NAMED = re.compile(r"\b(nohup|setsid|disown|daemonize)\b")
INNER_SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
LONE_AMP = re.compile(r"(^|[^&|<>0-9])&($|[^&>])")      # `<&0` and `<&-` copy or close an input
OWN_PID = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)=\$!$")


def shell_tokens(command: str) -> list[str]:
    """The command's tokens, operators as tokens of their own; raises ValueError on quoting shlex
    cannot parse."""
    tokens = _lexed(command)
    if tokens is None:
        raise ValueError("the command's quoting cannot be parsed")
    return list(tokens)


def waited_for(toks: list[str], lone: list[int]) -> bool:
    """Whether the command itself waits for every job it put in the background. It does when each
    lone `&` sits outside any parentheses (a job started inside a subshell or a `$(...)` is not this
    shell's to wait for), no backtick is used, and a `wait` follows the last `&` as a command of its
    own at the top level. The wait is bare, or, when the command started one job only, names that
    job's own PID (`$!`, or the variable assigned `$!` right after the `&` and not set again), and
    that job is no pipeline; `wait -n`, another variable and a PID among several jobs wait for less.
    At the top level means: after `;`, `&` or a newline, never behind `&&`, `||` or a pipe, and with
    no exit, exec or return before it. Such a command detaches nothing: it ends when its jobs do."""
    if any("`" in t for t in toks):
        return False
    depth, amp_depths, wait_ok = 0, [], False
    punct = [not t.strip(";&|()<>\n") for t in toks]
    named = OWN_PID.match(toks[lone[0] + 1]) if lone[0] + 1 < len(toks) else None
    own = [["$!"]] + ([["$" + named.group(1)], ["${" + named.group(1) + "}"]] if named else [])
    s = lone[0] - 1                     # the one job: a pipeline's earlier stages outlive `wait PID` in zsh
    while s >= 0 and not (punct[s] and (set(toks[s]) & set(";\n") or toks[s] in ("&&", "||", "&"))):
        if punct[s] and "|" in toks[s]:
            own = []
        s -= 1
    for j, t in enumerate(toks):
        if punct[j]:
            for k, ch in enumerate(t):
                if ch == "(":
                    depth += 1
                elif ch == ")":
                    depth -= 1
                elif ch == "&" and j in lone and LONE_AMP.search(t[max(0, k - 1):k + 2] if len(t) > 1 else t):
                    amp_depths.append(depth)
            continue
        if j > lone[-1]:
            if t in ("exit", "exec", "return") and not wait_ok:
                return False
            starts = punct[j - 1] and set(toks[j - 1]) <= set(";&\n") and "&&" not in toks[j - 1]
            if t == "wait" and starts and depth == 0:
                k = j + 1
                while k < len(toks) and not punct[k]:
                    k += 1
                args = toks[j + 1:k]
                if args and args[-1].isdigit() and k < len(toks) and toks[k][:1] in "<>":
                    args.pop()                  # the descriptor of a redirect (`2>/dev/null`)
                again = named and any(toks[x].startswith(named.group(1) + "=") for x in range(lone[0] + 2, j))
                if not args or (len(lone) == 1 and args in own and not (again and args != ["$!"])):
                    wait_ok = True
    return wait_ok and bool(amp_depths) and all(d == 0 for d in amp_depths)


def detacher(text: str, depth: int = 0) -> str:
    """The first token of a command that detaches work from the shell that runs it, or '': a lone
    `&` the command does not wait for, or `nohup`, `setsid`, `disown` or `daemonize` as a program,
    by any path. Quoted text, `&&`, `2>&1` and `&>` never count. A command shlex cannot parse
    (bash's $'...' quoting, say) falls back to a plain scan for a lone `&`, which may over-match
    inside quotes but never under-matches. The string a shell runs with -c is read the same way,
    two levels deep. Here-document data is the caller's to cut out first (heredocs)."""
    try:
        # shlex keeps runs of punctuation together, so `(cmd &)` yields `&)`: each punctuation token
        # is tested for a lone `&`, not the bare token only.
        toks = shell_tokens(text)
        lone = [i for i, t in enumerate(toks) if not t.strip(";&|()<>\n") and LONE_AMP.search(t)]
        if lone and not waited_for(toks, lone):
            return "&"
    except ValueError:
        if LONE_AMP.search(text):
            return "&"
    for words in segments(text):
        own = [w for w in words if not ASSIGNED.match(w)]
        if not own:
            continue
        prog = own[0].rsplit("/", 1)[-1]
        if prog in DETACHERS:
            return prog
        if prog in INNER_SHELLS and "-c" in own[1:-1] and depth < 2:
            inner = detacher(own[own.index("-c") + 1], depth + 1)
            if inner:
                return inner
    return ""
