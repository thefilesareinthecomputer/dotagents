<div align="center">

# `~/.agents`

**devs only want agents who have great SKILLs**

[![License MIT](https://img.shields.io/badge/license-MIT-862e9c?style=flat-square)](LICENSE)
[![Spec: Agent Skills](https://img.shields.io/badge/spec-agent%20skills-0b7285?style=flat-square)](https://agentskills.io)

<img src="images/lol-skills.jpg" width="720"
  alt="Cover image: a Napoleon Dynamite style figure rendered in green Matrix code rain, captioned 'DEVS only want AGENTS who have great skills.'">

</div>

This repo is a single source of truth for self-authored agent skills, subagents, slash commands, hooks and harness-specific setup specs for Claude Code, Codex, Cursor, Copilot and other Agent Skills harnesses.
`~/.agents/skills/` is a cross-harness convention, so most harnesses can read the skills as soon as they're cloned.
Skills follow the open [Agent Skills](https://agentskills.io) standard.

## Install

Clone the repo to `~/.agents`:

```bash
git clone https://github.com/thefilesareinthecomputer/dotagents ~/.agents
```

Most harnesses pick the skills up with no further step.
Claude Code reads only `~/.claude`, so link the skills, subagents and commands into it:

```bash
bash ~/.agents/sync-skills.sh --dry-run   # preview
bash ~/.agents/sync-skills.sh
```

The script adds one symlink in `~/.claude/skills`, `agents` and `commands` for each entry in this repo.
It leaves any real entry already in `~/.claude` alone, updates matching symlinks and removes dangling links in those three folders.
It also installs the `nuke` command as a real copy in `~/.local/bin` when the committed scripts differ from the installed copy.
It is safe to re-run; run it after any pull that adds or removes an entry.
Skills hot-reload; a new subagent or command registers after a session restart.

## How to drive this repo's CLI

An agent runs most of these automatically, and each one also runs manually from the repo root.

| Task | Command | Reading the result |
|---|---|---|
| Link skills, subagents and commands into `~/.claude` | `bash sync-skills.sh --dry-run`, then `bash sync-skills.sh` | safe to re-run; see [Install](#install) |
| Run every test suite | `python3 tests/run_all.py --failures-only` | exit 0 when no suite failed, 1 when one did, 2 when `--only` matched no suite; the path of the full log is printed at the end |
| Run one suite | `python3 tests/run_all.py --only <name>` | `--list` prints each suite and its command |
| See what syncing the Claude Code hooks would change | `bash sync-hooks.sh --check` | one line per difference in `~/.claude/hooks` or the `settings.json` wiring; exit 1 when there is one; nothing is written |
| Sync the hooks | `bash sync-hooks.sh` | copies `hooks/` to `~/.claude/hooks`, removes hooks it installed that are gone, writes the wiring from `hooks/manifest.json` (restart open Claude Code sessions afterward) |
| Check every hook against the hook standard | `python3 skills/tool-design/scripts/check_hooks.py check` | one line per hook, `PASS`, `PENDING` or `FAIL`; exit 1 when one fails |
| Audit a repo against the house standard | `python3 skills/repo/scripts/repo.py audit <path>` | one line per rule; it changes nothing |
| Find where something lives in code or notes | `python3 skills/kg/scripts/kg.py find '<name>'` (or `search <words>`) | `find` prints every hit under its function or heading with the total; `search` prints top ranked sections |
| Check every skill description | `python3 skills/tool-design/scripts/check_descriptions.py` | exit 1 when frontmatter or `description` is missing, over the length cap or uses `: ` in a plain scalar |
| Cut a release (upstream only) | `python3 .github/scripts/version.py release` (a patch, or `minor`, `major`) | sets `VERSION` and names the changelog's `## Unreleased` section after it; the steps are in [CONTRIBUTING](CONTRIBUTING.md) |
| Record a version's numbers | `python3 .github/scripts/measure.py --suite` | a markdown table of script, test and skill-body files and lines at `HEAD`, then the full suite's serial time on the working tree; exit 1 when the suite failed |

Each skill's own commands are in its `SKILL.md`; the skills are listed under [What's inside](#whats-inside).

## Harnesses

| Harness | Setup | Note | Spec |
|---|---|---|---|
| **Claude Code** | `sync-skills.sh` | Reads skills, subagents and commands; the fullest station spec | [SPEC-CLAUDE-CODE](docs/harnesses/SPEC-CLAUDE-CODE.md) |
| **Antigravity CLI** | `seed.py` (`skills.json`, `AGENTS.md`, `agents/`) | Seeds skills pointer, global rules, translated subagents (`~/.gemini/config/agents/`), status line and settings | [SPEC-ANTIGRAVITY](docs/harnesses/SPEC-ANTIGRAVITY.md) |
| **Codex CLI** | Native skills and `seed.py` | Shared guidance, translated roles, command rules, hooks and privacy settings. Memory preferences stay local. | [SPEC-CODEX](docs/harnesses/SPEC-CODEX.md) |
| **GitHub Copilot** | native skills; seed remaining settings | Shared guidance pointer and settings fragment | [SPEC-COPILOT](docs/harnesses/SPEC-COPILOT.md) |
| **Cursor** | none | Subagents load per repo: `sync-skills.sh --cursor <repo>` | [SPEC-CURSOR](docs/harnesses/SPEC-CURSOR.md) |
| **deepagents** | in code | Skill paths are passed to `create_deep_agent` | [SPEC-DEEPAGENTS](docs/harnesses/SPEC-DEEPAGENTS.md) |
| **Gemini CLI** | none | Retired for consumer tiers; see Antigravity | [SPEC-GEMINI](docs/harnesses/SPEC-GEMINI.md) |
| **goose** | none | If it misses `~/.agents`, use `.goose/skills/` in the project | [SPEC-GOOSE](docs/harnesses/SPEC-GOOSE.md) |
| **Kimi Code CLI** | none | | [SPEC-KIMI](docs/harnesses/SPEC-KIMI.md) |
| **opencode** | none | `opencode debug skill` shows what it found | [SPEC-OPENCODE](docs/harnesses/SPEC-OPENCODE.md) |
| **Pi** | none | Finds only `<name>/SKILL.md` folders | [SPEC-PI](docs/harnesses/SPEC-PI.md) |

Every harness in the table can load `skills/`.
The subagents in `agents/` and the slash commands in `commands/` are Claude Code formats.
Claude Code reads both through `sync-skills.sh`, Cursor reads the subagents in a repo after `sync-skills.sh --cursor <repo>`, Antigravity CLI reads translated subagents under `~/.gemini/config/agents/` after `seed.py apply --harness antigravity` (`sync_antigravity_agents.py`), and the other harnesses ignore both folders.
To make a subagent or command work everywhere, rewrite it as a skill.
Two optional skill fields keep the original behavior in Claude Code and Copilot: `disable-model-invocation: true` runs the skill only when the user invokes its slash command, and `context: fork` runs it in its own subagent.
Other harnesses ignore those fields and load the skill as usual.

[`docs/harnesses/`](docs/harnesses/README.md) has one station spec per harness, and each harness that takes seeds keeps its `seed.json` (and optional `sources/`) in its own `.<harness>/` folder. Each spec lists the config, plugins, CLI tools, hooks and permission rules that harness needs, including its privacy and remote-control switches.
`seed.py plan --harness all` in the `agent-harness-configs-sync` skill checks a machine against them.
[`docs/harnesses/HARNESS-PROFILES.md`](docs/harnesses/HARNESS-PROFILES.md) compares the harnesses with dated evidence.

Because every harness reads the same tree, sessions in different harnesses running side by side share one skill set and the same working rules in [`AGENTS.md`](AGENTS.md).
[`agent-mail`](skills/agent-mail/SKILL.md) lets those sessions message each other through files, with no daemon and no network.

> **Models.** An Ollama `:cloud` model is served remotely and has the same exposure as any hosted API, whatever the local-looking command suggests.
> Ollama stays on loopback: `OLLAMA_HOST` is never set to `0.0.0.0` or any routable address, because that publishes an unauthenticated inference endpoint to the network.

## What's inside

Each entry's own file takes precedence over the summaries below: a skill's frontmatter `description` defines when it triggers, and its body defines the workflow.

### Skills

**Session lifecycle**

| Skill | What it does |
|---|---|
| `hi` | Reads the handoff, relevant Git state and one next-work pointer. |
| `cmon` | Restates the last verbose reply in as few words as possible, then holds that register. |
| `fast` | Re-reads the global rules and the session's instructions, then finishes the work heads-down at full speed with no shortcuts, speaking only for blockers. Fires on `/fast` or when the user urges speed; the `worker` subagent preloads it. |
| `notes` | Updates a named document, writes a focused handoff or reconciles session documentation. |
| [reflect](skills/reflect/SKILL.md) | Reviews lasting memory on request and applies approved changes where a writable store exists. |
| [wrap-up](skills/wrap-up/SKILL.md) | Handles scoped commits and pushes. `/wrap-up` and `/wrap-up dev` close a session on `develop`. `/wrap-up release` promotes through a checked PR into `main`. |
| [repo](skills/repo/SKILL.md) | Use `/repo pull` for safe updates across one or more repos, `/repo audit` to check repository standards and `/repo baseline` for setup. |

For routine work, ask to pull, commit or push only what you need. A session close updates
affected notes before committing. If a push could promote work through a queued or
automatic merge, resolve that risk before retrying. [Release instructions](CONTRIBUTING.md#branches-and-commits)
cover the separate promotion step.

**Orchestration and delegation**

| Skill | What it does |
|---|---|
| `spec` | Writes a spec before code: an interview one question at a time, the user's words verbatim, requirements that each quote them, and a plan of slices each with an acceptance command and a real-target flag, checked by `spec_check.py` and approved once. |
| `build` | Implements an approved spec, plan or task list: a focused failing test, the smallest complete change, the relevant suite once at the end, self-review by default and one independent review for a security-sensitive change. A tracked build runs through `slices.py`: each slice opens with a command that fails and closes on that command with its review deferred to the final, which needs the full test suite passing at HEAD and a `build-reviewer-final` pass; `BUILD_STRICT_REVIEW=1` restores a `build-reviewer` per slice and the count-based stops. `slices.py show` prints the build as a step list with each gate's state, which the Claude Code status line shows during a build. |
| `agent-team` | `/agent-team lead` runs live sessions in other repos by direct message: seats own their boards and commits, the lead checks each delivery with `packet_check.py` and a scratch clone, and the user approves every push in the seat. |
| `deep-research` | Multi-angle web research with parallel researchers, cross-validated and cited. |
| [agent-review](skills/agent-review/SKILL.md) | One outside reviewer examines approved files inline or through a read-only library. |
| [agent-conference](skills/agent-conference/SKILL.md) | Use Ask for independent answers or a panel for blind peer review and synthesis. |

**Knowledge, vaults and planning**

| Skill | What it does |
|---|---|
| `kg` | Finds evidence across code and notes offline. Start with `explore` for bounded pages, zoom, multiple clues and [routes to a shared destination](docs/knowledge-management-kit.md#trace-a-shared-destination). Use `search` or `related` for ranked matches, `graph` and `recent` for relationships and changes, and `find`, `outline`, `open` and `links` for direct checks. |
| `kb` | Seeds, adopts and lints flat Markdown knowledge bases (`core-kb` plus `project-kb` and `repo-kb` flavors). See the [Knowledge Management Kit guide](docs/knowledge-management-kit.md) for templates, evidence and companion skills. |
| `gather-learnings` | Sweeps a vault's dated notes and the running session into its learnings file, and keeps its question register current. |
| `compact-notes` | Condenses verbose unstructured text, scratchpad dumps or dated meeting sections into takeaways, decisions, questions and actions, with backup and verify for in-place edits. |
| `get-ready` | Orders user actions and agent handoffs for selected stories, or verifies a briefing. |
| `pr-review` | Checks a diff against requirements and tests. Drafts PR comments and replies on request. |
| [sprint-board](skills/sprint-board/SKILL.md) | Plans, checks and closes selected stories on a standalone board or in a KB. Parent closure needs a separate decision. |
| `teach-me` | Teaches a topic and certifies understanding with a scored retrieval check. |
| `ai-engineering` | AI and agent stack knowledge from a dated catalog, with read, write, build and cross-pollinate modes. |

**Writing, UI and media**

| Skill | What it does |
|---|---|
| `proofread` | Reads a spec, doc, skill, CLI, script or prose passage with fresh-context `reader` subagents per angle (facts, structure, tone), merges their findings before the session edits, and fixes typos or light polish on pasted text in place. |
| `frontend-aesthetics` | Moves UI design past generic AI-generated defaults and verifies the rendered result in a browser. |
| `compress-media` | `/compress-media` shrinks or converts video, audio and images with ffmpeg into a `_small` copy beside each original. |

**Security and station**

| Skill | What it does |
|---|---|
| `sanitize` | Deterministic scrubbing engine, and the commit and push gate behind the global git hooks. |
| `my-security-review-checklist` | Pre-merge security gate for agent tooling, including checks for hidden Unicode. |
| `refcopy` | `/refcopy` owns the reference clones in `~/dev-reference`: disarms each so nothing in it runs, brings in new repos and updates (ClamAV-scanned, swapped in only when clean), files every clone under a kind in its table, and audits their dependencies. It copies nothing out; a project reads the clones in place or copies them with its own tool. |
| `scan` | `/scan <path>` updates ClamAV's signatures if needed, scans a file or folder, and checks apps, installers and programs with Gatekeeper, the signer, the quarantine tag and a SHA-256; `--sweep` lists what in a folder was made on the Mac rather than downloaded; both modes are report-only. |
| `tool-design` | Tooling design standards and deterministic checkers for skills, hooks and CLIs, pointing to `lib/standards/` and opening only the matching kind's references on demand. |
| `agent-harness-configs-sync` | Seeds or reconciles a machine's harness configs and hooks against each `.<harness>/seed.json`. |
| `update` | `/update [plugins\|global\|system\|repos]` inspects pending updates read-only: what each incoming version changes, its new setting defaults against the station seed, and a cutover plan with rollback. Only the `plugins` scope is implemented so far. |
| `agent-mail` | File-based messages between agents working separate repos on the same machine. |
| `nuke` | `nuke` stops every AI process on the machine at once, with `list`, `only`, `except`, `verify`, `--freeze` and `doctor`; it kills anything spawned or connecting out during shutdown and reports writes and persistence changes. It is a standalone command installed as a real copy, with a shell fallback when Python is broken and an independent check after each stop. `/nuke` runs it from a session and keeps that session up. |
| `system-resources` | A quick, read-only check of what is using a Mac or Linux machine's memory, CPU, swap, disk and heat, with helper processes grouped under their app, the background services running, and with `--settings` the macOS switches behind them; each finding comes with a suggested setting or action. |

### Subagents (`agents/*.md`)

| Subagent | What it does |
|---|---|
| `advisor` | Consulted with `/advisor` on strategy, decomposition, risk and proportion. |
| `build-reviewer` | Reviews one `build` slice into a JSON review that `slices.py close` accepts only from it (sonnet). |
| `build-reviewer-final` | Reviews a whole `build` into a JSON review that `slices.py final` accepts only from it (opus). |
| `my-security-reviewer` | Applies the security checklist to a diff before it ships. |
| `reader` | Read-only fan-out worker: answers one bounded question with findings. |
| `researcher` | Source-cited researcher for one angle; the `deep-research` worker. |
| `worker` | Fan-out worker that changes the tree and returns evidence of what it changed. |

### Commands (`commands/*.md`)

| Command | What it does |
|---|---|
| `/advisor` | Asks the `advisor` subagent one question about a plan. |

Development stages and everyday workflows are skills (`skills/*/SKILL.md`, which Claude Code also exposes as slash commands such as `/spec`, `/build`, `/cmon`, `/reflect` and `/wrap-up`). `/spec` and `/build` adapt parts of Addy Osmani's [`agent-skills`](https://github.com/addyosmani/agent-skills) (MIT).
Third-party skills come from installed plugins, never from this tree; [`SPEC-CLAUDE-CODE.md`](docs/harnesses/SPEC-CLAUDE-CODE.md) section 3 lists them.

### Status line

The Claude Code status line shows the model, folder, branch with the counts of files not committed and commits not pushed, reasoning effort, context, session cost and rate-limit use.
During a `build` it prints the build's step list above those two lines, read from the build's own record: a title per slice with its state and a cell per gate.
The main and subagent status-line scripts and what each field means are in [`SPEC-CLAUDE-CODE.md`](docs/harnesses/SPEC-CLAUDE-CODE.md), section 9.
Antigravity CLI has its own native status line ([`.antigravity/sources/statusline.sh`](.antigravity/sources/statusline.sh)), reading Antigravity's compaction-aligned context percentage, active-family `.quota` buckets, estimated USD cost, mode, git counts, and running subagent/task counts ([`SPEC-ANTIGRAVITY.md`](docs/harnesses/SPEC-ANTIGRAVITY.md)).

![Status line on a Sonnet 5 session at medium effort: 42k of context, $0.43 spent, neither rate limit registering yet.](images/statusline-cheap.png)

## Design principles

Three rules guide what stays in this repo and how it is enforced.

### Skills target model failure modes

Every skill here fixes something the model gets wrong on its own.
`frontend-aesthetics` exists because default UI taste is generic.
There is no generalized backend skill because there is no generalized backend mistake to correct, and a skill that only repeats what the model already knows does not fire.
Retired skills are kept in `skills-archive/` in the upstream repo until their stack is needed again.

### Permissions are enforced in config

Prose does not stop an agent from running a tool.
Telling a subagent it is read-only while giving it `Bash` does not prevent it from editing files.
Advisory agents get a read-only `tools:` allowlist instead, because the harness enforces that boundary.

### Automated checks run outside the authoring model

Asking the model that wrote the code to run its own checklist is unreliable, so the mechanically checkable rules ship as scripts that exit non-zero: `slop_check.py` for machine-writing tells and `unicode_smuggle_check.py` for instructions hidden in invisible characters.
Decisions that require judgment remain in the prose instructions.

## Layout

Repository layout at a glance:

```
~/.agents/
  skills/          one folder per skill, each with a SKILL.md plus optional scripts and tests
  skills-archive/  retired skills; not synced, restored with git mv (upstream only, not in the public copy)
  lib/             shared standards (`lib/standards/`) and any Python modules shared across skills (`ships: repo-lib`)
  agents/          one .md per subagent
  commands/        one .md per slash command
  hooks/           Claude Code's hooks, their helpers and manifest, synced to ~/.claude/hooks
  hooks-archive/   retired hooks and why each went (upstream only, not in the public copy)
  agents-archive/  retired subagents and why each went (upstream only, not in the public copy)
  .<harness>/      one folder per seeded harness (.claude/, .codex/, .copilot/, ...): seed.json and optional sources/
  docs/            what the repo is: SPEC.md, decisions, and one station spec per harness in docs/harnesses/
  tests/           station hook suites, repo-wide checks, run_all.py (runs every suite)
  sync-skills.sh   links skills, agents and commands into ~/.claude
  sync-hooks.sh    copies hooks/ into ~/.claude/hooks and writes their wiring
  AGENTS.md        the rules every agent works under
```

Third-party plugins load from their own cache under `~/.claude/plugins/` and never read or write here, so updating one cannot change a skill in this tree.

## More

- [`AGENTS.md`](AGENTS.md) - the rules every agent works under, in every harness. Claude Code loads it through the one-line pointer in [`.claude/sources/CLAUDE.md.example`](.claude/sources/CLAUDE.md.example).
- [`docs/SPEC.md`](docs/SPEC.md) - what this repo is, its scope and invariants; decisions are in [`docs/adr/`](docs/adr/).
- [`CHANGELOG.md`](CHANGELOG.md) - what each push changes and any action a pulling machine needs to take.
- [`CONTRIBUTING.md`](CONTRIBUTING.md) - setup, branches, skill conventions, verification and style.
- [`SECURITY.md`](SECURITY.md) - reporting a vulnerability in a repo whose payload is instructions an agent executes.

## License

[MIT](LICENSE).
