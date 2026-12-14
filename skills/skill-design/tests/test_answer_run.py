#!/usr/bin/env python3
"""Tests for answer_run.py - stdlib only, in-process, no model calls.

    python3 -m unittest discover -s skills/skill-design/tests

What a live trial needs (a logged-in claude, a paid call) is left to the pilot run; these
pin the parts that decide a number: stream parsing, the model pin, contamination, the
pass@k and pass^k arithmetic, the summary, and the refusals before anything runs.
"""

from __future__ import annotations

import contextlib
import io
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import answer_run  # noqa: E402
from trigger_eval import EvalError  # noqa: E402

BATTERY = HERE / "fixtures" / "battery" / "battery.json"   # its own, so the runner needs no other skill
MODEL = "claude-sonnet-5-5"


def stream(*events: dict) -> list[str]:
    return [json.dumps(e) for e in events]


def tool_use(name: str, use_id: str = "t0", **inp: str) -> dict:
    return {"type": "assistant", "parent_tool_use_id": None,
            "message": {"content": [{"type": "tool_use", "id": use_id, "name": name,
                                     "input": inp}]}}


RESULT = {"type": "result", "result": "found it\nANSWER: src/a.py", "num_turns": 3,
          "total_cost_usd": 0.01, "usage": {"input_tokens": 10, "output_tokens": 5}}


class ReadStream(unittest.TestCase):
    def test_collects_tools_text_and_usage(self) -> None:
        got = answer_run.read_stream(stream(
            {"type": "system", "subtype": "init", "model": MODEL},
            tool_use("Bash", "t1", command="kg search retry"),
            {"type": "assistant", "parent_tool_use_id": "sub",  # a subagent's call is not counted
             "message": {"content": [{"type": "tool_use", "name": "Read", "input": {}}]}},
            tool_use("Read", "t2", file_path="src/a.py"),
            {"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "t1", "is_error": True,
                 "content": [{"type": "text", "text": "error: path not found: retry"}]},
                {"type": "tool_result", "tool_use_id": "unknown", "content": "ignored"}]}},
            RESULT) + ["not json"], MODEL)
        self.assertEqual(got["tools"], ["Bash: kg search retry", "Read: src/a.py"])
        self.assertEqual(got["calls"][0], {"call": "Bash: kg search retry",
                                           "output": "error: path not found: retry", "error": True,
                                           "bytes": 28})
        self.assertIsNone(got["calls"][1]["output"])
        self.assertEqual((got["text"], got["turns"], got["cost_usd"]), (RESULT["result"], 3, 0.01))
        self.assertIsNone(got["error"])

    def test_refuses_another_model(self) -> None:
        with self.assertRaisesRegex(EvalError, "not the pinned"):
            answer_run.read_stream(stream({"type": "system", "subtype": "init",
                                           "model": "claude-haiku-5-5"}), MODEL)

    def test_no_result_leaves_text_none(self) -> None:
        self.assertIsNone(answer_run.read_stream(stream(tool_use("Grep", pattern="x")), MODEL)["text"])


class Contamination(unittest.TestCase):
    TOOL = answer_run.tool_of({"name": "kg", "aliases": ["code_kg.py"], "skills": ["kg", "code-kg"]},
                              Path("/x/kg.py"))

    def test_markers(self) -> None:
        def touched(call: str) -> bool:
            return answer_run.used_tool(call, self.TOOL)
        self.assertTrue(touched("Bash: kg search retry"))
        self.assertTrue(touched("Bash: cd src && kg outline a.py"))
        self.assertTrue(touched("Bash: python3 ~/.claude/skills/kg/scripts/kg.py search x"))
        self.assertTrue(touched("Skill: code-kg"))
        self.assertFalse(touched("Grep: def delay_for"))
        self.assertFalse(touched("Bash: grep -rn backlog src"))
        # Reading or grepping the tool's own files in the corpus is not a use of the tool.
        self.assertFalse(touched("Read: /tmp/x/repo/skills/kg/scripts/code_kg.py"))
        self.assertFalse(touched("Grep: ^class  skills/kg/scripts/code_kg.py"))
        self.assertFalse(touched("Bash: grep -n resolve_go skills/kg/scripts/code_kg.py"))
        self.assertFalse(touched("Bash: ls skills/kg/scripts"))
        self.assertFalse(touched("Skill: notes"))

    def test_the_tool_is_whatever_the_battery_names(self) -> None:
        ctx = answer_run.tool_of({}, Path("/x/ctx.py"))           # defaults: the script's stem
        self.assertEqual((ctx.name, ctx.skills, ctx.state_env), ("ctx", frozenset({"ctx"}), ()))
        self.assertTrue(answer_run.used_tool("Bash: ctx search x", ctx))
        self.assertFalse(answer_run.used_tool("Bash: kg search x", ctx))
        self.assertEqual(answer_run.arm_tools(ctx)[-1], "Bash(ctx:*)")
        for bad in ({"name": "a b"}, {"name": "x;rm"}, {"skills": "kg"}):
            with self.assertRaises(ValueError):
                answer_run.tool_of(bad, Path("/x/ctx.py"))


class Escaped(unittest.TestCase):
    """A trial that reads outside its folder (the live repo, the battery's keys) is not clean."""

    def test_paths_outside_the_trial_are_flagged(self) -> None:
        roots = ("/var/t/answer-run-1", "/private/var/t/answer-run-1")
        inside = "Read: /private/var/t/answer-run-1/repo/src/a.py"
        self.assertFalse(answer_run.escaped(inside, roots))
        self.assertFalse(answer_run.escaped("Bash: grep -rn foo src > /dev/null", roots))
        self.assertFalse(answer_run.escaped("Grep: def foo src", roots))   # relative: inside the trial
        self.assertTrue(answer_run.escaped("Read: /Users/x/.agents/skills/kg/evals/repo/battery.json", roots))
        self.assertTrue(answer_run.escaped("Bash: cat ~/.local/state/keys.json", roots))
        self.assertTrue(answer_run.escaped("Bash: ls /var/t/answer-run-10/repo", roots))  # a sibling, not this trial


class PassK(unittest.TestCase):
    def test_values(self) -> None:
        self.assertEqual(answer_run.pass_at(3, 0, 3), 0.0)
        self.assertEqual(answer_run.pass_at(3, 1, 3), 1.0)
        self.assertAlmostEqual(answer_run.pass_at(4, 1, 2), 0.5)
        self.assertEqual(answer_run.pass_all(3, 3, 3), 1.0)
        self.assertEqual(answer_run.pass_all(3, 2, 3), 0.0)
        self.assertAlmostEqual(answer_run.pass_all(4, 3, 2), 0.5)
        self.assertIsNone(answer_run.pass_at(1, 1, 2))
        self.assertIsNone(answer_run.pass_all(1, 1, 2))


def row(task: str, arm: str, outcome: str, used: bool = False, control: bool = False) -> dict:
    return {"task": task, "arm": arm, "outcome": outcome, "used_tool": used, "tool_calls": 4,
            "control": control, "read_bytes": 4096,
            "seconds": 20.0, "cost_usd": 0.02, "usage": {"input_tokens": 100, "output_tokens": 50}}


class Summary(unittest.TestCase):
    def test_contaminated_left_out_and_letters_shown(self) -> None:
        rows = [row("t1", "without", "correct"), row("t1", "without", "contaminated", True),
                row("t1", "with", "correct", True), row("t1", "with", "wrong", True)]
        text = answer_run.summarize(rows, ["without", "with"], 2)
        self.assertIn("without  1/1 correct; per trial $0.020, per correct $0.020, 4.0 tool calls, "
                      "4.0 KB read, 20 s; tool used in 1;", text)
        self.assertIn("with     1/2 correct; per trial $0.020, per correct $0.040, 4.0 tool calls, "
                      "4.0 KB read, 20 s; tool used in 2;", text)
        # one surviving trial cannot fill k=2 for `without`: no pass@k, and the summary says why
        self.assertIn("$0.02 total (1 task(s) short of 2 trials left out of pass@k)", text)
        self.assertIn("pass@2 1.00, pass^2 0.00", text)  # `with`: one of two correct
        self.assertIn("paired: 0 of 1 task(s) differ in correct trials", text)
        self.assertIn("t1".ljust(38) + "cx".ljust(10) + "cw".ljust(10), text)

    def test_controls_reported_apart_and_differences_named(self) -> None:
        rows = [row("hard", "without", "wrong"), row("hard", "with", "correct", True),
                row("easy", "without", "correct", control=True),
                row("easy", "with", "correct", True, control=True)]
        text = answer_run.summarize(rows, ["without", "with"], 1)
        sep, ctl = text.index("separators:"), text.index("controls:")
        self.assertIn("without  0/1 correct", text[sep:ctl])
        self.assertIn("without  1/1 correct", text[ctl:])
        self.assertIn("paired: 1 of 2 task(s) differ in correct trials: hard", text)
        self.assertIn("easy (control)", text)


class Refusals(unittest.TestCase):
    def run_main(self, *argv: str) -> tuple[int, str]:
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            try:
                code = answer_run.main([str(BATTERY), *argv])
            except SystemExit as exc:
                code = exc.code
        return code, err.getvalue()

    def test_unknown_arm_and_task(self) -> None:
        self.assertEqual(self.run_main("--arms", "with,bogus")[0], 2)
        code, err = self.run_main("--tasks", "no-such-task", "--dry-run")
        self.assertEqual(code, 2)
        self.assertIn("unknown task no-such-task", err)

    def test_dry_run_counts_trials(self) -> None:
        code, err = self.run_main("--tasks", "retry-delay", "--arms", "without,with,skill",
                                  "--trials", "2", "--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("6 trials (1 tasks x 3 arms x 2)", err)


if __name__ == "__main__":
    unittest.main()
