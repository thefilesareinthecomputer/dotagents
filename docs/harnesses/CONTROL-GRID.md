# Control grid - one intention, each harness's native mechanism

Each row is something this station wants to hold on every harness.
Each cell says how that harness expresses it natively, and whether this repo seeds it.
Use it before writing a setting, a permission rule or a hook for a harness: find the row, use the native mechanism in the cell, and reach for a hook or an outside sandbox only where the cell says the harness has nothing.

## How to read a cell

- **seeded**: a row in that harness's `.<harness>/seed.json` writes it; `seed.py plan --harness <name>` shows the station's state.
- **observed**: seen on a station on 2026-12-20, by reading the harness's own config folder. No harness was asked to run a model for this.
- **doc**: quoted from the maker's own documentation, fetched 2026-12-20, and not yet observed on a station. Confirm it on the installed version before relying on it, then record the observation in that harness's spec.
- **lead**: seen only in a search summary or a third-party page; unverified.
- **none**: the harness has no native mechanism; the cell names what bounds it instead.
- **unknown**: not found.

The order of preference for any control is the access-control standard's ([`lib/standards/access-control.md`](../../lib/standards/access-control.md), A2): a native setting first, a hook for what settings cannot express, and an OS-level sandbox as the boundary.

Versions read on 2026-12-20: Codex CLI 0.179.0, Copilot CLI 1.0.128, pi 1.7.0, and the `cursor-agent` build of 2026-12-02.
Antigravity's version was not read: running it can update it.

**The Cursor column is kept for reference only, and describes two tools.**
Cursor is not in current use on this station as of 2026-12-20. Whether it is dropped is undecided, and no seeding work is planned for it in the meantime.
Cursor's command-line documentation now redirects to the documentation of Grok Build, whose 2.0 release merged its terminal tool with Cursor's agent harness (doc).
`cursor-agent update --channel grok` moves an install to the merged tool and `--channel cursor` moves it back (doc).
A station can stay on the older `cursor-agent`, and one observed here has.
A cell marked **successor** is documented for the merged tool and is not confirmed for the older one.

## Shared assets

| Intention | Claude Code | Codex CLI | Copilot CLI | Antigravity CLI | Cursor | Pi | opencode |
|---|---|---|---|---|---|---|---|
| Skills from `~/.agents/skills/` | symlinks planted by `sync-skills.sh` (seeded) | native: reads `~/.agents/skills` and a repository's `.agents/skills` (doc; observed, per its spec); no path under `~/.codex` is listed | native: `~/.agents/skills` and `~/.copilot/skills`; in a repository `.github/skills`, `.claude/skills`, `.agents/skills` (doc; observed, per its spec) | pointer in `~/.gemini/config/skills.json` (seeded, observed); the docs now list `~/.agents/skills/` as read directly (doc), while its spec records an earlier version that did not, so the pointer stays until that is probed | native: `~/.agents/skills` and `~/.cursor/skills`; `.claude/skills` and `.codex/skills` are read too (doc, successor) | native: `~/.agents/skills/`, and `.agents/skills/` from the working folder upward (doc) | native |
| A skill only the user may invoke | `disable-model-invocation: true` in the skill's frontmatter | not frontmatter: `policy.allow_implicit_invocation: false` in the skill's optional `agents/openai.yaml` (doc) | the current skills page omits it (doc); its spec records `disable-model-invocation` and `user-invocable`; needs a probe | `disable-model-invocation: true` (doc); `disable-slash-command` is the opposite switch: it hides the menu entry and leaves automatic use on | `disable-model-invocation` (doc, successor) | `disable-model-invocation: true` (doc) | unknown |
| Shared rules (`AGENTS.md`) | one-line `CLAUDE.md` pointer (seeded) | `~/.codex/AGENTS.md` pointer (seeded); a direct link is accepted, and one is in place (observed); `AGENTS.override.md` is read first where present; then one file per folder from the repository root to the working folder, under one 32 KiB budget, `project_doc_max_bytes` (doc) | `~/.copilot/copilot-instructions.md` pointer (seeded, observed); in a repository it also reads `AGENTS.md`, `CLAUDE.md`, `GEMINI.md` and `.github/copilot-instructions.md` (doc) | `~/.gemini/config/AGENTS.md` pointer (seeded, observed); global `~/.gemini/config/` and a project's `.agents/` up to the repository root are read (per its spec, from the tool's bundled docs) | `AGENTS.md` and `CLAUDE.md` at a project's root (doc, successor); nothing seeded | reads `AGENTS.override.md`, `AGENTS.md` and `CLAUDE.md` from `~/.pi/agent`, the working folder and its parents (doc); nothing seeded, so the shared file is read only inside this repo | listed as a reader on the AGENTS.md site (lead) |
| Rules scoped to paths | `.claude/rules/*.md` with `paths` frontmatter (seeded) | none: one `AGENTS.md` per folder along the path to the working folder (doc) | `.github/instructions/**/*.instructions.md`, and the same under `~/.copilot/instructions/` (doc) | `rules/*.md` with a trigger mode, glob among them, under `~/.gemini/config/rules/` and `.agents/rules/` (per its spec), and in plugins (doc) | `.cursor/rules/*.mdc`, applied to matching files (doc, successor) | none documented | unknown |
| Subagent definitions | `agents/*.md` symlinked (seeded) | TOML in `~/.codex/agents/` or `.codex/agents/`: `name`, `description`, `developer_instructions`, optional `model`; no tools field; a subagent inherits the parent's sandbox and approvals (doc); not seeded, folder absent (observed) | `*.agent.md` in `~/.copilot/agents/`: `description`, `tools`, `model`, `disable-model-invocation`, `user-invocable`; chosen with `--agent` (doc); not seeded, folder absent (observed) | `~/.gemini/config/agents/<name>.md` (global) or `.agents/agents/<name>.md` (workspace): `name`, `description`, `subagent`, `mainAgent`, `model`, `tools`, `commandExecutionPolicy`, `skills` (doc and observed on `agy 1.6.5`); seeded from `agents/*.md` via `sync_antigravity_agents.py` | markdown with frontmatter in `.cursor/agents/` or `.claude/agents/`: `model`, `readonly`; no tools field (doc, successor); `~/.cursor/agents/` is empty (observed) | none: the maker says it leaves subagents out (doc) | `agent/*.md`; not seeded (lead) |

## Privacy and background activity

| Intention | Claude Code | Codex CLI | Copilot CLI | Antigravity CLI | Cursor | Pi | opencode |
|---|---|---|---|---|---|---|---|
| Telemetry and feedback off | `env` variables in `settings.json` (seeded) | `analytics.enabled`, `feedback.enabled`, `otel.*` in `config.toml` (seeded) | per run only: `--disable-client-telemetry`, which is not saved; no settings key is documented (doc) | saved with the account, not a settings key (doc) | privacy mode, an account setting; `privacyCache.privacyMode` mirrors it in the config (observed) | `enableAnalytics`, false by default (doc; seeded, observed); `PI_TELEMETRY` in the shell profile applied up to 1.6 and is gone in 1.7.0 (per its spec) | unknown |
| Auto-update off | `DISABLE_AUTOUPDATER` in `env` (seeded) | `check_for_update_on_startup` (lead, not seeded) | `autoUpdate: false` (seeded, observed) | not documented | unknown; running the tool can update it | `PI_OFFLINE=1` in the shell profile stops its requests at start, the version check among them (seeded; per its spec); `selfUpdateCommand` names what a manual `pi update` runs (observed) | `update: "disable"` (lead, not seeded) |
| Remote control, daemons, session export off | `disableRemoteControl` (seeded) | `features.daemon_auto_start = false` (seeded, observed) | per-session flag `--no-remote-export`; settings keys are a lead | never start `agy remote-control`; no key found | never run `cursor-agent worker` | `cacheWarming: "off"` stops background requests after a run (seeded, observed); `/share` exports a session only when invoked (per its spec) | never run `serve`, `web` or `acp`; `share` disabled |
| Cross-session memory scoped | `autoMemoryEnabled` (lead, not seeded) | off by default (doc); `features.memories = false` (observed) and `memories.disable_on_external_context` (seeded); stored under `~/.codex/memories_v2/`, or an existing `~/.codex/memories/`, which is present from an earlier version (observed) | `memory: false` (seeded, observed); how the feature works is a lead | not documented | unknown for the older tool; `[memory] enabled`, on by default (doc, successor) | none documented | unknown |
| Commit attribution | `attribution` (seeded) | unknown | `includeCoAuthoredBy: false` (seeded, observed) | unknown | `attribution.attributeCommitsToAgent` and `attributePRsToAgent`, both true (observed); not seeded | unknown | unknown |

## Permissions

| Intention | Claude Code | Codex CLI | Copilot CLI | Antigravity CLI | Cursor | Pi | opencode |
|---|---|---|---|---|---|---|---|
| Deny reading secret files | `permissions.deny` rules (seeded), plus the `protected_paths.py` hook for shell arguments | a path or glob set to `"deny"` in a `[permissions.<name>.filesystem]` profile that `default_permissions` selects (doc); observed on 0.179.0 with `codex sandbox`: read, list, write and execute are refused by the OS, for a subprocess too, and a folder glob needs a second `<glob>/**` entry or the files inside stay readable; not seeded; whether a run started with a sandbox flag applies the profile was not probed | no persistent rule; per run `--deny-tool` with `kind(argument)` (doc); with the sandbox on, the processes it covers cannot use a path that was not granted (doc), and `sandbox.userPolicy.filesystem.deniedPaths` in `settings.json` names paths and globs they are denied even inside a granted folder (installed help at 1.0.128; not probed); the list does nothing while `sandbox.enabled` is off, which is the default | `permissions.deny` rules written as `action(target)` in `~/.gemini/antigravity-cli/settings.json` (seeded, observed; not probed); the entries name bare file names for the file tools, shell reads are not covered, and `command(grep)` and `command(rg)` are in the allow list; a file rule takes an absolute or workspace path with no documented wildcard but a bare `*`, and a `command(regex:...)` rule is matched word by word from the start of the command, so neither holds a path that a shell command names as an argument (doc); the terminal sandbox is what hides unmounted paths from commands | `permissions.deny` in `~/.cursor/cli-config.json` (observed: 18 deny entries, not from this repo's seed) | none: outside sandbox only | permission rule with a deny effect (lead, not seeded) |
| Ask before a push or a destructive delete | push: `permissions.ask` rules (seeded); deletes: the `protected_paths.py` hook, which decides by target and caller | `prefix_rule(pattern=[...], decision="prompt")` in `~/.codex/rules/*.rules`; decisions are `allow`, `prompt` and `forbidden` (doc); a rule matches a literal argument prefix, so a push written with git's global options is not matched (per its spec); seeded as `station.rules`, with each decision checked by `codex execpolicy check` and not yet seen in a session; a station's `default.rules` holds only `allow` rules the user granted in sessions, `git push` among them (observed) | a hook can answer `ask` (doc); approvals the user grants are saved per repository in `~/.copilot/permissions-config.json` (doc, observed); no ask rule can be written ahead of time | push only: two `permissions.ask` entries (seeded, observed; not probed); `command(rm -rf)` is denied outright and no other delete form is covered | allow and deny only in the older tool (lead); `ask` exists in the successor (doc) | none | permission rule with an ask effect (lead, not seeded) |
| Restrict MCP servers | `deniedMcpServers` (seeded); `allowedMcpServers` (lead) | per-server tool lists (lead); nothing seeded | per run: `--disable-builtin-mcps` and `--disable-mcp-server NAME` (per its spec) | unknown | permission token per server tool (lead) | none exists | unknown |
| Forbid the bypass-all mode | `permissions.disableBypassPermissionsMode` (lead, not seeded) | `approval_policy` is `on-request`, `never` or a granular table; `sandbox_mode` is `read-only`, `workspace-write` or `danger-full-access` (doc); no switch that forbids the widest ones is documented | unknown | `toolPermission` is `request-review`, `strict`, `always-proceed` or `proceed-in-sandbox` (doc); no forbid switch documented | `approvalMode` key (observed); no forbid switch known | none: there is no permission system | unknown |
| Precedence when rules overlap | deny, then ask, then allow | the most restrictive matching rule wins (doc) | a `--deny-tool` beat a blanket allow (observed on 1.0.81, per its spec) | deny, then ask, then allow (doc) | deny beats allow (doc, successor) | - | last matching rule wins (lead) |

## Guard hooks

Only Claude Code has hooks wired today: no other harness has a hooks file on the station observed.

| Intention | Claude Code | Codex CLI | Copilot CLI | Antigravity CLI | Cursor | Pi | opencode |
|---|---|---|---|---|---|---|---|
| Where a command hook is registered | `settings.json`, written by `sync-hooks.sh` from `hooks/manifest.json` (seeded) | `~/.codex/hooks.json`, a trusted project's `.codex/hooks.json`, or `[hooks]` in `config.toml` (doc) | `~/.copilot/hooks/*.json`, a `hooks` key in `~/.copilot/settings.json`, a repository's `.github/hooks/*.json`, and a repository's `.claude/settings.json` (doc) | `~/.gemini/config/hooks.json` or a workspace's `.agents/hooks.json` (doc) | `~/.cursor/hooks.json` or a project's `.cursor/hooks.json` (doc, successor's window surface); its terminal surface reads `.grok/hooks/` (doc) | no command hooks: an in-process extension in `~/.pi/agent/extensions/` (doc) | no command hooks: an in-process plugin (lead) |
| Payload a shared guard can read as is | reference shape: `tool_name`, `tool_input`, `cwd` on stdin | same envelope: `hook_event_name`, `tool_name`, `tool_input`, `cwd`, `session_id` (observed, per its spec); the shell tool is `Bash`, and every file edit is `apply_patch`, which a guard keyed on `Write` or `Edit` never sees | same envelope when the hook is registered under the PascalCase name `PreToolUse` (doc); its tool names were seen in lowercase (`bash`, `edit`, `create`, `view`) on 1.0.81 (per its spec), which a guard keyed on `Bash` or `Write` never sees | different: camelCase, with the call in a `toolCall` object (doc) | JSON on stdin; field names not confirmed | needs code that calls the guard | needs code that calls the guard |
| Refusal that works | exit 2 and a reason on stderr | exit 2 and a reason on stderr, or `permissionDecision: "deny"` (observed on 0.178.0, per its spec) | exit 2, which denies even over a JSON allow, or `permissionDecision: "deny"` (doc) | exit 0 with `decision: "deny"` in stdout JSON; exit codes do not refuse (doc) | exit 2, or `permission: "deny"` (doc, successor) | `{block: true, reason}` from the extension's `tool_call` handler (doc) | throw in `tool.execute.before` (lead) |
| A guard can ask the user | yes | no: a hook answered `ask` and the call ran with no notice (observed on 0.178.0, per its spec) | yes: `permissionDecision: "ask"` (doc) | yes: `decision: "ask"` (doc) | yes: `permission: "ask"` (doc, successor) | unknown | unknown |
| When the guard crashes or times out | the call is refused: `sync-hooks.sh` writes `onFailure: block` on every PreToolUse handler (seeded) | exit 1 lets the call run with no notice (observed on 0.178.0, per its spec); a timeout was not probed; the default timeout is 600 seconds (doc) | a crash or any other non-zero exit refuses; a timeout, 30 seconds by default, lets the call go on to the normal permission prompt (doc) | failures are logged and ignored; 30-second timeout (doc) | the call proceeds unless the hook sets `failClosed: true` (doc, successor) | unknown | unknown |
| Trust step before a hook runs | workspace trust only | an untrusted hook does not run and nothing says so (observed, per its spec); each new or changed definition needs review with `/hooks` (doc) | repository hooks need workspace admission; none documented for user-level hooks (doc) | none documented for the CLI (doc) | the successor's terminal surface requires `/hooks-trust` (doc) | project extensions load only after project trust (doc) | - |

### Reading across the hook rows

- **A matching envelope is not enough.** A guard also has to know the harness's tool names. Of the guards here, only those that read tool classes through `hooks/_input.py` do, and that file has no class for Copilot or pi.
- **Codex:** a shell guard fits, since the shell tool is `Bash`. Its refusals work by exit 2 or a JSON deny. Its `ask` answers and any exit 1 let the call run, and file edits arrive as `apply_patch`, which the path and content guards do not see. An ask belongs in a `prompt` rule in a `.rules` file.
- **Copilot:** none of the guards recognizes its lowercase tool names, so each would pass every call. Its controls ride each run's flags and its sandbox.
- **Antigravity:** a different contract: another payload shape, a JSON answer on exit 0, and failures ignored. Its `permissions` rules hold path and command refusals without a hook.
- **Cursor:** documented only for the successor tool, and different between its two surfaces.
- **Pi and opencode** take no command hooks.

### Tool names by job

A hook or a permission rule names a tool, and each harness names its tools differently.
`hooks/_input.py` holds these as tool classes for Claude Code, Codex and Antigravity; it has no class for Copilot or pi.

| Job | Claude Code | Codex CLI | Copilot CLI | Antigravity CLI | Pi |
|---|---|---|---|---|---|
| Run a shell command | `Bash` | `Bash` (observed) | `bash` (observed on 1.0.81) | `run_command` (doc) | not recorded |
| Write or edit a file | `Write`, `Edit`, `MultiEdit`, `NotebookEdit` | `apply_patch` for every edit (observed) | `create`, `edit` (observed on 1.0.81) | `write_file`, `edit_file` (doc) | not recorded |
| Read a file | `Read` | none: reads go through the shell (observed) | `view` (observed on 1.0.81) | `read_file` (doc) | not recorded |
| Search files | `Grep`, `Glob` | none: through the shell (observed) | `grep`, `glob` (observed on 1.0.81) | unknown | not recorded |
| Fetch or search the web | `WebFetch`, `WebSearch` | unknown | `web_fetch` (observed on 1.0.81) | `search_web` (doc) | not recorded |
| Start a subagent | `Agent` | unknown | `task` (observed on 1.0.81) | `invoke_subagent` (doc) | none: no subagents |

Copilot's names were read from a live run on 1.0.81 and have not been read again on a later version.
Antigravity's come from the documentation bundled with the tool at 1.5.31.

## Sandbox

| Intention | Claude Code | Codex CLI | Copilot CLI | Antigravity CLI | Cursor | Pi | opencode |
|---|---|---|---|---|---|---|---|
| Built-in OS sandbox | yes, off by default; the seed leaves it off | yes, on by default | yes, turned on with `/sandbox enable`; the default is not stated (doc) | yes; `enableTerminalSandbox` defaults to false on one page while another says the default mode runs terminal commands in the sandbox; the two pages differ (doc) | `sandbox.mode` and `sandbox.networkAccess` keys (observed); in the successor `[sandbox] profile` defaults to off (doc) | none documented | none; the vendor advises a container or VM (lead) |
| What it covers | shell tools and subagents; not file tools, hooks or local MCP servers (lead) | spawned commands; `workspace-write` confines writes to the working root and the temp folders (observed, per its spec) | shell commands, built-in searches, local MCP servers and language servers (doc) | shell commands (lead) | unknown | - | - |
| Reads confined | no by default (lead) | no: a file outside the workspace was read under `read-only` (observed, per its spec); a `deny` entry in a permissions profile confines them for the paths it names (observed on 0.179.0) | yes: a path is unusable unless granted (doc) | yes: only mounted paths are visible (lead) | unknown | - | - |
| Network | domain allowlist through a local proxy (lead) | off by default under `workspace-write` (observed, per its spec); a proxy allowlist is a lead | set by a network policy (doc) | off unless a domain is allowed (lead) | unknown | - | - |
| Bound from outside when there is none | - | a separate OS account or a container where reads must be confined (per its spec) | - | - | per-run `sandbox-exec` profile for delegated runs (per its spec) | outside sandbox required (per its spec) | outside sandbox required (per its spec) |

For a harness with no sandbox, and for confining a whole harness process including its file tools, hooks and MCP servers, the documented patterns are a process wrapper built on Seatbelt and bubblewrap, a dev container with a default-deny firewall, a custom container, a micro-VM, or a separate OS user.

## Other harnesses with a spec here

goose seeds one telemetry key and reads the shared skills natively; its hooks follow the shared payload shape with an `event` key in place of `hook_event_name` (lead).
Gemini CLI, Kimi Code CLI and deepagents have specs in this folder and no seeds; they are not in the grid.
The opencode column was not researched on 2026-12-20, so every cell in it that came from documentation is marked as a lead.

## Sources for the doc cells

All fetched 2026-12-20; the pages show no date of their own.

- Codex CLI: `learn.chatgpt.com/docs/` pages `build-skills`, `agent-configuration/subagents`, `hooks`, `agent-configuration/agents-md`, `customization/memories`, `agent-configuration/rules` and `config-file/config-reference`. The older `developers.openai.com` addresses redirect there.
- Copilot CLI: `docs.github.com/en/copilot/` pages `reference/hooks-reference`, `reference/custom-agents-configuration`, `reference/copilot-cli-reference/cli-config-dir-reference`, `reference/copilot-cli-reference/cli-command-reference`, `how-tos/copilot-cli/use-copilot-cli/allowing-tools`, and the pages on skills, custom instructions and local sandboxing.
- Antigravity CLI: `antigravity.google/docs/` pages `skills`, `hooks`, `permissions`, `settings`, `build-plugins` and `cli/reference`.
- Cursor and its successor: `docs.grok.com/build/` pages `whats-new`, `settings/reference`, and under `agents-window/` the pages `hooks`, `skills`, `subagents` and `help/customization/rules`; and the changelog at `grok.com/product/build/changelog`.
- Pi: the `packages/coding-agent` docs in its source repository: `README.md`, `docs/skills.md`, `docs/settings.md`, `docs/extensions.md` and `docs/configuration.md`.

## Keeping this current

A cell changes when a seed row changes or when a doc cell is observed on a station.
The station specs in this folder hold the evidence for each observation; this grid holds only the current answer.
