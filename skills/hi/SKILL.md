---
name: hi
description: >-
  Orients a new session from the handoff, available Git state and one next-work pointer. Use /hi to
  get up to speed and identify the next action. Read-only. For a running command, check that command
  directly.
disable-model-invocation: true
---

# /hi - session-start orientation

Get up to speed in a few reads, then start work. **Read-only: it never writes, edits or logs.** Mid-task, to save state, use `/notes` or `/reflect` instead.

If the user asks about a job already running, check that job directly and skip orientation.

## Read

Use only the requested project. In a folder of projects, resolve the name from the supplied path or index. If it is ambiguous, ask which project to resume. Read the handoff and local state together, then follow its one pointer.

1. **The handoff:** `tasks/handoff.md`. Its **Next** section is the session's work; its **Later** section is not, so nothing in it is reported or opened. A handoff without those sections: its first next item is Next, the rest is Later. No handoff: `tasks/plan.md`, else the selected vault's `index.md` or project `README.md`.
2. **Git when present.** Check local status, upstream and latest commit. Refresh remote refs only if needed and authorized. Say when using cached refs. Outside Git use the handoff or the supplied project index.
3. **The Next item's pointer, and only that:** the single spec section or story it names. Stop there: do not open `tasks/plan.md` (when `tasks/handoff.md` exists), source files, tests, or `gh pr view` during `/hi` unless the user also requested that work.

A missing pointer is a finding. Name it and use the nearest available source. No memory store is required.

## Report

If asked only for the next action, give it once in the requested format and stop. Include a missing pointer only if it blocks that action. Otherwise give up to three short lines.

- **Project.** Give the selected project and, where Git is available, branch and tree status.
- **Next:** the one item, its done line, and any fact the reads found that changes it (work the handoff calls done that never landed, a path it names that does not exist).
- **Needs your word:** only a decision that blocks the Next item; omit the line when there is none.
- If the user already requested the work, proceed. Ask only when a decision blocks progress.

Later items, rulings, other slices and other open decisions are not reported: they are in the handoff for when they become Next.
