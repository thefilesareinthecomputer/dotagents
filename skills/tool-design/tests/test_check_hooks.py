"""tool-design (hook mode) tests: the contract checks, the fixture and neighbor runs, and the replay runner.

The hooks under test are tiny invented guards written into a temporary folder; nothing reads a real
transcript or calls a model. One end-to-end run checks the repo's own manifests.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
import check_hooks as ch  # noqa: E402
import hook_replay as hr  # noqa: E402

# A guard that refuses any command containing its trigger word, ending its own errors through _fail.
GUARD = '''import json, sys
_fail = None  # the real hooks end errors through hooks/_fail.py; the checker looks for the name
p = json.load(sys.stdin)
cmd = p.get("tool_input", {}).get("command", "")
if "{word}" in cmd:
    print("blocked: {word}", file=sys.stderr); sys.exit(2)
'''
BINDING = [{"event": "PreToolUse", "matcher": ["shell"], "timeout": 5}]


def contract(**over) -> dict:
    c = {"kind": "guard", "threat": "honest-case; scripts are out of reach", "runs": ["main", "subagent"],
         "budget_ms": 100,
         "reasons": [{"id": "bad-word", "message": "the command says bad", "remedy": "say good instead",
                      "refuse": {"tool_input": {"command": "echo bad"}},
                      "pass": {"tool_input": {"command": "echo good"}}}]}
    c.update(over)
    return c


class Contract(unittest.TestCase):
    def test_a_complete_contract_has_no_problems(self):
        self.assertEqual(ch.contract_problems(contract()), [])

    def test_each_missing_field_is_named(self):
        bad = {"kind": "gate", "runs": ["everywhere"], "budget_ms": 0, "reasons": []}
        problems = " | ".join(ch.contract_problems(bad))
        for want in ("`kind` must be one of", "`threat` must say", "`runs` must list", "`budget_ms` must be"):
            self.assertIn(want, problems)

    def test_a_guard_needs_a_reason_and_each_reason_a_passing_remedy(self):
        self.assertIn("at least one reason", " ".join(ch.contract_problems(contract(reasons=[]))))
        r = dict(contract()["reasons"][0])
        del r["pass"]
        self.assertIn("cannot be satisfied (T3.2)", " ".join(ch.contract_problems(contract(reasons=[r]))))
        self.assertEqual(ch.contract_problems(contract(reasons=[dict(r, remedy="ask-user")])), [])

    def test_reason_ids_are_unique_slugs(self):
        r = contract()["reasons"][0]
        self.assertIn("unique `id`", " ".join(ch.contract_problems(contract(reasons=[r, r]))))
        self.assertIn("unique `id`", " ".join(ch.contract_problems(contract(reasons=[dict(r, id="Bad Id")]))))

    def test_pending_and_garbage(self):
        self.assertIn("must be an object", ch.contract_problems("later")[0])


class Entries(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        cls.stage = root / "stage"
        cls.stage.mkdir()
        for name, word in (("guard.py", "bad"), ("contradicts.py", "good"), ("self_refuses.py", "echo"),
                           ("other.py", "never")):
            (cls.stage / name).write_text(GUARD.replace("{word}", word))
        (cls.stage / "no_ending.py").write_text("import sys\n")
        (cls.stage / "crashes.py").write_text("_fail = None\nimport json, sys\njson.load(sys.stdin)\n"
                                              "if 'bad' in sys.argv[0]:\n    pass\nraise SystemExit(1)\n")
        cls.env = dict(os.environ, XDG_STATE_HOME=str(root / "state"))
        cls.tests_text = "guard.py contradicts.py self_refuses.py other.py no_ending.py crashes.py"

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def entry(self, name, c=None):
        e = {"script": name, "bindings": BINDING}
        if c is not None:
            e["contract"] = c
        return e

    def check(self, entry, neighbors=(), tests_text=None):
        entries = [entry, *neighbors]
        return ch.check_entry(entry, entries, self.stage / entry["script"], lambda: self.stage,
                              self.tests_text if tests_text is None else tests_text, {"shell": ["Bash"]}, self.env)

    def test_a_conforming_hook_passes_beside_a_quiet_neighbor(self):
        self.assertEqual(self.check(self.entry("guard.py", contract()), [self.entry("other.py", "pending")]),
                         ("PASS", []))

    def test_a_neighbor_that_refuses_the_remedy_is_a_contradiction(self):
        verdict, problems = self.check(self.entry("guard.py", contract()), [self.entry("contradicts.py", "pending")])
        self.assertEqual(verdict, "FAIL")
        self.assertIn("refused by neighbor contradicts.py on PreToolUse/shell", problems[0])

    def test_a_remedy_the_hook_itself_refuses_is_unsatisfiable(self):
        verdict, problems = self.check(self.entry("self_refuses.py", contract()))
        self.assertEqual(verdict, "FAIL")
        self.assertIn("its remedy gave refuse from the hook itself on PreToolUse/shell (T3.2)", " ".join(problems))

    def test_a_refuse_fixture_that_passes_is_named(self):
        verdict, problems = self.check(self.entry("other.py", contract()))
        self.assertIn("its `refuse` fixture gave pass on PreToolUse/shell, expected refuse", " ".join(problems))

    def test_a_crash_is_never_read_as_a_pass(self):
        verdict, problems = self.check(self.entry("crashes.py", contract()))
        self.assertEqual(verdict, "FAIL")
        self.assertIn("its remedy gave crash from the hook itself", " ".join(problems))

    def test_a_record_only_guard_lets_its_refuse_fixture_through(self):
        self.assertEqual(self.check(self.entry("other.py", contract(record_only=True))), ("PASS", []))

    def test_a_reason_scoped_to_one_event_is_not_sent_to_the_others(self):
        entry = {"script": "guard.py", "contract": contract(),
                 "bindings": BINDING + [{"event": "Stop", "timeout": 5}]}
        entry["contract"]["reasons"][0]["events"] = ["PreToolUse"]
        self.assertEqual(self.check(entry), ("PASS", []))

    def test_a_fixture_naming_its_tool_runs_only_on_that_tools_binding(self):
        """A hook bound to two classes: a fixture for one tool is never sent to the other class's
        neighbors, which would read a payload they were never bound to."""
        c = contract()
        for key in ("refuse", "pass"):
            c["reasons"][0][key]["tool_name"] = "Write"
        entry = {"script": "guard.py", "contract": c,
                 "bindings": [{"event": "PreToolUse", "matcher": ["file-write"]}, *BINDING]}
        verdict, problems = ch.check_entry(entry, [entry, self.entry("contradicts.py", "pending")],
                                           self.stage / "guard.py", lambda: self.stage, self.tests_text,
                                           {"shell": ["Bash"], "file-write": ["Write"]}, self.env)
        self.assertEqual((verdict, problems), ("PASS", []))

    def test_a_hook_with_no_matcher_is_a_neighbor_of_every_class_on_its_event(self):
        wildcard = {"script": "contradicts.py", "bindings": [{"event": "PreToolUse"}], "contract": "pending"}
        verdict, problems = self.check(self.entry("guard.py", contract()), [wildcard])
        self.assertIn("refused by neighbor contradicts.py", " ".join(problems))

    def test_advisory_and_notice_contracts_need_no_fixtures(self):
        c = contract(kind="notice", reasons=[{"id": "stale", "message": "the seed is stale", "remedy": "re-seed"}])
        self.assertEqual(self.check(self.entry("other.py", c)), ("PASS", []))

    def test_pending_missing_contract_missing_test_and_missing_fail_ending(self):
        self.assertEqual(self.check(self.entry("other.py", "pending")), ("PENDING", []))
        self.assertIn("no `contract`", " ".join(self.check(self.entry("other.py"))[1]))
        self.assertIn("no test under tests/station-hooks", " ".join(self.check(self.entry("other.py", "pending"),
                                                                                tests_text="")[1]))
        self.assertIn("do not end through hooks/_fail.py", " ".join(self.check(self.entry("no_ending.py", "pending"))[1]))


class Replay(unittest.TestCase):
    def test_exit_codes_follow_the_expected_verdicts(self):
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            hook = Path(tmp) / "guard.py"
            hook.write_text(GUARD.replace("{word}", "bad"))
            corpus = Path(tmp) / "c.jsonl"
            rows = [{"cmd": "echo bad", "then": "block", "expect": "block"}, {"cmd": "echo ok", "then": "pass"}]
            corpus.write_text("".join(json.dumps(r) + "\n" for r in rows))
            self.assertEqual(hr.main([str(hook), str(corpus), "--show", "none"]), 0)
            corpus.write_text(json.dumps({"cmd": "echo ok", "expect": "block"}) + "\n")
            self.assertEqual(hr.main([str(hook), str(corpus), "--show", "none"]), 1)
            old = Path(tmp) / "old.py"
            old.write_text(GUARD.replace("{word}", "ok"))
            corpus.write_text(json.dumps({"cmd": "echo ok"}) + "\n" + json.dumps({"cmd": "echo bad"}) + "\n")
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(hr.main([str(hook), str(corpus), "--compare", str(old)]), 0)
            self.assertIn("compare: 2 of 2 rows changed verdict from old.py to guard.py", out.getvalue())
            self.assertIn("[block -> pass] 'echo ok'", out.getvalue())
            crashing = Path(tmp) / "crash.py"
            crashing.write_text("import sys, json\nif 'boom' in json.load(sys.stdin)['tool_input']['command']:\n"
                                "    raise ValueError('x')\n")
            corpus.write_text(json.dumps({"cmd": "boom", "expect": "pass"}) + "\n" + json.dumps({"cmd": "ok"}) + "\n")
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(hr.main([str(crashing), str(corpus), "--jobs", "2"]), 1)
            self.assertIn("[pass got crash (exit 1)] 'boom'", out.getvalue())
            corpus.write_text("not json\n")
            self.assertEqual(hr.main([str(hook), str(corpus)]), 2)
            self.assertEqual(hr.main([str(Path(tmp) / "missing.py"), str(corpus)]), 2)


class Corpus(unittest.TestCase):
    """build_corpus.py reads invented transcripts and writes exactly one file in the state folder."""

    @staticmethod
    def transcript(*pairs) -> str:
        lines = []
        for i, (cmd, result) in enumerate(pairs):
            lines.append(json.dumps({"type": "assistant", "cwd": "/w", "message": {"content": [
                {"type": "tool_use", "id": f"t{i}", "name": "Bash", "input": {"command": cmd}}]}}))
            lines.append(json.dumps({"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": f"t{i}", "content": result}]}}))
        return "\n".join(lines) + "\n"

    def setUp(self):
        import build_corpus as bc
        self.bc = bc
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.state = self.root / "state"
        self.projects = self.root / "projects" / "p"
        self.projects.mkdir(parents=True)
        env = unittest.mock.patch.dict(os.environ, {"XDG_STATE_HOME": str(self.state)})
        env.start()
        self.addCleanup(env.stop)

    def files_written(self) -> list[str]:
        return sorted(str(p.relative_to(self.state)) for p in self.state.rglob("*")) if self.state.exists() else []

    def test_one_file_with_each_distinct_command_and_any_hook_refusal(self):
        (self.projects / "s1.jsonl").write_text(self.transcript(
            ("ls", "a b"), ("echo x > f", "PreToolUse:Bash hook error: [guard.py]: Blocked: shell write"), ("ls", "a b")))
        (self.projects / "s2.jsonl").write_text(self.transcript(("rm -r x", "PreToolUse:Bash hook error: Denied.")))
        out, n, blocked = self.bc.build(self.root / "projects", 14)
        self.assertEqual((n, blocked), (3, 2))
        self.assertEqual(self.files_written(), ["agent-hooks", "agent-hooks/corpus", "agent-hooks/corpus/shell-commands.jsonl"])
        rows = [json.loads(line) for line in out.read_text().splitlines()]
        self.assertEqual(rows[1], {"cmd": "echo x > f", "cwd": "/w", "then": "block", "why": "[guard.py]: Blocked: shell write"})
        self.assertEqual((oct(out.stat().st_mode & 0o777), oct(out.parent.stat().st_mode & 0o777)), ("0o600", "0o700"))
        self.bc.delete()
        self.assertEqual(self.files_written(), ["agent-hooks"])

    def test_nothing_found_writes_nothing(self):
        (self.projects / "s.jsonl").write_text(json.dumps({"type": "user", "message": {"content": "hi"}}) + "\n")
        self.assertEqual(self.bc.main(["--transcripts", str(self.root / "projects")]), 1)
        self.assertEqual(self.files_written(), [])
        self.assertEqual(self.bc.main(["--transcripts", str(self.root / "missing")]), 2)


class EndToEnd(unittest.TestCase):
    def test_the_repo_manifests_check_and_name_their_neighbors(self):
        script = str(SKILL / "scripts" / "check_hooks.py")
        p = subprocess.run([sys.executable, script, "check"], capture_output=True, text=True, timeout=120)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertRegex(p.stdout, r"check_hooks: \d+ pass, \d+ pending")
        p = subprocess.run([sys.executable, script, "neighbors", "protected_paths.py"],
                           capture_output=True, text=True, timeout=120)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("PreToolUse/shell: ", p.stdout)
        p = subprocess.run([sys.executable, script, "check", "--hook", "no-such-hook.py"],
                           capture_output=True, text=True, timeout=120)
        self.assertEqual((p.returncode, "no hook named no-such-hook.py" in p.stderr), (2, True))


if __name__ == "__main__":
    unittest.main()
