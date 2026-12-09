#!/usr/bin/env python3
"""Tests for scripts/seed_hooks.py: the effect oracle, idempotence, hand-added
entries surviving, retirement, first-run adoption, the Codex refusal and the
duplicate-basename check. Stdlib unittest, temp home and temp repo copies.
Run: python3 -m unittest discover -s skills/agent-cc-configs-sync/tests -v

The CLI runs in this process (`run`). `apply`'s hook-standard gate checks every hook in the repo
and takes about 13 s, and its answer depends on the repo alone, so these cases do not pay for it
each: setUpModule marks the live repo as checked, the gate's own behavior is tested against a
stand-in checker in a repo copy, and the real checker still runs end to end in test_seed.py's
full apply. One case here runs the script as a command.
"""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import traceback
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
SCRIPT = HERE.parent / "scripts" / "seed_hooks.py"
ORACLE = json.loads((HERE / "fixtures" / "claude-code-hooks-2026-10-13.json").read_text())["hooks"]

spec = importlib.util.spec_from_file_location("seed_hooks", SCRIPT)
sh = importlib.util.module_from_spec(spec)
sys.modules["seed_hooks"] = sh
spec.loader.exec_module(sh)
hi = sh.load_input_module(REPO)


def run(*args, repo=REPO):
    """The script's main() in this process, with what a caller of the command would see: the exit
    code, stdout and stderr. An exception main() lets through is a traceback and exit 1 there."""
    argv = [*args, "--repo", str(repo)]
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = sh.main(argv)
        except SystemExit as exc:           # argparse on a usage error
            code = exc.code if isinstance(exc.code, int) else 1
        except Exception:                   # shown as the command would show it
            traceback.print_exc()
            code = 1
    return subprocess.CompletedProcess([str(SCRIPT), *argv], code or 0, out.getvalue(), err.getvalue())


LIVE_GATE = (REPO.resolve(), "claude-code")


def setUpModule():
    sh._GATE_PASSED.add(LIVE_GATE)


def tearDownModule():
    sh._GATE_PASSED.discard(LIVE_GATE)


def run_command(*args, repo=REPO):
    """The script as a command, for the one case that checks the entry point itself."""
    return subprocess.run([sys.executable, str(SCRIPT), *args, "--repo", str(repo)],
                          text=True, capture_output=True, timeout=120)


def copy_repo(dst: Path) -> Path:
    shutil.copytree(REPO / "hooks", dst / "hooks", ignore=shutil.ignore_patterns("__pycache__", "tests"))
    (dst / "specs/claude-code").mkdir(parents=True)
    shutil.copy2(REPO / "specs/claude-code/settings.json", dst / "specs/claude-code/settings.json")
    return dst


class Render(unittest.TestCase):
    def test_claude_code_equals_the_oracle_in_effect(self):
        entries, _ = sh.load_seeds(REPO, "claude-code")
        rendered, skips, managed = sh.render(entries, "claude-code", hi)
        self.assertEqual(sh.tuples(rendered, hi), sh.tuples(ORACLE, hi))
        self.assertEqual(skips, [])
        self.assertEqual(len(managed), 40)

    def test_codex_wires_nothing_until_a_hook_is_generalized(self):
        # every hook is bound to Claude Code (hooks/claude-code/); the root holds none yet
        entries, _ = sh.load_seeds(REPO, "codex")
        rendered, skips, managed = sh.render(entries, "codex", hi)
        self.assertEqual((rendered, managed, skips), ({}, [], []))

    def test_a_root_hook_not_tested_for_a_harness_is_skipped_with_the_reason(self):
        entries = [{"script": "x.sh", "_harnesses": ["claude-code"], "_folder": REPO,
                    "bindings": [{"event": "PreToolUse", "matcher": ["shell"]}]}]
        rendered, skips, managed = sh.render(entries, "codex", hi)
        self.assertEqual((rendered, managed), ({}, []))
        self.assertEqual(len(skips), 1)
        self.assertIn("not tested against codex", skips[0])

    def test_partial_projection_and_source_skip(self):
        entries = [
            {"script": "x.sh", "_harnesses": ["codex"], "_folder": REPO,
             "bindings": [{"event": "PreToolUse", "matcher": ["file-read", "shell"]},
                          {"event": "SessionStart", "sources": ["startup", "resume"]},
                          {"event": "SessionStart", "sources": ["compact"]},
                          {"event": "Notification"}]},
        ]
        rendered, skips, managed = sh.render(entries, "codex", hi)
        self.assertEqual(rendered, {
            "PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "bash ~/.codex/hooks/x.sh"}]}],
            "SessionStart": [{"matcher": "startup", "hooks": [{"type": "command", "command": "bash ~/.codex/hooks/x.sh"}]}],
        })
        self.assertEqual(managed, ["bash ~/.codex/hooks/x.sh"])
        self.assertEqual(len(skips), 4)
        self.assertIn("file-read has no codex tool; written for Bash", skips[0])
        self.assertIn("source resume not captured for codex; written for startup", skips[1])
        self.assertIn("source compact not captured for codex; binding skipped", skips[2])
        self.assertIn("no Notification event", skips[3])

    def test_binding_with_no_mappable_class_is_skipped(self):
        entries = [{"script": "x.sh", "_harnesses": ["codex"], "_folder": REPO,
                    "bindings": [{"event": "PreToolUse", "matcher": ["search"]}]}]
        rendered, skips, _ = sh.render(entries, "codex", hi)
        self.assertEqual(rendered, {})
        self.assertIn("binding skipped", skips[0])


class Station(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="seed-hooks-"))
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.settings = self.home / ".claude" / "settings.json"
        self.hooks = self.home / ".claude" / "hooks"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def cc(self, cmd):
        return run(cmd, "--harness", "claude-code", "--home", str(self.home))

    def test_apply_then_clean(self):
        r = self.cc("apply")
        self.assertEqual(r.returncode, 0, r.stderr)
        doc = json.loads(self.settings.read_text())
        self.assertEqual(sh.tuples(doc["hooks"], hi), sh.tuples(ORACLE, hi))
        self.assertTrue((self.hooks / "guard-rm.sh").is_file())
        self.assertTrue((self.hooks / "_require.sh").is_file())
        self.assertTrue((self.hooks / "daily_scan_check.py").is_file())
        self.assertFalse((self.hooks / "manifest.json").exists())
        ledger = json.loads((self.hooks / sh.LEDGER_NAME).read_text())
        self.assertEqual(len(ledger["entries"]), 47)
        self.assertEqual(sh.ledger_tuples(ledger, hi), sh.tuples(ORACLE, hi))
        r = self.cc("plan")
        self.assertIn("clean: nothing to apply", r.stdout)
        r = self.cc("apply")
        self.assertNotIn("applied", r.stdout)

    def test_check_exit_codes(self):
        r = self.cc("apply")
        self.assertEqual(r.returncode, 0, r.stderr)
        r = run("plan", "--check", "--harness", "claude-code", "--home", str(self.home))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        # Regroup without changing effect: split the first multi-hook group in two.
        doc = json.loads(self.settings.read_text())
        groups = doc["hooks"]["PreToolUse"]
        i = next(n for n, g in enumerate(groups) if len(g["hooks"]) > 1)
        first, rest = dict(groups[i], hooks=groups[i]["hooks"][:1]), dict(groups[i], hooks=groups[i]["hooks"][1:])
        groups[i:i + 1] = [first, rest]
        self.settings.write_text(json.dumps(doc))
        r = run("plan", "--check", "--harness", "claude-code", "--home", str(self.home))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("same effect; grouping differs", r.stdout)
        (self.hooks / "guard-rm.sh").unlink()
        r = run("plan", "--check", "--harness", "claude-code", "--home", str(self.home))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.settings.write_text("[]")
        r = run("plan", "--check", "--harness", "claude-code", "--home", str(self.home))
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn("an object expected", r.stderr)

    def test_hand_added_entry_and_other_keys_survive(self):
        self.settings.parent.mkdir(parents=True)
        self.settings.write_text(json.dumps({"model": "opus", "hooks": {"PreToolUse": [
            {"matcher": "Bash", "hooks": [{"type": "command", "command": "bash ~/.claude/hooks/mine.sh"}]}]}}))
        r = self.cc("plan")
        self.assertIn("kept_unmanaged PreToolUse Bash bash ~/.claude/hooks/mine.sh", r.stdout)
        r = self.cc("apply")
        self.assertEqual(r.returncode, 0, r.stderr)
        doc = json.loads(self.settings.read_text())
        self.assertEqual(doc["model"], "opus")
        cmds = [h["command"] for g in doc["hooks"]["PreToolUse"] for h in g["hooks"]]
        self.assertIn("bash ~/.claude/hooks/mine.sh", cmds)
        self.assertEqual(sh.tuples(doc["hooks"], hi) - sh.tuples(ORACLE, hi),
                         {("PreToolUse", frozenset({"Bash"}), "bash ~/.claude/hooks/mine.sh", None)})

    def test_first_run_adopts_by_path_and_fixes_the_timeout(self):
        self.settings.parent.mkdir(parents=True)
        self.settings.write_text(json.dumps({"hooks": {"PreToolUse": [
            {"matcher": "Bash", "hooks": [{"type": "command", "command": f"bash {self.home}/.claude/hooks/guard-rm.sh",
                                           "timeout": 99}]}]}}))
        r = self.cc("apply")
        self.assertEqual(r.returncode, 0, r.stderr)
        doc = json.loads(self.settings.read_text())
        guard = [(h["command"], h.get("timeout")) for g in doc["hooks"]["PreToolUse"]
                 for h in g["hooks"] if h["command"].endswith("guard-rm.sh")]
        self.assertEqual(guard, [("bash ~/.claude/hooks/guard-rm.sh", 10)])

    def test_retired_entry_is_reported_then_removed(self):
        self.cc("apply")
        ledger = json.loads((self.hooks / sh.LEDGER_NAME).read_text())
        old = "python3 ~/.claude/hooks/old_gate.py"
        ledger["entries"].append(["PreToolUse", "Bash", old, None])
        ledger["files"].append("old_gate.py")
        (self.hooks / sh.LEDGER_NAME).write_text(json.dumps(ledger))
        (self.hooks / "old_gate.py").write_text("print()\n")
        doc = json.loads(self.settings.read_text())
        doc["hooks"]["PreToolUse"].append({"matcher": "Bash", "hooks": [{"type": "command", "command": old}]})
        self.settings.write_text(json.dumps(doc))
        r = self.cc("plan")
        self.assertIn(f"retired  PreToolUse Bash {old}", r.stdout)
        self.assertIn("retired  old_gate.py", r.stdout)
        r = self.cc("apply")
        self.assertEqual(r.returncode, 0, r.stderr)
        doc = json.loads(self.settings.read_text())
        self.assertNotIn(old, [h["command"] for g in doc["hooks"]["PreToolUse"] for h in g["hooks"]])
        self.assertTrue((self.hooks / "old_gate.py").exists(), "files are reported, never deleted")

    def test_hand_wired_manifest_script_on_another_matcher_survives(self):
        self.settings.parent.mkdir(parents=True)
        mine = {"matcher": "mcp__.*", "hooks": [{"type": "command", "command": "bash ~/.claude/hooks/guard-rm.sh"}]}
        self.settings.write_text(json.dumps({"hooks": {"PreToolUse": [mine]}}))
        r = self.cc("plan")
        self.assertIn("kept_unmanaged PreToolUse mcp__.* bash ~/.claude/hooks/guard-rm.sh", r.stdout)
        self.assertNotIn("retired", r.stdout)
        self.cc("apply")
        doc = json.loads(self.settings.read_text())
        self.assertIn(mine, doc["hooks"]["PreToolUse"])
        r = self.cc("plan")
        self.assertIn("clean: nothing to apply", r.stdout)

    def test_symlinked_destination_is_refused(self):
        self.hooks.mkdir(parents=True)
        (self.hooks / "guard-rm.sh").symlink_to(self.tmp / "elsewhere")
        r = self.cc("apply")
        self.assertEqual(r.returncode, 1)
        self.assertIn("symlink", r.stderr)
        self.assertFalse(self.settings.exists())

    def test_the_script_runs_as_a_command(self):
        r = run_command("plan", "--harness", "claude-code", "--home", str(self.home))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("seed-hooks claude-code:", r.stdout)
        self.assertFalse(self.hooks.exists())          # plan writes nothing
        r = run_command("apply", "--harness", "no-such-harness", "--home", str(self.home))
        self.assertNotEqual(r.returncode, 0)

    def gated_repo(self, checker: str = None) -> Path:
        """A copy of the repo's hooks with a stand-in for the hook checker: `checker` is its
        source, and with none the checker is missing. Each run of it adds a line to the file
        `check_hooks.py.ran` beside it."""
        repo = copy_repo(self.tmp / "repo")
        if checker is not None:
            path = repo / "skills" / "hook-design" / "scripts" / "check_hooks.py"
            path.parent.mkdir(parents=True)
            path.write_text("import sys\nopen(sys.argv[0] + '.ran', 'a').write(' '.join(sys.argv[1:]) + '\\n')\n" + checker)
        return repo

    def test_apply_seeds_nothing_when_the_hook_check_fails_or_is_missing_and_checks_once_per_process(self):
        # the checker is missing: nothing is copied or wired, and the message names the file
        repo = self.gated_repo()
        r = run("apply", "--harness", "claude-code", "--home", str(self.home), repo=repo)
        self.assertEqual(r.returncode, 1)
        self.assertIn(f"{repo.resolve() / 'skills/hook-design/scripts/check_hooks.py'} is missing, so the hooks cannot be "
                      "checked against the hook standard and nothing is seeded.", r.stderr)
        self.assertFalse(self.hooks.exists() or self.settings.exists())
        shutil.rmtree(repo)
        # the checker fails: its FAIL lines are the refusal, and nothing is seeded
        repo = self.gated_repo("print('PASS    a.sh')\nprint('FAIL    b.sh: no failure ending')\nsys.exit(1)\n")
        r = run("apply", "--harness", "claude-code", "--home", str(self.home), repo=repo)
        self.assertEqual(r.returncode, 1)
        self.assertIn("the hook standard check failed, so nothing is seeded:\nFAIL    b.sh: no failure ending\nNext step:", r.stderr)
        self.assertFalse(self.hooks.exists() or self.settings.exists())
        # plan never runs it, and a failed check is not remembered as a pass
        ran = repo / "skills" / "hook-design" / "scripts" / "check_hooks.py.ran"
        self.assertEqual(run("plan", "--harness", "claude-code", "--home", str(self.home), repo=repo).returncode, 0)
        self.assertEqual(run("apply", "--harness", "claude-code", "--home", str(self.home), repo=repo).returncode, 1)
        self.assertEqual(len(ran.read_text().splitlines()), 2)
        shutil.rmtree(repo)
        # a checker that fails without a FAIL line: what it said on stderr is the refusal
        repo = self.gated_repo("print('the manifest does not load', file=sys.stderr)\nsys.exit(2)\n")
        r = run("apply", "--harness", "claude-code", "--home", str(self.home), repo=repo)
        self.assertEqual(r.returncode, 1)
        self.assertIn("the hook standard check failed, so nothing is seeded:\nthe manifest does not load\nNext step:", r.stderr)
        self.assertFalse(self.hooks.exists() or self.settings.exists())
        shutil.rmtree(repo)
        # the checker passes: the hooks are seeded, it was asked about this harness and repo, and a
        # second apply in the same process does not run it again
        repo = self.gated_repo("sys.exit(0)\n")
        self.addCleanup(sh._GATE_PASSED.discard, (repo.resolve(), "claude-code"))    # the pass this case leaves behind
        ran = repo / "skills" / "hook-design" / "scripts" / "check_hooks.py.ran"
        r = run("apply", "--harness", "claude-code", "--home", str(self.home), repo=repo)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.hooks / "guard-rm.sh").is_file())
        self.assertEqual(ran.read_text().splitlines(), [f"check --harness claude-code --repo {repo.resolve()}"])
        (self.hooks / "guard-rm.sh").unlink()           # something to write again
        self.assertEqual(run("apply", "--harness", "claude-code", "--home", str(self.home), repo=repo).returncode, 0)
        self.assertEqual(len(ran.read_text().splitlines()), 1)

    def test_codex_with_nothing_tested_wires_nothing(self):
        r = run("plan", "--harness", "codex", "--home", str(self.home))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("0 managed commands", r.stdout)
        self.assertIn("nothing to wire", r.stdout)
        self.assertNotIn("copy ", r.stdout)
        self.assertNotIn("no capture fixture", r.stdout)
        r = run("apply", "--harness", "codex", "--home", str(self.home))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse((self.home / ".codex").exists())

    def test_codex_apply_refuses_without_its_fixture(self):
        tmp = Path(tempfile.mkdtemp(prefix="seed-hooks-nofix-"))
        try:
            repo = copy_repo(tmp / "repo")
            (repo / "hooks" / "tests" / "fixtures").mkdir(parents=True)
            r = run("apply", "--harness", "codex", "--home", str(self.home), repo=repo)
            self.assertEqual(r.returncode, 3)
            self.assertIn("capture fixture", r.stderr)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_codex_features_off_is_reported(self):
        (self.home / ".codex").mkdir()
        (self.home / ".codex" / "config.toml").write_text("[features]\nhooks = false\n")
        r = run("plan", "--harness", "codex", "--home", str(self.home))
        self.assertIn("hooks = false", r.stdout)


class RepoChecks(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="seed-hooks-repo-"))
        self.repo = copy_repo(self.tmp / "repo")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_rules_and_readme_files_are_never_seeded(self):
        # The folder-rules files and any other markdown beside the hooks are
        # documentation for agents editing the repo, never station files.
        for name in ("AGENTS.md", "CLAUDE.md", "README.md"):
            (self.repo / "hooks" / name).write_text("# rules\n")
            (self.repo / "hooks/claude-code" / name).write_text("# rules\n")
        _, files = sh.load_seeds(self.repo, "claude-code")
        names = {f.name for f in files}
        self.assertFalse(names & {"AGENTS.md", "CLAUDE.md", "README.md"}, names)
        self.assertNotIn(sh.LEDGER_NAME, names)
        self.assertIn("_require.sh", names)
        self.assertIn("reject-words.json", names)

    def test_live_repo_seeds_no_markdown(self):
        _, files = sh.load_seeds(REPO, "claude-code")
        self.assertEqual([f.name for f in files if f.suffix == ".md"], [])

    def test_a_hook_in_the_root_and_a_harness_folder_is_refused(self):
        shutil.copy2(self.repo / "hooks" / "_require.sh", self.repo / "hooks/claude-code/_require.sh")
        r = run("render", "--harness", "claude-code", repo=self.repo)
        self.assertEqual(r.returncode, 1)
        self.assertIn("_require.sh is in both", r.stderr)
        self.assertIn("a hook lives in exactly one folder of hooks/", r.stderr)

    def test_a_hook_in_two_harness_folders_is_refused_for_every_harness(self):
        # the check covers every harness folder, not only the one being seeded
        codex = self.repo / "hooks" / "codex"
        codex.mkdir()
        (codex / "manifest.json").write_text(json.dumps({"schema": 1, "harness": "codex", "entries": []}))
        shutil.copy2(self.repo / "hooks/claude-code/guard-rm.sh", codex / "guard-rm.sh")
        r = run("render", "--harness", "claude-code", repo=self.repo)
        self.assertEqual(r.returncode, 1)
        self.assertIn("guard-rm.sh is in both", r.stderr)

    def test_the_live_repo_keeps_every_hook_in_one_folder(self):
        sh.check_one_home(REPO)
        self.assertEqual([p.name for p in sh.harness_folders(REPO)], ["claude-code"])

    def test_the_git_hooks_beside_the_agent_hooks_are_never_seeded(self):
        root = REPO / "hooks"
        links = {p.name for p in root.iterdir() if p.is_symlink() and os.readlink(p) == "dispatch"}
        # every link to the dispatcher is listed, so a new git hook name cannot leak into a station
        # exactly the links: a listed name that became a real file would be skipped by the
        # seeder and run by git in every repo
        self.assertEqual(sh.GIT_HOOK_FILES - {"dispatch", "install-git-hooks.sh"}, links)
        self.assertTrue((root / "dispatch").is_file() and not (root / "dispatch").is_symlink())
        # git changes its own behavior when these merely exist (hooks/dispatch says why)
        for absent in ("proc-receive", "push-to-checkout"):
            self.assertFalse((root / absent).exists() or (root / absent).is_symlink(), absent)
        _, files = sh.load_seeds(REPO, "claude-code")
        self.assertEqual({f.name for f in files} & sh.GIT_HOOK_FILES, set())

    def test_a_harness_folder_with_files_but_no_manifest_is_refused(self):
        codex = self.repo / "hooks" / "codex"
        codex.mkdir()
        shutil.copy2(self.repo / "hooks/claude-code/guard-rm.sh", codex / "guard-rm.sh")
        r = run("render", "--harness", "codex", repo=self.repo)
        self.assertEqual(r.returncode, 1)
        self.assertIn("holds hook files but no manifest.json", r.stderr)

    def test_a_linked_folder_is_never_a_harness_folder(self):
        # a link named like a harness neither joins the one-folder check nor seeds files
        (self.repo / "hooks" / "linked").symlink_to(self.repo / "hooks" / "claude-code")
        self.assertEqual([p.name for p in sh.harness_folders(self.repo)], ["claude-code"])
        sh.check_one_home(self.repo)
        r = run("render", "--harness", "linked", repo=self.repo)
        self.assertEqual(r.returncode, 1)
        self.assertIn("is a link", r.stderr)

    def test_script_name_with_a_path_is_refused(self):
        (self.repo / "x").mkdir()
        (self.repo / "x" / "evil.sh").write_text("exit 0\n")
        m = self.repo / "hooks" / "claude-code" / "manifest.json"
        data = json.loads(m.read_text())
        data["entries"][0]["script"] = "../x/evil.sh"
        m.write_text(json.dumps(data))
        r = run("render", "--harness", "claude-code", repo=self.repo)
        self.assertEqual(r.returncode, 1)
        self.assertIn("not a plain filename", r.stderr)

    def test_missing_script_is_refused(self):
        m = self.repo / "hooks" / "claude-code" / "manifest.json"
        data = json.loads(m.read_text())
        data["entries"][0]["script"] = "ghost.sh"
        m.write_text(json.dumps(data))
        r = run("render", "--harness", "claude-code", repo=self.repo)
        self.assertEqual(r.returncode, 1)
        self.assertIn("missing script ghost.sh", r.stderr)

    def test_seed_regenerates_once_then_no_op(self):
        seed = self.repo / "specs/claude-code/settings.json"
        doc = json.loads(seed.read_text())
        doc["hooks"] = {}
        seed.write_text(json.dumps(doc))
        r = run("seed", "--harness", "claude-code", repo=self.repo)
        self.assertIn("regenerated", r.stdout)
        doc = json.loads(seed.read_text())
        self.assertEqual(sh.tuples(doc["hooks"], hi), sh.tuples(ORACLE, hi))
        r = run("seed", "--harness", "claude-code", repo=self.repo)
        self.assertIn("already matches", r.stdout)
        r = run("seed", "--harness", "codex", repo=self.repo)
        self.assertEqual(r.returncode, 1)


if __name__ == "__main__":
    unittest.main()
