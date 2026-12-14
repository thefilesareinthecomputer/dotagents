#!/usr/bin/env python3
"""Every wired hook and every check the station check runs states its purpose and its radius at the
top of its file (lib/standards/tooling.md, T11): a `Purpose:` line and a `Radius:` line within its
first 25 lines, so a reader knows what it is for and what it can stop before reading the code.
Run: python3 tests/station-hooks/test-purpose-radius.py"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

HOOKS = Path(__file__).resolve().parents[2] / "hooks"
sys.path.insert(0, str(HOOKS))
import station_check  # noqa: E402


def hooks() -> list[str]:
    entries = json.loads((HOOKS / "manifest.json").read_text())["entries"]
    return [e["script"] for e in entries] + list(station_check.CHECKS)


class PurposeAndRadius(unittest.TestCase):
    def test_every_hook_names_its_purpose_and_radius(self):
        missing = []
        for name in hooks():
            head = "\n".join((HOOKS / name).read_text(encoding="utf-8").splitlines()[:25])
            for word in ("Purpose:", "Radius:"):
                if word not in head:
                    missing.append(f"{name}: no {word}")
        self.assertEqual(missing, [])

    def test_the_rule_lives_once_and_the_design_skills_point_to_it(self):
        standards = (HOOKS.parent / "lib" / "standards" / "tooling.md").read_text()
        self.assertIn("## T11. Purpose and radius", standards)
        for skill in ("hook-design", "cli-design", "skill-design"):
            text = (HOOKS.parent / "skills" / skill / "SKILL.md").read_text()
            self.assertIn("T11", text, skill)


if __name__ == "__main__":
    unittest.main()
