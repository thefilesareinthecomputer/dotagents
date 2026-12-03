#!/usr/bin/env python3
"""SessionStart hook: tell the user, at most once a day, when this station's installed seed is
behind its local agents checkout (hooks, settings keys, rules, status lines, skill links).

It never applies anything. Applying stays the user's call, after reading the plan.

Hook mode (SessionStart, startup): the first session of the day runs
`seed.py plan --harness claude-code --check` from ~/.agents, with a deadline, and:
  - exit 0 (station matches the checkout): prints nothing;
  - exit 1 with the plan's `check: needs action:` line: prints a systemMessage with the plan's
    action lines and the two apply commands;
  - anything else (no checkout, a crash, the deadline, an unreadable payload): prints a
    systemMessage saying the check could not run and why, so a check that did not run never
    passes for a clean one.
Later sessions that day print nothing: the day is recorded in ~/.claude/state/seed-drift-check/,
resolved from the account's home in the password database, so no environment variable moves it.
It compares the station with the local checkout only; whether the checkout is behind origin is
the pull's job. Only plan lines in the exact shape the seed scripts print are relayed; diff bodies,
which quote station files, never are.

--report runs the same check in the foreground (120 s limit) and prints the result, without
touching the once-a-day state.

Exit 0 on every hook path: the hook is advisory and never blocks a session.

Test inputs are flags, never environment variables, so nothing a settings file or a shell
profile sets can change where it looks or what day it thinks it is; the installed binding
passes none of them: --repo DIR, --state DIR, --today YYYY-MM-DD, --deadline SECONDS (at most 7).
"""
from __future__ import annotations

import argparse
import json
import os
import pwd
import re
import shlex
import stat
import subprocess
import sys
from datetime import date
from pathlib import Path

DEADLINE_S = 7.0        # with GRACE_S, under the binding's 10 s hook timeout
GRACE_S = 1.0
REPORT_DEADLINE_S = 120.0
MAX_LINES = 10
SEED = Path("skills") / "agent-cc-configs-sync" / "scripts" / "seed.py"
NEEDS_ACTION = "check: needs action: "

# Lines that name work, each anchored to the exact shape seed.py, seed_hooks.py and
# sync-skills.sh print. An allow-list, so diff bodies (which quote station files), parity lines
# and anything else in the plan never reach the session, even when they contain the same words.
EVENT = r"(PreToolUse|PostToolUse|PostToolUseFailure|SessionStart|SessionEnd|UserPromptSubmit|Stop|SubagentStop|Notification|PreCompact)"
ACTION = re.compile(
    r"^(copy|update|retired)\s+[\w.-]+( \((differs from the station copy|installed by an earlier run[^()]*)\))?$"
    r"|^(added|retired)\s+" + EVENT + r" \S+ (bash|python3) ~/\.claude/hooks/[\w.-]+$"
    r"|^missing\s+[a-z][^:]*:"                                   # a prerequisite line
    r"|^error\s+[A-Za-z][\w ()-]*: "                             # a row error
    r"|^([a-z/]+\s+[A-Za-z][\w ()-]*: )?~/[\w./-]+: (set |absent|present and differs|present without"
    r"|differs from|in parity but mode|retired rules still present)"      # seed.py row lines
    r"|^(?=.*\d+ (link global|link \(refresh\)|prune dangling))"          # sync-skills count line
    r"(\d+ (link ok|link \(refresh\)|link global|prune dangling|skip local)(, |$))+$"
    r"|^(prune dangling|link global)\s*: [\w.-]+$"                         # sync-skills entry line
    r"|^warning: (skills/nuke/scripts has uncommitted|the nuke install failed)"
    r"|^" + re.escape(NEEDS_ACTION) + r"[\w ,()-]+$")


def private_dir(folder: Path) -> None:
    """Create the state folder owner-only; refuse a symlink or another user's folder."""
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = os.lstat(folder)
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
        raise OSError(f"state folder is not a private directory: {folder}")


def action_lines(plan: str) -> list[str]:
    """The plan lines that name work, for display only."""
    keep = [line.strip()[:200] for line in plan.splitlines() if ACTION.search(line.strip())]
    return keep[:MAX_LINES]


def check(repo: Path, deadline: float) -> tuple[str, list[str]]:
    """("clean" | "drift" | "error", detail lines)."""
    seed = repo / SEED
    if not seed.is_file():
        return "error", [f"{seed} not found"]
    argv = [sys.executable, "-I", str(seed), "plan", "--harness", "claude-code", "--check"]
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import procguard
    try:
        p = procguard.run(argv, timeout=deadline, grace=GRACE_S, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return "error", [f"seed.py plan took longer than {deadline:g} s"]
    except OSError as e:
        return "error", [f"could not start seed.py: {e}"]
    if p.returncode == 0:
        return "clean", []
    if p.returncode == 1 and NEEDS_ACTION in p.stdout:
        return "drift", action_lines(p.stdout)
    # A traceback also exits 1; without the plan's own verdict line it is an error, not drift.
    last = (p.stderr.strip().splitlines() or p.stdout.strip().splitlines() or [""])[-1]
    return "error", [f"seed.py plan --check exited {p.returncode}: {last}"[:300]]


def message(repo: Path, status: str, detail: list[str]) -> str:
    if status == "drift":
        scripts = shlex.quote(str(repo / "skills" / "agent-cc-configs-sync" / "scripts"))
        work = [d for d in detail if not d.startswith(NEEDS_ACTION)]
        by_hand = [d for d in work if "by hand" in d]
        text = f"This station's installed seed is behind {repo}:\n  " + "\n  ".join(detail)
        if len(by_hand) < len(work) or not work:
            text += ("\nApply it with:\n"
                     + f"python3 {scripts}/seed_hooks.py apply --harness claude-code\n"
                     + f"python3 {scripts}/seed.py apply --harness claude-code")
        if by_hand:
            text += "\nLines that say \"by hand\" are yours to change; apply never touches them."
        return text
    return ("The seed drift check could not run: " + "; ".join(detail)
            + "\nRun: python3 ~/.claude/hooks/seed_drift_check.py --report")


def emit(text: str) -> None:
    print(json.dumps({"systemMessage": text}))


def hook(a: argparse.Namespace) -> int:
    try:
        payload = json.load(sys.stdin)
    except ValueError as e:
        emit(message(a.repo, "error", [f"the SessionStart payload is not JSON ({e})"]))
        return 0
    if not isinstance(payload, dict):
        emit(message(a.repo, "error", ["the SessionStart payload is not a JSON object"]))
        return 0
    if payload.get("hook_event_name") != "SessionStart" or payload.get("source", "startup") != "startup":
        return 0
    checked = a.state / "checked"
    try:
        private_dir(a.state)
        if checked.is_file() and checked.read_text(encoding="utf-8").strip() == a.today:
            return 0
        checked.write_text(a.today, encoding="utf-8")    # first, so a crash below cannot retry every session
    except OSError as e:
        emit(message(a.repo, "error", [f"state folder unusable: {e}"]))
        return 0
    status, detail = check(a.repo, a.deadline)
    if status != "clean":
        emit(message(a.repo, status, detail))
    return 0


def report(a: argparse.Namespace) -> int:
    status, detail = check(a.repo, REPORT_DEADLINE_S)
    print(f"seed: this station matches {a.repo}" if status == "clean" else message(a.repo, status, detail))
    return 0


def deadline_arg(raw: str) -> float:
    try:
        value = float(raw)
    except ValueError:
        value = 0.0
    if not 0 < value <= DEADLINE_S:
        raise argparse.ArgumentTypeError(f"must be a number of seconds in (0, {DEADLINE_S:g}], got {raw!r}")
    return value


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="seed_drift_check.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("--report", action="store_true", help="run the check now and print the result")
    ap.add_argument("--repo", type=Path, default=Path.home() / ".agents", help=argparse.SUPPRESS)
    # The account's home from the password database, not $HOME or $TMPDIR, so no env block can
    # move the once-a-day marker; ~/.claude/state is a folder agents are denied writing to.
    home = Path(pwd.getpwuid(os.getuid()).pw_dir)
    ap.add_argument("--state", type=Path, default=home / ".claude" / "state" / "seed-drift-check",
                    help=argparse.SUPPRESS)
    ap.add_argument("--today", default=date.today().isoformat(), help=argparse.SUPPRESS)
    ap.add_argument("--deadline", type=deadline_arg, default=DEADLINE_S, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)     # a bad flag exits 2: flags come only from a person or a test
    try:
        return report(a) if a.report else hook(a)
    except Exception as e:  # advisory: never block a session, but never pass silently either
        emit(f"The seed drift check failed: {type(e).__name__}: {e}")
        return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
