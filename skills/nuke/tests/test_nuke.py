"""nuke tests (POSIX only, like nuke). The integration cases start their own throwaway processes and run nuke with a
catalog that matches only a random token in those processes' command lines, so no real
process on the machine is ever signaled."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
NUKE = SCRIPTS / "nuke.py"
sys.path.insert(0, str(SCRIPTS))
import nuke  # noqa: E402

CAT = nuke.load_catalog(nuke.DEFAULT_CATALOG)
UID = getattr(os, "getuid", lambda: 0)()


def proc(pid, ppid, args, exe="", uid=None, stat="S"):
    return nuke.Proc(pid, ppid, UID if uid is None else uid, stat, "01:00", 1024, args, exe)


class TestClassify(unittest.TestCase):
    def test_executable_app_and_interpreter_matches(self):
        self.assertEqual(nuke.classify(proc(10, 1, "claude", "claude"), CAT)[0], "claude-code")
        self.assertEqual(nuke.classify(proc(11, 1, "/x/ollama serve", "/x/ollama"), CAT)[0], "ollama")
        app = "/Applications/Ollama.app/Contents/MacOS/Ollama"
        self.assertEqual(nuke.classify(proc(12, 1, app, app), CAT)[0], "ollama")
        self.assertEqual(nuke.classify(proc(13, 1, "/usr/bin/llama-server -m x", "/usr/bin/llama-server"), CAT)[0],
                         "llama.cpp")
        node = proc(14, 1, "node /opt/lib/node_modules/@openai/codex/bin/codex.js", "node")
        self.assertEqual(nuke.classify(node, CAT)[0], "codex")
        py = proc(15, 1, "python3 -m mlx_lm.server --model x", "/opt/py/bin/python3")
        self.assertEqual(nuke.classify(py, CAT)[0], "mlx")

    def test_a_command_line_counts_only_for_an_interpreter(self):
        # an editor or grep naming a tool is not that tool
        self.assertIsNone(nuke.classify(proc(20, 1, "grep ollama", "/usr/bin/grep"), CAT))
        self.assertIsNone(nuke.classify(proc(21, 1, "vim codex.md", "/usr/bin/vim"), CAT))
        # a system service whose name holds a tool name is not that tool
        svc = "/System/Library/X/CursorUIViewService.xpc/Contents/MacOS/CursorUIViewService"
        self.assertIsNone(nuke.classify(proc(22, 1, svc, svc), CAT))

    def test_arguments_naming_a_tool_do_not_make_a_process_that_tool(self):
        cases = [
            ("vim /tmp/Cursor.app/notes.txt", "/usr/bin/vim"),
            ("codesign --verify /Applications/Claude.app/Contents/MacOS/Claude", "/usr/bin/codesign"),
            ('zsh -c grep -r /Ollama.app/ .', "/bin/zsh"),
            ("python3 manage.py import --source litellm", "/opt/py/bin/python3"),
            ("python3 /home/u/dev/raider/app.py", "/opt/py/bin/python3"),
            ("node eslint.js --rule aider", "/opt/node/bin/node"),
            ("python3 -c import ollama", "/opt/py/bin/python3"),
        ]
        for args, exe in cases:
            self.assertIsNone(nuke.classify(proc(30, 1, args, exe), CAT), args)

    def test_an_app_path_with_spaces_still_matches(self):
        exe = "/Applications/LM Studio.app/Contents/MacOS/LM Studio"
        self.assertEqual(nuke.classify(proc(31, 1, exe + " --type=renderer", exe), CAT)[0], "lm-studio")
        self.assertEqual(nuke.classify(proc(32, 1, exe + " --flag", ""), CAT)[0], "lm-studio")

    def test_a_catalog_pattern_too_short_to_be_safe_is_refused(self):
        bad = dict(CAT, entries=[{"name": "x", "kind": "agent", "args": [""]}])
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "c.json"
            p.write_text(json.dumps(bad))
            with self.assertRaises(nuke.UsageError):
                nuke.load_catalog(p)


class TestPlan(unittest.TestCase):
    def setUp(self):
        me = os.getpid()
        self.procs = {
            900001: proc(900001, 1, "claude", "claude"),           # a session
            900002: proc(900002, 900001, "node mcp-server.js", "node"),
            900003: proc(900003, 900002, "bash -c x", "bash"),
            900010: proc(900010, 1, "ollama serve", "ollama"),
            900011: proc(900011, 900010, "ollama runner", "ollama"),  # nested match folds under its root
            900020: proc(900020, 1, "claude", "claude"),           # the session running nuke
            900021: proc(900021, 900020, "zsh", "zsh"),
            me: proc(me, 900021, "python3 nuke.py", "python3"),
            900030: proc(900030, 1, "codex", "codex", uid=UID + 1),  # another user's
        }
        self.roots = nuke.discover(self.procs, CAT, scan_files=False)

    def test_roots_fold_nested_matches(self):
        self.assertEqual([t.pid for t in self.roots], [900001, 900010, 900020, 900030])

    def test_everything_goes_with_its_subtree_and_the_caller_goes_last(self):
        plan = nuke.build_plan(self.procs, self.roots)
        self.assertTrue({900001, 900002, 900003, 900010, 900011, 900020, 900021} <= set(plan.targets))
        self.assertNotIn(os.getpid(), plan.targets)
        self.assertEqual(plan.caller_chain, [900021, 900020])
        if UID != 0:
            self.assertEqual([t.pid for t in plan.not_permitted], [900030])

    def test_spare_caller_keeps_the_calling_session(self):
        plan = nuke.build_plan(self.procs, self.roots, spare_caller=True)
        self.assertNotIn(900020, plan.targets)
        self.assertNotIn(900021, plan.targets)
        self.assertIn(900001, plan.targets)
        self.assertEqual(plan.caller_chain, [])

    def test_spare_and_only(self):
        plan = nuke.build_plan(self.procs, self.roots, spare={900001})
        self.assertFalse({900001, 900002, 900003} & set(plan.targets))
        plan = nuke.build_plan(self.procs, self.roots, only={900010})
        self.assertEqual(set(plan.targets), {900010, 900011})

    def test_selection_by_name_pid_and_index(self):
        self.assertEqual(nuke.resolve(["ollama"], self.roots, CAT), {900010})
        self.assertEqual(nuke.resolve(["claude-code"], self.roots, CAT), {900001, 900020})
        self.assertEqual(nuke.resolve(["2"], self.roots, CAT, by_index=True), {900010})
        self.assertEqual(nuke.resolve(["1, 2"], self.roots, CAT, by_index=True), {900001, 900010})
        with self.assertRaises(nuke.UsageError):
            nuke.resolve(["not-a-tool"], self.roots, CAT)
        with self.assertRaises(nuke.UsageError):
            nuke.resolve(["9"], self.roots, CAT, by_index=True)
        with self.assertRaises(nuke.UsageError):
            nuke.resolve(["900002"], self.roots, CAT, listed_only=True)


class TestHelpers(unittest.TestCase):
    def test_persistence_diff(self):
        before = {"a": "1:1", "b": "2:2"}
        after = {"a": "1:1", "b": "3:3", "c": "4:4"}
        self.assertEqual(nuke.diff_state(before, after),
                         [{"path": "b", "change": "modified"}, {"path": "c", "change": "added"}])

    def test_connections_and_writes_are_read_from_lsof_fields(self):
        sample = ("p4321\nf7\nau\nn10.0.0.2:50000->203.0.113.9:443\n"
                  "f8\nau\nn127.0.0.1:50001->127.0.0.1:11434\n"
                  "f9\naw\nn/tmp/drop.bin\nf10\nar\nn/etc/hosts\nf11\naw\nn/dev/null\n")
        real = nuke.run
        nuke.run = lambda argv, timeout=0: sample
        old_which = nuke.shutil.which
        nuke.shutil.which = lambda name: "/usr/sbin/lsof"
        try:
            self.assertEqual(nuke.remote_connections([4321]), {(4321, "203.0.113.9:443")})
            self.assertEqual(nuke.write_handles([4321]), {(4321, "/tmp/drop.bin")})
        finally:
            nuke.run = real
            nuke.shutil.which = old_which

    def test_an_unload_reports_the_bootstrap_restore(self):
        real = nuke.run
        nuke.run = lambda argv, timeout=0: ("\tpath = /Users/u/Library/LaunchAgents/x.plist\n"
                                            if "print" in argv else "")
        try:
            rec = nuke.unload_job("com.example.x")
        finally:
            nuke.run = real
        if UID != 0:
            self.assertIn("launchctl bootstrap gui/", rec["restore"])
            self.assertIn("x.plist", rec["restore"])

    def test_doctor_flags_a_stale_catalog(self):
        cat = dict(CAT, last_updated="2020-01-01")
        code, rep = nuke.doctor(cat, Path("x"))
        self.assertEqual(code, nuke.EXIT_FAIL)
        self.assertTrue(rep["stale"])


@unittest.skipIf(os.name == "nt", "nuke is POSIX-only")
class CLI(unittest.TestCase):
    """Real runs against throwaway processes only."""

    def setUp(self):
        self.token = "nuke-test-" + uuid.uuid4().hex[:12]
        self.tmp = tempfile.TemporaryDirectory()
        cat = {"last_updated": CAT["last_updated"], "review_after_days": 30,
               "interpreters": [os.path.basename(sys.executable), "python3", "Python", "python"],
               "interpreter_prefixes": ["python3."], "model_file_suffixes": [],
               "entries": [{"name": "dummy", "kind": "agent", "args": [self.token]}]}
        self.catalog = Path(self.tmp.name) / "catalog.json"
        self.catalog.write_text(json.dumps(cat))
        self.started: list[subprocess.Popen] = []

    def tearDown(self):
        for p in self.started:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            p.wait(timeout=5)
        self.tmp.cleanup()

    def dummy(self, code="import time; time.sleep(60)"):
        # the catalog matches the script an interpreter runs, so the token is the script's name
        script = Path(self.tmp.name) / f"{self.token}-{len(self.started)}.py"
        script.write_text(code + "\n")
        p = subprocess.Popen([sys.executable, str(script)], start_new_session=True)
        self.started.append(p)
        time.sleep(0.3)
        return p

    def nuke(self, *args):
        p = subprocess.run([sys.executable, str(NUKE), *args, "--catalog", str(self.catalog), "--no-unload",
                            "--no-file-scan"], capture_output=True, text=True, timeout=60)
        return p.returncode, p.stdout, p.stderr

    def gone(self, pid):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        out = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout
        return out.strip().startswith("Z") or not out.strip()

    def test_help_version_and_usage_errors(self):
        self.assertEqual(self.nuke("help")[0], 0)
        self.assertEqual(self.nuke("--help")[0], 0)
        self.assertEqual(self.nuke("--version")[0], 0)
        self.assertEqual(self.nuke("--bogus")[0], 2)
        self.assertEqual(self.nuke("except")[0], 2)
        self.assertEqual(self.nuke("list", "x")[0], 2)

    def test_list_and_dry_run_signal_nothing(self):
        d = self.dummy()
        code, out, _ = self.nuke("list", "--json")
        self.assertEqual(code, 0)
        self.assertEqual([p["pid"] for p in json.loads(out)["processes"]], [d.pid])
        code, out, _ = self.nuke("--dry-run", "--json")
        self.assertEqual([t["pid"] for t in json.loads(out)["targets"]], [d.pid])
        self.assertIsNone(d.poll())

    def test_terminate_stops_the_process(self):
        d = self.dummy()
        code, out, err = self.nuke("--json", "--grace", "1")
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["targets"][0]["result"], "stopped")
        d.wait(timeout=5)

    def test_a_child_spawned_during_shutdown_is_killed_and_flagged(self):
        code = ("import signal, subprocess, sys, time\n"
                "def h(*a):\n"
                "    subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
                "signal.signal(signal.SIGTERM, h)\n"
                "time.sleep(60)\n")
        d = self.dummy(code)
        rc, out, err = self.nuke("--json", "--grace", "2")
        self.assertEqual(rc, nuke.EXIT_FLAGGED, err)
        rep = json.loads(out)
        self.assertTrue(rep["spawned_during_shutdown"], rep)
        d.wait(timeout=5)
        for s in rep["spawned_during_shutdown"]:
            self.assertTrue(self.gone(s["pid"]), s)

    def test_freeze_kills_without_grace(self):
        d = self.dummy("import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(60)")
        rc, out, err = self.nuke("--freeze", "--json")
        self.assertEqual(rc, 0, err)
        self.assertEqual(json.loads(out)["mode"], "freeze")
        d.wait(timeout=5)

    def test_a_spared_process_keeps_its_new_children(self):
        # the spared parent starts catalog-matching children during the run; they are its own
        child = Path(self.tmp.name) / f"{self.token}-child.py"
        child.write_text("import time; time.sleep(1)\n")
        keep = self.dummy("import subprocess, sys, time\n"
                          "for _ in range(40):\n"
                          f"    subprocess.Popen([sys.executable, {str(child)!r}])\n"
                          "    time.sleep(0.15)\n")
        drop = self.dummy()
        rc, out, err = self.nuke("except", str(keep.pid), "--json", "--grace", "1")
        rep = json.loads(out)
        self.assertEqual(rep["respawned"], [], rep)
        self.assertEqual(rep["spawned_during_shutdown"], [], rep)
        self.assertEqual(rc, 0, err)
        drop.wait(timeout=5)
        self.assertIsNone(keep.poll())

    def test_a_reused_pid_is_not_signaled(self):
        d = self.dummy()
        t = nuke.Target(d.pid, "dummy", "agent", "test", d.pid, "x", 0, "0", ident="some other program")
        plan = nuke.Plan(roots=[t], targets={d.pid: t})
        rep = nuke.execute(plan, nuke.load_catalog(self.catalog), freeze=False, grace=0.2, unload=False)
        self.assertEqual(t.result, "changed")
        self.assertIsNone(d.poll())
        self.assertEqual(rep.code(), 0)

    def test_an_unreadable_process_table_fails_closed(self):
        d = self.dummy()
        procs = nuke.snapshot()
        t = nuke.target_for(procs[d.pid], "dummy", "agent", "test", d.pid)
        plan = nuke.Plan(roots=[t], targets={d.pid: t})
        real = nuke.snapshot
        nuke.snapshot = lambda: None
        try:
            rep = nuke.execute(plan, nuke.load_catalog(self.catalog), freeze=False, grace=0.2, unload=False)
        finally:
            nuke.snapshot = real
        self.assertEqual(t.result, "unverified")
        self.assertEqual(rep.code(), nuke.EXIT_FAIL)
        self.assertTrue(rep.unchecked)

    def test_without_a_terminal_the_caller_is_never_stopped_by_default(self):
        me = os.getpid()
        fake = {900020: proc(900020, 1, "claude", "claude"), 900021: proc(900021, 900020, "zsh", "zsh"),
                me: proc(me, 900021, "python3 nuke.py", "python3")}
        real = nuke.snapshot
        nuke.snapshot = lambda: dict(fake)
        try:
            args = ["--dry-run", "--no-file-scan", "--no-input"]
            with open(os.devnull) as devnull:
                saved, sys.stdin = sys.stdin, devnull
                try:
                    self.assertEqual(nuke.main(args), nuke.EXIT_USAGE)
                    self.assertEqual(nuke.main(args + ["--spare-caller"]), nuke.EXIT_OK)
                    self.assertEqual(nuke.main(args + ["--include-caller"]), nuke.EXIT_OK)
                finally:
                    sys.stdin = saved
        finally:
            nuke.snapshot = real

    def test_spare_keeps_one_up(self):
        keep, drop = self.dummy(), self.dummy()
        rc, out, err = self.nuke("except", str(keep.pid), "--json", "--grace", "1")
        self.assertEqual(rc, 0, err)
        drop.wait(timeout=5)
        self.assertIsNone(keep.poll())
        self.assertEqual([t["pid"] for t in json.loads(out)["spared"]], [keep.pid])


if __name__ == "__main__":
    unittest.main()
