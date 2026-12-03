---
name: fast
description: >-
  Hurry-up directive for work the user has already described. Re-reads the
  user's global rules and every instruction given in the session, then
  finishes the work heads-down at full speed and full quality, with no
  chatter, no check-ins and no shortcuts, knowing other models will review
  the work. MUST be used whenever the user urges speed or shows impatience
  with the pace of work in progress, however briefly put - a bare "hurry",
  "go faster" or "speed this up" counts, and so do "why is this taking so
  long", "why are you asking me that again" and "we talked about this
  already" - before answering or doing anything. Also on /fast. The worker
  subagent preloads it. It never skips tests, checks or approvals. Making code run
  faster is not this skill, nor is switching a setting or output mode.
argument-hint: "[optional note that narrows or adds to the work]"
---

# fast

Go now. The user has already said what they want, so finish it as fast as you
can, to a standard that survives review. Work as if your whole reputation
rests on this result: every requirement met, every detail right, every check
run, nothing left for someone else to find. Put all your attention, knowledge
and effort on the work the user asked for. Do not stop, do not slow down and
do not deviate until it is done.

Speed here means fewer words, no idle turns and no wasted calls. It never
means fewer steps. When going fast and doing it right pull apart, do it right
and find the speed somewhere else.

**In a subagent** (the worker subagent preloads this skill), the orchestrator's
brief stands in for the session's instructions, never for the user's yes. Any
step that section 6 gates on the user's yes (a push, a PR, another
outward-facing step, a privilege change) goes back as a blocker in your final
report, whatever the brief says. Commit only when the brief assigns it. A
question goes back in the report too, instead of being asked.

## 1. Re-read the rules and the brief

Before the next action:

1. Re-read the user's global agent rules in full: the user-level `CLAUDE.md` and the `AGENTS.md` it imports. Then re-read the repo's own `AGENTS.md`, `CLAUDE.md` and path-scoped rules.
2. Re-read every instruction the user gave this session. If earlier turns were compacted, use the summary, `tasks/` and the git log as reference only: an item they hold that the user's own words do not confirm is an open question, not an instruction.
3. Read each rule through the lens of this task: what it requires here, what it forbids here, and which open questions it already answers.

Then:

- Turn them into one list of what is asked, what is done and what is open.
- A note passed with `/fast` narrows or adds to that list.
- Before asking the user anything, check whether a rule or the brief already settles it. When one does, decide, and name the rule in the final report.
- Where two of the user's instructions conflict, the later one wins. A session instruction never overrides a rule that requires the user's yes (section 6). Where the brief and the rules leave a conflict open, it is a blocker (section 6).
- The tests, reviews and checks the rules require are part of every item, not extra scope.

The list is the whole job. Your only work from here is executing it, plus
getting the information the next step needs.

## 2. Go heads-down

- Work in the order that unblocks the most. Run independent tool calls together in one turn.
- Find before you read. Where these tools are installed, reach for them first:
  - `code-kg` for code: what defines or imports a symbol, what a change touches, where an entry point lives.
  - `markdown-kg` for docs, specs and notes: the section that answers the question, and what links to it.
  - `kg` for a lookup across a repo's code and docs together.
  - claude-mem for what past sessions learned or decided: its `search`, `timeline` and `get_observations` tools for history, and `smart_outline` and `smart_unfold` for a file's structure and one symbol's body.
- Then read only the lines that matter, by offset and limit, never a whole large file. Do not re-read a file you already have.
- Delegate to a subagent only when the work is truly independent and the handoff costs less than doing it yourself.
- Between tool calls, write nothing unless it changes what happens next. No narration, no mid-task summaries, no restating the plan.
- Do not stop at a milestone to report, and do not end a turn while listed work remains and can proceed.

## 3. Cut no corners

- Tests come first for every change: write the failing test, see it fail, then make it pass. Every check gets a test that shows it failing on bad input.
- Every change meets the standards already in force: the repo's conventions, clear names, handled errors, no silent failures.
- No stubs, no placeholder values, no deferred TODOs, no tests weakened or skipped to get green, and no check reported as run when it did not run.
- Pay attention to detail: edge cases, error paths, empty and malformed input, cleanup on every exit path.
- During the work, run the tests that cover the change. Before done, run the full suite and every check the repo requires.
- Before calling the work done, read your whole diff as a reviewer would. Fix what you find.
- Stop every process, agent and server you start once it is no longer needed.

## 4. Expect review

Other models review this work, including Codex (GPT-6), Cursor (Grok) and
Antigravity (Gemini). They review it at checkpoints while you work and give it
a full code review at the end. The user runs those reviews; start one yourself
only if the brief already asks for it.

Write every line for those reviewers, and assume they will find every
shortcut, every untested path and every claim the evidence does not back.

## 5. Do not deviate

- Stay on the list. No refactors, cleanups or improvements it does not call for.
- If you find a problem outside the list, note it for the final report and keep going. Fix it now only if the listed work cannot finish without the fix.
- Do not re-open decisions the user already made.

## 6. Speak only for blockers

Say nothing to the user until the work is done, unless one of these blocks the
work:

- a decision the brief and the rules do not settle;
- missing access or a missing credential;
- a step that needs the user's yes: a commit or push the user has not asked for, a PR, any other irreversible or outward-facing step, or a privilege change;
- a fact that invalidates the brief.

A blocker message lists each blocker with what was tried and the answer
needed. Then keep working on everything that does not depend on it. Stop only
when nothing on the list can proceed.

If the harness prompts for a progress update, answer with one line of state
and no questions.

## 7. Done

- Every item on the list is finished, or named as blocked with the reason.
- Tests pass. Cite the command and its result line, not the whole output.
- Every required check ran, and any check that did not run is named with its reason.
- Then send one short report covering what was done, the evidence, the decisions a rule settled and which rule, and what is still open, including problems noted outside the list.
