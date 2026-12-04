#!/usr/bin/env python3
"""Tests for codeql_lessons.py - stdlib only.

    python3 -m unittest discover skills/my-security-review-checklist/tests

Logic runs in-process; one subprocess run covers the command-line entry point.
The fixtures name their secret-looking identifiers inside source strings only, so this
file's own variables stay plain and CodeQL has nothing here to flag.
"""

import importlib.util
import io
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "codeql_lessons.py"
_spec = importlib.util.spec_from_file_location("codeql_lessons", SCRIPT)
cl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cl)


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = cl.main(argv)
    return code, out.getvalue(), err.getvalue()


class TestNameHeuristic(unittest.TestCase):
    def test_reads_secret_words_in_any_case_style(self):
        for name in ("secret", "SECRET", "api_key", "apiKey", "API-KEY", "private_key", "auth_token",
                     "userPassword", "credentials", "passphrase"):
            with self.subTest(name=name):
                self.assertTrue(cl.is_sensitive(name))

    def test_leaves_ordinary_names_alone(self):
        for name in ("key", "keys", "monkey", "tokenize", "outside", "canary", "passing", "keyboard",
                     "primary_key", "sort_key", "secretary", "token", "question_tokens",
                     "TOKENS_PER_ANSWER_WORD"):
            with self.subTest(name=name):
                self.assertFalse(cl.is_sensitive(name))


class TestScanSource(unittest.TestCase):
    def test_finds_each_kind_once(self):
        src = (
            "import secrets\n"
            "import json\n"
            "SECRET = 'x'\n"
            "def probe(path, secret):\n"
            "    files = {'secret': path}\n"
            "    print(files['secret'], secret)\n"
            "    obj.api_key = 1\n"
            "    run(auth_token=2, tokens=3)\n"
            "    marker = secrets.token_hex(5)\n"
            "def get_password():\n"
            "    return SECRET\n"
            "value = get_password()\n"
        )
        hits = cl.scan_source(src)
        self.assertEqual(hits, [
            (3, "variable", "SECRET"),
            (4, "parameter", "secret"),
            (5, "key", "secret"),
            (6, "variable", "secret"),
            (7, "attribute", "api_key"),
            (8, "keyword", "auth_token"),
            (12, "variable", "get_password"),
        ])

    def test_definitions_alone_are_not_reported(self):
        src = ("class TestSecrets:\n"
               "    def test_secret_blocks_the_commit(self):\n"
               "        pass\n")
        self.assertEqual(cl.scan_source(src), [])

    def test_module_names_are_skipped(self):
        src = "import secrets\nfrom secrets import token_hex\nx = secrets.token_bytes(4) + token_hex(2)\n"
        self.assertEqual(cl.scan_source(src), [])

    def test_imported_values_and_module_attributes_are_still_found(self):
        self.assertEqual(cl.scan_source("from settings import API_KEY\nprint(API_KEY)\n"),
                         [(2, "variable", "API_KEY")])
        self.assertEqual(cl.scan_source("import config\nprint(config.SECRET_KEY)\n"),
                         [(2, "attribute", "SECRET_KEY")])

    def test_the_renamed_probe_reads_clean(self):
        src = ("def sandbox_holds(profile, inside, outside, home=None):\n"
               "    files = {'outside': outside, 'canary': 'PROBE'}\n"
               "    print(f'lets {outside} be read')\n")
        self.assertEqual(cl.scan_source(src), [])

    def test_unparseable_source_raises(self):
        with self.assertRaises(SyntaxError):
            cl.scan_source("def broken(:\n")


class TestNamesCommand(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls._tmp.name)
        (cls.dir / "flagged.py").write_text("def f(secret):\n    print(secret)\n")
        (cls.dir / "clean.py").write_text("def f(outside):\n    print(outside)\n")
        (cls.dir / "broken.py").write_text("def broken(:\n")
        (cls.dir / "notes.md").write_text("secret\n")
        (cls.dir / "pkg").mkdir()
        (cls.dir / "pkg" / "inner.py").write_text("password = 1\n")

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_a_finding_exits_1_and_names_the_line(self):
        code, out, err = run(["names", str(self.dir / "flagged.py")])
        self.assertEqual(code, 1)
        self.assertIn("flagged.py:1  parameter  secret", out)
        self.assertIn("may read as secrets to CodeQL", err)

    def test_clean_exits_0_and_says_so(self):
        code, out, err = run(["names", str(self.dir / "clean.py")])
        self.assertEqual((code, out), (0, ""))
        self.assertIn("no secret-looking names in 1 file(s)", err)

    def test_folders_are_searched(self):
        code, out, _ = run(["names", str(self.dir / "pkg")])
        self.assertEqual(code, 1)
        self.assertIn("inner.py:1  variable  password", out)

    def test_a_missing_path_exits_2(self):
        code, _, err = run(["names", str(self.dir / "absent.py")])
        self.assertEqual(code, 2)
        self.assertIn("no such file or folder", err)

    def test_an_unparseable_file_exits_2_and_is_named(self):
        code, _, err = run(["names", str(self.dir / "broken.py"), str(self.dir / "clean.py")])
        self.assertEqual(code, 2)
        self.assertIn("cannot read", err)
        self.assertIn("broken.py", err)

    def test_non_python_files_are_reported_as_skipped(self):
        code, out, err = run(["names", str(self.dir / "notes.md")])
        self.assertEqual((code, out), (0, ""))
        self.assertIn("skipped (not a Python file)", err)
        self.assertIn("no Python files to check", err)

    def test_command_line_entry_point(self):
        p = subprocess.run([sys.executable, str(SCRIPT), "names", str(self.dir / "flagged.py")],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("parameter  secret", p.stdout)


class TestAlerts(unittest.TestCase):
    SAMPLE = [
        {"rule": "py/path-injection", "severity": "high", "state": "open", "description": "Path injection",
         "path": "a.py", "line": 3},
        {"rule": "py/clear-text-logging-sensitive-data", "severity": "high", "state": "open",
         "description": "Clear-text logging", "path": "b.py", "line": 9},
        {"rule": "py/clear-text-logging-sensitive-data", "severity": "high", "state": "fixed",
         "description": "Clear-text logging", "path": "c.py", "line": 1},
        {"rule": "py/overly-large-range", "severity": "medium", "state": "dismissed", "description": "",
         "path": "d.py", "line": 2},
    ]

    def test_grouped_by_rule_highest_severity_and_count_first(self):
        rows = cl.group_alerts(self.SAMPLE)
        self.assertEqual([r["rule"] for r in rows],
                         ["py/clear-text-logging-sensitive-data", "py/path-injection", "py/overly-large-range"])
        self.assertEqual(rows[0]["states"], {"open": 1, "fixed": 1})
        self.assertEqual(rows[0]["where"], ["b.py:9", "c.py:1"])

    def test_report_lists_each_rule(self):
        original = cl.fetch_alerts
        cl.fetch_alerts = lambda repo, state: self.SAMPLE
        try:
            code, out, _ = run(["alerts", "--repo", "owner/name"])
        finally:
            cl.fetch_alerts = original
        self.assertEqual(code, 0)
        self.assertIn("py/clear-text-logging-sensitive-data  [high]  1 fixed, 1 open", out)
        self.assertIn("  b.py:9", out)

    def test_no_alerts_is_a_valid_answer(self):
        original = cl.fetch_alerts
        cl.fetch_alerts = lambda repo, state: []
        try:
            code, out, _ = run(["alerts", "--repo", "owner/name", "--state", "open"])
        finally:
            cl.fetch_alerts = original
        self.assertEqual((code, out.strip()), (0, "no code-scanning alerts (open) on owner/name"))

    def test_a_gh_failure_exits_2(self):
        def fail(repo, state):
            raise RuntimeError("HTTP 404")
        original = cl.fetch_alerts
        cl.fetch_alerts = fail
        try:
            code, _, err = run(["alerts", "--repo", "owner/name"])
        finally:
            cl.fetch_alerts = original
        self.assertEqual(code, 2)
        self.assertIn("cannot read code-scanning alerts for owner/name: HTTP 404", err)

    def test_alert_text_is_cleaned_and_a_missing_rule_does_not_crash(self):
        rows = cl.group_alerts([
            {"rule": None, "severity": None, "state": "open", "description": "a\x1b[2Jb" + "x" * 300,
             "path": "p\nq.py", "line": 1},
            {"rule": "py/redos", "severity": "high", "state": "open", "description": "", "path": "r.py", "line": 2},
        ])
        self.assertEqual([r["rule"] for r in rows], ["py/redos", "unknown"])
        self.assertNotIn("\x1b", rows[1]["description"])
        self.assertLessEqual(len(rows[1]["description"]), 200)
        self.assertEqual(rows[1]["where"], ["p q.py:1"])

    def test_a_repo_name_that_leaves_the_repos_path_is_refused(self):
        for bad in ("../user", "owner/..", "owner/.", "owner", "owner/name/extra", "-x/name", "owner/name\n"):
            with self.subTest(repo=bad):
                code, _, err = run(["alerts", f"--repo={bad}"])
                self.assertEqual(code, 2)
                self.assertIn("not an owner/repo name", err)


class TestFetchAlerts(unittest.TestCase):
    """fetch_alerts against a stand-in for subprocess.run: every way gh can fail, and paging."""

    def fetch_with(self, result):
        calls = []

        def fake_run(argv, **kw):
            calls.append(argv)
            if isinstance(result, BaseException):
                raise result
            return result

        original = cl.subprocess.run
        cl.subprocess.run = fake_run
        try:
            return cl.fetch_alerts("owner/name", "open"), calls
        finally:
            cl.subprocess.run = original

    @staticmethod
    def done(code=0, out="", err=""):
        return subprocess.CompletedProcess([], code, stdout=out, stderr=err)

    def test_pages_are_joined_and_the_call_is_an_argv_list(self):
        alerts, calls = self.fetch_with(self.done(out='[{"rule": "a"}]\n[{"rule": "b"}]\n'))
        self.assertEqual([x["rule"] for x in alerts], ["a", "b"])
        self.assertEqual(calls[0][:3], ["gh", "api", "--paginate"])
        self.assertIn("repos/owner/name/code-scanning/alerts?per_page=100&state=open", calls[0])

    def test_each_failure_raises_with_a_reason(self):
        cases = [
            (FileNotFoundError(), "gh is not installed"),
            (subprocess.TimeoutExpired("gh", 120), "timed out"),
            (self.done(1, err="first\nHTTP 404: Not Found\n"), "HTTP 404: Not Found"),
            (self.done(out="<html>\n"), "not JSON"),
            (self.done(out='{"message": "x"}\n'), "not a list"),
        ]
        for result, reason in cases:
            with self.subTest(reason=reason):
                with self.assertRaises(RuntimeError) as cm:
                    self.fetch_with(result)
                self.assertIn(reason, str(cm.exception))


if __name__ == "__main__":
    unittest.main()
