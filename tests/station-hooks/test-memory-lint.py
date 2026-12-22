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

    def test_advice_travels_as_context_not_swallowed_stderr(self):
        """Stderr at exit 0 reaches nobody; advice must be in stdout JSON."""
        with tempfile.TemporaryDirectory() as t:
            f = make_dir(Path(t), index="# Memory Index\n\n(empty)\n")
            payload = json.dumps({"tool_name": "Write", "tool_input": {"file_path": str(f)}})
            p = subprocess.run([sys.executable, str(HOOK)], input=payload, capture_output=True, text=True,
                               env=env_for(str(f)))
            self.assertEqual(p.returncode, 0)
            self.assertEqual(p.stderr, "")
            out = json.loads(p.stdout)["hookSpecificOutput"]
            self.assertEqual(out["hookEventName"], "PostToolUse")
            self.assertIn("sample-fact.md: add its pointer line to MEMORY.md next", out["additionalContext"])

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

    def test_missing_pointer_for_the_written_file_is_a_reminder(self):
        """The pointer line lands in the next write, so the written file only gets a reminder."""
        with tempfile.TemporaryDirectory() as t:
            f = make_dir(Path(t), index="# Memory Index\n\n(empty)\n")
            code, err = run(str(f))
            self.assertEqual(code, 0, err)
            self.assertIn("add its pointer line", err)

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
        """Checked when the index itself is written; a memory write does not look at it."""
        idx = GOOD_INDEX + "- [Ghost](ghost.md) - points at nothing\n"
        with tempfile.TemporaryDirectory() as t:
            f = make_dir(Path(t), index=idx)
            self.assertEqual(run(str(f))[0], 0)
            code, err = run(str(f.parent / "MEMORY.md"))
        self.assertEqual(code, 2)
        self.assertIn("does not resolve", err)


class WrittenFileOnly(unittest.TestCase):
    """Hook mode checks the file just written, never the whole folder."""

    def raw(self, f: Path) -> subprocess.CompletedProcess:
        payload = json.dumps({"tool_name": "Write", "tool_input": {"file_path": str(f)}})
        return subprocess.run([sys.executable, str(HOOK)], input=payload, capture_output=True, text=True,
                              env=env_for(str(f)))

    def test_clean_write_is_silent(self):
        with tempfile.TemporaryDirectory() as t:
            p = self.raw(make_dir(Path(t)))
            self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))

    def test_unrelated_error_does_not_block(self):
        with tempfile.TemporaryDirectory() as t:
            f = make_dir(Path(t))
            (f.parent / "broken.md").write_text("no frontmatter here\n", encoding="utf-8")
            p = self.raw(f)
            self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))
            f.write_text(GOOD_MEM.replace("type: project", "type: banana"), encoding="utf-8")
            p = self.raw(f)
            self.assertEqual(p.returncode, 2)
            self.assertIn("memory-lint [FAIL]: sample-fact.md: `type: banana` not in", p.stderr)
            self.assertNotIn("broken.md", p.stderr)
            self.assertNotIn("advisory", p.stderr)

    def test_errors_print_without_advisories(self):
        """A write with an error and an advisory (long index line) prints only the error."""
        index = "# Memory Index\n\n- [Sample](sample-fact.md) - " + "x" * 260 + "\n- [Ghost](ghost.md) - nothing\n"
        with tempfile.TemporaryDirectory() as t:
            f = make_dir(Path(t), index=index)
            p = self.raw(f.parent / "MEMORY.md")
            self.assertEqual(p.returncode, 2)
            self.assertEqual(p.stderr.strip(),
                             "memory-lint [FAIL]: MEMORY.md pointer \u2192 ghost.md does not resolve to a file")
            self.assertEqual(p.stdout, "")

    def test_forward_link_is_not_reported(self):
        mem = GOOD_MEM + "\nSee [[ghost-one]] and [[ghost-two|alias]].\n"
        with tempfile.TemporaryDirectory() as t:
            p = self.raw(make_dir(Path(t), mem=mem))
            self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))

    def test_pointer_match_is_exact(self):
        """The file name or stem appearing elsewhere in the index is not a pointer."""
        index = "# Memory Index\n\n- [Other](other.md) - mentions sample-fact.md and sample-fact in prose\n"
        with tempfile.TemporaryDirectory() as t:
            f = make_dir(Path(t), index=index)
            (f.parent / "other.md").write_text(GOOD_MEM.replace("sample-fact", "other"), encoding="utf-8")
            p = self.raw(f)
            self.assertEqual(p.returncode, 0)
            self.assertEqual(p.stderr, "")
            self.assertIn("sample-fact.md: add its pointer line to MEMORY.md next", p.stdout)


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


class MemoryCap(unittest.TestCase):
    """PreToolUse: creating a memory file is refused when the folder already holds 100; the count is
    taken before the write. Edits, index writes and a swap (remove one, add one) pass."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.dir = make_dir(Path(cls.tmp.name)).parent        # sample-fact.md plus the index
        for i in range(98):
            (cls.dir / f"m{i}.md").write_text(GOOD_MEM.replace("sample-fact", f"m{i}"), encoding="utf-8")
        cls.root = cls.tmp.name

    def pre(self, name: str, root: str | None = None, folder: Path | None = None) -> subprocess.CompletedProcess:
        f = str((folder or self.dir) / name)
        payload = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Write", "tool_input": {"file_path": f}})
        return subprocess.run([sys.executable, str(HOOK)], input=payload, capture_output=True, text=True,
                              env=env_for(f, root or self.root))

    def test_creation_boundary(self):
        files = lambda: [f for f in self.dir.glob("*.md") if f.name != "MEMORY.md"]
        self.assertEqual(len(files()), 99)
        p = self.pre("new-one.md")                                  # 99 -> 100 passes
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))
        extra = self.dir / "m-extra.md"
        extra.write_text(GOOD_MEM.replace("sample-fact", "m-extra"), encoding="utf-8")
        try:
            self.assertEqual(len(files()), 100)
            p = self.pre("new-two.md")                              # 100 -> 101 is refused
            self.assertEqual((p.returncode, p.stdout), (2, ""))
            first = p.stderr.splitlines()[0]
            self.assertTrue(first.startswith("memory-lint [FAIL]: the memory folder already holds 100 memory files"), p.stderr)
            self.assertIn("Merge the new fact into an existing memory file", p.stderr)
            self.assertIn("remove the least relevant", p.stderr)
            self.assertNotIn("rephrase", p.stderr.lower())
            for name in ("sample-fact.md", "m-extra.md"):           # an edit of an existing file passes
                p = self.pre(name)
                self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""), name)
            p = self.pre("MEMORY.md")                               # the index passes
            self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))
            p = self.pre("MEMORY.md", folder=self.dir)              # a new index (not yet on disk) passes too
            self.assertEqual(p.returncode, 0)
            with tempfile.TemporaryDirectory() as other:            # a path outside a memory folder: silent
                note = Path(other) / "notes.md"
                self.assertEqual(self.pre(str(note)).returncode, 0)
                p = self.pre("new-three.md", root=other)
                self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))
            extra.unlink()                                          # remove one, then add one passes
            self.assertEqual(self.pre("new-four.md").returncode, 0)
            extra.write_text(GOOD_MEM.replace("sample-fact", "m-extra"), encoding="utf-8")
            # fail closed: an unreadable folder blocks through _fail.block
            self.dir.chmod(0o300)
            try:
                if os.access(self.dir, os.R_OK):
                    self.skipTest("running as a user that ignores file modes")
                p = self.pre("new-five.md")
            finally:
                self.dir.chmod(0o700)
            self.assertEqual(p.returncode, 2)
            self.assertIn("blocked: memory_lint.py could not check this call (cannot read the memory folder", p.stderr)
        finally:
            extra.unlink(missing_ok=True)

    def test_first_file_in_a_new_folder_passes(self):
        with tempfile.TemporaryDirectory() as t:
            folder = Path(t) / "projects" / "fresh-slug" / "memory"
            p = self.pre("first.md", root=t, folder=folder)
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


class CheckMode(unittest.TestCase):
    def check(self, folder: Path, home: str) -> subprocess.CompletedProcess:
        env = {**os.environ, "XDG_STATE_HOME": XDG, "HOME": home}
        return subprocess.run([sys.executable, str(HOOK), "--check", str(folder)], capture_output=True,
                              text=True, env=env, stdin=subprocess.DEVNULL, timeout=30)

    def test_titles_dates_paths_and_exit_status(self):
        good = GOOD_MEM.replace("  type: project\n", "  type: project\n  review_by: 2999-01-01\n")
        index_ok = "# Memory Index\n\n- [Sample fact states the rule](sample-fact.md) - when the lint tests run\n"
        with tempfile.TemporaryDirectory() as t, tempfile.TemporaryDirectory() as home:
            Path(home, "real.txt").write_text("x")
            f = make_dir(Path(t), mem=good, index=index_ok)
            # clean folder: no note line, zero advisories (not minus one)
            p = self.check(f.parent, home)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertIn(": 0 failure(s), 0 advisory", p.stdout)
            self.assertNotIn("note", p.stdout)

            def add(name, typ, extra="", body=""):
                text = GOOD_MEM.replace("sample-fact", name).replace("type: project", f"type: {typ}\n{extra}")
                (f.parent / f"{name}.md").write_text(text.rstrip("\n") + "\n" + body, encoding="utf-8")
            add("no-date", "project")
            add("old-date", "reference", "  review_by: 2000-01-01")
            add("bad-date", "project", "  review_by: soon")
            add("user-one", "user", body="Uses `~/gone-xyz/file.md`, `~/real.txt`, `~/<slug>/x`, `~/a/*.md`, `~/$V/x`, `~/a/...`.\n")
            add("fresh", "reference", "  review_by: 2999-01-01")
            index = index_ok + "".join(
                f"- [{ttl}](m.md) - a long enough summary of what the memory holds\n".replace("m.md", n + ".md")
                for n, ttl in [("no-date", "Short"), ("old-date", "Old date rule applies here today"),
                               ("bad-date", "Bad date rule applies here today"),
                               ("user-one", "User one rule applies here today"),
                               ("fresh", "Fresh rule applies here today")])
            (f.parent / "MEMORY.md").write_text(index, encoding="utf-8")
            p = self.check(f.parent, home)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            notes = [ln for ln in p.stdout.splitlines() if ln.startswith("  note")]
            self.assertIn(": 0 failure(s), 5 advisory", p.stdout)
            self.assertEqual(len(notes), 5, p.stdout)
            joined = "\n".join(notes)
            self.assertIn("title has 1 words", joined)
            self.assertIn("no-date.md: no `review_by: YYYY-MM-DD`", joined)
            self.assertIn("old-date.md: review_by 2000-01-01 is in the past", joined)
            self.assertIn("bad-date.md: review_by `soon` is not YYYY-MM-DD", joined)
            self.assertIn("user-one.md: path `~/gone-xyz/file.md` does not exist", joined)
            self.assertNotIn("fresh.md", joined)
            self.assertNotIn("real.txt", joined)
            # a real failure exits 1
            (f.parent / "stray.md").write_text(GOOD_MEM.replace("sample-fact", "stray"), encoding="utf-8")
            p = self.check(f.parent, home)
            self.assertEqual(p.returncode, 1)
            self.assertIn("FAIL  stray.md: no pointer line in MEMORY.md", p.stdout)


if __name__ == "__main__":
    unittest.main()
