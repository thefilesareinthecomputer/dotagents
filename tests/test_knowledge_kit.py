"""Exercise standalone installs against shared files in both reading orders."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

SKILLS = Path(__file__).resolve().parents[1] / "skills"


class KnowledgeKit(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.repo = self.root / "project"
        self.repo.mkdir()
        self.vault = self.repo / "kb"

    def tool(self, skill, script, *args, expected=0):
        # Each installation has its own parent, with no peer skills or shared library.
        folder = self.root / skill / "skills" / skill
        if not folder.exists():
            shutil.copytree(SKILLS / skill, folder, ignore=shutil.ignore_patterns("tests", "evals", "__pycache__"))
        proc = subprocess.run([sys.executable, "-B", folder / "scripts" / script, *args],
                              cwd=self.repo, capture_output=True, text=True,
                              env=dict(os.environ, PYTHONPATH="", PYTHONNOUSERSITE="1", KG_STATE=str(self.root / "state")), timeout=15)
        self.assertEqual(proc.returncode, expected, proc.stdout + proc.stderr)
        return proc.stdout

    def test_handoff_without_spec_or_repo_skill(self):
        tasks = self.repo / "tasks"
        tasks.mkdir()
        (tasks / "handoff.md").write_text("## Next\nBuild tasks/SPEC-EXPORT.md\n")
        (tasks / "SPEC-EXPORT.md").write_text("Status: approved\n")
        subprocess.run(["git", "init", "-q"], cwd=self.repo, check=True)
        report = self.tool("notes", "open_loops.py", expected=1)
        self.assertIn("uncommitted", report)
        self.assertNotIn("handoff:", report)

    def test_dated_evidence_survives_a_move_and_broken_links_are_visible(self):
        vault = "project-knowledge-vault"
        self.tool(vault, "vault_scaffold.py", "--into", "kb")
        meeting = self.vault / "notes-meeting-notes.md"
        learning = self.vault / "notes-learnings.md"
        date = "2026-01-12"
        for path in (meeting, learning, self.vault / "log.md"):
            path.write_text(path.read_text().replace("YYYY-MM-DD", date))
        heading = date + "-KICKOFF"
        with meeting.open("a") as out:
            out.write(f"\n# 2026-JANUARY\n\n## {heading}\n\nSTORY-000001 waits for billing.\n")
        story = "### STORY-000001\nWait for billing before import.\n"
        board = self.vault / "user-stories.md"
        completed = self.vault / "user-stories-completed.md"
        with board.open("a") as out:
            out.write("\n" + story)
        with learning.open("a") as out:
            out.write(f"\n# 2026-JANUARY\n\n## {date} - Import order\n\n### Billing first\n"
                      f"[decision]({meeting.name}#{heading.lower()}) [story]({board.name}#story-000001)\n")
        self.tool(vault, "vault_lint.py", self.vault)
        self.assertIn(heading, self.tool("gather-learnings", "window.py", self.vault, "--today", date))
        section = json.loads(self.tool("compact-notes", "compact.py", "inspect", meeting, heading))
        self.assertEqual(section["heading"], heading)
        self.tool("kg", "kg.py", "links", "kb", "--check")
        board.write_text(board.read_text().removesuffix(story))
        with completed.open("a") as out:
            out.write("\n" + story)
        self.assertIn("story-000001", self.tool(vault, "vault_lint.py", self.vault, expected=1))
        self.assertIn("story-000001", self.tool("kg", "kg.py", "links", "kb", "--check", expected=1))
        learning.write_text(learning.read_text().replace(board.name + "#", completed.name + "#"))
        self.tool(vault, "vault_lint.py", self.vault)
        self.tool("kg", "kg.py", "links", "kb", "--check")
        page = self.tool("kg", "kg.py", "explore", "--pin", "STORY-000001", "--pin", "billing",
                         "--all-pins", "--zoom", "section", "--budget", "1024", "--json")
        self.assertLessEqual(len(page.encode()), 1024)
        self.assertIn("kb/" + completed.name, {r["path"] for r in json.loads(page)["results"]})

    def test_standalone_projects_and_a_separate_code_root(self):
        workspace = self.root / "workspace"
        projects = workspace / "PROJECTS"
        for name, topic in (("Lake", "schedule_ingest"), ("Hill", "other_project")):
            self.tool("project-knowledge-vault", "vault_scaffold.py", "--target", workspace, "--name", name)
            log = projects / name / "notes-meeting-notes.md"
            log.write_text(f"## 2026-05-01-REVIEW\nSTORY-000001 {topic}\n"
                           "## 2026-04-30-OLD\nSTORY-000002\n")
        lake = projects / "Lake"
        (self.repo / "worker.py").write_text("def refresh():\n    schedule_ingest()\n")
        for base, pins, expected in ((lake, ("STORY-000001", "schedule_ingest"), "notes-meeting-notes.md"),
                                     (self.repo, ("refresh", "schedule_ingest"), "worker.py")):
            page = self.tool("kg", "kg.py", "explore", "--root", base, "--zoom", "section",
                             "--pin", pins[0], "--pin", pins[1], "--all-pins", "--budget", "1024", "--json")
            self.assertLessEqual(len(page.encode()), 1024)
            self.assertEqual({r["path"] for r in json.loads(page)["results"]}, {expected})
            self.assertNotIn("other_project", page)
        section = self.tool("gather-learnings", "window.py", lake, "--since", "2026-05-01",
                            "--today", "2026-05-31", "--ids-only")
        self.assertEqual(section.splitlines(), ["STORY-000001"])
        self.assertFalse((self.repo / "kb").exists())
        design = projects / "Lake-DELIVERABLES" / "templates" / "design-approach.md"
        self.assertTrue(design.is_file())
        self.assertFalse((lake / "design-approach.md").exists())
