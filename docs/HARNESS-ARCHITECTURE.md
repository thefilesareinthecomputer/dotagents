# Harness architecture overview

High-level semantic map of how each agent harness used in this station is
architected - config layout, discovery, sandboxing, permissions, hooks, and
remote-control/telemetry boundaries - and how this repository seeds them from
one shared source tree.

Every claim below is grounded in the dated station specs linked in each section
(**observed** on a station here, **doc-derived** from vendor documentation, or
**ruling** from [`SPEC.md`](SPEC.md)). For version-stamped probe output see
[`docs/harnesses/HARNESS-PROFILES.md`](harnesses/HARNESS-PROFILES.md); for the
seeding verb contract see [`docs/harnesses/SEEDING-SHAPES.md`](harnesses/SEEDING-SHAPES.md);
for general harness internals see [`docs/harnesses/HARNESS-ENGINEERING.md`](harnesses/HARNESS-ENGINEERING.md).
For how each control (telemetry, secrets, approvals, hooks, sandbox) is expressed per harness
see [`docs/harnesses/CONTROL-GRID.md`](harnesses/CONTROL-GRID.md).

## Repository layout contract

This repository separates universal shared resources from harness-specific
bindings:

- **Shared root resources (universal):** `skills/`, `agents/`, `hooks/`,
  `AGENTS.md`, `lib/`, `docs/`, and `kb/`. Harnesses consume these directly or
  adapt them without duplicating shared policy.
- **Per-harness root dot-folders (`./.<harness>/`):** hold configuration only:
  that harness's `seed.json`, a short `README.md`, and a `sources/` subfolder
  for deployable seed templates and bespoke harness assets. Placing templates
  under `sources/` rather than top-level native loader paths (`settings.json`,
  `config.toml`, `hooks.json`, `AGENTS.md`, `CLAUDE.md`, `rules/`, `agents/`)
  prevents a harness from accidentally activating station templates as
  repo-local config when working inside `~/.agents`. A harness gets a folder
  when it has something to seed: [`.claude/`](../.claude/README.md),
  [`.codex/`](../.codex/README.md), [`.copilot/`](../.copilot/README.md),
  [`.antigravity/`](../.antigravity/README.md), [`.cursor/`](../.cursor/README.md),
  [`.goose/`](../.goose/README.md) and [`.pi/`](../.pi/README.md).
  [`.ollama/`](../.ollama/README.md) holds the station model server's gate and
  tunnel scripts the same way.
- **Station specs and cross-harness contracts ([`docs/harnesses/`](harnesses/README.md)):**
  all prose. One `SPEC-<HARNESS>.md` per harness, and the shared contracts
  (`SEEDING-SHAPES.md`, `HARNESS-PROFILES.md`, `HARNESS-ENGINEERING.md`,
  `HARNESS-MODELS-AND-EFFORT.md`, `MCP-PLACEMENT.md`, `AGENT-PROTOCOLS.md`,
  `BACKUPS.md`).
- **One seeding dispatcher:** `seed.py` (under
  `skills/agent-harness-configs-sync/scripts/`) reads each harness's
  `.<harness>/seed.json` and plans and applies its table non-destructively.

## Core harnesses at a glance

| Harness | Config home | Sees `~/.agents/skills/` | Sandboxing & permissions | Hooks / extensibility | Invariant 7 (remote / telemetry) | Source folder |
|---|---|---|---|---|---|---|
| **Claude Code** | `~/.claude/` | No (`LINK` via `sync-skills.sh`) | `settings.json` Deny > Ask > Allow rules + PreToolUse hook guards; Bash sandbox currently off on station (**observed**) | Shell hooks on 4+ events wired by `sync-hooks.sh` from `hooks/manifest.json` (**observed**) | `disableRemoteControl`, telemetry env vars, `claude-mem` telemetry off (**observed**) | [`SPEC-CLAUDE-CODE`](harnesses/SPEC-CLAUDE-CODE.md) |
| **Codex CLI** | `~/.codex/` | Yes, native (**observed**) | Approval policy + OS sandbox (`read-only`, `workspace-write`, `danger-full-access`); **bounds writes, not reads** (**observed**); no per-command allowlist | `~/.codex/hooks.json` in Claude-like shape with per-definition sha256 trust in `config.toml`; PreToolUse `ask` documented unsupported (**doc-derived**, **observed** capture) | Six-key `config.toml` fragment (`daemon_auto_start = false`, `analytics.enabled = false`, `otel.metrics_exporter = "none"`, `feedback.enabled = false`, etc.) (**observed**) | [`SPEC-CODEX`](harnesses/SPEC-CODEX.md) |
| **Antigravity CLI (`agy`)** | `~/.gemini/config/` (customizations), `~/.gemini/antigravity-cli/` (state) | No globally (`POINTER` in `~/.gemini/config/skills.json`, **observed**); yes per project (`.agents/`, **doc-derived**) | `settings.json` Deny > Ask > Allow rules (unprobed) + terminal Seatbelt sandbox on macOS by default (**doc-derived**) | Six events in `hooks.json`; camelCase protojson; user/workspace `PreToolUse` and `Stop` hooks fail open on malformed JSON (**doc-derived**) | `agy remote-control` daemon never started; telemetry opt-out key unverified (**observed**) | [`SPEC-ANTIGRAVITY`](harnesses/SPEC-ANTIGRAVITY.md) |
| **GitHub Copilot** | `~/.copilot/` (shared by CLI + VS Code) | Yes, native; strictest `SKILL.md` parser (**observed**) | Per-session / editor controls; content exclusion is GitHub org/enterprise web UI only (**doc-derived**) | `~/.copilot/hooks/` and `.github/hooks/` (**doc-derived**, not seeded) | Per-session `--no-remote-export`; no persistent telemetry off switch at 1.0.81 (**observed**) | [`SPEC-COPILOT`](harnesses/SPEC-COPILOT.md) |
| **Cursor** | `~/.cursor/` (shared by IDE + `cursor-agent` CLI) | Yes, native (**observed**) | CLI `~/.cursor/cli-config.json` + project `.cursor/cli.json` permissions (separate from IDE `permissions.json`); CLI has rewritten tightened modes (**observed**); `/task cursor` uses external `sandbox-exec` | Six events documented; CLI reported to send shell events only (**doc-derived**, partly disproved) | Account privacy mode (`privacyCache`); `cursor-agent worker` never run (**observed**) | [`SPEC-CURSOR`](harnesses/SPEC-CURSOR.md) |
| **Pi** | `~/.pi/agent/` | Yes, native (`<name>/SKILL.md` directories only) (**doc-derived**) | **No built-in permission system**; bounded only by external OS sandbox (`sandbox-exec`) (**ruling**, **doc-derived**) | No shell hooks; in-process TypeScript extensions + `--tools` / `--exclude-tools` (**doc-derived**) | `PI_TELEMETRY=0` in shell profile; no remote-control daemon (**observed**) | [`SPEC-PI`](harnesses/SPEC-PI.md) |
| **opencode** | `~/.config/opencode/` | Yes, native (**observed**) | Pattern-based `permission.skill` in `opencode.json`; permission system is explicitly **not a sandbox** - must run under external `sandbox-exec` (**doc-derived**) | TypeScript plugin model rather than shell hooks (**doc-derived**) | Never run `serve`/`web`/`acp` (unauthenticated local server by default); `share: disabled`; telemetry opt-out unverified (**doc-derived**, **observed**) | [`SPEC-OPENCODE`](harnesses/SPEC-OPENCODE.md) |

## Architectural notes by harness

### Claude Code
The primary station and the only harness currently using every tree (`skills/`,
`agents/`, `commands/`, `hooks/`, plugins, and `claude-mem`). It does not read
`~/.agents/` natively, so `sync-skills.sh` plants per-entry symlinks into
`~/.claude/` and `sync-hooks.sh` copies `hooks/` and writes the `hooks` wiring
into `~/.claude/settings.json`. Safety enforcement is a combination of
`settings.json` Deny > Ask > Allow rules and fail-closed `PreToolUse` hook
guards. See [`SPEC-CLAUDE-CODE.md`](harnesses/SPEC-CLAUDE-CODE.md).

### Codex CLI
Reads `~/.agents/skills/` natively and loads global rules from
`~/.codex/AGENTS.md` (seeded as a non-overwriting pointer from
`.codex/sources/AGENTS.md`). Enforcement is an approval policy paired with an
OS write sandbox (`-s read-only | workspace-write | danger-full-access`), not a
per-command allowlist; crucially, **reads are not confined by the sandbox**, so
read isolation requires an OS account or container boundary. Interactive TUI
runs spawn a background app-server daemon unless `features.daemon_auto_start =
false` is set. Native hooks use `~/.codex/hooks.json` with per-definition sha256
trust in `config.toml`, but PreToolUse `ask` is documented as unsupported (a
failed hook lets the tool call proceed), so hook activation requires native
probes first. See [`SPEC-CODEX.md`](harnesses/SPEC-CODEX.md) and
[`docs/research/codex-customization.md`](research/codex-customization.md).

### Antigravity CLI (`agy`)
Single Go binary sharing its harness with the Antigravity IDE. Reads `.agents/`
per workspace (**doc-derived**) but not `~/.agents/` globally, so
`~/.gemini/config/skills.json` points it at `~/.agents/skills` and
`~/.gemini/config/AGENTS.md` points it at `~/.agents/AGENTS.md`. Permissions
(doc-derived, unprobed) follow Deny > Ask > Allow in
`~/.gemini/antigravity-cli/settings.json`, paired with a Seatbelt terminal
sandbox on macOS by default (**doc-derived**). Lifecycle hooks live in
`hooks.json` (not `settings.json`) and user/workspace `PreToolUse`/`Stop` hooks
fail open on malformed JSON; see [`SPEC-ANTIGRAVITY.md`](harnesses/SPEC-ANTIGRAVITY.md)
for the full event list, payload schema, and rule size caps.

### GitHub Copilot
CLI and VS Code share `~/.copilot/` and read `~/.agents/skills/` natively.
VS Code reads `~/.claude/CLAUDE.md` when `chat.useClaudeMdFile` is enabled.
Copilot CLI has the strictest `SKILL.md` parser of the installed harnesses
(enforcing the 1024-character description cap and strict YAML scalars) and
serves as this repository's offline portability check via `copilot skill list`.
Remote export is controlled per session (`--no-remote-export`); CLI telemetry
had no off switch at 1.0.81. The baseline also seeds a non-overwriting global
instruction pointer and four settings. See [`SPEC-COPILOT.md`](harnesses/SPEC-COPILOT.md).

### Cursor
IDE and `cursor-agent` CLI share `~/.cursor/` and read `~/.agents/skills/`
natively. Subagents in Claude markdown format work unmodified in the CLI only
at the project level (`.cursor/agents/`, seeded per repo by
`sync-skills.sh --cursor <repo>`). Permissions are split between IDE
(`permissions.json`) and CLI (`cli-config.json` / project `.cursor/cli.json`),
and the CLI rewrites its own config; delegated runs (`/task cursor`) therefore
rely on an external per-run `sandbox-exec` profile. See
[`SPEC-CURSOR.md`](harnesses/SPEC-CURSOR.md).

### Open-source lanes: Pi and opencode
- **Pi** is a minimal four-tool TypeScript harness (read, write, edit, bash)
  with no subagents, no built-in permission system, and in-process TypeScript
  extensions instead of shell hooks. It must run under an outside OS sandbox.
  See [`SPEC-PI.md`](harnesses/SPEC-PI.md).
- **opencode** is a TypeScript client/server harness with 75+ providers,
  pattern-based skill permissions (`opencode.json`), and TypeScript plugins
  rather than shell hooks. Its permission layer is explicitly not a sandbox,
  and its local server subcommands (`serve`, `web`, `acp`) are kept off. See
  [`SPEC-OPENCODE.md`](harnesses/SPEC-OPENCODE.md).

### Note on Ollama (model server, not a harness)
Ollama is a local model inference server rather than an agent harness, used
behind open-source harnesses (such as goose and Pi) and review scripts. Under
[`SPEC.md`](SPEC.md) invariant 5, `OLLAMA_HOST` stays bound to loopback (never
`0.0.0.0` or a routable address); `:cloud` tags route to hosted remote
inference and carry the same medium-stakes boundary as other third-party hosted
models (invariant 6). See [`docs/harnesses/SPEC-OLLAMA.md`](harnesses/SPEC-OLLAMA.md).
