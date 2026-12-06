#!/usr/bin/env python3
"""library: the one tool surface a seat gets in library mode.

A library is one seat's private folder for one call. The staged files sit at its root under the
paths the brief cites; `_conference/` holds the brief's companions (answers to review, the
manifest) and `_conference/work/`, the only place the seat may write. Its graph (`.kg/`) is
built over the root by code-kg and markdown-kg before the call.

Every tool resolves its path inside the root and refuses anything else: an absolute path, `..`,
a link, a dot-name (`.kg`, `.calls.jsonl`) or a write outside `_conference/work/`. Results are
capped in tokens and say where the next page starts, so a seat with a small window reads in
pages and keeps its own notes. Every call is logged to `.calls.jsonl` at the root, which code
reads after the call and no tool can open.

Two front doors share the same functions:
  serve --root <folder> [--result-tokens N]   an MCP server on stdio, for CLI harnesses
  Library(root).call(name, args)              in-process, for the Ollama tool loop

Standard library only, Python 3.9 and later. kg runs as a child process (skills/kg beside this one).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import subprocess
import sys
import time
from pathlib import Path

SERVER_NAME = "library"
SERVER_VERSION = "1"
WORK = "_conference/work"
CONF = "_conference"
CALL_LOG = ".calls.jsonl"
REPLY = f"{WORK}/reply.md"
TMP = ".tmp"
RESERVED = frozenset({".kg", ".kgignore", CALL_LOG, TMP})
BYTES_PER_TOKEN = 3
DEFAULT_RESULT_TOKENS = 6000
MIN_RESULT_TOKENS = 500
MAX_WRITE_BYTES = 256 * 1024          # one write call
MAX_WORK_BYTES = 1024 * 1024          # everything under work/
MAX_ARG_CHARS = 512 * 1024            # any one argument
WORK_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}\.md\Z")
PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
KG_CLI = Path(__file__).resolve().parents[2] / "kg" / "scripts" / "kg.py"
KG_TIMEOUT_S = 60
ENV_ALLOW = ("HOME", "PATH", "USER", "LANG", "TMPDIR")


class ToolError(Exception):
    """A refused or failed call: the message goes back to the model as the tool's error."""


# ------------------------------------------------------------------ tools ---

TOOLS = [
    {"name": "list_files",
     "description": "List the files you may read: path, line count and estimated tokens. Paged: pass "
                    "`offset` from the previous result's `next_offset`.",
     "inputSchema": {"type": "object", "properties": {"offset": {"type": "integer", "minimum": 0}},
                     "additionalProperties": False}},
    {"name": "search",
     "description": "Search the staged files' knowledge graph (code symbols and markdown sections) in plain "
                    "words. Each hit has an `id` for `open` and a `location` (path:lines) for `read`.",
     "inputSchema": {"type": "object", "properties": {
         "query": {"type": "string"}, "limit": {"type": "integer", "minimum": 1, "maximum": 30}},
         "required": ["query"], "additionalProperties": False}},
    {"name": "outline",
     "description": "One file's symbols or sections, one line each with the `id` that `open` takes. No bodies.",
     "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}},
                     "required": ["path"], "additionalProperties": False}},
    {"name": "open",
     "description": "Open one search or outline hit by its `id`: the symbol's or section's text and its line range.",
     "inputSchema": {"type": "object", "properties": {"id": {"type": "string"}},
                     "required": ["id"], "additionalProperties": False}},
    {"name": "read",
     "description": "Read a file's lines with their line numbers, from `start` (1-based), up to `max_tokens` "
                    "(never above the session cap). The result names `next_start` when the file goes on. "
                    "Cite claims as path:line from these numbers.",
     "inputSchema": {"type": "object", "properties": {
         "path": {"type": "string"}, "start": {"type": "integer", "minimum": 1},
         "max_tokens": {"type": "integer", "minimum": 100}},
         "required": ["path"], "additionalProperties": False}},
    {"name": "write",
     "description": f"Write a markdown file in your own work folder ({WORK}/); `name` is a bare file name such "
                    f"as reply.md or notes.md. `append` adds to the end. Your answer goes in {REPLY}. Read your "
                    f"notes back with `read` on {WORK}/<name>. Nothing else is writable.",
     "inputSchema": {"type": "object", "properties": {
         "name": {"type": "string"}, "text": {"type": "string"}, "append": {"type": "boolean"}},
         "required": ["name", "text"], "additionalProperties": False}},
]
TOOL_NAMES = tuple(t["name"] for t in TOOLS)


def is_reserved(name: str) -> bool:
    """A name the library keeps for itself at any depth, in any letter case: the graph, the call log
    and the seat's temp folder. Other dot-names (a staged .github/) are material like any file."""
    return name.casefold() in RESERVED


def estimate_tokens(text: str) -> int:
    return (len(text.encode("utf-8")) + BYTES_PER_TOKEN - 1) // BYTES_PER_TOKEN


def result_cap_for(window: int | None, fraction: float = 0.04) -> int:
    """The per-result cap for a seat: 4% of its window, between MIN and DEFAULT. Unknown window: DEFAULT."""
    if not window:
        return DEFAULT_RESULT_TOKENS
    return max(MIN_RESULT_TOKENS, min(DEFAULT_RESULT_TOKENS, int(window * fraction)))


BUDGET_WARN = 0.8   # of max_calls: past it, every result says how many calls are left


class Library:
    def __init__(self, root: Path, result_tokens: int = DEFAULT_RESULT_TOKENS, max_calls: int | None = None):
        root = Path(root)
        if root.is_symlink() or not root.is_dir():
            raise ToolError(f"the library root {root} is not a real folder")
        if max_calls is not None and (isinstance(max_calls, bool) or not isinstance(max_calls, int) or max_calls < 1):
            raise ToolError(f"max_calls must be a whole number of at least 1, not {max_calls!r}")
        self.root = root.resolve()
        self.cap = max(MIN_RESULT_TOKENS, int(result_tokens))
        self.max_calls = max_calls
        # calls made so far: the log's count when this front door opened, then counted here, so an
        # edit to the log during the call (the server must be able to write it) can never lower it
        self._used = len(read_calls(self.root)) if max_calls else 0
        self._lanes: list[str] | None = None
        self._pinned = False

    def _budget(self, name: str) -> str:
        """The tool budget: with `max_calls` set, a call past it is refused unless it is `write`, so
        the seat ends by writing its answer from what it has; past BUDGET_WARN every result says how
        many calls are left. A front door that lives for the whole call (the MCP server, the
        in-process loop) counts in memory from the log's count at its start; the `call` command,
        a new process per call, starts from the log each time. Returns the note for the result."""
        if not self.max_calls:
            return ""
        # the larger of the two: the log also counts calls made through another front door at once
        used = max(self._used, len(read_calls(self.root)))
        self._used = used + 1
        if used >= self.max_calls and name != "write":
            raise ToolError(f"your tool budget of {self.max_calls} calls is spent. Write your complete answer to "
                            f"{REPLY} now with `write` (`append` writes it in parts), from what you have read and "
                            f"your notes; no other tool will run")
        left = self.max_calls - used - 1
        if used + 1 >= BUDGET_WARN * self.max_calls:
            return (f"\n\nBudget: {max(left, 0)} of {self.max_calls} tool calls left. Write your answer to {REPLY} "
                    "before they run out; after that only `write` runs.")
        return ""

    # ---------------------------------------------------------- paths ---
    def _rel_parts(self, raw: object) -> list[str]:
        if not isinstance(raw, str) or not raw.strip():
            raise ToolError("`path` must be a non-empty relative path such as src/app.py")
        text = raw.strip().replace("\\", "/")
        if text.startswith("/") or text.startswith("~") or re.match(r"^[A-Za-z]:", text):
            raise ToolError(f"{raw!r} is absolute; every path is relative to the library, such as src/app.py")
        parts = [p for p in text.split("/") if p not in ("", ".")]
        if not parts:
            raise ToolError(f"{raw!r} names no file")
        for p in parts:
            if p == ".." or is_reserved(p):
                raise ToolError(f"{raw!r} leaves the library or names a hidden record; only the listed files are readable")
            if "\x00" in p:
                raise ToolError("a path may not hold NUL")
        return parts

    def _walk(self, parts: list[str]) -> Path:
        """The path inside the root with no link at any step, else ToolError."""
        cur = self.root
        for p in parts:
            cur = cur / p
            try:
                st = os.lstat(cur)
            except FileNotFoundError:
                raise ToolError(f"{'/'.join(parts)} does not exist; `list_files` shows what does")
            except OSError as exc:
                raise ToolError(f"{'/'.join(parts)} cannot be read: {exc.strerror}")
            if stat.S_ISLNK(st.st_mode):
                raise ToolError(f"{'/'.join(parts)} is a link; links are not followed")
        return cur

    def _readable(self, raw: object) -> tuple[Path, str]:
        parts = self._rel_parts(raw)
        path = self._walk(parts)
        if not path.is_file():
            raise ToolError(f"{'/'.join(parts)} is not a file")
        return path, "/".join(parts)

    def files(self) -> list[Path]:
        out = []
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = sorted(d for d in dirnames if not is_reserved(d)
                                 and not os.path.islink(os.path.join(dirpath, d)))
            for f in sorted(filenames):
                p = Path(dirpath) / f
                if not is_reserved(f) and not p.is_symlink() and p.is_file():
                    out.append(p)
        return out

    def _text(self, path: Path) -> str:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(fd, "rb") as fh:
            data = fh.read()
        if b"\x00" in data:
            raise ToolError("the file holds NUL bytes and is not text")
        return data.decode("utf-8", errors="replace")

    # ---------------------------------------------------------- tools ---
    def list_files(self, offset: int = 0) -> dict:
        rows, unreadable = [], []
        for p in sorted(self.files(), key=lambda q: q.relative_to(self.root).as_posix()):
            rel = p.relative_to(self.root).as_posix()
            try:
                text = self._text(p)
            except (ToolError, OSError):
                unreadable.append(rel)   # binary or unreadable: named, so nothing drops out unseen
                continue
            rows.append({"path": rel, "lines": len(text.splitlines()), "tokens": estimate_tokens(text),
                         **({"writable": True} if rel.startswith(WORK + "/") else {})})
        offset = max(0, int(offset or 0))
        page, used = [], 0
        for row in rows[offset:]:
            cost = estimate_tokens(json.dumps(row))
            if page and used + cost > self.cap:
                break
            page.append(row)
            used += cost
        nxt = offset + len(page)
        return {"files": page, "total": len(rows), **({"next_offset": nxt} if nxt < len(rows) else {}),
                **({"not_text": unreadable[:50]} if unreadable else {})}

    def read(self, path: str, start: int = 1, max_tokens: int | None = None) -> dict:
        p, rel = self._readable(path)
        lines = self._text(p).splitlines()
        start = int(start or 1)
        if start < 1:
            raise ToolError("`start` is 1-based")
        if lines and start > len(lines):
            raise ToolError(f"{rel} has {len(lines)} lines; `start` {start} is past its end")
        budget = min(self.cap, int(max_tokens)) if max_tokens else self.cap
        width = len(str(max(1, len(lines))))
        out, used, i = [], 0, start
        while i <= len(lines):
            row = f"{i:>{width}}: {lines[i - 1]}"
            cost = estimate_tokens(row) + 1
            if out and used + cost > budget:
                break
            if not out and cost > budget:   # one line longer than the budget: cut it, and say so
                row = row[: budget * BYTES_PER_TOKEN] + " [line cut at the result cap]"
            out.append(row)
            used += cost
            i += 1
        res = {"path": rel, "first": start, "last": i - 1, "lines_total": len(lines), "text": "\n".join(out)}
        if i <= len(lines):
            res["next_start"] = i
        return res

    def write(self, name: str, text: str, append: bool = False) -> dict:
        if not isinstance(name, str) or not WORK_NAME_RE.match(name):
            raise ToolError(f"`name` must be a bare lowercase .md file name such as reply.md or notes-1.md; "
                            f"files are written only in {WORK}/")
        if not isinstance(text, str):
            raise ToolError("`text` must be a string")
        data = text.encode("utf-8")
        if len(data) > MAX_WRITE_BYTES:
            raise ToolError(f"one write takes at most {MAX_WRITE_BYTES} bytes; split it with `append`")
        work = self._walk(WORK.split("/"))
        if not work.is_dir():
            raise ToolError(f"{WORK} is not a folder")
        used = sum(p.stat().st_size for p in work.iterdir() if p.is_file() and not p.is_symlink())
        target = work / name
        if os.path.lexists(target):
            if target.is_symlink() or not target.is_file():
                raise ToolError(f"{WORK}/{name} is not a plain file")
            if not append:
                used -= target.stat().st_size
        if used + len(data) > MAX_WORK_BYTES:
            raise ToolError(f"{WORK}/ holds at most {MAX_WORK_BYTES} bytes in all; trim your notes first")
        flags = os.O_WRONLY | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | (os.O_APPEND if append else os.O_TRUNC)
        fd = os.open(target, flags, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        size = target.stat().st_size
        return {"path": f"{WORK}/{name}", "bytes": size, "appended": bool(append)}

    # ------------------------------------------------------------ kg ---
    def _pin_workspace(self) -> None:
        """Make the library its own kg workspace root. Without a workspace config in the root's .kg/,
        kg walks up to the nearest .git (a library under a source repo's tasks/ finds that repo), lists
        that repo's folders and labels the notes lane with the run's path. The first fails for a seat
        sandboxed away from the repo and the second shows the seat the run folder; an empty kg.json
        stops the walk at the library root."""
        if self._pinned:
            return
        kg_dir = self.root / ".kg"
        if kg_dir.is_symlink() or not kg_dir.is_dir():
            raise ToolError("the graph query cannot start: the library has no .kg/ folder of its own, so the graph "
                            "would look outside the library; use `read` and `outline` instead")
        names = ("kg.json", "kg.local.json")
        if any((kg_dir / n).is_symlink() for n in names):
            raise ToolError("the graph query cannot start: the library's workspace config is a link; "
                            "use `read` and `outline` instead")
        if not any((kg_dir / n).exists() for n in names):
            try:
                # O_EXCL and O_NOFOLLOW: never written through a link planted under .kg/
                fd = os.open(kg_dir / "kg.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    fh.write("{}\n")
            except OSError as exc:
                raise ToolError(f"the graph query cannot start: .kg/kg.json cannot be written "
                                f"({exc.strerror}); without it the graph would look outside the library")
        self._pinned = True

    def _kg(self, *args: str) -> dict:
        if not KG_CLI.is_file():
            raise ToolError(f"the kg engine is missing at {KG_CLI}")
        self._pin_workspace()
        env = {k: os.environ[k] for k in ENV_ALLOW if k in os.environ}
        try:
            # procguard: exempt - a read-only kg query bounded by KG_TIMEOUT_S
            proc = subprocess.run([sys.executable, str(KG_CLI), *args], capture_output=True, text=True,
                                  timeout=KG_TIMEOUT_S, cwd=str(self.root), env=env)
        except subprocess.TimeoutExpired:
            raise ToolError(f"the graph query took over {KG_TIMEOUT_S} s")
        try:
            data = json.loads(proc.stdout) if proc.stdout.strip() else None
        except json.JSONDecodeError:
            data = None
        if proc.returncode != 0 or not isinstance(data, dict):
            detail = self._scrub(proc.stderr or proc.stdout, json_escaped=False).strip().splitlines()
            raise ToolError(f"the graph query failed: {detail[-1][:300] if detail else 'no output'}")
        return json.loads(self._scrub(json.dumps(data, ensure_ascii=False), json_escaped=True))

    def _scrub(self, text: str, json_escaped: bool) -> str:
        """The seat sees paths relative to its library, never where the library sits on disk: every
        spelling of the root (as given, resolved, and without macOS's /private) becomes relative."""
        for prefix in sorted({str(self.root), os.path.realpath(self.root), str(self.root).replace("/private/", "/", 1)},
                             key=len, reverse=True):
            esc = json.dumps(prefix, ensure_ascii=False)[1:-1] if json_escaped else prefix
            text = text.replace(esc + "/", "").replace(esc, ".")
        return text

    def lanes(self) -> list[str]:
        """The graph lanes whose folder is this root, and no other: a lane above the root is never searched."""
        if self._lanes is None:
            data = self._kg("graphs", "--json", ".")
            self._lanes = [ln["lane"] for ln in data.get("lanes", [])
                           if isinstance(ln, dict) and isinstance(ln.get("path"), str)
                           and (self.root / ln["path"]).resolve() == self.root
                           and not ln.get("excluded")]
            if not self._lanes:
                raise ToolError("the library has no graph; use list_files and read")
        return self._lanes

    def search(self, query: str, limit: int = 10) -> dict:
        if not isinstance(query, str) or not query.strip():
            raise ToolError("`query` must be plain words")
        limit = max(1, min(30, int(limit or 10)))
        args = ["search", "--limit", str(limit), "--json"]
        for lane in self.lanes():
            args += ["--lane", lane]
        # `--` ends the options, so a query such as `-h` or `--tests` is searched for, never read as a flag
        data = self._kg(*args, "--", ".", query.strip())
        hits = [{k: h[k] for k in ("id", "location", "title", "snippet") if k in h}
                for h in data.get("results", []) if isinstance(h, dict) and h.get("lane") in self.lanes()]
        return self._capped({"query": query.strip(), "hits": hits}, "hits")

    def outline(self, path: str) -> dict:
        p, rel = self._readable(path)
        data = self._kg("outline", "--json", "--", rel)
        return self._capped({k: v for k, v in data.items() if k != "path"} | {"path": rel}, None)

    def open(self, id: str) -> dict:
        if not isinstance(id, str) or ":" not in id:
            raise ToolError("`id` is a hit id from search or outline, such as code:src/app.py::main")
        if id.split(":", 1)[0] not in self.lanes():
            raise ToolError(f"{id!r} is not in this library's graph")
        data = self._kg("read", "--json", "--", ".", id)
        return self._capped(data, None)

    def _capped(self, data: dict, list_key: str | None) -> dict:
        """Trim a result to the cap: drop list items from the end, else cut the longest text field."""
        if estimate_tokens(json.dumps(data)) <= self.cap:
            return data
        if list_key and isinstance(data.get(list_key), list):
            items = data[list_key]
            while items and estimate_tokens(json.dumps(data)) > self.cap:
                items.pop()
            data["cut"] = "hits dropped from the end at the result cap; search with narrower words"
            return data
        text = json.dumps(data, ensure_ascii=False)
        return {"cut": "the result passed the cap; use `read` with `start` to page through the lines instead",
                "partial": text[: self.cap * BYTES_PER_TOKEN]}

    # -------------------------------------------------------- dispatch ---
    def call(self, name: str, args: dict | None) -> tuple[str, bool]:
        """Run one tool. Returns (text for the model, is_error). Never raises for a model's mistake."""
        args = args if isinstance(args, dict) else {}
        started = time.time()
        ok, text = True, ""
        try:
            note = self._budget(name)   # first, so every call the log records is counted, refused ones too
            if name not in TOOL_NAMES:
                raise ToolError(f"there is no tool {name!r}; the tools are {', '.join(TOOL_NAMES)}")
            schema = next(t for t in TOOLS if t["name"] == name)["inputSchema"]
            unknown = set(args) - set(schema["properties"])
            if unknown:
                raise ToolError(f"{name} takes no {', '.join(sorted(unknown))}")
            missing = [k for k in schema.get("required", []) if k not in args]
            if missing:
                raise ToolError(f"{name} needs {', '.join(missing)}")
            if any(isinstance(v, str) and len(v) > MAX_ARG_CHARS for v in args.values()):
                raise ToolError(f"an argument passed {MAX_ARG_CHARS} characters")
            text = json.dumps(getattr(self, name)(**args), ensure_ascii=False, indent=1) + note
        except ToolError as exc:
            ok, text = False, f"refused: {exc}"
        except (TypeError, ValueError) as exc:
            ok, text = False, f"refused: bad arguments for {name}: {exc}"
        except OSError as exc:
            ok, text = False, f"failed: {exc.strerror or exc}"
        self._log(name, args, ok, started)
        return text, not ok

    def _log(self, name: str, args: dict, ok: bool, started: float) -> None:
        shown = {k: (v if not isinstance(v, str) or len(v) <= 200 else f"<{len(v)} characters>") for k, v in args.items()}
        line = json.dumps({"t": round(started, 3), "tool": name, "args": shown, "ok": ok,
                           "ms": int((time.time() - started) * 1000)})
        try:
            fd = os.open(self.root / CALL_LOG, os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0), 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except OSError as exc:
            print(f"library: could not log a call: {exc}", file=sys.stderr)


def read_calls(root: Path) -> list[dict]:
    """The call log code reads after a seat's call. A missing log is an empty list."""
    path = Path(root) / CALL_LOG
    if path.is_symlink() or not path.is_file():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


# -------------------------------------------------------------- MCP stdio ---

def _reply(rid, result=None, error=None) -> str:
    msg = {"jsonrpc": "2.0", "id": rid}
    if error is not None:
        msg["error"] = error
    else:
        msg["result"] = result
    return json.dumps(msg, ensure_ascii=False)


def handle(lib: Library, msg: dict) -> str | None:
    """One JSON-RPC message in, one line out (None for a notification)."""
    if not isinstance(msg, dict):
        return _reply(None, error={"code": -32600, "message": "not a JSON-RPC object"})
    rid, method = msg.get("id"), msg.get("method")
    params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
    if rid is None:
        return None   # notifications (initialized, cancelled) need no answer
    if method == "initialize":
        asked = params.get("protocolVersion")
        version = asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0]
        return _reply(rid, {"protocolVersion": version, "capabilities": {"tools": {"listChanged": False}},
                            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION}})
    if method == "ping":
        return _reply(rid, {})
    if method == "tools/list":
        return _reply(rid, {"tools": TOOLS})
    if method == "tools/call":
        text, is_error = lib.call(str(params.get("name")), params.get("arguments"))
        return _reply(rid, {"content": [{"type": "text", "text": text}], "isError": is_error})
    return _reply(rid, error={"code": -32601, "message": f"method not found: {method}"})


def serve(lib: Library, stdin=None, stdout=None) -> int:
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    for raw in stdin:
        raw = raw.strip()
        if not raw:
            continue
        try:
            msg = json.loads(raw)
        except json.JSONDecodeError:
            out = _reply(None, error={"code": -32700, "message": "parse error"})
        else:
            out = handle(lib, msg)
        if out is not None:
            stdout.write(out + "\n")
            stdout.flush()
    return 0


class _Once(argparse.Action):
    """An option that may be given once: a seat's allowed command is a fixed prefix, so a repeat
    appended after it (`--root=elsewhere`) must be refused, not win as the last value."""

    def __call__(self, parser, namespace, values, option_string=None):
        seen = getattr(namespace, "_seen_once", set())
        if self.dest in seen:
            parser.error(f"{self.option_strings[0]} is given twice")
        namespace._seen_once = seen | {self.dest}
        setattr(namespace, self.dest, values)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="library.py", description="The library-mode tool server for one seat's folder.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="an MCP server on stdio, rooted at --root")
    s.add_argument("--root", required=True, help="the seat's library folder")
    s.add_argument("--result-tokens", type=int, default=DEFAULT_RESULT_TOKENS,
                   help=f"the cap on one tool result, in tokens (default {DEFAULT_RESULT_TOKENS})")
    s.add_argument("--max-calls", type=int, default=None,
                   help="the seat's tool budget: past it every tool but `write` refuses (default: none)")
    c = sub.add_parser("call", help="run one tool and print its result: the front door for a CLI that runs commands",
                       allow_abbrev=False)
    c.add_argument("--root", required=True, action=_Once, help="the seat's library folder")
    c.add_argument("--result-tokens", type=int, default=DEFAULT_RESULT_TOKENS, action=_Once,
                   help=f"the cap on the result, in tokens (default {DEFAULT_RESULT_TOKENS})")
    c.add_argument("--max-calls", type=int, default=None, action=_Once,
                   help="the seat's tool budget, counted from the call log (default: none)")
    c.add_argument("tool", help=f"one of: {', '.join(TOOL_NAMES)}")
    c.add_argument("args", nargs="?", default="{}", help="the tool's arguments as one JSON object, e.g. '{\"query\": \"total\"}'")
    a = ap.parse_args(argv)
    try:
        lib = Library(Path(a.root), a.result_tokens, a.max_calls)
    except ToolError as exc:
        print(f"library: {exc}", file=sys.stderr)
        return 2
    if a.cmd == "call":
        try:
            args = json.loads(a.args)
        except json.JSONDecodeError as exc:
            print(f"library: the arguments are not JSON ({exc.msg}); pass one object such as '{{\"path\": \"a.py\"}}'",
                  file=sys.stderr)
            return 2
        if not isinstance(args, dict):
            print(f"library: the arguments must be one JSON object, not {type(args).__name__}; "
                  "pass one such as '{\"path\": \"a.py\"}'", file=sys.stderr)
            return 2
        text, is_error = lib.call(a.tool, args)
        print(text, file=sys.stderr if is_error else sys.stdout)
        return 1 if is_error else 0
    return serve(lib)


if __name__ == "__main__":
    sys.exit(main())
