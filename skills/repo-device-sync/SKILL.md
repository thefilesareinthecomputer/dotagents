---
name: repo-device-sync
description: Multi-device git sync ritual for repos worked on from several machines, sometimes concurrently. Fetches and diffs origin before work starts, reconciles inbound commits from other devices, re-fetches immediately before every push, and verifies branch parity afterward. Divergence is a stop-and-ask condition - never force-push, rebase shared history, or hard reset. Commits default to ONE per session and verify the staged set first, because `git commit` writes the whole index rather than the paths just added. MUST be used for ANY commit, push, or pull intent in such a repo, however casually phrased ("ok push this up", "ship it", "just commit it all") - the ritual is the point, not the git command.
---

# repo-device-sync

Keeps one repo consistent across devices that may commit concurrently. Prevents
starting on stale state, or pushing over a commit another machine landed
mid-session. **Fetch before trusting anything, diff before pulling, re-fetch
before pushing, verify after.**

## Phase 1 - Assess (always first)

```bash
git status --porcelain      # uncommitted local work?
git fetch origin            # never reason about origin without this
git status -sb              # ahead/behind for current branch
git branch -vv              # ahead/behind for all tracked branches
```

Report per branch: in sync / ahead N / behind N / diverged. Surface uncommitted
changes first - they change what is safe below.

## Phase 2 - Reconcile inbound (behind)

1. Show what is coming: `git log --oneline HEAD..origin/<branch>` plus
   `git diff HEAD...origin/<branch> --stat`.
2. **Deletion pre-flight.** A commit that untracked newly-ignored paths arrives as
   a working-tree deletion, and those paths are then ignored, so the loss leaves
   no trace where default views look. Locally modified files make the pull refuse
   loudly; unmodified ones go quietly, and quiet is the dangerous case.

   ```bash
   git diff --name-status HEAD origin/<branch> \
     | awk '$1=="D"{print $2}' | git check-ignore --stdin
   ```

   Any output: stop, show the list, ask. **Run this same check against both sides
   of a merge in Phase 3 and against the staged set in Phase 3.5** - one check at
   three moments.
3. Clean fast-forward (no divergence, no conflicting uncommitted files, clear
   pre-flight): `git pull --ff-only`, without asking. That is the ritual working,
   and it is the reversible direction.
4. Uncommitted changes overlapping the incoming diff: stop, show the collision,
   ask (stash / commit / abort).

## Phase 3 - Diverged (stop-and-ask)

Both machines committed. Never resolve it silently.

1. Show both sides: `git log --oneline origin/<branch>..HEAD` and
   `git log --oneline HEAD..origin/<branch>`, plus stat diffs.
2. Propose a strategy - normally `git pull --no-rebase`; flag files touched on
   both sides and run the Phase 2 pre-flight against both. Change no history until
   the user chooses.
3. **Hard rules while resolving a divergence:** no `push --force` or `--force-with-lease`, no rebasing pushed
   commits, no `reset --hard`, no stash-drop, no `git clean -f`, no branch
   deletion, no `checkout --`/`restore` over uncommitted work. History rewrites
   and discarded work are the user's call, made explicitly. A merged branch is
   deleted after its merge (Phase 4, branch parity); that is not this rule.

## Phase 3.5 - Commit

**One commit by default (outside an active `build`).** Splitting is where commits get mixed up, and a tidy
history is worth less than a correct one. During an active `build`, `build` owns its per-slice commits.

**`git commit` writes the ENTIRE index, not the paths you just staged.** Anything
staged earlier - a `git mv`, an abandoned `git add` - rides along under a message
that does not describe it. So, every time:

```bash
git diff --cached --name-only     # EXACTLY what the message describes?
```

If not, unstage what does not belong (`git restore --staged <path>`) rather than
writing the message around it. For separate commits use the pathspec form, which
ignores the rest of the index:

```bash
git commit -m "..." -- path/one path/two
```

Never chain `git add A B C && git commit` and assume the commit equals A B C.

**An untrack commit is a distributed deletion.** When the staged set holds
D-status paths that are now gitignored, this commit deletes them from every other
clone on its next pull:

```bash
git diff --cached --name-status \
  | awk '$1=="D"{print $2}' | git check-ignore --stdin
```

Any output: tell the user which paths and that other machines lose them, and
confirm first. `git rm --cached` reads as local and index-only, which is exactly
why this needs saying out loud.

## Phase 4 - Outbound

**Bookkeeping rides with the sync.** Working-note edits that record sync state
(`tasks/` ticks, a station or mirror line in a handoff) are committed and pushed
in the same pass as the pull, seed or publish that produced them. Never leave
them uncommitted, stashed, or for the user to track. A stash made to get a pull
through is popped, resolved, and dropped once its content is in the tree. Report
the outcome, not the accounting.

0. **Changelog.** When the repo keeps a root `CHANGELOG.md`, add what this push
   changes to its newest dated section and commit it with the push, following any
   path-scoped rule the repo has for that file.
0b. **Nothing is pushed that fails the content check** (the user's first
   principle, every push, `develop` included). It runs once. Where
   `sh <skill-dir>/../sanitize/git-hooks/install-git-hooks.sh --check` reports the git hooks
   installed, the `pre-push` hook runs it over the pushed range and nothing more is needed.
   Where that reports a difference, or cannot be run, run the range check by hand:
   `python3 <skill-dir>/../sanitize/scripts/sanitize.py gate --range origin/<branch>..HEAD`.
   A block is fixed before the push, never worked around.
0c. **Security review on changed risk.** A push gets one when its range
   (`git diff --name-only origin/<branch>..HEAD`) changes any of these: a hook, a settings
   or permission file; tooling that scans, sanitizes, seeds, syncs or publishes; a script
   that runs shell commands, reads untrusted input, or handles credentials, permissions or
   outbound data; or instructions that change what an agent is allowed to do. Any other
   range, and one of only `tasks/` and `.md` files that change no such instruction, skips it.
   - A review already done covers the range it examined. First check whether an active or
     archived build ledger records a passing `security` gate at `HEAD` (or at an earlier
     commit with nothing on the list above changed since), or a review report from this
     session that names the commit it examined, with nothing on the list above changed since.
     If so, cite it and do not run a second review.
   - Otherwise (including standalone work outside a build, which needs no build ledger),
     run the `my-security-reviewer` subagent over the unreviewed part of the range once; where
     the subagent is not available, apply `my-security-review-checklist` inline. Fix what
     it finds, then push; the fix itself is not sent back for another review. Commits never
     wait for it: it runs at push time or build closeout only. A branch with no upstream yet
     takes its range from `git merge-base HEAD origin/develop`.
   - Hand over the changed paths, diff range, prior findings and existing check results together.
     Resolve duplicate reports once per root cause. For each finding, record one line in the existing
     closeout response in the form `Security outcome | Important | fixed | regression test passed`.
     Use Critical, Important or Suggestion and fixed, confirmed, known, duplicate, false positive or
     unverified. Name the actual test, prior finding or evidence. A label cannot waive a blocker.
     No findings need no extra message. Do not start another review to fill a report.
1. **Re-fetch immediately before pushing.** Phase 1's fetch is stale. If origin
   moved, loop back to Phase 2 or 3.
2. Push, then verify: `git fetch origin && git status -sb` shows in-sync.
3. **Branch parity.** New commits go to `develop`; `main` moves only from it. Which route
   depends on whether `main` requires a pull request, set by classic protection or by a
   ruleset; check both before choosing:

   ```bash
   gh api repos/{owner}/{repo}/branches/main/protection --jq '.required_pull_request_reviews != null'
   gh api repos/{owner}/{repo}/rules/branches/main --jq 'any(.[]; .type == "pull_request")'
   ```

   A pull request is required when either prints `true`. A 404 from the first means no classic
   protection, not an error; any other failure leaves the answer unknown, so stop and say so.

   **`true` (the house default; protected `main`):** `main` advances by a pull request from
   `develop`, merged with a merge commit, and `develop` then fast-forwards to it.

   ```bash
   gh pr create --base main --head develop --title "<what changed>" --body "<the CHANGELOG lines>"
   gh pr checks <n> --watch                    # only when the repo has required checks
   gh pr merge <n> --merge                     # never --squash or --rebase: develop keeps its commits
   git fetch origin && git merge --ff-only origin/main && git push origin develop
   git fetch origin main:main
   ```

   - The title says what changed. In a repo with a version flow (a root `VERSION`, or a uv
     tool), every pull request into `main` is a release, a patch by default; minor or major only on
     the user's word or when the change's impact calls for it (`repo` skill, `references/standard.md`,
     "The size of a release"). The PR carries that version, and the title names it. Without a version flow, the title
     carries no version number.
   - The title becomes line 3 of the merge commit's message, and `develop`'s fast-forward
     pushes that commit through the repo's message gate. Where the repo has one, check the
     title before `gh pr create` (in the station's repos, write it to a file and run
     `sanitize.py gate --message <file>`). A title the gate refuses leaves `develop` unable to
     follow `main`. Name the skills or areas, not words that describe sensitivity.
   - The merge is part of the push the user directed; a merge the checks block is reported,
     never forced, and `--admin` is never used.
   - Never delete `develop` on merge; protection blocks it, and the repo setting stays off.
   - A feature or story branch is deleted, locally and on origin, as soon as its pull request
     merges: `git fetch --prune`, `git branch -d <branch>` (which refuses an unmerged branch), then
     `git push origin --delete <branch>`. Never `develop` or `main`, and never a branch whose pull
     request is still open. This is a manual step because the repo setting stays off.
   - Never create or push a `v*` tag by hand; the repo's release workflow creates it. The one exception: GitHub will not start jobs on the repo (its Actions amount is used up), where the `repo` skill's `references/standard.md` ("When GitHub will not start jobs") gives the local checks and the tag command.
   - After a release merge in a uv tool, `develop` moves to the next patch's `.dev` version
     (`uv version --bump patch --bump dev`: 0.4.1 to 0.4.2.dev1), committed on `develop`. A repo with a root
     `VERSION` runs `python3 .github/scripts/version.py next` instead (1.0.0 to 1.0.1.dev0, with a new
     `## Unreleased` changelog section). A minor
     or major version is set in the release PR that needs it, under the same rule.
   - A public copy of a repo takes rebase merges, through the publish tooling, never this route.

   **`false` or no protection (`develop == main` by fast-forward):** advance `main`
   **by refspec, never by checkout**:

   ```bash
   git log --oneline origin/main..main         # MUST be empty
   git push origin develop:main                # advances origin, no checkout
   git fetch origin main:main                  # advances the local ref
   ```

   Both refuse a non-fast-forward rather than forcing one, and `fetch <src>:<dst>` also refuses while `dst` is checked out anywhere (git 2.35+).
   **The refusal is what keeps this safe, so never use `git branch -f` or `push --force` to get past it.**

   Read the rejection before routing it: *non-fast-forward* means the trailing branch has its own commits, which is Phase 3.
   Anything else (a pre-receive hook, a protected branch, permissions) is policy rather than divergence, so surface it verbatim and stop.

   Confirm all four refs match with `git rev-parse develop main origin/develop origin/main`.

### Never check out across a commit that deletes tracked files

The checkout restores them (the other branch still tracks them) and the
fast-forward back then deletes them - silently, since newly ignored files never
appear in `git status`. This destroyed 28 files in one routine untrack-and-sync.

Whenever HEAD deletes paths the target branch still tracks: advance by refspec,
and **verify by counting files on disk** (`find <dir> -type f | wc -l`), never by
reading plain `git status`.
[references/untrack-and-checkout.md](references/untrack-and-checkout.md) has the
mechanism, the at-risk query and the recovery.

## Report

After a successful pull, update any tracked doc that records the last sync or pull
state (for a push, include any sync-state doc update before committing in Phase 4
so it rides in the same push and never leaves the working tree dirty afterward). Do
this without asking, and do not mention docs that were already current.

Then report a compact table whose columns are branch, state found, action taken
and final state, with one line for uncommitted work.
A report on a hook or a setting states the repo change and the installed state on the named station separately: a pushed change is not an installed one.

## Not this

General git questions, and in-repo branch work that never touches origin. Phase
3.5 still applies in a single-device repo; the origin-facing phases do not.
Checking a station against `.claude/` is `agent-harness-configs-sync`.
