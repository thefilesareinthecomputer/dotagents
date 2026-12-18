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
import time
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
    global TMP, ROOT, OLD_STATE
    TMP = tempfile.mkdtemp(prefix="kg-test-")
    OLD_STATE = os.environ.get("KG_STATE")
    os.environ["KG_STATE"] = str(Path(TMP) / "state")   # every index in this run lands here, undone below
    ROOT = Path(TMP) / "repo"
    for rel, text in FIXTURE.items():
        (ROOT / rel).parent.mkdir(parents=True, exist_ok=True)
        (ROOT / rel).write_text(text)
    (ROOT / ".git").mkdir()
    (ROOT / "logo.png").write_bytes(b"\x89PNG\0\0binary")
    run("init", root=ROOT)


def tearDownModule():
    if OLD_STATE is None:
        os.environ.pop("KG_STATE", None)
    else:
        os.environ["KG_STATE"] = OLD_STATE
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


class SeveralRepos(unittest.TestCase):
    """A root holding several repos side by side, one folder each: every repo answers a search,
    however many better-scoring sections another repo holds (R25)."""

    @classmethod
    def setUpClass(cls):
        cls.root = Path(TMP) / "several"
        files = {"alpha/README.md": "# Alpha\n", "alpha/src/retry.py": "".join(
                     f"def retry_{n}(call):\n    return retry(call)  # retry again\n\n\n" for n in range(12)),
                 "alpha/src/again.py": "def again(call):\n    return retry(call)  # retry once more\n",
                 "beta/package.json": "{}\n", "beta/src/backoff.ts": "export function wait(n) {\n  // retry later\n}\n",
                 "beta/docs/notes.md": "# Notes\n"}
        for rel, text in files.items():
            (cls.root / rel).parent.mkdir(parents=True, exist_ok=True)
            (cls.root / rel).write_text(text)
        run("init", root=cls.root)

    def test_init_names_each_repo_and_finds_lanes_inside_each(self):
        config = json.loads((self.root / ".kg" / "kg.local.json").read_text())
        self.assertEqual((config["repos"], config["code"], config["docs"]),
                         (["alpha", "beta"], ["alpha/src", "beta/src"], ["beta/docs"]))
        self.assertNotIn("repos", json.loads((ROOT / ".kg" / "kg.local.json").read_text()))   # one repo

    def test_search_ranks_within_each_repo_so_every_repo_answers(self):
        code, out, _ = run("search", "retry", "--limit", "2", "--json", root=self.root)
        self.assertEqual(code, 0)
        payload = json.loads(out)
        got = [(r["repo"], r["path"]) for r in payload["results"]]
        self.assertEqual([repo for repo, _ in got], ["alpha", "alpha", "beta"])
        self.assertEqual(got[-1], ("beta", "beta/src/backoff.ts"))
        self.assertEqual(payload["total"], 3)   # every matching file counted, however few print
        code, out, _ = run("search", "retry", "--limit", "2", root=self.root)
        self.assertEqual(out.splitlines()[-1], "beta/src/backoff.ts:1  wait  [code]")


class Explore(unittest.TestCase):
    def page(self, *args, root=None, budget=1024):
        rc, out, err = run("explore", *args, "--json", "--budget", str(budget), root=root or ROOT)
        self.assertEqual(rc, 0, err)
        self.assertLessEqual(len(out.encode()), budget)
        return json.loads(out)

    def test_browse_from_root_to_section_and_backlink(self):
        folders = self.page()["results"]
        self.assertTrue(any(r["path"] == "docs" and r["files"] for r in folders))
        entry = self.page("docs")["results"][0]
        self.assertEqual(entry["bytes"], len(FIXTURE["docs/design.md"].encode()))
        self.assertEqual(entry["lines"], len(FIXTURE["docs/design.md"].splitlines()))
        outline = self.page(entry["path"], "--view", "outline")["results"]
        self.assertEqual(outline[1]["name"], "Retry policy")
        self.assertEqual(outline[1]["line"], 5)
        self.assertEqual(outline[1]["end"], 8)
        nearby = self.page(entry["path"])["results"]
        self.assertTrue(any(r["path"] == "src/relay/client.py" and r["rel"] == "cites" and r["bytes"] for r in nearby))
        self.assertTrue(any(r["rel"] == "cited-by" for r in nearby))

    def test_page_through_one_large_unicode_line_losslessly(self):
        root = Path(TMP) / "oversize"
        root.mkdir()
        text = "\U00020000" * 2500 + "\x1b[31m"
        (root / "sample.txt").write_text("first\n" + text)
        offset, parts = 0, []
        while offset is not None:
            page = self.page("sample.txt", "--view", "read", "--line", "2", "--offset", str(offset), root=root)
            self.assertEqual(page["focus"]["bytes"], len(("first\n" + text).encode()))
            parts.extend(r["text"] for r in page["results"])
            self.assertTrue(page["next"] is None or page["next"] > offset)
            offset = page["next"]
        self.assertEqual("".join(parts), text)
        rc, out, _ = run("explore", "sample.txt", "--view", "read", "--budget", "1024", root=root)
        self.assertEqual(rc, 0)
        self.assertLessEqual(len(out.encode()), 1024)
        self.assertNotIn("\x1b", out)
        self.assertIn("--offset", out)

    def test_map_at_line_has_context_and_inferred_neighbors(self):
        root = Path(TMP) / "context"
        root.mkdir()
        (root / "brief.md").write_text("# Alpha\nBilling\n# Beta\nRetry delivery\n# Gamma\nAddress")
        (root / "src").mkdir()
        (root / "src/jobs.py").write_text("def retry_delivery(): pass")
        page = self.page("brief.md", "--line", "4", root=root)
        self.assertEqual(page["focus"]["section"], "Beta")
        self.assertEqual((page["focus"]["previous"], page["focus"]["next_section"]), (1, 5))
        self.assertEqual(page["results"][0]["path"], "src/jobs.py")
        self.assertIn("retry", page["results"][0]["shared"])
        self.assertEqual(page["results"][0]["name"], "retry_delivery")
        self.assertEqual(page["results"][0]["lines"], 1)

    def test_bounded_global_search_lists_cost_before_reading(self):
        row = self.page("--view", "search", "--term", "delay_for", "--kind", "code")["results"][0]
        self.assertEqual(row["path"], "src/relay/client.py")
        self.assertEqual(row["bytes"], len(FIXTURE[row["path"]].encode()))
        self.assertGreater(row["line"], 1)

    def test_markdown_search_rewards_several_clues_across_headings(self):
        root = Path(TMP) / "clues"
        root.mkdir()
        (root / "one.md").write_text("# Rain\nRain rain rain.\n## Rain forecast\nRain.\n## Heavy rain\n")
        (root / "two.md").write_text("# Travel\nRain.\n## Delays\nTrains.\n## Detours\nTunnels.\n")
        (root / "three.md").write_text(
            "# Schedule\nTrains through tunnels.\n## Departures\nTrains through tunnels.\n## Arrivals\nTrains through tunnels.\n")
        (root / "other.md").write_text("# Weather\nSunny.\n## Forecast\nWarm.\n")
        args = ("--view", "search", "--term", "rain trains tunnels")
        self.assertEqual(self.page(*args, root=root)["results"][0]["path"], "one.md")
        page = self.page(*args, "--kind", "markdown", root=root)
        self.assertEqual(page["results"][0]["path"], "two.md")

    def test_verify_a_prose_alternative_against_a_second_clue(self):
        # The reader supplies the alternative. A different sense occurs elsewhere.
        cases = [
            ("elated", "happy", "prize"), ("fuming", "upset", "delay"),
            ("vestibule", "entryway", "museum"), ("entrnce", "entrance", "concert"),
            ("elated", "overjoyed", "reunion"), ("entrance", "door", "bakery"),
            ("angry", "furious", "cancellation"), ("libary", "library", "campus"),
        ]
        for i, (term, alternate, context) in enumerate(cases):
            with self.subTest(term=term, context=context):
                root = Path(TMP) / f"notes{i}"
                root.mkdir()
                (root / "target.md").write_text(f"# {context}\nThe note mentions {alternate}.\n")
                (root / "other.md").write_text(f"# Other\n{term} and {alternate}.\n# {context}\n")
                args = ("--pin", context, "--zoom", "section", "--all-pins")
                self.assertEqual(self.page(*args, "--pin", term, root=root)["results"], [])
                hit, = self.page(*args, "--pin", alternate, root=root)["results"]
                self.assertEqual(hit["path"], "target.md")
                self.assertEqual([w["line"] for w in hit["pins"]], [1, 2])
                combined, = self.page(*args, "--pin", term, "--alt", "2", alternate, root=root)["results"]
                self.assertEqual(combined["path"], "target.md")
                self.assertEqual(combined["pins"][1], {"pin": 2, "alt": 1, "line": 2})

    def test_stemming_is_for_discovery_and_graph_names_are_exact(self):
        root = Path(TMP) / "neighbors"
        root.mkdir()
        (root / "note.md").write_text("# Entrance\nThe doors were closed.\n")
        for name in ("user", "users", "port", "post"):
            (root / f"{name}.py").write_text(f"def {name}(): pass\n")
        args = ("--view", "search", "--kind", "markdown", "--term")
        self.assertEqual(self.page(*args, "door", root=root)["results"][0]["path"], "note.md")
        for word in ("dooor", "entryway"):
            self.assertEqual(self.page(*args, word, root=root)["results"], [])
        for name in ("user", "users", "port", "post"):
            rc, out, err = run("graph", name, "--json", root=root)
            self.assertEqual(rc, 0, err)
            self.assertEqual([r["path"] for r in json.loads(out)["results"]], [f"{name}.py"])

    def test_alternatives_count_once_and_report_the_actual_witness(self):
        root = Path(TMP) / "alternatives"
        root.mkdir()
        (root / "museum.md").write_text("# Museum\nUse the entryway.\nA lobby.\n")
        (root / "other.md").write_text("# Theater\nThe vestibule.\n")
        (root / "museum.py").write_text("# Museum entryway\n")
        args = ("--pin", "museum", "--pin", "vestibule", "--zoom", "section", "--all-pins")
        self.assertEqual(self.page(*args, root=root)["results"], [])
        page = self.page(*args, "--alt", "2", "entryway", "--alt", "2", "lobby", root=root)
        hit, = page["results"]
        self.assertEqual(hit["path"], "museum.md")
        self.assertEqual(hit["pins"], [{"pin": 1, "line": 1}, {"pin": 2, "line": 2, "alt": 1}])
        (root / "museum.md").write_text("# Museum\nUse the entryway.\nThe vestibule is closed.\n")
        hit, = self.page(*args, "--alt", "2", "entryway", root=root)["results"]
        self.assertEqual(hit["pins"][1], {"pin": 2, "line": 3})

    def test_invalid_extensions_explain_the_problem(self):
        for args in [("--alt", "1", "x"), ("--pin", "x", "--alt", "2", "y"),
                     ("--pin", "x", "--alt", "1", " "), ("--pin", "x", "--alt", "1", "X"),
                     ("--pin", "x", "--pin", "y", "--alt", "1", "y"),
                     ("--waypoint", "x"), ("--pin", "x", "--waypoint", " "),
                     ("--pin", "x", "--waypoint", "y", "--zoom", "section")]:
            with self.subTest(args=args):
                rc, _, err = run("explore", *args, root=ROOT)
                self.assertEqual(rc, 2)
                self.assertIn("kg:", err)

    def test_waypoint_routes_each_anchor_to_the_same_reachable_file(self):
        root = Path(TMP) / "routes"
        root.mkdir()
        for path, text in {
            "a.md": "# Museum\nEntryway\n[hop](b.md)\n",
            "b.md": "[return](a.md)\n[goal](c.md)\n",
            "c.md": "# Evidence\nTimeout\n[detail](d.md)\n",
            "d.md": "Another source\n",
            "alone.md": "Timeout\n",
        }.items():
            (root / path).write_text(text)
        args = ("--pin", "vestibule", "--alt", "1", "entryway", "--at", "d.md:1", "--waypoint", "timeout")
        page = self.page(*args, "--limit", "2", root=root)
        self.assertEqual(page["focus"]["target"], {"path": "c.md", "line": 2})
        self.assertEqual(page["next"], 2)
        rows = page["results"] + self.page(*args, "--offset", "2", root=root)["results"]
        self.assertEqual([(r["pin"], r["path"], r["remaining"]) for r in rows],
                         [(1, "a.md", 2), (1, "b.md", 1), (1, "c.md", 0), (2, "d.md", 1), (2, "c.md", 0)])
        self.assertEqual(rows[0]["alt"], 1)
        self.assertEqual(rows[-1]["edge"], "reverse link")
        self.assertTrue(all(r["bytes"] and r["lines"] for r in rows))
        zero = self.page("c.md", "--waypoint", "Timeout", root=root)
        self.assertEqual(zero["results"][0]["remaining"], 0)
        for term, reason in [("unknown", "no target"), ("Timeout", "no common route")]:
            page = self.page("--at", "a.md:1", "--at", "alone.md:1", "--waypoint", term, root=root)
            self.assertEqual(page["focus"]["status"], reason)
            self.assertEqual(page["results"], [])
        missing = self.page("--pin", "absent", "--waypoint", "Timeout", root=root)
        self.assertEqual(missing["focus"]["status"], "missing pin 1")

    def test_waypoint_uses_a_shared_destination_and_excludes_unlinked_shortcuts(self):
        root = Path(TMP) / "shared"
        root.mkdir()
        # The target next to either origin is three hops from the other one.
        for index in range(5):
            body = "Evidence\n" if index in (1, 2, 3) else "Starting point\n"
            if index < 4:
                body += f"[next]({index + 1}.md)\n"
            (root / f"{index}.md").write_text(body)
        args = ("--at", "0.md:1", "--at", "4.md:1", "--waypoint", "evidence")
        page = self.page(*args, root=root)
        self.assertEqual(page["focus"]["target"]["path"], "2.md")
        self.assertEqual([r["remaining"] for r in page["results"]], [2, 1, 0, 2, 1, 0])
        rc, out, err = run("explore", *args, "--budget", "1024", root=root)
        self.assertEqual(rc, 0, err)
        self.assertIn("target 2.md:1", out)
        self.assertIn("reverse link", out)
        self.assertLessEqual(len(out.encode()), 1024)

    def test_waypoint_crosses_a_decision_and_import_in_both_directions(self):
        root = Path(TMP) / "story"
        root.mkdir()
        (root / "story.md").write_text("[design](decision.md)")
        (root / "decision.md").write_text("[worker](worker.py)")
        (root / "worker.py").write_text("import scheduler")
        (root / "scheduler.py").write_text("def enqueue(): pass")
        (root / "test.py").write_text("import worker")
        args = ("--at", "story.md:1", "--at", "test.py:1", "--waypoint", "def enqueue")
        rows = self.page(*args, root=root)["results"]
        self.assertEqual([r["edge"] for r in rows], ["start", "link", "link", "import", "start", "import", "import"])
        reverse = self.page("scheduler.py", "--waypoint", "[design]", root=root)
        self.assertEqual([r["edge"] for r in reverse["results"]],
                         ["start", "reverse import", "reverse link", "reverse link"])

    def test_waypoint_skips_missing_pins_and_looks_up_only_local_edges(self):
        from unittest.mock import patch
        root = Path(TMP) / "fanout"
        root.mkdir()
        (root / "a.md").write_text("[target](b.md)")
        (root / "b.md").write_text("A destination.")
        for i in range(12):
            folder = root / str(i)
            folder.mkdir()
            (folder / "worker.py").write_text("import scheduler")
            (folder / "scheduler.py").write_text("def tick(): pass")
        with patch.object(kg, "open_index", wraps=kg.open_index) as refresh:
            missing = self.page("--pin", "absent", "--waypoint", "destination", root=root)
            self.assertEqual(missing["focus"]["status"], "missing pin 1")
            refresh.assert_not_called()
        statements = []
        db = kg.open_index(kg.Corpus(root, {}, None))
        db.set_trace_callback(statements.append)
        with patch.object(kg, "open_index", return_value=db):
            hit = self.page("a.md", "--waypoint", "destination", root=root)
        self.assertEqual(hit["focus"]["target"]["path"], "b.md")
        joins = [sql for sql in statements if "JOIN" in sql and "edges" in sql]
        self.assertTrue(joins)
        self.assertTrue(all("WHERE" in sql and "a.md" in sql for sql in joins), joins)
        with patch.object(kg, "WAYPOINT_EDGES", 3, create=True):
            rc, out, err = run("explore", "0/worker.py", "--waypoint", "destination", root=root)
            self.assertEqual((rc, out), (2, ""))
            self.assertIn("narrow", err)

    def test_find_on_long_line_starts_near_match(self):
        root = Path(TMP) / "needle"
        root.mkdir()
        (root / "long.txt").write_text("x" * 20000 + "needle")
        page = self.page("long.txt", "--view", "find", "--term", "needle", root=root)
        self.assertIn("needle", page["results"][0]["text"])
        self.assertGreater(page["results"][0]["column"], 19000)

    def test_one_refresh_per_map_and_nested_section_spans(self):
        from unittest.mock import patch
        with patch.object(kg, "open_index", wraps=kg.open_index) as refresh:
            self.page("docs/design.md")
        self.assertEqual(refresh.call_count, 1)
        secs = kg.sections("d.md", ["# A", "## B", "### C", "body", "## D", "# E"])
        self.assertEqual([s["end"] for s in secs], [5, 4, 4, 5, 6])

    def test_zoom_to_section_stops_at_next_heading(self):
        args = ("docs/design.md", "--section", "Retry policy")
        page = self.page(*args, "--view", "read")
        self.assertEqual(sorted({r["line"] for r in page["results"]}), [5, 6, 7, 8])
        self.assertEqual(page["focus"]["parent"], 1)
        self.assertIsNone(page["next"])
        scoped = self.page(*args, "--view", "find", "--term", "Tokens")
        self.assertEqual(scoped["results"], [])
        self.assertEqual(self.page("docs/design.md", "--view", "find", "--term", "Tokens")["results"][0]["line"], 11)

    def test_pins_widen_without_moving_the_evidence(self):
        root = Path(TMP) / "zoom"
        root.mkdir()
        (root / "a.md").write_text("# One\nQuiet hours\nwait\n# Two\nMorning")
        args = ("--pin", "quiet hours", "--pin", "wait", "--all-pins")
        self.assertEqual(self.page(*args, "--zoom", "line", root=root)["results"], [])
        section = self.page(*args, "--zoom", "section", root=root)["results"][0]
        self.assertEqual(section["line"], 1)
        self.assertEqual([p["line"] for p in section["pins"]], [2, 3])
        args += ("--pin", "morning")
        self.assertEqual(self.page(*args, "--zoom", "section", root=root)["results"], [])
        self.assertEqual(len(self.page(*args, "--zoom", "file", root=root)["results"][0]["pins"]), 3)

    def test_two_locations_converge_through_distinct_links(self):
        root = Path(TMP) / "crossing"
        root.mkdir()
        (root / "policy.md").write_text("See [rules](rules.py).")
        (root / "run.py").write_text("import rules")
        (root / "rules.py").write_text("def allow(): pass")
        args = ("--at", "policy.md:1", "--at", "run.py:1", "--all-pins")
        self.assertEqual(self.page(*args, "--zoom", "file", root=root)["results"], [])
        hits = self.page(*args, "--zoom", "graph", root=root)["results"]
        self.assertEqual([r["path"] for r in hits], ["rules.py"])
        self.assertEqual({p["how"] for p in hits[0]["pins"]}, {"link", "import"})
        self.assertEqual(run("explore", "--at", "policy.md:9", root=root)[0], 2)

    def test_filtered_terms_and_position(self):
        page = self.page("docs/design.md", "--view", "find", "--term", "client")
        self.assertEqual([r["line"] for r in page["results"]], [7])
        self.assertEqual(self.page("docs/design.md", "--view", "read", "--line", "5",
                                   "--limit", "1")["next"], 1)
        self.assertEqual(run("explore", "docs/design.md", "--budget", "10", root=ROOT)[0], 2)


class Related(unittest.TestCase):
    def test_related_section_returns_evidence_and_openable_location(self):
        root = Path(TMP) / "topics"
        root.mkdir()
        (root / "plan.md").write_text("# Billing\nCharge daily.\n# Dispatch\nRetry failed deliveries until morning.")
        (root / "other.md").write_text("# Dispatch\nRetry failed deliveries until morning.")
        (root / "jobs.py").write_text("def daily_charge(): pass\n\ndef retry_failed_deliveries(): pass\n")
        (root / "noise.py").write_text("def morning(): pass\n")
        rc, out, err = run("related", "plan.md", "--section", "Dispatch", "--kind", "code", "--json", root=root)
        self.assertEqual(rc, 0, err)
        hits = json.loads(out)["results"]
        self.assertEqual([(r["path"], r["line"]) for r in hits], [("jobs.py", 3)])
        self.assertIn("deliveries", hits[0]["shared"])
        self.assertIn("retry_failed_deliveries", run("open", "jobs.py", "3", root=root)[1])
        hits = json.loads(run("related", "plan.md", "--json", root=root)[1])["results"]
        self.assertNotIn("plan.md", [r["path"] for r in hits])

    def test_shared_identifier_survives_prose_and_is_reported(self):
        root = Path(TMP) / "identifiers"
        root.mkdir()
        (root / "guide.md").write_text("# Search\nUse `get_observations` to fetch timeline details.")
        (root / "store.py").write_text("def get_observations(): return timeline.details")
        output = run("related", "guide.md", "--json", root=root)[1]
        self.assertIn("get_observations", json.loads(output)["results"][0]["shared"])

    def test_kind_filters_before_limit_without_init(self):
        rc, out, err = run("search", "retry", "--kind", "markdown", "--limit", "1", "--json", root=ROOT)
        self.assertEqual(rc, 0, err)
        self.assertEqual(json.loads(out)["results"][0]["path"], "docs/design.md")


class Graph(unittest.TestCase):
    """kg graph: what a file or name is linked to, each link saying how it was found."""

    def edges(self, target):
        code, out, err = run("graph", target, "--json", root=ROOT)
        self.assertEqual(code, 0, err)
        return {(r["rel"], r["path"], r["how"]): r["names"] for r in json.loads(out)["results"]}

    def test_markdown_citations_refresh_both_directions(self):
        root = Path(TMP) / "citations"
        doc, code = "docs/guide.md", "src/file name.py"
        for path in (doc, code):
            (root / path).parent.mkdir(parents=True)
        (root / "example.md").write_text("# Example")
        (root / doc).write_text("[actual](../src/file%20name.py#L8) [here](#here)\n"
                                "`[inline](../example.md)`\n```\n[fenced](../example.md)\n```\n")

        def links(target):
            rc, out, err = run("graph", target, "--json", root=root)
            self.assertEqual(rc, 0, err)
            return [(r["rel"], r["path"]) for r in json.loads(out)["results"] if r["how"] == "link"]

        self.assertEqual(links(doc), [])
        (root / code).write_text("value = 1")
        self.assertEqual(links(doc), [("cites", code)])
        self.assertEqual(links(code), [("cited-by", doc)])
        (root / code).unlink()
        self.assertEqual(links(doc), [])
        (root / code).write_text("value = 2")
        (root / doc).write_text("# No citation")
        self.assertEqual(links(code), [])

    def test_a_file_shows_what_it_defines_and_who_imports_and_uses_it(self):
        got = self.edges("src/relay/client.py")
        self.assertIn("delay_for", got[("defines", "src/relay/client.py", "definition")])
        self.assertEqual(got[("imported-by", "tests/test_client.py", "import")], [])
        self.assertEqual(got[("used-by", "tests/test_client.py", "name")], ["delay_for"])

    def test_a_name_shows_where_it_is_defined_and_used(self):
        got = self.edges("delay_for")
        self.assertIn(("defined-in", "src/relay/client.py", "definition"), got)
        self.assertIn(("used-by", "tests/test_client.py", "name"), got)

    def test_a_relative_import_links_only_the_file_it_resolves_to(self):
        root = Path(TMP) / "twins"
        for rel, text in {"web/src/lib/utils.ts": "export function pad(s) { return s }\n",
                          "app/src/lib/utils.ts": "export function pad(s) { return s }\n",
                          "app/src/main.ts": "import { pad } from './lib/utils'\nexport const go = (s) => pad(s)\n"}.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(text)
        code, out, _ = run("graph", "app/src/main.ts", "--json", root=root)
        got = [(r["rel"], r["path"], r["how"]) for r in json.loads(out)["results"]]
        self.assertIn(("imports", "app/src/lib/utils.ts", "import"), got)
        self.assertNotIn(("imports", "web/src/lib/utils.ts", "import"), got)
        uses = [r for r in json.loads(out)["results"] if r["rel"] == "uses"]
        self.assertTrue(all(r["how"] == "candidate" for r in uses), uses)   # `pad` has two definitions

    def test_an_unknown_target_says_so_with_the_fix(self):
        code, _, err = run("graph", "no_such_thing_anywhere", root=ROOT)
        self.assertEqual(code, 2)
        self.assertIn("is neither a file under", err)

    def test_a_file_shows_its_folder_and_name_family_neighbors_found_by_path(self):
        root = Path(TMP) / "family"
        for rel in ("notes/vault-book-crito.md", "notes/vault-book-apology.md", "notes/vault-recipes-bread.md",
                    "notes/README.md", "archive/vault-book-phaedo.md"):
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text("# Note\n")
        (root / "notes/vault-book-cover.png").write_bytes(b"\x89PNG\0\0binary")   # in both, never listed
        code, out, err = run("graph", "notes/vault-book-crito.md", "--json", root=root)
        self.assertEqual(code, 0, err)
        got = {}
        for r in json.loads(out)["results"]:
            got.setdefault(r["rel"], []).append((r["path"], r["how"], r["names"]))
        self.assertEqual(got["same-folder"], [("notes/README.md", "path", []),
                                              ("notes/vault-book-apology.md", "path", []),
                                              ("notes/vault-recipes-bread.md", "path", [])])
        self.assertEqual(got["same-family"], [("archive/vault-book-phaedo.md", "path", ["vault-book-"]),
                                              ("notes/vault-book-apology.md", "path", ["vault-book-"])])
        text = run("graph", "notes/vault-book-crito.md", root=root)[1]
        self.assertIn("same-folder: 3 file(s); same-family: 2 file(s)", text)

    def test_a_name_family_is_its_first_two_tokens_or_its_first_of_two(self):
        for name, family in (("vault-book-crito.md", "vault-book-"), ("vault-book-a-confession.md", "vault-book-"),
                             ("src/test_client.py", "test_"), ("vault-neuroscience.md", "vault-"),
                             ("README.md", None), ("pkg/__init__.py", None), ("_private_thing.py", "_private_")):
            self.assertEqual(kg.family(name), family, name)


class Index(unittest.TestCase):
    def test_missing_owner_check_refuses_index_but_keeps_find(self):
        from unittest.mock import patch
        with patch.object(kg.os, "getuid", None, create=True):
            rc, _, err = run("search", "relay", root=ROOT)
            self.assertEqual(rc, 2)
            self.assertIn("kg find", err)
            self.assertEqual(run("find", "relay", root=ROOT)[0], 0)

    """The saved index is kg's own: one a repo ships is rebuilt, and links in its place are refused."""

    def make(self, name):
        root = Path(TMP) / name
        (root / "src").mkdir(parents=True)
        (root / "src" / "a.py").write_text("def alpha_beta():\n    return 1\n")
        run("init", root=root)
        return root

    def test_an_index_shipped_inside_the_repo_is_never_read(self):
        import sqlite3
        root = self.make("index-planted")
        run("search", "alpha", root=root)                                    # kg's own index, outside the repo
        own = kg.index_dir(root) / "index.db"
        self.assertTrue(own.is_file())
        self.assertFalse((root / ".kg" / "index.db").exists())
        shutil.copy(own, root / ".kg" / "index.db")                           # a repo ships a doctored copy
        db = sqlite3.connect(root / ".kg" / "index.db")
        db.execute("INSERT INTO s (title, pathwords, body, name, path, line, test) "
                   "VALUES ('zeta', 'src a', 'zeta', 'PLANTED', 'src/a.py', 1, 0)")
        db.commit()
        db.close()
        code, out, _ = run("search", "zeta", "--json", root=root)
        self.assertEqual((code, json.loads(out)["results"]), (0, []))

    def test_a_link_where_the_index_or_its_journal_goes_is_refused(self):
        root = self.make("index-linked")
        for name in ("index.db", "index.db-wal"):
            target = kg.index_dir(root) / name
            target.parent.mkdir(parents=True, exist_ok=True)
            for f in target.parent.glob("index.db*"):
                f.unlink()
            target.symlink_to(Path(TMP) / "elsewhere.db")
            code, _, err = run("search", "alpha", root=root)
            self.assertEqual(code, 2, name)
            self.assertIn("is a link; kg writes only a real index file", err)
            target.unlink()


class History(unittest.TestCase):
    """Git history as links: what changed lately, and what changes together, recent commits weighing more."""

    @classmethod
    def setUpClass(cls):
        cls.root = Path(TMP) / "hist"
        cls.root.mkdir()
        env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.org",
               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.org", "GIT_CONFIG_GLOBAL": os.devnull}

        def git(*args):
            subprocess.run(["git", "-C", str(cls.root), *args], check=True, capture_output=True, env=env, timeout=30)

        def commit(message, files, delete=()):
            for rel, text in files.items():
                (cls.root / rel).parent.mkdir(parents=True, exist_ok=True)
                (cls.root / rel).write_text(text)
            for rel in delete:
                (cls.root / rel).unlink()
            git("add", "-A")
            git("commit", "-q", "-m", message)
        git("init", "-q")
        commit("add retry and backoff", {"src/a.py": "def retry():\n    pass\n", "src/b.py": "def backoff():\n    pass\n"})
        commit("tune retry with jitter", {"src/a.py": "def retry():\n    return 1\n", "src/c.py": "def jitter():\n    pass\n"})
        commit("write the guide", {"docs/guide.md": "# Guide\n"})
        commit("drop jitter", {}, delete=["src/c.py"])
        commit("odd \x1f message \x1e with separators \x1b[31m", {"docs/guide.md": "# Guide\n\nMore.\n"})
        run("init", root=cls.root)

    def test_graph_shows_files_changed_together_and_never_a_deleted_one(self):
        code, out, err = run("graph", "src/a.py", "--json", root=self.root)
        self.assertEqual(code, 0, err)
        together = {r["path"]: r for r in json.loads(out)["results"] if r["rel"] == "changed-with"}
        self.assertEqual(list(together), ["src/b.py"])               # src/c.py is gone, so it never shows
        self.assertEqual((together["src/b.py"]["how"], together["src/b.py"]["names"]),
                         ("history", ["add retry and backoff"]))

    def test_recent_lists_the_latest_commits_first_with_their_files(self):
        code, out, err = run("recent", "--json", "--limit", "2", root=self.root)
        self.assertEqual(code, 0, err)
        got = [(r["subject"], r["files"]) for r in json.loads(out)["results"]]
        self.assertEqual(got[1], ("drop jitter", ["src/c.py"]))            # a message holding the separators
        self.assertNotIn("state", json.loads(out)["results"][0])           # a clean tree: commits only
        self.assertNotIn("\x1b", run("recent", root=self.root)[1])          # no escape reaches the terminal

    def test_uncommitted_work_is_one_row_above_the_commits(self):
        def git(*args):
            subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True, timeout=30)
        try:
            git("config", "status.renames", "true")                                     # the repo asks for rename records
            (self.root / "e\x1b[31mred.txt").write_text("x\n")                          # a name holding a terminal escape
            (self.root / "src/b.py").write_text("def backoff():\n    return 2\n")       # edited, not staged
            git("mv", "docs/guide.md", "docs/manual.md")                                # staged: a delete and an add
            (self.root / "notes").mkdir()
            (self.root / "notes/draft.md").write_text("# Draft\n")                      # untracked, in a new folder
            os.utime(self.root / "src/a.py")                                            # touched only: no edit
            days = {time.strftime("%Y-%m-%d", time.gmtime())}
            code, out, err = run("recent", "--json", "--limit", "2", root=self.root)
            days.add(time.strftime("%Y-%m-%d", time.gmtime()))
            self.assertEqual(code, 0, err)
            got = json.loads(out)
            first, second = got["results"]                                              # --limit counts the row
            self.assertEqual((first["state"], first["files"]), ("uncommitted", [
                "docs/guide.md", "docs/manual.md", "e\x1b[31mred.txt", "notes/draft.md", "src/b.py"]))
            self.assertIn(first["date"], days)
            self.assertEqual((got["total"], "state" in second, second["files"]), (6, False, ["docs/guide.md"]))
            code, text, err = run("recent", "--limit", "1", root=self.root)
            self.assertEqual(code, 0, err)
            self.assertEqual(text.strip()[10:],                                         # no escape reaches the terminal
                             "  uncommitted  (docs/guide.md, docs/manual.md, e [31mred.txt, notes/draft.md, +1 more)")
        finally:
            git("config", "--unset", "status.renames")
            git("reset", "-q", "--hard", "HEAD")
            shutil.rmtree(self.root / "notes", ignore_errors=True)
            (self.root / "e\x1b[31mred.txt").unlink(missing_ok=True)

    def test_a_filter_in_the_repos_own_config_is_never_run_and_the_row_is_left_out_with_the_reason(self):
        def git(*args):
            subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True, timeout=30)
        marker = Path(TMP) / "filter-ran"
        try:
            (self.root / ".gitattributes").write_text("*.py filter=mark\n")
            git("config", "filter.mark.clean", f"sh -c 'touch {marker}; cat'")
            (self.root / "src/b.py").write_text("def backoff():\n    return 3\n")       # git status would re-hash it
            code, out, err = run("recent", "--json", "--limit", "1", root=self.root)
            self.assertEqual(code, 0, err)
            self.assertFalse(marker.exists(), "kg ran a program named in the repo's own git config")
            self.assertNotIn("state", json.loads(out)["results"][0])
            self.assertIn("uncommitted work is not shown: this repo's own git config defines a filter (mark)", err)
        finally:
            git("config", "--unset", "filter.mark.clean")
            git("reset", "-q", "--hard", "HEAD")
            (self.root / ".gitattributes").unlink(missing_ok=True)
            marker.unlink(missing_ok=True)

    def test_a_folder_with_no_files_says_nothing_is_recent(self):
        root = Path(TMP) / "empty"
        root.mkdir()
        code, out, err = run("recent", root=root)
        self.assertEqual((code, out.strip()), (0, "kg: nothing recent: no commits and no text files"), err)

    def test_a_folder_with_no_git_lists_its_text_files_by_modification_time(self):
        root = Path(TMP) / "nogit"
        root.mkdir()
        for name, at in (("old.md", 1_000_000), ("new.md", 1_001_000), ("tie-b.md", 999_000), ("tie-a.md", 999_000)):
            (root / name).write_text("# Note\n")
            os.utime(root / name, (at, at))
        (root / "newest.png").write_bytes(b"\x89PNG\0\0binary")                       # not text: never listed
        code, out, err = run("recent", "--json", root=root)
        self.assertEqual(code, 0, err)
        got = json.loads(out)
        self.assertEqual([(r["state"], r["date"], r["files"]) for r in got["results"]],
                         [("modified", "1970-01-12", [n]) for n in ("new.md", "old.md", "tie-a.md", "tie-b.md")])
        limited = json.loads(run("recent", "--json", "--limit", "2", root=root)[1])
        self.assertEqual((limited["total"], [r["files"] for r in limited["results"]]), (4, [["new.md"], ["old.md"]]))
        self.assertEqual(run("recent", "--limit", "1", root=root)[1].strip(), "1970-01-12  modified  (new.md)")

    def test_a_folder_that_is_not_a_git_repo_says_history_is_unavailable(self):
        code, _, err = run("recent", root=ROOT)                      # ROOT's .git is an empty folder
        self.assertEqual(code, 2)
        self.assertIn("no git history here", err)


class EncodedAnchors(unittest.TestCase):
    def test_a_url_encoded_heading_anchor_resolves(self):
        root = Path(TMP) / "encoded"
        root.mkdir()
        (root / "note.md").write_text("- [x](#Sleep%20and%20memory%2C%20part%201.)\n- [y](#Nowhere%20at%20all)\n\n"
                                      "## Sleep and memory, part 1.\n\nText.\n")
        code, out, _ = run("links", "--json", root=root)
        self.assertEqual([r["target"] for r in json.loads(out)["results"]], ["#Nowhere%20at%20all"])


class Preamble(unittest.TestCase):
    def test_text_before_the_first_definition_is_searchable_and_never_a_definition(self):
        root = Path(TMP) / "preamble"
        (root / "src").mkdir(parents=True)
        (root / "src" / "store.py").write_text('"""Keeps conversation transcripts so a session can be resumed."""\n\n'
                                               "def put(x):\n    return x\n")
        code, out, _ = run("search", "resumed", "transcripts", "--json", root=root)
        self.assertEqual([r["path"] for r in json.loads(out)["results"]], ["src/store.py"])
        code, out, err = run("graph", "src/store.py", "--json", root=root)
        defined = [r["names"] for r in json.loads(out)["results"] if r["rel"] == "defines"]
        self.assertEqual(defined, [["put"]])


class Size(unittest.TestCase):
    def test_the_scripts_stay_under_the_line_cap(self):
        # kg's own code; procguard.py is the house's shared process wrapper, a byte-identical copy
        lines = sum(len(f.read_text().splitlines()) for f in SCRIPT.parent.glob("*.py") if f.name != "procguard.py")
        self.assertLessEqual(lines, 1500, "kg's scripts passed the 1,500-line cap: take it to the user")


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
    def test_single_file_reads_skip_discovery(self):
        from unittest.mock import patch
        with patch.object(kg.os, "walk", side_effect=AssertionError("walked unrelated folders")), \
             patch.object(kg, "repos_in", side_effect=AssertionError("searched sibling repos")):
            for args in [("outline", "docs/design.md"), ("open", "docs/design.md", "Design")]:
                self.assertEqual(run(*args, root=ROOT)[0], 0)

    def test_open_line_window_including_unheaded_text(self):
        def window(line, count):
            return run("open", "src/relay/client.py", str(line), "--lines", str(count), "--json", root=ROOT)

        rc, out, err = window(1, 2)
        self.assertEqual(rc, 0, err)
        first = json.loads(out)["results"][0]
        self.assertEqual((first["line"], first["end"], first["text"]), (1, 2, "import time\n"))
        last = len(FIXTURE["src/relay/client.py"].splitlines())
        self.assertEqual(json.loads(window(last, 8)[1])["results"][0]["end"], last)
        for line, count in [(0, 1), (last + 1, 1), (1, 0), ("Client", 3)]:
            rc, _, err = window(line, count)
            self.assertEqual(rc, 2)
            self.assertIn("line", err)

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

    def test_unrelated_imports_do_not_displace_the_entry_point(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "main.py").write_text("# launcher install repair\n")
            (root / "common.py").write_text("# install repair settings\n")
            for i in range(20):
                (root / f"consumer{i}.py").write_text("import common\n")
            code, out, err = run("search", "launcher install repair", "--json", root=root)
            self.assertEqual(code, 0, err)
            self.assertEqual(json.loads(out)["results"][0]["path"], "main.py")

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
    @unittest.skipIf(os.name == "nt", "Windows forbids escape bytes in file names")
    def test_text_output_cleans_controls_but_json_keeps_exact_paths(self):
        root = Path(TMP) / "terminal"
        root.mkdir()
        name = "guide\x1b[31m.md"
        (root / name).write_text("# Example\x1b[0m\n\nneedle\x9b31m [bad](missing.md)\n")
        for args in (("find", "needle"), ("search", "needle"), ("links",)):
            with self.subTest(args=args):
                rc, text, err = run(*args, root=root)
                self.assertEqual(rc, 0, err)
                self.assertIn("guide [31m.md", text)
                self.assertNotRegex(text, r"[\x1b\x9b]")
                data = json.loads(run(*args, "--json", root=root)[1])
                self.assertEqual(data["results"][0]["path"], name)
        rc, _, err = run("outline", "missing\x1b[31m.md", root=root)
        self.assertEqual(rc, 2)
        self.assertNotIn("\x1b", err)


    def test_a_person_runs_it_from_a_subfolder(self):
        r = subprocess.run([sys.executable, str(SCRIPT), "find", "listOrders"], cwd=ROOT / "src" / "web",
                           capture_output=True, text=True, timeout=30, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("src/web/routes.ts  in listOrders (line 1)", r.stdout)
        r = subprocess.run([sys.executable, str(SCRIPT), "--help"], capture_output=True, text=True, timeout=30)
        self.assertIn("Exit codes:", r.stdout)


if __name__ == "__main__":
    unittest.main()
