#!/usr/bin/env python3
"""spec_check.py - check a spec's requirements and slice plan before it is built.

A spec passes when:
  - every requirement R<n> quotes the user's words, verbatim, from "The user's words" section, or
    is marked "(agent's own)" when the user did not state it; those are listed for the user's yes;
  - every slice in the Plan table names at least one defined requirement, says whether it runs on
    the real target (yes or no) and has an acceptance command in backticks that is not trivial;
  - every requirement has at least one slice marked real.

Read-only. Exit 0 when every spec passes, 1 when any has a finding, 2 on a usage error or a file
that cannot be read.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

VERSION = "1.0.0"

# The same list as build's slices.py; tests/test_spec_check.py holds the two equal.
TRIVIAL = re.compile(r"^\s*(?:true|false|:|exit\s+\d+|echo\b.*|printf\b.*|test\s+\d+\s+-\w+\s+\d+)\s*$")

HEADING = re.compile(r"^(#{1,2})\s+(.*?)\s*$")
REQ_ITEM = re.compile(r"^\s*[-*]\s+\**(R\d+)\b\**\.?")
LIST_OR_HEADING = re.compile(r"^\s*(?:[-*]\s|#)")
QUOTE = re.compile(r'"([^"]+)"')
AGENT_OWN = re.compile(r"\(agent's own\)", re.I)   # read after normalize(), so a curly apostrophe matches
REQ_ID = re.compile(r"\bR\d+\b")
CODE = re.compile(r"`([^`]+)`")
CELL_SPLIT = re.compile(r"(?<!\\)\|")

FORMAT_HINT = ("the format is in the spec skill's references/spec-format.md: '## The user's words', "
               "'## Requirements' (- R1. \"quote\" - meaning) and '## Plan' "
               "(| Slice | Requirements | Real | Accept |)")


@dataclass
class Finding:
    line: int
    rule: str
    message: str


def normalize(text: str) -> str:
    text = text.replace("“", '"').replace("”", '"').replace("’", "'").replace("‘", "'")
    return " ".join(text.split())


def sections(lines: list[str]) -> dict[str, tuple[int, int]]:
    """Level-1 and level-2 headings, lowercased and with curly quotes made straight, to
    (first body line index, end index)."""
    marks = []
    for i, line in enumerate(lines):
        m = HEADING.match(line)
        if m:
            marks.append((i, normalize(m.group(2)).lower()))
    out = {}
    for n, (i, title) in enumerate(marks):
        end = marks[n + 1][0] if n + 1 < len(marks) else len(lines)
        out.setdefault(title, (i + 1, end))
    return out


def find_section(secs: dict[str, tuple[int, int]], prefix: str) -> tuple[int, int] | None:
    for title, span in secs.items():
        if title.startswith(prefix):
            return span
    return None


def requirements(lines: list[str], span: tuple[int, int]) -> list[tuple[str, int, str]]:
    """(id, 1-based line, item text with continuation lines) for each R<n> list item."""
    items = []
    i, end = span
    while i < end:
        m = REQ_ITEM.match(lines[i])
        if not m:
            i += 1
            continue
        start, text = i, [lines[i]]
        i += 1
        while i < end and lines[i].strip() and not LIST_OR_HEADING.match(lines[i]):
            text.append(lines[i])
            i += 1
        items.append((m.group(1), start + 1, " ".join(text)))
    return items


def table_rows(lines: list[str], span: tuple[int, int]) -> list[tuple[int, list[str]]]:
    rows = []
    for i in range(*span):
        s = lines[i].strip()
        if not s.startswith("|"):
            if rows:
                break
            continue
        cells = [c.strip().replace("\\|", "|") for c in CELL_SPLIT.split(s.strip("|"))]
        if all(re.fullmatch(r":?-+:?", c) for c in cells if c):
            continue
        rows.append((i + 1, cells))
    return rows


def column(header: list[str], *names: str) -> int | None:
    for n, cell in enumerate(header):
        if any(cell.lower().startswith(name) for name in names):
            return n
    return None


def check(text: str) -> list[Finding]:
    lines = text.splitlines()
    secs = sections(lines)
    findings: list[Finding] = []

    intent_span = find_section(secs, "intent")
    intent = "\n".join(lines[intent_span[0]:intent_span[1]]) if intent_span else ""
    if not re.search(r"[\"\u201c][^\"\u201d\n]{8,}[\"\u201d]", intent):
        findings.append(Finding(intent_span[0] if intent_span else 1, "no-intent",
                                "no '## Intent' section holding the user's own statement of the outcome and the reason, "
                                "in double quotes, with the agent's restatement beside it. Where the user's words are "
                                "already in the conversation or in this spec, propose the statement from them and ask "
                                "the user whether it is right; never write one they did not say."))

    words_span = find_section(secs, "the user's words")
    if words_span is None:
        findings.append(Finding(1, "no-words", "no '## The user's words' section to quote from; " + FORMAT_HINT))
        words = ""
    else:
        words = normalize("\n".join(lines[words_span[0]:words_span[1]]))

    req_span = find_section(secs, "requirements")
    reqs = requirements(lines, req_span) if req_span else []
    if not reqs:
        findings.append(Finding(req_span[0] if req_span else 1, "no-requirements",
                                "no requirement items (- R1. \"quote\" - meaning); " + FORMAT_HINT))
    defined: dict[str, int] = {}
    for rid, line, item in reqs:
        if rid in defined:
            findings.append(Finding(line, "duplicate-requirement",
                                    f"{rid} is defined again (first on line {defined[rid]}); renumber one"))
            continue
        defined[rid] = line
        quotes = QUOTE.findall(normalize(item))
        if not quotes and not AGENT_OWN.search(normalize(item)):
            findings.append(Finding(line, "unquoted", f"{rid} quotes none of the user's words; put the words"
                                    " it traces to in double quotes, or, when the user did not ask for it,"
                                    " mark it (agent's own) so the user sees it is not theirs"))
        for q in quotes:
            if words_span is not None and normalize(q) not in words:
                findings.append(Finding(line, "unquoted", f'{rid} quotes "{q}", which is not verbatim in '
                                        "'The user's words'; quote them exactly or add what the user said there"))

    plan_span = find_section(secs, "plan")
    rows = table_rows(lines, plan_span) if plan_span else []
    cols = None
    if rows:
        header = rows[0][1]
        cols = (column(header, "slice"), column(header, "req"), column(header, "real"), column(header, "accept"))
    if not rows or cols is None or None in cols or len(rows) < 2:
        findings.append(Finding(plan_span[0] if plan_span else 1, "no-plan",
                                "no Plan table with a row per slice; " + FORMAT_HINT))
        rows = []
    real_for: dict[str, list[str]] = {}
    for line, cells in rows[1:]:
        c_slice, c_req, c_real, c_acc = cols
        cell = lambda n: cells[n] if n < len(cells) else ""  # noqa: E731
        name = cell(c_slice) or f"the row on line {line}"
        ids = REQ_ID.findall(cell(c_req))
        unknown = [r for r in ids if r not in defined]
        if not ids or unknown:
            what = f"names {', '.join(unknown)}, not defined under Requirements" if unknown else "names no requirement"
            findings.append(Finding(line, "slice-no-requirement",
                                    f"{name} {what}; every slice proves at least one R<n> from the list"))
        real = cell(c_real).lower()
        if real not in ("yes", "no"):
            findings.append(Finding(line, "bad-real", f"{name}: Real is {cell(c_real)!r}; write yes (runs on "
                                    "the real target) or no (fixtures only)"))
        elif real == "yes":
            for r in ids:
                real_for.setdefault(r, []).append(name)
        m = CODE.search(cell(c_acc))
        if not m or TRIVIAL.match(m.group(1)):
            got = f"`{m.group(1)}` passes whatever the code does" if m else "has no command in backticks"
            findings.append(Finding(line, "trivial-accept", f"{name}: Accept {got}; name a command that fails "
                                    "now and passes once the slice is built"))

    for rid, line in defined.items():
        if rows and rid not in real_for:
            findings.append(Finding(line, "no-real-slice", f"{rid} has no slice with Real = yes; add one that "
                                    "runs on the real target, or ask the user how it can be checked"))

    return sorted(findings, key=lambda f: (f.line, f.rule))


def agents_own(text: str) -> list[str]:
    """The requirements marked as the agent's own: the user did not state them."""
    lines = text.splitlines()
    span = find_section(sections(lines), "requirements")
    return [rid for rid, _, item in requirements(lines, span) if AGENT_OWN.search(normalize(item))] if span else []


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="spec_check.py",
        description="Check that a spec's requirements quote the user and its slice plan can prove them.",
        epilog="example:\n  python3 spec_check.py tasks/SPEC-EXPORT.md\n\n"
               "exit 0 every spec passes, 1 a finding (path:line: rule: message), 2 usage or unreadable file",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("specs", nargs="+", metavar="SPEC", help="spec files to check")
    p.add_argument("--json", action="store_true", help="write one JSON object to stdout")
    p.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    args = p.parse_args(argv)

    results = []
    for path in args.specs:
        try:
            text = Path(path).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as e:
            print(f"spec_check: cannot read {path}: {e}; pass the path of a spec markdown file", file=sys.stderr)
            return 2
        lines = text.splitlines()
        secs = sections(lines)
        req_span = find_section(secs, "requirements")
        plan_span = find_section(secs, "plan")
        results.append({
            "path": path,
            "requirements": len(requirements(lines, req_span)) if req_span else 0,
            "slices": max(len(table_rows(lines, plan_span)) - 1, 0) if plan_span else 0,
            "findings": check(text),
            "agents_own": agents_own(text),
        })

    ok = not any(r["findings"] for r in results)
    if args.json:
        print(json.dumps({"ok": ok, "files": [
            {**r, "ok": not r["findings"], "findings": [vars(f) for f in r["findings"]]} for r in results]}))
    else:
        for r in results:
            if not r["findings"]:
                print(f"ok  {r['path']} ({r['requirements']} requirements, {r['slices']} slices)")
            for f in r["findings"]:
                print(f"{r['path']}:{f.line}: {f.rule}: {f.message}")
            if r["agents_own"]:
                print(f"agent's own: {r['path']}: {', '.join(r['agents_own'])} - the user did not state these;"
                      " they need the user's yes with the spec")
    return 0 if ok else 1


if __name__ == "__main__":
    if sys.platform == "win32":  # the console code page is not UTF-8; quotes often are curly
        for _stream in (sys.stdout, sys.stderr):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
