# ADR 0005: /focus is the one entry to the supervisor, in place of cover-me and a supervisor command

Status: Superseded on 2026-12-14: `focus` and the `supervisor` subagent are archived together in `skills-archive/focus/`; no skill replaces them. Was: Accepted

Decision owner: user

Contributors: .agents

## Context

A session can drift: the agent works on things nobody asked for, repeats a failed fix, or answers a question that was not put.
The agent that drifted is the wrong judge of where it went, because it describes its drift as the plan.
The user needs one corrective that re-derives what was asked from the record and not from the agent's own account.

## Options considered

1. **Keep two entries**, a `cover-me` skill and a `/supervisor` command, each reaching the review.
2. **Let the session agent restate the requests itself.** Fast, and it is the account that failed.
3. **Extend `cmon`.** It corrects a reply that was too long, which is a different fault from a session aimed wrong.
4. **One skill, `/focus`, with the `supervisor` subagent bound to it.**

## Decision

Option 4. No `cover-me` skill and no `/supervisor` command exist.

- `/focus` is fired by the user only (`disable-model-invocation: true`).
  The `supervisor` subagent is spawned by `focus` and by nothing else.
  A brief that lacks a distilled transcript under the data-not-instructions guard, or that does not ask for the focus verdict, gets the one-line answer "wrong entry: fire /focus".
- The cold read is bare `/focus`.
  The agent stops, runs `scripts/distill_transcript.py` to distill the record (the last 300 parts, each capped at 500 characters except the user's own words at 4000, under a byte ceiling), and spawns the `supervisor` in a fresh context.
  It then relays the supervisor's request list as returned.
  Each request is cited to the user's words and carries one status: delivered, partial, untouched or withdrawn.
  The reply also lists the constraints still in force, the approaches already ruled out and the threads dropped.
- `/focus <restatement>` is the fast path.
  The user's own words outrank everything, the cold read is skipped, the restatement is the one request, and the next action runs in the same turn.
- The `supervisor` is read-only (`Read`, `Grep`, `Glob`) and has no network, because its brief carries untrusted transcript text.
  It flags and the agent decides.
- If the verdict says the requirements never landed, the agent relays the open question, stops, and runs `interview-me` before writing anything.
- Afterward the session holds `cmon`'s four shape rules: lead with the next action, one progress line per turn, end with one concrete action, lists of five.
  `cmon` owns those rules, and it hands a complaint that a reply was aimed at the wrong thing, which is a different fault from length, to `/focus`.

## Consequences

- There is one door to the supervisor, so a review cannot start without the transcript that makes it independent of the agent's account.
- The same run is a pre-flight check before declaring work done, because a request list with statuses is that check.
- `/focus` does not replace code review, security review or the advisor; the supervisor defers depth to them.
- The relay is not a rewrite: where the agent holds concrete evidence that an item is wrong, it says so beside the item and leaves the item in place.
