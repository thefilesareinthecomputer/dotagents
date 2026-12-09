# ADR 0004: nuke ships as an installed copy with a layered fallback

Status: Accepted

Decision owner: user

Contributors: .agents

## Context

`nuke` stops every AI process on the machine, and it is most needed when the machine is in a bad state: no working Python, a broken PATH, a repo checkout mid-rebase or gone, an AI session that cannot be opened.
A tool run from the repo, on the first `python3` found, fails in those cases.

## Options considered

1. **Run from the repo checkout, or link a command on PATH into it.** Simple, but it depends on the checkout being intact and on the branch it is on.
2. **A Python-only CLI.** Full reports, but nothing happens when Python is missing or broken.
3. **An installed copy with a POSIX sh launcher and a shell fallback.** More parts, and a stop that still happens when Python does not work.

## Decision

Option 3.

- `scripts/install.sh` writes a real copy, never a link.
  The launcher goes to `~/.local/bin/nuke` and `nuke`, `nuke.py`, `catalog.json`, `fallback.tsv` and a `MANIFEST` of checksums go to `~/.local/share/nuke/`.
  A copy installed with `--prefix` serves a damaged home folder.
- The install is staged beside the target and renamed into place after its checksums match, so an interrupted install leaves the old copy working.
  When a Python is available to check it, it refuses to install while `fallback.tsv` is out of date with `catalog.json`.
  `sync-skills.sh` re-runs it when the installed copy has drifted and the skill's scripts have no uncommitted changes.
- The launcher is POSIX sh and calls system tools by absolute path.
  It tries `--python` or `NUKE_PYTHON`, Homebrew, uv-managed interpreters, the system Python (not on a Mac without the Command Line Tools, where it opens an install dialog) and then PATH, accepting the first that runs Python 3.9 or newer within 5 seconds.
  It runs `nuke.py` with `-I -S`.
- The layers, each running only when the one above cannot:

  | Layer | Runs when | Does |
  |---|---|---|
  | `nuke.py` | a Python passes the probe and the installed files match the manifest | the full stop and report |
  | Shell stop | no Python passes, `nuke.py` or `catalog.json` changed, `nuke.py` exits other than 0, 1, 2, 3 or 130, or `--fallback` | TERM, grace, KILL by name from `fallback.tsv` |
  | Independent check | after a `nuke.py` stop | a separate shell scan; a survivor turns exit 0 or 3 into 1 |
  | Windows last resort | PowerShell cannot start | `taskkill /F /T` over the generated program list; always exits 1 |

- A changed `nuke.py` or `catalog.json` is not run.
  The shell stop runs in its place, so a damaged or edited install still stops processes.
- `fallback.tsv` and the Windows program list are generated from `catalog.json` by `make_fallback.py`, and a test fails when they drift.
- `NUKE_HOME` and `NUKE_PYTHON` change what runs, so the launcher prints a line whenever one is used.

## Consequences

- The installed copy runs whether the repo is mid-rebase, on another branch or absent.
- The shell stop is coarser than `nuke.py`: it matches by name, cannot run `doctor`, `--model-files` or `--catalog`, and does not watch spawned children, outside connections, file writes or persistence changes.
  Its report says so.
- The launcher's check is a second path, so a stop that `nuke.py` reported as clean is still verified.
- A catalog edit has a required follow-up: set `last_updated` and run `make_fallback.py`.
- The Windows path has been built and checked on macOS only.
