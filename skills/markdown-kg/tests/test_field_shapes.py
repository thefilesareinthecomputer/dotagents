#!/usr/bin/env python3
"""Note shapes real vaults use that the small fixtures did not: dated logs
with repeated heading paths, a large generated note, the link shapes of
imported and pasted material, and backticked-path citations in and out of
git. Every vault is generated in a temp folder with invented text; nothing
here comes from a real project.

Run: python3 -m unittest discover -s skills/markdown-kg/tests"""
import contextlib
import io
import json
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import markdown_kg as kg


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            rc = kg.main(list(argv))
        except SystemExit as e:
            rc = e.code if isinstance(e.code, int) else 1
            if isinstance(e.code, str):
                err.write(e.code)
    return rc, out.getvalue(), err.getvalue()


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


# Sections under the engine's word floor (25) fold into their parent; bodies
# here clear it so each heading keeps its own section.
FILLER = " ".join(f"word{i}" for i in range(30))


def dated_log(months: int, days: int, parts=("Done", "Next")) -> str:
    """A log of month H2s holding dated H3s, each with the same H4s, so the
    same heading path repeats under every date."""
    out = ["# Work log\n"]
    for m in range(1, months + 1):
        out.append(f"\n## 2026-{m:02d}\n")
        for d in range(1, days + 1):
            out.append(f"\n### 2026-{m:02d}-{d:02d} - entry {m}.{d}\n")
            for p in parts:
                out.append(f"\n#### {p}\n\nItem {m}.{d} {p.lower()} gravel. {FILLER}\n")
    return "".join(out)


class Vault(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mdkg-shapes-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo = self.tmp / "repo"
        (self.repo / ".git").mkdir(parents=True)
        self.vault = self.repo / "kb"

    def ingest(self):
        rc, out, err = run("ingest", str(self.vault))
        self.assertEqual(rc, 0, err)
        return out

    def json(self, *argv):
        rc, out, err = run(*argv, "--json")
        self.assertEqual(rc, 0, err)
        return json.loads(out)


class RepeatedHeadingTests(Vault):
    def test_a_repeated_heading_path_gets_ordinals_and_each_reads_its_own_text(self):
        write(self.vault / "log.md", f"# Log\n\n## Notes\n\nfirst gravel {FILLER}\n\n"
                                     f"## Notes\n\nsecond gravel {FILLER}\n")
        self.ingest()
        ids = [s["section_id"] for s in self.json("sections", str(self.vault), "log")]
        notes = [i for i in ids if i.startswith("log#Log > Notes")]
        self.assertEqual(notes, ["log#Log > Notes", "log#Log > Notes~1"])
        self.assertIn("first gravel", self.json("read", str(self.vault), notes[0])["text"])
        self.assertIn("second gravel", self.json("read", str(self.vault), notes[1])["text"])

    def test_dated_nesting_keeps_dates_in_the_path_so_ids_stay_distinct(self):
        write(self.vault / "log.md", dated_log(2, 3))
        self.ingest()
        ids = {s["section_id"] for s in self.json("sections", str(self.vault), "log")}
        self.assertIn("log#Work log > 2026-02 > 2026-02-03 - entry 2.3 > Done", ids)
        self.assertFalse(any("~" in i for i in ids), sorted(i for i in ids if "~" in i))
        rows = self.json("outline", str(self.vault), "log")["headings"]
        self.assertEqual([r["level"] for r in rows[:4]], [1, 2, 3, 4])

    def test_an_insertion_shifts_the_later_ordinals(self):
        """Pinned on purpose: a citation to `~n` of an undated repeated
        heading moves when a sibling is inserted above it."""
        note = self.vault / "log.md"
        write(note, f"# Log\n\n## Notes\n\nalpha {FILLER}\n\n## Notes\n\nbeta {FILLER}\n")
        self.ingest()
        write(note, f"# Log\n\n## Notes\n\nnew {FILLER}\n\n## Notes\n\nalpha {FILLER}\n\n"
                    f"## Notes\n\nbeta {FILLER}\n")
        self.ingest()
        self.assertIn("beta", self.json("read", str(self.vault), "log#Log > Notes~2")["text"])


class ScaleTests(Vault):
    """Loose budgets: they catch a quadratic path, not a slow machine."""

    def test_a_large_workspace_and_one_long_note_ingest_and_search_in_budget(self):
        for i in range(300):
            write(self.vault / f"topic-{i:03d}.md",
                  f"# Topic {i}\n\nSee [[topic-{(i + 1) % 300:03d}]] about gravel {i}.\n")
        long_heading = "A heading long enough to be cut in a search title " * 3
        body = [dated_log(6, 25)]
        for f in range(250):
            body.append(f"\n## {long_heading.strip()} {f}\n\n```text\nfenced line {f}\n```\n")
        write(self.vault / "journal.md", "".join(body))
        start = time.monotonic()
        self.ingest()
        ingest_s = time.monotonic() - start
        start = time.monotonic()
        got = self.json("search", str(self.vault), "gravel", "--limit", "20")
        search_s = time.monotonic() - start
        self.assertEqual(len(got["results"]), 20)
        self.assertLess(ingest_s, 120, f"ingest took {ingest_s:.1f}s")
        self.assertLess(search_s, 20, f"search took {search_s:.1f}s")
        rows = self.json("outline", str(self.vault), "journal")["headings"]
        # 1 title + 6 months + 150 days + 300 parts + 250 long headings
        self.assertEqual(len(rows), 707)


class LinkShapeTests(Vault):
    def unresolved(self) -> set:
        return {r["target"] for r in self.json("links", str(self.vault), "--unresolved")}

    def test_imported_and_pasted_link_shapes(self):
        write(self.vault / "img" / "here.png", "png")
        write(self.vault / "shapes.md", (
            "# Shapes\n\n"
            "![inline](data:image/png;base64,iVBORw0KGgo=)\n\n"
            "![remote](https://example.org/i.png)\n\n"
            "![titled](./img/here.png \"a title\")\n\n"
            "See [the section](#shapes) on this page.\n\n"
            "[external](https://example.org/page \"with title\")\n\n"
            "```md\n![fenced](./img/missing-in-fence.png \"t\")\n```\n\n"
            "![gone](img/missing.png)\n\n![[also-missing.png]]\n"))
        out = self.ingest()
        self.assertIn("2 link(s) to files resolve to no file", out)
        self.assertEqual(self.unresolved(), {"img/missing.png", "also-missing.png"})


class BacktickCitationTests(Vault):
    def orphans(self) -> set:
        return set(self.json("stats", str(self.vault))["orphans"])

    def cited(self, form: str):
        write(self.vault / "plans" / "plan-a.md", "# Plan A\n")
        write(self.vault / "index.md", f"# Index\n\nThe plan is `{form}`.\n")
        self.ingest()

    def test_a_vault_relative_backticked_path_clears_the_orphan(self):
        self.cited("plans/plan-a.md")
        self.assertNotIn("plans/plan-a", self.orphans())

    def test_a_repo_relative_backticked_path_clears_the_orphan_in_git(self):
        self.cited("kb/plans/plan-a.md")
        self.assertNotIn("plans/plan-a", self.orphans())

    def test_outside_git_a_vault_relative_path_still_counts(self):
        shutil.rmtree(self.repo / ".git")
        self.cited("plans/plan-a.md")
        self.assertNotIn("plans/plan-a", self.orphans())


if __name__ == "__main__":
    unittest.main()
