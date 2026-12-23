#!/usr/bin/env python3
"""Index and routing tests for the tool-design skill - stdlib only.

    python3 -m unittest discover -s skills/tool-design/tests -k Index
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SKILL_MD = SKILL_DIR / "SKILL.md"
REFS_DIR = SKILL_DIR / "references"

KINDS = ("skill", "hook", "cli")


class TestIndex(unittest.TestCase):
    def test_skill_md_exists_declares_name_and_stays_compact(self) -> None:
        self.assertTrue(SKILL_MD.is_file(), "skills/tool-design/SKILL.md is missing")
        text = SKILL_MD.read_text(encoding="utf-8")
        self.assertRegex(text, r"(?m)^name:\s*tool-design\s*$")
        self.assertLessEqual(len(text.splitlines()), 90, "SKILL.md must stay <= 90 lines")

    def test_skill_md_links_shared_standards(self) -> None:
        text = SKILL_MD.read_text(encoding="utf-8")
        for std in ("tooling.md", "readme-rules.md", "access-control.md"):
            with self.subTest(standard=std):
                self.assertIn(f"../../lib/standards/{std}", text)

    def test_every_kind_has_a_guide_and_is_linked_from_skill_md(self) -> None:
        text = SKILL_MD.read_text(encoding="utf-8")
        for kind in KINDS:
            rel = f"references/{kind}/guide.md"
            path = SKILL_DIR / rel
            with self.subTest(kind=kind):
                self.assertTrue(path.is_file(), f"missing guide: {rel}")
                self.assertIn(rel, text, f"{rel} not linked from SKILL.md")

    def test_every_relative_markdown_link_in_skill_md_resolves(self) -> None:
        text = SKILL_MD.read_text(encoding="utf-8")
        for target in re.findall(r"\[[^\]]+\]\(([^)#]+)(?:#[^)]+)?\)", text):
            if target.startswith(("http://", "https://")):
                continue
            resolved = (SKILL_DIR / target).resolve()
            with self.subTest(target=target):
                self.assertTrue(resolved.exists(), f"broken link in SKILL.md: {target}")

    def test_skill_guide_covers_worker_assignment_without_loading_hook_or_cli_refs(self) -> None:
        guide = (REFS_DIR / "skill" / "guide.md").read_text(encoding="utf-8")
        self.assertRegex(guide, r"(?i)worker|handed assignment|assigned files")
        self.assertNotIn("references/hook/", guide)
        self.assertNotIn("references/cli/", guide)


if __name__ == "__main__":
    unittest.main()
