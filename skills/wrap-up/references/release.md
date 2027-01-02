# Release a working repository

Start only within the [user's explicit scope](../SKILL.md#choose-once-per-repository).
A step-only request stops at its boundary. Verify prerequisites instead of assuming
authority to perform missing steps. Never run this path for a publish copy.

1. Reuse [Dev](../SKILL.md#dev) through its notes step once. Check the complete
   `main..develop` delta and the project's release instructions. Follow the
   [repo standard](../../repo/references/standard.md) for version size, uv or root
   `VERSION`, changelog, dependency testing and release gates. Prepare the final
   version, lock and pins where applicable before the [outbound pass](outbound.md).
   Skip already completed work. Push the candidate to `develop` and verify it.
2. Inspect existing PRs. Reuse only the matching same-repository `develop` to `main` PR.
   Otherwise open one when ready. Name the changes, version if applicable and size
   rationale. Check the title against any commit-message gate before submission.
   Include changelog and required project evidence. Never opt into automatic merging.
3. Confirm active PR and required CI protection, project checks and merge eligibility.
   Verify the PR's repo, source, target and head match the authorized candidate.
   Require a nonempty set of required checks and successful results for every required
   and project release check on that exact revision. Inspect actual conclusions, including
   skipped jobs. Poll within the project's timeout (default 15 minutes). Missing, stale,
   skipped, failed or unverifiable checks block merging. Recheck the target and head at
   merge time. Use `gh pr merge NUMBER --merge --match-head-commit SHA` with the verified
   PR and commit. No overrides, squash, rebase, branch deletion or queue fallback.
4. Confirm the merge actually completed. Fetch and verify the merge commit on `main`,
   the workflow-created tag at that commit and the published release for versioned
   projects. Bound publication waiting as above. On failure report the last confirmed
   step. Never repeat a merge or manually tag.
5. With `develop` still at the verified candidate, apply [safe inbound checks](../../repo/references/pull.md)
   to fast-forward it to the verified merge commit. Stop on unexpected movement.
   If a local `main` exists, advance it only by safe fast-forward without checkout
   (`git fetch origin main:main` after confirming the remote tip and local ancestry).
   Follow the standard for the next patch development version and fresh Unreleased
   section. Commit and push that change on `develop` using only the outbound steps.
   Verify each branch against its own upstream. The next dev commit belongs ahead of
   `main`. Report the PR, checks, merge, publication and final refs.
