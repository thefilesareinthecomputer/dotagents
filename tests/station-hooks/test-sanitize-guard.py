#!/usr/bin/env python3
"""Tests for sanitize_guard.py, the outbound sanitize gate.
Target: the repo's hooks/claude-code/sanitize_guard.py, staged as a station holds it (tests/hook_stage.py), by default; HOOK_UNDER_TEST points the run at a
station copy such as ~/.claude/hooks/sanitize_guard.py.
Run: python3 tests/station-hooks/test-sanitize-guard.py   (or via unittest discover)

Contract: a search query, a fetched URL or a researcher brief holding a station term, a
secret, an email, a phone number, a private host name or a MAC address is refused, as is a
query or URL holding a home path;
`deny` in a subagent, `ask` in the main session; the reason never repeats the value. Clean
text, other tools and other subagent types pass silently. A missing detector or term list
refuses rather than passing. Every term, address and path here is synthetic, and the
personal shapes are assembled at run time so this file never holds one.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hook_stage import hook as stage_hook  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
TARGET = Path(os.environ.get("HOOK_UNDER_TEST") or stage_hook("sanitize_guard.py"))
SANITIZE = REPO / "skills" / "sanitize" / "scripts"
TERM = "quorvantelix"                                  # synthetic station term
EMAIL = "pat.lee" + "@" + "quorvan-mail.io"
HOME = "/" + "Users" + "/" + "patlee" + "/notes"


class ResearchGate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.terms = Path(self.tmp.name) / "terms.txt"
        self.terms.write_text(TERM + "\n")

    def tearDown(self):
        self.tmp.cleanup()

    def run_hook(self, tool, tool_input, *, subagent=False, raw=None, terms=None, target=None):
        payload = {"hook_event_name": "PreToolUse", "session_id": "test", "tool_name": tool,
                   "tool_input": tool_input}
        if subagent:
            payload["agent_id"] = "agent-1"
        argv = [sys.executable, str(target or TARGET), "--terms-file", str(terms or self.terms)]
        p = subprocess.run(argv, input=raw if raw is not None else json.dumps(payload),
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)["hookSpecificOutput"] if p.stdout.strip() else None

    def assert_refused(self, out, verdict, *words):
        self.assertIsNotNone(out)
        self.assertEqual(out["permissionDecision"], verdict)
        for w in words:
            self.assertIn(w, out["permissionDecisionReason"])
        for value in (TERM, EMAIL, HOME):
            self.assertNotIn(value, out["permissionDecisionReason"])

    def test_clean_research_passes(self):
        self.assertIsNone(self.run_hook("WebSearch", {"query": "databricks bundle deploy rollback"}))
        self.assertIsNone(self.run_hook("WebFetch", {"url": "https://learn.microsoft.com/en-us/azure/devops/",
                                                     "prompt": "quote the section"}))
        self.assertIsNone(self.run_hook("Agent", {"subagent_type": "researcher",
                                                  "prompt": "Research semantic versioning tools."}))

    def test_a_term_in_a_query_is_asked_in_the_main_session_and_denied_in_a_subagent(self):
        q = {"query": f"{TERM} release pipeline rollback"}
        self.assert_refused(self.run_hook("WebSearch", q), "ask", "station term", "search query")
        self.assert_refused(self.run_hook("WebSearch", q, subagent=True), "deny", "station term")

    def test_an_email_or_home_path_in_a_url_is_refused(self):
        self.assert_refused(self.run_hook("WebFetch", {"url": f"https://example.org/?q={EMAIL}"}),
                            "ask", "email", "fetched URL")
        self.assert_refused(self.run_hook("WebFetch", {"url": f"https://example.org/?f={HOME}"}),
                            "ask", "home path")

    def test_a_private_host_name_or_mac_address_is_refused(self):
        host = ".".join(("pats-mbp", "local"))
        mac = ":".join(("3c", "22", "fb", "12", "34", "56"))
        self.assert_refused(self.run_hook("WebSearch", {"query": f"cannot reach {host} over ssh"}),
                            "ask", "machine or private host name")
        self.assert_refused(self.run_hook("WebFetch", {"url": f"https://example.org/?mac={mac}"}),
                            "ask", "MAC address")
        self.assert_refused(self.run_hook("WebFetch", {"url": f"http://{host}:8080/status"}),
                            "ask", "machine or private host name", "fetched URL")
        self.assertIsNone(self.run_hook("WebSearch", {"query": "what is host.docker.internal"}))
        # percent-encoded, dots included: refused, never a crash that lets the fetch through
        encoded = "%2F%2F" + host.replace(".", "%2E") + "%2F"
        self.assert_refused(self.run_hook("WebFetch", {"url": f"https://x.example/u=https%3A{encoded}"}),
                            "ask", "machine or private host name")

    def test_a_researcher_brief_is_checked_but_may_name_local_files(self):
        brief = {"subagent_type": "researcher", "prompt": f"Topic: how {TERM} deploys. Write to {HOME}/f.md"}
        self.assert_refused(self.run_hook("Agent", brief), "ask", "station term", "subagent brief")
        local = {"subagent_type": "researcher", "prompt": f"Research tag-based releases. Write to {HOME}/f.md"}
        self.assertIsNone(self.run_hook("Agent", local))

    def test_a_work_item_id_is_refused_and_a_synthetic_one_passes(self):
        real = "STORY-" + "583920"
        self.assert_refused(self.run_hook("WebSearch", {"query": f"{real} rollback steps"}), "ask", "work-item id")
        self.assert_refused(self.run_hook("Agent", {"subagent_type": "researcher",
                                                    "prompt": f"Research what {real} changed."}, subagent=True),
                            "deny", "work-item id", "subagent brief")
        self.assertIsNone(self.run_hook("WebSearch", {"query": "STORY-" + "000001 template"}))

    def test_hidden_characters_are_refused_plain_or_percent_encoded(self):
        zwsp = chr(0x200B)
        self.assert_refused(self.run_hook("WebSearch", {"query": f"re{zwsp}lease tags"}), "ask", "hidden characters")
        self.assert_refused(self.run_hook("WebFetch", {"url": "https://example.org/?q=a%E2%80%8Bb"}),
                            "ask", "hidden characters")

    def test_the_agent_type_matches_whatever_its_case_or_spacing(self):
        for kind in ("Researcher", " researcher ", "RESEARCHER"):
            self.assert_refused(self.run_hook("Agent", {"subagent_type": kind, "prompt": f"About {TERM}."}),
                                "ask", "subagent brief")

    def test_the_search_domain_lists_are_checked(self):
        self.assert_refused(self.run_hook("WebSearch", {"query": "release notes",
                                                        "allowed_domains": [f"{TERM}.com"]}), "ask", "station term")
        self.assert_refused(self.run_hook("WebSearch", {"query": "release notes",
                                                        "blocked_domains": [f"{TERM}.net"]}), "ask", "station term")

    def test_an_unexpected_input_shape_refuses_instead_of_crashing(self):
        out = self.run_hook("WebSearch", {"query": "release notes", "allowed_domains": {"bad": object.__name__}})
        self.assertIsNotNone(out)
        self.assertEqual(out["permissionDecision"], "ask")

    def test_other_tools_and_agents_pass(self):
        self.assertIsNone(self.run_hook("Agent", {"subagent_type": "reader", "prompt": f"Read {TERM} notes"}))
        self.assertIsNone(self.run_hook("Workflow", {"script": f"// {TERM}"}))
        self.assertIsNone(self.run_hook("Read", {"file_path": HOME}))
        self.assertIsNone(self.run_hook("WebSearch", {}, raw="not json"))

    def test_a_broken_gate_refuses_instead_of_passing(self):
        missing = Path(self.tmp.name) / "missing.txt"
        self.assert_refused(self.run_hook("WebSearch", {"query": "anything"}, terms=missing), "ask", "term list")
        empty = Path(self.tmp.name) / "empty.txt"
        empty.write_text("")
        self.assert_refused(self.run_hook("WebSearch", {"query": "anything"}, terms=empty), "ask", "empty")
        lone = Path(self.tmp.name) / "lone"
        lone.mkdir()
        shutil.copy(TARGET, lone / TARGET.name)        # a copy with no sanitize skill beside it
        self.assert_refused(self.run_hook("WebSearch", {"query": "anything"}, subagent=True,
                                          target=lone / TARGET.name), "deny", "could not load")

    def test_no_environment_variable_redirects_the_gate(self):
        stub = Path(self.tmp.name) / "stub"
        stub.mkdir()
        (stub / "detect.py").write_text("def read_term_file(p):\n    return {'x'}\ndef find(t, terms):\n    return []\n")
        env = dict(os.environ, SANITIZE_SCRIPTS=str(stub), IDENTIFIER_TERMS_FILE=str(stub / "none.txt"))
        payload = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "WebSearch",
                              "tool_input": {"query": f"{TERM} rollback"}})
        p = subprocess.run([sys.executable, str(TARGET), "--terms-file", str(self.terms)], input=payload,
                           capture_output=True, text=True, timeout=30, env=env)
        self.assertEqual(json.loads(p.stdout)["hookSpecificOutput"]["permissionDecision"], "ask")

    def test_percent_encoding_does_not_hide_a_value(self):
        encoded = EMAIL.replace("@", "%40")
        self.assert_refused(self.run_hook("WebFetch", {"url": f"https://example.org/?q={encoded}"}), "ask", "email")
        single = TERM[:-1] + "%" + format(ord(TERM[-1]), "02X")
        self.assert_refused(self.run_hook("WebSearch", {"query": f"{single} pipeline"}), "ask", "station term")

    def test_long_or_slow_input_is_refused_not_waved_through(self):
        self.assert_refused(self.run_hook("WebSearch", {"query": "a." * 1500}), "ask", "longer than")
        start = time.monotonic()
        out = self.run_hook("Agent", {"subagent_type": "researcher", "prompt": "a." * 49000}, subagent=True)
        self.assertLess(time.monotonic() - start, 10)
        if out is not None:                              # a fast machine finishes in time and passes
            self.assert_refused(out, "deny", "deadline")

    def test_a_large_brief_is_checked_quickly(self):
        brief = {"subagent_type": "researcher", "prompt": "Research release tooling. " * 3500}
        start = time.monotonic()
        self.assertIsNone(self.run_hook("Agent", brief))
        self.assertLess(time.monotonic() - start, 5)


if __name__ == "__main__":
    unittest.main()
