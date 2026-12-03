#!/usr/bin/env python3
"""Stage the hooks the way a station holds them, so a test runs a hook exactly as the
station does.

A station holds every hook of one harness in one flat folder (the root of hooks/ plus
hooks/<harness>/, copied by seed_hooks.py) with the skills folder beside it
(~/.claude/hooks/ and ~/.claude/skills/). The hooks rely on that: a script sources
_require.sh or imports _input.py from its own folder, and finds the sanitize engine at
../skills/. In the repository the two halves live in different folders, so a test that
ran a hook in place would test a layout no station has. The stage is built from the
seeder's own file list (load_seeds), so it cannot drift from what a station receives.

  from hook_stage import hook          # Python tests: hook("sanitize_guard.py")
  python3 tests/hook_stage.py --into DIR NAME   # shell tests: stage under DIR, print the hook's path

The Python form stages once per process in a temporary folder removed at exit; the
shell form stages under the caller's own temporary folder, which the caller removes.
Stdlib only.
"""
from __future__ import annotations

import argparse
import atexit
import importlib.util
import shutil
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SEEDER = REPO / "skills" / "agent-cc-configs-sync" / "scripts" / "seed_hooks.py"
_STAGED: dict[str, Path] = {}


def _seeder():
    spec = importlib.util.spec_from_file_location("seed_hooks_for_stage", SEEDER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def stage(into: Path, harness: str = "claude-code") -> Path:
    """Copy the harness's hook files flat into <into>/hooks and link <into>/skills to the
    repository's skills. Returns the hooks folder."""
    _entries, files = _seeder().load_seeds(REPO, harness)
    if not files:
        raise SystemExit(f"hook_stage: the seeder lists no hook files for {harness}; nothing to stage")
    hooks = into / "hooks"
    hooks.mkdir(parents=True)
    for f in files:
        shutil.copy2(f, hooks / f.name)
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
