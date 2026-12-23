---
name: tool-design
description: >-
  Tooling design standards and checkers for skills, hooks and CLIs (formerly
  skill-design, hook-design and cli-design). MUST be used before editing any
  file under hooks/ (hook scripts, manifests, messages) or fixing a misfiring
  or contradicting hook; before writing or editing any CLI, shell/Python
  script with flags, REPL or TUI (help text, stdout/stderr, exit codes,
  --dry-run, --json, Ctrl-C, hangs in pipes or CI); and when authoring,
  auditing or debugging skills, commands, subagents, rules, frontmatter,
  triggers or evals. Opens only the matching kind's references (skill, hook
  or cli) on demand. Excludes web UI (frontend-aesthetics), solution docs or
  ADRs (kb), prose-only proofreading (proofread), HTTP APIs, MCP servers,
  git hooks (sanitize) and general application-code logic.
license: MIT
argument-hint: "[skill|hook|cli] <target path or task>"
---

# Tool design

Design standards and deterministic checkers for this repo's three tooling
surfaces: **skills**, **hooks**, and **CLIs**. This file is an index only.
Open only the shared standard and the single kind guide you need for the task.

## Shared standards (read once per session)

- [Tooling standard](../../lib/standards/tooling.md) - rules shared by skills,
  hooks and CLIs, including [T11 on purpose and radius](../../lib/standards/tooling.md#t11-purpose-and-radius).
- [Access-control standard](../../lib/standards/access-control.md) - rules
  shared by hooks and permission settings (A1 to A7).
- [README standard](../../lib/standards/readme-rules.md) - R3 CLI section
  rules for any repo that ships a command-line program.

## Choose one mode and open its guide

| Mode | Use when | Open only | Main checkers (`scripts/`) |
|---|---|---|---|
| **skill** | Creating, editing, auditing or debugging a skill, command, subagent, rule, frontmatter or eval | [references/skill/guide.md](references/skill/guide.md) | `check_descriptions.py`, `check_spawns.py`, `check_portable.py`, `check_eval_coverage.py`, `trigger_eval.py`, `trigger_ab.py` |
| **hook** | Writing, changing, debugging, seeding or auditing any file under `hooks/` or `hooks/manifest.json` | [references/hook/guide.md](references/hook/guide.md) | `check_hooks.py`, `build_corpus.py`, `hook_replay.py` |
| **cli** | Writing, extending or auditing any CLI, script with flags, REPL or TUI | [references/cli/guide.md](references/cli/guide.md) | `cli_probe.py` |

Do not open another kind's reference folder unless your change crosses both
kinds (for example, a skill shipping a CLI script with flags).

## Quick checks from the repo root

```sh
# Skill checks
python3 skills/tool-design/scripts/check_descriptions.py skills/<name>/SKILL.md
python3 skills/tool-design/scripts/check_spawns.py skills/<name>
python3 skills/tool-design/scripts/check_portable.py skills/<name>/scripts
python3 skills/tool-design/scripts/check_eval_coverage.py

# Hook checks
python3 skills/tool-design/scripts/check_hooks.py neighbors <script>
python3 skills/tool-design/scripts/check_hooks.py check

# CLI probe
python3 skills/tool-design/scripts/cli_probe.py -- <command>
```

## Boundaries

- Preserve existing names, commands, flags, output formats and evals unless
  the user approves a breaking change.
- Git hooks belong to `sanitize`; hand-editing one machine's `settings.json`
  outside a repo manifest belongs to `agent-harness-configs-sync`.
- Never invoke a hook script without a payload.
- Run paid live trigger evals only when the user authorizes model calls.
