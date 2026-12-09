# ADR 0003: code-kg and markdown-kg stay separate engines, joined by a CLI seam

Status: Accepted

Decision owner: user

Contributors: .agents

## Context

A repo with code and notes raises questions that cross the boundary: which doc sections describe a given source file, what code does this note point at, which note mentions this function.
code-kg indexes by file and symbol.
markdown-kg indexes by section.
Each has its own database, its own ingest and its own schema version (`INDEX_REV`), and each runs on the standard library alone.

## Options considered

1. **One merged skill.** A single engine and database for code and notes.
2. **An attached database.** Each engine keeps its database and opens the other's with SQLite `ATTACH` or a direct read.
3. **A CLI seam.** Each engine keeps its database and asks the other's command line for the answer.

## Decision

Option 3, plus one front-door skill.

- The units differ (symbols against sections), the edge semantics differ, and each schema version moves on its own, so the engines stay two.
- An engine reaches the other only through its CLI.
  `run_sibling` in `lib/kg_core.py` runs `<command> <subcommand> --json [flags] -- <args>` as an argument list with no shell and a 120 second timeout.
  `--` ends the options because the paths that follow come from corpus text.
  The sibling refreshes its own database first when its tree changed.
- The only thing an engine learns about the other's layout is the database path that marks an indexed vault or repo.
  It tests that the file exists, skips a symlinked store, and does not open it.
- Shared conventions live once in `lib/kg_core.py`, which both engines import: the `.kg/` folder layout, glob matching, the tree listing, read-only connections and the sibling runner.
- The `kg` skill is the front door.
  It finds the lanes (the code lane and each docs lane), searches them together, outlines a file, reads a hit by id and follows links and backlinks, and it never writes.
  It needs the `lib/` folder and both engines beside it.

## Consequences

- A missing sibling is reported in one line, and the command still answers from its own graph.
- A schema change in one engine does not break the other, because the other never reads its tables.
- Each cross-graph answer costs a subprocess call, bounded by the timeout.
- The few direct database reads are all read-only: `kg`'s check of whether the code graph indexed a file (an unreadable store counts as holding it and the engine's own answer decides), `kg graphs` reading each lane's stored ingest time (`stored_ingested_at`), and `Store.recorded_manifest`.
- Structural questions go straight to code-kg, and corpus work goes straight to markdown-kg; `kg` covers lookups that span both.
