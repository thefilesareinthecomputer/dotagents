"""Tests for hooks/claude-code/reject_bad_commit_message.py: the message it reads from a `git commit`, and the
title, subject and body it reads from `gh pr create`, `gh pr edit` and `gh pr merge` (a PR title
becomes the merge commit's message), then the script run the way the harness runs it.
Target: the repo's hooks/claude-code/reject_bad_commit_message.py, staged as a station holds it (tests/hook_stage.py), by default; HOOK_UNDER_TEST points the run at a station copy.
Run: python3 tests/station-hooks/test-reject-bad-commit-message.py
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

HOOK = Path(os.environ.get("HOOK_UNDER_TEST") or stage_hook("reject_bad_commit_message.py"))
STATE = tempfile.TemporaryDirectory()          # the failure log goes here, never to the real state folder
ENV = dict(os.environ, XDG_STATE_HOME=STATE.name)
spec = importlib.util.spec_from_file_location("reject_bad_commit_message", HOOK)
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)

BAD = "agent-conference library mode, guard-rm, sanitize and chair items"
GOOD = "agent-conference library mode, guard-rm and chair items"


def run_raw(raw: str, hook: Path = HOOK, workdir: str = None) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(hook)], input=raw, capture_output=True, text=True, timeout=30,
                          env=ENV, cwd=workdir)


def run(command: str, cwd: str = None) -> subprocess.CompletedProcess:
    payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": cwd or tempfile.gettempdir()})
    return run_raw(payload)


class MessageOf(unittest.TestCase):
    def test_a_git_commit_message_is_read(self):
        self.assertEqual(hook.message_of(f'git commit -m "{BAD}"'), BAD)

    def test_a_pr_title_body_and_merge_subject_are_read(self):
        self.assertEqual(hook.message_of(f'gh pr create --base main --head develop --title "{BAD}" --body "x"'),
                         f"{BAD}\nx")
        self.assertEqual(hook.message_of(f"gh pr create -t '{BAD}' -b y"), f"{BAD}\ny")
        self.assertEqual(hook.message_of(f'gh pr edit 31 --title "{BAD}"'), BAD)
        self.assertEqual(hook.message_of(f'gh pr merge 31 --merge --subject "{BAD}"'), BAD)
        self.assertEqual(hook.message_of(f'gh pr create --title="{BAD}"'), BAD)
        self.assertEqual(hook.message_of(f'GH_PAGER=cat gh -R owner/repo pr create -t "{BAD}"'), BAD)
        self.assertEqual(hook.message_of(f'gh --repo=owner/repo pr merge 3 --subject "{BAD}"'), BAD)
        self.assertEqual(hook.message_of(f'git push && gh pr create --title "{BAD}"'), BAD)

    def test_a_body_file_is_read(self):
        with tempfile.TemporaryDirectory() as d:
            body = Path(d) / "body.md"
            body.write_text(BAD + "\n")
            self.assertEqual(hook.message_of(f"gh pr create --title ok --body-file {body}").strip(), f"ok\n{BAD}")
            self.assertEqual(hook.message_of("gh pr create --title ok -F body.md", cwd=d).strip(), f"ok\n{BAD}")

    def test_other_gh_and_git_commands_are_not_read(self):
        for command in (f'gh pr view 31 --json title', f'gh issue create --title "{BAD}"', 'git log --grep sanitize',
                        f'echo "gh pr create --title {BAD}"'):
            with self.subTest(command=command):
                self.assertEqual(hook.message_of(command), "")


class Script(unittest.TestCase):
    def test_a_pr_title_the_gate_refuses_is_blocked(self):
        r = run(f'gh pr create --base main --head develop --title "{BAD}" --body "notes"')
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("commit message refused", r.stderr)
        self.assertNotIn(BAD, r.stderr)   # a refusal never quotes the message back

    def test_a_clean_pr_title_passes(self):
        r = run(f'gh pr create --base main --head develop --title "{GOOD}" --body "notes"')
        self.assertEqual((r.returncode, r.stderr), (0, ""))

    def test_a_bad_merge_subject_is_blocked(self):
        self.assertEqual(run(f'gh pr merge 31 --merge --subject "{BAD}"').returncode, 2)

    def test_every_spelling_of_a_pr_call_is_caught(self):
        for command in (f'env GH_PAGER=cat gh pr create -t "{BAD}"', f'command gh pr create --title "{BAD}"',
                        f'time gh pr edit 3 --title "{BAD}"', f'/usr/bin/env gh pr create -t "{BAD}"',
                        f'gh pr -R owner/repo create -t "{BAD}"', f'gh pr create -t"{BAD}"',
                        f'gh pr create -t ok -b"{BAD}"', f'gh pr create -t "fine; {BAD}"',
                        f'gh api repos/o/r/pulls -f title="{BAD}" -f head=develop',
                        f'gh api -X PUT repos/o/r/pulls/3/merge -f commit_title="{BAD}"'):
            with self.subTest(command=command):
                self.assertEqual(run(command).returncode, 2, run(command).stderr)

    def test_a_git_commit_beside_a_pr_call_is_still_checked(self):
        self.assertEqual(run(f'git commit -m "{BAD}" && gh pr create -t ok -b ok').returncode, 2)

    def test_a_body_from_stdin_or_a_file_is_read_or_refused(self):
        heredoc = f"gh pr create -t ok -F - <<'EOF'\n{BAD}\nEOF"
        self.assertEqual(run(heredoc).returncode, 2)
        self.assertEqual(run("gh pr create -t ok -F - <<'EOF'\nfine body\nEOF").returncode, 0)
        r = run("gh pr create -t ok -F -")
        self.assertEqual(r.returncode, 2)
        self.assertIn("read from stdin with no heredoc", r.stderr)
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "body.md").write_text(BAD + "\n")
            self.assertEqual(run("gh pr create -t ok -F body.md", cwd=d).returncode, 2)   # relative to the command's folder
            (Path(d) / "ok.md").write_text("fine body\n")
            self.assertEqual(run("gh pr create -t ok --body-file ok.md", cwd=d).returncode, 0)
            r = run("printf x > new.md && gh pr create -t ok -F new.md", cwd=d)
            self.assertEqual(r.returncode, 2)
            self.assertIn("does not exist yet", r.stderr)
            (Path(d) / "big.md").write_text("x" * (hook.GH_BODY_FILE_MAX + 1))
            self.assertIn("over", run("gh pr create -t ok -F big.md", cwd=d).stderr)

    def test_a_git_commit_still_blocks_as_before(self):
        self.assertEqual(run(f'git commit -m "{BAD}"').returncode, 2)
        self.assertEqual(run(f'git commit -m "{GOOD}"').returncode, 0)


class ErrorPaths(unittest.TestCase):
    """A guard that cannot do its check blocks the call and names itself."""

    COMMIT = json.dumps({"tool_name": "Bash", "tool_input": {"command": f'git commit -m "{GOOD}"'}})

    def assertBlocked(self, r, detail):
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("blocked: reject_bad_commit_message.py could not check this call", r.stderr)
        self.assertIn(detail, r.stderr)

    def test_garbage_input_blocks(self):
        self.assertBlocked(run_raw("not json"), "JSONDecodeError")

    def test_a_payload_that_is_not_an_object_blocks(self):
        self.assertBlocked(run_raw("[]"), "stdin is not a JSON object")

    def test_a_command_that_is_not_text_blocks(self):
        raw = json.dumps({"tool_name": "Bash", "tool_input": {"command": 5}})
        self.assertBlocked(run_raw(raw), "tool_input.command is not text")

    def test_a_missing_companion_module_blocks(self):
        with tempfile.TemporaryDirectory() as folder:
            alone = Path(folder) / HOOK.name
            shutil.copy(HOOK, alone)
            shutil.copy(HOOK.with_name("_fail.py"), alone.with_name("_fail.py"))
            self.assertBlocked(run_raw(self.COMMIT, hook=alone), "FileNotFoundError")

    def test_detectors_that_did_not_load_block(self):
        with tempfile.TemporaryDirectory() as folder:       # no skills folder beside it: no sanitize engine
            for name in (HOOK.name, "_fail.py", "reject_identifiers.py"):
                shutil.copy(HOOK.with_name(name), Path(folder) / name)
            self.assertBlocked(run_raw(self.COMMIT, hook=Path(folder) / HOOK.name),
                               "the sanitize detectors did not load")

    def test_an_unreadable_projects_folder_blocks(self):
        with tempfile.TemporaryDirectory() as folder:
            projects = Path(folder) / "PROJECTS"
            projects.mkdir()
            projects.chmod(0)
            try:
                if os.access(projects, os.R_OK):
                    self.skipTest("this account reads a mode 000 folder")
                self.assertBlocked(run_raw(self.COMMIT, workdir=folder), "PermissionError")
            finally:
                projects.chmod(0o700)

    def test_a_missing_failure_helper_still_blocks(self):
        with tempfile.TemporaryDirectory() as folder:
            alone = Path(folder) / HOOK.name
            shutil.copy(HOOK, alone)
            r = run_raw("not json", hook=alone)
        self.assertEqual(r.returncode, 2)
        self.assertIn("blocked: reject_bad_commit_message.py could not load _fail.py", r.stderr)


if __name__ == "__main__":
    unittest.main()
