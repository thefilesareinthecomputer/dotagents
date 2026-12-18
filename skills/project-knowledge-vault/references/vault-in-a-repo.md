# A vault in a repo, and workspaces of several projects

The repo's folders and what goes in each are the repo layout in the `repo` skill's
`references/layout.md`. This file covers only what is particular to the vault.

## Skills that write `kb/` notes

Each writes within the vault contract in `kb/AGENTS.md`:

- `sprint-board` defines the format of `user-stories.md` and `user-stories-completed.md`.
  The agent edits those two when the user asks or when `sprint-board` runs.
- `gather-learnings` sweeps into `notes-learnings.md`, `notes-questions.md` and `notes-updates.md`, and drains finished steps from the run sheet.
- `get-ready` writes steps and briefs into the run sheet, `user-runsheet.md`.
- `compact-notes` rewrites meeting-note sections in place after backup.
- `pr-review` can save requested draft comments in `notes-pr-reviews.md`.

Each operation can use the existing Markdown directly. Record decisions once in `docs/adr/` and link from dated evidence to the decision heading. Preserve the timeline when an ADR is superseded. Keep raw research in the project's research folder.

All four `user-stories*` notes (`user-stories.md`, `-backlog`, `-completed`, `-research`) stay together in `kb/`.
The backlog note is the vault's own working file, edited by any agent on request.
`user-stories-research.md` is the user's scratch note while working stories, drained into `notes-learnings.md` at the end of each increment.
Where a plan exists, point to the active story section and update the link on graduation.

## Workspaces of several projects

A workspace can keep each project's vault in `PROJECTS/<NAME>/` without Git. Existing project folders can stay in place. Select by project name or path before reading notes. For a requested portfolio view, summarize each selected project separately and keep its source labels. An ambiguous write needs one destination.

For a separate checkout, use the supplied locations or a project index entry such as "Lake - scheduling service and reporting repo". Confirm the roles against the story, project documentation and actual interfaces. Keep private paths local. A project may use multiple repos. Search each root separately, compare by behavior and date, and cite the project plus the relevant section or code path. Never assume a matching story ID establishes a relationship.

In a seeded workspace the vault is the project's working folder, and a `PROJECTS/<NAME>-DELIVERABLES/` sibling stands in for `docs/`:
it holds the ADRs, designs, guides and runbooks the project ships, and is found like any project folder.
A vault inside a repo has no deliverables sibling; its ADRs and designs go to the repo's `docs/`.
