#!/usr/bin/env python3
"""Tests for the daily_scan_check.py SessionStart hook.
Target: the repo's hooks/daily_scan_check.py, staged as a station holds it (tests/hook_stage.py), by
default; HOOK_UNDER_TEST points the run at a station copy such as ~/.claude/hooks/daily_scan_check.py.
Run: python3 tests/station-hooks/test-daily-scan-check.py   (or via unittest discover)

Contract: exit 0 on every path. Asks `local-security signatures scan --check` (a fake here, named with --bin):
silent when today's scan ran; when it has not, starts `signatures scan --update` under the process guard and
says nothing, unless memory is short (no start, said once a day) or a scan it started today ended without a
result (said once, started again, at most twice a day); the cleaned "ran today but did not finish whole" line
once a day on exit 3; a systemMessage naming the failure when the check itself could not run, so a failed check
never reads as a scan. Nothing reaches the agent's context.
"""

import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hook_stage import hook as stage_hook  # noqa: E402

TARGET = Path(os.environ.get("HOOK_UNDER_TEST") or stage_hook("daily_scan_check.py"))
ROOMY = {"MEMGATE_PRESSURE_LEVEL": "1", "MEMGATE_FREE_PCT": "80", "MEMGATE_SWAP_MB": "0"}   # the gate's own overrides
NOT_YET = "echo 'signatures scan: not yet today'; exit 1"


class TestDailyScanCheck(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="dsc-test-"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def fake(self, name, body):
        path = self.tmp / name
        path.write_text("#!/bin/bash\n" + body + "\n")
        path.chmod(0o755)
        return path

    def scanner(self, name):
        """A fake that answers "not yet today" to --check and, started as the scan, appends its arguments to a
        file, one line per start. Returns the fake and that file."""
        starts = self.tmp / f"{name}-starts.txt"
        return self.fake(name, f'if [ "$*" = "signatures scan --check" ]; then {NOT_YET}; fi\n'
                               f'echo "$*" >> "{starts}"; echo "scan stderr line" >&2; exit 4'), starts

    def run_hook(self, binary, *extra, target=None, state="state", env=None, cwd=None):
        full = {**os.environ, **ROOMY, "XDG_STATE_HOME": str(self.tmp / state), **(env or {})}
        full.pop("CLAUDE_HOOKS_PROBE", None)     # a probe session's marker would silence the hook under test
        argv = [sys.executable, str(target or TARGET), *(["--bin", str(binary)] if binary else []), *extra]
        return subprocess.run(argv, input="{}", capture_output=True, text=True, timeout=30, env=full, cwd=cwd)

    def wait_for(self, path, lines=1):
        deadline = time.monotonic() + 10                # the scan outlives the hook: wait on its file
        while time.monotonic() < deadline:
            if path.exists() and len(path.read_text().splitlines()) >= lines:
                return path.read_text()
            time.sleep(0.02)
        self.fail(f"{path} did not reach {lines} line(s) in 10 s")

    def message(self, r):
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertNotIn("hookSpecificOutput", out)     # nothing for the agent's context, on any path
        return out["systemMessage"]

    def test_a_crash_in_the_hook_itself_is_reported_and_logged(self):
        # A station copy whose procguard raises: the top-level handler must name the hook, not exit silently.
        copy = self.tmp / "broken"
        shutil.copytree(TARGET.parent, copy, ignore=shutil.ignore_patterns("__pycache__"))
        (copy / "procguard.py").write_text("def run(*a, **k):\n    raise RuntimeError('boom')\n")
        message = self.message(self.run_hook(self.fake("any", "exit 0"), target=copy / "daily_scan_check.py"))
        self.assertIn("daily_scan_check.py failed", message)
        self.assertIn("RuntimeError: boom", message)
        log = (self.tmp / "state" / "agent-hooks" / "failures.log").read_text()
        self.assertIn('"hook": "daily_scan_check.py"', log)

    def test_silent_when_today_scan_ran_and_the_check_got_the_right_arguments(self):
        binary = self.fake("ran", '[ "$*" = "signatures scan --check" ] || exit 9\n'
                                  'echo "signatures scan: ran today, finished 08:00"; exit 0')
        r = self.run_hook(binary)
        self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)

    def test_the_started_scan_is_named_as_started_by_a_session_hook(self):
        # local-security 0.1.4 records who started each run; without the name it says `terminal`.
        starter = self.tmp / "starter.txt"
        binary = self.fake("named", f'if [ "$*" = "signatures scan --check" ]; then {NOT_YET}; fi\n'
                                    f'echo "$LOCAL_SECURITY_STARTED_BY" >> "{starter}"')
        r = self.run_hook(binary, state="state-named")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.wait_for(starter), "session-hook\n")

    def test_starts_the_scan_and_says_nothing_when_it_has_not_run(self):
        binary, starts = self.scanner("first")
        r = self.run_hook(binary, state="state-first")
        self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)      # no notice, nothing for the agent
        self.assertEqual(self.wait_for(starts), "signatures scan --update\n")
        state = json.loads((self.tmp / "state-first" / "agent-hooks" / "daily-scan.json").read_text())
        self.assertEqual((state["day"], len(state["started"])), (time.strftime("%Y-%m-%d"), 1))
        # what the scan and its watchdog print is kept, since no one is there to read it
        log = self.tmp / "state-first" / "agent-hooks" / "daily-scan.log"
        deadline = time.monotonic() + 10
        while "scan stderr line" not in log.read_text() and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertIn("started by daily_scan_check.py", log.read_text())
        self.assertIn("scan stderr line", log.read_text())

    def test_a_started_scan_that_left_no_result_is_said_restarted_once_and_then_given_up_aloud(self):
        binary, starts = self.scanner("dies")
        self.assertEqual(self.run_hook(binary, state="state-dies").stdout, "")
        self.wait_for(starts)
        # the next session start the same day: still "not yet", so the first start died
        message = self.message(self.run_hook(binary, state="state-dies"))
        self.assertRegex(message, r"^local-security: the scan started at \d\d:\d\d ended without a result, so it "
                                  r"was started again\. Run `local-security status` for the cause\.")
        self.assertIn("daily-scan.log", message)
        self.wait_for(starts, lines=2)
        # the second one died too: the day's starts are used, and the user is told the scan will not run today
        message = self.message(self.run_hook(binary, state="state-dies"))
        self.assertRegex(message, r"^local-security: the scan started again at \d\d:\d\d also ended without a result, "
                                  r"and it is not started again today\. Run `local-security signatures scan --update`")
        r = self.run_hook(binary, state="state-dies")               # said once; nothing more that day
        self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)
        self.assertEqual(len(starts.read_text().splitlines()), 2)
        log = self.tmp / "state-dies" / "agent-hooks" / "daily-scan.log"
        self.assertEqual(log.stat().st_mode & 0o777, 0o600)         # scan output is the user's alone

    def test_a_log_an_earlier_version_left_world_readable_is_tightened_by_a_start(self):
        binary, starts = self.scanner("tighten")
        log = self.tmp / "state-tighten" / "agent-hooks" / "daily-scan.log"
        log.parent.mkdir(parents=True)
        log.write_text("old line\n")
        log.chmod(0o644)
        r = self.run_hook(binary, state="state-tighten")
        self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)
        self.wait_for(starts)
        self.assertEqual(log.stat().st_mode & 0o777, 0o600)
        self.assertTrue(log.read_text().startswith("old line\n"))

    def test_a_log_that_is_not_a_regular_file_is_named_and_nothing_is_started(self):
        binary, starts = self.scanner("pipe")
        folder = self.tmp / "state-pipe" / "agent-hooks"
        folder.mkdir(parents=True)
        os.mkfifo(folder / "daily-scan.log")
        message = self.message(self.run_hook(binary, state="state-pipe"))     # and it does not hang on the pipe
        self.assertIn("daily-scan.log is not a regular file", message)
        self.assertFalse(starts.exists())

    def test_a_failed_update_is_said_once_a_day_though_the_scan_reads_finished(self):
        stale = "signatures update: failed for ClamAV signatures (exit 4); `local-security status` says how old each is"
        binary = self.fake("stale", "echo 'signatures scan: ran today, finished 08:00 local time'\n"
                                    f"printf '%s\\033[31m%s\\n' '{stale}' '{'x' * 400}'; exit 0")
        message = self.message(self.run_hook(binary, state="state-stale"))
        tail = " The scans judge on the databases they have."
        self.assertTrue(message.startswith(f"local-security: {stale}"), message)
        self.assertEqual(len(message), len("local-security: ") + 300 + len(tail))   # the tool's line is capped
        self.assertNotIn(chr(0x1B), message)
        self.assertEqual(self.run_hook(binary, state="state-stale").stdout, "")     # once a day
        # the same line beside a scan that did not finish whole: both are said, in one message
        both = self.fake("stale3", "echo 'signatures scan: ran today but did not finish whole (exit 4 at 09:00 local time)'\n"
                                   f"echo '{stale}'; exit 3")
        message = self.message(self.run_hook(both, state="state-stale3"))
        self.assertIn("did not finish whole", message)
        self.assertIn(" Also: signatures update: failed for ClamAV signatures", message)

    @unittest.skipUnless(platform.system() == "Darwin", "the memory gate reads macOS's kernel pressure level")
    def test_short_memory_holds_the_start_and_is_said_once(self):
        binary, starts = self.scanner("tight")
        for level, word in (("2", "(warn)"), ("4", "(critical)")):
            with self.subTest(level=level):
                state = f"state-tight-{level}"
                env = {"MEMGATE_PRESSURE_LEVEL": level, "MEMGATE_FREE_PCT": "10"}
                message = self.message(self.run_hook(binary, state=state, env=env))
                self.assertIn("today's scan was not started, to leave memory free", message)
                self.assertIn(word, message)
                self.assertEqual(self.run_hook(binary, state=state, env=env).stdout, "")    # once a day
                self.assertFalse(starts.exists())
        # with room again, the next session start runs it
        self.assertEqual(self.run_hook(binary, state="state-tight-2").stdout, "")
        self.assertEqual(self.wait_for(starts), "signatures scan --update\n")

    def test_the_scan_is_started_under_the_process_guard_with_a_time_limit(self):
        # A station copy whose guard records how it was called instead of running anything.
        copy = self.tmp / "recording"
        shutil.copytree(TARGET.parent, copy, ignore=shutil.ignore_patterns("__pycache__"))
        seen = self.tmp / "guard-args.txt"
        (copy / "procguard.py").rename(copy / "procguard_real.py")
        (copy / "procguard.py").write_text(
            "import os, sys\n"
            "if __name__ == '__main__':\n"
            f"    open({str(seen) + '.part'!r}, 'w').write(' '.join(sys.argv[1:]) + '\\n')\n"
            f"    os.replace({str(seen) + '.part'!r}, {str(seen)!r})\n"
            "    sys.exit(0)\n"
            "from procguard_real import run  # the hook's own check still runs under the real guard\n")
        binary = self.fake("notyet2", NOT_YET)
        r = self.run_hook(binary, target=copy / "daily_scan_check.py", state="state-guard")
        self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)
        self.assertEqual(self.wait_for(seen), f"--detached --timeout 6600 -- {binary} signatures scan --update\n")

    def test_a_state_file_that_does_not_parse_is_a_new_day_and_one_that_cannot_be_read_is_named(self):
        binary, starts = self.scanner("oddfile")
        folder = self.tmp / "state-odd" / "agent-hooks"
        folder.mkdir(parents=True)
        (folder / "daily-scan.json").write_text('{"day": "' + time.strftime("%Y-%m-%d") + '", "started": ["<b>x</b>"], '
                                                '"told": ["died", "nonsense"]')        # cut off: not JSON
        self.assertEqual(self.run_hook(binary, state="state-odd").stdout, "")
        self.wait_for(starts)
        (folder / "daily-scan.json").unlink()
        (folder / "daily-scan.json").mkdir()
        message = self.message(self.run_hook(binary, state="state-odd"))
        self.assertIn("its state file", message)
        self.assertIn("cannot be read", message)
        self.assertEqual(len(starts.read_text().splitlines()), 1)      # no start on a day it cannot account for

    def test_a_program_found_through_a_relative_path_entry_is_not_run(self):
        folder = self.tmp / "project"
        folder.mkdir()
        planted = folder / "local-security"
        planted.write_text(f'#!/bin/bash\necho ran > "{self.tmp}/planted-ran.txt"\n')
        planted.chmod(0o755)
        r = self.run_hook(None, env={"PATH": ":/usr/bin:/bin"}, cwd=folder, state="state-path")
        message = self.message(r)
        self.assertIn("relative path 'local-security', which is not run", message)
        self.assertFalse((self.tmp / "planted-ran.txt").exists())

    def test_a_crash_that_exits_1_is_a_failed_check_not_a_missing_scan(self):
        binary = self.fake("crash", 'echo "Traceback: something broke" >&2; exit 1')
        self.assertIn("could not be checked (Traceback: something broke)", self.message(self.run_hook(binary)))

    def test_a_scan_that_ran_but_not_whole_is_said_once_a_day(self):
        line = "signatures scan: ran today but did not finish whole (exit 5 at 14:05 local time); run doctor"
        # an ANSI escape and a right-to-left override (UTF-8 octal, as bash 3.2's printf has no \u) after the line
        binary = self.fake("partial", f"printf '%s\\033[31m\\342\\200\\256%s\\n' '{line}' '{'x' * 400}'; exit 3")
        message = self.message(self.run_hook(binary, state="state-partial"))
        tail = " Run `local-security status` for the cause."
        self.assertTrue(message.startswith(f"local-security: {line}"), message)
        self.assertTrue(message.endswith(tail), message)
        self.assertEqual(len(message), len("local-security: ") + 300 + len(tail))  # the tool's line is capped
        self.assertNotIn(chr(0x1B), message)
        self.assertNotIn(chr(0x202E), message)
        self.assertNotIn("could not be checked", message)
        again = self.run_hook(binary, state="state-partial")
        self.assertEqual((again.returncode, again.stdout), (0, ""), again.stderr)

    def test_exit_3_without_its_line_at_a_line_start_is_a_failed_check(self):
        r = self.run_hook(self.fake("odd", 'echo "path/signatures scan: ran today but did not finish whole"; '
                                           'echo "unexpected" >&2; exit 3'))
        self.assertIn("could not be checked (unexpected)", self.message(r))

    def test_another_exit_names_itself(self):
        self.assertIn("could not be checked (store locked)",
                      self.message(self.run_hook(self.fake("store", 'echo "store locked" >&2; exit 2'))))

    def test_a_check_past_its_deadline_says_so(self):
        r = self.run_hook(self.fake("slow", "sleep 20"), "--deadline", "0.3")
        self.assertIn("no answer in 0.3 s", self.message(r))

    def test_a_missing_command_named_on_the_flag_says_so(self):
        self.assertIn("could not be checked", self.message(self.run_hook(self.tmp / "absent")))


if __name__ == "__main__":
    unittest.main()
