# Tests inside a slice

Adapted from the house `/test` command and agent-skills' `test-driven-development` (MIT, `LICENSE-agent-skills.md`).

## The rule above every other rule here

**Every test must prove that the script actually works, end to end, and add value.** It runs the real code the way a caller does, on real input, and checks the result a caller depends on. If the feature broke for a user, some test must fail.

A green suite proves nothing by itself. These do not count, however many pass:

- tests of internals so granular that the whole command can be broken while they stay green;
- tests that only restate the code (a helper returns what it was written to return, a constant equals itself);
- tests that pass on garbage output, or assert "no error" instead of the exact result.

Before a test is written, name the failure in real use that it would catch. A test that catches none is not written; one found in an existing suite is deleted.

Four ways a test passes whatever the code does (adapted from superpowers' `writing-good-tests.md`, MIT):

- **An expected value the code computed.** Expectations are literals or hand-checked fixtures, never the output of the code under test or its helpers.
- **A change detector.** A test that only a deliberate decision can fail (a constant's value, a message's exact wording, a private structure) sleeps through bugs; test the behavior that depends on the decision.
- **Text instead of behavior.** Asserting that a script or config contains a line proves the source is the source; run it on controlled input and assert its output, side effects or exit code.
- **A mock.** No mock unless the real dependency is slow or external, and no assertion on a mock: it proves the mock was present.

## The order

1. Write the test the slice's command runs, and see it fail for the missing behavior (`slices.py start` records that).
2. Write the least code that makes it pass.
3. `close` puts the slice's code back and requires the test to fail again, so a test that passes for another reason is caught.

## A bug

The first slice of a bug fix is the test that reproduces it, failing on the code as it is. A fix with no failing test behind it is a guess that happened to stop the symptom. `start` and `close` enforce the two halves: the command fails before the fix, and fails again with the fix taken out.

## Levels

Integration first, kept simple. A slice's test drives the behavior the way a caller does, against something real: a small fixture repo or folder, files written and read back, the command's real output. One test per behavior a caller would notice, not one per function.

- **Integration** is the default: the behavior through the code's real seams, in-process where the code allows, on one shared fixture built once.
- **End to end** once per behavior through the entry point a user drives. Anything that regenerates a file asserts idempotence (two runs, identical bytes): skipping that level is how a suite passes while the command is broken.
- **Unit** only for pure logic with many edge inputs that an integration test cannot reach cheaply, such as a parser's corner cases. A unit test that mirrors the code's structure is not written.

## Standards a slice meets

A slice that changes one of these names its checker in the acceptance command, beside its tests:

| Files | Checker |
|---|---|
| `hooks/` | `python3 skills/hook-design/scripts/check_hooks.py check` |
| a CLI or a script with flags | `python3 skills/cli-design/scripts/cli_probe.py -- <command>` |
| `skills/` | `python3 skills/skill-design/scripts/check_descriptions.py` |
| a web UI | `python3 skills/frontend-aesthetics/scripts/slop_check.py <files>` |

## When a test fails

Decide which side holds the mistake before editing either. A test that asserts the wrong expectation is fixed in the test; a defect is fixed in the code. The report says which it was.

Adapted from agent-skills' `debugging-and-error-recovery` (MIT):

- **Reproduce first.** Run the one failing test alone before changing anything; a fix for a failure not yet seen is a guess.
- **Localize.** An earlier slice's command that `close` reports broken was passing at its own close: `git bisect run <its command>` between that close and HEAD names the commit.
- **Fix where it starts, not where it shows.** Ask why the wrong value exists until you reach where it is made; a guard at the place it surfaces (a dedupe, a `try`, a default) hides the cause.
- **Logging added to find it comes out** before the slice commits.
