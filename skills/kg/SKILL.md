---
name: kg
description: >-
  kg is the front door to a repo's knowledge graphs - one search over its code and its
  docs together, a file outline, and any hit opened by id, over the code-kg and
  markdown-kg engines. MUST be used for ANY lookup of where something lives in a repo -
  where X is handled, described, implemented, configured or mentioned, in code or in
  notes, however casually asked - before grepping or opening files one by one, and to
  outline a file (its classes, functions or headings) before reading it whole. Answers
  carry lane labels (code, docs, kb) and say which graphs were searched and how fresh
  each was. Structural questions - callers, imports, blast radius, dead code, data
  stores, where an asset is used - go straight to code-kg; corpus work - backlinks,
  timelines, ingesting a vault, finding its broken links - goes straight to
  markdown-kg. A file-name lookup is a plain file search.
compatibility: Needs the lib/ folder of the repo it ships in (lib/kg_core.py) and the code-kg and markdown-kg skills beside it, with python3 3.9 or newer.
metadata:
  ships: repo-lib
---

# kg

One product, two engines. Each graph is a lane: the code lane is the repo,
indexed by code-kg, and each docs lane is a notes folder (`docs/`, `kb/`,
`PROJECTS/<NAME>/`), indexed by markdown-kg. `kg` finds the lanes, searches
them together, and opens what it found. It reads and never writes; an engine
refreshes its own store when its files changed.

EXECUTE `scripts/kg.py` via Bash. Every command takes `--json`.

| Command | Does |
|---|---|
| `kg.py graphs [path]` | every graph around `path` with its stored ingest time, plus lanes holding notes with no graph |
| `kg.py search [path] "<question>"` | one fused, lane-labeled hit list from every lane, then the scope |
| `kg.py outline <file> [--depth N]` | a code file's classes, functions and methods, or every heading of a note, in order and indented by nesting, each with its id; no bodies. `--depth 2` keeps H1 and H2, `--depth 1` a file's top-level definitions. Takes the file itself, not the repo |
| `kg.py links <file>` | what one file links to: a code file's imports, or a note's links to notes and to code files |
| `kg.py backlinks <file>` | what links to one file, from every graph: code importers, the note's own lane, and notes in other lanes that link to it by path |
| `kg.py read [path] '<id>'` | one symbol, line range, section or whole note, by the id `search`, `outline`, `links` or `backlinks` printed |

`path` defaults to the current folder. Run from the repo and leave it out:
some shell-write guards read a bare `.` beside a quoted `>` as sourced code.

`search` takes `--lane <label>` (repeatable) to search only some lanes,
`--limit N` (default 10), and `--tests` to keep test files in place; by
default code hits in test files (`search.test_patterns` in the workspace
config, else `tests/`, `test_*`, `*_test.*`, `*.spec.*` and the like) rank
after the rest, and the scope says how many. A lane searched without a
refresh whose notes changed since its last ingest is marked `STALE` (by file
time, so a touch with no edit counts); a lane too large to check says so.
`graphs` prints lane paths from the workspace root and hints: no code graph
(with the command and the files it creates), and folders holding notes
outside every lane.

## Workflow

1. `search` first. Each hit line is `<id>  <title>`; markdown hits add a
   snippet.
2. `outline` a file a hit points into when the hit alone is not enough.
3. `read` the one symbol or section you need. Quote the id: section ids hold
   spaces, `#` and `>`, as in `kg.py read 'docs:SPEC#Goal > Scope'`.
4. `links` and `backlinks` on that file to follow it into the rest of the
   repo, code and docs alike. Each row's `id` opens with `read`; a row with no
   id points outside every graph.

## Reading the answer

- **Ids** are `<lane>:<native id>`: `code:src/app.py::Invoice.total` (symbol),
  `code:src/app.py:40-88` (range), `code:src/app.py` (file), `docs:SPEC#Goal`
  (section), `docs:SPEC` (whole note).
- **Ranking** fuses lanes by reciprocal rank: each lane's best hit comes
  before any lane's second, and ties go code, then docs lanes in order.
- **One owner per file.** A note inside a docs lane is answered by
  markdown-kg, by section; code-kg answers for everything else, markdown
  outside the lanes included. The same note never appears twice.
- **Scope** closes every answer: `searched` (each lane with the candidates it
  found and its ingest time), `skipped` (`not selected`, `failed: <why>`, or
  `no searchable terms` when every word is a stopword; both engines then
  report `status: NO_TERMS` and search nothing) and
  `not indexed`. Zero hits means no keyword match in those lanes as of those
  times - nothing more. The code lane and the first selected docs lane are
  refreshed before the search; other docs lanes are searched as last ingested.
- **Link rows** carry `path` (repo-relative), `id`, `kind` (the engine's
  edge kind, such as `from-import` or `wiki/link`), `status` and `at` (where
  the link is written). A note's link to a file the code graph holds is
  `resolved`, though markdown-kg alone calls it `external`. Note rows add
  `sections`: every section that writes the link, with how many times.
- A `read` of a section edited since its last ingest can come back unknown.
  Search again with `--lane <that lane>`, which refreshes it.

Exit codes: 0 ran (zero hits or links included, and `graphs` finding none);
1 no graph holds the path, every lane failed (for `links` and `backlinks`,
any lane failed and none returned a row), or an id that names no lane or
does not open; 2 usage (bad flag, `--limit` below 1, unknown lane, missing
path).

## Lanes and the workspace config

- The standard spots are `docs/`, `kb/` and `PROJECTS/<NAME>/` (and the code
  graph at the repo root). A graph anywhere else is found only through the
  workspace config or when the path you pass is inside it.
- The config lives in the workspace root's `.kg/`: `kg.json` (committed,
  structure) and `kg.local.json` (gitignored, wins key by key, for anything
  that names private folders). `lanes.extra` lists more lane folders, in
  order (`"."` makes the root itself a lane, labeled `root`); `lanes.exclude`
  leaves lanes out of default search, and `--lane` still reaches them.
  `graphs` prints any config problem.
- A graph at the workspace root is the `root` lane, seen from anywhere
  inside the workspace. Its `.kgignore` is also code-kg's, so a folder kept
  out of a root vault stays out of a root code graph too.
- A note belongs to the deepest lane that holds it and does not ignore it.
  A path inside a lane off the standard spots (other than `root`) searches
  that lane alone; an undeclared one is flagged `LEGACY` in `graphs`.

## No graph yet

`graphs` names the lanes that hold notes and no graph. Index each with its
engine, from the folder that holds this skill and its siblings:
`code-kg/scripts/code_kg.py ingest <repo>` for the code lane, and
`markdown-kg/scripts/markdown_kg.py ingest <lane folder>` for each docs lane.

## Going deeper

`references/engines.md` maps each engine's own commands: callers, impact,
dead code, data stores and assets in code-kg; backlinks, timelines,
properties and link repair in markdown-kg.
