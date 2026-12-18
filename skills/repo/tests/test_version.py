"""The release version script a repo copies from template/release/: run end to end on files in a temp folder.

Run: python3 -m unittest discover -s skills/repo/tests -k Version   (well under a second)
"""
from __future__ import annotations

import datetime as dt
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "template" / "release" / "version.py"
CHANGELOG = "# Changelog\n\nWhat each release changes, newest first.\n\n## Unreleased\n\n- a change\n\n## 1.2.3 (2026-01-01)\n\n- older\n"


class VersionScript(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def run_it(self, *args: str) -> tuple[int, str, str]:
        r = subprocess.run([sys.executable, str(SCRIPT), *args], cwd=self.dir, capture_output=True, text=True,
                           timeout=30)
        return r.returncode, r.stdout, r.stderr

    def files(self, version: str, changelog: str = CHANGELOG) -> None:
        (self.dir / "VERSION").write_text(version + "\n")
        (self.dir / "CHANGELOG.md").write_text(changelog)

    def test_a_release_with_no_kind_is_a_patch(self):
        self.files("1.2.4.dev0")
        code, out, err = self.run_it("release")
        self.assertEqual(code, 0, err)
        self.assertEqual((self.dir / "VERSION").read_text(), "1.2.4\n")

    def test_a_release_sets_the_number_the_user_chose_and_names_the_changelog_section(self):
        today = dt.date.today().isoformat()
        for kind, want in (("patch", "1.2.4"), ("minor", "1.3.0"), ("major", "2.0.0")):
            with self.subTest(kind):
                self.files("1.2.4.dev0")
                code, out, err = self.run_it("release", kind)
                self.assertEqual(code, 0, err)
                self.assertEqual((self.dir / "VERSION").read_text(), want + "\n")
                log = (self.dir / "CHANGELOG.md").read_text()
                self.assertIn(f"## {want} ({today})\n\n- a change", log)
                self.assertNotIn("## Unreleased", log)
                self.assertIn(want, out)

    def test_next_opens_the_next_patch_as_a_dev_version_with_an_unreleased_section(self):
        self.files("1.2.4", CHANGELOG.replace("## Unreleased\n\n- a change\n\n", ""))
        code, _, err = self.run_it("next")
        self.assertEqual(code, 0, err)
        self.assertEqual((self.dir / "VERSION").read_text(), "1.2.5.dev0\n")
        self.assertIn("newest first.\n\n## Unreleased\n\n## 1.2.3", (self.dir / "CHANGELOG.md").read_text())

    def test_checks_refuse_with_the_fix(self):
        self.files("1.2.4")
        code, _, err = self.run_it("check-dev", "VERSION")
        self.assertEqual(code, 1)
        self.assertIn("develop carries 1.2.4, a final version; run `version.py next`", err)
        self.files("1.2.4.dev0")
        code, _, err = self.run_it("release", "patch", "--changelog", "missing.md")
        self.assertEqual(code, 2)
        self.assertIn("missing.md", err)
        base = self.dir / "base"
        base.write_text("1.2.3\n")
        for head, why in (("1.2.4.dev0", "not a final version"), ("1.2.3", "not higher than 1.2.3"),
                          ("1.2.4", "no `## 1.2.4` section")):
            with self.subTest(head):
                self.files(head)
                code, _, err = self.run_it("check", "base", "VERSION")
                self.assertEqual(code, 1)
                self.assertIn(why, err)
        self.files("1.2.4", CHANGELOG.replace("## Unreleased", "## 1.2.4 (2026-02-02)"))
        self.assertEqual(self.run_it("check", "base", "VERSION")[0], 0)
        (self.dir / "VERSION").write_text("one\n")
        code, _, err = self.run_it("show", "VERSION")
        self.assertEqual(code, 2)
        self.assertIn("is not a version", err)


if __name__ == "__main__":
    unittest.main()
