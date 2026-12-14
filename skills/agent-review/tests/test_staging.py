#!/usr/bin/env python3
"""Tests for skills/agent-review/scripts/staging.py, the module agent-review and agent-conference
share for the files a call reads. In-process; no model, no network.
Run: python3 -m unittest discover -s skills/agent-review/tests -v
"""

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
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
import staging as st  # noqa: E402


class TestExcerpts(unittest.TestCase):
    """`--file path:START-END` stages only those lines, each shown with its number in the whole
    file, so a member can still cite path:line."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="excerpts-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.src = self.tmp / "src"
        self.src.mkdir()
        (self.src / "a.py").write_text("".join(f"line {i}\n" for i in range(1, 21)))
        (self.src / "b.md").write_text("# b\n")

    def test_specs_split_merge_and_refuse(self):
        a = str(self.src / "a.py")
        files, ranges = st.split_file_specs([f"{a}:5-7", str(self.src / "b.md"), f"{a}:7-9,15-16"])
        self.assertEqual(files, [a, str(self.src / "b.md")])
        self.assertEqual(ranges, {a: [[5, 9], [15, 16]]})          # overlaps merge, order kept
        for bad, want in ((f"{a}:9-3", "START <= END"), (f"{a}:0-2", "START <= END")):
            with self.subTest(bad=bad), self.assertRaises(st.ReviewError) as cm:
                st.split_file_specs([bad])
            self.assertIn(want, str(cm.exception))
        with self.assertRaises(st.ReviewError) as cm:
            st.split_file_specs([a, f"{a}:1-2"])
        self.assertIn("both whole and as line ranges", str(cm.exception))
        odd = self.src / "odd:1-2"                                   # a real file with such a name stays whole
        odd.write_text("x\n")
        self.assertEqual(st.split_file_specs([str(odd)]), ([str(odd)], {}))

    def stage(self, specs):
        files, ranges = st.split_file_specs(specs)
        paths, rels = st.validate_files(files, str(self.src))
        out = self.tmp / "out"
        return st.stage_files(paths, rels, out, sanitize=False, excerpts=st.excerpts_by_rel(files, rels, ranges))

    def test_only_the_ranges_are_inlined_with_their_real_numbers(self):
        stage, record = self.stage([f"{self.src / 'a.py'}:5-6,18-18", str(self.src / "b.md")])
        text, n = st.inline_files(stage)
        self.assertEqual(n, 2)                                       # the excerpt record is not a file
        self.assertIn("## a.py (lines 5-6, 18-18 of 20)", text)
        self.assertIn(" 5: line 5\n 6: line 6\n    ...\n18: line 18", text)
        self.assertNotIn("line 7", text)
        self.assertIn("## b.md\n\n```\n1: # b\n```", text)           # a whole file is unchanged
        self.assertEqual(record["excerpts"], {"a.py": [[5, 6], [18, 18]]})
        # the pointer manifest names the same ranges and sizes
        manifest = st.pointer_manifest(stage, ["a.py", "b.md"], None, {"b.md": "the readme | why"})
        self.assertIn("| a.py (lines 5-6, 18-18) | 20 |", manifest)
        self.assertIn("| b.md | 1 |", manifest)
        self.assertIn("the readme / why |", manifest)                 # a pipe in a reason cannot break the table

    def test_git_state_in_the_stage_is_never_inlined(self):
        stage, _ = self.stage([str(self.src / "a.py")])
        (stage / ".git").mkdir()
        (stage / ".git" / "config").write_text("GIT-BYTES\n")
        text, n = st.inline_files(stage)
        self.assertEqual(n, 1)
        self.assertNotIn("GIT-BYTES", text)
        self.assertEqual(st.staged_rels(stage), ["a.py"])
        # a file under review in such a folder would vanish from the bundle, so staging refuses it
        (self.src / ".git").mkdir()
        (self.src / ".git" / "notes.md").write_text("# x\n")
        with self.assertRaises(st.ReviewError) as cm:
            self.stage([str(self.src / ".git" / "notes.md")])
        self.assertIn("never sent to a model", str(cm.exception))
        # in any letter case: macOS and Windows treat .GIT and .git as one folder
        self.assertTrue(st.is_stage_record(("pkg", ".GIT", "x.md")))
        self.assertFalse(st.is_stage_record(("pkg", "git", "x.md")))
        self.assertFalse(st.is_stage_record((".kg",)))     # no graph store is kept in a stage any more

    def test_the_index_lists_headings_and_symbols_with_lines_and_says_why_a_file_has_none(self):
        stage = self.tmp / "idx"
        stage.mkdir()
        (stage / "a.py").write_text("class A:\n    def m(self):\n        def deep(): pass\n")
        (stage / "n.md").write_text("# Title\n\n## Part\n\n### Too deep\n")
        (stage / "plain.txt").write_text("nothing here\n")
        (stage / "b.bin").write_bytes(b"\x00\x01")
        entries = [{"path": "a.py", "ranges": "whole"}, {"path": "n.md", "ranges": [[1, 3]]},
                   {"path": "plain.txt", "ranges": "whole"}, {"path": "b.bin", "ranges": "whole"},
                   {"path": "gone.py", "ranges": "whole"}]
        index = st.build_index(stage, entries)
        self.assertIn("## a.py\n\n- class A (line 1)\n  - def m (line 2)\n", index)
        self.assertNotIn("deep", index)                              # past INDEX_DEPTH
        self.assertIn("## n.md (excerpt: lines 1-3)\n\n- Title (line 1)\n  - Part (line 3)\n", index)
        self.assertNotIn("Too deep", index)
        self.assertIn("- no headings or symbols; read it by line", index)
        self.assertIn("- no outline (not text); read it by line", index)
        self.assertIn("- no outline (No such file or directory); read it by line", index)
        self.assertNotIn(".kg", index)

    def test_the_inlined_text_is_built_once_until_a_file_changes(self):
        stage, _ = self.stage([str(self.src / "a.py"), str(self.src / "b.md")])
        first, _ = st.inline_files(stage)
        self.assertIs(st.inline_files(stage)[0], first)              # the same object: nothing was re-read
        p = stage / "b.md"
        p.write_text("# b changed\n")
        os.utime(p, ns=(p.stat().st_atime_ns, p.stat().st_mtime_ns + 1_000_000))
        changed, _ = st.inline_files(stage)
        self.assertIn("# b changed", changed)
        (stage / "c.md").write_text("# new\n")                        # a file added to the stage
        self.assertIn("## c.md", st.inline_files(stage)[0])

    def test_a_reviewed_file_named_like_the_excerpt_record_is_refused(self):
        (self.src / ".excerpts.json").write_text('{"a.py": [[1, 1]]}\n')
        with self.assertRaises(st.ReviewError) as cm:
            self.stage([str(self.src / "a.py"), str(self.src / ".excerpts.json")])
        self.assertIn("rename it", str(cm.exception))

    def test_a_range_past_the_end_is_refused(self):
        with self.assertRaises(st.ReviewError) as cm:
            self.stage([f"{self.src / 'a.py'}:19-25"])
        self.assertIn("has 20 lines", str(cm.exception))

    def test_a_second_stage_into_the_same_folder_keeps_the_first_ranges(self):
        out = self.tmp / "out"
        added = out / "added"
        for spec in (f"{self.src / 'a.py'}:5-6", f"{self.src / 'b.md'}:1-1"):
            files, ranges = st.split_file_specs([spec])
            paths, rels = st.validate_files(files, str(self.src))
            stage, _ = st.stage_files(paths, rels, out, sanitize=False, excerpts=st.excerpts_by_rel(files, rels, ranges),
                                      stage_dir=added, merge_excerpts=True)
            self.assertEqual(stage, added)
        self.assertEqual(json.loads((added / st.EXCERPTS_FILE).read_text()), {"a.py": [[5, 6]], "b.md": [[1, 1]]})
        self.assertFalse((out / "stage").exists())                   # the default folder is untouched
        files, ranges = st.split_file_specs([f"{self.src / 'a.py'}:9-9"])
        paths, rels = st.validate_files(files, str(self.src))
        st.record_excerpts(added, paths, rels, st.excerpts_by_rel(files, rels, ranges), merge=True)
        self.assertEqual(json.loads((added / st.EXCERPTS_FILE).read_text()), {"a.py": [[9, 9]], "b.md": [[1, 1]]})
        st.record_excerpts(added, paths, rels, {"a.py": [[1, 1]]}, merge=False)
        self.assertEqual(json.loads((added / st.EXCERPTS_FILE).read_text()), {"a.py": [[1, 1]]})

    def test_a_relative_file_found_only_under_root_names_the_fix(self):
        # --root keeps staged paths relative; it does not resolve a relative --file. A random
        # name stands in for a.py so no file in the folder the test runs from can match it.
        name = f"rel-{os.getpid()}-{time.time_ns()}.py"
        (self.src / name).write_text("x\n")
        self.assertFalse(Path(name).exists())
        with self.assertRaises(st.ReviewError) as cm:
            st.validate_files([name], str(self.src))
        self.assertIn("resolves from the current folder, not --root; pass", str(cm.exception))
        self.assertIn(str(self.src / name), str(cm.exception))
        with self.assertRaises(st.ReviewError) as cm:
            st.validate_files(["missing.py"], str(self.src))
        self.assertEqual(str(cm.exception), "missing.py is not a file")

    def test_a_staged_copy_with_another_line_count_is_refused(self):
        paths, rels = st.validate_files([str(self.src / "a.py")], str(self.src))
        stage = self.tmp / "stage"
        stage.mkdir()
        (stage / "a.py").write_text("one line now\n")                # as if sanitizing merged lines
        with self.assertRaises(st.ReviewError) as cm:
            st.record_excerpts(stage, paths, rels, {"a.py": [[1, 2]]})
        self.assertIn("changed its line count (20 to 1)", str(cm.exception))


class TestLibraryFolders(unittest.TestCase):
    """A library holds what its brief names; the deny list never denies the home folder itself."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="library-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_the_inline_stage_holds_the_chosen_files_and_their_ranges_only(self):
        stage = self.tmp / "copies/stage"
        (stage / "pkg").mkdir(parents=True)
        for rel in ("pkg/a.py", "pkg/b.py", "intent.md"):
            (stage / rel).write_text("x = 1\ny = 2\n")
        (stage / st.EXCERPTS_FILE).write_text(json.dumps({"pkg/a.py": [[2, 2]], "pkg/b.py": [[1, 1]]}))
        dest = st.make_inline_stage(stage, self.tmp / "copies/inline", ["pkg/a.py"], "intent.md")
        self.assertEqual(st.inline_listing(dest), ["pkg/a.py"])
        self.assertEqual(json.loads((dest / st.EXCERPTS_FILE).read_text()), {"pkg/a.py": [[2, 2]]})
        self.assertEqual(st.inline_listing(st.make_inline_stage(stage, dest, None, "intent.md")),
                         ["pkg/a.py", "pkg/b.py"])                # built afresh: every file but the intent record
        with self.assertRaises(st.ReviewError) as cm:
            st.make_inline_stage(stage, dest, ["pkg/nope.py"], "intent.md")
        self.assertIn("names files that are not staged: pkg/nope.py", str(cm.exception))

    def test_library_copy_blanks_lines_outside_an_excerpt_and_keeps_its_name(self):
        stage, root = self.tmp / "stage", self.tmp / "lib"
        (stage / "pkg").mkdir(parents=True)
        (stage / "pkg" / "a.py").write_text("one\ntwo\nthree\nfour\n")
        (stage / ".excerpts.json").write_text(json.dumps({"pkg/a.py": [[2, 3]]}))
        root.mkdir()
        st.library_copy(stage, root)
        self.assertEqual((root / "pkg" / "a.py").read_text(), "\ntwo\nthree\n\n")
        self.assertFalse((root / ".excerpts.json").exists())
        (stage / "pkg" / ".tmp").mkdir()
        (stage / "pkg" / ".tmp" / "x.md").write_text("x\n")
        with self.assertRaisesRegex(st.ReviewError, r"a name library mode keeps for itself .*: pkg/\.tmp/x\.md"):
            st.library_copy(stage, self.tmp / "lib2")

    def test_a_library_built_again_keeps_the_earlier_one(self):
        root = self.tmp / "lib" / "claude"
        with contextlib.redirect_stderr(io.StringIO()) as err:
            st.make_library(None, root, "# first\n")
            st.make_library(None, root, "# second\n")
        kept = [p for p in root.parent.iterdir() if p.name.startswith("claude.superseded-")]
        self.assertEqual(len(kept), 1)
        self.assertIn(f"kept as {kept[0].name}", err.getvalue())
        self.assertEqual((kept[0] / "_conference" / "brief.md").read_text(), "# first\n")
        self.assertEqual((root / "_conference" / "brief.md").read_text(), "# second\n")

    def test_a_brief_naming_a_companion_the_library_lacks_is_refused_before_any_call(self):
        brief = ("Read _conference/manifest.md and _conference/index.md, then write "
                 "_conference/work/reply.md and _conference/work/notes.md.")
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(st.ReviewError) as cm:
                st.make_library(None, self.tmp / "seat", brief, {"manifest.md": "| file |\n"})
            self.assertEqual(str(cm.exception).split(", which")[0],
                             "the brief for seat names _conference/index.md")   # work/ paths are the seat's to write
            st.make_library(None, self.tmp / "seat2", brief, {"manifest.md": "x\n", "index.md": "y\n"})
        self.assertEqual(sorted(p.name for p in (self.tmp / "seat2").iterdir()), ["_conference"])   # no graph, no records
        self.assertEqual(st.unresolved_paths(self.tmp / "seat2", brief + " See _conference/brief.md."), [])

    def test_a_staged_file_under_a_reserved_name_is_refused(self):
        stage = self.tmp / "stage"
        (stage / "_Conference").mkdir(parents=True)
        (stage / "_Conference" / "x.md").write_text("x\n")
        with self.assertRaises(st.ReviewError) as cm:
            st.library_copy(stage, self.tmp / "lib")
        self.assertIn("_Conference/x.md", str(cm.exception))

    def test_deny_list_drops_the_home_folder_and_duplicates(self):
        home = Path.home().resolve()
        got = st.deny_list([home, home.parent, None, self.tmp, self.tmp / "." , Path("/")])
        self.assertEqual(got, [str(self.tmp.resolve())])


class TestLifecycle(unittest.TestCase):
    """remove() is the one removal path: it refuses what it must not touch and never fails quietly."""

    def setUp(self):
        self.state = Path(tempfile.mkdtemp(prefix="state-")).resolve()
        self.addCleanup(shutil.rmtree, self.state, True)

    def test_remove_refuses_a_link_the_state_folder_itself_and_anything_outside(self):
        outside = Path(tempfile.mkdtemp(prefix="outside-")).resolve()
        self.addCleanup(shutil.rmtree, outside, True)
        (outside / "victim").mkdir()
        (self.state / "link").symlink_to(outside)
        (self.state / "run").mkdir()
        (self.state / "run" / "copies").symlink_to(outside)           # a link planted partway down
        for target, within, want in (
                (self.state / "link", self.state, f"{self.state / 'link'} is a link"),
                (self.state / "link" / "victim", self.state, f"{self.state / 'link'} is a link"),
                (self.state / "run" / "copies" / "victim", self.state, f"{self.state / 'run' / 'copies'} is a link"),
                (self.state / "run" / "copies" / "victim", self.state / "run", "is a link"),
                (self.state, self.state, "is not inside"), (outside, self.state, "is not inside"),
                (self.state / "a" / ".." / ".." / outside.name, self.state, "is not inside")):
            with self.subTest(target=str(target)), self.assertRaises(st.ReviewError) as cm:
                st.remove(target, within)
            self.assertIn(want, str(cm.exception))
        self.assertTrue((outside / "victim").is_dir())

    def test_a_removal_that_leaves_files_behind_raises_with_the_fix(self):
        run = self.state / "run"
        (run / "locked").mkdir(parents=True)
        (run / "locked" / "f").write_text("x")
        os.chmod(run / "locked", 0o500)                               # its file cannot be unlinked
        # restored for the folder's own cleanup if an assertion fails before the test removes it
        self.addCleanup(lambda: (run / "locked").is_dir() and os.chmod(run / "locked", 0o700))
        with self.assertRaises(st.ReviewError) as cm:
            st.remove(run, self.state)
        self.assertIn(f"finish by hand: rm -rf {run}", str(cm.exception))   # quoted only when the path needs it
        os.chmod(run / "locked", 0o700)
        st.remove(run, self.state)
        self.assertFalse(run.exists())
        st.remove(run, self.state)                                    # already gone: nothing to do

    def test_scratch_stage_is_removed_on_success_and_on_error(self):
        with st.scratch_stage(self.state, "ready") as stage:
            self.assertEqual(list(stage.iterdir()), [])
            (stage.parent / "brief.md").write_text("x")
        self.assertEqual(list(self.state.iterdir()), [])
        with self.assertRaises(KeyError):
            with st.scratch_stage(self.state, "repair"):
                raise KeyError("the call failed")
        self.assertEqual(list(self.state.iterdir()), [])

    def test_prune_removes_only_old_finished_runs_outside_keep(self):
        old = time.time() - 10 * 86400
        for name, finished, aged in (("old", True, True), ("kept", True, True), ("new", True, False),
                                     ("bundles", False, True), ("20260101-000000-abcdef", False, True)):
            d = self.state / name
            d.mkdir()
            if finished:
                (d / "run.json").write_text("{}")
            if aged:
                os.utime(d, (old, old))
        removed, failed = st.prune(self.state, 7, keep=("kept",))
        self.assertEqual([p.name for p in removed], ["old"])
        # an old run with no record is named with its fix, never removed or passed over silently;
        # a folder of another shape (a records folder) is not a run
        unfinished = self.state / "20260101-000000-abcdef"
        self.assertEqual(failed, [f"{unfinished} has no run.json: a run that stopped before its record, so it was "
                                  f"left. Check that nothing uses it, then remove it by hand: rm -rf {unfinished}"])
        self.assertEqual(sorted(p.name for p in self.state.iterdir()),
                         ["20260101-000000-abcdef", "bundles", "kept", "new"])


if __name__ == "__main__":
    unittest.main()
