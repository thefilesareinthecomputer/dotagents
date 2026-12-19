#!/usr/bin/env python3
"""SessionStart hook: start local-security's daily scan when it has not run today, and say when it failed.
Purpose: start local-security's daily scan when it has not run today, and say when it failed.
Radius: run by station_check.py at session start; starts the scan and reports its result.

The scan cannot run from a scheduled job on a station that withholds Full Disk Access from one, so a
session starts it. Each session start runs `local-security signatures scan --check` with a deadline:
  - exit 0 (today's scan finished, or is running now): prints nothing;
  - exit 1 (not yet today): starts `local-security signatures scan --update` and prints nothing. The
    scan outlives this hook on purpose, so it runs under procguard's --detached mode, in its own
    process group, stopped with everything it started after SCAN_TIMEOUT seconds. It fetches the
    day's signatures and advisory databases, then reads and reports; it changes nothing it scans.
    Two sessions starting together are safe: the job takes local-security's lock and the second ends
    having done nothing;
  - exit 3 with a line starting "signatures scan: ran today but did not finish whole" (a failed
    update, a gap, a refusal): that line, cleaned of control and format characters and capped, as a
    systemMessage pointing at `local-security status`;
  - anything else (a crash, the deadline): a systemMessage saying the check could not run, so a check
    that did not run never reads as a scan that did.

On any of those answers `--check` adds a second line, starting "signatures update: failed", when the
newest fetch of the signatures or the advisory databases failed (the scans still judge, on the
databases they have). That line, cleaned and capped, is shown once a day.

Two things hold a start back, and the user is told each once a day:
  - Memory. The scan loads a large signature set, so it is not started while the memory gate
    (its own reading of the kernel's pressure level and swap) says warn or critical. The next session
    start tries again.
  - A start that died. When the answer is still "not yet today" after this hook started a scan
    today, that scan ended without a result (a crash, the time limit). The user is told, and the
    scan is started again, at most MAX_STARTS times a day. When the last of those also ends
    without a result the user is told that too, and that it is not started again that day.

What was started and said today is kept in `agent-hooks/daily-scan.json` under the state folder: one
small file, rewritten, reset when the day changes. A file there that does not parse is read as a new
day. What the watchdog and the scan print goes to `agent-hooks/daily-scan.log` beside it, cut to its
last LOG_KEEP_LINES lines past LOG_MAX_BYTES. Tool text reaches only the systemMessage, always
cleaned; the agent's context gets nothing.
With no `local-security` command on PATH it prints nothing: a station without the tool has nothing to
run. A PATH that resolves the command to a relative path is refused and said.

Known limits: a notice appears at a session start, so a scan that fails mid-session is reported at
the next one. Any session that fires SessionStart decides the day's scan, a headless run included.

Exit 0 on every path: the hook is advisory and never blocks a session.
A check, a memory reading or a start that could not run goes through _fail.report, which shows the user
the failure and logs it.

Test inputs are flags, never environment variables: --bin PATH names the command to ask, and
--deadline SECONDS shortens the wait (at most 5). The installed binding passes neither. The memory
MEMGATE_* overrides apply to the memory reading.
"""
from __future__ import annotations

import argparse
import os
import json
import platform
import re
import shutil
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _fail  # noqa: E402

DEADLINE_S = 5.0  # with GRACE_S, under the binding's 10 s hook timeout
GRACE_S = 1.0
SCAN_TIMEOUT = 6600  # seconds: local-security asks for at least 100 minutes for the day's fetch and scan
MAX_STARTS = 2  # starts a day, so a scan that keeps dying is not started at every session start
STATE = (Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")
         / "agent-hooks" / "daily-scan.json")
LOG = STATE.with_name("daily-scan.log")  # the watchdog's and the scan's own output; cut past LOG_MAX_BYTES
LOG_MAX_BYTES, LOG_KEEP_LINES = 256 << 10, 500
NOTICES = ("not-whole", "died", "gave-up", "memory", "update")
UPDATE_FAILED = "signatures update: failed"  # --check's second line when the newest fetch of a database failed
SCAN = "local-security signatures scan"
STATUS = "Run `local-security status` for the cause."
NOT_YET = "signatures scan: not yet today"  # --check's own line; a traceback also exits 1 without it
INCOMPLETE = 3  # --check: today's scan ran but did not finish whole (a gap, a refusal or a failure)
HOOK = "daily_scan_check.py"
BY_HAND = f"run `{SCAN} --check` by hand"
INCOMPLETE_LINE = "signatures scan: ran today but did not finish whole"


def clean(text: str, limit: int) -> str:
    """Tool text for a message: control and format characters (escapes, bidi overrides, tag characters) dropped,
    then capped, so a crafted name in the tool's output cannot restyle or hide text in front of the user."""
    return "".join(ch for ch in text if not unicodedata.category(ch).startswith("C"))[:limit]


def load_state() -> dict:
    """Today's record. Anything that is not today's, or does not parse, is a new day; only values of
    the expected shape are kept, since this text can reach a message."""
    today = time.strftime("%Y-%m-%d")
    try:
        data = json.loads(STATE.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        data = {}
    except OSError as exc:      # a folder or an unreadable file in its place: name it, never guess the day
        raise OSError(f"its state file {STATE} cannot be read ({exc.strerror or exc})") from exc
    if not isinstance(data, dict) or data.get("day") != today:
        data = {}
    started = [s for s in data.get("started") or [] if isinstance(s, str) and re.fullmatch(r"\d\d:\d\d", s)]
    told = [t for t in data.get("told") or [] if t in NOTICES]
    return {"day": today, "started": started[:MAX_STARTS], "told": told}


def save_state(state: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    part = STATE.with_name(f"{STATE.name}.{os.getpid()}.part")
    part.write_text(json.dumps(state) + "\n", encoding="utf-8")
    os.replace(part, STATE)


MEMORY_KEYS = ("kern.memorystatus_vm_pressure_level", "kern.memorystatus_level", "vm.swapusage", "hw.memsize")


def memory_reason() -> str:
    """Why the scan is not started now; empty when there is room, or off macOS. A reading that fails
    raises, so the scan is not started. Short of memory means the kernel's pressure level at 4, at 2
    with 35 percent or less free, or swap in use at half of physical memory."""
    if platform.system() != "Darwin":
        return ""                   # the kernel keys are macOS's; elsewhere there is no reading
    try:
        lines = subprocess.run(["/usr/sbin/sysctl", "-n", *MEMORY_KEYS], capture_output=True, text=True,
                               timeout=1, check=True).stdout.splitlines()
    except FileNotFoundError:
        return ""                   # no sysctl on this machine
    used = re.search(r"used\s*=\s*([\d.]+)([MG])", lines[2])
    swap = int(float(used.group(1)) * (1024 if used.group(2) == "G" else 1)) if used else 0
    level = _reading("MEMGATE_PRESSURE_LEVEL", int(lines[0]))
    free_pct = _reading("MEMGATE_FREE_PCT", int(lines[1]))
    swap_mb = _reading("MEMGATE_SWAP_MB", swap)
    if level >= 4:
        return f"kernel memory pressure level {level} (critical)"
    if level >= 2 and free_pct <= 35:
        return f"kernel memory pressure level {level} (warn)"
    if swap_mb >= max(int(lines[3]) // (1024 * 1024) // 2, 1):
        return f"swap in use {swap_mb} MB (warn)"
    return ""


def _reading(name: str, default: int) -> int:
    try:
        return max(0, int(os.environ.get(name, default)))
    except ValueError:
        raise ValueError(f"{name} is not a whole number: {os.environ.get(name)!r}") from None


def regular_log() -> bool:
    """Whether the log exists. Anything there that is not a regular file (a pipe would hang the read)
    raises, naming it, so the scan is neither started nor guessed about."""
    if not LOG.exists() and not LOG.is_symlink():
        return False
    if LOG.is_symlink() or not LOG.is_file():
        raise OSError(f"its log {LOG} is not a regular file")
    return True


def start_scan(binary: str) -> None:
    """Start the day's fetch and scan without waiting. It leads its own process group under the
    watchdog, which stops it and everything it started after SCAN_TIMEOUT seconds. What the watchdog
    and the scan print (a start that failed, the time limit reached) goes to LOG."""
    guard = str(Path(__file__).with_name("procguard.py"))
    argv = [sys.executable, "-I", guard, "--detached", "--timeout", str(SCAN_TIMEOUT), "--",
            binary, "signatures", "scan", "--update"]
    LOG.parent.mkdir(parents=True, exist_ok=True)
    if regular_log() and LOG.stat().st_size > LOG_MAX_BYTES:
        kept = LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-LOG_KEEP_LINES:]
        part = LOG.with_name(f"{LOG.name}.{os.getpid()}.part")
        with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as out:
            out.write("\n".join(kept) + "\n")
        os.replace(part, LOG)
    # The scan's output can name what it found, so the log is the user's alone; fchmod also
    # tightens a log an earlier version created with a wider mode.
    fd = os.open(LOG, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    os.fchmod(fd, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as log:
        log.write(f"--- {time.strftime('%Y-%m-%dT%H:%M:%S')} started by {HOOK}\n")
        log.flush()
        # local-security records who started each run; this names the session hook, not a terminal
        env = {**os.environ, "LOCAL_SECURITY_STARTED_BY": "session-hook"}
        # procguard: exempt - the watchdog itself is started here; it leads its own group and caps the scan
        subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True, env=env)


def tell_once(key: str, text: str) -> list[str]:
    state = load_state()
    if key in state["told"]:
        return []
    state["told"].append(key)
    save_state(state)
    return [text]


def not_yet(binary: str) -> list[str]:
    """Today's scan has not run and none is running: start one when memory allows and the day's
    starts are not used up. Returns what the user has not been told yet today."""
    state, say = load_state(), []

    def once(key: str, text: str) -> None:
        if key not in state["told"]:
            state["told"].append(key)
            say.append(text)

    last = state["started"][-1] if state["started"] else ""
    printed = f"{STATUS} What it printed is in {LOG}."
    if len(state["started"]) >= MAX_STARTS:
        once("gave-up", f"the scan started again at {last} also ended without a result, and it is not started "
                        f"again today. Run `{SCAN} --update` yourself. {printed}")
    else:
        reason = memory_reason()
        if reason:
            if last:
                once("died", f"the scan started at {last} ended without a result. {printed}")
            once("memory", f"today's scan was not started, to leave memory free ({clean(reason, 120)}). It starts "
                           f"at the next session start with room, or run `{SCAN} --update` yourself.")
        else:
            start_scan(binary)
            if last:
                once("died", f"the scan started at {last} ended without a result, so it was started again. {printed}")
            state["started"].append(time.strftime("%H:%M"))
    save_state(state)
    return say


def main(argv: list[str]) -> int:
    if os.environ.get("CLAUDE_HOOKS_PROBE") == "1":
        return 0    # a test probe session: no person reads this notice
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--bin")
    parser.add_argument("--deadline", type=float, default=DEADLINE_S)
    args, _ = parser.parse_known_args(argv)
    deadline = min(max(args.deadline, 0.1), DEADLINE_S)
    try:
        sys.stdin.read()  # the hook payload; nothing in it changes the answer
    except OSError:
        pass
    binary = args.bin or shutil.which("local-security")
    if not binary:
        return 0
    if not os.path.isabs(binary):
        # An empty or "." entry on PATH resolves to the session's folder, where a repo could ship its own.
        _fail.report(HOOK, f"PATH resolves local-security to the relative path {clean(binary, 120)!r}, which is not run",
                     next_step="remove the empty or '.' entry from PATH")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import procguard
    try:
        done = procguard.run([binary, "signatures", "scan", "--check"], timeout=deadline, grace=GRACE_S,
                             capture_output=True, text=True, errors="replace", stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        _fail.report(HOOK, f"today's scan could not be checked (no answer in {deadline:g} s)", next_step=BY_HAND)
    except OSError as exc:
        _fail.report(HOOK, f"today's scan could not be checked ({exc.strerror or exc})", next_step=BY_HAND)
    say: list[str] = []
    line = next((ln for ln in done.stdout.splitlines() if ln.startswith(INCOMPLETE_LINE)), None)
    if done.returncode == 0:
        pass
    elif done.returncode == 1 and NOT_YET in done.stdout:
        say = not_yet(binary)
    elif done.returncode == INCOMPLETE and line is not None:
        say = tell_once("not-whole", f"{clean(line, 300)} {STATUS}")
    else:
        reason = (done.stderr or done.stdout).strip().splitlines()[-1:] or [f"exit {done.returncode}"]
        _fail.report(HOOK, f"today's scan could not be checked ({clean(reason[0], 200)})", next_step=BY_HAND)
    stale = next((ln for ln in done.stdout.splitlines() if ln.startswith(UPDATE_FAILED)), None)
    if stale is not None:
        say += tell_once("update", f"{clean(stale, 300)} The scans judge on the databases they have.")
    if say:
        print(json.dumps({"systemMessage": "local-security: " + " Also: ".join(say), "suppressOutput": True}))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception as exc:  # advisory: never block a session, but never stay silent either
        _fail.report(HOOK, exc)
