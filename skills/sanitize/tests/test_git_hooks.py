"""The station git hooks end to end: install-git-hooks.sh copies them into a global hooks folder,
then real git commands in throwaway repos show what they do. Pushes run the content check;
commits do not; every event reaches the repo's own hook.

Each case gets its own HOME and global git config (GIT_CONFIG_GLOBAL), so the station's real
settings are never read or changed. Detector-shaped values are joined at runtime, so this file's
source holds none of them."""
from __future__ import annotations

import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "git-hooks"
INSTALL = SRC / "install-git-hooks.sh"
CANARY = "sk_live_" + "Ab3dEf6hIj9kLm2nOp5q"


class Station:
    """A HOME with the hooks installed globally and one repo with a bare remote."""

    def __init__(self, base: Path):
        self.base = base
        self.hooks = base / ".config" / "git" / "hooks"
        (base / "gitconfig").write_text("")
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update({
            "GIT_CONFIG_GLOBAL": str(base / "gitconfig"), "GIT_CONFIG_NOSYSTEM": "1", "HOME": str(base),
            # this interpreter first, so the hook's `python3` is not a version-manager shim
            "PATH": os.path.dirname(sys.executable) + os.pathsep + os.environ.get("PATH", ""),
            "GIT_AUTHOR_NAME": "t", "GIT_COMMITTER_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t" + "@" + "example.com", "GIT_COMMITTER_EMAIL": "t" + "@" + "example.com",
        })

    def install(self, *args: str) -> subprocess.CompletedProcess:
        return self.run("sh", str(INSTALL), *args, cwd=self.base, check=False)

    def hooks_path(self) -> str:
        return self.run("git", "config", "--global", "--get", "core.hooksPath", cwd=self.base, check=False).stdout.strip()

    def make_repo(self) -> None:
        self.repo = self.base / "repo"
        self.remote = self.base / "remote.git"
        self.run("git", "init", "-q", "-b", "main", str(self.repo), cwd=self.base)
        self.run("git", "init", "-q", "--bare", str(self.remote), cwd=self.base)
        self.git("remote", "add", "origin", str(self.remote))
        self.write("README.md", "start\n")
        self.assertok(self.commit("start"))
        self.assertok(self.git("push", "-q", "origin", "main", check=False))

    @staticmethod
    def assertok(r: subprocess.CompletedProcess) -> None:
        if r.returncode != 0:
            raise AssertionError(r.stderr)

    def run(self, *args, cwd=None, check=True, input=None):
        return subprocess.run(list(args), cwd=cwd or self.repo, env=self.env, input=input,
                              capture_output=True, text=True, check=check, timeout=60)

    def git(self, *args, check=True, cwd=None):
        return self.run("git", *args, check=check, cwd=cwd)

    def write(self, rel, text, root=None):
        p = (root or self.repo) / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    def repo_hook(self, name, body):
        p = self.repo / ".git" / "hooks" / name
        p.write_text("#!/bin/sh\n" + body)
        p.chmod(p.stat().st_mode | stat.S_IXUSR)

    def commit(self, msg="change", *extra, cwd=None):
        self.git("add", "-A", cwd=cwd)
        return self.git("commit", "-m", msg, *extra, check=False, cwd=cwd)


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.st = Station(Path(self.tmp.name))
        r = self.st.install()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.st.make_repo()

    def tearDown(self):
        self.tmp.cleanup()

    def push(self, *args):
        return self.st.git("push", "origin", *(args or ("main",)), check=False)


class Push(Case):
    def test_a_secret_commits_but_never_pushes(self):
        self.st.write("a.md", f"key {CANARY}\n")
        self.assertEqual(self.st.commit().returncode, 0)        # commits are not checked
        r = self.push()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("a.md:1  secret  block", r.stderr)
        self.assertNotIn(CANARY, r.stderr)
        self.assertNotIn(CANARY, self.st.run("git", "--git-dir", str(self.st.remote), "log", "-p", "--all").stdout)

    def test_a_message_that_describes_sensitivity_never_pushes(self):
        self.st.write("a.md", "x\n")
        self.assertEqual(self.st.commit("anonymize the fixtures").returncode, 0)
        r = self.push()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(":message:1  disclosure  block", r.stderr)

    def test_a_clean_push_goes_through(self):
        self.st.write("a.md", "hello\n")
        self.assertEqual(self.st.commit().returncode, 0)
        r = self.push()
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_a_refspec_push_is_checked_and_the_repo_hook_gets_the_list(self):
        marker = self.st.base / "pushed"
        self.st.repo_hook("pre-push", f'cat > "{marker}"\n')
        self.st.write("a.md", "clean\n")
        self.assertEqual(self.st.commit().returncode, 0)
        self.assertEqual(self.push("main:release").returncode, 0)
        self.assertIn("refs/heads/release", marker.read_text())
        self.st.write("a.md", f"key {CANARY}\n")
        self.assertEqual(self.st.commit().returncode, 0)
        self.assertNotEqual(self.push("main:release").returncode, 0)

    def test_a_missing_gate_refuses_the_push_and_says_why(self):
        (self.st.hooks / "sanitize-gate").write_text(str(self.st.base / "nowhere.py") + "\n")
        self.st.write("a.md", "clean\n")
        self.assertEqual(self.st.commit().returncode, 0)
        r = self.push()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("sanitize gate not found", r.stderr)
        self.assertIn("install-git-hooks.sh", r.stderr)

    def test_update_instead_still_updates_the_work_tree(self):
        # push-to-checkout is deliberately unlinked: its mere presence would hand the
        # work-tree update to a hook that does nothing
        work = self.st.base / "work"
        self.st.run("git", "clone", "-q", "-b", "main", str(self.st.remote), str(work), cwd=self.st.base)
        self.st.git("config", "receive.denyCurrentBranch", "updateInstead", cwd=work)
        self.st.git("remote", "add", "work", str(work))
        self.st.write("a.md", "pushed content\n")
        self.assertEqual(self.st.commit().returncode, 0)
        r = self.st.git("push", "work", "main", check=False)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((work / "a.md").read_text(), "pushed content\n")


class RepoHooks(Case):
    def test_the_repo_pre_commit_runs_and_can_stop_the_commit(self):
        self.st.repo_hook("pre-commit", "echo repo-hook-said-no >&2; exit 7\n")
        self.st.write("a.md", "x\n")
        r = self.st.commit()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("repo-hook-said-no", r.stderr)

    def test_the_repo_commit_msg_hook_gets_the_message_path(self):
        marker = self.st.base / "msg-arg"
        self.st.repo_hook("commit-msg", f'printf "%s" "$1" > "{marker}"\n')
        self.st.write("a.md", "x\n")
        self.assertEqual(self.st.commit().returncode, 0)
        self.assertTrue(marker.read_text().endswith("COMMIT_EDITMSG"))

    def test_other_events_reach_the_repo_hook(self):
        marker = self.st.base / "checked-out"
        self.st.repo_hook("post-checkout", f'touch "{marker}"\n')
        self.st.git("checkout", "-q", "-b", "other")
        self.assertTrue(marker.exists())

    def test_a_linked_worktree_uses_the_common_hooks(self):
        marker = self.st.base / "committed"
        self.st.repo_hook("post-commit", f'touch "{marker}"\n')
        wt = self.st.base / "wt"
        self.st.git("worktree", "add", "-q", str(wt), "-b", "wt")
        self.st.write("w.md", "clean\n", root=wt)
        r = self.st.commit("from the worktree", cwd=wt)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(marker.exists())

    def test_a_repo_hook_linked_to_the_dispatcher_does_nothing(self):
        (self.st.repo / ".git" / "hooks" / "pre-commit").symlink_to(self.st.hooks / "dispatch")
        self.st.write("a.md", "clean\n")
        r = self.st.commit()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("linked from outside its folder", r.stderr)


class Installer(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.st = Station(Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def test_install_check_drift_and_uninstall(self):
        r = self.st.install("--check")
        self.assertEqual(r.returncode, 1)
        self.assertIn("core.hooksPath is unset", r.stdout)
        self.assertEqual(self.st.install().returncode, 0)
        self.assertEqual(self.st.hooks_path(), str(self.st.hooks))
        self.assertTrue((self.st.hooks / "dispatch").read_bytes() == (SRC / "dispatch").read_bytes())
        self.assertEqual(self.st.install("--check").returncode, 0)
        with open(self.st.hooks / "dispatch", "a") as f:
            f.write("# local edit\n")
        r = self.st.install("--check")
        self.assertEqual(r.returncode, 1)
        self.assertIn("dispatch differs", r.stdout)
        self.assertEqual(self.st.install().returncode, 0)        # reinstall repairs it
        self.assertEqual(self.st.install("--check").returncode, 0)
        self.assertEqual(self.st.install("--uninstall").returncode, 0)
        self.assertEqual(self.st.hooks_path(), "")

    def test_a_foreign_value_needs_force_but_the_old_station_folder_does_not(self):
        self.st.git("config", "--global", "core.hooksPath", "/somewhere/else", cwd=self.st.base)
        r = self.st.install()
        self.assertEqual(r.returncode, 1)
        self.assertIn("ask the user to rerun this with --force", r.stderr)
        self.assertEqual(self.st.hooks_path(), "/somewhere/else")
        self.assertEqual(self.st.install("--force").returncode, 0)
        self.assertEqual(self.st.hooks_path(), str(self.st.hooks))
        self.st.git("config", "--global", "core.hooksPath", str(self.st.base / ".agents" / "hooks"), cwd=self.st.base)
        r = self.st.install()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.st.hooks_path(), str(self.st.hooks))


if __name__ == "__main__":
    unittest.main()
