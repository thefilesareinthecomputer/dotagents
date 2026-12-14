""".github/scripts/measure.py end to end on a small git repo: counts at a commit, the version, archives left out.

Run: python3 -m unittest tests/test_measure.py   (about a second)
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / ".github" / "scripts" / "measure.py"


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, timeout=30,
                   env={"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "HOME": str(root),
                        "PATH": "/usr/bin:/bin", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"})


class Measure(unittest.TestCase):
    def test_counts_one_commit_and_leaves_archives_and_evals_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            files = {"VERSION": "2.1.0.dev0\n", "skills/a/SKILL.md": "a\nb\n", "skills/a/scripts/a.py": "1\n2\n3\n",
                     "skills/a/tests/test_a.py": "1\n", "skills/a/evals/corpus/x.py": "1\n" * 50,
                     "skills-archive/old/old.py": "1\n" * 50, "tool.sh": "1\n"}
            for rel, text in files.items():
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_text(text)
            git(root, "init", "-q")
            git(root, "add", "-A")
            git(root, "commit", "-qm", "one")
            (root / "tool.sh").write_text("1\n2\n")   # after the commit: not counted at HEAD
            r = subprocess.run([sys.executable, str(SCRIPT), "--repo", str(root)], capture_output=True, text=True,
                               timeout=30)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("Version 2.1.0.dev0 at", r.stdout)
            self.assertIn("| Scripts (`*.py`, `*.sh`, outside tests) | 2 | 4 |", r.stdout)
            self.assertIn("| Tests (`tests/` folders) | 1 | 1 |", r.stdout)
            self.assertIn("| Skill bodies (`skills/*/SKILL.md`) | 1 | 2 |", r.stdout)
            r = subprocess.run([sys.executable, str(SCRIPT), "--repo", str(root), "--ref", "nosuch"],
                               capture_output=True, text=True, timeout=30)
            self.assertEqual(r.returncode, 2)
            self.assertIn("git rev-parse", r.stderr)


ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless((ROOT / "publish-mirror.sh").is_file(), "upstream only: the public copy leaves these files out")
class ReleaseCopies(unittest.TestCase):
    def test_the_repos_release_files_match_the_repo_skills_template(self):
        root = Path(__file__).resolve().parents[1]
        for mine, template in ((".github/scripts/version.py", "skills/repo/template/release/version.py"),
                               (".github/workflows/release.yml", "skills/repo/template/release/release.yml")):
            self.assertEqual((root / mine).read_bytes(), (root / template).read_bytes(),
                             f"{mine} differs from {template}; change the template, then copy it")

    def test_every_published_test_finds_its_script_in_the_public_copy(self):
        excluded = (Path(__file__).resolve().parents[1] / "publish-mirror.sh").read_text()
        self.assertNotIn('"/.github/scripts/measure.py"', excluded)   # tests/test_measure.py runs it
        self.assertNotIn('"/.github/scripts/version.py"', excluded)   # the README's release row names it

    def test_the_version_gate_fails_closed_and_runs_only_on_a_real_event(self):
        flow = (ROOT / ".github/workflows/release.yml").read_text()
        self.assertNotIn("workflow_dispatch", flow)             # no job ran on it, so a manual run showed green
        self.assertNotIn('2>/dev/null || : >', flow)            # a git failure is not a first release
        self.assertIn("git cat-file -e", flow)


if __name__ == "__main__":
    unittest.main()
