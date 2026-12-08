"""Tests for hooks/claude-code/reject_words.py: list loading and matching against an
invented list, the shipped list's shape, then the script run the way the
harness runs it, payload on stdin, with state and list redirected to a temp dir.
Target: the repo's hooks/claude-code/reject_words.py, staged as a station holds it (tests/hook_stage.py), by default; HOOK_UNDER_TEST points the run at a
station copy such as ~/.claude/hooks/reject_words.py (seeded per SPEC-CLAUDE-CODE.md §8).
Run: python3 tests/station-hooks/test-reject-words.py
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hook_stage import hook as stage_hook  # noqa: E402

HOOK = Path(os.environ.get("HOOK_UNDER_TEST") or stage_hook("reject_words.py"))
SHIPPED = HOOK.with_name("reject-words.json")   # beside the hook, staged or at a station
spec = importlib.util.spec_from_file_location("reject_words", HOOK)
rw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rw)

LIST_DATA = {
    "_about": "A note string, not a category.",
    "filler": {"words": ["frobnicate", "deep dive"], "why": "Filler.",
               "instead": "Say what happened.", "ask": "is this a literal frob?"},
    "plain": {"words": ["widgetry"], "why": "Vague.", "instead": "Name the widget."},
    "broken": {"words": "not a list"},
    "exempt": {"tags": ["verbatim"]},
}
LIST = json.dumps(LIST_DATA)


class Loading(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "list.json"
        self.path.write_text(LIST)
        self.cats = rw.load_categories(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_skips_a_category_without_a_word_list(self):
        self.assertEqual([c[0] for c in self.cats], ["filler", "plain"])

    def test_a_missing_or_garbage_list_raises(self):
        with self.assertRaises(FileNotFoundError):
            rw.load_categories(Path(self.tmp.name) / "none.json")
        self.path.write_text("{{ not json")
        with self.assertRaises(ValueError):
            rw.load_categories(self.path)

    def test_a_list_that_is_not_an_object_raises(self):
        self.path.write_text('["frobnicate"]')
        with self.assertRaisesRegex(ValueError, "is not a JSON object"):
            rw.load_categories(self.path)
        with self.assertRaisesRegex(ValueError, "is not a JSON object"):
            rw.exempt_tags(self.path)

    def test_a_malformed_exempt_entry_raises_and_an_absent_one_means_no_tags(self):
        self.path.write_text('{"exempt": ["verbatim"]}')
        with self.assertRaisesRegex(ValueError, "exempt entry is not an object"):
            rw.exempt_tags(self.path)
        self.path.write_text('{"exempt": {"tags": "verbatim"}}')
        with self.assertRaisesRegex(ValueError, "exempt tags are not a list"):
            rw.exempt_tags(self.path)
        self.path.write_text('{"exempt": {}}')
        self.assertEqual(rw.exempt_tags(self.path), ())
        self.path.write_text('{}')
        self.assertEqual(rw.exempt_tags(self.path), ())

    def test_counts_words_and_phrases_by_category(self):
        got = rw.hits("We Frobnicate, then a deep\n dive into widgetry.", self.cats)
        self.assertEqual(got, {("filler", "frobnicate"): 1, ("filler", "deep dive"): 1,
                               ("plain", "widgetry"): 1})

    def test_ignores_joined_and_named_words(self):
        text = 'no-frobnicate-slug frobnicate_id `widgetry` "deep dive"\n```\nfrobnicate\n```\n'
        self.assertEqual(rw.hits(text, self.cats), {})

    def test_reason_steers_with_why_instead_and_ask(self):
        added = {("filler", "frobnicate"): 1, ("plain", "widgetry"): 1}
        text = rw.reason(added, self.cats, "doc.md")
        for part in ('"frobnicate" [filler]', "Why: Filler.", "Instead: Say what happened.",
                     "is this a literal frob?", '"widgetry" [plain]', "Instead: Name the widget.",
                     "resubmit the same write unchanged"):
            self.assertIn(part, text)


class ShippedList(unittest.TestCase):
    def test_every_category_has_words_why_and_instead(self):
        cats = rw.load_categories(SHIPPED)
        self.assertTrue(cats)
        for name, _, spec in cats:
            self.assertTrue(spec.get("why") and spec.get("instead"), name)


class Hook(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "list.json").write_text(LIST)
        self.env = dict(os.environ, XDG_STATE_HOME=str(self.root / "state"),
                        REJECT_WORDS_FILE=str(self.root / "list.json"))

    def tearDown(self):
        self.tmp.cleanup()

    def run_hook(self, tool_input, session="s1", env=None):
        payload = {"session_id": session, "tool_name": "Write", "tool_input": tool_input}
        out = subprocess.run(
            [sys.executable, str(HOOK)], input=json.dumps(payload),
            capture_output=True, text=True, env=env or self.env, timeout=10,
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout) if out.stdout.strip() else None

    def run_raw(self, raw, env=None, hook=HOOK):
        return subprocess.run([sys.executable, str(hook)], input=raw, capture_output=True, text=True,
                              env=env or self.env, timeout=10)

    def assertBlocked(self, out, detail):
        self.assertEqual((out.returncode, out.stdout), (2, ""), out.stderr)
        self.assertIn("blocked: reject_words.py could not check this call", out.stderr)
        self.assertIn(detail, out.stderr)

    def blocked_write(self, tool_input, detail, env=None):
        raw = json.dumps({"session_id": "s1", "tool_name": "Write", "tool_input": tool_input})
        self.assertBlocked(self.run_raw(raw, env=env), detail)

    def doc(self, name="doc.md"):
        return str(self.root / name)

    def test_doc_write_with_new_word_is_denied(self):
        res = self.run_hook({"file_path": self.doc(), "content": "We frobnicate."})
        self.assertEqual(res["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_doc_suffixes_in_any_case_are_checked(self):
        for name in ("a.MD", "a.txt", "a.rst", "a.mdx"):
            self.assertIsNotNone(self.run_hook({"file_path": self.doc(name), "content": "frobnicate"}), name)

    def test_code_files_are_not_checked(self):
        for name in ("a.py", "a.sql", "a.json"):
            self.assertIsNone(self.run_hook({"file_path": self.doc(name), "content": "frobnicate"}), name)

    def test_identical_retry_is_allowed_once(self):
        ti = {"file_path": self.doc(), "content": "A literal frobnicate."}
        self.assertIsNotNone(self.run_hook(ti))
        self.assertIsNone(self.run_hook(ti))
        self.assertIsNotNone(self.run_hook(ti))

    def test_keeping_an_existing_word_is_allowed(self):
        path = self.root / "old.md"
        path.write_text("We frobnicate.\n")
        self.assertIsNone(self.run_hook({"file_path": str(path), "content": "We frobnicate.\nMore.\n"}))
        ti = {"file_path": self.doc(), "old_string": "frobnicate", "new_string": "frobnicate it"}
        self.assertIsNone(self.run_hook(ti))

    def test_edit_and_multiedit_adding_a_word_are_denied(self):
        self.assertIsNotNone(self.run_hook({"file_path": self.doc(), "old_string": "a", "new_string": "widgetry"}))
        ti = {"file_path": self.doc(), "edits": [{"old_string": "a", "new_string": "b"},
                                                  {"old_string": "c", "new_string": "deep dive"}]}
        self.assertIsNotNone(self.run_hook(ti))

    def test_exempt_paths_are_untouched(self):
        self.assertIsNone(self.run_hook({"file_path": "/x/.claude/hooks/y.md", "content": "frobnicate"}))

    def test_verbatim_tag_in_frontmatter_exempts_a_write(self):
        for fm in ("tags: [quote, verbatim]", "tags: verbatim", "tags:\n  - quote\n  - verbatim", "tags: [\"Verbatim\"]"):
            res = self.run_hook({"file_path": self.doc(), "content": f"---\n{fm}\n---\n\nSeneca would frobnicate.\n"})
            self.assertIsNone(res, fm)

    def test_verbatim_tag_exempts_an_edit_to_a_tagged_file(self):
        path = self.root / "seneca.md"
        path.write_text("---\ntags:\n  - verbatim\n---\n\nText.\n")
        self.assertIsNone(self.run_hook({"file_path": str(path), "old_string": "Text.", "new_string": "We frobnicate."}))

    def test_tag_added_to_an_existing_authored_file_does_not_exempt(self):
        path = self.root / "essay.md"
        path.write_text("---\ntags: [draft]\n---\n\nText.\n")
        res = self.run_hook({"file_path": str(path), "content": "---\ntags: [draft, verbatim]\n---\n\nWe frobnicate.\n"})
        self.assertIsNotNone(res)

    def test_tag_outside_frontmatter_does_not_exempt(self):
        for body in ("tags: [verbatim]\n\nfrobnicate", "---\ntype: verbatim\n---\nfrobnicate",
                     "---\ntags: [quote]\n---\n\ntags: [verbatim]\nfrobnicate", "Intro.\n---\ntags: [verbatim]\n---\nfrobnicate"):
            self.assertIsNotNone(self.run_hook({"file_path": self.doc(), "content": body}), body)

    def test_no_exempt_table_means_no_exemption(self):
        lst = self.root / "noexempt.json"
        lst.write_text(json.dumps({k: v for k, v in LIST_DATA.items() if k != "exempt"}))
        env = dict(self.env, REJECT_WORDS_FILE=str(lst))
        res = self.run_hook({"file_path": self.doc(), "content": "---\ntags: [verbatim]\n---\nfrobnicate"}, env=env)
        self.assertIsNotNone(res)

    def test_frontmatter_tags_parser(self):
        self.assertEqual(rw.frontmatter_tags("---\ntags: [a, 'B']\n---\n"), {"a", "b"})
        self.assertEqual(rw.frontmatter_tags("---\ntitle: x\ntags:\n  - a\n  - b\nnext: y\n---\n"), {"a", "b"})
        self.assertEqual(rw.frontmatter_tags("---\ntags:\n---\n"), set())
        self.assertEqual(rw.frontmatter_tags("no frontmatter"), set())

    def test_a_missing_list_blocks_a_doc_write_but_not_a_code_write(self):
        env = dict(self.env, REJECT_WORDS_FILE=str(self.root / "missing.json"))
        self.blocked_write({"file_path": self.doc(), "content": "frobnicate"}, "FileNotFoundError", env=env)
        self.assertIsNone(self.run_hook({"file_path": self.doc("a.py"), "content": "frobnicate"}, env=env))

    def test_an_unreadable_or_garbage_list_blocks(self):
        for name, content, detail in (("dir", None, "IsADirectoryError"), ("garbage.json", "{{ not json", "JSONDecodeError"),
                                      ("array.json", '["x"]', "is not a JSON object"),
                                      ("empty.json", "{}", "holds no category with words")):
            with self.subTest(name=name):
                lst = self.root / name
                lst.mkdir() if content is None else lst.write_text(content)
                env = dict(self.env, REJECT_WORDS_FILE=str(lst))
                self.blocked_write({"file_path": self.doc(), "content": "frobnicate"}, detail, env=env)

    def test_garbage_payloads_block(self):
        self.assertBlocked(self.run_raw("not json"), "JSONDecodeError")
        self.assertBlocked(self.run_raw(""), "JSONDecodeError")
        self.assertBlocked(self.run_raw("[]"), "stdin is not a JSON object")

    def test_an_unreadable_target_file_blocks(self):
        path = self.root / "locked.md"
        path.write_text("text\n")
        path.chmod(0)
        try:
            if os.access(path, os.R_OK):
                self.skipTest("this account reads a mode 000 file")
            self.blocked_write({"file_path": str(path), "content": "frobnicate"}, "PermissionError")
        finally:
            path.chmod(0o600)

    def test_a_missing_failure_helper_still_blocks(self):
        alone = self.root / HOOK.name
        shutil.copy(HOOK, alone)
        out = self.run_raw("not json", hook=alone)
        self.assertEqual(out.returncode, 2)
        self.assertIn("blocked: reject_words.py could not load _fail.py", out.stderr)

    def test_state_writes_never_follow_a_symlink(self):
        target = self.root / "target.json"
        target.write_text('{"keep": true}\n')
        sdir = self.root / "state" / "reject-words"
        sdir.mkdir(parents=True)
        (sdir / "s1").symlink_to(target)
        ti = {"file_path": self.doc(), "content": "frobnicate"}
        self.blocked_write(ti, "NotADirectoryError")      # a planted link where the folder belongs: refused, not followed
        (sdir / "s1").unlink()
        (sdir / "s1").mkdir()
        digest = __import__("hashlib").sha256(f"{self.doc()}\0frobnicate".encode()).hexdigest()
        (sdir / "s1" / digest).symlink_to(target)
        self.run_hook(ti)
        self.run_hook(ti)
        self.assertEqual(target.read_text(), '{"keep": true}\n')

    def test_unwritable_state_dir_blocks(self):
        blocker = self.root / "not-a-dir"
        blocker.write_text("")
        env = dict(self.env, XDG_STATE_HOME=str(blocker))
        raw = json.dumps({"session_id": "s1", "tool_name": "Write",
                          "tool_input": {"file_path": self.doc(), "content": "frobnicate"}})
        out = self.run_raw(raw, env=env)
        self.assertEqual((out.returncode, out.stdout), (2, ""), out.stderr)
        self.assertIn("blocked: reject_words.py", out.stderr)    # the failure log cannot be written there either
        self.assertIn("NotADirectoryError", out.stderr)

    def test_malformed_but_valid_json_blocks(self):
        for payload in ({"tool_input": "x"}, {"tool_input": {"file_path": self.doc(), "edits": ["x"]}},
                        {"session_id": 5, "tool_input": {"file_path": self.doc(), "content": 7}}):
            with self.subTest(payload=payload):
                out = self.run_raw(json.dumps(payload))
                self.assertEqual((out.returncode, out.stdout), (2, ""), out.stderr)
                self.assertIn("blocked: reject_words.py could not check this call", out.stderr)

    def test_shipped_list_rejects_figurative_load_with_the_question(self):
        env = {k: v for k, v in self.env.items() if k != "REJECT_WORDS_FILE"}
        res = self.run_hook({"file_path": self.doc(), "content": "A load-bearing table."}, env=env)
        msg = res["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertIn("[figurative-load]", msg)
        self.assertIn("literal physical object", msg)


if __name__ == "__main__":
    unittest.main()
