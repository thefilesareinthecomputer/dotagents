#!/usr/bin/env python3
"""The order SKILL.md gives the closeout: notes first, then one fan-out of the reviewer, the claims
auditor and the cold reader, then one join. Run: python3 -m unittest discover -s tests

Reads SKILL.md as text. It holds the shape the user asked for, so an edit that starts one of the
three agents on its own step, in its own message, or before the notes exist, fails here.
"""

import re
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "SKILL.md"
AGENTS = ("my-security-reviewer", "claims-auditor", "reader")
STARTS = r"(?:spawn|start|run|launch)\w*"       # the verbs a step would use to start an agent


def sections(text: str) -> dict:
    """Heading line -> body, for every `## ` section in file order. Fenced code is taken out first,
    so a `## ` line inside an example is no heading."""
    text = re.sub(r"^(```|~~~).*?^\1[^\n]*$", "", text, flags=re.M | re.S)
    parts = re.split(r"^(## .+)$", text, flags=re.M)
    return {parts[i].strip(): parts[i + 1] for i in range(1, len(parts) - 1, 2)}


class TestSections(unittest.TestCase):
    def test_a_heading_inside_a_fence_starts_no_section(self):
        got = sections("## 1. A\nx\n```bash\n## not a heading\n```\ny\n## 2. B\nz\n")
        self.assertEqual(list(got), ["## 1. A", "## 2. B"])
        self.assertIn("y", got["## 1. A"])


class TestCloseoutOrder(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sections = sections(SKILL.read_text(encoding="utf-8"))
        cls.headings = list(cls.sections)

    def heading(self, prefix: str) -> str:
        found = [h for h in self.headings if h.startswith(prefix)]
        self.assertEqual(len(found), 1, f"expected one heading starting {prefix!r}, found {found}")
        return found[0]

    def test_the_fan_out_follows_the_notes_and_precedes_the_join(self):
        order = [self.headings.index(self.heading(p)) for p in ("## 4. ", "## 4b. ", "## 5. ")]
        self.assertEqual(order, sorted(order))
        self.assertIn("fan-out", self.heading("## 4b. ").lower())

    def test_the_three_agents_are_bullets_of_the_one_message(self):
        body = self.sections[self.heading("## 4b. ")]
        self.assertIn("**The message.**", body)
        message = body.split("**The message.**", 1)[1]
        self.assertRegex(message.split("\n", 1)[0], r"(?i)\bin one message\b")
        bullets = re.match(r"[^\n]*\n\n((?:- [^\n]*\n)+)", message)
        self.assertIsNotNone(bullets, "no bullet list directly under 'The message.'")
        for agent in AGENTS:
            with self.subTest(agent=agent):
                self.assertRegex(bullets.group(1), rf"(?m)^- `{re.escape(agent)}`")

    def test_no_other_numbered_step_starts_one_of_them(self):
        for heading, body in self.sections.items():
            if not re.match(r"## \d", heading) or heading.startswith("## 4b. "):
                continue
            for agent in AGENTS:
                with self.subTest(heading=heading, agent=agent):
                    self.assertNotRegex(body, rf"(?i)\b{STARTS}\b[^.\n]*`{re.escape(agent)}`")

    def test_the_join_waits_for_all_of_them_and_runs_once(self):
        body = self.sections[self.heading("## 5. ")]
        self.assertRegex(body.strip().split("\n", 1)[0],
                         r"(?i)^This step starts when all of them have returned, and it runs once\b")

    def test_the_parallel_rule_is_stated_before_the_steps(self):
        heading = self.heading("## Gather everything in parallel, then fix once")
        self.assertLess(self.headings.index(heading), self.headings.index(self.heading("## 1. ")))
        body = self.sections[heading]
        for phrase in ("start together in one message", "Nothing is fixed while any of them is still working",
                       "one round of fixes", "Never run them one after another"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, body)

    def test_every_rerun_in_a_step_is_bounded(self):
        # A "rerun" or "resume" with no count is how a model loops at the end of a long session.
        for heading, body in self.sections.items():
            if not re.match(r"## \d", heading):
                continue
            for sentence in re.split(r"(?<=\.)\s+", body):
                if re.search(r"(?i)\b(rerun|re-run|resume|run again|run once more)\b", sentence):
                    with self.subTest(heading=heading, sentence=sentence[:80]):
                        self.assertRegex(sentence, r"(?i)\b(once|never|not)\b")

    def test_the_never_list_forbids_a_message_of_its_own(self):
        self.assertRegex(self.sections[self.heading("## Never")],
                         r"(?m)^- [^\n]*\bin a message of its own\b[^\n]*before the others have returned")


if __name__ == "__main__":
    unittest.main()
