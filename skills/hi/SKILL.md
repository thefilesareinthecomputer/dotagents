---
name: hi
description: Session-start orientation. Reads the repo's handoff and its git state, and any file the handoff points at, then gives a short briefing that ends in the single next action. Read-only, writes nothing, portable across repos. Triggers on "/hi", "get up to speed", "orient", "where are we", "catch up", "repo status" - but NOT for the status of an in-flight command, background task or test run in the current session (answer those from the session itself).
disable-model-invocation: true
---

# /hi - session-start orientation

Get up to speed in a few reads, then start work. **Read-only: it never writes, edits or logs.** Mid-task, to save state, use `/notes` or `/reflect` instead.

## Read

From the repo root (`git rev-parse --show-toplevel`, else the current folder), in one parallel batch:

1. **The handoff:** `tasks/handoff.md`, in full. It says what is in flight and where the detail lives. Where it has none, `tasks/plan.md`; where neither exists, the root `README.md`.
2. **Git:** `git status -sb`, `git log --oneline -10`, and `git fetch` then `git status -sb` again, so commits pushed from another station show.
3. **What the handoff points at, and only that:** a spec, a story, a review. Nothing else in `tasks/` is opened unless the handoff names it.

Memory index and recent activity are already in context from the session start; do not re-read them. A file that is missing is said, never guessed at.

## Report

A few lines, evidence over narration:

- **Branch and tree:** clean or dirty, ahead or behind, what is uncommitted.
- **In flight:** what the handoff says is next, and anything git shows that the handoff does not (work it calls done that never landed, or landed work it still calls open).
- **Waiting on the user:** decisions the handoff lists.
- **End with the single next action**, or a question when the handoff leaves a choice.
