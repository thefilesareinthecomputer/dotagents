#!/usr/bin/env python3
"""version - the release number of a repo that keeps it in a root VERSION file.

Purpose: set and check the version a release PR carries, so every merge into main is one numbered
release whose changelog section names it.
Radius: reads and writes VERSION and CHANGELOG.md in the current folder (or the paths given); no
network, no git, stdlib only. `show` and the checks only read.

develop carries the next patch as a dev version (1.4.2.dev0). A release PR runs `release`, a patch
by default, or `release minor` or `release major` when the user asks for more or the change's impact
calls for it, which sets the final number (1.4.2, 1.5.0 or 2.0.0) and turns
the changelog's `## Unreleased` section into `## <version> (<date>)`. After the merge, develop runs
`next`, which opens the next patch as a dev version under a new `## Unreleased` section.

Commands:
  version.py show [FILE]                  print the version
  version.py check-dev [FILE]             exit 1 unless it is a dev version (develop's rule)
  version.py check BASE HEAD [--changelog FILE]
                                          exit 1 unless HEAD is final, higher than BASE, and named
                                          by a changelog section (a release PR's rule)
  version.py release [patch|minor|major] [--file FILE] [--changelog FILE]   (default: patch)
  version.py next [--file FILE] [--changelog FILE]

Exit codes: 0 done or the check holds; 1 the check fails (stderr says why and what to run);
2 usage, a missing file, or a file that holds no version.
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from pathlib import Path

VERSION = re.compile(r"^(\d+)\.(\d+)\.(\d+)(?:\.dev(\d+))?$")


class Usage(Exception):
    """A call or a file this script cannot work with; the message says why."""


def read(path: Path) -> tuple[int, int, int, int | None]:
    try:
        text = path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise Usage(f"{path} cannot be read ({exc.strerror})") from exc
    m = VERSION.match(text)
    if not m:
        raise Usage(f"{path} holds {text!r}, which is not a version like 1.4.2 or 1.4.2.dev0")
    major, minor, patch, dev = m.groups()
    return int(major), int(minor), int(patch), None if dev is None else int(dev)


def text(v: tuple) -> str:
    return f"{v[0]}.{v[1]}.{v[2]}" + ("" if v[3] is None else f".dev{v[3]}")


def write(path: Path, body: str) -> None:
    path.write_bytes(body.encode("utf-8"))


def changelog(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise Usage(f"{path} cannot be read ({exc.strerror}); give the changelog with --changelog") from exc


def release(kind: str, file: Path, log: Path) -> str:
    v = read(file)
    if v[3] is None:
        raise Usage(f"{file} holds {text(v)}, already a release; develop runs `version.py next` after each one")
    new = {"patch": (v[0], v[1], v[2], None), "minor": (v[0], v[1] + 1, 0, None),
           "major": (v[0] + 1, 0, 0, None)}[kind]
    body = changelog(log)
    if not re.search(r"^## Unreleased[ \t]*$", body, re.M):
        raise Usage(f"{log} has no `## Unreleased` section to name; add one above the newest release")
    body = re.sub(r"^## Unreleased[ \t]*$", f"## {text(new)} ({dt.date.today().isoformat()})", body, count=1, flags=re.M)
    write(file, text(new) + "\n")
    write(log, body)
    return text(new)


def next_dev(file: Path, log: Path) -> str:
    v = read(file)
    if v[3] is not None:
        raise Usage(f"{file} holds {text(v)}, already a dev version")
    new = (v[0], v[1], v[2] + 1, 0)
    body = changelog(log)
    if not re.search(r"^## Unreleased[ \t]*$", body, re.M):
        m = re.search(r"^## ", body, re.M)
        at = m.start() if m else len(body)
        body = body[:at] + "## Unreleased\n\n" + body[at:]
    write(file, text(new) + "\n")
    write(log, body)
    return text(new)


def check(base: Path, head: Path, log: Path) -> str | None:
    """None when HEAD is a release PR's version; otherwise why not."""
    h = read(head)
    if h[3] is not None:
        return f"{text(h)} is not a final version; run `version.py release patch` (or minor, or major)"
    if base.is_file() and base.read_text(encoding="utf-8").strip():
        b = read(base)
        if h[:3] <= b[:3]:
            return f"{text(h)} is not higher than {text(b)}, the version main carries now"
    if not re.search(rf"^## {re.escape(text(h))}\b", changelog(log), re.M):
        return f"{log} has no `## {text(h)}` section; `version.py release` names it"
    return None


def main(argv: list[str] | None = None) -> int:
    doc = __doc__ or ""
    ap = argparse.ArgumentParser(prog="version.py", description=doc.split("\n\n")[0],
                                 epilog=doc[doc.index("Commands:"):], formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("show", "check-dev"):
        sub.add_parser(name).add_argument("file", nargs="?", type=Path, default=Path("VERSION"))
    c = sub.add_parser("check")
    c.add_argument("base", type=Path)
    c.add_argument("head", type=Path)
    c.add_argument("--changelog", type=Path, default=Path("CHANGELOG.md"))
    for name in ("release", "next"):
        r = sub.add_parser(name)
        if name == "release":
            r.add_argument("kind", nargs="?", default="patch", choices=("patch", "minor", "major"),
                           help="patch unless the user asks for more, or the change's impact calls for it")
        r.add_argument("--file", type=Path, default=Path("VERSION"))
        r.add_argument("--changelog", type=Path, default=Path("CHANGELOG.md"))
    a = ap.parse_args(argv)
    try:
        if a.cmd == "show":
            print(text(read(a.file)))
        elif a.cmd == "check-dev":
            v = read(a.file)
            if v[3] is None:
                print(f"version: develop carries {text(v)}, a final version; run `version.py next`", file=sys.stderr)
                return 1
            print(f"{text(v)}: a dev version")
        elif a.cmd == "check":
            why = check(a.base, a.head, a.changelog)
            if why:
                print(f"version: {why}", file=sys.stderr)
                return 1
            print(f"{text(read(a.head))}: a release")
        elif a.cmd == "release":
            print(f"{release(a.kind, a.file, a.changelog)}: VERSION and the changelog section set")
        else:
            print(f"{next_dev(a.file, a.changelog)}: the next dev version, under ## Unreleased")
    except Usage as exc:
        print(f"version: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):   # UTF-8 on every OS
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
