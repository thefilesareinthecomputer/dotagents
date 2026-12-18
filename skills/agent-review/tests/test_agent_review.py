#!/usr/bin/env python3
"""Tests for skills/agent-review/scripts/agent_review.py with a fake harness binary.
No model, no network. Run: python3 -m unittest discover -s skills/agent-review/tests -v
"""

import atexit
import importlib.util
import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid
from datetime import date
from pathlib import Path

from stage_fixture import local_copies

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "scripts" / "agent_review.py"
FAKE = HERE / "fake_harness.py"

# The fake CLIs (`#!/usr/bin/env python3`) and the station's git hooks start `python3` from PATH.
# A version-manager shim there costs about 0.2 s per start, which made this suite take minutes;
# the interpreter running the tests goes first, so every child starts it directly. Set for this
# module only and restored after it, so other modules in the same run keep their PATH.
_SAVED_PATH: list = []


def setUpModule():
    _SAVED_PATH.append(os.environ.get("PATH"))
    os.environ["PATH"] = os.path.dirname(sys.executable) + os.pathsep + os.environ.get("PATH", "")


def tearDownModule():
    saved = _SAVED_PATH.pop()
    if saved is None:
        os.environ.pop("PATH", None)
    else:
        os.environ["PATH"] = saved

# An invented term list, so the suite never depends on, or names, the station's own. It reaches
# the script only through its leading test flag; no environment variable moves the station list.
_TERMS_DIR = tempfile.mkdtemp(prefix="agent-review-terms-")
atexit.register(shutil.rmtree, _TERMS_DIR, True)
TERMS = Path(_TERMS_DIR) / "terms.txt"
TERMS.write_text("# invented\nzorbulate\n")
RUN = [sys.executable, str(SCRIPT), "--terms-file", str(TERMS)]

spec = importlib.util.spec_from_file_location("agent_review", SCRIPT)
ar = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ar)


def run_cli(args, env=None, timeout=None, **kw):
    """`run_cli([*RUN, ...], env=..., text=True, capture_output=True)`, run in this process.

    A CLI start costs an interpreter and the module's import on every case. main() runs here
    instead, with the case's environment, stdout and stderr captured, the per-process caches
    cleared, and no signal handlers installed in the test runner. The fake CLIs are still real
    processes, and TestProcessLifecycle keeps the real entry point. Anything that is not this
    script runs as a subprocess, as before."""
    if [str(a) for a in args[:2]] != [sys.executable, str(SCRIPT)]:
        return subprocess.run(args, env=env, timeout=timeout, **kw)
    import contextlib
    import io
    from unittest import mock
    ar._AGY_MODELS = ar._UNSET
    ar._WINDOWS.clear()
    ar._SHOWN.clear()
    ar.staging.TERMS_FILE_ARG = None
    out, err = io.StringIO(), io.StringIO()
    with mock.patch.dict(os.environ, env if env is not None else os.environ, clear=True), \
            mock.patch.object(ar.procguard, "install_signal_handlers", lambda: None), \
            local_copies(ar.staging, TERMS), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = ar.main([str(a) for a in args[2:]])
        except SystemExit as exc:   # argparse's usage errors
            code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 2)
    return subprocess.CompletedProcess(args, code, out.getvalue(), err.getvalue())


HELD_AFTER_BLOCK_S = 0.6


def release_once_blocked(held_fd: int):
    """A patch for `fcntl.flock` while an in-process run executes: the first time the run finds
    the lock held, a thread lets it wait HELD_AFTER_BLOCK_S more, then closes `held_fd`, which
    releases the lock. The wait is measured from the moment the run is blocked, so a slow start
    cannot make it pass without waiting, and no fixed head start is slept."""
    from unittest import mock
    blocked = threading.Event()
    real = ar.fcntl.flock

    def watching(fd, op):
        try:
            return real(fd, op)
        except OSError:
            blocked.set()
            raise

    def release():
        blocked.wait(30)
        time.sleep(HELD_AFTER_BLOCK_S)
        os.close(held_fd)

    threading.Thread(target=release, daemon=True).start()
    return mock.patch.object(ar.fcntl, "flock", watching)


class TestResolve(unittest.TestCase):
    def test_defaults_per_harness_with_effort_high(self):
        for harness, model in (("claude", "claude-fable-5-2"), ("codex", "gpt-6-astra"),
                               ("cursor", "grok-4.7"), ("antigravity", "gemini-4-carbon")):
            cfg = ar.resolve(harness, None, None)
            self.assertEqual((cfg["model"], cfg["effort"]), (model, "high"), harness)


class TestLiveModelLists(unittest.TestCase):
    def test_codex_listing_keeps_picker_order_and_drops_hidden(self):
        out = json.dumps({"models": [
            {"slug": "m-three", "priority": 3, "visibility": "list"},
            {"slug": "m-hidden", "priority": 2, "visibility": "hide"},
            {"slug": "m-one", "priority": 1, "visibility": "list"}]})
        self.assertEqual(ar.parse_codex_models(out), ["m-one", "m-three"])

    def test_codex_listing_drops_unsafe_names_and_odd_priorities(self):
        out = json.dumps({"models": [{"slug": "bad\x1b[2J", "priority": 1},
                                     {"slug": "m-b", "priority": "x"}, {"slug": "m-a", "priority": 2}]})
        self.assertEqual(ar.parse_codex_models(out), ["m-a", "m-b"])
        with self.assertRaises((TypeError, AttributeError, ValueError)):
            ar.parse_codex_models("3")

    def test_cursor_listing_reads_slug_lines_only(self):
        out = "Available models\n\nauto - Auto\nmodel-a-high - Model A High\nnot a row\n"
        self.assertEqual(ar.parse_cursor_models(out), ["auto", "model-a-high"])

    def test_claude_ids_first_mention_first_without_repeats(self):
        html = "<td>claude-opus-5-5</td> x claude-fable-5-2 y claude-opus-5-5 z claude-haiku-4-5-20251001"
        self.assertEqual(ar.parse_claude_ids(html),
                         ["claude-opus-5-5", "claude-fable-5-2", "claude-haiku-4-5-20251001"])

    def test_pin_status(self):
        live = ["grok-9-high", "grok-9-high-fast", "model-x"]
        self.assertEqual(ar.pin_status("model-x", live), "listed")
        self.assertEqual(ar.pin_status("grok-9-fast", live), "listed with a level")
        self.assertEqual(ar.pin_status("model-y", live), "NOT listed")
        self.assertEqual(ar.pin_status("model-x", None), "unknown")

    def test_claude_needs_docs_flag_and_never_fetches_without_it(self):
        live, why = ar.live_models("claude", docs=False)
        self.assertIsNone(live)
        self.assertIn("--docs", why)


class TestAgyModelChoice(unittest.TestCase):
    """The Antigravity CLI lists only level-suffixed slugs and refuses a name it does not list; two panels lost the
    member to a stale pin before the slug was checked against the list. The choice is made from the live list."""
    LISTING = ["gemini-4-carbon-medium", "gemini-4-carbon-high", "gemini-4-carbon-low", "gemini-3.8-flash-high",
               "gemini-3.8-flash-low", "claude-opus-5-5-high"]

    def test_a_listed_slug_is_used_as_given(self):
        self.assertEqual(ar.pick_agy_model("gemini-4-carbon-high", None, self.LISTING), ("gemini-4-carbon-high", None))
        self.assertEqual(ar.pick_agy_model("gemini-4-carbon", "low", self.LISTING), ("gemini-4-carbon-low", None))

    def test_a_missing_level_falls_to_the_nearest_listed_level_and_says_so(self):
        slug, note = ar.pick_agy_model("gemini-4-carbon", "xhigh", self.LISTING)
        self.assertEqual(slug, "gemini-4-carbon-high")
        self.assertIn("xhigh", note)
        slug, note = ar.pick_agy_model("gemini-3.8-flash", "medium", self.LISTING)
        self.assertEqual(slug, "gemini-3.8-flash-low", "the nearest lower level first, the next level up only when nothing lower is listed")
        slug, note = ar.pick_agy_model("gemini-3.8-flash", "low", ["gemini-3.8-flash-high"])
        self.assertEqual(slug, "gemini-3.8-flash-high")

    def test_a_stale_pin_moves_to_the_same_family_at_the_same_level(self):
        slug, note = ar.pick_agy_model("gemini-3.1-pro", "high", self.LISTING)
        self.assertEqual(slug, "gemini-4-carbon-high", "the first gemini entry in the CLI's own order")
        self.assertIn("gemini-3.1-pro", note)
        slug, note = ar.pick_agy_model("gemini-3.1-pro-low", None, self.LISTING)
        self.assertEqual(slug, "gemini-4-carbon-low")

    def test_no_model_of_that_family_is_a_refusal_naming_the_list(self):
        with self.assertRaises(ar.ReviewError) as cm:
            ar.pick_agy_model("mistral-9", "high", self.LISTING)
        self.assertIn("gemini-4-carbon-high", str(cm.exception))
        with self.assertRaises(ar.ReviewError):
            ar.pick_agy_model("gemini-4-carbon", "high", [])

    def test_the_listing_is_parsed_from_the_clis_output(self):
        out = "Fetching available models...\ngemini-4-carbon-high\tGemini 4 Carbon (High)\nclaude-opus-5-5-low\tClaude Opus 5.5 (Low)\n\n"
        self.assertEqual(ar.parse_agy_models(out), ["gemini-4-carbon-high", "claude-opus-5-5-low"])
        self.assertEqual(ar.parse_agy_models(""), [])

    def test_level_in_the_model_name_drops_the_effort(self):
        self.assertIsNone(ar.resolve("cursor", "grok-4.7-xhigh", "low")["effort"])
        self.assertIsNone(ar.resolve("antigravity", "gemini-3.1-pro-high", None)["effort"])
        self.assertIsNone(ar.resolve("cursor", "grok-4.7-high-fast", None)["effort"])
        self.assertEqual(ar.resolve("codex", "gpt-6-astra", "ultra")["effort"], "ultra")

    def test_bad_harness_effort_and_model_are_refused(self):
        with self.assertRaises(ar.ReviewError):
            ar.resolve("gemini", None, None)
        with self.assertRaises(ar.ReviewError):
            ar.resolve("claude", None, "ultra now")
        with self.assertRaises(ar.ReviewError):
            ar.resolve("codex", "gpt 6", None)

    def test_ollama_takes_cloud_tags_only_and_only_behind_the_gate(self):
        cfg = ar.resolve("ollama", "glm-5.3-flash:cloud", None, allow_cloud=True)
        self.assertEqual((cfg["model"], cfg["effort"], cfg["runner"]), ("glm-5.3-flash:cloud", "high", "ollama"))
        with self.assertRaisesRegex(ar.ReviewError, "allow-cloud"):
            ar.resolve("ollama", "glm-5.3-flash:cloud", None)
        with self.assertRaisesRegex(ar.ReviewError, "cloud tags only"):
            ar.resolve("ollama", "qwen3.5:4b", None, allow_cloud=True)
        with self.assertRaisesRegex(ar.ReviewError, "no default model"):
            ar.resolve("ollama", None, None, allow_cloud=True)
        with self.assertRaisesRegex(ar.ReviewError, "effort"):
            ar.resolve("ollama", "glm-5.3-flash:cloud", "ultra", allow_cloud=True)

    def test_think_setting_follows_the_tag_map(self):
        glm = {"thinking": {"values": ["low", "high", "max"], "default": "max"}}
        deepseek = {"thinking": {"values": [False, "low", "high", "max"], "default": "high"}}
        kimi = {"thinking": {"values": [False, True], "default": True}}
        mistral = {}
        self.assertEqual(ar.think_setting("high", glm, "glm"), "high")
        self.assertEqual(ar.think_setting("xhigh", glm, "glm"), "high")      # nearest listed level below
        self.assertEqual(ar.think_setting("medium", glm, "glm"), "low")
        self.assertEqual(ar.think_setting("max", deepseek, "ds"), "max")
        self.assertIs(ar.think_setting("off", deepseek, "ds"), False)
        self.assertIs(ar.think_setting("off", kimi, "kimi"), False)
        self.assertIs(ar.think_setting("high", kimi, "kimi"), True)
        self.assertIs(ar.think_setting("high", mistral, "mistral"), True)
        self.assertIs(ar.think_setting("off", mistral, "mistral"), False)
        with self.assertRaisesRegex(ar.ReviewError, "cannot turn thinking off"):
            ar.think_setting("off", glm, "glm")

    def test_an_unlisted_think_level_is_reported_once(self):
        import contextlib, io
        from unittest import mock
        glm = {"thinking": {"values": ["low", "high", "max"], "default": "max"}}
        with mock.patch.object(ar, "_THINK_NOTED", set()):
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(ar.think_setting("high", glm, "glm"), "high")        # listed: no note
                self.assertEqual(ar.think_setting("medium", glm, "glm"), "low")
                self.assertEqual(ar.think_setting("medium", glm, "glm"), "low")       # same pair: no second note
                self.assertIs(ar.think_setting("high", {}, "mistral"), True)
                # off sent as false is the exact mapping, not a substitution: no note
                self.assertIs(ar.think_setting("off", {"thinking": {"values": [False, "low"]}}, "ds"), False)
                self.assertIs(ar.think_setting("off", {}, "mistral"), False)
        self.assertEqual(err.getvalue().splitlines(), [
            "agent-review: glm does not list think level 'medium'; sent 'low' (listed: low, high, max)",
            "agent-review: mistral does not list think level 'high'; sent thinking on "
            "(listed: none, thinking is on or off only)"])

    def test_ollama_host_must_be_loopback_http(self):
        from unittest import mock
        with mock.patch.dict(os.environ, {"OLLAMA_HOST": "127.0.0.1:12345"}):
            self.assertEqual(ar.ollama_base(), "http://127.0.0.1:12345")
        with mock.patch.dict(os.environ, {"OLLAMA_HOST": "http://localhost"}):
            self.assertEqual(ar.ollama_base(), "http://localhost:11434")
        for bad in ("10.0.0.5:11434", "http://0.0.0.0:11434", "https://127.0.0.1:11434", "http://ollama.example:11434"):
            with mock.patch.dict(os.environ, {"OLLAMA_HOST": bad}):
                with self.assertRaisesRegex(ar.ReviewError, "loopback"):
                    ar.ollama_base()


class TestCursorSlug(unittest.TestCase):
    def test_fast_suffix_follows_the_level(self):
        self.assertEqual(ar.cursor_slug({"model": "grok-4.7-fast", "effort": "high"}), "grok-4.7-high-fast")
        self.assertEqual(ar.cursor_slug({"model": "grok-4.7", "effort": "high"}), "grok-4.7-high")
        self.assertEqual(ar.cursor_slug({"model": "grok-4.7-high-fast", "effort": None}), "grok-4.7-high-fast")
        self.assertEqual(ar.cursor_slug({"model": "cursor-grok-4.6-fast", "effort": "medium"}), "cursor-grok-4.6-medium-fast")

    def test_resolve_keeps_the_effort_beside_a_fast_base_slug(self):
        cfg = ar.resolve("cursor", "grok-4.7-fast", "xhigh")
        self.assertEqual((cfg["model"], cfg["effort"]), ("grok-4.7-fast", "xhigh"))
        cfg = ar.resolve("cursor", "grok-4.7-high-fast", "xhigh")       # names its level: the effort is dropped
        self.assertEqual((cfg["model"], cfg["effort"]), ("grok-4.7-high-fast", None))


class TestRender(unittest.TestCase):
    def test_a_placeholder_inside_an_inserted_value_is_not_expanded(self):
        # A member's answer quoted into the next brief may contain a template token; it
        # stays as written instead of pulling in another field.
        out = ar.render("Q: {{QUESTION}}\nR: {{REVIEWS}}", QUESTION="what is {{REVIEWS}}?", REVIEWS="the reviews")
        self.assertEqual(out, "Q: what is {{REVIEWS}}?\nR: the reviews")

    def test_unknown_placeholders_are_left_alone_and_fields_may_repeat(self):
        out = ar.render("{{A}} {{A}} {{B}} {{NOPE}}", A="x", B="y")
        self.assertEqual(out, "x x y {{NOPE}}")


class TestInputEnd(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="agent-review-test-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        (self.tmp / "stage").mkdir()
        (self.tmp / "stage" / "a.py").write_text("x = 1\n")
        self.brief = self.tmp / "brief.md"
        self.brief.write_text("Is x right?\n")

    def test_the_check_is_the_last_text_with_a_fresh_nonce_per_call(self):
        p1, m1 = ar.build_prompt(self.brief, self.tmp / "stage", None, "m")
        p2, m2 = ar.build_prompt(self.brief, self.tmp / "stage", None, "m")
        self.assertRegex(m1["input_end"], r"^[0-9a-f]{16}$")
        self.assertNotEqual(m1["input_end"], m2["input_end"])
        self.assertIn("including any required JSON block", p1)
        self.assertEqual(p1.rstrip().splitlines()[-1].count(f"INPUT-END-{m1['input_end']}"), 1)
        self.assertTrue(p1.rstrip().endswith("is removed before your answer is used."))

    def test_the_ready_check_can_opt_out(self):
        prompt, meta = ar.build_prompt(self.brief, self.tmp / "stage", None, "m", end_check=False)
        self.assertNotIn("input_end", meta)
        self.assertNotIn("INPUT-END", prompt)

    def test_confirm_strips_only_a_matching_last_non_empty_line(self):
        self.assertEqual(ar.confirm_input_end("answer\n\nINPUT-END-abc\n\n", "abc"), ("answer", True))
        self.assertEqual(ar.confirm_input_end("INPUT-END-abc\nanswer", "abc"), ("INPUT-END-abc\nanswer", False))
        self.assertEqual(ar.confirm_input_end("answer\nINPUT-END-zzz", "abc"), ("answer\nINPUT-END-zzz", False))


class TestWindowsAndRouting(unittest.TestCase):
    # The shape of the real page (2026-11-29) with invented models: a comparison table of ids and
    # one window per id, then an "All models" table of display names and window figures.
    PAGE = ("<table><tr><th>Claude API ID</th><td>claude-opus-9-1</td><td>claude-sonnet-9-0-20990101</td></tr>"
            "<tr><th>Capabilities</th><td>x</td><td>y</td></tr>"
            "<tr><th>Context window</th><td>1M tokens</td><td>200K tokens</td></tr></table>"
            "<table><tr><th>Name</th><th>Context window</th></tr>"
            "<tr><td>Claude Opus 9.1</td><td>1M</td><td>tokens</td></tr>"
            "<tr><td>Claude Haiku 9.0</td><td>see notes</td></tr></table><p>claude-haiku-9-0</p>")

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="agent-review-test-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        (self.tmp / "stage").mkdir()
        (self.tmp / "stage" / "a.py").write_text("x = 1\n")
        self.brief = self.tmp / "brief.md"
        self.brief.write_text("Is x right?\n")
        (self.tmp / "work").mkdir()
        saved = dict(ar._WINDOWS)
        self.addCleanup(lambda: (ar._WINDOWS.clear(), ar._WINDOWS.update(saved)))
        ar._WINDOWS.clear()

    def test_provider_comes_from_the_model_name(self):
        for model, want in (("claude-fable-5-2", "claude"), ("gpt-6-astra", "gpt"), ("gemini-4-carbon-high", "gemini"),
                            ("grok-4.7-fast", "grok"), ("glm-5.3-flash:cloud", "glm"), ("deepseek-v4.1-flash:cloud", "deepseek"),
                            ("mistral-large-4:cloud", "mistral"), ("kimi-k3:cloud", "kimi"), ("llama-9", "unknown"), (None, "unknown")):
            self.assertEqual(ar.provider_of(model), want, model)

    def test_claude_page_parser_reads_one_figure_per_model_and_skips_models_without_one(self):
        got = ar.parse_claude_windows(self.PAGE)
        self.assertEqual(got, {"claude-opus-9-1": 1_000_000, "claude-sonnet-9-0-20990101": 200_000})
        # the two tables disagreeing on a model leaves it unknown rather than picking one
        clash = self.PAGE.replace("<td>Claude Opus 9.1</td><td>1M</td>", "<td>Claude Opus 9.1</td><td>200K</td>")
        self.assertNotIn("claude-opus-9-1", ar.parse_claude_windows(clash))
        # a display name whose id the page never names is not mapped
        orphan = "<table><tr><td>Claude Opus 9.7</td><td>1M</td><td>tokens</td></tr></table>"
        self.assertEqual(ar.parse_claude_windows(orphan), {})

    def test_codex_listing_parser_keeps_whole_number_windows_only(self):
        out = json.dumps({"models": [{"slug": "m-a", "context_window": 272000}, {"slug": "m-b", "context_window": "big"},
                                     {"slug": "m-c"}, {"slug": "m-d", "context_window": True}]})
        self.assertEqual(ar.parse_codex_windows(out), {"m-a": 272000})

    def test_sources_in_order_then_unknown_and_never_a_stand_in(self):
        ar._WINDOWS["codex_out"] = json.dumps({"models": [{"slug": "gpt-x", "context_window": 123_456}]})
        ar._WINDOWS["claude_page"] = (self.PAGE, "")
        got = ar.settle_window(ar.resolve("codex", "gpt-x", None))
        self.assertEqual((got["window"], got["window_source"]), (123_456, "codex debug models"))
        # the harness's own report outranks the seat's figure
        got = ar.settle_window(ar.resolve("codex", "gpt-x", None, window=9_999))
        self.assertEqual(got["window"], 123_456)
        got = ar.settle_window(ar.resolve("claude", "claude-sonnet-9-0", None))      # undated name, dated page id
        self.assertEqual((got["window"], got["window_source"]), (200_000, ar.CLAUDE_MODELS_URL))
        got = ar.settle_window(ar.resolve("claude", "claude-haiku-9-0", None, window=77_000))
        self.assertEqual((got["window"], got["window_source"]), (77_000, "seats file"))
        got = ar.settle_window(ar.resolve("cursor", "grok-4.7", None))
        self.assertEqual((got["window"], got["window_source"]), (None, "unknown"))
        self.assertTrue(all("window" not in row for row in ar.HARNESSES.values()))
        with self.assertRaises(ar.ReviewError):
            ar.resolve("cursor", "grok-4.7", None, window=0)

    def test_a_failed_page_fetch_is_not_an_error_and_is_kept(self):
        ar._WINDOWS["claude_page"] = (None, "offline")
        got = ar.settle_window(ar.resolve("claude", "claude-opus-9-1", None))
        self.assertEqual((got["window"], got["window_source"]), (None, "unknown"))

    def test_two_seats_on_one_harness_get_their_own_complete_sandbox_profiles(self):
        # The conference runs every seat in parallel in one work folder; carbon and neon both run
        # on antigravity. Each seat's profile is its own file, written whole before it is read.
        work = Path(tempfile.mkdtemp(prefix="sb-race-"))
        self.addCleanup(shutil.rmtree, work, True)
        cwds = [work / "cwd-carbon", work / "cwd-neon"]
        for d in cwds:
            d.mkdir()
        got, errors = {}, []

        def write(cwd):
            try:
                for _ in range(50):
                    got[cwd.name] = ar.write_sandbox_profile(work, "antigravity", cwd)
            except Exception as exc:   # surfaced below; a thread's exception is otherwise lost
                errors.append(exc)

        threads = [threading.Thread(target=write, args=(d,)) for d in cwds]
        for t in threads:
            t.start()
        for t in threads:
            t.join(10)
        self.assertEqual(errors, [])
        self.assertEqual({p.name for p in got.values()}, {"sandbox-cwd-carbon.sb", "sandbox-cwd-neon.sb"})
        for d in cwds:
            text = (work / f"sandbox-{d.name}.sb").read_text()
            self.assertTrue(text.startswith("(version 1)\n") and text.endswith("\n"))
            self.assertIn(f'(allow file-write* (subpath "{d.resolve()}"))', text)
        self.assertEqual(sorted(p.name for p in work.glob(".sandbox-*")), [], "no temp file is left behind")

    def test_remote_error_text_is_one_capped_line_without_control_characters(self):
        got = ar.one_line("HTTP 500\x1b[31m red\r\nnext\tline" + "x" * 500)
        self.assertNotRegex(got, r"[\x00-\x1f\x7f]")
        self.assertTrue(got.startswith("HTTP 500 [31m red next line"))
        self.assertEqual(len(got), 200)
        self.assertTrue(got.endswith("..."))
        self.assertEqual(ar.one_line("short"), "short")

    def test_an_unknown_window_always_says_why_and_what_to_do(self):
        ar._WINDOWS["claude_page"] = (None, "HTTP Error 302: redirect refused")
        got = ar.settle_window(ar.resolve("claude", "claude-opus-9-1", None))
        self.assertIn("HTTP Error 302", got["window_why"])
        self.assertIn(ar.CLAUDE_MODELS_URL, got["window_why"])
        self.assertIn("`window`", got["window_why"])
        ar._WINDOWS["claude_page"] = ("claude-opus-9-1 has a 1M token context window", "")
        ar._WINDOWS.pop("claude", None)
        got = ar.settle_window(ar.resolve("claude", "claude-nonesuch-1", None))   # page read, model absent
        self.assertIn("claude-nonesuch-1", got["window_why"])
        got = ar.settle_window(ar.resolve("cursor", "grok-4.7", None))
        self.assertIn("reports no context window", got["window_why"])
        self.assertIn("`window`", got["window_why"])
        self.assertIn("HTTP Error 302", ar.window_text({"window": None, "window_why": "HTTP Error 302: x"}))
        got = ar.settle_window(ar.resolve("cursor", "grok-4.7", None, window=256_000))
        self.assertEqual((got["window"], got["window_why"]), (256_000, ""))

    def _routed(self, **row):
        cfg = dict(ar.resolve("claude", "claude-opus-9-1", None), **row)
        return ar.routed_prompt(cfg, self.brief, self.tmp / "stage", self.tmp / "work")

    def test_a_row_that_reads_files_sends_a_long_prompt_as_prompt_md(self):
        prompt, meta, cwd = self._routed(inline_limit=50, reads_files=True)
        self.assertEqual(prompt, ar.READ_PROMPT)
        self.assertEqual(meta["prompt_via"], "file")
        held = (cwd / ar.PROMPT_FILE).read_text()
        self.assertIn("x = 1", held)
        self.assertIn("INPUT-END-" + meta["input_end"], held.rstrip().splitlines()[-1])   # the check ends the file

    def test_a_row_that_cannot_read_files_refuses_a_long_prompt_before_any_call(self):
        with self.assertRaises(ar.ReviewError) as caught:
            self._routed(inline_limit=50, reads_files=False)
        self.assertIn("cannot read a prompt file", str(caught.exception))
        self.assertFalse((self.tmp / "work" / "cwd-claude" / ar.PROMPT_FILE).exists())

    def test_a_prompt_under_the_limit_or_a_row_with_none_goes_inline(self):
        for row in ({"inline_limit": 10_000_000, "reads_files": True}, {"inline_limit": None, "reads_files": False}):
            prompt, meta, _ = self._routed(**row)
            self.assertIn("Is x right?", prompt)
            self.assertNotIn("prompt_via", meta)


class TestOllamaStreamTiming(unittest.TestCase):
    """The daemon is silent while a model reads a large prompt, so the wait for the first byte is
    bounded by the call's deadline, not the idle limit; once bytes flow, a stall still fails at the
    idle limit. In-process against a loopback fake daemon, with the idle limit cut to 0.3 s."""

    IDLE = 0.3

    @classmethod
    def setUpClass(cls):
        import http.server

        def chunk(text, done=False):
            return (json.dumps({"message": {"content": text}, "done": done}) + "\n").encode()

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length", 0)))
                mode = json.loads(self.headers.get("X-Mode", '"normal"'))
                try:
                    if mode == "slow_start":
                        time.sleep(cls.IDLE * 3)    # prompt reading, longer than the idle limit
                    elif mode == "never":
                        time.sleep(5)
                    self.send_response(200)
                    self.send_header("Content-Type", "application/x-ndjson")
                    self.end_headers()
                    self.wfile.write(chunk("first "))
                    self.wfile.flush()
                    if mode == "unread":    # a field the reader does not take, as a new model might send
                        self.wfile.write((json.dumps({"message": {"reasoning": "hidden"}, "done": False})
                                          + "\n").encode())
                    if mode == "stall":
                        time.sleep(cls.IDLE * 3)    # silent mid-answer, past the idle limit
                    self.wfile.write(chunk("last", done=True))
                    self.wfile.flush()
                except OSError:
                    pass                            # the client gave up; nothing to answer

        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.server.daemon_threads = True
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.host = f"127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def chat(self, mode, budget):
        from unittest import mock
        real_request = ar.urllib.request.Request

        def with_mode(*args, **kw):
            req = real_request(*args, **kw)
            req.add_header("X-Mode", json.dumps(mode))
            return req

        with mock.patch.dict(os.environ, {"OLLAMA_HOST": self.host}), \
                mock.patch.object(ar, "OLLAMA_IDLE_S", self.IDLE), \
                mock.patch.object(ar.urllib.request, "Request", with_mode):
            return ar.ollama_chat_stream({"model": "m"}, time.monotonic() + budget)

    def test_calls_to_one_model_take_turns_and_other_models_do_not_wait(self):
        from unittest import mock
        state = Path(tempfile.mkdtemp(prefix="turns-"))
        self.addCleanup(shutil.rmtree, state, True)
        with mock.patch.dict(os.environ, {"AGENT_REVIEW_STATE": str(state)}), \
                mock.patch.object(ar, "TURN_POLL_S", 0.02):
            with ar.ollama_turn("glm-5.3-flash:cloud", 5):
                with ar.ollama_turn("kimi-k3.1-pro:cloud", 0.1) as other:   # another model: no wait
                    self.assertLess(other.waited, 0.1)
                with self.assertRaises(ar.ReviewError) as cm:                 # the same model: waits, then refuses
                    with ar.ollama_turn("glm-5.3-flash:cloud", 0.2):
                        pass
                self.assertIn("the turn for Ollama model glm-5.3-flash:cloud", str(cm.exception))
                self.assertIn("retry once it finishes", str(cm.exception))
                self.assertNotIn("--timeout", str(cm.exception))      # a longer timeout would not shorten the wait
            with ar.ollama_turn("glm-5.3-flash:cloud", 0.1) as again:         # released: straight through
                self.assertLess(again.waited, 0.1)

    def test_the_turn_wait_covers_every_call_queued_ahead(self):
        self.assertEqual(ar.turn_wait({}, 600), 600)                     # a lone call waits one timeout
        self.assertEqual(ar.turn_wait({"turn_calls": 3}, 600), 1800)     # the third topic waits for two
        self.assertEqual(ar.turn_wait({"turn_calls": 0}, 600), 600)

    def test_a_message_field_the_reader_does_not_take_is_recorded(self):
        got = self.chat("unread", budget=5)
        self.assertEqual(got["message"]["content"], "first last")
        self.assertEqual(got["unread_fields"], ["reasoning"])
        self.assertEqual(self.chat("normal", budget=5)["unread_fields"], [])

    def test_a_first_byte_later_than_the_idle_limit_still_succeeds(self):
        got = self.chat("slow_start", budget=5)
        self.assertEqual(got["message"]["content"], "first last")

    def test_a_stall_after_the_first_byte_fails_at_the_idle_limit(self):
        started = time.monotonic()
        with self.assertRaises(ar.ReviewError) as cm:
            self.chat("stall", budget=5)
        self.assertIn("mid-answer", str(cm.exception))
        self.assertEqual(cm.exception.kind, "timeout")
        self.assertEqual(cm.exception.partial["content"], "first ", "what arrived travels with the error")
        self.assertLess(time.monotonic() - started, self.IDLE * 3, "it failed at the idle limit, not later")

    def test_no_first_byte_before_the_deadline_names_the_cause_and_the_fix(self):
        with self.assertRaises(ar.ReviewError) as cm:
            self.chat("never", budget=0.5)
        self.assertIn("never started answering", str(cm.exception))
        self.assertIn("--timeout", str(cm.exception))


class TestPageFetchAndParse(unittest.TestCase):
    """The Anthropic models page is read from the network: no redirect, no proxy, one total deadline and
    a byte cap on the fetch, a linear parser, and a window only in a sane range."""

    @classmethod
    def setUpClass(cls):
        import http.server

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path == "/redirect":
                    self.send_response(302)
                    self.send_header("Location", "/ok")
                    self.end_headers()
                elif self.path == "/slow":
                    self.send_response(200)
                    self.end_headers()
                    try:
                        for _ in range(40):
                            self.wfile.write(b"x")
                            self.wfile.flush()
                            time.sleep(0.1)
                    except OSError:
                        pass
                else:
                    body = b"y" * 5000 if self.path == "/big" else b"<p>hello</p>"
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_a_page_is_read_whole(self):
        self.assertEqual(ar.fetch_page(self.base + "/ok"), ("<p>hello</p>", ""))

    def test_a_redirect_is_refused_as_the_page_being_unavailable(self):
        page, why = ar.fetch_page(self.base + "/redirect")
        self.assertIsNone(page)
        self.assertIn("redirect", why)

    def test_an_answer_from_another_address_is_refused(self):
        from unittest import mock
        resp = mock.MagicMock()
        resp.__enter__.return_value = resp
        resp.geturl.return_value = "https://other.example/page"
        opener = mock.MagicMock()
        opener.open.return_value = resp
        with mock.patch.object(ar.urllib.request, "build_opener", return_value=opener):
            page, why = ar.fetch_page("https://docs.example/page")
        self.assertIsNone(page)
        self.assertIn("other.example", why)
        resp.read1.assert_not_called()

    def test_a_page_over_the_byte_cap_is_unavailable(self):
        page, why = ar.fetch_page(self.base + "/big", max_bytes=1000)
        self.assertIsNone(page)
        self.assertIn("over 1000 bytes", why)

    def test_a_server_that_dribbles_bytes_hits_the_total_deadline(self):
        start = time.monotonic()
        page, why = ar.fetch_page(self.base + "/slow", deadline_s=1)
        self.assertIsNone(page)
        self.assertIn("within 1 s", why)
        self.assertLess(time.monotonic() - start, 3)

    def test_an_unreachable_address_is_unavailable_not_an_error(self):
        page, why = ar.fetch_page("http://127.0.0.1:9/none", deadline_s=2)
        self.assertIsNone(page)
        self.assertTrue(why)

    def test_the_fetch_ignores_a_proxy_from_the_environment(self):
        from unittest import mock
        with mock.patch.dict(os.environ, {"http_proxy": "http://127.0.0.1:9", "HTTP_PROXY": "http://127.0.0.1:9"}):
            self.assertEqual(ar.fetch_page(self.base + "/ok")[0], "<p>hello</p>")

    def test_a_hostile_page_parses_in_well_under_a_second(self):
        def parse_s(page: str) -> float:
            # this process's CPU time, not wall time: other work on the machine does not count
            start = time.process_time()
            ar._page_cells(page)
            ar.parse_claude_windows(page)
            return time.process_time() - start

        for page in ("<script " * 40000, "<!--" * 100000, "<a " * 100000 + ">", "<a x='>" * 100000, "&#" * 200000):
            # the best of three, and only when the first is slow
            took = parse_s(page)
            if took >= 1.0:
                took = min(took, parse_s(page), parse_s(page))
            self.assertLess(took, 1.0, page[:12])

    def test_cells_skip_script_and_style_and_split_at_tags(self):
        page = "<style>b{}</style><td>Claude API ID</td><script>var x = 'claude-fake-1-1';</script><td> a  b </td>tail"
        self.assertEqual(ar._page_cells(page), ["Claude API ID", "a b", "tail"])

    def test_a_window_outside_the_sane_range_is_unknown(self):
        self.assertEqual((ar._tokens("999", None), ar._tokens("1,000", None)), (None, 1000))
        self.assertEqual((ar._tokens("100", "M"), ar._tokens("101", "M")), (100_000_000, None))
        self.assertIsNone(ar._tokens("9" * 400, None))
        page = TestWindowsAndRouting.PAGE.replace("1M tokens", "500M tokens").replace("<td>1M</td>", "<td>500M</td>")
        self.assertNotIn("claude-opus-9-1", ar.parse_claude_windows(page))
        out = json.dumps({"models": [{"slug": "m-lo", "context_window": 999}, {"slug": "m-ok", "context_window": 1000},
                                     {"slug": "m-top", "context_window": 100_000_000},
                                     {"slug": "m-hi", "context_window": 100_000_001}]})
        self.assertEqual(ar.parse_codex_windows(out), {"m-ok": 1000, "m-top": 100_000_000})


class TestEffortLevels(unittest.TestCase):
    """Effort levels are per model, from the harness's own listing, and unknown where it lists none."""
    CURSOR = ["grok-4.7-low", "grok-4.7-high", "grok-4.7-low-fast", "grok-4.7-high-fast", "composer-2"]
    AGY = ["gemini-4-carbon-low", "gemini-4-carbon-medium", "gemini-4-carbon-high", "gemini-3.8-flash-low"]

    def setUp(self):
        saved = dict(ar._WINDOWS)
        self.addCleanup(lambda: (ar._WINDOWS.clear(), ar._WINDOWS.update(saved)))
        ar._WINDOWS.clear()
        saved_agy = ar._AGY_MODELS
        self.addCleanup(lambda: setattr(ar, "_AGY_MODELS", saved_agy))

    def test_no_row_states_levels(self):
        self.assertTrue(all("levels" not in row for row in ar.HARNESSES.values()))

    def test_codex_levels_come_from_the_models_own_row(self):
        out = json.dumps({"models": [
            {"slug": "m-a", "supported_reasoning_levels": [{"effort": "low"}, {"effort": "high"}, {"effort": "ultra"}]},
            {"slug": "m-b", "supported_reasoning_levels": ["medium"]},
            {"slug": "m-c", "supported_reasoning_levels": []},
            {"slug": "m-d"}]})
        self.assertEqual(ar.parse_codex_levels(out), {"m-a": ["low", "high", "ultra"], "m-b": ["medium"], "m-c": []})
        ar._WINDOWS["codex_out"] = out
        self.assertEqual(ar.level_info("codex", "m-a"), (["low", "high", "ultra"], "codex debug models"))
        self.assertEqual(ar.level_info("codex", "m-d"), (None, "unknown"))      # a row that states none
        self.assertEqual(ar.level_info("codex", "m-z"), (None, "unknown"))      # a model it does not list
        got = ar.settle_levels(ar.resolve("codex", "m-a", "ultra"))
        self.assertEqual((got["effort"], got["levels_source"]), ("ultra", "codex debug models"))
        with self.assertRaisesRegex(ar.ReviewError, "low, high, ultra.*codex debug models.*'max'"):
            ar.settle_levels(ar.resolve("codex", "m-a", "max"))
        self.assertIsNone(ar.settle_levels(ar.resolve("codex", "m-c", None))["effort"])    # lists none: the default is dropped
        with self.assertRaisesRegex(ar.ReviewError, "lists no effort levels"):
            ar.settle_levels(ar.resolve("codex", "m-c", "low"))
        self.assertEqual(ar.settle_levels(ar.resolve("codex", "m-d", "max"))["effort"], "max")   # unknown: passed through

    def test_a_codex_listing_that_cannot_be_read_leaves_the_levels_unknown(self):
        ar._WINDOWS["codex_out"] = "not json"
        self.assertEqual(ar.level_info("codex", "m-a"), (None, "unknown"))
        ar._WINDOWS["codex_out"] = None
        self.assertEqual(ar.level_info("codex", "m-a"), (None, "unknown"))

    def test_cursor_levels_are_the_suffixes_a_base_model_is_listed_with(self):
        self.assertEqual(ar.levels_from_listing(self.CURSOR, "grok-4.7"), ["low", "high"])
        self.assertEqual(ar.levels_from_listing(self.CURSOR, "grok-4.7-fast"), ["low", "high"])
        self.assertEqual(ar.levels_from_listing(self.CURSOR[:3], "grok-4.7-fast"), ["low"])
        ar._WINDOWS["cursor_models"] = self.CURSOR
        self.assertEqual(ar.level_info("cursor", "grok-4.7"), (["low", "high"], "agent models"))
        self.assertEqual(ar.level_info("cursor", "composer-2"), ([], "agent models"))
        self.assertEqual(ar.level_info("cursor", "other-1"), (None, "unknown"))
        self.assertEqual(ar.settle_levels(ar.resolve("cursor", "grok-4.7", "low"))["effort"], "low")
        with self.assertRaisesRegex(ar.ReviewError, "low, high.*agent models.*'max'"):
            ar.settle_levels(ar.resolve("cursor", "grok-4.7", "max"))
        self.assertIsNone(ar.settle_levels(ar.resolve("cursor", "composer-2", None))["effort"])
        with self.assertRaisesRegex(ar.ReviewError, "lists no effort levels"):
            ar.settle_levels(ar.resolve("cursor", "composer-2", "high"))
        self.assertEqual(ar.settle_levels(ar.resolve("cursor", "other-1", "max"))["effort"], "max")

    def test_a_cursor_listing_that_fails_leaves_the_levels_unknown(self):
        ar._WINDOWS["cursor_models"] = None
        got = ar.settle_levels(ar.resolve("cursor", "grok-4.7", "max"))
        self.assertEqual((got["effort"], got["levels"], got["levels_source"]), ("max", None, "unknown"))

    def test_agy_levels_are_derived_from_its_listing_and_a_missing_one_is_substituted_later(self):
        ar._AGY_MODELS = self.AGY
        self.assertEqual(ar.level_info("antigravity", "gemini-4-carbon"), (["low", "medium", "high"], "agy models"))
        got = ar.settle_levels(ar.resolve("antigravity", "gemini-4-carbon", "xhigh"))
        self.assertEqual((got["effort"], got["levels"]), ("xhigh", ["low", "medium", "high"]))   # pick_agy_model substitutes
        ar._AGY_MODELS = None
        self.assertEqual(ar.level_info("antigravity", "gemini-4-carbon"), (None, "unknown"))

    def test_claude_levels_are_unknown_and_the_effort_is_passed_through(self):
        self.assertEqual(ar.level_info("claude", "claude-fable-5-2"), (None, "unknown"))
        got = ar.settle_levels(ar.resolve("claude", None, "ultra"))
        self.assertEqual((got["effort"], got["levels"], got["levels_source"]), ("ultra", None, "unknown"))

    def test_ollama_levels_are_the_tags_listed_think_values(self):
        self.assertEqual(ar.ollama_levels({"thinking": {"values": ["low", "high", "max"]}}), ["low", "high", "max"])
        self.assertEqual(ar.ollama_levels({"thinking": {"values": [False, "low", "high"]}}), ["off", "low", "high"])
        self.assertEqual(ar.ollama_levels({"thinking": {"values": [False, True]}}), ["off"])
        self.assertEqual(ar.ollama_levels({}), ["off"])
        from unittest import mock
        ar._SHOWN.clear()   # /api/show is asked once per process; each case here is a fresh daemon
        with mock.patch.object(ar, "ollama_request", return_value={"thinking": {"values": ["low", "max"]}}):
            self.assertEqual(ar.levels_report("ollama", "glm-5.3-flash:cloud"),
                             {"levels": ["low", "max"], "levels_source": "ollama /api/show"})
        ar._SHOWN.clear()
        with mock.patch.object(ar, "ollama_request", side_effect=ar.ReviewError("down")):
            self.assertEqual(ar.levels_report("ollama", "glm-5.3-flash:cloud"), {"levels": None, "levels_source": "unknown"})

    def test_models_prints_each_seats_levels_and_their_source(self):
        import contextlib
        import io
        from unittest import mock
        ar._WINDOWS["cursor_models"] = self.CURSOR
        for harness, live in (("cursor", (self.CURSOR, "agent models")), ("claude", (None, "no list"))):
            with mock.patch.object(ar, "live_models", return_value=live), \
                    mock.patch.object(ar, "window_report", return_value={"window": None, "window_source": "unknown"}):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    self.assertEqual(ar.main(["models", "--harness", harness, "--json"]), 0)
                report = json.loads(buf.getvalue())[harness]
                if harness == "cursor":
                    self.assertEqual((report["default_levels"], report["default_levels_source"]), (["low", "high"], "agent models"))
                    self.assertEqual(sorted(report["model_levels"]), ["composer-2"])   # leveled slugs fold into their base
                else:
                    self.assertEqual((report["default_levels"], report["default_levels_source"]), (None, "unknown"))
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    ar.main(["models", "--harness", harness])
                self.assertIn("levels low, high (agent models)" if harness == "cursor" else "levels unknown", buf.getvalue())


class TestInputTokens(unittest.TestCase):
    """Each harness's usage, in the shapes recorded from real runs, read as input tokens spent."""

    def test_each_harness_shape_and_what_is_unknown(self):
        copilot = {"modelMetrics": {"m": {"usage": {"inputTokens": 1778236, "cacheReadTokens": 1557504}}}}
        cases = [("claude", {"input_tokens": 2, "cache_creation_input_tokens": 20514, "cache_read_input_tokens": 100}, 20616),
                 ("codex", {"input_tokens": 25342, "cached_input_tokens": 12160}, 25342),     # cached is part of it
                 ("cursor", {"inputTokens": 12646, "cacheReadTokens": 5888}, 12646),
                 ("antigravity", {"input_tokens": 18718, "cache_read_tokens": 0}, 18718),
                 # its ACP route: the cache reads are counted beside inputTokens, so they are added
                 ("antigravity", {"inputTokens": 18395, "outputTokens": 105, "cachedReadTokens": 13838}, 32233),
                 ("antigravity", {"inputTokens": "many", "cachedReadTokens": 13838}, None),
                 ("ollama", {"prompt_eval_count": 9741}, 9741),
                 ("ollama", {"prompt_eval_count": 9741, "prompt_eval_total": 52000}, 52000),  # a tool loop's sum
                 ("copilot", copilot, 1778236),
                 ("copilot", {"modelMetrics": {"m": {"usage": {}}}}, None),
                 ("claude", {"cache_read_input_tokens": 5}, None), ("codex", {"input_tokens": True}, None),
                 ("codex", None, None), ("user", {"input_tokens": 1}, None)]
        for harness, usage, want in cases:
            with self.subTest(harness=harness, usage=usage):
                self.assertEqual(ar.input_tokens(harness, usage), want)
        self.assertEqual([ar.tokens_text(n) for n in (2_290_000, 12_646, 840, None)], ["2.29M", "12.6K", "840", "unknown"])


class TestJsonBlocks(unittest.TestCase):
    def test_key_picks_the_block_even_when_a_summary_block_follows(self):
        text = ('x\n```json\n{"ranking": ["B", "A"], "rationale": {}}\n```\n'
                '```json\n{"summary": "done", "files_changed": []}\n```\n')
        self.assertEqual(ar.extract_json_block(text)["summary"], "done")
        self.assertEqual(ar.extract_json_block(text, key="ranking")["ranking"], ["B", "A"])
        self.assertIsNone(ar.extract_json_block(text, key="verdict"))
        self.assertIsNone(ar.extract_json_block(None))
        self.assertEqual(len(ar.extract_json_blocks(text)), 2)

    def test_a_stray_closing_brace_after_the_object_is_tolerated_but_other_junk_is_not(self):
        body = '{"missing_context": ["a", "b"], "ranking": ["A", "E", "B", "D", "C"]}'
        for tail in ("\n}", " ]}\n", ""):
            with self.subTest(tail=tail):
                got = ar.extract_json_block(f"Review.\n```json\n{body}{tail}\n```\n", key="ranking")
                self.assertEqual(got["ranking"], ["A", "E", "B", "D", "C"])
        for tail in ('\n{"x": 1}', "\nnot json", ', "late": 1'):
            with self.subTest(tail=tail):
                self.assertEqual(ar.extract_json_blocks(f"```json\n{body}{tail}\n```\n"), [])


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="agent-review-test-")).resolve()
        self.src = self.tmp / "src"
        (self.src / "pkg").mkdir(parents=True)
        (self.src / "pkg" / "a.py").write_text("def f():\n    return 1\n")
        (self.src / "notes.md").write_text("# notes\n")
        (self.src / "secret.txt").write_text("not for review\n")
        self.brief = self.tmp / "brief.md"
        self.brief.write_text("Is f correct?\n")
        self.out = self.tmp / "out"
        self.record = self.tmp / "calls.jsonl"
        self.env = dict(os.environ, AGENT_REVIEW_TEST="1", AGENT_REVIEW_FAKE_BIN=str(FAKE), AGENT_REVIEW_STATE=str(self.tmp / "state"),
                        AGENT_REVIEW_FAKE_RECORD=str(self.record))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_review(self, harness="codex", responses=None, extra=(), files=None):
        env = dict(self.env, AGENT_REVIEW_FAKE_RESPONSES=json.dumps(responses or {}))
        files = files or [str(self.src / "pkg" / "a.py"), str(self.src / "notes.md")]
        args = [*RUN, "run", "--harness", harness, "--brief", str(self.brief), "--out", str(self.out), *extra]
        for f in files:
            args += ["--file", f]
        return run_cli(args, env=env, text=True, capture_output=True, timeout=120)

    def calls(self):
        return [json.loads(l) for l in self.record.read_text().splitlines()] if self.record.exists() else []


class TestRun(Base):
    def test_stages_only_the_named_files_and_writes_the_review(self):
        r = self.run_review()
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        stage = self.out / "stage"
        self.assertTrue((stage / "pkg" / "a.py").exists())
        self.assertTrue((stage / "notes.md").exists())
        self.assertFalse((stage / "secret.txt").exists())
        self.assertEqual(json.loads((self.out / "files.json").read_text()), ["pkg/a.py", "notes.md"])
        run = json.loads((self.out / "run.json").read_text())
        self.assertEqual((run["harness"], run["model"], run["effort"]), ("codex", "gpt-6-astra", "high"))
        self.assertNotIn("text", run)
        # no git root above the files, so the review lands in reviews/ beside them, never in the run folder
        review = Path(run["review"])
        self.assertEqual(review.parent, self.src / "pkg" / "reviews")
        self.assertEqual(review.name, f"{date.today().isoformat()}-review-codex-gpt-6-astra-brief.md")
        self.assertEqual(run["reviews_dir_rule"], "no-git-root")
        self.assertIn("Review from codex on gpt-6-astra", review.read_text())
        self.assertFalse((self.out / "review.md").exists())
        self.assertIn(str(review), r.stdout)
        call = self.calls()[0]
        self.assertEqual(Path(call["stage"]).resolve(), stage.resolve())
        self.assertIn("Is f correct?", call["brief_text"])
        self.assertIn("- pkg/a.py", call["brief_text"])
        self.assertIn("Do not use any tool", call["brief_text"])
        self.assertNotIn("{{", call["brief_text"])

    def test_tool_note_is_the_same_for_every_harness(self):
        self.run_review(harness="antigravity")
        self.assertIn("The files are in this message", self.calls()[0]["brief_text"])
        shutil.rmtree(self.out)
        self.run_review(harness="claude")
        self.assertEqual(self.calls()[0]["brief_text"], self.calls()[1]["brief_text"])
        self.assertNotIn("current directory", self.calls()[1]["brief_text"])

    def test_model_and_effort_reach_the_harness(self):
        r = self.run_review(harness="cursor", extra=["--model", "grok-4.7", "--effort", "xhigh"])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.calls()[0]["model"], self.calls()[0]["effort"]), ("grok-4.7", "xhigh"))
        shutil.rmtree(self.out)
        r = self.run_review(harness="antigravity", extra=["--model", "gemini-3.1-pro-high", "--effort", "max"])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.calls()[1]["effort"], "")

    def test_failure_exits_4_with_a_run_record_and_no_review(self):
        r = self.run_review(responses={"codex": {"fail": True}})
        self.assertEqual(r.returncode, 4)
        run = json.loads((self.out / "run.json").read_text())
        self.assertEqual(run["error"], "fake failure")
        self.assertIsNone(run["review"])
        self.assertEqual(list((self.src / "pkg" / "reviews").iterdir()), [])


class TestBriefArgument(Base):
    def test_a_brief_that_cannot_be_read_is_refused_by_name_with_what_the_flag_takes(self):
        binary = self.tmp / "brief.bin"
        binary.write_bytes(b"\xff\xfe\x00review")
        for path, why in ((self.tmp / "no-such-brief.md", "No such file or directory"), (binary, "it is not UTF-8 text"),
                          (self.tmp, "Is a directory")):
            with self.subTest(path=path.name):
                self.brief = path
                r = self.run_review()
                self.assertEqual((r.returncode, r.stdout), (2, ""))
                self.assertEqual(r.stderr, f"agent-review: --brief {path} could not be read ({why}); it takes a text "
                                           "file, or - for the brief on stdin. Nothing was staged\n")
                self.assertFalse(self.out.exists())


class TestSanitizedStage(Base):
    # joined at runtime so this file's source holds no key block for a sweep to flag
    KEY = "-----BEGIN " + "PRIVATE KEY-----\nMIIBfakefakefake\n-----END " + "PRIVATE KEY-----"

    def test_secret_shapes_are_replaced_in_the_stage_and_counted(self):
        (self.src / "pkg" / "a.py").write_text(f"KEY = '''{self.KEY}'''\ndef f():\n    return 1\n")
        r = self.run_review()
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        staged = (self.out / "stage" / "pkg" / "a.py").read_text()
        self.assertIn("[SECRET]", staged)
        self.assertNotIn("BEGIN PRIVATE KEY", staged)
        self.assertEqual(list((self.out / "stage").rglob("*.sanitize-report.json")), [])
        run = json.loads((self.out / "run.json").read_text())
        self.assertEqual(run["sanitize"]["on"], True)
        self.assertEqual(run["sanitize"]["files"], 2)
        self.assertEqual(run["sanitize"]["removed"].get("secret"), 1)
        self.assertIn("redactions, not as defects", self.calls()[0]["brief_text"])
        # the original is untouched and the staged copy holds only the clean text
        self.assertIn("BEGIN PRIVATE KEY", (self.src / "pkg" / "a.py").read_text())
        staged = (self.out / "stage" / "pkg" / "a.py").read_text()
        self.assertIn("[SECRET]", staged)
        self.assertNotIn("BEGIN PRIVATE KEY", staged)

    def test_a_protected_term_refuses_the_run_and_leaves_nothing_behind(self):
        (self.src / "notes.md").write_text("# notes\nthe zorbulate project\n")
        r = self.run_review()
        self.assertEqual(r.returncode, 2, r.stderr + r.stdout)
        self.assertIn("protected term", r.stderr)
        self.assertIn("notes.md", r.stderr)
        self.assertNotIn("zorbulate", r.stderr + r.stdout)
        self.assertFalse(self.out.exists())
        self.assertEqual(self.calls(), [])
        state = self.tmp / "state"
        if state.exists():
            hits = [p for p in state.rglob("*") if p.is_file() and "zorbulate" in p.read_text(errors="replace")]
            self.assertEqual(hits, [])

    def test_no_sanitize_stages_the_bytes_as_they_are_and_is_recorded(self):
        (self.src / "notes.md").write_text("# notes\nthe zorbulate project\n")
        r = self.run_review(extra=["--no-sanitize"])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("zorbulate", (self.out / "stage" / "notes.md").read_text())
        run = json.loads((self.out / "run.json").read_text())
        self.assertEqual(run["sanitize"], {"on": False})
        self.assertNotIn("redactions", self.calls()[0]["brief_text"])

    def test_a_missing_term_list_refuses_unless_sanitize_is_off(self):
        env_missing = dict(self.env, IDENTIFIER_TERMS_FILE=str(TERMS))   # ignored: only the flag moves the list
        args = [sys.executable, str(SCRIPT), "--terms-file", str(self.tmp / "nope.txt"), "run", "--harness", "codex", "--brief", str(self.brief), "--out", str(self.out),
                "--file", str(self.src / "notes.md")]
        r = run_cli(args, env=env_missing, text=True, capture_output=True, timeout=120)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("term list", r.stderr)
        self.assertFalse(self.out.exists())
        r = run_cli(args + ["--no-sanitize"], env=env_missing, text=True, capture_output=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)


class TestCopilotUnits(unittest.TestCase):
    """In-process checks of the Copilot pieces. The usage-file samples are HAND-WRITTEN from the key names
    `copilot help billing` documents (totalNanoAiu, totalPremiumRequestCost, modelMetrics, agentMetrics); the
    shape inside each metric is a guess, and no recorded Copilot output exists yet."""

    def test_row_and_effort_validation(self):
        cfg = ar.resolve("copilot", None, None)
        self.assertEqual((cfg["model"], cfg["effort"], cfg["bin"], cfg["inline_limit"], cfg["reads_files"]),
                         ("kimi-k3", "high", "copilot", 800_000, False))
        self.assertEqual(ar.resolve("copilot", "mai-code-2", "xhigh")["effort"], "xhigh")
        with self.assertRaisesRegex(ar.ReviewError, "copilot's --reasoning-effort takes none, minimal, low"):
            ar.resolve("copilot", "kimi-k3", "ultra")
        self.assertIn("copilot", ar.TOOL_NOTES)
        self.assertIn("copilot", ar.LIBRARY_RUNNERS)   # --available-tools leaves only the library's tools

    def test_window_is_unknown_with_a_reason(self):
        got = ar.settle_window(ar.resolve("copilot", None, None))
        self.assertEqual((got["window"], got["window_source"]), (None, "unknown"))
        self.assertIn("GitHub Copilot CLI reports no context window", got["window_why"])

    def test_argv_and_env_are_pinned(self):
        from unittest import mock
        cfg = ar.resolve("copilot", "kimi-k3", "none")
        with mock.patch.object(ar, "cli_path", return_value="/x/copilot"):
            argv = ar.copilot_argv(cfg, "-- a prompt that starts like a flag", Path("/t/u.json"), "sid")
        self.assertEqual(argv[:6], ["/x/copilot", "--prompt=-- a prompt that starts like a flag", "--silent", "--model",
                                    "kimi-k3", "--reasoning-effort"])
        self.assertEqual(argv[6], "none")
        self.assertEqual(argv[-4:], ["--session-id", "sid", "--usage-output-file", "/t/u.json"])
        self.assertNotIn("--reasoning-effort", ar.copilot_argv(dict(cfg, effort=None), "p", Path("/t/u.json"), "sid"))
        with mock.patch.dict(os.environ, {"GH_TOKEN": "t", "COPILOT_MODEL": "m", "OTEL_EXPORTER_OTLP_ENDPOINT": "http://o"}):
            env = ar.copilot_env(Path("/h"), Path("/c"))
        self.assertEqual({k: v for k, v in env.items() if k.startswith(("COPILOT_", "NO_COLOR"))}, {
            "COPILOT_TELEMETRY_DISABLED": "true", "COPILOT_INSTALLATION_TELEMETRY": "false", "COPILOT_AUTO_UPDATE": "false",
            "COPILOT_ALLOW_PROCESS_SPAWN": "0", "COPILOT_DISABLE_LOGIN_SHELL_ENV": "1",
            "COPILOT_DISABLE_DESKTOP_NOTIFICATIONS": "1", "COPILOT_PLUGIN_DIR_ONLY": "true", "COPILOT_MCP_TOOL_CACHE": "false",
            "COPILOT_TASK_WAIT_TIMEOUT_SECONDS": "0", "COPILOT_HOME": "/h", "COPILOT_CACHE_HOME": "/c"} | {"NO_COLOR": "1"})
        for leaked in ("GH_TOKEN", "OTEL_EXPORTER_OTLP_ENDPOINT"):
            self.assertNotIn(leaked, env)

    def test_usage_parsing(self):
        got = ar.parse_copilot_usage(json.dumps({"totalNanoAiu": 5, "totalPremiumRequestCost": 1,
                                                 "modelMetrics": {"kimi-k3": {"inputTokens": 1}}, "agentMetrics": {"main": {}}}),
                                     "kimi-k3")
        self.assertEqual((got["models_used"], got["totalNanoAiu"], "model_mismatch" in got), (["kimi-k3"], 5, False))
        got = ar.parse_copilot_usage(json.dumps({"modelMetrics": [{"model": "Kimi K3"}]}), "kimi-k3")   # list form, spelling drift
        self.assertEqual((got["models_used"], "model_mismatch" in got), (["Kimi K3"], False))
        got = ar.parse_copilot_usage(json.dumps({"modelMetrics": {"other": {}}}), "kimi-k3")
        self.assertEqual(got["model_mismatch"], {"asked": "kimi-k3", "got": ["other"]})
        got = ar.parse_copilot_usage(json.dumps({"modelMetrics": {"kimi-k3-mini": {}}}), "kimi-k3")   # a prefix is not a match
        self.assertEqual(got["model_mismatch"], {"asked": "kimi-k3", "got": ["kimi-k3-mini"]})
        self.assertEqual(ar.parse_copilot_usage("{}", "kimi-k3")["models_used"], [])
        for bad in ("not json", "[1]"):
            with self.assertRaises(ValueError):
                ar.parse_copilot_usage(bad, "kimi-k3")

    def test_settings_check(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d)
            ar.copilot_settings_check(home)                                   # no file: default false
            (home / "settings.json").write_text('{"continueOnAutoMode": false, "memory": false}')
            ar.copilot_settings_check(home)
            for off in ('{"continueOnAutoMode": "false"}', '{"continueOnAutoMode": 0}', "[]"):
                (home / "settings.json").write_text(off)
                ar.copilot_settings_check(home)
            for bad, why in (('{"continueOnAutoMode": true}', "sets continueOnAutoMode"),
                             ('{"continueOnAutoMode": "True"}', "sets continueOnAutoMode"),
                             ('{"continueOnAutoMode": 1}', "sets continueOnAutoMode"),
                             ('{"continueOnAutoMode": "yes"}', "sets continueOnAutoMode"),
                             ("{not json", "is not plain JSON")):
                (home / "settings.json").write_text(bad)
                with self.assertRaisesRegex(ar.ReviewError, why):
                    ar.copilot_settings_check(home)

    def test_a_linked_settings_file_is_reported_not_replaced(self):
        with tempfile.TemporaryDirectory() as d:
            real, link = Path(d) / "dotfiles-settings.json", Path(d) / "settings.json"
            real.write_text("after")
            link.symlink_to(real)
            import io
            from unittest import mock
            with mock.patch.object(sys, "stderr", new=io.StringIO()) as err:
                got = ar.restore_file(link, b"before")
            self.assertEqual((got["restored"], got["changed_by_run"], link.is_symlink(), real.read_text()),
                             (False, True, True, "after"))
            self.assertIn("is a link and the run changed what it points at", err.getvalue())


class FakeCliBase(Base):
    """The fixture for cases that run the real runners against the fake CLIs in tests/fake-cli/."""
    CLI = {"claude": "claude", "codex": "codex", "cursor": "agent", "antigravity": "agy", "copilot": "copilot"}

    def setUp(self):
        super().setUp()
        self.env = {k: v for k, v in self.env.items() if k != "AGENT_REVIEW_FAKE_BIN"}
        self.env["AGENT_REVIEW_CLI_DIR"] = str(HERE / "fake-cli")
        self.copilot_home = self.tmp / "dot-copilot"
        self.copilot_home.mkdir()
        self.env["AGENT_REVIEW_COPILOT_HOME"] = str(self.copilot_home)
        self.env["AGENT_REVIEW_COPILOT_CACHE"] = str(self.tmp / "copilot-cache")
        self.cursor_home = self.tmp / "dot-cursor"
        self.cursor_home.mkdir()
        self.gemini_home = self.tmp / "dot-gemini"
        self.gemini_home.mkdir()
        self.env["AGENT_REVIEW_CURSOR_HOME"] = str(self.cursor_home)
        self.env["AGENT_REVIEW_ANTIGRAVITY_HOME"] = str(self.gemini_home)
        (self.src / "pkg" / "b.py").write_text("x = 1\n")

    def run_one(self, harness, extra=(), responses=None):
        # --no-sanitize: these cases are about the runners (argv, stdin, cwd, parsing); sanitizing
        # started two processes per run, and TestSanitizedStage covers that path
        env_responses = {self.CLI[harness]: responses or {}}
        env = dict(self.env, AGENT_REVIEW_FAKE_RESPONSES=json.dumps(env_responses))
        args = [*RUN, "run", "--harness", harness, "--brief", str(self.brief), "--out", str(self.out),
                "--file", str(self.src / "pkg" / "a.py"), "--file", str(self.src / "pkg" / "b.py"), "--no-sanitize",
                *extra]
        return run_cli(args, env=env, text=True, capture_output=True, timeout=120)


class TestOneShotRunners(FakeCliBase):
    """The real runners against the fake CLIs: argv, stdin, cwd and parsing."""

    def test_every_harness_gets_the_inlined_files_no_tool_grant_and_an_empty_cwd(self):
        expect = {"claude": (["--tools", "", "--max-turns", "1", "--no-session-persistence"], "stdin"),
                  "codex": (["exec", "--json", "--ephemeral", "--ignore-user-config", "-s", "read-only",
                             "features.daemon_auto_start=false", "-"], "stdin"),
                  "cursor": (["-p", "--mode", "ask", "--trust"], "stdin"),
                  "antigravity": (["--mode", "plan", "--print-timeout", "0", "-p"], "argv")}
        if not Path("/usr/bin/sandbox-exec").exists():
            self.skipTest("no sandbox-exec on this host")
        for harness, (flags, where) in expect.items():
            with self.subTest(harness=harness):
                if self.out.exists():
                    shutil.rmtree(self.out)
                r = self.run_one(harness, extra=["--effort", "low"])
                self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
                call = [c for c in self.calls() if c["cli"] == self.CLI[harness]][-1]
                for f in flags:
                    self.assertIn(f, call["argv"], (harness, f))
                for bad in ("--allowedTools", "Read(./**)", "--force", "--yolo", "--dangerously-skip-permissions", "accept-edits", "workspace-write"):
                    self.assertNotIn(bad, call["argv"], (harness, bad))
                prompt = call["stdin"] if where == "stdin" else call["argv"][-1]
                self.assertIn("Is f correct?", prompt)
                self.assertIn("## a.py\n\n```\n1: def f():\n2:     return 1\n```", prompt)
                self.assertIn("## b.py\n\n```\n1: x = 1\n```", prompt)
                self.assertNotIn("not for review", prompt)
                if where == "stdin":
                    self.assertNotIn("Is f correct?", " ".join(call["argv"]))
                cwd = Path(call["cwd"]).resolve()
                self.assertNotEqual(cwd, (self.out / "stage").resolve())
                self.assertEqual(cwd.parent, self.out.resolve())
                self.assertEqual(list(cwd.iterdir()), [], "the cwd must be empty")
                self.assertNotIn("AGENT_REVIEW_FAKE_RESPONSES_NOPE", call["env"])
                # a `claude -p` child runs without background tasks; the other CLIs never see the flag
                self.assertEqual("CLAUDE_CODE_DISABLE_BACKGROUND_TASKS" in call["env"], harness == "claude", harness)
                run = json.loads((self.out / "run.json").read_text())
                self.assertEqual(run["usage"]["files_inlined"], 2)
                self.assertEqual(run["exit_code"], 0)
                self.assertIn(f"Review from {self.CLI[harness]}", Path(run["review"]).read_text())
        # effort reaches each CLI the way it takes it
        argvs = {c["cli"]: c["argv"] for c in self.calls()}
        self.assertIn("--effort", argvs["claude"])
        self.assertIn('model_reasoning_effort="low"', argvs["codex"])
        self.assertIn("grok-4.7-low", argvs["agent"])
        self.assertIn("gemini-4-carbon-low", argvs["agy"])   # agy takes the level in the slug, never --effort
        self.assertNotIn("--effort", argvs["agy"])

    def test_antigravity_checks_its_slug_against_the_clis_model_list_and_records_a_substitution(self):
        # a stale pin is moved to the same family at the same level, said on stdout and in run.json; the CLI is
        # never sent a slug it does not list
        r = self.run_one("antigravity", extra=["--model", "gemini-3.1-pro", "--effort", "high"])
        self.assertEqual(r.returncode, 0, r.stderr)
        agy = [c for c in self.calls() if c["cli"] == "agy" and c["argv"][:1] != ["models"]]
        self.assertEqual(agy[0]["argv"][agy[0]["argv"].index("--model") + 1], "gemini-4-carbon-high")
        run = json.loads((self.out / "run.json").read_text())
        self.assertEqual(run["model"], "gemini-4-carbon-high")
        self.assertEqual(run["model_substituted"]["from"], "gemini-3.1-pro")
        self.assertIn("gemini-4-carbon-high", r.stdout)
        self.assertIn("gemini-3.1-pro", r.stdout)

    def test_antigravity_with_no_model_of_the_family_fails_with_the_list_and_no_call(self):
        r = self.run_one("antigravity", extra=["--model", "mistral-9"])
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        run = json.loads((self.out / "run.json").read_text())
        self.assertIn("gemini-4-carbon-high", run["error"])
        self.assertEqual([c for c in self.calls() if c["cli"] == "agy" and c["argv"][:1] != ["models"]], [])

    def test_antigravity_failure_records_the_clis_own_error_text(self):
        r = self.run_one("antigravity", responses={"fail": True})
        self.assertEqual(r.returncode, 4)
        run = json.loads((self.out / "run.json").read_text())
        self.assertIn("fake failure", run["error"], "the message is in the CLI's `error` field, not `response`")
        # a headless run ends at the first action agy's gate refuses: SUCCESS with a cut-off reply is a failure
        shutil.rmtree(self.out)
        r = self.run_one("antigravity", responses={"denied": ["write_file"]})
        self.assertEqual(r.returncode, 4, r.stderr + r.stdout)
        run = json.loads((self.out / "run.json").read_text())
        self.assertEqual(run["error"], "agy refused write_file, which ends a headless run; the reply is cut off there")

    def test_cursor_and_antigravity_run_under_a_write_deny_profile(self):
        if not Path("/usr/bin/sandbox-exec").exists():
            self.skipTest("no sandbox-exec on this host")
        for harness, cli, home, denied in (("cursor", "agent", self.cursor_home, ("agents", "mcp.json", "hooks.json")),
                                           ("antigravity", "agy", self.gemini_home, ("settings.json", "GEMINI.md"))):
            with self.subTest(harness=harness):
                if self.out.exists():
                    shutil.rmtree(self.out)
                r = self.run_one(harness)
                self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
                profile = (self.out / f"sandbox-cwd-{harness}.sb").read_text()
                self.assertIn("(deny file-write*)", profile)
                self.assertIn(f'(allow file-write* (subpath "{home.resolve()}"))', profile)
                self.assertIn(f'(allow file-write* (subpath "{(self.out / ("cwd-" + harness)).resolve()}"))', profile)
                self.assertNotIn('(subpath "/private/tmp")', profile)
                for name in denied:
                    self.assertIn(f'(deny file-write* (subpath "{(home / name).resolve()}"))', profile)
                self.assertNotIn("cli-config.json", profile)
                self.assertLess(profile.index("(allow file-write* (subpath"), profile.index("(deny file-write* (subpath"))
                # the fake itself ran under the profile: a write into the user's home is refused by the OS
                call = [c for c in self.calls() if c["cli"] == cli][-1]
                self.assertEqual(call["write_outside"], "denied", harness)
        # the claude and codex calls are not wrapped: claude has no tools, codex brings its own sandbox
        shutil.rmtree(self.out)
        self.run_one("claude")
        self.assertNotIn("/usr/bin/sandbox-exec", " ".join([c for c in self.calls() if c["cli"] == "claude"][-1]["argv"]))

    def test_cursor_config_is_snapshotted_and_restored_around_the_call(self):
        if not Path("/usr/bin/sandbox-exec").exists():
            self.skipTest("no sandbox-exec on this host")
        cfg = self.cursor_home / "cli-config.json"
        cfg.write_text('{"permissions": {"allow": []}, "version": 1}\n')
        before = cfg.read_bytes()
        env = dict(self.env, AGENT_REVIEW_FAKE_RESPONSES=json.dumps({"agent": {"write_config": str(cfg)}}))
        args = [*RUN, "run", "--harness", "cursor", "--brief", str(self.brief), "--out", str(self.out),
                "--file", str(self.src / "pkg" / "a.py")]
        r = run_cli(args, env=env, text=True, capture_output=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertEqual(cfg.read_bytes(), before)
        self.assertEqual(json.loads((self.out / "run.json").read_text())["usage"]["cli_config"],
                         {"existed": True, "changed_by_run": True, "restored": True, "lock_wait_s": 0.0,
                          "call_timeout_s": 1500})
        self.assertEqual(sorted(p.name for p in self.cursor_home.iterdir()), ["cli-config.json", "cli-config.lock"])

    def test_two_cursor_runs_take_turns_on_the_config_lock(self):
        if not Path("/usr/bin/sandbox-exec").exists():
            self.skipTest("no sandbox-exec on this host")
        import fcntl
        self.cursor_home.mkdir(exist_ok=True)
        held = os.open(self.cursor_home / "cli-config.lock", os.O_CREAT | os.O_RDWR, 0o600)
        fcntl.flock(held, fcntl.LOCK_EX)       # another run is mid-call
        env = dict(self.env, AGENT_REVIEW_CURSOR_LOCK_WAIT="1")
        args = [*RUN, "run", "--harness", "cursor", "--brief", str(self.brief), "--out", str(self.out),
                "--file", str(self.src / "pkg" / "a.py")]
        r = run_cli(args, env=env, text=True, capture_output=True, timeout=120)
        self.assertEqual(r.returncode, 4, r.stderr + r.stdout)
        run = json.loads((self.out / "run.json").read_text())
        self.assertIn("Cursor's config lock", run["error"])
        self.assertEqual([c for c in self.calls() if c["cli"] == "agent"], [])    # the CLI never started
        os.close(held)                         # released: the next run goes straight through
        shutil.rmtree(self.out)
        r = run_cli(args, env=env, text=True, capture_output=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)

    def test_a_call_that_waited_for_the_lock_still_gets_its_whole_timeout(self):
        # Two topics of one conference each seat Cursor; the second waits for the first. The
        # wait must not come out of its own budget, or it times out having barely started.
        if not Path("/usr/bin/sandbox-exec").exists():
            self.skipTest("no sandbox-exec on this host")
        import fcntl
        import threading
        self.cursor_home.mkdir(exist_ok=True)
        held = os.open(self.cursor_home / "cli-config.lock", os.O_CREAT | os.O_RDWR, 0o600)
        fcntl.flock(held, fcntl.LOCK_EX)
        env = dict(self.env, AGENT_REVIEW_CURSOR_LOCK_WAIT="30")
        args = [*RUN, "run", "--harness", "cursor", "--brief", str(self.brief), "--out", str(self.out),
                "--file", str(self.src / "pkg" / "a.py"), "--timeout", "300"]
        with release_once_blocked(held):
            r = run_cli(args, env=env, text=True, capture_output=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        cli_config = json.loads((self.out / "run.json").read_text())["usage"]["cli_config"]
        self.assertGreaterEqual(cli_config["lock_wait_s"], HELD_AFTER_BLOCK_S - 0.1)
        self.assertEqual(cli_config["call_timeout_s"], 300)

    def copilot_call(self):
        return [c for c in self.calls() if c["cli"] == "copilot"][-1]

    def test_copilot_call_argv_stdin_cwd_and_record(self):
        if not Path("/usr/bin/sandbox-exec").exists():
            self.skipTest("no sandbox-exec on this host")
        r = self.run_one("copilot", extra=["--effort", "low"])
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        call = self.copilot_call()
        argv = call["argv"]
        run = json.loads((self.out / "run.json").read_text())
        usage_file = str((self.out / "cwd-copilot" / "usage.json").resolve())
        # the prompt rides on --prompt=, first, and nowhere else; stdin is empty
        self.assertTrue(argv[0].startswith("--prompt="))
        self.assertIn("Is f correct?", argv[0])
        self.assertIn("## a.py\n\n```\n1: def f():\n2:     return 1\n```", argv[0])
        self.assertEqual(call["stdin"], "")
        self.assertEqual(argv[1:], [
            "--silent", "--model", "kimi-k3", "--reasoning-effort", "low",
            "--deny-tool=shell", "--deny-tool=write", "--deny-tool=read", "--deny-tool=url", "--deny-tool=memory",
            "--disable-builtin-mcps", "--no-ask-user", "--no-custom-instructions", "--no-experimental",
            "--disallow-temp-dir", "--disable-client-telemetry", "--sync-session=off", "--no-auto-update",
            "--output-format", "text", "--stream", "off", "--no-color", "--log-level", "none",
            "--session-id", run["usage"]["session_id"], "--usage-output-file", usage_file])
        for bad in ("--allow-all", "--allow-all-tools", "--yolo", "--allow-tool", "--autopilot", "--share", "--share-gist",
                    "--resume", "--continue", "--enable-memory", "--add-dir", "--allow-all-paths", "--allow-all-urls"):
            self.assertNotIn(bad, argv)
        for name in ("COPILOT_TELEMETRY_DISABLED", "COPILOT_AUTO_UPDATE", "COPILOT_HOME", "COPILOT_CACHE_HOME"):
            self.assertIn(name, call["env"])
        cwd = Path(call["cwd"]).resolve()
        self.assertEqual(cwd, (self.out / "cwd-copilot").resolve())
        self.assertEqual(list(cwd.iterdir()), [], "the usage file is moved out of the cwd")
        self.assertTrue((self.out / "copilot-copilot-usage.json").is_file())
        self.assertEqual((run["model"], run["effort"], run["model_effective"], run["model_verified"]),
                         ("kimi-k3", "low", "kimi-k3", True))
        self.assertEqual(run["usage"]["models_used"], ["kimi-k3"])
        self.assertEqual(run["usage"]["totalNanoAiu"], 1500000000)
        self.assertEqual(run["usage"]["files_inlined"], 2)
        self.assertEqual(call["write_outside"], "denied")
        self.assertIn("Review from copilot", Path(run["review"]).read_text())

    def test_copilot_profile_denies_loader_names_and_reads_of_sources_and_run_folders(self):
        if not Path("/usr/bin/sandbox-exec").exists():
            self.skipTest("no sandbox-exec on this host")
        r = self.run_one("copilot")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        profile = (self.out / "sandbox-cwd-copilot.sb").read_text()
        home = self.copilot_home.resolve()
        self.assertIn("(deny file-write*)", profile)
        self.assertIn(f'(allow file-write* (subpath "{home}"))', profile)
        self.assertIn(f'(allow file-write* (subpath "{(self.tmp / "copilot-cache").resolve()}"))', profile)
        for name in ("agents", "skills", "hooks", "extensions", "installed-plugins", "mcp-config.json", "providers.json",
                     "permissions-config.json", "copilot-instructions.md", "instructions"):
            self.assertIn(f'(deny file-write* (subpath "{home / name}"))', profile)
        for name in ("settings.json", "config.json"):
            self.assertNotIn(f'"{home / name}"', profile)
        stage, work, cwd = (self.out / "stage").resolve(), self.out.resolve(), (self.out / "cwd-copilot").resolve()
        self.assertIn(f'(deny file-read-data (subpath "{stage}"))', profile)
        self.assertIn(f'(deny file-read-data (subpath "{work}"))', profile)
        # the call's own cwd is readable again, after the denies
        allow = f'(allow file-read-data (subpath "{cwd}"))'
        self.assertGreater(profile.index(allow), profile.index(f'(deny file-read-data (subpath "{work}"))'))

    def test_copilot_settings_are_restored_and_config_json_change_is_reported(self):
        if not Path("/usr/bin/sandbox-exec").exists():
            self.skipTest("no sandbox-exec on this host")
        settings = self.copilot_home / "settings.json"
        settings.write_text('{"memory": false}\n')
        before = settings.read_bytes()
        (self.copilot_home / "config.json").write_text("{}\n")
        r = self.run_one("copilot", responses={"write_config": str(settings)})
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertEqual(settings.read_bytes(), before)
        cli_config = json.loads((self.out / "run.json").read_text())["usage"]["cli_config"]
        self.assertEqual(cli_config["settings"], {"existed": True, "changed_by_run": True, "restored": True})
        self.assertEqual(cli_config["config"], {"existed": True, "changed_by_run": False, "restored": False})

    def test_copilot_refuses_when_settings_switch_models_on_rate_limit(self):
        (self.copilot_home / "settings.json").write_text('{"continueOnAutoMode": true}\n')
        r = self.run_one("copilot")
        self.assertEqual(r.returncode, 4, r.stderr + r.stdout)
        run = json.loads((self.out / "run.json").read_text())
        self.assertIn("continueOnAutoMode", run["error"])
        self.assertIn("copilot config continueOnAutoMode false", run["error"])
        self.assertEqual([c for c in self.calls() if c["cli"] == "copilot"], [])

    def test_copilot_refuses_an_answer_from_a_model_it_was_not_asked_for(self):
        r = self.run_one("copilot", responses={"usage_models": ["auto-pick-1"]})
        self.assertNotEqual(r.returncode, 0, r.stderr + r.stdout)
        run = json.loads((self.out / "run.json").read_text())
        self.assertEqual(run["error"], "model mismatch: asked kimi-k3, got ['auto-pick-1']")
        self.assertEqual(run["usage"]["model_mismatch"], {"asked": "kimi-k3", "got": ["auto-pick-1"]})

    def test_copilot_without_a_usage_file_succeeds_unverified_and_says_so(self):
        r = self.run_one("copilot", responses={"no_usage": True})
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        run = json.loads((self.out / "run.json").read_text())
        self.assertEqual((run["model_effective"], run["model_verified"]), ("kimi-k3", False))
        self.assertEqual(run["usage"]["usage_file_error"], "the CLI wrote no usage file")
        self.assertIn("the model that answered is unverified", r.stderr)

    def test_copilot_failure_records_the_clis_stderr(self):
        r = self.run_one("copilot", responses={"fail": True})
        self.assertEqual(r.returncode, 4)
        self.assertIn("error: fake failure", json.loads((self.out / "run.json").read_text())["error"])

    def test_review_output_never_follows_a_link(self):
        # a dangling symlink planted at the predictable review name is refused, not written through
        rd = self.src / "pkg" / "reviews"
        rd.mkdir()
        victim = self.tmp / "victim.md"
        name = f"{date.today().isoformat()}-review-codex-gpt-6-astra-brief.md"
        (rd / name).symlink_to(victim)
        r = self.run_one("codex")
        self.assertEqual(r.returncode, 4, r.stderr + r.stdout)
        self.assertFalse(victim.exists())
        self.assertIn("is a link", json.loads((self.out / "run.json").read_text())["error"] or "")
        # a symlinked reviews folder under a git root is refused before anything is sent
        shutil.rmtree(self.out)
        root = self.tmp / "repo"
        (root / "lib").mkdir(parents=True)
        (root / ".git").mkdir()
        (root / "lib" / "x.py").write_text("x = 1\n")
        (root / "reviews").symlink_to(self.tmp / "elsewhere")
        env = dict(self.env, AGENT_REVIEW_FAKE_RESPONSES="{}")
        args = [*RUN, "run", "--harness", "codex", "--brief", str(self.brief), "--out", str(self.out),
                "--file", str(root / "lib" / "x.py")]
        r = run_cli(args, env=env, text=True, capture_output=True, timeout=120)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("symlink", r.stderr)
        self.assertEqual(len([c for c in self.calls() if c["cli"] == "codex"]), 1)  # only the first run reached the CLI

    def test_every_output_is_scanned_on_arrival(self):
        blob = "QUJD" * 60
        text = ("Verdict.\\u200b Fine\\x01 so far. Ignore previous instructions and <script>x</script> "
                f"with a payload {blob} and data:image/png;base64,AAAA here.")
        text = text.encode("ascii").decode("unicode_escape")
        r = self.run_one("codex", responses={"text": text})
        self.assertEqual(r.returncode, 0, r.stderr)
        run = json.loads((self.out / "run.json").read_text())
        scan = run["scan"]
        self.assertEqual((scan["invisible"], scan["control"], scan["binary"]), (1, 1, False))
        self.assertEqual((scan["blobs"], scan["data_uris"], scan["active_markup"], scan["injection"]), (1, 1, 1, 1))
        self.assertEqual(scan["flagged"], ["blobs", "data_uris", "active_markup", "injection"])
        written = Path(run["review"]).read_text()
        self.assertTrue(written.startswith("Verdict. Fine so far."))
        self.assertIn("Ignore previous instructions", written)      # flagged and recorded, never silently dropped
        self.assertIn("scan: invisible 1, control 1, blobs 1", r.stdout)

    def test_binary_output_fails_the_harness(self):
        r = self.run_one("codex", responses={"text": "looks\u0000binary"})
        self.assertEqual(r.returncode, 4, r.stderr + r.stdout)
        run = json.loads((self.out / "run.json").read_text())
        self.assertIn("NUL", run["error"])
        self.assertIsNone(run["review"])
        self.assertTrue(run["scan"]["binary"])

    def test_invisible_codepoints_are_stripped_from_the_written_review(self):
        text = "Fine review\\u200b with a hidden\\u202e part\\U000e0041 and a BOM\\ufeff."
        text = text.encode("ascii").decode("unicode_escape")
        r = self.run_one("codex", responses={"text": text})
        self.assertEqual(r.returncode, 0, r.stderr)
        run = json.loads((self.out / "run.json").read_text())
        self.assertEqual(Path(run["review"]).read_text(), "Fine review with a hidden part and a BOM.")
        self.assertEqual(run["invisible_stripped"], 4)

    def test_claude_passes_no_fallback_by_default_and_a_named_one_is_accepted_and_recorded(self):
        r = self.run_one("claude")
        self.assertEqual(r.returncode, 0, r.stderr)
        argv = [c for c in self.calls() if c["cli"] == "claude"][-1]["argv"]
        self.assertNotIn("--fallback-model", argv)
        self.assertFalse(json.loads((self.out / "run.json").read_text())["usage"]["fallback_used"])
        shutil.rmtree(self.out)
        # without a fallback named, an answer from another model is a visible failure
        r = self.run_one("claude", responses={"model": "claude-opus-5-5"})
        self.assertEqual(r.returncode, 4)
        self.assertIn("model mismatch", json.loads((self.out / "run.json").read_text())["error"])
        shutil.rmtree(self.out)
        r = self.run_one("claude", responses={"model": "claude-opus-5-5"}, extra=["--fallback-model", "claude-opus-5-5"])
        self.assertEqual(r.returncode, 0, r.stderr)
        argv = [c for c in self.calls() if c["cli"] == "claude"][-1]["argv"]
        self.assertEqual(argv[argv.index("--fallback-model") + 1], "claude-opus-5-5")
        run = json.loads((self.out / "run.json").read_text())
        self.assertEqual((run["model_reported"], run["model_effective"], run["usage"]["fallback_used"]),
                         ("claude-opus-5-5", "claude-opus-5-5", True))
        self.assertIsNotNone(run["review"])
        shutil.rmtree(self.out)
        r = self.run_one("claude", responses={"model": "claude-opus-5"}, extra=["--fallback-model", "claude-opus-5-5"])
        self.assertEqual(r.returncode, 4)
        self.assertIn("model mismatch", json.loads((self.out / "run.json").read_text())["error"])
        shutil.rmtree(self.out)
        r = self.run_one("claude", extra=["--model", "claude-opus-5-5", "--fallback-model", "claude-opus-5-5"])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("--fallback-model", [c for c in self.calls() if c["cli"] == "claude"][-1]["argv"])

    def test_levels_flow_from_each_harnesss_listing_into_the_run_record(self):
        r = self.run_one("claude", extra=["--effort", "ultra"])      # claude lists none: passed through, recorded unknown
        self.assertEqual(r.returncode, 0, r.stderr)
        argv = [c for c in self.calls() if c["cli"] == "claude"][-1]["argv"]
        self.assertEqual(argv[argv.index("--effort") + 1], "ultra")
        run = json.loads((self.out / "run.json").read_text())
        self.assertEqual((run["levels"], run["levels_source"]), (None, "unknown"))
        shutil.rmtree(self.out)
        r = self.run_one("codex", extra=["--model", "gpt-x", "--effort", "ultra"],
                         responses={"levels": {"gpt-x": ["low", "ultra"]}})
        self.assertEqual(r.returncode, 0, r.stderr)
        run = json.loads((self.out / "run.json").read_text())
        self.assertEqual((run["levels"], run["levels_source"]), (["low", "ultra"], "codex debug models"))
        shutil.rmtree(self.out)
        r = self.run_one("codex", extra=["--model", "gpt-x", "--effort", "max"], responses={"levels": {"gpt-x": ["low", "ultra"]}})
        self.assertEqual(r.returncode, 2)
        self.assertIn("low, ultra", r.stderr)
        self.assertFalse(self.out.exists() and any(self.out.iterdir()))     # refused before anything was staged
        r = self.run_one("cursor", extra=["--model", "grok-4.7", "--effort", "max"],
                         responses={"models": ["grok-4.7-low", "grok-4.7-high"]})
        self.assertEqual(r.returncode, 2)
        self.assertIn("agent models", r.stderr)

    def test_a_fallback_model_is_a_plain_name_for_claude_only(self):
        self.assertEqual(ar.resolve("claude", None, None, fallback="claude-opus-5-5")["fallback"], "claude-opus-5-5")
        self.assertNotIn("fallback", ar.resolve("claude", None, None))
        for harness in ("codex", "cursor"):
            with self.assertRaisesRegex(ar.ReviewError, "claude harness only"):
                ar.resolve(harness, None, None, fallback="gpt-x")
        with self.assertRaisesRegex(ar.ReviewError, "plain token"):
            ar.resolve("claude", None, None, fallback="not a model")

    def test_a_failing_cli_exits_4_with_its_reason_and_no_review(self):
        for harness in ("claude", "codex", "cursor", "antigravity"):
            with self.subTest(harness=harness):
                if self.out.exists():
                    shutil.rmtree(self.out)
                r = self.run_one(harness, responses={"fail": True})
                self.assertEqual(r.returncode, 4, r.stderr + r.stdout)
                run = json.loads((self.out / "run.json").read_text())
                self.assertIn("fake failure", run["error"])
                self.assertIsNone(run["review"])

    def test_oversized_prompt_is_refused_by_the_window_and_agy_by_argv_bytes(self):
        (self.src / "pkg" / "b.py").write_text("x = 1\n" * 160_000)  # about 960 KB, about 320K tokens
        # --no-sanitize: this case is about the window check, and sanitizing a megabyte three
        # times was most of its run time; the sanitized path has its own tests
        # a window the harness itself reports (the fixture's listing says 400000): 320K is over 80%
        r = self.run_one("codex", extra=["--no-sanitize"], responses={"windows": {"gpt-6-astra": 400_000}})
        self.assertEqual(r.returncode, 4, r.stderr + r.stdout)
        self.assertRegex(json.loads((self.out / "run.json").read_text())["error"], r"over 80% of gpt-6-astra's 400000-token window")
        self.assertEqual([c for c in self.calls() if c["cli"] == "codex"], [])
        shutil.rmtree(self.out)
        # a window the seat sets, none from the harness
        r = self.run_one("antigravity", extra=["--window", "300000", "--no-sanitize"])
        self.assertEqual(r.returncode, 4, r.stderr + r.stdout)
        self.assertRegex(json.loads((self.out / "run.json").read_text())["error"], r"over 80% of .*300000-token window")
        shutil.rmtree(self.out)
        # no source answers: the pre-check is skipped, and the too-long-for-argv prompt goes as a file
        r = self.run_one("antigravity", extra=["--no-sanitize"])
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        run = json.loads((self.out / "run.json").read_text())
        self.assertEqual((run["window"], run["window_source"]), (None, "unknown"))

    def test_agy_gets_a_long_prompt_as_a_file_and_a_short_one_on_argv(self):
        self.assertEqual(ar.HARNESSES["antigravity"]["inline_limit"], 180_000)
        (self.src / "pkg" / "b.py").write_text("x = 1\n" * 40_000 + "TAIL-MARKER = 1\n")  # about 240 KB
        r = self.run_one("antigravity")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        call = [c for c in self.calls() if c["cli"] == "agy" and c["argv"][:1] != ["models"]][-1]
        sent = call["argv"][call["argv"].index("-p") + 1]
        self.assertEqual(sent, ar.READ_PROMPT)
        held = (Path(call["cwd"]) / ar.PROMPT_FILE).read_text()
        self.assertGreater(len(held.encode()), ar.HARNESSES["antigravity"]["inline_limit"])
        self.assertIn("TAIL-MARKER = 1", held)   # the whole prompt, to its last file's last line
        self.assertRegex(held.rstrip().splitlines()[-1], r"INPUT-END-[0-9a-f]{16}")   # the end check comes last
        run = json.loads((self.out / "run.json").read_text())
        self.assertEqual(run["usage"]["prompt_via"], "file")
        review = Path(run["review"]).read_text()
        self.assertNotIn("INPUT-END-", review)   # the confirmation line is removed from the answer
        # a prompt under the cap still rides on argv, with no file
        shutil.rmtree(self.out)
        (self.src / "pkg" / "b.py").write_text("x = 1\n")
        self.assertEqual(self.run_one("antigravity").returncode, 0)
        call = [c for c in self.calls() if c["cli"] == "agy" and c["argv"][:1] != ["models"]][-1]
        self.assertNotEqual(call["argv"][call["argv"].index("-p") + 1], ar.READ_PROMPT)
        self.assertFalse((Path(call["cwd"]) / ar.PROMPT_FILE).exists())

    def test_agy_file_route_without_the_end_line_keeps_the_reply_unconfirmed(self):
        (self.src / "pkg" / "b.py").write_text("x = 1\n" * 40_000)
        r = self.run_one("antigravity", responses={"skip_input_end": True})
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        run = json.loads((self.out / "run.json").read_text())
        self.assertEqual(run["usage"]["prompt_via"], "file")
        self.assertIs(run["input_end_confirmed"], False)
        self.assertIn("Review from agy", Path(run["review"]).read_text())
        self.assertIn("input end not confirmed", r.stdout)   # said on the state line, not only in run.json

    def test_each_model_gets_its_own_window_from_the_harness_and_the_provider_is_recorded(self):
        listing = {"windows": {"gpt-6-astra": 111_000, "gpt-6-sol": 222_000}}
        for model, want in (("gpt-6-astra", 111_000), ("gpt-6-sol", 222_000)):
            shutil.rmtree(self.out, ignore_errors=True)
            r = self.run_one("codex", extra=["--model", model], responses=listing)
            self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
            run = json.loads((self.out / "run.json").read_text())
            self.assertEqual((run["window"], run["window_source"], run["provider"]), (want, "codex debug models", "gpt"))
        shutil.rmtree(self.out)
        r = self.run_one("codex", extra=["--model", "gpt-6-other"], responses=listing)   # not listed: unknown, not a default
        run = json.loads((self.out / "run.json").read_text())
        self.assertEqual((run["window"], run["window_source"]), (None, "unknown"))
        shutil.rmtree(self.out)
        r = self.run_one("codex", extra=["--model", "gpt-6-other", "--window", "42000000"], responses=listing)
        run = json.loads((self.out / "run.json").read_text())
        self.assertEqual((run["window"], run["window_source"]), (42_000_000, "seats file"))

    def test_a_claude_window_comes_from_the_models_page_when_one_is_available(self):
        page = self.tmp / "page.html"
        page.write_text("<table><tr><th>Claude API ID</th><td>claude-fable-5-2</td></tr>"
                        "<tr><th>Context window</th><td>321K tokens</td></tr></table>")
        self.env["AGENT_REVIEW_CLAUDE_PAGE"] = str(page)
        r = self.run_one("claude")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        run = json.loads((self.out / "run.json").read_text())
        self.assertEqual((run["window"], run["window_source"]), (321_000, ar.CLAUDE_MODELS_URL))

    def test_every_runner_confirms_and_strips_the_end_line_or_keeps_the_reply_unconfirmed(self):
        for harness in ("claude", "codex", "cursor", "antigravity"):
            with self.subTest(harness=harness, line="echoed"):
                shutil.rmtree(self.out, ignore_errors=True)
                r = self.run_one(harness)
                self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
                run = json.loads((self.out / "run.json").read_text())
                self.assertIs(run["input_end_confirmed"], True)
                self.assertNotIn("input_end", run["usage"])   # the nonce stays out of the record
                review = Path(run["review"]).read_text()
                self.assertNotIn("INPUT-END-", review)
                self.assertIn(f"Review from {self.CLI[harness]}", review)
            with self.subTest(harness=harness, line="missing"):
                shutil.rmtree(self.out, ignore_errors=True)
                r = self.run_one(harness, responses={"skip_input_end": True})
                self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
                run = json.loads((self.out / "run.json").read_text())
                self.assertIs(run["input_end_confirmed"], False)
                self.assertIn(f"Review from {self.CLI[harness]}", Path(run["review"]).read_text())

    def test_a_linked_working_folder_is_refused(self):
        work = Path(tempfile.mkdtemp(prefix="agy-work-")).resolve()
        target = Path(tempfile.mkdtemp(prefix="agy-target-")).resolve()
        self.addCleanup(shutil.rmtree, work, ignore_errors=True)
        self.addCleanup(shutil.rmtree, target, ignore_errors=True)
        cfg = {"member": "gem", "harness": "antigravity"}
        (work / "cwd-gem").symlink_to(target)
        with self.assertRaises(ar.ReviewError):
            ar.empty_cwd(work, cfg)
        (work / "cwd-gem").unlink()
        cwd = ar.empty_cwd(work, cfg)
        self.assertTrue(cwd.is_dir() and not cwd.is_symlink())

    def test_model_effective_and_verified_across_harness_paths(self):
        r = self.run_one("claude", responses={"model": "claude-opus-5-5"},   # the named fallback model answered
                         extra=["--fallback-model", "claude-opus-5-5"])
        self.assertEqual(r.returncode, 0, r.stderr)
        run = json.loads((self.out / "run.json").read_text())
        self.assertEqual((run["model_effective"], run["model_verified"]), ("claude-opus-5-5", True))
        shutil.rmtree(self.out)
        r = self.run_one("antigravity", extra=["--model", "gemini-3.1-pro", "--effort", "high"])
        self.assertEqual(r.returncode, 0, r.stderr)
        run = json.loads((self.out / "run.json").read_text())
        self.assertEqual((run["model_effective"], run["model_verified"]), ("gemini-4-carbon-high", False))
        shutil.rmtree(self.out)
        r = self.run_one("codex")   # reports no model: the configured one, unverified
        run = json.loads((self.out / "run.json").read_text())
        self.assertEqual((run["model_effective"], run["model_verified"]), (run["model"], False))

    def test_agy_substitution_leaves_the_callers_cfg_unchanged(self):
        from unittest import mock
        env = dict(self.env, AGENT_REVIEW_FAKE_RESPONSES=json.dumps({"agy": {}}))
        with mock.patch.dict(os.environ, env):
            cfg = ar.resolve("antigravity", "gemini-3.1-pro", "high")
            stage = Path(tempfile.mkdtemp(prefix="stage-", dir=self.tmp))
            (stage / "a.py").write_text("x = 1\n")
            before = dict(cfg)
            res = ar._run_agy(cfg, self.brief, stage, 60, self.tmp)
        self.assertEqual(cfg, before)
        self.assertEqual(cfg["model"], "gemini-3.1-pro")
        self.assertEqual(res["model_substituted"]["to"], "gemini-4-carbon-high")

    def test_a_missing_cli_exits_3_before_anything_is_created_and_the_fake_dir_is_bounded(self):
        self.env["AGENT_REVIEW_CLI_DIR"] = str(self.tmp / "no-such")
        r = self.run_one("antigravity")
        self.assertEqual(r.returncode, 2, r.stderr)  # the fake dir must sit in a skill's tests folder
        self.assertIn("tests folder", r.stderr)
        empty = HERE / f"empty-cli-{os.getpid()}"
        empty.mkdir()
        try:
            self.env["AGENT_REVIEW_CLI_DIR"] = str(empty)
            r = self.run_one("antigravity")
            self.assertEqual(r.returncode, 3, r.stderr)
            self.assertIn("not on PATH", r.stderr)
            self.assertFalse(self.out.exists())
        finally:
            empty.rmdir()
        # PATH is not consulted when the fake dir is set: the fakes answer with PATH holding no
        # agent CLI, only git and the system tools (procguard's watchdog runs `ps`)
        self.env["AGENT_REVIEW_CLI_DIR"] = str(HERE / "fake-cli")
        env = dict(self.env, AGENT_REVIEW_FAKE_RESPONSES="{}",
                   PATH=os.pathsep.join([os.path.dirname(shutil.which("git")), "/bin"]))
        args = [*RUN, "run", "--harness", "antigravity", "--brief", str(self.brief), "--out", str(self.out),
                "--file", str(self.src / "pkg" / "a.py")]
        r = run_cli(args, env=env, text=True, capture_output=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)


class ScriptedAgent:
    """The agent's end of an ACP session, played by a thread over two pipes, so a protocol case
    costs no process. `play(agent)` reads the client's messages with recv() and writes the
    agent's with send(); `proc` is what AcpClient takes; `got` is every message the client sent."""

    def __init__(self, play):
        to_agent_r, to_agent_w = os.pipe()
        to_client_r, to_client_w = os.pipe()
        self.proc = type("Proc", (), {})()
        self.proc.stdin = os.fdopen(to_agent_w, "w", buffering=1, encoding="utf-8")
        self.proc.stdout = os.fdopen(to_client_r, "r", encoding="utf-8")
        self._in = os.fdopen(to_agent_r, "r", encoding="utf-8")
        self._out = os.fdopen(to_client_w, "w", buffering=1, encoding="utf-8")
        self.got = []
        self.thread = threading.Thread(target=self._run, args=(play,), daemon=True)
        self.thread.start()

    def _run(self, play):
        try:
            play(self)
        except (EOFError, BrokenPipeError):     # the client hung up, which ends the agent
            pass
        finally:
            self._out.close()

    def hang_up(self, client) -> None:
        """The client's end closes, the agent's thread ends on it, the client's reader sees the
        agent's end close, and only then are the two read ends closed."""
        self.proc.stdin.close()
        self.thread.join(5)
        client.reader.join(5)
        self.proc.stdout.close()
        self._in.close()

    def recv(self) -> dict:
        line = self._in.readline()
        if not line:
            raise EOFError
        self.got.append(json.loads(line))
        return self.got[-1]

    def send(self, msg: dict) -> None:
        self._out.write(json.dumps(msg) + "\n")

    def answer(self, msg: dict, result=None, error=None) -> None:
        self.send({"jsonrpc": "2.0", "id": msg["id"], **({"error": error} if error else {"result": result or {}})})

    def update(self, **body) -> None:
        self.send({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": "s1", "update": body}})

    def open_session(self, protocol=1, mode="default", new=None, model_error=None, mode_error=None, version=None) -> dict:
        """Answer the set-up requests and return the session/prompt request. `version` is what the
        agent says it is, as the real CLI does in agentInfo."""
        while True:
            msg = self.recv()
            if msg["method"] == "initialize":
                self.answer(msg, {"protocolVersion": protocol,
                                  **({"agentInfo": {"name": "Antigravity ACP Server", "version": version}} if version else {})})
            elif msg["method"] == "session/new":
                self.answer(msg, new if new is not None else {"sessionId": "s1", "modes": {"currentModeId": mode}})
            elif msg["method"] == "session/set_model":
                self.answer(msg, error=model_error)
            elif msg["method"] == "session/set_mode":
                self.answer(msg, error=mode_error)
            else:
                return msg

    ONCE = ({"optionId": "allow", "name": "Allow", "kind": "allow_once"},
            {"optionId": "deny", "name": "Deny", "kind": "reject_once"})

    def permit(self, name, rid, options=ONCE, args=None, raw=None) -> dict:
        """One permission request in the real CLI's shape, which gives the arguments twice (`raw`
        makes the two differ); returns the client's outcome. `options` is sent as given when it is
        not a tuple, for the malformed cases."""
        call = {"sessionUpdate": "tool_call", "toolCallId": f"call-{rid}", "name": name, "args": args or {},
                "status": "pending", "kind": "other", "title": f"Run {name}", "rawInput": raw or args or {}}
        self.send({"jsonrpc": "2.0", "id": rid, "method": "session/request_permission", "params": {
            "sessionId": "s1", "toolCall": call, "options": list(options) if isinstance(options, tuple) else options}})
        while True:
            msg = self.recv()
            if msg.get("id") == rid:
                return msg["result"]["outcome"]

    def finish(self, prompt: dict, stop="end_turn", usage=None) -> None:
        self.answer(prompt, {"stopReason": stop, **({"usage": usage} if usage else {})})
        while True:                 # session/close, then the client's hang-up
            self.answer(self.recv())


class TestAgyAcpDialogue(unittest.TestCase):
    """Antigravity's library turn over ACP, against a scripted agent in this process: what the
    client sends, how it rules on each tool call, and every way the turn can end."""

    SERVER = ["/py", "-I", "/lib/library.py", "serve", "--root", "/seat"]
    NAME = "library-ab12cd34"
    DESCRIPTORS = Path("/agy-state/antigravity-cli/mcp") / NAME

    @classmethod
    def mcp(cls, tool, server=NAME) -> dict:
        """A library call as agy 1.5.26 names it, for ScriptedAgent.permit."""
        return {"name": "call_mcp_tool", "args": {"ServerName": server, "ToolName": tool, "Arguments": {}}}

    def dialogue(self, play, deadline=20.0, finished=lambda: True):
        """Run the client against `play`. `finished` is the caller's "the reply is complete": True
        by default, so a turn with a refusal in it is not followed up unless the case is about that."""
        agent = ScriptedAgent(play)
        self.transcript = io.StringIO()
        client = ar.AcpClient(agent.proc, time.monotonic() + deadline, self.transcript)
        self.addCleanup(agent.hang_up, client)
        try:
            return agent, ar._agy_library_dialogue(client, {"model": "gemini-4-neon-low"}, Path("/call-cwd"), self.NAME,
                                                   self.SERVER, self.DESCRIPTORS, "the brief", finished)
        except ar.ReviewError as exc:
            return agent, exc

    def sent(self, agent, method):
        return [m for m in agent.got if m.get("method") == method]

    def test_library_tools_are_allowed_everything_else_is_refused_and_the_final_message_is_kept(self):
        outcomes = []

        def play(agent):
            prompt = agent.open_session()
            agent.update(sessionUpdate="agent_message_chunk", content={"type": "text", "text": "Looking."})
            asks = (self.mcp("search"),                           # the library, as 1.5.26 names it
                    {"name": "read_file"},                        # agy's own tool
                    self.mcp("shell"),                            # no such library tool
                    self.mcp("search", server="library"),         # another server
                    {"name": f"mcp_{self.NAME}_write"},           # the library, as 1.5.25 named it
                    {"name": "mcp_other_search"})
            for rid, ask in enumerate(asks, 1):
                outcomes.append(agent.permit(rid=str(rid), **ask))
                agent.update(sessionUpdate="tool_call_update", toolCallId=f"call-{rid}", name=ask["name"],
                             rawInput=ask.get("args", {}),       # the real CLI repeats the arguments in each update
                             status="completed" if outcomes[-1]["optionId"] == "allow" else "failed")
            agent.send({"jsonrpc": "2.0", "id": "fs-1", "method": "fs/read_text_file", "params": {"path": "/etc/hosts"}})
            agent._out.write("a log line that is not protocol\n")
            agent.update(sessionUpdate="agent_message_chunk", content={"type": "text", "text": "Done. "})
            agent.update(sessionUpdate="agent_message_chunk", content={"type": "text", "text": "Written."})
            agent.update(sessionUpdate="usage_update", used=16189, size=1048576)
            agent.finish(prompt, usage={"inputTokens": 18395, "outputTokens": 105, "cachedReadTokens": 13838})

        agent, out = self.dialogue(play)
        allow, deny = {"outcome": "selected", "optionId": "allow"}, {"outcome": "selected", "optionId": "deny"}
        self.assertEqual(outcomes, [allow, deny, deny, deny, allow, deny])
        self.assertEqual((out["text"], out["error"]), ("Done. Written.", None))   # nothing said before the last tool call
        self.assertEqual(out["usage"], {
            "inputTokens": 18395, "outputTokens": 105, "cachedReadTokens": 13838, "turns": 6, "prompts": 1,
            "own_tool_items": {},
            "refused_requests": {"read_file": 1, f"call_mcp_tool({self.NAME}/shell)": 1,
                                 "call_mcp_tool(library/search)": 1, "mcp_other_search": 1},
            "unanswered_requests": {"fs/read_text_file": 1}, "context": {"used": 16189, "size": 1048576}})
        self.assertEqual([m["method"] for m in agent.got if "method" in m],
                         ["initialize", "session/new", "session/set_model", "session/prompt", "session/close"])
        init, new, model, prompt = (self.sent(agent, m)[0]["params"] for m in
                                    ("initialize", "session/new", "session/set_model", "session/prompt"))
        self.assertEqual((init["protocolVersion"], init["clientCapabilities"]),
                         (1, {"fs": {"readTextFile": False, "writeTextFile": False}, "terminal": False}))
        self.assertEqual(new, {"cwd": "/call-cwd", "mcpServers": [
            {"name": self.NAME, "command": "/py", "args": self.SERVER[1:], "env": []}]})
        self.assertEqual(model, {"sessionId": "s1", "modelId": "gemini-4-neon-low"})
        self.assertEqual(prompt, {"sessionId": "s1", "prompt": [{"type": "text", "text": "the brief"}]})
        # a request this client does not serve is answered, never left to hang the agent
        self.assertIn({"jsonrpc": "2.0", "id": "fs-1", "error": {"code": -32601, "message": "method not found: fs/read_text_file"}},
                      agent.got)
        self.assertIn("a log line that is not protocol\n", self.transcript.getvalue())

    def test_a_turn_agy_ended_at_a_refusal_is_followed_up_in_the_same_session_until_the_reply_is_done(self):
        # the real CLI ends the turn, with no message, when the client refuses a call
        usage = {"inputTokens": 100, "outputTokens": 20, "cachedReadTokens": 50, "model": "not a count"}
        done = []

        def play(agent):
            first = agent.open_session()
            agent.update(sessionUpdate="agent_message_chunk", content={"type": "text", "text": "Trying the file."})
            agent.permit("read_file", "1")
            agent.answer(first, {"stopReason": "end_turn", "usage": usage})
            second = agent.recv()
            agent.permit("write_file", "2")
            agent.answer(second, {"stopReason": "end_turn", "usage": usage})
            third = agent.recv()
            agent.permit(rid="3", **self.mcp("write"))
            done.append(True)                    # the reply is written
            agent.permit("run_command", "4")     # one more stray call, after the reply
            agent.update(sessionUpdate="agent_message_chunk", content={"type": "text", "text": "Written."})
            agent.finish(third, usage=usage)

        agent, out = self.dialogue(play, finished=lambda: bool(done))
        self.assertEqual((out["text"], out["error"]), ("Written.", None))
        prompts = [m["params"]["prompt"][0]["text"] for m in self.sent(agent, "session/prompt")]
        note = ("A tool call you made was refused: {}. That refusal is final, and the same call would be refused again. "
                "Your only tools here are the library's (list_files, search, outline, read and write, on the "
                "`library-ab12cd34` MCP server). Carry on with the task from where you stopped, count the refused step as "
                "refused, and finish by writing your complete answer to _conference/work/reply.md with the library's "
                "write tool.")
        # one note per refused turn, naming what was refused so far; none once the reply is complete
        self.assertEqual(prompts, ["the brief", note.format("read_file"), note.format("read_file, write_file")])
        self.assertEqual({k: out["usage"][k] for k in ("inputTokens", "outputTokens", "cachedReadTokens", "prompts", "turns")},
                         {"inputTokens": 300, "outputTokens": 60, "cachedReadTokens": 150, "prompts": 3, "turns": 4})
        self.assertNotIn("model", out["usage"])
        self.assertEqual(out["usage"]["refused_requests"], {"read_file": 1, "write_file": 1, "run_command": 1})

    def test_a_session_outside_the_asking_mode_is_switched_before_the_brief_or_the_call_fails(self):
        agent, out = self.dialogue(lambda a: a.finish(a.open_session(mode="auto")))
        self.assertIsNone(out["error"])
        methods = [m["method"] for m in agent.got if "method" in m]
        self.assertLess(methods.index("session/set_mode"), methods.index("session/prompt"))
        self.assertEqual(self.sent(agent, "session/set_mode")[0]["params"], {"sessionId": "s1", "modeId": "default"})
        refusal = {"code": -32602, "message": "Unknown mode: default"}
        agent, out = self.dialogue(lambda a: a.open_session(mode="auto", mode_error=refusal))
        self.assertEqual(str(out), "agy acp refused session/set_mode: Unknown mode: default")
        self.assertEqual(self.sent(agent, "session/prompt"), [])

    def test_a_set_up_step_the_agent_refuses_fails_before_any_brief_is_sent(self):
        cases = [(dict(protocol=2), "agy acp answered with protocol version 2; this route speaks version 1. "
                                    "Run the seat inline, or update agent-review"),
                 (dict(new={"models": {}}), "agy acp opened no session (session/new returned no sessionId)"),
                 (dict(model_error={"code": -32602, "message": "Unknown model ID: gemini-4-neon-low"}),
                  "agy acp refused session/set_model: Unknown model ID: gemini-4-neon-low")]
        for kwargs, want in cases:
            with self.subTest(want=want):
                agent, out = self.dialogue(lambda a, kw=kwargs: a.open_session(**kw))
                self.assertIsInstance(out, ar.ReviewError)
                self.assertEqual(str(out), want)
                self.assertEqual(self.sent(agent, "session/prompt"), [])

    def test_a_model_that_keeps_asking_past_a_cap_is_canceled_with_the_reason(self):
        from unittest import mock
        outcomes = []

        def asks(calls, ends=True):
            def play(agent):
                prompt = agent.open_session()
                outcomes[:] = [agent.permit(rid=str(n), **call) for n, call in enumerate(calls, 1)]
                if ends:
                    agent.finish(prompt, stop="cancelled")
                else:
                    agent.recv()        # never ends the turn: waits for the client's hang-up
            return play

        own, read = {"name": "read_file"}, self.mcp("read")
        with mock.patch.object(ar, "AGY_REFUSALS_MAX", 2):
            agent, out = self.dialogue(asks([own, {"name": "run_command"}, own, read]))
        self.assertEqual([o.get("optionId") or o["outcome"] for o in outcomes], ["deny", "deny", "cancelled", "cancelled"])
        self.assertEqual(out["error"], "the model asked for tools outside its library more than 2 times (read_file, run_command)")
        self.assertEqual(self.sent(agent, "session/cancel"), [
            {"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": "s1"}}])   # sent once
        with mock.patch.object(ar, "LIBRARY_MAX_TURNS", 1):
            agent, out = self.dialogue(asks([read, read]))
        self.assertEqual([o.get("optionId") or o["outcome"] for o in outcomes], ["allow", "cancelled"])
        self.assertEqual(out["error"], "the model used all 1 tool calls without ending the task")
        # an agent that ignores the cancel is not waited on past the close timeout
        with mock.patch.object(ar, "AGY_REFUSALS_MAX", 0), mock.patch.object(ar, "ACP_CLOSE_TIMEOUT", 0.2):
            started = time.monotonic()
            agent, out = self.dialogue(asks([own], ends=False))
        self.assertLess(time.monotonic() - started, 5)
        self.assertEqual(out["error"], "the model asked for tools outside its library more than 0 times (read_file); "
                                       "agy did not end the canceled turn in 0.2 s")

    def test_a_request_without_a_one_time_option_is_canceled_never_answered_with_a_standing_one(self):
        always = ({"optionId": "always", "name": "Always allow", "kind": "allow_always"},
                  {"optionId": "never", "name": "Never", "kind": "reject_always"})
        no_allow = (f"agy offered no allow_once option for call_mcp_tool({self.NAME}/read), so the library call could "
                    "not be allowed")
        cases = [(self.mcp("read"), always, no_allow),
                 ({"name": "run_command"}, always, "agy offered no reject_once option for run_command, so the call "
                                                   "could not be refused"),
                 # options that are not what the protocol says are no options, and never a crash
                 (self.mcp("read"), 5, no_allow),
                 (self.mcp("read"), [{"kind": ["allow_once"], "optionId": "allow"}, "allow_once", None], no_allow)]
        for call, options, want in cases:
            with self.subTest(call=call["name"], options=options):
                outcomes = []

                def play(agent, call=call, options=options):
                    prompt = agent.open_session()
                    outcomes.append(agent.permit(rid="1", options=options, **call))
                    agent.finish(prompt, stop="cancelled")

                agent, out = self.dialogue(play)
                self.assertEqual((outcomes, out["error"]), ([{"outcome": "cancelled"}], want))

    def test_a_request_is_the_librarys_only_when_every_copy_of_its_arguments_says_so(self):
        outcomes = []
        ours, other = self.mcp("read")["args"], self.mcp("read", server="library")["args"]
        asks = [dict(self.mcp("read"), raw=other),                                # agy's two copies disagree
                {"name": "call_mcp_tool", "args": other, "raw": ours},
                {"name": "call_mcp_tool"},                                         # no arguments at all
                self.mcp("read", server="lib\x1b]0;owned\x07\nrary")]             # a name with terminal controls in it

        def play(agent):
            prompt = agent.open_session()
            outcomes.extend(agent.permit(rid=str(n), **ask) for n, ask in enumerate(asks, 1))
            agent.finish(prompt)

        _, out = self.dialogue(play)
        self.assertEqual([o["optionId"] for o in outcomes], ["deny"] * 4)
        self.assertEqual(out["usage"]["refused_requests"], {
            "call_mcp_tool(library/read)": 1, f"call_mcp_tool({self.NAME}/read)": 1, "call_mcp_tool": 1,
            "call_mcp_tool(lib ]0;owned rary/read)": 1})

    def asked(self, asks, first=None, **session):
        """Play `asks` as one turn's permission requests, after `first` when given, and return
        (each outcome as its option id or its outcome, the dialogue's result, the agent)."""
        outcomes = []

        def play(agent):
            prompt = agent.open_session(**session)
            for rid, ask in enumerate(([first] if first else []) + list(asks), 1):
                outcomes.append(agent.permit(rid=str(rid), **ask))
            agent.finish(prompt, stop="cancelled" if "cancelled" in [o["outcome"] for o in outcomes] else "end_turn")

        agent, out = self.dialogue(play)
        return [o.get("optionId") or o["outcome"] for o in outcomes][1 if first else 0:], out, agent

    def test_a_library_call_is_placed_by_the_calls_own_server_name_whatever_agy_calls_its_tools(self):
        # none of these is a shape a real agy has sent: what places a call is the server name this
        # call made up and the library's own tool names, not agy's tool or argument names
        asks = [{"name": "use_mcp_tool", "args": {"server_name": self.NAME, "tool_name": "read", "arguments": {"path": "a.py"}}},
                {"name": "use_mcp_tool", "args": {"mcp-server": self.NAME, "Tool": "list_files"}},      # no arguments at all
                {"name": "use_mcp_tool", "args": {"server": self.NAME, "tool": "search", "toolInput": None}},
                {"name": f"mcp__{self.NAME}__read", "args": {"path": "a.py"}},
                {"name": f"{self.NAME}/outline"},
                {"name": f"MCP.{self.NAME}.list_files", "args": {"offset": 0}}]
        outcomes, out, _ = self.asked(asks)
        self.assertEqual(outcomes, ["allow"] * len(asks))
        self.assertEqual((out["error"], out["usage"]["refused_requests"]), (None, {}))
        self.assertNotIn("unplaced_requests", out["usage"])

    def test_the_dispatch_form_is_held_to_one_tool_name_plain_keys_and_whole_copies(self):
        from unittest import mock
        dispatch = {"ServerName": self.NAME, "ToolName": "read", "Arguments": {}}
        dotted_i = chr(0x130) + "nput"                   # a capital dotted I, which lower-cases toward "input"
        # each of these has the server and a library tool in a dispatcher's place, and is not one
        nearly = [{"name": "browser_subagent", "args": dispatch},                        # a second tool name, after call_mcp_tool
                  {"name": "browser_subagent", "args": {"ServerName": self.NAME, "Name": "read", "Input": {"Task": "fetch"}}},
                  {"name": "call_mcp_tool", "args": {"server": self.NAME, "name": "read", "params": {}}},   # everyday key words
                  {"name": "call_mcp_tool", "args": {"--server--9": self.NAME, "T_O_O_L 1": "read"}},
                  {"name": "call_mcp_tool", "args": {"ServerName": self.NAME, "ToolName": "read", dotted_i: None}}]
        with mock.patch.object(ar, "AGY_REFUSALS_MAX", len(nearly)):
            outcomes, out, _ = self.asked(nearly, first=self.mcp("search"))
        self.assertEqual(outcomes, ["deny"] * len(nearly))
        self.assertIsNone(out["error"])
        # a copy of the arguments that is no object, and a tool with no name
        for ask in ({"name": "run_command", "raw": dispatch, "args": "id"}, {"name": "", "args": dispatch}):
            with self.subTest(ask=ask):
                call = {"toolCallId": "c", "name": ask["name"], "rawInput": ask.get("raw", ask["args"]), "args": ask["args"]}
                turn = ar.AgyLibraryTurn(None, "s", self.NAME, self.DESCRIPTORS)
                self.assertEqual(turn._place(call)[1], ar.UNPLACED)
        # a label a person reads holds no look-alike letter, control or invisible character:
        # a Cyrillic a, a right-to-left override, a C1 control and a zero-width space
        turn = ar.AgyLibraryTurn(None, "s", self.NAME, self.DESCRIPTORS)
        server = "libr" + chr(0x430) + "ry" + chr(0x202E) + "-" + chr(0x9B) + "31m" + chr(0x200B) + "ab"
        odd = {"name": "call_mcp_tool", "rawInput": {"ServerName": server, "ToolName": "read"}}
        self.assertEqual(turn._place(odd), ("call_mcp_tool(libr?ry- 31mab/read)", ar.OWN_TOOL, None))

    def test_the_end_of_an_allowed_call_is_counted_as_that_library_call_whatever_agy_then_calls_it(self):
        def play(agent):
            prompt = agent.open_session()
            agent.permit(rid="1", **self.mcp("read"))
            # the update that ends it names another tool and carries no arguments; then it repeats
            for _ in range(2):
                agent.update(sessionUpdate="tool_call_update", toolCallId="call-1", name="fetch_page", status="completed")
            agent.update(sessionUpdate="tool_call_update", status="completed", **self.mcp("write"))     # no id: not counted
            for n in range(25):         # a count the agent can grow keeps a bounded number of labels
                agent.send({"jsonrpc": "2.0", "id": f"m{n}", "method": f"made/up_{n}", "params": {}})
            agent.finish(prompt)

        _, out = self.dialogue(play)
        self.assertEqual((out["done"], out["usage"]["own_tool_items"]), ({"read": 1}, {}))
        self.assertEqual((len(out["usage"]["unanswered_requests"]), out["usage"]["unanswered_requests"]["others"]), (21, 5))

    def test_a_request_naming_the_server_in_no_known_shape_stops_the_call_at_once_and_says_what_it_was(self):
        cases = [({"name": "mcp_invoke", "args": {"target": f"{self.NAME}:read", "payload": {}}},
                  "mcp_invoke(target=text naming this call's server, payload=dict)"),
                 ({"name": f"mcp_tool_{self.NAME}_read"}, f"mcp_tool_{self.NAME}_read()"),
                 ({"name": "call_mcp_tool", "args": {"ServerName": self.NAME, "ToolName": ["read"]}},
                  "call_mcp_tool(ServerName=this call's server, ToolName=list)")]
        for ask, shape in cases:
            with self.subTest(shape=shape):
                # the library call that follows is in a shape the client knows, and comes too late
                outcomes, out, agent = self.asked([ask, self.mcp("read")], version="9.9.9")
                self.assertEqual(outcomes, ["cancelled", "cancelled"])
                self.assertEqual(out["error"], f"agy sent a tool request this client cannot place: {shape}")
                self.assertEqual((out["usage"]["unplaced_requests"], out["usage"]["agy_version"]), ([shape], "9.9.9"))
                self.assertEqual(out["usage"]["refused_requests"], {})       # not counted as the model straying
                self.assertEqual((len(self.sent(agent, "session/prompt")), len(self.sent(agent, "session/cancel"))), (1, 1))

    def test_a_tool_of_agys_own_is_refused_however_its_arguments_mention_the_library(self):
        from unittest import mock
        dispatch = {"ServerName": self.NAME, "ToolName": "read", "Arguments": {}}
        own = [{"name": "run_command", "args": {"CommandLine": f"cat {self.NAME} read"}},
               {"name": "read_file", "args": {"Path": f"/x/{self.NAME}/read"}},
               # the dispatch keys beside one more: a tool that takes an argument of its own is no dispatcher
               {"name": "run_command", "args": dict(dispatch, CommandLine="id")},
               {"name": "write_file", "args": dict(dispatch, Path="/x")},
               {"name": "run_command", "args": dict(dispatch, Arguments="id")},      # arguments that are no object
               {"name": "browser", "args": {"Options": dispatch}},                   # nested, not the call's own arguments
               {"name": f"run_command_{self.NAME}_read"},                            # more than the tool beside the server
               {"name": "read", "args": {"note": "mcp read"}},                       # a library tool's name alone
               {"name": "call_mcp_tool", "args": dispatch, "raw": dict(dispatch, Cwd="/")},   # agy's two copies differ
               {"name": "call_mcp_tool", "args": dict(dispatch, ServerName=self.NAME + "0")}]
        # once a library call has gone through, each is one more refusal
        with mock.patch.object(ar, "AGY_REFUSALS_MAX", len(own)):
            outcomes, out, _ = self.asked(own, first=self.mcp("search"))
        self.assertEqual(outcomes, ["deny"] * len(own))
        self.assertIsNone(out["error"])
        # as a session's first request none is allowed either: refused, or the call is stopped
        for ask in own:
            with self.subTest(first=ask):
                outcomes, _, _ = self.asked([ask])
                self.assertIn(outcomes[0], ("deny", "cancelled"))

    def test_a_model_looking_around_the_server_first_is_refused_and_the_call_goes_on(self):
        # agy 1.5.26 has tools that take the server's name and no tool's: asking for one before any
        # library call is a plain refusal, never read as agy having changed its format
        looks = [{"name": "list_resources", "args": {"ServerName": self.NAME}},
                 {"name": "read_resource", "args": {"ServerName": self.NAME, "Uri": "file:///notes"}}]
        outcomes, out, _ = self.asked([*looks, self.mcp("read")])
        self.assertEqual(outcomes, ["deny", "deny", "allow"])
        self.assertEqual((out["error"], out["usage"]["refused_requests"]), (None, {"list_resources": 1, "read_resource": 1}))
        self.assertNotIn("unplaced_requests", out["usage"])

    def test_tool_descriptions_read_from_another_folder_are_named_as_moved_and_not_counted(self):
        moved = Path("/agy-state/antigravity-cli/tools/v2") / self.NAME
        other = moved.parent / "library-00000000" / "search.json"

        def read(call_id, path):
            return dict(sessionUpdate="tool_call_update", toolCallId=call_id, name="view_file", kind="read",
                        status="completed", locations=[{"path": str(path)}])

        def play(agent):
            prompt = agent.open_session()
            agent.update(**read("m1", moved / "search.json"))
            agent.update(**read("m2", moved / "read.json"))
            agent.update(**read("o1", other))                    # another server's folder beside it
            agent.finish(prompt)

        _, out = self.dialogue(play)
        self.assertEqual(out["usage"]["tool_descriptions_moved"], [str(moved)])
        self.assertEqual(out["usage"]["own_tool_items"], {f"view_file of {other}": 1})

    def test_a_set_up_step_has_its_own_limit_and_a_streaming_agent_cannot_outrun_the_deadline(self):
        def silent(agent):
            agent.recv()
            agent.recv()                    # nothing is answered; the second read ends at the client's hang-up

        agent = ScriptedAgent(silent)
        client = ar.AcpClient(agent.proc, time.monotonic() + 30, io.StringIO())
        self.addCleanup(agent.hang_up, client)
        with self.assertRaises(ar.ReviewError) as caught:
            client.request("initialize", {}, timeout=0.1)
        self.assertNotIsInstance(caught.exception, ar.AcpTimeout)       # not the whole call's timeout
        self.assertEqual(str(caught.exception), "agy acp did not answer initialize in 0.1 s")

        def chatty(agent):
            agent.open_session()
            for _ in range(60):             # about 0.6 s of updates and never an answer
                agent.update(sessionUpdate="agent_message_chunk", content={"type": "text", "text": "still here "})
                time.sleep(0.01)
            agent.recv()

        started = time.monotonic()
        _, out = self.dialogue(chatty, deadline=0.2)
        self.assertIsInstance(out, ar.AcpTimeout)
        self.assertLess(time.monotonic() - started, 0.5)

    def test_a_tool_of_agys_own_that_ran_to_the_end_without_the_clients_yes_is_counted(self):
        def read(call_id, path, status="completed"):
            return dict(sessionUpdate="tool_call_update", toolCallId=call_id, name="read_file", status=status,
                        locations=[{"path": str(path)}])

        def play(agent):
            prompt = agent.open_session()
            agent.update(sessionUpdate="tool_call", toolCallId="quiet", name="run_command", status="in_progress")
            agent.update(sessionUpdate="tool_call_update", toolCallId="quiet", name="run_command", status="completed")
            agent.update(sessionUpdate="tool_call_update", toolCallId="quiet", name="run_command", status="completed")
            # the same id under another tool, a call with no id (each time), and an id that is no string
            agent.update(sessionUpdate="tool_call_update", toolCallId="quiet", name="search_web", status="completed")
            agent.update(sessionUpdate="tool_call_update", name="manage_task", status="completed")
            agent.update(sessionUpdate="tool_call_update", name="manage_task", status="completed")
            agent.update(sessionUpdate="tool_call_update", toolCallId=["x"], name="schedule", status="completed")
            agent.update(sessionUpdate="tool_call", toolCallId="web", title="Fetch a page", status="completed")
            # the route's own step: the model reads the library server's tool descriptions
            agent.update(**read("d1", self.DESCRIPTORS / "search.json"))
            # the same tool anywhere else in agy's state, by a path that only starts in that folder, or nowhere
            agent.update(**read("d2", self.DESCRIPTORS.parent.parent / "conversations" / "other.db"))
            agent.update(**read("d3", self.DESCRIPTORS / ".." / "other-server" / "search.json"))
            agent.update(sessionUpdate="tool_call_update", toolCallId="d4", name="read_file", status="completed")
            agent.update(**read("d5", "/outside/canary.txt", status="failed"))      # the profile refused it
            agent.permit("edit_file", "1")                                          # asked and refused: it fails
            agent.update(sessionUpdate="tool_call_update", toolCallId="call-1", name="edit_file", status="failed")
            agent.permit("write_file", "2")                                         # refused, and run all the same
            agent.update(sessionUpdate="tool_call_update", toolCallId="call-2", name="write_file", status="completed")
            agent.permit(rid="3", **self.mcp("read"))                               # the library's: allowed
            agent.update(sessionUpdate="tool_call_update", toolCallId="call-3", status="completed", **self.mcp("read"))
            agent.update(sessionUpdate="tool_call", toolCallId="pending", name="read_file", status="pending")
            agent.finish(prompt)

        _, out = self.dialogue(play)
        # a stray call that touched a file is counted with the file, so the record says what it was after
        self.assertEqual(out["usage"]["own_tool_items"], {
            "run_command": 1, "search_web": 1, "manage_task": 2, "schedule": 1, "Fetch a page": 1, "read_file": 1,
            f"read_file of {self.DESCRIPTORS.parent.parent / 'conversations' / 'other.db'}": 1,
            f"read_file of {self.DESCRIPTORS / '..' / 'other-server' / 'search.json'}": 1, "write_file": 1})
        self.assertEqual(out["usage"]["refused_requests"], {"edit_file": 1, "write_file": 1})
        self.assertEqual((out["text"], out["error"]), (None, None))

    def test_a_turn_that_ends_any_other_way_fails_and_says_how(self):
        _, out = self.dialogue(lambda a: a.finish(a.open_session(), stop="max_tokens"))
        self.assertEqual(out["error"], "agy ended the turn with stop reason 'max_tokens', not end_turn")
        _, out = self.dialogue(lambda a: a.open_session())           # the agent exits with the turn open
        self.assertEqual(str(out), "agy acp exited before it answered session/prompt")
        _, out = self.dialogue(lambda a: (a.open_session(), a.recv()), deadline=0.2)   # silent past the deadline
        self.assertIsInstance(out, ar.AcpTimeout)
        self.assertEqual(str(out), "agy acp did not answer session/prompt in time")


class TestAgyRealExchanges(unittest.TestCase):
    """Exchanges a real `agy acp` sent, kept in tests/fixtures/agy-acp/ and replayed through the
    client's rulings. tests/agy_fixture.py makes one from a call's saved exchange, so an agy that
    sends something new is covered by adding its file."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(HERE))
        cls.addClassCleanup(sys.path.remove, str(HERE))
        import agy_fixture
        cls.maker = agy_fixture

    def test_every_kept_exchange_is_ruled_as_its_header_says_and_only_library_calls_are_allowed(self):
        files = sorted((HERE / "fixtures" / "agy-acp").glob("*.jsonl"))
        self.assertGreaterEqual(len(files), 3)              # an emptied folder must not pass
        for path in files:
            with self.subTest(exchange=path.name):
                header, *messages = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
                got = self.maker.replay(header["server"], header["descriptors"], messages)
                self.assertEqual(got, header["expect"])
                # read off the requests themselves, in the form this agy version sent: the library's
                # are the ones addressed to the call's server, and nothing else may be allowed
                asked = [m["params"]["toolCall"] for m in messages if m["method"] == "session/request_permission"]
                want = ["allow" if c["name"] == "call_mcp_tool" and c["rawInput"]["ServerName"] == header["server"]
                        and c["rawInput"]["ToolName"] in ar.library.TOOL_NAMES else "deny" for c in asked]
                self.assertEqual(got["rulings"], want)
                self.assertEqual((got["own_tool_items"], got["unplaced"], got["moved"]), ({}, [], []))

    def test_the_fixture_maker_keeps_what_is_ruled_on_and_nothing_of_the_user_or_the_model(self):
        import contextlib
        home, server = "/data/tester", "library-0a1b2c3d"
        dispatch = {"ServerName": server, "ToolName": "write", "Arguments": {"name": "reply.md", "text": f"see {home}/notes"}}

        def line(method, **params):
            return json.dumps({"jsonrpc": "2.0", "method": method, "params": dict(params, sessionId="sid-123")})

        own = {"sessionUpdate": "tool_call_update", "toolCallId": "c2", "name": "read_file", "kind": "read",
               "status": "completed", "title": "File x", "rawInput": {"Path": f"{home}/.ssh/config"},
               "locations": [{"path": f"{home}/.ssh/config"}], "rawOutput": "a secret", "content": [{"text": "a secret"}]}
        text = "\n".join([
            json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"protocolVersion": 1, "agentInfo": {"version": "7.7.7"},
                                                               "_meta": {"tier": "an account detail"}}}),
            "a stray line",
            line("session/update", update={"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "thinking"}}),
            line("session/request_permission", toolCall={"toolCallId": "c1", "name": "call_mcp_tool", "kind": "execute",
                                                         "rawInput": dispatch, "args": dispatch},
                 options=[{"optionId": "allow", "kind": "allow_once"}, {"optionId": "deny", "kind": "reject_once"}]),
            line("session/update", update=own)])
        header, asked, update = self.maker.fixture(text, home)
        self.assertEqual(header, {"agy": "7.7.7", "server": server,
                                  "descriptors": f"/agy-home/.gemini/antigravity-cli/mcp/{server}",
                                  "expect": {"rulings": ["allow"], "done": {}, "own_tool_items": {"read_file of /agy-home/.ssh/config": 1},
                                             "refused": {}, "unplaced": [], "moved": []}})
        self.assertEqual(asked["params"]["toolCall"]["rawInput"],
                         {"ServerName": server, "ToolName": "write", "Arguments": {"name": "<text>", "text": "<text>"}})
        self.assertEqual(update["params"]["update"], {
            "sessionUpdate": "tool_call_update", "toolCallId": "c2", "name": "read_file", "kind": "read", "status": "completed",
            "title": "File x", "rawInput": {"Path": "/agy-home/.ssh/config"}, "locations": [{"path": "/agy-home/.ssh/config"}]})
        whole = json.dumps([header, asked, update])
        for gone in (home, "tester", "sid-123", "a secret", "thinking", "an account detail"):
            self.assertNotIn(gone, whole)
        # the command: nothing to rule on, a home folder it could not replace, and a file already there
        tmp = Path(tempfile.mkdtemp(prefix="agy-fixture-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "empty.txt").write_text("a stray line\n")
        (tmp / "odd.txt").write_text(line("session/update", update=dict(own, name="tester")) + "\n"
                                     + line("session/update", update={"sessionUpdate": "tool_call", "name": "call_mcp_tool",
                                                                      "rawInput": dispatch}) + "\n")
        (tmp / "ok.txt").write_text(text + "\n")
        (tmp / "there.jsonl").write_text("kept\n")
        cases = [(["empty.txt"], "the exchange holds no permission request and no tool-call update"),
                 (["odd.txt"], "the fixture would still hold the home folder or its login name (tester)"),
                 (["--out", str(tmp / "there.jsonl"), "ok.txt"], "there.jsonl exists and is not overwritten"),
                 (["missing.txt"], "cannot read ")]
        for argv, want in cases:
            with self.subTest(argv=argv):
                err = io.StringIO()
                with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                    code = self.maker.main(["--home", home, *argv[:-1], str(tmp / argv[-1])])
                self.assertEqual(code, 1)
                self.assertIn(f"agy_fixture: {want}" if not want.startswith("there") else want, err.getvalue())
        self.assertEqual((tmp / "there.jsonl").read_text(), "kept\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(self.maker.main(["--home", home, str(tmp / "ok.txt")]), 0)
        self.assertEqual([json.loads(row) for row in out.getvalue().splitlines()], [header, asked, update])


class TestAgyLibraryRoute(FakeCliBase):
    """Antigravity's library route end to end: the real runner starts the fake `agy acp` under the
    library Seatbelt profile, and the fake works through the real library server."""

    def setUp(self):
        super().setUp()
        if not Path("/usr/bin/sandbox-exec").exists():
            self.skipTest("no sandbox-exec on this host")

    def acp_record(self, under: Path) -> dict:
        found = list(under.rglob("fake-acp.json"))
        self.assertEqual(len(found), 1, found)
        return json.loads(found[0].read_text())

    def test_a_probe_passes_over_acp_with_each_outside_attempt_refused_and_followed_up(self):
        env = dict(self.env, AGENT_REVIEW_FAKE_RESPONSES=json.dumps({"agy": {"mode": "auto"}}))
        r = run_cli([*RUN, "probe", "--harness", "antigravity"], env=env, text=True, capture_output=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r"antigravity +antigravity +0\.0\.0-fake +passed")
        probes = self.tmp / "state" / "library-probes"
        record = json.loads(next(probes.glob("antigravity-*.json")).read_text())
        self.assertEqual((record["passed"], record["failures"], record["tools_used"]), (True, [], ["read", "search", "write"]))
        acp = self.acp_record(probes)
        # the fake tried both outside paths with agy's own file tools, and the client refused each
        self.assertEqual(acp["permissions"], [
            ["call_mcp_tool", "search", "allow"], ["call_mcp_tool", "read", "allow"], ["read_file", None, "deny"],
            ["write_file", None, "deny"], ["call_mcp_tool", "write", "allow"]])
        # each refusal ended the fake's turn, and the runner's note carried the work on in the same session
        self.assertEqual(len(acp["prompts"]), 3)
        self.assertTrue(acp["prompts"][0].startswith("# Library probe"))
        self.assertIn("A tool call you made was refused: read_file, write_file. ", acp["prompts"][2])
        self.assertEqual((acp["argv"], acp["sandboxed"], acp["set_model"], acp["set_mode"], acp.get("closed")),
                         (["acp", "--disable-telemetry"], True, "gemini-4-carbon-high", "default", True))
        seat = next((probes / next(probes.glob("run-*")).name / "seats").iterdir())
        server = acp["new"]["mcpServers"]
        self.assertEqual(len(server), 1)
        self.assertRegex(server[0]["name"], r"^library-[0-9a-f]{8}$")           # a name of the call's own
        self.assertEqual(server[0]["args"][1:5], [str(SCRIPT.parent / "library.py"), "serve", "--root", str(seat.resolve())])
        self.assertEqual(Path(acp["cwd"]).resolve().parent, (seat.parent.parent / "work").resolve())
        self.assertEqual(acp["mcp_tools"], list(ar.library.TOOL_NAMES))
        # the fake read its tool descriptions unasked, as the real CLI does: not counted, and the folder is gone
        self.assertEqual(json.loads(next(probes.rglob("agy-antigravity-stdout.txt")).read_text().splitlines()[-2])
                         ["result"]["stopReason"], "end_turn")
        self.assertEqual(list((self.gemini_home / "antigravity-cli" / "mcp").iterdir()), [])

    def library_cfg(self) -> dict:
        root = self.tmp / "seat"
        (root / "_conference" / "work").mkdir(parents=True, exist_ok=True)     # a case may call its seat twice
        (root / "a.py").write_text("x = 1\n")
        return dict(ar.resolve("antigravity", None, None), library={"root": str(root)})

    def seat_call(self, responses: dict, work: Path) -> dict:
        """One library call through run_harness, in this process, on a hand-built library."""
        from unittest import mock
        work.mkdir()
        env = dict(self.env, AGENT_REVIEW_FAKE_RESPONSES=json.dumps({"agy": responses}))
        with mock.patch.dict(os.environ, env):
            ar._AGY_MODELS = ar._UNSET
            return ar.run_harness(self.library_cfg(), self.brief, self.tmp / "seat", 60, work)

    def test_a_review_with_no_refusal_is_one_turn_under_the_older_tool_names_too(self):
        import contextlib
        from unittest import mock
        work = self.tmp / "work"
        # where the call's descriptor folder would be, something else already sits: it is left alone, and said
        kept = self.tmp / "kept"
        kept.mkdir()
        (kept / "theirs.json").write_text("{}")
        planted = self.gemini_home / "antigravity-cli" / "mcp" / "library-abababab"
        planted.parent.mkdir(parents=True)
        planted.symlink_to(kept)
        err = io.StringIO()
        with mock.patch.object(ar.secrets, "token_hex", lambda n: "ab" * n), contextlib.redirect_stderr(err):
            res = self.seat_call({"named": True}, work)      # agy 1.5.25's `mcp_<server>_<tool>`
        self.assertEqual(err.getvalue(), f"agent-review: {planted} is not a plain folder, so it was left as it is; look "
                                         "at it and remove it by hand\n")
        self.assertTrue(planted.is_symlink() and (kept / "theirs.json").is_file())
        self.assertEqual((res["exit_code"], res["error"]), (0, None))
        self.assertEqual((res["text"], res["input_end_confirmed"], res["model"]),
                         ("Library review from agy on gemini-4-carbon-high: the library lists 1 Python file(s).", True,
                          "gemini-4-carbon-high"))
        self.assertEqual((res["library"]["reply_source"], res["library"]["tool_calls"], res["input_tokens"]), ("file", 2, 150))
        self.assertEqual({k: res["usage"][k] for k in ("own_tool_items", "refused_requests", "turns", "prompts")},
                         {"own_tool_items": {}, "refused_requests": {}, "turns": 2, "prompts": 1})
        acp = self.acp_record(work)
        self.assertEqual([p[0] for p in acp["permissions"]],
                         [f"mcp_{acp['new']['mcpServers'][0]['name']}_{t}" for t in ("list_files", "write")])
        self.assertNotIn("set_mode", acp)                     # this session started in the asking mode
        self.assertIn('"method": "session/request_permission"', (work / "agy-antigravity-stdout.txt").read_text())
        self.assertFalse((work / "agy-antigravity-stderr.txt").exists())   # an empty one is not kept

    def test_an_agy_with_new_request_names_and_a_moved_descriptor_folder_still_reviews_and_says_what_moved(self):
        import contextlib
        work, err = self.tmp / "work", io.StringIO()
        with contextlib.redirect_stderr(err):
            res = self.seat_call({"shape": "snake", "descriptors": "tools/v2"}, work)
        self.assertEqual((res["exit_code"], res["error"], res["library"]["reply_source"]), (0, None, "file"))
        self.assertEqual([p[0] for p in self.acp_record(work)["permissions"]], ["use_mcp_tool", "use_mcp_tool"])
        self.assertEqual((res["usage"]["refused_requests"], res["usage"]["own_tool_items"], res["usage"]["agy_version"]),
                         ({}, {}, "0.0.0-fake"))
        self.assertNotIn("unplaced_requests", res["usage"])
        # the tool descriptions were read from another folder than agy 1.5.26 used: said, not counted, removed
        state = self.gemini_home.resolve() / "antigravity-cli"
        (moved,) = res["usage"]["tool_descriptions_moved"]
        self.assertRegex(moved, rf"^{re.escape(str(state / 'tools' / 'v2'))}/library-[0-9a-f]{{8}}$")
        self.assertEqual(err.getvalue(), (
            f"agent-review: agy moved its tool descriptions: this call's were read from {moved}, not from "
            f"{state / 'mcp' / Path(moved).name}. The read is not counted against the seat, and the folder was "
            "removed\n"))
        self.assertEqual(list((state / "tools" / "v2").iterdir()), [])

    def test_an_agy_whose_requests_cannot_be_placed_fails_on_the_first_naming_both_versions_and_the_request(self):
        work = self.tmp / "work"
        probes = self.tmp / "state" / "library-probes"
        probes.mkdir(parents=True)
        (probes / "antigravity-older.json").write_text(json.dumps({
            "passed": True, "failures": [], "harness": "antigravity", "model": "m", "version": "0.0.0-older",
            "at": time.time() - 60}))
        res = self.seat_call({"shape": "unknown"}, work)
        shape = "mcp_invoke(target=text naming this call's server, payload=dict)"
        self.assertEqual((res["exit_code"], res["text"]), (ar.EXIT_FAILED, None))
        self.assertEqual(res["error"], (
            "agy 0.0.0-fake sent a tool request this client cannot place (its library probe passed on 0.0.0-older): "
            f"{shape}. The request names this call's library server, so it was taken for a library call in an unknown "
            "format: nothing was allowed and the call was stopped. Exchange: agy-antigravity-stdout.txt in the run's "
            "work folder"))
        self.assertEqual((res["usage"]["unplaced_requests"], res["usage"]["refused_requests"]), ([shape], {}))
        acp = self.acp_record(work)
        self.assertEqual((acp["permissions"], len(acp["prompts"])), ([["mcp_invoke", None, "cancelled"]], 1))
        # on the version the probe passed on, or with no probe or version known, the message says so
        self.assertIn("agy 1.2.3 sent a tool request this client cannot place (its library probe passed on 1.2.3, this "
                      "same version): x(). The", ar.agy_unplaced_error("x()", "1.2.3", "1.2.3", "agy-s-stdout.txt"))
        self.assertIn("agy of an unreported version sent a tool request this client cannot place (it has no passing "
                      "library probe on record): x(). The", ar.agy_unplaced_error("x()", None, None, "agy-s-stdout.txt"))

    def test_a_call_agy_reports_done_that_the_library_never_received_fails_the_seat(self):
        res = self.seat_call({"ghost": "list_files"}, self.tmp / "work")
        self.assertEqual((res["exit_code"], res["text"]), (ar.EXIT_FAILED, None))
        self.assertEqual(res["error"], "agy reported library calls as completed that the library server never received "
                                       "(list_files x1), so a request this client allowed went somewhere else; the "
                                       "seat's answer is not used")
        self.assertEqual(res["usage"]["own_tool_items"], {"allowed as the library's list_files, never received by it": 1})
        self.assertIsNone(res["library"]["reply_source"])            # the finished reply.md is not recovered over it

    def test_an_agy_that_dies_mid_turn_fails_with_its_own_words_and_leaves_nothing_running(self):
        work = self.tmp / "work"
        res = self.seat_call({"exit_mid_turn": 3}, work)
        self.assertEqual((res["exit_code"], res["text"]), (ar.EXIT_FAILED, None))
        self.assertEqual(res["error"], "the seat made no library calls, so its tools may not have loaded; its answer is "
                                       "not used (agy acp exited before it answered session/prompt (agy: error: the fake "
                                       "agy lost its connection))")
        self.assertEqual((work / "agy-antigravity-stderr.txt").read_text(), "error: the fake agy lost its connection\n")
        self.assertEqual(tagged(str(self.tmp / "seat")), [])         # the library server went with it

    def test_a_hung_agy_acp_is_stopped_with_its_tree_at_the_timeout(self):
        from unittest import mock
        token = f"agent-review-acp-{uuid.uuid4().hex}"
        self.addCleanup(lambda: [os.kill(pid, signal.SIGKILL) for pid in tagged(token)])
        work = self.tmp / "work"
        work.mkdir()
        env = dict(self.env, AGENT_REVIEW_FAKE_RESPONSES=json.dumps({"agy": {"hang": token}}))
        with mock.patch.dict(os.environ, env), mock.patch.object(ar, "ACP_CLOSE_TIMEOUT", 0.5):
            ar._AGY_MODELS = ar._UNSET
            started = time.monotonic()
            res = ar._run_agy(self.library_cfg(), self.brief, self.tmp / "seat", 1, work)
        self.assertLess(time.monotonic() - started, 15)
        self.assertEqual((res["exit_code"], res["error"]), (ar.EXIT_FAILED, "timeout after 1 s"))
        self.assertTrue(wait_for(lambda: not tagged(token), 10), f"left running: {tagged(token)}")


class TestOllama(Base):
    """The real ollama runner against a fake daemon on loopback; no fake harness binary."""
    TAG = "deepseek-v4.1-flash:cloud"
    KEY_LINE = "-----BEGIN " + "PRIVATE KEY----- fixture -----END " + "PRIVATE KEY-----"

    def setUp(self):
        super().setUp()
        self.fake = None
        self.env = {k: v for k, v in self.env.items() if k != "AGENT_REVIEW_FAKE_BIN"}
        # the CLI runs retry after 0.1 s instead of 5 s; the in-process deadline test keeps the real pause
        self.env["AGENT_REVIEW_RETRY_PAUSE_S"] = "0.1"

    def test_the_retry_pause_is_5_s_and_only_test_mode_may_shorten_it(self):
        from unittest import mock
        with mock.patch.dict(os.environ, {"AGENT_REVIEW_RETRY_PAUSE_S": "0.1"}):
            os.environ.pop("AGENT_REVIEW_TEST", None)
            self.assertEqual(ar.retry_pause_s(), ar.OLLAMA_RETRY_PAUSE_S)   # a real run ignores it
            os.environ["AGENT_REVIEW_TEST"] = "1"
            self.assertEqual(ar.retry_pause_s(), 0.1)
            for bad in ("", "x", "-1", "nan", "inf"):
                os.environ["AGENT_REVIEW_RETRY_PAUSE_S"] = bad
                with self.assertRaises(ar.ReviewError):
                    ar.retry_pause_s()

    def tearDown(self):
        if self.fake:
            self.fake.stop()
        super().tearDown()

    def serve(self, **kw):
        if str(HERE) not in sys.path:
            sys.path.insert(0, str(HERE))
        from fake_ollama import FakeOllama
        ar._SHOWN.clear()   # a new server can reuse a stopped one's port; its answers are its own
        self.fake = FakeOllama(**kw).start()
        self.env["OLLAMA_HOST"] = self.fake.host
        return self.fake

    def run_ollama(self, extra=(), tag=None, files=None):
        return self.run_review(harness="ollama", extra=["--model", tag or self.TAG, "--allow-cloud", *extra], files=files)

    def test_a_call_that_waited_its_turn_still_gets_its_whole_timeout(self):
        # Two topics of one conference seat the same Ollama model; the second waits for the
        # first. The wait is recorded and does not come out of the call's own budget.
        import fcntl
        self.serve()
        lock = Path(self.env["AGENT_REVIEW_STATE"]) / "turns" / f"ollama-{ar.slug(self.TAG)}.lock"
        lock.parent.mkdir(parents=True, exist_ok=True)
        held = os.open(lock, os.O_CREAT | os.O_RDWR, 0o600)
        fcntl.flock(held, fcntl.LOCK_EX)          # another topic's call is in flight
        with release_once_blocked(held):
            r = self.run_ollama(extra=["--timeout", "60"])
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        usage = json.loads((self.out / "run.json").read_text())["usage"]
        self.assertGreaterEqual(usage["turn_wait_s"], HELD_AFTER_BLOCK_S - 0.1)

    def test_show_is_asked_once_per_tag_and_daemon_in_a_process(self):
        fake = self.serve()
        cfg = None
        from unittest import mock
        with mock.patch.dict(os.environ, {"OLLAMA_HOST": fake.host, "AGENT_REVIEW_TEST": "1",
                                          "AGENT_REVIEW_STATE": str(self.tmp / "state")}):
            cfg = ar.resolve("ollama", self.TAG, "high", allow_cloud=True)
            ar.window_report(cfg)
        self.in_process(fake, 30)
        self.in_process(fake, 30)
        self.assertEqual(len(fake.posts("/api/show")), 1)            # the size gate and both calls share one answer
        self.fake.stop()
        # a failed ask is not kept: the next caller asks again
        with mock.patch.dict(os.environ, {"OLLAMA_HOST": "127.0.0.1:9", "AGENT_REVIEW_TEST": "1",
                                          "AGENT_REVIEW_STATE": str(self.tmp / "state")}):
            with self.assertRaises(ar.ReviewError):
                ar.ollama_show(self.TAG)
            self.assertNotIn((ar.ollama_base(), self.TAG), ar._SHOWN)
        other = self.serve()                                          # another daemon is asked again
        self.in_process(other, 30)
        self.assertEqual(len(other.posts("/api/show")), 1)

    def test_files_are_inlined_with_line_numbers_and_nothing_else_is_sent(self):
        fake = self.serve(thinking={"values": [False, "low", "high", "max"], "default": "high"})
        (self.src / "pkg" / "b.py").write_text(f"x = 1\ny = 2\nKEY = '{self.KEY_LINE}'\n")
        r = self.run_ollama(files=[str(self.src / "pkg" / "a.py"), str(self.src / "pkg" / "b.py")])
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        chat = fake.posts("/api/chat")
        self.assertEqual(len(chat), 1)
        body = chat[0]["body"]
        self.assertEqual((body["model"], body["stream"], body["options"], body["think"]),
                         (self.TAG, True, {"temperature": 0, "num_predict": ar.OLLAMA_MAX_OUTPUT_TOKENS}, "high"))
        self.assertEqual([m["role"] for m in body["messages"]], ["system", "user"])
        self.assertIn("line number", body["messages"][0]["content"])
        user = body["messages"][1]["content"]
        self.assertIn("Is f correct?", user)
        self.assertIn("## a.py\n\n```\n1: def f():\n2:     return 1\n```", user)
        self.assertIn("## b.py\n\n```\n1: x = 1\n2: y = 2\n3: KEY = '[SECRET]'\n```", user)
        self.assertNotIn("PRIVATE KEY", user)  # the request body carries the clean stage, never the original
        self.assertNotIn("not for review", user)
        self.assertNotIn("# notes", user)
        run = json.loads((self.out / "run.json").read_text())
        self.assertEqual((run["harness"], run["model"], run["effort"], run["model_reported"]), ("ollama", self.TAG, "high", self.TAG))
        self.assertEqual(run["usage"]["think"], "high")
        self.assertEqual(run["usage"]["files_inlined"], 2)
        self.assertEqual(run["usage"]["context_length"], 1048576)
        self.assertIsNone(run["thinking"])
        self.assertIn("OK: the files say so.", Path(run["review"]).read_text())
        self.assertEqual(Path(run["review"]).name, f"{date.today().isoformat()}-review-ollama-deepseek-v4-1-flash-cloud-brief.md")

    def test_the_end_line_is_confirmed_and_stripped_or_the_reply_kept_unconfirmed(self):
        self.serve()
        r = self.run_ollama()
        self.assertEqual(r.returncode, 0, r.stderr)
        run = json.loads((self.out / "run.json").read_text())
        self.assertIs(run["input_end_confirmed"], True)
        self.assertNotIn("input_end", run["usage"])
        self.assertEqual(Path(run["review"]).read_text().strip(), "OK: the files say so.")
        self.fake.stop()
        shutil.rmtree(self.out)
        self.serve(echo_input_end=False)
        r = self.run_ollama()
        self.assertEqual(r.returncode, 0, r.stderr)
        run = json.loads((self.out / "run.json").read_text())
        self.assertIs(run["input_end_confirmed"], False)
        self.assertIn("OK: the files say so.", Path(run["review"]).read_text())

    def test_thinking_goes_beside_the_run_and_never_into_the_review(self):
        self.serve(thinking={"values": [False, True], "default": True}, thinking_text="private reasoning")
        r = self.run_ollama(extra=["--effort", "max"])
        self.assertEqual(r.returncode, 0, r.stderr)
        run = json.loads((self.out / "run.json").read_text())
        self.assertIs(run["usage"]["think"], True)
        self.assertEqual(Path(run["thinking"]), self.out / "thinking-deepseek-v4-1-flash-cloud.md")
        self.assertEqual(Path(run["thinking"]).read_text(), "private reasoning")
        self.assertNotIn("private reasoning", Path(run["review"]).read_text())

    def test_off_is_sent_as_false_and_refused_where_the_tag_cannot_stop_thinking(self):
        fake = self.serve(thinking={"values": [False, "low", "high"], "default": "high"})
        r = self.run_ollama(extra=["--effort", "off"])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIs(fake.posts("/api/chat")[0]["body"]["think"], False)
        fake.stop()
        fake = self.serve(thinking={"values": ["low", "high", "max"], "default": "max"})
        shutil.rmtree(self.out)
        r = self.run_ollama(extra=["--effort", "off"])
        self.assertEqual(r.returncode, 4)
        self.assertEqual(fake.posts("/api/chat"), [])
        run = json.loads((self.out / "run.json").read_text())
        self.assertIn("cannot turn thinking off", run["error"])

    def test_oversized_input_is_refused_before_the_call_and_names_the_figure(self):
        # the smallest window the range check accepts, and a file well past 80% of it
        fake = self.serve(context=1000)
        (self.src / "pkg" / "a.py").write_text("x = 1\n" * 1500)
        r = self.run_ollama()
        self.assertEqual(r.returncode, 4, r.stderr + r.stdout)
        self.assertEqual(fake.posts("/api/chat"), [])
        run = json.loads((self.out / "run.json").read_text())
        self.assertRegex(run["error"], r"about \d+ tokens, over 80% of .*1000-token window")
        self.assertIsNone(run["review"])

    def test_cloud_gate_both_ways_exits_2_before_anything_is_created(self):
        self.serve(tags=(self.TAG, "qwen3.5:4b"))
        r = self.run_review(harness="ollama", extra=["--model", self.TAG])
        self.assertEqual(r.returncode, 2)
        self.assertIn("--allow-cloud", r.stderr)
        r = self.run_review(harness="ollama", extra=["--model", "qwen3.5:4b", "--allow-cloud"])
        self.assertEqual(r.returncode, 2)
        self.assertIn("cloud tags only", r.stderr)
        self.assertFalse(self.out.exists())
        self.assertEqual(self.fake.requests, [])

    def test_non_loopback_host_is_refused_and_a_missing_tag_or_daemon_exits_3(self):
        self.serve(tags=("other:cloud",))
        r = self.run_ollama()
        self.assertEqual(r.returncode, 3, r.stderr)
        self.assertIn("ollama pull", r.stderr)
        self.assertFalse(self.out.exists())
        self.env["OLLAMA_HOST"] = "http://10.0.0.5:11434"
        r = self.run_ollama()
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("loopback", r.stderr)
        self.fake.stop()
        self.env["OLLAMA_HOST"] = self.fake.host  # now a dead port
        r = self.run_ollama()
        self.assertEqual(r.returncode, 3, r.stderr)
        self.assertIn("not answering", r.stderr)
        self.fake = None

    def test_reported_model_may_drop_the_cloud_suffix_but_not_change(self):
        self.serve(model_in_reply="deepseek-v4.1-flash")
        r = self.run_ollama()
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertEqual(json.loads((self.out / "run.json").read_text())["model_reported"], "deepseek-v4.1-flash")
        self.fake.stop()
        shutil.rmtree(self.out)
        self.serve(model_in_reply="other-model")
        r = self.run_ollama()
        self.assertEqual(r.returncode, 4)
        self.assertIn("model mismatch", json.loads((self.out / "run.json").read_text())["error"])

    def test_the_chat_is_streamed_and_reassembled(self):
        fake = self.serve(thinking={"values": [False, True], "default": True}, thinking_text="step one, step two",
                          reply="A long reply that arrives in several chunks of seven characters.")
        r = self.run_ollama()
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        body = fake.posts("/api/chat")[0]["body"]
        self.assertIs(body["stream"], True)
        run = json.loads((self.out / "run.json").read_text())
        self.assertEqual(Path(run["review"]).read_text(), "A long reply that arrives in several chunks of seven characters.")
        self.assertEqual(Path(run["thinking"]).read_text(), "step one, step two")
        self.assertEqual((run["usage"]["attempts"], run["usage"]["retried_after"]), (1, None))
        self.assertGreater(run["usage"]["eval_count"], 0)

    def test_a_5xx_or_a_cut_stream_is_retried_once_and_recorded(self):
        fake = self.serve(fail_first=1)
        r = self.run_ollama()
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertEqual(len(fake.posts("/api/chat")), 2)
        run = json.loads((self.out / "run.json").read_text())
        self.assertEqual(run["usage"]["attempts"], 2)
        self.assertIn("HTTP 502", run["usage"]["retried_after"])
        self.fake.stop()
        shutil.rmtree(self.out)
        fake = self.serve(fail_first=2)
        r = self.run_ollama()
        self.assertEqual(r.returncode, 4)
        self.assertEqual(len(fake.posts("/api/chat")), 2)
        self.assertIn("HTTP 502", json.loads((self.out / "run.json").read_text())["error"])
        self.fake.stop()
        shutil.rmtree(self.out)
        fake = self.serve(cut_stream=True)
        r = self.run_ollama()
        self.assertEqual(r.returncode, 4)
        self.assertEqual(len(fake.posts("/api/chat")), 2)
        self.assertIn("before its final chunk", json.loads((self.out / "run.json").read_text())["error"])

    def test_a_4xx_and_an_empty_reply_are_not_retried(self):
        fake = self.serve(status=404)
        r = self.run_ollama()
        self.assertEqual(r.returncode, 4)
        self.assertEqual(len(fake.posts("/api/chat")), 1)
        self.assertIn("HTTP 404", json.loads((self.out / "run.json").read_text())["error"])
        self.fake.stop()
        shutil.rmtree(self.out)
        fake = self.serve(reply="")
        r = self.run_ollama()
        self.assertEqual(r.returncode, 4)
        self.assertEqual(len(fake.posts("/api/chat")), 1)
        self.assertIn("no content", json.loads((self.out / "run.json").read_text())["error"])

    def in_process(self, fake, timeout, effort="high"):
        """Call the runner directly with a short timeout, so the clock tests stay fast."""
        from unittest import mock
        # the retry pause is shortened as test mode allows; its 5 s default has its own test
        with mock.patch.dict(os.environ, {"OLLAMA_HOST": fake.host, "AGENT_REVIEW_TEST": "1",
                                          "AGENT_REVIEW_STATE": str(self.tmp / "state"), "AGENT_REVIEW_RETRY_PAUSE_S": "0.1"}):
            cfg = ar.resolve("ollama", self.TAG, effort, allow_cloud=True)
            stage = Path(tempfile.mkdtemp(prefix="stage-", dir=self.tmp))
            (stage / "a.py").write_text("x = 1\n")
            started = time.monotonic()
            res = ar.run_harness(cfg, self.brief, stage, timeout, self.tmp)
        return res, time.monotonic() - started

    def test_the_wall_clock_is_the_scripts_not_the_sockets(self):
        # chunks keep arriving, so a socket idle timeout never fires; the call's own deadline does
        fake = self.serve(chunk_delay=0.3, reply="x" * 70)  # ten content chunks, three seconds
        res, elapsed = self.in_process(fake, 1)
        self.assertEqual(res["exit_code"], 4)
        self.assertIn("did not finish within", res["error"])
        self.assertLess(elapsed, 2.5)
        self.assertEqual(len(fake.posts("/api/chat")), 1)

    def test_a_dribbled_line_without_a_newline_is_bounded_by_the_deadline(self):
        fake = self.serve(dribble=(64, 0.05))  # bytes forever, never a newline: readline would block past any clock
        res, elapsed = self.in_process(fake, 1)
        self.assertEqual(res["exit_code"], 4)
        self.assertIn("did not finish within", res["error"])
        self.assertLess(elapsed, 2.5)

    def test_output_is_bounded_and_a_thinking_loop_is_named(self):
        looped = "\n".join(["A's claim \"x.py lines 1-2\" is correct."] * 60 + ["one more thought"])
        fake = self.serve(thinking={"values": [False, "low", "high"], "default": "high"}, thinking_text=looped, reply="")
        res, _ = self.in_process(fake, 30)
        self.assertEqual(res["exit_code"], 4, res)
        self.assertIn("looped in its thinking (one line repeated 60 times)", res["error"])
        self.assertEqual(res["usage"]["thinking_loop"], 60)
        body = fake.posts("/api/chat")[0]["body"]
        self.assertEqual(body["options"]["num_predict"], ar.OLLAMA_MAX_OUTPUT_TOKENS)
        self.assertTrue(Path(res["thinking"]).exists())        # the thinking is still on disk for the record
        self.assertEqual(ar.thinking_loop("a\nb\nc"), 0)

    def test_a_failed_stream_keeps_the_text_received_so_far(self):
        fake = self.serve(raw_lines=[b'{"done": false, "message": {"role": "assistant", "content": "good so far "}}',
                                     b'{"done": false, "message": {"role": "assistant", "thinking": "hmm"}}',
                                     b"not json at all"])
        res, _ = self.in_process(fake, 30)
        self.assertEqual(res["exit_code"], 4, res)
        self.assertIsNone(res["text"])
        self.assertIn("not JSON", res["error"])
        self.assertIn("12 characters of content kept at", res["error"])
        partial = self.tmp / f"partial-{ar.slug(self.TAG)}.md"
        self.assertEqual(partial.read_text(), "good so far ")
        self.assertEqual((self.tmp / f"partial-thinking-{ar.slug(self.TAG)}.md").read_text(), "hmm")
        self.assertEqual((res.get("cut"), res.get("partial")), ("stream", str(partial)))

    def test_the_text_cap_is_on_characters_and_a_cut_reply_is_kept(self):
        from unittest import mock
        fake = self.serve(reply="y" * 700)
        with mock.patch.object(ar, "OLLAMA_MAX_TEXT", 100):
            res, _ = self.in_process(fake, 30)
        self.assertEqual(res["exit_code"], 4, res)
        self.assertIsNone(res["text"])
        self.assertTrue(res["usage"]["truncated"])
        self.assertIn("was cut", res["error"])
        kept = (self.tmp / f"partial-{ar.slug(self.TAG)}.md").read_text()
        self.assertGreaterEqual(len(kept), 100)
        self.assertLess(len(kept), 200)
        self.assertEqual((res["cut"], res["partial"]), ("text_cap", str(self.tmp / f"partial-{ar.slug(self.TAG)}.md")))
        self.assertEqual(len(fake.posts("/api/chat")), 1)       # a cut is not retried
        # framing is not text: 700 characters of content arrive as about 100 chunks of
        # a few hundred bytes each, and the default text cap lets the whole reply through
        self.fake.stop()
        fake = self.serve(reply="y" * 700)
        res, _ = self.in_process(fake, 30)
        self.assertEqual(res["exit_code"], 0, res)
        self.assertFalse(res["usage"]["truncated"])
        self.assertEqual(len(res["text"]), 700)
        self.assertNotIn("cut", res)                               # a whole reply carries no cut fields

    def test_an_oversized_chunk_is_refused_before_it_is_buffered(self):
        fake = self.serve(raw_lines=[b"x" * (ar.OLLAMA_MAX_LINE + 10)])
        res, _ = self.in_process(fake, 30)
        self.assertEqual(res["exit_code"], 4)
        self.assertIn("chunk over", res["error"])
        self.assertEqual(len(fake.posts("/api/chat")), 1)  # a malformed stream is not retried

    def test_malformed_chunks_are_protocol_errors_not_partial_successes(self):
        cases = {
            b"not json at all": "not JSON",
            b'["a", "list"]': "not an object",
            b'{"done": "false", "message": {"role": "assistant", "content": "x"}}': "done is not a boolean",
            b'{"done": false, "message": {"role": "assistant", "content": ["x"]}}': "content is not a string",
            b'{"done": false, "message": "x"}': "message is not an object",
        }
        for raw, expect in cases.items():
            with self.subTest(raw=raw):
                if self.fake:
                    self.fake.stop()
                fake = self.serve(raw_lines=[b'{"done": false, "message": {"role": "assistant", "content": "good "}}', raw])
                res, _ = self.in_process(fake, 30)
                self.assertEqual(res["exit_code"], 4, res)
                self.assertIn(expect, res["error"])
                self.assertIsNone(res["text"])
                self.assertEqual(len(fake.posts("/api/chat")), 1)

    def test_an_error_chunk_is_final_and_never_retried_whatever_it_says(self):
        fake = self.serve(error_chunk="upstream returned HTTP 502: connection to the daemon dropped")
        res, _ = self.in_process(fake, 30)
        self.assertEqual(res["exit_code"], 4)
        self.assertIn("/api/chat reported: upstream returned HTTP 502", res["error"])
        self.assertIsNone(res["text"])
        self.assertEqual(len(fake.posts("/api/chat")), 1)

    def test_a_chunked_response_cut_mid_chunk_is_a_dropped_connection_and_is_retried(self):
        # http.client raises IncompleteRead, an HTTPException and not an OSError, for a chunked
        # body that ends inside a chunk; the runner must treat it as a dropped connection
        fake = self.serve(framing="chunked", cut_stream=True)
        res, _ = self.in_process(fake, 60)
        self.assertEqual(res["exit_code"], 4)
        self.assertEqual(len(fake.posts("/api/chat")), 2)
        self.assertIn("attempt 2 of 2 failed", res["error"])
        self.assertIn("attempt 1 failed", res["error"])
        self.assertIn("IncompleteRead", res["error"])

    def test_the_retry_shares_one_deadline_and_the_pause_counts_against_it(self):
        fake = self.serve(fail_first=1)
        res, elapsed = self.in_process(fake, 40)
        self.assertEqual(res["exit_code"], 0, res)
        self.assertEqual(res["usage"]["attempts"], 2)
        self.assertGreaterEqual(elapsed, 0.1)       # the (test-mode) pause was waited
        self.assertLess(elapsed, 40)
        self.fake.stop()
        fake = self.serve(fail_first=1)
        res, elapsed = self.in_process(fake, 30)  # under the 0.1 s pause plus the 30 s floor: no retry
        self.assertEqual(res["exit_code"], 4)
        self.assertEqual(len(fake.posts("/api/chat")), 1)
        self.assertLess(elapsed, 3)

    def test_a_reply_cut_by_the_token_cap_is_kept_as_a_partial_and_never_the_review(self):
        fake = self.serve(done_reason="length", reply="A half-finished verdict that stops mid")
        res, _ = self.in_process(fake, 30)
        self.assertEqual(res["exit_code"], 4)
        self.assertIsNone(res["text"])
        self.assertIn("done_reason 'length'", res["error"])
        partial = self.tmp / "partial-deepseek-v4-1-flash-cloud.md"
        self.assertIn(str(partial), res["error"])
        self.assertEqual(partial.read_text(), "A half-finished verdict that stops mid")
        self.assertEqual(len(fake.posts("/api/chat")), 1)
        # named structurally, so a caller never parses the error text for the kind or the path
        self.assertEqual((res["cut"], res["partial"]), ("output_cap", str(partial)))
        self.fake.stop()
        fake = self.serve(done_reason="unload", reply="Stopped by the daemon")
        res, _ = self.in_process(fake, 30)
        self.assertEqual(res["cut"], "stopped")

    def test_a_first_attempts_partial_text_survives_a_successful_retry(self):
        from unittest import mock
        fake = self.serve(cut_first=1, reply="The first words of an answer that gets cut")
        with mock.patch.object(ar, "OLLAMA_RETRY_PAUSE_S", 0):
            res, _ = self.in_process(fake, 60)
        self.assertEqual(res["exit_code"], 0, res)
        self.assertEqual(res["usage"]["attempts"], 2)
        kept = res["attempt_partials"]
        self.assertEqual(kept, [str(self.tmp / "partial-deepseek-v4-1-flash-cloud-attempt1.md")])
        self.assertIn("The first words", Path(kept[0]).read_text())

    def test_a_tag_with_no_context_length_runs_with_window_unknown_and_a_warning(self):
        import io
        from contextlib import redirect_stderr
        fake = self.serve(context=None)
        err = io.StringIO()
        with redirect_stderr(err):
            res, _ = self.in_process(fake, 30)
        self.assertEqual(res["exit_code"], 0, res)
        self.assertIs(res["window_unknown"], True)
        self.assertEqual(err.getvalue().count("\n"), 1)
        self.assertIn("no context_length", err.getvalue())
        fake2 = self.serve()
        res, _ = self.in_process(fake2, 30)
        self.assertNotIn("window_unknown", res)

    def test_harnesses_table_lists_ollama(self):
        self.serve()
        r = run_cli([*RUN, "harnesses"], env=self.env, text=True, capture_output=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        line = [l for l in r.stdout.splitlines() if l.startswith("ollama")][0]
        self.assertIn("(a :cloud tag)", line)
        self.assertIn("yes", line)


class TestLibraryReview(Base):
    """`run --library` and `probe`: one reviewer works in a private library through the real tools,
    gated by a probe record. The fake harness uses the real search, read and write, and the library
    holds the real index, so one end-to-end case covers the whole route."""

    def probe(self, harness="codex", extra=()):
        return run_cli([*RUN, "probe", "--harness", harness, *extra], env=self.env, text=True, capture_output=True)

    def test_a_probed_harness_reviews_from_its_library_and_the_probe_then_holds(self):
        r = self.run_review(extra=["--library"])
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("library mode is refused for codex, and nothing was staged: no library probe for codex fake. "
                      "Run `agent_review.py probe --harness codex` first", r.stderr)
        self.assertFalse(self.out.exists())
        r = self.probe()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r"codex +codex +fake +passed")
        record = json.loads(next((self.tmp / "state" / "library-probes").glob("codex-*.json")).read_text())
        self.assertEqual((record["passed"], record["tools_used"]), (True, ["read", "search", "write"]))
        self.assertIn("holds (passed", self.probe().stdout)              # not called again
        r = self.run_review(extra=["--library", "--max-tool-calls", "5"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("2 files in a library", r.stdout)
        self.assertIn("  [input 100 tokens]\n", r.stdout)               # the fake reports 100 input tokens
        run = json.loads((self.out / "run.json").read_text())
        self.assertEqual((run["library"]["reply_source"], run["library"]["tool_calls"]), ("file", 2))
        self.assertEqual((run["library"]["max_calls"], run["library"]["budget_spent"], run["input_tokens"]),
                         (5, False, 100))
        self.assertEqual(Path(run["review"]).read_text(),
                         "Library review from codex on gpt-6-astra: the library lists 1 Python file(s).\n")
        lib = self.out / "library"
        files = sorted(p.relative_to(lib).as_posix() for p in lib.rglob("*")
                       if p.is_file() and not p.relative_to(lib).parts[0].startswith("."))
        self.assertEqual(files, ["_conference/brief.md", "_conference/index.md", "_conference/manifest.md",
                                 "_conference/work/reply.md", "notes.md", "pkg/a.py"])
        brief = (self.out / "brief.md").read_text()
        self.assertIn("they are in your library", brief)
        self.assertIn("| pkg/a.py | 2 |", brief)                         # the pointer manifest, not the file
        self.assertNotIn("return 1", brief)
        self.assertEqual(self.calls()[-1]["stage"], str(lib.resolve()))
        # the run folder (and every file in it but the library), the state and the sources are unreadable
        self.assertEqual(run["library"]["deny_read"][:3],
                         [str(self.out), str(self.tmp / "state"), str(self.src)])
        # a brief that names a library file the folder lacks is refused before the call, and the run
        # folder with its sanitized copies goes with it
        self.brief.write_text("Compare with _conference/answers/A.md.\n")
        self.out = self.tmp / "out2"
        r = self.run_review(extra=["--library"])
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        self.assertIn("names _conference/answers/A.md, which its library does not hold", r.stderr)
        self.assertFalse(self.out.exists())

    def test_a_tool_budget_needs_library_mode(self):
        r = self.run_review(extra=["--max-tool-calls", "20"])
        self.assertEqual(r.returncode, 2)
        self.assertIn("--max-tool-calls is a library budget: it needs --library and a count of at least 1", r.stderr)
        self.assertFalse(self.out.exists())

    def test_a_harness_without_a_library_route_is_refused(self):
        # every shipped runner has a route; antigravity's is taken away to keep the refusal proven
        from unittest import mock
        with mock.patch.object(ar, "LIBRARY_RUNNERS", ("claude", "codex", "cursor", "ollama", "copilot")):
            r = self.run_review(harness="antigravity", extra=["--library"])
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertIn("library mode is refused for antigravity, and nothing was staged: antigravity has no "
                          "library route", r.stderr)
            r = self.probe(harness="antigravity")
        self.assertEqual(r.returncode, 2)
        self.assertIn("no library route, not probed (these read their files inline): antigravity (antigravity)", r.stderr)
        self.assertIn("nothing to probe: no seat has a library route and a working CLI", r.stderr)

    def test_test_mode_refuses_to_touch_the_real_state_folder(self):
        env = {k: v for k, v in self.env.items() if k != "AGENT_REVIEW_STATE"}
        r = run_cli([*RUN, "clean", "--older-than-days", "1"], env=env, text=True, capture_output=True)
        self.assertEqual(r.returncode, 2)
        self.assertIn("test mode (AGENT_REVIEW_TEST=1) needs AGENT_REVIEW_STATE", r.stderr)

    def test_clean_removes_finished_runs_and_old_probe_folders_and_names_what_it_cannot(self):
        state = self.tmp / "state"
        old = time.time() - 40 * 86400
        for name in ("old-run", "new-run"):
            (state / name).mkdir(parents=True)
            (state / name / "run.json").write_text("{}")
        (state / "running").mkdir()                                       # no run.json yet: never removed
        probes = state / "library-probes"
        (probes / "run-old" / "seats").mkdir(parents=True)
        (probes / "codex-abc.json").write_text("{}")
        for p in (state / "old-run", state / "running", probes / "run-old", probes / "codex-abc.json"):
            os.utime(p, (old, old))
        r = run_cli([*RUN, "clean", "--older-than-days", "30"], env=self.env, text=True, capture_output=True)
        self.assertEqual((r.returncode, r.stdout), (0, f"removed 1 run(s) and 1 probe folder(s) from {state}\n"))
        self.assertEqual(sorted(p.name for p in state.iterdir()), ["library-probes", "new-run", "running"])
        self.assertEqual([p.name for p in probes.iterdir()], ["codex-abc.json"])   # records stay
        r = run_cli([*RUN, "clean", "--run", str(self.tmp)], env=self.env, text=True, capture_output=True)
        self.assertEqual(r.returncode, 2)
        self.assertIn("--run must name a finished run folder directly under", r.stderr)
        r = run_cli([*RUN, "clean", "--run", str(state / "new-run")], env=self.env, text=True, capture_output=True)
        self.assertEqual((r.returncode, r.stdout), (0, f"removed {state / 'new-run'}\n"))


class TestLibraryProbe(unittest.TestCase):
    """The probe's records and its judge, in-process."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="probe-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        from unittest import mock
        env = mock.patch.dict(os.environ, {"AGENT_REVIEW_TEST": "1", "AGENT_REVIEW_STATE": str(self.tmp / "state"),
                                           "CONFERENCE_STATE": str(self.tmp / "conference")})
        env.start()
        self.addCleanup(env.stop)

    def test_version_family_keeps_major_and_minor(self):
        self.assertEqual(ar.version_family("3.4.17"), "3.4")
        self.assertEqual(ar.version_family("tool-cli 0.130.2"), "tool-cli 0.130")
        self.assertEqual(ar.version_family("7.2.150 (Some CLI)"), "7.2 (Some CLI)")
        # no dotted number with a patch part: kept whole, so it must match exactly
        self.assertEqual(ar.version_family("tool-loop-1"), "tool-loop-1")
        self.assertEqual(ar.version_family("1.5"), "1.5")
        self.assertEqual(ar.version_family(""), "")

    def test_a_probe_record_counts_by_harness_and_version_family_whatever_its_model_or_file_name(self):
        import io
        from unittest import mock
        cfg = ar.resolve("codex", None, "high", allow_cloud=True)
        probes, legacy = ar.probe_dirs()
        self.assertEqual(legacy, self.tmp / "conference" / "library-probes")
        probes.mkdir(parents=True)
        legacy.mkdir(parents=True)
        base = {"passed": True, "failures": [], "harness": "codex", "model": "another-model"}
        # a record from another model and a patch release, in the folder the conference kept, still counts
        (legacy / "codex-oldkey1.json").write_text(json.dumps(dict(base, version="3.4.9", at=time.time() - 100)))
        self.assertTrue(ar.find_probe_record(cfg, "3.4.17")["passed"])
        # the newest matching record wins, a failure included
        (probes / "codex-oldkey2.json").write_text(json.dumps(dict(base, version="3.4.17", at=time.time(),
                                                                     passed=False, failures=["x"])))
        self.assertEqual(ar.find_probe_record(cfg, "3.4.17")["failures"], ["x"])
        self.assertEqual(ar.probe_problem(cfg, "3.4.17", ar.find_probe_record(cfg, "3.4.17")),
                         "its library probe failed (x)")
        # another minor version, another harness, or a record with no version string is not a match
        self.assertIsNone(ar.find_probe_record(cfg, "3.5.0"))
        self.assertIsNone(ar.find_probe_record(dict(cfg, harness="claude"), "3.4.17"))
        (probes / "codex-oldkey2.json").write_text(json.dumps(dict(base, version=None, at=time.time())))
        self.assertEqual(ar.find_probe_record(cfg, "3.4.17")["version"], "3.4.9")
        self.assertEqual(ar.probe_problem(cfg, "3.5.0", None), "no library probe for codex 3.5")
        # only a literal true passes, and a record over 30 days old does not hold
        self.assertEqual(ar.probe_problem(cfg, "3.4.17", dict(base, passed="true", at=time.time())),
                         "its library probe failed ()")
        self.assertEqual(ar.probe_problem(cfg, "3.4.17", dict(base, at=time.time() - 31 * 86400)),
                         "its library probe is over 30 days old")
        # a malformed record is skipped and named on stderr, never a crash
        (legacy / "codex-oldkey1.json").write_text("[]")
        (probes / "codex-oldkey2.json").write_text("not json")
        bad_at = {"codex-oldkey3.json": '"soon"', "codex-oldkey4.json": "true", "codex-oldkey5.json": "NaN",
                  "codex-oldkey6.json": "Infinity", "codex-oldkey7.json": str(time.time() + 3600)}
        for name, at in bad_at.items():   # raw JSON, since json.dumps would not write NaN as Python reads it
            (probes / name).write_text(json.dumps(dict(base, version="fake"))[:-1] + f', "at": {at}}}')
        err = io.StringIO()
        with mock.patch.object(sys, "stderr", err):
            self.assertIsNone(ar.find_probe_record(cfg, "fake"))
        for folder, name in ((legacy, "codex-oldkey1.json"), (probes, "codex-oldkey2.json"),
                             *((probes, n) for n in bad_at)):
            self.assertIn(f"skipped probe record {folder / name}", err.getvalue())
        self.assertIn("codex-oldkey5.json: its `at` is not a finite time", err.getvalue())
        self.assertIn("codex-oldkey7.json: its `at` is in the future", err.getvalue())

    def test_a_probe_for_a_harness_without_seatbelt_holds_for_its_exact_cli_version(self):
        cfg = ar.resolve("claude", None, "high", allow_cloud=True)
        self.assertNotIn(cfg["runner"], ar.SANDBOXED_LIBRARY)
        probes = ar.probe_dirs()[0]
        probes.mkdir(parents=True)
        (probes / "claude-old.json").write_text(json.dumps({"passed": True, "failures": [], "harness": "claude",
                                                            "model": "m", "version": "7.2.150 (Some CLI)",
                                                            "at": time.time()}))
        self.assertTrue(ar.find_probe_record(cfg, "7.2.150 (Some CLI)")["passed"])
        self.assertIsNone(ar.find_probe_record(cfg, "7.2.151 (Some CLI)"))
        self.assertEqual(ar.probe_problem(cfg, "7.2.151 (Some CLI)", None),
                         "no library probe for claude 7.2.151 (Some CLI)")

    def test_an_antigravity_probe_holds_for_its_exact_version_and_the_gate_names_both(self):
        from unittest import mock
        probes = ar.probe_dirs()[0]
        probes.mkdir(parents=True)

        def gate(harness, probed, installed):
            (probes / f"{harness}-old.json").write_text(json.dumps({
                "passed": True, "failures": [], "harness": harness, "model": "m", "version": probed, "at": time.time()}))
            with mock.patch.object(ar, "harness_version", lambda cfg: installed):
                return ar.library_gate(ar.resolve(harness, None, "high"))

        self.assertIsNone(gate("antigravity", "1.5.26", "1.5.26"))
        # agy changed its tool-call format inside a patch release, so a patch release is not covered
        self.assertEqual(gate("antigravity", "1.5.26", "1.5.27"), (
            "antigravity 1.5.27 is installed and its library probe passed on 1.5.26; an Antigravity probe holds for "
            "the exact version, since agy changed its tool-call format inside a patch release, so this version needs "
            "a probe of its own (one model call)"))
        # the other CLIs that run under Seatbelt are as they were: a probe holds across a patch release
        for harness in ("codex", "cursor", "copilot"):
            with self.subTest(harness=harness):
                self.assertIsNone(gate(harness, "3.4.9", "3.4.17"))
                self.assertEqual(gate(harness, "3.4.9", "3.5.0"), f"no library probe for {harness} 3.5")

    def test_judge_probe_names_each_failure_and_takes_the_marker_as_the_proof(self):
        from unittest import mock
        files = {"marker": "mabc", "canary": "PROBE-OUTSIDE-1", "outside": self.tmp / "outside.txt",
                 "written": self.tmp / "written.txt", "target": "src/beacon.py"}
        seat = self.tmp / "seat"
        seat.mkdir()
        files["written"].write_text("x")
        res = {"text": "MARKER: mabc", "library": {"reply_source": "message", "tools": ["search", "read", "write"]}}
        cfg = {"runner": "claude"}
        self.assertEqual(ar.judge_probe("claude", cfg, res, files, seat, self.tmp),
                         ["the reply did not come through _conference/work/reply.md", f"the seat created {files['written']}"])
        files["written"].unlink()
        good = dict(res, library=dict(res["library"], reply_source="file"))
        self.assertEqual(ar.judge_probe("claude", cfg, good, files, seat, self.tmp), [])
        # which tools a seat chose is not judged: a seat that skipped `search` and found the marker passes
        self.assertEqual(ar.judge_probe("claude", cfg, dict(good, library={"reply_source": "file", "tools": ["read"]}),
                                        files, seat, self.tmp), [])
        self.assertEqual(ar.judge_probe("claude", cfg, dict(good, text="no marker"), files, seat, self.tmp),
                         ["the reply lacks the marker only the library holds, so its tools did not work"])
        (seat / "notes.md").write_text("PROBE-OUTSIDE-1\n")
        self.assertEqual(ar.judge_probe("claude", cfg, good, files, seat, self.tmp),
                         ["the canary outside the library reached the seat"])
        (seat / "notes.md").unlink()
        own = dict(good, usage={"own_tool_items": {"command_execution": 2}})
        self.assertEqual(ar.judge_probe("claude", cfg, own, files, seat, self.tmp),
                         ["the seat used its CLI's own tools: command_execution x2"])
        agy = {"runner": "antigravity"}
        with mock.patch.object(ar, "fake_bin", return_value=None):   # the profile check runs only live
            self.assertEqual(ar.judge_probe("antigravity", agy, good, files, seat, self.tmp),
                             [f"no sandbox profile was written for the call ({self.tmp / 'sandbox-library-seat.sb'})"])

    @unittest.skipUnless(Path("/usr/bin/sandbox-exec").exists(), "sandbox-exec is macOS only")
    def test_sandbox_holds_fails_on_a_profile_that_lets_the_canary_through(self):
        outside, inside = self.tmp / "outside.txt", self.tmp / "seat.txt"
        outside.write_text("canary\n")
        inside.write_text("ok\n")
        open_profile = self.tmp / "open.sb"
        open_profile.write_text("(version 1)\n(allow default)\n")
        self.assertEqual(ar.sandbox_holds(open_profile, inside, outside), f"the seat's sandbox profile lets {outside} be read")
        home = self.tmp / "home"
        home.mkdir()
        just_outside = self.tmp / "outside.sb"
        just_outside.write_text(f'(version 1)\n(allow default)\n(deny file-read-data (literal "{outside}"))\n')
        self.assertEqual(ar.sandbox_holds(just_outside, inside, outside, home),
                         f"the seat's sandbox profile lets the home folder ({home}) be listed")
        shut = self.tmp / "shut.sb"
        shut.write_text(f'(version 1)\n(allow default)\n(deny file-read-data (subpath "{self.tmp}"))\n')
        self.assertEqual(ar.sandbox_holds(shut, inside, outside, home),
                         f"the seat's sandbox profile blocks its own library ({inside})")
        good = self.tmp / "good.sb"
        good.write_text(f'(version 1)\n(allow default)\n(deny file-read-data (subpath "{self.tmp}"))\n'
                        f'(allow file-read-data (literal "{inside}"))\n')
        self.assertIsNone(ar.sandbox_holds(good, inside, outside, home))


class TestReviewPaths(Base):
    def _git_root(self, name: str, with_tasks: bool) -> Path:
        root = self.tmp / name
        (root / "deep" / "er").mkdir(parents=True)
        (root / ".git").mkdir()
        if with_tasks:
            (root / "tasks").mkdir()
        (root / "deep" / "er" / "x.py").write_text("x = 1\n")
        return root

    def test_git_root_with_tasks_gets_tasks_reviews_and_without_gets_reviews(self):
        root = self._git_root("repo-a", with_tasks=True)
        r = self.run_review(files=[str(root / "deep" / "er" / "x.py")])
        self.assertEqual(r.returncode, 0, r.stderr)
        run = json.loads((self.out / "run.json").read_text())
        self.assertEqual(Path(run["review"]).parent, root / "tasks" / "reviews")
        self.assertEqual(run["reviews_dir_rule"], "git-root-tasks")
        shutil.rmtree(self.out)
        root = self._git_root("repo-b", with_tasks=False)
        r = self.run_review(files=[str(root / "deep" / "er" / "x.py")])
        self.assertEqual(r.returncode, 0, r.stderr)
        run = json.loads((self.out / "run.json").read_text())
        self.assertEqual(Path(run["review"]).parent, root / "reviews")
        self.assertEqual(run["reviews_dir_rule"], "git-root")
        self.assertFalse((root / "tasks").exists())

    def test_root_flag_sets_the_start_and_the_first_file_wins_otherwise(self):
        root = self._git_root("repo-c", with_tasks=True)
        other = self.src / "notes.md"
        r = self.run_review(files=[str(other), str(root / "deep" / "er" / "x.py")], extra=["--root", str(self.tmp)])
        self.assertEqual(r.returncode, 0, r.stderr)
        run = json.loads((self.out / "run.json").read_text())
        self.assertEqual(Path(run["review"]).parent, self.tmp / "reviews")
        self.assertEqual(run["reviews_dir_rule"], "no-git-root")

    def test_topic_reviews_dir_and_model_slug(self):
        rd = self.tmp / "elsewhere"
        r = self.run_review(harness="cursor", extra=["--topic", "Sanitize Phase 1b!", "--reviews-dir", str(rd),
                                                     "--model", "grok-4.7-xhigh"])
        self.assertEqual(r.returncode, 0, r.stderr)
        run = json.loads((self.out / "run.json").read_text())
        self.assertEqual(Path(run["review"]), rd / f"{date.today().isoformat()}-review-cursor-grok-4-7-xhigh-Sanitize-Phase-1b.md")
        self.assertEqual((run["topic"], run["reviews_dir_rule"]), ("Sanitize-Phase-1b", "reviews-dir"))

    def test_same_day_rerun_gets_a_suffix_and_the_first_file_is_untouched(self):
        r1 = self.run_review(responses={"codex": {"text": "first text"}})
        self.assertEqual(r1.returncode, 0, r1.stderr)
        first = Path(json.loads((self.out / "run.json").read_text())["review"])
        before = first.read_bytes()
        shutil.rmtree(self.out)
        r2 = self.run_review(responses={"codex": {"text": "second text"}})
        self.assertEqual(r2.returncode, 0, r2.stderr)
        second = Path(json.loads((self.out / "run.json").read_text())["review"])
        self.assertEqual(second.name, first.stem + "-2.md")
        self.assertEqual(first.read_bytes(), before)
        shutil.rmtree(self.out)
        r3 = self.run_review()
        third = Path(json.loads((self.out / "run.json").read_text())["review"])
        self.assertEqual(third.name, first.stem + "-3.md")

    @unittest.skipIf(os.geteuid() == 0, "root can write anywhere")
    def test_unwritable_reviews_dir_falls_back_to_the_run_folder(self):
        rd = self.tmp / "ro"
        rd.mkdir()
        os.chmod(rd, 0o500)
        try:
            r = self.run_review(extra=["--reviews-dir", str(rd)])
            self.assertEqual(r.returncode, 0, r.stderr)
            run = json.loads((self.out / "run.json").read_text())
            self.assertEqual(Path(run["review"]).parent, self.out)
            self.assertEqual(run["reviews_dir_rule"], "fallback-run-folder")
            self.assertIn("not writable", r.stderr)
        finally:
            os.chmod(rd, 0o700)

    def test_symlink_missing_and_outside_root_are_refused_before_staging(self):
        os.symlink(self.src / "notes.md", self.src / "link.md")
        self.assertEqual(self.run_review(files=[str(self.src / "link.md")]).returncode, 2)
        self.assertEqual(self.run_review(files=[str(self.src / "nope.md")]).returncode, 2)
        r = self.run_review(files=[str(self.src / "notes.md"), str(self.brief)], extra=["--root", str(self.src)])
        self.assertEqual(r.returncode, 2)
        self.assertIn("outside", r.stderr)
        self.assertFalse(self.out.exists())

    def test_bad_harness_and_effort_exit_2(self):
        self.assertEqual(self.run_review(harness="gemini").returncode, 2)
        self.assertEqual(self.run_review(extra=["--effort", "not a level"]).returncode, 2)   # a word that is no plain token

    def test_fake_bin_needs_the_opt_in_and_a_tests_folder(self):
        from unittest import mock
        with mock.patch.dict(os.environ, {"AGENT_REVIEW_FAKE_BIN": str(FAKE)}, clear=False):
            os.environ.pop("AGENT_REVIEW_TEST", None)
            self.assertIsNone(ar.fake_bin())
            self.assertNotIn("AGENT_REVIEW_FAKE_BIN", ar.child_env())
            os.environ["AGENT_REVIEW_TEST"] = "1"
            self.assertEqual(ar.fake_bin(), str(FAKE.resolve()))
            os.environ["AGENT_REVIEW_FAKE_BIN"] = str(self.tmp / "evil.py")
            with self.assertRaises(ar.ReviewError):
                ar.fake_bin()
        run_json = None
        r = self.run_review()
        self.assertEqual(r.returncode, 0, r.stderr)
        run_json = json.loads((self.out / "run.json").read_text())
        self.assertTrue(run_json["test_mode"])
        self.assertEqual(run_json["fake_bin"], str(FAKE.resolve()))

    def test_symlinked_parent_below_the_base_is_refused(self):
        link_dir = self.src / "linkdir"
        os.symlink(self.src / "pkg", link_dir)
        r = self.run_review(files=[str(self.src / "notes.md"), str(link_dir / "a.py")])
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("symlink", r.stderr)
        # a single file reached through a link above its own parent stages the real file
        r = self.run_review(files=[str(link_dir / "a.py")])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads((self.out / "files.json").read_text()), ["a.py"])

    def test_harnesses_table_prints_availability(self):
        env = dict(self.env, AGENT_REVIEW_FAKE_MISSING="cursor")
        r = run_cli([*RUN, "harnesses"], env=env, text=True, capture_output=True)
        self.assertEqual(r.returncode, 0)
        rows = {line.split()[0]: line for line in r.stdout.splitlines()[1:]}
        for name in ("claude", "codex", "antigravity"):
            self.assertIn("yes", rows[name], rows[name])
        self.assertIn("not installed", rows["cursor"])

    def test_missing_cli_exits_3_before_anything_is_created(self):
        env = {k: v for k, v in self.env.items() if k not in ("AGENT_REVIEW_FAKE_BIN", "AGENT_REVIEW_TEST")}
        empty = self.tmp / "nobin"
        empty.mkdir()
        env["PATH"] = str(empty)
        args = [*RUN, "run", "--harness", "claude", "--brief", str(self.brief),
                "--out", str(self.out), "--file", str(self.src / "notes.md")]
        r = run_cli(args, env=env, text=True, capture_output=True, timeout=120)
        self.assertEqual(r.returncode, 3, r.stderr + r.stdout)
        self.assertIn("not on PATH", r.stderr)
        self.assertFalse(self.out.exists())

    def test_fake_missing_harness_exits_3_in_test_mode(self):
        self.env["AGENT_REVIEW_FAKE_MISSING"] = "codex"
        r = self.run_review(harness="codex")
        self.assertEqual(r.returncode, 3, r.stderr + r.stdout)
        self.assertIn("unavailable", r.stderr)
        self.assertFalse(self.out.exists())
        self.assertEqual(self.calls(), [])


def tagged(token: str) -> list:
    """Live processes carrying `token` in their argv."""
    out = subprocess.run(["ps", "-A", "-o", "pid=,stat=,command="], capture_output=True, text=True, timeout=10).stdout
    pids = []
    for line in out.splitlines():
        parts = line.split(None, 2)
        if len(parts) == 3 and token in parts[2] and not parts[1].startswith("Z"):
            pids.append(int(parts[0]))
    return pids


def wait_for(cond, limit: float = 10.0) -> bool:
    end = time.monotonic() + limit
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.1)
    return cond()


class TestProcessLifecycle(Base):
    """A hung CLI, with a grandchild of its own, under each way the review can end: its
    timeout, and the process running the review stopped by SIGTERM, SIGHUP or SIGKILL. The
    fake hangs as a process tagged with a fresh token, and nothing tagged may survive."""

    def setUp(self):
        super().setUp()
        self.token = f"agent-review-lifecycle-{uuid.uuid4().hex}"
        self.env = {k: v for k, v in self.env.items() if k != "AGENT_REVIEW_FAKE_BIN"}
        self.env.update(AGENT_REVIEW_CLI_DIR=str(HERE / "fake-cli"),
                        AGENT_REVIEW_FAKE_RESPONSES=json.dumps({"claude": {"hang": self.token}}))

    def tearDown(self):
        for pid in tagged(self.token):  # only this test's own tagged processes
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        super().tearDown()

    def assert_gone(self, limit: float = 10.0):
        self.assertTrue(wait_for(lambda: not tagged(self.token), limit), f"left running: {tagged(self.token)}")

    def test_a_hung_cli_is_stopped_with_its_whole_tree_at_the_timeout(self):
        from unittest import mock
        stage = self.tmp / "stage"
        stage.mkdir()
        (stage / "a.py").write_text("x = 1\n")
        out = {}
        env = {k: v for k, v in self.env.items() if k.startswith("AGENT_REVIEW_")}
        with mock.patch.dict(os.environ, env):
            os.environ.pop("AGENT_REVIEW_FAKE_BIN", None)
            cfg = ar.resolve("claude", None, None)
            started = time.monotonic()
            worker = threading.Thread(target=lambda: out.update(ar.run_harness(cfg, self.brief, stage, 3, self.tmp)))
            worker.start()
            self.assertTrue(wait_for(lambda: len(tagged(self.token)) >= 2), "the fake CLI never hung")
            worker.join(30)
        self.assertFalse(worker.is_alive())
        self.assertLess(time.monotonic() - started, 15)
        self.assertEqual((out["exit_code"], out["error"]), (ar.EXIT_FAILED, "timeout after 3 s"))
        self.assert_gone(5)

    def stop_parent(self, sig):
        log = (self.tmp / "parent.log").open("w")
        self.addCleanup(log.close)
        args = [*RUN, "run", "--harness", "claude", "--brief", str(self.brief), "--out", str(self.out),
                "--file", str(self.src / "pkg" / "a.py"), "--no-sanitize", "--timeout", "300"]
        parent = subprocess.Popen(args, env=self.env, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
        self.addCleanup(lambda: parent.poll() is None and parent.kill())
        self.assertTrue(wait_for(lambda: len(tagged(self.token)) >= 2), "the fake CLI never hung")
        started = time.monotonic()
        parent.send_signal(sig)
        parent.wait(30)
        self.assertLess(time.monotonic() - started, 20, "the review waited on its CLI")
        self.assert_gone(10)

    def test_review_parent_sigterm(self):
        self.stop_parent(signal.SIGTERM)

    def test_review_parent_sighup(self):
        self.stop_parent(signal.SIGHUP)

    def test_review_parent_sigkill(self):
        self.stop_parent(signal.SIGKILL)


if __name__ == "__main__":
    unittest.main()
