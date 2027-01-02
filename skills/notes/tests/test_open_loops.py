"""open_loops.py names the chores a session must close before its handoff: uncommitted work,
commits its upstream lacks, a branch with no upstream, and unread agent mail. One small repo
with a bare remote is built once per class; each case changes it and puts it back."""
from __future__ import annotations

import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "open_loops.py"
sys.path.insert(0, str(SCRIPT.parent))
import open_loops  # noqa: E402

GIT_ENV = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t",
               GIT_AUTHOR_EMAIL="t@example.invalid", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True,
                          env=GIT_ENV, timeout=30).stdout.strip()


class OpenLoops(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.remote = cls.tmp / "remote.git"
        cls.repo = cls.tmp / "repo"
        git(cls.tmp, "init", "-q", "--bare", str(cls.remote))
        git(cls.tmp, "init", "-q", "-b", "develop", str(cls.repo))
        (cls.repo / "README.md").write_text("x\n")
        git(cls.repo, "add", "README.md")
        git(cls.repo, "commit", "-q", "-m", "first")
        git(cls.repo, "remote", "add", "origin", str(cls.remote))
        git(cls.repo, "push", "-q", "-u", "origin", "develop")
        cls.inbox = cls.repo / ".claude" / "inbox"
        (cls.inbox / "processed").mkdir(parents=True)
        (cls.inbox / "HOW-TO-AGENT-MAIL.md").write_text("guide\n")
        (cls.inbox / "processed" / "20260101000000-001__old.md").write_text("done\n")
        (cls.repo / ".gitignore").write_text(".claude/\n")
        git(cls.repo, "add", ".gitignore")
        git(cls.repo, "commit", "-q", "-m", "ignore")
        git(cls.repo, "push", "-q")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def run_main(self, *args: str):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = open_loops.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_a_clean_pushed_repo_with_only_processed_mail_has_no_open_loops(self):
        code, out, _ = self.run_main("--repo", str(self.repo))
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), "no open loops")

    def test_uncommitted_work_is_an_open_loop(self):
        scratch = self.repo / "scratch.txt"
        scratch.write_text("left behind\n")
        self.addCleanup(scratch.unlink)
        code, out, _ = self.run_main("--repo", str(self.repo))
        self.assertEqual(code, 1)
        self.assertIn("uncommitted: 1 path (scratch.txt): identify session changes before any authorized commit", out)

    def test_a_modified_tracked_file_is_named_by_its_full_path(self):
        readme = self.repo / "README.md"
        readme.write_text("changed\n")
        self.addCleanup(readme.write_text, "x\n")
        code, out, _ = self.run_main("--repo", str(self.repo))
        self.assertEqual(code, 1)
        self.assertIn("uncommitted: 1 path (README.md):", out)

    def test_commits_the_upstream_lacks_are_an_open_loop(self):
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "unpushed")
        self.addCleanup(git, self.repo, "reset", "-q", "--hard", "HEAD~1")
        code, out, _ = self.run_main("--repo", str(self.repo))
        self.assertEqual(code, 1)
        self.assertIn("unpushed: develop is 1 commit ahead of origin/develop: leave local unless a push is authorized", out)

    def test_a_branch_with_no_upstream_is_an_open_loop(self):
        git(self.repo, "checkout", "-q", "-b", "side")
        self.addCleanup(git, self.repo, "branch", "-q", "-D", "side")
        self.addCleanup(git, self.repo, "checkout", "-q", "develop")
        code, out, _ = self.run_main("--repo", str(self.repo))
        self.assertEqual(code, 1)
        self.assertIn("unpushed: side has no upstream: confirm the intended remote before any push", out)

    def test_unread_agent_mail_is_an_open_loop(self):
        mail = self.inbox / "20261214000000-001__hello.md"
        mail.write_text("---\nstatus: unread\n---\n")
        self.addCleanup(mail.unlink)
        code, out, _ = self.run_main("--repo", str(self.repo))
        self.assertEqual(code, 1)
        self.assertIn("mail: 1 unprocessed message in .claude/inbox: report pending mail for agent-mail", out)

    def test_a_folder_that_is_not_a_git_repo_is_refused_with_the_fix(self):
        code, _, err = self.run_main("--repo", str(self.tmp))
        self.assertEqual(code, 2)
        self.assertIn("is not a git work tree", err)

    def test_a_git_failure_is_refused_with_exit_2_not_read_as_clean(self):
        real = open_loops.git

        def broken(repo, *args):
            run = real(repo, *args)
            if args[:1] == ("rev-list",):
                return subprocess.CompletedProcess(run.args, 128, "", "fatal: bad revision")
            return run
        open_loops.git = broken
        self.addCleanup(setattr, open_loops, "git", real)
        code, out, err = self.run_main("--repo", str(self.repo))
        self.assertEqual((code, out), (2, ""))
        self.assertIn("open_loops: could not verify: git rev-list --count @{u}..HEAD failed: fatal: bad revision", err)

    def test_a_git_timeout_is_refused_with_exit_2(self):
        real = open_loops.git

        def slow(repo, *args):
            raise subprocess.TimeoutExpired(["git", *args], 30)
        open_loops.git = slow
        self.addCleanup(setattr, open_loops, "git", real)
        code, _, err = self.run_main("--repo", str(self.repo))
        self.assertEqual(code, 2)
        self.assertIn("open_loops: could not verify:", err)
        self.assertIn("timed out after 30 seconds", err)

    def test_the_entry_point_runs_and_exits_with_the_verdict(self):
        run = subprocess.run([sys.executable, str(SCRIPT), "--repo", str(self.repo)], capture_output=True,
                             text=True, env=GIT_ENV, timeout=30)
        self.assertEqual((run.returncode, run.stdout.strip()), (0, "no open loops"))


SPEC = """# SPEC: export

Station: all

Status: approved by the user 2026-01-01. Next slice: S1.

## The user's words (2026-01-01, verbatim)

- "I want the report as a CSV file I can open in a spreadsheet"

## Requirements

- R1. "the report as a CSV file" - `report --csv` writes CSV.

## Plan

| Slice | Requirements | Real | Accept |
|---|---|---|---|
| S1 csv writer on the real export | R1 | yes | `python3 -m unittest discover -s tests` |
"""

HANDOFF = """# Handoff

Station: all

## Next

**Build the export, starting at slice S1** (`tasks/SPEC-EXPORT.md`, row S1).

- First step: `/build`.
- Done when S1's command passes.

## State (by command)

- `develop` equals `origin/develop` (`git status -sb`).

## Later - not the next session's work

- Everything else waits.
"""


class Handoff(unittest.TestCase):
    """The note itself: one Next item, its spec checks clean and is approved, every State line names
    the command that showed it. A handoff that hands over a chore is an open loop."""

    def loops(self, handoff: str | None = HANDOFF, spec: str | None = SPEC) -> list[str]:
        with tempfile.TemporaryDirectory() as tmp:
            tasks = Path(tmp) / "tasks"
            tasks.mkdir()
            if handoff is not None:
                (tasks / "handoff.md").write_text(handoff)
            if spec is not None:
                (tasks / "SPEC-EXPORT.md").write_text(spec)
            return open_loops.handoff_loops(Path(tmp))

    def test_a_focused_handoff_on_an_approved_clean_spec_has_no_loops(self):
        self.assertEqual(self.loops(), [])

    def test_no_handoff_yet_is_not_a_loop(self):
        self.assertEqual(self.loops(handoff=None), [])

    def test_a_handoff_with_no_next_section_is_a_loop(self):
        self.assertEqual(self.loops(HANDOFF.replace("## Next", "## Soon")),
                         ["handoff: tasks/handoff.md has no Next section: name the one item the next session starts"])

    def test_two_next_items_is_a_loop(self):
        two = HANDOFF.replace("- First step", "**Also fix the docs.**\n\n- First step")
        self.assertEqual(self.loops(two), ["handoff: Next holds 2 items: keep one, move the rest to Later"])

    def test_handoff_checks_status_without_repeating_the_spec_audit(self):
        # The spec suite tests verbatim quotations. A handoff only needs the decision.
        self.assertEqual(self.loops(spec="Status: approved by the user"), [])
        [loop] = self.loops(spec="# Export")
        self.assertIn("no Status line", loop)

    def test_a_spec_in_building_or_queued_state_is_approved(self):
        for status in (
            "Status: building, S1 left (2026-01-01)",
            "Status: queued after SPEC-OTHER.md, S1 left (2026-01-01)",
        ):
            with self.subTest(status=status):
                self.assertEqual(self.loops(spec=SPEC.replace("Status: approved by the user 2026-01-01. Next slice: S1.", status)), [])

    def test_pending_signoff_can_be_handed_over_but_not_rebuilt(self):
        status = "Status: built, awaiting sign-off (2026-01-01)"
        handoff = "## Next\n**Await user sign-off** on tasks/SPEC-EXPORT.md"
        self.assertEqual(self.loops(handoff, status), [])
        [loop] = self.loops(handoff + "\n- Run /build", status)
        self.assertIn("sign-off", loop)
        [loop] = self.loops(spec=status)
        self.assertIn("sign-off", loop)
        self.assertNotIn("not approved", loop)

    def test_a_parked_draft_or_partial_spec_is_flagged(self):
        for status in (
            "Status: parked, set aside (2026-01-01)",
            "Status: draft, not approved (2026-01-01)",
            "Status: building, except R2 (proposed, waiting for the user).",
        ):
            with self.subTest(status=status):
                [loop] = self.loops(spec=SPEC.replace("Status: approved by the user 2026-01-01. Next slice: S1.", status))
                self.assertIn("is not approved", loop)

    def test_a_spec_not_yet_approved_is_a_decision_to_ask_now(self):
        draft = SPEC.replace("Status: approved by the user 2026-01-01.", "Status: proposed, waiting for the user.")
        self.assertEqual(self.loops(spec=draft),
                         ["handoff: tasks/SPEC-EXPORT.md is not approved (Status: proposed, waiting for the user. "
                          "Next slice: S1.): ask the user now, or name it in Next as the decision that blocks it"])

    def test_a_partly_approved_spec_is_not_approved(self):
        part = SPEC.replace("Status: approved by the user 2026-01-01.",
                            "Status: approved by the user 2026-01-01, except R2 (proposed, waiting for the user).")
        [loop] = self.loops(spec=part)
        self.assertTrue(loop.startswith("handoff: tasks/SPEC-EXPORT.md is not approved (Status: approved by the user "
                                        "2026-01-01, except R2"), loop)

    def test_a_named_spec_that_does_not_exist_is_a_loop(self):
        self.assertEqual(self.loops(spec=None),
                         ["handoff: Next names tasks/SPEC-EXPORT.md, which does not exist: fix the pointer"])

    def test_a_state_line_with_no_command_is_a_loop(self):
        noisy = HANDOFF.replace("(`git status -sb`).", "(`git status -sb`).\n- The build ledger is uncommitted on purpose.")
        self.assertEqual(self.loops(noisy), ["handoff: State line names no command (- The build ledger is uncommitted "
                                             "on purpose.): show it by a command, or close it now"])


if __name__ == "__main__":
    unittest.main()
