# A vault in a repo, and workspaces of several projects

The repo's folders and what goes in each are the repo layout in the `repo` skill's
`references/layout.md`. This file covers only what is particular to the vault.

## Skills that write `kb/` notes

Each writes within the vault contract in `kb/AGENTS.md`:

- `sprint-board` defines the format of `user-stories.md` and `user-stories-completed.md`.
  The agent edits those two when the user asks or when `sprint-board` runs.
- `gather-learnings` sweeps into `notes-learnings.md`, `notes-questions.md` and `notes-updates.md`, and drains finished steps from the run sheet.
- `get-ready` writes steps and briefs into the run sheet, `user-runsheet.md`.
- `compact-notes` rewrites meeting-note sections in place.

All four `user-stories*` notes (`user-stories.md`, `-backlog`, `-completed`, `-research`) stay together in `kb/`.
The backlog note is the vault's own working file, edited by any agent on request.
`user-stories-research.md` is the user's scratch note while working stories, drained into `notes-learnings.md` at the end of each increment.
A story picked up for work gets a `tasks/` item that points back at it.

## Workspaces of several projects

A workspace keeps each project's vault in `PROJECTS/<NAME>/`, beside a knowledge engine that queries across them.
There the vault is the project's working folder, and a `PROJECTS/<NAME>-DELIVERABLES/` sibling stands in for `docs/`:
it holds the ADRs, designs, guides and runbooks the project ships, and has its own graph, found like any project folder.
A vault inside a repo has no deliverables sibling; its ADRs and designs go to the repo's `docs/`.
