---
name: repo
description: The house standard for how a repo is set up, and the tool that holds repos to it - root files and folder layout (docs/, tasks/, kb/), the gitignore baseline, the develop-to-main branch model and its GitHub protection, Dependabot alerts, security updates and weekly dependency updates, secret scanning and CodeQL on public repos. /repo baseline lays out a new repo or brings one to the standard a fix at a time; /repo audit reports setup and contents (open dependency alerts, the offline OSV check, a sanitize sweep) read-only. Use when starting a repo, when asked whether a repo meets the standard or what it is missing, or when a skill needs where docs/, tasks/ and kb/ go. Commit and push rituals are repo-device-sync; malware is /scan; publishing a public copy is the publish tooling.
---

# repo

One standard for every repo: the values in `standard.json`, the reason for each rule in
`references/standard.md`, and the folder layout in `references/layout.md`. Skills that touch
a repo's setup or layout cite these files and do not restate them.

There are two kinds of repo:
- **working** (the default): work happens here, public or private. `develop` is the default
  branch; `main` takes changes only by a pull request from `develop`.
- **publish-copy**: a public copy of a private working repo. `main` only; publishes arrive by
  pull request; Dependabot runs alerts only, and fixes are made in the source repo.

## Commands

`scripts/repo.py`, relative to this file. `PATH` defaults to the current folder.

```
python3 scripts/repo.py audit [PATH] [--kind publish-copy] [--setup-only] [--offline] [--json]
python3 scripts/repo.py baseline [PATH] [--rule RULE] [--public] [--dry-run] [--yes]
python3 scripts/repo.py rules
python3 scripts/tasks_lint.py [PATH] [--days N] [--parked-days N]
```

- **`tasks_lint.py`** holds `tasks/` to the layout's rules: `plan.md` at most 200 lines,
  `handoff.md` at most 60, and every `tasks/SPEC-*.md` with a dated `Status:` line and touched
  within N days (default 7), since a spec there claims it is being built this week. Parking
  is not an exit: every `tasks/backlog/SPEC-*.md` needs a dated `Status:` line, a Status date
  within `--parked-days` (default 30, after which it goes to the user for a ruling) and a
  line in `backlog.md`. Each finding names its next step. Exit 0 clean, 1 findings, 2 usage or git error. `notes` and
  `wrap-up` run it at session end.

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
`baseline` cannot fix (a CodeQL merge gate, the OSV lane being off) is set by hand;
`references/standard.md` says how. The warnings `layout.readme_cli_section` and `layout.retired_names` are also ones `baseline` cannot fix: the README section is written by hand, and `references/standard.md` says what goes in it. A `content.sanitize` warning needs judgment: test
fixtures hold secret shapes on purpose, so read the findings before calling one a leak.
The `uv.*` rules apply only to a uv tool (a root `pyproject.toml` with `[project.scripts]`, and
`uv.lock` or `[tool.uv]`). `baseline` fixes none of them: the lock, the pins, the version and the
CI are the repo's own, and `references/standard.md` ("uv tools") says what each needs.

## Changing the standard

Edit the value in `standard.json`, set its `last_updated` to that day, and update the rule's
reason in `references/standard.md`. The tests check that the template agrees with it.
