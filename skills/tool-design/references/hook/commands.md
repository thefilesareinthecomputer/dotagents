# Hook commands and results

A hook NAME is the manifest script including its extension. The state folder is `$XDG_STATE_HOME` or `~/.local/state`.

EXECUTE these from the repo root; read them only to change them. Stdlib, no model calls.

```
python3 skills/tool-design/scripts/check_hooks.py check [--hook NAME] [--harness H] [--repo PATH]
python3 skills/tool-design/scripts/check_hooks.py neighbors NAME [--harness H]
python3 tests/hook_stage.py --into <empty dir> NAME        # stage a hook with its helpers; prints its path
python3 skills/tool-design/scripts/build_corpus.py [--days N] | --delete
python3 skills/tool-design/scripts/hook_replay.py STAGED_HOOK CORPUS [--compare OLD_STAGED_HOOK] [--jobs N] [--show changed|all|none]
bash sync-hooks.sh --check                                # preview only
```

- **`check`** prints one line per hook, `PASS`, `PENDING` or `FAIL name: problems`, then a summary. Exit 0 when nothing fails, 1 when a hook fails (fix each FAIL line), 2 on a usage error or manifests that do not load (fix the call or the manifest). For every hook it checks only that some test file under `tests/station-hooks/` mentions the hook's name and that its source refers to `_fail` or `hook_fail` (H3); whether those are real is the hook's own suite's job. A hook with a `contract` (H2) is checked in full; for a guard, each `refuse` fixture must be refused (exit 2, a deny, a block or an ask), each `pass` fixture let through, and each `pass` fixture let through by every neighbor whose binding meets it (same event, same matcher class or no matcher). A reason with `events` is sent only on those events. A crash or timeout is reported, never read as a pass. A pending hook runs no fixtures, so a clean `check` covers the contracted cases only. `"contract": "pending"` marks a hook that predates the standard; a hook with no `contract` fails. `--harness` defaults to `claude-code`; fixtures are sent with the first tool name of each matcher class.
- **`neighbors`** prints the hooks that share each of the named hook's event and matcher bindings, the helpers it loads by name (a regex over its source, so read its imports too), and a `grep` command per helper that lists what else loads it.
- **`build_corpus.py`** reads the last N days (default 14) of session transcripts and writes one file, `<state folder>/agent-hooks/corpus/shell-commands.jsonl` (mode 600): one row per distinct Bash command and folder, `{"cmd", "cwd", "then": "block"|"pass", "why"}`, where `then` is block when any PreToolUse hook refused it. It writes nothing else. Exit 0 done, 1 no Bash call found (nothing written), 2 a missing transcript folder. The file holds the full text of real commands: delete it with `--delete` when the measurement is done.
- **`hook_replay.py`** replays that corpus through a staged Claude Code PreToolUse hook and writes no file. `--compare` runs every row through an earlier version too (stage it from a `git worktree` of the previous commit) and lists each row whose verdict changed: the before-and-after of a change. Rows may also carry `"expect": "block"|"pass"`. Exit 0 when every row with `expect` matches (a corpus with none is a baseline and says so), 1 when one does not, 2 on an input error. A crash or timeout is its own verdict; an ask counts as a block. What the replay finds is locked in as the hook's committed contract fixtures (H2), which `check` enforces everywhere; the corpus itself never leaves the station.
- **`sync-hooks.sh`** (repo root): `--check` lists each file or wiring entry that differs from `hooks/` and exits 1 when one does; with no flag it copies `hooks/` to `~/.claude/hooks`, removes hooks it installed that are gone, and writes the wiring from `hooks/manifest.json`. It does not run `check`: run `check` first (step 7).

## Auditing the hooks

`check` lists every pending hook. Each one is brought to the standard through steps 1 to 8, one hook at a time: guards before advisory and notice hooks, and among guards, the one with the most refusals in recent session transcripts first. The list is processed once; a session that stops partway records the next hook in `tasks/`. A hook with no job left is proposed for retirement, and on the user's yes its manifest entry, its seeded copy and its wiring go together, and, where the repo keeps a `hooks-archive/`, its files move there with a `RETIRED.md` entry. Where that file exists, read it before step 1 of a new hook for a retired hook that did the same job.
