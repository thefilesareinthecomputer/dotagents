# Safe inbound sync

## Inspect

Use the requested remote and branch or the checked-out branch's configured upstream.
Verify the repository, worktree, branch and tracking relationship with `git status -sb`,
`git branch -vv` and `git status --porcelain=v1 --untracked-files=all`. Stop on ambiguity,
detached HEAD, a missing target or unfinished integration. Never switch branches to sync.

Fetch separately before integrating. If the sandbox denies Git metadata writes, request
approval for the specific operation when available. Otherwise report the block. Never
substitute a direct pull or treat stale tracking data as current.

Fetch the selected remote without pruning or pushing. Confirm the fetch actually refreshed
the intended branch (a deleted remote branch can leave a stale tracking ref). Resolve the
fetched tip to a commit. With that inspected commit as TIP, show incoming commits
(`git log --oneline HEAD..TIP`), outgoing commits (`git log --oneline TIP..HEAD`) and
`git diff --stat HEAD...TIP`. Report current, ahead, behind or diverged. A currency
check ends here. If current or ahead, there is nothing to pull.

## Preserve local work

Inspect the actual changes with rename detection off so both sides of moves are visible.
For scripts use NUL-delimited paths, never split on whitespace. Compare incoming paths
against staged, unstaged, untracked and ignored files, including directory/file collisions.
Inspect deletions against current **and incoming** ignore rules. A newly ignored deletion
can erase a local file without leaving a trace in status. Stop before integration on any
overlap, at-risk deletion or uncertainty. Show paths and ask how to preserve them.

For divergence show both sides from the merge base, including both deletion checks.
Propose a merge preserving history and wait for the user's decision. Never auto-stash,
drop work, reset, clean, overwrite files, rewrite shared commits or force a ref.

## Integrate

Only when behind and safe, fast-forward to the exact inspected commit with
`git merge --ff-only --no-overwrite-ignore TIP` (substitute the verified object ID).
Stop on refusal. Verify HEAD equals TIP, recheck status and confirm local files and
unrelated edits survived on disk, including ignored paths. Report the outcome and
the next safe step for each blocker. No implicit commit, push, seed or other branch sync.
