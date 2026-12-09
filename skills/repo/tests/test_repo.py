"""repo skill tests. Every repo here is a temporary one; GitHub is replaced by canned replies."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SKILL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL / "scripts"))
import repo as rp  # noqa: E402

STD = rp.load_standard()


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, timeout=30)


class RepoConfigCommands(unittest.TestCase):
    def test_a_repo_fsmonitor_command_does_not_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            root.mkdir()
            git(root, "init", "-q")
            sentinel = Path(tmp) / "fsmonitor-ran"
            git(root, "config", "core.fsmonitor", f"touch {sentinel}")
            (root / "a").write_text("x\n")
            git(root, "-c", "core.fsmonitor=false", "add", "a")
            code, out, _ = rp.run(["git", "-C", str(root), "ls-files", "-z"])
            self.assertEqual((code, out), (0, "a\0"))
            self.assertFalse(sentinel.exists())


class ResultDetail(unittest.TestCase):
    def test_control_characters_in_a_detail_are_replaced(self):
        r = rp.res("layout.readme_cli_section", False, "heading 'x\x1b[2J\ny'")
        self.assertEqual(r.detail, "heading 'x?[2J?y'")


class TempRepo(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "repo"
        self.root.mkdir()
        git(self.root, "init", "-q", "-b", "develop")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel: str, text: str = "x\n") -> None:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    def track(self) -> None:
        git(self.root, "add", "-A")

    def results(self, kind="working", public=None):
        repo = rp.open_repo(self.root, kind, offline=True)
        repo.public = public
        return {r.rule: r for r in rp.check_local(repo, STD)}


class TestTemplateAgreesWithStandard(unittest.TestCase):
    def test_template_holds_every_root_file_and_the_pointer(self):
        for f in STD["layout"]["root_files"]:
            self.assertTrue((rp.TEMPLATE / f).is_file(), f)
        self.assertEqual((rp.TEMPLATE / "CLAUDE.md").read_text().strip(), STD["layout"]["claude_md_pointer"])

    def test_template_gitignores_ignore_every_probe(self):
        for variant, probes in (("gitignore-private", STD["gitignore"]["always"]),
                                ("gitignore-public", STD["gitignore"]["always"] + STD["gitignore"]["when_public"])):
            with tempfile.TemporaryDirectory() as d:
                root = Path(d)
                git(root, "init", "-q")
                (root / ".gitignore").write_text((rp.TEMPLATE / variant).read_text())
                out = subprocess.run(["git", "-C", d, "check-ignore", "--no-index", "--stdin"], input="\n".join(probes),
                                     capture_output=True, text=True, timeout=30).stdout.split()
                self.assertEqual(sorted(out), sorted(probes), variant)


class TestLocalRules(TempRepo):
    def test_a_scaffolded_repo_passes_every_local_rule(self):
        rp.scaffold(self.root, public=False, dry=False)
        self.write("app/pyproject.toml")
        self.write("app/uv.lock")
        self.track()
        rp.plan_fix("dependabot.config", rp.open_repo(self.root, "working", True), STD)[1]()
        got = self.results()
        self.assertEqual({k: v.status for k, v in got.items() if v.status != rp.PASS}, {})

    def test_drift_is_reported_per_rule(self):
        self.write("CLAUDE.md", "rules\nmore rules\neven more\nand more\n")
        self.write("SPEC.md")
        self.write("app/uv.lock")
        self.track()
        got = self.results()
        self.assertEqual(got["layout.root_files"].status, rp.DRIFT)
        self.assertEqual(got["layout.claude_md_pointer"].status, rp.DRIFT)
        self.assertEqual(got["layout.folders"].status, rp.DRIFT)
        self.assertEqual(got["layout.retired_names"].status, rp.WARN)
        self.assertEqual(got["gitignore.baseline"].status, rp.DRIFT)
        self.assertEqual(got["dependabot.config"].status, rp.DRIFT)

    def readme_rule(self, readme: str = None, **files: str):
        for rel, text in files.items():
            self.write(rel.replace("__", "/"), text)
        if readme is not None:
            self.write("README.md", readme)
        self.track()
        return self.results()["layout.readme_cli_section"]

    def test_a_repo_with_no_command_line_needs_no_cli_section(self):
        rp.scaffold(self.root, public=False, dry=False)
        # a parser inside a test fixture is not this repo's command line
        got = self.readme_rule(**{"tests__fixtures__tool__scripts__run.py": "import argparse\nargparse.ArgumentParser()\n"})
        self.assertEqual((got.status, got.detail), (rp.PASS, "no command-line surface found"))

    def test_a_tracked_symlink_to_a_parser_is_not_a_command_line(self):
        rp.scaffold(self.root, public=False, dry=False)
        self.write("notes/parser.txt", "import argparse\nargparse.ArgumentParser()\n")
        (self.root / "scripts").mkdir(exist_ok=True)
        (self.root / "scripts" / "x.py").symlink_to("../notes/parser.txt")
        got = self.readme_rule()
        self.assertEqual((got.status, got.detail), (rp.PASS, "no command-line surface found"))

    def test_a_repo_with_a_command_line_and_no_cli_section_is_warned_with_the_evidence(self):
        rp.scaffold(self.root, public=False, dry=False)
        surfaces = {"pyproject.toml": ('[project]\nname = "x"\n\n[project.scripts]\nx = "x.cli:main"\n',
                                       "pyproject.toml declares console scripts"),
                    "package.json": ('{\n  "name": "x",\n  "bin": {"x": "cli.js"}\n}\n', "package.json declares a bin entry"),
                    "bin__x": ("#!/bin/sh\n", "bin/x is a program under bin/"),
                    "tools__scripts__x.py": ("import argparse\nap = argparse.ArgumentParser()\n",
                                             "tools/scripts/x.py parses command-line arguments")}
        for rel, (text, evidence) in surfaces.items():
            with self.subTest(surface=rel):
                got = self.readme_rule("# X\n\nWhat it is.\n\n## Quick start\n\n## Architecture\n", **{rel: text})
                self.assertEqual(got.status, rp.WARN)
                self.assertEqual(got.detail, f"README.md has no \"How to drive this repo's CLI\" section, and {evidence}")
                (self.root / rel.replace("__", "/")).unlink()

    def test_the_cli_section_belongs_directly_after_the_intro_install_and_quick_start(self):
        rp.scaffold(self.root, public=False, dry=False)
        script = {"scripts__x.py": "import argparse\nargparse.ArgumentParser()\n"}
        good = ("# X\n\nWhat it is.\n\n## Install\n\n## Quick start\n\n```\n## Architecture (inside a code block)\n```\n\n"
                "## How to drive this repo’s CLI\n\n### Commands\n\n## Architecture\n")
        got = self.readme_rule(good, **script)
        self.assertEqual(got.status, rp.PASS, got.detail)
        self.assertIn("scripts/x.py parses command-line arguments", got.detail)
        late = "# X\n\n## Quick start\n\n## Architecture\n\n## How to drive this repo's CLI\n"
        got = self.readme_rule(late)
        self.assertEqual(got.status, rp.WARN)
        self.assertIn('comes after "Architecture"', got.detail)
        got = self.readme_rule("# X\n\n```\n## How to drive this repo's CLI\n```\n")      # a heading in a code block is not one
        self.assertIn("has no", got.detail)

    def test_a_public_repo_must_ignore_tasks_too(self):
        rp.scaffold(self.root, public=False, dry=False)
        self.assertEqual(self.results(public=False)["gitignore.baseline"].status, rp.PASS)
        self.assertIn("tasks/plan.md", self.results(public=True)["gitignore.baseline"].detail)

    def test_a_publish_copy_holds_no_tasks_and_no_update_config(self):
        self.write("tasks/plan.md")
        got = self.results(kind="publish-copy")
        self.assertEqual(got["layout.folders"].status, rp.DRIFT)
        self.assertEqual(got["dependabot.config"].status, rp.SKIP)

    def test_manifests_leave_out_fixtures_and_prefer_uv(self):
        for rel in ("app/pyproject.toml", "app/uv.lock", "tools/requirements.txt", "web/package.json",
                    "skills/x/tests/fixture-repo/package.json", "a/fixture/pyproject.toml",
                    "examples/demo/requirements.txt", ".github/workflows/ci.yml"):
            self.write(rel)
        self.track()
        self.assertEqual(rp.manifests(self.root, STD),
                         {"github-actions": ["/"], "npm": ["/web"], "pip": ["/tools"], "uv": ["/app"]})

    def test_with_nothing_to_update_the_config_is_not_required_and_a_stale_entry_drifts(self):
        self.assertEqual(self.results()["dependabot.config"].status, rp.SKIP)
        self.write(".github/dependabot.yml", 'version: 2\nupdates:\n  - package-ecosystem: "uv"\n'
                   '    directory: "/app"\n    schedule:\n      interval: "weekly"\n'
                   '    cooldown:\n      default-days: 7\n')
        got = self.results()["dependabot.config"]
        self.assertEqual((got.status, got.detail), (rp.DRIFT, "entry with no manifest left: uv"))

    def test_with_no_tracked_manifest_the_fix_refuses_and_writes_nothing(self):
        self.write("pyproject.toml")  # on disk, not yet tracked
        ok, msg = rp.plan_fix("dependabot.config", rp.open_repo(self.root, "working", True), STD)[1]()
        self.assertFalse(ok)
        self.assertIn("git add", msg)
        self.assertFalse((self.root / ".github" / "dependabot.yml").exists())

    def test_generated_dependabot_config_passes_its_own_check(self):
        self.write("app/pyproject.toml")
        self.write(".github/workflows/ci.yml")
        self.track()
        text = rp.render_dependabot(self.root, STD)
        self.assertIn('interval: "weekly"', text)
        self.assertEqual(text.count("default-days: 7"), 2)
        self.write(".github/dependabot.yml", text)
        self.assertEqual(self.results()["dependabot.config"].status, rp.PASS)

    def test_a_config_missing_an_ecosystem_or_the_cooldown_drifts(self):
        self.write("web/package.json")
        self.track()
        self.write(".github/dependabot.yml", 'version: 2\nupdates:\n  - package-ecosystem: "pip"\n'
                                             '    directory: "/"\n    schedule:\n      interval: "daily"\n')
        detail = self.results()["dependabot.config"].detail
        self.assertIn("no entry for npm", detail)
        self.assertIn("not weekly", detail)
        self.assertIn("cooldown", detail)


class TestScaffoldAndApply(TempRepo):
    def test_scaffold_never_overwrites(self):
        self.write("README.md", "mine\n")
        lines = rp.scaffold(self.root, public=True, dry=False)
        self.assertEqual((self.root / "README.md").read_text(), "mine\n")
        self.assertIn("kept   README.md (exists)", lines)
        self.assertIn("tasks/", (self.root / ".gitignore").read_text())

    def test_scaffold_dry_run_writes_nothing(self):
        rp.scaffold(self.root, public=False, dry=True)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), [".git"])

    def test_apply_gitignore_only_appends_what_is_missing(self):
        self.write(".gitignore", ".env\nnode_modules/\n")
        repo = rp.open_repo(self.root, "working", True)
        rp.plan_fix("gitignore.baseline", repo, STD)[1]()
        text = (self.root / ".gitignore").read_text()
        self.assertTrue(text.startswith(".env\nnode_modules/\n"))
        self.assertEqual(text.count("\n.env\n"), 0)
        self.assertEqual(self.results()["gitignore.baseline"].status, rp.PASS)

    def test_baseline_without_a_terminal_fixes_one_named_rule_with_yes(self):
        args = ["baseline", str(self.root), "--offline"]
        self.assertEqual(rp.main(args), rp.EXIT_USAGE)                       # no rule named
        self.assertEqual(rp.main(args + ["--rule", "layout.folders"]), rp.EXIT_USAGE)   # no yes
        self.assertEqual(rp.main(args + ["--yes"]), rp.EXIT_USAGE)           # yes needs one rule
        self.assertFalse((self.root / "tasks").exists())
        self.assertEqual(rp.main(args + ["--rule", "layout.folders", "--yes"]), 0)
        self.assertTrue((self.root / "tasks/plan.md").is_file())

    def test_baseline_on_a_folder_that_is_not_a_repo_lays_it_out(self):
        new = Path(self.tmp.name) / "new"
        self.assertEqual(rp.main(["baseline", str(new), "--public"]), 0)
        self.assertTrue((new / "AGENTS.md").is_file())
        self.assertIn("tasks/", (new / ".gitignore").read_text())
        self.assertEqual(rp.main(["baseline", str(new), "--rule", "layout.folders", "--yes"]), rp.EXIT_USAGE)

    def test_writes_never_follow_a_link(self):
        outside = Path(self.tmp.name) / "outside"
        outside.mkdir()
        os.symlink(outside / "planted.md", self.root / "AGENTS.md")          # dangling link
        os.symlink(outside / "rc", self.root / ".gitignore")
        (outside / "rc").write_text("keep\n")
        os.symlink(outside, self.root / "tasks")
        with self.assertRaises(rp.UsageError):
            rp.write_new(self.root, "AGENTS.md", "x")
        with self.assertRaises(rp.UsageError):
            rp.write_new(self.root, "tasks/plan.md", "x")
        repo = rp.open_repo(self.root, "working", offline=True)
        with self.assertRaises(rp.UsageError):
            rp.plan_fix("gitignore.baseline", repo, STD)[1]()
        self.assertFalse((outside / "planted.md").exists())
        self.assertFalse((outside / "plan.md").exists())
        self.assertEqual((outside / "rc").read_text(), "keep\n")

    def test_an_unreadable_rule_is_never_changed(self):
        code = rp.main(["baseline", str(self.root), "--offline", "--rule", "github.default_branch", "--yes"])
        self.assertEqual(code, rp.EXIT_UNCHECKED)

    def test_a_rule_that_does_not_apply_says_so(self):
        code = rp.main(["baseline", str(self.root), "--offline", "--kind", "publish-copy",
                        "--rule", "github.protect_develop", "--yes"])
        self.assertEqual(code, 0)

    def test_a_blocked_file_with_a_space_in_its_name_is_counted(self):
        rp.scaffold(self.root, public=False, dry=False)
        self.write("kb/My Note.md", "token sk_live_" + "Ab3dEf6hIj9kLm2nOp5q\n")
        self.track()
        got = {x.rule: x for x in rp.check_content(rp.open_repo(self.root, "working", offline=True), STD)}
        self.assertEqual(got["content.sanitize"].status, rp.WARN)
        self.assertIn("secret block", got["content.sanitize"].detail)

    def test_audit_reports_contents_and_marks_github_unchecked_offline(self):
        rp.scaffold(self.root, public=False, dry=False)
        self.write("src/settings.py", "KEY = 'sk_live_" + "Ab3dEf6hIj9kLm2nOp5q'\n")
        self.track()
        repo = rp.open_repo(self.root, "working", offline=True)
        got = {x.rule: x for x in rp.check_content(repo, STD)}
        self.assertEqual(got["content.dependabot_open"].status, rp.UNCHECKED)
        self.assertEqual(got["content.sanitize"].status, rp.WARN)
        self.assertIn("secret", got["content.sanitize"].detail)

    def test_only_exit_1_of_the_offline_dependency_check_is_a_finding(self):
        rp.scaffold(self.root, public=False, dry=False)
        self.track()
        repo = rp.open_repo(self.root, "working", offline=True)
        real_run, real_which = rp.run, rp.shutil.which

        def osv(code: int, err: str = "", text: str = ""):
            def run(argv, *a, **k):
                return (code, text, err) if argv[:3] == ["local-security", "scan", "deps"] else real_run(argv, *a, **k)
            which = lambda name, *a, **k: "/usr/bin/true" if name == "local-security" else real_which(name, *a, **k)
            with mock.patch.object(rp, "run", run), mock.patch.object(rp.shutil, "which", which):
                return {x.rule: x for x in rp.check_content(repo, STD)}["content.osv_offline"]

        summary = "scan deps: no known vulnerability in 5 packages across 1 file; databases fetched 0 hours ago"
        clean, found = osv(0, text=summary + "\n"), osv(1)
        self.assertEqual((clean.status, clean.detail), (rp.PASS, summary))    # what was judged, in its own words
        self.assertIn("gave no summary of what it judged", osv(0).detail)
        self.assertNotIn(found.status, (rp.PASS, rp.UNCHECKED))
        self.assertIn("findings", found.detail)
        for code, err, want in ((2, "deps: no lockfile with a package was found\n", "exit 2): deps: no lockfile"),
                                (4, "deps: the OSV databases are stale\n", "exit 4): deps: the OSV databases are stale"),
                                (5, "deps: osv-scanner timed out\n", "exit 5): deps: osv-scanner timed out"),
                                (6, "", "exit 6): no reason given")):
            with self.subTest(code=code):
                got = osv(code, err)
                self.assertEqual(got.status, rp.UNCHECKED)       # not judged is never reported as a finding
                self.assertIn(want, got.detail)
        self.assertIn("[deps] roots", osv(2, "deps: outside the roots\n").detail)
        self.assertNotIn("[deps] roots", osv(4, "stale\n").detail)


class TestGitHubRules(TempRepo):
    """GitHub replies are canned in the repo's cache, so no network call is made."""

    def repo(self, kind, meta, extra):
        r = rp.Repo(self.root, kind, "o/r", public=not meta.get("private"), gh_ok=True)
        r.cache[f"repos/o/r"] = (200, meta)
        r.cache.update(extra)
        return r

    def test_a_compliant_working_repo_passes(self):
        meta = {"private": True, "default_branch": "develop", "allow_merge_commit": True,
                "delete_branch_on_merge": False}
        classic = {"required_pull_request_reviews": {}, "enforce_admins": {"enabled": True},
                   "allow_force_pushes": {"enabled": False}, "allow_deletions": {"enabled": False}}
        dev = dict(classic, required_pull_request_reviews=None)
        r = self.repo("working", meta, {
            "repos/o/r/branches/main/protection": (200, classic), "repos/o/r/rules/branches/main": (200, []),
            "repos/o/r/branches/develop/protection": (200, dev), "repos/o/r/rules/branches/develop": (200, []),
            "repos/o/r/vulnerability-alerts": (204, None),
            "repos/o/r/automated-security-fixes": (200, {"enabled": True})})
        got = {x.rule: x.status for x in rp.check_github(r, STD)}
        self.assertEqual({k for k, v in got.items() if v not in (rp.PASS, rp.SKIP)}, set())

    def test_an_unprotected_repo_on_main_drifts(self):
        meta = {"private": True, "default_branch": "main", "allow_merge_commit": False, "delete_branch_on_merge": True}
        r = self.repo("working", meta, {
            "repos/o/r/branches/main/protection": (404, None), "repos/o/r/rules/branches/main": (200, []),
            "repos/o/r/branches/develop/protection": (404, None), "repos/o/r/rules/branches/develop": (200, []),
            "repos/o/r/vulnerability-alerts": (404, None),
            "repos/o/r/automated-security-fixes": (200, {"enabled": False})})
        got = {x.rule: x.status for x in rp.check_github(r, STD)}
        for rule in ("github.default_branch", "github.protect_main", "github.protect_develop",
                     "github.merge_settings", "github.dependabot_alerts", "github.security_updates"):
            self.assertEqual(got[rule], rp.DRIFT, rule)

    def test_a_public_copy_needs_the_codeql_gate(self):
        meta = {"private": False, "default_branch": "main", "allow_rebase_merge": True,
                "security_and_analysis": {"secret_scanning": {"status": "enabled"},
                                          "secret_scanning_push_protection": {"status": "enabled"}}}
        rules = [{"type": "pull_request"}, {"type": "non_fast_forward"}, {"type": "deletion"}]
        r = self.repo("publish-copy", meta, {
            "repos/o/r/branches/main/protection": (404, None), "repos/o/r/rules/branches/main": (200, rules),
            "repos/o/r/vulnerability-alerts": (204, None),
            "repos/o/r/automated-security-fixes": (200, {"enabled": False}),
            "repos/o/r/code-scanning/default-setup": (200, {"state": "configured"})})
        got = {x.rule: x for x in rp.check_github(r, STD)}
        self.assertEqual(got["github.protect_main"].status, rp.PASS)
        self.assertEqual(got["github.codeql"].status, rp.DRIFT)
        self.assertIn("does NOT gate", got["github.codeql"].detail)

    def test_unreadable_security_settings_are_unchecked_not_passed(self):
        meta = {"private": False, "default_branch": "main", "allow_rebase_merge": True}
        r = self.repo("publish-copy", meta, {
            "repos/o/r/branches/main/protection": (404, None), "repos/o/r/rules/branches/main": (200, []),
            "repos/o/r/vulnerability-alerts": (403, None),
            "repos/o/r/automated-security-fixes": (403, {"message": "Forbidden"}),
            "repos/o/r/code-scanning/default-setup": (403, None)})
        got = {x.rule: x.status for x in rp.check_github(r, STD)}
        self.assertEqual(got["github.security_updates"], rp.UNCHECKED)
        self.assertEqual(got["github.dependabot_alerts"], rp.UNCHECKED)

    def test_an_unprotected_main_plans_its_protection_without_required_checks(self):
        r = self.repo("working", {"private": False}, {"repos/o/r/branches/main/protection": (404, None)})
        say, _ = rp.plan_fix("github.protect_main", r, STD)
        self.assertEqual(say, "protect main: PR required, no force-push, no deletion, admins included")

    def test_a_missing_develop_is_made_once_then_made_default_and_protected_in_one_run(self):
        # A stand-in GitHub: develop exists once its ref is made, and a second make is refused, as GitHub does.
        r = self.repo("working", {"private": False}, {
            "repos/o/r/branches/develop": (404, None),
            "repos/o/r/branches/main": (200, {"commit": {"sha": "abc123"}}),
            "repos/o/r/branches/develop/protection": (404, None)})
        made, writes = set(), []

        def write(method, endpoint, body):
            writes.append((method, endpoint, body))
            if endpoint.endswith("git/refs"):
                if body["ref"] in made:
                    return False, "Reference already exists"
                made.add(body["ref"])
            return True, "ok"

        def read(argv, inp=None):  # Repo.gh asking GitHub again once a fix dropped its cached answer
            assert argv == ["gh", "api", "-i", "repos/o/r/branches/develop"], argv
            return 0, ("HTTP/2.0 200 OK\n\n{}" if "refs/heads/develop" in made else "HTTP/2.0 404\n\n{}"), ""

        with mock.patch.object(rp, "gh_write", write), mock.patch.object(rp, "run", read):
            say, go = rp.plan_fix("github.default_branch", r, STD)
            self.assertEqual(say, "create develop from main, then set the default branch to develop")
            self.assertEqual(go(), (True, "created develop; then ok"))
            say, go = rp.plan_fix("github.protect_develop", r, STD)
            self.assertTrue(say.startswith("protect develop: "), say)  # read again: nothing left to make
            self.assertEqual(go(), (True, "ok"))
        self.assertEqual([w[0] for w in writes], ["POST", "PATCH", "PUT"])
        self.assertEqual(writes[0][2], {"ref": "refs/heads/develop", "sha": "abc123"})

    def test_a_failed_branch_make_stops_the_write_after_it(self):
        r = self.repo("working", {"private": False}, {
            "repos/o/r/branches/develop": (404, None), "repos/o/r/branches/main": (200, {"commit": {"sha": "abc"}})})
        writes = []
        with mock.patch.object(rp, "gh_write", lambda *a: writes.append(a[0]) or (False, "boom")):
            self.assertEqual(rp.plan_fix("github.default_branch", r, STD)[1](), (False, "creating develop: boom"))
        self.assertEqual(writes, ["POST"])

    def test_protection_keeps_required_checks_and_refuses_what_it_cannot_carry(self):
        r = self.repo("working", {"private": True}, {"repos/o/r/branches/main/protection": (200, {
            "required_status_checks": {"strict": True, "contexts": ["CodeQL"]},
            "required_linear_history": {"enabled": True}, "enforce_admins": {"enabled": False}})})
        body = rp.protection_body(r, "main", True, STD["branches"]["working"])
        self.assertEqual(body["required_status_checks"], {"strict": True, "contexts": ["CodeQL"]})
        self.assertTrue(body["required_linear_history"])
        self.assertIsNotNone(body["required_pull_request_reviews"])
        r.cache["repos/o/r/branches/develop/protection"] = (200, {"restrictions": {"users": [{"login": "x"}]}})
        with self.assertRaises(rp.UsageError):
            rp.protection_body(r, "develop", False, STD["branches"]["working"])
        r.cache["repos/o/r/branches/develop/protection"] = (500, None)
        with self.assertRaises(rp.UsageError):
            rp.protection_body(r, "develop", False, STD["branches"]["working"])

    def test_a_ruleset_with_a_bypass_does_not_count_as_admins_included(self):
        meta = {"private": True, "default_branch": "develop", "allow_merge_commit": True, "delete_branch_on_merge": False}
        rules = [{"type": "pull_request", "ruleset_id": 7}, {"type": "non_fast_forward", "ruleset_id": 7},
                 {"type": "deletion", "ruleset_id": 7}]
        r = self.repo("working", meta, {
            "repos/o/r/branches/main/protection": (404, None), "repos/o/r/rules/branches/main": (200, rules),
            "repos/o/r/rulesets/7": (200, {"enforcement": "active", "bypass_actors": [{"actor_type": "RepositoryRole"}]})})
        got = {x.rule: x for x in rp.check_github(r, STD)}
        self.assertEqual(got["github.protect_main"].status, rp.DRIFT)
        self.assertIn("admins", got["github.protect_main"].detail)

    def test_without_github_every_rule_is_unchecked(self):
        r = rp.Repo(self.root, "working", None, gh_note="--offline")
        self.assertTrue(all(x.status == rp.UNCHECKED for x in rp.check_github(r, STD)))


if __name__ == "__main__":
    unittest.main()
