# nuke

`nuke` stops every AI process on the machine at once.
That covers agent CLIs, AI desktop apps, local model servers and runners, and their children.
It is a standalone command for a plain terminal, so it works when no AI session can be opened.
The `/nuke` skill runs the same command from inside a session.

## Install

macOS and Linux:

```
sh ~/.agents/skills/nuke/scripts/install.sh
```

- This writes a real copy, not a link: `~/.local/bin/nuke` and `~/.local/share/nuke/`.
- The copy keeps working if this repo is mid-rebase, on another branch, or gone.
- `install.sh --check` reports drift from the repo, `--dry-run` says what it would write, `--uninstall` removes the copy, and `--prefix DIR` installs somewhere else.
- It refuses to install when `fallback.tsv` is out of date with the catalog (see the last section).
- The installer lives in the repo. Without the repo, remove `~/.local/bin/nuke` and `~/.local/share/nuke/` by hand to uninstall.
- `sync-skills.sh` re-runs the installer whenever the installed copy has drifted and `skills/nuke/scripts` has no uncommitted changes.

For a copy that also survives a damaged home folder, install system-wide yourself:

```
sudo sh ~/.agents/skills/nuke/scripts/install.sh --prefix /usr/local
```

The installer never runs `sudo` on its own.

Windows (not yet run on Windows; built and checked on macOS only):

```
powershell -ExecutionPolicy Bypass -File <repo>\skills\nuke\scripts\install.ps1 -AddToPath
```

This writes `%LOCALAPPDATA%\nuke\`. `<repo>` is wherever this repository is checked out.
With `-AddToPath`, terminals started after you sign out and back in find `nuke`. Without it, the user PATH is unchanged; run `nuke.cmd` by its full path.
On Windows the launcher looks for Python in this order: `--python` or `NUKE_PYTHON`, `py -3`, `%LOCALAPPDATA%\Programs\Python`, uv, then `python` and `python3` on PATH (skipping Store aliases).
`-Check`, `-DryRun`, `-Uninstall` and `-Dest DIR` work like their `install.sh` counterparts.

## When things are broken

| Problem | What to run |
|---|---|
| `nuke` is not found | `~/.local/bin/nuke`, by its full path |
| PATH is broken | the same; the launcher calls system tools by absolute path |
| Python is broken or missing | `nuke` falls back to the shell stop on its own |
| Python runs but nuke misbehaves | `nuke --fallback` |
| A specific Python should be used | `nuke --python /path/to/python3`, or set `NUKE_PYTHON` |
| The installed copy is damaged | the launcher warns; a changed `nuke.py` or `catalog.json` is not run, and the shell stop runs instead; `install.sh` repairs it |
| The files live somewhere else | set `NUKE_HOME` to the folder holding `fallback.tsv` |

## Commands

`nuke help` prints the full reference. The common ones:

| Command | Does |
|---|---|
| `nuke` | stop every AI process now (on a terminal, the calling session stops last) |
| `nuke list` | show what is running; on a terminal, pick what to stop |
| `nuke only X` / `nuke except X` | stop just these, or all but these (a pid or a name `list` shows) |
| `nuke verify` | read-only: what is still running |
| `nuke doctor` | catalog age, install state, needed tools, unlisted AI tools |
| `--freeze` | stop everything first, then kill: no final seconds |
| `--dry-run`, `--json` | preview without signaling; machine-readable output |
| `--spare X`, `--spare-caller` | keep a process, or the calling session (the agent that ran nuke), up |
| `--include-caller` | without a terminal, stop the calling session too, last |
| `--grace SECONDS` | time between TERM and KILL (default 3, at most 60) |
| `--model-files` | also stop processes found only because they hold a model file open |

Launcher flags: `--fallback` uses the shell stop, `--no-verify` skips the independent check, and `--python PATH` names an interpreter.
The shell stop refuses `doctor`, `--model-files` and `--catalog`, which need `nuke.py`. The PowerShell stop runs `--freeze` as an immediate end.

## How it runs

| Layer | Runs when | Does |
|---|---|---|
| Python (`nuke.py`) | a Python 3.9+ passes a 5-second check | the full stop and report |
| Shell stop | no working Python, a changed `nuke.py` or `catalog.json`, `nuke.py` failing (exit 4 or a crash), or `--fallback` | TERM, grace, KILL by name from `fallback.tsv` |
| Independent check | after a Python stop (`nuke`, `only`, `except`); not with `--no-verify`, `--dry-run`, `--include-caller` or `--catalog` | a separate shell scan lists anything still running, and turns exit 0 or 3 into 1 |
| Windows last resort | PowerShell cannot start | `taskkill /F /T` for each listed program; only for `nuke`, `nuke all`, `--no-input` and `--freeze`, and it always exits 1 because it cannot check the result |

The launcher checks each Python by running `-I -c` with a version test under a 5-second limit.

The launcher tries Python in this order, running each in isolated mode (`-I`):

1. `--python` or `NUKE_PYTHON`
2. Homebrew
3. uv-managed interpreters
4. the system Python (skipped on a Mac without the Command Line Tools, where it opens an install dialog)
5. `python3` and `python` on PATH

The shell stop does not watch for spawned children, outside connections, file writes or persistence changes, and its report says so.

## What nuke can read and do

nuke runs as the user who started it. It never uses `sudo` and has no network code.

What it reads:

- **The process table.** It keeps id, parent, group, owner, state, elapsed time, memory, executable path and command line.
  - It never keeps environment variables. On macOS the reader cuts the kernel's argument buffer after the arguments and discards the rest unread. On Linux `/proc/<pid>/environ` is never opened.
  - On macOS without root, other users' command lines are not readable, so those processes are matched by executable path only. nuke could not signal them anyway.
- **Network and files, for the processes it is stopping.** It sees open network connections and files opened for writing, through `lsof` (`netstat` on Windows).
- **Login persistence.** It reads a SHA-256 digest of the LaunchAgents, systemd user units, shell startup files, SSH files and agent configs before and after the stop, and on Windows the Run keys and Startup folders. It keeps only the path and whether it changed.
- **launchd**, for a process that came back: its job label and plist path.

What it does:

- It signals only the processes it planned (TERM, STOP, KILL), plus their children, and children they spawn during the stop.
- The operating system limits this to the user's own processes. Another user's process is reported as not permitted.
- It unloads a user launchd job only when that job brought a stopped process back, and it prints the command that restores it. `--no-unload` turns this off.
- It never writes, moves or deletes a file, never edits a config, and never restarts anything.
- It never touches pid 0 or 1, itself, or the calling session when `--spare-caller` is given.
- A process that exits on TERM frees its pid for reuse, so every later KILL first checks that the pid still names the planned program. On Windows the check uses the process start time.
- Windows system tools (`taskkill`, `netstat`, `powershell`) are called by their System32 path, never by bare name.
- `NUKE_HOME` and `NUKE_PYTHON` change what runs, so the launcher prints a line whenever one is used.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | all stopped, nothing flagged (`verify`: nothing running) |
| 1 | something survived, was not permitted, or could not be checked (`verify`: something is running) |
| 2 | usage error |
| 3 | all stopped, but activity during shutdown was flagged |
| 4 | nuke could not take its normal path; the message says what was signaled |

## Changing the catalog

`scripts/catalog.json` lists what counts as an AI process. Paths here are relative to this folder.

After editing it, set its `last_updated` to that day and run `python3 scripts/make_fallback.py`.
This regenerates `fallback.tsv` and the Windows exe list in `nuke.cmd`.
Until you do, `install.sh` refuses to install and the tests fail. Run both commands from this folder; the tests are `python3 -m unittest discover -s tests`.
