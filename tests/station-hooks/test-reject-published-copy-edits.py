#!/usr/bin/env python3
"""Tests for reject_published_copy_edits.py, the guard on published verbatim copies.
Target: the repo's hooks/claude-code/reject_published_copy_edits.py, staged as a station holds it (tests/hook_stage.py), by default; HOOK_UNDER_TEST points
the run at a station copy.
Run: python3 tests/station-hooks/test-reject-published-copy-edits.py

Contract: an edit under a directory carrying a publisher marker, inside a `<name>-mirror`
tree, or under a path fragment from the station list is refused with exit 2; the marked
folder's own files at its root are allowed; other paths and other tools pass. The station
list is read beside the hook; no environment variable moves it, and a leading
`--paths-file` exists for the tests only. Every path here is synthetic.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hook_stage import hook as stage_hook  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
TARGET = Path(os.environ.get("HOOK_UNDER_TEST") or stage_hook("reject_published_copy_edits.py"))
STATE = tempfile.TemporaryDirectory()          # the failure log goes here, never to the real state folder
ENV = dict(os.environ, XDG_STATE_HOME=STATE.name)
FRAGMENT = "/zz-published-copy/"


class PublishedCopyGuard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.paths = self.root / "paths.txt"
        self.paths.write_text("# station fragments\n" + FRAGMENT + "\n")

    def tearDown(self):
        self.tmp.cleanup()

    def run_hook(self, path, *, tool="Write", lead=(), env=None):
        payload = {"tool_name": tool, "tool_input": {"file_path": str(path), "content": "x"}}
        p = subprocess.run([sys.executable, str(TARGET), *lead], input=json.dumps(payload),
                           capture_output=True, text=True, timeout=30, env=dict(ENV, **(env or {})))
        return p.returncode, p.stderr

    def test_a_marked_directory_is_refused_and_its_root_files_are_allowed(self):
        pub = self.root / "pub"
        (pub / "skills").mkdir(parents=True)
        (pub / ".published-copy").write_text("")
        self.assertEqual(self.run_hook(pub / "skills" / "a.md")[0], 2)
        self.assertEqual(self.run_hook(pub / "AGENTS.md")[0], 0)

    def test_a_mirror_tree_is_refused(self):
        self.assertEqual(self.run_hook(self.root / "thing-mirror" / "README.md")[0], 2)

    def test_the_station_list_refuses_its_fragments_through_the_test_flag(self):
        target = self.root / "zz-published-copy" / "a.md"
        self.assertEqual(self.run_hook(target, lead=["--paths-file", str(self.paths)])[0], 2)

    def test_no_environment_variable_moves_the_station_list(self):
        target = self.root / "zz-published-copy" / "a.md"
        env = {"PUBLISHED_COPY_PATHS_FILE": str(self.paths)}
        self.assertEqual(self.run_hook(target, env=env)[0], 0)

    def test_other_paths_and_tools_pass(self):
        self.assertEqual(self.run_hook(self.root / "notes" / "a.md")[0], 0)
        self.assertEqual(self.run_hook(self.root / "thing-mirror" / "a.md", tool="Read")[0], 0)

    def test_a_missing_station_list_means_no_station_fragments(self):
        target = self.root / "zz-published-copy" / "a.md"
        self.assertEqual(self.run_hook(target, lead=["--paths-file", str(self.root / "absent.txt")])[0], 0)


class ErrorPaths(unittest.TestCase):
    """A guard that cannot do its check blocks the call and names itself."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()

    def run_raw(self, raw, *, target=TARGET, lead=()):
        return subprocess.run([sys.executable, str(target), *lead], input=raw, capture_output=True, text=True,
                              timeout=30, env=ENV)

    def assertBlocked(self, p, detail):
        self.assertEqual(p.returncode, 2, p.stderr)
        self.assertIn("blocked: reject_published_copy_edits.py could not check this call", p.stderr)
        self.assertIn(detail, p.stderr)

    def test_garbage_input_blocks(self):
        self.assertBlocked(self.run_raw("not json"), "JSONDecodeError")

    def test_a_payload_that_is_not_an_object_blocks(self):
        self.assertBlocked(self.run_raw("[]"), "stdin is not a JSON object")

    def test_an_unreadable_station_list_blocks(self):
        payload = json.dumps({"tool_name": "Write", "tool_input": {"file_path": str(self.root / "a.md"), "content": "x"}})
        self.assertBlocked(self.run_raw(payload, lead=["--paths-file", str(self.root)]), "IsADirectoryError")

    def test_an_unreadable_ancestor_blocks(self):
        locked = self.root / "locked"
        locked.mkdir()
        locked.chmod(0)
        self.addCleanup(locked.chmod, 0o700)
        if os.access(locked, os.X_OK):
            self.skipTest("this account searches a mode 000 folder")
        payload = json.dumps({"tool_name": "Write", "tool_input": {"file_path": str(locked / "a.md"), "content": "x"}})
        self.assertBlocked(self.run_raw(payload), "PermissionError")

    def test_a_missing_failure_helper_still_blocks(self):
        alone = self.root / TARGET.name
        shutil.copy(TARGET, alone)
        p = self.run_raw("not json", target=alone)
        self.assertEqual(p.returncode, 2)
        self.assertIn("blocked: reject_published_copy_edits.py could not load _fail.py", p.stderr)


if __name__ == "__main__":
    unittest.main()
