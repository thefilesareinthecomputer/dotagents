# Handoff mode (`/notes handoff`)

Write a concise handoff using current evidence. Reuse any prior sweep.

## 1. Check relevant state

- Confirm what changed and what remains open. Clean up your own temporary files and processes. Respect other work in progress.
- In Git, inspect active branch, status, latest commit, and recent history (`git log`) as ground truth over existing notes. Verify tracking state when relevant and distinguish cached refs from a fresh remote check. Note when a change exists only in the working tree versus an installed, seeded, or deployed version. With no Git, use current files, modified times, and available checks directly.
- Finish authorized work. A request for a note alone gives no permission to commit, push, merge, send mail or change other files.
- In a Git project, `python3 <notes skill>/scripts/open_loops.py --repo <repo>` lists outstanding work, unread mail, handoff structure and the recorded approval of a named spec. Exit 1 lists findings and exit 2 means verification failed. Explain blockers. The authoring process owns the detailed spec audit.

## 2. List every loose end

A loose end is anything the session started, promised, deferred, left half-built, left unverified, or asked the user and got no answer to. Sweep:

- the session's own promises in chat ("next", "later", "will");
- the user's instructions given this session that are not finished;
- specs and handoff items the session touched;
- reviews and audits with findings not yet built;
- questions sent to the user or to peer sessions with no answer;
- station steps another machine needs after it pulls.

Every item this sweep finds that step 0 can close is closed now, not listed. Each loose end that remains gets:

- what it is, and where it lives (path, spec item, file:line);
- its state, as checked;
- the exact next step, with commands where they help;
- the line that says when it is done;
- whether it needs the user's word first.

Pick one as **Next**: the one the user asked to happen first, in their words, else the one that unblocks the most. Every other loose end is **Later**.

## 3. Write the note

`tasks/handoff.md`, rewritten in place each session after accounting for every dropped item (archive the prior note to `tasks/completed/handoff-<date>.md` only if it holds unmerged content not carried forward). The next session opens on one item, never a survey, and `/hi` reports the Next section only. Sections:

1. **Next**: exactly one item, written so the next session can do the work from the note. Start only that single item's opening line with `**` (use plain `- Label:` for its sub-bullets so `open_loops.py` counts one Next item). It holds the pointer (step 2), the steps in order with the files, functions and commands each one touches, what this session found out that the next would otherwise rediscover (a draft that is wrong, a trap in the code, a choice the spec leaves open), what is out of scope, the done line, and only the decisions that block it.
2. **State, as verified by command** (step 1): only what the Next item or the station's safety depends on; include the verifying command in backticks on every `- ` line (required by `open_loops.py`).
3. **Later - not the next session's work**: one line each, a pointer and the reason it waits; no detail, no order beyond the first line.
4. **Rulings the user gave this session, in their words**: quoted, never paraphrased. A ruling already recorded in a spec, a rule or memory is not repeated here.
5. **Gotchas this session hit**: only the ones the Next item can hit; the rest go to the session record.

Most of the note is Next. When the other four sections together are longer than it, cut them, never the steps.

What the session shipped is in `git log` and the session record in `completed/`, not the note.

For work a spec or older plan covers, check its date against recent commits and live code first: if the code moved since it was written, flag it as needing re-verification instead of copying stale assumptions into the handoff. Name the spec, the slice to start from and, where the plan has a `Story` column, the stories. The note restates neither the spec's requirements nor the stories' detail; it adds what the spec does not hold, which is the order of the work, the code it touches and what this session learned about it.

Add a `Station:` line under the title. No secrets, home paths, hostnames or personal identifiers: `tasks/` is committed.

## 4. Check the note

Read it once as the next session would, with no memory of this one: could it act on every item without asking what was meant? Where the repo audits status claims before a push, the note's status lines go through that audit like any other.

## 5. The starter message

End the reply with one fenced block the user copies into the next session. It:

- names the repo and the station;
- says to read `tasks/handoff.md` first;
- names the first action, in the user's words where they gave one;
- names the standing constraints the next session must not miss (things that need the user's word, things not to start yet);
- asks for nothing the note already answers.

Keep it under 15 lines. It points at the note; it does not restate it.
