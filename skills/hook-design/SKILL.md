---
name: hook-design
description: Hook design standard and checker - builds, changes, reviews and debugs agent hooks (PreToolUse guards, PostToolUse checks, Stop and SubagentStop gates, SessionStart and UserPromptSubmit notices) so each one is fail-closed, satisfiable, consistent with its neighbors and verified against real payloads. MUST be used before editing any file under hooks/ - a hook script, manifest entry or hook message - however small or obvious the fix looks; when a guard blocks legitimate work, two hooks contradict each other or give an agent opposite advice, a hook's message sends an agent round in circles, or a hook misses what it exists to catch; when seeding hooks to a station; and when auditing the hooks for health. Skills are skill-design, command-line programs are cli-design, and hand-editing one machine's settings.json hooks block without a repo manifest is update-config.
---

# Hook design

Before the first hook edit in a session, read the [shared tooling standard](../../lib/standards/tooling.md), including [T11 on purpose and radius](../../lib/standards/tooling.md#t11-purpose-and-radius)
and [hook standard](references/standard.md). Git hooks belong to sanitize.
Use the [command guide](references/commands.md) for flags, results, replay and audit order.

## New or changed hook

Run these steps once, in order, from the repo root. NAME is the manifest script including its extension.
For a replacement, first check `hooks-archive/RETIRED.md` for the reason the previous hook was retired.

1. Run `python3 skills/hook-design/scripts/check_hooks.py neighbors NAME`. For a new hook use a peer
   on the same binding. Check helper callers and neighboring messages. Resolve conflicts before coding.
2. Define bindings and the H2 contract in `hooks/manifest.json`. Add passing and refused fixtures per reason.
   Never mark a new hook pending. Run `python3 skills/hook-design/scripts/check_hooks.py check --hook NAME`.
3. Verify each event against real payloads or the harness schema (H5). Scrub private data and label
   documentation-derived fields. Never use paid probes.
4. Implement H3 through H7 with the shared failure and shell helpers. Keep within the hook budget.
5. Stage with `tests/hook_stage.py`. Run H8 tests including failure and 300 KB cases with both Python
   interpreters and Bash 3.2 for shell hooks. For shell guards follow H8.3 for replay scope, timing and notice. Keep the real
   command corpus local and delete it with `build_corpus.py --delete` after measurement.
6. Update any affected messages, specs and docs (T4.3).
7. Run `python3 skills/hook-design/scripts/check_hooks.py check` across neighbors. Fix failures in scope,
   then repeat the affected suite and full check once. Report remaining failures. Pending hooks lack fixture coverage.
8. Follow H9 for authorized installation. Preview with `bash sync-hooks.sh --check` and inspect every change.
   Never seed a failing hook or wire a harness without its own test. Commit after successful installation. Verify each reason in the current session
   and record the next-day log check and any record-only transition date in `tasks/handoff.md`.

For an audit, follow the [pending and retirement procedure](references/commands.md#auditing-the-hooks).
Retirement requires the user's approval.
