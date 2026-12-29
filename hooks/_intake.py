"""Purpose: say which web sites and shell commands bring skills in from outside this repo.
Radius: imported by web_fetch_guard.py, protected_paths.py and web_download.py. Pure functions:
it reads no file and calls no network, so nothing here can fail and refuse ordinary web access.

Skills on a station come from one place, this repo. Two things would break that: a skill
installer run from the shell, and a fetch of a skill marketplace site. This module names both.

REFUSED_SITES is the user's ruling of 2026-12-26, and holds exactly the sites they approved:
the skills board under both spellings, and the backend its installer reports to. A site and all
its subdomains are refused. Adding or removing a site is the user's decision, made in this file
and shown to them before it is installed; no caller extends the list.

INSTALLERS are programs that copy skills from elsewhere into a harness's skills folder: the
board's installer under both of its names (from the registry or from its source repository),
and the install script inside Codex's bundled skill-installer. A command is read the way a shell
runs it:
  - past variable assignments and wrappers (`env`, `sudo`, `timeout`, `nice`, `xargs` and the
    others in WRAPPERS), with the wrappers' own flags and values;
  - through a package runner (`npx`, `bunx`, `pnpx`, `npm exec`, `pnpm dlx`, `yarn dlx`), with
    its flags, a pinned version, a package flag, or the runner's own command string;
  - inside the string a shell, `env -S` or a runner runs, the command after `find -exec`, and
    backticks.

Not refused, on purpose: a command that only mentions an installer or a site (a search, an echo,
a commit message, the body of a pull request), a name looked up with `command -v`, a local file
that shares a site's name, and another package that happens to be called `skills`.

Honest-case limits: a command built in a variable, an alias, `eval`, a script file that runs an
installer, a wrapper this module does not know, and a URL computed at run time are not seen.
"""
from __future__ import annotations

import re
from pathlib import PurePosixPath
from urllib.parse import unquote, urlsplit

REFUSED_SITES = ("skills.sh", "skill.sh", "add-skill.vercel.sh")

INSTALLERS = ("skills", "add-skill")
INSTALLER_SCRIPTS = ("install-skill-from-github.py",)
# the board's installer named by its source repository instead of its registry name
INSTALLER_SOURCE = re.compile(r"^(?:github:|git\+)?(?:https://github\.com/)?vercel-labs/(?:skills|add-skill)(?:\.git)?(?:#.*)?$", re.I)

RUNNERS = {"npx", "bunx", "pnpx"}                       # run a package by name
RUNNER_SUBCOMMANDS = {"npm": {"exec", "x"}, "pnpm": {"dlx", "exec"}, "yarn": {"dlx"}, "bun": {"x"}}
PACKAGE_FLAGS = {"-p", "--package"}
CALL_FLAGS = {"-c", "--call"}                           # the runner runs this string as a command
RUNNER_VALUE_FLAGS = {"-w", "--workspace", "--registry", "--prefix", "--cache", "--userconfig", "--globalconfig",
                      "--loglevel", "--shell", "--node-options", "-C", "--dir", "--cwd", "--filter", "-F"}
RUNNER_BOOLEAN_FLAGS = {"--yes", "--no", "--no-install", "--quiet", "--silent", "--offline", "--prefer-offline",
                        "--prefer-online", "--ignore-existing", "--no-audit", "--no-fund", "--no-update-notifier",
                        "--verbose", "--bun", "--workspaces", "--include-workspace-root"}
INTERPRETERS = re.compile(r"^(python[0-9.]*|uv|uvx|pipx|bash|sh|zsh)$")
SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}
# A wrapper runs the command that follows it. Each maps to its flags that take a value.
WRAPPERS = {
    "env": {"-u", "--unset", "-C", "--chdir"}, "command": set(), "exec": {"-a"}, "time": set(), "nohup": set(),
    "sudo": {"-u", "-g", "-h", "-p", "-C", "-D", "-R", "-T", "-U", "--user", "--group", "--host", "--prompt", "--chdir"},
    "doas": {"-u", "-C"}, "nice": {"-n", "--adjustment"}, "ionice": {"-c", "-n", "-p"},
    "timeout": {"-s", "--signal", "-k", "--kill-after"}, "gtimeout": {"-s", "--signal", "-k", "--kill-after"},
    "caffeinate": {"-t", "-w"}, "stdbuf": {"-i", "-o", "-e"}, "arch": set(), "watch": {"-n", "--interval"},
    "xargs": {"-n", "-I", "-P", "-L", "-d", "-E", "-s", "-a", "--max-args", "--max-procs", "--replace", "--delimiter",
              "--arg-file"},
}
WRAPPER_OPERANDS = {"timeout": 1, "gtimeout": 1}        # a duration comes before the command
SPLIT_STRING_FLAGS = {"-S", "--split-string"}           # env runs this string as a command
LOOKUPS = {"-v", "-V"}                                  # `command -v NAME` looks a name up and runs nothing
FIND_EXEC = {"-exec", "-execdir", "-ok", "-okdir"}
# Programs whose operands are text or paths, never a command to run: a runner's name after one is a mention.
DATA_VERBS = {"echo", "printf", "rg", "grep", "egrep", "fgrep", "ag", "ack", "git", "gh", "cat", "bat", "less", "more",
              "head", "tail", "sed", "awk", "ls", "man", "which", "type", "whereis", "jq", "wc", "sort", "cut", "tr",
              "diff", "test", "[", "cd", "true", "false", "export", "unset", "read", "touch", "mkdir", "rm", "mv", "cp",
              "ln", "chmod", "chown", "stat", "du", "tar", "zip", "unzip", "basename", "dirname", "realpath",
              "readlink", "tee", "file", "curl", "wget", "open"}
ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
URL_FETCHERS = {"curl", "wget", "http", "https", "httpie", "xh", "aria2c", "open", "pip", "pip3", "uv", "uvx",
                "npx", "bunx", "pnpx", "npm", "pnpm", "yarn", "bun"}
BARE_HOST_FETCHERS = {"curl", "wget", "http", "https", "httpie", "xh", "aria2c"}
OUTPUT_FLAGS = {"-o", "--output", "--output-document", "-D", "--dump-header", "-K", "--config", "-T", "--upload-file"}
GIT_NETWORK = {"clone", "fetch", "pull", "ls-remote", "submodule", "remote"}
BARE_HOST = re.compile(r"^(?:[^/@\s]+@)?[A-Za-z0-9.-]+\.[A-Za-z]{2,}\.?(?:[:/?#]|$)")
HTTP_SCHEME = re.compile(r"^(https?):/*", re.I)
BACKTICKS = re.compile(r"`([^`]+)`")
HINT = re.compile(r"skills|add-skill|skill\.sh|skill%2esh|install-skill", re.I)   # a command without one of these names nothing here
DOTS = str.maketrans({"\u3002": ".", "\uff0e": ".", "\uff61": "."})     # full stops a resolver reads as a dot

FETCH_REFUSED = ("Blocked: {site} is a skill marketplace site the user has ruled out (REFUSED_SITES in hooks/_intake.py). "
                 "Next step: use another source, or tell the user which page you wanted; never fetch it another way.")
INSTALL_REFUSED = ("Blocked: `{what}` installs skills from outside this repo. Skills on this station come only from the "
                   "user's own repo. Next step: use a skill that is already installed, or ask the user to review and add "
                   "the skill by hand; never run an installer another way.")


def host_of(url: str) -> str:
    """The host a browser-style parser would reach for this address: backslashes read as slashes,
    missing slashes after http: or https: restored, percent signs decoded, look-alike dots and a
    trailing dot removed, lowercased. '' when the text is not a URL with a host."""
    text = HTTP_SCHEME.sub(lambda m: m.group(1).lower() + "://", url.strip().replace("\\", "/"), count=1)
    try:
        host = urlsplit(text).hostname or ""
    except ValueError:
        return ""
    host = unquote(host).translate(DOTS)
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError:
        pass
    return host.lower().rstrip(".")


def refused_site(url: str) -> str:
    """The refused site the URL belongs to, or ''. A subdomain belongs to its site."""
    host = host_of(url)
    return next((site for site in REFUSED_SITES if host == site or host.endswith("." + site)), "")


def refused_url(url: str) -> bool:
    return bool(refused_site(url))


def _name(word: str) -> str:
    return PurePosixPath(word).name


def _is_installer(spec: str) -> bool:
    """A package spec that names the board's installer: its registry name with or without a version, or its source."""
    if INSTALLER_SOURCE.match(spec):
        return True
    return not spec.startswith("@") and spec.split("@", 1)[0] in INSTALLERS


def _inner(text: str, segments, depth: int):
    """The first finding in a string some program runs as a command line."""
    if segments is None or depth >= 3:
        return None
    for words in segments(text):
        found = _finding(words, segments, depth + 1)
        if found:
            return found
    return None


def _program(words: list[str], segments, depth: int):
    """(program, its arguments, a finding from a string a wrapper runs) for one simple command,
    read past variable assignments and wrappers with their own flags and values."""
    i = 0
    while i < len(words):
        word = words[i]
        if ASSIGNMENT.match(word):
            i += 1
            continue
        name = _name(word)
        if name not in WRAPPERS:
            return name, words[i + 1:], None
        takes_value, operands = WRAPPERS[name], WRAPPER_OPERANDS.get(name, 0)
        i += 1
        while i < len(words):
            arg = words[i]
            if name == "command" and arg in LOOKUPS:
                return "", [], None
            if name == "env" and arg in SPLIT_STRING_FLAGS and i + 1 < len(words):
                found = _inner(words[i + 1], segments, depth)
                if found:
                    return "", [], found
                i += 2
            elif name == "env" and any(arg.startswith(flag + "=") for flag in SPLIT_STRING_FLAGS):
                found = _inner(arg.split("=", 1)[1], segments, depth)
                if found:
                    return "", [], found
                i += 1
            elif arg in takes_value:
                i += 2
            elif arg.startswith("-") or (name == "env" and ASSIGNMENT.match(arg)):
                i += 1
            elif operands:
                operands -= 1
                i += 1
            else:
                break
    return "", [], None


def _package(args: list[str], segments, depth: int):
    """What a package runner's arguments ask it to run: ("install", spec) when the package is the
    installer, a finding from the runner's own command string, or None. An unknown long flag is read
    both ways, as taking a value and as taking none, since either may be true."""
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--":
            i += 1
        elif arg in PACKAGE_FLAGS and i + 1 < len(args):
            if _is_installer(args[i + 1]):
                return "install", args[i + 1]
            i += 2
        elif arg.startswith("--package="):
            if _is_installer(arg.split("=", 1)[1]):
                return "install", arg.split("=", 1)[1]
            i += 1
        elif arg in CALL_FLAGS and i + 1 < len(args):
            return _inner(args[i + 1], segments, depth)
        elif arg.startswith("--call="):
            return _inner(arg.split("=", 1)[1], segments, depth)
        elif arg in RUNNER_VALUE_FLAGS:
            i += 2
        elif arg in RUNNER_BOOLEAN_FLAGS or (arg.startswith("-") and not arg.startswith("--")) or "=" in arg and arg.startswith("--"):
            i += 1
        elif arg.startswith("--"):
            return _package(args[i + 1:], segments, depth) or _package(args[i + 2:], segments, depth)
        else:
            return ("install", arg) if _is_installer(arg) else None
    return None


def _runner(words: list[str], segments, depth: int):
    """A finding from the first package runner among the words, wherever a wrapper put it."""
    for i, word in enumerate(words):
        name, rest = _name(word), words[i + 1:]
        if name in RUNNERS:
            return _package(rest, segments, depth)
        if name in RUNNER_SUBCOMMANDS:
            operands = [k for k, arg in enumerate(rest) if not arg.startswith("-")]
            if operands and rest[operands[0]] in RUNNER_SUBCOMMANDS[name]:
                return _package(rest[operands[0] + 1:], segments, depth)
            return None
    return None


def _fetch(program: str, args: list[str]):
    """("fetch", site) when a program that reaches the network is aimed at a refused site."""
    if program == "gh":         # only its operations that fetch an address; a title or a body is text
        if args[:2] != ["repo", "clone"] and args[:1] != ["api"]:
            return None
    elif program == "git":
        if not any(arg in GIT_NETWORK for arg in args):
            return None
    elif program not in URL_FETCHERS:
        return None
    skip = False
    for arg in args:
        if skip:
            skip = False
            continue
        if arg in OUTPUT_FLAGS or (program == "wget" and arg == "-O"):
            skip = True         # the next word is a local file, whatever it is called
            continue
        value = arg.split("=", 1)[1] if arg.startswith("--") and "=" in arg else arg
        site = refused_site(value) if re.match(r"(?i)https?:", value) or "://" in value else ""
        if not site and program in BARE_HOST_FETCHERS and not re.match(r"(?i)[a-z][a-z0-9+.-]*:", value) and BARE_HOST.match(value):
            site = refused_site("https://" + value)
        if site:
            return "fetch", site
    return None


def _finding(words: list[str], segments, depth: int = 0):
    """("install", what) or ("fetch", site) for one simple command, or None."""
    program, args, found = _program(words, segments, depth)
    if found or not program:
        return found
    if program in INSTALLERS:
        return "install", program
    if program in INSTALLER_SCRIPTS or (INTERPRETERS.match(program) and any(_name(a) in INSTALLER_SCRIPTS for a in args)):
        return "install", INSTALLER_SCRIPTS[0]
    if program in SHELLS:
        for flag, value in zip(args, args[1:]):
            if flag.startswith("-") and not flag.startswith("--") and "c" in flag:
                found = _inner(value, segments, depth)
                if found:
                    return found
    if program == "find":
        for i, arg in enumerate(args):
            if arg in FIND_EXEC:
                end = next((k for k in range(i + 1, len(args)) if args[k] in (";", "\\;", "+")), len(args))
                found = _finding(args[i + 1:end], segments, depth + 1) if depth < 3 else None
                if found:
                    return found
    if program not in DATA_VERBS:
        found = _runner([program] + args, segments, depth)
        if found:
            return found
    return _fetch(program, args)


def shell_refusal(words: list[str], segments=None) -> str:
    """The reason one simple command is refused, or ''. `segments` splits a string that some
    program runs as a command line into simple commands, so that string is read as what it is."""
    found = _finding(words, segments)
    if not found:
        return ""
    kind, what = found
    return FETCH_REFUSED.format(site=what) if kind == "fetch" else INSTALL_REFUSED.format(what=what)


def shell_refusals(command: str, segments) -> str:
    """The first refusal in a whole command line: each simple command, and each command inside backticks."""
    for text in [command] + BACKTICKS.findall(command):
        for words in segments(text):
            reason = shell_refusal(words, segments)
            if reason:
                return reason
    return ""
