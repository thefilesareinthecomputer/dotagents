"""answer_eval: the grader's rules, the battery lint, and the oracle on the kg battery."""
from __future__ import annotations

import contextlib
import hashlib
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

    def test_a_folder_matches_with_or_without_its_trailing_slash(self):
        t = {"id": "t", "key": {"type": "set", "match": "path", "items": ["docs/adr", "tests"]}}
        self.assertEqual(ae.grade(t, "ANSWER: docs/adr/, tests/")["outcome"], "correct")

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
        return ae.check_tasks({"tool": {"script": "x.py", "setup": []}, "purposes": ["locate"],
                               "tasks": list(tasks)}, self.tmp / "corpus")

    def good(self, **change) -> dict:
        t = {"id": "go", "kind": "locate", "phrasing": "exact", "question": "Where is go?", "purpose": "locate",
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
        found = ae.check_tasks({"tool": {"setup": [["init", "~/repo"]]}, "purposes": ["locate"], "tasks": [self.good()]},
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

    def test_a_folder_in_the_corpus_is_a_valid_path_item(self):
        (self.tmp / "corpus" / "pkg").mkdir()
        (self.tmp / "corpus" / "pkg" / "b.py").write_text("x = 1\n")
        t = self.good(id="where", kind="orientation", key={"type": "one", "match": "path", "items": ["pkg"]},
                      evidence=[{"item": "pkg", "file": "pkg/b.py", "line": 1, "text": "x = 1"}])
        self.assertEqual(self.lint(self.good(), t, self.none_task()), [])

    def test_a_battery_must_declare_its_purposes(self):
        # Without declared purposes, no task can be held to what the tool is for, so the
        # purpose check would pass silently over every task.
        for battery in ({"tasks": [self.good(), self.none_task()]},
                        {"purposes": [], "tasks": [self.good(), self.none_task()]},
                        {"purposes": "locate", "tasks": [self.good(), self.none_task()]}):
            with self.subTest(purposes=battery.get("purposes")):
                found = ae.check_tasks(battery, self.tmp / "corpus")
                self.assertTrue(any("declare its `purposes`" in f for f in found), found)

    def test_check_tasks_lints_several_batteries_and_names_each(self):
        skills = self.tmp / "skills"
        for name, purposes in (("good", ["locate"]), ("bad", None)):
            folder = skills / name
            shutil.copytree(self.tmp / "corpus", folder / "corpus")
            battery = {"corpus": "corpus", "tool": {"script": "x.py", "setup": []},
                       "tasks": [self.good(), self.none_task()]}
            if purposes:
                battery["purposes"] = purposes
            (folder / "battery.json").write_text(json.dumps(battery))
        out, err = io.StringIO(), io.StringIO()
        old, ae.SKILLS = ae.SKILLS, skills.resolve()
        self.addCleanup(setattr, ae, "SKILLS", old)
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ae.main(["check-tasks", str(skills / "good" / "battery.json"),
                            str(skills / "bad" / "battery.json")])
        self.assertEqual(code, 1, out.getvalue() + err.getvalue())
        text = out.getvalue()
        self.assertIn("good/battery.json: 2 task(s), no findings", text)
        self.assertRegex(text, r"bad/battery\.json: .*declare its `purposes`")
        with contextlib.redirect_stdout(io.StringIO()) as only_good:
            self.assertEqual(ae.main(["check-tasks", str(skills / "good" / "battery.json")]), 0)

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
        self.assertFalse(any("purpose" in f for f in found))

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
                    "exclude": ["tasks/**", ".claude/**", "skills/*/evals/**"]}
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


def tree_digest(root: Path) -> str:
    """Every file under root, .git included, by path, size and content."""
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        if p.is_file():
            h.update(p.relative_to(root).as_posix().encode() + p.read_bytes())
    return h.hexdigest()


class HistoryFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = tempfile.TemporaryDirectory()
        cls.addClassCleanup(root.cleanup)
        cls.template = Path(root.name) / "source"
        env = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
        def git(*a, cwd=cls.template):
            return ae.procguard.run(["git", *a], cwd=cwd, env=env, timeout=30,
                                                             capture_output=True, text=True, check=True).stdout
        cls.template.mkdir()
        git("init", "-q", "-b", "main")
        cls.shas = []
        for n in (1, 2, 3):
            (cls.template / f"f{n}.md").write_text(f"note {n}\n")
            git("add", "-A")
            git("commit", "-q", "-m", f"commit {n}")
            cls.shas.append(git("rev-parse", "HEAD").strip())
        cls.git = staticmethod(git)

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="answer-eval-history-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        saved = ae.SNAPSHOTS
        ae.SNAPSHOTS = self.tmp / "snapshots"
        self.addCleanup(setattr, ae, "SNAPSHOTS", saved)
        self.src = self.tmp / "src"
        shutil.copytree(self.template, self.src)
        self.battery = self.tmp / "battery.json"


class SnapshotWithHistory(HistoryFixture):
    """A pinned history snapshot excludes later commits."""

    def test_history_up_to_the_pinned_commit_and_the_source_untouched(self):
        before = tree_digest(self.src)
        root = ae.snapshot({"git": "src", "ref": self.shas[1], "history": True}, self.battery)
        self.assertEqual(tree_digest(self.src), before, "the source repo was written")
        self.assertEqual(sorted(p.name for p in root.iterdir() if p.name != ".git"), ["f1.md", "f2.md"])
        log = self.git("log", "--all", "--format=%s", cwd=root).split("\n")
        self.assertEqual([l for l in log if l], ["commit 2", "commit 1"])   # commit 3 is not there
        self.assertEqual(self.git("status", "--porcelain", cwd=root), "")
        self.assertEqual(self.git("remote", cwd=root), "")                    # no way back to the source

    def test_history_and_exclude_are_refused_together(self):
        with self.assertRaisesRegex(ae.Usage, "history"):
            ae.snapshot({"git": "src", "ref": self.shas[1], "history": True, "exclude": ["f1.md"]},
                        self.battery)

    def test_a_trial_copy_keeps_a_root_git_and_skips_the_rest(self):
        root = ae.snapshot({"git": "src", "ref": self.shas[2], "history": True}, self.battery)
        (root / "node_modules").mkdir()
        (root / "node_modules" / "x.js").write_text("x")
        dest = self.tmp / "trial"
        ae.copy_corpus(root, dest)
        self.assertTrue((dest / ".git").is_dir())
        self.assertFalse((dest / "node_modules").exists())
        self.assertEqual(len([l for l in self.git("log", "--format=%s", cwd=dest).split("\n") if l]), 3)
        plain = self.tmp / "plain"
        (plain / "sub" / ".git").mkdir(parents=True)
        (plain / "a.md").write_text("a")
        ae.copy_corpus(plain, self.tmp / "plain-copy")
        self.assertFalse((self.tmp / "plain-copy" / "sub" / ".git").exists())


class SnapshotSafety(HistoryFixture):
    """A history snapshot carries nothing that leads back to the source, builds from a shallow clone,
    and is scanned when the clone is shallow (its older commits were never scanned); a folder corpus
    never ships its own .git."""

    def setUp(self):
        super().setUp()
        self.scanned = []
        saved = ae.scan_tree
        ae.scan_tree = lambda root: self.scanned.append(root) or ("clean", "")
        self.addCleanup(setattr, ae, "scan_tree", saved)

    def test_no_file_under_the_snapshots_git_names_the_source(self):
        root = ae.snapshot({"git": "src", "ref": self.shas[1], "history": True}, self.battery)
        named = [p.relative_to(root).as_posix() for p in (root / ".git").rglob("*")
                 if p.is_file() and str(self.src).encode() in p.read_bytes()]
        self.assertEqual(named, [])
        self.assertFalse((root / ".git" / "FETCH_HEAD").exists())
        self.assertFalse((root / ".git" / "logs").exists())
        self.assertEqual(self.scanned, [], "a full clone's history needs no scan")

    def test_a_shallow_source_is_scanned_unless_its_table_records_that_commit_scanned(self):
        # refcopy's table beside the clones records each clone's scanned commit (the user, 2026-12-14).
        shallow = self.tmp / "shallow"
        self.git("clone", "-q", "--depth", "2", f"file://{self.src}", str(shallow), cwd=self.tmp)
        table = self.tmp / "kinds.json"
        table.write_text(json.dumps({"kinds": {}, "clones": {"shallow": {
            "commit": self.shas[2], "cloned": "2026-12-14T00:00:00Z", "scanned": "2026-12-14T00:00:00Z"}}}))
        root = ae.snapshot({"git": "shallow", "ref": self.shas[2], "history": True}, self.battery)
        self.assertEqual(sorted(p.name for p in root.iterdir() if p.name != ".git"), ["f1.md", "f2.md", "f3.md"])
        self.assertEqual([l for l in self.git("log", "--format=%s", cwd=root).split("\n") if l],
                         ["commit 3", "commit 2"])   # up to the clone's shallow boundary
        self.assertEqual(self.scanned, [], "the table records this commit as scanned")
        ae.snapshot({"git": "shallow", "ref": self.shas[1], "history": True}, self.battery)
        self.assertEqual(len(self.scanned), 1, "an older commit was never scanned")
        table.write_text(json.dumps({"kinds": {}, "clones": {"shallow": {
            "commit": self.shas[2], "cloned": "2026-12-14T00:00:00Z", "scanned": None}}}))
        shutil.rmtree(root)
        ae.snapshot({"git": "shallow", "ref": self.shas[2], "history": True}, self.battery)
        self.assertEqual(len(self.scanned), 2, "brought in unscanned, so scanned here")
        table.unlink()
        shutil.rmtree(root)
        ae.snapshot({"git": "shallow", "ref": self.shas[2], "history": True}, self.battery)
        self.assertEqual(len(self.scanned), 3, "no record, so scanned here")

    def test_a_finding_or_a_missing_scanner_refuses_the_snapshot(self):
        shallow = self.tmp / "shallow"
        self.git("clone", "-q", "--depth", "2", f"file://{self.src}", str(shallow), cwd=self.tmp)
        for result, said in ((("infected", "f3.md: Eicar FOUND"), "Eicar FOUND"),
                             (("unavailable", "ClamAV's clamscan is not installed"), "install ClamAV")):
            ae.scan_tree = lambda root, r=result: r
            with self.assertRaisesRegex(ae.Usage, said):
                ae.snapshot({"git": "shallow", "ref": self.shas[1], "history": True}, self.battery)
            self.assertEqual([p for p in ae.SNAPSHOTS.iterdir() if not p.name.startswith(".")], [])

    def test_a_folder_corpus_never_ships_its_root_git(self):
        plain = self.tmp / "plain"
        (plain / ".git").mkdir(parents=True)
        (plain / ".git" / "config").write_text("[remote]\n")
        (plain / "a.md").write_text("a")
        ae.copy_corpus(plain, self.tmp / "plain-copy")
        self.assertFalse((self.tmp / "plain-copy" / ".git").exists())
        self.assertTrue((self.tmp / "plain-copy" / "a.md").is_file())

    def test_an_overlay_is_laid_over_the_snapshot_and_checked(self):
        overlay = self.tmp / "overlay"
        (overlay / "kb").mkdir(parents=True)
        (overlay / "kb" / "user-stories.md").write_text("# board\n")
        spec = {"git": "src", "ref": self.shas[1], "history": True, "overlay": "overlay"}
        root = ae.snapshot(spec, self.battery)
        self.assertEqual((root / "kb" / "user-stories.md").read_text(), "# board\n")
        (overlay / "kb" / "user-stories.md").write_text("# board, edited\n")
        self.assertEqual((ae.snapshot(spec, self.battery) / "kb" / "user-stories.md").read_text(),
                         "# board, edited\n")   # an edited overlay is a new snapshot
        (overlay / "link").symlink_to(overlay / "kb")
        with self.assertRaisesRegex(ae.Usage, "overlay.*symlink"):
            ae.snapshot(spec, self.battery)
        with self.assertRaisesRegex(ae.Usage, "overlay.*folder beside the battery"):
            ae.snapshot({**spec, "overlay": "../elsewhere"}, self.battery)


class MultiRepo(unittest.TestCase):
    """A corpus of several pinned repos side by side, one folder each, for questions across them."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="answer-eval-multi-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        saved = ae.SNAPSHOTS
        ae.SNAPSHOTS = self.tmp / "snapshots"
        self.addCleanup(setattr, ae, "SNAPSHOTS", saved)
        self.refs = {}
        for name, fname in (("r1", "auth.py"), ("r2", "login.ts")):
            repo = self.tmp / name
            repo.mkdir()
            (repo / fname).write_text("def check(): pass\n")
            env = ae.clean_git_env()
            for args in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "one"]):
                ae.procguard.run(["git", *args], cwd=repo, env=env, timeout=30, capture_output=True, check=True)
            self.refs[name] = ae.procguard.run(["git", "rev-parse", "HEAD"], cwd=repo, env=env, timeout=30,
                                               capture_output=True, text=True).stdout.strip()

    def battery(self, repos):
        path = self.tmp / "battery.json"
        path.write_text(json.dumps({"corpus": {"repos": repos}, "tasks": []}))
        return path

    def test_each_repo_gets_its_own_folder_and_no_git(self):
        _, root = ae.load(self.battery({"one": {"git": "r1", "ref": self.refs["r1"]},
                                        "two": {"git": "r2", "ref": self.refs["r2"]}}))
        have = sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())
        self.assertEqual(have, ["one/auth.py", "two/login.ts"])
        self.assertEqual(ae.load(self.battery({"one": {"git": "r1", "ref": self.refs["r1"]},
                                               "two": {"git": "r2", "ref": self.refs["r2"]}}))[1], root)

    def test_a_part_with_history_or_a_single_part_is_refused(self):
        with self.assertRaisesRegex(ae.Usage, "takes no `history`"):
            ae.load(self.battery({"one": {"git": "r1", "ref": self.refs["r1"], "history": True},
                                  "two": {"git": "r2", "ref": self.refs["r2"]}}))
        with self.assertRaisesRegex(ae.Usage, "at least two repos"):
            ae.load(self.battery({"one": {"git": "r1", "ref": self.refs["r1"]}}))
        with self.assertRaisesRegex(ae.Usage, "folder name"):
            ae.load(self.battery({"../up": {"git": "r1", "ref": self.refs["r1"]},
                                  "two": {"git": "r2", "ref": self.refs["r2"]}}))

    def test_an_each_key_needs_a_hit_in_every_repo(self):
        t = {"id": "t", "key": {"type": "covers", "min": 2, "each": ["one", "two"],
                                "items": ["one/auth.py", "two/login.ts", "two/session.ts"]}}
        self.assertEqual(ae.grade(t, "ANSWER: two/login.ts, two/session.ts")["outcome"], "wrong")
        self.assertEqual(ae.grade(t, "ANSWER: one/auth.py, two/login.ts")["outcome"], "correct")
        shown = json.dumps({"results": [{"path": "two/login.ts"}, {"path": "two/session.ts"}]})
        self.assertEqual(ae.surfaced(t, shown), (False, "no item from one; missing one/auth.py"))

    def test_check_tasks_holds_each_to_the_keys_repos(self):
        _, root = ae.load(self.battery({"one": {"git": "r1", "ref": self.refs["r1"]},
                                        "two": {"git": "r2", "ref": self.refs["r2"]}}))
        t = {"id": "c", "question": "q", "kind": "locate", "phrasing": "exact", "purpose": "compare",
             "key": {"type": "covers", "min": 1, "each": ["one", "three"], "items": ["one/auth.py"]},
             "evidence": [{"item": "one/auth.py", "file": "one/auth.py", "line": 1, "text": "def check"}],
             "oracle": {"tool": ["find", "check"], "grep": "check"}}
        found = ae.check_tasks({"purposes": ["compare"], "tasks": [t], "tool": {}}, root)
        self.assertIn("task c: `key.each` names three, which no key item is under", found)


class CopyCorpus(unittest.TestCase):
    """Trial copies clone files where the disk allows it (APFS) and copy them elsewhere."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="answer-eval-copy-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        (self.tmp / "src" / "sub").mkdir(parents=True)
        (self.tmp / "src" / "sub" / "a.md").write_text("alpha\n")

    def test_a_clone_that_fails_falls_back_to_a_copy(self):
        saved = ae._clonefile
        calls = []
        ae._clonefile = lambda src, dst, flags: calls.append(src) or -1
        self.addCleanup(setattr, ae, "_clonefile", saved)
        ae.copy_corpus(self.tmp / "src", self.tmp / "dst")
        self.assertEqual((self.tmp / "dst" / "sub" / "a.md").read_text(), "alpha\n")
        self.assertEqual(len(calls), 1)

    @unittest.skipUnless(sys.platform == "darwin", "clonefile is macOS only")
    def test_the_clone_is_used_where_the_disk_allows(self):
        self.assertIsNotNone(ae._clonefile)
        real, used = ae._clonefile, []

        def spy(src, dst, flags):
            used.append(src)
            return real(src, dst, flags)
        ae._clonefile = spy
        self.addCleanup(setattr, ae, "_clonefile", real)
        ae.copy_corpus(self.tmp / "src", self.tmp / "dst")
        self.assertEqual((self.tmp / "dst" / "sub" / "a.md").read_text(), "alpha\n")
        self.assertEqual(len(used), 1)


class AgentConfig(unittest.TestCase):
    """A repo's own agent config is renamed in a trial copy, so it never loads, and an answer
    naming the renamed path is graded as the original."""

    def test_renamed_in_the_copy_and_graded_as_the_original(self):
        from trigger_eval import check_fixture
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for rel in (".claude/rules/a.md", "CLAUDE.md", "sub/CLAUDE.md", "sub/.claude/settings.json",
                        ".mcp.json", "AGENTS.md"):
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_text("x\n")
            ae.quiet_agent_config(root)
            check_fixture(root)   # refuses .claude/ and .mcp.json: nothing left to refuse
            have = sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())
            self.assertEqual(have, [".claude-repo/rules/a.md", "AGENTS.md", "CLAUDE.repo.md",
                                    "sub/.claude-repo/settings.json", "sub/CLAUDE.repo.md"])
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "CLAUDE.md").write_text("x\n")
            (Path(tmp) / "CLAUDE.repo.md").write_text("the repo's own\n")
            with self.assertRaisesRegex(FileExistsError, "CLAUDE.repo.md already exists"):
                ae.quiet_agent_config(Path(tmp))
        t = task("set", [".claude/rules/a.md", "sub/CLAUDE.md"])
        g = ae.grade(t, "ANSWER: .claude-repo/rules/a.md, sub/CLAUDE.repo.md", Path("/repo"))
        self.assertEqual(g["outcome"], "correct", g)


class OracleCovers(unittest.TestCase):
    """A `covers` key is surfaced when the tool or grep shows at least `min` of its items."""

    def test_oracle_requires_real_hits_and_a_valid_negative(self):
        positive = {"key": {"type": "one", "items": ["a.md"]}}
        for output in ("a.md", '{"results": [], "skipped": [{"path":"a.md"}]}'):
            self.assertFalse(ae.surfaced(positive, output)[0], output)
        negative = {"key": {"type": "none", "items": []}}
        for output in ('{"scope":{"searched":[{}]}}', '{"results":[{}],"scope":{"searched":[{}]}}'):
            self.assertFalse(ae.surfaced(negative, output)[0], output)

    def test_coverage_rank_is_first_prefix_that_meets_the_key(self):
        t = {"key": {"type":"covers", "min":2, "items":["x/a.md","x/b.md","y/c.md"]}}
        out = json.dumps({"results":[{"path":p} for p in ["x/a.md","x/b.md","noise.md","y/c.md"]]})
        self.assertEqual(ae.key_rank(t, out), 2)
        t["key"]["each"] = ["x", "y"]
        self.assertEqual(ae.key_rank(t, out), 4)

    def test_grep_names_match_whole_dates_and_story_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "log.md").write_text("match 2026-02-17 STORY-000105 Store.append\n")
            for key, expected in (("2026-02-17", True), ("STORY-000105", True),
                                  ("append", True), ("000105", False), ("STORY", False)):
                task = {"oracle": {"grep": "match"}, "key": {"type": "one", "match": "name", "items": [key]}}
                self.assertEqual(ae.grep_arm(task, root)[0], expected, key)

    def test_covers_needs_min_items_not_all(self):
        t = {"id": "t", "key": {"type": "covers", "min": 2, "items": ["a.md", "b.md", "c.md"]},
             "oracle": {"grep": "x"}}
        two = json.dumps({"results": [{"path": "a.md"}, {"path": "b.md"}]})
        one = json.dumps({"results": [{"path": "a.md"}]})
        self.assertEqual(ae.surfaced(t, two)[0], True)
        self.assertEqual(ae.surfaced(t, one), (False, "1 of 3 found, 2 needed; missing b.md, c.md"))
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("a.md", "b.md"):
                (Path(tmp) / name).write_text("x\n")
            self.assertEqual(ae.grep_arm(t, Path(tmp))[0], True)
            (Path(tmp) / "b.md").unlink()
            self.assertEqual(ae.grep_arm(t, Path(tmp))[0], False)


def vrow(task, arm, outcome, purpose="concept", used=False, tokens=1000, calls=10, control=False,
         model="m", battery="b", read=10000):
    return {"task": task, "arm": arm, "outcome": outcome, "purpose": purpose, "used_tool": used,
            "control": control, "tool_calls": calls, "read_bytes": read, "model": model, "battery": battery,
            "usage": {"input_tokens": tokens, "output_tokens": 0}}


LINES = {"gain_points": 5, "cost_cut_pct": 15, "chosen_pct": 25}


class Verdict(unittest.TestCase):
    """Pass or fail per model, purpose and tool arm, against the user's pass lines."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="answer-eval-verdict-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        (self.tmp / "lines.json").write_text(json.dumps(LINES))

    def record(self, name, rows):
        path = self.tmp / "runs" / f"{name}.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps({"battery": "b.json", "model": "m", "arms": [], "rows": rows}))
        return path

    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ae.main(["verdict", "--passlines", str(self.tmp / "lines.json"), *argv])
        return code, out.getvalue() + err.getvalue()

    def test_no_evidence_cannot_pass_and_missing_cost_is_not_free(self):
        for rows in ([], [vrow("a", "without", "contaminated")]):
            self.record("one", rows)
            code, out = self.run_main("--require-all", str(self.tmp / "runs"))
            self.assertEqual(code, 1, out)
            self.assertIn("no eligible", out)
        rows = [vrow("a", "without", "correct"), vrow("a", "skill", "correct")]
        rows[1].pop("usage")
        fig = ae.verdict(rows, LINES)["m"]["concept"]["skill"]
        self.assertFalse(fig["pass"])
        self.assertIsNone(fig["token_cut_pct"])

    def test_unequal_trial_counts_do_not_reweight_tasks(self):
        rows = [vrow("a", "without", "correct"), vrow("b", "without", "wrong"),
                vrow("a", "skill", "correct"), vrow("b", "skill", "wrong"),
                vrow("a", "skill", "correct")]
        fig = ae.verdict(rows, LINES)["m"]["concept"]["skill"]
        self.assertEqual(fig["correct_pct"], 50)
        self.assertFalse(fig["pass"])

    def test_more_correct_passes_and_a_tie_at_the_same_cost_fails(self):
        rows = [vrow("a", "without", "wrong"), vrow("a", "with", "correct", used=True),
                vrow("b", "without", "correct", "markdown"), vrow("b", "with", "correct", "markdown", used=True)]
        v = ae.verdict(rows, LINES)["m"]
        self.assertTrue(v["concept"]["with"]["pass"], v)
        self.assertEqual(v["concept"]["with"]["gain_points"], 100.0)
        self.assertFalse(v["markdown"]["with"]["pass"], v)

    def test_cheaper_at_equal_correctness_passes_and_less_correct_never_does(self):
        rows = [vrow("a", "without", "correct", tokens=1000, calls=10),
                vrow("a", "with", "correct", used=True, tokens=800, calls=10)]
        self.assertTrue(ae.verdict(rows, LINES)["m"]["concept"]["with"]["pass"])
        rows = [vrow("a", "without", "correct"), vrow("b", "without", "correct"),
                vrow("a", "with", "correct", used=True, tokens=10, calls=1),
                vrow("b", "with", "wrong", used=True, tokens=10, calls=1)]
        self.assertFalse(ae.verdict(rows, LINES)["m"]["concept"]["with"]["pass"])

    def test_bytes_read_count_as_cost(self):
        rows = [vrow("a", "without", "correct", read=10000),
                vrow("a", "with", "correct", used=True, read=5000)]
        v = ae.verdict(rows, LINES)["m"]["concept"]["with"]
        self.assertEqual((v["read_cut_pct"], v["pass"]), (50.0, True), v)

    def test_how_often_the_tool_was_chosen_and_the_headroom_sit_beside_pass(self):
        rows = [vrow(t, "without", "wrong") for t in "abcd"] + [vrow("e", "without", "correct")]
        rows += [vrow("a", "with", "correct", used=True)] + [vrow(t, "with", "correct") for t in "bcde"]
        v = ae.verdict(rows, LINES)["m"]["concept"]["with"]
        self.assertEqual((v["chosen_pct"], v["chosen_met"], v["headroom_points"], v["pass"]),
                         (20.0, False, 80.0, True), v)
        self.record("one", rows)
        code, out = self.run_main(str(self.tmp / "runs"))
        self.assertEqual(code, 0, out)
        self.assertIn("chosen 20.0% (line 25%, short)", out)
        self.assertIn("headroom 80.0 pts", out)

    def test_tasks_pair_within_their_battery_and_models_are_judged_apart(self):
        # Task `a` in battery b1 and task `a` in b2 are different questions: each pairs with its own.
        rows = [vrow("a", "without", "wrong", battery="b1"), vrow("a", "with", "correct", used=True, battery="b1"),
                vrow("a", "without", "correct", battery="b2")]
        v = ae.verdict(rows, LINES)["m"]["concept"]["with"]
        self.assertEqual((v["tasks"], v["without_correct_pct"], v["pass"]), (1, 0.0, True), v)
        rows = [vrow("a", "without", "wrong", model="haiku"), vrow("a", "with", "correct", used=True, model="haiku"),
                vrow("a", "without", "correct", model="sonnet"), vrow("a", "with", "wrong", used=True, model="sonnet")]
        v = ae.verdict(rows, LINES)
        self.assertEqual((v["haiku"]["concept"]["with"]["pass"], v["sonnet"]["concept"]["with"]["pass"]),
                         (True, False))
        self.record("one", rows)
        code, out = self.run_main(str(self.tmp / "runs"))
        self.assertRegex(out, r"haiku\s+concept\s+with\s+pass")
        self.assertRegex(out, r"sonnet\s+concept\s+with\s+fail")

    def test_controls_and_contaminated_trials_are_left_out(self):
        rows = [vrow("a", "without", "wrong"), vrow("a", "with", "correct", used=True),
                vrow("c", "without", "correct", control=True), vrow("c", "with", "wrong", control=True),
                vrow("x", "without", "contaminated"), vrow("x", "with", "wrong", used=True)]
        v = ae.verdict(rows, LINES)["m"]["concept"]["with"]
        self.assertEqual((v["tasks"], v["pass"]), (1, True), v)

    def test_each_tool_arm_is_judged_on_its_own(self):
        rows = [vrow("a", "without", "wrong"), vrow("a", "with", "correct", used=True),
                vrow("a", "skill", "wrong", used=True)]
        v = ae.verdict(rows, LINES)["m"]["concept"]
        self.assertEqual((v["with"]["pass"], v["skill"]["pass"]), (True, False))

    def test_the_command_reads_folders_and_requires_what_it_is_told(self):
        self.record("one", [vrow("a", "without", "wrong"), vrow("a", "with", "correct", used=True)])
        self.record("two", [vrow("b", "without", "correct", "markdown"),
                            vrow("b", "with", "correct", "markdown", used=True)])
        runs = str(self.tmp / "runs")
        code, out = self.run_main(runs)
        self.assertEqual(code, 0, out)
        self.assertRegex(out, r"concept\s+with\s+pass")
        self.assertRegex(out, r"markdown\s+with\s+fail")
        self.assertEqual(self.run_main("--require", "concept", runs)[0], 0)
        self.assertEqual(self.run_main("--require", "markdown", runs)[0], 1)
        self.assertEqual(self.run_main("--require-all", runs)[0], 1)
        code, out = self.run_main("--require", "terrain", runs)
        self.assertEqual(code, 1)
        self.assertIn("no trials measure `terrain`", out)

    def test_an_incomplete_or_unreadable_input_never_reads_as_a_verdict(self):
        self.record("one", [vrow("a", "with", "correct", used=True)])           # no baseline arm
        code, out = self.run_main(str(self.tmp / "runs"))
        self.assertEqual(code, 1)
        self.assertIn("no `without` trials", out)
        (self.tmp / "lines.json").write_text(json.dumps({"gain_points": 5, "typo": 1}))
        self.assertEqual(self.run_main(str(self.tmp / "runs"))[0], 2)
        (self.tmp / "lines.json").write_text(json.dumps(LINES))
        self.assertEqual(self.run_main(str(self.tmp / "empty-folder"))[0], 2)
        rows = [vrow("a", "without", "wrong", purpose=None), vrow("a", "with", "correct", purpose=None)]
        self.record("one", rows)
        code, out = self.run_main(str(self.tmp / "runs"))
        self.assertEqual(code, 1)
        self.assertIn("names no purpose", out)
        rows = [vrow("a", "without", "wrong", model=None), vrow("a", "with", "correct", used=True, model=None)]
        self.record("one", rows)
        code, out = self.run_main(str(self.tmp / "runs"))
        self.assertEqual(code, 1)
        self.assertIn("task a (without) names no model or battery", out)


if __name__ == "__main__":
    unittest.main()
