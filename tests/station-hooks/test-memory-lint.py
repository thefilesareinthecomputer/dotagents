#!/usr/bin/env python3
"""Tests for the memory_lint.py PostToolUse hook.
Target: the repo's hooks/memory_lint.py, staged as a station holds it (tests/hook_stage.py), by default; HOOK_UNDER_TEST points
the run at a station copy such as ~/.claude/hooks/memory_lint.py (seeded per SPEC-CLAUDE-CODE.md §8).
Run: python3 tests/station-hooks/test-memory-lint.py   (or via unittest discover)

Contract: deterministic violations exit 2 (return to agent); judgment checks are
advisory (exit 0, delivered as PostToolUse additionalContext on stdout); a
non-memory path is ignored (exit 0); when the lint itself cannot run (input that is not
JSON, an unreadable memory folder or file, a crash) it blocks (exit 2) through _fail.block.
"""

from __future__ import annotations

import atexit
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

HOOK = Path(os.environ.get("HOOK_UNDER_TEST") or stage_hook("memory_lint.py"))
XDG = tempfile.mkdtemp(prefix="memlint-xdg-")     # the hook failure log lands here, never in the real state folder
atexit.register(shutil.rmtree, XDG, True)

GOOD_MEM = """---
name: sample-fact
description: a valid repo-specific memory used by the lint tests
metadata:
  type: project
---

A repo-specific fact. Links to [[sample-fact]] (self, resolves).
"""

GOOD_INDEX = "# Memory Index\n\n- [Sample](sample-fact.md) - when the lint tests run: a valid memory with a full summary\n"


def env_for(file_path: str, root: str | None = None) -> dict:
    """The hook only lints under the config dir, so point CLAUDE_CONFIG_DIR at the
    temp tree: <root>/projects/<slug>/memory/<name>.md, root = the 4th parent."""
    parents = Path(file_path).parents
    return {**os.environ, "XDG_STATE_HOME": XDG, "CLAUDE_CONFIG_DIR": root or str(parents[3] if len(parents) > 3 else parents[-1])}


def run(file_path: str, root: str | None = None) -> tuple[int, str]:
    """Exit code plus everything the agent could see: stderr, and at exit 0 the
    additionalContext carried on stdout."""
    payload = json.dumps({"tool_name": "Write", "tool_input": {"file_path": file_path}})
    p = subprocess.run([sys.executable, str(HOOK)], input=payload, capture_output=True, text=True,
                       env=env_for(file_path, root))
    seen = p.stderr
    if p.stdout.strip():
        seen += json.loads(p.stdout)["hookSpecificOutput"]["additionalContext"]
    return p.returncode, seen


def make_dir(tmp: Path, mem: str = GOOD_MEM, index: str | None = GOOD_INDEX, name: str = "sample-fact.md") -> Path:
    d = tmp / "projects" / "some-slug" / "memory"
    d.mkdir(parents=True)
    (d / name).write_text(mem, encoding="utf-8")
    if index is not None:
        (d / "MEMORY.md").write_text(index, encoding="utf-8")
    return d / name


class TestPasses(unittest.TestCase):
    def test_good_memory_dir_passes(self):
        with tempfile.TemporaryDirectory() as t:
            f = make_dir(Path(t))
            code, err = run(str(f))
            self.assertEqual(code, 0, err)

    def test_advisory_never_fails(self):
        """The doc-reconcile advisory always prints, on exit 0."""
        with tempfile.TemporaryDirectory() as t:
            f = make_dir(Path(t))
            code, err = run(str(f))
            self.assertEqual(code, 0)
            self.assertIn("reconcile", err)

    def test_advisory_travels_as_context_not_swallowed_stderr(self):
        """Stderr at exit 0 reaches nobody; the advisory must be in stdout JSON."""
        with tempfile.TemporaryDirectory() as t:
            f = make_dir(Path(t))
            payload = json.dumps({"tool_name": "Write", "tool_input": {"file_path": str(f)}})
            p = subprocess.run([sys.executable, str(HOOK)], input=payload, capture_output=True, text=True,
                               env=env_for(str(f)))
            self.assertEqual(p.returncode, 0)
            self.assertEqual(p.stderr, "")
            out = json.loads(p.stdout)["hookSpecificOutput"]
            self.assertEqual(out["hookEventName"], "PostToolUse")
            self.assertIn("reconcile", out["additionalContext"])

    def test_unclosed_wikilink_cannot_drag_prose_into_context(self):
        """The advisory now reaches the model, so an unclosed `[[` must not
        capture a file's worth of text, and link text must be escaped."""
        mem = GOOD_MEM + "\n[[ stray\n" + ("prose line with \x1b[31m escapes\n" * 200)
        with tempfile.TemporaryDirectory() as t:
            f = make_dir(Path(t), mem=mem)
            code, seen = run(str(f))
            self.assertEqual(code, 0)
            self.assertNotIn("prose line", seen)
            self.assertNotIn("\x1b", seen)
            self.assertLess(len(seen), 600)

    def test_aliased_and_headed_dangling_links_are_still_reported(self):
        mem = GOOD_MEM + "\nSee [[ghost-one|an alias]] and [[ghost-two#heading]].\n"
        with tempfile.TemporaryDirectory() as t:
            f = make_dir(Path(t), mem=mem)
            code, seen = run(str(f))
            self.assertEqual(code, 0)
            self.assertIn("ghost-one", seen)
            self.assertIn("ghost-two", seen)

    def test_dangling_wikilink_is_advisory_not_fail(self):
        mem = GOOD_MEM.replace("[[sample-fact]]", "[[not-a-real-memory]]")
        with tempfile.TemporaryDirectory() as t:
            f = make_dir(Path(t), mem=mem)
            code, err = run(str(f))
            self.assertEqual(code, 0, err)
            self.assertIn("dangling", err)
            self.assertIn("repoint links to it to the survivor", err)

    def _seen_for_index(self, index: str) -> tuple[int, str]:
        with tempfile.TemporaryDirectory() as t:
            return run(str(make_dir(Path(t), index=index)))

    def test_index_line_without_summary_is_advisory(self):
        code, seen = self._seen_for_index("# Memory Index\n\n- [Sample](sample-fact.md) —\n")
        self.assertEqual(code, 0, seen)
        self.assertIn("reads as a title", seen)

    def test_index_line_with_only_a_label_is_advisory(self):
        code, seen = self._seen_for_index("# Memory Index\n\n- [Sample](sample-fact.md) - sample fact notes\n")
        self.assertEqual(code, 0, seen)
        self.assertIn("reads as a title", seen)
        self.assertIn("is an index line", seen)

    def test_index_line_repeating_its_title_is_advisory(self):
        title = "Linting runs on every memory write"
        code, seen = self._seen_for_index(f"# Memory Index\n\n- [{title}](sample-fact.md) - {title}.\n")
        self.assertEqual(code, 0, seen)
        self.assertIn("reads as a title", seen)

    def test_index_line_that_summarizes_is_quiet(self):
        code, seen = self._seen_for_index(
            "# Memory Index\n\n- [No framing openers in chat](sample-fact.md) - "
            "start with the first finding; applies to every reply\n")
        self.assertEqual(code, 0, seen)
        self.assertNotIn("reads as a title", seen)

    def test_thin_index_line_for_another_file_is_quiet(self):
        index = GOOD_INDEX + "- [Other](other-fact.md) - other\n"
        with tempfile.TemporaryDirectory() as t:
            f = make_dir(Path(t), index=index)
            (f.parent / "other-fact.md").write_text(GOOD_MEM.replace("sample-fact", "other-fact"), encoding="utf-8")
            code, seen = run(str(f))
            self.assertEqual(code, 0, seen)
            self.assertNotIn("reads as a title", seen)

    def test_writing_the_index_flags_every_thin_line_capped(self):
        index = GOOD_INDEX + "".join(f"- [M{i}](m{i}.md) - m{i}\n" for i in range(6))
        with tempfile.TemporaryDirectory() as t:
            f = make_dir(Path(t), index=index)
            for i in range(6):
                (f.parent / f"m{i}.md").write_text(GOOD_MEM.replace("sample-fact", f"m{i}"), encoding="utf-8")
            code, seen = run(str(f.parent / "MEMORY.md"))
            self.assertEqual(code, 0, seen)
            self.assertEqual(seen.count("reads as a title"), 5)
            self.assertIn("+1 more index lines that read as titles", seen)
            self.assertEqual(seen.count("is an index line"), 1)

    def test_long_index_line_for_written_file_is_advisory(self):
        index = "# Memory Index\n\n- [Sample](sample-fact.md) - " + "x" * 260 + "\n"
        with tempfile.TemporaryDirectory() as t:
            f = make_dir(Path(t), index=index)
            code, seen = run(str(f))
            self.assertEqual(code, 0, seen)
            self.assertIn("keep it under 220", seen)
            self.assertIn("sample-fact.md", seen)

    def test_writing_the_index_flags_every_long_line_capped(self):
        lines = "".join(f"- [M{i}](m{i}.md) - " + "x" * 230 + "\n" for i in range(6))
        index = GOOD_INDEX + lines
        with tempfile.TemporaryDirectory() as t:
            f = make_dir(Path(t), index=index)
            for i in range(6):
                (f.parent / f"m{i}.md").write_text(GOOD_MEM.replace("sample-fact", f"m{i}"), encoding="utf-8")
            code, seen = run(str(f.parent / "MEMORY.md"))
            self.assertEqual(code, 0, seen)
            self.assertEqual(seen.count("keep it under 220"), 5)
            self.assertIn("+1 more index lines over 220", seen)

    def test_long_index_line_for_another_file_is_quiet(self):
        """A folder of long lines must not fire on every write - only the written file's line."""
        index = GOOD_INDEX + "- [Other](other-fact.md) - " + "x" * 260 + "\n"
        other = GOOD_MEM.replace("sample-fact", "other-fact")
        with tempfile.TemporaryDirectory() as t:
            f = make_dir(Path(t), index=index)
            (f.parent / "other-fact.md").write_text(other, encoding="utf-8")
            code, seen = run(str(f))
            self.assertEqual(code, 0, seen)
            self.assertNotIn("keep it under", seen)

    def test_index_line_with_summary_is_quiet(self):
        with tempfile.TemporaryDirectory() as t:
            f = make_dir(Path(t))
            code, seen = run(str(f))
            self.assertEqual(code, 0, seen)
            self.assertNotIn("reads as a title", seen)


class TestDeterministicFails(unittest.TestCase):
    def _fail(self, **kw):
        with tempfile.TemporaryDirectory() as t:
            f = make_dir(Path(t), **kw)
            return run(str(f))

    def test_missing_pointer_fails(self):
        """Another memory with no pointer fails; the one just written only gets a reminder,
        since its pointer line lands in the next write."""
        with tempfile.TemporaryDirectory() as t:
            f = make_dir(Path(t), index="# Memory Index\n\n(empty)\n")
            code, err = run(str(f))
            self.assertEqual(code, 0, err)
            self.assertIn("add its pointer line", err)
            other = f.with_name("other-fact.md")
            other.write_text(GOOD_MEM.replace("sample-fact", "other-fact"), encoding="utf-8")
            code, err = run(str(other))
            self.assertEqual(code, 2)
            self.assertIn("sample-fact.md: no pointer", err)

    def test_missing_index_fails(self):
        code, err = self._fail(index=None)
        self.assertEqual(code, 2)
        self.assertIn("MEMORY.md", err)

    def test_no_frontmatter_fails(self):
        code, err = self._fail(mem="just a body, no frontmatter\n")
        self.assertEqual(code, 2)
        self.assertIn("frontmatter", err)

    def test_bad_type_fails(self):
        mem = GOOD_MEM.replace("type: project", "type: banana")
        code, err = self._fail(mem=mem)
        self.assertEqual(code, 2)
        self.assertIn("banana", err)

    def test_name_mismatch_fails(self):
        mem = GOOD_MEM.replace("name: sample-fact", "name: wrong-name")
        code, err = self._fail(mem=mem)
        self.assertEqual(code, 2)
        self.assertIn("does not match filename", err)

    def test_dead_pointer_fails(self):
        idx = GOOD_INDEX + "- [Ghost](ghost.md) - points at nothing\n"
        code, err = self._fail(index=idx)
        self.assertEqual(code, 2)
        self.assertIn("does not resolve", err)


class TestScopeAndSafety(unittest.TestCase):
    def test_non_memory_path_ignored(self):
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "notes.md"
            f.write_text("x")
            code, err = run(str(f))
            self.assertEqual(code, 0)
            self.assertEqual(err, "")

    def test_memory_layout_outside_config_dir_ignored(self):
        """A repo folder shaped projects/<x>/memory/ is not the harness's memory."""
        with tempfile.TemporaryDirectory() as t, tempfile.TemporaryDirectory() as other:
            f = make_dir(Path(t), index=None)  # would FAIL on the missing index if linted
            code, seen = run(str(f), root=other)
            self.assertEqual((code, seen), (0, ""))

    def test_trailing_slash_and_symlinked_config_dir_still_lint(self):
        """Spelling the config dir differently must not switch the lint off."""
        with tempfile.TemporaryDirectory() as t, tempfile.TemporaryDirectory() as other:
            f = make_dir(Path(t), index=None)  # missing index: FAILs when linted
            link = Path(other) / "cfg-link"
            os.symlink(t, link)
            for root in (t + "/", str(link)):
                self.assertEqual(run(str(f), root=root)[0], 2, root)

    def blocked(self, stdin: str):
        p = subprocess.run([sys.executable, str(HOOK)], input=stdin, capture_output=True, text=True,
                           env={**os.environ, "XDG_STATE_HOME": XDG})
        self.assertEqual(p.returncode, 2, p.stderr)
        self.assertIn("blocked: memory_lint.py could not check this call", p.stderr)
        return p.stderr

    def test_garbage_payload_blocks_because_the_lint_could_not_run(self):
        self.assertIn("hook input is not JSON", self.blocked("not json"))

    def test_a_crash_in_the_lint_blocks(self):
        self.assertIn("AttributeError", self.blocked("null"))
        self.assertIn('"hook": "memory_lint.py"', (Path(XDG) / "agent-hooks" / "failures.log").read_text())

    def test_an_unreadable_memory_file_blocks(self):
        with tempfile.TemporaryDirectory() as t:
            f = make_dir(Path(t))
            f.chmod(0)
            try:
                if os.access(f, os.R_OK):
                    self.skipTest("running as a user that ignores file modes")
                code, err = run(str(f))
            finally:
                f.chmod(0o600)
            self.assertEqual(code, 2, err)
            self.assertIn("blocked: memory_lint.py could not check this call (cannot read", err)

    def test_an_unreadable_memory_folder_blocks(self):
        with tempfile.TemporaryDirectory() as t:
            f = make_dir(Path(t))
            f.parent.chmod(0o300)       # no read: the glob fails
            try:
                if os.access(f.parent, os.R_OK):
                    self.skipTest("running as a user that ignores file modes")
                code, err = run(str(f))
            finally:
                f.parent.chmod(0o700)
            self.assertEqual(code, 2, err)
            self.assertIn("blocked: memory_lint.py could not check this call", err)

    def test_an_input_without_a_path_is_ignored(self):
        p = subprocess.run([sys.executable, str(HOOK)], input="{}", capture_output=True, text=True)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))


class TestManualCheck(unittest.TestCase):
    """`--check` lints whole folders by hand with the hook's own checks, and needs no payload."""

    def check(self, *args: str, root: str | None = None) -> subprocess.CompletedProcess:
        env = {**os.environ, "XDG_STATE_HOME": XDG, **({"CLAUDE_CONFIG_DIR": root} if root else {})}
        return subprocess.run([sys.executable, str(HOOK), "--check", *args], capture_output=True,
                              text=True, env=env, stdin=subprocess.DEVNULL, timeout=30)

    def test_a_clean_folder_exits_0_and_a_failing_one_exits_1(self):
        with tempfile.TemporaryDirectory() as t:
            f = make_dir(Path(t))
            p = self.check(str(f.parent))
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertIn("0 failure(s)", p.stdout)
            f.with_name("other-fact.md").write_text(GOOD_MEM.replace("sample-fact", "other-fact"),
                                                    encoding="utf-8")
            p = self.check(str(f.parent))
            self.assertEqual(p.returncode, 1)
            self.assertIn("FAIL  other-fact.md: no pointer line in MEMORY.md", p.stdout)

    def test_no_folder_named_checks_every_folder_under_the_config(self):
        with tempfile.TemporaryDirectory() as t:
            make_dir(Path(t))
            p = self.check(root=t)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn("some-slug/memory: 0 failure(s)", p.stdout)
            with tempfile.TemporaryDirectory() as empty:
                self.assertEqual(self.check(root=empty).returncode, 2)

    def test_a_path_that_is_not_a_folder_or_an_unknown_flag_is_usage(self):
        self.assertEqual(self.check("/nonexistent-memory-folder").returncode, 2)
        p = subprocess.run([sys.executable, str(HOOK), "--bogus"], capture_output=True, text=True,
                           stdin=subprocess.DEVNULL, timeout=30)
        self.assertEqual(p.returncode, 2)
        self.assertIn("unknown argument --bogus", p.stderr)


if __name__ == "__main__":
    unittest.main()
