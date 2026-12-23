# Agent rules for this repo

What this repo is, in one or two sentences.

## Layout

- `docs/` holds lasting docs: `SPEC.md` (what the system is), `adr/` (decisions), `designs/`, `guides/`.
- `tasks/` holds the agent's working notes: `plan.md`, `handoff.md`, in-progress `SPEC-<NAME>.md`, `backlog/`, `completed/`, `research/`.
- `kb/`, when present, is the project's knowledge vault; its own `AGENTS.md` is its contract.

## Branches

Work lands on `develop`. `main` takes changes only by a pull request from `develop`, merged with a merge commit.

## Commands

- Test: the command that runs this repo's tests.
- Run: the command that starts it, if it runs.
