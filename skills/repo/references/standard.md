# Why each rule

The values are in `../standard.json`; this file gives the reason for each rule id, and what
`baseline` cannot do. The folder layout itself is `layout.md`.

## Layout

- **`layout.root_files`** - `README.md`, `AGENTS.md`, `CLAUDE.md` and `CHANGELOG.md` sit at the
  root, where hosts and harnesses look. `AGENTS.md` holds the agent rules once.
- **`layout.claude_md_pointer`** - `CLAUDE.md` is one line, `@AGENTS.md`, so Claude Code reads
  the same rules every other harness reads and no second copy drifts.
- **`layout.folders`** - a working repo has `docs/` (lasting) and `tasks/` (working notes); see
  `layout.md`. A publish copy holds no `tasks/`: working notes never go public.
- **`layout.retired_names`** (warning) - `docs/kb/` became `kb/`, and a root `SPEC.md` becomes
  `docs/SPEC.md` when the repo is next worked on.
- **`layout.readme_cli_section`** (warning) - a repo with a command-line surface has a README
  section titled "How to drive this repo's CLI", directly after the intro, install and quick
  start, so a person can operate the repo by hand beside the agent that usually runs it. A
  command that install or setup needs also appears in those earlier sections. The surface is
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
  repo, so merging a `develop` PR never tries to remove `develop`. A publish copy takes rebase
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
