#!/usr/bin/env python3
"""PreToolUse hook on the shell: refuse an agent's bypass of the station's git hooks.
Purpose: keep the station's push check from being stepped around.
Radius: PreToolUse on Bash; refuses --no-verify, a core.hooksPath override or change, and the git hooks installer's --force or --uninstall.

The station's commit and push check (`sanitize gate`, behind the global core.hooksPath)
is only worth having if an agent cannot step around it. This refuses, from an agent:

  git commit --no-verify (or an unambiguous abbreviation such as --no-verif), or a
                                        short-flag cluster holding n (`-n`, `-an`)
  git push --no-verify                  (for push, -n is a dry run and passes)
  git -c core.hooksPath=... or include.path=..., and the --config-env= form, on any git command
  GIT_CONFIG_*, HOME or XDG_CONFIG_HOME set on, or exported before, a git commit,
                                        push or merge (each one drops the global hooks path)
  git config ... core.hooksPath         a write; `--get`, `--list` and `get` reads pass
  install-git-hooks.sh --uninstall or --force, run directly or by a shell, by any path,
                                        in any case or through a glob (and the
                                        pre-2026-12-03 hooks/git/install.sh)

The command is tokenized with quotes respected and cut at shell control tokens (`;`, `&&`,
`||`, `|`, `&`, `(`, `)`, `;;`, newline), so a separator inside a quoted commit message
splits nothing. Each simple command is read after unwrapping `(`, `{`, `!`, shell
keywords, env (including `env -i` and `env -u NAME`), command, exec, sudo, nice, time,
nohup and xargs and leading VAR=value assignments, so a command that only mentions these
strings (a grep, an echo, `sanitize copy --no-verify`) passes. The user runs the same commands from their own
terminal, where no PreToolUse hook exists; that is the whole escape hatch, and it needs
no state file. Not a sandbox: an alias, a variable, `bash -c`, `$(...)` and backticks are
not seen.

Exit 2 with the reason on stderr to refuse; exit 0 otherwise. An error of its own (unreadable input,
a missing companion file) refuses the call through _fail.block.
"""
from __future__ import annotations

import fnmatch
import importlib.util
import json
import os
import re
import shlex
import sys
from pathlib import Path


def _load(name: str):
    """A companion module from this file's folder, loaded when needed so a missing one is an error
    the guard reports, never an import failure that lets the call through."""
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + ".py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def fail_helper():
    """The shared failure helper; a hook that cannot load it still refuses the call."""
    try:
        return _load("_fail")
    except Exception as exc:
        print(f"blocked: guard_git_bypass.py could not load _fail.py ({type(exc).__name__}), so it refuses "
              "this call rather than let it through unchecked. Next step: restore _fail.py beside the "
              "hook, or the user switches the hook off in the harness's hook settings until it is fixed.",
              file=sys.stderr)
        sys.exit(2)


def read_event():
    """The event on stdin. A payload that is not a JSON object is an error, not a call to skip."""
    payload = json.loads(sys.stdin.read())
    if not isinstance(payload, dict):
        raise ValueError("stdin is not a JSON object")
    return _load("_input").parse_event(payload)


# Fallback splitter for a command with unbalanced quotes, which the tokenizer refuses.
SEPARATORS = re.compile(r"&&|\|\||;|\||\n|(?<![&>])&(?![&>])")  # no \s* around it: that is quadratic on long whitespace
# Shell control tokens that end one simple command. Redirections (`2>&1`, `&>`) come out of
# the tokenizer as their own tokens and are not separators.
SEPARATOR_TOKENS = {";", ";;", ";&", ";;&", "&", "&&", "||", "|", "|&", "(", ")", "\n"}
ASSIGNMENT = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=")
WRAPPERS = {"env", "command", "exec", "sudo", "nice", "time", "nohup", "xargs", "rtk", "proxy",
            "if", "then", "else", "elif", "do", "while", "until", "!", "{", "("}
# What `env -i` (or a bare `env -`) removes that matters here.
ENV_CLEARED = {"HOME", "XDG_CONFIG_HOME"}


def config_override(name: str) -> bool:
    """A variable that, set or removed on a hooked git command, makes git skip the global
    hooks path: any GIT_CONFIG* name, or HOME and XDG_CONFIG_HOME exactly."""
    return name.startswith("GIT_CONFIG") or name in ENV_CLEARED
NO_VERIFY = "--no-verify"
NO_VERIFY_MIN = len("--no-veri")      # shorter prefixes are ambiguous with --no-verbose
# wrapper flags that take the next word as their value
WRAPPER_ARGS = {"-u", "-g", "-n", "-C", "-I", "-L", "-P", "-s", "-E", "-S", "-a", "-d"}
GIT_GLOBAL_ARGS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env", "--exec-path"}
HOOKED = {"commit", "push", "merge"}
# git commit options whose value is the next word, so "-m -n" is a message, not a flag
COMMIT_VALUE_OPTS = {"-m", "-F", "-C", "-c", "-t", "--message", "--file", "--author", "--date",
                     "--template", "--reuse-message", "--reedit-message", "--fixup", "--squash",
                     "--cleanup", "--trailer", "--pathspec-from-file"}
COMMIT_VALUE_SHORT = set("mFCct")
COMMIT_OPTIONAL_SHORT = set("uS")     # an attached optional value follows (-uno, -S<keyid>)
CONFIG_READS = {"--get", "--get-all", "--get-regexp", "--get-urlmatch", "-l", "--list", "get", "list"}
HOOKS_KEY = "core.hookspath"


def overrides_hooks(key: str) -> bool:
    """A -c key that sets the hooks path directly or pulls in a file that could."""
    k = key.lower()
    return k == HOOKS_KEY or k == "include.path" or (k.startswith("includeif.") and k.endswith(".path"))


def is_no_verify(arg: str) -> bool:
    return arg == NO_VERIFY or (len(arg) >= NO_VERIFY_MIN and NO_VERIFY.startswith(arg))

REASON = ("Blocked: agents do not bypass the station's git hooks ({what}). The hooks run the content "
          "check every commit and push passes. Reading the setting passes (git config --get core.hooksPath), "
          "and a throwaway repo in a temp folder may set its own. If the check flagged something, fix the "
          "content; if you think it is wrong, stop and ask the user, who can run the same command from their "
          "own terminal.")


def words_of(segment: str) -> list[str]:
    try:
        return shlex.split(segment)
    except ValueError:
        return segment.split()


def segments(command: str) -> list[list[str]]:
    """The command's simple commands as word lists. The tokenizer keeps quoted text whole,
    so a `;`, `|` or `&` inside a commit message never splits a command; a newline still
    separates commands."""
    try:
        lex = shlex.shlex(command or "", posix=True, punctuation_chars=";&|()<>\n")
        lex.whitespace_split = True
        lex.whitespace = lex.whitespace.replace("\n", "")
        tokens = list(lex)
    except ValueError:
        return [words_of(s) for s in SEPARATORS.split(command or "")]
    out: list[list[str]] = []
    current: list[str] = []
    for tok in tokens:
        # shlex merges a run of punctuation into one token (`;\n`, `&&\n`, `|(`), so any
        # all-punctuation token holding a separator character separates; redirects
        # (`>`, `>&`, `&>`) hold none and stay words.
        if tok in SEPARATOR_TOKENS or (not tok.strip(";&|()<>\n") and any(c in tok for c in ";|()\n")):
            if current:
                out.append(current)
            current = []
        else:
            current.append(tok)
    if current:
        out.append(current)
    return out


def unwrap(words: list[str]) -> tuple[list[str], set[str]]:
    """(the command's own words, the names assigned in front of it)."""
    assigned: set[str] = set()
    i = 0
    while i < len(words):
        w = words[i]
        stripped = w.lstrip("({!")
        if stripped != w:
            if not stripped:
                i += 1
                continue
            words = words[:i] + [stripped] + words[i + 1:]
            w = stripped
        m = ASSIGNMENT.match(w)
        if m:
            assigned.add(m.group(1))
            i += 1
            continue
        if Path(w).name in WRAPPERS:
            is_env = Path(w).name == "env"
            i += 1
            while i < len(words) and words[i].startswith("-"):
                flag = words[i]
                if is_env:
                    # env -i / env - clears the environment; env -u NAME removes one name
                    if flag in ("-i", "--ignore-environment", "-"):
                        assigned |= ENV_CLEARED
                    elif flag in ("-u", "--unset") and i + 1 < len(words):
                        assigned.add(words[i + 1])
                        i += 2
                        continue
                    elif flag.startswith("--unset="):
                        assigned.add(flag.split("=", 1)[1])
                    elif flag.startswith("-u") and len(flag) > 2:
                        assigned.add(flag[2:])
                i += 2 if flag in WRAPPER_ARGS else 1
            continue
        break
    return words[i:], assigned


def git_call(words: list[str]) -> tuple[str | None, list[str], list[str]]:
    """(subcommand, its arguments, the config keys set with -c / --config-env)."""
    keys: list[str] = []
    i = 1
    while i < len(words) and words[i].startswith("-"):
        w = words[i]
        if w in ("-c", "--config-env") and i + 1 < len(words):
            keys.append(words[i + 1].split("=", 1)[0])
            i += 2
            continue
        if w.startswith("--config-env="):
            keys.append(w.split("=", 1)[1].split("=", 1)[0])
        elif w in GIT_GLOBAL_ARGS and i + 1 < len(words):
            i += 2
            continue
        i += 1
    if i >= len(words):
        return None, [], keys
    return words[i], words[i + 1:], keys


def commit_bypasses(args: list[str]) -> bool:
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--":
            return False
        if is_no_verify(a):
            return True
        if a in COMMIT_VALUE_OPTS:
            i += 2
            continue
        if a.startswith("-") and not a.startswith("--") and len(a) > 1:
            for ch in a[1:]:
                if ch == "n":
                    return True
                if ch in COMMIT_OPTIONAL_SHORT:
                    break               # the rest of the cluster is its attached value
                if ch in COMMIT_VALUE_SHORT:
                    if a.endswith(ch):
                        i += 1          # the value is the next word
                    break
        i += 1
    return False


CONFIG_WRITES = {"--unset", "--unset-all", "--add", "--replace-all", "--edit", "-e", "set", "unset",
                 "edit", "--rename-section", "--remove-section", "rename-section", "remove-section"}


def config_writes_hooks_path(args: list[str]) -> bool:
    if any(a in CONFIG_READS for a in args):
        return False
    keys = [i for i, a in enumerate(args) if a.lower() == HOOKS_KEY or a.lower().startswith(HOOKS_KEY + "=")]
    if not keys:
        return False
    # `git config [--local] core.hooksPath` with nothing after the key, and no write flag, is a read.
    plain_read = keys == [len(args) - 1] and "=" not in args[-1] and not any(a in CONFIG_WRITES for a in args)
    return not plain_read


INSTALLER = "install-git-hooks.sh"
SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "source", "."}


def names_installer(word: str) -> bool:
    """The hooks installer by any path, in any case (the station's file system may ignore
    case), or a shell glob that would expand to it; also the pre-2026-12-03 path."""
    w = word.rstrip("/").casefold()
    if w.endswith("hooks/git/install.sh"):
        return True
    name = Path(w).name
    if name == INSTALLER:
        return True
    return any(c in name for c in "*?[") and fnmatch.fnmatchcase(INSTALLER, name)


def runs_installer(words: list[str]) -> bool:
    """The installer is the command run: the first word, or the script a shell is given. A
    command that only names it (a grep, a git checkout) is not refused."""
    if not words:
        return False
    if names_installer(words[0]):
        return True
    if (Path(words[0]).name or words[0]) in SHELLS:     # Path(".").name is empty
        args = [w for w in words[1:] if not w.startswith("-")]
        return bool(args) and names_installer(args[0])
    return False


TEMP_ROOTS = ("/tmp/", "/private/tmp/", "/var/folders/", "/private/var/folders/")


def in_temp(path: str) -> bool:
    """A literal folder inside a temp root, such as a throwaway test repo, and not the
    /tmp/claude-* tree. Its own hooks path may be changed: nothing there is published."""
    if not path or "$" in path or ".." in path.split("/"):
        return False
    real = os.path.realpath(path) + "/"
    return real.startswith(TEMP_ROOTS) and "/tmp/claude-" not in real


def bypass(command: str, cwd: str = "") -> str | None:
    """A description of the bypass this command attempts, or None."""
    exported: set[str] = set()
    here = cwd
    for words in segments(command):
        if words and words[0] in ("export", "declare", "typeset"):
            exported |= {m.group(1) for w in words[1:] if (m := ASSIGNMENT.match(w))}
            continue
        if words and words[0] == "cd":
            target = words[1] if len(words) > 1 else ""
            here = os.path.join(here, target) if here and target else ""
            continue
        words, assigned = unwrap(words)
        if words and Path(words[0]).name == "git":
            at = words[words.index("-C") + 1] if "-C" in words[:-1] else ""
            where = os.path.join(here, at) if at and here else (at or here)
            if in_temp(where) and not any(is_no_verify(a) for a in words):
                continue
        if runs_installer(words) and any(a in ("--uninstall", "--force") for a in words):
            return "removing or replacing the station hooks path"
        if not words or Path(words[0]).name != "git":
            continue
        sub, args, keys = git_call(words)
        if any(overrides_hooks(k) for k in keys):
            return "a core.hooksPath override"
        env = {n for n in assigned | exported if config_override(n)}
        if env and sub in HOOKED:
            return "a GIT_CONFIG_*, HOME or XDG_CONFIG_HOME override"
        if sub == "commit" and commit_bypasses(args):
            return "git commit --no-verify"
        if sub in ("push", "merge") and any(is_no_verify(a) for a in args):
            return f"git {sub} --no-verify"
        if sub == "config" and config_writes_hooks_path(args):
            return "a core.hooksPath change"
    return None


def main() -> int:
    ev = read_event()
    # every refused command names git or the installer, in any case (a case-insensitive file
    # system runs Install-Git-Hooks.sh); a glob such as install-git-hook?.sh still holds "git"
    if ev.tool_class != "shell" or "git" not in ev.command.casefold():
        return 0
    what = bypass(ev.command, ev.cwd)
    if not what:
        return 0
    print(REASON.format(what=what), file=sys.stderr)
    return 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:                                  # an error of its own refuses the call
        fail_helper().block("guard_git_bypass.py", exc)
