"""publish-mirror.sh starts with drift: every file the target tracks that the copy no longer
publishes is listed first, and --prune removes it, even where an exclude pattern shields its path.

Run: python3 -m unittest tests/test_publish_drift.py   (the real script, copied into a small
fixture source repo, against throwaway targets, with a stub `gh` that reports no open alerts, so
no network is used; the fixture keeps each run to the files these cases need, so the publish scan
reads a few dozen files instead of the whole repo, and the repo's own uncommitted work is not read)
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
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
        cls.src = cls.source()
        cls.chains()

    @classmethod
    def source(cls) -> Path:
        """A source repo holding what the script reads from its own folder (AGENTS.md, skills/, the
        sanitize gate it scans with, an origin) and the shapes these cases publish or hold back."""
        src = cls.tmp / "source"
        listed = subprocess.run(["git", "-C", str(ROOT), "ls-files", "skills/sanitize"], check=True,
                                capture_output=True, text=True, timeout=60, env=CLEAN_ENV).stdout.split()
        for rel in ["publish-mirror.sh", *listed]:
            (src / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / rel, src / rel)
        files = {"AGENTS.md": "# Rules\n", "README.md": "new\n", "tasks/plan.md": "held back\n",
                 ".claude/seed.json": "{}\n", ".claude/README.md": "seed\n", ".claude/sources/settings.json": "{}\n",
                 ".claude/rules/local.md": "held back\n", ".cursor/seed.json": "{}\n", ".cursor/README.md": "seed\n",
                 ".cursor/sources/rules.mdc": "rule\n", "docs/.claude/settings.json": "{}\n"}
        for rel, text in files.items():
            (src / rel).parent.mkdir(parents=True, exist_ok=True)
            (src / rel).write_text(text)
        git(src, "init", "-q", "-b", "develop")
        git(src, "remote", "add", "origin", "https://github.com/example/example.git")
        git(src, "add", "-A")
        git(src, "commit", "-qm", "source")
        return src

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def target(cls, ignore: str = "/tasks/\n") -> Path:
        t = Path(tempfile.mkdtemp(prefix="target-", dir=cls.tmp))
        files = {".gitignore": ignore, "README.md": "old\n",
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

    @classmethod
    def run_script(cls, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["bash", str(cls.src / SCRIPT.name), *args], capture_output=True, text=True,
                              timeout=600, env=cls.env, cwd=cls.src)

    @classmethod
    def chains(cls):
        """Each publish run stages and scans the fixture's published tree, so the targets' runs go
        side by side, once, and the tests read the results."""
        cls.plain = cls.target()
        cls.stale = cls.target("/tasks/\n/.claude/\n!/docs/keep/\n")   # the seeded rule, and a harmless un-ignore
        cls.both = cls.target("/tasks/\n/.claude/\n/.cursor/\n")   # and one it never wrote
        def plain():
            dry = cls.run_script(str(cls.plain))
            kept = (cls.plain / "skills/markdown-kg/SKILL.md").is_file()
            return dry, kept, cls.run_script(str(cls.plain), "--prune", "--apply")
        def both():
            return cls.run_script(str(cls.both)), cls.run_script(str(cls.both), "--apply")
        cls.negated = cls.target("/tasks/\n/.claude/\n!/docs/keep/\n!*.json\n")   # an inert un-ignore rule
        with ThreadPoolExecutor(max_workers=4) as pool:
            a, b, c = pool.submit(plain), pool.submit(cls.run_script, str(cls.stale), "--apply"), pool.submit(both)
            d = pool.submit(cls.run_script, str(cls.negated), "--apply")
            e = pool.submit(cls.run_script, str(cls.target("/kb/\n")))          # no /tasks/ anchor: refused early
            cls.no_anchor = e.result()
            cls.dry, cls.kept_after_dry, cls.pruned = a.result()
            cls.stale_apply = b.result()
            cls.both_dry, cls.both_apply = c.result()
            cls.negated_apply = d.result()

    def test_drift_is_listed_first_named_with_the_fix_and_removed_by_prune(self):
        t, r = self.plain, self.dry                                       # a dry run without --prune
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        out = r.stdout
        self.assertIn("drift: 2 file(s) the target tracks that this copy no longer publishes", out)
        self.assertIn("  skills/markdown-kg/SKILL.md", out)
        self.assertIn("rerun with --prune to remove them", out)
        self.assertNotIn(".gitignore", out.split("drift:")[1].split("\n\n")[0])   # the target's own file
        self.assertLess(out.index("drift:"), out.index(">f"))                       # drift before the copy list
        self.assertTrue(self.kept_after_dry)                                         # a dry run removes nothing
        r = self.pruned
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertIn("removed skills/markdown-kg/SKILL.md", r.stdout)
        self.assertFalse((t / "skills/markdown-kg").exists())
        self.assertFalse((t / "skills/gone").exists())
        self.assertEqual((t / ".gitignore").read_text(), "/tasks/\n")
        self.assertTrue((t / ".git" / "refs" / "heads").is_dir())                # .git is never touched
        subprocess.run(["git", "-C", str(t), "rev-parse", "--git-dir"], check=True, capture_output=True,
                       timeout=30, env=CLEAN_ENV)

    def test_a_target_whose_ignore_file_lacks_the_holdback_anchor_is_refused(self):
        self.assertEqual(self.no_anchor.returncode, 1, self.no_anchor.stdout[-300:])
        self.assertIn("missing holdback anchors: /tasks/", self.no_anchor.stderr)

    def test_harness_seed_folders_publish_their_seed_shape_only(self):
        copied = {line.split(" ", 1)[1] for line in self.dry.stdout.splitlines() if line.startswith(">f")}
        for d in (".claude", ".cursor"):
            self.assertIn(f"{d}/seed.json", copied)
            self.assertIn(f"{d}/README.md", copied)
            self.assertEqual({c.split("/")[1] for c in copied if c.startswith(d + "/")}, {"seed.json", "README.md", "sources"}, d)
        self.assertIn(".claude/sources/settings.json", copied)
        self.assertEqual([c for c in copied if "/.claude/" in c or "/.cursor/" in c], [])   # nested ones stay back

    def test_a_superseded_whole_folder_rule_is_rewritten_by_the_publish(self):
        r = self.stale_apply
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertIn("will update", r.stdout)
        self.assertIn("updated", r.stdout)
        lines = (self.stale / ".gitignore").read_text().split("\n")
        self.assertNotIn("/.claude/", lines)
        for rule in ("/.claude/*", "!/.claude/seed.json", "!/.claude/README.md", "!/.claude/sources/"):
            self.assertIn(rule, lines)
        self.assertTrue((self.stale / ".claude" / "seed.json").is_file())
        ignored = subprocess.run(["git", "-C", str(self.stale), "check-ignore", "--no-index", ".claude/seed.json"],
                                 capture_output=True, timeout=30, env=CLEAN_ENV)
        self.assertEqual(ignored.returncode, 1)                            # the published file can be committed

    def test_a_dry_run_judges_the_ignore_file_as_the_real_run_will_leave_it(self):
        r = self.both_dry
        self.assertIn("would update", r.stdout)
        self.assertEqual(r.returncode, 1, r.stdout[-400:])                 # /.cursor/ still hides published files
        self.assertIn("\n  .cursor/seed.json\n", r.stderr)
        self.assertNotIn("\n  .claude/seed.json\n", r.stderr)            # the pending rewrite accounts for these

    def test_an_un_ignore_rule_the_rewrite_would_switch_on_refuses_before_any_work(self):
        r = self.negated_apply
        self.assertEqual(r.returncode, 1, r.stdout[-400:])
        self.assertIn("un-ignore rules", r.stderr)
        self.assertIn("\n  !*.json\n", r.stderr)
        self.assertNotIn("!/docs/keep/", r.stderr)                         # anchored elsewhere: cannot match in .claude/
        self.assertEqual((self.negated / ".gitignore").read_text(), "/tasks/\n/.claude/\n!/docs/keep/\n!*.json\n")
        self.assertFalse((self.negated / ".claude").exists())

    def test_a_target_whose_ignore_file_would_swallow_a_published_file_is_refused(self):
        r = self.both_apply                                                # /.cursor/ is not a rule this script wrote
        self.assertEqual(r.returncode, 1, r.stdout[-400:])
        self.assertIn("ignores files this copy publishes", r.stderr)
        self.assertIn("\n  .cursor/seed.json\n", r.stderr)               # the list names what is hidden
        self.assertNotIn("\n  .claude/seed.json\n", r.stderr)            # the rewritten rule no longer hides this
        self.assertFalse((self.both / ".cursor").exists())                 # refused before anything was copied
        self.assertEqual((self.both / ".gitignore").read_text(), "/tasks/\n/.claude/\n/.cursor/\n")
        self.assertIn("back as it was", r.stderr)                          # a refused run leaves the target as found

if __name__ == "__main__":
    unittest.main()
