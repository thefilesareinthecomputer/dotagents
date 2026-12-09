#!/usr/bin/env python3
"""Claims audit for wrap-up: list the status claims a session wrote, then hold the close until each
one is verified, fixed or rewritten.

  claims.py extract [--repo PATH] [--base REV] [--split DIR]   the claims, as JSON on stdout; --split
                  also writes them as batches, DIR/claims-1.json and on, one per auditor
  claims.py check VERDICTS-1.json [VERDICTS-2.json ...] [--follow-up FILE] [--repo PATH] [--base REV]
                  [--resolutions FILE] [--claims FILE] [--unrecorded 'accepted: <ruling>']
                  (one verdicts file per batch, at most MAX_AUDITORS; one follow-up file)
  claims.py pushed [--repo PATH] < pre-push lines       the git pre-push check (hooks/dispatch runs it)

`pushed` reads git's pre-push lines (`<local ref> <local sha> <remote ref> <remote sha>`) and, for each
ref being pushed, lists the claims committed since the last audit that it did not settle. Any such
claim has no verdict, so the push is refused (exit 1) until the audit runs and its report is
committed. The starting commit and the settled claims are read from the report exactly as `extract`
reads them (`resolve_start`), so the two never disagree, and a claim the push refuses is always one
the next audit lists. A repo with no committed report has not taken up the audit and is not checked.

The report records the commit `check` ran at and the ids of the claims it settled that were not yet
committed. Counting from there means a claim written after `check`, whether it lands in the
report's own commit or before a hand edit of the report, still has no verdict.

A claim is an added or changed line, in tasks/**/*.md, README.md or docs/SPEC.md, that is a checked
box, a `Status:` line, says built, done, shipped, fixed, merged, landed, passes, passed, verified,
complete or completed, or sits under a heading that says built, done, shipped or status. Lines inside fenced code, headings,
and lines that only moved (the same text was removed elsewhere in the diff) are not claims. Dated
records (tasks/reviews, tasks/supervisor, tasks/lessons, tasks/research) are not scanned.

The base is --base, else the commit that recorded the last claims report (tasks/reviews/claims-latest.md),
else where HEAD meets its upstream. So every claim is audited once, whether or not it was pushed.

VERDICTS.json is the auditor's own file, passed unedited: a list of {"id", "file", "line", "verdict":
"confirmed"|"partial"|"false"|"not-a-claim", "evidence"}. What the session did about a partial or false claim goes
in a second file, `--resolutions`: a list of {"id", "resolution"}, the resolution being "fixed: <what
changed>", "downgraded" (the line was rewritten to say it is not done) or "accepted: <the user's
ruling>" (asked in wrap-up's one question). A resolution inside the auditor's file, or a verdict or
evidence inside the resolutions file, fails the check. `check` re-extracts the claims and fails when a
claim has no verdict, a verdict has no evidence, a partial or false claim is unresolved, or a
downgraded claim's line still reads the same. A line rewritten in place by a fix or a downgrade needs
no second verdict: the resolved verdict's file and line cover it (`--claims`, the extract output the
auditor was given, fills them in when the auditor's file does not echo them). `check` also refuses an
auditor's file whose sha256 the station's auditor_verdict_record.py hook did not record when the
auditor stopped (RECORDS below), unless `--unrecorded 'accepted: <the user's ruling>'` is passed; the
ruling goes into the report. On a pass it writes
tasks/reviews/claims-latest.md (evidence cut to 300 characters, and the sha256 of the auditor's file)
and prints its path.

The session no longer retypes verdicts, but nothing here proves who wrote the auditor's file: that
needs a record the harness writes, which no part of this script has. Claims made only in chat are
out of reach; the Stop hook covers job results.

Exit 0 pass (or no claims), 1 findings, 2 usage or git error, 3 tasks/ is gitignored so its claims
were not scanned (said on stderr). Stdlib only, Python 3.9 or newer.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

SKIP_DIRS = ("tasks/reviews/", "tasks/supervisor/", "tasks/lessons/", "tasks/research/")
WORDS = re.compile(r"\b(built|done|shipped|fixed|merged|landed|passes|passed|verified|complete|completed)\b", re.I)
HEADING_WORDS = re.compile(r"\b(built|done|shipped|status)\b", re.I)
STATUS_LINE = re.compile(r"^\W*status\b.*:", re.I)      # a spec's own statement of its state
ZERO_SHA = re.compile(r"^0+$")
SHA = re.compile(r"^[0-9a-f]{40}([0-9a-f]{24})?$")
HEAD_LINE = re.compile(r"\bHEAD ([0-9a-f]{7,64})\b")
COVERED_LINE = re.compile(r"^Covered claim ids:(.*)$", re.M)
CHECKED = re.compile(r"^\s*[-*+]\s*\[[xX]\]")
FENCE = re.compile(r"^\s*(```|~~~)")
HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")
VERDICTS = {"confirmed", "partial", "false", "not-a-claim"}   # not-a-claim: the auditor's ruling that a line
                                                              # the word rules picked up states no checkable status
REPORT = "tasks/reviews/claims-latest.md"
# One auditor reads BATCH claims; at most MAX_AUDITORS run together. 20 keeps one auditor to a few
# minutes; 6 covers 120 claims at that size, past which each batch grows rather than adding auditors.
BATCH, MAX_AUDITORS = 20, 6
# Written by the station's auditor_verdict_record.py hook when a claims-auditor subagent stops: one JSON
# line per verdict file, with its sha256. It is the one record of an audit the session did not write.
RECORDS = (Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")
           / "agent-hooks" / "claims-auditor.log")
EVIDENCE_CAP = 300


class Usage(Exception):
    pass


def git(repo: Path, *args: str) -> str:
    p = subprocess.run(["git", "-c", "core.quotePath=false", "-C", str(repo), *args],
                       capture_output=True, encoding="utf-8", errors="replace", timeout=60)
    if p.returncode:
        raise Usage(f"git {' '.join(args)} failed: {p.stderr.strip() or p.returncode}")
    return p.stdout


def tasks_ignored(repo: Path) -> bool:
    """True when the repo gitignores tasks/ (the rule for public repos), so git cannot diff its claims."""
    p = subprocess.run(["git", "-C", str(repo), "check-ignore", "-q", "tasks/"], capture_output=True, timeout=30)
    if p.returncode not in (0, 1):
        raise Usage(f"git check-ignore failed: {p.stderr.decode(errors='replace').strip() or p.returncode}")
    return p.returncode == 0


def in_scope(path: str) -> bool:
    if path in ("README.md", "docs/SPEC.md"):
        return True
    return path.startswith("tasks/") and path.endswith(".md") and not path.startswith(SKIP_DIRS)


def resolve_base(repo: Path, base: str | None, rev: str = "HEAD") -> str:
    if base:
        return git(repo, "rev-parse", "--verify", base + "^{commit}").strip()
    last = git(repo, "log", "-1", "--format=%H", rev, "--", REPORT).strip()
    if last:
        return last
    try:
        return git(repo, "merge-base", "HEAD", "@{upstream}").strip()
    except Usage:
        raise Usage("no earlier claims report and no upstream branch to start from; pass --base <commit>")


def report_mark(repo: Path, rev: str) -> tuple[str, frozenset] | None:
    """Where the claims report at commit `rev` says the next audit starts: the commit `check` ran at,
    and the ids of the claims it settled that were not committed yet. None when `rev` has no report,
    the report was written before it recorded this, or the commit it names is not in `rev`'s history."""
    p = subprocess.run(["git", "-C", str(repo), "show", f"{rev}:{REPORT}"], capture_output=True, timeout=60)
    if p.returncode:
        return None
    text = p.stdout.decode("utf-8", errors="replace")
    head, covered = HEAD_LINE.search(text), COVERED_LINE.search(text)
    if not head or not covered:
        return None
    known = subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", head.group(1), rev],
                           capture_output=True, timeout=60)
    if known.returncode:
        return None
    return git(repo, "rev-parse", "--verify", head.group(1) + "^{commit}").strip(), frozenset(covered.group(1).split())


def resolve_start(repo: Path, base: str | None, rev: str = "HEAD") -> tuple[str, frozenset]:
    """The commit to diff from and the claim ids already settled. With no --base, both come from the
    report at `rev`: the commit its `check` ran at, and the claims settled then. Counting from that
    commit, not from the commit that recorded the report, is what keeps a claim written after `check`
    (in the report's own commit, or before a hand edit of the report) from counting as audited. A
    report without that record falls back to the commit that recorded it."""
    if not base:
        mark = report_mark(repo, rev)
        if mark:
            return mark
    return resolve_base(repo, base, rev), frozenset()


def context(lines: list[str]) -> tuple[set[int], dict[int, str]]:
    """Line numbers (1-based) inside fenced code, and the nearest heading above each line."""
    fenced, heading, inside, current = set(), {}, False, ""
    for n, line in enumerate(lines, 1):
        if FENCE.match(line):
            inside = not inside
            fenced.add(n)
            continue
        if inside:
            fenced.add(n)
        elif line.startswith("#"):
            current = line
        heading[n] = current
    return fenced, heading


LIST_MARK = re.compile(r"^(?:[-*+]|\d+[.)])\s+(?!\[[ xX]\])")   # a bullet or item number, not a checkbox
SENTENCE_END = re.compile(r"(?<=[.!?;])\s+")


def assertion(text: str) -> str:
    """What a line asserts, without the list marker or item number in front of it, so renumbering a
    list or changing a bullet leaves it the same claim. A checkbox stays: ticking one is a new claim."""
    return LIST_MARK.sub("", text.strip(), count=1)


def sentences(text: str) -> list[str]:
    return [s for s in SENTENCE_END.split(assertion(text)) if s.strip()]


def claim_id(path: str, text: str) -> str:
    return hashlib.sha1(f"{path}\0{assertion(text)}".encode()).hexdigest()[:12]


def lines_of(repo: Path, path: str, head: str | None) -> list[str] | None:
    """A file's lines in the working tree, or at commit `head`; None when it is not a file there."""
    if head is None:
        file = repo / path
        return file.read_text(encoding="utf-8", errors="replace").splitlines() if file.is_file() else None
    p = subprocess.run(["git", "-C", str(repo), "show", f"{head}:{path}"], capture_output=True, timeout=60)
    return p.stdout.decode("utf-8", errors="replace").splitlines() if p.returncode == 0 else None


def extract(repo: Path, base: str, head: str | None = None) -> list[dict]:
    """The claims added between `base` and the working tree, or between `base` and commit `head`."""
    added: dict[str, list[tuple[int, str, int]]] = {}
    removed: set[str] = set()               # what removed lines asserted, anywhere in the diff
    # The sentences removed in each hunk. An in-place edit removes and adds in one hunk, so only a
    # sentence from the added line's own hunk counts as already said; one removed elsewhere (a
    # finished item moved out) must not hide a new claim's "Done." in an unrelated line.
    old_sentences: dict[int, set[str]] = {}
    hunk = 0
    diff = git(repo, "diff", "-M", "-U0", "--no-color", "--no-ext-diff", "--no-textconv", base,
               *([head] if head else []), "--", "README.md", "docs/SPEC.md", "tasks")
    path = None
    lineno = 0
    header = False                          # between "diff --git" and the first hunk, +++/--- are headers
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            header, path = True, None
        elif header and line.startswith("+++ "):
            # git adds a tab after a path that holds a space, and quotes one that holds a quote,
            # a backslash or a control character; a quoted name that cannot be read is said, not skipped
            name = line[4:].rstrip("\t")
            if name.startswith('"'):
                try:
                    name = json.loads(name)
                except ValueError:
                    raise Usage(f"cannot read the changed path in the diff line {line[:80]!r}")
            path = name[2:] if name.startswith("b/") else None
        elif (m := HUNK.match(line)):
            header, lineno, hunk = False, int(m.group(1)), hunk + 1
        elif header:
            continue
        elif line.startswith("+") and path:
            added.setdefault(path, []).append((lineno, line[1:], hunk))
            lineno += 1
        elif line.startswith("-"):
            removed.add(assertion(line[1:]))
            old_sentences.setdefault(hunk, set()).update(sentences(line[1:]))
    untracked = "" if head else git(repo, "ls-files", "-z", "--others", "--exclude-standard", "--",
                                    "README.md", "docs/SPEC.md", "tasks")
    for path in filter(None, untracked.split("\0")):
        file = repo / path
        if in_scope(path) and file.is_file() and not file.is_symlink():
            added[path] = [(n, t, 0) for n, t in enumerate(file.read_text(encoding="utf-8", errors="replace")
                                                           .splitlines(), 1)]
    claims = []
    for path in sorted(p for p in added if in_scope(p)):
        lines = lines_of(repo, path, head)
        if lines is None:
            continue
        fenced, heading = context(lines)
        for n, text, at in added[path]:
            body = text.strip()
            under_status = bool(HEADING_WORDS.search(heading.get(n, "")))
            # A moved or renumbered line is not a new claim, unless it moved under a Done, Built or
            # Status heading, which is how a todo item is usually marked done.
            if not body or body.startswith("#") or n in fenced or (assertion(body) in removed and not under_status):
                continue
            # An edited line asserts again only what its new sentences say: a sentence that stood in a
            # removed line was already in the repo, so its claim words do not make the line a claim,
            # and the auditor is told which sentences to rule on.
            new = [s for s in sentences(body) if s not in old_sentences.get(at, set())]
            if not new and not under_status and not CHECKED.match(text):
                continue
            fresh = " ".join(new)
            if CHECKED.match(text) or under_status or WORDS.search(fresh) or (STATUS_LINE.search(body) and new):
                claim = {"id": claim_id(path, body), "file": path, "line": n, "text": body[:400]}
                if new and len(new) < len(sentences(body)):
                    claim["changed"] = [s[:400] for s in new]
                claims.append(claim)
    return claims


def pushed(repo: Path, lines: list[str]) -> tuple[list[dict], str]:
    """The unaudited claims a push would publish, and the commit they are counted from. For each pushed
    ref that holds a claims report: the claims committed since the commit that report's `check` ran at,
    less the claims it settled. A ref whose tree holds no report belongs to a repo that has not taken
    up the audit, and is skipped (one object lookup, whatever the size of the history)."""
    found: list[dict] = []
    seen: set[str] = set()
    since = ""
    for line in lines:
        parts = line.split()
        if not parts:
            continue
        if len(parts) != 4:
            raise Usage(f"not a pre-push line (local ref, local sha, remote ref, remote sha): {line[:80]!r}")
        local = parts[1]
        if ZERO_SHA.match(local):       # a deleted ref publishes nothing
            continue
        if not SHA.match(local):        # git writes a full hex sha here; anything else is not from git
            raise Usage(f"the pre-push line names {local[:60]!r} where a commit sha belongs")
        if subprocess.run(["git", "-C", str(repo), "cat-file", "-e", f"{local}:{REPORT}"],
                          capture_output=True, timeout=60).returncode:
            continue
        base, covered = resolve_start(repo, None, local)
        since = base
        for claim in extract(repo, base, head=local):
            if claim["id"] not in covered and claim["id"] not in seen:
                seen.add(claim["id"])
                found.append(claim)
    return found, since


def read_list(path: Path) -> list[dict]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise Usage(f"cannot read {path}: {exc}")
    if not isinstance(data, list) or not all(isinstance(v, dict) for v in data):
        raise Usage(f"{path} must hold a JSON list of objects")
    return data


def batches(claims: list) -> list[list]:
    """The claims cut into the lists the auditors get, in order: BATCH to a list, at most MAX_AUDITORS
    lists. Past BATCH * MAX_AUDITORS claims the lists grow instead of multiplying, so every claim is
    audited and the number of auditors running at once stays capped."""
    if not claims:
        return []
    size = max(BATCH, -(-len(claims) // MAX_AUDITORS))
    return [claims[i:i + size] for i in range(0, len(claims), size)]


# How alike a rewritten line must stay to the audited one to be taken for it (difflib ratio).
# A downgrade or fix edits a line's wording and keeps its subject; an unrelated line scores lower.
REWRITE_MIN = 0.5


def relocate(repo: Path, path: str, text: str, taken: set, old_line: int) -> int | None:
    """The claim's old line number when the line there is still a rewrite of it, else None.

    Only the old line is read, and only a line that still resembles the audited text counts:
    a rewrite keeps its subject, an unrelated line that slid into that number does not. A
    rewrite that moved because lines were added or removed above it is not searched for: every
    search for "the same line elsewhere" let a reworded, unaudited claim pass as settled, so a
    moved rewrite stays unsettled and is audited in the follow-up pass instead (fail closed).
    """
    now = lines_of(repo, path, None) or []
    if (path, old_line) in taken or not 0 < old_line <= len(now):
        return None
    m = difflib.SequenceMatcher(None, text, now[old_line - 1][:400], autojunk=False)
    return old_line if m.ratio() >= REWRITE_MIN else None


def check(repo: Path, base: str, verdicts_file: Path | list, resolutions_file: Path | None = None,
          claims_file: Path | None = None, covered: frozenset = frozenset(),
          follow_up: Path | None = None) -> tuple[list[str], list[dict]]:
    """Problems that hold the close, and the verdicts with their resolutions joined on. A verdicts
    file is the auditor's own, passed unedited; what the session did about a partial or false claim
    comes from the resolutions file, so the session never rewrites a verdict or its evidence.

    The audit has a fixed end. The audit is one auditor file per batch (at most MAX_AUDITORS, run
    together), then at most one follow-up file over claims written after it (`follow_up`). A claim
    still without a verdict after that is settled only by the user, recorded as an
    `accepted: <their ruling>` resolution; it is never reworded to slip past."""
    files = [verdicts_file] if isinstance(verdicts_file, Path) else list(verdicts_file)
    if len(files) > MAX_AUDITORS:
        raise Usage(f"{len(files)} audit files given; the audit is at most {MAX_AUDITORS} (one per batch "
                    "from `extract --split`), and a pass after it goes in --follow-up")
    listed = read_list(claims_file) if claims_file else []
    if claims_file and len(files) > max(1, len(batches(listed))):
        raise Usage(f"{len(files)} audit files given for {len(batches(listed))} batch(es) in {claims_file}; pass one "
                    "verdict file per batch, and a pass after the audit with --follow-up")
    files += [follow_up] if follow_up else []
    stale_problems = []
    if claims_file:
        # A verdict file older than the extract it answers was written for an earlier list, perhaps in
        # an earlier session, and an identical line written again would take its old verdict.
        listed_at = claims_file.stat().st_mtime
        stale_problems = [f"{f} was written before {claims_file}, so it is not this audit's; spawn the auditor for "
                          "it again or take its claims to the user" for f in files if f.stat().st_mtime < listed_at]
    given = {}
    for c in listed:
        # `extract` cuts a claim's text at 400 characters, so only a shorter text can be re-hashed
        if len(str(c.get("text"))) < 400 and claim_id(str(c.get("file")), str(c.get("text"))) != str(c.get("id")):
            raise Usage(f"{claims_file} is not an unedited `extract` output: entry {c.get('id')} does not "
                        "match its own file and text")
        given[str(c["id"])] = c
    audit, seen_ids, ruled = [], set(), {}
    conflicts = []
    for f in files:
        for v in read_list(f):
            vid = str(v.get("id"))
            if vid in seen_ids:
                # Each claim is in one batch, so a second ruling means an auditor was run again on it.
                if v.get("verdict") != ruled[vid][1]:
                    conflicts.append(f"[{vid}] {ruled[vid][0]} rules {ruled[vid][1]!r} and {f} rules "
                                     f"{v.get('verdict')!r}; a claim is audited once, so take it to the user")
                continue
            seen_ids.add(vid)
            ruled[vid] = (f, v.get("verdict"))
            audit.append({**{k: given[vid][k] for k in ("file", "line") if vid in given}, **v})
    problems = stale_problems + conflicts + [
        f"[{v.get('id')}] the auditor's file carries a resolution; pass that file unedited and put "
        "resolutions in the --resolutions file" for v in audit if str(v.get("resolution") or "").strip()]
    resolved: dict[str, str] = {}
    for r in read_list(resolutions_file) if resolutions_file else []:
        extra = sorted(set(r) - {"id", "resolution"})
        if extra:
            problems.append(f"[{r.get('id')}] a resolution entry holds {', '.join(extra)}; it may hold only id "
                            "and resolution, since verdicts and evidence are the auditor's")
        resolved[str(r.get("id"))] = str(r.get("resolution") or "")
    current = {c["id"]: c for c in extract(repo, base) if c["id"] not in covered}
    unknown = sorted(set(resolved) - seen_ids - set(current))
    if unknown:
        problems.append(f"resolution(s) for {', '.join(unknown)}, which is neither in an auditor's file nor "
                        "a current claim")
    verdicts = [{**v, "resolution": resolved.get(str(v.get("id")), "")} for v in audit]
    by_id = {str(v.get("id")): v for v in verdicts}
    # A line rewritten in place by a fix or a downgrade is a new claim with no verdict of its own; it is
    # settled by the resolved verdict it rewrote, so the auditor never runs twice. Only the verdict's
    # own line counts, and only while it still resembles the audited text (relocate); a rewrite that
    # moved is audited in the follow-up pass. Without the audited text, the verdict's line is used.
    rewritten: set = set()
    located: dict = {}
    for v in verdicts:
        res_text = str(v.get("resolution") or "")
        if not (res_text.strip() == "downgraded" or re.match(r"fixed:\s*\S", res_text)):
            continue
        vid, vfile = str(v.get("id")), v.get("file")
        if vid in current:
            continue                                        # unchanged: the downgrade check below reports it
        original = str(given.get(vid, {}).get("text") or "")
        if original and vfile and isinstance(v.get("line"), int):
            n = relocate(repo, str(vfile), original, rewritten, v["line"])
        else:
            n = v.get("line")
        located[vid] = n                                    # None: removed or moved, so not read below
        if n is not None:
            rewritten.add((vfile, n))
    for cid, c in current.items():
        if cid in by_id or (c["file"], c["line"]) in rewritten:
            continue
        if re.match(r"accepted:\s*\S", resolved.get(cid, "")):      # the user ruled on an unaudited claim
            verdicts.append({"id": cid, "file": c["file"], "line": c["line"], "verdict": "unaudited",
                             "evidence": "no auditor verdict; settled by the user's ruling",
                             "resolution": resolved[cid]})
            continue
        problems.append(f"{c['file']}:{c['line']} [{cid}] has no verdict: {c['text'][:120]}. Next step: one "
                        "follow-up auditor pass over the claims written after the audit (pass its file with "
                        "--follow-up); after that, the user's ruling as 'accepted: <ruling>'")
    for cid, v in by_id.items():
        verdict, evidence = v.get("verdict"), str(v.get("evidence") or "").strip()
        resolution = str(v.get("resolution") or "").strip()
        where = f"[{cid}]"
        if verdict not in VERDICTS:
            problems.append(f"{where} verdict {verdict!r} is not confirmed, partial, false or not-a-claim")
            continue
        if not evidence:
            problems.append(f"{where} has no evidence (the command run and the output that decides it)")
        if verdict in ("confirmed", "not-a-claim"):
            continue
        if resolution == "downgraded":
            if cid in current:
                problems.append(f"{where} is marked downgraded but the line still reads the same: "
                                f"{current[cid]['text'][:120]}")
            elif cid in given and v.get("file") and isinstance(located.get(cid, v.get("line")), int):
                # A downgrade that adds a sentence but keeps the one that made the claim still makes it.
                # The line is read only where relocate found the rewrite; a removed or moved line
                # (located None) is not read, since its old number may now hold unrelated text.
                n = located.get(cid, v.get("line"))
                now = lines_of(repo, str(v["file"]), None) or []
                line_now = now[n - 1] if 0 < n <= len(now) else ""
                kept = [s for s in sentences(str(given[cid].get("text") or ""))
                        if WORDS.search(s) and s in sentences(line_now)]
                if kept:
                    problems.append(f"{where} is marked downgraded but still says: {kept[0][:120]}")
        elif not re.match(r"(fixed|accepted):\s*\S", resolution):
            problems.append(f"{where} is {verdict} and unresolved: fix it and record 'fixed: <what changed>', "
                            "rewrite the line to say it is not done and record 'downgraded', or ask the user "
                            "and record 'accepted: <their ruling>', in the --resolutions file")
    return problems, verdicts


def unrecorded(files: list) -> list[str]:
    """One problem per auditor file whose sha256 the harness did not record when a claims auditor
    stopped: the file was edited afterwards, was not written by an auditor, or the station's hook is
    not seeded. A record log that cannot be read raises, which refuses the check."""
    known: set = set()
    try:
        lines = RECORDS.read_text(encoding="utf-8", errors="replace").splitlines()
    except FileNotFoundError:
        lines = []
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue                    # a cut-off line records nothing
        if isinstance(row, dict):
            known.add(row.get("sha256"))
    out = []
    for f in files:
        digest = hashlib.sha256(Path(f).read_bytes()).hexdigest()
        if digest not in known:
            out.append(f"{f} (sha256 {digest[:16]}) has no record in {RECORDS} that a claims auditor left it "
                       "as it is. Next step: pass the auditor's file unedited; where the file is unedited, seed "
                       "the station's hooks (`seed_hooks.py apply --harness claude-code` wires "
                       "auditor_verdict_record.py) and run the auditor once more over the same claims; where no "
                       "auditor can run, ask the user and pass --unrecorded 'accepted: <their ruling>'")
    return out


def write_report(repo: Path, base: str, verdicts: list[dict], audit_files: list, note: str = "") -> Path:
    """The report, which also marks where the next audit starts: the commit this check ran at (HEAD)
    and the ids of every claim settled now that is not committed yet (`report_mark` reads both back)."""
    head = git(repo, "rev-parse", "HEAD").strip()
    settled = " ".join(sorted({c["id"] for c in extract(repo, head)}))
    out = repo / REPORT
    out.parent.mkdir(parents=True, exist_ok=True)
    digest = ", ".join(hashlib.sha256(Path(f).read_bytes()).hexdigest()[:16] for f in audit_files)
    verdicts = [{**v, "evidence": str(v.get("evidence") or "")[:EVIDENCE_CAP]} for v in verdicts]
    rows = "\n".join(f"| {v.get('id')} | {v.get('verdict')} | {str(v.get('resolution') or '').replace('|', '/')} |"
                     for v in verdicts)
    text = (f"# Claims audit {time.strftime('%Y-%m-%d')}\n\nStation: all\n\nBase {base[:12]}, HEAD {head}. "
            f"{len(verdicts)} claim(s). Auditor's file sha256 {digest}{note}.\n\n"
            f"Covered claim ids: {settled}\n\n"
            f"| id | verdict | resolution |\n|----|---------|------------|\n"
            f"{rows}\n\n```json\n{json.dumps(verdicts, indent=1)}\n```\n")
    out.write_bytes(text.encode("utf-8"))       # bytes, so the line endings are the same on every OS
    return out


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="List a session's status claims, and gate the close on their audit.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("extract", "check", "pushed"):
        p = sub.add_parser(name)
        if name == "check":
            p.add_argument("verdicts", type=Path, nargs="+",
                           help=f"each auditor's own JSON list of verdicts, unedited: one per batch, at most "
                                f"{MAX_AUDITORS}")
            p.add_argument("--follow-up", type=Path, dest="follow_up",
                           help="the one follow-up auditor's file, over claims written after the audit")
            p.add_argument("--resolutions", type=Path,
                           help="JSON list of {id, resolution} for the partial and false claims")
            p.add_argument("--claims", type=Path,
                           help="the extract output the auditor was given, for each verdict's file and line")
            p.add_argument("--unrecorded", metavar="'accepted: <ruling>'",
                           help="the user's ruling that lets a verdict file with no harness record stand; "
                                "it is written into the report")
        if name == "extract":
            p.add_argument("--split", type=Path, metavar="DIR",
                           help=f"also write the claims as batches, DIR/claims-1.json and on, one per auditor "
                                f"({BATCH} to a batch, at most {MAX_AUDITORS} batches)")
        p.add_argument("--repo", type=Path, default=Path("."), help="repo root (default: the current folder)")
        if name != "pushed":
            p.add_argument("--base", help="commit to diff from (default: the last claims report, else the upstream)")
    args = ap.parse_args(argv)
    repo = args.repo.resolve()
    if args.cmd == "pushed":
        try:
            found, since = pushed(repo, sys.stdin.read().splitlines())
        except (Usage, OSError, subprocess.SubprocessError) as exc:
            print(f"claims: the push check could not run, so the push is refused: {exc}. Next step: fix the "
                  "cause named here and push again.", file=sys.stderr)
            return 2
        if not found:
            return 0
        shown = "\n".join(f"  {c['file']}:{c['line']}  {c['text'][:110]}" for c in found[:10])
        more = f"\n  and {len(found) - 10} more (`claims.py extract` lists them all)" if len(found) > 10 else ""
        print(f"claims: push refused. {len(found)} status claim(s) committed since the last claims audit "
              f"({since[:12]}) have no verdict:\n{shown}{more}\nNext step: run this repo's claims audit "
              "(wrap-up steps 4b and 5: `claims.py extract`, the claims-auditor subagent, `claims.py check`), "
              "commit tasks/reviews/claims-latest.md with its fixes, and push again. Where the auditor "
              "cannot run, tell the user the push is waiting on the audit.", file=sys.stderr)
        return 1
    unscanned = ("claims: tasks/ is gitignored in this repo, so git cannot diff it and its claims were not "
                 "scanned (README.md and docs/SPEC.md were). Next step: name the tasks/ status lines this "
                 "session wrote and check them by hand, or say so in the wrap-up report.")
    try:
        base, covered = resolve_start(repo, args.base)
        ignored = tasks_ignored(repo)
        if args.cmd == "extract":
            claims = [c for c in extract(repo, base) if c["id"] not in covered]
            if args.split and args.split.is_dir() and sorted(args.split.glob("claims-*.json")):
                raise Usage(f"{args.split} already holds batch files; give an empty folder")
            print(json.dumps(claims, indent=1))
            print(f"claims: {len(claims)} claim(s) since {base[:12]}" + ("; nothing to audit." if not claims else "."),
                  file=sys.stderr)
            if args.split:
                args.split.mkdir(parents=True, exist_ok=True)
                for n, batch in enumerate(batches(claims), 1):
                    out = args.split / f"claims-{n}.json"
                    out.write_bytes((json.dumps(batch, indent=1) + "\n").encode("utf-8"))
                    print(f"claims: batch {n}: {len(batch)} claim(s) -> {out}", file=sys.stderr)
            if ignored:
                print(unscanned, file=sys.stderr)
            return 3 if ignored else 0
        problems, verdicts = check(repo, base, args.verdicts, args.resolutions, args.claims, covered, args.follow_up)
        note = ""
        audit_files = list(args.verdicts) + ([args.follow_up] if args.follow_up else [])
        missing = unrecorded(audit_files)
        if args.unrecorded is not None:
            if not re.match(r"accepted:\s*\S", args.unrecorded):
                raise Usage("--unrecorded takes the user's ruling as 'accepted: <their ruling>'")
            if not missing:
                raise Usage("--unrecorded was given, but every verdict file has a harness record; drop the flag")
            # one printable line, since the report is committed and this text comes from the command line
            ruling = "".join(ch for ch in " ".join(args.unrecorded.split()) if ch.isprintable())[:300]
            note = f" ({len(missing)} file(s) with no harness record; {ruling})"
        else:
            problems = missing + problems
        if not problems:
            report = write_report(repo, base, verdicts, audit_files, note)
    except (Usage, OSError, subprocess.SubprocessError) as exc:
        print(f"claims: {exc}", file=sys.stderr)
        return 2
    if problems:
        for line in problems:
            print(line)
        print(f"claims: {len(problems)} problem(s); the close waits until each is settled.", file=sys.stderr)
        return 1
    print(report)
    if ignored:
        print(unscanned, file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
