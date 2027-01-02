---
name: repo
description: >-
  Checks repository setup and safely pulls Git updates. Use before ANY upstream currency
  check or pull, even a quick check for changes from another machine. Covers one or several
  repos, behind or diverged branches, and fetch-only status requests. Use for missing public
  repo security checks, secret scanning, CodeQL, Dependabot, layout, branch protection,
  release policy, new repos, /repo audit or /repo baseline. Git explanations, PR reviews
  and software upgrades are separate. Commits, pushes and releases belong to wrap-up.
---

# repo

Purpose: Maintain repository standards and bring in remote work safely.
Radius: Audit and currency checks report only. Pull can fetch and fast-forward the selected
repos. Baseline changes only approved setup. Stop on unsafe or unknown state. Never push.

One standard for every repo: the values in `standard.json`, the reason for each rule in
`references/standard.md`, and the folder layout in `references/layout.md`. Skills that touch
a repo's setup or layout cite these files and do not restate them.

There are two kinds of repo:
- **working** (the default): work happens here, public or private. `develop` is the default
  branch; `main` takes changes only by a pull request from `develop`.
- **publish-copy**: a public copy of a private working repo. `main` only; publishes arrive by
  pull request; Dependabot runs alerts only, and fixes are made in the source repo.

## /repo pull [PATH ...]

For each selected working tree independently (current repo by default), follow
[safe inbound sync](references/pull.md). Resolve named repos to unambiguous paths.
A request to check for updates stops after inspection. Report each result, including
skipped or blocked repos. Never broaden the set or claim success for a partial pull.

## Setup and audit commands

`scripts/repo.py`, relative to this file. `PATH` defaults to the current folder.

```
python3 scripts/repo.py audit [PATH] [--kind publish-copy] [--setup-only] [--offline] [--json]
python3 scripts/repo.py baseline [PATH] [--rule RULE] [--public] [--dry-run] [--yes]
python3 scripts/repo.py rules
python3 scripts/tasks_lint.py [PATH] [--days N] [--parked-days N]
```

- **`tasks_lint.py`** checks plan and handoff budgets (200 and 60 lines) and dated
  spec statuses. Active specs, including pending sign-off, age after 7 untouched days.
  Parked specs need a backlog link and a status date within 30 days. Exit 0 clean,
  1 actionable findings, 2 usage or Git error. Share the result across closeout.

- **`audit`** is read-only. It checks the setup rules, then the contents: open Dependabot
  alerts (GitHub reads the lockfiles, so transitive dependencies count), local-security's
  offline OSV check when its dependency lane covers the repo, and the sanitize gate over the
  tracked files. Each rule reports `pass`, `drift`, `warn`, `unchecked` or `n/a`. Exit 0 all
  pass or the only non-pass results are warnings, 1 drift, 4 something unchecked, 2 usage error. `--setup-only` skips the contents.
- **`baseline`** on a folder that is not a git repo yet copies `template/` into it (never
  overwriting) and prints the next steps. On a repo, it walks each drift and asks before each
  fix; without a terminal it fixes one `--rule` and needs `--yes`, which an agent passes only
  when the user said to apply that rule. Files are created when missing and never
  overwritten; `.gitignore` is only appended to. Each GitHub setting change is the user's call.
- Malware is `/scan`'s job: run it on the repo on its own.

## Reading the audit

Report each `drift` and `warn` with its rule id, its detail and the `baseline --rule` that
fixes it. An `unchecked` rule is reported as not checked, never as passing. A drift that
`baseline` cannot fix (required CI checks on main, a CodeQL merge gate, the OSV lane being off) is set by hand;
`references/standard.md` says how. The warnings `layout.readme_cli_section` and `layout.retired_names` are also ones `baseline` cannot fix: the README section is written by hand, and `references/standard.md` says what goes in it. A `content.sanitize` warning needs judgment: test
fixtures hold secret shapes on purpose, so read the findings before calling one a leak.
The `uv.*` rules apply only to a uv tool (a root `pyproject.toml` with `[project.scripts]`, and
`uv.lock` or `[tool.uv]`). `baseline` fixes none of them: the lock, the pins, the version and the
CI are the repo's own, and `references/standard.md` ("uv tools") says what each needs.

## Changing the standard

Edit the value in `standard.json`, set its `last_updated` to that day, and update the rule's
reason in `references/standard.md`. The tests check that the template agrees with it.
