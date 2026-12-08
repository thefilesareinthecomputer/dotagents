#!/usr/bin/env python3
"""Build, or delete, the private corpus of real shell commands that hook_replay.py replays.

  build_corpus.py [--days N] [--transcripts DIR]     build or replace the corpus
  build_corpus.py --delete                           remove the corpus and its folder

It reads the session transcripts under DIR (default ~/.claude/projects, subagent transcripts
included) touched in the last N days (default 14), pairs every Bash tool call with its result, and
writes one row per distinct command and working folder:
  {"cmd": "...", "cwd": "...", "then": "block"|"pass", "why": "<the hook's message, first 200 chars>"}
`then` is "block" when the result is a PreToolUse hook's refusal ("PreToolUse:Bash hook error"),
whichever hook refused; `why` names it when the message does.

It writes exactly one file, `$XDG_STATE_HOME/agent-hooks/corpus/shell-commands.jsonl` (state folder
default ~/.local/state), mode 600 in a folder of mode 700, replaced in one step from a temporary file
in the same folder that is removed on any failure. It writes nothing else and never changes a
transcript. The corpus holds the full text of real commands, so it never goes in a repo; delete it
when the measurement is done.

Exit 0 on success, 1 when no transcript was found or none holds a Bash call (nothing is written),
2 on a usage or file error. Stdlib only, Python 3.9 or newer.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path

REFUSAL = "PreToolUse:Bash hook error"


def corpus_path() -> Path:
    state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")
    return state / "agent-hooks" / "corpus" / "shell-commands.jsonl"


def result_text(block: dict) -> str:
    content = block.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(c.get("text", "") for c in content if isinstance(c, dict))
    return ""


def rows_from(transcript: Path) -> list[dict]:
    """Every Bash call in one transcript with its outcome. Unreadable lines are skipped: a transcript
    being written ends with a partial line, and the corpus is a sample, not a record."""
    calls: dict[str, tuple[str, str]] = {}
    rows = []
    with transcript.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if '"tool_use"' in line and '"Bash"' in line:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                for b in (row.get("message") or {}).get("content") or []:
                    if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") == "Bash":
                        cmd = (b.get("input") or {}).get("command")
                        if isinstance(cmd, str) and cmd:
                            calls[b.get("id")] = (cmd, str(row.get("cwd") or ""))
            elif '"tool_result"' in line and calls:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                for b in (row.get("message") or {}).get("content") or []:
                    if not (isinstance(b, dict) and b.get("type") == "tool_result"):
                        continue
                    call = calls.pop(b.get("tool_use_id"), None)
                    if call is None:
                        continue
                    text = result_text(b)
                    at = text.find(REFUSAL)
                    blocked = at >= 0
                    why = text[at + len(REFUSAL):].lstrip(": ").strip()[:200] if blocked else ""
                    rows.append({"cmd": call[0], "cwd": call[1], "then": "block" if blocked else "pass", "why": why})
    return rows


def build(transcripts: Path, days: int) -> tuple[Path, int, int]:
    if not transcripts.is_dir():
        raise FileNotFoundError(f"no transcript folder at {transcripts}")
    cutoff = time.time() - days * 86400
    seen: set[tuple[str, str]] = set()
    rows = []
    for t in sorted(transcripts.rglob("*.jsonl")):
        if t.is_symlink() or not t.is_file() or t.stat().st_mtime < cutoff:
            continue
        for r in rows_from(t):
            key = (r["cmd"], r["cwd"])
            if key not in seen:
                seen.add(key)
                rows.append(r)
    out = corpus_path()
    if not rows:
        return out, 0, 0
    out.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(out.parent, 0o700)
    fd, tmp = tempfile.mkstemp(dir=out.parent, prefix=".corpus-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:          # mkstemp makes it 600
            fh.write("".join(json.dumps(r) + "\n" for r in rows).encode("utf-8"))
        os.replace(tmp, out)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)      # nothing is left behind on a failed write
        raise
    return out, len(rows), sum(r["then"] == "block" for r in rows)


def delete() -> Path:
    out = corpus_path()
    out.unlink(missing_ok=True)
    if out.parent.is_dir() and not any(out.parent.iterdir()):
        out.parent.rmdir()
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Build or delete the private corpus of real shell commands that hook_replay.py replays.",
        epilog="examples:\n  build_corpus.py --days 14\n  build_corpus.py --delete\n\n"
               "exit codes: 0 done, 1 no Bash call found (nothing written), 2 usage or file error",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=14, help="read transcripts touched in the last N days (default 14)")
    ap.add_argument("--transcripts", type=Path, default=Path.home() / ".claude" / "projects",
                    help="the folder of session transcripts (default ~/.claude/projects)")
    ap.add_argument("--delete", action="store_true", help="remove the corpus file and its folder, and stop")
    args = ap.parse_args(argv)
    if args.days < 1:
        ap.error("--days must be 1 or more")
    try:
        if args.delete:
            print(f"build_corpus: removed {delete()}")
            return 0
        out, n, blocked = build(args.transcripts, args.days)
    except OSError as exc:
        print(f"build_corpus: {exc}. Next step: pass --transcripts with the folder that holds the session "
              "transcripts.", file=sys.stderr)
        return 2
    if not n:
        print(f"build_corpus: no Bash call in transcripts under {args.transcripts} from the last {args.days} "
              "days, so nothing was written.", file=sys.stderr)
        return 1
    print(f"build_corpus: {n} commands ({blocked} refused by a hook then) -> {out}")
    return 0


if __name__ == "__main__":
    if sys.platform == "win32":  # the console code page is not UTF-8; commands often are
        for _stream in (sys.stdout, sys.stderr):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
