#!/usr/bin/env python3
"""Append a dated entry to the LESSONS section of an AGENTS.md, or lint that section.

An entry is the exchange that taught the lesson, in the section's fixed shape:

    ### <TITLE> LESSON - YYYY-MM-DD

    #### user
    ❯ <what the user said>

    #### claude
    <what the agent answered, and what changes>

The script writes only when told to; `append` without `--write` prints the entry and
changes nothing. Stdlib only.
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import re
import sys
import tempfile
import unicodedata
from pathlib import Path

VERSION = "lesson_entry 1"
SECTION = "## LESSONS"
HEADING_RE = re.compile(r"^### (?P<title>[A-Z0-9][A-Z0-9 ,/&'-]*[A-Z0-9]) LESSON - (?P<date>\d{4}-\d{2}-\d{2})$")
TITLE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ,/&'-]{1,78}[A-Za-z0-9]$")
PROMPT = "❯ "
EXIT_FINDINGS, EXIT_USAGE, EXIT_REFUSED = 1, 2, 3


class LessonError(Exception):
    """A refusal: the message names what was wrong and what to do instead."""


def split_section(text: str) -> tuple[str, str, str]:
    """(before the LESSONS heading, the section body after it, everything from the next `## `)."""
    lines = text.split("\n")
    try:
        start = next(i for i, line in enumerate(lines) if line.rstrip() == SECTION)
    except StopIteration:
        raise LessonError(f"no `{SECTION}` heading in the file; add one at the end, then rerun")
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    return "\n".join(lines[:start + 1]), "\n".join(lines[start + 1:end]), "\n".join(lines[end:])


def entries(body: str) -> list[tuple[int, str, list[str]]]:
    """Each `### ` entry in the section as (line number within the body, heading, its lines)."""
    found, current = [], None
    for i, line in enumerate(body.split("\n"), 1):
        if line.startswith("### "):
            current = (i, line.rstrip(), [])
            found.append(current)
        elif current is not None:
            current[2].append(line)
    return found


def lint(text: str) -> list[str]:
    """Every way the LESSONS section breaks the entry shape, one line each; empty when clean."""
    _, body, _ = split_section(text)
    problems, seen = [], set()
    for number, heading, lines in entries(body):
        where = f"LESSONS entry at section line {number}"
        if not HEADING_RE.match(heading):
            problems.append(f"{where}: heading `{heading}` is not `### <TITLE> LESSON - YYYY-MM-DD` in capitals")
            continue
        if heading in seen:
            problems.append(f"{where}: `{heading}` repeats an earlier entry; merge them or change the title")
        seen.add(heading)
        subs = [line.rstrip() for line in lines if line.startswith("#### ")]
        if subs[:2] != ["#### user", "#### claude"]:
            problems.append(f"{where}: needs `#### user` then `#### claude`, found {subs or 'neither'}")
        if not any(line.startswith(PROMPT) for line in lines):
            problems.append(f"{where}: the user's words start no line with `{PROMPT.strip()} `")
    return problems


MAX_TEXT_CHARS = 20_000
CONTROL_RE = re.compile("[\\x00-\\x08\\x0b-\\x1f\\x7f\\u2028\\u2029]")
# Lines that change how the file renders or reads: a heading ends the section or forges an entry,
# a fence turns the rest of the file into code, a comment hides text from a person but not a
# model, and an underline of = or - makes the line above it a heading.
STRUCTURE_RE = re.compile(r"^\s*(#|```|~~~|<!--)|^\s*(=+|-{2,})\s*$")


def check_text(name: str, text: str) -> None:
    """Text going into AGENTS.md, which every session loads, may not change its structure or
    hide anything: a line that restructures the file is refused, and so is a control or invisible
    format character (zero-width, direction override, tag), which a reader of the dry run cannot
    see. Long text is refused, not cut."""
    if len(text) > MAX_TEXT_CHARS:
        raise LessonError(f"{name} is {len(text):,} characters, over {MAX_TEXT_CHARS:,}; keep the lesson to "
                          "the exchange that taught it")
    line = next((ln for ln in text.split("\n") if STRUCTURE_RE.match(ln)), None)
    if line is not None:
        raise LessonError(f"{name} has a line that would restructure the file ({line.strip()[:40]!r}: a heading, "
                          "code fence, HTML comment or underline); use plain text, bold or a list instead")
    hidden = next((ch for ch in text if CONTROL_RE.match(ch) or unicodedata.category(ch) == "Cf"), None)
    if hidden is not None:
        raise LessonError(f"{name} holds an invisible or control character (U+{ord(hidden):04X}); remove it "
                          "and rerun")


def build_entry(title: str, date: str, user: str, agent: str) -> str:
    if not TITLE_RE.match(title.strip()):
        raise LessonError(f"title {title!r} must be 3 to 80 letters, digits, spaces or , / & ' -; "
                          "name the failure mode, such as `ALIGNMENT AND COOPERATIVE BEHAVIOR`")
    try:
        dt.datetime.strptime(date, "%Y-%m-%d")   # fromisoformat also takes 20261201, which the heading cannot
    except ValueError:
        raise LessonError(f"--date {date!r} is not a YYYY-MM-DD date")
    user, agent = user.strip(), agent.strip()
    if not user or not agent:
        raise LessonError("the user's words and the agent's answer must both be non-empty")
    for name, text in (("the user's words", user), ("the agent's answer", agent)):
        check_text(name, text)
    if not user.startswith(PROMPT):
        user = PROMPT + user.lstrip(PROMPT.strip()).lstrip()   # one prompt mark and one space, however it came
    heading = f"### {title.strip().upper()} LESSON - {date}"
    return f"{heading}\n\n#### user\n{user}\n\n#### claude\n{agent}\n"


def append(text: str, entry: str) -> str:
    """The file with `entry` added at the end of the LESSONS section."""
    before, body, after = split_section(text)
    heading = entry.split("\n", 1)[0]
    if any(h == heading for _, h, _ in entries(body)):
        raise LessonError(f"`{heading}` is already in LESSONS; change the title or the date")
    body = body.rstrip("\n")
    joined = f"{before}\n{body}\n\n{entry}" if body else f"{before}\n\n{entry}"
    return joined + (f"\n{after}" if after else "")


def write_atomic(path: Path, text: str) -> None:
    """Swap the file in whole, keeping its mode; a link is refused, never followed."""
    if path.is_symlink():
        raise LessonError(f"{path} is a link; name the real file")
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.chmod(tmp, path.stat().st_mode & 0o777)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def read_text_arg(value: str) -> str:
    """A file path, or - for stdin."""
    if value == "-":
        return sys.stdin.read()
    path = Path(value).expanduser()
    if not path.is_file():
        raise LessonError(f"no file at {value}; write the text to a file first, or pass - for stdin")
    return path.read_text(encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="lesson_entry.py",
        description="Append a dated entry to an AGENTS.md LESSONS section, or lint that section.",
        epilog=("examples:\n"
                "  lesson_entry.py lint --agents-md ~/.agents/AGENTS.md\n"
                "  lesson_entry.py append --agents-md ~/.agents/AGENTS.md --title 'Stalled on a stale hold' \\\n"
                "      --user user.md --agent agent.md            # prints the entry, writes nothing\n"
                "  lesson_entry.py append ... --write               # after the user approves it\n\n"
                "Exit 0: clean or written. 1: lint findings. 2: bad arguments. 3: refused (the message says why)."),
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=VERSION)
    sub = ap.add_subparsers(dest="cmd", required=True)
    # No prefix abbreviations: the station's ask rule matches `--write` spelled out, and `--wri` must not
    # write past it.
    li = sub.add_parser("lint", allow_abbrev=False, help="report every LESSONS entry that breaks the shape; exit 1 on any")
    li.add_argument("--agents-md", required=True, help="the AGENTS.md to check")
    ad = sub.add_parser("append", allow_abbrev=False, help="print an entry, or with --write add it to the end of LESSONS")
    ad.add_argument("--agents-md", required=True, help="the AGENTS.md whose LESSONS section takes the entry")
    ad.add_argument("--title", required=True, help="the failure mode, written in capitals in the heading")
    ad.add_argument("--date", default=dt.date.today().isoformat(), help="YYYY-MM-DD; default today")
    ad.add_argument("--user", required=True, help="file holding the user's words, or - for stdin")
    ad.add_argument("--agent", required=True, help="file holding the agent's answer and what changes")
    ad.add_argument("--write", action="store_true", help="write the entry; without it the file is not changed")
    return ap


def main(argv: list[str] | None = None) -> int:
    a = build_parser().parse_args(argv)
    path = Path(a.agents_md).expanduser()
    try:
        if not path.is_file():
            raise LessonError(f"no file at {a.agents_md}; name the AGENTS.md that holds the LESSONS section")
        text = path.read_text(encoding="utf-8")
        if a.cmd == "lint":
            problems = lint(text)
            for p in problems:
                print(p, file=sys.stderr)
            count = len(entries(split_section(text)[1]))
            print(f"{count} entries, {len(problems)} problems" if problems else f"{count} entries, clean",
                  file=sys.stderr)
            return EXIT_FINDINGS if problems else 0
        if a.user == "-" and a.agent == "-":
            raise LessonError("only one of --user and --agent can read stdin")
        entry = build_entry(a.title, a.date, read_text_arg(a.user), read_text_arg(a.agent))
        updated = append(text, entry)
        problems = lint(updated)
        if problems:
            raise LessonError("the section would not lint after this entry: " + "; ".join(problems)
                              + ". Fix the section with `lint` first")
        if not a.write:
            sys.stdout.write(entry)
            print("dry run: nothing written; add --write once the user approves the entry", file=sys.stderr)
            return 0
        write_atomic(path, updated)
        print(f"wrote `{entry.split(chr(10), 1)[0]}` to {path}", file=sys.stderr)
        return 0
    except LessonError as exc:
        print(f"lesson_entry.py: {exc}", file=sys.stderr)
        return EXIT_REFUSED


if __name__ == "__main__":
    if sys.platform == "win32":  # the console code page is not UTF-8; lesson text often is
        for _stream in (sys.stdout, sys.stderr):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("lesson_entry.py: interrupted", file=sys.stderr)
        sys.exit(130)
    except BrokenPipeError:
        sys.exit(141)
