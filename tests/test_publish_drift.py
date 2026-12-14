"""publish-mirror.sh starts with drift: every file the target tracks that the copy no longer
publishes is listed first, and --prune removes it, even where an exclude pattern shields its path.

Run: python3 -m unittest tests/test_publish_drift.py   (the real script against a throwaway
target, with a stub `gh` that reports no open alerts, so no network is used)
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "publish-mirror.sh"
# A test run inside a git hook would inherit these, and `git -C <tmp>` would then act on the real repo.
CLEAN_ENV = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")}
ENV_GIT = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}


def git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(cwd), "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false", *args],
                   check=True, capture_output=True, timeout=60, env={**CLEAN_ENV, **ENV_GIT})


@unittest.skipUnless(SCRIPT.is_file(), "upstream only: the publish script is not in the published copy")
class PublishDrift(unittest.TestCase):
    longMessage = False   # a failure names the missing line, not the whole copy list

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="publish-drift-"))
        stub = cls.tmp / "bin"
        stub.mkdir()
        (stub / "gh").write_text("#!/bin/sh\necho 0\n")   # no open Dependabot alerts
        (stub / "gh").chmod(0o755)
        cls.env = {**CLEAN_ENV, "PATH": f"{stub}{os.pathsep}{os.environ['PATH']}"}

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def target(self) -> Path:
        t = Path(tempfile.mkdtemp(prefix="target-", dir=self.tmp))
        files = {".gitignore": "/tasks/\n/_RESEARCH/\n", "README.md": "old\n",
                 "skills/markdown-kg/SKILL.md": "retired upstream; its name matches an exclude\n",
                 "skills/gone/SKILL.md": "retired upstream\n"}
        for rel, text in files.items():
            (t / rel).parent.mkdir(parents=True, exist_ok=True)
            (t / rel).write_text(text)
        git(t, "init", "-q", "-b", "main")
        git(t, "add", "-A")
        git(t, "commit", "-qm", "earlier publish")
        git(t, "pack-refs", "--all")   # git's own gc does this; it leaves .git/refs folders empty
        return t

    def run_script(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["bash", str(SCRIPT), *args], capture_output=True, text=True, timeout=600,
                              env=self.env, cwd=ROOT)

    def test_drift_is_listed_first_named_with_the_fix_and_removed_by_prune(self):
        t = self.target()
        r = self.run_script(str(t))                                       # a dry run without --prune
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        out = r.stdout
        self.assertIn("drift: 2 file(s) the target tracks that this copy no longer publishes", out)
        self.assertIn("  skills/markdown-kg/SKILL.md", out)
        self.assertIn("rerun with --prune to remove them", out)
        self.assertNotIn(".gitignore", out.split("drift:")[1].split("\n\n")[0])   # the target's own file
        self.assertLess(out.index("drift:"), out.index(">f"))                       # drift before the copy list
        self.assertTrue((t / "skills/markdown-kg/SKILL.md").is_file())               # a dry run removes nothing
        r = self.run_script(str(t), "--prune", "--apply")
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertIn("removed skills/markdown-kg/SKILL.md", r.stdout)
        self.assertFalse((t / "skills/markdown-kg").exists())
        self.assertFalse((t / "skills/gone").exists())
        self.assertEqual((t / ".gitignore").read_text(), "/tasks/\n/_RESEARCH/\n")
        self.assertTrue((t / ".git" / "refs" / "heads").is_dir())                # .git is never touched
        subprocess.run(["git", "-C", str(t), "rev-parse", "--git-dir"], check=True, capture_output=True,
                       timeout=30, env=CLEAN_ENV)


if __name__ == "__main__":
    unittest.main()
