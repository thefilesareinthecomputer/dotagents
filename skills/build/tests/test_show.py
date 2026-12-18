"""slices.py show: the step list is read from the ledger, its saved runs and the plan of the spec the
build names, never typed by the session. Every case runs in-process on files in one temp folder; none starts git
or any other program, and setUp makes either one an error."""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import slices  # noqa: E402

SPEC = """# SPEC: a csv export

## Plan

| Slice | Story | Requirements | Real | Accept |
|---|---|---|---|---|
| S1 parse the file | STORY-000001 | R1 | no | `make t1` the new tests cover `a second span` |
| S2 write the csv | STORY-000002 | R1 | yes | `make t2 \\| grep -q ok` |
| S3 print the total | | R2 | yes | `make t3` |
| S4 mail the file | STORY-000004 | R2 | yes | `make t4` |
"""
T1, T2, T3, T4 = "make t1", "make t2 | grep -q ok", "make t3", "make t4"
ESC, BELL = chr(0x1B), chr(0x07)
BIDI_OVERRIDE, ZERO_WIDTH = chr(0x202E), chr(0x200B)   # built here: the source file holds no hidden character
GATES = "    failed first {}  passes {}  fails without the change {}  review {}"
NEW = GATES.format("✓", "○", "○", "○")   # the gates of a slice that has only started
FAILED_REVIEW = {"at": "a", "sha256": "0", "kept": "x"}


def sl(n: int, accept: str, state: str = "closed", **over) -> dict:
    """A ledger slice as slices.py writes it: a closed one holds the review that closed it."""
    closed = {"review": f"tasks/build/b/S{n}-review.json", "green_at": "a"} if state == "closed" else {}
    return {"n": n, "title": f"slice {n}", "accept": accept, "state": state, "start_exit": 1, **closed, **over}


class Show(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="slices-show-")
        cls.root = Path(cls.tmp.name).resolve() / "repo"   # the repo; its parent holds what lies outside it
        (cls.root / "tasks/build").mkdir(parents=True)
        (cls.root / "spec.md").write_text(SPEC, encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        shutil.rmtree(self.root / "tasks/build/b", ignore_errors=True)   # one test's saved runs
        for target, name in ((slices, "git"), (slices.subprocess, "run")):
            p = mock.patch.object(target, name, side_effect=AssertionError(f"show called {name}"))
            p.start()
            self.addCleanup(p.stop)

    def run_show(self, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = slices.main(["--repo", str(self.root), "show", *argv])
        return rc, out.getvalue(), err.getvalue()

    def show(self, started: list, spec: str | None = "spec.md", width: int = 80, **build) -> list[str]:
        """The lines `show b` prints for a ledger holding these slices."""
        ledger = {"slug": "b", "slices": started, **({"spec": spec} if spec else {}), **build}
        (self.root / "tasks/build/b.json").write_text(json.dumps(ledger), encoding="utf-8")
        rc, out, err = self.run_show("b", "--width", str(width))
        self.assertEqual((rc, err), (0, ""))
        return out.splitlines()

    def runs(self, folder: str = "tasks/build/b", **exits: int) -> None:
        """Saved runs as run_accept writes them: runs(S2=0, S2_without=1) is S2.txt and S2-without.txt,
        each a run of that slice's command (S2_with_S1 is S1's command, run at S2's close)."""
        for name, code in exits.items():
            path = self.root / folder / (name.replace("_", "-") + ".txt")
            path.parent.mkdir(parents=True, exist_ok=True)
            command = {"S1": T1, "S2": T2}[name.split("_")[-1] if "_with_" in name else name.split("_")[0]]
            path.write_text(f"command: {command}\nat: {'a' * 40}\nexit: {code}\n\noutput\n", encoding="utf-8")

    def test_the_rows_are_the_plans_rows_by_title_with_no_story_id_and_the_open_slice_heads_the_list(self):
        self.assertEqual(self.show([sl(1, T1), sl(2, T2, "open")]), [
            "1/4 steps · S2 write the csv",
            "  ✓ ▰▰▰▰ S1 parse the file",
            "  ◐ ▰▱▱▱ S2 write the csv",
            NEW,
            "  ○ ▱▱▱▱ S3 print the total",
            "  ○ ▱▱▱▱ S4 mail the file"])

    def test_rows_before_the_builds_first_slice_are_left_out_and_the_next_row_is_named(self):
        self.assertEqual(self.show([sl(1, T2)]), [
            "1/3 steps · next: S3 print the total",
            "  ✓ ▰▰▰▰ S2 write the csv",
            "  ○ ▱▱▱▱ S3 print the total",
            "  ○ ▱▱▱▱ S4 mail the file"])

    def test_with_every_slice_closed_the_header_names_the_closing_gate_not_passed_yet(self):
        done = [sl(1, T1), sl(2, T2), sl(3, T3), sl(4, T4)]
        for build, activity in (({}, "closing: full suite"),
                                ({"suite": {"cmd": "make all", "at": "a", "exit": 1}}, "closing: full suite"),
                                ({"suite": {"cmd": "make all", "at": "a", "exit": 0}}, "closing: final review")):
            with self.subTest(activity=activity, build=build):
                self.assertEqual(self.show(done, **build)[0], f"4/4 steps · {activity}")

    def test_an_archived_ledger_is_complete(self):
        path = self.root / "reviews/2026-01-01-build-b/ledger.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"slug": "b", "slices": [sl(1, "make x")],
                                    "suite": {"cmd": "make all", "at": "a", "exit": 0},
                                    "final": {"at": "a", "review": "review.json"}}), encoding="utf-8")
        self.assertEqual(self.run_show("--ledger", str(path), "--width", "80"),
                         (0, "1/1 steps · complete\n  ✓ ▰▰▰▰ slice 1\n  full suite ✓  final review ✓\n", ""))

    def test_an_archived_build_whose_spec_has_moved_lists_its_own_slices_and_says_so(self):
        """A spec folds to another folder once its work ships, after the builds that named it were archived."""
        path = self.root / "reviews/2026-01-03-build-b/ledger.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"slug": "b", "spec": "folded-away.md", "slices": [sl(1, T1), sl(2, T2)],
                                    "suite": {"cmd": "make all", "at": "a", "exit": 0},
                                    "final": {"at": "a", "review": "review.json"}}), encoding="utf-8")
        rc, out, err = self.run_show("--ledger", str(path), "--width", "80")
        self.assertEqual((rc, out.splitlines()), (0, ["2/2 steps · complete", "  ✓ ▰▰▰▰ slice 1", "  ✓ ▰▰▰▰ slice 2",
                                                      "  full suite ✓  final review ✓"]))
        self.assertEqual(err.count("\n"), 1)
        self.assertIn("folded-away.md", err)
        # a build in progress still needs its spec, whatever its ledger says of itself
        for forged in ({}, {"final": {"at": "a", "review": "review.json"}}):
            (self.root / "tasks/build/b.json").write_text(
                json.dumps({"slug": "b", "spec": "folded-away.md", "slices": [sl(1, T1, "open")], **forged}),
                encoding="utf-8")
            self.assertEqual(self.run_show("b")[0], 1, forged)

    def test_an_archived_builds_spec_outside_the_repo_or_out_of_reach_is_refused_in_one_line(self):
        locked = self.root / "locked"
        locked.mkdir(exist_ok=True)
        self.addCleanup(locked.chmod, 0o700)
        path = self.root / "reviews/2026-01-04-build-b/ledger.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        for spec, said in (("../gone-outside.md", "outside this repo"), (str(self.root.parent / "gone.md"), "outside this repo"),
                           ("x" * 5000 + ".md", ""), ("locked/spec.md", "")):
            with self.subTest(spec=spec[:30]):
                locked.chmod(0o000 if spec.startswith("locked") else 0o700)
                path.write_text(json.dumps({"slug": "b", "spec": spec, "slices": [sl(1, T1)],
                                            "final": {"at": "a", "review": "review.json"}}), encoding="utf-8")
                rc, out, err = self.run_show("--ledger", str(path))
                self.assertEqual((rc, out, err.count("\n")), (1, "", 1), err[:300])
                self.assertTrue(err.startswith("slices: "), err[:200])
                self.assertIn(said, err)

    def test_with_no_spec_or_no_matching_row_the_list_is_the_ledgers_slices(self):
        (self.root / "other.md").write_text(SPEC.replace("make t", "make other"), encoding="utf-8")
        (self.root / "no-plan.md").write_text("# SPEC: nothing planned\n", encoding="utf-8")
        for spec in (None, "other.md", "no-plan.md"):
            with self.subTest(spec=spec):
                self.assertEqual(self.show([sl(1, T1), sl(2, T2, "open")], spec=spec),
                                 ["1/2 steps · slice 2", "  ✓ ▰▰▰▰ slice 1", "  ◐ ▰▱▱▱ slice 2", NEW])

    def test_a_slice_the_plan_does_not_hold_shows_under_its_own_title(self):
        got = self.show([sl(1, T1), sl(2, "make fix", title="fix the parser"), sl(3, T2, "open")])
        self.assertEqual(got[:4], ["2/5 steps · S2 write the csv", "  ✓ ▰▰▰▰ S1 parse the file",
                                   "  ✓ ▰▰▰▰ fix the parser", "  ◐ ▰▱▱▱ S2 write the csv"])

    def test_a_replanned_slice_keeps_the_row_its_first_command_named(self):
        got = self.show([sl(1, "make wider", "open", replanned=[{"accept": T1, "title": "slice 1", "at": "a"}])])
        self.assertEqual(got[:4], ["0/4 steps · S1 parse the file", "  ◐ ▰▱▱▱ S1 parse the file", NEW,
                                   "  ○ ▱▱▱▱ S2 write the csv"])

    def test_a_standing_failed_review_marks_the_slice_until_it_is_replanned(self):
        self.assertEqual(self.show([sl(1, T1, "open", review_failed=[FAILED_REVIEW])])[1],
                         "  ✗ ▰▱▱✗ S1 parse the file")
        self.assertEqual(self.show([sl(1, T1, "open", review_failed=[{**FAILED_REVIEW, "replanned": True}])])[1],
                         "  ◐ ▰▱▱▱ S1 parse the file")

    def test_at_most_six_rows_show_in_a_window_around_the_open_slice(self):
        closing = "  full suite ○  final review ○"
        for open_n, first in ((1, 1), (5, 4), (9, 4), (None, 4)):
            started = [sl(n, f"make {n}", "open" if n == open_n else "closed") for n in range(1, 10)]
            with self.subTest(open=open_n):
                got = self.show(started, spec=None)
                self.assertEqual(got.count(NEW), 0 if open_n is None else 1)   # the gates line is not a slice row
                got = [line for line in got if line != NEW]
                self.assertEqual([line.split()[-1] for line in got[1:7]], [str(n) for n in range(first, first + 6)])
                self.assertEqual(got[7:], ["  … +3 more"] + ([closing] if open_n is None else []))
        self.assertEqual(self.show([sl(n, f"make {n}") for n in range(1, 7)], spec=None)[6:], ["  ✓ ▰▰▰▰ slice 6", closing])

    def test_control_characters_from_a_ledger_or_a_spec_never_reach_the_screen(self):
        (self.root / "esc.md").write_text(
            SPEC.replace("S2 write the csv", f"S2 wri{ESC}[31mte{BELL} the{BIDI_OVERRIDE} csv")
                .replace("STORY-000002", f"ST{ESC}]0;x{BELL}ORY"), encoding="utf-8")
        got = self.show([sl(1, "make x", title=f"par{ESC}[2Jse\tthe{ZERO_WIDTH} file"), sl(2, T2, "open")],
                        spec="esc.md")
        self.assertEqual(got[1:3], ["  ✓ ▰▰▰▰ par[2Jse the file", "  ◐ ▰▱▱▱ S2 wri[31mte the csv"])
        self.assertEqual([c for c in "".join(got) if unicodedata.category(c) in ("Cc", "Cf")], [])

    def test_each_line_is_cut_to_the_width(self):
        long = [sl(1, T1), sl(2, T2, "open")]
        self.assertEqual(self.show(long, width=26)[1], "  ✓ ▰▰▰▰ S1 parse the file")     # 26 columns: whole
        self.assertEqual(self.show(long, width=25)[1], "  ✓ ▰▰▰▰ S1 parse the fi…")     # one fewer: the title is cut
        self.assertEqual(self.show([sl(1, T1, title="a title that runs past the width")], spec=None, width=20)[1],
                         "  ✓ ▰▰▰▰ a title th…")
        for width in (20, 30):
            with self.subTest(width=width):
                got = self.show(long, width=width)
                self.assertEqual([line for line in got if len(line) > width], [])
                self.assertEqual(len(got), 6)
        self.assertEqual(self.show(long, width=30)[3], NEW[:29] + "…")

    def test_every_state_of_the_open_slices_gates_shows_beneath_it(self):
        ok, no, wait = "✓", "✗", "○"
        for case, fields, exits, mark, states in (
                ("only started", {}, {}, "◐", (ok, wait, wait, wait)),
                ("its command failed at the last close", {}, {"S2": 1}, "✗", (ok, no, wait, wait)),
                ("its command fails after an earlier pass", {"green_at": "a"}, {"S2": 2, "S2_without": 1}, "✗",
                 (ok, no, wait, wait)),
                ("an earlier slice failed at the last close", {}, {"S2": 0, "S2_with_S1": 1}, "✗", (ok, no, wait, wait)),
                ("its command passed and nothing ran without the change yet", {}, {"S2": 0, "S2_with_S1": 0}, "◐",
                 (ok, ok, wait, wait)),
                ("it passes without its change", {}, {"S2": 0, "S2_without": 0}, "✗", (ok, ok, no, wait)),
                ("it passes without its change after an earlier pass", {"green_at": "a"}, {"S2": 0, "S2_without": 0},
                 "✗", (ok, ok, no, wait)),
                ("the run without its change timed out", {}, {"S2": 0, "S2_without": 124}, "✗", (ok, ok, no, wait)),
                ("green, its review asked for", {"green_at": "a"}, {"S2": 0, "S2_without": 1}, "●", (ok, ok, ok, wait)),
                ("green in the ledger with no saved run beside it", {"green_at": "a"}, {}, "●", (ok, ok, ok, wait)),
                ("two failing reviews stand", {"green_at": "a", "review_failed": [FAILED_REVIEW, FAILED_REVIEW]},
                 {"S2": 0, "S2_without": 1}, "✗", (ok, ok, ok, "✗ 2")),
                ("one failing review stands beside a replanned one",
                 {"review_failed": [{**FAILED_REVIEW, "replanned": True}, FAILED_REVIEW]}, {}, "✗", (ok, wait, wait, "✗ 1")),
                ("a replanned failing review no longer counts",
                 {"review_failed": [{**FAILED_REVIEW, "replanned": True}]}, {}, "◐", (ok, wait, wait, wait))):
            with self.subTest(case=case):
                shutil.rmtree(self.root / "tasks/build/b", ignore_errors=True)
                self.runs(**exits)
                got = self.show([sl(1, T1), sl(2, T2, "open", **fields)], spec=None)
                cells = "".join("▰" if s == ok else "✗" if s.startswith(no) else "▱" for s in states)
                self.assertEqual(got, ["1/2 steps · slice 2", "  ✓ ▰▰▰▰ slice 1", f"  {mark} {cells} slice 2", GATES.format(*states)])

    def test_a_saved_run_of_the_command_a_slice_had_before_a_replan_does_not_count(self):
        self.runs(S2=1, S2_without=0)   # both ran `make t2 ...`, the command before the re-plan
        replanned = sl(2, "make wider", "open", replanned=[{"accept": T2, "title": "slice 2", "at": "a"}])
        self.assertEqual(self.show([sl(1, T1), replanned], spec=None)[2:], ["  ◐ ▰▱▱▱ slice 2", NEW])

    def test_a_slice_that_keeps_a_behavior_passed_first_and_has_no_run_without_its_change(self):
        keeps = {"kind": "keeps", "start_exit": 0}
        self.assertEqual(self.show([sl(1, T1, "open", **keeps)], spec=None)[2], "    passed first ✓  passes ○  review ○")
        self.runs(S1=0)
        self.assertEqual(self.show([sl(1, T1, "open", green_at="a", **keeps)], spec=None)[2],
                         "    passed first ✓  passes ✓  review ○")

    def test_with_every_slice_closed_one_line_shows_the_closing_gates(self):
        reviewed = [sl(1, T1, review="tasks/build/b/S1-review.json", green_at="a"),
                    sl(2, T2, review="tasks/build/b/S2-review.json", green_at="a")]
        passed, failed = {"cmd": "make all", "at": "a", "exit": 0}, {"cmd": "make all", "at": "a", "exit": 1}
        for build, line in (({}, "  full suite ○  final review ○"),
                            ({"suite": failed}, "  full suite ✗  final review ○"),
                            ({"suite": passed}, "  full suite ✓  final review ○"),
                            ({"suite": passed, "final_failed": [{"at": "a", "sha256": "0", "reqs": []}]},
                             "  full suite ✓  final review ✗ 1"),
                            ({"suite": passed, "final": {"at": "a", "review": "review.json"}},
                             "  full suite ✓  final review ✓")):
            with self.subTest(build=build):
                self.assertEqual(self.show(reviewed, spec=None, **build)[1:], ["  ✓ ▰▰▰▰ slice 1", "  ✓ ▰▰▰▰ slice 2", line])
        self.assertEqual(self.show(reviewed, spec=None, suite=passed, final_failed=[{"at": "a"}])[0],
                         "2/2 steps · closing: final review")

    def test_the_last_slice_shows_its_review_is_the_final_reviews(self):
        last = [sl(1, T1, review="tasks/build/b/S1-review.json", green_at="a"), sl(2, T2, review="final", green_at="a")]
        self.assertEqual(self.show(last, spec=None), [
            "1/2 steps · closing: full suite", "  ✓ ▰▰▰▰ slice 1", "  ● ▰▰▰▱ slice 2",
            "    failed first ✓  passes ✓  fails without the change ✓  review with the final",
            "  full suite ○  final review ○"])
        archived = self.show(last, spec=None, suite={"cmd": "make all", "at": "a", "exit": 0},
                             final={"at": "a", "review": "review.json"})
        self.assertEqual(archived[:3], ["2/2 steps · complete", "  ✓ ▰▰▰▰ slice 1", "  ✓ ▰▰▰▰ slice 2"])

    def test_the_five_marks_are_the_states_the_ledger_holds_and_color_is_added_only_when_asked(self):
        """Not started, being worked on, completed (green, its review not passed yet), validated, failed."""
        done, green, working = sl(1, T1), sl(2, T2, "open", green_at="a"), sl(2, T2, "open")
        self.runs(S2=0, S2_without=1)
        plain = self.show([done, green])
        self.assertEqual([line[:8] for line in plain[1:]], ["  ✓ ▰▰▰▰", "  ● ▰▰▰▱", "    fail", "  ○ ▱▱▱▱", "  ○ ▱▱▱▱"])
        self.assertEqual(plain[0], "1/4 steps · S2 write the csv")           # the header counts validated rows
        bold, dim, grn, red, off = (f"{ESC}[{n}m" for n in (1, 2, 32, 31, 0))
        rc, out, err = self.run_show("b", "--width", "80", "--color")
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(out.splitlines(), [
            f"{bold}1/4 steps · S2 write the csv{off}",
            f"  {grn}✓{off} {grn}▰{off}{grn}▰{off}{grn}▰{off}{grn}▰{off} S1 parse the file",
            f"  ● {grn}▰{off}{grn}▰{off}{grn}▰{off}{dim}▱{off} S2 write the csv",
            f"{dim}    failed first ✓  passes ✓  fails without the change ✓  review ○{off}",
            f"  {dim}○{off} {dim}▱{off}{dim}▱{off}{dim}▱{off}{dim}▱{off} {dim}S3 print the total{off}",
            f"  {dim}○{off} {dim}▱{off}{dim}▱{off}{dim}▱{off}{dim}▱{off} {dim}S4 mail the file{off}"])
        shutil.rmtree(self.root / "tasks/build/b")
        self.assertEqual(self.show([done, working])[2], "  ◐ ▰▱▱▱ S2 write the csv")
        self.assertEqual(self.run_show("b", "--color")[1].splitlines()[2], f"  {bold}◐{off} {grn}▰{off}{dim}▱{off}{dim}▱{off}{dim}▱{off} {bold}S2 write the csv{off}")
        self.runs(S2=1)
        self.assertEqual(self.show([done, working])[2], "  ✗ ▰✗▱▱ S2 write the csv")
        self.assertEqual(self.run_show("b", "--color")[1].splitlines()[2], f"  {red}✗{off} {grn}▰{off}{red}✗{off}{dim}▱{off}{dim}▱{off} S2 write the csv")

    def test_an_archived_builds_saved_runs_are_read_from_its_runs_folder(self):
        folder = "reviews/2026-01-02-build-b"
        (self.root / folder).mkdir(parents=True, exist_ok=True)
        (self.root / folder / "ledger.json").write_text(json.dumps({"slug": "b", "slices": [sl(1, T1, "open")]}),
                                                        encoding="utf-8")
        self.runs(folder + "/runs", S1=1)
        rc, out, err = self.run_show("--ledger", str(self.root / folder / "ledger.json"), "--width", "80")
        self.assertEqual((rc, out.splitlines()[1:], err), (0, ["  ✗ ▰✗▱▱ slice 1", GATES.format("✓", "✗", "○", "○")], ""))

    def test_a_saved_run_with_no_exit_line_is_one_line_naming_it(self):
        (self.root / "tasks/build/b").mkdir()
        (self.root / "tasks/build/b/S1.txt").write_text(f"command: {T1}\nat: {'a' * 40}\n", encoding="utf-8")
        (self.root / "tasks/build/b.json").write_text(json.dumps({"slug": "b", "slices": [sl(1, T1, "open")]}),
                                                      encoding="utf-8")
        for text in (f"command: {T1}\nat: {'a' * 40}\n", "not a saved run\n"):
            with self.subTest(text=text):
                (self.root / "tasks/build/b/S1.txt").write_text(text, encoding="utf-8")
                rc, out, err = self.run_show("b")
                self.assertEqual((rc, out, err.count("\n")), (1, "", 1), err)
                self.assertIn("tasks/build/b/S1.txt", err)
        # a closed slice's saved runs are not read at all, so a bad one cannot blank the list
        self.assertEqual(self.show([sl(1, T1), sl(2, T2, "open")], spec=None)[1:3],
                         ["  ✓ ▰▰▰▰ slice 1", "  ◐ ▰▱▱▱ slice 2"])

    def test_a_ledger_or_spec_that_cannot_be_read_is_one_line_naming_the_file(self):
        build = self.root / "tasks/build"
        (build / "torn.json").write_text("{", encoding="utf-8")
        (build / "list.json").write_text("[]", encoding="utf-8")
        (build / "empty.json").write_text('{"slug": "empty", "slices": []}', encoding="utf-8")
        (build / "fields.json").write_text('{"slug": "fields", "slices": [{"n": 1}]}', encoding="utf-8")
        (build / "state.json").write_text(json.dumps({"slug": "state", "slices": [sl(1, T1, "paused")]}), encoding="utf-8")
        (build / "nospec.json").write_text(json.dumps({"slug": "nospec", "slices": [sl(1, T1)], "spec": "gone.md"}),
                                           encoding="utf-8")
        (build / "folder.json").mkdir(exist_ok=True)
        for argv, named in ((("nope",), "tasks/build/nope.json"), (("torn",), "tasks/build/torn.json"),
                            (("list",), "tasks/build/list.json"), (("empty",), "tasks/build/empty.json"),
                            (("fields",), "tasks/build/fields.json"), (("state",), "tasks/build/state.json"),
                            (("nospec",), "gone.md"), (("folder",), "tasks/build/folder.json"),
                            (("--ledger", str(self.root / "missing.json")), "missing.json")):
            with self.subTest(argv=argv):
                rc, out, err = self.run_show(*argv)
                self.assertEqual((rc, out, err.count("\n")), (1, "", 1), err)
                self.assertIn(named, err)
                self.assertTrue(err.startswith("slices: "), err)

    def refused(self, ledger: dict, named: str) -> str:
        """`show b` on this ledger exits 1 with one clean line that names `named`."""
        (self.root / "tasks/build/b.json").write_text(json.dumps(ledger), encoding="utf-8")
        rc, out, err = self.run_show("b")
        self.assertEqual((rc, out, err.count("\n")), (1, "", 1), err)
        self.assertIn(named, err)
        self.assertEqual([c for c in err[:-1] if unicodedata.category(c) in ("Cc", "Cf")], [])
        return err

    def test_a_ledger_cannot_point_show_at_a_spec_outside_the_repo(self):
        # The ledger comes with the repo, a cloned one included, and the status line runs show on it.
        outside = self.root.parent / "outside.md"
        outside.write_text(SPEC, encoding="utf-8")
        for spec in (str(outside), "../outside.md", "tasks/../../outside.md"):
            with self.subTest(spec=spec):
                err = self.refused({"slug": "b", "slices": [sl(1, T1)], "spec": spec}, "outside.md")
                self.assertIn("outside this repo", err)

    @unittest.skipIf(os.name == "nt", "devices, pipes and unprivileged links are POSIX here")
    def test_show_reads_no_device_pipe_or_oversized_file(self):
        # Each of these would hang or grow without bound if it were opened and read whole.
        os.symlink("/dev/zero", self.root / "zero.md")
        os.mkfifo(self.root / "pipe.md")
        (self.root / "huge.md").write_text(SPEC + "x" * slices.MAX_READ, encoding="utf-8")
        for spec in ("zero.md", "pipe.md", "huge.md", "tasks"):
            with self.subTest(spec=spec):
                self.refused({"slug": "b", "slices": [sl(1, T1)], "spec": spec}, spec)
        (self.root / "tasks/build/b").mkdir()
        os.mkfifo(self.root / "tasks/build/b/S1.txt")
        self.refused({"slug": "b", "slices": [sl(1, T1, "open")]}, "tasks/build/b/S1.txt")
        (self.root / "tasks/build/big.json").write_text(
            json.dumps({"slug": "big", "slices": [sl(1, T1)]}) + " " * slices.MAX_READ, encoding="utf-8")
        rc, out, err = self.run_show("big")
        self.assertEqual((rc, out, err.count("\n")), (1, "", 1), err)
        self.assertIn("tasks/build/big.json", err)

    def test_a_slice_number_or_a_spec_name_from_the_ledger_cannot_put_an_escape_in_the_error(self):
        self.refused({"slug": "b", "slices": [sl(f"1{ESC}[31m/../x", T1, "open")]}, "tasks/build/b.json")
        self.refused({"slug": "b", "slices": [sl(1, T1)], "spec": f"go{ESC}[31mne.md"}, "ne.md")
        self.refused({"slug": "b", "slices": [sl(1, T1)], "spec": ["spec.md"]}, "tasks/build/b.json")

    def test_a_missing_plan_parser_is_one_line_naming_it(self):
        (self.root / "tasks/build/b.json").write_text(
            json.dumps({"slug": "b", "slices": [sl(1, T1)], "spec": "spec.md"}), encoding="utf-8")
        with mock.patch.object(slices, "SPEC_SCRIPTS", self.root / "no-spec-skill", create=True):
            rc, out, err = self.run_show("b")
        self.assertEqual((rc, out, err.count("\n")), (1, "", 1), err)
        self.assertIn("no-spec-skill/spec_check.py", err)

    def test_show_called_wrongly_exits_2(self):
        for argv in ((), ("b", "--ledger", "x.json"), ("b", "--width", "5"), ("../b",)):
            with self.subTest(argv=argv):
                rc, out, err = self.run_show(*argv)
                self.assertEqual((rc, out), (2, ""), err)
                self.assertTrue(err.startswith("slices: "), err)

    def test_a_failed_ledger_write_leaves_the_old_ledger_whole(self):
        path = self.root / "tasks/build/w.json"
        slices.save(self.root, {"slug": "w", "slices": []})
        before = path.read_bytes()
        self.assertEqual(json.loads(before), {"slug": "w", "slices": []})
        with mock.patch.object(slices.os, "replace", side_effect=OSError(28, "No space left on device")):
            with self.assertRaises(slices.Refused) as refused:
                slices.save(self.root, {"slug": "w", "slices": [sl(1, T1)]})
        self.assertIn("tasks/build/w.json", str(refused.exception))
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual([p.name for p in path.parent.glob("w.json*")], ["w.json"])

    def test_duplicate_accept_commands_match_distinct_plan_rows(self):
        dup = SPEC.replace("`make t2 \\| grep -q ok`", "`make t1`")
        (self.root / "dup.md").write_text(dup, encoding="utf-8")
        got = self.show([sl(1, T1), sl(2, T1, "open")], spec="dup.md")
        self.assertEqual(got, [
            "1/4 steps · S2 write the csv",
            "  ✓ ▰▰▰▰ S1 parse the file",
            "  ◐ ▰▱▱▱ S2 write the csv",
            NEW,
            "  ○ ▱▱▱▱ S3 print the total",
            "  ○ ▱▱▱▱ S4 mail the file"])

    def test_reordered_slices_keep_unmatched_earlier_rows_as_todo(self):
        got = self.show([sl(1, T1), sl(2, T3, "open")])
        self.assertEqual(got, [
            "1/4 steps · S3 print the total",
            "  ✓ ▰▰▰▰ S1 parse the file",
            "  ◐ ▰▱▱▱ S3 print the total",
            NEW,
            "  ○ ▱▱▱▱ S2 write the csv",
            "  ○ ▱▱▱▱ S4 mail the file"])

    def test_closing_gates_show_when_last_closes_before_the_plans_final_row(self):
        got = self.show([sl(1, T1), sl(2, T2, review="final")])
        self.assertEqual(got[0], "1/4 steps · closing: full suite")
        self.assertEqual(got[-1], "  full suite ○  final review ○")

    def test_external_gates_in_the_ledger_render_under_closing_gates(self):
        done = [sl(1, T1), sl(2, T2), sl(3, T3), sl(4, T4)]
        gates = {"sanitize": {"status": "pass", "at": "a"}, "security": {"status": "fail", "at": "a"}}
        got = self.show(done, suite={"cmd": "make all", "at": "a", "exit": 0}, gates=gates)
        self.assertEqual(got[-1], "  full suite ✓  final review ○  sanitize ✓  security ✗")
        self.refused({"slug": "b", "slices": done, "gates": {"bad": {"status": "maybe"}}}, "tasks/build/b.json")

    def test_gate_subcommand_records_status_and_validates_usage(self):
        ledger = {"slug": "b", "slices": [sl(1, T1)]}
        (self.root / "tasks/build/b.json").write_text(json.dumps(ledger), encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(slices, "git", return_value=f"{self.root}\n"), \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            # bad call: neither --cmd nor --status
            rc_bad = slices.main(["--repo", str(self.root), "gate", "b", "security"])
        self.assertEqual(rc_bad, 2)
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(slices, "git", side_effect=[f"{self.root}\n", "a" * 40 + "\n"]), \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = slices.main(["--repo", str(self.root), "gate", "b", "security", "--status", "pass", "--note", "review ok"])
        self.assertEqual((rc, err.getvalue()), (0, ""))
        saved = json.loads((self.root / "tasks/build/b.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["gates"]["security"], {"status": "pass", "at": "a" * 40, "note": "review ok"})


if __name__ == "__main__":
    unittest.main()
