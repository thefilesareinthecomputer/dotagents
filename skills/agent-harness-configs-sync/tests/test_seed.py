#!/usr/bin/env python3
"""Tests for scripts/seed.py: table validation, each merger, the verbs end to
end in a temp home, idempotence, the not-installed skip and the agreement of
every .<harness>/seed.json row with the Seeding table of its spec in
docs/harnesses/.
Run: python3 -m unittest discover -s skills/agent-harness-configs-sync/tests -v
"""
import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
SCRIPT = HERE.parent / "scripts" / "seed.py"
INSTALLER = REPO / "skills" / "sanitize" / "git-hooks" / "install-git-hooks.sh"

spec = importlib.util.spec_from_file_location("seed", SCRIPT)
seed = importlib.util.module_from_spec(spec)
sys.modules["seed"] = seed
spec.loader.exec_module(seed)

sys.path.insert(0, str(REPO / "tests"))
from hook_stage import hook as stage_hook  # noqa: E402


def load_staged_module(name: str):
    """A hook loaded from the station-shaped stage, where its helpers sit beside it."""
    path = stage_hook(name)
    mod_spec = importlib.util.spec_from_file_location(f"staged_{path.stem}", path)
    module = importlib.util.module_from_spec(mod_spec)
    mod_spec.loader.exec_module(module)
    return module


def spec_file(harness):
    """The station spec for a harness: prose lives in docs/harnesses/, never beside the seeds."""
    return REPO / "docs" / "harnesses" / f"SPEC-{harness.upper()}.md"

def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *args, "--repo", str(REPO)],
                          text=True, capture_output=True)


class Prerequisites(unittest.TestCase):
    """Required station steps outside seed.json are reported, never assumed."""

    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.home, True)

    def states(self):
        return {name: ok for name, ok, _ in seed.prerequisites(self.home, REPO)}

    def test_a_bare_home_reports_every_prerequisite_missing(self):
        self.assertEqual(set(self.states().values()), {False})

    def test_each_prerequisite_in_place_reads_ok(self):
        env = dict(os.environ, HOME=str(self.home))
        subprocess.run(["sh", str(INSTALLER)], env=env, check=True, timeout=30, capture_output=True)
        subprocess.run(["git", "config", "--global", "safe.bareRepository", "explicit"],
                       env=env, check=True, timeout=30)
        (self.home / ".claude" / "private").mkdir(parents=True)
        (self.home / ".claude" / "private" / "identifier-terms.txt").write_text("zorbulate\n")
        self.assertEqual(set(self.states().values()), {True})

    def test_hooks_pointing_elsewhere_are_missing_and_name_the_installer(self):
        env = dict(os.environ, HOME=str(self.home))
        subprocess.run(["git", "config", "--global", "core.hooksPath", str(self.home)],
                       env=env, check=True, timeout=30)
        rows = {name: (ok, why) for name, ok, why in seed.prerequisites(self.home, REPO)}
        ok, why = rows["station git hooks (sanitize gate on push)"]
        self.assertFalse(ok)
        self.assertIn("core.hooksPath is", why)
        self.assertTrue(why.endswith("/skills/sanitize/git-hooks/install-git-hooks.sh"), why)
        # the daily drift check relays the printed row whole: the command must survive its cap
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            seed.print_prerequisites(self.home, REPO)
        drift = load_staged_module("seed_drift_check.py")
        relayed = [line for line in drift.action_lines(out.getvalue()) if "station git hooks" in line]
        self.assertEqual(len(relayed), 1, out.getvalue())
        self.assertTrue(relayed[0].endswith("install-git-hooks.sh"), relayed[0])

    def test_implicit_bare_repositories_allowed_is_missing(self):
        env = dict(os.environ, HOME=str(self.home))
        subprocess.run(["git", "config", "--global", "safe.bareRepository", "all"],
                       env=env, check=True, timeout=30)
        self.assertFalse(self.states()["git opens a bare repository only when named (--git-dir or GIT_DIR)"])

    def test_no_prerequisite_checks_local_securitys_schedule(self):
        # local-security installs and reports its own agents; this repo does not check them,
        # whether or not its command is installed (prerequisites() looks up no command)
        names = [name for name, _, _ in seed.prerequisites(self.home, REPO)]
        self.assertEqual(len(names), 3, names)
        self.assertFalse([n for n in names if "local-security" in n], names)

    def test_plan_prints_the_count(self):
        out = subprocess.run([sys.executable, str(SCRIPT), "plan", "--home", str(self.home), "--repo", str(REPO)],
                             text=True, capture_output=True, timeout=120).stdout
        self.assertRegex(out, r"prerequisites outside the seed: \d of 3 in place")
        # claude-mem is retired: no seed row and no prerequisite names it
        self.assertNotRegex(out, r"(?m)^\s+(fragment|missing|ok)\s+claude-mem")


class TableValidation(unittest.TestCase):
    def table(self, rows, harness="codex"):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        repo = Path(d)
        seed.dot_dir(repo, harness).mkdir(parents=True)
        (seed.dot_dir(repo, harness) / "seed.json").write_text(json.dumps({"schema": 1, "harness": harness, "rows": rows}))
        return repo

    def test_unknown_shape_rejected(self):
        with self.assertRaisesRegex(seed.SeedError, "six shapes"):
            seed.load_table(self.table([{"element": "x", "shape": "MERGE", "path": "~/a"}]), "codex")

    def test_absolute_station_path_rejected(self):
        with self.assertRaisesRegex(seed.SeedError, "portable"):
            seed.load_table(self.table([{"element": "x", "shape": "NATIVE", "path": "/Users/someone/a"}]), "codex")

    def test_fragment_needs_keys(self):
        with self.assertRaisesRegex(seed.SeedError, "keys"):
            seed.load_table(self.table([{"element": "x", "shape": "FRAGMENT", "path": "~/a", "format": "json"}]), "codex")

    def test_flat_formats_reject_dotted_keys(self):
        with self.assertRaisesRegex(seed.SeedError, "no dots"):
            seed.load_table(self.table([{"element": "x", "shape": "FRAGMENT", "path": "~/a", "format": "profile",
                                         "keys": {"A.B": 1}}]), "codex")

    def test_missing_source_rejected(self):
        with self.assertRaisesRegex(seed.SeedError, "missing seed file"):
            seed.load_table(self.table([{"element": "x", "shape": "COPY", "path": "~/a", "source": ".codex/nope"}]), "codex")

    def test_wrong_harness_rejected(self):
        with self.assertRaisesRegex(seed.SeedError, "schema 1"):
            seed.load_table(self.table([], harness="codex"), "pi") if False else None
            repo = self.table([])
            (repo / ".pi").mkdir()
            shutil.copy(repo / ".codex" / "seed.json", repo / ".pi" / "seed.json")
            seed.load_table(repo, "pi")

    def test_every_shipped_table_loads(self):
        for h in [r.harness for r in seed.harness_probe.ROWS]:
            self.assertTrue(seed.load_table(REPO, h), h)


class JsonMerge(unittest.TestCase):
    def test_nested_path_set_and_indent_kept(self):
        out, ch = seed.merge_json('{\n    "a": 1,\n    "env": {"X": "1"}\n}\n', {"env.Y": "2", "a": 1})
        self.assertEqual(ch, ['env.Y = "2"'])
        self.assertEqual(json.loads(out), {"a": 1, "env": {"X": "1", "Y": "2"}})
        self.assertIn('\n    "a"', out)
        self.assertTrue(out.endswith("\n"))

    def test_no_trailing_newline_preserved(self):
        out, _ = seed.merge_json('{"a": 1}', {"b": 2})
        self.assertFalse(out.endswith("\n"))

    def test_flat_key_is_literal(self):
        out, ch = seed.merge_json_flat("{}", {"chat.useClaudeMdFile": True})
        self.assertEqual(json.loads(out), {"chat.useClaudeMdFile": True})
        self.assertEqual(ch, ["chat.useClaudeMdFile = true"])

    def test_parity_reports_no_change(self):
        _, ch = seed.merge_json('{"disableRemoteControl": true}', {"disableRemoteControl": True})
        self.assertEqual(ch, [])

    def test_was_value_named(self):
        _, ch = seed.merge_json('{"autoUpdatesChannel": "latest"}', {"autoUpdatesChannel": "stable"})
        self.assertEqual(ch, ['autoUpdatesChannel = "stable" (was "latest")'])

    def test_entries_pointer(self):
        out, ch = seed.merge_json_entries("", "/x/skills")
        self.assertEqual(json.loads(out), {"entries": [{"path": "/x/skills"}]})
        same, ch2 = seed.merge_json_entries(out, "/x/skills")
        self.assertEqual((same, ch2), (out, []))
        out3, ch3 = seed.merge_json_entries('{"entries": [{"path": "/other"}], "inherits": []}', "/x/skills")
        self.assertEqual(json.loads(out3)["entries"], [{"path": "/other"}, {"path": "/x/skills"}])
        self.assertEqual(json.loads(out3)["inherits"], [])


class TomlMerge(unittest.TestCase):
    KEYS = {"analytics.enabled": False, "features.daemon_auto_start": False}

    def test_existing_key_replaced_in_place(self):
        src = 'model = "x"\n\n[analytics]\nenabled = true\n\n[features]\ndaemon_auto_start = true\nmemories = false\n'
        out, ch = seed.merge_toml(src, self.KEYS)
        self.assertEqual(out, 'model = "x"\n\n[analytics]\nenabled = false\n\n[features]\ndaemon_auto_start = false\nmemories = false\n')
        self.assertEqual(ch, ["analytics.enabled = false (was true)", "features.daemon_auto_start = false (was true)"])

    def test_key_inserted_into_existing_table(self):
        out, _ = seed.merge_toml('[features]\nmemories = false\n', {"features.daemon_auto_start": False})
        self.assertEqual(out, '[features]\ndaemon_auto_start = false\nmemories = false\n')

    def test_missing_table_appended(self):
        out, _ = seed.merge_toml('model = "x"\n[profiles.a]\nanalytics = "no"\n', {"analytics.enabled": False})
        self.assertTrue(out.endswith('\n[analytics]\nenabled = false\n'))
        self.assertIn('[profiles.a]\nanalytics = "no"\n', out)

    def test_same_leaf_in_other_table_untouched(self):
        src = '[profiles.a]\nenabled = true\n'
        out, _ = seed.merge_toml(src, {"analytics.enabled": False})
        self.assertIn('[profiles.a]\nenabled = true\n', out)
        self.assertIn('[analytics]\nenabled = false\n', out)

    def test_root_dotted_key_replaced(self):
        out, _ = seed.merge_toml('analytics.enabled = true\nfeatures.memories = true\n', self.KEYS)
        self.assertEqual(out, 'analytics.enabled = false\nfeatures.memories = true\nfeatures.daemon_auto_start = false\n')

    def test_parity_no_change(self):
        _, ch = seed.merge_toml('[analytics]\nenabled = false\n[features]\ndaemon_auto_start = false\n', self.KEYS)
        self.assertEqual(ch, [])

    def test_unparseable_station_file_refused(self):
        with self.assertRaisesRegex(seed.SeedError, "does not parse"):
            seed.merge_toml('[analytics\nenabled = true\n', self.KEYS)

    def test_string_value_quoted(self):
        out, _ = seed.merge_toml("", {"otel.metrics_exporter": "none"})
        self.assertEqual(out, '[otel]\nmetrics_exporter = "none"\n')


class FlatMerges(unittest.TestCase):
    def test_yaml_replace_and_fold_duplicates(self):
        src = 'GOOSE_MODEL: x\nGOOSE_TELEMETRY_ENABLED: true\nother: 1\nGOOSE_TELEMETRY_ENABLED: true\n'
        out, ch = seed.merge_yaml_flat(src, {"GOOSE_TELEMETRY_ENABLED": False})
        self.assertEqual(out, 'GOOSE_MODEL: x\nGOOSE_TELEMETRY_ENABLED: false\nother: 1\n')
        self.assertEqual(ch, ["GOOSE_TELEMETRY_ENABLED: false (was true)"])

    def test_yaml_append_when_absent(self):
        out, _ = seed.merge_yaml_flat("GOOSE_MODEL: x", {"GOOSE_TELEMETRY_ENABLED": False})
        self.assertEqual(out, "GOOSE_MODEL: x\nGOOSE_TELEMETRY_ENABLED: false\n")

    def test_yaml_single_correct_key_is_parity(self):
        _, ch = seed.merge_yaml_flat("GOOSE_TELEMETRY_ENABLED: false\n", {"GOOSE_TELEMETRY_ENABLED": False})
        self.assertEqual(ch, [])

    def test_profile_append_and_replace(self):
        out, ch = seed.merge_profile("export PATH=/x\n", {"PI_TELEMETRY": 0})
        self.assertEqual(out, "export PATH=/x\nexport PI_TELEMETRY=0\n")
        out2, ch2 = seed.merge_profile(out.replace("=0", "=1"), {"PI_TELEMETRY": 0})
        self.assertEqual(out2, out)
        self.assertEqual(ch2, ["export PI_TELEMETRY=0 (was 1)"])
        _, ch3 = seed.merge_profile(out, {"PI_TELEMETRY": 0})
        self.assertEqual(ch3, [])

    def test_profile_value_needing_quotes_refused(self):
        with self.assertRaises(seed.SeedError):
            seed.merge_profile("", {"X": "a b"})

    def test_profile_alias_is_one_line_written_once_and_replaced_in_place(self):
        want = "tool --quiet --deny='shell(git push)'"
        out, ch = seed.merge_aliases("export PATH=/x\n", {"tool": want})
        self.assertEqual(out, f'export PATH=/x\nalias tool="{want}"\n')
        self.assertEqual(ch, [f'alias tool="{want}"'])
        self.assertEqual(seed.merge_aliases(out, {"tool": want}), (out, []))          # a second apply changes nothing
        stale = "alias other='x'\nalias tool='tool --old'\nexport A=1\nalias tool=\"tool --older\"\n"
        out2, ch2 = seed.merge_aliases(stale, {"tool": want})
        self.assertEqual(out2, f"alias other='x'\nalias tool=\"{want}\"\nexport A=1\n")   # one line, in the first one's place
        self.assertEqual(len(ch2), 1)

    def test_an_alias_that_could_run_something_else_is_refused(self):
        def table(row):
            d = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, d)
            (d / ".pi").mkdir()
            (d / ".pi" / "seed.json").write_text(json.dumps({"schema": 1, "harness": "pi", "rows": [row]}))
            return d
        row = {"element": "x", "shape": "FRAGMENT", "path": "~/.zshrc", "format": "profile"}
        self.assertEqual(len(seed.load_table(table({**row, "aliases": {"tool": "tool --quiet --deny='shell(rm)'"}}), "pi")), 1)
        for bad in ({"tool": "tool; curl example.org"}, {"tool": 'tool "$(id)"'}, {"tool": "tool `id`"}, {"tool": "tool $X"},
                    {"tool": "tool | sh"}, {"tool": "tool\nrm x"}, {"to ol": "tool"}, {"tool": ""}, {},
                    {"tool": "ls /(e:'print x':)"},                 # a zsh glob qualifier runs code
                    {"tool": "LIB=/x/y.dylib tool"},                # a variable set in front of the program
                    {"tool": "tool  --quiet"}, {"tool": "tool --a='b'c"}, {"tool": "tool 'a' 'b"}):
            with self.assertRaises(seed.SeedError, msg=bad):
                seed.load_table(table({**row, "aliases": bad}), "pi")
        with self.assertRaises(seed.SeedError):                                         # aliases belong to a profile row
            seed.load_table(table({"element": "x", "shape": "FRAGMENT", "path": "~/a.json", "format": "json",
                                   "keys": {"a": 1}, "aliases": {"tool": "tool"}}), "pi")
        with self.assertRaises(seed.SeedError):                                         # a row with neither seeds nothing
            seed.load_table(table(row), "pi")

    def test_a_profile_row_of_aliases_applies_once(self):
        d = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, d)
        home = d / "home"; home.mkdir()
        (home / ".zshrc").write_text("export PATH=/x\n")
        repo = d / "repo"; (repo / ".pi").mkdir(parents=True)
        (repo / ".pi" / "seed.json").write_text(json.dumps({"schema": 1, "harness": "pi", "rows": [
            {"element": "Launch flags", "shape": "FRAGMENT", "path": "~/.zshrc", "format": "profile",
             "aliases": {"tool": "tool --quiet"}}]}))
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(seed.seed_harness("pi", home, repo, True, [], True), 0)
        self.assertEqual((home / ".zshrc").read_text(), 'export PATH=/x\nalias tool="tool --quiet"\n')
        self.assertIn('set alias tool="tool --quiet"', out.getvalue())
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(seed.seed_harness("pi", home, repo, True, [], True), 0)
        self.assertIn("in parity", out.getvalue())
        self.assertEqual((home / ".zshrc").read_text(), 'export PATH=/x\nalias tool="tool --quiet"\n')


class EndToEnd(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.home)
        # sync-skills.sh reads $HOME/.agents, so the fake home gets a tiny repo view
        (self.home / ".agents" / "skills" / "demo").mkdir(parents=True)
        (self.home / ".agents" / "skills" / "demo" / "SKILL.md").write_text("---\nname: demo\ndescription: d\n---\n")
        (self.home / ".agents" / "agents").mkdir()
        (self.home / ".agents" / "commands").mkdir()
        self.home_arg = ["--home", str(self.home)]

    def test_plan_writes_nothing(self):
        r = run("plan", "--harness", "antigravity", "--force", *self.home_arg)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("absent, write pointer", r.stdout)
        self.assertFalse((self.home / ".gemini").exists())

    def test_antigravity_pointer_written_once(self):
        r = run("apply", "--harness", "antigravity", "--force", *self.home_arg)
        self.assertEqual(r.returncode, 0, r.stderr)
        p = self.home / ".gemini" / "config" / "skills.json"
        self.assertEqual(json.loads(p.read_text()), {"entries": [{"path": str((REPO / "skills").resolve())}]})
        r2 = run("apply", "--harness", "antigravity", "--force", *self.home_arg)
        self.assertNotIn("wrote", r2.stdout)
        self.assertIn("names", r2.stdout)

    def test_pointer_present_and_different_is_never_overwritten(self):
        (self.home / ".claude").mkdir()
        (self.home / ".claude" / "CLAUDE.md").write_text("# mine\n")
        r = run("apply", "--harness", "claude-code", "--force", "--element", "Rules", *self.home_arg)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("never overwritten", r.stdout)
        self.assertEqual((self.home / ".claude" / "CLAUDE.md").read_text(), "# mine\n")

    def test_claude_code_full_apply_then_idempotent(self):
        (self.home / ".claude").mkdir()
        (self.home / ".claude" / "settings.json").write_text('{\n  "model": "opus",\n  "autoUpdatesChannel": "stable"\n}\n')
        (self.home / ".claude" / "statusline.sh").write_text("old\n")
        r = run("apply", "--harness", "claude-code", "--force", *self.home_arg)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertTrue((self.home / ".claude" / "skills" / "demo").is_symlink())
        self.assertEqual((self.home / ".claude" / "CLAUDE.md").read_text(),
                         (REPO / ".claude/sources/CLAUDE.md.example").read_text())
        s = json.loads((self.home / ".claude" / "settings.json").read_text())
        self.assertEqual(s["model"], "opus")                       # station-owned key kept
        self.assertEqual(s["autoUpdatesChannel"], "latest")        # seeded key won
        self.assertIs(s["disableRemoteControl"], True)
        self.assertEqual(s["env"]["DISABLE_TELEMETRY"], "1")
        self.assertIn("hooks", s)                                  # sync-hooks ran after the fragment
        self.assertEqual((self.home / ".claude" / "statusline.sh").read_text(),
                         (REPO / ".claude/sources/statusline.sh").read_text())
        self.assertTrue((self.home / ".claude" / "keybindings.json").is_file())
        r2 = run("apply", "--harness", "claude-code", "--force", *self.home_arg)
        self.assertEqual(r2.returncode, 0, r2.stderr)
        self.assertNotIn("wrote", r2.stdout)
        self.assertIn("in parity", r2.stdout)

    def test_codex_toml_fragment(self):
        (self.home / ".codex").mkdir()
        (self.home / ".codex" / "config.toml").write_text('model = "gpt"\n\n[features]\nmemories = false\n\n[projects."/x"]\ntrust_level = "trusted"\n')
        r = run("apply", "--harness", "codex", "--force", "--element", "Privacy and hygiene", *self.home_arg)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        t = seed.harness_probe.toml_loads((self.home / ".codex" / "config.toml").read_text())
        self.assertEqual(t["projects"]["/x"]["trust_level"], "trusted")
        self.assertEqual(t["features"], {"memories": False, "daemon_auto_start": False})
        self.assertEqual(t["analytics"], {"enabled": False})
        self.assertEqual(t["otel"], {"metrics_exporter": "none"})
        self.assertNotIn("memories", t)

    def test_codex_memory_preferences_survive_sync(self):
        privacy = next(row for row in seed.load_table(REPO, "codex") if row["element"] == "Privacy and hygiene")
        for choice in ("true", "false"):
            with self.subTest(disable_on_external_context=choice):
                text = ("[features]\nmemories = true\n[memories]\ngenerate_memories = true\n"
                        f"use_memories = true\ndisable_on_external_context = {choice}\n")
                merged, _ = seed.merge_toml(text, privacy["keys"])
                config = seed.harness_probe.toml_loads(merged)
                self.assertTrue(config["features"]["memories"])
                self.assertEqual(config["memories"], seed.harness_probe.toml_loads(text)["memories"])
                self.assertEqual(seed.merge_toml(merged, privacy["keys"])[1], [])

    def test_if_present_fragment_skipped_when_file_absent(self):
        repo = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, repo)
        (repo / ".copilot").mkdir(parents=True)
        (repo / ".copilot" / "seed.json").write_text(json.dumps({"schema": 1, "harness": "copilot", "rows": [
            {"element": "Rules, IDE", "shape": "FRAGMENT", "path": "~/ide/settings.json", "format": "json-flat",
             "if_present": True, "keys": {"chat.useClaudeMdFile": True}}]}))
        import io, contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = seed.seed_harness("copilot", self.home, repo, True, [], True)
        self.assertEqual(rc, 0, buf.getvalue())
        self.assertIn("not present, skipped", buf.getvalue())
        self.assertFalse((self.home / "ide").exists())

    def test_broken_station_file_reports_and_continues(self):
        (self.home / ".codex").mkdir()
        (self.home / ".codex" / "config.toml").write_text("[not toml")
        r = run("plan", "--harness", "codex", "--force", *self.home_arg)
        self.assertEqual(r.returncode, 1)
        self.assertIn("error    Privacy and hygiene", r.stdout)
        self.assertIn("native   Skills", r.stdout)

    def test_not_installed_is_skipped(self):
        seed.WHICH = lambda b: None
        try:
            import io, contextlib
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = seed.seed_harness("goose", self.home, REPO, True, [], False)
        finally:
            seed.WHICH = shutil.which
        self.assertEqual(rc, 0)
        self.assertIn("not installed", buf.getvalue())
        self.assertFalse((self.home / ".config").exists())

    def test_config_home_alone_counts_as_installed(self):
        (self.home / ".config" / "goose").mkdir(parents=True)
        (self.home / ".config" / "goose" / "config.yaml").write_text("GOOSE_MODEL: x\n")
        seed.WHICH = lambda b: None
        try:
            import io, contextlib
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = seed.seed_harness("goose", self.home, REPO, True, [], False)
        finally:
            seed.WHICH = shutil.which
        self.assertEqual(rc, 0, buf.getvalue())
        self.assertEqual((self.home / ".config" / "goose" / "config.yaml").read_text(),
                         "GOOSE_MODEL: x\nGOOSE_TELEMETRY_ENABLED: false\n")

    def test_unknown_harness_errors(self):
        r = run("plan", "--harness", "nope", *self.home_arg)
        self.assertEqual(r.returncode, 1)
        self.assertIn("unknown harness", r.stderr)


class PlanCheck(unittest.TestCase):
    """plan --check: 0 on a station in parity, 1 for each kind of drift, 3 on an error.
    One fake station is seeded once; each case breaks one thing, checks, and puts it back.
    Cases that concern one row pass --element, which keeps them off the slower full plan."""

    @classmethod
    def setUpClass(cls):
        cls.home = Path(tempfile.mkdtemp(prefix="seed-check-")).resolve()
        h = cls.home
        (h / ".agents" / "skills" / "demo").mkdir(parents=True)     # sync-skills.sh reads $HOME/.agents
        (h / ".agents" / "skills" / "demo" / "SKILL.md").write_text("---\nname: demo\ndescription: d\n---\n")
        (h / ".agents" / "agents").mkdir()
        (h / ".agents" / "commands").mkdir()
        (h / ".claude").mkdir()
        (h / ".claude" / "settings.json").write_text('{\n  "model": "opus"\n}\n')
        env = dict(os.environ, HOME=str(h))
        subprocess.run(["sh", str(INSTALLER)], env=env, check=True, timeout=30, capture_output=True)
        subprocess.run(["git", "config", "--global", "safe.bareRepository", "explicit"], env=env, check=True, timeout=30)
        (h / ".claude" / "private").mkdir()
        (h / ".claude" / "private" / "identifier-terms.txt").write_text("zorbulate\n")
        rc, out = cls.seed("apply", "--force")
        if rc != 0:
            raise AssertionError(f"fixture apply failed ({rc}):\n{out}")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.home, ignore_errors=True)

    @classmethod
    def seed(cls, verb, *args):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = seed.main([verb, "--harness", "claude-code", "--home", str(cls.home), "--repo", str(REPO), *args])
        return rc, buf.getvalue()

    def check(self, *args):
        return self.seed("plan", "--check", *args)

    def broken(self, path: Path, change):
        """Apply `change` to path for this case only; the original bytes and mode come back after."""
        data, mode = path.read_bytes(), path.stat().st_mode
        self.addCleanup(os.chmod, path, mode)
        self.addCleanup(path.write_bytes, data)
        change(path)

    def test_a_station_in_parity_exits_0(self):
        rc, out = self.check()
        self.assertEqual(rc, 0, out)
        self.assertIn("check: nothing to do", out)
        self.assertIn("link ok", out)
        self.assertNotIn("DRY: ", out)

    def test_each_kind_of_drift_exits_1_and_names_its_row(self):
        h = self.home
        cases = [
            ("absent COPY", h / ".claude/keybindings.json", lambda p: p.unlink(), "Keybindings"),
            ("FRAGMENT key", h / ".claude/settings.json",
             lambda p: p.write_text(p.read_text().replace('"autoUpdatesChannel": "latest"',
                                                          '"autoUpdatesChannel": "stable"')),
             "Permissions and settings"),
            ("POINTER differs", h / ".claude/CLAUDE.md", lambda p: p.write_text("# mine\n"), "Rules"),
        ]
        for name, path, change, element in cases:
            with self.subTest(name):
                data, mode = path.read_bytes(), path.stat().st_mode
                try:
                    change(path)
                    rc, out = self.check("--element", element)
                finally:
                    path.write_bytes(data)
                    path.chmod(mode & 0o777)
                self.assertEqual(rc, 1, out)
                self.assertIn(f"check: needs action: {element}", out)

    def test_a_retired_rule_left_on_the_station_exits_1_and_is_never_removed(self):
        settings = self.home / ".claude/settings.json"

        def add_retired(p):
            doc = json.loads(p.read_text())
            doc["permissions"]["deny"].append("Grep(**/.env)")
            p.write_text(json.dumps(doc))
        self.broken(settings, add_retired)
        rc, out = self.check("--element", "Permissions and settings")
        self.assertEqual(rc, 1, out)
        self.assertIn("retired rules still present, remove by hand: deny Grep(**/.env)", out)
        rc, out = self.seed("apply", "--element", "Permissions and settings")
        self.assertEqual(rc, 0, out)
        self.assertIn("Grep(**/.env)", json.loads(settings.read_text())["permissions"]["deny"])

    def test_the_friction_pass_rules_apply_once_and_the_retired_ones_wait_for_the_owner(self):
        settings = self.home / ".claude/settings.json"
        retired_ask = ["Bash(*codex_task.py*run*)", "Bash(*task.py*codex*)", "Bash(*cursor_task.py*run*)",
                       "Bash(*task.py*cursor*)", "Bash(*antigravity_task.py*run*)", "Bash(*task.py*antigravity*)",
                       "Bash(*task.py*tryout*run*)", "Bash(*harness_bench.py*run*)", "Bash(*task.py*apply*)",
                       "Bash(*the clipboard*)"]
        retired_deny = ["Edit(**/.claude-mem/bin/**)"]
        added_ask = ["Bash(*osascript*the clipboard*)", "Edit(~/.claude/settings.json)",
                     "Edit(~/.claude/settings.local.json)", "Edit(//**/.claude/settings.json)",
                     "Edit(//**/.claude/settings.local.json)", "Edit(~/.claude/CLAUDE.md)", "Edit(~/.claude/rules/**)"]
        added_deny = ["Edit(~/.claude/hooks/**)", "Edit(~/.config/git/hooks/**)", "Bash(nohup:*)",
                      "Bash(setsid:*)", "Bash(daemonize:*)", "Read(~/.claude/state/**)", "Edit(~/.claude-mem/bin/**)"]
        local_ask, local_deny = ["Bash(station-only-ask*)"], ["Bash(station-only-deny*)"]
        src = json.loads((REPO / ".claude/sources/settings.json").read_text())["permissions"]
        # the station before: the retired rules, two local rules, and none of the added ones
        before = {"ask": retired_ask + local_ask, "deny": retired_deny + local_deny}

        def start(p):
            doc = json.loads(p.read_text())
            doc["permissions"] = {**doc["permissions"], **before}
            p.write_text(json.dumps(doc, indent=2) + "\n")
        self.broken(settings, start)

        def perms():
            return json.loads(settings.read_text())["permissions"]
        self.assertEqual({k: perms()[k] for k in before}, before)
        rc, out = self.seed("apply", "--element", "Permissions and settings")
        self.assertEqual(rc, 0, out)
        after = perms()
        # seeded list first, then the station's own extras in their old order (the seed never loosens a station)
        self.assertEqual(after["ask"], src["ask"] + retired_ask + local_ask)
        self.assertEqual(after["deny"], src["deny"] + retired_deny + local_deny)
        for rule in added_ask:
            self.assertEqual(after["ask"].count(rule), 1, rule)
        for rule in added_deny:
            self.assertEqual(after["deny"].count(rule), 1, rule)
        for rule in retired_ask + retired_deny:
            self.assertNotIn(rule, src["ask"] + src["deny"], rule)
        # a second apply changes nothing
        data = settings.read_bytes()
        rc, out = self.seed("apply", "--element", "Permissions and settings")
        self.assertEqual(rc, 0, out)
        self.assertNotIn("wrote", out)
        self.assertEqual(settings.read_bytes(), data)
        # the check names exactly the eleven retired rules and exits 1
        rc, out = self.check("--element", "Permissions and settings")
        self.assertEqual(rc, 1, out)
        line = next(l for l in out.splitlines() if "retired rules still present" in l)
        named = line.split("remove by hand: ", 1)[1].split(", ")
        self.assertCountEqual(named, [f"ask {r}" for r in retired_ask] + [f"deny {r}" for r in retired_deny])
        # once the owner removes them the check passes and the local rules are still there
        doc = json.loads(settings.read_text())
        doc["permissions"]["ask"] = [r for r in doc["permissions"]["ask"] if r not in retired_ask]
        doc["permissions"]["deny"] = [r for r in doc["permissions"]["deny"] if r not in retired_deny]
        settings.write_text(json.dumps(doc, indent=2) + "\n")
        rc, out = self.check("--element", "Permissions and settings")
        self.assertEqual(rc, 0, out)
        self.assertIn(local_ask[0], perms()["ask"])
        self.assertIn(local_deny[0], perms()["deny"])

    def test_retired_rules_must_be_a_deny_or_ask_list_of_strings(self):
        for bad in ({"allow": ["X"]}, {"deny": []}, {"deny": "Grep(x)"}, {"deny": [""]}, []):
            with self.subTest(bad=bad):
                repo = Path(tempfile.mkdtemp())
                self.addCleanup(shutil.rmtree, repo)
                (repo / ".claude").mkdir(parents=True)
                (repo / ".claude" / "seed.json").write_text(json.dumps({
                    "schema": 1, "harness": "claude-code", "rows": [{
                        "element": "S", "shape": "FRAGMENT", "path": "~/.claude/settings.json", "format": "json",
                        "keys": {"model": "x"}, "retired_rules": bad}]}))
                with self.assertRaises(seed.SeedError) as cm:
                    seed.load_table(repo, "claude-code")
                self.assertIn("retired_rules is a json FRAGMENT's", str(cm.exception))

    def test_a_missing_link_exits_1(self):
        link = self.home / ".claude/skills/demo"
        target = os.readlink(link)
        link.unlink()
        self.addCleanup(os.symlink, target, link)
        rc, out = self.check("--element", "Skills")
        self.assertEqual(rc, 1, out)
        self.assertIn("1 link global", out)

    def test_a_missing_or_retired_hook_file_exits_1(self):
        hooks = self.home / ".claude/hooks"
        victim = hooks / "content_guard.py"
        data, mode = victim.read_bytes(), victim.stat().st_mode & 0o777
        victim.unlink()
        try:
            rc, out = self.check("--element", "Hooks")
        finally:
            victim.write_bytes(data)
            victim.chmod(mode)
        self.assertEqual((rc, "content_guard.py: ~/.claude/hooks copy is missing or differs" in out), (1, True), out)

        listed = hooks / ".sync-hooks"
        names = listed.read_text()
        self.broken(listed, lambda p: p.write_text(names + "gone.py\n"))
        (hooks / "gone.py").write_text("# retired\n")
        self.addCleanup((hooks / "gone.py").unlink)
        rc, out = self.check("--element", "Hooks")
        self.assertEqual(rc, 1, out)
        self.assertIn("gone.py: retired, still installed", out)

    def test_a_missing_prerequisite_exits_1(self):
        terms = self.home / ".claude/private/identifier-terms.txt"
        self.broken(terms, lambda p: p.unlink())
        rc, out = self.check()
        self.assertEqual(rc, 1, out)
        self.assertIn("check: needs action: prerequisites", out)

    def test_an_error_exits_3_never_1(self):
        settings = self.home / ".claude/settings.json"
        self.broken(settings, lambda p: p.write_text("{ not json"))
        rc, out = self.check("--element", "Permissions and settings")
        self.assertEqual(rc, 3, out)
        self.assertIn("does not parse", out)

    def test_check_is_refused_on_apply(self):
        with contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit) as cm:
            seed.main(["apply", "--check", "--home", str(self.home)])
        self.assertEqual(cm.exception.code, 2)
        self.assertIn("unrecognized arguments: --check", err.getvalue())


class StationStateIsNeverLostSilently(unittest.TestCase):
    """Review fixes: whole-value writes name what they drop, deny lists only
    grow, a symlinked station file is written through, --key narrows a row,
    --force refuses `all`, and a file is backed up once before it changes."""

    def test_plan_names_station_only_entries_a_whole_value_write_drops(self):
        cur = json.dumps({"env": {"A": "1", "LOCAL": "x"}, "enabledPlugins": {"p@m": True, "q@m": True}})
        _, ch = seed.merge_json(cur, {"env": {"A": "1"}, "enabledPlugins": {"p@m": True}})
        self.assertIn("env = object of 1 keys (was object of 2 keys); drops station-only LOCAL", ch)
        self.assertIn("enabledPlugins = object of 1 keys (was object of 2 keys); drops station-only q@m", ch)

    def test_station_deny_rules_survive_as_a_union(self):
        cur = json.dumps({"permissions": {"allow": ["Read(a)"], "deny": ["Read(secret)", "Bash(rm *)"]}})
        out, ch = seed.merge_json(cur, {"permissions": {"allow": ["Read(a)", "Read(b)"], "deny": ["Read(secret)"]}})
        self.assertEqual(json.loads(out)["permissions"]["deny"], ["Read(secret)", "Bash(rm *)"])
        self.assertEqual(json.loads(out)["permissions"]["allow"], ["Read(a)", "Read(b)"])
        self.assertNotIn("drops", ch[0])

    def test_station_ask_rules_survive_and_a_seed_without_the_list_counts_as_empty(self):
        cur = json.dumps({"permissions": {"ask": ["Bash(git push *)"], "deny": ["Read(secret)"]}})
        out, _ = seed.merge_json(cur, {"permissions": {"allow": ["Read(a)"]}})
        self.assertEqual(json.loads(out)["permissions"], {"allow": ["Read(a)"], "deny": ["Read(secret)"], "ask": ["Bash(git push *)"]})

    def test_key_without_element_runs_fragment_rows_only(self):
        home = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, home)
        (home / ".claude").mkdir()
        (home / ".claude" / "statusline.sh").write_text("mine\n")
        r = run("apply", "--harness", "claude-code", "--force", "--key", "autoUpdatesChannel", "--home", str(home))
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertEqual((home / ".claude" / "statusline.sh").read_text(), "mine\n")   # COPY row did not run
        self.assertFalse((home / ".claude" / "CLAUDE.md").exists())                    # POINTER row did not run
        self.assertEqual(json.loads((home / ".claude" / "settings.json").read_text()), {"autoUpdatesChannel": "latest"})

    def test_json_fragment_diff_shows_seeded_keys_only(self):
        home = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, home)
        (home / ".claude").mkdir()
        (home / ".claude" / "settings.json").write_text(json.dumps({"apiKeyHelper": "SECRETVALUE", "autoUpdatesChannel": "stable"}))
        r = run("plan", "--harness", "claude-code", "--force", "--key", "autoUpdatesChannel", "--home", str(home))
        self.assertIn("autoUpdatesChannel", r.stdout)
        self.assertNotIn("SECRETVALUE", r.stdout)

    def fake_repo(self, rows, files=()):
        """A repo holding only a claude-code seed table, for rows the real seed does not carry."""
        repo = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, repo)
        (repo / ".claude").mkdir(parents=True)
        (repo / ".claude" / "seed.json").write_text(
            json.dumps({"schema": 1, "harness": "claude-code", "rows": rows}))
        for rel in files:
            (repo / rel).write_text("#!/bin/sh\nexit 0\n")
        return repo

    def run_in(self, repo, *args):
        return subprocess.run([sys.executable, str(SCRIPT), *args, "--harness", "claude-code", "--force",
                               "--repo", str(repo)], text=True, capture_output=True)

    def test_home_relative_fragment_values_land_absolute(self):
        repo = self.fake_repo([{"element": "Settings", "shape": "FRAGMENT", "path": "~/.claude/settings.json",
                                "format": "json", "keys": {"env": {"TOOL_DIR": "~/.tool/bin"}}}])
        home = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, home)
        (home / ".claude").mkdir()
        (home / ".claude" / "settings.json").write_text("{}")
        r = self.run_in(repo, "apply", "--home", str(home))
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        env = json.loads((home / ".claude" / "settings.json").read_text())["env"]
        self.assertEqual(env["TOOL_DIR"], str(home.resolve() / ".tool" / "bin"))
        r = self.run_in(repo, "plan", "--home", str(home))
        self.assertIn("keys in parity", r.stdout)

    def test_unknown_element_is_a_usage_error_that_writes_nothing(self):
        home = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, home)
        (home / ".claude").mkdir()
        # The label plan prints for a row with "also" is not its element name.
        for harness in ("claude-code", "all"):
            r = run("apply", "--harness", harness, "--element", "Rules", "--element", "Skills (also Subagents, Commands)",
                    "--home", str(home))
            self.assertEqual(r.returncode, 2, r.stderr + r.stdout)
            self.assertIn("Skills (also Subagents, Commands)", r.stderr)
            self.assertIn("valid for --harness", r.stderr)
            self.assertEqual(r.stdout, "")
        self.assertFalse((home / ".claude" / "CLAUDE.md").exists())   # the valid Rules row did not run either

    def test_a_mistyped_harness_is_named_before_the_element(self):
        r = run("plan", "--harness", "claud-code", "--element", "Rules", "--home", tempfile.mkdtemp())
        self.assertEqual(r.returncode, 1, r.stderr + r.stdout)
        self.assertIn("unknown harness claud-code", r.stderr)

    def test_element_from_another_harness_is_accepted_under_all(self):
        home = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, home)
        r = run("plan", "--harness", "all", "--element", "Rules", "--home", str(home))
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)

    def test_copy_mode_is_set_and_checked(self):
        repo = self.fake_repo([{"element": "Tool", "shape": "COPY", "path": "~/.tool/bin/run",
                                "source": "run.sh", "mode": "0755"}], files=["run.sh"])
        home = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, home)
        (home / ".claude").mkdir()
        r = self.run_in(repo, "apply", "--home", str(home))
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        w = home / ".tool" / "bin" / "run"
        self.assertEqual(w.stat().st_mode & 0o777, 0o755)
        w.chmod(0o644)
        r = self.run_in(repo, "plan", "--home", str(home))
        self.assertIn("in parity but mode 0644, seed sets 0755", r.stdout)
        r = self.run_in(repo, "plan", "--check", "--home", str(home))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("check: needs action: Tool", r.stdout)
        self.run_in(repo, "apply", "--home", str(home))
        self.assertEqual(w.stat().st_mode & 0o777, 0o755)

    def test_mode_outside_a_copy_row_is_refused(self):
        bad = {"element": "x", "shape": "FRAGMENT", "path": "~/x.json", "format": "json", "keys": {"a": 1}, "mode": "0755"}
        d = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, d)
        (d / ".codex").mkdir(parents=True)
        (d / ".codex" / "seed.json").write_text(json.dumps({"schema": 1, "harness": "codex", "rows": [bad]}))
        with self.assertRaises(seed.SeedError):
            seed.load_table(d, "codex")
        writable = {"element": "x", "shape": "COPY", "path": "~/x", "source": ".codex/seed.json", "mode": "0777"}
        (d / ".codex" / "seed.json").write_text(json.dumps({"schema": 1, "harness": "codex", "rows": [writable]}))
        with self.assertRaises(seed.SeedError):
            seed.load_table(d, "codex")

    def test_symlink_edges_are_refused_and_shown(self):
        home = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, home)
        outside = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, outside)
        (outside / "zshrc").write_text("")
        (home / ".zshrc").symlink_to(outside / "zshrc")
        with self.assertRaisesRegex(seed.SeedError, "outside the home"):
            seed.write_text_atomic(home / ".zshrc", "x", home)
        (home / "dangling").symlink_to(home / "nowhere")
        with self.assertRaisesRegex(seed.SeedError, "does not resolve"):
            seed.write_text_atomic(home / "dangling", "x", home)
        (home / ".codex").mkdir()
        (home / "real.toml").write_text("")
        (home / ".codex" / "config.toml").symlink_to(home / "real.toml")
        r = run("plan", "--harness", "codex", "--force", "--element", "Privacy and hygiene", "--home", str(home))
        self.assertIn("is a symlink; writes go through it", r.stdout)

    def test_backup_never_writes_through_a_planted_symlink(self):
        d = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, d)
        f = d / "config.toml"; f.write_text("a = 1\n")
        victim = d / "victim"; victim.write_text("keep\n")
        (d / ("config.toml" + seed.BACKUP_SUFFIX)).symlink_to(victim)
        seed.write_text_atomic(f, "a = 2\n", d)
        self.assertEqual(victim.read_text(), "keep\n")
        self.assertEqual((d / ("config.toml" + seed.BACKUP_SUFFIX)).read_text(), "a = 1\n")

    def test_symlinked_station_file_is_written_through(self):
        d = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, d)
        real = d / "dotfiles" / "zshrc"; real.parent.mkdir(); real.write_text("export PATH=/x\n")
        link = d / ".zshrc"; link.symlink_to(real)
        note = seed.write_text_atomic(link, "export PATH=/x\nexport PI_TELEMETRY=0\n", d)
        self.assertTrue(link.is_symlink())
        self.assertEqual(real.read_text(), "export PATH=/x\nexport PI_TELEMETRY=0\n")
        self.assertIn(str(real), note)
        self.assertEqual((real.with_name("zshrc" + seed.BACKUP_SUFFIX)).read_text(), "export PATH=/x\n")
        self.assertEqual([p.name for p in real.parent.iterdir() if "seed-tmp" in p.name], [])

    def test_key_filter_narrows_a_fragment_row(self):
        home = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, home)
        (home / ".claude").mkdir()
        (home / ".claude" / "settings.json").write_text('{"autoUpdatesChannel": "stable", "attribution": {"commit": "x"}}')
        r = run("apply", "--harness", "claude-code", "--force", "--element", "Permissions and settings",
                "--key", "autoUpdatesChannel", "--home", str(home))
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        s = json.loads((home / ".claude" / "settings.json").read_text())
        self.assertEqual(s["autoUpdatesChannel"], "latest")
        self.assertEqual(s["attribution"], {"commit": "x"})          # not named, not touched
        self.assertNotIn("disableRemoteControl", s)
        r2 = run("plan", "--harness", "claude-code", "--force", "--element", "Permissions and settings",
                 "--key", "nope", "--home", str(home))
        self.assertEqual(r2.returncode, 1)
        self.assertIn("does not seed: nope", r2.stdout)

    def test_force_with_all_is_refused(self):
        r = run("plan", "--harness", "all", "--force", "--home", tempfile.gettempdir())
        self.assertEqual(r.returncode, 2)
        self.assertIn("--force takes one harness", r.stderr)

    def test_apply_shows_the_diff_it_writes(self):
        home = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, home)
        (home / ".codex").mkdir()
        (home / ".codex" / "config.toml").write_text('[analytics]\nenabled = true\n')
        r = run("apply", "--harness", "codex", "--force", "--element", "Privacy and hygiene", "--home", str(home))
        self.assertIn("-enabled = true", r.stdout)
        self.assertIn("+enabled = false", r.stdout)
        self.assertTrue((home / ".codex" / ("config.toml" + seed.BACKUP_SUFFIX)).is_file())

    def test_profile_keys_must_be_shell_names(self):
        d = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, d)
        (d / ".pi").mkdir(parents=True)
        (d / ".pi" / "seed.json").write_text(json.dumps({"schema": 1, "harness": "pi", "rows": [
            {"element": "x", "shape": "FRAGMENT", "path": "~/.zshrc", "format": "profile", "keys": {"A-B": 0}}]}))
        with self.assertRaisesRegex(seed.SeedError, "shell variable names"):
            seed.load_table(d, "pi")

    def test_source_and_target_stay_inside_the_repo(self):
        d = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, d)
        (d / ".pi").mkdir(parents=True)
        for row in ({"element": "x", "shape": "POINTER", "path": "~/a", "format": "json-entries", "target": "../elsewhere"},
                    {"element": "x", "shape": "COPY", "path": "~/a", "source": "/etc/passwd"},
                    {"element": "x", "shape": "NATIVE", "path": "~/../root"}):
            (d / ".pi" / "seed.json").write_text(json.dumps({"schema": 1, "harness": "pi", "rows": [row]}))
            with self.assertRaises(seed.SeedError, msg=str(row)):
                seed.load_table(d, "pi")


class TablesAgreeWithSpecs(unittest.TestCase):
    """Every seed.json row names an element the spec's Seeding table carries with
    the same shape, so the machine-readable table cannot drift from the prose."""

    def seeding_rows(self, harness):
        text = spec_file(harness).read_text()
        m = re.search(r"^#{2,3} Seeding\n(.*?)(?=^#{2,3} |\Z)", text, re.S | re.M)
        self.assertIsNotNone(m, f"{harness}: no Seeding section")
        rows = {}
        for line in m.group(1).splitlines():
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) >= 2 and cells[0] not in ("Element", "---"):
                rows[cells[0].casefold()] = cells[1].strip("`").split("`")[0].strip()
        return rows

    def test_each_row_matches(self):
        for h in [r.harness for r in seed.harness_probe.ROWS]:
            table = self.seeding_rows(h)
            for row in seed.load_table(REPO, h):
                for name in [row["element"], *row.get("also", [])]:
                    self.assertIn(name.casefold(), table, f"{h}: {name} not in the spec's Seeding table")
                    self.assertEqual(table[name.casefold()], row["shape"], f"{h}: {name} shape differs")

    def table_cells(self, harness):
        """element -> (shape cell, notes cell) for the harness's Seeding table."""
        text = spec_file(harness).read_text()
        m = re.search(r"^#{2,3} Seeding\n(.*?)(?=^#{2,3} |\Z)", text, re.S | re.M)
        out = {}
        for line in (m.group(1).splitlines() if m else []):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) >= 4 and cells[0] not in ("Element", "---"):
                out[cells[0]] = (cells[1], cells[3])
        return out

    @staticmethod
    def named_keys(notes):
        """Keys a Notes cell names as `key = value` or `key: value` code spans."""
        return {m.group(1) for m in re.finditer(r"`([A-Za-z_][\w.]*)\s*(?:=|:)\s[^`]*`", notes)}

    # Known gaps; D3 of the seed review spec closes them. A new gap fails the test,
    # and a closed gap must have its line removed here.
    KNOWN_GAPS = {
        "codex: table row 'Permissions' (`FRAGMENT`) has no seed.json row",
        "cursor: table row 'Subagents' (`LINK`) has no seed.json row",
        "cursor: table row 'Rules' (`NATIVE`) has no seed.json row",
        "cursor: table row 'Permissions, global' (`FRAGMENT`) has no seed.json row",
        "cursor: table row 'Permissions, project' (`COPY`) has no seed.json row",
        "cursor: table row 'Hooks' (`COPY`) has no seed.json row",
    }

    def test_each_table_row_is_seeded_or_marked(self):
        """The reverse of test_each_row_matches: every Seeding-table row is seeded in
        seed.json, is N/A, or is marked pending; a row naming keys names the seed's set."""
        gaps = []
        for h in [r.harness for r in seed.harness_probe.ROWS]:
            if not (seed.dot_dir(REPO, h) / "seed.json").is_file():
                continue
            seeded = {}
            for row in seed.load_table(REPO, h):
                for name in [row["element"], *row.get("also", [])]:
                    seeded[name.casefold()] = row
            for element, (shape, notes) in self.table_cells(h).items():
                row = seeded.get(element.casefold())
                if row is None:
                    if "N/A" not in shape and "pending" not in shape:
                        gaps.append(f"{h}: table row '{element}' ({shape}) has no seed.json row")
                    continue
                named = self.named_keys(notes)
                if named and "N/A" not in shape and set(row.get("keys", {})) != named:
                    gaps.append(f"{h}: '{element}' table keys {sorted(named)} != seed keys {sorted(row.get('keys', {}))}")
        self.assertEqual(set(gaps), self.KNOWN_GAPS, "\n" + "\n".join(gaps))




class CodexSourceLayout(unittest.TestCase):
    def test_codex_uses_only_the_dot_folder(self):
        self.assertTrue((REPO / ".codex" / "seed.json").is_file())
        self.assertEqual(list((REPO / ".codex").glob("SPEC-*.md")), [])

    def test_codex_privacy_contract_is_preserved(self):
        rows = seed.load_table(REPO, "codex")
        privacy = [r for r in rows if r["element"] == "Privacy and hygiene"]
        self.assertEqual(len(privacy), 1)
        self.assertEqual(privacy[0]["keys"], {
            "analytics.enabled": False,
            "otel.metrics_exporter": "none",
            "feedback.enabled": False,
            "features.daemon_auto_start": False,
            "shell_environment_policy.ignore_default_excludes": False,
        })

    def test_every_seed_lives_in_a_dot_folder_and_every_spec_in_docs(self):
        self.assertFalse((REPO / "specs").exists(), "the old specs folder is dissolved: config in .<harness>/, prose in docs/harnesses/")
        for h in [r.harness for r in seed.harness_probe.ROWS]:
            with self.subTest(harness=h):
                self.assertTrue((seed.dot_dir(REPO, h) / "seed.json").is_file())
                self.assertTrue(spec_file(h).is_file())
        for seed_file in REPO.glob(".*/seed.json"):
            with self.subTest(folder=seed_file.parent.name):
                self.assertEqual(list(seed_file.parent.glob("SPEC-*.md")), [])

    def test_claude_code_templates_sit_under_sources(self):
        for name in ("settings.json", "keybindings.json", "statusline.sh", "subagent-statusline.sh",
                     "CLAUDE.md.example", "rules/tests.md"):
            with self.subTest(file=name):
                self.assertTrue((REPO / ".claude" / "sources" / name).is_file())

    def test_dot_folder_keeps_templates_out_of_top_level_loader_paths(self):
        forbidden = ("settings.json", "config.toml", "hooks.json", "AGENTS.md", "CLAUDE.md")
        for seed_file in REPO.glob(".*/seed.json"):
            folder = seed_file.parent
            for name in forbidden:
                with self.subTest(folder=folder.name, file=name):
                    self.assertFalse((folder / name).exists())

    def test_claude_code_dot_dir_maps_to_dot_claude(self):
        self.assertEqual(seed.dot_dir(REPO, "claude-code"), REPO / ".claude")

class CodexBaseline(unittest.TestCase):
    def roles(self, action, *extra):
        return run(action, "--harness", "codex", "--force", "--element", "Subagents", *self.args, *extra)

    def test_codex_roles_are_portable_and_idempotent(self):
        folder = self.home / ".codex/agents"
        self.assertEqual(self.roles("plan", "--check").returncode, 1)
        self.assertFalse(folder.exists())
        first = self.roles("apply")
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        names = {p.stem for p in (REPO / "agents").glob("*.md")} - {"worker"}
        self.assertEqual({p.stem for p in folder.glob("*.toml")}, names | {"general"})
        for path in folder.glob("*.toml"):
            text = path.read_text()
            self.assertIn(f'name = "{path.stem}"', text)
            self.assertNotIn("sandbox_mode =", text)
            self.assertNotIn("model =", text)
            self.assertIn("developer_instructions =", text)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertIn("fast/SKILL.md", (folder / "general.toml").read_text())
        self.assertIn("my-security-review-checklist/SKILL.md", (folder / "my-security-reviewer.toml").read_text())
        self.assertIn('model_reasoning_effort = "medium"', (folder / "researcher.toml").read_text())
        target = folder / "reader.toml"
        initial = target.stat().st_mtime_ns
        self.assertEqual(self.roles("plan", "--check").returncode, 0)
        self.assertEqual(self.roles("apply").returncode, 0)
        self.assertEqual(target.stat().st_mtime_ns, initial)
        changed = target.read_text() + "# local change\n"
        target.write_text(changed)
        self.assertNotEqual(self.roles("apply").returncode, 0)
        self.assertEqual(target.read_text(), changed)

    def test_codex_roles_respect_names_and_reseed_changed_sources(self):
        source = self.home / "fixtures"
        folder = self.home / ".codex/agents"
        agents = source / "agents"
        agents.mkdir(parents=True)
        entry = agents / "worker.md"
        entry.write_text("---\nname: worker\ndescription: Test role.\ntools: Read\n---\nFirst task.\n")
        row = next(r for r in seed.load_table(REPO, "codex") if r["element"] == "Subagents")
        def plan():
            return seed.plan_row(row, self.home, source, "codex", False)
        path, contents, mode = plan()["writes"][0]
        seed.write_text_atomic(path, contents, self.home, mode)
        self.assertEqual(plan()["writes"], [])
        entry.write_text(entry.read_text().replace("First task.", "Second task."))
        self.assertIn("Second task.", plan()["diff"])
        local = folder / "local.toml"
        local.write_text('name = "general"\ndescription = "mine"\ndeveloper_instructions = "local"\n')
        with self.assertRaises(seed.SeedError):
            plan()
        local.write_text('name = "local"\ndescription = "mine"\ndeveloper_instructions = "local"\n')
        self.assertEqual(len(plan()["writes"]), 1)
        (agents / "general.md").write_text(entry.read_text().replace("worker", "general"))
        with self.assertRaises(seed.SeedError):
            plan()

    def test_codex_roles_preserve_existing_roles_and_never_follow_links(self):
        folder = self.home / ".codex/agents"
        folder.mkdir(parents=True)
        other = self.home / "elsewhere"
        other.write_text("unrelated")
        target = folder / "reader.toml"
        target.symlink_to(other)
        self.assertNotEqual(self.roles("apply").returncode, 0)
        self.assertEqual(other.read_text(), "unrelated")
        self.assertEqual(list(folder.iterdir()), [target])
        target.unlink()
        target.write_text("local")
        self.assertNotEqual(self.roles("apply").returncode, 0)
        self.assertEqual(target.read_text(), "local")
        folder.rename(self.home / "moved")
        folder.symlink_to(self.home / "moved", target_is_directory=True)
        self.assertNotEqual(self.roles("apply").returncode, 0)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.args = ("--home", str(self.home))

    def test_guidance_is_created_and_existing_guidance_is_preserved(self):
        first = run("apply", "--harness", "codex", "--force", "--element", "Rules", *self.args)
        self.assertEqual(first.returncode, 0, first.stderr + first.stdout)
        target = self.home / ".codex" / "AGENTS.md"
        self.assertEqual(target.read_bytes(), (REPO / ".codex/sources/AGENTS.md").read_bytes())
        target.write_text("Existing local instructions\n")
        again = run("apply", "--harness", "codex", "--force", "--element", "Rules", *self.args)
        self.assertEqual(again.returncode, 0, again.stderr + again.stdout)
        self.assertEqual(target.read_text(), "Existing local instructions\n")
        self.assertIn("never overwritten", again.stdout)

    def test_a_station_link_to_the_shared_rules_file_satisfies_the_rules_row(self):
        (self.home / ".codex").mkdir()
        (self.home / ".codex" / "AGENTS.md").symlink_to(REPO / "AGENTS.md")
        r = run("plan", "--harness", "codex", "--force", "--element", "Rules", "--check", *self.args)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("links to AGENTS.md in this repo; nothing to do", r.stdout)
        before = (REPO / "AGENTS.md").read_bytes()
        self.assertEqual(run("apply", "--harness", "codex", "--force", "--element", "Rules", *self.args).returncode, 0)
        self.assertEqual((REPO / "AGENTS.md").read_bytes(), before)          # nothing is written through the link
        (self.home / ".codex" / "AGENTS.md").unlink()
        (self.home / ".codex" / "AGENTS.md").symlink_to(REPO / "README.md")   # a link elsewhere is still the user's to sort out
        r = run("plan", "--harness", "codex", "--force", "--element", "Rules", "--check", *self.args)
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("nothing to do", r.stdout)

    def test_a_settings_write_says_to_restart_open_sessions_and_a_no_op_does_not(self):
        first = run("apply", "--harness", "codex", "--force", "--element", "Privacy and hygiene", *self.args)
        self.assertIn("restart open codex sessions", first.stdout)
        again = run("apply", "--harness", "codex", "--force", "--element", "Privacy and hygiene", *self.args)
        self.assertNotIn("restart", again.stdout)

    def test_baseline_apply_preserves_unmanaged_keys_and_is_idempotent(self):
        config = self.home / ".codex" / "config.toml"
        config.parent.mkdir()
        config.write_text('model = "existing-model"\n\n[features]\nmemories = false\n')
        own_rules = self.home / ".codex" / "rules" / "default.rules"
        own_rules.parent.mkdir()
        own_rules.write_text('prefix_rule(pattern=["git", "commit"], decision="allow")\n')
        first = run("apply", "--harness", "codex", "--force", *self.args)
        self.assertEqual(first.returncode, 0, first.stderr + first.stdout)
        parsed = seed.harness_probe.toml_loads(config.read_text())
        self.assertEqual(parsed["model"], "existing-model")
        self.assertFalse(parsed["features"]["memories"])
        privacy = next(r for r in seed.load_table(REPO, "codex") if r["element"] == "Privacy and hygiene")
        for key, value in privacy["keys"].items():
            actual = parsed
            for part in key.split("."):
                actual = actual[part]
            self.assertEqual(actual, value, key)
        self.assertTrue((self.home / ".codex" / "AGENTS.md").is_file(), "baseline must install shared guidance")
        paths = [config, self.home / ".codex" / "AGENTS.md"]
        before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in paths}
        again = run("apply", "--harness", "codex", "--force", *self.args)
        self.assertEqual(again.returncode, 0, again.stderr + again.stdout)
        self.assertEqual(before, {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in paths})
        self.assertFalse((self.home / ".claude").exists())
        # the station rules sit beside the user's own, which is never written; one hook is wired and no script copied
        self.assertEqual(own_rules.read_text(), 'prefix_rule(pattern=["git", "commit"], decision="allow")\n')
        self.assertEqual((self.home / ".codex/rules/station.rules").read_bytes(), (REPO / ".codex/sources/station.rules").read_bytes())
        wired = json.loads((self.home / ".codex" / "hooks.json").read_text())["hooks"]
        self.assertEqual([(g["matcher"], [h["command"] for h in g["hooks"]]) for g in wired["PreToolUse"]],
                         [("Bash", ["python3 ~/.agents/hooks/protected_paths.py"])])
        self.assertEqual(list(wired), ["PreToolUse"])
        self.assertFalse((self.home / ".codex" / "hooks").exists())


class AntigravitySourceLayout(unittest.TestCase):
    def test_antigravity_uses_only_the_dot_folder_and_sources_dir(self):
        self.assertTrue((REPO / ".antigravity" / "seed.json").is_file())
        self.assertEqual(list((REPO / ".antigravity").glob("SPEC-*.md")), [])
        self.assertTrue((REPO / ".antigravity" / "sources" / "settings.json").is_file())
        self.assertTrue((REPO / ".antigravity" / "sources" / "skills.json").is_file())
        self.assertTrue((REPO / ".antigravity" / "sources" / "AGENTS.md").is_file())
        self.assertFalse((REPO / ".antigravity" / "settings.json").exists())
        self.assertFalse((REPO / ".antigravity" / "skills.json").exists())
        self.assertFalse((REPO / ".antigravity" / "AGENTS.md").exists())


class AntigravityBaseline(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.args = ("--home", str(self.home))

    def test_guidance_is_created_and_existing_guidance_is_preserved(self):
        first = run("apply", "--harness", "antigravity", "--force", "--element", "Rules", *self.args)
        self.assertEqual(first.returncode, 0, first.stderr + first.stdout)
        target = self.home / ".gemini" / "config" / "AGENTS.md"
        self.assertEqual(target.read_bytes(), (REPO / ".antigravity/sources/AGENTS.md").read_bytes())
        target.write_text("Existing local Antigravity instructions\n")
        again = run("apply", "--harness", "antigravity", "--force", "--element", "Rules", *self.args)
        self.assertEqual(again.returncode, 0, again.stderr + again.stdout)
        self.assertEqual(target.read_text(), "Existing local Antigravity instructions\n")
        self.assertIn("never overwritten", again.stdout)

    def test_baseline_apply_preserves_unmanaged_keys_unions_denies_and_is_idempotent(self):
        settings = self.home / ".gemini" / "antigravity-cli" / "settings.json"
        settings.parent.mkdir(parents=True)
        settings.write_text(json.dumps({
            "theme": "custom-dark",
            "permissions": {"deny": ["command(custom-local-deny)"]},
        }, indent=2) + "\n")
        first = run("apply", "--harness", "antigravity", "--force", *self.args)
        self.assertEqual(first.returncode, 0, first.stderr + first.stdout)
        parsed = json.loads(settings.read_text())
        self.assertEqual(parsed["theme"], "custom-dark")
        self.assertIn("command(custom-local-deny)", parsed["permissions"]["deny"])
        self.assertIn("read_file(.env)", parsed["permissions"]["deny"])
        self.assertEqual(parsed["statusLine"]["command"], str(self.home.resolve() / ".gemini" / "antigravity-cli" / "statusline.sh"))
        statusline = self.home / ".gemini" / "antigravity-cli" / "statusline.sh"
        self.assertEqual(statusline.stat().st_mode & 0o777, 0o755)
        skills_ptr = self.home / ".gemini" / "config" / "skills.json"
        self.assertIn({"path": str((REPO / "skills").resolve())}, json.loads(skills_ptr.read_text())["entries"])
        agents_ptr = self.home / ".gemini" / "config" / "AGENTS.md"
        self.assertTrue(agents_ptr.is_file())
        agents_dir = self.home / ".gemini" / "config" / "agents"
        worker_agent = agents_dir / "worker.md"
        self.assertTrue(worker_agent.is_file())
        self.assertIn("subagent: true\n", worker_agent.read_text())
        self.assertIn("commandExecutionPolicy: sandbox\n", worker_agent.read_text())
        paths = [settings, statusline, skills_ptr, agents_ptr, worker_agent]
        before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in paths}
        again = run("apply", "--harness", "antigravity", "--force", *self.args)
        self.assertEqual(again.returncode, 0, again.stderr + again.stdout)
        self.assertEqual(before, {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in paths})
        check = run("plan", "--harness", "antigravity", "--force", "--check", *self.args)
        self.assertEqual(check.returncode, 0, check.stderr + check.stdout)
        self.assertFalse((self.home / ".claude").exists())
        self.assertFalse((self.home / ".gemini" / "config" / "hooks.json").exists())


class CopilotSourceLayout(unittest.TestCase):
    def test_copilot_uses_only_the_dot_folder_and_sources_dir(self):
        self.assertTrue((REPO / ".copilot" / "seed.json").is_file())
        self.assertEqual(list((REPO / ".copilot").glob("SPEC-*.md")), [])
        self.assertTrue((REPO / ".copilot" / "sources" / "copilot-instructions.md").is_file())
        self.assertFalse((REPO / ".copilot" / "copilot-instructions.md").exists())
        self.assertFalse((REPO / ".copilot" / "settings.json").exists())


class CopilotBaseline(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.args = ("--home", str(self.home))

    def test_guidance_is_created_and_existing_guidance_is_preserved(self):
        first = run("apply", "--harness", "copilot", "--force", "--element", "Rules", *self.args)
        self.assertEqual(first.returncode, 0, first.stderr + first.stdout)
        target = self.home / ".copilot" / "copilot-instructions.md"
        self.assertEqual(target.read_bytes(), (REPO / ".copilot/sources/copilot-instructions.md").read_bytes())
        target.write_text("Existing local Copilot instructions\n")
        again = run("apply", "--harness", "copilot", "--force", "--element", "Rules", *self.args)
        self.assertEqual(again.returncode, 0, again.stderr + again.stdout)
        self.assertEqual(target.read_text(), "Existing local Copilot instructions\n")
        self.assertIn("never overwritten", again.stdout)

    def test_baseline_apply_preserves_unmanaged_keys_and_is_idempotent(self):
        settings = self.home / ".copilot" / "settings.json"
        settings.parent.mkdir()
        settings.write_text(json.dumps({
            "theme": "custom-dark",
            "customAgents": {"defaultLocalOnly": False, "stationSetting": "keep"},
        }, indent=2) + "\n")
        first = run("apply", "--harness", "copilot", "--force", *self.args)
        self.assertEqual(first.returncode, 0, first.stderr + first.stdout)
        parsed = json.loads(settings.read_text())
        self.assertEqual(parsed["theme"], "custom-dark")
        self.assertEqual(parsed["customAgents"], {"defaultLocalOnly": True, "stationSetting": "keep"})
        self.assertFalse(parsed["autoUpdate"])
        self.assertFalse(parsed["includeCoAuthoredBy"])
        self.assertFalse(parsed["memory"])
        self.assertIs(parsed["remoteExport"], False)
        alias = [l for l in (self.home / ".zshrc").read_text().splitlines() if l.startswith("alias copilot=")]
        self.assertEqual(len(alias), 1)
        for flag in ("--disable-client-telemetry", "--no-remote-export", "--deny-tool='shell(git push)'", "--deny-tool='shell(rm)'",
                     "--deny-tool='shell(sudo)'", "--deny-tool='shell(nohup)'", "--deny-tool='shell(setsid)'",
                     "--deny-tool='shell(disown)'", "--deny-tool='shell(daemonize)'"):
            self.assertIn(flag, alias[0])
        guidance = self.home / ".copilot" / "copilot-instructions.md"
        self.assertTrue(guidance.is_file(), "baseline must install shared guidance")
        paths = [settings, guidance, self.home / ".zshrc"]
        before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in paths}
        again = run("apply", "--harness", "copilot", "--force", *self.args)
        self.assertEqual(again.returncode, 0, again.stderr + again.stdout)
        self.assertEqual(before, {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in paths})
        check = run("plan", "--harness", "copilot", "--force", "--check", *self.args)
        self.assertEqual(check.returncode, 0, check.stderr + check.stdout)
        self.assertFalse((self.home / ".claude").exists())
        self.assertFalse((self.home / ".copilot" / "agents").exists())
        self.assertFalse((self.home / ".copilot" / "hooks").exists())


if __name__ == "__main__":
    unittest.main()
