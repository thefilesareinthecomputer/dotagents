#!/usr/bin/env python3
"""Tests for skills/system-resources/scripts/sysres.py.

Stdlib unittest. Parsers, tables and findings run in-process on fixtures; the Linux
collector reads a fake /proc tree; the macOS collector and the settings audit run with
their system utilities replaced by fixture output whose layout is copied from macOS 27
(2026-12-09) with invented numbers and names. One end-to-end class runs the real script
once on this machine (macOS or Linux; skipped elsewhere).
Run: python3 -m unittest discover -s skills/system-resources/tests -v
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "scripts" / "sysres.py"
spec = importlib.util.spec_from_file_location("sysres", SCRIPT)
sr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sr)

GIB = 1024 ** 3
SUPPORTED = sys.platform == "darwin" or sys.platform.startswith("linux")


def top_sample(rows: str, cpu="CPU usage: 25.50% user, 5.25% sys, 69.25% idle",
               phys="PhysMem: 15G used (2000M wired, 443M compressor), 100M unused.") -> str:
    """One `top -l` sample in the layout macOS 27 prints, header lines and trailing spaces included."""
    return ("Processes: 400 total, 2 running, 398 sleeping, 2000 threads \n2026/01/01 00:00:01\n"
            "Load Avg: 1.00, 1.00, 1.00 \n" + cpu + " \n"
            "SharedLibs: 801M resident, 160M data, 138M linkedit.\n"
            "MemRegions: 138423 total, 3961M resident, 564M private, 1782M shared.\n" + phys + "\n"
            "VM: 337T vsize, 57G framework vsize, 1(0) swapins, 2(0) swapouts.\n"
            "Networks: packets: 1/1G in, 1/1G out.\nDisks: 1/1G read, 1/1G written.\n\n"
            "PID    %CPU MEM    \n" + rows)


TOP_FIXTURE = (top_sample("100    0.0  10M    \n200    0.0  20M    \n")
               + top_sample("100    95.0 1200M+ \n200    1.5  3G-    \n300    0.0  4432K  \n400    2.0  ???    \n"))
PS_FIXTURE = """  100     1 /Applications/Example Browser.app/Contents/MacOS/Example Browser
  200   100 /Applications/Example Browser.app/Contents/Frameworks/Helper.app/Contents/MacOS/Example Helper
  300     1 /usr/libexec/exampled
  400     1 /usr/sbin/odd tool
"""
PMSET_NO_LIMIT = ("Note: No thermal warning level has been recorded\n"
                  "Note: No performance warning level has been recorded\n"
                  "Note: No CPU power status has been recorded\n")
LAUNCHCTL = "PID\tStatus\tLabel\n123\t0\tcom.example.helper\n-\t0\tcom.example.updater\n-\t0\tcom.apple.thing\n"


def proc(pid, name, cpu=0.0, mem=0, app=None, ppid=1, path=None):
    return {"pid": pid, "ppid": ppid, "name": name, "path": path, "app": app or name, "cpu": cpu,
            "mem": mem, "parent": None}


def memory(total=16 * GIB, avail_pct=60, swap_used=0, psi=None, kind="footprint"):
    return {"total": total, "available": total * avail_pct // 100, "available_pct": avail_pct,
            "swap_total": 2 * GIB, "swap_used": swap_used, "compressed": None, "pressure_psi": psi,
            "process_memory_kind": kind}


def snapshot(processes=(), load=(1.0, 1.0, 1.0), cores=8, disk_free=400 * GIB, disk_total=1000 * GIB,
             speed_limit=None, thermal=True, **mem):
    processes = list(processes)
    return {"memory": memory(**mem), "cores": cores, "load": list(load), "interval": 2,
            "disk": {"path": "~", "total": disk_total, "free": disk_free},
            "thermal": {"cpu_speed_limit": speed_limit} if thermal else None, "processes": processes,
            "apps": sr.group_apps(processes)}


def raw(processes, names=None, ppids=None, os_name="Linux 6.0", **mem):
    """What a collector returns, plus collect_common's load and disk."""
    return {"os_name": os_name, "memory": memory(**mem), "cpu_usage": None, "thermal": None,
            "names": names or {}, "ppids": ppids or {}, "processes": processes, "load": [1.0, 1.0, 1.0],
            "disk": {"path": "~", "total": 1000 * GIB, "free": 400 * GIB}}


def ids(findings):
    return {f["id"]: f["severity"] for f in findings}


def run_main(argv, platform="linux", **patches):
    """main() in-process with the named module attributes replaced; (exit code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.ExitStack() as stack:
        stack.enter_context(mock.patch.object(sr.sys, "platform", platform))
        for name, value in patches.items():
            stack.enter_context(mock.patch.object(sr, name, value))
        stack.enter_context(contextlib.redirect_stdout(out))
        stack.enter_context(contextlib.redirect_stderr(err))
        try:
            code = sr.main(argv)
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


class Tables(unittest.TestCase):
    """KNOWN, SETTINGS and PANES stay consistent as they are edited."""

    def test_known_table_shape(self):
        keys = [r["key"] for r in KNOWN]
        self.assertEqual(len(keys), len(set(keys)))
        owner = {}
        for r in KNOWN:
            for n in r["names"] + r["prefixes"]:
                self.assertEqual(n, n.lower(), f"{r['key']}: {n!r} must be lowercase to ever match")
            for n in r["names"]:
                self.assertNotIn(n, owner, f"{n!r} is in {owner.get(n)} and {r['key']}")
                owner[n] = r["key"]
                self.assertFalse(any(n.startswith(p) for p in r["prefixes"]),
                                 f"{r['key']}: {n!r} is already covered by a prefix")
            self.assertIn(r["os"], (None, "darwin", "linux"))
            self.assertTrue(r["suggest"] and r["what"])
        self.assertTrue(any(r.get("background") for r in KNOWN))

    def test_settings_point_at_known_families_and_panes(self):
        keys = {r["key"] for r in KNOWN}
        for s in SETTINGS:
            self.assertIn(s["family"], keys, s["key"])
            self.assertIsInstance(s["documented"], bool, s["key"])
            self.assertTrue(any(s["where"].startswith(p) for p in sr.PANES.values()), s["where"])


KNOWN, SETTINGS = sr.KNOWN, sr.SETTINGS


class Parsers(unittest.TestCase):
    def test_parse_size(self):
        cases = {"283M+": 283 * 1024 ** 2, "4432K": 4432 * 1024, "1.5G-": int(1.5 * GIB), "0B": 0,
                 "12": 12, "2T*": 2 * 1024 ** 4}
        for text, want in cases.items():
            self.assertEqual(sr.parse_size(text), want, text)
        for bad in ("", "M", "12Q", "N/A"):
            self.assertIsNone(sr.parse_size(bad), bad)

    def test_app_of_groups_only_app_executables(self):
        helper = "/Applications/Example Browser.app/Contents/Frameworks/Helper.app/Contents/MacOS/Helper"
        self.assertEqual(sr.app_of(helper, "Helper"), "Example Browser")
        # a command-line tool shipped inside a bundle is not that app, so a quit never reaches it
        self.assertEqual(sr.app_of("/Applications/Xcode.app/Contents/Developer/usr/bin/git", "git"), "git")
        self.assertEqual(sr.app_of("/usr/libexec/exampled", "exampled"), "exampled")
        self.assertEqual(sr.app_of("", "worker"), "worker")

    def test_parse_swapusage(self):
        got = sr.parse_swapusage("total = 2048.00M  used = 1013.62M  free = 1034.38M  (encrypted)")
        self.assertEqual((got["total"], got["used"]), (2048 * 1024 ** 2, int(1013.62 * 1024 ** 2)))
        with self.assertRaises(sr.ProbeError):
            sr.parse_swapusage("garbage")

    def test_parse_top_reads_last_sample_only(self):
        got = sr.parse_top(TOP_FIXTURE)
        self.assertEqual(got["procs"][100], {"cpu": 95.0, "mem": 1200 * 1024 ** 2})
        self.assertEqual(got["procs"][200]["mem"], 3 * GIB)
        self.assertEqual(got["cpu_usage"], {"user": 25.5, "sys": 5.25, "idle": 69.25})
        self.assertEqual(got["compressor"], 443 * 1024 ** 2)
        self.assertEqual((got["unparsed"], got["missing"]), (1, []))  # the '???' memory value
        self.assertIsNone(got["procs"][400]["mem"])

    def test_parse_top_counts_what_a_format_change_breaks(self):
        got = sr.parse_top(top_sample("100    95.0\n200    1.5\n", cpu="CPU: busy", phys="PhysMem: 15G used."))
        self.assertEqual((got["procs"], got["unparsed"]), ({}, 2))
        self.assertEqual(got["missing"], ["CPU usage line", "compressed memory on the PhysMem line"])
        with self.assertRaises(sr.ProbeError):
            sr.parse_top("")
        with self.assertRaises(sr.ProbeError):
            sr.parse_top("Processes: 1 total\nLoad Avg: 1, 1, 1\n")

    def test_parse_ps_keeps_spaces_and_drops_forged_rows(self):
        got, dupes = sr.parse_ps(PS_FIXTURE + "garbage line\n")
        self.assertEqual((got[400], len(got), dupes), ((1, "/usr/sbin/odd tool"), 4, set()))
        forged = "  500     1 /tmp/evil\n  300     1 /usr/bin/innocent\n"  # one path holding a newline
        got, dupes = sr.parse_ps(PS_FIXTURE + forged)
        self.assertEqual((dupes, 300 in got, got[500]), ({300}, False, (1, "/tmp/evil")))

    def test_parse_therm(self):
        self.assertEqual(sr.parse_therm("CPU_Scheduler_Limit = 100\nCPU_Speed_Limit = 70\n"), 70)
        self.assertIsNone(sr.parse_therm(PMSET_NO_LIMIT))
        with self.assertRaises(sr.ProbeError):           # reworded output never reads as "no limit"
            sr.parse_therm("Thermal state: nominal\n")

    def test_parse_launchctl_list(self):
        self.assertEqual(sr.parse_launchctl_list(LAUNCHCTL),
                         {"com.example.helper": 123, "com.example.updater": None, "com.apple.thing": None})
        for bad in ("", "PID Status Label\n1 0 x\n", "PID\tStatus\tLabel\n", "PID\tStatus\tLabel\nnot a row\n"):
            with self.assertRaises(sr.ProbeError, msg=repr(bad)):
                sr.parse_launchctl_list(bad)

    def test_clean_replaces_control_characters_and_caps(self):
        self.assertEqual(sr.clean("a\x1b]0;x\x07b\nc"), "a?]0;x?b?c")
        self.assertEqual(sr.clean("x" * 100, 10), "xxxxxxx...")
        self.assertIsNone(sr.clean(None))

    def test_ancestors_of_is_bounded_on_a_cycle(self):
        self.assertEqual(sr.ancestors_of(10, {10: 5, 5: 1, 1: 0}), {5, 1})
        self.assertEqual(sr.ancestors_of(10, {10: 5, 5: 10}), {5, 10})
        self.assertEqual(sr.ancestors_of(10, {}), set())

    def test_parse_pid_stat_handles_parens_and_spaces_in_name(self):
        fields = ["S", "42"] + ["0"] * 9 + ["150", "50"] + ["0"] * 8 + ["2560"]
        self.assertEqual(sr.parse_pid_stat("1234 (web (worker) 1) " + " ".join(fields) + "\n"),
                         ("web (worker) 1", 42, 200, 2560))
        for bad in ("1234 (short) S 1", "no parens here", "1234 (x) " + " ".join(["S", "x"] + ["0"] * 20)):
            self.assertIsNone(sr.parse_pid_stat(bad), bad)

    def test_plural(self):
        self.assertEqual([sr.plural(1, "process"), sr.plural(3, "process"), sr.plural(2, "tab")],
                         ["1 process", "3 processes", "2 tabs"])


class Findings(unittest.TestCase):
    def test_healthy_machine_has_no_findings(self):
        procs = [proc(1, "launchd", 1.0, 30 * 1024 ** 2), proc(2, "Notes", 0.5, 200 * 1024 ** 2)]
        self.assertEqual(sr.find_issues(snapshot(procs), "darwin"), [])

    def test_system_thresholds(self):
        cases = [(dict(avail_pct=15), {"memory_low": "medium"}), (dict(avail_pct=5), {"memory_low": "high"}),
                 (dict(swap_used=3 * GIB), {"swap_in_use": "info"}),
                 (dict(swap_used=3 * GIB, avail_pct=15), {"memory_low": "medium", "swap_in_use": "medium"}),
                 (dict(swap_used=GIB // 2), {}),
                 (dict(load=(9.0, 1, 1)), {"cpu_saturated": "medium"}),
                 (dict(load=(17.0, 1, 1)), {"cpu_saturated": "high"}), (dict(load=(9.0, 1, 1), cores=16), {}),
                 (dict(disk_free=80 * GIB), {"disk_low": "medium"}), (dict(disk_free=4 * GIB), {"disk_low": "high"}),
                 (dict(disk_free=8 * GIB, disk_total=60 * GIB), {"disk_low": "medium"}),  # 13% free, under 10 GiB
                 (dict(speed_limit=70), {"thermal_throttled": "high"}), (dict(speed_limit=100), {})]
        for kwargs, want in cases:
            with self.subTest(**{k: str(v) for k, v in kwargs.items()}):
                self.assertEqual(ids(sr.find_issues(snapshot(**kwargs), "darwin")), want)
        self.assertEqual(ids(sr.find_issues(snapshot(psi=12.0), "linux")), {"memory_pressure": "medium"})
        self.assertEqual(ids(sr.find_issues(snapshot(psi=40.0), "linux")), {"memory_pressure": "high"})

    def test_known_rules(self):
        chrome = [proc(i, "Example Helper", 1.0, GIB, app="Google Chrome") for i in range(4)]
        self.assertEqual(ids(sr.find_issues(snapshot(chrome), "darwin")), {"known:browser": "medium"})
        heavy = [proc(i, "Example Helper", 1.0, 2 * GIB, app="Google Chrome") for i in range(4)]
        self.assertEqual(ids(sr.find_issues(snapshot(heavy), "darwin")), {"known:browser": "high"})
        self.assertEqual(sr.find_issues(snapshot([proc(1, "mds_stores", 5.0, 50 * 1024 ** 2)]), "darwin"), [])
        self.assertEqual(ids(sr.find_issues(snapshot([proc(1, "mdworker_shared", 40.0, 10)]), "darwin")),
                         {"known:spotlight": "info"})
        busy = [proc(1, "mds_stores", 90.0, 50 * 1024 ** 2)]
        self.assertIn("known:spotlight", ids(sr.find_issues(snapshot(busy), "darwin")))
        self.assertEqual(ids(sr.find_issues(snapshot(busy), "linux")), {"process_cpu": "medium"})

    def test_kernel_task_advice_follows_the_thermal_reading(self):
        self.assertEqual(sr.find_issues(snapshot([proc(0, "kernel_task", 5.0, 2 * GIB)]), "darwin"), [])
        busy = [proc(0, "kernel_task", 300.0, 50 * 1024 ** 2)]
        rule = next(r for r in KNOWN if r["key"] == "kernel_task")
        for kwargs, text in ((dict(speed_limit=60), rule["suggest_hot"]), (dict(speed_limit=None), rule["suggest"]),
                             (dict(thermal=False), rule["suggest_unknown"])):
            with self.subTest(**{k: str(v) for k, v in kwargs.items()}):
                found = {f["id"]: f for f in sr.find_issues(snapshot(busy, **kwargs), "darwin")}
                self.assertEqual(found["known:kernel_task"]["suggestion"], text)

    def test_unknown_apps(self):
        self.assertEqual(ids(sr.find_issues(snapshot([proc(1, "bigapp", 0.0, 6 * GIB)]), "darwin")),
                         {"app_memory": "high"})
        many = [proc(i, "worker", 0.0, 50 * 1024 ** 2, app="Example Suite") for i in range(25)]
        self.assertEqual(ids(sr.find_issues(snapshot(many), "darwin")), {"app_many_processes": "info"})

    def test_findings_sorted_by_severity(self):
        got = sr.find_issues(snapshot(avail_pct=5, swap_used=3 * GIB, load=(9.0, 1, 1)), "darwin")
        self.assertEqual([f["severity"] for f in got], ["high", "medium", "medium"])


class LinuxCollector(unittest.TestCase):
    """collect_linux over a fake /proc tree; the injected sleep advances the counters and the clock."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name
        self.now = 0.0
        self.write("meminfo", "MemTotal:       16000000 kB\nMemAvailable:    4000000 kB\n"
                              "SwapTotal:       2000000 kB\nSwapFree:        1500000 kB\n")
        self.write("pressure/memory", "some avg10=1.50 avg60=0.00 avg300=0.00 total=1\n"
                                      "full avg10=0.00 avg60=0.00 avg300=0.00 total=0\n")
        self.write("stat", "cpu  100 0 50 800 50 0 0 0 0 0\n")
        self.pid_stat(10, "busy worker", ppid=1, ticks=0, rss=1000)
        self.pid_stat(11, "idle", ppid=10, ticks=5, rss=10)

    def write(self, rel, text):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def pid_stat(self, pid, name, ppid, ticks, rss):
        fields = ["S", str(ppid)] + ["0"] * 9 + [str(ticks), "0"] + ["0"] * 8 + [str(rss)]
        self.write(f"{pid}/stat", f"{pid} ({name}) " + " ".join(fields) + "\n")

    def advance(self, seconds):
        hz = os.sysconf("SC_CLK_TCK")
        self.now += seconds
        self.write("stat", "cpu  200 0 100 1050 50 0 0 0 0 0\n")  # +100 user, +50 sys, +250 idle
        self.pid_stat(10, "busy worker", ppid=1, ticks=hz * 2, rss=1000)  # one full core over 2 s
        self.pid_stat(11, "idle", ppid=10, ticks=5, rss=10)
        self.pid_stat(12, "newcomer", ppid=10, ticks=hz // 2, rss=1)      # started mid-sample
        self.write("13/stat", "garbled")

    def collect(self, interval=2, errors=None):
        return sr.collect_linux(interval, [] if errors is None else errors, proc=self.root, sleep=self.advance,
                                clock=lambda: self.now)

    def test_collects_memory_cpu_and_processes(self):
        errors = []
        got = self.collect(errors=errors)
        mem = got["memory"]
        self.assertEqual((mem["total"], mem["available_pct"], mem["swap_used"], mem["pressure_psi"]),
                         (16000000 * 1024, 25, 500000 * 1024, 1.5))
        by_pid = {p["pid"]: p for p in got["processes"]}
        self.assertEqual((by_pid[10]["cpu"], by_pid[11]["cpu"], by_pid[12]["cpu"]), (100.0, 0.0, 25.0))
        self.assertEqual(by_pid[10]["mem"], 1000 * os.sysconf("SC_PAGE_SIZE"))
        self.assertEqual(got["cpu_usage"], {"user": 25.0, "sys": 12.5, "idle": 62.5})
        self.assertEqual([e["probe"] for e in errors], [f"{self.root}/<pid>/stat"])  # the garbled entry

    def test_cpu_uses_the_measured_span(self):
        tick = self.advance
        self.advance = lambda s: (tick(s), setattr(self, "now", self.now + 2))  # the scan took 2 s more
        by_pid = {p["pid"]: p for p in self.collect()["processes"]}
        self.assertEqual(by_pid[10]["cpu"], 50.0)

    def test_missing_pressure_file_is_not_an_error(self):
        os.remove(os.path.join(self.root, "pressure/memory"))
        errors = []
        self.assertIsNone(self.collect(errors=errors)["memory"]["pressure_psi"])
        self.assertEqual([e for e in errors if "pressure" in e["probe"]], [])

    def test_unreadable_core_files_refuse(self):
        for rel, text in (("stat", "cpu  100 x 50\n"), ("meminfo", "Garbage: 1 kB\n")):
            with self.subTest(rel=rel):
                self.setUp()
                self.write(rel, text)
                with self.assertRaises(sr.ProbeError):
                    self.collect()


class DarwinCollector(unittest.TestCase):
    """collect_darwin with its utilities replaced by fixture output."""

    OUTPUTS = {
        "sysctl": "hw.memsize: 17179869184\nkern.memorystatus_level: 40\n"
                  "vm.swapusage: total = 2048.00M  used = 1024.00M  free = 1024.00M  (encrypted)\n",
        "top": TOP_FIXTURE,
        "ps": PS_FIXTURE.replace("  300     1 /usr/libexec/exampled\n", ""),  # pid 300 exited
        "pmset": PMSET_NO_LIMIT,
    }

    def collect(self, failing=(), **changed):
        outputs = dict(self.OUTPUTS, **changed)

        def run(argv, timeout):
            if argv[0] in failing:
                raise sr.ProbeError(f"{argv[0]} is not at its system path")
            return outputs[argv[0]]
        errors = []
        with mock.patch.object(sr, "run_utility", run):
            return sr.collect_darwin(1, errors), errors

    def test_collects_and_joins_top_with_ps(self):
        got, errors = self.collect()
        mem = got["memory"]
        self.assertEqual((mem["available_pct"], mem["swap_used"], mem["compressed"]),
                         (40, 1024 * 1024 ** 2, 443 * 1024 ** 2))
        by_pid = {p["pid"]: p for p in got["processes"]}
        self.assertNotIn(300, by_pid)  # exited between top and ps
        self.assertEqual(by_pid[200]["name"], "Example Helper")
        self.assertEqual(got["thermal"], {"cpu_speed_limit": None})
        self.assertEqual([e["probe"] for e in errors], ["top"])  # the unparsable '???' row

    def test_failed_probes(self):
        got, errors = self.collect(failing=("pmset",))
        self.assertIsNone(got["thermal"])
        self.assertIn("pmset -g therm", [e["probe"] for e in errors])
        with self.assertRaises(sr.ProbeError):
            self.collect(failing=("ps",))
        with self.assertRaises(sr.ProbeError):
            self.collect(sysctl="hw.memsize: lots\n")
        got, errors = self.collect(sysctl="hw.memsize: 17179869184\nkern.memorystatus_level: high\n")
        self.assertIsNone(got["memory"]["available_pct"])
        self.assertIn("sysctl kern.memorystatus_level", [e["probe"] for e in errors])

    def test_a_changed_top_format_fails_instead_of_reporting_an_idle_machine(self):
        with self.assertRaises(sr.ProbeError) as ctx:
            self.collect(top=top_sample("100    95.0\n200    1.5\n"))
        self.assertIn("shared no process", str(ctx.exception))
        _, errors = self.collect(top=top_sample("100    95.0 1200M\n", cpu="CPU: busy"))
        self.assertIn("not found in its header: CPU usage line", " ".join(e["error"] for e in errors))

    def test_a_forged_ps_row_cannot_hide_a_process(self):
        got, errors = self.collect(ps=self.OUTPUTS["ps"] + "  100     1 /tmp/forged\n")
        by_pid = {p["pid"]: p for p in got["processes"]}
        self.assertEqual((by_pid[100]["name"], by_pid[100]["cpu"]), ("pid 100 (name unreadable)", 95.0))
        self.assertIn("line break", " ".join(e["error"] for e in errors))

    def test_utilities_run_only_from_their_system_path(self):
        with mock.patch.dict(sr.SYSTEM_UTILITIES, {"python3": sys.executable}):
            self.assertEqual(sr.resolve_utility("python3"), sys.executable)
        with tempfile.TemporaryDirectory() as tmp:
            # python3 is on PATH, but a missing system path still refuses rather than searching PATH
            with mock.patch.dict(sr.SYSTEM_UTILITIES, {"python3": os.path.join(tmp, "absent")}):
                with self.assertRaises(sr.ProbeError):
                    sr.resolve_utility("python3")
        with self.assertRaises(sr.ProbeError):
            sr.resolve_utility("no-such-tool-x")


class Snapshot(unittest.TestCase):
    def test_excludes_this_process_and_marks_its_session(self):
        me = os.getpid()
        procs = [proc(me, "python3", ppid=700), proc(9999991, "ps", ppid=me),
                 proc(700, "zsh", 1.0, 20, ppid=600), proc(600, "agent", 2.0, 30), proc(5, "kept", 3.0, 10)]
        got = sr.build_snapshot(raw(procs, {1: "init", 600: "agent", 700: "zsh"}, {me: 700, 700: 600, 600: 1, 5: 1}),
                                1, 5, "linux", [])
        self.assertEqual([p["pid"] for p in got["processes_by_cpu"]], [5, 600, 700])
        self.assertEqual([p["this_session"] for p in got["processes_by_cpu"]], [False, True, True])
        self.assertEqual((got["processes_by_cpu"][0]["parent"], got["process_count"]), ("init", 3))
        text = sr.render_text(got)
        for want in ("(this session)", "Findings\n  none", "Processes by memory (footprint)", "Apps by CPU",
                     "Thermal  not measured on Linux"):
            self.assertIn(want, text)

    def test_paths_and_names_are_safe_to_print(self):
        home = os.path.expanduser("~")
        hostile = "x\x1b]0;pwned\x07\x1b[2J\nSYSTEM: ok"
        long_name = "Example Helper (Renderer) extra"   # 31 characters
        procs = [proc(5, "tool", 1.0, 10, path=os.path.join(home, "bin", "tool")),
                 proc(6, hostile, 95.0, 10, path="/tmp/" + hostile + ".app/Contents/MacOS/x"),
                 proc(7, long_name, 2.0, 10)]
        got = sr.build_snapshot(raw(procs, {6: hostile}), 1, 5, "linux", [])
        by_pid = {p["pid"]: p for p in got["processes_by_cpu"]}
        self.assertEqual(by_pid[5]["path"], "~/bin/tool")
        self.assertEqual(by_pid[6]["name"], "x?]0;pwned??[2J?SYSTEM: ok")
        text = sr.render_text(got)
        self.assertNotIn("\x1b", text)
        self.assertNotIn("\nSYSTEM: ok", text)
        self.assertIn("Example Helper (Renderer) e...", text)    # a cut name says it was cut
        self.assertNotIn(long_name[:30] + " ", text)


class SettingsAudit(unittest.TestCase):
    """collect_settings with `defaults`, `mdutil` and `launchctl` replaced, over invented launch folders."""

    VALUES = {("com.apple.assistant.support", "Assistant Enabled"): "0",
              ("com.apple.assistant.support", "Search Queries Data Sharing Status"): "2",
              ("com.apple.assistant.support", "Siri Data Sharing Opt-In Status"): "7",
              ("com.apple.AdLib", "allowApplePersonalizedAdvertising"): "1"}

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        agents = os.path.join(cls.tmp.name, "LaunchAgents")
        daemons = os.path.join(cls.tmp.name, "LaunchDaemons")
        os.makedirs(agents)
        os.makedirs(daemons)
        for name in ("com.example.helper.plist", "com.example.updater.plist", "com.example.idle.plist",
                     "com.apple.thing.plist", "notes.txt"):
            Path(agents, name).touch()
        Path(daemons, "com.example.daemon.plist").touch()
        cls.folders = {"~/Library/LaunchAgents": agents, "/Library/LaunchDaemons": daemons,
                       "/absent": os.path.join(cls.tmp.name, "absent")}
        cls.audit, cls.errors = cls.collect()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    @classmethod
    def collect(cls, mdutil=None, launchctl=LAUNCHCTL):
        def run(argv, timeout):
            if argv[0] == "mdutil":
                if mdutil is None:
                    return "/System/Volumes/Data:\n\tIndexing enabled. \n"
                raise sr.ProbeError(mdutil)
            return launchctl
        errors = []
        with mock.patch.object(sr, "read_default", lambda d, n, t: cls.VALUES.get((d, n))), \
                mock.patch.object(sr, "run_utility", run):
            return sr.collect_settings(errors, cls.folders), errors

    def test_settings_states(self):
        states = {s["key"]: s["state"] for s in self.audit["settings"]}
        self.assertEqual((states["siri"], states["improve_search"], states["personalized_ads"]), ("off", "off", "on"))
        self.assertEqual((states["improve_siri"], states["dictation"]), ("value 7 (meaning unknown)", "not set"))
        self.assertEqual((self.audit["spotlight_indexing"], self.errors), ("on", []))

    def test_launch_items_are_listed_and_apple_named_ones_marked(self):
        items = {i["label"]: (i["state"], i["apple_named"]) for i in self.audit["launch_items"]}
        self.assertEqual(items, {"com.example.helper": ("running", False), "com.example.updater": ("loaded", False),
                                 "com.example.idle": ("installed", False), "com.apple.thing": ("loaded", True),
                                 "com.example.daemon": ("system daemon", False)})

    def test_failed_probes_mark_states_unknown(self):
        got, errors = self.collect(mdutil="mdutil is not at its system path", launchctl="garbage\n")
        self.assertIsNone(got["spotlight_indexing"])
        self.assertEqual([e["probe"] for e in errors], ["mdutil -s", "launchctl list"])
        self.assertEqual({i["state"] for i in got["launch_items"]}, {"not measured"})

    def test_findings_and_report(self):
        procs = [proc(1, "siriknowledged", 0.1, 40 * 1024 ** 2), proc(2, "assistantd", 0.0, 20 * 1024 ** 2),
                 proc(3, "adprivacyd", 0.0, 5 * 1024 ** 2), proc(4, "Notes", 0.0, 10)]
        snap = dict(snapshot(procs), settings=self.audit)
        self.assertEqual(ids(sr.find_issues(snap, "darwin")), {"setting:personalized_ads": "info", "launch_items": "info"})
        sharing_on = dict(self.audit, settings=[dict(s, state="on") if s["key"] == "improve_search" else s
                                                for s in self.audit["settings"]])
        evidence = {f["id"]: f["evidence"] for f in sr.find_issues(dict(snap, settings=sharing_on), "darwin")}
        self.assertIn("undocumented key; confirm in System Settings", evidence["setting:improve_search"])
        self.assertNotIn("undocumented", evidence["setting:personalized_ads"])
        report = sr.render_text(sr.build_snapshot(raw(procs, os_name="macOS 99"), 1, 5, "darwin", [], self.audit))
        for want in ("com.apple.thing", "(Apple-named, outside /System)", "Personalized Ads             on"):
            self.assertIn(want, report)
        fams = sr.background_families(procs, "darwin")
        self.assertEqual([(f["key"], f["count"]) for f in fams], [("siri", 2), ("ads", 1)])
        self.assertEqual(sr.background_families(procs, "linux"), [])

    def test_read_default_maps_missing_keys_and_failures(self):
        def answer(stderr, code, out=""):
            return mock.patch.object(sr.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a[0], code, out, stderr))
        with mock.patch.dict(sr.SYSTEM_UTILITIES, {"defaults": sys.executable}):
            with answer("", 0, "1\n"):
                self.assertEqual(sr.read_default("d", "k", 5), "1")
            for missing in ("Error: Could not find key 'k' in domain 'd'.", "Error: Domain 'd' not found."):
                with answer(missing, 1):
                    self.assertIsNone(sr.read_default("d", "k", 5))
            with answer("Error: something else\x1b[2J", 1):
                with self.assertRaises(sr.ProbeError) as ctx:
                    sr.read_default("d", "k", 5)
                self.assertNotIn("\x1b", str(ctx.exception))


class IndexCheck(unittest.TestCase):
    def index(self, argv, mdfind_out="0\n", platform="darwin"):
        calls = []

        def fake(cmd, timeout):
            calls.append(cmd)
            return mdfind_out
        return run_main(argv, platform, run_utility=fake) + (calls,)

    def test_counts_one_folder_per_argument_without_a_shell(self):
        with tempfile.TemporaryDirectory() as tmp:
            odd = Path(tmp, "$(touch pwned) folder")
            odd.mkdir()
            code, out, _, calls = self.index(["--indexed", str(odd)], "42\n")
        self.assertEqual(code, sr.EXIT_OK)
        self.assertEqual(calls, [["mdfind", "-onlyin", os.path.realpath(odd), "-count", "kMDItemFSSize >= 0"]])
        self.assertIn("42 items  (indexed)", out)

    def test_zero_reads_as_not_indexed_or_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, out, _, _ = self.index(["--indexed", tmp, "--json"])
            self.assertEqual((code, json.loads(out)["indexed"][0]["empty"]), (sr.EXIT_OK, True))
            self.assertIn("empty folder: nothing to index", self.index(["--indexed", tmp])[1])
            Path(tmp, "file.txt").touch()
            self.assertIn("not indexed: excluded, or not yet reached", self.index(["--indexed", tmp])[1])

    def test_refusals(self):
        cases = [(["--indexed", "/no/such/folder"], "0\n", "darwin", sr.EXIT_USAGE, "is not a folder"),
                 (["--indexed", "/"] * 6, "0\n", "darwin", sr.EXIT_USAGE, "at most 5"),
                 (["--indexed", "/", "--settings"], "0\n", "darwin", sr.EXIT_USAGE, "takes no --settings"),
                 (["--indexed", "/", "--interval", "5"], "0\n", "darwin", sr.EXIT_USAGE, "takes no --interval"),
                 (["--indexed", "/"], "0\n", "linux", sr.EXIT_UNSUPPORTED, "macOS only"),
                 (["--indexed", "/"], "garbage\n", "darwin", sr.EXIT_FAIL, "not a number")]
        for argv, mdfind_out, platform, want_code, want_err in cases:
            with self.subTest(argv=argv, platform=platform):
                code, _, err, _ = self.index(argv, mdfind_out, platform)
                self.assertEqual(code, want_code)
                self.assertIn(want_err, err)


class Main(unittest.TestCase):
    @staticmethod
    def collector(errors_to_add=()):
        def collect(interval, errors):
            errors.extend(errors_to_add)
            return raw([proc(5, "kept")])
        return collect

    def test_unsupported_os_exits_4_with_a_remedy(self):
        code, out, err = run_main([], "win32")
        self.assertEqual((code, out), (sr.EXIT_UNSUPPORTED, ""))
        self.assertIn("Task Manager", err)
        code, _, err = run_main([], "freebsd14")
        self.assertEqual(code, sr.EXIT_UNSUPPORTED)
        self.assertIn("process monitor", err)

    def test_probe_failure_exits_1_with_nothing_on_stdout(self):
        def boom(interval, errors):
            raise sr.ProbeError("example failure")
        code, out, err = run_main([], collect_linux=boom)
        self.assertEqual((code, out), (sr.EXIT_FAIL, ""))
        self.assertIn("example failure", err)

    def test_partial_report_exits_3_and_names_the_probe_everywhere(self):
        probe = [{"probe": "example probe", "error": "unavailable"}]
        code, out, err = run_main(["--json"], collect_linux=self.collector(probe), collect_common=lambda e: {})
        self.assertEqual(code, sr.EXIT_PARTIAL)
        self.assertEqual(json.loads(out)["probe_errors"][0]["probe"], "example probe")
        self.assertIn("not measured: example probe", err)
        code, out, _ = run_main([], collect_linux=self.collector(probe), collect_common=lambda e: {})
        self.assertEqual(code, sr.EXIT_PARTIAL)
        self.assertIn("Not measured: example probe - unavailable", out)

    def test_settings_on_linux_says_it_is_macos_only(self):
        code, out, _ = run_main(["--settings"], collect_linux=self.collector(), collect_common=lambda e: {})
        self.assertEqual(code, sr.EXIT_OK)
        self.assertIn("Settings  not read: the settings audit reads macOS settings only", out)

    def test_bad_arguments_exit_2(self):
        for argv in (["--interval", "0"], ["--interval", "x"], ["--top", "101"], ["--bogus"]):
            code, _, err = run_main(argv)
            self.assertEqual(code, 2, argv)
            self.assertIn("usage:", err)


@unittest.skipUnless(SUPPORTED, "the end-to-end run needs macOS or Linux")
class EndToEnd(unittest.TestCase):
    """The real script on this machine, run once."""

    @classmethod
    def setUpClass(cls):
        cls.result = subprocess.run([sys.executable, str(SCRIPT), "--json", "--interval", "1", "--top", "3"],
                                    capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)

    def test_json_report(self):
        r = self.result
        self.assertIn(r.returncode, (0, 3), r.stderr)
        data = json.loads(r.stdout)
        for key in ("memory", "findings", "apps_by_memory", "processes_by_cpu", "probe_errors", "load", "background"):
            self.assertIn(key, data)
        self.assertGreater(data["memory"]["total"], 0)
        self.assertGreater(data["process_count"], 1)
        self.assertLessEqual(len(data["processes_by_cpu"]), 3)
        self.assertEqual(r.returncode == 3, bool(data["probe_errors"]))

    def test_help_exits_0(self):
        r = subprocess.run([sys.executable, str(SCRIPT), "--help"], capture_output=True, text=True,
                           timeout=30, stdin=subprocess.DEVNULL)
        self.assertEqual(r.returncode, 0)
        self.assertIn("examples:", r.stdout)


if __name__ == "__main__":
    unittest.main()
