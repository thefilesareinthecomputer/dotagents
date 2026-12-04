#!/usr/bin/env python3
"""CodeQL lessons for the security review: the rules CodeQL has fired, and names it may flag.

    python3 codeql_lessons.py names PATH...            # Python names CodeQL may treat as secrets
    python3 codeql_lessons.py alerts --repo OWNER/NAME [--state open|fixed|dismissed|all]

`names` reads Python files (or folders of them) and lists every variable, parameter,
attribute, called function, keyword argument and string key whose name reads as a secret
(secret, password, credential, api key, private key, auth token). CodeQL's clear-text logging
and storage queries treat such a name as sensitive data wherever it flows into print,
logging or a file write, so each line is a candidate: rename a value that is not a secret,
and keep a real one out of print, logs and files. Module names bound by `import`, such as
the standard `secrets` module, are skipped. The match is this script's own approximation of
CodeQL's name heuristic, not CodeQL itself.

`alerts` reads a repository's code-scanning alerts through `gh` and groups them by rule,
so a review can see which CodeQL rules have fired there before and check a change for
the same pattern. No alerts is a valid answer and exits 0.

Exit codes: 0 nothing found, or no Python files given (said on stderr); 1 names found
(`names`); 2 a missing path, a file that cannot be parsed, a bad --repo, or `gh` failing.
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import sys
from pathlib import Path

EXIT_OK, EXIT_FOUND, EXIT_ERROR = 0, 1, 2

# Name segments that read as a secret on their own, and pairs that do only together.
# A bare "token" is not one: model tooling counts tokens everywhere, and CodeQL has not
# flagged those counts; a credential token is named as a pair (auth_token, access_token).
SENSITIVE_WORDS = frozenset({"secret", "secrets", "password", "passwords", "passwd", "passphrase",
                             "credential", "credentials", "apikey"})
SENSITIVE_PAIRS = frozenset({("api", "key"), ("private", "key"), ("access", "key"), ("secret", "key"),
                             ("auth", "token"), ("access", "token"), ("refresh", "token"), ("api", "token"),
                             ("bearer", "token"), ("session", "token")})
CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
# owner/repo, validated before it reaches a REST path: `../user` would leave `repos/`.
REPO_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}")  # used with fullmatch
CONTROL = re.compile(r"[\x00-\x1f\x7f]")
STATES = ("open", "fixed", "dismissed", "all")
SEVERITY_RANK = {"critical": 0, "high": 1, "error": 1, "medium": 2, "warning": 2, "low": 3, "note": 4}


def segments(name: str) -> list[str]:
    """`apiKey`, `api_key` and `API-KEY` all split to ['api', 'key']."""
    return [s for s in re.split(r"[^a-z0-9]+", CAMEL.sub("_", name).lower()) if s]


def is_sensitive(name: str) -> bool:
    segs = segments(name)
    if any(s in SENSITIVE_WORDS for s in segs):
        return True
    return any(pair in SENSITIVE_PAIRS for pair in zip(segs, segs[1:]))


def module_names(tree: ast.AST) -> set[str]:
    """Names bound by `import x` only. A name from `from x import y` is a value, such as a
    setting holding a key, so it is still checked, and so are attributes of a module."""
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                names.add((a.asname or a.name).split(".")[0])
    return names


def scan_source(text: str, filename: str = "<string>") -> list[tuple[int, str, str]]:
    """(line, kind, name) for each sensitive-looking name, first occurrence per (kind, name).
    Raises SyntaxError for a file Python cannot parse."""
    tree = ast.parse(text, filename=filename)
    skip = module_names(tree)
    found: dict[tuple[str, str], int] = {}

    def add(kind: str, name: str, line: int) -> None:
        if is_sensitive(name) and (kind, name) not in found:
            found[(kind, name)] = line

    for node in ast.walk(tree):
        line = getattr(node, "lineno", 0)
        if isinstance(node, ast.Name) and node.id not in skip:
            add("variable", node.id, line)
        elif isinstance(node, ast.Attribute):
            add("attribute", node.attr, line)
        elif isinstance(node, ast.arg):
            add("parameter", node.arg, line)
        # Function and class definitions are not reported: CodeQL reads a function's name as
        # sensitive where it is called, and the call's name is a variable or attribute above.
        elif isinstance(node, ast.keyword) and node.arg:
            add("keyword", node.arg, getattr(node, "lineno", line) or line)
        elif isinstance(node, ast.Subscript):
            key = node.slice
            if isinstance(key, ast.Constant) and isinstance(key.value, str):
                add("key", key.value, line)
        elif isinstance(node, ast.Dict):
            for k in node.keys:
                if isinstance(k, ast.Constant) and isinstance(k.value, str):
                    add("key", k.value, k.lineno)
    return sorted((line, kind, name) for (kind, name), line in found.items())


def python_files(paths: list[str]) -> tuple[list[Path], list[str]]:
    """The Python files named or under named folders, and the problems found on the way."""
    files, problems = [], []
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            files.extend(sorted(f for f in p.rglob("*.py") if "__pycache__" not in f.parts))
        elif p.is_file():
            if p.suffix == ".py":
                files.append(p)
            else:
                problems.append(f"skipped (not a Python file): {raw}")
        else:
            problems.append(f"no such file or folder: {raw}")
    return files, problems


def cmd_names(a: argparse.Namespace) -> int:
    files, problems = python_files(a.paths)
    missing = [p for p in problems if p.startswith("no such")]
    for p in problems:
        print(p, file=sys.stderr)
    if missing:
        print("check the paths and run again", file=sys.stderr)
        return EXIT_ERROR
    if not files:
        print("no Python files to check", file=sys.stderr)
        return EXIT_OK
    total, failed = 0, False
    for f in files:
        try:
            hits = scan_source(f.read_text(encoding="utf-8"), str(f))
        except (OSError, UnicodeDecodeError, SyntaxError) as e:
            print(f"cannot read {f}: {e}", file=sys.stderr)
            failed = True
            continue
        for line, kind, name in hits:
            print(f"{f}:{line}  {kind}  {name}")
        total += len(hits)
    if failed:
        print("some files were not checked; fix or remove them from the list", file=sys.stderr)
        return EXIT_ERROR
    if total:
        print(f"{total} name(s) in {len(files)} file(s) may read as secrets to CodeQL: rename any value that "
              "is not a secret; keep a real one out of print, logs and files", file=sys.stderr)
        return EXIT_FOUND
    print(f"no secret-looking names in {len(files)} file(s)", file=sys.stderr)
    return EXIT_OK


def fetch_alerts(repo: str, state: str) -> list[dict]:
    """Every code-scanning alert of the repository in that state, through `gh api`."""
    query = "per_page=100" + ("" if state == "all" else f"&state={state}")
    jq = ("[.[] | {rule: .rule.id, severity: (.rule.security_severity_level // .rule.severity), state, "
          "description: .rule.description, path: .most_recent_instance.location.path, "
          "line: .most_recent_instance.location.start_line}]")
    try:
        p = subprocess.run(["gh", "api", "--paginate", f"repos/{repo}/code-scanning/alerts?{query}", "--jq", jq],
                           capture_output=True, text=True, timeout=120)
    except FileNotFoundError:
        raise RuntimeError("gh is not installed; install the GitHub CLI and sign in with `gh auth login`")
    except subprocess.TimeoutExpired:
        raise RuntimeError("gh timed out after 120 s")
    if p.returncode != 0:
        raise RuntimeError(clean((p.stderr.strip().splitlines() or ["gh api failed"])[-1], 300))
    out: list[dict] = []
    for line in p.stdout.splitlines():  # --paginate with --jq prints one array per page
        if line.strip():
            try:
                page = json.loads(line)
            except ValueError:
                raise RuntimeError(f"gh returned output that is not JSON: {clean(line, 80)!r}")
            if not isinstance(page, list):
                raise RuntimeError("gh returned JSON that is not a list of alerts")
            out.extend(page)
    return out


def clean(text: object, limit: int = 200) -> str:
    """Alert text comes from whatever uploaded the analysis: no control characters, capped."""
    s = CONTROL.sub(" ", str(text))
    return s if len(s) <= limit else s[: limit - 3] + "..."


def group_alerts(alerts: list[dict]) -> list[dict]:
    """One row per rule: severity, counts per state, description and up to three locations."""
    rules: dict[str, dict] = {}
    for al in alerts:
        rule = clean(al.get("rule") or "unknown", 100)
        r = rules.setdefault(rule, {"rule": rule, "severity": clean(al.get("severity") or "unknown", 20),
                                    "description": clean(al.get("description") or ""), "states": {},
                                    "where": []})
        state = clean(al.get("state") or "unknown", 20)
        r["states"][state] = r["states"].get(state, 0) + 1
        if al.get("path") and len(r["where"]) < 3:
            r["where"].append(f"{clean(al['path'])}:{clean(al.get('line'), 10)}")
    return sorted(rules.values(), key=lambda r: (SEVERITY_RANK.get(r["severity"], 9),
                                                 -sum(r["states"].values()), r["rule"]))


def cmd_alerts(a: argparse.Namespace) -> int:
    if not REPO_RE.fullmatch(a.repo) or ".." in a.repo or a.repo.endswith("/."):
        print(f"not an owner/repo name: {a.repo!r}; pass it as OWNER/NAME", file=sys.stderr)
        return EXIT_ERROR
    try:
        alerts = fetch_alerts(a.repo, a.state)
    except RuntimeError as e:
        print(f"cannot read code-scanning alerts for {a.repo}: {e}", file=sys.stderr)
        return EXIT_ERROR
    if not alerts:
        print(f"no code-scanning alerts ({a.state}) on {a.repo}")
        return EXIT_OK
    for r in group_alerts(alerts):
        counts = ", ".join(f"{n} {s}" for s, n in sorted(r["states"].items()))
        print(f"{r['rule']}  [{r['severity']}]  {counts}")
        if r["description"]:
            print(f"  {r['description']}")
        for w in r["where"]:
            print(f"  {w}")
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="codeql_lessons.py", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="examples:\n  codeql_lessons.py names scripts/tool.py tests/\n"
               "  codeql_lessons.py alerts --repo OWNER/NAME --state open")
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("names", help="list Python names CodeQL may treat as secrets")
    n.add_argument("paths", nargs="+", metavar="PATH", help="Python files or folders")
    n.set_defaults(func=cmd_names)
    al = sub.add_parser("alerts", help="group a repository's code-scanning alerts by rule")
    al.add_argument("--repo", required=True, metavar="OWNER/NAME")
    al.add_argument("--state", choices=STATES, default="all", help="which alerts (default: all)")
    al.set_defaults(func=cmd_alerts)
    a = ap.parse_args(argv)
    return a.func(a)


if __name__ == "__main__":
    if sys.platform == "win32":  # the console code page is not UTF-8; alert text and paths often are
        for _stream in (sys.stdout, sys.stderr):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
