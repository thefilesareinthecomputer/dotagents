# Repo layout - where project knowledge lives

This is the one statement of a repo's folder layout.
Skills that read or write `docs/`, `tasks/` or `kb/` link here and do not restate it.
The checks behind it are the `layout.*` and `gitignore.baseline` rules of `../scripts/repo.py`, with their values in `../standard.json`.

## Contents

- The three folders
- Where things go
- Graduation
- Link direction
- Older layouts

## The three folders

| Folder | Holds | Written by | Tracked in git |
|---|---|---|---|
| `docs/` | Lasting, verified knowledge: `SPEC.md`, `ARCHITECTURE.md`, `adr/`, `designs/`, `guides/`, `research/` | the agent, once the content is real | yes |
| `tasks/` | The agent's working notes: `plan.md`, `todo.md`, in-progress `SPEC-<NAME>.md`, `backlog/`, `completed/`, and records such as `boards/`, `reviews/` and `supervisor/` | the agent | not in a public repo |
| `kb/` | The project's knowledge vault: the user's run sheet, `notes-*` logs, `user-stories*` notes, learnings, questions | the user, and agents through the vault skills or when the user asks | not by default; yes in a private team repo |

- `README.md`, `AGENTS.md`, `CLAUDE.md` (one line, `@AGENTS.md`) and `CHANGELOG.md` stay at the repo root, where tools and hosts look for them.
- A repo with a command-line surface carries a README section titled "How to drive this repo's CLI", directly after the intro, install and quick start: the commands a person runs by hand, beside the agent that usually runs them. `audit` reports its absence or a late position as `layout.readme_cli_section`.
- `tasks/` is gitignored when the repo itself is public. Whether `kb/` is tracked is the repo's `.gitignore`'s call.
- `kb/` is a flat vault seeded by `project-knowledge-vault`. Its own `AGENTS.md` is the vault contract: every note role, its format and its writer.
- A publish copy of a private repo (a public mirror) holds none of `tasks/`, `kb/` or private research.

## Where things go

| Content | Goes to |
|---|---|
| A feature spec being built | `tasks/SPEC-<NAME>.md` |
| A written spec nobody is building yet | `tasks/backlog/` |
| The current workstream and the session handoff | `plan.md` and `todo.md` in `tasks/` |
| The plan of record for a large initiative the agent runs | `tasks/boards/<initiative>.md`, in `sprint-board`'s format |
| Shipped records and retired specs | `tasks/completed/` |
| What the system is: invariants, boundaries, constraining decisions | `docs/SPEC.md` (a repo that has not moved keeps it at the root) |
| How the parts fit together, when `SPEC.md` outgrows it | `docs/ARCHITECTURE.md` |
| A decision with the options that were weighed | `docs/adr/NNNN-title.md` |
| A solution design for a feature | `docs/designs/` |
| A guide or runbook the repo ships | `docs/guides/` |
| Research in progress, raw: agent findings and outside material for work in flight | `tasks/research/` |
| Research verified and worth keeping | `docs/research/`, graduated from `tasks/research/` |
| The project's stories as the user sees them | the `user-stories*` notes in `kb/` |
| The user's steps for the work in flight | `kb/user-runsheet.md` |
| Meetings, chat, email, status updates | the matching `kb/notes-*` note |
| A durable fact learned during the work | `kb/notes-learnings.md` through `gather-learnings`, then `docs/` once graduated |
| An open question | `kb/notes-questions.md` |
| Any other vault role (received documents, code dumps, `index.md`, `log.md`, the BRD) | where the vault contract in `kb/AGENTS.md` says |

The agent's own queue stays in `tasks/`; the run sheet holds the steps for the work in flight, as the vault contract describes.
When the repo has a `SPEC.md` (in `docs/` or at the root), it covers what a vault's BRD and north star would, so the vault does not seed those two.

## Graduation

Content moves one way, into `docs/`, and only once it is real.
Real means built and signed off by the user ("accepted" in an ADR means the same), or verified and approved by the user.

- **Agent work.** A `tasks/SPEC-<NAME>.md` is built and signed off, then moves to `tasks/completed/`.
  Its durable facts graduate into `docs/`: what the system now is becomes a `SPEC.md` section,
  and a choice between options becomes an ADR.
- **The user's knowledge.** A verified `kb/` learning graduates into `docs/` when the user approves,
  usually as a `SPEC.md` section. The `kb/` entry stays and gains the new file's path in backticks.
- **ADRs and designs** live in `docs/` from their first draft. Their status line (Proposed, Accepted) says whether they are real yet.
- **Who writes it.** `notes` and `wrap-up` propose graduations and write into `docs/` only on the user's yes.
  The one exception is correcting a claim that the session itself made false.

Nothing moves back out of `docs/`. A graduated fact that turns out wrong is corrected in place.

## Link direction

Links point toward `docs/`, never away from it.

| From | May cite |
|---|---|
| `docs/` | `docs/` and other committed files (code, skills, configs) |
| `tasks/` | `docs/`, `tasks/`, `kb/` and code |
| `kb/` | `docs/`, `kb/` and code; `tasks/` only while the note is not committed |

- A committed file never links to, or names by path, a specific uncommitted file.
  A link like that is dead for everyone who clones the repo.
  So a committed `kb/` note (in a team repo) follows the `docs/` rule and cannot cite a `tasks/` file.
- Naming a folder is fine: "agent working state lives in `tasks/`". A code span that names a folder is never checked.
- A `kb/` note cites a file outside the vault by its repo-relative path in backticks, such as `docs/adr/0003-cache.md`,
  as the vault contract says. Wikilinks stay for notes inside the vault.
- markdown-kg checks links and backticked file paths; its `references/graphs.md` has the statuses and the commit check.
  A bare path in plain prose cannot be checked, so that part of the rule is the agent's to keep.
- When `docs/` needs something that lives in `kb/` or `tasks/`, graduate it first, then cite the new `docs/` file.

## Older layouts

- **A vault at `docs/kb/`** moves to `kb/`, with `git mv` when it is tracked, then `kb/` is ingested.
  `markdown-kg graphs` lists such a graph as `legacy` and prints that instruction.
- **A root `SPEC.md`** still works: skills look for `docs/SPEC.md` first, then the root.
  Move it when the repo is next worked on. `repo.py audit` warns on both (`layout.retired_names`).
