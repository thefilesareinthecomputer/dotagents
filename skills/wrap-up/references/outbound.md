# Outbound Git

## Preflight

Confirm the selected worktree, branch, remote and actual push destination. Reject ambiguous
targets, detached HEAD, unfinished integration and direct pushes to `main`. Inspect
`git status -sb`, unstaged and staged changes, untracked files and existing outgoing
commits. For a push, fetch and inspect the actual target using [repo's inbound
procedure](../../repo/references/pull.md). Use its safe fast-forward for dev closeout
when needed. A standalone push never pulls implicitly. Stop on divergence or unexpected
outgoing commits. For an explicitly requested new branch use the merge base with
the remote development branch for review. Stop if the base cannot be established.

## Commit

Reuse passing tests for unchanged code. Verify changed behavior before committing.
Stage only intended changes. Compare `git diff --cached --name-status --no-renames`
and the complete staged diff to the message. Every staged path rides in the commit.
Preserve unrelated index entries and partial staging. If isolation is uncertain, ask.
A staged deletion now ignored (check paths with `git check-ignore --no-index`) deletes
other clones' copies at pull time. Show these paths and obtain confirmation first.
Do not switch branches across such deletions. Prefer one commit outside an active
build. Verify the resulting commit and remaining worktree. Respect narrower requests.

## Push

1. Check the entire outgoing range once for content. Resolve `<skills>` to the sibling skills directory. If
   `sh <skills>/sanitize/git-hooks/install-git-hooks.sh --check` confirms the global
   installation, also run `git rev-parse --git-path hooks/pre-push` in this worktree.
   Rely on pre-push only if that path is the installed folder's executable pre-push
   link. A local override, missing executable or inconclusive check means run
   `python3 <skills>/sanitize/scripts/sanitize.py gate --range BASE..HEAD` using the
   verified base. A missing or failed gate blocks the push. Fix the cause, never bypass.
2. Review changed risk. Inspect the outgoing commits for hooks, permissions, settings,
   scanning, sanitizing, seeding, sync or publishing tools, scripts handling commands,
   untrusted input, credentials or outbound data, and changes to agent authority.
   Skip review for other changes. Reuse a passing build gate or session review naming
   the covered commit if no such risk changed since. Otherwise give `my-security-reviewer`
   the uncovered diff, paths and existing evidence once, or apply
   `my-security-review-checklist` inline if unavailable. Resolve confirmed blockers,
   verify fixes with targeted tests and record the range and outcome. A push-only
   request stops for needed edits. Never repeat a broad review for its own fixes.
3. Before any push or approval request, check the host for queued or automatic
   merges into `main` from this branch. If reported, confirmed or uncertain, stop
   and explain the promotion risk. Never enable auto-merge. A push can rerun CI.
   Re-fetch immediately before pushing. If either tip or the reviewed range
   changed, stop and report the new state. Resume with only the affected checks.
4. Push only the verified commit to the intended branch with an explicit refspec
   (for example `git push --no-follow-tags origin HEAD:refs/heads/develop` on develop).
   Never force, delete branches, send tags or bypass hooks. Fetch and verify the remote
   branch equals the intended commit. Report discrepancies or rejection with a remedy.
   No branch parity step.
