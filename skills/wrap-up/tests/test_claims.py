"""claims.py tests: extraction rules, base resolution and the check gate, on temporary git repos."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SKILL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL / "scripts"))
import claims as cl  # noqa: E402

TODO = "# TODO\n\n## Next\n\n- write the store\n"


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True,
                          timeout=30).stdout


class Claims(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base_dir = tempfile.TemporaryDirectory()
        cls.template = Path(cls.base_dir.name) / "template"
        (cls.template / "tasks").mkdir(parents=True)
        git(cls.template, "init", "-q", "-b", "develop")
        git(cls.template, "config", "user.email", "t@example.org")
        git(cls.template, "config", "user.name", "t")
        (cls.template / "tasks" / "todo.md").write_text(TODO)
        (cls.template / "tasks" / "plan.md").write_text("# Plan\n\n- The scanner moved to its own repo.\n")
        (cls.template / "README.md").write_text("# Example\n")
        git(cls.template, "add", "-A")
        git(cls.template, "commit", "-q", "-m", "base")

    @classmethod
    def tearDownClass(cls):
        cls.base_dir.cleanup()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "repo"
        shutil.copytree(self.template, self.root)
        self.base = git(self.root, "rev-parse", "HEAD").strip()
        self.tmp = Path(tmp.name)
        records = mock.patch.object(cl, "RECORDS", self.tmp / "state" / "agent-hooks" / "claims-auditor.log")
        records.start()
        self.addCleanup(records.stop)

    def harness_records(self, f: Path) -> None:
        """What the station's auditor_verdict_record.py hook writes when a claims auditor stops."""
        cl.RECORDS.parent.mkdir(parents=True, exist_ok=True)
        with cl.RECORDS.open("a") as fh:
            fh.write(json.dumps({"file": str(f), "sha256": hashlib.sha256(f.read_bytes()).hexdigest()}) + "\n")

    def write(self, rel: str, text: str) -> None:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    def texts(self) -> list[str]:
        return [c["text"] for c in cl.extract(self.root, self.base)]

    def verdicts(self, *items: dict, recorded: bool = True) -> Path:
        """The auditor's file; any item's resolution goes to the session's own file, self.res."""
        f = self.tmp / "verdicts.json"
        f.write_text(json.dumps([{k: v for k, v in i.items() if k != "resolution"} for i in items]))
        if recorded:
            self.harness_records(f)
        res = [{"id": i["id"], "resolution": i["resolution"]} for i in items if "resolution" in i]
        self.res = self.tmp / "resolutions.json" if res else None
        if res:
            self.res.write_text(json.dumps(res))
        return f

    def test_the_auditors_file_and_the_resolutions_stay_apart(self):
        self.write("tasks/todo.md", TODO + "- Store built.\n")
        given = cl.extract(self.root, self.base)
        cid = given[0]["id"]
        audit, res, claims = self.tmp / "audit.json", self.tmp / "res.json", self.tmp / "claims.json"
        audit.write_text(json.dumps([{"id": cid, "verdict": "partial", "evidence": "x", "resolution": "fixed: y"}]))
        self.assertIn("the auditor's file carries a resolution", cl.check(self.root, self.base, audit)[0][0])
        audit.write_text(json.dumps([{"id": cid, "verdict": "partial", "evidence": "x"}]))
        res.write_text(json.dumps([{"id": cid, "resolution": "fixed: y", "verdict": "confirmed"},
                                   {"id": "nope", "resolution": "downgraded"}]))
        problems = cl.check(self.root, self.base, audit, res)[0]
        self.assertTrue(any("a resolution entry holds verdict" in p for p in problems), problems)
        self.assertTrue(any("resolution(s) for nope" in p for p in problems), problems)
        # the auditor's file need not echo file and line: the extract output it was given supplies them
        claims.write_text(json.dumps(given))
        os.utime(claims, (1, 1))                       # the extract came before the auditor wrote
        res.write_text(json.dumps([{"id": cid, "resolution": "downgraded"}]))
        self.write("tasks/todo.md", TODO + "- Store not built yet.\n")
        self.assertEqual(cl.check(self.root, self.base, audit, res, claims)[0], [])
        self.assertIn("has no verdict", cl.check(self.root, self.base, audit, res)[0][0])

    # B-1: the durability-fix pattern, an invented line of the same shape
    def test_built_claim_is_listed_and_a_partial_verdict_holds_the_close(self):
        self.write("tasks/todo.md", TODO + "- Durability fix built: chunks stored and folder watermarks set.\n")
        claims = cl.extract(self.root, self.base)
        self.assertEqual([c["text"] for c in claims],
                         ["- Durability fix built: chunks stored and folder watermarks set."])
        self.assertEqual((claims[0]["file"], claims[0]["line"]), ("tasks/todo.md", 6))
        v = self.verdicts({"id": claims[0]["id"], "verdict": "partial", "evidence": "grep found no watermark write"})
        problems, _ = cl.check(self.root, self.base, v, self.res)
        self.assertEqual(len(problems), 1)
        self.assertIn("is partial and unresolved", problems[0])

    # B-2
    def test_resolved_claims_pass_and_write_the_report(self):
        self.write("tasks/todo.md", TODO + "- Durability fix built.\n")
        cid = cl.extract(self.root, self.base)[0]["id"]
        v = self.verdicts({"id": cid, "verdict": "partial", "evidence": "x", "resolution": "fixed: abc123 adds the watermark"})
        self.assertEqual(cl.check(self.root, self.base, v, self.res)[0], [])
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cl.main(["check", str(v), "--resolutions", str(self.res), "--repo", str(self.root),
                                      "--base", self.base]), 0)
        self.assertIn("tasks/reviews/claims-", out.getvalue())
        report = (self.root / cl.REPORT).read_text()
        self.assertIn(cid, report)

    def test_downgrade_must_change_the_line(self):
        self.write("tasks/todo.md", TODO + "- Durability fix built.\n")
        c = cl.extract(self.root, self.base)[0]
        v = self.verdicts({"id": c["id"], "file": c["file"], "line": c["line"], "verdict": "false",
                           "evidence": "x", "resolution": "downgraded"})
        self.assertIn("still reads the same", cl.check(self.root, self.base, v, self.res)[0][0])
        # The honest rewrite still says "built", so it is a new claim; the resolved verdict covers its line.
        self.write("tasks/todo.md", TODO + "- Durability fix: chunk storage built; watermarks not yet written.\n")
        self.assertEqual(cl.check(self.root, self.base, v, self.res)[0], [])

    def test_rewrite_on_another_line_still_needs_a_verdict(self):
        self.write("tasks/todo.md", TODO + "- Durability fix built.\n")
        c = cl.extract(self.root, self.base)[0]
        v = self.verdicts({"id": c["id"], "file": c["file"], "line": c["line"], "verdict": "partial",
                           "evidence": "x", "resolution": "fixed: abc"})
        self.write("tasks/todo.md", TODO + "- Durability fix built.\n- Watermarks done too.\n")
        problems = cl.check(self.root, self.base, v, self.res)[0]
        self.assertEqual(len(problems), 1)
        self.assertIn("- Watermarks done too.", problems[0])

    def test_gitignored_tasks_is_said_and_exits_3(self):
        git(self.root, "rm", "-r", "-q", "--cached", "tasks")        # a public repo never tracks tasks/
        self.write(".gitignore", "tasks/\n")
        git(self.root, "add", ".gitignore")
        git(self.root, "commit", "-q", "-m", "ignore tasks")
        self.base = git(self.root, "rev-parse", "HEAD").strip()
        self.write("README.md", "# Example\n\n- Setup is done in one step.\n")
        self.write("tasks/todo.md", TODO + "- A done.\n")
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
            code = cl.main(["extract", "--repo", str(self.root), "--base", self.base])
        self.assertEqual(code, 3)
        self.assertIn("tasks/ is gitignored in this repo", err.getvalue())
        self.assertEqual(self.texts(), ["- Setup is done in one step."])

    def test_odd_paths_and_plus_lines_are_read(self):
        self.write("tasks/my plan.md", "# P\n")
        self.write("tasks/café.md", "# C\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "odd names")
        self.base = git(self.root, "rev-parse", "HEAD").strip()
        self.write("tasks/my plan.md", "# P\n\n++ not a header\n- Gate shipped.\n")
        self.write("tasks/café.md", "# C\n\n- Lint passes.\n")
        self.write("tasks/néw.md", "- New thing done.\n")
        self.assertEqual(sorted(self.texts()), ["- Gate shipped.", "- Lint passes.", "- New thing done."])

    def test_a_line_moved_under_done_is_a_claim(self):
        self.write("tasks/todo.md", TODO + "\n## Done\n")
        git(self.root, "commit", "-q", "-am", "done heading")
        self.base = git(self.root, "rev-parse", "HEAD").strip()
        self.write("tasks/todo.md", "# TODO\n\n## Next\n\n## Done\n\n- write the store\n")
        self.assertEqual(self.texts(), ["- write the store"])

    def test_accepted_ruling_resolves(self):
        self.write("tasks/todo.md", TODO + "- Durability fix built.\n")
        cid = cl.extract(self.root, self.base)[0]["id"]
        v = self.verdicts({"id": cid, "verdict": "partial", "evidence": "x", "resolution": "accepted: user keeps it"})
        self.assertEqual(cl.check(self.root, self.base, v, self.res)[0], [])

    def test_untracked_symlink_is_skipped(self):
        outside = self.tmp / "outside.md"
        outside.write_text("- secret done\n")
        (self.root / "tasks" / "SPEC-LINK.md").symlink_to(outside)
        self.assertEqual(self.texts(), [])

    def test_a_claim_added_after_the_audit_has_no_verdict(self):
        self.write("tasks/todo.md", TODO + "- A shipped.\n")
        cid = cl.extract(self.root, self.base)[0]["id"]
        v = self.verdicts({"id": cid, "verdict": "confirmed", "evidence": "ran it"})
        self.write("tasks/todo.md", TODO + "- A shipped.\n- B merged.\n")
        problems = cl.check(self.root, self.base, v, self.res)[0]
        self.assertEqual(len(problems), 1)
        self.assertIn("has no verdict: - B merged.", problems[0])

    def test_bad_verdicts_are_named(self):
        self.write("tasks/todo.md", TODO + "- A done.\n")
        cid = cl.extract(self.root, self.base)[0]["id"]
        problems = cl.check(self.root, self.base, self.verdicts({"id": cid, "verdict": "looks fine"}))[0]
        self.assertIn("is not confirmed, partial, false or not-a-claim", problems[0])
        problems = cl.check(self.root, self.base, self.verdicts({"id": cid, "verdict": "confirmed"}))[0]
        self.assertIn("has no evidence", problems[0])
        (self.tmp / "bad.json").write_text("{")
        with self.assertRaises(cl.Usage):
            cl.check(self.root, self.base, self.tmp / "bad.json")

    # B-3
    def test_moved_lines_fenced_code_headings_and_records_are_not_claims(self):
        self.write("tasks/plan.md", "# Plan\n")
        self.write("tasks/completed/plan-completed.md", "- The scanner moved to its own repo.\n")
        self.write("tasks/todo.md", TODO + "## Shipped\n\n```\nstatus: done\n```\n")
        self.write("tasks/reviews/r.md", "- everything verified\n")
        self.write("README.md", "# Example\n\n- Install is done with one command.\n")
        self.assertEqual(self.texts(), ["- Install is done with one command."])

    def test_checked_boxes_and_status_sections_count(self):
        self.write("tasks/todo.md", TODO + "- [x] wire the gate\n\n## Status\n\n- slice two of three\n")
        self.assertEqual(self.texts(), ["- [x] wire the gate", "- slice two of three"])

    def test_untracked_files_and_committed_changes_both_count(self):
        self.write("tasks/SPEC-NEW.md", "# New\n\n- Phase 1 landed.\n")
        self.write("tasks/todo.md", TODO + "- Gate verified live.\n")
        git(self.root, "add", "tasks/todo.md")
        git(self.root, "commit", "-q", "-m", "x")
        self.assertEqual(self.texts(), ["- Phase 1 landed.", "- Gate verified live."])

    def test_base_defaults_to_the_last_report_then_needs_an_upstream(self):
        with self.assertRaises(cl.Usage):
            cl.resolve_base(self.root, None)
        self.write(cl.REPORT, "# report\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "report")
        self.assertEqual(cl.resolve_base(self.root, None), git(self.root, "rev-parse", "HEAD").strip())

    def test_a_status_line_is_a_claim(self):
        self.write("tasks/backlog/SPEC-X.md", "# SPEC\n\nStation: all\n\nStatus: slice 2 is left (2026-12-07).\n")
        self.assertEqual(self.texts(), ["Status: slice 2 is left (2026-12-07)."])

    def commit(self, rel: str, text: str) -> str:
        self.write(rel, text)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", rel)
        return git(self.root, "rev-parse", "HEAD").strip()

    def test_a_push_is_refused_until_the_audit_is_committed(self):
        def lines(sha: str) -> list[str]:
            return [f"refs/heads/develop {sha} refs/heads/develop {'0' * 40}"]

        # no committed report: this repo has not taken up the audit, so nothing is checked
        head = self.commit("tasks/todo.md", TODO + "- Store built.\n")
        self.assertEqual(cl.pushed(self.root, lines(head)), ([], ""))
        # a committed report covers what came before it; a claim committed after it has no verdict
        report = self.commit(cl.REPORT, "# Claims audit\n")
        self.assertEqual(cl.pushed(self.root, lines(report)), ([], report))
        head = self.commit("tasks/todo.md", TODO + "- Store built.\n- Index verified.\n")
        self.write("tasks/plan.md", "# Plan\n\n- Uncommitted: the loader is done.\n")      # not in the push
        found, since = cl.pushed(self.root, lines(head) + lines(head))
        self.assertEqual(([c["text"] for c in found], since), (["- Index verified."], report))
        with mock.patch("sys.stdin", io.StringIO("\n".join(lines(head)))), \
                contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(cl.main(["pushed", "--repo", str(self.root)]), 1)
        self.assertIn("push refused. 1 status claim(s)", err.getvalue())
        self.assertIn("tasks/todo.md:7  - Index verified.", err.getvalue())
        # a deleted ref publishes nothing; a malformed line refuses the push with exit 2
        self.assertEqual(cl.pushed(self.root, [f"(delete) {'0' * 40} refs/heads/x {head}"]), ([], ""))
        with mock.patch("sys.stdin", io.StringIO("one two")), contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(cl.main(["pushed", "--repo", str(self.root)]), 2)
        self.assertIn("the push check could not run, so the push is refused", err.getvalue())
        # the next committed report clears it
        git(self.root, "checkout", "-q", "--", "tasks/plan.md")
        head = self.commit(cl.REPORT, "# Claims audit 2\n")
        self.assertEqual(cl.pushed(self.root, lines(head)), ([], head))

    def test_a_claim_written_after_check_is_not_covered_by_the_report(self):
        def lines(sha: str) -> list[str]:
            return [f"refs/heads/develop {sha} refs/heads/develop {'0' * 40}"]

        self.write("tasks/todo.md", TODO + "- Store built.\n")
        cid = cl.extract(self.root, self.base)[0]["id"]
        v = self.verdicts({"id": cid, "verdict": "confirmed", "evidence": "ran it"})
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cl.main(["check", str(v), "--repo", str(self.root), "--base", self.base]), 0)
        # the report and a claim written after check ran go into one commit: the claim has no verdict
        head = self.commit("tasks/todo.md", TODO + "- Store built.\n- Index verified.\n")
        found, since = cl.pushed(self.root, lines(head))
        self.assertEqual(([c["text"] for c in found], since), (["- Index verified."], self.base))
        # a hand edit of the report does not clear it either
        report = (self.root / cl.REPORT).read_text()
        head = self.commit(cl.REPORT, report + "\nedited by hand, no audit ran\n")
        self.assertEqual([c["text"] for c in cl.pushed(self.root, lines(head))[0]], ["- Index verified."])
        # and the next audit lists exactly what the push refuses, so the refusal always has a remedy
        base, covered = cl.resolve_start(self.root, None)
        self.assertEqual([c["text"] for c in cl.extract(self.root, base) if c["id"] not in covered],
                         ["- Index verified."])

    def test_renumbering_a_list_makes_no_new_claim(self):
        start = self.commit("tasks/todo.md", TODO + "1. Store built.\n2. Index verified.\n3. Docs done.\n")
        self.write("tasks/todo.md", TODO + "1. Index verified.\n2. Docs done.\n")      # item 1 removed
        self.assertEqual(cl.extract(self.root, start), [])
        self.assertEqual(cl.claim_id("t.md", "3. Docs done."), cl.claim_id("t.md", "- Docs done."))
        self.assertNotEqual(cl.claim_id("t.md", "- [ ] Docs done."), cl.claim_id("t.md", "- [x] Docs done."))

    def test_an_edited_line_is_audited_on_the_sentences_it_changed(self):
        old = "Status: the store is built. The index is verified. Docs are next."
        start = self.commit("tasks/todo.md", TODO + old + "\n")
        # one new sentence with a claim word: a claim, and the auditor is told which sentence is new
        self.write("tasks/todo.md", TODO + old + " The cache is done.\n")
        (c,) = cl.extract(self.root, start)
        self.assertEqual(c["changed"], ["The cache is done."])
        # a dropped clause leaves no new sentence: no claim
        self.write("tasks/todo.md", TODO + "Status: the store is built. Docs are next.\n")
        self.assertEqual(cl.extract(self.root, start), [])
        # a new sentence without a claim word in a line that is not a status line: no claim
        base2 = self.commit("tasks/todo.md", TODO + "- The store is built.\n")
        self.write("tasks/todo.md", TODO + "- The store is built. Ask the user first.\n")
        self.assertEqual(cl.extract(self.root, base2), [])
        # a status line keeps being a claim on any new sentence, with that sentence named
        self.write("tasks/todo.md", TODO + old.replace("Docs are next.", "Docs wait on the user.") + "\n")
        (c,) = cl.extract(self.root, start)
        self.assertEqual(c["changed"], ["Docs wait on the user."])

    def test_a_sentence_removed_elsewhere_hides_no_new_claim(self):
        # a finished item moved out of one file, and a new "Done." line written in another
        start = self.commit("tasks/todo.md", TODO + "- Cache rework. Done.\n")
        self.write("tasks/todo.md", TODO)
        self.write("tasks/plan.md", "# Plan\n\n- Search index rebuilt for every repo. Done.\n")
        (c,) = cl.extract(self.root, start)
        self.assertEqual((c["file"], c.get("changed")), ("tasks/plan.md", None))
        # the same in one file, in another hunk
        start = self.commit("tasks/todo.md", TODO + "- Cache rework. Done.\n" + "\n" * 12 + "- Tail.\n")
        self.write("tasks/todo.md", TODO + "\n" * 12 + "- Tail.\n- Search index rebuilt. Done.\n")
        self.assertEqual([c["text"] for c in cl.extract(self.root, start)], ["- Search index rebuilt. Done."])

    def test_a_downgrade_that_keeps_the_claim_sentence_is_refused(self):
        self.write("tasks/todo.md", TODO + "- Store built.\n")
        (c,) = cl.extract(self.root, self.base)
        audit, res, listed = self.tmp / "audit.json", self.tmp / "res.json", self.tmp / "claims.json"
        listed.write_text(json.dumps([c]))
        os.utime(listed, (1, 1))
        audit.write_text(json.dumps([{"id": c["id"], "verdict": "false", "evidence": "no store"}]))
        res.write_text(json.dumps([{"id": c["id"], "resolution": "downgraded"}]))
        self.write("tasks/todo.md", TODO + "- Store built. Index pending.\n")
        problems = cl.check(self.root, self.base, audit, res, listed)[0]
        self.assertTrue(any("still says: Store built." in p for p in problems), problems)
        self.write("tasks/todo.md", TODO + "- Store not built yet.\n")
        self.assertEqual(cl.check(self.root, self.base, audit, res, listed)[0], [])

    def test_only_a_rewrite_on_the_claims_own_line_is_settled(self):
        self.write("tasks/todo.md", TODO + "- Store built and every suite passes on both pythons.\n")
        (c,) = cl.extract(self.root, self.base)
        audit, res, listed = self.tmp / "audit.json", self.tmp / "res.json", self.tmp / "claims.json"
        listed.write_text(json.dumps([c]))
        os.utime(listed, (1, 1))
        audit.write_text(json.dumps([{"id": c["id"], "verdict": "partial", "evidence": "one python only"}]))
        res.write_text(json.dumps([{"id": c["id"], "resolution": "downgraded"}]))
        # rewritten in place: settled
        self.write("tasks/todo.md", TODO + "- Store built; the suite passes on the newest python only.\n")
        self.assertEqual(cl.check(self.root, self.base, audit, res, listed)[0], [])
        # rewritten in place but keeping the claim sentence: refused
        self.write("tasks/todo.md", TODO + "- Store built and every suite passes on both pythons. Docs next.\n")
        problems = cl.check(self.root, self.base, audit, res, listed)[0]
        self.assertTrue(any("still says: Store built and every suite passes on both pythons." in p
                            for p in problems), problems)
        # moved by lines added above: not searched for, so it fails closed and is audited
        moved = "Two notes added above.\n\nAnother note.\n\n"
        self.write("tasks/todo.md", TODO + moved + "- Store built; the suite passes on the newest python only.\n")
        problems = cl.check(self.root, self.base, audit, res, listed)[0]
        self.assertTrue(any("has no verdict: - Store built; the suite passes" in p for p in problems), problems)
        # an unrelated claim that slid into the old line number is not taken for the rewrite
        self.write("tasks/todo.md", TODO + "- Cache layer shipped.\n")
        problems = cl.check(self.root, self.base, audit, res, listed)[0]
        self.assertTrue(any("has no verdict: - Cache layer shipped." in p for p in problems), problems)

    def test_a_look_alike_far_from_a_removed_claim_is_not_taken_for_its_rewrite(self):
        # The false line is deleted (a valid downgrade) and a reworded, still-false line is written
        # further down: it must reach the auditor, not pass as the settled rewrite.
        tail = "".join(f"- Note {i}.\n" for i in range(12))
        self.write("tasks/todo.md", TODO + "- The Linux suite passes on every supported runtime.\n" + tail)
        (c,) = cl.extract(self.root, self.base)
        audit, res, listed = self.tmp / "audit.json", self.tmp / "res.json", self.tmp / "claims.json"
        listed.write_text(json.dumps([c]))
        os.utime(listed, (1, 1))
        audit.write_text(json.dumps([{"id": c["id"], "verdict": "false", "evidence": "never run on Linux"}]))
        res.write_text(json.dumps([{"id": c["id"], "resolution": "downgraded"}]))
        self.write("tasks/todo.md", TODO + tail + "- The Linux suite passes on every runtime, checked on CI.\n")
        problems = cl.check(self.root, self.base, audit, res, listed)[0]
        self.assertTrue(any("has no verdict: - The Linux suite passes on every runtime" in p for p in problems),
                        problems)
        # removed outright, with nothing resembling it left: settled, and no stale line is read
        self.write("tasks/todo.md", TODO + tail)
        self.assertEqual(cl.check(self.root, self.base, audit, res, listed)[0], [])
        # the reviews' probes: deleted, a look-alike lower down with many lines added elsewhere, and
        # a look-alike at the end of the file; each must still be audited
        extra = "".join(f"- Added {i}.\n" for i in range(13))
        for text in (TODO + tail + "- The Linux suite passes on every runtime, checked on CI.\n" + extra,
                     TODO + tail + extra + "- The Linux suite passes on every runtime, checked on CI.\n"):
            self.write("tasks/todo.md", text)
            problems = cl.check(self.root, self.base, audit, res, listed)[0]
            self.assertTrue(any("has no verdict: - The Linux suite passes on every runtime" in p for p in problems),
                            problems)

    def test_batches_cap_the_auditors_and_drop_no_claim(self):
        for n, sizes in ((0, []), (1, [1]), (20, [20]), (45, [20, 20, 5]), (120, [20] * 6),
                         (121, [21, 21, 21, 21, 21, 16]), (300, [50] * 6)):
            with self.subTest(n=n):
                got = cl.batches(list(range(n)))
                self.assertEqual([len(b) for b in got], sizes)
                self.assertEqual([c for b in got for c in b], list(range(n)))

    def test_cli_extract_split_writes_one_file_per_batch(self):
        self.write("tasks/todo.md", TODO + "".join(f"- Part {i} built.\n" for i in range(45)))
        out = self.tmp / "split"
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cl.main(["extract", "--repo", str(self.root), "--base", self.base,
                                      "--split", str(out)]), 0)
        files = sorted(out.glob("claims-*.json"))
        self.assertEqual([len(json.loads(f.read_text())) for f in files], [20, 20, 5])
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cl.main(["extract", "--repo", str(self.root), "--base", self.base,
                                      "--split", str(out)]), 2)       # a folder holding batches is refused

    def test_a_rerun_auditor_and_an_old_verdict_file_are_refused(self):
        self.write("tasks/todo.md", TODO + "- Store built.\n")
        (a,) = cl.extract(self.root, self.base)
        old, listed, again = self.tmp / "old.json", self.tmp / "claims.json", self.tmp / "again.json"
        old.write_text(json.dumps([{"id": a["id"], "verdict": "confirmed", "evidence": "x"}]))
        listed.write_text(json.dumps([a]))
        os.utime(old, (1, 1))                          # written before this extract
        problems = cl.check(self.root, self.base, old, claims_file=listed)[0]
        self.assertIn("was written before", problems[0])
        # two rulings on one claim: the earlier one does not silently win
        first = self.tmp / "first.json"
        first.write_text(json.dumps([{"id": a["id"], "verdict": "false", "evidence": "x"}]))
        again.write_text(json.dumps([{"id": a["id"], "verdict": "confirmed", "evidence": "y"}]))
        problems = cl.check(self.root, self.base, first, follow_up=again)[0]
        self.assertTrue(any("a claim is audited once" in p for p in problems), problems)

    def test_cli_follow_up_file_needs_its_own_record(self):
        self.write("tasks/todo.md", TODO + "- Store built.\n- Index verified.\n")
        a, b = cl.extract(self.root, self.base)
        v = self.verdicts({"id": a["id"], "verdict": "confirmed", "evidence": "ran it"})
        follow = self.tmp / "follow.json"
        follow.write_text(json.dumps([{"id": b["id"], "verdict": "confirmed", "evidence": "ran it"}]))
        code, out, _ = self.check_cli(v, "--follow-up", str(follow))
        self.assertEqual(code, 1)
        self.assertIn("follow.json", out)
        self.harness_records(follow)
        self.assertEqual(self.check_cli(v, "--follow-up", str(follow))[0], 0)

    def test_one_follow_up_pass_then_the_user(self):
        self.write("tasks/todo.md", TODO + "- Store built.\n- Index verified.\n")
        a, b = cl.extract(self.root, self.base)
        first, second, res = self.tmp / "a1.json", self.tmp / "a2.json", self.tmp / "r.json"
        first.write_text(json.dumps([{"id": a["id"], "verdict": "confirmed", "evidence": "x"}]))
        self.assertIn("one follow-up auditor pass", cl.check(self.root, self.base, first)[0][0])
        second.write_text(json.dumps([{"id": b["id"], "verdict": "not-a-claim", "evidence": "an instruction"}]))
        self.assertEqual(cl.check(self.root, self.base, first, follow_up=second)[0], [])
        with self.assertRaises(cl.Usage) as ctx:
            cl.check(self.root, self.base, [first] * (cl.MAX_AUDITORS + 1))
        self.assertIn(f"at most {cl.MAX_AUDITORS}", str(ctx.exception))
        # with the extract given, a pass after the audit cannot ride in as an extra batch file
        listed = self.tmp / "claims.json"
        listed.write_text(json.dumps([a, b]))
        os.utime(first), os.utime(second)
        with self.assertRaises(cl.Usage) as ctx:
            cl.check(self.root, self.base, [first, second], claims_file=listed)
        self.assertIn("2 audit files given for 1 batch(es)", str(ctx.exception))
        self.assertEqual(cl.check(self.root, self.base, first, claims_file=listed, follow_up=second)[0], [])
        # with no verdict at all, only the user's ruling settles the claim
        res.write_text(json.dumps([{"id": b["id"], "resolution": "accepted: the user keeps the line"}]))
        problems, verdicts = cl.check(self.root, self.base, first, res)
        self.assertEqual((problems, verdicts[-1]["verdict"]), ([], "unaudited"))

    def test_push_lines_claims_files_and_odd_paths_are_read_strictly(self):
        with self.assertRaises(cl.Usage):
            cl.pushed(self.root, ["refs/heads/x --output=/tmp/x refs/heads/x " + "0" * 40])
        self.commit('tasks/a"b.md', "- [x] shipped\n")
        given = cl.extract(self.root, self.base)
        self.assertEqual([c["file"] for c in given], ['tasks/a"b.md'])
        claims = self.tmp / "claims.json"
        claims.write_text(json.dumps([{**given[0], "line": 99, "file": "tasks/other.md"}]))
        with self.assertRaises(cl.Usage) as ctx:
            cl.check(self.root, self.base, self.verdicts(), None, claims)
        self.assertIn("is not an unedited `extract` output", str(ctx.exception))

    def check_cli(self, v: Path, *flags: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cl.main(["check", str(v), "--repo", str(self.root), "--base", self.base, *flags])
        return code, out.getvalue(), err.getvalue()

    def test_a_verdict_file_the_harness_did_not_record_is_refused(self):
        self.write("tasks/todo.md", TODO + "- Store built.\n")
        cid = cl.extract(self.root, self.base)[0]["id"]
        item = {"id": cid, "verdict": "confirmed", "evidence": "ran it"}
        code, out, _ = self.check_cli(self.verdicts(item, recorded=False))
        self.assertEqual(code, 1)
        self.assertIn("has no record", out)
        self.assertIn("--unrecorded 'accepted: <their ruling>'", out)
        self.assertFalse((self.root / cl.REPORT).exists())
        # recorded by the harness, then edited by the session: the record no longer matches
        v = self.verdicts(item)
        v.write_text(v.read_text().replace("ran it", "ran it twice"))
        self.assertEqual(self.check_cli(v)[0], 1)
        # a record log holding a cut-off line and another file's record still refuses this one
        cl.RECORDS.write_text('{"sha256": "0000"}\n{"sha256": "ab')
        self.assertEqual(self.check_cli(v)[0], 1)

    def test_the_users_ruling_lets_an_unrecorded_file_stand_and_is_reported(self):
        self.write("tasks/todo.md", TODO + "- Store built.\n")
        cid = cl.extract(self.root, self.base)[0]["id"]
        item = {"id": cid, "verdict": "confirmed", "evidence": "ran it"}
        v = self.verdicts(item, recorded=False)
        code, _, err = self.check_cli(v, "--unrecorded", "the user said fine")
        self.assertEqual(code, 2)
        self.assertIn("'accepted: <their ruling>'", err)
        ruling = "accepted: the hook is\nnot seeded \x1b[31mon this station"       # one printable line reaches the report
        self.assertEqual(self.check_cli(v, "--unrecorded", ruling)[0], 0)
        self.assertIn("1 file(s) with no harness record; accepted: the hook is not seeded [31mon this station).",
                      (self.root / cl.REPORT).read_text())
        code, _, err = self.check_cli(self.verdicts(item), "--unrecorded", "accepted: not needed")
        self.assertEqual(code, 2)
        self.assertIn("drop the flag", err)

    def test_cli_extract_and_usage_errors(self):
        script = str(SKILL / "scripts" / "claims.py")
        env = dict(os.environ, XDG_STATE_HOME=str(self.tmp / "state"))
        run = lambda *a: subprocess.run([sys.executable, script, *a], capture_output=True, text=True, timeout=30,
                                        env=env)
        self.write("tasks/todo.md", TODO + "- A done.\n")
        p = run("extract", "--repo", str(self.root), "--base", self.base)
        self.assertEqual(p.returncode, 0)
        self.assertEqual(json.loads(p.stdout)[0]["text"], "- A done.")
        self.assertIn("1 claim(s)", p.stderr)
        p = run("extract", "--repo", str(self.root))
        self.assertEqual(p.returncode, 2)
        self.assertIn("pass --base", p.stderr)
        p = run("check", str(self.verdicts()), "--repo", str(self.root), "--base", self.base)
        self.assertEqual(p.returncode, 1)
        self.assertIn("has no verdict", p.stdout)


if __name__ == "__main__":
    unittest.main()
