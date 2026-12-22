"""spec_check.py: a spec passes only when every requirement quotes the user's words verbatim,
every slice names a defined requirement and a real command, and every requirement has a slice
run on the real target. Logic is tested in-process; one end-to-end class drives the CLI."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import spec_check  # noqa: E402

GOOD = """# SPEC: export

Station: all

## Intent

The user: "I want the report as a CSV file I can open in a spreadsheet", so the numbers can be checked by hand.
As understood: the report leaves the tool whole, in a form a spreadsheet opens.

## The user's words (2026-01-01, verbatim)

- "I want the report as a CSV file I can open in a spreadsheet"
- "and it must never drop a row"

## Requirements

- R1. "the report as a CSV file" - `report --csv` writes CSV.
- R2. "it must never drop a row" - row count in equals row count out.

## Plan

| Slice | Requirements | Real | Accept |
|---|---|---|---|
| S1 csv writer | R1 | no | `python3 -m unittest discover -s tests` |
| S2 row count on the real export | R1, R2 | yes | `python3 tools/check_rows.py data/real.db \\| grep -q OK` |
"""


def rules(text: str) -> list[str]:
    return sorted(f.rule for f in spec_check.check(text))


class Check(unittest.TestCase):
    def test_good_spec_passes(self):
        self.assertEqual(rules(GOOD), [])

    def test_an_Intent_section_is_required_and_holds_the_users_own_words(self):
        """A spec says what outcome the user wants and why, in their words, beside the agent's
        restatement: the slices are judged against it when the plan meets reality."""
        self.assertEqual(spec_check.check(GOOD), [])
        missing = GOOD.replace("## Intent", "## Background")
        found = spec_check.check(missing)
        self.assertEqual([f.rule for f in found], ["no-intent"])
        self.assertIn("never write one", found[0].message)
        unquoted = GOOD.replace('The user: "I want the report as a CSV file I can open in a spreadsheet", so', "The user wants a CSV, so")
        self.assertEqual([f.rule for f in spec_check.check(unquoted)], ["no-intent"])

    def test_quote_not_in_users_words_is_refused(self):
        bad = GOOD.replace('"the report as a CSV file"', '"the report as an Excel file"')
        self.assertEqual(rules(bad), ["unquoted"])

    def test_requirement_without_any_quote_is_refused_and_told_how_to_mark_its_own(self):
        bad = GOOD.replace('- R1. "the report as a CSV file" -', "- R1. the report as CSV -")
        self.assertEqual(rules(bad), ["unquoted"])
        self.assertIn("mark it (agent's own)", spec_check.check(bad)[0].message)

    def test_a_requirement_marked_as_the_agents_own_needs_no_quote_but_a_quote_it_gives_is_checked(self):
        own = GOOD.replace('- R2. "it must never drop a row" -', "- R2. (agent's own) the CSV has a header row -")
        self.assertEqual(rules(own), [])
        self.assertEqual(spec_check.agents_own(own), ["R2"])
        self.assertEqual(spec_check.agents_own(GOOD), [])
        misquoted = own.replace("(agent's own) the CSV", "(agent’s own) \"never lose a row\" the CSV")
        self.assertEqual(rules(misquoted), ["unquoted"])

    def test_quote_matches_across_whitespace_and_curly_quotes(self):
        ok = GOOD.replace('"it must never drop a row"', "“it must  never drop\na row”")
        self.assertEqual(rules(ok), [])

    def test_slice_with_no_requirement_is_refused(self):
        bad = GOOD.replace("| S1 csv writer | R1 |", "| S1 csv writer |  |")
        self.assertEqual(rules(bad), ["slice-no-requirement"])

    def test_slice_naming_an_undefined_requirement_is_refused(self):
        bad = GOOD.replace("| S1 csv writer | R1 |", "| S1 csv writer | R9 |")
        self.assertEqual(rules(bad), ["slice-no-requirement"])

    def test_requirement_with_no_real_slice_is_refused(self):
        bad = GOOD.replace("| R1, R2 | yes |", "| R2 | yes |")
        self.assertEqual(rules(bad), ["no-real-slice"])

    def test_trivial_accept_command_is_refused(self):
        for cmd in ("true", "echo ok", "exit 0", ":"):
            with self.subTest(cmd=cmd):
                bad = GOOD.replace("`python3 -m unittest discover -s tests`", f"`{cmd}`")
                self.assertEqual(rules(bad), ["trivial-accept"])

    def test_accept_without_a_command_is_refused(self):
        bad = GOOD.replace("`python3 -m unittest discover -s tests`", "tests pass")
        self.assertEqual(rules(bad), ["trivial-accept"])

    def test_real_must_be_yes_or_no(self):
        bad = GOOD.replace("| R1 | no |", "| R1 | maybe |")
        self.assertEqual(rules(bad), ["bad-real"])

    def test_duplicate_requirement_id_is_refused(self):
        bad = GOOD.replace("- R2.", "- R1.", 1)
        self.assertIn("duplicate-requirement", rules(bad))

    def test_missing_sections_are_each_named(self):
        self.assertEqual(rules("# SPEC: nothing\n"), ["no-intent", "no-plan", "no-requirements", "no-words"])

    def test_story_column_is_optional_and_does_not_shift_the_others(self):
        storied = GOOD.replace("| Slice | Requirements | Real | Accept |\n|---|---|---|---|",
                               "| Slice | Story | Requirements | Real | Accept |\n|---|---|---|---|---|")
        storied = storied.replace("| S1 csv writer | R1 |", "| S1 csv writer | STORY-000001 | R1 |")
        storied = storied.replace("| S2 row count on the real export | R1, R2 |",
                                  "| S2 row count on the real export | STORY-000002 | R1, R2 |")
        self.assertIn("| Story |", storied)
        self.assertEqual(rules(storied), [])
        self.assertEqual(rules(storied.replace("| STORY-000002 | R1, R2 | yes |", "| STORY-000002 | R1, R2 | no |")),
                         ["no-real-slice", "no-real-slice"])

    def test_findings_carry_the_line(self):
        bad = GOOD.replace("| S1 csv writer | R1 |", "| S1 csv writer | R9 |")
        (f,) = spec_check.check(bad)
        self.assertEqual(bad.splitlines()[f.line - 1].split("|")[1].strip(), "S1 csv writer")

    def test_trivial_list_matches_build(self):
        slices_py = Path(__file__).resolve().parents[2] / "build" / "scripts" / "slices.py"
        if not slices_py.exists():
            self.skipTest(f"build skill not beside this one ({slices_py}); nothing to compare")
        sys.path.insert(0, str(slices_py.parent))
        import slices  # noqa: E402
        self.assertEqual(spec_check.TRIVIAL.pattern, slices.TRIVIAL.pattern)


class Cli(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        d = Path(cls.tmp.name)
        cls.good = d / "SPEC-GOOD.md"
        cls.good.write_text(GOOD)
        cls.bad = d / "SPEC-BAD.md"
        cls.bad.write_text(GOOD.replace("| R1 | no |", "| R9 | no |"))
        cls.own = d / "SPEC-OWN.md"
        cls.own.write_text(GOOD.replace('- R2. "it must never drop a row" -', "- R2. (agent's own) a header row -"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SCRIPTS / "spec_check.py"), *args],
                              capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL)

    def test_clean_spec_exits_0(self):
        r = self.run_cli(str(self.good))
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_findings_exit_1_with_path_line_rule(self):
        r = self.run_cli(str(self.good), str(self.bad))
        self.assertEqual(r.returncode, 1)
        self.assertRegex(r.stdout, rf"(?m)^{self.bad}:\d+: slice-no-requirement: ")
        self.assertNotIn(str(self.good) + ":", r.stdout)

    def test_json_is_one_object(self):
        r = self.run_cli("--json", str(self.bad))
        self.assertEqual(r.returncode, 1)
        out = json.loads(r.stdout)
        self.assertFalse(out["ok"])
        self.assertEqual([f["rule"] for f in out["files"][0]["findings"]], ["slice-no-requirement"])

    def test_the_agents_own_requirements_are_listed_for_the_user_in_both_outputs(self):
        r = self.run_cli(str(self.own))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f"agent's own: {self.own}: R2 - the user did not state these; they need the user's yes"
                      " with the spec", r.stdout)
        self.assertNotIn("agent's own", self.run_cli(str(self.good)).stdout)
        out = json.loads(self.run_cli("--json", str(self.own)).stdout)
        self.assertEqual(out["files"][0]["agents_own"], ["R2"])

    def test_missing_file_is_a_usage_error(self):
        r = self.run_cli(str(self.good.parent / "nope.md"))
        self.assertEqual(r.returncode, 2)
        self.assertIn("nope.md", r.stderr)


if __name__ == "__main__":
    unittest.main()
