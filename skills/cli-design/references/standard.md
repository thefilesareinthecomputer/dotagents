# The command-line standard

Rules for a command-line program that people and other programs can both rely on.
The rules every kind of tooling shares (never fail open or silent, refusals with a working remedy, no unbounded loops, one truth, verified against reality) are in `../../../lib/standards/tooling.md`; the sections below are how they apply to a command line, and add what is particular to one.
Each rule carries a tag for how well it is supported; `sources.md` has the documents and dates.

| Tag | Meaning |
|---|---|
| `[clig]` | Command Line Interface Guidelines (clig.dev), a community guideline |
| `[posix]` `[gnu]` `[xdg]` `[no-color]` | The named standard or specification |
| `[practice]` | Widely done; no primary source was verified for it |
| `[house]` | Learned from building and operating command-line tools; not from a cited source |

A tag covers the sentence it follows.
Section names, without their numbers, match the `rule` field in `cli_probe.py` reports. The probe reports against sections 1, 3 to 7, 9, 10 and 15; the others are checked by hand.

## Contents

1. help
2. arguments
3. streams
4. exit-codes
5. errors
6. color
7. interactivity
8. destructive actions
9. robustness
10. machine-output
11. configuration
12. secrets
13. programs called by agents
14. resilience
15. consistency
16. sandboxed runs

## 1. help

- `--help` and `-h` print help to stdout and exit 0. `[gnu]` `[clig]`
- `--version` prints the name and version on its first line to stdout and exits 0. `[gnu]`
- Lead the help with one or two examples. `[clig]` The order that serves a reader with no context is what the program does, a synopsis, two or three examples, the options, then the exit codes. `[house]`
- A call that is missing a required argument prints short help: a description, an example, and a pointer to `--help`. `[clig]` It goes to stderr, because the call failed. `[practice]`
- A program with subcommands lists them when called bare, and each subcommand answers `--help`. `[practice]` The list gives each subcommand one line on what it does. `[house]`
- A subcommand that is not built yet is left out of the help, or listed as not built. `[house]`
- Help must not load the whole program. Parse arguments before heavy imports, network calls or model loads. `[house]`
- `--help` at any level prints help and does nothing else: it writes no file, reaches no network and never hands the call on to a child program, whose help would replace this one. `cli_probe.py --sandbox` checks the first two. `[house]`

## 2. arguments

- Prefer flags to positional arguments. `[clig]` One positional type is fine; two different ones are easy to swap. `[practice]`
- Every flag has a long form. `[gnu]` `[clig]` A short form is for flags used often. `[house]`
- Use the common names for common things: `-h/--help`, `--version`, `-q/--quiet`, `-d/--debug`, `-n/--dry-run`, `-f/--force`, `-o/--output`, `--json`, `--no-input`. `[clig]`
- `-v` is read as "verbose" by some tools and "version" by others, so use it with care. `[clig]` Spell out `--verbose` and `--version`. `[house]`
- Accept `--` as the end of options, and `-` for stdin or stdout where a file is expected. `[posix]`
- Reject an unknown flag. Never ignore it silently, and never guess. `[house]`
- Keep flags that others script against. Add a new flag instead of changing what an old one means. `[house]`

## 3. streams

- stdout carries the result: the thing a caller would pipe or save. `[clig]`
- stderr carries what is said about the run: messages, warnings, errors and logs. `[clig]` Progress and prompts go there too. `[practice]`
- A caller who redirects stdout to a file must still see errors, and the file must hold only the result. `[house]`
- Help and version that were asked for are results and go to stdout. Help shown because of a mistake goes to stderr. `[practice]`
- Exit quietly when the reader of a pipe goes away (`tool | head`). No stack trace for a broken pipe. `[practice]`

## 4. exit-codes

- 0 means the command did what was asked. Anything else means it did not. `[clig]`
- Use 2 for a usage error (bad flag, missing argument) and 1 for a failed run. `[practice]`
- Give a distinct code to each failure a caller would handle differently. `[clig]` List the codes in the help. `[practice]`
- Stay within 0 to 125. Shells use 126, 127 and 128 plus the signal number (130 for Ctrl-C, 143 for SIGTERM). `[practice]`
- The `sysexits.h` codes (64 to 78) are described as legacy by their own manual page; do not adopt them for a new tool. `[practice]`
- A partial success is a failure with its own code, and the message says what was done and what was not. `[house]`
- A selector that matches nothing (a name, a filter, a pattern) is a usage error, checked before any work starts, unless "nothing matched" is the documented answer, as in a search. An exit 0 with nothing done reads as success to every caller. `[house]`

## 5. errors

- An error says what went wrong, in the user's terms, and what to do next. `[clig]`
- Name the offending value: the flag, the path, the line. `[house]`
- For a mistyped command or flag, suggest the nearest match. Never run the suggestion without asking. `[clig]`
- A value outside a fixed set (a choice, a subcommand, a named item) is refused with the valid values listed, or with the command that lists them. `[practice]`
- A refusal says why, and what to do instead: the command that is allowed, the flag that opts in, or who has to approve. A bare "denied" leaves the caller guessing, and a guessing agent may try a worse route. `[house]`
- The next step an error names is one that works: the command exists, its flags exist, and it is allowed. It never routes around the rule that refused. `[house]`
- A stack trace is for an unexpected fault, with a line on how to report it. `[clig]` A usage error never shows one. `[house]`
- Put the most important line last, where a terminal leaves the eye. `[clig]`
- Debug detail goes behind `--verbose` or `--debug`, on stderr. `[practice]`
- Report only what happened. A step that was skipped is reported as skipped, never as done. `[house]`

## 6. color

- Color and other terminal codes are written only when the stream is a terminal. Check stdout and stderr separately. `[clig]`
- A `NO_COLOR` variable that is set and not empty turns color off, whatever its value. `[no-color]`
- Also turn color off for `TERM=dumb` and a `--no-color` flag. `[clig]`
- Color adds emphasis; it never carries the only copy of a fact. `[house]`

## 7. interactivity

- Prompt only when stdin is a terminal. `[clig]`
- Everything a prompt asks for can also be given by a flag. `--no-input` turns prompts off, and a missing value then fails with the flag to pass. `[clig]`
- With stdin closed or piped, the program returns. It never waits for input nobody can give. `[house]`
- Animations appear only on a terminal. `[clig]` That covers spinners, progress bars and any cursor movement. `[practice]`
- Use a pager only when the output is a terminal. `[clig]`

## 8. destructive actions

- Sort each command by effect: reads, writes, or destroys. Say so in its help. `[practice]`
- Offer `-n/--dry-run` on a command with real consequences. `[clig]` Offering it on anything that writes is the safer default. `[house]` Print what would change in the same form the real run reports. `[house]`
- Confirm before destroying. On a terminal, ask; without one, require `-f/--force`. `[clig]` Many tools also accept `--yes` for the same purpose. `[practice]`
- Scale the confirmation to the damage. For something that cannot be undone, have the user type the name of the thing. `[clig]`
- Write only where the user pointed or where the program's own directories are (section 11). `[house]`

## 9. robustness

- Validate input early. `[clig]` Validate all of it before changing anything. `[house]`
- Say something within about a tenth of a second, before any network call. `[clig]`
- Show progress for anything long. `[clig]` Say what is running and how to stop it. `[house]`
- Every network call and every child process has a time limit, and the limit can be set. `[clig]` `[house]`
- On Ctrl-C, stop at once, say so, and bound the cleanup. If cleanup can be long, say what a second Ctrl-C does. `[clig]`
- A program that starts children stops them on every exit: return, error, Ctrl-C, SIGTERM, SIGHUP. `[house]`
- Running the same command twice is safe. A command that regenerates a file writes identical bytes the second time. `[house]`
- Expect to start after a run that never cleaned up. `[clig]` Detect stale locks and temp files and recover. `[house]`

## 10. machine-output

- Offer `--json` wherever a program might read the result. `[clig]` Write one JSON value, or one JSON object per line for a stream. `[practice]`
- With `--json`, stdout holds nothing else: no banner, no progress, no color. `[house]`
- Treat the JSON shape as a contract. Add fields; never rename or remove one without a version change. `[practice]`
- Sort output that has no natural order, so two runs can be compared. `[house]`
- Write times as ISO 8601 in UTC, and sizes and counts as plain numbers. `[house]`
- Offer `--quiet` to drop everything but the result. `[clig]`

## 11. configuration

- Precedence, highest first: flags, environment variables, project config, user config, system config. `[clig]`
- User files follow the XDG directories: config in `$XDG_CONFIG_HOME` (default `~/.config`), data in `$XDG_DATA_HOME` (`~/.local/share`), state such as history and logs in `$XDG_STATE_HOME` (`~/.local/state`), cache in `$XDG_CACHE_HOME` (`~/.cache`). Create a missing directory with mode 0700. `[xdg]`
- Temporary files go under `$TMPDIR`. One variable, `<TOOL>_HOME`, moves all of the program's state, cache and locks at once, so a sandbox or a test can give it a folder of its own. `[house]`
- Environment variable names are uppercase letters, digits and underscores. `[clig]` They carry the program's prefix. `[practice]`
- Provide a command or flag that shows the settings in effect and where each came from. `[house]`
- Never edit a config file the program does not own without asking. `[clig]`

## 12. secrets

- Never take a secret as a flag value: it lands in the process list and the shell history. `[clig]`
- Avoid environment variables for secrets where a file, stdin or the system keychain will do. `[clig]`
- Never print a secret, in output, in an error, or with `--debug`. `[house]`

## 13. programs called by agents

No vendor or standards body has published guidance here; these rules come from practice and from 2025 to 2026 engineering write-ups. Treat them as `[practice]` and `[house]`.

- An agent is a caller with no terminal and no patience for a prompt. Sections 3, 7 and 10 are what it relies on.
- Bound the output. Cap a long result by default, and end it with a line naming the flag that returns the rest.
- An error names its fix as a command the caller can run next.
- Mark failures that are worth retrying apart from those that are not, by exit code or a field in the JSON.
- `--dry-run` output is structured, so a caller can check a plan before running it.
- Keep safety in the program. A rule that exists only in the documentation will be skipped by a caller that did not read it.
- A small local model learns a program from its first call, so that call (bare, or `--help`) lists the subcommands with one line and one example each. A model that cannot find them spends its turns guessing.
- When output shows paths relative to a folder, it names that folder once, so a caller passes the path back as shown instead of inventing an absolute one.
- A key or value the program does not know, in a flag or in a file it reads, is refused or warned about by name. A parser that ignores it lets a caller believe a typo worked.

## 14. resilience

These rules apply in full to a program people reach for when something is already wrong: a stop, a restore, a recovery or a health check. Other programs follow the ones that cost them little. `[house]`

- Find each dependency at run time, and test it under a time limit before relying on it. An interpreter, tool or library that is present but broken counts as missing, and so does an installer stub or store alias that opens a dialog instead of running. `[house]`
- When a dependency is missing or broken, try the next candidate. Then fall back to a smaller mode that still does the core job. Fail only when no mode can run, and name what to install. `[house]`
- A run in a fallback mode says so on stderr and in the JSON, such as a `mode` field, and lists what it did not check. `[house]`
- Keep optional work off the path to the core action. Slow scans, reports and lookups run after it or beside it, each with its own shorter limit. `[house]`
- An unexpected fault exits with its own code, distinct from an ordinary failure. The message says what was done and what was not, so a wrapper can retry or fall back. The traceback goes behind `--debug`. `[house]`
- After changing the state of the system, confirm the result by observing it, not by the return value of the call that made the change. A program whose job is safety confirms through a second, independent code path. `[house]`
- An installed program runs from its own copy, never from a source checkout or a link into one, so an update, a branch switch or a deleted folder cannot break it. `[house]`
- Install into a temporary folder, check it, then rename it into place, so an interrupted install leaves the old copy working. Record the version and a checksum for each file, and offer a check that reports drift from the source. `[house]`
- Find the program's own files from its real location or from a variable it names, never from the current folder or a fixed home path. `[house]`
- On a machine that may be under load, read state directly (a system call, `/proc`) before spawning a helper program, and keep the helper as the fallback. `[house]`
- Call the system tools a safety path depends on by absolute path where their location is fixed, so a broken `PATH` cannot stop it. `[house]`
- Run an interpreter in its isolated mode where it has one, such as `python3 -I`, so environment variables, user packages and the current folder cannot change what runs. `[house]`

## 15. consistency

An agent learns a program from three places: its help, the documents that wrap it, and its own output. It acts on all three without cross-checking, so where they disagree it follows the wrong one. `[house]`

- Every name the program prints is accepted back verbatim wherever that kind of name is input: an item in a list, a row in a plan, a key in a report, a choice named in an error. A display label that differs from the accepted name is a defect; print the name, and put any label beside it. `[house]`
- Every command line in the documents shipped with the program (its README, the skill or man page that wraps it) uses only subcommands and flags its help lists, with the meaning the help gives them. `[house]`
- A repo that ships the program tells a person how to run it by hand, beside the agent that usually runs it: its `README.md` has a section titled "How to drive this repo's CLI", directly after the intro, install and quick start, with each command a person would run, what it does, and how to read its output and exit codes. A command that install or setup needs also appears in those earlier sections. `[house]`
- Help, documents and messages use one name for each thing, and a rename changes all three in the same commit. `[house]`
- Each example in the help runs as written. `[house]`
- `cli_probe.py --doc` checks the long flags in a document's command lines against the help. Names, values and examples are checked by running them.

## 16. sandboxed runs

An agent's harness often runs a program where the network, the home folder or some paths are denied. `[house]`

- When a sandbox refuses something, the program says so in one stderr line that names the resource and what was denied, such as `tool: cannot write ~/.cache/tool/index (permission denied by the sandbox)`. `[house]`
- It exits with a code kept for "a permission is missing" and listed in its help, so a caller can tell a sandbox from a bug and ask for the permission. `[house]`
- It never works around a refusal: no other folder, no fallback to the network, no retry that hides the first error. `[house]`
- Help, version and a dry run work with no network and no writes outside `$TMPDIR` (section 1). `[house]`
