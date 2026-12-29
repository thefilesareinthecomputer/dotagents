---
name: wrap-up
description: Close a session so the next one starts strong - bring the notes and the handoff up to date, commit and push on the right branch, then write memory. MUST be used when the user closes out a SESSION, however phrased - wrap up, end the session, close it out, that is everything for today - and whenever they name three or more of inbox, reflect, notes, commit, sync and push together. Session scope is the discriminator - wrapping up a task, a feature or a bug is not this, a mid-session save is not this, and a single verb alone belongs to its own skill. Also on /wrap-up.
---

# wrap-up

Purpose: Close a session once in order - verify ground truth, curate notes, confirm decisions, commit/push, and reconcile memory.
Radius: Runs on `/wrap-up` or session-close requests; orchestrates `agent-mail`, `notes`, `reflect`, and `repo-device-sync` on the active repo and memory store; asks the user once before committing/pushing and updating memory.

Four steps, once, in order: notes, one question, commit and push, memory. Work the user asked for is finished before this starts; an in-scope leftover is finished now or named to the user as unfinished, never filed as a next step.

Each step's skill owns its procedure: `notes` the repo's text, `repo-device-sync` git (including the content check and the security review before a push), `reflect` memory. This skill adds no review, sweep or agent of its own: work was checked when it was built and is checked again before it is pushed.

## 1. Assess

```bash
git status --porcelain && git fetch origin && git status -sb
```

Capture one verified ground-truth snapshot from live code, active branch, recent commits, and file modified times (noting any gap between the working tree and an installed, seeded, or deployed copy), and hand it to step 2 so `notes` and `reflect` do not re-survey or propagate stale claims. Stop if there is nothing to wrap up, if the tree holds changes this session did not make (ask before staging them), or if the branch has diverged (`repo-device-sync` Phase 3 first). Run `agent-mail` on the inbox and close every message now - read, act, reply, resolve, under its received-mail rule; only a message that needs the user's ruling, or asks for a write or a push, stays open, and it goes into step 3's question.

## 2. Notes

Run `notes` from step 1's snapshot to retire finished items, trim hot files, align current-state docs with live code, and flag aged forward-looking plans or specs for re-verification instead of carrying stale assumptions into `handoff.md`. Then run `reflect` through its slate (its steps 1 to 3) from the same snapshot without stopping, and hold the slate for step 3. A stale claim in the repo that reflect finds is fixed now, before the commit.

## 3. One question

Ask everything that needs the user in one `AskUserQuestion`: reflect's slate, any spec sign-off (for built specs awaiting sign-off), any graduation `notes` proposes into `docs/`, any `ready-to-close` features/epics or story `EXCEPTION`s from `sprint-board`, and inbox items that need a ruling. Recommend an answer for each, and quote what is being decided so it can be answered without opening a file. Skip the question when nothing needs the user.

## 4. Commit and push, then memory

First apply any repo edits approved in step 3 (moving signed-off specs to `tasks/completed/`, writing approved `docs/` graduations, closing approved features/epics, applying approved config fixes, and clearing or repointing moved links in `tasks/plan.md` and `tasks/handoff.md`). Then run `repo-device-sync` from Phase 2 through Phase 4 as one commit. A divergence stop there still stops; once the user has settled it, resume here once. Then apply the approved part of reflect's slate (its step 4 onward). Nothing in the repo is edited or committed after the push.

## Report

One block: what notes moved and the hot-file line counts; the commit hash and each ref's position (plus any working-copy vs installed/seeded step still needed on this station); whether the push ran the security review and what it found; what reflect wrote or removed; anything left undone; each question and the user's answer.

## Never

- Run twice in a session, or start again because a fix changed files: a follow-up after the push is an ordinary commit.
- Spawn a reviewer, reader or curator of its own, or review work already reviewed and committed.
- Merge a branch or PR, or publish to the public copy, unless the user says so in that message.
- Stop for the user more than once, outside a divergence stop or a push gate that blocks.
