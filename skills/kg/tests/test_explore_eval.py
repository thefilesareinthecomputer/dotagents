"""Replay bounded navigation on KG fixtures. Use --report for the current board."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from test_kg import run

SKILL = Path(__file__).resolve().parents[1]
BUDGET = 1024


class Routes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        state = patch.dict(os.environ, KG_STATE=tmp.name)
        state.start()
        self.addCleanup(state.stop)

    def explore(self, fixture, *args):
        root = SKILL / "evals" / fixture / "corpus"
        rc, out, err = run("explore", *args, "--budget", str(BUDGET), "--json", root=root)
        self.assertEqual(rc, 0, err)
        self.assertLessEqual(len(out.encode()), BUDGET)
        page = json.loads(out)
        self.assertEqual(page["skipped"], 0)
        self.assertIsNone(page["next"], "this route requires the complete answer on one page")
        return page["results"]

    def test_widen_a_phrase_to_the_decision_that_mentions_both_clues(self):
        path = "documentation/decisions/DR-1-quiet-hours.md"
        phrase = ("--pin", "quiet hours")
        self.assertIn((path, 1), [(r["path"], r["line"]) for r in self.explore("nonstandard", *phrase)])
        pins = (*phrase, "--pin", "morning", "--all-pins")
        text = (SKILL / "evals/nonstandard/corpus" / path).read_text().splitlines()
        self.assertIn("quiet hours", text[0].lower())
        self.assertIn("morning", text[4])
        self.assertEqual(self.explore("nonstandard", *pins, "--zoom", "line"), [])
        for scope in ("section", "file"):
            hit, = self.explore("nonstandard", *pins, "--zoom", scope)
            self.assertEqual(hit["path"], path)
            self.assertEqual(hit["pins"], [{"pin": 1, "line": 1}, {"pin": 2, "line": 5}])

    def test_converge_from_a_decision_and_a_test_on_the_implementation(self):
        doc = "docs/adr/0001-fares-rise-on-busy-sailings.md"
        test = "tests/test_pricing.py"
        root = SKILL / "evals/template/corpus"
        self.assertIn("pricing.py", (root / doc).read_text().splitlines()[13])
        self.assertIn("from ferryline.pricing import", (root / test).read_text().splitlines()[0])
        args = ("--at", doc + ":14", "--at", test + ":1", "--all-pins")
        self.assertEqual(self.explore("template", *args, "--zoom", "file"), [])
        hit, = self.explore("template", *args, "--zoom", "graph")
        self.assertEqual(hit["path"], "src/ferryline/pricing.py")
        self.assertEqual(hit["pins"], [{"pin": 1, "via": doc, "line": 14, "how": "link"},
                                       {"pin": 2, "via": test, "line": 1, "how": "import"}])

    def test_a_folder_neighbor_does_not_establish_relevance(self):
        for fixture, note in (("template", "tasks/research/kayak-rentals.md"),
                              ("nonstandard", "intake/2026-04-21-office-coffee.md")):
            self.assertTrue(any(r.get("rel") == "same-folder" for r in self.explore(fixture, note)))
            self.assertEqual(self.explore(fixture, note, "--view", "related"), [])

    def test_report_counts_every_page_for_the_same_evidence(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "sample.md"
            p.write_text("needle\nunrelated\n" * 32)
            rows = measure(p, "needle")
            self.assertEqual({r["hits"] for r in rows.values()}, {32})
            pages = rows["explore"]
            self.assertGreater(pages["calls"], 1)
            self.assertGreater(pages["bytes"], BUDGET)
            self.assertLessEqual(pages["largest"], BUDGET)


def measure(source, term):
    """Compare one known-file lookup. Include process startup, stdout and stderr on every call."""
    content = source.read_bytes()
    expected = [i for i, s in enumerate(content.decode().splitlines(), 1) if term.casefold() in s.casefold()]
    if not expected:
        raise ValueError("choose a term present in the board before comparing read costs")
    metrics = {}

    def invoke(method, *argv):
        start = time.perf_counter()
        proc = subprocess.run(argv, cwd=root, capture_output=True, check=True, timeout=10)
        duration = time.perf_counter() - start
        size = len(proc.stdout) + len(proc.stderr)
        row = metrics.setdefault(method, dict(calls=0, bytes=0, largest=0, seconds=0.0))
        row["calls"] += 1
        row["bytes"] += size
        row["largest"] = max(row["largest"], size)
        row["seconds"] += duration
        return proc.stdout

    def verify(method, lines):
        if sorted(lines) != expected:
            raise ValueError(f"{method} returned different lines, inspect the route before comparing costs")
        metrics[method]["hits"] = len(lines)

    # Isolate one copy so repo-wide find and file-local grep have the same scope.
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "board.md").write_bytes(content)
        cli = (sys.executable, "-B", str(SKILL / "scripts/kg.py"))
        raw = invoke("read", "cat", "board.md").decode()
        verify("read", [i for i, line in enumerate(raw.splitlines(), 1) if term.casefold() in line.casefold()])
        matches = invoke("grep", "grep", "-inF", "--", term, "board.md")
        verify("grep", [int(line.split(b":", 1)[0]) for line in matches.splitlines()])
        groups = json.loads(invoke("find", *cli, "find", term, "-i", "--json"))["results"]
        verify("find", [hit["line"] for group in groups for hit in group["hits"]])
        lines, offset = [], 0
        while offset is not None:
            page = json.loads(invoke("explore", *cli, "explore", "board.md", "--view", "find", "--term", term,
                                     "--budget", str(BUDGET), "--offset", str(offset), "--json"))
            if metrics["explore"]["largest"] > BUDGET or page["skipped"]:
                raise ValueError("explore exceeded its byte budget or skipped input, inspect the page")
            lines.extend(hit["line"] for hit in page["results"])
            offset = page["next"]
            if offset is not None and (offset != len(lines) or not page["results"] or offset > len(expected)):
                raise ValueError("invalid continuation, check the offset and result count")
        verify("explore", lines)
    return metrics


if __name__ == "__main__":
    if sys.argv[1:] == ["--report"]:
        print(json.dumps(measure(SKILL.parents[1] / "kb/user-stories-kg.md", "Parent:"), indent=2))
    else:
        unittest.main()
