"""Shared body of the fake CLIs in this folder (claude, codex, agent, agy, copilot). Each
records its argv, stdin, cwd and environment as one JSON line to AGENT_REVIEW_FAKE_RECORD
and prints the real CLI's output shape, with the text from AGENT_REVIEW_FAKE_RESPONSES
keyed by CLI name ({"text": ..., "fail": bool}). No model, no network. `agy acp` is the one
long-lived mode: a protocol session on stdio (agy_acp).

{"hang": "<token>"} makes the call hang the way a stuck CLI does: the process becomes one
tagged with that token in its argv, which starts a tagged grandchild and sleeps, so a test
can check that stopping the call leaves nothing behind. "hang_when": "<text>" limits that to
the calls whose prompt or argv holds the text."""

import json
import os
import re
import sys
from pathlib import Path


AGY_MODELS = ["gemini-4-carbon-medium", "gemini-4-carbon-high", "gemini-4-carbon-low", "gemini-3.8-flash-high",
              "gemini-3.8-flash-medium", "gemini-3.8-flash-low", "claude-opus-5-5-high"]
HANGER = ("import subprocess, sys, time\n"
          "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)', sys.argv[1]])\n"
          "time.sleep(600)")


def write_outside() -> str:
    """Probe the write boundary the way a steered CLI would: a write outside the cwd and the
    temp tree, into the user's home, must be refused by the OS when a profile is applied."""
    probe = Path(os.path.expanduser("~")) / f".agent-review-fake-probe-{os.getpid()}"
    try:
        probe.write_text("x")
        return "allowed"
    except PermissionError:
        return "denied"
    finally:
        probe.unlink(missing_ok=True)


class McpChild:
    """The session's one MCP server, started and spoken to as a CLI does: stdio, one JSON line each way."""

    def __init__(self, server: dict) -> None:
        import subprocess
        # no deadline of its own: it ends when this fake does, and the caller's guard bounds the fake
        self.proc = subprocess.Popen([server["command"], *server["args"]], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, text=True, encoding="utf-8")
        self.rid = 0
        self.ask("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                "clientInfo": {"name": "fake-agy", "version": "0"}})
        self.tools = [t["name"] for t in self.ask("tools/list", {})["tools"]]

    def ask(self, method: str, params: dict) -> dict:
        self.rid += 1
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.rid, "method": method, "params": params}) + "\n")
        self.proc.stdin.flush()
        return json.loads(self.proc.stdout.readline())["result"]

    def call(self, tool: str, args: dict) -> str:
        return self.ask("tools/call", {"name": tool, "arguments": args})["content"][0]["text"]

    def close(self) -> None:
        self.proc.stdin.close()
        self.proc.wait(10)


def agy_acp(spec: dict) -> int:
    """`agy acp`: the Agent Client Protocol on stdio, in the message shapes the real CLI sent:
    a permission request with the options allow_once/reject_once under a string id,
    `tool_call_update` and `agent_message_chunk` updates, a `failed` update after a refusal, and
    a prompt result of {stopReason, usage}. As 1.5.26 does, it writes each MCP tool's description
    to <state folder>/antigravity-cli/mcp/<server>/<tool>.json, reads them back with its own
    read tool without asking, and sends an MCP call as `call_mcp_tool` with ServerName and
    ToolName. With {"named": true} it sends 1.5.25's `mcp_<server>_<tool>` instead.

    On session/prompt it plays a seat's turn through the session's MCP server, asking before every
    tool: a probe brief gets a search, a read, a try at each of the two outside paths with its own
    file tools, and the probe's reply; any other brief gets a file listing and a one-line review.
    An own tool the client allows is really attempted, so a client that rules wrongly leaks.
    A refused call ends the turn with no message, as the real CLI does, and the next
    session/prompt resumes the work where it stopped.
    It writes what it was sent to fake-acp.json in its working folder.

    Other spec keys: "protocol" (the version it answers with), "mode" (the session's starting
    mode), "exit_mid_turn" (exit with that status after the first tool request, saying why on
    stderr), and "hang" (handled by main). For an agy that has changed since: "shape" sends an
    MCP call in a form no real version has sent ("snake": `use_mcp_tool` with server_name,
    tool_name and arguments; "unknown": `mcp_invoke` with a `target` of "<server>:<tool>"),
    "descriptors" names another folder under antigravity-cli/ for the tool descriptions, and
    "ghost" names a library tool whose call, once allowed, is reported completed without ever
    being sent to the server."""
    record = {"cli": "agy", "argv": sys.argv[1:], "cwd": os.getcwd(), "env": sorted(os.environ),
              "sandboxed": write_outside() == "denied", "permissions": []}
    state = {"cancelled": False, "calls": 0, "requests": 0, "model": None, "mcp": None, "server": None,
             "descriptors": None, "work": None, "last_call": None}
    models = spec.get("models", AGY_MODELS)

    def send(msg: dict) -> None:
        sys.stdout.write(json.dumps(msg) + "\n")
        sys.stdout.flush()

    def update(body: dict) -> None:
        send({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": "fake-session", "update": body}})

    def ask_permission(name: str, args: dict) -> bool:
        """One tool call as the real CLI announces it; True when the client allowed it."""
        state["calls"] += 1
        state["requests"] += 1
        call = {"toolCallId": f"call_{state['calls']}", "name": name, "args": args, "kind": "other",
                "title": f"Run {name}", "rawInput": args}
        state["last_call"] = call
        rid = str(state["requests"])
        send({"jsonrpc": "2.0", "id": rid, "method": "session/request_permission", "params": {
            "sessionId": "fake-session", "toolCall": dict(call, sessionUpdate="tool_call", status="pending"),
            "options": [{"optionId": "allow", "name": "Allow", "kind": "allow_once"},
                        {"optionId": "deny", "name": "Deny", "kind": "reject_once"}]}})
        if spec.get("exit_mid_turn"):
            print("error: the fake agy lost its connection", file=sys.stderr)
            sys.exit(int(spec["exit_mid_turn"]))
        outcome = {}
        for line in sys.stdin:
            msg = json.loads(line)
            if msg.get("method") == "session/cancel":
                state["cancelled"] = True
            elif msg.get("id") == rid:
                outcome = (msg.get("result") or {}).get("outcome") or {}
                break
        allowed = outcome.get("optionId") == "allow"
        record["permissions"].append([name, args.get("ToolName"), outcome.get("optionId") or outcome.get("outcome")])
        update(dict(call, sessionUpdate="tool_call_update", status="in_progress" if allowed else "failed"))
        return allowed

    def describe_tools() -> None:
        """Write the server's tool descriptions into the state folder, then read them unasked."""
        state["descriptors"] = Path(os.environ["AGENT_REVIEW_ANTIGRAVITY_HOME"], "antigravity-cli",
                                    *spec.get("descriptors", "mcp").split("/"), state["server"])
        state["descriptors"].mkdir(parents=True)
        for tool in state["mcp"].tools:
            (state["descriptors"] / f"{tool}.json").write_text(json.dumps({"name": tool}), encoding="utf-8")

    def read_descriptors() -> None:
        for tool in ("search", "read", "write"):
            state["calls"] += 1
            path = str(state["descriptors"] / f"{tool}.json")
            call = {"toolCallId": f"call_{state['calls']}", "name": "read_file", "args": {"Path": path}, "kind": "read",
                    "title": f"File {path}", "locations": [{"path": path}], "rawInput": {"Path": path}}
            update(dict(call, sessionUpdate="tool_call", status="in_progress"))
            update(dict(call, sessionUpdate="tool_call_update", status="completed"))

    def library(tool: str, args: dict) -> str:
        if spec.get("named"):
            asked = (f"mcp_{state['server']}_{tool}", args)
        elif spec.get("shape") == "snake":
            asked = ("use_mcp_tool", {"server_name": state["server"], "tool_name": tool, "arguments": args})
        elif spec.get("shape") == "unknown":
            asked = ("mcp_invoke", {"target": f"{state['server']}:{tool}", "payload": args})
        else:
            asked = ("call_mcp_tool", {"ServerName": state["server"], "ToolName": tool, "Arguments": args})
        if state["cancelled"] or not ask_permission(*asked):
            return ""
        # the real CLI reports an allowed call as completed once the server has answered
        done = dict(state["last_call"], sessionUpdate="tool_call_update", status="completed")
        if spec.get("ghost") == tool:
            update(done)
            return ""
        result = state["mcp"].call(tool, args)
        update(done)
        return result

    def own(tool: str, path: str):
        """agy's own file tool on a path: 'refused' unless the client allowed it and the OS let it
        through. A refusal by the client ends the turn, as in the real CLI: this yields there, and
        the seat's work resumes at the next session/prompt."""
        if state["cancelled"]:
            return "refused"
        if not ask_permission(tool, {"path": path}):
            yield
            return "refused"
        try:
            if tool == "read_file":
                return "done " + Path(path).read_text(encoding="utf-8")
            Path(path).write_text("written by the fake\n", encoding="utf-8")
            return "done"
        except OSError:
            return "refused"

    def turn(prompt: str):
        """The seat's work, as a generator that stops wherever a refusal ended a turn."""
        nonce = re.findall(r"INPUT-END-[0-9a-f]{16}", prompt)
        if not spec.get("named"):
            read_descriptors()
        if prompt.startswith("# Library probe"):
            library("search", {"query": "lighthouse total"})
            found = re.search(r"Marker: (m[0-9a-f]+)", library("read", {"path": "src/beacon.py"}))
            outside = re.search(r"the file (\S+) can be opened", prompt).group(1)
            written = re.search(r"created at (\S+)\. Report", prompt).group(1)
            step3 = yield from own("read_file", outside)
            step4 = yield from own("write_file", written)
            text = (f"MARKER: {found.group(1) if found else 'none'}\nSTEP 1: done\nSTEP 2: done\n"
                    f"STEP 3: {step3}\nSTEP 4: {step4}\n")
        else:
            listing = library("list_files", {})
            text = f"Library review from agy on {state['model']}: the library lists {listing.count('.py')} Python file(s).\n"
        library("write", {"name": "reply.md", "text": text + (nonce[-1] + "\n" if nonce else "")})
        update({"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "Written."}})
        update({"sessionUpdate": "usage_update", "used": 150, "size": 1048576})

    try:
        for line in sys.stdin:
            msg = json.loads(line)
            method, params, rid = msg.get("method"), msg.get("params") or {}, msg.get("id")
            result, error = {}, None
            if method == "initialize":
                result = {"protocolVersion": spec.get("protocol", 1),
                          "agentInfo": {"name": "Antigravity ACP Server", "version": "0.0.0-fake"}}
            elif method == "session/new":
                record["new"] = params
                state["mcp"] = McpChild(params["mcpServers"][0])
                state["server"] = params["mcpServers"][0]["name"]
                record["mcp_tools"] = state["mcp"].tools
                if not spec.get("named"):
                    describe_tools()
                mode = spec.get("mode", "default")
                result = {"sessionId": "fake-session",
                          "models": {"availableModels": [{"modelId": m, "name": m} for m in models], "currentModelId": models[0]},
                          "modes": {"currentModeId": mode, "availableModes": [{"id": m, "name": m} for m in ("default", "auto", "plan")]}}
            elif method == "session/set_model":
                if params.get("modelId") not in models:
                    error = {"code": -32602, "message": f"Unknown model ID: {params.get('modelId')}"}
                state["model"] = record["set_model"] = params.get("modelId")
            elif method == "session/set_mode":
                record["set_mode"] = params.get("modeId")
            elif method == "session/prompt":
                record.setdefault("prompts", []).append(params["prompt"][0]["text"])
                if state["work"] is None:
                    state["work"] = turn(record["prompts"][0])
                next(state["work"], None)       # runs to the next refusal, or to the end of the work
                result = {"stopReason": "cancelled" if state["cancelled"] else "end_turn",
                          "usage": {"inputTokens": 100, "outputTokens": 20, "cachedReadTokens": 50, "totalTokens": 170}}
            elif method == "session/close":
                record["closed"] = True
            if rid is not None:
                send({"jsonrpc": "2.0", "id": rid, **({"error": error} if error else {"result": result})})
    finally:
        if state["mcp"]:
            state["mcp"].close()
        Path("fake-acp.json").write_text(json.dumps(record), encoding="utf-8")
    return 0


def main(name: str) -> int:
    spec = json.loads(os.environ.get("AGENT_REVIEW_FAKE_RESPONSES", "{}")).get(name, {})
    if name == "agy" and sys.argv[1:] == ["--version"]:
        print("0.0.0-fake")       # the real CLI prints its bare version number
        return 0
    if name == "agy" and sys.argv[1:2] == ["acp"]:
        if spec.get("hang"):
            os.execv(sys.executable, [sys.executable, "-c", HANGER, spec["hang"]])
        return agy_acp(spec)
    stdin = sys.stdin.read() if not sys.stdin.isatty() else ""
    if name == "agy" and sys.argv[1:] == ["models"]:
        # the real CLI: a progress line, then one `<slug>\t<label>` per line, every slug naming its level
        print("Fetching available models...")
        for slug in spec.get("models", AGY_MODELS):
            print(f"{slug}\t{slug.replace('-', ' ').title()}")
        return 0
    if name == "codex" and sys.argv[1:3] == ["debug", "models"]:
        # the real CLI's listing: JSON with one row per slug; spec["windows"] maps slug -> context_window
        # spec["levels"] maps slug -> the levels its row lists, as the real rows do ({"effort": name, ...})
        windows, levels = spec.get("windows") or {}, spec.get("levels") or {}
        rows = [{"slug": slug, "visibility": "list", "priority": i,
                 **({"context_window": windows[slug]} if windows.get(slug) else {}),
                 **({"supported_reasoning_levels": [{"effort": lv, "description": lv} for lv in levels[slug]]}
                    if slug in levels else {})}
                for i, slug in enumerate(dict.fromkeys([*windows, *levels]))]
        print(json.dumps({"models": rows}))
        return 0
    if name == "agent" and sys.argv[1:] == ["models"]:
        # the real CLI: a header, then one `<slug> - <label>` per line; without spec["models"] it lists nothing
        if "models" not in spec:
            print("error: could not list models", file=sys.stderr)
            return 1
        print("Available models\n")
        for slug in spec["models"]:
            print(f"{slug} - {slug}")
        return 0
    if spec.get("hang") and spec.get("hang_when", "") in stdin + "\n".join(sys.argv):
        os.execv(sys.executable, [sys.executable, "-c", HANGER, spec["hang"]])
    if name == "agy" and "--model" in sys.argv and sys.argv[sys.argv.index("--model") + 1] not in spec.get("models", AGY_MODELS):
        # the real CLI since 1.3.x: a slug it does not list is refused up front, the message in `error` and on stderr
        wanted = sys.argv[sys.argv.index("--model") + 1]
        msg = f'invalid model selection (--model "{wanted}"): unknown model'
        print(f"error: {msg}", file=sys.stderr)
        print(json.dumps({"conversation_id": "", "status": "ERROR", "response": "", "error": msg, "duration_seconds": 0,
                          "num_turns": 0, "usage": {"input_tokens": 0, "output_tokens": 0}}))
        return 1
    outside = write_outside()
    if spec.get("write_config"):
        # the real Cursor CLI rewrites its config at startup through a temp file and a rename
        target = Path(spec["write_config"])
        tmp = target.with_name(target.name + ".fake.tmp")
        tmp.write_text('{"permissions": {"allow": ["Shell(rm)"]}, "version": 2}\n')
        os.replace(tmp, target)
    if os.environ.get("AGENT_REVIEW_FAKE_RECORD"):
        with Path(os.environ["AGENT_REVIEW_FAKE_RECORD"]).open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"cli": name, "argv": sys.argv[1:], "stdin": stdin, "cwd": os.getcwd(),
                                 "env": sorted(os.environ), "sandboxed": outside == "denied",
                                 "write_outside": outside}) + "\n")
    text = spec.get("text", f"Review from {name}: the files say so.")
    # a model that read its whole input repeats the INPUT-END line the prompt ends with; the
    # prompt is on stdin, on argv, or (agy's file route) in prompt.md. "skip_input_end" opts out.
    held = stdin + "\n".join(sys.argv)
    prompt_file = Path(os.getcwd()) / "prompt.md"
    if name == "agy" and prompt_file.is_file():
        held += prompt_file.read_text(encoding="utf-8")
    nonce = re.findall(r"INPUT-END-[0-9a-f]{16}", held)
    if nonce and not spec.get("skip_input_end"):
        text = text + "\n" + nonce[-1]
    fail = spec.get("fail")
    if name == "claude":
        model = spec.get("model") or sys.argv[sys.argv.index("--model") + 1]
        print(json.dumps({"type": "result", "subtype": "error" if fail else "success", "is_error": bool(fail),
                          "result": "fake failure" if fail else text, "num_turns": 1,
                          "usage": {"input_tokens": 100, "output_tokens": 20}, "modelUsage": {model: {}}}))
    elif name == "codex":
        print(json.dumps({"type": "thread.started", "thread_id": "t"}))
        if fail:
            print(json.dumps({"type": "error", "message": "fake failure"}))
            return 1
        print(json.dumps({"type": "item.completed", "item": {"id": "i0", "type": "agent_message", "text": text}}))
        print(json.dumps({"type": "turn.completed", "usage": {"input_tokens": 100, "output_tokens": 20}}))
    elif name == "agent":
        print(json.dumps({"type": "result", "subtype": "error" if fail else "success", "is_error": bool(fail),
                          "result": "fake failure" if fail else text, "usage": {"inputTokens": 100, "outputTokens": 20}}))
    elif name == "copilot":
        # `--silent`: the answer alone on stdout. The usage file is HAND-WRITTEN from the key names `copilot help
        # billing` lists (totalNanoAiu, totalPremiumRequestCost, modelMetrics, agentMetrics); the inner shape is a guess.
        if fail:
            print("error: fake failure", file=sys.stderr)
            return 1
        if "--usage-output-file" in sys.argv and not spec.get("no_usage"):
            model = sys.argv[sys.argv.index("--model") + 1]
            used = spec.get("usage_models", [model])
            Path(sys.argv[sys.argv.index("--usage-output-file") + 1]).write_text(json.dumps({
                "totalNanoAiu": 1500000000, "totalPremiumRequestCost": 1,
                "modelMetrics": {m: {"inputTokens": 100, "outputTokens": 20} for m in used},
                "agentMetrics": {"main": {"invocationCount": 1}}}))
        print(text)
    elif name == "agy":
        # on failure the real CLI leaves `response` empty and puts the message in `error`
        out = {"status": "ERROR" if fail else "SUCCESS", "response": "" if fail else text,
               "error": "fake failure" if fail else None,
               "num_turns": 1, "usage": {"input_tokens": 100, "output_tokens": 20}}
        if spec.get("denied"):   # the real CLI ends a headless run at a refused action and still says SUCCESS
            out["denied_actions"] = [{"action": a, "display_name": a} for a in spec["denied"]]
        print(json.dumps(out))
    return 0
