#!/usr/bin/env python3
"""Move finished items from the live board to its completed file, shape intact.

EXECUTE this script; do not read it into context.

    board_graduate.py BOARD.md COMPLETED.md REF [REF ...] --by NAME [--outcome TEXT] [--dry-run]
    board_graduate.py BOARD.md COMPLETED.md --state STATE --by NAME [--outcome TEXT] [--dry-run]

Each named item (a story, feature or epic), or with --state every item whose State
equals STATE, moves together with every item under it (by its Parent chain). The
items are cut from the board with their bodies and blocks exactly as written and
placed at the top of the completed file's `# SWEEP-IN` section, newest first. One
closing line is appended to each: `- Graduated <date> by <name>: <outcome>` (outcome
"delivered" unless --outcome says otherwise, for example "descoped by STORY-X").

Every moved item must have its title box ticked: a story by
`board_state.py ... Closed --tick`, a feature or epic by hand on the user's word.
A story moves as soon as it closes: references to it from the live board (its open
feature's criteria, a later story's predecessor line) resolve in the completed file.
A feature or epic moves once ticked, with whatever is still under it. The move is
refused, with both files untouched, when an item is not on the board, is unticked,
or the move would add a lint error to the board. The completed file is written first
and the board second; if the board write fails, the completed file is restored.

Exit 0 moved (or, with --dry-run, would move); 1 refused, including an empty --state or
one matching no item; 2 usage error, a symlinked file, a file that cannot be read or
written, or a file another writer changed during the run. No lock: a board has one writer.
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import board_lint
import board_state

SWEEP_IN_RE = re.compile(r"^#\s+SWEEP-IN\s*$")
SECTION_END_RE = re.compile(r"^(#\s|---\s*$)")  # the next H1 or a section rule
ANY_HEADING_RE = re.compile(r"^#{1,6}\s")


class GraduateError(ValueError):
    """The move was refused; both files are left as they were."""


def item_spans(text):
    """{ref: (start, end)} line indexes (end exclusive) of every item, fence-aware.

    An item runs from its heading to the line before the next item heading, or the
    next heading at its own level or above, or the end of the file. A subheading
    inside the item (`#### Notes` under a `###` story) travels with it, and so do its
    trailing blank lines and `---` rule."""
    lines = text.splitlines(keepends=True)
    items, _ = board_lint.parse(text)
    fenced = set()
    for it in items:
        for block in it.blocks.values():
            if block["end"]:
                fenced.update(range(block["line"], block["end"]))
    heads = [(i, level(raw), bool(board_lint.HEADING_RE.match(raw))) for i, raw in enumerate(lines)
             if i not in fenced and ANY_HEADING_RE.match(raw)]
    spans = {}
    for it in items:
        start = it.line - 1
        own = level(lines[start])
        ends = [i for i, lvl, is_item in heads if i > start and (is_item or lvl <= own)]
        spans[it.ref] = (start, ends[0] if ends else len(lines))
    return items, lines, spans


def level(raw):
    """A markdown heading's level: the count of its leading `#`."""
    return len(raw) - len(raw.lstrip("#"))


def with_descendants(items, chosen):
    """`chosen` plus every item whose Parent chain leads to one of them, in board order."""
    by_ref = {it.ref.upper(): it for it in items}
    picked = {it.ref.upper() for it in chosen}
    grew = True
    while grew:  # one pass per level of the hierarchy; ends when a pass adds nothing
        grew = False
        for it in items:
            parent = (it.parent or "").strip().upper()
            if parent in picked and it.ref.upper() not in picked:
                picked.add(it.ref.upper())
                grew = True
    return sorted((by_ref[r] for r in picked), key=lambda it: it.line)


def pick(items, refs, state):
    """The items to move, in board order, each with everything under it."""
    if state is not None:
        chosen = [it for it in items if (it.state or "").strip() == state.strip()]
    else:
        chosen = []
        for ref in refs:
            norm = ref.strip().upper()
            matches = [it for it in items if it.ref.upper() == norm] or board_lint.find_stories(items, ref)
            if len(matches) != 1:
                raise GraduateError(f"{ref.strip()} is {'not on' if not matches else 'ambiguous on'} the board")
            chosen.append(matches[0])
    return with_descendants(items, chosen)


def trim_tail(chunk):
    """A story's lines without the blank lines and `---` rule that close it."""
    while chunk and (not chunk[-1].strip() or chunk[-1].strip() == "---"):
        chunk = chunk[:-1]
    return chunk


def graduate(board_text, completed_text, refs, by, outcome, now, state=None):
    """Return (new_board, new_completed, moved_refs). Raise GraduateError to refuse."""
    by = board_state.check_value("--by", by)
    outcome = board_state.check_value("--outcome", outcome)
    if state is not None:  # an empty value would select every item with no State line
        state = board_state.check_value("--state", state)
    items, lines, spans = item_spans(board_text)
    chosen = pick(items, refs, state)
    if not chosen:
        raise GraduateError(f"no item has State {state.strip()!r}" if state is not None else "no item named")
    unticked = [it.ref for it in chosen if not it.done]
    if unticked:
        raise GraduateError(f"{', '.join(unticked)} not ticked; close each against its boxes first (a story "
                            "with board_state.py BOARD STORY Closed --tick --by NAME, a feature or epic by "
                            "ticking its title box on the user's word)")
    # Each item closes against its own boxes: every box ticked, or an EXCEPTION for the rest.
    open_at = {f[1] for f in board_lint.check(items, [], other=board_lint.parse(completed_text)[0])
               if f[2] in ("done-without-exception", "done-with-open-boxes")}
    unfinished = [it.ref for it in chosen if it.line in open_at]
    if unfinished:
        raise GraduateError(f"{len(unfinished)} of the {len(chosen)} item(s) have open boxes and no EXCEPTION: "
                            f"{', '.join(unfinished)}. Tick each box that passed and add an EXCEPTION for the "
                            "rest (references/start-end.md, \"Closing an item\"), or name only the other items")

    nl = "\r\n" if "\r\n" in board_text else "\n"
    date = now.astimezone(timezone.utc).strftime("%Y-%m-%d")
    moved_blocks, cut = [], set()
    for it in chosen:
        start, end = spans[it.ref]
        cut.update(range(start, end))
        body = trim_tail(lines[start:end])
        if body and not body[-1].endswith(("\n", "\r")):
            body[-1] += nl
        moved_blocks.append(body + [nl, f"- Graduated {date} by {by}: {outcome}{nl}", nl, f"---{nl}", nl])

    kept = [raw for i, raw in enumerate(lines) if i not in cut]
    if any(spans[it.ref][1] == len(lines) for it in chosen):
        kept = trim_tail(kept) + [nl]  # the board's last story left: drop the rule left dangling
    new_board = "".join(kept)

    target = completed_text.splitlines(keepends=True)
    fenced, inside = set(), False
    for i, raw in enumerate(target):
        if raw.lstrip().startswith("```"):
            inside = not inside
            fenced.add(i)
        elif inside:
            fenced.add(i)
    found = [i for i, raw in enumerate(target) if i not in fenced and SWEEP_IN_RE.match(raw)]
    if not found:
        raise GraduateError("the completed file has no `# SWEEP-IN` section; seed it from the vault "
                            "template or add the heading")
    if len(found) > 1:
        raise GraduateError(f"the completed file has {len(found)} `# SWEEP-IN` headings; keep one")
    heading = found[0]
    at = len(target)
    for i in range(heading + 1, len(target)):
        if i not in fenced and (board_lint.HEADING_RE.match(target[i]) or SECTION_END_RE.match(target[i])):
            at = i
            break
    # Newest first: the stories go at the top of the section, after its intro text.
    if at > 0 and target[at - 1].strip():
        target.insert(at, nl)
        at += 1
    insert = [line for block in moved_blocks for line in block]
    new_completed = "".join(target[:at] + insert + target[at:])
    archived_before = board_lint.parse(completed_text)[0]
    archived_after = board_lint.parse(new_completed)[0]
    before = {it.ref for it in archived_before}
    after = [it.ref for it in archived_after]
    if sorted(set(after) - before) != sorted(it.ref for it in chosen) or len(after) != len(set(after)):
        raise GraduateError("the completed file would not hold each story exactly once; "
                            "check it for a story already there or an unclosed fence")
    # References into the completed file resolve, so a move adds an error only when
    # something still on the board needs what left in a way the archive cannot answer.
    added = board_state.new_errors(items, board_lint.parse(board_text)[1], new_board,
                                   archived_before, archived_after)
    if added:
        raise GraduateError(f"moving {', '.join(it.ref for it in chosen)} would add lint error(s) to the "
                            f"board: {', '.join(added)}; run board_lint.py on the board to see them, "
                            "fix them, then move again")
    # Nothing enters the archive broken: an item closed with an open Definition of Done
    # box and no EXCEPTION, say, is fixed on the board before it moves.
    live_after = board_lint.parse(new_board)[0]

    def blocking(findings):
        # Errors, plus a ticked item with an open box: it closes against its boxes or an EXCEPTION.
        return Counter(f[2] for f in findings if f[0] == "error" or f[2] == "done-with-open-boxes")
    before_codes = blocking(board_lint.check(archived_before, [], other=items, archive=True))
    after_codes = blocking(board_lint.check(*board_lint.parse(new_completed), other=live_after, archive=True))
    carried = sorted(code for code, n in after_codes.items() if n > before_codes.get(code, 0))
    if carried:
        raise GraduateError(f"{', '.join(it.ref for it in chosen)} would carry lint error(s) into the "
                            f"completed file: {', '.join(carried)}; fix them on the board (the items' own findings "
                            "in board_lint.py BOARD; a closed item needs every box ticked or an EXCEPTION), "
                            "then move again")
    return new_board, new_completed, [it.ref for it in chosen]


def read(path):
    with open(path, encoding="utf-8", newline="") as fh:
        return fh.read()


def main(argv=None):
    ap = argparse.ArgumentParser(description="Move finished items from the board to its completed file.")
    ap.add_argument("board", help="the live board, user-stories.md")
    ap.add_argument("completed", help="the completed file, user-stories-completed.md")
    ap.add_argument("stories", nargs="*", help="refs to move, each a story, feature or epic, e.g. FEATURE-NNNN02")
    ap.add_argument("--state", help="move every item whose State equals this value instead")
    ap.add_argument("--by", required=True, help="who moved them, written into the closing line")
    ap.add_argument("--outcome", default="delivered", help="how they ended (default: delivered)")
    ap.add_argument("--dry-run", action="store_true", help="say what would move; write nothing")
    a = ap.parse_args(argv)
    if bool(a.stories) == (a.state is not None):
        ap.error("name the stories to move, or give --state, not both")
    paths = []
    for name in (a.board, a.completed):
        if Path(name).is_symlink():
            print(f"error: {name} is a symlink; pass the file itself", file=sys.stderr)
            return 2
        paths.append(Path(name).resolve())
    board_path, completed_path = paths
    try:
        board_text, completed_text = read(board_path), read(completed_path)
    except (OSError, UnicodeDecodeError) as exc:
        print(f"error: cannot read: {exc}", file=sys.stderr)
        return 2
    try:
        new_board, new_completed, moved = graduate(board_text, completed_text, a.stories, a.by, a.outcome,
                                                   datetime.now(timezone.utc), a.state)
    except (GraduateError, board_state.StateError) as exc:
        print(shown(f"refused: {exc}; both files are unchanged"), file=sys.stderr)
        return 1
    refs = shown(", ".join(moved))
    if a.dry_run:
        print(f"would move {len(moved)}: {refs}")
        return 0
    try:
        unchanged_since_read(completed_path, completed_text)
        unchanged_since_read(board_path, board_text)
        board_state.write_atomic(completed_path, new_completed)
    except (OSError, UnicodeDecodeError) as exc:
        print(f"error: cannot write {completed_path.name}: {exc}; both files are unchanged", file=sys.stderr)
        return 2
    try:
        unchanged_since_read(board_path, board_text)
        board_state.write_atomic(board_path, new_board)
    except BaseException as exc:  # an interrupt here too must not leave the items in both files
        try:
            board_state.write_atomic(completed_path, completed_text)
        except OSError as restore_exc:
            print(f"error: cannot write {board_path.name}: {exc!r}; restoring {completed_path.name} also "
                  f"failed: {restore_exc}. {completed_path.name} now holds {refs} while the board "
                  "still does too; delete them from its SWEEP-IN by hand", file=sys.stderr)
            return 2
        if not isinstance(exc, (OSError, UnicodeDecodeError)):
            raise
        print(f"error: cannot write {board_path.name}: {exc}; {completed_path.name} was restored, "
              "both files are unchanged", file=sys.stderr)
        return 2
    print(f"moved {len(moved)} to {completed_path.name} SWEEP-IN: {refs}")
    return 0


def unchanged_since_read(path, text):
    """Raise OSError when another writer changed `path` after this run read it."""
    if read(path) != text:
        raise OSError(f"{path.name} changed while this run held it; rerun to move from the current file")


def shown(text):
    """`text` with control and format characters escaped, safe to print to a terminal."""
    return "".join(c if c.isprintable() else repr(c)[1:-1] for c in text)


if __name__ == "__main__":
    if sys.platform == "win32":  # the console code page is not UTF-8; board text often is
        for _stream in (sys.stdout, sys.stderr):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
