---
name: wrap-up
description: Close a session cleanly so the next one starts strong - review the session's files, bring the docs and the handoff up to date, commit and push on the right branch, then write memory. MUST be used when the user closes out a SESSION, however phrased - wrap up, end the session, close it out, that is everything for today - and whenever they name three or more of security review, inbox, reflect, notes, commit, sync and push together. Session scope is the discriminator - wrapping up a task, a feature or a bug is not this, a mid-session save is not this, and a single verb alone belongs to its own skill. Also on /wrap-up.
---

# wrap-up

When this ends, the session's files are reviewed, every claim in the repo is true, the tree is committed and pushed on the right branch, memory holds what was learned, and `tasks/todo.md` holds everything the next session needs. Nothing it needs is left only in this conversation.

Work the user asked for is finished before wrap-up starts, not handed to the next session. `todo.md` lists only work outside this session's ask; an in-scope leftover is either finished now or named to the user as unfinished, never filed as a next step.

This skill owns the order and the one approval stop. Each sub-skill and agent owns its procedure: `my-security-reviewer` owns the review, `notes` the repo's text, `repo-device-sync` git, and `reflect` memory. Where one is not installed, its step is done by hand and the report says so.

**One stop for the user.** A sub-skill's approval gate does not stop the closeout on its own. Its proposals are held and asked together in step 6. Markdown prose corrections to claims this session's own changes made false are applied without asking and listed in the report; config, script and hook corrections go to step 6.

## Gather everything in parallel, then fix once

The checks are parallel and the fixing is one round. The reviewer, the claims auditor and the cold reader each look at a different angle (security and correctness, the truth of status lines, whether the handoff reads cold), so none needs another's result. They start together in one message (step 4b) and run at the same time. Nothing is fixed while any of them is still working. When all have returned, the session reads every finding side by side as one list, decides the next steps from the whole picture, and makes one round of fixes (step 5). Never run them one after another, never fix after each agent's report, and never sweep the whole repo again after a round.

## It runs once per session - never loop

The review runs once, at the end. Its findings get fixed or dismissed, and then it is over:

- Never send the fixes back for another review.
- Never start wrap-up again because the fixes changed files.
- Never treat a reviewer's or curator's suggestion as new work that needs another pass.

Fix, close, commit, push, end. `review_gate.py` holds this for you. `close` (step 5) records the tree once every finding is settled. A review run earlier in the session, before a push, counts as this review: it is closed the same way, so the check scopes wrap-up to what changed after it. `check` (step 1) compares the tree with that record:

- **PASS:** nothing changed since the review closed. Skip step 2 and the reviewer in step 4b; step 5 then settles only the claims and the cold read. Commit what is uncommitted, or report and end.
- **REVIEW:** it lists the files changed since the close. Those files are the only scope. A small follow-up (a typo, a doc line, a fix from the review) is an ordinary commit with no review. Review again only when the list shows major edits to other files, or new files, made after the push. That is rare. Then tell the user the session has run past its closeout, and suggest `/clear` or a new session for further work.

## 1. Assess

```bash
git status --porcelain && git fetch origin && git status -sb && git branch -vv
python3 "<skill-dir>/scripts/review_gate.py" check   # PASS: the review already ran on this tree
```

Stop if there is nothing to wrap up, if the tree holds changes this session did not make (ask before staging them), or if the branch has diverged (run `repo-device-sync` Phase 3 first).

## 2. Sweep and tests

Skip this step when step 1 printed PASS. No agent starts here: the reviewer joins step 4b's fan-out, after the notes exist. The sweep's FAIL and WARN lines and the test result are kept for its prompt.

Start the tests in the background first, then sweep, and go on to steps 3 and 4 while they run; step 4b waits for their result. List the session's files from `git status --porcelain` and the unpushed range (a new skill counts as its whole folder), sweep them, and fix each FAIL. A false positive (a stand-in value, or a line the session did not change) is named in the report with its reason instead; never rerun the sweep hoping for clean.

```bash
python3 "<skill-dir>/scripts/closeout_lint.py" <files>   # exit 1 on FAIL
```

Run the session's tests once, scoped to what changed; never a whole-repo sweep. The script maps each changed file to the one suite or test that covers it, runs them on the Python 3.9 floor (`--both` adds the newest), skips any check that already passed on the same content, and exits 1 on a failure. A failure here is not fixed here: it goes to the reviewer's prompt with the sweep's lines and is fixed in step 5's one round, where its single rerun happens.

```bash
python3 "<skill-dir>/scripts/affected_tests.py"            # --list to see the plan first
```

Run the resource check beside it.
- The spawn lint covers the session's files. A finding is fixed like a FAIL.
- The reaper reports heavy processes left running with no owner. A finding goes in the report and to the user; nothing is stopped without their yes.
- The Ollama exposure check is silent when Ollama is loopback-only, nothing forwards its port, `OLLAMA_HOST` is unset or loopback, and the firewall is on. Any output is a finding for the report and the user; nothing is changed without their yes.

```bash
python3 "<skill-dir>/../skill-authoring/scripts/check_spawns.py" <files>   # exit 1 on a finding
timeout 30 python3 ~/.claude/hooks/reaper.py --report                       # skip if the hook is not installed
timeout 30 python3 ~/.claude/hooks/ollama_exposure_check.py --report        # silent when clean; skip if not installed
```

## 3. Inbox

Only when the session-start notice reported unprocessed mail, or the user asks: run `agent-mail`, and name in the report what is still open.

## 4. Notes and the reflect slate

Run `notes`. Then run `reflect` through its slate (steps 1 to 3) without stopping: hold the slate for step 6. A stale in-repo claim reflect finds is fixed now, before the commit. Hold any graduation `notes` proposes (a shipped spec's or a verified learning's durable facts into `docs/`, per the `repo` skill's `references/layout.md`) for step 6 as well.

## 4b. One fan-out: reviewer, claims auditor and cold reader

The three checks start together, after `notes` has written its files, in one message that holds every Agent call. They run in the background and none waits for another. Before that message, tell the user in one line which agents start, each one's model, and how many claims and files they cover. Prepare each one's input first; a check whose skip condition holds is left out and named in the report.

**The claims.** Every status claim the session wrote is checked by someone who did not write it. A renumbered or moved line is not a new claim, and an edited line is audited only on its new sentences (`changed` in the list), so editing notes never re-audits what they already said. Run this per repo the session touched, with the output in the session's scratch folder:

```bash
python3 "<skill-dir>/scripts/claims.py" extract --repo <repo> --split <scratch>/batches-<repo name> > <scratch>/claims-<repo name>.json   # [] ends the step; exit 3: tasks/ is gitignored, name that in the report
git -C <repo> status --porcelain; git -C <repo> rev-parse HEAD                         # note both, to compare after the auditor
```

**The cold read.** When the session changed `tasks/todo.md`, do `goldfish`'s steps 1 to 4 in spec mode on it, which build the reader's brief, and hold its step 5, the spawn, for the message below. Its steps 6 and 7 (goldfish's own fixes, rerun and feedback pass) do not run here: the findings join step 5's list. Where `goldfish` is not installed, the brief is its five questions: what the file is, what a newcomer would have to guess, what the repo contradicts, which references do not resolve, and which next action has no end condition. Skip it when `tasks/todo.md` did not change.

**The message.** Then, in one message:

- `my-security-reviewer`, with the file list and step 2's FAIL and WARN lines in the prompt, each with what you already ruled on it; it reads the diff from git itself. Pass `model: sonnet` unless the list holds executable surface (scripts, hooks, settings, a new skill) or a claim about the outside world (a package, endpoint, version). Skip it only when the list is under ten prose files, none under `skills/`, `specs/`, `agents/`, `commands/` or `app/`, and the sweep is clean, or when step 1 printed PASS.
- `claims-auditor`, one per batch file `extract --split` wrote (`claims-1.json` and on: 20 claims to a batch, at most 6 batches, so every claim is audited and at most 6 auditors run at once). Skip it when `extract` printed `[]`.
- `reader`, with the cold read's brief.
- `curator`, only when the user asks for a presentation pass, over the changed reader-facing files that `notes` does not write: skill bodies, references, agent and command files, and published docs. Its scope never includes frontmatter, `README.md`, `SPEC.md` or `tasks/`.

While they work, run step 6's `gitignore_audit.py`. Never poll or re-spawn them, and act on no finding until step 5.

Give each `claims-auditor` its batch file, the repo path and a verdict file for it to write (`/tmp/claims-audit-<repo name>-<batch number>.json`; the record hook takes only a file directly under `/tmp`), and nothing about what the session did. `check` refuses a verdict file older than the claims list, so one left by an earlier wrap-up never stands. The auditor writes that file itself, and it is never edited afterwards: the station's `auditor_verdict_record.py` hook records the file's sha256 when the auditor stops, and `check` refuses a file with no matching record. When the auditor replies with the JSON list instead of writing its file, there is no harness record, so that goes to step 6 and the answer is passed as `--unrecorded`. When it returns, run the same two git commands: any difference means it changed the tree, which fails the audit and goes to step 6.

The audit is not optional at a push: in a repo that keeps `tasks/reviews/claims-latest.md`, the git pre-push hook runs `claims.py pushed` and refuses the push while claims committed since that report have no verdict.

## 5. Join and fix

This step starts when all of them have returned, and it runs once: read the reviewer's verdict, the claims auditor's verdicts, the cold reader's findings and the curator's report when one ran, as one list, then make one pass of fixes over it. A fix one finding needs is not made while another agent is still working. A cold-read finding is fixed in `tasks/todo.md` or named in the report as kept, with the reason. A fix that changes something a note written in step 4 describes corrects that note line in the same pass. When step 1 printed PASS, the earlier close stands: this step settles only the claims and the cold read, and `review_gate.py close` is not run again. For each `partial` or `false` claim, the default at wrap-up is to rewrite the line so it says what is not done (resolution `downgraded`) and name it in the report; a fix small enough for this step is `fixed: <what changed>`, and a real build goes to step 6, where the user's answer is recorded as `accepted: <their ruling>`. Write only the resolutions, as a JSON list of `{"id", "resolution"}`, to a file of your own; the verdicts and their evidence stay in the auditor's file. Before closing the review:

```bash
python3 "<skill-dir>/scripts/claims.py" check /tmp/claims-audit-<repo name>-1.json [... -<n>.json] --resolutions <scratch>/resolutions.json --claims <scratch>/claims-<repo name>.json --repo <repo>   # each batch's verdict file by name, one per batch; exit 1 while a claim is unaudited or unresolved, or either file holds what belongs in the other
```

`check` exits 2 on a usage error, including `--unrecorded` given when every file has a record (drop the flag) or a ruling not shaped `accepted: <text>`, and exits 3 on a pass in a repo whose `tasks/` is gitignored. On a pass it writes `tasks/reviews/claims-latest.md`, which goes in the commit and marks where the next audit starts. A line rewritten in place is settled by the verdict it rewrote, when it is still on the claim's line and still about the same thing. A rewrite that lines added above it have moved is audited in the follow-up pass, so make step 5's edits below a rewritten line, or expect that pass. The audit has a fixed end: a claim written after the auditor ran (a fix's own note, a late status line) gets one follow-up auditor pass over only those claims, its file passed to `check` with `--follow-up` (named `/tmp/claims-followup-<repo name>.json`); `check` takes one follow-up, no more batch files than the list has batches, and refuses a claim two files rule on differently. A claim still without a verdict after that goes to step 6, and the user's answer is recorded as `accepted: <their ruling>`. A verdict file with no harness record (the hook is not seeded on this station, or the auditor ran in a harness without it) also goes to step 6, and the answer is passed as `--unrecorded 'accepted: <their ruling>'`. Never reword a line so the word rules miss it. Fix each finding with the smallest edit and a test, then rerun `affected_tests.py --files` on the fixed files only and re-sweep what changed, each once. A test or sweep that still fails after that one rerun is not fixed again here: it goes to step 6. Only a finding the fix cannot settle goes to step 6, and nothing commits with a finding open. What the reviewer could not verify is checked here or goes to step 6.

Then close the review, after the step 6 answers when a finding went to the question. Write each finding to a JSON list as `{"finding", "status": "fixed" | "dismissed", "reason"}`; a dismissal needs a reason. Write `[]` when there were no findings or the review was skipped.

```bash
python3 "<skill-dir>/scripts/review_gate.py" close <findings.json>   # exit 1 while a finding is open
```

## 6. One question

```bash
python3 "<skill-dir>/scripts/gitignore_audit.py" audit   # exit 1 on findings
```

Ask everything that needs the user in one `AskUserQuestion`: review findings the fix could not settle, uncovered gitignore patterns, unprocessed inbox items that need a ruling, graduations into `docs/`, and reflect's slate. Recommend an answer for each. When nothing needs the user, skip the question.

## 7. Commit and push

Run `repo-device-sync` from Phase 2 through Phase 4, as one commit. A divergence stop there still stops. Once the user has settled it, resume here at step 7 once: nothing before it is run again, and the merged commits get no review of their own.

## 8. Write memory

Apply the approved part of reflect's slate (its step 4 onward). Nothing in the repo is edited or committed after the push.

## Report

Report in one block: the verdict and what was fixed or accepted; the resource check; anything unverified and its outcome; which of the fan-out's checks ran and which were skipped, with the reason; the cold read's findings and what each became; the curator's edits and the inbox result, when those steps ran; what notes moved and the hot-file line counts; the commit hash and each ref's position; what reflect wrote or removed; anything undone; every gate and the user's decision.

## Never

- Merge a branch or PR, or publish to the mirror unless the user says so in that message.
- Drop a sub-skill's gate instead of folding it into step 6, or commit with an unresolved security finding.
- Stop for the user more than once, outside a divergence stop or a commit or push gate that blocks.
- Review the review's own fixes, or restart wrap-up after `review_gate.py` printed `CLOSED`.
- Start the reviewer, the claims auditor or the cold reader in a message of its own, or fix one's findings before the others have returned.
- Stop a process the reaper reports without the user's yes.
