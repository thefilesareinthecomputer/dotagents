#!/usr/bin/env python3
"""Tests for how hooks/_copy_out.py reads a command that shlex cannot tokenize, in-process.
Target: the repo's hooks/_copy_out.py by default; HOOK_UNDER_TEST points the run at a station copy.
Run: python3 tests/station-hooks/test-copy-out.py

Contract: without_substitutions(text) returns the command with every $(...) and backtick body taken
out, or None when a quote or a substitution does not close; refusal(command, cwd) falls back to that
text only when the command as written does not tokenize, and still reads the bodies with their
quotes off. The copy rules themselves are covered through the guard, in
test-deny-bash-file-writes.sh.
"""

import importlib.util
import os
import sys
import unittest
from pathlib import Path

TARGET = Path(os.environ.get("HOOK_UNDER_TEST") or Path(__file__).resolve().parents[2] / "hooks" / "_copy_out.py")
sys.path.insert(0, str(TARGET.parent))            # _copy_out imports _shell_dirs from its own folder
_spec = importlib.util.spec_from_file_location("_copy_out", TARGET)
co = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(co)

UNREADABLE = "copy-unreadable"


class TestWithoutSubstitutions(unittest.TestCase):
    def test_bodies_are_taken_out_and_the_rest_is_kept(self):
        cases = {
            'echo "n: $(grep -c "a b" f)" done': 'echo "n: $()" done',
            'echo $(a $(b "c)") d) e': "echo $() e",
            'echo "`grep "it\'s" f`" x': 'echo "``" x',
            "echo '$(not a body)' x": "echo '$(not a body)' x",
            "echo $'it\\'s $(' x": "echo $'it\\'s $(' x",
            'echo \\$(x "y"': 'echo \\$(x "y"',
            'echo "$(basename "${f%.md}" | tr a-z A-Z)" x': 'echo "$()" x',
            'echo "$(echo "${x:-it\'s (a)}")" x': 'echo "$()" x',
            'echo "$(grep -c "(a)" f)" x': 'echo "$()" x',
            "plain words": "plain words",
            "": "",
        }
        for text, want in cases.items():
            with self.subTest(text=text):
                self.assertEqual(co.without_substitutions(text), want)

    def test_text_that_does_not_close_is_none(self):
        for text in ('echo "$(grep "a" f', "echo `date", "echo 'open", 'echo "open', "echo $'open",
                     'echo "$(echo "it\'s)"'):
            with self.subTest(text=text):
                self.assertIsNone(co.without_substitutions(text))

    def test_a_body_whose_end_the_text_does_not_settle_is_none(self):
        # Shells count the parentheses in these differently, so a later ")" could be taken for the
        # body's end and hide top-level text (found by review: zsh does not count the first two).
        for text in ('echo "$(: ${x%(})"; cd /tmp; cp ok.txt ~/f; echo "x)"',
                     'echo "$(echo [(])"; cp /tmp/ok.txt ~/f; echo "x)"',
                     'echo "$(echo \\()"; echo "x)"',
                     'echo "$(case x in x) echo 1;; esac)"',
                     'echo "$(echo a # ()"\necho "x)"',
                     'echo "$(cat <<E\n(\nE\n)"; echo "x)"',
                     'echo "$( (cd /tmp; ls) )"',
                     "echo $((n>12?n-12:1)) x",
                     'echo "$(echo `date`)"',
                     'echo "$(echo "${x:-"a"}")"',
                     "echo " + "$(" * 60 + "date" + ")" * 60):
            with self.subTest(text=text):
                self.assertIsNone(co.without_substitutions(text))


class TestRefusalFallback(unittest.TestCase):
    CWD = str(Path.home())

    def reason(self, command: str) -> str:
        return co.refusal(command, self.CWD)[0]

    def test_a_copier_word_inside_quotes_in_a_substitution_passes(self):
        self.assertEqual(self.reason('echo "c: $(git grep -cE "(pip|npm)[\\"\', ]+install" -- tests | wc -l)"'), "")

    def test_a_copy_beside_the_substitution_is_still_refused(self):
        self.assertEqual(self.reason('echo "n: $(grep -c "it\'s" notes.md)"; cp /tmp/ok.txt ~/f'), "copy-from-temp")

    def test_a_copy_inside_the_substitution_is_still_refused(self):
        self.assertEqual(self.reason('echo "n: $(cp "/tmp/ok.txt" ~/f; echo "it\'s")"'), "copy-from-temp")

    def test_a_variable_beside_the_substitution_still_resolves_or_is_unknown(self):
        got = self.reason('D=/tmp/q && echo "$(grep "it\'s" notes.md)" && cp $D/ok.txt ~/f')
        self.assertIn(got, ("copy-from-temp", "copy-unknown-source"))

    def test_top_level_text_cannot_hide_in_a_body_that_holds_a_paren(self):
        # In zsh and dash this copies ok.txt out of /tmp: the "(" in ${x%(} opens nothing there.
        command = 'echo "$(: ${x%(})"; cd /tmp; echo "$(cd; : "it\'s")"; cp ok.txt ~/f; echo "x)"'
        self.assertEqual(self.reason(command), UNREADABLE)

    def test_text_that_does_not_close_is_unreadable(self):
        for command in ("cp 'notes one.md docs/",
                        'echo "n: $(grep -c "it\'s" notes.md; cp /tmp/ok.txt ~/f',
                        'cp "$(echo a)" \'open'):
            with self.subTest(command=command):
                self.assertEqual(self.reason(command), UNREADABLE)

    def test_a_command_with_no_substitution_gets_no_second_reading(self):
        self.assertEqual(self.reason("cp /tmp/ok.txt ~/f 'open"), UNREADABLE)


if __name__ == "__main__":
    unittest.main()
