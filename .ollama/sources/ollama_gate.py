#!/usr/bin/env python3
"""ollama_gate: a loopback proxy that lets a forwarded client run local inference on Ollama, and nothing else.

Listens on 127.0.0.1:PORT and forwards a fixed set of Ollama endpoints to Ollama on loopback:
POST /api/chat and /api/embed, GET /api/tags, /api/ps and /api/version. Every other method and
endpoint is refused with 403, so pull, push, create, copy, delete and blob uploads never reach
Ollama. A model must be named exactly as Ollama's /api/tags lists a local model; a cloud model,
a remote alias, an unknown or loosely spelled name, or an unreadable model list is refused, so a
forwarded prompt never leaves the machine. A body whose keys differ only in case is
refused, because Ollama's decoder would read a different model from it than this check did. A
request that looks like a browser's (an Origin or Sec-Fetch header, or a Host that is not a
loopback address) is refused. At most a few requests run at once, and each must send its
headers and body within a deadline. Replies stream through unbuffered. One line per request goes
to stderr: method, path, status and model, escaped, never the content.

    ollama_gate.py --listen 11500
    ollama_gate.py --listen 11500 --upstream 127.0.0.1:11434

Exit: 0 after SIGTERM or Ctrl-C, 1 when the port cannot be bound, 2 on a usage error.
"""

from __future__ import annotations

import argparse
import http.client
import json
import re
import signal
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

__version__ = "1.2.0"

POST_ALLOWED = {"/api/chat", "/api/embed"}
GET_ALLOWED = {"/api/tags", "/api/ps", "/api/version"}
LOOPBACK_HOST = re.compile(r"^(127\.0\.0\.1|localhost|\[::1\])(:[0-9]{1,5})?$", re.IGNORECASE)
MAX_BODY = 16 * 1024 * 1024
MAX_CONCURRENT = 8        # requests served at once; more get a 503 at once
REQUEST_DEADLINE = 30     # seconds a client has to send its headers and body
READ = 64 * 1024
UPSTREAM_TIMEOUT = 900    # seconds Ollama may take between bytes (a large model's first token)
_BUSY_BODY = b'{"error": "ollama_gate: busy, too many requests at once; retry shortly"}'
BUSY = (b"HTTP/1.1 503 Service Unavailable\r\nContent-Type: application/json\r\nConnection: close\r\n"
        b"Content-Length: %d\r\n\r\n%s" % (len(_BUSY_BODY), _BUSY_BODY))


def clean(text: str, limit: int = 200) -> str:
    """Log-safe: no newlines or escape sequences, so a field cannot forge a log line."""
    return text[:limit].encode("unicode_escape").decode("ascii")


def log(line: str) -> None:
    sys.stderr.write(f"ollama_gate: {time.strftime('%Y-%m-%dT%H:%M:%S')} {line}\n")
    sys.stderr.flush()


def parse_upstream(value: str) -> tuple[str, int]:
    """Loopback only: the gate never forwards off the machine."""
    host, _, port = value.rpartition(":")
    if host not in ("127.0.0.1", "localhost") or not port.isdigit() or not 0 < int(port) < 65536:
        raise ValueError(f"--upstream must be 127.0.0.1:<port>, got {value!r}")
    return "127.0.0.1", int(port)


def is_cloud_name(model: str) -> bool:
    name = model.lower()
    return name.endswith(":cloud") or name.endswith("-cloud")


def unambiguous(pairs: list) -> dict:
    """json object hook: refuse keys that differ only in case. Go's decoder matches field names
    without regard to case, so {"model": "a", "Model": "b"} reads as "a" here and "b" in Ollama."""
    seen = set()
    for key, _ in pairs:
        folded = key.casefold()
        if folded in seen:
            raise ValueError(f"keys that differ only in case: {key!r}")
        seen.add(folded)
    return dict(pairs)


class GateServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, handler, limit: int = MAX_CONCURRENT):
        super().__init__(address, handler)
        self.slots = threading.BoundedSemaphore(limit)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            try:
                request.sendall(BUSY)
            except OSError:
                pass
            self.shutdown_request(request)
            log(f"- - 503 refused: busy, {MAX_CONCURRENT} requests already running")
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


def make_handler(upstream: tuple[str, int]):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = REQUEST_DEADLINE
        server_version = "ollama_gate/" + __version__

        def setup(self):
            super().setup()
            self.timer = threading.Timer(REQUEST_DEADLINE, self.expire)
            self.timer.daemon = True
            self.timer.start()

        def expire(self):
            log(f"- - 408 refused: no complete request within {REQUEST_DEADLINE} s; connection closed")
            try:
                self.connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

        def finish(self):
            self.timer.cancel()
            super().finish()

        def log_message(self, fmt, *args):  # one line per request comes from note()
            pass

        def log_error(self, fmt, *args):  # the stdlib's own refusals: bad request line, 414, 431, 501
            log(f"- - refused by the HTTP parser: {clean(fmt % args, 300)}")

        def note(self, status: int, model: str = "-", why: str = "") -> None:
            path = clean(self.path.split("?", 1)[0])
            log(f"{clean(self.command or '-', 10)} {path} {status} {clean(model, 120)}"
                + (f" refused: {clean(why, 300)}" if why else ""))

        def reply(self, status: int, message: str, model: str = "-") -> None:
            self.timer.cancel()
            # logged before the reply is written, so a client that hangs up early cannot erase it
            self.note(status, model, message if status >= 400 else "")
            body = json.dumps({"error": f"ollama_gate: {message}"}).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)
            self.close_connection = True

        def from_browser(self) -> bool:
            if self.headers.get("Origin") is not None or any(k.lower().startswith("sec-fetch-") for k in self.headers):
                self.reply(403, "requests from web pages are refused (an Origin or Sec-Fetch header was sent)")
                return True
            if not LOOPBACK_HOST.fullmatch(self.headers.get("Host") or ""):
                self.reply(403, "the Host header must name a loopback address")
                return True
            return False

        def refuse_method(self) -> None:
            self.reply(403, f"{self.command} is not allowed; the gate passes only "
                            f"POST {', '.join(sorted(POST_ALLOWED))} and GET {', '.join(sorted(GET_ALLOWED))}")

        do_PUT = do_DELETE = do_PATCH = do_HEAD = do_OPTIONS = refuse_method

        def do_GET(self):
            if self.from_browser():
                return
            path = self.path.split("?", 1)[0]
            if path not in GET_ALLOWED:
                return self.reply(403, f"GET {path} is not allowed; allowed: {', '.join(sorted(GET_ALLOWED))}")
            self.forward("GET", path, None, "-")

        def do_POST(self):
            if self.from_browser():
                return
            path = self.path.split("?", 1)[0]
            if path not in POST_ALLOWED:
                return self.reply(403, f"POST {path} is not allowed; the gate passes inference only "
                                       f"({', '.join(sorted(POST_ALLOWED))}); pull or manage models on the host itself")
            length = self.headers.get("Content-Length") or ""
            if not (length.isascii() and length.isdigit()):
                return self.reply(411, "a numeric Content-Length header is required")
            n = int(length)
            if n == 0 or n > MAX_BODY:
                return self.reply(413 if n else 400, f"the body must be 1 to {MAX_BODY} bytes, got {n}")
            raw = self.rfile.read(n)
            try:
                # UTF-8 only: json.loads also accepts UTF-16 and UTF-32, which Ollama does not
                body = json.loads(raw.decode("utf-8"), object_pairs_hook=unambiguous)
            except (ValueError, RecursionError) as e:
                return self.reply(400, f"the body is not usable JSON: {e}"[:200])
            model = body.get("model") if isinstance(body, dict) else None
            if not isinstance(model, str) or not model:
                return self.reply(400, "the body must be a JSON object with a \"model\" name")
            refusal = self.model_refusal(model)
            if refusal:
                return self.reply(*refusal, model)
            self.forward("POST", path, raw, model)

        def model_refusal(self, model: str) -> tuple[int, str] | None:
            """Fail closed: pass only a name exactly as Ollama's own /api/tags lists a local model.
            Ollama normalizes names (case, spaces, registry prefixes), so anything looser could
            reach a cloud model or a remote alias the exact check never saw."""
            if is_cloud_name(model):
                return 403, "cloud models are refused: a forwarded prompt stays on this machine; pick a local model from /api/tags"
            conn = http.client.HTTPConnection(*upstream, timeout=30)
            try:
                conn.request("GET", "/api/tags")
                resp = conn.getresponse()
                tags = json.loads(resp.read()) if resp.status == 200 else None
            except (OSError, ValueError, RecursionError, http.client.HTTPException):
                tags = None
            finally:
                conn.close()
            models = tags.get("models") if isinstance(tags, dict) else None
            if not isinstance(models, list):
                return 502, "Ollama's model list could not be read; check that the Ollama app is running"
            wanted = {model, model + ":latest"}
            for entry in models:
                if isinstance(entry, dict) and wanted & {entry.get("name"), entry.get("model")}:
                    if entry.get("remote_host") or entry.get("remote_model"):
                        return 403, "this model is served from a remote host: a forwarded prompt stays on this machine"
                    return None
            return 403, "unknown model: use a model name exactly as GET /api/tags lists it"

        def forward(self, method: str, path: str, data: bytes | None, model: str) -> None:
            self.timer.cancel()
            conn = http.client.HTTPConnection(*upstream, timeout=UPSTREAM_TIMEOUT)
            try:
                headers = {"Content-Type": "application/json"} if data is not None else {}
                conn.request(method, path, body=data, headers=headers)
                resp = conn.getresponse()
            except (OSError, http.client.HTTPException) as e:
                conn.close()
                return self.reply(502, f"Ollama is not reachable on {upstream[0]}:{upstream[1]} ({e}); "
                                       "start the Ollama app on this machine", model)
            try:
                self.send_response(resp.status)
                self.send_header("Content-Type", resp.getheader("Content-Type") or "application/json")
                self.send_header("Transfer-Encoding", "chunked")
                self.send_header("Connection", "close")
                self.end_headers()
                while True:
                    chunk = resp.read1(READ)
                    if not chunk:
                        break
                    self.wfile.write(b"%x\r\n%s\r\n" % (len(chunk), chunk))
                    self.wfile.flush()
                self.wfile.write(b"0\r\n\r\n")
                self.note(resp.status, model)
            except (OSError, http.client.HTTPException) as e:  # client gone or stalled, or Ollama broke the stream
                self.note(resp.status, model, f"stream ended early: {e}")
            finally:
                self.close_connection = True
                conn.close()

    return Handler


def make_server(port: int, upstream: tuple[str, int], limit: int = MAX_CONCURRENT) -> GateServer:
    return GateServer(("127.0.0.1", port), make_handler(upstream), limit)


def _stop(signum, frame):
    raise KeyboardInterrupt


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="ollama_gate.py",
        description=__doc__.split("\n\n")[0],
        epilog="example: ollama_gate.py --listen 11500",
    )
    ap.add_argument("--listen", required=True, type=int, metavar="PORT",
                    help="loopback port to listen on (1024-65535); the gate binds 127.0.0.1 only")
    ap.add_argument("--upstream", default="127.0.0.1:11434", metavar="127.0.0.1:PORT",
                    help="Ollama's loopback address (default 127.0.0.1:11434)")
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    a = ap.parse_args(argv)
    try:
        upstream = parse_upstream(a.upstream)
    except ValueError as e:
        ap.error(str(e))
    if not 1024 <= a.listen <= 65535 or a.listen == upstream[1]:
        ap.error(f"--listen must be 1024-65535 and differ from Ollama's port, got {a.listen}")
    try:
        server = make_server(a.listen, upstream)
    except OSError as e:
        print(f"ollama_gate: cannot listen on 127.0.0.1:{a.listen} ({e}); "
              "pick a free port or stop what holds it", file=sys.stderr)
        return 1
    signal.signal(signal.SIGTERM, _stop)
    log(f"listening on 127.0.0.1:{a.listen}, forwarding inference only to {upstream[0]}:{upstream[1]}")
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        log("stopping")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
