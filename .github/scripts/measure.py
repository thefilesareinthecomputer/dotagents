#!/usr/bin/env python3
"""measure - one version's numbers, so a slide in size or speed points at the release that made it.

Purpose: print the measures a release PR records: script, test and skill-body files and lines at a
commit, and with --suite the full suite's serial time.
Radius: reads git objects at --ref (default HEAD) with `git ls-tree` and `git show`; --suite runs
`tests/run_all.py --serial` in the working tree. Writes nothing; prints markdown to stdout.

Usage:
  python3 .github/scripts/measure.py [--ref REF] [--suite] [--repo PATH]

Archives, evals and fixtures are left out of the counts. Save the output beside the release
(`tasks/reviews/<version>/numbers.md`) and cite it in the release PR.

Exit codes: 0 printed; 1 the suite failed (its summary is printed); 2 usage or a ref git cannot read.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]   # the repo this script ships in; --repo for another
SKIP = re.compile(r"(^|/)(skills-archive|hooks-archive|_archive|__archive|_RESEARCH|evals|fixtures?)(/|$)|fixture")


def git(*args: str) -> str:
    r = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, timeout=120)
    if r.returncode != 0:
        raise SystemExit(f"measure: git {' '.join(args[:2])} failed: {r.stderr.decode(errors='replace').strip()}")
    return r.stdout.decode("utf-8", errors="replace")


def counts(ref: str) -> dict[str, list[int]]:
    rows = {"Scripts (`*.py`, `*.sh`, outside tests)": [0, 0], "Tests (`tests/` folders)": [0, 0],
            "Skill bodies (`skills/*/SKILL.md`)": [0, 0]}
    keys = list(rows)
    for name in git("ls-tree", "-r", "--name-only", ref).splitlines():
        if not name or SKIP.search(name):
            continue
        if re.fullmatch(r"skills/[^/]+/SKILL\.md", name):
            k = keys[2]
        elif name.endswith((".py", ".sh")):
            k = keys[1] if re.search(r"(^|/)tests/", name) else keys[0]
        else:
            continue
        rows[k][0] += 1
        rows[k][1] += git("show", f"{ref}:{name}").count("\n")
    return rows


def suite() -> tuple[int, str]:
    r = subprocess.run([sys.executable, str(ROOT / "tests" / "run_all.py"), "--serial"], cwd=ROOT,
                       capture_output=True, text=True, timeout=3600)
    summary = next((l for l in reversed(r.stdout.splitlines()) if " passed, " in l), "no summary line")
    return r.returncode, summary


def main(argv: list[str] | None = None) -> int:
    doc = __doc__ or ""
    ap = argparse.ArgumentParser(prog="measure.py", description=doc.split("\n\n")[0],
                                 epilog=doc[doc.index("Archives"):], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ref", default="HEAD", help="the commit to count (default HEAD)")
    ap.add_argument("--suite", action="store_true", help="also time the full suite, serially (minutes)")
    ap.add_argument("--repo", type=Path, help="the repo to measure (default: the one this script is in)")
    a = ap.parse_args(argv)
    global ROOT
    if a.repo:
        ROOT = a.repo.resolve()
    try:
        sha = git("rev-parse", "--short", a.ref).strip()
        version = git("show", f"{a.ref}:VERSION").strip() if "VERSION" in git("ls-tree", "--name-only", a.ref).split() else "none"
        rows = counts(a.ref)
    except SystemExit as exc:
        print(exc, file=sys.stderr)
        return 2
    print(f"Version {version} at `{sha}`.\n\n| Measure | Files | Lines |\n|---|---|---|")
    for k, (f, n) in rows.items():
        print(f"| {k} | {f} | {n:,} |")
    if a.suite:
        code, summary = suite()
        print(f"\nSuite (`tests/run_all.py --serial`, working tree): {summary}")
        return 1 if code else 0
    return 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):   # UTF-8 on every OS
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
