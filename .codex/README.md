# Codex station sources

This folder holds the Codex seed manifest and seed templates; the station spec is
prose and lives in `docs/harnesses/`. Shared workflows stay in `skills/`, shared
agent guidance in `AGENTS.md`, and shared harness contracts in `docs/harnesses/`.

- [SPEC-CODEX.md](../docs/harnesses/SPEC-CODEX.md): dated observations of station behavior.
- [sources/AGENTS.md](sources/AGENTS.md): explicit shared-guidance pointer template.
- [seed.json](seed.json): privacy settings, shared guidance, rules, hooks and translated personal roles.

From the repository root, inspect the proposed station changes with:

```sh
python3 skills/agent-harness-configs-sync/scripts/seed.py plan --harness codex
```

Review the plan before applying station settings. This source migration does not
apply them. Never copy a complete user config, authentication state, plugin state,
or project trust into this folder. No executable project config is added here.

## Local memory preferences

The seed leaves memory generation, recall and eligibility for chats using web search
or MCP tools to each Codex installation. See [Codex memory settings](../docs/harnesses/SPEC-CODEX.md#local-memory-preferences).
Keep generated memories out of this repository.

## Working progress

In a Codex TUI that offers them, select `task-progress` and `run-state` with
`/statusline`. Keep those near the front for narrow terminals. Task progress
appears when the agent publishes a checklist with `update_plan`. Shell commands
alone do not populate it. The compact counter is separate from the plan details.
This display preference stays local.

## Source and local-state boundary

Keep machine inventories, trust entries, credentials, private path lists and local
probe records outside committed sources. Future seed templates belong in a
subfolder such as sources/, never at native loader paths such as config.toml,
hooks.json, AGENTS.md, rules/ or agents/ at this folder's top level. Activating a
native project file is a separate, explicitly reviewed change.

Shared sources remain skills/, agents/, hooks/, docs/, kb/ and lib/. Harness
bindings adapt those sources without duplicating shared policy. Leave Claude's
existing root hook manifest and installer intact. Review and conference skills
are independent optional overlays, not dependencies of station seeding.

## Baseline setup

Native skill discovery requires no copy when this repository is at `~/.agents`.
The Rules seed creates `~/.codex/AGENTS.md` only when absent. It tells Codex to read
the shared instructions; it is not a native import directive. If an existing global
file differs, the plan reports the difference and leaves reconciliation to you.

After reviewing the local plan, apply the baseline from the repository root:

```sh
python3 skills/agent-harness-configs-sync/scripts/seed.py apply --harness codex
```

Check the same plan again for drift. Config values and private paths in a local
plan are local output; do not paste them into reviews or commit them. MCP registrations and project trust remain local.
The Subagents row generates personal TOML from the shared agent definitions, preserving
Codex's built-in worker by naming the shared role `general`. See the
[role and permission details](../docs/harnesses/SPEC-CODEX.md#shared-subagents). The station spec labels historical observations and unverified behavior.
