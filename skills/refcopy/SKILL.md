---
name: refcopy
description: >-
  Clones other people's repos into ~/dev-reference for reading, keeps every clone disarmed so
  nothing in it runs, and files each under a kind (harness, memory, graph, skills, security and
  the others). --add URL clones, disarms and scans a new repo with ClamAV before it lands;
  --update refreshes clones the same way; --dep-audit checks their dependencies. It copies
  nothing out: a project reads the clones in place or copies them with its own tool. Use when
  the user types /refcopy, optionally with repo names, --add, --update or --kind.
argument-hint: "[NAME ...] [--add URL --kind KIND [--name NAME] | --update | --dep-audit] [--dry-run]"
disable-model-invocation: true
---

# refcopy

`/refcopy` keeps `~/dev-reference`: other people's repos, cloned to read, where nothing is installed, built or run (the folder's own `AGENTS.md`). It is general: the clones serve any project, which reads them in place or copies them with its own tool. `<skill-dir>` below is the folder holding this file.

## Commands

```
python3 <skill-dir>/scripts/refcopy.py [NAME ...]                       # disarm every clone; list each with its kind
python3 <skill-dir>/scripts/refcopy.py --add URL --kind KIND [--name NAME]
python3 <skill-dir>/scripts/refcopy.py [NAME ...] --update
python3 <skill-dir>/scripts/refcopy.py NAME ... --kind KIND             # file clones under a kind
python3 <skill-dir>/scripts/refcopy.py [NAME ...] --dep-audit
```

`--dry-run` says what would happen and changes nothing. `--help` holds every rule.

- **Every run but a dry run disarms every clone first:** execute bits off outside `.git`, and the clone's git config gets `core.hooksPath=/dev/null` and `core.fileMode=false`. A folder it cannot disarm (not a clone, a link, a `.git` that is a link) is named, never skipped silently; a link is never followed.
- **`--add` and `--update`** clone shallow into `~/dev-reference/.incoming/NAME` with no hooks, no LFS and none of the user's git config, disarm at once, scan with ClamAV, and swap in only when clean. A finding or a file past ClamAV's limits deletes the new clone and fails the run; the old clone stays. Without ClamAV nothing comes in unless `--allow-unscanned`, and the report says NOT scanned. https:// only.
- **Kinds** live in `~/dev-reference/kinds.json`, tracked by that folder's own git, not this repo. A clone in no kind is named with the fix (`--kind KIND NAME`); a new kind is the user's to name. With no table a run still disarms every clone, then exits 2 naming how to make one; a clone named in two kinds also exits 2.
- **Clone records** go in the same table's `clones` section: each clone brought in or updated is pinned at that commit, with when it was cloned and when it was scanned clean (null with `--allow-unscanned`). Other tools may trust that one commit as scanned.
- **`--dep-audit`** runs osv-scanner over the clones' manifests (package names and versions go to osv.dev; nothing else leaves the machine) and keeps each report in `~/dev-reference/.dep-audit/`.

| Exit | Meaning | Do |
| --- | --- | --- |
| 0 | done | report the lines |
| 1 | a clone could not be added, updated, disarmed or audited; each named on stderr | report each reason and stop: every reason needs the user |
| 2 | bad usage, a name that is not a clone, an unknown kind, no `~/dev-reference`, or no readable kinds table | fix the call against `--help` once; a second exit 2 goes to the user |

## Adding a repo

Vet it first (who maintains it, licence, what it would run), then `--add URL --kind KIND`. A harness also gets its name and URL in `AGENTS.md`, "Reference architectures".

## Tests

`python3 -m unittest discover -s <skill-dir>/tests`: temporary folders and local file:// upstreams, a few seconds.
