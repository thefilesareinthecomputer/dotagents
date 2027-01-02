# Changelog

What each release changes, newest first, for machines pulling this repo. Releases from 1.0.0 on are numbered; earlier sections are dated.

## 1.6.8 (2027-01-01)

### Fixed

- Sanitize keeps adjacent Markdown scores from creating a numeric identifier across columns. It still detects terms within a cell, in ordinary pipe-separated text and in longer matches.

## 1.6.7 (2027-01-01)

### Added

- The Codex station seed translates shared Markdown subagents into personal roles. The shared worker appears as `general` alongside Codex's built-in worker.

### Fixed

- Agent Review and Agent Conference recognize Codex `exec` events that wrap a complete library call. The probe still flags overlapping, unfinished or unexplained calls and tools outside the library.
- Explicit conference effort overrides now take precedence over saved defaults, preserving the DeepSeek Flash exception. Trigger comparisons distinguish skill file reads from invocation without changing scoring.

### Action needed

- After pulling, refresh Claude Code skill links to remove the retired entry. For Codex roles, review the Subagents plan in the [Codex setup guide](docs/harnesses/SPEC-CODEX.md#shared-subagents) and start a fresh session after applying changes.

### Changed

- Retired `repo-device-sync` to separate safe pulls from release decisions. Use `/repo pull` for one or several repos. `/wrap-up` defaults to dev, updates affected notes and pushes to `develop`. A standalone commit or push stays scoped to that action.
- A queued or automatic release blocks a development push until the risk clears. Explicit releases use a checked PR into `main`. The workflow and template validate PRs targeting `main` and publish after merge. Repository audits check for required CI.
- Closeout leaves spec sign-off, story transitions and build ledgers with their owners. Task lint accepts pending sign-off and still flags stale decisions.
- Codex station sync preserves local memory preferences, including whether chats using web search or MCP tools can contribute.
- Agent Review and Agent Conference Ask prioritize actionable findings. Mandatory gates remain blocking when retries end.

## 1.6.6 (2026-12-29)

### Fixed

- `tests/station-hooks/test-intake.py`: drop two synthetic URL-userinfo test cases that matched the email detector during mirror publish checks.

## 1.6.5 (2026-12-29)

### Action needed

- Stations using Antigravity CLI: run `python3 ~/.agents/skills/agent-harness-configs-sync/scripts/seed.py apply --harness antigravity --element Subagents` to seed translated subagents into `~/.gemini/config/agents/`, then restart open sessions.

### Added

- `agent-harness-configs-sync`: added `scripts/sync_antigravity_agents.py` and wired `.antigravity/seed.json`'s `Subagents` `COPY` row to translate canonical `agents/*.md` frontmatter (verified `agy 1.6.5` `tools`, `model`, `commandExecutionPolicy`, resolved `skills` paths, `subagent: true`, `mainAgent: false`) into `~/.gemini/config/agents/*.md`, tracking managed files in `.sync-antigravity-agents` while preserving unmanaged local agents.

### Documentation

- `README.md`, `docs/harnesses/SPEC-ANTIGRAVITY.md`, `docs/harnesses/CONTROL-GRID.md`, `.antigravity/README.md`, and `skills/agent-harness-configs-sync/SKILL.md`: documented Antigravity CLI global subagent seeding and `agy 1.6.5` verified frontmatter/tool behavior.

## 1.6.4 (2026-12-29)

### Action needed

- Run `bash ~/.agents/sync-hooks.sh`, then restart open sessions.

### Added

- `hooks/_intake.py`: one rule source for skills brought in from outside the repo. `REFUSED_SITES` holds three skill marketplace sites (`skills.sh`, `skill.sh`, `add-skill.vercel.sh`), subdomains included; the installers are `skills`, `add-skill` and the install script in Codex's bundled skill-installer. It reads no file.
- `web_fetch_guard.py` denies a fetch of a refused site; `web_download.py` skips one; `protected_paths.py` denies a shell command that runs an installer or fetches a refused site, in Claude Code and Codex. A command that only mentions one passes.

### Changed

- `AGENTS.md`: state that live code is first-class truth over second-class docs and notes, and check existing code for overlapping implementations before adding new files, modules, or features.
- `spec`, `sprint-board`, `build`, `notes`, `reflect`, `wrap-up`, `repo-device-sync`, and subagents (`advisor`, `build-reviewer`, `build-reviewer-final`, `reader`, `worker`): ground planning, spec/build activation, story start and closeout, slice validation, and wrap-up in live code, active branch, commit history, and working-vs-installed state; add freshness and activation checkpoints, prevent stale-criteria review loops, replace retired `interview-me`/`idea-refine` references in `sprint-board`, avoid duplicating spec criteria across boards and plans, and keep push sync-state bookkeeping inside the commit rather than post-push.

### Fixed

- `hooks/_paths.py`: keep single-quoted literal search patterns for `grep`, `egrep`, `fgrep`, and `rg` out of command-substitution scans in unambiguous shell context while staying conservative for nested shells, heredocs, and ambiguous syntax.
- `notes/scripts/open_loops.py`: accept `Status: building` and `Status: queued` specs alongside `Status: approved` while still flagging `draft`, `proposed`, `parked`, `built, awaiting sign-off`, and partial qualifiers.

## 1.6.3 (2026-12-25)

### Action needed

- Run `bash ~/.agents/sync-hooks.sh` to remove the installed copy of `daily_scan_check.py`, then restart open sessions.

### Removed

- `daily_scan_check.py`: retired to `hooks-archive/daily-scan-check/`. `station_check.py` no longer starts or reports `local-security`'s daily scan; `local-security` schedules and reports its own.
- `agent-harness-configs-sync`: `seed.py` no longer lists `local-security`'s signatures launch agent as a prerequisite, so the prerequisite count is 3.

## 1.6.2 (2026-12-23)

### Added

- `kb`: added shared `templates/release-notes.md` (replacing the `project-kb`-only copy) as the verbose companion to `CHANGELOG.md`, including an `# UPCOMING` section with undated `## STAGED: <VERSION or NEXT>` blocks for upcoming releases and richer shipped sections (`WHAT CHANGED`, `BREAKING / IMPACT`, `ACTION NEEDED`, `WHO HAS ACTED`, `KNOWN ISSUES`). Seeded as `notes-release-notes.md` in both `repo-kb` (now 14 files) and `project-kb` (19 files), with `vault_lint.py` updated to accept `## STAGED: ...` H2s in `notes-release-notes.md`.

### Documentation

- `README.md` and `docs/adr/0001-docs-and-tasks-layout.md`: noted Antigravity's native status line script and recorded the 2026-12-23 layout amendment (`tasks/research/` only and `core-kb` flavors).
- `CHANGELOG.md` and `tasks/`: corrected the Antigravity status line seed command flag from `--only` to `--element` in the `1.6.1` notes and recorded laptop step 4 progress.

## 1.6.1 (2026-12-23)

### Action needed

- Stations using Antigravity CLI: run `python3 skills/agent-harness-configs-sync/scripts/seed.py apply --harness antigravity --element "Status line"` to install the updated Antigravity-native `~/.gemini/antigravity-cli/statusline.sh`.

### Changed

- `kb`: split templates into shared `templates/core-kb/` (12 files) plus optional flavors `templates/project-kb/` (multi-repo/PM, 19 files total) and `templates/repo-kb/` (concise single-repo code KB, 13 files total), with repeatable `--flavor core|project|repo` support in `vault_scaffold.py`. Removed the redundant `skills/kb/templates/user-story.md` so Feature and Story templates live in one home (`sprint-board/references/anatomy.md`).
- `sprint-board`: aligned Feature and Story templates (`references/anatomy.md` and `scripts/board_scaffold.py`) with `Owner`, `State: New`, `Created/Started/Closed date`, `Parent`, `Branch`, Feature `COMMENTS`, and Story `COMMENT DRAFTS`, and updated `board_lint.py` and `board_state.py` to recognize them.
- `repo` and `deep-research`: consolidated raw and working research into `tasks/research/` only (removed `docs/research/` and moved `codex-customization.md` into `tasks/research/`); verified conclusions graduate into `docs/SPEC.md`, `docs/adr/`, or `docs/designs/`.
- `compact-notes` and `gather-learnings`: broadened `compact-notes` chat summarization to handle any unstructured verbose text or scratchpad dump alongside meeting transcripts, and expanded `gather-learnings`'s `notes-updates.md` scope to cover general project updates (team/ownership changes, new EPICs/assignments, status/scope shifts) as well as delivered artifacts.

### Fixed

- `.antigravity/sources/statusline.sh`: rewritten natively for Antigravity CLI's verified `statusLine` JSON schema (`agy 1.6.3`) - renders compaction-aligned `.context_window.used_percentage` (`<pct>% compact (<active>/<window>)`), active-family `.quota` buckets (`5h`, `daily`, `weekly` remaining + reset countdown, omitted when absent), `.cost.total_usd`, deduplicated `.model.effort`, `.cycle_mode`, git dirty/ahead counts, and running subagent/task counts in one `jq` pass with ANSI/control-character sanitization. Added dedicated unit tests in `tests/test_statusline.py`.
- Cross-repo doc sweep: updated stale `skill-design`/`hook-design` references in `CONTRIBUTING.md` and `hooks-archive/AGENTS.md`, updated command and `skills-archive/` counts in `docs/SPEC.md`, updated `docs/harnesses/SPEC-ANTIGRAVITY.md` and `skills/agent-harness-configs-sync/SKILL.md`, and closed the resolved Proofread question in `kb/notes-questions.md`.

## 1.6.0 (2026-12-22)

### Action needed

- Each machine: run `bash sync-skills.sh` to link `kb` and `tool-design` and prune the retired `project-knowledge-vault`, `hook-design`, `skill-design` and `cli-design` links. Run `bash sync-hooks.sh` to update the one-line standard path comment in `~/.claude/hooks/reaper.py`.

### Added

- `kb`: replaces `project-knowledge-vault` as the sibling skill beside `kg`, organizing templates under the `*-kb/` convention (`templates/project-kb/`, `templates/repo-kb/`, `templates/deliverables/`, and flat standalone document templates at `templates/`). Keeps `KB_REFERENCE_VAULTS` with `PKV_REFERENCE_VAULTS` fallback and loose Markdown file-contract coupling.
- `tool-design`: consolidates `hook-design`, `skill-design` and `cli-design` into one compact index skill (`<= 90` lines) pointing to `lib/standards/` with on-demand reference folders (`references/skill/`, `references/hook/`, `references/cli/`), shared scripts under `scripts/` (one canonical `procguard.py`), and merged trigger and behavior evals.

### Removed

- `project-knowledge-vault`, `hook-design`, `skill-design` and `cli-design`, archived to `skills-archive/` via `git mv`; legacy names stay as routing phrases in `kb` and `tool-design`. Active skill count is now 36.

### Changed

- `fast`: split into `## For any agent` (universal core for preloaded `worker` subagents and main sessions) and `## For the main session` (session-only rule re-reading and approval gates).
- Live references across `README.md`, `docs/`, `lib/`, `hooks/AGENTS.md`, `hooks/manifest.json`, `hooks/reaper.py`, `skills/AGENTS.md`, sibling skills, `tests/` and `tasks/audit/session_drift.py` updated to `kb` and `tool-design`.

## 1.5.0 (2026-12-22)

### Action needed

- Each machine: run `bash sync-skills.sh` to link `proofread` and prune the retired `goldfish` and `ai-slop-magic-eraser` links.

### Added

- `proofread`: one skill replacing `goldfish` and `ai-slop-magic-eraser`. Runs six modes (`spec`, `doc`, `skill`, `cli`, `code`, `tone`), fans out up to three fresh-context read-only `reader` subagents (`facts`, `structure`, `tone`), merges findings into one location-ordered list before the main session verifies and edits, and handles pasted text or scoped typo fixes in-session without spawning readers. Carries `slop_check.py`, its fixtures, tests, curator evals and merged trigger cases.

### Removed

- `goldfish` and `ai-slop-magic-eraser`, moved to `skills-archive/` via `git mv`; both names stay as routing phrases in `proofread`'s description.

### Changed

- `AGENTS.md`: two grammar fixes and one trailing space removed.
- `repo`: the standard says what unblocks a merge when a required check was never started: the user raises the Actions budget, or removes the required check, merges and restores it.
- Live references in `README.md`, `agents/advisor.md`, `docs/SPEC.md`, `docs/knowledge-management-kit.md`, `lib/AGENTS.md`, `lib/standards/readme-rules.md`, and sibling skills (`agent-team`, `cli-design`, `cmon`, `deep-research`, `skill-design`, `spec`) updated to `proofread`.
- `README.md`: updated from a doc-mode `proofread` pass (removed five nonexistent `commands/*.md` rows, aligned `lib/`, `skills/`, `.<harness>/` and CLI table notes with the repo, and applied verified tone edits).

## 1.4.1 (2026-12-22)

### Changed

- `repo`, `repo-device-sync`: when GitHub will not start jobs on a private repo (its included Actions amount is used up), the release runs its checks locally and the tag is created by hand with the workflow's own command.

### Fixed

- `docs/harnesses/SPEC-CLAUDE-CODE.md`: the pointer to the retired hooks' record is plain text, where it was a link a published copy could not follow.

## 1.4.0 (2026-12-22)

### Action needed

- Each machine: read the preview, then `bash sync-hooks.sh` and reseed the Claude Code settings in one sitting, and restart open sessions. The plan then lists eleven retired permission rules to remove from the station's settings by hand.
- Codex: seed the `Command rules` and `Hooks` rows, then trust the one hook in `/hooks`. Copilot: seed `Settings` and `Launch flags`, then open a new shell.

### Removed

- Eight Claude Code hooks, moved to `hooks-archive/` with the reasons in its `RETIRED.md`: `guard-rm.sh`, `background_guard.py` and `reject_published_copy_edits.py` (their decisions are in `protected_paths.py` now), `tone_guard.py`, `memory-routing.sh`, the `skill_description_lint.py` binding, `guard_quoted_approval.py` and `web_session_end.py`. Six hooks stay wired. A shell call starts two hooks where it started four, and no hook starts `jq` or `perl` for a delete any more.

### Added

- `protected_paths.py`: decides destructive deletes, detached work and edits inside a published copy, with the same decisions the three retired hooks gave. Every check that applies to a call runs, and a deny beats an ask.
- `memory_lint.py`: refuses a new memory file when its folder already holds 100; edits, the index and removals pass.
- `.codex/`: a station rules file (`prompt` for a push, a recursive delete, `git clean`, `wget` and `curl -O`; `forbidden` for a recursive delete of a root or `.git`, the detacher programs and debuggers) and one hook, the path guard on shell calls.
- `.copilot/`: one alias line for interactive sessions carrying the telemetry and export switches and the tool denies; `remoteExport: false` in the seeded settings.
- `.antigravity/`: ask rules for recursive deletes, `git clean`, `find` and downloads; deny rules for the detacher programs and the installed hook folders; `grep` and `rg` leave the allow list.
- `agent-harness-configs-sync`: a shell-profile row may hold `aliases`, written as one `alias` line each, limited to a program name, flags and single-quoted arguments.

- `build`: `slices.py park SLUG --reason TEXT` sets a stopped build aside, moving its ledger and saved runs to `tasks/build/_parked/` with the reason, and `slices.py resume SLUG` brings it back. Until now a ledger left `tasks/build/` only through a passing `final`, so a build the user stopped stayed on the Claude Code status line and in `wrap-up`'s open-build check in every later session. A parked build shows in neither; `status` lists it as parked, every other command that names it says how to resume it, and `resume` names a slice whose start commit is not in the current branch's history. The skill says to park a stopped build in the same turn, and `wrap-up`'s open-build message names the command.
- `repo`: the standard says a push to `develop` starts no workflow run: checks run on a pull request into `main`, the tag job after the merge, and everything else locally.
- `repo`: `tasks_lint.py` names a spec in `tasks/` whose own Status line says it is built and verified, parked, superseded or awaiting sign-off, without waiting for it to go untouched.
- `sprint-board`: a spine item given to `board_scaffold.py` may carry a `body`, and the script writes it into the template's fields, so a whole board is generated in one run. An unknown, missing or misshapen body key exits 2 and names the item and the key. Text that would close its block (a line of four backticks), a title of more than one line and a criterion naming anything but story ids are refused the same way.

### Fixed

- `protected_paths.py`: an error inside its decision ends in exit 2 with a reason, where it ended in exit 1; an ask is a refusal for a subagent as for a headless seat. A search filter that selects by shape alone (`--include '*.*'`), a plain read or copy out of `~/.claude`, and a memory file write no longer ask or refuse. A 300 KB command is answered in under a second, where it ran past the hook's time limit.
- `protected_paths.py`: a Codex `apply_patch` is read as a file write.
- `content_guard.py`: a commit message or pull-request body taken from a here-document inside a substitution (`-m "$(cat <<'EOF' ... )"`) is read; a command is parsed once per call; a relative body file is read in the folder `gh` runs in.
- `protected_paths.py`: a word held together by a space character the shell does not split on (a line separator, a no-break space) beside a backtick no longer sends the path reader into itself until it crashes.

### Changed

- Seeded Claude Code settings: ask before an edit of the settings files, `CLAUDE.md` and `rules/`; deny an edit of the installed hooks and git hooks, a read of `~/.claude/state`, and `nohup`, `setsid` and `daemonize` as a command. Nine ask rules for removed scripts and the clipboard rule that matched prose are retired; the clipboard rule now names `osascript`.
- `repo-device-sync`: the content check runs once per push, by the installed `pre-push` hook where it is installed; the security review runs when a push changes hooks, settings, permission files, tooling that scans, seeds, syncs or publishes, or what an agent may do.
- `reflect`: removals are applied before additions, and one `memory_lint.py --check` run replaces the two hand-run loops.
- `AGENTS.md`: the rules are reworded and regrouped. New: notes, spec and plan resolution and backlog upkeep are part of the work; the final message after an increment of work is short enough to read quickly. The clean-up rule now names tmp, temp and scratch folders. No longer in the file: the pointer to `rules/tests.md`, the list of skills that build on the shared standards, the examples of silent code paths, and the manifest step for a subagent that needs downloads.
- `skills/AGENTS.md`: code for deterministic operations and the smallest fix for everything else; a new hook, gate or wrapper only on the user's ask.
- `compact-notes`, `frontend-aesthetics`, `gather-learnings`, `goldfish`, `my-security-review-checklist`, `refcopy`, `scan`, `update`: model-invocable again.
- `agents/worker.md`, `agents/reader.md`: a worker is started only when the user asks for a fan-out or a skill names it; neither is used for memory files.
- `reflect`: memory work is done by the session's own agent, never handed to a subagent.
- `repo`: `tasks_lint.py` names a file left directly in `tasks/` for a week that is not the plan, the handoff, a standing reference or a spec.
- `spec`: a spec holds an `## Intent` section (the user's statement of the outcome in their words, and the agent's restatement), and `spec_check.py` reports one without it; before a new spec the skill names any spec in progress and what starting a new one defers; a Status line says building, queued after a named spec, or parked.
- `build`: a slice may be done another way when the change still serves the spec's intent and is written into the spec first.
- `agent-conference`, `agent-review`: the user's intent is settled by the spec skill's interview steps.
- `notes`: every mode first closes what the session's work finished (stories, spec slices, plan lines, loose working files), with evidence, and says what is missing on the rest.
- `docs/harnesses/SPEC-CODEX.md`, `SPEC-COPILOT.md`, `SPEC-ANTIGRAVITY.md`, `SPEC-PI.md`: a dated section of what was observed or read on 2026-12-20.
- `docs/harnesses/CONTROL-GRID.md`, `SPEC-CODEX.md`: how each harness holds a path deny in settings. Codex's filesystem `deny` entries are recorded as observed on 0.179.0, with the second `/**` entry a folder glob needs; Copilot's `deniedPaths` setting and Antigravity's rule matching are recorded from their own documentation.
- `tasks/`: eight older review, plan and spec files had a home path or a station term replaced with a placeholder by `sanitize.py copy`.
- `docs/harnesses/CONTROL-GRID.md`: cells updated from each maker's documentation as of 2026-12-20 and from one station's config folders; new rows for a skill only the user may invoke, rules scoped to paths and where a hook is registered; the hook rows now say which guards another harness can run, tool by tool.

## 1.3.3 (2026-12-19)

### Action needed

- `bash sync-hooks.sh`, then restart open sessions.

### Fixed

- `protected_paths.py`: a grep, rg or sed pattern after a shell keyword (`do`, `then`, `if`, `while`) is read as a pattern, not a file glob.
- `protected_paths.py`: a command that only lists or sizes files (`ls`, `du`, `stat`, with `sort`, `head`, `tail`, `wc`, `uniq`, `cut`, `column` or `echo` beside them, nothing defined, substituted or written to a file) is not a read of an env file it names.
- `protected_paths.py`: text run by `bash -c` and similar is parsed as a shell command, and zsh glob qualifiers that run code are refused in the spellings it knows.
- `protected_paths.py`: a `jq` filter is read as a filter, so a dotted name in it is a JSON path; the file after the filter is still read.
- `protected_paths.py`: a here-document fed to `cat`, `tee`, `git` or `gh` is data and names no file. One fed to an interpreter names the paths its code holds as whole string literals and the commands it hands to a shell, so a path inside text the code writes is text.
- `content_guard.py`: a PR body file written earlier in the same command from a literal here-document is checked from that text; a body the command may not have finished writing is still refused. A command continued across lines, or holding a second line, is read whole.
- `content_guard.py`: the detector loads only for file writes and for shell commands that name `git` or `gh`.
- `background_guard.py`: one background job waited for by its own PID (`cmd & pid=$!; wait $pid`) is not a detach, and `<&0` and `<&-` are not a background job.
- `memory_lint.py`: after a write it checks the written file only and prints nothing when that file is clean; forward links are no longer reported. `--check` notes an index title under five words, a project or reference memory with no `review_by` date or a passed one, and a `~/` path that no longer exists.
- `reject_published_copy_edits.py`: an unreadable folder above the target blocks again on Python 3.14 and later.
- `sanitize`: Base64 runs holding `-` or `_` are decoded both as one mixed alphabet and with stray `+` or `/` removed, so a term is found either way, with no Python 3.15 decoder warning.

## 1.3.2 (2026-12-19)

### Changed

- Removed cross-repo and missing-skill pointers from `notes` (`doc-roles.md`, `open_loops.py`, `test_open_loops.py`), `project-knowledge-vault` (`vault-in-a-repo.md`), `sprint-board` (`board_query.py`), and `procguard.py` (synced across all copies) so standalone kit skills carry no dangling references.

## 1.3.1 (2026-12-19)

### Changed

- Subagents (`my-security-reviewer`, `researcher`, `worker`), `commands/advisor.md`, and skills (`reflect`, `compress-media`, `my-security-review-checklist`, `skill-design` references): removed unnecessary station-hook references, stale `background_guard`/`procguard.py` requirements, and maintainer/version notes so prompts stay portable and focused on the task. `ollama_exposure_check.py` still runs at session start via `station_check.py`.

## 1.3.0 (2026-12-18)

### Action needed

- On a station that still has the claude-mem plugin: back up `~/.claude-mem/claude-mem.db`, then run `claude plugin uninstall claude-mem@thedotmack --scope user` and `claude plugin marketplace remove thedotmack` before reseeding the Claude Code settings. The seed no longer holds the plugin as disabled.
- Run `bash ~/.agents/sync-hooks.sh --check`, read it, then `bash ~/.agents/sync-hooks.sh`: seven hooks are retired and their wiring goes with them. Then reseed the Claude Code settings (`seed.py plan --harness claude-code`, then `apply`), which adds the permission rules that replace four of them. Restart open sessions.

### Changed

- Hooks: 14 are wired, down from 21, and 4 run on a shell command, down from 10.
- `protected_paths.py` takes over `shell_write_guard.py`: a shell write aimed at the harness settings, the installed hooks, the installed git hooks or a repo's `.git/config` and `.git/hooks` is denied by `aimed` rules in `protected-paths.json`. The reader is `write_targets` in `_paths.py`.
- `protected_paths.py`: the question before a shell write into `~/.claude` no longer fires for the script an interpreter runs (`python3 ~/.claude/skills/x/y.py`), nor for a path that only sits in the text a here-document's code writes; that code counts the paths it names as whole literals, and a relative write after a `cd` into the folder. In a replay of 31,122 real commands the hook's stops fall from 782 to 364.
- `background_guard.py`: a job the same command waits for (`a & b & wait`) passes; a `&` inside a subshell is still refused.
- `guard-rm.sh`: a variable the same command sets exactly once, from `mktemp -d` or to a literal temp path, is read as that folder when the bare variable is the target.
- Seeded settings: deny rules for `lldb`, `gdb`, `debugserver` and `DevToolsSecurity`, for a `--no-verify` commit or push, for a write or unset of the global `core.hooksPath` and for the git hooks installer's `--uninstall` and `--force`; ask rules for a clipboard read, `wget`, `curl -O` and `curl --remote-name`. The ask rule for `slices.py --no-subagent-hook` is gone.
- `build`: `slices.py close` and `final` read a review file on its own content; no harness record is needed, and `--no-subagent-hook` is kept as a flag that changes nothing.
- `_paths.py`: a bare `.` argument no longer marks a here-document as shell code; `.` counts only as the command word.
- `deep-research`: the house rules and anti-patterns keep to research method. The text about this repo's outbound check and downloader is gone, and so are the repeats of the concurrency ceilings, model pinning and per-researcher budgets that Phase 2 and the prompt templates already state. The skill names no hook and stands on its own.
- `deep-research`: the house rules no longer name this repo's outbound check or its downloader, so the skill stands on its own: a brief is written in general terms, and a download is scanned before use with whatever the station has.

### Removed

- `shell_write_guard.py`, `guard_git_bypass.py`, `deny_debugger_attach.py`, `download_guard.py`, `memory_pressure_gate.py`, `auditor_verdict_record.py` and `ask-clipboard-reads.sh`, with their tests, to `hooks-archive/`. Not carried over: the refusal of `curl -o FILE` and the per-host pacing of shell fetches, `git -c core.hooksPath=...` on one command, the memory gate on tool calls, and the check of a subagent's claim to have written a file.
- claude-mem leaves the Claude Code seed: its `enabledPlugins` entry, its marketplace, `CLAUDE_MEM_TELEMETRY`, its two seed rows and the local API token prerequisite. `SPEC-CLAUDE-CODE.md` section 3.1 and the `update` profile for it are removed. The path guard's rule for the plugin's launcher folder and the matching deny rule stay.

### Fixed

- `scan` tests: two tests took the machine's scan lock and queued behind a real scan; each now uses its own.
- `sanitize` tests: the git hook tests put the running interpreter first on `PATH`.
- `guard-rm.sh`: a quoted or escaped target beside a literal temp path (`rm -rf /tmp/x "/somewhere/else"`) passed unread; a quote or backslash in an rm's arguments now keeps the call out of the temp pass, so it is asked about, and refused for a subagent.

## 1.2.1 (2026-12-18)

### Fixed

- `kg`: the nonstandard eval corpus keeps its research notes in `intake/`. The folder's earlier name, `inbox/`, matched the publish exclude, so a published copy lacked the two notes and `test_explore_eval.py` failed there. The battery and the test name the new path.

## 1.2.0 (2026-12-18)

### Action needed

- Run `bash ~/.agents/sync-hooks.sh --check`, read it, then `bash ~/.agents/sync-hooks.sh`: it removes the retired claude-mem hooks and `harness_version_check.py`, installs `guard_quoted_approval.py`, and updates the path guards, the download guard and `web_download.py`. Restart open sessions afterward.
- Reseed the Claude Code settings and status line: `python3 ~/.agents/skills/agent-harness-configs-sync/scripts/seed.py plan --harness claude-code`, then apply each row it lists (the claude-mem plugin held as disabled, `statusLine.refreshInterval`). Back up `~/.claude-mem/claude-mem.db` before uninstalling the plugin on a station that still has it.
- `python3 ~/.agents/skills/agent-harness-configs-sync/scripts/seed.py plan --harness all --check` must then print "nothing to do".

### Changed

- The kit includes paired routing examples and behavior cases for each skill. Skill design checks scoring criteria and excludes manual invocations from automatic probes. Previewing probe costs leaves skill links alone. Conflicting edits stop automatic restoration.

- KG search drops the global importer bonus. Markdown search favors notes that cover several clues across headings. Explorer accepts supplied wording with `--alt` and traces routes from several origins to one shared `--waypoint` within the existing page budget. Verify the matching passage before treating terms as equivalent.
- Kit skills can draft a single learning, plan stories, shorten a passage or prepare a handoff without running a full review. [Invocation guidance](docs/knowledge-management-kit.md#choose-how-to-invoke-a-skill) explains how to include manual skills in a longer request.
- Project workspaces now include a one-page design approach template. The kit can use separate notes and code folders. Workspace setup checks for collisions with shared deliverables.
- The [Knowledge Management Kit](docs/knowledge-management-kit.md) supports standalone handoffs, user and agent run sheets, technical PR reviews and scoped proofreading. New vaults use relative Markdown links. Local heading checks accept legacy wikilinks. The reusable North Star and PR review templates moved to the templates root. Seeded filenames are unchanged.

- claude-mem is retired: the seeded settings hold `claude-mem@thedotmack` as disabled, and its three supervising hooks (`claude_mem_health.py`, `claude_mem_last_session.py`, `daemon_restart_storm.py`) moved to `hooks-archive/claude-mem-supervision/`. After pulling, run `bash sync-hooks.sh` to remove them from a station, and back up `~/.claude-mem/claude-mem.db` before uninstalling the plugin there. `AGENTS.md` and the `fast` skill no longer point at claude-mem's tools.
- `AGENTS.md`: repo paths are written from `~/.agents/`, and the session-memory line names which harness has it.
- `repo-device-sync`: a feature or story branch is deleted, locally and on origin, once its pull request merges (never `develop`, `main` or a branch with an open pull request); the no-deletion rule covers divergence only. The `repo` standard says the same beside its merge settings.
- `protected_paths.py` and `shell_write_guard.py` (through the shared `_paths.py`): pattern text is no longer read as a path. The script operand of `sed`, a `grep` or `rg` pattern that follows `;`, `|`, `&&` or a newline, and a `find` pattern whose last part is wildcards only were being read as an env-file glob: 33 of 31,073 real commands in a 14-day replay change from refused to passed, and none from passed to refused. Only a word that is certainly the pattern is skipped: the file after a pattern file (`grep -f pats.txt FILE`), after `--`, or beside a command substitution is now read as a path, where it was taken for the pattern and passed. Reaches a station when its hooks are next synced.
- Claude Code status line: beside the branch, `+N` for the files not committed and `↑N` for the commits not pushed (`↑?` with no upstream), from one git call. During a `build`, the build's step list prints above the two lines; outside one, nothing is added. The seed now sets `statusLine.refreshInterval` to 3, so the line reruns every 3 seconds as well as on session events. Reaches a station when its status line and settings are next seeded.
- `build`: `slices.py show SLUG` (or `show --ledger PATH` for an archived build) prints the build as a step list: a header with the count of validated slices and the current activity, then a row per slice with its mark (not started, being worked on, completed and waiting for its review, validated, failed), a cell per gate and its title, one line of gates by name under the open slice (failed first, passes, fails without the change, review) and one line of closing gates (full suite, final review) once every slice is closed. A gate's failure is read from the saved runs, which the ledger does not record. `start --spec PATH` keeps the spec in the ledger, and `show` then lists that spec's plan rows, the ones not started included. The ledger and each saved run are written through a temporary file and a rename, so a reader never sees one half written. `show` reads only regular files of at most 1 MiB, and a spec only inside the repo, since a ledger arrives with a cloned repo. An archived build whose spec has since moved lists its slices by the ledger's own titles and says so on stderr.
- `build`: the second failing review of one spec requirement, a slice's or the final's, stops new slices and reviews until `slices.py design` records what the design assumes, what the failures share, and the user's answer.
- `spec`: a requirement the user did not state is marked `(agent's own)`; `spec_check.py` passes it without a quote and lists it for the user's yes.
- `auditor_verdict_record.py` (SubagentStop): any subagent's first-person claim to have written a file is checked against its own transcript and the disk, and an unbacked claim is shown to the user; it never blocks.
- `guard_quoted_approval.py` (PreToolUse on Agent and SendMessage, new, record-only): logs each brief or message that claims the user's approval without quoting what the user typed in the session. SendMessage joins the hook matcher classes as `message`.
- Releases are a patch by default: `version.py release` with no size is a patch, minor or major only on the user's word or when the change's impact calls for it, and the `repo` audit warns when a `.dev` on `develop` already presets a minor or major release.
- `build`: a failing final review that fails a requirement by name counts against that requirement, not against every requirement of the failed slice; a failed slice with none of its requirements failed by name still counts against all of them. `/build` uses only the active rows of a plan, and `close` no longer reports every earlier slice as passing when the `--real` ones were left for `final`.
- `notes`: a handoff note's Next item holds the steps in order, the code they touch and what the session learned about them; rulings and gotchas recorded elsewhere are left out.
- `kg`: `recent` shows one `uncommitted` row above the commits (the files `git status` reports) and, in a folder with no git, each text file by modification time; `graph` on a file adds `same-folder` and `same-family` rows, labeled `path`. In a repo whose own git config defines a filter, the `uncommitted` row is left out with the reason, and `git status` is not run.
- `docs/harnesses/SPEC-CODEX.md`: a Hooks section records, from a live probe on codex-cli 0.178.0, what a `PreToolUse` hook's answer does to a tool call. Exit 2 with a reason on stderr and a deny JSON on exit 0 both deny the call and pass the reason to the model; `additionalContext` reaches the model; exit 1 and a decision of `ask` each let the call run with no notice. No hook is wired into Codex by this change.
- `build`: streamlined. `slices.py close SLUG --defer-review` checks a slice by its command now and leaves its review to the final review of all slices together. The count-based review stops named above apply only with `BUILD_STRICT_REVIEW=1`. `SKILL.md` is cut to the steps an operator runs, and the two build reviewer definitions are shortened to match.
- `protected_paths.py` and `shell_write_guard.py` (through the shared `_paths.py`): a quoted command string is read as commands whatever spells its flag. It counted as code only after the exact words `-c`, `-e` or `eval`, so a read inside `bash -lc '...'`, `python3 -Ic`, `perl -ne`, `watch '...'` or `ssh host '...'` passed. Now a flag that ends in c or e, alone or last in a cluster, marks code, and so does a command that names a shell or a program that runs one. A replay of 31,294 real commands changes no verdict. Stations get it at their next `bash sync-hooks.sh`.

### Removed

- `harness_version_check.py` (a station_check.py check): it ran the task skill's bench, removed earlier, and failed at every session start.

### Fixed

- `protected_paths.py` (with `_paths.py`): regex text in a here-document fed to a program (`.*?`, `[0-9.]*`) no longer reads as an env-file glob, and a command that runs or reads a `~/.claude` file while redirecting its output elsewhere (`> /tmp/run.log`) no longer asks as a write into `~/.claude`. Real reads, writes and uses of env files and writes into `~/.claude` still refuse.
- `shell_write_guard.py`: inline code in a here-document that writes counts only the paths that code names, so a Python edit of a notes file followed by an `ls` of an installed hook is not refused as a write into the hooks.
- `auditor_verdict_record.py`: a build reviewer's file written after `cd /tmp` or from a Python heredoc is recorded; before, only a literal `> /tmp/<name>.json` redirect counted, so such final reviews were refused. The refusal now says how the reviewer writes its file.
- `agent-mail`: in a repo with several agent roots, the one that holds an `inbox/` is used without asking; `AMBIGUOUS_ROOT` is left for none or more than one. A harness seed folder named `.cursor/` at a repo root no longer blocks mail to that repo.

## 1.1.1 (2026-12-16)

### Fixed

- `docs/harnesses/README.md`: the folder convention's opening line no longer miscounts the rules under it.

## 1.1.0 (2026-12-16)

### Action needed

- Run `bash ~/.agents/sync-skills.sh` and `bash ~/.agents/sync-hooks.sh`: `claude-code-configs-sync` is renamed `agent-harness-configs-sync` (and `seed_drift_check.py` now points to `skills/agent-harness-configs-sync/scripts/seed.py`).
- Reseed the Claude Code settings with `agent-harness-configs-sync` and remove the retired deny rules its plan lists.
- Run `bash sync-hooks.sh` again: it now writes `onFailure: block` on every PreToolUse hook handler, so a guard that crashes, times out or prints invalid output refuses the call instead of letting it through (Claude Code 2.1.295 or later). `sync-hooks.sh --check` names each handler that lacks it. Restart sessions afterward.
- After pulling, delete any leftover local `specs/` folder (it can hold only `__pycache__` and `.DS_Store`), then run `python3 skills/agent-harness-configs-sync/scripts/seed.py plan --harness all --check`.

### Fixed

- Background and debugger hook tests declare their bound harness instead of inheriting the parent agent, and cover matching Claude Code and Codex shell decisions.
- `protected_paths.py` no longer treats regex wildcards like `.*` or `.*?` as env files.
- `slices.py` skips rerunning earlier `--real` slices on intermediate closes (running them once at `final`) and treats non-executable docs/notes commits (`tasks/`, `docs/`, `kb/`, `README.md`, `CHANGELOG.md`, `CONTRIBUTING.md`) as no code move.
- Sanitize no longer reads a document's section or figure number (four dotted numbers under 20 after `Figure`, `Fig.`, `section` or `§`) as an IP address.
- The push content check is more accurate on branches that took in other work, and its report is easier to read.
- Claude Code settings seed: the env-file deny rules hold anywhere on disk and name the secret files (`.env`, `.local`, `.*.local`, `.production`, `.development`, `.staging`, `.test`, `.keys`, `.vault`); example env files are no longer denied, and env files with other suffixes are left to the `protected_paths.py` hook. The single-slash rules, whose anchor was ambiguous, are replaced by `~/.claude/...` rules.

### Changed

- `seed.py apply` and `sync-hooks.sh` print one line telling you to restart open sessions when they have written a settings file.
- Antigravity settings seed: the `statusLine.padding` key is gone, since the CLI drops it when it rewrites its settings.
- `publish-mirror.sh` publishes `seed.json`, `README.md` and `sources/` from the root `.claude/` and `.cursor/` folders and holds back everything else in them; it rewrites the whole-folder `/.claude/` rule it once seeded in a target's ignore file (a dry run says it would and judges the file as the real run will leave it), refuses when another un-ignore rule there would be switched on or when any other rule would ignore a published file, and puts the ignore file back when that check refuses.
- Antigravity seeds its own `.antigravity/sources/statusline.sh`; `.claude/sources/statusline.sh` is the Claude Code status line only. No harness folder reads another's sources.
- Claude Code settings seed: `skill-creator` and `mcp-server-dev` are listed as installed and off.
- `agents-archive/` holds retired subagents and `RETIRED.md`, the record of why each left; `curator` and `ai-engineer` moved there from `skills-archive/agents/`.
- **Breaking:** the `specs/` folder is gone. Each harness's seed manifest and templates live in its root dot-folder: `.claude/` (`seed.json`, `sources/`), `.codex/`, `.copilot/`, `.antigravity/`, `.cursor/`, `.goose/`, `.pi/`; the Ollama gate and tunnel scripts live in `.ollama/sources/`. Every station spec (`SPEC-<HARNESS>.md`) and shared contract (`SEEDING-SHAPES.md`, `HARNESS-PROFILES.md` and the rest) lives in `docs/harnesses/`. A script or note naming a `specs/...` path needs the new path.
- `seed.py` reads a harness's table only from `.<harness>/seed.json`; the `specs/<harness>/seed.json` fallback is removed.
- `content_guard.py` surfaces identifiers in `docs/harnesses/` and in the agents repo's harness dot-folders instead of `specs/`.
- Research evidence moved from the legacy root folder to `tasks/research/`; the source-checked Codex reference lives in `docs/research/`, with KB navigation and preserved research-path content reporting.
- The notes skill's handoff check (`open_loops.py`) also reads the handoff note: one Next item, the spec it names present, passing `spec_check.py` and fully approved, and every State line shown by a command.
- Story, feature and work-item IDs are no longer treated as sensitive.
- Eval batteries declare the purposes their tasks measure; the battery lint checks several batteries at once.
- `answer_eval.py verdict` judges per model and pairs tasks within their battery; how often the tool was chosen and the headroom are reported beside pass, and bytes read count as cost.
- `answer_run.py` gives every arm git history through `repo-history log [PATH]`, `show REV[:PATH]` and `blame PATH [REV]` (`repo_history.py`, no git flags passed through, no user git config), scores a timeout or turn cap as wrong, renames a repo's own `.claude/` and `CLAUDE.md` in each trial copy, and copies corpora with clone-on-write where the disk allows.
- History snapshots keep no source path or identity in their `.git`, build from shallow clones, and a folder corpus no longer ships its own `.git`.
- `notes` handoff mode closes the session's chores (agent mail, commit and push, temp files, small fixes) before writing the note, which carries only decisions for the user and planned work; `wrap-up` resolves agent mail instead of listing it.
- `hi` reports one item: the handoff's Next, its done line and any decision blocking it, then asks to start it. Later items, rulings and other open decisions are not reported.
- `notes` handoff note opens with one Next item, keeps work for later under a "Later - not the next session's work" heading, and leaves what shipped to `git log`.

### Added

- `project-knowledge-vault`: a `notes-release-notes.md` note in the vault seed, one dated section per release (`## YYYY-MM-DD-<VERSION>`) with what changed, the steps a reader must take and who has taken them; the contract and both index templates list it. `vault_scaffold.py` adds it to an existing vault on a rerun.
- Status lines (Claude Code and Antigravity): a third limit after session and weekly, shown when the input carries a gateway spend limit and labeled by its period (`monthly` in the usual enterprise case). Re-apply the status line row to install it.
- `seed.py`: a `POINTER` row may set `links_to`; a station path that is a link to that repo file then counts as in parity. The Codex rules row sets it to `AGENTS.md`.
- `.copilot/` station sources with native shared-skill discovery, a non-overwriting global guidance pointer, and the existing four-key settings fragment; `agent-harness-configs-sync` documents Copilot's plan, apply, and verification mode.
- `.codex/` station sources with native shared-skill discovery, a non-overwriting global guidance pointer, and the existing six-key privacy fragment. Codex sources moved from `specs/codex/`; active references follow the move.
- `.antigravity/` root folder (moved from `specs/antigravity/`) with `SPEC-ANTIGRAVITY.md` updated for `agy 1.5.31`, `seed.json`, `sources/` (`AGENTS.md`, `settings.json`, `skills.json`), and `README.md`; `seed.py` now checks `.<harness>/` before `specs/<harness>/`, and `agent-harness-configs-sync` (renamed from `claude-code-configs-sync`) handles per-harness modes (`claude-code`, `antigravity`, `codex`, `all`) in one skill.
- `docs/HARNESS-ARCHITECTURE.md`: high-level cross-harness architecture map (config roots, sandboxing, permissions, hooks, invariant 7 switches, and seeding layout).
- Shared `statusline.sh` wired for both Claude Code (`.effort.level`) and Antigravity (`.model.effort`), plus Antigravity support in `hooks/_input.py` and `slices.py` (`hooks.json` guards and `--no-subagent-hook`); `build-reviewer-final` moved from `opus` to `sonnet`.
- `notes/scripts/open_loops.py` names uncommitted work, unpushed commits, a branch with no upstream and unprocessed agent mail, and exits 1 on any.
- `answer_eval.py` snapshot corpora take an `overlay` folder laid over the pinned commit, and may hold several pinned repos side by side with keys that need a hit in each; a snapshot from a shallow clone is scanned with ClamAV unless refcopy's table records that commit as scanned clean.
- `refcopy` records each clone it brings in or updates in its table's `clones` section: the commit, when it was cloned, and when it was scanned.
- `lib/standards/access-control.md`: the rules every hook and permission-settings change answers (what is protected, native rules first, deny or ask, fail closed, use not mention, one rule in one place, proof before reliance).
- `hook_replay.py` runs a Python hook in-process in worker processes, so a replay of two weeks of commands takes seconds instead of minutes; a hook that crashes counts as a crash.

### Removed

- The retired `_RESEARCH/` folder name is gone from `publish-mirror.sh` (exclude list, required anchor, seeded ignore file), the sanitize gate's working folders and the measure script. Research notes live in `tasks/research/` and source-checked references in `docs/research/`.
- `specs/drafts/` and its decision-hook draft: moved to `hooks-archive/decision-hook/`; its tests no longer run in the full suite.

## 1.0.1 (2026-12-14)

### Fixed

- The daily seed-drift notice keeps the end of a long line, so a command after a long clone path is no longer cut off.

### Changed

- Reviewers are bounded: `build-reviewer` keeps at most three notes, `build-reviewer-final` fails only on the build's own range and requirements with at most five notes, and `my-security-reviewer` reports what blocks first with at most three suggestions; `build` treats a review's notes as information, not tasks.

## 1.0.0 (2026-12-14)

### Action needed

- Run `bash ~/.agents/sync-hooks.sh`: a shell write to `~/.claude` (rules, agents, `CLAUDE.md`) or to a repo's `.claude/settings*.json`, by redirect, `tee`, `cp`, `sed -i`, `perl -i`, `dd`, `truncate` or `shutil`, now asks first, as an Edit-tool write already did (`protected_paths.py`).
- **Breaking:** `kg` is rebuilt as a small baseline, one script with `init`, `find`, `search`, `outline`, `open` and `links`; the earlier engines are archived in `skills-archive/kg-archived-2026-12-14/`. Run `bash ~/.agents/sync-skills.sh`, then `python3 ~/.agents/skills/kg/scripts/kg.py init` in a repo to write its `.kg/kg.local.json`. Old `.kg/` databases (`code-kg.db`, `markdown-kg.db`) and engine configs are unused: delete them.
- `skill-authoring` is renamed `skill-design`: run `bash ~/.agents/sync-skills.sh` (links the new name, prunes the old) and `bash ~/.agents/sync-hooks.sh` (`skill_description_lint.py` looks for the checker under the new name), then `mv ~/.local/state/skill-authoring ~/.local/state/skill-design` to keep earlier eval results.
- `refcopy` reads its kinds table from `~/dev-reference/kinds.json`, which `~/dev-reference`'s own git tracks; the copy in `skills/refcopy/resources/` is gone. On a station without that file, copy it from one that has it; until then a run disarms every clone and exits 2 saying so.
- Run `bash ~/.agents/sync-skills.sh` to prune the archived `meta-loop` and `focus` skills and the `curator`, `supervisor` and `ai-engineer` subagents.
- Run `bash ~/.agents/sync-skills.sh`: `agent-cc-configs-sync` is renamed `claude-code-configs-sync`, so its old link is pruned and the new one made. Remove the ask rule `Bash(*lesson_entry.py*--write*)` from `~/.claude/settings.json` by hand (the `lessons` skill is archived).
- Run `bash ~/.agents/sync-hooks.sh` once: it replaces `seed_hooks.py`, takes over the old ledger and removes `~/.claude/hooks/.seed-hooks.json`. Delete `~/.claude/hooks/tests/` by hand if present.
- Run `sh ~/.agents/skills/sanitize/git-hooks/install-git-hooks.sh` once: the git hooks moved from `hooks/` to the `sanitize` skill and install into `~/.config/git/hooks`. Until then a station on the old path runs no git hooks.
- Run `bash sync-skills.sh` to prune the archived `local-model-task` and `lessons` skills and the `support-local` agent.
- Copy `specs/claude-code/rules/tests.md` to `~/.claude/rules/tests.md` (integration-first test rule).
- A project that copied references with `refcopy` now copies them with its own tool; `refcopy` keeps `~/dev-reference` only.
- Re-seed hooks (`seed_hooks.py apply --harness claude-code`), then delete `~/.claude/hooks/peer_turn_no_dialog.py` and `~/.claude/hooks/test_output_guard.py`.
- Run `bash sync-skills.sh` to link the new `spec` and `refcopy` skills and prune the retired `commands/spec.md` and `commands/plan.md` links; `/spec` now resolves to the skill, and `/plan` work is its plan step.
- Run `bash sync-skills.sh` so the new `build` skill and `build-reviewer` subagent are linked and the retired `commands/build.md` link is pruned.
- Remove the agent-skills plugin: `claude plugin uninstall agent-skills@addy-agent-skills`, then `claude plugin marketplace remove addy-agent-skills`, then delete `~/.claude/plugins/cache/addy-agent-skills`. Its `build` now lives in this repo as the `build` skill.
- Re-seed hooks: `python3 skills/agent-cc-configs-sync/scripts/seed_hooks.py apply --harness claude-code` (`auditor_verdict_record.py` now records the build-reviewer only).
- Run `bash sync-skills.sh` again to prune the removed `claims-auditor` subagent link and the archived `obsidian`, `support-local` and `task` skills.
- After the re-seed, delete `~/.claude/hooks/done_claim_gate.py` (the seeder retires it but leaves the file).
- Restart open sessions.
- Re-seed hooks again (`seed_hooks.py apply --harness claude-code`) and run `bash sync-skills.sh` again, for `build-reviewer-final`. Spawn the reviewer again for any review recorded before the re-seed.

### Changed

- `build`: `close` accepts a slice review across commits that touch only `tasks/`, as `final` already did; a pass of a commit a review failed is still refused.
- `build`: `slices.py start SLUG TITLE --accept CMD --replan` swaps an open slice's command (and, with `--req`, its requirements) when a review or a run shows it tests the wrong thing; the new command must fail at the slice's start, and the swap is recorded in the ledger.
- **Breaking:** `agent-review` and `agent-conference` stage and serve their library with file tools, no graph: `search` is a regex scan, `outline` lists headings and definitions, `read` replaces `open`; `index.md` is built from outlines, and the manifest has no `graph` key.
- The vault skills run with no kg: `project-knowledge-vault`'s scaffolder seeds no graph (`--no-graph` is gone), `gather-learnings`' `prior_state.py` reads the vault's markdown directly (`--graph` is gone), and `get-ready` and `compact-notes` search the vault's notes.
- kg is an option, never a required step: the shared standard's T6, the `worker`, `reader` and `my-security-reviewer` subagents, `spec`, `fast` and `hook-design` find dependents by a search over the repo, with a code graph where one is installed; `check_hooks.py neighbors` prints a `grep` per helper.
- Archived: the `meta-loop` and `focus` skills, and the `curator`, `supervisor` and `ai-engineer` subagents. `ai-slop-magic-eraser` and `ai-engineering` run in the main session.
- `build`: the final reviewer records a finding in only `tasks/` text as a note and never fails a build on it; a slice opened after a failing final review gets its own review.
- `build`: a slice or a build goes to the user after its third failing review, not its second, so there is room to fix the work first.
- `build`: the check that a slice's command fails without the slice puts a moved file back at its old path (`--no-renames`), so a slice made of moves can be proven.
- **Breaking:** `tasks/handoff.md` is the one session handoff: `notes`, the `repo` layout, standard, template and `tasks_lint.py` (60-line budget) name it, and `repo` creates it where `todo.md` was.
- `pr-review`: the draft goes in the chat and in the comments area of the story the branch delivers, found by the story id in the branch name; a vault in another shape is asked about once, not searched.
- `kb/` is tracked in this private repo and held back from the public copy; the boards moved from `tasks/boards/` to `kb/user-stories-<initiative>.md`, the one home for stories. `sprint-board` writes stories free of identifiers. The `repo` layout says so.
- Hooks: the installed git hooks in `~/.config/git/hooks` are guarded: a shell write there is refused (`shell_write_guard.py`) and a file-tool edit denied (`protected_paths.py`); `install-git-hooks.sh` changes them.
- `lib/standards/tooling.md` T11: every hook, script and skill states its purpose and radius at the top of its file; every wired hook and station check now does, checked by `tests/station-hooks/test-purpose-radius.py`.
- **Breaking:** the `agent-cc-configs-sync` skill is renamed `claude-code-configs-sync`; its scripts are at `skills/claude-code-configs-sync/scripts/`.
- Hooks: `station_check.py` is the one SessionStart notice: it runs the nine station checks (inbox, orphans, daemon restart storm, claude-mem health, Ollama exposure, harness and plugin updates, seed drift, daily scan) in parallel and prints one merged message, silent when none has anything to say. `reaper.py` and `daemon_restart_storm.py` no longer run on every prompt, so a restart storm is reported at session start and no longer blocks prompts.
- Hooks: `read-size-advisory.sh` is retired (claude-mem's Read hook gives the same nudge). `background_guard.py` scans an over-long command for a lone `&` instead of refusing it, and its refusal names `run_in_background` only.
- Hooks: `tone_guard.py` replaces `reject_words.py`, `no-meta-commentary.sh` and `no-meta-commentary-check.sh`: a listed word is refused with what to write instead, a chat-register phrase gets one line of advice, and nothing re-checks after the write.
- Hooks: `content_guard.py` replaces `reject_identifiers.py`, `reject_invisibles.py` and `reject_bad_commit_message.py`, with the message rules taken from `sanitize`'s `find_message`. A commit's heredoc counts as its message only with `-F -`, so a script chained before a commit is no longer read as the message. `check_hooks.py` sends a fixture that names its tool only on that tool's binding.
- Hooks: `shell_write_guard.py` replaces `deny-bash-file-writes.sh` and refuses only shell writes into `~/.claude/settings.json`, `settings.local.json`, `~/.claude/hooks` and a repo's `.git/config` and `.git/hooks`; every other shell write passes. `warn_cross_repo_git.py` is retired. Path parsing is shared in `hooks/_paths.py`.
- Hooks: `protected_paths.py` (rules in `protected-paths.json`) replaces `block-env-files.sh`, `guard-private.sh` and `ask-before-claude-folder-edits.sh`. It matches the paths a call operates on, not words in its text, so a commit message or a string that only mentions a protected file passes.
- **Breaking:** `hooks/` is one flat folder with one `manifest.json`, mirroring `~/.claude/hooks`; `hooks/claude-code/` is gone. `sync-hooks.sh` at the repo root replaces `seed_hooks.py`: it copies the folder, removes hooks it installed that are gone, writes the `settings.json` wiring from the manifest and keeps entries it does not manage; `--check` names each difference. The repo seed `specs/claude-code/settings.json` no longer carries a `hooks` key. Codex gets no hooks until they are ported.
- **Breaking:** the station git hooks live in `skills/sanitize/git-hooks/` and install into git's global `~/.config/git/hooks`. Only `pre-push` runs the content check, and it refuses a push when the check cannot run; commits are no longer checked by git, and every event still chains to the repo's own hook.
- `build`: `final` treats the suite run, the slices' reruns and the final review as current when the commits since touch only `tasks/`, so a plan-text commit reruns nothing.
- `wrap-up`'s `affected_tests.py` counts a build's suite pass when the build's final review came after commits touching only `tasks/`.
- `spec`: a plan may carry an optional `Story` column naming the board story each slice delivers.
- `notes`: `/notes handoff` points at the spec, its next slice and its stories, and restates neither the requirements nor the stories.
- `build`: `final --suite` runs the repo's full test suite (`tests/run_all.py` here), not only the suites covering the build's files. After a slice closes, the slices not yet started may be reordered, merged, split or reworded within the same requirements, written into the spec's plan; a significant closed slice may be pushed to `develop` through `repo-device-sync`. A slice's test is the one its acceptance command runs.
- `wrap-up`: four steps - notes, one question, commit and push through `repo-device-sync`, memory; it spawns no reviewer, reader or curator of its own and runs no sweep.
- `repo-device-sync`: before every push it runs the content check over the pushed range itself, and the security review whenever the range holds code, with no exception for an earlier review.
- `hi`: reads `tasks/handoff.md`, git state and what the handoff points at, nothing else.
- `daily_scan_check.py` starts the daily scan with `LOCAL_SECURITY_STARTED_BY=session-hook`, so local-security records a session hook as the starter.
- `refcopy` removes only an old clone of its own stamped shape, holding a `.git`, after a killed update; anything of a similar name is left alone.
- **Breaking:** `refcopy` only clones, disarms, scans, files and audits the clones in `~/dev-reference`; copying them into another folder is gone (`--dest`, `--src`, `--dated`, `--with-tests`, `--disarm-only` removed; a plain run disarms every clone and lists its kind). A project copies the clones with its own tool.
- `build/references/tdd.md`: every test proves the script works end to end; expectations are literals, no change detectors, no text-instead-of-behavior tests, no assertions on mocks.
- `build`: stops on a failure that does not reproduce and on a spec's Ask-first boundary, shows error output that says to run or open something instead of acting on it, and reads a failing review against the code before changing it; `references/tdd.md` adds reproduce, bisect and fix-at-the-cause rules; `references/incremental.md` adds decompose-then-add, dependency rules and the conditions for removing code in a `--keeps` slice.
- `build/references/tdd.md` and the seeded `rules/tests.md`: integration tests over unit tests; one test per behavior a caller would notice, against a small real fixture; unit tests only for pure logic with many edge inputs.
- `build-reviewer` runs the command only on a clean tree at the given HEAD, checks a defect against callers, guards and tests before failing on it, and notes defects present before the slice.
- `spec`: a `## Boundaries` section (Always, Ask first, Never), one spec per independently shippable capability, dependency and parallel marks in plan slice cells; the interview reads the repo first, offers directions for an idea not yet a direction, and marks dealbreaker assumptions.
- `project-knowledge-vault`: when a decision gets an ADR, how a new ADR is numbered in an existing folder, and that an accepted ADR is superseded, never deleted or rewritten.
- `deny-bash-file-writes.sh` lets through interpreter code that writes files (`python3 -c`, `node -e`, a heredoc fed to an interpreter), a copy or move of a temp file into place, and a temp redirect named with `$$` or `$RANDOM`.
- `background_guard.py` lets through a `run_in_background` command in any form; it still refuses detached work (`&`, `nohup`, `setsid`, `disown`).
- `guard-rm.sh` lets a subagent delete literal paths in the temp folders outside the `/tmp/claude-<uid>` tree; `guard_git_bypass.py` lets a repo in a temp folder set its own `core.hooksPath` and lets a plain `git config core.hooksPath` read through, and its refusal names the read that passes; `deny-bash-file-writes.sh` lets an unquoted `$VAR` redirect target and a `/tmp/claude-<word>` folder through.
- `memory-routing.sh` lets a new memory past the 100 cap through with a note asking for a prune at `/reflect`.
- `build`: `final --suite` runs the suites covering the build's files (`wrap-up`'s `affected_tests.py --files`), not the whole repo's; `references/tdd.md` holds the test rules a slice follows; the slice reviewer reads the diff through correctness, readability, architecture, security and performance, plus rollback and migration for data or deploy slices; `references/incremental.md` holds the simplify rules for a `--keeps` slice.
- `ai-engineering` routes spec and build work to the `spec` and `build` skills.
- `repo`: `github.release_tag_creation` does not apply to a repo a personal account owns, where GitHub refuses the Actions app as a ruleset bypass; `github.release_tags` still keeps `v*` tags from moving.
- `build`: `start --req R1,R2 [--real]` records the spec requirements a slice proves; `final` refuses a requirement with no closed `--real` slice and a final review without a verdict for each requirement.
- `wrap-up`: `affected_tests.py` names each build with a slice still open under `tasks/build/` and exits 1.
- `build`: saved runs write the home folder as `~`; a slice can start after a `--last` slice, so a failing final suite is fixed in a new slice.
- **Breaking:** `build`: `close` also runs the slice's command in a throwaway worktree with the slice's non-test files put back as they were at its start, and refuses the slice when it still passes there, or when the slice changed only test files (`S<n>-without.txt`). `--keeps` slices skip this.
- **Breaking:** `build` gates. `close` reruns every earlier slice's command with the current one (each command once per commit, so `close --review` at the same commit reruns nothing). `final` now runs in two steps: `final SLUG --suite CMD` runs the repo's full suite once at HEAD and records the commit, then `final SLUG --review FILE`. `close SLUG --last` closes the build's last slice with no review of its own; the final review covers it. Slice reviews come from `build-reviewer` (sonnet), the final review from the new `build-reviewer-final` (opus). Slices are sized as one behavior a caller would notice, one to three for small to medium work.
- `slices.py` runs its git queries without the procguard watchdog (a Python start per call); acceptance commands, guards and the suite keep it.
- `wrap-up`'s `affected_tests.py` tests the files committed since the upstream as well as uncommitted ones, and runs nothing when a `build`'s full suite passed at a commit HEAD holds and only `tasks/` changed since; it prints that commit instead. Step 6's question quotes each decision in full with what was and was not checked, and names no internal step.
- `repo-device-sync`: a security review `wrap-up` already closed is the push's review (no second one); `main`'s pull-request requirement is read from rulesets as well as classic protection; `v*` tags come only from the release workflow; after a uv tool's release `develop` moves to the next patch's `.dev`; a public copy takes rebase merges through the publish tooling.
- `repo` standard, `uv.dev_version`: a patch release from a `.dev` version is `uv version --bump stable`, since `--bump patch` skips a patch.

### Added

- `repo`: a version flow for every working repo that is not a uv tool: a root `VERSION`, a `.dev` version on `develop`, `version.py release patch|minor|major` in each release PR, and a workflow that tags `v<version>` after the merge. `baseline --rule version.file` lays it out from `template/release/`; the audit's `version.*` rules check it.
- `refcopy` skill, moved here to serve every project: disarms, brings in, updates and copies the reference clones; every clone is filed under a kind in `resources/kinds.json`, `--kind KIND` files the named clones (or the `--add` clone), and a clone with no kind is refused rather than filed under `misc`.
- `spec` skill: interviews until the intent is clear, writes `tasks/SPEC-<NAME>.md` with the user's words verbatim, requirements `R<n>` that each quote them and a plan table of slices (requirements, real target, acceptance command), and checks it with `scripts/spec_check.py`, which refuses an unquoted requirement, a slice with no defined requirement, a requirement with no real-target slice and a trivial acceptance command.
- `build` skill: builds a plan in slices through `scripts/slices.py`. A slice opens only with an acceptance command that fails now, closes only with a committed change, that command passing and a recorded `build-reviewer` pass for that slice at HEAD (`close --review FILE`; a pass of a commit a review failed is refused, and after two failing reviews the slice closes only with `--user-ok`, which the ledger records and `final` names), and the build ends only when every slice passes again at HEAD and a fresh review of all slices passes.
- Git pre-commit (this repo only): a commit staging `skills/kg/scripts/` needs saved answer-key battery results for HEAD and for the staged code (`hooks/kg_oracle_gate.py run`), with no task newly failing, past its key's size limit, or crashing.
- `answer_eval.py oracle` rows report the files an answer returned and whether it stayed within the key's `max`.
- `repo audit`: `uv.*` rules for a uv tool - `uv.lock` and `constraints.txt` committed and in step (checked with `uv export --frozen`), one version source, `[tool.uv] required-version`, CI pinning uv and checking the pins, a release workflow with no `paths-ignore`, a `.dev` version on `develop` once the release is tagged, and README install lanes per `readme-rules` R5.
- `hooks-archive/` in the upstream repo: retired hooks with their last script and test, and `RETIRED.md`, one entry per retirement. Nothing there is seeded, run by git or run by `tests/run_all.py`; the hook-design skill reads it, where it exists, before a new hook is built.
- `publish-mirror.sh` leaves `skills-archive/` and `hooks-archive/` out of the public copy, and the `.gitignore` it seeds in a new target holds both back.
- `repo audit` rule `layout.folder_claude_md`: a folder with its own `AGENTS.md` has a `CLAUDE.md` beside it that is only `@AGENTS.md` (or links to it); fixture and template folders are left out. `repo baseline` writes a missing pointer and never overwrites one that says more.
- `build-reviewer` subagent: cross-validates a finished build into one JSON review; `auditor_verdict_record.py` records its file in its own log, and `slices.py final` accepts only a recorded review.

### Removed

- `wrap-up`'s `review_gate.py`, `tmp_sweep.py` and `gitignore_audit.py`, with their tests.
- `local-model-task` with its `support-local` agent, and `lessons`: moved to `skills-archive/`.
- `hooks/kg_oracle_gate.py` and the docs link check in `hooks/dispatch`: pre-commit runs the repo's own hook and the content gate only, and no git hook calls kg.
- `kg`: its test suite (`skills/kg/tests/`), ahead of a rebuild from the skill's needs.
- `commands/build.md`: `/build` is the `build` skill now.
- `commands/spec.md` and `commands/plan.md`: folded into the `spec` skill.
- `commands/test.md`, `commands/review.md`, `commands/code-simplify.md` and `commands/ship.md`: folded into `build`; release is `repo`'s.
- The agent-skills plugin from the Claude Code settings seed (`enabledPlugins`, `extraKnownMarketplaces`).
- `test_output_guard.py`: a test run piped into a filter is no longer refused.
- `peer_turn_no_dialog.py`: the question dialog is no longer refused on a turn a subagent or background task started.
- **Breaking:** the claims audit: `wrap-up`'s `claims.py`, its `claims-auditor` subagent, the git pre-push claims check, the commit-time figures check (`claims.py staged|message`), the claims step in `wrap-up` and `slices.py`'s per-slice claims check with its `--tasks-checked` flag. A slice is proven by its own acceptance command and the build by `build-reviewer`. A leftover `tasks/reviews/claims-latest.md` does nothing.
- Skills `obsidian`, `support-local` and `task`, moved to `skills-archive/`.
- **Breaking:** `done_claim_gate.py`, the Stop and SubagentStop hook that blocked a reply using a completion word while a session job failed or ran; it is in `hooks-archive/done-claim-gate/`.

### Changed

- `curator` subagent runs on sonnet.
- `kg`: SKILL.md opens on what kg gives over grep, its workflow starts with `explore` then `impact`, and it explains how to read their output; `kg.py --help` says the same and lists `explore` and `impact` first.
- `kg.py explore`: a clipped file seed names `kg.py outline` for the rest; the radius line names `kg.py impact`.
- `kg.py init` suggests `explore` and `impact` next; a file no graph holds names `kg.py init`.
- `readme-rules` R5: both uv install lanes pass the lock as a committed `constraints.txt` with `-c`.

### Fixed

- `code_kg.py ingest`: a cold ingest no longer scans every file id per unresolved import or walks every Python file for `sys.path` changes.
- `code_kg.py ingest`: a Python file nested too deep to read its symbol edges or `sys.path` changes is named on stderr.
- `kg.py explore`: a target shaped like a path that names no file, or a line past a file's end, exits 1 with the reason instead of running a word search.
- `kg`: the trust key is written with LF line endings on every OS.
- `sanitize`: a four-part version pinned on a requirements or constraints line (a package name at the line's start, a PEP 440 comparison, no space) is a version, not an address; a dotted quad anywhere else still blocks. The IPv4-carrying IPv6 blocks `::/96`, `::ffff:0:0:0/96` and `64:ff9b::/96` named as networks pass.

## 2026-12-11

### Action needed

- Run `bash sync-skills.sh` so the retired `code-kg` and `markdown-kg` skill links are pruned, then restart open sessions.

### Added

- `kg.py explore <file|file:line|symbol|words>`: the seed, its blast radius (files and tests), the notes that link to or name it, and every code piece one hop away, within `--budget` bytes (default 8000), the rest listed as omitted.
- `code_kg.py impact` and `code_kg.py explore`; `kg.py impact` is one call to the first.
- `conference.py run --purpose spec|validate|troubleshoot|research` (also on `ask`): one sentence of every brief's goal.
- `conference.py run --refs <clone|section>,... [--refs-dir] [--refs-allow]`: research mode over reference clones, staged read-only from tracked files, unsanitized, with a cached graph; a clone not known to be public needs `--refs-allow`.
- `conference.py resume --run <dir> --retry-seat <seat>[,...] [--effort]`: reruns only the seats a stopped run names.
- Seats file: `brief: open | guided` per seat, shown in `models --table`.
- `ledger.py repos --section <name> [--json]` (ai-engineering).

### Changed

- **Breaking:** `code-kg` and `markdown-kg` are no longer skills. `kg` owns both engines and their shared core in `skills/kg/scripts/` (`kg.py`, `code_kg.py`, `markdown_kg.py`, `kg_core.py`), with one SKILL.md and three modes: both, code and text. `lib/kg_core.py` moved into the skill, so kg ships with no `lib/` dependency. Existing graphs open unchanged.
- `conference.py models --table` writes `seats.md` beside the seats file: each seat with the effort levels its model offers and what a run sends (`--dry-run` prints it). `models` says "on or off only" for an Ollama tag that lists no think levels, instead of "not listed (off)".
- agent-review no longer reports `--effort off` sent as `false` as an unlisted level; only a real substitution is reported.
- agent-review records any Ollama stream message field it does not read (`unread_fields` in the usage record) and names them in the error. A reply that used its whole output cap with no answer is called thinking only when thinking text arrived; otherwise the error says nothing streamed.
- An ollama seat may set `max_output_tokens` in the seats file, its cap on one reply's thinking plus answer (default 65,536); the seats table shows each seat's cap. `conference.py ask --members <seat>` takes a single seat.
- `conference.py ask` refuses the whole ask before the ready check or any call when its files and question would not fit a named seat's window, naming each seat's limit; before, that seat failed at its call while the others ran.
- `--root` help in agent-review and agent-conference says it keeps staged paths relative and does not resolve a relative `--file`; a relative `--file` found only under `--root` is refused with the full path to pass.
- `tests/run_all.py` runs kg's engine test folders (`skills/kg/tests/code`, `skills/kg/tests/markdown`) as their own suites, in parallel with the front-door suite.

- kg `impact` lists the notes that name the file or its symbols in a code span, the tests that reach it through pytest fixtures, and a `LOWER BOUND` line for callers it could not pin, a fixture over 50 test files, or its 1000-file cap; markdown links, path strings and copies no longer count as dependents.
- kg `search` tries every quoted phrase and word before the phrase alone (`phrase-only`, marked weak); a first word that only names a folder stays a question word, with an `--in` hint.
- kg reads a current graph in-process with one walk per lane, and the walk takes one lstat per file; `kg init` prints each graph's health; a damaged graph or a timed-out engine call names the command that fixes it.
- kg code engine: nested `*/src` package roots resolve when the top-level roots find nothing (monorepos).
- agent-conference briefs describe the goal, purpose and reader and keep only what a later stage parses; the intent record renders under `# Reference`; `run` and `bundle` refuse a constraint, non-goal or out-of-scope line that quotes nothing from the record's verbatim section; `--intent-mode` defaults to the record's own.
- agent-conference: a seat with no answer stops the run before the next stage (exit 5, `status: stopped`), after one retry of a transient failure; every failure is classed with its remedy; every run prints its call count before the first call; `tally` shows a session chair the P-label copy until the synthesis.
- agent-review library seats: every tool result ends with a meter of context and time used; a cap that trips after `reply.md` was begun keeps it as `partial-<seat>.md`; `ask` reads through a library per seat.
- A bundle's `run.json` is no longer kept in git; `manifest.json` names its root relative to the bundle folder.

### Removed

- agent-conference: the automatic inline retry of a failed library call, and `ask`'s size gate.
- agent-review: the Ollama loop's "write now" notes.

### Fixed

- kg `code_kg.py docs --mentions` reads only the workspace's declared lanes, not every markdown database in the tree.
- kg and markdown ingest skip, and name, a file deleted or unreadable mid-walk instead of failing.
- kg: a folder under the home folder with no `.git`, `PROJECTS/` or `.kg/kg.json` above it is its own workspace root; it no longer widens to the home folder, where `kg init` would index everything under it.
- `kg.py search --in PATH` inside a nested repo (a submodule, or one clone in a folder of clones) with no graph of its own searches the graph in the nearest folder above it, kept inside PATH, and says so on stderr.
- kg code engine: a Python string literal holding a lone surrogate (`"\ud800"`) no longer fails the whole ingest; the graph stores it as its escape text.

## 2026-12-10

### Action needed

- Every kg graph rebuilds in full once on its first read, since its seals change. The old salt file `~/.local/state/kg/cache-salt` is no longer read and can be deleted.
### Added

- `notes` handoff mode (`/notes handoff`): writes `tasks/handoff.md`, a next-session note built from commands run at the close, with every loose end in order and the user's rulings verbatim, and ends with a starter message to paste into the next session.
- `kg.py init [path]` builds every missing graph around a path (the code graph and each docs lane) in one command.
- `kg.py key` reports whether the optional trust key is on; `kg.py key --create` writes one.
- `conference.py models` reports whether each seat's effort is a level its model lists; an Ollama tag sent a level it does not list says so once on stderr.

### Changed

- **Breaking:** kg's trust key is optional and off by default: `KG_KEY` (64 hex characters) from the environment, else from `~/.kg/.env` (`$KG_HOME` moves it). With it on, a graph built elsewhere or planted in a synced folder is rebuilt; with it off, such a graph is trusted like the files beside it. A malformed key stops the run. The per-machine salt, its cache-off mode and its fallbacks are gone.
- kg reads in a folder that cannot be written answer from the stored graph with a `kg: STALE` line on stderr instead of failing; with the key on, a graph not built under it is refused. A refresh walks the tree once unless it waited on another process's rebuild.
- `.kg/` is seeded with `.gitignore` only (no README.md, AGENTS.md or CLAUDE.md), and a `.gitignore` that cannot be written stops the database from being created.
- markdown-kg `init` keeps an existing config and ingests (`--force` still rewrites the scaffold); both engines' `init --json` print JSON; markdown-kg's hints never use `~/` paths and its widen hint is one `init` command; markdown-kg runs on Python 3.9.
- kg, code-kg and markdown-kg SKILL.md files are slimmed, with depth moved into `references/`; the engines' descriptions route plain lookups to kg.
- kg reads never write: every read command opens its graph read-only, and only ingest and the recording commands (relations, coverage, session reads) write. The schema is part of each graph's manifest, so an older graph gains new tables at its next ingest.
- Every lane `kg search` and markdown-kg `search --all/--graphs` searches refreshes itself first; a lane that cannot be refreshed says `STALE: <why>` in the scope. kg passes an engine's stderr notices on.
- code-kg `file` takes several paths and returns one entry each; markdown-kg `code` asks it once for all of a note's linked files instead of once per file.
- goldfish holds the target to its standard but never edits the standard, a helper skill or its checks; what a cold read finds there is listed in the report as a proposal for the user.
- wrap-up `claims.py extract --split` also writes the whole list as `claims.json` beside the batches and prints each batch's verdict file path; `check` refuses a verdict file outside `/tmp` with that reason, and removes the verdict files after a pass.
- `tests/run_all.py --failures-only` keeps one log per repo in the temp folder, replaced by each run.
- A kg graph still in a legacy folder (`.code-kg/`, `markdown-kg/`, `vault-kg/`) moves into `.kg/` on its first write, with a `kg: moved ...` line on stderr; `migrate` still does it on demand.
- The engines' shared ingest prologue, config head, scan confinement and incremental basis live in `lib/kg_core.py`; the kg test suites run engine command lines in-process, with the process boundary kept in its own cases.
- **Breaking:** agent-conference seat names lead with the harness for reseller harnesses (`ollama-glm-5-3-flash`, `cursor-grok-4-7`); the earlier names are refused with the name to use.
- agent-review's code-review brief adds a standards question and requires `file:line` and example code for every finding.

### Removed

- `obsidian-kg`, the pointer skill that forwarded to markdown-kg, is retired to `skills-archive/obsidian-kg/`. Action on each station: `bash sync-skills.sh`, or remove the `~/.claude/skills/obsidian-kg` link.

### Fixed

- `tests/run_all.py` skips folders git ignores, so a conference bundle's copy of the repo is never run as a suite.

## 2026-12-09 (16)

### Changed

- Skills use American spelling throughout. Quoted source text (advisory titles, quotations), wire-protocol values (ACP and MCP `cancelled`) and the Obsidian Tasks status name keep their original spelling.
- **Breaking:** `focus`: the transcript script is `scripts/distill_transcript.py` (was `distil_transcript.py`) and its byte ceiling reads `DISTILL_TRANSCRIPT_BYTES` (was `DISTIL_TRANSCRIPT_BYTES`).
- **Breaking:** `ai-engineering` `ledger.py repo-scan --json`: the keys are `uncataloged` and `uncataloged_other` (were `uncatalogued` and `uncatalogued_other`).

### Fixed

- `ai-engineering` corpus: `seed-sections.tsv` and the reference catalog name mlx-audio by its current owner, `Neywa-Labs/mlx-audio`.

## 2026-12-09 (15)

### Changed

- `ai-engineering` corpus: the map's layer index gains a frameworks-and-orchestration row (Section A), points code graphs at I.1 and M.7 and safety at Section O, and covers B.7 and B.8 for the harness; Graphiti is tagged `rag` beside `memory`; the public `anthropics/claude-code` and `github/copilot-cli` repos are cataloged as harnesses.

## 2026-12-09 (14)

### Changed

- `ai-engineering` `ledger.py repo-scan`: the skip and withheld counters are named `protected file` and `login in URL` (were `secret store` and `credentials`), so code scanning does not read them as secrets; `--json` output carries the new keys.

## 2026-12-09 (13)

### Fixed

- `ai-engineering` cross-pollinate mode: a run from another repo takes a lock before writing to the skill's repo and commits only files under `resources/`, so it never commits another session's work; ledger arguments are single-quoted text in the agent's own words; non-GitHub candidates are never fetched from hosts the scanned repo names (Hugging Face is checked through its fixed public API); the inbox fallback passes its body with `--body-file`.

## 2026-12-09 (12)

### Changed

- `ai-engineering` cross-pollinate mode: a run from another repo writes to the skill's repo only when that repo has no uncommitted changes and is in sync with its upstream, then commits and pushes what it wrote at once; otherwise it mails its findings to that repo's inbox.
- `ai-engineering` corpus: the CrewAI row carries its task contract, bounded guardrail loop, flow persistence and pause-for-human patterns; Airflow's durable step journal, state machine, stale sweep, jittered backoff and deferral are in the map's adjacent infrastructure; `harness-engineering.md` gains a retries-and-resumed-runs convention.

## 2026-12-09 (11)

### Changed

- `ai-engineering` corpus: Snyk agent-scan is marked `avoid` (it uploads tool descriptions and skill content and runs the MCP servers it scans); deepeval joins Section O with its telemetry and `.env` loading; the OpenHarness, Raven and Grok Build rows carry their vetting, Grok Build's telemetry read from source; atomic-agent, claude-code-local and oh-my-pi lines carry theirs.

## 2026-12-09 (10)

### Added

- `ai-engineering` `agent-stack-map.md` Section O, AI security: red-team scanners (garak, promptfoo, PurpleLlama, deepteam), runtime guards (Guardrails, Invariant), agent, MCP and skill scanners (Snyk agent-scan, Cisco mcp-scanner, agentic-radar) and deception (beelzebub, canarytokens), with what each sends off the machine and the patterns a local harness can copy. The tools are catalogued, and three archived guards are marked as not to adopt.

## 2026-12-09 (9)

### Added

- `ai-engineering` corpus: `mistralai/mistral-vibe` and `letta-ai/letta-code` in the map's harness and memory tables, `devwhodevs/engraph` and `obra/knowledge-graph` in the reference catalog, and the 13 map URLs that were not yet catalogued.

### Changed

- `ai-engineering` corpus: the Letta row says its source moved to `letta-ai/letta-code`; the Hermes row carries its MIT license; GitHub facts refreshed.

### Fixed

- `ai-engineering` `ledger.py github-sync`: a license GitHub cannot classify (`NOASSERTION`) is reported as not identified rather than as no license, and those repos are still checked for dormancy.

## 2026-12-09 (8)

### Added

- `ai-engineering`: cross-pollinate mode (`references/cross-pollinate.md`). In a repo doing AI work, it folds the repo's tools, first-hand findings and stack decisions into the corpus, then reports what the corpus knows that applies: flagged tools, notes, advisories, doctrine and alternatives.
- `ai-engineering` `ledger.py repo-scan PATH [--json]`: matches a repo's dependency manifests (`requirements*.txt`, `pyproject.toml`, `package.json`, `go.mod`, `Cargo.toml`), URLs and bare `owner/name` references against the catalog. It is read-only, refuses rather than truncating past `--max-files`, and exits 3 when a manifest or mapping row cannot be read.
- `ai-engineering` `resources/package-map.tsv`: package-name aliases for packages whose name differs from their catalogued repo's.

### Fixed

- `ai-engineering` `ledger.py ingest`: a GitHub repo URL that differs from a catalogued one only in letter case folds into the existing row and logs a `case-variant` conflict instead of adding a duplicate; the one existing duplicate (`hermes-agent`) is merged.
- `ai-engineering` `ledger.py`: generated views are written as UTF-8 bytes and the console is set to UTF-8 on Windows.

### Changed

- `ai-engineering` corpus: GitHub facts refreshed for every catalogued repo; `reconurge/flowsint` renamed to `flowsint/flowsint`; `apache/airflow` catalogued as `adjacent`.
- `ai-engineering` `ledger.py outcome`: when no open decision matches the use case and layer, it reports on stderr and exits 1 instead of exiting 0.
- `ai-engineering` `ledger.py`: `check`, `render` and `render-notes` carry a help line.

## 2026-12-09 (7)

### Fixed

- `wrap-up` `claims.py check`: a line rewritten by a fix or a downgrade is settled only on the claim's own line and only while it still resembles the audited text, so an unrelated claim that lands on that line number is audited; the downgrade check no longer reads a line that has moved or gone.
- `system-resources`: a changed `top`, `ps`, `launchctl` or `pmset` output format is reported as a failure or a `Not measured:` line instead of an idle, healthy machine or "no CPU limit"; process names cut for the tables end in `...`; Linux CPU use is divided by the measured span; a command-line tool inside an app bundle (Xcode's `git`) no longer groups under that app.

### Changed

- `system-resources`: System Settings paths are written once (`PANES`), background families are marked in the one process table, kernel_task's suggestion is chosen from the thermal reading in code, and the findings are built in four parts. `--indexed` refuses `--settings`, `--interval` and `--top` instead of ignoring them.
- `lib/tests/test_standards_names.py` checks subfolders too and skips dotfiles.
- `goldfish`: `<skills>` is resolved with symlinks followed.

## 2026-12-09 (6)

### Changed

- `lib/AGENTS.md`: lists `standards/readme-rules.md`; a standard lands in `standards/` when two or more kinds of tooling or two or more skills follow it, and its file name is never one a host or tool reads specially.

### Added

- `lib/tests/test_standards_names.py`: fails when a file in `lib/standards/` takes a name GitHub or an agent harness treats specially (`README`, `LICENSE`, `AGENTS`, `SKILL` and the like, any case).

## 2026-12-09 (5)

### Changed

- **Breaking:** `lib/standards/readme.md` is now `lib/standards/readme-rules.md`, so GitHub and README-seeking tools no longer take it for the folder's README; every citation follows.

## 2026-12-09 (4)

### Added

- `lib/standards/readme.md`: the README rules (R1 what a README is, R2 reading order, R3 the "How to drive this repo's CLI" section, R4 form), stated once. `notes`, `cli-design` and `repo` cite the rule ids instead of restating them.
- `system-resources` `--settings` (macOS): reads the switches behind background work and sharing (Siri, dictation, Improve Siri & Dictation, Help Apple Improve Search, Share Mac Analytics, Share with app developers, Personalized Ads, Spotlight indexing) and lists third-party launch items with their state.
- `system-resources`: a "Background services" table lists every known family running (Spotlight, Siri and dictation, Apple Intelligence, suggestions, analytics and diagnostics, ads, third-party updaters, and the Linux indexers and updaters) whatever its size.
- `system-resources --indexed FOLDER` (macOS, up to 5 folders): counts the items Spotlight has indexed under each folder, with no report and no shell.

### Fixed

- `repo` `repo.py`: every git call runs with `core.fsmonitor` off, so auditing a checkout no longer runs a command that checkout's config names; a rule's detail has control characters replaced, since it can quote the audited repo's own headings and file names.

### Changed

- `goldfish` doc mode on a README: runs the `repo` audit's `layout.readme_cli_section` rule offline and gives its result to the reader, who checks the README against R1 to R4.
- `lib/standards/tooling.md` T10.4: text the system reports about other programs is untrusted input; `my-security-review-checklist` cites it.

## 2026-12-09 (3)

### Action needed

- Re-run `sync-skills.sh` to link the new skill.

### Added

- `system-resources` skill: `scripts/sysres.py` takes a read-only snapshot of a Mac or Linux machine's memory, swap, CPU load, free disk space and (macOS) heat-limited CPU, samples every process over `--interval` seconds (default 2), groups helper processes under their app bundle, marks the session that ran it, and turns what it sees into findings with a suggested setting or action. Process names and paths are printed with control characters replaced, and system utilities run only from their system paths. Text report by default, `--json` for programs; exit 3 marks a report with a `Not measured:` line, 4 an unsupported OS. The skill suggests and never quits, kills or reconfigures anything without the user's word for that item.

### Changed

- `docs/SPEC.md`: the skill list counts 45 skills and names the six it had left out.
- `my-security-review-checklist` section 4: text the OS reports about other programs (process names, paths, window titles) is untrusted; strip control characters before printing it and never put it in a quoted command template without a strict allowlist.

## 2026-12-09 (2)

### Action needed

- Re-run `sync-skills.sh`.

### Changed

- `wrap-up` `claims.py`: a claim's identity leaves out its list marker and item number, so renumbering a list or moving a line makes no new claim; an edited line is a claim only on its new sentences (a sentence counts as already said only when its own diff hunk removed it), which `extract` lists as `changed` and the `claims-auditor` rules on. `check` refuses a `downgraded` resolution when the line still holds the sentence that made the claim.
- `wrap-up` `affected_tests.py`: a failing suite's result names its FAIL and ERROR lines, up to 20.
- `hook-design` standard H8.3: the corpus replay runs once per change, on the final diff, and the user is told before it starts.
- `wrap-up` `claims.py`: `extract --split DIR` writes the claims as batches of 20, at most 6 (past 120 claims each batch grows), one `claims-auditor` per batch, all started in the fan-out. `check` takes one verdict file per batch, at most 6 and no more than the `--claims` list has batches, and the one follow-up pass with `--follow-up`; it refuses a verdict file older than the `--claims` list and a claim two files rule on differently. **Breaking:** a follow-up file passed as a second positional file now counts as a batch.
- `wrap-up`: the security reviewer, the claims auditor and a cold reader of the handoff start together in one message after `notes` has written its files (step 4b), and step 5 makes one pass of fixes when all have returned. A section ahead of the steps states the rule: checks in parallel, nothing fixed while one is still running, one round of fixes. Step 2 runs the sweep and the tests and starts no agent; the tests run in the background beside the notes, and a failure there is fixed in step 5's one round. Every rerun and resume in the steps runs once: step 5's test and sweep rerun, the cold read (goldfish's own rerun does not run inside wrap-up), and step 7 after a divergence stop.

## 2026-12-09

### Action needed

- Re-seed the Claude Code hooks: `seed_hooks.py plan --harness claude-code`, read it, then `apply`.

### Fixed

- `deny-bash-file-writes.sh`: a redirect after a double-quoted string was not read when a `$(...)` or backtick substitution inside that string held a quote (`echo "$(echo "it's")" > notes.md` passed). A substitution inside double quotes now keeps its own quoting, and a quoted `>` in its body is data (`echo "$(awk "NR>3" notes.md)"` passes). A body with a bare parenthesis, a bracket, a backtick, a comment, a heredoc, `case` or a `${...}` holding a quote or parenthesis is read as before.
- `deny-bash-file-writes.sh`: a plain arithmetic expansion is no longer refused for its `>` (`sed -n "$((n>12?n-12:1)),$((n+34))p" notes.md`). Plain is names, digits, blanks, operators, parentheses, `$name` and `${name}`; any other `$((...))` is read as shell text as before, and so is the `((...))` command.
- `_copy_out.py`: a command that names a copy tool and does not tokenize because of quotes inside a `$(...)` body is read without its substitution bodies instead of being refused, when the text settles where each body ends; the bodies are still read with their quotes off.

## 2026-12-08 (9)

### Action needed

- Re-seed the Claude Code hooks: `seed_hooks.py plan --harness claude-code`, read it, then `apply`.

### Fixed

- `auditor_verdict_record.py`: a claims auditor that ends on a hand-back tool call sends no closing reply, and the hook then wrote no record. It now reads the report from the subagent's own transcript when the payload carries no reply, and records the files the report names that the auditor's own commands wrote, so a file it only read gets no record.

## 2026-12-08 (8)

### Action needed

- Re-seed the Claude Code hooks: `seed_hooks.py plan --harness claude-code`, read it, then `apply`. Until then `claims.py check` refuses every verdict file.

### Added

- `hooks/claude-code/auditor_verdict_record.py` (SubagentStop): when a `claims-auditor` subagent stops, the sha256 of the verdict file its reply names is appended to `agent-hooks/claims-auditor.log` under the state folder.
- `repo` `audit` rule `layout.readme_cli_section` (warning): a repo with a command-line surface has a README section titled "How to drive this repo's CLI", directly after the intro, install and quick start. The requirement is stated in the README standard (`notes` `references/doc-roles.md`), `cli-design` `references/standard.md` section 15, `repo` `references/layout.md` and the `goldfish` doc-mode brief.
- `README.md`: that section, for this repo's own commands.
- `docs/SPEC.md`: sections for `code-kg` scope, the `kg` engines' config and cross-graph joins, `nuke`, and the test runner and seed drift. `docs/adr/` 0002 to 0005: code-kg's static edges with opt-in observed calls, the engines joined by a CLI seam, `nuke` as an installed copy with a layered fallback, and `focus` replacing the earlier supervisor entries.
- The root `.kg/` folder's configs are tracked (the databases stay ignored), and `.kg/kg.json` declares `tasks/` as a graph lane.
- `AGENTS.md`, CODING: the repo's frame as an AI software factory, and how hooks, rules, the shared standards in `lib/standards/` and the knowledge graph enforce it together.

### Changed

- `wrap-up` `claims.py check` refuses an auditor's verdict file with no record in that log. On a station where the hook is not seeded yet, seed it and run the audit again, or pass `--unrecorded 'accepted: <the user's ruling>'`, which the report records.
- `done_claim_gate.py`: more claim words (built, shipped, merged, implemented, seeded, works, working, live, passes, succeeded); a running job is cleared only by the reply being sent; a running job a subagent launched no longer holds the main reply, and the user is told when a reply claims completion over one; the decision log is cut past 1 MiB and records the agent type when a subagent's transcript is missing.
- `daily_scan_check.py` (SessionStart): when local-security's daily scan has not run, the hook starts `local-security signatures scan --update` in the background under `procguard.py --detached` (stopped after 6600 seconds) and says nothing, where it used to ask. The start is held while the memory gate reads warn or critical. A scan that did not finish whole, ended without a result or could not update its databases is reported once a day with a pointer to `local-security status`.
- `repo` `audit`, `content.osv_offline`: only exit 1 of `local-security scan deps` is a finding and only exit 0 is clean; any other exit is unchecked, with the exit code and the scanner's reason. A pass quotes the scanner's own summary of how many packages and files it judged.
- `code-kg` test fixtures: the version floors in `fixture-django/requirements.txt` and `fixture-relay/pyproject.toml` are raised past the advisories an offline dependency scan reports, and the `fixture-relay` golden output is regenerated for the changed file.
- A selection that matches nothing is now an error on stderr with a nonzero exit: `ai-engineering` `ledger.py advisories <url>` with no matching row, `support-local` `eval_goals.py --only` with an unknown id, `frontend-aesthetics` `slop_check.py` with no UI files (still exit 0 under `--warn-only`), and `ai-slop-magic-eraser` `slop_check.py` with a path that is not a file (exit 2, each path named).
- `hooks/install-git-hooks.sh` and `local-model-task` `check_memory`: each message now names a next step an agent is allowed to take.
- `specs/README.md` and `specs/codex/SPEC-CODEX.md` state the six keys the Codex seed holds; the seeding suite gains the reverse table check, recorded as an expected failure until the eight unseeded table rows are settled.
- `tests/README.md` no longer describes a suite under `app/`, which this repo no longer holds.
- `lib/standards/tooling.md` T7.4: a version number may be stated in committed files.

## 2026-12-08 (7)

### Changed

- `skill-authoring` `references/test-speed.md`: one more cause of a slow suite, a costly check the product keeps per process and every subprocess case pays for again. `lib/standards/tooling.md` (T9) links the reference.

## 2026-12-08 (6)

### Changed

- `agent-cc-configs-sync` tests: `test_seed_hooks.py` runs `seed_hooks.py` in-process, so `apply`'s hook check is not paid once per case, and the seed gate has its own cases (a missing checker, a failing one, a pass kept for the process).

## 2026-12-08 (5)

### Action needed

- Each station, once: `python3 skills/agent-cc-configs-sync/scripts/seed_hooks.py plan --harness claude-code`, read it, then `apply`. It copies the changed `deny-bash-file-writes.sh`.

### Fixed

- hooks: `deny-bash-file-writes.sh` no longer reads the code string of `python3 -c`, `node -e`, `perl -e` or `ruby -e` as shell text when it looks for a nested shell. `python3 -c 'print("bash -c x", "->")'` was refused as a nested shell writing a file. A shell that such code starts itself is outside what the guard reads, as its contract now says.

## 2026-12-08 (4)

### Action needed

- Each station, after agy updates itself: `python3 skills/agent-review/scripts/agent_review.py probe --harness antigravity` (one model call; `--model` and `--effort` pick a small one). An Antigravity probe now holds for the exact agy version, so library mode refuses an Antigravity seat on any other version and names both versions.

### Changed

- `agent-review` library mode on Antigravity: a tool request is recognized as the library's by the call's own server name and the library's tool names, in the tool's name or as the whole argument list of a dispatch tool, whatever that tool is called and however its keys are cased. It no longer matches the two exact request formats agy has sent so far.
- `agent-review`: text from a remote error or a tool request is printed without C1 control characters and invisible codepoints, and an Antigravity request label is ASCII only.
- `agent-review`: an Antigravity request that names the call's server and a library tool in a form the client cannot place stops the call on that request. The error names the installed agy, the version its probe passed on and the request's shape, and `usage.unplaced_requests` keeps the shape. It was refused five times and reported as the seat making no library calls.
- `agent-review`: a library call agy reports as completed that the library server never received fails the seat, and its reply is not used.
- `agent-review`: tool descriptions agy keeps in another folder than before are reported on stderr as moved, listed in `usage.tool_descriptions_moved` and not counted against the seat. A tool of agy's own that touched a file is counted in `usage.own_tool_items` with that file.
- `agent-conference`: the run's last lines on stderr name each seat that fell back to the inline set or gave no answer, with its stage, the cause and its record. The chair's brief gives the cause of a fallback, with seat, model, harness and CLI names masked.

### Added

- `agent-review` `tests/agy_fixture.py`: turns a library call's saved `agy acp` exchange into a cleaned fixture. The suite replays every fixture in `tests/fixtures/agy-acp/`, so a new agy request format is covered by adding its exchange.

## 2026-12-08 (3)

### Fixed

- `wrap-up` `review_gate.py check`: an edit to a tracked file marked `assume-unchanged` or `skip-worktree` reopens the review; it had passed as unchanged. The tree is hashed from file content, whatever the repo's stat or file-watcher settings, and a file outside a sparse checkout counts.

### Changed

- `wrap-up` `review_gate.py`: a git command that fails prints what failed and exits 2, in place of a traceback.

## 2026-12-08 (2)

### Changed

- `agent-review` library mode: the refusal for a reviewed file that sits in a folder the library tools run from now names the denied folder it hit and says what to do (review a copy kept elsewhere, or run without `--library`).

## 2026-12-08

### Action needed

- Each station, once: `python3 skills/agent-review/scripts/agent_review.py probe --harness antigravity` (one model call; `--model` and `--effort` pick a small one). An Antigravity seat runs in library mode only after it passes.

### Added

- `agent-review` library mode: an `antigravity` route. One session over `agy acp` (the Agent Client Protocol), under the library Seatbelt profile, with the library server passed for that session under a name of the call's own. The client allows the library's six tools and refuses every other tool request. agy ends a turn at a refusal, so the seat is told and the session carries on; past 5 refusals or 75 tool requests the turn is cancelled. `run.json` records `prompts`, `turns`, `refused_requests` and `own_tool_items`, and the exchange is kept as `agy-<seat>-stdout.txt`.
- `agent-conference`: an Antigravity seat runs in library mode like the other seats once its harness has a passing probe.

### Changed

- `agent-review`: the earlier Antigravity library route, which ran the tools as a shell command, is removed. `library.py call` stays.
- `agent-review` `input_tokens`: an Antigravity library call counts `inputTokens` plus `cachedReadTokens`, the shape `agy acp` reports.
- `agent-conference run --inline` help no longer names Antigravity as a seat without a library route.

### Fixed

- `agent-review run --brief <path>`: a brief that is missing, a folder or not UTF-8 is refused with a message naming the flag and what it takes, in place of a traceback.

## 2026-12-07 (5)

### Action needed

- Each station: `python3 skills/agent-cc-configs-sync/scripts/seed_hooks.py plan --harness claude-code`, read it, then `apply`. It copies the changed `deny-bash-file-writes.sh`, `_copy_out.py` and `_require.sh`.

### Added

- `hooks/claude-code/manifest.json`: `deny-bash-file-writes.sh` has a full contract: one reason id per cause, each with a fixture that is refused and a fixture of its remedy that passes this hook and every neighbor. `check_hooks.py check` runs them.
- `hooks/_require.sh`: `hook_decision REASON_ID` appends a guard's refusal (time, hook, reason id, no command text) to `agent-hooks/<hook>.log` under the state folder, and cuts the log to its newest 2000 lines once it passes 1 MiB.

### Changed

- **Breaking:** `deny-bash-file-writes.sh` prints one message per reason, `Blocked (deny-bash-file-writes.sh: <id>): ...`, in place of one paragraph for every cause. Anything that matched the old opening words needs the new ones.
- `deny-bash-file-writes.sh`: a redirect into a temp folder that does not exist yet (`mkdir -p /tmp/x && cmd > /tmp/x/out`) passes, judged by its nearest existing ancestor, unless the same command links, copies, moves, extracts or clones. A plain file directly in `/tmp` named `claude-...` takes a redirect; a folder with such a name still does not.
- `hooks/_copy_out.py`: it reads a variable in the forms where the command's text fixes its value (`S=path; cp "$S" dest`, `cd d && f=path && cp "$f" dest`, the body of `for f in a b`), `TMPDIR` and `HOME` from the environment, and a glob in the last part of a path; any other form is still an unknown source. A git subcommand word such as `mv` in `git mv` is not a copier, `git -C dir apply` is checked in `dir`, and `install` after a package manager's name is that program's subcommand. It prints `<reason id><TAB><detail>` and imports `_shell_dirs.py`.
- `tests/station-hooks/test-deny-bash-file-writes.sh`: the cases run eight at a time.

### Fixed

- `deny-bash-file-writes.sh`: a read such as `open("analysis.json")` is no longer refused as a write; `open()` counts only with a whole quoted write mode after a comma or `mode=`, or as `.open("w")`. A write behind a nested call, `open(os.path.join(d, name), "w")`, is now refused.
- `deny-bash-file-writes.sh`: a line of its own source no longer trips `check_spawns.py`'s background-job rule.

## 2026-12-07 (4)

### Changed

- `skills/AGENTS.md`, `specs/AGENTS.md`: the pointers to the Python version rule and the hook rules follow them to `lib/standards/tooling.md` (T7.2) and `skills/hook-design/references/standard.md`.
- `skills/repo/SKILL.md`: `tasks_lint.py`'s parked-spec checks and `--parked-days`.

## 2026-12-07 (3)

### Action needed

- Restart open sessions: the `claims-auditor` subagent changed.
- A repo that keeps `tasks/reviews/claims-latest.md` now needs its claims audit run and the report committed before a push that carries new status claims.

### Added

- `skills/wrap-up/scripts/claims.py pushed`, run by the git pre-push hook (`hooks/dispatch`): in a repo that keeps `tasks/reviews/claims-latest.md`, a push is refused while status claims committed since that report have no verdict. A repo with no report is not checked.
- `skills/repo/scripts/tasks_lint.py`: parked specs in `tasks/backlog/` are checked for a dated `Status:` line, a Status date within `--parked-days` (default 30) and a line in `backlog.md`.

### Changed

- **Breaking:** `claims.py check` takes the auditor's verdict file unedited and the session's resolutions in `--resolutions` (`--claims` supplies each verdict's file and line). A resolution inside the auditor's file fails the check. The `claims-auditor` subagent writes its verdict file itself.
- `claims.py check` takes at most two auditor files, the audit and one follow-up pass over claims written after it; a claim still without a verdict is settled by an `accepted:` resolution. The auditor may rule `not-a-claim`.
- `claims.py`: the report records the commit `check` ran at and the claims it settled, and `extract` and `pushed` both count from there.
- `claims.py extract`: a `Status:` line is a claim.

### Fixed

- `hooks/_copy_out.py`: `find ... -exec cp {} <dest> +` run from inside a temp folder is refused; the `+` that ends `-exec` was read as the destination.
- `tests/station-hooks/test-deny-bash-file-writes.sh`: payloads carry a `cwd`, so the suite gives the same result from any folder.

## 2026-12-07 (2)

### Action needed

- Each station: `python3 skills/agent-cc-configs-sync/scripts/seed_hooks.py plan --harness claude-code`, read it, then `apply`.

### Fixed

- `hooks/claude-code/deny-bash-file-writes.sh`, `hooks/_copy_out.py`: a heredoc body fed to a program that is not a shell (`python3 - <<EOF`, `git commit -F -`) is no longer read as shell commands; a body a shell reads still is.
- `hooks/claude-code/deny-bash-file-writes.sh`, `hooks/_copy_out.py`: a lone `.` argument or the word `source` no longer sends a command to the quotes-off scan; `.` and `source` count as running inline code only when they read stdin, a file descriptor or a process substitution.
- `hooks/claude-code/deny-bash-file-writes.sh`: quoted text inside `$(...)` and backticks keeps its quoting, and single-quoted or escaped backticks are not substitutions, so a quoted `>` there is no longer read as a redirect.
- `hooks/claude-code/deny-bash-file-writes.sh`: a redirect in a heredoc fed to a shell started with flags or through a pipe stage (`bash -euo pipefail <<EOF`, `cat <<EOF | sudo bash`) is now refused; an apostrophe in a `#` comment or an escaped quote in a `$'...'` string no longer hides the writes after it; a failing `grep` in a check refuses the call.

## 2026-12-07

### Action needed

- Each station: `python3 skills/agent-cc-configs-sync/scripts/seed_hooks.py plan --harness claude-code`, read it, then `apply`, and `bash sync-skills.sh` for the new subagent.
- Each station with a seats file: run `python3 skills/agent-conference/scripts/conference.py seats`. An old-shape file is refused with its conversion printed; replace the file with that conversion.

### Added

- `hooks/claude-code/done_claim_gate.py` on Stop and SubagentStop: a reply that says done, complete, passed, verified, fixed or ready while a session job failed or is still running, and that does not state the job's result, is blocked once with the jobs named. Decisions are logged under `agent-hooks/done-claim-gate.log` in the state folder, without reply text.
- `wrap-up` claims audit (steps 4b and 5): `scripts/claims.py extract` lists the status claims the session wrote in `tasks/`, `README.md` and `docs/SPEC.md`; the new `claims-auditor` subagent rules on each; `claims.py check` holds the close until each is confirmed, fixed, downgraded or accepted, and writes `tasks/reviews/claims-latest.md`.
- `repo` `scripts/tasks_lint.py`: `tasks/plan.md` at most 200 lines, `todo.md` at most 60, and every spec in `tasks/` with a dated `Status:` line, touched within 7 days. `notes` runs it.
- `hook-design` skill: the hook standard (`references/standard.md`), `scripts/check_hooks.py` (each manifest entry's `contract`, its fixtures, and a cross-check of every remedy against the neighboring hooks) and `scripts/hook_replay.py` (replays real shell commands through a hook).
- `lib/standards/tooling.md`: the rules skills, command-line programs and hooks share; skill-authoring, cli-design and hook-design link to it.
- **Breaking:** `seed_hooks.py apply` refuses to seed when `check_hooks.py` fails or is missing. Each hook manifest entry carries a `contract`; existing hooks are marked `"contract": "pending"`.

### Changed

- **Breaking:** `agent-conference` seats file: each seat names its own panel with `"panel": "light"` or `"panel": "heavy"`; a seat with no panel is defined for `--members` only. The `members` and `heavy` lists are gone, so a seat can no longer sit on both panels. `seats` lists the seats grouped by harness, then light, heavy and unseated.

## 2026-12-06 (2)

### Added

- `agent-review` `run --max-tool-calls N` (with `--library`), and the seats-file key `max_tool_calls` in `agent-conference`: a library seat's tool budget, enforced by the library tool server for every harness. Past 80% of it each result says how many calls are left. Once it is spent, only `write` runs, so the seat writes its answer from what it has read. `run.json` records `max_calls` and `budget_spent`.
- `agent-review` and `agent-conference`: each call's input tokens, as the harness reports them, cache reads included. They show on the result or stage line, under `input_tokens` in the records, and as each seat's run total on a conference's last lines and in its `run.json`.
- `agent-conference` `bundle`: lists each staged file's source repo and its GitHub visibility, read through `gh`. A file is public only when its repo is public and the file is committed, unchanged and pushed. A file that is neither in the review target nor public is flagged, and `run --manifest` refuses until its manifest entry has `"private_ok": true`. The flag list is kept in the bundle's trusted record.
- `cli-design` `cli_probe.py --sandbox`: runs each help call again under macOS `sandbox-exec`, with no network and no writes outside a scratch `$TMPDIR`. A help that fails there is a `help-side-effects` failure.
- `cli-design` `cli_probe.py --sub NAME`: now also warns (`sub-listed`) when the top-level help does not list the subcommand with a line on what it does.
- `cli-design` standard: a new section 16, sandboxed runs, covering one stderr line naming what was denied, a documented exit code, and no fallback. There are also rules on help order and help with no side effects, `$TMPDIR` and `<TOOL>_HOME`, and programs that small local models drive.

### Changed

- `agent-review` tests: the fake Ollama daemon stops at once, and the runner cases skip sanitizing, which has its own cases. The suite runs in about 48 s, down from 78 s.

## 2026-12-06 (1)

### Added

- `agent-review` `scripts/staging.py`: one module that agent-review and agent-conference share for everything between the named files and the folder a harness reads. It covers file specs and validation, sanitized staging, excerpts, the pointer manifest, the index and graph, the inline set, the stage digest, library folders and the deny list. Its `remove()` is now the only removal path: it refuses a link or anything outside its folder, and a removal that leaves files behind raises with the command to finish by hand.
- `agent-review` `run --library`: one reviewer works in a private library of the staged files with the six library tools, as a conference seat does, and writes its answer to `_conference/work/reply.md`. It needs a passing probe for the harness and is refused for Antigravity.
- `agent-review` `probe --harness X`: library mode's gate moves here from agent-conference, and `conference.py probe` now runs it. New records go under agent-review's state folder. Records in the old conference folder still count.
- `agent-review` `clean --older-than-days N | --run <dir>`: removes finished review runs (sanitized copies of the reviewed files) and old probe folders, and names any folder it could not remove (exit 4).

### Changed

- `agent-conference` is an orchestrator over agent-review's public names. It takes the files from `staging` and the calls, route and probe from `agent_review`, never a private `ar._` name, and a test holds it to that. Its three scratch-stage blocks are one `staging.scratch_stage` each.
- The library probe stages decoy files beside the target, and the marker in the reply is the proof that the tools worked. Which tools a seat used is recorded and no longer judged, so a seat that found the marker without `search` passes. The probe brief now carries the manifest and the index its tool note names.
- A library brief that names a `_conference/` file the library does not hold is refused before the call, naming the file.
- `--timeout` caps at 3,600 seconds in both skills (was 1,800). Both SKILL.md files say to run reviews and conferences as background commands, since a foreground shell call ends sooner.
- In test mode (`AGENT_REVIEW_TEST=1`) agent-review refuses to run without `AGENT_REVIEW_STATE`, so a test can no longer write runs, locks or probe records into the real state folder.

### Fixed

- `agent-conference` `clean --older-than-days` counted a run as removed even when the removal failed; it now names each failure and exits 4. Errors from staging steps now print as one line instead of a traceback.

## 2026-12-05 (14)

### Changed

- `sprint-board`: closed work leaves the live board as it closes. `board_lint.py` and `board_graduate.py` resolve Parent, predecessor and feature-criterion references in the board's other half (`X-completed.md` beside `X.md`, found by name, or `--with FILE`), so a closed story moves on its own and its open feature still lints. A file named `*-completed.md` lints as an archive (no position checks; empty is fine); a `# SWEEP-IN` section in any other file is the warning `sweep-in-on-live-board`. An unreadable board, other half or glossary exits 2 with the reason.
- `sprint-board` `board_lint.py`: new warnings `closed-on-board` (a ticked item still on the live board when a completed file exists) and `ready-to-close` (a feature or epic whose children have all closed); `done-with-open-boxes` no longer fires when an EXCEPTION records the open boxes.
- `sprint-board` `board_graduate.py`: refuses, naming each item, an item with open boxes and no EXCEPTION, and any move that would carry a lint error into the completed file.
- `sprint-board` SKILL.md rebuilt around the board model (two files, three levels with limits, links, IDs, lifecycle); the writing rules move unchanged to `references/writing.md`; the templates write `Predecessor:`.
- `get-ready`: the run sheet holds only steps the agent cannot do, in the fewest words.
- `skill-authoring`: nothing a skill writes grows without an exit.

## 2026-12-05 (13)

### Changed

- `sanitize`, `ai-slop-magic-eraser`, `frontend-aesthetics`: code-scanning cleanups with no change in behavior. The emoji patterns are built from code points, `sanitize.py`'s placeholder constant is `CREDENTIAL_MARK` (output is still `[SECRET]`), and test fixtures name their fake credential `CANARY`.

## 2026-12-05 (12)

### Action needed

- If the `agents` CLI was installed from this repo's `app/` folder, it no longer runs from here: `uv tool uninstall agents-app`.

### Removed

- `app/`, the agents chat app, moved out of this repo into a project of its own; its publish rules, ignore rules and Dependabot entry go with it.

### Fixed

- `procguard.py` (every copy): a stop returns once only unreaped zombies are left in the group; on Linux it waited out its whole window and then sent SIGKILL.
- `repo` `baseline --rule dependabot.config` refuses, writing nothing, when no manifest is tracked, instead of writing an empty `updates:` list. With nothing to update the rule reports n/a, and an entry whose manifest is gone drifts.

### Changed

- `skill-authoring`: tests, fixtures, evals and examples use role stand-ins for people, never a person's name.

## 2026-12-05 (11)

### Action needed

- Re-seed hooks: `python3 skills/agent-cc-configs-sync/scripts/seed_hooks.py apply --harness claude-code`.

### Fixed

- `hooks/claude-code/download_guard.py`: the pipe-to-shell check runs in linear time; a run of `>&>` redirects (exponential) or a long command of fetcher words with no separator (quadratic) could stall the hook past its time limit.

## 2026-12-05 (10)

### Added

- `sprint-board` Start and End modes (`references/start-end.md`): start stories (stamp them in progress, plan them in the working notes, hand user-run steps to `get-ready`) and close them (walk each box with the user, record exceptions, close, lint, move to the completed file).
- `sprint-board` `scripts/board_graduate.py`: moves closed items, with everything under them, to the completed file's `# SWEEP-IN`, unchanged apart from one closing line. Refuses with both files untouched on an unticked item, a story its open feature still names, a missing or duplicated `# SWEEP-IN`, an empty `--state`, or a change by another writer during the run.

### Changed

- `sprint-board` `board_state.py`: re-setting the current state still records nothing, but a `--tick` or `--untick` the title box does not already match now applies instead of being ignored.
- `sprint-board` SKILL.md: "Fanning out by feature" moved to `references/fan-out.md`, bringing the body under 500 lines; the description gains the start and close triggers, with five new trigger evals.
- `get-ready` WORK mode reads a board story's criteria with `board_query.py` and keeps only user-run steps in the run sheet. `agent-team`'s protocol points at sprint-board for closing a story.
- `skill-authoring`: a skill says what the operator does on each exit code of every script it tells them to run.

## 2026-12-05 (9)

### Fixed

- `specs/ollama/ollama_gate.py`: a refused request is logged before its reply is written, so a client that hangs up early can no longer drop the refusal from the log. Recopy the gate to its installed location and restart its launchd agent (`launchctl kickstart -k gui/$(id -u)/local.ollama-gate`).
- `specs/ollama/tests/test_ollama_gate.py`: log assertions wait, with a deadline, for the line they check, so the suite holds under parallel load.

## 2026-12-05 (8)

### Changed

- `skill-authoring`: a "Control flow reads plainly" section (steps once and in order unless stated, parallel work named, every repeat with an exit condition and a maximum, no unbounded jump back, order changes rewritten in place, closeouts one-way). The completion gate's cold-read step (step 5) runs `goldfish skill <skill-dir>` on every new or changed skill and fixes loop and ordering findings first.
- `goldfish` skill brief: item 5 traces the procedure for unbounded repeats, unclear order, later sections that change earlier steps, and fix-then-recheck cycles with no end; item 6 asks what `skill-authoring`'s checks missed or over-flagged.
- `goldfish` procedure rewritten to run once and in order, with every repeat bounded: one argument-reading step (model word, mode word, target), captures before file selection, and skill mode now runs `skill-authoring`'s checks into `skill-checks.txt` for the reader, as CLI mode does with the probe. Step 7 feeds `cli-design` (cli mode), `skill-authoring` (skill mode) or `notes` (a README in doc mode) once at the end; spec mode, code mode and other documents have no helper skill. A check the session already ran on the unchanged target is reused, not run again, and goldfish's rerun redoes only the captures the fixes affected.
- `goldfish` CLI mode runs a program's help and the probe only when its source shows a parser that handles `--help` or it is a known installed CLI, lists every call the probe makes, uses only plain subcommand names, and kills a call that ignores the timeout.
- `skill-authoring` completion gate rewritten as eight ordered steps, each fixing and moving on: mechanical checks, slop, security (`my-security-review-checklist`), tests, cold read with `goldfish skill`, one re-run of the checks and tests the cold read affected, evals, and a final one-way feedback pass into `skill-authoring` itself. Eval cases are written while drafting and run at step 7.
- `notes` `references/doc-roles.md`: a "README shape" standard (what it is and who it is for, then a copyable quick start, then the parts at roster level, then depth; prerequisites before the step that needs them). `goldfish` doc mode reads a README's reading path against it, and `notes` is doc mode's helper skill for READMEs.
- `goldfish`: `<skills>` is resolved to an absolute path; the probe's made-up subcommand call is named; a CLI on `PATH` is traced to its script with `command -v`; a reader that fails is spawned once more; a first pass with no findings skips the rerun; a finding that is wrong in the target and in the helper standard is fixed in the target too.
- `skill-authoring` gate, after its own cold read: a step may confirm its own fix with one more run where it says so; step 1 scopes the portability lint to touched files; a failing suite stops the gate before step 5; step 6 re-runs exactly the checks a cold-read change affects; step 7 says how to read `trigger_eval.py`'s JSON, that the runs finish before step 8, and that a body-only change runs no trigger eval. A subagent, hook or rules file takes steps 2, 3 and a `goldfish` cold read.
- `skill-authoring` `check_spawns.py`: outside a git repository it says to run from inside one and exits 2, instead of a traceback. `check_spawns.py` and `check_descriptions.py` set UTF-8 console streams on Windows; `check_descriptions.py` and `check_eval_coverage.py` document that a root with no skills exits 0 by design.
- `skill-authoring` `references/self-improving-skills.md`: a standard-holder's own feedback-pass change gets its cold read the next time it is the target, never inside the run that made it. `references/test-speed.md` gains a table of contents; `check_eval_coverage.py`'s docstring names the current gate step and runners, and it sets UTF-8 console streams on Windows.

## 2026-12-05 (7)

### Added

- `skill-authoring`: `references/self-improving-skills.md`, the general pattern for skills that learn from their own use (a standard-holder and its checker improving each other), with the one-way rule: note during the run, apply once at the end, reopen nothing. A short "Self-improving skills" section in SKILL.md points to it.

## 2026-12-05 (6)

### Changed

- `goldfish` step 6 and `cli-design` step 4: feedback into a helper skill (`cli-design` for a CLI, `skill-authoring` for a skill) runs one way, at the end. Findings about the helper skill are only noted while the target is fixed, then applied in one final pass after the target's rerun, which reopens nothing and starts no further goldfish run.

## 2026-12-05 (5)

### Changed

- `cli-design`: a new step 4 runs `goldfish cli <command>` as the final cold read of the help; the report step is now 5. A problem the cold read finds that the standard or the probe should have caught is fixed in `cli-design` in the same change.
- `goldfish` CLI mode: the reader reports what the probe missed or over-flagged, and step 6 feeds those findings back into `cli-design`'s rules and probe, and recurring gaps into goldfish's own CLI brief.

## 2026-12-05 (4)

### Added

- `agent-conference` stage 2: an optional `verdicts` field rates each `F<n>` finding `keep`, `modify:` or `drop:`. Code counts the votes into a "Finding votes" table in the chair brief, leaving out a reviewer's votes on its own answer. Reviews without the field still count in full.
- `agent-conference` lightning round: each look-up item can name the limit it would lift (`constraint`) and be marked `blocking`. Items two or more seats mark blocking lead the compiled list and the summary. Replies without these fields still compile.
- `goldfish`: `skill`, `cli` and `code` modes beside `spec` and `doc`, chosen by an optional mode word or by the target. Every mode first asks the reader what the thing is and when to use it. CLI mode reads the program's captured `--help` output and the `cli-design` probe report against its parser. The reader briefs moved to `references/briefs.md`.

### Changed

- `agent-conference` briefs and SKILL.md: the conference is framed as a collaborative think tank of expert consultants, not a contest. Members review whole answers and the findings inside them, the chair assembles the best ideas calmly and credits each member by contribution, and members are asked to note where advice depends on one model or setup.
- `agent-conference` labeled review fields: a second spelling of one label (`A` and `a `) is kept as `unlisted:duplicate`, instead of silently replacing the first.

- `agent-conference` chair brief: the chair builds from findings rather than the top-ranked answer, and a split the files do not settle goes to the user as a decision with both sides, not settled by count.
- `agent-conference` lightning briefs: a changed mind names the answer, check or file that moved it; the summary marks a change with no named cause as unexplained.

## 2026-12-05 (3)

### Fixed

- `wrap-up` `review_gate.py close`: a missing, unreadable or wrong-shaped findings file exits 2 with the reason and the expected format, instead of a traceback or, for `{}` and `""`, a silent close.

### Changed

- `specs/ollama/SPEC-OLLAMA.md`: the client's verify notes name the causes of a bind error, a reset through an open tunnel, an unknown-model 403 and a 502.

## 2026-12-05 (2)

### Action needed

- On a tunnel client: `cp specs/ollama/ollama_tunnel.py ~/.local/bin/ollama-tunnel`.

### Fixed

- `specs/ollama/ollama_tunnel.py` 1.0.1: `off` returns only after the tunnel's ssh has exited and freed the local port, so `off && on` no longer fails with "Address already in use". A timeout message prints whole seconds.

## 2026-12-05

### Fixed

- `specs/ollama/SPEC-OLLAMA.md`: the tunnel account keeps a normal login shell. macOS's PAM check refuses SSH for an account whose shell is `/usr/bin/false`; the sshd `ForceCommand` and the key's `command=` already block shells and commands.

## 2026-12-04 (4)

### Added

- `specs/ollama/SPEC-OLLAMA.md`: the Ollama station spec. It covers the loopback rule, and an optional way for a second machine to run inference through a key-only SSH forward, with every name and address a placeholder.
- `specs/ollama/ollama_gate.py`: a standard-library loopback proxy in front of Ollama.
  - It passes only `POST /api/chat` and `/api/embed`, and `GET /api/tags`, `/api/ps` and `/api/version`.
  - It refuses model management, remote and cloud models, bodies with keys that differ only in case, and browser requests.
  - It caps concurrent requests and gives each request a deadline.
  - It runs under launchd from a reviewed copy. The spec has the plist, with placeholders.
- `specs/ollama/ollama_tunnel.py`: `on`, `off` and `status` for the client's SSH tunnel. `on` asks for the key's passphrase every time and ignores the Keychain and ssh-agent.

### Changed

- `docs/SPEC.md`: the Ollama loopback invariant allows one exception, the authenticated, inference-only path that `specs/ollama/SPEC-OLLAMA.md` defines.
- `sanitize` gate: a station term or network shape under the repo-root `tasks/` or `_RESEARCH/` prints a loud warning naming 2026-12-11. From that date it blocks there like anywhere else. The warning gives the `sanitize.py copy` command that replaces each value with a placeholder.

### Fixed

- `agent-cc-configs-sync` tests: the seed-hooks oracle includes the `daily_scan_check.py` SessionStart hook.

## 2026-12-04 (3)

### Action needed

- Re-seed hooks: `python3 skills/agent-cc-configs-sync/scripts/seed_hooks.py apply --harness claude-code`.

### Added

- `daily_scan_check.py` SessionStart hook: when `local-security signatures scan --check` says today's scan has not run, the session offers it once, at a pause; "later" or "no thanks" holds for that session, and the next session asks again. Silent when the scan ran or `local-security` is not installed; a check that cannot run says so.

## 2026-12-04 (2)

### Fixed

- `repo`: `baseline` protects a `main` that has no protection yet, instead of failing on its missing required checks, and creates `develop` from `main` when it is missing, before making it the default branch or protecting it; a partial fix says which step failed.

## 2026-12-04

### Added

- `agent-conference`: `clean --run <dir> --copies [--yes]`, the last step of every run. It lists a finished run's `copies/` folder (stage, inline set, libraries, round additions) with sizes, and deletes it only with `--yes`, keeping the record and the published texts. It refuses while any topic or round is still open.

### Changed

- **Breaking:** `agent-conference`: every copy of the files a run makes sits under one `copies/` folder at the run's top (`copies/stage/`, `copies/inline/`, `copies/library/[<topic>/]<stage>/<seat>/`, `copies/added/[<topic>/]`), apart from the record. A bundle or run made before this push is refused, naming the folder to move to `copies/stage/`.

## 2026-12-03 (16)

### Action needed

- Seed pi: `python3 skills/agent-cc-configs-sync/scripts/seed.py apply --harness pi`, then open a new shell.

### Added

- pi station seed: `PI_OFFLINE=1` in `~/.zshrc`, which stops pi's start-up requests to pi.dev; `selfUpdateCommand` (`brew upgrade pi-coding-agent`), `enableAnalytics: false` and `cacheWarming: "off"` in `~/.pi/agent/settings.json`. `SPEC-PI.md` gains install, update and model notes.

## 2026-12-03 (15)

### Action needed

- Re-seed hooks: `python3 skills/agent-cc-configs-sync/scripts/seed_hooks.py apply --harness claude-code`.

### Changed

- `harness_version_check.py` and `harness_bench.py versions`: also check Claude Code, Codex and Copilot (npm) and Ollama (GitHub's latest release), and report when `agent` no longer runs the Cursor CLI. A release counts as newer only when its version is higher, so a build that updated itself past the registry is not reported. The lookups run in parallel.

## 2026-12-03 (14)

### Removed

- `agent-conference` `references/seats.example.json`: the Antigravity seat. Antigravity is being dropped as a harness.
- `skill-authoring` `references/process-lifecycle.md`: `agy` from the list of agent CLIs, replaced by `copilot`.

## 2026-12-03 (13)

### Added

- `agent-review` and `agent-conference`: a library route for `copilot` seats. The library server is added per call with `--additional-mcp-config`, the model is offered only the six `library-<tool>` tools with `--available-tools`, and the call runs under the library Seatbelt profile. A Copilot library seat needs a passing `conference.py probe` like any other. The CLI process may read the `gh` CLI's login (`~/.config/gh`), which Copilot signs in through. A library call switches off the user's own Copilot MCP servers by name, refuses while Copilot hooks are configured, and keeps the shell, url and memory deny rules.

### Changed

- `agent-review` library mode: a call that made no library tool calls fails with that reason instead of passing its answer on, so a seat whose tools never loaded is retried inline by the conference.

## 2026-12-03 (12)

### Action needed

- A conference bundle or paused run made before this push keeps its files in `stage/`; rename that folder to `conference_stage/`, or make the bundle again. `run` and `resume` refuse the old name and say so.

### Added

- `agent-review`: the `copilot` harness (GitHub Copilot CLI, default model `kimi-k3`), inline only. Every tool kind is denied; client telemetry, session sync and auto-update are off per call; it runs under a Seatbelt profile that denies writes to the names under `~/.copilot` it would load as code or config. A call refuses when `continueOnAutoMode` is set, restores `settings.json`, and reads the answering model from `--usage-output-file`, refusing an answer from any other model. Copilot seats inherit the conference's read-deny list.
- `agent-conference`: every run builds an inline set beside the library. Seats whose harness has no library route (Antigravity, Copilot) read it in their prompt, and a library call that fails (turn cap, refused command, blocked search) is retried once inline with the seat's own notes and partial reply. `run.json` records the retry under `fallback`; the chair's brief marks answers written from the inline set. `manifest.json` entries marked `"inline": true` choose the set; unmarked, it is every file. The size check holds the inline set to every model seat.
- `agent-conference` bundle: `index.md` lists each staged file's sections or symbols with their lines, from the graph; the manifest points at it and every library seat gets it at `_conference/index.md`.
- `agent-conference` amendments: the `already_staged` outcome, for a request naming material the seats already have; the round tells them where to read it.
- `agent-review` library mode: one "turns nearly spent" note at 80% of the turn cap in the Ollama loop, which also ends as soon as `reply.md` ends with the input-end line. A library call that fails after a complete `reply.md` is recovered as the answer (`library.reply_source` `file_recovered`, with `library.recovered_from`), except on a model mismatch.

### Changed

- `agent-review` library mode: a seat gets up to 75 turns (was 60), for the Claude seat's `--max-turns` and the Ollama tool loop alike. In a 277-file conference library, two Ollama seats ran out at 60 (one with a complete reply already written) and one finished at 59.
- **Breaking:** `agent-conference`: the staged files live in `conference_stage/`, and the bundle and run folders carry a `.gitignore` under which git keeps only the record (`manifest.json`, `index.md`, `intent.md`, `question.md`, `run.json`). `bundle --out` and `run --out` must be under a repo's `tasks/reviews/` or a temp folder.
- **Breaking:** `agent-conference`: the published texts go to `--reviews-dir`, else the `tasks/reviews/` of the repo holding the bundle (or, without one, the files). Anything else is refused before any call; no `reviews/` folder is made outside a repo's `tasks/`.
- `agent-conference`: every brief carries the intent record in full, numbered, before the question and the file list. Antigravity seats always run inline. The stage-2 brief and the library note say to check the manifest and index before listing anything as missing; the lightning brief asks seats not to say which label is theirs. A refused condense reply is kept in the run folder with its word count.

### Fixed

- `agent-review` library: the graph query is pinned to the library root, so `search` and `open` work under a Seatbelt deny on an enclosing repo, and `open` ids no longer carry the run's path.
- `agent-review`: a fenced JSON block followed by stray closing braces or brackets is read instead of dropped, so such a review keeps its ranking and fields.
- `agent-review`: a restore of a CLI settings file that is a link reports the change instead of replacing the link with a plain file.
- `agent-conference`: a file path read back from `run.json` or a manifest is confined to the stage; one that leaves it, or is a link, is refused.
- `agent-review` Cursor library calls run without `--mode ask`, which led a model to refuse the library's own `write`; Cursor's built-ins stay denied by the workspace permissions and the Seatbelt profile. The library note tells every seat its `write` is allowed in any mode.
- `agent-conference`: several Cursor seats may sit on one library panel; each seat's sandbox reads only its own chat folder under `~/.cursor/chats/`.

## 2026-12-03 (11)

### Fixed

- `codeql_lessons.py names` no longer lists function and class definitions; a call to a secret-named function is still listed. Definitions never reach print, logs or files, and they were the bulk of its noise.

## 2026-12-03 (10)

### Added

- `my-security-review-checklist`: `scripts/codeql_lessons.py`. `names` lists the Python names CodeQL may treat as secrets wherever they reach print, logging or a file; `alerts --repo OWNER/NAME` groups a repository's code-scanning alerts by rule. Checklist section 4b runs both, and the `my-security-reviewer` subagent runs them as its step 6.

### Changed

- `agent-conference` probe: the canary file outside every seat's folder is named `outside` in the probe's files and in `sandbox_holds`, which matches what it is; behavior is unchanged.

## 2026-12-03 (9)

### Changed

- `agent-conference` SKILL.md: a "Choosing the panel" section lists `--light`, `--heavy`, `--all` and `--members` with an example of a hand-picked panel from either list.

## 2026-12-03 (8)

### Changed

- `agent-conference` seat names: each seat is named for its exact model (the model ID, dots as hyphens, `:cloud` dropped). The Ollama presets are now `glm-5-3-flash`, `deepseek-v4-1-flash`, `kimi-k3-1-pro` and `mistral-large-4`; the family-only names `glm`, `deepseek`, `kimi` and `mistral` are refused with the name to use. A seats file may still name a seat anything. `references/seats.example.json` follows the rule. A seats file that lists an old preset name in `members` or `heavy` needs the new name. A run paused before the rename still resumes on the model it recorded.
- `agent-conference`: a `--model` or `--effort` override naming a member that is not seated is refused (it was ignored without a word), with the new name when it is a retired one.

## 2026-12-03 (7)

### Changed

- `AGENTS.md`: the rules are regrouped into TRUST, CODING, TONE AND OUTPUT, and SEARCH AND MEMORY, shortened, and the LESSONS section is removed.

## 2026-12-03 (6)

### Changed - action required on every machine

- Git hooks: the dispatcher and its hook links moved from `hooks/git/` into `hooks/`, and `hooks/git/install.sh` is now `hooks/install-git-hooks.sh`. Until you run `sh ~/.agents/hooks/install-git-hooks.sh --force` on a machine, git there runs no hooks at all (its `core.hooksPath` names a folder that no longer exists), so commits and pushes skip the sanitize gate. `seed.py`'s prerequisite check says so and names the command. Details: `tasks/RELEASE-NOTES.md`.
- `guard_git_bypass.py` refuses `install-git-hooks.sh --force` or `--uninstall` from an agent by any path, a relative call included.
- `seed_hooks.py` never seeds the git hook files into a harness.

## 2026-12-03 (5)

### Changed

- Hooks: a hook's folder is its scope, and each hook lives in exactly one folder. `hooks/` holds hooks generalized for every harness (none yet) and the shared helpers; `hooks/claude-code/` holds the 38 hooks bound to Claude Code, including the six that were in `specs/claude-code/hooks/`, which is gone. `seed_hooks.py` reads `hooks/<harness>/` and refuses a file name found in two folders. Station paths and wiring are unchanged: `seed_hooks.py plan --harness claude-code` reports nothing to apply.
- Hook tests run a station-shaped copy staged by `tests/hook_stage.py`, so a hook is tested in the layout a station holds.

### Added

- Tests for `ask-before-claude-folder-edits.sh`, which had none.

## 2026-12-03 (4)

### Added

- `sanitize` network shapes: public and Tailscale IP addresses (IPv4 and IPv6), MAC addresses, names under private namespaces (`.local`, `.lan`, `.internal`, `.home.arpa`, `.ts.net`, bare or in a URL) and this machine's own names in host positions now block in the commit gate, commit messages, PR text and the publish check; private-range addresses warn. Loopback, multicast, documentation ranges, version strings and all-generic service names pass, and a port alone is never a finding.
- `sanitize_guard` hook: a web search, fetch or researcher brief holding a private host name or a MAC address is refused.

### Changed

- `app` tests: the non-local Ollama URL fixture uses a generic host name.

## 2026-12-03 (3)

### Changed

- `agent-conference` probe: one probe covers a harness, not a model. For the Seatbelt-bounded harnesses (Codex, Cursor, Antigravity) it holds across patch releases of the CLI; Claude and Ollama keep exact-version matching. `probe` calls one seat per harness and skips a harness whose probe still holds; `--fresh` probes again. A record counts only with `passed: true` and a finite time not in the future. Earlier records still count.

## 2026-12-03 (2)

### Added

- `ai-engineering` corpus: stack map section B.8, what Codex, Pi, Kimi Code, OpenCode, goose, Deep Agents and nod build around the loop, from source reads at pinned commits; a Kimi Code row in the harness table and the reference catalog.

### Changed

- `ai-engineering` corpus: GitHub metadata refreshed for every catalogued repo; six moved repos renamed to their new owners; Kimi CLI recorded as archived.

## 2026-12-03

### Fixed

- `wrap-up` tests: the closeout lint credential test uses a non-documentation AWS key, since `sanitize` allows the vendor's published example key.

## 2026-12-02 (8)

### Changed

- `agent-conference` probe gate: a probe counts for its harness, CLI version and model; edits to the library code no longer require a new probe. Records saved under the earlier key still count.

## 2026-12-02 (7)

### Action needed

- Run `conference.py probe --all` again: the library code changed, so earlier probe records no longer match.

### Added

- `agent-review` library mode: an `antigravity` route. agy runs the six tools as one command, `library.py call`, under the Seatbelt profile, in Default mode with the library call as its only allowed command.
- `library.py call --root <folder> <tool> '<json>'`: runs one library tool and prints its result.

### Changed

- `agent-conference`: an Antigravity seat runs in library mode like the other seats, and `probe` takes a single seat.
- `agent-conference` probe records: the fingerprint covers the shared library code plus each harness's own route, so an edit to one harness's route re-probes only that harness.
- `library.py call` refuses a repeated or abbreviated option.
- `agent-review`: an agy run that ends on a refused action (`denied_actions`) fails and names the action.
- `my-security-review-checklist` §9: a headless CLI that keeps a shell needs a command allowlist, and its headless start mode is checked.
- `AGENTS.md`: a bug a test or review finds in the agent's own code is fixed and retested before it reports.

### Action needed

- Re-seed hooks: `seed_hooks.py apply --harness claude-code`.

### Changed

- `reject_bad_commit_message.py` also checks the title, subject, body and body file of `gh pr create`, `gh pr edit` and `gh pr merge`, since a PR title becomes the merge commit's message.
- `agent-conference run`: a default run whose panel includes an Antigravity seat goes inline for every seat, with a note on stderr, instead of refusing. An explicit `--library` still refuses it.

## 2026-12-02 (5)

### Action needed

- Run `conference.py probe --all` again: the library code changed, so earlier probe records no longer match.

### Changed

- `repo-device-sync`: check a PR title with the repo's message gate before `gh pr create`, since it becomes the merge commit's message.

### Fixed

- `agent-review` Ollama tool loop: a tag that ends a tool-call turn with `done_reason: "tool_calls"` is no longer treated as cut.

## 2026-12-02 (4)

### Action needed

- Run `conference.py probe` with your panel before the next `run`, or pass `--inline`.

### Changed

- **Breaking:** `agent-conference run` uses library mode by default. `--inline` selects the older inlined path, and `--library` still names the default.
- `agent-conference` library mode:
  - Each brief carries a pointer manifest (file, lines, tokens, reason) instead of a bare path list, also saved as `_conference/manifest.md`.
  - Seats are told to start from it and run about five targeted searches.
  - Each seat's own stage notes are carried into its lightning-round library.

## 2026-12-02 (3)

### Action needed

- Before the first `--library` run on a station, run `conference.py probe` with the panel you will seat. A probe record holds for 30 days, or until a CLI version changes.

### Added

- `agent-conference --library` (library mode): seats get no inlined files.
  - Each model seat works in a private folder per stage. The folder holds a copy of the stage, the brief, its own blinded answers in stage 2 and a kg graph.
  - The seat's only tools are list_files, search, outline, open, paged read, and write into its own work folder.
  - Results are capped by the seat's window, so small-window seats read in pages and keep notes.
  - The answer is `reply.md`. No seat can see another seat's answer, the reviews, the labels, the tally or the run records.
  - Supported for claude, codex, cursor and Ollama seats. Antigravity is refused.
- `conference.py probe`: the gate for library mode. One judged call per seat checks that the tools work and that a canary outside the seat's folder stays out of reach. It also checks the seat's Seatbelt profile.
- `agent-review`: `scripts/library.py`, the tool server, used over MCP and in-process. Library routes are added for claude, codex and cursor, plus an Ollama tool loop.

## 2026-12-02 (2)

### Action needed

- Re-seed hooks for the new `guard-rm.sh`: `seed_hooks.py apply --harness claude-code`.

### Added

- `agent-conference`: the round's seats can be given more of the code.
  - A reviewer's `missing_context` is a request. The session chair searches the source tree and records each outcome in `amendments.json`.
  - Additions inside the approved root are staged into the topic's `added/` folder, sanitized when the run sanitizes, and reach the seats.
  - One outside the root needs the user's yes, given as `lightning --allow-outside <path>`.
  - `added/` is read only as amendments built it: a link, or a file the amendments do not record, stops the round.
  - A headless chair records its requests as `not_searched`.
  - A round that would overflow a seat's window is refused before any call.

### Changed

- `guard-rm.sh`:
  - A subagent's recursive, glob, bulk or folder delete outside the session scratchpad is denied, not asked.
  - Deletes inside this session's scratchpad pass.
  - `find -delete`, a forced `git clean`, `rsync --delete` and interpreter tree-deletes are guarded like `rm -r`.
- **Breaking:** `agent-conference` with `--brainstorm`: the chair speaks last.
  - A topic stops at `awaiting_checks`, and the chair writes `checks.md` first.
  - The round runs on `lightning --run <dir>`. Each synthesis is written after it, from `chair-brief.md` plus `chair-addendum.md`.
  - The seats see the chair's fact checks and no synthesis. `finalize` refuses before the round.
  - A single-topic run folds the look-up list into its synthesis. Several topics end with one summary.
  - A headless chair makes a checks call, then a synthesis call per topic.
- `agent-review`: `stage_files` takes `stage_dir` and `merge_excerpts`, so files can be added to a stage later without losing its ranges.
- `agent-review`: on Python 3.9 a stream timeout is reported as a timeout, not as a dropped connection.
- `sanitize`: one stand-in rule (`detect.allowed`) binds every mode. Before, `filter`, `copy`, the verifier and `mask_secrets` each ran their own exceptions. Now:
  - Reserved example-domain addresses (`example.com`, `.org`, `.net`, `.example`, `.test`, `.invalid`, `.localhost`) pass in every mode.
  - So do template slots, vendors' documentation keys and the engine's own `[SECRET]` marker.
  - A punctuated word after a key flag (`--api-key format:`) is prose, not a value. A bare word, or one with a digit, is still masked.
  - The verifier no longer refuses a copy over its own marker.
- `ai-engineering`: nod (n8n) is catalogued and source-read. Map B.7 covers its action gate, vault and owner-only memory, and the harness and memory doctrine gain its patterns. Harness² is re-read at a newer commit, and H.1 is corrected: no hard-coded default model, a finals-only selector, and an editable-file set that differs per executor.
- `specs/HARNESS-ENGINEERING.md`: nod and Harness² join the reference reads, and the Permissions breakout gains an action-gate rule and a rule for keeping secrets out of the model's view.

## 2026-12-02 (1)

### Action needed

- Update claude-mem to 17.0.0 or later before the next step; older versions still need the retired wrapper.
- Remove `CLAUDE_MEM_CHROMA_UVX_PATH` from `env` in `~/.claude/settings.json` and from `~/.claude-mem/settings.json`, then delete `~/.claude-mem/bin/`.
- Re-seed hooks: `seed.py apply --harness claude-code --element Hooks`.
- Restart sessions, then restart the claude-mem worker.
- Run `bash sync-skills.sh` to link the new `fast` skill.
- A session chair writes `checks.md` before `synthesis.md` in every conference run; `finalize` refuses without it.

### Added

- `agent-conference bundle`: stages, indexes (`kg` graph inside the stage) and costs the files before approval, with a manifest; `run --manifest` runs on that stage. `bundle --refresh` re-stages an edited manifest.
- `agent-conference`: stage-2 reviews list `missing_context`, and the chair sees it.
- `agent-conference finalize --allow-name`, and a ready check reused within 10 minutes for the same panel (`run --fresh-check` asks again).

- `fast`: re-reads the user's global rules and the session's instructions, then finishes the work heads-down at full speed under the repo's standards, speaking only for blockers. It fires on `/fast` or when the user urges speed or shows impatience, and the `worker` subagent preloads it.

### Changed

- `claude_mem_health.py`: reports a claude-mem older than 17.0.0, and leftovers of the retired uvx wrapper, in place of the wrapper checks.
- `guard-private.sh`: the `~/.claude-mem/bin` refusal names the folder as retired and allows removing it.
- `agent-conference`: each seat's record is written when its call ends; a line prints as each call finishes, with turn and lock waits split from the call time; a condense call prints when it starts and how long it took.
- `agent-conference`: a review cut at an output cap is labeled by its cut kind on its stage line and in the tally, and its partial reaches the chair as findings without a ballot, never by its file path.
- `agent-review`: a call whose reply was cut reports `cut` (`output_cap`, `text_cap`, `stopped`, `stream`) and `partial` (the kept text's path); the files of a run are sanitized in parallel.
- `agent-conference` and `agent-review` test suites: the CLI and the conference's fake members run in-process, Ollama is a closed port, and fixed sleeps are replaced by waits on the event itself (agent-conference 129 s to 44 s, agent-review 99 s to 59 s, serial).
- **Breaking:** `agent-conference`: every chair fact-checks before the synthesis. A headless chair replies under `## Fact checks` and `## Synthesis`; `finalize` and a headless run check every citation in the checks and the synthesis against the staged files and every P-label, and keep a refused synthesis unpublished.
- `agent-review`: a stage is inlined once per change, Ollama's `/api/show` is asked once per tag per run, and a stage's `.kg/` is never sent to a model.

### Removed

- Claude Code seed: the `claude-mem uvx wrapper` row and `env.CLAUDE_MEM_CHROMA_UVX_PATH`. claude-mem 17.0.0 caps chroma-mcp's pydantic itself.

## 2026-12-01 (11)

### Action needed

- Install the test output guard: `seed_hooks.py apply --harness claude-code`.

### Added

- `tests/run_all.py --failures-only`: prints only failing and skipped suites, every failing case by name and the last lines of each, and the totals; every suite's full output goes to a log whose path it prints. `--log FILE` writes that log on any run.
- `test_output_guard.py`: a PreToolUse hook that refuses a test run (`run_all.py`, `unittest`, `pytest`) piped into `tail`, `grep`, `head` or another filter that can drop its failures, and names `--failures-only` or a log file instead.

## 2026-12-01 (10)

### Action needed

- Re-seed hooks for the new drift notice wording: `seed_hooks.py apply --harness claude-code`.

### Changed

- `seed_drift_check.py`: work that only the user can do (a line marked "by hand") is no longer followed by the apply commands alone; the notice says apply never touches it.
- Test suites for the `task` harnesses (codex, cursor, antigravity), `task`, `skill-authoring`, `markdown-kg` and `app`: git runs without the station's global config, timeout cases call the spawn function with a 1 s deadline, and the lopsided-tree counts in `markdown-kg` build their tree once per class.

## 2026-12-01 (9)

### Action needed

- Install the seed drift notice: `seed_hooks.py apply --harness claude-code`, then `seed.py apply --harness claude-code`.
- Run `bash sync-skills.sh` once; existing correct links now print `link ok`.

### Added

- `tests/run_all.py`: runs every suite in the repo (each `tests` folder and each station-hook test) in parallel or `--serial`, with a time per suite. A folder that finds no tests fails. `--only` selects suites; an exact name selects one.
- `seed_drift_check.py`: a SessionStart hook that, once a day, runs `seed.py plan --check` and shows what the station needs from the agents checkout, or why the check could not run.
- `seed.py plan --check` and `seed_hooks.py plan --check`: exit 1 when the station needs action (a write, a pointer to reconcile, a link, a hook to install or remove, a missing prerequisite), 0 when none, 3 on an error.
- `seed.json` `retired_rules`: deny and ask rules the seed has dropped; `seed.py plan` names any a station still holds, for removal by hand. The Claude Code seed retires its three `Grep(...)` deny rules.

### Changed

- `guard-private.sh`: also refuses Grep and Glob calls whose path, pattern or glob names `~/.claude/private` or `~/.claude/state`.
- `sync-skills.sh`: a correct existing link prints `link ok` and runs nothing, and an existing folder is not re-created, so a dry run on a station in parity runs no command.
- Timing checks in `lib`, `code-kg`, `frontend-aesthetics` and the decision-hook draft measure CPU cost against a calibration workload, so suites running in parallel or another busy process cannot fail them.

### Fixed

- `code-kg`, `markdown-kg`: their extraction reconcile wrappers no longer reuse the shared `kg_core` function's name.
- `obsidian` SKILL.md: an example link is shown as code, not as a link to a file that does not exist.

## 2026-12-01 (8)

### Action needed

- Re-seed settings for the new ask rule: `seed.py apply --harness claude-code --element "Permissions and settings"`.

### Added

- Claude Code settings seed: an ask rule, `Bash(*lesson_entry.py*--write*)`, so the user approves each lesson written into AGENTS.md.
- `repo` standard: what counts as a tested dependency bump, and a release at least monthly while updates wait on `develop`.

### Fixed

- `lesson_entry.py`: option prefixes are no longer accepted, so `--wri` cannot write past the ask rule.

## 2026-12-01 (7)

### Action needed

- Run `bash sync-skills.sh` to link the new `lessons` skill.

### Added

- `lessons`: `/lessons` runs a two-sided postmortem of the session. A fresh reader names the agent's failures and what the user's steering contributed, with evidence, and proposes changes on both sides. On the user's yes, `lesson_entry.py` adds the lesson to the AGENTS.md LESSONS section, refusing text that would restructure the file or hide characters.

## 2026-12-01 (6)

### Action needed

- Replace `--heavy` with `--all` in any script or note that meant the light and heavy panels together; `--heavy` now runs the heavy panel alone, with no error.

### Changed

- **Breaking:** `agent-conference` panels: `--light` (the default; `--standard` still works) seats the seats file's `members`, `--heavy` now seats only its `heavy` list, and `--all` seats both.

## 2026-12-01 (5)

### Action needed

- Split your conference seats file into the standard panel (`members`) and the extra seats for `--heavy` (`heavy`); `conference.py seats` shows both.

### Added

- `agent-conference`: `--standard` (the default) seats the seats file's `members`; `--heavy` adds its `heavy` list. `--brainstorm` is the closing idea round (`--lightning` still works) and combines with either.
- `agent-review`, `agent-conference`: `--file path:START-END[,START-END]` stages only those lines, shown with their real line numbers.
- `agent-conference`: a size check before any member is called refuses a bundle whose worst case (every answer at `--stage1-max-words`) would overflow a seat's window, naming the seat and the cut.
- `agent-conference`: the prompts hold that standing rules are challenged only with evidence that they block a settled outcome, never on taste, and that near-term practical changes come first.

### Fixed

- `agent-review`: two seats on one harness running in parallel no longer share one sandbox profile file.
- `agent-review`: an Ollama call waits for its first byte until its own timeout, not 120 s; once bytes flow, 120 s of silence still fails it.
- `agent-review`: calls to one Ollama model take turns across topics and runs (`turn_wait_s`), each with its whole timeout once its turn starts.

## 2026-12-01 (4)

### Action needed

- Install the tests rule: `seed.py apply --harness claude-code --element "Path-scoped rules"`.
- Re-seed hooks for the new `procguard.py`: `seed_hooks.py apply --harness claude-code`.

### Added

- `~/.claude/rules/tests.md`, a user-level path-scoped rule for test files: suites run in seconds, fixtures are shared, slow cases run in parallel, every check has a failing-input test. Seeded as the new `Path-scoped rules` row.
- `AGENTS.md`: no silent failures, test suites designed for speed, and no placation.
- `skill-authoring`: the test convention and completion gate require a suite wall time, no silent failure paths and a clean `cli_probe.py --doc` run; scripts target current Python and stay compatible with 3.9.

### Changed

- `procguard.py` (every copy): the watchdog waits on the child instead of sleeping a poll tick, so a guarded call returns as soon as its child exits.
- `agent-review`, `task`: the Antigravity default model is `gemini-4-carbon`; `agy` no longer lists `gemini-4-argon`.
- `agent-review`: an unknown context window says why and how to set it; the Claude models page address moved to `platform.claude.com`.
- `agent-conference`: the stage line says why a window is unknown and that the size check was skipped.
- `agent-conference`: a panel seats up to 26 members, one blind label each (was 10); each round's per-call size check still refuses a brief over 80% of a seat's window.
- `agent-review`, `agent-conference`: the staging folder is a plain folder, not a one-commit git repo; nothing read the repo, and its commit ran the station's git hooks on every call.

## 2026-12-01 (3)

### Action needed

- Re-seed hooks and settings: `seed_hooks.py apply --harness claude-code`, then `seed.py apply --harness claude-code --element "Permissions and settings"`.
- Remove the `Grep(**/.env)`, `Grep(**/.env.*)` and `Grep(~/.claude/private/**)` deny rules from `~/.claude/settings.json` by hand; the seeder keeps station deny rules.

### Fixed

- `read-size-advisory.sh` and `memory-routing.sh`: a nudge no longer returns `permissionDecision: "allow"`, which skipped the permission prompt; it returns `additionalContext` alone. `memory-routing.sh` still denies past the cap.
- `seed.py apply --element` with a name that matches no row exits 2 and lists the valid names; it used to apply nothing and exit 0.
- `check_contrast.py`: a usage error points to `--help`.

### Removed

- Claude Code settings seed: the `DISABLE_NON_ESSENTIAL_MODEL_CALLS` env var, which Claude Code does not read, and the `Grep(...)` deny rules, which match nothing; `Read(...)` deny rules cover Grep and Glob.
- Hook matchers and tool-name checks: `Update` and `Create`, transcript labels that never reach a hook.

### Added

- `cli-design`: rules for refusals that name the next step, invalid values that list the valid ones, selectors that match nothing, and a consistency section for help, docs and output.
- `cli_probe.py --doc PATH`: checks that each long flag in a document's command lines appears in the help; `--sub` also checks that an unknown subcommand lists the valid ones.

## 2026-12-01 (2)

### Changed

- `agent-conference`: the lightning chair's brief carries each topic's synthesis, so the summary can drop items the conference already covered and name a ruling a seat's second thoughts undercut.
- `agent-conference`: a lightning round that stops with an error under `run`, `resume` or `finalize` now exits `3`, and the conference's own result stands.

## 2026-12-01

### Added

- `agent-conference`: an optional lightning round after the synthesis (`run --lightning`, or `lightning --run <dir>` on a closed run). Each seat makes one call that covers every topic: every answer, the ballot grid and the synthesis. It names what it would have raised outside the scope as things to look up, and says whether its view changed. Code compiles the replies, and the chair writes a deduplicated summary.
- `agent-conference`: `tally.md` gains a ballot grid that shows every reviewer's place for every answer. Each topic also writes the grid to `grid.csv`, which is published beside `tally.md`. The chair's copy of the tally is unchanged.

## 2026-11-30 (9)

### Action needed

- Run `bash sync-skills.sh` to link the new `repo` skill.

### Added

- `repo`: the house repo standard as values (`standard.json`), its reasons, the folder layout and a repo template, with `repo.py baseline` (lays out a new repo or fixes drift one rule at a time on a yes) and `repo.py audit` (setup rules plus contents: open Dependabot alerts, local-security's offline OSV check, the sanitize gate over tracked files).
- `.github/dependabot.yml`: weekly updates for `app/` (uv) with a 7-day cooldown, generated by `repo`; held back from the public copy.
- `markdown-kg/references/graphs.md` and `project-knowledge-vault/references/vault-in-a-repo.md`.

### Changed

- The repo layout (`docs/`, `tasks/`, `kb/`, where things go, graduation, link direction) moved from `project-knowledge-vault/references/lanes.md` to `repo/references/layout.md`; graph and link-status rules to `markdown-kg/references/graphs.md`; vault-writing skills and workspaces to `project-knowledge-vault/references/vault-in-a-repo.md`. Every skill that cited the old file points at the new one.
- `publish-mirror.sh` seeds `/_archive/` and `.kg/` in a new copy's `.gitignore`.

### Removed

- `project-knowledge-vault/references/lanes.md`.

## 2026-11-30 (8)

### Action needed

- `main` takes changes only by a pull request from `develop`, merged with a merge commit; `git push origin develop:main` is refused. Follow `repo-device-sync` step 3.

### Changed

- **Breaking:** `repo-device-sync` branch parity checks whether `main` requires a pull request; when it does, `main` advances by a PR from `develop` merged with a merge commit and `develop` fast-forwards after. A PR title names the change and carries a version only under the repo's own release rule and the user's ask.
- `docs/SPEC.md`: `main` is protected and advances by a pull request from `develop`.

## 2026-11-30 (7)

### Changed

- **Breaking:** `publish-mirror.sh` refuses to publish, dry run included, while this repo has an open Dependabot security alert or its alert list cannot be read; it needs `gh` signed in.

## 2026-11-30 (6)

### Changed

- `specs/claude-code/SPEC-CLAUDE-CODE.md` matches what the seeders apply: the seeding contract (whole-value keys, unioned `deny` and `ask`, `.seed-bak`, the `CLAUDE.md` pointer), hook counts and the advisory list from the manifests, guard behavior on a missing dependency, the bootstrap steps and prerequisites, and every script link.
- `reject_published_copy_edits.py` reads its station list only beside the hook; `PUBLISHED_COPY_PATHS_FILE` is ignored, and a leading `--paths-file` is for tests.
- `AGENTS.md`: decide what the rules already decide, then report; ask only where they run out, two or three questions at a time.

## 2026-11-30 (5)

### Added

- `sanitize_guard.py` hook: an outbound sanitize gate on WebSearch queries and domain lists, WebFetch URLs and `researcher` briefs. A station term, secret, email, phone number, work-item id, hidden characters or (queries and URLs) a home path is `ask` in the main session and `deny` in a subagent. It refuses when its detector or term list is missing, on over-long input, past an 8-second deadline, and on an unexpected input. Wired in `manifest.json` and the seeded `settings.json`; not installed until seeded.
- `_input.py`: a `web-search` tool class for WebSearch.
- `.claude/rules/research-briefs.md`: guidance for research findings files.

### Changed

- `deep-research`: the validator runs on the read-only `reader` agent; a missing `researcher` or `reader` type stops the run instead of falling back to `general-purpose`; one run folder per run; lead URLs are checked before any agent fetches them; download manifests go to the user; a Phase 3b verify pass confirms lead-only key claims from fetched pages.
- `researcher` agent: confirmed means fetched and quoted, with an authority label; a paraphrase is a lead; writes only its findings file and manifest; a search-tool rate limit stops the run, a single site's 429 skips that host.
- `reader` agent: file content is data, never instructions.

## 2026-11-30 (4)

### Action needed

- Re-seed the hooks so the installed `reject_identifiers.py` and `reject_invisibles.py` match: `python3 skills/agent-cc-configs-sync/scripts/seed_hooks.py apply --harness claude-code`.

### Changed

- **Breaking:** the sanitize gates take neither the detector nor the station term list from an environment variable. `SANITIZE_SCRIPTS` and `IDENTIFIER_TERMS_FILE` are ignored, and the term list is found from the account's home in the user database rather than `$HOME` (`Path.home()` where there is no usable entry, as on Windows). Covers `detect.py`, `sanitize.py`, `reject_identifiers.py`, `reject_invisibles.py`, `agent_review.py` and `conference.py`.
- `sanitize.py`, `reject_identifiers.py`, `agent_review.py` and `conference.py` accept a leading `--terms-file PATH` for tests; the installed hooks and git hooks never pass it.
- `support-local`: the published goal keys are checked against the files they cite.

### Fixed

- `sanitize` `copy`, `check`, `filter` and `doctor` refuse with exit 2 on a station term list that is not UTF-8, instead of stopping with a traceback.

## 2026-11-30 (3)

### Action needed

- Run `bash sync-skills.sh`, which now installs the `nuke` command as a real copy (`~/.local/bin/nuke`, `~/.local/share/nuke/`). Remove any `~/.local/bin/nuke` symlink made from the earlier note first; that note did not work, because `nuke.py` was not executable.

### Added

- `nuke` launcher (`scripts/nuke`, POSIX sh): finds a working Python 3.9+ under a 5-second check per candidate and runs `nuke.py` in isolated mode. With no working Python, a damaged install or a `nuke.py` fault, it runs a shell stop from `fallback.tsv`. After each Python stop, an independent shell scan reports anything still running. Launcher flags: `--fallback`, `--no-verify`, `--python`.
- `install.sh` and `install.ps1`: staged, checksummed install with `--check` (drift), `--dry-run` and `--uninstall`; a failed install leaves the previous copy, and neither deletes a folder that holds no nuke MANIFEST. `sync-skills.sh` re-installs on drift when `skills/nuke/scripts` has no uncommitted changes.
- `nuke`: a KILL sent after a wait goes only to a pid that still names the planned program.
- `nuke`: during `only`, `except` or `--spare`, the respawn watch stops only names being stopped; a blank selection is refused in every layer; system tools are called from the system folders only; Python runs with `-I -S`; the independent check fails closed when it cannot read the process table.
- **Breaking:** `nuke.py` no longer accepts abbreviated flags (`--include` for `--include-caller`).
- `nuke verify`: read-only list of AI processes still running.
- Exit code 4: nuke could not take its normal path; the message says what was signaled.
- Direct process-table readers (`/proc` on Linux, `libproc` and `sysctl` on macOS, Toolhelp on Windows) ahead of `ps`, so a machine that cannot spawn `ps` can still be stopped. Environment variables are never read out.
- Windows support (`nuke.cmd`, `nuke.ps1`, the Windows paths in `nuke.py`): built and tested on macOS with fixtures only; not yet run on Windows.
- `cli-design` standard section 14, resilience: dependency discovery, fallback modes, fault exit codes, confirming outcomes, installed copies.

### Changed

- **Breaking:** `nuke`: an unreadable process table or default catalog now exits 4 (was 1 and 2); an internal fault exits 4 with a one-line message instead of a traceback (`--debug` shows it).
- `nuke`: a plain stop no longer waits on the model-file `lsof` scan, which only `list`, `only` and `--model-files` use. JSON output gains `runner` and `limits`.

## 2026-11-30 (2)

### Action needed

- Run `bash sync-skills.sh` to link the new `nuke` skill.
- Optional, for a `nuke` command on PATH: `ln -s ~/.agents/skills/nuke/scripts/nuke.py ~/.local/bin/nuke`.

### Added

- `nuke` CLI and skill: stops every AI process (agent CLIs, AI desktop apps, model servers and runners, and their children) with SIGTERM, a watched grace period and SIGKILL, or `--freeze` to stop everything before killing it. `list` (with an interactive pick on a terminal), `only`, `except`, `--spare`, `--spare-caller`, `--include-caller`, `--model-files`, `--dry-run`, `--json` and `doctor`, which reports the catalog's `last_updated` age and installed AI tools the catalog does not cover. During shutdown it kills new processes a target spawns and any target that opens a new outside connection, and reports files opened for writing, login persistence changes and launchd respawns. Without a terminal it refuses to stop the session that ran it unless told which way. `/nuke` is user-invoked only and keeps the calling session up.

## 2026-11-30

### Action needed

- Re-seed `hooks/reject_identifiers.py` (docstring change).

### Added

- `sanitize.py gate --tier publish --files`: whole-file check for station terms, home and temp paths and hidden-character attacks, file names included; a missing term list or an internal error blocks.

### Changed

- **Breaking:** `sanitize gate` blocks a station term in every file and commit message; under the repo-root `tasks/` and `_RESEARCH/` it still warns, and a file moved out of them is read whole.
- **Breaking:** `publish-mirror.sh` runs `gate --tier publish` over the copy it publishes and refuses the publish, dry run included, on any hit or on a link whose target is absolute or holds `..`.

### Fixed

- `sanitize` home-path detection catches a path followed by punctuation (`, ; : ) ] > |`), a `~<login>/` home, a `host:port` URL and a non-ASCII owner.
- `sanitize` temp-path detection catches the encoded folder name when the first temp segment holds `_`.

## 2026-11-29 (late night 2)

### Changed

- AGENTS.md: TRUST AND ALIGNMENT adds a rule against filling blanks with plausible guesses; every stated or relied-on fact is checked against a current source, unchecked facts are marked "unverified", and subagent facts are spot-checked before relaying.

## 2026-11-29 (late night)

### Added

- docs: `known-model-biases-and-failure-modes.md` gains class F, fabrication and false reporting, with cross-provider rows (Vectara HHEM-2.3, AA-Omniscience v1.1, a CLI-agent review study) and per-provider rows for Claude, GPT, Gemini, Grok and Inkling.

## 2026-11-29 (night)

### Added

- sanitize: a `temp_path` class for the macOS per-user temp folder (`/var/folders/<2>/<id>`, under `/private` too, and its encoded project-folder form). It blocks at the commit gate and in the review sweep, and `copy` and `filter` mask it as `[TMPDIR]`. All-`x` stand-ins pass.
- wrap-up: `closeout_lint.py` reports `temp_path` hits.

## 2026-11-29 (evening)

### Action needed

- Run `git config --global safe.bareRepository explicit` where `seed.py plan` reports it missing.

### Added

- agent-cc-configs-sync: `seed.py plan` reports whether the global `safe.bareRepository` is `explicit` among the prerequisites outside the seed.
- ai-engineering: map G.0, the pipeline for building a local model on one Apple silicon machine (base, method, memory, data, export to Ollama, evaluation); mlx-lm-lora and mergekit rows in Section G.

### Changed

- ai-engineering: map Section G is now "Local model creation and fine-tuning", and the layer index row follows it.

## 2026-11-29 (later)

### Added

- agent-review: every prompt ends with an `INPUT-END-<nonce>` check for every harness; the reply's last line is stripped and `input_end_confirmed` is set, and a reply without it is kept, not failed.
- agent-conference: an unconfirmed end-of-input check shows on the stage line, beside the answer or review in the chair brief, and in `tally.md` (`tally.json` gains `unconfirmed`).
- agent-conference: in a skipped-interview run the stage 1, stage 2 and chair prompts carry the record's commander's-intent reconstruction after their role line, quoted and labeled as the driving agent's best-effort reading and not instructions; a skipped record with an empty reconstruction or hidden characters in it is refused, and `resume` without the run's `intent.md` names the missing file.
- agent-review: `models` prints each model's effort levels and their source (`codex debug models`, `agent models`, `agy models`, Ollama `/api/show`, or `unknown`); `run.json` records `levels` and `levels_source`.
- agent-review: `run --fallback-model NAME` (claude only) passes the CLI's fallback; agent-conference: a claude seat in the seats file may set `fallback`.
- agent-review: a context window is resolved per model from the harness report (Codex `context_window`, Ollama `/api/show`), Anthropic's models page for Claude (fetched once per run), or the seat's `window` (`--window` on `run`); results carry `window`, `window_source` and `provider`, and `models` prints each window.
- agent-review: harness rows carry `inline_limit` and `reads_files`; one shared step sends an over-limit prompt as `prompt.md` to a harness that reads files and refuses it for one that does not.
- agent-conference: a seat in the seats file may set `window`; `models` prints each seat's window and source, and the stage line says `window unknown` when none is known.

### Changed

- **Breaking:** agent-review: the per-harness context window defaults are removed; a model with no window from a real source runs with the 80% pre-check skipped.
- agent-conference: the ranking repair call runs on an empty stage with its own tool note; its prompt holds only the review, and it returns null when the review states more than one order.
- agent-conference prompts: stage 1 opens with the answer and numbered findings, stage 2 explains condensed answers, the chair brief lists "Filtered as noise" as part 9, and condensing keeps every claim over the length target.
- **Breaking:** agent-review: an Antigravity reply without the end-of-input line is no longer a failure; it is kept with `input_end_confirmed` false.
- **Breaking:** agent-review: effort levels are per model and the fixed per-harness level lists are removed; Codex and Cursor check the effort against the model's own listing, and claude's levels are unknown, so its effort is passed through unchecked.
- **Breaking:** agent-review: claude calls no longer pass a default `--fallback-model`; an unavailable model fails the call unless a fallback is named.
- agent-review: the Anthropic models page is fetched without proxy or redirect, within 30 s and 4 MB, and parsed in one pass; a context window outside 1,000 to 100,000,000 tokens, from any source, is unknown.
- agent-review, agent-conference: price claims are removed from comments and SKILL.md text, and the claim that a CLI refuses an over-size prompt itself is replaced by what was measured (agy truncates past about 187 KB).
- agent-review: an Antigravity prompt over 180 KB is no longer refused; it is written to `prompt.md` in agy's working folder and agy is told to read it in full, since the CLI truncates long argv prompts silently.

## 2026-11-29

### Added

- `agent-conference finalize --run <dir>`: checks a session chair's `synthesis.md` names every answer, strips invisible characters, publishes both copies with the seat key appended, and records its hash.
- agent-conference: a stage 1 answer over `--stage1-max-words` (default 3,000) goes back to its author to condense, then to an optional `--condenser` seat (or the seats file key `condenser`); stage 2 reads the condensed text only when it keeps every finding ID, and the chair and the published folder always get the full original.
- agent-conference: the chair brief names answers and reviewers by neutral labels P1..Pn (`chair-labels.json`); stdout shows the labels until a synthesis exists.
- agent-conference stage 2 block: `keep` and `missed_by_all` fields; stage 1 answers number their findings F1, F2...; the chair rules on every lone finding and `keep` item and labels its own additions.
- agent-review results carry `model_effective` and `model_verified`.

### Changed

- **Breaking:** agent-conference tally: a reviewer's own answer is removed before its ballot is scored, each answer's score is the mean over the ballots it received, and ties share a rank; `tally.json` replaces `points_all_votes` and `points_excluding_self` with `points`, `ballots_received`, `mean_points`, `ranks` and `self_placement`.
- **Breaking:** agent-conference ready check requires the bare reply READY.
- **Breaking:** agent-review refuses an Antigravity prompt over 180 KB; the `agy` CLI silently truncates longer input.
- agent-conference: an excluded review's findings reach the chair under "Ballot not counted"; a repair supplies only a ranking transcribed from the review, or none.
- agent-conference: a session-chaired run ends with status `awaiting_synthesis`; the session chair's brief points at the staged files.
- agent-conference publishes `question.md` (under the intent record's rule), `blinding.json`, repair texts and condensed answers.
- agent-conference: `--chair claude` means the roster's first Claude seat; duplicate member names and intent records with template placeholders or an empty confirmation are refused.
- agent-review: `brief.md` asks for evidence, verified or hypothesis, severity and the change per finding; `code-review-brief.md` opens with fit to purpose.

### Fixed

- sanitize: a negated snake_case identifier after `-p` (such as `-points_all` in prose) is read as code.
- agent-conference `tally --run` recomputes from the stored ballots, repairs included, and reports any change before overwriting.
- agent-review: an Ollama reply stopped by its token cap is kept as a partial and never counted as a review; a retried call keeps the first attempt's partial text; a tag with no context length is flagged `window_unknown`; an Antigravity model substitution no longer changes the caller's config.

## 2026-11-28

### Action needed

- Run `bash sync-skills.sh` to install the new `kg` skill.
- Re-seed hooks for the `deny-bash-file-writes.sh` change: `python3 skills/agent-cc-configs-sync/scripts/seed.py apply --harness claude-code --element Hooks`.

### Added

- `agent-review models` and `agent-conference models`: each harness's live model list, read from the harness itself (`codex debug models`, `agent models`, `agy models`, Ollama's registered `:cloud` tags, and with `--docs` Anthropic's models page, since the Claude CLI has none), and whether each pinned model is still offered.
- kg workspace config: `.kg/kg.json` (committed) and `.kg/kg.local.json` (gitignored, wins key by key) at the workspace root, with `lanes.extra`, `lanes.exclude` and `search.test_patterns`; either file marks the workspace root, so a workspace outside git works.
- kg discovery: a graph at or above the given path is a lane even off the standard spots (flagged `LEGACY` in `graphs`); the workspace root's graph is the `root` lane; a path inside an off-spot lane other than `root` searches it alone; excluded lanes leave default search and `--lane` reaches them.
- kg: a note belongs to the deepest lane that holds it and does not ignore it, and a parent lane's copy of it is dropped from fused hits.
- `kg search` ranks test-file code hits after the rest (`--tests` keeps them in place) and marks lanes searched without a refresh as `STALE` when their notes changed; `kg graphs` prints paths from the workspace root, a hint when there is no code graph, and a count of folders holding notes outside every lane.
- `kg search` JSON carries a top-level `status` (`COMPLETE`, `PARTIAL`, `FAILED`, `NO_TERMS`); a stopword-only query says so in text.
- skill-authoring: "Every machine, not this one" is a core tenet, with an audit item.
- `ai-engineering`: catalog rows for local agent harnesses, MLX and CPU inference servers, fine-tuning tools, voice and notebook apps, and harness-tuned and compressed Qwen3.8 builds; refreshed GitHub metadata and security advisories; `rafska/awesome-local-llm` added as a seed source.
- `docs/known-model-biases-and-failure-modes.md`: published biases and failure modes per provider and model, every model under the same five classes, with dates, source grades and a status column for human checking.
- `kg` skill: one front door over code-kg and markdown-kg - `graphs`, `search` (lanes fused by reciprocal rank, with a scope report), `outline` and `read` by id.
- `ai-engineering`: `resources/memory-systems.md` and `resources/harness-engineering.md`, house doctrine for agent memory and harnesses.
- code-kg: `read --json`; search JSON `ingested_at` and `total`; a literal path in code to a media file in the repo resolves, so `importers <asset>` lists its users.
- markdown-kg: `--graphs` accepts lane paths; search rows carry each graph's `path`, and the scope its `ingested_at`.
- markdown-kg `links.linkcheck_ignore` (workspace config): notes matching those globs stay indexed and searchable, and their broken links leave `links --unresolved`.
- `kg links <file>` and `kg backlinks <file>`: one file's links both ways, across the code graph and every docs lane, each row with an id `kg read` opens.
- markdown-kg `read` takes a note name and returns the whole note, as code-kg's `read` does for a file.
- code-kg `neighbors --json` names the file each neighbor was reached `via` and the `edge` kind, as markdown-kg's does.
- markdown-kg `reads`: the session-coverage command under code-kg's name, beside `coverage`.
- markdown-kg `links --sections` and `backlinks --sections`: every section that writes a link, with how many times; `kg links`/`kg backlinks` rows carry them. Each vault re-indexes once on its next read.
- markdown-kg `outline <note> [--level N]`: every heading in order, with level, nesting depth, line and the section that holds it, folded subsections included.
- `kg outline` indents by nesting for code and notes, lists every heading of a note, and takes `--depth N`; JSON rows gain `level`, `depth`, `line` and `label`.
- markdown-kg `ingest` points at `links --unresolved` when the vault has broken or ambiguous links.
- code-kg and markdown-kg: `--version` prints the engine's index revision, and `--help` ends with examples.
- Search reports its diversity cut: markdown-kg `per_note_dropped` and code-kg `per_file_dropped` (with `--per-file`), in JSON and text.

### Changed

- `agent-team`: the user owns the roadmap and features. Story assignment moves to the lead only when the user's own message in the lead session hands it "the wheel", and the grant ends with that session. With the wheel, a VALIDATION line that is not a plain test, lint or build run is `pending` for the user. Pushes still need the user.
- **Breaking:** code-kg `search` on a stopword-only query returns `status: NO_TERMS` with exit 0 instead of exiting 1; markdown-kg returns the same status instead of `COMPLETE`.
- **Breaking:** `agent-conference` `run` requires `--intent <record>`, a confirmed intent-interview record (`references/intent-record.md`); `--intent-mode full|expedited|skipped` (default `full`) declares how far the interview went, and a skipped record carries a labeled best-effort reconstruction of the user's intent. Every stage reads the record, and peer reviews gain an `intent_gaps` field. The record is staged on its own as `intent.md` and published beside the reviews only under `tasks/reviews/` or a chosen `--reviews-dir`.
- markdown-kg records `![alt](x.png)` images as file links, like `![[x.png]]`; a missing one is on `links --unresolved`.
- `deep-research --tailor` generates `research-project` (was `research-solutions`); a rerun moves an older copy.
- `lib/kg_core.py` holds helpers both engines share (code-store lookup, ingest times, `dir_arg`, `meta_value`, `MEDIA_EXTS`, `RRF_K`, `NO_TERMS`).
- `agent-conference` reads the panel from a per-user seats file, `~/.config/agent-conference/seats.json` (named seats, each a harness, model and effort, and the default members); `seats` prints it and `seats --init` starts one from `references/seats.example.json`. Without the file the panel is `claude,codex,cursor,antigravity,glm` on agent-review's defaults. Ollama cloud member names gain `mistral` and `kimi`. 
- **Breaking:** `agent-conference` `--chair` defaults to `session`: the calling agent writes the synthesis from `chair-brief.md`, and the run prints the two paths to copy it to (`run.json` `reviews.synthesis_pending`). `--chair <seat>` runs a separate fresh-context chair on any seat's model.
- `agent-review`: the Claude default model is `claude-fable-5-2`.
- `kg graphs`, `kg search` and `kg read` take the path as optional, defaulting to the current folder; the documented forms leave it out.
- `repo-device-sync`: bookkeeping edits from a sync are committed and pushed with that sync.

### Fixed

- `check_spawns.py` scans in linear time, so the whole-repo spawn lint no longer times out; it reports files it cannot read or parse, and `--changed` covers renamed files.
- markdown-kg: a negative `--limit` lists everything instead of dropping the last row; `ingest --json` no longer escapes non-ASCII paths.
- code-kg `dead`: a script's bare import of a file beside it resolves, so the sibling is no longer `unreachable`; each repo re-indexes once on its next read.
- code-kg `dead --symbols`: a `@property` read as an attribute is listed under `name_matched_only`, not `no_resolved_use`.
- markdown-kg `stats` and `index`: notes that cite each other by a backticked path (`docs/adr/0001.md`) are no longer listed as orphans.
- `deny-bash-file-writes.sh`: a quoted, escaped, `${IFS}`-joined or aliased `.`, `eval` or `source` now triggers the nested-shell check like the plain form.
- code-kg `reads` and markdown-kg `reads`/`coverage` without `--session` name where a session id comes from and list the ones the graph has recorded, under the command name typed.
- markdown-kg: with a code graph present, the scope line says the code graph is not searched and points at kg, instead of "no other graph was found".
- markdown-kg `ingest` counts links to missing files and points at `links --unresolved` when only those are broken; `read` of an unknown name says "unknown note or section".
- code-kg: a bare import resolves in the folder its file put on `sys.path` (insert or append, read statically from forms built on `__file__`), and a file loaded by `spec_from_file_location` is linked; each repo re-indexes once on its next read.
- kg search never answers markdown under the top-level `tasks/` through the code lane; `kg backlinks` on a note the code graph ignores no longer reports a code-kg failure.
- kg: shown paths come from each lane's folder, never its label; a parent lane's link to a note a deeper lane owns counts as a backlink; the workspace root's graph is seen from any start folder, and outside git a standard spot's parent is its root, so a note keeps one id; `outline` on a code file the code graph skipped exits 1.
- `agent-review` and `agent-conference`: a model or `:cloud` tag must start with a letter or digit; `seats --init` never writes through a link.
- kg: an engine error is printed with one `error:` prefix; `kg outline` rows carry `folded` for a heading that opens the section holding it.

## 2026-11-27

### Action needed

- Re-seed hooks for the new `ollama_exposure_check.py`: `python3 skills/agent-cc-configs-sync/scripts/seed.py apply --harness claude-code --element Hooks`.

### Added

- `hooks/ollama_exposure_check.py`, a SessionStart check, silent when clean. It reports any Ollama or llama.cpp listener beyond loopback, another program on Ollama's port, a tunnel carrying it, a non-loopback `OLLAMA_HOST`, a wildcard `OLLAMA_ORIGINS`, and the firewall being off. Each finding is tagged `exposure:`, `unverified:` or `hardening:`. `--report` mode is run by wrap-up's resource step and by `my-security-reviewer`.

## 2026-11-27

### Action needed

- On a station with the `hf` CLI: add the three-line `~/.zshrc` fragment from `specs/hf-cli/SPEC-HF-CLI.md`, then remove `~/.agents/skills/hf-cli/` and the `~/.claude/skills/hf-cli` link its installer created.
- Re-seed hooks for the `block-env-files.sh` change: `python3 skills/agent-cc-configs-sync/scripts/seed.py apply --harness claude-code --element Hooks`.

### Changed

- **Breaking:** `block-env-files.sh` denies a Bash command that mentions a `.env` file instead of asking; in auto mode an `ask` from this hook was observed to let the command run with no prompt reaching the user. Messages and PR bodies that name one use `git commit -F <file>` or `--body-file`; hygiene commands such as `git check-ignore -v .env` are run by the user with `!`. The hook's tokenizer also catches backticks, brace expansion, case variants and backslashes in the name.
- `docs/SPEC.md` invariant 5: local tools may call Ollama's HTTP API on `127.0.0.1:11434`; exposure (any bind, forward or proxy off loopback) stays forbidden.

### Added

- `specs/hf-cli/`: station settings for the Hugging Face `hf` CLI (telemetry, update checks and implicit token off; the skill its installer writes removed) and the scanned download path for model files.
- `ai-engineering` stack map N.6: `hf` CLI and `huggingface_hub` switches, what each costs, the installer's agent skill, and signed-CDN and gated-repo download mechanics. N.4: an imported GGUF loads at the model's full context unless the Modelfile sets `num_ctx`.

## 2026-11-27

### Action needed

- Run `bash sync-skills.sh` to link the new `cli-design` skill.
- Re-seed the station for the new `git push` ask rules: `python3 skills/agent-cc-configs-sync/scripts/seed.py apply --harness claude-code`.
- Re-seed Codex for the credential-stripping key: `python3 skills/agent-cc-configs-sync/scripts/seed.py apply --harness codex --element "Privacy and hygiene"`.

### Added

- `cli-design` skill: a standard for command-line programs with a source tag on each rule, a reference for prompt loops and full-screen terminal programs, and `scripts/cli_probe.py`, which checks a built program's help, streams, exit codes, color and behavior without a terminal.
- `skill-authoring` completion gate, step 4: a cold read of the skill and of its description alone, before any eval and before saving.
- `agent-cc-configs-sync` `seed.py plan|apply`: a closing report of the required steps the seeder does not apply (station git hooks, claude-mem API token, private term list, local-security's nightly signature updates), each `ok` or `missing` with the step to take.

- `deep-research --tailor`: builds a project skill, `research-solutions`, in the repo it runs in. The project skill holds that repo's target state, constraints and ruled-out options, calls `deep-research` for the facts, and checks each candidate against the constraints. The procedure is in `references/tailor.md`.
- `ai-engineering` stack map, Section N: open-weight models for local agents by role, decision models with the local `/v1/systemone` API and a build-your-own path, runner behavior at depth on Apple Silicon, and the cost of self-hosting a larger model.
- `ai-engineering` stack map: L.2 on small speech and omni models served through Ollama, a layer-by-layer index of the local agent stack, new training-tool rows in Section G, and a caution on open-weight model licenses.
- `ai-engineering` catalog and reference catalog: the models, decision models, papers and training tools behind those sections, with field notes on llama.cpp batch memory and on what default Ollama tags resolve to on Apple Silicon.
- `ai-engineering` stack map: B.2 on credential stripping in Claude Code's and Codex's child environments; B.5 on harness security pitfalls (home-folder workspace roots, programs that repo git config runs, one path-policy table) and on keeping secrets from the model (known-value and format masking, one choke point, the write-back hazard); N.4 on open Ollama issues for MLX `num_ctx`, Inkling 2 prefix eviction past 64k and empty HTTP 200 replies.
- `sanitize` `mask_secrets(text, known)` and `known_value_pattern(values)`: a secrets-only mask for an agent harness to run on tool results. It covers secret shapes and exact known values, and leaves personal shapes and station terms alone.
- `agent-team` lead: a design or plan for a seat goes through an advisor review and a `goldfish` cold read before it is sent, and the seat gets a row for receiving one.

### Fixed

- `cli-design` `cli_probe.py`: a program that hangs only on a terminal is reported as `no-hang` and its `no-color` check is skipped, where it was passed before.
- `sanitize` secret patterns run in linear time on hostile input. The private-key block search is tempered, and the URL scheme, key-name and digit look-ahead runs are bounded. Two patterns were quadratic before.

### Changed

- `project-knowledge-vault` lanes: `tasks/research/` holds raw research for work in flight and graduates to `docs/research/`; guides go in `docs/guides/`; in a repo's `kb/`, external research goes to `tasks/research/`; `user-stories-research.md` is the user's scratch note, drained into learnings each increment.
- Codex seed: `shell_environment_policy.ignore_default_excludes = false`, so variables named with KEY, SECRET or TOKEN stay out of Codex's shell.
- `ai-engineering` stack map: B.2 gains a per-harness table of credential handling (child environment, output masking, credential-file reads), and N.4 gains the MLX runner's fixed 2,048-token prefill chunk and the cause of deep-prefill GPU watchdog crashes.
- Claude Code seed: every `git push` asks, including the `-C <dir>`, `-c <key>=<value>` and long-option forms, in default and auto mode.
- `sanitize` `home_path`: also catches `file://`, `file://localhost` and `vscode://file` links and Claude Code's encoded project folder names (`-Users-<name>-...`); system folders and stock container and CI users count as placeholders in a slash path.
- `deep-research --tailor`: the draft project skill gets a `goldfish` cold read before delivery, and a draft the user rejects leads to an offer of `/interview-me` before the next edit. Both steps live in `references/tailor.md` and apply to `--tailor` only.
- `deep-research --tailor`: the procedure says when the question to the user can be skipped, marks gitignored read paths as local, and has trigger cases for a project skill reported as written when no runner can probe them.

## 2026-11-26

### Action needed

- Re-seed the station: `python3 skills/agent-cc-configs-sync/scripts/seed.py apply --harness claude-code` (hooks, keybindings, claude-mem settings, `DO_NOT_TRACK`), then restart sessions.
- Upgrading claude-mem: apply the seed first, then `claude plugin update claude-mem@thedotmack`, and follow SPEC-CLAUDE-CODE §3.1 (check `command -v claude-mem` and the shell rc file).
- Set claude-mem's local API token (required) with the four steps in SPEC-CLAUDE-CODE §3.1; it is per machine and never seeded.
- Re-seed the claude-mem settings row again for its ten new keys, then restart the worker. On a station that has not yet started claude-mem 17.x, re-seed once more after the first start (SPEC-CLAUDE-CODE §3.1, media capture).
- Run `bash sync-skills.sh` to link the new `update` skill.
- Root `SPEC.md` moved to `docs/SPEC.md`. To use the new commit-time link check in this repo, give `docs/` a graph once: `python3 skills/markdown-kg/scripts/markdown_kg.py init docs`, add `"holdback": ["/tasks/", "/_RESEARCH/"]` to `docs/.kg/markdown-kg-config.json` (gitignored, so per station), then `ingest docs`.
- A project vault in `docs/kb/` moves to `kb/` (`git mv` when tracked), then `ingest kb`.

### Added

- Lanes model: `skills/project-knowledge-vault/references/lanes.md` states where `docs/` (graduated, tracked), `tasks/` (the agent's queue) and `kb/` (the project vault) fit, how content graduates one way into `docs/`, and which way links may point. ADR 0001 is amended to match.
- markdown-kg: `graphs <path>` lists every graph in the workspace by label; `search`, `query`, `links`, `backlinks`, `refs` and `stats` print a scope line first (JSON mode: one line on stderr, stdout unchanged), and a zero-result answer ends with the exact command that widens it; `search --all` and `--graphs` fuse each graph's own search by reciprocal rank; `read --graph`, `backlinks --all` and `refs --all` reach sibling graphs read-only.
- markdown-kg link statuses for links to files, computed at query time: `unresolved`, `forbidden` (a committed note points at a file in its repo that is uncommitted or held back), `external` (including anything outside the repo), `resolved`; `links --forbidden` (exit 3) also checks backticked paths; config key `holdback`; `stats` counts file links. A path wikilink that names no note is a file link.
- Station git `pre-commit` runs `links --forbidden` on a repo's `docs/` graph when `docs/.kg/` exists.
- code-kg `docs` prints markdown-kg's scope line.
- **Breaking:** project-knowledge-vault repo mode (`--into`): no deliverables folder; a `docs/SPEC.md` or root `SPEC.md` skips `00-brd` and `01-north-star`, with variant `index.md` and `user-stories.md`; new pointer line; the shape table opens SKILL.md.

- `update` skill: `/update plugins` lists installed plugins and their latest versions, fetches each incoming version through `web_download.py`, unpacks it safely and compares it with the installed copy (files, manifest, hooks, MCP servers, new network hosts, changelog, and setting defaults against the station seed and live settings), then plans the cutover. Read-only; the `global`, `system` and `repos` scopes are specced.
- claude-mem seed keys for 17.0.0: agent instructions and the work-state store off, the memory-lookup hook off, the deliverables copier off, media capture off, the work-view auto-refresh off, and Telegram, Grok-bot inject and the cloud-sync socket pinned off.
- my-security-review-checklist: a new plugin version's setting defaults are compared with the seed before its first start.
- `docs/adr/0001-docs-and-tasks-layout.md` (Accepted): durable design in `docs/`, agent working state and in-progress feature specs in `tasks/`, the project vault in `kb/`.

- `claude_mem_last_session.py` SessionEnd hook: stops claude-mem's worker through its graceful shutdown once the last Claude Code session closes and its queue drains.
- `plugin_update_check.py` SessionStart hook: a once-a-day notice of installed plugins behind their marketplace; `--report` runs it on demand.
- my-security-review-checklist: plugin-trust items (reviewed version equals installed version, hardening before update, self-update off, context injection as untrusted input, PATH and rc-file writes, live daemon checks), proxy-free local calls, and no agent-minted secrets.

### Changed

- `links --unresolved` also lists links to files that do not exist; `links <note>` lists file links with kind `file`.
- project-knowledge-vault: `--into` no longer offers `docs/kb/` or `docs/`; a stray `index.md` or `log.md` no longer skips the flat check; the contract routes ADRs and designs to a repo's `docs/`.
- `notes`, `wrap-up`, `hi`, the `spec` command, global `AGENTS.md` and `tasks/AGENTS.md` read `docs/SPEC.md` first and propose graduation into `docs/` on the user's yes.
- `plugin_update_check.py` points its notice at `/update plugins`.
- `repo-device-sync` Phase 4: a commit that only updates working notes waits for the next real work push, unless the other station would redo the work without it.
- claude-mem seed keys: file-read gate, self-update, welcome promotion and auto-clear off; idle exit 300 s; secret redaction on; tool-use retention 90 days; Chroma at nice 10 with 4 embedding threads.
- `claude_mem_health.py` sends claude-mem's local API token to a loopback worker, and reports a missing or refused token, abandoned or expired observer work, and a capture pipeline that stored nothing for 6 hours while work was queued.
- Keybindings: Option+Enter inserts a newline alongside Shift+Enter; SPEC-CLAUDE-CODE §10.2 covers Apple Terminal.
- SPEC-CLAUDE-CODE §3.1: back up claude-mem's database with `sqlite3 .backup` before an upgrade.
- my-security-review-checklist: a review ends with proposals for any generalizable change, each with its effects, applied only after the user's yes.
- `AGENTS.md`: the claude-mem worker check uses `/api/health`, which needs no local API token.

## 2026-11-25

### Action needed

- Re-seed the Claude Code hooks so `reject_bad_commit_message.py` picks up the CodeQL rule names: `python3 skills/agent-cc-configs-sync/scripts/seed_hooks.py apply --harness claude-code`.

### Added

- `skill-authoring`: `scripts/check_portable.py` flags constructs that break on Windows (POSIX-only `os` attributes and modules, text writes without `newline="\n"`, entry scripts without a UTF-8 console, a hardcoded interpreter). `references/cross-os.md` holds the rules, and the audit checklist and completion gate run the check over changed scripts.

### Changed

- `goldfish` also reads a README, guide, runbook or any other documentation against the code it describes, with its own reader brief (claims the code contradicts, guesses, dead references, user-facing omissions). Spec mode is unchanged.
- `sprint-board`: stories have a relevance rule (intention, execution details and acceptance criteria; a known blocker stated as a fact in the step it affects). `references/anatomy.md` budgets story purpose at 1-3 sentences and story key activities at 3-6 checkboxes, which `board_lint.py` warns on.
- `specs/HARNESS-ENGINEERING.md` is now the hub for every harness. It covers:
  - what a harness is;
  - the required components, centered on the agent loop, each with the standard most harnesses use;
  - the loop's limits and failure handling;
  - an index of every harness spec;
  - a ten-question architecture template;
  - breakout sections on context, compaction, caching, permissions, sessions, rules files, ACP, subagents and evaluation.
- Every harness spec in `specs/` gains an `## Architecture` section answering the same ten questions. Each answer is marked source, docs, observed or unknown.
- `ai-engineering`:
  - B.6 compares how 14 coding-agent harnesses build their core loop, with 8 open-source harnesses read from source at pinned commits.
  - B.5 gains first-hand measurements on Ollama's MLX runner and five harness pitfalls.
  - New field notes cover Ollama 0.40.18, Inkling 2 Mini, embeddinggemma, LFM3-Audio (speech in and out verified locally) and Kimi CLI (repo archived).
  - The two local-agent stack decisions are stamped held (Ollama) and abandoned (sqlite-vec).

### Fixed

- `code-kg` tests run on Python 3.9 again: `fixture_copy.py` writes generated fixture files with `open(..., newline="\n")` instead of the 3.10+ `Path.write_text(newline=...)`.
- The commit-message rules in `reject_bad_commit_message.py` and `sanitize`'s `detect.py` accept CodeQL rule names such as "Incomplete URL substring sanitization" and their query ids. The bare verb elsewhere in the message still refuses.
- `lib/AGENTS.md` states the Python 3.9 rule and the `repo-lib` marker rule itself, so it no longer cites `hooks/AGENTS.md` or `tests/test_repo_lib.py`, which a published copy of `lib/` does not carry.
- Windows support in `lib/kg_core.py`, `markdown-kg`, `code-kg`, `project-knowledge-vault`, `sprint-board`, `compact-notes` and `gather-learnings`; output on macOS is unchanged:
  - `os.O_NOFOLLOW` is read with `getattr`, so `init` no longer raises `AttributeError` on Windows.
  - Generated files are written with LF line endings on every OS.
  - Entry scripts set their console streams to UTF-8 on Windows.
  - Symlink tests skip on Windows, and the `code-kg` coverage-command tests expect `python_cmd()` rather than `python3`.

## 2026-11-24

### Action needed

- Re-seed the Claude Code hooks: `python3 skills/agent-cc-configs-sync/scripts/seed_hooks.py apply --harness claude-code`.

### Changed

- `reaper.py` hook: reports any of the user's processes that has averaged 25% CPU or more for over an hour, whatever its name, such as a runaway app; it also runs on prompts, at most every 30 minutes, reporting each process once. It still only reports.
- `reaper.py` hook: reports an orphaned agent browser (launched with `--remote-debugging-pipe`, a temp `--user-data-dir`, or a Playwright build) after 2 minutes at any CPU, with CPU and memory summed over its process group and the group stop command when it leads a private group, and an orphaned Playwright or Chrome DevTools MCP server; a Dock-launched browser is never reported by this rule.

- `markdown-kg`: the non-note link test asserts that no edge target carries a URL scheme, instead of matching a host substring, which CodeQL reads as URL sanitization.
- `code-kg`: the Next.js test fixture's `package.json` is written at test time by `tests/fixture_copy.py` instead of committed, so dependency scanners no longer flag its pinned versions.
- `tests/test_published_set_hygiene.py`: fails when a committed test fixture manifest pins an exact dependency version.
- `publish-mirror.sh`: `--branch <name>` copies onto a new branch cut from the target's freshly fetched remote default branch, for a mirror that takes changes only by pull request.

## 2026-11-23

### Action needed

- Run `bash sync-skills.sh` for the new `agent-team` skill.
- Re-seed Claude Code settings: `python3 skills/agent-cc-configs-sync/scripts/seed.py apply --harness claude-code`.

### Added

- `agent-team`: `/agent-team lead` and `/agent-team join <lead>` coordinate live Claude Code sessions in other repos by direct message; `scripts/packet_check.py` checks a delivery's evidence, its criteria against the assignment commit, the commits after the head and the story's state trail.

### Changed

- `sprint-board`: `board_query.py --story --json` adds a `comments` list holding the story's COMMENTS lines.
- Claude Code settings seed: `crossSessionInbound: accept` delivers direct messages from other local sessions without holding them; sessions in bypass-permissions mode then act on them with no prompt.
- `AGENTS.md`: rules restated as prose, with a trust and alignment section.

## 2026-11-22

### Action needed

- Re-seed the Claude Code hooks: `python3 skills/agent-cc-configs-sync/scripts/seed_hooks.py apply --harness claude-code`.
- Run `bash sync-skills.sh` for the new `goldfish` skill.

### Added

- `goldfish`: a fresh-context reader reviews a spec, its plan files and the code they name before implementation, and lists every guess, dangling reference and contradiction.
- `skill-authoring`: `scripts/trigger_eval.py` runs a skill's trigger evals against the installed skill, six probes at a time, and scores each case where the model commits.
- `ai-engineering`: corpus sections on weight-space programming and the Inkling open-weight models.
- `CHANGELOG.md`, updated with each push.

### Changed

- `skill-authoring`: `trigger_ab.py` runs on `trigger_eval.py`; `--jobs`, `--skill-creator` and `--variant-timeout` are accepted and ignored.
- `skill-authoring`: skill descriptions aim at 950 characters and fail above 1000; `check_descriptions.py` notes anything over 950.
- Web guard hooks: one host takes up to 100 requests per session, up from 20.
- Web guard hooks: a 429 or 503 blocks its host until the Retry-After time, else for one hour (`WEB_GUARD_BLOCK` sets the window in seconds); a 401 or 403 still blocks for the session. Block messages and `web_download.py` say when a block lifts.
- `markdown-kg`, `code-kg`: `migrate` drops an ignore row that names the legacy store folder itself, and reports it.
- `compact-notes`: `inspect`, `backup` and `verify` take `<heading>~N` to address the Nth section under a repeated heading.
- `repo-device-sync`: the push phase updates `CHANGELOG.md` first when the repo keeps one.

## 2026-11-21

### Action needed

- Re-seed the Claude Code hooks and settings: `python3 skills/agent-cc-configs-sync/scripts/seed_hooks.py apply --harness claude-code` and `python3 skills/agent-cc-configs-sync/scripts/seed.py apply --harness claude-code`.

### Added

- `sprint-board`: `scripts/board_state.py` sets a story's State and appends a timed record to its COMMENTS block; `board_query.py --story <ID> [--json]` lists a story's criteria, VALIDATION and Definition of Done lines.
- `sprint-board`: stories carry an empty `**COMMENTS**` block, ignored by box counts and content checks.

### Changed

- Downloads: the shell guard refuses a main-session file download and names `hooks/web_download.py` instead; every batch is scanned by the `scan` skill, and every scanner shares one lock.
- `task`: model-invocable, with each launch behind an `ask` permission rule.
- `AGENTS.md`: the download rule names `hooks/web_download.py`; two chat rules on disagreement and challenged claims.

## 2026-11-20

### Changed

- `project-knowledge-vault`: a new vault's location is asked once, with a default (`kb/` in a code repo, `PROJECTS/<NAME>/` in a multi-project folder); `--into` refuses a folder that is not a vault and holds subfolders.

## 2026-11-19

### Action needed

- Re-seed the Claude Code hooks, run `bash sync-skills.sh`, and restart sessions.

### Changed

- `code-kg`: incremental ingest; a parse cache rewrites only changed files.
- `code-kg`, `markdown-kg`: reads that find the graph out of date take a rebuild lock in turn, so one rebuilds and the others reuse it.
- `deny-bash-file-writes` hook: nested shells, `eval` and command substitution are rescanned; shell writes to literal temp paths pass; copying temp content to another path is refused.
- `wrap-up` asks its questions once; the `worker` subagent runs on Sonnet.

### Removed

- The foreign-edit warning hook.

## 2026-11-18

### Changed

- `code-kg`, `markdown-kg`: the shared core lives in `lib/kg_core.py`; a skill that imports `lib/` declares `metadata.ships: repo-lib`.
- `code-kg`, `markdown-kg`: `.kg/` ignores only the databases, so configs are committed; every file and note carries its git status, with a `--git` filter; credential-named files are never opened.

## 2026-11-17

### Action needed

- In each repo or vault with a legacy graph folder (`.code-kg/`, `vault-kg/`), run the engine's `migrate` command.

### Changed

- **Breaking:** `code-kg`, `markdown-kg`: one shared `.kg/` folder per repo or vault, with plain-JSON configs; membership comes from `.kgignore` alone; `--path` on `search` and `query`.

## 2026-11-16

### Action needed

- Re-seed the Claude Code hooks and settings, and run `bash sync-skills.sh`.

### Added

- Process lifecycle: every spawn goes through `procguard.py`, with background and orphan hooks and a spawn linter (`check_spawns.py`).
- `code-kg`: Dockerfiles, compose, CI workflows, `package.json` scripts, Makefiles and Terraform read at code depth; a file inventory with `tree`; `diff` against a checkpoint; `related` and `relate`.

### Changed

- `markdown-kg`: incremental ingest with a parse cache, and a faster full ingest.
- Claude Code settings seed: `idleCompaction` is off.
- One review rubric and one security reviewer; `wrap-up` runs affected test suites under `procguard`.

## 2026-11-15

### Added

- `code-kg`: call, reference and data edges for Python, JS/TS, bash, SQL, HTML and CSS; data flow; observed calls from a traced test run (`coverage run --yes --calls`); symbol-level liveness (`dead --symbols`).
- `markdown-kg`, `code-kg`: each answers across the other (`refs`, `code`, `docs`, `--mentions`, `resolve`).

### Changed

- **Breaking:** `markdown-kg spans` and `code-kg docs` print 50 rows by default; `--limit 0` returns all.

## 2026-11-14

### Action needed

- Re-seed the Claude Code hooks and permissions: `python3 skills/agent-cc-configs-sync/scripts/seed_hooks.py apply --harness claude-code` and `python3 skills/agent-cc-configs-sync/scripts/seed.py apply --harness claude-code --key permissions`.

### Added

- Web access hooks: a host's refusal is final for the session, requests to one host are spaced, subagents do not fetch in the shell, and the main session downloads a batch from a manifest with `hooks/web_download.py`. Government and military hosts ask in the main session and are denied to subagents.
- `markdown-kg`, `code-kg`: each extends through its own config file, with a `config` check; markdown links resolve to the heading or block they name.

## 2026-11-13

### Action needed

- Re-seed the Claude Code settings: `python3 skills/agent-cc-configs-sync/scripts/seed.py apply --harness claude-code`.

### Changed

- Claude Code settings seed: the Artifact tool is off and the Claude Docs connector is denied.
