# Full documentation sweep

Use paths relative to the skill directory.

**The sweep runs once, forward.** Steps 3-5 settle the `tasks/` bundle; step 6
then corrects false claims, root docs first, and is the only step that touches
anything outside `tasks/`, apart from a graduation into `docs/` the user approved
in step 4. Finish a step
and do not reopen it - if step 6 surfaces something for `plan.md`, add the line
and keep going. A late trim to a hot file is bounded and fine; reopening
`README.md` or `SPEC.md` means re-running step 6's heading map.

## Step 1 - Reconstruct

**If wrap-up or reflect already reconstructed the session, take it and skip to
step 2.** Walking it again costs full price and risks the two passes
disagreeing. Same for a git assessment already run this turn.

Otherwise list concretely: **completed** (with paths), **learned**, **resolved**,
**decided** (and the why), **planned**, **changed**. Pull from live code first,
cross-checked against `git status`, `git diff`, active branch, recent `git log`,
and file modified times, treating docs and notes as second-class context. Where a
working tree differs from an installed, seeded, or deployed version, state which
one holds the change. **Do not invent progress.**

## Step 2 - Locate and measure

Use the corresponding files in this project. These are the defaults.

| File | Role |
|------|------|
| `tasks/plan.md` | Active workstream (hot) |
| `tasks/handoff.md` | Session handoff snapshot (hot) |
| `tasks/SPEC-FEATURE-NAME.md` | Per-feature spec, one per in-flight feature (hot, ephemeral) |
| `tasks/backlog/` | Parked but real - `backlog.md` plus written-but-unstarted specs; created on first need |
| `tasks/completed/` | Cold store - dated `plan-completed-YYYY-MM-DD.md`, immutable after its day, plus retired feature specs moved in whole |
| `README.md` | How to USE it. Roster level |
| `docs/SPEC.md` | What it IS - invariants, boundaries, constraining decisions; a root `SPEC.md` where the repo has not moved it |

`references/doc-roles.md` has the full roles and the README/SPEC boundary.
Everything else - `AGENTS.md`, rules files, skill bodies, code comments, configs -
is never written into; step 6 only corrects what the session made false there.

**Read each file before editing it.** Create a missing hot file when the work
warrants one; create today's `plan-completed-YYYY-MM-DD.md` only when something
moves into it. **Read the `tasks/` bundle now and leave `README.md` and `SPEC.md`
closed** - step 6 opens them by heading map.

**Legacy layouts** (root `PLAN.md`/`HANDOFF.md`, or a single append log): sweep
into the files that exist and record the conversion as a `handoff.md` entry. Never
convert a layout during a sweep.

Measure the existing hot files by line count. Check active specs and plans for a dated status, compare their dates against recent commits and file modified times, and flag any aged forward-looking plan or spec as needing re-verification against live code rather than copying its assumptions into `handoff.md` as current truth. For parked work, confirm the backlog pointer and decision needed. Use existing project checks where required. Report unresolved findings with their reason. No sibling skill is required.

| File | Budget | Over |
|------|--------|------|
| `tasks/handoff.md` | ~60 | **Rewrite from scratch.** |
| `tasks/plan.md` | ~200 | Active work only; the backlog lives in `tasks/backlog/`. |
| `SPEC.md` / `README.md` | skimmable | Rewrite stale sections; history never accumulates. |

**Keep active files within budget and preserve unfinished work.** These load every
session, so a stale line is a tax paid forever. Merge or relocate stale material before adding a new entry.

**One test per item: does this change what a session does next?** If not it is not
hot, whatever its history. Shipped work, settled decisions, closed gotchas,
merely-interesting background, and anything whose next action is "someone should
decide" with nobody named all fail it.

**An item that fails the test is moved, not left.** Finished, settled or superseded
goes to `tasks/completed/`; real but unscheduled goes to `tasks/backlog/` (create it
when the first item needs it, with `backlog.md` for the list and any written-but-
unstarted `SPEC-*.md` beside it). Leaving a failing item in place because the file
is under budget is how these files rot: the size gate never fires, so the item never
leaves. **The test is the mechanism; the budget is only a backstop.**

**`handoff.md` is rewritten, not edited.** Build from what the next session needs
rather than pruning what is there - editing downward preserves whatever nobody
argued against, which is how it triples.

**Then reconcile the rewrite against what it replaced**, because a from-scratch
rebuild is the one shrink path that leaves no trace: an item nobody recalled is
silently absent rather than relocated. Diff the new file against the old and
account for every dropped item - finished, moved to cold storage, or named in the
report. Nothing leaves by being forgotten.

**Watch for the category that can never leave.** A file that grows while every
sweep passes has a section whose items have no exit condition. Fix the exit route,
not the procedure, and move the whole section if it qualifies.

## Step 3 - Update the bundle

Merge verified findings into `plan.md`, `handoff.md` and any in-flight feature spec. Edit
surgically, preserve each file's voice, and keep current-state descriptions true to
live code while keeping forward-looking plans/specs clearly dated and non-duplicative
(point at a spec rather than restating it). **Do not touch `README.md` or `SPEC.md`** -
note anything they make false for step 6.

**A hot file is a working index, not a narrative.** One entry is a few lines:
state, blocker, next action, pointer. Point rather than restate. Keep exact names,
paths, commands and one-line whys; cut narration, replayed debate, rejected
options and history kept "for context". **Concision is not the goal, density is** -
an entry omitting the blocker is as broken as a paragraph retelling the week.
`references/hot-file-entries.md` has an example per type and a routing table.

## Step 4 - Relocate to cold storage

**Close what the session finished, first.** List every user story, spec, plan line and loose working file the session created or worked on. For each one the work completed: tick its boxes with the evidence (the command, the commit, the record), and move it to its completed place in this pass (a story through the board's own tool, where the repo has one). For each one partly done: a dated line saying what is missing and who it waits for. A file written for the session that is neither (a request, an audit, a log) moves to `completed/` or `backlog/` now. The handoff's first Next item is then what the user asked for next, not what was just closed.

Finished work leaves the hot files for **today's** `plan-completed-YYYY-MM-DD.md`
(date from the environment or `date +%F`, never guessed), headed `## YYYY-MM-DD`.
**Relocate, never delete.**

A signed-off feature spec **moves as a file**:
`git mv tasks/SPEC-NAME.md tasks/completed/SPEC-NAME-YYYY-MM-DD.md` (plain `mv` where
`tasks/` is untracked). Never paste a spec body into the log. If a spec is built but
awaiting user sign-off, leave it in `tasks/` with `Status: built, awaiting sign-off (YYYY-MM-DD)`
and ask for sign-off (under `wrap-up`, pass it to Step 3's One Question so Step 4 moves it
before the commit).

After moving any spec or graduating stories, update or clear pointers to them in `tasks/plan.md`,
`tasks/handoff.md`, and (when present) drain completed steps from `kb/user-runsheet.md` so no hot
file points to a moved path or finished step. If an unfinalized tracked build ledger remains in
`tasks/build/<slug>.json` with all slices closed, finalize or report it rather than leaving it
dangling.

**Propose its graduation.** A spec that ships, or a `kb/` learning the user has
verified, has durable facts that belong in `docs/`: what the system now is becomes a
`docs/SPEC.md` section, a choice between options becomes an ADR in `docs/adr/`.
Draft the text and ask; write into `docs/` only on the user's yes, and then add the
relative link to the published section in the graduated `kb/` entry when accessible. Under `wrap-up` the
proposal goes to its one question.

Past-date files are immutable. Corrections happen in the living docs.

## Step 5 - Compress what survives

- **Compress the telling, never the reasoning.** Cut how the work went, keep the
  why. A rationale too long for a hot file **moves verbatim** into today's cold
  file leaving a claim and a pointer - never shortened into a claim with no
  reasoning behind it.
- **Settled dev docs leave `plan.md`** - still true, no longer changing. Move
  verbatim, leave a one-line claim. Live gotchas stay hot.
- **Unresolved items are never dropped** - keep a one-line pointer and flag it.
- Trims of agent-written entries apply directly; compressing what the user wrote
  by hand is proposed, not applied.

## Step 6 - False claims: root docs, then the rest of the repo

Nothing moves into `README.md` or `SPEC.md` here; graduation (step 4) lands only
on the user's yes. The only question is whether the session made something they
assert untrue.

```bash
grep -nE '^#{1,5} ' README.md $(ls docs/SPEC.md SPEC.md 2>/dev/null)
```

Heading by heading: did this session invalidate this, or does live code on the
active branch already contradict it? Check for a renamed path, a changed command, a
retired mechanism, a shipped thing still called planned, a count that moved, or a
working-copy edit described as installed/live. Read and edit only where the answer
is yes. Correct what is false and nothing else - no session history, no
regeneration, no end-to-end read.

**Then the rest of the repo.** For each name, path, flag, value or behavior the
session changed, one `git grep -n` for the old form finds every file still
asserting it - skill bodies, `references/`, `AGENTS.md`, specs, code comments,
configs. Present these as `file:line` → old → new and apply on approval, since a
config or comment changes what other tools and sessions do. Under `wrap-up`, a
markdown prose correction that only follows this session's own change is applied
without asking and listed in the report; a config, script or hook correction goes
to wrap-up's one question. The new text is
shorter or equal: rewrite in place, never annotate.

## Step 7 - Re-measure and report

Re-run the step 2 measurement once and report **before → after** counts. A hot file
may end larger only when the session added that much active state, and the report
says so. **Reporting a number instead of running the relocation is not a close**,
but one relocation pass is the whole job: a file still over budget after it is
reported with the decision it needs, never swept again.

Then: files updated or created, what moved to cold storage, and anything left out.
A restructure too large for this sweep becomes a `handoff.md` entry naming the
decision it needs - the report is chat output and does not outlive the session.

## Guardrails

- **Non-destructive, except downward.** Read before edit; merge, never gut.
  Relocation is the only sanctioned way hot files shrink, and it is not deletion.
- Remove duplication where possible. A new fact may need only an addition.
- **Writes into seven paths (eight with `tasks/handoff.md` in handoff mode), plus
  `docs/` and the graduated `kb/` entry on an approved graduation, corrects false
  claims anywhere in the repo, one pass.**
  Memory belongs to reflect.
- **Don't name the user**, and **no secrets** - these files are tracked, so treat
  them as public. Record that a value exists and where it lives, never the value.
- **Evidence over narrative.** Every claim traces to a real change.
- A request for notes or a handoff authorizes documentation only. Use separate authorization for commits, pushes or messages.
