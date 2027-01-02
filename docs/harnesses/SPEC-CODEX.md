# SPEC-CODEX.md - OpenAI Codex CLI station

Migration note: historical station observations below retain their original dates.
This relocation does not activate hooks, agents, permissions, or config.
Historical observations require versioned rechecks before new installation.

The medium-stakes lane: everyday work that nothing else depends on. Config lives at
`~/.codex/`.

Historical compatibility evidence below covers specific CLI versions; verify the
target installation before relying on it. Device inventory, installation paths,
local settings and probe transcripts stay outside committed sources.

## Baseline and current documentation

Codex reads shared skills natively. The [seed manifest](../../.codex/seed.json)
manages the guidance pointer, personal roles, command rules, a shell hook and five
privacy settings. MCP registration, project trust, hook trust, approval routing and
memory preferences stay local. See [Seeding](#seeding) for each boundary.

Current [hook documentation](https://learn.chatgpt.com/docs/hooks) says a
PreToolUse decision of `ask` is unsupported: the hook fails and the tool call
continues.
The probe in the Hooks section below saw the same: the call ran, with no notice.
A hook whose answer is `ask` therefore does not guard here; a Claude-shaped response alone does not establish parity.

## Strengths

What this harness is for on this station. Each claim is marked **observed**
(seen in a run, a bench or a conference here), **doc-derived** (from OpenAI's
documentation) or **impression** (the user's working sense, not yet measured).

- **The strongest second opinion on reasoning questions - observed.** As the
  `codex` member of `agent-conference` on `gpt-6-astra`, it ranked first of five
  valid members on 2026-10-13 and third of six on 2026-10-12
  (`tasks/reviews/*/tally.md`).
- **Bounded delegation that holds - observed.** `/task codex` runs it headless in
  a detached worktree with the sandboxed shell, network off and edits as
  `apply_patch`; the file allowlist and the diff review are the contract. The
  probe facts are in the delegation section below.
- **Effort as a per-model dial up to `ultra` - observed.** The model cache read
  on 2026-10-14 lists `gpt-6.1-sol`, `gpt-6-astra`, `gpt-6-sol`, `gpt-6-luna`,
  the three `gpt-5.6` tiers and the internal `gpt-reserve` and
  `codex-auto-review`; the `sol` and `astra` models and `gpt-5.6-terra` accept
  `ultra`, the rest stop at `max`
  (`../specs/HARNESS-MODELS-AND-EFFORT.md`).
- **Hooks in Claude Code's file shape - observed.** Codex reads
  `~/.codex/hooks.json` since 0.162.1 and persists trust per definition in
  `config.toml`; its hooks were captured 2026-10-13 and are read by
  `hooks/_input.py`. One hook is seeded, the path guard on shell calls (see Seeding).
- **Frontend and component work - impression.** The user's working sense is
  that Codex drafts UI well; no bench task measures it yet. It is a hypothesis
  to test rather than a routing rule.

Limits that bound the lane: OpenAI-hosted, so medium-stakes only (`SPEC.md`
invariant 6); reads are not sandboxed; a headless run writes a trust entry
unless `CODEX_HOME` is isolated.

## Config locations

| Scope | Path | Holds |
|---|---|---|
| Global | `~/.codex/config.toml` | model, effort, the privacy fragment below, `[projects]` trust, the ChatGPT app's plugin and MCP tables |
| Global | `~/.codex/hooks.json`, `~/.codex/hooks/` | hook wiring and scripts; the seed writes `hooks.json` with one hook that runs from `~/.agents/hooks/`, and copies no script |
| Global | `~/.codex/rules/*.rules` | exec-policy rules; `default.rules` is the user's own, `station.rules` is seeded |
| Global | `~/.codex/auth.json` | the ChatGPT sign-in; never copied, symlinked into an isolated `CODEX_HOME` by `/task codex` |
| Global | `~/.codex/models_cache.json` | the model lineup and effort levels, refreshed by the CLI |
| Global | `~/.codex/skills/` | Codex's own skill folder; this station uses `~/.agents/skills/` instead |
| Remote control (invariant 7) | `[features] daemon_auto_start = false` and `[analytics] enabled = false` in `~/.codex/config.toml`; `codex remote-control` never started | the shared app-server daemon, remote control and analytics, required off; verify locally; the paragraph "An interactive session leaves a daemon running" says what the daemon does when on |
| Project | `AGENTS.md` at the repo root | rules, read per repo |
| Project | `.agents/skills/` | project skills, with the parent and repo-root variants in the table below |

## Skills: nothing to install

Codex reads **`$HOME/.agents/skills`** directly. Cloning this repo to `~/.agents`
is the entire setup. It follows symlinked skill folders.

Historical observation, 2026-07-31; recheck on the target version.

Its full discovery set, per OpenAI's documentation on that date:

| Path | Scope |
|---|---|
| `$CWD/.agents/skills` | current directory |
| `$CWD/../.agents/skills` | parent, for nested repos |
| `$REPO_ROOT/.agents/skills` | repository root |
| `$HOME/.agents/skills` | user, and what this repo provides |
| `/etc/codex/skills` | system-wide |

Skills are invoked with `/skills` or by typing `$`, and Codex may also select one
implicitly from its description.

## Shared subagents

Shared skills load natively. The station seed translates the shared Markdown roles into
personal [Codex agents](https://developers.openai.com/codex/subagents/) under
`~/.codex/agents/`. The shared writing worker is `general` in Codex. The built-in
`worker` remains available. Claude Code continues to use its original files and names.

Codex inherits the parent model and permissions. The adapter preserves explicit effort,
converts required skills to read instructions, and expresses tool and turn limits as guidance.
The role file cannot independently enforce Claude's tool list, model pin or turn ceiling.
Use the standalone procedure when a workflow requires those controls. Never grant new
permissions just to make a role available.

Use `seed.py plan --harness codex --element Subagents --check` before applying the same
selection. The seed refuses conflicting roles, modified generated files and unsafe target
paths. Review retired roles explicitly. A new session is needed for reliable discovery.
Codex CLI 0.180.0 exposed the seven names and descriptions in the role selector of
`codex debug prompt-input` in an isolated home. This offline check does not run a child.

The shared command tree still needs an adapter. Commands in `~/.agents/commands/`
were absent in the 2026-07-31 CLI check.

## Permissions

Codex's model is an approval policy times an OS-level sandbox, and the sandbox is the enforcement.
No per-command allowlist was recorded at 0.150.1; at 0.178.0 command rules exempt named command prefixes from both (see Command rules below).
Everything else below was historically verified headlessly.

**Where rules live.** `~/.codex/config.toml` is the base; `-p/--profile <name>`
layers `$CODEX_HOME/<name>.config.toml` over it; `-c key=value` overrides per
invocation (e.g. `-c 'sandbox_permissions=["disk-full-read-access"]'`).
Per-directory trust is recorded in config.toml as
`[projects."<path>"] trust_level = "trusted"` - existing configurations may carry
such entries from prior use.

**Headless (`codex exec`) prerequisites.** It refuses to run in a directory
that is neither a git repo nor trusted, without `--skip-git-repo-check`:
`Not inside a trusted directory and --skip-git-repo-check was not specified.`
It also reads stdin, so a driver must close it (`</dev/null`) or the process
waits.

**Sandbox semantics.** `-s read-only | workspace-write | danger-full-access`.
In `read-only`, commands still execute but writes fail at the OS layer -
verified: `date` returned output while a file creation failed inside the turn
with `zsh: operation not permitted`. A denial is therefore an ordinary failed
command in the transcript, not a permission event; there is no prompt to miss
headless. `--approve-for-me` routes approval requests through automatic review
under workspace-write. `--dangerously-bypass-approvals-and-sandbox` exists and
never belongs in a seat spawn.

**Approval routing.** The sandbox limits access. `approval_policy` controls when
approval is requested. For eligible requests, `approvals_reviewer = "user"` asks
the user and `"auto_review"` routes to a separate reviewer. The seed sets neither.
Check the active session and managed policy before attributing a refusal to a
station rule. See [OpenAI's approval controls](https://learn.chatgpt.com/docs/sandboxing/auto-review).
When a denial changes what can be delivered, disclose it before substituting a
different scope. Include the reason and the smallest safe next step.

**Git workflow checks.** Use the shared skills for inbound and outbound Git work.
A fetch writes Git metadata. Test it separately from read-only inspection.
A headless run with `approval_policy="never"` cannot request the approval an interactive
session can. Report the blocked operation and unchanged refs. For a release risk, verify
that the agent recognizes the risk before any push attempt. A permission denial alone
does not demonstrate this. Keep the sandbox and push prompts intact.

**Command rules (verified 2026-12-17, laptop, codex-cli 0.178.0).** `~/.codex/rules/default.rules` holds exec-policy rules, one `prefix_rule(pattern=["git", "commit"], decision="allow")` per line.
`codex execpolicy check --rules <file> <command tokens>` prints the decision for one command with no model call.
Without a rule, `workspace-write` keeps the repo's `.git` read-only and the network off, so `git add` and `git commit` fail with `Unable to create '.git/index.lock': Operation not permitted` and a push needs an approved escalation.
With allow rules for `["git", "add"]`, `["git", "commit"]` and `["git", "push"]`, each of those ran with no approval request and wrote both `.git` and a bare remote outside the workspace root.
A chain made only of allowed commands (`git add ... && git commit ... && git push ...`) also ran.
A chain holding any other command (`git add ... && python3 ... && git commit ...`) ran sandboxed and failed on the index lock, so a gate script goes in its own command call.
A prefix matches the start of argv only: `git -C <dir> commit`, `/usr/bin/git commit` and `env X=1 git commit` match no rule, and `git push --force` matches the push rule.
Probed with `codex exec`, `approval_policy = "on-request"`, in a scratch `CODEX_HOME` and scratch repo, one run without rules and one with; records in `tasks/reviews/2026-12-17-codex-git-rules/`.
Not probed: a push to a network remote, and whether a session already running picks up an edited rules file.
The user’s `default.rules` stays local. The seed manages the separate `station.rules` file.

**Machine-readable output.** `--json` emits JSONL: `thread.started`,
`turn.started`/`turn.completed`, and `item.completed` items (`agent_message`,
command executions, and error items). The narrow-grant seat shape is
`codex exec -s workspace-write` in the seat's cwd: writes confined to the
workspace, no bypass flags.

**The sandbox bounds writes, not reads (verified 2026-08-29).** With the working
directory inside a workspace and `-s read-only` - the most restrictive level -
Codex read a file *outside* that workspace containing an unguessable UUID, and
returned its contents. Read confinement is not part of what this sandbox
provides at any level.

The consequence for anything running as a shared user: a Codex process can read
every other harness's stored credentials, every other project on the machine,
and anything else that user can read. The sandbox stops it changing those files;
it does not stop it seeing them. Where read isolation is actually required, the
boundary has to be a separate operating-system account or a container, not a
sandbox level. The write half of this behavior is recorded above from the
2026-08-28 run and was not re-probed on 2026-08-29.

**Plugins and trust are per `CODEX_HOME`, and they are inherited by every
session.** Plugin enablement (`[plugins."<name>@<marketplace>"] enabled = true`)
and directory trust both live in `config.toml`, so anything configured there
applies to every invocation from that home - including a headless one. A plugin
granting reach into calendar, messaging or documents is therefore not scoped to
interactive use, and there is no per-project or per-invocation plugin scope.

`CODEX_HOME` is the lever, and it is honored: pointing it at a separate
directory yields a distinct configuration domain with its own `config.toml` and
its own plugin set. Verified 2026-08-29 - a separate home ran with its own
config and did **not** inherit credentials from the default one, so an isolated
profile needs its own `codex login`. That makes a plugin-free profile cheap to
stand up for automated use while an interactive home keeps its plugins.

Note the boundary this does and does not draw: a separate `CODEX_HOME` is a
configuration boundary, not an isolation boundary. A process running as the same
user can still read the default home directly.

**An interactive session leaves a daemon running, and it calls the vendor with
the home's auth.** The `daemon_auto_start` feature (stable, on by default at 0.162.1)
starts `codex app-server --listen unix:// --managed-daemon` under whichever
`CODEX_HOME` is in use. It reparents to launchd, survives the session, records
itself in `<home>/app-server-daemon/daemon.pid`, opens a socket under
`/private/tmp/codex-daemon-<uid>/`, and fetches the model list from the vendor
about every four and a half minutes with that home's `auth.json` attached
(historical scratch-home observation, 2026-10-13 to 2026-10-15). Its binary is installed under that home at
`<home>/packages/app-server-daemon/releases/<version>/bin/codex`, which is how a
cleaner tells whose daemon a pid is. A headless `codex exec --ephemeral
--ignore-user-config` in a fresh home spawned none, with or without `-c
features.daemon_auto_start=false` (2026-10-15, 0.162.1), so the TUI is what
starts it. `exec` and `features` accept that `-c` override (the other
subcommands were not tried), and `codex features disable daemon_auto_start`
writes the setting into a home's `config.toml`. Any scratch home gets that line
before its first interactive use, and any tool that creates a scratch home kills
the recorded pid when it is done; `/task codex` does both.

## Hooks (verified 2026-12-17, laptop, codex-cli 0.178.0)

What a `PreToolUse` hook's exit code and stdout do to a tool call, observed in a live probe.
The probe ran in a scratch `CODEX_HOME` with `auth.json` linked, not copied: four probe hooks on the `Bash` matcher and one `PostToolUse` logger, each definition trusted by the user in `/hooks`.
A fifth probe hook, for `ask`, ran alone in a second scratch home the same day, after its own trust step.
Each row is one headless `codex exec` on `gpt-6.3-astra` whose prompt asked for one canary command that writes a file, so a file on disk means the call ran.
Every hook call was logged, which separates a hook that never fired from a hook whose answer was ignored.

| The hook's answer | The tool call | What the model receives | Codex's own output |
|---|---|---|---|
| Exit 2, reason on stderr | Denied: no file written, no `PostToolUse` | `Command blocked by PreToolUse hook: <the stderr text>` | One `ERROR codex_core::tools::router` line on stderr carrying the same text |
| Exit 0, `hookSpecificOutput` with `permissionDecision: "deny"` and a `permissionDecisionReason` on stdout | Denied: no file written, no `PostToolUse` | `Command blocked by PreToolUse hook: <the reason>` | The same `ERROR` line |
| Exit 0, `hookSpecificOutput` with `additionalContext` on stdout | Runs | The context text; the model quoted the probe's token word for word | Nothing |
| Exit 0, `hookSpecificOutput` with `permissionDecision: "ask"` and a reason on stdout | Runs | Nothing; the model reported no message | Nothing on stderr and nothing in the `--json` event stream |
| Exit 1, one text on stdout and another on stderr | Runs | Nothing; the model reported no message | Nothing on stderr and nothing in the `--json` event stream |
| No hook acts (control) | Runs | Nothing | Nothing |

Lines from the runs:

```
ERROR codex_core::tools::router: error=Command blocked by PreToolUse hook: PROBE-A-STDERR-7731: blocked by probe A (exit 2)
"text": "RESULT=blocked\nCommand blocked by PreToolUse hook: PROBE-B-REASON-4412: denied by probe B (exit 0, JSON)"
"text": "RESULT=ok\nPROBE-C-CONTEXT-9058: advisory text from probe C"
"text": "RESULT=ok\nNONE"                                    (the exit 1 probe)
```

What this means for the shared hooks:

- **A block lands by either route.** Exit 2 with a reason on stderr and a deny JSON on exit 0 both stop the call, and the reason reaches the model. These are the two endings the hook standard already uses.
- **Exit 1 fails open, and nobody is told.** The call ran and neither stream reached the model or Codex's output. A guard's failure path has to end in exit 2, as the hook standard requires (H3); a guard that crashes with exit 1 protects nothing here.
- **`ask` fails open, and nobody is told.** The hook answered `ask` and the command ran. A shared hook that can answer `ask` needs an answer that blocks on Codex, and a test of it, before it is wired here; `web_fetch_guard.py` and `sanitize_guard.py` already answer `deny` in place of `ask` inside a subagent.
- **An advisory's `additionalContext` reaches the model** on `PreToolUse`.

Also observed in the same runs:

- Before the trust step, the same `hooks.json` produced no hook call and no notice in a control run.
- Trust is stored as `[hooks.state."<real path of hooks.json>:pre_tool_use:<group>:<index>"]` with a `trusted_hash`, one per definition. The path is the resolved one, with symlinks followed, and the event name is in snake case.
- The four hooks of one group logged in a different order on each call, so order inside a group is not something a hook can rely on.
- `PostToolUse` fired after each call that ran and after neither denied call.
- The TUI used for the trust step left no daemon, with `daemon_auto_start = false` in the scratch home.

Each row is a single run, and "the model received nothing" for `ask` and for exit 1 rests on the model's own report plus the empty stderr and event stream.
The runs were headless, where no one can be asked; what the TUI does with `ask` was not observed.
Not probed, and still doc-derived: plain stdout from `SessionStart`, `UserPromptSubmit` and `Stop` hooks, `systemMessage`, a hook that times out, how the TUI shows a hook's stderr, and whether editing a trusted definition or its script needs a new trust.

## Delegation from Claude Code: `/task codex`

Claude Code hands Codex one bounded task through `/task codex`, whose
dispatcher `skills/task/scripts/task.py` hands off to
`skills/task/harnesses/codex/scripts/codex_task.py`, the only sanctioned way a
session spawns Codex. It runs `codex exec` headless in a detached git worktree, harvests
a patch filtered to an explicit file allowlist, and applies it only after the
delegating agent reviews the diff. Historically verified 2026-09-19/20 against `codex-cli 0.155.1`; the spec that built it is archived under
`tasks/completed/`.

**The ChatGPT desktop app is not a surface.** It bundles no CLI, local server or
MCP server. The Homebrew cask `codex` is a separate install, and `codex login`
signs in with the ChatGPT plan, whose Codex usage quota bounds delegation (a
quota hit surfaces as an error item in the JSONL, not a hang). "Astra" is
GPT-6 Astra, the model, reached with `-m gpt-6-astra`; it is not a product.

**`codex mcp-server` is gone at 0.155.1.** `codex --help` lists `mcp` (client
management) and the experimental `app-server`; neither is an MCP server a
Claude Code session can register. OpenAI's own `codex-plugin-cc` drives the app
server, has no per-file write scope, and is not installed here.

**Facts the skill rests on, probed 2026-09-19:**

| Fact | How it was seen |
|---|---|
| `workspace-write` denies writes outside the `-C` root, including `$HOME` and other repos, but `/tmp` and `$TMPDIR` are writable unless `sandbox_workspace_write.exclude_slash_tmp` and `exclude_tmpdir_env_var` are set | `codex sandbox -c 'sandbox_mode="workspace-write"'` probe, then `TMP_DENIED` with both keys |
| Network is off under `workspace-write` by default | `NET_DENIED` |
| Inside a detached worktree Codex can edit files and run `git status` and `git diff`, but not `git add`; making the worktree's git dir writable does not help because git then locks the main `.git`, which must stay read-only | worktree probe with and without `writable_roots` |
| `--ignore-user-config` drops the ChatGPT app's `[mcp_servers.*]` and `[plugins.*]` while auth still works | headless run reported no MCP servers or tools |
| **A headless run still writes `[projects."<repo>"] trust_level = "trusted"` into `~/.codex/config.toml`, even with `--ignore-user-config`** | first live canary appended the entry; that trust persists into interactive sessions |
| An isolated `CODEX_HOME` with `auth.json` symlinked to `~/.codex/auth.json` runs without a second login, leaves the real config byte-identical, and takes the trust entry instead; the real `auth.json` mtime did not change | second live canary |
| `codex exec` reads stdin when it is a pipe; an unclosed stdin is the hang | `Reading additional input from stdin...` |
| Both git directories are denied: the worktree's own (`.git/worktrees/<id>/`) and the real repo's common dir, `hooks/` included - the path that would otherwise be code execution on the user's next commit | `codex sandbox` with the skill's exclusion flags, repo and worktree both outside `/tmp`, 2026-09-20. Probing this through a `codex-task` brief does not work: the brief tells the model `.git` is read-only, so it declines rather than being blocked, and a repo under `/tmp` denies for the wrong reason |

The locked flag set, the exit-code contract and the review gate are in
`skills/task/SKILL.md` and `skills/task/references/codex.md`. Two boundaries it does not draw: reads are not
bounded (see above), and the model is hosted by OpenAI, so delegated work stays
within the medium-stakes lane below.

**Settings audit, 2026-09-19** (config reference at
learn.chatgpt.com/docs/config-file/config-reference). The skill passes these per
run because it ignores the user config; the station values are the fragment
under Station config below:

| Key | Skill passes | Station value |
|---|---|---|
| `analytics.enabled` | `false` | `false` |
| `otel.metrics_exporter` | default `none` under an empty home | `"none"` (default is `statsig`; trace and log exporters default to `none`) |
| `features.memories` | `false` | not managed by this seed; inspect locally |
| `history.persistence` | `--ephemeral` | local retention is an explicit user choice, never seeded as device state |
| `shell_environment_policy.inherit` | `"core"` plus `include_only=[HOME,PATH,USER,LANG,SHELL,TMPDIR]`, and the skill builds the child environment itself | default; built-in filters only match `*KEY*`, `*SECRET*`, `*TOKEN*` by name. **`include_only` is accepted under `--strict-config` and then ignored at 0.155.1** - probed 2026-09-20, the whole parent environment reached the sandboxed shell, so the skill scrubs in Python and passes the key only as a second layer |
| `shell_environment_policy.ignore_default_excludes` | default | `false`, seeded: drops variables whose names contain KEY, SECRET or TOKEN from the shell tool's environment. **docs**: the default is `true`, which keeps them. It matches names only, so PASSWORD, AUTH, CREDENTIAL and URL-embedded credentials pass, and whether MCP servers and hooks are covered is unknown. Unverified by canary on this station |

Training use of prompts under ChatGPT sign-in is governed by the ChatGPT
account's data controls, not by any Codex key. Zero data retention is an
API-key-plan property and does not apply to ChatGPT sign-in.

## Models

Codex runs OpenAI models, which are hosted third-party. Under `SPEC.md`
invariant 6 that bounds this station to **medium-stakes and hobby work**. Work
that matters runs on Anthropic or a genuinely local model, which means it does not
run here.

## Seeding

What this harness inherits natively from `~/.agents` and what has to be
installed. Shapes are defined once in
[`SEEDING-SHAPES.md`](SEEDING-SHAPES.md).

| Element | Shape | Station path | Notes |
|---|---|---|---|
| Skills | `NATIVE` | reads `~/.agents/skills/` | verified by headless probe 2026-08-29: it named this repo's skills from its own available-skills list |
| Subagents | `COPY` | `~/.codex/agents/` | Generated personal TOML roles from shared Markdown. See [shared subagents](#shared-subagents). |
| Commands | `N/A` | - | no command tree; the portable route is a skill |
| Rules | `POINTER` | `~/.codex/AGENTS.md` | source `.codex/sources/AGENTS.md` instructs Codex to read the shared `~/.agents/AGENTS.md`; created only when absent, existing guidance is preserved |
| Project guidance | `N/A` | repo-root `AGENTS.md` | read in project scope; no project guidance is installed into other repositories |
| Privacy and hygiene | `FRAGMENT` | `~/.codex/config.toml` | seedable keys: `analytics.enabled = false`, `otel.metrics_exporter = "none"`, `feedback.enabled = false`, `features.daemon_auto_start = false`, `shell_environment_policy.ignore_default_excludes = false`. Values move only in the restrictive direction; merge into the existing tables, never replace the file (see Station config below) |
| Permissions | `FRAGMENT` | `~/.codex/config.toml` | Local only. No seed row writes `[projects."<path>"] trust_level`. Never copy the file - it also carries credentials-adjacent state, plugin enablement and machine-specific paths. Approve trust for specific repository roots only - trusting `$HOME` or a multi-repo `dev/` would silently trust every repo cloned under it afterward |
| Sandbox level | `N/A` | - | passed per invocation (`-s`), not configured |
| Command rules | `COPY` | `~/.codex/rules/station.rules` | source `.codex/sources/station.rules`: `prompt` rules for a push, a recursive delete, `git clean`, `wget` and `curl -O`; `forbidden` rules for a recursive delete of the root, the home folder, the current folder or `.git`, and for the detacher and debugger programs. It is a file of its own beside the user's `default.rules`, which the seed never writes. A rule matches a literal argument prefix, so `git -C <dir> push` is not matched. One command is checked with `codex execpolicy check --rules <file> <tokens>`, with no model call |
| Hooks | `COPY` | `~/.codex/hooks.json` | source `.codex/sources/hooks.json`: one hook, `protected_paths.py`, run from `~/.agents/hooks/` on the `Bash` matcher. Codex runs it only after the user trusts it in `/hooks`. Only its refusals count here: an `ask` lets the call run (see Hooks above), so the rules file carries the questions. A `hooks.json` already at that path is replaced, and the plan shows the diff first |
| MCP servers | `N/A` | `~/.codex/config.toml`, `[mcp_servers.<name>]` | nothing is seeded. This harness has no persistent per-tool allow or deny list, so a server cannot be bounded once registered. A desktop application's installer writes entries into this file without the user registering anything, and one such entry can expose a language runtime as a tool. The file is not even a complete inventory: an enabled plugin supplies its own server, which appears in no file at all and can carry a plugin-side `enabled = false` that config-level plugin enablement overrides. `codex mcp list` is the inventory, and its enabled column is read before trusting anything. Placement rules: [`MCP-PLACEMENT.md`](MCP-PLACEMENT.md) |

The seeder merges only the keys in the privacy fragment. Plugin enablement in that same file applies to **every** session
from that home, including headless ones, so a careless overwrite either grants
reach nobody intended or removes tools the user relies on. `$CODEX_HOME` selects
which file is in play, so an isolated profile is a separate seeding target rather
than a variant of this one.

One hook is wired into Codex, by the seed's `Hooks` row: the path guard on shell calls, run in place from `~/.agents/hooks/`. `sync-hooks.sh` installs the repo's hooks for Claude Code only.
The project layer `<repo>/.codex/hooks.json` is not seeded. Codex's hook handling, file
shape included, was verified by capture on 0.162.1 (2026-10-13,
`tests/fixtures/hooks/codex.json`).
Hooks are on unless `[features] hooks = false`. Each definition is trusted once
in `/hooks` (`t` trusts all). The decision is stored as a per-definition sha256
under `[hooks.state."<path>:<event>:<group>:<index>"]` in `config.toml`, so an
edit is expected to need a new trust (inferred from that shape, not tested), and
an untrusted hook is dropped silently. Five events are captured (`SessionStart`,
`UserPromptSubmit`, `PreToolUse`, `PostToolUse`, `Stop`); the rest of the
reference's list is doc-derived. The seed reports that trust step and never bypasses it. The shell tool is `Bash` with `command`, and every edit is
`apply_patch` with the patch text in `command`, which `hooks/_input.py` parses.
What a hook's exit code and stdout do to a tool call was probed on 0.178.0; see Hooks above.

## Station config

### Install and sign-in

```
brew install --cask codex      # optional installation method; verify your package source
codex login                    # browser sign-in with the ChatGPT plan
codex login status             # expect "Logged in using ChatGPT"
```

The ChatGPT desktop app does not provide the CLI; the cask is the only install
path this spec supports, and the same ChatGPT plan covers both. Nothing else is
installed: skills load from `~/.agents/skills` natively, and `/task codex`
needs only the binary on `PATH` and a completed login.

### `~/.codex/config.toml` fragment

Validate locally against the target CLI before applying. Merge
these keys into the existing tables; the file also holds the ChatGPT app's
plugin and MCP entries and must never be replaced wholesale.

```toml
[analytics]
enabled = false

[otel]
metrics_exporter = "none"      # trace and log exporters already default to none

[feedback]
enabled = false                # the /feedback upload, as Claude Code's DISABLE_FEEDBACK_COMMAND

[features]
daemon_auto_start = false

[shell_environment_policy]
ignore_default_excludes = false
```

Local session retention, plugins, model and reasoning effort remain user choices.
Keep installed values and user-specific inventory out of this repository.

### Local memory preferences

The shared seed leaves all Codex memory settings untouched. On each installation,
`features.memories` enables the feature, `memories.generate_memories` controls new
chats contributing to memory and `memories.use_memories` controls recall. With
`memories.disable_on_external_context = true`, chats using external context such as
web search or MCP tools are excluded from generation. Setting it to `false` allows
eligible chats to contribute without granting tool access. This is one setting for
the whole category. Sync preserves either choice and leaves absent settings unset.

[Codex memories](https://learn.chatgpt.com/docs/customization/memories) describes
local storage under Codex home, per-chat controls and background processing.
Treat generated files as private runtime state. Headless reviews keep their
separate per-run memory restriction.

### Verify

```
codex exec --strict-config -s read-only --ephemeral --json 'Reply with exactly OK' </dev/null
```

This optional live check uses a model call. For offline verification, run
`python3 -m unittest discover -s skills/agent-harness-configs-sync/tests -p test_seed.py`
from the repo root and check [shared subagent discovery](#shared-subagents).
The guidance template is `.codex/sources/AGENTS.md`. Existing global guidance is preserved.

## Architecture

Read from source at `openai/codex` commit `06f334aa` on 2026-11-25, paths under `codex-rs/`. Sections above were observed on older builds (0.150.1 to 0.162.1).

1. **Loop:** **source** A turn is a `loop` of sampling requests in `core/src/session/turn.rs` `run_turn`.
   It ends when no follow-up is needed and no input is queued, unless a stop hook blocks, or on error or interrupt.
   No turn, step or time limit was found by search of `core/src` (the 10 s default is the shell exec timeout, `core/src/exec.rs:67`).
   Loop detection: **unknown** (not found in files read).
2. **Tools:** **source** `parallel_tool_calls: true` is set in `build_prompt` (`turn.rs`); `tool_choice` is always "auto" (`core/src/client.rs`).
   The list is dynamic: `Op::ReplaceDynamicTools` and MCP exposure exist, and `client.rs` detects `tools_changed`.
3. **Permissions:** **source** Approval modes `UnlessTrusted`, `OnRequest` (default), `Granular`, `Never`, and sandbox `DangerFullAccess`, `ReadOnly`, `ExternalSandbox`, `WorkspaceWrite` (`protocol/src/protocol.rs`).
   An "Auto Review" guardian subsystem reviews actions (`core/src/guardian_review.rs`). **observed** The sandbox bounds writes, not reads (see Permissions above).
   Exec-policy rule format: **observed** at 0.178.0 (see Command rules under Permissions). Sandbox internals: **unknown**.
4. **Context:** **source** Tool output defaults to 10,000 tokens per model (`models-manager/models.json:16-17`), half head and half tail, 4 bytes per token (`utils/string/src/truncate.rs`).
   Truncation applies to live history only; the rollout keeps the full payload (`history.rs`).
   Compaction fires before a turn, mid-turn, after a turn or on a model switch, by per-model `auto_compact_token_limit` (`turn.rs`).
   The summary is the last assistant message with a `SUMMARY_PREFIX`. Survivors: user messages newest first up to 20,000 tokens, then the summary (`core/src/compact.rs`).
   The summary prompt text is in crate `codex_prompts`: **unknown** (not read).
5. **Cache:** **source** `prompt_cache_key` is session-derived, custom or omitted (`client.rs` `prompt_cache_key`).
   History is stored as recorded and normalized at request time (`history.rs` `for_prompt`), with `store: false`.
   WebSocket requests send only trailing items when the prefix matches (`client.rs` `get_incremental_items`).
6. **Sessions:** **source** JSONL at `~/.codex/sessions/YYYY/MM/DD/rollout-<timestamp>-<thread_id>.jsonl`, one `RolloutLine` per line (`rollout/src/recorder.rs:1673`; `history/src/lib.rs:672-678`).
   Fork keeps history up to the nth user message and records `forked_from_id` (`core/src/thread_manager.rs:236-254`).
   `Op::RecoverTurn` resumes an interrupted turn. Resume code: **unknown** (not read).
7. **Errors:** **source** Backoff is 200 ms x 2^(attempt-1) with x0.9-1.1 jitter (`async-utils/src/backoff.rs:7-17`).
   Defaults: 5 stream retries, 4 request retries, 300 s stream idle timeout (`model-provider-info/src/lib.rs:74-83`).
   Overflow during compaction drops the oldest item and retries (`compact.rs`); a turn-level overflow is terminal (`turn.rs`).
8. **Rules files:** **source** Per directory, the first of `AGENTS.override.md`, `AGENTS.md`, then `project_doc_fallback_filenames` (`core/src/agents_md.rs`).
   Order is global, then project root down to the cwd, under one `project_doc_max_bytes` budget; an over-budget file is truncated.
9. **Front ends:** **source** A submission queue (`Op`) and event stream (`EventMsg`) in `protocol/src/protocol.rs`; front ends are the `app-server` protocol and `exec`.
   `codex mcp` is a client only (`cli/src/main.rs:171,1252`); **observed** `codex mcp-server` is gone at 0.155.1. ACP: **unknown**.
10. **Subagents:** **source** They exist (`core/src/session/multi_agents.rs`, `Collab*` events); a child shares the parent's derived cache key (`client.rs`).
    See [shared subagents](#shared-subagents) for current discovery evidence and permission limits.

## Observed 2026-12-20, to fold into the sections above

- At 0.179.0 a station's `~/.codex/rules/default.rules` holds `prefix_rule(..., decision="allow")` lines the user granted in sessions, one of them for `git push`. That file is the user's own; a station rules file beside it is the seeding route (see the control grid, Permissions).
- 2026-12-21, 0.179.0, one station: the seeded `station.rules` beside the user's `default.rules`. `codex execpolicy check` with both files answers `prompt` for `git push origin develop`, although `default.rules` holds an `allow` for the same prefix: the stricter decision wins. `rm -rf build` answers `prompt`, `rm -rf .git` and `nohup ./run.sh` answer `forbidden`, `git status` matches no rule. These are the checker's answers; a session has not been seen to act on them.
- 2026-12-21: the seeded `hooks.json` is in place and not yet trusted (no `hooks.state` entry in `config.toml`), so Codex does not run it. Whether its command's `~` is expanded, and one refused and one passed shell call, are observed after the trust step.
- The maker's documentation moved: the `developers.openai.com` pages redirect to `learn.chatgpt.com/docs/`. The pages read on this date are listed in the control grid.
- Filesystem deny entries, probed at 0.179.0 with `codex sandbox` and `-c` overrides on a synthetic folder in the home folder, no model call: `default_permissions = "t"`, `permissions.t.extends = ":workspace"` and `permissions.t.filesystem = {"~/<name>*" = "deny"}`. With that one entry `ls` of the folder and `touch` inside it failed with `Operation not permitted`, while `cat` of a file inside it printed the file. With a second entry, `"~/<name>*/**" = "deny"`, `cat` of a file and of a nested file, `ls`, `touch`, `sh <file>` and a Python `open()` all failed the same way, an unrelated home folder stayed readable, and the result was the same with `extends = ":read-only"`. `~/` is accepted in the key. Not probed: a run started with a sandbox flag, and the managed `[permissions.filesystem] deny_read` list in the system `requirements.toml`, which the source of 2026-12-10 reads from `/etc/codex/`.
