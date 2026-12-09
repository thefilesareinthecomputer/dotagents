"""lib/standards file names never collide with a name a host or agent tool reads specially.

GitHub shows a folder's README.* (any letter case) as that folder's introduction, and an
agent reads AGENTS.md, CLAUDE.md or SKILL.md as instructions, so a standard given one of
those names is read as something it is not. See lib/AGENTS.md.

Run: python3 -m unittest discover -s lib/tests
"""
import unittest
from pathlib import Path

STANDARDS = Path(__file__).resolve().parent.parent / "standards"

# Stems GitHub or an agent harness treats specially, compared without case or extension.
RESERVED = {"readme", "license", "licence", "copying", "contributing", "security", "support",
            "code_of_conduct", "codeowners", "funding", "citation", "agents", "claude", "gemini", "skill"}


def reserved(name: str) -> bool:
    return name.split(".", 1)[0].lower() in RESERVED


class StandardNames(unittest.TestCase):
    def test_no_standard_uses_a_reserved_name(self):
        # Every file and folder at any depth, dotfiles (.DS_Store and the like) aside: a folder
        # named README or a nested readme.md is read the same way.
        entries = sorted(p.relative_to(STANDARDS).as_posix() for p in STANDARDS.rglob("*")
                         if not any(part.startswith(".") for part in p.relative_to(STANDARDS).parts))
        self.assertTrue(entries, "lib/standards holds no files; the check would prove nothing")
        self.assertEqual([e for e in entries if any(reserved(part) for part in e.split("/"))], [])

    def test_the_check_catches_reserved_names(self):
        for bad in ("readme.md", "README.md", "Readme.rst", "readme", "AGENTS.md", "license.txt"):
            self.assertTrue(reserved(bad), bad)
        for good in ("readme-rules.md", "tooling.md", "agents-standard.md"):
            self.assertFalse(reserved(good), good)


if __name__ == "__main__":
    unittest.main()
