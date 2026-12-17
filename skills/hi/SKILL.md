---
name: hi
description: Session-start orientation. Reads the repo's handoff and its git state, and any file the handoff points at, then gives a short briefing that ends in the single next action. Read-only, writes nothing, portable across repos. Triggers on "/hi", "get up to speed", "orient", "where are we", "catch up", "repo status" - but NOT for the status of an in-flight command, background task or test run in the current session (answer those from the session itself).
disable-model-invocation: true
---

# /hi - session-start orientation

Get up to speed in a few reads, then start work. **Read-only: it never writes, edits or logs.** Mid-task, to save state, use `/notes` or `/reflect` instead.

## Read

From the repo root (`git rev-parse --show-toplevel`, else the current folder), in one parallel batch:

1. **The handoff:** `tasks/handoff.md`. Its **Next** section is the session's work; its **Later** section is not, so nothing in it is reported or opened. A handoff without those sections: its first next item is Next, the rest is Later. No handoff: `tasks/plan.md`, else the root `README.md`.
2. **Git:** `git status -sb`, `git log --oneline -10`, and `git fetch` then `git status -sb` again, so commits pushed from another station show.
3. **The Next item's pointer, and only that:** the spec section or story it names. No other file in `tasks/` is opened.

Memory index and recent activity are already in context from the session start; do not re-read them. A file that is missing is said, never guessed at.

## Report

Three short lines and one question. One focus, not a survey:

- **Branch and tree:** clean or dirty, ahead or behind.
- **Next:** the one item, its done line, and any fact the reads found that changes it (work the handoff calls done that never landed, a path it names that does not exist).
- **Needs your word:** only a decision that blocks the Next item; omit the line when there is none.
- **End with:** "Start <the Next item's first step>?"

Later items, rulings, other slices and other open decisions are not reported: they are in the handoff for when they become Next.
