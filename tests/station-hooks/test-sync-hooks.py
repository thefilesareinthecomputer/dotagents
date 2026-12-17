#!/usr/bin/env python3
"""sync-hooks.sh end to end: it installs a hooks folder into a home's ~/.claude/hooks and writes
the settings.json wiring, reports differences with --check, removes only files it installed
itself, keeps every hook entry it does not manage, and passes the live repo's own hooks folder.

Each case copies the script beside a small hooks/ folder in a throwaway repo and points --home at
a throwaway home, so the station's real ~/.claude is never read or written.
Run: python3 tests/station-hooks/test-sync-hooks.py
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "sync-hooks.sh"

MANIFEST = {"schema": 1, "entries": [
    {"script": "guard.sh", "bindings": [{"event": "PreToolUse", "matcher": ["shell"], "timeout": 10}]},
    {"script": "notice.py", "bindings": [{"event": "SessionStart", "sources": ["startup", "resume"]}]},
    {"script": "lint.py", "bindings": [{"event": "PostToolUse", "matcher": ["file-write"]}]},
]}


class Sync(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.repo, self.home = base / "repo", base / "home"
        self.src = self.repo / "hooks"
        self.src.mkdir(parents=True)
        self.home.mkdir()
        shutil.copy2(SCRIPT, self.repo / "sync-hooks.sh")
        shutil.copy2(REPO / "hooks" / "_input.py", self.src / "_input.py")
        for name, body in (("guard.sh", "exit 0\n"), ("notice.py", "pass\n"), ("lint.py", "pass\n"),
                           ("AGENTS.md", "# rules for editors\n")):
            (self.src / name).write_text(body)
        (self.src / "manifest.json").write_text(json.dumps(MANIFEST))
        self.dest = self.home / ".claude" / "hooks"
        self.settings = self.home / ".claude" / "settings.json"

    def sync(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["bash", str(self.repo / "sync-hooks.sh"), "--home", str(self.home), *args],
                              capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)

    def wiring(self) -> list[tuple]:
        hooks = json.loads(self.settings.read_text())["hooks"]
        return sorted((ev, g.get("matcher", ""), h["command"]) for ev, gs in hooks.items() for g in gs for h in g["hooks"])

    def test_a_fresh_home_gets_the_files_and_the_wiring(self):
        self.assertEqual(self.sync("--check").returncode, 1)
        r = self.sync()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(sorted(p.name for p in self.dest.iterdir() if not p.name.startswith(".")),
                         ["_input.py", "guard.sh", "lint.py", "notice.py"])          # no markdown, no manifest
        self.assertEqual(self.wiring(), [
            ("PostToolUse", "Write|Edit|MultiEdit|NotebookEdit", "python3 ~/.claude/hooks/lint.py"),
            ("PreToolUse", "Bash", "bash ~/.claude/hooks/guard.sh"),
            ("SessionStart", "startup|resume", "python3 ~/.claude/hooks/notice.py"),
        ])
        r = self.sync("--check")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_a_settings_write_says_to_restart_open_sessions_and_a_no_op_does_not(self):
        self.assertIn("restart open Claude Code sessions", self.sync().stdout)
        self.assertNotIn("restart", self.sync().stdout)

    def test_a_guard_that_crashes_or_times_out_blocks_the_call(self):
        """Every PreToolUse handler is wired to block when it fails; no other event's is."""
        self.sync()
        hooks = json.loads(self.settings.read_text())["hooks"]
        on_failure = lambda event: [h.get("onFailure") for g in hooks[event] for h in g["hooks"]]
        self.assertEqual(on_failure("PreToolUse"), ["block"])
        for event in ("PostToolUse", "SessionStart"):
            self.assertEqual(on_failure(event), [None], event)
            self.assertNotIn("onFailure", hooks[event][0])
        self.assertNotIn("onFailure", hooks["PreToolUse"][0])    # the field belongs to the handler, not the group

    def test_check_names_a_station_whose_guards_would_fail_open(self):
        self.sync()
        data = json.loads(self.settings.read_text())
        for g in data["hooks"]["PreToolUse"]:
            for h in g["hooks"]:
                del h["onFailure"]
        self.settings.write_text(json.dumps(data))
        r = self.sync("--check")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("guard.sh (onFailure: block)", r.stdout)
        self.assertEqual(self.sync().returncode, 0)
        self.assertEqual(self.sync("--check").returncode, 0)

    def test_check_always_says_what_differs(self):
        """A duplicate entry and a stray onFailure are each named; check never exits 1 in silence."""
        self.sync()
        data = json.loads(self.settings.read_text())
        guard = data["hooks"]["PreToolUse"][0]["hooks"][0]
        data["hooks"]["PreToolUse"][0]["hooks"].append({k: v for k, v in guard.items() if k != "onFailure"})
        data["hooks"]["PostToolUse"][0]["hooks"][0]["onFailure"] = "block"
        self.settings.write_text(json.dumps(data))
        r = self.sync("--check")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("guard.sh (a second time)", r.stdout)
        self.assertIn("lint.py (onFailure: unset)", r.stdout)
        self.assertNotIn("Traceback", r.stderr)

    def test_check_names_a_changed_file_and_a_changed_wiring(self):
        self.sync()
        (self.dest / "guard.sh").write_text("exit 2\n")
        data = json.loads(self.settings.read_text())
        data["hooks"]["PreToolUse"][0]["hooks"][0]["timeout"] = 99
        self.settings.write_text(json.dumps(data))
        r = self.sync("--check")
        self.assertEqual(r.returncode, 1)
        self.assertIn("guard.sh", r.stdout)
        self.assertIn("settings.json", r.stdout)
        self.assertEqual(self.sync().returncode, 0)
        self.assertEqual(self.sync("--check").returncode, 0)

    def test_a_retired_hook_is_removed_and_a_station_file_is_kept(self):
        self.sync()
        (self.dest / "published-copy-paths.txt").write_text("station list\n")   # never came from hooks/
        (self.src / "lint.py").unlink()
        MANIFEST_NOW = {**MANIFEST, "entries": [e for e in MANIFEST["entries"] if e["script"] != "lint.py"]}
        (self.src / "manifest.json").write_text(json.dumps(MANIFEST_NOW))
        r = self.sync("--check")
        self.assertEqual(r.returncode, 1)
        self.assertIn("lint.py: retired", r.stdout)
        self.assertEqual(self.sync().returncode, 0)
        self.assertFalse((self.dest / "lint.py").exists())
        self.assertTrue((self.dest / "published-copy-paths.txt").exists())
        self.assertNotIn("PostToolUse", json.loads(self.settings.read_text())["hooks"])

    def test_hand_added_entries_and_other_settings_are_kept(self):
        self.settings.parent.mkdir(parents=True)
        self.settings.write_text(json.dumps({"model": "opus", "hooks": {"PreToolUse": [
            {"matcher": "Bash", "hooks": [{"type": "command", "command": "python3 /opt/tools/own_guard.py"}]},
            {"matcher": "Bash", "hooks": [{"type": "command", "command": "bash ~/.claude/hooks/old_guard.sh"}]}]}}))
        self.assertEqual(self.sync().returncode, 0)
        data = json.loads(self.settings.read_text())
        self.assertEqual(data["model"], "opus")
        commands = [c for _, _, c in self.wiring()]
        self.assertIn("python3 /opt/tools/own_guard.py", commands)
        self.assertNotIn("bash ~/.claude/hooks/old_guard.sh", commands)       # managed folder, not in the manifest

    def test_the_old_seeders_ledger_stands_in_on_the_first_run(self):
        self.dest.mkdir(parents=True)
        (self.dest / "retired_hook.py").write_text("pass\n")
        (self.dest / "station-notes.txt").write_text("mine\n")
        (self.dest / ".seed-hooks.json").write_text(json.dumps({"files": ["retired_hook.py", "guard.sh"]}))
        self.assertEqual(self.sync().returncode, 0)
        self.assertFalse((self.dest / "retired_hook.py").exists())
        self.assertTrue((self.dest / "station-notes.txt").exists())
        self.assertFalse((self.dest / ".seed-hooks.json").exists())

    def test_a_manifest_naming_a_missing_script_stops_before_writing(self):
        (self.src / "notice.py").unlink()
        r = self.sync()
        self.assertEqual(r.returncode, 3)
        self.assertIn("notice.py", r.stderr)
        self.assertFalse(self.settings.exists())


class LiveRepo(unittest.TestCase):
    def test_the_repo_hooks_folder_is_flat_and_renders(self):
        self.assertEqual([p.name for p in (REPO / "hooks").iterdir() if p.is_dir() and p.name != "__pycache__"], [])
        r = subprocess.run(["bash", str(SCRIPT), "--render"], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("PreToolUse", json.loads(r.stdout))


if __name__ == "__main__":
    unittest.main()
