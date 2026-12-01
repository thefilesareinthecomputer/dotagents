# Graphs, scope and link statuses

How markdown-kg finds the graphs around a path, what a query result covers, and what each
file-link status means. Which folders a repo has, and what goes in each, is the repo layout
in the `repo` skill's `references/layout.md`.

## Graphs

- **markdown-kg keeps one graph per folder or project vault:** `docs/.kg/`, `kb/.kg/`, `PROJECTS/<NAME>/.kg/`.
  Folders are never merged into one index; queries join them at read time.
- **`tasks/` has no graph, and no graph query ever covers it.**
  Read its files directly, or search them with `grep`. `hi` reads the hot files at session start;
  `backlog/` and `completed/` are read only when needed.
- **code-kg keeps one graph per repo,** in `.kg/` at the repo root.
- **A label names a graph:** its folder's path from the workspace root, such as `docs`, `kb` or `PROJECTS/ALPHA`.
  The workspace root is the first folder, walking up, that holds `PROJECTS/` or `.git`, else the home folder, never above it.
- **`markdown-kg graphs <path>` lists every graph around a path** with its label and ingest time.
  It also lists folders that hold notes but have no graph, and a legacy `docs/kb/` graph.
- **A folder with notes and no graph** gets one with `markdown-kg init <folder>` followed by `markdown-kg ingest <folder>`.
  For `kb/`, the vault scaffolder does both.
- **The tools call each graph folder a lane:** kg's `--lane` flag and `lanes` output, and the workspace config keys.
  A workspace's `.kg/kg.json` declares more graph folders under `lanes.extra` and drops some from default search
  under `lanes.exclude`.

## Reading a query result

A **scoped miss** is a query that found nothing in the graphs it searched.
It says nothing about the graphs it did not search, and nothing about `tasks/`.

- **`search`, `query`, `links`, `backlinks`, `refs` and `stats` print their scope first,** and so does code-kg's `docs`:
  which graph they searched and when it was last ingested, which graphs they did not search,
  and which folders hold notes but have no graph.
  With `--json` the scope goes to stderr as one JSON line, and stdout is unchanged.
- **A zero-result answer from `search`, `query`, `links`, `backlinks` or `refs` ends with the widen command:** `This covers only <labels>. To widen: <command>`, or `This covers only <labels>; no other graph was found.` when there is nothing left to search.
  For `search`, `backlinks` and `refs` that is the same command with `--all`; for `query` and `links`
  it is the same command on each other graph; for a folder with no graph it is the `init` and `ingest` that index it.
  Run it before concluding that something does not exist.
- **`search --all`** searches every graph and labels each hit `[<label>]`.
  `read <vault> <section-id> --graph <label>` opens a hit from another graph.
- **An unresolved bare `[[Name]]`** may exist in a sibling graph; `search --all` can say.

## Link statuses

A link to a file, as opposed to a wikilink to a note, gets one status, computed each time a command reads it.
The first row that matches wins:

| Order | Status | Meaning | What to do |
|---|---|---|---|
| 1 | `unresolved` | the target does not exist on disk | the only broken status: fix or remove the link |
| 2 | `forbidden` | a committed file points at a file in this repo that is not committed | graduate the target into `docs/` and repoint, or drop the link |
| 3 | `external` | the target exists outside this graph's folder, including outside the repo | nothing; normal for a `kb/` note citing `docs/` |
| 4 | `resolved` | the target exists inside this graph's folder | nothing |

- **Committed** means listed by `git ls-files` and not under a `holdback` glob. A source that is not committed never yields `forbidden`.
- **`holdback`** is set per graph, in that graph's `markdown-kg-config.json`. A private repo that tracks folders it never
  publishes (it publishes a filtered public copy) lists them there, anchored at the root, such as `["/tasks/", "/_RESEARCH/"]`.
  When the repo gitignores `.kg/`, that config is per station: keep the list with the repo's publishing notes and set it
  again on each station and after a rebuild.
- **A backticked path** counts when it resolves to a file, against the repo root first and then the note's folder.
  One that resolves to nothing is ordinary text, never `unresolved`, so a note can name a file that does not exist yet.
- Wikilinks between notes keep their own statuses (`resolved`, `unresolved`, `ambiguous`, `ignored`).
- `links --forbidden` lists the forbidden links and exits 3 when there are any; outside git it says the check did not run.
  In a repo with a `docs/` graph, the commit hook runs it on `docs/` and blocks the commit until they are fixed.
  A committed `kb/` (a team repo) is checked by running `links --forbidden` on `kb/` by hand.
