---
name: agent-harness-configs-sync
description: Seeds a new device or idempotently reconciles an existing one against each harness's station sources in .<harness>/ - pulls ~/.agents first and alerts on behavioral deltas, plans installed harnesses with seed.py (one skill with per-harness modes or all) and applies approved items without overwriting station-owned keys, then runs harness-specific parity and inventory checks (Claude Code settings, hooks, statuslines, keybindings, plugins and CLI deps; Antigravity version, remote-control, MCP and plugins; Codex strict-config and MCP inventory). Invoked explicitly (/agent-harness-configs-sync [harness]) when setting up a machine, syncing a harness station, or auditing drift. External installs are opt-in; git commits and pushes belong to wrap-up.
disable-model-invocation: true
---

# agent-harness-configs-sync

Brings one machine's harness stations into line with the station sources under
`~/.agents/.<harness>/` (root dot-folders such as `.claude/`, `.codex/`, `.copilot/` and
`.antigravity/`; each harness's spec is `docs/harnesses/SPEC-<HARNESS>.md`) - the same procedure whether the device is brand new or
just drifted. One skill covers all harnesses via `--harness <name|all>`; do not
create separate per-harness `*-configs-sync` skills. Each harness's Seeding
table, mirrored in its `seed.json`, says what that harness inherits and what
gets planted (Phase 1). Claude Code has the most seed files, and
`SPEC-CLAUDE-CODE.md` section 0 maps each to its station path; a configured
station matches its seeds byte for byte, so every check below is a `diff`, not
a reading exercise (Phases 2 to 5). Idempotent by design: on an in-spec station
every phase reports clean and changes nothing.

**Non-destructive throughout.** Nothing on the station is overwritten without
showing the diff and getting the user's pick first. Drift is two-way: the
station may hold a deliberate improvement the spec has not absorbed yet, so
"apply the seed" and "this is a pending spec update" are both valid outcomes.

## Phase 0 - Pull the latest spec, then vet what arrived

Reconciling against a stale spec defeats the point, so update `~/.agents`
first, using `repo pull` (fetch, deletion pre-flight,
`--ff-only`; divergence or uncommitted work there is stop-and-ask).

Then vet the inbound changes before applying anything: review what the pull
brought in against the station's current state -

```bash
git -C ~/.agents log --oneline <old-head>..HEAD
git -C ~/.agents diff --stat <old-head> HEAD -- hooks/ docs/harnesses/ .claude/ .antigravity/ .codex/ .copilot/ .cursor/ .goose/ .pi/
```

Alert the user up front, before any seeding, to anything breaking, important,
or critical in that delta: changed or removed hooks and permission rules
(these alter what the harness allows or blocks), settings keys that change
enforcement behavior, deleted seeds or skills the station currently relies on,
and anything that would overwrite a station-side customization. Routine prose
or template wording changes just flow into the normal Phase 2/3 diffs; the
alert is for changes with behavioral or safety consequences.

## Phase 1 - Plan every harness the station has

```bash
python3 ~/.agents/skills/agent-harness-configs-sync/scripts/harness_probe.py          # what is installed; columns explained in Phase 2
python3 ~/.agents/skills/agent-harness-configs-sync/scripts/seed.py plan --harness all
python3 ~/.agents/skills/agent-harness-configs-sync/scripts/seed.py apply --harness <h> [--element <e>] [--key <k>]   # after the user approves that harness's plan
python3 ~/.agents/skills/agent-harness-configs-sync/scripts/seed.py plan --harness claude-code --check   # exit 1: needs action, 0: none, 3: error
```

`plan --check` (on `seed.py`, and `sync-hooks.sh --check`) exits 1 when anything needs the user, including a pointer to
reconcile, a retired hook file or a retired deny or ask rule (a row's `retired_rules`) to remove by hand, and a
missing prerequisite; the `seed_drift_check.py` SessionStart hook runs it once a day.

`seed.py` reads `.<harness>/seed.json`, the machine-readable copy of the Seeding
table in that harness's spec, and does what each row's shape says. The six shapes are defined in
`docs/harnesses/SEEDING-SHAPES.md`.

### Harness modes

Pass `--harness <name>` (or `all`) to scope Phase 1 and the follow-up checks:

| Mode / harness | Source folder | What `seed.py` manages | Harness-specific checks after apply |
|---|---|---|---|
| `claude-code` | `.claude/` | `sync-skills.sh`, `CLAUDE.md` pointer, `settings.json` fragment, `sync-hooks.sh`, statuslines, keybindings, `rules/tests.md` | Phases 2 to 5 below (plugins, `jq`/`node`/`python3`) |
| `antigravity` | `.antigravity/` | `~/.gemini/config/skills.json` pointer, `~/.gemini/config/AGENTS.md` pointer, `~/.gemini/config/agents/*.md` translated subagents (`sync_antigravity_agents.py`), Antigravity `statusline.sh` (`0755`), `statusLine` + `permissions` fragment in `~/.gemini/antigravity-cli/settings.json` | Report only: `agy --version`, `agy remote-control status` (must be off, invariant 7), `agy mcp list`, `agy plugin list`, `jq --version` |
| `codex` | `.codex/` | native `~/.agents/skills/`, `~/.codex/AGENTS.md` pointer, translated `~/.codex/agents/*.toml` roles (shared worker becomes `general`), five-key privacy/daemon fragment in `~/.codex/config.toml` | Report only: `codex exec --strict-config -s read-only --ephemeral --json 'Reply with exactly OK' </dev/null`, `codex mcp list` |
| `copilot` | `.copilot/` | native `~/.agents/skills/`, `~/.copilot/copilot-instructions.md` pointer, four-key `~/.copilot/settings.json` fragment | Report only: `copilot instruction list`, `copilot skill list`; `harness_probe.py` remote-control column reads `off` |
| other (`cursor`, `goose`, `pi`) | `.cursor/`, `.goose/`, `.pi/` | their `seed.json` rows | `harness_probe.py` remote-control column reads `off` |

| Shape | What `seed.py` does |
|---|---|
| `LINK` | runs `sync-skills.sh` |
| `POINTER` | writes a file only when absent (Claude Code's `CLAUDE.md`, Codex and Antigravity's `AGENTS.md`, Copilot's `copilot-instructions.md`), or merges an entry into `entries` (Antigravity's `skills.json`) |
| `COPY` | shows the diff and, on apply, replaces the station file; it also sets and checks a row's `mode` |
| `FRAGMENT` | merges only the named keys into a station-owned file (`settings.json`, Codex's `config.toml`, goose's `config.yaml`, the shell profile, where a row holds `export` lines for pi and one `alias` line for Copilot's launch flags) and re-reads the result before writing it; a `~/...` value is written as the station's absolute path |
| `NATIVE`, `N/A` | reports only |

A harness with no binary on PATH and no config home is skipped as not
installed, so one `plan --harness all` covers whatever the station has. The plan
writes nothing. `apply` recomputes the plan, prints the diff it writes, and
writes one harness at a time; `--element` (repeatable) limits it to the rows with
that element name, and `--key` (repeatable) to named keys inside a `FRAGMENT`
row. An element name is the plan's label without any `(also ...)` suffix, and an
unknown one exits 2 with the valid names. An object or list value is written whole,
and the plan names the station-only entries that drops, except that the
permissions deny and ask lists are always the union. An existing file is kept once as
`<name>.seed-bak`. Every persistent invariant 7 switch (Claude Code's
`disableRemoteControl` and telemetry env, Codex's daemon and analytics keys,
goose's and pi's telemetry) is one of these fragments.
Switches that no file holds are handled by hand: Cursor's privacy mode is an
account setting that the probe reads from the CLI's cache, a running
`codex app-server` daemon is killed, Copilot's `--no-remote-export` flag is
passed to each session, and Antigravity's remote-control daemon is never
started. After an apply the remote-control
column of `harness_probe.py` reads `off`.

For Codex, inspect the [role mapping and inherited limits](../../docs/harnesses/SPEC-CODEX.md#shared-subagents).
Check discovery offline with `codex debug prompt-input` from a neutral folder. Inspect the
available role names locally without sharing the prompt. The seed preserves the built-in worker
and stops on conflicting names, modified roles or unsafe destinations.

The `LINK` row runs `sync-skills.sh`, which creates the Claude Code symlinks and
also runs by hand (`bash ~/.agents/sync-skills.sh`). It is idempotent and never
clobbers a real local entry. If it errors on a parent-level symlink, follow the
message it prints. Hooks go through the repo's `sync-hooks.sh`, which the `Hooks` row runs.

With Claude Code in scope and no `--element` or `--key`, `plan` and `apply` end with `prerequisites outside the
seed: N of M in place`: the station git hooks, git's bare-repository setting and the
private term list. The seeder applies none of them. Report the station as set up only when
every row reads `ok`; a `missing` row names the step the user takes.

## Phase 2 - Seed-file parity

First, see what is installed:

```bash
python3 ~/.agents/skills/agent-harness-configs-sync/scripts/harness_probe.py          # --json for scripts, --skill <name> for another canary
```

It prints one row per core harness (Claude Code, Codex, Cursor, Copilot, goose,
pi, Antigravity) with the installed version, the config home, and whether the
harness lists one of this repo's skills where a no-login listing exists. Its
remote-control column must read `off` for every harness, because SPEC.md
invariant 7 keeps remote control, background daemons and telemetry off on every
station. Any other value names the switch to flip, and that harness's spec says
where the switch lives.
Stamp a station spec's version line from this output, never from memory.

Hooks come next, through the repo's `sync-hooks.sh`, shaped like `sync-skills.sh` but copying:
it copies `hooks/` flat into `~/.claude/hooks` and writes the `hooks` key of `settings.json`
from `hooks/manifest.json`.

```bash
bash ~/.agents/sync-hooks.sh --check   # one line per difference; exit 1 when there is one
bash ~/.agents/sync-hooks.sh           # after the user approves what --check listed
```

It removes only hook files it installed itself (listed in `~/.claude/hooks/.sync-hooks`), so a
station's own files there stay, and it keeps every wiring entry whose command is not a script in
`~/.claude/hooks`.

The remaining rows of the spec's section 0 table are `seed.py` elements:
`Rules` (CLAUDE.md.example), `Status lines` (statusline.sh and
subagent-statusline.sh, applied together) and `Keybindings` (keybindings.json).
The Phase 1 plan already showed each as in parity, absent or drifted. Ask
the user which side wins for every drifted row in one pass rather than one
prompt per file:

- **Seed wins** - `apply --element <row>` writes the seed over the station file.
  `<row>` is the element name without any `(also ...)` suffix; an unknown name
  exits 2 and lists the valid ones.
- **Station wins** - leave the station alone and record the delta as a pending
  spec edit for the user to make deliberately - never edit the spec seeds from
  inside this ritual.

`seed.py` never overwrites a `CLAUDE.md` that differs; reconcile it by hand.

## Phase 3 - settings.json (per-key, never whole-file)

`~/.claude/settings.json` mixes spec-owned keys with machine-local ones, so a
whole-file overwrite is always wrong. The `Permissions and settings` row of
`seed.py` merges only the keys the spec names and leaves every station-owned key
(`model`, `effortLevel`, `theme`, `tui` and the rest) alone. `sync-hooks.sh`
wrote the `hooks` key in Phase 2. The `seed.py` plan lists each differing key
with both values. Ask the user which to apply, then run
`apply --element "Permissions and settings" --key <key>` once per seed-wins key
(repeat `--key`; without it every key in the row is written); a
station-wins key is a pending spec edit, as in Phase 2.

The spec's section 7 explains what each block enforces; consult it before
recommending a side.

## Phase 4 - Plugins and CLI deps (report only)

Check and report; install nothing in this phase:

```bash
claude plugin list
command -v rtk && echo "rtk still installed: removed from the station 2026-11-01, see spec section 6"
jq --version; node --version; python3 --version
```

Compare against the spec's sections 2 and 3 (two plugins, jq, node, python3).
Report what is missing or disabled.

## Phase 5 - External installs (opt-in only)

Only on the user's explicit go-ahead, item by item:

- `brew install jq`.
- `/plugin` marketplaces and installs per section 3 - these run inside Claude
  Code, so name the steps for the user rather than pretending to run them.

## Verify and report

Re-run `seed.py plan --harness <h> --check`. For Claude Code, also run
`SPEC-CLAUDE-CODE.md` section 11 step 9 as far as it can be checked from this
session; for other harnesses, run the report-only checks in the Harness modes
table above. End with a compact table: item, state found, action taken, final
state.

## When NOT to use

Committing or pushing this repo (or any repo) is `wrap-up`. A one-off
settings.json tweak the user dictates is `update-config`, not a parity sweep.
Phases 2 to 5 are Claude Code's; other harnesses run Phase 1 plus their row's
report-only checks in the Harness modes table above.
