#!/usr/bin/env python3
"""Turn a saved `agy acp` exchange into a contract fixture for the test suite.

usage: agy_fixture.py [--server NAME] [--home DIR] [--out FILE] EXCHANGE

EXCHANGE is the file a library call keeps beside its run: `agy-<seat>-stdout.txt`, every line
`agy acp` sent. The fixture holds what the client rules on and nothing else: each permission
request and each tool-call update, with the home folder replaced, every argument value the model
wrote replaced by a placeholder, and no model text, no session id and no account detail. Its first
line is a header: the agy version, the call's server name, where agy kept the tool descriptions,
and `expect`, how the current code rules on the exchange.

Read `expect` before committing a fixture: it becomes the contract. A library call must be
"allow", a tool of agy's own "deny". tests/test_agent_review.py replays every file in
tests/fixtures/agy-acp/ and fails when a ruling changes, so a new agy shape is covered by adding
its exchange here.

The fixture goes to stdout unless --out names a file, which is never overwritten.

example:
  agy_fixture.py --out tests/fixtures/agy-acp/1.5.26-probe.jsonl <run folder>/work/agy-antigravity-stdout.txt

exit codes: 0 written, 1 the exchange cannot be made into a fixture (the reason is on stderr),
2 usage error
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import agent_review as ar  # noqa: E402

VERSION = "1"
HOME_STAND_IN = "/agy-home"
TOOL_UPDATES = ("tool_call", "tool_call_update")


class FixtureError(Exception):
    """The exchange cannot be made into a fixture; the message says why and what to do."""


class _Client:
    """What AgyLibraryTurn needs of a client when no agent is on the other end."""
    deadline = float("inf")

    def send(self, msg: dict) -> None:
        pass


def replay(server: str, descriptors: str, messages: list[dict]) -> dict:
    """How the current code rules on an exchange: each permission request's outcome in order, the
    library calls counted as done, and what is counted against the seat."""
    turn = ar.AgyLibraryTurn(_Client(), "session", server, Path(descriptors))
    rulings = []
    for msg in messages:
        answer = turn.on_message(msg)
        if msg.get("method") == "session/request_permission":
            outcome = answer["result"]["outcome"]
            rulings.append(outcome.get("optionId") or outcome["outcome"])
    return {"rulings": rulings, "done": turn.done, "own_tool_items": turn.ran_unasked, "refused": turn.refused,
            "unplaced": turn.unplaced, "moved": turn.moved}


def _blank(value):
    """A value the model wrote, as a placeholder of its own kind: the rulings never read it."""
    if isinstance(value, dict):
        return {k: _blank(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_blank(v) for v in value]
    return "<text>" if isinstance(value, str) else value


def _path(value, home: str):
    """A path inside the home folder with that folder replaced; any other value, a path elsewhere
    on the machine included (a volume's or a temp folder's name is the user's too), is blanked."""
    inside = isinstance(value, str) and value.startswith(home + "/") and "\n" not in value and len(value) < 500
    return HOME_STAND_IN + value[len(home):] if inside else _blank(value)


def _title(value, tools: tuple) -> str:
    """A title in one of the two forms agy builds without the model's words, a relative file path
    or a library tool's name; any other title is blanked."""
    if isinstance(value, str) and (re.fullmatch(r"File [\w./-]{1,200}", value)
                                   or (value.startswith("MCP Tool ") and value[9:] in tools)):
        return value
    return "<text>"


def _clean(call: dict, home: str, server: str) -> dict:
    """One tool call as the fixture keeps it. The fields agy sets (name, kind, status, ids) stay as
    sent. A path inside the home folder keeps its shape with that folder replaced. In the
    arguments, the server name and a library tool's name stay, since the rulings turn on them,
    and everything the model wrote besides is blanked. The commit gate's own scan still runs over
    the fixture when it is committed."""
    out = {k: call[k] for k in ("sessionUpdate", "toolCallId", "name", "kind", "status") if k in call}
    if "title" in call:
        out["title"] = _title(call["title"], ar.library.TOOL_NAMES)
    if isinstance(call.get("locations"), list):
        out["locations"] = [{"path": _path(p.get("path"), home)} for p in call["locations"] if isinstance(p, dict)]
    for copy in ar.AGY_ARG_COPIES:
        if isinstance(call.get(copy), dict):
            out[copy] = {k: (v if v == server or (isinstance(v, str) and v in ar.library.TOOL_NAMES) else _path(v, home))
                         for k, v in call[copy].items()}
    return out


def fixture(text: str, home: str, server: str | None = None) -> list[dict]:
    """The fixture's lines as objects: the header, then each kept message."""
    version, kept_calls, servers = None, [], set()
    for line in text.splitlines():
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue                    # a stray line on agy's stdout is not part of the protocol
        if not isinstance(msg, dict):
            continue
        result = msg.get("result")
        if isinstance(result, dict) and isinstance(result.get("agentInfo"), dict):
            version = result["agentInfo"].get("version")
        params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
        if msg.get("method") == "session/request_permission" and isinstance(params.get("toolCall"), dict):
            kept_calls.append((msg, params["toolCall"]))
        elif msg.get("method") == "session/update" and isinstance(params.get("update"), dict) \
                and params["update"].get("sessionUpdate") in TOOL_UPDATES:
            kept_calls.append((msg, params["update"]))
        else:
            continue
        for copy in ar.AGY_ARG_COPIES:      # the server is named where the dispatch form names it
            read = ar.AgyLibraryTurn._dispatch(kept_calls[-1][1].get(copy) or {})
            if read:
                servers.add(read[0])
    if not kept_calls:
        raise FixtureError("the exchange holds no permission request and no tool-call update, so there is nothing to "
                           "rule on; pass the agy-<seat>-stdout.txt of a library call that reached a tool call")
    if server is None:
        if len(servers) != 1:
            raise FixtureError(f"the call's server name is not plain from the exchange (found: "
                               f"{', '.join(sorted(servers)) or 'none'}); name it with --server")
        server = servers.pop()
    messages = []
    for msg, call in kept_calls:
        if msg["method"] == "session/request_permission":
            messages.append({"method": msg["method"], "id": msg.get("id"), "params": {
                "toolCall": _clean(call, home, server), "options": msg["params"].get("options")}})
        else:
            messages.append({"method": msg["method"], "params": {"update": _clean(call, home, server)}})
    descriptors = f"{HOME_STAND_IN}/.gemini/{'/'.join(ar.AGY_MCP_STATE)}/{server}"
    header = {"agy": version, "server": server, "descriptors": descriptors,
              "expect": replay(server, descriptors, messages)}
    return [header, *messages]


class _Parser(argparse.ArgumentParser):
    def error(self, message: str):
        print(f"agy_fixture: {message}; run agy_fixture.py --help for the usage", file=sys.stderr)
        sys.exit(2)


def main(argv: list[str] | None = None) -> int:
    parser = _Parser(prog="agy_fixture.py", description=__doc__,
                     formatter_class=argparse.RawDescriptionHelpFormatter, usage=argparse.SUPPRESS)
    parser.add_argument("exchange", metavar="EXCHANGE", help="a library call's agy-<seat>-stdout.txt")
    parser.add_argument("--server", help="the call's library server name, when the exchange names more than one")
    parser.add_argument("--home", default=str(Path.home()), help="the home folder to replace (default: yours)")
    parser.add_argument("--out", metavar="FILE", help="write the fixture here instead of stdout; never overwrites")
    parser.add_argument("--version", action="version", version=VERSION)
    a = parser.parse_args(argv)
    try:
        try:
            text = Path(a.exchange).read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            raise FixtureError(f"cannot read {a.exchange} ({exc.strerror or exc.__class__.__name__}); pass the path of a "
                               "saved agy-<seat>-stdout.txt")
        home = a.home.rstrip("/")
        if not home.startswith("/") or home == "":
            parser.error("--home must be an absolute folder path")
        out = "".join(json.dumps(line, ensure_ascii=True, sort_keys=True) + "\n" for line in fixture(text, home, a.server))
        login = Path(home).name
        if home in out or re.search(rf"(?<![\w-]){re.escape(login)}(?![\w-])", out):
            raise FixtureError(f"the fixture would still hold the home folder or its login name ({login}); this is a "
                               "path form the cleaner does not know, so fix _clean in this script before writing it")
        if a.out:
            try:
                with open(a.out, "x", encoding="utf-8") as handle:
                    handle.write(out)
            except FileExistsError:
                raise FixtureError(f"{a.out} exists and is not overwritten; pick another name or remove it first")
            except OSError as exc:
                raise FixtureError(f"cannot write {a.out} ({exc.strerror or exc.__class__.__name__})")
            print(f"agy_fixture: wrote {a.out}; read its first line's `expect` before committing it", file=sys.stderr)
        else:
            sys.stdout.write(out)
    except FixtureError as exc:
        print(f"agy_fixture: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
