"""answer_eval: the grader's rules, the battery lint, and the oracle on the kg battery."""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import answer_eval as ae  # noqa: E402



def task(kind: str, items: list, match: str = "path") -> dict:
    return {"id": "t", "key": {"type": kind, "match": match, "items": items}}


class GradeTests(unittest.TestCase):
    def outcome(self, t: dict, text: str) -> dict:
        return ae.grade(t, text, Path("/repo"))

    def test_only_the_last_answer_line_counts(self):
        t = task("one", ["src/a.py"])
        text = "I looked at src/b.py first.\nANSWER: src/b.py\nOn reflection:\nANSWER: src/a.py\n"
        self.assertEqual(self.outcome(t, text)["outcome"], "correct")
        self.assertEqual(self.outcome(t, "It is in src/a.py.")["outcome"], "no-answer-line")

    def test_an_item_is_cleaned_before_it_is_compared(self):
        t = task("one", ["src/a.py"])
        for answer in ("`./src/a.py`", "/repo/src/a.py:12-40", "**ANSWER:** src/a.py::Thing",
                       "'src/a.py'"):
            line = answer if answer.startswith("**") else f"ANSWER: {answer}"
            with self.subTest(answer):
                self.assertEqual(self.outcome(t, line)["outcome"], "correct")

    def test_one_needs_exactly_that_item(self):
        t = task("one", ["src/a.py"])
        self.assertEqual(self.outcome(t, "ANSWER: src/a.py, src/b.py")["outcome"], "wrong")
        self.assertEqual(self.outcome(t, "ANSWER: src/b.py")["outcome"], "wrong")

    def test_a_set_is_scored_by_precision_and_recall(self):
        t = task("set", ["a.py", "b.py"])
        shotgun = self.outcome(t, "ANSWER: a.py, b.py, c.py")
        self.assertEqual((shotgun["outcome"], shotgun["precision"], shotgun["recall"]),
                         ("wrong", 0.667, 1.0))
        self.assertEqual(shotgun["extra"], ["c.py"])
        short = self.outcome(t, "ANSWER: a.py")
        self.assertEqual((short["outcome"], short["recall"], short["missing"]), ("wrong", 0.5, ["b.py"]))
        self.assertEqual(self.outcome(t, "ANSWER: b.py, a.py")["outcome"], "correct")

    def test_ordered_needs_the_sequence_and_names_match_by_their_last_segment(self):
        t = task("ordered", ["__init__", "close", "append"], match="name")
        self.assertEqual(self.outcome(t, "ANSWER: Store.__init__, Store.close, append()")["outcome"],
                         "correct")
        self.assertEqual(self.outcome(t, "ANSWER: close, __init__, append")["outcome"], "wrong")

    def test_none_is_answered_by_none_only(self):
        t = task("none", [])
        self.assertEqual(self.outcome(t, "ANSWER: none")["outcome"], "correct")
        self.assertEqual(self.outcome(t, "ANSWER: `None`.")["outcome"], "correct")
        self.assertEqual(self.outcome(t, "ANSWER: src/config.py")["outcome"], "wrong")


class CheckTasksTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="answer-eval-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        (self.tmp / "corpus").mkdir()
        (self.tmp / "corpus" / "a.py").write_text("def go():\n    return 1\n")

    def lint(self, *tasks: dict) -> list[str]:
        return ae.check_tasks({"tool": {"script": "x.py", "setup": []}, "tasks": list(tasks)},
                              self.tmp / "corpus")

    def good(self, **change) -> dict:
        t = {"id": "go", "kind": "locate", "phrasing": "exact", "question": "Where is go?",
             "key": {"type": "one", "match": "path", "items": ["a.py"]},
             "evidence": [{"item": "a.py", "file": "a.py", "line": 1, "text": "def go"}],
             "oracle": {"tool": ["search", "go"], "grep": "def go"}}
        t.update(change)
        return t

    def none_task(self) -> dict:
        return self.good(id="nothing", kind="none", key={"type": "none", "items": []}, evidence=[])

    def test_a_sound_battery_has_no_findings(self):
        self.assertEqual(self.lint(self.good(), self.none_task()), [])

    def test_each_rule_names_what_is_wrong(self):
        cases = {
            "does not hold": self.good(evidence=[{"item": "a.py", "file": "a.py", "line": 1,
                                                  "text": "def gone"}]),
            "is not in": self.good(evidence=[{"item": "a.py", "file": "a.py", "line": 9, "text": "x"}]),
            "has no evidence": self.good(evidence=[]),
            "is not a file in the corpus": self.good(key={"type": "one", "items": ["b.py"]},
                                                     evidence=[{"item": "b.py", "file": "a.py",
                                                                "line": 1, "text": "def go"}]),
            "`phrasing` must be one of": self.good(phrasing="loose"),
            "`key.type` must be one of": self.good(key={"type": "maybe", "items": []}),
            "a `one` key holds exactly one item": self.good(key={"type": "one", "items": ["a.py", "a.py"]}),
            "`oracle.grep` is not a valid pattern": self.good(oracle={"tool": ["x"], "grep": "("}),
        }
        for want, t in cases.items():
            with self.subTest(want):
                self.assertTrue(any(want in f for f in self.lint(t, self.none_task())),
                                self.lint(t, self.none_task()))

    def test_a_battery_cannot_reach_outside_its_corpus(self):
        cases = {
            "is not a file inside the corpus": self.good(evidence=[{"item": "a.py", "file": "/etc/hosts",
                                                                     "line": 1, "text": "#"}]),
            "may not name an absolute, home or parent path": self.good(
                oracle={"tool": ["init", "/elsewhere"], "grep": "x"}),
            "`key` must be an object": self.good(key="a.py"),
            "each evidence entry must be an object": self.good(evidence=["a.py"]),
        }
        for want, t in cases.items():
            with self.subTest(want):
                self.assertTrue(any(want in f for f in self.lint(t, self.none_task())),
                                self.lint(t, self.none_task()))
        found = ae.check_tasks({"tool": {"setup": [["init", "~/repo"]]}, "tasks": [self.good()]},
                               self.tmp / "corpus")
        self.assertTrue(any("`tool.setup` may not name" in f for f in found))
        for bad in ("KG_HOME", ["KG HOME"], [1], ["PATH"], ["DYLD_INSERT_LIBRARIES"]):   # a string: one per character
            with self.subTest(state_env=bad), self.assertRaisesRegex(ae.Usage, "state_env"):
                ae.state_vars({"state_env": bad})
        self.assertEqual(ae.state_vars({"state_env": ["KG_HOME"]}), ["KG_HOME"])
        self.assertEqual(ae.state_vars({}), [])

    def test_a_symlink_in_the_corpus_is_refused(self):
        (self.tmp / "corpus" / "home").symlink_to(self.tmp)
        self.assertTrue(any("holds a symlink at home" in f
                            for f in self.lint(self.good(), self.none_task())))

    def test_a_battery_outside_the_skills_folder_is_refused(self):
        battery = self.tmp / "battery.json"
        battery.write_text(json.dumps({"corpus": "corpus", "tasks": []}))
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(ae.main(["check-tasks", str(battery)]), 2)
        self.assertIn("must be a folder under", err.getvalue())

    def test_a_battery_without_a_none_task_or_an_exact_locate_is_flagged(self):
        found = self.lint(self.good(phrasing="paraphrase"))
        self.assertTrue(any("no `none` task" in f for f in found))
        self.assertTrue(any("no exact locate task" in f for f in found))




class KeyRank(unittest.TestCase):
    """The oracle's free ranking gate: where the key first appears in a search's results."""

    def task(self, kind: str, items: list[str]) -> dict:
        return {"key": {"type": kind, "match": "path", "items": items}}

    def test_rank_is_where_every_item_has_appeared(self):
        out = json.dumps({"results": [{"id": "code:src/b.py::x"}, {"id": "code:src/a.py::y"},
                                      {"id": "code:src/rate_limits.py::z"}]})
        self.assertEqual(ae.key_rank(self.task("one", ["src/a.py"]), out), 2)
        self.assertEqual(ae.key_rank(self.task("set", ["src/a.py", "src/b.py"]), out), 2)

    def test_missing_item_or_no_results_list_is_unranked(self):
        out = json.dumps({"results": [{"id": "code:src/rate_limits.py::z"}]})
        self.assertIsNone(ae.key_rank(self.task("one", ["src/limits.py"]), out))  # no substring hit
        self.assertIsNone(ae.key_rank(self.task("one", ["src/a.py"]), json.dumps({"symbols": []})))
        self.assertIsNone(ae.key_rank(self.task("none", []), out))
        self.assertIsNone(ae.key_rank(self.task("one", ["src/a.py"]), "not json"))


class ReviewFixes(unittest.TestCase):
    """Fixes from the 2026-12-10 panel review of the oracle and grader."""

    def test_blank_answer_is_no_answer_and_trailing_punctuation_is_dropped(self):
        none = {"id": "n", "key": {"type": "none", "match": "path", "items": []}}
        self.assertEqual(ae.grade(none, "ANSWER:")["outcome"], "no-answer-line")
        self.assertEqual(ae.grade(none, "ANSWER: none.")["outcome"], "correct")
        one = {"id": "o", "key": {"type": "one", "match": "path", "items": ["src/a.py"]}}
        self.assertEqual(ae.grade(one, "ANSWER: src/a.py.")["outcome"], "correct")
        # a file with the function in a note, as the 2026-12-10 screen answered
        self.assertEqual(ae.grade(one, "ANSWER: src/a.py (slug)")["outcome"], "correct")
        name = {"id": "f", "key": {"type": "one", "match": "name", "items": ["heading_slug"]}}
        self.assertEqual(ae.grade(name, "ANSWER: pkg/md.py (heading_slug)")["outcome"], "correct")
        self.assertEqual(ae.grade(name, "ANSWER: heading_slug()")["outcome"], "correct")
        # As the 2026-12-11 screen answered: `file.py:name`, and a stray closing tag.
        self.assertEqual(ae.grade(name, "ANSWER: pkg/md.py:heading_slug")["outcome"], "correct")
        self.assertEqual(ae.grade(one, "ANSWER: src/a.py</answer>")["outcome"], "correct")
        self.assertEqual(ae.grade(one, "ANSWER: src/a.py:12")["outcome"], "correct")   # a line suffix still drops

    def test_snippet_text_is_not_a_hit(self):
        task = {"key": {"type": "one", "match": "path", "items": ["src/a.py"]}}
        quoted = json.dumps({"results": [{"id": "docs:x", "location": "docs/x.md:1-3",
                                          "snippet": "see src/a.py for details"}]})
        self.assertEqual(ae.surfaced(task, quoted), (False, "missing src/a.py"))
        self.assertIsNone(ae.key_rank(task, quoted))
        located = json.dumps({"results": [{"id": "code:src/a.py::f", "location": "src/a.py:3-9"}]})
        self.assertEqual(ae.key_rank(task, located), 1)
        name = {"key": {"type": "one", "match": "name", "items": ["append"]}}
        outline = json.dumps({"outline": [{"id": "code:s.py::Store.append"}]})
        self.assertTrue(ae.surfaced(name, outline)[0])

    def test_covers_key_needs_min_items_and_allows_extras(self):
        task = {"id": "map", "key": {"type": "covers", "match": "path", "min": 2,
                                      "items": ["src/a.py", "src/b.py", "src/c.py"]}}
        self.assertEqual(ae.grade(task, "ANSWER: src/a.py, src/c.py, src/zzz.py")["outcome"], "correct")
        self.assertEqual(ae.grade(task, "ANSWER: src/a.py, src/zzz.py")["outcome"], "wrong")
        # Listing everything is not a map: past `max` (default 3x the key) it fails.
        shotgun = ", ".join(["src/a.py", "src/b.py"] + [f"x/{i}.py" for i in range(9)])
        self.assertEqual(ae.grade(task, "ANSWER: " + shotgun)["outcome"], "wrong")
        # A bad `min` is a lint finding, not a crash at grading time.
        bad = {"id": "map", "kind": "orientation", "key": {"type": "covers", "match": "path", "min": 0,
                                                            "items": ["src/a.py"]}}
        self.assertTrue(any("needs `min`" in f for f in ae.check_tasks({"tasks": [bad]}, Path("/nonexistent"))))
        self.assertEqual(ae.answer_items("ANSWER: Store (class)"), ["Store (class)"])

    def test_returned_paths_count_files_so_a_dump_is_not_a_pass(self):
        out = json.dumps({"dependents": [{"file": "src/a.py"}, {"file": "src/b.py"}],
                          "notes": [{"id": "docs:SPEC#Goal"}],
                          "results": [{"id": "code:src/a.py::f", "snippet": "see src/zz.py"}]})
        # lane prefix and symbol suffix dropped, duplicates merged, snippet text ignored, a bare
        # section id with no file name not counted
        self.assertEqual(ae.returned_paths(out), {"src/a.py", "src/b.py"})
        self.assertEqual(ae.returned_paths("not json"), set())

    def test_none_task_judged_on_the_code_lane_only(self):
        task = {"key": {"type": "none", "match": "path", "items": []}}
        docs_mention = json.dumps({"results": [{"id": "root:x"}], "scope": {"searched": [
            {"lane": "code", "rung": "any-term"}, {"lane": "root", "rung": "all-terms"}]}})
        self.assertTrue(ae.surfaced(task, docs_mention)[0])
        code_hit = json.dumps({"results": [{"id": "code:x"}], "scope": {"searched": [
            {"lane": "code", "rung": "all-terms"}]}})
        self.assertFalse(ae.surfaced(task, code_hit)[0])

    def test_tasks_must_name_a_declared_purpose(self):
        task = {"id": "t", "kind": "structural", "phrasing": "paraphrase", "question": "q",
                "key": {"type": "one", "match": "path", "items": ["a.py"]}}
        found = ae.check_tasks({"purposes": ["impact"], "tasks": [task]}, Path("/nonexistent"))
        self.assertTrue(any("`purpose` must name one of" in f for f in found))
        found = ae.check_tasks({"purposes": ["impact"], "tasks": [{**task, "control": True}]}, Path("/nonexistent"))
        self.assertFalse(any("`purpose`" in f for f in found))

    def test_graph_only_task_needs_no_grep(self):
        task = {"oracle": {"tool": ["backlinks", "a.py"], "grep": None},
                "key": {"type": "set", "match": "path", "items": ["b.py"]}}
        self.assertEqual(ae.grep_arm(task, Path("/nonexistent")), (None, "graph-only: no single pattern"))


class Snapshot(unittest.TestCase):
    """A pinned commit as a corpus: excluded paths (answer keys, private notes) never get in."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.saved = ae.SNAPSHOTS
        ae.SNAPSHOTS = Path(cls.tmp.name)
        repo = ae.SKILLS.parent
        head = ae.procguard.run(["git", "-C", str(repo), "rev-parse", "HEAD"], timeout=30,
                                capture_output=True, text=True).stdout.strip()
        cls.battery = repo / "skills" / "x" / "battery.json"   # only its folder is used
        cls.spec = {"git": "../..", "ref": head,
                    "exclude": ["tasks/**", "_RESEARCH/**", ".claude/**", "skills/*/evals/**"]}
        cls.root = ae.snapshot(cls.spec, cls.battery)

    @classmethod
    def tearDownClass(cls):
        ae.SNAPSHOTS = cls.saved
        cls.tmp.cleanup()

    def test_excluded_paths_and_links_are_absent(self):
        self.assertTrue((self.root / "skills" / "kg" / "scripts" / "kg.py").is_file())
        self.assertFalse((self.root / "tasks").exists())
        self.assertFalse((self.root / ".claude").exists())
        self.assertEqual(sorted(self.root.glob("skills/*/evals")), [])
        self.assertEqual(ae.symlinks_in(self.root), [])

    def test_superseded_snapshot_of_the_same_repo_is_removed(self):
        # A fresh copy is kept (another run may be reading it); a day-old one goes.
        fresh = ae.snapshot({**self.spec, "exclude": self.spec["exclude"] + ["images/**"]}, self.battery)
        self.assertTrue(self.root.exists(), "a snapshot under a day old must survive")
        shutil.rmtree(fresh)
        (ae.SNAPSHOTS / (fresh.name + ".of")).unlink()
        old = time.time() - 2 * 86400
        os.utime(ae.SNAPSHOTS / (self.root.name + ".of"), (old, old))
        other = ae.snapshot({**self.spec, "exclude": self.spec["exclude"] + ["images/**"]}, self.battery)
        self.assertFalse(self.root.exists(), "the day-old snapshot of the same repo should be gone")
        self.assertFalse((other / ".snapshot-of").exists())   # no host path inside a corpus
        self.assertEqual(sorted(p.name for p in ae.SNAPSHOTS.iterdir()), sorted([other.name, other.name + ".of"]))
        type(self).root = ae.snapshot(self.spec, self.battery)   # restore for the other tests

    def test_reused_and_refuses_a_moving_ref(self):
        self.assertEqual(ae.snapshot(self.spec, self.battery), self.root)
        with self.assertRaisesRegex(ae.Usage, "full 40-character commit id"):
            ae.snapshot({**self.spec, "ref": "HEAD"}, self.battery)
        with self.assertRaisesRegex(ae.Usage, "must name a git repo's root"):
            ae.snapshot({**self.spec, "git": "."}, self.battery)   # skills/x is not a repo root

    def test_glob_re(self):
        r = ae.glob_re("skills/*/evals/**")
        self.assertTrue(r.fullmatch("skills/kg/evals/battery/battery.json"))
        self.assertFalse(r.fullmatch("skills/kg/scripts/evals.py"))
        self.assertTrue(ae.glob_re("tasks/**").fullmatch("tasks/reviews/a/b.md"))
        self.assertFalse(ae.glob_re("tasks/**").fullmatch("skills/tasks.md"))


if __name__ == "__main__":
    unittest.main()
