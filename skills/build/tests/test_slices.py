"""slices.py: a slice closes only when its work is committed and its acceptance command passes;
the build finishes only when every slice passes again at HEAD and a review of all of them says
pass. Each case runs in a throwaway git repo."""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import slices  # noqa: E402


def sh(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, timeout=30)


class Slices(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.template_dir = tempfile.mkdtemp(prefix="slices-template-")
        t = Path(cls.template_dir) / "repo"
        (t / "tasks").mkdir(parents=True)
        (t / "tasks/todo.md").write_text("# TODO\n\n- write the parser\n")
        (t / "app.txt").write_text("v1\n")
        sh(t, "init", "-q")
        sh(t, "config", "user.email", "t@example.org")
        sh(t, "config", "user.name", "t")
        sh(t, "config", "core.hooksPath", "/dev/null")   # the station's own commit gates are not under test
        sh(t, "add", "-A")
        sh(t, "commit", "-qm", "base")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.template_dir, ignore_errors=True)

    def setUp(self):
        tmp = tempfile.mkdtemp(prefix="slices-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        self.repo = Path(tmp) / "repo"
        shutil.copytree(Path(self.template_dir) / "repo", self.repo)
        # the harness config the Bash guards are read from: empty unless a test writes one
        self.config = Path(tmp) / "config"
        self.config.mkdir()
        env = mock.patch.dict("os.environ", {"CLAUDE_CONFIG_DIR": str(self.config)})
        env.start()
        self.addCleanup(env.stop)

    def call(self, *argv: str) -> tuple[int, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = slices.main(["--repo", str(self.repo), *argv])
        return rc, out.getvalue() + err.getvalue()

    def commit(self, rel: str, text: str) -> None:
        (self.repo / rel).write_text(text)
        sh(self.repo, "add", rel)
        sh(self.repo, "commit", "-qm", f"edit {rel}")

    def head(self) -> str:
        return subprocess.run(["git", "-C", str(self.repo), "rev-parse", "HEAD"], capture_output=True,
                              text=True, check=True).stdout.strip()[:12]

    def close(self, n: int, verdict: str = "pass", **over) -> tuple[int, str]:
        """close with a per-slice review of S<n> at HEAD, as the build-reviewer writes it."""
        body = {"slice": f"S{n}", "at": self.head(), "verdict": verdict, "reason": "r", **over}
        return self.call("close", "b", "--review", str(self.review(body)))

    def test_a_slice_closes_only_when_committed_and_its_command_passes(self):
        self.assertEqual(self.call("start", "b", "v2", "--accept", "grep -q v2 app.txt")[0], 0)
        rc, out = self.call("start", "b", "another", "--accept", "true")
        self.assertEqual(rc, 1)
        self.assertIn("S1 (v2) is still open", out)
        (self.repo / "app.txt").write_text("v2\n")
        rc, out = self.call("close", "b")
        self.assertEqual(rc, 1)
        self.assertIn("S1's work is not committed", out)
        self.commit("app.txt", "v3\n")
        rc, out = self.call("close", "b")
        self.assertEqual(rc, 1)
        self.assertIn("S1's acceptance command exited 1", out)
        self.assertIn("exit: 1", (self.repo / "tasks/build/b/S1.txt").read_text())
        self.commit("app.txt", "v2\n")
        rc, out = self.close(1)
        self.assertEqual(rc, 0, out)
        self.assertIn("S1 closed", out)

    def test_a_command_that_passes_without_the_slices_code_change_is_refused(self):
        # C3: with the slice's non-test files put back as they were at its start, CMD must fail
        (self.repo / "tests").mkdir()
        self.call("start", "b", "v2", "--accept", "grep -q ok tests/check.txt")
        (self.repo / "app.txt").write_text("v2\n")
        (self.repo / "tests/check.txt").write_text("ok\n")
        sh(self.repo, "add", "-A")
        sh(self.repo, "commit", "-qm", "v2 and its check")
        rc, out = self.call("close", "b")
        self.assertEqual(rc, 1)
        self.assertIn("passes without S1's non-test changes (app.txt)", out)
        self.assertIn("exit: 0", (self.repo / "tasks/build/b/S1-without.txt").read_text())
        worktrees = subprocess.run(["git", "-C", str(self.repo), "worktree", "list"], capture_output=True,
                                   text=True, check=True).stdout.splitlines()
        self.assertEqual(len(worktrees), 1, worktrees)

    def test_requirements_need_a_closed_real_slice_and_a_verdict_each(self):
        # C4: every requirement a slice names has a closed slice run on the real target
        rc, out = self.call("start", "b", "v2", "--accept", "grep -q v2 app.txt", "--req", "R1,R2", "--real")
        self.assertEqual(rc, 0, out)
        self.assertIn("bad", self.call("start", "b", "x", "--accept", "test -f x", "--req", "Q1")[1])
        self.commit("app.txt", "v2\n")
        self.assertEqual(self.close(1)[0], 0)
        self.call("start", "b", "more", "--accept", "grep -q more app.txt", "--req", "R3")
        self.commit("app.txt", "v2\nmore\n")
        self.assertEqual(self.call("close", "b", "--last")[0], 0)
        rc, out = self.call("final", "b", "--suite", "test -f app.txt")
        self.assertEqual(rc, 1)
        self.assertIn("R3 has no closed slice on the real target", out)
        # a slice on the real target for R3 settles it
        self.call("start", "b", "r3 real", "--accept", "grep -q real app.txt", "--req", "R3", "--real")
        self.commit("app.txt", "v2\nmore\nreal\n")
        self.assertEqual(self.call("close", "b", "--last")[0], 0)
        self.call("final", "b", "--suite", "test -f app.txt")
        head = self.head()
        verdicts = {f"S{n}": {"verdict": "pass", "reason": "r"} for n in (1, 2, 3)}
        rc, out = self.call("final", "b", "--review", str(self.final_review(
            {"verdict": "pass", "at": head, "slices": verdicts,
             "requirements": {"R1": {"verdict": "pass"}, "R2": {"verdict": "pass"}}})))
        self.assertIn("no verdict for R3", out)
        mixed = {"verdict": "fail", "at": head, "slices": {**verdicts, "S1": {"verdict": "fail"}},
                 "requirements": {r: {"verdict": "fail" if r == "R1" else "pass"} for r in ("R1", "R2", "R3")}}
        self.assertEqual(self.call("final", "b", "--review", str(self.final_review(mixed)))[0], 1)
        self.assertEqual(slices.load(self.repo, "b")["final_failed"][-1]["reqs"], ["R1"])
        rc, out = self.call("final", "b", "--review", str(self.final_review(
            {"verdict": "pass", "at": head, "slices": verdicts,
             "requirements": {r: {"verdict": "pass"} for r in ("R1", "R2", "R3")}})))
        self.assertEqual(rc, 0, out)

    def test_a_failing_final_review_counts_against_what_it_names_or_the_whole_failed_slice(self):
        plan = [{"n": 1, "reqs": ["R1", "R2"]}, {"n": 2, "reqs": ["R3"]}, {"n": 3, "reqs": ["R2", "R4"]}]
        reqs = ["R1", "R2", "R3", "R4"]
        self.assertEqual(slices.blamed(plan, ["S1", "R1"], reqs), ["R1"])               # R2 passed by name
        self.assertEqual(slices.blamed(plan, ["S2"], reqs), ["R3"])
        # a failed slice with none of its requirements failed by name is never counted against nothing
        self.assertEqual(slices.blamed(plan, ["S1", "S3"], reqs), ["R1", "R2", "R4"])
        self.assertEqual(slices.blamed(plan, ["S1", "S3", "R4"], reqs), ["R1", "R2", "R4"])
        self.assertEqual(slices.blamed(plan, [], reqs), [])

    def test_a_saved_run_writes_the_home_folder_as_tilde(self):
        home = str(Path.home())
        self.call("start", "b", "v2", "--accept", f"grep -q v2 app.txt || {{ echo {home}/x; exit 1; }}")
        text = (self.repo / "tasks/build/b/S1-start.txt").read_text()
        self.assertIn("~/x", text)
        self.assertNotIn(home + "/x", text)

    def test_a_saved_run_writes_the_temp_folder_as_tmpdir(self):
        tmp = os.path.realpath(tempfile.gettempdir())
        self.call("start", "b", "v2", "--accept", f"grep -q v2 app.txt || {{ echo {tmp}/wt; exit 1; }}")
        text = (self.repo / "tasks/build/b/S1-start.txt").read_text()
        self.assertIn("$TMPDIR/wt", text)
        self.assertNotIn(tmp, text)

    def test_a_slice_that_changed_only_tests_is_refused(self):
        (self.repo / "tests").mkdir()
        self.call("start", "b", "check", "--accept", "grep -q ok tests/check.txt")
        self.commit("tests/check.txt", "ok\n")
        rc, out = self.call("close", "b")
        self.assertEqual(rc, 1)
        self.assertIn("S1 changed only test files", out)

    def test_a_command_that_fails_without_the_slices_code_change_is_saved(self):
        self.call("start", "b", "v2", "--accept", "grep -q v2 app.txt")
        self.commit("app.txt", "v2\n")
        rc, out = self.call("close", "b")
        self.assertIn("pass; now spawn the build-reviewer for S1 alone", out)
        self.assertIn("exit: 1", (self.repo / "tasks/build/b/S1-without.txt").read_text())

    def test_a_slice_that_moves_a_file_is_checked_with_the_file_back_at_its_old_path(self):
        """A rename is a delete and an add: without the slice, the old path is back."""
        self.call("start", "b", "move", "--accept", "test ! -e app.txt")
        sh(self.repo, "mv", "app.txt", "moved.txt")
        sh(self.repo, "commit", "-qm", "move")
        rc, out = self.call("close", "b")
        self.assertIn("pass; now spawn the build-reviewer for S1 alone", out)
        self.assertIn("exit: 1", (self.repo / "tasks/build/b/S1-without.txt").read_text())

    @mock.patch.dict(os.environ, {"BUILD_STRICT_REVIEW": ""})
    def test_fixes_need_evidence_but_no_count_based_override(self):
        self.assertEqual(self.call("start", "b", "v2", "--accept", "grep -q v2 app.txt", "--req", "R1,R2")[0], 0)
        for i in range(3):
            self.commit("app.txt", f"v2 revision {i}\n")
            self.assertEqual(self.close(1, "fail")[0], 1)
            self.assertIn("the review failed this commit", self.close(1)[1])
        self.commit("app.txt", "v2 repaired\n")
        rc, out = self.close(1)
        self.assertEqual(rc, 0, out)

    @mock.patch.dict(os.environ, {"BUILD_STRICT_REVIEW": "1"})
    def test_a_green_slice_closes_only_with_a_passing_review_of_it_at_head(self):
        self.call("start", "b", "v2", "--accept", "grep -q v2 app.txt")
        self.commit("app.txt", "v2\n")
        rc, out = self.call("close", "b")
        self.assertEqual(rc, 1)
        self.assertIn("pass; now spawn the build-reviewer for S1 alone", out)
        self.assertIn("is about S2, not S1", self.close(2)[1])
        self.assertIn("about another commit", self.close(1, at="000000000000")[1])
        self.assertIn("no `verdict` of pass or fail", self.close(1, verdict="maybe")[1])
        self.assertIn("names no slice; spawn the build-reviewer for S1", self.close(1, slice=None)[1])
        ledger = self.repo / "tasks/build/b.json"
        fail = self.review({"slice": "S1", "at": self.head(), "verdict": "fail", "reason": "the test greps a comment"})
        rc, out = self.call("close", "b", "--review", str(fail))
        self.assertEqual(rc, 1)
        self.assertIn("the review fails S1: the test greps a comment", out)
        self.assertIn("one new build-reviewer", out)
        self.assertTrue((self.repo / "tasks/build/b/S1-review-fail-1.json").is_file())
        # the same failing file again is not a second review
        self.assertIn("already counted", self.call("close", "b", "--review", str(fail))[1])
        # a pass on the commit a review just failed is not a fix
        self.assertIn("the review failed this commit", self.close(1)[1])
        self.commit("tasks/todo.md", "# TODO\n\n- a plan edit is not a fix\n")
        self.assertIn("the review failed this commit", self.close(1)[1])
        self.commit("app.txt", "v2\nfixed\n")
        rc, out = self.close(1, verdict="fail", reason="still greps a comment")
        self.assertIn("a third fail goes to the user", out)          # two fails still leave room to fix
        self.commit("app.txt", "v2\nfixed twice\n")
        rc, out = self.close(1, verdict="fail", reason="greps a comment yet again")
        self.assertIn("S1 failed review three times", out)
        self.assertIn("take the three reviews (tasks/build/b/S1-review-fail-1.json,"
                      " tasks/build/b/S1-review-fail-2.json, tasks/build/b/S1-review-fail-3.json) to the user", out)
        self.assertEqual(len(json.loads(ledger.read_text())["slices"][0]["review_failed"]), 3)
        # stopped: even a passing review on a new commit needs the user's word, recorded
        self.commit("app.txt", "v2\nfixed again\n")
        rc, out = self.close(1)
        self.assertEqual(rc, 1)
        self.assertIn("stopped for the user", out)
        body = {"slice": "S1", "at": self.head(), "verdict": "pass", "reason": "r"}
        rc, out = self.call("close", "b", "--review", str(self.review(body)), "--user-ok")
        self.assertEqual(rc, 0, out)
        self.assertIn("closed on the user's word after 3 failing reviews", out)
        s1 = json.loads(ledger.read_text())["slices"][0]
        self.assertEqual((s1["state"], s1["review"], s1["user_ok"]), ("closed", "tasks/build/b/S1-review.json", True))
        self.assertTrue((self.repo / "tasks/build/b/S1-review.json").is_file())

    def test_a_slice_whose_review_failed_its_command_can_be_replanned_with_a_wider_one(self):
        # 2026-12-13: two reviews failed a slice only because its command missed a case; the command
        # is fixed at start, so no review could ever pass it. --replan swaps it, recorded.
        rc, out = self.call("start", "b", "v2", "--accept", "grep -q v2 app.txt", "--replan")
        self.assertEqual(rc, 1)
        self.assertIn("no build 'b'", out)
        self.call("start", "b", "v2", "--accept", "grep -q v2 app.txt")
        self.commit("app.txt", "v2\n")
        self.assertIn("pass; now spawn", self.call("close", "b")[1])
        self.close(1, verdict="fail", reason="the command misses v3")
        rc, out = self.call("start", "b", "v2 wide", "--accept", "grep -q parser tasks/todo.md", "--replan")
        self.assertEqual(rc, 1)
        self.assertIn("already passes at S1's start", out)
        rc, out = self.call("start", "b", "v2 wide", "--accept", "grep -q v2 app.txt && ! grep -q v1 app.txt",
                            "--replan", "--req", "R2")
        self.assertEqual(rc, 0, out)
        self.assertIn("S1 re-planned", out)
        s1 = json.loads((self.repo / "tasks/build/b.json").read_text())["slices"][0]
        self.assertEqual((s1["title"], s1["accept"]), ("v2 wide", "grep -q v2 app.txt && ! grep -q v1 app.txt"))
        self.assertEqual(s1["replanned"][0]["accept"], "grep -q v2 app.txt")
        self.assertEqual(s1["reqs"], ["R2"])                    # the new plan's requirement replaces the old
        self.assertNotIn("green_at", s1)
        self.assertEqual(len(s1["review_failed"]), 1)          # the failure still counts toward three
        rc, out = self.close(1)                                 # a pass at the same commit, of the new command
        self.assertEqual(rc, 0, out)
        self.assertIn("S1 closed", out)

    def test_a_slice_review_survives_a_tasks_only_commit(self):
        # 2026-12-14: a plan-text commit between the review and close made the review "about another commit".
        self.call("start", "b", "v2", "--accept", "grep -q v2 app.txt")
        self.commit("app.txt", "v2\n")
        self.call("close", "b")
        reviewed = self.head()
        self.commit("tasks/todo.md", "# TODO\n\n- plan edited after the review\n")
        body = {"slice": "S1", "at": reviewed, "verdict": "pass", "reason": "r"}
        rc, out = self.call("close", "b", "--review", str(self.review(body)))
        self.assertEqual(rc, 0, out)
        self.assertIn("S1 closed", out)

    @mock.patch.dict(os.environ, {"BUILD_STRICT_REVIEW": "1"})
    def test_a_requirements_second_failing_review_stops_patching_until_a_design_note_and_the_users_answer(self):
        # R20(b): two failing reviews of one requirement, a slice's or the final's, mean the design
        # is reconsidered with the user before any more patches
        self.call("start", "b", "v2", "--accept", "grep -q v2 app.txt", "--req", "R1", "--real")
        self.commit("app.txt", "v2\n")
        self.call("close", "b")
        self.assertIn("one new build-reviewer", self.close(1, verdict="fail", reason="misses v3")[1])
        self.commit("app.txt", "v2\nfix\n")
        rc, out = self.close(1, verdict="fail", reason="misses v4")
        self.assertEqual(rc, 1)
        self.assertIn("R1 has failed review twice", out)
        self.assertIn("slices.py design b --req R1 --note", out)
        self.commit("app.txt", "v2\nfix again\n")
        rc, out = self.close(1)                                  # even a pass waits for the design note
        self.assertEqual(rc, 1)
        self.assertIn("R1 is stopped for a design note", out)
        self.assertEqual(self.call("design", "b", "--req", "R1", "--note", "assumes one line")[0], 2)
        rc, out = self.call("design", "b", "--req", "R2", "--note", "n", "--user-said", "u")
        self.assertEqual(rc, 1)
        self.assertIn("R2 is not stopped", out)
        rc, out = self.call("design", "b", "--req", "R1", "--note", "assumes one version line; both fails were"
                            " extra lines", "--user-said", "keep it, list the lines")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.close(1)[0], 0)
        design = json.loads((self.repo / "tasks/build/b.json").read_text())["designs"][0]
        self.assertEqual((design["req"], design["user_said"], design["after"]), ("R1", "keep it, list the lines", 2))
        # the final review's failures count toward a requirement too, each file once
        self.call("start", "b", "r2", "--accept", "grep -q r2 app.txt", "--req", "R2", "--real")
        self.commit("app.txt", "v2\nr2\n")
        self.call("close", "b", "--last")
        self.assertEqual(self.call("final", "b", "--suite", "test -f app.txt")[0], 1)   # asks for the review
        verdicts = {"S1": {"verdict": "pass"}, "S2": {"verdict": "fail", "reason": "r2 is a stub"}}
        body = {"verdict": "fail", "at": self.head(), "slices": verdicts,
                "requirements": {"R1": {"verdict": "pass"}, "R2": {"verdict": "pass"}}}
        first = self.final_review(body)
        self.assertIn("fix what it names in new slices", self.call("final", "b", "--review", str(first))[1])
        self.assertNotIn("twice", self.call("final", "b", "--review", str(first))[1])
        rc, out = self.call("final", "b", "--review", str(self.final_review({**body, "goal": "not met"})))
        self.assertIn("R2 has failed review twice", out)
        rc, out = self.call("start", "b", "patch r2", "--accept", "grep -q r3 app.txt", "--req", "R2")
        self.assertEqual(rc, 1)
        self.assertIn("R2 is stopped for a design note", out)
        self.call("design", "b", "--req", "R2", "--note", "r2 assumes a stub is enough", "--user-said", "build it whole")
        self.assertEqual(self.call("start", "b", "patch r2", "--accept", "grep -q r3 app.txt", "--req", "R2")[0], 0)

    def test_user_ok_is_refused_before_three_failing_reviews(self):
        self.call("start", "b", "v2", "--accept", "grep -q v2 app.txt")
        self.commit("app.txt", "v2\n")
        body = {"slice": "S1", "at": self.head(), "verdict": "pass", "reason": "r"}
        rc, out = self.call("close", "b", "--review", str(self.review(body)), "--user-ok")
        self.assertEqual(rc, 1)
        self.assertIn("--user-ok is only for a slice stopped after three failing reviews", out)

    def test_a_status_line_in_the_notes_never_holds_a_slice_open(self):
        # the slice is proven by its own command; notes are not audited (the claims audit is retired)
        self.assertEqual(self.call("start", "b", "parser", "--accept", "test -f parser.txt")[0], 0)
        self.commit("parser.txt", "p\n")
        self.commit("tasks/todo.md", "# TODO\n\n- The parser is done.\n")
        rc, out = self.close(1)
        self.assertEqual(rc, 0, out)
        self.assertIn("S1 closed", out)
        with self.assertRaises(SystemExit) as ctx, contextlib.redirect_stderr(io.StringIO()):
            slices.main(["--repo", str(self.repo), "close", "b", "--tasks-checked"])   # the retired flag
        self.assertEqual(ctx.exception.code, 2)

    def test_a_command_that_already_passes_proves_nothing_and_is_refused(self):
        rc, out = self.call("start", "b", "x", "--accept", "grep -q v1 app.txt")
        self.assertEqual(rc, 1)
        self.assertIn("already passes, so it cannot show this slice did anything", out)
        self.assertIn("proves nothing", self.call("start", "b", "x", "--accept", "true")[1])
        self.assertFalse((self.repo / "tasks/build/b.json").exists())
        self.assertIn("proves nothing", self.call("start", "b", "x", "--accept", "true", "--keeps")[1])
        # a command that cannot run is not a failing test
        rc, out = self.call("start", "b", "x", "--accept", "no-such-tool --check")
        self.assertIn("exited 127 (its command was not found)", out)
        # a behavior-keeping slice says so, and then its command must pass now
        self.assertEqual(self.call("start", "b", "refactor", "--accept", "grep -q v1 app.txt", "--keeps")[0], 0)
        self.commit("tasks/build/b-note.md", "only the ledger folder\n")
        rc, out = self.call("close", "b")
        self.assertEqual(rc, 1)
        self.assertIn("has no committed change since it started", out)
        rc, out = self.call("start", "c", "y", "--accept", "grep -q v9 app.txt", "--keeps")
        self.assertIn("--keeps: `grep -q v9 app.txt` must pass before the slice starts", out)

    def test_status_lists_builds_in_progress(self):
        self.assertEqual(self.call("status")[0], 1)
        self.call("start", "b", "x", "--accept", "test -f x.txt")
        rc, out = self.call("status")
        self.assertEqual((rc, out.strip()), (0, "b"))
        self.assertIn("S1  open", self.call("status", "b")[1])

    def test_a_parked_build_leaves_the_builds_in_progress_and_resume_brings_it_back(self):
        self.call("start", "b", "x", "--accept", "test -f x.txt")
        live, parked = self.repo / "tasks/build", self.repo / "tasks/build/_parked"
        self.assertEqual(self.call("park", "b", "--reason", "  ")[0], 2)
        self.assertTrue((live / "b.json").is_file())             # a refused park moves nothing
        rc, out = self.call("park", "b", "--reason", "the user set it aside")
        self.assertEqual(rc, 0, out)
        self.assertIn("slices.py resume b", out)
        self.assertEqual(sorted(p.name for p in live.iterdir()), ["_parked"])
        self.assertTrue((parked / "b" / "S1-start.txt").is_file())   # its saved runs go with it
        record = json.loads((parked / "b.json").read_text())["parks"][-1]
        self.assertEqual((record["reason"], record["at"][:12]), ("the user set it aside", self.head()))
        # every command that names it says it is parked and how to bring it back
        for argv in (("close", "b"), ("start", "b", "y", "--accept", "test -f y.txt"), ("show", "b"),
                     ("park", "b", "--reason", "r")):
            with self.subTest(argv=argv[0]):
                rc, out = self.call(*argv)
                self.assertEqual(rc, 1)
                self.assertIn("is parked (the user set it aside)", out)
                self.assertIn("slices.py resume b", out)
        rc, out = self.call("status")
        self.assertEqual(rc, 0, out)
        self.assertRegex(out.strip(), r"^b  parked \d{4}-\d\d-\d\d  the user set it aside$")
        rc, out = self.call("resume", "b")
        self.assertEqual(rc, 0, out)
        self.assertEqual(sorted(p.name for p in live.iterdir()), ["b", "b.json"])   # the empty parked folder goes too
        self.assertEqual(self.call("status")[1].strip(), "b")
        self.assertIn("S1  open", self.call("status", "b")[1])
        self.assertEqual(json.loads((live / "b.json").read_text())["parks"][-1]["resumed_at"][:12], self.head())
        rc, out = self.call("resume", "b")
        self.assertEqual(rc, 1)
        self.assertIn("no parked build 'b'", out)

    def test_park_and_resume_refuse_to_move_onto_a_build_of_the_same_name(self):
        self.call("start", "b", "x", "--accept", "test -f x.txt")
        self.call("park", "b", "--reason", "first")
        live, parked = self.repo / "tasks/build", self.repo / "tasks/build/_parked"
        shutil.copy(parked / "b.json", live / "b.json")           # the same slug, in progress and parked
        for cmd in (("park", "b", "--reason", "second"), ("resume", "b")):
            with self.subTest(cmd=cmd[0]):
                rc, out = self.call(*cmd)
                self.assertEqual(rc, 1)
                self.assertIn("already exists; move it aside", out)
                self.assertTrue((live / "b.json").is_file() and (parked / "b.json").is_file())
                self.assertTrue((parked / "b" / "S1-start.txt").is_file())

    def test_resume_names_a_slice_whose_start_is_not_in_this_branchs_history(self):
        self.call("start", "b", "x", "--accept", "test -f x.txt")
        started = self.head()
        self.call("park", "b", "--reason", "r")
        sh(self.repo, "checkout", "-q", "--orphan", "other")       # a branch that does not hold the slice's start
        sh(self.repo, "commit", "-qm", "other")
        rc, out = self.call("resume", "b")
        self.assertEqual(rc, 0, out)
        self.assertIn(f"S1 started at {started}, which is not in this branch's history", out)

    def test_resume_refuses_a_parked_ledger_that_names_another_build_or_is_not_a_ledger(self):
        self.call("start", "bar", "x", "--accept", "test -f x.txt")
        live, parked = self.repo / "tasks/build", self.repo / "tasks/build/_parked"
        before = (live / "bar.json").read_bytes()
        parked.mkdir()
        shutil.copy(live / "bar.json", parked / "foo.json")       # parked as foo, but its slug field says bar
        rc, out = self.call("resume", "foo")
        self.assertEqual(rc, 1)
        self.assertIn("names the build 'bar', not 'foo'", out)
        self.assertEqual((live / "bar.json").read_bytes(), before)   # the build in progress is untouched
        self.assertTrue((parked / "foo.json").is_file() and not (live / "foo.json").exists())
        for bad in ('{"slug": "foo", "slices": "x"}', '{"slug": "foo", "slices": [{"n": "1", "start": "a", "state": "open"}]}',
                    '{"slug": "foo", "slices": [], "parks": "x"}', '{"slug": "foo"}'):
            with self.subTest(ledger=bad):
                (parked / "foo.json").write_text(bad)
                rc, out = self.call("resume", "foo")
                self.assertEqual(rc, 1)
                self.assertIn("is not a build ledger this script wrote", out)
                self.assertTrue((parked / "foo.json").is_file() and not (live / "foo.json").exists())
                rc, out = self.call("status")                    # one bad parked ledger does not hide the rest
                self.assertEqual(rc, 0, out)
                self.assertIn("bar\n", out)
                self.assertIn("foo  parked", out)

    def test_text_from_a_parked_ledger_reaches_the_terminal_cleaned(self):
        self.call("start", "b", "x", "--accept", "test -f x.txt")
        self.call("park", "b", "--reason", "r")
        path = self.repo / "tasks/build/_parked/b.json"
        ledger = json.loads(path.read_text())
        ledger["slices"][0]["start"] = "\x1b]2;t\x07zz"            # not a commit, and it carries an escape sequence
        ledger["parks"][-1].update(reason="why\x1b[31m", on="\x1b[2Jday")
        path.write_text(json.dumps(ledger))
        for argv in (("status",), ("close", "b"), ("resume", "b")):
            with self.subTest(argv=argv[0]):
                out = self.call(*argv)[1]
                self.assertNotIn("\x1b", out)
                self.assertNotIn("\x07", out)
        self.assertIn("which is not in this branch's history", out)

    def test_park_refuses_a_parked_folder_that_is_a_link(self):
        self.call("start", "b", "x", "--accept", "test -f x.txt")
        elsewhere = self.repo.parent / "elsewhere"
        elsewhere.mkdir()
        (self.repo / "tasks/build/_parked").symlink_to(elsewhere)
        rc, out = self.call("park", "b", "--reason", "r")
        self.assertEqual(rc, 1)
        self.assertIn("is a link", out)
        self.assertEqual(list(elsewhere.iterdir()), [])
        self.assertTrue((self.repo / "tasks/build/b.json").is_file())
        (elsewhere / "b.json").write_text((self.repo / "tasks/build/b.json").read_text())
        (self.repo / "tasks/build/b.json").unlink()
        shutil.rmtree(self.repo / "tasks/build/b")
        rc, out = self.call("resume", "b")                           # nor is a build read back through the link
        self.assertEqual(rc, 1)
        self.assertIn("is a link", out)

    def test_start_keeps_the_spec_it_is_given_and_show_lists_that_specs_plan(self):
        plan = ("# SPEC\n\n## Plan\n\n| Slice | Requirements | Real | Accept |\n|---|---|---|---|\n"
                "| S1 write x | R1 | no | `test -f x.txt` |\n| S2 write y | R1 | no | `test -f y.txt` |\n")
        self.commit("tasks/SPEC-X.md", plan)
        rc, out = self.call("start", "b", "x", "--accept", "test -f x.txt", "--spec", str(self.repo / "tasks/gone.md"))
        self.assertEqual(rc, 2)
        self.assertIn("tasks/gone.md is not a file", out)
        with tempfile.NamedTemporaryFile(suffix=".md") as outside:
            rc, out = self.call("start", "b", "x", "--accept", "test -f x.txt", "--spec", outside.name)
        self.assertEqual(rc, 2)
        self.assertIn("is outside this repo", out)
        self.assertEqual(self.call("status")[0], 1)   # the refused start opened nothing
        rc, out = self.call("start", "b", "x", "--accept", "test -f x.txt", "--spec", str(self.repo / "tasks/SPEC-X.md"))
        self.assertEqual(rc, 0, out)
        self.assertEqual(json.loads((self.repo / "tasks/build/b.json").read_text())["spec"], "tasks/SPEC-X.md")
        self.assertEqual(self.call("show", "b", "--width", "80"),
                         (0, "0/2 steps · S1 write x\n  ◐ ▰▱▱▱ S1 write x\n"
                             "    failed first ✓  passes ○  fails without the change ○  review ○\n  ○ ▱▱▱▱ S2 write y\n"))

    def test_start_refuses_uncommitted_work(self):
        (self.repo / "app.txt").write_text("dirty\n")
        rc, out = self.call("start", "b", "x", "--accept", "true")
        self.assertEqual(rc, 1)
        self.assertIn("uncommitted work outside the ledger", out)

    def build_two_slices(self) -> None:
        self.call("start", "b", "v2", "--accept", "grep -q v2 app.txt")
        self.commit("app.txt", "v2\n")
        self.assertEqual(self.close(1)[0], 0)
        self.call("start", "b", "notes", "--accept", "test -f notes.txt")
        self.commit("notes.txt", "n\n")
        self.assertEqual(self.close(2)[0], 0)

    def test_close_reruns_every_earlier_slice_and_names_the_one_it_broke(self):
        self.call("start", "b", "v2", "--accept", "grep -q v2 app.txt")
        self.commit("app.txt", "v2\n")
        self.assertEqual(self.close(1)[0], 0)
        self.call("start", "b", "rewrite", "--accept", "grep -q v3 app.txt")
        self.commit("app.txt", "v3\n")
        rc, out = self.call("close", "b")
        self.assertEqual(rc, 1)
        self.assertIn("S1 (v2)", out)
        self.assertIn("this slice broke", out)
        self.assertIn("exit: 1", (self.repo / "tasks/build/b/S2-with-S1.txt").read_text())

    def test_close_runs_each_command_once_per_commit(self):
        self.call("start", "b", "v2", "--accept", "grep -q v2 app.txt")
        self.commit("app.txt", "v2\n")
        self.assertEqual(self.call("close", "b")[0], 1)          # green; asks for the review
        with mock.patch.object(slices, "run_accept", side_effect=AssertionError("ran again")):
            rc, out = self.close(1)                             # same commit: nothing reruns
        self.assertEqual(rc, 0, out)
        # a command two slices share runs once at close, not once per slice
        self.call("start", "b", "x", "--accept", "test -f x.txt")
        self.commit("x.txt", "x\n")
        self.assertEqual(self.close(2)[0], 0)
        ledger = self.repo / "tasks/build/b.json"
        data = json.loads(ledger.read_text())
        data["slices"][0].update(accept="test -f x.txt", accept_sha=slices.digest("test -f x.txt"))
        ledger.write_text(json.dumps(data))
        self.call("start", "b", "y", "--accept", "test -f y.txt")
        self.commit("y.txt", "y\n")
        with mock.patch.object(slices, "run_accept", wraps=slices.run_accept) as run:
            self.call("close", "b")
        # x once for S1 and S2 together; y at HEAD, then once more without S3's change (C3)
        self.assertEqual(sorted(c.args[1] for c in run.call_args_list),
                         ["test -f x.txt", "test -f y.txt", "test -f y.txt"])

    def test_final_reruns_only_when_head_moved_past_the_last_close(self):
        self.build_two_slices()
        with mock.patch.object(slices, "run_accept", wraps=slices.run_accept) as run:
            self.call("final", "b", "--suite", "test -f app.txt")
        self.assertEqual([c.args[1] for c in run.call_args_list], ["test -f app.txt"])   # the suite only
        self.commit("app.txt", "broken\n")                     # a commit after the last close
        rc, out = self.call("final", "b", "--suite", "test -f app.txt")
        self.assertEqual(rc, 1)
        self.assertIn("S1 (v2)", out)
        self.assertIn("a later commit broke", out)

    def test_final_runs_the_full_suite_once_before_any_review_is_asked_for(self):
        self.build_two_slices()
        rc, out = self.call("final", "b", "--review", str(self.final_review({})))
        self.assertEqual(rc, 1)
        self.assertIn("final b --suite", out)                    # no review before the suite passed
        self.assertIn("proves nothing", self.call("final", "b", "--suite", "true")[1])
        rc, out = self.call("final", "b", "--suite", "grep -q nothing app.txt")
        self.assertEqual(rc, 1)
        self.assertIn("the full suite failed at", out)
        rc, out = self.call("final", "b", "--suite", "test -f app.txt")
        self.assertEqual(rc, 1)
        self.assertIn("the full suite passes at", out)
        self.assertIn("build-reviewer-final", out)
        suite = json.loads((self.repo / "tasks/build/b.json").read_text())["suite"]
        self.assertEqual((suite["cmd"], suite["exit"], suite["at"][:12]), ("test -f app.txt", 0, self.head()))
        # a commit after the suite ran needs the suite again
        self.commit("other.txt", "o\n")
        self.assertIn("final b --suite", self.call("final", "b", "--review", str(self.final_review({})))[1])

    @mock.patch.dict(os.environ, {"BUILD_STRICT_REVIEW": ""})
    def test_defer_review_requires_fix_and_final_evidence(self):
        self.call("start", "b", "v2", "--accept", "grep -q v2 app.txt")
        self.commit("app.txt", "v2")
        self.assertEqual(self.close(1, "fail")[0], 1)
        self.assertEqual(self.call("close", "b", "--defer-review")[0], 1)
        self.commit("app.txt", "v2 fixed")
        with mock.patch.dict(os.environ, {"BUILD_STRICT_REVIEW": "1"}):
            self.assertEqual(self.call("close", "b", "--defer-review")[0], 1)
        self.assertEqual(self.call("close", "b", "--defer-review")[0], 0)
        self.call("start", "b", "more", "--accept", "grep -q more app.txt")
        self.commit("app.txt", "more")
        self.assertEqual(self.call("close", "b", "--defer-review")[0], 0)
        self.assertIn("these slices passed", self.call("final", "b", "--suite", "test -f app.txt")[1])

    def test_the_last_slice_hands_its_review_to_the_final_review(self):
        self.call("start", "b", "v2", "--accept", "grep -q v2 app.txt")
        self.commit("app.txt", "v2\n")
        rc, out = self.call("close", "b", "--last")
        self.assertEqual(rc, 0, out)
        self.assertIn("its review is the final review's", out)
        # a failing suite at final is fixed in a new slice, so one can start after the last
        rc, out = self.call("start", "b", "more", "--accept", "grep -q more app.txt")
        self.assertEqual(rc, 0, out)
        self.commit("app.txt", "v2\nmore\n")
        self.assertEqual(self.call("close", "b", "--last")[0], 0)
        self.call("final", "b", "--suite", "test -f app.txt")
        head = self.head()
        rc, out = self.call("final", "b", "--review", str(self.final_review(
            {"verdict": "pass", "at": head, "slices": {"S1": {"verdict": "pass", "reason": "r"}}})))
        self.assertIn("no verdict for S2", out)
        good = {"verdict": "pass", "at": head, "slices": {"S1": {"verdict": "pass", "reason": "sets v2"},
                                                          "S2": {"verdict": "pass", "reason": "adds more"}}}
        rc, out = self.call("final", "b", "--review", str(self.final_review(good)))
        self.assertEqual(rc, 0, out)
        s1 = json.loads(next((self.repo / "tasks/reviews").glob("*-build-b/ledger.json")).read_text())["slices"][0]
        self.assertEqual(s1["review"], "final")

    def test_last_is_refused_with_a_review_or_after_a_failing_one(self):
        self.call("start", "b", "v2", "--accept", "grep -q v2 app.txt")
        self.commit("app.txt", "v2\n")
        body = {"slice": "S1", "at": self.head(), "verdict": "pass", "reason": "r"}
        rc, out = self.call("close", "b", "--last", "--review", str(self.review(body)))
        self.assertEqual(rc, 2)
        self.assertIn("--last hands this slice's review to the final review", out)
        self.close(1, verdict="fail")
        rc, out = self.call("close", "b", "--last")
        self.assertEqual(rc, 1)
        self.assertIn("failed its own review", out)

    def review(self, body: dict) -> Path:
        """A review file as a reviewer writes it; it is accepted on its own content."""
        path = self.repo.parent / f"review-{len(list(self.repo.parent.glob('review-*')))}.json"
        path.write_bytes(json.dumps(body).encode())
        return path

    def final_review(self, body: dict) -> Path:
        return self.review(body)

    def test_a_plan_only_commit_needs_no_new_suite_run_or_review(self):
        """Commits that touch only tasks/ (plan text, notes) after the suite or the review leave
        them current; a commit outside tasks/ does not."""
        self.build_two_slices()
        self.call("final", "b", "--suite", "test -f app.txt")
        reviewed_at = self.head()
        good = {"verdict": "pass", "at": reviewed_at,
                "slices": {"S1": {"verdict": "pass", "reason": "sets v2"},
                           "S2": {"verdict": "pass", "reason": "adds notes"}}}
        self.commit("tasks/todo.md", "# TODO\n\n- the plan, reworded\n")
        with mock.patch.object(slices, "run_accept", wraps=slices.run_accept) as run:
            rc, out = self.call("final", "b", "--review", str(self.final_review(good)))
        self.assertEqual(rc, 0, out)
        self.assertEqual(run.call_args_list, [])                 # nothing reran
        self.assertEqual(len(list((self.repo / "tasks/reviews").glob("*-build-b"))), 1)

    def test_a_code_file_moved_into_tasks_is_not_a_plan_only_commit(self):
        self.build_two_slices()
        self.call("final", "b", "--suite", "test -f app.txt")
        good = {"verdict": "pass", "at": self.head(),
                "slices": {"S1": {"verdict": "pass", "reason": "sets v2"},
                           "S2": {"verdict": "pass", "reason": "adds notes"}}}
        sh(self.repo, "mv", "app.txt", "tasks/app.txt")
        sh(self.repo, "commit", "-qm", "move")
        rc, out = self.call("final", "b", "--review", str(self.final_review(good)))
        self.assertEqual(rc, 1)
        self.assertIn("final b --suite", out)

    def test_a_code_commit_after_the_suite_still_needs_it_again(self):
        self.build_two_slices()
        self.call("final", "b", "--suite", "test -f app.txt")
        good = {"verdict": "pass", "at": self.head(),
                "slices": {"S1": {"verdict": "pass", "reason": "sets v2"},
                           "S2": {"verdict": "pass", "reason": "adds notes"}}}
        self.commit("tasks/todo.md", "# TODO\n\n- reworded\n")
        self.commit("other.txt", "o\n")
        rc, out = self.call("final", "b", "--review", str(self.final_review(good)))
        self.assertEqual(rc, 1)
        self.assertIn("final b --suite", out)

    def test_final_needs_a_passing_review_of_head_then_archives(self):
        self.build_two_slices()
        head = self.head()
        good = {"verdict": "pass", "at": head, "slices": {"S1": {"verdict": "pass", "reason": "sets v2"},
                                                            "S2": {"verdict": "pass", "reason": "adds notes"}}}

        self.call("final", "b", "--suite", "test -f app.txt")

        def final(body):
            return self.call("final", "b", "--review", str(self.final_review(body)))
        self.assertIn("no verdict for S2", final({**good, "slices": {"S1": good["slices"]["S1"]}})[1])
        self.assertIn("about another commit", final({**good, "at": "000000000000"})[1])
        self.assertIn("about another commit", final({**good, "at": head[:1]})[1])
        failing = {**good, "slices": {**good["slices"], "S2": {"verdict": "fail", "reason": "contradicts S1"}}}
        self.assertIn("the review fails S2", final(failing)[1])
        self.assertIn("the review fails;", final({**good, "verdict": "fail"})[1])
        rc, out = final(good)
        self.assertEqual(rc, 0, out)
        archived = list((self.repo / "tasks/reviews").glob("*-build-b"))
        self.assertEqual(len(archived), 1)
        self.assertTrue((archived[0] / "ledger.json").is_file())
        self.assertTrue((archived[0] / "runs/final-suite.txt").is_file())
        self.assertEqual(json.loads((archived[0] / "ledger.json").read_text())["suite"]["exit"], 0)
        self.assertFalse((self.repo / "tasks/build/b.json").exists())

    def test_the_bash_guards_judge_each_command_and_an_edited_command_is_refused(self):
        """The ledger is executed, so its commands pass the same guards as an agent's Bash call,
        and a command changed after `start` does not run (security review, 2026-12-12)."""
        deny = self.config / "deny.py"
        deny.write_text("import json, sys\n"
                        "if 'rm -rf' in json.load(sys.stdin)['tool_input']['command']:\n"
                        "    print('blocked: rm -rf', file=sys.stderr)\n"
                        "    sys.exit(2)\n")
        (self.config / "settings.json").write_text(json.dumps({"hooks": {"PreToolUse": [
            {"matcher": "Bash", "hooks": [{"type": "command", "command": f"{sys.executable} {deny}"}]}]}}))
        rc, out = self.call("start", "b", "x", "--accept", "rm -rf build; test -f x.txt")
        self.assertEqual(rc, 1)
        self.assertIn("a Bash guard refused the acceptance command", out)
        self.assertEqual(self.call("start", "b", "x", "--accept", "test -f x.txt")[0], 0)
        ledger = self.repo / "tasks/build/b.json"
        data = json.loads(ledger.read_text())
        data["slices"][0]["accept"] = "git push --force; test -f x.txt"
        ledger.write_text(json.dumps(data))
        self.commit("x.txt", "x\n")
        rc, out = self.call("close", "b")
        self.assertEqual(rc, 1)
        self.assertIn("is not the one it started with", out)

    def test_usage_errors_exit_2(self):
        self.assertEqual(self.call("start", "Bad Slug", "x", "--accept", "true")[0], 2)
        self.assertEqual(self.call("status", "none")[0], 1)

    def test_real_earlier_slice_is_not_rerun_on_intermediate_close_but_runs_at_final(self):
        # S1 is --real: it runs at its own close and once at final, not on S2's intermediate close.
        self.assertEqual(self.call("start", "b", "s1", "--accept", "grep -q v2 app.txt", "--req", "R1", "--real")[0], 0)
        self.commit("app.txt", "v2\n")
        self.assertEqual(self.close(1)[0], 0)
        self.assertEqual(self.call("start", "b", "s2", "--accept", "grep -q notes notes.txt", "--req", "R1")[0], 0)
        self.commit("notes.txt", "notes\n")
        with mock.patch.object(slices, "run_accept", wraps=slices.run_accept) as run:
            rc, out = self.close(2)
        self.assertEqual(rc, 0, out)
        cmds_at_s2 = [c.args[1] for c in run.call_args_list]
        self.assertNotIn("grep -q v2 app.txt", cmds_at_s2)
        # At final --suite, the skipped --real slice S1 reruns once at HEAD.
        with mock.patch.object(slices, "run_accept", wraps=slices.run_accept) as run:
            rc, out = self.call("final", "b", "--suite", "test -f app.txt")
        self.assertEqual(rc, 1)  # asks for final review after passing suite
        cmds_at_final = [c.args[1] for c in run.call_args_list]
        self.assertIn("grep -q v2 app.txt", cmds_at_final)

    def test_docs_and_kb_commits_do_not_invalidate_suite_but_do_not_bypass_review_at(self):
        self.build_two_slices()
        self.call("final", "b", "--suite", "test -f app.txt")
        (self.repo / "docs").mkdir()
        (self.repo / "kb").mkdir()
        self.commit("docs/SPEC.md", "# spec\n")
        self.commit("kb/notes.md", "# notes\n")
        self.commit("CHANGELOG.md", "# changes\n")
        # Review written at HEAD passes without rerunning the suite (docs-only commits kept suite valid).
        good = {"verdict": "pass", "at": self.head(),
                "slices": {"S1": {"verdict": "pass", "reason": "sets v2"},
                           "S2": {"verdict": "pass", "reason": "adds notes"}}}
        with mock.patch.object(slices, "run_accept", wraps=slices.run_accept) as run:
            rc, out = self.call("final", "b", "--review", str(self.final_review(good)))
        self.assertEqual(rc, 0, out)
        self.assertEqual(run.call_args_list, [])
        # A .py file under docs/ IS executable code and invalidates the suite.
        self.assertFalse(slices.same_executable_code(self.repo, "0" * 12, self.head()))
        self.assertFalse(slices._is_non_code_doc("docs/conf.py"))
        self.assertTrue(slices._is_non_code_doc("docs/SPEC.md"))

    def test_antigravity_user_hooks_json_guards_commands(self):
        deny = self.config / "agy_deny.py"
        deny.write_text("import json, os, sys\n"
                        "p = json.load(sys.stdin)\n"
                        "assert os.environ.get('HOOK_HARNESS') == 'antigravity'\n"
                        "if 'rm -rf' in p['toolCall']['args']['CommandLine']:\n"
                        "    print(json.dumps({'decision': 'deny', 'reason': 'blocked by agy'}))\n")
        agy_cfg = self.config / "agy"
        agy_cfg.mkdir()
        (agy_cfg / "hooks.json").write_text(json.dumps({
            "guard": {"PreToolUse": [{"matcher": "run_command", "hooks": [{"type": "command",
                                      "command": f"{sys.executable} {deny}"}]}]}
        }))
        with mock.patch.dict("os.environ", {"AGY_CONFIG_DIR": str(agy_cfg)}):
            rc, out = self.call("start", "b", "x", "--accept", "rm -rf build; test -f x.txt")
            self.assertEqual(rc, 1)
            self.assertIn("blocked by agy", out)
            self.assertEqual(self.call("start", "b", "v2", "--accept", "grep -q v2 app.txt")[0], 0)

    def test_a_review_is_accepted_with_no_log_anywhere(self):
        self.call("start", "b", "v2", "--accept", "grep -q v2 app.txt")
        self.commit("app.txt", "v2\n")
        with mock.patch.dict("os.environ", {"XDG_STATE_HOME": str(self.repo.parent / "no-state")}):
            rc, out = self.close(1)
        self.assertEqual(rc, 0, out)
        self.assertIn("S1 closed", out)
        self.assertNotIn("unrecorded", out)
        self.assertFalse((self.repo.parent / "no-state").exists())

    def test_no_subagent_hook_is_accepted_and_changes_nothing(self):
        self.call("start", "b", "v2", "--accept", "grep -q v2 app.txt")
        self.commit("app.txt", "v2\n")
        body = {"slice": "S1", "at": self.head(), "verdict": "pass", "reason": "ok"}
        rc, out = self.call("close", "b", "--review", str(self.review(body)), "--no-subagent-hook")
        self.assertEqual(rc, 0, out)
        self.assertNotIn("unrecorded", out)
        self.assertEqual(self.call("final", "b", "--suite", "test -f app.txt")[0], 1)
        fbody = {"verdict": "pass", "at": self.head(), "slices": {"S1": {"verdict": "pass", "reason": "ok"}}}
        rc, out = self.call("final", "b", "--review", str(self.final_review(fbody)), "--no-subagent-hook")
        self.assertEqual(rc, 0, out)
        self.assertNotIn("unrecorded", out)
        self.assertNotIn("review_unrecorded", json.dumps(json.loads(
            next((self.repo / "tasks/reviews").glob("*-build-b/ledger.json")).read_text())))

    def test_an_archived_ledger_with_review_unrecorded_still_shows(self):
        self.call("start", "b", "v2", "--accept", "grep -q v2 app.txt")
        self.commit("app.txt", "v2\n")
        self.assertEqual(self.close(1)[0], 0)
        self.call("final", "b", "--suite", "test -f app.txt")
        fbody = {"verdict": "pass", "at": self.head(), "slices": {"S1": {"verdict": "pass", "reason": "ok"}}}
        self.assertEqual(self.call("final", "b", "--review", str(self.final_review(fbody)))[0], 0)
        path = next((self.repo / "tasks/reviews").glob("*-build-b/ledger.json"))
        ledger = json.loads(path.read_text())
        ledger["slices"][0]["review_unrecorded"] = True
        ledger["final"]["review_unrecorded"] = True
        path.write_text(json.dumps(ledger))
        rc, out = self.call("show", "--ledger", str(path))
        self.assertEqual(rc, 0, out)
        self.assertIn("1/1", out)


if __name__ == "__main__":
    unittest.main()
