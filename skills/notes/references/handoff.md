# Handoff mode (`/notes handoff`)

A detailed note for the next session to finish every loose end this one left, plus a starter message the user pastes into that session. It runs after the normal sweep (steps 1 to 7), or on its own when the sweep already ran this session.

## 1. Verify the end state by command, never from memory

For every repo the session touched:

- `git fetch`, then `git status -sb` (branch, ahead or behind, clean or not) and `git log --oneline -1`.
- How far `main` is behind (`git rev-list --count origin/main..origin/develop` where the repo uses develop), and any open pull request (`gh pr list`).
- Untracked or ignored artifacts the session made, and where they now live.

For the station:

- Background jobs and processes the session started: none may be left running.
- Temp files the session wrote: deleted, or named with the reason they stay.
- Changes outside every repo: config files (`~/.config/...`), state folders, memory files, installed or registered tools, moved folders.

Every line in the note's state section names the command that showed it.

## 2. List every loose end

A loose end is anything the session started, promised, deferred, left half-built, left unverified, or asked the user and got no answer to. Sweep:

- the session's own promises in chat ("next", "later", "will");
- the user's instructions given this session that are not finished;
- specs and handoff items the session touched;
- reviews and audits with findings not yet built;
- questions sent to the user or to peer sessions with no answer;
- station steps another machine needs after it pulls.

Each loose end gets:

- what it is, and where it lives (path, spec item, file:line);
- its state, as checked;
- the exact next step, with commands where they help;
- the line that says when it is done;
- whether it needs the user's word first.

Order them so the first one unblocks the most. Anything the user asked to happen first goes first, in their words.

## 3. Write the note

`tasks/handoff.md`, overwritten each session (a previous one still open moves to `tasks/completed/handoff-<date>.md` first, with its open items carried into the new note). Sections:

1. **State, as verified by command** (step 1).
2. **What the session shipped**: commits with hashes and one line each.
3. **Loose ends, in the order to close them** (step 2).
4. **Rulings the user gave this session, in their words**: quoted, never paraphrased.
5. **Gotchas this session hit**: what went wrong and how to avoid it next time.

Work that a spec plans is a pointer, not a summary: name the spec, the slice to start from and, where the plan has a `Story` column, the stories; the note restates neither the spec's requirements nor the stories' detail.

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
