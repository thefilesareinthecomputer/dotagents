# The hook standard

What is particular to hooks. The rules every kind of tooling shares are in `../../../../lib/standards/tooling.md` and are not repeated here. A hook that allows, asks or refuses access also answers `../../../../lib/standards/access-control.md` (A1 to A7), which permission settings follow too.

## Contents

- H1. Placement
- H2. The contract
- H3. Failure endings
- H4. Messages and remedies
- H5. Payloads
- H6. Reading shell commands
- H7. Cost
- H8. Tests
- H9. Shipping and health

## H1. Placement

1. A hook lives in `hooks/`, one flat folder that mirrors the station's `~/.claude/hooks`; a hook's own data file lives beside it. Hooks are wired for Claude Code today; making them portable to other harnesses comes later, through `_input.py`.
2. A script is seeded only when a `manifest.json` names it, with its bindings. Shared helpers that are never wired sit in `hooks/` and start with `_` (`_fail.py`, `_require.sh`, `_input.py`, `_paths.py`); a helper a tool calls by name keeps that name (`procguard.py`).
3. A hook is wired only into a harness it has a test for.

## H2. The contract

Each manifest entry carries a `contract` object, the one place the hook's behavior is declared. `check_hooks.py` reads it, runs its fixtures, and cross-checks it against the hook's neighbors.

```json
{"script": "example_guard.py",
 "bindings": [{"event": "PreToolUse", "matcher": ["shell"], "timeout": 5}],
 "contract": {
   "kind": "guard",
   "threat": "honest-case: steers a well-meaning agent; a script file run by the agent is out of reach",
   "runs": ["main", "subagent", "headless", "probe"],
   "budget_ms": 150,
   "reasons": [
     {"id": "real-file-redirect",
      "message": "a shell redirect writes a real file",
      "remedy": "write the file with the Write or Edit tool",
      "refuse": {"tool_input": {"command": "echo x > notes.md"}},
      "pass": {"tool_input": {"command": "echo x > /tmp/example-out.txt"}}}]}}
```

1. `kind` is `guard` (it can refuse a call), `advisory` (it adds context, never a permission decision) or `notice` (it tells the user something at a session event).
2. `threat` says whom the hook steers and what is out of its reach, so a reviewer can tell a gap from a defect. A guard on agent behavior is honest-case unless it says otherwise: it steers a well-meaning agent and names the evasions it does not try to stop.
3. `runs` names where it runs: `main`, `subagent`, `headless`, `probe` (test probe sessions). Guards run everywhere; notices for a person run only where a person reads them, and exit silently on the probe marker `CLAUDE_HOOKS_PROBE`.
4. `budget_ms` is the hook's time budget per call (H7).
5. Each reason has an `id` (lowercase words and hyphens), the `message` it prints and the `remedy` it names. A guard's reason also carries a `refuse` fixture that triggers it and a `pass` fixture that is the remedy applied; a fixture is the part of the payload the hook reads, and `check_hooks.py` fills in the event and the first tool name of the binding's matcher class. A guard's reason with no passing remedy is an unsatisfiable rule (T3.2) and fails the check, unless its `remedy` is `"ask-user"`. A reason that applies to only some of the hook's events lists them in `events`; its fixtures are sent on those events only. A refusal is exit 2, a deny, a block, or an ask (a guard whose job is to ask the user). An advisory or notice hook's reasons carry no fixtures: they cannot refuse, so their behavior is tested in their own suite (H8).
6. `"record_only": true` marks a guard in its record-only phase (H5.3): `check_hooks.py` then expects its `refuse` fixtures to be let through. It is removed when the guard starts refusing.
7. A hook that predates this standard carries `"contract": "pending"` until it is brought to it. A new hook never does.

## H3. Failure endings

1. A hook that cannot finish its own work ends through the shared helper: `hooks/_fail.py` (`block`, `report`, `unread`) for Python, `hook_fail` from `hooks/_require.sh` for bash. A guard's error blocks with exit 2 and names the hook and the recovery step; an advisory or notice hook's error shows the user a `systemMessage` and is logged to the failure log.
2. A hook whose work does not apply to a call (another tool, no match) exits 0 in silence. That is documented behavior, not a failure.
3. A hook on Stop or SubagentStop never blocks when `stop_hook_active` is true; past that point it reports to the user instead (T3.7). A PreToolUse guard needs no such cap: each refusal answers a new call the agent chose, and the refusal's remedy (H4) is what ends the sequence.
4. A hook that cannot load its own helper still refuses (a guard) or still reports (any other kind), with its own message.
5. A module with a `str | None` annotation starts with `from __future__ import annotations` (T7.2), and a 3.11 module such as `tomllib` is imported inside a `try` that degrades. On stock macOS a hook that crashes on import exits 1, which the harness treats as a pass unless the handler is wired with `onFailure: block`, as `sync-hooks.sh` wires every PreToolUse handler; `tests/test_python_floor.py` catches the import-time cases, and a hook's fail-closed test covers the run-time ones. Stock 3.9's `compile()` segfaults on deeply nested source where `ast.parse` survives, so a hook that reads untrusted source walks the syntax tree and never compiles it.

## H4. Messages and remedies

1. One message per reason id, leading with the cause and the offending token, then the remedy (T2.1, T2.3). The hook never prints one shared paragraph for every reason.
2. A remedy that names a path names the real one: a session's own scratch folder is printed with its resolved path, not a pattern the agent must fill in.
3. Every remedy passes the hook itself and every neighbor on the same event and matcher (T4.4). `check_hooks.py` proves it by running each remedy fixture through all of them.
4. A message never invites a rephrase of the refused action (T3.3).
5. An advisory hook returns `additionalContext`, never a permission decision; a PreToolUse `allow` is a verdict the harness acts on.

## H5. Payloads

1. Hook input is harness-specific: a script reads it through `hooks/_input.py`, or its manifest marks it as tested for one harness only.
2. Fixtures are cut from a captured payload of the harness version the station runs, scrubbed of private values (T5.1). A field read from documentation only is labeled as such until a capture confirms it.
3. A hook on an event or field no existing hook reads ships record-only first: it logs the decision it would make and blocks nothing, and it starts blocking only after its log has been read against real traffic.
4. A guard logs each refusal with its reason id to `agent-hooks/<hook>.log` under the state folder, without payload text, so its block rate and false blocks can be counted. A shell guard calls `hook_decision` from `hooks/_require.sh`, which also trims the log (T3.6).

## H6. Reading shell commands

1. A hook that reads a shell command uses the shared helpers in `hooks/` for splitting, quoting, heredocs and redirect targets; it does not add its own heredoc regex or separator split. Several hooks reading the same command differently is how they come to disagree.
2. A heredoc body fed to a program that is not a shell (`python3 - <<EOF`, `git commit -F -`) is that program's data, not shell text: no trigger, redirect or copy check reads it. A body fed to `bash`, `sh`, `eval` or `source` is shell text, and so is a body whose program pipes it on, hands it to `xargs`, or sits after a command substitution, and one given to a git subcommand that does not read a message. With an unquoted delimiter the shell expands the body first, so a `$( )` or backtick in it runs: that body is read as shell too.
3. Regexes in shell hooks are plain POSIX ERE plus `\b`; a distinctive multi-word phrase beats a clever construct. An unsupported construct fails by not matching, so the hook looks healthy while detecting nothing. The Bash tool's `grep` is ugrep, a script started from it finds BSD grep, and a seeded hook meets BSD or GNU grep; check `grep --version` before concluding a matching bug is in the pattern.
4. Payload text never passes through a shell string operation (T10.2): a bash `${var//...}` over the incoming text is quadratic in its size, which is how one hook ran for hours on a large write while the harness's 5-second budget silently skipped it. Text goes from `jq` straight into the matching command, or the hook is Python.

## H7. Cost

1. A hook runs on every matching call, so its contract states `budget_ms`, and its suite measures the median over real fixtures against it.
2. Prefer one interpreter start to a chain of small programs: each `jq`, `perl`, `sed` and `grep` start adds to every call of every session.
3. A hook that starts a process follows the lifecycle standard (T8.2); a child meant to outlive the hook runs under `procguard.py --detached` with a time limit.

## H8. Tests

1. Tests run a hook as a station holds it: staged flat with `skills/` beside it by `tests/hook_stage.py`, from `tests/station-hooks/test-<name>.py` or `.sh`.
2. Each reason has its refused fixture and its passing remedy as cases; the fail-closed case forces the hook's own error and asserts the block or the visible message; a 300 KB payload runs under 2 seconds.
3. A shell guard is replayed against a corpus of real commands from session transcripts (`hook_replay.py`), with expected verdicts, once per change to what it matches: on the final diff, after the review's fixes are in, against the seeded version with `--compare`. Its output is read before anything else runs, and it is not run again because a later edit touched the guard; that edit's own cases go in the suite. A replay of 14 days holds a laptop's CPU for about 15 minutes, so the user is told before it starts. The corpus stays in the station's state folder.
4. Suites pass on `/usr/bin/python3` (3.9) and stock bash 3.2 (T7.2, T9.4).

## H9. Shipping and health

1. Shipping is `check_hooks.py check`, then `bash sync-hooks.sh --check`, read, then `bash sync-hooks.sh`; `--check` writes nothing.
2. After seeding, one case of each reason is reproduced live and its result read where the harness shows it.
3. The day after a hook ships or changes, its decision log is read; a false block is fixed at its cause, with a test.
4. Adding or changing a hook runs `check_hooks.py check` over every hook, not only the changed one, so a neighbor's remedies also run through the changed hook and a new rule that contradicts an old one fails before it is seeded.
5. A hook with no job left is retired with the user's yes: its manifest entry, its seeded copy and its wiring go together.
