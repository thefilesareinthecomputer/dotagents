#!/usr/bin/env python3
"""Check every hook in the repo's manifests against the hook standard (references/standard.md).

  check_hooks.py check [--hook NAME] [--harness H] [--repo PATH]
  check_hooks.py neighbors NAME [--harness H] [--repo PATH]

`check`, per manifest entry of the harness (default claude-code) in the repo (default: this one):
  - a test under tests/station-hooks names the script;
  - the script ends its own failures through hooks/_fail.py or _require.sh's hook_fail (H3);
  - its `contract` (H2) is complete. For a guard, its reasons' fixtures run through the staged hook,
    each `refuse` fixture refused (let through, for a record-only guard) and each `pass` fixture let
    through, and each `pass` fixture is let through by every neighbor on the same event and matcher
    (H4.3). A crash (an exit other than 0 or 2) or a timeout is reported, never read as a pass.
A `"contract": "pending"` entry passes the contract checks but still fails without a test or a
failure ending; an entry with no contract fails. Run `check` without --hook after any change, so a
neighbor's remedies also run through the changed hook.
Prints PASS, PENDING or FAIL per hook, then a summary. Exit 0 when nothing fails, 1 when a hook
fails, 2 on a usage error.

`neighbors` prints the hooks that share each of the named hook's bindings, the helpers it loads,
and a grep command per helper that lists what else loads it.

Reads hooks/manifest.json, the hook files `sync-hooks.sh --list` names and the tool classes from
hooks/_input.py, so none of them is restated here. Hooks run staged in a temporary
folder, as a station holds them, with a temporary state folder. Stdlib only, Python 3.9 or newer.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
TESTS = REPO / "tests" / "station-hooks"
KINDS = ("guard", "advisory", "notice")
RUNS = ("main", "subagent", "headless", "probe")
REASON_ID = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
FAIL_ENDING = re.compile(r"\b_fail\b|\bhook_fail\b|_require\.sh")
HELPER = re.compile(r"""(?:sibling|_load|fail_helper)\(\s*["'](\w+)["']|["'](_[a-z_]+)\.py["']|(_require)\.sh""")
TIMEOUT = 20


class Usage(Exception):
    pass


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise Usage(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module          # a dataclass in the module looks itself up here while it loads
    spec.loader.exec_module(module)
    return module


def entries_and_files(harness: str) -> tuple[list[dict], list[Path], dict[str, list[str]]]:
    hooks_input = load(REPO / "hooks" / "_input.py", "hooks_input_for_check")
    try:
        entries = json.loads((REPO / "hooks" / "manifest.json").read_text(encoding="utf-8"))["entries"]
    except (OSError, ValueError, KeyError) as exc:
        raise Usage(f"hooks/manifest.json does not load: {exc}")
    listed = subprocess.run(["bash", str(REPO / "sync-hooks.sh"), "--list"], capture_output=True, text=True,
                            timeout=60, stdin=subprocess.DEVNULL)
    if listed.returncode != 0 or not listed.stdout.split():
        raise Usage(f"sync-hooks.sh --list named no hook files: {listed.stderr.strip() or 'no output'}")
    files = [REPO / "hooks" / name for name in listed.stdout.split()]
    classes = hooks_input.TOOL_CLASSES.get(harness)
    if not classes:
        raise Usage(f"no tool classes for harness {harness!r} in hooks/_input.py")
    return [e for e in entries if e.get("script")], files, classes


def bindings(entry: dict) -> list[tuple[str, str]]:
    """(event, matcher class) pairs; an unmatched event is ('Event', '*')."""
    out = []
    for b in entry.get("bindings", []):
        for m in b.get("matcher") or ["*"]:
            out.append((b["event"], m))
    return out


def overlaps(a: tuple[str, str], b: tuple[str, str]) -> bool:
    """Two bindings meet on the same event when their matcher classes match or either has none."""
    return a[0] == b[0] and (a[1] == b[1] or "*" in (a[1], b[1]))


def neighbors_of(entry: dict, entries: list[dict]) -> list[dict]:
    mine = bindings(entry)
    return [e for e in entries if e is not entry and any(overlaps(m, o) for m in mine for o in bindings(e))]


def helpers_of(script: Path, files: list[Path]) -> list[Path]:
    """The seed files a hook loads by name: `_fail.py`, `_require.sh`, or a sibling hook it borrows."""
    by_stem = {f.stem: f for f in files}
    found = set()
    for m in HELPER.finditer(script.read_text(encoding="utf-8", errors="replace")):
        stem = next(g for g in m.groups() if g)
        if stem in by_stem and by_stem[stem] != script:
            found.add(by_stem[stem])
    return sorted(found)


def stage(files: list[Path], into: Path) -> Path:
    hooks = into / "hooks"
    hooks.mkdir(parents=True)
    for f in files:
        shutil.copy2(f, hooks / f.name)
    (into / "skills").symlink_to(REPO / "skills")
    return hooks


def run_hook(script: Path, payload: dict, env: dict) -> str:
    """'refuse', 'pass', 'crash' (an exit other than 0 or 2, which a harness reads as a pass) or
    'timeout', from the hook's exit code and output."""
    argv = ["bash", str(script)] if script.suffix == ".sh" else [sys.executable, str(script)]
    try:
        p = subprocess.run(argv, input=json.dumps(payload), capture_output=True, text=True, timeout=TIMEOUT, env=env)
    except subprocess.TimeoutExpired:
        return "timeout"
    out = p.stdout.replace(" ", "")
    # Asking the user stops the call as surely as a denial does, so an ask counts as a refusal.
    if p.returncode == 2 or any(f'"{k}":"{v}"' in out for k, v in
                                (("permissionDecision", "deny"), ("permissionDecision", "ask"), ("decision", "block"))):
        return "refuse"
    return "pass" if p.returncode == 0 else "crash"


def payload(event: str, tool: str | None, fixture: dict) -> dict:
    base = {"hook_event_name": event, "session_id": "check-hooks", "cwd": str(REPO)}
    if tool:
        base["tool_name"] = tool
    return {**base, **fixture}


def contract_problems(contract: object) -> list[str]:
    if not isinstance(contract, dict):
        return ["`contract` must be an object (references/standard.md H2), or \"pending\" for a hook that predates it"]
    out = []
    if contract.get("kind") not in KINDS:
        out.append(f"contract `kind` must be one of {', '.join(KINDS)}")
    if not isinstance(contract.get("threat"), str) or not contract["threat"].strip():
        out.append("contract `threat` must say whom the hook steers and what is out of its reach")
    runs = contract.get("runs")
    if not isinstance(runs, list) or not runs or not set(runs) <= set(RUNS):
        out.append(f"contract `runs` must list where it runs, from {', '.join(RUNS)}")
    budget = contract.get("budget_ms")
    if isinstance(budget, bool) or not isinstance(budget, int) or budget <= 0:
        out.append("contract `budget_ms` must be a positive whole number of milliseconds")
    reasons = contract.get("reasons", [])
    if contract.get("kind") == "guard" and not reasons:
        out.append("a guard's contract lists at least one reason it refuses")
    if not isinstance(reasons, list):
        return out + ["contract `reasons` must be a list"]
    seen = set()
    for i, r in enumerate(reasons):
        where = f"reason {i + 1}"
        if not isinstance(r, dict):
            out.append(f"{where} must be an object")
            continue
        rid = r.get("id")
        if not isinstance(rid, str) or not REASON_ID.match(rid) or rid in seen:
            out.append(f"{where} needs a unique `id` of lowercase words and hyphens")
        seen.add(rid)
        for key in ("message", "remedy"):
            if not isinstance(r.get(key), str) or not r[key].strip():
                out.append(f"reason {rid or i + 1} needs a `{key}`")
        if "pass" in r and not isinstance(r["pass"], dict):
            out.append(f"reason {rid or i + 1} `pass` must be a fixture object")
        if contract.get("kind") != "guard":
            continue                    # advisory and notice reasons are checked by their own suites (H2.5)
        if not isinstance(r.get("refuse"), dict):
            out.append(f"reason {rid or i + 1} needs a `refuse` fixture that triggers it")
        if r.get("remedy") != "ask-user" and not isinstance(r.get("pass"), dict):
            out.append(f"reason {rid or i + 1} needs a `pass` fixture, its remedy applied; a rule with no "
                       "passing remedy cannot be satisfied (T3.2). Use remedy \"ask-user\" only when the user decides")
        events = r.get("events")
        if events is not None and (not isinstance(events, list) or not all(isinstance(e, str) for e in events)):
            out.append(f"reason {rid or i + 1} `events` must be a list of event names it applies to")
    if "record_only" in contract and not isinstance(contract["record_only"], bool):
        out.append("contract `record_only` must be true or false")
    return out


def check_entry(entry: dict, entries: list[dict], source: Path, stage_dir, test_text: str, classes: dict,
                env: dict) -> tuple[str, list[str]]:
    name = entry["script"]
    problems = []
    if name not in test_text:
        problems.append(f"no test under tests/station-hooks names {name} (H8)")
    if not FAIL_ENDING.search(source.read_text(encoding="utf-8", errors="replace")):
        problems.append("its own failures do not end through hooks/_fail.py or _require.sh's hook_fail (H3)")
    contract = entry.get("contract")
    if contract is None:
        problems.append("no `contract` in its manifest entry (H2)")
        return "FAIL", problems
    if contract == "pending":
        return ("FAIL", problems) if problems else ("PENDING", [])
    shape = contract_problems(contract)
    if shape:
        return "FAIL", problems + shape
    if contract["kind"] != "guard":
        return ("FAIL" if problems else "PASS"), problems
    staged = stage_dir()                # staged only when a contract has fixtures to run
    script = staged / name
    # A record-only guard logs what it would refuse and lets everything through (H5.3).
    want_refuse = "pass" if contract.get("record_only") else "refuse"
    neighbors = neighbors_of(entry, entries)
    for event, cls in bindings(entry):
        tool = (classes.get(cls) or [None])[0] if cls != "*" else None
        if tool and "*" in tool:
            tool = None
        for r in contract.get("reasons", []):
            if r.get("events") and event not in r["events"]:
                continue                # this reason applies to the hook's other events only
            named = r["refuse"].get("tool_name")
            if named and cls != "*" and named not in classes.get(cls, []):
                continue                # a fixture naming its tool runs on that tool's binding only
            got = run_hook(script, payload(event, tool, r["refuse"]), env)
            if got != want_refuse:
                problems.append(f"reason {r['id']}: its `refuse` fixture gave {got} on {event}/{cls}, "
                                f"expected {want_refuse}")
            if "pass" not in r:
                continue
            got = run_hook(script, payload(event, tool, r["pass"]), env)
            if got != "pass":
                problems.append(f"reason {r['id']}: its remedy gave {got} from the hook itself on {event}/{cls}"
                                + (" (T3.2)" if got == "refuse" else ""))
            for n in neighbors:
                if not any(overlaps((event, cls), o) for o in bindings(n)):
                    continue
                got = run_hook(staged / n["script"], payload(event, tool, r["pass"]), env)
                if got == "refuse":
                    problems.append(f"reason {r['id']}: its remedy is refused by neighbor {n['script']} on "
                                    f"{event}/{cls}; the two hooks contradict each other (T4.4)")
                elif got != "pass":
                    problems.append(f"reason {r['id']}: neighbor {n['script']} gave {got} on its remedy")
    return ("FAIL" if problems else "PASS"), problems


def cmd_check(args) -> int:
    entries, files, classes = entries_and_files(args.harness)
    if args.hook and args.hook not in {e["script"] for e in entries}:
        raise Usage(f"no hook named {args.hook} in the {args.harness} manifests; `check` with no --hook lists them all")
    test_text = "\n".join(t.read_text(encoding="utf-8", errors="replace")
                          for t in sorted(TESTS.glob("test-*")) if t.is_file())
    sources = {f.name: f for f in files}
    with tempfile.TemporaryDirectory(prefix="check-hooks-") as tmp:
        staged: list[Path] = []

        def stage_dir() -> Path:
            if not staged:
                staged.append(stage(files, Path(tmp) / "stage"))
            return staged[0]

        env = dict(os.environ, XDG_STATE_HOME=str(Path(tmp) / "state"), CLAUDE_HOOKS_PROBE="1")
        counts = {"PASS": 0, "PENDING": 0, "FAIL": 0}
        for e in entries:
            if args.hook and e["script"] != args.hook:
                continue
            verdict, problems = check_entry(e, entries, sources[e["script"]], stage_dir, test_text, classes, env)
            counts[verdict] += 1
            print(f"{verdict:<8}{e['script']}" + ("" if not problems else ": " + "; ".join(problems)))
    print(f"check_hooks: {counts['PASS']} pass, {counts['PENDING']} pending (predate the standard), "
          f"{counts['FAIL']} fail.", file=sys.stderr if counts["FAIL"] else sys.stdout)
    if counts["FAIL"]:
        print("Next step: fix each FAIL line; the standard is skills/tool-design/references/hook/standard.md.", file=sys.stderr)
    return 1 if counts["FAIL"] else 0


def cmd_neighbors(args) -> int:
    entries, files, _ = entries_and_files(args.harness)
    entry = next((e for e in entries if e["script"] == args.name), None)
    if entry is None:
        raise Usage(f"no hook named {args.name} in the {args.harness} manifests")
    source = next(f for f in files if f.name == args.name)
    for event, cls in bindings(entry):
        names = [e["script"] for e in entries
                 if e is not entry and any(overlaps((event, cls), o) for o in bindings(e))]
        print(f"{event}/{cls}: " + (", ".join(names) or "no other hook"))
    helpers = helpers_of(source, files)
    print("helpers it loads: " + (", ".join(h.name for h in helpers) or "none found by name; read how it imports"))
    for h in helpers:
        print(f"  importers: grep -rln {h.stem} {REPO / 'hooks'} {REPO / 'tests'}")
    return 0


def main(argv: list[str] | None = None) -> int:
    global REPO, TESTS                  # --repo points every helper at another checkout
    ap = argparse.ArgumentParser(
        description="Check hooks against the hook standard (skills/tool-design/references/hook/standard.md).",
        epilog="examples:\n  check_hooks.py check\n  check_hooks.py check --hook protected_paths.py\n"
               "  check_hooks.py neighbors protected_paths.py\n\n"
               "exit codes: 0 nothing fails, 1 a hook fails, 2 usage error",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="every manifest entry, or one with --hook")
    c.add_argument("--hook", help="check only this script name")
    n = sub.add_parser("neighbors", help="hooks sharing the named hook's bindings, and its helpers")
    n.add_argument("name")
    for p in (c, n):
        p.add_argument("--harness", default="claude-code", help="the manifests to read (default claude-code)")
        p.add_argument("--repo", type=Path, default=REPO, help="the repo whose hooks to check (default: this one)")
    args = ap.parse_args(argv)
    REPO = args.repo.resolve()
    TESTS = REPO / "tests" / "station-hooks"
    try:
        return cmd_check(args) if args.cmd == "check" else cmd_neighbors(args)
    except (Usage, OSError, subprocess.SubprocessError) as exc:
        print(f"check_hooks: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    if sys.platform == "win32":  # the console code page is not UTF-8; hook messages often are
        for _stream in (sys.stdout, sys.stderr):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
