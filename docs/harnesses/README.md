# docs/harnesses/

One station spec per agent harness, plus the contracts every spec shares.
A spec states what a machine's install of that harness needs around these skills, and what it already provides on its own.
This folder is prose only: the files a spec tells a station to install live in that harness's root dot-folder, `.<harness>/` (`seed.json` and `sources/`).

[`CONTROL-GRID.md`](CONTROL-GRID.md) is the place to start for any setting, permission rule or hook: one row per intention, one column per harness, each cell naming the native mechanism and whether this repo seeds it.

`docs/SPEC.md` says what this repo IS. These say what a *harness*
needs around it. [`HARNESS-PROFILES.md`](HARNESS-PROFILES.md) compares the core
harnesses side by side - installed version, config home, skills discovery,
remote-control state, hooks state, models and what each is for - stamped from
the probe in the `agent-harness-configs-sync` skill.

| Spec | Seeds | Harness | Skills setup |
|---|---|---|---|
| [`SPEC-CLAUDE-CODE.md`](SPEC-CLAUDE-CODE.md) | [`.claude/`](../../.claude/README.md) | Claude Code | `sync-skills.sh` |
| [`SPEC-ANTIGRAVITY.md`](SPEC-ANTIGRAVITY.md) | [`.antigravity/`](../../.antigravity/README.md) | Antigravity CLI (`agy`) | `~/.gemini/config/skills.json`, written by `seed.py` |
| [`SPEC-CODEX.md`](SPEC-CODEX.md) | [`.codex/`](../../.codex/README.md) | OpenAI Codex CLI | none for skills, reads `~/.agents/skills`; a six-key `config.toml` privacy fragment |
| [`SPEC-COPILOT.md`](SPEC-COPILOT.md) | [`.copilot/`](../../.copilot/README.md) | GitHub Copilot (VS Code + CLI) | none for skills, reads `~/.agents/skills`; shared guidance pointer and four-key `settings.json` fragment |
| [`SPEC-CURSOR.md`](SPEC-CURSOR.md) | [`.cursor/`](../../.cursor/README.md) | Cursor (IDE + CLI) | none, reads `~/.agents/skills` |
| [`SPEC-GOOSE.md`](SPEC-GOOSE.md) | [`.goose/`](../../.goose/README.md) | goose | none, reads `~/.agents/skills` |
| [`SPEC-GEMINI.md`](SPEC-GEMINI.md) | none | Gemini CLI | none, reads `~/.agents/skills` |
| [`SPEC-KIMI.md`](SPEC-KIMI.md) | none | Kimi Code CLI | none, reads `~/.agents/skills` |
| [`SPEC-OPENCODE.md`](SPEC-OPENCODE.md) | none | opencode | none, reads `~/.agents/skills` |
| [`SPEC-PI.md`](SPEC-PI.md) | [`.pi/`](../../.pi/README.md) | Pi | none, reads `~/.agents/skills` |
| [`SPEC-DEEPAGENTS.md`](SPEC-DEEPAGENTS.md) | none | deepagents | passed in code |
| [`SPEC-HF-CLI.md`](SPEC-HF-CLI.md) | none | Hugging Face `hf` CLI (station tool, not a harness) | its installer writes a skill; remove it |
| [`SPEC-OLLAMA.md`](SPEC-OLLAMA.md) | [`.ollama/`](../../.ollama/README.md) | Ollama (station model server, not a harness) | none; optional remote inference through an SSH forward and `ollama_gate.py` |

## The folder convention

A harness's spec lives here and its seed files live in its dot-folder. The rules for both:

- **`SPEC-<HARNESS>.md`**, here, is the station spec.
  The filename carries the harness name so a search hit or an open tab is unambiguous on its own.
- **Seed files** - every file the spec tells a station to install (`CLAUDE.md.example`, `settings.json`, status lines, keybindings) - live in the harness's root dot-folder as real files rather than code blocks, so they can be diffed, linted and copied directly: `.<harness>/seed.json` is the machine-readable Seeding table, and the templates sit under `.<harness>/sources/`, never at a path the harness would load from this repo.
  The hooks live once, in the top-level [`hooks/`](../../hooks/AGENTS.md) at the repo root, and `sync-hooks.sh` installs them and their wiring from its manifest.
  A seed file and the configured station it seeds stay in byte parity: a drift check is a `diff`, not a reading exercise.
- **Reference docs** that inform a harness beyond this station's own choices sit beside the spec they belong to (e.g. [`CLAUDE-CONTEXT-TOPOLOGY-ONTOLOGY-AND-TEAM-HEURISTICS.md`](CLAUDE-CONTEXT-TOPOLOGY-ONTOLOGY-AND-TEAM-HEURISTICS.md)).
- **Same-folder links are bare filenames; cross-folder links are relative** (`../../.copilot/seed.json`).
  Contracts shared by several harnesses sit in this folder: [`SEEDING-SHAPES.md`](SEEDING-SHAPES.md) defining the shape vocabulary every spec's Seeding table uses, [`MCP-PLACEMENT.md`](MCP-PLACEMENT.md) carrying the position each spec's MCP row defers to, [`AGENT-PROTOCOLS.md`](AGENT-PROTOCOLS.md) recording which standard (ACP, MCP, A2A, AG-UI) the station uses for each agent link and what is built, [`HARNESS-MODELS-AND-EFFORT.md`](HARNESS-MODELS-AND-EFFORT.md) recording how each CLI enumerates models and names effort levels, stamped with the version and date it was probed, [`HARNESS-ENGINEERING.md`](HARNESS-ENGINEERING.md) on how to build a harness (loop, context, cache, permissions, evaluation), and [`BACKUPS.md`](BACKUPS.md) fixing where a backup of any repo's local artifact goes and how long a migration's rollback copy lives.

A harness with nothing to seed has a spec and no dot-folder; most harnesses need no seeds.
Rules for agents editing this tree: [`AGENTS.md`](AGENTS.md).

[`CLAUDE-CONTEXT-TOPOLOGY-ONTOLOGY-AND-TEAM-HEURISTICS.md`](CLAUDE-CONTEXT-TOPOLOGY-ONTOLOGY-AND-TEAM-HEURISTICS.md) is the general standard behind the Claude Code station: what lives where in a Claude Code deployment - the sorting grid, the mechanisms and their context costs, the memory/retrieval layers, and how a team runs one repository as the shared source of truth for its context, skills and settings - independent of this station's choices.

Claude Code is the opinionated first choice and carries the fullest spec by a
wide margin: its spec covers a whole station - plugins, hooks, settings and
permission rules - not just skills. `SPEC-CLAUDE-CODE.md` records one
opinionated setup rather than a neutral baseline: it names specific plugins,
hooks and permission rules, several of them third-party. The plugins and
their settings are optional - omit them and the rest still stands.

Two harnesses need a setup step before they find these skills. Claude Code
takes `sync-skills.sh`, which also gives it the subagents and commands.
Antigravity reads `.agents/` per project but not `~/.agents/` globally, and
takes a one-entry `skills.json` pointer file instead. Each core spec's Seeding
table has a machine-readable copy, `seed.json`, in that harness's dot-folder, and a test
holds every `seed.json` row to the table's element and shape. `seed.py` in the
`agent-harness-configs-sync` skill plans and applies those rows per harness.

deepagents is the odd one out: a library rather than something you install on
a machine, so its spec covers wiring rather than a station. LangGraph sits
under it as the runtime and has no skills support of its own.

Claude Code, Codex CLI, Cursor, goose, GitHub Copilot, opencode and Antigravity
have been confirmed by direct observation on a real machine, each spec saying
which parts and on what date. Pi is installed, and its skill discovery is not yet
observed. The rest are documentation-derived and each says so.

## What Copilot found that nothing else did

Copilot CLI has the strictest `SKILL.md` parser of the harnesses tried, and on
2026-08-08 it rejected 8 of this repo's 24 skills. Four had a `description` over
the standard's 1024-character cap; four had frontmatter that would not parse
because a plain description scalar contained a bare `: `. Claude Code accepts all
24, which is how they stayed broken.

All 24 load everywhere now, and `skill-design` carries both checks. The
durable lesson is that the usual harness is the wrong one to validate against:
`copilot skill list` and `opencode debug skill` both run without
authentication and name the file and reason for every rejection, so portability
is cheap to test and worth testing before it is claimed.
[`SPEC-COPILOT.md`](SPEC-COPILOT.md) names the eight.

Every harness here except deepagents reads `~/.agents/skills/`. That is the whole
reason this repo lives at that path.

## Why most of these are short

Only one of the three trees in this repo is portable.

**`skills/` is a standard.** `~/.agents/skills/` is the cross-harness convention,
so a harness that reads it needs no install step and its spec has little to say
about skills.

**`agents/` is not, with one exception.** Every harness names its own subagent
directory. Cursor is the exception: it reads `~/.claude/agents/` as a
compatibility location, so `sync-skills.sh` delivers this repo's subagents there
too, at no extra cost. Gemini CLI's `~/.gemini/agents/*.md` uses the same
YAML-frontmatter-plus-prompt shape, so those are mechanically compatible even
though neither reads the other's path. Copilot's `*.agent.md`, opencode's
`agent/*.md` and Antigravity's `agents/<name>/agent.md` each differ enough that
nothing ports without conversion. Pi ships no subagents at all by design.

**`commands/` is not, and the formats differ.** Claude Code uses markdown at
`~/.claude/commands/*.md`; Gemini CLI uses **TOML** at `~/.gemini/commands/*.toml`.
These are different artifacts, not one artifact at two paths. Confirmed by
observation on 2026-07-31: commands in `~/.agents/commands/` appear in neither
Codex nor goose, while the skills beside them load.

The standard's own answer to both is to fold them into skills:
`disable-model-invocation: true` makes a skill behave as an explicit slash
command, and `context: fork` runs one in an isolated subagent. Each spec should
say which of those its harness honors, because that is the portable path.

A spec here is long-lived and describes current state. Session records and retired
per-feature specs live in `tasks/completed/`.
