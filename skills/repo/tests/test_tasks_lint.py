"""tasks_lint tests. One temporary git repo per case, built from a shared committed template."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL / "scripts"))
import tasks_lint as tl  # noqa: E402

FRESH = "# SPEC-A\n\nStation: all\n\nStatus: slice 2 left (2026-12-07).\n"
OLD = "Sat, 1 Nov 2025 12:00:00 +0000"


def git(root: Path, *args: str, date: str | None = None) -> None:
    env = dict(os.environ, GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date) if date else None
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, timeout=30, env=env)


class Lint(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = tempfile.TemporaryDirectory()
        cls.template = Path(cls.base.name) / "template"
        (cls.template / "tasks").mkdir(parents=True)
        git(cls.template, "init", "-q", "-b", "develop")
        git(cls.template, "config", "user.email", "t@example.org")
        git(cls.template, "config", "user.name", "t")
        (cls.template / "tasks" / "plan.md").write_text("x\n" * 200)
        (cls.template / "tasks" / "handoff.md").write_text("x\n" * 60)
        (cls.template / "tasks" / "SPEC-A.md").write_text(FRESH)
        git(cls.template, "add", "-A")
        git(cls.template, "commit", "-q", "-m", "base")

    @classmethod
    def tearDownClass(cls):
        cls.base.cleanup()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "repo"
        shutil.copytree(self.template, self.root)

    def commit(self, rel: str, text: str, date: str | None = None) -> None:
        (self.root / rel).write_text(text)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", rel, date=date)

    def test_clean_at_the_budgets(self):
        self.assertEqual(tl.findings(self.root, 7), [])

    def test_a_loose_file_left_in_tasks_is_named_once_it_goes_stale(self):
        """Seen 2026-12-21: audits, requests, patches and logs sat directly in tasks/ for a week, where
        only the plan, the handoff, standing references and specs being built belong."""
        self.commit("tasks/audit-skill-reads-2025-11-01.md", "# Audit\n", date=OLD)
        self.commit("tasks/retry.patch", "x\n", date=OLD)
        self.commit("tasks/PUBLISHING.md", "# Publishing\n", date=OLD)       # a standing reference stays
        self.commit("tasks/AGENTS.md", "# Rules\n", date=OLD)
        self.commit("tasks/request-today.md", "# Request\n")                 # written this week: not stale yet
        found = tl.findings(self.root, 7)
        self.assertEqual(len(found), 2, found)
        self.assertEqual(sorted(f.split(":")[0] for f in found), ["tasks/audit-skill-reads-2025-11-01.md", "tasks/retry.patch"])
        for f in found:
            self.assertIn("tasks/completed/", f)
            self.assertIn("tasks/backlog/", f)

    def test_pending_signoff_is_active_until_stale(self):
        for status in ("built, awaiting sign-off", "built and verified; awaiting user sign-off"):
            with self.subTest(status=status):
                self.commit("tasks/SPEC-A.md", f"Status: {status} (2026-12-16)\n")
                self.assertEqual(tl.findings(self.root, 7), [])
        self.commit("tasks/SPEC-A.md", "Status: built, awaiting sign-off (2025-11-01)\n", date=OLD)
        [finding] = tl.findings(self.root, 7)
        self.assertIn("untouched", finding)
        self.assertIn("sign-off", finding)
        self.assertNotIn("park it", finding)

    def test_a_spec_whose_status_says_it_is_finished_or_parked_is_named_at_once(self):
        """Seen 2026-12-20: three specs sat in tasks/ for days saying, in their own Status lines, that
        nothing was being built. A fresh touch date must not hide that."""
        for status in ("signed off (2026-12-16)", "built and verified (2026-12-16)",
                       "parked (2026-12-16)",
                       "approved 2026-12-16, with the remaining scope parked. No open build.",
                       "superseded by SPEC-B (2026-12-20)"):
            with self.subTest(status=status):
                self.commit("tasks/SPEC-A.md", f"# SPEC-A\n\nStation: all\n\nStatus: {status}\n")
                found = tl.findings(self.root, 7)
                self.assertEqual(len(found), 1, found)
                self.assertIn("tasks/SPEC-A.md", found[0])
                self.assertIn("completed/", found[0])
        for status in ("slice 2 left (2026-12-07).", "provisionally approved by the user on 2026-12-20; S4 next.",
                       "approved (2026-12-17); building S3; the prerequisite is complete."):
            with self.subTest(status=status):
                self.commit("tasks/SPEC-A.md", f"# SPEC-A\n\nStation: all\n\nStatus: {status}\n")
                self.assertEqual(tl.findings(self.root, 7), [])

    def test_parked_specs_are_checked_too(self):
        today = time.strftime("%Y-%m-%d")
        backlog = self.root / "tasks" / "backlog"
        backlog.mkdir()
        (backlog / "backlog.md").write_text("- `SPEC-NOSTATUS.md`: x\n- `SPEC-OLD.md`: x\n- `SPEC-OK.md`: slice 2 left\n")
        (backlog / "SPEC-NOSTATUS.md").write_text("# SPEC\n\nStation: all\n")
        (backlog / "SPEC-OLD.md").write_text("# SPEC\n\nStatus: slice 2 left (2025-11-01).\n")
        (backlog / "SPEC-OK.md").write_text(f"# SPEC\n\nStatus: slice 2 left ({today}).\n")
        (backlog / "SPEC-UNLISTED.md").write_text(f"# SPEC\n\nStatus: slice 2 left ({today}).\n")
        found = tl.findings(self.root, 7)
        self.assertEqual(len(found), 3, found)
        self.assertTrue(found[0].startswith("tasks/backlog/SPEC-NOSTATUS.md: parked with no dated Status: line"))
        self.assertTrue(found[1].startswith("tasks/backlog/SPEC-OLD.md: its Status is dated "))
        self.assertIn("past the 30 days", found[1])
        self.assertTrue(found[2].startswith("tasks/backlog/SPEC-UNLISTED.md: not named in tasks/backlog/backlog.md"))
        # the age limit is the flag's, and a date that is not one counts as no date
        self.assertEqual(len(tl.findings(self.root, 7, parked_days=100000)), 2)
        (backlog / "SPEC-OK.md").write_text("# SPEC\n\nStatus: slice 2 left (2026-13-40).\n")
        self.assertTrue(any(f.startswith("tasks/backlog/SPEC-OK.md: parked with no dated Status") for f in tl.findings(self.root, 7)))
        # a date in the future never ages, so it is a finding; a longer name does not list a shorter one
        (backlog / "SPEC-OK.md").write_text("# SPEC\n\nStatus: slice 2 left (2999-01-01).\n")
        self.assertTrue(any(f.startswith("tasks/backlog/SPEC-OK.md: its Status is dated in the future") for f in tl.findings(self.root, 7)))
        (backlog / "SPEC-OK.md").write_text(f"# SPEC\n\nStatus: slice 2 left ({today}).\n")
        (backlog / "backlog.md").write_text("- `SPEC-NOSTATUS.md` `SPEC-OLD.md` `SPEC-UNLISTED.md` `X-SPEC-OK.md`\n")
        self.assertTrue(any(f.startswith("tasks/backlog/SPEC-OK.md: not named in") for f in tl.findings(self.root, 7)))

    def test_over_budget_hot_files(self):
        (self.root / "tasks" / "handoff.md").write_text("x\n" * 61)
        (self.root / "tasks" / "plan.md").write_text("x\n" * 201)
        found = tl.findings(self.root, 7)
        self.assertEqual(len(found), 2)
        self.assertTrue(found[0].startswith("tasks/plan.md: 201 lines, over its budget of 200."))
        self.assertTrue(found[1].startswith("tasks/handoff.md: 61 lines, over its budget of 60."))

    def test_status_line_missing_or_undated(self):
        self.commit("tasks/SPEC-B.md", "# B\n\nStation: all\n")
        self.commit("tasks/SPEC-C.md", "# C\n\nStatus: building\n")
        self.commit("tasks/SPEC-D.md", "# D\n\n**Status (2026-12-02, desktop close):** ok\n")
        found = tl.findings(self.root, 7)
        self.assertEqual([f.split(":")[0] for f in found], ["tasks/SPEC-B.md", "tasks/SPEC-C.md"])
        self.assertIn("no dated Status: line", found[0])

    def test_stale_spec_is_named_and_an_edit_makes_it_fresh(self):
        self.commit("tasks/SPEC-OLD.md", FRESH, date=OLD)
        found = tl.findings(self.root, 7)
        self.assertEqual(len(found), 1)
        self.assertRegex(found[0], r"^tasks/SPEC-OLD\.md: untouched for \d+ days")
        (self.root / "tasks" / "SPEC-OLD.md").write_text(FRESH + "more\n")
        self.assertEqual(tl.findings(self.root, 7), [])

    def test_untracked_spec_counts_as_touched(self):
        (self.root / "tasks" / "SPEC-NEW.md").write_text(FRESH)
        self.assertEqual(tl.findings(self.root, 7), [])

    def test_uncommitted_edit_to_an_old_non_ascii_spec_counts_as_touched(self):
        self.commit("tasks/SPEC-CAFÉ.md", FRESH, date=OLD)
        self.assertEqual(len(tl.findings(self.root, 7)), 1)
        (self.root / "tasks" / "SPEC-CAFÉ.md").write_text(FRESH + "edit\n")
        self.assertEqual(tl.findings(self.root, 7), [])

    def test_gitignored_tasks_falls_back_to_the_file_time(self):
        self.commit(".gitignore", "tasks/SPEC-IGN*\n")
        spec = self.root / "tasks" / "SPEC-IGNORED.md"
        spec.write_text(FRESH)
        self.assertEqual(tl.findings(self.root, 7), [])
        os.utime(spec, (1_700_000_000, 1_700_000_000))
        found = tl.findings(self.root, 7)
        self.assertEqual(len(found), 1)
        self.assertRegex(found[0], r"^tasks/SPEC-IGNORED\.md: untouched for \d+ days")

    def test_cli_exit_codes(self):
        script = str(SKILL / "scripts" / "tasks_lint.py")
        run = lambda *a: subprocess.run([sys.executable, script, *a], capture_output=True, text=True, timeout=30)
        self.assertEqual(run(str(self.root)).returncode, 0)
        self.commit("tasks/SPEC-OLD.md", "# old\n", date=OLD)
        p = run(str(self.root))
        self.assertEqual(p.returncode, 1)
        self.assertIn("2 finding(s) over 2 spec(s)", p.stderr)
        empty = Path(self.tmp.name) / "empty"
        empty.mkdir()
        p = run(str(empty))
        self.assertEqual((p.returncode, p.stdout.strip()), (0, f"tasks_lint: {empty.resolve()} has no tasks/ folder; nothing to check."))
        p = run(str(self.root / "tasks"))                 # the tasks/ folder itself: its repo is checked
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("checking its repo", p.stderr)
        (empty / "tasks").mkdir()
        p = run(str(empty))
        self.assertEqual(p.returncode, 2)
        self.assertIn("could not check", p.stderr)
        self.assertEqual(run(str(self.root), "--days", "0").returncode, 2)


if __name__ == "__main__":
    unittest.main()
