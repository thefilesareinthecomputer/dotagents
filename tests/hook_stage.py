#!/usr/bin/env python3
"""Stage the hooks the way a station holds them, so a test runs a hook exactly as the
station does.

A station holds every hook in one flat folder (~/.claude/hooks/, copied there by
sync-hooks.sh) with the skills folder beside it (~/.claude/skills/). The hooks rely on that: a
script sources _require.sh or imports _input.py from its own folder, and finds the sanitize
engine at ../skills/. The stage copies exactly the files `sync-hooks.sh --list` names, so it
cannot drift from what a station receives.

  from hook_stage import hook          # Python tests: hook("sanitize_guard.py")
  python3 tests/hook_stage.py --into DIR NAME   # shell tests: stage under DIR, print the hook's path

The Python form stages once per process in a temporary folder removed at exit; the
shell form stages under the caller's own temporary folder, which the caller removes.
Stdlib only.
"""
from __future__ import annotations

import argparse
import atexit
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SYNC = REPO / "sync-hooks.sh"
_STAGED: dict[str, Path] = {}


def stage(into: Path, harness: str = "claude-code") -> Path:
    """Copy the hook files flat into <into>/hooks and link <into>/skills to the repository's
    skills. Returns the hooks folder."""
    r = subprocess.run(["bash", str(SYNC), "--list"], capture_output=True, text=True, timeout=60)
    names = r.stdout.split()
    if r.returncode != 0 or not names:
        raise SystemExit(f"hook_stage: sync-hooks.sh --list named no hook files ({r.stderr.strip()}); nothing to stage")
    hooks = into / "hooks"
    hooks.mkdir(parents=True)
    for name in names:
        shutil.copy2(REPO / "hooks" / name, hooks / name)
    (into / "skills").symlink_to(REPO / "skills")
    return hooks


def hook(name: str, harness: str = "claude-code") -> Path:
    """The staged path of one hook file, staging the harness once per process."""
    if harness not in _STAGED:
        root = Path(tempfile.mkdtemp(prefix="hook-stage-"))
        atexit.register(shutil.rmtree, root, True)
        _STAGED[harness] = stage(root, harness)
    path = _STAGED[harness] / name
    if not path.is_file():
        raise SystemExit(f"hook_stage: {name} is not among {harness}'s staged hooks")
    return path


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Stage one harness's hooks flat, as a station holds them.")
    ap.add_argument("--into", type=Path, required=True, help="an existing empty folder the caller removes")
    ap.add_argument("--harness", default="claude-code")
    ap.add_argument("name", help="the hook file whose staged path to print")
    a = ap.parse_args(argv)
    hooks = stage(a.into, a.harness)
    path = hooks / a.name
    if not path.is_file():
        print(f"hook_stage: {a.name} is not among {a.harness}'s staged hooks", file=sys.stderr)
        return 2
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
