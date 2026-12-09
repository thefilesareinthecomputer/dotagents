# tests/

This directory is for tests that don't belong to any single skill - station-wide
hooks, cross-cutting behavior, and other infrastructure shared across `~/.agents`.

Tests for an individual skill live inside that skill's own directory
(`skills/<name>/tests/`), next to the code they cover, and travel with it.
Nothing skill-specific belongs here.

## Running every suite

`run_all.py` runs every suite in the repo and reports each one's result and time.
A suite is each folder named `tests` and each file in `station-hooks/`.

```bash
python3 tests/run_all.py                    # every suite, in parallel
python3 tests/run_all.py --serial           # one at a time, for timing; marks suites over 60 s
python3 tests/run_all.py --only kg          # suites whose name contains "kg"
python3 tests/run_all.py --only tests       # exactly the suite named "tests"
python3 tests/run_all.py --list             # each suite and its command
python3 tests/run_all.py --failures-only    # only what failed, every failing case named; full log on disk
python3 tests/run_all.py --skip-missing     # report a suite as SKIP when the environment it needs is absent
```

It exits 0 when no suite failed and 1 when any did.
A folder that finds no tests fails, because an empty suite proves nothing.
To make a slow suite fast, follow `skills/skill-authoring/references/test-speed.md`.
Read a run through its own summary: the `test_output_guard.py` hook refuses a test run piped into `tail`, `grep` and other filters that can drop the failures.
No suite here needs an environment of its own: every suite runs on the standard library, and `PYTEST_SUITES` in `run_all.py`, the table of suites that run under a project's own `.venv`, is empty.

Current contents:
- `station-hooks/` - tests for the PreToolUse/SessionStart hooks seeded onto
  each machine per [`SPEC-CLAUDE-CODE.md`](../specs/claude-code/SPEC-CLAUDE-CODE.md) (e.g. `guard-rm.sh`,
  `deny-bash-file-writes.sh`), not owned by any one skill. The cross-harness
  scripts live in the repository's `hooks/`, whose own `tests/` covers the
  shared input reader against captured hook events. Claude Code's hooks live in
  `hooks/claude-code/`.

  Each suite runs against the repository copy by default - `hooks/<script>` or
  `hooks/claude-code/<script>`, resolved from the test file's own location and run
  from a station-shaped stage that `tests/hook_stage.py` builds (a flat copy of the
  seeder's file list, `skills/` linked beside it, because the scripts find their
  helpers in their own folder) - so a fresh clone with no station hooks installed passes, and a hook change is
  tested where it is written. To test a station's installed copy instead, set
  `HOOK_UNDER_TEST=~/.claude/hooks/<script>` (`PRE_UNDER_TEST` and
  `POST_UNDER_TEST` for the no-meta-commentary pair). Run them all with
  `python3 tests/run_all.py --only station-hooks`.
- `run_all.py` and its tests, `test_run_all.py`.
- Repo-wide checks: `test_one_rule_source.py`, `test_procguard_copies.py`, `test_published_set_hygiene.py`,
  `test_python_floor.py`, `test_repo_lib.py`, `test_spawn_lint.py`.
