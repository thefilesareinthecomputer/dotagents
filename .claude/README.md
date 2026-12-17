# Claude Code station sources (`.claude/`)

This folder holds the Claude Code seed manifest and seed templates.
Shared workflows stay in `skills/`, shared agent definitions in `agents/`, shared hooks in `hooks/`, and shared agent guidance in `AGENTS.md`.
The station spec is prose and lives in `docs/harnesses/`.

- [SPEC-CLAUDE-CODE.md](../docs/harnesses/SPEC-CLAUDE-CODE.md): the station spec; its section 0 maps each seed file to its station path.
- [seed.json](seed.json): the machine-readable seeding table read by `seed.py`.
- [sources/settings.json](sources/settings.json): the seeded keys of `~/.claude/settings.json` (permissions, env, status lines, plugins and the listed switches), merged key by key.
- [sources/CLAUDE.md.example](sources/CLAUDE.md.example): the one-line pointer written to `~/.claude/CLAUDE.md` when that file is absent.
- [sources/statusline.sh](sources/statusline.sh) and [sources/subagent-statusline.sh](sources/subagent-statusline.sh): the status lines.
- [sources/keybindings.json](sources/keybindings.json): copied to `~/.claude/keybindings.json`.
- [sources/rules/tests.md](sources/rules/tests.md): the user-level test rule, copied to `~/.claude/rules/tests.md`.

Skills, subagents and commands reach Claude Code as symlinks planted by `sync-skills.sh`; hooks are copied and wired by `sync-hooks.sh` from `hooks/manifest.json`.
Both run as rows of the seeding table.

## Source and local-state boundary

This folder is also the directory Claude Code loads project configuration from when a session runs inside this repository.
Two rules keep the two roles apart:

- Every seed template lives under `sources/`, never at a path Claude Code loads (`settings.json`, `CLAUDE.md`, `agents/`, `commands/`, `skills/`, `hooks/`), so a template never becomes this repository's own configuration.
- Git tracks only `seed.json`, `README.md`, `sources/` and `rules/`.
  `rules/` holds the path-scoped rules for work in this repository; it is live project configuration, not a seed.
  Everything else here (local settings, the message inbox, run evidence, worktrees) belongs to one machine and stays untracked.

Keep credentials, machine inventories and private path lists out of `sources/`.
Seeding is one-way, from this repository to a station.

## Setup and drift check

From the repository root, inspect the proposed station changes first:

```bash
python3 skills/agent-harness-configs-sync/scripts/seed.py plan --harness claude-code
```

After reviewing the plan, apply it, one element at a time where the plan shows a difference:

```bash
python3 skills/agent-harness-configs-sync/scripts/seed.py apply --harness claude-code --element "<element>"
```

`plan --harness claude-code --check` exits 1 when the station needs action and 0 when it is in parity.
`seed.py` never overwrites an existing `~/.claude/CLAUDE.md` that differs, and it merges only the named keys into `~/.claude/settings.json`.
