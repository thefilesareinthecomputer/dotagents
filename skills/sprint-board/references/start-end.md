# Start and End: working a board's stories

Start and End are the working ends of a board, the part the planning modes leave out: picking up stories and finishing them. Start runs when the user wants to begin work on stories; End runs when the user wants to validate and close them. Each run goes through its steps once, in order; End's steps 2 to 4 repeat once per chosen story. A story End leaves open is picked up by a later End run, when the user asks for one.

The agent works stories directly from the board. A story's acceptance criteria are the agent's targets, its `**COMMENTS**` block is the working record, and the agent's own step plan lives in the `tasks/` working notes of the repo where the work happens. The vault's run sheet (`user-runsheet.md`) is the user's: it holds only the steps the user runs by hand, and `get-ready` writes them.

"The board" and "Writing rules" in `SKILL.md` still bind here: IDs never change, COMMENTS is append-only, and an item closes against its own boxes or records why not.

## Inputs

- **The board and the completed file.** In a project vault these are `user-stories.md` and `user-stories-completed.md`. Elsewhere, ask the user once for both paths.
- **The board's own State words.** The skill names no state set. Run `board_query.py BOARD --count` and use the values the board already carries; `Active` and `Closed` below stand for its "work started" and "finished" values. When the board has several candidates for either (two kinds of done, say), ask the user once which to use. A board with no State lines yet takes `Active` and `Closed`. Never introduce a second spelling of a value the board already uses.
- **`--by`.** Who did the step, in the form the story's existing COMMENTS lines use. With none on the board, ask the user once what name to record.
- **One writer.** `board_state.py` and `board_graduate.py` take no lock, so run their calls one at a time, never in parallel.

## Start

1. **Pick the stories.** List the candidates with `board_query.py BOARD --kind story --open --tree`, which includes stories with no State line. Exit 1 means no story is open: say so and stop. The user names which ones to start; do not pick for them.
2. **Stamp each one Active.** `board_state.py BOARD STORY-ID Active --by <name>`, one call per story. A story already Active is left as it is (exit 0, "unchanged").
3. **Plan each one in the agent's working notes.** For each story, read its criteria with `board_query.py BOARD --story STORY-ID`. Add a section per story to `tasks/plan.md` (or the repo's equivalent working file), leaving other work in it as it is: the steps, and for each criterion, the evidence that will show it passed (a test, a command's output, a file, a commit). Nothing from the plan goes into the board.
4. **Hand the user's own steps to get-ready.** A step belongs to the user when the agent cannot do or observe it: an approval, a login, a check by eye, a step on another machine. For a story with such steps, run `get-ready` in WORK mode on that story. It writes those steps into the run sheet with a `Pass:` line taken from the criterion. A story with no such step gets no run sheet section. Outside a vault there is no run sheet: list the user's steps in the report instead.
5. **Report.** Name the stories started, the plan file, and any run sheet section added.

## End

1. **Pick the stories.** List the candidates with `board_query.py BOARD --kind story --open --tree`. Exit 1 means no story is open: say so and stop. The user names which ones to close.
2. **Walk each story's boxes with the user.** For each criterion, VALIDATION and Definition of Done line, show the evidence: a test run, a command's output, a commit, the run sheet's `Pass:` result. Tick a box whose evidence holds by editing that one line from `- [ ]` to `- [x]`, and append one line to the story's COMMENTS naming the evidence. A box only a person can confirm is ticked only when the user confirms it. Walk every box of one story before moving to the next.
3. **Record what did not pass.** For a box that cannot pass and the user agrees to close anyway, add an EXCEPTION (see "Closing an item" below). A box that can still pass leaves the story open: say what is left and go to the next story.
4. **Close the story.** `board_state.py BOARD STORY-ID Closed --tick --by <name>` once every box is ticked or excepted. This also ticks the title of a story already in `Closed`. The script refuses a tick that would add a lint error, which is what an open Definition of Done box with no EXCEPTION does; an open criterion or VALIDATION box only warns, so it is the agent's to catch here.
5. **Close a feature on the user's word.** After the stories, run `board_lint.py BOARD`: each `ready-to-close` warning names a feature (or epic) whose children have all closed. For each, run `board_query.py BOARD --trace`, show the user each feature criterion beside the stories it names, and ask. On their yes, tick each passing criterion and the feature's title box by editing those lines; an unmet criterion takes an EXCEPTION. A feature the user does not close stays open and is named in the report.
6. **Lint.** Run `board_lint.py BOARD`; it reads the completed file beside it too. It exits 1 only on errors, and warnings (`closed-on-board`, `ready-to-close` among them) print with exit 0, so read the output. Fix every error on an item closed in this run, lint once more, and report anything still open without fixing it here.
7. **Move everything that closed.** `board_graduate.py BOARD COMPLETED REF [REF ...] --by <name>` moves each closed story, feature or epic to the top of the completed file's `# SWEEP-IN`; a feature or epic takes any of its children still on the board with it, and each of those must be closed too. Each item moves unchanged apart from one closing line, `- Graduated <UTC date> by <name>: <outcome>`. A story moves as soon as it closes: its open feature's criteria and a later story's predecessor line resolve in the completed file. Move every `closed-on-board` item lint named, not only this run's. `--dry-run` shows what would move. `--outcome` applies to every item in the call, so items that ended differently go in separate calls: `delivered` is the default; others are such as `delivered with exception`, `descoped` or `superseded by STORY-123456`. The script refuses an item with open boxes and no EXCEPTION and names it; tick or except its boxes (step 2 or 3), or leave it out of the call.
8. **Clear the working notes; leave the run sheet to its owner.** Remove each moved story's section from `tasks/plan.md` (Start step 3 added it), so the plan holds only work in flight. Finished steps in the run sheet collapse to one "done" line, as `get-ready` keeps them, and `gather-learnings` drains the run sheet at its next sweep; End does not cut the run sheet.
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
