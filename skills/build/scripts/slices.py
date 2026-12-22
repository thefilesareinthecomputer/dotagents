#!/usr/bin/env python3
"""slices: build in slices that are each validated before the next starts, then cross-validated.

Purpose: keep one tracked build's record, so each slice is proven by its command before the next starts.
Radius: run by hand or by the build skill, in one git repo. Reads git, the ledger and the spec it names;
runs the acceptance commands given to it; writes only under tasks/build/ and, at `final`, tasks/reviews/.
It refuses a step whose gate fails; it never commits, pushes or edits code.

  start  SLUG TITLE --accept CMD   open the next slice with the command that proves it done; the
                                   command must FAIL now (red before green), or pass now with
                                   --keeps for a slice that must keep a behavior (a refactor)
  close  SLUG [--review FILE|--last|--defer-review]
                                   the slice has a commit and nothing uncommitted; its acceptance
                                   command and every earlier slice's pass at HEAD (each command once
                                   per commit; an earlier --real slice waits for final) and are
                                   saved; then FILE, the build-reviewer's
                                   review of this slice at HEAD, says pass. Only then is it
                                   closed. Count-based stops require BUILD_STRICT_REVIEW=1.
                                   --last closes the build's last slice with no review of its own:
                                   the final review covers it
  final  SLUG --suite CMD          nothing is uncommitted, every slice's command passes at HEAD (rerun
                                   only when HEAD moved past the last close), and the repo's full
                                   suite CMD passes once at HEAD, recorded in the ledger
  final  SLUG --review FILE        the suite passed at HEAD, and FILE is the build-reviewer-final
                                   subagent's JSON review, naming HEAD and passing every slice and the build. Then the
                                   ledger is archived
  design SLUG --req R --note TEXT --user-said TEXT
                                   a requirement whose reviews failed twice (a slice's or the final's)
                                   stops every new slice and review until this records what the design
                                   assumes, what the failures share, and the user's answer to it
  status [SLUG]                    the ledger, one line per slice; with no SLUG, the builds in progress
  show   SLUG | --ledger PATH      the build as a step list: a header with the count and the current
                                   activity, then a row per slice: its mark (○ not started, ◐ being
                                   worked on, ● completed and waiting for its review, ✓ validated, ✗ its
                                   latest gate failed), a cell per gate (▰ passed, ▱ not yet, ✗ failed)
                                   and its title; the open slice's gates by name beneath it, and the
                                   closing gates once every slice is closed. With `start --spec PATH`
                                   the rows are that spec's plan rows. --color styles it for a status
                                   line. Reads the ledger, its saved runs and the spec only: no git
  gate   SLUG NAME --cmd CMD | --status pass|fail [--note TEXT]
                                   record an external skill gate (sanitize, security, skill-gate,
                                   cli-probe, hook-check) in the build ledger at HEAD so `show`
                                   displays every gate an increment takes in one place
  park   SLUG --reason TEXT        set aside a build that is stopped, with the reason: its ledger and
                                   saved runs move to tasks/build/_parked/, so it is no longer a build
                                   in progress (no status line shows it, no session close names it)
  resume SLUG                      bring a parked build back as it was, to work on it again

The ledger is tasks/build/SLUG.json and each saved run is tasks/build/SLUG/; `final` moves both to
tasks/reviews/<date>-build-SLUG/, the build's record. A build leaves tasks/build/ only by `final`
or `park`: one that is stopped is parked, never left there as if it were in progress.

Exit codes: 0 done; 1 refused (the message names the step that fixes it); 2 usage.

Example: python3 slices.py start kg-gate "refuse a regressed commit" --accept "python3 -m unittest discover -s tests"
         python3 slices.py show kg-gate
         python3 slices.py final kg-gate --suite "python3 tests/run_all.py"
"""
from __future__ import annotations

import argparse
import contextlib
import datetime
import errno
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import procguard  # noqa: E402

LEDGERS = "tasks/build"
STOP_AFTER = 3          # failing reviews of one slice before it goes to the user (the user, 2026-12-13)
DESIGN_AFTER = 2        # failing reviews of one requirement before its design goes to the user (the user, 2026-12-15)
ARCHIVE = "tasks/reviews"
PARKED = LEDGERS + "/_parked"   # builds set aside with `park`; no slug holds "_", so none can be named this
SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,62}\Z")   # \Z: a `$` would let a trailing newline through
GIT_TIMEOUT = 60
GUARD_TIMEOUT = 15      # one Bash guard's verdict on one acceptance command
# Commands whose result does not depend on the code.
TRIVIAL = re.compile(r"^\s*(?:true|false|:|exit\s+\d+|echo\b.*|printf\b.*|test\s+\d+\s+-\w+\s+\d+)\s*$")
NOT_RED = {124: "it timed out", 126: "it could not be run", 127: "its command was not found"}
# A test file, by path: put back with the code at C3 would hide the code's effect, so it stays.
TEST_PATH = re.compile(r"(?:^|/)(?:tests?|__tests__)/|(?:^|/)test_[^/]*$|_test\.[^/]+$|\.test\.[^/]+$")
DOC_PREFIXES = ("docs/", "kb/")
DOC_EXTS = (".md", ".txt")
DOC_FILES = frozenset({"README.md", "CHANGELOG.md", "CONTRIBUTING.md"})
SLICE_REVIEWER, FINAL_REVIEWER = "build-reviewer", "build-reviewer-final"
# show: the plan table is read by the spec skill's own checker, found beside this skill.
SPEC_SCRIPTS = HERE.parents[1] / "spec" / "scripts"
PASS, FAIL, WAIT = "✓", "✗", "○"
# A row's mark, by what the ledger and its saved runs say of the slice. `completed` is green by its
# own command and waiting for the review that validates it (its own, or the final review's).
MARK = {"todo": WAIT, "working": "◐", "completed": "●", "validated": PASS, "failed": FAIL}
CELL = {PASS: "▰", FAIL: FAIL, WAIT: "▱"}      # one per gate, on the slice's row
NO_GATES = "▱▱▱▱"                               # a row not started: none of its gates has run
BOLD, DIM, GREEN, RED, RESET = "\033[1m", "\033[2m", "\033[32m", "\033[31m", "\033[0m"
MARK_STYLE = {"todo": DIM, "working": BOLD, "validated": GREEN, "failed": RED}
TITLE_STYLE = {"todo": DIM, "working": BOLD}
CELL_STYLE = {"▰": GREEN, FAIL: RED, "▱": DIM}
SHOW_ROWS = 6           # slice rows on screen, in a window around the open slice
MAX_READ = 1 << 20      # bytes of a ledger or a spec read whole; each is a few kilobytes
MIN_WIDTH = 20


class Refused(Exception):
    """A gate refuses; the message says why and what to run instead."""


class Usage(Exception):
    """Called wrongly."""


def git(repo: Path, *args: str) -> str:
    # A short git query starts nothing that outlives it, so it runs without procguard's watchdog
    # (a Python start per call); the acceptance commands and guards, which are shells, keep it.
    p = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=GIT_TIMEOUT,
                       stdin=subprocess.DEVNULL)
    if p.returncode != 0:
        raise Refused(f"git {' '.join(args)} failed: {p.stderr.strip()}")
    return p.stdout


def ledger_path(repo: Path, slug: str) -> Path:
    if not SLUG.match(slug):
        raise Usage(f"slug {slug!r}: lowercase letters, digits and hyphens, starting with a letter or digit")
    return repo / LEDGERS / f"{slug}.json"


def load(repo: Path, slug: str, must_exist: bool = True) -> dict:
    path = ledger_path(repo, slug)
    if not path.exists():
        held = parked_hint(repo, slug)
        if held:
            raise Refused(held)
        if must_exist:
            raise Refused(f"no build {slug!r} ({path.relative_to(repo)} is missing); open its first slice"
                          f" with `slices.py start {slug} TITLE --accept CMD`")
        return {"slug": slug, "slices": []}
    return read_json(path, str(path.relative_to(repo)))


def read_small(path: Path) -> str:
    """A ledger's or a spec's text. Both come with the repo, a cloned one included, and a status
    line reads them on a timer, so neither is read unless it is a regular file of at most MAX_READ
    bytes: never a device or a pipe, which would hang the read or never end it. OSError says why."""
    if not stat.S_ISREG(path.stat().st_mode):
        raise OSError(errno.EINVAL, "it is not a regular file")
    with path.open("rb") as fh:
        raw = fh.read(MAX_READ + 1)
    if len(raw) > MAX_READ:
        raise OSError(errno.EFBIG, f"it is larger than {MAX_READ} bytes")
    return raw.decode("utf-8")


def spec_file(repo: Path, path: Path) -> Path:
    """The spec a build names, links followed: a file inside the repo. ValueError says why not."""
    named = path.resolve()
    if repo.resolve() not in named.parents:
        raise ValueError("is outside this repo")
    if not named.is_file():
        raise ValueError("is not a file")
    return named


def read_json(path: Path, shown: str) -> dict:
    try:
        return json.loads(read_small(path))
    except OSError as e:
        raise Refused(f"cannot read {shown}: {e.strerror}")
    except ValueError as e:
        raise Refused(f"{shown} is not valid JSON ({e}); restore it from git")


def replace_file(dest: Path, raw: bytes) -> None:
    """Write through a new temporary file and a rename: a reader never sees half a file, a failed
    write leaves the old one whole, and a link at `dest` is replaced, never followed."""
    tmp = None
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=dest.parent, prefix=dest.name + ".")   # new file, never a link
        with os.fdopen(fd, "wb") as fh:
            fh.write(raw)
        os.replace(tmp, dest)
        tmp = None
    finally:
        if tmp is not None:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(tmp)


def save(repo: Path, ledger: dict) -> None:
    path = ledger_path(repo, ledger["slug"])
    try:
        replace_file(path, (json.dumps(ledger, indent=1) + "\n").encode("utf-8"))
    except OSError as e:
        raise Refused(f"cannot write the ledger {path.relative_to(repo)}: {e.strerror}; the ledger is as it"
                      " was before this step. Free that path, then run the step again")


def uncommitted(repo: Path) -> list[str]:
    """Tracked changes and untracked files outside the build's own ledger folder."""
    rows = git(repo, "status", "--porcelain", "--untracked-files=all").splitlines()
    return [r for r in rows if not r[3:].startswith(LEDGERS + "/")]


def _agy_guards(path: Path) -> list[tuple[str, str]]:
    """PreToolUse shell hooks from a user-level Antigravity hooks.json file."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as e:
        raise Refused(f"cannot read the Antigravity hooks in {path} ({e}), so no command runs")
    if not isinstance(data, dict):
        raise Refused(f"Antigravity hooks in {path} must be a JSON object, so no command runs")
    out: list[tuple[str, str]] = []
    for cfg in data.values():
        if not isinstance(cfg, dict) or cfg.get("enabled") is False:
            continue
        for entry in cfg.get("PreToolUse") or []:
            if not isinstance(entry, dict):
                continue
            matcher = entry.get("matcher") or ""
            pat = ".*" if matcher in ("", "*") else matcher
            try:
                matched = bool(re.search(pat, "run_command"))
            except re.error as e:
                raise Refused(f"invalid matcher {matcher!r} in {path} ({e}), so no command runs")
            if matched:
                for h in entry.get("hooks") or []:
                    if isinstance(h, dict) and h.get("type", "command") == "command" and h.get("command"):
                        out.append(("antigravity", h["command"]))
    return out


def bash_guards() -> list[tuple[str, str]]:
    """The harness's user-level PreToolUse shell hook commands, as (harness, command) pairs; []
    when none are configured. Reads only user-level settings/hooks (never untrusted repo files)."""
    guards: list[tuple[str, str]] = []
    settings = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "settings.json"
    try:
        hooks = json.loads(settings.read_text(encoding="utf-8")).get("hooks", {}).get("PreToolUse", [])
    except FileNotFoundError:
        hooks = []
    except (OSError, ValueError) as e:
        raise Refused(f"cannot read the Bash guards in {settings} ({e}), so no command runs")
    guards += [("claude-code", h["command"]) for entry in hooks if re.search(entry.get("matcher") or ".*", "Bash")
               for h in entry.get("hooks", []) if h.get("type") == "command" and h.get("command")]
    agy_global = Path(os.environ.get("AGY_CONFIG_DIR") or Path.home() / ".gemini" / "config") / "hooks.json"
    guards += _agy_guards(agy_global)
    return guards


def guard(repo: Path, cmd: str) -> None:
    """Refuse a command any shell guard denies, the way the harness would before running it."""
    guards = bash_guards()
    if not guards:
        print("slices: no Bash guard is configured, so the acceptance command runs unguarded",
              file=sys.stderr)
        return
    cc_payload = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": str(repo),
                             "session_id": "slices", "tool_input": {"command": cmd}})
    agy_payload = json.dumps({"hookEventName": "PreToolUse", "cwd": str(repo), "conversationId": "slices",
                              "toolCall": {"name": "run_command", "args": {"CommandLine": cmd}}})
    for harness, hook in guards:
        payload = agy_payload if harness == "antigravity" else cc_payload
        env = {**os.environ, "HOOK_HARNESS": harness}
        try:
            p = procguard.run(["sh", "-c", hook], input=payload, capture_output=True, text=True,
                              cwd=repo, env=env, timeout=GUARD_TIMEOUT)
        except subprocess.TimeoutExpired:
            raise Refused(f"a Bash guard gave no answer within {GUARD_TIMEOUT} s, so `{cmd}` did not run")
        try:
            out = json.loads(p.stdout) if p.stdout.strip() else {}
        except ValueError:
            out = {}
        decision = ((out.get("hookSpecificOutput") or {}).get("permissionDecision")
                    or out.get("decision"))
        if p.returncode == 2 or decision in ("deny", "block", "ask", "force_ask"):
            why = (p.stderr.strip() or json.dumps(out))[:400]
            raise Refused(f"a Bash guard refused the acceptance command `{cmd}`: {why}")


def digest(cmd: str) -> str:
    return hashlib.sha256(cmd.encode("utf-8")).hexdigest()


def same_command(s: dict) -> None:
    """The ledger is a file that gets executed: a command edited after `start` is refused."""
    if s.get("accept_sha") != digest(s["accept"]):
        raise Refused(f"S{s['n']}'s acceptance command in the ledger is not the one it started with;"
                      " restore the ledger from git, or start a new slice with the new command")


def run_accept(repo: Path, cmd: str, out: Path, timeout: float) -> int:
    """Run one acceptance command from the repo root, after the Bash guards pass it, and save what
    it printed, with its exit code."""
    guard(repo, cmd)
    print(f"slices: running `{cmd}`", file=sys.stderr)
    out.parent.mkdir(parents=True, exist_ok=True)
    head = git(repo, "rev-parse", "HEAD").strip()
    try:
        p = procguard.run(["sh", "-c", cmd], cwd=repo, capture_output=True, text=True, timeout=timeout)
        code, text = p.returncode, p.stdout + p.stderr
    except subprocess.TimeoutExpired:
        code, text = 124, f"no result within {timeout:g} s\n"
    # Through a rename, so `show` never reads half a run.
    replace_file(out, scrub(f"command: {cmd}\nat: {head}\nexit: {code}\n\n{text}").encode("utf-8"))
    return code


def scrub(record: str) -> str:
    """A saved run's text: it is archived into tasks/reviews and committed, so the temp folder is
    written as $TMPDIR and the home folder as ~."""
    # The temp folder before the home folder: on some systems the first sits inside the second.
    for tmp in sorted({tempfile.gettempdir(), os.path.realpath(tempfile.gettempdir())}, key=len, reverse=True):
        record = record.replace(tmp, "$TMPDIR")
    return re.sub(re.escape(str(Path.home())) + r"(?=/|\b|$)", "~", record)


def without_change(repo: Path, slug: str, s: dict, head: str, timeout: float) -> None:
    """C3: in a throwaway worktree at HEAD, put the slice's non-test files back as they were at its
    start and require its command to fail there; a command that still passes does not prove them."""
    n = f"S{s['n']}"
    changed = [f for f in git(repo, "diff", "--no-renames", "--name-only", s["start"], "HEAD").splitlines()
               if f and not f.startswith(LEDGERS + "/")]
    code_files = [f for f in changed if not TEST_PATH.search(f)]
    if not code_files:
        raise Refused(f"{n} changed only test files ({', '.join(changed[:5])}), so nothing shows its command"
                      " depends on a code change; commit the code its test proves, or start the slice with"
                      " --keeps when it only keeps a behavior")
    out = repo / LEDGERS / slug / f"{n}-without.txt"
    tmp = tempfile.mkdtemp(prefix="slices-without-")
    wt = Path(tmp) / "wt"
    try:
        git(repo, "worktree", "add", "--detach", "-q", str(wt), head)
        at_start = set(git(repo, "ls-tree", "-r", "--name-only", s["start"], "--", *code_files).splitlines())
        for f in code_files:
            if f in at_start:
                git(wt, "checkout", s["start"], "--", f)
            else:   # through git, which never follows a symlink out of the worktree
                git(wt, "rm", "-q", "-f", "--ignore-unmatch", "--", f)
        code = run_accept(wt, s["accept"], out, timeout)
    finally:
        # cleanup never raises, so an error above is the one reported
        for args in (["worktree", "remove", "--force", str(wt)], ["worktree", "prune"]):
            try:
                subprocess.run(["git", "-C", str(repo), *args], capture_output=True, timeout=GIT_TIMEOUT,
                               stdin=subprocess.DEVNULL)
            except subprocess.TimeoutExpired:
                print(f"slices: git {args[0]} {args[1]} timed out; `git worktree prune` clears {wt}",
                      file=sys.stderr)
        shutil.rmtree(tmp, ignore_errors=True)
    files = ", ".join(code_files[:5]) + (" and more" if len(code_files) > 5 else "")
    if code == 0:
        raise Refused(f"{n}'s command passes without {n}'s non-test changes ({files}), so it does not prove"
                      f" them ({out.relative_to(repo)}). Make its test exercise the change, commit, and close"
                      " again")
    if code in NOT_RED:
        raise Refused(f"{n}'s command could not be checked without {n}'s changes: {NOT_RED[code]} (exit"
                      f" {code}, {out.relative_to(repo)}). Fix what stops it running, commit, and close again")


def replan(repo: Path, slug: str, title: str, accept: str, timeout: float, req: str = "") -> str:
    """Swap the open slice's command, when a review or a run shows it tests the wrong thing. The new
    command must fail at the slice's start (pass there, for --keeps); the old one is kept in the
    ledger for the reviewer, and failing reviews still count toward the user's stop."""
    ledger = load(repo, slug)
    open_ = [s for s in ledger["slices"] if s["state"] == "open"]
    if not open_:
        raise Refused(f"no open slice in {slug} to re-plan; start one without --replan")
    s = open_[0]
    n = f"S{s['n']}"
    if TRIVIAL.match(accept):
        raise Refused(f"`{accept}` passes or fails whatever the code does, so it proves nothing")
    out = repo / LEDGERS / slug / f"{n}-replan-start.txt"
    tmp = tempfile.mkdtemp(prefix="slices-replan-")
    wt = Path(tmp) / "wt"
    try:
        git(repo, "worktree", "add", "--detach", "-q", str(wt), s["start"])
        code = run_accept(wt, accept, out, timeout)
    finally:
        subprocess.run(["git", "-C", str(repo), "worktree", "remove", "--force", str(wt)],
                       capture_output=True, timeout=GIT_TIMEOUT, stdin=subprocess.DEVNULL)
        subprocess.run(["git", "-C", str(repo), "worktree", "prune"], capture_output=True,
                       timeout=GIT_TIMEOUT, stdin=subprocess.DEVNULL)
        shutil.rmtree(tmp, ignore_errors=True)
    keeps = s.get("kind") == "keeps"
    if code in NOT_RED or (keeps and code != 0) or (not keeps and code == 0):
        want = "pass" if keeps else "fail for the missing behavior"
        raise Refused(f"`{accept}` exited {code} at {n}'s start ({out.relative_to(repo)}), but must {want}"
                      " there" + ("; it already passes at " + n + "'s start, so it proves nothing" if code == 0
                                  and not keeps else ""))
    s.setdefault("replanned", []).append({"accept": s["accept"], "title": s["title"],
                                          "at": git(repo, "rev-parse", "HEAD").strip()})
    for f in s.get("review_failed", []):
        f["replanned"] = True   # a pass at the commit it failed is now a review of the new command
    s.update(title=title, accept=accept, accept_sha=digest(accept), start_exit=code)
    reqs = [r.strip() for r in req.split(",") if r.strip()]
    if reqs:   # a re-planned slice can prove other requirements than the first plan said
        s["reqs"] = reqs
    s.pop("green_at", None)
    for stale in (repo / LEDGERS / slug).glob(f"{n}-with-*.txt"):
        with contextlib.suppress(OSError):
            stale.unlink()
    save(repo, ledger)
    return (f"{n} re-planned: {title}\n  `{accept}` exits {code} at {n}'s start; close it again, then one"
            " new build-reviewer reads it")


def blamed(slices: list[dict], failed: list[str], reqs: list[str]) -> list[str]:
    """The requirements a failing final review counts against, from `failed` (its failed slices as
    S<n> and its failed requirements): each requirement it fails by name, and every requirement of a
    failed slice none of whose requirements it fails by name, so a failed slice always counts."""
    by_name = {r for r in failed if r in reqs}
    out = set(by_name)
    for s in slices:
        proves = s.get("reqs", [])
        if f"S{s['n']}" in failed and not by_name.intersection(proves):
            out.update(proves)
    return sorted(out)


def strict_review() -> bool:
    """Opt in to the original count-based approval gates."""
    return os.environ.get("BUILD_STRICT_REVIEW") == "1"


def stopped(ledger: dict) -> dict[str, int]:
    """Requirements with DESIGN_AFTER failing reviews (a slice's, or the final's as `blamed` counts
    it) since their last design note, each with its count of failing reviews."""
    if not strict_review():
        return {}
    fails: dict[str, int] = {}
    for s in ledger["slices"]:
        for r in s.get("reqs", []):
            fails[r] = fails.get(r, 0) + len(s.get("review_failed", []))
    for f in ledger.get("final_failed", []):
        for r in f["reqs"]:
            fails[r] = fails.get(r, 0) + 1
    noted = {d["req"]: d["after"] for d in ledger.get("designs", [])}
    return {r: n for r, n in sorted(fails.items()) if n - noted.get(r, 0) >= DESIGN_AFTER}


def design_stop(slug: str, reqs: dict[str, int], hit: bool) -> str:
    """What to do when requirements are stopped: `hit` says this review is the one that stopped them."""
    return "; ".join(
        (f"{r} has failed review twice ({n} failing reviews)" if hit else
         f"{r} is stopped for a design note ({n} failing reviews)")
        + f": stop patching. Write what the design assumes and what the failures share, take it to the"
          f" user, and record both with `slices.py design {slug} --req {r} --note TEXT --user-said TEXT`"
        for r, n in reqs.items())


def design(repo: Path, slug: str, req: str, note: str, said: str) -> str:
    ledger = load(repo, slug)
    if not note.strip() or not said.strip():
        raise Usage("design needs the note (what the design assumes, what the failures share) and the"
                    " user's answer to it, both non-empty")
    held = stopped(ledger)
    if req not in held:
        raise Refused(f"{req} is not stopped for a design note in {slug}; one is asked for after"
                      f" {DESIGN_AFTER} failing reviews of a requirement")
    ledger.setdefault("designs", []).append({"req": req, "note": note.strip(), "user_said": said.strip(),
                                             "after": held[req], "at": git(repo, "rev-parse", "HEAD").strip()})
    save(repo, ledger)
    return f"{req}: design note and the user's answer recorded; its slices and reviews go on"


def rerun(repo: Path, slug: str, slices: list, name: str, timeout: float) -> list[str]:
    """Run each slice's command once at HEAD (a command two slices share runs once), saving each run
    as <name>-S<k>.txt; return the slices whose command fails."""
    broken, seen = [], {}
    for s in slices:
        same_command(s)
        if s["accept"] not in seen:
            out = repo / LEDGERS / slug / f"{name}-S{s['n']}.txt"
            seen[s["accept"]] = (run_accept(repo, s["accept"], out, timeout), out)
        code, out = seen[s["accept"]]
        if code != 0:
            broken.append(f"S{s['n']} ({s['title']}): see {out.relative_to(repo)}")
    return broken


def start(repo: Path, slug: str, title: str, accept: str, keeps: bool, timeout: float,
          req: str = "", real: bool = False, spec: Path | None = None) -> str:
    if not accept.strip():
        raise Usage("--accept needs the command that proves this slice done")
    if spec is not None:
        try:
            named = spec_file(repo, spec)
        except ValueError as e:
            raise Usage(f"--spec {spec} {e}; give the path of the spec whose plan this build follows")
    reqs = [r.strip() for r in req.split(",") if r.strip()]
    bad = [r for r in reqs if not re.fullmatch(r"R\d+", r)]
    if bad:
        raise Usage(f"--req {', '.join(bad)}: bad requirement id; give the spec's ids, such as R1,R2")
    ledger = load(repo, slug, must_exist=False)
    open_ = [s for s in ledger["slices"] if s["state"] == "open"]
    if open_:
        raise Refused(f"S{open_[0]['n']} ({open_[0]['title']}) is still open; close it with"
                      f" `slices.py close {slug}` before starting another")
    held = stopped(ledger)
    if held:
        raise Refused(design_stop(slug, held, hit=False))
    dirty = uncommitted(repo)
    if dirty:
        raise Refused("uncommitted work outside the ledger, which would blur where this slice starts:\n  "
                      + "\n  ".join(dirty[:10]) + "\nCommit it or set it aside, then start the slice")
    if TRIVIAL.match(accept):
        raise Refused(f"`{accept}` passes or fails whatever the code does, so it proves nothing; give"
                      " the command that runs the slice's test or check")
    n = len(ledger["slices"]) + 1
    # Red before green: a command that already passes cannot show this slice did anything. A slice
    # that must keep a behavior (a refactor) says so with --keeps, and then must pass now.
    out = repo / LEDGERS / slug / f"S{n}-start.txt"
    code = run_accept(repo, accept, out, timeout)
    if not keeps and code in NOT_RED:
        raise Refused(f"`{accept}` exited {code} ({NOT_RED[code]}), which is not a test failing; fix the"
                      f" command so it runs and fails for the missing behavior ({out.relative_to(repo)})")
    if keeps and code != 0:
        raise Refused(f"--keeps: `{accept}` must pass before the slice starts, and exited {code}"
                      f" ({out.relative_to(repo)}). Fix the baseline first, or drop --keeps")
    if not keeps and code == 0:
        out.unlink()
        raise Refused(f"`{accept}` already passes, so it cannot show this slice did anything. Give a"
                      " command that fails until the slice is done (a new test), or --keeps for a"
                      " slice that must keep a behavior unchanged")
    ledger["slices"].append({"n": n, "title": title, "accept": accept, "accept_sha": digest(accept),
                             "state": "open",
                             "kind": "keeps" if keeps else "changes", "start_exit": code,
                             "start": git(repo, "rev-parse", "HEAD").strip(),
                             **({"reqs": reqs, "real": real} if reqs or real else {})})
    if spec is not None:   # named once; `show` lists this spec's plan rows
        ledger["spec"] = named.relative_to(repo.resolve()).as_posix()
    save(repo, ledger)
    return f"S{n} open: {title}\n  `{accept}` exits {code} now; done when it exits 0 after a commit"


def close(repo: Path, slug: str, timeout: float, review: Path | None = None, user_ok: bool = False,
          last: bool = False, no_subagent_hook: bool = False, defer: bool = False) -> str:
    ledger = load(repo, slug)
    open_ = [s for s in ledger["slices"] if s["state"] == "open"]
    if not open_:
        raise Refused(f"no open slice in {slug}; start one with `slices.py start {slug} TITLE --accept CMD`")
    s = open_[0]
    dirty = uncommitted(repo)
    if dirty:
        raise Refused(f"S{s['n']}'s work is not committed, so the commit gates have not run on it:\n  "
                      + "\n  ".join(dirty[:10]) + "\nCommit it, then close the slice")
    changed = git(repo, "diff", "--name-only", s["start"], "HEAD").split()
    if not [f for f in changed if not f.startswith(LEDGERS + "/")]:
        raise Refused(f"S{s['n']} has no committed change since it started, so there is no work to"
                      " close. Commit the slice's work first")
    out = repo / LEDGERS / slug / f"S{s['n']}.txt"
    n = f"S{s['n']}"
    head = git(repo, "rev-parse", "HEAD").strip()
    failed = s.setdefault("review_failed", [])
    if defer:
        if strict_review():
            raise Refused("Strict mode needs a slice review. Use close without --defer-review.")
        if last or review or user_ok:
            raise Usage("Use --defer-review alone with close SLUG")
        if any(same_code(repo, f["at"], head) and not f.get("replanned") for f in failed):
            raise Refused("Fix the failed review in a new commit before deferring review.")
    if last and (review is not None or user_ok):
        raise Usage("--last hands this slice's review to the final review; drop --review and --user-ok")
    if last and failed:
        raise Refused(f"{n} failed its own review, so it closes on its own passing review, not --last")
    # Every command runs once per commit: a second `close` at the same HEAD (the one carrying the
    # review) reuses the green run instead of repeating it.
    if not same_code(repo, s.get("green_at"), head):
        same_command(s)
        code = run_accept(repo, s["accept"], out, timeout)
        if code != 0:
            raise Refused(f"{n}'s acceptance command exited {code}; the output is in"
                          f" {out.relative_to(repo)}. Fix the work, commit, and close again")
        earlier = [e for e in ledger["slices"]
                   if not defer and e["state"] == "closed" and e["accept"] != s["accept"] and not e.get("real")]
        broken = rerun(repo, slug, earlier, f"{n}-with", timeout)
        if broken:
            raise Refused("these earlier slices fail at HEAD, so this slice broke them:\n  "
                          + "\n  ".join(broken) + "\nFix it in this slice, commit, and close again")
        for e in earlier:
            e["green_at"] = head
        if s.get("kind") != "keeps":
            without_change(repo, slug, s, head, timeout)
        s["green_at"] = head
        save(repo, ledger)
    if last or defer:
        s.update(state="closed", end=head, result=str(out.relative_to(repo)), review="final")
        save(repo, ledger)
        if defer:
            return f"{n} tested. Review deferred to final. Continue the plan or run final {slug} --suite CMD."
        return (f"{n} closed as the last slice: `{s['accept']}` passed; its"
                f" review is the final review's. Next: `slices.py final {slug} --suite CMD`")
    # Green by its own command; now one fresh reader judges whether the command tests what the
    # slice claims. Asked for only once the slice is green, so no review is spent on red work.
    if review is None:
        raise Refused(f"{n}'s required close checks pass; now spawn the {SLICE_REVIEWER} for"
                      f" {n} alone (SKILL.md, \"Each slice\", step 6) and run"
                      f" `slices.py close {slug} --review /tmp/build-review-{slug}-{n}.json`,"
                      f" or `close {slug} --last` when this is the build's last slice")
    held = {r: n for r, n in stopped(ledger).items() if r in s.get("reqs", [])}
    if held:
        raise Refused(design_stop(slug, held, hit=False))
    data, raw, sha = read_review(review, SLICE_REVIEWER)
    verdict = str(data.get("verdict", "")).lower()
    named = data.get("slice")
    problems = ([] if str(named) == n else
                ["it names no slice" if named in (None, "") else f"it is about {named}, not {n}"]) \
        + ([] if same_code(repo, str(data.get("at", "")).lower(), head) else
           [f"`at` is not {head[:12]}, so it is about another commit"]) \
        + ([] if verdict in ("pass", "fail") else ["no `verdict` of pass or fail"])
    if problems:
        raise Refused(f"{review} is not a review of {n} at HEAD: " + "; ".join(problems)
                      + f"; spawn the build-reviewer for {n} at {head[:12]} and pass the file it names, unedited")
    def stop() -> str:
        return (f"{n} failed review three times; stop here and take the three reviews ("
                + ", ".join(f["kept"] for f in failed[:STOP_AFTER]) + ") to the user, who decides whether to fix,"
                " re-plan or drop the slice. Only on the user's word: a new commit, a passing review of it,"
                f" and `slices.py close {slug} --review FILE --user-ok`")
    if any(f["sha256"] == sha for f in failed):
        raise Refused(f"{review} is a failing review already counted for {n}; fix what it names in a new"
                      " commit and spawn one new build-reviewer")
    if verdict == "fail":
        failed.append({"at": head, "sha256": sha,
                       "kept": keep(repo, raw, repo / LEDGERS / slug / f"{n}-review-fail-{len(failed) + 1}.json")})
        save(repo, ledger)
        why = str(data.get("reason", "")).strip() or "no reason given"
        held = {r: n for r, n in stopped(ledger).items() if r in s.get("reqs", [])}
        if held and len(failed) < STOP_AFTER:
            raise Refused(f"the review fails {n}: {why}. {design_stop(slug, held, hit=True)}")
        if strict_review() and len(failed) >= STOP_AFTER:
            raise Refused(f"{stop()} (this time: {why})")
        raise Refused(f"the review fails {n}: {why}. Fix that in a new commit, then one new build-reviewer"
                      f" reads {n} and you close once more"
                      + ("; a third fail goes to the user" if strict_review() else ""))
    if any(same_code(repo, f["at"], head) and not f.get("replanned") for f in failed):
        raise Refused(f"the review failed this commit ({head[:12]}), so a pass of it is not a fix; fix what"
                      " the failing review names in a new commit and spawn one new build-reviewer")
    if strict_review() and len(failed) >= STOP_AFTER and not user_ok:
        raise Refused(f"{n} is stopped for the user. {stop()}")
    if user_ok and len(failed) < STOP_AFTER:
        raise Refused("--user-ok is only for a slice stopped after three failing reviews; drop the flag")
    kept = keep(repo, raw, repo / LEDGERS / slug / f"{n}-review.json")
    s.update(state="closed", end=head, result=str(out.relative_to(repo)), review=kept)
    if user_ok:
        s["user_ok"] = True
    save(repo, ledger)
    return (f"{n} closed: `{s['accept']}` exit 0 ({out.relative_to(repo)}), review pass ({kept})"
            + (f"; closed on the user's word after {len(failed)} failing reviews" if user_ok else ""))


def requirements(slices: list) -> list[str]:
    """The spec requirement ids the slices name (`start --req`), in number order."""
    return sorted({r for s in slices for r in s.get("reqs", [])}, key=lambda r: int(r[1:]))


def same_code(repo: Path, at: str | None, head: str) -> bool:
    """True when `at` is HEAD, or the commits since touch only tasks/ (plan text, notes, this
    ledger): used for review binding and failed-review checks."""
    if not at or len(at) < 12:  # none, or a prefix short enough to name almost any commit
        return False
    if head.startswith(at) or at.startswith(head):
        return True
    try:
        changed = git(repo, "diff", "--no-renames", "--name-only", at, head).split()
    except Refused:  # an unknown commit: treat it as different, so the check runs again
        return False
    return all(path.startswith("tasks/") for path in changed)


def _is_non_code_doc(path: str) -> bool:
    return (path.startswith("tasks/")
            or path in DOC_FILES
            or (path.startswith(DOC_PREFIXES) and path.endswith(DOC_EXTS)))


def same_executable_code(repo: Path, at: str | None, head: str) -> bool:
    """True when `at` is HEAD, or commits since touch only tasks/ or markdown/text docs under
    docs/, kb/, or top-level README/CHANGELOG/CONTRIBUTING (never executable code)."""
    if not at or len(at) < 12:
        return False
    if head.startswith(at) or at.startswith(head):
        return True
    try:
        changed = git(repo, "diff", "--no-renames", "--name-only", at, head).split()
    except Refused:
        return False
    return all(_is_non_code_doc(path) for path in changed)


def final(repo: Path, slug: str, review: Path | None, timeout: float, suite: str | None = None,
          no_subagent_hook: bool = False) -> str:
    if review is None and suite is None:
        raise Usage("final needs --suite CMD (the repo's full test suite, run once at HEAD),"
                    " --review FILE, or both")
    ledger = load(repo, slug)
    slices = ledger["slices"]
    if not slices:
        raise Refused(f"{slug} has no slices to cross-validate")
    open_ = [s for s in slices if s["state"] == "open"]
    if open_:
        raise Refused(f"S{open_[0]['n']} is still open; close it before the final check")
    reqs = requirements(slices)
    unproven = [r for r in reqs if not any(r in s.get("reqs", []) and s.get("real") for s in slices)]
    if unproven:
        raise Refused(", ".join(f"{r} has no closed slice on the real target" for r in unproven)
                      + "; add a slice that runs on it (`start --req R<n> --real`), or take the"
                      " requirement to the user as one no command can check")
    dirty = uncommitted(repo)
    if dirty:
        raise Refused("uncommitted work, which the reruns would count:\n  " + "\n  ".join(dirty[:10])
                      + "\nCommit it or set it aside, then run final")
    head = git(repo, "rev-parse", "HEAD").strip()
    if suite is not None:
        if TRIVIAL.match(suite):
            raise Refused(f"`{suite}` passes or fails whatever the code does, so it proves nothing; give the"
                          " repo's full test command")
        # Rerun any slice whose green_at is behind HEAD (including --real slices skipped on
        # intermediate closes, and any slice if executable code moved past the last close).
        stale = [e for e in slices if not same_executable_code(repo, e.get("green_at"), head)]
        if stale:
            broken = rerun(repo, slug, stale, "final", timeout)
            if broken:
                raise Refused("these slices passed when they closed and fail at HEAD, so a later commit"
                              " broke them:\n  " + "\n  ".join(broken)
                              + "\nFix it in a new slice, then run final again")
        out = repo / LEDGERS / slug / "final-suite.txt"
        code = run_accept(repo, suite, out, timeout)
        ledger["suite"] = {"cmd": suite, "at": head, "exit": code}
        save(repo, ledger)
        if code != 0:
            raise Refused(f"the full suite failed at {head[:12]} (exit {code}, {out.relative_to(repo)});"
                          " fix it in a new slice, then run final --suite again")
        if review is None:
            raise Refused(f"the full suite passes at {head[:12]}; now spawn the {FINAL_REVIEWER} for the"
                          f" whole build and run `slices.py final {slug} --review /tmp/build-review-{slug}.json`")
    ran = ledger.get("suite") or {}
    if not same_executable_code(repo, ran.get("at"), head) or ran.get("exit") != 0:
        raise Refused(f"the full suite has not passed at HEAD ({head[:12]}); run"
                      f" `slices.py final {slug} --suite CMD` first, so no review is spent on red work")
    held = stopped(ledger)
    if held:
        raise Refused(design_stop(slug, held, hit=False))
    data, _, sha = read_review(review, FINAL_REVIEWER)
    verdict = str(data.get("verdict", "")).lower()
    per = data.get("slices") if isinstance(data.get("slices"), dict) else {}
    problems = ([] if verdict in ("pass", "fail") else ["no `verdict` of pass or fail"]) \
        + ([] if same_code(repo, str(data.get("at", "")).lower()[:12], head) else
           [f"`at` is not {head[:12]}, so it is about another commit"]) \
        + [f"no verdict for S{s['n']}" for s in slices
           if str((per.get(f"S{s['n']}") or {}).get("verdict", "")).lower() not in ("pass", "fail")]
    per_req = data.get("requirements") if isinstance(data.get("requirements"), dict) else {}
    problems += [f"no verdict for {r}" for r in reqs
                 if str((per_req.get(r) or {}).get("verdict", "")).lower() not in ("pass", "fail")]
    if problems:
        raise Refused(f"{review} is not a review of this build at HEAD: " + "; ".join(problems))
    failed = [f"S{s['n']}" for s in slices if per[f"S{s['n']}"]["verdict"].lower() == "fail"] \
        + [r for r in reqs if per_req[r]["verdict"].lower() == "fail"]
    if verdict != "pass" or failed:
        if sha not in [f["sha256"] for f in ledger.get("final_failed", [])]:
            ledger.setdefault("final_failed", []).append(
                {"at": head, "sha256": sha, "reqs": blamed(slices, failed, reqs)})
            save(repo, ledger)
            held = stopped(ledger)
            if held:
                raise Refused(f"the review fails {', '.join(failed) or 'the build'}. {design_stop(slug, held, hit=True)}")
        raise Refused("the review fails" + (f" {', '.join(failed)}" if failed else "")
                      + "; fix what it names in new slices, then one new build-reviewer reads once more")
    dest = repo / ARCHIVE / f"{datetime.date.today().isoformat()}-build-{slug}"
    if dest.exists():
        raise Refused(f"{dest.relative_to(repo)} already exists; move it aside, then run final again")
    dest.mkdir(parents=True)
    shutil.copy2(review, dest / "review.json")
    runs = repo / LEDGERS / slug
    if runs.is_dir():
        shutil.move(str(runs), str(dest / "runs"))
    ledger["final"] = {"at": head, "review": "review.json"}
    (dest / "ledger.json").write_bytes((json.dumps(ledger, indent=1) + "\n").encode("utf-8"))
    ledger_path(repo, slug).unlink()
    overridden = [f"S{s['n']}" for s in slices if s.get("user_ok")]
    designed = sorted({d["req"] for d in ledger.get("designs", [])})
    return (f"{slug}: {len(slices)} slice(s) pass at HEAD, review pass; record in"
            f" {dest.relative_to(repo)}/ (commit it)"
            + (f"; closed on the user's word: {', '.join(overridden)}" if overridden else "")
            + (f"; design notes with the user's answer: {', '.join(designed)}" if designed else ""))


def read_review(review: Path, agent: str) -> tuple[dict, bytes, str]:
    """The review as JSON with its bytes and sha256. It is accepted on its own content: no log or
    harness record is consulted."""
    try:
        raw = review.read_bytes()
    except OSError as e:
        raise Refused(f"cannot read the review {review}: {e.strerror}. Spawn the {agent} subagent"
                      " first and pass the file it names")
    digest = hashlib.sha256(raw).hexdigest()
    try:
        data = json.loads(raw)
    except ValueError as e:
        raise Refused(f"{review} is not JSON ({e}); spawn the {agent} again")
    if not isinstance(data, dict):
        raise Refused(f"{review} must hold a JSON object; spawn the {agent} again")
    return data, raw, digest


def keep(repo: Path, raw: bytes, dest: Path) -> str:
    """Write a review's exact bytes into the build's runs folder, replacing (never following) a link."""
    try:
        replace_file(dest, raw)
    except OSError as e:
        raise Refused(f"cannot keep the review at {dest.relative_to(repo)}: {e.strerror}; free that path,"
                      " then run this again with the same review file")
    return str(dest.relative_to(repo))


def parked_ledger(repo: Path, slug: str) -> dict:
    """A parked build's ledger, refused unless it has the shape this script writes and names this
    build. A parked folder can come with a clone, so nothing is moved or printed from it unchecked."""
    shown = f"{PARKED}/{slug}.json"
    if (repo / PARKED).is_symlink():
        raise Refused(f"{PARKED} is a link, so no build is read through it; replace it with a real folder")
    ledger = read_json(repo / PARKED / f"{slug}.json", shown)
    slices, parks = (ledger.get("slices"), ledger.get("parks", [])) if isinstance(ledger, dict) else (None, None)
    ok = (isinstance(slices, list) and isinstance(parks, list) and all(isinstance(k, dict) for k in parks)
          and all(isinstance(x, dict) and type(x.get("n")) is int and isinstance(x.get("start"), str)
                  and x.get("state") in ("open", "closed") for x in slices))
    if not ok:
        raise Refused(f"{shown} is not a build ledger this script wrote; move it out of {PARKED}/")
    if ledger.get("slug") != slug:
        raise Refused(f"{shown} names the build {clean(str(ledger.get('slug')))[:63]!r}, not {slug!r}, so resuming it"
                      f" would write that build's ledger; rename the file to its own slug, or move it out of {PARKED}/")
    return ledger


def parked_reason(repo: Path, slug: str) -> tuple[str, str]:
    """The day a parked build was set aside and why, as its ledger records them."""
    last = (parked_ledger(repo, slug)["parks"] or [{}])[-1]
    return cut(clean(last.get("on", "")), 10), cut(clean(last.get("reason", "")) or "no reason recorded", 160)


def parked_hint(repo: Path, slug: str) -> str | None:
    """What to say of a build that is not in progress because it is parked; None when it is not."""
    if not (repo / PARKED / f"{slug}.json").exists():
        return None
    return (f"build {slug!r} is parked ({parked_reason(repo, slug)[1]}); bring it back with"
            f" `slices.py resume {slug}`, or give a new build another slug")


def move_build(repo: Path, slug: str, src: str, dst: str) -> None:
    """Rename a build's ledger and its runs folder from one folder to the other: both, or neither.
    Neither folder may be a link, so a build never leaves tasks/build/."""
    for folder in (src, dst):
        if (repo / folder).is_symlink():
            raise Refused(f"{folder} is a link, so no build is moved through it; replace it with a real folder")
    pairs = [(repo / src / f"{slug}.json", repo / dst / f"{slug}.json"), (repo / src / slug, repo / dst / slug)]
    taken = [str(b.relative_to(repo)) for _, b in pairs if os.path.lexists(b)]
    if taken:
        raise Refused(f"{' and '.join(taken)} already exists; move it aside, then run this again")
    done = []
    try:
        (repo / dst).mkdir(parents=True, exist_ok=True)
        for a, b in pairs:
            if os.path.lexists(a):
                os.rename(a, b)
                done.append((a, b))
    except OSError as e:
        left = []
        for a, b in reversed(done):
            try:
                os.rename(b, a)
            except OSError:
                left.append(str(b.relative_to(repo)))
        raise Refused(f"cannot move {slug} to {dst}/ ({e.strerror}); "
                      + (f"{' and '.join(left)} could not be put back: move it to {src}/ by hand" if left
                         else "the build is where it was. Free that path, then run this again"))


def park(repo: Path, slug: str, reason: str) -> str:
    if not reason.strip():
        raise Usage("--reason needs the reason the build is set aside, for whoever resumes it")
    ledger = load(repo, slug)
    head = git(repo, "rev-parse", "HEAD").strip()
    move_build(repo, slug, LEDGERS, PARKED)
    ledger.setdefault("parks", []).append({"on": datetime.date.today().isoformat(), "at": head,
                                           "reason": clean(reason)})
    try:
        replace_file(repo / PARKED / f"{slug}.json", (json.dumps(ledger, indent=1) + "\n").encode("utf-8"))
    except OSError as e:
        move_build(repo, slug, PARKED, LEDGERS)
        raise Refused(f"cannot record the reason in {PARKED}/{slug}.json ({e.strerror}), so {slug} is back in"
                      f" {LEDGERS}/ as it was. Free that path, then run this again")
    open_ = [f"S{s['n']}" for s in ledger["slices"] if s["state"] == "open"]
    return (f"{slug} parked ({PARKED}/{slug}.json)" + (f" with {open_[0]} still open" if open_ else "")
            + f": it is no longer a build in progress. Bring it back with `slices.py resume {slug}`")


def resume(repo: Path, slug: str) -> str:
    ledger_path(repo, slug)   # the slug's own check
    if not (repo / PARKED / f"{slug}.json").exists():
        raise Refused(f"no parked build {slug!r} ({PARKED}/{slug}.json is missing); `slices.py status` lists"
                      " the builds in progress and the parked ones")
    ledger = parked_ledger(repo, slug)
    head = git(repo, "rev-parse", "HEAD").strip()

    def in_history(commit: str) -> bool:
        return subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", "--end-of-options", commit, "HEAD"],
                              capture_output=True, timeout=GIT_TIMEOUT, stdin=subprocess.DEVNULL).returncode == 0
    # asked before anything moves, so a git that gives no answer leaves the build parked
    adrift = [f"S{x['n']} started at {clean(x['start'])[:12]}, which is not in this branch's history"
              for x in ledger["slices"] if not in_history(x["start"])]
    move_build(repo, slug, PARKED, LEDGERS)
    if ledger.get("parks"):
        ledger["parks"][-1]["resumed_at"] = head
    try:
        save(repo, ledger)
    except Refused:
        move_build(repo, slug, LEDGERS, PARKED)
        raise
    with contextlib.suppress(OSError):   # the folder goes with its last build; one that holds others stays
        (repo / PARKED).rmdir()
    return (f"{slug} resumed: it is a build in progress again (`slices.py status {slug}`)"
            + ("\n  " + "; ".join(adrift) + ". `close` and `final` compare HEAD with that commit, so they would"
               " count every difference between the two as the build's: check out the branch the build was on,"
               f" or park {slug} again and start the work as a new build" if adrift else ""))


def status(repo: Path, slug: str | None) -> str:
    if slug is None:
        builds = sorted(clean(p.stem) for p in (repo / LEDGERS).glob("*.json"))
        for name in sorted(p.stem for p in (repo / PARKED).glob("*.json") if not (repo / PARKED).is_symlink()):
            try:   # a file name is text from the repo too, and so is what a refusal quotes
                builds.append(f"{clean(name)}  parked {'  '.join(parked_reason(repo, name))}")
            except (Refused, Usage) as e:
                builds.append(f"{clean(name)}  parked  ({clean(str(e))})")
        if not builds:
            raise Refused(f"no build in progress and none parked ({LEDGERS}/ holds no ledger); start one with"
                          " `slices.py start SLUG TITLE --accept CMD`")
        return "\n".join(builds)
    ledger = load(repo, slug)
    return "\n".join(f"S{s['n']}  {s['state']:<6}  {s.get('kind', 'changes'):<7}  from {s['start'][:12]}"
                     f"  {s['title']}  (`{s['accept']}`)" + ("  [review: final]" if s.get("review") == "final" else "")
                     for s in ledger["slices"])


def clean(text: str) -> str:
    """One line of plain text: whitespace runs become a space, and control and format characters
    (escape sequences, direction overrides, zero-width marks) are removed."""
    return "".join(c for c in " ".join(str(text).split()) if unicodedata.category(c) not in ("Cc", "Cf"))


def cut(line: str, width: int) -> str:
    return line if len(line) <= width else line[:width - 1] + "…"


def plan_rows(path: Path, shown: str) -> list[dict]:
    """The spec's plan rows in plan order: the Slice cell, which is the row's title, and the command,
    which is the first backticked span of Accept with `\\|` read as a pipe."""
    if not (SPEC_SCRIPTS / "spec_check.py").is_file():
        raise Refused(f"the build names the spec {shown}, and the parser that reads its plan"
                      f" ({SPEC_SCRIPTS}/spec_check.py) is missing; install the spec skill beside this one")
    if str(SPEC_SCRIPTS) not in sys.path:
        sys.path.append(str(SPEC_SCRIPTS))
    import spec_check
    try:
        lines = read_small(path).splitlines()
    except (OSError, ValueError) as e:
        raise Refused(f"cannot read the spec {shown} that the build names ({getattr(e, 'strerror', None) or e});"
                      " restore it, or name the spec again with `slices.py start --spec PATH`")
    span = spec_check.find_section(spec_check.sections(lines), "plan")
    table = spec_check.table_rows(lines, span) if span else []
    if len(table) < 2:
        return []
    header = table[0][1]
    at = {name: spec_check.column(header, name) for name in ("slice", "accept")}
    if at["slice"] is None or at["accept"] is None:
        return []
    rows = []
    for _, cells in table[1:]:
        cell = {name: cells[n] if n is not None and n < len(cells) else "" for name, n in at.items()}
        command = spec_check.CODE.search(cell["accept"])
        rows.append({"title": cell["slice"], "accept": command.group(1) if command else ""})
    return rows


def run_exit(path: Path, shown: str, accept: str) -> int | None:
    """The exit code in this command's saved run. None when no run is saved there, or when the file
    holds a run of another command, as it does between a re-plan and the next close."""
    want = scrub(f"command: {accept}\nat: ")
    try:
        if not stat.S_ISREG(path.lstat().st_mode):   # as run_accept writes it: never a link, a device or a pipe
            raise OSError(errno.EINVAL, "it is not a regular file")
        with path.open(encoding="utf-8", errors="replace") as fh:
            head = fh.read(len(want) + 200)
    except FileNotFoundError:
        return None
    except OSError as e:
        raise Refused(f"cannot read the saved run {shown}: {e.strerror}; move it aside, then run"
                      " `slices.py close` again")
    code = re.match(r"[0-9a-f]+\nexit: (-?\d+)\n", head[len(want):]) if head.startswith(want) else None
    if not head.startswith("command: ") or (head.startswith(want) and not code):
        raise Refused(f"the saved run {shown} does not start with the command, commit and exit lines"
                      " slices.py writes; move it aside, then run `slices.py close` again")
    return int(code.group(1)) if code else None


# One slice's gates in the order `start` and `close` check them. Each row takes the slice, the
# slices before it and run(file name, command) -> the saved exit code or None, and gives the gate's
# label and state, or None for a gate this slice does not have. A gate `close` gains later shows
# by one more row here.
def gate_first(s: dict, earlier: list, run) -> tuple[str, str]:
    return ("passed first" if s.get("kind") == "keeps" else "failed first", PASS)   # `start` opens no slice without it


def gate_passes(s: dict, earlier: list, run) -> tuple[str, str]:
    """Its command, and every earlier slice's, at the last close: a saved failure outranks green_at,
    which stays at the commit of an earlier pass."""
    own = run(f"S{s['n']}.txt", s["accept"])
    codes = [own] + [run(f"S{s['n']}-with-S{e['n']}.txt", e["accept"]) for e in earlier]
    return ("passes", FAIL if any(c not in (None, 0) for c in codes) else PASS if s.get("green_at") or own == 0 else WAIT)


def gate_without(s: dict, earlier: list, run) -> tuple[str, str] | None:
    if s.get("kind") == "keeps":
        return None
    if gate_passes(s, earlier, run)[1] == FAIL:
        return ("fails without the change", WAIT)   # not reached at the last close
    code = run(f"S{s['n']}-without.txt", s["accept"])
    return ("fails without the change", FAIL if code == 0 or code in NOT_RED else PASS if s.get("green_at") else WAIT)


def gate_review(s: dict, earlier: list, run) -> tuple[str, str]:
    standing = [f for f in s.get("review_failed", []) if not f.get("replanned")]
    if s["state"] == "open" and standing:
        return ("review", f"{FAIL} {len(standing)}")
    return ("review", "with the final" if s.get("review") == "final" else PASS if s.get("review") else WAIT)


SLICE_GATES = (gate_first, gate_passes, gate_without, gate_review)
# The closing gates: each takes the ledger. An archived ledger passed both.
CLOSING_GATES = (
    lambda ledger: ("full suite", PASS if ledger.get("final") or (ledger.get("suite") or {}).get("exit") == 0
                    else FAIL if ledger.get("suite") else WAIT),
    lambda ledger: ("final review", PASS if ledger.get("final")
                    else f"{FAIL} {len(ledger['final_failed'])}" if ledger.get("final_failed") else WAIT),
)


def gates_line(gates: list) -> str:
    return "  ".join(f"{label} {state}" for label, state in gates)


def steps(ledger: dict, rows: list[dict], run) -> list[dict]:
    """The list's rows: the ledger's slices in order, each under the plan row its command names
    (its command now, or one it had before a re-plan), then the plan rows after the last of those,
    not started. Plan rows before the build's first slice belong to an earlier build and are left
    out, and with no row matched the list is the ledger's slices. Each slice carries its gates and
    the state they add up to: failed when one failed; for an open slice, completed once every gate
    but its review passed, else being worked on; for a closed one, validated once a review of it
    passed (its own, or the final review of an archived build), else completed."""
    rows_of: dict[str, list[int]] = {}
    for i, r in enumerate(rows):
        if r["accept"]:
            rows_of.setdefault(r["accept"], []).append(i)
    out, matched, first_matched = [], set(), None
    for s in ledger["slices"]:
        if type(s["n"]) is not int:   # it names the slice's saved runs
            raise ValueError(f"a slice has the number {s['n']!r}")
        if s["state"] not in ("open", "closed"):
            raise ValueError(f"S{s['n']} has the state {s['state']!r}")
        commands = [s["accept"]] + [r["accept"] for r in s.get("replanned", [])]
        i = next((idx for c in commands for idx in rows_of.get(c, ()) if idx not in matched), None)
        if i is None:
            i = next((rows_of[c][0] for c in commands if c in rows_of), None)
        if i is not None:
            matched.add(i)
            first_matched = i if first_matched is None else min(first_matched, i)
        earlier = [e for e in ledger["slices"] if e["n"] < s["n"]]
        # Only the open slice's saved runs are read: a closed slice passed its gates, and the ledger says so.
        read = run if s["state"] == "open" else (lambda name, accept: None)
        gates = [g for g in (gate(s, earlier, read) for gate in SLICE_GATES) if g]
        is_open, reviewed = s["state"] == "open", bool(ledger.get("final")) or s.get("review") not in (None, "", "final")
        if is_open and any(state.startswith(FAIL) for _, state in gates):
            state = "failed"
        elif is_open:
            state = "completed" if all(st == PASS for label, st in gates if label != "review") else "working"
        else:
            state = "validated" if reviewed else "completed"
        # a cell per gate; the review cell of a validated slice is filled whichever review it was
        cells = "".join(CELL[PASS] if state == "validated" and label == "review" else CELL.get(st[:1], CELL[WAIT])
                        for label, st in gates)
        out.append({"title": clean(rows[i]["title"] if i is not None else s["title"]), "gates": gates, "cells": cells,
                    "state": state, "open": is_open, "final_review": s.get("review") == "final"})
    if first_matched is not None and not ledger.get("final"):     # an archived build is over: later plan rows are not its own
        out += [{"title": clean(r["title"]), "gates": None, "cells": NO_GATES, "state": "todo", "open": False,
                 "final_review": False} for idx, r in enumerate(rows) if idx >= first_matched and idx not in matched]
    return out


def gate_record(repo: Path, slug: str, name: str, cmd: str | None, status_val: str | None,
                note: str, timeout: float) -> str:
    """Record an external skill gate in the build ledger at HEAD so every gate lives in one record."""
    if not SLUG.match(name):
        raise Usage(f"gate {name!r}: lowercase letters, digits and hyphens, starting with a letter or digit")
    if (cmd is None) == (status_val is None):
        raise Usage("gate needs exactly one of --cmd CMD or --status pass|fail")
    ledger = load(repo, slug)
    head = git(repo, "rev-parse", "HEAD").strip()
    gates = ledger.setdefault("gates", {})
    if cmd is not None:
        if not cmd.strip():
            raise Usage("--cmd needs a non-empty command")
        if TRIVIAL.match(cmd):
            raise Refused(f"`{cmd}` passes or fails whatever the code does, so it proves nothing")
        out = repo / LEDGERS / slug / f"gate-{name}.txt"
        code = run_accept(repo, cmd, out, timeout)
        entry = {"status": "pass" if code == 0 else "fail", "at": head, "cmd": cmd, "exit": code,
                 "result": str(out.relative_to(repo))}
        if note.strip():
            entry["note"] = note.strip()
        gates[name] = entry
        save(repo, ledger)
        if code != 0:
            raise Refused(f"gate {name} failed at {head[:12]} (exit {code}, {out.relative_to(repo)})")
        return f"gate {name}: pass at {head[:12]} ({out.relative_to(repo)})"
    entry = {"status": status_val, "at": head}
    if note.strip():
        entry["note"] = note.strip()
    gates[name] = entry
    save(repo, ledger)
    return f"gate {name}: {status_val} at {head[:12]}"


def show(repo: Path, slug: str | None, path: Path | None, width: int | None, color: bool = False) -> str:
    """The build as a step list, read from the ledger, its saved runs and the spec it names. Runs
    no git, so a mark is what the last `start`, `close` or `final` recorded, not the state of HEAD."""
    if (slug is None) == (path is None):
        raise Usage("show needs one of SLUG (a build in progress; `slices.py status` lists them) or"
                    " --ledger PATH (an archived build's ledger.json)")
    if width is None:
        width = max(MIN_WIDTH, shutil.get_terminal_size((80, 24)).columns)
    if width < MIN_WIDTH:
        raise Usage(f"--width {width}: the list needs at least {MIN_WIDTH} columns")
    if path is None:
        path = ledger_path(repo, slug)
        shown, runs, runs_shown = f"{LEDGERS}/{slug}.json", path.with_suffix(""), f"{LEDGERS}/{slug}"
        if not path.exists():
            raise Refused(parked_hint(repo, slug)
                          or f"no build {slug!r} ({shown} is missing); `slices.py status` lists the builds in progress")
    else:   # `final` archives the runs beside the ledger, as runs/
        shown = str(path)
        runs = path.with_suffix("") if path.with_suffix("").is_dir() else path.parent / "runs"
        runs_shown = str(runs)
    ledger = read_json(path, shown)
    seen: dict = {}

    def run(name: str, accept: str) -> int | None:
        if name not in seen:
            seen[name] = run_exit(runs / name, f"{runs_shown}/{name}", accept)
        return seen[name]
    try:
        if not ledger["slices"]:
            raise ValueError("it holds no slice")
        rows = []
        if ledger.get("spec"):
            if not isinstance(ledger["spec"], str):
                raise ValueError("its spec is not a path")
            try:   # checked as `start --spec` checks it: the ledger is a file, and may say anything
                named = (repo / ledger["spec"]).resolve()
                # An archived build outlives its spec, which folds to another folder once the work
                # ships. Only a ledger given with --ledger counts as archived, never one that says so
                # of itself from tasks/build/, and only for a path inside the repo.
                if slug is None and ledger.get("final") and repo.resolve() in named.parents and not named.exists():
                    print(clean(f"slices: the spec {ledger['spec']} this archived build named is no longer there;"
                                " its rows are listed by the ledger's own titles"), file=sys.stderr)
                else:
                    rows = plan_rows(spec_file(repo, repo / ledger["spec"]), ledger["spec"])
            except OSError as e:
                raise Refused(f"the spec {ledger['spec'][:80]} that {shown} names cannot be reached ({e.strerror}), so its"
                              " plan is not read; name the spec again with `slices.py start --spec PATH`")
            except ValueError as e:
                raise Refused(f"the spec {ledger['spec']} that {shown} names {e}, so its plan is not read;"
                              " name the spec again with `slices.py start --spec PATH`")
        items = steps(ledger, rows, run)
        closing = [gate(ledger) for gate in CLOSING_GATES]
        ext_gates = ledger.get("gates")
        if ext_gates is not None:
            if not isinstance(ext_gates, dict):
                raise ValueError("gates must be a JSON object")
            for gname, rec in ext_gates.items():
                if not isinstance(rec, dict) or rec.get("status") not in ("pass", "fail"):
                    raise ValueError(f"gate {gname!r} has an invalid record")
                closing.append((clean(gname), PASS if rec["status"] == "pass" else FAIL))
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        what = f"the field {e} is missing" if isinstance(e, KeyError) else str(e)
        raise Refused(f"{shown} is not a build ledger this script wrote ({what}); restore it from git")
    def paint(text: str, style: str) -> str:
        return f"{style}{text}{RESET}" if color and style and text else text

    done = sum(1 for it in items if it["state"] == "validated")
    active = next((i for i, it in enumerate(items) if it["open"]), None)
    todo = next((i for i, it in enumerate(items) if it["state"] == "todo"), None)
    closing_started = (any(it["final_review"] for it in items)
                       or bool(ledger.get("suite") or ledger.get("final_failed") or ledger.get("gates")))
    if ledger.get("final"):
        activity = "complete"
    elif active is not None:
        activity = items[active]["title"]
    elif closing_started or todo is None:
        activity = "closing: " + next((label for label, state in closing if state != PASS), closing[-1][0])
    else:
        activity = "next: " + items[todo]["title"]
    at = active if active is not None else todo if todo is not None else len(items) - 1
    first = max(0, min(at - 1, len(items) - SHOW_ROWS))
    # Every line is cut to the width as plain text first, then styled, so a style never counts as width.
    lines = [paint(cut(f"{done}/{len(items)} steps · {activity}", width), BOLD)]
    for it in items[first:first + SHOW_ROWS]:
        state, cells = it["state"], it["cells"]
        title = cut(it["title"], max(1, width - 5 - len(cells)))
        lines.append("  " + paint(MARK[state], MARK_STYLE.get(state, "")) + " "
                     + "".join(paint(c, CELL_STYLE[c]) for c in cells) + " " + paint(title, TITLE_STYLE.get(state, "")))
        # The gates by name, under the open slice; with none open, under the slice the final review covers.
        if it["open"] or (active is None and it["final_review"] and not ledger.get("final")):
            lines.append(paint(cut("    " + gates_line(it["gates"]), width), DIM))
    if len(items) > SHOW_ROWS:
        lines.append(paint(f"  … +{len(items) - SHOW_ROWS} more", DIM))
    if ledger.get("final") or (active is None and (todo is None or closing_started)):
        lines.append(paint(cut("  " + gates_line(closing), width), DIM))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="slices.py", description=__doc__.split("\n\n")[0],
                                 epilog=__doc__[__doc__.index("Example:"):],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version="slices 1")
    ap.add_argument("--repo", type=Path, default=Path("."), help="the repo root (default: the current folder)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("start", help="open the next slice with its acceptance command")
    p.add_argument("slug")
    p.add_argument("title")
    p.add_argument("--accept", required=True, metavar="CMD",
                   help="the shell command that proves the slice done; it must fail now")
    p.add_argument("--keeps", action="store_true",
                   help="a slice that must keep a behavior (a refactor): the command must pass now instead")
    p.add_argument("--req", default="", metavar="R1,R2",
                   help="the spec requirements this slice proves; final needs a closed --real slice for each")
    p.add_argument("--real", action="store_true",
                   help="the command runs on the real target (the user's repo or live data), not only fixtures")
    p.add_argument("--spec", type=Path, metavar="PATH",
                   help="the spec whose plan this build follows, kept in the ledger; `show` lists its plan rows")
    p.add_argument("--replan", action="store_true",
                   help="swap the open slice's title and command for these (recorded in the ledger);"
                        " the command must fail at the slice's start")
    p.add_argument("--timeout", type=float, default=1800, help="seconds per acceptance run (default 1800)")
    p = sub.add_parser("design", help="record a stopped requirement's design note and the user's answer")
    p.add_argument("slug")
    p.add_argument("--req", required=True, metavar="R", help="the requirement whose reviews failed twice")
    p.add_argument("--note", default="", help="what the design assumes, and what the failures share")
    p.add_argument("--user-said", default="", help="the user's answer to the note, in their words")
    for name, text in (("close", "validate and close the open slice"),
                       ("final", "cross-validate every slice and archive the build"),
                       ("status", "list the slices, or every build in progress and parked with no SLUG")):
        p = sub.add_parser(name, help=text)
        p.add_argument("slug", nargs="?" if name == "status" else None)
        if name == "final":
            p.add_argument("--suite", metavar="CMD",
                           help="the repo's full test command, run once at HEAD and recorded; before --review")
            p.add_argument("--review", type=Path, metavar="FILE",
                           help="the build-reviewer-final's review of all slices together")
        if name == "close":
            p.add_argument("--review", type=Path, metavar="FILE",
                           help="the build-reviewer's review of this slice alone; asked for once the"
                                " acceptance command passes")
            p.add_argument("--user-ok", action="store_true",
                           help="only on the user's word, for a slice stopped after three failing reviews;"
                                " recorded in the ledger and named by final")
            p.add_argument("--defer-review", action="store_true",
                           help="check this slice now and review all slices together at final")
            p.add_argument("--last", action="store_true",
                           help="the build's last slice: closes with no review of its own, since the"
                                " final review covers it")
        if name in ("close", "final"):
            p.add_argument("--timeout", type=float, default=1800, help="seconds per acceptance run (default 1800)")
            p.add_argument("--no-subagent-hook", action="store_true",
                           help="kept for compatibility; no longer changes anything (a review is accepted"
                                " on its own content)")
    p = sub.add_parser("park", help="set a stopped build aside with the reason (writes: moves its ledger and"
                                    " saved runs to tasks/build/_parked/; `resume` undoes it)")
    p.add_argument("slug")
    p.add_argument("--reason", required=True, metavar="TEXT",
                   help="why it is set aside and what resuming it needs, kept in the ledger")
    p = sub.add_parser("resume", help="bring a parked build back into progress (writes: moves it back to tasks/build/)")
    p.add_argument("slug")
    p = sub.add_parser("show", help="print the build as a step list: the count and current activity, then a row per slice")
    p.add_argument("slug", nargs="?", help="a build in progress")
    p.add_argument("--ledger", type=Path, metavar="PATH", help="an archived build's ledger.json, instead of SLUG")
    p.add_argument("--width", type=int, metavar="COLUMNS",
                   help=f"cut each line to this many columns, {MIN_WIDTH} or more (default: the terminal's, or 80)")
    p.add_argument("--color", action="store_true",
                   help="style the list with terminal colors, for a status line; without it the output is plain text")
    p = sub.add_parser("gate", help="record an external skill gate in the build ledger at HEAD")
    p.add_argument("slug")
    p.add_argument("name", help="gate name: lowercase letters, digits and hyphens (e.g. sanitize, security, skill-gate)")
    p.add_argument("--cmd", dest="gate_cmd", metavar="CMD",
                   help="run CMD through Bash guards, save its output and record pass or fail")
    p.add_argument("--status", choices=("pass", "fail"), help="record a review or check verdict without running a command")
    p.add_argument("--note", default="", help="short note or review path stored with the gate record")
    p.add_argument("--timeout", type=float, default=1800, help="seconds for --cmd (default 1800)")
    args = ap.parse_args(argv)
    procguard.install_signal_handlers()
    try:
        if args.cmd == "show":   # reads files and runs no git, so a status line can call it often
            try:
                print(show(args.repo.resolve(), args.slug, args.ledger, args.width, args.color))
            except Refused as e:   # the message can quote a ledger, so it is cleaned as the list is
                raise Refused(clean(str(e))) from None
            return 0
        repo = Path(git(args.repo.resolve(), "rev-parse", "--show-toplevel").strip())
        if args.cmd == "start" and args.replan:
            if args.keeps or args.real or args.spec:
                raise Usage("--replan keeps the slice's --keeps and --real and the build's --spec; drop them")
            if any(not re.fullmatch(r"R\d+", r.strip()) for r in args.req.split(",") if r.strip()):
                raise Usage(f"--req {args.req}: bad requirement id; give the spec's ids, such as R1,R2")
            msg = replan(repo, args.slug, args.title, args.accept, args.timeout, args.req)
        elif args.cmd == "start":
            msg = start(repo, args.slug, args.title, args.accept, args.keeps, args.timeout, args.req, args.real,
                        args.spec)
        elif args.cmd == "close":
            msg = close(repo, args.slug, args.timeout, args.review, args.user_ok, args.last, args.no_subagent_hook, args.defer_review)
        elif args.cmd == "design":
            msg = design(repo, args.slug, args.req, args.note, args.user_said)
        elif args.cmd == "final":
            msg = final(repo, args.slug, args.review, args.timeout, args.suite, args.no_subagent_hook)
        elif args.cmd == "park":
            msg = park(repo, args.slug, args.reason)
        elif args.cmd == "resume":
            msg = resume(repo, args.slug)
        elif args.cmd == "gate":
            msg = gate_record(repo, args.slug, args.name, args.gate_cmd, args.status, args.note, args.timeout)
        else:
            msg = status(repo, args.slug)
    except Usage as e:
        print(f"slices: {e}", file=sys.stderr)
        return 2
    except subprocess.TimeoutExpired as e:
        print(f"slices: {e.cmd[0] if e.cmd else 'a command'} gave no answer in time, so this step did"
              " not finish and the ledger is unchanged; run it again once", file=sys.stderr)
        return 1
    except KeyError as e:
        print(f"slices: the ledger is missing the field {e}; restore it from git", file=sys.stderr)
        return 1
    except Refused as e:
        print(f"slices: {e}", file=sys.stderr)
        return 1
    print(msg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
