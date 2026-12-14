"""kg end to end: each command run through main() on one small repo with code, tests, docs and a vault.

Run: python3 -m unittest discover -s skills/kg/tests   (about a second)
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "kg.py"
sys.path.insert(0, str(SCRIPT.parent))
import kg  # noqa: E402

FIXTURE = {
    "src/relay/client.py": (
        "import time\n\n\nclass Client:\n    def send(self, msg):\n        return self.retry(msg)\n\n"
        "    def retry(self, msg):\n        delay = delay_for(3)\n        time.sleep(delay)\n\n\n"
        "def delay_for(attempt):\n    return 2 ** attempt\n"),
    "src/web/routes.ts": "export function listOrders(req) {\n  return db.orders(req.user)\n}\n",
    "tests/test_client.py": "from relay.client import delay_for\n\n\ndef test_delay():\n    assert delay_for(1) == 2\n",
    "docs/design.md": "# Design\n\nThe relay retries.\n\n## Retry policy\n\nSee [the client](../src/relay/client.py) and "
                      "[budgets](#budgets).\n\n## Budgets\n\nTokens per run.\n\n```\n[not a link](nowhere.md)\n```\n",
    "kb/decisions.md": "# Decisions\n\n## Use exponential backoff\n\nDecided with [[design#Retry policy]].\n"
                       "Broken: [[no-such-note]] and [[design#Missing]] and [gone](gone.md).\n",
    "README.md": "# Relay\n\nStart at [design](docs/design.md#retry-policy). `[[not-a-link]]`\n",
    "src/build/steps.py": "def compile_step():\n    return 'delay'\n",   # a source folder named build
    "dist/bundle.js": "function delay(){}\n",                          # build output at the root
    "src/go/tabs.py": "class Tabbed:\n\tdef first(self):\n\t\treturn 1\n\n\tdef second(self):\n\t\treturn 2\n",
    "src/web/__tests__/routes.test.ts": "test('lists orders', () => listOrders(req))\n",  # a nested test folder
}


def run(*argv: str, root: Path) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = kg.main([*argv, "--root", str(root)])
    return code, out.getvalue(), err.getvalue()


def setUpModule():
    global TMP, ROOT
    TMP = tempfile.mkdtemp(prefix="kg-test-")
    ROOT = Path(TMP) / "repo"
    for rel, text in FIXTURE.items():
        (ROOT / rel).parent.mkdir(parents=True, exist_ok=True)
        (ROOT / rel).write_text(text)
    (ROOT / ".git").mkdir()
    (ROOT / "logo.png").write_bytes(b"\x89PNG\0\0binary")
    run("init", root=ROOT)


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


class Init(unittest.TestCase):
    def test_init_writes_one_root_kg_folder_from_the_repos_conventions(self):
        config = json.loads((ROOT / ".kg" / "kg.local.json").read_text())
        self.assertEqual((config["code"], config["tests"], config["docs"], config["vault"]),
                         (["src"], ["tests"], ["docs"], ["kb"]))
        self.assertEqual(config["exclude"], ["dist"])   # build output, listed where a person can see it
        self.assertIn("*", (ROOT / ".kg" / ".gitignore").read_text())   # .kg/ keeps itself out of git
        code, _, err = run("init", root=ROOT)
        self.assertEqual(code, 2)
        self.assertIn("already exists; edit it, or run `kg init --force`", err)

    def test_a_subfolder_uses_the_roots_kg_and_reads_write_nothing(self):
        self.assertEqual(kg.find_root(ROOT / "src" / "relay"), ROOT)
        before = sorted(p.relative_to(ROOT).as_posix() for p in ROOT.rglob("*"))
        for argv in (["find", "delay"], ["search", "retry"], ["outline", "docs/design.md"], ["links"]):
            run(*argv, root=ROOT)
        self.assertEqual(sorted(p.relative_to(ROOT).as_posix() for p in ROOT.rglob("*")), before)

    def test_a_broken_config_is_named_with_the_fix(self):
        bad = Path(TMP) / "bad"
        (bad / ".kg").mkdir(parents=True)
        (bad / ".kg" / "kg.local.json").write_text('{"code": "src"}')
        code, _, err = run("find", "x", root=bad)
        self.assertEqual(code, 2)
        self.assertIn("cannot be read (each key must hold a list of folders); fix it, or delete it", err)


class Find(unittest.TestCase):
    def test_every_hit_is_grouped_under_its_enclosing_definition_or_heading(self):
        code, out, _ = run("find", "delay", "--json", root=ROOT)
        self.assertEqual(code, 0)
        got = json.loads(out)
        where = {(g["path"], g["name"]): [h["line"] for h in g["hits"]] for g in got["results"]}
        self.assertEqual(where[("src/relay/client.py", "retry")], [9, 10])
        self.assertEqual(where[("src/relay/client.py", "delay_for")], [13])
        self.assertIn(("tests/test_client.py", "test_delay"), where)
        self.assertIn(("src/build/steps.py", "compile_step"), where)   # a folder named build is searched
        self.assertNotIn("dist/bundle.js", {p for p, _ in where})      # the excluded output is not
        self.assertEqual(got["total"], sum(len(v) for v in where.values()))   # the true total, nothing cut
        lanes = {g["path"]: g["lane"] for g in got["results"]}
        self.assertEqual((lanes["src/relay/client.py"], lanes["tests/test_client.py"]), ("code", "tests"))
        code, out, _ = run("find", "listOrders", "--in", "tests", root=ROOT)
        self.assertIn("src/web/__tests__/routes.test.ts", out)   # tests by convention, at any depth
        self.assertNotIn("src/web/routes.ts ", out)

    def test_lane_filter_regex_and_no_hit(self):
        code, out, _ = run("find", "delay", "--in", "tests", root=ROOT)
        self.assertEqual(code, 0)
        self.assertNotIn("src/relay", out)
        self.assertIn("3 hit(s) in 2 section(s)", out)
        self.assertEqual(run("find", r"def \w+_for", "--regex", root=ROOT)[0], 0)
        code, out, _ = run("find", "nothing-like-this", root=ROOT)
        self.assertEqual((code, out.strip()), (0, "0 hit(s) in 0 section(s)"))   # empty, and says so
        code, _, err = run("find", "(", "--regex", root=ROOT)
        self.assertEqual(code, 2)
        self.assertIn("does not compile", err)


class Outline(unittest.TestCase):
    def test_outline_lists_definitions_and_open_prints_one(self):
        code, out, _ = run("outline", "src/relay/client.py", "--json", root=ROOT)
        self.assertEqual(code, 0)
        self.assertEqual([r["name"] for r in json.loads(out)["results"]], ["Client", "send", "retry", "delay_for"])
        code, out, _ = run("open", "docs/design.md", "Retry policy", root=ROOT)
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("## Retry policy"))
        self.assertNotIn("Tokens per run", out)
        self.assertIn("def delay_for", run("open", "src/relay/client.py", "13", root=ROOT)[1])
        code, _, err = run("open", "docs/design.md", "Nope", root=ROOT)
        self.assertEqual(code, 2)
        self.assertIn("no section 'Nope' in docs/design.md; name one by title or line: Design (line 1)", err)
        code, _, err = run("outline", "../outside.md", root=ROOT)
        self.assertEqual(code, 2)
        self.assertIn("is not a file under", err)


class Search(unittest.TestCase):
    def test_a_definition_named_by_the_words_comes_first(self):
        code, out, _ = run("search", "delay", "for", "--json", root=ROOT)
        self.assertEqual(code, 0)
        first = json.loads(out)["results"][0]
        self.assertEqual((first["path"], first["name"], first["line"]), ("src/relay/client.py", "delay_for", 13))

    def test_sections_rank_by_text_and_a_miss_says_so(self):
        code, out, _ = run("search", "backoff", root=ROOT)
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("kb/decisions.md:3  Use exponential backoff  [vault]"), out)
        code, out, _ = run("search", "zebra", root=ROOT)
        self.assertEqual((code, out.strip()), (0, "kg: no section matches"))


class Links(unittest.TestCase):
    def test_every_broken_link_wikilink_and_anchor_is_named(self):
        self.assertEqual(run("links", "--check", root=ROOT)[0], 1)   # a gate fails on a broken link
        code, out, _ = run("links", "--json", root=ROOT)
        self.assertEqual(code, 0)
        broken = {(r["path"], r["target"], r["why"]) for r in json.loads(out)["results"]}
        self.assertEqual(broken, {
            ("kb/decisions.md", "[[no-such-note]]", "no such note"),
            ("kb/decisions.md", "[[design#Missing]]", "no heading #Missing"),
            ("kb/decisions.md", "gone.md", "no such file"),
        })   # links in code fences and inline code are not links; good anchors resolve

    def test_a_clean_folder_exits_0(self):
        code, out, _ = run("links", "docs", "--check", root=ROOT)
        self.assertEqual((code, out.strip()), (0, "every link resolves"))


class ReviewGaps(unittest.TestCase):
    """From S1's review, 2026-12-14."""

    def test_tab_indented_methods_sit_inside_their_class(self):
        code, out, _ = run("outline", "src/go/tabs.py", "--json", root=ROOT)
        got = {r["name"]: (r["level"], r["end"]) for r in json.loads(out)["results"]}
        self.assertEqual(got["Tabbed"][1], 6)                    # the class spans both methods
        self.assertGreater(got["first"][0], got["Tabbed"][0])

    def test_a_named_definition_is_found_however_many_sections_outrank_it(self):
        crowd = Path(TMP) / "crowd"
        (crowd / "notes").mkdir(parents=True)
        for n in range(80):   # many sections that say "retry delay" often
            (crowd / "notes" / f"n{n}.md").write_text(f"# Retry delay retry delay {n}\n\n" + "retry delay " * 20 + "\n")
        (crowd / "relay.py").write_text("def retry_delay():\n    return 1\n")
        code, out, _ = run("search", "retry", "delay", "--json", "--limit", "3", root=crowd)
        self.assertEqual(json.loads(out)["results"][0]["name"], "retry_delay")

    def test_init_json_has_the_shape_every_command_has(self):
        fresh = Path(TMP) / "fresh"
        (fresh / "src").mkdir(parents=True)
        code, out, _ = run("init", "--json", root=fresh)
        got = json.loads(out)
        self.assertEqual(set(got), {"command", "root", "total", "results", "skipped"})
        self.assertEqual(got["results"][0]["code"], ["src"])


class FinalReviewGaps(unittest.TestCase):
    """From step 7's final review, 2026-12-14."""

    def test_a_stray_kg_folder_in_a_subfolder_does_not_become_the_root(self):
        (ROOT / "docs" / ".kg").mkdir(exist_ok=True)   # an older tool's folder, with no kg.local.json
        self.addCleanup(lambda: (ROOT / "docs" / ".kg").rmdir())
        self.assertEqual(kg.find_root(ROOT / "docs"), ROOT)

    def test_links_in_one_lane_resolve_targets_anywhere(self):
        code, out, _ = run("links", "--in", "vault", "--json", root=ROOT)
        targets = {r["target"] for r in json.loads(out)["results"]}
        self.assertNotIn("[[design#Retry policy]]", targets)   # design.md is in docs, and it resolves
        self.assertIn("[[no-such-note]]", targets)

    def test_init_refuses_a_kg_link(self):
        linked = Path(TMP) / "linked"
        linked.mkdir()
        (linked / ".kg").symlink_to(Path(TMP))
        code, _, err = run("init", root=linked)
        self.assertEqual(code, 2)
        self.assertIn("is a link; kg writes only a real .kg/ folder", err)

    def test_init_refuses_a_link_inside_kg(self):
        for name in (".gitignore", "kg.local.json"):
            repo = Path(TMP) / f"inner-{name}"
            (repo / ".kg").mkdir(parents=True)
            outside = Path(TMP) / f"outside-{name}"
            outside.write_text("keep me\n")
            (repo / ".kg" / name).symlink_to(outside)
            code, _, err = run("init", "--force", root=repo)
            self.assertEqual(code, 2, name)
            self.assertIn("is a link", err)
            self.assertEqual(outside.read_text(), "keep me\n")   # the file the link points at is untouched

    def test_search_total_counts_every_match_not_only_the_printed_ones(self):
        got = json.loads(run("search", "retry", "--limit", "1", "--json", root=ROOT)[1])
        self.assertEqual(len(got["results"]), 1)
        self.assertGreater(got["total"], 1)


class Subfolder(unittest.TestCase):
    """From step 7's second final review: a person in a subfolder names files from where they stand."""

    def test_a_file_path_resolves_from_the_current_folder_first(self):
        r = subprocess.run([sys.executable, str(SCRIPT), "outline", "design.md"], cwd=ROOT / "docs",
                           capture_output=True, text=True, timeout=30, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Retry policy", r.stdout)
        r = subprocess.run([sys.executable, str(SCRIPT), "outline", "docs/design.md"], cwd=ROOT / "docs",
                           capture_output=True, text=True, timeout=30, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual(r.returncode, 0, r.stderr)   # and from the root, as before

    def test_links_paths_resolve_from_the_current_folder_and_a_path_matching_nothing_is_an_error(self):
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        for args in (["decisions.md"], ["."]):   # from kb/, naming the broken note or the folder
            r = subprocess.run([sys.executable, str(SCRIPT), "links", *args, "--check"], cwd=ROOT / "kb",
                               capture_output=True, text=True, timeout=30, env=env)
            self.assertEqual(r.returncode, 1, f"{args}: {r.stdout}{r.stderr}")
            self.assertIn("[[no-such-note]]", r.stdout)
        r = subprocess.run([sys.executable, str(SCRIPT), "links", "nosuchpath", "--check"], cwd=ROOT / "kb",
                           capture_output=True, text=True, timeout=30, env=env)
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn("nosuchpath matches no markdown file", r.stderr)


class CommandLine(unittest.TestCase):
    def test_a_person_runs_it_from_a_subfolder(self):
        r = subprocess.run([sys.executable, str(SCRIPT), "find", "listOrders"], cwd=ROOT / "src" / "web",
                           capture_output=True, text=True, timeout=30, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("src/web/routes.ts  in listOrders (line 1)", r.stdout)
        r = subprocess.run([sys.executable, str(SCRIPT), "--help"], capture_output=True, text=True, timeout=30)
        self.assertIn("Exit codes:", r.stdout)


if __name__ == "__main__":
    unittest.main()
