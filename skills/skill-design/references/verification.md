# Verification for skill scripts and descriptions

- [Trigger evaluation](#trigger-evaluation)
- [Testing executable skills](#testing-executable-skills)

Commands that start with `skills/` run from the repo root. Other script paths are skill-relative.
See [behavior and performance](evals.md) for paired trials.

## Trigger evaluation

Preview costs with `--dry-run` before spending. An A/B run temporarily changes
the installed description. Use an idle test installation with the intended peers
visible and check that it points to the files under test. If interrupted, automatic
recovery only replaces a recognized variant. Reconcile any conflicting edit with
the reported backup before retrying. Manual-only examples are excluded.

**Trigger evals run on `scripts/trigger_eval.py`, which measures what a real
session does.** For each case it runs `claude -p` on the local machine, with the skill as
installed (run the repo-root `sync-skills.sh` first for a new one, which links it into
`~/.claude/skills`), in a fresh git project, six probes at a time (`--jobs`), and scores
the result. It needs the `claude` CLI signed in, and macOS or Linux:

- **The fixture.** A skill whose cases name files (`tasks/SPEC-X.md`, a vault, a
  board) ships invented stand-ins under `evals/fixture/`, mirroring the real layout;
  every probe's project is seeded from it. A fixture may not hold `.claude/`,
  `.mcp.json` or symlinks.
- **Scoring at the commit point**, main thread only. A Skill call naming the skill,
  or a Read of its `SKILL.md`, is a hit. A Skill call naming another skill, the
  first Agent/Task/Edit/Write call, an answer with no tool, or 8 exploring calls is
  a miss. Bash, Read, Glob and Grep before that are exploration. Each run records
  its verdict, reason and tool sequence, so a failure explains itself.
- **The model is pinned** to a full ID (`claude-sonnet-5-5`), and a probe that
  reports another model stops the run.

Usage, from the repo root:

    python3 skills/skill-design/scripts/trigger_eval.py skills/<name>       # 3 runs per case
    python3 skills/skill-design/scripts/trigger_ab.py <name> --dry-run      # A/B call count

`--description` writes a variant into the skill's `SKILL.md` for the run and restores
the file afterwards; `trigger_ab.py` uses it for the old and new variants, and skips a
skill whose description matches the committed one. A run takes minutes, so start it
with the Bash tool's `run_in_background` in the guarded form the `background_guard`
hook requires: `python3 ~/.claude/hooks/procguard.py --timeout 1800 -- python3 ...`.

The plugin's `run_eval.py` registered a renamed command copy and scored only the
first tool call, so a model that looked around first, or saw the real skill
installed beside the copy, scored a miss. Results recorded with it before
2026-11-22, waivers included, are re-measured rather than trusted.

- **Two eval concerns, two schemas. Name each file for its consumer:**

  | File | Shape | Read by |
  |---|---|---|
  | `evals/triggers.json` | flat JSON list of `{query, should_trigger}` | `trigger_eval.py`, `trigger_ab.py` |
  | `evals/evals.json` | `{skill_name, evals[].{id, prompt, expected_output, expectations}}` (the shape in the plugin's `references/schemas.md`) | the plugin's `aggregate_benchmark.py` |

  Use `scripts/check_eval_coverage.py` to catch files whose names and schemas disagree.
  Start with behavior for complex skills. Measure routing separately for model-invocable skills.
- **Extra keys in `triggers.json` are tolerated** - the runner indexes only
  `query` and `should_trigger`. So carry `name` and `why` per case; the rationale is what lets you
  tell a bad case from a real miss when one fails.
- Minimum 3 cases per skill, including at least one should-trigger and one
  should-NOT-trigger case (trigger precision matters as much as recall).
- Write evals BEFORE polishing prose on a new skill.
- **A/B test a changed description against its committed version.**
  `scripts/trigger_ab.py <skill>...` runs `trigger_eval.py` over the same cases on
  the committed description and the working-tree one, one after the other.
  It lists every case whose verdict flipped, and a regression exits 1.
  `--dry-run` prints the call count (cases x runs x 2), and `--runs 3` settles a flip
  seen at the default of one run.
  Run it in the background, in the guarded form above.
- `tests/` (does the code work) sits alongside `evals/` (does the skill fire and
  behave). Report them separately. Follow the [completion gate](completion.md) for deferred live trials. See the test
  convention below for what a skill shipping executable code owes.
- **A new skill has no committed description to compare**, so run
  `trigger_eval.py` on it directly. Each case costs one `claude -p` per run, stopped
  as soon as the case is decided: a 20-case set at 3 runs is 60 short probes. Run
  it in the background, in the guarded form above.
- **A recall waiver needs evidence from this runner.** Read each failing run's tool
  sequence first: a fixture the case needs, or a description gap, explains most
  misses. Only a precondition no fixture can stand in for (a live database, a
  running service) is validated in vivo, with the user waiving the gate explicitly.

## Testing executable skills

A skill that ships anything runnable - a script, a linter, a checker, an engine -
owes tests, at every level that practically applies to it:

- **Unit** - the pure logic, especially any function whose output other parts key
  on. Canonicalization, parsing, classification and merge rules earn cases with
  both ordinary and edge inputs.
- **Integration** - the parts that meet something real: files written and read
  back, a database rebuilt, a subprocess driven. Redirect any module-level paths
  at a temporary directory so a test run can never touch real data.
- **End to end** - drive the actual entry point the way a user does, through the
  CLI surface rather than the internals, and assert the observable result. For
  anything that regenerates a file, assert idempotence: running twice produces
  identical bytes. Skipping this level is how a suite passes while the command
  itself is broken.
- **Lifecycle** - a skill that starts processes replays each exit with real
  processes and fakes tagged with a uuid token: a timeout, the parent SIGKILLed,
  SIGTERM and SIGHUP. It asserts that no tagged process survives, per
  `references/process-lifecycle.md`.

Stdlib `unittest`, runnable with a plain `python3 -m unittest discover -s tests`,
matching the other script-bearing skills. A skill that ships no executable code
owes evals only.

Design suites to run in seconds. A large suite should finish in under a minute.
Document exceptions at the top of the file. Shared fixtures
are built once, logic is tested in-process before any subprocess run, slow
independent cases run in parallel, and nothing sleeps or repeats an identical
call. Every check has a test showing it fail on bad input. The full rules are
the user-level `tests.md` rule seeded from `.claude/sources/rules/tests.md`;
`references/test-speed.md` has the causes of slow suites found in this repo, how
to find them and the fix for each. `python3 tests/run_all.py` runs every suite.

Scripts have no silent failure and their refusals name a working remedy (T1 and
T2 in [the shared standard](../../../lib/standards/tooling.md); `cli-design` section 5 for programs with flags). The skill's own text says what the operator
does on each exit code of every script it tells them to run: which refusals an
edit fixes and earn one retry, which go to the user, and which mean rerun.

Tests, fixtures, evals and examples use invented stand-ins for people: a role
such as `example-user` or `reviewer-a`, never a person's name, a common first
name included, since a names check cannot tell an example from a real person.

Tests are written against the behavior the code should have. When a test fails,
decide which is wrong before editing either - a test encoding a mistaken
expectation gets fixed, a defect in the code gets fixed in the code, and saying
which one it was is part of reporting the work.
