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

Reuse verified session evidence. Check live code, branch, history and modified times for
gaps. Distinguish working, installed and deployed state. Keep current docs accurate and
flag stale plans for verification. Under `wrap-up`, update only affected docs once and return.

Record progress and blockers. Leave spec status and ledger changes to `build`, sign-off
and archival to `spec`, and board changes to `sprint-board`. Link to their evidence.

## Choose the scope

- In a workspace, limit changes to the selected project. Without a repo, update the requested note or leave a concise handoff in the existing project location. If no destination is clear, return it in chat. Skip Git, spec and archive steps that do not apply.

- For a handoff draft in chat, give the next action, verified state, source links and real blockers in the requested space. Omit deferred items. Do not infer a new task from the learning, invent approvals, add a planning step or run the file procedure. Stop.
- For one requested update, read the target, check supporting evidence and change just that item. Stop there.
- For `/notes handoff`, write one next action, its source, verified state and any blocker using [the handoff format](references/handoff.md). Reuse current findings. No full sweep unless requested.
- For `/notes`, follow [the full sweep](references/sweep.md) once. Use the existing layout. Current guidance belongs in docs, dated evidence in the knowledge base and work pointers in tasks. Reuse checks already completed on unchanged material.

Read before editing. Preserve unrelated content and source evidence. Never include private identifiers, credentials or secrets. Confirm before relocating material where the sweep requires it. Verify changed facts and links. Report gaps. A notes request authorizes documentation only. Git actions and external messages require their own authorization.
