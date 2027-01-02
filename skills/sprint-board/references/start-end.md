# Start and End: working a board's stories

Start and End are the working ends of a board, the part the planning modes leave out: picking up stories and finishing them. Start runs when the user wants to begin work on stories; End runs when the user wants to validate and close them. Each run goes through its steps once, in order; End's steps 2 to 4 repeat once per chosen story. A story End leaves open is picked up by a later End run, when the user asks for one.

Work from the board and record evidence against acceptance criteria. Keep the detailed plan in working notes. A run sheet shows the transitions between user actions and agent work.

"The board" and "Writing rules" in `SKILL.md` still bind here: IDs never change, COMMENTS is append-only, and an item closes against its own boxes or records why not.

## Inputs

- **The board and the completed file.** In a project vault these are `user-stories.md` and `user-stories-completed.md`. Elsewhere, ask the user once for both paths.
- **The board's own State words.** The skill names no state set. Run `board_query.py BOARD --count` and use the values the board already carries; `Active` and `Closed` below stand for its "work started" and "finished" values. When the board has several candidates for either (two kinds of done, say), ask the user once which to use. A board with no State lines yet takes `Active` and `Closed`. Never introduce a second spelling of a value the board already uses.
- **`--by`.** Who did the step, in the form the story's existing COMMENTS lines use. With none on the board, ask the user once what name to record.
- **One writer.** `board_state.py` and `board_graduate.py` take no lock, so run their calls one at a time, never in parallel.

## Start

1. **Pick the stories.** List the candidates with `board_query.py BOARD --kind story --open --tree`, which includes stories with no State line. Exit 1 means no story is open: say so and stop. The user names which ones to start; do not pick for them.
2. **Validate freshness, then stamp each confirmed story Active.** Before changing a story's state, read its criteria with `board_query.py BOARD --story STORY-ID` and check when it was written or last updated (`COMMENTS` dates or git history) against live code and git on the active branch. If the codebase moved since it was written (or part of the story is already done), reconcile stale assumptions or criteria with the user before activating. Then run `board_state.py BOARD STORY-ID Active --by <name>`, one call per story. A story already Active is left as it is (exit 0, "unchanged").
3. **Plan each one in working notes.** When an approved `tasks/SPEC-<NAME>.md` already maps the story (via its `Story` column), add only a concise sequencing pointer to `tasks/plan.md` (spec path, slice IDs, story ID) instead of duplicating criteria. Otherwise add a section per story to `tasks/plan.md` (or the repo's equivalent working file), leaving other work in it as it is: the steps, and for each criterion, the evidence that will show it passed (a test, a command's output, a file, a commit). Nothing from the plan goes into the board.
4. **Identify handoffs.** For a login, approval, visual check or other user action, give the shortest ordered sequence, who acts next and a `Pass:` line. Use the existing sheet if requested, otherwise report it in chat. There is no need to invoke a second skill.
5. **Report.** Name the stories started, the plan file, and any run sheet section added.

## End

1. **Pick the stories.** List the candidates with `board_query.py BOARD --kind story --open --tree`. Exit 1 means no story is open: say so and stop. The user names which ones to close.
2. **Check each story against live evidence.** Reuse verified test, command, commit or run-sheet results; where a story maps to an approved spec, treat live code + passing tests + the updated `SPEC-<NAME>.md` as authoritative evidence. Judge against current code and the story's original outcome: if a criterion has gone stale or was superseded while the requested outcome holds and nothing broke, note the wording drift in `COMMENTS` or resolve it cleanly with an `EXCEPTION` or user confirmation instead of stalling or reopening build work. Tick supported criteria, validation and completion boxes and append the evidence to COMMENTS. Group unresolved questions. Leave human-only checks open until the user confirms them.
3. **Record what did not pass.** For a box that cannot pass and the user agrees to close anyway, add an EXCEPTION (see "Closing an item" below); under `wrap-up`, pass any needed EXCEPTION approval to the grouped pre-commit decisions in `wrap-up`. A box that can still pass leaves the story open: say what is left and go to the next story.
4. **Close the story.** `board_state.py BOARD STORY-ID Closed --tick --by <name>` once every box is ticked or excepted. This also ticks the title of a story already in `Closed`. The script refuses a tick that would add a lint error, which is what an open Definition of Done box with no EXCEPTION does; an open criterion or VALIDATION box only warns, so it is the agent's to catch here.
5. **Close a feature on the user's word.** After the stories, run `board_lint.py BOARD`: each `ready-to-close` warning names a feature (or epic) whose children have all closed. Only review parents the user asked to close. Otherwise report readiness without interrupting dev. For each requested parent, run `board_query.py BOARD --trace`, show the user each feature criterion beside the stories it names, and ask (under `wrap-up`, hand this confirmation to the grouped pre-commit decisions in `wrap-up` rather than stopping separately). On their yes, tick each passing criterion and the feature's title box by editing those lines; an unmet criterion takes an EXCEPTION. A feature the user does not close stays open and is named in the report.
6. **Lint.** Run `board_lint.py BOARD`; it reads the completed file beside it too. It exits 1 only on errors, and warnings (`closed-on-board`, `ready-to-close` among them) print with exit 0, so read the output. Fix every error on an item closed in this run, lint once more, and report anything still open without fixing it here.
7. **Move closed items in scope.** `board_graduate.py BOARD COMPLETED REF [REF ...] --by <name>` moves each closed story, feature or epic to the top of the completed file's `# SWEEP-IN`; a feature or epic takes any of its children still on the board with it, and each of those must be closed too. Each item moves unchanged apart from one closing line, `- Graduated <UTC date> by <name>: <outcome>`. A story moves as soon as it closes: its open feature's criteria and a later story's predecessor line resolve in the completed file. For a board-wide closeout include every `closed-on-board` item. For a scoped request report unrelated findings without moving them. `--dry-run` shows what would move. `--outcome` applies to every item in the call, so items that ended differently go in separate calls: `delivered` is the default; others are such as `delivered with exception`, `descoped` or `superseded by STORY-123456`. The script refuses an item with open boxes and no EXCEPTION and names it; tick or except its boxes (step 2 or 3), or leave it out of the call.
8. **Update references.** Check links to moved headings in the vault and active plan. Repoint them to the completed file and confirm the destination. Retire finished plan steps while preserving evidence, unfinished work and handoffs.
9. **Report.** Name the stories closed, the exceptions recorded, what moved to the completed file, and what stays open and why.

## Closing an item

Before `Closed --tick`, tick each criterion, VALIDATION and Definition of Done box whose line passed or that the user confirmed. For each box closed by exception, add an EXCEPTION inside the block that holds the item's criteria (a story's ACCEPTANCE CRITERIA block; a feature's or epic's description block), as plain text that survives a paste into a tracker:

```
**EXCEPTION**:
- Unmet: <item>; reason: <why>; owner: <who follows up>; disposition: <what happens to it>; approved: <who approved>, <YYYY-MM-DD>
```

The user supplies the owner, the disposition and the approval; ask for any they have not given.

`board_lint.py` reports an open Definition of Done box under a ticked title with no EXCEPTION as the error `done-without-exception`, and any other open box as the warning `done-with-open-boxes`. Record an EXCEPTION for every box closed open, so the warning has its answer on the page.

## When a script refuses

The writer scripts write nothing when they refuse, and their message says why and what to do.

- **Exit 1, refused.** When the message names a fix, make it and run the same call once more: an unticked item, or one with open boxes and no EXCEPTION (back to step 2 or 3), no `# SWEEP-IN` heading in the completed file (add it), a change that would add a lint error to the board, or one that would carry a lint error into the completed file (fix what the error names, on the board). A refusal no edit fixes - an unknown or ambiguous ref, a clock earlier than the story's last state line, a COMMENTS block with no closing fence, two `# SWEEP-IN` headings, an item already in the completed file - goes straight to the user with the message, as does a second refusal of the same call.
- **Exit 2, usage or file error.** A wrong path, a symlinked file, or a file that cannot be read or written: fix the call or the path. "Changed while this run held it" means another writer touched the file; run the call once more, and take a second failure to the user.
- **The one partial write.** If `board_graduate.py` wrote the completed file, could not write the board, and could not restore the completed file, it says so and names the items now in both files. Remove those items from the completed file's `# SWEEP-IN` by hand, then report it to the user.
- **`board_query.py`** exits 1 when nothing matched and 2 when the board cannot be read.
