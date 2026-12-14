---
name: skill-design
description: House profile for authoring and auditing Claude Code skills, subagents, commands, rules, and hooks that stay compliant with the open Agent Skills standard (agentskills.io) while using Claude Code extensions deliberately. Use whenever creating, editing, improving, renaming, or reviewing ANY skill, subagent, slash command, hook, or rules file - e.g. "make/write/build a skill to X", "change/update/fix/improve the X skill", "add a subagent/command for X", "audit my skills", "why isn't my skill triggering", or "which frontmatter fields are valid". Also use when deciding between a skill vs command vs subagent vs hook. Pairs with the skill-creator plugin for scaffolding and evals.
---

# skill-design

House rules for building agent tooling in this repo: Claude Code-opinionated,
open-standard compliant. A skill valid under the open Agent Skills standard is
automatically valid in Claude Code (Claude Code makes every field optional), so
the profile is: **write to the standard's rules as if mandatory, add Claude Code
extensions only as progressive enhancement.**

The rules every kind of tooling shares (never fail open or silent, refusals with a
working remedy, no unbounded loops, one truth, verified against reality, lay of
the land first) are in `../../lib/standards/tooling.md`, cited by id (`T3.2`); a skill and each of its scripts state their purpose and radius at the top (T11), and every script has a command line a person can run against the same folders the agent does (T12).
This skill adds what is particular to skills. Hooks have their own standard and
checker in `hook-design`, command-line programs in `cli-design`.

Verified against official docs 2026-07-01 (code.claude.com/docs/en/skills,
agentskills.io/specification, platform.claude.com agent-skills best-practices);
field lists re-checked 2026-11-21.
Re-verify before trusting version-sensitive details.

## The profile

### Core (open standard, treat as mandatory)

| Field | Rule |
|---|---|
| `name` | lowercase a-z 0-9 hyphens, 1-64 chars, **must match the directory name**, no leading/trailing/consecutive hyphens, no "anthropic"/"claude" |
| `description` | **at most 1000 chars, the house cap; aim for 950 or fewer** (the standard allows 1024), checked by `scripts/check_descriptions.py`, **third person**, states what the skill does AND the concrete conditions that should trigger it, no XML tags. A plain scalar must contain no `: ` (colon followed by space) or the YAML fails to parse; use a spaced hyphen, or a `>-` folded block. |
| `license` | optional, include when a skill may be shared |
| `compatibility` | optional, at most 500 chars; only for real environment requirements, such as `lib/` for a `repo-lib` skill |
| `metadata` | optional string map; put custom keys HERE, not top-level. `ships: repo-lib` marks a skill that imports this repo's `lib/` (see `skills/AGENTS.md`) |
| `allowed-tools` | optional, experimental in the standard |

### Claude Code extensions (use deliberately; no-ops elsewhere)

`when_to_use`, `argument-hint`, `arguments`, `disable-model-invocation`,
`user-invocable`, `disallowed-tools`, `model`, `effort`, `context`, `agent`,
`background` (with `context: fork`), `hooks`, `paths`, `shell`. A skill must
still work if these are stripped. The standard's validator is
`skills-ref validate`; claude.ai, the API and `package_skill.py` reject keys
outside the core set, which is one more reason custom keys go under `metadata:`.
Common deliberate uses:

- `disable-model-invocation: true` for command-like skills that should never
  auto-fire (also removes the description from the context listing).
- `user-invocable: false` for model-only background knowledge.

Top-level fields outside these two sets (e.g. `version`, `last-modified`) are
ignored by Claude Code and may fail other consumers' validators. Anything a
tool genuinely consumes goes under `metadata:`; `version`/`last-modified`
specifically are not tracked on skills at all - see the Eval convention below.

### Structure (both specs agree)

- SKILL.md body **under 500 lines**; split extra content into `references/`.
- `scripts/`, `references/`, `assets/` are the conventional dirs; keep
  reference files **one level deep** from SKILL.md; give reference files over
  100 lines a table of contents. (`tests/` fixtures may nest; they are not
  read as references.)
- **`references/` is the name, not `resources/`.** The three conventional dirs
  split by consumer: `references/` = docs the model reads, `assets/` = files that
  end up in the output, `scripts/` = code it runs. Data a script reads or writes
  fits none of the three, and `resources/` is the local name for that fourth
  category (ai-engineering's corpus TSVs) - an addition to the convention, never
  a substitute for `references/`. A skill that puts model-read docs in
  `resources/` is not broken, but it is off-convention and it teaches the next
  author the wrong default.
- Scripts beat inline generated code; state whether the agent should EXECUTE
  or READ each script; scripts solve errors explicitly, never punt.
- No time-sensitive facts inline (they rot); date any that are unavoidable.

## Description discipline (the whole game)

Descriptions are the only thing loaded at startup (~100 tokens each); the body
loads on invocation. A skill that never fires is dead weight, and the listing
budget is finite (about 1 percent of the context window; `/doctor` shows
truncation), so every marginal skill hides a better one.

- Lead with capability, then enumerate **when-to-fire conditions**: user
  phrasings, file types, situations. Field experience (2025-12)
  shows newer models skip loading skills whose descriptions only say WHAT,
  so the WHEN clauses carry the trigger.
- Third person always ("Sends templated messages...", never "I can...").
- Positive framing; anti-pattern-framed skills fire worse.
- If a skill still auto-fires unreliably, convert it to explicit invocation
  (`disable-model-invocation: true`) rather than inflating the description.
- Consolidate overlapping skills; two skills competing for one trigger both
  lose.
- **Cold-read every new or changed description** (completion gate, step 5). The
  session that built a skill writes in the builder's vocabulary. Lead with the
  name users say (the short common term, then its variants), then give the
  description alone to a fresh-context reader and ask which everyday requests
  it would and would not match, which common phrasings are missing, and which
  nearby requests it would wrongly pull in.
- Measured (2026-07-10, sonnet trigger evals across 16 skills): **situation
  clauses beat phrase lists** - describing the concrete moment ("ANY push
  intent, however casually phrased - do not just run git directly") moved
  recall 73% -> 93%, while quoting more user phrasings moved nothing; firm
  "MUST be used" framing cost zero precision. Orchestration-shaped skills
  (fan-out/delegation procedures) never model-invoke - the model plans
  directly instead of reading them; treat explicit invocation as their
  primary path.

## Surface discipline (SKILL.md is an interface, not a workshop)

The body an agent loads at invocation carries only what an operator needs at
the moment of use: what each command or step does, how to invoke it, how to
interpret its output, and the safety rails it must know exist. Everything
else - fixtures, answer keys, design rationale, benchmarks, test corpora -
lives in `tests/`, `references/`, or the spec that built the skill, where it
costs nothing until deliberately opened. The test: a skill may carry
thousands of lines of verification apparatus, and none of it belongs in the
file the agent reads to fire the scripts. Depth in the skill, brevity at the
interface.

## Subagents (agents/*.md)

Only `name` + `description` required. Recognized fields (2026-07):
`tools`, `disallowedTools`, `model` (sonnet/opus/haiku/fable/full-id/inherit),
`permissionMode` (camelCase), `maxTurns`, `skills`, `mcpServers`, `hooks`,
`memory`, `background`, `effort`, `isolation`, `color`, `initialPrompt`.

- Omitting `tools` inherits EVERYTHING including MCP; advisory/read-only
  agents need an explicit read-only allowlist (capability gates behavior,
  prose does not).
- Choose a subagent for isolation or tool restriction; choose a skill for a
  reusable workflow in the main context.

## Commands (commands/*.md)

Slash commands are merged into skills (Claude Code 2.1): same frontmatter
dialect. A command is the right shape when invocation should be explicit and
argument-driven (`argument-hint`), not model-triggered.

## Rules and hooks (placement guidance)

- CLAUDE.md: session-constant facts only, keep under ~200 lines.
- Multi-step procedures belong in skills, not CLAUDE.md.
- Path-scoped guidance: `.claude/rules/*.md` with `paths:` globs.
- Enforcement belongs in PreToolUse hooks or the permission system, never in
  prose; hook exit code 2 blocks, exit 1 does NOT (documented footgun). Building
  or changing a hook is `hook-design`'s procedure and standard.
- **Never write a bare hook invocation into a skill.** A hook reads its payload
  from stdin, so `python3 ~/.claude/hooks/x.py` with nothing piped blocks until
  the tool timeout kills it. The agent then reports a script defect that does not
  exist. Where a skill needs to confirm what a hook enforces, check the invariant
  directly with a few lines of shell, or pipe the payload the harness would send:
  `echo '{"tool_input":{"file_path":"..."}}' | python3 ~/.claude/hooks/x.py`.
- **Any command a skill prescribes against a script it does not own carries
  `timeout`.** A hang then fails in seconds and names itself, instead of
  consuming the whole tool budget and looking like a broken tool.
- **Anything that starts a process or loads a model follows
  `references/process-lifecycle.md`.** That covers agent CLIs, model runners,
  shells, servers and background work. Each one spawns through a byte-identical
  copy of `scripts/procguard.py`, so every child has a time limit, its whole
  process group stops on every exit path, and models are released.
  `scripts/check_spawns.py` lints each spawn site; the repo's
  `tests/test_procguard_copies.py` keeps the copies byte-identical.

## Every machine, not this one (core tenet)

A skill runs on several machines, each with its own home folder, OS version,
installed tools, models, memory and harness versions. It never assumes the one
it was written on:

- Paths come from `~`, `$HOME`, the skill's own location or an argument, never a
  literal home folder, user name or one machine's folder layout.
- Tools, models and versions are probed at run time; a missing one stops with a
  message naming what to install, not a traceback.
- Limits (memory, cores, model size, timeouts) are read or passed in, never tuned
  to one machine's hardware.
- Machine facts (names, term lists, tokens) live in gitignored manifests or are
  asked live.
- Scripts are standard-library Python or bash, so a skill runs with no setup.
  They target current Python (3.14 where it is installed) and stay compatible
  back to 3.9, the stock macOS interpreter that a machine without a newer one
  falls back to. Nothing newer than 3.9 at run time: no `match`, no `X | Y`
  outside annotations (annotations need `from __future__ import annotations`),
  no `zip(strict=)`, no `Path.write_text(newline=)`. Check a change with
  `/usr/bin/python3 -m py_compile <files>` and run its tests on both versions.
- A test that passes only on the author's machine is a failing test.

## Cross-OS scripts

Skills are built on macOS and must keep working there. A new or edited script also
runs on Windows wherever that costs little rework, and on Linux when it comes free.
The portable forms change nothing on macOS. `references/cross-os.md` has the rules,
and `scripts/check_portable.py <paths>` flags their violations in the files an edit
touches. Pre-existing findings in files an edit does not touch can stay.

## Editing existing skills

Edits to an existing skill are additive and backwards compatible unless the user specifies otherwise. Every command, flag, output shape, file contract, and eval that worked before the edit still works after it; capability grows through new flags, new subcommands, new optional parameters, or new files - never by repurposing, renaming, or removing a surface something else may already call. Other repos, hooks, and skills invoke these tools by name and shape, so a silent break here surfaces as a mystery failure somewhere else. A breaking change happens only when explicitly requested, and the edit names its breakage where the next reader will see it. The completion gate applies to edits, not just new skills, with the scope its steps give for each kind of change. This clause is not a permission slip for junk drawers: when the honest fix is consolidation or removal and compatibility would mean hoarding dead surfaces or piling additions onto bad architecture, say so and ask - propose the breaking cleanup rather than blindly satisfying the rule.

## Control flow reads plainly

The shared rule is T3 (bounded behavior) in `../../lib/standards/tooling.md`; this section is how it applies to a skill's steps.

A model follows a skill's steps literally, and a small local model follows them more literally still, so the order of work is stated, never implied:

- **Steps run once, in the order written,** unless the skill says otherwise.
- **Parallel work is named as parallel,** with what runs together and where the results join.
- **Every repeat is explicit:** what repeats, the condition that ends it, and a maximum count. "Rerun once" is a bound; "rerun until clean" is not.
- **No step sends the model back to an earlier step** unless it states the bound, and no later section quietly changes an earlier step's order. An edit that changes the order rewrites the procedure where the order is stated, instead of appending a caveat elsewhere.
- **A finished step stays finished.** Fixes found by a review or check are not sent back through that review; the skill says the closeout is one-way.
- **Nothing a skill writes grows without an exit.** Every file a skill appends to - a log, a board, a ledger, a run sheet, a working record - names how it shrinks: what moves finished entries out, which step does it, and when. An append-only file with no such step grows until it is unusable, whatever its own rules say.

Skills grow by appendix, and appended rules are where loops and contradictions start. Each edit re-reads the whole procedure as a first-time reader would, which is what the cold read in the completion gate does.

## Self-improving skills

A skill whose standard is applied to targets, or that checks targets against another skill's standard, learns from each run in one direction only: findings about the standard are noted during the run and applied in one final pass, after the target is done, which reopens nothing and starts no further check. `references/self-improving-skills.md` has the pattern, how to wire it into a skill, and its failure modes.

## Audit checklist

Run over `skills/*/SKILL.md`, `agents/*.md`, `commands/*.md`:

1. Frontmatter parses; `name` matches directory; lowercase-hyphen; <=64 chars.
2. `description` non-empty, at most 1000 chars (the house cap, aim for 950; 1024 is the
   standard's hard limit), third person, has explicit when-to-fire conditions,
   no XML, and no `: ` in a plain scalar. `scripts/check_descriptions.py`
   checks the cap and the colon rule over every skill and exits 1 on either.
   Claude Code's parser is lenient about both, so neither shows up
   until a stricter harness reads the file - Copilot rejected 8 of 24 skills on
   these two faults on 2026-08-08. Check with `copilot skill list` and
   `opencode debug skill`, run from outside any repository; neither needs
   authentication and both name the file and reason for every rejection.
3. No top-level fields outside the standard + Claude Code sets; custom keys
   under `metadata:`; no `Version:`/`Last modified:` line anywhere in the file.
4. Body <=500 lines; references one level deep; scripts' execute-vs-read
   intent stated.
5. Advisory agents have read-only `tools:` allowlists.
6. Path hygiene per the security checklist, where installed (no home-directory paths).
7. Trigger sanity: does the description enumerate the situations this repo
   actually uses it in?
8. Spawns: `scripts/check_spawns.py <skill-dir>` exits 0.
9. Cross-OS: `scripts/check_portable.py <changed scripts>` exits 0.
10. Every machine: no literal home path, user name, machine name, or a limit
    or tool version tuned to one machine (see the core tenet above).

## Tooling

- **skill-creator plugin** (`/plugin install skill-creator@claude-plugins-official`):
  scaffolding (`init_skill.py`), packaging, `quick_validate.py`, and a full
  eval framework (`run_eval.py`, `run_loop.py`, `aggregate_benchmark.py`,
  grader/comparator/analyzer agents, HTML eval viewer).
- `skills-ref validate` (open-standard reference validator) for interop
  checks on anything shared outside Claude Code.
- `scripts/trigger_eval.py` measures a skill's trigger evals the way a real session
  sees it, and `scripts/trigger_ab.py` A/B tests a changed description on it; the
  eval convention covers both. The plugin's own `run_eval.py` is not used for
  triggers.
- `scripts/procguard.py` is the spawn guard every process-starting skill copies.
  `scripts/check_spawns.py` lints spawns, or with `--inventory` lists every spawn
  site.
- `scripts/check_portable.py` lints Python scripts for constructs that break on Windows.
  It does not read shell, PowerShell or cmd files; review those by hand.

### Eval convention

Three kinds of eval - trigger (does it fire), behavior (does it do the right thing once fired, against a run without it) and performance (is it more correct or cheaper than grep and plain reads) - and the runner for each are in `references/evals.md`. A few evals that run the real agent beat many unit tests that restate the code. The rest of this section is the trigger detail.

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

  Triggering is the concern nearly every skill needs, so `triggers.json` is the
  default and `evals.json` is for skills that also want behavior benchmarks.
  Putting trigger cases in a file named `evals.json` is the trap: it matches
  neither consumer and no tool will tell you (cost two sessions of manual
  conversion before it was caught, 2026-07-30).
- **Extra keys in `triggers.json` are tolerated** - the runner indexes only
  `query` and `should_trigger`. So carry `name` and `why` per case; the rationale is what lets you
  tell a bad case from a real miss when one fails.
- Minimum 3 cases per skill, including at least one should-trigger and one
  should-NOT-trigger case (trigger precision matters as much as recall).
- Write evals BEFORE polishing prose on a new skill.
- **A changed description is A/B tested, not re-scored.**
  `scripts/trigger_ab.py <skill>...` runs `trigger_eval.py` over the same cases on
  the committed description and the working-tree one, one after the other.
  It lists every case whose verdict flipped, and a regression exits 1.
  `--dry-run` prints the call count (cases x runs x 2), and `--runs 3` settles a flip
  seen at the default of one run.
  Run it in the background, in the guarded form above.
- `tests/` (does the code work) sits alongside `evals/` (does the skill fire and
  behave); they answer different questions and both gate merge. See the test
  convention below for what a skill shipping executable code owes.
- **A new skill has no committed description to compare**, so run
  `trigger_eval.py` on it directly. Each case costs one `claude -p` per run, stopped
  as soon as the case is decided: a 20-case set at 3 runs is 60 short probes. Run
  it in the background, in the guarded form above.
- **A recall waiver needs evidence from this runner.** Read each failing run's tool
  sequence first: a fixture the case needs, or a description gap, explains most
  misses. Only a precondition no fixture can stand in for (a live database, a
  running service) is validated in vivo, with the user waiving the gate explicitly.
- **No version numbers on skills.** Not in frontmatter, not as a body footer.
  Nothing reads them, nothing bumps them, and a hand-maintained number that
  drifts from the file is worse than no number: git already holds the version
  history, with real timestamps and diffs. (Skills carried a `Version: X.Y.Z`
  footer until 2026-07-13; the footers were stripped and the rule inverted.)
  Genuinely niche metadata that some tool actually consumes goes under
  `metadata:` in frontmatter - never as a custom top-level key.

### Test convention (skills that ship executable code)

A skill that ships anything runnable - a script, a linter, a checker, an engine -
owes tests, at every level that practically applies to it:

- **Unit** - the pure logic, especially any function whose output other parts key
  on. Canonicalization, parsing, classification and merge rules earn cases with
  their edge inputs, not just their happy path.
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

A suite is designed, not accumulated, and runs in seconds (under a minute when
large); a slower one states its reason at the top of the file. Shared fixtures
are built once, logic is tested in-process before any subprocess run, slow
independent cases run in parallel, and nothing sleeps or repeats an identical
call. Every check has a test showing it fail on bad input. The full rules are
the user-level `tests.md` rule seeded from `specs/claude-code/rules/tests.md`;
`references/test-speed.md` has the causes of slow suites found in this repo, how
to find them and the fix for each. `python3 tests/run_all.py` runs every suite.

Scripts have no silent failure and their refusals name a working remedy (T1 and
T2 in `../../lib/standards/tooling.md`; `cli-design` section 5 for programs with flags). The skill's own text says what the operator
does on each exit code of every script it tells them to run: which refusals an
edit fixes and earn one retry, which go to the user, and which mean rerun.

Tests, fixtures, evals and examples use invented stand-ins for people: a role
such as `example-user` or `reviewer-a`, never a person's name, a common first
name included, since a names check cannot tell an example from a real person.

Tests are written against the behavior the code should have. When a test fails,
decide which is wrong before editing either - a test encoding a mistaken
expectation gets fixed, a defect in the code gets fixed in the code, and saying
which one it was is part of reporting the work.

## Completion gate (MANDATORY before a new or changed skill is committed)

A skill is not done when the prose is written. The gate runs once, in this
order. Each step fixes what it finds and moves on, and a step whose check
fails may confirm its own fix with one more run where the step says so. No step
sends work back to an earlier one except step 6, and a finding a step cannot
settle in one round of fixes is carried to the report instead of being retried.
The eval cases are written while the skill is drafted, before the prose is
polished (the eval convention); step 7 is where they are run.

A command takes the whole gate, as a skill does. A subagent, hook or rules file
takes steps 2, 3 and a `goldfish` cold read (doc mode for a rules file or
subagent definition, code mode for a hook script) plus its own tests.

1. **Mechanical checks** - `scripts/check_descriptions.py <SKILL.md>` (a
   description over the 1000-character cap, or a plain scalar containing `: `,
   passes Claude Code silently and breaks stricter harnesses),
   `scripts/check_spawns.py <skill-dir>` (a leaked process passes every other
   check and still overheats the machine), and `scripts/check_portable.py` over
   the scripts the change touched (`git diff --name-only`). The three are
   independent. Each exits 0, or its findings in the touched files are fixed and
   that check is run once more; findings in untouched files can stay.
2. **Slop pass** - run `ai-slop-magic-eraser`'s `scripts/slop_check.py` over
   SKILL.md and every `references/` file; fix the findings or consciously keep
   them (terms of art and corrective antitheses are legitimate keeps; symbols,
   filler, and meta-commentary are not).
3. **Security pass** - apply `my-security-review-checklist` in full, where
   installed, or these items by hand: personal constants, user-specific paths,
   secrets, and untrusted-input handling for any scripts or hooks the skill ships.
4. **Tests written AND passing** - if the skill ships executable code, `tests/`
   exists per the test convention above, covers unit, integration and end-to-end
   at whatever levels apply, and the skill's own suite
   (`time python3 -m unittest discover -s tests`, or the repo's
   `tests/run_all.py --only skills/<name>`) passes. A green suite is the
   evidence; "it worked when I ran it" is not. A suite that still fails after
   one round of fixes stops the gate: steps 5 to 8 wait, nothing is committed,
   and the failure goes to the user. Report the wall time;
   over a minute, fix the cause or name it. A skill whose scripts take flags
   also passes `cli-design`'s `cli_probe.py --doc SKILL.md` with no failure, so
   its documented commands match its help.
5. **Cold read** - run `goldfish skill <skill-dir>` on every new or changed
   skill, a one-line edit included, and fix what it finds; goldfish hands the
   house checks to its reader, reusing the step 1 and 2 output rather than
   running them again, and does its own one re-read.
   Its skill brief checks control flow (see "Control flow reads plainly"): a
   finding that could send a model round a loop with no stated exit, or leave it
   unsure whether steps run in order or in parallel, is fixed first. Then give
   the `description` alone to a fresh-context reader, once, per "Description
   discipline", and fix the missing words. Where `goldfish` is not installed, a
   fresh read-only subagent does both with goldfish's skill brief, or with the
   five questions in its place: what the skill is, steps that need a guess,
   statements its scripts contradict, references that do not resolve, and
   control flow. A skill that has not had this read is not evaluated.
6. **One re-run** - run once more, on what step 5 changed: step 1 for a
   changed script or description, step 2 for changed prose, steps 3 and 4 for a
   changed script. Nothing step 5 left unchanged is re-run, and a check
   goldfish's re-read already ran on the final files is not repeated.
7. **Evals run** - the two eval files answer different questions:
   `evals/triggers.json` asks whether the skill **fires**, `evals/evals.json`
   asks whether it **behaves** once fired. Every model-invocable skill has
   `evals/triggers.json` carrying a minimum of 3 cases in both polarities (at
   least one should-trigger and one should-NOT-trigger). A new skill runs them
   on `scripts/trigger_eval.py`; a changed description runs
   `scripts/trigger_ab.py`, which runs both descriptions and must show no
   regression. Three is a floor: a skill whose trigger scope is contested,
   because it borders another skill or fires on a situation rather than a
   phrase, needs more to draw that boundary. A skill with
   `disable-model-invocation: true` never auto-fires, so it is exempt from
   `evals/triggers.json`. A behavior or performance eval (`references/evals.md`) is required only where behavior is
   complex enough to be worth benchmarking - a skill shipping executable code, a
   destructive failure mode, a multi-step procedure with a defined output. A
   change to the body alone, with the description untouched, runs no trigger
   eval. Both runners take minutes and run in the background (the eval
   convention); step 8 and the commit wait for them. `trigger_eval.py` exits 0
   whatever the scores, so read its JSON: a case with `"pass": false` failed.
   `trigger_ab.py` exits 1 on a regression and names the flipped cases. A
   failing case gets one round of fixes to the description (then
   `check_descriptions.py` once on it) and one more run; what still fails goes
   to the user to fix, waive, or turn into explicit invocation
   (`disable-model-invocation: true`, per "Description discipline"), never
   ignored. Run
   `scripts/check_eval_coverage.py` for which file each skill has, and to catch
   a file whose contents match the other file's schema.
8. **Feedback into this skill, one way** - the cold read and the checks also
   test this skill's standard (`references/self-improving-skills.md`). Through
   steps 1 to 7, findings that this skill's rules or checks should have caught,
   passed needlessly, or caused are only noted. After step 7, make one pass over
   the notes and sharpen this skill's rule or check, with a test for a check.
   That pass reopens nothing and starts no cold read of this skill inside the
   run that changed it; name it in the report as a change that gets its own
   cold read the next time this skill is the target.

Only then commit. The audit checklist above covers structure; this gate covers
quality, safety, correctness, and triggering. Steps 4, 5 and 7 report real
results: a skipped suite, a waived failure or an unrun eval is stated plainly
rather than implied to have passed.

## Anti-patterns

- Renaming a skill other tooling invokes by name (breaks the reference graph).
- Descriptions that summarize behavior but list no firing conditions.
- Stuffing procedures into CLAUDE.md or enforcement into prose.
- A subagent with default (inherited) tools doing advisory-only work.
- Custom top-level frontmatter keys instead of `metadata:`.
- Hand-maintained `Version:` / `Last modified:` lines on a skill - git is the
  version history.
- **Overfitting a skill to the incident that prompted it.** A lesson learned on
  one project arrives with that project's vocabulary attached. Encode the
  principle with generic examples; put the domain-specific examples in the
  project's own CLAUDE.md. Before committing an edit, grep the skill for the
  triggering project's product names, file names and lifted phrases.
