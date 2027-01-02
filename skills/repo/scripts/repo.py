#!/usr/bin/env python3
"""Purpose: Check repository setup and contents against the house standard.
Radius: Audit and rules report only. Baseline can write approved local files and GitHub settings.

  repo.py audit [PATH] [--kind KIND] [--setup-only] [--offline] [--json]   read-only report
  repo.py baseline [PATH] [--rule RULE] [--public] [--yes] [--dry-run]   lay out or fix
  repo.py rules [--json]                                                 every rule id

`audit` checks how the repo is set up (layout, ignore rules, branches, GitHub settings) and
what it holds (open Dependabot alerts, the offline OSV check, the sanitize sweep). Malware is
/scan's job, run on its own. `baseline` lays out a folder that is not a repo yet, and in an
existing repo fixes each drift on a yes, or one `--rule` with `--yes` without a terminal.
The values live in ../standard.json and the reasons in ../references/standard.md. Files are
created when missing and never overwritten. GitHub is read and written with `gh`.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

VERSION = "1.0.0"
SKILL = Path(__file__).resolve().parent.parent
STANDARD = SKILL / "standard.json"
TEMPLATE = SKILL / "template"
EXIT_OK, EXIT_DRIFT, EXIT_USAGE, EXIT_UNCHECKED = 0, 1, 2, 4
TIMEOUT = 30
SLUG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]*/(?!\.\.?$)[A-Za-z0-9._-]+$")


class UsageError(Exception):
    pass


def load_standard() -> dict:
    return json.loads(STANDARD.read_text(encoding="utf-8"))


def run(argv: list[str], cwd: Path | None = None, inp: str | None = None) -> tuple[int, str, str]:
    if argv[:1] == ["git"]:
        # A repo's own config can name a command git runs on `ls-files` (core.fsmonitor), so
        # auditing someone else's checkout would run it. Turn it off for every call.
        argv = ["git", "-c", "core.fsmonitor=false"] + argv[1:]
    try:
        # surrogateescape: a file name that is not UTF-8 (possible on Linux) reaches a rule as text
        # instead of crashing the audit
        p = subprocess.run(argv, cwd=cwd, input=inp, capture_output=True, text=True, errors="surrogateescape",
                           timeout=TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 127, "", str(exc)
    return p.returncode, p.stdout, p.stderr


# ---------------------------------------------------------------- the repo

@dataclass
class Repo:
    path: Path
    kind: str
    slug: str | None = None
    public: bool | None = None
    gh_ok: bool = False
    gh_note: str = ""
    cache: dict = field(default_factory=dict)

    def gh(self, endpoint: str) -> tuple[int, object]:
        """(status, parsed body). status: 200 ok, 404 absent, 0 could not ask."""
        if endpoint in self.cache:
            return self.cache[endpoint]
        code, out, err = run(["gh", "api", "-i", endpoint])
        if code == 127:
            res = (0, None)
        else:
            head, _, body = out.partition("\r\n\r\n") if "\r\n\r\n" in out else out.partition("\n\n")
            m = re.search(r"HTTP/[\d.]+ (\d{3})", head)
            status = int(m.group(1)) if m else (200 if code == 0 else 0)
            try:
                parsed = json.loads(body) if body.strip() else None
            except ValueError:
                parsed = None
            res = (status, parsed)
        self.cache[endpoint] = res
        return res


def origin_slug(path: Path) -> str | None:
    code, out, _ = run(["git", "-C", str(path), "remote", "get-url", "origin"])
    if code != 0:
        return None
    s = re.sub(r"^(https://github\.com/|git@github\.com:|ssh://git@github\.com/)", "", out.strip())
    s = re.sub(r"\.git$", "", s)
    return s if SLUG.match(s) else None


def open_repo(path: Path, kind: str, offline: bool) -> Repo:
    if not (path / ".git").exists():
        raise UsageError(f"{path} is not the root of a git repository")
    repo = Repo(path, kind, origin_slug(path))
    if offline:
        repo.gh_note = "--offline"
    elif not shutil.which("gh"):
        repo.gh_note = "gh is not installed"
    elif not repo.slug:
        repo.gh_note = "origin is not a GitHub repo"
    else:
        status, body = repo.gh(f"repos/{repo.slug}")
        if status == 200 and isinstance(body, dict):
            repo.gh_ok, repo.public = True, not body.get("private", True)
        else:
            repo.gh_note = f"could not read repos/{repo.slug} (HTTP {status or 'none'}); check `gh auth status`"
    return repo


# ---------------------------------------------------------------- results

PASS, DRIFT, WARN, UNCHECKED, SKIP = "pass", "drift", "warn", "unchecked", "n/a"


@dataclass
class Result:
    rule: str
    status: str
    detail: str

    def __post_init__(self):
        # A detail can quote the audited repo's own text (a README heading, a file name), which
        # its author chose: replace control characters so it cannot reach the terminal or split
        # the one-line-per-rule output (T10.4 in lib/standards/tooling.md).
        self.detail = "".join(ch if ch.isprintable() else "?" for ch in self.detail)


def preset_release(root: Path, version: str, fix: str) -> str:
    """Why a dev version already decides the next release's size, or "": the next release defaults
    to a patch, so a .dev past the next patch of the latest v-tag makes it a minor or major unasked.
    `fix` names how to set a version, with {v} for it."""
    m = re.match(r"(\d+)\.(\d+)\.(\d+)\.dev", version)
    _, tags, _ = run(["git", "-C", str(root), "tag", "-l", "v*", "--sort=-v:refname"])
    last = next((t for t in (re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)", x.strip()) for x in tags.splitlines()) if t), None)
    if not m or not last:
        return ""
    have, was = tuple(map(int, m.groups())), tuple(map(int, last.groups()))
    nxt = (was[0], was[1], was[2] + 1)
    if have <= nxt:
        return ""
    after = ".".join(map(str, nxt)) + ".dev0"
    return (f"{version} presets a {'major' if have[0] > was[0] else 'minor'} release after {last.group(0)}; a"
            f" release defaults to a patch, so {fix.format(v=after)} and raise it in the release PR only on"
            " the user's word or a change whose impact calls for it")


def res(rule: str, ok: bool, detail: str, soft: bool = False) -> Result:
    return Result(rule, PASS if ok else (WARN if soft else DRIFT), detail)


# ---------------------------------------------------------------- local rules

def manifests(root: Path, std: dict) -> dict[str, list[str]]:
    """Ecosystem -> directories (`/` or `/sub`) holding its manifests, test fixtures left out."""
    names = set(std["dependabot"]["skip_path_segments"])
    prefixes = tuple(std["dependabot"]["skip_segment_prefixes"])
    code, out, _ = run(["git", "-C", str(root), "ls-files", "-z"])
    files = [f for f in out.split("\0") if f] if code == 0 else []
    found: dict[str, set[str]] = {}

    def skipped(rel: str) -> bool:
        # a quote, backslash or control character in a folder name could break out of the YAML string
        if re.search(r'["\\\x00-\x1f]', str(Path(rel).parent)):
            return True
        return any(seg in names or seg.startswith(prefixes) for seg in Path(rel).parts[:-1])

    def add(eco: str, rel: str) -> None:
        d = "/" + str(Path(rel).parent).replace("\\", "/")
        found.setdefault(eco, set()).add("/" if d in ("/.", "/") else d)

    files = [f for f in files if not skipped(f)]
    uv_dirs = {Path(f).parent for f in files if Path(f).name == "uv.lock"}
    for f in files:
        name = Path(f).name
        if name == "uv.lock":
            add("uv", f)
        elif name == "pyproject.toml" and Path(f).parent not in uv_dirs:   # uv covers its own pyproject
            add("pip", f)
        elif re.fullmatch(r"requirements[^/]*\.txt", name):
            add("pip", f)
        elif name == "package.json":
            add("npm", f)
        elif f.startswith(".github/workflows/") and f.endswith((".yml", ".yaml")):
            found.setdefault("github-actions", set()).add("/")
    return {k: sorted(v) for k, v in sorted(found.items())}


def render_dependabot(root: Path, std: dict) -> str:
    d = std["dependabot"]
    lines = ["# Generated by the repo skill from its standard.json. Weekly updates, a 7-day cooldown,",
             "# minor and patch grouped (majors one per package), security fixes grouped.",
             "version: 2", "updates:"]
    for eco, dirs in manifests(root, std).items():
        lines += [f'  - package-ecosystem: "{eco}"']
        if len(dirs) == 1:
            lines += [f'    directory: "{dirs[0]}"']
        else:
            lines += ["    directories:"] + [f'      - "{x}"' for x in dirs]
        lines += ["    schedule:", f'      interval: "{d["interval"]}"',
                  "    cooldown:", f'      default-days: {d["cooldown_days"]}', "    groups:"]
        if eco == "github-actions":
            lines += ["      actions:", '        patterns: ["*"]']
        else:
            lines += ["      minor-and-patch:", '        update-types: ["minor", "patch"]',
                      "      security:", '        applies-to: security-updates', '        patterns: ["*"]']
    return "\n".join(lines) + "\n"


def check_dependabot(repo: Repo, std: dict) -> Result:
    rule = "dependabot.config"
    if repo.kind != std["dependabot"]["applies_to"]:
        return Result(rule, SKIP, "publish copies take alerts only; updates run in the source repo")
    p = repo.path / ".github" / "dependabot.yml"
    need = set(manifests(repo.path, std))
    if not p.exists():
        if not need:
            return Result(rule, SKIP, "no tracked dependency manifest or workflow to update")
        return Result(rule, DRIFT, ".github/dependabot.yml is missing")
    text = p.read_text(encoding="utf-8", errors="replace")
    ecos = set(re.findall(r'package-ecosystem:\s*"?([\w-]+)"?', text))
    problems = []
    if need - ecos:
        problems.append("no entry for " + ", ".join(sorted(need - ecos)))
    if ecos - need:
        # Dependabot fails a run whose directory holds no manifest.
        problems.append("entry with no manifest left: " + ", ".join(sorted(ecos - need)))
    entries = len(re.findall(r"package-ecosystem:", text))
    weekly = len(re.findall(r'interval:\s*"?' + re.escape(std["dependabot"]["interval"]), text))
    cool = len(re.findall(r"default-days:\s*" + str(std["dependabot"]["cooldown_days"]) + r"\b", text))
    if weekly < entries:
        problems.append(f"{entries - weekly} entry not {std['dependabot']['interval']}")
    if cool < entries:
        problems.append(f"{entries - cool} entry without a {std['dependabot']['cooldown_days']}-day cooldown")
    return res(rule, not problems, "; ".join(problems) or f"covers {', '.join(sorted(ecos)) or 'nothing to update'}")


def cli_surface(root: Path, std: dict) -> str | None:
    """Where this repo exposes a command line a person can run: the first tracked file that shows
    one, with what it shows. Empty when none is found, None when git cannot list the files. Test
    fixtures and examples are left out, as they are for dependency manifests."""
    names = set(std["dependabot"]["skip_path_segments"])
    prefixes = tuple(std["dependabot"]["skip_segment_prefixes"])
    code, out, _ = run(["git", "-C", str(root), "ls-files", "-z"])
    if code != 0:
        return None
    for f in sorted(x for x in out.split("\0") if x):
        parts = Path(f).parts
        if any(seg in names or seg.startswith(prefixes) for seg in parts[:-1]):
            continue
        name = parts[-1]
        if len(parts) == 2 and parts[0] == "bin":
            return f"{f} is a program under bin/"
        script = name.endswith(".py") and ("scripts" in parts[:-1] or name in ("cli.py", "__main__.py"))
        if name not in ("pyproject.toml", "package.json") and not script:
            continue
        if (root / f).is_symlink():
            continue        # a link can point outside the repo; only the tracked file itself counts
        try:
            with open(root / f, "rb") as fh:
                text = fh.read(262144).decode("utf-8", errors="replace")
        except OSError:
            continue        # tracked but gone from the working tree: it cannot show a command line
        if name == "pyproject.toml" and re.search(r"^\[(project\.scripts|tool\.poetry\.scripts)\]", text, re.M):
            return f"{f} declares console scripts"
        if name == "package.json" and re.search(r'^\s*"bin"\s*:', text, re.M):
            return f"{f} declares a bin entry"
        if script and re.search(r"\bargparse\.ArgumentParser\(|\bclick\.(command|group)\b|\btyper\.Typer\(", text):
            return f"{f} parses command-line arguments"
    return ""


def check_readme_cli(repo: Repo, std: dict) -> Result:
    """A repo with a command-line surface tells a person how to drive it by hand, in a README section
    with a fixed title, directly after the intro, install and quick start. A warning: finding the
    surface is a heuristic."""
    rule, want = "layout.readme_cli_section", std["layout"]["readme_cli_section"]
    title = want["title"]
    surface = cli_surface(repo.path, std)
    if surface is None:
        return Result(rule, UNCHECKED, "git could not list the tracked files")
    if not surface:
        return res(rule, True, "no command-line surface found")
    readme = repo.path / "README.md"
    if not readme.is_file():
        return res(rule, False, f"README.md is missing, and {surface}", soft=True)

    def norm(text: str) -> str:
        return re.sub(r"\s+", " ", text.replace("’", "'")).strip().lower()

    heads, fenced = [], False
    for line in readme.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
            continue
        m = None if fenced else re.match(r"(#{1,6})\s+(.*?)\s*#*\s*$", line)
        if m:
            heads.append((len(m.group(1)), m.group(2)))
    at = next((i for i, (_, h) in enumerate(heads) if norm(h) == norm(title)), None)
    if at is None:
        return res(rule, False, f'README.md has no "{title}" section, and {surface}', soft=True)
    early = [norm(w) for w in want["may_precede"]]
    late = [h for level, h in heads[:at] if level == heads[at][0] and not any(w in norm(h) for w in early)]
    if late:
        return res(rule, False, f'"{title}" comes after "{late[0][:80]}"; it belongs directly after the intro, '
                                "install and quick start", soft=True)
    return res(rule, True, f"present, directly after the intro and quick start ({surface})")


def folder_pointers(root: Path, lay: dict) -> tuple[list[str], list[str]] | None:
    """Folders below the root holding a tracked AGENTS.md: (those with no CLAUDE.md, those whose
    CLAUDE.md is more than the pointer). Test fixtures and templates are data, not the repo's
    rules, and are left out. None when git cannot list the tracked files."""
    code, out, _ = run(["git", "-C", str(root), "ls-files", "-z"])
    if code:
        return None
    skip = set(lay["folder_pointer_skip"])
    folders = sorted(f[:-len("/AGENTS.md")] for f in out.split("\0")
                     if f.endswith("/AGENTS.md") and not skip & set(f.split("/")[:-1])
                     and not any(seg.startswith(("fixture-", "fixture_")) for seg in f.split("/")))
    missing, wordy = [], []
    for d in folders:
        cm = root / d / "CLAUDE.md"
        if cm.is_symlink():
            # a link to the sibling AGENTS.md gives Claude Code the same rules; a link elsewhere does not
            if cm.resolve() != (root / d / "AGENTS.md").resolve():
                wordy.append(d)
            continue
        if not cm.is_file():
            missing.append(d)
            continue
        body = [ln.strip() for ln in cm.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
        if body != [lay["claude_md_pointer"]]:
            wordy.append(d)
    return missing, wordy


def check_local(repo: Repo, std: dict) -> list[Result]:
    root, lay, out = repo.path, std["layout"], []
    missing = [f for f in lay["root_files"] if not (root / f).is_file()]
    out.append(res("layout.root_files", not missing, "missing: " + ", ".join(missing) if missing else "present"))
    cm = root / "CLAUDE.md"
    if cm.is_file():
        body = [ln for ln in cm.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
        ok = any(lay["claude_md_pointer"] in ln or "AGENTS.md" in ln for ln in body) and len(body) <= 3
        out.append(res("layout.claude_md_pointer", ok,
                       "points at AGENTS.md" if ok else "CLAUDE.md should only point at AGENTS.md (`@AGENTS.md`)"))
    gaps = folder_pointers(root, lay)
    if gaps is None:
        out.append(Result("layout.folder_claude_md", UNCHECKED, "git could not list the tracked files"))
    else:
        missing, wordy = gaps
        detail = "; ".join(p for p in (("no CLAUDE.md beside AGENTS.md in " + ", ".join(missing)) if missing else "",
                                       ("CLAUDE.md is more than `@AGENTS.md` in " + ", ".join(wordy)) if wordy else "")
                           if p)
        out.append(res("layout.folder_claude_md", not missing and not wordy,
                       detail or "every folder AGENTS.md has a CLAUDE.md that only imports it"))
    if repo.kind == "working":
        gone = [f for f in lay["required_folders"] if not (root / f).is_dir()]
        out.append(res("layout.folders", not gone, "missing: " + ", ".join(gone) if gone else "present"))
    else:
        out.append(res("layout.folders", not (root / "tasks").exists(),
                       "a publish copy holds no tasks/" if (root / "tasks").exists() else "no working notes"))
    old = [f"{a} (now {b})" for a, b in lay["retired_names"].items() if (root / a.rstrip("/")).exists()]
    out.append(res("layout.retired_names", not old, "move " + ", ".join(old) if old else "none", soft=True))
    out.append(check_readme_cli(repo, std))
    probes = list(std["gitignore"]["always"])
    if repo.public or repo.public is None and repo.kind == "publish-copy":
        probes += std["gitignore"]["when_public"]
    code, out_text, _ = run(["git", "-C", str(root), "check-ignore", "--no-index", "--stdin"], inp="\n".join(probes))
    ignored = set(out_text.splitlines())
    loose = [p for p in probes if p not in ignored]
    out.append(res("gitignore.baseline", not loose, "not ignored: " + ", ".join(loose) if loose else "all ignored"))
    out.append(check_dependabot(repo, std))
    uv = check_uv(repo, std)
    out += uv if uv else check_version(repo, std)
    return out


VERSION_TEXT = re.compile(r"^\d+\.\d+\.\d+(\.dev\d+)?$")


def check_version(repo: Repo, std: dict) -> list[Result]:
    """A working repo that is not a uv tool keeps its release number in a root VERSION file, carries
    a dev version on develop, and has CI tag every merge to main: the same flow as a uv tool, with
    the version script and workflow from template/release/. A publish copy gets no version rule."""
    if repo.kind != "working":
        return []
    root, fix = repo.path, "`baseline --rule version.file` lays out the repo skill's template/release/"
    vf = root / "VERSION"
    text = vf.read_text(encoding="utf-8", errors="replace").strip() if vf.is_file() else None
    out = []
    if text is None:
        out.append(res("version.file", False, f"no VERSION file; {fix}", soft=True))
    else:
        out.append(res("version.file", bool(VERSION_TEXT.match(text)), f"VERSION {text}" if VERSION_TEXT.match(text)
                       else f"VERSION holds {text[:40]!r}, not a version like 1.4.2 or 1.4.2.dev0"))
    code, branch, _ = run(["git", "-C", str(root), "symbolic-ref", "--short", "-q", "HEAD"])
    if text is None or not VERSION_TEXT.match(text) or branch.strip() != std["branches"]["working"]["integration"]:
        out.append(Result("version.dev_version", SKIP, "checked only with develop checked out and a VERSION file"))
    else:
        dev = ".dev" in text
        preset = preset_release(root, text, "set VERSION to {v}") if dev else ""
        out.append(res("version.dev_version", dev and not preset, preset or (f"{text}, a dev version" if dev else
                       f"develop carries {text}, a final version; run `version.py next` after each release"),
                       soft=bool(preset)))
    flows = [f for f in sorted((root / ".github" / "workflows").glob("*.y*ml")) if f.is_file()]
    released = [f for f in flows if re.search(std["release"]["marker"], f.read_text(encoding="utf-8", errors="replace"))]
    blind = [f.name for f in released if re.search(r"^\s*paths-ignore\s*:", f.read_text(encoding="utf-8", errors="replace"), re.M)]
    out.append(res("version.release_job", bool(released) and not blind,
                   f"no workflow tags a release; {fix}" if not released else
                   "release workflow behind paths-ignore: " + ", ".join(blind) if blind else
                   "a release workflow, with no paths-ignore", soft=True))
    return out


# ---------------------------------------------------------------- uv tool rules

def toml_table(text: str, name: str) -> str | None:
    """The body of one top-level TOML table (`[name]`), up to the next table header; None when absent.
    A regex reader: enough for the keys these rules read, and the same on Python 3.9 and 3.11+."""
    m = re.search(rf"^\[{re.escape(name)}\]\s*$(.*?)(?=^\[|\Z)", text, re.M | re.S)
    return m.group(1) if m else None


def toml_value(table: str | None, key: str) -> str | None:
    m = re.search(rf'^{re.escape(key)}\s*=\s*["\']([^"\']*)["\']', table or "", re.M)
    return m.group(1) if m else None


def check_uv(repo: Repo, std: dict) -> list[Result]:
    """A uv tool (a root pyproject.toml with [project.scripts], and uv.lock or a [tool.uv] table)
    keeps the repo half of the uv tools standard: the lock and its run-time pins committed and in
    step, one version source, one uv version, a dev version on develop, CI that checks the pins and
    tags every release. Any other repo gets no uv rule."""
    root, want = repo.path, std["uv"]
    py = root / "pyproject.toml"
    if not py.is_file():
        return []
    text = py.read_text(encoding="utf-8", errors="replace")
    tool_uv = toml_table(text, "tool.uv")
    code, listed, _ = run(["git", "-C", str(root), "ls-files"])
    if code != 0:
        return [Result("uv.lock", UNCHECKED, "git could not list the tracked files")]
    tracked = set(listed.splitlines())
    # A lock on disk counts even when uncommitted: that is the drift `uv.lock` exists to catch.
    if toml_table(text, "project.scripts") is None or not ((root / "uv.lock").is_file() or tool_uv is not None):
        return []
    out = [res("uv.lock", "uv.lock" in tracked, "committed" if "uv.lock" in tracked else
               "uv.lock is not committed; commit it")]
    pins = want["constraints_file"]
    if pins not in tracked:
        out.append(res("uv.constraints", False, f"{pins} is not committed; write it with `{want['export']}`"))
    elif not shutil.which("uv"):
        out.append(Result("uv.constraints", UNCHECKED, f"{pins} committed; uv is not installed, so its match "
                                                        "with uv.lock was not checked"))
    else:
        argv = want["export"].split()
        argv = argv[:argv.index("-o")] if "-o" in argv else argv          # to stdout, never over the file
        code, exported, err = run(argv + ["--frozen", "--offline"], cwd=root)   # the lock as it is: no relock, no network
        if code != 0:
            out.append(Result("uv.constraints", UNCHECKED, f"`uv export` failed: {err.strip()[:160]}"))
        else:
            same = exported.strip() == (root / pins).read_text(encoding="utf-8", errors="replace").strip()
            out.append(res("uv.constraints", same, "matches uv.lock" if same else
                           f"{pins} differs from the export of uv.lock; rerun `{want['export']}`"))
    hard = []
    for rel in sorted(tracked):
        if rel.endswith(".py") and not any(seg in std["dependabot"]["skip_path_segments"] for seg in rel.split("/")):
            body = (root / rel).read_text(encoding="utf-8", errors="replace") if (root / rel).is_file() else ""
            if re.search(r'^__version__\s*=\s*["\']', body, re.M):
                hard.append(rel)
    out.append(res("uv.version_source", not hard, "the version lives only in pyproject.toml" if not hard else
                   "a hardcoded __version__ in " + ", ".join(hard[:3]) + "; read it with importlib.metadata"))
    required = toml_value(tool_uv, "required-version")
    out.append(res("uv.required_version", bool(required), f"[tool.uv] required-version = {required}" if required
                   else "pyproject.toml has no [tool.uv] required-version naming the repo's uv version"))
    flows = {rel: (root / rel).read_text(encoding="utf-8", errors="replace") for rel in sorted(tracked)
             if rel.startswith(".github/workflows/") and rel.endswith((".yml", ".yaml")) and (root / rel).is_file()}
    unpinned = [rel for rel, body in flows.items()
                for step in re.split(r"\n\s*-\s", body) if "astral-sh/setup-uv" in step
                and not re.search(r"^\s*version\s*:", step, re.M)]
    out.append(res("uv.ci_pin", bool(flows) and not unpinned,
                   "no workflow, so CI pins no uv version" if not flows else
                   "every setup-uv step sets version:" if not unpinned else
                   "setup-uv without version: in " + ", ".join(sorted(set(unpinned))), soft=True))
    checks = [rel for rel, body in flows.items() if "uv export" in body and pins in body]
    out.append(res("uv.ci_constraints", bool(checks), "CI compares constraints.txt with uv.lock in "
                   + ", ".join(checks) if checks else "no workflow runs `uv export` against constraints.txt",
                   soft=True))
    released = [rel for rel, body in flows.items() if re.search(std["release"]["marker"], body)]
    blind = [rel for rel in released if re.search(r"^\s*paths-ignore\s*:", flows[rel], re.M)]   # a key, not a comment
    out.append(res("uv.release_job", bool(released) and not blind,
                   "no workflow tags or publishes a release" if not released else
                   "release workflow behind paths-ignore: " + ", ".join(blind) if blind else
                   "a release workflow, with no paths-ignore", soft=True))
    code, branch, _ = run(["git", "-C", str(root), "symbolic-ref", "--short", "-q", "HEAD"])
    version = toml_value(toml_table(text, "project"), "version") or ""
    if branch.strip() == std["branches"]["working"]["integration"]:
        # A final version on develop is a release in progress until its tag exists; after the tag,
        # develop should have moved on to the next .dev release.
        _, tagged, _ = run(["git", "-C", str(root), "tag", "-l", f"v{version}"]) if version else (0, "", "")
        drift = bool(version) and ".dev" not in version and bool(tagged.strip())
        preset = preset_release(root, version, "set it with `uv version {v}`") if ".dev" in version else ""
        out.append(res("uv.dev_version", bool(version) and not drift and not preset,
                       preset or f"{version} on develop" if ".dev" in version else
                       "pyproject.toml has no [project] version" if not version else
                       f"develop still carries {version}, released as v{version}; move it to the next "
                       ".dev with `uv version --bump patch --bump dev` (the release PR sets the real "
                       "number)" if drift else
                       f"{version} on develop: a release in progress (no v{version} tag yet)", soft=bool(preset)))
    readme = root / "README.md"
    body = readme.read_text(encoding="utf-8", errors="replace") if readme.is_file() else ""
    lanes = "uv tool install" in body and pins in body and not re.search(r"uv tool install\s+(-e|--editable)\b", body)
    out.append(res("uv.readme_lanes", lanes, "README installs from a tag with -c constraints.txt" if lanes else
                   "README lacks the install lanes of lib/standards/readme-rules.md R5 (uv tool install with "
                   "-c constraints.txt, never -e)", soft=True))
    return out


# ---------------------------------------------------------------- GitHub rules

def protection(repo: Repo, branch: str) -> dict:
    """What protects a branch, from classic protection and rulesets together."""
    st, classic = repo.gh(f"repos/{repo.slug}/branches/{branch}/protection")
    st2, rules = repo.gh(f"repos/{repo.slug}/rules/branches/{branch}")
    if st not in (200, 404) or st2 not in (200, 404):
        return {"unknown": True}
    if (st == 200 and not isinstance(classic, dict)) or (st2 == 200 and (
            not isinstance(rules, list) or any(not isinstance(r, dict) for r in rules))):
        return {"unknown": True}
    rules = rules if st2 == 200 else []
    types = {r.get("type") for r in rules}
    c = classic if isinstance(classic, dict) and st == 200 else {}
    # Both protection APIs can contribute to the effective set of required checks.
    checks = c.get("required_status_checks") or {}
    if not isinstance(checks, dict):
        return {"unknown": True}
    contexts = checks.get("contexts") or []
    if not isinstance(contexts, list):
        return {"unknown": True}
    required = {name for name in contexts if isinstance(name, str) and name.strip()}
    groups = [checks.get("checks", [])]
    for rule in rules:
        if rule.get("type") == "required_status_checks":
            params = rule.get("parameters")
            if not isinstance(params, dict):
                return {"unknown": True}
            groups.append(params.get("required_status_checks"))
    for group in groups:
        if not isinstance(group, list):
            return {"unknown": True}
        for check in group:
            name = check.get("context") if isinstance(check, dict) else None
            if isinstance(name, str) and name.strip():
                required.add(name)
    # a ruleset binds admins only when it is enforced and nobody may bypass it
    ruleset_admins = False
    for rid in {r.get("ruleset_id") for r in rules if r.get("type") == "pull_request" and r.get("ruleset_id")}:
        st3, rs = repo.gh(f"repos/{repo.slug}/rulesets/{rid}")
        if st3 == 200 and isinstance(rs, dict) and rs.get("enforcement") == "active" and not rs.get("bypass_actors"):
            ruleset_admins = True
    return {
        "checks": required,
        "exists": bool(c) or bool(types),
        "pr": c.get("required_pull_request_reviews") is not None or "pull_request" in types,
        "admins": (c.get("enforce_admins") or {}).get("enabled", False) or ruleset_admins,
        "no_force": (bool(c) and not (c.get("allow_force_pushes") or {}).get("enabled", True)) or "non_fast_forward" in types,
        "no_delete": (bool(c) and not (c.get("allow_deletions") or {}).get("enabled", True)) or "deletion" in types,
        "code_scanning": "code_scanning" in types or any(
            "codeql" in str(x).lower() for x in ((c.get("required_status_checks") or {}).get("contexts") or [])),
    }


def check_github(repo: Repo, std: dict) -> list[Result]:
    ids = ["github.default_branch", "github.protect_main", "github.merge_settings", "github.dependabot_alerts",
           "github.security_updates", "github.secret_scanning", "github.codeql"]
    if repo.kind == "working":
        ids[2:2] = ["github.required_ci", "github.protect_develop"]
    if not repo.gh_ok:
        return [Result(i, UNCHECKED, repo.gh_note) for i in ids]
    b, sec, slug = std["branches"][repo.kind], std["security"][repo.kind], repo.slug
    _, meta = repo.gh(f"repos/{slug}")
    out = []
    default = meta.get("default_branch")
    out.append(res("github.default_branch", default == b["default"], f"{default} (standard: {b['default']})"))
    main = protection(repo, b["stable"])
    if main.get("unknown"):
        out.append(Result("github.protect_main", UNCHECKED, "protection could not be read"))
    else:
        gaps = [k for k, want in (("pr", True), ("no_force", True), ("no_delete", True)) if main.get(k) != want]
        if repo.kind == "working" and not main.get("admins"):
            gaps.append("admins")
        out.append(res("github.protect_main", not gaps, "missing: " + ", ".join(gaps) if gaps else
                       "PR required, no force-push, no deletion"))
    if repo.kind == "working":
        if main.get("unknown"):
            out.append(Result("github.required_ci", UNCHECKED, "cannot read required checks on main"))
        else:
            checks = main["checks"]
            version = std["release"]["version_check"] if (repo.path / "VERSION").is_file() else None
            ok = version in checks if version else bool(checks)
            out.append(res("github.required_ci", ok,
                           "required on main: " + ", ".join(sorted(checks)) if ok else
                           f"require the {version or 'project CI'} check on main in branch protection or a ruleset"))
        dev = protection(repo, b["integration"])
        if dev.get("unknown"):
            out.append(Result("github.protect_develop", UNCHECKED, "protection could not be read"))
        else:
            gaps = [k for k in ("no_force", "no_delete") if not dev.get(k)]
            out.append(res("github.protect_develop", not gaps,
                           "missing: " + ", ".join(gaps) if gaps else "no force-push, no deletion"))
    if repo.kind == "working":
        ok = meta.get("allow_merge_commit") and not meta.get("delete_branch_on_merge")
        out.append(res("github.merge_settings", bool(ok), f"merge commits {'on' if meta.get('allow_merge_commit') else 'OFF'}, "
                       f"delete branch on merge {'ON' if meta.get('delete_branch_on_merge') else 'off'}"))
    else:
        # rebase keeps the locally made publish commit's author; squash and merge commits
        # are authored by GitHub under the account's profile name
        ok = all(bool(meta.get(k)) == bool(b.get(k, False))
                 for k in ("allow_rebase_merge", "allow_squash_merge", "allow_merge_commit"))
        out.append(res("github.merge_settings", bool(ok),
                       f"rebase merges {'on' if meta.get('allow_rebase_merge') else 'OFF'}, squash "
                       f"{'ON' if meta.get('allow_squash_merge') else 'off'}, merge commits "
                       f"{'ON' if meta.get('allow_merge_commit') else 'off'}"))
    st, _ = repo.gh(f"repos/{slug}/vulnerability-alerts")
    if st in (200, 204, 404):                      # 404 is GitHub's "off"; anything else is unread
        out.append(res("github.dependabot_alerts", st != 404, "on" if st != 404 else "off"))
    else:
        out.append(Result("github.dependabot_alerts", UNCHECKED, f"could not be read (HTTP {st or 'none'})"))
    st, body = repo.gh(f"repos/{slug}/automated-security-fixes")
    want = sec["dependabot_security_updates"]
    if st == 200 and isinstance(body, dict) and "enabled" in body:
        on = bool(body["enabled"])
        out.append(res("github.security_updates", on == want,
                       f"{'on' if on else 'off'} (standard: {'on' if want else 'off'})"))
    else:
        out.append(Result("github.security_updates", UNCHECKED, f"could not be read (HTTP {st or 'none'})"))
    if repo.public:
        saa = meta.get("security_and_analysis") or {}
        on = all((saa.get(k) or {}).get("status") == "enabled"
                 for k in ("secret_scanning", "secret_scanning_push_protection"))
        out.append(res("github.secret_scanning", on, "scanning and push protection on" if on else "off or partial"))
        st, ds = repo.gh(f"repos/{slug}/code-scanning/default-setup")
        configured = isinstance(ds, dict) and ds.get("state") == "configured"
        gate = main.get("code_scanning", False)
        out.append(res("github.codeql", configured and gate,
                       f"CodeQL {'configured' if configured else 'not configured'}, "
                       f"{'gates' if gate else 'does NOT gate'} merges to {b['stable']}"))
    else:
        out.append(Result("github.secret_scanning", SKIP, "private repo"))
        out.append(Result("github.codeql", SKIP, "private repo: not part of the standard"))
    if repo.kind == "working":
        out.append(check_release_tags(repo, std))
        out.append(check_tag_creation(repo, std))
    return out


def actions_bypass(repo: Repo) -> dict | None:
    """The bypass actor for the GitHub Actions app, with its id read from the GitHub the repo is on
    (never written in: an Enterprise Server's app can differ). None when it cannot be read."""
    st, app = repo.gh("apps/github-actions")
    if st != 200 or not isinstance(app, dict) or not isinstance(app.get("id"), int):
        return None
    return {"actor_id": app["id"], "actor_type": "Integration", "bypass_mode": "always"}


def tag_creation_ruleset(std: dict, actor: dict) -> dict:
    """The release-tag-creation ruleset: only the Actions app creates v* tags. Its own ruleset,
    because a bypass covers every rule in a ruleset and release-tags keeps none."""
    tags = std["github_release_tags"]
    return {"name": "release-tag-creation", "target": "tag", "enforcement": "active",
            "bypass_actors": [actor], "conditions": tags["conditions"], "rules": [{"type": "creation"}]}


def check_tag_creation(repo: Repo, std: dict) -> Result:
    """Only GitHub Actions creates `v*` tags: an active tag ruleset on refs/tags/v* with a creation
    rule whose bypass list is exactly the Actions app."""
    rule = "github.release_tag_creation"
    code, tags, _ = run(["git", "-C", str(repo.path), "tag", "-l", "v*"])
    if code != 0:
        return Result(rule, UNCHECKED, "git could not list the tags")
    if not tags.strip():
        return Result(rule, SKIP, "no v* release tags")
    st, meta = repo.gh(f"repos/{repo.slug}")
    if st == 200 and isinstance(meta, dict) and (meta.get("owner") or {}).get("type") == "User":
        return Result(rule, SKIP, "a personal account owns the repo, and GitHub accepts the Actions app as a "
                                  "ruleset bypass only in an organization; tags stay creatable by accounts with "
                                  "push access, and github.release_tags keeps them from moving")
    actor = actions_bypass(repo)
    if actor is None:
        return Result(rule, UNCHECKED, "the GitHub Actions app's id could not be read (gh api apps/github-actions)")
    st, summaries = repo.gh(f"repos/{repo.slug}/rulesets")
    if st != 200 or not isinstance(summaries, list):
        return Result(rule, UNCHECKED, f"rulesets could not be read (HTTP {st or 'none'})")
    for s in summaries:
        if s.get("target") != "tag" or s.get("enforcement") != "active":
            continue
        st, full = repo.gh(f"repos/{repo.slug}/rulesets/{s.get('id')}")
        if st != 200 or not isinstance(full, dict):
            return Result(rule, UNCHECKED, f"ruleset {s.get('name')!r} could not be read (HTTP {st or 'none'})")
        include = ((full.get("conditions") or {}).get("ref_name") or {}).get("include") or []
        types = {r.get("type") for r in full.get("rules") or []}
        if not (set(include) & {"refs/tags/v*", "~ALL"}) or "creation" not in types:
            continue
        who = [(b.get("actor_type"), b.get("actor_id")) for b in full.get("bypass_actors") or []]
        if who == [("Integration", actor["actor_id"])]:
            return res(rule, True, f"ruleset {full.get('name')!r}: only GitHub Actions creates v* tags")
        return res(rule, False, f"ruleset {full.get('name')!r} restricts v* tag creation, but its bypass list is "
                                f"{who or 'empty'}, not only GitHub Actions; with none, the release job cannot tag")
    return res(rule, False, "anyone with write access can create a v* tag; `baseline --rule "
                            "github.release_tag_creation` adds a ruleset that lets only GitHub Actions create one")


def check_release_tags(repo: Repo, std: dict) -> Result:
    """A repo that releases by `v*` tags keeps them immutable: installs trust the tag, so a moved or
    deleted tag would hand every install other code. An active tag ruleset on refs/tags/v* blocks
    deletion, update and force-update, with no bypass; creation stays open for the release job."""
    rule, want = "github.release_tags", std["github_release_tags"]
    code, tags, _ = run(["git", "-C", str(repo.path), "tag", "-l", "v*"])
    if code != 0:
        return Result(rule, UNCHECKED, "git could not list the tags")
    if not tags.strip():
        return Result(rule, SKIP, "no v* release tags")
    st, summaries = repo.gh(f"repos/{repo.slug}/rulesets")
    if st != 200 or not isinstance(summaries, list):
        return Result(rule, UNCHECKED, f"rulesets could not be read (HTTP {st or 'none'})")
    needed = {r["type"] for r in want["rules"]}
    for s in summaries:
        if s.get("target") != "tag" or s.get("enforcement") != "active":
            continue
        st, full = repo.gh(f"repos/{repo.slug}/rulesets/{s.get('id')}")
        if st != 200 or not isinstance(full, dict):
            return Result(rule, UNCHECKED, f"ruleset {s.get('name')!r} could not be read (HTTP {st or 'none'})")
        include = ((full.get("conditions") or {}).get("ref_name") or {}).get("include") or []
        types = {r.get("type") for r in full.get("rules") or []}
        if (set(include) & {"refs/tags/v*", "~ALL"}) and needed <= types and not full.get("bypass_actors"):
            return res(rule, True, f"ruleset {full.get('name')!r} blocks deleting or moving v* tags")
    return res(rule, False, "no active tag ruleset on refs/tags/v* blocking deletion, update and force-update "
                            "with no bypass; `baseline --rule github.release_tags` adds it")


# ---------------------------------------------------------------- content

SANITIZE = SKILL.parent / "sanitize" / "scripts" / "sanitize.py"


def check_content(repo: Repo, std: dict) -> list[Result]:
    """What the repo holds, as opposed to how it is set up. Malware is /scan's, run on its own."""
    out = []
    # open Dependabot alerts: GitHub reads the lockfiles, so transitive dependencies count
    if not repo.gh_ok:
        out.append(Result("content.dependabot_open", UNCHECKED, repo.gh_note))
    else:
        st, body = repo.gh(f"repos/{repo.slug}/dependabot/alerts?state=open&per_page=100")
        if st == 200 and isinstance(body, list):
            sev = {}
            for a in body:
                s = ((a.get("security_advisory") or {}).get("severity") or "unknown")
                sev[s] = sev.get(s, 0) + 1
            out.append(res("content.dependabot_open", not body,
                           "none open" if not body else ", ".join(f"{n} {s}" for s, n in sorted(sev.items()))))
        else:
            out.append(Result("content.dependabot_open", UNCHECKED, f"alerts could not be read (HTTP {st or 'none'})"))
    # the station's offline OSV check, through local-security's dependency lane
    if not shutil.which("local-security"):
        out.append(Result("content.osv_offline", UNCHECKED, "local-security is not installed"))
    else:
        code, text, err = run(["local-security", "scan", "deps", str(repo.path)])
        # Its exit codes: 0 judged and clean, 1 judged with findings. Every other code means the repo
        # was not judged (2 not covered or nothing to read, 4 stale or failed databases, 5 timed out,
        # 6 interrupted), with the reason on stderr; none of those is a finding.
        if code == 0:
            # The scanner's own summary says how many packages and files it judged; a manifest with no
            # lockfile is not among them, so the count is shown instead of a bare "clean".
            said = next((ln.strip() for ln in reversed(text.splitlines()) if ln.strip()), "")
            said = "".join(ch if ch.isprintable() else " " for ch in said)[:200]
            out.append(res("content.osv_offline", True,
                           said or "no known vulnerable dependency (local-security gave no summary of what it judged)"))
        elif code == 1:
            out.append(res("content.osv_offline", False,
                           f"findings: run `local-security scan deps {repo.path}` to read them"))
        elif code == 127:                                            # did not start, or timed out here
            out.append(Result("content.osv_offline", UNCHECKED, "local-security did not run or timed out"))
        else:
            why = next((ln.strip() for ln in err.splitlines() if ln.strip()), "no reason given")
            why = "".join(ch if ch.isprintable() else " " for ch in why)[:200]
            hint = "; if the repo is outside the dependency lane, add its folder to [deps] roots" if code == 2 else ""
            out.append(Result("content.osv_offline", UNCHECKED,
                              f"local-security did not judge this repo (exit {code}): {why}{hint}"))
    # identifiers and secrets in the tracked files, by the station's own detector (review tier)
    if not SANITIZE.is_file():
        out.append(Result("content.sanitize", UNCHECKED, "the sanitize skill is not beside this one"))
    else:
        code, files, _ = run(["git", "-C", str(repo.path), "ls-files", "-z"])
        # the commit gate's own skip list: lockfiles and minified bundles hold nobody's words
        skip = ("*.lock", "package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml", "*.pbxproj",
                "*.min.js", "*.min.css")
        paths = [str(repo.path / f) for f in files.split("\0")
                 if f and not any(Path(f).match(p) for p in skip)]
        counts: dict[str, int] = {}
        failed = code != 0
        for i in range(0, len(paths), 400):
            c, text, _ = run([sys.executable, str(SANITIZE), "gate", "--json", "--files", *paths[i:i + 400]])
            try:
                found = json.loads(text) if c in (0, 3) else None
            except ValueError:
                found = None
            if not isinstance(found, list) or (c == 3 and not found):   # a block it cannot name is unread
                failed = True
                break
            for f in found:
                key = f"{f.get('cls')} {f.get('tier')}"
                counts[key] = counts.get(key, 0) + 1
        if failed:
            out.append(Result("content.sanitize", UNCHECKED, "the sanitize gate could not run"))
        else:
            # a finding needs judgment (test fixtures hold secret shapes on purpose), so it warns
            out.append(res("content.sanitize", not counts,
                           "nothing found" if not counts else ", ".join(f"{n} {k}" for k, n in sorted(counts.items()))
                           + f"; read them: python3 {SANITIZE} gate --files <paths>", soft=True))
    return out


# ---------------------------------------------------------------- apply

def confirm(question: str, yes: bool) -> bool:
    if yes:
        return True
    if not sys.stdin.isatty():
        raise UsageError("no terminal to confirm on; pass --yes to apply")
    sys.stderr.write(f"{question} [y/N] ")
    sys.stderr.flush()
    return input().strip().lower() in ("y", "yes")


def gh_write(method: str, endpoint: str, body: dict | None) -> tuple[bool, str]:
    argv = ["gh", "api", "-X", method, endpoint]
    if body is not None:
        argv += ["--input", "-"]
    code, out, err = run(argv, inp=json.dumps(body) if body is not None else None)
    return code == 0, (err or out).strip()[:300]


def inside(root: Path, rel: str) -> Path:
    """root/rel, refused when any part of it that exists is a link or it resolves outside root:
    a cloned repo can ship a link that would carry a write anywhere."""
    p = root / rel
    probe = root
    for part in Path(rel).parts:
        probe = probe / part
        if probe.is_symlink():
            raise UsageError(f"{rel}: {probe.relative_to(root)} is a link; refusing to write through it")
    if root.resolve() not in (p.parent.resolve(), *p.parent.resolve().parents):
        raise UsageError(f"{rel} resolves outside the repo; refusing to write")
    return p


def write_new(root: Path, rel: str, text: str) -> tuple[bool, str]:
    """Create root/rel with text. Never writes over or through anything that exists."""
    p = inside(root, rel)
    if p.exists() or p.is_symlink():
        return False, f"{rel} exists; left as is"
    p.parent.mkdir(parents=True, exist_ok=True)
    inside(root, rel)                                    # the folders made just now hold no link either
    try:
        with open(p, "x", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
    except FileExistsError:
        return False, f"{rel} appeared meanwhile; left as is"
    return True, f"wrote {rel}"


def write_each(root: Path, rels: list[str]) -> tuple[bool, str]:
    done = [write_new(root, r, (TEMPLATE / r).read_text(encoding="utf-8")) for r in rels]
    wrote = [r for r, (ok, _) in zip(rels, done) if ok]
    kept = [r for r, (ok, _) in zip(rels, done) if not ok]
    return bool(wrote) or not rels, ("wrote " + ", ".join(wrote) if wrote else "wrote nothing") + \
        (f"; left as is: {', '.join(kept)}" if kept else "")


def protection_body(repo: Repo, branch: str, require_pr: bool, std_branch: dict) -> dict:
    """A full classic-protection body that keeps what is already set (required checks, review
    settings, other switches) and adds the standard's parts. Refuses what it cannot carry over."""
    st, cur = repo.gh(f"repos/{repo.slug}/branches/{branch}/protection")
    if st not in (200, 404):
        raise UsageError(f"the current protection of {branch} could not be read (HTTP {st or 'none'}); nothing changed")
    cur = cur if st == 200 and isinstance(cur, dict) else {}
    if cur.get("restrictions"):
        raise UsageError(f"{branch} limits who can push; set its protection by hand so that list is kept")
    checks = cur.get("required_status_checks")
    reviews = cur.get("required_pull_request_reviews")
    if require_pr:
        reviews = {"required_approving_review_count": max(std_branch.get("required_approvals", 0),
                                                          (reviews or {}).get("required_approving_review_count", 0)),
                   "dismiss_stale_reviews": bool((reviews or {}).get("dismiss_stale_reviews")),
                   "require_code_owner_reviews": bool((reviews or {}).get("require_code_owner_reviews"))}
    elif reviews:
        reviews = {k: reviews.get(k) for k in ("required_approving_review_count", "dismiss_stale_reviews",
                                               "require_code_owner_reviews") if k in reviews}
    # Keep app-bound checks bound. Sending only legacy contexts loses the required provider.
    required = None
    if checks:
        required = {"strict": bool(checks.get("strict"))}
        if checks.get("checks"):
            named = checks["checks"]
            if (not isinstance(named, list) or any(not isinstance(c, dict) or not c.get("context") for c in named)
                    or set(checks.get("contexts") or []) - {c["context"] for c in named}):
                raise UsageError(f"{branch} has inconsistent required checks; preserve them by setting protection by hand")
            required["checks"] = named
        else:
            required["contexts"] = checks.get("contexts") or []
    body = {"required_status_checks": required,
            "enforce_admins": std_branch.get("enforce_admins", True) or bool((cur.get("enforce_admins") or {}).get("enabled")),
            "required_pull_request_reviews": reviews, "restrictions": None,
            "allow_force_pushes": False, "allow_deletions": False}
    for key in ("required_linear_history", "required_conversation_resolution", "block_creations", "lock_branch",
                "allow_fork_syncing"):
        if isinstance(cur.get(key), dict):
            body[key] = bool(cur[key].get("enabled"))
    return body


def branch_to_make(repo: Repo, branch: str, source: str) -> tuple[str, object]:
    """When `branch` is missing on GitHub: the words for making it from `source`'s head, and the
    write that does it. A repo that has only `main` gets `develop` before it is protected or made
    the default, since both refuse a branch that doesn't exist."""
    st, _ = repo.gh(f"repos/{repo.slug}/branches/{branch}")
    if st == 200:
        return "", None
    if st != 404:
        raise UsageError(f"whether {branch} exists could not be read (HTTP {st or 'none'}); nothing changed")
    st, src = repo.gh(f"repos/{repo.slug}/branches/{source}")
    sha = ((src or {}).get("commit") or {}).get("sha") if st == 200 else None
    if not sha:
        raise UsageError(f"{branch} is missing and {source}'s head could not be read (HTTP {st or 'none'}); "
                         "nothing changed")
    def make() -> tuple[bool, str]:
        ok, msg = gh_write("POST", f"repos/{repo.slug}/git/refs", {"ref": f"refs/heads/{branch}", "sha": sha})
        if ok:  # the next plan in this run reads the branch again rather than the cached 404
            repo.cache.pop(f"repos/{repo.slug}/branches/{branch}", None)
        return ok, (f"created {branch}" if ok else f"creating {branch}: {msg}")
    return f"create {branch} from {source}, then ", make


def chain(first, then) -> tuple[bool, str]:
    """Run `first` when there is one, and `then` only if it succeeded; the result names both."""
    if first is None:
        return then()
    ok, msg = first()
    if not ok:
        return False, msg
    ok, rest = then()
    return ok, f"{msg}; then {rest}"


def plan_fix(rule: str, repo: Repo, std: dict) -> tuple[str, callable] | None:
    """(what will change, how) for one rule, or None when there is no fix for it here."""
    root, slug = repo.path, repo.slug
    b = std["branches"][repo.kind]

    if rule == "dependabot.config":
        if not manifests(root, std):
            # An empty `updates:` list is a config GitHub rejects; say why instead of writing one.
            return "nothing yet", lambda: (False, "no tracked dependency manifest or workflow to cover "
                                           "(manifests are read with git ls-files); `git add` them, then rerun")
        text = render_dependabot(root, std)
        return ".github/dependabot.yml, generated from the repo's manifests", \
            lambda: write_new(root, ".github/dependabot.yml", text)
    if rule in ("version.file", "version.release_job") and repo.kind == "working":
        files = {"VERSION": "0.1.0.dev0\n",
                 ".github/scripts/version.py": (TEMPLATE / "release" / "version.py").read_text(encoding="utf-8"),
                 ".github/workflows/release.yml": (TEMPLATE / "release" / "release.yml").read_text(encoding="utf-8")}

        def lay_out():
            done = [write_new(root, rel, text) for rel, text in files.items()]
            return all(ok or "exists" in msg for ok, msg in done), "; ".join(m for _, m in done)
        return ("write VERSION (0.1.0.dev0), .github/scripts/version.py and .github/workflows/release.yml where "
                "missing; CHANGELOG.md needs a `## Unreleased` section, as the template's has"), lay_out
    if rule == "layout.root_files":
        missing = [f for f in std["layout"]["root_files"] if not (root / f).is_file()]
        return "create " + (", ".join(missing) or "nothing") + " from the template", lambda: write_each(root, missing)
    if rule == "layout.folder_claude_md":
        gaps = folder_pointers(root, std["layout"])
        missing, wordy = gaps if gaps else ([], [])

        def go():
            if gaps is None:
                return False, "git could not list the tracked files, so no folder was checked"
            done = [write_new(root, f"{d}/CLAUDE.md", std["layout"]["claude_md_pointer"] + "\n") for d in missing]
            notes = [m for _, m in done] + [f"{d}/CLAUDE.md holds more than the pointer (or links elsewhere); "
                                            f"move its rules into {d}/AGENTS.md by hand" for d in wordy]
            return bool(done) and all(ok for ok, _ in done) and not wordy, "; ".join(notes) or "nothing to write"
        return "write a one-line CLAUDE.md (`@AGENTS.md`) beside each folder AGENTS.md that lacks one", go
    if rule == "layout.folders" and repo.kind == "working":
        return "create docs/SPEC.md, tasks/plan.md and tasks/handoff.md where missing", \
            lambda: write_each(root, ["tasks/plan.md", "tasks/handoff.md", "docs/SPEC.md"])
    if rule == "gitignore.baseline":
        def go():
            gi = inside(root, ".gitignore")
            have = gi.read_text(encoding="utf-8").splitlines() if gi.exists() else []
            tpl = (TEMPLATE / ("gitignore-public" if repo.public else "gitignore-private")).read_text(encoding="utf-8")
            add = [ln for ln in tpl.splitlines() if ln.strip() and not ln.startswith("#") and ln not in have]
            if not add:
                return False, ("every template pattern is already in .gitignore, so something later in it "
                               "(a `!` negation) undoes one; fix that line by hand")
            with open(gi, "a", encoding="utf-8", newline="\n") as fh:
                fh.write(("\n" if have and have[-1].strip() else "") + "# repo standard\n" + "\n".join(add) + "\n")
            return True, "added to .gitignore: " + ", ".join(add)
        return "append the template's missing patterns to .gitignore", go
    if not repo.gh_ok:
        return None
    if rule == "github.default_branch":
        say, make = branch_to_make(repo, b["default"], b["stable"])
        return say + f"set the default branch to {b['default']}", \
            lambda: chain(make, lambda: gh_write("PATCH", f"repos/{slug}", {"default_branch": b["default"]}))
    if rule in ("github.protect_main", "github.protect_develop"):
        main = rule == "github.protect_main"
        branch = b["stable"] if main else b["integration"]
        say, make = ("", None) if main else branch_to_make(repo, branch, b["stable"])
        body = protection_body(repo, branch, main, b)
        checks = body["required_status_checks"]
        names = [] if not checks else checks.get("contexts") or [c["context"] for c in checks.get("checks", [])]
        kept = [k for k, v in (("required checks " + ", ".join(names), checks),
                               ("its review settings", not main and body["required_pull_request_reviews"])) if v]
        return (say + f"protect {branch}: {'PR required, ' if main else ''}no force-push, no deletion, admins included"
                + (f"; keeps {', '.join(kept)}" if kept else "")), \
            lambda: chain(make, lambda: gh_write("PUT", f"repos/{slug}/branches/{branch}/protection", body))
    if rule == "github.merge_settings":
        body = ({"allow_merge_commit": True, "delete_branch_on_merge": False} if repo.kind == "working"
                else {k: bool(b.get(k, False)) for k in ("allow_rebase_merge", "allow_squash_merge",
                                                          "allow_merge_commit")})
        return f"set {body}", lambda: gh_write("PATCH", f"repos/{slug}", body)
    if rule == "github.dependabot_alerts":
        return "turn on Dependabot alerts", lambda: gh_write("PUT", f"repos/{slug}/vulnerability-alerts", None)
    if rule == "github.security_updates":
        on = std["security"][repo.kind]["dependabot_security_updates"]
        return f"turn Dependabot security updates {'on' if on else 'off'}", \
            lambda: gh_write("PUT" if on else "DELETE", f"repos/{slug}/automated-security-fixes", None)
    if rule == "github.secret_scanning" and repo.public:
        body = {"security_and_analysis": {"secret_scanning": {"status": "enabled"},
                                          "secret_scanning_push_protection": {"status": "enabled"}}}
        return "turn on secret scanning and push protection", lambda: gh_write("PATCH", f"repos/{slug}", body)
    if rule == "github.release_tags":
        return ("add the release-tags ruleset: v* tags can be created, never deleted, updated or force-updated",
                lambda: gh_write("POST", f"repos/{slug}/rulesets", std["github_release_tags"]))
    if rule == "github.release_tag_creation":
        def create():
            actor = actions_bypass(repo)
            if actor is None:
                return False, "the GitHub Actions app's id could not be read (gh api apps/github-actions), so no " \
                              "ruleset was written"
            return gh_write("POST", f"repos/{slug}/rulesets", tag_creation_ruleset(std, actor))
        return "add the release-tag-creation ruleset: only GitHub Actions creates v* tags", create
    if rule == "github.codeql" and repo.public:
        return ("configure CodeQL default setup (the merge gate is a ruleset step: see references/standard.md)",
                lambda: gh_write("PATCH", f"repos/{slug}/code-scanning/default-setup",
                                 {"state": "configured", "query_suite": "default"}))
    return None


# ---------------------------------------------------------------- scaffold

def scaffold(dest: Path, public: bool, dry: bool) -> list[str]:
    done = []
    if not dry:
        dest.mkdir(parents=True, exist_ok=True)
    for src in sorted(TEMPLATE.rglob("*")):
        if src.is_dir() or src.name.startswith("gitignore-"):
            continue
        rel = src.relative_to(TEMPLATE).as_posix()
        if (dest / rel).exists() or (dest / rel).is_symlink():
            done.append(f"kept   {rel} (exists)")
        elif dry:
            done.append(f"create {rel}")
        else:
            ok, _ = write_new(dest, rel, src.read_text(encoding="utf-8"))
            done.append(f"{'create' if ok else 'kept  '} {rel}")
    gi = TEMPLATE / ("gitignore-public" if public else "gitignore-private")
    if (dest / ".gitignore").exists() or (dest / ".gitignore").is_symlink():
        done.append("kept   .gitignore (exists; `baseline --rule gitignore.baseline` adds what is missing)")
    elif dry:
        done.append("create .gitignore")
    else:
        ok, _ = write_new(dest, ".gitignore", gi.read_text(encoding="utf-8"))
        done.append(f"{'create' if ok else 'kept  '} .gitignore")
    return done


# ---------------------------------------------------------------- main

RULES = {
    "layout.root_files": "README.md, AGENTS.md, CLAUDE.md and CHANGELOG.md at the root",
    "layout.claude_md_pointer": "CLAUDE.md only points at AGENTS.md",
    "layout.folder_claude_md": "every folder AGENTS.md has a CLAUDE.md beside it that only imports it",
    "layout.folders": "docs/ and tasks/ in a working repo; no tasks/ in a publish copy",
    "layout.retired_names": "no docs/kb/ or root SPEC.md (warning)",
    "layout.readme_cli_section": "a repo with a command line has \"How to drive this repo's CLI\" in its README, "
                                 "after the quick start (warning)",
    "gitignore.baseline": "secrets, inboxes, graphs and caches ignored; tasks/ too when public",
    "uv.lock": "a uv tool commits uv.lock",
    "uv.constraints": "a uv tool commits constraints.txt, equal to the export of uv.lock",
    "uv.version_source": "a uv tool's version lives only in pyproject.toml (no hardcoded __version__)",
    "uv.required_version": "a uv tool names its uv version in [tool.uv] required-version",
    "uv.ci_pin": "every setup-uv step in CI sets version: (warning)",
    "uv.ci_constraints": "CI compares constraints.txt with the export of uv.lock (warning)",
    "uv.release_job": "CI tags every release, with no paths-ignore on the release workflow (warning)",
    "version.file": "a working repo that is not a uv tool keeps its version in a root VERSION file (warning)",
    "version.dev_version": "develop carries a dev version (X.Y.Z.devN) in VERSION",
    "version.release_job": "CI tags every merge to main as v<VERSION>, with no paths-ignore (warning)",
    "uv.dev_version": "on develop, a uv tool's version is a .dev release",
    "uv.readme_lanes": "the README installs from a tag with -c constraints.txt, never -e (warning)",
    "dependabot.config": "weekly updates with a 7-day cooldown for every ecosystem (working repos)",
    "github.default_branch": "develop for a working repo, main for a publish copy",
    "github.protect_main": "main takes changes only by PR; no force-push or deletion",
    "github.required_ci": "main requires CI (the version check for VERSION repos), configured by hand",
    "github.protect_develop": "develop refuses force-push and deletion (working repos)",
    "github.merge_settings": "merge commits on and branch deletion off (working); rebase only (publish copy)",
    "github.dependabot_alerts": "Dependabot alerts on",
    "github.security_updates": "Dependabot security updates on (working) or off (publish copy)",
    "github.secret_scanning": "secret scanning and push protection on (public repos)",
    "github.codeql": "CodeQL configured and gating merges to main (public repos)",
    "github.release_tags": "v* release tags can be created, never deleted or moved (a tag ruleset, no bypass)",
    "github.release_tag_creation": "only GitHub Actions can create a v* tag (a tag ruleset, Actions the one bypass)",
    "content.dependabot_open": "no open Dependabot alert (lockfiles, so transitive dependencies count)",
    "content.osv_offline": "no known vulnerable dependency in local-security's offline OSV check",
    "content.sanitize": "no identifier or secret shape in tracked files (warning: fixtures need judgment)",
}


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="repo", description=__doc__.split("\n\n")[0],
                                 epilog="examples:\n  repo.py audit . --json\n  repo.py baseline ~/dev/new-project --public"
                                        "\n  repo.py baseline . --rule dependabot.config --yes",
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"repo {VERSION}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("audit", help="report setup and contents against the standard; read-only")
    a.add_argument("path", nargs="?", default=".")
    a.add_argument("--setup-only", action="store_true", help="skip the content checks (sanitize, alerts, OSV)")
    a.add_argument("--json", action="store_true", help="one JSON object on stdout")
    b = sub.add_parser("baseline", help="lay out a new repo, or bring one to the standard item by item")
    b.add_argument("path", nargs="?", default=".")
    b.add_argument("--rule", choices=sorted(r for r in RULES if not r.startswith("content.")),
                   help="fix only this rule (required, with --yes, without a terminal)")
    b.add_argument("--public", action="store_true", help="a new repo will be public: tasks/ is gitignored")
    b.add_argument("--yes", action="store_true", help="apply --rule without asking")
    b.add_argument("--dry-run", action="store_true", help="say what would change; change nothing")
    for s in (a, b):
        s.add_argument("--kind", choices=("working", "publish-copy"), default="working")
        s.add_argument("--offline", action="store_true", help="skip everything that reads GitHub")
    r = sub.add_parser("rules", help="list every rule id")
    r.add_argument("--json", action="store_true")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return EXIT_USAGE if exc.code else EXIT_OK
    try:
        std = load_standard()
        if args.cmd == "rules":
            print(json.dumps(RULES, indent=2) if args.json else "\n".join(f"{k:<26} {v}" for k, v in RULES.items()))
            return EXIT_OK
        path = Path(args.path).expanduser().resolve()
        if args.cmd == "baseline" and not (path / ".git").exists():
            if args.rule or args.yes:
                raise UsageError(f"{path} is not a git repo yet: run `repo.py baseline {args.path}` to lay it out first")
            for line in scaffold(path, args.public, args.dry_run):
                print(line)
            print("next: `git init -b develop` there, create the GitHub repo, then run `repo.py baseline` on it "
                  "again for the GitHub settings; for a knowledge vault in kb/, run kb's scaffold")
            return EXIT_OK
        repo = open_repo(path, args.kind, args.offline)
        results = check_local(repo, std) + check_github(repo, std)
        if args.cmd == "audit":
            if not args.setup_only:
                results += check_content(repo, std)
            if args.json:
                print(json.dumps({"version": VERSION, "standard_updated": std["last_updated"], "repo": repo.slug,
                                  "kind": repo.kind, "public": repo.public, "github": repo.gh_note or "read",
                                  "results": [r.__dict__ for r in results]}, indent=2))
            else:
                print(f"{repo.slug or repo.path}  kind {repo.kind}  "
                      f"{'public' if repo.public else 'private' if repo.public is False else 'visibility unknown'}")
                for r in results:
                    print(f"  {r.status.upper():<9} {r.rule:<26} {r.detail}")
                print("malware is checked by /scan on its own: python3 <skills>/scan/scripts/scan.py <path>")
            if any(r.status == DRIFT for r in results):
                return EXIT_DRIFT
            return EXIT_UNCHECKED if any(r.status == UNCHECKED for r in results) else EXIT_OK
        # baseline on an existing repo: one rule, or each drift in turn on a terminal
        if args.rule is None and not args.dry_run and not sys.stdin.isatty():
            raise UsageError("without a terminal, name one --rule and pass --yes")
        if args.yes and args.rule is None:
            raise UsageError("--yes applies one named --rule, never every rule at once")
        todo = [x for x in results if (x.rule == args.rule if args.rule else x.status in (DRIFT, WARN))]
        if args.rule and not todo:
            why = "it is not a uv tool" if args.rule.startswith("uv.") else f"it is a {repo.kind} repo"
            print(f"{args.rule}: does not apply to this repo ({why})")
            return EXIT_OK
        if args.rule and todo[0].status in (PASS, SKIP):
            print(f"{args.rule}: already meets the standard ({todo[0].detail})")
            return EXIT_OK
        if args.rule and todo[0].status == UNCHECKED:      # never write what could not be read
            print(f"{args.rule}: not changed, because its current state could not be read ({todo[0].detail})")
            return EXIT_UNCHECKED
        if not todo:
            print("nothing to change: every rule passes")
            return EXIT_OK
        failed = False
        for item in todo:
            try:
                fix = plan_fix(item.rule, repo, std)
            except UsageError as exc:                    # a link, or protection that could not be read
                print(f"{item.rule}: not changed: {exc}")
                failed = True
                continue
            if fix is None:
                print(f"{item.rule}: set by hand ({item.detail}); see references/standard.md")
                continue
            what, do = fix
            if args.dry_run:
                print(f"would: {item.rule}: {what}")
                continue
            if not confirm(f"{item.rule} ({item.detail}): {what}?", args.yes):
                print(f"{item.rule}: left unchanged")
                continue
            try:
                ok, msg = do()
            except UsageError as exc:
                ok, msg = False, str(exc)
            failed = failed or not ok
            print(f"{item.rule}: " + ("done: " if ok else "failed: ") + msg)
        return EXIT_DRIFT if failed else EXIT_OK
    except UsageError as exc:
        print(f"repo: {exc}", file=sys.stderr)
        return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
