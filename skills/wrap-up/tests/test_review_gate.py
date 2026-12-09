#!/usr/bin/env python3
"""Tests for review_gate.py - stdlib only.

    python3 -m unittest discover skills/wrap-up/tests

Each test builds a throwaway repository. The property that matters is that a
review closed over a tree passes until something in the tree changes, and that
an open finding never closes.
"""

from __future__ import annotations

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "review_gate.py"

GIT_ENV = {
    "GIT_AUTHOR_NAME": "test", "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_COMMITTER_NAME": "test", "GIT_COMMITTER_EMAIL": "test@example.com",
    "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null",
    "PATH": "/usr/bin:/bin:/usr/local/bin",
}


class GateCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.git("init", "-q")
        (self.root / "a.txt").write_text("one\n")
        self.git("add", "a.txt")
        self.git("commit", "-qm", "init")
        (self.root / "a.txt").write_text("two\n")

    def tearDown(self):
        self._tmp.cleanup()

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.root, env=GIT_ENV, check=True, timeout=30,
                       capture_output=True)

    def gate(self, *args, cwd=None):
        return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=cwd or self.root, env=GIT_ENV,
                              capture_output=True, text=True, timeout=60)

    def findings(self, items):
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        with handle:
            json.dump(items, handle)
        self.addCleanup(Path(handle.name).unlink)
        return handle.name

    def test_no_closed_review_means_review(self):
        self.assertEqual(self.gate("check").returncode, 1)

    def test_settled_review_passes_until_the_tree_changes(self):
        settled = self.findings([{"finding": "x", "status": "fixed"},
                                 {"finding": "y", "status": "dismissed", "reason": "by design"}])
        self.assertEqual(self.gate("close", settled).returncode, 0)
        self.assertEqual(self.gate("check").returncode, 0)
        (self.root / "b.txt").write_text("new\n")
        out = self.gate("check")
        self.assertEqual(out.returncode, 1)
        self.assertIn("b.txt", out.stdout)
        self.assertNotIn("a.txt", out.stdout)

    def test_an_edit_to_a_file_git_was_told_to_overlook_still_reopens_the_review(self):
        (self.root / "b.txt").write_text("kept\n")
        self.git("add", "b.txt")
        self.git("commit", "-qm", "two files")
        for flag, name in (("--assume-unchanged", "a.txt"), ("--skip-worktree", "b.txt")):
            with self.subTest(flag=flag):
                self.git("update-index", flag, name)
                self.assertEqual(self.gate("close", self.findings([])).returncode, 0)
                self.assertEqual(self.gate("check").returncode, 0)
                (self.root / name).write_text(f"edited after the close, under {flag}\n")
                out = self.gate("check")
                self.assertEqual(out.returncode, 1, out.stdout)
                self.assertIn(name, out.stdout)
        # the marks themselves are left as the user set them
        tags = subprocess.run(["git", "ls-files", "-v"], cwd=self.root, env=GIT_ENV, capture_output=True,
                              text=True, timeout=30).stdout.split()
        self.assertEqual(tags, ["h", "a.txt", "S", "b.txt"])

    def test_a_marked_file_elsewhere_in_the_tree_counts_when_the_gate_runs_in_a_subfolder(self):
        for name in ("docs/guide.md", "tools/x.py"):
            (self.root / name).parent.mkdir()
            (self.root / name).write_text("first\n")
        self.git("add", "docs", "tools")
        self.git("commit", "-qm", "two folders")
        self.git("update-index", "--assume-unchanged", "tools/x.py")
        docs = self.root / "docs"
        self.assertEqual(self.gate("close", self.findings([]), cwd=docs).returncode, 0)
        self.assertEqual(self.gate("check", cwd=docs).returncode, 0)
        (self.root / "tools" / "x.py").write_text("edited after the close\n")
        out = self.gate("check", cwd=docs)
        self.assertEqual(out.returncode, 1, out.stdout)
        self.assertIn("tools/x.py", out.stdout)

    def test_a_file_outside_a_sparse_checkout_that_came_back_edited_reopens_the_review(self):
        for name in ("in/a.txt", "out/b.txt"):
            (self.root / name).parent.mkdir()
            (self.root / name).write_text("first\n")
        self.git("add", "in", "out")
        self.git("commit", "-qm", "two folders")
        for index_kind in ("--no-sparse-index", "--sparse-index"):
            with self.subTest(index=index_kind):
                self.git("sparse-checkout", "set", "--cone", index_kind, "in")
                self.assertFalse((self.root / "out").exists())            # the checkout dropped it
                self.assertEqual(self.gate("close", self.findings([])).returncode, 0)
                out = self.gate("check")
                self.assertEqual(out.returncode, 0, out.stdout + out.stderr)   # absent both times: the same tree
                (self.root / "out").mkdir()
                (self.root / "out" / "b.txt").write_text("brought back and edited\n")
                out = self.gate("check")
                self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
                self.assertIn("out/b.txt", out.stdout)
                self.git("sparse-checkout", "disable")
                self.git("checkout", "--", "out")

    def test_an_edit_the_repos_own_settings_hide_from_git_still_reopens_the_review(self):
        import os
        # the entry is older than the index, so git's own check for a just-written file does not apply
        target, then = self.root / "c.txt", 1_700_000_000
        target.write_text("12345\n")
        os.utime(target, (then, then))
        self.git("add", "c.txt")
        self.git("commit", "-qm", "c")
        self.git("config", "core.trustctime", "false")
        self.git("config", "core.checkStat", "minimal")
        self.assertEqual(self.gate("close", self.findings([])).returncode, 0)
        target.write_text("54321\n")                             # the same size, and the old time put back
        os.utime(target, (then, then))
        status = subprocess.run(["git", "status", "--porcelain"], cwd=self.root, env=GIT_ENV, capture_output=True,
                                text=True, timeout=30).stdout
        self.assertNotIn("c.txt", status)                        # the premise: git itself overlooks the edit
        out = self.gate("check")
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        self.assertIn("c.txt", out.stdout)

    def test_a_repo_with_no_index_yet_is_hashed_from_its_files(self):
        with tempfile.TemporaryDirectory() as fresh:
            subprocess.run(["git", "init", "-q"], cwd=fresh, env=GIT_ENV, check=True, timeout=30, capture_output=True)
            (Path(fresh) / "new.txt").write_text("one\n")
            self.assertEqual(self.gate("close", self.findings([]), cwd=fresh).returncode, 0)
            self.assertEqual(self.gate("check", cwd=fresh).returncode, 0)
            (Path(fresh) / "new.txt").write_text("two\n")
            out = self.gate("check", cwd=fresh)
            self.assertEqual((out.returncode, "new.txt" in out.stdout), (1, True), out.stdout + out.stderr)

    def test_a_git_failure_is_said_and_never_a_pass(self):
        with tempfile.TemporaryDirectory() as elsewhere:         # not a repository
            for args in (["check"], ["close", self.findings([])]):
                out = self.gate(*args, cwd=elsewhere)
                self.assertEqual((out.returncode, out.stdout), (2, ""), out.stderr)
                self.assertIn("review_gate: `git rev-parse --absolute-git-dir` failed (fatal: not a git repository",
                              out.stderr)
                self.assertIn("nothing was recorded and no review was passed", out.stderr)

    def test_a_commit_alone_does_not_reopen_the_review(self):
        self.git("add", "a.txt")
        self.assertEqual(self.gate("close", self.findings([])).returncode, 0)
        self.git("commit", "-qm", "work")
        self.assertEqual(self.gate("check").returncode, 0)

    def test_staging_an_unreviewed_file_reopens_the_review(self):
        (self.root / "b.txt").write_text("on disk all along\n")
        self.assertEqual(self.gate("close", self.findings([])).returncode, 0)
        self.git("add", "b.txt")
        out = self.gate("check")
        self.assertEqual(out.returncode, 1)
        self.assertIn("staged set", out.stdout)

    def test_close_needs_a_findings_file(self):
        self.assertEqual(self.gate("close").returncode, 2)

    def test_close_refuses_an_unreadable_findings_file(self):
        # In-process: close() refuses before it touches git or writes the record.
        sys.path.insert(0, str(SCRIPT.parent))
        self.addCleanup(sys.path.remove, str(SCRIPT.parent))
        import review_gate
        for content in (None, "not json", '{"finding": "x"}', "{}", '""', "5", '["x"]', "[null]"):
            with self.subTest(content=content):
                path = str(self.root / "missing.json")
                if content is not None:
                    path = self.findings([])
                    Path(path).write_text(content)
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    self.assertEqual(review_gate.close(path), 2)
                self.assertIn(f"cannot read findings from {path}", err.getvalue())

    def test_open_or_unexplained_findings_do_not_close(self):
        for item in ({"finding": "x", "status": "open"},
                     {"finding": "x", "status": "dismissed"}):
            self.assertEqual(self.gate("close", self.findings([item])).returncode, 1)
        self.assertEqual(self.gate("check").returncode, 1)

    def test_the_real_index_is_untouched(self):
        (self.root / "b.txt").write_text("new\n")
        self.gate("close", self.findings([]))
        status = subprocess.run(["git", "status", "--porcelain"], cwd=self.root, env=GIT_ENV,
                                capture_output=True, text=True, timeout=30).stdout
        self.assertIn("?? b.txt", status)
        self.assertIn(" M a.txt", status)


if __name__ == "__main__":
    unittest.main()
