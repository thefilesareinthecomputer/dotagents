#!/usr/bin/env python3
"""SessionEnd hook: scan what the session downloaded, then remove the session's web state.
Purpose: scan what the session downloaded, then remove the session's web state.
Radius: SessionEnd; starts a scan of the session's download folders and deletes its web state files.

When the session recorded download folders and the `local-security` command is installed,
this starts `local-security scan path <folders>` as a detached process and does not wait
for it: the session is closing, so a finding reaches the user through that tool's own
alerts, not through the agent. Files that command already judged cost nothing. Only
folders that still exist strictly inside a temp root are passed. Without the command nothing is
scanned here; the batch downloader scans during the session.

Then it removes `<system temp>/web-guard-<uid>/<session id>/`, the folder `_web_guard.py`
keeps, and nothing else. A session that ends without this event leaves that folder for the
operating system to clear.

Never holds a closing session: exit 0 on every path. SessionEnd output reaches no one, so an error of
its own (input that is not JSON, no usable session id, a state folder it refuses or cannot remove, a
crash) goes through _fail.report, whose log entry is what counts: the next session start shows it.
Silent by design: an event that is not SessionEnd, a session with no web state, no scanner installed.
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _fail  # noqa: E402

HOOK = "web_session_end.py"
SCANNER = "local-security"
SCAN_TIMEOUT = 1800


def sibling(name: str):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + ".py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def start_scan(folders: list[str]) -> bool:
    """Start the scanner over the folders without waiting. False when it is not installed.
    It outlives this hook on purpose, so it runs under procguard's --detached mode: its own
    process group, stopped with everything it started after SCAN_TIMEOUT seconds."""
    program = shutil.which(SCANNER)
    if not program or not folders:
        return False
    guard = str(Path(__file__).with_name("procguard.py"))
    argv = [sys.executable, "-I", guard, "--detached", "--timeout", str(SCAN_TIMEOUT), "--",
            program, "scan", "path", *folders]
    # procguard: exempt - the watchdog itself is started here; it leads its own group and caps the scan
    subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)
    return True


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except ValueError as exc:
        _fail.report(HOOK, f"hook input is not JSON ({exc})")
    if not isinstance(payload, dict) or payload.get("hook_event_name") != "SessionEnd":
        return 0
    guard = sibling("_web_guard")
    sid = guard.session_id(payload)
    if not sid:
        _fail.report(HOOK, "the SessionEnd payload carries no usable session id, so its web state cannot be found")
    folder = guard.state_dir(sid)
    if not os.path.isdir(folder):
        return 0
    dirs = guard.read(sid).get("download_dirs")
    dirs = dirs if isinstance(dirs, list) else []
    # The state file is data any process of this user can write: only an absolute path to an
    # existing folder strictly inside a temp root is passed on, so nothing in it can become an
    # option or widen the scan.
    start_scan([os.path.realpath(d) for d in dirs
                if isinstance(d, str) and os.path.isabs(d) and os.path.isdir(d) and guard.below_temp(d)])
    # The folder is named by a validated session id under this tool's own root, and both must
    # be private folders this user owns: a planted link is never followed into a removal.
    try:
        guard._own(guard.state_root())
        guard._own(folder)
    except OSError as exc:
        _fail.report(HOOK, f"refused to remove {folder}: {exc}")
    if os.path.dirname(os.path.realpath(folder)) != os.path.realpath(guard.state_root()):
        _fail.report(HOOK, f"refused to remove {folder}: it resolves outside the web-guard state root")
    try:
        shutil.rmtree(folder)
    except OSError as exc:
        _fail.report(HOOK, f"could not remove {folder}: {exc}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:                                  # never hold a closing session on a bug here
        _fail.report(HOOK, exc)
