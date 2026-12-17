#!/usr/bin/env python3
"""answer_run: run an answer-task battery against a real agent, with and without the tool.

Each trial is `claude -p` on a pinned model in a fresh copy of the battery's corpus, answering
one task's question; `answer_eval.grade` scores the final `ANSWER:` line against the key. Arms:

  without  read-only file tools and shell reads, git history through repo-history; no tool on PATH
  with     the same, plus the battery's tool on PATH under its `name` (built in setup) and `card.md`
  skill    the same tool on PATH and the installed skills, with no card: tests the SKILL.md

Skills and slash commands are off in `without` and `with`, so only the card differs. A
`without` trial that touches the tool anyway is `contaminated` and left out of its score. A trial
that hits the timeout or the turn cap is scored wrong, never dropped. The repo's own agent config
(.claude/, CLAUDE.md, .mcp.json) is renamed or dropped in each copy, so no trial loads it.

    answer_run.py evals/battery/battery.json --dry-run          # the plan and call count
    answer_run.py evals/battery/battery.json --tasks retry-delay --trials 1
    answer_run.py evals/battery/battery.json --arms without,with --trials 3 --jobs 6

The battery's `tool` names the script and, optionally, how a trial sees it: `name` (the command on
PATH, default the script's stem), `aliases` (other command words that run it), `skills` (Skill
names that count as using it, default `name`) and `state_env` (variables pointed at the trial's
state folder, so the tool writes nothing outside it).

stdout is the summary (`--json` for the whole record); `--out FILE` also writes the record.
Trials run in parallel (`--jobs`), each in its own temporary folder, removed on every exit.
Exit 0 when every trial ran, whatever the scores; 1 when a trial failed to run (each named on
stderr); 2 on a usage error or a trial that ran on another model. Each trial is a paid model
call: `--dry-run` prints the count first. Stdlib only.
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from math import comb
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import procguard  # noqa: E402
from answer_eval import (TOOL_TIMEOUT, Usage, clean_git_env, clone_or_copy, copy_corpus,  # noqa: E402
                         grade, load, quiet_agent_config, state_vars)
from trigger_eval import (DEFAULT_MODEL, PROBE_ENV_DROPPED, PROBE_SETTINGS,  # noqa: E402
                          EvalError, check_fixture)

__version__ = "1.0.0"
ARMS = {  # name: (tool on PATH, card in prompt, skills and user settings on)
    "without": (False, False, False),
    "with": (True, True, False),
    "skill": (True, False, True),
}
# `without` and `with` load no user settings (`--setting-sources project,local`), so the user's
# rules files, which may name the tool, never reach them; that also drops the user's hook
# guards, so their shell is limited to commands that only read. `skill` needs the installed
# skills and so loads user settings, guards and rules included; its numbers say so.
# No `rg`: its --pre option runs any program, and these arms load no user hooks to catch it.
# No `cat`, `head` or `tail` either: with a redirect they write files (a trial wrote a script to /tmp
# that way), and the Read tool covers reading.
# git's history is open to every arm, so a history task is fair to all of them, but only through
# repo-history (repo_history.py, on PATH in every trial): git itself takes `--output=FILE`, which
# writes anywhere, the trial repo's own git config included, and a prefix rule cannot see flags.
READ_TOOLS = ["Read", "Grep", "Glob"] + [f"Bash({c}:*)" for c in ("grep", "ls", "wc", "repo-history")]
HISTORY = Path(__file__).resolve().parent / "repo_history.py"
PATH_TOKEN = re.compile(r"(?:^|(?<=[\s:=\"'(])|(?<=\s-[A-Za-z]))(~?/[^\s'\"`;|&)<>]+)")   # -S/etc/x too
HOME_VAR = re.compile(r"\$HOME\b|\$\{HOME\}|(?:^|(?<=[\s=:'\"(]))~(?=$|[\s/'\"])")   # $HOME, ${HOME}, ~
TOKEN_SPLIT = re.compile(r"[\s'\"`;|&()<>=:]+")
ALLOWED_OUTSIDE = ("/dev/null",)


def escaped(call: str, roots: tuple[str, ...]) -> bool:
    """Whether a recorded call names a path outside the trial's folder. The battery's keys and the
    live repo sit outside it, so a trial that reads there is not a clean measurement. An absolute
    token counts when its top-level folder exists, so globs, quoting and braces still count, while a
    quoted search pattern such as `grep -v '/tests/'` names no folder and reads nothing."""
    tokens = PATH_TOKEN.findall(call)
    kind, _, command = call.partition(": ")
    if kind == "Bash":   # as the shell reads it: quotes and backslashes undone
        try:
            tokens += [w for w in shlex.split(command) if w.startswith("/")]
        except ValueError:
            return True   # unbalanced quoting: the words it runs cannot be known
    for p in tokens:
        full = os.path.expanduser(p)
        if full in ALLOWED_OUTSIDE or any(full == r or full.startswith(r + "/") for r in roots):
            continue
        # A real path, glob or brace list starts in a top-level folder that exists (/etc, /Users);
        # a search pattern that only looks like a path (`/tests/`, `/node_modules/`) does not.
        if os.path.lexists("/" + full.lstrip("/").split("/", 1)[0]):
            return True
    # A relative path that climbs (`../..`), or one under $HOME, leaves the trial's folder too.
    return bool(HOME_VAR.search(call)) or any(".." in token.split("/") for token in TOKEN_SPLIT.split(call))
TOOL_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,40}$")


@dataclass(frozen=True)
class Tool:
    """How a trial sees the battery's tool: the command on PATH, the command words and Skill names
    that count as using it, and the variables pointed at the trial's state folder."""
    name: str
    commands: frozenset
    skills: frozenset
    state_env: tuple


def tool_of(spec: dict, script: Path) -> Tool:
    name = str(spec.get("name") or script.stem)
    lists = {k: spec.get(k) or [] for k in ("aliases", "skills")}
    bad = [k for k, v in lists.items() if not (isinstance(v, list) and all(isinstance(x, str) for x in v))]
    if not TOOL_NAME.match(name) or bad:
        raise ValueError(f"the battery's tool needs a plain lowercase `name` (got {name!r}) and string lists"
                         f" for aliases and skills{' (bad: ' + ', '.join(bad) + ')' if bad else ''}")
    return Tool(name, frozenset({name, script.name, *lists["aliases"]}), frozenset(lists["skills"] or [name]),
                tuple(state_vars(spec)))


def arm_tools(tool: Tool) -> list[str]:
    # `without` never even sees the tool's name. The skill arm gets the same commands: the shim on
    # PATH runs the tool, and `python3:*` would allow any Python, which an allowlist cannot bound
    # (security review, 2026-12-11).
    return READ_TOOLS + [f"Bash({tool.name}:*)"]


CONTAMINATION_LIMIT = 0.2   # above this share of `without` trials touching the tool, the run fails
DENIED = ["Edit", "Write", "MultiEdit", "NotebookEdit", "Agent", "Task", "WebFetch", "WebSearch"]
# A use of the tool is a shell command that runs it, or a Skill call naming it. Reading or grepping
# a corpus file whose path mentions it (the corpus can be the tool's own repo) is not a use.
SHELL_SPLIT = re.compile(r"&&|\|\||[;&|()\n]")


def used_tool(call: str, tool: Tool) -> bool:
    """Whether one recorded call ran the tool: a Skill call naming it, or a shell command whose
    command word (or the script after an interpreter) is the tool. An argument that merely names
    one of its files, as `grep x tool.py` does, is not a run."""
    kind, _, rest = call.partition(": ")
    if kind == "Skill":
        return rest.strip() in tool.skills
    if kind != "Bash":
        return False
    for part in SHELL_SPLIT.split(rest):
        words = [w for w in part.split() if "=" not in w.split("/")[0]]   # skip VAR=value prefixes
        if words and words[0] in ("python", "python3", "env", "exec"):
            words = words[1:]
        if words and words[0].rsplit("/", 1)[-1].strip("'\"") in tool.commands:
            return True
    return False
PROMPT = ("Answer this question about the repository in the current folder, working only from "
          "its files. Its git history, where it has one, is readable with `repo-history log [PATH]`, "
          "`repo-history show REV[:PATH]` and `repo-history blame PATH [REV]`.\n\nQuestion: {question}\n\nEnd your reply with exactly one line "
          "`ANSWER: <items>`, comma-separated: repo-relative file paths, or, when the question "
          "asks for a function, method or class, its name (`path::name` is fine); or "
          "`ANSWER: none` when nothing in the repo matches.")


def tool_text(name: str, inp: dict) -> str:
    """One tool call as text, for the transcript and the contamination check."""
    if name == "Bash":
        return f"Bash: {inp.get('command', '')}"
    if name == "Skill":
        return f"Skill: {inp.get('skill') or inp.get('name') or ''}"
    return f"{name}: " + " ".join(str(v) for v in inp.values() if isinstance(v, str))


def read_stream(lines, model: str) -> dict:
    """Tool calls, final text, usage and cost from one trial's stream-json."""
    out = {"tools": [], "calls": [], "text": None, "usage": {}, "cost_usd": None, "turns": None,
           "error": None}
    by_id: dict[str, dict] = {}
    for line in lines:
        try:
            event = json.loads(line)
        except ValueError:
            if "Not logged in" in line:
                raise EvalError("claude is not logged in on this station") from None
            continue
        if not isinstance(event, dict):
            continue
        kind = event.get("type")
        if kind == "system" and event.get("subtype") == "init":
            got = event.get("model")
            if got and got != model:
                raise EvalError(f"the trial ran on model {got}, not the pinned {model}")
        elif kind == "assistant" and event.get("parent_tool_use_id") is None:
            for block in (event.get("message") or {}).get("content") or []:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    call = {"call": tool_text(str(block.get("name")), block.get("input") or {}),
                            "output": None, "error": False}
                    out["tools"].append(call["call"])
                    out["calls"].append(call)
                    by_id[str(block.get("id"))] = call
        elif kind == "user":
            # What each call returned, so a failing tool shows in the record, cut to stay small.
            for block in (event.get("message") or {}).get("content") or []:
                if isinstance(block, dict) and block.get("type") == "tool_result":
                    call = by_id.get(str(block.get("tool_use_id")))
                    if call is None:
                        continue
                    body = block.get("content")
                    if isinstance(body, list):
                        body = "\n".join(str(b.get("text", "")) for b in body if isinstance(b, dict))
                    text = str(body or "")
                    call["output"] = text[:600]
                    call["bytes"] = len(text.encode())   # what the agent had to read, whole
                    call["error"] = bool(block.get("is_error"))
        elif kind == "result":
            out.update(text=event.get("result"), usage=event.get("usage") or {},
                       cost_usd=event.get("total_cost_usd"), turns=event.get("num_turns"),
                       error=event.get("subtype") if event.get("is_error") else None)
    return out


def build_base(battery: dict, corpus: Path, script: Path, tool: Tool, where: Path) -> Path:
    """The corpus with the tool's setup run once (its graphs built), copied into each tool trial."""
    base = where / "built"
    copy_corpus(corpus, base)
    quiet_agent_config(base)   # before setup, so the tool indexes the copy a trial will see
    env = {**os.environ, **{v: str(where) for v in tool.state_env}}
    for step in (battery.get("tool") or {}).get("setup") or []:
        r = procguard.run([sys.executable, str(script), *step], cwd=base, env=env,
                          timeout=TOOL_TIMEOUT, capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"tool setup {step} failed: {r.stderr.strip()[-200:]}")
    return base


def trial(corpus: Path, base: Path | None, script: Path, tool: Tool, card: str, task: dict, arm: str,
          model: str, timeout: float, max_turns: int) -> dict:
    on_path, with_card, skills = ARMS[arm]
    tmp = Path(tempfile.mkdtemp(prefix="answer-run-"))
    try:
        root, state, bin_dir = tmp / "repo", tmp / "state", tmp / "bin"
        if on_path:   # the built copy, graphs included; copytree keeps mtimes, so they read as fresh
            shutil.copytree(base, root, symlinks=True, copy_function=clone_or_copy)
        else:
            copy_corpus(corpus, root)
            quiet_agent_config(root)
        check_fixture(root)
        state.mkdir()
        env = {k: v for k, v in clean_git_env().items() if k not in PROBE_ENV_DROPPED}
        gi = procguard.run(["git", "init", "-q"], cwd=root, env=env, timeout=30, capture_output=True, text=True)
        if gi.returncode != 0:
            raise RuntimeError(f"git init failed in the trial folder: {gi.stderr.strip()[-200:]}")
        # CLAUDE_CODE_TMPDIR keeps the harness's per-project folder and socket inside this
        # trial's folder, so both go when it is removed (without it, one is left per trial).
        env.update(XDG_STATE_HOME=str(state), CLAUDE_HOOKS_PROBE="1",
                   MEMGATE_WARN_FILE=str(state / "memory-gate-warned"),
                   CLAUDE_CODE_TMPDIR=str(state), **{v: str(state) for v in tool.state_env})
        bin_dir.mkdir()
        # repo-history runs isolated (-I): no PYTHONPATH or user site a `VAR=... repo-history` could plant.
        for name, target, flags in [("repo-history", HISTORY, " -I")] + ([(tool.name, script, "")] if on_path else []):
            shim = bin_dir / name
            shim.write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)}{flags} {shlex.quote(str(target))} "$@"\n')
            shim.chmod(0o755)
        env["PATH"] = f"{bin_dir}{os.pathsep}{env.get('PATH', '')}"
        prompt = PROMPT.format(question=task["question"])
        if with_card:
            prompt = card.strip() + "\n\n" + prompt
        argv = ["claude", "-p", "--model", model, "--output-format", "stream-json", "--verbose",
                "--max-turns", str(max_turns), "--settings", PROBE_SETTINGS,
                "--allowedTools", *(arm_tools(tool) if on_path else READ_TOOLS),
                "--disallowedTools", *DENIED]
        if not skills:
            argv += ["--disable-slash-commands", "--setting-sources", "project,local"]
        start = time.monotonic()
        try:
            r = procguard.run(argv, input=prompt, cwd=root, env=env, timeout=timeout,
                              capture_output=True, text=True)
        except subprocess.TimeoutExpired:
            # Out of time is a wrong answer: dropping it would score a tool that stalls as never failing.
            return {"task": task["id"], "arm": arm, "model": model, "control": bool(task.get("control")),
                    "outcome": "wrong", "stopped": "timeout",
                    "grade": {"task": task["id"], "outcome": "wrong", "answer": None},
                    "outside_calls": [], "used_tool": False, "seconds": timeout, "tool_calls": 0,
                    "tool_errors": 0, "read_bytes": 0, "calls": [], "usage": {}, "cost_usd": None,
                    "turns": None, "error": "timeout", "answer_text": ""}
        seconds = round(time.monotonic() - start, 1)
        got = read_stream(r.stdout.splitlines(), model)
        if got["text"] is None:
            raise RuntimeError(f"no result event (exit {r.returncode}): {r.stderr.strip()[-200:]}")
        if got["error"] and got["error"] != "error_max_turns":
            # A rate limit or harness fault is a run that failed, never a wrong answer.
            raise RuntimeError(f"the harness ended with {got['error']}: {got['text'][-200:]}")
        graded = grade(task, got["text"], root)
        touched = any(used_tool(t, tool) for t in got["tools"])
        roots = tuple({str(tmp), str(tmp.resolve())})
        outside = [t for t in got["tools"] if escaped(t, roots)]
        # Reading outside the trial (the live repo, the battery's keys) voids a trial in any arm.
        stopped = "max_turns" if got["error"] == "error_max_turns" else None
        outcome = ("contaminated" if outside or (arm == "without" and touched)
                   else "wrong" if stopped and graded["outcome"] != "correct" else graded["outcome"])
        return {"task": task["id"], "arm": arm, "model": model, "control": bool(task.get("control")),
                "outcome": outcome, "stopped": stopped, "grade": graded, "outside_calls": outside,
                "used_tool": touched, "seconds": seconds, "tool_calls": len(got["tools"]),
                "tool_errors": sum(c["error"] for c in got["calls"]),
                "read_bytes": sum(c.get("bytes", 0) for c in got["calls"]),
                "calls": got["calls"], "usage": got["usage"], "cost_usd": got["cost_usd"],
                "turns": got["turns"], "error": got["error"], "answer_text": got["text"] if task.get("report") else got["text"][-2000:]}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def label_rows(rows: list[dict], battery: dict, battery_path: Path) -> list[dict]:
    """Each row with its task's `purpose` (None for a control) and its battery (the battery file's
    folder name), so a verdict reads it per purpose and pairs a task only within its battery."""
    purposes = {t.get("id"): t.get("purpose") for t in battery["tasks"] if isinstance(t, dict)}
    for r in rows:
        r["purpose"] = purposes.get(r["task"])
        r["battery"] = battery_path.resolve().parent.name
    return rows


LETTER = {"correct": "c", "wrong": "w", "no-answer-line": "n", "contaminated": "x"}


def pass_at(n: int, c: int, k: int) -> float | None:
    """pass@k: chance at least one of k trials drawn from n is correct, given c correct.
    None when fewer than k trials exist (contamination can leave a task short)."""
    if n < k:
        return None
    return 1.0 if n - c < k else 1.0 - comb(n - c, k) / comb(n, k)


def pass_all(n: int, c: int, k: int) -> float | None:
    """pass^k: chance all k trials drawn from n are correct, given c correct; None when n < k."""
    return None if n < k else comb(c, k) / comb(n, k)


def arm_line(rows: list[dict], arm: str, trials: int) -> str:
    """One arm over some trials: accuracy, cost per trial and per correct answer, calls, time,
    tool use, and pass@k with pass^k when there are repeats."""
    mine = [r for r in rows if r["arm"] == arm and r["outcome"] != "contaminated"]
    n = max(len(mine), 1)
    ok = sum(r["outcome"] == "correct" for r in mine)
    used = sum(r["used_tool"] for r in rows if r["arm"] == arm)
    cost = sum(r["cost_usd"] or 0 for r in mine)
    per_correct = f"${cost / ok:.3f}" if ok else "-"
    line = (f"{arm:8} {ok}/{len(mine)} correct; per trial ${cost / n:.3f}, per correct {per_correct}, "
            f"{sum(r['tool_calls'] for r in mine) / n:.1f} tool calls, "
            f"{sum(r.get('read_bytes', 0) for r in mine) / n / 1024:.1f} KB read, "
            f"{sum(r['seconds'] for r in mine) / n:.0f} s; tool used in {used}; ${cost:.2f} total")
    if arm == "skill":
        line += " (loads the user's settings and rules)"
    if trials > 1:
            per_task: dict[str, list[bool]] = {}
            for r in mine:
                per_task.setdefault(r["task"], []).append(r["outcome"] == "correct")
            k = trials
            full = [v for v in per_task.values() if len(v) >= k]
            if full:
                line += (f"; pass@{k} {sum(pass_at(len(v), sum(v), k) for v in full) / len(full):.2f}"
                         f", pass^{k} {sum(pass_all(len(v), sum(v), k) for v in full) / len(full):.2f}")
            if len(full) < len(per_task):
                line += f" ({len(per_task) - len(full)} task(s) short of {k} trials left out of pass@k)"
    return line


def summarize(rows: list[dict], arms: list[str], trials: int) -> str:
    """Per arm (separators and controls apart, when the battery marks controls), then the paired
    view: the tasks where the arms' correct counts differ, then one letter per trial and arm."""
    lines = []
    groups = [("", rows)]
    if any(r["control"] for r in rows):
        groups = [("separators", [r for r in rows if not r["control"]]),
                  ("controls", [r for r in rows if r["control"]])]
    for label, subset in groups:
        if label:
            lines.append(f"{label}:")
        lines += [arm_line(subset, arm, trials) for arm in arms]
    cells: dict[str, dict[str, str]] = {}
    for r in rows:
        row = cells.setdefault(r["task"] + (" (control)" if r["control"] else ""), {})
        row[r["arm"]] = row.get(r["arm"], "") + LETTER.get(r["outcome"], "?")
    if len(arms) > 1:
        differ = [t for t, row in cells.items() if len({row.get(a, "").count("c") for a in arms}) > 1]
        lines += ["", f"paired: {len(differ)} of {len(cells)} task(s) differ in correct trials"
                  + (": " + ", ".join(differ) if differ else "")]
    lines += ["", "task".ljust(38) + "".join(a.ljust(10) for a in arms)]
    for task_id, row in cells.items():
        lines.append(task_id.ljust(38) + "".join(row.get(a, "-").ljust(10) for a in arms))
    lines.append("one letter per trial: c correct, w wrong, n no ANSWER line, "
                 "x contaminated (left out of the score)")
    return "\n".join(lines)


def parse(argv: list[str]) -> argparse.Namespace:
    ap = argparse.ArgumentParser(prog="answer_run.py", description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog="example: answer_run.py evals/battery/battery.json "
                                        "--tasks retry-delay --trials 1")
    ap.add_argument("battery", type=Path)
    ap.add_argument("--arms", default="without,with", help="comma-separated: without, with, skill (default without,with)")
    ap.add_argument("--tasks", help="comma-separated task ids (default: all)")
    ap.add_argument("--trials", type=int, default=1, help="trials per task and arm (default 1)")
    ap.add_argument("--jobs", type=int, default=6, help="trials run at once (default 6)")
    ap.add_argument("--model", default=DEFAULT_MODEL, help=f"pinned model id (default {DEFAULT_MODEL})")
    ap.add_argument("--timeout", type=float, default=300, help="seconds per trial (default 300)")
    ap.add_argument("--max-turns", type=int, default=30, help="turn cap per trial (default 30)")
    ap.add_argument("--out", type=Path, help="also write the full record as JSON to this file")
    ap.add_argument("--json", action="store_true", help="print the full record instead of the summary")
    ap.add_argument("--dry-run", action="store_true", help="print the plan and call count; run nothing")
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    a = ap.parse_args(argv)
    a.arms = [x.strip() for x in a.arms.split(",") if x.strip()]
    bad = [x for x in a.arms if x not in ARMS]
    if bad or not a.arms:
        ap.error(f"unknown arm {', '.join(bad) or '(none)'}; valid: {', '.join(ARMS)}")
    if a.trials < 1 or a.jobs < 1:
        ap.error("--trials and --jobs must be at least 1")
    return a


def main(argv: list[str] | None = None) -> int:
    a = parse(sys.argv[1:] if argv is None else argv)
    try:
        battery, corpus = load(a.battery)
    except Usage as exc:
        print(f"answer_run: {exc}", file=sys.stderr)
        return 2
    tasks = battery["tasks"]
    if a.tasks:
        wanted = [t.strip() for t in a.tasks.split(",")]
        unknown = sorted(set(wanted) - {t["id"] for t in tasks})
        if unknown:
            print(f"answer_run: unknown task {', '.join(unknown)}; valid: "
                  f"{', '.join(t['id'] for t in tasks)}", file=sys.stderr)
            return 2
        tasks = [t for t in tasks if t["id"] in wanted]
    script = (a.battery.parent / str((battery.get("tool") or {}).get("script", ""))).resolve()
    try:
        tool = tool_of(battery.get("tool") or {}, script)
    except (ValueError, Usage) as exc:
        print(f"answer_run: {exc}", file=sys.stderr)
        return 2
    if any(ARMS[x][0] for x in a.arms) and not script.is_file():
        print(f"answer_run: the battery's tool {script} is not installed", file=sys.stderr)
        return 2
    card_file = a.battery.parent / str(battery.get("card", "card.md"))
    card = card_file.read_text() if card_file.is_file() else ""
    if "with" in a.arms and not card:
        print(f"answer_run: the `with` arm needs {card_file}", file=sys.stderr)
        return 2
    plan = [(t, arm) for t in tasks for arm in a.arms for _ in range(a.trials)]
    print(f"answer_run: {len(plan)} trials ({len(tasks)} tasks x {len(a.arms)} arms x {a.trials}) "
          f"on {a.model}, {a.jobs} at once", file=sys.stderr)
    if a.dry_run:
        return 0
    rows, failures = [], []
    run_dir = Path(tempfile.mkdtemp(prefix="answer-run-base-"))
    try:
        base = None
        if any(ARMS[x][0] for x in a.arms):
            try:
                base = build_base(battery, corpus, script, tool, run_dir)
            except (RuntimeError, OSError) as exc:
                print(f"answer_run: {exc}", file=sys.stderr)
                return 1
        with cf.ThreadPoolExecutor(max_workers=a.jobs) as pool:
            futures = {pool.submit(trial, corpus, base, script, tool, card, t, arm, a.model,
                                   a.timeout, a.max_turns): (t["id"], arm) for t, arm in plan}
            for fut in cf.as_completed(futures):
                try:
                    rows.append(fut.result())
                except EvalError as exc:
                    for f in futures:
                        f.cancel()
                    print(f"answer_run: {exc}", file=sys.stderr)
                    return 2
                except Exception as exc:  # a trial that could not run is named, never scored
                    failures.append(f"answer_run: {futures[fut][0]} ({futures[fut][1]}) did not run: {exc}")
    finally:
        shutil.rmtree(run_dir, ignore_errors=True)
    rows = label_rows(sorted(rows, key=lambda r: (r["task"], r["arm"])), battery, a.battery)
    record = {"battery": str(a.battery), "model": a.model, "arms": a.arms, "trials": a.trials,
              "rows": rows, "failed": failures}
    if a.out:
        a.out.write_text(json.dumps(record, indent=2))
    print(json.dumps(record, indent=2) if a.json else summarize(rows, a.arms, a.trials))
    for line in failures:
        print(line, file=sys.stderr)
    over = False
    for arm in a.arms:
        mine = [r for r in rows if r["arm"] == arm]
        dirty = [r for r in mine if r["outcome"] == "contaminated"]
        if dirty:
            outside = sum(bool(r["outside_calls"]) for r in dirty)
            print(f"answer_run: {len(dirty)} of {len(mine)} `{arm}` trials contaminated ({outside} read "
                  f"outside the trial folder); their `calls` in the record show how", file=sys.stderr)
        if mine and len(dirty) / len(mine) > CONTAMINATION_LIMIT:
            over = True
    if over:
        print(f"answer_run: an arm is over the {CONTAMINATION_LIMIT:.0%} contamination limit, so this run "
              "is not a clean measurement", file=sys.stderr)
        return 1
    return 1 if failures else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
