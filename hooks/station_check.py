#!/usr/bin/env python3
"""Purpose: one session-start check of the station, silent unless something needs the user.
Radius: SessionStart (startup and resume). It runs each check in CHECKS beside it once, in
parallel, with the session's payload, and prints one merged message: the checks' notes for the
user as one systemMessage and their notes for the model as one additionalContext. It changes
nothing itself; each check is its own script, tested on its own, and keeps its own state (several
run at most once a day).

A check that fails, times out or prints something that is not its JSON is named in the message,
never dropped, so a broken check is never read as a clean one. With nothing to say it prints
nothing. Exit 0 on every path: a notice must not stop a session.
"""
from __future__ import annotations

import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
CHECKS = (
    "agent-mail-check.sh", "reaper.py", "daemon_restart_storm.py", "claude_mem_health.py",
    "ollama_exposure_check.py", "harness_version_check.py", "plugin_update_check.py",
    "seed_drift_check.py", "daily_scan_check.py",
)
TIMEOUT = 20


def run(name: str, payload: str) -> tuple[str, dict | None, str]:
    """(name, parsed output or None, problem or '')."""
    script = HERE / name
    argv = ["bash", str(script)] if name.endswith(".sh") else [sys.executable, str(script)]
    try:
        p = subprocess.run(argv, input=payload, capture_output=True, text=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        return name, None, f"ran past {TIMEOUT} s and was stopped"
    except OSError as e:
        return name, None, f"could not start ({e})"
    if p.returncode != 0:
        return name, None, f"exited {p.returncode}: {(p.stderr.strip().splitlines() or ['no message'])[-1][:200]}"
    out = p.stdout.strip()
    if not out:
        return name, None, ""
    try:
        data = json.loads(out)
    except ValueError:
        return name, None, f"printed text that is not JSON: {out[:120]}"
    return name, data if isinstance(data, dict) else None, "" if isinstance(data, dict) else "printed JSON that is not an object"


def main() -> int:
    payload = sys.stdin.read()
    with ThreadPoolExecutor(max_workers=len(CHECKS)) as pool:
        results = list(pool.map(lambda n: run(n, payload), CHECKS))
    user, model = [], []
    for name, data, problem in results:
        if problem:
            user.append(f"station check {name} did not run cleanly: {problem}. Tell the user; the check needs fixing.")
            continue
        if not data:
            continue
        if data.get("systemMessage"):
            user.append(str(data["systemMessage"]))
        ctx = (data.get("hookSpecificOutput") or {}).get("additionalContext")
        if ctx:
            model.append(str(ctx))
    out: dict = {}
    if user:
        out["systemMessage"] = "\n\n".join(user)
    if model:
        out["hookSpecificOutput"] = {"hookEventName": "SessionStart", "additionalContext": "\n\n".join(model)}
    if out:
        print(json.dumps(out))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:                      # a notice reports its own failure and never blocks
        from _fail import report
        report("station_check.py", exc)
