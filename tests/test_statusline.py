"""The seeded status lines show the limits a session is under, in one order: session, weekly, then
the spend limit a gateway sets (monthly in the usual enterprise case), which appears only when the
input carries one. The Claude Code one also shows, beside the branch, the work not committed and not
pushed, and above its two lines the step list of the repo's build in progress.

BuildProgress runs the script against real git repos: one repo with a remote is built once for the
class and copied per test.

Run: python3 -m unittest tests/test_statusline.py
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = [ROOT / ".claude" / "sources" / "statusline.sh", ROOT / ".antigravity" / "sources" / "statusline.sh"]
ANSI = re.compile(r"\x1b\[[0-9;]*m")
BASE = {"model": {"display_name": "M"}, "context_window": {"used_percentage": 10}}


def line2(script: Path, payload: dict) -> str:
    r = subprocess.run(["bash", str(script)], input=json.dumps(payload), capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return ANSI.sub("", r.stdout).splitlines()[1]


def limits(**spend) -> dict:
    rl = {"five_hour": {"used_percentage": 23.5}, "seven_day": {"used_percentage": 41.2}}
    if spend:
        rl["spend_limit"] = spend
    return {**BASE, "rate_limits": rl}


class SpendLimitSegment(unittest.TestCase):
    def test_a_monthly_limit_follows_session_and_weekly(self):
        for script in SCRIPTS:
            with self.subTest(script=script.parent.parent.name):
                out = line2(script, limits(used_percentage=62.8, resets_at=1740787200, period="monthly"))
                self.assertTrue(out.endswith("· session 24% · weekly 41% · monthly 63%"), out)

    def test_no_spend_limit_means_no_third_segment(self):
        for script in SCRIPTS:
            with self.subTest(script=script.parent.parent.name):
                self.assertTrue(line2(script, limits()).endswith("· session 24% · weekly 41%"))
                self.assertTrue(line2(script, BASE).endswith("· session -- · weekly --"))

    def test_the_label_is_the_period_and_never_a_second_weekly(self):
        script = SCRIPTS[0]
        self.assertTrue(line2(script, limits(used_percentage=5, period="daily")).endswith("· daily 5%"))
        self.assertTrue(line2(script, limits(used_percentage=104.2, period="weekly")).endswith("· spend 104%"))
        self.assertTrue(line2(script, limits(used_percentage=7)).endswith("· spend 7%"))        # period arrives later
        self.assertTrue(line2(script, limits(used_percentage=7, period="x; rm")).endswith("· spend 7%"))

    def test_a_value_that_is_not_a_percentage_shows_a_question_mark(self):
        for script in SCRIPTS:
            for bad in ("5abc", "nan", 1e300, {"a": 1}, "\u001b]0;x\u0007"):
                with self.subTest(script=script.parent.parent.name, value=bad):
                    self.assertTrue(line2(script, limits(used_percentage=bad, period="monthly")).endswith("· monthly ?"))


CLAUDE = SCRIPTS[0]
SLICES = ROOT / "skills" / "build" / "scripts" / "slices.py"
GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}   # the suite's git, not the station's
LEDGER = {"slug": "b", "slices": [{"n": 1, "title": "write the parser", "accept": "make t", "state": "open",
                                   "start_exit": 1}]}
LIST = ["0/1 steps · write the parser", "  ◐ ▰▱▱▱ write the parser",
        "    failed first ✓  passes ○  fails without the change ○  review ○"]


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.org", *args],
                          check=True, capture_output=True, text=True, timeout=30, env={**os.environ, **GIT_ENV}).stdout


def render(cwd: Path, slices: Path = SLICES, columns: str = "80") -> list[str]:
    """The Claude Code status line's lines for a session in `cwd`, colors removed. Claude Code
    passes the terminal's width in COLUMNS."""
    payload = {**BASE, "workspace": {"current_dir": str(cwd)}}
    r = subprocess.run(["bash", str(CLAUDE)], input=json.dumps(payload), capture_output=True, text=True, timeout=30,
                       env={**os.environ, **GIT_ENV, "COLUMNS": columns, "STATUSLINE_SLICES": str(slices)})
    assert r.returncode == 0, r.stderr
    return ANSI.sub("", r.stdout).splitlines()


class BuildProgress(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="statusline-")
        root = Path(cls.tmp.name).resolve()
        cls.template, cls.n = root / "template", 0
        git(root, "init", "-q", "--bare", "-b", "main", str(root / "origin.git"))
        git(root, "init", "-q", "-b", "main", str(cls.template))
        (cls.template / "app.txt").write_text("v1\n")
        (cls.template / "sub").mkdir()
        (cls.template / "sub" / "keep.txt").write_text("k\n")
        git(cls.template, "add", "-A")
        git(cls.template, "commit", "-qm", "base")
        git(cls.template, "remote", "add", "origin", str(root / "origin.git"))
        git(cls.template, "push", "-q", "-u", "origin", "main")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def repo(self) -> Path:
        """A clean copy of the template: on main, level with its remote."""
        type(self).n += 1
        dest = self.template.parent / f"repo{self.n}"
        shutil.copytree(self.template, dest)
        return dest

    def build(self, repo: Path, slug: str = "b", text: str = "", mtime: int = 0) -> None:
        path = repo / "tasks" / "build" / f"{slug}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text or json.dumps({**LEDGER, "slug": slug}), encoding="utf-8")
        if mtime:
            os.utime(path, (mtime, mtime))

    def branch(self, lines: list[str]) -> str:
        return lines[-2].split("⎇ ")[1]

    def test_session_tasks_without_build_and_terminal_safety(self):
        repo = self.repo()
        folder = repo / ".claude/tasks/session"
        folder.mkdir(parents=True)
        def display():
            payload = {**BASE, "cwd": str(repo), "session_id": "session"}
            env = {**os.environ, **GIT_ENV, "CLAUDE_CONFIG_DIR": str(repo / ".claude"),
                   "CLAUDE_CODE_TASK_LIST_ID": "", "STATUSLINE_SLICES": str(SLICES)}
            return subprocess.run(["bash", str(CLAUDE)], input=json.dumps(payload), env=env,
                                  capture_output=True, text=True, timeout=10, check=True).stdout
        for i, status in enumerate(["completed", "in_progress", "pending"], 1):
            (folder / f"{i}.json").write_text(json.dumps(dict(id=str(i), status=status, subject=f"job {i}\x1b\n")))
        out = display()
        self.assertIn("1/3 tasks", out)
        self.assertIn("Doing  job 2", out)
        self.assertIn("Next   job 3", out)
        self.assertNotIn("job 2\x1b", out)
        self.build(repo)
        self.assertIn("write the parser", display())
        self.assertNotIn("1/3 tasks", display())

    def test_with_no_build_the_two_lines_print_alone_and_no_python_starts(self):
        repo = self.repo()
        got = render(repo, slices=repo / "no-such-slices.py")   # a Python start would print the notice line
        self.assertEqual((len(got), self.branch(got)), (2, "main"))
        outside = Path(self.tmp.name).resolve()
        (outside / "tasks" / "build").mkdir(parents=True)
        (outside / "tasks" / "build" / "b.json").write_text(json.dumps(LEDGER))   # a ledger, but in no git repo
        got = render(outside, slices=repo / "no-such-slices.py")
        self.assertEqual(len(got), 2)
        self.assertNotIn("⎇", got[0])

    def test_a_build_in_the_repo_prints_its_step_list_above_the_two_lines(self):
        repo = self.repo()
        self.build(repo)
        for cwd in (repo, repo / "sub"):
            with self.subTest(cwd=cwd.name):
                got = render(cwd)
                self.assertEqual(got[:-2], LIST)
                self.assertEqual(self.branch(got), "main +1")   # the build's own folder is not committed
                self.assertTrue(got[-1].endswith("· session -- · weekly --"), got[-1])

    def test_a_parked_build_prints_no_step_list(self):
        repo = self.repo()
        self.build(repo)
        self.assertEqual(render(repo)[:-2], LIST)
        r = subprocess.run(["python3", str(SLICES), "--repo", str(repo), "park", "b", "--reason", "set aside"],
                           capture_output=True, text=True, timeout=30, env={**os.environ, **GIT_ENV})
        self.assertEqual(r.returncode, 0, r.stderr)
        got = render(repo, slices=repo / "no-such-slices.py")   # and no Python starts for it
        self.assertEqual(len(got), 2, got)

    def test_the_list_is_cut_four_columns_inside_the_terminals_width(self):
        # Claude Code cuts a status line that comes within four columns of the width itself.
        repo = self.repo()
        self.build(repo)
        self.assertEqual(render(repo, columns="60")[2], LIST[2][:55] + "…")
        # no usable width, a leading zero included (bash arithmetic would read it as octal): the list's own default
        for columns in ("", "wide", "99999999999999999999", "0080"):
            with self.subTest(columns=columns):
                self.assertEqual(render(repo, columns=columns)[:3], LIST)
        self.assertEqual(render(repo, columns="12")[0], "0/1 steps · write t…")   # the list's minimum, 20 columns
        self.assertEqual(render(repo, columns="0024")[0], "0/1 steps · write the p…")   # drawn, at the 24 it reads

    def test_the_list_is_colored_and_a_validated_row_is_green(self):
        repo = self.repo()
        done = {"slug": "b", "slices": [{**LEDGER["slices"][0], "state": "closed", "review": "tasks/build/b/S1-review.json",
                                         "green_at": "a"}]}
        self.build(repo, text=json.dumps(done))
        payload = {**BASE, "workspace": {"current_dir": str(repo)}}
        r = subprocess.run(["bash", str(CLAUDE)], input=json.dumps(payload), capture_output=True, text=True, timeout=30,
                           env={**os.environ, **GIT_ENV, "COLUMNS": "80", "STATUSLINE_SLICES": str(SLICES)})
        g, off = "\x1b[32m", "\x1b[0m"
        self.assertEqual(r.stdout.splitlines()[1], f"  {g}✓{off} " + f"{g}▰{off}" * 4 + " write the parser")
        self.assertEqual(render(repo)[:2], ["1/1 steps · closing: full suite", "  ✓ ▰▰▰▰ write the parser"])

    def test_with_two_builds_the_one_changed_last_shows_and_the_other_is_counted(self):
        repo = self.repo()
        for newest in ("b", "c"):
            self.build(repo, "b", mtime=2_000_000_000 if newest == "b" else 1_000_000_000)
            self.build(repo, "c", mtime=2_000_000_000 if newest == "c" else 1_000_000_000)
            (repo / "tasks" / "build" / "Not A Slug.json").write_text("{}")   # not a ledger's name: never counted
            with self.subTest(newest=newest):
                got = render(repo)
                self.assertEqual(got[:-2], LIST + ["  (+1 more builds)"])
        self.build(repo, "c", text=json.dumps({"slug": "c", "slices": [{**LEDGER["slices"][0], "title": "the other"}]}),
                   mtime=2_100_000_000)
        self.assertEqual(render(repo)[0], "0/1 steps · the other")

    def test_a_list_that_cannot_be_drawn_is_one_line_naming_the_command_and_the_two_lines_still_print(self):
        repo = self.repo()
        self.build(repo, text="{")
        for slices in (SLICES, repo / "no-such-slices.py"):
            with self.subTest(slices=slices.name):
                got = render(repo, slices=slices)
                self.assertEqual(len(got), 3, got)
                said, command = got[0].split(" - run: ")
                self.assertEqual(said, "build b: the step list cannot be drawn")
                self.assertEqual(command, f"python3 {slices} --repo {repo} show b")
                self.assertEqual(self.branch(got), "main +1")
                self.assertTrue(got[-1].endswith("· session -- · weekly --"), got[-1])
        # the command it names says why
        r = subprocess.run(["bash", "-c", render(repo)[0].split(" - run: ")[1]], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 1)
        self.assertIn("tasks/build/b.json is not valid JSON", r.stderr)

    def test_the_branch_shows_the_files_not_committed_and_the_commits_not_pushed(self):
        repo = self.repo()
        self.assertEqual(self.branch(render(repo)), "main")                    # clean and level: nothing
        (repo / "app.txt").write_text("v2\n")
        (repo / "new.txt").write_text("n\n")
        (repo / "sub" / "new.txt").write_text("n\n")
        self.assertEqual(self.branch(render(repo)), "main +3")                 # one changed, two untracked
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "two")
        self.assertEqual(self.branch(render(repo)), "main ↑1")
        (repo / "app.txt").write_text("v3\n")
        git(repo, "commit", "-qam", "three")
        (repo / "app.txt").write_text("v4\n")
        self.assertEqual(self.branch(render(repo)), "main +1 ↑2")

    def test_a_branch_with_no_upstream_shows_a_question_mark_and_a_detached_head_its_commit(self):
        repo = self.repo()
        git(repo, "checkout", "-q", "-b", "topic")
        self.assertEqual(self.branch(render(repo)), "topic ↑?")
        git(repo, "checkout", "-q", "--detach")
        self.assertEqual(self.branch(render(repo)), git(repo, "rev-parse", "HEAD")[:7])


if __name__ == "__main__":
    unittest.main()
