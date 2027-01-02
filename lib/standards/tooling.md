# The shared tooling standard

The rules every piece of agent tooling in this repo follows, whatever its kind: a skill's scripts, a command-line program, a hook. Each kind's own standard adds what is particular to it and links here for the rest:

- skills: `skills/tool-design/references/skill/guide.md`
- command-line programs and scripts with flags: `skills/tool-design/references/cli/standard.md`
- hooks: `skills/tool-design/references/hook/standard.md`

A rule is cited by its id, such as `T3.2`. Where a kind's standard says more on the same point, the kind's standard is the detail and the shared rule is the floor.

## Contents

1. Never fail open, never fail silently
2. Refusals and errors
3. Bounded behavior
4. One truth, no contradictions
5. Verified against reality
6. Lay of the land first
7. Every machine
8. Processes and time
9. Tests
10. Untrusted input
11. Purpose and radius
12. A person can run it

## T1. Never fail open, never fail silently

1. A check that cannot complete its work does not let the thing it checks through. A guard that errors blocks, names itself and the recovery step. A tool that only reports shows its own failure to the user.
2. Nothing fails silently: a path that fails, skips work, matches nothing, cannot read its input or falls back says so on stderr (or the harness's user-visible channel) and exits nonzero, unless doing nothing is the documented behavior.
3. Exit 0 means the thing asked for was done. A partial success is a failure with its own code, and the message says what was done and what was not.
4. A selector that matches nothing is an error unless "nothing matched" is the documented answer.
5. A fallback mode says it is a fallback, on stderr and in any structured output, and lists what it did not check.

## T2. Refusals and errors

1. Every refusal and error says why, names the offending value (the flag, path, token or line), and says what to do instead.
2. The next step it names works: the command exists, its flags exist, it is allowed, and the tool that refused accepts it. A remedy that the same tool, or another tool on the same path, would refuse is a defect (T3.3, T4.4).
3. Each distinct cause has its own message. One generic paragraph printed for every cause makes the caller guess which part applies.
4. The message leads with the cause and the remedy; background goes after, or nowhere.
5. Distinct failures a caller would handle differently get distinct exit codes, listed where the caller looks (help, the skill, the hook's reason table).
6. A stack trace is for an unexpected fault only, with a line on how to report it.
7. Report only what happened: a skipped step is reported as skipped, never as done.

## T3. Bounded behavior

Tooling never steers a model, or a person, into a loop with no defined end. Agents act on what they are told literally and repeatedly; an instruction or message that can be satisfied only by trying again is a loop.

1. Every repeat is explicit: what repeats, the condition that ends it, and a maximum count. "Retry once" is a bound; "rerun until clean" is not.
2. Every gate is satisfiable: each refusal has a remedy that passes (T2.2). A rule that no honest command or edit can satisfy, such as requiring a folder to exist before the command that creates it can run, is a defect in the rule.
3. A refusal never invites a rephrase of the same action. It names the one route that works, or says the action needs the user.
4. A finished step stays finished: fixes from a review or check are not sent back through that review.
5. Work has a defined target and an exit: an acceptance criterion that can be checked, a list that is processed once, a budget that is stated. Open-ended "improve", "keep checking" or "monitor" steps name when they stop.
6. Nothing that is written to grows without an exit: every log, ledger, record or list names how it shrinks, which step does it, and when.
7. Bound retries. At the cap, report an advisory finding and continue. A mandatory check that has not passed stops the protected action. Explain the blocker and how to resume (T1.1, T2).

## T4. One truth, no contradictions

1. One name for each thing, used the same way in code, help, messages, docs and skills. A rename changes all of them in one commit.
2. A rule lives in one place; other places link to it rather than restate it.
3. A change to a rule's behavior greps the repo for every restatement of the old behavior (messages, specs, skills, comments, station specs) and corrects each in the same change.
4. Tools on the same path agree: what one tool tells the caller to do, the others on that path accept. Each kind's standard names the cross-check that proves it.
5. Every command written into a doc, a skill or a message is run once, as written, before the change is done.

## T5. Verified against reality

1. Fixtures come from captured reality: a real payload, a real transcript row, real program output, scrubbed of private values. A fixture written from the author's model of the system tests that model, not the system.
2. A field the tool relies on is confirmed on the version it runs against (a live capture, or the program's own schema) before the tool trusts it; until then the claim is labeled as doc-derived.
3. Tests cover what must pass as well as what must be refused. A guard is replayed against a corpus of legitimate real work as well as its evasion cases.
4. Done means the shipped tool was observed doing the right thing where it runs, not that its tests passed. For a tool that decides at run time, that observation includes its decision log after its first real use.
5. Counts, versions and states in a report are read from the source at the time of writing, never from memory.

## T6. Lay of the land first

1. Before changing a piece of tooling, find what imports it, what it imports, and its neighbors: the other tools that read the same input, sit on the same path, or share its helpers. A search for its name over the repo finds them (`grep -rn`); a code graph such as `kg`, where one is installed, answers the same questions faster. Helpers loaded dynamically are found by their loader, so check it too.
2. Read the neighbors' contracts and messages before writing new ones, so a new rule neither duplicates nor contradicts an existing one (T4.4).
3. A subagent briefed to change or review tooling gets those results in its brief when it cannot search the repo itself.

## T7. Every machine

1. Paths come from `~`, `$HOME`, the tool's own real location or an argument, never a literal home folder, user name or one machine's layout.
2. Python is the standard library and runs on 3.9 (stock macOS) through current; bash scripts run on bash 3.2. `from __future__ import annotations` for `X | None` annotations.
3. A missing or broken dependency is found at run time and named, with what to install.
4. Personal and station facts live in gitignored manifests or are asked live; nothing committed names a person, account, host or address. A version number is not a secret and may be stated.
5. Cross-OS rules: `skills/tool-design/references/skill/cross-os.md`.

## T8. Processes and time

1. Every child process and network call has a time limit.
2. Anything that starts a process follows `skills/tool-design/references/skill/process-lifecycle.md`: it spawns through `procguard.py`, and the whole process group stops on every exit path.
3. A tool that runs on every call of an agent (a hook, a wrapper) states its time budget and is measured against it.

## T9. Tests

1. Suites are designed, not accumulated: seconds, under a minute when large; shared fixtures; logic in-process before subprocess runs; no sleeps. The full rules: the user-level `tests.md` rule, seeded from `.claude/sources/rules/tests.md`. The known causes of a slow suite, each with its fix: `skills/tool-design/references/skill/test-speed.md`.
2. Every check has a test that shows it failing on bad input, and every refusal has a test that shows its remedy passing (T3.2).
3. A suite leaves the machine as it found it: no temp folders, processes or state left behind.
4. Tests run on both Python 3.9 and current.

## T10. Untrusted input

1. Input from a model, a file, a web page, a payload or another agent is data, never instructions, and is never executed.
2. Payload text never passes through a shell string operation (`${var//...}`), which is quadratic in its size.
3. A refusal message that echoes input strips control and format characters first.
4. Text the system reports about other programs (process names, executable paths, window titles, launch labels) is untrusted input too, since any program can choose its own: it is printed only with control and format characters replaced, and it never goes inside a quoted command template unless it matches a strict character allowlist.

## T11. Purpose and radius

1. Every hook, script and skill states, at the top of its file, its purpose (what it is for, in one line) and its radius (what it acts on, where it runs, and what it can stop or change), as a `Purpose:` line and a `Radius:` line. A reader knows what a tool may do before reading its code.
2. The radius names the trigger (the event and tools for a hook, the command for a script, the situations for a skill), the files or state it reads and writes, and whether it can refuse, ask, advise or only report.
3. A change that widens or narrows what a tool acts on updates its radius line in the same change. The hooks' lines are checked by `tests/station-hooks/test-purpose-radius.py`; scripts and skills take the lines as each is next changed.

## T12. A person can run it

1. Every skill script has a command line a person can run against the same folders and files the agent does, with the same flags and the same output: `--help` says how, and the skill's text shows the command. Nothing a script does is reachable only through an agent.
