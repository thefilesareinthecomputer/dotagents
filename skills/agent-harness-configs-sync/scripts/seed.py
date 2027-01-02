#!/usr/bin/env python3
"""seed: plan and apply one harness's station seeds from its .<harness>/seed.json.

Each row of that file names an element, one of the six shapes defined in
docs/harnesses/SEEDING-SHAPES.md and the station path, and the dispatcher does what the
shape says: NATIVE reports the path the harness reads, POINTER writes a small
file only when it is absent, LINK runs sync-skills.sh, COPY diffs then copies,
FRAGMENT merges the named keys into a station-owned file and N/A prints the
reason. A harness whose binary and config home are both missing is reported as
not installed and skipped, so `--harness all` seeds whatever the station has.
Nothing is written without `apply`, and a FRAGMENT write is verified by
re-reading the file before it lands.

Commands
  plan   --harness H|all [--home DIR] [--element E ...] [--key K ...] [--check]   show every change the station needs
  apply  --harness H|all [--home DIR] [--element E ...] [--key K ...]   write the plan

plan --check prints the same plan, then exits 1 when the station needs any action (a
row to write, a pointer to reconcile, a link to make, a hook to install or remove, a
missing prerequisite), 0 when it needs none, and 3 on an error.

--element takes a row, --key narrows a FRAGMENT row to named keys. A JSON
object or list value is written whole and the plan names the station-only
entries that drops, except that a permissions deny list is always the union.
An existing file is kept once as <name>.seed-bak, a symlinked file is written
through to its target, and apply shows the diff it writes. --home DIR stands in
for the user's home (tests and dry runs), --repo DIR for this repository,
--force seeds one harness the station does not seem to have. Stdlib only.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import harness_probe  # noqa: E402

REPO = Path(os.environ.get("AGENTS_REPO") or Path(__file__).resolve().parents[3])
SHAPES = {"NATIVE", "POINTER", "LINK", "COPY", "FRAGMENT", "N/A"}
FORMATS = {"json", "json-flat", "toml", "yaml-flat", "profile", "json-entries"}
KEY_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_-]*(?:\.[A-Za-z0-9_][A-Za-z0-9_-]*)*")
PROFILE_KEY_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
# A shell alias a profile row seeds: a plain name, and a command line of one program, flags and
# single-quoted arguments. Nothing the shell would expand or chain (`$`, a backtick, a double
# quote, a backslash, `;`, `&`, `|`, a redirect, a newline, a bare parenthesis) fits, so the line
# can only run the one program it names with the flags it shows.
ALIAS_NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_-]*")
# Word by word: a program with no `=` (so no variable is set in front of it), then words of plain
# characters, each optionally ending in one single-quoted part. A parenthesis fits only inside single
# quotes, where the shell reads nothing: a bare one could be a zsh glob qualifier that runs code.
_ALIAS_WORD = r"[A-Za-z0-9_./:,=-]*(?:'[A-Za-z0-9_./:,=() -]*')?"
ALIAS_VALUE_RE = re.compile(r"[A-Za-z0-9_./-]+(?: (?=[^ ])" + _ALIAS_WORD + r")*")
BACKUP_SUFFIX = ".seed-bak"
WHICH = shutil.which


class SeedError(Exception):
    pass


# --- the table ---------------------------------------------------------------

# Harnesses whose root dot-folder slug differs from f".{harness}".
DOT_DIRS = {"claude-code": ".claude"}


def dot_dir(repo: Path, harness: str) -> Path:
    """Return the root dot-folder path for a harness (e.g. .claude for claude-code)."""
    return repo / DOT_DIRS.get(harness, f".{harness}")


def load_table(repo: Path, harness: str) -> list[dict]:
    p = dot_dir(repo, harness) / "seed.json"
    if not p.is_file():
        return []
    data = json.loads(p.read_text(encoding="utf-8"))
    if data.get("schema") != 1 or data.get("harness") != harness or not isinstance(data.get("rows"), list):
        raise SeedError(f"{p}: schema 1 for harness {harness} with a rows list expected")
    for i, r in enumerate(data["rows"]):
        where = f"{p}: row {i}"
        if not isinstance(r, dict) or not r.get("element") or r.get("shape") not in SHAPES:
            raise SeedError(f"{where} needs an element and one of the six shapes")
        if r["shape"] != "N/A" and not r.get("path"):
            raise SeedError(f"{where} needs a station path")
        if r.get("path") and (not r["path"].startswith("~/") or ".." in Path(r["path"]).parts):
            raise SeedError(f"{where} station path must be portable (~/...) with no ..")
        for k in ("source", "target", "links_to"):
            if r.get(k) and (os.path.isabs(r[k]) or ".." in Path(r[k]).parts):
                raise SeedError(f"{where} {k} must be a repo-relative path with no ..")
        if r.get("links_to") and (r["shape"] != "POINTER" or not (repo / r["links_to"]).is_file()):
            raise SeedError(f"{where} links_to belongs on a POINTER row and names a file in this repo")
        if r["shape"] == "FRAGMENT" and not r.get("via"):
            if r.get("format") not in FORMATS or r["format"] == "json-entries":
                raise SeedError(f"{where} fragment needs format json, json-flat, toml, yaml-flat or profile")
            keys = r.get("keys")
            aliases = r.get("aliases")
            if aliases is not None and not (
                    r["format"] == "profile" and isinstance(aliases, dict) and aliases
                    and all(isinstance(k, str) and ALIAS_NAME_RE.fullmatch(k) and isinstance(v, str)
                            and ALIAS_VALUE_RE.fullmatch(v) and v.strip() for k, v in aliases.items())):
                raise SeedError(f"{where} aliases belong on a profile fragment: a dict of a plain name to one command line "
                                "of words, flags and single-quoted arguments, with nothing the shell expands or chains")
            if isinstance(keys, dict):
                names = list(keys)
            elif isinstance(keys, list) and r.get("source"):
                names = keys
            elif keys is None and aliases:
                names = []
            else:
                raise SeedError(f"{where} fragment needs keys (a dict of values, or a list read from source)")
            bad = [k for k in names if not KEY_RE.fullmatch(k)]
            if bad or not (names or aliases):
                raise SeedError(f"{where} fragment key names are dotted identifiers: {bad or 'none given'}")
            if r["format"] in ("yaml-flat", "profile") and any("." in k for k in names):
                raise SeedError(f"{where} {r['format']} keys are flat, no dots")
            if r["format"] == "profile" and not all(PROFILE_KEY_RE.fullmatch(k) for k in names):
                raise SeedError(f"{where} profile keys are shell variable names")
        retired = r.get("retired_rules")
        if retired is not None and not (
                r["shape"] == "FRAGMENT" and r.get("format") == "json" and isinstance(retired, dict) and retired
                and set(retired) <= {"deny", "ask"}
                and all(isinstance(v, list) and v and all(isinstance(e, str) and e for e in v)
                        for v in retired.values())):
            raise SeedError(f"{where} retired_rules is a json FRAGMENT's {{\"deny\": [...], \"ask\": [...]}} "
                            "of rule strings the seed no longer carries")
        if r["shape"] == "POINTER" and not (r.get("source") or r.get("format") == "json-entries"):
            raise SeedError(f"{where} pointer needs a source file or format json-entries with a target")
        if r["shape"] == "COPY" and not (r.get("source") or r.get("via")):
            raise SeedError(f"{where} copy needs a source file")
        if r.get("mode") is not None and not (r["shape"] == "COPY" and re.fullmatch(r"0?[0-7]{3}", str(r["mode"]))
                                               and not int(str(r["mode"]), 8) & 0o022):
            raise SeedError(f"{where} mode is an octal string such as \"0755\", on a COPY row only, "
                            "never group- or other-writable")
        for k in ("source",):
            if r.get(k) and not (repo / r[k]).is_file():
                raise SeedError(f"{where} names a missing seed file {r[k]}")
    return data["rows"]


def probe_row(harness: str) -> harness_probe.Row | None:
    return next((r for r in harness_probe.ROWS if r.harness == harness), None)


def detected(row: harness_probe.Row, home: Path) -> tuple[bool, str]:
    """A harness counts as present when its binary is on PATH or its config
    home exists; the version is for the report only."""
    exe = WHICH(row.binary)
    cfg = home / row.config_home
    version = harness_probe.version_of(row.binary) if exe else "not installed"
    return bool(exe) or cfg.is_dir(), version


def expand(path_str: str, home: Path) -> Path:
    return Path(path_str.replace("~", str(home), 1)) if path_str.startswith("~") else Path(path_str)


def tilde(path: Path) -> str:
    """A path for a message: under the home folder it is written ~/..., which is shorter and
    names no account."""
    home = Path.home()
    try:
        return "~/" + str(path.expanduser().relative_to(home)) if path.expanduser() != home else "~"
    except ValueError:
        return str(path)


def expand_values(v, home: Path):
    """A FRAGMENT value written as "~/..." lands as the station's absolute path,
    so a spec can seed a home-relative path without naming any machine."""
    if isinstance(v, str) and v.startswith("~/"):
        return str(expand(v, home))
    if isinstance(v, dict):
        return {k: expand_values(x, home) for k, x in v.items()}
    if isinstance(v, list):
        return [expand_values(x, home) for x in v]
    return v


# --- literals and merges ------------------------------------------------------

def toml_literal(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, str):
        return json.dumps(v)
    raise SeedError(f"toml fragment values are scalars, not {type(v).__name__}")


def yaml_literal(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9_./:-]+", v) and v.lower() not in ("true", "false", "null", "yes", "no"):
        return v
    if isinstance(v, str):
        return json.dumps(v)
    raise SeedError(f"yaml fragment values are scalars, not {type(v).__name__}")


def profile_literal(v) -> str:
    s = str(v).lower() if isinstance(v, bool) else str(v)
    if not re.fullmatch(r"[A-Za-z0-9_./:-]*", s):
        raise SeedError(f"profile fragment value {s!r} needs quoting; seed a plain token")
    return s


def get_path(d: dict, dotted: str):
    cur = d
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None, False
        cur = cur[part]
    return cur, True


def set_path(d: dict, dotted: str, value) -> None:
    parts = dotted.split(".")
    cur = d
    for part in parts[:-1]:
        if not isinstance(cur.get(part), dict):
            cur[part] = {}
        cur = cur[part]
    cur[parts[-1]] = value


def json_style(text: str) -> tuple[str, str]:
    """The indent unit and line ending the station file already uses, so a
    one-key merge does not rewrite every line."""
    m = re.search(r"^([ \t]+)\S", text, re.M)
    indent = m.group(1) if m else "  "
    return indent, ("\n" if text.endswith("\n") or not text.strip() else "")


def describe(v) -> str:
    if isinstance(v, dict):
        return f"object of {len(v)} keys"
    if isinstance(v, list):
        return f"list of {len(v)}"
    return json.dumps(v)


def station_only(cur, new) -> list[str]:
    """Entries the station holds inside an object or list value that the seed
    value lacks, so the plan names what a whole-value write would drop."""
    if isinstance(cur, dict) and isinstance(new, dict):
        out = [k for k in cur if k not in new]
        for k in cur:
            if k in new:
                out += [f"{k}.{d}" for d in station_only(cur[k], new[k])]
        return out
    if isinstance(cur, list) and isinstance(new, list):
        return [json.dumps(x) for x in cur if x not in new]
    return []


def keep_denies(k: str, cur, new):
    """A seed never removes a restriction the station added: `permissions.deny`
    and `permissions.ask` are written as the union, a seed without the list
    counting as empty (invariant: widening keys move only tighter)."""
    if k.split(".")[-1] == "permissions" and isinstance(cur, dict) and isinstance(new, dict):
        new = dict(new)
        for lst in ("deny", "ask"):
            if isinstance(cur.get(lst), list):
                mine = new.get(lst) if isinstance(new.get(lst), list) else []
                new[lst] = mine + [d for d in cur[lst] if d not in mine]
    return new


def merge_json(text: str, keys: dict, flat: bool = False) -> tuple[str, list[str]]:
    """Dotted keys are paths into nested objects unless `flat`, where each key
    is one literal top-level name (VS Code's settings.json). An object or list
    value is written whole, with the station-only entries it drops named in
    the change line; deny lists are unioned, never shortened."""
    doc = json.loads(text) if text.strip() else {}
    if not isinstance(doc, dict):
        raise SeedError("the station file is not a JSON object")
    changes = []
    for k, v in keys.items():
        cur, present = (doc.get(k), k in doc) if flat else get_path(doc, k)
        if present:
            v = keep_denies(k, cur, v)
        if present and cur == v:
            continue
        line = f"{k} = {describe(v)}" + ("" if not present else f" (was {describe(cur)})")
        drops = station_only(cur, v) if present else []
        if drops:
            line += "; drops station-only " + ", ".join(drops)
        changes.append(line)
        if flat:
            doc[k] = v
        else:
            set_path(doc, k, v)
    indent, nl = json_style(text)
    return json.dumps(doc, indent=indent) + nl, changes


def merge_json_flat(text: str, keys: dict) -> tuple[str, list[str]]:
    return merge_json(text, keys, flat=True)


def merge_json_entries(text: str, target: str) -> tuple[str, list[str]]:
    """Antigravity's pointer file: an `entries` list of {"path": ...}; ours is
    added when no entry already names the target."""
    doc = json.loads(text) if text.strip() else {}
    if not isinstance(doc, dict):
        raise SeedError("the station file is not a JSON object")
    entries = doc.get("entries")
    if entries is None:
        entries = doc["entries"] = []
    if not isinstance(entries, list):
        raise SeedError("entries is not a list")
    if any(isinstance(e, dict) and e.get("path") == target for e in entries):
        return text, []
    entries.append({"path": target})
    return json.dumps(doc, indent=2) + "\n", [f"entries += {target}"]


def _header_re(table: str) -> re.Pattern:
    return re.compile(r"^\s*\[\s*" + re.escape(table) + r"\s*\]\s*(#.*)?$")


def merge_toml(text: str, keys: dict) -> tuple[str, list[str]]:
    try:
        before = harness_probe.toml_loads(text)
    except ValueError as e:
        raise SeedError(f"the station config.toml does not parse: {e}")
    lines = text.splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    changes = []
    any_header = re.compile(r"^\s*\[")
    for k, v in keys.items():
        cur, present = get_path(before, k)
        if present and cur == v:
            continue
        changes.append(f"{k} = {toml_literal(v)}" + ("" if not present else f" (was {toml_literal(cur) if isinstance(cur, (bool, int, float, str)) else '...'})"))
        table, _, leaf = k.rpartition(".")
        if not table:
            raise SeedError(f"toml fragment keys live in a table: {k}")
        hdr = _header_re(table)
        key_in = re.compile(r"^\s*" + re.escape(leaf) + r"\s*=")
        dotted = re.compile(r"^\s*" + re.escape(k) + r"\s*=")
        start = next((i for i, l in enumerate(lines) if hdr.match(l)), None)
        if start is not None:
            end = next((i for i in range(start + 1, len(lines)) if any_header.match(lines[i])), len(lines))
            hit = next((i for i in range(start + 1, end) if key_in.match(lines[i])), None)
            if hit is not None:
                lines[hit] = f"{leaf} = {toml_literal(v)}\n"
            else:
                lines.insert(start + 1, f"{leaf} = {toml_literal(v)}\n")
            continue
        first_header = next((i for i, l in enumerate(lines) if any_header.match(l)), len(lines))
        root_dotted = [i for i in range(first_header) if re.match(r"^\s*" + re.escape(table) + r"\.", lines[i])]
        hit = next((i for i in range(first_header) if dotted.match(lines[i])), None)
        if hit is not None:
            lines[hit] = f"{k} = {toml_literal(v)}\n"
        elif root_dotted:
            lines.insert(root_dotted[-1] + 1, f"{k} = {toml_literal(v)}\n")
        else:
            if lines and lines[-1].strip():
                lines.append("\n")
            lines.append(f"[{table}]\n{leaf} = {toml_literal(v)}\n")
    out = "".join(lines)
    try:
        after = harness_probe.toml_loads(out)
    except ValueError as e:
        raise SeedError(f"the merged config.toml would not parse, nothing written: {e}")
    for k, v in keys.items():
        got, present = get_path(after, k)
        if not present or got != v:
            raise SeedError(f"the merged config.toml does not read {k} = {toml_literal(v)}, nothing written")
    return out, changes


def merge_yaml_flat(text: str, keys: dict) -> tuple[str, list[str]]:
    """Top-level `KEY: value` lines only (goose's config.yaml). The last
    occurrence of a key wins in YAML, so every duplicate is folded into one."""
    lines = text.splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    changes = []
    for k, v in keys.items():
        pat = re.compile(r"^" + re.escape(k) + r":\s*(.*?)\s*$")
        hits = [i for i, l in enumerate(lines) if pat.match(l)]
        want = yaml_literal(v)
        current = pat.match(lines[hits[-1]]).group(1) if hits else None
        if hits and current == want and len(hits) == 1:
            continue
        changes.append(f"{k}: {want}" + (f" (was {current})" if current is not None else ""))
        if hits:
            lines[hits[0]] = f"{k}: {want}\n"
            for i in reversed(hits[1:]):
                del lines[i]
        else:
            lines.append(f"{k}: {want}\n")
    out = "".join(lines)
    for k, v in keys.items():
        found = re.findall(r"^" + re.escape(k) + r":\s*(.*?)\s*$", out, re.M)
        if found[-1:] != [yaml_literal(v)]:
            raise SeedError(f"the merged yaml does not read {k}: {yaml_literal(v)}, nothing written")
    return out, changes


def merge_profile(text: str, keys: dict) -> tuple[str, list[str]]:
    """`export KEY=value` lines in a shell rc file; one line per key."""
    lines = text.splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    changes = []
    for k, v in keys.items():
        pat = re.compile(r"^\s*export\s+" + re.escape(k) + r"=(\S*)\s*$")
        hits = [i for i, l in enumerate(lines) if pat.match(l)]
        want = profile_literal(v)
        current = pat.match(lines[hits[-1]]).group(1) if hits else None
        if hits and current == want and len(hits) == 1:
            continue
        changes.append(f"export {k}={want}" + (f" (was {current})" if current is not None else ""))
        if hits:
            lines[hits[0]] = f"export {k}={want}\n"
            for i in reversed(hits[1:]):
                del lines[i]
        else:
            lines.append(f"export {k}={want}\n")
    return "".join(lines), changes


def merge_aliases(text: str, aliases: dict) -> tuple[str, list[str]]:
    """`alias NAME="command line"` lines in a shell rc file; one line per name, replaced in the
    first one's place. The value is validated when the table loads (ALIAS_VALUE_RE)."""
    lines = text.splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    changes = []
    for name, value in aliases.items():
        pat = re.compile(r"^\s*alias\s+" + re.escape(name) + r"=")
        hits = [i for i, l in enumerate(lines) if pat.match(l)]
        want = f'alias {name}="{value}"'
        if len(hits) == 1 and lines[hits[0]].strip() == want:
            continue
        changes.append(want)
        if hits:
            lines[hits[0]] = want + "\n"
            for i in reversed(hits[1:]):
                del lines[i]
        else:
            lines.append(want + "\n")
    return "".join(lines), changes


MERGERS = {"json": merge_json, "json-flat": merge_json_flat, "toml": merge_toml,
           "yaml-flat": merge_yaml_flat, "profile": merge_profile}


def fragment_keys(row: dict, repo: Path) -> dict:
    keys = row.get("keys") or {}        # a profile row may hold aliases only
    if isinstance(keys, dict):
        return keys
    src = json.loads((repo / row["source"]).read_text(encoding="utf-8"))
    out = {}
    for k in keys:
        v, present = get_path(src, k)
        if not present:
            raise SeedError(f"{row['source']} has no key {k}")
        out[k] = v
    return out


# --- the verbs ---------------------------------------------------------------

def read_text(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""


def write_target(path: Path, home: Path) -> Path:
    """The file a write lands in: the path itself, or a symlink's target when
    that target is a real file under the home. A dangling or looping link, or
    a target outside the home, is refused rather than created."""
    if not path.is_symlink():
        return path
    try:
        target = path.resolve(strict=True)
    except (OSError, RuntimeError) as e:
        raise SeedError(f"{path} is a symlink that does not resolve ({e.__class__.__name__}); fix the link first")
    if home.resolve() not in target.parents:
        raise SeedError(f"{path} links outside the home, to {target}; not written")
    return target


def write_text_atomic(path: Path, text: str, home: Path, mode: int | None = None) -> str:
    """Write through a symlink to its target (a dotfiles-managed ~/.zshrc stays
    managed), keep one rolling backup of an existing file, and swap in a temp
    file created in the target's folder with an unguessable name. Returns a
    note for the report."""
    target = write_target(path, home)
    note = f" (through the symlink, into {target})" if target != path else ""
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        bak = target.with_name(target.name + BACKUP_SUFFIX)
        if bak.is_symlink():
            bak.unlink()
        shutil.copy2(target, bak)
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".seed-tmp")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    if target.exists():
        shutil.copymode(target, tmp)
    if mode is not None:
        os.chmod(tmp, mode)
    os.replace(tmp, target)
    return note


def udiff(before: str, after: str, label: str) -> str:
    d = "".join(difflib.unified_diff(before.splitlines(True), after.splitlines(True),
                                     f"{label} (station)", f"{label} (seeded)"))
    return d if not d or d.endswith("\n") else d + "\n"


def codex_role(source: Path, repo: Path) -> tuple[str, str]:
    """Use the shared frontmatter reader. Codex inherits the parent's model and permissions."""
    from sync_antigravity_agents import parse_frontmatter, SyncError

    if source.is_symlink() or not source.is_file():
        raise SeedError(f"{source}: restore a regular agent definition")
    try:
        meta, body = parse_frontmatter(source.read_text(encoding="utf-8"), source)
    except SyncError as exc:
        raise SeedError(str(exc)) from exc
    name, description = meta.get("name"), meta.get("description")
    if name != source.stem or not re.fullmatch(r"[a-z][a-z0-9_-]*", source.stem):
        raise SeedError(f"{source}: use a lowercase name matching the file stem")
    if not isinstance(description, str) or not description.strip() or not body.strip():
        raise SeedError(f"{source}: supply a description and role instructions")
    if set(meta) - {"name", "description", "model", "tools", "effort", "maxTurns", "skills"}:
        raise SeedError(f"{source}: review unsupported agent fields before seeding Codex")
    name = "general" if name == "worker" else name
    if name in {"explorer", "default"}:
        raise SeedError(f"{source}: choose a name that preserves the built-in role")
    tools = meta.get("tools")
    if isinstance(tools, str):
        tools = [t.strip() for t in tools.split(",")]
    supported = {"Read", "Grep", "Glob", "Write", "Edit", "Bash", "WebSearch", "WebFetch"}
    if not isinstance(tools, list) or not tools or set(tools) - supported:
        raise SeedError(f"{source}: check the tool list before translating this role")
    guidance = [
        "Use only the assigned operations, within the parent session's permissions. Do not delegate.",
        "Role limits are instructions, not a separate sandbox. If a task needs enforced isolation, stop and report it.",
        "Allowed operations: " + ", ".join(tools) + ". Use Codex equivalents. Read, Grep and Glob allow read-only file inspection.",
    ]
    if "WebSearch" not in tools and "WebFetch" not in tools:
        guidance.append("Do not use web or network tools.")
    if "Bash" not in tools:
        guidance.append("Use a shell only for read-only inspection of the assigned files when no native reader is available.")
    if "maxTurns" in meta:
        limit = str(meta["maxTurns"])
        if not re.fullmatch(r"[1-9][0-9]*", limit):
            raise SeedError(f"{source}: maxTurns must be positive")
        guidance.append(f"Stop after at most {limit} turns. This is a role instruction.")
    skills = meta.get("skills", [])
    if not isinstance(skills, list):
        raise SeedError(f"{source}: use a list of required skills")
    for skill in skills:
        if not re.fullmatch(r"[a-z][a-z0-9-]*", skill) or not (repo / "skills" / skill / "SKILL.md").is_file():
            raise SeedError(f"{source}: restore the referenced skill before seeding")
        guidance.append(f"Before starting, read ~/.agents/skills/{skill}/SKILL.md as the role's required guidance. "
                        "If unavailable, stop and report the missing skill.")
    if name == "general":
        description = "Shared worker role in Codex. " + description
    if name in {"reader", "researcher"}:
        description += " Codex inherits parent permissions. Use the standalone fallback if hard tool isolation is required."
    values = {"name": name, "description": description,
              "developer_instructions": "\n".join(guidance) + "\n\n" + body.strip()}
    if "effort" in meta:
        if meta["effort"] not in ("low", "medium", "high", "xhigh"):
            raise SeedError(f"{source}: unsupported reasoning effort")
        values["model_reasoning_effort"] = meta["effort"]
    text = "".join(f"{k} = {json.dumps(v, ensure_ascii=False)}\n" for k, v in values.items())
    text += "\n[features]\napps = false\nplugins = false\nmemories = false\nrequest_permissions_tool = false\n"
    return name, text


def plan_codex_roles(repo: Path, folder: Path, out: dict) -> None:
    """Check the full batch before any writes. Keep local definitions and manual edits intact."""
    if folder.parent.is_symlink() or folder.is_symlink() or (folder.exists() and not folder.is_dir()):
        raise SeedError("restore ordinary ~/.codex and agents directories before seeding")
    sources = repo / "agents"
    if sources.is_symlink() or not sources.is_dir():
        raise SeedError("restore the shared agents folder before seeding")
    marker = "# Generated by the Codex station seed, sha256 "
    desired = {}
    for source in sorted(sources.glob("*.md")):
        name, body = codex_role(source, repo)
        if name in desired:
            raise SeedError(f"duplicate Codex role {name}. Resolve the shared names first")
        desired[name] = marker + hashlib.sha256(body.encode()).hexdigest() + "\n" + body
    if not desired:
        raise SeedError("no shared agents found. Restore agents/*.md first")
    for name, expected in desired.items():
        target = folder / f"{name}.toml"
        if target.is_symlink() or (target.exists() and (not target.is_file() or target.stat().st_nlink != 1)):
            raise SeedError(f"unsafe role path {target.name}. Move the link or special file before seeding")
        if target.exists():
            backup = target.with_name(target.name + BACKUP_SUFFIX)
            if backup.is_symlink() or (backup.exists() and (not backup.is_file() or backup.stat().st_nlink != 1)):
                raise SeedError(f"unsafe role backup {backup.name}. Move the link or special file before seeding")
            current = target.read_text(encoding="utf-8")
            header, _, body = current.partition("\n")
            if header != marker + hashlib.sha256(body.encode()).hexdigest():
                raise SeedError(f"preserving local role {target.name}. Review it before seeding")
            if current == expected:
                continue
            out["diff"] += udiff(current, expected, target.name)
        out["lines"].append(f"seed {target.name} from shared agent instructions")
        out["writes"].append((target, expected, 0o600))
    for target in sorted(folder.glob("*.toml")):
        if target.is_symlink() or not target.is_file() or target.stem in desired:
            continue
        text = target.read_text(encoding="utf-8")
        if text.startswith(marker):
            raise SeedError(f"retired role {target.name}. Review and remove it before reseeding")
        # Codex uses the name field, even if the station file has a different stem.
        try:
            import tomllib
            local = tomllib.loads(text).get("name")
        except ImportError:
            raise SeedError("use Python 3.11 or newer to check locally defined Codex roles") from None
        except ValueError:
            raise SeedError(f"invalid local role {target.name}. Fix its TOML before seeding") from None
        if isinstance(local, str) and local in desired:
            raise SeedError(f"role {local} is also defined in {target.name}. Resolve the conflict before seeding")
    if not out["writes"]:
        out["lines"].append(f"{len(desired)} native Codex roles in parity")


def plan_row(row: dict, home: Path, repo: Path, harness: str, write: bool, only_keys: list[str] = ()) -> dict:
    """One row's plan: {"verb", "element", "lines": [...], "diff": str, "writes": [(path, text)]}.
    `write` only matters for the two verbs that call another script; `only_keys`
    narrows a FRAGMENT row to the keys named."""
    shape, element = row["shape"], row["element"]
    out = {"verb": shape.lower(), "element": element, "lines": [], "diff": "", "writes": [], "via": None,
           "summarize": False, "action": False}
    path = expand(row["path"], home) if row.get("path") else None
    label = row.get("path", "")
    if path is not None and shape == "POINTER" and row.get("links_to") and path.is_symlink() \
            and path.is_file() and path.resolve() == (repo / row["links_to"]).resolve():
        # The station links straight to the file the pointer would only name: the row is satisfied.
        out["lines"].append(f"{label}: links to {row['links_to']} in this repo; nothing to do")
        return out
    if path is not None and shape in ("POINTER", "COPY", "FRAGMENT") and path.is_symlink():
        out["lines"].append(f"{label} is a symlink; writes go through it, into {write_target(path, home)}")

    if shape == "N/A":
        out["lines"].append(row.get("note", "does not port to this harness"))
    elif shape == "NATIVE":
        out["lines"].append(f"reads {label}; nothing to do")
    elif row.get("via") == "sync-hooks":
        script = repo / "sync-hooks.sh"
        if not script.is_file():
            raise SeedError(f"{script} is missing")
        out["via"] = ["bash", str(script)] + ([] if write else ["--check"]) + ["--home", str(home)]
    elif row.get("via") == "codex-agents":
        if harness != "codex" or shape != "COPY" or path != home / ".codex/agents":
            raise SeedError("use codex-agents only for the Codex agents folder")
        plan_codex_roles(repo, path, out)
    elif row.get("via") == "sync-antigravity-agents":
        script = Path(__file__).resolve().parent / "sync_antigravity_agents.py"
        if not script.is_file():
            raise SeedError(f"{script} is missing")
        out["via"] = [sys.executable, str(script)] + ([] if write else ["--check"]) + [
            "--home", str(home), "--repo", str(repo),
        ]
    elif shape == "LINK":
        script = repo / "sync-skills.sh"
        if not script.is_file():
            raise SeedError(f"{script} is missing")
        if row.get("also"):
            out["element"] = f"{element} (also {', '.join(row['also'])})"
        out["via"] = ["bash", str(script)] + ([] if write else ["--dry-run"])
        out["summarize"] = True
    elif shape == "COPY":
        src = repo / row["source"]
        seed = src.read_text(encoding="utf-8")
        cur = read_text(path)
        mode = int(str(row["mode"]), 8) if row.get("mode") is not None else None
        if not path.exists():
            out["lines"].append(f"{label}: absent, copy {row['source']}")
            out["writes"].append((path, seed, mode))
        elif cur == seed:
            have = path.stat().st_mode & 0o777
            if mode is not None and have != mode:
                out["lines"].append(f"{label}: in parity but mode {have:04o}, seed sets {mode:04o}")
                out["writes"].append((path, seed, mode))
            else:
                out["lines"].append(f"{label}: in parity")
        else:
            out["lines"].append(f"{label}: differs from {row['source']}, seed replaces it")
            out["diff"] = udiff(cur, seed, label)
            out["writes"].append((path, seed, mode))
    elif shape == "POINTER":
        if row.get("format") == "json-entries":
            target = str((repo / row["target"]).resolve())
            cur = read_text(path)
            try:
                merged, changes = merge_json_entries(cur, target)
            except ValueError as e:
                raise SeedError(f"{label} does not parse: {e}")
            if changes:
                out["lines"].append(f"{label}: " + ("absent, write pointer" if not path.exists() else "present without this repo") + f" -> {target}")
                out["diff"] = udiff(cur, merged, label)
                out["writes"].append((path, merged))
            else:
                out["lines"].append(f"{label}: names {target}")
        else:
            seed = (repo / row["source"]).read_text(encoding="utf-8")
            cur = read_text(path)
            if not path.exists():
                out["lines"].append(f"{label}: absent, write {row['source']}")
                out["writes"].append((path, seed))
            elif cur == seed:
                out["lines"].append(f"{label}: matches {row['source']}")
            else:
                out["lines"].append(f"{label}: present and differs from {row['source']}; a pointer is never overwritten, reconcile by hand")
                out["diff"] = udiff(cur, seed, label)
                out["action"] = True    # nothing to write, but the user has work
    elif shape == "FRAGMENT":
        if row.get("if_present") and not path.exists():
            out["lines"].append(f"{label}: not present, skipped (the seed does not create this file)")
            return out
        keys = expand_values(fragment_keys(row, repo), home)
        if only_keys:
            unknown = [k for k in only_keys if k not in keys]
            if unknown:
                raise SeedError(f"{element}: --key names keys this row does not seed: {', '.join(unknown)}")
            keys = {k: v for k, v in keys.items() if k in only_keys}
        cur = read_text(path)
        try:
            merged, changes = MERGERS[row["format"]](cur, keys)
        except ValueError as e:
            raise SeedError(f"{label} does not parse: {e}")
        aliases = {} if only_keys else row.get("aliases") or {}
        if aliases:
            merged, more = merge_aliases(merged, aliases)
            changes += more
        if changes:
            out["lines"].extend(f"{label}: set {c}" for c in changes)
            if row["format"] in ("json", "json-flat"):
                # Only the seeded keys: the rest of a station JSON file can
                # hold an auth cache, and it never belongs in the report.
                flat = row["format"] == "json-flat"
                out["diff"] = udiff(json_subset(cur, keys, flat), json_subset(merged, keys, flat), f"{label} (seeded keys)")
            else:
                out["diff"] = udiff(cur, merged, label)
            out["writes"].append((path, merged))
        else:
            out["lines"].append(f"{label}: {len(keys) + len(aliases)} keys in parity")
        retired = retired_rules_present(row, cur)
        if retired:
            # The deny and ask lists are always a union, so a rule the seed dropped stays on the
            # station; removing one loosens a restriction, which is the user's change to make.
            out["lines"].append(f"{label}: retired rules still present, remove by hand: {', '.join(retired)}")
            out["action"] = True
    return out


def retired_rules_present(row: dict, text: str) -> list[str]:
    """The row's retired deny and ask rules that the station file still holds."""
    retired = row.get("retired_rules") or {}
    if not retired or not text.strip():
        return []
    try:
        perms = (json.loads(text) or {}).get("permissions") or {}
    except (ValueError, AttributeError):
        return []       # the merge above already reported a file that does not parse
    found = []
    for lst, rules in retired.items():
        have = perms.get(lst) if isinstance(perms, dict) else None
        found += [f"{lst} {rule}" for rule in rules if isinstance(have, list) and rule in have]
    return found


def json_subset(text: str, keys: dict, flat: bool) -> str:
    doc = json.loads(text) if text.strip() else {}
    sub = {}
    for k in keys:
        cur, present = (doc.get(k), k in doc) if flat else get_path(doc, k)
        if present:
            sub[k] = cur
    return json.dumps(sub, indent=2) + "\n"


def summarize_links(text: str) -> list[str]:
    """sync-skills.sh prints one line per entry; correct and refreshed links
    are counted, everything else (new links, prunes, kept locals, errors) is
    shown as is."""
    counts: dict[str, int] = {}
    kept = []
    for line in text.splitlines():
        if line.startswith("DRY: ") or line.startswith("== ") or line.startswith("done."):
            continue
        tag = line.split(":", 1)[0].strip()
        if tag in ("link ok", "link (refresh)", "link global", "prune dangling", "skip local"):
            counts[tag] = counts.get(tag, 0) + 1
            if tag not in ("link ok", "link (refresh)"):
                kept.append(line)
        elif line.strip():
            kept.append(line)
    head = ", ".join(f"{n} {t}" for t, n in counts.items()) or "nothing linked"
    return [head] + kept


def run_via(argv: list[str], home: Path) -> tuple[int, str]:
    env = dict(os.environ, HOME=str(home))
    try:
        p = subprocess.run(argv, text=True, capture_output=True, env=env, stdin=subprocess.DEVNULL,
                           timeout=600)
    except subprocess.TimeoutExpired:
        return 1, f"{Path(argv[1] if len(argv) > 1 else argv[0]).name} ran past 600 s and was stopped"
    return p.returncode, (p.stdout + p.stderr)


def prerequisites(home: Path, repo: Path) -> list[tuple[str, bool, str]]:
    """Station steps this seeder never applies, each as (name, in place, what to do).

    A clean seed plan covers only the rows in seed.json. These are the required steps
    outside it, so a station is not reported as set up while one of them is missing.
    Nothing here reads or prints a secret's value.
    """
    out: list[tuple[str, bool, str]] = []
    # The git hooks live in git's global folder; their installer reports any difference. The row
    # is relayed by seed_drift_check.py at 200 characters a line, so it stays short, puts the
    # command whole, and writes the repo in ~/ form.
    installer = repo / "skills" / "sanitize" / "git-hooks" / "install-git-hooks.sh"
    code, text = run_via(["sh", str(installer), "--check"], home)
    first = next((line.removeprefix("git hooks: ") for line in text.splitlines() if line.strip()), "no output")
    out.append(("station git hooks (sanitize gate on push)", code == 0,
                f"{first[:80]}; run sh {tilde(installer)}"))
    code, text = run_via(["git", "config", "--global", "--get", "safe.bareRepository"], home)
    bare = text.strip() if code == 0 else ""
    out.append(("git opens a bare repository only when named (--git-dir or GIT_DIR)", bare == "explicit",
                f"safe.bareRepository is {bare or 'unset'}; "
                "run git config --global safe.bareRepository explicit"))
    terms = home / ".claude" / "private" / "identifier-terms.txt"
    terms_ok = terms.is_file() and terms.stat().st_size > 0
    out.append(("private identifier term list", terms_ok,
                "the user writes ~/.claude/private/identifier-terms.txt, one term per line"))
    return out


def print_prerequisites(home: Path, repo: Path) -> int:
    """Print the prerequisite table; return how many are missing."""
    checks = prerequisites(home, repo)
    missing = [c for c in checks if not c[1]]
    print(f"prerequisites outside the seed: {len(checks) - len(missing)} of {len(checks)} in place")
    for name, ok, fix in checks:
        print(f"  {'ok' if ok else 'missing':<8} {name}" + ("" if ok else f": {fix}"))
    if missing:
        print("  The station is not fully set up until every prerequisite is in place.")
    return len(missing)


def link_needs_action(text: str) -> bool:
    """A sync-skills.sh --dry-run needs action when it would run a command or warns."""
    return any(line.startswith("DRY: ") or line.startswith(("warning:", "error:"))
               for line in text.splitlines())


def seed_harness(harness: str, home: Path, repo: Path, write: bool, elements: list[str], force: bool,
                 only_keys: list[str] = (), found: list | None = None) -> int:
    """Plan or apply one harness; return 1 on an error, else 0. Each row that needs
    action (a write, a pointer to reconcile, a link to make, a hook to install or
    remove) is appended to `found` when a list is passed."""
    found = [] if found is None else found
    row = probe_row(harness)
    if row is None:
        raise SeedError(f"unknown harness {harness}; one of {', '.join(r.harness for r in harness_probe.ROWS)}")
    present, version = detected(row, home)
    if not present and not force:
        print(f"seed {harness}: not installed (no {row.binary} on PATH, no ~/{row.config_home}); skipped")
        return 0
    table = load_table(repo, harness)
    if not table:
        print(f"seed {harness} ({version}): no {dot_dir(repo, harness).name}/seed.json; nothing to seed")
        return 0
    rows = [r for r in table if not elements or r["element"] in elements]
    if only_keys:
        # --key names keys, so only the fragment rows that seed one of them run.
        rows = [r for r in rows if r["shape"] == "FRAGMENT" and not r.get("via")
                and set(only_keys) & set(r.get("keys") or ())]
        if not rows:
            print(f"  error    --key: {harness} does not seed: {', '.join(only_keys)}")
            return 1
    print(f"seed {harness} ({version}, ~/{row.config_home}): {len(rows)} rows" + (" [apply]" if write else ""))
    rc = 0
    wrote_settings = False
    for r in rows:
        try:
            p = plan_row(r, home, repo, harness, write, only_keys if r["shape"] == "FRAGMENT" else ())
        except SeedError as e:
            print(f"  error    {r['element']}: {e}")
            rc = 1
            continue
        tag = f"  {p['verb']:<8} {p['element']}"
        if p["via"]:
            check_exit_one = not write and r.get("via") in ("sync-hooks", "sync-antigravity-agents")
            code, text = run_via(p["via"], home)
            print(f"{tag}: {Path(p['via'][1]).name} {' '.join(p['via'][2:3])}".rstrip())
            lines = summarize_links(text) if p["summarize"] else text.rstrip().splitlines()
            for line in lines:
                print(f"           {line}")
            if check_exit_one and code == 1:
                found.append(p["element"])      # --check: 1 is "needs action", not an error
                code = 0
            elif p["summarize"] and not write and link_needs_action(text):
                found.append(p["element"])
            if code:
                print(f"  error    {p['element']}: {Path(p['via'][1]).name} exited {code}")
            rc = rc or code
            continue
        if p["writes"] or p["action"]:
            found.append(p["element"])
        for i, line in enumerate(p["lines"]):
            print(f"{tag}: {line}" if i == 0 else f"  {'':<8} {'':<{len(p['element'])}}  {line}")
        # The diff is shown on apply too: the station may have moved since the
        # plan, and what lands is what this run computed.
        if p["diff"]:
            print(p["diff"], end="")
        if write:
            for path, text, *mode in p["writes"]:
                note = write_text_atomic(path, text, home, mode[0] if mode else None)
                print(f"           wrote {path.name}{note}")
                wrote_settings = wrote_settings or r["shape"] == "FRAGMENT"
    if wrote_settings:
        print(f"  restart open {harness} sessions: one that was open during this write may not honor its "
              "permission rules until it restarts")
    return rc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("plan", "apply"):
        p = sub.add_parser(name)
        p.add_argument("--harness", default="claude-code", help="a harness name, or all")
        p.add_argument("--home", default="~")
        p.add_argument("--repo", default=str(REPO))
        p.add_argument("--element", action="append", default=[], help="seed only these elements (repeatable)")
        p.add_argument("--key", action="append", default=[], help="within FRAGMENT rows, seed only these keys (repeatable)")
        p.add_argument("--force", action="store_true", help="seed even when the harness is not detected")
        if name == "plan":
            p.add_argument("--check", action="store_true",
                           help="exit 1 when the station needs any action, 0 when it needs none, 3 on an error")
    a = ap.parse_args(argv)
    check = a.cmd == "plan" and a.check
    if a.force and a.harness == "all":
        ap.error("--force takes one harness; with all it would create config homes for harnesses the station lacks")
    home = Path(a.home).expanduser().resolve()
    repo = Path(a.repo).resolve()
    names = [r.harness for r in harness_probe.ROWS] if a.harness == "all" else [a.harness]
    rc = 0
    try:
        for h in names:
            if probe_row(h) is None:
                raise SeedError(f"unknown harness {h}; one of {', '.join(r.harness for r in harness_probe.ROWS)}")
        if a.element:
            # Checked before any harness runs: an unknown name would otherwise
            # match no row, write nothing and still exit 0.
            known = {r["element"] for h in names for r in load_table(repo, h)}
            unknown = [e for e in a.element if e not in known]
            if unknown:
                print(f"error: --element names no seed row: {', '.join(unknown)}\n"
                      f"valid for --harness {a.harness}: {', '.join(sorted(known)) or 'none'}",
                      file=sys.stderr)
                return 2
        found: list = []
        for h in names:
            rc = seed_harness(h, home, repo, a.cmd == "apply", a.element, a.force, a.key, found) or rc
        if "claude-code" in names and not a.element and not a.key:
            if print_prerequisites(home, repo):
                found.append("prerequisites")
    except SeedError as e:
        print(f"error: {e}", file=sys.stderr)
        return 3 if check else 1
    except Exception as e:
        if not check:
            raise
        # A traceback exits 1, which --check reserves for "needs action".
        print(f"error: {type(e).__name__}: {e}", file=sys.stderr)
        return 3
    if check:
        if rc:
            return 3
        print(f"check: {'needs action: ' + ', '.join(found) if found else 'nothing to do'}")
        return 1 if found else 0
    return rc


if __name__ == "__main__":
    if sys.platform == "win32":  # the console code page is not UTF-8; note text often is
        for _stream in (sys.stdout, sys.stderr):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
