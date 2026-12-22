# SPEC-COPILOT.md - GitHub Copilot station

This source folder seeds native shared skills, a non-overwriting global guidance
pointer, and the four settings listed under Seeding. Custom agents, hooks, MCP
registrations, persistent tool grants, and project trust are not installed by
this baseline. Historical observations retain their original versions and dates.

GitHub Copilot's agent, in VS Code and in the `copilot` CLI. The two share one
user-level configuration root at `~/.copilot/`, so setting up either sets up
both. This is the station that surfaced the skill-portability problem recorded
below, and the only one so far to reject any of this repo's skills.

**Verified on the laptop 2026-10-14:** `GitHub Copilot CLI 1.0.81` (npm), probed
with `harness_probe.py` in the `agent-harness-configs-sync` skill; `copilot skill
list` names this repo's skills with no sign-in, and that command is the probe's
discovery canary for this harness.

## Strengths

What this harness is for on this station. Each claim is marked **observed**
(seen in a run here), **doc-derived** (from GitHub's documentation) or
**impression** (the user's working sense, not yet measured).

- **The GitHub lane - doc-derived.** Copilot's agent ships with GitHub's own
  tooling: repository, issue and pull-request operations through its built-in
  GitHub MCP server and the `gh`-authenticated account, with `gh skill` for
  installing skills from repositories. For work whose object is a GitHub
  artifact rather than a local tree, this is the harness that already has the
  tools.
- **The strictest `SKILL.md` parser - observed.** It rejected 8 of 24 skills on
  2026-08-08 that every other harness accepted, and `copilot skill list` names
  the file and reason for each rejection without authentication. It is the
  portability check this repo runs before claiming a skill loads everywhere
  (`skill-design`).
- **One configuration for the editor and the CLI - doc-derived.** Both read
  `~/.copilot/`, and VS Code reads `~/.claude/CLAUDE.md` when
  `chat.useClaudeMdFile` is on, so the global rules reach it with one setting.
- **Effort as a session flag with the widest range - observed.** `--effort`
  takes `none` through `max`, the only harness with `none` and `minimal`
  (`../specs/HARNESS-MODELS-AND-EFFORT.md`).
- **Not yet a conference member or a task lane - observed.** No `copilot-task`
  skill exists and it sits on no panel, so there is no measured quality figure
  for it here.

Limits that bound the lane: GitHub-hosted inference fronting several vendors,
so medium-stakes only (`SPEC.md` invariant 6); content exclusion is an org or
enterprise setting in GitHub's web UI, with nothing to write in a repo.

## Config locations

| Scope | Path | Holds |
|---|---|---|
| CLI and editor, global | `~/.copilot/config.json` | application-managed state; holds no seedable keys on a default install |
| CLI and editor, global | `~/.copilot/settings.json` | settings, changeable in-session with `/settings KEY VALUE`; absent on a default install |
| CLI and editor, global | `~/.copilot/mcp-config.json` | MCP servers, not created by default |
| CLI and editor, global | `~/.copilot/copilot-instructions.md` | personal always-on instructions, seeded as a shared-guidance pointer |
| CLI and editor, global | `~/.copilot/hooks/`, `~/.copilot/agents/`, `~/.copilot/instructions/` | hooks, custom agents (`*.agent.md`), scoped instructions |
| Credentials | the system keychain | the `/login` device-flow token; a bare `~/.copilot` says nothing about login state |
| Remote control (invariant 7) | per session: `--no-remote-export`; `settings.json` has no persistent key (`copilot --help` and `copilot help config` at 1.0.81, 2026-10-15) | session export to GitHub web and mobile and remote control from them, both off unless `--remote` or `--remote-export` is passed; any headless invocation this repo's scripts build passes `--no-remote-export` (none exists yet); OpenTelemetry export is off unless configured |
| Telemetry (invariant 7) | **no off switch** at 1.0.81: no flag, config key or environment variable; `COPILOT_OFFLINE=true` stops it but also drops GitHub sign-in and needs a local model provider (`copilot help environment`, 2026-10-29) | one `--log-level all` run logged twelve `cli.telemetry` event kinds (session start and shutdown, model change, memory usage, MCP policy checks and others) sent to `telemetry.individual.githubcopilot.com`; unresolved |
| Editor, global | `~/.claude/CLAUDE.md` | read when `chat.useClaudeMdFile` is on |
| Project | `.github/copilot-instructions.md` | always-on instructions, not installed by this baseline |
| Project | `.github/instructions/`, `.github/prompts/`, `.github/agents/`, `.github/hooks/`, `.github/skills/` | scoped instructions, prompt files, agents, hooks, project skills |
| Project | `AGENTS.md` at the repo root | rules, read per repo |

## Skills: nothing to install

Copilot reads **`~/.agents/skills/`** as a personal skill location. Cloning this
repo to `~/.agents` is the entire setup.

| Scope | Paths |
|---|---|
| Project | `.github/skills/`, `.agents/skills/`, `.claude/skills/` |
| Personal | `~/.copilot/skills/`, **`~/.agents/skills/`** |
| Other | plugin-bundled skills, and directories added with `copilot skill add` |

A project skill wins over a personal skill of the same name.

Frontmatter: `name` (max 64 characters) and `description` (max 1024) required,
plus optional `argument-hint`, `user-invocable` (default true),
`disable-model-invocation` (default false) and the experimental `context`, which
accepts `fork` to run the skill in a subagent and return only its result. In VS
Code, `context: fork` needs `github.copilot.chat.skillTool.enabled`.

Skills are invoked from the `/` menu or chosen by the model from the
`description`. `copilot skill list` prints everything discovered, and `/skills`
does the same inside a VS Code chat.

**Confirmed by observation 2026-08-08** with Copilot CLI 1.0.78 on this machine:
`copilot skill list` names `~/.agents/skills` as a personal source in its own
help text and loads all 24 of this repo's skills from it, with no setup step.

## The eight skills Copilot refused, and what they exposed

The first run of `copilot skill list` loaded only 16 of 24. The 8 failures were
ours rather than Copilot's:

| Cause | Skills |
|---|---|
| `description` over the 1024-character limit | `ai-agent-project-scaffold`, `ai-slop-magic-eraser`, `my-security-review-checklist` |
| Frontmatter fails to parse, a bare `: ` in the plain description scalar | `cover-me`, `dimensional-data-modeling`, `meta-loop`, `reflect` |

Both are real violations of the Agent Skills specification, which caps
`description` at 1024 characters and expects valid YAML. Claude Code accepts all
24, which is why they stayed broken.

Fixed the same day. Every description was rewritten into a 600-800 character
house band, the colons became spaced hyphens, and both `copilot skill list` and
`opencode debug skill` now return all 24 with no failures. `skill-design`
carries both checks and names these two commands as the way to run them, since
neither needs authentication and both report the file and the reason.

Copilot is the strictest parser of the harnesses tried here, which is what makes
it useful beyond its own station: it is the cheapest available conformance test
for the skills tree.

## Rules: shared guidance reaches each surface

**CLI global instructions - doc-derived at 1.0.128.** Copilot reads
`~/.copilot/copilot-instructions.md`. The seed creates that file only when
absent, pointing to `~/.agents/AGENTS.md`; an existing local file is never
overwritten. `copilot instruction list` reports discovered instruction sources.

VS Code reads **`~/.claude/CLAUDE.md`** when `chat.useClaudeMdFile` is enabled,
along with a workspace-root `CLAUDE.md` and `.claude/CLAUDE.md`. On any machine
set up per [`SPEC-CLAUDE-CODE.md`](SPEC-CLAUDE-CODE.md) that file already exists, so the
global rules carry over with one setting rather than a second copy.

| Artifact | Workspace | User |
|---|---|---|
| `AGENTS.md` | repo root, subdirectories when nested support is on | none |
| `CLAUDE.md` | root, `.claude/CLAUDE.md` | `~/.claude/CLAUDE.md` |
| Always-on instructions | `.github/copilot-instructions.md` | `~/.copilot/copilot-instructions.md` |
| Scoped instructions | `.github/instructions/*.instructions.md` | `~/.copilot/instructions/` |
| Prompt files | `.github/prompts/*.prompt.md` | user profile |
| Custom agents | `.github/agents/*.agent.md` | `~/.copilot/agents/` |
| Hooks | `.github/hooks/` | `~/.copilot/hooks/`, or inline in `settings.json` |
| MCP | project `mcp-config.json` | `~/.copilot/mcp-config.json` |

Relevant settings: `chat.useAgentsMdFile`, `chat.useNestedAgentsMdFiles`
(experimental), `chat.useClaudeMdFile`, `chat.instructionsFilesLocations`,
`chat.agentSkillsLocations`. An `*.instructions.md` file takes an `applyTo` glob
so it loads only for matching files, which is the closest analogue to Cursor's
`.mdc` rule globs.

When Agent Host is on, VS Code reads user-level customization from the
harness-agnostic `~/.copilot` and `~/.claude` directories rather than from the VS
Code profile, which is what makes one setup serve both the editor and the CLI.

## What does not carry over

**Subagents.** Copilot's custom agents are `*.agent.md` in `~/.copilot/agents/`.
The concept maps onto this repo's `agents/` tree but the format and extension do
not, so nothing ports without a conversion. Unlike Cursor, Copilot reads no
`~/.claude/agents/` compatibility path.

**Commands.** No `~/.agents/commands/` equivalent. Copilot's prompt files
(`*.prompt.md`) are the nearest artifact, and again the format differs. The
portable route is a skill carrying `disable-model-invocation: true`, which
Copilot supports directly.

## The CLI

`npm install -g @github/copilot`, config root `~/.copilot`, relocatable with
`COPILOT_HOME`. Settings live in `~/.copilot/settings.json` and can be changed
in-session with `/settings KEY VALUE`; `copilot help config` lists every key.
VS Code bundles its own copy of the same binary under the `github.copilot-chat`
extension and offers to fetch it on first use, so the two can be different
versions on one machine.

**PATH gotcha, observed 2026-08-27:** VS Code's integrated terminal prepends the
bundled copy's directory (`.../globalStorage/github.copilot-chat/copilotCli`) to
`PATH`, so inside that terminal `copilot` resolves to the bundled version even
when a newer npm-installed one exists (`which -a copilot` shows both). The
injection comes from the extension, not from any shell rc file; plain shells
resolve the npm copy. Both copies share `~/.copilot`, so the skew is version
only, not configuration.

Authentication is the CLI's own device flow: run `copilot` interactively and use
`/login`. It does not reuse `gh`'s keyring token, and it stores its credentials
in the system keychain rather than under `~/.copilot`, so a bare config root
says nothing about login state - verify with a minimal `copilot -p` turn, which
errors fast when unauthenticated.

`gh skill` installs skills from GitHub repositories, in public preview and
needing GitHub CLI 2.90.0 or later. Treat anything it fetches as untrusted:
GitHub does not verify skills, and `gh skill preview` exists so the content can
be read before it lands. That is the same posture
[`my-security-review-checklist`](../../skills/my-security-review-checklist/) already
requires for third-party agent tooling.

## Permissions (verified 2026-08-28, CLI 1.0.81)

**Grants are per-invocation flags, not persistent config.** There is no
persistent per-tool allow/deny list; `~/.copilot/config.json` carries only
`defaultPermissionMode` (`manual` / `assisted` / `allow-all` - **interactive
sessions only**, explicitly ignored in `-p` runs), `trustedFolders` (folders
granted read/execute), and `allowedUrls`/`deniedUrls` (deny takes precedence).
Everything else rides the spawn: `--allow-tool` / `--deny-tool` /
`--allow-all-tools` / `--allow-all-paths` / `--add-dir` / `--allow-url`.

**Headless semantics, verified:**

- **Read-only commands auto-approve with no grant at all** - `whoami` ran with
  only `shell(date)` allowed. Grants gate the write-shaped and destructive
  commands, so a seat needs far fewer `--allow-tool` entries than its full
  command surface.
- **Narrow grants are word-prefix**: `--allow-tool 'shell(touch)'` let
  `touch probe-file.txt` run; without it the same command hard-denied. The
  documented prefix form `shell(npm run test:*)` extends this to subcommands
  (doc-derived, not separately probed).
- **Denial shape** (`--output-format json`, JSONL): `tool.execution_complete`
  with `error: {"message": "Permission denied and could not request permission
  from user", "code": "denied"}`; the turn continues, the model reports the
  denial, and the process exits non-zero when the task failed. There is no
  hanging prompt headless.
- **No interactive trust prerequisite** for working in the spawn cwd;
  `--add-dir` extends file access beyond it, `trustedFolders` is the persistent
  equivalent.
- `-s/--silent` prints only the agent response; `--log-level none` quiets the
  banner but the JSONL stream stays verbose (model-call telemetry rides it) -
  filter by `type` prefix (`tool.`, `assistant.message`).

**Seat guidance:** reach for `--available-tools` first - per the section below it
is the only flag that makes this harness deny-by-default, and it decides which
tools exist for the run rather than which are approved. Within that surface,
replace `--allow-all-tools` with the handful of write-shaped commands the seat
genuinely needs (`--allow-tool 'shell(git)'`, `--allow-tool 'write'`, ...) and let
read-only auto-approval carry the rest; add `--deny-tool` for anything that must
stay off even if a broad allow lands later.

### The two permission flags take different vocabularies (verified 2026-08-29)

This is the trap on this harness, and it is the same shape as Cursor's dead
literal token: a rule that looks correct, matches nothing, and reports nothing.

| Flag | Vocabulary | Works | Silent no-op |
|---|---|---|---|
| `--deny-tool` / `--allow-tool` | the documented `kind(argument)` permission syntax | `shell(printenv)` | `bash` |
| `--available-tools` | the runtime's **internal tool names** | `bash` | `shell` |

Probed with a UUID injected into the spawn's environment and requested via
`printenv` - only the shell tool can reach process environment, so the value
appearing in the reply proves shell executed, and the value is unguessable.

- `--deny-tool 'shell(printenv)'` blocked it, with and without
  `--allow-all-tools`, confirming that denial outranks a blanket allow.
- `--deny-tool bash` did **not** block it across two runs. `bash` is the
  internal tool name and is not a permission token.
- `--available-tools=view,glob,grep` blocked it 5/5; `--available-tools=bash,view`
  permitted it 3/3. So that flag enforces, and it is differential rather than
  simply breaking the session.
- `--available-tools=shell` blocks everything, because `shell` names no tool and
  the resulting set is empty.

`--available-tools` is therefore the only flag that turns this harness's
permissive default into deny-by-default, and it is the one worth reaching for.

**The internal tool names**, read from a live run's JSON on CLI 1.0.81: `bash`,
`create`, `edit`, `view`, `glob`, `grep`, `task`, `skill`, `sql`,
`session_store_sql`, `web_fetch`, `fetch_copilot_cli_documentation`,
`list_agents`, `read_agent`, `write_agent`, `list_bash`, `read_bash`,
`stop_bash`.

**Granting `bash` forfeits the boundary.** A tool allowlist bounds a seat only
while every allowed tool is narrow; `bash` is every capability, and `task`,
`skill`, `sql` and `web_fetch` are similarly general. So an allowlist containing
`bash` withholds whole tools without bounding the filesystem - a surface
reduction, not containment. The test for any seat: if it needs a shell, tool
permissions cannot bound it and the boundary has to be the OS.

Pin the version beside any rule written from this section. `github/copilot-cli`
issue #2722 is open and reports pattern-scoped denies blocking everything or
nothing and denies not cross-applying between tools, so a release may change
enforcement. A version bump is a reason to re-probe, not a reason to relax.

## Models

Copilot's hosted inference, fronting OpenAI, Anthropic and Google models through
GitHub's infrastructure. `SPEC.md` invariant 6 treats that as **hosted
third-party** and bounds this station to medium-stakes work, whichever model is
selected in the picker.

Content exclusion is configured in GitHub's web UI at org or enterprise level
only, with no in-repo file, which is why the exclusion table in
[`SPEC-CLAUDE-CODE.md`](SPEC-CLAUDE-CODE.md) lists Copilot as having nothing to write here.

## Verification status

Copilot CLI 1.0.78 installed and run on this machine **2026-08-08**; skill
discovery and the eight failures are confirmed by observation. VS Code 
customization paths and settings keys are from Microsoft's documentation on the
same date and are not separately confirmed.

Re-verified **2026-08-27**: standalone CLI 1.0.81 installed via
`npm install -g @github/copilot` (the only copy previously on this machine was
VS Code's bundled 1.0.78); `copilot skill list` loads all 32 of this repo's
skills from `~/.agents/skills` with zero failures, no authentication needed.
Signed in the same day via the `/login` device flow; credentials land in the
system keychain, not `~/.copilot` (the directory staying bare is not evidence
of a missing login - probe with a `copilot -p` turn instead). An authenticated
in-session probe enumerates the full repo skills tree.

## Seeding

What this harness inherits natively from `~/.agents` and what has to be
installed. Shapes are defined once in
[`SEEDING-SHAPES.md`](SEEDING-SHAPES.md).

| Element | Shape | Station path | Notes |
|---|---|---|---|
| Skills | `NATIVE` | reads `~/.agents/skills/` | verified by `copilot skill list`, which needs no sign-in and names the file and reason for every rejection - the strictest parser in the tree and the cheapest conformance test |
| Subagents | `N/A` | - | shared definitions are not seeded; native mapping and restrictions need architecture review and verification |
| Commands | `N/A` | - | no shared command tree is installed; the portable route is a skill |
| Rules | `POINTER` | `~/.copilot/copilot-instructions.md` | source `.copilot/sources/copilot-instructions.md` instructs Copilot to read shared `~/.agents/AGENTS.md`; created only when absent, existing guidance is preserved |
| Rules, IDE | `FRAGMENT`, pending probe | VS Code `settings.json` (`~/Library/Application Support/Code/User/settings.json` on macOS, `$VSCODE_PORTABLE` aware) | one key: `chat.useClaudeMdFile`. UNVERIFIED that it delivers the rules: the file it would read, `~/.claude/CLAUDE.md`, is the one-line import `@~/.agents/AGENTS.md`, and Copilot's documentation of the key describes no import syntax. Seeds nothing until a Copilot Chat session with the key on recites a rule from `AGENTS.md`; this station has no Copilot Chat extension installed (2026-10-15) |
| Rules, project | `N/A` | repo-root `AGENTS.md` | read in project scope; no duplicate project instruction file is installed |
| Permissions | `N/A` | - | there is no persistent per-tool allow/deny list of the user's own. Grants ride every spawn, and a caller that omits them has no boundary; the Launch flags row carries the denies for interactive use |
| Launch flags | `FRAGMENT` | `~/.zshrc` | one `alias copilot="..."` line, so an interactive session starts with `--disable-client-telemetry`, `--no-remote-export` and a `--deny-tool` for `shell(git push)`, `shell(rm)`, `shell(sudo)` and the four detacher programs. The flags were accepted by 1.0.128; `--no-remote-export` is no longer listed in its `--help`, which names `--sync-session=off` for one run and the `remoteExport` settings key. Scripted runs pass their own flags and do not read the alias |
| Settings | `FRAGMENT` | `~/.copilot/settings.json` (under `COPILOT_HOME`) | five keys: `remoteExport: false` (no session history exported to the GitHub account; `copilot help sessions` at 1.0.128 says history is synced when signed in unless this is false), and four read by the 1.0.81 bundle from this file: `memory: false` (Copilot Memory stores repository facts on GitHub's servers, shared with code review and the cloud agent; default on for interactive sessions), `customAgents.defaultLocalOnly: true` (only local custom agents, never an organization's or enterprise's remote ones; default `false`), `autoUpdate: false` (the CLI otherwise downloads and runs newer versions itself, past the Homebrew pin and the egress audit; default `true`), `includeCoAuthoredBy: false` (no Co-authored-by trailer on commits, matching the no-attribution rule; default `true`). Verified in `copilot help config` and the bundle's settings reads, 2026-11-01 |
| Trust and URLs | `FRAGMENT`, pending probe | UNVERIFIED - `~/.copilot/config.json` self-describes as application-managed and holds none of these keys on a default install; this spec's own table puts user settings in a `settings.json` that does not exist here | keys, once the location is confirmed: `defaultPermissionMode`, `trustedFolders`, `allowedUrls`, `deniedUrls`. These widen reach, so a seed moves them only in the restrictive direction - `deniedUrls` and `defaultPermissionMode: manual`. `allow-all` is never seeded, and `trustedFolders` entries are approved individually. Seeds nothing until probed |
| Hooks | `N/A` | `~/.copilot/hooks/` or inline in `settings.json` | location is documented at 1.0.128; shared hooks are not activated until native event semantics and the cross-harness hook architecture are verified |
| MCP servers | `N/A` | `~/.copilot/mcp-config.json`, not created by default | nothing is seeded: as with permissions, every control rides the spawn, so a caller that omits the flags has no boundary. `github-mcp-server` is built into the CLI and enabled by default with a subset of its tools, so a server is present whether or not that file exists; `--disable-builtin-mcps` and `--disable-mcp-server <name>` turn servers off per invocation, and `--add-github-mcp-tool`/`--add-github-mcp-toolset` widen the tool set, so neither is ever seeded widened. Alone among the harnesses here it allowlists whose initialization instructions reach the system prompt, which `--allow-all-mcp-server-instructions` disables and a seed therefore never sets. Placement rules: [`MCP-PLACEMENT.md`](MCP-PLACEMENT.md) |

The `N/A` on permissions is the important row. Every other harness here has some
persistent surface to seed; this one has none, so its boundary exists only in the
arguments of whatever spawns it. A sync can make this station tidy but it cannot
make it bounded.

## Station config

Not adapted beyond the table above. No `~/.copilot/settings.json` exists on a
default install; the Settings row creates it with its four keys. The Rules row
creates `~/.copilot/copilot-instructions.md` only when absent. Shared agents and
hooks are not installed by this baseline.

## Architecture

From official docs, accessed 2026-11-25, plus the observed permission facts in this spec. The CLI is closed source, and only the first 100,000 of about 479,000 characters of the CLI command reference were read. Hub: [`HARNESS-ENGINEERING.md`](HARNESS-ENGINEERING.md#the-architecture-section).

1. **Loop:** the loop is not described. Messages sent while Copilot responds are queued. The coding agent stops at 59 minutes per Actions session. `/goal` takes `--max-ai-credits N`, after which autopilot pauses. Turn caps and loop detection: **unknown**. **docs** https://docs.github.com/en/copilot/concepts/agents/coding-agent/about-coding-agent, https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-command-reference
2. **Tools:** parallel calls and whether the list is fixed or dynamic: **unknown**. MCP servers are managed with `/mcp` and `copilot mcp`. The internal tool names (`bash`, `view`, `edit`, `task` and others) were read from a live run at CLI 1.0.81. **observed**
3. **Permissions:** modes `manual`, `assisted` (an LLM approves requests it judges safe) and `allow-all`. Flags `--allow-tool`, `--deny-tool` (deny wins) and `--available-tools`. Read-only commands auto-approve. Only `--available-tools` turns the permissive default into deny-by-default, and granting `bash` forfeits the boundary. Sandbox semantics (`copilot sandbox ca` exists): **unknown**. **observed** (CLI 1.0.81, see Permissions above), **docs** https://docs.github.com/en/copilot/concepts/agents/about-copilot-cli
4. **Context:** auto-compaction runs in the background near 95% of the token limit. `/compact` is manual and `/context` shows a token breakdown. Tool-output limits, summary format and survivors: **unknown**. **docs** https://docs.github.com/en/copilot/concepts/agents/about-copilot-cli
5. **Cache:** no prefix-stability or cache-marker facts were found. **unknown**
6. **Sessions:** `/resume` and `--continue` restore a session, with approvals restored except directory approvals and policy grants. Interrupted-session restore is opt-in (`COPILOT_ENABLE_INTERRUPTED_SESSION_RESTORE=1`). Storage format, location and fork: **unknown**. **docs** https://docs.github.com/en/copilot/concepts/agents/about-copilot-cli
7. **Errors:** retries, backoff and overflow handling: **unknown**.
8. **Rules files:** custom instruction files "combine instead of using priority-based fallbacks". `copilot instruction list` shows discovered sources. This spec's tables list `.github/copilot-instructions.md`, `.github/instructions/` and `AGENTS.md`. Order and size caps: **unknown**. **docs** https://docs.github.com/en/copilot/concepts/agents/about-copilot-cli
9. **Front ends:** `-p/--prompt` runs once and exits. `--output-format text|json` is documented for `copilot workflow run`, and no general-session event schema was found. ACP support: **unknown**. **docs** https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-command-reference
10. **Subagents:** custom agents (`*.agent.md`) that Copilot delegates to automatically. `/tasks` shows nested subagents as a tree, and sync tasks can be promoted to background. Context isolation, depth and concurrency limits: **unknown**. **docs** https://docs.github.com/en/copilot/concepts/agents/about-copilot-cli

## Observed 2026-12-20 and 2026-12-21, to fold into the sections above

- 2026-12-21, 1.0.128, one station: `copilot help sessions` says session history is synced read-only to the GitHub account when signed in, and that `remoteExport: false` stops it; `copilot help config` lists `remoteExport`. The station's `settings.json` did not hold the key; the seed sets it to `false`. Whether a sync had happened was not looked at. `--no-remote-export` is no longer listed by `--help` and is still accepted (an unknown flag is rejected, this one is not); `--sync-session=off` is the listed per-run form. `copilot help environment` lists `COPILOT_TELEMETRY_DISABLED` as the process-wide form of `--disable-client-telemetry`, and `copilot help config` lists `sandbox.enabled`.
- 2026-12-21: the seeded alias is in the shell profile and a new login shell resolves `copilot` to it. A session started through it has not been observed.

- At 1.0.128 a station holds `~/.copilot/permissions-config.json`, which the documentation describes as the saved tool and directory approvals for each project location. Approvals the user grants persist there. No rule can be written into it ahead of time, so the Permissions row stays `N/A`.
- The telemetry row above was written at 1.0.81. The documentation read on this date names a per-run flag, `--disable-client-telemetry`, which is not saved in configuration. It has not been observed on a station.
- The hooks reference says a hook registered under the PascalCase event name receives `tool_name` and `tool_input`. The tool names recorded above at 1.0.81 are lowercase and were not read again at 1.0.128, so no guard here is known to recognize them.
