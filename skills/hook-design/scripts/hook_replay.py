#!/usr/bin/env python3
"""Replay a corpus of real shell commands through a PreToolUse hook and compare verdicts.

  hook_replay.py HOOK CORPUS [--compare OLD_HOOK] [--jobs N] [--show changed|all|none]

HOOK is the hook script to run (a .sh runs under bash once per row; a .py runs in-process in
--jobs worker processes, each loading the hook once and running it per row, so 14 days of commands
take seconds), as a station holds it: its helpers must sit beside it, so stage it first with
`python3 tests/hook_stage.py --into <empty dir> <hook name>`, which prints the staged path.
CORPUS is JSONL, one row per command, as build_corpus.py writes it:
  {"cmd": "...", "cwd": "...", "then": "block"|"pass", "expect": "block"|"pass" (optional)}
Each row becomes a Claude Code PreToolUse Bash payload. A hook only reads the command, never runs
it, so the replay is safe to run on any corpus; the hooks' logs go to a throwaway state folder, and
the replay writes no file of its own.

With --compare OLD_HOOK (an earlier version, staged the same way, for example from a
`git worktree` of the previous commit), every row also runs through it, and each row whose verdict
changed is printed: the before-and-after view of a change. It always prints a table of then -> now
counts and, when rows carry `expect`, every row whose verdict now differs from what is expected. A
crash (an exit other than 0 or 2) or a timeout is its own verdict, never a pass; an ask counts as a
block. With no `expect` in any row the run is a baseline and says so. Exit 0 when every row with
`expect` matches (or none carries one), 1 when any does not, 2 on a usage or input error. Stdlib
only, Python 3.9 or newer.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def payload(row: dict) -> dict:
    return {"hook_event_name": "PreToolUse", "tool_name": "Bash", "session_id": "replay",
            "tool_input": {"command": row["cmd"]}, "cwd": row.get("cwd") or str(Path.home())}


def verdict(row: dict, code: int, stdout: str, stderr: str) -> dict:
    out = stdout.replace(" ", "")
    denied = code == 2 or '"permissionDecision":"deny"' in out or '"permissionDecision":"ask"' in out
    said = (stderr.strip() or stdout.strip()).splitlines()
    # An exit other than 0 or 2 is a crash, which a harness reads as a pass: never count it as one.
    now = "block" if denied else "pass" if code == 0 else f"crash (exit {code})"
    return {**row, "now": now, "said": said[0][:300] if said else ""}


def run_one(hook: Path, row: dict, timeout: float, env: dict) -> dict:
    """A shell hook, one process per row."""
    try:
        p = subprocess.run(["bash", str(hook)], input=json.dumps(payload(row)), capture_output=True, text=True,
                           timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        return {**row, "now": "timeout", "said": f"no answer in {timeout} s"}
    return verdict(row, p.returncode, p.stdout, p.stderr)


def run_batch(hook: Path, rows: list[dict], timeout: float, env: dict) -> list[dict]:
    """A Python hook: one worker process runs it in-process for every row of the batch. The batch
    gets the per-row timeout plus 0.2 s a row; a worker that fails or answers short raises."""
    limit = timeout + 0.2 * len(rows)
    try:
        p = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--worker", str(hook)],
                           input="".join(json.dumps(payload(r)) + "\n" for r in rows),
                           capture_output=True, text=True, timeout=limit, env=env)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"a worker for {hook.name} gave no answer in {limit:.0f} s")
    answers = p.stdout.splitlines()
    if p.returncode != 0 or len(answers) != len(rows):
        raise RuntimeError(f"a worker for {hook.name} failed (exit {p.returncode}, {len(answers)} of {len(rows)} "
                           f"answers): {p.stderr.strip()[-300:]}")
    try:
        return [verdict(r, a["code"], a["stdout"], a["stderr"]) for r, a in zip(rows, map(json.loads, answers))]
    except (ValueError, KeyError, TypeError) as exc:     # a hook that wrote to the worker's own stdout
        raise RuntimeError(f"a worker for {hook.name} answered with something that is not a verdict ({exc})")


def worker(hook: Path) -> int:
    """Run the hook once per payload line on stdin, in this process, as the harness would run it:
    the payload on stdin, its exit code and output captured. sys.path is restored after each run, so
    a hook that puts its folder first does not grow it."""
    import io
    import runpy
    lines = sys.stdin.read().splitlines()
    real_out, base_path = sys.stdout, list(sys.path)
    for line in lines:
        out, err = io.StringIO(), io.StringIO()
        sys.stdin, sys.stdout, sys.stderr = io.StringIO(line), out, err
        code = 0
        try:
            runpy.run_path(str(hook), run_name="__main__")
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else 0 if e.code is None else 1
            if isinstance(e.code, str):
                err.write(e.code)
        except BaseException as e:    # an uncaught error ends a real run with exit 1
            code = 1
            err.write(f"{type(e).__name__}: {e}")
        finally:
            sys.stdin, sys.stdout, sys.stderr = sys.__stdin__, real_out, sys.__stderr__
            sys.path[:] = base_path
        real_out.write(json.dumps({"code": code, "stdout": out.getvalue(), "stderr": err.getvalue()}) + "\n")
    return 0


def run_all(hook: Path, rows: list[dict], args, env: dict, pool) -> list[dict]:
    if hook.suffix == ".sh":
        return list(pool.map(lambda r: run_one(hook, r, args.timeout, env), rows))
    size = -(-len(rows) // args.jobs)
    batches = [rows[i:i + size] for i in range(0, len(rows), size)]
    return [r for batch in pool.map(lambda b: run_batch(hook, b, args.timeout, env), batches) for r in batch]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Replay real shell commands through a PreToolUse hook.",
        epilog="example:\n  hook_replay.py /tmp/new/hooks/shell_write_guard.py ~/.local/state/agent-hooks/corpus/"
               "shell-commands.jsonl --compare /tmp/old/hooks/shell_write_guard.py\n\n"
               "exit codes: 0 every expected verdict matches, 1 one does not, 2 input error",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("hook", type=Path, help="the hook script, with its helpers beside it")
    ap.add_argument("corpus", type=Path, help="JSONL rows with cmd, cwd, then, and optionally expect")
    ap.add_argument("--compare", type=Path, metavar="OLD_HOOK",
                    help="also run each row through this staged earlier version and list every row whose "
                         "verdict changed")
    ap.add_argument("--jobs", type=int, default=8, help="parallel hook runs or workers (default 8)")
    ap.add_argument("--timeout", type=float, default=15.0, help="seconds per hook run (default 15)")
    ap.add_argument("--show", choices=("changed", "all", "none"), default="changed",
                    help="which mismatched rows to print (default: rows whose expect differs from now)")
    if argv is None and sys.argv[1:2] == ["--worker"] and len(sys.argv) == 3:
        return worker(Path(sys.argv[2]))
    args = ap.parse_args(argv)
    for hook in (args.hook, args.compare):
        if hook is not None and not hook.is_file():
            print(f"hook_replay: no hook at {hook}. Next step: pass a staged hook's path.", file=sys.stderr)
            return 2
    try:
        rows = [json.loads(line) for line in args.corpus.read_text(encoding="utf-8").splitlines() if line.strip()]
    except (OSError, ValueError) as exc:
        print(f"hook_replay: cannot read the corpus {args.corpus}: {exc}", file=sys.stderr)
        return 2
    if not rows or not all(isinstance(r, dict) and isinstance(r.get("cmd"), str) for r in rows):
        print(f"hook_replay: {args.corpus} has no rows, or a row without a cmd string.", file=sys.stderr)
        return 2
    bad = [i + 1 for i, r in enumerate(rows) for k in ("then", "expect") if k in r and r[k] not in ("block", "pass")]
    if bad:
        print(f"hook_replay: row {bad[0]} of {args.corpus} has a `then` or `expect` that is not block or pass "
              f"({len(bad)} such field(s)). Next step: fix those rows.", file=sys.stderr)
        return 2
    if not 1 <= args.jobs <= 32:
        print("hook_replay: --jobs must be 1 to 32.", file=sys.stderr)
        return 2
    # The hook's decision logs and failure log go to a throwaway state folder, never the real one.
    with tempfile.TemporaryDirectory(prefix="hook-replay-state-") as state:
        env = dict(os.environ, XDG_STATE_HOME=state, CLAUDE_HOOKS_PROBE="1")   # the same mode check_hooks.py uses
        try:
            with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
                results = run_all(args.hook, rows, args, env, pool)
                before = run_all(args.compare, rows, args, env, pool) if args.compare else []
        except RuntimeError as exc:
            print(f"hook_replay: {exc}. Next step: run the hook by hand on one row to see its error.", file=sys.stderr)
            return 2
    if before:
        changed = [(b["now"], r) for b, r in zip(before, results) if b["now"] != r["now"]]
        print(f"compare: {len(changed)} of {len(rows)} rows changed verdict from {args.compare.name} to {args.hook.name}")
        for old, r in changed:
            print(f"  [{old} -> {r['now']}] {r['cmd'][:160]!r}\n      {r['said'][:200]}")
    table = collections.Counter((r.get("then", "?"), r["now"]) for r in results)
    print("then -> now: " + ", ".join(f"{a}->{b} {n}" for (a, b), n in sorted(table.items())))
    crashes = sum(1 for r in results if r["now"].startswith(("crash", "timeout")))
    if crashes:
        print(f"hook_replay: {crashes} row(s) crashed or timed out; a harness reads a crash as a pass.", file=sys.stderr)
    wrong = [r for r in results if r.get("expect") and r["expect"] != r["now"]]
    expected = sum(1 for r in results if r.get("expect"))
    if not expected:
        print("expect: no row carries an expected verdict, so this run is a baseline, not a test")
    else:
        print(f"expect: {expected - len(wrong)} of {expected} rows match")
    shown = wrong if args.show == "changed" else results if args.show == "all" else []
    for r in shown:
        print(f"  [{r.get('expect', '-')} got {r['now']}] {r['cmd'][:160]!r}\n      {r['said'][:200]}")
    return 1 if wrong else 0


if __name__ == "__main__":
    if sys.platform == "win32":  # the console code page is not UTF-8; commands often are
        for _stream in (sys.stdout, sys.stderr):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
