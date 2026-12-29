---
name: spec
description: >-
  Writes the spec for a feature or change before any code - an interview one question at a time
  until the intent is clear, the user's words kept verbatim, numbered requirements that each quote
  them, and a plan of slices, each with the requirement it proves, an acceptance command and
  whether it runs on the real target - then checks it with a script and gets the user's approval
  once. MUST be used before writing code for a feature request that does not say who it is for,
  why, or what done looks like ("build me X"), and when asked to spec, plan or scope a feature,
  "write a spec", "/spec", "break this into tasks", "plan the work for X", or to rewrite a spec or
  plan so it can be built slice by slice. Building a written plan is build; a sprint backlog of
  epics and stories is sprint-board; a cold read of a finished spec is proofread.
license: MIT (adapted parts; see references/LICENSE-agent-skills.md)
---

# spec

Purpose: Write a user-traced, slice-planned spec before any code is written.
Radius: Runs on `/spec`, feature-scoping requests, or spec rewrites; reads open specs in `tasks/` and the target codebase for overlapping implementations; writes `tasks/SPEC-<NAME>.md` (and moves signed-off specs to `tasks/completed/`); advises on open specs and overlapping code, checks the spec with `scripts/spec_check.py`, and stops for user approval before any build starts.

A spec says what is being built, traced to what the user said, and a plan whose every step is a
command that can fail. The `build` skill runs the plan; this skill writes it. `<skill-dir>` below is
the folder holding this file.

## Steps

**Before step 1, inspect what is already there - both open specs and existing code:**

- **Open specs:** list the specs directly in `tasks/` and read each Status line. When one is in progress, say so to the user in plain words before anything is written: "SPEC-<NAME> is still in progress with <what is left>. Writing this new spec and working on it now defers that work. Do you want that?" On their yes, the other spec's Status line says it is queued after the new one, or parked. This is a reminder the agent gives; no script refuses a new spec.
- **Existing codebase (always, except in an empty or brand-new repo):** inspect the live code and git state on the active branch first (using the repo's code graph such as `kg` if installed, or file and text search) for pre-existing implementations, modules, helpers, or features that overlap with or partially cover what is being requested. Treat live code and active branch state as first-class truth, and docs, specs, or notes as second-class context that can go stale - verify any claim from docs or notes against the code rather than taking it at face value. Before proposing new files, modules, or parallel features, assess whether existing code should be improved, extended, simplified, or consolidated to meet the requirements. Bring any overlap (and any drift found between docs or notes and the code) into step 1 so the user can weigh changing what exists against adding something new; run this check even when step 1 is skipped.

Run once, in order. Step 1 ends on the user's yes to the restated intent; step 4 is the user's
approval of the written spec. Nothing else waits for the user.

1. **Interview** (`references/interview.md`). One question per message, each with your guess at
   the answer attached, until you can predict the user's answers to the next three questions you
   would ask; after five questions in all without that, stop and say what is missing. Write down
   what the user says verbatim as it is said. End with the restate and the user's plain yes; after
   two corrected restates with no yes, ask the user whether to step back.
   - **Skip or shorten it** when the request - or prior discussion and a dated research brief in
     this session - already states who it is for, why, what success looks like and what limits it,
     with one reading; say so in one line, quote the user's words from the request or discussion
     verbatim, cite any dated research brief as external evidence, and ask only what is still open.
     If relying on an older saved research brief (`tasks/research/`), check its date and flag
     fast-moving external claims for verification before building on them.
   - **Rewriting an existing spec:** re-ground against live code and git state on the active branch
     first so stale assumptions from the old spec are caught early. Its user's words are the
     verbatim quotes it already holds and what the user says now. A spec with none gets them from
     the user, by this step; quotes are never written from memory or paraphrase.
   - **No user to answer** (a scheduled or headless run): stop and report the request as
     underspecified.
2. **Write `tasks/SPEC-<NAME>.md`** (`<NAME>` is the feature in capitals and hyphens, such as
   `SPEC-CSV-EXPORT.md`; the `repo` skill's `references/layout.md` places specs in a repo laid out
   otherwise; an existing file of that name for other work is never overwritten). A request holding
   several capabilities that could each ship and be checked alone gets one spec per capability,
   written in dependency order, and the restate in step 1 names them. The checked sections follow
   `references/spec-format.md`; the rest is plain prose:
   - A `Status:` line saying building, queued after a named spec, or parked (`references/spec-format.md`) with the date it was written or last verified against live code, and any header line the repo's own rules require, then the goal in two or
     three sentences.
   - `## Intent`: the user's own statement of the outcome and the reason, quoted, then your restatement, the one they said yes to in step 1. A spec found without one: propose it from what the user said (the conversation, the spec's own quotes) and ask whether it is right; never write one they did not say.
   - `## Existing code` (omit only in a brand-new repo with no overlapping code): list each overlapping or adjacent implementation verified on the active branch (`path`, what the code actually does today, and any stale docs or notes that contradict it), state the delta between current state and target state, and say whether this spec improves, extends, simplifies, replaces, or leaves each piece untouched. When the plan adds a new file, module, or feature instead of adapting existing code, state why.
   - `## The user's words`: verbatim quotes, nothing paraphrased.
   - `## Requirements`: `R1`, `R2` and on, each quoting the words it traces to. One the user did not
     state is marked `(agent's own)` after its id; the checker lists those for the user's yes.
   - `## Non-goals`: only what the user said, or confirmed in the restate, is out. Ideas for later go under `## Deferred`.
   - `## Boundaries`: three short lists for whoever builds it. Always (run the tests before each
     commit), Ask first (a new dependency, a schema or CI change), Never (commit secrets, delete a
     failing test). `build` stops on an Ask first item.
   - `## Decisions for the user`: a requirement the spec cannot meet or would scope out, with the
     reason, never cut silently; and a requirement no command can check on the real target, which
     stays out of `## Requirements` until the user says how it is checked.
   - `## Plan`: slices in build order, each one behavior a caller would notice (the `build` skill's
     `references/incremental.md`), with its requirements, `Real` and an acceptance command that
     fails before the slice and passes after it. Tie each slice to the verified delta from
     `## Existing code`, preferring slices that improve, extend, or simplify overlapping code over
     adding parallel files or modules unless `## Existing code` explains why new code is needed.
     Keep acceptance commands focused on observable behavior rather than brittle internal details
     that go stale quickly. `build` reruns every earlier slice's command at
     each later slice, so a command must keep passing once its slice is done. A slice comes after
     every slice it needs, the riskiest first where order is free, and a contract two slices build
     against is its own earlier slice; a slice that needs an earlier one other than the row above
     names it (`S4 export (needs S2)`), and one that shares no file or contract with another says
     so (`(parallel with S3)`). Every requirement
     needs at least one slice with `Real` = `yes`, run on the user's repo or live data, not only on
     fixtures. Where the work has board stories, an optional `Story` column names the one each slice
     delivers.
   - **Naming each command:** for a file the slice changes, find the tests that name it (a search
     over the test folders, or a code graph where the repo has one) and name the suite that holds
     them. For a new file, name the suite of the folder the slice changes, where its new test lands.
3. **Check it**: `python3 <skill-dir>/scripts/spec_check.py tasks/SPEC-<NAME>.md`. Fix every
   finding and run it again; fixing a missing section can reveal findings it hid, so up to three
   runs in all. A `no-real-slice` finding is fixed by a slice that runs on the real target, or by
   moving the requirement to `## Decisions for the user`. What still fails after the third run goes
   to the user in step 4, named, and stays listed under `## Decisions for the user`.
4. **The user approves the spec.** Show the requirements, the plan table and the decisions for the
   user. A hedge ("sounds fine", "whatever you think") is not approval: ask which line to change.
   Each change the user asks for is made, checked as in step 3 and shown; this step ends on the
   user's plain yes or when they set the spec aside (the file stays, its `Status:` line says so). Then stop; the build starts
   with `/build` in a later turn.

## `spec_check.py`

| Exit | Meaning | Do |
|---|---|---|
| 0 | every spec passes (`ok  PATH (N requirements, M slices)`) | step 4 |
| 1 | findings, one per line: `PATH:LINE: RULE: message` (rules: `references/spec-format.md`) | step 3 |
| 2 | called wrongly, or a file cannot be read or is not UTF-8 (nothing is checked; the error is on stderr) | fix the path or the file's encoding and run again |

It takes one or more spec paths; `--json` writes one object (`ok`, `files[].findings[]`). It checks
the Intent section, the quotes, the requirement links, `Real` and that each command is not trivial. It cannot tell
whether a command fails now (`build`'s `slices.py start` checks that) or tests what the requirement
means (the build's reviewer judges that).

## While it is built, and after

- **The spec is the source of truth while it is built.** Whenever you edit, revisit, or activate a
  spec (promoting a `parked` spec from `tasks/backlog/` or a `queued` spec to `building`),
  re-check `## Existing code` and the remaining delta against live code and git state on the active
  branch first and refresh the `Status:` date so later sessions can tell how current it is. Ask the
  user only if `## Intent` or scope shifted; otherwise record any reality-driven slice updates in
  the spec before code changes. A change to a slice already open in `build` goes through `build`.
- **A change to a shipped feature gets its own spec**, naming what exists, what changes and what
  must not change, through the same four steps.
- **On sign-off** (the user's word, once the build is done) the spec moves with `git mv` to
  `tasks/completed/SPEC-<NAME>-YYYY-MM-DD.md`. Its durable design graduates on the user's yes: what
  the system now is becomes a section of `docs/SPEC.md`, and a choice between options becomes an ADR
  in `docs/adr/`, each created if missing (rewrite, do not append; the `repo` skill's
  `references/layout.md`).
