"""Tests for scripts/cli_probe.py. Run with:

    python3 -m unittest discover -s tests
"""
import json
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), "scripts")
PROBE = os.path.join(SCRIPTS, "cli_probe.py")
FIXTURES = os.path.join(HERE, "fixtures")

sys.path.insert(0, SCRIPTS)
import cli_probe  # noqa: E402


def fixture(name):
    return [sys.executable, os.path.join(FIXTURES, name)]


def run_probe(*args):
    """Drive the probe through its command line, the way a user does."""
    return subprocess.run([sys.executable, PROBE, *args], stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=120)


def statuses(proc):
    return {r["check"]: r["status"] for r in json.loads(proc.stdout)["results"]}


class ParsesAsJson(unittest.TestCase):
    def test_one_value(self):
        self.assertTrue(cli_probe.parses_as_json('[{"a": 1}]\n'))

    def test_json_lines(self):
        self.assertTrue(cli_probe.parses_as_json('{"a": 1}\n{"a": 2}\n'))

    def test_empty_is_not_json(self):
        self.assertFalse(cli_probe.parses_as_json("  \n"))

    def test_prose_is_not_json(self):
        self.assertFalse(cli_probe.parses_as_json("rows: 2\n"))

    def test_json_then_prose_is_not_json(self):
        self.assertFalse(cli_probe.parses_as_json('{"a": 1}\ndone\n'))


class Patterns(unittest.TestCase):
    def test_ansi_matches_color_and_cursor_codes(self):
        self.assertTrue(cli_probe.ANSI.search("\x1b[1mbold\x1b[0m"))
        self.assertTrue(cli_probe.ANSI.search("\x1b[?25l"))

    def test_ansi_ignores_plain_brackets(self):
        self.assertFalse(cli_probe.ANSI.search("usage: tool [-h] [--json]"))

    def test_first_line_skips_blank_lines(self):
        self.assertEqual(cli_probe.first_line("\n\n  tool 1.2\nmore"), "tool 1.2")


class GoodProgram(unittest.TestCase):
    def test_passes_every_default_check(self):
        proc = run_probe("--json", "--", *fixture("good_cli.py"))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        found = statuses(proc)
        self.assertNotIn("fail", found.values())
        self.assertNotIn("warn", found.values())
        for check in ("help", "help-examples", "help-short", "version",
                      "usage-exit", "usage-stream", "usage-hint"):
            self.assertEqual(found[check], "pass", check)

    def test_optional_checks_pass(self):
        proc = run_probe("--json", "--sub", "list", "--no-args", "--json-args", "list --json",
                         "--", *fixture("good_cli.py"))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        found = statuses(proc)
        self.assertEqual(found["sub-help"], "pass")
        self.assertEqual(found["no-args"], "pass")
        self.assertEqual(found["json"], "pass")

    def test_report_is_stable_across_runs(self):
        first = run_probe("--json", "--", *fixture("good_cli.py"))
        second = run_probe("--json", "--", *fixture("good_cli.py"))
        self.assertEqual(first.stdout, second.stdout)

    def test_human_report_is_plain_text(self):
        proc = run_probe("--", *fixture("good_cli.py"))
        self.assertEqual(proc.returncode, 0)
        self.assertIn("0 failed", proc.stdout)
        self.assertNotIn("\x1b", proc.stdout)
        self.assertEqual(proc.stderr, "")


class BadProgram(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proc = run_probe("--json", "--json-args", "dump", "--", *fixture("bad_cli.py"))
        cls.found = statuses(cls.proc)

    def test_exits_one(self):
        self.assertEqual(self.proc.returncode, 1)

    def test_names_each_fault(self):
        for check in ("help-exit", "help-stream", "plain-when-piped",
                      "usage-exit", "usage-stream", "usage-trace", "json"):
            self.assertEqual(self.found[check], "fail", check)

    def test_missing_short_help_and_version_are_warnings(self):
        self.assertEqual(self.found["help-short"], "warn")
        self.assertEqual(self.found["version"], "warn")


class StrictMode(unittest.TestCase):
    def test_a_warning_fails_only_with_strict(self):
        # tty_color_cli.py has one failure, so use a program whose only fault is a warning.
        argv = [sys.executable, "-c",
                "import sys\n"
                "a = sys.argv[1:]\n"
                "if '--help' in a or '-h' in a: print('tool: does a thing'); sys.exit(0)\n"
                "if '--version' in a: print('tool 1.0'); sys.exit(0)\n"
                "sys.stderr.write('tool: unknown option; see --help\\n'); sys.exit(2)\n"]
        loose = run_probe("--json", "--", *argv)
        self.assertEqual(loose.returncode, 0, loose.stdout)
        self.assertEqual(statuses(loose)["help-examples"], "warn")
        strict = run_probe("--strict", "--json", "--", *argv)
        self.assertEqual(strict.returncode, 1)


class Lifecycle(unittest.TestCase):
    def test_a_program_that_never_returns_is_reported_and_stopped(self):
        marker = "cli-probe-test-%d" % os.getpid()
        proc = run_probe("--json", "--timeout", "1", "--",
                         *fixture("hang_cli.py"), marker)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        results = json.loads(proc.stdout)["results"]
        self.assertTrue(all(r["status"] in ("fail", "skip") for r in results), results)
        self.assertTrue(any(r["check"] == "no-hang" for r in results))
        listing = subprocess.run(["ps", "-axo", "command"], stdout=subprocess.PIPE,
                                 text=True, timeout=10).stdout
        self.assertNotIn(marker, listing, "a probed child outlived the probe")


@unittest.skipIf(os.name == "nt", "no pseudo-terminal on Windows")
class HangOnTerminal(unittest.TestCase):
    def test_a_program_that_hangs_only_on_a_terminal_is_not_passed(self):
        argv = [sys.executable, "-c",
                "import sys, time\n"
                "a = sys.argv[1:]\n"
                "if '--help' in a or '-h' in a:\n"
                "    if sys.stdout.isatty():\n"
                "        time.sleep(600)\n"
                "    print('tool: example: tool run'); sys.exit(0)\n"
                "if '--version' in a: print('tool 1.0'); sys.exit(0)\n"
                "sys.stderr.write('tool: unknown option; see --help\\n'); sys.exit(2)\n"]
        proc = run_probe("--json", "--timeout", "1", "--", *argv)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        results = json.loads(proc.stdout)["results"]
        by_check = {r["check"]: r["status"] for r in results}
        self.assertEqual(by_check["no-color"], "skip")
        self.assertEqual(by_check["no-hang"], "fail")


@unittest.skipIf(os.name == "nt", "no pseudo-terminal on Windows")
class NoColor(unittest.TestCase):
    def test_color_on_a_terminal_despite_no_color_fails(self):
        proc = run_probe("--json", "--", *fixture("tty_color_cli.py"))
        self.assertEqual(proc.returncode, 1)
        found = statuses(proc)
        self.assertEqual(found["no-color"], "fail")
        self.assertEqual(found["help"], "pass")

    def test_respecting_no_color_passes(self):
        proc = run_probe("--json", "--", *fixture("good_cli.py"))
        self.assertEqual(statuses(proc)["no-color"], "pass")


class DocCommandLines(unittest.TestCase):
    def lines(self, text, subs=()):
        return list(cli_probe.doc_command_lines(text, "tool.py", subs))

    def test_fenced_line_stops_at_pipe_redirect_and_comment(self):
        got = self.lines("```\npython3 x/tool.py run --a | grep --b > f  # --c\n```\n")
        self.assertEqual(len(got), 1)
        self.assertTrue(got[0][2])
        self.assertIn("--a", got[0][1])
        self.assertNotIn("--b", got[0][1])
        self.assertNotIn("--c", got[0][1])

    def test_inline_span_names_the_program(self):
        self.assertEqual(self.lines("Run `tool.py run --a` first.")[0][0], 1)

    def test_a_similar_name_is_not_the_program(self):
        self.assertEqual(self.lines("`mytool.py --a` and `tool.pyc --b`"), [])

    def test_attached_separators_end_the_command(self):
        for text in ("`tool.py --a; other --b`", "`tool.py --a|grep --b`",
                     "`tool.py --a & other --b`", "`tool.py --a && other --b`"):
            rest = self.lines(text)[0][1]
            self.assertIn("--a", rest, text)
            self.assertNotIn("--b", rest, text)

    def test_a_long_whitespace_run_stays_fast(self):
        import time
        started = time.monotonic()
        self.lines("```\ntool.py --a" + " " * 50000 + "x\n```\n")
        self.assertLess(time.monotonic() - started, 1.0)

    def test_a_placeholder_is_not_a_redirect(self):
        rest = self.lines("`tool.py apply --element <row> --key K`")[0][1]
        self.assertIn("--key", rest)

    def test_tilde_fence_and_backslash_path(self):
        got = self.lines("~~~\nscripts\\tool.py --a\n~~~\n")
        self.assertEqual(len(got), 1)
        self.assertIn("--a", got[0][1])

    def test_doc_name_skips_trailing_flags_and_folders(self):
        self.assertEqual(cli_probe.doc_name(["node", "bin/tool.js", "--verbose"]), "tool.js")
        self.assertEqual(cli_probe.doc_name(["python3", "scripts\\tool.py"]), "tool.py")

    def test_table_row_counts_only_for_a_named_subcommand(self):
        row = "| `run [--a]` | runs |"
        self.assertEqual(self.lines(row), [])
        got = self.lines(row, subs=("run",))
        self.assertEqual(len(got), 1)
        self.assertFalse(got[0][2])


class CheckDocUnits(unittest.TestCase):
    def check(self, text, helps, name="tool.py"):
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as handle:
            handle.write(text)
        self.addCleanup(os.remove, handle.name)
        report = cli_probe.Report()
        cli_probe.check_doc(report, handle.name, name, helps)
        return report.results

    def test_empty_help_skips_instead_of_failing_every_flag(self):
        got = self.check("`tool.py --x`", [""])
        self.assertEqual([r["status"] for r in got], ["skip"])

    def test_an_unclosed_fence_warns(self):
        got = self.check("```\ntool.py --a\n", ["usage: tool.py [--a]"])
        self.assertIn("never closes", got[0]["detail"])
        self.assertEqual(got[0]["status"], "warn")

    def test_flags_inside_quoted_option_values_are_ignored(self):
        got = self.check(
            '`tool.py --suite "python3 run_all.py --failures-only"`\n'
            "`tool.py --cmd 'pytest --tb=short'`\n",
            ["usage: tool.py [--suite CMD] [--cmd CMD]"],
        )
        self.assertEqual([r["status"] for r in got], ["pass"], got)
        bad = self.check(
            '`tool.py --suite "python3 run_all.py --failures-only" --bogus`\n',
            ["usage: tool.py [--suite CMD]"],
        )
        self.assertEqual([r["status"] for r in bad], ["fail"], bad)
        self.assertIn("--bogus", bad[0]["detail"])


class SubListedUnit(unittest.TestCase):
    def test_a_name_with_a_description_is_listed(self):
        for text in ("commands:\n  list      list tides\n", "  - list: list tides\n", "  list, ls  list tides\n",
                     "  `list` - list tides\n"):
            with self.subTest(text=text):
                self.assertTrue(cli_probe.sub_listed(text, "list"))

    def test_a_bare_choice_list_or_a_lookalike_is_not(self):
        for text in ("usage: good [-h] {list,show}\n", "  list\n", "  listing  every row\n", "  blacklist  rows\n"):
            with self.subTest(text=text):
                self.assertFalse(cli_probe.sub_listed(text, "list"))

    def test_a_help_full_of_blank_lines_stays_fast(self):
        import time
        text = "\n" * 50_000 + "  other  does a thing\n"     # the probed program writes this text
        best = min(self._timed(time, text) for _ in range(3))
        self.assertLess(best, 0.5)

    @staticmethod
    def _timed(time, text):
        started = time.perf_counter()
        cli_probe.sub_listed(text, "list")
        return time.perf_counter() - started


@unittest.skipUnless(os.path.exists(cli_probe.SANDBOX_EXEC), "sandbox-exec is macOS only")
class Sandbox(unittest.TestCase):
    """--sandbox runs the help calls with no network and no writes outside a scratch folder. One probe
    of each fixture covers both new checks, since each run starts several interpreters."""

    def test_help_that_writes_fails_and_a_sub_without_a_description_warns(self):
        import shutil
        import tempfile
        cache = tempfile.mkdtemp(prefix="cli-probe-cache-")
        self.addCleanup(shutil.rmtree, cache)
        env = dict(os.environ, CLI_PROBE_FIXTURE_CACHE=cache)
        proc = subprocess.run([sys.executable, PROBE, "--json", "--sandbox", "--sub", "sync", "--",
                               *fixture("busy_help_cli.py")], stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, timeout=120, env=env)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        results = json.loads(proc.stdout)["results"]
        effects = [r for r in results if r["check"] == "help-side-effects"]
        self.assertEqual([r["status"] for r in effects], ["fail", "fail"])         # --help and sync --help
        self.assertIn("fails without network and direct file writes (exit 1: ", effects[0]["detail"])
        self.assertEqual(statuses(proc)["sub-listed"], "warn")

    def test_help_that_does_no_work_passes(self):
        proc = run_probe("--json", "--sandbox", "--sub", "list", "--", *fixture("good_cli.py"))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        found = statuses(proc)
        self.assertEqual((found["help-side-effects"], found["sub-listed"]), ("pass", "pass"))


class SubChoicesUnit(unittest.TestCase):
    def status(self, err, subs):
        report = cli_probe.Report()
        cli_probe.check_unknown_sub(report, cli_probe.Run([], 2, "", err, 0.1, False), subs)
        return report.results[0]["status"]

    def test_one_common_word_in_the_error_is_not_enough(self):
        self.assertEqual(self.status("unknown command; see docs", ("see", "plan")), "warn")

    def test_every_named_subcommand_listed_passes(self):
        self.assertEqual(self.status("invalid choice (choose from 'see', 'plan')", ("see", "plan")), "pass")


class DocsAndChoices(unittest.TestCase):
    def probe(self, doc):
        return run_probe("--json", "--sub", "list", "--doc", os.path.join(FIXTURES, doc),
                         "--", *fixture("good_cli.py"))

    def test_a_doc_that_matches_the_help_passes(self):
        proc = self.probe("good_doc.md")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        results = json.loads(proc.stdout)["results"]
        doc = [r for r in results if r["check"] == "doc-flags"]
        self.assertEqual([r["status"] for r in doc], ["pass"])
        self.assertIn("3 command lines", doc[0]["detail"])

    def test_a_stale_flag_on_a_named_line_fails_and_on_a_row_warns(self):
        proc = self.probe("stale_doc.md")
        self.assertEqual(proc.returncode, 1)
        doc = [r for r in json.loads(proc.stdout)["results"] if r["check"] == "doc-flags"]
        self.assertEqual([r["status"] for r in doc], ["fail", "warn"], doc)
        self.assertIn("--port at stale_doc.md:4", doc[0]["detail"])
        self.assertIn("--tide-table at stale_doc.md:9", doc[1]["detail"])
        self.assertIn("may belong to another program", doc[1]["detail"])

    def test_a_doc_that_never_runs_the_program_warns(self):
        proc = run_probe("--json", "--doc", os.path.join(FIXTURES, "good_doc.md"),
                         "--", *fixture("tty_color_cli.py"))
        self.assertEqual(statuses(proc)["doc-flags"], "warn")

    def test_help_on_stderr_skips_the_doc_check(self):
        proc = run_probe("--json", "--doc", os.path.join(FIXTURES, "good_doc.md"),
                         "--", *fixture("bad_cli.py"))
        self.assertEqual(statuses(proc)["doc-flags"], "skip")

    def test_a_missing_doc_is_a_usage_error(self):
        proc = run_probe("--doc", os.path.join(FIXTURES, "nope.md"), "--", *fixture("good_cli.py"))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("--doc: no file at", proc.stderr)
        self.assertEqual(proc.stdout, "")

    def test_unknown_subcommand_lists_the_valid_ones(self):
        self.assertEqual(statuses(self.probe("good_doc.md"))["sub-choices"], "pass")

    def sub_choices(self, proc):
        return next(r for r in json.loads(proc.stdout)["results"] if r["check"] == "sub-choices")

    def test_unknown_subcommand_accepted_warns(self):
        got = self.sub_choices(run_probe("--json", "--sub", "run", "--", *fixture("tty_color_cli.py")))
        self.assertEqual(got["status"], "warn")
        self.assertIn("exited 0", got["detail"])

    def test_refusal_without_the_valid_names_warns(self):
        # good_cli lists `list`, not the `dump` the caller asked about.
        got = self.sub_choices(run_probe("--json", "--sub", "dump", "--", *fixture("good_cli.py")))
        self.assertEqual(got["status"], "warn")
        self.assertIn("without listing", got["detail"])


class ProbeUsage(unittest.TestCase):
    def test_no_command_is_a_usage_error(self):
        proc = run_probe()
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")
        self.assertIn("after `--`", proc.stderr)

    def test_missing_program_is_reported_without_a_trace(self):
        proc = run_probe("--", "cli-probe-no-such-program")
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")
        self.assertIn("cannot find", proc.stderr)

    def test_bad_timeout_is_a_usage_error(self):
        proc = run_probe("--timeout", "0", "--", *fixture("good_cli.py"))
        self.assertEqual(proc.returncode, 2)

    def test_the_probe_passes_its_own_checks(self):
        proc = run_probe("--strict", "--json", "--", sys.executable, PROBE)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
