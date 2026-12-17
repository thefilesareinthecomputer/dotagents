#!/usr/bin/env python3
"""refcopy - clone other people's repos into ~/dev-reference, keep them disarmed, and file each under a kind.

Usage:
  refcopy [NAME ...] [--add URL [--name NAME] | --update | --dep-audit] [--kind KIND]
          [--allow-unscanned] [--dry-run]

refcopy owns ~/dev-reference and copies nothing out of it. A project that wants the
references reads them in place, or copies them with its own tool.

With no flag it disarms every clone and lists each with its kind (~/dev-reference/kinds.json);
a clone in no kind is named on stderr until --kind KIND files it. With NAMEs it lists
those. --kind KIND with NAMEs files them under KIND.

Every run except --dry-run first disarms every clone in ~/dev-reference, so a clone made
by hand is caught on the next run: every file outside .git loses its execute bits, and
the clone's own git config gets core.hooksPath=/dev/null, so no hook fires, and
core.fileMode=false, so git does not report the removed bits as changes.

--add URL clones a new repo (https:// only) and files it under --kind, which it needs.
--update refreshes the named clones, or all of them, from their upstream's default
branch; a clone already at upstream's HEAD is reported unchanged. The default run never
fetches. Each new clone is made shallow, with no hooks, no LFS download and none of your
own git config, in ~/dev-reference/.incoming/NAME; it is disarmed at once, then scanned
with ClamAV (clamscan, leaving out the clone's own .git), and swapped in only when the
scan is clean. A scan finding, a file past ClamAV's limits (said apart from a finding)
or a failed scan deletes the new clone, names why and fails the run; the clone it would
have replaced stays. A clone a killed run left staged is removed by the next run, which
says so. Without ClamAV nothing is brought in unless --allow-unscanned is given, and the
report then says NOT scanned.

--dep-audit checks the named clones, or all of them, for dependencies with known
vulnerabilities, using osv-scanner (it sends package names and versions to osv.dev only).
The clones are only read; no build script runs. One line per clone; full reports in
~/dev-reference/.dep-audit/. Findings are a result (exit 0); a clone the scanner could
not audit makes the exit 1.

Exit codes: 0 done; 1 a clone could not be added, updated or audited (named on stderr);
2 bad usage, or no readable kinds table (every clone is still disarmed first).
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import urllib.parse
from pathlib import Path, PurePosixPath

# Clones of other people's repos, kept to read (user, 2026-12-08); every run disarms them all (user, 2026-12-09).
REFERENCE_CLONES = "~/dev-reference"
# Each clone's kind (user, 2026-12-09): the table beside the clones, which --kind writes and
# ~/dev-reference's own git tracks (user, 2026-12-13: not tracked in the skills repo). A clone in no
# kind is refused until it is given one (user, 2026-12-13: categorize every repo and place it in the table).
KINDS_FILE = Path(REFERENCE_CLONES).expanduser() / "kinds.json"
NO_TABLE_FIX = 'copy it from a station that has one, or create it as {"kinds": {"KIND": []}} with the kinds you want'


def load_kinds() -> dict[str, tuple[str, ...]]:
    """Read the table; a missing or unreadable table, or a clone named in two kinds, is a CopyError."""
    if not KINDS_FILE.is_file():
        raise CopyError(f"no kinds table at {KINDS_FILE}; {NO_TABLE_FIX}")
    try:
        data = json.loads(KINDS_FILE.read_text(encoding="utf-8"))["kinds"]
        kinds = {kind: tuple(names) for kind, names in data.items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise CopyError(f"{KINDS_FILE} cannot be read ({exc}); restore it with git -C {KINDS_FILE.parent}") from exc
    seen: dict[str, str] = {}
    for kind, names in kinds.items():
        for name in names:
            if name in seen:  # kind_of takes the first kind, so a second listing would be ignored unseen
                raise CopyError(f"{name} is in both {seen[name]} and {kind} in {KINDS_FILE}; keep one")
            seen[name] = kind
    return kinds


KINDS: dict[str, tuple[str, ...]] | None = None  # loaded by main, after every clone is disarmed
DEFAULT_KIND = "misc"
# --add and --update (user, 2026-12-09): a clone lands in this folder beside the clones, on the same
# disk so the swap is a rename, is disarmed the moment it lands, is scanned, and is swapped in only
# when the scan is clean. Only https:// URLs are fetched.
STAGING = ".incoming"
LIMIT_FINDING = "Heuristics.Limits.Exceeded"  # ClamAV's name for a file past its scan limits
ALLOWED_SCHEMES = ("https",)
CLONE_TIMEOUT_S, LS_REMOTE_TIMEOUT_S, SCAN_TIMEOUT_S = 900, 120, 3600

MAX_BYTES, MAX_SOURCE_BYTES = 200_000, 1_600_000


class CopyError(Exception):
    """A repo that cannot be copied; the message says why and what to do."""


# A clone's own config is not trusted (it may have arrived as a copied folder): no file-system
# monitor program, no cache or index refresh written into the clone.
GIT_SAFE = ("-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false", "-c", "core.hooksPath=/dev/null",
            "--no-optional-locks")


def kind_of(repo: str) -> str:
    return next((kind for kind, names in KINDS.items() if repo in names), DEFAULT_KIND)


def has_kind(repo: str) -> bool:
    return any(repo in names for names in KINDS.values())


def no_kind(repo: str) -> str:
    return (f"has no kind in {KINDS_FILE.name}; run again with --kind KIND {repo}, KIND one of "
            f"{', '.join(KINDS)}")


def set_kind(names: list[str], kind: str, dry_run: bool) -> None:
    """File each clone under kind in kinds.json, taking it out of any other kind. A kind not in the
    table is refused: a new kind is the user's to name, added to the file by hand."""
    global KINDS
    data = json.loads(KINDS_FILE.read_text(encoding="utf-8"))
    kinds = data["kinds"]
    if kind not in kinds:
        raise CopyError(f"no kind {kind!r} in {KINDS_FILE}; the kinds are {', '.join(kinds)}. A new kind is "
                        "the user's to name: add it to that file first")
    for name in names:
        for other, members in kinds.items():
            if other != kind and name in members:
                members.remove(name)
        if name not in kinds[kind]:
            kinds[kind].append(name)
        print(f"{name}: kind {kind}" + (" (dry run, not written)" if dry_run else ""))
    if not dry_run:
        KINDS_FILE.write_bytes((json.dumps(data, indent=1) + "\n").encode("utf-8"))
    KINDS = {k: tuple(v) for k, v in kinds.items()}


def disarm(root: Path) -> int:
    """Make a clone kept to read inert: no file in it runs by its own name, no git hook fires (a pull
    included), and the removed execute bits are not changes git reports. Returns how many files lost
    an execute bit. A pull restores the bits of the files it changes; the next run removes them again."""
    if not (root / ".git").is_dir():
        raise CopyError(f"{root} is not a git clone; refcopy disarms only git clones")
    git(root, "config", "--local", "core.hooksPath", "/dev/null")
    git(root, "config", "--local", "core.fileMode", "false")
    count = 0
    for folder, dirs, files in os.walk(root, followlinks=False):
        if Path(folder) == root:
            dirs[:] = [d for d in dirs if d != ".git"]
        for name in files:
            path = Path(folder) / name
            if path.is_symlink():
                continue
            mode = path.stat().st_mode
            if mode & 0o111:
                path.chmod(mode & ~0o111)
                count += 1
    return count


def disarm_all(clones: Path) -> None:
    """Disarm every git clone in the clones folder, whichever repos this run names (2026-12-10: a clone
    made by hand kept 59 runnable files, because each run named other repos and --update skips a clone
    already current). Prints one line per clone that had something to disarm, and names on stderr each
    folder it cannot disarm, so none is passed over unseen (security review, 2026-12-10)."""
    for folder in sorted(p for p in clones.iterdir() if not p.name.startswith(".") and (p.is_dir() or p.is_symlink())):
        if folder.is_symlink():
            print(f"refcopy: {folder.name}: not disarmed, it is a link; replace it with a clone", file=sys.stderr)
        elif (folder / ".git").is_symlink():
            print(f"refcopy: {folder.name}: not disarmed, its .git is a link; re-clone it here", file=sys.stderr)
        elif not (folder / ".git").is_dir():
            print(f"refcopy: {folder.name}: not disarmed, not a git clone; move it out of {clones} or clone it",
                  file=sys.stderr)
        elif count := disarm(folder):
            print(f"{folder.name}: disarmed {count} files")


def without_login(url: str) -> str:
    """An origin URL with any user name and password removed, so a token in it is never copied."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme and parts.hostname and (parts.username or parts.password):
        host = parts.hostname + (f":{parts.port}" if parts.port else "")
        return urllib.parse.urlunsplit(parts._replace(netloc=host))
    return url


def git(root: Path, *args: str) -> str:
    done = subprocess.run(["git", *GIT_SAFE, "-C", str(root), *args], capture_output=True, text=True, timeout=120)
    if done.returncode != 0:
        raise CopyError(f"git {' '.join(args[:2])} failed in {root}: {done.stderr.strip() or 'no message'}")
    return done.stdout


def _fetch_env() -> dict[str, str]:
    """git for a download: no prompt, no LFS download, and none of the user's own git config, where
    a filter or hook would run on the new clone."""
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_TERMINAL_PROMPT="0", GIT_LFS_SKIP_SMUDGE="1", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    return env


def _run(argv: list[str], timeout: float, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    """`argv` in a process group of its own; on a timeout the whole group (git's helpers included)
    is killed and reaped before TimeoutExpired goes on."""
    # procguard: exempt - this is the bounded runner: own process group, a time limit, the group killed on timeout
    proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, env=env, start_new_session=True)
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        with contextlib.suppress(ProcessLookupError):  # the group may have ended on its own
            os.killpg(proc.pid, signal.SIGKILL)
        proc.communicate()
        raise
    return subprocess.CompletedProcess(argv, proc.returncode, out, err)


DEP_AUDIT_DIR = ".dep-audit"  # beside the clones; hidden, so it is never taken for a repo
DEP_AUDIT_TIMEOUT_S = 600
# CVSS score floors, highest first, for the per-clone summary.
SEVERITY_FLOORS = (("critical", 9.0), ("high", 7.0), ("medium", 4.0), ("low", 0.1))


def _severity(score: object) -> str:
    try:
        value = float(score)  # a CVSS score as a string; null or junk is unscored
    except (TypeError, ValueError):
        return "unscored"
    return next((name for name, floor in SEVERITY_FLOORS if value >= floor), "unscored")


def dep_audit(name: str, clones: Path, reports: Path) -> str:
    """Audit one clone's declared dependencies with osv-scanner (user, 2026-12-10) and return its
    summary line; the full JSON report goes to reports/NAME.json. The clone is only read: an empty
    config replaces any osv-scanner.toml it ships and --no-ignore reads past its .gitignore, so it
    cannot hide its own findings; --no-resolve keeps to what its manifests declare (no deps.dev or
    registry lookups); --no-call-analysis=all keeps any build script of it from running (security
    review, 2026-12-10). osv-scanner sends package names and versions to osv.dev only. Raises
    CopyError when it cannot run."""
    exe = shutil.which("osv-scanner")
    if exe is None:
        raise CopyError("osv-scanner is not installed; install it (brew install osv-scanner), then run again")
    with tempfile.TemporaryDirectory(prefix="refcopy-osv-") as tmp:
        config = Path(tmp) / "empty.toml"
        config.write_text("")
        done = _run([exe, "scan", "source", "-r", "--allow-no-lockfiles", "--no-ignore", "--no-resolve",
                     "--no-call-analysis=all", "--config", str(config), "--format", "json", str(clones / name)],
                    DEP_AUDIT_TIMEOUT_S)
    if done.returncode not in (0, 1):  # 1 means it found vulnerabilities
        said = " ".join((done.stderr or done.stdout).strip().splitlines()[-2:])[:300] or "nothing"
        said = "".join(c if c.isprintable() else "?" for c in said)  # its words can quote the clone's paths
        raise CopyError(f"osv-scanner exited {done.returncode}: {said}")
    try:
        results = json.loads(done.stdout).get("results")
    except (ValueError, AttributeError) as exc:
        raise CopyError(f"osv-scanner's JSON could not be read ({exc}); run it by hand on {clones / name}") from None
    if not isinstance(results, list):
        raise CopyError(f"osv-scanner's JSON has no results list; run it by hand on {clones / name}")
    reports.mkdir(exist_ok=True)
    report = reports / f"{name}.json"
    report.write_text(done.stdout)
    if not results:  # osv-scanner lists only sources with findings; its stderr counts what it read
        read = sum(int(n) for n in re.findall(r"and found (\d+) packages?", done.stderr or ""))
        return (f"{name}: no known vulnerabilities in {read} package{'s' if read != 1 else ''}" if read
                else f"{name}: no dependency manifests found")
    packages = [p for r in results for p in r.get("packages") or [] if p.get("vulnerabilities")]
    if not packages:
        count = len(results)
        return f"{name}: no known vulnerabilities in {count} manifest{'s' if count != 1 else ''}"
    levels: dict[str, int] = {}
    for package in packages:
        for group in package.get("groups") or []:
            level = _severity(group.get("max_severity", ""))
            levels[level] = levels.get(level, 0) + 1
    vulns = sum(levels.values())
    order = [name for name, _ in SEVERITY_FLOORS] + ["unscored"]
    split = ", ".join(f"{levels[level]} {level}" for level in order if level in levels)
    return (f"{name}: {vulns} known vulnerabilit{'ies' if vulns != 1 else 'y'} in {len(packages)} "
            f"package{'s' if len(packages) != 1 else ''} ({split}); report: {report}")


def _dep_audit(names: list[str], clones: Path, dry_run: bool) -> int:
    """--dep-audit: audit the named clones, or every clone, one line each; 1 when any audit failed."""
    if not names:
        names = sorted(p.name for p in clones.iterdir()
                       if p.is_dir() and not p.name.startswith(".") and (p / ".git").is_dir())
    for name in names:
        folder = clones / name
        if (name != Path(name).name or not name or name.startswith(".") or folder.is_symlink()
                or not (folder / ".git").is_dir()):
            print(f"refcopy: {name} is not a clone in {clones}; name one of its folders", file=sys.stderr)
            return 2
    failed = 0
    for name in names:
        if dry_run:
            print(f"{name}: would audit with osv-scanner")
            continue
        try:
            print(dep_audit(name, clones, clones / DEP_AUDIT_DIR), flush=True)
        except (CopyError, OSError, subprocess.TimeoutExpired) as exc:
            print(f"refcopy: {name}: {exc}", file=sys.stderr)
            failed += 1
    return 1 if failed else 0


def _fetch(*args: str, timeout: int) -> str:
    # Only the schemes check_url allows may be used, so neither a redirect, an insteadOf rewrite nor a
    # local path can reach another transport.
    protocols = ["-c", "protocol.allow=never"]
    for scheme in ALLOWED_SCHEMES:
        protocols += ["-c", f"protocol.{scheme}.allow=always"]
    done = _run(["git", *GIT_SAFE, *protocols, *args], timeout, _fetch_env())
    if done.returncode != 0:
        raise CopyError(f"git {args[0]} failed: {done.stderr.strip() or 'no message'}")
    return done.stdout


def check_url(url: str) -> None:
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ALLOWED_SCHEMES or not (parts.hostname or parts.scheme == "file"):
        shown = without_login(url) if parts.scheme and parts.hostname else "the URL given"  # never a credential
        raise CopyError(f"{shown} is not an https:// URL; refcopy fetches a repo only from an https:// address, "
                        "such as https://github.com/OWNER/REPO")


def clamav_scan(path: Path) -> tuple[str, str]:
    """ClamAV over `path`: ("clean", ""), ("infected", what it found), ("unscannable", the files past
    ClamAV's limits, when that is all it reported), ("unavailable", why) when clamscan is not
    installed, or ("error", why)."""
    exe = shutil.which("clamscan")
    if exe is None:
        return "unavailable", "ClamAV's clamscan is not installed"
    # A file past ClamAV's size limits is reported as a finding, not passed as clean. The clone's own
    # .git is left out: its packs are compressed objects ClamAV cannot read, a large repo's pack always
    # trips the size limit, and the checked-out files, which are what is read and copied, are scanned.
    # Git never checks out a path named .git, so the pattern can only match git's own folder.
    done = _run([exe, "-r", "-i", "--no-summary", "--alert-exceeds-max=yes", r"--exclude-dir=/\.git$", str(path)],
                SCAN_TIMEOUT_S)
    # clamscan names what it found on stdout, and can exit 2 rather than 1 while doing so.
    found = [line.strip() for line in done.stdout.splitlines() if line.rstrip().endswith(" FOUND")]
    if found:
        # A file past a size limit was not scanned, which is not the same as a finding; still no clean pass.
        limits = all(LIMIT_FINDING in line for line in found)
        return "unscannable" if limits else "infected", "; ".join(found[:5])
    if done.returncode == 0:
        return "clean", ""
    said = [line.strip() for line in (done.stdout + "\n" + done.stderr).splitlines() if line.strip()][-5:]
    return "error", f"clamscan exited {done.returncode}" + (f": {'; '.join(said)}" if said else " and printed nothing")


scan_clone = clamav_scan  # the scanner bring_in calls; tests stand in for it


def plain_name(name: str) -> bool:
    """One folder name a clone can have: not empty, no separator, not `.`, `..` or hidden. `..` passes
    `name == Path(name).name`, and as a staging name it is the clones folder itself."""
    return bool(name) and name == Path(name).name and not name.startswith(".")


def leftovers(folder: Path, name: str, target_exists: bool) -> list[Path]:
    """An old clone a killed swap of `name` left in `folder`, beside a clone in place (never the only
    one): exactly `.NAME.old-<UTC stamp>` as the swap names it, holding a `.git`. Anything else of a
    similar name is left alone."""
    if not target_exists:
        return []
    shape = re.compile(rf"\.{re.escape(name)}\.old-\d{{8}}T\d{{6}}Z")
    return sorted(p for p in folder.iterdir()
                  if shape.fullmatch(p.name) and not p.is_symlink() and (p / ".git").is_dir())


def _remove_staged(staged: Path) -> str:
    """Delete a staged clone (a link only as a link); '' when done, else why not."""
    try:
        if staged.is_symlink() or staged.is_file():
            staged.unlink()
        elif staged.exists():
            shutil.rmtree(staged)
    except OSError as exc:
        return f"it could not be deleted ({exc}): delete {staged} by hand"
    return ""


def bring_in(name: str, url: str, clones: Path, allow_unscanned: bool) -> str:
    """Clone `url` shallow into the staging folder, disarm it, scan it, and on a clean scan swap it in
    as `clones/name`, then remove the clone it replaced. Returns the scan's words. A clone the scan
    rejects is deleted (the user, 2026-12-10: rejects are cleaned up, never left in the staging folder)."""
    if not plain_name(name):
        raise CopyError(f"{name!r} is not one plain folder name, so nothing was staged; name a clone the way it "
                        f"sits directly under {clones}")
    check_url(url)
    staged = clones / STAGING / name
    # A second guard after plain_name: every deletion below is of this path only. normpath folds `..`,
    # which Path keeps, so a name like `..` would leave the staging folder here too.
    if Path(os.path.normpath(staged)).parent != clones / STAGING:
        raise CopyError(f"{staged} is not inside {clones / STAGING}, so nothing was staged or deleted")
    if staged.exists() or staged.is_symlink():  # only a run killed mid-way leaves one; it was never used
        why = _remove_staged(staged)
        if why:
            raise CopyError(f"a clone an interrupted run left staged is in the way and {why}")
        print(f"refcopy: {name}: removed a clone an interrupted run left staged at {staged}", file=sys.stderr)
    # An old clone beside the clone in place is one a run killed after the swap did not get to remove
    # (the user, 2026-12-13: refcopy cleans up after itself, never the user).
    for stray in leftovers(clones, name, (clones / name).exists()):
        try:
            shutil.rmtree(stray) if stray.is_dir() and not stray.is_symlink() else stray.unlink()
        except OSError as exc:
            raise CopyError(f"an old clone a killed run left could not be removed ({exc}): {stray}") from exc
        print(f"refcopy: {name}: removed an old clone a killed run left: {stray}", file=sys.stderr)
    staged.parent.mkdir(parents=True, exist_ok=True)
    try:
        _fetch("clone", "-q", "--depth", "1", "--single-branch", "--no-tags", "--no-recurse-submodules", "--", url,
               str(staged), timeout=CLONE_TIMEOUT_S)
    except (CopyError, subprocess.TimeoutExpired) as exc:
        try:  # a partial clone of ours, never scanned or used
            shutil.rmtree(staged)
        except FileNotFoundError:
            pass
        except OSError as cleanup:
            raise CopyError(f"{exc}; the partial clone at {staged} could not be removed ({cleanup}): delete it by "
                            "hand") from exc
        raise
    try:
        disarm(staged)  # as it lands, before anything reads it
        verdict, detail = scan_clone(staged)
    except BaseException:
        _remove_staged(staged)  # never scanned to the end, so never used; the error itself is raised
        raise
    rejected = {
        "infected": f"the scan found something: {detail}",
        "unscannable": f"a file is past ClamAV's limits and could not be scanned, which is not a finding but is not "
                       f"a clean scan either: {detail}",
        "unavailable": f"{detail}; install ClamAV (`brew install clamav`) or pass --allow-unscanned to bring it in "
                       "without a scan",
    }.get(verdict, f"the scan failed: {detail}")
    if verdict not in ("clean", "unavailable") or (verdict == "unavailable" and not allow_unscanned):
        why = _remove_staged(staged)
        raise CopyError(f"{name} was not brought in, because {rejected}; "
                        + (f"the staged clone was not deleted: {why}" if why else "the staged clone was deleted"))
    scanned = "scanned clean" if verdict == "clean" else "NOT scanned (--allow-unscanned)"
    target, old = clones / name, None
    if target.exists():
        old = clones / f".{name}.old-{dt.datetime.now(dt.timezone.utc):%Y%m%dT%H%M%SZ}"
        target.rename(old)
    try:
        staged.rename(target)
    except OSError as exc:
        if old is None:
            raise CopyError(f"the new clone could not be moved into place ({exc}); it stays at {staged}") from exc
        try:
            old.rename(target)
        except OSError:
            raise CopyError(f"the new clone could not be moved into place ({exc}), and the old one could not be put "
                            f"back: the old clone is at {old} and the new one at {staged}") from exc
        raise CopyError(f"the new clone could not be moved into place ({exc}); the old clone is back and the new "
                        f"one stays at {staged}") from exc
    record_clone(name, target, scanned=verdict == "clean")
    if old is not None:  # the swap is done; the replaced clone is removed, never left for the user
        try:
            shutil.rmtree(old)
        except OSError as exc:
            raise CopyError(f"the new clone is in place at {target}, but the old one could not be removed ({exc}); "
                            f"the next --update of {name} removes it") from exc
    return scanned


def record_clone(name: str, root: Path, scanned: bool) -> None:
    """Pin the clone at the commit just brought in and log it in the table (the user, 2026-12-14:
    "log it in the refcopy table - last scanned and last cloned"): `clones.NAME` holds the commit,
    when it was cloned, and when it was scanned clean (null when brought in with --allow-unscanned).
    The whole table is rewritten with its other sections kept. Another tool may skip its own scan
    of exactly this commit; any other commit of the clone was never scanned."""
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        data = json.loads(KINDS_FILE.read_text(encoding="utf-8"))
        data.setdefault("clones", {})[name] = {"commit": git(root, "rev-parse", "HEAD").strip(),
                                               "cloned": now, "scanned": now if scanned else None}
        KINDS_FILE.write_bytes((json.dumps(data, indent=1) + "\n").encode("utf-8"))
    except (OSError, ValueError) as exc:
        raise CopyError(f"{name} is in place at {root}, but its clone record could not be written to "
                        f"{KINDS_FILE} ({exc}); fix the table, then run --update {name}") from exc


def update_clone(name: str, clones: Path, allow_unscanned: bool, dry_run: bool = False) -> tuple[str, bool]:
    """Refresh `clones/name` from its origin's default branch when upstream has moved. Returns the
    report line and whether the clone changed. With `dry_run`, it only says what it would do."""
    root = clones / name
    url = git(root, "remote", "get-url", "origin").strip()
    check_url(url)  # the clone's own config names it, so it is checked before git is pointed at it
    before = git(root, "log", "-1", "--format=%h %cs").strip()
    listed = _fetch("ls-remote", "--", url, "HEAD", timeout=LS_REMOTE_TIMEOUT_S).split()
    if not listed:
        raise CopyError(f"{without_login(url)} reports no HEAD, so the clone was left as it is")
    if listed[0] == git(root, "rev-parse", "HEAD").strip():
        return f"{name}: unchanged at {before}", False
    if dry_run:
        return f"{name}: would update {before} -> {listed[0][:9]}", False
    scanned = bring_in(name, url, clones, allow_unscanned)
    after = git(root, "log", "-1", "--format=%h %cs").strip()
    return f"{name}: updated {before} -> {after}, {scanned}", True


def all_clones(clones: Path) -> list[str]:
    """Every git clone in the clones folder; a folder that is not one is named and left out."""
    names = []
    for folder in sorted(p for p in clones.iterdir() if p.is_dir() and not p.name.startswith(".")):
        if (folder / ".git").is_dir() and not folder.is_symlink() and not (folder / ".git").is_symlink():
            names.append(folder.name)
        else:
            print(f"refcopy: {folder.name}: skipped, not a git clone", file=sys.stderr)
    return names


def main(argv: list[str] | None = None) -> int:
    title, _usage, *rules = __doc__.strip().split("\n\n")  # argparse prints its own usage line
    parser = argparse.ArgumentParser(prog="refcopy", description=title, epilog="\n\n".join(rules),
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("names", nargs="*", metavar="NAME", help=f"clone folders in {REFERENCE_CLONES} (default: all)")
    parser.add_argument("--dry-run", action="store_true", help="say what would happen; change nothing")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--add", metavar="URL", help=f"clone a new https:// repo into {REFERENCE_CLONES}")
    mode.add_argument("--update", action="store_true", help="refresh the named clones, or all, from upstream")
    mode.add_argument("--dep-audit", action="store_true",
                      help=f"audit the named clones, or all, with osv-scanner (queries osv.dev); reports in "
                           f"{REFERENCE_CLONES}/{DEP_AUDIT_DIR}/")
    parser.add_argument("--name", help="with --add: the clone's folder name (default: the repo's name, lowercased)")
    parser.add_argument("--kind", metavar="KIND", help="file the named clones, or the --add clone, under KIND")
    parser.add_argument("--allow-unscanned", action="store_true",
                        help="with --add or --update: bring a clone in without a scan when ClamAV is not installed")
    args = parser.parse_args(argv)
    if args.name and not args.add:
        parser.error("--name works only with --add")
    if args.allow_unscanned and not (args.add or args.update):
        parser.error("--allow-unscanned works only with --add or --update")
    if args.kind and (args.dep_audit or args.update or not (args.add or args.names)):
        parser.error("--kind files the named clones or the --add clone; name them")
    clones = Path(REFERENCE_CLONES).expanduser().resolve()
    if clones.is_dir() and not args.dry_run:  # every run, whatever it names, leaves no clone armed
        try:
            disarm_all(clones)
        except (CopyError, OSError, subprocess.TimeoutExpired) as exc:
            print(f"refcopy: disarming {clones} failed ({exc}); fix that clone, then run again", file=sys.stderr)
            return 1
    global KINDS
    if KINDS is None:
        try:
            KINDS = load_kinds()
        except CopyError as exc:
            print(f"refcopy: {exc}", file=sys.stderr)
            return 2
    if args.add:
        return _add(args.add, args.name, clones, args)
    if not clones.is_dir():
        print(f"refcopy: {clones} does not exist; clone a repo with --add URL --kind KIND first", file=sys.stderr)
        return 2
    if args.dep_audit:
        return _dep_audit(args.names, clones, args.dry_run)
    for name in args.names:
        if (not plain_name(name) or (clones / name).is_symlink() or (clones / name / ".git").is_symlink()
                or not (clones / name / ".git").is_dir()):
            print(f"refcopy: {name!r} is not a git clone in {clones}; name one folder directly under it",
                  file=sys.stderr)
            return 2
    if args.kind:
        try:
            set_kind(args.names, args.kind, args.dry_run)
        except CopyError as exc:
            print(f"refcopy: {exc}", file=sys.stderr)
            return 2
    names = args.names or all_clones(clones)
    failed = 0
    for name in names:
        try:
            if args.update:
                line, _changed = update_clone(name, clones, args.allow_unscanned, args.dry_run)
                print(line)
            elif has_kind(name):
                print(f"{name}: {kind_of(name)}")
            else:
                print(f"refcopy: {name}: {no_kind(name)}", file=sys.stderr)
        except (CopyError, OSError, subprocess.TimeoutExpired) as exc:
            print(f"refcopy: {name}: {exc}", file=sys.stderr)
            failed += 1
    return 1 if failed else 0


def _add(url: str, name: str | None, clones: Path, args: argparse.Namespace) -> int:
    """--add: bring a new repo into the clones folder (bring_in) and file it under its kind."""
    name = name or PurePosixPath(urllib.parse.urlsplit(url).path).name.removesuffix(".git").lower()
    try:
        if not plain_name(name):
            raise CopyError(f"{name!r} is not a folder name; pass --name with one")
        if (clones / name).exists() or (clones / name).is_symlink():
            raise CopyError(f"{clones / name} is already in {clones}; refresh it with --update {name}")
        if not args.kind and not has_kind(name):
            raise CopyError(no_kind(name).replace(f"--kind KIND {name}", "--add URL --kind KIND"))
        if args.kind and args.kind not in KINDS:  # before the clone, so a wrong kind costs no download
            set_kind([], args.kind, True)
        if args.dry_run:
            check_url(url)
            print(f"{name}: would clone {without_login(url)} into {clones / name}, disarm and scan it")
            return 0
        clones.mkdir(parents=True, exist_ok=True)
        scanned = bring_in(name, url, clones, args.allow_unscanned)
        print(f"{name}: added {git(clones / name, 'log', '-1', '--format=%h %cs').strip()}, {scanned}")
        if args.kind:
            set_kind([name], args.kind, False)
    except (CopyError, OSError, subprocess.TimeoutExpired) as exc:
        print(f"refcopy: {name}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    if sys.platform == "win32":  # the console code page is not UTF-8; a repo's file names can be
        for _stream in (sys.stdout, sys.stderr):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
