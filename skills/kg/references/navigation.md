# Explorer and command details

Use paths relative to the skill directory.

## Explore within a context budget

Start with `python3 <skill-dir>/scripts/kg.py explore` for an unfamiliar repo. Append a folder to browse it or a file to see its neighbors. These examples abbreviate that command to `kg explore`.

```
kg explore --view search --term "retry backoff" --kind code
kg explore src/client.py --line 42
kg explore src/client.py --view outline
kg explore src/client.py --view find --term delay
kg explore src/client.py --view read --line 42 --budget 2048
kg explore docs/design.md --view read --section "Retry policy"
kg explore docs/design.md --view related --section "Retry policy" --kind code
```

- Read the map first. A file shows its exact byte size, line count, enclosing section and adjacent section starts. Folder counts include nested files. Follow a path by passing it to `explore`. Use `--line` to move within a file. Zoom in with `--section` by heading, definition or starting line. Read, find and outline stay inside that section. Zoom out by passing its parent line as `--section` or removing the option. The map keeps file-level edges and focuses shared terms on the selected section.
- A map shows graph relationships, up to five inferred candidates and nearby paths. Shared terms suggest leads to verify. They can miss synonyms or point to unrelated files. Use `graph` for history. Use `related` for a wider sample of up to 30 candidates in the viewport. Search and related accept `--kind code|markdown` by extension even before init.
- Each page defaults to 12 rows and at most 4,096 UTF-8 bytes including metadata and the final newline. Set `--limit` and `--budget` (1,024 to 16,384 bytes). Repeat the same command with the returned `--offset`. Restart after edits. No session state is saved. JSON pages return `view`, `focus`, `results`, the next row offset in `next` (null at the end), and a skipped count.
- Read rows give a one-based line and column. Long lines continue in chunks. Find shows a window around the first literal match on each matching line. Search ranks up to 1,000 files. The byte cap applies only to explore. Outside it, `open FILE LINE --lines N` limits lines only and `find` prints every hit.

### Compare several locations

```
kg explore --pin "quiet hours" --pin morning --zoom section
kg explore --pin "quiet hours" --pin morning --zoom file --all-pins
kg explore --at docs/design.md:7 --at tests/test_client.py:1 --zoom graph
```

Repeat up to eight anchors on each call. Literal phrases match within a line, ignoring case. Pin a particular occurrence with `--at` and its repo-relative path and line. The numbers in results refer to phrases first, then locations, in order within each group. Give a folder or file to restrict the search.

Widen `--zoom` from `line` to `section` (the nearest preceding heading or definition), `file`, then `graph` (also one import or Markdown link in either direction). Each region shows one witness line per anchor. Indirect witnesses name the source file and relationship. More distinct anchors rank first, then fewer indirect hops. Use `--all-pins` for the intersection only. Co-occurrence is a lead to inspect. Reuse the same pins to zoom back in.

## Trace project evidence

Start with a question and one or two discriminating terms. Use `--kind markdown` for a decision or `--kind code` for an implementation. Inspect the matching section and verify the linked heading. A graph edge identifies a file. Read the supporting line before attributing a decision. Follow supersession links and distinguish proposals from accepted choices. For elapsed time, verify the decision date and the actual merge into the requested branch separately.

For a change, trace callers, imports, configuration and tests. Widen to related terms or co-changes for leads. Report the observed dependencies separately from plausible risks and missing coverage. Dynamic calls and deployment settings may be invisible to a text index.

### A story, separate notes and a checkout

Use only the selected project and repos. Run Explorer once per root. Match evidence by story section, component and behavior. Story numbers can repeat across projects. No shared index, copy or initialization is needed.

```
kg explore --root "$vault" --pin "$story" --pin "$topic" --zoom section --budget 1024
kg explore --root "$repo" --view find --term "$symbol" --budget 1024
```

If the intersection is empty, widen to one pin. Check dated headings in learnings and source notes against the requested calendar range. Follow the triggering event through the fix and its verification. Report an unknown cause if the chain stops at a symptom.

For branch overlap use the confirmed base in each checkout. Inspect a short list of unmerged refs, then check relevant paths on each candidate without switching branches.

```
git -C "$repo" for-each-ref --no-merged="$base" --sort=-committerdate --count=12 --format='%(refname:short) %(committerdate:short)' refs/heads refs/remotes
git -C "$repo" log -n 5 --format='%h %as %an %s' "$base..$ref" -- "$source_file"
```

Label cached refs, dates, scope and sample limits. Deduplicate mirrored commits by hash. Credit observed contributions only where appropriate. Neither a commit author nor a branch name establishes current ownership or live work. Without Git, report the available project evidence and the gap.

## Grouped words and routes

Alternatives apply to Markdown witnesses only. A literal wins over an alternate within a directly scanned region. At graph zoom a direct witness wins over a neighboring one, including a direct alternative over an indirect literal. The number in `alt` is the position of the option, starting at one. To try a different waypoint, repeat the call with another phrase. Never treat the two routes as independent corroboration.

Waypoints use graph zoom. Each page checks at most 100,000 adjacent edge rows across the origins, including repeated import keys. If the search reaches this limit, narrow the root or reduce the pins. It returns an error instead of a partial path. A folder restricts possible origins, targets and intermediate files. Without a path the current root is the scope. A lone file supplies the origin. Each pin is one group, with any matching occurrence eligible. A route uses the fewest edges per group to the selected target. Inspect the shared target in the page header. The steps give source lines for origins, edge direction, path and remaining hops. No common route means the recorded edges do not establish a shared path in scope. Missing text, skipped files and dynamic dependencies can leave real relationships invisible.

## Commands

```
python3 <skill-dir>/scripts/kg.py init                    # once per repo: writes .kg/kg.local.json
python3 <skill-dir>/scripts/kg.py find 'delay_for'        # every hit, under its function or heading
python3 <skill-dir>/scripts/kg.py search retry backoff    # files ranked by the words and the graph
python3 <skill-dir>/scripts/kg.py related docs/design.md  # infer candidates from shared terms
python3 <skill-dir>/scripts/kg.py graph src/client.py      # what it defines, uses, imports; who uses and imports it; its folder and name family
python3 <skill-dir>/scripts/kg.py graph RetryPolicy        # where a name is defined and used
python3 <skill-dir>/scripts/kg.py recent --limit 10        # uncommitted work, then the latest commits; with no git, files by time
python3 <skill-dir>/scripts/kg.py outline src/big_file.py
python3 <skill-dir>/scripts/kg.py open docs/design.md 'Retry policy'
python3 <skill-dir>/scripts/kg.py links [kb docs] [--check]  # broken links, wikilinks, anchors
```

`search` returns one result per file at its best section: the words are matched by stem and inside identifiers (`sessionManager`), tests count for less than code, and a file can rise when it defines names used by the strongest text matches. `graph` labels every link by how it was found: `definition`, `import`, `name` (one file defines it), or `candidate` (a word-like name, or one defined in several files), counted apart in the last line. Relative Markdown links between indexed text files appear as `cites` and `cited-by` with `how=link`. Use `links` to check heading anchors. `same-folder` and `same-family` rows are labeled `path`: the text files beside it, and those sharing its name prefix in any folder (`vault-book-`, `test_`), which says where a file sits and nothing about its content.

The index lives outside the repo, under `KG_STATE` or `~/.cache/kg` (one folder per repo path), and refreshes the changed files on each query; nothing needs rebuilding by hand, and a repo cannot ship an index kg would read. `recent` and `graph`'s `changed-with` read the repo's git history with `git log` (names only, no file contents), recent commits weighing most and deleted files never shown. `recent` puts one `uncommitted` row above the commits, the files `git status` reports (a touched file is no edit), and in a folder with no git lists each text file by modification time, marked `modified`. In a repo whose own git config defines a filter, `recent` leaves the `uncommitted` row out and says so on stderr, because `git status` would run that filter's program.

Commands above take `--in code|tests|docs|vault|other` to keep to one lane, `--json` for one object (`command`, `root`, `total`, `results`, `skipped`), and `--root DIR`. `find` takes `-i` and `--regex`.

- **`.kg/kg.local.json`** says where the repo keeps its code, tests, docs and vault, and what to `exclude`. `init` fills it from the usual folder names (`src`, `tests`, `docs`, `kb` and the like) and lists build output (`build`, `dist`, `target`) under `exclude`; edit it to match the repo. At a root that holds several repos side by side, one folder each and no README or manifest of its own, `init` also lists them under `repos`, the lanes are found inside each, and `search` ranks within each repo, so every repo answers and each result names its `repo`. `.kg/` keeps itself out of git. With no config every file is searched and labeled `other`.
- **Nothing is cut silently.** `find` prints every hit and the true total. A file kg could not read (a link, over 2 MB) is counted on stderr and named in `--json`'s `skipped`.

| Exit | Meaning | Do |
| --- | --- | --- |
| 0 | the command ran; an empty result says so (`total` 0) | use the output; on nothing found, widen the pattern once |
| 1 | only `links --check`: a link does not resolve | report each broken link |
| 2 | usage, an unreadable config, a missing file or section, a `links` path with no markdown file | fix the call from the message once; a second exit 2 goes to the user |
