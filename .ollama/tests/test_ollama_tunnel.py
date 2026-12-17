"""Tests for ollama_tunnel.py against a fake `ssh` on PATH that keeps its master state in a file."""

from __future__ import annotations

import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "sources"))
import ollama_tunnel  # noqa: E402

# The fake master is a real `sleep` process whose pid sits in the state file, so "off" has a
# process to wait on. Flag files: "fail" (open fails), "nosock" (opens without a socket),
# "slowexit" (the master outlives the exit request briefly, like real ssh), "stuck" (it never exits),
# "nopid" (check does not report a pid).
# POSIX sh, not Python: the suite makes about 25 ssh calls, and an interpreter start costs more
# than the rest of the suite together.
FAKE_SSH = r"""#!/bin/sh
d="$FAKE_SSH_DIR"
echo "$*" >> "$d/calls"
state="$d/master"
op=""; sock=""; master=0; prev=""
for a in "$@"; do
  case "$prev" in -O) op="$a" ;; -S) sock="$a" ;; esac
  [ "$a" = "-M" ] && master=1
  prev="$a"
done
case "$op" in
  check)
    [ -f "$state" ] || exit 255
    if [ -f "$d/pid0" ]; then printf 'Master running (pid=0)\r\n' >&2
    elif [ ! -f "$d/nopid" ]; then printf 'Master running (pid=%s)\r\n' "$(cat "$state")" >&2; fi
    exit 0 ;;
  exit)
    pid=$(cat "$state"); rm -f "$state"
    if [ -f "$d/slowexit" ]; then (sleep 0.1; kill "$pid") </dev/null >/dev/null 2>&1 &
    elif [ ! -f "$d/stuck" ]; then kill "$pid"; fi
    exit 0 ;;
esac
if [ "$master" = 1 ]; then
  [ -f "$d/fail" ] && exit 255
  [ -f "$d/nosock" ] && exit 0
  sleep 30 </dev/null >/dev/null 2>&1 &
  echo "$!" > "$state"; echo "$!" >> "$d/pids"; : > "$sock"
  exit 0
fi
exit 2
"""


class TunnelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        bin_dir = Path(cls.tmp.name) / "bin"
        bin_dir.mkdir()
        ssh = bin_dir / "ssh"
        ssh.write_text(FAKE_SSH)
        ssh.chmod(0o755)
        cls.saved = {k: os.environ.get(k) for k in ("PATH", "FAKE_SSH_DIR")}
        os.environ["PATH"] = f"{bin_dir}{os.pathsep}{os.environ['PATH']}"

    @classmethod
    def tearDownClass(cls):
        for k, v in cls.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        cls.tmp.cleanup()

    def setUp(self):
        self.case = tempfile.TemporaryDirectory(dir=self.tmp.name)
        self.dir = Path(self.case.name)
        os.environ["FAKE_SSH_DIR"] = str(self.dir)
        self.cfg = self.dir / "cfg"
        self.cfg.mkdir()
        (self.cfg / "host").write_text("desk-alias\n")

    def tearDown(self):
        pids = self.dir / "pids"
        for pid in pids.read_text().split() if pids.exists() else []:
            # Only a pid that is still the fake master: an exited one may have been reused.
            comm = subprocess.run(["ps", "-p", pid, "-o", "comm="], capture_output=True, text=True).stdout
            if comm.strip().endswith("sleep"):
                with contextlib.suppress(ProcessLookupError):
                    os.kill(int(pid), 15)
        self.case.cleanup()

    def master_pid(self):
        return int((self.dir / "pids").read_text().split()[-1])

    def run_tool(self, *argv, interactive=True):
        err, out = io.StringIO(), io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
            try:
                code = ollama_tunnel.main(list(argv), interactive=interactive, config_dir=self.cfg)
            except SystemExit as e:
                code = e.code
        return code, out.getvalue(), err.getvalue()

    def calls(self):
        p = self.dir / "calls"
        return p.read_text().splitlines() if p.exists() else []

    def test_on_asks_for_the_passphrase_without_agent_or_keychain(self):
        self.assertEqual(self.run_tool("on")[0], 0)
        opener = [c for c in self.calls() if " -M " in f" {c} "]
        self.assertEqual(len(opener), 1)
        for opt in ("IdentityAgent=none", "UseKeychain=no", "AddKeysToAgent=no", "ExitOnForwardFailure=yes"):
            self.assertIn(opt, opener[0])
        self.assertTrue(opener[0].endswith(" desk-alias"))
        self.assertEqual(self.run_tool("status")[:2], (0, "on\n"))

    def test_on_without_a_terminal_is_refused_and_opens_nothing(self):
        code, _, err = self.run_tool("on", interactive=False)
        self.assertEqual(code, 3)
        self.assertIn("run `ollama_tunnel.py on` in a terminal", err)
        self.assertFalse([c for c in self.calls() if "-M" in c.split()])

    def test_on_twice_opens_once_and_off_closes(self):
        self.run_tool("on")
        code, _, err = self.run_tool("on")
        self.assertEqual(code, 0)
        self.assertIn("already on", err)
        self.assertEqual(len([c for c in self.calls() if "-M" in c.split()]), 1)
        self.assertEqual(self.run_tool("off")[0], 0)
        self.assertEqual(self.run_tool("status")[:2], (1, "off\n"))
        code, _, err = self.run_tool("off")
        self.assertEqual(code, 0)
        self.assertIn("already off", err)

    def test_off_returns_only_after_the_master_has_exited(self):
        self.run_tool("on")
        pid = self.master_pid()
        (self.dir / "slowexit").touch()
        self.assertEqual(self.run_tool("off")[0], 0)
        self.assertFalse(ollama_tunnel.alive(pid))

    def test_off_says_so_when_the_master_does_not_exit(self):
        self.run_tool("on")
        pid = self.master_pid()
        (self.dir / "stuck").touch()
        saved, ollama_tunnel.EXIT_WAIT = ollama_tunnel.EXIT_WAIT, 0.2
        try:
            code, _, err = self.run_tool("off")
        finally:
            ollama_tunnel.EXIT_WAIT = saved
        self.assertEqual(code, 1)
        self.assertIn(f"(pid {pid}) is still running after 0.2 s; stop it with `kill {pid}`", err)

    def test_off_says_so_when_ssh_reports_no_usable_pid(self):
        for flag in ("nopid", "pid0"):
            with self.subTest(flag=flag):
                self.run_tool("on")
                (self.dir / flag).touch()
                code, _, err = self.run_tool("off")
                (self.dir / flag).unlink()
                self.assertEqual(code, 1)
                self.assertIn("did not report the tunnel's pid, so its exit is unconfirmed", err)

    def test_a_failed_open_says_so_and_exits_1(self):
        (self.dir / "fail").touch()
        code, _, err = self.run_tool("on")
        self.assertEqual(code, 1)
        self.assertIn("the tunnel did not open (ssh exit 255)", err)

    def test_an_ssh_that_starts_without_its_control_socket_is_reported(self):
        (self.dir / "nosock").touch()
        code, _, err = self.run_tool("on")
        self.assertEqual(code, 1)
        self.assertIn("control socket does not answer", err)
        self.assertIn("pgrep -fl", err)

    def test_host_alias_must_be_given_and_plain(self):
        (self.cfg / "host").unlink()
        code, _, err = self.run_tool("status")
        self.assertEqual(code, 2)
        self.assertIn("no host alias", err)
        for bad in ("-oProxyCommand=touch x", "a b", "user@host", ""):
            with self.subTest(alias=bad):
                code, _, err = self.run_tool("status", "--host", bad) if bad else self.run_tool("status", "--host=")
                self.assertEqual(code, 2)
        self.assertEqual(self.calls(), [])

    def test_unknown_action_is_a_usage_error(self):
        code, _, err = self.run_tool("start")
        self.assertEqual(code, 2)
        self.assertIn("invalid choice", err)


class CliTest(unittest.TestCase):
    def test_help_and_version(self):
        tool = [sys.executable, str(HERE.parent / "sources" / "ollama_tunnel.py")]
        r = subprocess.run([*tool, "--help"], capture_output=True, text=True, timeout=20)
        self.assertEqual(r.returncode, 0)
        self.assertIn("example: ollama_tunnel.py on", r.stdout)
        r = subprocess.run([*tool, "--version"], capture_output=True, text=True, timeout=20)
        self.assertIn(ollama_tunnel.__version__, r.stdout)


if __name__ == "__main__":
    unittest.main()
