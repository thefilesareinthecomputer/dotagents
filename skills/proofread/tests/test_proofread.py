#!/usr/bin/env python3
"""Tests for the proofread skill structure, modes and angle mapping - stdlib only.

    python3 -m unittest discover -s skills/proofread/tests
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SKILL_MD = SKILL_DIR / "SKILL.md"
REFS_DIR = SKILL_DIR / "references"

MODES = ("spec", "doc", "skill", "cli", "code", "tone")
ANGLES = ("facts", "structure", "tone")
EXPECTED_MODE_ANGLES = {
    "spec": ("facts", "structure", "tone"),
    "doc": ("facts", "structure", "tone"),
    "skill": ("facts", "structure", "tone"),
    "cli": ("facts", "structure"),
    "code": ("facts", "structure"),
    "tone": ("tone",),
}
MODE_SECTIONS = ("Spec mode", "Doc mode", "Skill mode", "CLI mode", "Code mode")


def parse_mode_table(text: str) -> dict[str, tuple[str, ...]]:
    """Extract the mode -> angles mapping from the Modes and angles table in SKILL.md."""
    mapping: dict[str, tuple[str, ...]] = {}
    for line in text.splitlines():
        m = re.match(r"^\|\s*`([a-z]+)`\s*\|[^|]+\|\s*(.+?)\s*\|$", line)
        if not m:
            continue
        mode = m.group(1)
        if mode in MODES:
            angles = tuple(re.findall(r"`([a-z]+)`", m.group(2)))
            mapping[mode] = angles
    return mapping


class TestModes(unittest.TestCase):
    def test_skill_md_exists_and_declares_name(self) -> None:
        self.assertTrue(SKILL_MD.is_file(), "skills/proofread/SKILL.md is missing")
        text = SKILL_MD.read_text(encoding="utf-8")
        self.assertRegex(text, r"(?m)^name:\s*proofread\s*$")

    def test_skill_md_lists_all_six_modes(self) -> None:
        text = SKILL_MD.read_text(encoding="utf-8")
        hint = re.search(r"(?m)^argument-hint:\s*(.+)$", text)
        self.assertIsNotNone(hint, "argument-hint missing from frontmatter")
        for mode in MODES:
            with self.subTest(mode=mode):
                self.assertIn(mode, hint.group(1), f"mode {mode!r} missing from argument-hint")
                self.assertRegex(
                    text,
                    rf"(?m)^\|\s*`{mode}`\s*\|",
                    f"mode {mode!r} missing from mode table",
                )


class TestAngles(unittest.TestCase):
    def test_exactly_three_angle_brief_files_exist(self) -> None:
        found = sorted(p.name for p in REFS_DIR.glob("angle-*.md"))
        expected = sorted(f"angle-{angle}.md" for angle in ANGLES)
        self.assertEqual(found, expected)

    def test_every_angle_brief_is_linked_and_nonempty(self) -> None:
        skill_text = SKILL_MD.read_text(encoding="utf-8")
        for angle in ANGLES:
            rel = f"references/angle-{angle}.md"
            path = SKILL_DIR / rel
            with self.subTest(angle=angle):
                self.assertTrue(path.is_file(), f"missing brief: {rel}")
                body = path.read_text(encoding="utf-8")
                flat = " ".join(line.lstrip("> ").strip() for line in body.splitlines())
                self.assertGreater(len(body.strip()), 100, f"brief too short: {rel}")
                self.assertIn(rel, skill_text, f"{rel} not linked from SKILL.md")
                self.assertIn("Read only these files", flat)
                self.assertIn("file and line", flat)

    def test_mode_to_angle_mapping_matches_spec(self) -> None:
        mapping = parse_mode_table(SKILL_MD.read_text(encoding="utf-8"))
        self.assertEqual(mapping, EXPECTED_MODE_ANGLES)
        for mode, angles in mapping.items():
            for angle in angles:
                with self.subTest(mode=mode, angle=angle):
                    self.assertIn(angle, ANGLES)
                    self.assertTrue((REFS_DIR / f"angle-{angle}.md").is_file())

    def test_facts_and_structure_briefs_cover_all_five_modes(self) -> None:
        for angle in ("facts", "structure"):
            body = (REFS_DIR / f"angle-{angle}.md").read_text(encoding="utf-8")
            for heading in MODE_SECTIONS:
                with self.subTest(angle=angle, heading=heading):
                    self.assertRegex(body, rf"(?m)^##\s+{re.escape(heading)}\s*$")

    def test_tone_brief_is_report_only_and_uses_catalog(self) -> None:
        body = (REFS_DIR / "angle-tone.md").read_text(encoding="utf-8")
        self.assertIn("tells.md", body)
        self.assertIn("slop-check.txt", body)
        self.assertRegex(body, r"(?i)do not edit|never edit|report findings")

    def test_long_angle_briefs_have_contents_section(self) -> None:
        for angle in ANGLES:
            path = REFS_DIR / f"angle-{angle}.md"
            lines = path.read_text(encoding="utf-8").splitlines()
            if len(lines) > 100:
                with self.subTest(angle=angle):
                    self.assertRegex("\n".join(lines[:30]), r"(?m)^##\s+Contents\s*$")


if __name__ == "__main__":
    unittest.main()
