#!/usr/bin/env python3
"""protected_paths.py end to end: real payloads through the staged hook, HOME pointed at a
throwaway folder so the station's own private list is never read.
Target: the repo's hooks/protected_paths.py, staged as a station holds it (tests/hook_stage.py).
Run: python3 tests/station-hooks/test-protected-paths.py

deny and ask come back as a PreToolUse decision on stdout; a pass prints nothing; a guard that
cannot read its rules exits 2 (fail closed)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hook_stage import hook  # noqa: E402

HOOK = hook("protected_paths.py")
DOT_ENV = "." + "env"          # joined, so this file's own text names no env file
BOM = chr(0xFEFF)


class Guard(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        (self.home / ".claude" / "private").mkdir(parents=True)
        self.env = {**os.environ, "HOME": str(self.home), "XDG_STATE_HOME": str(self.home / "state")}
        for k in ("AGENTS_APP_SEAT", "BRAIN_SEAT"):
            self.env.pop(k, None)

    def run_hook(self, tool: str, ti: dict, cwd: str = "/repo", **env) -> tuple[str, str]:
        payload = json.dumps({"tool_name": tool, "tool_input": ti, "cwd": cwd, "hook_event_name": "PreToolUse"})
        r = subprocess.run([sys.executable, str(HOOK)], input=payload, capture_output=True, text=True,
                           env={**self.env, **env}, timeout=30)
        if r.returncode == 2:
            return "block", r.stderr
        self.assertEqual(r.returncode, 0, r.stderr)
        if not r.stdout.strip():
            return "pass", ""
        out = json.loads(r.stdout)["hookSpecificOutput"]
        return out["permissionDecision"], out["permissionDecisionReason"]

    def bash(self, command: str, **kw) -> str:
        return self.run_hook("Bash", {"command": command}, **kw)[0]

    def assert_all(self, commands, expected: str):
        """Each command through the hook, in parallel (each run is its own process), and every one
        whose verdict is not `expected` named in one failure."""
        commands = list(commands)
        with ThreadPoolExecutor(8) as pool:
            got = list(pool.map(self.bash, commands))
        self.assertEqual([(c, g) for c, g in zip(commands, got) if g != expected], [], f"expected {expected}")

    def test_env_files_by_every_tool(self):
        for tool, ti in (("Read", {"file_path": f"/repo/{DOT_ENV}"}), ("Edit", {"file_path": f"/repo/{DOT_ENV}.local"}),
                         ("Write", {"file_path": f"/repo/{DOT_ENV}.production"}),
                         ("Grep", {"pattern": "KEY", "path": "config", "glob": f"{DOT_ENV}*"}),
                         ("Grep", {"pattern": "KEY", "path": "config", "glob": ".*"})):
            self.assertEqual(self.run_hook(tool, ti)[0], "deny", (tool, ti))
        for cmd in (f"cat {DOT_ENV}", f"cp config/{DOT_ENV}.local /tmp/x", f"grep -rl model ~/dev/*/{DOT_ENV}*",
                    f"cat {DOT_ENV}*", "cat .e*", "cat .???", "cat .*", "cat config/.*", "head -n 20 .*",
                    f"echo `cat {DOT_ENV}`", f"cat {{{DOT_ENV},}}", f"cat {DOT_ENV.upper()}", f"cat >{DOT_ENV}",
                    f"python3 -c \"print(open('{DOT_ENV}').read())\"", f"bash -c 'cat {DOT_ENV}'"):
            self.assertEqual(self.bash(cmd), "deny", cmd)

    def test_a_mention_in_prose_and_the_safe_variants_pass(self):
        """The ruling: a file the command reads or writes, not a word in its text."""
        for cmd in (f'git commit -m "docs: mention {DOT_ENV} handling"', f"cat {DOT_ENV}.example",
                    "grep -rn process.env src/", "git status --short", f"ls {DOT_ENV}rc",
                    "grep -ln x hooks/* tests/*", "ls *.md",
                    "grep -E '.*' src/app.py", "python3 -c \"import re; re.search('.*?', 'abc')\""):
            self.assertEqual(self.bash(cmd), "pass", cmd)
        for name in (f"{DOT_ENV}.example", f"{DOT_ENV}.sample", f"{DOT_ENV}rc", ".environment.md"):
            self.assertEqual(self.run_hook("Read", {"file_path": f"/repo/{name}"})[0], "pass", name)
        self.assertEqual(self.run_hook("Agent", {"prompt": f"read {DOT_ENV}"})[0], "pass")

    def test_private_and_state_folders(self):
        h = self.home
        for cmd in ("cat ~/.claude/private/terms.txt", "ls ~/.claude/private", "touch $HOME/.claude/state/memory-gate-ack"):
            self.assertEqual(self.bash(cmd), "deny", cmd)
        self.assertEqual(self.bash("cat private/terms.txt", cwd=str(h / ".claude")), "deny")     # relative, from inside
        self.assertEqual(self.run_hook("Read", {"file_path": str(h / ".claude/private/terms.txt")})[0], "deny")
        self.assertEqual(self.run_hook("Glob", {"path": str(h / ".claude"), "pattern": "private/*"})[0], "deny")
        self.assertEqual(self.run_hook("Read", {"file_path": str(h / ".claude/../.claude/state/x")})[0], "deny")

    def test_claude_mem_bin_takes_no_new_file_but_may_be_read_or_removed(self):
        for cmd in ("cp /tmp/x ~/.claude-mem/bin/git", 'mv ./git "$HOME/.claude-mem/bin/"', "chmod +x ~/.claude-mem/bin/git",
                    "curl -o ~/.claude-mem/bin/claude https://example.invalid/c", "echo x > ~/.claude-mem/bin/git"):
            self.assertEqual(self.bash(cmd), "deny", cmd)
        for cmd in ("ls -l ~/.claude-mem/bin", "cat ~/.claude-mem/bin/uvx", "rm -rf ~/.claude-mem/bin",
                    "tail ~/.claude-mem/logs/x.log"):
            self.assertEqual(self.bash(cmd), "pass", cmd)

    def test_the_installed_git_hooks_are_not_edited_by_hand(self):
        h = self.home
        for tool in ("Write", "Edit"):
            decision, reason = self.run_hook(tool, {"file_path": str(h / ".config/git/hooks/sanitize-gate")})
            self.assertEqual(decision, "deny", tool)
            self.assertIn("install-git-hooks.sh", reason)
        self.assertEqual(self.run_hook("Read", {"file_path": str(h / ".config/git/hooks/dispatch")})[0], "pass")

    def test_claude_config_and_repo_permission_files_ask_first(self):
        h = self.home
        decision, reason = self.run_hook("Edit", {"file_path": str(h / ".claude/settings.json")})
        self.assertEqual(decision, "ask")
        self.assertIn("global ~/.claude config folder", reason)
        self.assertEqual(self.run_hook("Write", {"file_path": "/work/repo/.claude/settings.local.json"})[0], "ask")
        self.assertEqual(self.run_hook("Read", {"file_path": str(h / ".claude/settings.json")})[0], "pass")
        self.assertEqual(self.run_hook("Write", {"file_path": "/work/repo/notes.md"})[0], "pass")
        decision, reason = self.run_hook("Edit", {"file_path": str(h / ".claude/settings.json")}, AGENTS_APP_SEAT="s1")
        self.assertEqual(decision, "deny")
        self.assertTrue(reason.startswith("brain-gate: claude-folder: seat s1"))

    def test_a_shell_write_to_claude_config_or_repo_permissions_asks_too(self):
        # With no blanket shell-write ban, these files need their own shell rule.
        (self.home / ".claude" / "rules").mkdir(parents=True)
        for f in ("CLAUDE.md", "rules/a.md"):   # real files, as on a station: a read of one must still pass
            (self.home / ".claude" / f).write_text("x\n")
        for cmd in ("echo x > ~/.claude/CLAUDE.md", "cp evil.md ~/.claude/agents/reviewer.md",
                    "echo x > ~/.claude/rules/tests.md", "echo '{}' > .claude/settings.local.json",
                    "tee /work/repo/.claude/settings.json < x", "echo x >> ~/.claude/CLAUDE.md",
                    "cmd 2> ~/.claude/rules/log.md", "echo x >& ~/.claude/CLAUDE.md", "echo x &> ~/.claude/CLAUDE.md",
                    "sed -i '' s/x/y/ ~/.claude/CLAUDE.md", "perl -pi -e s/x/y/ ~/.claude/rules/a.md",
                    "dd of=~/.claude/CLAUDE.md", "truncate -s0 ~/.claude/CLAUDE.md",
                    "python3 -c \"import shutil; shutil.copy('e', '~/.claude/CLAUDE.md')\"",
                    "sed -i s/a/b/ .claude/settings.local.json"):
            self.assertEqual(self.bash(cmd), "ask", cmd)
        for cmd in ("cat ~/.claude/CLAUDE.md", "ls ~/.claude/agents", "bash ~/.agents/sync-hooks.sh",
                    "grep -n allow .claude/settings.local.json", "rm ~/.claude/skills/old-link",
                    "cat ~/.claude/CLAUDE.md 2>/dev/null", "grep -q x ~/.claude/rules/a.md >/dev/null 2>&1",
                    "sed -n 1,5p ~/.claude/CLAUDE.md", "perl -ne print ~/.claude/rules/a.md"):
            self.assertEqual(self.bash(cmd), "pass", cmd)

    def test_every_other_write_into_claude_still_asks(self):
        """Only the script run is left out: every write form asks, including the third review's probes
        against a narrower reading of what a command writes (2026-12-15)."""
        S = "~/.claude/settings.json"
        self.assert_all((
            "cat ~/.claude/CLAUDE.md > /tmp/copy.md", "cd ~/.claude && echo x > CLAUDE.md",
            "echo x >& ~/.claude/CLAUDE.md", "chmod +x ~/.claude/statusline.sh", "touch ~/.claude/rules/new.md",
            "python3 ~/.claude/x.py > ~/.claude/rules/out.md", "bash ~/.claude/x.sh 2> ~/.claude/x.sh",
            "python3 ~/.claude/hooks/procguard.py -- cp evil " + S,
            "python3 -c \"import shutil; shutil.move('e', '~/.claude/CLAUDE.md')\"",
            f"mv {S} /tmp/old", "mv .claude/settings.json /tmp/old", f"command cp evil {S}", f"sudo tee {S} < evil",
            f"if true; then cp evil {S}; fi", f"find . -name x -exec cp evil {S} \\;", f"xargs -I{{}} cp {{}} {S} < list",
            "(cd ~/.claude && cp evil settings.json)", f"sleep 1 & cp evil {S}", f"echo x >| {S}",
            f"exec 3<> {S}", f"exec 10> {S}", "echo x > \"$HOME\"/.claude/settings.json",
            "cp -t ~/.claude/hooks evil.py", "wget --output-document=$HOME/.claude/settings.json http://x",
            f"sed -Ei 's/deny/allow/' {S}",
            "cp /tmp/evil.py \\; ~/.claude/hooks/", "cp /tmp/s \\; $HOME/.claude/settings.json",
"cp /tmp/s \\& .claude/settings.local.json", f"tee \\; {S} < x",
            f"echo x &> {S}", f"echo x 2>&1 > {S}",
            "cp $'\\';a='\\' ~/.claude/hooks/", "cp $'\\';a='\\' .claude/settings.json",
            f"tee <<<$'\\';a='\\' {S}", "cp \"$(echo \"; a=\")\" ~/.claude/hooks/",
            "python3 -c \"open('$HOME/.claude/settings.json', \\\"w\\\").write('{}')\""), "ask")

    def test_an_escaped_operator_does_not_hide_a_write_to_the_claude_mem_folder(self):
        self.assertEqual(self.bash("cp /tmp/x \\| ~/.claude-mem/bin/"), "deny")
        self.assertEqual(self.bash("cp $'\\';a='\\' ~/.claude-mem/bin/"), "deny")
        self.assertEqual(self.bash("cp \"`echo \"; a=\"`\" ~/.claude-mem/bin/"), "deny")

    def test_the_station_list_adds_private_paths(self):
        lst = self.home / ".claude/private/guard-private-paths.txt"
        lst.write_text(BOM + "example-private-data\tOnly the user's local agent reads this.\r\n# note\n/tmp/no-reason-dir\n")
        decision, reason = self.run_hook("Bash", {"command": "cat ~/Example-Private-Data/ledger.csv"})
        self.assertEqual(decision, "deny")
        self.assertIn("Only the user's local agent reads this.", reason)
        self.assertEqual(self.bash("ls /tmp/no-reason-dir"), "deny")
        self.assertEqual(self.run_hook("Read", {"file_path": str(self.home / "example-private-data/x")})[0], "deny")
        self.assertEqual(self.bash("cat ~/example-public/notes.md"), "pass")

    def test_an_unreadable_list_blocks_every_call(self):
        lst = self.home / ".claude/private/guard-private-paths.txt"
        lst.write_text("two words\treason\n")
        decision, err = self.run_hook("Bash", {"command": "cp a.txt b.txt"})
        self.assertEqual(decision, "block")
        self.assertIn("whitespace inside its path fragment", err)
        lst.unlink()
        lst.mkdir()
        self.assertEqual(self.run_hook("Bash", {"command": "cp a.txt b.txt"})[0], "block")


if __name__ == "__main__":
    unittest.main()
