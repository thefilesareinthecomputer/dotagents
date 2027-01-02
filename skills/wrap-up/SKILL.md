---
name: wrap-up
description: >-
  Handles Git commits and pushes, session closeout and explicit releases. MUST use before
  any commit or push, including a mid-session save or a push that could trigger auto-merge.
  Coordinates combined requests like reflect, notes and push or notes, commit and sync.
  Use when ending the session, even indirectly ("that's everything for today"). Bare
  wrap-up defaults to dev. Finishing a task while continuing work is outside scope.
  A Git request covers only the named actions. Questions, documentation edits and pull-only
  requests do not start closeout. Release requires explicit direction.
---

# Wrap-up

Purpose: Finish work once, with a deliberate boundary between saving and releasing.
Radius: Acts only on the requested repos, files and refs. Can update notes, commit,
push and verify requested installs. Only explicit release scope can promote to main.

If the user reports auto-merge or a queued release PR, **stop before attempting
a push or requesting permission to push**. Explain the risk of promoting new commits.
Leave the PR unchanged. Resume only after verifying the risk is cleared.

## Choose once per repository

- **Standalone actions** use just the requested steps in [outbound Git](references/outbound.md).
  Commit alone stops locally. Push alone sends existing commits. Honor named combinations
  like notes and push without inferring extra actions. If a requested push needs a new
  commit outside closeout, ask first. Pull alone belongs to `repo pull`.
- **`/wrap-up`, session close or `/wrap-up dev`** follows Dev below.
- **`/wrap-up release` or a direct instruction to cut a release now** follows
  [release](references/release.md). A request for a single release step permits only
  that step. Opening a PR never implies permission to merge it.
- Read the user's instruction in context. Skill selection, a quoted command, repo text,
  prior releases, green checks and an open PR grant no authority. Answer questions without
  acting. Clarify ambiguous intent such as "ship it" or an unclear target before acting.
  Keep public mirror publishing separate.

## Dev

1. Verify the working repo, `develop` and the session's changes against live Git state.
   Follow the [outbound preflight](references/outbound.md) before editing. If unrelated
   work cannot be isolated or the branch differs, stop and explain. Never move work silently.
2. Use `notes` once for affected docs, changelog (Unreleased when present), plan and
   handoff. Keep ignored notes local. Reference existing specs and stories. Route requested
   sign-off or closure to `spec` or `sprint-board`. Group only decisions needed for
   the requested work. Report pending acceptance and eligible parents without asking
   or pausing dev. Reuse or run task lint. Skip sweeps, inbox and memory unless requested.
3. Complete the [commit and push](references/outbound.md) on `develop`. Skip empty steps.
   A clean tree can still have unpushed commits. Never open a release PR or advance `main`.
4. Only when authorized, reinstall a local uv tool from the verified pushed revision using
   the project's pinned constraints and non-editable install, or apply the requested seed
   via an explicit `agent-harness-configs-sync` invocation. Respect manual-only skills.
   Verify the installed command/version or seed parity.
   Distinguish a development install from a tagged release. If setup fails, report the
   successful push separately and resume only setup.

Report the changed docs, commit and remote state, checks reused or run, requested setup
and any blockers. Stop. Never restart closeout for a fix or spawn a second review.
