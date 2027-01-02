---
name: reflect
description: >-
  Reconciles durable agent memory with what changed this session. Use /reflect or ask to review,
  correct or prune memories. Proposes changes for approval and reports unsaved suggestions when no
  store is available. Project files and handoffs belong to notes.
---

# Reflect - session memory reconciliation

Purpose: Reconcile durable agent memory against verified session facts, pruning stale or redundant entries.
Radius: Runs on `/reflect` or memory review/prune requests; reads live code/git state and the active harness's memory store; proposes additions, edits, and removals and writes only to the memory store after user approval (never edits repo files).

Two questions about what the session surfaced:

1. **Durable knowledge that should outlive the session?** → permanent memory.
2. **Did anything invalidate something memory holds as true?** → correct it.

**Reflect owns memory; `notes` owns every file in the repo.** A stale claim
spotted in the repo - a doc, a skill body, a code comment, a config - is handed
to notes as a report line, never edited here.

**Reflect proposes, the user approves, then reflect applies.** Nothing is written
off its own conclusions.

## Available memory

Use the active harness’s documented memory store and its own rules. The Claude paths and index commands below apply only to that layout when present. With another store, use its native read, update and verification operations. Never create a substitute store or edit the repo as a fallback. Without writable memory, return concise proposed updates and any obsolete claims in chat, clearly marked unsaved, then stop.

## Step 1 - Reconstruct

List what is now **true or known** that was not before - not what you did, which
is `notes`:

- **Learned** - non-obvious facts about the code, tools, environment, or intent.
- **Decided** - choices and the *why*.
- **Discussed** - preferences and corrections on how you should work.
- **Changed** - anything making a previously-true statement false.

Pull from live code, git state/history, and the conversation; if wrap-up or notes
already reconstructed the session, start from that verified snapshot instead of
redoing the survey. Treat live code on the active branch as first-class truth and
keep working-copy changes distinct from installed, seeded, or deployed state so
memory never records an unshipped assumption as settled fact. **Do not invent
insight that was not there.** Nothing durable and nothing contradicted: say so,
skip to step 5.

## Step 2 - Compile proposals (no writes)

### A. Durable knowledge

**The default is not to write a memory.** Every description loads into every
future session; a long index gets skimmed instead of read. Five tests, all
required:

1. **Would a future session get this wrong without it?** Not "is it interesting".
2. **Would the mistake cost more than one declined proposal?** A fact whose
   whole value is sparing the user one "no" is not a memory. The user ruling
   on something sessions rarely touch (a dead repo, a one-off cleanup, a
   station's leftovers) fails here even when tests 1, 3 and 4 pass.
3. **Is it durable?** True next month. Work in flight belongs in `handoff.md`.
4. **Is it non-derivable?** Not recoverable from live code, tests, git history,
   `AGENTS.md`, `README.md`, a skill body or the session record - those are the
   source of truth, already load, or are one grep away. Never copy current
   implementation details or forward-looking plan state into memory, where code
   will outrun it silently.
5. **Does no existing memory cover it?** Grep first. **Extending an existing file
   beats creating a neighbor** - two entries on one subject split recall.

Most session learnings fail at least one. A session that writes no memory is
normal, and a slate of one is more often right than a slate of three: when
the third item is the weakest, drop it before presenting rather than letting
the user do the pruning.

**Route before proposing.** Only a belief specific to THIS repo becomes a memory:
universal principles go to global rules (`AGENTS.md` / `~/.claude/CLAUDE.md`), an
invariant to the rule, skill or code that already owns the behavior, procedures to
a skill, and client/project facts to that project's own docs - never here, since a
copy has no staleness detection and will silently contradict its source.

Draft per the active harness's memory rules (for Claude Code, `~/.claude/CLAUDE.md`,
already loaded and not restated here).

### B. Stale memory

One grep of the memory folder for the old name/value - plus a check of any memory
touching files, branches, or tools this session worked on - finds every memory that
now contradicts live code, git history, or installed state. A hit inside the repo
goes to `notes` as a report line, never proposed as an edit here: two skills
correcting one file is how a sweep takes half an hour and lands contradictory
wording.

Capture `file:line`, old text, proposed new text. A plan, not edits. **The
proposed text is shorter or equal**: a stale claim is deleted or rewritten in
place, never annotated with an update note, and a rule the session exposed as
missing is first sought as a sharper wording of a rule already there.

### C. Prune the index - every sweep

```bash
cd ~/.claude/projects/<slug>/memory && ls *.md | grep -vc '^MEMORY.md$'
```

Memory index size tiers:

| Count after the addition | Rule |
|---|---|
| under 50 | Propose a removal when you see one. |
| 50-74 | **MUST consider a trade** per addition; if you propose none, say what you considered. |
| 75-100 | **Every addition is paired with at least one removal or merge.** If nothing is stale enough to trade, the addition has not cleared the bar in A - drop it. |
| 101+ | Over the cap of 100. Propose removals that bring the folder under the cap before any addition. |

**Start at the oldest, but age is not the criterion** - it is the cheapest place
to begin: `ls -t *.md | tail -15`. Look for **superseded** entries (delete, do not
hedge-rewrite), **near-duplicates** (merge into the better one), **expired
scaffolding and stale plans** (shipped work, fixed bugs, retired tools, or old
forward-looking plans/workarounds that live code has moved past - these read as
permanent because nothing dates them), **never-recalled trivia** (if you cannot name a
situation where it changes what you do, it is not earning its line), and **rules
in disguise** - a corrective or prohibitive memory ("never", "always") applied in
most sessions. Check what already enforces it first: a hook, setting or rule that
does makes the memory redundant. Otherwise propose moving it to a path-scoped rule
in `.claude/rules/` if it governs a set of files, or to the skill or code that
already owns the behavior.

**The index is the highest-leverage text in memory** - it is the only part loaded
every session, and recall depends on it. Each `MEMORY.md` line says what the
memory holds and when to open it, under 220 characters, matching the file's
`description`: "No framing openers in chat" is a title; "No framing openers in
chat - start with the first finding; applies to every reply" is an index line.
Past 50 entries, propose a few section headers grouping related memories.

**A sweep that adds without proposing a removal says why.**

## Step 3 - Play it back (gate)

Present the complete slate, grouped and skimmable, then **stop and wait**. If explicitly requested alongside `wrap-up`, return the slate for its grouped decisions. Apply only approved memory changes.

- **What I now believe is true** - each fact, where it came from, the file it
  creates or updates, which of the five tests it passed. For an update, why that
  beat a new file.
- **What went stale** - `file:line` → old → proposed new.
- **Removals and merges** - with why, and the index count before and after. An
  empty list needs a sentence saying you looked.

Apply **only** what is approved; carry wording changes through verbatim.

## Step 4 - Apply

Memory files plus `MEMORY.md` pointers - read before edit, preserve surrounding
voice. Apply removals and merges before additions, so the folder is under its cap
of 100 when a new file is written; the memory lint refuses a new file past it.
Where an approved fix is bigger than a surgical correction, do what was agreed and
flag the rest.

**Before deleting a removed or merged memory, repoint its inbound links** - this
step is the only one that knows the removal happened:

```bash
for s in <removed-or-merged-stems>; do grep -lE "\[\[$s([|#]|\]\])" *.md; done
```

Each hit links to the survivor instead, or drops the link.

**Verify the folder before reporting.** One command checks every file and every
index line: a memory with no pointer, a pointer with no file, a title that states
no rule, a passed review date:

```bash
python3 ~/.claude/hooks/memory_lint.py --check ~/.claude/projects/<slug>/memory
```

Exit 1 is a failure to fix here; a `note` line is advice to weigh.

## Step 5 - Report documentation follow-up

Report any stale project claims with their locations. Reuse the session summary if documentation work is requested. Do not start another sweep.

## Step 6 - Report

**Applied** (memory created/updated/deleted, stale memory corrected with
`file:line`), **dropped** (declined or amended), **deferred**, and **next** (any documentation follow-up).

## Guardrails

- **The session's own agent does this, all of it.** Reading memories for a merge or a prune,
  deciding what one says, drafting, and writing the files and the index all happen in the
  main session. None of it is handed to a subagent or a forked context, as a draft or as a
  check: a subagent does not hold the session, and a memory is the session's own account.
  A long reconcile is split across turns, never across agents.
- **Non-destructive.** Read before edit; merge, never gut. `__archive/` for
  soft-deleting user content. Memory files are deleted only when wrong or
  superseded, and only with approval.
- **Don't name the user** in any memory.
- **Validate before concluding.** Grep before asserting; never bluff a
  reconciliation you have not confirmed.
- Does not commit or push unless asked.
