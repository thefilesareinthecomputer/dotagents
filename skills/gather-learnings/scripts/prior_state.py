#!/usr/bin/env python3
"""The last known state of what today's notes and today's learnings entry name, read from
the vault's markdown.

Two reads, both plain scans of the vault's top-level `*.md` files, split into sections at
their headings (fenced code is not scanned for headings):

  work items  Every work-item id named in today's `notes-*` sections is searched for across
              every note, by section text. The latest mention before today in each note is
              the state today's claim is checked against, whichever file it sits in.

  learnings   Each `###` subsection of today's learnings entry is matched against the older
              learnings subsections that share its identifiers: work items, backticked
              identifiers and `ABC-123` codes, as exact text matches. Each hit is a
              supersession candidate to read, never a verdict. The authored notes that name
              the same identifiers are listed too, as correction targets.

Exact identifiers only. A claim phrased two ways with no shared identifier is not found
here, and the walk still has to catch it. No graph, index or database is needed or read.

    python3 prior_state.py <vault> [--today YYYY-MM-DD] [--top N]
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from pathlib import Path

import vault_patterns as vp      # the skill's own copy, beside this script

LEARNINGS = 'notes-learnings'
DATE = re.compile(r'(\d{4}-\d{2}-\d{2})')
CODE = re.compile(r'\b[A-Z]{2,}-\d+\b')
TICKED = re.compile(r'`([^`\n]+)`')
FENCE = re.compile(r'^\s*(`{3,}|~{3,})')
HEADING = re.compile(r'^(#{1,6})\s+(.*?)\s*$')
# The vault's contract files are not notes.
CONTRACT = ('AGENTS.md', 'CLAUDE.md')
NOT_AUTHORED = ('notes-', 'code-', 'docs-', 'user-stories', 'user-runsheet', 'index', 'log')


def identifier_like(term: str) -> bool:
    """A backticked span worth searching for: it has a separator, a digit or an inner
    capital. `main` and `overwrite` match half the corpus; `username_key` does not."""
    return (len(term) >= 4 and (re.search(r'[_./<>@\d-]', term) is not None
                                or re.search(r'[a-z][A-Z]', term) is not None))


def terms_of(text: str) -> tuple[set, set]:
    items = vp.work_item_ids(text)
    other = {t for t in TICKED.findall(text) if identifier_like(t)}
    other |= {c for c in CODE.findall(text) if c not in items}
    return items, other


def section_date(hit: dict) -> str:
    """A hit's date: its own doc_date, else the dated H2 in its heading path. Only the
    dated `notes-*` logs have one; any other note is a current-state document whose
    doc_date is a note-level stamp, so it is treated as undated."""
    if not hit.get('note_id', '').startswith('notes-'):
        return ''
    if hit.get('doc_date'):
        return hit['doc_date']
    m = DATE.search(hit.get('heading_path', ''))
    return m.group(1) if m else ''


def is_subsection(hit: dict) -> bool:
    return hit.get('heading_path', '').count(' > ') == 2


def sections_of(path: Path) -> list[dict]:
    """A note's sections, one per heading outside fences: note_id, heading_path (the
    headings above it joined with ' > '), lines ('start-end', the section and its children),
    and its own text up to its first child heading. A frontmatter block is skipped."""
    lines = path.read_text(encoding='utf-8').splitlines()
    start = 0
    if lines[:1] == ['---'] and '---' in lines[1:]:
        start = lines.index('---', 1) + 1
    heads, fence = [], None
    for i in range(start, len(lines)):
        f = FENCE.match(lines[i])
        if f:
            if fence is None:
                fence = f.group(1)[0]
            elif f.group(1)[0] == fence:
                fence = None
            continue
        m = None if fence else HEADING.match(lines[i])
        if m:
            heads.append((i + 1, len(m.group(1)), m.group(2)))
    out, stack = [], []
    for n, (line, level, title) in enumerate(heads):
        while stack and stack[-1][0] >= level:
            stack.pop()
        stack.append((level, title))
        end = next((h[0] - 1 for h in heads[n + 1:] if h[1] <= level), len(lines))
        own_end = heads[n + 1][0] - 1 if n + 1 < len(heads) else len(lines)
        out.append({'note_id': path.stem, 'heading_path': ' > '.join(t for _, t in stack),
                    'lines': f'{line}-{end}', 'section_id': f'{path.stem}:{line}',
                    'text': '\n'.join(lines[line - 1:min(own_end, end)])})
    return out


def load_sections(vault: Path) -> list[dict]:
    """Every section of every note in the vault folder, in file order."""
    return [s for p in sorted(vault.glob('*.md'))
            if p.name not in CONTRACT and p.is_file() and not p.is_symlink()
            for s in sections_of(p)]


def mentions(sections: list[dict], term: str, word: bool = False) -> list[dict]:
    """Sections whose own text holds the term, case-insensitively. A work-item id matches
    as a whole token, so STORY-12 does not match STORY-123. A section's own text stops at
    its first child heading, so a term in an H2 title does not match every subsection."""
    pat = re.compile((r'(?<![\w-])' + re.escape(term) + r'(?![\w-])') if word else re.escape(term),
                     re.IGNORECASE)
    return [h for h in sections if pat.search(h['text'])]


def work_item_state(sections: list[dict], wid: str, today: str) -> list:
    """The latest mention before today in each note, newest first."""
    latest: dict = {}
    for m in mentions(sections, wid, word=True):
        d = section_date(m)
        if d and d >= today:
            continue
        if m['note_id'] not in latest or d > section_date(latest[m['note_id']]):
            latest[m['note_id']] = m
    return sorted(latest.values(), key=section_date, reverse=True)


def deepest(pairs: list) -> list:
    """Drop a hit whose child section in the same note is also a hit."""
    paths = {(h['note_id'], h['heading_path']) for h, _ in pairs}
    return [(h, s) for h, s in pairs
            if not any(n == h['note_id'] and p.startswith(h['heading_path'] + ' > ')
                       for n, p in paths)]


def learnings_candidates(sections: list[dict], text: str, today: str) -> tuple[list, list]:
    """(older learnings subsections, authored-note sections) sharing an identifier with
    one subsection of today's entry, each as (hit, shared terms), most shared first."""
    items, other = terms_of(text)
    found: dict = {}
    for wid in items:
        for m in mentions(sections, wid, word=True):
            found.setdefault(m['section_id'], (m, set()))[1].add(wid)
    for term in other:
        for h in mentions(sections, term):
            found.setdefault(h['section_id'], (h, set()))[1].add(f'`{term}`')

    older, authored = [], []
    for hit, shared in found.values():
        note = hit['note_id']
        if note == LEARNINGS and is_subsection(hit) and section_date(hit) < today:
            older.append((hit, shared))
        elif not note.startswith(NOT_AUTHORED) and not note.endswith(('decisions', 'glossary')):
            authored.append((hit, shared))
    rank = lambda p: (len(p[1]), section_date(p[0]))
    return (sorted(older, key=rank, reverse=True),
            sorted(deepest(authored), key=rank, reverse=True))


CITED = re.compile(r'(\d{4}-\d{2}-\d{2}) entry')


def cited_entries(vault: Path, text: str, today: str) -> list[dict]:
    """Older learnings entries a subsection cites by date ("the 2026-09-11 entry"). A cited
    entry is related by the author's own reference, whether or not it shares an identifier."""
    dates = {d for d in CITED.findall(text) if d < today}
    path = vault / f'{LEARNINGS}.md'
    if not dates or not path.is_file():
        return []
    return [s for s in vp.date_sections(path, loose=True) if s['date'] in dates]


def subsections(body: str) -> list[tuple[str, str]]:
    out, head, buf = [], None, []
    for line in body.splitlines():
        if line.startswith('### '):
            if head:
                out.append((head, '\n'.join(buf)))
            head, buf = line[4:].strip(), []
        elif head:
            buf.append(line)
    if head:
        out.append((head, '\n'.join(buf)))
    return out


def where(hit: dict) -> str:
    return f'{hit["note_id"]} L{hit["lines"]}  {hit["heading_path"]}'


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('vault', help='the target vault folder')
    ap.add_argument('--today', help='YYYY-MM-DD; pin today for a repeatable run')
    ap.add_argument('--top', type=int, default=5, help='candidates listed per subsection')
    args = ap.parse_args(argv)

    vault = Path(args.vault).expanduser()
    if not vault.is_dir():
        print(f'ERROR: {vault} is not a folder; pass the vault folder that holds the notes-*.md files',
              file=sys.stderr)
        return 2
    today = args.today or dt.date.today().isoformat()
    learnings = vault / f'{LEARNINGS}.md'
    entries = [s for s in vp.date_sections(learnings, loose=True)
               if s['date'] == today] if learnings.is_file() else []
    sections = load_sections(vault)

    ids: dict = {}
    for path in vp.corpus(vault, 'notes'):
        for s in vp.date_sections(path, loose=True):
            if s['date'] == today:
                for wid in vp.work_item_ids(s['body']):
                    ids.setdefault(wid, set()).add(path.name)

    print(f'work items named in notes-* sections dated {today} ({len(ids)}): '
          f'latest mention before today, per note')
    for wid in sorted(ids):
        state = work_item_state(sections, wid, today)
        print(f'  {wid}  (named today in {", ".join(sorted(ids[wid]))})')
        for m in state[:args.top]:
            print(f'      {section_date(m) or "current":<10}  {where(m)}')
        if not state:
            print('      no earlier mention')
    if not entries:
        print(f'\nno learnings entry dated {today} yet; rerun after it is written')
        return 0
    print(f'\nsupersession candidates for the {today} learnings entry '
          f'(read each; mark only what today changes):')
    for entry in entries:
        for head, text in subsections(entry['body']):
            older, authored = learnings_candidates(sections, f'{head}\n{text}', today)
            print(f'  ### {head}')
            for hit, shared in older[:args.top]:
                print(f'      {section_date(hit)}  L{hit["lines"]}  '
                      f'{hit["heading_path"].split(" > ")[-1]}  shared: {", ".join(sorted(shared))}')
            if not older:
                print('      no older learnings subsection shares an identifier')
            for s in cited_entries(vault, text, today):
                print(f'      cited: L{s["start"]}-{s["end"]}  {s["body"].splitlines()[0]}')
            for hit, shared in authored[:3]:
                print(f'      authored: {where(hit)}  shared: {", ".join(sorted(shared))}')
    return 0


if __name__ == '__main__':
    if sys.platform == 'win32':  # the console code page is not UTF-8; note text often is
        for _stream in (sys.stdout, sys.stderr):
            _stream.reconfigure(encoding='utf-8', errors='replace')
    raise SystemExit(main())
