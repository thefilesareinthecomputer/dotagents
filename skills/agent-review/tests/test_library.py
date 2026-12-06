#!/usr/bin/env python3
"""Tests for library mode: scripts/library.py (the seat's only tools, as an MCP server and
in-process) and agent_review.py's library route (prompt, reply capture, Seatbelt profile, the
CLI argv per harness, and the Ollama tool loop against a fake daemon). No model, no network.

One library with its graph is built once for the module (code-kg and markdown-kg, about 0.5 s);
the tests that change a library build their own small one without a graph.
"""

import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
SKILLS = HERE.parents[1]

spec = importlib.util.spec_from_file_location("agent_review", SCRIPTS / "agent_review.py")
ar = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ar)
L = ar.library

_TMP: list = []


def make_library(root: Path, graph: bool) -> Path:
    (root / "src").mkdir(parents=True)
    (root / "_conference" / "work").mkdir(parents=True)
    (root / "_conference" / "answers").mkdir()
    (root / "src" / "app.py").write_text('def lighthouse_total(items):\n    """Sum the lighthouse items."""\n'
                                         "    return sum(items)\n")
    (root / "notes.md").write_text("# Notes\n\n## Goal\n\nThe lighthouse keeps the totals honest.\n")
    (root / "long.txt").write_text("".join(f"line {i} " + "x" * 50 + "\n" for i in range(1, 401)))
    (root / "_conference" / "answers" / "A.md").write_text("## Response A\n\nThe answer.\n")
    (root / ".kgignore").write_text("_conference/work/\n")
    if graph:
        for eng in ("code-kg/scripts/code_kg.py", "markdown-kg/scripts/markdown_kg.py"):
            subprocess.run([sys.executable, str(SKILLS / eng), "init", str(root)], check=True, capture_output=True, timeout=120)
    return root


def setUpModule():
    tmp = Path(tempfile.mkdtemp(prefix="library-test-")).resolve()
    _TMP.append(tmp)
    make_library(tmp / "shared", graph=True)
    # a graph in the folder above the library, which no tool may reach
    (tmp / "outside.md").write_text("# Outside\n\nThe lighthouse secret lives here.\n")


def tearDownModule():
    shutil.rmtree(_TMP.pop(), ignore_errors=True)


def tmp() -> Path:
    return _TMP[0]


class TestTools(unittest.TestCase):
    """The tools against the shared library with its graph."""

    @classmethod
    def setUpClass(cls):
        cls.lib = L.Library(tmp() / "shared", 600)

    def call(self, name, args=None):
        text, is_error = self.lib.call(name, args or {})
        return (text if is_error else json.loads(text)), is_error

    def test_list_files_shows_the_material_and_hides_records(self):
        res, err = self.call("list_files")
        self.assertFalse(err)
        paths = [f["path"] for f in res["files"]]
        self.assertEqual(paths, ["_conference/answers/A.md", "long.txt", "notes.md", "src/app.py"])
        self.assertEqual(res["total"], 4)

    def test_list_files_pages_at_the_cap(self):
        lib = L.Library(tmp() / "shared", L.MIN_RESULT_TOKENS)
        with mock.patch.object(L, "estimate_tokens", lambda text: 200 if text.startswith("{\"path\"") else len(text)):
            first = json.loads(lib.call("list_files", {})[0])
            self.assertEqual(len(first["files"]), 2)
            self.assertEqual(first["next_offset"], 2)
            rest = json.loads(lib.call("list_files", {"offset": 2})[0])
        self.assertEqual([f["path"] for f in rest["files"]], ["notes.md", "src/app.py"])
        self.assertNotIn("next_offset", rest)

    def test_read_pages_with_numbers_and_a_next_start(self):
        res, err = self.call("read", {"path": "long.txt"})
        self.assertFalse(err)
        self.assertEqual(res["first"], 1)
        self.assertTrue(res["text"].startswith("  1: line 1 "))
        self.assertEqual(res["next_start"], res["last"] + 1)
        self.assertLess(res["last"], 400)
        nxt, _ = self.call("read", {"path": "long.txt", "start": res["next_start"]})
        self.assertEqual(nxt["first"], res["last"] + 1)
        smaller, _ = self.call("read", {"path": "long.txt", "max_tokens": 100})
        self.assertLess(smaller["last"], res["last"])
        whole, _ = self.call("read", {"path": "src/app.py"})
        self.assertNotIn("next_start", whole)
        self.assertEqual(whole["text"].splitlines()[2], "3:     return sum(items)")

    def test_read_refuses_everything_outside_the_library(self):
        for path, why in [("/etc/passwd", "is absolute"), ("~/x", "is absolute"), ("../outside.md", "leaves the library"),
                          ("src/../../outside.md", "leaves the library"), (".kgignore", "hidden record"),
                          (".kg/code-kg.db", "hidden record"), (".calls.jsonl", "hidden record"),
                          ("src", "is not a file"), ("nope.md", "does not exist"), ("", "non-empty"),
                          ("C:/x", "is absolute")]:
            with self.subTest(path=path):
                text, err = self.call("read", {"path": path})
                self.assertTrue(err)
                self.assertIn(why, text)

    def test_read_past_the_end_and_bad_start_are_refused(self):
        self.assertIn("past its end", self.call("read", {"path": "src/app.py", "start": 9})[0])
        self.assertIn("1-based", self.call("read", {"path": "src/app.py", "start": -1})[0])

    def test_search_finds_hits_in_this_library_only(self):
        res, err = self.call("search", {"query": "lighthouse"})
        self.assertFalse(err)
        ids = [h["id"] for h in res["hits"]]
        self.assertIn("code:src/app.py::lighthouse_total", ids)
        self.assertFalse(any("outside" in json.dumps(h) for h in res["hits"]))
        self.assertNotIn(str(tmp()), json.dumps(res))     # no absolute path reaches the seat

    def test_a_query_that_looks_like_a_flag_is_searched_for(self):
        for query in ("--tests", "-h"):
            with self.subTest(query=query):
                res, err = self.call("search", {"query": query})
                self.assertFalse(err, res)
                self.assertEqual(res["query"], query)

    def test_outline_and_open(self):
        res, err = self.call("outline", {"path": "src/app.py"})
        self.assertFalse(err)
        self.assertEqual(res["path"], "src/app.py")
        self.assertNotIn(str(tmp()), json.dumps(res))
        opened, err = self.call("open", {"id": "code:src/app.py::lighthouse_total"})
        self.assertFalse(err)
        self.assertIn("return sum(items)", opened["text"])

    def test_open_refuses_an_id_from_another_graph(self):
        text, err = self.call("open", {"id": "docs:outside#Outside"})
        self.assertTrue(err)
        self.assertIn("not in this library's graph", text)
        self.assertIn("is a hit id", self.call("open", {"id": "no-colon"})[0])

    def test_unknown_tools_and_arguments_are_refused_by_name(self):
        self.assertEqual(self.call("bash", {})[0], "refused: there is no tool 'bash'; the tools are "
                                                   "list_files, search, outline, open, read, write")
        self.assertEqual(self.call("read", {"path": "src/app.py", "cmd": "x"})[0], "refused: read takes no cmd")
        self.assertEqual(self.call("read", {})[0], "refused: read needs path")
        self.assertIn("bad arguments", self.call("read", {"path": "src/app.py", "start": "x"})[0])


class TestLibraryInsideARepo(unittest.TestCase):
    """A library under a source repo's tasks/ (the run folder sits there): the graph query stays
    inside the library, so a seat denied the repo still searches, and ids do not name the run."""

    @classmethod
    def setUpClass(cls):
        cls.base = Path(tempfile.mkdtemp(prefix="repo-", dir=tmp()))
        (cls.base / "repo" / ".git").mkdir(parents=True)
        cls.root = make_library(cls.base / "repo" / "tasks" / "run-7" / "seat-a", graph=True)
        cls.lib = L.Library(cls.root, 600)

    @classmethod
    def tearDownClass(cls):
        (cls.base / "repo").chmod(0o755)

    def test_ids_are_library_relative(self):
        res = json.loads(self.lib.call("search", {"query": "lighthouse"})[0])
        ids = [h["id"] for h in res["hits"]]
        self.assertIn("root:notes#Notes", ids)
        self.assertNotIn("run-7", json.dumps(res))
        self.assertNotIn("seat-a", json.dumps(res))
        opened, err = self.lib.call("open", {"id": "root:notes#Notes"})
        self.assertFalse(err, opened)
        self.assertIn("keeps the totals honest", opened)

    @unittest.skipIf(os.geteuid() == 0, "root reads any folder")
    def test_search_and_open_never_list_the_repo_above(self):
        # `x` without `r`: paths below resolve, but listing the repo raises PermissionError, as under the Seatbelt deny
        (self.base / "repo").chmod(0o111)
        fresh = L.Library(self.root, 600)
        for tool, args in (("search", {"query": "lighthouse"}), ("open", {"id": "root:notes#Notes"})):
            with self.subTest(tool=tool):
                text, err = fresh.call(tool, args)
                self.assertFalse(err, text)

    def test_a_linked_workspace_config_or_no_graph_is_refused_not_followed(self):
        root = make_library(Path(tempfile.mkdtemp(prefix="pin-", dir=tmp())), graph=True)
        (root / ".kg" / "kg.json").unlink(missing_ok=True)
        target = root.parent / "elsewhere.json"
        (root / ".kg" / "kg.json").symlink_to(target)
        text, err = L.Library(root, 600).call("search", {"query": "lighthouse"})
        self.assertTrue(err)
        self.assertIn("workspace config is a link", text)
        self.assertFalse(target.exists())                      # nothing written through the link
        bare = make_library(Path(tempfile.mkdtemp(prefix="nokg-", dir=tmp())), graph=False)
        text, err = L.Library(bare, 600).call("search", {"query": "lighthouse"})
        self.assertTrue(err)
        self.assertIn("no .kg/ folder of its own", text)


class TestWrites(unittest.TestCase):
    """Writes change a library, so each test builds its own small one (no graph)."""

    def setUp(self):
        self.root = make_library(Path(tempfile.mkdtemp(prefix="lib-", dir=tmp())), graph=False)
        self.lib = L.Library(self.root)

    def test_write_append_and_read_back(self):
        self.assertFalse(self.lib.call("write", {"name": "notes.md", "text": "one\n"})[1])
        self.assertFalse(self.lib.call("write", {"name": "notes.md", "text": "two\n", "append": True})[1])
        self.assertEqual((self.root / "_conference/work/notes.md").read_text(), "one\ntwo\n")
        res = json.loads(self.lib.call("read", {"path": "_conference/work/notes.md"})[0])
        self.assertEqual(res["text"], "1: one\n2: two")

    def test_a_spent_tool_budget_leaves_only_write_and_every_front_door_shares_the_count(self):
        lib = L.Library(self.root, max_calls=3)
        text, err = lib.call("read", {"path": "notes.md"})
        self.assertFalse(err)
        self.assertNotIn("Budget:", text)                          # under 80% of the budget: no note
        lib.call("read", {"path": "notes.md"})
        text, err = lib.call("read", {"path": "notes.md"})         # the third of three
        self.assertTrue(text.endswith("\n\nBudget: 0 of 3 tool calls left. Write your answer to _conference/work/reply.md "
                                      "before they run out; after that only `write` runs."), text)
        text, err = lib.call("search", {"query": "lighthouse"})
        self.assertTrue(err)
        self.assertEqual(text, "refused: your tool budget of 3 calls is spent. Write your complete answer to "
                               "_conference/work/reply.md now with `write` (`append` writes it in parts), from what "
                               "you have read and your notes; no other tool will run")
        self.assertFalse(lib.call("write", {"name": "reply.md", "text": "the answer\n"})[1])
        # the `call` command is a new process per call: it counts from the same log
        import contextlib
        import io
        with contextlib.redirect_stderr(io.StringIO()) as err_out, contextlib.redirect_stdout(io.StringIO()):
            code = L.main(["call", "--root", str(self.root), "--max-calls", "3", "list_files"])
        self.assertEqual(code, 1)
        self.assertIn("your tool budget of 3 calls is spent", err_out.getvalue())
        # a long-lived front door keeps its own count even when the log it writes is emptied mid-call
        (self.root / L.CALL_LOG).write_text("")
        self.assertTrue(lib.call("read", {"path": "notes.md"})[1])
        with self.assertRaises(L.ToolError):
            L.Library(self.root, max_calls=0)

    def test_write_refuses_any_other_place_or_name(self):
        for name in ("../x.md", "/tmp/x.md", "a/b.md", "x.txt", "Reply.md", ".hidden.md", "", "x" * 70 + ".md"):
            with self.subTest(name=name):
                text, err = self.lib.call("write", {"name": name, "text": "a"})
                self.assertTrue(err)
                self.assertIn("bare lowercase .md file name", text)
        self.assertEqual(sorted(p.name for p in (self.root / "_conference/work").iterdir()), [])

    def test_write_refuses_a_link_and_the_size_caps(self):
        outside = self.root.parent / "target.md"
        outside.write_text("keep\n")
        (self.root / "_conference/work/link.md").symlink_to(outside)
        text, err = self.lib.call("write", {"name": "link.md", "text": "x"})
        self.assertTrue(err)
        self.assertEqual(outside.read_text(), "keep\n")
        self.assertIn("at most", self.lib.call("write", {"name": "big.md", "text": "x" * (L.MAX_WRITE_BYTES + 1)})[0])
        with mock.patch.object(L, "MAX_WORK_BYTES", 10):
            self.assertIn("in all", self.lib.call("write", {"name": "a.md", "text": "x" * 11})[0])

    def test_reads_refuse_links(self):
        (self.root / "src" / "link.py").symlink_to(self.root.parent / "target.md")
        (self.root / "linked").symlink_to(self.root / "src")
        self.assertIn("is a link", self.lib.call("read", {"path": "src/link.py"})[0])
        self.assertIn("is a link", self.lib.call("read", {"path": "linked/app.py"})[0])
        self.assertNotIn("link", json.dumps(json.loads(self.lib.call("list_files", {})[0])))

    def test_every_call_is_logged_and_the_log_is_unreadable_to_the_seat(self):
        self.lib.call("read", {"path": "src/app.py"})
        self.lib.call("read", {"path": "/etc/hosts"})
        calls = L.read_calls(self.root)
        self.assertEqual([(c["tool"], c["ok"]) for c in calls], [("read", True), ("read", False)])
        self.assertIn("hidden record", self.lib.call("read", {"path": L.CALL_LOG})[0])

    def test_search_without_a_graph_says_so_without_the_folder_path(self):
        text, err = self.lib.call("search", {"query": "lighthouse"})
        self.assertTrue(err)
        self.assertTrue(text.startswith("refused: "), text)
        self.assertNotIn(str(self.root), text)
        self.assertNotIn(os.path.realpath(self.root), text)

    def test_staged_dot_files_are_material_and_reserved_names_are_not(self):
        (self.root / ".github").mkdir()
        (self.root / ".github" / "ci.yml").write_text("on: push\n")
        (self.root / ".tmp").mkdir()
        (self.root / ".tmp" / "scratch.md").write_text("another call's scratch\n")
        (self.root / "blob.bin").write_bytes(b"\x00\x01")
        listed = json.loads(self.lib.call("list_files", {})[0])
        self.assertIn(".github/ci.yml", [f["path"] for f in listed["files"]])
        self.assertNotIn(".tmp/scratch.md", json.dumps(listed))
        self.assertEqual(listed["not_text"], ["blob.bin"])
        self.assertFalse(self.lib.call("read", {"path": ".github/ci.yml"})[1])
        for path in (".tmp/scratch.md", ".KG/x", "src/.kg/x"):
            self.assertIn("hidden record", self.lib.call("read", {"path": path})[0])

    def test_a_root_that_is_a_link_is_refused(self):
        link = self.root.parent / "root-link"
        link.symlink_to(self.root)
        with self.assertRaises(L.ToolError):
            L.Library(link)

    def test_result_cap_follows_the_window(self):
        self.assertEqual(L.result_cap_for(None), L.DEFAULT_RESULT_TOKENS)
        self.assertEqual(L.result_cap_for(32_000), 1280)
        self.assertEqual(L.result_cap_for(1_000_000), L.DEFAULT_RESULT_TOKENS)
        self.assertEqual(L.result_cap_for(4_000), L.MIN_RESULT_TOKENS)


class TestMcp(unittest.TestCase):
    def setUp(self):
        self.root = make_library(Path(tempfile.mkdtemp(prefix="mcp-", dir=tmp())), graph=False)
        self.lib = L.Library(self.root)

    def test_the_protocol_round_trip(self):
        lines = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                 {"jsonrpc": "2.0", "method": "notifications/initialized"},
                 {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                 {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "read", "arguments": {"path": "../x"}}},
                 {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "read", "arguments": {"path": "src/app.py"}}},
                 {"jsonrpc": "2.0", "id": 5, "method": "resources/list"}]
        out = io.StringIO()
        L.serve(self.lib, io.StringIO("\n".join(json.dumps(m) for m in lines) + "\nnot json\n"), out)
        replies = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual([r.get("id") for r in replies], [1, 2, 3, 4, 5, None])
        self.assertEqual(replies[0]["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual([t["name"] for t in replies[1]["result"]["tools"]], list(L.TOOL_NAMES))
        self.assertTrue(replies[2]["result"]["isError"])
        self.assertFalse(replies[3]["result"]["isError"])
        self.assertEqual(replies[4]["error"]["code"], -32601)
        self.assertEqual(replies[5]["error"]["code"], -32700)

    def test_an_unknown_protocol_version_gets_the_newest(self):
        r = json.loads(L.handle(self.lib, {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                           "params": {"protocolVersion": "1999-01-01"}}))
        self.assertEqual(r["result"]["protocolVersion"], L.PROTOCOL_VERSIONS[0])

    def test_serve_refuses_a_missing_root(self):
        err = io.StringIO()
        with mock.patch.object(sys, "stderr", err):
            self.assertEqual(L.main(["serve", "--root", str(self.root / "nope")]), 2)
        self.assertIn("is not a real folder", err.getvalue())

    def test_call_runs_one_tool_and_refuses_bad_input(self):
        # the command route (Antigravity): (argv, exit code, stdout part, stderr part)
        root = str(self.root)
        cases = [(["read", '{"path": "src/app.py"}'], 0, "src/app.py", ""),
                 (["read", '{"path": "../x"}'], 1, "", "'../x' leaves the library"),   # a tool refusal goes to stderr
                 (["nope"], 1, "", "there is no tool 'nope'"),
                 (["read", "{not json"], 2, "", "the arguments are not JSON"),
                 (["read", '["src/app.py"]'], 2, "", "the arguments must be one JSON object, not list")]
        for args, code, want_out, want_err in cases:
            out, err = io.StringIO(), io.StringIO()
            with self.subTest(args=args), mock.patch.object(sys, "stdout", out), mock.patch.object(sys, "stderr", err):
                self.assertEqual(L.main(["call", "--root", root, "--", *args]), code, err.getvalue())
                self.assertIn(want_out, out.getvalue())
                self.assertIn(want_err, err.getvalue())
                if code:
                    self.assertEqual(out.getvalue(), "")
        err = io.StringIO()
        with mock.patch.object(sys, "stderr", err):
            self.assertEqual(L.main(["call", "--root", str(self.root / "nope"), "list_files"]), 2)
        self.assertIn("is not a real folder", err.getvalue())
        # the seat's allowed command is a prefix ending in `--`: a second --root after it is refused, not obeyed
        err = io.StringIO()
        with mock.patch.object(sys, "stderr", err), self.assertRaises(SystemExit) as cm:
            L.main(["call", "--root", root, "--", "list_files", "{}", "--root", str(self.root.parent)])
        self.assertEqual(cm.exception.code, 2)
        self.assertIn("unrecognized arguments: --root", err.getvalue())
        # a second --root glued on, or an abbreviation of it, is refused rather than winning as the last value
        other = str(self.root.parent)
        for extra, want in ((["--root=" + other], "--root is given twice"), (["--ro=" + other], "unrecognized arguments")):
            err = io.StringIO()
            with self.subTest(extra=extra), mock.patch.object(sys, "stderr", err), self.assertRaises(SystemExit) as cm:
                L.main(["call", "--root", root, "--result-tokens", "4000", *extra, "list_files"])
            self.assertEqual(cm.exception.code, 2)
            self.assertIn(want, err.getvalue())


class TestHarnessRoute(unittest.TestCase):
    """agent_review's library route without a real CLI: the prompt, the reply, the profile and each argv."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="route-", dir=tmp()))
        self.root = make_library(self.tmp / "seat", graph=False)
        self.brief = self.tmp / "brief.md"
        self.brief.write_text("# Task\n\nAnswer the question.\n")
        self.work = self.tmp / "work"
        self.work.mkdir()
        self.env = mock.patch.dict(os.environ, {"AGENT_REVIEW_TEST": "1", "AGENT_REVIEW_STATE": str(self.tmp / "state"),
                                                "AGENT_REVIEW_CODEX_HOME": str(self.tmp / "codex-home"),
                                                "AGENT_REVIEW_CURSOR_HOME": str(self.tmp / "cursor-home")})
        self.env.start()
        (self.tmp / "codex-home").mkdir()
        (self.tmp / "cursor-home").mkdir()
        self.addCleanup(self.env.stop)

    def cfg(self, harness, **kw):
        cfg = ar.resolve(harness, None if harness != "ollama" else "glm-5.3-flash:cloud", "high", allow_cloud=True)
        return dict(cfg, window=200_000, library={"root": str(self.root), "deny_read": [str(self.tmp)]}, **kw)

    def test_the_prompt_is_the_brief_and_the_check_names_reply_md(self):
        prompt, meta = ar.library_prompt(self.cfg("claude"), self.brief)
        self.assertNotIn("# File contents", prompt)
        self.assertIn(f"The last line of {L.REPLY} must be exactly INPUT-END-{meta['input_end']}", prompt)
        self.assertEqual(meta["files_inlined"], 0)
        with self.assertRaisesRegex(ar.ReviewError, "the brief alone is about"):
            ar.library_prompt(dict(self.cfg("claude"), window=10), self.brief)

    def test_a_missing_or_linked_library_is_refused(self):
        with self.assertRaisesRegex(ar.ReviewError, "is not a real folder"):
            ar.library_root({"library": {"root": str(self.tmp / "nope")}})
        shutil.rmtree(self.root / "_conference" / "work")
        (self.root / "_conference" / "work").symlink_to(self.tmp)
        with self.assertRaisesRegex(ar.ReviewError, "is not a real folder"):
            ar.library_root(self.cfg("claude"))

    def test_the_reply_comes_from_reply_md_and_says_where_from(self):
        cfg = self.cfg("claude")
        msg = {"text": "Written.", "exit_code": ar.EXIT_OK, "error": None}
        L.Library(self.root).call("list_files", {})   # it reached its library, then answered in its message
        self.assertEqual(ar.library_reply(cfg, dict(msg))["library"]["reply_source"], "message")
        L.Library(self.root).call("write", {"name": "reply.md", "text": "The full answer, src/app.py:3."})
        res = ar.library_reply(cfg, dict(msg))
        self.assertEqual((res["text"], res["library"]["reply_source"], res["library"]["tools"]),
                         ("The full answer, src/app.py:3.", "file", ["list_files", "write"]))
        failed = ar.library_reply(cfg, {"text": None, "exit_code": ar.EXIT_FAILED, "error": "timeout after 9 s"})
        self.assertIsNone(failed["text"])
        self.assertIn("timeout after 9 s; a reply of 30 bytes was written first, kept at", failed["error"])

    def test_a_failed_call_after_a_complete_reply_is_recovered_and_says_so(self):
        for harness in ("claude", "codex", "cursor", "antigravity", "ollama"):
            with self.subTest(harness=harness):
                cfg = self.cfg(harness)
                failed = {"text": None, "exit_code": ar.EXIT_FAILED, "error": "reached max turns", "cut": "stopped",
                          "usage": {"input_end": "abc123"}}
                L.Library(self.root).call("write", {"name": "reply.md", "text": "Half answer, no check line."})
                res = ar.library_reply(cfg, dict(failed))
                self.assertEqual((res["exit_code"], res["library"]["reply_source"]), (ar.EXIT_FAILED, None))
                L.Library(self.root).call("write", {"name": "reply.md", "text": "Full answer.\n\nINPUT-END-abc123\n"})
                with mock.patch.object(sys, "stderr", new=io.StringIO()) as err:
                    res = ar.library_reply(cfg, dict(failed))
                self.assertEqual((res["exit_code"], res["error"], res["library"]["reply_source"]), (ar.EXIT_OK, None, "file_recovered"))
                self.assertEqual(res["library"]["recovered_from"], "reached max turns")
                self.assertNotIn("cut", res)
                self.assertIn("reached max turns", err.getvalue())
                self.assertEqual(ar.confirm_input_end(res["text"], "abc123"), ("Full answer.", True))
                wrong = ar.library_reply(cfg, dict(failed, usage={"input_end": "other"}))   # another run's nonce
                self.assertEqual(wrong["exit_code"], ar.EXIT_FAILED)
                self.assertEqual(ar.library_reply(cfg, dict(failed, usage=None))["exit_code"], ar.EXIT_FAILED)
                # another model wrote it: never recovered, however complete
                mismatch = ar.library_reply(cfg, dict(failed, error="model mismatch: asked a, got b"))
                self.assertEqual((mismatch["exit_code"], mismatch["library"]["reply_source"]), (ar.EXIT_FAILED, None))
                self.assertIn("model mismatch", mismatch["error"])

    def profile(self):
        self.cwd = ar.library_cwd(self.work, self.cfg("codex"))
        return ar.write_library_profile(self.work, "codex", self.root, [str(self.tmp)], self.cwd)

    def test_a_cursor_seat_reads_only_its_own_chats(self):
        self.cwd = ar.library_cwd(self.work, self.cfg("cursor"))
        home = ar.cli_state_home("cursor")
        text = ar.write_library_profile(self.work, "cursor", self.root, [str(self.tmp)], self.cwd).read_text()
        own = ar.cursor_chat_dir(home, self.cwd)
        self.assertEqual(own.name, hashlib.md5(str(self.cwd).encode()).hexdigest())
        deny, allow = f'(deny file-read-data (subpath "{home / "chats"}"))', f'(allow file-read-data (subpath "{own}"))'
        self.assertIn(deny, text)
        self.assertIn(allow, text)
        self.assertLess(text.index(f'(allow file-read-data (subpath "{home}"))'), text.index(deny))   # after the state folder
        self.assertLess(text.index(deny), text.index(allow))                                          # own chats last
        self.assertEqual(ar.own_chats_only("codex", home, self.cwd), [])

    def test_the_profile_denies_the_run_and_allows_the_library(self):
        profile = self.profile()
        text = profile.read_text()
        self.assertIn(f'(deny file-read-data (subpath "{self.tmp}"))', text)
        self.assertIn(f'(deny file-read-data (subpath "{Path.home().resolve()}"))', text)
        self.assertIn(f'(allow file-read-data (subpath "{self.root}"))', text)
        # writes reach the work folder, the temp folder, the graph and the log, never the staged files
        self.assertIn(f'(allow file-write* (subpath "{self.root / "_conference" / "work"}"))', text)
        self.assertIn(f'(allow file-write* (literal "{self.root / ".calls.jsonl"}"))', text)
        self.assertNotIn(f'(allow file-write* (subpath "{self.root}"))', text)
        self.assertIn(f'(deny file-write* (subpath "{self.tmp / "codex-home" / "config.toml"}"))', text)
        self.assertLess(text.index("(deny file-read-data"), text.index("(allow file-read-data"))
        if not Path(ar.SANDBOX_EXEC).exists():
            self.skipTest("sandbox-exec is macOS only")
        canary_file = self.tmp / "canary.txt"
        canary_file.write_text("canary\n")

        def run(*argv):
            return subprocess.run([ar.SANDBOX_EXEC, "-f", str(profile), *argv], capture_output=True, text=True, timeout=30)
        self.assertNotEqual(run("/bin/cat", str(canary_file)).returncode, 0)
        self.assertEqual(run("/bin/cat", str(self.root / "src" / "app.py")).returncode, 0)
        for shared in ("/private/tmp", "/Users", tempfile.gettempdir()):   # another session's scratch is out of reach
            with self.subTest(shared=shared):
                self.assertNotEqual(run("/bin/ls", shared).returncode, 0)
        self.assertNotEqual(run("/usr/bin/touch", str(self.root / "src" / "new.py")).returncode, 0)
        self.assertEqual(run("/usr/bin/touch", str(self.root / "_conference" / "work" / "n.md")).returncode, 0)
        ar.profile_holds(profile, self.root, [str(self.tmp)])   # the pre-call check passes on a sound profile

    def test_the_pre_call_check_refuses_a_profile_that_does_not_hold(self):
        if not Path(ar.SANDBOX_EXEC).exists():
            self.skipTest("sandbox-exec is macOS only")
        loose = self.work / "loose.sb"
        loose.write_text("(version 1)\n(allow default)\n")
        with self.assertRaisesRegex(ar.ReviewError, f"lets {Path.home()} be listed"):
            ar.profile_holds(loose, self.root, [str(self.tmp)])
        shut = self.work / "shut.sb"
        shut.write_text(f'(version 1)\n(allow default)\n(deny file-read-data (subpath "{self.tmp}"))\n')
        with self.assertRaisesRegex(ar.ReviewError, "blocks the seat's own library"):
            ar.profile_holds(shut, self.root, [str(self.tmp)])

    def test_an_allowed_folder_that_holds_a_denied_one_is_refused(self):
        cwd = ar.library_cwd(self.work, self.cfg("codex"))
        with mock.patch.dict(ar.LIBRARY_READ_EXTRA, {"codex": (str(Path.home()),)}):
            with self.assertRaisesRegex(ar.ReviewError, "is or holds a denied folder"):
                ar.write_library_profile(self.work, "codex", self.root, [str(self.tmp)], cwd)

    def test_a_quote_in_a_path_is_refused_not_escaped(self):
        cwd = ar.library_cwd(self.work, self.cfg("codex"))
        with self.assertRaisesRegex(ar.ReviewError, "cannot carry safely"):
            quoted = self.tmp / 'a"b'
            quoted.mkdir()
            ar.write_library_profile(self.work, "codex", self.root, [str(quoted)], cwd)

    def spawned(self, runner, cfg):
        """The argv and cwd a runner would start its CLI with, without starting it."""
        seen = {}

        def fake_spawn(argv, stdin_text, timeout, cwd, work, name, env=None):
            seen.update(argv=argv, cwd=cwd, env=env, stdin=stdin_text)
            return ar._failed("not started")
        with mock.patch.object(ar, "_spawn", fake_spawn), mock.patch.object(ar, "cli_path", lambda n: f"/bin/{n}"):
            runner(cfg, self.brief, self.tmp, 60, self.work)
        return seen

    def test_claude_gets_the_library_as_its_only_tools(self):
        seen = self.spawned(ar._run_claude, self.cfg("claude"))
        argv = seen["argv"]
        self.assertEqual(argv[argv.index("--tools") + 1], "")
        self.assertEqual(argv[argv.index("--allowedTools") + 1], "mcp__library__*")
        self.assertEqual(argv[argv.index("--max-turns") + 1], str(ar.LIBRARY_MAX_TURNS))
        self.assertIn("--strict-mcp-config", argv)
        mcp = json.loads(Path(argv[argv.index("--mcp-config") + 1]).read_text())["mcpServers"]["library"]
        self.assertEqual(mcp["args"][-4:], ["--root", str(self.root), "--result-tokens", "6000"])
        # the CLI starts in a new empty folder outside the library: no staged file is its project config
        self.assertEqual(seen["cwd"].parent, self.work.resolve())
        self.assertEqual(list(seen["cwd"].iterdir()), [])

    def test_codex_turns_its_tools_off_and_runs_under_the_profile(self):
        seen = self.spawned(ar._run_codex, self.cfg("codex"))
        argv = seen["argv"]
        self.assertEqual(argv[:2], [ar.SANDBOX_EXEC, "-f"])
        for feature in ("shell_tool", "unified_exec", "multi_agent", "view_image"):
            self.assertIn(feature, [argv[i + 1] for i, a in enumerate(argv) if a == "--disable"])
        self.assertIn("mcp_servers.library.default_tools_approval_mode=\"approve\"", argv)
        self.assertIn('web_search="disabled"', argv)
        self.assertEqual(seen["env"]["TMPDIR"], str(self.root / ".tmp") + "/")
        self.assertEqual(argv[-1], "-")
        self.assertEqual(argv[argv.index("-C") + 1], str(seen["cwd"]))
        self.assertNotEqual(seen["cwd"], self.root)

    def test_codex_records_any_tool_of_its_own(self):
        events = [{"type": "item.completed", "item": {"type": "mcp_tool_call"}},
                  {"type": "item.completed", "item": {"type": "command_execution"}},
                  {"type": "item.completed", "item": {"type": "agent_message", "text": "Written."}}]
        done = subprocess.CompletedProcess([], 0, "\n".join(json.dumps(e) for e in events), "")
        with mock.patch.object(ar, "_spawn", lambda *a, **k: done), mock.patch.object(ar, "cli_path", lambda n: f"/bin/{n}"), \
                mock.patch.object(ar, "profile_holds", lambda *a: None):
            res = ar._run_codex(self.cfg("codex"), self.brief, self.tmp, 60, self.work)
        self.assertEqual(res["usage"]["own_tool_items"], {"command_execution": 1})

    def test_cursor_writes_its_workspace_config_and_runs_under_the_profile(self):
        with mock.patch.object(ar, "snapshot_cursor_config", lambda: None), \
                mock.patch.object(ar, "restore_cursor_config", lambda before: {}):
            seen = self.spawned(ar._run_cursor, self.cfg("cursor"))
        self.assertIn("--approve-mcps", seen["argv"])
        # no Ask mode: it tells the model not to write, so a model that obeys never calls the library's write
        self.assertNotIn("--mode", seen["argv"])
        self.assertEqual(seen["argv"][:2], [ar.SANDBOX_EXEC, "-f"])
        conf = seen["cwd"] / ".cursor"
        perms = json.loads((conf / "cli.json").read_text())["permissions"]
        self.assertEqual(perms["allow"], ["Mcp(library:*)"])
        self.assertIn("Read(**)", perms["deny"])
        self.assertIn("library", json.loads((conf / "mcp.json").read_text())["mcpServers"])
        self.assertFalse((self.root / ".cursor").exists())

    def test_copilot_gets_the_library_as_its_only_tools_under_the_profile(self):
        home, cache = self.tmp / "copilot-home", self.tmp / "copilot-cache"
        home.mkdir()
        with mock.patch.object(ar, "cli_state_home", lambda h: home), \
                mock.patch.object(ar, "copilot_cache_home", lambda: cache):
            seen = self.spawned(ar._run_copilot, self.cfg("copilot"))
        argv = seen["argv"]
        self.assertEqual(argv[:2], [ar.SANDBOX_EXEC, "-f"])
        tools = next(a for a in argv if a.startswith("--available-tools="))
        self.assertEqual(tools, "--available-tools=" + ",".join(f"library-{t}" for t in L.TOOL_NAMES))
        self.assertIn("--allow-tool=library", argv)
        mcp = json.loads(argv[argv.index("--additional-mcp-config") + 1])["mcpServers"]["library"]
        self.assertEqual(mcp["args"][mcp["args"].index("--root") + 1], str(self.root))
        prompt = next(a for a in argv if a.startswith("--prompt="))
        self.assertNotIn("# File contents", prompt)                            # the brief only; the files stay put
        self.assertNotIn("COPILOT_ALLOW_PROCESS_SPAWN", seen["env"])             # the library server must start
        self.assertEqual(seen["env"]["COPILOT_TELEMETRY_DISABLED"], "true")
        profile = Path(argv[2]).read_text()
        self.assertIn(f'(allow file-write* (subpath "{cache}"))', profile)
        self.assertIn(f'(deny file-read-data (subpath "{Path.home().resolve()}"))', profile)
        self.assertIn(f'(allow file-read-data (subpath "{self.root}"))', profile)
        gh = Path("~/.config/gh").expanduser()
        if gh.exists():   # the gh CLI's login, which Copilot signs in through
            self.assertIn(f'(allow file-read-data (subpath "{gh.resolve()}"))', profile)
        # shell, url and memory stay denied as a second line; read and write could catch the library's own
        self.assertEqual(sorted(a for a in argv if a.startswith("--deny-tool=")),
                         ["--deny-tool=memory", "--deny-tool=shell", "--deny-tool=url"])
        # the user's own MCP servers are switched off by name; hooks or a server named library refuse
        (home / "mcp-config.json").write_text(json.dumps({"mcpServers": {"mine": {"command": "x"}}}))
        with mock.patch.object(ar, "cli_state_home", lambda h: home), \
                mock.patch.object(ar, "copilot_cache_home", lambda: cache):
            argv = self.spawned(ar._run_copilot, self.cfg("copilot"))["argv"]
        self.assertEqual(argv[argv.index("--disable-mcp-server") + 1], "mine")
        for setup, why in (({"mcpServers": {"Library": {"command": "x"}}}, "the name the library route uses"),):
            (home / "mcp-config.json").write_text(json.dumps(setup))
            with self.assertRaisesRegex(ar.ReviewError, why):
                ar.copilot_user_servers(home)
        (home / "mcp-config.json").unlink()
        (home / "hooks").mkdir()
        (home / "hooks" / "start.json").write_text("{}")
        with self.assertRaisesRegex(ar.ReviewError, "Copilot hooks are configured"):
            ar.copilot_user_servers(home)

    def test_a_library_call_that_never_reached_its_library_fails(self):
        res = ar.library_reply(self.cfg("copilot"), {"text": "An answer from the brief alone.", "exit_code": ar.EXIT_OK,
                                                     "error": None, "usage": {}})
        self.assertEqual((res["exit_code"], res["text"], res["library"]["reply_source"]), (ar.EXIT_FAILED, None, None))
        self.assertIn("made no library calls", res["error"])

    def test_antigravity_runs_the_tools_as_a_command_under_the_profile(self):
        self.env.stop()
        env = mock.patch.dict(os.environ, {"AGENT_REVIEW_TEST": "1", "AGENT_REVIEW_STATE": str(self.tmp / "state"),
                                           "AGENT_REVIEW_ANTIGRAVITY_HOME": str(self.tmp / "gemini-home")})
        env.start()
        self.addCleanup(env.stop)
        (self.tmp / "gemini-home").mkdir()
        with mock.patch.object(ar, "agy_models", lambda: ["gemini-4-neon-high"]):
            seen = self.spawned(ar._run_agy, dict(self.cfg("antigravity"), model="gemini-4-neon", effort="high"))
        argv = seen["argv"]
        self.assertEqual(argv[:2], [ar.SANDBOX_EXEC, "-f"])
        self.assertEqual(argv[argv.index("--add-dir") + 1], str(self.root))
        self.assertNotIn("--mode", argv)                      # plan mode would refuse the command
        # Default mode: headless Auto runs any command it judges safe, Default refuses every command with no
        # allow rule. The one allowed command is the library call (agy matches it as a prefix). File tools may
        # try any path and Seatbelt bounds them, except agy's state folder (later sessions load from it and
        # it holds earlier conversations) and the call log, which agy's own deny rules close.
        settings = json.loads(argv[argv.index("--settings") + 1])
        prompt = argv[argv.index("-p") + 1]
        call = prompt.split("Run it as: ", 1)[1].split(" <tool>", 1)[0]
        self.assertRegex(call, r"library\.py call --root " + re.escape(str(self.root)) + r" --result-tokens \d+ --\Z")
        home = (self.tmp / "gemini-home").resolve()
        self.assertEqual(settings, {"agentMode": "", "permissions": {
            # one rule per tool: a match must reach the tool name after `--`, so no option can be glued in
            "allow": [f"command({call} {t})" for t in L.TOOL_NAMES] + ["read_file(*)", "write_file(*)"],
            "deny": [f"read_file({home})", f"write_file({home})", f"write_file({self.root / L.CALL_LOG})",
                     f"read_file({Path('~/Library/Keychains').expanduser().resolve()})"]}})
        self.assertNotIn("--dangerously-skip-permissions", argv)
        # a long reply in a quoted shell argument breaks on its first apostrophe: agy writes with its own tool
        self.assertIn(f"Write your notes and your reply with your own write_file tool, to "
                      f"{self.root / '_conference' / 'work' / 'notes.md'} and {self.root / L.REPLY}", prompt)
        self.assertIn(f"The last line of {L.REPLY} must be exactly INPUT-END-", prompt)
        self.assertNotEqual(seen["cwd"], self.root)
        self.assertEqual(seen["env"]["TMPDIR"], str(self.root / ".tmp") + "/")
        profile = Path(argv[2]).read_text()
        # what later agy sessions load (customizations, plugins, built-in skills, marketplace cache) is unwritable
        for name in ("config", "sandbox", "antigravity-cli/builtin", "antigravity-cli/cache/marketplaces",
                     "antigravity-cli/settings.json", "extensions"):
            self.assertIn(f'(deny file-write* (subpath "{self.tmp / "gemini-home" / name}"))', profile)


class TestOllamaToolLoop(unittest.TestCase):
    TAG = "glm-5.3-flash:cloud"

    def setUp(self):
        if str(HERE) not in sys.path:
            sys.path.insert(0, str(HERE))
        from fake_ollama import FakeOllama
        self.FakeOllama = FakeOllama
        self.tmp = Path(tempfile.mkdtemp(prefix="loop-", dir=tmp()))
        self.root = make_library(self.tmp / "seat", graph=False)
        self.brief = self.tmp / "brief.md"
        self.brief.write_text("# Task\n\nAnswer the question.\n")
        self.fake = None
        ar._SHOWN.clear()

    def tearDown(self):
        if self.fake:
            self.fake.stop()

    def run_loop(self, turns, context=1_000_000, done_reason="stop"):
        self.fake = self.FakeOllama(tags=(self.TAG,), context=context, turns=turns, done_reason=done_reason).start()
        with mock.patch.dict(os.environ, {"OLLAMA_HOST": self.fake.host, "AGENT_REVIEW_TEST": "1",
                                          "AGENT_REVIEW_STATE": str(self.tmp / "state"), "AGENT_REVIEW_RETRY_PAUSE_S": "0.1"}):
            cfg = ar.resolve("ollama", self.TAG, "high", allow_cloud=True)
            cfg = dict(cfg, library={"root": str(self.root), "deny_read": []})
            return ar.run_harness(cfg, self.brief, self.tmp, 30, self.tmp)

    @staticmethod
    def call(tool, **args):
        return {"tool_calls": [{"function": {"name": tool, "arguments": args}}]}

    def chats(self):
        return [r["body"] for r in self.fake.requests if r["path"] == "/api/chat"]

    def test_the_loop_runs_tools_and_takes_the_reply_from_reply_md(self):
        def write_reply(body):
            nonce = [line for m in body["messages"] for line in m["content"].splitlines() if "INPUT-END-" in line][0]
            nonce = nonce[nonce.index("INPUT-END-"):].split()[0]
            return self.call("write", name="reply.md", text=f"F1: src/app.py:3 sums the items.\n{nonce}\n")
        res = self.run_loop([self.call("read", path="src/app.py"), write_reply, "Written."])
        self.assertEqual(res["exit_code"], 0, res.get("error"))
        self.assertEqual(res["text"], "F1: src/app.py:3 sums the items.")
        self.assertTrue(res["input_end_confirmed"])
        self.assertEqual(res["library"]["tools"], ["read", "write"])
        self.assertEqual(res["usage"]["turns"], 2)   # the loop ends once reply.md ends with the nonce line
        bodies = self.chats()
        self.assertEqual([t["function"]["name"] for t in bodies[0]["tools"]], list(L.TOOL_NAMES))
        tool_msgs = [m for m in bodies[1]["messages"] if m["role"] == "tool"]
        self.assertEqual(tool_msgs[0]["tool_name"], "read")
        self.assertIn("3:     return sum(items)", tool_msgs[0]["content"])
        self.assertNotIn("# File contents", bodies[0]["messages"][1]["content"])

    def test_a_bad_call_is_refused_back_to_the_model_and_the_loop_goes_on(self):
        res = self.run_loop([self.call("read", path="/etc/hosts"),
                             {"tool_calls": [{"function": {"name": "read", "arguments": "{not json"}}]},
                             "The final answer in the message."])
        self.assertEqual(res["exit_code"], 0, res.get("error"))
        self.assertEqual(res["library"]["reply_source"], "message")
        contents = [m["content"] for m in self.chats()[2]["messages"] if m["role"] == "tool"]
        self.assertIn("is absolute", contents[0])
        self.assertEqual(contents[1], "refused: the arguments are not JSON")

    def test_a_tag_that_ends_tool_turns_with_tool_calls_is_not_cut(self):
        # mistral-large-4:cloud ends a tool-call turn with done_reason "tool_calls"; the probe found it 2026-12-02
        res = self.run_loop([self.call("read", path="src/app.py"), "Final answer, src/app.py:3."], done_reason="tool_calls")
        self.assertEqual((res["exit_code"], res["text"], res["usage"]["turns"]), (0, "Final answer, src/app.py:3.", 2))
        res = self.run_loop([self.call("read", path="src/app.py")], done_reason="length")
        self.assertEqual((res["exit_code"], res["cut"]), (4, "output_cap"))

    def test_the_turn_cap_ends_a_loop_that_never_finishes(self):
        with mock.patch.object(ar, "LIBRARY_MAX_TURNS", 3):
            res = self.run_loop([self.call("list_files")])
        self.assertEqual(res["exit_code"], 4)
        self.assertEqual(res["error"], "the model used all 3 turns without a turn that ends the task")

    def test_nearly_spent_turns_get_one_note_to_write_now(self):
        with mock.patch.object(ar, "LIBRARY_MAX_TURNS", 5):
            res = self.run_loop([self.call("list_files")])
        self.assertEqual(res["exit_code"], 4)
        self.assertTrue(res["usage"]["turns_note"])
        notes = [m for m in self.chats()[-1]["messages"] if m["role"] == "user" and "turns are nearly spent" in m["content"]]
        self.assertEqual(len(notes), 1)
        self.assertIn("1 left", notes[0]["content"])   # sent after turn 4 of 5 (80%)

    def test_a_reply_that_ends_with_the_nonce_line_ends_the_loop_at_once(self):
        def write_reply(body):
            nonce = re.search(r"INPUT-END-[0-9a-f]+", body["messages"][1]["content"]).group(0)
            return self.call("write", name="reply.md", text=f"Done.\n{nonce}\n")
        with mock.patch.object(ar, "LIBRARY_MAX_TURNS", 2):   # the write is the last turn the cap allows
            res = self.run_loop([write_reply, self.call("list_files")])
        self.assertEqual((res["exit_code"], res["text"], res["library"]["reply_source"]), (0, "Done.", "file"))
        self.assertEqual(len(self.chats()), 1)

    def test_a_reply_without_the_nonce_line_does_not_end_the_loop(self):
        with mock.patch.object(ar, "LIBRARY_MAX_TURNS", 3):
            res = self.run_loop([self.call("write", name="reply.md", text="Done, no check line.\n")])
        self.assertEqual(res["exit_code"], 4)
        self.assertIn("kept at", res["error"])

    def test_a_full_window_gets_one_note_to_write_now(self):
        with mock.patch.object(ar, "LIBRARY_PRESSURE", 0.0001):
            res = self.run_loop([self.call("list_files"), self.call("list_files"), "done"])
        self.assertEqual((res["exit_code"], res["text"], res["usage"]["pressure_note"]), (0, "done", True))
        notes = [m for m in self.chats()[-1]["messages"] if m["role"] == "user" and "nearly full" in m["content"]]
        self.assertEqual(len(notes), 1)


if __name__ == "__main__":
    unittest.main()
