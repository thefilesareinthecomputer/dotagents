"""Tests for sync_antigravity_agents.py: translating canonical agents/*.md into
Antigravity subagent files under ~/.gemini/config/agents/ with strict tool/model
validation, non-destructive local preservation, pruning of removed managed files,
and byte/mtime idempotence."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SCRIPTS))
import sync_antigravity_agents as saa  # noqa: E402


def run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPTS / "sync_antigravity_agents.py"), *args],
        capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL,
    )


class Translation(unittest.TestCase):
    def test_translates_all_repo_agents_with_verified_antigravity_fields(self):
        agents_dir = REPO / "agents"
        sources = sorted(agents_dir.glob("*.md"))
        self.assertGreaterEqual(len(sources), 7)
        translated = {p.name: saa.translate_agent(p, REPO) for p in sources}

        # Read-write worker with skill
        worker = translated["worker.md"]
        self.assertIn("name: worker\n", worker)
        self.assertIn("subagent: true\n", worker)
        self.assertIn("mainAgent: false\n", worker)
        self.assertIn("model: flash\n", worker)
        self.assertIn("commandExecutionPolicy: sandbox\n", worker)
        for tool in ("read_file", "write_file", "edit_file", "run_command", "manage_task", "send_message"):
            self.assertIn(f"  - {tool}\n", worker)
        self.assertIn(f"  - {(REPO / 'skills' / 'fast').resolve()}\n", worker)
        self.assertIn("# Worker\n", worker)

        # Security reviewer: opus -> pro, skill path resolved, no write/edit tools
        sec = translated["my-security-reviewer.md"]
        self.assertIn("model: pro\n", sec)
        self.assertIn("commandExecutionPolicy: sandbox\n", sec)
        self.assertIn(f"  - {(REPO / 'skills' / 'my-security-review-checklist').resolve()}\n", sec)
        self.assertNotIn("  - write_file\n", sec)
        self.assertNotIn("  - edit_file\n", sec)

        # Researcher: no Bash/Grep/Glob -> commandExecutionPolicy: off, search_web + read_file + write_file
        res = translated["researcher.md"]
        self.assertIn("model: flash\n", res)
        self.assertIn("commandExecutionPolicy: off\n", res)
        for tool in ("search_web", "read_file", "write_file", "send_message"):
            self.assertIn(f"  - {tool}\n", res)
        self.assertNotIn("  - run_command\n", res)
        self.assertNotIn("effort:", res)
        self.assertNotIn("maxTurns:", res)

        # Advisor: inherit model, search_web + read_file + run_command
        adv = translated["advisor.md"]
        self.assertIn("model: inherit\n", adv)
        self.assertIn("  - search_web\n", adv)
        self.assertNotIn("  - write_file\n", adv)

    def test_rejects_unknown_tool_or_model_or_missing_skill(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "agents").mkdir()
            (repo / "skills").mkdir()

            bad_tool = repo / "agents" / "bad-tool.md"
            bad_tool.write_text("---\nname: bad-tool\ndescription: x\ntools: Read, MysteryTool\nmodel: sonnet\n---\nbody\n")
            with self.assertRaises(saa.SyncError) as ctx:
                saa.translate_agent(bad_tool, repo)
            self.assertIn("MysteryTool", str(ctx.exception))

            bad_model = repo / "agents" / "bad-model.md"
            bad_model.write_text("---\nname: bad-model\ndescription: x\ntools: Read\nmodel: gpt-99\n---\nbody\n")
            with self.assertRaises(saa.SyncError) as ctx:
                saa.translate_agent(bad_model, repo)
            self.assertIn("gpt-99", str(ctx.exception))

            bad_skill = repo / "agents" / "bad-skill.md"
            bad_skill.write_text("---\nname: bad-skill\ndescription: x\ntools: Read\nmodel: sonnet\nskills:\n  - missing-skill\n---\nbody\n")
            with self.assertRaises(saa.SyncError) as ctx:
                saa.translate_agent(bad_skill, repo)
            self.assertIn("missing-skill", str(ctx.exception))


class SyncLifecycle(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.home = self.root / "home"
        self.repo = self.root / "repo"
        (self.home).mkdir()
        (self.repo / "agents").mkdir(parents=True)
        (self.repo / "skills" / "fast").mkdir(parents=True)
        (self.repo / "skills" / "fast" / "SKILL.md").write_text("---\nname: fast\ndescription: fast\n---\n")
        (self.repo / "agents" / "alpha.md").write_text(
            "---\nname: alpha\ndescription: Alpha helper: checks files.\ntools: Read, Grep\nmodel: sonnet\n---\n\nAlpha body.\n"
        )
        (self.repo / "agents" / "beta.md").write_text(
            "---\nname: beta\ndescription: Beta worker.\ntools: Read, Write, Edit, Bash\nmodel: opus\nskills:\n  - fast\n---\n\nBeta body.\n"
        )

    def test_check_apply_idempotent_preserve_local_and_prune_removed(self):
        dest = self.home / ".gemini" / "config" / "agents"
        # Check before apply exits 1 (needs action)
        r = run_cli("--check", "--home", str(self.home), "--repo", str(self.repo))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("alpha.md", r.stdout)
        self.assertFalse(dest.exists())

        # Create an unmanaged station-local agent and a conflicting unmanaged same-name file
        dest.mkdir(parents=True)
        local_only = dest / "my-local.md"
        local_only.write_text("station local agent\n")
        conflict = dest / "alpha.md"
        conflict.write_text("user customized alpha\n")

        # Apply writes beta.md, skips unmanaged conflicting alpha.md, preserves my-local.md
        r = run_cli("--home", str(self.home), "--repo", str(self.repo))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(local_only.read_text(), "station local agent\n")
        self.assertEqual(conflict.read_text(), "user customized alpha\n")
        self.assertIn("skip local", r.stdout)
        beta = dest / "beta.md"
        self.assertTrue(beta.is_file())
        self.assertIn("model: pro\n", beta.read_text())

        # Remove the local conflict so alpha.md gets managed cleanly
        conflict.unlink()
        r = run_cli("--home", str(self.home), "--repo", str(self.repo))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(conflict.is_file())
        self.assertIn("Alpha body.\n", conflict.read_text())

        # Check is now clean (exit 0) and apply is byte- and mtime-idempotent
        r = run_cli("--check", "--home", str(self.home), "--repo", str(self.repo))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in (conflict, beta, local_only)}
        r = run_cli("--home", str(self.home), "--repo", str(self.repo))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(before, {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in (conflict, beta, local_only)})

        # Removing a managed agent upstream prunes it on next sync without touching local_only
        (self.repo / "agents" / "beta.md").unlink()
        r = run_cli("--check", "--home", str(self.home), "--repo", str(self.repo))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("beta.md", r.stdout)
        r = run_cli("--home", str(self.home), "--repo", str(self.repo))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse(beta.exists())
        self.assertTrue(local_only.exists())
        self.assertTrue(conflict.exists())

    def test_refuses_symlinked_agents_dir(self):
        real_other = self.root / "elsewhere"
        real_other.mkdir()
        dest = self.home / ".gemini" / "config" / "agents"
        dest.parent.mkdir(parents=True)
        os.symlink(real_other, dest)
        r = run_cli("--home", str(self.home), "--repo", str(self.repo))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("symlink", r.stderr)


if __name__ == "__main__":
    unittest.main()
