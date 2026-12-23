# CLI mode guide

Follow the [shared tooling standard](../../../../lib/standards/tooling.md),
including [T11 on purpose and radius](../../../../lib/standards/tooling.md#t11-purpose-and-radius),
and the [CLI standard](standard.md). Use this for command-line interfaces,
scripts with flags, REPLs and terminal UIs.

## 1. Agree the contract

Before writing the parser, record the commands, side effects, inputs, output
formats, exit codes, non-interactive behavior, settings precedence and files
written outside the requested paths. Show the contract for new or changed
behavior. Preserve existing callers unless the user approves a break.

## 2. Build to the standard

Use [interactive.md](interactive.md) for prompts, shells and terminal
interfaces. Check destructive actions against section 8 of
[standard.md](standard.md), recovery tools against section 14 and the repo
README against [R3](../../../../lib/standards/readme-rules.md). Follow
[process-lifecycle.md](../skill/process-lifecycle.md) for child processes.

## 3. Probe safely

Read the entry point first. Confirm unknown flags fail before any work and that
`--help` and `--version` cannot trigger actions. With no safe parser, report
the risk and wait to probe until it is fixed. Use only read-only calls for
optional probes. Skip a bare invocation that opens a session or loads a model.

Run from the program directory. Put probe options before `--`:

```text
python3 skills/tool-design/scripts/cli_probe.py -- COMMAND
python3 skills/tool-design/scripts/cli_probe.py --sub NAME --doc README.md -- COMMAND
```

See [probe.md](probe.md) for JSON, sandbox, terminal and strict checks. Fix
failures, explain retained warnings and identify skips. Exit 1 means a failed
check, 2 a usage error, and 130 an interruption. Test actual results, round
trips, empty selections, refusals, prompts and dry runs by hand.

## 4. Cold-read the help

For a new CLI or on request, run `proofread cli <command>` where installed.
Reuse the probe report and decide which findings warrant changes. Once the CLI
is finished, apply lessons to the standard or probe in one pass, testing any
new check. Leave the completed review closed.

## 5. Report

Give the contract, probe results, cold-read findings, manual checks, gaps and
any changes to this skill.
