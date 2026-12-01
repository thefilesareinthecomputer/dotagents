#!/usr/bin/env python3
"""Tests for kg, the front door over code-kg and markdown-kg.

Each class builds a small synthetic repo in a temp folder: a repo marker,
Python sources under `src/`, and two markdown lanes, `docs/` and `kb/`. The
real engines ingest it, and kg runs in-process against them.

Run: python3 -m unittest discover -s skills/kg/tests
"""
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

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import kg  # noqa: E402

SKILLS = HERE.parents[1]
CODE_CLI = SKILLS / "code-kg" / "scripts" / "code_kg.py"
MD_CLI = SKILLS / "markdown-kg" / "scripts" / "markdown_kg.py"

SOURCES = {
    "src/billing.py": (
        "class Invoice:\n"
        '    """An invoice with line items."""\n'
        "\n"
        "    def total(self):\n"
        '        """Sum the invoice lines."""\n'
        "        return 0\n"
        "\n"
        "\n"
        "def send_invoice(invoice):\n"
        '    """Email the invoice to the customer."""\n'
        "    return invoice\n"),
    "src/pumps.py": (
        "def prime_pump():\n"
        '    """Prime the water pump before the first run."""\n'
        "    return True\n"),
}
DOCS = {
    "docs/SPEC.md": ("# Billing: invoices\n\nEach invoice is"
                     " emailed when it closes.\n\n## Water\n\nThe pump needs"
                     " priming.\n"),
    "kb/notes-learnings.md": ("# Learnings\n\n## Invoice totals\n\nInvoice"
                              " totals round per line, not per invoice.\n"),
}


def write(root: Path, files: dict) -> None:
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")


def engine(cli: Path, *argv: str) -> None:
    r = subprocess.run([sys.executable, str(cli), *argv], capture_output=True,
                       text=True, timeout=120)
    if r.returncode != 0:
        raise AssertionError(f"{cli.name} {argv}: {r.stderr}")


def run(*argv: str) -> tuple[int, str, str]:
    """One kg call in-process: (exit code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            rc = kg.main(list(argv))
        except SystemExit as e:
            rc = e.code if isinstance(e.code, int) else 1
            if isinstance(e.code, str):
                err.write(e.code)
    return rc, out.getvalue(), err.getvalue()


def build(tmp: Path, code: bool = True, lanes=("docs", "kb")) -> Path:
    root = tmp / "repo"
    (root / ".git").mkdir(parents=True)
    write(root, SOURCES)
    write(root, {k: v for k, v in DOCS.items() if k.split("/")[0] in lanes})
    if code:
        engine(CODE_CLI, "ingest", str(root))
    for lane in lanes:
        engine(MD_CLI, "ingest", str(root / lane))
    return root


class Fixture(unittest.TestCase):
    CODE = True
    LANES = ("docs", "kb")

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="kg-")).resolve()
        cls.root = build(cls.tmp, cls.CODE, cls.LANES)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def search(self, *argv: str) -> dict:
        rc, out, err = run("search", str(self.root), *argv, "--json")
        self.assertEqual(rc, 0, err)
        return json.loads(out)


class GraphsTests(Fixture):
    def dbs(self):
        return [self.root / ".kg" / "code-kg.db",
                self.root / "docs" / ".kg" / "markdown-kg.db",
                self.root / "kb" / ".kg" / "markdown-kg.db"]

    def test_lists_code_then_markdown_lanes_without_writing(self):
        before = [db.stat().st_mtime_ns for db in self.dbs()]
        rc, out, err = run("graphs", str(self.root / "src"), "--json")
        self.assertEqual(rc, 0, err)
        got = json.loads(out)
        self.assertEqual([r["lane"] for r in got["lanes"]], ["code", "docs", "kb"])
        self.assertTrue(all(r["ingested_at"] for r in got["lanes"]))
        self.assertEqual([db.stat().st_mtime_ns for db in self.dbs()], before)

    def test_the_code_time_is_what_code_kg_reports(self):
        rc, out, _ = run("graphs", str(self.root), "--json")
        code = json.loads(out)["lanes"][0]
        r = subprocess.run([sys.executable, str(CODE_CLI), "stats", "--json",
                            str(self.root)], capture_output=True, text=True,
                           timeout=120)
        self.assertEqual(code["ingested_at"],
                         json.loads(r.stdout)["ingested_at"])

    def test_a_missing_path_is_a_usage_error(self):
        rc, _, err = run("graphs", str(self.root / "nope"))
        self.assertEqual(rc, 2)
        self.assertIn("path not found", err)


class SearchTests(Fixture):
    def test_one_call_returns_fused_hits_from_every_lane(self):
        got = self.search("invoice")
        self.assertEqual({h["lane"] for h in got["results"]},
                         {"code", "docs", "kb"})
        self.assertEqual([s["lane"] for s in got["scope"]["searched"]],
                         ["code", "docs", "kb"])
        self.assertEqual(got["scope"]["skipped"], [])
        for s in got["scope"]["searched"]:
            self.assertTrue(s["ingested_at"], s)

    def test_output_is_byte_identical_across_runs(self):
        for extra in ((), ("--json",)):
            first = run("search", str(self.root), "invoice", *extra)
            self.assertEqual(run("search", str(self.root), "invoice", *extra),
                             first)

    def test_fusion_interleaves_lanes_by_rank_with_code_first_on_ties(self):
        # Each lane's rank 1 scores 1/61, rank 2 scores 1/62: every rank-1
        # hit comes before any rank-2 hit, and equal scores go code, docs, kb.
        got = self.search("invoice")
        ranks, seen = [], {}
        for h in got["results"]:
            seen[h["lane"]] = seen.get(h["lane"], 0) + 1
            ranks.append((seen[h["lane"]], ["code", "docs", "kb"].index(h["lane"])))
        self.assertEqual(ranks, sorted(ranks))
        self.assertEqual([h["lane"] for h in got["results"][:3]],
                         ["code", "docs", "kb"])

    def test_hit_ids_carry_the_lane_and_the_native_id(self):
        got = self.search("invoice")
        ids = [h["id"] for h in got["results"]]
        self.assertIn("code:src/billing.py::Invoice", ids)
        self.assertTrue(any(i.startswith("docs:") and "Billing: invoices" in i
                            for i in ids), ids)
        doc = next(h for h in got["results"] if h["lane"] == "docs")
        self.assertTrue(doc["location"].startswith("docs/SPEC.md:"), doc)

    def test_lane_flag_restricts_the_fan_out(self):
        got = self.search("invoice", "--lane", "kb")
        self.assertEqual({h["lane"] for h in got["results"]}, {"kb"})
        self.assertEqual([s["lane"] for s in got["scope"]["searched"]], ["kb"])
        self.assertEqual({s["lane"]: s["reason"] for s in got["scope"]["skipped"]},
                         {"code": "not selected", "docs": "not selected"})

    def test_an_unknown_lane_or_bad_limit_is_a_usage_error(self):
        rc, _, err = run("search", str(self.root), "invoice", "--lane", "wiki")
        self.assertEqual(rc, 2)
        self.assertIn("lanes: code, docs, kb", err)
        rc, _, _ = run("search", str(self.root), "invoice", "--limit", "0")
        self.assertEqual(rc, 2)

    def test_zero_hits_print_the_scope_and_exit_0(self):
        got = self.search("zebra")
        self.assertEqual(got["results"], [])
        self.assertEqual(len(got["scope"]["searched"]), 3)
        rc, out, _ = run("search", str(self.root), "zebra")
        self.assertEqual(rc, 0)
        self.assertIn("no matches for 'zebra'", out)
        self.assertIn("searched: code (0 found, ingested ", out)

    def test_a_stopword_query_is_not_a_failure(self):
        got = self.search("the")
        self.assertEqual(got["scope"]["searched"], [])
        self.assertEqual(got["scope"]["skipped"],
                         [{"lane": lane, "reason": "no searchable terms"}
                          for lane in ("code", "docs", "kb")])

    def test_one_failing_engine_leaves_the_other_lanes(self):
        broken = self.tmp / "broken_code_kg.py"
        broken.write_text("import sys\nsys.exit('error: engine broke')\n",
                          encoding="utf-8")
        saved = kg.CODE_CLI
        kg.CODE_CLI = broken
        try:
            rc, out, err = run("search", str(self.root), "invoice", "--json")
        finally:
            kg.CODE_CLI = saved
        self.assertEqual(rc, 0)
        got = json.loads(out)
        self.assertEqual({h["lane"] for h in got["results"]}, {"docs", "kb"})
        self.assertEqual(got["scope"]["skipped"],
                         [{"lane": "code",
                           "reason": "failed: code-kg search: engine broke"}])
        self.assertIn("lane code failed", err)


class NoTermsTests(Fixture):
    """A stopword-only query is answered the same way by both engines: zero
    results, exit 0, status NO_TERMS - never a full search that found
    nothing, and never an error."""

    def test_both_engines_report_no_terms_alike(self):
        for cli, target in ((CODE_CLI, self.root), (MD_CLI, self.root / "docs")):
            r = subprocess.run([sys.executable, str(cli), "search", "--json",
                                str(target), "the of"], capture_output=True,
                               text=True, timeout=120)
            self.assertEqual(r.returncode, 0, r.stderr)
            got = json.loads(r.stdout)
            self.assertEqual((got["status"], got["results"], got["total"]),
                             ("NO_TERMS", [], 0), cli.name)

    def test_kg_reports_the_same_status(self):
        got = self.search("the of")
        self.assertEqual((got["status"], got["results"]), ("NO_TERMS", []))
        rc, out, _ = run("search", str(self.root), "the of")
        self.assertEqual(rc, 0)
        self.assertIn("every word is a stopword", out)
        self.assertEqual(self.search("invoice")["status"], "COMPLETE")


class OwnershipTests(Fixture):
    def test_a_note_in_a_lane_appears_once_as_a_section(self):
        got = self.search("invoice", "--limit", "50")
        code_md = [h["id"] for h in got["results"]
                   if h["lane"] == "code" and h["location"].split(":")[0]
                   .endswith(".md")]
        self.assertEqual(code_md, [])
        self.assertTrue(any(h["lane"] == "docs" for h in got["results"]))

    def test_a_note_outside_the_lanes_stays_with_code(self):
        root = build(self.tmp / "outside", lanes=("docs",))
        write(root, {"README.md": "# Readme\n\nThe ledger service.\n"})
        engine(CODE_CLI, "ingest", str(root))
        rc, out, err = run("search", str(root), "ledger", "--json")
        self.assertEqual(rc, 0, err)
        ids = [h["id"] for h in json.loads(out)["results"]]
        self.assertTrue(any(i.startswith("code:README.md") for i in ids), ids)


class ReadTests(Fixture):
    def read(self, hit_id: str) -> dict:
        rc, out, err = run("read", str(self.root), hit_id, "--json")
        self.assertEqual(rc, 0, err)
        return json.loads(out)

    def test_opens_every_kind_of_id_search_printed(self):
        ids = [h["id"] for h in self.search("invoice")["results"]]
        symbol = next(i for i in ids if "::" in i)
        got = self.read(symbol)
        self.assertEqual(got["lane"], "code")
        self.assertIn("class Invoice", self.read("code:src/billing.py::Invoice")["text"])
        rng = self.read("code:src/billing.py:4-6")
        self.assertEqual(rng["lines"], "4-6")
        self.assertIn("def total", rng["text"])
        doc = next(i for i in ids if i.startswith("docs:"))
        self.assertIn(":", doc[len("docs:"):])  # the heading holds a colon
        got = self.read(doc)
        self.assertIn("Each invoice is emailed", got["text"])
        self.assertTrue(got["location"].startswith("docs/SPEC.md:"))

    def test_text_output_is_one_form_for_both_engines(self):
        for hit_id in ("code:src/billing.py::Invoice.total",
                       "kb:notes-learnings#Learnings"):
            rc, out, err = run("read", str(self.root), hit_id)
            self.assertEqual(rc, 0, err)
            head = out.splitlines()
            self.assertEqual(head[0], f"# {hit_id}")
            self.assertEqual(head[2], "---")

    def test_path_defaults_to_the_current_folder(self):
        here = os.getcwd()
        self.addCleanup(os.chdir, here)
        os.chdir(self.root)
        rc, out, err = run("read", "code:src/billing.py::Invoice.total",
                           "--json")
        self.assertEqual(rc, 0, err)
        self.assertIn("def total", json.loads(out)["text"])
        rc, out, err = run("search", "invoice", "--json")
        self.assertEqual(rc, 0, err)
        self.assertTrue(json.loads(out)["results"])
        rc, out, err = run("graphs", "--json")
        self.assertEqual(rc, 0, err)
        rc, _, err = run("read")
        self.assertEqual(rc, 2)

    def test_an_unknown_lane_or_id_exits_1(self):
        rc, _, err = run("read", str(self.root), "wiki:x")
        self.assertEqual(rc, 1)
        self.assertIn("lanes: code, docs, kb", err)
        rc, _, err = run("read", str(self.root), "code:src/billing.py::Nope")
        self.assertEqual(rc, 1)
        self.assertIn("unknown symbol id", err)


class OutlineTests(Fixture):
    def outline(self, rel: str) -> dict:
        rc, out, err = run("outline", str(self.root / rel), "--json")
        self.assertEqual(rc, 0, err)
        return json.loads(out)

    def test_a_code_file_lists_its_symbols_and_each_id_opens(self):
        got = self.outline("src/billing.py")
        self.assertEqual(got["lane"], "code")
        self.assertEqual([r["title"] for r in got["outline"]],
                         ["class Invoice", "method Invoice.total",
                          "function send_invoice"])
        for r in got["outline"]:
            self.assertEqual(run("read", str(self.root), r["id"])[0], 0, r)

    def test_a_note_lists_its_sections_and_each_id_opens(self):
        got = self.outline("kb/notes-learnings.md")
        self.assertEqual(got["lane"], "kb")
        self.assertTrue(got["outline"])
        for r in got["outline"]:
            self.assertEqual(run("read", str(self.root), r["id"])[0], 0, r)

    def test_a_missing_file_is_a_usage_error(self):
        rc, _, _ = run("outline", str(self.root / "src" / "nope.py"))
        self.assertEqual(rc, 2)

    def test_code_rows_carry_nesting_and_depth_cuts_them(self):
        got = self.outline("src/billing.py")
        self.assertEqual([(r["depth"], r["label"]) for r in got["outline"]],
                         [(0, "class Invoice"), (1, "method total"),
                          (0, "function send_invoice")])
        rc, out, err = run("outline", str(self.root / "src" / "billing.py"),
                           "--depth", "1", "--json")
        self.assertEqual(rc, 0, err)
        self.assertEqual([r["label"] for r in json.loads(out)["outline"]],
                         ["class Invoice", "function send_invoice"])

    def test_a_note_lists_every_heading_even_a_folded_one(self):
        got = self.outline("docs/SPEC.md")
        self.assertEqual([(r["level"], r["label"]) for r in got["outline"]],
                         [(1, "# Billing: invoices"), (2, "## Water")])

    def test_a_folded_row_says_so_and_its_id_opens_the_holding_section(self):
        rows = self.outline("docs/SPEC.md")["outline"]
        for r in rows:
            own = r["id"].split("#", 1)[-1] == r["title"]
            self.assertEqual(r["folded"], not own, r)
        folded = [r for r in rows if r["folded"]]
        for r in folded:
            rc, out, err = run("read", str(self.root), r["id"], "--json")
            self.assertEqual(rc, 0, err)
            self.assertIn(r["label"].lstrip("# "), json.loads(out)["text"])


LINKED = {
    "src/billing.py": "from src.pumps import prime_pump\n\n\n"
                      "def bill():\n    return prime_pump()\n",
    "src/pumps.py": "def prime_pump():\n    return True\n",
    "docs/SPEC.md": "# Billing\n\nSee [billing](../src/billing.py) and"
                    " [[design]].\n",
    "docs/design.md": "# Design\n\nBack to [[SPEC]].\n",
    "kb/notes-learnings.md": "# Learnings\n\nThe pump lives in"
                             " [pumps](../src/pumps.py).\n",
    "README.md": "# Repo\n\nStart at [pumps](src/pumps.py).\n",
}


class LinksTests(unittest.TestCase):
    """links and backlinks route by owner and gather from every graph."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="kg-")).resolve()
        cls.root = cls.tmp / "repo"
        (cls.root / ".git").mkdir(parents=True)
        write(cls.root, LINKED)
        engine(CODE_CLI, "ingest", str(cls.root))
        for lane in ("docs", "kb"):
            engine(MD_CLI, "ingest", str(cls.root / lane))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def links(self, cmd: str, rel: str) -> dict:
        rc, out, err = run(cmd, str(self.root / rel), "--json")
        self.assertEqual(rc, 0, err)
        return json.loads(out)

    def rows(self, cmd: str, rel: str) -> list[tuple]:
        return sorted((r["path"], r["id"], r["status"])
                      for r in self.links(cmd, rel)["links"])

    def test_a_code_file_links_to_its_imports(self):
        self.assertEqual(self.rows("links", "src/billing.py"),
                         [("src/pumps.py", "code:src/pumps.py", "resolved")])

    def test_a_code_file_backlinks_come_from_code_and_every_lane(self):
        # README.md sits outside every docs lane, so code-kg answers for it
        self.assertEqual(self.rows("backlinks", "src/pumps.py"), [
            ("README.md", "code:README.md", "resolved"),
            ("kb/notes-learnings.md", "kb:notes-learnings#Learnings",
             "resolved"),
            ("src/billing.py", "code:src/billing.py", "resolved")])

    def test_a_note_links_to_notes_and_to_code_it_names(self):
        got = self.links("links", "docs/SPEC.md")
        self.assertEqual(got["lane"], "docs")
        self.assertEqual(sorted((r["path"], r["id"], r["status"])
                                for r in got["links"]), [
            ("docs/design.md", "docs:design", "resolved"),
            ("src/billing.py", "code:src/billing.py", "resolved")])

    def test_note_link_rows_name_each_section_with_its_count(self):
        got = self.links("links", "docs/SPEC.md")
        design = next(r for r in got["links"] if r["path"] == "docs/design.md")
        self.assertEqual(design["sections"],
                         [{"id": "docs:SPEC#Billing", "count": 1}])

    def test_a_note_backlinks_come_from_its_lane(self):
        self.assertEqual(self.rows("backlinks", "docs/SPEC.md"),
                         [("docs/design.md", "docs:design#Design",
                           "resolved")])

    def test_every_row_id_opens_with_read(self):
        for cmd, rel in (("links", "docs/SPEC.md"),
                         ("backlinks", "src/pumps.py")):
            for r in self.links(cmd, rel)["links"]:
                rc, _, err = run("read", str(self.root), r["id"])
                self.assertEqual(rc, 0, (r, err))

    def test_a_file_no_graph_holds_is_reported(self):
        outside = self.tmp / "loose.py"
        outside.write_text("x = 1\n", encoding="utf-8")
        self.assertEqual(run("links", str(outside))[0], 1)
        self.assertEqual(run("backlinks", str(self.root / "nope.py"))[0], 2)


class PositionalLaneRefreshTests(Fixture):
    def test_the_refreshed_lane_reports_its_new_ingest_time(self):
        before = self.search("invoice")["scope"]["searched"]
        old = {s["lane"]: s["ingested_at"] for s in before}
        note = self.root / "docs" / "SPEC.md"
        note.write_text(note.read_text(encoding="utf-8") + "\n## Later\n\nMore.\n",
                        encoding="utf-8")
        import time
        time.sleep(1.1)  # ingest stamps have one-second resolution
        note.touch()
        after = {s["lane"]: s["ingested_at"]
                 for s in self.search("invoice")["scope"]["searched"]}
        self.assertNotEqual(after["docs"], old["docs"])
        self.assertEqual(after["kb"], old["kb"])


class WorkspaceConfigTests(unittest.TestCase):
    """The workspace config, the root lane, the nearest-graph rule and one
    owner per note. Folder names and text are invented."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="kg-ws-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.root = self.tmp / "repo"
        (self.root / ".git").mkdir(parents=True)

    def config(self, body: dict, name: str = "kg.json"):
        write(self.root, {f".kg/{name}": json.dumps(body)})

    def lanes(self, *argv):
        rc, out, err = run("search", *argv, "--json")
        self.assertEqual(rc, 0, err)
        got = json.loads(out)
        return got, {h["lane"] for h in got["results"]}

    def test_a_root_lane_fuses_with_a_spot_and_the_deeper_lane_owns_its_notes(self):
        write(self.root, {"docs/SPEC.md": "# Spec\n\nThe gravel plan.\n",
                          "notes/a.md": "# A\n\nMore gravel.\n"})
        engine(MD_CLI, "ingest", str(self.root / "docs"))
        engine(MD_CLI, "ingest", str(self.root))
        got, lanes = self.lanes(str(self.root), "gravel")
        self.assertEqual(lanes, {"docs", "root"})
        paths = [h["location"] for h in got["results"]]
        self.assertFalse(any(p.startswith("root/docs/") for p in paths), paths)

    def test_a_declared_extra_lane_is_searched_alone_from_inside_it(self):
        write(self.root, {"docs/SPEC.md": "# Spec\n\nThe gravel plan.\n",
                          "research/r.md": "# R\n\nGravel studies.\n"})
        engine(MD_CLI, "ingest", str(self.root / "docs"))
        engine(MD_CLI, "ingest", str(self.root / "research"))
        self.config({"lanes": {"extra": ["research"]}})
        _, lanes = self.lanes(str(self.root / "research"), "gravel")
        self.assertEqual(lanes, {"research"})
        _, lanes = self.lanes(str(self.root), "gravel")
        self.assertEqual(lanes, {"docs", "research"})

    def test_an_excluded_lane_is_out_of_default_search_but_lane_reaches_it(self):
        write(self.root, {"docs/SPEC.md": "# Spec\n\nThe gravel plan.\n",
                          "kb/k.md": "# K\n\nOld gravel copy.\n"})
        engine(MD_CLI, "ingest", str(self.root / "docs"))
        engine(MD_CLI, "ingest", str(self.root / "kb"))
        self.config({"lanes": {"exclude": ["kb"]}}, "kg.local.json")
        got, lanes = self.lanes(str(self.root), "gravel")
        self.assertEqual(lanes, {"docs"})
        self.assertIn({"lane": "kb", "reason": "excluded (lanes.exclude)"}, got["scope"]["skipped"])
        _, lanes = self.lanes(str(self.root), "gravel", "--lane", "kb")
        self.assertEqual(lanes, {"kb"})

    def test_a_lane_outside_git_still_owns_its_notes(self):
        shutil.rmtree(self.root / ".git")
        write(self.root, {"kb/note-a.md": "# Note A\n\n## Part\n\nSee [[note-b]].\n",
                          "kb/note-b.md": "# Note B\n"})
        engine(MD_CLI, "ingest", str(self.root / "kb"))
        rc, out, err = run("outline", str(self.root / "kb" / "note-a.md"))
        self.assertEqual(rc, 0, err)
        self.assertIn("Part", out)

    def test_test_files_rank_after_the_implementation_unless_asked(self):
        write(self.root, {"src/gravel.py": "def gravel_plan():\n    '''Gravel plan.'''\n",
                          "tests/test_gravel.py": "def test_gravel_plan():\n    '''Gravel plan gravel.'''\n"})
        engine(CODE_CLI, "ingest", str(self.root))
        got, _ = self.lanes(str(self.root), "gravel plan")
        files = [h["location"].split(":")[0] for h in got["results"]]
        self.assertEqual(files[0], "src/gravel.py", files)
        self.assertGreaterEqual(got["scope"]["searched"][0]["tests_demoted"], 1)
        got, _ = self.lanes(str(self.root), "gravel plan", "--tests")
        self.assertNotIn("tests_demoted", got["scope"]["searched"][0])
        self.config({"search": {"test_patterns": ["**/nothing/**"]}})
        got, _ = self.lanes(str(self.root), "gravel plan")
        self.assertEqual(got["scope"]["searched"][0]["tests_demoted"], 0)

    def test_a_lane_searched_without_refresh_is_marked_stale(self):
        write(self.root, {"docs/SPEC.md": "# Spec\n\nGravel.\n", "kb/k.md": "# K\n\nGravel.\n"})
        engine(MD_CLI, "ingest", str(self.root / "docs"))
        engine(MD_CLI, "ingest", str(self.root / "kb"))
        later = time.time() + 5
        os.utime(self.root / "kb" / "k.md", (later, later))
        got, _ = self.lanes(str(self.root), "gravel")
        rows = {s["lane"]: s for s in got["scope"]["searched"]}
        self.assertTrue(rows["kb"]["stale"])
        self.assertNotIn("stale", rows["docs"])

    def test_graphs_hints_and_relative_paths(self):
        write(self.root, {"docs/SPEC.md": "# Spec\n", "notes/a.md": "# A\n"})
        engine(MD_CLI, "ingest", str(self.root / "docs"))
        rc, out, err = run("graphs", str(self.root), "--json")
        self.assertEqual(rc, 0, err)
        got = json.loads(out)
        self.assertEqual([r["rel"] for r in got["lanes"]], ["docs"])
        self.assertEqual(got["unspotted_folders"], 1)
        self.assertTrue(any("no code graph" in h for h in got["hints"]))
        self.assertTrue(any("committed" in h for h in got["hints"]))

    def test_root_lane_locations_are_real_paths(self):
        write(self.root, {"notes/a.md": "# A\n\nGravel.\n"})
        engine(MD_CLI, "ingest", str(self.root))
        got, _ = self.lanes(str(self.root), "gravel")
        self.assertTrue(got["results"][0]["location"].startswith("notes/a.md:"), got["results"])

    def test_a_parent_lanes_link_to_a_child_owned_note_is_a_backlink(self):
        write(self.root, {"notes/note-r.md": "# R\n\nSee [[note-k]].\n", "kb/note-k.md": "# K\n"})
        engine(MD_CLI, "ingest", str(self.root / "kb"))
        engine(MD_CLI, "ingest", str(self.root))
        rc, out, err = run("backlinks", str(self.root / "kb" / "note-k.md"))
        self.assertEqual(rc, 0, err)
        self.assertIn("notes/note-r.md", out)

    def test_outline_of_a_code_file_the_code_graph_skipped_exits_1(self):
        write(self.root, {"src/a.py": "def f():\n    pass\n", "tools/w.py": "def g():\n    pass\n",
                          ".kgignore": "tools/\n"})
        engine(CODE_CLI, "ingest", str(self.root))
        self.assertEqual(run("outline", str(self.root / "src" / "a.py"))[0], 0)
        rc, _, err = run("outline", str(self.root / "tools" / "w.py"))
        self.assertEqual(rc, 1)
        self.assertIn("no graph holds", err)

    def test_one_label_outside_git_whichever_folder_the_call_starts_from(self):
        shutil.rmtree(self.root / ".git")
        write(self.root, {"kb/note-a.md": "# Note A\n\nGravel.\n"})
        engine(MD_CLI, "ingest", str(self.root / "kb"))
        _, from_ws = self.lanes(str(self.root), "gravel")
        _, from_kb = self.lanes(str(self.root / "kb"), "gravel")
        self.assertEqual(from_ws, {"kb"})
        self.assertEqual(from_kb, {"kb"})

    def test_code_hint_is_relative_and_matches_an_existing_kg_folder(self):
        write(self.root, {"docs/SPEC.md": "# Spec\n"})
        engine(MD_CLI, "ingest", str(self.root / "docs"))
        got = json.loads(run("graphs", str(self.root), "--json")[1])
        hint = next(h for h in got["hints"] if "no code graph" in h)
        self.assertIn("ingest .", hint)
        self.assertNotIn(str(self.root), hint)
        (self.root / ".kg").mkdir()
        got = json.loads(run("graphs", str(self.root), "--json")[1])
        self.assertTrue(any("existing .kg/" in h for h in got["hints"]))

    def test_ids_with_colons_quotes_and_non_ascii_in_a_project_lane_round_trip(self):
        filler = " ".join(f"word{i}" for i in range(400))   # large enough to split
        write(self.root, {"PROJECTS/ALPHA-DOCS/adrs/adr-001.md": (
            f"# ADR-001: Pick a queue\n\n{filler}\n\n## Café > résumé, \"quoted\"\n\n"
            f"Gravel décision. {filler}\n")})
        engine(MD_CLI, "ingest", str(self.root / "PROJECTS" / "ALPHA-DOCS"))
        got, lanes = self.lanes(str(self.root), "gravel décision")
        self.assertEqual(lanes, {"PROJECTS/ALPHA-DOCS"})
        self.assertTrue(got["results"][0]["location"].startswith(
            "PROJECTS/ALPHA-DOCS/adrs/adr-001.md:"), got["results"][0])
        # the H2 holds the id separator " > " itself; its id still opens it
        rows = self.outline_rows("PROJECTS/ALPHA-DOCS/adrs/adr-001.md")
        h2 = next(r for r in rows if "Café" in r["label"])
        self.assertEqual(h2["id"], 'PROJECTS/ALPHA-DOCS:adrs/adr-001#ADR-001: Pick a queue'
                                   ' > Café > résumé, "quoted"')
        rc, out, err = run("read", str(self.root), h2["id"], "--json")
        self.assertEqual(rc, 0, err)
        text = json.loads(out)["text"]
        self.assertIn("Gravel décision", text)
        self.assertNotIn("# ADR-001", text)

    def outline_rows(self, rel: str) -> list:
        rc, out, err = run("outline", str(self.root / rel), "--json")
        self.assertEqual(rc, 0, err)
        return json.loads(out)["outline"]

    def test_tasks_notes_never_answer_through_the_code_lane(self):
        write(self.root, {"tasks/plan.md": "# Plan\n\nThe gravel rollout.\n",
                          "src/g.py": "def gravel():\n    '''gravel rollout'''\n"})
        engine(CODE_CLI, "ingest", str(self.root))
        got, _ = self.lanes(str(self.root), "gravel rollout")
        files = [h["location"].split(":")[0] for h in got["results"]]
        self.assertIn("src/g.py", files)
        self.assertNotIn("tasks/plan.md", files)

    def test_backlinks_on_a_note_the_code_graph_ignores_is_quiet(self):
        write(self.root, {"docs/SPEC.md": "# Spec\n\nSee [[other]].\n", "docs/other.md": "# Other\n",
                          "src/g.py": "X = 1\n", ".kgignore": "docs/\n"})
        engine(CODE_CLI, "ingest", str(self.root))
        engine(MD_CLI, "ingest", str(self.root / "docs"))
        rc, out, err = run("backlinks", str(self.root / "docs" / "other.md"))
        self.assertEqual(rc, 0, err)
        self.assertNotIn("unknown file", err)
        self.assertIn("SPEC", out)

    def test_a_note_a_lane_ignores_is_not_owned_by_it(self):
        write(self.root, {"top.md": "# Top\n", "tools/t.md": "# Tool doc\n", ".kgignore": "tools/\n"})
        lane = {"lane": "root", "path": str(self.root)}
        self.assertIsNone(kg.lane_of_file(self.root / "tools" / "t.md", [lane]))
        self.assertIsNone(kg.lane_of_file(self.root / ".hidden" / "h.md", [lane]))
        self.assertEqual(kg.lane_of_file(self.root / "top.md", [lane]), lane)


class NestedWorkspaceTests(unittest.TestCase):
    """A lane that holds its own PROJECTS/ folder is a workspace root to
    markdown-kg, which then labels it `.` rather than `docs`. kg matches
    lanes by path, so the label each engine uses does not matter."""

    def test_search_finds_the_lane_whatever_the_engine_calls_it(self):
        tmp = Path(tempfile.mkdtemp(prefix="kg-nested-")).resolve()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        root = tmp / "repo"
        (root / ".git").mkdir(parents=True)
        write(root, {"docs/Home.md": "# Home\n\nThe soil plan.\n",
                     "docs/PROJECTS/inner/notes.md": "# Inner\n\nMore soil.\n"})
        engine(MD_CLI, "ingest", str(root / "docs"))
        rc, out, err = run("search", str(root), "soil", "--json")
        self.assertEqual(rc, 0, err)
        got = json.loads(out)
        self.assertEqual(got["scope"]["skipped"], [])
        self.assertEqual({h["lane"] for h in got["results"]}, {"docs"})
        first = got["results"][0]["id"]
        self.assertTrue(first.startswith("docs:"), first)
        self.assertEqual(run("read", str(root), first)[0], 0)


class CodeOnlyTests(Fixture):
    LANES = ()

    def test_searches_the_code_lane_alone(self):
        got = self.search("invoice")
        self.assertEqual({h["lane"] for h in got["results"]}, {"code"})
        self.assertEqual([s["lane"] for s in got["scope"]["searched"]], ["code"])

    def test_a_stopword_query_exits_0(self):
        rc, _, _ = run("search", str(self.root), "the")
        self.assertEqual(rc, 0)


class DocsOnlyTests(Fixture):
    CODE = False

    def test_searches_the_markdown_lanes_alone(self):
        got = self.search("invoice")
        self.assertEqual({h["lane"] for h in got["results"]}, {"docs", "kb"})
        self.assertNotIn("code", [s["lane"] for s in got["scope"]["searched"]])


class NoGraphsTests(unittest.TestCase):
    def test_a_path_with_no_graphs_exits_1(self):
        tmp = Path(tempfile.mkdtemp(prefix="kg-empty-")).resolve()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        (tmp / ".git").mkdir()
        write(tmp, {"docs/a.md": "# A\n\nText.\n"})
        rc, _, err = run("search", str(tmp), "invoice")
        self.assertEqual(rc, 1)
        self.assertIn("not indexed: docs", err)


if __name__ == "__main__":
    unittest.main()
