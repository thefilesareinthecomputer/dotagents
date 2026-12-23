---
name: cli-design
description: >-
  CLI design standard and checker - builds, extends and audits any CLI, command-line tool or
  shell or Python script with flags, for people, pipes and AI agents. Covers
  argument parsing, --help text, stdout and stderr, exit codes, errors and
  tracebacks, color, progress bars, prompts, --dry-run, --json and Ctrl-C.
  MUST be used before writing any new CLI or script that takes flags or arguments, however
  small - do not just write the script. MUST be used before editing a CLI, script, REPL, chat
  shell or TUI that hangs or prompts for input in CI, cron or a pipe, puts escape codes or
  junk in piped output, reports success when it failed, or dies or breaks the terminal on
  Ctrl-C - even when the fix looks obvious. Also when adding a subcommand, flag or output mode, making a tool non-interactive or
  callable by an agent, or reviewing a CLI before release. Other CI failures, packaging, library
  and HTTP API design, web UI and MCP servers belong elsewhere.
license: MIT
---

# CLI design

Follow the [shared tooling standard](../../lib/standards/tooling.md), including [T11 on purpose and radius](../../lib/standards/tooling.md#t11-purpose-and-radius) and the [CLI standard](references/standard.md).
Use this for command-line interfaces, including scripts and interactive shells.

## 1. Agree the contract

Before writing the parser, record the commands, side effects, inputs, output formats, exit codes,
noninteractive behavior, settings precedence and files written outside the requested paths.
Show the contract for new or changed behavior. Preserve existing callers unless the user approves a break.

## 2. Build to the standard

Use [interactive guidance](references/interactive.md) for prompts, shells and terminal interfaces.
Check destructive actions against section 8, recovery tools against section 14 and the repo README
against [R3](../../lib/standards/readme-rules.md). Follow [process lifecycle](../skill-design/references/process-lifecycle.md) for children.

## 3. Probe safely

Read the entry point first. Confirm unknown flags fail before any work and that help and version flags
cannot trigger actions. With no safe parser, report the risk and wait to probe until it is fixed.
Use only read-only calls for optional probes. Skip a bare invocation that opens a session or loads a model.

Run from the program directory. Replace the skill path, COMMAND and NAME with real values. Put probe options before `--`.

```text
python3 <skill-dir>/scripts/cli_probe.py -- COMMAND
python3 <skill-dir>/scripts/cli_probe.py --sub NAME --doc README.md -- COMMAND
```

See [probe options and limits](references/probe.md) for JSON, sandbox, terminal and strict checks.
Fix failures, explain retained warnings and identify skips. Exit 1 means a failed check, 2 a usage error,
and 130 an interruption. Test actual results, round trips, empty selections, refusals, prompts and dry runs by hand.

## 4. Cold-read the help

For a new CLI or on request, use `proofread cli <command>` where installed. Reuse the probe report.
Decide which findings warrant changes. Once the CLI is finished, apply lessons to the standard or probe
in one pass, testing any new check. Leave the completed review closed.

## 5. Report

Give the contract, probe results, cold-read findings, manual checks, gaps and any changes to this skill.
