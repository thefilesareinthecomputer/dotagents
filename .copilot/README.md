# Copilot station sources

This folder holds the GitHub Copilot seed manifest and global instruction
template; the station spec is prose and lives in `docs/harnesses/`. Shared workflows stay in `skills/`, shared agent guidance
in `AGENTS.md`, shared agents and hooks in their root folders, and shared
harness contracts in `docs/harnesses/`.

- [SPEC-COPILOT.md](../docs/harnesses/SPEC-COPILOT.md): current station behavior, dated observations, and architecture.
- [sources/copilot-instructions.md](sources/copilot-instructions.md): non-overwriting global guidance pointer for `~/.copilot/copilot-instructions.md`.
- [seed.json](seed.json): native shared skills, the global guidance pointer, the existing four-key settings fragment, and explicit report-only rows.

## Source and local-state boundary

Keep credentials, session state, machine inventories, trust entries, private
paths, and local probe records outside committed sources. Deployable templates
live under `sources/`, never at top-level native loader paths such as
`settings.json`, `copilot-instructions.md`, `hooks/`, or `agents/`.

Copilot discovers `~/.agents/skills/` natively and reads repository `AGENTS.md`
files, so neither is copied. This baseline does not install custom agents,
hooks, MCP registrations, persistent tool grants, or project trust. Those
surfaces need native architecture and behavior verification before activation.

## Baseline setup

From the repository root, inspect the proposed station changes first:

```bash
python3 skills/agent-harness-configs-sync/scripts/seed.py plan --harness copilot
python3 skills/agent-harness-configs-sync/scripts/harness_probe.py
```

Review the plan and diffs, then apply on approval:

```bash
python3 skills/agent-harness-configs-sync/scripts/seed.py apply --harness copilot
```

Re-run `seed.py plan --harness copilot --check` afterward to confirm parity.
The settings merge touches only its four named keys. The global instruction
file is created only when absent; differing local instructions remain for you
to reconcile. Config values and private paths in a local plan are local output,
not material for reviews or commits.
