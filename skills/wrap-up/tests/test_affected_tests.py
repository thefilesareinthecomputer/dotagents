#!/usr/bin/env python3
"""Tests for affected_tests.py - stdlib only.

    python3 -m unittest discover -s skills/wrap-up/tests

The file-to-check mapping is tested on a temp tree shaped like this repo, so the
suite never depends on what the live repo has changed.
"""

import contextlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import affected_tests as at  # noqa: E402


class Plan(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        r = self.root = Path(self.tmp.name)
        for path, text in {
            "skills/skill-design/scripts/procguard.py": "GUARD = 1\n",
            "skills/skill-design/tests/test_x.py": "",
            "skills/alpha/scripts/procguard.py": "GUARD = 1\n",
            "skills/alpha/scripts/tool.py": "x = 1\n",
            "skills/alpha/tests/test_tool.py": "",
            "skills/alpha/SKILL.md": "---\n",
            "skills/alpha/references/notes.md": "",
            "skills/task/harnesses/codex/scripts/codex_task.py": "",
            "skills/task/harnesses/codex/tests/test_codex.py": "",
            "skills/task/tests/test_task.py": "",
            "hooks/reaper.py": "",
            "hooks/_web_guard.py": "",
            "hooks/manifest.json": "{}",
            "hooks/claude-code/memory_lint.py": "",
            "hooks/claude-code/manifest.json": "{}",
            "hooks/dispatch": "",
            "hooks/tests/test_input.py": "",
            "tests/station-hooks/test-git-dispatch.py": "drives hooks/dispatch\n",
            "tests/station-hooks/test-memory-lint.py": "",
            "tests/station-hooks/test-reaper.py": "",
            "tests/station-hooks/test-web-fetch-guard.py": "covers _web_guard.py too\n",
            "app/pyproject.toml": "",
            "app/src/agents_app/chat.py": "",
            "app/tests/test_chat.py": "",
        }.items():
            (r / path).parent.mkdir(parents=True, exist_ok=True)
            (r / path).write_text(text)

    def paths(self, files):
        checks, lint = at.plan(self.root, files)
        return sorted((kind, path) for _, kind, path in checks), sorted(lint)

    def test_a_code_file_runs_its_nearest_suite_only(self):
        self.assertEqual(self.paths(["skills/alpha/scripts/tool.py"])[0], [("suite", "skills/alpha")])
        self.assertEqual(self.paths(["skills/task/harnesses/codex/scripts/codex_task.py"])[0],
                         [("suite", "skills/task/harnesses/codex")])

    def test_an_identical_guard_copy_runs_only_the_parity_check(self):
        self.assertEqual(self.paths(["skills/alpha/scripts/procguard.py"])[0],
                         [("file", "tests/test_procguard_copies.py")])
        self.assertEqual(self.paths(["skills/skill-design/scripts/procguard.py"])[0],
                         [("suite", "skills/skill-design")])

    def test_a_drifted_guard_copy_runs_its_suite(self):
        (self.root / "skills/alpha/scripts/procguard.py").write_text("GUARD = 2\n")
        self.assertEqual(self.paths(["skills/alpha/scripts/procguard.py"])[0], [("suite", "skills/alpha")])

    def test_hooks_map_to_their_tests(self):
        self.assertEqual(self.paths(["hooks/reaper.py"])[0], [("file", "tests/station-hooks/test-reaper.py")])
        self.assertEqual(self.paths(["hooks/_web_guard.py"])[0],
                         [("file", "tests/station-hooks/test-web-fetch-guard.py")])
        self.assertEqual(self.paths(["hooks/manifest.json"])[0], [("suite", "skills/agent-harness-configs-sync")])
        # a harness's own folder maps the same way; a folder with no manifest is not a harness
        self.assertEqual(self.paths(["hooks/claude-code/memory_lint.py"])[0],
                         [("file", "tests/station-hooks/test-memory-lint.py")])
        self.assertEqual(self.paths(["hooks/claude-code/manifest.json"])[0],
                         [("suite", "skills/agent-harness-configs-sync")])
        # the git dispatcher sits in hooks/ beside the agent hooks and maps to its own test
        self.assertEqual(self.paths(["hooks/dispatch"])[0], [("file", "tests/station-hooks/test-git-dispatch.py")])

    def test_docs_run_nothing_but_a_skill_md_gets_the_description_check(self):
        self.assertEqual(self.paths(["skills/alpha/references/notes.md"])[0], [])
        self.assertEqual(self.paths(["skills/alpha/SKILL.md"])[0],
                         [("file", "skills/skill-design/scripts/check_descriptions.py")])

    def test_a_pytest_project_runs_pytest(self):
        self.assertEqual(self.paths(["app/src/agents_app/chat.py"])[0], [("pytest", "app")])

    def test_checks_are_deduplicated_and_code_is_linted(self):
        checks, lint = self.paths(["skills/alpha/scripts/tool.py", "skills/alpha/tests/test_tool.py",
                                   "skills/alpha/scripts/procguard.py", "hooks/reaper.py"])
        self.assertEqual(checks, [("file", "tests/station-hooks/test-reaper.py"),
                                  ("file", "tests/test_procguard_copies.py"), ("suite", "skills/alpha")])
        self.assertEqual(lint, ["hooks/reaper.py", "skills/alpha/scripts/procguard.py",
                                "skills/alpha/scripts/tool.py", "skills/alpha/tests/test_tool.py"])

    def test_a_failure_names_its_failing_cases(self):
        unittest_out = ("..F.E\nFAIL: test_b (t.T.test_b)\nAssertionError: 1 != 2\n"
                        "ERROR: test_c (t.T.test_c)\nRan 5 tests in 0.1s\nFAILED (failures=1, errors=1)\n")
        self.assertEqual(at.describe(unittest_out, False),
                         "FAILED (failures=1, errors=1)\n    FAIL: test_b (t.T.test_b)\n    ERROR: test_c (t.T.test_c)")
        shell_out = "".join(f"FAIL [case-{i}] expected=deny got=pass\n" for i in range(25)) + "passed=496 failed=25\n"
        lines = at.describe(shell_out, False).splitlines()
        self.assertEqual((lines[0], lines[1], lines[-1], len(lines)),
                         ("passed=496 failed=25", "    FAIL [case-0] expected=deny got=pass",
                          "... and 5 more failing line(s)", 1 + at.MAX_FAIL_LINES + 1))
        self.assertEqual(at.describe("Ran 3 tests in 0.1s\nOK\n", True), "OK")

    def test_deleted_files_are_skipped(self):
        self.assertEqual(self.paths(["skills/alpha/scripts/gone.py"]), ([], []))

    def test_fingerprint_changes_only_with_what_the_check_reads(self):
        fp = lambda: at.fingerprint(self.root, "suite", "skills/alpha", [], "py")
        before = fp()
        (self.root / "skills/alpha/__pycache__").mkdir()
        (self.root / "skills/alpha/__pycache__/x.pyc").write_bytes(b"cache")
        (self.root / "skills/task/tests/test_task.py").write_text("other suite changed\n")
        self.assertEqual(fp(), before)
        (self.root / "skills/alpha/scripts/tool.py").write_text("x = 2\n")
        self.assertNotEqual(fp(), before)
        self.assertNotEqual(at.fingerprint(self.root, "suite", "skills/alpha", [], "other-py"), fp())


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True,
                          timeout=30).stdout.strip()


class OpenBuilds(unittest.TestCase):
    """A build with an open slice is unfinished work: wrap-up's test step names it and exits 1."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="open-builds-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        (self.root / "tasks/build").mkdir(parents=True)

    def ledger(self, slug, *states):
        slices = [{"n": i + 1, "title": f"t{i + 1}", "state": s} for i, s in enumerate(states)]
        path = self.root / f"tasks/build/{slug}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"slug": path.stem, "slices": slices}))

    def test_an_open_slice_is_named(self):
        self.ledger("b", "closed", "open")
        self.assertEqual(at.open_builds(self.root),
                         ["build b: S2 (t2) is still open; close it with slices.py, or set the build aside with"
                          " `slices.py park b --reason TEXT` when the user has stopped it"])

    def test_closed_builds_and_no_folder_are_clean(self):
        self.ledger("b", "closed", "closed")
        self.assertEqual(at.open_builds(self.root), [])
        self.ledger("_parked/c", "open")   # set aside with `slices.py park`: not this session's unfinished work
        self.assertEqual(at.open_builds(self.root), [])
        shutil.rmtree(self.root / "tasks")
        self.assertEqual(at.open_builds(self.root), [])

    def test_an_unreadable_ledger_is_named(self):
        (self.root / "tasks/build/b.json").write_text("{")
        (msg,) = at.open_builds(self.root)
        self.assertIn("tasks/build/b.json cannot be read", msg)

    def test_main_exits_1_with_an_open_build(self):
        self.ledger("b", "open")
        err = io.StringIO()
        with mock.patch.object(at, "repo_root", return_value=self.root), contextlib.redirect_stderr(err), \
                contextlib.redirect_stdout(io.StringIO()):
            rc = at.main(["--files", "README.md", "--list"])
        self.assertEqual(rc, 1)
        self.assertIn("build b: S1 (t1) is still open", err.getvalue())


class SessionFiles(unittest.TestCase):
    """Which files wrap-up tests: uncommitted ones plus those committed since the newer of the
    upstream and the last build's full-suite record, and none when only tasks/ changed since that
    record. Each case runs in a throwaway clone with an upstream."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="affected-")
        seed = Path(cls.tmp) / "seed"
        (seed / "tasks").mkdir(parents=True)
        (seed / "tasks/todo.md").write_text("# TODO\n")
        (seed / "tool.py").write_text("x = 1\n")
        git(seed.parent, "init", "-q", str(seed))
        for k, v in (("user.email", "t@example.org"), ("user.name", "t"), ("core.hooksPath", "/dev/null")):
            git(seed, "config", k, v)
        git(seed, "add", "-A")
        git(seed, "commit", "-qm", "base")
        git(seed.parent, "clone", "-q", "--bare", str(seed), str(Path(cls.tmp) / "origin.git"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        work = Path(tempfile.mkdtemp(prefix="clone-", dir=self.tmp))
        self.repo = work / "repo"
        git(work, "clone", "-q", str(Path(self.tmp) / "origin.git"), str(self.repo))
        for k, v in (("user.email", "t@example.org"), ("user.name", "t"), ("core.hooksPath", "/dev/null")):
            git(self.repo, "config", k, v)

    def commit(self, rel, text):
        (self.repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / rel).write_text(text)
        git(self.repo, "add", rel)
        git(self.repo, "commit", "-qm", f"edit {rel}")
        return git(self.repo, "rev-parse", "HEAD")

    def record(self, at_commit, exit_code=0, name="2026-01-01-build-b", final_at=None, cmd="make test"):
        """The ledger slices.py final archives: the full suite's record, and the final record naming
        the same commit."""
        return self.commit(f"tasks/reviews/{name}/ledger.json",
                           json.dumps({"slug": "b", "suite": {"cmd": cmd, "at": at_commit, "exit": exit_code},
                                       "final": {"at": at_commit if final_at is None else final_at}}))

    def test_committed_but_unpushed_code_is_tested(self):
        self.commit("lib.py", "y = 1\n")
        (self.repo / "new.py").write_text("z = 1\n")
        files, note = at.session_files(self.repo)
        self.assertEqual((files, note), (["lib.py", "new.py"], ""))

    def test_only_notes_since_the_suite_passed_runs_nothing_and_names_the_commit(self):
        self.commit("lib.py", "y = 1\n")
        passed = git(self.repo, "rev-parse", "HEAD")
        self.record(passed)
        self.commit("tasks/todo.md", "# TODO\n\n- notes\n")
        files, note = at.session_files(self.repo)
        self.assertEqual(files, [])
        self.assertEqual(note, f"full suite `make test` passed at {passed[:12]}"
                               " (tasks/reviews/2026-01-01-build-b/ledger.json); nothing outside tasks/"
                               " changed since: no tests run")

    def test_code_changed_after_the_suite_is_tested_and_nothing_before_it(self):
        self.commit("lib.py", "y = 1\n")
        self.record(git(self.repo, "rev-parse", "HEAD"))
        self.commit("fix.py", "f = 1\n")
        self.assertEqual(at.session_files(self.repo), (["fix.py", "tasks/reviews/2026-01-01-build-b/ledger.json"], ""))

    def test_a_failed_or_foreign_suite_record_is_ignored(self):
        self.commit("lib.py", "y = 1\n")
        self.record(git(self.repo, "rev-parse", "HEAD"), exit_code=1)
        self.record("0" * 40, name="2026-01-02-build-c")       # a commit this branch does not hold
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            files, note = at.session_files(self.repo)
        self.assertEqual(note, "")
        self.assertIn("lib.py", files)
        self.assertIn("skipping tasks/reviews/2026-01-02-build-c/ledger.json", err.getvalue())

    def test_a_suite_pass_followed_by_plan_only_commits_before_the_review_still_counts(self):
        """slices.py final accepts the review after tasks/-only commits, so the ledger's final
        commit can sit past its suite run; that suite pass still covers the code."""
        self.commit("lib.py", "y = 1\n")
        passed = git(self.repo, "rev-parse", "HEAD")
        reviewed = self.commit("tasks/SPEC-X.md", "# plan, one row added\n")
        self.record(passed, final_at=reviewed)
        files, note = at.session_files(self.repo)
        self.assertEqual(files, [])
        self.assertIn(f"passed at {passed[:12]}", note)

    def test_a_suite_pass_followed_by_code_before_the_final_record_is_ignored(self):
        self.commit("lib.py", "y = 1\n")
        passed = git(self.repo, "rev-parse", "HEAD")
        reviewed = self.commit("more.py", "m = 1\n")
        self.record(passed, final_at=reviewed)
        files, note = at.session_files(self.repo)
        self.assertEqual(note, "")
        self.assertIn("more.py", files)

    def test_a_code_file_moved_into_tasks_before_the_review_is_not_plan_only(self):
        self.commit("lib.py", "y = 1\n")
        passed = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "mv", "lib.py", "tasks/lib.py")
        git(self.repo, "commit", "-qm", "move")
        self.record(passed, final_at=git(self.repo, "rev-parse", "HEAD"))
        self.assertEqual(at.session_files(self.repo)[1], "")

    def test_a_record_that_is_not_its_own_final_commit_is_ignored(self):
        """A revision name such as HEAD resolves to HEAD itself and would skip every test, so only
        the full commit id the ledger's own final record names counts."""
        self.commit("lib.py", "y = 1\n")
        head = git(self.repo, "rev-parse", "HEAD")
        self.record("HEAD", final_at="HEAD", name="2026-01-01-build-b")
        self.record(head, final_at="1" * 40, name="2026-01-02-build-c")
        self.record(head[:12], final_at=head[:12], name="2026-01-03-build-d")
        files, note = at.session_files(self.repo)
        self.assertEqual(note, "")
        self.assertIn("lib.py", files)

    def test_no_upstream_is_said(self):
        git(self.repo, "branch", "--unset-upstream")
        self.commit("lib.py", "y = 1\n")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            files, note = at.session_files(self.repo)
        self.assertEqual((files, note), ([], ""))
        self.assertIn("no upstream", err.getvalue())

    def test_the_recorded_command_is_printed_without_control_characters(self):
        self.commit("lib.py", "y = 1\n")
        self.record(git(self.repo, "rev-parse", "HEAD"), cmd="make test\x1b[2J\n")
        files, note = at.session_files(self.repo)
        self.assertEqual(files, [])
        self.assertIn("full suite `make test?[2J?` passed", note)


if __name__ == "__main__":
    unittest.main()
