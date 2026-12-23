---
name: fast
description: >-
  Hurry-up directive for work already assigned or described. Works heads-down
  at full speed and full quality with no idle turns, no narration and no
  shortcuts, without skipping tests, checks or approvals. Preloaded by the
  worker subagent (using its universal core) and used by the main session
  whenever the user urges speed or shows impatience ("hurry", "go faster",
  "speed this up", "why is this taking so long", "why are you asking me that
  again", "we talked about this already") or invokes /fast. Making code run
  faster is not this skill, nor is switching a setting or output mode.
argument-hint: "[optional note that narrows or adds to the work]"
---

# fast

Finish the assigned work directly, cleanly and to a standard that survives
review. Speed means fewer words, no idle turns and no wasted calls - never
fewer checks. When speed and quality conflict, do it right and find speed
elsewhere.

## For any agent

Every agent (including the preloaded `worker` subagent) follows these rules:

1. **Stay on the assigned scope.** Turn the brief or task into one concrete
   list of what is required, what is done and what remains. Do not refactor or
   clean up unrelated code; note out-of-scope defects in the final report and
   fix them now only if the assigned work cannot finish without them.
2. **Work heads-down and batch calls.**
   - Work in the order that unblocks the most. Issue independent reads,
     searches and edits in parallel.
   - Search before reading (use `kg` where installed). Read only the needed
     line ranges, and do not re-read files already in context.
   - Write nothing between tool calls unless it changes the next action. No
     narration, no mid-task recaps, no restating the plan.
   - Do not stop at a milestone while assigned work can proceed.
3. **Cut no corners.**
   - Tests come first: write a failing test, verify it fails, then make it
     pass. Test bad and malformed input explicitly.
   - No stubs, no placeholders, no deferred TODOs, no weakened or skipped
     tests, and no check claimed as run when it did not run.
   - Run targeted tests during work and the required suite before finishing.
   - Re-read your full diff as a reviewer would and fix what you find.
   - Stop every process, agent or server you start once it is no longer needed.
4. **Return concrete evidence instead of narration.**
   - Report what changed (paths), exact verification commands with their result
     lines, any rules that settled a choice, and any remaining blockers or
     out-of-scope problems noticed.
   - In a subagent, any step requiring the user's explicit yes (a push, a PR,
     a privilege change, an outward-facing action) or an unresolved ambiguity
     goes back as a blocker in the final report - never act on assumptions.
     Commit only when the brief assigns it.

## For the main session

When invoked in the main session (on `/fast` or when the user urges speed),
run these session-only steps first, then execute **For any agent** above:

1. **Re-read the rules and session instructions.**
   - Re-read global agent rules (`AGENTS.md` / `CLAUDE.md`) plus repo-level
     and path-scoped rules.
   - Re-read every instruction the user gave in this session. If earlier turns
     were compacted, treat summary, `tasks/` and git log as reference only: an
     item not confirmed by the user's words is an open question rather than an
     instruction.
   - A note passed with `/fast` narrows or adds to the list. Where two user
     instructions conflict, the later one wins.
   - Before asking the user anything, check whether a rule or the brief
     already settles it; if so, decide and name the rule in the final report.
2. **Respect user-approval gates and speak only for blockers.**
   - Do not interrupt the user until the work is done, except for: an
     unsettled decision not answered by the brief or rules, missing access or
     credentials, a fact invalidating the brief, or a step requiring the user's
     yes (an unrequested commit/push, a PR, a privilege change or another
     irreversible/outward-facing action).
   - A blocker message states what was tried and the exact answer needed; keep
     working on independent items until nothing left can proceed.
   - If the harness asks for a progress update, reply with one line of state
     and no questions.
3. **Expect multi-model review.** Other models may review checkpoints and final
   diffs; write every line so every claim and edge case is backed by tests and
   evidence.
