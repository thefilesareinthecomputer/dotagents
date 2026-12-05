#!/usr/bin/env python3
"""Tests for check_spawns.py - stdlib only.

    python3 -m unittest discover -s skills/skill-authoring/tests

The rules are tested on small sources through scan_python and scan_shell, and the
CLI on a temp tree, so the suite never depends on the live repo's spawn sites.
"""

import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
SCRIPT = SCRIPTS / "check_spawns.py"
sys.path.insert(0, str(SCRIPTS))

import check_spawns as cs  # noqa: E402

PROD = Path("skills/x/scripts/tool.py")
TEST = Path("skills/x/tests/test_tool.py")


def rules(src: str, path: Path = PROD) -> list[str]:
    return [rule for _, rule, _ in cs.scan_python(path, textwrap.dedent(src))]


class ScanCost(unittest.TestCase):
    def test_a_large_file_scans_in_linear_time(self):
        # Every call node used to re-split the whole file to read its first
        # argument, so the scan grew with lines times calls.
        body = "".join(f"x{i} = len(str({i}))\n" for i in range(20000))
        src = "import subprocess\n" + body + "subprocess.run(['git'], timeout=5)\n"
        import time
        started = time.monotonic()
        self.assertEqual(rules(src), ["ok:short"])
        self.assertLess(time.monotonic() - started, 3.0)

    def test_details_match_the_source_text_exactly(self):
        src = ("import subprocess\n"
               "subprocess.run(['echo', 'café — ok'],\n"
               "               timeout=5)\r\n"
               "subprocess.Popen([\n    'a',\n    'b'])\n")
        got = [d for _, _, d in cs.scan_python(PROD, src)]
        self.assertEqual(got, ["subprocess.run(['echo', 'café — ok'])",
                               "subprocess.Popen([\n    'a',\n    'b'])"])


class FailsLoud(unittest.TestCase):
    """A file the lint cannot read is a finding, never an empty result: an
    empty result reads as "no spawns here"."""

    def scan(self, data: bytes, name: str = "tool.py") -> list[str]:
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / name
            p.write_bytes(data)
            return [rule for _, rule, _ in cs.scan(p)]

    def test_a_bom_prefixed_file_is_still_linted(self):
        bom = b"\xef\xbb\xbf"
        self.assertEqual(self.scan(bom + b"import subprocess\nsubprocess.Popen(['x'])\n"),
                         ["raw-popen"])

    def test_a_file_that_does_not_parse_is_a_finding(self):
        self.assertEqual(self.scan(b"def broken(:\n    pass\n"), ["parse-error"])

    def test_a_file_that_is_not_utf8_is_a_finding(self):
        self.assertEqual(self.scan(b"x = '\xff\xfe'\n"), ["unreadable"])

    def test_outside_a_git_repo_it_says_why_and_exits_2(self):
        import contextlib
        import io
        import os
        from unittest import mock
        err = io.StringIO()
        with tempfile.TemporaryDirectory() as d:
            here = os.getcwd()
            # the ceiling keeps git from finding a repo above a TMPDIR that sits inside one
            env = {"GIT_CEILING_DIRECTORIES": str(Path(d).resolve().parent)}
            with mock.patch.dict(os.environ, env):
                for k in ("GIT_DIR", "GIT_WORK_TREE"):
                    os.environ.pop(k, None)
                os.chdir(d)
                try:
                    with contextlib.redirect_stderr(err):
                        code = cs.main([d])
                finally:
                    os.chdir(here)
        self.assertEqual(code, 2)
        self.assertIn("it needs the git repository root and could not get it (", err.getvalue())


class PythonRules(unittest.TestCase):
    def test_short_call_with_timeout_passes(self):
        self.assertEqual(rules("import subprocess\nsubprocess.run(['git', 'status'], timeout=30)\n"),
                         ["ok:short"])

    def test_missing_timeout_is_a_finding(self):
        self.assertEqual(rules("import subprocess\nsubprocess.run(['git', 'status'])\n"), ["no-timeout"])

    def test_agent_cli_needs_procguard_even_with_a_timeout(self):
        self.assertEqual(rules("import subprocess\nsubprocess.run(['claude', '-p', 'x'], timeout=60)\n"),
                         ["agent-cli"])
        self.assertEqual(rules("import subprocess\nsubprocess.run([cli_path('codex'), 'exec'], timeout=60)\n"),
                         ["agent-cli"])

    def test_raw_popen_and_os_spawns_are_findings(self):
        self.assertEqual(rules("import subprocess\nsubprocess.Popen(['sleep', '9'])\n"), ["raw-popen"])
        self.assertEqual(rules("import os\nos.system('sleep 9')\n"), ["os-spawn"])

    def test_procguard_calls_pass(self):
        self.assertEqual(rules("import procguard\nprocguard.run(['claude', '-p'], timeout=60)\n"),
                         ["ok:procguard"])

    def test_async_spawn_passes_only_through_wrap_with_a_new_session(self):
        good = "asyncio.create_subprocess_exec(*procguard.wrap(cmd, 60), start_new_session=True)\n"
        bad = "asyncio.create_subprocess_exec(*cmd)\n"
        self.assertEqual(sorted(rules(good)), ["ok:procguard", "ok:procguard"])   # the wrap and the spawn
        self.assertEqual(rules(bad), ["async-raw"])

    def test_exempt_marker_on_the_line_or_in_the_comment_block_above(self):
        same = "subprocess.Popen(argv)  # procguard: exempt - owned helper\n"
        block = ("# procguard: exempt - the registered daemon,\n"
                 "# stopped by its own down command\n"
                 "subprocess.Popen(argv)\n")
        gap = ("# procguard: exempt - not adjacent\n"
               "x = 1\n"
               "subprocess.Popen(argv)\n")
        self.assertEqual(rules(same), ["ok:exempt"])
        self.assertEqual(rules(block), ["ok:exempt"])
        self.assertEqual(rules(gap), ["raw-popen"])

    def test_test_files_may_popen_and_skip_timeouts(self):
        src = "subprocess.Popen(argv)\nsubprocess.run(argv)\nsubprocess.run(['claude', '-p'], timeout=5)\n"
        self.assertEqual(rules(src, TEST), ["ok:guard-internal", "ok:test-no-timeout", "ok:short"])

    def test_syntax_error_is_reported_not_skipped(self):
        # An unparsed file is unlinted; it used to return no sites, which
        # read as "no spawns here".
        self.assertEqual(rules("def broken(:\n"), ["parse-error"])


class ShellRules(unittest.TestCase):
    def scan(self, src: str) -> list[str]:
        return [rule for _, rule, _ in cs.scan_shell(Path("run.sh"), textwrap.dedent(src))]

    def test_agent_cli_without_procguard_is_a_finding(self):
        self.assertEqual(self.scan("claude -p 'hi'\n"), ["shell-agent"])
        self.assertEqual(self.scan('python3 "$repo/procguard.py" --timeout 300 -- claude -p hi\n'),
                         ["ok:procguard"])

    def test_backgrounding_is_a_finding(self):
        self.assertEqual(self.scan("server &\n"), ["shell-bg"])
        self.assertEqual(self.scan("nohup ./run.sh\n"), ["shell-bg"])
        self.assertEqual(self.scan("make && make test\ncmd > log 2>&1\n"), [])

    def test_comments_and_exemptions(self):
        self.assertEqual(self.scan("# claude -p in a comment &\n"), [])
        self.assertEqual(self.scan("# procguard: exempt - fixture server\nserver &\n"), ["ok:exempt"])


class CommandLine(unittest.TestCase):
    def test_paths_mode_skips_fixtures_and_exits_on_findings(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q", str(root)], check=True, timeout=30)
            (root / "tool.py").write_text("import subprocess\nsubprocess.run(['git', 'log'])\n")
            fixture = root / "tests" / "fixture-repo"
            fixture.mkdir(parents=True)
            (fixture / "dev.sh").write_text("serve &\n")
            p = subprocess.run([sys.executable, str(SCRIPT), str(root)], cwd=root, capture_output=True,
                               text=True, timeout=60)
            self.assertEqual(p.returncode, 1, p.stderr)
            self.assertIn("tool.py:2\tno-timeout", p.stdout)
            self.assertNotIn("dev.sh", p.stdout)
            inv = subprocess.run([sys.executable, str(SCRIPT), "--inventory", str(root)], cwd=root,
                                 capture_output=True, text=True, timeout=60)
            self.assertEqual(inv.returncode, 0)
            self.assertIn("no-timeout", inv.stdout)


if __name__ == "__main__":
    unittest.main()
