# Running the CLI probe

EXECUTE the probe; do not read it to learn the rules.

```
python3 scripts/cli_probe.py -- COMMAND [ARGS...]
python3 scripts/cli_probe.py --sub init --sub run -- COMMAND
python3 scripts/cli_probe.py --no-args --json-args 'list --json' -- COMMAND
python3 scripts/cli_probe.py --sub plan --sub apply --doc SKILL.md -- python3 tool.py
```

`scripts/cli_probe.py` is relative to the `tool-design` skill directory; call it by its full path from wherever the program lives. It needs `python3` and the `procguard.py` beside it.
The probe's own options go before `--`.
One check runs the program on a pseudo-terminal, a stand-in that makes the program believe it is writing to a real terminal. Windows has none, so the check is skipped there.
`COMMAND` is everything after `--`: a program on `PATH`, a path to one, or an interpreter and a script (`-- python3 tool.py`). The probe exits 2 when it cannot find the first word; a missing script after a found interpreter shows up as failed checks instead.

**Before the first probe, confirm the program parses its arguments.** A script with no argument parser may do its real work when called with `--help` or an unknown flag. Read its entry point first. A parser is anything that rejects an unknown flag before the work starts: `argparse`, `getopts`, a command framework, or a hand-written check. When there is none, that is the first finding, and the probe waits until one exists. Check too that `-h` and `--version` either mean help and version or are not defined: a program where `-h` means "host" or "halt" would act on the probe's call.

By default the probe makes five calls, each with stdin at end-of-file and a 10-second limit: `--help`, `-h`, `--version`, one unknown flag, and `--help` once more on a pseudo-terminal with `NO_COLOR=1` (skipped when the first `--help` never returned or no pseudo-terminal exists). It removes `NO_COLOR`, `FORCE_COLOR` and `CLICOLOR_FORCE` from the environment for the other four.

| Option | Effect | Use when |
|---|---|---|
| `--sub NAME` | Also runs `COMMAND NAME --help`, and once `COMMAND <unknown> --help` to see the valid names listed; warns when the top-level help does not list NAME with a line on what it does | The program has subcommands; repeat per subcommand |
| `--sandbox` | Also runs each help call under macOS `sandbox-exec` with no network and no writes outside a scratch `$TMPDIR`; a help that then fails was doing work | Before release on macOS, and for any program an agent's sandbox runs; skipped elsewhere |
| `--doc PATH` | Reads PATH and runs nothing more: each long flag in its command lines must appear in the help or a `--sub` help. A command line is one that names the last word of COMMAND without its folder (`tool.py` for `-- python3 scripts/tool.py`). Repeat for more documents | The program ships a README or SKILL.md; pass every subcommand with `--sub` so table rows like `` `plan [--x]` `` count. A row that does not name the program only warns, since another program in the document may share the subcommand |
| `--no-args` | Also runs `COMMAND` exactly as given after `--` | That call changes nothing and starts nothing heavy |
| `--json-args 'ARGS'` | Also runs `COMMAND ARGS` and requires JSON on stdout | `ARGS` is a read-only call |
| `--timeout SECONDS` | Changes the limit for each call | The program is slow to start |
| `--strict` | Exits 1 on a warning too | Gating a release |
| `--json` | Writes the report as JSON | Another program reads it |

Skip `--no-args` for a session program whose bare call opens its prompt loop, loads a model or connects to a service. Read the entry point to see what a bare call with no terminal does. If it starts the session, record that as a finding against [interactive guidance](interactive.md) without running it.

Each line of the report is a status, a check name, and what was seen.

| Status | Meaning | Do |
|---|---|---|
| `FAIL` | A rule is broken | Fix it |
| `WARN` | A judgment call, such as no example in the help or no `-h` | Fix it, or say why it stands |
| `SKIP` | A check could not run: for `no-color`, no pseudo-terminal, or a `--help` that never returned, piped or there; for `doc-flags`, no help text came back; for `help-side-effects`, no `sandbox-exec` | Report it as not checked |
| `PASS` | The check held | Nothing |

With `--json` the statuses are lowercase, and the report has `command`, `results` and `summary`. Each result's `rule` is a section name in [the CLI standard](standard.md).
The probe exits 0 with no failures, 1 with a failure, 2 when it was called wrongly, and 130 on Ctrl-C.

The probe sees only the surface, and it is lenient where a rule needs judgment. It accepts any nonzero code for a usage error and notes when it is not 2. It does not test `TERM=dumb` or `--no-color`. It cannot check that a result is correct, that `--dry-run` matches the real run, that a destructive command asks first, or how a session program behaves once inside. Nor can it check that the names the program prints are accepted back, that an empty selection fails, or that a refusal names a working next step; check those by feeding the program its own output and a name it does not have. Check all of these by running the program, and say which ones were checked.
