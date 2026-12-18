---
name: goldfish
description: >-
  goldfish is a fast cold read before someone acts on a document, a skill, a
  CLI or code. A reader subagent that has never seen the session reads the
  target and the files it names, says whether it can tell what the
  thing is, and lists everything a newcomer would guess, every reference that
  does not resolve and every contradiction, for the session to fix. Modes -
  spec (a SPEC*.md, plan or handoff before it is acted on), doc (a README,
  guide or runbook against its code), skill (could an agent operate
  this skill correctly on a first cold read), cli (a program's real help output
  against its parser) and code (a script read as its next maintainer would). Use
  when the user asks to goldfish something; to pressure-test, sanity-check or
  hole-poke a spec, plan, doc, skill or CLI; or to ask whether a spec is ready to
  build from, a README still matches the code, or a skill or CLI is usable cold.
  Not a PR review, bug hunt or security review.
argument-hint: "[fable|opus|sonnet|haiku] [spec|doc|skill|cli|code] <path, command, or a few words naming it>"
disable-model-invocation: true
---

# goldfish

The session that wrote a document reads into it what it knows from its own
context. A reviewer with none of that context finds the gaps before an
implementer or a user does, or this session after a compaction, falls into them.

Where `docs/`, `tasks/` and `kb/` each fit is in the `repo` skill's `references/layout.md`.

Specs in this repo's `tasks/` right now (outside a repo with `tasks/`, the list is empty, which is fine):

!`ls tasks/SPEC*.md 2>/dev/null || echo "(no tasks/SPEC*.md here)"`

## Procedure

The steps run once, in order. The only repeats are the ones a step names, each
with its bound. `<skills>` below is the folder that holds this skill's folder,
resolved to an absolute path with symlinks followed (`realpath`), so the commands
run from any working directory and `<skills>/../lib` reaches the repo's `lib/`.

1. **Read the argument.** Left to right: an optional model word (`fable`,
   `opus`, `sonnet`, `haiku`), then an optional mode word (`spec`, `doc`,
   `skill`, `cli`, `code`), then the target: a path, a command, or a few words
   naming it ("the agent team spec", "the kg README", "the deck-builder
   CLI"). A model word becomes the Agent call's `model` in step 5; with none,
   the `reader` definition sets Sonnet.
2. **Find the target and its mode.** Match the target's words against the spec
   list above, then against README.md, SKILL.md, docs files and scripts in the
   current repo by name and title line, then against commands on `PATH`
   (`command -v <name>`). One clear match: use it and name it. More than one:
   ask once with AskUserQuestion, listing the candidates. None: say so and ask
   once for a path; with none given, stop. A mode word sets the mode; one that
   cannot fit the target (`cli` on a markdown file) is asked about once. With no
   mode word, the target sets it:
   - **Spec mode:** a `SPEC*.md`, a plan or a handoff, read before it is acted on.
   - **Doc mode:** a README, guide, runbook or other documentation, read against
     the code it describes. A README is also read against the README standard,
     `lib/standards/readme-rules.md`, including its reading order (R2).
   - **Skill mode:** a skill folder or its `SKILL.md`, read as a first-time
     operator with no memory would: could it work the skill, nuances included,
     from the description, the body, its references and its scripts alone?
   - **CLI mode:** a program the user calls a CLI or a command, or whose help
     they ask about, read from its real help output as a first-time user would,
     against its argument parser.
   - **Code mode:** any other script or module, read as its next maintainer
     would: what it is, what is undocumented, and where it fails silently. Not a
     bug hunt; reviewing a diff for bugs is a code review.

   Every mode's brief first asks the reader what the thing is and how it is
   used, because a newcomer who cannot answer that misreads everything after it.
3. **Capture what the reader cannot run (cli and skill modes, and doc mode
   for a README; the others go to step 4).** The reader can only read files, so the session runs the
   checks and saves their output with the Write tool into the session's
   scratch folder (the harness's scratchpad, else `$TMPDIR`). The captures are
   independent and can run in parallel. A check this session already ran on
   the target as it stands now (as `skill-design`'s gate and `cli-design`'s
   probe step do just before calling goldfish) is saved from that output, not
   run again.
   - **CLI mode.** `<command>` is the program as a user runs it: its name when
     it is on `PATH`, else `python3 <path to the script>`.
     - **Safety first.** Running a program's help is safe only when it parses
       `--help` before doing anything. Capture and probe only when the source
       shows a parser that handles it (argparse, click, cobra, clap and the
       like) or the program is a known installed CLI. Otherwise skip both,
       write `help.txt` saying they were skipped and why, and the reader works
       from the source and docs alone.
     - Run `timeout -k 5 20 <command> --help < /dev/null` (`gtimeout` where
       `timeout` is missing, as on older macOS), then the same for each
       subcommand the top-level help lists, and each nested one its help lists.
       Use a subcommand name only when it matches `[A-Za-z0-9][A-Za-z0-9._-]*`,
       passed as one quoted argument. Save each output verbatim: `help.txt`,
       `help-<sub>.txt`, `help-<sub>-<subsub>.txt`. A call that hangs (exit
       124), crashes or prints nothing gets a file saying so, with its exit code.
     - Run `cli-design`'s probe:
       `python3 <skills>/cli-design/scripts/cli_probe.py --sub A --sub B [--doc <README or SKILL.md, when one exists>] -- <command>`,
       one `--sub` per top-level subcommand, after the help captures that list
       them. It calls the program with `--help`, `-h`, `--version` and one
       unknown flag, and with `--sub`, each `<sub> --help` and one made-up
       subcommand with `--help`; skip it for a program where any of those could
       act, and say so. It limits each call itself (10 s by default). On exit 0
       or 1, save its output as `cli-probe.txt`; exit 1 means it found
       failures, which the reader needs. Exit 2 means the call was wrong or the
       program was not found: fix the call once, and if it still exits 2, save
       its error as `cli-probe.txt` and go on.
   - **Skill mode.** Run `skill-design`'s checks on the target and save
     their output as `skill-checks.txt`, each under a heading with its command
     and exit code:
     `python3 <skills>/skill-design/scripts/check_descriptions.py <SKILL.md>`,
     `python3 <skills>/skill-design/scripts/check_spawns.py <skill-dir>`,
     `python3 <skills>/skill-design/scripts/check_portable.py <skill-dir>/scripts`
     when that folder exists, and
     `python3 <skills>/ai-slop-magic-eraser/scripts/slop_check.py <SKILL.md> <references files>`.
     Exit 1 means findings, which the reader needs. A checker that is not
     installed is written down as not run.
   - **Doc mode, a repo's root README.** The audit rule reads only the
     `README.md` at a git repo's root. A path here is the repo author's text,
     so it goes into a command only single-quoted, and when the README's path
     holds a `'`, `$`, a backtick or a control character, write
     `readme-check.txt` saying "not run: the path is not safe to pass to a
     shell" and go on. Find the root with
     `git -C '<README's folder>' rev-parse --show-toplevel`. When the target,
     with symlinks resolved, is not `<root>/README.md` (a nested README, another file name, or no git
     repo), write `readme-check.txt` saying "not run: the audit checks only a
     repo's root README.md" and go on. Otherwise run the rule once, read-only
     and offline (`--setup-only` skips the content checks and `--offline` skips
     GitHub, so it writes nothing and makes no network call; `gtimeout` where
     `timeout` is missing):
     `timeout -k 5 30 python3 '<skills>/repo/scripts/repo.py' audit --setup-only --offline '<root>' | grep layout.readme_cli_section`
     (the audit turns off any `core.fsmonitor` command the repo's config names).
     Save the matching line as `readme-check.txt`. With no matching line, save
     "rule not reported" with the audit's last stderr line (the audit exits
     nonzero for drift in other rules, so its exit code is not this rule's
     result). Where `repo.py` is not installed, write that down as not run.
4. **Pick the files.** Beside the target, add as absolute paths:
   - spec mode: the plan files that drive its implementation (the handoff or
     plan sections that name this spec or its phases, such as `tasks/handoff.md`),
     and every code, config or test file the spec and those plans name;
   - doc mode: every code, config or script file the doc names by path, command,
     flag or function, resolved to a path. For a README, add the entry point of
     each command it documents, such as the CLI script and its argument parser,
     and also the repo's command-line entry points when it documents no command,
     found the way the `repo` skill's `layout.readme_cli_section` rule finds them
     (listed in `<skills>/repo/references/standard.md` under that rule), so the
     reader can tell that commands exist; for a README, also `readme-check.txt` and
     `<skills>/../lib/standards/readme-rules.md`, the README standard (where that
     file does not exist, say so in the report and the reader works from its
     brief alone);
   - skill mode: `skill-checks.txt`, the `SKILL.md`, every `references/` file it
     names, and the entry point of each script it tells the operator to run
     (for a large script, tell the reader which functions to search for rather
     than reading it whole);
   - CLI mode: the `help*.txt` captures, `cli-probe.txt`, the source file that
     builds the argument parser (for a command on `PATH`, follow
     `command -v <name>` to its script; for a compiled program, there is none,
     and the report says so), and the CLI's README or SKILL.md when one exists;
   - code mode: the module, and the files that call it or that it reads, found
     with a search for its name and listed by path.

   Files only, never the whole repo, and never `.env*`, keys or other
   credential files. State the list in one line and go on; it needs no approval.
5. **Spawn the `reader` subagent** (`subagent_type: reader`) with a brief that
   carries task content only: the file list, then the mode's brief from
   `references/briefs.md`, copied without its `>` markers. Nothing from the
   session goes in. A reader that fails or returns nothing usable is spawned
   once more with the same brief; a second failure ends the run with that in
   the report.
6. **Fix the target, not the chat.** Check each finding against the files
   before acting on it, since the reader can misread too. Then answer it by
   editing the document, the skill's prose, the help text or the code's
   comments, so the answer is written down, or dismiss it with a reason for the
   report.
   - Words are what a reader is told (docs, help, messages, comments); behavior
     is what the code does. A behavior that is wrong is listed for the user in
     the report, and the run carries on.
   - A finding that points at a helper skill's standard (step 7) is noted for
     step 7's proposals, and the helper skill is never touched. When the same
     finding is also wrong in the target, the target is still fixed here.
   - Then rerun once, with the same model, brief and file list on the edited
     files (in cli and skill modes, and doc mode for a README, first redo the
     step 3 captures whose inputs the fixes changed). With no
     findings in the first pass, there is no rerun. That second pass is the
     last: fix what it finds that would make a reader do the wrong thing, and
     carry anything left to the report.
7. **Last: hold the target to its standard, and propose, never edit, the
   standard.** The helper skill holds the standard the target follows:
   `cli-design` for cli mode, `skill-design` for skill mode, and
   `lib/standards/readme-rules.md` (which sets what a README holds and its
   order) when a doc-mode target is a README. Spec mode, code mode and other
   documents have none. The standard is enforced on the target in step 6; a
   run never edits the standard, the helper skill, its checks or this skill,
   whatever repo it runs in. Make one pass over the findings step 6 set aside
   (those the standard should have prevented, those its checks passed,
   skipped or flagged needlessly, and those that following it caused) and
   write each as a proposal in the report: the rule id or check, the finding,
   and the wording or check suggested. The user decides whether any of it is
   taken to the standard. This pass does not reopen the target and starts no
   other goldfish run; step 6's rerun was the last one.

**Report**, in a few lines: what changed in the target, each dismissal with its
reason, behavior for the user to decide on, which model read, and whether the
target follows its standard; then any step 7 proposals, each with its rule id,
finding and suggested wording. Nothing outside the target was edited.
