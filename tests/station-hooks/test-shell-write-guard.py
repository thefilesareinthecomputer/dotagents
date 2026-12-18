#!/usr/bin/env python3
"""shell_write_guard.py end to end: real Bash payloads through the staged hook, HOME pointed at
a throwaway folder. It refuses shell writes into the harness config, the installed hooks and a
repo's git internals, and nothing else: ordinary shell writes pass, as the user ruled.
Target: the repo's hooks/shell_write_guard.py, staged as a station holds it (tests/hook_stage.py).
Run: python3 tests/station-hooks/test-shell-write-guard.py"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hook_stage import hook  # noqa: E402

HOOK = hook("shell_write_guard.py")


class Guard(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.env = {**os.environ, "HOME": tmp.name, "XDG_STATE_HOME": str(Path(tmp.name) / "state")}

    def run_hook(self, command: str, cwd: str = "/work/repo", payload: str | None = None) -> tuple[int, str]:
        body = payload if payload is not None else json.dumps(
            {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": cwd, "hook_event_name": "PreToolUse"})
        r = subprocess.run([sys.executable, str(HOOK)], input=body, capture_output=True, text=True, env=self.env, timeout=30)
        return r.returncode, r.stdout + r.stderr

    def verdict(self, command: str, **kw) -> str:
        code, out = self.run_hook(command, **kw)
        self.assertEqual(code, 0, out)
        return "deny" if '"deny"' in out else "pass"

    def test_writes_into_config_hooks_and_git_internals_are_refused(self):
        for cmd in ("echo '{}' > ~/.claude/settings.json", "jq . x.json | tee ~/.claude/settings.local.json",
                    "cp /tmp/h.py ~/.claude/hooks/new_hook.py", "sed -i '' 's/a/b/' $HOME/.claude/hooks/guard-rm.sh",
                    "printf x >> .git/config", "ln -s ../../x .git/hooks/pre-commit", "mv /tmp/c ../other/.git/config",
                    "dd if=/tmp/x of=.git/hooks/post-commit",
                    "python3 -c \"open('/work/repo/.git/config','w').write('x')\"",
                    "echo /tmp/x > ~/.config/git/hooks/sanitize-gate", "cp /tmp/d ~/.config/git/hooks/dispatch"):
            self.assertEqual(self.verdict(cmd), "deny", cmd)
        code, out = self.run_hook("cp /tmp/h.py ~/.claude/hooks/x.py")
        self.assertIn("bash sync-hooks.sh", out)

    def test_ordinary_shell_writes_and_reads_pass(self):
        for cmd in ("echo x > notes.md", "sed -i '' 's/a/b/' README.md", "cp a.txt b.txt", "cat ~/.claude/settings.json > /tmp/s.json",
                    "git config --local user.name t", "bash sync-hooks.sh", "ls ~/.claude/hooks", "cat .git/config",
                    "git commit -m 'edit .git/config docs'", "echo x | tee /tmp/out.txt",
                    "cat ~/.config/git/hooks/sanitize-gate", "sh skills/sanitize/git-hooks/install-git-hooks.sh --check"):
            self.assertEqual(self.verdict(cmd), "pass", cmd)

    def test_inline_code_that_writes_names_its_own_targets_only(self):
        # Seen 2026-12-16: a Python heredoc that edited a notes file, then an `ls` of an installed hook,
        # was refused as a write into the hooks. The code's write is tied to the paths the code names.
        notes = "python3 - <<'EOF'\nfrom pathlib import Path\nPath('notes.md').write_text('if a > b: x')\nEOF\n"
        self.assertEqual(self.verdict(notes + "ls ~/.claude/hooks/x.py 2>&1 | tail -1"), "pass")
        for cmd in ("python3 - <<'EOF'\nopen('/work/repo/.git/config', 'w').write('x')\nEOF",
                    "python3 - <<'EOF'\nfrom pathlib import Path\nPath('~/.claude/settings.json').expanduser().write_text('{}')\nEOF",
                    "cat <<'EOF' > ~/.claude/settings.json\n{}\nEOF",
                    "bash <<'EOF'\necho x > ~/.claude/settings.json\nEOF",
                    notes + "cp /tmp/h.py ~/.claude/hooks/x.py"):
            self.assertEqual(self.verdict(cmd), "deny", cmd)

    def test_other_tools_pass_and_a_bad_payload_blocks(self):
        self.assertEqual(self.verdict("", payload=json.dumps({"tool_name": "Read", "tool_input": {"file_path": "x"}})), "pass")
        code, out = self.run_hook("", payload="not json")
        self.assertEqual(code, 2)
        self.assertIn("shell_write_guard.py", out)


if __name__ == "__main__":
    unittest.main()
