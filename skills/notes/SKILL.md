---
name: notes
description: >-
  Records session outcomes in project files. Use /notes for a documentation sweep, /notes handoff
  for the next session, or request a specific update. Use reflect for lasting personal memory and
  gather-learnings for dated project findings.
---

# Notes

Purpose: Record verified session outcomes in project files, keep hot docs lean, and retire finished work.
Radius: Runs on `/notes`, `/notes handoff`, or specific doc-update requests; reads live code, git state, and project docs/notes; writes only project documentation and `tasks/` files (never agent memory, git actions, or external messages).

Reuse the session evidence and checks already completed on unchanged material. Treat live code, active branch, commit history, and file modified times as first-class truth; docs and notes are second-class and get updated to match code (keep working-copy changes distinct from any installed, seeded, or deployed version). Distinguish current-state docs (`README.md`, `docs/SPEC.md`, `handoff.md` - must match live code now) from forward-looking plans and specs (`tasks/plan.md`, `tasks/SPEC-*.md` - dated future deltas that lose grounding as code moves on; flag aged ones for re-verification instead of carrying stale assumptions forward). Under wrap-up, perform only the requested documentation work once, return the result to the caller, and do not run another closeout or change agent memory.

## Choose the scope

- In a workspace, limit changes to the selected project. Without a repo, update the requested note or leave a concise handoff in the existing project location. If no destination is clear, return it in chat. Skip Git, spec and archive steps that do not apply.

- For a handoff draft in chat, give the next action, verified state, source links and real blockers in the requested space. Omit deferred items. Do not infer a new task from the learning, invent approvals, add a planning step or run the file procedure. Stop.
- For one requested update, read the target, check supporting evidence and change just that item. Stop there.
- In every mode, close what the session's work finished before writing what is next: tick each user story, spec slice, plan line or task it completed, with its evidence, and move it to its completed place; give one that is partly done a dated line saying what is missing. Nothing the session started or finished is left unmarked.
- For `/notes handoff`, write one next action, its source, verified state and any blocker using [the handoff format](references/handoff.md). Reuse current findings. No full sweep unless requested.
- For `/notes`, follow [the full sweep](references/sweep.md) once. Use the existing layout. Current guidance belongs in docs, dated evidence in the knowledge base and work pointers in tasks. Reuse checks already completed on unchanged material.

Read before editing. Preserve unrelated content and source evidence. Never include private identifiers, credentials or secrets. Confirm before relocating material where the sweep requires it. Verify changed facts and links. Report gaps. A notes request authorizes documentation only. Git actions and external messages require their own authorization.
