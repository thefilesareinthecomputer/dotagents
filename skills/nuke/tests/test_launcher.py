"""Tests for the launcher (`scripts/nuke`), the shell stop, the fallback generator, and the
resilience additions to nuke.py: exit 4, verify, the direct process readers, and the rule
that no environment variable is ever read out of another process.

Every stop runs against throwaway processes whose script name holds a random token, with a
catalog that matches only that token, so no real process on the machine is signaled."""

from __future__ import annotations

import json
import os
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
LAUNCHER = SCRIPTS / "nuke"
sys.path.insert(0, str(SCRIPTS))
import make_fallback  # noqa: E402
import nuke  # noqa: E402

POSIX = sys.platform != "win32"
DASH = shutil.which("dash")


@unittest.skipUnless(POSIX, "the sh launcher is POSIX only")
class Home(unittest.TestCase):
    """A throwaway NUKE_HOME: nuke.py, a catalog matching only this test's token, and its fallback.tsv."""

    def setUp(self):
        self.token = "nuke-test-" + uuid.uuid4().hex[:12]
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"
        self.home.mkdir()
        self.work = Path(self.tmp.name) / "work"
        self.work.mkdir()
        self.cat = {"last_updated": nuke.load_catalog(nuke.DEFAULT_CATALOG)["last_updated"], "review_after_days": 30,
                    "interpreters": sorted({os.path.basename(sys.executable), "python3", "Python", "python"}),
                    "interpreter_prefixes": ["python3."], "model_file_suffixes": [],
                    "entries": [{"name": "dummy", "kind": "agent", "args": [self.token]}]}
        (self.home / "catalog.json").write_text(json.dumps(self.cat))
        (self.home / "fallback.tsv").write_text(make_fallback.build_tsv(self.cat))
        shutil.copy(SCRIPTS / "nuke.py", self.home / "nuke.py")
        self.started: list[subprocess.Popen] = []

    def tearDown(self):
        for p in self.started:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            p.wait(timeout=5)
        self.tmp.cleanup()

    def dummy(self, code="import time; time.sleep(60)", env=None):
        script = self.work / f"{self.token}-{len(self.started)}.py"
        script.write_text(code + "\n")
        p = subprocess.Popen([sys.executable, str(script)], start_new_session=True,
                             env=dict(os.environ, **(env or {})))
        self.started.append(p)
        time.sleep(0.3)
        return p

    def launch(self, *args, shell="/bin/sh", env=None, timeout=60):
        e = dict(os.environ, NUKE_HOME=str(self.home), **(env or {}))
        p = subprocess.run([shell, str(LAUNCHER), *args], capture_output=True, text=True, timeout=timeout,
                           stdin=subprocess.DEVNULL, env=e)
        return p.returncode, p.stdout, p.stderr

    def gone(self, p: subprocess.Popen) -> bool:
        try:
            p.wait(timeout=5)
            return True
        except subprocess.TimeoutExpired:
            return False


class TestShellStop(Home):
    def test_help_version_and_usage_errors(self):
        self.assertEqual(self.launch("--fallback", "--help")[0], 0)
        code, out, _ = self.launch("--fallback", "--version")
        self.assertEqual((code, out.strip()), (0, f"nuke {nuke.VERSION} (shell fallback)"))
        d = self.dummy()                            # a running match must not turn --version or --help into a check
        for args in (["--version"], ["--help"], ["-h"]):
            code, out, err = self.launch(*args)
            self.assertEqual(code, 0, (args, err))
            self.assertNotIn("independent check", err, args)
        self.assertEqual(self.launch("--version")[1].strip(), f"nuke {nuke.VERSION}")
        self.assertIsNone(d.poll())
        for bad in (["bogus"], ["--model-files"], ["only", "nosuch"], ["only"], ["list", "x"],
                    ["--grace", "99"], ["--spare-caller", "--include-caller"], ["--frobnicate"],
                    ["only", ""], ["only", ","], ["except", " "]):   # blank selections must not mean "all"
            self.assertEqual(self.launch("--fallback", *bad)[0], 2, bad)

    def test_list_verify_and_dry_run_signal_nothing(self):
        d = self.dummy()
        code, out, _ = self.launch("--fallback", "list", "--json")
        self.assertEqual(code, 0)
        self.assertEqual([p["pid"] for p in json.loads(out)["processes"]], [d.pid])
        code, out, _ = self.launch("--fallback", "--dry-run", "--json")
        self.assertEqual(code, 0)
        self.assertEqual([t["pid"] for t in json.loads(out)["targets"]], [d.pid])
        self.assertEqual(self.launch("--fallback", "verify")[0], 1)
        self.assertIsNone(d.poll())

    def test_stop_with_grace_then_kill(self):
        polite = self.dummy()
        stubborn = self.dummy("import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(60)")
        code, out, err = self.launch("--fallback", "--grace", "1", "--json")
        rep = json.loads(out)
        self.assertEqual(code, 0, err)
        self.assertEqual(rep["runner"], "sh")
        self.assertEqual({t["pid"]: t["result"] for t in rep["targets"]},
                         {polite.pid: "stopped", stubborn.pid: "stopped"})
        self.assertTrue(rep["limits"])
        self.assertTrue(self.gone(polite) and self.gone(stubborn))
        self.assertEqual(self.launch("--fallback", "verify")[0], 0)

    def test_except_and_freeze(self):
        keep, drop = self.dummy(), self.dummy()
        code, out, err = self.launch("--fallback", "except", str(keep.pid), "--freeze", "--json")
        self.assertEqual(code, 0, err)
        rep = json.loads(out)
        self.assertEqual(rep["mode"], "freeze")
        self.assertEqual([s["pid"] for s in rep["spared"]], [keep.pid])
        self.assertTrue(self.gone(drop))
        self.assertIsNone(keep.poll())

    def test_a_newline_in_arguments_cannot_forge_a_row(self):
        # an innocent process, and one whose argument tries to forge a table row naming it as a match
        innocent = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], start_new_session=True)
        self.started.append(innocent)
        forged = f"x\n {innocent.pid} 1 {os.getuid()} S {sys.executable} {self.work}/{self.token}-forged.py"  # portable: exempt POSIX-only class
        liar = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", forged], start_new_session=True)
        self.started.append(liar)
        time.sleep(0.3)
        code, out, err = self.launch("--fallback", "list", "--json")
        self.assertEqual(code, 0, err)
        self.assertNotIn(innocent.pid, [p["pid"] for p in json.loads(out)["processes"]])

    def test_only_a_name_that_is_not_running_stops_nothing(self):
        d = self.dummy()
        code, out, err = self.launch("--fallback", "--dry-run", "--json", "only", "dummy", "--spare", str(d.pid))
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["targets"], [])
        self.assertIsNone(d.poll())

    @unittest.skipUnless(DASH, "dash is not installed")
    def test_runs_under_dash(self):
        d = self.dummy()
        code, out, err = self.launch("--fallback", "--grace", "1", shell=DASH)
        self.assertEqual(code, 0, err)
        self.assertTrue(self.gone(d))


class TestLauncher(Home):
    def test_python_path_with_the_independent_check(self):
        d = self.dummy()
        code, out, err = self.launch("--json", "--grace", "1", "--no-file-scan")
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["runner"], "python")
        self.assertNotIn("independent check", err)
        self.assertTrue(self.gone(d))

    def test_a_broken_catalog_falls_back_to_the_shell_stop(self):
        (self.home / "catalog.json").write_text("{not json")
        d = self.dummy()
        code, out, err = self.launch("--grace", "1", "--json")
        self.assertIn("running the shell stop", err)
        self.assertEqual((code, json.loads(out)["runner"]), (0, "sh"), err)
        self.assertTrue(self.gone(d))

    def test_a_changed_install_is_not_run_with_python(self):
        (self.home / "MANIFEST").write_text(f"version {nuke.VERSION}\n{'0' * 64}  nuke.py\n")
        d = self.dummy()
        code, out, err = self.launch("--grace", "1", "--json")
        self.assertIn("changed since install", err)
        self.assertEqual((code, json.loads(out)["runner"]), (0, "sh"), err)
        self.assertTrue(self.gone(d))

    def test_a_hanging_or_failing_interpreter_is_skipped(self):
        bad = Path(self.tmp.name) / "bin"
        bad.mkdir()
        hang, fail = bad / "hang-python", bad / "fail-python"
        hang.write_text(f"#!/bin/sh\nexec {sys.executable} -c 'import time; time.sleep(60)  # {self.token}-hang'\n")
        fail.write_text("#!/bin/sh\nexit 1\n")
        for f in (hang, fail):
            f.chmod(f.stat().st_mode | stat.S_IXUSR)
        start = time.monotonic()
        code, out, err = self.launch("list", "--json", "--python", str(hang), env={"NUKE_PYTHON": str(fail)})
        self.assertEqual(code, 0, err)
        self.assertLess(time.monotonic() - start, 30)
        self.assertIn("did not pass its check", err)
        self.assertEqual(json.loads(out)["runner"], "python")
        left = subprocess.run(["pgrep", "-f", f"{self.token}-hang"], capture_output=True, text=True).stdout
        self.assertEqual(left.strip(), "", "the probe's time limit left the hanging interpreter running")

    def test_the_launcher_reports_a_missing_payload(self):
        e = dict(os.environ, NUKE_HOME=str(Path(self.tmp.name) / "nowhere"))
        lone = Path(self.tmp.name) / "lone"
        lone.mkdir()
        shutil.copy(LAUNCHER, lone / "nuke")
        p = subprocess.run(["/bin/sh", str(lone / "nuke"), "list"], capture_output=True, text=True,
                           timeout=30, env=e, stdin=subprocess.DEVNULL)
        self.assertEqual(p.returncode, 4)
        self.assertIn("cannot find nuke's files", p.stderr)


class TestNukePy(Home):
    def run_py(self, *args):
        p = subprocess.run([sys.executable, "-I", str(self.home / "nuke.py"), *args], capture_output=True,
                           text=True, timeout=60, stdin=subprocess.DEVNULL)
        return p.returncode, p.stdout, p.stderr

    def test_verify(self):
        d = self.dummy()
        code, out, _ = self.run_py("verify", "--json", "--no-file-scan")
        self.assertEqual(code, 1)
        self.assertEqual([t["pid"] for t in json.loads(out)["running"]], [d.pid])
        self.assertEqual(self.run_py("verify", "--spare", str(d.pid))[0], 0)
        os.killpg(d.pid, signal.SIGKILL)  # portable: exempt the Home class skips on Windows
        d.wait(timeout=5)
        self.assertEqual(self.run_py("verify")[0], 0)

    def test_abbreviated_flags_are_refused(self):
        self.assertEqual(self.run_py("--include", "--dry-run")[0], nuke.EXIT_USAGE)

    def test_a_selective_stop_leaves_new_unselected_matches_alone(self):
        # during `only X`, a fresh catalog match with another name is not the user's target
        cat = dict(self.cat, entries=self.cat["entries"] + [
            {"name": "other", "kind": "agent", "args": [self.token + "-other"]}])
        (self.home / "catalog.json").write_text(json.dumps(cat))
        target = self.dummy()
        late = self.work / f"{self.token}-other.py"
        late.write_text("import time; time.sleep(60)\n")
        starter = self.dummy("import subprocess, sys, time\ntime.sleep(0.8)\n"
                             f"subprocess.Popen([sys.executable, {str(late)!r}], start_new_session=True)\n"
                             "time.sleep(60)\n")
        code, out, err = self.run_py("only", str(target.pid), "--grace", "2", "--json", "--no-file-scan",
                                     "--no-unload")
        rep = json.loads(out)
        self.assertEqual(rep["respawned"], [], rep)
        self.assertIsNone(starter.poll())
        left = subprocess.run(["pgrep", "-f", str(late)], capture_output=True, text=True).stdout.split()
        self.assertTrue(left, "the unselected late process was stopped")
        for pid in left:
            os.kill(int(pid), signal.SIGKILL)

    def test_an_unreadable_default_catalog_exits_4(self):
        (self.home / "catalog.json").write_text("{not json")
        code, _, err = self.run_py("--dry-run")
        self.assertEqual(code, nuke.EXIT_FAULT)
        self.assertIn("nothing was signaled", err)
        # a catalog the caller named is the caller's error
        self.assertEqual(self.run_py("--dry-run", "--catalog", str(self.home / "catalog.json"))[0], nuke.EXIT_USAGE)

    def test_an_internal_fault_exits_4_with_what_was_done(self):
        real = nuke.discover
        nuke.discover = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
        try:
            with open(os.devnull) as devnull:
                saved, sys.stdin = sys.stdin, devnull
                try:
                    self.assertEqual(nuke.main(["--dry-run", "--no-file-scan"]), nuke.EXIT_FAULT)
                finally:
                    sys.stdin = saved
        finally:
            nuke.discover = real

    def test_a_plain_stop_skips_the_model_file_scan(self):
        seen = []
        real = nuke.model_file_holders
        nuke.model_file_holders = lambda *a, **k: seen.append(a) or {}
        try:
            with open(os.devnull) as devnull:
                saved, sys.stdin = sys.stdin, devnull
                try:
                    nuke.main(["--dry-run", "--spare-caller", "--catalog", str(self.home / "catalog.json")])
                    self.assertEqual(seen, [])
                    nuke.main(["list", "--no-input", "--catalog", str(self.home / "catalog.json")])
                    self.assertEqual(len(seen), 1)
                finally:
                    sys.stdin = saved
        finally:
            nuke.model_file_holders = real

    def test_no_environment_variable_is_ever_read_out(self):
        secret = "nuke-secret-" + uuid.uuid4().hex
        d = self.dummy(env={"NUKE_TEST_SECRET": secret})
        procs = nuke.snapshot()
        self.assertIn(d.pid, procs)
        self.assertTrue(all(secret not in p.args and secret not in p.exe for p in procs.values()))
        for args in (["list", "--json"], ["--dry-run", "--json", "--spare-caller"], ["verify", "--json"]):
            code, out, err = self.run_py(*args, "--no-file-scan")
            self.assertNotIn(secret, out + err, args)


@unittest.skipUnless(sys.platform in ("darwin", "linux"), "direct readers for macOS and Linux")
class TestDirectReader(unittest.TestCase):
    def test_the_direct_reader_agrees_with_ps(self):
        reader = nuke.read_proc_macos if sys.platform == "darwin" else nuke.read_proc_linux
        direct, ps = reader(), nuke.snapshot_ps()
        self.assertTrue(direct and ps)
        me = os.getpid()
        self.assertEqual(direct[me].ppid, os.getppid())
        common = [p for p in set(direct) & set(ps) if ps[p].uid == os.getuid()]  # portable: exempt macOS and Linux only
        self.assertGreater(len(common), 3)
        for p in common:
            self.assertEqual((direct[p].ppid, direct[p].pgid, direct[p].uid), (ps[p].ppid, ps[p].pgid, ps[p].uid), p)
        self.assertEqual(direct[me].args.split()[0], ps[me].args.split()[0])

    def test_snapshot_rejects_a_reader_that_gets_its_own_entry_wrong(self):
        real = nuke.read_proc_macos if sys.platform == "darwin" else nuke.read_proc_linux
        name = real.__name__
        wrong = {os.getpid(): nuke.Proc(os.getpid(), 999999, 0, "S", "", 0, "x", "x")}
        setattr(nuke, name, lambda: wrong)
        try:
            procs = nuke.snapshot()
        finally:
            setattr(nuke, name, real)
        self.assertEqual(procs[os.getpid()].ppid, os.getppid())   # came from ps instead


class TestWindowsHelpers(unittest.TestCase):
    """Windows code paths that need no Windows: parsing and naming, with IS_WIN patched."""

    def test_netstat_parsing(self):
        text = ("\r\nActive Connections\r\n\r\n  Proto  Local Address          Foreign Address        State           PID\r\n"
                "  TCP    10.0.0.5:51000         203.0.113.7:443        ESTABLISHED     4242\r\n"
                "  TCP    127.0.0.1:51001        127.0.0.1:11434        ESTABLISHED     4242\r\n"
                "  TCP    10.0.0.5:51002         203.0.113.8:443        TIME_WAIT       4242\r\n"
                "  TCP    10.0.0.5:51003         203.0.113.9:443        ESTABLISHED     77\r\n")
        self.assertEqual(nuke.parse_netstat(text, {4242}), {(4242, "203.0.113.7:443")})

    def test_names_and_identity(self):
        saved = nuke.IS_WIN
        nuke.IS_WIN = True
        try:
            p = nuke.Proc(10, 1, 0, "S", "", 0, r"C:\Users\x\AppData\Local\Programs\Ollama\Ollama App.exe",
                          r"C:\Users\x\AppData\Local\Programs\Ollama\Ollama App.exe", start=1700000000.5)
            self.assertEqual(p.names, {"ollama app"})
            self.assertTrue(p.ident.endswith("1700000000.5"))
            claude = nuke.Proc(11, 1, 0, "S", "", 0, r"C:\x\claude.exe", r"C:\x\claude.exe")
            self.assertEqual(nuke.classify(claude, nuke.load_catalog(nuke.DEFAULT_CATALOG))[0], "claude-code")
        finally:
            nuke.IS_WIN = saved


@unittest.skipUnless(POSIX, "install.sh is POSIX only")
class TestInstall(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.prefix = Path(self.tmp.name) / "prefix"
        self.env = {k: v for k, v in os.environ.items() if k != "NUKE_HOME"}

    def tearDown(self):
        self.tmp.cleanup()

    def install(self, *args, src=SCRIPTS):
        p = subprocess.run(["/bin/sh", str(src / "install.sh"), "--prefix", str(self.prefix), *args],
                           capture_output=True, text=True, timeout=60, env=self.env, stdin=subprocess.DEVNULL)
        return p.returncode, p.stdout, p.stderr

    def test_install_check_repeat_tamper_and_uninstall(self):
        code, out, err = self.install()
        self.assertEqual(code, 0, err)
        launcher, share = self.prefix / "bin" / "nuke", self.prefix / "share" / "nuke"
        self.assertFalse(launcher.is_symlink())
        self.assertEqual(launcher.read_bytes(), LAUNCHER.read_bytes())
        self.assertTrue(os.access(launcher, os.X_OK))
        self.assertEqual(self.install("--check")[0], 0)
        first = (share / "MANIFEST").read_bytes()
        self.assertEqual(self.install()[0], 0)
        self.assertEqual((share / "MANIFEST").read_bytes(), first)     # a second install writes the same bytes
        self.assertEqual(sorted(p.name for p in (self.prefix / "share").iterdir()), ["nuke"])  # no staging left
        # the installed copy runs on its own, with Python
        p = subprocess.run([str(launcher), "list", "--json", "--no-file-scan"], capture_output=True, text=True,
                           timeout=60, env=self.env, stdin=subprocess.DEVNULL)
        self.assertEqual((p.returncode, json.loads(p.stdout)["runner"]), (0, "python"), p.stderr)
        # a changed installed file: --check reports drift, and the launcher will not run it with Python
        with open(share / "catalog.json", "a", encoding="utf-8") as fh:
            fh.write(" ")
        self.assertEqual(self.install("--check")[0], 1)
        p = subprocess.run([str(launcher), "list", "--json"], capture_output=True, text=True, timeout=60,
                           env=self.env, stdin=subprocess.DEVNULL)
        self.assertIn("changed since install", p.stderr)
        self.assertEqual(json.loads(p.stdout)["runner"], "sh")
        code, _, err = self.install("--uninstall")
        self.assertEqual(code, 0, err)
        self.assertFalse(launcher.exists() or share.exists())

    def test_a_failed_install_leaves_the_old_copy(self):
        self.assertEqual(self.install()[0], 0)
        broken = Path(self.tmp.name) / "broken"
        shutil.copytree(SCRIPTS, broken, ignore=shutil.ignore_patterns("__pycache__", "fallback.tsv"))
        code, _, err = self.install(src=broken)
        self.assertEqual(code, 1)
        self.assertIn("missing", err)
        self.assertEqual(self.install("--check")[0], 0)

    def test_dry_run_writes_nothing(self):
        self.assertEqual(self.install("--dry-run")[0], 0)
        self.assertFalse(self.prefix.exists())


class TestGenerated(unittest.TestCase):
    def test_fallback_files_match_the_catalog(self):
        self.assertEqual(make_fallback.main(["--check"]), 0, "run scripts/make_fallback.py")

    def test_versions_agree(self):
        text = LAUNCHER.read_text()
        self.assertIn(f"NUKE_VERSION={nuke.VERSION}\n", text)
        ps1 = (SCRIPTS / "nuke.ps1").read_text(encoding="utf-8")
        self.assertIn(f"$Version = '{nuke.VERSION}'", ps1)

    def test_the_cmd_file_has_crlf_line_endings(self):
        raw = (SCRIPTS / "nuke.cmd").read_bytes()
        self.assertNotIn(b"\n", raw.replace(b"\r\n", b""))

    @unittest.skipUnless(POSIX, "file modes")
    def test_the_launcher_and_scripts_are_executable(self):
        for name in ("nuke", "nuke.py", "make_fallback.py", "install.sh"):
            self.assertTrue(os.access(SCRIPTS / name, os.X_OK), name)


if __name__ == "__main__":
    unittest.main()
