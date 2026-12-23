# Hook mode guide

Before the first hook edit in a session, read the
[shared tooling standard](../../../../lib/standards/tooling.md), including
[T11 on purpose and radius](../../../../lib/standards/tooling.md#t11-purpose-and-radius),
the [access-control standard](../../../../lib/standards/access-control.md),
and the [hook standard](standard.md). Git hooks belong to `sanitize`.
Use [commands.md](commands.md) for flags, results, replay and audit order.

## New or changed hook

Run these steps once, in order, from the repo root. `NAME` is the manifest
script including its extension. For a replacement, first read
`hooks-archive/RETIRED.md` for why the previous hook was retired.

1. Run `python3 skills/tool-design/scripts/check_hooks.py neighbors NAME`. For
   a new hook, check a peer on the same binding. Check helper callers and
   neighboring messages, and resolve conflicts before coding.
2. Define bindings and the H2 contract in `hooks/manifest.json`. Add passing
   and refused fixtures per reason. Never mark a new hook pending. Run
   `python3 skills/tool-design/scripts/check_hooks.py check --hook NAME`.
3. Verify each event against real payloads or the harness schema (H5). Scrub
   private data and label documentation-derived fields. Never use paid probes.
4. Implement H3 through H7 with the shared failure and shell helpers. Keep
   within the hook time budget.
5. Stage with `tests/hook_stage.py`. Run H8 tests including failure and 300 KB
   cases with both Python interpreters (`python3` and `/usr/bin/python3`) and
   Bash 3.2 for shell hooks. For shell guards follow H8.3 for replay scope,
   timing and notice. Keep the real command corpus local and delete it with
   `build_corpus.py --delete` after measurement.
6. Update any affected messages, specs and docs (T4.3).
7. Run `python3 skills/tool-design/scripts/check_hooks.py check` across
   neighbors. Fix failures in scope, then repeat the affected suite and full
   check once. Report remaining failures. Pending hooks lack fixture coverage.
8. Follow H9 for authorized installation. Preview with
   `bash sync-hooks.sh --check` and inspect every change. Never seed a failing
   hook or wire a harness without its own test. Commit after successful
   installation. Verify each reason in the current session and record the
   next-day log check and any record-only transition date in `tasks/handoff.md`.

For an audit, follow the
[pending and retirement procedure](commands.md#auditing-the-hooks).
Retirement requires the user's approval.
