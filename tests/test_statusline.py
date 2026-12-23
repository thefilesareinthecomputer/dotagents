"""Tests for the seeded Claude Code and Antigravity CLI status line scripts.

The Claude Code status line (.claude/sources/statusline.sh) reads Claude Code's
schema (.rate_limits, .cost.total_cost_usd, .effort.level) and shows uncommitted/
unpushed git counts and any active `build` step list above its two lines.

The Antigravity CLI status line (.antigravity/sources/statusline.sh) reads
Antigravity's native schema (.context_window.used_percentage aligned with the
auto-compaction ceiling, .context_window.current_usage, .quota buckets with
remaining_fraction/remaining_amount and reset_in_seconds, .cost.total_usd,
.model.effort, .cycle_mode, .subagents, .task_count).

BuildProgress runs the script against real git repos: one repo with a remote is
built once for the class and copied per test.

Run: python3 -m unittest tests/test_statusline.py
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLAUDE = ROOT / ".claude" / "sources" / "statusline.sh"
ANTIGRAVITY = ROOT / ".antigravity" / "sources" / "statusline.sh"
SCRIPTS = [CLAUDE]
ANSI = re.compile(r"\x1b\[[0-9;]*m")
BASE = {"model": {"display_name": "M"}, "context_window": {"used_percentage": 10}}


def run_statusline(script: Path, payload, env_extra: dict | None = None) -> tuple[str, list[str]]:
    raw = payload if isinstance(payload, str) else json.dumps(payload)
    env = {**os.environ, **(env_extra or {})}
    r = subprocess.run(["bash", str(script)], input=raw, capture_output=True, text=True, timeout=30, env=env)
    assert r.returncode == 0, r.stderr
    return r.stdout, ANSI.sub("", r.stdout).splitlines()


def line2(script: Path, payload: dict) -> str:
    _, lines = run_statusline(script, payload)
    return lines[1]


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


class AntigravityStatusLine(unittest.TestCase):
    def agy(self, payload, env_extra: dict | None = None) -> tuple[str, list[str]]:
        return run_statusline(ANTIGRAVITY, payload, env_extra={**GIT_ENV, **(env_extra or {})})

    def test_context_shows_compaction_percentage_and_active_window_tokens(self):
        payload = {
            "model": {"display_name": "Gemini Neon (High)", "effort": "high"},
            "context_window": {
                "context_window_size": 1048576,
                "used_percentage": 107.2,
                "total_input_tokens": 900000,
                "current_usage": {
                    "input_tokens": 400000,
                    "cache_creation_input_tokens": 5000,
                    "cache_read_input_tokens": 140000,
                    "output_tokens": 1200,
                },
            },
        }
        raw, lines = self.agy(payload)
        self.assertEqual(len(lines), 2, lines)
        # Effort already in display_name "(High)" is not duplicated.
        self.assertEqual(lines[0], "[Gemini Neon (High)]")
        # Bar is clamped to 16 full blocks in red; compaction pct and raw window are distinct.
        self.assertIn("\x1b[31m" + "█" * 16 + " 107% compact", raw)
        self.assertEqual(lines[1], "█" * 16 + " 107% compact (545k/1M)")
        # Never shows Claude-only placeholder rate limits.
        self.assertNotIn("session --", lines[1])
        self.assertNotIn("weekly --", lines[1])

    def test_effort_shown_when_not_in_display_name_and_current_usage_fallback(self):
        payload = {
            "model": {"id": "gemini-4-neon", "display_name": "Gemini 4 Neon", "effort": "high"},
            "cycle_mode": "plan",
            "context_window": {
                "context_window_size": 1048576,
                "used_percentage": 0,
                "total_input_tokens": 0,
                "current_usage": None,
            },
        }
        _, lines = self.agy(payload)
        self.assertEqual(lines[0], "[Gemini 4 Neon] high plan")
        self.assertEqual(lines[1], "░" * 16 + " 0% compact (1M)")

        # When current_usage is null but total_input_tokens is reported, show it.
        payload["context_window"]["used_percentage"] = 42.4
        payload["context_window"]["total_input_tokens"] = 215000
        _, lines = self.agy(payload)
        self.assertEqual(lines[1], "█" * 6 + "░" * 10 + " 42% compact (215k/1M)")

    def test_quota_buckets_show_remaining_percent_reset_and_colors(self):
        payload = {
            "model": {"id": "gemini-4-neon", "display_name": "Gemini Neon (High)"},
            "context_window": {"context_window_size": 1048576, "used_percentage": 25},
            "quota": {
                "gemini-weekly": {"remaining_fraction": 0.9378, "reset_in_seconds": 560580},
                "gemini-5h": {"remaining_fraction": 0.18, "reset_in_seconds": 10800},
                "gemini-daily": {"remaining_fraction": 0.05, "reset_in_seconds": 2700},
                "claude-5h": {"remaining_fraction": 0.50, "reset_in_seconds": 7200},
                "gemini-disabled": {"remaining_fraction": 0.10, "disabled": True},
                "gemini-missing": {"reset_in_seconds": 600},
            },
        }
        raw, lines = self.agy(payload)
        # Gemini model selects gemini-* buckets only, ordered 5h -> daily -> weekly.
        self.assertTrue(
            lines[1].endswith("· 5h 18% left (3h) · daily 5% left (45m) · weekly 94% left (6d)"),
            lines[1],
        )
        # Threshold colors: 18% left -> yellow, 5% left -> red, 94% left -> green.
        self.assertIn("\x1b[33m18% left", raw)
        self.assertIn("\x1b[31m5% left", raw)
        self.assertIn("\x1b[32m94% left", raw)
        self.assertNotIn("claude-5h", lines[1])
        self.assertNotIn("disabled", lines[1])
        self.assertNotIn("missing", lines[1])

    def test_quota_switches_family_for_claude_model_and_supports_remaining_amount(self):
        payload = {
            "model": {"id": "claude-sonnet", "display_name": "Claude Sonnet"},
            "context_window": {"used_percentage": 12},
            "quota": {
                "gemini-5h": {"remaining_fraction": 0.99, "reset_in_seconds": 18000},
                "claude-5h": {"remaining_fraction": 0.72, "reset_in_seconds": 3600},
                "claude-weekly": {"remaining_amount": 42, "reset_in_seconds": 172800},
            },
        }
        _, lines = self.agy(payload)
        self.assertTrue(lines[1].endswith("· 5h 72% left (1h) · weekly 42 left (2d)"), lines[1])

    def test_cost_and_activity_segments_render_only_when_present(self):
        payload = {
            "model": {"display_name": "Gemini Neon (Medium)"},
            "context_window": {"context_window_size": 1048576, "used_percentage": 75},
            "cost": {"total_usd": 0.4213, "estimated": True},
            "subagents": [
                {"name": "research", "role": "Reader", "status": "running"},
                {"name": "research", "role": "Done", "status": "completed"},
            ],
            "task_count": 2,
        }
        raw, lines = self.agy(payload)
        self.assertIn("\x1b[33m", raw)  # 75% compact is yellow
        self.assertIn("· ~$0.42", lines[1])
        self.assertIn("· 1 agent", lines[1])
        self.assertIn("· 2 tasks", lines[1])

        payload["cost"]["estimated"] = False
        payload["subagents"] = [{"name": "research", "status": "completed"}]
        payload["task_count"] = 0
        _, lines = self.agy(payload)
        self.assertIn("· $0.42", lines[1])
        self.assertNotIn("~$0.42", lines[1])
        self.assertNotIn("agent", lines[1])
        self.assertNotIn("task", lines[1])

    def test_git_dirty_and_ahead_counts_on_line_1(self):
        with tempfile.TemporaryDirectory(prefix="agy-statusline-") as td:
            root = Path(td).resolve()
            repo = root / "work"
            git(root, "init", "-q", "--bare", "-b", "main", str(root / "origin.git"))
            git(root, "init", "-q", "-b", "main", str(repo))
            (repo / "a.txt").write_text("1\n")
            git(repo, "add", "-A")
            git(repo, "commit", "-qm", "init")
            git(repo, "remote", "add", "origin", str(root / "origin.git"))
            git(repo, "push", "-q", "-u", "origin", "main")
            (repo / "a.txt").write_text("2\n")
            git(repo, "commit", "-qam", "two")
            (repo / "b.txt").write_text("new\n")
            payload = {
                "model": {"display_name": "Gemini Neon (High)"},
                "workspace": {"current_dir": str(repo)},
                "context_window": {"used_percentage": 5},
            }
            _, lines = self.agy(payload)
            self.assertEqual(lines[0], "[Gemini Neon (High)] work ⎇ main +1 ↑1")

    def test_malformed_input_and_terminal_escape_safety(self):
        # Empty or invalid JSON never crashes (Antigravity disables after 30 failures).
        for bad_raw in ("", "not json", "null", "[]"):
            with self.subTest(bad_raw=bad_raw):
                _, lines = self.agy(bad_raw)
                self.assertEqual(len(lines), 2, lines)

        # Control characters and bad numeric values are stripped/ignored safely.
        payload = {
            "model": {"display_name": "Neon\x1b]0;pwn\x07\nX"},
            "cycle_mode": "plan\x1b[31m",
            "context_window": {"used_percentage": "nan", "context_window_size": "bad"},
            "cost": {"total_usd": "inf"},
            "quota": {"bad\x1bkey": {"remaining_fraction": "oops", "reset_in_seconds": -5}},
        }
        raw, lines = self.agy(payload)
        self.assertNotIn("\x1b]0;", raw)
        self.assertNotIn("\x07", raw)
        self.assertEqual(len(lines), 2, lines)
        self.assertIn("0% compact", lines[1])


if __name__ == "__main__":
    unittest.main()
