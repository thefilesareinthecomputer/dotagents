# Control grid - one intention, each harness's native mechanism

Each row is something this station wants to hold on every harness.
Each cell says how that harness expresses it natively, and whether this repo seeds it.
Use it before writing a setting, a permission rule or a hook for a harness: find the row, use the native mechanism in the cell, and reach for a hook or an outside sandbox only where the cell says the harness has nothing.

## How to read a cell

- **seeded**: a row in that harness's `.<harness>/seed.json` writes it; `seed.py plan --harness <name>` shows the station's state.
- **doc**: taken from the vendor's documentation and not yet observed on a station. Confirm it on the installed version before relying on it, then record the observation in that harness's spec.
- **lead**: seen only in a search summary; unverified.
- **none**: the harness has no native mechanism; the cell names what bounds it instead.
- **unknown**: not found.

The order of preference for any control is the access-control standard's ([`lib/standards/access-control.md`](../../lib/standards/access-control.md), A2): a native setting first, a hook for what settings cannot express, and an OS-level sandbox as the boundary.

## Shared assets

| Intention | Claude Code | Codex CLI | Copilot CLI | Antigravity CLI | Cursor | Pi | opencode |
|---|---|---|---|---|---|---|---|
| Skills from `~/.agents/skills/` | symlinks planted by `sync-skills.sh` (seeded) | native | native | pointer in `~/.gemini/config/skills.json` (seeded) | native | native | native |
| Shared rules (`AGENTS.md`) | one-line `CLAUDE.md` pointer (seeded) | `~/.codex/AGENTS.md` pointer (seeded) | `copilot-instructions.md` pointer (seeded) | `~/.gemini/config/AGENTS.md` pointer (seeded) | listed as a reader on the AGENTS.md site (doc) | unknown | listed as a reader on the AGENTS.md site (doc) |
| Subagent definitions | `agents/*.md` symlinked (seeded) | TOML in `~/.codex/agents/`; not seeded (doc) | `*.agent.md`; not seeded (doc) | own frontmatter; not seeded (doc) | reads Claude-format agents per project (per its spec) | none: no subagents | `agent/*.md`; not seeded (doc) |

## Privacy and background activity

| Intention | Claude Code | Codex CLI | Copilot CLI | Antigravity CLI | Cursor | Pi | opencode |
|---|---|---|---|---|---|---|---|
| Telemetry and feedback off | `env` variables in `settings.json` (seeded) | `analytics.enabled`, `feedback.enabled`, `otel.*` in `config.toml` (seeded) | unknown; none found at the version in its spec | account-level choice, not a settings key (doc) | privacy mode, an account setting | `PI_TELEMETRY` in the shell profile and `enableAnalytics` in settings (seeded) | unknown |
| Auto-update off | `DISABLE_AUTOUPDATER` in `env` (seeded) | `check_for_update_on_startup` (doc, not seeded) | `autoUpdate` (seeded) | unknown | unknown | `PI_OFFLINE` in the shell profile (seeded) | `update: "disable"` (doc, not seeded) |
| Remote control, daemons, session export off | `disableRemoteControl` (seeded) | `features.daemon_auto_start = false` (seeded) | per-session flag `--no-remote-export`; settings keys are a lead | never start `agy remote-control`; no key found | never run `cursor-agent worker` | none exists | never run `serve`, `web` or `acp`; `share` disabled |
| Cross-session memory scoped | `autoMemoryEnabled` (doc, not seeded) | `memories.disable_on_external_context` (seeded) | `memory: false` (seeded) | unknown | unknown | none exists | unknown |
| Commit attribution | `attribution` (seeded) | unknown | `includeCoAuthoredBy: false` (seeded) | unknown | unknown | unknown | unknown |

## Permissions

| Intention | Claude Code | Codex CLI | Copilot CLI | Antigravity CLI | Cursor | Pi | opencode |
|---|---|---|---|---|---|---|---|
| Deny reading secret files | `permissions.deny` rules (seeded), plus the `protected_paths.py` hook for shell arguments | per-path `deny` in a `permissions.<name>.filesystem` profile (doc, not seeded) | sandbox denied paths (lead) | `permissions.deny` rules (seeded from doc, unprobed) | `permissions.deny` in the CLI config (lead) | none: outside sandbox only | permission rule with a deny effect (doc, not seeded) |
| Ask before a push or a destructive delete | `permissions.ask` rules (seeded), `guard-rm.sh` hook | approval policy only; no per-command ask (doc) | hook `ask` decision supported (doc); no persistent rule seeded | `permissions.ask` rules (seeded from doc, unprobed) | allow and deny only (lead) | none | permission rule with an ask effect (doc, not seeded) |
| Restrict MCP servers | `deniedMcpServers` (seeded); `allowedMcpServers` (doc) | per-server tool lists (doc); nothing seeded | lead | unknown | permission token per server tool (lead) | none exists | unknown |
| Forbid the bypass-all mode | `permissions.disableBypassPermissionsMode` (doc, not seeded) | unknown | unknown | unknown | unknown | none: there is no permission system | unknown |
| Precedence when rules overlap | deny, then ask, then allow | sandbox and approval policy, not rule lists | unknown | deny, then ask, then allow (doc) | unknown | - | last matching rule wins (doc) |

## Guard hooks

| Intention | Claude Code | Codex CLI | Copilot CLI | Antigravity CLI | Cursor | Pi | opencode |
|---|---|---|---|---|---|---|---|
| Runs an external command before a tool call | yes; wired by `sync-hooks.sh` from `hooks/manifest.json` (seeded) | yes, `~/.codex/hooks.json` (doc); not wired | yes, `~/.copilot/hooks/` (doc); not wired | yes, `~/.gemini/config/hooks.json` (doc); not wired | yes, `~/.cursor/hooks.json` (lead); not wired | no: in-process TypeScript extension | no: in-process TypeScript plugin |
| Payload a shared guard can read as is | reference shape: `tool_name`, `tool_input` on stdin | same shape (doc) | same shape when the hook is registered under PascalCase event names (doc) | different: camelCase `toolCall`; needs an adapter (doc) | same shape (lead) | needs a shim that calls the guard | needs a shim that calls the guard |
| Refusal that works | exit 2 and a reason on stderr | exit 2 (doc) | exit 2 (doc) | `decision` in stdout JSON (doc) | exit 2 (lead) | `{block: true}` from the extension (lead) | throw in `tool.execute.before` (lead) |
| A guard can ask the user | yes | no (doc) | yes (doc) | yes (doc) | not enforced on preToolUse (lead) | unknown | unknown |
| When the guard crashes or times out | the call is refused: `sync-hooks.sh` writes `onFailure: block` on every PreToolUse handler (seeded) | the call proceeds (doc) | a crash denies, a timeout proceeds (doc) | the call proceeds (doc) | proceeds unless `failClosed` (lead) | unknown | unknown |
| Trust step before a hook runs | workspace trust only | each hook's hash must be trusted; a changed hook is skipped until reviewed (doc) | none documented | none documented for the CLI | none (lead) | - | - |

## Sandbox

| Intention | Claude Code | Codex CLI | Copilot CLI | Antigravity CLI | Cursor | Pi | opencode |
|---|---|---|---|---|---|---|---|
| Built-in OS sandbox | yes, off by default; the seed leaves it off | yes, on by default | yes, off by default (doc) | yes, off by default in the CLI (doc) | lead | none | none; the vendor advises a container or VM (doc) |
| What it covers | shell tools and subagents; not file tools, hooks or local MCP servers (doc) | spawned commands and file operations (doc) | most commands, local MCP and language servers (doc) | shell commands (doc) | unknown | - | - |
| Reads confined | no by default (doc) | no by default; per-path deny available (doc) | outside the working tree, unless granted (doc) | yes: only mounted paths are visible (doc) | unknown | - | - |
| Network | domain allowlist through a local proxy (doc) | off or on, or a domain allowlist through a proxy (doc) | outbound open by default (doc) | off unless a domain is allowed (doc) | unknown | - | - |
| Bound from outside when there is none | - | - | - | - | per-run `sandbox-exec` profile for delegated runs (per its spec) | outside sandbox required (per its spec) | outside sandbox required (per its spec) |

For a harness with no sandbox, and for confining a whole harness process including its file tools, hooks and MCP servers, the documented patterns are a process wrapper built on Seatbelt and bubblewrap, a dev container with a default-deny firewall, a custom container, a micro-VM, or a separate OS user.

## Other harnesses with a spec here

goose seeds one telemetry key and reads the shared skills natively; its hooks follow the shared payload shape with an `event` key in place of `hook_event_name` (doc).
Gemini CLI, Kimi Code CLI and deepagents have specs in this folder and no seeds; they are not in the grid.

## Keeping this current

A cell changes when a seed row changes or when a doc cell is observed on a station.
The station specs in this folder hold the evidence for each observation; this grid holds only the current answer.
