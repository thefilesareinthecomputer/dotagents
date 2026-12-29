# Antigravity station sources (`.antigravity/`)

This folder holds the Antigravity CLI (`agy`) seed manifest and seed templates;
the station spec is prose and lives in `docs/harnesses/`. Shared workflows stay in `skills/`, shared agent guidance in
`AGENTS.md`, shared hooks in `hooks/`, and shared harness contracts in `docs/harnesses/`.

- [SPEC-ANTIGRAVITY.md](../docs/harnesses/SPEC-ANTIGRAVITY.md): customization contracts checked against `agy 1.5.31` built-in docs, plus dated station observations and architecture.
- [seed.json](seed.json): machine-readable seeding table read by `seed.py` (skills pointer, non-overwriting global guidance pointer, translated Antigravity subagents under `~/.gemini/config/agents/`, its own `sources/statusline.sh`, and `statusLine` + doc-derived/unprobed `permissions` fragment).
- [sources/AGENTS.md](sources/AGENTS.md): explicit shared-guidance pointer template for `~/.gemini/config/AGENTS.md`.
- [sources/settings.json](sources/settings.json): seeded `statusLine` and doc-derived (unprobed) Deny > Ask > Allow `permissions` fragment for `~/.gemini/antigravity-cli/settings.json` (`deny`/`ask` unioned, `allow` replaced whole).
- [sources/skills.json](sources/skills.json): illustrative manual `skills.json` template (`~/.agents/skills`); `seed.py` writes the resolved absolute path directly via `json-entries`.

## Source and local-state boundary

Keep machine inventories, auth state, credentials, private path lists, and local
probe records outside committed sources. All deployable seed templates live
under `sources/`, never at top-level native loader paths (`settings.json`,
`hooks.json`, `AGENTS.md`, `rules/`, `agents/`), matching the convention across
harness dot-folders (`.claude/`, `.codex/`, `.copilot/` and `.antigravity/`).

Shared sources remain `skills/`, `agents/`, `hooks/`, `docs/`, `kb/`, and `lib/`.
Harness dot-folders adapt and seed those shared sources without duplicating
shared policy.

## Baseline setup

From the repository root, inspect the proposed station changes first:

```bash
python3 skills/agent-harness-configs-sync/scripts/seed.py plan --harness antigravity
python3 skills/agent-harness-configs-sync/scripts/harness_probe.py
```

Review the plan and diffs, then apply on approval:

```bash
python3 skills/agent-harness-configs-sync/scripts/seed.py apply --harness antigravity
```

Re-run `seed.py plan --harness antigravity --check` afterward to confirm parity.
Inside any workspace, `agy` automatically discovers `.agents/` (or `.agent/`,
`_agents/`, `_agent/`) walking up from CWD to the repo root, plus global
`~/.gemini/config/`.
