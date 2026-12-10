# Write mode - corpus update

The currency engine behind the read path. It discovers new AI tooling, verifies
what changed, and folds findings into the catalog **deterministically and without
duplicates**. The hard parts - dedupe, classification, conflict resolution,
freshness - are handled by `scripts/ledger.py`; this file is the
research-and-curate workflow around it.

Contents: [Why this exists](#why-this-exists) · [The engine](#the-engine-read-before-using) ·
[Seed sources](#seed-sources-where-to-look-first) · [Reading a repo](#reading-a-repo-in-this-order) · [Ground truth before prose](#ground-truth-before-prose-run-this-first) ·
[Recording experience](#recording-experience-the-third-job) · [Workflow](#workflow) · [Guardrails](#guardrails)

## Why this exists

The corpus is maintained so that answers about AI tooling stay ahead of the model's
training data. Each refresh pass is what buys that, which is why every entry carries
a date and, where the project publishes one, a version.

The source catalog also grew by people repeatedly "finding" the same repo and
pasting it again. The ledger ends that: every URL has a canonical form and a
record. Before any link is added, it is checked against the catalog. New knowledge
accretes in **data** (`catalog.tsv`, `seed-sections.tsv`, `rules.tsv`), never by
editing code, so it scales without limit.

**Read `resources/data-contract.md` before adding a file, a column or a store.**
It states the canonical-URL join, which files are generated, the tag vocabulary
and its legacy spelling, and the conventions a new store has to honor. Writing a
store that does not join to the catalog produces an island nothing else can see.

## The engine (read before using)

`scripts/ledger.py` (next to SKILL.md) - stdlib, deterministic:

| Command | Use |
|---|---|
| `ingest URLS… / --from FILE` | add new URLs; auto-dedupe (canonical form), auto-classify, log conflicts |
| `check --ttl N [--probe] [--limit K]` | liveness: flag rows unchecked in N days; `--probe` verifies the URL resolves (marks `dead`) |
| `check --claims [--section S]` | the claims queue: map rows whose ASSERTIONS are unverified. A URL resolving says nothing about whether its stars, license or maintenance status still hold |
| `verified URL...` | stamp `claims_checked` once verdicts have actually landed in the map |
| `sync-map-tags` | derive the `map` tag from `agent-stack-map.md`; run after adding or removing a map row |
| `github-sync [--dormant-days N]` | refresh stars, license, last push and archived state from the GitHub API into `github.tsv`; reports moves, archives, missing licenses, dormancy |
| `rename OLD NEW [--merge]` | move every record and prose link from one canonical URL (or prefix) to another; `--merge` folds into an existing row and logs it |
| `advisories-sync` | append every published GitHub security advisory for each catalogued repo to `advisories.tsv` |
| `advisory URL --id --kind --severity --date --summary --source` | record one incident by hand (a supply-chain compromise, a malicious release) - only from its primary record |
| `advisories [URL] [--pattern]` | read the security record; `--pattern` lists tools with any supply-chain incident or three or more critical/high advisories in 24 months, for a person to rule on (`set URL --sections '...\|avoid'` plus a dated line in the map's cautions) |
| `render-advisories` | regenerate `advisories.md` from the store |
| `set URL --sections 'a\|b'` | manually curate a URL; manual rows win conflicts |
| `render [--mark-stale --ttl N]` | regenerate `link-ledger.md` from the catalog (idempotent) |
| `seed --from-md FILE` | (re)scan a markdown bundle (e.g. the source KB file) into the catalog |
| `conflicts [--prune --ttl N]` | show the hot/cold conflict ledger; `--prune` ages out cold rows older than N days |
| `field-note URL --verdict V --finding "…"` | record first-hand experience; rejects an uncatalogued URL |
| `field-notes [URL] [--verdict V]` | read experience back |
| `render-notes` | regenerate `field-notes.md` from the notes (idempotent) |
| `decision / outcome / decisions` | record a committed stack slot and later stamp whether it held |
| `repo-scan PATH [--json]` | match a working repo's manifests, URLs and `owner/name` references against the corpus; read-only, used by cross-pollinate mode (`references/cross-pollinate.md`) |

Data files (edit these, not the generated `link-ledger.md`):
- `resources/catalog.tsv` - source of truth, one row per URL.
- `resources/rules.tsv` - `domain → sections` auto-classify rules (add a row to teach a new domain).
- `resources/seed-sections.tsv` - `owner/repo → sections` for github/deepwiki repos (URL can't reveal category).
- `resources/package-map.tsv` - `ecosystem, package` to `url` for packages whose name differs from their catalogued repo's, so `repo-scan` matches them exactly.

Engine-managed (do not hand-edit):
- `resources/_conflicts.tsv` - tracked hot/cold conflict ledger. Each conflict is one row
  (`seq, date, url, kind, resolution, state`); the **latest per URL is `hot`**, superseded
  rows go **`cold`**, and an identical re-conflict is de-duplicated (so recurring curated
  URLs never re-log). Read the `hot` rows to see current resolutions; `cold` rows are audit
  history, prunable by age (`conflicts --prune`) and always recoverable from git.

## Seed sources (where to look first)

Big aggregators worth re-scanning each pass - high signal, low noise:

- [awesome-llm-apps](https://github.com/Shubhamsaboo/awesome-llm-apps)
- [addyosmani/agent-skills](https://github.com/addyosmani/agent-skills)
- **Claude superpowers / Claude Code skill collections** (e.g. [affaan-m/ECC](https://github.com/affaan-m/ECC), formerly `everything-claude-code`; awesome-claude-code-toolkit) - match the owner, since same-name copies are common
- [Sumanth077/ai-engineering-toolkit](https://github.com/Sumanth077/ai-engineering-toolkit)
- [rafska/awesome-local-llm](https://github.com/rafska/awesome-local-llm) - local runners, tools and practice for running models on your own hardware

Knowledge-graph and code-intelligence watch list (added 2026-11-28). The category
moves weekly and its comparison blogs are vendor-written and disagree, so start
from primary sources:

- The releases pages of the Section I.1 repos (`gh api repos/<owner>/<repo>/releases`),
  which carry the version, date and change notes the blogs paraphrase.
- Each repo's LICENSE file, read whole: two entrants changed or carry restrictive
  terms in 2026 (Serena to GPL-3.0-or-later, GitNexus PolyForm Noncommercial).
- The two benchmarks with a method section: [arXiv 2603.27277](https://arxiv.org/abs/2603.27277)
  (graph index vs file exploration) and [arXiv 2607.24882](https://arxiv.org/abs/2607.24882)
  (repo map vs embeddings, and their fusion). Search arXiv for papers citing them.
- [aider's repo map](https://aider.chat/docs/repomap.html), the reference design for
  ranked, token-budgeted maps.

For anything moving (versions, GA/maintenance, license), use `WebSearch` or the
`deep-research` skill and cite the date. Never assert currency from memory.

## Reading a repo (in this order)

1. **Read the remote in place.** The repo facts come from `gh api` (next section).
   The README, docs and source come through `gh api repos/<owner>/<repo>/readme`,
   `.../contents/<path>` and `.../git/trees/<ref>?recursive=1`. Nothing lands on disk.
2. **Clone only a repo you have already judged safe, and only when reading in
   place stops scaling.** The judgment comes first: a known owner, a license, real
   history, and nothing against it in `advisories.tsv`. Then `git clone --depth 1`
   into a new, empty folder under `/tmp`, never install, build, test or run
   anything from it, and read it with `reader` subagents and `code-kg`, which
   parses without executing. Delete the clone once its findings are written
   down, and confirm it is gone before the pass ends.
3. **Ask DeepWiki last, with targeted questions.** Once steps 1 and 2 have
   produced a write-up, list what the source left unanswered and put those
   questions to `https://deepwiki.com/<owner>/<repo>`. Fold the answers into the
   write-up as DeepWiki-sourced claims; they fill gaps and never replace what the
   source showed.

## Ground truth before prose (run this first)

**Every GitHub row's metadata comes from the API, never from a search summary or a
README.** `ledger.py github-sync` makes one `gh api` call per catalogued repo root and
writes stars, license, last push and archived state to `resources/github.tsv`, which
`render` shows beside each ledger row with its check date. It also reports the changes
that matter: a moved repo (fix with `ledger.py rename OLD NEW`, or `--merge` when the new
URL is already catalogued), an archive, a missing license and a year without a push.

**Prose never holds these numbers.** A star count written into the map or the
reference catalog is stale within weeks (42 of 120 were off by more than 1.5x on
2026-10-29), and the test suite fails when it finds one. Prose covers only what an API cannot say:
the mechanism, the transferable pattern, the cautions.

**The name check in `gh_lookup` is the security boundary.** The name is interpolated
into a REST path, so an unvalidated one can move the call outside `repos/`: `../user` resolves
to the authenticated-user endpoint and returns the token owner's own account record.
Names come from aggregator pages and READMEs, which are adversary-writable, so any
ad-hoc lookup outside the engine validates the same way and keeps the `--jq` filter.

Run `github-sync` **before** a research fan-out, and hand each researcher the facts
for its repos so it spends its budget on what the repo *does*.

This step is not optional. On the 2026-09-02 pass, researchers working from search
summaries got five of sixteen rows wrong - two star counts off by 100x and 4x, two
dormant repos called active, one missed unlicensed repo - and reported a 14.9k-star
repo as possibly not existing. One API call caught all five.

Two rules follow:

- **`NO-LICENSE` is a finding, not a blank.** An unlicensed repo is all-rights-reserved
  however many stars it has; record it in the row's cautions and never copy its source.
- **`pushed_at` outranks any claim of activity.** "Actively maintained" is an assertion
  about a date, so cite the date instead.

Non-GitHub sources have no equivalent shortcut, so they keep the two-independent-source
bar - and a vendor blog restating a project's own README is one source, not two.

## Recording experience (the third job)

Discovery and freshness both look outward at what other people publish. This one
records what we saw ourselves, and it outranks both, because it is evidence rather
than a claim.

```
ledger.py field-note <url> --verdict works|caution|broken|superseded \
  --finding "one line on the tool's behavior" \
  --scope "the condition it held under: version, OS, workload" \
  --evidence "commit, error string, or issue URL"
```

This does not wait for a maintenance pass. Record it at the moment it is learned:
when a recommended tool fails on install, when a library falls over at the size in
question, when a documented flag does not exist, when something works cleanly and
that is worth knowing.

**What belongs in a note** is the tool's behavior under a stated condition:
"install fails on Python 3.13", "OOMs above 50k documents". Environment as a
*condition* is the point of the `scope` field. Environment as *identity* stays out:
project names, machine names, and the names of locally installed tooling mean
nothing to another reader and rot when they are renamed.

Notes are append-only. A later `works` does not delete an earlier `broken`, because
a tool that failed at one version and is sound at the next is real history, and the
dates carry it. Run `ledger.py render-notes` to regenerate the readable view.

Stack decisions work the same way (`ledger.py decision` / `outcome`), and are
written by build mode (`references/project-scaffold.md`) at the end of its run, and by
cross-pollinate mode (`references/cross-pollinate.md`) from a working repo's settled
choices, rather than here.

## Workflow

1. **Scope.** "Find new tools in layer X", "check staleness", or "fold in these links".
2. **Discover.** Scan the seed sources and/or run `deep-research`/`WebSearch`. For each candidate repo, establish what it is, its status and its license per "Reading a repo".
3. **Dedupe-ingest.** Pipe findings through `ledger.py ingest`. Anything already known reports `unchanged` - that's the duplicate guard working. Genuinely new URLs are added; github/deepwiki repos with no `seed-sections` entry land in `triage`.
4. **Research every new row - never ingest-and-stop.** A pasted link is not
   knowledge until someone has read the project, and this applies with full force
   to the "fold in these links" scope, which otherwise skips step 2 entirely.
   **Run the `gh api` sweep above first**, then fan out parallel `researcher`
   subagents (bounded batches of 3-5 repos each, model pinned at spawn time),
   handing each the API row for its repos so it does not re-derive them. Each
   writes dated, source-cited findings to a file the orchestrator names and
   returns a capsule, establishing from live sources: what the repo actually does
   (not its marketing line), what an AI engineer can learn from it - the
   transferable pattern, independent of adopting it - its relevance to the kinds
   of systems we build, and proposed section tags from the existing vocabulary.
   These findings drive classification and the human layer below; a row classified
   from its URL alone is a guess.
   **Ceiling the whole run, not the batch:** state a total agent count before the
   first spawn and stop at it, because "batches of 3-5" bounds nothing when the
   number of batches is set by how many links were pasted.
   **A researcher reporting that a repo does not exist is reporting a failed
   search, not an absence** - the API settles it, and on this pass that exact
   claim was made about a repo with 14.9k stars pushed the same day.
5. **Classify triage.** For each new `triage` row, add a `owner/repo → sections` line to `seed-sections.tsv` (or a domain rule to `rules.tsv`), then `set URL --sections '...'` to curate it. Re-`ingest` alone will not clear the row: ingest **unions** tags, so `triage` survives alongside the new sections (verified 2026-07-28). Use the section vocabulary already in the catalog.
6. **Freshness, on both axes.** `check --ttl 90 --probe --limit N` verifies that URLs still resolve; investigate any `dead` rows (renamed, moved, abandoned) and update or flag them. Then `check --claims --section <layer>` for the separate and more valuable pass: the map rows whose assertions are unverified. Take one section at a time, re-verify against a live source, correct `agent-stack-map.md` with the date, and stamp with `verified`. Do not stamp a row you did not actually check - the date is the whole value of the field.
7. **Resolve conflicts.** Read the **`hot`** rows of `resources/_conflicts.tsv` (or run `ledger.py conflicts`). Policy: **manual rows win**; otherwise sections are **unioned**; a dead/abandoned project is flagged in the map's cautions, not deleted. Record a one-line rationale for any non-obvious call. Occasionally run `ledger.py conflicts --prune` to age out old `cold` rows (git keeps the history).
8. **Update the human layer.** For entries that warrant analysis (not just a link), add/adjust rows in `reference-catalog.md` and, if opinion-worthy, `agent-stack-map.md` - with the date and a one-line currency note. Demote abandoned/closed paths to "inspiration only" rather than removing them.
9. **Render + report.** `ledger.py render` to regenerate `link-ledger.md`. Summarize: N added, N reclassified, N dead, N conflicts, and what changed in the opinion (new shortlist entrants, status changes).

## Guardrails

- **No bluffing.** Stars/licenses/GA status are claims about moving targets - verify and date them, or write `verify`.
- **Never hand-edit `link-ledger.md`** - it is generated. Edit the catalog/rules/seed and re-render.
- **Non-destructive.** Don't delete catalog rows for abandoned projects; set `status` and flag in cautions. History stays visible.
- **Determinism.** All outputs are sorted and idempotent - running a pass twice with the same inputs yields the same files.
