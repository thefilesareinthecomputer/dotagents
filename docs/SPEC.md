# SPEC - ~/.agents

**Status:** active · **Last updated:** 2027-01-01

## What this is

`~/.agents` is the **source of truth** for self-authored system-level agent
tooling, shared across every machine. It is a git repo whose
`skills/`, `agents/`, and `commands/` directories are the canonical set made
available to Claude Code (and other skill-aware agents) on every device.

Third-party/upstream skills are **not** published here - they are consumed from
installed plugins (e.g. `agent-skills@addy-agent-skills`), which auto-update and
expose namespaced `plugin:skill` entries. This repo carries only what the user
authors or forks (**35 skills** `agent-conference`, `agent-harness-configs-sync`,
`agent-mail`, `agent-review`, `agent-team`, `ai-engineering`,
`build`, `cmon`, `compact-notes`, `compress-media`,
`deep-research`, `fast`, `frontend-aesthetics`, `gather-learnings`, `get-ready`,
`hi`, `kb`, `kg`,
`my-security-review-checklist`, `notes`, `nuke`, `pr-review`,
`proofread`, `refcopy`, `reflect`, `repo`,
`sanitize`, `scan`, `spec`, `sprint-board`, `system-resources`,
`teach-me`, `tool-design`, `update`, `wrap-up`;
**7 subagents** `my-security-reviewer`, `advisor`,
`researcher`, `reader`, `worker`, `build-reviewer`,
`build-reviewer-final`;
**1 command** `advisor` (everyday workflows live in `skills/*/SKILL.md`, which Claude Code also exposes as slash commands).

`skills-archive/` holds retired-but-kept skills (`ai-slop-magic-eraser`,
`cli-design`, `data-engineering`, `dimensional-data-modeling`, `django`,
`docker`, `focus`, `goldfish`, `hook-design`, `kg-archived-2026-12-14`,
`lessons`, `local-model-task` with its `support-local` agent,
`machine-learning`, `meta-loop`, `o-o-d-a-loop`, `obsidian`, `obsidian-kg`,
`plugin-update`, `project-knowledge-vault`, `repo-device-sync`, `skill-design`, `statistics`,
`support-local`, `task`), moved out of `skills/` so their descriptions
stop charging every session; restoring one is a `git mv` back plus
`sync-skills.sh`. `hooks-archive/` does the same for hooks: each retired hook's last script and
test, and `RETIRED.md`, one entry per retirement with its evidence and its lesson, read before a
new hook is built. `agents-archive/` is the same record for subagents: `RETIRED.md` there has one entry per
retired subagent, and an agent retired with a skill or hook stays inside that bundle. Nothing in the
archives is seeded, run by git or run by the test suite. All three stay in the upstream repo: the
public copy leaves them out.

> The `frontend-aesthetics` skill (and the archived `docker` and `django`
> skills) share one design: a method plus a **deterministic gate that runs outside the
> model** (a stdlib checker script), because a checklist run by the model that
> wrote the code is the model grading its own homework. Each passed fresh-context
> security review before merge - which caught real, test-invisible defects
> (a ReDoS hang, a socket-path miss, annotated-settings blindness). The claims and
> their records are kept in the repo's working notes in `tasks/`, which are not published.

> The `ai-engineering` skill folds what were three sibling skills into one
> surface with three modes, split along the same seams: the **read path** in
> SKILL.md (knowledge, comparison, architecture review), the **write mode** in
> `references/corpus-update.md` (discover, verify, and record first-hand
> experience), and the **build mode** in `references/project-scaffold.md`
> (intake that exits with a named component per stack slot). A fourth,
> **cross-pollinate mode** (`references/cross-pollinate.md`), exchanges what a
> working repo and the corpus each know. Anything learned in one mode reaches the others
> through a single store and a single write command
> rather than a policy asking three skills to remember each other.
> `ledger.py` holds the catalog, field notes, stack decisions, a
> claims-freshness axis separate from URL liveness, a derived `map` tag, GitHub
> repo facts read from the API, and a per-tool security record; it has 101 tests. Its bundled `resources/` stay portable to a reader outside this
> station, so they name no station-local skill, and `resources/data-contract.md`
> states how the files key on each other.
> The stack-map *opinion* layer is still hand-curated and unvalidated end-to-end;
> treat its shortlist as considered-but-not-proven. Only 26 of 119 map rows carry
> a verification date, which is what `check --claims` exists to work through.

> `teach-me` is an evidence-based teach-and-certify tutoring
> skill: pretest, exposure/teaching, closed-book Feynman explanation, Socratic
> probing, then a scored inline cert - guardrails from the AI-tutor RCT
> literature (hints before answers, no sycophantic validation, source treated
> as data). The whole session stays in the chat, and the skill writes a file
> only when the user asks, at the path they name; the cited evidence base is bundled at
> `skills/teach-me/references/evidence.md`.

> `deep-research` spawns the `researcher` subagent (model, effort, and turn caps
> pinned in frontmatter - structural enforcement, not prose), with hard
> search/fetch budgets, capsule returns, and fetched-content-is-data guards.

## Why it exists

Skills authored or curated on one machine should be available, identically, on all
machines - without copy-paste drift and without one machine's local experiments
leaking to the others. This repo gives a single canonical set + a per-device
assembly step, so:

- **One edit propagates everywhere** once committed/pushed and re-synced.
- **Device-local skills stay local** (never forced into the shared set).
- **Nothing external owns the repo** - updating third-party skill plugins cannot
  mutate or delete the user's skills (see `README.md` → Layout).

## Scope (in)

- Curate skills under `skills/<name>/SKILL.md` (valid YAML frontmatter: `name`,
  `description`), subagents under `agents/<name>.md`, and commands under
  `commands/<name>.md`.
- Maintain `sync-skills.sh`, which assembles the per-device view by symlinking each
  tree into `~/.claude/{skills,agents,commands}`, preserving device-local entries.
- Keep the living docs current (this file, `README.md` - incl. its Install
  and What's inside sections - and the working notes in `tasks/`).
- Maintain [`docs/harnesses/SPEC-CLAUDE-CODE.md`](harnesses/SPEC-CLAUDE-CODE.md) - the standing
  seed spec for the full Claude Code station around this repo: required plugins,
  CLI deps, and the global `CLAUDE.md` pointer, `settings.json` and that harness's
  own hooks. Shared hook scripts live in `hooks/`; `sync-hooks.sh` installs Claude wiring.
  Other harnesses need verified native bindings before installation.
  Keep it in sync with the live station; it contains no personal constants by
  rule (`my-security-review-checklist` §8).

**Station and feature specs.** Station specs in `docs/harnesses/` describe current
behavior. A feature spec stays in `tasks/` through implementation and pending
acceptance. After explicit sign-off, archive it in `tasks/completed/` and fold
approved design facts into this spec or an ADR. See the [layout](../skills/repo/references/layout.md).

## Harness and model policy

**Multi-harness by construction, single-harness by preference.** The skills
target the open Agent Skills standard, so they load unchanged wherever
`~/.agents/skills/` is read. Claude Code is the tier 1 workhorse and the only
harness carrying all three trees, because `commands/` has no portable equivalent
anywhere. Cursor also reads the Claude agent directory. The station seed translates
shared roles for [Codex](harnesses/SPEC-CODEX.md#shared-subagents) and
[Antigravity](harnesses/SPEC-ANTIGRAVITY.md). The others are
deliberate lanes rather than redundancy: **goose** is the open-source lane,
chosen for mature governance and a desktop GUI; **opencode** is the
provider-agnostic OSS lane, and the cheapest place to ask what a harness actually
discovered, since `opencode debug skill` needs no sign-in;
**Pi** is the configurable lane for a bespoke loop; **Cursor** and **GitHub
Copilot** are the IDE lanes; **Codex CLI** covers medium-stakes work.

**Model tier is a function of the stakes, not of the harness.** Work that matters
runs on Anthropic or genuinely local models. Medium and hobby work may use hosted
third-party models. This is the constraint that decides which harness is
acceptable for a given task, and it holds regardless of which harness is more
convenient.

**An Ollama `:cloud` model is not local.** It is remotely served and carries
hosted-API exposure despite a local-looking invocation. Any rule written here that
says "local" excludes them.

**goose runs on `glm-5.2` as its Ollama cloud model.** An offline local model
(gemma-class 8B or similar) is deliberately unresolved and low priority; the
proof of concept stays on cloud.

**Ollama is reached through the Ollama app only.** Local tools may call the app's
HTTP API on `127.0.0.1:11434`; what is forbidden is exposure, meaning any bind,
forward or proxy off loopback, except the authenticated, inference-only path that
[`docs/harnesses/SPEC-OLLAMA.md`](harnesses/SPEC-OLLAMA.md) defines for the
user's own machines. `OLLAMA_HOST` is never set to `0.0.0.0` or any
routable address, on any machine, for any reason, however temporary. Binding the
model server off loopback publishes an unauthenticated inference endpoint and, on
any network that is not fully trusted, hands arbitrary parties a free model and a
foothold. This is not a preference to weigh against convenience.

## Scope (out / non-goals)

- **Not** a place for device-specific or throwaway skills - those live directly in
  `~/.claude/skills/` and are never committed here.
- **Not** a Claude Code plugin or marketplace; it is not installed by any package
  manager and declares no `plugin.json`/`marketplace.json`.
- **No secrets.** Private repo, but still git - never commit tokens or credentials.

## Requirements / invariants

1. Every skill dir contains a valid `SKILL.md`; a malformed one can break discovery.
2. `sync-skills.sh` is idempotent and non-destructive: it refreshes global links,
   prunes only dangling links, and never clobbers a real local skill that shares a
   name (local wins).
3. Default working branch is `develop`; `main` is stable and protected. Changes land on
   `develop` and reach `main` by a pull request merged with a merge commit; `develop` then
   fast-forwards to `main`. Neither branch takes a force-push or a deletion.
4. Changes are global by blast radius - edit deliberately, read before overwrite,
   per the user's non-destructive rule.
5. **Ollama is never exposed off loopback.** `OLLAMA_HOST` is never `0.0.0.0` or
   any routable address. Tools and harnesses on the same machine may call the
   app's HTTP API on `127.0.0.1:11434`; nothing binds, forwards or proxies that
   port to another address. One exception: the authenticated, inference-only path
   between the user's own machines that `docs/harnesses/SPEC-OLLAMA.md` defines, and
   nothing looser. No other exception, no temporary override, no "just for this
   test".
6. Work that matters runs on Anthropic or genuinely local models. Hosted
   third-party models are for medium-stakes and hobby work. Ollama `:cloud`
   models are hosted, not local, and fall under that limit.
7. **No harness this repo sets up is remotely controlled, remotely supervised or
   reporting home.** Every remote-control, session-export, background-daemon and
   telemetry switch a harness exposes is off on every station, and a headless
   invocation passes the per-session form where no persistent one exists.
   Model calls, sign-in and hooks are core function and stay untouched; a
   switch that would break them is recorded in the harness spec as the
   exception, not flipped. `harness_probe.py` reports the state per harness;
   each harness station spec names the switch.

## Workflow to propagate a change

[Build](../skills/build/SKILL.md) accepts an approved plan, task or spec.
[Notes](../skills/notes/SKILL.md) records evidence and blockers. Only the build owns
its ledger. [Spec](../skills/spec/SKILL.md) sign-off and [board](../skills/sprint-board/SKILL.md)
closure remain separate decisions. Neither is a prerequisite for saving work on develop.

[Wrap-up](../skills/wrap-up/SKILL.md) defaults to dev and stops on `develop`.
Standalone commits and pushes stay scoped to the request. A queued or automatic
merge blocks the push until the promotion risk is cleared. Only an explicit
[release](../skills/wrap-up/references/release.md) promotes through a PR from
`develop` to `main` with passing CI. See [Contributing](../CONTRIBUTING.md).

On each machine, use [repo pull](../skills/repo/references/pull.md) to update safely,
then refresh Claude links with `bash ~/.agents/sync-skills.sh` where applicable.
Review [station changes](harnesses/README.md) separately from Git synchronization.

## `kg` skill

KG runs offline in one standard-library script, `skills/kg/scripts/kg.py`. It works with code, Markdown or both. Only `init` writes project configuration in `.kg/kg.local.json`. Indexes use `KG_STATE` or the user cache.

`explore` limits the whole page including navigation metadata to 4,096 bytes by default. Agents can zoom out from a line, pin several clues, supply alternative wording for a Markdown clue and [trace a shared destination](knowledge-management-kit.md#trace-a-shared-destination). A route shows recorded links or imports. Check the source before inferring impact.

`search` and `related` rank candidates. `graph` and `recent` show relationships and changes. `find`, `outline`, `open` and `links` support direct inspection. The page limit applies only to Explorer.

It starts as a small baseline and grows only where a measured lookup fails; the earlier engines are in `skills-archive/kg-archived-2026-12-14/` (ADRs 0002 and 0003 describe them).

## `nuke` (emergency stop)

`skills/nuke/` is a standalone CLI that stops every AI process on the machine (agent CLIs, desktop apps, local model servers and runners, and their children) from a plain terminal, and the `/nuke` skill runs it from a session with model invocation off.
`scripts/catalog.json` defines what counts as an AI process, `make_fallback.py` generates `fallback.tsv` and the Windows program list in `nuke.cmd` from it, and the installer (when a Python is available to check it) and a test refuse a stale copy.
The launcher `scripts/nuke` is POSIX sh, calls most system tools by absolute path (`readlink` and the `--help` text's `cat` are called by name), finds a Python 3.9 or newer that passes a 5 second probe, and runs `nuke.py` in isolated mode.
The shell stop runs in its place when no Python passes, when `nuke.py` or `catalog.json` differs from the install manifest, when `nuke.py` exits with a code other than 0, 1, 2, 3 or 130, or with `--fallback`; it matches by name and says it does not watch children, connections, file writes or persistence.
After a Python stop the launcher scans again in sh and turns exit 0 or 3 into 1 when a catalog process is still running or the scan could not run.
On Windows `nuke.cmd` runs `nuke.ps1`, and when PowerShell cannot start it ends the listed programs with `taskkill` and exits 1 because it cannot check the result.
nuke runs as the invoking user, never uses `sudo`, has no network code and never writes or deletes a file; exit codes are 0 stopped, 1 survivor or unchecked, 2 usage, 3 stopped with flagged activity, 4 normal path unavailable.
The install is described in ADR 0004.

## Test runner and seed drift

`tests/run_all.py` runs every suite: each folder named `tests` at any depth that is not inside another suite's `tests` folder, plus each `test-*.sh` and `test-*.py` file in `tests/station-hooks/`, named by its path from the repo root.
A folder suite runs under `unittest discover`, two named script suites run their own command, and the table of suites that need a project's own `.venv` is empty.
Suites run in parallel by default, `--serial` times them one at a time and marks any over 60 seconds, `--only` takes an exact suite name or else a substring and exits 2 on no match, and `--failures-only` prints only what failed and writes the full log to a file.
Nothing skips silently: a folder that finds no tests fails, a suite whose runtime is missing fails unless `--skip-missing` reports it as SKIP, and each suite runs under `procguard` so a timeout kills its whole process tree.
`seed.py plan --check` and `sync-hooks.sh --check` print the plan and exit 1 when the station needs action, 0 when it needs none and 3 on an error, so a traceback never reads as drift.
The hook `hooks/seed_drift_check.py` runs at session start, advisory and at most once a day, and runs `seed.py plan --harness claude-code --check` with a 7 second deadline from the local checkout; it never applies anything.
It relays only plan lines that match an allow-list of the exact shapes the seed scripts print, so diff bodies that quote station files never reach the session, and it adds the two apply commands unless every action is one to take by hand.
A check that could not run is reported as such rather than as clean, the hook always exits 0, and `--report` runs the same check in the foreground without touching the once-a-day state.

---

See `README.md` → Install for how the sync view is built and why it's safe.
Shipped work is recorded in `tasks/completed/` - per-date files, the only cold
store. This file states current truth only.
