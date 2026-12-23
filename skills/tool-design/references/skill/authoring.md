# Choosing and editing a skill, command, subagent or rule

Use the [shared standard](../../../../lib/standards/tooling.md) for general requirements.
For script calls, resolve `scripts/` from the skill directory. Repository paths start at the repo root.

## Subagents (agents/*.md)

Only `name` + `description` required. Recognized fields (2026-07):
`tools`, `disallowedTools`, `model` (sonnet/opus/haiku/fable/full-id/inherit),
`permissionMode` (camelCase), `maxTurns`, `skills`, `mcpServers`, `hooks`,
`memory`, `background`, `effort`, `isolation`, `color`, `initialPrompt`.

- Omitting `tools` inherits EVERYTHING including MCP; advisory/read-only
  agents need an explicit read-only allowlist (capability gates behavior,
  prose does not).
- Choose a subagent for isolation or tool restriction; choose a skill for a
  reusable workflow in the main context.

## Commands (commands/*.md)

Slash commands are merged into skills (Claude Code 2.1): same frontmatter
dialect. A command is the right shape when invocation should be explicit and
argument-driven (`argument-hint`).

## Rules and hooks (placement guidance)

- CLAUDE.md: session-constant facts only, keep under ~200 lines.
- Put multi-step procedures in skills.
- Path-scoped guidance: `.claude/rules/*.md` with `paths:` globs.
- Enforcement belongs in PreToolUse hooks or the permission system, never in
  prose; hook exit code 2 blocks, exit 1 does NOT (documented footgun). Building
  or changing a hook is `tool-design` hook mode's procedure and standard.
- **Never write a bare hook invocation into a skill.** A hook reads its payload
  from stdin, so `python3 ~/.claude/hooks/x.py` with nothing piped blocks until
  the tool timeout kills it. The agent then reports a script defect that does not
  exist. Where a skill needs to confirm what a hook enforces, check the invariant
  directly with a few lines of shell, or pipe the payload the harness would send:
  `echo '{"tool_input":{"file_path":"..."}}' | python3 ~/.claude/hooks/x.py`.
- **Any command a skill prescribes against a script it does not own carries
  `timeout`.** A hang then fails in seconds and names itself, instead of
  consuming the whole tool budget and looking like a broken tool.
- **Anything that starts a process or loads a model follows
  `references/process-lifecycle.md` (T8.1, T8.2).** That covers agent CLIs, model runners,
  shells, servers and background work. Each one spawns through a byte-identical
  copy of `scripts/procguard.py`, so every child has a time limit, its whole
  process group stops on every exit path, and models are released.
  `scripts/check_spawns.py` lints each spawn site; the repo's
  `tests/test_procguard_copies.py` keeps the copies byte-identical.

## Editing existing skills

Preserve existing commands, flags, output shapes, file contracts and evals.
Check other callers before changing a public interface. If compatibility would
require keeping obsolete behavior, explain the tradeoff and ask for approval
before a breaking change. Document approved breaks where callers will see them.
Apply the [completion gate](completion.md) to edits and new skills.

Write steps in execution order. Identify independent work and where its results
join. For retries and growing records, use T3 in the shared standard. Reread
the entire procedure after an edit to catch contradictions.

## Self-improving skills

A skill whose standard is applied to targets, or that checks targets against another skill's standard, learns from each run in one direction only: findings about the standard are noted during the run and applied in one final pass, after the target is done, which reopens nothing and starts no further check. `references/self-improving-skills.md` has the pattern, how to wire it into a skill, and its failure modes.

## Anti-patterns

- Renaming a skill other tooling invokes by name (breaks the reference graph).
- Descriptions that summarize behavior but list no firing conditions.
- Stuffing procedures into CLAUDE.md or enforcement into prose.
- A subagent with default (inherited) tools doing advisory-only work.
- Custom top-level frontmatter keys instead of `metadata:`.
- Hand-maintained `Version:` / `Last modified:` lines on a skill - git is the
  version history.
- **Overfitting a skill to the incident that prompted it.** A lesson learned on
  one project arrives with that project's vocabulary attached. Encode the
  principle with generic examples; put the domain-specific examples in the
  project's own CLAUDE.md. Before committing an edit, grep the skill for the
  triggering project's product names, file names and lifted phrases.
