"""Tests for ollama_gate.py: one fake Ollama and one gate, both in-process on ephemeral ports."""

from __future__ import annotations

import http.client
import io
import json
import socket
import subprocess
import sys
import threading
import time
import unittest
from contextlib import redirect_stderr
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "sources"))
import ollama_gate  # noqa: E402

STREAM = [b'{"message":{"content":"a"}}\n', b'{"message":{"content":"b"}}\n', b'{"done":true}\n']
TAGS = {"models": [{"name": "small:1b", "model": "small:1b"},
                   {"name": "alias:latest", "model": "alias:latest", "remote_host": "https://example.org"}]}


class FakeOllama(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    seen: list = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        FakeOllama.seen.append((self.command, self.path, b""))
        out = json.dumps(TAGS).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        FakeOllama.seen.append((self.command, self.path, body))
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        for part in STREAM:
            self.wfile.write(b"%x\r\n%s\r\n" % (len(part), part))
            self.wfile.flush()
        self.wfile.write(b"0\r\n\r\n")

    do_DELETE = do_GET


def start(server):
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    return server


def stop(server):
    server.shutdown()
    server.server_close()


def call(port, method, path, body=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    data = json.dumps(body).encode() if isinstance(body, dict) else body
    conn.request(method, path, body=data, headers=headers or {})
    resp = conn.getresponse()
    out = resp.read()
    conn.close()
    return resp.status, out


class GateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stderr = io.StringIO()
        cls._redirect = redirect_stderr(cls.stderr)
        cls._redirect.__enter__()
        cls.upstream = start(ThreadingHTTPServer(("127.0.0.1", 0), FakeOllama))
        cls.up = ("127.0.0.1", cls.upstream.server_address[1])
        cls.gate = start(ollama_gate.make_server(0, cls.up))
        cls.port = cls.gate.server_address[1]

    @classmethod
    def tearDownClass(cls):
        stop(cls.gate)
        stop(cls.upstream)
        cls._redirect.__exit__(None, None, None)

    def setUp(self):
        FakeOllama.seen.clear()

    def posts(self):
        return [s for s in FakeOllama.seen if s[0] == "POST"]

    def test_listing_passes_through(self):
        status, out = call(self.port, "GET", "/api/tags")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(out)["models"][0]["name"], "small:1b")

    def test_chat_streams_every_chunk_and_forwards_the_body_unchanged(self):
        raw = b'{"model": "small:1b", "messages": [{"role": "user", "content": "hi"}]}'
        status, out = call(self.port, "POST", "/api/chat", raw)
        self.assertEqual((status, out), (200, b"".join(STREAM)))
        self.assertEqual(self.posts(), [("POST", "/api/chat", raw)])

    def test_model_management_never_reaches_ollama(self):
        cases = [("POST", "/api/pull"), ("POST", "/api/push"), ("POST", "/api/create"), ("POST", "/api/copy"),
                 ("POST", "/api/generate"), ("POST", "/api/blobs/sha256:abc"), ("DELETE", "/api/delete"),
                 ("GET", "/api/show"), ("PUT", "/api/chat"), ("GET", "/"), ("POST", "//api/pull"),
                 ("POST", "/api/chat/../pull"), ("POST", "/api/%70ull")]
        for method, path in cases:
            with self.subTest(method=method, path=path):
                status, out = call(self.port, method, path, {"model": "small:1b"})
                self.assertEqual(status, 403)
                self.assertIn("not allowed", json.loads(out)["error"])
        self.assertEqual(FakeOllama.seen, [])

    def test_remote_models_are_refused_by_name_and_by_listing(self):
        cases = [("big:cloud", "cloud models are refused"), ("qwen-x:397b-cloud", "cloud models are refused"),
                 ("Mixed:CLOUD", "cloud models are refused"), ("alias", "served from a remote host"),
                 (" big:cloud ", "unknown model"), ("ALIAS", "unknown model"), ("SMALL:1B", "unknown model"),
                 ("registry.ollama.ai/library/alias", "unknown model"), ("small:1b ", "unknown model"),
                 ("never-pulled:7b", "unknown model")]
        for model, why in cases:
            with self.subTest(model=model):
                status, out = call(self.port, "POST", "/api/chat", {"model": model})
                self.assertEqual(status, 403)
                self.assertIn(why, json.loads(out)["error"])
        self.assertEqual(self.posts(), [])

    def test_keys_that_differ_only_in_case_are_refused(self):
        for raw in (b'{"model": "small:1b", "Model": "big:cloud"}', b'{"model": "a", "model": "b"}',
                    b'{"model": "small:1b", "options": {"num_ctx": 1, "NUM_CTX": 2}}'):
            with self.subTest(raw=raw):
                status, out = call(self.port, "POST", "/api/chat", raw)
                self.assertEqual(status, 400)
                self.assertIn("differ only in case", json.loads(out)["error"])
        self.assertEqual(FakeOllama.seen, [])

    def test_browser_requests_and_foreign_hosts_are_refused(self):
        for headers in ({"Origin": "http://example.org"}, {"Sec-Fetch-Site": "cross-site"},
                        {"Host": "attacker.example:80"}, {"Host": "localhost:80@attacker.example"},
                        {"Host": "localhost.attacker.example"}):
            with self.subTest(headers=headers):
                status, _ = call(self.port, "GET", "/api/tags", headers=headers)
                self.assertEqual(status, 403)
        self.assertEqual(FakeOllama.seen, [])

    def test_bad_bodies_are_refused_with_the_reason(self):
        cases = [(b"not json", 400, "not usable JSON"), (b"[1]", 400, "model"), (b'{"model": ""}', 400, "model"),
                 (b"[" * 100000, 400, "not usable JSON"),
                 ('{"model": "small:1b"}'.encode("utf-16"), 400, "not usable JSON")]
        for raw, code, word in cases:
            with self.subTest(raw=raw[:20]):
                status, out = call(self.port, "POST", "/api/chat", raw)
                self.assertEqual(status, code)
                self.assertIn(word, json.loads(out)["error"])
        for length, code in ((str(ollama_gate.MAX_BODY + 1), 413), ("²", 411)):
            with self.subTest(length=length):
                s = socket.create_connection(("127.0.0.1", self.port), timeout=10)
                s.sendall(f"POST /api/chat HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: {length}\r\n\r\n".encode())
                self.assertIn(f" {code} ".encode(), s.recv(4096))
                s.close()
        self.assertEqual(FakeOllama.seen, [])

    def logged_with(self, text: str, deadline_s: float = 5.0) -> str:
        """The gate's log once it holds `text`: a streamed reply is logged after its last chunk
        is written, so the client can finish reading first. Waits on the log, with a deadline."""
        end = time.monotonic() + deadline_s
        while text not in self.stderr.getvalue() and time.monotonic() < end:
            time.sleep(0.01)
        return self.stderr.getvalue()

    def test_log_names_the_request_escaped_and_never_its_content(self):
        call(self.port, "POST", "/api/chat", {"model": "small:1b", "messages": [{"role": "user", "content": "SECRET-X"}]})
        call(self.port, "POST", "/api/chat", {"model": "x\nollama_gate: forged\x1b[2J:cloud"})
        logged = self.logged_with("POST /api/chat 200 small:1b")
        self.assertIn("POST /api/chat 200 small:1b", logged)
        self.assertNotIn("SECRET-X", logged)
        self.assertNotIn("\nollama_gate: forged", logged)
        self.assertNotIn("\x1b", logged)
        self.assertIn("x\\nollama_gate: forged\\x1b[2J:cloud", logged)

    def test_requests_the_http_parser_refuses_are_logged(self):
        s = socket.create_connection(("127.0.0.1", self.port), timeout=10)
        s.sendall(b"TRACE /api/tags HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
        self.assertIn(b" 501 ", s.recv(4096))
        s.close()
        self.assertIn("refused by the HTTP parser", self.logged_with("refused by the HTTP parser"))


class LimitsTest(unittest.TestCase):
    """Servers of their own: a one-slot gate, a short deadline and a gate with no Ollama behind it."""

    @classmethod
    def setUpClass(cls):
        cls._redirect = redirect_stderr(io.StringIO())
        cls._redirect.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls._redirect.__exit__(None, None, None)

    def test_requests_beyond_the_limit_get_a_503_at_once(self):
        gate = start(ollama_gate.make_server(0, ("127.0.0.1", 1), limit=1))
        held = socket.create_connection(("127.0.0.1", gate.server_address[1]), timeout=10)
        try:
            held.sendall(b"GET /api/tags HTTP/1.1\r\n")  # a stalled client holding the only slot
            status, out = call(gate.server_address[1], "GET", "/api/version")
            self.assertEqual(status, 503)
            self.assertIn("busy", json.loads(out)["error"])
        finally:
            held.close()
            stop(gate)

    def test_a_stalled_client_is_cut_off_at_the_deadline(self):
        saved = ollama_gate.REQUEST_DEADLINE
        ollama_gate.REQUEST_DEADLINE = 0.3
        gate = start(ollama_gate.make_server(0, ("127.0.0.1", 1)))
        try:
            s = socket.create_connection(("127.0.0.1", gate.server_address[1]), timeout=10)
            s.sendall(b"POST /api/chat HTTP/1.1\r\n")
            self.assertEqual(s.recv(4096), b"")  # closed by the gate well before the 10 s socket timeout
            s.close()
        finally:
            ollama_gate.REQUEST_DEADLINE = saved
            stop(gate)

    def test_an_unreadable_model_list_refuses_the_request(self):
        replies = [(500, b'{"error": "boom"}'), (200, b'{"models": "abc"}'), (200, b'{"models": null}'),
                   (200, b"[1, 2]"), (200, b"not json"), (None, b"NOT HTTP AT ALL\r\n\r\n")]

        class Broken(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            reply = replies[0]

            def log_message(self, *a):
                pass

            def do_GET(self):
                status, out = Broken.reply
                if status is None:  # a broken status line: http.client raises BadStatusLine
                    self.wfile.write(out)
                    self.close_connection = True
                    return
                self.send_response(status)
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            def do_POST(self):
                raise AssertionError("a chat must not be forwarded when the model list is unreadable")

        upstream = start(ThreadingHTTPServer(("127.0.0.1", 0), Broken))
        gate = start(ollama_gate.make_server(0, ("127.0.0.1", upstream.server_address[1])))
        try:
            for reply in replies:
                with self.subTest(reply=reply):
                    Broken.reply = reply
                    status, out = call(gate.server_address[1], "POST", "/api/chat", {"model": "small:1b"})
                    self.assertEqual(status, 502)
                    self.assertIn("model list could not be read", json.loads(out)["error"])
        finally:
            stop(gate)
            stop(upstream)

    def test_ollama_down_is_a_502_that_says_what_to_do(self):
        gate = start(ollama_gate.make_server(0, ("127.0.0.1", 1)))
        try:
            for method, path, body in (("GET", "/api/tags", None), ("POST", "/api/chat", {"model": "small:1b"})):
                with self.subTest(path=path):
                    status, out = call(gate.server_address[1], method, path, body)
                    self.assertEqual(status, 502)
                    self.assertRegex(json.loads(out)["error"], "start the Ollama app|Ollama app is running")
        finally:
            stop(gate)


class CliTest(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(HERE.parent / "sources" / "ollama_gate.py"), *args],
                              capture_output=True, text=True, timeout=20)

    def test_usage_errors_exit_2_with_the_reason(self):
        for args, word in ((["--listen", "11500", "--upstream", "192.0.2.1:11434"], "--upstream"),
                           (["--listen", "80"], "--listen"), (["--listen", "11434"], "--listen")):
            with self.subTest(args=args):
                r = self.run_cli(*args)
                self.assertEqual(r.returncode, 2)
                self.assertIn(word, r.stderr)

    def test_help_and_version(self):
        r = self.run_cli("--help")
        self.assertEqual(r.returncode, 0)
        self.assertIn("example:", r.stdout)
        self.assertIn(ollama_gate.__version__, self.run_cli("--version").stdout)


if __name__ == "__main__":
    unittest.main()
