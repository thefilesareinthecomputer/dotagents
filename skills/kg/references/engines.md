# The two engines behind kg

`kg` covers finding, outlining, reading, and one file's links both ways
(`kg links`, `kg backlinks`), across code and docs together. Everything else
is an engine command, run directly. `<skills>` is the folder that holds this skill and its
two siblings:

    python3 <skills>/code-kg/scripts/code_kg.py <command> <repo> [args]
    python3 <skills>/markdown-kg/scripts/markdown_kg.py <command> <lane folder> [args]

Each engine's own SKILL.md documents every command, argument and flag.

## Lanes and which engine owns a file

A lane is one graph. The code lane is the repo root, indexed by code-kg.
A docs lane is a notes folder at a fixed spot - `docs/`, `kb/`, or a
`PROJECTS/<NAME>/` folder and its own `docs/` and `kb/` - indexed by
markdown-kg, one graph per folder. `kg graphs` prints each lane's label, which
is what `--lane` takes.

| File | Engine |
|---|---|
| A note inside a docs lane | markdown-kg, by section |
| Code, config, scripts, and markdown outside the lanes | code-kg, by file and symbol |
| Images, audio, video, PDFs | neither reads them; both link to them (below) |

## Questions and the command that answers them

| Question | Engine | Command |
|---|---|---|
| What imports this file | code-kg | `importers <file>` (follows barrels) |
| What this file imports | code-kg | `imports <file>` |
| What calls this symbol, and what it calls | code-kg | `callers <symbol>`, `callees <symbol>` |
| What breaks if this changes | code-kg | `importers`, `neighbors <file> --depth N` |
| How two files connect | code-kg | `path <a> <b>` |
| What is dead | code-kg | `dead`, `dead --symbols` |
| What the tests never run | code-kg | `coverage run`, then `coverage report` |
| What subsystems exist | code-kg | `components`; `index --out <file>` writes a repo map |
| Where the data lives, and who reads it | code-kg | `data`, `flow`, `touches` |
| Where an image or recording is used | code-kg | `importers <asset>` |
| Entry points | code-kg | `entrypoints` |
| TODO, FIXME and custom comment markers | code-kg | `annotations` |
| `**MARKER**:` annotations in notes | markdown-kg | `annotations` |
| What links to this note | markdown-kg | `backlinks <note>`, `links <note>`; `kg backlinks` adds code and the other lanes |
| What notes link to this code or asset file | markdown-kg | `refs <file>`; `kg backlinks <file>` asks every lane plus code-kg at once |
| The code a note points at | markdown-kg | `code <note>` |
| Notes close to this one | markdown-kg | `related`, `neighbors`, `communities` |
| What happened when | markdown-kg | `timeline`, `during`, `trajectory`, `themes`, `trends` |
| Frontmatter and tags | markdown-kg | `props`, `tags`, `fields` |
| Broken or ambiguous links | markdown-kg | `links --unresolved`, `stats` |
| What changed since the last ingest | both | `diff`, after an `ingest --keep-previous` |
| Every file by folder | both | `tree` |

## Assets

Media files are listed by both engines and read by neither.
- code-kg links a literal path in code (`"assets/logo.png"`, an HTML `src`) to
  the file when it exists in the repo, so `importers <asset>` lists its users.
- markdown-kg records `![alt](x.png)` and `![[x.png]]` alike as links to a
  file, so `refs <asset>` lists the sections that show it, and a missing one is
  on the `links --unresolved` worklist.
