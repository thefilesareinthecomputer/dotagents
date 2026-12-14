#!/usr/bin/env python3
"""answer_eval: answer-task batteries for measuring whether a tool skill helps an agent answer.

A battery is a JSON file naming a corpus (a folder, relative to the battery file), the tool the
skill wraps, and tasks: a question, a kind, a phrasing, an answer key, the evidence a plain read
confirms each key item by, and an oracle (one scripted tool call and one grep pattern).

    answer_eval.py check-tasks evals/battery/battery.json
    answer_eval.py grade evals/battery/battery.json --task retry-delay < answer.txt
    answer_eval.py oracle evals/battery/battery.json

check-tasks  lint the battery: schema, evidence lines that a plain read confirms, key items that
             exist, at least one `none` task and one exact locate task. Reads only.
grade        grade one agent answer: only its final `ANSWER:` line counts. Reads only.
oracle       copy the corpus into a temporary folder (removed on every exit), set the tool up
             there, then check every task is answerable both by the scripted tool call and by the
             grep pattern. Writes nothing outside that folder.

Key types: `one` (exactly that item), `set` (precision and recall, correct only at both 1.0),
`ordered` (that sequence) and `none` (the answer is `none`). Items match by `path` or by `name`
(the last identifier segment). Exit codes: 0 done (grade: graded, whatever the outcome), 1 the
battery has findings or a task is not answerable, 2 usage, 3 the tool is missing. Stdlib only.

A battery is trusted like a script: `oracle` runs the tool it names. So the tool must be a skill
script under this repo's skills folder and outside the corpus, the corpus must be a folder of plain
files (no symlinks) under the skills folder, tool arguments may not name an absolute, home or
parent path, and the tool runs with HOME, and each variable in its `state_env`, pointed at the
temporary folder.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tarfile
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import procguard  # noqa: E402

KEY_TYPES = ("one", "set", "ordered", "none", "covers")
MATCHES = ("path", "name")
PHRASINGS = ("exact", "paraphrase")
KINDS = ("locate", "outline", "links", "structural", "none", "orientation")
ANSWER_RE = re.compile(r"^[\s>*_`#-]*ANSWER:\s*(.*?)[\s*_`]*$")
LINES_RE = re.compile(r":\d+(?:-\d+)?$")
SKIP_DIRS = {".git", ".kg", "__pycache__", "node_modules"}
TOOL_TIMEOUT = 600
SKILLS = Path(__file__).resolve().parents[2]    # the folder every battery's paths must stay inside
SNAPSHOTS = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") \
    / "skill-design" / "answer-eval" / "snapshots"   # pinned-commit corpora, built once


class Usage(Exception):
    """Called wrongly; the message says how to call it instead."""


def load(path: Path) -> tuple[dict, Path]:
    """The battery and its corpus folder."""
    try:
        battery = json.loads(path.read_text(encoding="utf-8"))
    except OSError as e:
        raise Usage(f"cannot read {path}: {e.strerror}")
    except json.JSONDecodeError as e:
        raise Usage(f"{path} is not valid JSON: {e}")
    if not isinstance(battery, dict) or not isinstance(battery.get("tasks"), list):
        raise Usage(f"{path} must hold an object with a `tasks` list")
    if isinstance(battery.get("corpus"), dict):
        return battery, snapshot(battery["corpus"], path)
    corpus = (path.parent / str(battery.get("corpus", ""))).resolve()
    if not corpus.is_relative_to(SKILLS) or not corpus.is_dir():
        raise Usage(f"the battery's corpus {corpus} must be a folder under {SKILLS}")
    return battery, corpus


def glob_re(pattern: str) -> re.Pattern:
    """A git glob pathspec as a regex: `**` crosses folders, `*` and `?` stay inside one."""
    out = ""
    for part in re.split(r"(\*\*/?|\*|\?)", pattern):
        out += {"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*", "?": "[^/]"}.get(part, re.escape(part))
    return re.compile(out)


def snapshot(spec: dict, battery_path: Path) -> Path:
    """A pinned commit of this repo as a corpus: `{"git": <path to the repo root>, "ref": <full
    commit id>, "exclude": [git glob patterns such as "tasks/**" or "skills/*/evals/**"]}`. Built
    once with `git archive` into the state folder and reused; symlinks and anything outside plain
    files and folders are left out, and an excluded path that gets through refuses the snapshot."""
    raw = str(spec.get("git", ""))
    repo = (Path(raw).expanduser() if raw.startswith("~") else battery_path.parent / raw).resolve()
    ref, exclude = str(spec.get("ref", "")), spec.get("exclude") or []
    if not (repo / ".git").exists():
        raise Usage(f"a snapshot corpus's `git` must name a git repo's root (a folder holding .git), "
                    f"not {repo}; give it relative to the battery file, or as ~/...")
    if not re.fullmatch(r"[0-9a-f]{40}", ref):
        raise Usage("a snapshot corpus needs `ref`: a full 40-character commit id, so it never moves")
    if not (isinstance(exclude, list) and all(isinstance(e, str) and not outside_arg(e) for e in exclude)):
        raise Usage("a snapshot's `exclude` must be a list of repo-relative pathspecs")
    tag = hashlib.sha1(json.dumps([str(repo), sorted(exclude)]).encode()).hexdigest()[:8]
    dest = SNAPSHOTS / f"{ref[:12]}-{tag}"
    if dest.is_dir():
        return dest
    SNAPSHOTS.mkdir(parents=True, exist_ok=True)
    # Snapshots of the same repo with another commit or exclude list are superseded: remove them, so
    # the cache holds one copy per repo, not one per edit of a battery.
    # Only a day-old copy goes: another run may be copying a newer one right now.
    for marker in SNAPSHOTS.glob("*.of"):
        if (marker.stem != dest.name and time.time() - marker.stat().st_mtime > 86400
                and marker.read_text(encoding="utf-8").strip() == str(repo)):
            try:
                shutil.rmtree(SNAPSHOTS / marker.stem, ignore_errors=False) \
                    if (SNAPSHOTS / marker.stem).exists() else None   # already gone: drop the marker
                marker.unlink()
            except OSError as e:
                print(f"answer_eval: could not remove the superseded snapshot {marker.stem}: {e}",
                      file=sys.stderr)
    work = Path(tempfile.mkdtemp(prefix=".building-", dir=SNAPSHOTS))
    try:
        tar = work / "corpus.tar"
        r = procguard.run(["git", "-C", str(repo), "archive", "--format=tar", "-o", str(tar), ref,
                           "--", ".", *[f":(exclude,glob){e}" for e in exclude]],
                          timeout=TOOL_TIMEOUT, capture_output=True, text=True)
        if r.returncode != 0:
            raise Usage(f"git archive of {ref[:12]} failed: {r.stderr.strip()[-200:]}")
        root = work / "corpus"
        banned = [glob_re(e) for e in exclude]
        with tarfile.open(tar) as tf:
            for m in tf.getmembers():
                if any(b.fullmatch(m.name) for b in banned):
                    # An excluded path that got through (an answer key, private notes) would void
                    # every trial, so the snapshot is refused rather than trimmed.
                    raise Usage(f"the snapshot still holds excluded path {m.name}; check `exclude`")
                if m.name.startswith("/") or ".." in Path(m.name).parts or not (m.isfile() or m.isdir()):
                    continue   # links, devices and escaping names never enter a corpus
                tf.extract(m, root, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))
        # Beside the snapshot, never inside it: a trial copies the snapshot and must not see host paths.
        (SNAPSHOTS / f"{dest.name}.of").write_text(str(repo) + "\n", encoding="utf-8")
        try:
            root.rename(dest)
        except OSError:
            if not dest.is_dir():   # another run built it at the same moment: theirs is as good
                raise
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return dest


def outside_arg(arg: str) -> bool:
    """A tool argument that could point the tool outside its working folder."""
    return arg.startswith(("/", "~")) or ".." in Path(arg).parts


def symlinks_in(root: Path) -> list[str]:
    """Every symlink under `root`, as paths relative to it: a corpus is plain files."""
    found = []
    for dirpath, dirs, files in os.walk(root):
        for name in dirs + files:
            p = Path(dirpath) / name
            if p.is_symlink():
                found.append(p.relative_to(root).as_posix())
    return found


# ---------- grading ----------
def answer_items(text: str, corpus: Path | None = None) -> list[str] | None:
    """The items of the last `ANSWER:` line, cleaned, or None when there is no such line."""
    line = None
    for raw in text.splitlines():
        m = ANSWER_RE.match(raw)
        if m:
            line = m.group(1)
    if line is None or not line.strip().strip("`'\"*."):
        return None   # a blank ANSWER: line is no answer, never a `none`
    if line.strip().strip("`'\".").lower() == "none":
        return []
    items = []
    for part in line.split(","):
        item = part.strip().strip("`'\"*").strip().rstrip(".;:")
        # `file.py (fn)` names the item by its file with the name in a note: keep the name, so a
        # `name` key matches and a `path` key still matches the file via `normal`.
        note = re.fullmatch(r"(.+?)\s*\((\w+)\)", item)
        if note and re.search(r"[./]", note.group(1)):   # a path or file before the note, not `Store (class)`
            item = f"{note.group(1)}::{note.group(2)}"
        if corpus is not None:
            for root in (str(corpus) + "/", str(corpus.resolve()) + "/"):
                if item.startswith(root):
                    item = item[len(root):]
        item = item.removeprefix("./")
        item = re.sub(r"\s*</?\w+>\s*$", "", item)   # a stray closing tag after the last item
        item = LINES_RE.sub("", item)
        named = re.fullmatch(r"(.+\.\w+):([A-Za-z_]\w*)", item)   # `file.py:name`, as `file.py::name`
        if named:
            item = f"{named.group(1)}::{named.group(2)}"
        if item:
            items.append(item)
    return items


def normal(item: str, match: str) -> str:
    """An item as the key compares it: a repo path without a symbol suffix, or a bare name."""
    if match == "path":
        return item.split("::", 1)[0]
    name = re.split(r"::|\.|/", item.removesuffix("()"))[-1]
    return name.removesuffix("()")


def grade(task: dict, text: str, corpus: Path | None = None) -> dict:
    """One answer's grade: outcome `correct`, `wrong` or `no-answer-line`, with precision, recall
    and what matched, was missing or was extra."""
    key = task["key"]
    items = answer_items(text, corpus)
    if items is None:
        return {"task": task["id"], "outcome": "no-answer-line", "answer": None}
    match = key.get("match", "path")
    got = [normal(i, match) for i in items]
    want = [normal(i, match) for i in key["items"]]
    hits = [g for g in got if g in want]
    out = {"task": task["id"], "answer": items,
           "matched": sorted(set(hits)), "missing": sorted(set(want) - set(got)),
           "extra": sorted(set(got) - set(want))}
    kind = key["type"]
    if kind == "none":
        ok = got == []
    elif kind == "one":
        ok = got == want
    elif kind == "ordered":
        ok = got == want
    else:
        precision = len(set(hits)) / len(set(got)) if got else 0.0
        recall = len(set(hits)) / len(set(want)) if want else 0.0
        out.update(precision=round(precision, 3), recall=round(recall, 3))
        if kind == "covers":
            # An orientation answer: right when it names at least `min` of the key's items. Other
            # items are allowed, up to `max` (default three times the key), so listing every file
            # in the repo never passes.
            ok = (len(set(hits)) >= int(key["min"])
                  and len(set(got)) <= int(key.get("max", 3 * len(set(want)))))
        else:
            ok = precision == 1.0 and recall == 1.0
    out["outcome"] = "correct" if ok else "wrong"
    return out


# ---------- the battery lint ----------
def check_tasks(battery: dict, corpus: Path) -> list[str]:
    """Every finding that makes the battery untrustworthy, one line each."""
    corpus = corpus.resolve()
    out, ids = [], set()
    for n, t in enumerate(battery["tasks"], 1):
        tid = t.get("id") if isinstance(t, dict) else None
        where = f"task {tid or n}"
        if not isinstance(t, dict) or not tid:
            out.append(f"{where}: needs an object with an `id`")
            continue
        if tid in ids:
            out.append(f"{where}: the id is used twice")
        ids.add(tid)
        if not str(t.get("question", "")).strip():
            out.append(f"{where}: `question` is empty")
        if t.get("kind") not in KINDS:
            out.append(f"{where}: `kind` must be one of {', '.join(KINDS)}")
        if t.get("phrasing") not in PHRASINGS:
            out.append(f"{where}: `phrasing` must be one of {', '.join(PHRASINGS)}")
        # A task that is not a control must say which of the tool's stated purposes it measures, so
        # a battery cannot drift into testing what the tool is not for.
        purposes = battery.get("purposes")
        if purposes is not None and not t.get("control") and t.get("purpose") not in purposes:
            out.append(f"{where}: `purpose` must name one of the battery's purposes ({', '.join(purposes)}); "
                       "a task that measures none of them is a control")
        key = t.get("key")
        if not isinstance(key, dict):
            out.append(f"{where}: `key` must be an object")
            continue
        if key.get("type") not in KEY_TYPES:
            out.append(f"{where}: `key.type` must be one of {', '.join(KEY_TYPES)}")
            continue
        if key.get("match", "path") not in MATCHES:
            out.append(f"{where}: `key.match` must be one of {', '.join(MATCHES)}")
        items = key.get("items")
        if not isinstance(items, list) or (key["type"] == "none") != (items == []):
            out.append(f"{where}: `key.items` must be empty exactly when the type is `none`")
            continue
        if key["type"] == "one" and len(items) != 1:
            out.append(f"{where}: a `one` key holds exactly one item")
        if key["type"] == "covers":
            low, high = key.get("min"), key.get("max", 3 * len(items))
            if not (isinstance(low, int) and 1 <= low <= len(items)):
                out.append(f"{where}: a `covers` key needs `min`, a whole number from 1 to {len(items)}")
            if not (isinstance(high, int) and high >= len(items)):
                out.append(f"{where}: a `covers` key's `max` must be a whole number of at least {len(items)}")
        evidenced = set()
        for ev in t.get("evidence") or []:
            if not isinstance(ev, dict):
                out.append(f"{where}: each evidence entry must be an object")
                continue
            f = (corpus / str(ev.get("file", ""))).resolve()
            if not f.is_relative_to(corpus) or not f.is_file():
                out.append(f"{where}: evidence file {ev.get('file')!r} is not a file inside the corpus")
                continue
            try:
                lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                out.append(f"{where}: evidence file {ev.get('file')} cannot be read")
                continue
            line = ev.get("line")
            if not isinstance(line, int) or not 1 <= line <= len(lines):
                out.append(f"{where}: evidence line {line} is not in {ev.get('file')}")
            elif str(ev.get("text", "")) not in lines[line - 1]:
                out.append(f"{where}: {ev.get('file')}:{line} does not hold {ev.get('text')!r}")
            else:
                evidenced.add(ev.get("item"))
        for item in items:
            if item not in evidenced:
                out.append(f"{where}: key item {item!r} has no evidence a plain read confirms")
            if key.get("match", "path") == "path" and not (
                    (corpus / str(item)).resolve().is_relative_to(corpus) and (corpus / str(item)).is_file()):
                out.append(f"{where}: key item {item!r} is not a file in the corpus")
        oracle = t.get("oracle")
        if not isinstance(oracle, dict):
            out.append(f"{where}: `oracle` must be an object with `tool` and `grep`")
            continue
        if not (isinstance(oracle.get("tool"), list) and oracle["tool"]
                and all(isinstance(a, str) for a in oracle["tool"])):
            out.append(f"{where}: `oracle.tool` must be a non-empty list of arguments")
        elif any(outside_arg(a) for a in oracle["tool"]):
            out.append(f"{where}: `oracle.tool` may not name an absolute, home or parent path")
        # `grep: null` marks a graph-only task (two hops, callers of one symbol): no single
        # pattern answers it, and its key rests on the evidence lines alone.
        if "grep" not in oracle:
            out.append(f"{where}: `oracle.grep` is missing; give a pattern, or null for a graph-only task")
        elif oracle["grep"] is not None:
            try:
                re.compile(str(oracle["grep"]))
            except re.error as e:
                out.append(f"{where}: `oracle.grep` is not a valid pattern ({e})")
            if not str(oracle["grep"]):
                out.append(f"{where}: `oracle.grep` is empty; use null for a graph-only task")
    tool = battery.get("tool")
    setup = tool.get("setup", []) if isinstance(tool, dict) else None
    if not (isinstance(setup, list) and all(isinstance(s, list) and all(isinstance(a, str) for a in s)
                                            for s in setup)):
        out.append("battery: `tool` must be an object whose `setup` is a list of argument lists")
    elif any(outside_arg(a) for s in setup for a in s):
        out.append("battery: `tool.setup` may not name an absolute, home or parent path")
    for link in symlinks_in(corpus):
        out.append(f"battery: the corpus holds a symlink at {link}; a corpus is plain files")
    tasks = [t for t in battery["tasks"] if isinstance(t, dict)]
    if not any(isinstance(t.get("key"), dict) and t["key"].get("type") == "none" for t in tasks):
        out.append("battery: no `none` task, so an agent that always names something is never caught")
    if not any(t.get("kind") == "locate" and t.get("phrasing") == "exact" for t in tasks):
        out.append("battery: no exact locate task, the case where plain search should do as well")
    return out


# ---------- the oracle ----------
def corpus_files(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*") if p.is_file()
                  and not SKIP_DIRS & set(p.relative_to(root).parts))


def grep_arm(task: dict, root: Path) -> tuple[bool | None, str]:
    """Whether the grep pattern alone surfaces every key item (for `none`, nothing at all), or
    None for a graph-only task. The pattern is tried on each file's path as well as its lines, as
    a file listing plus grep would."""
    if task["oracle"].get("grep") is None:
        return None, "graph-only: no single pattern"
    pattern = re.compile(task["oracle"]["grep"])
    files, lines = set(), []
    for p in corpus_files(root):
        rel = p.relative_to(root).as_posix()
        if pattern.search(rel):
            files.add(rel)
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            if pattern.search(line):
                files.add(rel)
                lines.append(line)
    key = task["key"]
    if key["type"] == "none":
        return not files, f"{len(files)} file(s) matched"
    match = key.get("match", "path")
    found = files if match == "path" else {normal(w, "name")
                                           for line in lines for w in re.findall(r"\w+", line)}
    missing = [i for i in key["items"] if normal(i, match) not in found]
    return not missing, "missing " + ", ".join(missing) if missing else "all found"


ID_KEYS = {"path", "file", "id", "name", "qualname", "symbol", "target", "source", "importer",
           "location"}


def id_text(obj) -> str:
    """The identifying fields of a tool's JSON (paths, ids, names), one per line: what a hit is,
    never its snippet, so a key named only in passing text does not count as found."""
    out = []

    def walk(o) -> None:
        if isinstance(o, dict):
            for k, v in o.items():
                if k in ID_KEYS and isinstance(v, str):
                    out.append(v)
                else:
                    walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(obj)
    return "\n".join(out)


def item_re(item: str, match: str) -> re.Pattern:
    """A whole path or name, never a piece of a longer one (limits.py inside rate_limits.py). A
    name may follow a qualifier (`Store.append`, `mod::fn`); a path may not follow a dot."""
    before = r"(?<![\w-])" if match == "name" else r"(?<![\w.-])"
    return re.compile(before + re.escape(normal(item, match)) + r"(?![\w-])")


def key_rank(task: dict, stdout: str) -> int | None:
    """The 1-based result position by which every key item has appeared in a hit's identifying
    fields, when the tool's JSON has a `results` list; None when it has none or an item never does."""
    try:
        results = json.loads(stdout).get("results")
    except (ValueError, AttributeError):
        return None
    if not isinstance(results, list) or task["key"]["type"] == "none":
        return None
    match = task["key"].get("match", "path")
    worst = 0
    for item in task["key"]["items"]:
        pat = item_re(item, match)
        pos = next((i for i, hit in enumerate(results, 1) if pat.search(id_text(hit))), None)
        if pos is None:
            return None
        worst = max(worst, pos)
    return worst


def tool_arm(task: dict, tool: list[str], root: Path, env: dict) -> tuple[bool, str, dict]:
    """Whether the scripted tool call surfaces every key item (for `none`, zero results), plus
    the output's size and the key's rank: the free gate for ranking and output-budget work."""
    argv = [*tool, *task["oracle"]["tool"], "--json"]
    r = procguard.run(argv, timeout=TOOL_TIMEOUT, cwd=root, env=env, capture_output=True, text=True)
    if r.returncode != 0:
        why = (r.stderr.strip().splitlines() or [f"exit {r.returncode}"])[-1]
        return False, f"tool failed: {why}", {"bytes": 0, "rank": None, "returned": 0,
                                              "within_max": None, "crashed": True}
    ok, why = surfaced(task, r.stdout)
    returned = returned_paths(r.stdout)
    top = task["key"].get("max")
    return ok, why, {"bytes": len(r.stdout.encode()), "rank": key_rank(task, r.stdout),
                     "returned": len(returned), "crashed": False,
                     "within_max": None if top is None else len(returned) <= top}


def returned_paths(stdout: str) -> set[str]:
    """The distinct files a tool's JSON answer names in its identifying fields: a lane prefix
    (`code:`) and a symbol or section suffix (`::f`, `#Goal`) dropped. An answer that names
    every file finds every key, so recall alone cannot tell a precise answer from a dump."""
    try:
        text = id_text(json.loads(stdout))
    except ValueError:
        return set()
    out = set()
    for ident in text.splitlines():
        head, sep, rest = ident.partition(":")
        if sep and "/" not in head and not rest.startswith(":"):
            ident = rest                          # a lane label, never part of a path
        ident = ident.split("::")[0].split("#")[0]
        if "/" in ident or "." in ident:
            out.add(ident)
    return out


def surfaced(task: dict, stdout: str) -> tuple[bool, str]:
    """Whether one tool output shows every key item; for `none`, that it found nothing strong."""
    key = task["key"]
    if key["type"] == "none":
        # Nothing there: no results, or only hits that match some of the words (a search that
        # reports its rung says so; the agent has to read it to answer `none`).
        try:
            payload = json.loads(stdout)
            results = payload.get("results")
            searched = (payload.get("scope") or {}).get("searched", [])
            rungs = [s.get("rung") for s in searched]
        except (ValueError, AttributeError):
            return False, "tool output is not the JSON object a search returns"
        # A `none` task asks for an implementation. Notes that only mention the thing are the
        # near-miss the agent must judge, so only the code lane's rung decides; with no code lane,
        # every lane does.
        code = [s.get("rung") for s in searched if s.get("lane") == "code"]
        deciding = code if code else rungs
        weak = all(rung in (None, "any-term") for rung in deciding) if deciding else results == []
        return results == [] or weak, (f"{len(results or [])} result(s), rungs "
                                       + ", ".join(str(rung or "-") for rung in rungs))
    try:
        text = id_text(json.loads(stdout))   # only what the hits are, not text they quote
    except ValueError:
        text = stdout
    missing = [i for i in key["items"] if not item_re(i, key.get("match", "path")).search(text)]
    return not missing, "missing " + ", ".join(missing) if missing else "all found"


ENV_NAME = re.compile(r"[A-Z_][A-Z0-9_]*$")
LOADER_ENV = {"PATH", "PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP", "BASH_ENV", "ENV", "HOME", "SHELL", "IFS"}


def state_vars(tool_spec: dict) -> list[str]:
    """The variables a battery's tool keeps its state under, each pointed at the trial's folder."""
    names = tool_spec.get("state_env") or []
    if not (isinstance(names, list) and all(isinstance(n, str) and ENV_NAME.match(n) for n in names)):
        raise Usage(f"the battery's `tool.state_env` must be a list of variable names, got {names!r}")
    loaders = [n for n in names if n in LOADER_ENV or n.startswith(("LD_", "DYLD_"))]
    if loaders:   # pointing these at a temp folder changes what runs, not where state goes
        raise Usage(f"`tool.state_env` may not name {', '.join(loaders)}: it would change what runs")
    return names


def oracle(battery: dict, corpus: Path, battery_path: Path) -> list[dict]:
    tool_spec = battery.get("tool") or {}
    script = (battery_path.parent / str(tool_spec.get("script", ""))).resolve()
    if not (script.is_relative_to(SKILLS) and script.parent.name == "scripts"
            and not script.is_relative_to(corpus)):
        raise Usage(f"the battery's tool {script} must be a skill script under {SKILLS}, outside the corpus")
    if not script.is_file():
        raise FileNotFoundError(f"the battery's tool {script} is not installed")
    links = symlinks_in(corpus)
    if links:
        raise RuntimeError(f"the corpus holds a symlink at {links[0]}; a corpus is plain files")
    tool = [sys.executable, str(script)]
    rows = []
    with tempfile.TemporaryDirectory(prefix="answer-eval-") as tmp:
        root = Path(tmp) / "corpus"
        # The tool's own state (a key file, a cache) lands in the temporary folder, not the user's.
        env = {**os.environ, "HOME": tmp, **{v: tmp for v in state_vars(tool_spec)}}
        shutil.copytree(corpus, root, symlinks=True, ignore=shutil.ignore_patterns(*SKIP_DIRS))
        for step in tool_spec.get("setup") or []:
            r = procguard.run([*tool, *step], timeout=TOOL_TIMEOUT, cwd=root, env=env,
                              capture_output=True, text=True)
            if r.returncode != 0:
                why = (r.stderr.strip().splitlines() or [f"exit {r.returncode}"])[-1]
                raise RuntimeError(f"tool setup `{' '.join(step)}` failed: {why}")
        for t in battery["tasks"]:
            tool_ok, tool_why, size = tool_arm(t, tool, root, env)
            grep_ok, grep_why = grep_arm(t, root)
            rows.append({"task": t["id"], "tool": tool_ok, "tool_detail": tool_why,
                         "grep": grep_ok, "grep_detail": grep_why, **size})
    return rows


# ---------- the command line ----------
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="answer_eval.py", description=__doc__.split("\n\n")[0],
        epilog="example: answer_eval.py oracle evals/battery/battery.json",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version="answer_eval 1")
    sub = ap.add_subparsers(dest="cmd", required=True, metavar="{check-tasks,grade,oracle}")
    for name, text in (("check-tasks", "lint a battery"), ("grade", "grade one answer"),
                       ("oracle", "check every task is answerable by the tool and by grep")):
        p = sub.add_parser(name, help=text, description=text)
        p.add_argument("battery", type=Path)
        p.add_argument("--json", action="store_true", help="print JSON instead of text")
        if name == "grade":
            p.add_argument("--task", required=True, help="the task id")
            p.add_argument("--answer", type=Path, metavar="FILE",
                           help="the agent's answer (default: stdin)")
    args = ap.parse_args(argv)
    try:
        battery, corpus = load(args.battery)
        if args.cmd == "check-tasks":
            found = check_tasks(battery, corpus)
            if args.json:
                print(json.dumps({"findings": found}, indent=1))
            else:
                print("\n".join(found) or f"{len(battery['tasks'])} task(s), no findings")
            return 1 if found else 0
        if args.cmd == "grade":
            tasks = {t.get("id"): t for t in battery["tasks"] if isinstance(t, dict)}
            if args.task not in tasks:
                raise Usage(f"no task {args.task!r}; tasks: {', '.join(map(str, tasks))}")
            if args.answer is None and sys.stdin.isatty():
                raise Usage("give the answer on stdin or with --answer FILE")
            text = args.answer.read_text(encoding="utf-8") if args.answer else sys.stdin.read()
            g = grade(tasks[args.task], text, corpus)
            print(json.dumps(g, indent=1) if args.json else
                  f"{g['task']}: {g['outcome']}" + (f" (missing {', '.join(g['missing'])};"
                                                    f" extra {', '.join(g['extra'])})"
                                                    if g["outcome"] == "wrong" else ""))
            return 0
        found = check_tasks(battery, corpus)
        if found:
            print("\n".join(found), file=sys.stderr)
            print("answer_eval: the battery has findings; fix them with check-tasks first",
                  file=sys.stderr)
            return 1
        rows = oracle(battery, corpus, args.battery)
    except Usage as e:
        print(f"answer_eval: {e}", file=sys.stderr)
        return 2
    except FileNotFoundError as e:
        print(f"answer_eval: {e}; install the skill beside this one", file=sys.stderr)
        return 3
    except (RuntimeError, OSError, procguard.subprocess.TimeoutExpired) as e:
        print(f"answer_eval: {e}", file=sys.stderr)
        return 1
    bad = [r for r in rows if not r["tool"] or r["grep"] is False]   # grep None: graph-only task
    ranked = [r["rank"] for r in rows if r["rank"] is not None]
    gate = {"ranked": len(ranked), "hit_at_1": sum(k <= 1 for k in ranked),
            "hit_at_3": sum(k <= 3 for k in ranked), "bytes": sum(r["bytes"] for r in rows)}
    if args.json:
        print(json.dumps({"rows": rows, "answerable": len(rows) - len(bad), "tasks": len(rows),
                          **gate}, indent=1))
    else:
        for r in rows:
            rank = f"rank {r['rank']}" if r["rank"] is not None else "rank -"
            print(f"{r['task']:<24} tool {'yes' if r['tool'] else 'NO '} ({r['tool_detail']}; "
                  f"{rank}, {r['bytes']} bytes)   grep "
                  f"{'n/a' if r['grep'] is None else 'yes' if r['grep'] else 'NO '} ({r['grep_detail']})")
        print(f"{len(rows) - len(bad)} of {len(rows)} task(s) answerable by both; of "
              f"{gate['ranked']} ranked, key at 1: {gate['hit_at_1']}, within 3: "
              f"{gate['hit_at_3']}; tool output {gate['bytes']} bytes in all")
    for r in bad:
        arms = [a for a in ("tool", "grep") if not r[a]]
        print(f"answer_eval: task {r['task']} is not answerable by {' or '.join(arms)}",
              file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
