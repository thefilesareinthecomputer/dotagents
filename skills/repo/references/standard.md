# Why each rule

The values are in `../standard.json`; this file gives the reason for each rule id, and what
`baseline` cannot do. The folder layout itself is `layout.md`.

## Layout

- **`layout.root_files`** - `README.md`, `AGENTS.md`, `CLAUDE.md` and `CHANGELOG.md` sit at the
  root, where hosts and harnesses look. `AGENTS.md` holds the agent rules once.
- **`layout.claude_md_pointer`** - `CLAUDE.md` is one line, `@AGENTS.md`, so Claude Code reads
  the same rules every other harness reads and no second copy drifts.
- **`layout.folder_claude_md`** - a folder with its own `AGENTS.md` (folder rules, such as
  `tasks/AGENTS.md`) has a `CLAUDE.md` beside it that is only `@AGENTS.md`, for the same reason.
  Folders named `fixtures`, `fixture`, `templates`, `template` or `node_modules`, or starting with
  `fixture-`, hold data, not the repo's rules, and are left out. A `CLAUDE.md` that is a link to
  its sibling `AGENTS.md` also counts. `baseline` writes a missing pointer and
  never overwrites a `CLAUDE.md` that says more; that one is moved into `AGENTS.md` by hand.
- **`layout.folders`** - a working repo has `docs/` (lasting) and `tasks/` (working notes); see
  `layout.md`. A publish copy holds no `tasks/`: working notes never go public.
- **`layout.retired_names`** (warning) - `docs/kb/` became `kb/`, and a root `SPEC.md` becomes
  `docs/SPEC.md` when the repo is next worked on.
- **`layout.readme_cli_section`** (warning) - a repo with a command-line surface has the README
  section in `../../../lib/standards/readme-rules.md` (R3.1 and R3.2 are what this rule checks). The surface is
  found from tracked files outside tests and fixtures: console scripts in `pyproject.toml`, a
  `bin` entry in `package.json`, a program under a root `bin/`, or a Python file under a
  `scripts/` folder (or named `cli.py` or `__main__.py`) that builds an argument parser. That
  search is a heuristic, which is why the rule warns. `baseline` does not write the section:
  what a person runs by hand is the repo's own knowledge. The headings allowed before the
  section, at its own heading level, are the `may_precede` list in `standard.json`, matched as
  substrings, and the title is matched without regard to case or apostrophe style.

## Ignore rules

- **`gitignore.baseline`** - secrets (`.env*`, local settings), agent mail (`.claude/inbox/`),
  generated graphs (`.kg/`) and caches never enter git. In a public repo, `tasks/` and the
  archive folders are ignored too. The audit asks `git check-ignore` about sample paths, so any
  pattern that ignores them passes.

## Branches

- **`github.default_branch`** - `develop` in a working repo. Dependabot opens security PRs
  against the default branch, so they land where work happens and reach `main` by the normal
  PR. A publish copy defaults to `main`, which is what visitors should see.
- **`github.protect_main`** - `main` takes changes only by a pull request, admins included,
  with no force-push and no deletion. Merges from `develop` use a merge commit so `develop`
  keeps its history and fast-forwards after; the route is `repo-device-sync` step 3.
- **`github.protect_develop`** - `develop` refuses force-push and deletion; work is pushed to it
  directly.
- **`github.merge_settings`** - merge commits on and "delete branch on merge" off in a working
  repo, so merging a `develop` PR never tries to remove `develop`. A merged feature or story branch
  is deleted by hand instead, locally and on origin (`repo-device-sync`, branch parity). A publish copy takes rebase
  merges only: a rebase keeps the locally made publish commit's author, while a squash or merge
  commit is authored by GitHub under the account's profile name, which can be a real name.

## Security

- **`github.dependabot_alerts`** - on in every repo. In a repo that publishes a copy, every open
  alert is resolved before a publish, and the publish step refuses while one is open.
- **`github.security_updates`** - on in a working repo, so a fix arrives as a PR. Off in a
  publish copy: fixes are made in the source repo and published.
- **`dependabot.config`** - a working repo's `.github/dependabot.yml` has one entry per
  ecosystem it uses, weekly, with a 7-day cooldown before a new release is adopted (security
  updates skip it), minor and patch updates grouped so majors arrive one per package, and
  security fixes grouped. Test fixtures and archives are left out. A publish copy has none.
  `baseline` generates the file from the repo's manifests.
- **Tested bumps and releases** (checked by hand). Updates are tested and staged on `develop`
  and reach `main` with the next release PR; a blocking one (a security fix, broken CI or a
  broken build) goes first. A bump counts as tested when CI ran the real code path that uses it;
  where the tests fake that dependency, run the real behavior by hand before the release and note
  it in the release PR. Each repo names those dependencies in its CONTRIBUTING. While updates wait
  on `develop`, cut a release at least monthly, and give every shipped bump a CHANGELOG line.
- **`github.secret_scanning`** - public repos scan for secrets and refuse a push that holds one.
- **`github.codeql`** - public repos run CodeQL on every pull request to `main`, and its
  findings block the merge. `baseline` turns on the default setup; the merge gate is set by hand:
  a ruleset on `main` with a "Require code scanning results" rule for CodeQL.
  Private repos are outside this rule.

## uv tools

These apply to a uv tool: a root `pyproject.toml` with `[project.scripts]`, and `uv.lock` or a
`[tool.uv]` table. `uv tool install` ignores `uv.lock` and resolves the newest version of every
dependency, so the lock reaches an install only through a committed constraints file passed with
`-c`. `baseline` writes none of these files: the versions and the CI are the repo's own.

- **`uv.lock`** - the lock is committed, the record the pins come from.
- **`uv.constraints`** - `constraints.txt` is committed and equals the lock's run-time export (the
  `export` command in `standard.json`; `--no-dev` keeps a dev-only bump from making it stale,
  `--no-hashes` because `uv tool install -c` does not check hashes in a constraints file). The
  audit compares them with `uv export --frozen`, which reads the lock as it is, writes nothing and
  needs no network; with no `uv` installed the rule is `unchecked`.
- **`uv.version_source`** - the version lives only in `pyproject.toml`; code reads it with
  `importlib.metadata`. A hardcoded `__version__` drifts from the tag.
- **`uv.required_version`** - `[tool.uv] required-version` names the uv the repo uses, so no lock
  is written by another one.
- **`uv.ci_pin`** (warning) - each `astral-sh/setup-uv` step sets `version:` within that range.
- **`uv.ci_constraints`** (warning) - CI refuses a pull request whose `constraints.txt` differs from
  the lock's export. The audit finds a workflow that runs `uv export` and names the file.
- **`uv.release_job`** (warning) - after a merge to `main`, CI tags `v<version>` and publishes a
  release; that workflow has no `paths-ignore`, so a docs-only release is tagged too.
- **CI triggers** (design rule, checked by hand when a workflow is written or changed) - a push to `develop` starts no workflow run. Tests and checks run on a pull request into `main`, the tag job runs after the merge, and everything else is run locally. Open the release PR once `develop` holds the release, since each push to `develop` while it is open re-runs its checks. A workflow that deploys `develop` to a dev environment is the exception.
- **Release write scope** (design rule, checked by hand when a release workflow is written or
  changed) - every job sets `permissions:`, or the workflow sets them at the top. The job that holds
  `contents: write` runs none of the repo's code: no `actions/checkout` and no local `uses: ./`.
  A read-only job checks out, builds and tests, and hands the result on as an artifact; the write
  job downloads it and publishes by API (`gh release create --target`).
- **`github.release_tags`** (every working repo with a `v*` tag) - installs and updates trust the
  tag, so a tag ruleset on `refs/tags/v*` blocks deletion, update and force-update with no bypass
  actors. `baseline` adds the ruleset in `standard.json`.
- **`github.release_tag_creation`** (a working repo with a `v*` tag, owned by an organization) -
  only GitHub Actions creates a `v*` tag: a second tag ruleset on `refs/tags/v*` holds the
  `creation` rule, with the GitHub Actions app (`gh api apps/github-actions`) as its one bypass.
  It is separate from `github.release_tags` because a bypass covers every rule in its ruleset.
  On a repo a personal account owns, GitHub refuses the Actions app as a bypass (HTTP 422), so the
  rule does not apply there: the release job still creates each tag after the tests pass, any
  account with push access can also create one, and `github.release_tags` keeps every tag from
  being moved or deleted.
- **`uv.dev_version`** - checked only with `develop` checked out: its version is a `.dev` release,
  so a test build is never mistaken for the release. After each release `develop` moves to the
  next patch's `.dev` (`uv version --bump patch --bump dev`: 0.4.1 to 0.4.2.dev1), which presumes
  nothing about the next release. The release PR sets the number (the size rule is under
  "The release PR" below): from 0.4.2.dev1, `uv version --bump stable` gives the patch
  release 0.4.2, `--bump minor` 0.5.0 and `--bump major` 1.0.0. `--bump patch` on a `.dev`
  version skips a patch (0.4.3), so a patch release never uses it.
- **`uv.readme_lanes`** (warning) - the README installs from a tag with `-c constraints.txt` and
  never with `-e`, per `../../../lib/standards/readme-rules.md` R5.

`develop` as the default branch and merge commits for releases are `github.default_branch` and
`github.merge_settings`. The local install lane writes the tagged `constraints.txt` to a fresh
`mktemp` file and chains every step with `&&`, so a failed step never installs without the pins. The rest of the uv tools procedure (the release PR's version bump, a
hotfix lane, installs, updates and rollbacks, `uv run` while developing) is the repo's own
README and CONTRIBUTING content, which the audit does not read beyond `uv.readme_lanes`.

## Versions for every other working repo

A working repo that is not a uv tool keeps the same release flow with a root `VERSION` file.
`baseline --rule version.file` lays it out from `template/release/`: `VERSION`, `.github/scripts/version.py` and `.github/workflows/release.yml`.

- **`version.file`** (warning) - a root `VERSION` holds the version, `X.Y.Z` or `X.Y.Z.devN`.
- **`version.dev_version`** - checked only with `develop` checked out: its version is a dev release. After each release, `version.py next` moves `develop` to the next patch's `.dev0` and opens a `## Unreleased` changelog section.
- **`version.release_job`** (warning) - after a merge to `main`, CI tags `v<version>` and publishes a release, with no `paths-ignore`.
- **CI triggers** - as for a uv tool above: a push to `develop` starts no workflow run.
- **The release PR** runs `version.py release`, which sets the final number and names the changelog section after it. CI refuses a pull request into `main` whose version is not final, higher than `main`'s, and named by a `## <version>` section; `main`'s protection requires that check. `github.release_tags` then keeps each tag from moving.
- **When GitHub will not start jobs** (a private repo whose included Actions amount is used up; the refused job's annotation says so) - the release does not wait for the billing cycle. Run the refused checks locally (`version.py check` against `main`'s `VERSION`, and the tests) and show the user the results. Where `main` requires the refused check and its protection includes admins, the merge stays blocked for everyone: the user raises the Actions budget, or removes the required check, merges and restores it. The agent never passes `--admin`, never edits protection or a ruleset, and never pushes to `main`. After the merge, confirm `VERSION` at the merge commit is the final version and that no `v<version>` tag exists, then create the tag with the workflow's own command: `gh release create v<version> --target <the merge commit> --title v<version> --generate-notes`. On a repo with `github.release_tag_creation` the ruleset refuses that command: report it and wait for Actions. Say in the release PR that the checks ran locally. This is the one case where a `v*` tag is made by hand, and it holds for a uv tool too.
- **The size of a release** is a patch by default, in a uv tool too. It is a minor or a major only when the user says so, or when the change's impact plainly calls for it: a removed or changed interface that callers rely on is a major, a new capability callers can use is a minor. The release PR names the size and, for anything above a patch, why. A `.dev` on `develop` already past the next patch decides the size unasked, so both `dev_version` rules warn on it.

## Contents (audit only)

- **`content.dependabot_open`** - no open Dependabot alert. GitHub reads the repo's lockfiles,
  so transitive dependencies count. An open alert is fixed in the repo, and blocks a publish.
- **`content.osv_offline`** - local-security's offline OSV check, which includes malicious-package
  advisories, finds no known vulnerable dependency. It runs only where local-security's
  dependency lane covers the repo: add the repo's folder to `[deps] roots` in
  local-security's config, then run `local-security signatures update` to fetch the databases
  (that fetch is the user's call, since it adds a download). Only exit 1 of `scan deps` is a
  finding and only exit 0 is clean; any other exit (not covered, no lockfile, stale databases, a
  timeout, an interrupt) leaves the rule unchecked, with the exit code and local-security's reason.
- **`content.sanitize`** - the station's sanitize gate, at its review tier, over every tracked
  file. A finding warns rather than drifts, because test fixtures hold secret and identifier
  shapes on purpose; read each before calling it a leak.
- Malware is outside `audit`: `/scan` checks any file or folder on its own.
