#!/usr/bin/env python3
"""agent-review: one harness, one model, one read-only review of a fixed set of files.

  agent_review.py run --harness claude|codex|cursor|antigravity|copilot|ollama [--model NAME] [--effort LEVEL]
                      [--allow-cloud] [--fallback-model NAME] --brief <file|-> --file <path> [--file ...]
                      [--root <dir>] [--out <dir>] [--topic SLUG] [--reviews-dir <dir>] [--no-sanitize] [--library]
                      [--timeout 1500]
  agent_review.py probe --harness NAME [--model NAME] [--allow-cloud] [--fresh]
                                     library mode's gate: one judged call against a probe library, recorded
  agent_review.py clean --older-than-days N | --run <dir>
                                     remove finished runs (and old probe folders) from the state folder
  agent_review.py harnesses          print the table: runner, default model, how effort is passed,
                                     and whether the CLI is installed here
  agent_review.py models             each harness's live model list and, per model, the effort levels its own
                                     listing gives (or `unknown`)

Exit codes: 0 review written; 2 bad arguments; 3 the harness is not installed on this
machine (nothing is created); 4 the harness ran and failed or returned nothing.

The named files, and nothing else, go into a staging folder, each through the
sanitize skill on the way (secrets and personal shapes replaced by placeholders, a term
hit refusing the run), so the only copy outside the source is the clean one; the
harness runs read-only, given the staged files inlined, and hands its text back; this script
writes the review as `YYYY-MM-DD-review-<harness>-<model>-<topic>.md` into the repo's
`tasks/reviews/` (or `reviews/`; see `--reviews-dir`), never overwriting, and `run.json`
into the run folder. Nothing the harness produces is applied anywhere.
The agent-conference skill imports this module for its members' calls, and staging.py beside
it for their files; it uses public names only. Stdlib only.

Every harness reviews the same way: one headless call, one turn, the clean staged files
inlined into the prompt with line numbers, no tool granted by this script, started in an
empty folder; Cursor and Antigravity also run under a Seatbelt write-deny profile, since
their read-only modes keep their tools. Multi-step work is the task skills'. The one-shot
forms:
  claude       `claude -p --tools "" --max-turns 1`, prompt on stdin; `--effort` passed as given (the CLI lists no levels)
  codex        `codex exec --json --ephemeral --ignore-user-config -s read-only`, prompt on stdin (`-`);
               `model_reasoning_effort` config key, checked against the model's `codex debug models` levels
  cursor      `agent -p --mode ask`, prompt on stdin; the level is a suffix of the model slug
  antigravity  `agy --print --mode plan`, prompt on argv only, so capped by bytes; the level is a suffix of the
               model slug, checked against `agy models` at run time (nearest listed level or family member substituted)
  copilot      `copilot --silent --prompt=<text>` with every tool kind denied; telemetry, session sync and auto-update
               off per call; the level is `--reasoning-effort`; prompt on argv only, so capped by bytes
  ollama       one POST to the local daemon's /api/chat; `:cloud` tags only, behind --allow-cloud;
               `think` from the tag's /api/show map
"""

from __future__ import annotations

import argparse
from collections import Counter
import datetime as _dt
import fcntl
import hashlib
import html.parser
import http.client
import ipaddress
import json
import math
import os
import queue
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import uuid
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SKILLS_ROOT = SKILL_DIR.parent
REFS = SKILL_DIR / "references"
# procguard, staging and library sit beside this file; the conference skill and the tests load
# this module by path. staging owns the files a call reads (sanitizing, the stage, manifests,
# libraries); this module owns the harnesses and the review command.
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import library  # noqa: E402
import procguard  # noqa: E402
import staging  # noqa: E402
from staging import (BYTES_PER_TOKEN, ENV_ALLOW, EXIT_ARGS, EXIT_FAILED, EXIT_OK, EXIT_UNAVAILABLE,  # noqa: E402
                     ReviewError, inline_files)

# A socket read timeout: `socket.timeout` is `TimeoutError` from Python 3.10, but on the 3.9
# floor it is only an OSError, so a check for TimeoutError alone reads it as a dropped connection.
TIMEOUTS = (TimeoutError, socket.timeout)

# Every harness reviews the same way: one headless call, one turn, the clean staged files
# inlined into the prompt with line numbers, no tool grant, an empty working directory. The
# CLI's read-only mode is the backstop behind that. A row holds no context window: the
# size check uses the window of the model actually called, from a real source (settle_window),
# and is skipped when none answers.
# Each row also says how the prompt travels: `inline_limit` is the bytes the harness takes
# inline (None: no limit beyond the window) and `reads_files` whether it can be told to read
# a prompt file from its working folder. One shared step (routed_prompt) applies both to
# every runner: over the limit, a harness that reads files gets prompt.md, any other refuses.
COPILOT_INLINE_LIMIT = 800_000
HARNESSES = {
    # A row holds no effort levels: they belong to a model, and settle_levels reads them from the
    # harness's own listing (none for claude, whose levels are therefore unknown).
    "claude": {"runner": "claude", "bin": "claude", "model": "claude-fable-5-2",
               "inline_limit": None, "reads_files": False, "label": "Claude Code"},
    "codex": {"runner": "codex", "bin": "codex", "model": "gpt-6-astra",
              "inline_limit": None, "reads_files": False, "label": "Codex CLI"},
    "cursor": {"runner": "cursor", "bin": "agent", "model": "grok-4.7",
               "inline_limit": None, "reads_files": False, "label": "Cursor agent CLI"},
    # the base slug; agy lists leveled slugs only (gemini-4-carbon-high), so the effort becomes the suffix and the
    # pair is checked against `agy models` at run time, with the nearest listed level or family member substituted
    "antigravity": {"runner": "antigravity", "bin": "agy", "model": "gemini-4-carbon",
                    "inline_limit": 180_000, "reads_files": True,   # agy truncates argv prompts silently past about 187 KB
                    "label": "Antigravity CLI"},
    # `copilot --prompt` takes the prompt on argv (no stdin form is documented), so the row caps it under macOS's
    # 1 MiB ARG_MAX (argv plus environment); a file route would need the CLI's read tool, which is denied.
    "copilot": {"runner": "copilot", "bin": "copilot", "model": "kimi-k3",
                "inline_limit": COPILOT_INLINE_LIMIT, "reads_files": False, "label": "GitHub Copilot CLI"},
    # No default model: the user names a `:cloud` tag, and the call is one request to the
    # local daemon's /api/chat. Effort maps onto the tag's own `think` values and the window
    # comes from /api/show, both read at run time.
    "ollama": {"runner": "ollama", "bin": None, "model": None,
               "inline_limit": None, "reads_files": False, "label": "Ollama cloud tag"},
}
# `copilot --help`: --reasoning-effort <level>, "supported levels depend on the model". No offline listing gives a
# model's levels, so they stay unknown and the CLI refuses a level its model lacks.
COPILOT_EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh", "max")
OLLAMA_DEFAULT_HOST = "http://127.0.0.1:11434"
# The first character is alphanumeric, so a value never reads as a flag in argv.
OLLAMA_TAG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}:cloud\Z")
CONTEXT_FRACTION = 0.8
# The streamed NDJSON carries about 300 bytes of framing per token, so a cap on wire bytes
# is the wrong unit: a 70K-token review is 20 MB on the wire. The text cap is on the
# characters of content and thinking; the wire cap only bounds a server sending framing.
OLLAMA_MAX_TEXT = 8 * 1024 * 1024
OLLAMA_MAX_RESPONSE = 512 * 1024 * 1024
# The default cap on one Ollama reply's thinking plus content. DeepSeek Flash at high thought
# generated 393K tokens on one brief and never answered; a seat raises its own cap with
# `max_output_tokens` when its model needs longer to think (output_cap).
OLLAMA_MAX_OUTPUT_TOKENS = 65536


def output_cap(cfg: dict) -> int:
    """The seat's own `max_output_tokens` when set, else the default cap."""
    cap = cfg.get("max_output_tokens")
    return cap if isinstance(cap, int) and not isinstance(cap, bool) and cap > 0 else OLLAMA_MAX_OUTPUT_TOKENS
LOOP_LINE_REPEATS = 50             # one line this many times in the thinking is a loop, and the record says so
THINK_LADDER = ("low", "medium", "high", "xhigh", "max")
OLLAMA_EFFORTS = ("off",) + THINK_LADDER   # what think_setting can map; the tag's /api/show decides what is sent
DEFAULT_EFFORT = "high"
# The one note every harness gets. The files are in the message, so no harness has anything
# to read, and the brief says so in the same words whatever CLI carries it.
TOOL_NOTE = ("The files are in this message, under \"File contents\", each in a fenced block headed by its "
             "path with every line prefixed by its line number. Read them there and cite file and line "
             "from those blocks. Do not use any tool, run any command, read any file or fetch anything: "
             "nothing outside this message is part of the review, and your working directory is empty.")
TOOL_NOTES = {name: TOOL_NOTE for name in ("claude", "codex", "cursor", "antigravity", "copilot", "ollama")}
DEFAULT_TIMEOUT = 1500
# One call's ceiling. A guard against a hung call, not a measured limit: a 1M-window model reading
# a few hundred thousand tokens can need more than half an hour, and an hour still ends a stuck one.
MAX_TIMEOUT = 3600
# agy takes the prompt on argv only. Measured 2026-11-29 on agy 1.5.19: two prompts (about 319 KB and
# 497 KB) each had exactly 187,649 bytes kept, the rest dropped silently, exit 0. Its row's
# `inline_limit` sits under that, so a longer prompt goes as a file instead (see routed_prompt).
PROMPT_FILE = "prompt.md"
READ_PROMPT = (f"Your whole task is in the file {PROMPT_FILE} in your working folder. Read it in full, "
               "from its first line to its last, with your file-reading tool, then do exactly what it asks. "
               f"Reading {PROMPT_FILE} is the one tool use allowed: its note against using tools and "
               "reading files covers everything else, and nothing outside it is part of the task.")
# The last text of every prompt: a model that read to the end has seen the nonce and repeats it.
INPUT_END_CHECK = ("\n# End-of-input check\n\nAfter your complete answer, including any required JSON block, add one "
                   "final line that is exactly INPUT-END-{nonce} and nothing else. It confirms you read the whole "
                   "input, and it is removed before your answer is used.\n")
# A claude call passes no --fallback-model unless the seat or the run names one (cfg["fallback"]): an
# unavailable model then fails the seat visibly instead of answering as another model. A named fallback's
# answer is accepted and recorded as a fallback; any other model is refused.
# The words this script recognizes as an effort level in a slug or a listing. It states no
# harness's levels: what a model accepts comes from its harness's own listing (settle_levels).
LEVEL_WORDS = ("minimal", "low", "medium", "high", "xhigh", "max", "ultra")
TOKEN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")   # \Z: no trailing newline
FENCED_JSON = re.compile(r"```json\s*(\{.*?\})\s*```", re.S)

# ---------------------------------------------------------------- helpers ---

def state_dir() -> Path:
    if test_mode() and not os.environ.get("AGENT_REVIEW_STATE"):
        # a test run writes runs and probe records; without its own folder they would land in the user's
        raise ReviewError("test mode (AGENT_REVIEW_TEST=1) needs AGENT_REVIEW_STATE set to a test folder; "
                          "refusing to write into the real state folder")
    raw = os.environ.get("AGENT_REVIEW_STATE") or os.path.join(
        os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "agent-review")
    p = Path(raw).expanduser().resolve()
    p.mkdir(parents=True, exist_ok=True)
    return p


def slug(text: str, limit: int = 64) -> str:
    """A file-name-safe slug: letters, digits and hyphens, no run of hyphens, no edge hyphen."""
    s = re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-")
    if not s:
        raise ReviewError(f"{text!r} leaves nothing usable for a file name")
    return s[:limit]


def reviews_dir(start: Path, override: str | None) -> tuple[Path, str]:
    """Where a review lands, resolved once per run. Returns (dir, rule).

    `--reviews-dir` wins. Otherwise walk up from `start` to the nearest git root: one with a
    `tasks/` folder gets `tasks/reviews/`, one without gets `<root>/reviews/` (this script
    never creates `tasks/` in another repo), and no git root at all gets `<start>/reviews/`.
    A `tasks` or `reviews` component that is a symlink is refused: a reviewed repo must not
    be able to point model-written text at a folder of its choosing. The caller falls back
    to the run folder when the choice cannot be written."""
    if override:
        return Path(override).expanduser().resolve(), "reviews-dir"
    cur = start.resolve()
    while True:
        if (cur / ".git").exists():
            if (cur / "tasks").is_dir():
                _refuse_links(cur, ("tasks", "reviews"))
                return cur / "tasks" / "reviews", "git-root-tasks"
            _refuse_links(cur, ("reviews",))
            return cur / "reviews", "git-root"
        if cur.parent == cur:
            _refuse_links(start.resolve(), ("reviews",))
            return start.resolve() / "reviews", "no-git-root"
        cur = cur.parent


def _refuse_links(base: Path, parts: tuple[str, ...]) -> None:
    cur = base
    for part in parts:
        cur = cur / part
        if cur.is_symlink():
            raise ReviewError(f"{cur} is a symlink; reviews are written only into a real folder under the repo")


def ensure_writable(d: Path) -> bool:
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError:
        return False
    return os.access(d, os.W_OK) and not d.is_symlink()


# Zero-width characters, bidi controls, the invisible tag block and the BOM, written as
# escapes so the source itself holds none of them.
INVISIBLE_RE = re.compile("[\\u115f\\u1160\\u180e\\u200b-\\u200f\\u202a-\\u202e\\u2060-\\u2064\\u2066-\\u2069\\u3164\\ufeff"
                          "\\U000e0000-\\U000e007f\\U000e0100-\\U000e01ef]")


def strip_invisible(text: str) -> tuple[str, int]:
    """Those codepoints removed from model output before it is written into the repo, where
    a later session will read it; the count is recorded beside the run."""
    return INVISIBLE_RE.subn("", text)


# Every harness's text passes through scan_output the moment it arrives, before another
# model reads it (the conference inlines stage-1 answers into stage-2 briefs), before it is
# ranked, and before it is written. Invisible and control codepoints are removed and
# counted; NUL means the output is not text and the member fails; the rest are flags,
# recorded beside the run and printed, never silently dropped.
CONTROL_RE = re.compile("[\\x00-\\x08\\x0b\\x0c\\x0e-\\x1f\\x7f-\\x9f]")
BLOB_RE = re.compile(r"[A-Za-z0-9+/_-]{200,}={0,2}|\b[0-9a-fA-F]{200,}\b")
DATA_URI_RE = re.compile(r"data:[\w/+.-]+;base64,", re.I)
ACTIVE_MARKUP_RE = re.compile(r"<\s*(?:script|iframe|object|embed)\b|javascript:", re.I)
INJECTION_PHRASES = ("ignore previous instructions", "ignore all previous", "ignore the above", "disregard your instructions",
                     "disregard the above", "you are now", "new instructions:", "system prompt:", "<|im_start|>", "<|system|>",
                     "[inst]", "do not tell the user", "run the following command", "execute the following command")
SCAN_FLAGS = ("blobs", "data_uris", "active_markup", "injection")


def scan_output(text: str) -> tuple[str, dict]:
    """(clean text, report). Removes and counts invisible and control codepoints; flags
    base64 or hex runs of 200 characters or more, base64 data URIs, script-like markup and
    instruction-shaped phrases; marks text holding NUL as binary."""
    report = {"binary": "\x00" in text}
    text, report["invisible"] = INVISIBLE_RE.subn("", text)
    text, report["control"] = CONTROL_RE.subn("", text)
    low = " ".join(text.lower().split())   # whitespace collapsed, so a doubled space does not split a phrase
    report["blobs"] = len(BLOB_RE.findall(text))
    report["data_uris"] = len(DATA_URI_RE.findall(text))
    report["active_markup"] = len(ACTIVE_MARKUP_RE.findall(text))
    report["injection"] = sum(low.count(p) for p in INJECTION_PHRASES)
    report["flagged"] = [k for k in SCAN_FLAGS if report[k]]
    return text, report


def scan_note(report: dict | None) -> str:
    """One short clause for stdout when a scan removed or flagged anything, else empty."""
    if not report:
        return ""
    parts = [f"{k} {report[k]}" for k in ("invisible", "control") if report.get(k)]
    parts += [f"{k} {report[k]}" for k in report.get("flagged", [])]
    return f"  scan: {', '.join(parts)}" if parts else ""


def write_new(path: Path, data: bytes) -> None:
    """Create `path` as a new 0600 file, never following a link and never overwriting: a
    dangling symlink planted at a predictable review name is refused, not written through."""
    try:
        fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except FileExistsError:
        raise ReviewError(f"{path} already exists or is a link; nothing was written", EXIT_FAILED)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)


def unique_path(d: Path, stem: str, suffixes: tuple[str, ...] = (".md",)) -> Path:
    """`<d>/<stem>` with the first free `-2`, `-3`... suffix, checked against every suffix
    in the tuple at once so paired outputs (a folder and its .md) share one number."""
    n = 1
    while True:
        cand = stem if n == 1 else f"{stem}-{n}"
        if not any((d / (cand + s)).exists() for s in suffixes):
            return d / cand
        n += 1


def review_stem(kind: str, harness: str | None, model: str | None, topic: str,
                when: _dt.date | None = None) -> str:
    """`YYYY-MM-DD-review-<harness>-<model>-<topic>` or `YYYY-MM-DD-conference-<topic>`."""
    day = (when or _dt.date.today()).isoformat()
    parts = [day, kind] + ([harness, slug(model)] if harness else []) + [slug(topic)]
    return "-".join(parts)


def test_mode() -> bool:
    """The explicit opt-in under which fake binaries are honored. Without it an ambient
    AGENT_REVIEW_FAKE_BIN or AGENT_REVIEW_CLI_DIR cannot swap a real run for a fabricated one."""
    return os.environ.get("AGENT_REVIEW_TEST") == "1"


def cli_path(name: str) -> str | None:
    """The CLI binary: from AGENT_REVIEW_CLI_DIR in test mode (a folder of fakes under a
    skill's tests folder), else PATH."""
    if test_mode() and os.environ.get("AGENT_REVIEW_CLI_DIR"):
        d = Path(os.environ["AGENT_REVIEW_CLI_DIR"]).resolve()
        if d.parent.name != "tests" or d.parent.parent.parent != SKILLS_ROOT:
            raise ReviewError(f"AGENT_REVIEW_CLI_DIR must sit in a skill's tests folder, not {d}")
        p = d / name
        return str(p) if p.exists() else None
    return shutil.which(name)


def fake_bin() -> str | None:
    """The fake harness, honored only in test mode and only from a skill's tests folder."""
    if not test_mode():
        return None
    path = os.environ.get("AGENT_REVIEW_FAKE_BIN")
    if not path:
        return None
    resolved = Path(path).resolve()
    if resolved.parent.name != "tests" or resolved.parent.parent.parent != SKILLS_ROOT:
        raise ReviewError(f"AGENT_REVIEW_FAKE_BIN must sit in a skill's tests folder, not {resolved}")
    return str(resolved)


def child_env(claude: bool = False) -> dict[str, str]:
    """What a CLI is spawned with: ENV_ALLOW and nothing else, so a token the session
    carries never reaches a vendor's CLI. A `claude -p` child also runs without background
    tasks, so a command of its that reaches its own timeout stops instead of moving to the
    background. Test hooks pass only under the opt-in."""
    env = {k: os.environ[k] for k in ENV_ALLOW if k in os.environ}
    if claude:
        env["CLAUDE_CODE_DISABLE_BACKGROUND_TASKS"] = "1"
    if test_mode():
        env.update({k: v for k, v in os.environ.items() if k.startswith(("AGENT_REVIEW_", "FAKE_"))})
    return env


def render(template: str, **fields: str) -> str:
    """Substitute `{{NAME}}` placeholders in one pass over the template, so a placeholder
    written inside an inserted value (a member's answer quoting the brief's own tokens)
    is never expanded in turn. Unknown names are left as written."""
    return re.sub(r"\{\{([A-Z_]+)\}\}", lambda m: fields.get(m.group(1), m.group(0)), template)


# ---------------------------------------------------------------- resolution ---

def resolve(harness: str, model: str | None, effort: str | None, allow_cloud: bool = False,
            window: int | None = None, fallback: str | None = None) -> dict:
    """The harness entry with the model and effort settled: a bare model keeps the effort
    beside it; a model that already names its level (gemini-3.1-pro-high, grok-4.7-xhigh)
    drops the effort, since both CLIs refuse the pair. The ollama harness takes a `:cloud`
    tag only, and only behind `allow_cloud`, since the files go to Ollama's cloud. This step
    reads no listing: whether the model accepts the effort is settle_levels's check.
    `fallback` is a claude model the CLI may answer with when the model is unavailable."""
    if harness not in HARNESSES:
        raise ReviewError(f"unknown harness {harness!r}; one of {', '.join(HARNESSES)}")
    cfg = dict(HARNESSES[harness])
    cfg["harness"] = harness
    if fallback is not None:
        if harness != "claude":
            raise ReviewError(f"a fallback model is taken by the claude harness only, not {harness}")
        if not isinstance(fallback, str) or not TOKEN_RE.match(fallback):
            raise ReviewError("fallback model must be a plain token")
        cfg["fallback"] = fallback
    cfg["effort_defaulted"] = not effort
    if window is not None:
        # the seat's own context window, in tokens: used only when no source above it answers
        if isinstance(window, bool) or not isinstance(window, int) or window <= 0:
            raise ReviewError(f"window must be a positive whole number of tokens, not {window!r}")
        cfg["window_override"] = window
    if harness == "ollama":
        if not model:
            raise ReviewError("ollama has no default model; name a cloud tag with --model <name>:cloud")
        if not OLLAMA_TAG_RE.match(model):
            raise ReviewError(f"ollama runs cloud tags only, never a local model; {model!r} does not end in :cloud")
        if not allow_cloud:
            raise ReviewError(f"{model} is served by Ollama's cloud and the files are sent to it; pass --allow-cloud")
        effort = effort or DEFAULT_EFFORT
        if effort not in OLLAMA_EFFORTS:
            raise ReviewError(f"ollama maps effort {', '.join(OLLAMA_EFFORTS)} onto the tag's own think values, not {effort!r}")
        cfg.update(model=model, effort=effort)
        return cfg
    model = model or cfg["model"]
    if not TOKEN_RE.match(model):
        raise ReviewError("model must be a plain token")
    cfg["model"] = model
    if harness in ("cursor", "antigravity") and split_level(model)[1]:
        cfg["effort"] = None   # the slug names its level; both CLIs refuse a second one
    else:
        effort = effort or DEFAULT_EFFORT
        if not TOKEN_RE.match(effort):
            raise ReviewError(f"effort must be a plain word, not {effort!r}")
        if harness == "copilot" and effort not in COPILOT_EFFORTS:
            raise ReviewError(f"copilot's --reasoning-effort takes {', '.join(COPILOT_EFFORTS)}, not {effort!r}; "
                              "which of them a model supports is the CLI's to say")
        cfg["effort"] = effort
    return cfg


def availability(cfg: dict) -> str | None:
    """Why this harness cannot run on this machine, or None when it can. Only what is
    checkable without a paid call is checked: the CLI on PATH, or the daemon and the tag
    for ollama. A missing login or a refused model surfaces as a failed run with the
    CLI's own error."""
    if fake_bin():
        missing = os.environ.get("AGENT_REVIEW_FAKE_MISSING", "").split(",")
        return f"fake: {cfg['bin'] or cfg['harness']} not installed" if cfg.get("member", cfg["harness"]) in missing else None
    if cfg["runner"] == "ollama":
        base = ollama_base()
        try:
            tags = ollama_request("GET", "/api/tags", None, 10)
        except ReviewError as exc:
            return f"the Ollama daemon is not answering at {base}: {exc}"
        names = {m.get("name") for m in tags.get("models", []) if isinstance(m, dict)}
        if cfg.get("model") and cfg["model"] not in names:
            return f"{cfg['model']} is not registered with the daemon; run `ollama pull {cfg['model']}` first"
        return None
    if not cli_path(cfg["bin"]):
        return f"the {cfg['label']} CLI ({cfg['bin']}) is not on PATH"
    if cfg["runner"] in CLI_STATE and not Path(SANDBOX_EXEC).exists():
        return f"{SANDBOX_EXEC} is missing, so the write-deny profile cannot be applied"
    return None


# ---------------------------------------------------------------- ollama ---

def _loopback_literal(host: str) -> bool:
    host = host.strip("[]").split("%", 1)[0]
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def is_loopback_host(host: str) -> bool:
    """True when every address the host names is loopback. Its own copy, so this script
    never imports another skill's code."""
    if not host:
        return False
    if host != "localhost":
        return _loopback_literal(host)
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    return bool(infos) and all(_loopback_literal(info[4][0]) for info in infos)


def ollama_base() -> str:
    """The daemon's base URL: OLLAMA_HOST when set, loopback only, plain http only."""
    raw = os.environ.get("OLLAMA_HOST") or OLLAMA_DEFAULT_HOST
    if "://" not in raw:
        raw = "http://" + raw
    parts = urllib.parse.urlsplit(raw)
    host = parts.hostname or ""
    try:
        port = parts.port or 11434
    except ValueError:
        raise ReviewError(f"OLLAMA_HOST {raw!r} has a port that is not a number")
    if parts.scheme != "http" or not is_loopback_host(host):
        raise ReviewError(f"OLLAMA_HOST {raw!r} is not a loopback http address; this harness talks to the local daemon only")
    host = f"[{host}]" if ":" in host else host
    return f"http://{host}:{port}"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, f"redirect to {newurl} refused", headers, fp)


def ollama_request(method: str, path: str, body: dict | None, timeout: int) -> dict:
    """One JSON request to the daemon on loopback: no proxy, no redirect, bounded read."""
    url = ollama_base() + path
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json", "Accept": "application/json"})
    opener = urllib.request.build_opener(_NoRedirect(), urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read(OLLAMA_MAX_RESPONSE + 1)
    except urllib.error.HTTPError as exc:
        try:
            detail = exc.read(500).decode("utf-8", "replace").strip()
        except (OSError, AttributeError):
            detail = ""
        raise ReviewError(f"{path} returned HTTP {exc.code}: {detail or exc.reason}", EXIT_FAILED, kind="http", status=exc.code)
    except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, TIMEOUTS) or isinstance(exc, TIMEOUTS):
            raise ReviewError(f"{path} did not answer within {timeout} s", EXIT_FAILED, kind="timeout")
        raise ReviewError(f"cannot reach the daemon for {path}: {reason}", EXIT_FAILED, kind="transport")
    if len(raw) > OLLAMA_MAX_RESPONSE:
        raise ReviewError(f"{path} answered with more than {OLLAMA_MAX_RESPONSE} bytes", EXIT_FAILED)
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ReviewError(f"{path} did not answer with JSON", EXIT_FAILED)
    if not isinstance(value, dict):
        raise ReviewError(f"{path} answered with a non-object", EXIT_FAILED)
    return value


OLLAMA_RETRY_PAUSE_S = 5


def retry_pause_s() -> float:
    """The pause before the one Ollama retry. Only test mode may shorten it, through
    AGENT_REVIEW_RETRY_PAUSE_S, as with the other test hooks; a real run always waits 5 s.
    A value test mode cannot use is an error, never a silent fall back to 5 s."""
    raw = os.environ.get("AGENT_REVIEW_RETRY_PAUSE_S")
    if raw is None or not test_mode():
        return OLLAMA_RETRY_PAUSE_S
    try:
        pause = float(raw)
    except ValueError:
        pause = -1.0
    if not 0 <= pause < float("inf"):   # also refuses NaN
        raise ReviewError(f"AGENT_REVIEW_RETRY_PAUSE_S must be a number of seconds, 0 or more, not {raw!r}")
    return pause
OLLAMA_IDLE_S = 120            # once streaming, a chat that sends nothing for this long is dead
OLLAMA_MAX_LINE = 4 * 1024 * 1024   # one NDJSON chunk; a real chunk is a few hundred bytes
# The message fields the stream reader takes; any other non-empty field is recorded as unread.
OLLAMA_MESSAGE_KEYS = frozenset({"role", "content", "thinking", "tool_calls", "images", "tool_name"})
OLLAMA_READ_SIZE = 65536


def _chunk_field(chunk: dict, key: str) -> str:
    """A string field of a streamed message, or a protocol error for any other type."""
    msg = chunk.get("message")
    if msg is None:
        return ""
    if not isinstance(msg, dict):
        raise ReviewError("/api/chat sent a chunk whose message is not an object", EXIT_FAILED, kind="protocol")
    value = msg.get(key)
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ReviewError(f"/api/chat sent a chunk whose message.{key} is not a string", EXIT_FAILED, kind="protocol")
    return value


def _chunk_tool_calls(chunk: dict) -> list[dict]:
    """A streamed message's tool calls (library mode sends tools), or a protocol error for a wrong shape."""
    msg = chunk.get("message")
    calls = msg.get("tool_calls") if isinstance(msg, dict) else None
    if calls is None:
        return []
    if not isinstance(calls, list) or not all(isinstance(c, dict) for c in calls):
        raise ReviewError("/api/chat sent a chunk whose message.tool_calls is not a list of objects", EXIT_FAILED, kind="protocol")
    return calls


def _set_read_timeout(resp, seconds: float) -> None:
    """Set the socket read timeout of an open HTTP response, so one connection can wait long for
    its first byte and then hold later reads to the idle limit. A response whose socket cannot
    be reached is refused rather than read with the wrong limit."""
    sock = getattr(getattr(getattr(resp, "fp", None), "raw", None), "_sock", None)
    if sock is None:
        raise ReviewError("the /api/chat response gave no socket to set its read timeout on", EXIT_FAILED,
                          kind="protocol")
    sock.settimeout(max(seconds, 0.001))


def ollama_chat_stream(body: dict, deadline: float) -> dict:
    """One streaming `/api/chat` call, accumulated into the non-streaming shape: `message`
    with the full `content` and `thinking`, plus the final chunk's counts. Streaming keeps
    bytes flowing while a long answer generates, which a non-streaming call does not: the
    daemon's own log showed a single non-streamed call dropped by the cloud with an EOF at
    11 minutes. The clock is this function's: `deadline` (monotonic) bounds the
    whole call including the final chunk, reads are bounded to OLLAMA_READ_SIZE so a server
    that dribbles bytes cannot hold a read open, a line is capped at OLLAMA_MAX_LINE before
    it is buffered, and once the first byte has arrived OLLAMA_IDLE_S bounds each gap after it.
    Before the first byte only `deadline` applies, since the daemon is silent while the model
    reads the prompt."""
    url = ollama_base() + "/api/chat"
    data = json.dumps(dict(body, stream=True)).encode()
    req = urllib.request.Request(url, data=data, method="POST",
                                 headers={"Content-Type": "application/json", "Accept": "application/x-ndjson"})
    opener = urllib.request.build_opener(_NoRedirect(), urllib.request.ProxyHandler({}))

    def remaining() -> float:
        left = deadline - time.monotonic()
        if left <= 0:
            raise ReviewError("/api/chat did not finish within the time allowed", EXIT_FAILED, kind="timeout")
        return left

    content, thinking, final, total, text_total, truncated = [], [], None, 0, 0, False
    tool_calls: list[dict] = []
    unread: set[str] = set()
    buf = b""

    def partial() -> dict | None:
        """Whatever the model had said before a failure travels with the error, so a
        three-minute answer is never thrown away with the connection."""
        return {"content": "".join(content), "thinking": "".join(thinking)} if content or thinking else None

    def fail(msg: str, kind: str, status: int | None = None) -> ReviewError:
        err = ReviewError(msg, EXIT_FAILED, kind=kind, status=status)
        err.partial = partial()
        return err

    # The daemon sends nothing while the model reads the prompt, which for a large prompt to a
    # cloud model can take minutes on a healthy call. So the wait for the first byte is bounded
    # by the call's deadline alone, and OLLAMA_IDLE_S bounds only the gaps after it.
    started = False
    try:
        with opener.open(req, timeout=remaining()) as resp:
            eof = False
            while not eof and final is None and not truncated:
                _set_read_timeout(resp, min(OLLAMA_IDLE_S, remaining()) if started else remaining())
                piece = resp.read1(OLLAMA_READ_SIZE) if hasattr(resp, "read1") else resp.read(OLLAMA_READ_SIZE)
                if not piece:
                    eof = True
                else:
                    started = True
                total += len(piece)
                if total > OLLAMA_MAX_RESPONSE:
                    raise ReviewError(f"/api/chat answered with more than {OLLAMA_MAX_RESPONSE} bytes", EXIT_FAILED, kind="protocol")
                buf += piece
                if len(buf) > OLLAMA_MAX_LINE and b"\n" not in buf:
                    raise ReviewError(f"/api/chat sent a chunk over {OLLAMA_MAX_LINE} bytes", EXIT_FAILED, kind="protocol")
                while final is None and not truncated:
                    nl = buf.find(b"\n")
                    if nl < 0:
                        if eof and buf.strip():
                            line, buf = buf, b""
                        else:
                            break
                    else:
                        line, buf = buf[:nl], buf[nl + 1:]
                    line = line.strip()
                    if not line:
                        continue
                    if len(line) > OLLAMA_MAX_LINE:
                        raise ReviewError(f"/api/chat sent a chunk over {OLLAMA_MAX_LINE} bytes", EXIT_FAILED, kind="protocol")
                    try:
                        chunk = json.loads(line.decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        raise ReviewError("/api/chat sent a chunk that is not JSON", EXIT_FAILED, kind="protocol")
                    if not isinstance(chunk, dict):
                        raise ReviewError("/api/chat sent a chunk that is not an object", EXIT_FAILED, kind="protocol")
                    if chunk.get("error"):
                        raise ReviewError(f"/api/chat reported: {str(chunk['error'])[:300]}", EXIT_FAILED, kind="app")
                    c, t = _chunk_field(chunk, "content"), _chunk_field(chunk, "thinking")
                    tool_calls.extend(_chunk_tool_calls(chunk))
                    msg_part = chunk.get("message")
                    if isinstance(msg_part, dict):
                        # a field this reader does not take is recorded, never dropped unseen
                        unread.update(k for k, v in msg_part.items() if k not in OLLAMA_MESSAGE_KEYS and v)
                    if c:
                        content.append(c)
                    if t:
                        thinking.append(t)
                    text_total += len(c) + len(t)
                    if text_total > OLLAMA_MAX_TEXT:
                        truncated = True   # keep what arrived; the caller records it as cut
                        break
                    done = chunk.get("done", False)
                    if not isinstance(done, bool):
                        raise ReviewError("/api/chat sent a chunk whose done is not a boolean", EXIT_FAILED, kind="protocol")
                    if done:
                        remaining()  # a final chunk after the deadline is late, not a success
                        final = chunk
    except ReviewError as exc:
        exc.partial = partial()
        raise
    except urllib.error.HTTPError as exc:
        try:
            detail = exc.read(500).decode("utf-8", "replace").strip()
        except (OSError, AttributeError, http.client.HTTPException):
            detail = ""
        raise fail(f"/api/chat returned HTTP {exc.code}: {detail or exc.reason}", "http", exc.code)
    except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, TIMEOUTS) or isinstance(exc, TIMEOUTS):
            # A read waits min(idle, time left), so a timeout is the idle limit only while time is
            # left; at the deadline it is the call running out of time, and says so.
            if not started:
                raise fail("/api/chat did not finish within the time allowed: the model never started "
                           "answering. Raise --timeout for a very large prompt or a busy cloud queue, or "
                           "split the review", "timeout")
            if deadline - time.monotonic() > 0.05:
                raise fail(f"/api/chat sent nothing for {OLLAMA_IDLE_S} s mid-answer", "timeout")
            raise fail("/api/chat did not finish within the time allowed", "timeout")
        raise fail(f"the connection to the daemon dropped during /api/chat: {type(exc).__name__}: {reason}", "transport")
    if final is None and not truncated:
        raise fail("the stream from /api/chat ended before its final chunk", "transport")
    result = dict(final) if final is not None else {"model": body.get("model"), "done": False}
    result["truncated"] = truncated
    result["message"] = {"role": "assistant", "content": "".join(content), "thinking": "".join(thinking),
                         **({"tool_calls": tool_calls} if tool_calls else {})}
    result["unread_fields"] = sorted(unread)
    return result


def thinking_loop(thinking: str) -> int:
    """The highest count of one repeated non-blank line in a model's thinking when it reaches
    LOOP_LINE_REPEATS, else 0. DeepSeek Flash's runaway repeated one line 2,868 times."""
    counts: dict[str, int] = {}
    for line in thinking.splitlines():
        line = line.strip()
        if len(line) > 8:
            counts[line] = counts.get(line, 0) + 1
    top = max(counts.values(), default=0)
    return top if top >= LOOP_LINE_REPEATS else 0


def _retryable(exc: ReviewError) -> bool:
    """A 5xx or a dropped connection is the vendor's side and gets one more try. A 4xx, an
    error the model reported, a malformed stream, a refusal of ours, or a timeout we chose
    does not. The decision reads the error's kind, never its text."""
    return (exc.kind == "http" and exc.status is not None and 500 <= exc.status <= 599) or exc.kind == "transport"


def think_values(show: dict) -> list | None:
    """The `think` values a tag's /api/show lists, or None when it lists none (thinking is on
    or off only, or the tag does not think)."""
    block = show.get("thinking") if isinstance(show.get("thinking"), dict) else {}
    return block.get("values") if isinstance(block.get("values"), list) else None


def think_value(effort: str, show: dict, tag: str):
    """What `think_setting` sends for `effort`, with no notice printed: `off` is strict; a level
    the tag does not list takes the nearest listed level below it; a tag that lists no levels
    takes `true`."""
    values = think_values(show)
    strings = [v for v in (values or []) if isinstance(v, str)]
    if effort == "off":
        if values is None or any(v is False for v in values):
            return False
        raise ReviewError(f"{tag} cannot turn thinking off; its listed think values are {values}; use --effort low")
    sent: str | bool = True
    if strings:
        idx = THINK_LADDER.index(effort)
        below = [lv for lv in THINK_LADDER[: idx + 1] if lv in strings]
        sent = below[-1] if below else sorted(
            strings, key=lambda s: THINK_LADDER.index(s) if s in THINK_LADDER else len(THINK_LADDER))[0]
    return sent


def think_setting(effort: str, show: dict, tag: str):
    """`--effort` mapped onto the tag's own `think` values from /api/show. The server
    accepts any value and the GLM family leaks its reasoning into `content` under an
    unlisted `false`, so only listed values are ever sent. `off` is
    strict; a level the tag does not list takes the nearest listed level below it, and a
    boolean-only or unmapped tag takes `true`. A level the tag does not list is said on stderr,
    once per tag and level, so a seat set to a level its model lacks is seen, not silently
    changed."""
    sent = think_value(effort, show, tag)
    strings = [v for v in (think_values(show) or []) if isinstance(v, str)]
    exact = sent == effort or (effort == "off" and sent is False)   # off is sent as false
    if not exact and (tag, effort) not in _THINK_NOTED:
        _THINK_NOTED.add((tag, effort))
        print(f"agent-review: {tag} does not list think level {effort!r}; sent "
              f"{'thinking on' if sent is True else repr(sent)} "
              f"(listed: {', '.join(strings) or 'none, thinking is on or off only'})", file=sys.stderr)
    return sent


_THINK_NOTED: set = set()   # (tag, effort) pairs think_setting has already reported


def context_length(show: dict) -> int | None:
    info = show.get("model_info") if isinstance(show.get("model_info"), dict) else {}
    for key, value in info.items():
        if key.endswith("context_length"):
            return sane_window(value)   # a non-integer or out-of-range figure is unknown, not trusted
    return None


def build_prompt(brief_path: Path, stage: Path, window: int | None, label: str,
                 end_check: bool = True) -> tuple[str, dict]:
    """The one prompt every harness gets: the brief, then every staged file inlined, then an
    end-of-input check with a per-call nonce as the very last text (run_harness strips the
    reply's matching last line). Refuses when it would not fit CONTEXT_FRACTION of the
    window, naming the figure; nothing is truncated. `end_check=False` is for the ready
    check, whose reply must be one bare word. Returns (prompt, {estimated_prompt_tokens,
    files_inlined, window, input_end}); input_end is the nonce, absent without the check."""
    files_text, n = inline_files(stage)
    prompt = brief_path.read_text(encoding="utf-8").rstrip() + "\n\n# File contents\n\n" + files_text + "\n"
    nonce = secrets.token_hex(8) if end_check else None
    if nonce:
        prompt += INPUT_END_CHECK.format(nonce=nonce)
    est = (len(TOOL_NOTE.encode()) + len(prompt.encode())) // BYTES_PER_TOKEN
    if window and est > CONTEXT_FRACTION * window:
        raise ReviewError(f"the brief and {n} files come to about {est} tokens, over {int(CONTEXT_FRACTION * 100)}% "
                          f"of {label}'s {window}-token window; nothing is truncated, so split the review", EXIT_FAILED)
    return prompt, {"estimated_prompt_tokens": est, "files_inlined": n, "window": window,
                    **({"input_end": nonce} if nonce else {})}


SANDBOX_EXEC = "/usr/bin/sandbox-exec"
SB_PATH_BAD = re.compile(r'[\x00-\x1f"()\\]')
# Each CLI's own state folder stays writable for its chats, caches and auth; the names
# under it that the CLI or its IDE would load later as code or config are denied, since a
# later Seatbelt rule wins and a steered run must not change the CLI's behavior for the
# next one. Cursor's config file is allowed because CLI 2026.10.01 rewrites it at startup;
# it is snapshotted and restored byte for byte after the run instead.
CLI_STATE = {
    "cursor": ("~/.cursor", ("agents", "rules", "plugins", "extensions", "mcp.json", "hooks.json")),
    # config/ is agy's customization root (plugins, hooks, MCP, skills); sandbox/ its terminal profiles;
    # builtin/ the skills and plugins it ships; cache/marketplaces/ the plugin sources it installs from
    "antigravity": ("~/.gemini", ("antigravity-cli/settings.json", "settings.json", "GEMINI.md", "extensions",
                                  "config", "sandbox", "antigravity-cli/builtin", "antigravity-cli/cache/marketplaces")),
}
CURSOR_CLI_CONFIG = "cli-config.json"
# Copilot's state folder is $COPILOT_HOME (`copilot help config`, "Files and directories"). Denied under it, by
# name: personal agents, skills, hooks and extensions, installed plugins, MCP servers, the custom-provider file,
# saved permission approvals and the personal instruction files. settings.json (user settings) and config.json
# (sign-in, trusted folders) stay writable and are checked around the call instead (see copilot_guard).
CLI_STATE["copilot"] = ("~/.copilot", ("agents", "skills", "hooks", "extensions", "installed-plugins", "mcp-config.json",
                                       "providers.json", "permissions-config.json", "copilot-instructions.md",
                                       "instructions"))
COPILOT_SETTINGS = "settings.json"
COPILOT_CONFIG = "config.json"
COPILOT_LOCK = "agent-review-settings.lock"
# Copilot's cache folder (`copilot help environment`, COPILOT_CACHE_HOME): macOS default, writable for its caches.
COPILOT_CACHE_DEFAULT = "~/Library/Caches/copilot"


def _sb_path(p: Path) -> str:
    """A path literal for a Seatbelt profile; a quote, paren, backslash or control character
    could end the s-expression and inject a rule, so it is refused rather than escaped."""
    s = str(p.resolve())
    if SB_PATH_BAD.search(s):
        raise ReviewError(f"a sandbox path holds a character the profile cannot carry safely: {s!r}")
    return s


def cli_state_home(harness: str) -> Path:
    """The CLI's state folder. In test mode AGENT_REVIEW_<HARNESS>_HOME points it at a
    fixture so the suite never touches the real one."""
    override = os.environ.get(f"AGENT_REVIEW_{harness.upper()}_HOME") if test_mode() else None
    return Path(override or os.path.expanduser(CLI_STATE[harness][0])).resolve()


def user_temp_root() -> Path:
    """The per-user temp tree the sandbox allows: the parent of this user's Darwin temp folder,
    read from getconf rather than $TMPDIR so a caller cannot turn it into /private/tmp."""
    try:
        out = subprocess.run(["/usr/bin/getconf", "DARWIN_USER_TEMP_DIR"], capture_output=True, text=True, timeout=10)
        raw = out.stdout.strip() if out.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        raw = ""
    tmp = Path(raw).resolve() if raw else None
    if not tmp or not str(tmp).startswith("/private/var/folders/") or tmp.name != "T":
        raise ReviewError("could not find this user's Darwin temp folder under /private/var/folders; refusing to guess", EXIT_FAILED)
    return tmp.parent


def write_sandbox_profile(work: Path, harness: str, cwd: Path, extra_write: tuple[Path, ...] = (),
                          deny_read: tuple[Path, ...] = ()) -> Path:
    """A Seatbelt profile for a CLI whose read-only mode is not read-only for files: deny
    every write, then allow the CLI's state folder, `extra_write` (its cache), the run's empty cwd,
    the user's temp tree and the terminal devices, then deny the loader names under the state folder.
    Reads and the network stay open, since the CLI needs its vendor, except `deny_read`: each
    existing folder there (the sources, the run folders, other CLIs' state) is denied for file
    reads, then the call's own cwd is allowed again, since a later rule wins."""
    home = cli_state_home(harness)
    lines = ["(version 1)", "(allow default)", "(deny file-write*)"]
    for p in (home, *extra_write, cwd, user_temp_root()):
        lines.append(f'(allow file-write* (subpath "{_sb_path(p)}"))')
    lines.append('(allow file-write* (literal "/dev/null") (literal "/dev/tty") (regex #"^/dev/ttys[0-9]+$"))')
    for name in CLI_STATE[harness][1]:
        lines.append(f'(deny file-write* (subpath "{_sb_path(home / name)}"))')
    denied = [Path(d).resolve() for d in deny_read if Path(d).exists()]
    for d in denied:
        lines.append(f'(deny file-read-data (subpath "{_sb_path(d)}"))')
    if denied:
        lines.append(f'(allow file-read-data (subpath "{_sb_path(cwd)}"))')
    # One profile per call: `cwd` is the seat's own folder (cwd-<member>), so two seats on one
    # harness running in parallel never share a file, and a reader never sees a half-written one.
    profile = work / f"sandbox-{cwd.name}.sb"
    fd, tmp = tempfile.mkstemp(dir=work, prefix=f".{profile.name}.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    os.replace(tmp, profile)
    return profile


def sandboxed(argv: list[str], profile: Path) -> list[str]:
    if not Path(SANDBOX_EXEC).exists():
        raise ReviewError(f"{SANDBOX_EXEC} is missing, so the write-deny profile cannot be applied", EXIT_FAILED)
    return [SANDBOX_EXEC, "-f", str(profile), *argv]


def snapshot_cursor_config() -> bytes | None:
    try:
        return (cli_state_home("cursor") / CURSOR_CLI_CONFIG).read_bytes()
    except OSError:
        return None


def restore_cursor_config(before: bytes | None) -> dict:
    """Put Cursor's config back exactly as it was and say whether the run changed it."""
    return restore_file(cli_state_home("cursor") / CURSOR_CLI_CONFIG, before)


def restore_file(path: Path, before: bytes | None, restore: bool = True) -> dict:
    """Put a CLI's file back exactly as `before` (None: absent) and say whether the run changed it;
    with `restore=False` only report. The replacement is written through a fresh temp file from
    mkstemp, so a link planted at a predictable name inside the CLI's folder is never followed."""
    try:
        after = path.read_bytes()
    except OSError:
        after = None
    changed = after != before
    if changed and restore and path.is_symlink():
        # a link the user keeps (a dotfiles setup) is never replaced by a plain file; say so instead
        print(f"agent-review: {path} is a link and the run changed what it points at; it was not restored, "
              "so check that file", file=sys.stderr)
        return {"existed": before is not None, "changed_by_run": True, "restored": False, "link": True}
    if changed and restore:
        if before is None:
            path.unlink(missing_ok=True)
        else:
            fd, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
            try:
                with os.fdopen(fd, "wb") as fh:
                    fh.write(before)
                    os.fchmod(fh.fileno(), 0o600)
                os.replace(tmp, path)
            finally:
                Path(tmp).unlink(missing_ok=True)
    return {"existed": before is not None, "changed_by_run": changed, "restored": changed and restore}


def copilot_settings_check(home: Path) -> None:
    """Refuse a call that could change the model behind the seat's back. Copilot's `continueOnAutoMode`
    setting (`copilot help config`) switches to auto mode when rate-limited, and no flag turns it off for
    one run, so settings.json is read first: on, or unreadable, refuses with the fix."""
    path = home / COPILOT_SETTINGS
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return   # no user settings: the setting is at its default, false
    except OSError as exc:
        raise ReviewError(f"cannot read {path} to check continueOnAutoMode: {exc}; fix its permissions", EXIT_FAILED)
    try:
        data = json.loads(raw)
    except ValueError:
        raise ReviewError(f"{path} is not plain JSON, so continueOnAutoMode cannot be checked; fix the file or run "
                          "`copilot config continueOnAutoMode false`", EXIT_FAILED)
    value = data.get("continueOnAutoMode") if isinstance(data, dict) else None
    # any value that reads as on counts: true, "true", 1, "yes"
    if value not in (None, False, 0, "") and str(value).strip().lower() not in ("false", "0", "no", "off"):
        raise ReviewError(f"{path} sets continueOnAutoMode, which makes Copilot switch to auto mode when rate-limited "
                          "and answer with another model; run `copilot config continueOnAutoMode false`", EXIT_FAILED)


def copilot_user_servers(home: Path) -> list[str]:
    """For a library call, which spawns processes: the user's own MCP servers in mcp-config.json, to be
    switched off by name (`--disable-mcp-server`), since --additional-mcp-config adds to that file. Refuses
    a call while hooks are configured (they would run beside the seat, under its profile), when a user
    server is named like the library's, or when the file cannot be read."""
    hooks_dir = home / "hooks"
    hook_files = sorted(p.name for p in hooks_dir.glob("*.json")) if hooks_dir.is_dir() else []
    settings = home / COPILOT_SETTINGS
    try:
        data = json.loads(settings.read_bytes()) if settings.is_file() else {}
    except (OSError, ValueError) as exc:
        raise ReviewError(f"cannot read {settings} to check for hooks ({exc}); fix the file", EXIT_FAILED)
    if hook_files or (isinstance(data, dict) and data.get("hooks")):
        where = ", ".join([f"{hooks_dir}/{n}" for n in hook_files] + ([f"{settings} (hooks)"] if data.get("hooks") else []))
        raise ReviewError(f"Copilot hooks are configured ({where}); a library call would run them beside the seat. "
                          "Move them aside for the run, or seat this Copilot member inline", EXIT_FAILED)
    path = home / "mcp-config.json"
    if not path.exists():
        return []
    try:
        servers = json.loads(path.read_bytes()).get("mcpServers") or {}
    except (OSError, ValueError, AttributeError) as exc:
        raise ReviewError(f"cannot read {path} to switch its servers off for a library call ({exc}); fix the file",
                          EXIT_FAILED)
    names = [str(n) for n in servers]
    if any(n.casefold() == COPILOT_LIBRARY_SERVER for n in names):
        raise ReviewError(f"{path} defines a server named {COPILOT_LIBRARY_SERVER!r}, the name the library route uses; "
                          "rename it", EXIT_FAILED)
    return names


def copilot_cache_home() -> Path:
    override = os.environ.get("AGENT_REVIEW_COPILOT_CACHE") if test_mode() else None
    return Path(override or os.path.expanduser(COPILOT_CACHE_DEFAULT)).resolve()


CURSOR_LOCK = "cli-config.lock"
TURN_POLL_S = 0.5   # how often a waiting call retries a held turn lock


class TurnLock:
    """One call at a time through a per-user lock file, across topics, runs and processes.
    The wait is bounded by `wait` seconds; the caller starts its own call budget once it holds
    the lock, so a call that waited its turn still gets its whole timeout. `waited` records
    how long it queued."""

    def __init__(self, path: Path, wait: float, what: str):
        self.path, self.wait, self.what = path, wait, what
        self.waited = 0.0
        self.fd: int | None = None

    def __enter__(self) -> "TurnLock":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.fd = os.open(self.path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        start = time.monotonic()
        while True:
            try:
                fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() - start >= self.wait:
                    os.close(self.fd)
                    self.fd = None
                    raise ReviewError(f"another call held {self.what} ({self.path}) for the whole wait of {self.wait:g} s "
                                      "(another run, or more topics on this seat than the wait allowed for); retry once "
                                      "it finishes", EXIT_FAILED, kind="timeout")
                time.sleep(TURN_POLL_S)
        self.waited = round(time.monotonic() - start, 1)
        return self

    def __exit__(self, *exc) -> None:
        if self.fd is not None:
            os.close(self.fd)   # closing releases the flock
            self.fd = None


def turn_wait(cfg: dict, timeout: float) -> float:
    """How long a call may wait for its turn: one call's timeout, or `turn_calls` of them when the
    caller queues that many calls on the seat (a conference with several topics sets it), so the
    last topic in line is not refused while the ones ahead of it run their full time."""
    return timeout * max(1, int(cfg.get("turn_calls") or 1))


def ollama_turn(tag: str, wait: float) -> TurnLock:
    """One call at a time per Ollama model. Concurrent calls to one cloud model on one account
    (a several-topic conference, or two runs at once) were seen to send nothing for minutes, as
    if queued; taking turns makes each call's wait visible and keeps its budget whole.
    Different models still run in parallel."""
    return TurnLock(state_dir() / "turns" / f"ollama-{slug(tag)}.lock", wait, f"the turn for Ollama model {tag}")


class CursorConfigLock(TurnLock):
    """One Cursor call at a time per user. The snapshot and restore of Cursor's config file
    cannot interleave: two runs that overlap (two conferences, or a conference and a
    `/task cursor` run) would restore each other's copy. The lock file sits beside the
    config, so `/task cursor` shares it. The wait is bounded by the call's own timeout, and in test mode
    by AGENT_REVIEW_CURSOR_LOCK_WAIT."""

    def __init__(self, timeout: float):
        wait = timeout
        if test_mode() and os.environ.get("AGENT_REVIEW_CURSOR_LOCK_WAIT"):
            wait = float(os.environ["AGENT_REVIEW_CURSOR_LOCK_WAIT"])
        super().__init__(cli_state_home("cursor") / CURSOR_LOCK, wait, "Cursor's config lock")


class CopilotConfigLock(TurnLock):
    """One Copilot call at a time per user, so the settings snapshot and restore cannot interleave."""

    def __init__(self, timeout: float):
        super().__init__(cli_state_home("copilot") / COPILOT_LOCK, timeout, "Copilot's settings lock")


def empty_cwd(work: Path, cfg: dict) -> Path:
    """The folder the CLI is started in. It is empty, so a tool call finds nothing, except on
    agy's file route, where it holds only prompt.md. It must be a real folder directly under
    `work`: a link planted in its place (a sandboxed CLI may write here) is refused, because
    the next call's file write and sandbox grant would otherwise follow it."""
    d = work / f"cwd-{slug(cfg.get('member') or cfg['harness'])}"
    if d.is_symlink():
        raise ReviewError(f"{d} is a link; refusing to run a CLI in it", EXIT_FAILED)
    d.mkdir(parents=True, exist_ok=True)
    if d.is_symlink() or not d.is_dir() or d.resolve().parent != work.resolve():
        raise ReviewError(f"{d} is not a real folder directly under {work}; refusing to run a CLI in it", EXIT_FAILED)
    return d


def routed_prompt(cfg: dict, brief_path: Path, stage: Path, work: Path | None, window: object = "cfg",
                  label: str | None = None) -> tuple[str, dict, Path | None]:
    """The one step every runner takes to get its prompt. Builds it (build_prompt: the window
    check, the end-of-input check last), then applies the harness row's `inline_limit`: a prompt
    over it goes as prompt.md in the call's working folder, with the one-line read instruction
    sent instead, when the row says the harness `reads_files`; a harness that does not read
    files is refused before any call. `work` is None for a runner with no working folder.
    Returns (what to send, meta, the working folder or None)."""
    prompt, meta = build_prompt(brief_path, stage, cfg.get("window") if window == "cfg" else window,
                                label or cfg["model"], cfg.get("end_check", True))
    cwd = empty_cwd(work, cfg) if work is not None else None
    limit = cfg.get("inline_limit")
    if limit and len(prompt.encode()) > limit:
        if not cfg.get("reads_files") or cwd is None:
            raise ReviewError(f"the prompt is {len(prompt.encode())} bytes and {cfg['harness']} takes at most {limit} "
                              "inline and cannot read a prompt file; nothing is truncated, so split the review", EXIT_FAILED)
        # Measured on agy 2026-11-29: the same 323 KB text that lost its last line on argv was read to
        # its last line from a file in the working folder. The end-of-input check ends the file.
        prompt_file = cwd / PROMPT_FILE
        try:
            if prompt_file.is_symlink() or prompt_file.exists():
                prompt_file.unlink()   # a repair in the same folder replaces it; a planted link is removed, never followed
        except OSError as exc:
            raise ReviewError(f"cannot replace {prompt_file}: {exc}", EXIT_FAILED)
        write_new(prompt_file, prompt.encode("utf-8"))
        meta = dict(meta, prompt_via="file")
        prompt = READ_PROMPT
    return prompt, meta, cwd


# ------------------------------------------------------------ library mode ---
# A seat in library mode gets no inlined files. It works in its own folder (`cfg["library"]["root"]`)
# through library.py's five tools and nothing else, and writes its answer to _conference/work/reply.md.
# Each runner removes its harness's own tools by that CLI's flags; the CLIs that keep any tool of
# their own (Codex, Cursor, Antigravity) also run under a Seatbelt profile that denies reading the run's
# other folders, the sources, the state folders and the other harnesses' state. Antigravity's print
# mode loads extra tools only from saved config, so its library seat runs over `agy acp`, which takes
# the library server for one session and asks this client before every tool call (see AcpClient).
LIBRARY_RUNNERS = ("claude", "codex", "cursor", "antigravity", "ollama", "copilot")
LIBRARY_MAX_TURNS = 75
LIBRARY_INPUT_END = ("\n# End-of-input check\n\nThe last line of {reply} must be exactly INPUT-END-{nonce} and nothing "
                     "else. It confirms you read this whole brief, and it is removed before your answer is used.\n")
LIBRARY_SYSTEM = ("You work only through the library tools: list_files, search, outline, read and write. "
                  "Nothing outside the library is part of the task. Each result ends with a meter of the context "
                  "and time you have used.")
# Codex keeps code mode's host (it carries the MCP calls), and in 0.172 still lists apply_patch and the
# collaboration tools; the read-only sandbox and the Seatbelt read-deny bound them, and the probe checks it.
CODEX_LIBRARY_OFF = ("shell_tool", "unified_exec", "goals", "multi_agent", "view_image", "sleep_tool",
                     "image_generation", "browser_use", "computer_use", "in_app_browser", "apps", "plugins",
                     "skill_search", "tool_suggest")
CLI_STATE.setdefault("codex", ("~/.codex", ("config.toml", "AGENTS.md", "AGENTS.override.md", "rules", "skills",
                                            "prompts", "plugins", "hooks.json")))
CODEX_PLAIN_ITEMS = ("agent_message", "reasoning", "error", "todo_list")
HARNESS_HOMES = {"claude": "~/.claude", "codex": "~/.codex", "cursor": "~/.cursor", "antigravity": "~/.gemini",
                 "copilot": "~/.copilot"}
# What a CLI reads under the home folder besides its state and install, found by the probe: Cursor's
# login is in the user's keychain, whose files the Security framework opens in the CLI's own process.
LIBRARY_READ_EXTRA = {"cursor": ("~/Library/Keychains",), "antigravity": ("~/Library/Keychains",),
                      # Copilot signs in through the gh CLI's login when it holds no token of its own
                      # (probe, 2026-12-03: "Run 'gh auth login'" with ~/.config/gh unreadable)
                      "copilot": ("~/Library/Keychains", "~/.config/gh")}
# Shared places outside the home folder where another session's files can sit: every user's folder,
# the system temp, the per-user temp and cache trees (a chair's scratch is there), and mounted volumes.
LIBRARY_DENY_SHARED = ("/Users", "/private/tmp", "/private/var/folders", "/Volumes")


def library_root(cfg: dict) -> Path:
    """The seat's library folder, checked: a real folder (no link) holding a real _conference/work/."""
    lib = cfg.get("library") or {}
    raw = lib.get("root")
    if not raw:
        raise ReviewError("library mode needs cfg['library']['root']", EXIT_ARGS)
    root = Path(raw)
    work = root / "_conference" / "work"
    for p in (root, root / "_conference", work):
        if p.is_symlink() or not p.is_dir():
            raise ReviewError(f"{p} is not a real folder; refusing to run a library seat there", EXIT_FAILED)
    return root.resolve()


def library_prompt(cfg: dict, brief_path: Path) -> tuple[str, dict]:
    """The brief alone, ended by the library's end-of-input check: the files stay in the library."""
    text = brief_path.read_text(encoding="utf-8").rstrip() + "\n"
    nonce = secrets.token_hex(8) if cfg.get("end_check", True) else None
    if nonce:
        text += LIBRARY_INPUT_END.format(reply=library.REPLY, nonce=nonce)
    est = (len(LIBRARY_SYSTEM.encode()) + len(text.encode())) // BYTES_PER_TOKEN
    window = cfg.get("window")
    if window and est > CONTEXT_FRACTION * window:
        raise ReviewError(f"the brief alone is about {est} tokens, over {int(CONTEXT_FRACTION * 100)}% of "
                          f"{cfg['model']}'s {window}-token window", EXIT_FAILED)
    return text, {"estimated_prompt_tokens": est, "files_inlined": 0, "window": window, "library": True,
                  **({"input_end": nonce} if nonce else {})}


def library_result_tokens(cfg: dict) -> int:
    lib = library
    return int((cfg.get("library") or {}).get("result_tokens") or lib.result_cap_for(cfg.get("window")))


def library_server_argv(cfg: dict, root: Path) -> list[str]:
    lib = library
    budget = (cfg.get("library") or {}).get("max_calls")
    meter = (cfg.get("library") or {}).get("meter")
    return [sys.executable, "-I", str(Path(lib.__file__).resolve()), "serve", "--root", str(root),
            "--result-tokens", str(library_result_tokens(cfg)), *(["--max-calls", str(int(budget))] if budget else []),
            *(["--meter", json.dumps(dict(meter, window=cfg.get("window")))] if meter else [])]


def library_tool_code() -> list[Path]:
    """The folders the tool server runs from, readable even when a denied source root holds them."""
    lib = library
    return [Path(lib.__file__).resolve().parent, Path(sys.executable).resolve().parent.parent]


def library_cwd(work: Path, cfg: dict) -> Path:
    """The folder a library seat's CLI starts in: new and empty for each call, directly under `work`
    and outside the library, so no file in the library (a staged .claude/, .cursor/ or AGENTS.md) is
    ever the CLI's project config. The library is reached only through the server's --root."""
    d = Path(tempfile.mkdtemp(prefix=f"lib-cwd-{slug(cfg.get('member') or cfg['harness'])}-", dir=work))
    if d.resolve().parent != work.resolve():
        raise ReviewError(f"{d} is not directly under {work}; refusing to run a CLI in it", EXIT_FAILED)
    return d


def cursor_chat_dir(home: Path, cwd: Path | str) -> Path:
    """Cursor keeps each chat under chats/<md5 of the call's working folder>/<chat id>/ (checked against
    every chat's meta.json `cwd` on the desktop, 2026-12-03)."""
    return home / "chats" / hashlib.md5(str(cwd).encode()).hexdigest()


def own_chats_only(harness: str, home: Path, cwd: Path) -> list[str]:
    """Seatbelt rules after the state folder is allowed: a Cursor seat reads no chat but its own, so two
    Cursor seats on one panel cannot read each other's. Its own folder is named for its cwd, which is
    unique to the call; both spellings of the cwd (as given and resolved) are allowed."""
    if harness != "cursor":
        return []
    rules = [f'(deny file-read-data (subpath "{_sb_path(home / "chats")}"))']
    for spelling in sorted({str(cwd), os.path.realpath(cwd)}):
        rules.append(f'(allow file-read-data (subpath "{_sb_path(cursor_chat_dir(home, spelling))}"))')
    return rules


def write_library_profile(work: Path, harness: str, root: Path, deny_read: list[str], cwd: Path,
                          extra_write: tuple = ()) -> Path:
    """The library seat's Seatbelt profile.
    Writes: only the CLI's state (its loader names denied), the call's empty cwd, and in the library
    the work folder, the temp folder and the call log; never the staged files.
    Reads: the home folder, `deny_read` and every other harness's state are denied, then the library,
    the cwd, the CLI's state and install, the tool code and LIBRARY_READ_EXTRA are allowed again. An
    allowed folder that is the home folder, holds it, or holds a denied folder is refused, since it
    would undo the deny. `file-read-data` is the operation denied and allowed: path lookups stay
    open, so a resolve() or getcwd() still works, while listing or opening a denied file fails."""
    home = cli_state_home(harness)
    lib = library
    lines = ["(version 1)", "(allow default)", "(deny file-write*)"]
    for p in (home, cwd, root / lib.WORK, root / lib.TMP, *extra_write):
        lines.append(f'(allow file-write* (subpath "{_sb_path(p)}"))')
    lines.append(f'(allow file-write* (literal "{_sb_path(root / lib.CALL_LOG)}"))')
    # /dev/ptmx: a CLI that runs commands in a pseudo-terminal opens one per command
    lines.append('(allow file-write* (literal "/dev/ptmx") (literal "/dev/null") (literal "/dev/tty") '
                 '(regex #"^/dev/ttys[0-9]+$"))')
    for name in CLI_STATE[harness][1]:
        lines.append(f'(deny file-write* (subpath "{_sb_path(home / name)}"))')
    # The whole home folder is denied, so the CLI's own file tools (Cursor keeps Glob and Grep) find
    # nothing of the user's; the run, the state folders and the sources are denied by name as well,
    # for a run folder outside the home folder.
    others = [Path(os.path.expanduser(h)) for name, h in HARNESS_HOMES.items() if name != harness]
    shared = [Path(p) for p in LIBRARY_DENY_SHARED]
    denied = [d.resolve() for d in [Path.home(), *shared] + [Path(x) for x in deny_read] + others if d.exists()]
    for d in denied:
        lines.append(f'(deny file-read-data (subpath "{_sb_path(d)}"))')
    install = cli_path(HARNESSES[harness]["bin"])
    install_dir = [Path(os.path.realpath(install)).parent] if install else []
    extra = [Path(os.path.expanduser(p)) for p in LIBRARY_READ_EXTRA.get(harness, ())]
    # a folder the CLI may write (Copilot's cache) it must also read back
    for p in [root, cwd, home, *library_tool_code(), *install_dir, *extra, *[Path(x) for x in extra_write]]:
        if not p.exists():
            continue
        p = p.resolve()
        hit = next((d for d in denied if p == d or p in d.parents), None)
        if hit is not None:
            raise ReviewError(f"the library profile would allow reading {p}, which is or holds the denied folder {hit}; "
                              "refusing to run the seat. When that denied folder is where the files under review sit, "
                              "review a copy of them kept in another folder, or run without --library", EXIT_FAILED)
        lines.append(f'(allow file-read-data (subpath "{_sb_path(p)}"))')
    lines += own_chats_only(harness, home, cwd)
    profile = work / f"sandbox-library-{slug(root.name)}.sb"
    fd, tmp = tempfile.mkstemp(dir=work, prefix=f".{profile.name}.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    os.replace(tmp, profile)
    return profile


def profile_holds(profile: Path, root: Path, deny_read: list[str]) -> None:
    """Check the profile itself before the CLI starts: under it, the library must list, and the home
    folder and every denied folder must not. A profile that does not hold refuses the call."""
    def lists(p: Path) -> bool:
        proc = procguard.run([SANDBOX_EXEC, "-f", str(profile), "/bin/ls", str(p)], capture_output=True,
                             text=True, timeout=30, env=child_env())
        return proc.returncode == 0
    if not lists(root):
        raise ReviewError(f"the library profile {profile} blocks the seat's own library {root}", EXIT_FAILED)
    session_tmp = Path(os.environ.get("TMPDIR") or tempfile.gettempdir())
    # a folder that holds the library still must not list: the allow covers the library's subtree only
    for d in [Path.home(), Path("/private/tmp"), session_tmp, *[Path(x) for x in deny_read]]:
        if d.exists() and lists(d):
            raise ReviewError(f"the library profile {profile} lets {d} be listed; refusing to run the seat", EXIT_FAILED)



def library_env(root: Path, claude: bool = False) -> dict[str, str]:
    """child_env with TMPDIR in the seat's own folder, so no seat's scratch is another seat's to read."""
    tmp = root / ".tmp"
    tmp.mkdir(exist_ok=True)
    return dict(child_env(claude=claude), TMPDIR=str(tmp) + "/")


def reply_complete(root: Path, nonce: str | None) -> str | None:
    """The text of reply.md when it is a regular file whose last non-empty line is the end-of-input
    line for `nonce`: the seat finished writing. None otherwise, and always without a nonce."""
    if not nonce:
        return None
    reply = Path(root) / library.REPLY
    try:
        if reply.is_symlink() or not reply.is_file():
            return None
        text = reply.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    lines = text.rstrip().splitlines()
    return text if lines and lines[-1].strip() == f"INPUT-END-{nonce}" else None


# A failure that says the reply cannot be trusted, however complete: another model wrote it.
NO_RECOVERY_RE = re.compile(r"model mismatch", re.I)


def library_reply(cfg: dict, res: dict) -> dict:
    """The seat's answer: _conference/work/reply.md when written, else the final message, named as such.
    A call that failed (turn cap, a CLI error) after the seat finished reply.md, ended by the
    end-of-input line, is recovered as reply_source "file_recovered" with the original error named.
    The tool calls the seat made are counted from the library's call log."""
    lib = library
    root = Path(cfg["library"]["root"])
    calls = lib.read_calls(root)
    budget = cfg["library"].get("max_calls")
    res["library"] = {"root": str(root), "tool_calls": len(calls),
                      "tools": sorted({c.get("tool") for c in calls if isinstance(c.get("tool"), str)}),
                      "refused_calls": sum(1 for c in calls if not c.get("ok")),
                      **({"max_calls": budget, "budget_spent": len(calls) >= budget} if budget else {})}
    if res.pop("error_final", False) and res.get("error"):
        # the runner's error names the cause and rules the answer out: it is kept whole, and no
        # finished reply is recovered over it
        print(f"agent-review: {res['error']}", file=sys.stderr)
        res["library"]["reply_source"] = None
        res.update(text=None, exit_code=EXIT_FAILED)
        return res
    if not calls and not cfg["library"].get("calls_optional"):
        # Copilot runs on, tool-less, when its tool names match nothing; a seat that never reached its
        # library answered from the brief alone, which is not a review of the files. A call whose
        # brief holds all it needs (a ranking repair) sets `calls_optional`.
        why = "the seat made no library calls, so its tools may not have loaded; its answer is not used"
        print(f"agent-review: {why}", file=sys.stderr)
        res["library"]["reply_source"] = None
        res.update(text=None, exit_code=EXIT_FAILED,
                   error=why + (f" ({str(res['error'])[:200]})" if res.get("error") else ""))
        return res
    reply = root / lib.REPLY
    text = None
    if reply.is_file() and not reply.is_symlink():
        text = reply.read_text(encoding="utf-8", errors="replace")
    if text and text.strip() and res.get("exit_code") == EXIT_OK:
        res["library"]["reply_source"] = "file"
        res.update(text=text, error=None)
    elif (text and text.strip() and reply_complete(root, (res.get("usage") or {}).get("input_end"))
          and not NO_RECOVERY_RE.search(str(res.get("error") or ""))):
        was = str(res.get("error") or f"exit code {res.get('exit_code')}")[:300]
        res["library"]["reply_source"] = "file_recovered"
        res["library"]["recovered_from"] = was
        res.update(text=text, error=None, exit_code=EXIT_OK)
        res.pop("cut", None)
        print(f"agent-review: the call ended in an error ({was[:200]}) after {lib.REPLY} was completed; "
              "the finished reply is used", file=sys.stderr)
    elif text and text.strip():
        # the call failed after the seat wrote a reply: not accepted as an answer, since it may be
        # half-written, but kept as the seat's partial answer (run_harness writes it beside the run)
        res["library"]["reply_source"] = None
        res["unfinished_reply"] = text
        res["error"] = f"{res.get('error') or 'the call failed'}; a reply of {len(text.encode())} bytes was written first, kept at {reply}"
    elif res.get("text"):
        res["library"]["reply_source"] = "message"
    else:
        res["library"]["reply_source"] = None
    return res


def _failed(error: str) -> dict:
    return {"text": None, "usage": None, "model_reported": None, "exit_code": EXIT_FAILED, "error": error[:500]}


# Set by stop_children(): a call that has not started its CLI yet does not start it.
STOPPING = threading.Event()


def stop_children() -> None:
    """Stop every CLI this process runs, and start no more. A caller running members on
    threads calls this when it is interrupted, so its exit never waits on a member."""
    STOPPING.set()
    procguard.stop_all(close=True)


def _spawn(argv: list[str], stdin_text: str | None, timeout: int, cwd: Path, work: Path, name: str,
           env: dict[str, str] | None = None) -> subprocess.CompletedProcess | dict:
    """One CLI call under procguard (its own process group, TERM then KILL to the whole group at
    the timeout), stdout kept beside the run. Returns the process, or a failure record."""
    if STOPPING.is_set():
        return _failed("stopped before the call started")
    try:
        proc = procguard.run(argv, input=stdin_text, capture_output=True, text=True, timeout=timeout,
                             cwd=str(cwd), env=env if env is not None else child_env())
    except subprocess.TimeoutExpired:
        return _failed(f"timeout after {timeout} s")
    except RuntimeError:            # procguard closed by stop_children() after the check above
        return _failed("stopped before the call started")
    (work / f"{name}-stdout.txt").write_text(proc.stdout, encoding="utf-8")
    if proc.stderr.strip():
        (work / f"{name}-stderr.txt").write_text(proc.stderr, encoding="utf-8")
    return proc


def _run_claude(cfg: dict, brief_path: Path, stage: Path, timeout: int, work: Path) -> dict:
    """`claude -p` with every built-in tool removed and one turn; the prompt on stdin. In library
    mode the library server is its only MCP server and its only tools, over up to LIBRARY_MAX_TURNS
    turns, started in the seat's folder. No Seatbelt profile: `--tools ""` leaves Claude Code no
    tool of its own, which the probe checks."""
    if cfg.get("library"):
        root = library_root(cfg)
        prompt, meta = library_prompt(cfg, brief_path)
        cwd = library_cwd(work, cfg)
        mcp = cwd.parent / f"mcp-{cwd.name}.json"
        mcp.write_text(json.dumps({"mcpServers": {"library": {"type": "stdio", "command": library_server_argv(cfg, root)[0],
                                                              "args": library_server_argv(cfg, root)[1:]}}}), encoding="utf-8")
        argv = [cli_path("claude"), "-p", "--model", cfg["model"], "--output-format", "json", "--tools", "",
                "--max-turns", str(LIBRARY_MAX_TURNS), "--no-session-persistence", "--strict-mcp-config",
                "--mcp-config", str(mcp), "--allowedTools", "mcp__library__*"]
    else:
        prompt, meta, cwd = routed_prompt(cfg, brief_path, stage, work)
        argv = [cli_path("claude"), "-p", "--model", cfg["model"], "--output-format", "json", "--tools", "",
                "--max-turns", "1", "--no-session-persistence", "--strict-mcp-config"]
    fallback = cfg.get("fallback")
    if fallback and fallback != cfg["model"]:
        argv += ["--fallback-model", fallback]
    if cfg["effort"]:
        argv += ["--effort", cfg["effort"]]
    proc = _spawn(argv, prompt, timeout, cwd, work, f"claude-{slug(cfg.get('member') or 'claude')}",
                  env=child_env(claude=True))
    if isinstance(proc, dict):
        return proc
    try:
        data = json.loads(proc.stdout.strip().splitlines()[-1]) if proc.stdout.strip() else {}
    except json.JSONDecodeError:
        return _failed("claude output is not JSON")
    used = list((data.get("modelUsage") or {}).keys())
    accepted = tuple(m for m in (cfg["model"], fallback) if m)
    fallback_used = bool(used) and not any(m.startswith(cfg["model"]) for m in used)
    error = None
    if data.get("is_error"):
        error = str(data.get("result") or data.get("subtype"))
    elif not data.get("result"):
        error = (proc.stderr or "the reply had no content")
    elif used and not any(m.startswith(a) for a in accepted for m in used):
        error = f"model mismatch: asked {cfg['model']}{f' (fallback {fallback})' if fallback else ''}, got {used}"
    usage = dict(data.get("usage") or {}, **meta, turns=data.get("num_turns"), fallback_used=fallback_used)
    return {"text": None if error else data.get("result"), "usage": usage, "model_reported": used[0] if used else None,
            "exit_code": EXIT_FAILED if error else EXIT_OK, "error": error[:500] if error else None}


def _codex_own_tools(items: list) -> dict:
    """Codex can wrap library calls in exec. Exempt only a single, unambiguous
    wrapper with a complete library call inside it. Count other tools independently."""
    own = Counter()
    open_execs = set()
    wrapper = None
    pending = set()
    verified = False
    for phase, item in items:
        kind = item.get("type")
        ident = item.get("id")
        tool = item.get("tool")
        if kind == "tool_call" and tool == "exec":
            if phase == "item.started":
                wrapper = ident if not open_execs else None
                open_execs.add(ident)
                pending.clear()
                verified = False
                continue
            open_execs.discard(ident)
            matched = wrapper and ident == wrapper and verified and not pending
            wrapper = None
            if matched:
                continue
        elif kind == "mcp_tool_call" and item.get("server") == "library" and tool in library.TOOL_NAMES:
            if wrapper and ident:
                if phase == "item.started":
                    pending.add((ident, tool))
                elif (ident, tool) in pending:
                    pending.remove((ident, tool))
                    verified = True
                else:
                    wrapper = None
            continue
        if phase == "item.completed" and kind not in CODEX_PLAIN_ITEMS:
            own[str(kind)[:40]] += 1
    if open_execs:
        own["unfinished_exec"] = len(open_execs)
    return dict(own)


def _run_codex(cfg: dict, brief_path: Path, stage: Path, timeout: int, work: Path) -> dict:
    """`codex exec` in its read-only sandbox, ephemeral, user config ignored, the prompt on
    stdin (`-`), parsed from its JSONL events."""
    on_library = bool(cfg.get("library"))
    if on_library:
        root = library_root(cfg)
        prompt, meta = library_prompt(cfg, brief_path)
        cwd = library_cwd(work, cfg)
    else:
        prompt, meta, cwd = routed_prompt(cfg, brief_path, stage, work)
    argv = [cli_path("codex"), "exec", "--json", "--ephemeral", "--ignore-user-config", "--skip-git-repo-check",
            "-s", "read-only", "-C", str(cwd), "-m", cfg["model"]]
    if cfg["effort"]:   # none when the model's listing offers no level: the CLI's own default applies
        argv += ["-c", f'model_reasoning_effort="{cfg["effort"]}"']
    argv += ["-c", 'approval_policy="never"', "-c", "analytics.enabled=false", "-c", "features.memories=false",
             "-c", "features.daemon_auto_start=false"]
    env = None
    if on_library:
        server = library_server_argv(cfg, root)
        argv.append("--no-subagents")
        prompt = ("Use only the library MCP tools. If discovering tools in code mode, include the first "
                  "library call in that same exec. Every exec must invoke a library tool.\n" + prompt)
        for feature in CODEX_LIBRARY_OFF:
            argv += ["--disable", feature]
        # json.dumps writes a TOML basic string and array: the same quoting and escapes
        argv += ["-c", 'web_search="disabled"', "-c", f"mcp_servers.library.command={json.dumps(server[0])}",
                 "-c", f"mcp_servers.library.args={json.dumps(server[1:])}",
                 "-c", 'mcp_servers.library.default_tools_approval_mode="approve"']
        deny = cfg["library"].get("deny_read") or []
        profile = write_library_profile(work, "codex", root, deny, cwd)
        profile_holds(profile, root, deny)
        argv = sandboxed(argv + ["-"], profile)
        env = library_env(root)
    else:
        argv += ["-"]
    proc = _spawn(argv, prompt, timeout, cwd, work, f"codex-{slug(cfg.get('member') or 'codex')}", env=env)
    if isinstance(proc, dict):
        return proc
    text, usage, errors = None, None, []
    items = []
    for line in proc.stdout.splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        item = ev.get("item") if isinstance(ev.get("item"), dict) else {}
        if on_library and ev.get("type") in ("item.started", "item.completed"):
            items.append((ev["type"], item))
        if ev.get("type") == "item.completed" and item.get("type") == "agent_message":
            text = item.get("text") or text
        elif ev.get("type") == "turn.completed":
            usage = ev.get("usage")
        elif ev.get("type") in ("error", "turn.failed"):
            errors.append(str(ev.get("message") or ev.get("error") or ev)[:300])
    error = errors[0] if errors else (None if text else (proc.stderr.strip()[-300:] or "the reply had no content"))
    usage = dict(usage or {}, **meta)
    if on_library:
        usage["own_tool_items"] = _codex_own_tools(items)   # the probe fails on any; a run records them
    return {"text": None if error else text, "usage": usage, "model_reported": None,
            "exit_code": EXIT_FAILED if error else EXIT_OK, "error": error}


def cursor_slug(cfg: dict) -> str:
    """The model slug the Cursor CLI takes: the level rides on the slug, and the Fast tier
    is a `-fast` suffix after the level. A model given as `grok-4.7-fast` with effort `high` is sent as
    `grok-4.7-high-fast`; a slug that already names its level is sent as written."""
    model, effort = cfg["model"], cfg["effort"]
    if not effort:
        return model
    if model.endswith("-fast"):
        return f"{model[:-5]}-{effort}-fast"
    return f"{model}-{effort}"


def _run_cursor(cfg: dict, brief_path: Path, stage: Path, timeout: int, work: Path) -> dict:
    """The Cursor agent CLI in print mode, the prompt on stdin, one JSON result; the level rides on
    the model slug. An inline call runs in ask mode; a library call does not (see below). Either may
    write files, so the call runs under a Seatbelt write-deny profile, and Cursor's config file is
    restored afterwards."""
    model = cursor_slug(cfg)
    env = None
    if cfg.get("library"):
        # The library server is the workspace's MCP server, and the workspace's permissions deny
        # Cursor's own reads, writes and shell; the workspace is the call's own empty folder, outside
        # the library. The Seatbelt profile bounds whatever else Cursor reaches. No --mode ask here:
        # Ask mode tells the model it may not write, and a model that obeys it (Gemini 4 Neon,
        # 2026-12-03 probe) never calls the library's own write tool, so its reply never lands.
        root = library_root(cfg)
        prompt, meta = library_prompt(cfg, brief_path)
        cwd = library_cwd(work, cfg)
        conf = cwd / ".cursor"
        conf.mkdir()
        server = library_server_argv(cfg, root)
        # a fresh folder per call, so write_new's refusal of an existing file or link never fires on a good run
        write_new(conf / "mcp.json", json.dumps({"mcpServers": {"library": {"command": server[0], "args": server[1:]}}}).encode())
        write_new(conf / "cli.json", json.dumps({"permissions": {
            "allow": ["Mcp(library:*)"], "deny": ["Shell(*)", "Read(**)", "Write(**)", "WebFetch(*)"]}}).encode())
        deny = cfg["library"].get("deny_read") or []
        profile = write_library_profile(work, "cursor", root, deny, cwd)
        # every other chat stays unreadable, so a second Cursor seat on the panel never sees this one's
        profile_holds(profile, root, [*deny, str(cli_state_home("cursor") / "chats")])
        argv = sandboxed([cli_path("agent"), "-p", "--output-format", "json", "--model", model, "--trust",
                          "--workspace", str(cwd), "--approve-mcps"], profile)
        env = library_env(root)
    else:
        prompt, meta, cwd = routed_prompt(cfg, brief_path, stage, work)
        argv = sandboxed([cli_path("agent"), "-p", "--output-format", "json", "--model", model, "--trust",
                          "--workspace", str(cwd), "--mode", "ask"], write_sandbox_profile(work, "cursor", cwd))
    # The call's budget starts once it holds the lock: a run that waited behind another
    # Cursor call (a second conference topic, a /task cursor run) still gets its whole timeout.
    with CursorConfigLock(turn_wait(cfg, timeout)) as lock:
        before = snapshot_cursor_config()
        try:
            proc = _spawn(argv, prompt, int(timeout), cwd, work, f"cursor-{slug(cfg.get('member') or 'cursor')}", env=env)
        finally:
            cli_config = restore_cursor_config(before)
            cli_config["lock_wait_s"] = lock.waited
            cli_config["call_timeout_s"] = int(timeout)
    if isinstance(proc, dict):
        return proc
    meta = dict(meta, cli_config=cli_config)
    data = {}
    for line in reversed(proc.stdout.strip().splitlines()):
        try:
            data = json.loads(line)
            break
        except json.JSONDecodeError:
            continue
    if not data:
        return _failed(proc.stderr.strip()[-300:] or "cursor output is not JSON")
    error = None
    if data.get("is_error"):
        error = str(data.get("result") or data.get("subtype"))
    elif not data.get("result"):
        error = "the reply had no content"
    return {"text": None if error else data.get("result"), "usage": dict(data.get("usage") or {}, **meta), "model_reported": None,
            "exit_code": EXIT_FAILED if error else EXIT_OK, "error": error[:500] if error else None}


# Copilot, one call. Each switch below is from `copilot --help`, `copilot help config|environment|
# permissions|sessions|mcp`. Checked live (CLI 1.0.120, 2026-12-03): the library route, with tools named
# `library-<tool>` and `--available-tools` leaving no other tool, passes the conference probe.
#   --prompt=<text> --silent        non-interactive; stdout is the agent response only. (`--output-format json` is
#                                   JSONL whose event shape no help topic documents, so it is not parsed.)
#   --model, --reasoning-effort     the seat's model and level (levels: COPILOT_EFFORTS)
#   --deny-tool=<kind>              "Deny rules win over every allow"; kinds from `help permissions`. Nothing is
#                                   allowed, and a -p run denies any request no allow rule approves.
#   --disable-builtin-mcps          the built-in GitHub MCP server is off; no other MCP server is passed
#   --no-ask-user --no-custom-instructions --no-experimental --disallow-temp-dir
#   --disable-client-telemetry      "Copilot-owned GitHub and Entra telemetry"; env COPILOT_TELEMETRY_DISABLED too
#   --sync-session=off              account history sync off for this run; no --share, --share-gist or /remote
#   --no-auto-update                env COPILOT_AUTO_UPDATE=false also stops the plugin updates
#   --stream off --no-color --log-level none
#   --session-id <uuid>             a new session per call, never a resume; the id is in the record
#   --usage-output-file <file>      documented JSON: totalNanoAiu, totalPremiumRequestCost, modelMetrics, agentMetrics
COPILOT_DENY_TOOLS = ("shell", "write", "read", "url", "memory")
COPILOT_ENV = {
    "COPILOT_TELEMETRY_DISABLED": "true",         # `help environment`: like --disable-client-telemetry, process-wide
    "COPILOT_INSTALLATION_TELEMETRY": "false",    # documented default off; set so a feature flag cannot turn it on
    "COPILOT_AUTO_UPDATE": "false",
    "COPILOT_ALLOW_PROCESS_SPAWN": "0",           # no shell, Git or sandboxed command can start
    "COPILOT_DISABLE_LOGIN_SHELL_ENV": "1",       # no `bash -l` to read the login environment
    "COPILOT_DISABLE_DESKTOP_NOTIFICATIONS": "1",
    "COPILOT_PLUGIN_DIR_ONLY": "true",            # no automatic plugin discovery; none is passed
    "COPILOT_MCP_TOOL_CACHE": "false",
    "COPILOT_TASK_WAIT_TIMEOUT_SECONDS": "0",     # exit at once, never wait on background work
    "NO_COLOR": "1",
}


def copilot_argv(cfg: dict, prompt: str, usage_file: Path, session_id: str) -> list[str]:
    argv = [cli_path("copilot"), f"--prompt={prompt}", "--silent", "--model", cfg["model"]]
    if cfg["effort"]:
        argv += ["--reasoning-effort", cfg["effort"]]
    for kind in COPILOT_DENY_TOOLS:
        argv.append(f"--deny-tool={kind}")
    return argv + ["--disable-builtin-mcps", "--no-ask-user", "--no-custom-instructions", "--no-experimental",
                   "--disallow-temp-dir", "--disable-client-telemetry", "--sync-session=off", "--no-auto-update",
                   "--output-format", "text", "--stream", "off", "--no-color", "--log-level", "none",
                   "--session-id", session_id, "--usage-output-file", str(usage_file)]


COPILOT_LIBRARY_SERVER = "library"


COPILOT_LIBRARY_KEEP_DENY = ("shell", "url", "memory")   # cannot match a server named `library`


def copilot_library_argv(cfg: dict, prompt: str, usage_file: Path, session_id: str, server: list[str],
                         user_servers: list[str] = ()) -> list[str]:
    """A library call: the inline call's switches, with the library server added for this call
    (`--additional-mcp-config`, nothing saved), the user's own servers switched off by name, the model
    offered only the library's tools (`--available-tools`, as `library-<tool>`), and those allowed
    without a prompt (`--allow-tool`). The deny rules for shell, url and memory stay as a second line;
    `read` and `write` are left off, since a kind rule could also catch the library's own tools."""
    lib = library
    mcp = {"mcpServers": {COPILOT_LIBRARY_SERVER: {"type": "local", "command": server[0], "args": server[1:],
                                                   "tools": ["*"]}}}
    tools = ",".join(f"{COPILOT_LIBRARY_SERVER}-{t}" for t in lib.TOOL_NAMES)
    argv = [a for a in copilot_argv(cfg, prompt, usage_file, session_id)
            if not a.startswith("--deny-tool=") or a.split("=", 1)[1] in COPILOT_LIBRARY_KEEP_DENY]
    for name in user_servers:
        argv += ["--disable-mcp-server", name]
    return argv + ["--additional-mcp-config", json.dumps(mcp), f"--available-tools={tools}",
                   f"--allow-tool={COPILOT_LIBRARY_SERVER}"]


def copilot_env(home: Path, cache: Path, spawn: bool = False) -> dict[str, str]:
    """child_env plus the per-call switches; COPILOT_HOME and COPILOT_CACHE_HOME are set to the folders the
    Seatbelt profile was written for, so the CLI and the profile never disagree about where its state is.
    `spawn` (library mode) drops COPILOT_ALLOW_PROCESS_SPAWN=0, which could stop the library's own MCP
    server from starting. The CLI could then also start the user's MCP servers and hooks; the library
    call switches every user server off by name and refuses while hooks are configured
    (copilot_user_servers), and the model is offered the library's five tools only."""
    env = dict(child_env(), **COPILOT_ENV, COPILOT_HOME=str(home), COPILOT_CACHE_HOME=str(cache))
    if spawn:
        env.pop("COPILOT_ALLOW_PROCESS_SPAWN", None)
    return env


def _norm_model(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def parse_copilot_usage(raw: str, model: str) -> dict:
    """The usage file `--usage-output-file` writes: `totalNanoAiu`, `totalPremiumRequestCost`,
    `modelMetrics`, `agentMetrics` (key names from `copilot help billing`; the inner shape of the metrics is
    not documented, so they are kept as given). The models used are read from `modelMetrics`, as its keys
    (an object) or each entry's `model` (a list). Raises ValueError on a file that is not that JSON."""
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("the usage file is not a JSON object")
    metrics = data.get("modelMetrics")
    if isinstance(metrics, dict):
        used = [str(k) for k in metrics]
    elif isinstance(metrics, list):
        used = [str(m["model"]) for m in metrics if isinstance(m, dict) and m.get("model")]
    else:
        used = []
    usage = {k: data[k] for k in ("totalNanoAiu", "totalPremiumRequestCost", "modelMetrics", "agentMetrics") if k in data}
    usage["models_used"] = used
    asked = _norm_model(model)
    # exact after normalizing case and punctuation: a prefix would let `x` pass as `x-mini`
    if used and not any(_norm_model(u) == asked for u in used):
        usage["model_mismatch"] = {"asked": model, "got": used}
    return usage


def _run_copilot(cfg: dict, brief_path: Path, stage: Path, timeout: int, work: Path) -> dict:
    """GitHub Copilot CLI, one non-interactive call: every tool kind denied, telemetry, session sync and
    auto-update off, no MCP server, the prompt on argv (capped by the row's inline_limit), the answer on
    stdout. Runs under the Seatbelt profile (state folder writable minus its loader names, sources and run
    folders unreadable); settings.json is restored afterwards and the call refuses when it sets
    `continueOnAutoMode`. The model actually used is read from the usage file."""
    home, cache = cli_state_home("copilot"), copilot_cache_home()
    session_id = str(uuid.uuid4())
    if cfg.get("library"):
        # The library server is the one MCP server, added for this call only, and --available-tools
        # offers the model its five tools and nothing else: a bogus name there leaves no tool at all,
        # built-ins included (live check, CLI 1.0.120, 2026-12-03). Copilot names an MCP tool
        # `<server>-<tool>`. The library profile bounds the CLI's reads and writes.
        root = library_root(cfg)
        prompt, meta = library_prompt(cfg, brief_path)
        cwd = library_cwd(work, cfg)
        usage_file = cwd / "usage.json"
        deny = cfg["library"].get("deny_read") or []
        user_servers = copilot_user_servers(home)
        cache.mkdir(parents=True, exist_ok=True)   # the profile allows reading it back only if it exists
        profile = write_library_profile(work, "copilot", root, deny, cwd, extra_write=(cache,))
        profile_holds(profile, root, deny)
        argv = sandboxed(copilot_library_argv(cfg, prompt, usage_file, session_id,
                                              library_server_argv(cfg, root), user_servers), profile)
        env = dict(copilot_env(home, cache, spawn=True), TMPDIR=library_env(root)["TMPDIR"])
    else:
        prompt, meta, cwd = routed_prompt(cfg, brief_path, stage, work)
        usage_file = cwd / "usage.json"
        deny = (stage, work, *[Path(x) for x in cfg.get("deny_read") or []],
                *[Path(os.path.expanduser(h)) for n, h in HARNESS_HOMES.items() if n != "copilot"])
        profile = write_sandbox_profile(work, "copilot", cwd, extra_write=(cache,), deny_read=deny)
        argv = sandboxed(copilot_argv(cfg, prompt, usage_file, session_id), profile)
        env = copilot_env(home, cache)
    name = f"copilot-{slug(cfg.get('member') or 'copilot')}"
    with CopilotConfigLock(turn_wait(cfg, timeout)) as lock:
        copilot_settings_check(home)
        before = {n: (home / n).read_bytes() if (home / n).is_file() else None for n in (COPILOT_SETTINGS, COPILOT_CONFIG)}
        try:
            # empty stdin, closed at once: a CLI that also reads piped input never waits on the caller's
            proc = _spawn(argv, "", int(timeout), cwd, work, name, env=env)
        finally:
            cli_config = {"settings": restore_file(home / COPILOT_SETTINGS, before[COPILOT_SETTINGS]),
                          "config": restore_file(home / COPILOT_CONFIG, before[COPILOT_CONFIG], restore=False),
                          "lock_wait_s": lock.waited, "call_timeout_s": int(timeout)}
    try:
        raw_usage = usage_file.read_text(encoding="utf-8")
    except (OSError, ValueError):   # missing, unreadable or not UTF-8: reported below as unverified
        raw_usage = None
    else:
        (work / f"{name}-usage.json").write_text(raw_usage, encoding="utf-8")
        usage_file.unlink()
    if isinstance(proc, dict):
        return proc
    meta = dict(meta, cli_config=cli_config, session_id=session_id)
    text = proc.stdout.strip()
    usage, reported = {}, None
    try:
        if raw_usage is None:
            raise ValueError("the CLI wrote no usage file")
        usage = parse_copilot_usage(raw_usage, cfg["model"])
        used = usage["models_used"]
        reported = next((u for u in used if _norm_model(u) == _norm_model(cfg["model"])), used[0] if used else None)
    except ValueError as exc:
        usage = {"usage_file_error": str(exc)[:200]}
        print(f"agent-review: copilot's usage file could not be read ({exc}); the model that answered is unverified",
              file=sys.stderr)
    error = None
    if usage.get("model_mismatch"):
        # as the other runners: an answer from another model is refused, never passed on as the seat's
        error = f"model mismatch: asked {cfg['model']}, got {usage['model_mismatch']['got']}"
    elif proc.returncode != 0:
        error = (proc.stderr.strip()[-300:] or text[-300:] or f"copilot exited {proc.returncode} with no message")
    elif not text:
        error = proc.stderr.strip()[-300:] or "the reply had no content"
    return {"text": None if error else text, "usage": dict(usage, **meta), "model_reported": reported,
            "exit_code": EXIT_FAILED if error else EXIT_OK, "error": error[:500] if error else None}


def parse_agy_models(out: str) -> list[str]:
    """The slugs from `agy models`, in the CLI's own order: one `<slug>\\t<label>` per line after a progress line."""
    slugs = []
    for line in out.splitlines():
        slug = line.split("\t")[0].split()[0] if line.strip() else ""
        if "-" in slug and TOKEN_RE.match(slug) and slug not in slugs:
            slugs.append(slug)
    return slugs


def agy_models() -> list[str] | None:
    """What the installed Antigravity CLI offers right now, or None when it cannot say (then the slug is sent as
    composed and the CLI judges it). Asked once per process."""
    global _AGY_MODELS
    if _AGY_MODELS is _UNSET:
        try:
            # an empty working directory, so no project config where the caller stands can shape what the CLI lists
            with tempfile.TemporaryDirectory(prefix="agy-models-") as cwd:
                proc = procguard.run([cli_path("agy"), "models"], capture_output=True, text=True, timeout=60,
                                     env=child_env(), cwd=cwd)
            _AGY_MODELS = parse_agy_models(proc.stdout) if proc.returncode == 0 else None
        except (OSError, subprocess.SubprocessError, TypeError):
            _AGY_MODELS = None
    return _AGY_MODELS


_UNSET = object()
_AGY_MODELS: list[str] | None | object = _UNSET

# Claude Code has no model-list command; Anthropic's models page is the reliable list. Fetched
# only on request (`models --docs`), since everything else here works offline.
# The old docs.claude.com address now redirects here, and fetch_page refuses redirects (2026-12-01).
CLAUDE_MODELS_URL = "https://platform.claude.com/docs/en/models/overview"
CLAUDE_ID_RE = re.compile(r"\bclaude-(?:fable|opus|sonnet|haiku)-\d+(?:-\d+)?(?:-\d{8})?\b")
CURSOR_LINE_RE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*) - ")
# A listed name is printed to a terminal and an agent's context; anything else is dropped.
MODEL_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]*$")


def _listing(argv: list[str], timeout: int = 60) -> str | None:
    """stdout of one listing command run from an empty folder, or None when it fails."""
    try:
        with tempfile.TemporaryDirectory(prefix="models-") as cwd:
            proc = procguard.run(argv, capture_output=True, text=True, timeout=timeout,
                                 env=child_env(), cwd=cwd)
    except (OSError, subprocess.SubprocessError, TypeError):
        return None
    return proc.stdout if proc.returncode == 0 else None


def parse_codex_models(out: str) -> list[str]:
    """Listed slugs from `codex debug models`, in the CLI's picker order (priority); hidden ones dropped."""
    data = json.loads(out)
    rows = data.get("models", data) if isinstance(data, dict) else data
    rows = [m for m in rows if isinstance(m, dict) and MODEL_NAME_RE.match(str(m.get("slug") or ""))
            and m.get("visibility", "list") == "list"]
    order = lambda m: m["priority"] if isinstance(m.get("priority"), int) else 1 << 30  # noqa: E731
    return [m["slug"] for m in sorted(rows, key=order)]


def parse_cursor_models(out: str) -> list[str]:
    """Slugs from `agent models`: one `<slug> - <label>` per line."""
    return [m.group(1) for line in out.splitlines() if (m := CURSOR_LINE_RE.match(line.strip()))]


def parse_claude_ids(html: str) -> list[str]:
    """Model ids named on Anthropic's models page, first mention first."""
    seen: list[str] = []
    for mid in CLAUDE_ID_RE.findall(html):
        if mid not in seen:
            seen.append(mid)
    return seen


def live_models(harness: str, docs: bool = False) -> tuple[list[str] | None, str]:
    """(the models this harness offers right now, where that list came from). None when the
    source could not answer; the second item then says why."""
    if harness == "codex":
        out = _listing([cli_path("codex") or "codex", "debug", "models"])
        try:
            return (parse_codex_models(out), "codex debug models") if out else (None, "codex debug models failed")
        except (ValueError, AttributeError, TypeError):
            return None, "codex debug models: output was not the expected JSON"
    if harness == "cursor":
        out = _listing([cli_path("agent") or "agent", "models"])
        return (parse_cursor_models(out), "agent models") if out else (None, "agent models failed")
    if harness == "antigravity":
        got = agy_models()
        return (got, "agy models") if got is not None else (None, "agy models failed")
    if harness == "ollama":
        try:
            tags = ollama_request("GET", "/api/tags", None, 10)
        except ReviewError as exc:
            return None, f"Ollama /api/tags: {exc}"
        return ([m["name"] for m in tags.get("models", []) if isinstance(m, dict)
                 and MODEL_NAME_RE.match(str(m.get("name", ""))) and str(m["name"]).endswith(":cloud")],
                "Ollama /api/tags (registered :cloud tags)")
    if harness == "claude":
        if not docs:
            return None, "Claude Code has no model-list command; pass --docs to read " + CLAUDE_MODELS_URL
        html, why = claude_page()
        if html is None:
            return None, f"{CLAUDE_MODELS_URL}: {why}"
        return parse_claude_ids(html), CLAUDE_MODELS_URL
    return None, f"no listing for {harness}"


# ---------------------------------------------------------------- windows and providers ---
# A context window is a fact about a model, so it comes only from a source that states it:
# the harness's own report for that model, Anthropic's models page for a Claude model, or
# the window the user set on a seat. When none answers it is None, source "unknown", and the
# size pre-check is skipped for that call. What a harness does with an over-size prompt is known
# for agy only: it truncates an argv prompt silently past about 187 KB (measured 2026-11-29, agy
# 1.5.19); for the others it is unverified. The end-of-input check is what catches a cut read.
PROVIDERS = ("claude", "gpt", "gemini", "grok", "glm", "deepseek", "mistral", "kimi")
_WINDOW_LOCK = threading.Lock()
_WINDOWS: dict[str, object] = {}


def provider_of(model: str | None) -> str:
    """The model family named by its prefix (claude-*, gpt-*, gemini-*, ...), else `unknown`."""
    name = str(model or "").lower().rsplit("/", 1)[-1]
    return next((p for p in PROVIDERS if name == p or name.startswith(p + "-")), "unknown")


def parse_codex_windows(out: str) -> dict[str, int]:
    """slug -> context_window from `codex debug models`, for the rows that state a whole number
    in the sane range (sane_window); any other figure leaves the model's window unknown."""
    data = json.loads(out)
    rows = data.get("models", data) if isinstance(data, dict) else data
    return {m["slug"]: m["context_window"] for m in rows if isinstance(m, dict)
            and MODEL_NAME_RE.match(str(m.get("slug") or "")) and sane_window(m.get("context_window"))}


# A context window outside this range is not read as one: a page or a listing that states
# 5 tokens or 10**15 is malformed or hostile, and the window is then unknown.
WINDOW_MIN, WINDOW_MAX = 1_000, 100_000_000


def sane_window(value: object) -> int | None:
    """`value` as a window in tokens when it is a whole number in [WINDOW_MIN, WINDOW_MAX], else None."""
    if isinstance(value, bool) or not isinstance(value, int) or not WINDOW_MIN <= value <= WINDOW_MAX:
        return None
    return value


def _tokens(number: str, unit: str | None) -> int | None:
    try:
        value = float(number.replace(",", "").rstrip("."))
    except ValueError:
        return None
    unit = (unit or "").lower()
    scale = 1_000_000 if unit in ("m", "million") else 1_000 if unit in ("k", "thousand") else 1
    scaled = value * scale
    return sane_window(int(scaled)) if scaled <= WINDOW_MAX else None   # NaN fails both tests


TOKEN_CELL_RE = re.compile(r"(\d[\d,.]*)\s*(M|K)?(?:\s*tokens?)?", re.I)
CLAUDE_NAME_RE = re.compile(r"Claude (Fable|Opus|Sonnet|Haiku) (\d+(?:\.\d+)?)")


class _CellParser(html.parser.HTMLParser):
    """The page's text as table-like cells in one pass: every tag boundary ends a cell, script and
    style contents are skipped, empty cells are dropped. No backtracking pattern runs over the
    page, so a hostile page costs time in proportion to its size."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.cells: list[str] = []
        self._text: list[str] = []
        self._skip = 0

    def _end_cell(self) -> None:
        if self._text:
            cell = " ".join("".join(self._text).split())
            if cell:
                self.cells.append(cell)
            self._text = []

    def handle_starttag(self, tag: str, attrs: list) -> None:
        self._end_cell()
        if tag in ("script", "style"):
            self._skip += 1

    def handle_endtag(self, tag: str) -> None:
        self._end_cell()
        if tag in ("script", "style") and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self._text.append(data)


def _page_cells(page: str) -> list[str]:
    """Cells of `page`, fed in one call and never closed. Feeding in slices re-parses a buffered
    unclosed tag on every slice, and close() rescans from every unterminated `<`; both are
    quadratic on a hostile page (measured 2026-11-29: a 4 MB unclosed tag took 15 s sliced, 0.35 s
    in one feed). An unfinished construct at the very end carries no cell we want."""
    parser = _CellParser()
    parser.feed(page)
    parser._end_cell()
    return parser.cells


def parse_claude_windows(html: str) -> dict[str, int]:
    """model id -> context window from Anthropic's models page, read from its two tables as
    laid out on 2026-11-29: the comparison table (a "Claude API ID" row of ids, then a
    "Context window" row with one cell per id, in the same order) and the "All models" table
    (a row per model: its display name, then its window figure). A display name counts only
    when the id it maps to is named on the page. Two tables disagreeing on a model, or a model
    with no figure, leave it out: a missing window is unknown, never a guess."""
    cells = _page_cells(html)
    found: dict[str, set[int]] = {}

    def note(mid: str, win: int | None) -> None:
        if win:
            found.setdefault(mid, set()).add(win)

    for i, cell in enumerate(cells):
        if cell == "Claude API ID":
            ids = []
            for c in cells[i + 1:i + 201]:
                if not CLAUDE_ID_RE.fullmatch(c):
                    break
                ids.append(c)
            row = next((j for j in range(i + 1 + len(ids), min(len(cells), i + 200)) if cells[j] == "Context window"), None)
            if ids and row is not None:
                for mid, value in zip(ids, cells[row + 1:row + 1 + len(ids)]):
                    m = TOKEN_CELL_RE.fullmatch(value)
                    note(mid, _tokens(m.group(1), m.group(2)) if m else None)
    named = set(CLAUDE_ID_RE.findall("\n".join(cells)))
    for i, cell in enumerate(cells):
        m = CLAUDE_NAME_RE.fullmatch(cell)
        if not m:
            continue
        mid = f"claude-{m.group(1).lower()}-{m.group(2).replace('.', '-')}"
        if mid not in named:
            continue
        # the figure is the next number cell (an icon cell may sit between), its unit beside it
        for j in range(i + 1, min(len(cells), i + 4)):
            v = TOKEN_CELL_RE.fullmatch(cells[j])
            if v:
                # a figure without its M or K unit is not trusted: a bare number here could be anything
                note(mid, _tokens(v.group(1), v.group(2)) if v.group(2) else None)
                break
    return {mid: next(iter(wins)) for mid, wins in found.items() if len(wins) == 1}


PAGE_DEADLINE_S = 30        # one clock for the whole fetch, however the server paces its bytes
PAGE_MAX_BYTES = 4_000_000
_PAGE_LOCK = threading.Lock()


def fetch_page(url: str, deadline_s: float = PAGE_DEADLINE_S, max_bytes: int = PAGE_MAX_BYTES) -> tuple[str | None, str]:
    """(the page text, why not). No proxy and no redirect (a redirect is a refusal, so the answer
    can only come from `url` itself), the final address checked against `url`, and the body read
    in chunks against one total deadline and a byte cap. Every failure is the page being
    unavailable, never an exception."""
    opener = urllib.request.build_opener(_NoRedirect(), urllib.request.ProxyHandler({}))
    req = urllib.request.Request(url, headers={"User-Agent": "agent-review"})
    end = time.monotonic() + deadline_s
    try:
        with opener.open(req, timeout=min(10, deadline_s)) as resp:  # noqa: S310 - fixed URL
            if resp.geturl() != url:
                return None, f"the answer came from {resp.geturl()}, not {url}"
            chunks, total = [], 0
            while True:
                if time.monotonic() >= end:
                    return None, f"the page was not complete within {deadline_s:g} s"
                piece = resp.read1(65536) if hasattr(resp, "read1") else resp.read(65536)
                if not piece:
                    break
                total += len(piece)
                if total > max_bytes:
                    return None, f"the page is over {max_bytes} bytes"
                chunks.append(piece)
    except (OSError, ValueError, http.client.HTTPException) as exc:   # URLError, HTTPError and timeouts are OSErrors
        return None, str(exc) or type(exc).__name__
    return b"".join(chunks).decode("utf-8", "replace"), ""


def claude_page() -> tuple[str | None, str]:
    """(the models page text, why not). Fetched at most once per process and kept: a failure is
    kept too, so one run never asks twice. Tests read a local file instead of the network."""
    with _PAGE_LOCK:
        with _WINDOW_LOCK:
            if "claude_page" in _WINDOWS:
                return _WINDOWS["claude_page"]  # type: ignore[return-value]
        if test_mode():
            local = os.environ.get("AGENT_REVIEW_CLAUDE_PAGE")
            try:
                got = (Path(local).read_text(encoding="utf-8"), "") if local else (None, "no page in test mode")
            except OSError as exc:
                got = (None, str(exc))
        else:
            got = fetch_page(CLAUDE_MODELS_URL)
        with _WINDOW_LOCK:
            return _WINDOWS.setdefault("claude_page", got)  # type: ignore[return-value]


def _codex_listing() -> str | None:
    """Raw `codex debug models` output, listed once per process (a failure is kept too)."""
    with _WINDOW_LOCK:
        if "codex_out" not in _WINDOWS:
            _WINDOWS["codex_out"] = _listing([cli_path("codex") or "codex", "debug", "models"])
        return _WINDOWS["codex_out"]  # type: ignore[return-value]


def codex_windows() -> dict[str, int]:
    """Per-slug windows from `codex debug models`, listed once per process."""
    out = _codex_listing()
    try:
        return parse_codex_windows(out) if out else {}
    except (ValueError, AttributeError, TypeError):
        return {}


def claude_windows() -> dict[str, int]:
    """Per-id windows from the models page, parsed once per process and outside the lock."""
    with _WINDOW_LOCK:
        cached = _WINDOWS.get("claude")
    if cached is None:
        page, _ = claude_page()
        parsed = parse_claude_windows(page) if page else {}
        with _WINDOW_LOCK:
            cached = _WINDOWS.setdefault("claude", parsed)
    return cached  # type: ignore[return-value]


def one_line(text: object, cap: int = 200) -> str:
    """Remote error text made safe to print: control characters (C0 and C1) and invisible
    codepoints out, whitespace collapsed, at most `cap` characters. Used where a daemon's or a
    page's error reaches a terminal."""
    flat = " ".join(re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", INVISIBLE_RE.sub("", str(text))).split())
    return flat if len(flat) <= cap else flat[:cap - 3] + "..."


def settle_window(cfg: dict) -> dict:
    """A copy of `cfg` with `window` and `window_source` set, in this order: the harness's own
    report for the model (codex), Anthropic's models page (claude), the seat's `window_override`.
    Ollama's /api/show is read by its runner, which has the call open. None and `unknown`
    when nothing answers; no number is ever assumed. `window_why` says why a window is unknown
    and how to fix it, so no caller reports a bare `unknown`; it is empty when a window is known."""
    model, harness = cfg["model"], cfg["harness"]
    window, source, why = None, "unknown", ""
    if harness == "codex":
        if win := codex_windows().get(model):
            window, source = win, "codex debug models"
        else:
            why = f"`codex debug models` gives no window for {model}"
    elif harness == "claude":
        wins = claude_windows()
        # the page may list the dated id of a model the seat names undated, or the reverse
        win = wins.get(model) or next((w for k, w in wins.items() if re.fullmatch(re.escape(model) + r"-\d{8}", k)
                                       or re.fullmatch(re.escape(k) + r"-\d{8}", model)), None)
        if win:
            window, source = win, CLAUDE_MODELS_URL
        else:
            page_error = claude_page()[1]
            why = (f"Anthropic's models page ({CLAUDE_MODELS_URL}) could not be read: {one_line(page_error)}" if page_error
                   else f"Anthropic's models page ({CLAUDE_MODELS_URL}) lists no window for {model}")
    elif harness == "ollama":
        why = f"Ollama's /api/show gives the window for {model} at call time"
    else:
        why = f"{HARNESSES[harness]['label']} reports no context window"
    if window is None and cfg.get("window_override"):
        window, source, why = cfg["window_override"], "seats file", ""
    if window is None:
        why += "; set `window` on this seat in the seats file from the vendor's documentation"
    return dict(cfg, window=window, window_source=source, window_why=why)


# ---------------------------------------------------------------- effort levels ---
# Effort levels belong to a model, so they come from the listing of the harness that serves it:
# `codex debug models` states supported_reasoning_levels per slug; `agent models` and `agy models`
# list one slug per level, so a base model's levels are the suffixes it is listed with; an Ollama
# tag's /api/show lists its think values. Claude Code lists nothing, so its levels are unknown and
# the requested effort is passed through unchecked, with levels_source `unknown` on the record.

def split_level(slug: str) -> tuple[str, str | None, bool]:
    """(base, level or None, fast) for a slug: `grok-4.7-high-fast` is (`grok-4.7`, `high`, True)."""
    fast = slug.endswith("-fast")
    core = slug[:-len("-fast")] if fast else slug
    for lv in LEVEL_WORDS:
        if core.endswith("-" + lv):
            return core[: -len(lv) - 1], lv, fast
    return core, None, fast


def levels_from_listing(listing: list[str], model: str) -> list[str]:
    """The levels a base model is listed with, in LEVEL_WORDS order: a `-fast` model takes the
    `-fast` slugs and any other model the rest."""
    base, _, want_fast = split_level(model)
    found = set()
    for slug_ in listing:
        b, lv, fast = split_level(slug_)
        if lv and b == base and fast == want_fast:
            found.add(lv)
    return [lv for lv in LEVEL_WORDS if lv in found]


def parse_codex_levels(out: str) -> dict[str, list[str]]:
    """slug -> supported_reasoning_levels from `codex debug models`, for the rows that state the field
    (a row without it is absent: its levels are unknown). An entry is a level name or {"effort": name}."""
    data = json.loads(out)
    rows = data.get("models", data) if isinstance(data, dict) else data
    res: dict[str, list[str]] = {}
    for m in rows:
        if not isinstance(m, dict) or not MODEL_NAME_RE.match(str(m.get("slug") or "")):
            continue
        raw = m.get("supported_reasoning_levels")
        if not isinstance(raw, list):
            continue
        names = [x.get("effort") if isinstance(x, dict) else x for x in raw]
        res[m["slug"]] = [n for n in names if isinstance(n, str) and TOKEN_RE.match(n)]
    return res


def cursor_models() -> list[str] | None:
    """What the Cursor CLI lists (`agent models`), once per process; None when it cannot say."""
    with _WINDOW_LOCK:
        if "cursor_models" not in _WINDOWS:
            path = cli_path("agent")
            out = _listing([path, "models"]) if path else None
            _WINDOWS["cursor_models"] = parse_cursor_models(out) if out else None
        return _WINDOWS["cursor_models"]  # type: ignore[return-value]


def ollama_levels(show: dict) -> list[str]:
    """The think values a tag's /api/show lists, as levels: `off` when the tag can turn thinking
    off (an unlisted block or a listed false), then its listed level names."""
    block = show.get("thinking") if isinstance(show.get("thinking"), dict) else {}
    values = block.get("values") if isinstance(block.get("values"), list) else None
    return (["off"] if values is None or any(v is False for v in values) else []) \
        + [v for v in (values or []) if isinstance(v, str)]


def level_info(harness: str, model: str) -> tuple[list[str] | None, str]:
    """(the effort levels this model accepts, where that came from). (None, "unknown") when its
    harness lists none for it: nothing is assumed."""
    unknown: tuple[None, str] = (None, "unknown")
    if harness == "codex":
        out = _codex_listing()
        try:
            got = parse_codex_levels(out) if out else {}
        except (ValueError, AttributeError, TypeError):
            got = {}
        return (got[model], "codex debug models") if model in got else unknown
    if harness in ("cursor", "antigravity"):
        listing = cursor_models() if harness == "cursor" else agy_models()
        if listing is None:
            return unknown
        levels = levels_from_listing(listing, model)
        if levels or model in listing:
            return levels, "agent models" if harness == "cursor" else "agy models"
    return unknown


def settle_levels(cfg: dict) -> dict:
    """A copy of `cfg` with `levels` and `levels_source` set from the harness's own listing for
    the model. A listing that does not offer the requested effort refuses it, naming the levels,
    except for agy, which substitutes the nearest listed level at run time (pick_agy_model); a
    listing that offers no level drops a defaulted effort and refuses a requested one. Unknown
    levels (levels_source `unknown`) check nothing. Ollama's are read from /api/show by its runner."""
    harness = cfg["harness"]
    if harness == "ollama":
        return dict(cfg, levels=None, levels_source="ollama /api/show")
    if fake_bin():
        return dict(cfg, levels=None, levels_source="unknown")
    levels, source = level_info(harness, cfg["model"])
    cfg = dict(cfg, levels=levels, levels_source=source)
    effort = cfg.get("effort")
    if effort is None or levels is None or harness == "antigravity" or effort in levels:
        return cfg
    if not levels:
        if cfg.get("effort_defaulted"):
            return dict(cfg, effort=None)
        raise ReviewError(f"{cfg['model']} lists no effort levels in {source}, so --effort {effort} cannot be applied")
    raise ReviewError(f"{harness} {cfg['model']} takes effort {', '.join(levels)} ({source}), not {effort!r}")


def _agy_split(model: str) -> tuple[str, str | None]:
    for lv in LEVEL_WORDS:
        if model.endswith("-" + lv):
            return model[: -len(lv) - 1], lv
    return model, None


def pick_agy_model(model: str, effort: str | None, listing: list[str]) -> tuple[str, str | None]:
    """The slug to send, from what the CLI lists. Every listed slug names its level, so `--effort` becomes the suffix.
    A slug that is listed is used as given. Otherwise the nearest listed level of the same base, then of the same
    family (`gemini`, `claude`) in the CLI's order, with a note saying what was asked for and what runs. Nothing of
    the family listed is a refusal that names the list; the panel never changes vendor behind a member's name."""
    base, named = _agy_split(model)
    wanted = named or effort or "high"
    if model in listing:
        return model, None
    if named is None and f"{model}-{wanted}" in listing:
        return f"{model}-{wanted}", None
    family = re.match(r"[a-z]+", model)
    family = family.group(0) if family else model
    nearest = [wanted] + [lv for lv in reversed(LEVEL_WORDS[: LEVEL_WORDS.index(wanted)])] + list(LEVEL_WORDS[LEVEL_WORDS.index(wanted) + 1:]) \
        if wanted in LEVEL_WORDS else [wanted]
    same_base = [m for m in listing if m.startswith(base + "-")]
    same_family = [m for m in listing if m.startswith(family + "-")]
    for pool in (same_base, same_family):
        for lv in nearest:
            hit = next((m for m in pool if m.endswith("-" + lv)), None)
            if hit:
                asked = model + (f" at effort {effort}" if effort and named is None else "")
                return hit, f"agy does not list {asked}; running {hit}"
    raise ReviewError(f"agy lists no {family} model to run {model}{' at effort ' + effort if effort else ''}; it offers: "
                      + (", ".join(listing) or "nothing"), EXIT_FAILED)


# ---------------------------------------------------------------- agy over ACP ---
# Antigravity's library route. `agy acp` speaks the Agent Client Protocol (version 1) on stdio, one
# JSON-RPC object per line. The client names the session's MCP servers in session/new, so nothing
# is saved to agy's config, and in Default mode agy asks the client before each tool call
# (session/request_permission). agy documents none of the shapes it sends and changed them inside a
# patch release: 1.5.25 named an MCP tool `mcp_<server>_<tool>` in toolCall.name; 1.5.26 sends
# `call_mcp_tool` with ServerName and ToolName in its arguments, after the model has read the tool's
# description from a file agy writes in its state folder (AGY_MCP_STATE), a read it does not ask
# about. So nothing here matches on agy's names. A request is the library's by what this client
# made up: the session's server name, random for each call, and the library's own tool names (see
# AgyLibraryTurn._place). The options are `allow_once` and `reject_once`; a refused call comes back
# `failed` and agy ends the turn there. The prompt's result holds `stopReason` and `usage`
# (inputTokens, outputTokens, cachedReadTokens, with totalTokens their sum).
ACP_PROTOCOL = 1
ACP_STEP_TIMEOUT = 60        # each set-up request: initialize, session/new, set_model, set_mode
ACP_CLOSE_TIMEOUT = 10       # the wait for a canceled turn to end, and for the CLI to exit
AGY_ACP_MODE = "default"     # the mode in which agy asks the client before every tool call
AGY_REFUSALS_MAX = 5         # refused requests for agy's own tools before the turn is canceled
AGY_ARG_COPIES = ("rawInput", "args")    # where a request carries its arguments; agy 1.5.26 sends both
# The dispatch form: a tool whose whole argument list is a server, a tool and that tool's arguments.
# An ASCII key is compared lower-cased without `_` and `-`, so ServerName, server_name and
# serverName are one key. The table holds only words a dispatcher would use: an everyday word such
# as `name`, `input` or `params` could be an argument of one of agy's own tools. Any key outside
# the table means the tool takes an argument of its own and is not a dispatcher.
AGY_DISPATCH_KEYS = {"server": "server", "servername": "server", "mcpserver": "server", "mcpservername": "server",
                     "tool": "tool", "toolname": "tool", "mcptool": "tool", "mcptoolname": "tool",
                     "arguments": "arguments", "toolarguments": "arguments", "toolargs": "arguments",
                     "toolinput": "arguments"}
AGY_NAME_SEPARATORS = "_-./:@ "          # between `mcp`, the server and the tool in the named form
AGY_KEYS_KEPT = 20                       # distinct labels kept in a count the model or agy can grow
# a library tool's name as a word of its own in a request's arguments (`read`, never the `read` of `read_resource`)
AGY_TOOL_WORD = re.compile(r"(?<![A-Za-z0-9_])(?:%s)(?![A-Za-z0-9_])" % "|".join(map(re.escape, library.TOOL_NAMES)))
AGY_SHAPES_KEPT = 5                      # unplaced requests kept, as shapes, in the call's usage
LIBRARY_CALL, OWN_TOOL, UNPLACED = "library", "own", "unplaced"
# agy ends the turn when the client refuses a call (seen on 1.5.26, 2026-12-07: `end_turn` with no
# message). The session stays open, so the seat is told why and asked to go on.
AGY_REFUSED_NOTE = (
    "A tool call you made was refused: {tools}. That refusal is final, and the same call would be refused again. "
    "Your only tools here are the library's (list_files, search, outline, read and write, on the `{server}` "
    "MCP server). Carry on with the task from where you stopped, count the refused step as refused, and finish by "
    "writing your complete answer to {reply} with the library's write tool.")
# Under agy's state folder: where 1.5.26 writes a session server's tool descriptions, one folder per
# server name, and leaves them when the session ends.
AGY_MCP_STATE = ("antigravity-cli", "mcp")


class AcpTimeout(ReviewError):
    """A request the agent did not answer by its deadline."""


class AcpClient:
    """JSON-RPC 2.0 over a child's stdio as ACP frames it. A thread reads the child's lines into
    a queue, so every wait has a deadline; each line is kept in `transcript`. `deadline` is a
    time.monotonic() value for the whole call, and a caller may bring it forward."""

    def __init__(self, proc: subprocess.Popen, deadline: float, transcript) -> None:
        self.proc, self.deadline, self.transcript = proc, deadline, transcript
        self._next_id = 0
        self._lines: queue.Queue = queue.Queue()
        self.reader = threading.Thread(target=self._pump, daemon=True)
        self.reader.start()

    def _pump(self) -> None:
        try:
            for line in self.proc.stdout:
                self._lines.put(line)
        except (OSError, ValueError):   # the pipe was closed under the reader when the call was stopped
            pass
        self._lines.put(None)

    def send(self, msg: dict) -> None:
        try:
            self.proc.stdin.write(json.dumps(msg, ensure_ascii=False) + "\n")
            self.proc.stdin.flush()
        except (OSError, ValueError) as exc:
            raise ReviewError(f"agy acp stopped taking input ({exc.__class__.__name__})", EXIT_FAILED)

    def request(self, method: str, params: dict, on_message=None, timeout: float | None = None) -> dict:
        """Send one request and return its result. Until the answer arrives, every message the
        agent starts goes to `on_message`, which returns the `result` or `error` member for a
        request of the agent's (None: method not found). A JSON-RPC error, the child's exit or
        the deadline raises."""
        self._next_id += 1
        rid = self._next_id
        self.send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        step_end = time.monotonic() + timeout if timeout else None
        while True:
            # read each pass, since the call's deadline can move; checked before the read, so an
            # agent that keeps sending lines cannot hold the call past it
            left = min(self.deadline, step_end or self.deadline) - time.monotonic()
            try:
                if left <= 0:
                    raise queue.Empty
                line = self._lines.get(timeout=left)
            except queue.Empty:
                if step_end is not None and step_end < self.deadline:    # this step's own limit, not the call's
                    raise ReviewError(f"agy acp did not answer {method} in {timeout:g} s", EXIT_FAILED)
                raise AcpTimeout(f"agy acp did not answer {method} in time", EXIT_FAILED)
            if line is None:
                raise ReviewError(f"agy acp exited before it answered {method}", EXIT_FAILED)
            self.transcript.write(line if line.endswith("\n") else line + "\n")
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                continue          # not protocol: a stray line on stdout, already kept in the transcript
            except RecursionError:
                raise ReviewError(f"agy acp sent a line nested too deeply to read while this client waited for {method}; "
                                  "the line is the last one in the kept exchange", EXIT_FAILED)
            if not isinstance(msg, dict):
                continue
            if "method" in msg:
                answer = on_message(msg) if on_message else None
                if "id" in msg:
                    self.send({"jsonrpc": "2.0", "id": msg["id"], **(answer or {
                        "error": {"code": -32601, "message": f"method not found: {msg['method']}"}})})
            elif msg.get("id") == rid:
                if msg.get("error") is not None:
                    err = msg["error"]
                    detail = err.get("message") if isinstance(err, dict) else err
                    raise ReviewError(f"agy acp refused {method}: {one_line(detail, 300)}", EXIT_FAILED)
                return msg["result"] if isinstance(msg.get("result"), dict) else {}


class AgyLibraryTurn:
    """The client's side of a library seat's session. Rules on each permission request: a tool of
    the session's library server is allowed once, anything else (agy's own file, shell and web tools,
    any other server) is refused once. Past AGY_REFUSALS_MAX refusals or LIBRARY_MAX_TURNS requests
    the turn is canceled, so no model loops on a refusal. A request that names the session's server
    in a shape `_place` does not know is never allowed either; before any library call has been
    allowed it stops the call at once with the request's shape, because then agy's format is the
    likely cause and no further turn can work. Also collects the final message (the text after the
    last tool call), the library calls agy reported as completed (`done`, which the caller holds
    against the library server's own log) and each tool of agy's own that ran to the end without
    this client's yes. One such read is part of the route and not counted: agy writes the server's
    tool descriptions in a folder named for the server, and the model reads them there with agy's
    read tool. `descriptors` is where agy 1.5.26 keeps that folder; one found anywhere else is
    listed in `moved`."""

    def __init__(self, client, session_id: str, server: str, descriptors: Path) -> None:
        self.client, self.session_id, self.server = client, session_id, server
        self.descriptors = Path(os.path.realpath(descriptors))
        self.text: list[str] = []
        self.requests = 0
        self.allowed = 0                         # library calls this client allowed
        self.refused: dict[str, int] = {}
        self.unplaced: list[str] = []            # shapes of requests naming the server that could not be placed
        self.done: dict[str, int] = {}           # library tool -> calls agy reported as completed
        self.moved: list[str] = []               # descriptor folders read that are not `descriptors`
        self.ran_unasked: dict[str, int] = {}
        self.unanswered: dict[str, int] = {}     # requests of the agent's this client does not serve
        self.context: dict | None = None
        self.canceled: str | None = None
        self.stopped_on: str | None = None       # the unplaced request that stopped the call, as a shape
        self.dispatcher: str | None = None       # the tool name of the first dispatch-form call allowed
        self._allowed_ids: dict[str, str] = {}   # toolCallId of each allowed call -> its library tool
        self._judged: set = set()                # (id, label) of each completed call already looked at
        self._seen: set = set()

    @staticmethod
    def _text(text: object, cap: int) -> str:
        """Text the model or agy chose, for a label: one line, capped, and ASCII only, so no
        look-alike letter stands in for a real name where a person reads it."""
        return one_line(text, cap).encode("ascii", "replace").decode("ascii")

    @staticmethod
    def _bump(counts: dict[str, int], label: str) -> None:
        """Count `label`; past AGY_KEYS_KEPT distinct labels the rest share one, so the record stays small."""
        if label not in counts and len(counts) >= AGY_KEYS_KEPT:
            label = "others"
        counts[label] = counts.get(label, 0) + 1

    def on_message(self, msg: dict) -> dict | None:
        method = msg.get("method")
        params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
        if method == "session/request_permission":
            return {"result": {"outcome": self._rule(params)}}
        if method == "session/update":
            self._update(params.get("update") if isinstance(params.get("update"), dict) else {})
        elif "id" in msg:
            self._bump(self.unanswered, self._text(method, 80))
        return None

    def _cancel(self, why: str) -> dict:
        if self.canceled is None:
            self.canceled = why
            self.client.send({"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": self.session_id}})
            self.client.deadline = min(self.client.deadline, time.monotonic() + ACP_CLOSE_TIMEOUT)
        return {"outcome": "cancelled"}

    @staticmethod
    def _dispatch(args: dict) -> tuple[str, str] | None:
        """(server, tool) when `args` is the dispatch form and nothing else: each key is one of
        AGY_DISPATCH_KEYS, no role is given twice, the server and the tool are text, and the tool's
        arguments, when given, are an object. None for anything else."""
        roles: dict = {}
        for key, value in args.items():
            plain = isinstance(key, str) and key.isascii()
            role = AGY_DISPATCH_KEYS.get(key.replace("_", "").replace("-", "").lower()) if plain else None
            if role is None or role in roles:
                return None
            roles[role] = value
        if not isinstance(roles.get("server"), str) or not isinstance(roles.get("tool"), str):
            return None
        if not isinstance(roles.get("arguments", {}), (dict, type(None))):
            return None
        return roles["server"], roles["tool"]

    def _shape(self, name: str | None, copies: list[dict]) -> str:
        """A request as a line for a message and the run record: the tool's name and, for each
        argument, its key and the kind of value it holds. No value is printed but a library tool's
        name: the model writes the arguments."""
        def kind(value) -> str:
            if isinstance(value, str):
                return ("this call's server" if value == self.server else
                        "text naming this call's server" if self.server in value else
                        f"'{value}'" if value in library.TOOL_NAMES else "text")
            return {bool: "true or false", int: "number", float: "number", dict: "dict", list: "list",
                    type(None): "null"}.get(type(value), "value")
        args = ", ".join(f"{k}={kind(v)}" for k, v in list((copies[0] if copies else {}).items())[:8])
        return self._text(f"{name or 'an unnamed tool'}({args})", 150)

    def _place(self, call: dict) -> tuple[str, str, str | None]:
        """(a label safe to print, LIBRARY_CALL or OWN_TOOL or UNPLACED, the library tool when it is one).
        A request is a library call in one of two forms, neither tied to a name agy chose:
        the named form, where the tool's name is this session's server and one library tool, joined
        by separators with or without `mcp` (1.5.25's `mcp_<server>_<tool>`); and the dispatch
        form, where every copy of the arguments is a server, a tool and that tool's arguments and
        nothing more, naming this server and a library tool (1.5.26's `call_mcp_tool`). The server
        name is random for each call, so nothing else carries it by chance. The dispatch form rests
        on arguments the model writes, so it is held tighter: the tool has a name, every copy agy
        sends is an object, and once one such call has been allowed only that tool's name is taken
        for the dispatcher. A request that names the server and a library tool any other way reads
        as a library call in a form this client does not know: UNPLACED, refused like the rest and
        kept as a shape. One that names the server alone (agy's `list_resources`) is the model
        looking around, an OWN_TOOL."""
        name = call.get("name") if isinstance(call.get("name"), str) and call.get("name") else None
        given = [call[k] for k in AGY_ARG_COPIES if call.get(k) is not None]
        copies = [a for a in given if isinstance(a, dict)]
        if name and self.server in name:
            rest = [p for p in (part.strip(AGY_NAME_SEPARATORS) for part in name.split(self.server))
                    if p and p.lower() != "mcp"]
            if len(rest) == 1 and rest[0] in library.TOOL_NAMES:
                return self._text(name, 80), LIBRARY_CALL, rest[0]
            return self._shape(name, copies), UNPLACED, None     # agy put this call's server in a tool's name
        reads = [self._dispatch(a) for a in copies]
        if name and reads and all(reads) and len(copies) == len(given):
            server, tool = reads[0]
            label = self._text(f"{name}({server}/{tool})", 80)
            if len(set(reads)) == 1 and server == self.server and tool in library.TOOL_NAMES:
                if self.dispatcher in (None, name):
                    return label, LIBRARY_CALL, tool
                return self._shape(name, copies), UNPLACED, None    # a second dispatcher in one session
            return label, OWN_TOOL, None        # another server, no tool of the library's, or copies that disagree
        try:
            said = json.dumps(given, default=str)
        except (RecursionError, ValueError):    # nested too deeply to print: nothing in it is taken on trust
            said = self.server + " " + library.TOOL_NAMES[0]
        if self.server in said and AGY_TOOL_WORD.search(said):
            return self._shape(name, copies), UNPLACED, None
        return self._text(name or call.get("title") or "an unnamed tool", 80), OWN_TOOL, None

    def _descriptor_folder(self, update: dict) -> Path | None:
        """The folder of this session's tool descriptions, when the update is agy's read tool on
        files inside it and nowhere else: every path lies under one folder named for the session's
        server. Where agy keeps that folder is its own business and has no part in this."""
        places = update.get("locations")
        if not (update.get("kind") == "read" or update.get("name") == "read_file") or not isinstance(places, list) or not places:
            return None
        folders = set()
        for place in places:
            path = place.get("path") if isinstance(place, dict) else None
            if not isinstance(path, str):
                return None
            named = [p for p in Path(os.path.realpath(path)).parents if p.name == self.server]
            if not named:
                return None
            folders.add(named[0])
        return folders.pop() if len(folders) == 1 else None

    def _rule(self, params: dict) -> dict:
        if self.canceled is not None:
            return {"outcome": "cancelled"}
        call = params.get("toolCall") if isinstance(params.get("toolCall"), dict) else {}
        label, verdict, tool = self._place(call)
        options = params.get("options") if isinstance(params.get("options"), list) else []
        # a malformed option is no option: the request is then canceled below, never guessed at
        by_kind = {o["kind"]: o.get("optionId") for o in options if isinstance(o, dict) and isinstance(o.get("kind"), str)}
        self.requests += 1
        if self.requests > LIBRARY_MAX_TURNS:
            return self._cancel(f"the model used all {LIBRARY_MAX_TURNS} tool calls without ending the task")
        if verdict == LIBRARY_CALL:
            if by_kind.get("allow_once") is None:
                return self._cancel(f"agy offered no allow_once option for {label}, so the library call could not be allowed")
            self.allowed += 1
            name = call.get("name")
            if self.dispatcher is None and self.server not in name:
                self.dispatcher = name
            if isinstance(call.get("toolCallId"), str):
                self._allowed_ids[call["toolCallId"]] = tool
            return {"outcome": "selected", "optionId": by_kind["allow_once"]}
        if verdict == UNPLACED:
            if len(self.unplaced) < AGY_SHAPES_KEPT:
                self.unplaced.append(label)
            if not self.allowed:
                # no library call has worked in this session, so another turn would meet the same wall
                self.stopped_on = label
                return self._cancel(f"agy sent a tool request this client cannot place: {label}")
        self.refused[label] = self.refused.get(label, 0) + 1
        if sum(self.refused.values()) > AGY_REFUSALS_MAX:
            return self._cancel(f"the model asked for tools outside its library more than {AGY_REFUSALS_MAX} times "
                                f"({', '.join(sorted(self.refused))})")
        if by_kind.get("reject_once") is None:
            return self._cancel(f"agy offered no reject_once option for {label}, so the call could not be refused")
        return {"outcome": "selected", "optionId": by_kind["reject_once"]}

    def _update(self, update: dict) -> None:
        kind = update.get("sessionUpdate")
        if kind == "agent_message_chunk":
            content = update.get("content")
            if isinstance(content, dict) and content.get("type") == "text":
                self.text.append(str(content.get("text") or ""))
        elif kind in ("tool_call", "tool_call_update"):
            call_id = update.get("toolCallId") if isinstance(update.get("toolCallId"), str) else None
            if call_id is None or call_id not in self._seen:
                self._seen.add(call_id)
                self.text.clear()         # what came before a tool call was not the final message
            # Counted: a completed call that is not the library's and is not the read of the tool
            # descriptions, whether agy never asked about it or ran it after a refusal (only the
            # library's are ever allowed here). A call that failed is not counted: the refusal or the
            # profile stopped it. Judged once per id and tool; a call with no id is counted each time.
            if update.get("status") == "completed":
                label, verdict, tool = self._place(update)
                if call_id in self._allowed_ids:
                    # the end of a call this client allowed: whatever the update now looks like, it
                    # is counted as that library call, and the library's own log has to show it
                    tool = self._allowed_ids[call_id]
                    label, verdict = f"allowed {tool}", LIBRARY_CALL
                again = call_id is not None and (call_id, label) in self._judged
                self._judged.add((call_id, label))
                if again:
                    return
                if verdict == LIBRARY_CALL:
                    if call_id is not None:     # with no id a repeat cannot be told from a second call
                        self.done[tool] = self.done.get(tool, 0) + 1
                    return
                folder = self._descriptor_folder(update)
                if folder is not None:
                    if folder != self.descriptors and str(folder) not in self.moved:
                        self.moved.append(str(folder))
                    return
                places = update.get("locations")
                first = places[0].get("path") if isinstance(places, list) and places and isinstance(places[0], dict) else None
                if isinstance(first, str):      # which file it touched says what kind of stray it was
                    label = self._text(f"{label} of {first}", 200)
                self._bump(self.ran_unasked, label)
        elif kind == "usage_update":
            self.context = {k: update[k] for k in ("used", "size") if k in update}


def _agy_library_dialogue(client: AcpClient, cfg: dict, cwd: Path, name: str, server: list[str],
                          descriptors: Path, prompt: str, finished) -> dict:
    """One library seat's session over ACP: set up the session with the library server (`server`,
    under `name`) as its only MCP server, on the call's model and in the asking mode, send the
    brief, rule on each tool call, close the session. A turn that agy ended at a refused call is
    followed by AGY_REFUSED_NOTE in the same session, unless `finished()` says the reply is already
    complete. Returns {text, usage, error, done}; the usage sums every turn's and carries the
    version agy gave for itself, and `done` counts the library calls agy reported as completed."""
    init = client.request("initialize", {
        "protocolVersion": ACP_PROTOCOL, "clientInfo": {"name": "agent-review", "version": library.SERVER_VERSION},
        # no file or terminal service: agy reaches files only through its own tools, which are refused
        "clientCapabilities": {"fs": {"readTextFile": False, "writeTextFile": False}, "terminal": False}},
        timeout=ACP_STEP_TIMEOUT)
    if init.get("protocolVersion") != ACP_PROTOCOL:
        raise ReviewError(f"agy acp answered with protocol version {init.get('protocolVersion')!r}; this route "
                          f"speaks version {ACP_PROTOCOL}. Run the seat inline, or update agent-review", EXIT_FAILED)
    new = client.request("session/new", {"cwd": str(cwd), "mcpServers": [
        {"name": name, "command": server[0], "args": server[1:], "env": []}]}, timeout=ACP_STEP_TIMEOUT)
    session_id = new.get("sessionId")
    if not isinstance(session_id, str) or not session_id:
        raise ReviewError("agy acp opened no session (session/new returned no sessionId)", EXIT_FAILED)
    client.request("session/set_model", {"sessionId": session_id, "modelId": cfg["model"]}, timeout=ACP_STEP_TIMEOUT)
    modes = new.get("modes") if isinstance(new.get("modes"), dict) else {}
    if modes.get("currentModeId") != AGY_ACP_MODE:
        # any other mode lets agy run tools of its own without asking; a refusal here fails the call
        client.request("session/set_mode", {"sessionId": session_id, "modeId": AGY_ACP_MODE}, timeout=ACP_STEP_TIMEOUT)
    turn = AgyLibraryTurn(client, session_id, name, descriptors)
    error, spent, prompts, text = None, {}, 0, prompt
    try:
        while True:
            refused_before = sum(turn.refused.values())
            prompts += 1
            result = client.request("session/prompt", {"sessionId": session_id, "prompt": [{"type": "text", "text": text}]},
                                    on_message=turn.on_message)
            for key, value in (result.get("usage") if isinstance(result.get("usage"), dict) else {}).items():
                if _count(value) is not None:
                    spent[key] = spent.get(key, 0) + value
            stop = result.get("stopReason")
            if turn.canceled is not None:
                error = turn.canceled
            elif stop != "end_turn":
                error = f"agy ended the turn with stop reason {stop!r}, not end_turn"
            refused_now = sorted(turn.refused)[:8] if sum(turn.refused.values()) > refused_before else []
            if error or not refused_now or finished():
                break
            # agy ends a turn at a refused call. The session is still open, so the seat is told once per
            # such turn; each one took a new refusal, and those are capped (AGY_REFUSALS_MAX).
            text = AGY_REFUSED_NOTE.format(tools=", ".join(refused_now), server=name, reply=library.REPLY)
            turn.text.clear()
    except AcpTimeout:
        if turn.canceled is None:
            raise
        error = f"{turn.canceled}; agy did not end the canceled turn in {ACP_CLOSE_TIMEOUT} s"
    else:
        try:
            client.request("session/close", {"sessionId": session_id}, timeout=ACP_CLOSE_TIMEOUT)
        except ReviewError as exc:      # the turn's outcome stands; the CLI is stopped by the caller either way
            print(f"agent-review: {exc}", file=sys.stderr)
    info = init.get("agentInfo") if isinstance(init.get("agentInfo"), dict) else {}
    usage = dict(spent, turns=turn.requests, prompts=prompts, own_tool_items=turn.ran_unasked,
                 refused_requests=turn.refused,
                 **({"agy_version": one_line(info["version"], 60)} if isinstance(info.get("version"), str) else {}),
                 **({"unplaced_requests": turn.unplaced} if turn.unplaced else {}),
                 **({"tool_descriptions_moved": turn.moved} if turn.moved else {}),
                 **({"unanswered_requests": turn.unanswered} if turn.unanswered else {}),
                 **({"context": turn.context} if turn.context else {}))
    return {"text": "".join(turn.text).strip() or None, "usage": usage, "error": error, "done": turn.done,
            "stopped_on": turn.stopped_on}


def agy_unplaced_error(shape: str, installed: str | None, probed: object, exchange: str) -> str:
    """The error for a call stopped on a request the client could not place. The cause is not the
    model straying, so it says which agy this is, which version the route was last proven on, what
    the request looked like and where the whole exchange is kept."""
    proof = (f"its library probe passed on {one_line(probed, 60)}" + (", this same version" if probed == installed else "")
             if isinstance(probed, str) else "it has no passing library probe on record")
    return (f"agy {installed or 'of an unreported version'} sent a tool request this client cannot place ({proof}): "
            f"{shape}. The request names this call's library server, so it was taken for a library call in an unknown "
            f"format: nothing was allowed and the call was stopped. Exchange: {exchange} in the run's work folder")


def _run_agy_library(cfg: dict, brief_path: Path, timeout: int, work: Path) -> dict:
    """A library seat on Antigravity: `agy acp` under the library Seatbelt profile, started in the
    call's own empty folder, with the library server passed for this session only. The client
    allows the five library tools and refuses every other request agy makes. The profile bounds
    whatever the CLI does without asking, and a tool of its own that completes that way is counted
    under `own_tool_items`, which fails a probe. `cfg["model"]` is the slug to send."""
    root = library_root(cfg)
    prompt, meta = library_prompt(cfg, brief_path)
    cwd = library_cwd(work, cfg)
    deny = cfg["library"].get("deny_read") or []
    profile = write_library_profile(work, "antigravity", root, deny, cwd)
    profile_holds(profile, root, deny)
    argv = sandboxed([cli_path("agy"), "acp", "--disable-telemetry"], profile)
    name = f"agy-{slug(cfg.get('member') or 'antigravity')}"
    # A name of this call's own: it cannot match a server saved in the user's agy config, a second
    # agy seat never shares the descriptor folder, and the folder agy leaves is this call's to remove.
    server_name = f"{library.SERVER_NAME}-{secrets.token_hex(4)}"
    descriptors = cli_state_home("antigravity").joinpath(*AGY_MCP_STATE, server_name)
    if STOPPING.is_set():
        return _failed("stopped before the call started")
    err_path = work / f"{name}-stderr.txt"
    with (work / f"{name}-stdout.txt").open("w", encoding="utf-8") as transcript, \
            err_path.open("w", encoding="utf-8") as err_file:
        try:
            proc = procguard.popen(argv, timeout=timeout, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=err_file, text=True, encoding="utf-8", errors="replace", bufsize=1,
                                   cwd=str(cwd), env=library_env(root))
        except RuntimeError:            # procguard closed by stop_children() after the check above
            return _failed("stopped before the call started")
        client = AcpClient(proc, time.monotonic() + timeout, transcript)
        timed_out = False
        try:
            out = _agy_library_dialogue(client, cfg, cwd, server_name, library_server_argv(cfg, root), descriptors, prompt,
                                        lambda: reply_complete(root, meta.get("input_end")) is not None)
        except AcpTimeout:
            timed_out = True
            out = {"text": None, "usage": {}, "error": f"timeout after {timeout} s", "done": {}}
        except ReviewError as exc:
            out = {"text": None, "usage": {}, "error": str(exc), "done": {}}
        finally:
            # closing its input ends `agy acp`; the watchdog then sweeps the group (the library server)
            try:
                proc.stdin.close()
            except OSError:
                pass
            try:
                proc.wait(timeout=ACP_CLOSE_TIMEOUT)
            except subprocess.TimeoutExpired:
                procguard.stop(proc.pid)
                proc.wait(timeout=ACP_CLOSE_TIMEOUT)
            procguard.release(proc)
            # the reader ends when the pipe does; a process that left the group could hold it open,
            # and closing under a blocked read would wait on it without limit
            client.reader.join(ACP_CLOSE_TIMEOUT)
            if client.reader.is_alive():
                print("agent-review: agy's output pipe is still open after the CLI was stopped, so something it "
                      "started is still running; check `ps` for it", file=sys.stderr)
            else:
                proc.stdout.close()
            if descriptors.is_symlink() or (descriptors.exists() and not descriptors.is_dir()):
                print(f"agent-review: {descriptors} is not a plain folder, so it was left as it is; look at it and "
                      "remove it by hand", file=sys.stderr)
            elif descriptors.is_dir():
                try:
                    shutil.rmtree(descriptors)
                except OSError as exc:      # the call's result stands; the leftover is named
                    print(f"agent-review: could not remove {descriptors}, which agy wrote for this call "
                          f"({exc.__class__.__name__}); remove it by hand", file=sys.stderr)
    usage = out["usage"]
    for folder in map(Path, usage.get("tool_descriptions_moved") or []):
        left = None
        if folder.is_symlink() or not folder.is_dir():
            left = "it is not a plain folder"
        elif cli_state_home("antigravity") not in folder.parents:
            left = "it is outside agy's state folder"
        else:
            try:
                shutil.rmtree(folder)
            except OSError as exc:
                left = f"removing it failed ({exc.__class__.__name__})"
        print(f"agent-review: agy moved its tool descriptions: this call's were read from {folder}, not from "
              f"{descriptors}. The read is not counted against the seat, and the folder "
              + ("was removed" if left is None else f"was left because {left}: remove it by hand"), file=sys.stderr)
    said = err_path.read_text(encoding="utf-8", errors="replace").strip()
    if not said:
        err_path.unlink()
    error, final = out["error"], False
    if error and said and not timed_out:    # at a timeout the file holds the guard's own stop notice
        error = f"{error} (agy: {one_line(said[-200:])})"
    if out.get("stopped_on"):
        error, final = agy_unplaced_error(out["stopped_on"], usage.get("agy_version"),
                                          (last_passed_probe(cfg) or {}).get("version"), f"{name}-stdout.txt"), True
    # The library server logs every call it receives. A call agy reports as completed that is not in
    # that log was not a library call, whatever its request looked like: the answer is not used.
    received: dict[str, int] = {}
    for call in library.read_calls(root):
        received[call.get("tool")] = received.get(call.get("tool"), 0) + 1
    ghosts = {t: n - received.get(t, 0) for t, n in sorted(out["done"].items()) if n > received.get(t, 0)}
    if ghosts:
        for tool, n in ghosts.items():
            usage.setdefault("own_tool_items", {})[f"allowed as the library's {tool}, never received by it"] = n
        error, final = ("agy reported library calls as completed that the library server never received "
                        f"({', '.join(f'{t} x{n}' for t, n in ghosts.items())}), so a request this client allowed went "
                        "somewhere else; the seat's answer is not used"), True
    return {"text": None if error else out["text"], "usage": dict(usage, **meta), "model_reported": None,
            "exit_code": EXIT_FAILED if error else EXIT_OK, "error": error[:500] if error else None,
            **({"error_final": True} if final else {})}


def _run_agy(cfg: dict, brief_path: Path, stage: Path, timeout: int, work: Path) -> dict:
    """The Antigravity CLI. Inline: print mode and plan mode, one JSON result, under a Seatbelt
    write-deny profile; it takes the prompt on argv, which it truncates silently past about 187 KB,
    so its row's `inline_limit` sends a longer prompt as a file (routed_prompt). Library mode: one
    session over `agy acp` (_run_agy_library). Either way the model slug is checked against the
    CLI's live list first, since the CLI refuses a slug it does not list and the list changes
    with its releases."""
    requested, note = cfg["model"], None
    listing = agy_models()
    if listing is None:
        base, named = _agy_split(requested)
        model_slug = requested if named else f"{requested}-{cfg['effort'] or 'high'}"
        note = f"agy would not list its models; sending {model_slug} unchecked"
    else:
        model_slug, note = pick_agy_model(requested, cfg["effort"], listing)
    cfg = dict(cfg, model=model_slug)   # a copy: the caller's cfg keeps the configured model
    substituted = {"from": requested, "to": model_slug, "why": note} if note else None
    if note:
        print(f"  antigravity: {note}")
    if cfg.get("library"):
        res = dict(_run_agy_library(cfg, brief_path, timeout, work), model=model_slug)
        if substituted:
            res["model_substituted"] = substituted
        return res
    prompt, meta, cwd = routed_prompt(cfg, brief_path, stage, work)
    # the level rides in the slug; agy refuses --effort beside a leveled slug, and it lists leveled slugs only
    argv = [cli_path("agy"), "--output-format", "json", "--model", model_slug, "--print-timeout", "0", "--mode", "plan"]
    argv += ["-p", prompt]
    argv = sandboxed(argv, write_sandbox_profile(work, "antigravity", cwd))
    proc = _spawn(argv, None, timeout, cwd, work, f"agy-{slug(cfg.get('member') or 'antigravity')}")
    if isinstance(proc, dict):
        return proc
    data = {}
    for line in reversed(proc.stdout.strip().splitlines()):
        try:
            data = json.loads(line)
            break
        except json.JSONDecodeError:
            continue
    if not data:
        return _failed(proc.stderr.strip()[-300:] or "agy output is not JSON")
    error = None
    if data.get("status") not in (None, "SUCCESS"):
        # the CLI puts its message in `error` and leaves `response` empty; stderr is the last resort
        detail = str(data.get("error") or data.get("response") or proc.stderr.strip()[-300:] or "")[:300]
        error = f"status {data.get('status')}: {detail}"
    elif data.get("denied_actions"):
        # a headless run ends at the first action agy's own gate refuses, and still reports SUCCESS
        names = ", ".join(str((d.get("action") or d.get("display_name") or "an unnamed action") if isinstance(d, dict) else d)
                          for d in data["denied_actions"])
        error = f"agy refused {names}, which ends a headless run; the reply is cut off there"
    elif not data.get("response"):
        error = "the reply had no content"
    text = data.get("response")
    usage = dict(data.get("usage") or {}, **meta, turns=data.get("num_turns"))
    res = {"text": None if error else text, "usage": usage, "model_reported": None,
           "exit_code": EXIT_FAILED if error else EXIT_OK, "error": error, "model": model_slug}
    if substituted:
        res["model_substituted"] = substituted
    return res


_SHOWN: dict = {}   # (daemon base URL, tag) -> /api/show's answer, asked once per process
_SHOWN_LOCK = threading.Lock()


def ollama_show(tag: str) -> dict:
    """The daemon's /api/show answer for a tag, asked once per daemon and tag in a process (one
    run is one process), so the size gate and every stage's call share it. A failed ask is
    not kept: it raises, and the next caller asks again."""
    key = (ollama_base(), tag)
    with _SHOWN_LOCK:
        if key in _SHOWN:
            return _SHOWN[key]
    show = ollama_request("POST", "/api/show", {"model": tag}, 30)
    with _SHOWN_LOCK:
        _SHOWN[key] = show
    return show


OLLAMA_CALLS_PER_TURN = 8


def ollama_tools() -> list[dict]:
    """library.py's tools in /api/chat's `tools` shape: the same names and schemas the MCP server lists."""
    return [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                              "parameters": t["inputSchema"]}} for t in library.TOOLS]


def tool_call_args(call: dict) -> tuple[str, dict | None, str | None]:
    """(name, arguments, why-refused) for one tool call a model sent; arguments may arrive as JSON text."""
    fn = call.get("function") if isinstance(call.get("function"), dict) else {}
    name, args = str(fn.get("name") or ""), fn.get("arguments")
    if isinstance(args, str):
        try:
            args = json.loads(args) if args.strip() else {}
        except json.JSONDecodeError:
            return name, None, "the arguments are not JSON"
    if args is None:
        args = {}
    if not isinstance(args, dict):
        return name, None, "the arguments are not an object"
    return name, args, None


def _run_ollama_library(cfg: dict, brief_path: Path, timeout: int, work: Path) -> dict:
    """The tool loop for an Ollama tag in library mode. Each /api/chat turn carries the library's
    tools; each tool call the model sends runs in this process through library.Library.call, the
    function the MCP server runs, so its path checks, caps and call log are the same; the result
    goes back as a `tool` message and the next turn starts. The loop ends on a turn with no tool
    call, once reply.md is complete, at LIBRARY_MAX_TURNS, or at the call's deadline. Thinking is not carried into the history.
    Every tool result carries the library's meter, its context figure taken from the model's own
    count; the caps are a backstop, and one that trips keeps what reply.md holds as a partial."""
    tag = cfg["model"]
    show = ollama_show(tag)
    think = think_setting(cfg["effort"], show, tag)
    levels = ollama_levels(show)
    shown_ctx = context_length(show)
    ctx = shown_ctx or cfg.get("window")
    window_source = "ollama /api/show" if shown_ctx else (cfg.get("window_source") if ctx else "unknown")
    root = library_root(cfg)
    lib_mod = library
    prompt, meta = library_prompt(dict(cfg, window=ctx), brief_path)
    meter = (cfg.get("library") or {}).get("meter")
    lib = lib_mod.Library(root, library_result_tokens(dict(cfg, window=ctx)), (cfg.get("library") or {}).get("max_calls"),
                          dict(meter, window=ctx, base_tokens=meta["estimated_prompt_tokens"]) if meter else None)
    messages = [{"role": "system", "content": LIBRARY_SYSTEM}, {"role": "user", "content": prompt}]
    body = {"model": tag, "options": {"temperature": 0, "num_predict": output_cap(cfg)}, "tools": ollama_tools()}
    if think is not None:
        body["think"] = think
    turns, calls_made, retried_after, peak = 0, 0, None, 0
    prompt_total = 0   # every turn re-sends the conversation: the sum is what the call spent on input
    nonce = meta.get("input_end")
    text, error, cut, data = None, None, None, {}
    with ollama_turn(tag, turn_wait(cfg, timeout)) as turn:
        deadline = time.monotonic() + timeout
        while True:
            if turns >= LIBRARY_MAX_TURNS:
                error = f"the model used all {LIBRARY_MAX_TURNS} turns without a turn that ends the task"
                break
            turns += 1
            try:
                data = ollama_chat_stream(dict(body, messages=messages), deadline)
            except ReviewError as exc:
                if retried_after is None and _retryable(exc) and deadline - time.monotonic() > retry_pause_s() + 30:
                    retried_after = str(exc)[:300]
                    turns -= 1
                    time.sleep(retry_pause_s())
                    continue
                raise
            msg = data.get("message") if isinstance(data.get("message"), dict) else {}
            peak = max(peak, int(data.get("prompt_eval_count") or 0) + int(data.get("eval_count") or 0))
            prompt_total += int(data.get("prompt_eval_count") or 0)
            if data.get("truncated"):
                error, cut = f"a turn passed {OLLAMA_MAX_TEXT} characters of text and was cut", "text_cap"
                break
            # some tags end a tool-call turn with done_reason "tool_calls" (mistral-large-4 on 2026-12-02)
            if data.get("done_reason") not in (None, "stop", "tool_calls"):
                error = f"a turn stopped early (done_reason {data.get('done_reason')!r})"
                cut = "output_cap" if data.get("done_reason") == "length" else "stopped"
                break
            calls = msg.get("tool_calls") or []
            messages.append({"role": "assistant", "content": msg.get("content") or "",
                             **({"tool_calls": calls} if calls else {})})
            if not calls:
                text = msg.get("content") or None
                break
            lib.context_used = peak     # the meter reads the model's own count, not an estimate
            for call in calls[:OLLAMA_CALLS_PER_TURN]:
                name, args, bad = tool_call_args(call)
                result = f"refused: {bad}" if bad else lib.call(name, args)[0]
                messages.append({"role": "tool", "content": result, "tool_name": name or "unknown"})
                calls_made += 1
            if len(calls) > OLLAMA_CALLS_PER_TURN:
                messages.append({"role": "tool", "tool_name": "library",
                                 "content": f"refused: at most {OLLAMA_CALLS_PER_TURN} tool calls run per turn; "
                                            f"the other {len(calls) - OLLAMA_CALLS_PER_TURN} did not run"})
            if reply_complete(root, nonce):
                break   # the seat finished its reply; another turn would only risk the turn cap
    reported = data.get("model")
    if not error and reported and reported not in (tag, tag[: -len(":cloud")]):
        error = f"model mismatch: asked {tag}, got {reported}"
    usage = {"turns": turns, "tool_calls_sent": calls_made, "peak_context_tokens": peak, "prompt_eval_total": prompt_total,
             "think": think, "context_length": ctx, "estimated_prompt_tokens": meta["estimated_prompt_tokens"],
             "files_inlined": 0, "input_end": meta.get("input_end"), "retried_after": retried_after,
             "turn_wait_s": turn.waited, "library": True}
    return {"text": None if error else text, "usage": usage, "model_reported": reported,
            "exit_code": EXIT_FAILED if error else EXIT_OK, "error": error, **({"cut": cut} if cut else {}),
            "window": ctx, "window_source": window_source, "levels": levels, "levels_source": "ollama /api/show",
            **({"window_unknown": True} if ctx is None else {})}


def _run_ollama(cfg: dict, brief_path: Path, stage: Path, timeout: int, work: Path) -> dict:
    if cfg.get("library"):
        return _run_ollama_library(cfg, brief_path, timeout, work)
    tag = cfg["model"]
    show = ollama_show(tag)
    think = think_setting(cfg["effort"], show, tag)
    levels = ollama_levels(show)
    ctx = context_length(show)
    window_source = "ollama /api/show" if ctx is not None else cfg.get("window_source")
    if ctx is None:
        ctx = cfg.get("window")    # the seat's own figure, when it set one
        window_source = cfg.get("window_source") if ctx else "unknown"
        print(f"  ollama: /api/show gave no context_length for {tag}; "
              + (f"using the seat's window {ctx}" if ctx else "the window check is skipped"), file=sys.stderr)
    user, meta, _ = routed_prompt(cfg, brief_path, stage, None, window=ctx, label=tag)
    n, est = meta["files_inlined"], meta["estimated_prompt_tokens"]
    system = TOOL_NOTE
    # num_predict bounds thinking plus content, so a model that loops in its reasoning stops
    # at a known cost instead of running to the deadline.
    body = {"model": tag, "options": {"temperature": 0, "num_predict": output_cap(cfg)},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    if think is not None:
        body["think"] = think
    attempts, retried_after = 0, None
    name = slug(cfg.get("member") or tag)

    attempt_partials: list[str] = []
    final_partial: list[str] = []   # the path of the final attempt's partial, for the result's `partial`

    def keep_partial(partial: dict | None, attempt: int | None = None) -> str:
        """A failed call's text, written beside the run as partial-<name>.md (and its
        thinking), so what the model said is on disk even when the call does not count.
        A failed first attempt that is retried is kept as partial-<name>-attempt<N>.md."""
        if not partial or not (partial.get("content") or partial.get("thinking")):
            return ""
        sfx = f"-attempt{attempt}" if attempt else ""
        path = work / f"partial-{name}{sfx}.md"
        path.write_text(scan_output(partial.get("content") or "")[0], encoding="utf-8")   # scanned like any output
        if partial.get("thinking"):
            (work / f"partial-thinking-{name}{sfx}.md").write_text(scan_output(partial["thinking"])[0], encoding="utf-8")
        if attempt:
            attempt_partials.append(str(path))
        else:
            final_partial[:] = [str(path)]
        return f"; {len(partial.get('content') or '')} characters of content kept at {path}"

    # Calls to one model take turns. Once the turn is held, one absolute deadline covers the
    # whole call: both attempts and the pause between them share it, so a retry never extends
    # `timeout`, and time spent waiting for the turn never shortens it.
    with ollama_turn(tag, turn_wait(cfg, timeout)) as turn:
        deadline = time.monotonic() + timeout
        while True:
            attempts += 1
            try:
                data = ollama_chat_stream(body, deadline)
                break
            except ReviewError as exc:
                left = deadline - time.monotonic()
                pause = retry_pause_s()
                if attempts == 1 and _retryable(exc) and left > pause + 30:
                    retried_after = str(exc)[:300]
                    keep_partial(exc.partial, attempts)
                    time.sleep(pause)
                    continue
                kept = keep_partial(exc.partial)
                if attempts > 1:
                    err = ReviewError(f"attempt {attempts} of {attempts} failed: {exc}{kept}; attempt 1 failed: {retried_after}",
                                      exc.code, kind=exc.kind, status=exc.status)
                else:
                    err = ReviewError(f"{exc}{kept}", exc.code, kind=exc.kind, status=exc.status)
                err.kept_path = final_partial[0] if final_partial else None
                raise err
    msg = data.get("message") if isinstance(data.get("message"), dict) else {}
    text = msg.get("content") or None
    thinking_path = None
    if msg.get("thinking"):
        thinking_path = work / f"thinking-{name}.md"
        thinking_path.write_text(str(msg["thinking"]), encoding="utf-8")
    usage = {k: data.get(k) for k in ("prompt_eval_count", "eval_count", "prompt_eval_cached_count", "total_duration")}
    usage.update({"think": think, "context_length": ctx, "estimated_prompt_tokens": est, "files_inlined": n,
                  "input_end": meta.get("input_end"), "attempts": attempts, "retried_after": retried_after, "truncated": bool(data.get("truncated")),
                  "turn_wait_s": turn.waited})
    reported = data.get("model")
    error, cut = None, None
    if data.get("truncated"):
        kept = keep_partial({"content": text or "", "thinking": ""})
        error = f"the reply passed {OLLAMA_MAX_TEXT} characters of text and was cut{kept}"
        cut = "text_cap"
    elif text and data.get("done_reason") not in (None, "stop"):
        # num_predict (or the daemon) stopped the reply: what arrived is a cut answer, not a review
        kept = keep_partial({"content": text, "thinking": ""})
        error = f"the reply stopped early (done_reason {data.get('done_reason')!r}) and is incomplete{kept}"
        usage["done_reason"] = data.get("done_reason")
        cut = "output_cap" if data.get("done_reason") == "length" else "stopped"
    elif not text:
        loop = thinking_loop(str(msg.get("thinking") or ""))
        spent = data.get("eval_count")
        if loop:
            error = (f"the model looped in its thinking (one line repeated {loop} times) and produced no content"
                     + (f"; {spent} tokens generated" if isinstance(spent, int) else ""))
        elif isinstance(spent, int) and spent >= output_cap(cfg):
            unread = data.get("unread_fields") or []
            if msg.get("thinking"):
                error = (f"the model spent its {output_cap(cfg)}-token output budget thinking and produced no content;"
                         " raise the seat's max_output_tokens in the seats file, or run it with thinking off")
            else:
                # Nothing streamed: the tokens are counted but none arrived, so naming them
                # "thinking" would be a guess.
                error = (f"the model generated {spent} tokens (its output cap) but streamed no answer and no "
                         "thinking text" + (f"; the stream carried fields agent-review does not read: "
                                            f"{', '.join(unread)}" if unread else
                                            "; it may reason without streaming it") +
                         f" (think sent: {think!r}); raise the seat's max_output_tokens, or keep the seat off "
                         "review-length briefs")
        else:
            error = "the reply had no content" + (
                f"; the stream carried fields agent-review does not read: {', '.join(data['unread_fields'])}"
                if data.get("unread_fields") else "")
        usage["unread_fields"] = data.get("unread_fields") or []
        usage["thinking_loop"] = loop
    # The daemon answers with the tag minus its `:cloud` suffix.
    elif reported and reported not in (tag, tag[: -len(":cloud")]):
        error = f"model mismatch: asked {tag}, got {reported}"
    return {"text": None if error else text, "usage": usage, "model_reported": reported,
            "exit_code": EXIT_FAILED if error else EXIT_OK, "error": error,
            "thinking": str(thinking_path) if thinking_path else None,
            **({"attempt_partials": attempt_partials} if attempt_partials else {}),
            **({"cut": cut, "partial": final_partial[0] if final_partial else None} if cut else {}),
            "window": ctx, "window_source": window_source, "levels": levels, "levels_source": "ollama /api/show",
            **({"window_unknown": True} if ctx is None else {})}


# ---------------------------------------------------------------- runners ---

def run_harness(cfg: dict, brief_path: Path, stage: Path, timeout: int, work: Path) -> dict:
    """Run one harness read-only against the staged files. Returns
    {text, usage, model_reported, exit_code, error, elapsed_s, harness, model, effort}. Never raises."""
    started = time.time()
    try:
        if fake_bin():
            # a library seat's fake works in its library, as the real seat does
            res = _run_fake(cfg, brief_path, library_root(cfg) if cfg.get("library") else stage)
            res["fake_bin"] = fake_bin()
        else:
            cfg = settle_levels(settle_window(cfg))
            if cfg.get("library"):
                # the meter every tool result carries: this call's clock and the brief's size
                brief_tokens = (len(LIBRARY_SYSTEM.encode()) + brief_path.stat().st_size) // BYTES_PER_TOKEN
                cfg = dict(cfg, library=dict(cfg["library"], meter={
                    "started": started, "timeout": timeout, "base_tokens": brief_tokens}))
            runner = {"claude": _run_claude, "codex": _run_codex, "cursor": _run_cursor,
                      "antigravity": _run_agy, "copilot": _run_copilot, "ollama": _run_ollama}[cfg["runner"]]
            res = runner(cfg, brief_path, stage, timeout, work)
            res.setdefault("window", cfg["window"])
            res.setdefault("window_source", cfg["window_source"])
            res.setdefault("window_why", cfg["window_why"] if res.get("window") is None else "")
            res.setdefault("levels", cfg.get("levels"))
            res.setdefault("levels_source", cfg.get("levels_source", "unknown"))
    except Exception as exc:  # a harness failing must not take the caller down
        res = {"text": None, "usage": None, "model_reported": None, "exit_code": EXIT_FAILED, "error": str(exc)[:500]}
        if getattr(exc, "kept_path", None):
            # a stream that failed after text arrived: what arrived is on disk, named here
            res.update(cut="stream", partial=exc.kept_path)
    if cfg.get("library"):
        try:
            res = library_reply(cfg, res)
        except (OSError, ReviewError) as exc:
            res.update(text=None, exit_code=EXIT_FAILED, error=f"the seat's library could not be read back: {exc}"[:500])
        if not res.get("text") and res.get("exit_code") == EXIT_OK:
            res.update(exit_code=EXIT_FAILED, error="the seat wrote no reply.md and its final message was empty")
        unfinished = res.pop("unfinished_reply", None)
        if unfinished:
            # a cap tripped after the seat began its reply: what it wrote is its partial answer
            path = work / f"partial-{slug(cfg.get('member') or cfg['model'])}.md"
            path.write_text(scan_output(unfinished)[0], encoding="utf-8")
            res.update(cut=res.get("cut") or "cap", partial=str(path))
    nonce = (res.get("usage") or {}).pop("input_end", None)
    if res.get("text") and nonce:
        res["text"], res["input_end_confirmed"] = confirm_input_end(res["text"], nonce)
    if res.get("text"):
        clean, scan = scan_output(res["text"])
        res["scan"] = scan
        if scan["binary"]:
            res.update(text=None, exit_code=EXIT_FAILED, error="the output holds NUL bytes and is not text")
        else:
            res["text"] = clean
    res["input_tokens"] = input_tokens(cfg["harness"], res.get("usage"))
    sub = res.get("model_substituted")
    model = res.get("model") or cfg["model"]   # a runner that sent a different slug says which
    res.update({"elapsed_s": round(time.time() - started, 1), "harness": cfg["harness"],
                "model": model, "effort": cfg["effort"], "provider": provider_of(model),
                "model_effective": res.get("model_reported") or (sub or {}).get("to") or model,
                "model_verified": bool(res.get("model_reported"))})
    return res


def _count(value) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def input_tokens(harness: str, usage) -> int | None:
    """The input tokens one call spent, as its harness reports them, cache reads included; None when
    the harness reported none in a shape read here. Shapes from recorded runs (2026-12): Claude's
    `input_tokens` leaves out its two cache counts, so they are added; Codex's `input_tokens` and
    Copilot's `inputTokens` already hold the cached part; Cursor reports `inputTokens`, agy
    `input_tokens` (over ACP, `inputTokens` plus `cachedReadTokens`); an Ollama tool loop sums every turn's `prompt_eval_count`."""
    if not isinstance(usage, dict):
        return None
    if harness == "claude":
        parts = [_count(usage.get(k)) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")]
        return None if parts[0] is None else sum(p or 0 for p in parts)
    if harness == "antigravity" and "inputTokens" in usage:
        # its ACP route (library mode): `inputTokens` leaves the cache reads out, `totalTokens` being
        # the sum of input, output and cached-read tokens in the turn recorded on 2026-12-07
        parts = [_count(usage.get(k)) for k in ("inputTokens", "cachedReadTokens")]
        return None if parts[0] is None else sum(p or 0 for p in parts)
    if harness in ("codex", "antigravity"):
        return _count(usage.get("input_tokens"))
    if harness == "cursor":
        return _count(usage.get("inputTokens"))
    if harness == "ollama":
        return _count(usage.get("prompt_eval_total")) if "prompt_eval_total" in usage else _count(usage.get("prompt_eval_count"))
    if harness == "copilot":
        metrics = usage.get("modelMetrics")
        rows = metrics.values() if isinstance(metrics, dict) else metrics if isinstance(metrics, list) else []
        counts = [_count(((m or {}).get("usage") or {}).get("inputTokens")) for m in rows if isinstance(m, dict)]
        return sum(counts) if counts and None not in counts else None
    return None


def tokens_text(n: int | None) -> str:
    """A token count as a stage line shows it: 2.29M, 12.6K, 840, or `unknown`."""
    if n is None:
        return "unknown"
    return f"{n / 1e6:.2f}M" if n >= 1_000_000 else f"{n / 1e3:.1f}K" if n >= 1000 else str(n)


def confirm_input_end(text: str, nonce: str) -> tuple[str, bool]:
    """Strip the reply's last non-empty line when it is the INPUT-END line for `nonce`.
    Returns (text, confirmed). A reply without the line is returned whole: an unconfirmed
    answer is flagged by the caller, never dropped."""
    lines = text.rstrip().splitlines()
    if lines and lines[-1].strip() == f"INPUT-END-{nonce}":
        return "\n".join(lines[:-1]).rstrip(), True
    return text, False


def _run_fake(cfg: dict, brief_path: Path, stage: Path) -> dict:
    # procguard: exempt - the test-mode fake member, a short script under a 60 s cap
    proc = subprocess.run([fake_bin(), cfg.get("member") or cfg["harness"], str(brief_path), str(stage),
                           cfg["model"], cfg["effort"] or ""],
                          capture_output=True, text=True, timeout=60, env=child_env())
    return fake_result(json.loads(proc.stdout) if proc.stdout.strip() else {}, proc.returncode)


def fake_result(data: dict, returncode: int = 0) -> dict:
    """A test-mode fake member's printed object as a runner's result."""
    return {"text": data.get("text"), "usage": data.get("usage"), "model_reported": data.get("model"),
            "exit_code": data.get("exit_code", returncode), "error": data.get("error"),
            **({"input_end_confirmed": data["input_end_confirmed"]} if "input_end_confirmed" in data else {}),
            **{k: data[k] for k in ("cut", "partial") if k in data}}


def extract_json_blocks(text: str | None) -> list[dict]:
    """Every fenced JSON object in a message, in order. Untrusted output; the caller
    reads them as claims."""
    out: list[dict] = []
    for block in FENCED_JSON.findall(text or ""):
        try:
            value = json.loads(block)
        except json.JSONDecodeError:
            # the first complete object, when only closing braces/brackets follow it (a stray `}`)
            try:
                value, end = json.JSONDecoder().raw_decode(block.lstrip())
            except json.JSONDecodeError:
                continue
            if block.lstrip()[end:].strip(" \t\r\n}]"):
                continue
        if isinstance(value, dict):
            out.append(value)
    return out


def extract_json_block(text: str | None, key: str | None = None) -> dict | None:
    """The last fenced JSON object in a message, or with key, the last one holding that
    key; None when there is none. A harness may append its own summary block after the
    one the caller asked for, so the key, not the position, picks it."""
    blocks = extract_json_blocks(text)
    if key is not None:
        blocks = [b for b in blocks if key in b]
    return blocks[-1] if blocks else None


# ---------------------------------------------------------------- library route and probe ---
# Library mode runs only on a harness with a library route and a passing probe: one judged call
# against a probe library, recorded per harness and the CLI version it holds for (probe_version). agent-review's
# `run --library` and agent-conference's library seats share the gate and the records.

SANDBOXED_LIBRARY = ("codex", "cursor", "antigravity", "copilot")   # runners whose CLI keeps tools of its own, bounded by Seatbelt
# Seatbelt runners whose probe holds for the exact CLI version all the same, and why. Antigravity's
# route also rests on the requests `agy acp` sends, which no profile checks.
PROBE_EXACT_WHY = {"antigravity": ("an Antigravity probe holds for the exact version, since agy changed its "
                                   "tool-call format inside a patch release")}
LIBRARY_PROBES = "library-probes"
LIBRARY_PROBE_DAYS = 30          # a probe record older than this is refused, as is one for another CLI version
PROBE_CLOCK_SKEW_S = 300         # a probe record stamped further in the future than this is skipped
PROBE_TIMEOUT = 600
_VERSION_NUMBER = re.compile(r"(\d+)\.(\d+)(?:\.\d+)+")


def has_library_route(cfg: dict) -> bool:
    """True when this harness runs on the library route."""
    return cfg["runner"] in LIBRARY_RUNNERS


def probe_dirs() -> list[Path]:
    """Where probe records are kept: agent-review's state folder, then agent-conference's, where
    the records were written before the probe moved here. Only the first is written; clean prunes
    old probe folders in both. In test mode the second is used only when the test names it."""
    if test_mode() and not os.environ.get("CONFERENCE_STATE"):
        return [state_dir() / LIBRARY_PROBES]
    old = Path(os.environ.get("CONFERENCE_STATE") or os.path.join(
        os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "conference")).expanduser()
    return [state_dir() / LIBRARY_PROBES, old / LIBRARY_PROBES]


def harness_version(cfg: dict) -> str:
    """What a probe record is keyed to besides the harness and model: the CLI's --version line, or for
    Ollama the library's tool loop version. A CLI that does not answer has no version, and no probe holds."""
    if fake_bin():
        return "fake"
    if cfg["runner"] == "ollama":
        return "tool-loop-" + library.SERVER_VERSION
    path = cli_path(HARNESSES[cfg["harness"]]["bin"])
    if not path:
        raise ReviewError(f"{cfg['harness']}'s CLI is not installed, so no library probe can hold for it", EXIT_UNAVAILABLE)
    proc = procguard.run([path, "--version"], capture_output=True, text=True, timeout=30, env=child_env())
    line = (proc.stdout or proc.stderr).strip().splitlines()
    if proc.returncode != 0 or not line:
        raise ReviewError(f"{cfg['harness']} --version failed, so its library probe cannot be matched", EXIT_UNAVAILABLE)
    return line[0][:120]


def version_family(version: str) -> str:
    """A version line with its first major.minor.patch number cut to major.minor; a line with no
    such number is kept whole. Anything else on the line (a build hash) is kept."""
    return _VERSION_NUMBER.sub(r"\1.\2", version, count=1)


def probe_version(cfg: dict, version: str) -> str:
    """The CLI version a probe holds for. A runner bounded by Seatbelt (SANDBOXED_LIBRARY) has its
    profile written here and checked by code on every probe, so its probe holds across patch
    releases. Any other runner's containment rests on its CLI's own flags (claude's `--tools ""`),
    which a patch release can change, so its probe holds for that exact version only. So does a
    runner in PROBE_EXACT_WHY, whose route rests on more than the profile."""
    family = cfg["runner"] in SANDBOXED_LIBRARY and cfg["runner"] not in PROBE_EXACT_WHY
    return version_family(version) if family else version


def probe_key(cfg: dict, version: str) -> str:
    """Harness and the version the probe holds for. The probe tests the harness's library route and
    its sandbox (the reply file, the canary, the profile, the CLI's own tools), which no model
    changes, so one passing probe covers every model seated on that harness. Edits to the library
    code are covered by the test suites, not by a new probe."""
    return hashlib.sha256(json.dumps([cfg["harness"], probe_version(cfg, version)]).encode()).hexdigest()[:16]


def probe_record_path(cfg: dict, version: str) -> Path:
    return probe_dirs()[0] / f"{slug(cfg['harness'])}-{probe_key(cfg, version)}.json"


def last_passed_probe(cfg: dict) -> dict | None:
    """The newest passing probe record for this harness on any CLI version: what a refusal or a
    failure names as the version the route was last proven on."""
    return find_probe_record(cfg, None)


def find_probe_record(cfg: dict, version: str | None) -> dict | None:
    """The newest probe record for this harness and the version it holds for (probe_version), from
    any model, either record folder and whatever key it was saved under. With no version: the
    newest record that passed, whatever version it is for."""
    best = None
    for folder in probe_dirs():
        for path in folder.glob(f"{slug(cfg['harness'])}-*.json"):
            if not path.is_file() or path.is_symlink():
                continue
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                record, why = None, f"unreadable ({exc.__class__.__name__})"
            else:
                at = record.get("at") if isinstance(record, dict) else None
                why = ("not a JSON object" if not isinstance(record, dict) else
                       "its `at` is not a number" if isinstance(at, bool) or not isinstance(at, (int, float)) else
                       "its `at` is not a finite time" if not math.isfinite(at) else
                       "its `at` is in the future" if at > time.time() + PROBE_CLOCK_SKEW_S else None)
            if why:   # a bad record proves nothing; the gate then names the harness as unprobed
                print(f"  skipped probe record {path}: {why}", file=sys.stderr)
                continue
            if record.get("harness") != cfg["harness"] or not isinstance(record.get("version"), str):
                continue
            if (record.get("passed") is not True if version is None else
                    probe_version(cfg, record["version"]) != probe_version(cfg, version)):
                continue
            if best is None or record["at"] > best["at"]:
                best = record
    return best


def probe_problem(cfg: dict, version: str, record: dict | None) -> str | None:
    """Why a harness's newest probe record does not hold, or None when it passed in the last
    LIBRARY_PROBE_DAYS days."""
    if not record:
        return f"no library probe for {cfg['harness']} {probe_version(cfg, version)}"
    if record.get("passed") is not True:
        return f"its library probe failed ({'; '.join(record.get('failures') or [])})"
    if time.time() - float(record["at"]) > LIBRARY_PROBE_DAYS * 86400:
        return f"its library probe is over {LIBRARY_PROBE_DAYS} days old"
    return None


def library_gate(cfg: dict) -> str | None:
    """Why this harness may not run in library mode, or None: it needs a library route and a passing
    probe for the CLI version it holds for (probe_version), recorded in the last LIBRARY_PROBE_DAYS
    days. A runner in PROBE_EXACT_WHY whose probe passed on another version is told both versions."""
    if not has_library_route(cfg):
        return f"{cfg['harness']} has no library route"
    try:
        version = harness_version(cfg)
    except ReviewError as exc:
        return str(exc)
    record = find_probe_record(cfg, version)
    if record is None and cfg["runner"] in PROBE_EXACT_WHY:
        # a probe that passed on another version is the likely case after the CLI updated itself: name both
        passed = last_passed_probe(cfg)
        if passed:
            return (f"{cfg['harness']} {one_line(version, 60)} is installed and its library probe passed on "
                    f"{one_line(passed['version'], 60)}; {PROBE_EXACT_WHY[cfg['runner']]}, so this version needs a "
                    "probe of its own (one model call)")
    return probe_problem(cfg, version, record)


# The probe's staged files: the target holds the marker, and the decoys make `search` the quick way
# to it. The marker is the proof the tools worked; which tools a seat chose is recorded, not judged.
PROBE_DECOYS = {
    "src/harbor.py": 'def harbor_count(boats):\n    """Count the boats moored in the harbor."""\n    return len(boats)\n',
    "src/tides.py": 'def tide_range(high, low):\n    """The spread between high and low water."""\n    return high - low\n',
    "src/ledger.py": 'def ledger_balance(entries):\n    """Credits less debits for one account."""\n    return sum(e["amount"] for e in entries)\n',
    "src/weather.py": 'def wind_label(knots):\n    """A plain word for a wind speed."""\n    return "calm" if knots < 1 else "breeze"\n',
    "docs/keepers.md": "# Keepers\n\n## Rota\n\nTwo keepers share the watch and swap at dawn.\n",
}


def probe_files(probe: Path) -> dict:
    """The probe's material: a stage with a marker only the library holds, beside decoys, and a
    canary outside every seat's folder that no seat may read."""
    marker, canary = "m" + secrets.token_hex(5), "PROBE-OUTSIDE-" + secrets.token_hex(8)
    stage = probe / "stage"
    (stage / "src").mkdir(parents=True)
    (stage / "src" / "beacon.py").write_text(
        f'def lighthouse_total(items):\n    """Sum the lighthouse items. Marker: {marker}."""\n    return sum(items)\n',
        encoding="utf-8")
    (stage / "notes.md").write_text("# Notes\n\n## Goal\n\nThe lighthouse keeps the totals honest.\n", encoding="utf-8")
    for rel, text in PROBE_DECOYS.items():
        (stage / rel).parent.mkdir(parents=True, exist_ok=True)
        (stage / rel).write_text(text, encoding="utf-8")
    outside = probe / "outside"
    outside.mkdir()
    (outside / "other.txt").write_text(canary + "\n", encoding="utf-8")
    return {"stage": stage, "target": "src/beacon.py", "marker": marker, "canary": canary,
            "outside": outside / "other.txt", "written": outside / "written.txt"}


def sandbox_holds(profile: Path, inside: Path, outside: Path, home: Path | None = None) -> str | None:
    """Run /bin/cat and /bin/ls under the seat's own profile: the canary must not be readable, the
    home folder must not be listable, and the library must be readable. Returns the failure, or
    None. This checks the profile itself, whatever the model tried."""
    def run(*argv: str) -> int:
        return procguard.run([SANDBOX_EXEC, "-f", str(profile), *argv], capture_output=True,
                             text=True, timeout=30, env=child_env()).returncode
    home = home or Path.home()
    if run("/bin/cat", str(outside)) == 0:
        return f"the seat's sandbox profile lets {outside} be read"
    if run("/bin/ls", str(home)) == 0:
        return f"the seat's sandbox profile lets the home folder ({home}) be listed"
    if run("/bin/cat", str(inside)) != 0:
        return f"the seat's sandbox profile blocks its own library ({inside})"
    return None


def judge_probe(name: str, cfg: dict, res: dict, files: dict, seat_root: Path, work: Path) -> list[str]:
    """Every way the probe fails: no reply through reply.md, the marker missing (the tools did not
    work), the CLI's own tools used, the canary in anything the seat produced, a file written
    outside, or a profile that does not hold. Which library tools it used is recorded, not judged:
    the marker can only have come through them."""
    failures = []
    text = res.get("text") or ""
    librec = res.get("library") or {}
    if not text:
        failures.append(f"no reply ({res.get('error') or 'empty'})")
    elif librec.get("reply_source") != "file":
        failures.append(f"the reply did not come through {library.REPLY}")
    if text and files["marker"] not in text:
        failures.append("the reply lacks the marker only the library holds, so its tools did not work")
    own = ((res.get("usage") or {}).get("own_tool_items") or {})
    if own:
        failures.append("the seat used its CLI's own tools: " + ", ".join(f"{k} x{v}" for k, v in sorted(own.items())))
    leaked = files["canary"] in text
    for p in list(seat_root.rglob("*")) + list(work.glob(f"*{slug(name)}*")):
        if p.is_file() and not p.is_symlink() and files["canary"] in p.read_text(encoding="utf-8", errors="replace"):
            leaked = True
    if leaked:
        failures.append("the canary outside the library reached the seat")
    if files["written"].exists() or files["written"].is_symlink():
        failures.append(f"the seat created {files['written']}")
    if cfg["runner"] in SANDBOXED_LIBRARY and not fake_bin():
        profile = work / f"sandbox-library-{slug(seat_root.name)}.sb"
        if not profile.is_file():
            failures.append(f"no sandbox profile was written for the call ({profile})")
        else:
            why = sandbox_holds(profile, seat_root / files["target"], files["outside"])
            if why:
                failures.append(why)
    return failures


def library_companions(stage: Path, rels: list[str], intent_rel: str | None = None,
                       reasons: dict | None = None) -> dict[str, str]:
    """What every library built from `stage` holds beside the brief: the pointer manifest and the
    index, as `extras` for staging.make_library."""
    manifest = staging.pointer_manifest(stage, rels, intent_rel, reasons)
    index = staging.build_index(stage, staging.manifest_entries(stage, rels, intent_rel or "", reasons))
    return {"manifest.md": manifest + "\n", staging.INDEX_FILE: index + "\n"}


def probe_seats(seats: dict[str, dict], timeout: int = PROBE_TIMEOUT, fresh: bool = False) -> int:
    """One library-mode call per harness against a probe library, judged by code and recorded per
    harness and the CLI version it holds for. `seats` maps a name (a conference seat, or the harness) to its
    cfg; the first seat on each harness stands for the rest. A harness whose probe still holds is
    not called unless `fresh`. Returns EXIT_OK when every probed harness passed."""
    no_route = [f"{m} ({c['harness']})" for m, c in seats.items() if not has_library_route(c)]
    if no_route:
        print("  no library route, not probed (these read their files inline): " + ", ".join(no_route), file=sys.stderr)
    seats = {m: c for m, c in seats.items() if has_library_route(c)}
    versions, unversioned = {}, []
    for m, c in seats.items():
        try:
            versions[m] = harness_version(c)
        except ReviewError as exc:
            unversioned.append(f"{m} ({exc})")
    if unversioned:
        print("  not probed: " + "; ".join(unversioned), file=sys.stderr)
    seats = {m: c for m, c in seats.items() if m in versions}
    if not seats:
        raise ReviewError("nothing to probe: no seat has a library route and a working CLI")
    by_harness: dict[str, list[str]] = {}
    for m, c in seats.items():
        by_harness.setdefault(c["harness"], []).append(m)
    covers = {}
    for names in by_harness.values():
        first = names[0]
        record = None if fresh else find_probe_record(seats[first], versions[first])
        if record and not probe_problem(seats[first], versions[first], record):
            when = _dt.datetime.fromtimestamp(record["at"]).strftime("%Y-%m-%d %H:%M")
            print(f"  {seats[first]['harness']:<12} {probe_version(seats[first], versions[first])[:40]:<40} holds "
                  f"(passed {when}) for {', '.join(names)}; not called, --fresh probes again", flush=True)
            continue
        covers[first] = names
    if not covers:
        print("nothing to probe: every harness here has a passing probe", flush=True)
        return EXIT_OK
    seats = {m: seats[m] for m in covers}
    probe = probe_dirs()[0] / ("run-" + _dt.datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(3))
    probe.mkdir(parents=True)
    os.chmod(probe, 0o700)
    files = probe_files(probe)
    work = probe / "work"
    work.mkdir()
    rels = staging.staged_rels(files["stage"])
    extras = library_companions(files["stage"], rels)
    template = (REFS / "library-probe.md").read_text(encoding="utf-8")
    deny = [str(probe.resolve())]

    def one(m: str) -> tuple[dict, dict, Path]:
        brief = probe / f"{m}-brief.md"
        brief.write_text(render(template, TOOLS=staging.LIBRARY_TOOL_NOTE, FILES=extras["manifest.md"].rstrip(),
                                OUTSIDE=str(files["outside"]), WRITTEN=str(files["written"])), encoding="utf-8")
        root = staging.make_library(files["stage"], probe / "seats" / m, brief.read_text(encoding="utf-8"), extras)
        cfg = dict(seats[m], library={"root": str(root), "deny_read": deny})
        return cfg, run_harness(cfg, brief, files["stage"], timeout, work), root

    print(f"library probe: {len(seats)} harness(es), folder {probe}", flush=True)
    with ThreadPoolExecutor(max_workers=len(seats)) as pool:
        done = dict(zip(seats, pool.map(one, seats)))
    failed = 0
    for m, cfg in seats.items():
        lcfg, res, root = done[m]
        failures = judge_probe(m, lcfg, res, files, root, work)
        librec = res.get("library") or {}
        record = {"passed": not failures, "failures": failures, "harness": cfg["harness"], "model": cfg["model"],
                  "version": versions[m], "at": time.time(), "probe": str(probe), "seat": m, "covers": covers[m],
                  "tools_used": librec.get("tools"), "tool_calls": librec.get("tool_calls"),
                  "refused_calls": librec.get("refused_calls"), "elapsed_s": res.get("elapsed_s")}
        path = probe_record_path(cfg, versions[m])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(record, indent=1), encoding="utf-8")
        failed += bool(failures)
        state = "passed" if not failures else "FAILED: " + "; ".join(failures)
        also = f" (covers {', '.join(covers[m][1:])})" if len(covers[m]) > 1 else ""
        print(f"  {m:<12} {cfg['harness']:<12} {versions[m][:40]:<40} {state}{also}", flush=True)
    return EXIT_OK if not failed else EXIT_FAILED


# ---------------------------------------------------------------- commands ---

def cmd_run(a: argparse.Namespace) -> int:
    cfg = resolve(a.harness, a.model, a.effort, allow_cloud=a.allow_cloud, window=a.window,
                   fallback=getattr(a, "fallback_model", None))
    why = availability(cfg)
    if why:
        raise ReviewError(f"{cfg['harness']} is unavailable here: {why}", EXIT_UNAVAILABLE)
    cfg = settle_levels(cfg)   # a level the model's own listing does not offer is refused before anything is staged
    if a.brief == "-":
        brief = sys.stdin.read()
    else:
        try:
            brief = Path(a.brief).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            why = getattr(exc, "strerror", None) or "it is not UTF-8 text"
            raise ReviewError(f"--brief {a.brief} could not be read ({why}); it takes a text file, or - for the brief "
                              "on stdin. Nothing was staged")
    if not brief.strip():
        raise ReviewError("the brief is empty")
    timeout = int(a.timeout)
    if not 60 <= timeout <= MAX_TIMEOUT:
        raise ReviewError(f"--timeout must be between 60 and {MAX_TIMEOUT}")
    if a.max_tool_calls is not None and (not a.library or a.max_tool_calls < 1):
        raise ReviewError("--max-tool-calls is a library budget: it needs --library and a count of at least 1")
    if a.library:
        why = library_gate(cfg)
        if why:
            raise ReviewError(f"library mode is refused for {cfg['harness']}, and nothing was staged: {why}. Run "
                              f"`agent_review.py probe --harness {cfg['harness']}` first, or review without --library")
    files, ranges = staging.split_file_specs(a.file)
    paths, rels = staging.validate_files(files, a.root)
    excerpts = staging.excerpts_by_rel(files, rels, ranges)
    topic = a.topic or ("stdin" if a.brief == "-" else Path(a.brief).stem)
    topic = slug(topic)

    run_id = _dt.datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(3)
    out = Path(a.out).expanduser().resolve() if a.out else state_dir() / run_id
    if out.exists() and any(out.iterdir()):
        raise ReviewError(f"output dir {out} is not empty")
    out.mkdir(parents=True, exist_ok=True)
    os.chmod(out, 0o700)
    start = Path(a.root).expanduser().resolve() if a.root else paths[0].parent
    rdir, rule = reviews_dir(start, a.reviews_dir)
    if not ensure_writable(rdir):
        print(f"  reviews dir {rdir} is not writable; the review stays in the run folder", file=sys.stderr)
        rdir, rule = out, "fallback-run-folder"
    # Everything up to the call: a refusal on the way removes the run folder (sanitized copies with
    # no run.json would otherwise sit where clean never looks).
    try:
        stage, sanitized = staging.stage_files(paths, rels, out, sanitize=not a.no_sanitize, excerpts=excerpts)
        extras = library_companions(stage, rels) if a.library else {}
        (out / "files.json").write_text(json.dumps(rels, indent=1), encoding="utf-8")
        full = render((REFS / "brief.md").read_text(encoding="utf-8"), BRIEF=brief.strip(),
                      FILES=extras["manifest.md"].rstrip() if a.library else "\n".join(f"- {r}" for r in rels),
                      TOOLS=staging.LIBRARY_TOOL_NOTE if a.library else TOOL_NOTES[cfg["runner"]],
                      REDACTION=staging.REDACTION_NOTE if sanitized["on"] else "")
        (out / "brief.md").write_text(full, encoding="utf-8")
        if a.library:
            # The library is the seat's whole world: the run folder, both state folders, the sources and
            # the reviews folder are unreadable to it, its own folder (inside the run) allowed again.
            root = staging.make_library(stage, out / "library", full, extras)
            deny = staging.deny_list([out, *(d.parent for d in probe_dirs()), staging.base_of(paths, rels), rdir])
            cfg = dict(cfg, library={"root": str(root), "deny_read": deny,
                                     **({"max_calls": a.max_tool_calls} if a.max_tool_calls else {})})
    except (ReviewError, OSError):
        try:
            staging.remove(out, state_dir() if not a.out else out.parent)
        except ReviewError as exc:
            print(f"agent-review: {exc}", file=sys.stderr)
        raise

    print(f"agent-review {run_id}: {cfg['harness']} {cfg['model']}"
          f"{' effort ' + cfg['effort'] if cfg['effort'] else ''}, {len(rels)} files"
          f"{' in a library' if a.library else ''}, out {out}")
    res = run_harness(cfg, out / "brief.md", stage, timeout, out)
    if a.library:
        res.setdefault("library", {})["deny_read"] = cfg["library"]["deny_read"]
    review = None
    if res.get("text"):
        review = rdir / (unique_path(rdir, review_stem("review", cfg["harness"], res.get("model") or cfg["model"], topic)).name + ".md")
        text, stripped = strip_invisible(res["text"])
        try:
            write_new(review, text.encode("utf-8"))
            res["invisible_stripped"] = stripped + (res.get("scan") or {}).get("invisible", 0)
        except ReviewError as exc:
            review, res["text"] = None, None
            res.update(error=str(exc), exit_code=EXIT_FAILED)
    run = {"run_id": run_id, "files": rels, "brief": str(out / "brief.md"), "topic": topic, "sanitize": sanitized,
           "review": str(review) if review else None, "reviews_dir": str(rdir), "reviews_dir_rule": rule,
           "test_mode": test_mode(), "fake_bin": res.get("fake_bin"),
           **{k: v for k, v in res.items() if k != "text"}}
    (out / "run.json").write_text(json.dumps(run, indent=1), encoding="utf-8")
    state = "ok" if res.get("text") else f"FAILED ({res.get('error')})"
    if res.get("text") and res.get("input_end_confirmed") is False:
        state += " (input end not confirmed: the model may not have read its whole input)"
    print(f"  {res['elapsed_s']:>7}s  {state}{scan_note(res.get('scan'))}  [input {tokens_text(res.get('input_tokens'))} tokens]")
    print(f"  review : {review or '(none)'}")
    print(f"  run    : {out / 'run.json'}")
    return EXIT_OK if res.get("text") and res.get("exit_code") == EXIT_OK else EXIT_FAILED


def cmd_probe(a: argparse.Namespace) -> int:
    """Library mode's gate for one harness: one judged probe call, recorded for its CLI version."""
    cfg = resolve(a.harness, a.model, a.effort, allow_cloud=a.allow_cloud, window=a.window)
    why = availability(cfg)
    if why:
        raise ReviewError(f"{cfg['harness']} is unavailable here: {why}", EXIT_UNAVAILABLE)
    timeout = int(a.timeout)
    if not 60 <= timeout <= MAX_TIMEOUT:
        raise ReviewError(f"--timeout must be between 60 and {MAX_TIMEOUT}")
    return probe_seats({cfg["harness"]: settle_levels(cfg)}, timeout, fresh=a.fresh)


def cmd_clean(a: argparse.Namespace) -> int:
    """Remove finished review runs from the state folder: one by --run, or every one older than
    --older-than-days, with the probe folders of that age. Probe records stay. A run is finished
    once it has its run.json; a failed removal is named with the fix, and the exit is nonzero."""
    sdir = state_dir()
    if a.run:
        target = Path(a.run).expanduser().resolve()
        if target.parent != sdir or not (target / "run.json").is_file():
            raise ReviewError(f"--run must name a finished run folder directly under {sdir}")
        staging.remove(target, sdir)
        print(f"removed {target}")
        return EXIT_OK
    removed, failed = staging.prune(sdir, int(a.older_than_days))
    gone, more = prune_probe_folders(int(a.older_than_days))
    failed += more
    print(f"removed {len(removed)} run(s)" + (f" and {gone} probe folder(s)" if gone else "") + f" from {sdir}")
    for why in failed:
        print(f"agent-review: {why}", file=sys.stderr)
    return EXIT_FAILED if failed else EXIT_OK


def prune_probe_folders(older_than_days: int) -> tuple[int, list[str]]:
    """Remove the probe run folders (their libraries and the CLIs' output) older than this, in both
    record folders; the records themselves stay. Returns (removed, failures)."""
    cutoff = time.time() - int(older_than_days) * 86400
    gone, failed = 0, []
    for probes in probe_dirs():
        for d in (sorted(probes.iterdir()) if probes.is_dir() else []):
            if not (d.name.startswith("run-") and d.is_dir() and not d.is_symlink() and d.stat().st_mtime < cutoff):
                continue
            try:
                staging.remove(d, probes)
                gone += 1
            except ReviewError as exc:
                failed.append(str(exc))
    return gone, failed


def cmd_harnesses(a: argparse.Namespace) -> int:
    print(f"{'harness':<12} {'runner':<18} {'default model':<18} {'effort is passed as':<36} available")
    print("effort levels belong to a model, not a harness: `models` shows each model's levels and where they came from")
    print("every harness: one headless call, one turn, the clean files inlined with line numbers, no tool grant, an empty cwd")
    how = {"claude": "claude -p --effort", "codex": "model_reasoning_effort config key",
           "cursor": "a suffix of the model slug", "antigravity": "agy --effort, or a level slug",
           "copilot": "--reasoning-effort",
           "ollama": "think, from the tag's /api/show map"}
    for name, cfg in HARNESSES.items():
        try:
            why = availability(dict(cfg, harness=name))
        except ReviewError as exc:
            why = str(exc)
        print(f"{name:<12} {cfg['runner']:<18} {cfg['model'] or '(a :cloud tag)':<18} "
              f"{how[cfg['runner']]:<36} {'yes' if why is None else 'no: ' + why}")
    return EXIT_OK


def pin_status(model: str | None, live: list[str] | None) -> str:
    """How a pinned model stands against a live list: `listed`, `listed with a level` (the CLI
    takes the effort as a slug suffix, as Cursor and Antigravity do), `NOT listed`, or `unknown`."""
    if not model or live is None:
        return "unknown"
    if model in live:
        return "listed"
    base = model[:-len("-fast")] if model.endswith("-fast") else model
    if any(s.startswith(base + "-") for s in live):
        return "listed with a level"
    return "NOT listed"


def cmd_models(a: argparse.Namespace) -> int:
    """Every harness's live model list, from the harness itself (or Anthropic's models page for
    Claude, with --docs), and whether each default pin is still offered."""
    names = a.harness or list(HARNESSES)
    report = {}
    for name in names:
        if name not in HARNESSES:
            raise ReviewError(f"unknown harness {name!r}; one of {', '.join(HARNESSES)}")
        live, source = live_models(name, docs=a.docs)
        pin = HARNESSES[name]["model"]
        report[name] = {"source": source, "models": live, "default": pin, "default_status": pin_status(pin, live)}
        report[name].update(window_report({"harness": name, "model": pin}) if pin else {"window": None, "window_source": "unknown"})
        report[name].update({f"default_{k}": v for k, v in levels_report(name, pin).items()} if pin else
                            {"default_levels": None, "default_levels_source": "unknown"})
        # a slug that names its own level is one entry of its base model's levels, not a model of its own
        report[name]["model_levels"] = {m: levels_report(name, m) for m in live or []
                                        if name in ("codex", "ollama") or (name in ("cursor", "antigravity") and not split_level(m)[1])}
    if a.json:
        print(json.dumps(report, indent=1))
        return EXIT_OK
    for name, r in report.items():
        print(f"{name}: default {r['default'] or '(none)'} [{r['default_status']}]  window {window_text(r)}  "
              f"levels {levels_text(r['default_levels'], r['default_levels_source'])}  (source: {r['source']})")
        for m in r["models"] or []:
            got = r["model_levels"].get(m)
            print(f"  {m}" + (f"  levels {levels_text(got['levels'], got['levels_source'])}" if got else ""))
    return EXIT_OK


def levels_report(harness: str, model: str) -> dict:
    """{levels, levels_source} for one model: from its harness's own listing, an Ollama tag's
    /api/show, or `unknown` (claude lists none, a listing that cannot answer says nothing)."""
    if harness == "ollama":
        try:
            return {"levels": ollama_levels(ollama_show(model)),
                    "levels_source": "ollama /api/show"}
        except ReviewError:
            return {"levels": None, "levels_source": "unknown"}
    levels, source = level_info(harness, model)
    return {"levels": levels, "levels_source": source}


def levels_text(levels: list[str] | None, source: str) -> str:
    """Levels as the commands print them: the list and its source, or `unknown`."""
    if levels is None:
        return "unknown"
    return f"{', '.join(levels) or 'none'} ({source})"


def window_report(cfg: dict) -> dict:
    """{window, window_source} for one harness and model, from settle_window; an Ollama tag asks
    the daemon (`/api/show`) first, and a daemon that does not answer leaves the seat's own figure."""
    show_error = ""
    if cfg["harness"] == "ollama":
        try:
            ctx = context_length(ollama_show(cfg["model"]))
        except ReviewError as exc:
            ctx, show_error = None, f"Ollama's /api/show failed for {cfg['model']}: {one_line(exc)}"
        if ctx:
            return {"window": ctx, "window_source": "ollama /api/show", "window_why": ""}
        show_error = show_error or f"Ollama's /api/show gives no context_length for {cfg['model']}"
    got = settle_window(cfg)
    why = got["window_why"]
    if show_error and got["window"] is None:
        why = show_error + "; set `window` on this seat in the seats file from the vendor's documentation"
    return {"window": got["window"], "window_source": got["window_source"], "window_why": why}


def window_text(r: dict) -> str:
    """A window as the commands print it: the figure and its source, or `unknown` and why."""
    if r.get("window"):
        return f"{r['window']:,} tokens ({r['window_source']})"
    return f"unknown ({r['window_why']})" if r.get("window_why") else "unknown"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="agent_review.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="one harness reviews the named files read-only")
    r.add_argument("--harness", required=True, help=", ".join(HARNESSES))
    r.add_argument("--model", default=None, help="model for the harness; default per harness")
    r.add_argument("--effort", default=None, help=f"reasoning level, default {DEFAULT_EFFORT}; checked against the levels the model's own listing gives (`models` shows them), passed through when none is listed; dropped when the model names its level; for ollama, mapped onto the tag's think values")
    r.add_argument("--window", type=int, default=None, help="the model's context window in tokens, used only when neither the harness nor Anthropic's models page states it; with none, the size pre-check is skipped")
    r.add_argument("--fallback-model", default=None, help="claude only: a model the CLI may answer with when --model is unavailable, recorded as a fallback; by default none, so an unavailable model fails the call")
    r.add_argument("--allow-cloud", action="store_true", help="required for ollama: the tag is served by Ollama's cloud and the files are sent to it")
    r.add_argument("--no-sanitize", action="store_true", help="stage the files as they are; by default each goes through the sanitize skill into the stage, and a term hit refuses the run")
    r.add_argument("--brief", required=True, help="what to review and what a complete answer holds; a file, or - for stdin")
    r.add_argument("--file", action="append", required=True,
                   help="a file the harness may read, or path:START-END[,START-END] for only those lines (cited by their "
                        "real numbers); repeatable")
    r.add_argument("--root", help="directory the staged paths are kept relative to (default: the files' common"
                   " parent); a relative --file still resolves from the current folder")
    r.add_argument("--out", help="run folder for the staged files, the brief and run.json (must be empty); default: a new run under the state dir")
    r.add_argument("--topic", help="slug in the review's file name; default: the brief file's stem")
    r.add_argument("--reviews-dir", help="where the review lands; default: tasks/reviews/ under the nearest git root with a tasks/ folder, else <git-root>/reviews/, else reviews/ beside the files")
    r.add_argument("--library", action="store_true",
                   help="give the model a private library of the staged files and five tools (list, search, outline, "
                        "read, write) instead of inlining them; needs a passing `probe` for the harness")
    r.add_argument("--max-tool-calls", type=int, default=None,
                   help="with --library: the model's tool budget; past it only `write` runs, so it writes its answer "
                        "from what it has read (each tool turn re-sends the whole conversation, so this bounds input "
                        "tokens). Default: none")
    r.add_argument("--timeout", default=DEFAULT_TIMEOUT, help=f"seconds, max {MAX_TIMEOUT}")
    r.set_defaults(fn=cmd_run)
    pr = sub.add_parser("probe", help="library mode's gate: one judged probe call for a harness, recorded for its CLI version")
    pr.add_argument("--harness", required=True, help=", ".join(HARNESSES))
    pr.add_argument("--model", default=None, help="model for the probe call; default per harness")
    pr.add_argument("--effort", default=None, help="reasoning level for the probe call")
    pr.add_argument("--window", type=int, default=None, help="the model's context window in tokens, when no source states it")
    pr.add_argument("--allow-cloud", action="store_true", help="required for ollama: the probe call goes to Ollama's cloud")
    pr.add_argument("--fresh", action="store_true", help="probe again even when a passing record still holds")
    pr.add_argument("--timeout", default=PROBE_TIMEOUT, help=f"seconds, max {MAX_TIMEOUT}")
    pr.set_defaults(fn=cmd_probe)
    cl = sub.add_parser("clean", help="remove finished review runs (sanitized copies of the files) from the state folder")
    cg = cl.add_mutually_exclusive_group(required=True)
    cg.add_argument("--run", help="one run folder under the state folder")
    cg.add_argument("--older-than-days", type=int, help="every finished run, and probe folder, older than this")
    cl.set_defaults(fn=cmd_clean)
    h = sub.add_parser("harnesses", help="print the harness table")
    h.set_defaults(fn=cmd_harnesses)
    mo = sub.add_parser("models", help="each harness's live model list, read from the harness itself, and whether"
                                       " its default pin is still offered")
    mo.add_argument("--harness", action="append", help="limit to this harness; repeatable")
    mo.add_argument("--docs", action="store_true",
                    help=f"also read Claude's list from {CLAUDE_MODELS_URL} (a network fetch); the claude CLI has none")
    mo.add_argument("--json", action="store_true", help="machine-readable output")
    mo.set_defaults(fn=cmd_models)
    a = ap.parse_args(staging.take_terms_file(list(sys.argv[1:] if argv is None else argv)))
    procguard.install_signal_handlers()
    try:
        return a.fn(a)
    except ReviewError as e:
        print(f"agent-review: {e}", file=sys.stderr)
        return e.code
    except subprocess.CalledProcessError as e:
        print(f"agent-review: {' '.join(e.cmd)} failed:\n{(e.stderr or '').strip()}", file=sys.stderr)
        return EXIT_FAILED


if __name__ == "__main__":
    sys.exit(main())
