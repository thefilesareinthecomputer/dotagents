#!/usr/bin/env python3
"""content_guard.py end to end: real payloads through the staged hook, with a throwaway term list
(--terms-file) so the station's own list is never read. Covers each thing a caller notices:
invisible characters refused, identifiers surfaced only in files that travel, a commit or PR
message that names sensitive material refused, and a guard that cannot check refusing.
Target: the repo's hooks/content_guard.py, staged as a station holds it (tests/hook_stage.py).
Run: python3 tests/station-hooks/test-content-guard.py"""
from __future__ import annotations

import importlib.util
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hook_stage import hook  # noqa: E402

HOOK = hook("content_guard.py")
REPO_HOOK = Path(__file__).resolve().parents[2] / "hooks" / "content_guard.py"
TERM = "Zorbulate"                       # an invented project alias
ZWSP = chr(0x200B)
DISCLOSURE = "anonymize the fixtures"


class Base:
    """The shared fixture: a throwaway term list and an environment that never reads the station's."""
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        base = Path(cls.tmp.name)
        cls.terms = base / "terms.txt"
        cls.terms.write_text(TERM + "\n")
        cls.env = {**os.environ, "HOME": str(base), "XDG_STATE_HOME": str(base / "state")}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_hook(self, tool, ti, cwd="/work/repo", hook=HOOK, raw=None):
        body = raw if raw is not None else json.dumps({"tool_name": tool, "tool_input": ti, "cwd": cwd,
                                                       "hook_event_name": "PreToolUse"})
        return subprocess.run([sys.executable, str(hook), "--terms-file", str(self.terms)], input=body,
                              capture_output=True, text=True, env=self.env, timeout=30)

    def commit(self, command, **kw):
        return self.run_hook("Bash", {"command": command}, **kw)


class Guard(Base, unittest.TestCase):
    def test_invisible_characters_in_new_content_are_refused(self):
        r = self.run_hook("Write", {"file_path": "/work/repo/notes.md", "content": f"a{ZWSP}b"})
        self.assertEqual(r.returncode, 2)
        self.assertIn("U+200B at offset(s) 1", r.stderr)
        r = self.run_hook("Edit", {"file_path": "/work/repo/notes.md", "old_string": f"a{ZWSP}b", "new_string": "ab"})
        self.assertEqual((r.returncode, r.stdout), (0, ""))          # old_string is exempt

    def test_identifiers_are_surfaced_in_files_that_travel_and_nowhere_else(self):
        r = self.run_hook("Write", {"file_path": "/home/u/.agents/skills/s/SKILL.md", "content": f"about {TERM}\n"})
        self.assertEqual(r.returncode, 0)
        ctx = json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("a project alias, line 1, 9 chars", ctx)
        self.assertNotIn(TERM, ctx)                                    # the value is never shown
        for path in ("/home/u/.agents/tasks/plan.md", "/work/repo/src/app.py"):
            r = self.run_hook("Write", {"file_path": path, "content": f"about {TERM}\n"})
            self.assertEqual((r.returncode, r.stdout), (0, ""), path)

    def test_station_specs_keep_identifier_reporting_in_docs_harnesses(self):
        r = self.run_hook("Write", {"file_path": "/home/u/.agents/docs/harnesses/SPEC-X.md", "content": f"about {TERM}\n"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout, "a station spec is a file that travels")
        self.assertIn("a project alias", json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"])
        self.assertNotIn(TERM, r.stdout)

    def test_harness_seed_sources_keep_identifier_reporting(self):
        for path in ("/home/u/.agents/.codex/sources/AGENTS.md", "/home/u/.agents/.copilot/seed.json",
                     "/home/u/.agents/.antigravity/sources/settings.json", "/home/u/.agents/.goose/seed.json",
                     "/home/u/.agents/.pi/seed.json", "/home/u/.agents/.ollama/sources/ollama_gate.py",
                     "/home/u/.agents/.cursor/seed.json", "/home/u/.agents/.claude/sources/settings.json"):
            with self.subTest(path=path):
                r = self.run_hook("Write", {"file_path": path, "content": f"about {TERM}\n"})
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertTrue(r.stdout, "a seed source is a file that travels")
        r = self.run_hook("Write", {"file_path": "/home/u/.codex/config.toml", "content": f"about {TERM}\n"})
        self.assertEqual((r.returncode, r.stdout), (0, ""), "a station's own config is not a file that travels")

    def test_relocated_research_keeps_identifier_reporting(self):
        for path in ("/work/repo/tasks/research/topic/findings.md", "/work/repo/docs/research/topic.md"):
            with self.subTest(path=path):
                r = self.run_hook("Write", {"file_path": path, "content": f"about {TERM}\n"})
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertTrue(r.stdout, "research target must retain identifier reporting")
                self.assertIn("a project alias", json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"])
                self.assertNotIn(TERM, r.stdout)
        r = self.run_hook("Write", {"file_path": "/work/repo/tasks/plan.md", "content": f"mention tasks/research and {TERM}\n"})
        self.assertEqual((r.returncode, r.stdout), (0, ""))

    def test_a_commit_message_that_describes_sensitivity_is_refused(self):
        for command in (f'git commit -m "{DISCLOSURE}"', f'git commit -qam "{DISCLOSURE}"',
                        f'git -C /work/repo commit --message="{DISCLOSURE}"',
                        f"git commit -F - <<'EOF'\n{DISCLOSURE}\nEOF",
                        f"git commit -F - <<EOF\n{DISCLOSURE} $(date)\nEOF",     # a body the shell expands is still the message
                        f"git commit -m \"$(cat <<'EOF'\n{DISCLOSURE}\nEOF\n)\"",   # the text is in the body, not the flag
                        f'git commit -m "fix {TERM} export"'):
            r = self.commit(command)
            self.assertEqual(r.returncode, 2, command)
            self.assertIn("commit message refused", r.stderr)
        self.assertNotIn(TERM, self.commit(f'git commit -m "fix {TERM} export"').stderr)

    def test_text_outside_the_commit_message_is_not_read(self):
        """The 2026-12-13 gotcha: a script chained before the commit is not its message."""
        for command in (f"python3 - <<'EOF'\nprint('{DISCLOSURE} {TERM}')\nEOF\ngit commit -m 'tests: one fixture added'",
                        f"python3 -m unittest && git commit -m 'build: tests run'",
                        f'grep -n "{DISCLOSURE}" notes.md', "git commit -m 'fix a memory leak in the reader'"):
            r = self.commit(command)
            self.assertEqual((r.returncode, r.stderr), (0, ""), command)

    def test_pr_titles_bodies_and_merge_subjects_are_checked(self):
        self.assertEqual(self.commit(f'gh pr create --title "{DISCLOSURE}" --body ok').returncode, 2)
        self.assertEqual(self.commit(f"gh pr create --title t --body \"$(cat <<'EOF'\n{DISCLOSURE}\nEOF\n)\"").returncode, 2)
        self.assertEqual(self.commit("gh pr create --title t --body \"$(cat <<'EOF'\nadds one fixture\nEOF\n)\"").returncode, 0)
        self.assertEqual(self.commit(f'gh pr merge 31 --merge --subject "{DISCLOSURE}"').returncode, 2)
        self.assertEqual(self.commit(f"gh pr create -t ok -F - <<'EOF'\n{DISCLOSURE}\nEOF").returncode, 2)
        self.assertEqual(self.commit("gh pr create -t 'Add the export' -b 'Adds CSV export.'").returncode, 0)
        r = self.commit("gh pr create -t ok -F -")
        self.assertEqual(r.returncode, 2)
        self.assertIn("read from stdin with no heredoc", r.stderr)
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "body.md").write_text(DISCLOSURE + "\n")
            self.assertEqual(self.commit("gh pr create -t ok -F body.md", cwd=d).returncode, 2)
            r = self.commit("gh pr create -t ok --body-file later.md", cwd=d)
            self.assertIn("does not exist yet", r.stderr)

    def test_board_ids_pass_in_messages_pr_text_and_files_that_travel(self):
        """The user's ruling (2026-12-14): a story or work-item ID is not sensitive."""
        story = "STORY-" + "583920"
        for command in (f'git commit -m "Add the export ({story})"',
                        "gh pr create -t 'Add the export' -b 'Stories carried: " + story + ", WI-" + "771204'"):
            r = self.commit(command)
            self.assertEqual((r.returncode, r.stderr), (0, ""), command)
        r = self.run_hook("Write", {"file_path": "/home/u/.agents/skills/s/SKILL.md", "content": f"see {story}\n"})
        self.assertEqual((r.returncode, r.stdout), (0, ""))

    def test_a_guard_that_cannot_check_refuses(self):
        r = self.run_hook("Bash", {}, raw="not json")
        self.assertEqual(r.returncode, 2)
        self.assertIn("content_guard.py", r.stderr)
        with tempfile.TemporaryDirectory() as lone:              # no sanitize skill beside the copy
            alone = Path(lone) / "hooks" / HOOK.name
            alone.parent.mkdir()
            shutil.copy(HOOK, alone)
            shutil.copy(HOOK.with_name("_fail.py"), alone.with_name("_fail.py"))
            shutil.copy(HOOK.with_name("_paths.py"), alone.with_name("_paths.py"))
            r = self.run_hook("Write", {"file_path": "/x/notes.md", "content": "plain"}, hook=alone)
            self.assertEqual(r.returncode, 2)
            self.assertIn("detect.py is missing", r.stderr)


class SameCallBody(Base, unittest.TestCase):
    """A PR body file the same command writes from a literal heredoc is checked from that heredoc."""
    GH = "gh pr create -t ok -F body.md"

    def in_dir(self, command, existing=None):
        with tempfile.TemporaryDirectory() as d:
            if existing is not None:
                (Path(d) / "body.md").write_text(existing)
            return self.commit(command, cwd=d)

    def test_outgoing_bytes(self):
        clean, flagged = "Adds CSV export.", DISCLOSURE
        writers = ("cat > body.md <<'EOF'\n{t}\nEOF", "cat <<'EOF' > body.md\n{t}\nEOF", "tee body.md <<'EOF'\n{t}\nEOF",
                   "cat > ./body.md <<EOF\n{t}\nEOF")
        for w in writers:
            with self.subTest(writer=w):
                r = self.in_dir(w.format(t=clean) + "\n" + self.GH)
                self.assertEqual((r.returncode, r.stderr), (0, ""))
                r = self.in_dir(w.format(t=flagged) + "\n" + self.GH)
                self.assertEqual(r.returncode, 2)
                self.assertIn("commit message refused", r.stderr)
        r = self.in_dir(f"cat > body.md <<'EOF'\n{flagged}\nEOF\n{self.GH}", existing=clean)
        self.assertEqual(r.returncode, 2)                      # the overwrite wins over the clean file on disk
        self.assertIn("commit message refused", r.stderr)
        r = self.in_dir(f"cat > body.md <<'EOF'\n{clean}\nEOF\n{self.GH}", existing=flagged)
        self.assertEqual((r.returncode, r.stderr), (0, ""))    # and a flagged file on disk is not read
        other = f"cat > other.md <<'EOF'\n{flagged}\nEOF\n{self.GH}"
        r = self.in_dir(other, existing=clean)
        self.assertEqual((r.returncode, r.stderr), (0, ""))    # an unrelated heredoc is not the body
        r = self.in_dir(other)
        self.assertEqual(r.returncode, 2)
        self.assertIn("does not exist yet", r.stderr)

    def test_continued_lines_and_writes_the_call_may_not_finish(self):
        """Found by the security review of 2026-12-19."""
        clean, flagged = "Adds CSV export.", DISCLOSURE
        # a backslash at a line's end continues the command: the message on the next line is read
        for cmd in (f'git commit \\\n  -m "{flagged}"', f'gh pr create \\\n  --title "{flagged}" \\\n  --body "x"'):
            r = self.in_dir(cmd)
            self.assertEqual(r.returncode, 2, cmd)
            self.assertIn("commit message refused", r.stderr)
        self.assertEqual(self.in_dir(f'git commit \\\n  -m "{clean}"').returncode, 0)
        # the heredoc is trusted as the body only when gh certainly reads those bytes
        unclear = (f"cat > body.md <<'EOF'\n{clean}\nEOF\ncd sub\n{self.GH}",          # gh reads sub/body.md
                   f"cat > body.md <<'EOF' &\n{clean}\nEOF\n{self.GH}",              # the write may not be done
                   f"cat > body.md <<'EOF' || true\n{clean}\nEOF\n{self.GH}",
                   f"(cat > body.md <<'EOF'\n{clean}\nEOF\n)\n{self.GH}",
                   f"cat > body.md <<EOF\nab\\\ncd\nEOF\n{self.GH}")                 # the shell joins the two lines
        for cmd in unclear:
            with self.subTest(cmd=cmd):
                r = self.in_dir(cmd)
                self.assertEqual(r.returncode, 2)
                self.assertIn("does not exist yet", r.stderr)

    def test_unknown_body_still_refused(self):
        cases = {
            "variable path": 'F=body.md\ncat > "$F" <<\'EOF\'\nok\nEOF\ngh pr create -t ok -F "$F"',
            "non-heredoc producer": "echo ok > body.md && " + self.GH,
            "a program, not cat": "python3 > body.md <<'EOF'\nok\nEOF\n" + self.GH,
            "written after the gh call": self.GH + "\ncat > body.md <<'EOF'\nok\nEOF",
            "two writes": "cat > body.md <<'EOF'\nok\nEOF\ncat > body.md <<'EOF'\nmore\nEOF\n" + self.GH,
            "an append": "cat >> body.md <<'EOF'\nok\nEOF\n" + self.GH,
            "an expanding body": "cat > body.md <<EOF\n$(date)\nEOF\n" + self.GH,
            "a later rewrite": "cat > body.md <<'EOF'\nok\nEOF\nsed -i s/a/b/ body.md\n" + self.GH,
        }
        for name, command in cases.items():
            with self.subTest(case=name):
                r = self.in_dir(command)
                self.assertEqual(r.returncode, 2)
                self.assertIn("a PR body file that does not exist yet (write it in an earlier call)", r.stderr)
        r = self.commit("gh pr create -t ok -F -")
        self.assertEqual(r.returncode, 2)
        self.assertIn("a PR body read from stdin with no heredoc in the command", r.stderr)

    def test_second_line_commit_is_checked(self):
        for head in ("echo start", "cd /work/repo && ls"):
            r = self.commit(f'{head}\ngit commit -m "{DISCLOSURE}"')
            self.assertEqual(r.returncode, 2, head)
            self.assertIn("commit message refused", r.stderr)
            r = self.commit(f'{head}\ngh pr create -t "{DISCLOSURE}" -b ok')
            self.assertEqual(r.returncode, 2, head)
            r = self.commit(f"{head}\ngit commit -m 'fix a memory leak in the reader'")
            self.assertEqual((r.returncode, r.stderr), (0, ""))

    def test_detector_loads_only_for_git_and_gh(self):
        """With no sanitize skill beside the hook, a load fails: a command that never needs the detector must not try."""
        with tempfile.TemporaryDirectory() as lone:
            alone = Path(lone) / "hooks"
            alone.mkdir()
            for name in ("content_guard.py", "_fail.py", "_paths.py"):
                shutil.copy(HOOK.with_name(name), alone / name)

            def run(tool, ti):
                body = json.dumps({"tool_name": tool, "tool_input": ti, "cwd": "/work/repo"})
                return subprocess.run([sys.executable, str(alone / "content_guard.py")], input=body,
                                      capture_output=True, text=True, env=self.env, timeout=30)
            for command in ("ls -la", "python3 -m unittest", "echo digit and github and gitlab"):
                r = run("Bash", {"command": command})
                self.assertEqual((r.returncode, r.stderr), (0, ""), command)
            for command in ("git commit -m ok", "gh pr list", "ls && git status"):
                r = run("Bash", {"command": command})
                self.assertEqual(r.returncode, 2, command)
                self.assertIn("detect.py is missing", r.stderr)
            r = run("Write", {"file_path": "/x/notes.md", "content": "plain"})      # file tools still load it
            self.assertEqual(r.returncode, 2)
            self.assertIn("detect.py is missing", r.stderr)


class Stub:
    """A detector that finds nothing: the parse count is under test, not the rules."""
    @staticmethod
    def find_message(text, terms):
        return []

    @staticmethod
    def station_terms_lenient():
        return set()

    @staticmethod
    def project_aliases(repo):
        return set()


class OneParse(Base, unittest.TestCase):
    """A command is segmented once per call, and a relative body file follows the folder gh runs in."""
    def load(self):
        spec = importlib.util.spec_from_file_location("content_guard_under_test", HOOK)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_segments_and_heredocs_read_once(self):
        module = self.load()
        calls = {"heredocs": 0, "tokenize": 0}
        real_heredocs, real_shlex = module.heredocs, shlex.shlex

        def counted_heredocs(*a, **kw):
            calls["heredocs"] += 1
            return real_heredocs(*a, **kw)

        def counted_shlex(*a, **kw):
            calls["tokenize"] += 1
            return real_shlex(*a, **kw)
        command = ("cat > body.md <<'EOF'\nAdds CSV export.\nEOF\n"
                   "git commit -m 'tests: one fixture added' && gh pr create -t ok -F body.md")
        module.heredocs = counted_heredocs
        shlex.shlex = counted_shlex
        try:
            code = module.check_command({"command": command}, "/work/example", Stub)
        finally:
            shlex.shlex = real_shlex
        self.assertEqual(code, 0)                      # the body is the heredoc's, and the stub finds nothing
        self.assertEqual(calls, {"heredocs": 1, "tokenize": 1})

    def test_no_second_heredoc_reader_remains(self):
        source = HOOK.read_text()
        for name in ("def _heredocs", "def _heredoc_bodies"):
            self.assertFalse(name in source, f"{name} is a second here-document reader (H6.1)")

    def test_relative_body_file_follows_the_folder_gh_runs_in(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "sub").mkdir()
            (Path(d) / "sub" / "body.md").write_text(DISCLOSURE + "\n")
            (Path(d) / "body.md").write_text("Adds CSV export.\n")
            r = self.commit("cd sub && gh pr create -t ok -F body.md", cwd=d)
            self.assertEqual(r.returncode, 2)
            self.assertIn("commit message refused", r.stderr)
            r = self.commit("gh pr create -t ok -F body.md", cwd=d)          # the top folder's file is clean
            self.assertEqual((r.returncode, r.stderr), (0, ""))
            r = self.commit("cd sub\ngh pr create -t ok -F body.md\ncd ..\ngh pr create -t ok -F body.md", cwd=d)
            self.assertEqual(r.returncode, 2)
            r = self.commit(f"cd {d}/sub && gh pr create -t ok -F ../body.md", cwd="/work/example")
            self.assertEqual((r.returncode, r.stderr), (0, ""))
            r = self.commit("cd \"$WHERE\" && gh pr create -t ok -F body.md", cwd=d)
            self.assertEqual(r.returncode, 2)
            self.assertIn("a PR body file in a folder the command changed to in a way that cannot be followed", r.stderr)

    def test_an_unreadable_body_stays_refused(self):
        with tempfile.TemporaryDirectory() as d:
            body = Path(d) / "body.md"
            body.write_text("Adds CSV export.\n")
            body.chmod(0)
            try:
                if os.access(body, os.R_OK):
                    self.skipTest("the file is readable despite mode 0 (running as root)")
                r = self.commit("gh pr create -t ok -F body.md", cwd=d)
            finally:
                body.chmod(0o600)
            self.assertEqual(r.returncode, 2)
            self.assertIn("a PR body file that cannot be read", r.stderr)

    def test_the_detector_is_found_when_run_from_the_repo_hooks_folder(self):
        r = self.run_hook("Bash", {"command": f'git commit -m "{DISCLOSURE}"'}, hook=REPO_HOOK)
        self.assertEqual(r.returncode, 2)
        self.assertIn("commit message refused", r.stderr)
        with tempfile.TemporaryDirectory() as d:                  # a link to the repo hook, skills beside the link
            link = Path(d) / "hooks"
            link.symlink_to(REPO_HOOK.parent)
            r = self.run_hook("Write", {"file_path": "/x/notes.md", "content": "plain"}, hook=link / "content_guard.py")
            self.assertEqual((r.returncode, r.stderr), (0, ""))


if __name__ == "__main__":
    unittest.main()
