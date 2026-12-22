# SPEC-PI.md - Pi station

The configurable lane: a minimal, hackable terminal harness built to be adapted
rather than accepted. MIT, TypeScript, extensions in-process. Ships no subagents
and no plan mode by design.

**Verified on the laptop 2026-10-14:** `pi 1.1.0`, installed by Homebrew,
probed with `harness_probe.py` in the `agent-harness-configs-sync` skill. Pi has no
no-login skill listing, and the bench runs it under a fake home, so discovery of
this repo's skills has not been observed here yet; a print-mode probe in a real
home is the pending check. Its config home is `~/.pi/agent/`.

## Strengths

What this harness is for on this station. Each claim is marked **observed**
(seen in a run or a bench here), **doc-derived** (from pi.dev's documentation)
or **impression** (the user's working sense, not yet measured).

- **The leanest harness on the bench - observed.** On the tryout bench (`/task tryout`) with
  `glm-5.3-flash:cloud` at thinking `low`, pi passed 33 of 33 task runs on
  2026-10-13 and spent 25 to 60 percent fewer input tokens than goose on ten of
  eleven tasks; its system prompt is about 1,000 tokens smaller. The
  `long-audit` task is the one exception.
- **No tool-output cap - observed, double-edged.** pi sent a 258 KB file to the
  model whole on `long-audit` (172K input tokens, six times goose's), so it is
  the more expensive harness on long multi-file work and the cheaper one
  everywhere else.
- **Minimal and extensible by design - doc-derived.** Pi is a four-tool core
  (read, write, edit, bash) extended in-process by TypeScript extensions, with a
  `--tools` allowlist and `--exclude-tools` denylist per run, BYOK across 20+
  providers and tree-based sessions. It is the harness to adapt when a job needs
  a tool surface no other harness has.
- **Skills as the portable surface - doc-derived.** Pi has two global skill
  roots with different root-file rules (see "The discovery rule that matters"),
  takes `/skill:name` invocation, and honors `disable-model-invocation`, which
  is the standard's route for commands.
- **A provider quirk the bench works around - observed.** pi sends its system prompt as a
  `developer`-role message, which Ollama's `/v1` drops; the bench adapter sets
  `compat.supportsDeveloperRole: false` so the prompt reaches the model.

Limits that bound the lane: **no built-in permission system**, so pi runs only
under an outside sandbox (the bench's `sandbox-exec` profile); whichever provider
is configured, `SPEC.md` invariant 6 binds.

## Config locations

| Scope | Path | Holds |
|---|---|---|
| Global | `~/.pi/agent/config.json` | settings, the `skills` array, `enableSkillCommands`, extensions |
| Global | `~/.pi/agent/auth.json`, `~/.pi/agent/models-store.json` | provider credentials and the model store; never copied |
| Global | `~/.pi/agent/skills/` | Pi's own skill root, where a loose root-level `.md` is a skill |
| Global | `~/.pi/agent/installed-plugins/`, `~/.pi/agent/servers/` | extensions and MCP servers |
| Global | `~/.pi/agent/session-store.db`, `~/.pi/agent/logs/` | sessions and logs |
| Remote control (invariant 7) | `export PI_TELEMETRY=0` in the shell profile; `pi --help` at 1.1.0 lists no remote-control feature | install telemetry off (set on the laptop 2026-10-15); `/share` uploads a session only when invoked |
| Project, after trust | `.pi/skills/`, `.agents/skills/` | project skills, in cwd and ancestors |
| Per run | `--skill <path>`, `--tools`, `--exclude-tools`, `--no-skills` | the run's skill and tool surface |

## Skills: nothing to install

Pi reads **`~/.agents/skills/`** as one of two global locations. Cloning this repo
to `~/.agents` is the entire setup.

| Location | Path |
|---|---|
| Global | `~/.pi/agent/skills/` and **`~/.agents/skills/`** |
| Project, after trust | `.pi/skills/` and `.agents/skills/`, in cwd and ancestors |
| Packages | `skills/` dirs, or a `pi.skills` entry in `package.json` |
| Settings | a `skills` array of files or directories |
| CLI | `--skill <path>`, repeatable, and additive even under `--no-skills` |

The table is from pi.dev's documentation as of 2026-07-31 and is doc-derived
throughout: pi is installed on the laptop, but discovery of this repo's skills has
not been observed, because the bench runs pi under a fake home.

## The discovery rule that matters

Pi treats its two global locations differently, and the difference is easy to miss:

- In `~/.pi/agent/skills/` a loose root-level `.md` file becomes a skill.
- In **`~/.agents/skills/` root-level `.md` files are ignored.** Only directories
  containing a `SKILL.md` are discovered, recursively.

That suits this repo exactly, since every skill here is `skills/<name>/SKILL.md`.
It also means a stray markdown file dropped at the top of `skills/` would be
silently invisible to Pi while other harnesses might pick it up.

**A skill with no `description` is not loaded at all.** Name collisions across
locations warn and keep the first found.

## Where Pi diverges from the standard

**Pi does not require `name` to match the parent directory**, deliberately, on the
grounds that the requirement is awkward for shared skill directories. This repo
keeps them matched anyway, per `skill-design` and the open standard, so the
divergence costs nothing here. It does mean a skill authored *for* Pi may not be
valid elsewhere.

Frontmatter: `name` (1-64 chars, lowercase alphanumeric and hyphens) and
`description` (1024 max) required; `license`, `compatibility`, `metadata`,
`allowed-tools` and `disable-model-invocation` optional.

## Invocation, and a corroborated finding

Skills are invoked as `/skill:name` or `/skill:name <arguments>`, which requires
`enableSkillCommands: true` in settings.

Pi's own documentation notes that models do not reliably auto-load a matching
skill, and recommends prompting or explicit `/skill:name` to force it. **That
independently corroborates this repo's 2026-07-31 trigger-eval finding**, where
`data-engineering` scored 1/15 recall and a `docker` control showed the same
signature: near-zero auto-invocation with perfect precision. It is a property of
models reaching for skills, not of any one skill's description.

## What does not carry over

Only `skills/`. Pi ships no subagents, so `agents/` has nothing to map onto.
Commands are not read from `~/.agents/commands/`; Pi's equivalent is a skill
carrying `disable-model-invocation`, which it supports.

Pi can also be pointed at other harnesses' skill directories through its settings
`skills` array, for example `{"skills": ["~/.claude/skills", "~/.codex/skills"]}`.

## Models

Whatever provider is configured; 15+ are supported. `SPEC.md` invariant 6 binds:
work that matters runs on Anthropic or a genuinely local model.

## Seeding

What this harness inherits natively from `~/.agents` and what has to be
installed. Shapes are defined once in
[`SEEDING-SHAPES.md`](SEEDING-SHAPES.md), and the `seed.json` in this harness's dot-folder
is the machine-readable copy that `seed.py` reads.

| Element | Shape | Station path | Notes |
|---|---|---|---|
| Skills | `NATIVE` | reads `~/.agents/skills/` | doc-derived; discovery from the real home not yet observed, since the bench runs pi under a fake home |
| Subagents | `N/A` | - | pi's extension model is TypeScript in-process |
| Commands | `N/A` | - | no command tree; the portable route is a skill |
| Remote control | `FRAGMENT` | `~/.zshrc` | `export PI_OFFLINE=1` stops pi's automatic requests to pi.dev at start, the latest-version check and the model-catalog refresh (invariant 7); the station's daily harness check covers pi's version instead, and `pi update --models` refreshes the catalog by hand. `export PI_TELEMETRY=0` turned install telemetry off up to 1.6; 1.7.0 removed both the telemetry and the variable (pi's CHANGELOG), so it stays only for an older install. The seed assumes zsh, the macOS default |
| Settings | `FRAGMENT` | `~/.pi/agent/settings.json` | `selfUpdateCommand: ["brew", "upgrade", "pi-coding-agent"]`, so a bare `pi update` updates pi through Homebrew. Without it, `pi update` installed a newer pi through npm into Homebrew's own folder, past Homebrew's record and onto a Node it could not start on (laptop, 2026-12-03). `pi update --models` and `--extensions` are unaffected. The setting is read only from this agent-folder file (pi 1.7.0, `docs/settings.md`). `enableAnalytics: false` (already the default) and `cacheWarming: "off"`: the default `"idle"` keeps sending requests to a hosted provider for up to 30 minutes after a run to keep its prompt cache warm |

## Install, update, models

Checked against pi 1.7.0's own docs on the laptop, 2026-12-03.

- **Install:** `brew install pi-coding-agent`. pi 1.1.0 onward declares Node 22.19 or newer.
- **Update pi:** `brew upgrade pi-coding-agent`. With the seeded `selfUpdateCommand`, a bare `pi update` runs that same command.
- **Other updates:** `pi update --models` refreshes the model catalog; `pi update --extensions` updates installed pi packages. Neither touches pi itself.
- **Hosted models:** about 35 built-in providers, each signed in with an API key in its environment variable or with `/login` (`docs/providers.md`): Anthropic, OpenAI, Google Gemini, GitHub Copilot, xAI, OpenRouter, DeepSeek, Mistral, Moonshot, Hugging Face and others.
- **Local models:** pi runs no model itself. It has a client for the llama.cpp router, which is installed and started separately (`llama serve`) and serves GGUF files (`docs/llama-cpp.md`). Ollama, LM Studio, vLLM and SGLang are OpenAI-compatible providers declared in `~/.pi/agent/models.json` (`docs/models.md`); the model's file format (GGUF, MLX) is the server's business, not pi's.
- **The developer role:** OpenAI's newer convention sends the system prompt as a `developer` message, and Ollama's `/v1` drops those, so a model behind it never sees pi's system prompt (probed with pi 1.1.0, 2026-10-13). In pi 1.7.0, `compat.supportsDeveloperRole` defaults to true only for `api.openai.com` (`docs/models-configuration.md`), so a local endpoint already gets a `system` message; the tryout bench still sets it to `false` explicitly, which is harmless.
- **Listing:** `pi --list-models [search]` lists only models with credentials or a `models.json` entry, so with neither it prints "No models available".

## Station config

Not adapted. Pi's extension model is TypeScript in-process rather than shell
hooks, so the hook scripts have no direct analogue and would need rethinking
rather than porting. Tracked in `tasks/plan.md`.

## Architecture

Read from source at `earendil-works/pi` commit `b882d08f` on 2026-11-25, paths under `packages/`. The version probed above is `pi 1.1.0`; the commit is `main`.

1. **Loop:** **source** An inner loop runs while tool calls or steering messages exist, and an outer loop handles follow-ups (`agent/src/agent-loop.ts:188-327`).
   A turn ends on an error or abort, a `finishTurn` decision of "end", or no tool calls with nothing queued.
   There is no step, turn or time limit and no loop detection.
2. **Tools:** **source** Parallel by default, sequential if configured or if any tool is marked sequential (`agent-loop.ts:526-532`); results are emitted in call order.
   The list is dynamic: `declareToolChanges` records adds and removes in system messages (`:342-372`).
   A "length" stop fails every tool call in the message (`:273-279`).
3. **Permissions:** **source** None built in; the README advises a container (`README.md:88-96`). The only gate is the `beforeToolCall` hook (`agent-loop.ts:737-765`).
4. **Context:** **source** Tool output is capped at 2,000 lines or 50 KB (`coding-agent/src/core/tools/truncate.ts:11-12`); `bash` keeps the tail and saves the full output to a temp file.
   Old results are kept; `context_edit` entries can omit content while the original stays on disk (`core/session-manager.ts:175-180`).
   Compaction fires when `contextTokens > contextWindow - reserveTokens` (16,384), keeping 20,000 recent tokens (`core/compaction/compaction.ts:126-130,267-269`).
   The summary prompt starts with "## Goal" (`compaction.ts:507,577`). Survivors: the summary plus entries from `firstKeptEntryId` (`:431-472`).
5. **Cache:** **source** `cacheRetention` defaults to "short", "long" gives a 1 h Anthropic TTL (`ai/src/api/anthropic-messages.ts:83-105`).
   `cache_control` goes on the system prompt, the tools and the last user message (`:1317-1397,1682-1696`); `cache-warmer.ts:85-87` keeps it alive with a 1-token call.
   Messages are derived from stored ones on each request (`transformContext` then `convertToLlm`), so history is not stored as sent.
6. **Sessions:** **source** JSONL under `~/.pi/agent/sessions/--<cwd>--/`, header `{type:"session", version:3, id, cwd, parentSession?}`.
   Entries carry `id` and `parentId`, so the file is a tree (`core/session-manager.ts:41-62,590-596`).
   `createBranchedSession(leafId)` forks (`:1654`), and RPC exposes fork and clone.
7. **Errors:** **source** 3 retries, 2,000 ms x 2^(n-1), capped at 60 s, no jitter (`core/settings-defaults.ts:18-26`; `ai/src/utils/retry.ts:189-195`).
   A context overflow triggers compaction, not a retry (`core/agent-session.ts:3883-3887`).
8. **Rules files:** **source** Per directory, the first of `AGENTS.override.md`, `AGENTS.md` or `CLAUDE.md`; global first, then root down to the cwd (`core/resource-loader.ts:215,262-304`).
   `SYSTEM.md` and `APPEND_SYSTEM.md` are also read. Size cap: **unknown** (none found).
9. **Front ends:** **source** `--mode text|json|rpc` (JSONL RPC); events `agent_start`, `turn_start`, `message_*`, `tool_execution_*`, `turn_end`, `agent_end`. No ACP.
10. **Subagents:** **source** None built in (`README.md:19`). Isolation and limits do not apply.

## Observed 2026-12-20, to fold into the sections above

- The documentation read on this date confirms the instruction files pi reads: `AGENTS.override.md`, `AGENTS.md` and `CLAUDE.md` from its agent folder, the working folder and its parents. Nothing is seeded at `~/.pi/agent/AGENTS.md`, so the shared rules are read only inside this repo.
- Pi's tool names are not recorded in this spec. They matter for its per-run `--tools` list.
