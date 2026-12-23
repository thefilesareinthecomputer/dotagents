"""Compatibility with the skills that read or write a project vault.

sprint-board owns user-stories.md. Each test is the whole coupling to that skill: a divergence fails here rather than months later.
The reference-vault check runs only when KB_REFERENCE_VAULTS (or the legacy PKV_REFERENCE_VAULTS)
lists the machine's working vaults, because naming them here would name a project.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
SKILLS = SKILL.parent
SCAFFOLD = SKILL / "scripts" / "vault_scaffold.py"
LINT = SKILL / "scripts" / "vault_lint.py"
BOARD_SCAFFOLD = SKILLS / "sprint-board" / "scripts" / "board_scaffold.py"
BOARD_LINT = SKILLS / "sprint-board" / "scripts" / "board_lint.py"
_REF_RAW = os.environ.get("KB_REFERENCE_VAULTS") or os.environ.get("PKV_REFERENCE_VAULTS", "")
REFERENCE_VAULTS = [Path(p).expanduser() for p in _REF_RAW.split(os.pathsep) if p]
STRUCTURAL = {"flat", "filename", "family", "unreadable"}  # what the template's grammar decides, not what a note says


def seed(tmp_path: Path) -> Path:
    subprocess.run([sys.executable, str(SCAFFOLD), "--target", str(tmp_path), "--name", "T"], check=True, capture_output=True)
    return tmp_path / "PROJECTS" / "T"


def run(*args: str | Path, cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True, cwd=cwd)


class CompatTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    @unittest.skipUnless(BOARD_LINT.exists(), "sprint-board not installed beside this skill")
    def test_sprint_board_scaffold_appended_to_the_seed_lints_clean(self) -> None:
        v = seed(self.tmp)
        spine = self.tmp / "spine.json"
        spine.write_text(json.dumps({"epics": [{"title": "Ship the widget", "features": [
            {"title": "Assemble the widget", "stories": [{"title": "Cut the parts"}]}]}]}))
        board = run(BOARD_SCAFFOLD, spine)
        self.assertEqual(board.returncode, 0, board.stderr)
        p = v / "user-stories.md"
        p.write_text(p.read_text() + "\n---\n\n" + board.stdout)
        # A fresh scaffold carries template bodies the author still has to write, which
        # board_lint reports as residue by design. The vault's responsibility is the
        # structure, so no structural finding may appear.
        result = run(BOARD_LINT, p, "--json")
        codes = {f["code"] for f in json.loads(result.stdout)["findings"]}
        structural = {"no-items", "heading-level", "bad-id-form", "missing-block", "bad-parent", "unknown-parent"}
        self.assertFalse(codes & structural, codes)
        # the appended board must not trip the vault linter either
        self.assertEqual(run(LINT, v).returncode, 0)

    def test_dated_entries_with_supersession_links_lint_clean(self) -> None:
        v = seed(self.tmp)
        (v / "notes-meeting-notes.md").write_text(
            "---\ntype: meeting_note\ntitle: notes-meeting-notes\ncoverage_start: 2026-01-01\n---\n\n# MEETING-NOTES\n"
            "[2026-FEBRUARY](#2026-FEBRUARY)\n[2026-JANUARY](#2026-JANUARY)\n\n---\n# 2026-FEBRUARY\n\n"
            "## 2026-02-01-STANDUP\n\nThe deploy target moved to the blue cluster after the outage review.\n\n"
            "### DECISIONS\n\n- 2026-02-01 - deploy target is the blue cluster - supersedes 2026-01-01 kickoff, capacity\n\n"
            "---\n# 2026-JANUARY\n\n"
            "## 2026-01-01-KICKOFF\n\nThe deploy target is the green cluster for the first release.\n\n"
            "**SUPERSEDED**: 2026-02-01 [[notes-meeting-notes#2026-02-01-STANDUP]]\n\n"
            "### DECISIONS\n\n- 2026-01-01 - deploy target is the green cluster - first release\n")
        (v / "notes-learnings.md").write_text(
            "---\ntype: reference\ntitle: notes-learnings\ncoverage_start: 2026-02-01\n---\n\n# LEARNINGS\n\n"
            "# 2026-FEBRUARY\n\n## 2026-02-01 - the deploy target moved to blue\n\n"
            "### The deploy target is the blue cluster\n\nSettled at [[notes-meeting-notes#2026-02-01-STANDUP]] after the outage review.\n")
        log = v / "log.md"  # the first session resolves the seed's log heading
        log.write_text(log.read_text().replace("## YYYY-MM-DD", "## 2026-01-01", 1))
        lint = run(LINT, v)
        self.assertEqual(lint.returncode, 0, lint.stdout)

    @unittest.skipUnless(REFERENCE_VAULTS, "KB_REFERENCE_VAULTS / PKV_REFERENCE_VAULTS not set")
    def test_reference_vaults_match_the_template_structurally(self) -> None:
        # The machine's working vaults, listed outside the repo, are the compatibility bar: a
        # template change that makes one of them structurally non-conforming fails here.
        # Content findings (a dangling link, a pasted heading) are the vault's own worklist.
        for vault in REFERENCE_VAULTS:
            with self.subTest(vault=vault.name):
                self.assertTrue(vault.is_dir(), f"reference vault missing: {vault}")
                result = run(LINT, vault, "--json")
                structural = [f for f in json.loads(result.stdout) if f["check"] in STRUCTURAL]
                self.assertFalse(structural, json.dumps(structural, indent=2))


if __name__ == "__main__":
    unittest.main()
