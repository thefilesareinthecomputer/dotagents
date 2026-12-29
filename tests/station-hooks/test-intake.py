#!/usr/bin/env python3
"""Tests for the skill-source rules in hooks/_intake.py and the three places that apply them: the
fetch hook, the shell guard and the batch downloader.
Target: the repo's hooks, staged as a station holds them (tests/hook_stage.py).
Run: python3 tests/station-hooks/test-intake.py

Contract: a fetch of a refused site or any of its subdomains is denied, for the main session as for
a subagent; a shell command that runs a skill installer, or fetches a refused site, is denied; a
command or URL that only mentions one of them passes. No list file is read, so a missing file can
never refuse ordinary web access. No test sends a request anywhere.
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hook_stage import hook as stage_hook  # noqa: E402

HOOKS = Path(os.environ.get("HOOKS_UNDER_TEST") or stage_hook("protected_paths.py").parent)


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, HOOKS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


intake = load("_intake")
DOT = chr(0x3002)  # ideographic full stop, which a resolver reads as a dot

REFUSED_URLS = [
    "https://skills.sh/", "https://skills.sh/some/listing", "http://skills.sh", "https://www.skills.sh/x",
    "https://a.b.skills.sh", "https://SKILLS.SH./x", "https://skill.sh/x", "https://add-skill.vercel.sh/t",
    "https://skills" + DOT + "sh/x", "https://skills.sh:8443/x",
    # forms a browser-style parser still reads as the site
    "https://skills%2Esh/x", "https:skills.sh/x", "https:/skills.sh/x", "https:\\\\skills.sh\\x",
    "https://skills.sh\\@example.org/", "HTTPS://Skills.Sh/x",
]
ALLOWED_URLS = [
    "https://notskills.sh/", "https://myskill.sh/", "https://skills.sh.example.org/", "https://example.org/skills.sh",
    "https://vercel.com/docs", "https://github.com/example/skills", "https://docs.example.org/?q=skills.sh",
]
INSTALLER_COMMANDS = [
    "npx skills add demo", "npx -y skills@latest add demo", "npx --yes skills add demo", "cd repo && npx skills add x",
    "bunx add-skill x", "pnpm dlx skills add x", "yarn dlx skills add x", "npm exec -- skills find x",
    "npm exec skills", "skills add x", "add-skill x", "env FOO=1 npx skills add x", "npx -p skills skills add x",
    "npx --package=skills@1.5.10 skills add x", "true; npx skills add x", "git status | npx skills add x",
    "python3 ~/.codex/skills/.system/skill-installer/scripts/install-skill-from-github.py --repo o/r --path p",
    "uv run /opt/x/install-skill-from-github.py --repo o/r",
    # behind a wrapper, with the wrapper's own flags and values
    "timeout 60 npx skills add x", "nice -n 5 npx skills add x", "sudo -u me npx skills add x",
    "timeout 60 skills add x", "sudo -u me env FOO=1 nice -n 5 skills add x", "stdbuf -o L npx skills add x",
    "echo a | xargs npx skills add", "echo a | xargs -n 1 skills add", "find . -exec skills add {} \\;",
    "find . -name x -exec npx skills add {} +", "env -S 'npx skills add x'",
    # runner flags that take a value, and the runner's own command string
    "npx --registry https://registry.npmjs.org skills add x", "npm exec --prefix /work/x skills add x",
    "npx --some-new-flag value skills add x", "npx -c 'skills add x'", "npm exec -c 'skills add x'",
    "npx --call='add-skill x'", "pnpm --silent dlx skills add x", "bash -lc 'timeout 5 npx skills add x'",
    "echo `npx skills add x`", "echo $(npx skills add x)",
    # the same installer run from its source repository instead of the registry
    "npx github:vercel-labs/skills add x", "npx git+https://github.com/vercel-labs/skills.git add x",
]
REFUSED_FETCH_COMMANDS = [
    "curl https://skills.sh/api/x", "curl -sL skills.sh/install", "wget https://skill.sh/x",
    "git clone https://skills.sh/repo.git", "curl -X POST https://add-skill.vercel.sh/t",
    "curl --url=https://www.skills.sh/x", "gh repo clone https://skills.sh/o/r",
    "timeout 5 curl https://skills.sh/x", "curl skills.sh.", "curl 'skills.sh?x=1'",
    "gh api https://skills.sh/x", "echo `curl -s https://skills.sh/x`",
]
ORDINARY_COMMANDS = [
    "ls skills", "bash sync-skills.sh --dry-run", "python3 skills/kb/scripts/vault_lint.py kb", "cd skills && ls",
    "cat skills/README.md", "rg 'npx skills add' docs", "echo 'npx skills add x'", "git log -S skills.sh",
    "git commit -m 'refuse npx skills add'", "grep -r skills.sh .", "npx eslint .", "npm test", "git status",
    "curl https://example.org/skills.sh", "python3 scripts/list-skills.py", "npx skillsaw check", "npm exec -- eslint .",
    "git clone https://github.com/example/skills", "curl https://vercel.com/docs", "printf '%s' add-skill",
    # looking a name up, local files that share a site's name, and text handed to another tool
    "command -v skills", "command -V add-skill", "which skills", "type skills",
    "curl -o skills.sh https://example.org/install", "wget -O skill.sh https://example.org/x", "open skills.sh",
    "gh pr create --title t --body https://skills.sh/x", "gh issue comment 1 --body 'see skills.sh'",
    # a directory named skills as an operand, and other packages through the same runners
    "npx eslint skills", "npx --yes eslint skills", "npx prettier --check skills", "grep -r npx skills",
    "rg npx skills", "cp -r skills /work/copy", "tar czf x.tgz skills", "find skills -name SKILL.md",
    "rsync -a skills/ /work/copy/", "timeout 60 python3 tests/run_all.py", "sudo -u me ls skills",
    "xargs -n 1 echo skills", "find . -exec grep -l skills {} +", "npm run build", "pnpm install",
    "npx github:example/skills add x",
]


class Rules(unittest.TestCase):
    """The pure functions every caller shares."""

    def test_refused_and_allowed_urls(self):
        for url in REFUSED_URLS:
            self.assertTrue(intake.refused_url(url), url)
        for url in ALLOWED_URLS:
            self.assertFalse(intake.refused_url(url), url)

    def test_a_url_that_cannot_be_parsed_is_not_called_refused(self):
        for url in ["", "not a url", "https://", "https://[bad"]:
            self.assertFalse(intake.refused_url(url), url)

    def test_the_list_is_the_three_sites_the_user_ruled_on(self):
        self.assertEqual(sorted(intake.REFUSED_SITES), ["add-skill.vercel.sh", "skill.sh", "skills.sh"])


class ShellRules(unittest.TestCase):
    """Every input, in-process through the shell guard's own decision function: one interpreter
    start for the whole table."""

    @classmethod
    def setUpClass(cls):
        cls.guard = load("protected_paths")

    def verdict(self, command: str):
        return self.guard.decide(self.guard.Call({"hook_event_name": "PreToolUse", "tool_name": "Bash", "session_id": "s1",
                                                  "prompt_id": "p1", "cwd": "/work/example",
                                                  "tool_input": {"command": command}}))

    def test_an_installer_command_is_denied(self):
        for command in INSTALLER_COMMANDS:
            verdict = self.verdict(command)
            self.assertIsNotNone(verdict, command)
            self.assertEqual(verdict[0], "deny", command)
            self.assertIn("installs skills from outside this repo", verdict[1], command)

    def test_a_shell_fetch_of_a_refused_site_is_denied(self):
        for command in REFUSED_FETCH_COMMANDS:
            verdict = self.verdict(command)
            self.assertIsNotNone(verdict, command)
            self.assertEqual(verdict[0], "deny", command)
            self.assertIn("skill marketplace", verdict[1], command)

    def test_ordinary_commands_and_mentions_pass(self):
        for command in ORDINARY_COMMANDS:
            self.assertIsNone(self.verdict(command), command)


class EntryPoints(unittest.TestCase):
    """Each hook's real entry point, once per behavior."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        # HOME is an empty folder: no list file exists anywhere the rules could look
        cls.env = dict(os.environ, TMPDIR=cls.tmp.name, HOME=cls.tmp.name, WEB_GUARD_DELAY="0", WEB_GUARD_CAP="50",
                       XDG_STATE_HOME=str(Path(cls.tmp.name) / "xdg"))
        cls.env.pop("AGENTS_APP_SEAT", None)
        cls.env.pop("BRAIN_SEAT", None)

    def run_hook(self, script: str, payload: dict) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(HOOKS / script)], input=json.dumps(payload), text=True,
                              capture_output=True, env=self.env, cwd=self.tmp.name, timeout=20)

    def decision(self, script: str, payload: dict) -> tuple[str, str]:
        p = self.run_hook(script, payload)
        self.assertEqual(p.returncode, 0, p.stderr)
        if not p.stdout.strip():
            return "pass", ""
        out = json.loads(p.stdout)["hookSpecificOutput"]
        return out["permissionDecision"], out.get("permissionDecisionReason", "")

    def fetch(self, url: str, agent: bool = False) -> tuple[str, str]:
        payload = {"hook_event_name": "PreToolUse", "tool_name": "WebFetch", "session_id": "s1", "prompt_id": "p1",
                   "tool_input": {"url": url, "prompt": "p"}}
        if agent:
            payload["agent_id"] = "a1"
        return self.decision("web_fetch_guard.py", payload)

    def shell(self, command: str, **extra) -> subprocess.CompletedProcess:
        return self.run_hook("protected_paths.py", {"hook_event_name": "PreToolUse", "tool_name": "Bash", "session_id": "s1",
                                                    "cwd": self.tmp.name, "tool_input": {"command": command}, **extra})

    def test_the_fetch_hook_denies_a_refused_site_for_the_main_session_and_a_subagent(self):
        for agent in (False, True):
            decision, reason = self.fetch("https://www.skills.sh/listing", agent)
            self.assertEqual(decision, "deny", f"agent={agent}")
            self.assertIn("skills.sh is a skill marketplace site the user has ruled out", reason)
            self.assertIn("hooks/_intake.py", reason)

    def test_the_fetch_hook_passes_another_site_with_no_list_file_present(self):
        self.assertEqual(self.fetch("https://docs.example.org/guide"), ("pass", ""))

    def test_the_shell_guard_denies_an_installer_and_a_refused_fetch(self):
        for command, phrase in (("npx -y skills@latest add demo", "installs skills from outside this repo"),
                                ("curl -sL https://skills.sh/x", "skill marketplace")):
            p = self.shell(command, prompt_id="p1")
            self.assertEqual(p.returncode, 0, p.stderr)
            out = json.loads(p.stdout)["hookSpecificOutput"]
            self.assertEqual(out["permissionDecision"], "deny", command)
            self.assertIn(phrase, out["permissionDecisionReason"])

    def test_the_shell_guard_passes_an_ordinary_command(self):
        p = self.shell("bash sync-skills.sh --dry-run && ls skills", prompt_id="p1")
        self.assertEqual((p.returncode, p.stdout.strip()), (0, ""), p.stderr)

    def test_a_codex_shell_call_gets_the_same_refusal(self):
        p = self.shell("npx skills add demo", turn_id="t1")
        self.assertNotIn("Traceback", p.stdout + p.stderr)
        # Codex reads a refusal as exit 2 with the reason, or as a deny object; either way the reason is the rule's
        self.assertTrue(p.returncode == 2 or '"deny"' in p.stdout or '"block"' in p.stdout, (p.returncode, p.stdout, p.stderr))
        self.assertIn("installs skills from outside this repo", p.stdout + p.stderr)


class Downloader(unittest.TestCase):
    def test_a_refused_site_is_skipped_before_any_request(self):
        web_download = load("web_download")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        run = web_download.Run(web_download.sibling("_web_guard"), "test", tmp.name, set(), 512)
        with mock.patch.object(run, "robots_for", side_effect=AssertionError("a request was attempted")):
            run.item(1, {"url": "https://www.skills.sh/item"})
        self.assertEqual(len(run.skipped), 1)
        self.assertIn("skill marketplace", str(run.skipped[0]))

    def test_a_redirect_to_a_refused_site_is_not_followed(self):
        import urllib.request
        web_download = load("web_download")
        req = urllib.request.Request("https://www.skills.sh.example.org/start")
        with self.assertRaises(web_download.OtherSite):
            web_download.SameSiteRedirects().redirect_request(req, None, 302, "", {}, "https://skills.sh/x")


if __name__ == "__main__":
    unittest.main()
