#!/usr/bin/env python3
"""Run only the tests that cover what changed - never a whole-repo sweep.

    python3 affected_tests.py                 # the session's files (below)
    python3 affected_tests.py --files A B     # exactly these files (a fix's own files)
    python3 affected_tests.py --list          # print the plan, run nothing
    python3 affected_tests.py --both          # also run on the newest python3, not only the 3.9 floor

The session's files are the uncommitted ones (staged or not, and new files) plus those committed
since a base: the upstream, or the commit a build's full suite passed on (`suite` in a ledger
`slices.py final` archived under tasks/reviews/) when that is newer. When the suite record is the
base and nothing outside tasks/ changed since it, nothing runs: it prints the commit and exits 0.

Each changed file maps to the one check that covers it:

  a code file under a folder with tests/      that folder's suite (the nearest one up the tree)
  a folder whose suite is pytest (pyproject)  `uv run --offline pytest -q` there
  hooks/[<harness>/]<name>.py or .sh          tests/station-hooks/test-<name>.*
  hooks/[<harness>/]manifest.json             the hook seeder's suite
  a test file                                 that file's own suite
  a procguard.py copy identical to the        tests/test_procguard_copies.py only: its behavior
    canonical file                            is tested once, in skill-design
  skills/*/SKILL.md                           check_descriptions.py
  any other doc or data file                  nothing

Every changed .py or .sh file also gets the spawn lint, on those files only. Suites run one
at a time, each under a 900 s cap, on the 3.9 floor by default. Exit 1 when any check fails.

A check that passed is never rerun on the same content: each pass records a hash of what the
check reads (a suite's whole folder, or a test file plus the changed files behind it) in
~/.local/state/affected-tests/passed.json, and a later run skips that check while the hash
still matches. So a test run right after an edit is the closeout run for that code, and a fix
reruns only the suites it touched. `--force` ignores the record.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import procguard  # noqa: E402

CANONICAL_GUARD = Path("skills/skill-design/scripts/procguard.py")
FLOOR = "/usr/bin/python3"
SUITE_TIMEOUT = 900
# Station state, outside every repo: which check passed on which exact content.
STATE = Path(os.environ.get("AFFECTED_TESTS_STATE")
             or Path.home() / ".local" / "state" / "affected-tests" / "passed.json")


def repo_root() -> Path:
    out = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                         timeout=30, check=True).stdout.strip()
    return Path(out)


COMMIT = re.compile(r"[0-9a-f]{40}")
CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def git_run(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=60)


def git(root: Path, *args: str) -> str:
    p = git_run(root, *args)
    if p.returncode != 0:
        raise subprocess.CalledProcessError(p.returncode, p.args, p.stdout, p.stderr)
    return p.stdout.strip()


def upstream(root: Path) -> str | None:
    p = git_run(root, "rev-parse", "--verify", "-q", "@{upstream}")
    if p.returncode == 0:
        return p.stdout.strip()
    print("affected_tests: this branch has no upstream, so only uncommitted files are tested"
          f" ({p.stderr.strip() or 'git rev-parse @{upstream} found none'})", file=sys.stderr)
    return None


def is_ancestor(root: Path, older: str, newer: str, what: str) -> bool:
    """git's answer, where exit 1 is "no"; any other failure is said, naming `what`, and is a no."""
    p = git_run(root, "merge-base", "--is-ancestor", older, newer)
    if p.returncode not in (0, 1):
        print(f"affected_tests: skipping {what}: git cannot compare {older[:12]} with {newer}"
              f" ({p.stderr.strip()})", file=sys.stderr)
    return p.returncode == 0


def plan_only(root: Path, at: str, final_at: str, what: str) -> bool:
    """The build's final review came at `at` or after commits that touch only tasks/ (slices.py
    final accepts those), so the suite run at `at` covers the code the review saw."""
    if at == final_at:
        return True
    if not is_ancestor(root, at, final_at, what):
        return False
    return all(p.startswith("tasks/") for p in git(root, "diff", "--no-renames", "--name-only", at, final_at).split())


def suite_record(root: Path) -> tuple[str, str, str] | None:
    """(commit, command, record path) of the newest full-suite pass a build recorded on this branch:
    the `suite` in a ledger `slices.py final` archived under tasks/reviews/, exit 0, at the full
    commit id its own `final` record names or one before it with only tasks/ changed between,
    which HEAD holds. A revision name (HEAD, a short id)
    does not count: it could name HEAD itself and skip every test. None when there is none."""
    best = None
    for ledger in sorted(root.glob("tasks/reviews/*-build-*/ledger.json")):
        name = str(ledger.relative_to(root))
        try:
            data = json.loads(ledger.read_text(encoding="utf-8"))
            suite, final_at = data.get("suite") or {}, (data.get("final") or {}).get("at")
        except (OSError, ValueError, AttributeError) as e:
            print(f"affected_tests: skipping {name}, which cannot be read ({e})", file=sys.stderr)
            continue
        at, final_at = str(suite.get("at", "")), str(final_at or "")
        if suite.get("exit") != 0 or not COMMIT.fullmatch(at) or not COMMIT.fullmatch(final_at) \
                or not is_ancestor(root, at, "HEAD", name) or not plan_only(root, at, final_at, name):
            continue
        distance = int(git(root, "rev-list", "--count", f"{at}..HEAD"))
        if best is None or distance < best[0]:
            best = (distance, at, CONTROL.sub("?", str(suite.get("cmd", ""))), name)
    return best[1:] if best else None


def open_builds(root: Path) -> list[str]:
    """One line per build skill ledger under tasks/build/ with a slice still open, or that cannot be
    read: unfinished work the session close names."""
    out = []
    for ledger in sorted((root / "tasks" / "build").glob("*.json")):
        name = ledger.relative_to(root).as_posix()
        try:
            data = json.loads(ledger.read_text(encoding="utf-8"))
            slices = data["slices"]
        except (OSError, ValueError, KeyError, TypeError) as e:
            out.append(f"{name} cannot be read ({e}); restore it from git or finish the build")
            continue
        for s in slices:
            if isinstance(s, dict) and s.get("state") == "open":
                out.append(f"build {data.get('slug', ledger.stem)}: S{s.get('n')} ({s.get('title')}) is still"
                           f" open; close it with slices.py, or set the build aside with"
                           f" `slices.py park {ledger.stem} --reason TEXT` when the user has stopped it")
    return out


def session_files(root: Path) -> tuple[list[str], str]:
    """The files wrap-up tests, and a note when a build's full suite already covers them. Files are
    the uncommitted ones plus those committed since a base: the newer of the upstream and the last
    full-suite record. When the record is the base and nothing outside tasks/ changed since it, no
    file needs a test, and the note names the commit the suite passed on."""
    base = upstream(root)
    record = suite_record(root)
    if record and (base is None or is_ancestor(root, base, record[0], "the upstream")):
        base = record[0]
    else:
        record = None
    committed = git(root, "diff", "--name-only", base, "HEAD").splitlines() if base else []
    tracked = git(root, "diff", "--name-only", "HEAD").splitlines()
    new = git(root, "ls-files", "--others", "--exclude-standard").splitlines()
    files = sorted({p for p in committed + tracked + new if p})
    if record and not [f for f in files if not f.startswith("tasks/")]:
        return [], (f"full suite `{record[1]}` passed at {record[0][:12]} ({record[2]}); nothing outside"
                    " tasks/ changed since: no tests run")
    return files, ""


def nearest_suite(root: Path, rel: Path) -> Path | None:
    """The closest folder at or above `rel` that has a tests/ folder of its own."""
    folder = (root / rel).parent
    while folder != root and root in folder.parents:
        if folder.name == "tests":
            folder = folder.parent
            continue
        if (folder / "tests").is_dir():
            return folder
        folder = folder.parent
    return None


def plan(root: Path, files: list[str]) -> tuple[list[tuple], list[str]]:
    """(checks, files to lint). A check is (label, kind, path)."""
    checks: dict[tuple, None] = {}
    lint: list[str] = []
    canonical = (root / CANONICAL_GUARD).read_bytes() if (root / CANONICAL_GUARD).is_file() else b""
    for f in files:
        rel = Path(f)
        full = root / rel
        if not full.is_file():
            continue                                   # deleted: nothing left to test
        if rel.suffix in (".py", ".sh"):
            lint.append(f)
        if rel.name == "procguard.py" and rel != CANONICAL_GUARD and full.read_bytes() == canonical:
            checks[("procguard copies", "file", "tests/test_procguard_copies.py")] = None
            continue
        # a hook in hooks/ (every harness) or in a harness's own folder, hooks/<harness>/
        harness_hook = (len(rel.parts) == 3 and rel.parts[0] == "hooks"
                        and (root / "hooks" / rel.parts[1] / "manifest.json").is_file())
        if rel.parts[0] == "hooks" and (len(rel.parts) == 2 or harness_hook):
            if rel.name == "manifest.json":
                checks[("hook seeder", "suite", "skills/agent-harness-configs-sync")] = None
                continue
            stem = rel.stem.lstrip("_").replace("_", "-")
            tests_dir = root / "tests" / "station-hooks"
            found = sorted(tests_dir.glob(f"test-{stem}.*"))
            if not found:      # a hook tested inside another hook's file
                found = [t for t in sorted(tests_dir.glob("test-*"))
                         if t.is_file() and rel.name in t.read_text(encoding="utf-8", errors="replace")]
            for test in found:
                checks[(test.name, "file", str(test.relative_to(root)))] = None
            if rel.name == "procguard.py":
                checks[("procguard copies", "file", "tests/test_procguard_copies.py")] = None
            continue
        if rel.parts[0] == "tests" and rel.name.startswith("test") and rel.suffix in (".py", ".sh"):
            checks[(rel.name, "file", f)] = None
            continue
        if rel.suffix == ".md":
            if len(rel.parts) == 3 and rel.parts[0] == "skills" and rel.name == "SKILL.md":
                checks[("skill descriptions", "file", "skills/skill-design/scripts/check_descriptions.py")] = None
            continue
        if rel.suffix not in (".py", ".sh", ".json", ".js", ".cjs", ".ts", ".toml", ".sql"):
            continue
        suite = nearest_suite(root, rel)
        if suite is not None:
            name = str(suite.relative_to(root))
            kind = "pytest" if (suite / "pyproject.toml").is_file() else "suite"
            checks[(name, kind, name)] = None
    unique: dict[tuple, tuple] = {}
    for label, kind, path in checks:
        unique.setdefault((kind, path), (label, kind, path))
    return list(unique.values()), lint


SKIP_DIRS = {"__pycache__", ".venv", "node_modules", ".pytest_cache", ".kg", ".code-kg", "markdown-kg", "vault-kg", ".git"}


def fingerprint(root: Path, kind: str, path: str, files: list[str], py: str) -> str:
    """A hash of everything a check reads: a suite's whole folder, or a single test
    file plus the changed files that led to it. Same hash, same result."""
    h = hashlib.sha256(f"{kind}\0{path}\0{py}\0".encode())
    if kind in ("suite", "pytest"):
        members = sorted(p for p in (root / path).rglob("*")
                         if p.is_file() and not SKIP_DIRS.intersection(p.relative_to(root).parts)
                         and p.suffix != ".db")
    else:
        members = sorted({root / path, *(root / f for f in files if (root / f).is_file())})
    for p in members:
        h.update(str(p.relative_to(root)).encode() + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()


def load_passed() -> dict:
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {}


def save_passed(passed: dict) -> None:
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE.with_suffix(".tmp")
        tmp.write_bytes(json.dumps(passed, indent=0, sort_keys=True).encode("utf-8"))
        os.replace(tmp, STATE)
    except OSError:
        pass


def run_check(root: Path, kind: str, path: str, py: str) -> tuple[bool, str]:
    if kind == "pytest":
        if not shutil.which("uv"):
            return False, "uv is not installed"
        cmd, cwd = ["uv", "run", "--offline", "pytest", "-q", "-p", "no:cacheprovider"], root / path
    elif kind == "suite":
        cmd, cwd = [py, "-m", "unittest", "discover", "-s", "tests"], root / path
    elif path.endswith(".sh"):
        cmd, cwd = ["bash", path], root
    else:
        cmd, cwd = [py, path], root
    try:
        # The guard stops the suite's whole process group at the limit, so a hung
        # pytest under `uv run`, or a server a test started, cannot outlive the run.
        p = procguard.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=SUITE_TIMEOUT,
                          stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return False, f"ran past {SUITE_TIMEOUT} s"
    return p.returncode == 0, describe(p.stderr + p.stdout, p.returncode == 0)


MAX_FAIL_LINES = 20


def describe(output: str, ok: bool) -> str:
    """The suite's summary line and, when it failed, the lines that name what failed (up to
    MAX_FAIL_LINES, then a count of the rest), so a failure is fixed from this report without a rerun."""
    tail = [ln for ln in output.splitlines() if ln.strip()]
    summary = next((ln for ln in reversed(tail) if ln.startswith(("Ran ", "OK", "FAILED")) or " passed" in ln),
                   tail[-1] if tail else "")
    if ok:
        return summary
    named = list(dict.fromkeys(ln.strip() for ln in tail if ln.lstrip().startswith(("FAIL", "ERROR"))
                               and ln.strip() != summary.strip()))
    more = [f"... and {len(named) - MAX_FAIL_LINES} more failing line(s)"] if len(named) > MAX_FAIL_LINES else []
    return "\n".join([summary] + [f"    {ln}" for ln in named[:MAX_FAIL_LINES]] + more)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):       # a failing case's name may hold any character
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Run only the tests that cover the changed files.")
    ap.add_argument("--files", nargs="+", help="these files instead of everything changed against HEAD")
    ap.add_argument("--list", action="store_true", help="print the plan and run nothing")
    ap.add_argument("--both", action="store_true", help="run on the newest python3 as well as the 3.9 floor")
    ap.add_argument("--force", action="store_true", help="rerun checks that already passed on this content")
    a = ap.parse_args(argv)
    procguard.install_signal_handlers()
    root = repo_root()
    unfinished = open_builds(root)
    for line in unfinished:
        print(f"affected_tests: {line}", file=sys.stderr)
    if a.files:
        files = a.files
    else:
        files, covered = session_files(root)
        if covered:
            print(covered)
            return 1 if unfinished else 0
    checks, lint = plan(root, files)
    pys = [FLOOR if Path(FLOOR).is_file() else sys.executable]
    if a.both and sys.executable not in pys:
        pys.append(sys.executable)
    print(f"{len(files)} changed file(s): {len(checks)} check(s), spawn lint on {len(lint)} file(s)")
    if a.list:
        for label, kind, path in checks:
            print(f"  {kind:<6} {path}")
        return 1 if unfinished else 0
    failed = 0
    if lint:
        lint_script = root / "skills" / "skill-design" / "scripts" / "check_spawns.py"
        p = procguard.run([pys[0], str(lint_script), *[str(root / f) for f in lint]], cwd=root,
                          capture_output=True, text=True, timeout=300)
        ok = p.returncode == 0
        failed += not ok
        print(f"{'ok  ' if ok else 'FAIL'} spawn lint: {(p.stdout + p.stderr).strip().splitlines()[-1:]}")
    passed = {} if a.force else load_passed()
    skipped = 0
    for label, kind, path in checks:
        for py in pys if kind != "pytest" else pys[:1]:
            tag = "" if kind == "pytest" else f" [{Path(py).name if py != FLOOR else '3.9'}]"
            key = f"{kind}:{path}:{py}"
            mark = fingerprint(root, kind, path, files, py)
            if passed.get(key) == mark:
                skipped += 1
                print(f"skip {path}{tag}: passed on this exact content")
                continue
            ok, summary = run_check(root, kind, path, py)
            failed += not ok
            if ok:
                passed[key] = mark
                save_passed(passed)
            print(f"{'ok  ' if ok else 'FAIL'} {path}{tag}: {summary}")
    if skipped:
        print(f"{skipped} check(s) skipped: unchanged since they last passed (--force reruns them)")
    print(f"{failed} failing" if failed else "all affected checks pass")
    return 1 if failed or unfinished else 0


if __name__ == "__main__":
    sys.exit(main())
