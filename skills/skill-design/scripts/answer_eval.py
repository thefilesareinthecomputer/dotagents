#!/usr/bin/env python3
"""answer_eval: answer-task batteries for measuring whether a tool skill helps an agent answer.

A battery is a JSON file naming a corpus (a folder, relative to the battery file), the tool the
skill wraps, and tasks: a question, a kind, a phrasing, an answer key, the evidence a plain read
confirms each key item by, and an oracle (one scripted tool call and one grep pattern).

    answer_eval.py check-tasks evals/battery/battery.json
    answer_eval.py grade evals/battery/battery.json --task retry-delay < answer.txt
    answer_eval.py oracle evals/battery/battery.json
    answer_eval.py verdict --passlines lines.json runs/ [--require PURPOSE | --require-all]

check-tasks  lint the battery: schema, evidence lines that a plain read confirms, key items that
             exist, at least one `none` task and one exact locate task. Reads only.
grade        grade one agent answer: only its final `ANSWER:` line counts. Reads only.
verdict      pass or fail per model, purpose and tool arm, from answer_run records (files, or
             folders of them) against a pass-lines file: at least as correct as the `without` arm
             on the same tasks of the same battery, and either `gain_points` more correct or
             `cost_cut_pct` fewer tokens, tool calls or bytes read. Beside it: how often the tool
             was chosen, against `chosen_pct`, and the headroom `without` left. Controls and
             contaminated trials are left out. At a baseline a fail means build; after a build it
             means drop. Reads only.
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
import ctypes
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
SCAN_TIMEOUT = 3600
# A repo's own agent config, renamed in each trial copy so the trial never loads it (its hooks,
# settings and rules would run, and its rules may name the tool), and graded under its real name.
AGENT_CONFIG = {".claude": ".claude-repo", "claude.md": "CLAUDE.repo.md", "claude.local.md": "CLAUDE.local.repo.md"}
AGENT_CONFIG_DROPPED = {".mcp.json"}
ORIGINAL_NAMES = [(re.compile(r"(^|/)\.claude-repo(?=/|$)"), r"\1.claude"),
                  (re.compile(r"(^|/)CLAUDE(\.local)?\.repo\.md(?=$|::)"), r"\1CLAUDE\2.md")]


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
        spec = battery["corpus"]
        return battery, (multi_snapshot(spec["repos"], path) if "repos" in spec else snapshot(spec, path))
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
    files and folders are left out, and an excluded path that gets through refuses the snapshot.
    `"history": true` keeps the history up to `ref` (and nothing later) in a `.git` that every trial
    copy keeps, for tasks a repo's history answers; it takes no `exclude`. `"overlay": <folder beside
    the battery>` lays that folder's plain files over the snapshot (a board written for a repo that is
    only read). A snapshot from a shallow clone is scanned with ClamAV before use unless refcopy's
    table beside the clone records exactly that commit as scanned clean; its `.git` is not scanned,
    and older contents reach a trial only as text through repo-history. The source is only read."""
    raw = str(spec.get("git", ""))
    repo = (Path(raw).expanduser() if raw.startswith("~") else battery_path.parent / raw).resolve()
    ref, exclude, history = str(spec.get("ref", "")), spec.get("exclude") or [], spec.get("history") is True
    if not (repo / ".git").exists():
        raise Usage(f"a snapshot corpus's `git` must name a git repo's root (a folder holding .git), "
                    f"not {repo}; give it relative to the battery file, or as ~/...")
    if not re.fullmatch(r"[0-9a-f]{40}", ref):
        raise Usage("a snapshot corpus needs `ref`: a full 40-character commit id, so it never moves")
    if not (isinstance(exclude, list) and all(isinstance(e, str) and not outside_arg(e) for e in exclude)):
        raise Usage("a snapshot's `exclude` must be a list of repo-relative pathspecs")
    if history and exclude:
        raise Usage("a snapshot with `history` cannot `exclude` paths: git would still hold them; "
                    "pin a commit whose tree holds nothing to hide, or drop `history`")
    overlay = overlay_of(spec, battery_path)
    parts = [str(repo), sorted(exclude), history] + ([overlay_digest(overlay)] if overlay else [])
    tag = hashlib.sha1(json.dumps(parts).encode()).hexdigest()[:8]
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
        if history:
            root = with_history(repo, ref, work / "corpus")
        else:
            root = from_archive(repo, ref, exclude, work)
        if overlay:
            shutil.copytree(overlay, root, dirs_exist_ok=True)
        if is_shallow(repo) and not scanned_clean(repo, ref):
            refuse_unless_clean(root, repo)
        # Beside the snapshot, never inside it: a trial copies the snapshot and must not see host paths.
        (SNAPSHOTS / f"{dest.name}.of").write_bytes((str(repo) + "\n").encode("utf-8"))
        try:
            root.rename(dest)
        except OSError:
            if not dest.is_dir():   # another run built it at the same moment: theirs is as good
                raise
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return dest


PART_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,40}")


def multi_snapshot(parts, battery_path: Path) -> Path:
    """Several pinned repos side by side as one corpus, one folder each: `{"repos": {"goose":
    <snapshot spec>, "opencode": <snapshot spec>}}`, for questions across repos. Each part is a
    snapshot as above, without history (a folder inside a corpus carries no .git); the whole is
    built once from the parts and reused."""
    if not (isinstance(parts, dict) and len(parts) >= 2):
        raise Usage("a corpus's `repos` must name at least two repos, each with its snapshot spec")
    bad = [n for n in parts if not PART_NAME.fullmatch(str(n))]
    if bad:
        raise Usage(f"each name in `repos` becomes a folder name: lowercase letters, digits, - and _ (not {bad[0]!r})")
    if any(not isinstance(spec, dict) or spec.get("history") for spec in parts.values()):
        raise Usage("each repo in a corpus of several takes no `history`: its folder carries no .git")
    roots = {name: snapshot(spec, battery_path) for name, spec in sorted(parts.items())}
    tag = hashlib.sha1(json.dumps([[n, r.name] for n, r in roots.items()]).encode()).hexdigest()[:8]
    dest = SNAPSHOTS / f"multi-{tag}"
    if dest.is_dir():
        return dest
    work = Path(tempfile.mkdtemp(prefix=".building-", dir=SNAPSHOTS))
    try:
        for name, root in roots.items():
            copy_corpus(root, work / "corpus" / name)
        (SNAPSHOTS / f"{dest.name}.of").write_bytes(("repos: " + ", ".join(roots) + "\n").encode("utf-8"))
        try:
            (work / "corpus").rename(dest)
        except OSError:
            if not dest.is_dir():
                raise
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return dest


def from_archive(repo: Path, ref: str, exclude: list[str], work: Path) -> Path:
    """The commit's tree, without history, from `git archive`, refused if an excluded path got in."""
    tar = work / "corpus.tar"
    r = procguard.run(["git", "-C", str(repo), "archive", "--format=tar", "-o", str(tar), ref,
                       "--", ".", *[f":(exclude,glob){e}" for e in exclude]],
                      timeout=TOOL_TIMEOUT, capture_output=True, text=True, env=clean_git_env())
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
    root.mkdir(exist_ok=True)   # an empty tree still makes a corpus folder
    return root


def overlay_of(spec: dict, battery_path: Path) -> Path | None:
    """The snapshot's overlay folder, checked: beside the battery, plain files only."""
    raw = spec.get("overlay")
    if raw is None:
        return None
    base = battery_path.parent.resolve()
    folder = (base / str(raw)).resolve()
    if not isinstance(raw, str) or outside_arg(raw) or not folder.is_relative_to(base) or not folder.is_dir():
        raise Usage(f"a snapshot's `overlay` must be a folder beside the battery (relative to it), not {raw!r}")
    links = symlinks_in(folder)
    if links:
        raise Usage(f"the snapshot's overlay holds a symlink at {links[0]}; an overlay is plain files")
    return folder


def overlay_digest(folder: Path) -> str:
    """The overlay's paths and contents, so an edited overlay builds a new snapshot."""
    h = hashlib.sha1()
    for p in sorted(folder.rglob("*")):
        if p.is_file():
            h.update(p.relative_to(folder).as_posix().encode() + b"\0" + p.read_bytes())
    return h.hexdigest()


def is_shallow(repo: Path) -> bool:
    r = procguard.run(["git", "-C", str(repo), "rev-parse", "--is-shallow-repository"], timeout=60,
                      capture_output=True, text=True, env=clean_git_env())
    if r.returncode != 0:
        raise Usage(f"cannot tell whether {repo} is a shallow clone: {r.stderr.strip()[-200:]}")
    return r.stdout.strip() == "true"


def scanned_clean(repo: Path, ref: str) -> bool:
    """Whether refcopy's table beside the clone (`kinds.json`, `clones.NAME`) records exactly this
    commit as scanned clean when it was brought in. No table, no entry, another commit or a clone
    brought in unscanned all mean no: the snapshot is scanned here."""
    try:
        entry = json.loads((repo.parent / "kinds.json").read_text(encoding="utf-8"))["clones"][repo.name]
    except (OSError, ValueError, KeyError, TypeError):
        return False
    return isinstance(entry, dict) and entry.get("commit") == ref and bool(entry.get("scanned"))


def scan_tree(root: Path) -> tuple[str, str]:
    """ClamAV over a snapshot's files (its .git left out: packs are compressed objects it cannot
    read): ("clean", ""), ("infected" or "unscannable", what it reported), ("unavailable", why) or
    ("error", why)."""
    exe = shutil.which("clamscan")
    if exe is None:
        return "unavailable", "ClamAV's clamscan is not installed"
    done = procguard.run([exe, "-r", "-i", "--no-summary", "--alert-exceeds-max=yes", r"--exclude-dir=/\.git$",
                          str(root)], timeout=SCAN_TIMEOUT, capture_output=True, text=True)
    found = [line.strip() for line in done.stdout.splitlines() if line.rstrip().endswith(" FOUND")]
    if found:
        limits = all("Heuristics.Limits.Exceeded" in line for line in found)
        return ("unscannable" if limits else "infected"), "; ".join(found[:5])
    if done.returncode == 0:
        return "clean", ""
    said = [line.strip() for line in (done.stdout + "\n" + done.stderr).splitlines() if line.strip()][-3:]
    return "error", f"clamscan exited {done.returncode}" + (f": {'; '.join(said)}" if said else "")


def refuse_unless_clean(root: Path, repo: Path) -> None:
    state, why = scan_tree(root)
    if state == "clean":
        return
    if state == "unavailable":
        raise Usage(f"{repo} is a shallow clone, so the snapshot's files were never scanned and must be "
                    f"before use: {why}; install ClamAV (brew install clamav) and run it again")
    raise Usage(f"the snapshot of {repo} did not scan clean ({state}): {why}; it is not used")


def with_history(repo: Path, ref: str, root: Path) -> Path:
    """The commit checked out with its history and nothing later: fetched by id into a new repo, so
    the source is only read, no later commit is reachable, and no remote leads back to the source.
    Symlinks are checked out as plain files holding their target, since a corpus is plain files."""
    def run(*args) -> str:
        r = procguard.run(["git", "-C", str(root), "-c", "core.symlinks=false", *args], env=clean_git_env(),
                          timeout=TOOL_TIMEOUT, capture_output=True, text=True)
        if r.returncode != 0:
            raise Usage(f"building the snapshot with history failed at `git {args[0]}`: {r.stderr.strip()[-200:]}")
        return r.stdout.strip()
    root.mkdir(parents=True)
    run("init", "-q")
    # --update-shallow: a shallow source (a reference clone) can give its history down to its own
    # boundary; without it git skips the commit with only a warning and leaves FETCH_HEAD empty.
    run("fetch", "-q", "--no-tags", "--update-shallow", str(repo), ref)
    if run("rev-parse", "--verify", "-q", "FETCH_HEAD^{commit}") != ref:
        raise Usage(f"building the snapshot with history: {repo} did not give commit {ref[:12]}")
    run("checkout", "-q", "--detach", ref)
    # FETCH_HEAD names the source's path and the reflogs the identity; neither belongs in a trial.
    (root / ".git" / "FETCH_HEAD").unlink()
    shutil.rmtree(root / ".git" / "logs", ignore_errors=True)
    return root


def clean_git_env() -> dict:
    """The environment for git calls on a corpus: no user or system git config (no hooks path,
    external diff, template folder or identity of the user's), no inherited GIT_ variables, and a
    stand-in identity."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="answer-eval",
               GIT_AUTHOR_EMAIL="answer-eval@example.invalid", GIT_COMMITTER_NAME="answer-eval",
               GIT_COMMITTER_EMAIL="answer-eval@example.invalid")
    return env


def is_history_snapshot(root: Path) -> bool:
    """A snapshot built here (it sits in SNAPSHOTS beside its `.of` marker) whose `.git` was made by
    `with_history`; any other corpus's `.git` (its config, its remotes) never enters a trial."""
    root = Path(root).resolve()
    return root.parent == SNAPSHOTS.resolve() and (SNAPSHOTS / f"{root.name}.of").is_file()


def copy_ignore(root: Path):
    """What a corpus copy leaves out: SKIP_DIRS at any depth, except a history snapshot's own root
    `.git`."""
    root = Path(root).resolve()
    keep = is_history_snapshot(root)

    def ignore(folder: str, names: list[str]) -> set[str]:
        keep_git = keep and Path(folder).resolve() == root
        return {n for n in names if n in SKIP_DIRS and not (keep_git and n == ".git")}
    return ignore


def _load_clonefile():
    """macOS clonefile(2): a copy-on-write file copy on APFS, so a 16,000-file corpus copies in a
    moment and takes no space. None elsewhere."""
    if sys.platform != "darwin":
        return None
    try:
        fn = ctypes.CDLL(None, use_errno=True).clonefile
    except (OSError, AttributeError):
        return None
    fn.argtypes, fn.restype = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint32], ctypes.c_int
    return fn


_clonefile = _load_clonefile()
CLONE_NOFOLLOW = 1


def clone_or_copy(src, dst, *, follow_symlinks=True):
    """One file: cloned where the disk allows it (same APFS volume), else copied with its metadata.
    A clone that fails (another disk, another file system) leaves nothing behind, so the copy
    produces the same file either way."""
    fn = _clonefile
    if fn is not None and fn(os.fsencode(src), os.fsencode(dst), CLONE_NOFOLLOW) == 0:
        return dst
    return shutil.copy2(src, dst, follow_symlinks=follow_symlinks)


def copy_corpus(src: Path, dst: Path) -> None:
    shutil.copytree(src, dst, symlinks=True, ignore=copy_ignore(src), copy_function=clone_or_copy)


def quiet_agent_config(root: Path) -> None:
    """Rename a repo's own agent config in a trial copy, at any depth (.claude/ to .claude-repo/,
    CLAUDE.md to CLAUDE.repo.md) and drop .mcp.json, so a trial loads none of it; the grader reads
    the renamed paths as the originals. AGENTS.md stays: it is a document nothing auto-loads."""
    for dirpath, dirs, files in os.walk(root):
        if ".git" in dirs:
            dirs.remove(".git")
        for name in list(dirs) + files:
            key, path = name.casefold(), Path(dirpath) / name
            if key in AGENT_CONFIG_DROPPED and name in files:
                path.unlink()
            elif key in AGENT_CONFIG:
                target = path.with_name(AGENT_CONFIG[key])
                if target.exists():   # the rename would overwrite the repo's own file
                    raise FileExistsError(f"{target} already exists beside {name}, so {name} cannot be "
                                          "renamed out of the trial's way; this corpus cannot be used as it is")
                path.rename(target)
                if name in dirs:
                    dirs[dirs.index(name)] = AGENT_CONFIG[key]


def original_name(item: str) -> str:
    """An answer item naming a renamed agent-config path, as the repo names it."""
    for pattern, original in ORIGINAL_NAMES:
        item = pattern.sub(original, item)
    return item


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
            items.append(original_name(item))
    return items


def normal(item: str, match: str) -> str:
    """An item as the key compares it: a repo path without a symbol suffix, or a bare name."""
    if match == "path":
        return item.split("::", 1)[0].rstrip("/") or item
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
        if not all(any(h == r or h.startswith(r + "/") for h in hits) for r in key.get("each") or []):
            ok = False   # a key across repos needs a hit in every one of them
        elif kind == "covers":
            # An orientation answer: right when it names at least `min` of the key's items. Other
            # items are allowed, up to `max` (default three times the key), so listing every file
            # in the repo never passes.
            ok = (len(set(hits)) >= int(key["min"])
                  and len(set(got)) <= int(key.get("max", 3 * len(set(want)))))
        else:
            ok = precision == 1.0 and recall == 1.0
    out["outcome"] = "correct" if ok else "wrong"
    return out


# ---------- the verdict ----------
PASS_LINES = ("gain_points", "cost_cut_pct", "chosen_pct")


def tokens(row: dict) -> int:
    usage = row.get("usage") or {}
    return sum(int(usage.get(k) or 0) for k in ("input_tokens", "output_tokens",
                                                 "cache_creation_input_tokens", "cache_read_input_tokens"))


def verdict(rows: list[dict], lines: dict) -> dict:
    """{model: {purpose: {tool arm: figures and `pass`}}} over the rows that count: not controls,
    not contaminated, naming a purpose, a model and a battery. A task is paired with the `without`
    arm's trials of the same task in the same battery, on the same model. `pass` is correctness and
    cost; how often the tool was chosen (`chosen_met` against `chosen_pct`) and the headroom the
    `without` arm left are reported beside it."""
    counted = [r for r in rows if not r.get("control") and r.get("outcome") != "contaminated"
               and r.get("purpose") and r.get("model") and r.get("battery")]
    return {model: by_purpose([r for r in counted if r["model"] == model], lines)
            for model in sorted({r["model"] for r in counted})}


def rounded(value):
    return None if value is None else round(value, 1)


def show_cut(value):
    return "unavailable" if value is None else f"{value:+}%"


def by_purpose(rows: list[dict], lines: dict) -> dict:
    def key(r):
        return r["battery"], r["task"]

    def pct(rs, test):
        return 100.0 * mean(rs, test)

    def mean(rs, f):
        # Each question has one vote even when one arm has more retries.
        groups = {}
        for row in rs:
            groups.setdefault(key(row), []).append(f(row))
        return sum(sum(v) / len(v) for v in groups.values()) / len(groups)

    def cut(base_rows, arm_rows, f):
        if any(f(r) is None for r in base_rows + arm_rows):
            return None
        before = mean(base_rows, f)
        return 100.0 * (1 - mean(arm_rows, f) / before) if before else None

    out: dict = {}
    for purpose in sorted({r["purpose"] for r in rows}):
        mine = [r for r in rows if r["purpose"] == purpose]
        base = [r for r in mine if r["arm"] == "without"]
        out[purpose] = {}
        for arm in sorted({r["arm"] for r in mine} - {"without"}):
            # Paired: only tasks both arms ran count, so the two are measured on the same questions.
            shared = {key(r) for r in mine if r["arm"] == arm} & {key(r) for r in base}
            arm_rows = [r for r in mine if r["arm"] == arm and (key(r) in shared or not base)]
            fig = {"tasks": len({key(r) for r in arm_rows}), "trials": len(arm_rows)}
            if not base or not shared:
                out[purpose][arm] = {**fig, "pass": False, "why": "no `without` trials of the same tasks"}
                continue
            base_rows = [r for r in base if key(r) in shared]
            correct = pct(arm_rows, lambda r: r["outcome"] == "correct")
            base_correct = pct(base_rows, lambda r: r["outcome"] == "correct")
            tok_cut = cut(base_rows, arm_rows, lambda r: tokens(r) if r.get("usage") else None)
            call_cut = cut(base_rows, arm_rows, lambda r: r.get("tool_calls"))
            read_cut = cut(base_rows, arm_rows, lambda r: r.get("read_bytes"))
            chosen = pct(arm_rows, lambda r: bool(r.get("used_tool")))
            fig.update(correct_pct=round(correct, 1), without_correct_pct=round(base_correct, 1),
                       gain_points=round(correct - base_correct, 1), token_cut_pct=rounded(tok_cut),
                       call_cut_pct=rounded(call_cut), read_cut_pct=rounded(read_cut),
                       chosen_pct=round(chosen, 1), chosen_met=chosen >= lines["chosen_pct"],
                       headroom_points=round(100.0 - base_correct, 1))
            better = (correct - base_correct >= lines["gain_points"]
                      or any(c is not None and c >= lines["cost_cut_pct"] for c in (tok_cut, call_cut, read_cut)))
            fig["pass"] = correct >= base_correct and better
            out[purpose][arm] = fig
    return out


def load_records(paths: list[Path]) -> list[dict]:
    """Every row of every answer_run record named, a folder standing for the .json files in it."""
    files = []
    for p in paths:
        found = sorted(p.glob("*.json")) if p.is_dir() else [p]
        if not found:
            raise Usage(f"{p} holds no run record (.json); name a record or a folder of them")
        files += found
    rows = []
    for f in files:
        try:
            rec = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            raise Usage(f"cannot read the run record {f}: {e}")
        if not isinstance(rec, dict) or not isinstance(rec.get("rows"), list):
            raise Usage(f"{f} is not an answer_run record (no `rows` list)")
        rows += rec["rows"]
    return rows


def load_lines(path: Path) -> dict:
    try:
        lines = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise Usage(f"cannot read the pass lines {path}: {e}")
    if not isinstance(lines, dict) or set(lines) != set(PASS_LINES) or not all(
            isinstance(lines[k], (int, float)) for k in PASS_LINES):
        raise Usage(f"{path} must hold exactly {', '.join(PASS_LINES)}, each a number")
    return lines


def verdict_main(args) -> int:
    lines, rows = load_lines(args.passlines), load_records(args.records)
    problems = [f"task {r.get('task')} ({r.get('arm')}) names no purpose and is not a control"
                for r in rows if not r.get("control") and not r.get("purpose")]
    problems += [f"task {r.get('task')} ({r.get('arm')}) names no model or battery"
                 for r in rows if not (r.get("model") and r.get("battery"))]
    v = verdict(rows, lines)
    if not v:
        problems.append("no eligible trials, supply paired non-control trials without contamination")
    for model, purposes in v.items():
        for purpose, arms in purposes.items():
            if not arms:
                problems.append(f"`{purpose}` on {model} has trials only in the `without` arm")
            problems += [f"`{purpose}` ({arm}, {model}): {f['why']}" for arm, f in arms.items() if "why" in f]

    def passes(purpose):
        found = [arms for purposes in v.values() for p, arms in purposes.items() if p == purpose]
        return all(arms and all(f["pass"] for f in arms.values()) for arms in found)
    measured = {p for purposes in v.values() for p in purposes}
    failed = []
    for purpose in args.require or []:
        if purpose not in measured:
            problems.append(f"no trials measure `{purpose}`")
        elif not passes(purpose):
            failed.append(purpose)
    if args.require_all:
        failed += [p for p in measured if not passes(p)]
    if args.json:
        print(json.dumps({"verdict": v, "problems": problems, "failed": sorted(set(failed))}, indent=1))
    else:
        for model, purposes in v.items():
            for purpose, arms in purposes.items():
                for arm, f in arms.items():
                    state = "pass" if f["pass"] else "fail"
                    detail = f.get("why") or (
                        f"{f['correct_pct']}% correct vs {f['without_correct_pct']}% ({f['gain_points']:+} pts), "
                        f"tokens {show_cut(f['token_cut_pct'])} cut, calls {show_cut(f['call_cut_pct'])} cut, "
                        f"read {show_cut(f['read_cut_pct'])} cut; chosen {f['chosen_pct']}% (line "
                        f"{lines['chosen_pct']:g}%, {'met' if f['chosen_met'] else 'short'}); headroom "
                        f"{f['headroom_points']} pts; {f['tasks']} task(s), {f['trials']} trial(s)")
                    print(f"{model:18} {purpose:14} {arm:8} {state}  {detail}")
        for line in problems:
            print(f"answer_eval: {line}", file=sys.stderr)
        if failed:
            print(f"answer_eval: required and not passing: {', '.join(sorted(set(failed)))}", file=sys.stderr)
    return 1 if problems or failed else 0


# ---------- the battery lint ----------
def check_tasks(battery: dict, corpus: Path) -> list[str]:
    """Every finding that makes the battery untrustworthy, one line each."""
    corpus = corpus.resolve()
    out, ids = [], set()
    # A task is held to what the tool is for only through the battery's declared purposes, so a
    # battery that declares none would let every task through unchecked.
    purposes = battery.get("purposes")
    if not (isinstance(purposes, list) and purposes and all(isinstance(p, str) and p for p in purposes)):
        out.append("battery: must declare its `purposes`, a list of the tool's stated purposes that "
                   "every task other than a control names in `purpose`")
        purposes = []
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
        if purposes and not t.get("control") and t.get("purpose") not in purposes:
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
        each = key.get("each")
        if each is not None:
            if not (isinstance(each, list) and each and all(isinstance(r, str) for r in each)):
                out.append(f"{where}: `key.each` must be a list of the corpus's repo folders")
            else:
                out += [f"{where}: `key.each` names {r}, which no key item is under"
                        for r in each if not any(str(i).startswith(r + "/") for i in items)]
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
            # A folder is a fair answer where the question asks where something lives.
            if key.get("match", "path") == "path" and not (
                    (corpus / str(item)).resolve().is_relative_to(corpus) and (corpus / str(item)).exists()):
                out.append(f"{where}: key item {item!r} is not a file in the corpus (nor a folder)")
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
    if match == "path":
        missing = [i for i in key["items"] if normal(i, match) not in files]
    else:
        text = "\n".join(lines)
        missing = [i for i in key["items"] if not item_re(i, match).search(text)]
    return key_shown(key, missing)


def key_shown(key: dict, missing: list[str]) -> tuple[bool, str]:
    """Whether an output shows the key: every item, or for `covers` at least `min` of them, and for a
    key across repos (`each`) at least one item from every repo."""
    found = [i for i in key["items"] if i not in missing]
    absent = [r for r in key.get("each") or [] if not any(i.startswith(r + "/") for i in found)]
    if absent:
        return False, f"no item from {', '.join(absent)}; missing {', '.join(missing)}"
    if not missing:
        return True, "all found"
    if key["type"] == "covers":
        have, need = len(key["items"]) - len(missing), int(key["min"])
        return have >= need, (f"{have} of {len(key['items'])} found, {need} needed; "
                              f"missing {', '.join(missing)}")
    return False, "missing " + ", ".join(missing)


ID_KEYS = {"path", "file", "id", "name", "qualname", "symbol", "target", "source", "importer",
           "location"}


def id_text(obj) -> str:
    """The identifying fields of a tool's JSON (paths, ids, names), one per line: what a hit is,
    never its snippet, so a key named only in passing text does not count as found."""
    out = []

    def walk(o) -> None:
        if isinstance(o, dict):
            for k, v in o.items():
                if k == "skipped":
                    continue  # diagnostics never establish that the tool returned an answer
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
    """First result position meeting the same coverage and per-repo rules as the grader."""
    try:
        results = json.loads(stdout).get("results")
    except (ValueError, AttributeError):
        return None
    if not isinstance(results, list) or task["key"]["type"] == "none":
        return None
    match = task["key"].get("match", "path")
    pending = {item: item_re(item, match) for item in task["key"]["items"]}
    for pos, hit in enumerate(results, 1):
        text = id_text(hit)
        found = [item for item, pat in pending.items() if pat.search(text)]
        for item in found:
            del pending[item]
        if found and key_shown(task["key"], list(pending))[0]:
            return pos
    return None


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
        payload = json.loads(stdout)
        text = id_text(payload)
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
            if not isinstance(results, list):
                return False, "negative cases require a results list"
            searched = (payload.get("scope") or {}).get("searched", [])
            rungs = [s.get("rung") for s in searched]
        except (ValueError, AttributeError, TypeError):
            return False, "tool output is not the JSON object a search returns"
        # A `none` task asks for an implementation. Notes that only mention the thing are the
        # near-miss the agent must judge, so only the code lane's rung decides; with no code lane,
        # every lane does.
        code = [s.get("rung") for s in searched if s.get("lane") == "code"]
        deciding = code if code else rungs
        weak = all(rung == "any-term" for rung in deciding) if deciding else results == []
        return results == [] or weak, (f"{len(results or [])} result(s), rungs "
                                       + ", ".join(str(rung or "-") for rung in rungs))
    try:
        payload = json.loads(stdout)
    except ValueError:
        return False, "invalid JSON from tool, check its --json output"
    if isinstance(payload, dict) and "results" in payload and not isinstance(payload["results"], list):
        return False, "expected a results list"
    text = id_text(payload)
    missing = [i for i in key["items"] if not item_re(i, key.get("match", "path")).search(text)]
    return key_shown(key, missing)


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
        copy_corpus(corpus, root)
        for step in tool_spec.get("setup") or []:
            r = procguard.run([*tool, *step], timeout=TOOL_TIMEOUT, cwd=root, env=env,
                              capture_output=True, text=True)
            if r.returncode != 0:
                why = (r.stderr.strip().splitlines() or [f"exit {r.returncode}"])[-1]
                raise RuntimeError(f"tool setup `{' '.join(step)}` failed: {why}")
        for t in battery["tasks"]:
            started = time.perf_counter()
            tool_ok, tool_why, size = tool_arm(t, tool, root, env)
            size["tool_seconds"] = round(time.perf_counter() - started, 6)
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
    sub = ap.add_subparsers(dest="cmd", required=True, metavar="{check-tasks,grade,oracle,verdict}")
    for name, text in (("check-tasks", "lint one or more batteries"), ("grade", "grade one answer"),
                       ("oracle", "check every task is answerable by the tool and by grep")):
        p = sub.add_parser(name, help=text, description=text)
        p.add_argument("battery", type=Path, nargs="+" if name == "check-tasks" else None)
        p.add_argument("--json", action="store_true", help="print JSON instead of text")
        if name == "grade":
            p.add_argument("--task", required=True, help="the task id")
            p.add_argument("--answer", type=Path, metavar="FILE",
                           help="the agent's answer (default: stdin)")
    p = sub.add_parser("verdict", help="pass or fail per purpose against pass lines",
                       description="pass or fail per purpose and tool arm, from answer_run records")
    p.add_argument("records", type=Path, nargs="+", help="run records, or folders of them")
    p.add_argument("--passlines", type=Path, required=True,
                   help="JSON with gain_points, cost_cut_pct and chosen_pct")
    p.add_argument("--require", action="append", metavar="PURPOSE", help="exit 1 unless it passes")
    p.add_argument("--require-all", action="store_true", help="exit 1 unless every purpose passes")
    p.add_argument("--json", action="store_true", help="print JSON instead of text")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "verdict":
            return verdict_main(args)
        if args.cmd == "check-tasks":   # every battery is linted, each named, before the exit
            report = {}
            for path in args.battery:
                battery, corpus = load(path)
                report[str(path)] = {"tasks": len(battery["tasks"]), "findings": check_tasks(battery, corpus)}
            if args.json:
                print(json.dumps(report if len(args.battery) > 1 else next(iter(report.values())), indent=1))
            else:
                for path, r in report.items():
                    print("\n".join(f"{path}: {f}" for f in r["findings"])
                          or f"{path}: {r['tasks']} task(s), no findings")
            return 1 if any(r["findings"] for r in report.values()) else 0
        battery, corpus = load(args.battery)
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
        print(f"{len(rows) - len(bad)} of {len(rows)} task(s) passed applicable checks; of "
              f"{gate['ranked']} ranked, key at 1: {gate['hit_at_1']}, within 3: "
              f"{gate['hit_at_3']}; tool output {gate['bytes']} bytes in all")
    for r in bad:
        arms = [a for a in ("tool", "grep") if r[a] is False]
        print(f"answer_eval: task {r['task']} is not answerable by {' or '.join(arms)}",
              file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    if sys.platform == "win32":
        for stream in (sys.stdout, sys.stderr):
            stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
