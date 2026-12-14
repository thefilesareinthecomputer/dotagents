---
name: kg
description: >-
  kg finds things in a repo's code and notes and checks its links, offline and stdlib-only, from
  one .kg/ at the repo root. find lists every hit of a name or pattern grouped under its enclosing
  function, class or heading, with the true total; search ranks sections by full text, a definition
  or heading named by the words first; outline lists a file's headings and definitions and open
  prints one; links reports every markdown link, wikilink and anchor that does not resolve. Works
  in a large codebase with no vault and in an Obsidian or OKF markdown vault. Use when asked where
  something is defined, handled or described across many files, to outline a large file before
  reading it, or whether a vault's or docs folder's links resolve. A single known file is a plain
  read; a one-word lookup in a small repo is a plain grep.
---

# kg

One script, `scripts/kg.py`, that a person runs from a shell the same way an agent does (T12). It reads the repo and writes nothing, except `init`, which writes `<root>/.kg/` only. The root is the folder holding `.kg/kg.local.json`, else `.git`, else the current folder, so every command works from any subfolder; a file is named from the current folder or the root.

## Commands

```
python3 <skill-dir>/scripts/kg.py init                    # once per repo: writes .kg/kg.local.json
python3 <skill-dir>/scripts/kg.py find 'delay_for'        # every hit, under its function or heading
python3 <skill-dir>/scripts/kg.py search retry backoff    # sections ranked; a named definition first
python3 <skill-dir>/scripts/kg.py outline src/big_file.py
python3 <skill-dir>/scripts/kg.py open docs/design.md 'Retry policy'
python3 <skill-dir>/scripts/kg.py links [kb docs] [--check]  # broken links, wikilinks, anchors
```

Each takes `--in code|tests|docs|vault|other` to keep to one lane, `--json` for one object (`command`, `root`, `total`, `results`, `skipped`), and `--root DIR`. `find` takes `-i` and `--regex`.

- **`.kg/kg.local.json`** says where the repo keeps its code, tests, docs and vault, and what to `exclude`. `init` fills it from the usual folder names (`src`, `tests`, `docs`, `kb` and the like) and lists build output (`build`, `dist`, `target`) under `exclude`; edit it to match the repo. `.kg/` keeps itself out of git. With no config every file is searched and labeled `other`.
- **Nothing is cut silently.** `find` prints every hit and the true total. A file kg could not read (a link, over 2 MB) is named on stderr and in `skipped`.

| Exit | Meaning | Do |
| --- | --- | --- |
| 0 | the command ran; an empty result says so (`total` 0) | use the output; on nothing found, widen the pattern once |
| 1 | only `links --check`: a link does not resolve | report each broken link |
| 2 | usage, an unreadable config, a missing file or section, a `links` path with no markdown file | fix the call from the message once; a second exit 2 goes to the user |

## When it beats grep, and when it does not

`find` beats a plain grep when the question is "which functions or sections use this": the grouping saves opening each file. `search` helps when the words are known but not the exact name. For a single exact string in a small repo, grep is as good and kg adds nothing. Whether kg pays on real tasks is measured, not assumed: `evals/battery.json` and `skill-design`'s `references/evals.md`.

## Tests

`python3 -m unittest discover -s <skill-dir>/tests`: one small repo with code, tests, docs and a vault, every command run end to end, under a second.
