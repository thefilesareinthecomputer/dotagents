"""Tests for the references skill's refcopy script.

Run: python3 -m unittest discover -s skills/refcopy/tests
One git repo is built once for the whole module; each test copies it into its own
temporary clones folder, so nothing outside the temp folders is read or written.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "refcopy.py"
_spec = importlib.util.spec_from_file_location("refcopy", SCRIPT)
refcopy = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(refcopy)

FILES = {
    "src/app.py": "print('hello')\n",
    "README.md": "# sample\n",
    "LICENSE": "example license\n",
    "tests/test_app.py": "def test_ok(): pass\n",
    ".env": "EXAMPLE=1\n",
    "logo.png": "not really an image\n",
    "uv.lock": "lock\n",
    ".gitignore": "ignored/\n",
    "ignored/note.md": "never listed by git\n",
}
KEPT = {"src/app.py", "README.md", "LICENSE"}
FIXTURE_TABLE = {"kinds": {"harness": ["some-harness"], "memory": [], "data": [], "protocols": [],
                           "misc": ["sample", "tool", "other", "x"]},
                 "used_by": {"some-repo": ["sample"]}}


def setUpModule():
    global _SRC_TMP, SRC, _NO_CLONES, _REAL_CLONES, _REAL_KINDS
    # Every run disarms every clone in REFERENCE_CLONES, so no test may reach the user's real folder:
    # it points at an empty folder unless a test patches it.
    _NO_CLONES = tempfile.TemporaryDirectory()
    _REAL_CLONES, refcopy.REFERENCE_CLONES = refcopy.REFERENCE_CLONES, _NO_CLONES.name
    # --kind writes the table, so the tests use a fixture table in the temp folder, with the fixture
    # clones filed under misc; the user's table in ~/dev-reference is never read or written.
    _REAL_KINDS = (refcopy.KINDS_FILE, refcopy.KINDS)
    refcopy.KINDS_FILE = Path(_NO_CLONES.name).parent / f"kinds-{os.getpid()}.json"
    refcopy.KINDS_FILE.write_text(json.dumps(FIXTURE_TABLE))
    refcopy.KINDS = refcopy.load_kinds()
    _SRC_TMP = tempfile.TemporaryDirectory()
    SRC = Path(_SRC_TMP.name)
    repo = SRC / "sample"
    for rel, text in FILES.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    (SRC / "plain").mkdir()
    (SRC / "plain" / "notes.md").write_text("not a repo\n")
    env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)
    for args in (["init", "-q"], ["add", "-A"],
                 ["-c", "user.name=example-user", "-c", "user.email=example-user@example.invalid",
                  "-c", "commit.gpgsign=false", "commit", "-q", "-m", "fixture"]):
        subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, env=env, timeout=60)


def tearDownModule():
    refcopy.REFERENCE_CLONES = _REAL_CLONES
    refcopy.KINDS_FILE.unlink(missing_ok=True)
    refcopy.KINDS_FILE, refcopy.KINDS = _REAL_KINDS
    _NO_CLONES.cleanup()
    _SRC_TMP.cleanup()




class Kinds(unittest.TestCase):
    def test_a_clone_in_no_kind_goes_to_misc(self):
        # The user, 2026-12-09: a clone in no kind goes to misc; the harness kind is a named list.
        self.assertTrue(refcopy.KINDS["harness"], "the harness kind names no clone")
        self.assertEqual(refcopy.kind_of(refcopy.KINDS["harness"][0]), "harness")
        self.assertEqual(refcopy.kind_of("not-in-any-kind"), "misc")

    def test_the_table_lives_beside_the_clones_not_in_this_repo(self):
        # The user, 2026-12-13: the table is not tracked in the skills repo; ~/dev-reference tracks it.
        real_file = _REAL_KINDS[0]
        self.assertEqual(real_file, Path(_REAL_CLONES).expanduser() / "kinds.json")
        self.assertFalse((SCRIPT.parents[1] / "resources" / "kinds.json").exists())

    def test_a_clone_named_in_two_kinds_is_refused(self):
        # kind_of takes the first kind that names a clone, so a second listing would be ignored unseen.
        bad = Path(_NO_CLONES.name).parent / f"kinds-dup-{os.getpid()}.json"
        self.addCleanup(bad.unlink, missing_ok=True)
        bad.write_text(json.dumps({"kinds": {"memory": ["twice"], "graph": ["twice"]}}))
        with mock.patch.object(refcopy, "KINDS_FILE", bad):
            with self.assertRaises(refcopy.CopyError) as caught:
                refcopy.load_kinds()
        self.assertIn("twice is in both memory and graph", str(caught.exception))




class Hardening(unittest.TestCase):
    """From the security review of 2026-12-07: a clone's names, links and URL are untrusted."""



    def test_git_runs_with_the_clones_monitor_program_and_hooks_switched_off(self):
        with mock.patch.object(refcopy.subprocess, "run") as run:
            run.return_value = mock.Mock(returncode=0, stdout="", stderr="")
            refcopy.git(Path("/nonexistent"), "status", "--porcelain")
        argv = run.call_args.args[0]
        self.assertEqual(argv[:8], ["git", "-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false",
                                    "-c", "core.hooksPath=/dev/null", "--no-optional-locks"])






class Disarm(unittest.TestCase):
    """A clone kept to read (user, 2026-12-09): nothing in it runs by its own name and no hook fires."""

    def setUp(self):
        self.clones = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.clones, ignore_errors=True)
        shutil.copytree(SRC / "sample", self.clones / "sample", symlinks=True)
        self.script = self.clones / "sample" / "src" / "app.py"
        self.script.chmod(0o755)
        self.ignored = self.clones / "sample" / "ignored" / "run.sh"  # untracked and ignored: still disarmed
        self.ignored.write_text("echo hi\n")
        self.ignored.chmod(0o755)
        patch = mock.patch.object(refcopy, "REFERENCE_CLONES", str(self.clones))
        patch.start()
        self.addCleanup(patch.stop)

    def run_main(self, *args: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = refcopy.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def git_out(self, *args: str) -> str:
        return subprocess.run(["git", "-C", str(self.clones / "sample"), *args], capture_output=True, text=True,
                              timeout=60).stdout.strip()

    def assert_disarmed(self):
        self.assertEqual(self.script.stat().st_mode & 0o111, 0)
        self.assertEqual(self.ignored.stat().st_mode & 0o111, 0)
        self.assertEqual(self.git_out("config", "--local", "core.hooksPath"), "/dev/null")
        self.assertEqual(self.git_out("status", "--porcelain"), "")  # the removed bits are not a change

    def test_a_plain_run_disarms_every_clone_and_lists_each_with_its_kind(self):
        # 2026-12-10: a clone made by hand kept 59 runnable files. Any run disarms the whole folder first.
        shutil.copytree(self.clones / "sample", self.clones / "handmade", symlinks=True)
        stray = self.clones / "handmade" / "install.sh"
        stray.write_text("echo hi\n")
        stray.chmod(0o755)
        (self.clones / "notes").mkdir()  # not a git clone: named, never skipped silently
        kinds = {"memory": ("sample",)}
        with mock.patch.object(refcopy, "KINDS", kinds):
            code, out, err = self.run_main()
        self.assertEqual(code, 0, err)
        self.assert_disarmed()
        self.assertEqual(stray.stat().st_mode & 0o111, 0)
        self.assertIn("sample: memory", out)
        self.assertIn("refcopy: handmade: has no kind in", err)  # in no kind: named with the fix
        self.assertIn("--kind KIND handmade", err)
        self.assertIn("notes: skipped, not a git clone", err)
        stray.chmod(0o755)
        self.run_main("--dry-run")  # a dry run changes nothing
        self.assertEqual(stray.stat().st_mode & 0o111, 0o111)

    def test_a_station_with_no_table_still_disarms_then_says_how_to_make_one(self):
        missing = self.clones / "no-such-kinds.json"
        with mock.patch.object(refcopy, "KINDS_FILE", missing), mock.patch.object(refcopy, "KINDS", None):
            code, out, err = self.run_main()
        self.assertEqual(code, 2)
        self.assert_disarmed()
        self.assertIn(f"no kinds table at {missing}", err)
        self.assertIn('{"kinds": {"KIND": []}}', err)

    def test_a_folder_that_cannot_be_disarmed_is_named_and_a_link_is_never_followed(self):
        # Security reviews 2026-12-09 and -10: an unpacked tarball, a link to one of the user's own repos,
        # and a .git that links elsewhere.
        own = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, own, ignore_errors=True)
        shutil.copytree(SRC / "sample", own / "mine", symlinks=True)
        mine = own / "mine" / "src" / "app.py"
        mine.chmod(0o755)
        (self.clones / "unpacked").mkdir()
        (self.clones / "linked").symlink_to(own / "mine")
        (self.clones / "pointer").mkdir()
        os.symlink(self.clones / "sample" / ".git", self.clones / "pointer" / ".git")
        code, _, err = self.run_main()
        self.assertIn("unpacked: not disarmed, not a git clone", err)
        self.assertIn("linked: not disarmed, it is a link", err)
        self.assertIn("pointer: not disarmed, its .git is a link", err)
        self.assertEqual(mine.stat().st_mode & 0o777, 0o755)  # the user's own repo is left as it is
        code, _, err = self.run_main("linked")
        self.assertEqual(code, 2)
        self.assertIn("'linked' is not a git clone", err)

    def test_kind_files_a_clone_in_the_table_and_refuses_a_new_kind(self):
        shutil.copytree(self.clones / "sample", self.clones / "newone", symlinks=True)
        before = refcopy.KINDS_FILE.read_text()
        self.addCleanup(lambda: (refcopy.KINDS_FILE.write_text(before),
                                 setattr(refcopy, "KINDS", refcopy.load_kinds())))
        code, _, err = self.run_main("newone", "--kind", "nosuchkind")
        self.assertEqual(code, 2)
        self.assertIn("A new kind is the user's to name", err)
        code, out, err = self.run_main("newone", "--kind", "data")
        self.assertEqual(code, 0, err)
        self.assertIn("newone", json.loads(refcopy.KINDS_FILE.read_text())["kinds"]["data"])
        self.assertIn("newone: data", out)
        # the table's other sections (used_by: which repos read which clones) survive a --kind write
        self.assertEqual(json.loads(refcopy.KINDS_FILE.read_text())["used_by"], {"some-repo": ["sample"]})


GIT_ENV = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t",
               GIT_AUTHOR_EMAIL="t@example.invalid", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")


def run_git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True,
                          env=GIT_ENV, timeout=60).stdout.strip()


class Arrive(unittest.TestCase):
    """--update refreshes a clone and --add brings one in (user, 2026-12-09): each is cloned into a
    staging folder beside the clones, disarmed the moment it lands, scanned, and swapped in only
    when the scan is clean. Upstreams here are local repos reached as file:// URLs."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.upstream = self.tmp / "upstream" / "tool"
        self.upstream.mkdir(parents=True)
        run_git(self.upstream, "init", "-q", "-b", "main")
        (self.upstream / "run.sh").write_text("echo one\n")
        (self.upstream / "run.sh").chmod(0o755)
        (self.upstream / "README.md").write_text("# tool\n")
        run_git(self.upstream, "add", "-A")
        run_git(self.upstream, "commit", "-qm", "one")
        self.url = f"file://{self.upstream}"
        self.clones = (self.tmp / "clones").resolve()  # as refcopy resolves it (macOS /var is /private/var)
        self.clones.mkdir()
        self.scanned: list[Path] = []
        patches = [mock.patch.object(refcopy, "REFERENCE_CLONES", str(self.clones)),
                   mock.patch.object(refcopy, "ALLOWED_SCHEMES", ("https", "file")),
                   mock.patch.object(refcopy, "scan_clone", self.clean_scan)]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def clean_scan(self, path: Path) -> tuple[str, str]:
        self.scanned.append(path)
        return "clean", ""

    def run_main(self, *args: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = refcopy.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def add_upstream_commit(self) -> str:
        (self.upstream / "README.md").write_text("# tool\nnew\n")
        run_git(self.upstream, "commit", "-qam", "two")
        return run_git(self.upstream, "rev-parse", "--short", "HEAD")

    def test_add_clones_disarms_and_scans_a_new_repo(self):
        code, out, err = self.run_main("--add", self.url)
        self.assertEqual(code, 0, err)
        clone = self.clones / "tool"
        self.assertEqual((clone / "run.sh").stat().st_mode & 0o111, 0)  # disarmed as it arrived
        self.assertEqual(self.scanned, [self.clones / refcopy.STAGING / "tool"])  # scanned before the swap
        self.assertFalse((self.clones / refcopy.STAGING / "tool").exists())
        self.assertTrue((clone / "README.md").is_file())
        self.assertIn("tool: added", out)

    def test_each_clone_brought_in_is_recorded_in_the_table_with_its_scanned_commit(self):
        # The user, 2026-12-14: clones "are pinned on scan ... and log it in the refcopy table - last
        # scanned and last cloned". Other sections of the table stay as they were.
        before = refcopy.KINDS_FILE.read_text()
        self.addCleanup(refcopy.KINDS_FILE.write_text, before)
        self.assertEqual(self.run_main("--add", self.url)[0], 0)
        table = json.loads(refcopy.KINDS_FILE.read_text())
        entry = table["clones"]["tool"]
        self.assertEqual(entry["commit"], run_git(self.clones / "tool", "rev-parse", "HEAD"))
        self.assertRegex(entry["cloned"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
        self.assertEqual(entry["scanned"], entry["cloned"])
        self.assertEqual(table["used_by"], {"some-repo": ["sample"]})
        self.add_upstream_commit()
        self.assertEqual(self.run_main("--update", "tool")[0], 0)
        self.assertEqual(json.loads(refcopy.KINDS_FILE.read_text())["clones"]["tool"]["commit"],
                         run_git(self.clones / "tool", "rev-parse", "HEAD"))

    def test_a_clone_brought_in_unscanned_is_recorded_as_never_scanned(self):
        before = refcopy.KINDS_FILE.read_text()
        self.addCleanup(refcopy.KINDS_FILE.write_text, before)
        with mock.patch.object(refcopy, "scan_clone", lambda path: ("unavailable", "no clamscan")):
            self.assertEqual(self.run_main("--add", self.url, "--allow-unscanned")[0], 0)
        self.assertIsNone(json.loads(refcopy.KINDS_FILE.read_text())["clones"]["tool"]["scanned"])

    def test_add_refuses_a_name_already_cloned_and_a_url_that_is_not_https(self):
        self.assertEqual(self.run_main("--add", self.url)[0], 0)
        code, _, err = self.run_main("--add", self.url)
        self.assertEqual(code, 1)
        self.assertIn("already in", err)
        with mock.patch.object(refcopy, "ALLOWED_SCHEMES", ("https",)):
            code, _, err = self.run_main("--add", "git@example.invalid:x/y.git", "--name", "other")
        self.assertEqual(code, 1)
        self.assertIn("https", err)

    def test_update_swaps_in_the_newer_commit_and_removes_the_old_clone(self):
        # The user, 2026-12-13: refcopy cleans up after itself; a replaced clone is not left for the user.
        self.run_main("--add", self.url)
        new = self.add_upstream_commit()

        code, out, err = self.run_main("--update", "tool")

        self.assertEqual(code, 0, err)
        self.assertEqual(run_git(self.clones / "tool", "rev-parse", "--short", "HEAD"), new)
        self.assertEqual(list(self.clones.glob(".tool.old-*")), [])
        self.assertNotIn("delete it", out)
        self.assertEqual((self.clones / "tool" / "run.sh").stat().st_mode & 0o111, 0)
        self.assertIn(f"-> {new}", out)
        self.assertIn("scanned clean", out)

    def test_an_old_clone_a_killed_update_left_is_removed_by_the_next_update(self):
        self.run_main("--add", self.url)
        stray = self.clones / ".tool.old-20261210T000000Z"
        (stray / ".git").mkdir(parents=True)
        # Decoys (agent-one's review, 2026-12-13): only refcopy's own stamped clone shape is removed.
        decoys = [self.clones / ".tool.old-20261210T000000Z-mine",   # not the stamp shape
                  self.clones / ".tool.old-backup",                  # not the stamp shape
                  self.clones / ".tool.old-20261211T000000Z",        # the shape, but no .git: not a clone
                  self.clones / ".tool.new-abc12345"]                # refcopy never stages here
        for d in decoys:
            d.mkdir()
        self.add_upstream_commit()

        code, _, err = self.run_main("--update", "tool")

        self.assertEqual(code, 0, err)
        self.assertFalse(stray.exists())
        self.assertIn(f"removed an old clone a killed run left: {stray}", err)
        self.assertEqual([d for d in decoys if not d.exists()], [])

    def test_update_of_a_clone_already_at_upstream_changes_nothing(self):
        self.run_main("--add", self.url)
        self.scanned.clear()

        code, out, _ = self.run_main("--update", "tool")

        self.assertEqual(code, 0)
        self.assertIn("tool: unchanged", out)
        self.assertEqual(self.scanned, [])
        self.assertEqual(list(self.clones.glob(".tool.old-*")), [])

    def test_a_rejected_clone_is_deleted_and_the_old_one_stays_in_place(self):
        # The user, 2026-12-10: a clone the scan rejects is cleaned up, never left in .incoming.
        self.run_main("--add", self.url)
        old = run_git(self.clones / "tool", "rev-parse", "HEAD")
        self.add_upstream_commit()
        staged = self.clones / refcopy.STAGING / "tool"
        for verdict, detail, said in (("infected", "run.sh: Eicar FOUND", "Eicar FOUND"),
                                      ("unscannable", "big.tgz: Heuristics.Limits.Exceeded.MaxFileSize FOUND",
                                       "could not be scanned"),
                                      ("error", "clamscan exited 2: Can't read file", "Can't read file")):
            with mock.patch.object(refcopy, "scan_clone", lambda path, v=verdict, d=detail: (v, d)):
                code, _, err = self.run_main("--update", "tool")
            self.assertEqual(code, 1, verdict)
            self.assertIn(said, err)
            self.assertIn("deleted", err)
            self.assertFalse(staged.exists(), verdict)
            self.assertEqual(run_git(self.clones / "tool", "rev-parse", "HEAD"), old)
        code, out, _ = self.run_main("--update", "tool")  # nothing left behind blocks the next run
        self.assertEqual(code, 0)
        self.assertIn("tool: updated", out)

    def test_a_name_that_is_not_one_plain_folder_is_refused_before_anything_is_staged_or_deleted(self):
        # Security review 2026-12-10: `--update ..` staged at `.incoming/..`, the clones folder itself,
        # and the leftover cleanup would have deleted every clone.
        self.run_main("--add", self.url)
        before = sorted(p.name for p in self.clones.iterdir())
        for name in ("..", ".", "", ".hidden", "a/b"):
            with self.assertRaises(refcopy.CopyError, msg=name) as caught:
                refcopy.bring_in(name, self.url, self.clones, False)
            self.assertIn("one plain folder name", str(caught.exception))
        with mock.patch.object(refcopy, "plain_name", lambda name: True):  # the second guard holds alone
            with self.assertRaises(refcopy.CopyError) as caught:
                refcopy.bring_in("..", self.url, self.clones, False)
            self.assertIn("is not inside", str(caught.exception))
        code, _, err = self.run_main("--update", "..")
        self.assertNotEqual(code, 0)
        self.assertEqual(sorted(p.name for p in self.clones.iterdir()), before)
        self.assertTrue((self.clones / "tool" / ".git").exists())

    def test_a_clone_left_staged_by_an_interrupted_run_is_removed_and_said(self):
        leftover = self.clones / refcopy.STAGING / "tool"
        leftover.mkdir(parents=True)
        (leftover / "half.txt").write_text("from a run that was killed\n")
        code, _, err = self.run_main("--add", self.url)
        self.assertEqual(code, 0)
        self.assertIn("removed a clone an interrupted run left staged", err)
        self.assertTrue((self.clones / "tool" / ".git").exists())
        self.assertFalse(leftover.exists())

    def test_update_refuses_an_origin_that_is_not_https_before_contacting_it(self):
        # Security review 2026-12-09: the origin comes from the clone's own config, which an earlier
        # clone could have changed; ls-remote ran before the https check.
        self.run_main("--add", self.url)
        fetched = []
        for origin in ("ssh://example.invalid/x", "--upload-pack=touch pwned"):
            run_git(self.clones / "tool", "remote", "set-url", "origin", "--", origin)
            with mock.patch.object(refcopy, "ALLOWED_SCHEMES", ("https",)), \
                    mock.patch.object(refcopy, "_fetch", lambda *a, **k: fetched.append(a) or ""):
                code, _, err = self.run_main("--update", "tool")
            self.assertEqual(code, 1)
            self.assertIn("https://", err)
        self.assertEqual(fetched, [])

    def test_a_url_refusal_never_prints_a_credential(self):
        with self.assertRaises(refcopy.CopyError) as caught:
            refcopy.check_url("ssh://someone:xxxxxxxx@example.invalid/x")  # an all-x stand-in for a token
        self.assertNotIn("xxxxxxxx", str(caught.exception))

    def test_dry_run_fetches_and_writes_nothing(self):
        code, out, _ = self.run_main("--add", self.url, "--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("would clone", out)
        self.assertEqual(list(self.clones.iterdir()), [])
        self.run_main("--add", self.url)
        self.add_upstream_commit()
        code, out, _ = self.run_main("--update", "tool", "--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("would update", out)
        self.assertEqual(list(self.clones.glob(".tool.old-*")), [])
        self.assertFalse((self.clones / refcopy.STAGING / "tool").exists())

    def test_name_and_allow_unscanned_are_refused_outside_add_and_update(self):
        with self.assertRaises(SystemExit) as caught, contextlib.redirect_stderr(io.StringIO()):
            refcopy.main(["--name", "x"])
        self.assertEqual(caught.exception.code, 2)

    def test_a_timeout_stops_the_whole_process_group(self):
        pid_file = self.tmp / "child.pid"
        with self.assertRaises(subprocess.TimeoutExpired):
            refcopy._run(["sh", "-c", f"sleep 30 & echo $! > {pid_file}; wait"], timeout=1)
        child = int(pid_file.read_text())
        deadline = time.monotonic() + 3  # the killed child is reaped by launchd, not by us
        while time.monotonic() < deadline:
            try:
                os.kill(child, 0)
            except ProcessLookupError:
                break
            time.sleep(0.05)
        with self.assertRaises(ProcessLookupError):
            os.kill(child, 0)

    def test_without_clamav_nothing_is_cloned_unless_the_user_allows_it_unscanned(self):
        with mock.patch.object(refcopy.shutil, "which", lambda name: None), \
                mock.patch.object(refcopy, "scan_clone", refcopy.clamav_scan):  # the real scanner, finding no ClamAV
            code, _, err = self.run_main("--add", self.url)
            self.assertEqual(code, 1)
            self.assertIn("ClamAV", err)
            self.assertFalse((self.clones / "tool").exists())
            code, out, err = self.run_main("--add", self.url, "--allow-unscanned")
        self.assertEqual(code, 0, err)
        self.assertIn("NOT scanned", out)


class DepAudit(unittest.TestCase):
    """--dep-audit against a stand-in osv-scanner (user, 2026-12-10): one line per clone, the full
    report kept beside the clones, findings are a result and a scanner failure is not."""

    FINDINGS = ('{"results":[{"source":{"path":"/c/uv.lock"},"packages":[{"package":{"name":"anyio",'
                '"version":"4.11.0"},"vulnerabilities":[{"id":"A-1"},{"id":"A-2"}],'
                '"groups":[{"ids":["A-1"],"max_severity":"9.1"},{"ids":["A-2"],"max_severity":"5.5"}]}]}]}')

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.clones = self.tmp / "clones"
        shutil.copytree(SRC / "sample", self.clones / "tool", symlinks=True)  # a real clone: every run disarms it
        (self.clones / "tool" / "osv-scanner.toml").write_text("[[IgnoredVulns]]\nid = 'A-1'\n")
        self.args = self.tmp / "args"

    def run_audit(self, body: str | None, *argv: str) -> tuple[int, str, str]:
        exe = self.tmp / "osv-scanner"
        exe.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > "{self.args}"\n{body}\n')
        exe.chmod(0o755)
        which = (lambda name: str(exe)) if body is not None else (lambda name: None)
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(refcopy, "REFERENCE_CLONES", str(self.clones)), \
                mock.patch.object(refcopy.shutil, "which", which), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = refcopy.main(["--dep-audit", *argv])
        return code, out.getvalue(), err.getvalue()

    def test_findings_are_counted_by_severity_and_the_report_is_kept(self):
        armed = self.clones / "tool" / "run.sh"
        armed.write_text("echo hi\n")
        armed.chmod(0o755)
        code, out, err = self.run_audit(f"echo '{self.FINDINGS}'; exit 1", "tool")
        self.assertEqual(code, 0, err)
        self.assertEqual(armed.stat().st_mode & 0o111, 0)  # an audit disarms the clones too
        report = self.clones.resolve() / refcopy.DEP_AUDIT_DIR / "tool.json"
        self.assertIn("tool: 2 known vulnerabilities in 1 package (1 critical, 1 medium); "
                      f"report: {report}", out)
        self.assertEqual(json.loads(report.read_text())["results"][0]["source"]["path"], "/c/uv.lock")
        args = self.args.read_text().splitlines()
        self.assertIn("--config", args)  # the clone's own osv-scanner.toml cannot hide its findings
        self.assertNotIn(str(self.clones / "tool" / "osv-scanner.toml"), args)
        # Security review 2026-12-10: its .gitignore cannot hide a lockfile, nothing is resolved through
        # deps.dev or a registry, and no build script of the clone runs.
        for flag in ("--no-ignore", "--no-resolve", "--no-call-analysis=all"):
            self.assertIn(flag, args)

    def test_output_with_no_results_key_or_a_bad_severity_fails_with_a_reason(self):
        code, _, err = self.run_audit("echo '{\"other\":1}'; exit 0", "tool")
        self.assertEqual(code, 1)
        self.assertIn("refcopy: tool: osv-scanner's JSON has no results list", err)
        bad = self.FINDINGS.replace('"9.1"', "null")
        code, out, err = self.run_audit(f"echo '{bad}'; exit 1", "tool")
        self.assertEqual(code, 0, err)
        self.assertIn("(1 medium, 1 unscored)", out)

    def test_a_dot_name_or_a_linked_clone_is_refused(self):
        os.symlink(self.clones / "tool", self.clones / "linked")
        for name in ("..", ".", "linked"):
            code, _, err = self.run_audit("exit 0", name)
            self.assertEqual(code, 2, name)
            self.assertIn("is not a clone in", err)

    def test_a_clone_with_no_manifests_and_a_clean_one_say_so(self):
        code, out, _ = self.run_audit('echo \'{"results":[]}\'; exit 0', "tool")
        self.assertEqual((code, out.strip()), (0, "tool: no dependency manifests found"))
        # osv-scanner lists only vulnerable sources, so a clean lockfile also gives no results: its
        # stderr says how many packages it read (2026-12-10: a clean plugin was reported as no manifests).
        code, out, _ = self.run_audit('echo "Scanned /c/bun.lock file and found 140 packages" >&2; '
                                      'echo \'{"results":[]}\'; exit 0', "tool")
        self.assertEqual((code, out.strip()), (0, "tool: no known vulnerabilities in 140 packages"))
        clean = '{"results":[{"source":{"path":"/c/uv.lock"},"packages":[{"package":{"name":"x"}}]}]}'
        code, out, _ = self.run_audit(f"echo '{clean}'; exit 0", "tool")
        self.assertEqual((code, out.strip()), (0, "tool: no known vulnerabilities in 1 manifest"))

    def test_a_scanner_failure_names_its_reason_and_fails_the_run(self):
        code, out, err = self.run_audit('echo "network unreachable" >&2; exit 127', "tool")
        self.assertEqual(code, 1)
        self.assertIn("refcopy: tool: osv-scanner exited 127: network unreachable", err)

    def test_a_missing_scanner_an_unknown_name_and_a_dry_run(self):
        code, _, err = self.run_audit(None, "tool")
        self.assertEqual(code, 1)
        self.assertIn("osv-scanner is not installed", err)
        code, _, err = self.run_audit("exit 0", "nope")
        self.assertEqual(code, 2)
        self.assertIn("nope is not a clone in", err)
        code, out, _ = self.run_audit("exit 9", "--dry-run")  # every clone, and nothing is run
        self.assertEqual((code, out.strip()), (0, "tool: would audit with osv-scanner"))
        self.assertFalse(self.args.exists())


class Scan(unittest.TestCase):
    """clamav_scan against a stand-in clamscan: every outcome names its reason, and git's own
    folder is left out of the scan."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.args = self.tmp / "args"
        self.target = self.tmp / "clone"
        self.target.mkdir()

    def fake(self, body: str) -> str:
        exe = self.tmp / "clamscan"
        exe.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > "{self.args}"\n{body}\n')
        exe.chmod(0o755)
        return str(exe)

    def scan(self, body: str) -> tuple[str, str]:
        exe = self.fake(body)
        with mock.patch.object(refcopy.shutil, "which", lambda name: exe):
            return refcopy.clamav_scan(self.target)

    def test_a_found_line_on_stdout_is_a_finding_that_names_the_file_whatever_the_exit_code(self):
        verdict, detail = self.scan('echo "/c/run.sh: Eicar-Signature FOUND"; exit 2')
        self.assertEqual(verdict, "infected")
        self.assertIn("run.sh: Eicar-Signature FOUND", detail)

    def test_a_file_past_the_scanner_s_limits_is_unscannable_not_infected_unless_something_else_is_found(self):
        limit = 'echo "/c/big.bin: Heuristics.Limits.Exceeded.MaxFileSize FOUND"'
        verdict, detail = self.scan(f"{limit}; exit 1")
        self.assertEqual(verdict, "unscannable")
        self.assertIn("big.bin: Heuristics.Limits.Exceeded.MaxFileSize FOUND", detail)
        verdict, detail = self.scan(f'{limit}; echo "/c/run.sh: Eicar-Signature FOUND"; exit 1')
        self.assertEqual(verdict, "infected")
        self.assertIn("run.sh: Eicar-Signature FOUND", detail)

    def test_an_error_with_no_output_still_gives_a_reason(self):
        verdict, detail = self.scan("exit 2")
        self.assertEqual(verdict, "error")
        self.assertEqual(detail, "clamscan exited 2 and printed nothing")

    def test_an_error_carries_what_clamscan_printed_on_either_stream(self):
        verdict, detail = self.scan('echo "LibClamAV Error: cli_scandesc: Can\'t read file" >&2; exit 2')
        self.assertEqual(verdict, "error")
        self.assertIn("Can't read file", detail)

    def test_the_clone_s_git_folder_is_left_out_and_a_clean_scan_is_clean(self):
        self.assertEqual(self.scan("exit 0"), ("clean", ""))
        self.assertIn(r"--exclude-dir=/\.git$", self.args.read_text().splitlines())


if __name__ == "__main__":
    unittest.main()
