#!/usr/bin/env python3
"""slices: build in slices that are each validated before the next starts, then cross-validated.

  start  SLUG TITLE --accept CMD   open the next slice with the command that proves it done; the
                                   command must FAIL now (red before green), or pass now with
                                   --keeps for a slice that must keep a behavior (a refactor)
  close  SLUG [--review FILE|--last]
                                   the slice has a commit and nothing uncommitted; its acceptance
                                   command and every earlier slice's pass at HEAD (each command once
                                   per commit) and are saved; then FILE, the build-reviewer's
                                   recorded review of this slice at HEAD, says pass. Only then is it
                                   closed. A third failing review stops the build for the user.
                                   --last closes the build's last slice with no review of its own:
                                   the final review covers it, and no slice starts after it
  final  SLUG --suite CMD          nothing is uncommitted, every slice's command passes at HEAD (rerun
                                   only when HEAD moved past the last close), and the repo's full
                                   suite CMD passes once at HEAD, recorded in the ledger
  final  SLUG --review FILE        the suite passed at HEAD, and FILE is the build-reviewer-final
                                   subagent's JSON review, recorded by the harness as that agent's
                                   file, naming HEAD and passing every slice and the build. Then the
                                   ledger is archived
  status [SLUG]                    the ledger, one line per slice; with no SLUG, the builds in progress

The ledger is tasks/build/SLUG.json and each saved run is tasks/build/SLUG/; `final` moves both to
tasks/reviews/<date>-build-SLUG/, the build's record.

Exit codes: 0 done; 1 refused (the message names the step that fixes it); 2 usage.

Example: python3 slices.py start kg-gate "refuse a regressed commit" --accept "python3 -m unittest discover -s tests"
         python3 slices.py final kg-gate --suite "python3 tests/run_all.py"
"""
from __future__ import annotations

import argparse
import contextlib
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import procguard  # noqa: E402

LEDGERS = "tasks/build"
STOP_AFTER = 3          # failing reviews of one slice before it goes to the user (the user, 2026-12-13)
ARCHIVE = "tasks/reviews"
SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,62}$")
GIT_TIMEOUT = 60
GUARD_TIMEOUT = 15      # one Bash guard's verdict on one acceptance command
# Where the station's auditor_verdict_record.py hook records each file the build-reviewer wrote.
REVIEW_LOG = (Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")
              / "agent-hooks" / "build-reviewer.log")
# Commands whose result does not depend on the code.
TRIVIAL = re.compile(r"^\s*(?:true|false|:|exit\s+\d+|echo\b.*|printf\b.*|test\s+\d+\s+-\w+\s+\d+)\s*$")
NOT_RED = {124: "it timed out", 126: "it could not be run", 127: "its command was not found"}
# A test file, by path: put back with the code at C3 would hide the code's effect, so it stays.
TEST_PATH = re.compile(r"(?:^|/)(?:tests?|__tests__)/|(?:^|/)test_[^/]*$|_test\.[^/]+$|\.test\.[^/]+$")
DOC_PREFIXES = ("docs/", "kb/")
DOC_EXTS = (".md", ".txt")
DOC_FILES = frozenset({"README.md", "CHANGELOG.md", "CONTRIBUTING.md"})
CLAUDE_ENV_VARS = ("CLAUDECODE", "CLAUDE_PROJECT_DIR", "CLAUDE_CODE_SESSION_ID")
SLICE_REVIEWER, FINAL_REVIEWER = "build-reviewer", "build-reviewer-final"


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
        if must_exist:
            raise Refused(f"no build {slug!r} ({path.relative_to(repo)} is missing); open its first slice"
                          f" with `slices.py start {slug} TITLE --accept CMD`")
        return {"slug": slug, "slices": []}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError as e:
        raise Refused(f"{path.relative_to(repo)} is not valid JSON ({e}); restore it from git")


def save(repo: Path, ledger: dict) -> None:
    path = ledger_path(repo, ledger["slug"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(ledger, indent=1) + "\n").encode("utf-8"))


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
    # The run is archived into tasks/reviews and committed, so the home folder is written as ~.
    record = f"command: {cmd}\nat: {head}\nexit: {code}\n\n{text}"
    # The temp folder before the home folder: on some systems the first sits inside the second.
    for tmp in sorted({tempfile.gettempdir(), os.path.realpath(tempfile.gettempdir())}, key=len, reverse=True):
        record = record.replace(tmp, "$TMPDIR")
    record = re.sub(re.escape(str(Path.home())) + r"(?=/|\b|$)", "~", record)
    out.write_bytes(record.encode("utf-8"))
    return code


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
    save(repo, ledger)
    return (f"{n} re-planned: {title}\n  `{accept}` exits {code} at {n}'s start; close it again, then one"
            " new build-reviewer reads it")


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
          req: str = "", real: bool = False) -> str:
    if not accept.strip():
        raise Usage("--accept needs the command that proves this slice done")
    reqs = [r.strip() for r in req.split(",") if r.strip()]
    bad = [r for r in reqs if not re.fullmatch(r"R\d+", r)]
    if bad:
        raise Usage(f"--req {', '.join(bad)}: bad requirement id; give the spec's ids, such as R1,R2")
    ledger = load(repo, slug, must_exist=False)
    open_ = [s for s in ledger["slices"] if s["state"] == "open"]
    if open_:
        raise Refused(f"S{open_[0]['n']} ({open_[0]['title']}) is still open; close it with"
                      f" `slices.py close {slug}` before starting another")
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
    save(repo, ledger)
    return f"S{n} open: {title}\n  `{accept}` exits {code} now; done when it exits 0 after a commit"


def close(repo: Path, slug: str, timeout: float, review: Path | None = None, user_ok: bool = False,
          last: bool = False, no_subagent_hook: bool = False) -> str:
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
    if last and (review is not None or user_ok or no_subagent_hook):
        raise Usage("--last hands this slice's review to the final review; drop --review, --user-ok and --no-subagent-hook")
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
                   if e["state"] == "closed" and e["accept"] != s["accept"] and not e.get("real")]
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
    if last:
        s.update(state="closed", end=head, result=str(out.relative_to(repo)), review="final")
        save(repo, ledger)
        return (f"{n} closed as the last slice: `{s['accept']}` and every earlier slice pass at HEAD; its"
                f" review is the final review's. Next: `slices.py final {slug} --suite CMD`")
    # Green by its own command; now one fresh reader judges whether the command tests what the
    # slice claims. Asked for only once the slice is green, so no review is spent on red work.
    if review is None:
        raise Refused(f"{n}'s command and every earlier slice's pass; now spawn the {SLICE_REVIEWER} for"
                      f" {n} alone (SKILL.md, \"Each slice\", step 6) and run"
                      f" `slices.py close {slug} --review /tmp/build-review-{slug}-{n}.json`,"
                      f" or `close {slug} --last` when this is the build's last slice")
    data, raw, sha = recorded_review(review, SLICE_REVIEWER, require_record=not no_subagent_hook)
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
        if len(failed) >= STOP_AFTER:
            raise Refused(f"{stop()} (this time: {why})")
        raise Refused(f"the review fails {n}: {why}. Fix that in a new commit, then one new build-reviewer"
                      f" reads {n} and you close once more; a third fail goes to the user")
    if any(same_code(repo, f["at"], head) and not f.get("replanned") for f in failed):
        raise Refused(f"the review failed this commit ({head[:12]}), so a pass of it is not a fix; fix what"
                      " the failing review names in a new commit and spawn one new build-reviewer")
    if len(failed) >= STOP_AFTER and not user_ok:
        raise Refused(f"{n} is stopped for the user. {stop()}")
    if user_ok and len(failed) < STOP_AFTER:
        raise Refused("--user-ok is only for a slice stopped after three failing reviews; drop the flag")
    kept = keep(repo, raw, repo / LEDGERS / slug / f"{n}-review.json")
    s.update(state="closed", end=head, result=str(out.relative_to(repo)), review=kept)
    if user_ok:
        s["user_ok"] = True
    if no_subagent_hook:
        s["review_unrecorded"] = True
    save(repo, ledger)
    return (f"{n} closed: `{s['accept']}` exit 0 ({out.relative_to(repo)}), review pass ({kept})"
            + (f"; closed on the user's word after {len(failed)} failing reviews" if user_ok else "")
            + ("; --no-subagent-hook (unrecorded review)" if no_subagent_hook else ""))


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
    data = recorded_review(review, FINAL_REVIEWER, require_record=not no_subagent_hook)[0]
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
    ledger["final"] = {"at": head, "review": "review.json",
                       **({"review_unrecorded": True} if no_subagent_hook else {})}
    (dest / "ledger.json").write_bytes((json.dumps(ledger, indent=1) + "\n").encode("utf-8"))
    ledger_path(repo, slug).unlink()
    overridden = [f"S{s['n']}" for s in slices if s.get("user_ok")]
    unrecorded = [f"S{s['n']}" for s in slices if s.get("review_unrecorded")] + (["final"] if no_subagent_hook else [])
    return (f"{slug}: {len(slices)} slice(s) pass at HEAD, review pass; record in"
            f" {dest.relative_to(repo)}/ (commit it)"
            + (f"; closed on the user's word: {', '.join(overridden)}" if overridden else "")
            + (f"; unrecorded review: {', '.join(unrecorded)}" if unrecorded else ""))


def recorded_review(review: Path, agent: str, require_record: bool = True) -> tuple[dict, bytes, str]:
    """The review as JSON with its bytes and sha256, accepted only when the harness recorded the
    named reviewer subagent writing exactly these bytes (the station's auditor_verdict_record.py
    hook, at SubagentStop), unless `require_record` is False (--no-subagent-hook, for harnesses
    without SubagentStop such as Antigravity)."""
    try:
        raw = review.read_bytes()
    except OSError as e:
        raise Refused(f"cannot read the review {review}: {e.strerror}. Spawn the {agent} subagent"
                      " first and pass the file it names")
    digest = hashlib.sha256(raw).hexdigest()
    if not require_record:
        if any(os.environ.get(k) for k in CLAUDE_ENV_VARS):
            raise Refused("--no-subagent-hook is refused inside Claude Code, where SubagentStop records reviews;"
                          f" spawn the {agent} subagent and pass the file it writes")
        print(f"slices: --no-subagent-hook: {review} provenance was not checked by SubagentStop"
              " (use only on harnesses without SubagentStop, such as Antigravity)", file=sys.stderr)
    else:
        try:
            rows = [json.loads(line) for line in REVIEW_LOG.read_text(encoding="utf-8").splitlines() if line.strip()]
        except FileNotFoundError:
            hint = "" if any(os.environ.get(k) for k in CLAUDE_ENV_VARS) else " (or pass --no-subagent-hook on harnesses without SubagentStop)"
            raise Refused(f"{REVIEW_LOG} does not exist: the auditor_verdict_record.py hook is not seeded here,"
                          " so no review can be accepted. Seed the station's hooks, restart the session, then"
                          f" spawn the {agent} again{hint}")
        except OSError as e:
            raise Refused(f"cannot read {REVIEW_LOG} ({e.strerror}); fix its permissions, then run this again")
        except ValueError as e:
            raise Refused(f"{REVIEW_LOG} is not valid JSON lines ({e}); it is the hook's log, so restore or"
                          f" remove it and spawn the {agent} again")
        if not any(isinstance(r, dict) and r.get("sha256") == digest and r.get("agent") == agent for r in rows):
            raise Refused(f"{review} has no record of the {agent} subagent writing it ({REVIEW_LOG}),"
                          f" so it may not be a fresh review. Spawn the {agent} and pass the file it"
                          " names, unedited")
    try:
        data = json.loads(raw)
    except ValueError as e:
        raise Refused(f"{review} is not JSON ({e}); spawn the {agent} again")
    if not isinstance(data, dict):
        raise Refused(f"{review} must hold a JSON object; spawn the {agent} again")
    return data, raw, digest


def keep(repo: Path, raw: bytes, dest: Path) -> str:
    """Write a review's exact bytes into the build's runs folder, replacing (never following) a link."""
    tmp = None
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=dest.parent, prefix=dest.name + ".")   # new file, never a link
        with os.fdopen(fd, "wb") as fh:
            fh.write(raw)
        os.replace(tmp, dest)
        tmp = None
    except OSError as e:
        raise Refused(f"cannot keep the review at {dest.relative_to(repo)}: {e.strerror}; free that path,"
                      " then run this again with the same review file")
    finally:
        if tmp is not None:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(tmp)
    return str(dest.relative_to(repo))


def status(repo: Path, slug: str | None) -> str:
    if slug is None:
        builds = sorted(p.stem for p in (repo / LEDGERS).glob("*.json"))
        if not builds:
            raise Refused(f"no build in progress ({LEDGERS}/ holds no ledger); start one with"
                          " `slices.py start SLUG TITLE --accept CMD`")
        return "\n".join(builds)
    ledger = load(repo, slug)
    return "\n".join(f"S{s['n']}  {s['state']:<6}  {s.get('kind', 'changes'):<7}  from {s['start'][:12]}"
                     f"  {s['title']}  (`{s['accept']}`)" + ("  [review: final]" if s.get("review") == "final" else "")
                     for s in ledger["slices"])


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
    p.add_argument("--replan", action="store_true",
                   help="swap the open slice's title and command for these (recorded in the ledger);"
                        " the command must fail at the slice's start")
    p.add_argument("--timeout", type=float, default=1800, help="seconds per acceptance run (default 1800)")
    for name, text in (("close", "validate and close the open slice"),
                       ("final", "cross-validate every slice and archive the build"),
                       ("status", "list the slices, or every build in progress with no SLUG")):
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
            p.add_argument("--last", action="store_true",
                           help="the build's last slice: closes with no review of its own, since the"
                                " final review covers it; no slice starts after it")
        if name in ("close", "final"):
            p.add_argument("--timeout", type=float, default=1800, help="seconds per acceptance run (default 1800)")
            p.add_argument("--no-subagent-hook", action="store_true",
                           help="accept a review without a SubagentStop log entry (for harnesses without"
                                " SubagentStop, such as Antigravity); recorded in the ledger and named by final")
    args = ap.parse_args(argv)
    procguard.install_signal_handlers()
    try:
        repo = Path(git(args.repo.resolve(), "rev-parse", "--show-toplevel").strip())
        if args.cmd == "start" and args.replan:
            if args.keeps or args.real:
                raise Usage("--replan keeps the slice's --keeps and --real; drop them")
            if any(not re.fullmatch(r"R\d+", r.strip()) for r in args.req.split(",") if r.strip()):
                raise Usage(f"--req {args.req}: bad requirement id; give the spec's ids, such as R1,R2")
            msg = replan(repo, args.slug, args.title, args.accept, args.timeout, args.req)
        elif args.cmd == "start":
            msg = start(repo, args.slug, args.title, args.accept, args.keeps, args.timeout, args.req, args.real)
        elif args.cmd == "close":
            msg = close(repo, args.slug, args.timeout, args.review, args.user_ok, args.last, args.no_subagent_hook)
        elif args.cmd == "final":
            msg = final(repo, args.slug, args.review, args.timeout, args.suite, args.no_subagent_hook)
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
