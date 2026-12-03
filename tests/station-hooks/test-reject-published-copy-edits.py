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
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hook_stage import hook as stage_hook  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
TARGET = Path(os.environ.get("HOOK_UNDER_TEST") or stage_hook("reject_published_copy_edits.py"))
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
                           capture_output=True, text=True, timeout=30, env=env)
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
        env = dict(os.environ, PUBLISHED_COPY_PATHS_FILE=str(self.paths))
        self.assertEqual(self.run_hook(target, env=env)[0], 0)

    def test_other_paths_and_tools_pass(self):
        self.assertEqual(self.run_hook(self.root / "notes" / "a.md")[0], 0)
        self.assertEqual(self.run_hook(self.root / "thing-mirror" / "a.md", tool="Read")[0], 0)


if __name__ == "__main__":
    unittest.main()
