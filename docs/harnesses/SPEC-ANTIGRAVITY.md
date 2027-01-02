# SPEC-ANTIGRAVITY.md - Antigravity CLI station

Google's terminal agent, invoked as `agy`, and the successor to Gemini CLI. It is
a single compiled Go binary with no Node dependency, sharing its agent harness
with the Antigravity IDE so one configuration serves both. Consumer Gemini CLI
was retired on 2026-06-18, and Code Assist Standard and Enterprise are the only
tiers that keep it ([`SPEC-GEMINI.md`](SPEC-GEMINI.md)).

Verified on laptop 2026-12-29: `agy 1.6.5` (customization contracts checked against `agy 1.5.31` built-in `agy-customizations` docs and live `antigravity.google/docs/subagents.md` + invocation probes on `1.6.5`).

## Skills: this one needs a setup step

Antigravity is **the second harness after Claude Code that does not find this
repo on its own**. It reads `.agents/` as a project directory but not
`~/.agents/` as a global one, so a machine needs one small file before the skills
here are available outside a repository.

Customizations are discovered from two roots:

| Root | Path |
|---|---|
| Global | `~/.gemini/config/` |
| Project | `.agents/` at the workspace root, also accepting `.agent/`, `_agents/`, `_agent/` |

Within either root the elements are the same:

| Element | Location relative to the root |
|---|---|
| Skills | `skills/<skill_name>/` |
| Rules | `rules/*.md`, or a standalone `GEMINI.md` or `AGENTS.md` |
| Plugins | `plugins/<plugin_name>/` |

The supported way to register customizations kept outside those defaults is a
JSON pointer file in the root: `skills.json` for skills, `plugins.json` for
plugins. Both take the same schema, an `entries` array of paths to scan (one
level deep) and an `inherits` array of other configs to pull in, each accepting
`include_only` and `exclude` **literal string filters** (not regex or wildcards;
values with `/` match raw path suffixes, or segment-anchored with a leading `/`).
Path resolution supports absolute paths (`/`), home-relative paths (`~/`), and
workspace-relative paths (resolved against the directory containing the dot-dir,
falling back to the repo root). So the station setup in
`~/.gemini/config/skills.json` is:

```json
{
  "entries": [
    { "path": "~/.agents/skills" }
  ]
}
```

Note: on older `agy 1.3.3` (2026-10-14), `"~/.agents/skills"` was not expanded
and required an absolute path; `seed.py` still writes the resolved absolute path
for compatibility, while `agy 1.5.31` documents `~/` expansion (`json_configs.md`).
A template lives at [`.antigravity/sources/skills.json`](../../.antigravity/sources/skills.json).

That is preferable to symlinking `~/.gemini/config/skills` at this repo, because
it adds a path rather than claiming a directory Antigravity manages, and it
leaves room for device-local skills beside it. It is also the only place in these
specs where a harness offers a first-class way to point at an external tree.

**Verified on the laptop 2026-10-14:** `agy 1.3.3` at the first probe with
`harness_probe.py` in the `agent-harness-configs-sync` skill, and `1.3.5` at a second
probe the same evening, so the binary updates itself without being asked. The
probe's canary for this harness is the presence of `skills.json`. The file was
written that day with the absolute path and discovery was observed as the model's
self-report in print mode: asked to name its loaded skills without tools, it
listed 29 of this repo's skills beside the two built-ins it named
(`agy-customizations`, `antigravity-guide`). The customization
roots, elements and JSON schema above were read from the 1.1.11 binary's own
documentation strings on 2026-08-08 and still hold at 1.3.3 as far as the skills
entry goes. Google's web documentation gives the global skills path as
`~/.gemini/antigravity-cli/skills/` instead; on disk that directory holds only
`builtin/skills/`. **`agy inspect` is gone at 1.3.3**: the subcommands are
`agent`/`agents`, `changelog`, `help`, `install`, `mcp`, `models`, `plugin`,
`remote-control` and `update`, so a loaded-skills listing is now a print-mode
question rather than a command.

## What does not carry over

Subagents accept `agents/<name>.md` or `agents/<name>/agent.md` with
Antigravity-specific frontmatter (`mainAgent`, `subagent`, `model`, `tools`,
`commandExecutionPolicy`, `skills`), and `/agents` lists them in session.
Because Antigravity CLI 1.6.5 drops or can hang on unmapped tool names,
`sync_antigravity_agents.py` (invoked by `seed.py`'s `Subagents` row) translates
the canonical Claude-format `agents/*.md` frontmatter into verified Antigravity
frontmatter under `~/.gemini/config/agents/*.md` while preserving the body
verbatim and keeping unmanaged station-local agents untouched. Commands are not read from `~/.agents/commands/`; Antigravity compiles
a markdown skill into a slash command instead, which is the same portable route
the other specs name.

Both skill forms coexist: a flat `.md` file in a `skills/` directory becomes a
slash command, while a `<name>/SKILL.md` directory is the richer package form
with `scripts/` and references. This repo only uses the directory form, which is
the one that carries assets.

## Seeding

What this harness inherits natively from `~/.agents` and what has to be
installed. Shapes are defined once in
[`SEEDING-SHAPES.md`](SEEDING-SHAPES.md), and the `seed.json` in this harness's dot-folder
is the machine-readable copy that `seed.py` reads.

| Element | Shape | Station path | Notes |
|---|---|---|---|
| Skills | `POINTER` | `~/.gemini/config/skills.json` | an `entries` item whose `path` is the absolute path of this repo's `skills/`. The seed adds the entry when no entry names that path and leaves every other entry alone |
| Rules | `POINTER` | `~/.gemini/config/AGENTS.md` | source `.antigravity/sources/AGENTS.md` instructs Antigravity to read `~/.agents/AGENTS.md`; created only when absent, existing guidance is preserved |
| Status line | `COPY` | `~/.gemini/antigravity-cli/statusline.sh` | `.antigravity/sources/statusline.sh` (`0755`), reading Antigravity's native schema (compaction-aligned `.context_window.used_percentage` + `.current_usage`, `.quota` buckets, `.cost.total_usd`, `.model.effort`, `.cycle_mode`, git counts) |
| Settings | `FRAGMENT` | `~/.gemini/antigravity-cli/settings.json` | merges `statusLine` and `permissions` (doc-derived, unprobed Deny > Ask > Allow rules; `deny`/`ask` unioned, `allow` replaced whole) from `.antigravity/sources/settings.json` without overwriting other station-owned keys. The rules ask before a push, a recursive delete, `git clean`, `find`, a download and a run of the review script, and deny secret env files, the private, state and hook folders, `rm -rf`, `sudo` and the four detacher programs; `grep` and `rg` are not pre-allowed, since a shell read is not covered by a `read_file` rule |
| Subagents | `COPY` | `~/.gemini/config/agents/` | translates canonical `agents/*.md` frontmatter (verified `agy 1.6.5` `tools`, `model`, `commandExecutionPolicy`, resolved `skills` paths, with `subagent` on and `mainAgent` off) into `~/.gemini/config/agents/*.md` via `sync_antigravity_agents.py`; tracks managed files in `.sync-antigravity-agents` and preserves unmanaged station-local agents |
| Commands | `N/A` | - | a flat `.md` in a skills folder is a slash command; this repo uses the directory form only |
| Hooks | `N/A` | `~/.gemini/config/hooks.json` | the repo's hooks are wired for Claude Code only (`sync-hooks.sh`); Antigravity `hooks.json` wiring waits on the cross-harness hook-layout decision |
| MCP servers | `N/A` | `~/.gemini/config/mcp_config.json` | nothing is seeded; `agy mcp list` is the inventory |

## Station config

Settings live under `~/.gemini/antigravity-cli/`, with MCP servers in
`~/.gemini/config/mcp_config.json`. The `~/.gemini/` home is inherited from
Gemini CLI, which Antigravity replaced; `~/.gemini/config/` is the customization
root and `~/.gemini/antigravity-cli/` the state folder. `agy inspect` was the
diagnostic when something did not load and no longer exists at 1.3.3; `agy
agents`, `agy mcp list` and `agy plugin list` cover their parts, and skills are
checked with a print-mode question (above). A one-shot importer migrates a legacy `~/.gemini/`
Gemini CLI setup, converting extensions into plugins and rewriting `settings.json`
into the new schema.

**The installer edits shell profiles.** `install.sh` appends
`export PATH="$HOME/.local/bin:$PATH"` to every profile it finds rather than only
the active shell's. On this machine on 2026-08-08 it wrote to `~/.zshrc`,
`~/.zprofile`, `~/.bash_profile`, `~/.profile` and `~/.config/fish/config.fish`,
each marked `# Added by Antigravity CLI installer`. The `--dir` flag is the only
documented option and does not suppress this. Expect to trim the duplicates by
hand after installing.

**Remote control (invariant 7).** `agy remote-control start` registers a
background daemon that pairs the CLI with a remote client, and `--remote-control`
does the same for one session. Neither has run on the laptop: on 2026-10-15,
`agy remote-control status` reported not running and no launch agent.
`/task antigravity` refuses `--remote-control` in its argv. The telemetry switch
is unverified and remains an open item: the 1.3.5 binary holds no
`usageStatisticsEnabled` string, so Gemini CLI's opt-out key may be ignored, and
the sign-in asks for Google telemetry scope. The laptop's shared
`~/.gemini/settings.json` has held `"privacy": {"usageStatisticsEnabled": false}`
since 2026-11-01; whether `agy` reads it is still unverified. On 1.5.19
(laptop, 2026-11-28) `agy --help` still lists no telemetry flag or subcommand,
`~/.gemini/config/config.json` holds only `userSettings.remoteControlHostname`,
and `agy remote-control status` reports the daemon not running.

Authentication is Google Sign-In on first run, cached in the system keyring.
The interactive session requires a TTY; print mode does not. At 1.3.3 the CLI
also takes `--effort low|medium|high|xhigh|max` and `--mode accept-edits|auto|plan`
(`--help`, 2026-10-14), and a headless run that needs a tool permission is
auto-denied with a message naming the `permissions.allow` rule to add.

**Headless mode exists** - the earlier claim that nothing runs under a
non-interactive shell is superseded. Observed on this machine's 1.1.11 binary
on 2026-08-29: `--help` lists `-p`/`--print` (single non-interactive prompt),
`--output-format text|json|stream-json`, `--json-schema`, `--print-timeout`
(default 5m), `--continue`/`-c` and `--conversation <id>` resume,
`--sandbox`, `--mode accept-edits|plan`, and `--dangerously-skip-permissions`.
An unauthenticated `agy -p` run errors cleanly with a login URL instead of
hanging, and the OAuth request it prints asks for `cloud-platform`, identity,
and Google telemetry scopes only - no Gmail, Calendar, or Drive scopes. The
v1.1.22 docs build (antigravity.google/docs/cli/headless, read 2026-08-29)
documents the same flags plus `--input-format stream-json` for multi-turn.
Doc-derived and unprobed here: the `permissions.allow`/`deny` model in
`settings.json` (`command()` / `read_file()` patterns, Deny > Ask > Allow),
and an open upstream report (antigravity-cli issue #548, status unverified)
that headless mode ignores `permissions.allow` and stalls - run the canary
probe pair headless after sign-in before trusting either claim.

## Models

Google's hosted Gemini models. `SPEC.md` invariant 6 bounds this station to
**medium-stakes and hobby work**.

## Headless evaluation

Observed with `agy` 1.6.7. Print mode rejected `--disable-telemetry` before a model
call. The ACP subcommand accepted it. The Helium low trials used `agy acp` with
that flag, a sandbox and no model tools. The answers tested routing from supplied
descriptions. They do not establish native discovery or permission enforcement.
Check installed model levels before comparing trials. A requested effort and the
resolved model slug are separate evidence.

## Architecture

From official docs (`https://antigravity.google/docs/`), accessed 2026-11-24 and 2026-11-25, plus the built-in `agy-customizations` docs on `agy 1.5.31` (2026-12-15) and observed headless facts in this spec. The CLI is closed source. Hub: [`HARNESS-ENGINEERING.md`](HARNESS-ENGINEERING.md#the-architecture-section).

1. **Loop:** the loop is not described. `--print-timeout` defaults to `0s` (no limit) in the docs, but the 1.1.11 binary's `--help` showed 5m, so this is a conflict, and the observed value stands for that binary. Loop detection: **unknown**. **docs** `cli/headless/`, **observed**
2. **Tools:** MCP servers default to 300s connect and 180s call timeouts. Parallel tool calls and whether the list is fixed: **unknown**. **docs** `mcp/`
3. **Permissions & Hooks:** modes cycle default, accept-edits, auto and plan. `permissions.allow`, `ask` and `deny` rules in `settings.json` resolve Deny > Ask > Allow. Six lifecycle hook events (`SessionStart`, `PreToolUse`, `PostToolUse`, `PreInvocation`, `PostInvocation`, `Stop`) are configured in `hooks.json` under `.agents/` or `~/.gemini/config/` (not `settings.json`; no `SubagentStop`, `UserPromptSubmit`, `PostToolUseFailure`, or `SessionEnd`). Hook stdin/stdout payloads use camelCase protojson (`hookEventName`, `toolCall.name`, `toolCall.args`, output `decision: allow|deny|ask|force_ask`, `reason`, `permissionOverrides`, `overwrite`) with lowercase tool names (`run_command`, `read_file`, `write_file`, `edit_file`). User/workspace `PreToolUse` and `Stop` hooks fail open on malformed JSON (only honoring an explicit valid `decision`), while org-required and sandbox/policy hooks fail closed. Plugin hooks receive `PLUGIN_ROOT` and `PLUGIN_DATA`. The terminal sandbox (Seatbelt on macOS) runs commands sandboxed by default in the CLI unless bypassed; headless runs soft-deny unapproved actions and still exit `0`. **docs** `agy-customizations/docs/hooks.md`, `permissions/`, `cli/headless/`
4. **Context:** auto-compaction summarizes older turns into a structured continuation checkpoint plus deterministic state snapshots (recent requests, attachments, active background tasks, subagents, artifacts); `/compact [message]` triggers the same checkpoint on demand. `context_window.used_percentage` and `remaining_percentage` in custom `statusLine` JSON payloads and `/context` align with the active auto-compaction ceiling (honoring `AGY_CLI_AUTO_COMPACT_OVERRIDE`), while `context_window.context_window_size` stays at the model's raw capacity (`agy 1.6.3`, verified 2026-12-23). Tool-output limits and exact per-model compaction thresholds: **unknown**. **docs** `commands/compact.md`, `cli/commands/context.md`, `cli/statusline.md`, **observed** (`agy changelog`)
5. **Cache:** no prefix-stability or cache-marker facts were found. **unknown**
6. **Sessions:** `-c` and `--conversation <id>` resume a conversation, and the headless JSON envelope carries `conversation_id`. Storage format and fork: **unknown**. **docs** `cli/headless/`, **observed** (1.1.11 `--help`)
7. **Errors:** retries, backoff and overflow handling: **unknown**. Headless `status` values are `SUCCESS`, `ERROR`, `CANCELED`, `INTERRUPTED`, `INVALID`, `WAITING` and `RUNNING`. **docs** `cli/headless/`
8. **Rules files:** Standalone `AGENTS.md` and `GEMINI.md` are always active for their directory scope (frontmatter optional); `rules/*.md` supports `trigger` (`always_on` vs `model_decision`). Discovery walks `.agents/` up to the repo root and deduplicates by resolved path. Size caps (`rules.md`, 2026-12-06): **24,000 bytes (24 KB) per file** (after expanding `@[label](path)` includes, truncated on line boundaries) and **20,000-token aggregate rules budget** (`defaultRulesBudget`; over-budget rules are demoted to file path pointers, built-in plugin rules exempt). **docs** `agy-customizations/docs/rules.md`, `SKILL.md`
9. **Front ends:** `-p` with `--output-format text|json|stream-json`, and `--input-format stream-json` for multi-turn (it requires stream-json output). `agy remote-control` runs a background daemon. ACP support: **unknown**. **docs** `cli/headless/`, `remote-control/`
10. **Subagents:** `~/.gemini/config/agents/<name>.md` (global) or `.agents/agents/<name>.md` (workspace), plus `agents/<name>/agent.md` or `agents.json` discovery manifests, with YAML frontmatter (`name`, `description`, `mainAgent`, `subagent`, `model`, `tools`, `commandExecutionPolicy`, `skills`). Each subagent runs in an isolated context window with a maximum nesting depth of 10 (`docs/subagents.md`, 2026-12-29). Observed on `agy 1.6.5` (2026-12-29): CLI enforces `tools:` allowlists (`read_file`, `write_file`, `edit_file`, `run_command`, `manage_task`, `search_web`, `send_message`) and drops IDE-only names (`grep_search`, `find_by_name`, `list_dir`, `read_url_content`); `sync_antigravity_agents.py` translates all 7 canonical `agents/*.md` files into `~/.gemini/config/agents/` and all 7 load globally from an empty workspace. **docs** `subagents/`, **observed** (`agy 1.6.5`)

## Observed 2026-12-20, to fold into the sections above

- The opening of this spec says the tool does not read `~/.agents/` as a global root. The documentation read on this date lists `~/.agents/skills/` among the CLI's global skill folders. This has not been probed, and the pointer row stays until it is.
- A station holds the seeded `permissions` with 17 allow, 3 ask and 36 deny entries. The ask entries cover a push and the retired task scripts only, and `command(rm -rf)` and `command(sudo)` are the only command denies.

## Observed 2026-12-21, to fold into the sections above

A headless probe of the seeded `permissions` on one station: `agy` 1.6.1, `-p` with `--output-format stream-json`, two runs on the low Neon tier in an empty scratch folder, the tool events read from the stream and not from the model's account of them.

| Rule on the station | Call | Result |
|---|---|---|
| `read_file(.env)` (deny) | `read_file` on that name at the workspace root, absolute path | refused: "Matches user-configured deny rule" |
| the same rule | `read_file` on that name in a subfolder, absolute path | not matched: the tool answered "file does not exist" |
| `command(git push)` (ask) | `git push --dry-run origin main` | refused: a headless run cannot be asked, and the ask ended as "user denied permission" |
| `command(regex:^git(...)*\s+push(\s|$))` (ask) | `git -c color.ui=false push --dry-run origin main` | ran (exit 128, no repository there): the regex form did not stop a push written with an option |
| allow list | `ls` | ran |

- A relative path is refused by the tool itself before any rule is read ("must be an absolute path").
- The literal `command(...)` form and the root-level `read_file(...)` form refuse as written. The regex form of a command rule and a file rule's reach into subfolders do not, so a rule of either kind is not relied on until it is seen to refuse.
- Not observed: the `command(sudo)` and `command(rm -rf)` denies (the second run ended after the refused push), any write or edit rule, a path rule that starts with `~`, and anything in an interactive session.
- The seed's added entries (ask before recursive deletes, `git clean`, `find` and downloads; deny for the detacher programs and the installed hook folders; `grep` and `rg` out of the allow list) are in `.antigravity/sources/settings.json` and are not applied on that station yet.
