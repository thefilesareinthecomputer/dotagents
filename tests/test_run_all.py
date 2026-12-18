#!/usr/bin/env python3
"""tests/run_all.py: discovery, results and exit codes, against one small fixture repo.

    python3 -m unittest discover -s tests -t tests -p test_run_all.py

The fixture tree is built once per class; each run spawns only tiny suites.
"""
from __future__ import annotations

import contextlib
import io
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_all  # noqa: E402

PASSING = "import unittest\nclass T(unittest.TestCase):\n    def test_ok(self):\n        self.assertTrue(True)\n"
FAILING = ("import unittest\nclass T(unittest.TestCase):\n    def test_bad(self):\n"
           "        self.assertEqual(1, 2, 'fixture failure marker')\n")


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class RunAllTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(tempfile.mkdtemp(prefix="run-all-")).resolve()
        r = cls.root
        write(r / "skills/good/tests/test_good.py", PASSING)
        write(r / "skills/good/tests/fixture/tests/test_nested.py", FAILING)    # inside a suite: not a suite
        write(r / "skills/bad/tests/test_bad.py", FAILING)
        (r / "skills/empty/tests").mkdir(parents=True)
        write(r / "skills/empty/tests/helper.py", "X = 1\n")
        write(r / "skills/agent-mail/tests/run.sh", "echo script suite ran\nexit 0\n")
        write(r / "skills/any/evals/corpus/tests/test_pruned.py", FAILING)      # an eval corpus: not a suite
        write(r / "skills-archive/old/tests/test_old.py", FAILING)
        write(r / "hooks-archive/old/tests/test_old.py", FAILING)
        write(r / "tests/test_repo.py", PASSING)
        write(r / "tests/station-hooks/test-hook.sh", "exit 0\n")
        write(r / "tests/station-hooks/test-hook.py", "import sys\nsys.exit(3)\n")
        write(r / "tests/station-hooks/helper.txt", "not a suite\n")
        write(r / "app/tests/test_app.py", PASSING)    # pytest suite with no app/.venv
        # The repo has no uv project today; the fixture declares one to test the runner.
        cls._saved = dict(run_all.PYTEST_SUITES)
        run_all.PYTEST_SUITES.clear()
        run_all.PYTEST_SUITES["app/tests"] = "app"

    @classmethod
    def tearDownClass(cls):
        run_all.PYTEST_SUITES.clear()
        run_all.PYTEST_SUITES.update(cls._saved)
        shutil.rmtree(cls.root, ignore_errors=True)

    def main(self, *args: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = run_all.main(["--root", str(self.root), *args])
        return rc, out.getvalue(), err.getvalue()

    def test_extra_workers_need_headroom(self):
        self.assertEqual(run_all.worker_count(8, 0), 6)
        self.assertEqual(run_all.worker_count(8, 3), 4)
        self.assertEqual(run_all.worker_count(8, None), 4)
        self.assertEqual(run_all.worker_count(2, 0), 1)

    def test_parallel_queue_starts_long_suites_first_without_dropping_unknowns(self):
        names = ["extra/tests", "skills/nuke/tests", "skills/agent-review/tests", "other/tests"]
        suites = [run_all.Suite(n, [], self.root) for n in names]
        self.assertEqual([s.name for s in run_all.schedule(suites)], [names[i] for i in (2, 1, 0, 3)])

    def test_discovery_finds_suites_and_skips_fixture_trees(self):
        names = [s.name for s in run_all.discover(self.root)]
        self.assertEqual(names, [
            "app/tests", "skills/agent-mail/tests", "skills/bad/tests", "skills/empty/tests",
            "skills/good/tests", "tests", "tests/station-hooks/test-hook.py", "tests/station-hooks/test-hook.sh",
        ])

    @unittest.skipUnless(shutil.which("git"), "git is not installed")
    def test_a_folder_git_ignores_is_never_a_suite(self):
        # A conference bundle copies the repo, tests and all, into an ignored folder.
        root = Path(tempfile.mkdtemp(prefix="run-all-ign-")).resolve()
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        write(root / ".gitignore", "bundle/\n")
        write(root / "bundle/copy/tests/test_copy.py", FAILING)
        write(root / "tests/test_repo.py", PASSING)
        self.assertEqual([s.name for s in run_all.discover(root)], ["tests"])

    def test_each_kind_reports_its_own_result(self):
        by = {s.name: s for s in run_all.discover(self.root)}
        got = {n: run_all.run_suite(by[n], 60, skip_missing=False) for n in by}
        self.assertEqual(got["skills/good/tests"].status, "PASS")
        self.assertEqual((got["skills/bad/tests"].status, got["skills/bad/tests"].reason), ("FAIL", "exit 1"))
        self.assertIn("fixture failure marker", got["skills/bad/tests"].output)
        self.assertEqual((got["skills/empty/tests"].status, got["skills/empty/tests"].reason),
                         ("FAIL", "no tests found"))
        self.assertEqual(got["skills/agent-mail/tests"].status, "PASS")
        self.assertEqual(got["tests/station-hooks/test-hook.sh"].status, "PASS")
        self.assertEqual(got["tests/station-hooks/test-hook.py"].reason, "exit 3")
        self.assertEqual(got["app/tests"].status, "FAIL")
        self.assertIn("app/.venv/bin/python not found; run `uv sync` in app/", got["app/tests"].reason)

    def test_skip_missing_turns_a_missing_runtime_into_a_skip(self):
        rc, out, _ = self.main("--only", "app/tests", "--skip-missing")
        self.assertEqual(rc, 0)
        self.assertIn("SKIP", out)
        self.assertIn("0 passed, 0 failed, 1 skipped", out)

    def test_a_failure_exits_1_and_prints_its_tail(self):
        rc, out, _ = self.main("--only", "skills/bad", "--only", "skills/good")
        self.assertEqual(rc, 1)
        self.assertIn("--- skills/bad/tests: exit 1", out)
        self.assertIn("fixture failure marker", out)
        self.assertIn("1 passed, 1 failed, 0 skipped", out)

    def test_failures_only_prints_what_failed_and_logs_everything(self):
        log = self.root / "run.log"
        rc, out, err = self.main("--only", "skills/bad", "--only", "skills/good", "--only", "tests/station-hooks",
                                 "--failures-only", "--log", str(log))
        self.assertEqual(rc, 1)
        self.assertEqual(err, "")                                   # no progress lines
        self.assertNotIn("PASS", out)
        self.assertIn("FAIL", out)
        self.assertIn("skills/bad/tests  (exit 1)", out)
        self.assertIn("FAIL: test_bad (test_bad.T", out)  # every failing case is named (3.9 and 3.11+ forms)
        self.assertIn("2 passed, 2 failed, 0 skipped", out)
        self.assertIn(f"full output: {log}", out)
        logged = log.read_text()
        self.assertIn("===== PASS", logged)
        self.assertIn("skills/good/tests", logged)                  # passing suites are in the log
        self.assertIn("fixture failure marker", logged)

    def test_failures_only_on_a_clean_run_is_one_line_and_a_log(self):
        rc, out, _ = self.main("--only", "skills/good", "--failures-only")
        self.assertEqual(rc, 0)
        lines = [line for line in out.splitlines() if line.strip()]
        self.assertEqual(len(lines), 2, out)
        self.assertTrue(lines[0].startswith("1 passed, 0 failed, 0 skipped"))
        self.assertTrue(lines[1].startswith("full output: "))
        log = Path(lines[1].split(": ", 1)[1])
        self.addCleanup(log.unlink, missing_ok=True)
        # A second run replaces the same log: runs never pile up in the temp folder.
        _, again, _ = self.main("--only", "skills/good", "--failures-only")
        self.assertEqual(again.splitlines()[-1], lines[1])
        self.assertEqual(log.name, f"run-all-{self.root.name}.log")

    def test_an_unwritable_log_fails_with_the_reason(self):
        rc, _, err = self.main("--only", "skills/good", "--log", str(self.root / "no-such-dir" / "x.log"))
        self.assertEqual(rc, 1)
        self.assertIn("could not write the log", err)

    def test_an_exact_name_selects_only_that_suite(self):
        rc, out, _ = self.main("--only", "tests")
        self.assertEqual(rc, 0, out)
        self.assertIn("1 passed, 0 failed, 0 skipped", out)

    def test_unknown_only_exits_2_and_lists_the_suites(self):
        rc, _, err = self.main("--only", "no-such-suite")
        self.assertEqual(rc, 2)
        self.assertIn("--only no-such-suite matches no suite", err)
        self.assertIn("  skills/good/tests", err)

    def test_a_suite_past_its_timeout_fails_with_the_reason(self):
        write(self.root / "slow/tests/test_slow.py", textwrap.dedent("""\
            import time, unittest
            class T(unittest.TestCase):
                def test_slow(self):
                    time.sleep(30)
            """))
        try:
            suite = next(s for s in run_all.discover(self.root) if s.name == "slow/tests")
            got = run_all.run_suite(suite, 1, skip_missing=False)
        finally:
            shutil.rmtree(self.root / "slow")
        self.assertEqual((got.status, got.reason), ("FAIL", "timed out after 1 s"))
        self.assertLess(got.seconds, 10)

    def test_bad_values_are_usage_errors(self):
        for args in (["--jobs", "0"], ["--timeout", "0"]):
            with self.subTest(args=args), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as cm:
                    run_all.main(["--root", str(self.root), *args])
                self.assertEqual(cm.exception.code, 2)

    def test_a_root_with_no_suites_fails(self):
        empty = Path(tempfile.mkdtemp(prefix="run-all-none-"))
        try:
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                rc = run_all.main(["--root", str(empty)])
        finally:
            shutil.rmtree(empty)
        self.assertEqual(rc, 1)
        self.assertIn("no suites found", err.getvalue())


if __name__ == "__main__":
    unittest.main()
