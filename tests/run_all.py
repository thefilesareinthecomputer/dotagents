#!/usr/bin/env python3
"""Run every test suite in this repo and report each one's result and wall time.

Examples:
    python3 tests/run_all.py                 # every suite, in parallel
    python3 tests/run_all.py --serial        # one at a time, for timing; marks suites over 60 s
    python3 tests/run_all.py --only kg       # suites whose name contains "kg"
    python3 tests/run_all.py --only tests    # exactly the suite named "tests" (an exact name wins)
    python3 tests/run_all.py --failures-only # only what failed; full output to a log it names
    python3 tests/run_all.py --list          # print the suites and how each runs

A suite is every folder named `tests` (found at any depth, never inside another suite's
`tests` folder), plus each file in `tests/station-hooks/`. A suite's name is its path
relative to the repo root. Exit 0 when no suite failed, 1 when any did, 2 on a usage error.
A folder that finds no tests fails: an empty suite proves nothing.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "hooks"))
import procguard  # noqa: E402

# `evals` holds eval corpora and fixtures, whose `tests` folders are material, never a suite.
PRUNE_NAMES = {".git", "skills-archive", "hooks-archive", "agents-archive", "_archive", "__archive", "node_modules", ".venv",
               "__pycache__", "evals"}
STATION_HOOKS = "tests/station-hooks"
# Suites that are not unittest folders: name -> (argv relative to the suite folder, cwd).
SCRIPT_SUITES = {
    "skills/agent-mail/tests": (["bash", "run.sh"], "."),
}
# uv projects run by their own .venv's pytest: suite name -> project folder. None today.
PYTEST_SUITES: dict[str, str] = {}
BUDGET_S = 60.0
TAIL_LINES = 30
NAMED_MAX = 50


class Suite:
    def __init__(self, name: str, argv: list[str], cwd: Path, missing: str = ""):
        self.name, self.argv, self.cwd, self.missing = name, argv, cwd, missing
        self.status, self.seconds, self.reason, self.output = "", 0.0, "", ""


def ignored_dirs(root: Path) -> set[str]:
    """The folders git ignores under `root` (relative, no trailing slash): a
    copy of the repo inside one, such as a conference bundle, is never a
    suite. Empty when `root` is not a git work tree."""
    try:
        r = subprocess.run(["git", "-C", str(root), "ls-files", "--others", "--ignored",
                            "--exclude-standard", "--directory"],
                           capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return set()
    return {ln.rstrip("/") for ln in r.stdout.splitlines() if ln.endswith("/")} if r.returncode == 0 else set()


def discover(root: Path) -> list[Suite]:
    """Every suite under `root`, sorted by name; folders git ignores are skipped."""
    suites = []
    ignored = ignored_dirs(root)
    for dirpath, dirnames, _ in os.walk(root):
        here = Path(dirpath)
        rel = here.relative_to(root).as_posix()

        def child(d: str) -> str:
            return d if rel == "." else f"{rel}/{d}"

        dirnames[:] = sorted(d for d in dirnames if d not in PRUNE_NAMES and child(d) not in ignored)
        if here.name != "tests" or here == root:
            continue
        dirnames[:] = []    # a suite's own subfolders are fixtures, never suites
        suites.append(folder_suite(root, rel))
        if rel == "tests":
            hooks_dir = root / STATION_HOOKS
            for f in sorted(hooks_dir.glob("test-*")) if hooks_dir.is_dir() else []:
                if f.suffix == ".sh":
                    suites.append(Suite(f"{STATION_HOOKS}/{f.name}", ["bash", str(f)], root))
                elif f.suffix == ".py":
                    suites.append(Suite(f"{STATION_HOOKS}/{f.name}", [sys.executable, str(f)], root))
    return sorted(suites, key=lambda s: s.name)


def folder_suite(root: Path, rel: str) -> Suite:
    folder = root / rel
    if rel in SCRIPT_SUITES:
        argv, cwd = SCRIPT_SUITES[rel]
        return Suite(rel, list(argv), (folder / cwd).resolve())
    if rel in PYTEST_SUITES:
        project = root / PYTEST_SUITES[rel]
        python = project / ".venv" / "bin" / "python"
        missing = "" if python.is_file() else f"{python.relative_to(root)} not found; run `uv sync` in {project.relative_to(root)}/"
        return Suite(rel, [str(python), "-m", "pytest", "-q", "-p", "no:cacheprovider"], project, missing)
    return Suite(rel, [sys.executable, "-m", "unittest", "discover", "-s", str(folder), "-t", str(folder),
                       "-p", "test*.py"], root)


# Descending full-run timings for the long suites. Keep discovery, --list and
# serial runs deterministic. Unmeasured suites keep their discovery order.
LONG_SUITES = ("agent-review", "skill-design", "nuke", "agent-conference", "sanitize",
               "build", "compress-media", "scan", "agent-harness-configs-sync",
               "cli-design", "agent-team", "frontend-aesthetics")


def worker_count(cpus: int, load: float | None) -> int:
    """Use up to two extra workers on lightly loaded machines, capped at six."""
    base = max(1, cpus // 2)
    if cpus >= 8 and load is not None and load <= cpus / 4:
        return max(base, min(6, base + 2))
    return base


def default_jobs() -> int:
    try:
        load = os.getloadavg()[0]
    except (AttributeError, OSError):
        load = None  # No load estimate, keep the half-CPU default.
    return worker_count(os.cpu_count() or 2, load)


def schedule(suites: list[Suite]) -> list[Suite]:
    rank = {f"skills/{name}/tests": i for i, name in enumerate(LONG_SUITES)}
    return sorted(suites, key=lambda s: rank.get(s.name, len(rank)))


def select(suites: list[Suite], text: str) -> list[Suite]:
    """The suite named exactly `text`, else every suite whose name contains it."""
    exact = [s for s in suites if s.name == text.rstrip("/")]
    return exact or [s for s in suites if text in s.name]


def is_unittest(s: Suite) -> bool:
    return s.argv[1:4] == ["-m", "unittest", "discover"]


def run_suite(s: Suite, timeout: float, skip_missing: bool) -> Suite:
    if s.missing:
        s.status, s.reason = ("SKIP" if skip_missing else "FAIL"), s.missing
        return s
    # Shell hook cases start python3 repeatedly. Use the runner's interpreter
    # directory ahead of version-manager shims only in these child suites.
    env = None
    if s.name.startswith(STATION_HOOKS + "/") and s.name.endswith(".sh"):
        path = os.pathsep.join((str(Path(sys.executable).parent), os.environ.get("PATH", os.defpath)))
        env = dict(os.environ, PATH=path)
    started = time.monotonic()
    try:
        p = procguard.run(s.argv, env=env, timeout=timeout, cwd=str(s.cwd), text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        s.output, rc = p.stdout or "", p.returncode
    except subprocess.TimeoutExpired as e:
        out = e.output or ""
        s.output, rc = out.decode(errors="replace") if isinstance(out, bytes) else out, None
    except OSError as e:
        s.output, rc = "", None
        s.reason = f"could not start {s.argv[0]}: {e}"
    s.seconds = time.monotonic() - started
    if rc is None and not s.reason:
        s.reason = f"timed out after {timeout:.0f} s"
    elif rc is not None and rc != 0:
        s.reason = "no tests found" if rc == 5 and is_unittest(s) else f"exit {rc}"
    elif rc == 0 and is_unittest(s) and "\nRan 0 tests" in "\n" + s.output:
        s.reason = "no tests found"   # unittest before 3.12 exits 0 when it finds nothing
    s.status = "FAIL" if s.reason else "PASS"
    return s


def write_log(done: list[Suite], path: Path, fd: int | None = None) -> None:
    """Every suite's full output, slowest first, each under a header line; through `fd` when the
    caller already created the file, so it is never reopened by name."""
    with (os.fdopen(fd, "w", encoding="utf-8") if fd is not None
          else path.open("w", encoding="utf-8")) as f:
        for s in sorted(done, key=lambda s: -s.seconds):
            why = f" ({s.reason})" if s.reason else ""
            f.write(f"===== {s.status} {s.seconds:.1f}s {s.name}{why}\n{s.output.rstrip()}\n\n")


def report(done: list[Suite], serial: bool, wall: float = 0.0, failures_only: bool = False) -> int:
    done = sorted(done, key=lambda s: -s.seconds)
    for s in done:
        over = serial and s.status == "PASS" and s.seconds > BUDGET_S
        if failures_only and s.status == "PASS" and not over:
            continue
        note = "  over budget" if over else ""
        why = f"  ({s.reason})" if s.reason else ""
        print(f"{s.status:4} {s.seconds:7.1f}s  {s.name}{why}{note}")
    failed = [s for s in done if s.status == "FAIL"]
    for s in failed:
        print(f"\n--- {s.name}: {s.reason}")
        lines = s.output.rstrip("\n").splitlines()
        # unittest prints each failure's traceback before its summary, so a tail alone can drop
        # the names of earlier failures: name every failing case first.
        named = [line for line in lines if line.startswith(("FAIL: ", "ERROR: "))][:NAMED_MAX]
        if named:
            print("\n".join(named))
            print("...")
        tail = lines[-TAIL_LINES:]
        print("\n".join(tail) if tail else "(no output)")
    counts = {k: sum(1 for s in done if s.status == k) for k in ("PASS", "FAIL", "SKIP")}
    total = sum(s.seconds for s in done)
    print(f"\n{counts['PASS']} passed, {counts['FAIL']} failed, {counts['SKIP']} skipped;"
          f" {total:.1f} s of suite time, {wall:.1f} s wall")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="run_all.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", action="append", default=[], metavar="TEXT",
                    help="run only suites whose name contains TEXT (repeatable)")
    ap.add_argument("--serial", action="store_true", help="run one suite at a time; marks suites over 60 s")
    ap.add_argument("--jobs", type=int, default=default_jobs(),
                    help="suites run at once (default: half the CPUs, up to six on lightly loaded hosts with 8+ CPUs)")
    ap.add_argument("--timeout", type=float, default=900.0, help="seconds before a suite is stopped (default 900)")
    ap.add_argument("--skip-missing", action="store_true",
                    help="report a suite whose runtime is missing (a uv project's .venv) as SKIP instead of FAIL")
    ap.add_argument("--failures-only", action="store_true",
                    help="print only failing and skipped suites, their tails and the totals; every suite's "
                         "full output goes to a log file whose path is printed (no progress lines)")
    ap.add_argument("--log", type=Path, metavar="FILE",
                    help="write every suite's full output to FILE (default with --failures-only: "
                         "run-all-<repo>.log in the temp folder, replaced by each run, readable by you only)")
    ap.add_argument("--list", action="store_true", help="print each suite and its command, then exit")
    ap.add_argument("--root", type=Path, default=REPO, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    if a.jobs < 1:
        ap.error(f"--jobs must be 1 or more, got {a.jobs}")
    if a.timeout <= 0:
        ap.error(f"--timeout must be more than 0, got {a.timeout:g}")

    suites = discover(a.root.resolve())
    if not suites:
        print(f"error: no suites found under {a.root}", file=sys.stderr)
        return 1
    if a.only:
        picked = {t: select(suites, t) for t in a.only}
        unmatched = [t for t, got in picked.items() if not got]
        if unmatched:
            print(f"error: --only {', '.join(unmatched)} matches no suite. Suites:", file=sys.stderr)
            print("\n".join(f"  {s.name}" for s in suites), file=sys.stderr)
            return 2
        chosen = {s.name for got in picked.values() for s in got}
        suites = [s for s in suites if s.name in chosen]
    if a.list:
        for s in suites:
            print(f"{s.name}\t{' '.join(s.argv)}{'  [missing: ' + s.missing + ']' if s.missing else ''}")
        return 0

    jobs = 1 if a.serial else a.jobs
    if jobs > 1:
        suites = schedule(suites)
    lock, done = threading.Lock(), []

    def one(s: Suite) -> Suite:
        run_suite(s, a.timeout, a.skip_missing)
        with lock:
            done.append(s)
            if not a.failures_only:
                print(f"[{len(done)}/{len(suites)}] {s.status} {s.seconds:.1f}s {s.name}",
                      file=sys.stderr, flush=True)
        return s

    started = time.monotonic()
    try:
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            for f in as_completed([pool.submit(one, s) for s in suites]):
                f.result()
    except KeyboardInterrupt:
        procguard.stop_all(close=True)
        print(f"interrupted after {len(done)} of {len(suites)} suites", file=sys.stderr)
        return 130
    wall = time.monotonic() - started
    log, fd = a.log, None
    if log is None and a.failures_only:
        # One log per repo, replaced by each run, so runs never pile up in the temp folder. Created
        # fresh with O_EXCL and O_NOFOLLOW, readable by this user only, and written through that
        # descriptor, so a planted link is refused and the file is never reopened by name.
        log = Path(tempfile.gettempdir()) / f"run-all-{a.root.resolve().name}.log"
        try:
            log.unlink(missing_ok=True)
            fd = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
        except OSError as e:
            print(f"error: could not create the log {log}: {e}; remove it, or pass --log FILE",
                  file=sys.stderr)
            return report(done, a.serial, wall, a.failures_only) or 1
    rc = report(done, a.serial, wall, a.failures_only)
    if log is not None:
        try:
            write_log(done, log, fd)
            print(f"full output: {log}")
        except OSError as e:
            print(f"error: could not write the log {log}: {e}", file=sys.stderr)
            return rc or 1
    return rc


if __name__ == "__main__":
    procguard.install_signal_handlers()
    sys.exit(main())
