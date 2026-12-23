# <PROJECT> Knowledge Base

The shared operational history for the <PROJECT> repository. One line on what this repository delivers and for whom.

The contract every note here satisfies is in [AGENTS.md](AGENTS.md). Read it before writing. Once the vault is too large to read whole, search it and read one section at a time rather than opening files; the contract says how.

## Owned by the repo

This vault sits in a code repo, and the repo's own files hold these roles. The vault cites them by path and does not repeat them.

| Role | Owned by |
|---|---|
| Requirements, design and current truth | the repo's `SPEC.md`, in `docs/` or at the root |
| Decisions | `docs/adr/` |
| Solution designs | `docs/designs/` |
| Concise shipped changelog | `CHANGELOG.md` (verbose release notes and staged upcoming releases live in [notes-release-notes](notes-release-notes.md)) |
| Active plans, handoffs and raw research | `tasks/` and `tasks/research/` |

## Notes

- [notes-general-notes](notes-general-notes.md) - Chat threads and loose notes that fit no other log, one dated section per conversation or entry.
- [notes-learnings](notes-learnings.md) - Durable mechanical facts, one dated section per sweep, written to outlive the threads that produced them.
- [notes-pr-reviews](notes-pr-reviews.md) - Story and pull-request reviews, each section carrying the item under review and its comment thread.
- [notes-questions](notes-questions.md) - Open questions with no answer yet.
- [notes-release-notes](notes-release-notes.md) - Verbose release notes and staged upcoming releases, covering what changed, why, reader actions and who has acted.
- [notes-updates](notes-updates.md) - Status, team, ownership, assignment and delivery updates, one dated section per update.

## Work

- [user-stories](user-stories.md) - The live board.
- [user-runsheet](user-runsheet.md) - The steps the user runs: what to do, where, in what order, and what blocks what.
- [user-stories-backlog](user-stories-backlog.md) - Work that is not on the live board yet: blocked, untracked or parked.
- [user-stories-completed](user-stories-completed.md) - Cold storage for finished work.

## Change history

- [log](log.md) - What was added, removed, renamed or materially changed, and when.

> [!note] Growing this index
> Add a group as its family gains a first note: `NN-<slug>` notes under "Reference", `agents-<slug>` under "Agent records", `code-<repo>` under "Code" and `docs-<origin>` under "Docs". Every entry is a markdown link plus the note's own `description` line, so this index and the note never disagree about what the note is for.
