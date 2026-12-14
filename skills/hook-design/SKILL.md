---
name: hook-design
description: Hook design standard and checker - builds, changes, reviews and debugs agent hooks (PreToolUse guards, PostToolUse checks, Stop and SubagentStop gates, SessionStart and UserPromptSubmit notices) so each one is fail-closed, satisfiable, consistent with its neighbors and verified against real payloads. MUST be used before editing any file under hooks/ - a hook script, manifest entry or hook message - however small or obvious the fix looks; when a guard blocks legitimate work, two hooks contradict each other or give an agent opposite advice, a hook's message sends an agent round in circles, or a hook misses what it exists to catch; when seeding hooks to a station; and when auditing the hooks for health. Skills are skill-design, command-line programs are cli-design, and hand-editing one machine's settings.json hooks block without a repo manifest is update-config.
---

# hook-design

A hook runs on every matching call of every agent session, subagents included, so one defect taxes all work everywhere. This skill is the procedure and the checker; the rules are two files:

- `../../lib/standards/tooling.md` - the rules every kind of tooling shares: never fail open or silent, refusals that name a working remedy, no unbounded loops, one truth, verified against reality, lay of the land first, and a `Purpose:` and `Radius:` line at the top of every hook (T11).
- `references/standard.md` - what is particular to hooks (H1 to H9): placement, the contract, failure endings, messages, payloads, shell reading, cost, tests, shipping and health.

Read both once per session before the first hook edit. The scripts below enforce what they can; the procedure covers the rest. This skill reads the repo itself: hooks live in its flat `hooks/` folder with one `manifest.json`, and `sync-hooks.sh` copies them to the station's hook folder (`~/.claude/hooks`). The git hooks live in the `sanitize` skill and follow the shared standard only. "The state folder" is `$XDG_STATE_HOME`, else `~/.local/state`. A hook NAME is its manifest `script` value, extension included.

## Commands

EXECUTE these from the repo root; read them only to change them. Stdlib, no model calls.

```
python3 skills/hook-design/scripts/check_hooks.py check [--hook NAME] [--harness H] [--repo PATH]
python3 skills/hook-design/scripts/check_hooks.py neighbors NAME [--harness H]
python3 tests/hook_stage.py --into <empty dir> NAME        # stage a hook with its helpers; prints its path
python3 skills/hook-design/scripts/build_corpus.py [--days N] | --delete
python3 skills/hook-design/scripts/hook_replay.py STAGED_HOOK CORPUS [--compare OLD_STAGED_HOOK] [--jobs N] [--show changed|all|none]
bash sync-hooks.sh --check | (no flag)                    # at the repo root: what would change, then install
```

- **`check`** prints one line per hook, `PASS`, `PENDING` or `FAIL name: problems`, then a summary. Exit 0 when nothing fails, 1 when a hook fails (fix each FAIL line), 2 on a usage error or manifests that do not load (fix the call or the manifest). For every hook it checks only that some test file under `tests/station-hooks/` mentions the hook's name and that its source refers to `_fail` or `hook_fail` (H3); whether those are real is the hook's own suite's job. A hook with a `contract` (H2) is checked in full; for a guard, each `refuse` fixture must be refused (exit 2, a deny, a block or an ask), each `pass` fixture let through, and each `pass` fixture let through by every neighbor whose binding meets it (same event, same matcher class or no matcher). A reason with `events` is sent only on those events. A crash or timeout is reported, never read as a pass. A pending hook runs no fixtures, so a clean `check` today means no hook contradicts a contracted one, not that the pending hooks are sound. `"contract": "pending"` marks a hook that predates the standard; a hook with no `contract` fails. `--harness` defaults to `claude-code`; fixtures are sent with the first tool name of each matcher class.
- **`neighbors`** prints the hooks that share each of the named hook's event and matcher bindings, the helpers it loads by name (a regex over its source, so read its imports too), and a `grep` command per helper that lists what else loads it.
- **`build_corpus.py`** reads the last N days (default 14) of session transcripts and writes one file, `<state folder>/agent-hooks/corpus/shell-commands.jsonl` (mode 600): one row per distinct Bash command and folder, `{"cmd", "cwd", "then": "block"|"pass", "why"}`, where `then` is block when any PreToolUse hook refused it. It writes nothing else. Exit 0 done, 1 no Bash call found (nothing written), 2 a missing transcript folder. The file holds the full text of real commands: delete it with `--delete` when the measurement is done.
- **`hook_replay.py`** replays that corpus through a staged Claude Code PreToolUse hook and writes no file. `--compare` runs every row through an earlier version too (stage it from a `git worktree` of the previous commit) and lists each row whose verdict changed: the before-and-after of a change. Rows may also carry `"expect": "block"|"pass"`. Exit 0 when every row with `expect` matches (a corpus with none is a baseline and says so), 1 when one does not, 2 on an input error. A crash or timeout is its own verdict; an ask counts as a block. What the replay finds is locked in as the hook's committed contract fixtures (H2), which `check` enforces everywhere; the corpus itself never leaves the station.
- **`sync-hooks.sh`** (repo root): `--check` lists each file or wiring entry that differs from `hooks/` and exits 1 when one does; with no flag it copies `hooks/` to `~/.claude/hooks`, removes hooks it installed that are gone, and writes the wiring from `hooks/manifest.json`. It does not run `check`: run `check` first (step 7).

## Procedure: a new or changed hook

Steps run once, in order. Each ends with a checkable result.

1. **Lay of the land (T6).** Run `neighbors NAME` (for a new hook, on an existing hook bound to the same event and matcher), then run each `grep` command it prints. Read every neighbor's messages. Result: the neighbors, and any rule the new hook would duplicate or contradict. A contradiction is resolved now, in the contract, or taken to the user; it is never left for the check to find.
2. **Contract before code (H2).** Write or update the manifest entry: `script`, `bindings`, and the `contract` (kind, threat, runs, budget, reasons; for a guard, each reason's `refuse` and `pass` fixtures). Create the script and its test file if they are new. Result: `check --hook NAME` reports only problems the code and tests will fix.
3. **Real payloads (T5, H5).** Take each bound event's payload from a real source before trusting a field: a transcript row, the harness's own schema (for Claude Code, the payload names in its installed binary), or a record-only first build (`"record_only": true`, H5.3) that logs what it receives. Scrub private values. Result: fixtures cut from real payloads, each field either confirmed or labeled doc-derived.
4. **Build to the standards.** Failure endings through `hooks/_fail.py` or `_require.sh` (H3), one message per reason (H4), shell reading through the shared helpers (H6), inside its time budget (H7).
5. **Tests (H8).** In `tests/station-hooks/test-<name>.py` or `.sh`, staged with `tests/hook_stage.py`: a refused and a passing case per reason, the fail-closed case, the 300 KB case. Run them with `python3` and `/usr/bin/python3` (3.9), and a shell hook's with `/bin/bash` (3.2). A shell guard also replays a corpus with `hook_replay.py`. Result: the suite passes on both interpreters.
6. **Restatements (T4.3).** Grep the repo for every restatement of a rule the change altered (messages, station spec, skills, docs) and correct each now, so the check and the seed see the final text.
7. **Check.** Run `check` with no `--hook`, so the neighbors' remedies also run through the changed hook. Fix each FAIL line, rerun the step 5 suite and `check` once more; what still fails goes to the user. A FAIL in a neighbor you did not change is reported to the user, not fixed in this change.
8. **Ship (H9).** `bash sync-hooks.sh --check`, read what it would copy and wire, then `bash sync-hooks.sh`; commit after it succeeds. Reproduce one case of each guard reason in this working session (a command or edit the agent makes itself; never a spawned or paid session) and read the result where the harness shows it. Record two dated items in `tasks/handoff.md`: read the hook's decision log the day after, and, for a record-only guard, the date to switch it to refusing. Each is done once; a false block found in the log is fixed at its cause with a test (H9.3) through steps 4 to 8, once. Result: the live observation, reported as observed.

A finished step stays finished: a review's fixes are not sent back through the review (T3.4).

## Auditing the hooks

`check` lists every pending hook. Each one is brought to the standard through steps 1 to 8, one hook at a time: guards before advisory and notice hooks, and among guards, the one with the most refusals in recent session transcripts first. The list is processed once; a session that stops partway records the next hook in `tasks/`. A hook with no job left is proposed for retirement, and on the user's yes its manifest entry, its seeded copy and its wiring go together, and, where the repo keeps a `hooks-archive/`, its files move there with a `RETIRED.md` entry. Where that file exists, read it before step 1 of a new hook for a retired hook that did the same job.

## Boundaries

- Never seed a hook that fails `check`, and never mark a new hook `pending`: pending exists for hooks that predate the standard. The checker cannot tell new from old, so a reviewer checks this.
- Never wire a hook into a harness it has no test for (H1.3).
- Never run a paid model call to test a hook; payloads come from captures and transcripts.
