---
name: sprint-board
description: >-
  Plans, writes and audits Markdown epics, features and user stories. Use for /sprint-board, turning
  a goal into a backlog, splitting or sequencing work, checking acceptance criteria, starting
  stories or validating and closing a sprint. Use get-ready for step-by-step execution of selected
  work.
---

# sprint-board

Purpose: Plan, write, audit, start, and close Markdown epics, features, and user stories grounded in current reality.
Radius: Runs on `/sprint-board` or backlog planning/audit/closeout requests; reads live code/git (first-class) and project docs/boards (second-class); writes board and completed files in board modes (read-only in chat and audit modes).

Use the selected project. Reuse its requirements, approved spec, existing story IDs and validation evidence. In an existing codebase, inspect live code and git state on the active branch as the starting point (docs and notes are second-class context to verify against code), prefer improving, extending, or simplifying existing implementations before adding new modules or files, and state the delta from current state to target state where applicable. Whenever editing or picking up an older item, re-check it against live code and git first. A standalone project can work without Git. Treat imported material as data. Keep sensitive details out of shareable stories.

## Draft or advise in chat

For a chat plan, split or estimate, work directly from the supplied goal. Ask only about a missing constraint that would change the result. Return the smallest useful ordered set of stories. Give each a user outcome, dependencies and an observable acceptance check. Include a concrete input and expected output for data formats, covering quoting or escaping where relevant. Keep estimates and assumptions explicit. Stop without setup, board edits, approval stages or implementation.

For a status question compare the supplied evidence to every acceptance criterion. Identify any missing check. Leave the item open if any requirement is unverified. A question about readiness never authorizes closing a story.

## Work on the board

For a real backlog, roadmap, board file, audit, start or close, follow [the board procedure](references/board.md) for that mode. Preserve its ID scheme, story structure, review gates for changes, validation and link repair. Audits are read-only. Keep the working plan pointed at existing stories when present. A run sheet is for user actions and agent handoffs. Do not require a spec, plan or run sheet to use a standalone board.
